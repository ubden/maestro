package merkez

import (
	"fmt"
	"sort"
	"strings"

	"github.com/ubden/maestro/masatunel"
)

// VarsayilanMasaIzinleri, masa tunelinin panele iletebildigi yollarin
// varsayilan listesidir. Panelin (sunucu/pi/panel/panel.py) yollarindan ve
// konsol sayfasinin (index.html, app.js, konsol.js) istekleriyle
// cikarilmistir; ayrinti ajan/MASA-TASARIM.md "Izin listesi".
//
// Bicim: ";" ile ayrilmis "<YONTEMLER> <YOL>" girdileri. YONTEMLER virgulle
// ayrilir: GET, HEAD, POST, PUT, PATCH, DELETE ve WS (WebSocket el
// sikismasi). YOL tam yoldur; "/*" ile biterse onektir (en az bir harf daha
// ister). Listede olmayan yol 404, yolu olup yontemi olmayan istek 405 alir.
const VarsayilanMasaIzinleri = "GET,HEAD /;" +
	" GET,HEAD /app.js; GET,HEAD /konsol.js; GET,HEAD /pencere.js; GET,HEAD /posta.js; GET,HEAD /ag.js;" +
	" GET,HEAD /three.module.min.js;" +
	" GET,HEAD /vad/*; GET,HEAD /pwa/*;" +
	" GET /api/durum; POST /api/stt-token;" +
	" WS /ws;" +
	" GET,HEAD,POST /masa/*"

// YontemWS, izin listesinde WebSocket el sikismasinin adidir.
const YontemWS = "WS"

var masaYontemleri = map[string]bool{"GET": true, "HEAD": true, "POST": true, "PUT": true, "PATCH": true, "DELETE": true, YontemWS: true}

// masaKurali, izin listesinin tek girdisidir.
type masaKurali struct {
	yontemler map[string]bool
	yol       string // onek ise "/" ile biter
	onek      bool
}

func (k masaKurali) String() string {
	var y []string
	for a := range k.yontemler {
		y = append(y, a)
	}
	sort.Strings(y)
	yol := k.yol
	if k.onek {
		yol += "*"
	}
	return strings.Join(y, ",") + " " + yol
}

// masaIzinleriCoz, izin listesi metnini cozer.
func masaIzinleriCoz(metin string) ([]masaKurali, error) {
	var kurallar []masaKurali
	for _, girdi := range strings.Split(metin, ";") {
		girdi = strings.TrimSpace(girdi)
		if girdi == "" {
			continue
		}
		alan := strings.Fields(girdi)
		if len(alan) != 2 {
			return nil, fmt.Errorf("masa izin girdisi bozuk (\"YÖNTEMLER YOL\" beklenir): %q", girdi)
		}
		k := masaKurali{yontemler: map[string]bool{}}
		for _, y := range strings.Split(alan[0], ",") {
			y = strings.ToUpper(strings.TrimSpace(y))
			if !masaYontemleri[y] {
				return nil, fmt.Errorf("masa izin girdisinde bilinmeyen yöntem %q: %q", y, girdi)
			}
			k.yontemler[y] = true
		}
		yol := alan[1]
		if s, ok := strings.CutSuffix(yol, "/*"); ok {
			k.onek = true
			yol = s + "/"
		}
		if !masatunel.YolGecerli(yol) {
			return nil, fmt.Errorf("masa izin girdisinde geçersiz yol: %q", girdi)
		}
		k.yol = yol
		kurallar = append(kurallar, k)
	}
	if len(kurallar) == 0 {
		return nil, fmt.Errorf("masa izin listesi boş")
	}
	return kurallar, nil
}

// masaIzni, yontem ve yol icin karari verir: yolVar (yol listede), izinli
// (yontem de izinli).
func masaIzni(kurallar []masaKurali, yontem, yol string) (yolVar, izinli bool) {
	for _, k := range kurallar {
		eslesti := k.yol == yol
		if k.onek {
			eslesti = strings.HasPrefix(yol, k.yol) && len(yol) > len(k.yol)
		}
		if !eslesti {
			continue
		}
		yolVar = true
		if k.yontemler[yontem] {
			return true, true
		}
	}
	return yolVar, false
}
