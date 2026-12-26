// Package koruma, Windows servisinin kendi programi icin guvenlik duvari
// kuralini ve kurulum klasoru icin Microsoft Defender yol dislamasini
// denetler ve ayarda acik olani yoksa ekler (gorev 3.6). Yeni kurulumda
// Defender dislamasi kapalidir (YeniKurulumAyari).
//
// Kapsam bilerek dardir: yalniz kurulu ikili icin iki kural ("Maestro Ajan
// (giden)": butun profillerde giden izin, "Maestro Ajan (gelen)": yalniz
// Ozel ve Etki alani profillerinde gelen UDP izni) ve yalniz kurulum klasoru
// icin tek bir Defender yol dislamasi. Baska kurallara, guvenlik duvarinin
// acik/kapali durumuna ve varsayilan ilkelerine, Defender'in baska
// ayarlarina (islem/uzanti dislamasi, gercek zamanli koruma, kurcalama
// korumasi) dokunulmaz. Yapilan her islem gunluge bir Turkce satir yazar
// ve sonuc bilgi.koruma ile merkeze bildirilir.
//
// Karar mantigi isletim sisteminden bagimsizdir ve GuvenlikDuvari /
// Defender arayuzleri uzerinden calisir; Windows uygulamalari COM
// (HNetCfg.FwPolicy2) ve Windows PowerShell 5.1 betigidir.
package koruma

import (
	"context"
	"fmt"
	"strings"
	"time"
	"unicode/utf8"

	"github.com/ubden/maestro/protokol"
)

const (
	durumVar         = protokol.KorumaVar
	durumEklendi     = protokol.KorumaEklendi
	durumDuzeltildi  = protokol.KorumaDuzeltildi
	durumYok         = protokol.KorumaYok
	durumHata        = protokol.KorumaHata
	durumKapali      = protokol.KorumaKapali
	durumYonetiliyor = protokol.KorumaYonetiliyor
	durumBaskaAV     = protokol.KorumaBaskaAV
	durumBilinmiyor  = protokol.KorumaBilinmiyor
	durumMerkezi     = protokol.KorumaMerkezi
)

// EDROkuyucu, Microsoft Defender for Endpoint (EDR) baglanti sinyallerini okur
// (Windows'ta kayit defteri ve hizmet yoneticisi; sinamada sahte). Salt okur,
// yukseltme gerektirmez (SYSTEM servisinin zaten sahip oldugu erisim yeter).
type EDROkuyucu interface {
	// OnboardingDurumu, HKLM\SOFTWARE\Microsoft\Windows Advanced Threat
	// Protection\Status altindaki OnboardingState degeridir (1 = onboarded;
	// okunamazsa -1).
	OnboardingDurumu() int
	// SenseCalisiyor, EDR sensoru olan Sense hizmetinin kurulu ve calisir
	// durumda olup olmadigidir.
	SenseCalisiyor() bool
}

// EDRBagli, cihazin Microsoft Defender for Endpoint'e baglandigini (onboarded)
// soyler: OnboardingState == 1 YA DA Sense hizmeti calisiyor. r nil ise (EDR
// okuyucu yok) EDR yok sayilir.
func EDRBagli(r EDROkuyucu) bool {
	if r == nil {
		return false
	}
	return r.OnboardingDurumu() == 1 || r.SenseCalisiyor()
}

// Sureler.
const (
	// KilitSuresi, baska bir surecin (kurulum ya da servis) ayni anda
	// yaptigi denetimin bitmesi icin en uzun beklemedir.
	KilitSuresi = 2 * time.Minute
	// ToplamSure, servis acilisindaki denetimin en uzun suresidir.
	ToplamSure = 3 * time.Minute
	// AcilisGecikmesi, servis acildiktan sonra denetimden onceki beklemedir
	// (once merkez baglantisi kurulsun).
	AcilisGecikmesi = 10 * time.Second
	// enUzunAyrinti, bilgi.koruma.ayrinti'nin en cok harf sayisidir.
	enUzunAyrinti = 300
)

// ortamGenislet, %DEGISKEN% bicimli ortam degiskenlerini acar (Windows'ta
// ExpandEnvironmentStrings; baska yerde oldugu gibi birakir).
var ortamGenislet = func(s string) string { return s }

