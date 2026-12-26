package merkez

import (
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"regexp"
	"sort"
	"sync"
	"time"

	"github.com/ubden/maestro/protokol"
)

// gorev, merkezin izledigi tek gorevdir.
type gorev struct {
	id         string
	ajanID     string
	ajanAd     string
	tur        string
	zamanAsimi int
	baslangic  time.Time
	bag        *baglanti // gorevin yollandigi baglanti (degismez)

	mu       sync.Mutex
	bitti    bool
	bitis    time.Time
	kod      int
	hata     string
	sonuc    json.RawMessage
	parcalar []protokol.CiktiParcasi
	boyut    int
	atilan   int           // bastan atilan parca sayisi (1 MiB siniri)
	degisti  chan struct{} // her degisiklikte kapatilip yenilenir
	sayac    *time.Timer

	// Asama 9 (ekran ve girdi gorevleri) ve Asama 10 (tv).
	kaynak string // isteyen (GorevIstegi.Kaynak, temizlenmis)
	ozet   string // kullanim ozeti (gizli metin icermez)
	gizli  bool   // argumanda gizli metin vardi (klavye yaz, pano_yaz)
	// ozelSonuc, saklanmayan tam sonuctur (ekran goruntusunun pikselleri, pano
	// icerigi): yalniz ilk tuketiciye (bekleyen akis ya da merkezin zinciri)
	// bir kez verilir, en cok ozelSonucOmru bellekte kalir; diske ve
	// GET /yerel/gorev yanitina hicbir zaman girmez.
	ozelSonuc json.RawMessage
	ozelSayac *time.Timer
}

var gorevKimligiDeseni = regexp.MustCompile(`^g_[0-9a-f]{12}$`)

// ciktiEkle, yeni cikti parcasini ekler; toplam 1 MiB'i asarsa bastan atar.
func (g *gorev) ciktiEkle(akis, veri string) {
	g.mu.Lock()
	defer g.mu.Unlock()
	if g.bitti || veri == "" {
		return
	}
	g.parcalar = append(g.parcalar, protokol.CiktiParcasi{Akis: akis, Veri: veri})
	g.boyut += len(veri)
	for g.boyut > enBuyukCikti && len(g.parcalar) > 1 {
		g.boyut -= len(g.parcalar[0].Veri)
		g.parcalar = g.parcalar[1:]
		g.atilan++
	}
	g.haberVerKilitli()
}

func (g *gorev) haberVerKilitli() {
	close(g.degisti)
	g.degisti = make(chan struct{})
}

// durum, gorevin o anki ozetini dondurur. Komsu ayni akis parcalari birlesir.
func (g *gorev) durum() protokol.GorevDurumu {
	g.mu.Lock()
	defer g.mu.Unlock()
	d := protokol.GorevDurumu{
		Gorev:        g.id,
		Ajan:         g.ajanID,
		AjanAd:       g.ajanAd,
		Tur:          g.tur,
		Durum:        protokol.GorevCalisiyor,
		Baslangic:    g.baslangic,
		ZamanAsimiSn: g.zamanAsimi,
		Cikti:        []protokol.CiktiParcasi{},
	}
	if g.bitti {
		d.Durum = protokol.GorevBitti
		d.Bitis = g.bitis
		d.Kod = g.kod
		d.Hata = g.hata
		d.Sonuc = g.sonuc
	}
	for _, p := range g.parcalar {
		if n := len(d.Cikti); n > 0 && d.Cikti[n-1].Akis == p.Akis {
			d.Cikti[n-1].Veri += p.Veri
			continue
		}
		d.Cikti = append(d.Cikti, p)
	}
	return d
}

