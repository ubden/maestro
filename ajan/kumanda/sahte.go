package kumanda

import (
	"context"
	"errors"
	"fmt"
	"os"
	"strings"
	"sync"
	"time"
	"unicode/utf16"

	"github.com/ubden/maestro/ajan/ekran"
	"github.com/ubden/maestro/ajan/fare"
	"github.com/ubden/maestro/ajan/klavye"
	"github.com/ubden/maestro/ajan/oge"
	"github.com/ubden/maestro/protokol"
)

// Sahte, sinama icin Arka'dir: hicbir girdi vermez, ne verilecegini kaydeder;
// sentetik monitorler, pencereler ve kare uretir. Her yontemi es zamanli
// cagrilabilir. KayitDosyasi verilirse her kayit satiri oraya da eklenir
// (servis uzerinden sinama: parca ayri surectir).
type Sahte struct {
	mu sync.Mutex

	Kilitli      bool
	MonitorListe []protokol.Monitor
	PencereListe []protokol.PencereBilgisi // Z sirasiyla; OnPlan olan on plandir
	ImlecDonuk   bool                      // fare girdisi "verildi" sayilir ama imlec kipirdamaz (UIPI)
	SesDurum     protokol.SesDurumu
	SesYok       bool
	MasaustuYok  bool
	ParlaklikYok bool
	ParlaklikDeg int
	Pano         string
	KayitDosyasi string
	// OlayKancasi (bos olabilir), her kayittan sonra cagrilir (kilit disinda).
	OlayKancasi func(kayit string)

	// OgeListesi, pencerelerin sahte ogeleridir (tutamac -> oge). OgeYap
	// gercek Planla kararlarini kullanir ve ogeyi degistirir.
	OgeListesi map[string][]oge.Ham
	// OgeKancasi (bos olabilir), her OgeYap'tan sonra kilit disinda cagrilir
	// (dugmenin yeni pencere acmasi gibi).
	OgeKancasi func(tutamac string, h oge.Ham, yontem string)
	// OgeSuren (nil olabilir), donmeyen basmanin kanalidir (oge.Sonuc.Suren).
	OgeSuren func(h oge.Ham) <-chan error

	kayitlar   []string
	konum      fare.Nokta
	basili     map[uint16]bool
	sonFare    time.Time
	sonKlavye  time.Time
	sonrakiPID uint32
}

// YeniSahte, iki monitorlu (solda 1920x1080 %100, sagda birincil 2560x1440
// %125) ve uc pencereli (on planda Not Defteri, Gezgin, yukseltilmis komut
// istemi) sahte arka kurar.
func YeniSahte() *Sahte {
	mon := ekran.MonitorleriNumarala([]protokol.Monitor{
		{Ad: `\\.\DISPLAY1`, Bolge: protokol.Dikdortgen{Sol: 0, Ust: 0, Genislik: 2560, Yukseklik: 1440}, Calisma: protokol.Dikdortgen{Sol: 0, Ust: 0, Genislik: 2560, Yukseklik: 1392}, DPI: 120, Olcek: 1.25, Birincil: true},
		{Ad: `\\.\DISPLAY2`, Bolge: protokol.Dikdortgen{Sol: -1920, Ust: 0, Genislik: 1920, Yukseklik: 1080}, Calisma: protokol.Dikdortgen{Sol: -1920, Ust: 0, Genislik: 1920, Yukseklik: 1040}, DPI: 96, Olcek: 1},
	})
	return &Sahte{
		MonitorListe: mon,
		PencereListe: []protokol.PencereBilgisi{
			{Tutamac: "0x1001", Baslik: "Adsız - Not Defteri", Sinif: "Notepad", Surec: "notepad.exe", PID: 100, Bolge: protokol.Dikdortgen{Sol: 200, Ust: 150, Genislik: 1200, Yukseklik: 800}, Monitor: 2, OnPlan: true, Uygulama: true},
			{Tutamac: "0x2002", Baslik: "Belgeler - Dosya Gezgini", Sinif: "CabinetWClass", Surec: "explorer.exe", PID: 200, Bolge: protokol.Dikdortgen{Sol: -1800, Ust: 100, Genislik: 1000, Yukseklik: 700}, Monitor: 1, Uygulama: true},
			{Tutamac: "0x3003", Baslik: "Yönetici: Komut İstemi", Sinif: "ConsoleWindowClass", Surec: "cmd.exe", PID: 300, Bolge: protokol.Dikdortgen{Sol: 1500, Ust: 900, Genislik: 900, Yukseklik: 450}, Monitor: 2, Yukseltilmis: true, Uygulama: true},
			{Tutamac: "0x4004", Baslik: "", Sinif: "Shell_TrayWnd", Surec: "explorer.exe", PID: 200, Bolge: protokol.Dikdortgen{Sol: 0, Ust: 1392, Genislik: 2560, Yukseklik: 48}, Monitor: 2},
		},
		SesDurum:     protokol.SesDurumu{Seviye: 40},
		ParlaklikDeg: 70,
		konum:        fare.Nokta{X: 1280, Y: 720},
		basili:       map[uint16]bool{},
		sonrakiPID:   4242,
	}
}

