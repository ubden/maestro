package koruma

import (
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
)

// AyarDosyasi, ajanin korumali veri klasorundeki koruma ayaridir. Yalniz
// yukseltilmis kurulum (kur --guvenlik-duvari-kurali / --defender-dislama)
// yazar; servis her acilista okur.
const AyarDosyasi = "koruma.json"

// Ayar, korumalarin acik olup olmadigidir. Dosya yokken iki koruma da acik,
// DefenderZorla kapalidir (eski kurulumlarda dosya yoktur, davranislari
// degismez); yeni kurulum Defender dislamasini kapali yazar (YeniKurulumAyari).
type Ayar struct {
	GuvenlikDuvari bool
	Defender       bool
	// DefenderZorla, EDR (Microsoft Defender for Endpoint) bagli bir makinede
	// bile dislamayi ajanin KENDI eklemesini ister (varsayilan false). Kapaliyken
	// EDR'li makinede dislama eklenmez (durum "merkezi"); dislama merkezi
	// (Intune) olarak eklenir.
	DefenderZorla bool
}

// VarsayilanAyar, dosya yokken gecerli ayardir.
func VarsayilanAyar() Ayar { return Ayar{GuvenlikDuvari: true, Defender: true} }

type ayarDosyasi struct {
	GuvenlikDuvariKurali *bool `json:"guvenlik_duvari_kurali,omitempty"`
	DefenderDislama      *bool `json:"defender_dislama,omitempty"`
	DefenderZorla        *bool `json:"defender_zorla,omitempty"`
}

// ErrAyarBozuk, koruma.json okunamadiginda ya da cozulemediginde doner.
// Cagiran bu durumda hicbir koruma islemi yapmamalidir (sahibin kapattigi
// bir ayar bozuk dosyayla yeniden acilmasin).
var ErrAyarBozuk = errors.New("koruma ayar dosyası bozuk")

// AyarOku, ayari okur; dosya yoksa varsayilan doner.
func AyarOku(dizin string) (Ayar, error) {
	a := VarsayilanAyar()
	ham, err := os.ReadFile(filepath.Join(dizin, AyarDosyasi))
	if errors.Is(err, os.ErrNotExist) {
		return a, nil
	}
	if err != nil {
		return a, fmt.Errorf("%w: %v", ErrAyarBozuk, err)
	}
	var d ayarDosyasi
	if err := json.Unmarshal(ham, &d); err != nil {
		return a, fmt.Errorf("%w: %v", ErrAyarBozuk, err)
	}
	if d.GuvenlikDuvariKurali != nil {
		a.GuvenlikDuvari = *d.GuvenlikDuvariKurali
	}
	if d.DefenderDislama != nil {
		a.Defender = *d.DefenderDislama
	}
	if d.DefenderZorla != nil {
		a.DefenderZorla = *d.DefenderZorla
	}
	return a, nil
}

// AyarYaz, verilen (nil olmayan) ayarlari dosyaya isler; verilmeyenler
// korunur. Bozuk dosyanin uzerine yeni ayarla yazilir. Yeni ayari dondurur.
func AyarYaz(dizin string, guvenlikDuvari, defender, defenderZorla *bool) (Ayar, error) {
	a, err := AyarOku(dizin)
	if err != nil && !errors.Is(err, ErrAyarBozuk) {
		return a, err
	}
	if errors.Is(err, ErrAyarBozuk) {
		a = VarsayilanAyar()
	}
	if guvenlikDuvari != nil {
		a.GuvenlikDuvari = *guvenlikDuvari
	}
	if defender != nil {
		a.Defender = *defender
	}
	if defenderZorla != nil {
		a.DefenderZorla = *defenderZorla
	}
	gd, df, dz := a.GuvenlikDuvari, a.Defender, a.DefenderZorla
	ham, err := json.MarshalIndent(ayarDosyasi{GuvenlikDuvariKurali: &gd, DefenderDislama: &df, DefenderZorla: &dz}, "", "  ")
	if err != nil {
		return a, err
	}
	yol := filepath.Join(dizin, AyarDosyasi)
	gecici := yol + ".yeni"
	if err := os.WriteFile(gecici, append(ham, '\n'), 0o600); err != nil {
		return a, err
	}
	if err := os.Rename(gecici, yol); err != nil {
		os.Remove(gecici)
		return a, err
	}
	return a, nil
}

// YeniKurulumAyari, ilk kurulumda Defender dislamasini kapali yazar: dislama,
// kurulum klasorune sonradan giren her dosyayi taramadan cikarir; bu yuzden
// yalniz acikca istenince (kur --defender-dislama ya da --defender-dislama-zorla)
// eklenir. Bayrak verilmisse ya da dosya zaten varsa (veriyi koruyarak
// kaldirilmis eski kurulum) bir sey yazmaz.
func YeniKurulumAyari(dizin string, defender, defenderZorla *bool) error {
	if defender != nil || (defenderZorla != nil && *defenderZorla) {
		return nil
	}
	if _, err := os.Lstat(filepath.Join(dizin, AyarDosyasi)); !errors.Is(err, os.ErrNotExist) {
		return err
	}
	kapali := false
	_, err := AyarYaz(dizin, nil, &kapali, nil)
	return err
}
