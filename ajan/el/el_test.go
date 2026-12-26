package el

import (
	"archive/tar"
	"bytes"
	"compress/gzip"
	"context"
	"crypto/sha256"
	"crypto/sha512"
	"encoding/base64"
	"encoding/hex"
	"io"
	"math"
	"net/http"
	"net/http/httptest"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"slices"
	"strconv"
	"strings"
	"sync/atomic"
	"testing"
	"time"
)

// ------------------------------------------------------------ ayar

// TestAyarVarsayilanlariGecerli, gonderilen varsayilanlarin yalniz kendi
// araliklarinda ve kurallara uygun oldugunu denetler. Baska hicbir sinama
// varsayilan DEGERLERE dayanmaz (ayar inceltilince sinama kirilmasin).
func TestAyarVarsayilanlariGecerli(t *testing.T) {
	tl, err := Tanimlar()
	if err != nil {
		t.Fatal(err)
	}
	a := Varsayilan()
	if err := a.Denetle(); err != nil {
		t.Fatalf("varsayılanlar geçersiz: %v", err)
	}
	if !(a.Sayi("kapanma") < a.Sayi("acilma") && a.Sayi("acilma") < a.Sayi("yaklasma")) {
		t.Errorf("kapanma < açılma < yaklaşma değil: %v %v %v", a["kapanma"], a["acilma"], a["yaklasma"])
	}
	for _, d := range tl {
		if d.Secim() {
			if s, ok := a[d.Ad].(string); !ok || !slices.Contains(d.Secenekler, s) {
				t.Errorf("%s: %v seçeneklerde değil", d.Ad, a[d.Ad])
			}
		} else if v := a.Sayi(d.Ad); v < d.EnAz || v > d.EnCok {
			t.Errorf("%s = %g aralık dışı", d.Ad, v)
		}
	}
	// Go'nun kullandigi adlar tanimli olmali (deger sinanmaz).
	for _, ad := range []string{"hiz_siniri_px", "fare_duraklatma_ms", "yumusatma", "imlec_kipi", "el_sayisi"} {
		if _, ok := a[ad]; !ok {
			t.Errorf("%s tanımlı değil", ad)
		}
	}
}

func TestAyarCoz(t *testing.T) {
	v := Varsayilan()
	a, err := Coz([]byte(`{"kenar_sol": 0.1, "beta": 0.02, "imlec_kipi": "mutlak"}`))
	if err != nil {
		t.Fatal(err)
	}
	if a.Sayi("kenar_sol") != 0.1 || a.Sayi("beta") != 0.02 || a.Metin("imlec_kipi") != "mutlak" || a.Sayi("kenar_sag") != v.Sayi("kenar_sag") {
		t.Errorf("birleştirme: %v", a)
	}
	// Eski surumun kaydettigi dosya (yeni ayarlar yok): eksikler varsayilan.
	eski := `{"acik_oran":1.55,"acilma":0.4,"baslat_ms":400,"beta":0.01,"birakma_ms":90,"cift_tik_ms":300,"d_kesim":1,"dondurma_ms":120,
"el_sayisi":1,"fare_duraklatma_ms":2000,"guven_esigi":0.65,"hiz_siniri_px":300,"kapanma":0.28,"kaydirma_hizi":3,"kaydirma_ms":150,
"kayip_birak_ms":500,"kayip_ms":1500,"kayma_ms":120,"kazanc":1,"kenar_alt":0.2,"kenar_sag":0.2,"kenar_sol":0.2,"kenar_ust":0.2,
"kivrik_oran":1.15,"kopma_px":25,"min_kesim":1,"olu_bolge_px":4,"sicrama_ms":30,"yaklasma":0.55,"yumruk_ms":200}`
	e, err := Coz([]byte(eski))
	if err != nil {
		t.Fatalf("eski ayar dosyası yüklenmedi: %v", err)
	}
	if e.Metin("imlec_kipi") != v.Metin("imlec_kipi") || e.Sayi("goreli_kazanc") != v.Sayi("goreli_kazanc") || e.Sayi("olu_bolge_px") != 4 || len(e) != len(v) {
		t.Errorf("eski dosya: %v", e)
	}
	kotu := map[string]string{
		"bilinmeyen":   `{"kenar_soll": 0.1}`,
		"metin":        `{"beta": "0.1"}`,
		"aralik":       `{"beta": 5}`,
		"kural":        `{"kapanma": 0.5, "acilma": 0.4}`,
		"kenar":        `{"kenar_sol": 0.45, "kenar_sag": 0.45, "kenar_ust": 0.45, "kenar_alt": 0.46}`,
		"nesne degil":  `[1,2]`,
		"tam sayi":     `{"el_sayisi": 1.5}`,
		"kayip":        `{"kayip_birak_ms": 1500, "kayip_ms": 1000}`,
		"secim sayi":   `{"imlec_kipi": 1}`,
		"secim degil":  `{"imlec_kipi": "yarim"}`,
		"kazanc kural": `{"goreli_kazanc": 6, "goreli_en_kazanc": 3}`,
	}
	for ad, j := range kotu {
		if _, err := Coz([]byte(j)); err == nil {
			t.Errorf("%s kabul edildi: %s", ad, j)
		}
	}
	yol := filepath.Join(t.TempDir(), "ayar.json")
	if err := a.Yaz(yol); err != nil {
		t.Fatal(err)
	}
	b, err := Oku(yol)
	if err != nil {
		t.Fatal(err)
	}
	if b.Sayi("beta") != 0.02 || b.Metin("imlec_kipi") != "mutlak" || len(b) != len(v) {
		t.Errorf("geri okuma: %v", b)
	}
	if err := (Ayar{"beta": 9.0}).Yaz(yol); err == nil {
		t.Error("geçersiz ayar yazıldı")
	}
}