func (s *Sahte) kaydet(bicim string, arg ...any) {
	satir := fmt.Sprintf(bicim, arg...)
	s.kayitlar = append(s.kayitlar, satir)
	if s.KayitDosyasi != "" {
		if f, err := os.OpenFile(s.KayitDosyasi, os.O_CREATE|os.O_APPEND|os.O_WRONLY, 0o600); err == nil {
			_, _ = f.WriteString(satir + "\n")
			_ = f.Close()
		}
	}
}

// kayitBildir, kanca icin kilidin disinda cagrilir.
func (s *Sahte) kancaCagir(satirlar ...string) {
	s.mu.Lock()
	k := s.OlayKancasi
	s.mu.Unlock()
	if k != nil {
		for _, x := range satirlar {
			k(x)
		}
	}
}

// Kayitlar, simdiye dek kaydedilenlerin kopyasidir.
func (s *Sahte) Kayitlar() []string {
	s.mu.Lock()
	defer s.mu.Unlock()
	return append([]string(nil), s.kayitlar...)
}

// Temizle, kayitlari siler.
func (s *Sahte) Temizle() {
	s.mu.Lock()
	s.kayitlar = nil
	s.mu.Unlock()
}

// KullaniciFare ve KullaniciKlavye, gercek kullanicinin simdi fareyi /
// klavyeyi kullandigini benzetir.
func (s *Sahte) KullaniciFare() {
	s.mu.Lock()
	s.sonFare = time.Now()
	s.mu.Unlock()
}

func (s *Sahte) KullaniciKlavye() {
	s.mu.Lock()
	s.sonKlavye = time.Now()
	s.mu.Unlock()
}

// Basili, sahte klavyede su an basili sanal tuslardir.
func (s *Sahte) Basili() []uint16 {
	s.mu.Lock()
	defer s.mu.Unlock()
	var l []uint16
	for vk, b := range s.basili {
		if b {
			l = append(l, vk)
		}
	}
	return l
}

// Yazilan, kayitlardaki Unicode tus olaylarindan ve Enter/Tab'dan yazilan
// metni geri kurar (sinamada bayt bayt karsilastirma icin).
func Yazilan(kayitlar []string) string {
	var b strings.Builder
	var birimler []uint16
	bosalt := func() { b.WriteString(string(utf16.Decode(birimler))); birimler = nil }
	for _, k := range kayitlar {
		var v uint16
		switch {
		case strings.HasPrefix(k, "klavye U+") && strings.HasSuffix(k, "↓"):
			if _, err := fmt.Sscanf(strings.TrimPrefix(k, "klavye U+"), "%04X", &v); err == nil {
				birimler = append(birimler, v)
			}
		case strings.HasPrefix(k, "klavye vk0D/") && strings.HasSuffix(k, "↓"):
			bosalt()
			b.WriteByte('\n')
		case strings.HasPrefix(k, "klavye vk09/") && strings.HasSuffix(k, "↓"):
			bosalt()
			b.WriteByte('\t')
		}
	}
	bosalt()
	return b.String()
}

