package merkez

import (
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"sync"
	"time"

	"github.com/ubden/maestro/protokol"
)

// AjanKaydi, ajanlar.json icindeki tek ajandir. Belirtecin kendisi saklanmaz,
// yalniz SHA-256 ozeti durur.
type AjanKaydi struct {
	ID           string         `json:"id"`
	Ad           string         `json:"ad"`
	BelirtecOzet string         `json:"belirtec_ozet"`
	Durum        string         `json:"durum"`
	Olusturma    time.Time      `json:"olusturma"`
	SonGorulme   time.Time      `json:"son_gorulme,omitzero"`
	Bilgi        protokol.Bilgi `json:"bilgi"`
	Surum        string         `json:"surum,omitempty"`
	// Izinler, ajanin Maestro'ya soz/komut gonderme izinleridir
	// (protokol.AjanIzinleri). Eski dosyada yoktur: depoAc gecis kuralini
	// uygular (mevcut ajan: hepsi acik, bugunku davranis) ve dosyayi bir kez
	// yeniden yazar. Yeni kayit hepsi kapali baslar (kayitIsle).
	Izinler *protokol.AjanIzinleri `json:"izinler,omitempty"`
}

// izinleri, kaydin izinleridir; alan yoksa (olmamali: depoAc doldurur)
// gecis kuralinin degeri (hepsi acik).
func (a *AjanKaydi) izinleri() protokol.AjanIzinleri {
	if a.Izinler == nil {
		return protokol.TumuAcik()
	}
	return *a.Izinler
}

type depoDosyasi struct {
	Varsayilan string       `json:"varsayilan"`
	Ajanlar    []*AjanKaydi `json:"ajanlar"`
}

// depo, ajan kayitlarini bellekte tutar ve her degisiklikte diske atomik yazar.
type depo struct {
	mu   sync.Mutex
	yol  string
	veri depoDosyasi
}

var errAjanYok = errors.New("ajan yok")

func depoAc(yol string) (*depo, error) {
	d := &depo{yol: yol}
	ham, err := os.ReadFile(yol)
	if errors.Is(err, os.ErrNotExist) {
		return d, nil
	}
	if err != nil {
		return nil, fmt.Errorf("ajan deposu okunamadi: %w", err)
	}
	if err := json.Unmarshal(ham, &d.veri); err != nil {
		return nil, fmt.Errorf("ajan deposu bozuk (%s): %w", yol, err)
	}
	if n := d.izinGecisi(); n > 0 {
		// Gecis bir kez diske yazilir (sonraki acilista alan vardir).
		// Yazilamazsa bellekteki deger gecerlidir; sonraki degisiklik yazar.
		_ = d.kaydetKilitli()
	}
	return d, nil
}

// izinGecisi, izinleri olmayan (eski) kayitlara gecis kuralini uygular:
// mevcut ajanin bugunku davranisi korunur (masa, dinleme, el acik).
// Doldurulan kayit sayisini dondurur.
func (d *depo) izinGecisi() int {
	n := 0
	for _, a := range d.veri.Ajanlar {
		if a.Izinler == nil {
			iz := protokol.TumuAcik()
			a.Izinler = &iz
			n++
		}
	}
	return n
}

// atomikYaz, veriyi ayni klasorde gecici dosyaya yazip yeniden adlandirir.
func atomikYaz(yol string, veri []byte, izin os.FileMode) error {
	gecici, err := os.CreateTemp(filepath.Dir(yol), filepath.Base(yol)+".*.tmp")
	if err != nil {
		return err
	}
	geciciYol := gecici.Name()
	temizle := func() { _ = os.Remove(geciciYol) }
	if _, err := gecici.Write(veri); err != nil {
		gecici.Close()
		temizle()
		return err
	}
	if err := gecici.Sync(); err != nil {
		gecici.Close()
		temizle()
		return err
	}
	if err := gecici.Close(); err != nil {
		temizle()
		return err
	}
	if err := os.Chmod(geciciYol, izin); err != nil {
		temizle()
		return err
	}
	if err := os.Rename(geciciYol, yol); err != nil {
		temizle()
		return err
	}
	return nil
}

// kaydetKilitli, kilit tutulurken cagrilir.
func (d *depo) kaydetKilitli() error {
	ham, err := json.MarshalIndent(&d.veri, "", "  ")
	if err != nil {
		return err
	}
	return atomikYaz(d.yol, append(ham, '\n'), 0o600)
}

func (d *depo) bulKilitli(id string) *AjanKaydi {
	for _, a := range d.veri.Ajanlar {
		if a.ID == id {
			return a
		}
	}
	return nil
}