// TestImlecKipi: bindirmede gecerli kip bindirme_imlec_kipi (varsayilan
// mutlak), pencerede imlec_kipi (varsayilan goreli); eski surumun dosyasi
// ("imlec_kipi": "goreli" yazili, bindirme_imlec_kipi yok) bindirmede mutlak.
func TestImlecKipi(t *testing.T) {
	v := Varsayilan()
	if v.Metin("el_gorunum") != "bindirme" || v.ImlecKipi() != "mutlak" {
		t.Fatalf("varsayılan: görünüm %s, kip %s", v.Metin("el_gorunum"), v.ImlecKipi())
	}
	if v.Sayi("bindirme_kenar_payi") <= 0 || v.Sayi("bindirme_kenar_payi") > 0.3 {
		t.Errorf("bindirme_kenar_payi %g", v.Sayi("bindirme_kenar_payi"))
	}
	eski, err := Coz([]byte(`{"imlec_kipi": "goreli", "kenar_sol": 0.28}`))
	if err != nil {
		t.Fatal(err)
	}
	if eski.ImlecKipi() != "mutlak" {
		t.Errorf("eski dosya bindirmede %s", eski.ImlecKipi())
	}
	durumlar := []struct {
		gorunum, pencere, bindirme, beklenen string
	}{
		{"pencere", "goreli", "mutlak", "goreli"},
		{"pencere", "mutlak", "goreli", "mutlak"},
		{"bindirme", "mutlak", "goreli", "goreli"},
		{"bindirme", "goreli", "mutlak", "mutlak"},
	}
	for _, d := range durumlar {
		a := Varsayilan()
		a["el_gorunum"], a["imlec_kipi"], a["bindirme_imlec_kipi"] = d.gorunum, d.pencere, d.bindirme
		if err := a.Denetle(); err != nil {
			t.Fatal(err)
		}
		if a.ImlecKipi() != d.beklenen {
			t.Errorf("%+v: %s", d, a.ImlecKipi())
		}
	}
	if _, err := Coz([]byte(`{"bindirme_imlec_kipi": "yarim"}`)); err == nil {
		t.Error("geçersiz bindirme_imlec_kipi kabul edildi")
	}
	if _, err := Coz([]byte(`{"bindirme_kenar_payi": 0.5}`)); err == nil {
		t.Error("aralık dışı bindirme_kenar_payi kabul edildi")
	}
}

// ------------------------------------------------------------ varlik

type sahteKaynak struct {
	paket, model []byte
	paketIstek   atomic.Int32
	modelIstek   atomic.Int32
}

func ozet(b []byte) string { s := sha256.Sum256(b); return hex.EncodeToString(s[:]) }