func (s *Sahte) Oturum() error {
	s.mu.Lock()
	defer s.mu.Unlock()
	if s.Kilitli {
		return &KilitHatasi{Neden: "oturum kilitli (sahte)"}
	}
	return nil
}

func (s *Sahte) Monitorler() ([]protokol.Monitor, protokol.Dikdortgen, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	return append([]protokol.Monitor(nil), s.MonitorListe...), ekran.SanalEkran(s.MonitorListe), nil
}

// SentetikPiksel, sahte karenin (x, y) sanal pikselindeki BGRA degeridir:
// mavi x'in, yesil y'nin alt baytidir, kirmizi sozde rastgeledir (PNG
// gercek ekran gibi sikissin; buyuk kare satir ici sinira sigmasin).
func SentetikPiksel(x, y int) [4]byte {
	h := uint32(x)*2654435761 ^ uint32(y)*2246822519
	h ^= h >> 15
	h *= 2246822519
	h ^= h >> 13
	return [4]byte{byte(x), byte(y), byte(h), 0}
}

func (s *Sahte) Yakala(b protokol.Dikdortgen, imlec bool) (*ekran.Kare, *protokol.Nokta, error) {
	k := ekran.YeniKare(b.Genislik, b.Yukseklik)
	for y := 0; y < b.Yukseklik; y++ {
		for x := 0; x < b.Genislik; x++ {
			p := SentetikPiksel(b.Sol+x, b.Ust+y)
			copy(k.BGRA[4*(y*b.Genislik+x):], p[:])
		}
	}
	s.mu.Lock()
	n := protokol.Nokta{X: s.konum.X, Y: s.konum.Y}
	s.kaydet("ekran yakala %v imlec=%v", b, imlec)
	s.mu.Unlock()
	return k, &n, nil
}

func (s *Sahte) Pencereler(hepsi bool, _ []protokol.Monitor) ([]protokol.PencereBilgisi, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	var l []protokol.PencereBilgisi
	for _, p := range s.PencereListe {
		if hepsi || p.Uygulama {
			l = append(l, p)
		}
	}
	return l, nil
}

func (s *Sahte) bul(t string) (int, error) {
	for i, p := range s.PencereListe {
		if p.Tutamac == t {
			return i, nil
		}
	}
	return -1, &ekran.Hata{Kod: protokol.HataPencereYok, Ileti: "pencere yok (sahte): " + t}
}

func (s *Sahte) PencereOku(t string, _ []protokol.Monitor) (protokol.PencereBilgisi, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	i, err := s.bul(t)
	if err != nil {
		return protokol.PencereBilgisi{}, err
	}
	return s.PencereListe[i], nil
}

func (s *Sahte) OnPlan(_ []protokol.Monitor) (*protokol.PencereBilgisi, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	for _, p := range s.PencereListe {
		if p.OnPlan {
			p := p
			return &p, nil
		}
	}
	return nil, nil
}

func (s *Sahte) NoktadakiPencere(x, y int, _ []protokol.Monitor) (*protokol.PencereBilgisi, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	for _, p := range s.PencereListe {
		if !p.Kucultulmus && p.Bolge.Icinde(x, y) {
			p := p
			return &p, nil
		}
	}
	return nil, nil
}

func yukseltilmisHata() error {
	return &ekran.Hata{Kod: protokol.HataYukseltilmis, Ileti: "pencere yükseltilmiş (sahte)"}
}