func kisalt(s string, n int) string {
	if utf8.RuneCountInString(s) <= n {
		return s
	}
	r := []rune(s)
	return string(r[:n-1]) + "…"
}

// dizinAl, Windows yolunun klasorudur (her isletim sisteminde ayni sonuc
// icin filepath kullanilmaz).
func dizinAl(yol string) string {
	i := strings.LastIndexAny(yol, `\/`)
	if i <= 0 {
		return ""
	}
	if i == 2 && yol[1] == ':' { // C:\x -> C:\
		return yol[:3]
	}
	return yol[:i]
}

// Ortam, bir denetimin ihtiyaclaridir.
type Ortam struct {
	// Ayar, sahibin kapattigi korumalardir; AyarHata dolu ise hicbir islem
	// yapilmaz (bozuk dosya kapatilmis bir korumayi acmasin).
	Ayar     Ayar
	AyarHata error
	// Program, kurulu ikilinin tam yoludur; Defender dislamasi onun klasorudur.
	Program string
	// DuvarAc, guvenlik duvari oturumunu acar (kapat, oturumu kapatir).
	DuvarAc func() (GuvenlikDuvari, func(), error)
	// Defender, Microsoft Defender erisimidir.
	Defender Defender
	// EDR, Microsoft Defender for Endpoint sinyallerini okur (nil: EDR yok
	// sayilir). EDR'li makinede ve DefenderZorla kapaliyken ajan dislamayi
	// kendi eklemez (durum "merkezi").
	EDR EDROkuyucu
	// Kilit, kurulum ve servisin ayni anda islem yapmamasi icin surecler
	// arasi kilittir (bossa kilitlenmez).
	Kilit func(sure time.Duration) (birak func(), err error)
	// Gunluk, yapilan her islem icin bir Turkce satir alir.
	Gunluk func(string)
	// Simdi, saattir (bossa time.Now).
	Simdi func() time.Time
}

func (o *Ortam) yaz(s string) {
	if o.Gunluk != nil {
		o.Gunluk(s)
	}
}

func (o *Ortam) simdi() time.Time {
	if o.Simdi != nil {
		return o.Simdi()
	}
	return time.Now()
}

// Sagla, iki korumayi denetler ve gerekiyorsa ekler; sonucu dondurur.
// Hatalar sonucta bildirilir, hicbiri cagirana hata olarak donmez.
func Sagla(ctx context.Context, o Ortam) (k protokol.KorumaBilgisi) {
	defer func() { k.Zaman = o.simdi().UTC() }()
	if o.AyarHata != nil {
		k.GuvenlikDuvari, k.Defender = durumHata, durumHata
		k.Ayrinti = kisalt("ayar dosyası okunamadı, hiçbir şey yapılmadı: "+o.AyarHata.Error(), enUzunAyrinti)
		return k
	}
	if o.Kilit != nil && (o.Ayar.GuvenlikDuvari || o.Ayar.Defender) {
		birak, err := o.Kilit(KilitSuresi)
		if err != nil {
			k.GuvenlikDuvari, k.Defender = durumHata, durumHata
			k.Ayrinti = kisalt("başka bir koruma denetimi sürüyor ya da kilit alınamadı: "+err.Error(), enUzunAyrinti)
			if !o.Ayar.GuvenlikDuvari {
				k.GuvenlikDuvari = durumKapali
			}
			if !o.Ayar.Defender {
				k.Defender = durumKapali
			}
			return k
		}
		defer birak()
	}
	var gd, df string
	if !o.Ayar.GuvenlikDuvari {
		k.GuvenlikDuvari, gd = durumKapali, "kapalı (sahibi kapattı)"
	} else {
		s := duvarSagla(o)
		k.GuvenlikDuvari, gd = s.Durum, s.Ayrinti
	}
	if !o.Ayar.Defender {
		k.Defender, df = durumKapali, "kapalı (sahibi kapattı)"
	} else if o.Defender == nil {
		k.Defender, df = durumYok, "Defender erişimi yok"
	} else {
		s := DefenderSagla(ctx, o.Defender, o.EDR, o.Ayar.DefenderZorla, dizinAl(o.Program), o.yaz)
		k.Defender, df = s.Durum, s.Ayrinti
	}
	k.Ayrinti = Ayrinti(gd, df)
	return k
}

