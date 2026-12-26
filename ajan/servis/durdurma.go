package servis

import (
	"crypto/subtle"
	"encoding/base64"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"sync"
	"time"

	"github.com/ubden/maestro/ajan/istemci"
	"github.com/ubden/maestro/protokol"
)

// DurdurmaDosyasi, gecerli durdurma kodlarinin ozetlerinin tutuldugu dosyadir
// (veri klasorunde, yalniz SYSTEM ve Administrators okur). Servis yeniden
// baslasa da (ya da merkez baglantisi kopup gelse de) kod gecerli kalir.
const DurdurmaDosyasi = "durdurma-kodu.json"

// enCokYanlis, bir kod icin kabul edilen en cok yanlis deneme sayisidir;
// asilinca kod silinir ve merkezden yenisi alinmalidir.
const enCokYanlis = 5

var (
	errKodYok       = errors.New("geçerli durdurma kodu yok; merkezden alın: maestro-ajan durdurma-kodu <ajan>")
	errKodGecersiz  = errors.New("durdurma kodu tutmadı")
	errCokDeneme    = errors.New("çok fazla yanlış deneme; kod geçersiz kılındı, merkezden yenisini alın")
	errArgGecersiz  = errors.New("durdurma kodu argümanı geçersiz")
	errYontemBilinm = errors.New("bilinmeyen özet yöntemi")
)

// durdurmaKaydi, tek kodun saklanan bicimidir. Kodun kendisi hicbir yerde
// saklanmaz; yalniz PBKDF2 ozeti ve tuzu durur.
type durdurmaKaydi struct {
	Islem    string    `json:"islem"`
	Yontem   string    `json:"yontem"`
	Tuz      []byte    `json:"tuz"`
	Yineleme int       `json:"yineleme"`
	Ozet     []byte    `json:"ozet"`
	Bitis    time.Time `json:"bitis"`
	Yanlis   int       `json:"yanlis"`
}

// durdurmaDeposu, gecerli durdurma kodlarini tutar: her islem icin en cok bir
// kod (yenisi eskisinin yerine gecer).
type durdurmaDeposu struct {
	mu       sync.Mutex
	yol      string // bossa diske yazilmaz (sinama)
	simdi    func() time.Time
	kayitlar []durdurmaKaydi
}

func yeniDurdurmaDeposu(yol string, simdi func() time.Time) *durdurmaDeposu {
	if simdi == nil {
		simdi = time.Now
	}
	return &durdurmaDeposu{yol: yol, simdi: simdi}
}

// yukle, diskteki kayitlari okur; suresi dolanlari atar.
func (d *durdurmaDeposu) yukle() error {
	if d.yol == "" {
		return nil
	}
	ham, err := os.ReadFile(d.yol)
	if errors.Is(err, os.ErrNotExist) {
		return nil
	}
	if err != nil {
		return err
	}
	var kayitlar []durdurmaKaydi
	if err := json.Unmarshal(ham, &kayitlar); err != nil {
		return fmt.Errorf("durdurma kodu dosyası bozuk: %w", err)
	}
	d.mu.Lock()
	defer d.mu.Unlock()
	d.kayitlar = kayitlar
	d.budaKilitli()
	return nil
}

// budaKilitli, suresi dolan kayitlari atar.
func (d *durdurmaDeposu) budaKilitli() {
	simdi := d.simdi()
	kalan := d.kayitlar[:0]
	for _, k := range d.kayitlar {
		if simdi.Before(k.Bitis) && k.Yanlis < enCokYanlis {
			kalan = append(kalan, k)
		}
	}
	d.kayitlar = kalan
}

// kaydetKilitli, kayitlari korumali dosyaya yazar (yoksa dosyayi siler).
func (d *durdurmaDeposu) kaydetKilitli() error {
	if d.yol == "" {
		return nil
	}
	if len(d.kayitlar) == 0 {
		if err := os.Remove(d.yol); err != nil && !errors.Is(err, os.ErrNotExist) {
			return err
		}
		return nil
	}
	ham, err := json.Marshal(d.kayitlar)
	if err != nil {
		return err
	}
	return istemci.KorunmusYaz(d.yol, ham)
}