func (s *Sahte) Goster(t, islem string) error {
	s.mu.Lock()
	defer s.mu.Unlock()
	i, err := s.bul(t)
	if err != nil {
		return err
	}
	p := &s.PencereListe[i]
	if p.Yukseltilmis {
		return yukseltilmisHata()
	}
	switch islem {
	case protokol.PencereKucult:
		p.Kucultulmus, p.Buyutulmus = true, false
		if p.OnPlan {
			p.OnPlan = false
			s.siradakiniOneAl(i)
		}
	case protokol.PencereBuyut:
		p.Kucultulmus, p.Buyutulmus = false, true
	case protokol.PencereGeri:
		p.Kucultulmus, p.Buyutulmus = false, false
	}
	s.kaydet("pencere goster %s %s", t, islem)
	return nil
}

func (s *Sahte) siradakiniOneAl(haric int) {
	for j := range s.PencereListe {
		if j != haric && s.PencereListe[j].Uygulama && !s.PencereListe[j].Kucultulmus {
			s.PencereListe[j].OnPlan = true
			return
		}
	}
}

func (s *Sahte) Konumla(t string, r protokol.Dikdortgen) error {
	s.mu.Lock()
	defer s.mu.Unlock()
	i, err := s.bul(t)
	if err != nil {
		return err
	}
	p := &s.PencereListe[i]
	if p.Yukseltilmis {
		return yukseltilmisHata()
	}
	p.Bolge, p.Kucultulmus, p.Buyutulmus = r, false, false
	p.Monitor = ekran.MonitorBul(s.MonitorListe, r)
	s.kaydet("pencere konum %s %v", t, r)
	return nil
}

func (s *Sahte) KapatIste(t string) error {
	s.mu.Lock()
	defer s.mu.Unlock()
	i, err := s.bul(t)
	if err != nil {
		return err
	}
	if ekran.KabukPenceresi(s.PencereListe[i].Sinif) {
		return &ekran.Hata{Kod: protokol.HataKabukPenceresi, Ileti: "kabuk penceresi"}
	}
	if s.PencereListe[i].Yukseltilmis {
		return yukseltilmisHata()
	}
	on := s.PencereListe[i].OnPlan
	s.PencereListe = append(s.PencereListe[:i], s.PencereListe[i+1:]...)
	if on {
		s.siradakiniOneAl(-1)
	}
	s.kaydet("pencere kapat %s", t)
	return nil
}

func (s *Sahte) Odakla(t string, altIzni bool) (string, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	i, err := s.bul(t)
	if err != nil {
		return "", err
	}
	for j := range s.PencereListe {
		s.PencereListe[j].OnPlan = j == i
	}
	s.PencereListe[i].Kucultulmus = false
	// Z sirasinda one al.
	p := s.PencereListe[i]
	s.PencereListe = append(append([]protokol.PencereBilgisi{p}, s.PencereListe[:i]...), s.PencereListe[i+1:]...)
	s.kaydet("pencere odakla %s alt=%v", t, altIzni)
	return string(ekran.OdakDogrudan), nil
}

// sahteFare, fare.Surucu'dur.
type sahteFare struct{ s *Sahte }

func (s *Sahte) FareSurucu() fare.Surucu { return sahteFare{s} }

func (f sahteFare) Konum() (fare.Nokta, error) {
	f.s.mu.Lock()
	defer f.s.mu.Unlock()
	return f.s.konum, nil
}

func (f sahteFare) SanalEkran() (fare.Dikdortgen, error) {
	f.s.mu.Lock()
	defer f.s.mu.Unlock()
	v := ekran.SanalEkran(f.s.MonitorListe)
	return fare.Dikdortgen{Sol: v.Sol, Ust: v.Ust, Genislik: v.Genislik, Yukseklik: v.Yukseklik}, nil
}

func (f sahteFare) Tasi(n fare.Nokta, _ fare.Dikdortgen) error {
	f.s.mu.Lock()
	if !f.s.ImlecDonuk {
		f.s.konum = n
	}
	satir := fmt.Sprintf("fare tasi %d,%d", n.X, n.Y)
	f.s.kaydet("%s", satir)
	f.s.mu.Unlock()
	f.s.kancaCagir(satir)
	return nil
}

