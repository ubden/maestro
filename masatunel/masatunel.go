// Paket masatunel, masa tunelinin (Asama 7.3) iki ucunun, tepsi vekili
// (ajan/masavekil) ile merkezin (sunucu/merkez) ortak kurallaridir: istek
// hedefinin (yol ve sorgu) denetimi, iletilen basliklarin izin listeleri ve
// iki WebSocket arasinda sinirli, iki yonlu ileti aktarimi.
//
// Yol kurali bilerek dardir: panelin masa sayfasinin istedigi butun yollar
// yalniz [A-Za-z0-9-._~/] harflerinden olusur. Yuzde kodlamasi (%2e%2e,
// %2f...), ters bolu, cift bolu, "." ve ".." bolumleri, nokta ile baslayan
// (gizli) bolumler, mutlak bicimli hedef (http://...) ve asiri uzun yol
// reddedilir. Boylece Go'nun, aiohttp'nin ve Windows'un yol cozumlemesi
// arasindaki farklar (yol gecisi) hicbir zaman devreye girmez: iletilen yol,
// denetlenen yolun bayti baytina aynisidir.
package masatunel

import (
	"net/http"
	"strings"
)

const (
	// EnUzunYol, kabul edilen en uzun yoldur (bayt).
	EnUzunYol = 256
	// EnUzunSorgu, kabul edilen en uzun sorgudur (bayt, "?" haric).
	EnUzunSorgu = 256
)

// yolHarfi, yolda izin verilen harflerdir (RFC 3986 "unreserved" ve "/").
func yolHarfi(c byte) bool {
	return c >= 'a' && c <= 'z' || c >= 'A' && c <= 'Z' || c >= '0' && c <= '9' ||
		c == '-' || c == '.' || c == '_' || c == '~' || c == '/'
}

// sorguHarfi, sorguda izin verilen harflerdir (unreserved, "=" ve "&").
func sorguHarfi(c byte) bool {
	return c >= 'a' && c <= 'z' || c >= 'A' && c <= 'Z' || c >= '0' && c <= '9' ||
		c == '-' || c == '.' || c == '_' || c == '~' || c == '=' || c == '&'
}

// HedefBol, sunucunun aldigi ham istek hedefini (http.Request.RequestURI)
// yol ve sorguya ayirir. Mutlak bicimli ("http://..."), yildizli ("*") ve
// "/" ile baslamayan hedef reddedilir. Parca (#) ham hedefte olmamalidir.
func HedefBol(hedef string) (yol, sorgu string, ok bool) {
	if !strings.HasPrefix(hedef, "/") || strings.HasPrefix(hedef, "//") || strings.ContainsRune(hedef, '#') {
		return "", "", false
	}
	yol, sorgu, _ = strings.Cut(hedef, "?")
	return yol, sorgu, true
}

// YolGecerli, yolun tunelden iletilebilir olup olmadigini soyler: "/" ile
// baslar, en cok EnUzunYol bayt, yalniz izinli harfler, bos bolum yok (tek
// istisna: kok "/" ve sondaki tek bolu), "." ve ".." ya da nokta ile baslayan
// bolum yok.
func YolGecerli(yol string) bool {
	if len(yol) == 0 || len(yol) > EnUzunYol || yol[0] != '/' {
		return false
	}
	for i := 0; i < len(yol); i++ {
		if !yolHarfi(yol[i]) {
			return false
		}
	}
	if yol == "/" {
		return true
	}
	bolumler := strings.Split(yol[1:], "/")
	for i, b := range bolumler {
		if b == "" {
			if i == len(bolumler)-1 {
				continue // sondaki bolu (/masa/)
			}
			return false // cift bolu
		}
		if b[0] == '.' {
			return false // ".", "..", gizli dosya
		}
	}
	return true
}

// SorguGecerli, sorgunun (bos olabilir) iletilebilir olup olmadigini soyler.
func SorguGecerli(sorgu string) bool {
	if len(sorgu) > EnUzunSorgu {
		return false
	}
	for i := 0; i < len(sorgu); i++ {
		if !sorguHarfi(sorgu[i]) {
			return false
		}
	}
	return true
}

// IstekBasliklari, sayfadan merkeze ve merkezden panele iletilen istek
// basliklaridir (izin listesi). Listede olmayan her baslik atilir: Cookie,
// Authorization, Origin, Referer, Cf-*, X-Forwarded-*, X-Maestro-*, butun
// atlamali (hop-by-hop) basliklar ve Accept-Encoding (sikistirma uctan uca
// kapali; govde oldugu gibi akar).
var IstekBasliklari = []string{
	"Accept", "Accept-Language", "Cache-Control", "Content-Type",
	"If-Modified-Since", "If-None-Match", "Pragma", "Range", "User-Agent",
}

// YanitBasliklari, panelden merkeze ve merkezden sayfaya iletilen yanit
// basliklaridir (izin listesi). Set-Cookie, Location, atlamali basliklar ve
// sunucuya ozel basliklar atilir.
var YanitBasliklari = []string{
	"Accept-Ranges", "Cache-Control", "Content-Encoding", "Content-Language", "Content-Length",
	"Content-Range", "Content-Type", "ETag", "Expires", "Last-Modified", "Vary", "X-Content-Type-Options",
}

// BaslikKopyala, kaynaktaki izinli basliklari hedefe ekler.
func BaslikKopyala(hedef, kaynak http.Header, izinli []string) {
	for _, ad := range izinli {
		for _, v := range kaynak.Values(ad) {
			hedef.Add(ad, v)
		}
	}
}

// WebSocketMi, istegin WebSocket el sikismasi olup olmadigini soyler.
func WebSocketMi(r *http.Request) bool {
	return r.Method == http.MethodGet && strings.EqualFold(r.Header.Get("Upgrade"), "websocket") &&
		baslikJetonu(r.Header, "Connection", "upgrade")
}

func baslikJetonu(h http.Header, ad, jeton string) bool {
	for _, v := range h.Values(ad) {
		for _, p := range strings.Split(v, ",") {
			if strings.EqualFold(strings.TrimSpace(p), jeton) {
				return true
			}
		}
	}
	return false
}