// sahtePaket, npm paketi bicimli tar.gz kurar; icinde depo disina cikmaya
// calisan kayitlar da vardir.
func sahtePaket(t *testing.T, dosyalar map[string][]byte) []byte {
	t.Helper()
	var b bytes.Buffer
	gz := gzip.NewWriter(&b)
	tw := tar.NewWriter(gz)
	yaz := func(ad string, veri []byte) {
		if err := tw.WriteHeader(&tar.Header{Name: ad, Mode: 0o644, Size: int64(len(veri)), Typeflag: tar.TypeReg}); err != nil {
			t.Fatal(err)
		}
		tw.Write(veri)
	}
	yaz("package/package.json", []byte(`{"name":"x"}`))
	yaz("../../kaçak.txt", []byte("kaçak"))
	yaz("package/../../kaçak2.txt", []byte("kaçak"))
	for ad, v := range dosyalar {
		yaz(ad, v)
	}
	tw.Close()
	gz.Close()
	return b.Bytes()
}

func sahteBildirim(t *testing.T) (*Bildirim, *sahteKaynak, *httptest.Server) {
	t.Helper()
	js, wasm, model := []byte("export const x = 1;\n"), bytes.Repeat([]byte{0, 'a', 's', 'm'}, 5000), bytes.Repeat([]byte("model"), 3000)
	k := &sahteKaynak{model: model}
	k.paket = sahtePaket(t, map[string][]byte{"package/vision_bundle.mjs": js, "package/wasm/vision_wasm_internal.wasm": wasm})
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		switch r.URL.Path {
		case "/paket.tgz":
			k.paketIstek.Add(1)
			w.Write(k.paket)
		case "/model.task":
			k.modelIstek.Add(1)
			w.Write(k.model)
		default:
			http.NotFound(w, r)
		}
	}))
	t.Cleanup(srv.Close)
	s512 := sha512.Sum512(k.paket)
	b := &Bildirim{Surum: "0.0.1-sinama", PaketURL: srv.URL + "/paket.tgz", PaketBoyut: int64(len(k.paket)), PaketSHA256: ozet(k.paket),
		PaketButunluk: "sha512-" + base64.StdEncoding.EncodeToString(s512[:]),
		Dosyalar: []Dosya{
			{Yol: "vision_bundle.mjs", PaketIci: "package/vision_bundle.mjs", Boyut: int64(len(js)), SHA256: ozet(js)},
			{Yol: "wasm/vision_wasm_internal.wasm", PaketIci: "package/wasm/vision_wasm_internal.wasm", Boyut: int64(len(wasm)), SHA256: ozet(wasm)},
			{Yol: "hand_landmarker.task", URL: srv.URL + "/model.task", Boyut: int64(len(model)), SHA256: ozet(model)},
		}}
	return b, k, srv
}