func (f sahteFare) Dugme(d fare.Dugme, bas bool) error {
	f.s.mu.Lock()
	yon := "birak"
	if bas {
		yon = "bas"
	}
	satir := fmt.Sprintf("fare %s %s", yon, d)
	f.s.kaydet("%s", satir)
	f.s.mu.Unlock()
	f.s.kancaCagir(satir)
	return nil
}

func (f sahteFare) Tekerlek(dy, dx int) error {
	f.s.mu.Lock()
	satir := fmt.Sprintf("fare tekerlek %d,%d", dy, dx)
	f.s.kaydet("%s", satir)
	f.s.mu.Unlock()
	f.s.kancaCagir(satir)
	return nil
}

// sahteKlavye, klavye.Surucu'dur.
type sahteKlavye struct{ s *Sahte }

func (s *Sahte) KlavyeSurucu() klavye.Surucu { return sahteKlavye{s} }

func (k sahteKlavye) Gonder(l []klavye.Olay) error {
	k.s.mu.Lock()
	var satirlar []string
	for _, o := range l {
		satir := "klavye " + o.String()
		k.s.kaydet("%s", satir)
		satirlar = append(satirlar, satir)
		if o.Bayrak&klavye.BayrakUnicode == 0 {
			k.s.basili[o.VK] = o.Bayrak&klavye.BayrakBirak == 0
		}
	}
	k.s.mu.Unlock()
	k.s.kancaCagir(satirlar...)
	return nil
}

func (k sahteKlavye) Basili(vk uint16) (bool, error) {
	k.s.mu.Lock()
	defer k.s.mu.Unlock()
	return k.s.basili[vk], nil
}

// TusBas, sahte klavyede tusu (dis kaynaktan) basili birakir.
func (s *Sahte) TusBas(vk uint16, basili bool) {
	s.mu.Lock()
	s.basili[vk] = basili
	s.mu.Unlock()
}

type sahteEtkinlik struct{ s *Sahte }

func (s *Sahte) Etkinlik() (Etkinlik, error) { return sahteEtkinlik{s}, nil }

func (e sahteEtkinlik) Fare() time.Time {
	e.s.mu.Lock()
	defer e.s.mu.Unlock()
	return e.s.sonFare
}

func (e sahteEtkinlik) Klavye() time.Time {
	e.s.mu.Lock()
	defer e.s.mu.Unlock()
	return e.s.sonKlavye
}

func (sahteEtkinlik) Durdur() {}

func (s *Sahte) Ses() (protokol.SesDurumu, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	if s.SesYok {
		return protokol.SesDurumu{}, errors.New("ses aygıtı yok (sahte)")
	}
	return s.SesDurum, nil
}

func (s *Sahte) SesAyarla(seviye *int, sessiz *bool) (protokol.SesDurumu, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	if s.SesYok {
		return protokol.SesDurumu{}, errors.New("ses aygıtı yok (sahte)")
	}
	if seviye != nil {
		s.SesDurum.Seviye = *seviye
	}
	if sessiz != nil {
		s.SesDurum.Sessiz = *sessiz
	}
	s.kaydet("ses ayarla %d sessiz=%v", s.SesDurum.Seviye, s.SesDurum.Sessiz)
	return s.SesDurum, nil
}

func (s *Sahte) MasaustuGoster() error {
	s.mu.Lock()
	defer s.mu.Unlock()
	if s.MasaustuYok {
		return errors.New("Shell.Application yok (sahte)")
	}
	s.kaydet("kabuk masaustu")
	return nil
}

func (s *Sahte) PanoOku() (string, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	return s.Pano, nil
}

func (s *Sahte) PanoYaz(m string) error {
	s.mu.Lock()
	defer s.mu.Unlock()
	s.Pano = m
	s.kaydet("pano yaz %d bayt", len(m))
	return nil
}

func (s *Sahte) EkranKapat() error {
	s.mu.Lock()
	defer s.mu.Unlock()
	s.kaydet("ekran kapat")
	return nil
}

