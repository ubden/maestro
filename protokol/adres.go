package protokol

import (
	"errors"
	"fmt"
	"net"
	"net/http"
	"net/url"
	"strings"
)

// enCokYonlendirme, merkeze giden istekte izlenen en cok yonlendirme sayisidir.
const enCokYonlendirme = 3

// GeriDonguKonagi, konagin (portsuz) bu cihazin kendisi (localhost ya da geri
// dongu IP'si) olup olmadigini soyler.
func GeriDonguKonagi(konak string) bool {
	ip := net.ParseIP(konak)
	return strings.EqualFold(konak, "localhost") || (ip != nil && ip.IsLoopback())
}

// MerkezAdresi, merkez (ya da S3) taban adresini dogrular ve sondaki "/"
// isaretini atar. Uzak konaga yalniz https; duz http yalniz geri dongude
// gecer: eslestirme kodu, belirtec ve gorevler agda acik gitmesin. Kullanici
// bilgisi, sorgu ve parca reddedilir. Ozel ag istisnasi yoktur; ev agindaki
// merkezin onune TLS'li bir vekil konur. Hata metni adresi degil en cok
// konagi yazar (adreste parola olabilir).
func MerkezAdresi(ham string) (*url.URL, error) {
	u, err := url.Parse(strings.TrimSpace(ham))
	if err != nil || u.Hostname() == "" {
		return nil, errors.New("merkez adresi geçersiz (örnek: https://maestro.ornek.com/pwa/ajan)")
	}
	if u.User != nil || u.RawQuery != "" || u.ForceQuery || u.Fragment != "" {
		return nil, errors.New("merkez adresinde kullanıcı bilgisi, sorgu ya da parça olamaz")
	}
	switch u.Scheme {
	case "https":
	case "http":
		if !GeriDonguKonagi(u.Hostname()) {
			return nil, fmt.Errorf("uzak adrese yalnız https ile gidilir (%s)", u.Host)
		}
	default:
		return nil, errors.New("merkez adresi https ile başlamalı")
	}
	u.Path = strings.TrimRight(u.Path, "/")
	u.RawPath = ""
	return u, nil
}

// YonlendirmeDenetimi, merkeze kod ya da belirtec tasiyan istemcinin
// CheckRedirect islevidir: hedef ilk istekle ayni konakta (port dahil) ve
// https degilse (geri dongudeki duz http merkez kendi icinde yonlendirebilir)
// durur. Go, Authorization basligini yalniz konak degisince siler; ayni
// konakta https'ten http'ye inen yonlendirmede baslik kalirdi.
func YonlendirmeDenetimi(req *http.Request, via []*http.Request) error {
	if len(via) == 0 {
		return nil
	}
	ilk := via[0].URL
	if !ayniKonak(req.URL, ilk) || (req.URL.Scheme != "https" && req.URL.Scheme != ilk.Scheme) {
		return fmt.Errorf("adres başka bir yere yönlendiriyor (%s://%s); merkez adresi olarak son adresi yazın", req.URL.Scheme, req.URL.Host)
	}
	if len(via) > enCokYonlendirme {
		return errors.New("adres çok fazla yönlendiriyor; merkez adresi olarak son adresi yazın")
	}
	return nil
}

// ayniKonak, iki adresin konak adini ve portunu karsilastirir. Varsayilan
// port semaya gore degil bos olarak sayilir: http -> https gecisinde 80 ile
// 443 ayni konaktir.
func ayniKonak(a, b *url.URL) bool {
	port := func(u *url.URL) string {
		p := u.Port()
		if (u.Scheme == "https" && p == "443") || (u.Scheme == "http" && p == "80") {
			return ""
		}
		return p
	}
	return strings.EqualFold(a.Hostname(), b.Hostname()) && port(a) == port(b)
}
