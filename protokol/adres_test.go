package protokol

import (
	"net/http"
	"net/url"
	"strings"
	"testing"
)

func TestMerkezAdresi(t *testing.T) {
	for ham, beklenen := range map[string]string{
		" https://maestro.ornek.com/pwa/ajan/ ": "https://maestro.ornek.com/pwa/ajan",
		"https://maestro.ornek.com":             "https://maestro.ornek.com",
		"HTTPS://maestro.ornek.com:8443/":       "https://maestro.ornek.com:8443",
		"https://192.0.2.10/pwa/ajan":           "https://192.0.2.10/pwa/ajan",
		"https://maestro.ornek.com/a%2Fb/":      "https://maestro.ornek.com/a/b",
		"http://127.0.0.1:8085/pwa/ajan":        "http://127.0.0.1:8085/pwa/ajan",
		"http://127.0.0.2:8085":                 "http://127.0.0.2:8085",
		"http://[::1]:8085/pwa/ajan":            "http://[::1]:8085/pwa/ajan",
		"http://localhost:8085/":                "http://localhost:8085",
	} {
		u, err := MerkezAdresi(ham)
		if err != nil || u.String() != beklenen {
			t.Errorf("%q -> %v %v, beklenen %s", ham, u, err, beklenen)
		}
	}
	for _, kotu := range []string{
		"", "maestro.ornek.com", "ftp://x/y", "ws://x", "https:", "https:///yol", "https://:8443/yol",
		"http://maestro.ornek.com/pwa/ajan", "http://maestro.ornek.com:8085",
		"http://192.168.1.10:8085", "http://10.0.0.5", "http://[fd00::1]:8085", // ozel ag istisnasi yok
		"http://localhost.ornek.com/pwa/ajan", "http://127.0.0.1.ornek.com", "http://0.0.0.0:8085",
		"http://127.0.0.1:x@maestro.ornek.com", "http://127.0.0.1:80@maestro.ornek.com/",
		"https://kullanici:gizliparola@maestro.ornek.com", "https://maestro.ornek.com/?a=gizliparola", "https://maestro.ornek.com/?",
		"https://maestro.ornek.com/#gizliparola", "https://maestro.ornek.com/\nx",
	} {
		u, err := MerkezAdresi(kotu)
		if err == nil {
			t.Errorf("%q reddedilmeliydi: %v", kotu, u)
		} else if strings.Contains(err.Error(), "gizliparola") {
			t.Errorf("hata metni gizli değeri yazdı: %v", err)
		}
	}
}

func TestYonlendirmeDenetimi(t *testing.T) {
	istek := func(ham string) *http.Request {
		u, err := url.Parse(ham)
		if err != nil {
			t.Fatal(err)
		}
		return &http.Request{URL: u}
	}
	for _, d := range []struct {
		ilk, hedef string
		gecer      bool
	}{
		{"https://maestro.ornek.com/pwa/ajan/kayit", "https://maestro.ornek.com/yeni/kayit", true},
		{"https://maestro.ornek.com/a", "https://MAESTRO.ornek.com:443/b", true},
		{"https://maestro.ornek.com/a", "http://maestro.ornek.com/a", false},
		{"https://maestro.ornek.com/a", "https://baska.ornek.com/a", false},
		{"https://maestro.ornek.com/a", "https://alt.maestro.ornek.com/a", false}, // Go basligi alt alana tasirdi
		{"https://maestro.ornek.com/a", "https://maestro.ornek.com:8443/a", false},
		{"http://127.0.0.1:8085/a", "http://127.0.0.1:8085/b", true},
		{"http://127.0.0.1:8085/a", "http://127.0.0.1:9000/a", false},
		{"http://127.0.0.1:8085/a", "http://maestro.ornek.com/a", false},
	} {
		err := YonlendirmeDenetimi(istek(d.hedef), []*http.Request{istek(d.ilk)})
		if (err == nil) != d.gecer {
			t.Errorf("%s -> %s: %v, geçmeli: %v", d.ilk, d.hedef, err, d.gecer)
		}
	}
	via := []*http.Request{istek("https://maestro.ornek.com/1")}
	for n := 1; n <= enCokYonlendirme; n++ {
		if err := YonlendirmeDenetimi(istek("https://maestro.ornek.com/x"), via); err != nil {
			t.Fatalf("%d. yönlendirme geçmeli: %v", n, err)
		}
		via = append(via, istek("https://maestro.ornek.com/x"))
	}
	if YonlendirmeDenetimi(istek("https://maestro.ornek.com/x"), via) == nil {
		t.Fatalf("%d. yönlendirme durmalı", enCokYonlendirme+1)
	}
}