func (s *Sahte) Parlaklik(d *int) (int, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	if s.ParlaklikYok {
		return 0, errors.New("parlaklık denetimi yok (dış ekran)")
	}
	if d != nil {
		s.ParlaklikDeg = *d
		s.kaydet("parlaklik %d", *d)
	}
	return s.ParlaklikDeg, nil
}

func (s *Sahte) UygulamaAc(hedef, arg string) (uint32, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	pid := s.sonrakiPID
	s.sonrakiPID++
	for i := range s.PencereListe {
		s.PencereListe[i].OnPlan = false
	}
	s.PencereListe = append([]protokol.PencereBilgisi{{Tutamac: fmt.Sprintf("0x%x", 0x9000+pid), Baslik: hedef, Surec: hedef + ".exe", PID: pid,
		Bolge: protokol.Dikdortgen{Sol: 100, Ust: 100, Genislik: 800, Yukseklik: 600}, Monitor: 2, OnPlan: true, Uygulama: true}}, s.PencereListe...)
	s.kaydet("uygulama ac %s %s", hedef, arg)
	return pid, nil
}

// IzlemeKaresi, bolgenin kucuk sentetik karesidir (hep ayni: hemen durulur).
func (s *Sahte) IzlemeKaresi(b protokol.Dikdortgen) (*ekran.Kare, error) {
	return ekran.YeniKare(min(b.Genislik, 32), min(b.Yukseklik, 32)), nil
}

// sahteAnahtar, gercekte oldugu gibi pencereler arasinda da benzersizdir;
// "ortak" ile baslayan, iki pencerede birden okunan ogedir.
func sahteAnahtar(t, a string) string {
	if strings.HasPrefix(a, "ortak") {
		return a
	}
	return t + "/" + a
}

func (s *Sahte) Ogeler(_ context.Context, t string) (oge.Okuma, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	if _, err := s.bul(t); err != nil {
		return oge.Okuma{}, err
	}
	l := append([]oge.Ham(nil), s.OgeListesi[t]...)
	for i := range l {
		l[i].Tutamac, l[i].Anahtar = t, sahteAnahtar(t, l[i].Anahtar)
		if !oge.DegerOkunur(l[i]) {
			l[i].Deger = ""
		}
	}
	return oge.Okuma{Ogeler: l, Bakilan: len(l)}, nil
}

func (s *Sahte) OgeYap(_ context.Context, t string, is oge.Is) (oge.Sonuc, error) {
	s.mu.Lock()
	var h *oge.Ham
	for i := range s.OgeListesi[t] {
		if sahteAnahtar(t, s.OgeListesi[t][i].Anahtar) == is.Anahtar {
			h = &s.OgeListesi[t][i]
		}
	}
	if h == nil {
		s.mu.Unlock()
		return oge.Sonuc{}, oge.ErrYok
	}
	r := oge.Sonuc{Oge: *h}
	r.Oge.Tutamac = t
	var err error
	if r.Yontem, err = oge.Planla(*h, is); err != nil {
		s.mu.Unlock()
		return r, err
	}
	switch r.Yontem {
	case oge.YontemDeger:
		h.Deger, r.Dogrulandi = is.Metin, true
	case oge.YontemIsaret:
		h.IsaretDurumu = 1 - h.IsaretDurumu
	case oge.YontemSec:
		h.Secili = true
	case oge.YontemAc:
		h.AcilirDurumu = oge.AcilirAcik
	case oge.YontemKapat:
		h.AcilirDurumu = oge.AcilirKapali
	case oge.YontemOdak:
		h.Odakta = true
	}
	if r.Yontem != oge.YontemGerekmez && r.Yontem != oge.YontemFare && r.Yontem != oge.YontemKlavye {
		s.kaydet("oge %s %s %q", r.Yontem, t, h.Ad)
	}
	kanca, son := s.OgeKancasi, r.Oge
	if s.OgeSuren != nil {
		r.Suren = s.OgeSuren(r.Oge)
	}
	s.mu.Unlock()
	if kanca != nil {
		kanca(t, son, r.Yontem)
	}
	return r, nil
}
