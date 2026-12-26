package main

import (
	"bytes"
	"net/http"
	"net/http/httptest"
	"regexp"
	"strconv"
	"strings"

	"github.com/ubden/maestro/masatunel"
)

// Uretimde merkezle ajan arasinda Cloudflare olabilir ve alan adinda Rocket
// Loader acik olabilir. --cloudflare yerel yiginin merkezinin onune Rocket
// Loader'in HTML yeniden yazimini benzeten bir katman koyar:
//
//	rocket  Cache-Control'da no-transform yoksa text/html yanitlarini yeniden
//	        yazar (Cloudflare'in davranisi; duzeltilmis merkez no-transform
//	        yollar, sayfa degismeden gecer)
//	eski    duzeltmeden onceki merkezi benzetir: no-transform ve govde ozeti
//	        basligini siler, sonra yeniden yazar (0.5.0'daki ariza)
//	zorla   no-transform'a uymayan ara katman: ozeti birakir, yine de yazar
//	        (vekilin ozet denetimi yakalamali)
//
// WebSocket el sikismalari dokunulmadan gecer.

// rocketTuru, Cloudflare'in betik turune ekledigi sayfa basina rastgele onektir.
const rocketTuru = "4f3c2a1b9d8e7f6a5b4c3d2e"

var betikEtiketi = regexp.MustCompile(`(?is)<script\b([^>]*)>`)
var turOzniteligi = regexp.MustCompile(`(?is)\btype\s*=\s*("[^"]*"|'[^']*'|[^\s>]+)`)

// rocketYaz, Rocket Loader'in HTML'e yaptigini yapar: klasik ve modul
// betiklerin turunu "<onek>-text/javascript" / "<onek>-module" yapar ve
// yukleyiciyi /cdn-cgi/'den isteyen etiketi </body>'den once ekler.
func rocketYaz(html []byte) []byte {
	out := betikEtiketi.ReplaceAllFunc(html, func(etiket []byte) []byte {
		ic := betikEtiketi.FindSubmatch(etiket)[1]
		tur := ""
		if m := turOzniteligi.FindSubmatch(ic); m != nil {
			tur = strings.ToLower(strings.Trim(string(m[1]), `"'`))
		}
		var yeni string
		switch tur {
		case "", "text/javascript", "application/javascript":
			yeni = rocketTuru + "-text/javascript"
		case "module":
			yeni = rocketTuru + "-module"
		default:
			return etiket // JSON, importmap...: dokunulmaz
		}
		ic2 := turOzniteligi.ReplaceAll(ic, nil)
		return []byte(`<script type="` + yeni + `"` + string(ic2) + `>`)
	})
	yukleyici := []byte(`<script src="/cdn-cgi/scripts/7d0fa10a/cloudflare-static/rocket-loader.min.js" data-cf-settings="` + rocketTuru + `-|49" defer></script>`)
	if i := bytes.LastIndex(bytes.ToLower(out), []byte("</body>")); i >= 0 {
		return append(append(append([]byte{}, out[:i]...), yukleyici...), out[i:]...)
	}
	return append(out, yukleyici...)
}

func donusumYok(h http.Header) bool {
	for _, v := range h.Values("Cache-Control") {
		for _, p := range strings.Split(v, ",") {
			if strings.EqualFold(strings.TrimSpace(p), "no-transform") {
				return true
			}
		}
	}
	return false
}

// cloudflareBenzeri, ic isleyicinin onune --cloudflare katmanini koyar.
func cloudflareBenzeri(ic http.Handler, kip string, yaz func(string, ...any)) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if masatunel.WebSocketMi(r) {
			ic.ServeHTTP(w, r)
			return
		}
		k := httptest.NewRecorder()
		ic.ServeHTTP(k, r)
		y := k.Result()
		govde := k.Body.Bytes()
		h := y.Header.Clone()
		if kip == "eski" {
			// Duzeltmeden onceki merkez: no-transform ve ozet yoktu.
			var cc []string
			for _, v := range h.Values("Cache-Control") {
				for _, p := range strings.Split(v, ",") {
					if p = strings.TrimSpace(p); p != "" && !strings.EqualFold(p, "no-transform") {
						cc = append(cc, p)
					}
				}
			}
			h.Del("Cache-Control")
			if len(cc) > 0 {
				h.Set("Cache-Control", strings.Join(cc, ", "))
			}
			h.Del(masatunel.GovdeOzetiBasligi)
		}
		tur := strings.ToLower(h.Get("Content-Type"))
		if y.StatusCode == http.StatusOK && strings.HasPrefix(tur, "text/html") && (kip == "zorla" || !donusumYok(h)) {
			govde = rocketYaz(govde)
			h.Set("Content-Length", strconv.Itoa(len(govde)))
			yaz("cloudflare-benzeri (%s): %s yeniden yazıldı (Rocket Loader)", kip, r.URL.Path)
		} else if strings.HasPrefix(tur, "text/html") {
			yaz("cloudflare-benzeri (%s): %s dokunulmadı (no-transform)", kip, r.URL.Path)
		}
		for ad, v := range h {
			w.Header()[ad] = v
		}
		w.WriteHeader(y.StatusCode)
		_, _ = w.Write(govde)
	})
}
