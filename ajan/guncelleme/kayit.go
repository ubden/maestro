// Paket guncelleme, ajanin kendini guncellemesini uygular: merkezden imzali
// surum bildirimini alir ve dogrular, yeni ikiliyi indirip ozetini denetler,
// gorevler bitince calisan ikiliyle yer degistirir, yeni surumun saglik
// onayini izler ve onaylanmazsa eski ikiliyi geri koyar.
//
// # Durum makinesi
//
// Durum veri klasorundeki guncelleme.json dosyasindadir (Windows'ta yalniz
// SYSTEM ve Administrators, Linux'ta 0600):
//
//	kabul_sira   kabul edilen son bildirim sirasi (kurulup onaylanan, guncel bulunan ya da yakilan)
//	taban_sira   gorulen en buyuk en_dusuk_sira
//	bekleyen     yerine konmus ama saglik onayi almamis guncelleme (yoksa bos)
//	son_deneme   son uygulanan siranin deneme sayisi
//	son_olay     son sonuc (guncellendi, geri_alindi, tamamlanmadi...)
//
// Gecisler:
//
//	DENETLE  bildirim imzali, suresi dolmamis, sira >= taban, sira > kabul_sira, surum calisandan yeni
//	         -> ikili <ikili>.yeni'ye indirilir, boyut ve SHA-256 denetlenir
//	         -> gorevler bitene dek beklenir (en cok BosBekleme; asilirsa ERTELENDI, .yeni silinir)
//	         -> yeni gorev kabulu kapanir -> UYGULA
//	         Bildirimdeki surum calisanin aynisiysa kabul_sira = sira (GUNCEL).
//	UYGULA   bekleyen{eski, yeni, sira, baslama:0, calisma:0} ve son_deneme yazilir (ONCE),
//	         sonra takas: Windows'ta calisan ikili <ikili>.eski'ye, .yeni ikilinin yerine
//	         (yeniden adlandirma); Linux'ta ikili .eski'ye sert baglanir, .yeni ikilinin
//	         uzerine atomik adlandirilir. Takas basarisizsa geri cevrilir, bekleyen silinir.
//	         Basariliysa merkeze "veda: guncelleme", surec sifir olmayan kodla (75) cikar;
//	         SCM kurtarma eylemi ya da systemd Restart=always yeni ikiliyi baslatir.
//	BASLANGIC (her servis acilisinda, baglanmadan once)
//	         bekleyen yok                      -> NORMAL
//	         bekleyen.yeni != calisan surum   -> takas tamamlanmamis ya da geri alinmis: bekleyen silinir, NORMAL
//	         bekleyen.yeni == calisan surum   -> baslama sayaci (ayni acilista) artar;
//	              baslama > EnCokBaslama (3)                -> GERI AL (cokme)
//	              calisma >= OnaySiniri (15 dk)             -> GERI AL (saglik_zaman_asimi)
//	              degilse                                   -> ONAY BEKLE
//	ONAY BEKLE (saniyede bir) bagli kalinan sure SaglikSuresi'ne (60 sn) ulasirsa ONAYLA;
//	         onaysiz calisma suresi (calisma, bu surumun gercekten calistigi sure; diske
//	         30 sn'de bir yazilir) OnaySiniri'ne ulasirsa GERI AL (saglik_zaman_asimi).
//	ONAYLA   kabul_sira = sira, bekleyen silinir, son_olay guncellendi. .eski kalir (elle geri donus icin).
//	GERI AL  Windows'ta calisan (yeni) ikili <ikili>.bozuk'a, .eski ikilinin yerine; Linux'ta
//	         .eski ikilinin uzerine adlandirilir. cokme'de ya da sira iki kez denendiyse
//	         kabul_sira = sira (bu surum bir daha denenmez). bekleyen silinir, surec 75 ile cikar;
//	         eski ikili baslar.
//
// "Acilisa dayanikli": sayac ve sure takastan bu yana gecen duvar saatine
// degil, yeni surumun kendi calismasina baglidir. Takastan hemen sonra
// kapatilip gunler sonra acilan makine geri almaz; baslama sayaci yalniz ayni
// acilis icindeki (cokme) yeniden baslamalari sayar (Linux boot_id, Windows
// acilis ani).
//
// Sinir: yeni ikili bu denetime ulasamadan (Go calisma zamani baslatilirken)
// coker ya da hic calistirilamazsa geri alma kendiliginden olmaz; ikili imzali
// ve CI'da iki isletim sisteminde sinanmis yapidir. Elle donus
// (yukseltilmis): calisan ikiliyi .bozuk, .eski'yi asil ad yapin, sureci
// oldurun; servis yoneticisi geri konani baslatir ve o, tamamlanmamis
// isaretini kendisi siler.
package guncelleme