// gorevBaslat, gorevi kaydeder ve ajana yollar.
func (m *Merkez) gorevBaslat(ajan *AjanKaydi, b *baglanti, istek *protokol.GorevIstegi) (*gorev, error) {
	id, err := rastgeleKimlik("g_")
	if err != nil {
		return nil, err
	}
	zaman := istek.ZamanAsimiSn
	if zaman <= 0 {
		zaman = protokol.VarsayilanZamanAsimi(istek.Tur)
	}
	if zaman > enCokZamanAsimi {
		zaman = enCokZamanAsimi
	}
	g := &gorev{
		id:         id,
		ajanID:     ajan.ID,
		ajanAd:     ajan.Ad,
		tur:        istek.Tur,
		zamanAsimi: zaman,
		baslangic:  m.simdi().UTC(),
		bag:        b,
		degisti:    make(chan struct{}),
	}
	if protokol.KayitliTur(istek.Tur) {
		// Gonderimden once: hizli ajan, asagidaki kayit yazilmadan bitirebilir.
		g.kaynak = kaynakTemizle(istek.Kaynak)
		g.ozet, g.gizli = protokol.KullanimOzeti(istek.Tur, istek.Arg)
	}
	m.mu.Lock()
	m.gorevler[id] = g
	m.mu.Unlock()

	if err := b.yaz(&protokol.GorevMesaji{Gorev: id, Tur: istek.Tur, Arg: istek.Arg, ZamanAsimiSn: zaman}); err != nil {
		m.mu.Lock()
		delete(m.gorevler, id)
		m.mu.Unlock()
		return nil, err
	}

	// Ajan zaman asimini bildirmezse merkez gorevi kendisi kapatir.
	g.mu.Lock()
	if !g.bitti {
		g.sayac = time.AfterFunc(time.Duration(zaman)*time.Second+gorevEkSure, func() {
			_ = b.yaz(&protokol.IptalMesaji{Gorev: id})
			m.gorevBitir(g, -1, protokol.HataZamanAsimi, nil)
		})
	}
	g.mu.Unlock()

	m.gunluk.Printf("görev başladı: %s (%s) → %s (%s)", id, istek.Tur, ajan.ID, ajan.Ad)
	if protokol.KayitliTur(istek.Tur) {
		m.kullanimBasladi(g)
	}
	m.olaylar.yayinla(protokol.Olay{Olay: protokol.OlayGorevBasladi, Zaman: g.baslangic, Ajan: ajan.ID, Ad: ajan.Ad, Gorev: id, Tur: istek.Tur})
	return g, nil
}

// gorevBul, bellekteki gorevi dondurur.
func (m *Merkez) gorevBul(id string) *gorev {
	m.mu.Lock()
	defer m.mu.Unlock()
	return m.gorevler[id]
}

// ciktiAl, ajandan gelen cikti cercevesini goreve ekler.
func (m *Merkez) ciktiAl(b *baglanti, c *protokol.Cikti) {
	g := m.gorevBul(c.Gorev)
	if g == nil || g.bag != b {
		return
	}
	akis := protokol.AkisOut
	if c.Akis == protokol.AkisErr {
		akis = protokol.AkisErr
	}
	g.ciktiEkle(akis, c.Veri)
}

// bittiAl, ajandan gelen bitti cercevesini isler.
func (m *Merkez) bittiAl(b *baglanti, bt *protokol.Bitti) {
	g := m.gorevBul(bt.Gorev)
	if g == nil || g.bag != b {
		return
	}
	m.gorevBitir(g, bt.Kod, metinTemizle(bt.Hata, bilgiMetinEnCok), bt.Sonuc)
}

