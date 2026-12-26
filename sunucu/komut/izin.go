package komut

import (
	"context"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"os/user"
	"strings"

	"github.com/ubden/maestro/protokol"
)

// Ajan izinleri: bu ajandan Maestro'ya soz/komut gelebilir mi
// (masa), cift alkisla dinleme (dinleme), kamerayla el kontrolu (el).
// Maestro'nun ajani yonetmesi bu izinlerden etkilenmez. Degistirme komutu
// panelin "her zaman sor" kalibindadir: Maestro kendiliginden acamaz,
// otomatik onayda da sahibine sorulur.

// izinAdi, izin adinin Turkce gosterimidir.
var izinAdi = map[string]string{
	protokol.IzinMasa:    "konuşma (masa)",
	protokol.IzinDinleme: "dinleme (çift alkış)",
	protokol.IzinEl:      "el kontrolü (kamera)",
	protokol.IzinOgretme: "göstererek öğretme (tarayıcı kaydı)",
}

func acikKapaliMetni(v bool) string {
	if v {
		return "açık"
	}
	return "kapalı"
}

// izinSatiri, ayrinti dokumunun izin satiridir; merkez izin bildirmiyorsa
// (eski merkez) bos.
func izinSatiri(a protokol.AjanOzeti) string {
	if a.Izinler == nil {
		return ""
	}
	var l []string
	for _, ad := range protokol.IzinAdlari {
		v, _ := a.Izinler.Deger(ad)
		l = append(l, izinAdi[ad]+" "+acikKapaliMetni(v))
	}
	s := strings.Join(l, " · ")
	if !a.Izinler.Masa {
		s += " — yalnız yönetilir (bu cihazdan Maestro'ya konuşulamaz)"
	}
	return s
}

// izinDegeri, "acik"/"kapali" (ve Turkce harfli bicimleri) cozer.
func izinDegeri(s string) (bool, bool) {
	switch strings.ToLower(strings.TrimSpace(s)) {
	case "acik", "açık", "ac", "aç", "on", "true", "1":
		return true, true
	case "kapali", "kapalı", "kapat", "off", "false", "0":
		return false, true
	}
	return false, false
}

// komutKaynagi, merkez gunlugune yazilan kaynaktir (maestro-ajan:<kullanici>).
func komutKaynagi() string {
	if u, err := user.Current(); err == nil && u.Username != "" {
		return "maestro-ajan:" + u.Username
	}
	return "maestro-ajan"
}

// izin, ajanin izinlerini gosterir ya da degistirir:
//
//	izin <ajan>                               gosterir
//	izin <ajan> masa|dinleme|el acik|kapali   degistirir (birden cok cift verilebilir)
func izin(arg []string, cikis, hataCikis io.Writer) error {
	fs := bayrakKumesi("izin", hataCikis)
	o := ortakBayraklar(fs)
	if err := ayristir(fs, bayraklariOneAl(fs, arg)); err != nil {
		return err
	}
	kullanimHatasi := hataYap(CikisKullanim, "kullanım: izin <ajan> [masa|dinleme|el|ogretme acik|kapali]...")
	if fs.NArg() < 1 || fs.NArg()%2 != 1 {
		return kullanimHatasi
	}
	ist, err := o.istemci()
	if err != nil {
		return err
	}
	ajan := fs.Arg(0)
	if fs.NArg() == 1 {
		yanit, err := ist.istek(context.Background(), http.MethodGet, "/yerel/ajan/"+url.PathEscape(ajan), nil)
		if err != nil {
			return err
		}
		var a protokol.AjanOzeti
		if err := jsonOku(yanit, &a); err != nil {
			return err
		}
		s := izinSatiri(a)
		if s == "" {
			return hataYap(CikisGenel, "merkez izinleri bildirmiyor (eski merkez sürümü)")
		}
		fmt.Fprintf(cikis, "%s (%s): %s\n", a.Ad, a.ID, s)
		return nil
	}
	istek := protokol.IzinIstegi{Kaynak: komutKaynagi()}
	for i := 1; i < fs.NArg(); i += 2 {
		v, ok := izinDegeri(fs.Arg(i + 1))
		if !ok {
			return hataYap(CikisKullanim, "değer acik ya da kapali olmalı: %q", fs.Arg(i+1))
		}
		switch strings.ToLower(fs.Arg(i)) {
		case protokol.IzinMasa, "konusma", "konuşma":
			istek.Masa = &v
		case protokol.IzinDinleme:
			istek.Dinleme = &v
		case protokol.IzinEl:
			istek.El = &v
		case protokol.IzinOgretme, "öğretme":
			istek.Ogretme = &v
		default:
			return hataYap(CikisKullanim, "izin adı masa, dinleme, el ya da ogretme olmalı: %q", fs.Arg(i))
		}
	}
	yanit, err := ist.istek(context.Background(), http.MethodPost, "/yerel/ajan/"+url.PathEscape(ajan)+"/izin", istek)
	if err != nil {
		return err
	}
	var y protokol.IzinYaniti
	if err := jsonOku(yanit, &y); err != nil {
		return err
	}
	s := izinSatiri(protokol.AjanOzeti{Izinler: &y.Izinler})
	switch {
	case !y.Degisti:
		fmt.Fprintf(cikis, "%s (%s): değişiklik yok; izinler: %s\n", y.Ad, y.ID, s)
	case y.Iletildi:
		fmt.Fprintf(cikis, "%s (%s): izinler değişti ve ajana iletildi: %s\n", y.Ad, y.ID, s)
	default:
		fmt.Fprintf(cikis, "%s (%s): izinler değişti (ajan çevrimdışı; bağlanınca iletilir): %s\n", y.Ad, y.ID, s)
	}
	return nil
}