import (
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"time"

	"github.com/ubden/maestro/ajan/istemci"
)

// DosyaAdi, durum dosyasinin veri klasorundeki adidir.
const DosyaAdi = "guncelleme.json"

// Kaynaklar (Bekleyen.Kaynak).
const (
	KaynakOtomatik = "otomatik" // ajanin kendi denetimi ya da guncelle gorevi
	KaynakKurulum  = "kurulum"  // yukseltilmis kur / servis-kur
)

// Olay turleri (Olay.Tur).
const (
	OlayGuncellendi   = "guncellendi"
	OlayGeriAlindi    = "geri_alindi"
	OlayGeriAlinamadi = "geri_alinamadi"
	OlayTamamlanmadi  = "tamamlanmadi"
)

// Geri alma nedenleri.
const (
	NedenCokme      = "cokme"
	NedenSaglikSure = "saglik_zaman_asimi"
)

// Kayit, guncelleme.json'un icerigidir.
type Kayit struct {
	KabulSira int64     `json:"kabul_sira"`
	TabanSira int64     `json:"taban_sira,omitempty"`
	Bekleyen  *Bekleyen `json:"bekleyen,omitempty"`
	SonDeneme *Deneme   `json:"son_deneme,omitempty"`
	SonOlay   *Olay     `json:"son_olay,omitempty"`
}

// Bekleyen, yerine konmus ama saglik onayi almamis guncellemedir.
type Bekleyen struct {
	EskiSurum string    `json:"eski_surum"`
	YeniSurum string    `json:"yeni_surum"`
	Sira      int64     `json:"sira"`
	Ikili     string    `json:"ikili"`
	Yedek     string    `json:"yedek"`
	Zaman     time.Time `json:"zaman"`
	Kaynak    string    `json:"kaynak"`
	// Acilis, baslama sayacinin ait oldugu acilisin kimligidir.
	Acilis string `json:"acilis,omitempty"`
	// Baslama, yeni surumun bu acilista kac kez basladigidir.
	Baslama int `json:"baslama"`
	// CalismaMs, yeni surumun onaysiz calistigi toplam suredir.
	CalismaMs int64 `json:"calisma_ms"`
}

// Deneme, bir siranin kac kez uygulandigidir.
type Deneme struct {
	Sira int64 `json:"sira"`
	Sayi int   `json:"sayi"`
}

// Olay, son guncelleme sonucudur (durum ve tani icin).
type Olay struct {
	Tur        string    `json:"tur"`
	Surum      string    `json:"surum,omitempty"`       // onceki surum
	HedefSurum string    `json:"hedef_surum,omitempty"` // yeni surum
	Sira       int64     `json:"sira,omitempty"`
	Neden      string    `json:"neden,omitempty"`
	Zaman      time.Time `json:"zaman"`
}

// DosyaSistemi, durum makinesinin dosya islemleridir (sinamada sahtesi verilir).
type DosyaSistemi interface {
	Oku(yol string) ([]byte, error)
	// KorunmusYaz, atomik ve korumali yazar (yalniz SYSTEM/Administrators ya da 0600).
	KorunmusYaz(yol string, veri []byte) error
	Olustur(yol string) (io.WriteCloser, error)
	Ac(yol string) (io.ReadCloser, error)
	YenidenAdlandir(eski, yeni string) error
	// Bagla, sert baglanti kurar (Linux takasi).
	Bagla(eski, yeni string) error
	Sil(yol string) error
	Var(yol string) bool
	// Calistirilabilir, dosyayi calistirilabilir yapar (Unix 0755; Windows'ta bos).
	Calistirilabilir(yol string) error
}