// gorevBitir, gorevi kapatir (bir kez), diske yazar ve olay yayinlar.
func (m *Merkez) gorevBitir(g *gorev, kod int, hata string, sonuc json.RawMessage) {
	g.mu.Lock()
	if g.bitti {
		g.mu.Unlock()
		return
	}
	g.bitti = true
	g.bitis = m.simdi().UTC()
	g.kod = kod
	g.hata = hata
	g.sonucuAyirKilitli(sonuc)
	if g.sayac != nil {
		g.sayac.Stop()
	}
	g.mu.Unlock()
	// Bekleyen akislar, cikti diske yazildiktan sonra haberdar edilir; boylece
	// "bitti"yi goren istemci gorev dosyasini da bulur.
	defer func() {
		g.mu.Lock()
		g.haberVerKilitli()
		g.mu.Unlock()
	}()

	// Bellekte yalniz son N bitmis gorev tutulur.
	m.mu.Lock()
	m.bitenSira = append(m.bitenSira, g.id)
	for len(m.bitenSira) > saklananGorev {
		delete(m.gorevler, m.bitenSira[0])
		m.bitenSira = m.bitenSira[1:]
	}
	m.mu.Unlock()

	d := g.durum()
	if err := m.gorevDiskeYaz(&d); err != nil {
		m.gunluk.Printf("görev çıktısı diske yazılamadı (%s): %v", g.id, err)
	}
	if hata != "" {
		m.gunluk.Printf("görev bitti: %s (kod %d, hata %s)", g.id, kod, hata)
	} else {
		m.gunluk.Printf("görev bitti: %s (kod %d)", g.id, kod)
	}
	if protokol.KayitliTur(g.tur) {
		m.kullanimBitti(g, kod, hata)
	}
	k := kod
	m.olaylar.yayinla(protokol.Olay{Olay: protokol.OlayGorevBitti, Zaman: d.Bitis, Ajan: g.ajanID, Ad: g.ajanAd, Gorev: g.id, Tur: g.tur, Kod: &k, Hata: hata})
}

func (m *Merkez) gorevDosyasi(id string) string {
	return filepath.Join(m.ayar.VeriDizini, GorevlerKlasoru, id+".json")
}

func (m *Merkez) gorevDiskeYaz(d *protokol.GorevDurumu) error {
	ham, err := json.Marshal(d)
	if err != nil {
		return err
	}
	if err := atomikYaz(m.gorevDosyasi(d.Gorev), ham, 0o600); err != nil {
		return err
	}
	m.gorevDosyalariniBudama()
	return nil
}

// gorevDisktenOku, bellekte olmayan (ornegin yeniden baslatma oncesi) gorevi okur.
func (m *Merkez) gorevDisktenOku(id string) (*protokol.GorevDurumu, error) {
	if !gorevKimligiDeseni.MatchString(id) {
		return nil, os.ErrNotExist
	}
	ham, err := os.ReadFile(m.gorevDosyasi(id))
	if err != nil {
		return nil, err
	}
	var d protokol.GorevDurumu
	if err := json.Unmarshal(ham, &d); err != nil {
		return nil, err
	}
	if d.Cikti == nil {
		d.Cikti = []protokol.CiktiParcasi{}
	}
	return &d, nil
}

var budamaKilidi sync.Mutex

// gorevDosyalariniBudama, gorevler/ klasorunde yalniz son 200 dosyayi birakir.
func (m *Merkez) gorevDosyalariniBudama() {
	budamaKilidi.Lock()
	defer budamaKilidi.Unlock()
	klasor := filepath.Join(m.ayar.VeriDizini, GorevlerKlasoru)
	girdiler, err := os.ReadDir(klasor)
	if err != nil {
		if !errors.Is(err, os.ErrNotExist) {
			m.gunluk.Printf("görev klasörü okunamadı: %v", err)
		}
		return
	}
	type dosya struct {
		ad    string
		zaman time.Time
	}
	var dosyalar []dosya
	for _, g := range girdiler {
		if g.IsDir() || filepath.Ext(g.Name()) != ".json" {
			continue
		}
		bilgi, err := g.Info()
		if err != nil {
			continue
		}
		dosyalar = append(dosyalar, dosya{g.Name(), bilgi.ModTime()})
	}
	if len(dosyalar) <= saklananGorev {
		return
	}
	sort.Slice(dosyalar, func(i, j int) bool { return dosyalar[i].zaman.After(dosyalar[j].zaman) })
	for _, d := range dosyalar[saklananGorev:] {
		_ = os.Remove(filepath.Join(klasor, d.ad))
	}
}