func TestVarlikIndirDogrulaOnbellek(t *testing.T) {
	b, k, _ := sahteBildirim(t)
	dizin := filepath.Join(t.TempDir(), "depo")
	s, err := Hazirla(context.Background(), HazirlaAyari{Dizin: dizin, Bildirim: b})
	if err != nil {
		t.Fatal(err)
	}
	if len(s.Indirilen) != 2 || len(s.Yazilan) != 3 {
		t.Errorf("ilk hazırlık: indirilen %v, yazılan %v", s.Indirilen, s.Yazilan)
	}
	// Depoda yalniz bildirimdeki dosyalar var; kacak kayitlar disari yazilmadi.
	var bulunan []string
	filepath.Walk(filepath.Dir(dizin), func(y string, i os.FileInfo, err error) error {
		if err == nil && !i.IsDir() {
			r, _ := filepath.Rel(filepath.Dir(dizin), y)
			bulunan = append(bulunan, filepath.ToSlash(r))
		}
		return nil
	})
	if strings.Join(bulunan, ",") != "depo/hand_landmarker.task,depo/vision_bundle.mjs,depo/wasm/vision_wasm_internal.wasm" {
		t.Errorf("depodaki dosyalar: %v", bulunan)
	}
	// Ikinci calisma indirmez.
	s, err = Hazirla(context.Background(), HazirlaAyari{Dizin: dizin, Bildirim: b, IndirmeYok: true})
	if err != nil || len(s.Indirilen) != 0 {
		t.Fatalf("önbellekten: %v %v", s, err)
	}
	if k.paketIstek.Load() != 1 || k.modelIstek.Load() != 1 {
		t.Errorf("istek sayıları %d %d", k.paketIstek.Load(), k.modelIstek.Load())
	}
	// Depodaki dosya bozulursa: indirme kapaliyken hata, aciksa yeniden alinir.
	wasm := filepath.Join(dizin, "wasm", "vision_wasm_internal.wasm")
	veri, _ := os.ReadFile(wasm)
	veri[10] ^= 0xFF
	os.WriteFile(wasm, veri, 0o600)
	if _, err := Hazirla(context.Background(), HazirlaAyari{Dizin: dizin, Bildirim: b, IndirmeYok: true}); err == nil || !strings.Contains(err.Error(), "vision_wasm_internal.wasm") {
		t.Errorf("bozuk dosya, indirme kapalı: %v", err)
	}
	s, err = Hazirla(context.Background(), HazirlaAyari{Dizin: dizin, Bildirim: b})
	if err != nil || len(s.Yazilan) != 1 || s.Yazilan[0] != "wasm/vision_wasm_internal.wasm" { // yalniz bozuk dosya yeniden cikarilir
		t.Fatalf("onarım: %+v %v", s, err)
	}
	// Sunumda yeniden dogrulama: sunulmadan once bozulan dosya sunulmaz.
	d, _ := s.Depo.Bul("hand_landmarker.task")
	model := filepath.Join(dizin, "hand_landmarker.task")
	mv, _ := os.ReadFile(model)
	mv[0] ^= 1
	os.WriteFile(model, mv, 0o600)
	if f, err := s.Depo.Ac(d); err == nil {
		f.Close()
		t.Error("bozuk model açıldı")
	}
}

func TestVarlikKurcalanmisKaynak(t *testing.T) {
	b, k, _ := sahteBildirim(t)
	k.paket = append([]byte(nil), k.paket...)
	k.paket[len(k.paket)/2] ^= 0x55 // ayni boyut, farkli icerik
	dizin := filepath.Join(t.TempDir(), "depo")
	_, err := Hazirla(context.Background(), HazirlaAyari{Dizin: dizin, Bildirim: b})
	if err == nil || !strings.Contains(err.Error(), "SHA-256") {
		t.Fatalf("kurcalanmış paket: %v", err)
	}
	girdiler, _ := os.ReadDir(dizin)
	for _, g := range girdiler {
		if !g.IsDir() {
			t.Errorf("kurcalanmış paketten dosya kaldı: %s", g.Name())
		}
	}
	// Model kaynagi baska icerik donerse dosya yazilmaz.
	b2, k2, _ := sahteBildirim(t)
	k2.model = bytes.Repeat([]byte("ledom"), 3000)
	_, err = Hazirla(context.Background(), HazirlaAyari{Dizin: filepath.Join(t.TempDir(), "d2"), Bildirim: b2})
	if err == nil || !strings.Contains(err.Error(), "hand_landmarker.task") {
		t.Errorf("kurcalanmış model: %v", err)
	}
	// Guvensiz yol bildirimi reddedilir.
	b3 := *b2
	b3.Dosyalar = []Dosya{{Yol: "../disari.js", URL: "http://x", Boyut: 1, SHA256: "00"}}
	if _, err := Hazirla(context.Background(), HazirlaAyari{Dizin: t.TempDir(), Bildirim: &b3}); err == nil || !strings.Contains(err.Error(), "güvensiz") {
		t.Errorf("güvensiz yol: %v", err)
	}
}

func TestVarsayilanBildirim(t *testing.T) {
	b := VarsayilanBildirim
	if b.Surum != MediaPipeSurumu || !strings.Contains(b.PaketURL, "tasks-vision-"+MediaPipeSurumu+".tgz") {
		t.Errorf("sürüm uyumsuz: %+v", b)
	}
	hexRe := regexp.MustCompile(`^[0-9a-f]{64}$`)
	toplam := int64(0)
	for _, d := range b.Dosyalar {
		if err := guvenliYol(d.Yol); err != nil || !hexRe.MatchString(d.SHA256) || d.Boyut <= 0 || d.Lisans != "Apache-2.0" {
			t.Errorf("bildirim satırı: %+v (%v)", d, err)
		}
		if d.PaketIci == "" && !strings.HasPrefix(d.URL, "https://storage.googleapis.com/mediapipe-models/") {
			t.Errorf("model resmi kaynaktan değil: %s", d.URL)
		}
		toplam += d.Boyut
	}
	if toplam < 20e6 {
		t.Errorf("toplam %d bayt: beklenenden küçük", toplam)
	}
}