func kopya(a *AjanKaydi) *AjanKaydi {
	k := *a
	k.Bilgi.Yetenekler = append([]string(nil), a.Bilgi.Yetenekler...)
	k.Bilgi.Ag = append([]protokol.AgArayuzu(nil), a.Bilgi.Ag...)
	if a.Izinler != nil {
		iz := *a.Izinler
		k.Izinler = &iz
	}
	return &k
}

// bul, kaydin kopyasini dondurur; yoksa nil.
func (d *depo) bul(id string) *AjanKaydi {
	d.mu.Lock()
	defer d.mu.Unlock()
	if a := d.bulKilitli(id); a != nil {
		return kopya(a)
	}
	return nil
}

// tumu, butun kayitlarin kopyasini ve varsayilan ajan kimligini dondurur.
func (d *depo) tumu() ([]*AjanKaydi, string) {
	d.mu.Lock()
	defer d.mu.Unlock()
	liste := make([]*AjanKaydi, 0, len(d.veri.Ajanlar))
	for _, a := range d.veri.Ajanlar {
		liste = append(liste, kopya(a))
	}
	return liste, d.varsayilanKilitli()
}

// varsayilanKilitli, varsayilan ajan hala etkinse kimligini dondurur.
func (d *depo) varsayilanKilitli() string {
	if a := d.bulKilitli(d.veri.Varsayilan); a != nil && a.Durum == protokol.DurumEtkin {
		return a.ID
	}
	return ""
}

// ekle, yeni ajani kaydeder. Ad etkin ajanlar arasinda cakisiyorsa sonuna
// sayi eklenir. Etkin bir varsayilan yoksa yeni ajan varsayilan olur.
func (d *depo) ekle(a *AjanKaydi) (*AjanKaydi, error) {
	d.mu.Lock()
	defer d.mu.Unlock()
	if d.bulKilitli(a.ID) != nil {
		return nil, fmt.Errorf("ajan kimligi cakisti: %s", a.ID)
	}
	temel := a.Ad
	for n := 2; d.adKullanimdaKilitli(a.Ad, ""); n++ {
		a.Ad = fmt.Sprintf("%s %d", temel, n)
	}
	onceki := d.veri
	d.veri.Ajanlar = append(append([]*AjanKaydi(nil), d.veri.Ajanlar...), a)
	if d.varsayilanKilitli() == "" {
		d.veri.Varsayilan = a.ID
	}
	if err := d.kaydetKilitli(); err != nil {
		d.veri = onceki
		return nil, err
	}
	return kopya(a), nil
}

// adKullanimdaKilitli, adin (duzlenmis haliyle) haric tutulan disinda etkin
// bir ajanda olup olmadigina bakar.
func (d *depo) adKullanimdaKilitli(ad, haric string) bool {
	duz := AdDuzle(ad)
	for _, a := range d.veri.Ajanlar {
		if a.ID != haric && a.Durum == protokol.DurumEtkin && AdDuzle(a.Ad) == duz {
			return true
		}
	}
	return false
}

// guncelle, kaydi degistirir ve diske yazar. Yazim basarisizsa degisiklik
// geri alinir.
func (d *depo) guncelle(id string, degistir func(*AjanKaydi) error) (*AjanKaydi, error) {
	d.mu.Lock()
	defer d.mu.Unlock()
	a := d.bulKilitli(id)
	if a == nil {
		return nil, errAjanYok
	}
	onceki := *a
	if err := degistir(a); err != nil {
		*a = onceki
		return nil, err
	}
	if err := d.kaydetKilitli(); err != nil {
		*a = onceki
		return nil, err
	}
	return kopya(a), nil
}

var errAdKullanimda = errors.New("ad kullanimda")

// adDegistir, ajanin adini degistirir; ad baska etkin ajandaysa reddeder.
func (d *depo) adDegistir(id, ad string) (*AjanKaydi, error) {
	d.mu.Lock()
	kullanimda := d.adKullanimdaKilitli(ad, id)
	d.mu.Unlock()
	if kullanimda {
		return nil, errAdKullanimda
	}
	return d.guncelle(id, func(a *AjanKaydi) error {
		a.Ad = ad
		return nil
	})
}

// varsayilanYap, varsayilan ajani degistirir.
func (d *depo) varsayilanYap(id string) error {
	d.mu.Lock()
	defer d.mu.Unlock()
	a := d.bulKilitli(id)
	if a == nil || a.Durum != protokol.DurumEtkin {
		return errAjanYok
	}
	onceki := d.veri.Varsayilan
	d.veri.Varsayilan = id
	if err := d.kaydetKilitli(); err != nil {
		d.veri.Varsayilan = onceki
		return err
	}
	return nil
}