// gercekFS, isletim sisteminin dosya sistemidir.
type gercekFS struct{}

func (gercekFS) Oku(yol string) ([]byte, error)            { return os.ReadFile(yol) }
func (gercekFS) KorunmusYaz(yol string, veri []byte) error { return istemci.KorunmusYaz(yol, veri) }
func (gercekFS) Olustur(yol string) (io.WriteCloser, error) {
	return os.OpenFile(yol, os.O_CREATE|os.O_TRUNC|os.O_WRONLY, 0o755)
}
func (gercekFS) Ac(yol string) (io.ReadCloser, error)    { return os.Open(yol) }
func (gercekFS) YenidenAdlandir(eski, yeni string) error { return os.Rename(eski, yeni) }
func (gercekFS) Bagla(eski, yeni string) error           { return os.Link(eski, yeni) }
func (gercekFS) Sil(yol string) error {
	err := os.Remove(yol)
	if errors.Is(err, os.ErrNotExist) {
		return nil
	}
	return err
}
func (gercekFS) Var(yol string) bool {
	_, err := os.Lstat(yol)
	return err == nil
}
func (gercekFS) Calistirilabilir(yol string) error { return os.Chmod(yol, 0o755) }

// GercekFS, isletim sisteminin dosya sistemidir.
func GercekFS() DosyaSistemi { return gercekFS{} }

// KayitOku, veri klasorundeki durum dosyasini okur (yoksa bos kayit).
func KayitOku(fs DosyaSistemi, veriDizini string) (*Kayit, error) {
	ham, err := fs.Oku(filepath.Join(veriDizini, DosyaAdi))
	if errors.Is(err, os.ErrNotExist) {
		return &Kayit{}, nil
	}
	if err != nil {
		return nil, err
	}
	var k Kayit
	if err := json.Unmarshal(ham, &k); err != nil {
		return nil, fmt.Errorf("guncelleme.json bozuk: %w", err)
	}
	return &k, nil
}

// KayitYaz, durumu korumali ve atomik yazar.
func KayitYaz(fs DosyaSistemi, veriDizini string, k *Kayit) error {
	ham, err := json.MarshalIndent(k, "", "  ")
	if err != nil {
		return err
	}
	return fs.KorunmusYaz(filepath.Join(veriDizini, DosyaAdi), append(ham, '\n'))
}

// KurulumBekleyeniYaz, yukseltilmis kurulumun (kur / servis-kur) calismayan
// servisin ikilisini kendisi degistirdiginde yazdigi isarettir: yeni surum
// acilinca saglik onayini bekler, onaylanmazsa yedek geri konur.
func KurulumBekleyeniYaz(veriDizini, eski, yeni, ikili, yedek string, sira int64, simdi time.Time) error {
	fs := GercekFS()
	k, err := KayitOku(fs, veriDizini)
	if err != nil {
		k = &Kayit{}
	}
	k.Bekleyen = &Bekleyen{EskiSurum: eski, YeniSurum: yeni, Sira: sira, Ikili: ikili, Yedek: yedek, Zaman: simdi.UTC(), Kaynak: KaynakKurulum}
	return KayitYaz(fs, veriDizini, k)
}

// KurulumKabulYaz, yeni kurulumda (servis yokken) kurulan surumun bildirim
// sirasini ve tabanini yazar; ajan ayni bildirimi yeniymis gibi gormez.
func KurulumKabulYaz(veriDizini string, sira, taban int64) error {
	fs := GercekFS()
	k, err := KayitOku(fs, veriDizini)
	if err != nil {
		k = &Kayit{}
	}
	if sira > k.KabulSira {
		k.KabulSira = sira
	}
	if taban > k.TabanSira {
		k.TabanSira = taban
	}
	return KayitYaz(fs, veriDizini, k)
}