// ------------------------------------------------------------ sunucu

func TestSunucu(t *testing.T) {
	b, _, _ := sahteBildirim(t)
	s, err := Hazirla(context.Background(), HazirlaAyari{Dizin: t.TempDir(), Bildirim: b})
	if err != nil {
		t.Fatal(err)
	}
	srv := httptest.NewServer(Isleyici(SunucuAyari{Depo: s.Depo}))
	defer srv.Close()
	makine := strings.TrimPrefix(srv.URL, "http://")
	al := func(yol string, ust map[string]string, yontem string) *http.Response {
		r, _ := http.NewRequest(yontem, srv.URL+yol, nil)
		for k, v := range ust {
			if k == "Host" {
				r.Host = v
			} else {
				r.Header.Set(k, v)
			}
		}
		y, err := http.DefaultClient.Do(r)
		if err != nil {
			t.Fatal(err)
		}
		io.Copy(io.Discard, y.Body)
		y.Body.Close()
		return y
	}
	durumlar := []struct {
		yol, tur string
		kod      int
	}{
		{"/", "text/html; charset=utf-8", 200},
		{"/el-mantik.mjs", "text/javascript; charset=utf-8", 200},
		{"/sentetik.mjs", "text/javascript; charset=utf-8", 200},
		{"/el-bindirme.mjs", "text/javascript; charset=utf-8", 200},
		{"/bindirme.mjs", "text/javascript; charset=utf-8", 200},
		{"/bindirme.test.mjs", "", 404},
		{"/kamera.mjs", "text/javascript; charset=utf-8", 200},
		{"/el-hata.js", "text/javascript; charset=utf-8", 200},
		{"/ayar-tanim.json", "application/json", 200},
		{"/varlik/vision_bundle.mjs", "text/javascript; charset=utf-8", 200},
		{"/varlik/wasm/vision_wasm_internal.wasm", "application/wasm", 200},
		{"/varlik/hand_landmarker.task", "application/octet-stream", 200},
		{"/el-mantik.test.mjs", "", 404},
		{"/varlik/../el.go", "", 404},
		{"/varlik/yok.js", "", 404},
		{"/el.go", "", 404},
		{"/web/el.html", "", 404},
	}
	for _, d := range durumlar {
		y := al(d.yol, nil, http.MethodGet)
		if y.StatusCode != d.kod || (d.tur != "" && y.Header.Get("Content-Type") != d.tur) {
			t.Errorf("%s: %d %q", d.yol, y.StatusCode, y.Header.Get("Content-Type"))
		}
		if y.StatusCode == 200 && y.Header.Get("Cache-Control") != "no-store" {
			t.Errorf("%s önbelleğe alınabilir", d.yol)
		}
	}
	if c := al("/", nil, http.MethodGet).Header.Get("Content-Security-Policy"); !strings.Contains(c, "connect-src 'self'") || !strings.Contains(c, "default-src 'none'") {
		t.Errorf("CSP: %q", c)
	}
	if y := al("/", nil, http.MethodPost); y.StatusCode != http.StatusMethodNotAllowed {
		t.Errorf("POST: %d", y.StatusCode)
	}
	// Host denetimi.
	srv2 := httptest.NewServer(Isleyici(SunucuAyari{Makine: makine}))
	defer srv2.Close()
	r, _ := http.NewRequest(http.MethodGet, srv2.URL+"/", nil)
	r.Host = "kotu.example:80"
	if y, err := http.DefaultClient.Do(r); err != nil || y.StatusCode != http.StatusForbidden {
		t.Errorf("yabancı Host: %v %v", y, err)
	}
	// Depo yokken (sentetik) varlik yolu 404.
	if y := al("/varlik/vision_bundle.mjs", map[string]string{}, http.MethodGet); y.StatusCode != 200 {
		t.Errorf("depolu sunucu: %d", y.StatusCode)
	}
	srv3 := httptest.NewServer(Isleyici(SunucuAyari{}))
	defer srv3.Close()
	if y, _ := http.Get(srv3.URL + "/varlik/vision_bundle.mjs"); y.StatusCode != 404 {
		t.Errorf("deposuz: %d", y.StatusCode)
	}
}

