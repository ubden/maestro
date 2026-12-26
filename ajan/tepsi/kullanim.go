package tepsi

import (
	"fmt"
	"time"
)

// Asama 9: tepsinin "Maestro bu bilgisayari kullaniyor" bolumu. Bu dosya
// isletim sisteminden bagimsizdir (metinler); menu tepsi_windows.go'da.

// KullanimGosterim, ekran ve girdi gorevlerinin tepside gosterilen durumudur.
type KullanimGosterim struct {
	// Kullaniyor, su an bir fare/klavye/kisayol/pencere gorevi suruyor.
	Kullaniyor bool
	Tur        string // fare | klavye | kisayol | pencere
	Ozet       string // gizli metin icermez ("yaz: 12 karakter (metin gizli)")
	SonGirdi   time.Time
	SonEkran   time.Time
	EkranAlani string
}

// KullanimAyari, tepsinin kullanim bolumudur; Ayar.Kullanim nil ise yoktur.
type KullanimAyari struct {
	Gosterimler <-chan KullanimGosterim
}

var turAdi = map[string]string{"fare": "fare", "klavye": "klavye", "kisayol": "kısayol", "pencere": "pencere", "adimlar": "adımlar"}

// kullanimMetinleri, menunun iki satiridir: durum ve son ekran goruntusu.
func kullanimMetinleri(g *KullanimGosterim) (durum, ekran string) {
	durum, ekran = "Maestro bu bilgisayarı kullanmıyor", "Son ekran görüntüsü: -"
	if g == nil {
		return durum, ekran
	}
	switch {
	case g.Kullaniyor:
		durum = "● Maestro bu bilgisayarı kullanıyor"
		if t := turAdi[g.Tur]; t != "" {
			durum += " (" + t + ")"
		}
	case !g.SonGirdi.IsZero():
		durum = "Maestro son kullanım: " + saatYaz(g.SonGirdi)
	}
	if !g.SonEkran.IsZero() {
		ekran = fmt.Sprintf("Son ekran görüntüsü: %s", saatYaz(g.SonEkran))
		if g.EkranAlani != "" {
			ekran += " · " + g.EkranAlani
		}
	}
	return durum, ekran
}

// kullanimIpucu, simgenin ipucuna eklenen kisa metindir (bossa eklenmez).
func kullanimIpucu(g *KullanimGosterim) string {
	if g == nil {
		return ""
	}
	if g.Kullaniyor {
		return "Maestro bu bilgisayarı kullanıyor"
	}
	if !g.SonEkran.IsZero() && time.Since(g.SonEkran) < 10*time.Minute {
		return "ekran görüntüsü alındı " + saatYaz(g.SonEkran)
	}
	return ""
}

func saatYaz(t time.Time) string {
	if t.IsZero() {
		return "-"
	}
	return t.Local().Format("15:04:05")
}
