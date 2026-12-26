// Paket istemci, cihazlarda calisan ajani uygular: merkeze kayit, kalici
// WebSocket baglantisi, yeniden baglanma ve gorev yurutme.
package istemci

import (
	"encoding/json"
	"errors"
	"fmt"
	"net/url"
	"os"
	"path/filepath"
	"runtime"
	"strings"

	"github.com/ubden/maestro/protokol"
)

// KimlikDosyasi, ajan kimliginin saklandigi dosyanin adidir.
const KimlikDosyasi = "ajan.json"

// Kimlik, ajanin merkezden aldigi kimliktir. Belirtec gizlidir; dosya
// yalniz sahibine (Windows'ta SYSTEM ve Administrators) aciktir.
type Kimlik struct {
	Merkez   string `json:"merkez"`
	AjanID   string `json:"ajan_id"`
	Belirtec string `json:"belirtec"`
	Ad       string `json:"ad"`
	Durum    string `json:"durum"`

	// yukseltildi, Merkez'in diskte uzak bir http adresi olup KimlikOku'da
	// https'e cevrildigini soyler (gunluk satiri icin).
	yukseltildi bool
}

// ErrKayitsiz, kimlik dosyasi yokken doner.
var ErrKayitsiz = errors.New("ajan kayıtlı değil")

// ErrIptal, merkez bu ajanin kimligini iptal ettiginde doner.
var ErrIptal = errors.New("ajan kimliği merkezde iptal edilmiş")

// KimlikOku, veri klasorundeki kimligi okur. Dosya yoksa ErrKayitsiz doner.
func KimlikOku(dizin string) (*Kimlik, error) {
	ham, err := os.ReadFile(filepath.Join(dizin, KimlikDosyasi))
	if errors.Is(err, os.ErrNotExist) {
		return nil, ErrKayitsiz
	}
	if err != nil {
		return nil, fmt.Errorf("kimlik dosyası okunamadı: %w", err)
	}
	var k Kimlik
	if err := json.Unmarshal(ham, &k); err != nil {
		return nil, fmt.Errorf("kimlik dosyası bozuk: %w", err)
	}
	if k.AjanID == "" || k.Belirtec == "" || k.Merkez == "" {
		return nil, errors.New("kimlik dosyası eksik (ajan_id, belirtec ya da merkez yok)")
	}
	if k.Durum == "" {
		k.Durum = protokol.DurumEtkin
	}
	k.Merkez, k.yukseltildi = httpsyeYukselt(k.Merkez)
	return &k, nil
}

// httpsyeYukselt, eski surumlerin kabul ettigi uzak http adresini (port yok
// ya da 80 ise) https yapar: belirtec bir daha duz http ile gitmesin. Baska
// portta TLS olup olmadigi bilinmez; o adres oldugu gibi kalir ve baglanirken
// reddedilir. Dosya degistirilmez.
func httpsyeYukselt(ham string) (string, bool) {
	u, err := url.Parse(ham)
	if err != nil || u.Scheme != "http" || (u.Port() != "" && u.Port() != "80") {
		return ham, false
	}
	if _, err := protokol.MerkezAdresi(ham); err == nil {
		return ham, false // geri dongu
	}
	u.Scheme, u.Host = "https", strings.TrimSuffix(u.Host, ":80")
	if _, err := protokol.MerkezAdresi(u.String()); err != nil {
		return ham, false
	}
	return u.String(), true
}

// KimlikYaz, kimligi atomik olarak yazar (gecici dosya + yeniden adlandirma)
// ve dosyayi korur: Unix'te 0600, Windows'ta yalniz SYSTEM ve Administrators.
func KimlikYaz(dizin string, k *Kimlik) error {
	ham, err := json.MarshalIndent(k, "", "  ")
	if err != nil {
		return err
	}
	if err := KorunmusYaz(filepath.Join(dizin, KimlikDosyasi), append(ham, '\n')); err != nil {
		return fmt.Errorf("kimlik dosyası yazılamadı: %w", err)
	}
	return nil
}

// KorunmusYaz, veriyi dosyaya atomik yazar (gecici dosya + yeniden
// adlandirma) ve dosyayi korur: Unix'te 0600, Windows'ta yalniz SYSTEM ve
// Administrators (surec yukseltilmis degilse kullanicinin kendisi de).
// Klasor yoksa olusturulur.
func KorunmusYaz(hedef string, veri []byte) error {
	dizin := filepath.Dir(hedef)
	if err := os.MkdirAll(dizin, 0o700); err != nil {
		return fmt.Errorf("veri klasörü oluşturulamadı: %w", err)
	}
	gecici, err := os.CreateTemp(dizin, filepath.Base(hedef)+".*.tmp")
	if err != nil {
		return err
	}
	geciciYol := gecici.Name()
	basarisiz := func(err error) error {
		gecici.Close()
		_ = os.Remove(geciciYol)
		return err
	}
	// Icerik yazilmadan once koru: gizli deger hicbir an acik izinle durmasin.
	if err := dosyaKoru(geciciYol); err != nil {
		return basarisiz(err)
	}
	if _, err := gecici.Write(veri); err != nil {
		return basarisiz(err)
	}
	if err := gecici.Sync(); err != nil {
		return basarisiz(err)
	}
	if err := gecici.Close(); err != nil {
		_ = os.Remove(geciciYol)
		return err
	}
	if err := os.Rename(geciciYol, hedef); err != nil {
		_ = os.Remove(geciciYol)
		return err
	}
	return nil
}

// VarsayilanVeriDizini, kimlik dosyasinin varsayilan klasorunu secer:
// Windows'ta %ProgramData%\Maestro\ajan, Linux'ta /var/lib/maestro-ajan;
// orasi yazilamiyorsa kullanicinin ayar klasoru.
func VarsayilanVeriDizini() string {
	sistem := "/var/lib/maestro-ajan"
	kullaniciAlt := "maestro-ajan"
	if runtime.GOOS == "windows" {
		pd := os.Getenv("ProgramData")
		if pd == "" {
			pd = `C:\ProgramData`
		}
		sistem = filepath.Join(pd, "Maestro", "ajan")
		kullaniciAlt = filepath.Join("Maestro", "ajan")
	}
	kullanici := sistem
	if ayar, err := os.UserConfigDir(); err == nil {
		kullanici = filepath.Join(ayar, kullaniciAlt)
	}
	return veriDiziniSec(sistem, kullanici)
}

// veriDiziniSec, sistem klasoru kullanilabiliyorsa onu, degilse kullanici
// klasorunu dondurur. Sirayla: sistemde okunabilir kimlik var mi, kullanicida
// kimlik var mi, sistem klasoru yazilabiliyor mu.
func veriDiziniSec(sistem, kullanici string) string {
	if okunabilir(filepath.Join(sistem, KimlikDosyasi)) {
		return sistem
	}
	if okunabilir(filepath.Join(kullanici, KimlikDosyasi)) {
		return kullanici
	}
	if yazilabilir(sistem) {
		return sistem
	}
	return kullanici
}

func okunabilir(yol string) bool {
	d, err := os.Open(yol)
	if err != nil {
		return false
	}
	d.Close()
	return true
}

// yazilabilir, klasoru (gerekirse olusturarak) deneme dosyasiyla sinar.
func yazilabilir(dizin string) bool {
	if err := os.MkdirAll(dizin, 0o700); err != nil {
		return false
	}
	d, err := os.CreateTemp(dizin, ".yazma-denemesi-*")
	if err != nil {
		return false
	}
	ad := d.Name()
	d.Close()
	_ = os.Remove(ad)
	return true
}
