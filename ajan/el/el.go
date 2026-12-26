// Paket el, kamerayla el takibiyle fare denetimi denemesinin (Asama 8
// prototipi) sayfasini ve Go tarafindaki parcalarini toplar:
//
//   - web/: masa penceresinde calisan sayfa. el-mantik.mjs saf islevlerdir
//     (One Euro suzgeci, cimdik gecikmeli esigi, durum makinesi, esleme;
//     Node ile sinanir), el-sayfa.mjs kamera + MediaPipe + cizim + ileti,
//     sentetik.mjs kamerasiz, belirlenimci el akisi (?kaynak=sentetik).
//     Sayfa dosyalari kucuktur ve gomulur.
//   - ayar.go: ayar tanimlari (web/ayar-tanim.json, tek kaynak), dogrulama.
//   - varlik.go: MediaPipe varliklari (gomulmez; indirilir, SHA-256 ile
//     dogrulanir, onbellekten sunulur).
//   - ileti.go: sayfa ile Go arasindaki ileti turleri.
//
// Kamera goruntusu, kare ya da el noktasi sayfadan cikmaz ve diske
// yazilmaz: sayfa Go'ya yalniz imlec hedefini, eylemleri ve sure
// olcumlerini yollar. Sayfanin icerik guvenligi ilkesi (CSP) baglanti
// hedefini yalniz kendi kokeniyle sinirlar.
package el

import (
	"bytes"
	"embed"
	"net/http"
	"path"
	"strings"
	"time"
)

//go:embed web/el.html web/el.css web/el-hata.js web/el-mantik.mjs web/el-sayfa.mjs web/el-bindirme.mjs web/bindirme.mjs web/kamera.mjs web/sentetik.mjs web/ayar-tanim.json
var webDosyalari embed.FS

// sayfaCSP: betik yalniz kendi kokenimizden (+ WASM derleme), baglanti
// (fetch, WebSocket) yalniz kendi kokenimize; cerceve, form, eklenti yok.
const sayfaCSP = "default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; connect-src 'self'; style-src 'self'; " +
	"img-src 'self' data: blob:; media-src 'self' blob: mediastream:; worker-src 'self' blob:; font-src 'none'; " +
	"frame-src 'none'; frame-ancestors 'none'; form-action 'none'; base-uri 'none'; object-src 'none'"

// SunucuAyari, Isleyici'nin ayarlaridir.
type SunucuAyari struct {
	// Makine, kabul edilen Host basligidir ("127.0.0.1:43123"); DNS yeniden
	// baglama ve baska adlarla gelen isteklere karsi. Bos: denetim yok (sinama).
	Makine string
	// Depo (bos olabilir: sentetik kaynakta MediaPipe gerekmez), /varlik/
	// altinda sunulur; her dosya sunulmadan once yeniden dogrulanir.
	Depo *Depo
}

var icerikTurleri = map[string]string{
	".html": "text/html; charset=utf-8",
	".css":  "text/css; charset=utf-8",
	".mjs":  "text/javascript; charset=utf-8",
	".js":   "text/javascript; charset=utf-8",
	".json": "application/json",
	".wasm": "application/wasm",
	".task": "application/octet-stream",
}

// Isleyici, sayfayi ve varliklari sunan HTTP isleyicisidir. Yalniz GET ve
// HEAD; bilinmeyen yol 404.
func Isleyici(a SunucuAyari) http.Handler {
	baslangic := time.Now()
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if a.Makine != "" && r.Host != a.Makine {
			http.Error(w, "izin yok", http.StatusForbidden)
			return
		}
		if r.Method != http.MethodGet && r.Method != http.MethodHead {
			w.Header().Set("Allow", "GET, HEAD")
			http.Error(w, "yöntem yok", http.StatusMethodNotAllowed)
			return
		}
		h := w.Header()
		h.Set("Cache-Control", "no-store")
		h.Set("X-Content-Type-Options", "nosniff")
		h.Set("Referrer-Policy", "no-referrer")
		h.Set("Cross-Origin-Resource-Policy", "same-origin")
		y := r.URL.Path
		if y == "/" {
			y = "/el.html"
		}
		if tur, ok := icerikTurleri[path.Ext(y)]; ok {
			h.Set("Content-Type", tur)
		}
		if strings.HasPrefix(y, "/varlik/") {
			if a.Depo == nil {
				http.NotFound(w, r)
				return
			}
			d, ok := a.Depo.Bul(strings.TrimPrefix(y, "/varlik/"))
			if !ok {
				http.NotFound(w, r)
				return
			}
			f, err := a.Depo.Ac(d)
			if err != nil {
				http.Error(w, "varlık doğrulanamadı: "+err.Error(), http.StatusInternalServerError)
				return
			}
			defer f.Close()
			http.ServeContent(w, r, "", baslangic, f)
			return
		}
		ad := strings.TrimPrefix(y, "/")
		if strings.Contains(ad, "/") || strings.HasSuffix(ad, ".test.mjs") {
			http.NotFound(w, r)
			return
		}
		veri, err := webDosyalari.ReadFile("web/" + ad)
		if err != nil {
			http.NotFound(w, r)
			return
		}
		if ad == "el.html" {
			h.Set("Content-Security-Policy", sayfaCSP)
		}
		http.ServeContent(w, r, "", baslangic, bytes.NewReader(veri))
	})
}