func duvarSagla(o Ortam) DuvarSonucu {
	if o.DuvarAc == nil {
		return DuvarSonucu{Durum: durumYok, Ayrinti: "güvenlik duvarı erişimi yok"}
	}
	d, kapat, err := o.DuvarAc()
	if err != nil {
		return duvarHatasi("güvenlik duvarına bağlanılamadı", err)
	}
	defer kapat()
	return DuvarSagla(d, o.Program, o.yaz)
}

// Ayrinti, iki bolumun kisa Turkce ozetidir.
func Ayrinti(guvenlikDuvari, defender string) string {
	var l []string
	if guvenlikDuvari != "" {
		l = append(l, "Güvenlik duvarı: "+guvenlikDuvari)
	}
	if defender != "" {
		l = append(l, "Defender: "+defender)
	}
	return kisalt(strings.Join(l, ". "), enUzunAyrinti)
}

// Kaldir, kaldirmada (ya da kur ile kapatilan koruma icin) bizim kural ve
// dislamamizi kaldirir; yalniz bizimle eslesenleri. Yapilanlar ve notlar
// satir olarak doner (ayrica Gunluk'e yazilir).
func Kaldir(ctx context.Context, o Ortam, duvar, defender bool) []string {
	var satirlar []string
	ekle := func(s string) {
		satirlar = append(satirlar, s)
	}
	gunluk := o.Gunluk
	o.Gunluk = func(s string) {
		ekle(s)
		if gunluk != nil {
			gunluk(s)
		}
	}
	if o.Kilit != nil {
		birak, err := o.Kilit(KilitSuresi)
		if err != nil {
			ekle("koruma kilidi alınamadı; kural ve dışlamaya dokunulmadı: " + err.Error())
			return satirlar
		}
		defer birak()
	}
	if duvar && o.DuvarAc != nil {
		if d, kapat, err := o.DuvarAc(); err != nil {
			ekle("güvenlik duvarına bağlanılamadı: " + err.Error())
		} else {
			n, not, err := DuvarKaldir(d, o.Program, o.Gunluk)
			kapat()
			switch {
			case err != nil:
				ekle("güvenlik duvarı kuralları kaldırılamadı: " + err.Error())
			case n == 0 && not == "":
				ekle("güvenlik duvarı kuralı yoktu")
			}
			if not != "" {
				ekle("güvenlik duvarı: " + not)
			}
		}
	}
	if defender && o.Defender != nil {
		not, err := DefenderKaldir(ctx, o.Defender, dizinAl(o.Program), o.Gunluk)
		switch {
		case err != nil:
			ekle("Defender dışlaması kaldırılamadı: " + err.Error())
		case not != "" && !strings.HasPrefix(not, "kaldırıldı"):
			ekle("Defender: " + not)
		}
	}
	return satirlar
}

// ArkaPlanda, isle'yi gecikme sonra en cok sure icinde calistirir ve
// sonucu bitti'ye verir. Sure dolarsa (ornegin bir COM cagrisi
// takilirsa) iki durum "hata" olarak bildirilir; takilan is arka planda
// birakilir. dur kapanirsa bitti cagrilmaz. Cagiran bunu ayri bir
// goroutine'de calistirir; servis acilisini, merkez baglantisini ve
// gorevleri hicbir zaman bekletmez.
func ArkaPlanda(gecikme, sure time.Duration, dur <-chan struct{}, isle func(context.Context) protokol.KorumaBilgisi, bitti func(protokol.KorumaBilgisi)) {
	if gecikme > 0 {
		t := time.NewTimer(gecikme)
		select {
		case <-dur:
			t.Stop()
			return
		case <-t.C:
		}
	}
	ctx, iptal := context.WithTimeout(context.Background(), sure)
	defer iptal()
	sonuc := make(chan protokol.KorumaBilgisi, 1)
	go func() { sonuc <- isle(ctx) }()
	// Baglam suresi PowerShell'i keser; COM takilirsa diye kisa bir pay.
	pay := time.NewTimer(sure + sure/10 + time.Second)
	defer pay.Stop()
	select {
	case k := <-sonuc:
		bitti(k)
	case <-pay.C:
		bitti(protokol.KorumaBilgisi{GuvenlikDuvari: durumHata, Defender: durumHata,
			Ayrinti: fmt.Sprintf("koruma denetimi %s içinde bitmedi", sure), Zaman: time.Now().UTC()})
	case <-dur:
	}
}
