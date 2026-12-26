package kurulum

import (
	"errors"
	"fmt"
	"os"
	"runtime"

	"github.com/ubden/maestro/surum"
	"github.com/ubden/maestro/surum/bildirim"
)

// YukseltmeKarari, kur / servis-kur'un var olan kuruluma karsi ne yapacagidir.
type YukseltmeKarari int

const (
	// KararYeniKurulum: servis yok; olagan kurulum.
	KararYeniKurulum YukseltmeKarari = iota
	// KararAyniSurum: ayni surum kurulu; durum yazilir, 0 ile cikilir.
	KararAyniSurum
	// KararYukselt: kurulu surum daha eski (ya da gelistirme/bilinmiyor): yerinde guncelleme.
	KararYukselt
	// KararDusurme: kurulu surum bu ikiliden yeni; yapilmaz.
	KararDusurme
	// KararGelistirmeReddi: yayin surumu kuruluyken gelistirme ikilisi konmaz.
	KararGelistirmeReddi
)

func (k YukseltmeKarari) String() string {
	return [...]string{"yeni_kurulum", "ayni_surum", "yukselt", "dusurme", "gelistirme_reddi"}[k]
}

// YukseltmeKarariVer, kurulu surum ile bu ikilinin surumunu karsilastirir.
// Kurulu surum bilinmiyorsa ("") yukseltme denenir; calisan servis yeni
// ikiliyi imzali bildirimle kendisi dogrular. Imzasiz (gelistirme) ikili
// yalniz kurulu surum de gelistirme surumuyse kabul edilir.
func YukseltmeKarariVer(kurulu bool, kuruluSurum, yeniSurum string) YukseltmeKarari {
	switch {
	case !kurulu:
		return KararYeniKurulum
	case kuruluSurum == yeniSurum:
		return KararAyniSurum
	case kuruluSurum == "":
		return KararYukselt
	case surum.Gelistirme(kuruluSurum):
		return KararYukselt
	case surum.Gelistirme(yeniSurum):
		return KararGelistirmeReddi
	}
	c, ok := surum.Karsilastir(yeniSurum, kuruluSurum)
	switch {
	case !ok:
		return KararYukselt
	case c > 0:
		return KararYukselt
	case c < 0:
		return KararDusurme
	}
	return KararAyniSurum
}

// KurulumBildirimi, kurulum betiginin indirdigi bildirimdir (kur --bildirim).
type KurulumBildirimi struct {
	Ham, Imza []byte
	B         *bildirim.Bildirim
	Anahtar   surum.Anahtar
	// Tutuyor: imza bu ikilinin guvendigi bir anahtarla dogrulandi, bildirim
	// bu ikilinin surumunu tanimliyor ve bu ikilinin ozeti bildirimdekiyle ayni.
	Tutuyor bool
	Uyari   string
}

// KurulumBildirimiOku, bildirimi (ve yanindaki .imza'yi) okur ve bu ikiliye
// gore denetler. Bu, guvenlik siniri DEGILDIR (ikili kendini dogruluyor):
// bozuk ya da baska surume ait indirmeyi yakalar ve yeni kurulumda kabul
// edilen sirayi yazmak icindir. Calisan servisin yerine gecerken asil
// dogrulamayi servis yapar.
func KurulumBildirimiOku(yol, kendiSurum string) (*KurulumBildirimi, error) {
	if yol == "" {
		return nil, nil
	}
	ham, err := os.ReadFile(yol)
	if err != nil {
		return nil, fmt.Errorf("bildirim okunamadı: %w", err)
	}
	imza, err := os.ReadFile(yol + ".imza")
	if err != nil {
		return nil, fmt.Errorf("bildirimin imzası okunamadı: %w", err)
	}
	kb := &KurulumBildirimi{Ham: ham, Imza: imza}
	b, a, err := bildirim.Dogrula(ham, imza, surum.GuvenilenAnahtarlar(kendiSurum))
	if err != nil {
		kb.Uyari = "bildirimin imzası bu ikilinin anahtarlarıyla doğrulanamadı: " + err.Error()
		if b, err2 := bildirim.Coz(ham); err2 == nil {
			kb.B = b
		}
		return kb, nil
	}
	kb.B, kb.Anahtar = b, a
	if b.Surum != kendiSurum {
		kb.Uyari = fmt.Sprintf("bildirim %s sürümü için; bu ikili %s", b.Surum, kendiSurum)
		return kb, nil
	}
	exe, err := os.Executable()
	if err != nil {
		return kb, nil
	}
	d, ok := kb.dosya()
	if !ok {
		kb.Uyari = "bildirimde bu platform yok"
		return kb, nil
	}
	o, err := bildirim.DosyaOzeti(exe)
	if err != nil {
		return kb, nil
	}
	if o.Boyut != d.Boyut || o.Sha256 != d.Sha256 {
		return kb, errors.New("bu ikilinin SHA-256 özeti bildirimdekiyle tutmuyor (indirme bozuk ya da başka bir dosya); kurulum yapılmadı")
	}
	kb.Tutuyor = true
	return kb, nil
}

// dosya, bildirimin bu platform icin tanimladigi ikilidir.
func (kb *KurulumBildirimi) dosya() (bildirim.Dosya, bool) {
	d, ok := kb.B.Dosyalar[bildirim.Platform(runtime.GOOS, runtime.GOARCH)]
	return d, ok
}

// kopyaDenetle, kurulan kopyanin ozetini bildirimle karsilastirir: kaynak,
// KurulumBildirimiOku'nun denetiminden sonra degistirilmis olabilir (kaynak
// klasorune kullanici yazabilir, kurulan yere yazamaz). Dogrulanmis bildirim
// yoksa denetlenecek bir sey yoktur.
func kopyaDenetle(kopya string, kb *KurulumBildirimi) error {
	if kb == nil || !kb.Tutuyor {
		return nil
	}
	d, _ := kb.dosya()
	o, err := bildirim.DosyaOzeti(kopya)
	if err != nil {
		return fmt.Errorf("kurulan ikilinin özeti okunamadı: %w", err)
	}
	if o.Boyut != d.Boyut || o.Sha256 != d.Sha256 {
		return errors.New("kurulan ikilinin SHA-256 özeti bildirimle tutmuyor (dosya kurulum sırasında değişti); kurulum yapılmadı")
	}
	return nil
}
