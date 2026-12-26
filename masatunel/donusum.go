package masatunel

import (
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"mime"
	"strings"
)

// Asama 7.5 duzeltmesi: merkezle vekil arasindaki ara katman
// (Cloudflare) HTML yanitlarini degistirebilir. Rocket Loader
// acik bir zonda her <script>'in turunu degistirip calistirmayi sayfanin
// kokeninden /cdn-cgi/... ile yukledigi kendi yukleyicisine birakiyor. Masa
// sayfasinin kokeni tepsi vekilidir (127.0.0.1), yukleyici orada yoktur: hicbir
// betik calismaz (masa kipi bayragi konmaz → opak konsol gorunumu; konsol.js
// baglanmaz → WebSocket hic acilmaz). Iki onlem:
//
//   - Merkez masa agacindaki her yanita Cache-Control: no-transform ekler
//     (Cloudflare bu yonergeyle Rocket Loader, e-posta gizleme ve benzeri
//     govde degisikliklerini uygulamaz).
//   - Merkez HTML ve JavaScript yanitlarinin govde ozetini GovdeOzetiBasligi'na
//     yazar; vekil govdeyi ozetle karsilastirir, uymazsa sayfaya vermez.

// GovdeOzetiBasligi, merkezin panelden aldigi govdenin SHA-256 ozetidir
// ("sha256=<64 onaltilik>"); yalniz HTML ve JavaScript yanitlarinda, govde
// OzetSiniri'ni asmiyorsa.
const GovdeOzetiBasligi = "X-Maestro-Govde-Ozeti"

// OzetSiniri, ozeti hesaplanan (bellege alinan) en buyuk govdedir.
const OzetSiniri = 8 << 20

// DonusumYok, Cache-Control degerine no-transform ekler (zaten varsa ayni
// degeri dondurur).
func DonusumYok(cc string) string {
	for _, p := range strings.Split(cc, ",") {
		if strings.EqualFold(strings.TrimSpace(p), "no-transform") {
			return cc
		}
	}
	if strings.TrimSpace(cc) == "" {
		return "no-transform"
	}
	return cc + ", no-transform"
}

// OzetliTur, govde ozeti tasiyan icerik turleridir: HTML ve JavaScript.
func OzetliTur(icerikTuru string) bool {
	t, _, err := mime.ParseMediaType(icerikTuru)
	if err != nil {
		return false
	}
	switch t {
	case "text/html", "text/javascript", "application/javascript", "application/x-javascript", "application/ecmascript", "text/ecmascript":
		return true
	}
	return false
}

// OzetDegeri, govdenin GovdeOzetiBasligi degeridir.
func OzetDegeri(govde []byte) string {
	o := sha256.Sum256(govde)
	return "sha256=" + hex.EncodeToString(o[:])
}

// donusumIzleri, HTML'de ara katman degisikliginin izleridir (Cloudflare
// Rocket Loader, e-posta gizleme, Web Analytics betigi).
var donusumIzleri = [][]byte{
	[]byte("/cdn-cgi/"),
	[]byte("-text/javascript\""),
	[]byte("-module\""),
	[]byte("data-cf-settings"),
	[]byte("rocket-loader"),
	[]byte("cloudflareinsights"),
}

// HTMLDonusmus, HTML govdesinde ara katman degisikliginin izi varsa izi
// dondurur (ozet basligi olmayan eski merkezde ucuz denetim).
func HTMLDonusmus(govde []byte) (string, bool) {
	for _, iz := range donusumIzleri {
		if bytes.Contains(govde, iz) {
			return string(iz), true
		}
	}
	return "", false
}