// ekle, merkezden gelen ozeti dogrulayip saklar; gecerlilik sonunu
// (ajanin saatiyle) dondurur.
func (d *durdurmaDeposu) ekle(a protokol.DurdurmaKoduArg) (time.Time, error) {
	switch a.Islem {
	case protokol.IslemDurdur, protokol.IslemKaldir:
	default:
		return time.Time{}, fmt.Errorf("%w: işlem %q", errArgGecersiz, a.Islem)
	}
	if a.Yontem != protokol.DurdurmaYontemi {
		return time.Time{}, fmt.Errorf("%w: %q", errYontemBilinm, a.Yontem)
	}
	if a.Yineleme < 10_000 || a.Yineleme > 10_000_000 {
		return time.Time{}, fmt.Errorf("%w: yineleme %d", errArgGecersiz, a.Yineleme)
	}
	if a.SureSn < 1 || a.SureSn > protokol.EnCokDurdurmaSuresiSn {
		return time.Time{}, fmt.Errorf("%w: süre %d sn", errArgGecersiz, a.SureSn)
	}
	tuz, err := base64.StdEncoding.DecodeString(a.Tuz)
	if err != nil || len(tuz) < 8 || len(tuz) > 64 {
		return time.Time{}, fmt.Errorf("%w: tuz", errArgGecersiz)
	}
	ozet, err := base64.StdEncoding.DecodeString(a.Ozet)
	if err != nil || len(ozet) != 32 {
		return time.Time{}, fmt.Errorf("%w: özet", errArgGecersiz)
	}
	bitis := d.simdi().Add(time.Duration(a.SureSn) * time.Second)
	d.mu.Lock()
	defer d.mu.Unlock()
	d.budaKilitli()
	kalan := d.kayitlar[:0]
	for _, k := range d.kayitlar {
		if k.Islem != a.Islem {
			kalan = append(kalan, k)
		}
	}
	d.kayitlar = append(kalan, durdurmaKaydi{
		Islem: a.Islem, Yontem: a.Yontem, Tuz: tuz, Yineleme: a.Yineleme, Ozet: ozet, Bitis: bitis,
	})
	if err := d.kaydetKilitli(); err != nil {
		return bitis, fmt.Errorf("kod saklandı ama diske yazılamadı: %w", err)
	}
	return bitis, nil
}

// izinVerir, kodun islemi karsilayip karsilamadigini soyler: kaldirma kodu
// durdurmayi da kapsar, durdurma kodu kaldirmayi kapsamaz.
func izinVerir(kodIslemi, istenen string) bool {
	return kodIslemi == istenen || (kodIslemi == protokol.IslemKaldir && istenen == protokol.IslemDurdur)
}

// dogrula, kodu istenen islem icin dogrular. Basariliysa kod tuketilir (tek
// kullanimlik). Yanlis kod, o islemi karsilayan butun kodlarin yanlis
// sayacini artirir; sinir asilinca kod silinir.
func (d *durdurmaDeposu) dogrula(kod, islem string) error {
	d.mu.Lock()
	defer d.mu.Unlock()
	d.budaKilitli()
	var adaylar []int
	for n, k := range d.kayitlar {
		if izinVerir(k.Islem, islem) {
			adaylar = append(adaylar, n)
		}
	}
	if len(adaylar) == 0 {
		return errKodYok
	}
	for _, n := range adaylar {
		k := d.kayitlar[n]
		ozet, err := protokol.DurdurmaOzeti(kod, k.Tuz, k.Yineleme)
		if err == nil && subtle.ConstantTimeCompare(ozet, k.Ozet) == 1 {
			d.kayitlar = append(d.kayitlar[:n], d.kayitlar[n+1:]...)
			_ = d.kaydetKilitli()
			return nil
		}
	}
	silindi := false
	for _, n := range adaylar {
		d.kayitlar[n].Yanlis++
		if d.kayitlar[n].Yanlis >= enCokYanlis {
			silindi = true
		}
	}
	d.budaKilitli()
	_ = d.kaydetKilitli()
	if silindi {
		return errCokDeneme
	}
	return errKodGecersiz
}

// etkin, gecerli kodlardan en gec bitenin islemini ve bitisini dondurur.
func (d *durdurmaDeposu) etkin() (string, time.Time, bool) {
	d.mu.Lock()
	defer d.mu.Unlock()
	d.budaKilitli()
	var en *durdurmaKaydi
	for n := range d.kayitlar {
		if en == nil || d.kayitlar[n].Bitis.After(en.Bitis) {
			en = &d.kayitlar[n]
		}
	}
	if en == nil {
		return "", time.Time{}, false
	}
	return en.Islem, en.Bitis, true
}
