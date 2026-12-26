// Paket kaldirma, ajanin kendini cihazdan kaldirmasinin dosya tarafidir
// ("Kaldir ve iptal et"). Calisan servis kendi ikilisini ve
// actigi gunluk dosyasini silemez (Windows); bu yuzden silme, servis
// surecinin bitmesini bekleyen ayri bir yardimci surecte yapilir (Windows:
// ikilinin gecici kopyasi "kaldir-temizle" komutuyla; Linux: systemd-run ile
// gecici birimde "servis-kaldir").
package kaldirma

import (
	"encoding/base64"
	"encoding/json"
	"errors"
	"fmt"
	"io/fs"
	"os"
	"path/filepath"
	"time"
)

// Plan, silinecekleri tutar.
type Plan struct {
	// Dosyalar, tek tek silinir (yoksa sorun degil).
	Dosyalar []string `json:"dosyalar,omitempty"`
	// Dizinler, icerigiyle birlikte silinir.
	Dizinler []string `json:"dizinler,omitempty"`
	// BossaSil, en sonda ve yalniz bossa silinir (sirayla: once alt dizin).
	BossaSil []string `json:"bossa_sil,omitempty"`
	// Profil, kullanici profillerindeki klasorlerdir: icerigiyle silinir.
	Profil []KokluYol `json:"profil,omitempty"`
	// ProfilBossa, kullanici profillerinde en sonda ve yalniz bossa silinir.
	ProfilBossa []KokluYol `json:"profil_bossa,omitempty"`
}

// KokluYol, kullanicinin yazabildigi bir agactaki yoldur. Silme SYSTEM olarak
// yapildigi icin kok (profil klasoru) ve goreli yol ayri tasinir: silme
// kokten disari cikmaz, yoldaki bir baglanti noktasi disariyi gosteriyorsa
// hata verir (os.Root).
type KokluYol struct {
	Kok    string `json:"kok"`
	Goreli string `json:"goreli"`
}

// Yol, okunur tam yoldur.
func (y KokluYol) Yol() string { return filepath.Join(y.Kok, y.Goreli) }

// sil, yolu kokten cikmadan siler; bossa verilmisse yalniz bos klasoru.
func (y KokluYol) sil(bossa bool) error {
	r, err := os.OpenRoot(y.Kok)
	if err != nil {
		return err
	}
	defer r.Close()
	if bossa {
		return r.Remove(y.Goreli)
	}
	return r.RemoveAll(y.Goreli)
}

// Bos, planda silinecek bir sey olmadigini soyler.
func (p Plan) Bos() bool {
	return len(p.Dosyalar)+len(p.Dizinler)+len(p.BossaSil)+len(p.Profil)+len(p.ProfilBossa) == 0
}

// IkiliKalintilari, kurulu ikili ve guncellemenin yanina biraktigi
// kopyalardir (onceki surum .eski, yarim indirme .yeni, geri alinan .bozuk).
func IkiliKalintilari(ikili string) []string {
	if ikili == "" {
		return nil
	}
	return []string{ikili, ikili + ".eski", ikili + ".yeni", ikili + ".bozuk"}
}

// Uygula, plani uygular; kilitli kalan (henuz kapanmamis surecin tuttugu)
// dosyalar icin sure dolana dek yarim saniyede bir yeniden dener. Silinemeyen
// yollari dondurur.
func (p Plan) Uygula(sure time.Duration) []string {
	son := time.Now().Add(sure)
	var kalan []string
	for {
		kalan = kalan[:0]
		for _, y := range p.Dosyalar {
			if err := os.Remove(y); err != nil && !errors.Is(err, fs.ErrNotExist) {
				kalan = append(kalan, y)
			}
		}
		for _, y := range p.Dizinler {
			if err := os.RemoveAll(y); err != nil {
				kalan = append(kalan, y)
			} else if _, err := os.Lstat(y); err == nil {
				kalan = append(kalan, y)
			}
		}
		for _, y := range p.Profil {
			if err := y.sil(false); err != nil && !errors.Is(err, fs.ErrNotExist) {
				kalan = append(kalan, y.Yol())
			}
		}
		if len(kalan) == 0 || !time.Now().Before(son) {
			break
		}
		time.Sleep(500 * time.Millisecond)
	}
	for _, y := range p.BossaSil {
		_ = os.Remove(y) // dolu dizin silinmez (os.Remove bos olmayan dizinde hata verir)
	}
	for _, y := range p.ProfilBossa {
		_ = y.sil(true)
	}
	return kalan
}

// Kodla, plani komut satirina uygun bicime (base64 JSON) cevirir.
func (p Plan) Kodla() (string, error) {
	ham, err := json.Marshal(p)
	if err != nil {
		return "", err
	}
	return base64.RawURLEncoding.EncodeToString(ham), nil
}

// PlanCoz, Kodla'nin tersidir. Yollar mutlak olmalidir.
func PlanCoz(s string) (Plan, error) {
	var p Plan
	ham, err := base64.RawURLEncoding.DecodeString(s)
	if err != nil {
		return p, fmt.Errorf("plan çözülemedi: %w", err)
	}
	if err := json.Unmarshal(ham, &p); err != nil {
		return p, fmt.Errorf("plan çözülemedi: %w", err)
	}
	for _, l := range [][]string{p.Dosyalar, p.Dizinler, p.BossaSil} {
		for _, y := range l {
			if !filepath.IsAbs(y) || filepath.Clean(y) != y || len(y) < 4 {
				return Plan{}, fmt.Errorf("plandaki yol mutlak ve sade değil: %q", y)
			}
		}
	}
	for _, l := range [][]KokluYol{p.Profil, p.ProfilBossa} {
		for _, y := range l {
			if !filepath.IsAbs(y.Kok) || filepath.Clean(y.Kok) != y.Kok || y.Goreli == "." || !filepath.IsLocal(y.Goreli) {
				return Plan{}, fmt.Errorf("plandaki profil yolu geçersiz: %q, %q", y.Kok, y.Goreli)
			}
		}
	}
	return p, nil
}
