package istemci

import (
	"os"
	"os/user"
	"runtime"
	"strings"

	"github.com/ubden/maestro/protokol"
)

// BilgiTopla, ajanin merkeze bildirdigi cihaz bilgisini derler (claude
// ikilisi PATH'te ve bilinen yerlerde aranir).
func BilgiTopla() protokol.Bilgi {
	return bilgiTopla(ClaudeBul())
}

// bilgi, bu ajanin ayarlariyla (Ayar.Claude) cihaz bilgisini derler.
func (i *Istemci) bilgi() protokol.Bilgi {
	b := bilgiTopla(i.claudeYolu())
	for _, y := range i.OturumYetenekleri() {
		b.Yetenekler = append(b.Yetenekler, y)
	}
	i.tvYetenegi(&b) // Asama 10
	// izinler cercevesini ve masa_izin_yok'u taniyor (merkez
	// masa izni kapaliyken bu ajana masa_yok yerine masa_izin_yok verir).
	b.Yetenekler = append(b.Yetenekler, protokol.YetenekIzin)
	return b
}

// OturumYetenekleri (Asama 9), OturumGorevleri'nin gerektirdigi yeteneklerdir
// (sirali, yinelenmeden); OturumIsleri kapaliysa bostur. Oturum parcasi
// bunlari servise merhaba'da bildirir.
func (i *Istemci) OturumYetenekleri() []string {
	if !i.ayar.OturumIsleri {
		return nil
	}
	var l []string
	gorulen := map[string]bool{}
	for _, tur := range []string{protokol.TurEkranGoruntusu, protokol.TurPencereler, protokol.TurPencere, protokol.TurFare, protokol.TurKlavye, protokol.TurKisayol, protokol.TurBildirim, protokol.TurTarayici, protokol.TurOgeler, protokol.TurAdimlar} {
		if y, var_ := i.ayar.OturumGorevleri[tur]; !var_ || y == nil {
			continue
		}
		if g := protokol.GerekenYetenek(tur); g != "" && !gorulen[g] {
			gorulen[g] = true
			l = append(l, g)
		}
	}
	return l
}

// bilgiTopla, cihaz bilgisini derler. Yetenek yalniz bu surumde gercekten
// yurutulebiliyorsa bildirilir: claude yalniz ikili bulunduysa.
func bilgiTopla(claude string) protokol.Bilgi {
	yetenekler := []string{protokol.YetenekKabuk, protokol.YetenekKabukGizli}
	if claude != "" {
		yetenekler = append(yetenekler, protokol.YetenekClaude)
	}
	yetenekler = append(yetenekler, protokol.YetenekDosya, protokol.YetenekWol, protokol.YetenekYokla)
	b := protokol.Bilgi{
		OS:         runtime.GOOS,
		Arch:       runtime.GOARCH,
		Yetenekler: yetenekler,
		Ag:         agArayuzleri(),
	}
	b.Uyanma = uyanmaTopla(b.Ag)
	if host, err := os.Hostname(); err == nil {
		b.Host = host
	}
	b.Kullanici = kullaniciAdi()
	return b
}

func kullaniciAdi() string {
	if k, err := user.Current(); err == nil && k.Username != "" {
		ad := k.Username
		// Windows "ALAN\kullanici" verir; yalniz kullanici adi yeter.
		if i := strings.LastIndexByte(ad, '\\'); i >= 0 {
			ad = ad[i+1:]
		}
		return ad
	}
	for _, d := range []string{"USER", "USERNAME", "LOGNAME"} {
		if v := os.Getenv(d); v != "" {
			return v
		}
	}
	return ""
}