func TestEylemOzeti(t *testing.T) {
	g := EylemOzeti([]Eylem{{T: "bas", D: "sol"}, {T: "tekerlek", DY: -10}, {T: "tekerlek", DY: -20}, {T: "tekerlek", DY: 30}, {T: "birak", D: "sol"}, {T: "zoom"}})
	if strings.Join(g, ",") != "bas:sol,tekerlek-,tekerlek+,birak:sol,zoom" {
		t.Errorf("özet: %v", g)
	}
}

// ------------------------------------------------------------ JS

// TestJSMantik, sayfanin saf islevlerinin Node sinamalarini kosar (Node 18+
// yoksa atlanir).
func TestJSMantik(t *testing.T) {
	node, err := exec.LookPath("node")
	if err != nil {
		t.Skip("node bulunamadı; JS sınamaları atlandı (node --test ajan/el/web/el-mantik.test.mjs ajan/el/web/el-hareket.test.mjs ajan/el/web/bindirme.test.mjs ajan/el/web/kamera.test.mjs)")
	}
	out, err := exec.Command(node, "--version").Output()
	if err != nil {
		t.Skipf("node --version: %v", err)
	}
	if m := regexp.MustCompile(`^v(\d+)`).FindSubmatch(out); m == nil {
		t.Skipf("node sürümü okunamadı: %q", out)
	} else if n, _ := strconv.Atoi(string(m[1])); n < 18 {
		t.Skipf("node %s: 18+ gerekir", strings.TrimSpace(string(out)))
	}
	cmd := exec.Command(node, "--test", filepath.Join("web", "el-mantik.test.mjs"), filepath.Join("web", "el-hareket.test.mjs"), filepath.Join("web", "bindirme.test.mjs"), filepath.Join("web", "kamera.test.mjs"))
	var cikti bytes.Buffer
	cmd.Stdout, cmd.Stderr = &cikti, &cikti
	done := make(chan error, 1)
	if err := cmd.Start(); err != nil {
		t.Fatal(err)
	}
	go func() { done <- cmd.Wait() }()
	select {
	case err = <-done:
	case <-time.After(2 * time.Minute):
		cmd.Process.Kill()
		err = <-done
		t.Fatal("node sınamaları 2 dk içinde bitmedi")
	}
	if err != nil {
		t.Fatalf("node sınamaları başarısız: %v\n%s", err, cikti.String())
	}
	if m := regexp.MustCompile(`(?m)^ℹ pass (\d+)`).FindStringSubmatch(cikti.String()); m != nil {
		t.Logf("node: %s sınama geçti", m[1])
	}
}

func TestDugmeBolgesiGecerli(t *testing.T) {
	iyi := DugmeBolgesi{X: 338.5, Y: 11, Genislik: 62, Yukseklik: 24, DPR: 1.25}
	if !iyi.Gecerli() {
		t.Fatalf("gecerli bolge reddedildi: %+v", iyi)
	}
	bozuk := []func(*DugmeBolgesi){
		func(b *DugmeBolgesi) { b.Genislik = 0 },
		func(b *DugmeBolgesi) { b.Yukseklik = -1 },
		func(b *DugmeBolgesi) { b.Genislik = 1000 },
		func(b *DugmeBolgesi) { b.Yukseklik = 500 },
		func(b *DugmeBolgesi) { b.DPR = 0 },
		func(b *DugmeBolgesi) { b.DPR = 20 },
		func(b *DugmeBolgesi) { b.X = math.NaN() },
		func(b *DugmeBolgesi) { b.Y = math.Inf(1) },
		func(b *DugmeBolgesi) { b.X = -5000 },
	}
	for i, f := range bozuk {
		b := iyi
		f(&b)
		if b.Gecerli() {
			t.Errorf("%d: bozuk bolge kabul edildi: %+v", i, b)
		}
	}
}
