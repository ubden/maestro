// Paket kumanda, Asama 9 gorevlerini (ekran_goruntusu, pencereler, pencere,
// fare, klavye, kisayol) oturum parcasinda yurutur ve emniyet kurallarini
// tek yerde uygular:
//
//   - Oturum kilitli, bagli degil ya da giris masaustu guvenli masaustuyse
//     (kilit ekrani, UAC) is yapilmaz: oturum_kilitli. (Istisna: Core Audio
//     ile ses islemleri; masaustune dokunmaz.)
//   - Girdi gorevleri (fare, klavye, kisayol, pencere) oturum basina tek
//     kilitten gecer: ikisi hic ic ice girmez (bekleme en cok 5 sn, sonra
//     girdi_mesgul).
//   - Fare ve klavye gorevi surerken sahibinin gercek fare/klavye kullanimi
//     dusuk duzey kancalarla izlenir (yalniz "oldu mu"; tus icerigi asla):
//     surukleme ve yazma varsayilan olarak durur (kullanici_etkin), tek tik
//     ve tek akor surer ama sonucta bildirilir.
//   - Yukseltilmis (yonetici) pencereye girdi verilemez (UIPI): on plan / hedef
//     pencerenin butunluk duzeyi once denetlenir, yukseltilmis_pencere doner.
//   - Sinirlar: metin 2000 karakter, 10000 tus olayi, akor 6 tus x 50 tekrar,
//     surukleme 10 sn, tekerlek 50 centik, tik 3; bizim bastigimiz tus ve
//     dugmeler her durumda birakilir (bekciler: klavye 2 sn, fare 10 sn).
//   - Yazilan metin ve pano icerigi hicbir gunluge ve sonuca yazilmaz.
//   - Ekran goruntusu yalniz bellekte tutulur; diske yazilmaz, kucukse satir
//     ici doner, buyukse merkezin verdigi hazir imzali adrese yuklenir.
package kumanda

import (
	"bytes"
	"context"
	"encoding/base64"
	"encoding/json"
	"errors"
	"fmt"
	"log"
	"math"
	"math/rand/v2"
	"net/http"
	"strings"
	"sync"
	"time"

	"github.com/ubden/maestro/ajan/ekran"
	"github.com/ubden/maestro/ajan/fare"
	"github.com/ubden/maestro/ajan/klavye"
	"github.com/ubden/maestro/ajan/oge"
	"github.com/ubden/maestro/aktarim"
	"github.com/ubden/maestro/protokol"
)

// Sinirlar.
const (
	EnCokSurukleMs      = 10000
	EnCokTasiMs         = 5000
	VarsayilanSurukleMs = 400
	EnCokTekerlek       = 50 // centik (her biri 120 birim)
	EnCokTik            = 3
	// TutmaSiniri, "bas" ile basili birakilan fare dugmesinin son fare
	// gorevinden sonra en cok basili kalacagi suredir (bekci birakir).
	TutmaSiniri = 10 * time.Second
	// VarsayilanKilitBekleme, girdi kilidi icin en uzun beklemedir.
	VarsayilanKilitBekleme = 5 * time.Second
	adimAraligi            = 10 * time.Millisecond
	tikAraligi             = 60 * time.Millisecond
	degistiriciBekleme     = 600 * time.Millisecond
)

// ErrKilitli, oturum girdiye kapaliyken Arka.Oturum'un dondurdugu hatadir.
var ErrKilitli = errors.New("oturum kilitli ya da bağlı değil")

// KilitHatasi, oturumun neden kapali oldugunu tasir (errors.Is(err, ErrKilitli)).
type KilitHatasi struct{ Neden string }

func (h *KilitHatasi) Error() string { return "oturum girdiye kapalı: " + h.Neden }
func (h *KilitHatasi) Unwrap() error { return ErrKilitli }

// Etkinlik, gercek kullanicinin fare ve klavye etkinligini izler (yalniz son
// zaman; ne yapildigi tutulmaz).
type Etkinlik interface {
	Fare() time.Time
	Klavye() time.Time
	Durdur()
}

// Arka, kumandanin isletim sistemi katmanidir (Windows: Gercek; sinama: Sahte).
// Pencere tutamaclari dizgedir ("0x1a2b").
type Arka interface {
	Oturum() error
	Monitorler() ([]protokol.Monitor, protokol.Dikdortgen, error)
	Yakala(b protokol.Dikdortgen, imlec bool) (*ekran.Kare, *protokol.Nokta, error)
	Pencereler(hepsi bool, m []protokol.Monitor) ([]protokol.PencereBilgisi, error)
	PencereOku(tutamac string, m []protokol.Monitor) (protokol.PencereBilgisi, error)
	OnPlan(m []protokol.Monitor) (*protokol.PencereBilgisi, error)
	NoktadakiPencere(x, y int, m []protokol.Monitor) (*protokol.PencereBilgisi, error)
	Goster(tutamac, islem string) error
	Konumla(tutamac string, gorunen protokol.Dikdortgen) error
	KapatIste(tutamac string) error
	Odakla(tutamac string, altIzni bool) (string, error)
	FareSurucu() fare.Surucu
	KlavyeSurucu() klavye.Surucu
	Etkinlik() (Etkinlik, error)
	Ses() (protokol.SesDurumu, error)
	SesAyarla(seviye *int, sessiz *bool) (protokol.SesDurumu, error)
	MasaustuGoster() error
	PanoOku() (string, error)
	PanoYaz(metin string) error
	EkranKapat() error
	Parlaklik(deger *int) (int, error)
	UygulamaAc(hedef, arg string) (uint32, error)
	// IzlemeKaresi, yalniz degisim olcmek icindir (disari cikmaz).
	IzlemeKaresi(b protokol.Dikdortgen) (*ekran.Kare, error)
	// Ogeler ve OgeYap (0.9.0), pencerenin ogelerini okur ve daha once
	// okunmus ogeye is yaptirir (ajan/oge).
	Ogeler(ctx context.Context, tutamac string) (oge.Okuma, error)
	OgeYap(ctx context.Context, tutamac string, is oge.Is) (oge.Sonuc, error)
}

// Durum, tepside gosterilen kullanim durumudur.
type Durum struct {
	// Kullaniyor, bir girdi gorevinin surdugunu soyler ("Maestro bu
	// bilgisayari kullaniyor").
	Kullaniyor bool
	Tur        string // fare | klavye | kisayol | pencere | adimlar
	Ozet       string // gizli metin icermez
	SonGirdi   time.Time
	SonEkran   time.Time
	EkranAlani string
}

// Ayar, kumandanin ayarlaridir.
type Ayar struct {
	Arka Arka
	// Durum (bos olabilir), her degisiklikte cagrilir (tepsi). Kisa surmeli.
	Durum func(Durum)
	// Gunluk (bos olabilir): gorev basina tek ozet satiri; metin yazilmaz.
	Gunluk *log.Logger
	// HTTP, ekran goruntusunun S3'e yuklenmesinde kullanilir.
	HTTP *http.Client
	// KilitBekleme, girdi kilidi icin en uzun bekleme (0: 5 sn).
	KilitBekleme time.Duration
	// AltYok, pencereyi one getirmede son care olan Alt tusu hilesini
	// kapatir (gelistirme denemesinde sahibin penceresine tus gitmesin).
	AltYok bool
	// FareHizSiniri, fare adimi (0: fare.VarsayilanHizSiniri).
	FareHizSiniri int
	// MasaAc (0.7.22; bos olabilir), masa_ac kisayolunda oturumdaki masa penceresini acar. Bossa (masa kipi
	// bu oturumda yok) masa_ac "desteklenmiyor" doner.
	MasaAc func() error

	// Sinama icin.
	Simdi func() time.Time
	Uyu   func(ctx context.Context, d time.Duration) error
}

// Yurutucu, istemci.Yurutucu ile ayni bicimdeki gorev islevidir.
type Yurutucu = func(ctx context.Context, arg json.RawMessage, cikti func(akis, veri string)) (int, string, any)

// Kumanda, tek oturumun gorev yurutucusudur.
type Kumanda struct {
	a   Ayar
	sem chan struct{}

	mu    sync.Mutex
	durum Durum
	f     *fare.Fare
	konak string // merkezin konagi (MerkezAyarla)
	depo  *oge.Depo
}

// Yeni, kumandayi kurar.
func Yeni(a Ayar) *Kumanda {
	if a.KilitBekleme <= 0 {
		a.KilitBekleme = VarsayilanKilitBekleme
	}
	if a.Simdi == nil {
		a.Simdi = time.Now
	}
	if a.Uyu == nil {
		a.Uyu = uyu
	}
	if a.HTTP == nil {
		tr := http.DefaultTransport.(*http.Transport).Clone()
		tr.ResponseHeaderTimeout = 2 * time.Minute
		a.HTTP = &http.Client{Transport: tr}
	}
	return &Kumanda{a: a, sem: make(chan struct{}, 1), depo: oge.YeniDepo(1000 + rand.IntN(8000))}
}

func uyu(ctx context.Context, d time.Duration) error {
	if d <= 0 {
		return ctx.Err()
	}
	t := time.NewTimer(d)
	defer t.Stop()
	select {
	case <-ctx.Done():
		return ctx.Err()
	case <-t.C:
		return nil
	}
}

// OnPlanPenceresi (Asama 13.8, salt okunur), on plandaki pencerenin
// bilgisidir: el kontrolunun firlatma icerigi (Gezgin'de secili dosya) icin.
func (k *Kumanda) OnPlanPenceresi() (*protokol.PencereBilgisi, error) {
	mon, _, err := k.a.Arka.Monitorler()
	if err != nil {
		return nil, err
	}
	return k.a.Arka.OnPlan(mon)
}

// PanoMetni (Asama 13.8, salt okunur), panodaki metindir (en cok
// protokol.EnCokPano; metin gunluge yazilmaz).
func (k *Kumanda) PanoMetni() (string, error) { return k.a.Arka.PanoOku() }

// Gorevler, gorev turu -> yurutucu tablosudur.
func (k *Kumanda) Gorevler() map[string]Yurutucu {
	return map[string]Yurutucu{
		protokol.TurEkranGoruntusu: k.ekranYurut,
		protokol.TurPencereler:     k.pencerelerYurut,
		protokol.TurPencere:        k.pencereYurut,
		protokol.TurFare:           k.fareYurut,
		protokol.TurKlavye:         k.klavyeYurut,
		protokol.TurKisayol:        k.kisayolYurut,
		protokol.TurOgeler:         k.ogelerYurut,
		protokol.TurAdimlar:        k.adimlarYurut,
	}
}

// Yetenekler, bu kumandanin bildirdigi yeteneklerdir.
func Yetenekler() []string {
	return []string{protokol.YetenekEkran, protokol.YetenekPencere, protokol.YetenekGirdi, protokol.YetenekKisayol, protokol.YetenekOge}
}

// Kapat, basili birakilmis fare dugmesini birakir.
func (k *Kumanda) Kapat() {
	k.mu.Lock()
	f := k.f
	k.f = nil
	k.mu.Unlock()
	if f != nil {
		_ = f.Kapat()
	}
}

// Durumu, son kullanim durumudur.
func (k *Kumanda) Durumu() Durum {
	k.mu.Lock()
	defer k.mu.Unlock()
	return k.durum
}

func (k *Kumanda) durumDegistir(f func(*Durum)) {
	k.mu.Lock()
	f(&k.durum)
	d := k.durum
	k.mu.Unlock()
	if k.a.Durum != nil {
		k.a.Durum(d)
	}
}

func (k *Kumanda) gunluk(bicim string, arg ...any) {
	if k.a.Gunluk != nil {
		k.a.Gunluk.Printf("kumanda: "+bicim, arg...)
	}
}

// hata, gorevin hata sonucudur.
type hata struct {
	kod   string
	ileti string
	sonuc any
}

func (h *hata) Error() string { return h.ileti }

func hataYap(kod, bicim string, arg ...any) *hata {
	return &hata{kod: kod, ileti: fmt.Sprintf(bicim, arg...)}
}

// hataCevir, alt katman hatasini koda cevirir.
func hataCevir(err error, yedek string) *hata {
	var h *hata
	switch {
	case err == nil:
		return nil
	case errors.As(err, &h):
		return h
	case errors.Is(err, ErrKilitli):
		return hataYap(protokol.HataOturumKilitli, "%v", err)
	case errors.Is(err, context.DeadlineExceeded), errors.Is(err, context.Canceled):
		return hataYap(protokol.HataIptal, "görev kesildi")
	case errors.Is(err, oge.ErrYok), errors.Is(err, oge.ErrDegisti):
		return hataYap(protokol.HataOgeYok, "%v; ögeleri yeniden okuyun", err)
	case errors.Is(err, oge.ErrKapali), errors.Is(err, oge.ErrIslemYok):
		return hataYap(protokol.HataOgeIslem, "%v", err)
	case errors.Is(err, oge.ErrParola):
		return hataYap(protokol.HataOgeParola, "%v", err)
	case errors.Is(err, oge.ErrYanitsiz):
		return hataYap(protokol.HataUygYanitsz, "%v; yinelemeden önce ögeleri yeniden okuyun", err)
	case errors.Is(err, oge.ErrDesteklenmiyor):
		return hataYap(protokol.HataDesteklenmiyor, "%v", err)
	case errors.Is(err, klavye.ErrYasak):
		return hataYap(protokol.HataYasakKisayol, "%v", err)
	case errors.Is(err, klavye.ErrSinir):
		return hataYap(protokol.HataSinirAsildi, "%v", err)
	case errors.Is(err, fare.ErrDesteklenmiyor), errors.Is(err, klavye.ErrDesteklenmiyor):
		return hataYap(protokol.HataDesteklenmiyor, "%v", err)
	}
	if kod := ekran.HataKodu(err); kod != "" {
		return hataYap(kod, "%v", err)
	}
	return hataYap(yedek, "%v", err)
}

// bitir, yurutucunun donus degerlerini kurar; hatada err akisina Turkce
// aciklama yazar.
func bitir(cikti func(akis, veri string), sonuc any, h *hata) (int, string, any) {
	if h == nil {
		return 0, "", sonuc
	}
	if h.ileti != "" {
		cikti(protokol.AkisErr, h.ileti+"\n")
	}
	if h.sonuc != nil {
		sonuc = h.sonuc
	}
	return -1, h.kod, sonuc
}

func argCoz(arg json.RawMessage, hedef any) *hata {
	if len(bytes.TrimSpace(arg)) == 0 {
		return nil
	}
	if err := json.Unmarshal(arg, hedef); err != nil {
		return hataYap(protokol.HataGecersizArg, "argüman çözülemedi: %v", err)
	}
	return nil
}

// oturumDenetle, oturumun girdiye acik oldugunu denetler.
func (k *Kumanda) oturumDenetle() *hata {
	if err := k.a.Arka.Oturum(); err != nil {
		if errors.Is(err, ErrKilitli) {
			return hataYap(protokol.HataOturumKilitli, "%v (kilit ekranına ve güvenli masaüstüne girdi verilmez; kilidi açmak için sahibi gerekir)", err)
		}
		return hataYap(protokol.HataOturumKilitli, "oturum durumu okunamadı: %v", err)
	}
	return nil
}

// girdiKilidi, oturumun girdi kilidini alir; birak her zaman cagrilmalidir.
func (k *Kumanda) girdiKilidi(ctx context.Context, tur, ozet string) (func(), *hata) {
	t := time.NewTimer(k.a.KilitBekleme)
	defer t.Stop()
	select {
	case k.sem <- struct{}{}:
	case <-t.C:
		return nil, hataYap(protokol.HataGirdiMesgul, "bu oturumda başka bir fare/klavye görevi sürüyor (%s bekledik)", k.a.KilitBekleme)
	case <-ctx.Done():
		return nil, hataYap(protokol.HataIptal, "görev kesildi")
	}
	k.durumDegistir(func(d *Durum) { d.Kullaniyor, d.Tur, d.Ozet = true, tur, ozet })
	return func() {
		k.durumDegistir(func(d *Durum) { d.Kullaniyor, d.Tur, d.Ozet, d.SonGirdi = false, "", "", k.a.Simdi() })
		<-k.sem
	}, nil
}

// izleyici, gorev surerken gercek kullanicinin etkinligini izler.
type izleyici struct {
	et       Etkinlik
	t0       time.Time
	iptal    bool
	k        protokol.KullaniciEtkinligi
	izlenmez string // dinleyici kurulamadiysa neden
}

var errKullanici = errors.New("kullanıcı etkin")

func (k *Kumanda) izle(politika string, varsayilanIptal bool) (*izleyici, *hata) {
	iz := &izleyici{t0: k.a.Simdi(), iptal: varsayilanIptal}
	switch politika {
	case "":
	case protokol.KullaniciIptal:
		iz.iptal = true
	case protokol.KullaniciBildir:
		iz.iptal = false
	default:
		return nil, hataYap(protokol.HataGecersizArg, "kullanici_girdisi iptal ya da bildir olmalı (%q)", politika)
	}
	et, err := k.a.Arka.Etkinlik()
	if err != nil {
		iz.izlenmez = err.Error()
	} else {
		iz.et = et
	}
	return iz, nil
}

func (iz *izleyici) durdur() {
	if iz != nil && iz.et != nil {
		iz.et.Durdur()
	}
}

// denetle, etkinligi isler; iptal kuralinda etkinlik varsa errKullanici.
func (iz *izleyici) denetle() error {
	if iz == nil || iz.et == nil {
		return nil
	}
	for _, s := range []struct {
		z time.Time
		f *bool
	}{{iz.et.Fare(), &iz.k.Fare}, {iz.et.Klavye(), &iz.k.Klavye}} {
		// >= : Windows'ta time.Now'un tekdüze saati kesme saatidir (0,5-15,6 ms
		// adim); gorev basladigi adimdaki etkinlik de sayilir (temkinli yon).
		if !s.z.IsZero() && !s.z.Before(iz.t0) && !*s.f {
			*s.f = true
			if ms := s.z.Sub(iz.t0).Milliseconds(); iz.k.IlkMs == 0 || ms < iz.k.IlkMs {
				iz.k.IlkMs = max(ms, 1)
			}
		}
	}
	if iz.iptal && iz.k.Var() {
		return errKullanici
	}
	return nil
}

func (iz *izleyici) sonuc() *protokol.KullaniciEtkinligi {
	if iz == nil {
		return nil
	}
	_ = iz.denetle()
	if !iz.k.Var() {
		return nil
	}
	k := iz.k
	return &k
}

func kullaniciHatasi(sonuc any) *hata {
	h := hataYap(protokol.HataKullaniciEtkin, "sahibi bu arada fareyi ya da klavyeyi kullandı; iş durduruldu (basılı tuş ve düğmeler bırakıldı)")
	h.sonuc = sonuc
	return h
}

// --- ekran_goruntusu ---

func (k *Kumanda) ekranYurut(ctx context.Context, ham json.RawMessage, cikti func(akis, veri string)) (int, string, any) {
	var a protokol.EkranArg
	if h := argCoz(ham, &a); h != nil {
		return bitir(cikti, nil, h)
	}
	if h := k.oturumDenetle(); h != nil {
		return bitir(cikti, nil, h)
	}
	bas := k.a.Simdi()
	mon, sanal, err := k.a.Arka.Monitorler()
	if err != nil {
		return bitir(cikti, nil, hataCevir(err, protokol.HataIcHata))
	}
	on, _ := k.a.Arka.OnPlan(mon)
	alan, no, bolge, err := ekran.AlanCoz(a, mon, sanal, on)
	if err != nil {
		return bitir(cikti, nil, hataCevir(err, protokol.HataGecersizArg))
	}
	g, y, olcek, err := ekran.CiktiBoyutu(bolge, a.Olcek, a.EnBuyuk)
	if err != nil {
		return bitir(cikti, nil, hataCevir(err, protokol.HataGecersizArg))
	}
	kare, imlec, err := k.a.Arka.Yakala(bolge, a.Imlec)
	if err != nil {
		return bitir(cikti, nil, hataCevir(err, protokol.HataIcHata))
	}
	if !kare.Gecerli() || kare.Genislik != bolge.Genislik || kare.Yukseklik != bolge.Yukseklik {
		return bitir(cikti, nil, hataYap(protokol.HataIcHata, "yakalanan kare beklenen boyutta değil"))
	}
	veri, bicim, err := ekran.Kodla(ekran.Olcekle(kare, g, y), a.Bicim, a.Kalite)
	kare = nil
	if err != nil {
		return bitir(cikti, nil, hataCevir(err, protokol.HataIcHata))
	}
	s := protokol.EkranSonuc{
		Zaman: bas.UTC(), Alan: alan, Monitor: no, Bolge: bolge, Genislik: g, Yukseklik: y, Olcek: olcek, Bicim: bicim,
		Boyut: int64(len(veri)), Sha256: ekran.Ozet(veri), Imlec: imlec, SanalEkran: sanal, Monitorler: mon, OnPlan: on,
	}
	sinir := a.SatirIciSiniri
	if sinir <= 0 {
		sinir = protokol.VarsayilanSatirIciSiniri
	}
	sinir = min(sinir, protokol.EnCokSatirIciSiniri)
	switch {
	case len(veri) <= sinir:
		s.SatirIci, s.Veri = true, base64.StdEncoding.EncodeToString(veri)
	case a.URL != "":
		ozet, err := aktarim.TekYukle(ctx, k.a.HTTP, a.URL, nil, bytes.NewReader(veri), int64(len(veri)), nil)
		if err != nil {
			kod := protokol.HataAktarim
			var hh *aktarim.HTTPHatasi
			if errors.As(err, &hh) && hh.Durum == http.StatusForbidden {
				kod = protokol.HataURLSuresiDoldu
			}
			return bitir(cikti, s, hataYap(kod, "görüntü yüklenemedi: %v", err))
		}
		if ozet != s.Sha256 {
			return bitir(cikti, s, hataYap(protokol.HataAktarim, "yüklenen görüntünün özeti tutmadı"))
		}
		s.Yuklendi = true
	default:
		return bitir(cikti, s, hataYap(protokol.HataGoruntuBuyuk, "görüntü %d bayt; yükleme adresi yok ve satır içi sınır %d bayt (daha küçük ölçek ya da jpeg deneyin)", len(veri), sinir))
	}
	s.SureMs = k.a.Simdi().Sub(bas).Milliseconds()
	ozet, _ := protokol.KullanimOzeti(protokol.TurEkranGoruntusu, ham)
	k.durumDegistir(func(d *Durum) { d.SonEkran, d.EkranAlani = k.a.Simdi(), ozet })
	k.gunluk("ekran görüntüsü: %s → %dx%d %s %d bayt (%d ms)", ozet, g, y, bicim, len(veri), s.SureMs)
	return 0, "", s
}

// --- pencereler ---

func (k *Kumanda) pencerelerYurut(ctx context.Context, ham json.RawMessage, cikti func(akis, veri string)) (int, string, any) {
	var a protokol.PencerelerArg
	if h := argCoz(ham, &a); h != nil {
		return bitir(cikti, nil, h)
	}
	if h := k.oturumDenetle(); h != nil {
		return bitir(cikti, nil, h)
	}
	mon, sanal, err := k.a.Arka.Monitorler()
	if err != nil {
		return bitir(cikti, nil, hataCevir(err, protokol.HataIcHata))
	}
	l, err := k.a.Arka.Pencereler(a.Hepsi, mon)
	if err != nil {
		return bitir(cikti, nil, hataCevir(err, protokol.HataIcHata))
	}
	if l == nil {
		l = []protokol.PencereBilgisi{}
	}
	s := protokol.PencerelerSonuc{Pencereler: l, Monitorler: mon, SanalEkran: sanal}
	for _, p := range l {
		if p.OnPlan {
			s.OnPlan = p.Tutamac
		}
	}
	return 0, "", s
}

// --- pencere ---

func gecerli(islem string, l []string) bool {
	for _, s := range l {
		if s == islem {
			return true
		}
	}
	return false
}

func (k *Kumanda) pencereYurut(ctx context.Context, ham json.RawMessage, cikti func(akis, veri string)) (int, string, any) {
	var a protokol.PencereArg
	if h := argCoz(ham, &a); h != nil {
		return bitir(cikti, nil, h)
	}
	if !gecerli(a.Islem, protokol.PencereIslemleri) {
		return bitir(cikti, nil, hataYap(protokol.HataGecersizArg, "bilinmeyen pencere işlemi: %q (%s)", a.Islem, strings.Join(protokol.PencereIslemleri, ", ")))
	}
	if h := k.oturumDenetle(); h != nil {
		return bitir(cikti, nil, h)
	}
	ozet, _ := protokol.KullanimOzeti(protokol.TurPencere, ham)
	birak, h := k.girdiKilidi(ctx, protokol.TurPencere, ozet)
	if h != nil {
		return bitir(cikti, nil, h)
	}
	defer birak()
	mon, _, err := k.a.Arka.Monitorler()
	if err != nil {
		return bitir(cikti, nil, hataCevir(err, protokol.HataIcHata))
	}
	l, err := k.a.Arka.Pencereler(true, mon)
	if err != nil {
		return bitir(cikti, nil, hataCevir(err, protokol.HataIcHata))
	}
	p, adaylar, err := ekran.PencereSec(l, a.PencereSecici)
	if err != nil {
		hh := hataCevir(err, protokol.HataPencereYok)
		if len(adaylar) > 0 {
			hh.sonuc = protokol.PencereSonuc{Islem: a.Islem, Adaylar: adaylar}
		}
		return bitir(cikti, nil, hh)
	}
	s, hh := k.pencereIslem(p, a, mon)
	k.gunluk("pencere: %s → %s", ozet, hataMetni(hh))
	return bitir(cikti, s, hh)
}

func hataMetni(h *hata) string {
	if h == nil {
		return "tamam"
	}
	return h.kod
}

// pencereIslem, secilmis pencereye islemi uygular (pencere gorevi ve
// pencere_* kisayollari ortak).
func (k *Kumanda) pencereIslem(p protokol.PencereBilgisi, a protokol.PencereArg, mon []protokol.Monitor) (protokol.PencereSonuc, *hata) {
	s := protokol.PencereSonuc{Islem: a.Islem, Yontem: protokol.YontemAPI}
	degistiren := a.Islem != protokol.PencereOdakla
	if degistiren && ekran.KabukPenceresi(p.Sinif) {
		return s, hataYap(protokol.HataKabukPenceresi, "masaüstü ya da görev çubuğu (%s) üzerinde %s yapılmaz", p.Sinif, a.Islem)
	}
	arka := k.a.Arka
	var err error
	switch a.Islem {
	case protokol.PencereOdakla:
		var y string
		y, err = arka.Odakla(p.Tutamac, !k.a.AltYok)
		if err == nil && y != "" {
			s.Not = "odak yolu: " + y
		}
	case protokol.PencereKucult, protokol.PencereBuyut, protokol.PencereGeri:
		err = arka.Goster(p.Tutamac, a.Islem)
	case protokol.PencereKapat:
		err = arka.KapatIste(p.Tutamac)
		if err == nil {
			s.Not = "kapatma iletisi (WM_CLOSE) gönderildi; uygulama kaydetmeyi sorabilir"
		}
	case protokol.PencereTasi:
		if a.X == nil || a.Y == nil {
			return s, hataYap(protokol.HataGecersizArg, "taşıma için x ve y gerekir")
		}
		r := protokol.Dikdortgen{Sol: *a.X, Ust: *a.Y, Genislik: p.Bolge.Genislik, Yukseklik: p.Bolge.Yukseklik}
		if a.Genislik > 0 {
			r.Genislik = a.Genislik
		}
		if a.Yukseklik > 0 {
			r.Yukseklik = a.Yukseklik
		}
		err = arka.Konumla(p.Tutamac, r)
	case protokol.PencereBoyut:
		if a.Genislik <= 0 || a.Yukseklik <= 0 {
			return s, hataYap(protokol.HataGecersizArg, "boyut için genislik ve yukseklik gerekir")
		}
		err = arka.Konumla(p.Tutamac, protokol.Dikdortgen{Sol: p.Bolge.Sol, Ust: p.Bolge.Ust, Genislik: a.Genislik, Yukseklik: a.Yukseklik})
	case protokol.PencereMonitor, protokol.PencereSonrakiMonitor, protokol.PencereOncekiMonitor:
		kaynakNo := p.Monitor
		if kaynakNo == 0 {
			kaynakNo = ekran.MonitorBul(mon, p.Bolge)
		}
		hedefNo := a.Monitor
		switch a.Islem {
		case protokol.PencereSonrakiMonitor:
			hedefNo = ekran.KomsuMonitor(mon, kaynakNo, 1)
		case protokol.PencereOncekiMonitor:
			hedefNo = ekran.KomsuMonitor(mon, kaynakNo, -1)
		}
		km, ok1 := ekran.MonitorAl(mon, kaynakNo)
		hm, ok2 := ekran.MonitorAl(mon, hedefNo)
		if !ok1 || !ok2 {
			return s, hataYap(protokol.HataMonitorYok, "monitör %d yok (bu cihazda %d monitör var)", hedefNo, len(mon))
		}
		if hedefNo == kaynakNo {
			s.Not = "pencere zaten bu monitörde"
			break
		}
		buyuk := p.Buyutulmus
		r := ekran.MonitoreTasi(p.Bolge, km.Calisma, hm.Calisma)
		if err = arka.Konumla(p.Tutamac, r); err == nil && buyuk {
			err = arka.Goster(p.Tutamac, protokol.PencereBuyut)
		}
	case protokol.PencereYaslaSol, protokol.PencereYaslaSag, protokol.PencereYaslaUst, protokol.PencereYaslaAlt:
		no := p.Monitor
		if no == 0 {
			no = ekran.MonitorBul(mon, p.Bolge)
		}
		m, ok := ekran.MonitorAl(mon, no)
		if !ok {
			return s, hataYap(protokol.HataMonitorYok, "pencerenin monitörü bulunamadı")
		}
		r, _ := ekran.Yasla(m.Calisma, a.Islem)
		err = arka.Konumla(p.Tutamac, r)
	}
	if err != nil {
		hh := hataCevir(err, protokol.HataIcHata)
		if p.Yukseltilmis && hh.kod == protokol.HataIcHata {
			hh = hataYap(protokol.HataYukseltilmis, "pencere yükseltilmiş (yönetici) bir sürecin; bu işlem yapılamadı: %v", err)
		}
		return s, hh
	}
	if a.Islem != protokol.PencereKapat {
		if g, err := arka.PencereOku(p.Tutamac, mon); err == nil {
			s.Pencere = &g
		}
	}
	if on, err := arka.OnPlan(mon); err == nil {
		s.OnPlan = on
	}
	return s, nil
}

// --- fare ---

func (k *Kumanda) fareAl() (*fare.Fare, error) {
	k.mu.Lock()
	defer k.mu.Unlock()
	if k.f != nil {
		return k.f, nil
	}
	f, err := fare.Yeni(fare.Ayar{Surucu: k.a.Arka.FareSurucu(), HizSiniri: k.a.FareHizSiniri, Bekci: TutmaSiniri})
	if err != nil {
		return nil, err
	}
	k.f = f
	return f, nil
}

func (k *Kumanda) fareYurut(ctx context.Context, ham json.RawMessage, cikti func(akis, veri string)) (int, string, any) {
	var a protokol.FareArg
	if h := argCoz(ham, &a); h != nil {
		return bitir(cikti, nil, h)
	}
	if !gecerli(a.Islem, protokol.FareIslemleri) {
		return bitir(cikti, nil, hataYap(protokol.HataGecersizArg, "bilinmeyen fare işlemi: %q (%s)", a.Islem, strings.Join(protokol.FareIslemleri, ", ")))
	}
	dugme := fare.Sol
	switch a.Islem {
	case protokol.FareSag:
		dugme = fare.Sag
	case protokol.FareOrta:
		dugme = fare.Orta
	}
	if a.Dugme != "" {
		d, ok := fare.DugmeAdi(a.Dugme)
		if !ok {
			return bitir(cikti, nil, hataYap(protokol.HataGecersizArg, "bilinmeyen düğme: %q (sol, sag, orta)", a.Dugme))
		}
		dugme = d
	}
	sayi := a.Sayi
	if a.Islem == protokol.FareCift {
		sayi = 2
	}
	if sayi <= 0 {
		sayi = 1
	}
	if sayi > EnCokTik {
		return bitir(cikti, nil, hataYap(protokol.HataSinirAsildi, "tık sayısı en çok %d", EnCokTik))
	}
	sinirMs := EnCokTasiMs
	if a.Islem == protokol.FareSurukle {
		sinirMs = EnCokSurukleMs
	}
	if a.SureMs < 0 || a.SureMs > sinirMs {
		return bitir(cikti, nil, hataYap(protokol.HataSinirAsildi, "süre 0-%d ms olmalı", sinirMs))
	}
	if abs(a.Dikey)+abs(a.Yatay) > EnCokTekerlek {
		return bitir(cikti, nil, hataYap(protokol.HataSinirAsildi, "tekerlek en çok %d çentik", EnCokTekerlek))
	}
	if a.Islem == protokol.FareSurukle && (a.HedefX == nil || a.HedefY == nil) {
		return bitir(cikti, nil, hataYap(protokol.HataGecersizArg, "sürükleme için hedef_x ve hedef_y gerekir"))
	}
	if a.Islem == protokol.FareTasi && (a.X == nil || a.Y == nil) {
		return bitir(cikti, nil, hataYap(protokol.HataGecersizArg, "taşıma için x ve y gerekir"))
	}
	if (a.X == nil) != (a.Y == nil) {
		return bitir(cikti, nil, hataYap(protokol.HataGecersizArg, "x ve y birlikte verilmeli"))
	}
	if h := k.oturumDenetle(); h != nil {
		return bitir(cikti, nil, h)
	}
	ozet, _ := protokol.KullanimOzeti(protokol.TurFare, ham)
	birakKilit, h := k.girdiKilidi(ctx, protokol.TurFare, ozet)
	if h != nil {
		return bitir(cikti, nil, h)
	}
	defer birakKilit()
	s, h := k.fareCalistir(ctx, a, dugme, sayi, ozet)
	return bitir(cikti, s, h)
}

// fareCalistir, denetlenmis fare isini girdi kilidi tutulurken yapar (fare
// gorevi ve adimlar dizisi ortak).
func (k *Kumanda) fareCalistir(ctx context.Context, a protokol.FareArg, dugme fare.Dugme, sayi int, ozet string) (protokol.FareSonuc, *hata) {
	s := protokol.FareSonuc{Islem: a.Islem}
	iz, h := k.izle(a.KullaniciGirdisi, a.Islem == protokol.FareSurukle)
	if h != nil {
		return s, h
	}
	defer iz.durdur()
	f, err := k.fareAl()
	if err != nil {
		return s, hataCevir(err, protokol.HataIcHata)
	}
	f.AnaAnahtar(true, "yeni görev") // gercek imlec konumu yeniden okunur
	mon, _, _ := k.a.Arka.Monitorler()
	if _, h := k.onPlanDenetle(mon); h != nil { // 0.7.11: Maestro'nun onay yuzeyi on plandayken fare yok
		k.gunluk("fare: %s → %s", ozet, hataMetni(h))
		return s, h
	}
	once := f.Durum().Sayac.Girdi()
	hh := k.fareIslem(ctx, f, a, dugme, sayi, iz, mon, &s)
	if hh != nil && hh.kod != "" {
		f.HepsiniBirak("hata: " + hh.kod)
	}
	if p, err := f.Konum(); err == nil {
		s.Konum = protokol.Nokta{X: p.X, Y: p.Y}
	}
	s.OlaySayisi = int(f.Durum().Sayac.Girdi() - once)
	s.Kullanici = iz.sonuc()
	if iz.izlenmez != "" {
		s.Not = strings.TrimSpace(s.Not + " kullanıcı etkinliği izlenemedi: " + iz.izlenmez)
	}
	if hh != nil && hh.kod == protokol.HataKullaniciEtkin {
		hh.sonuc = s
	}
	k.gunluk("fare: %s → %s", ozet, hataMetni(hh))
	return s, hh
}

func abs(x int) int {
	if x < 0 {
		return -x
	}
	return x
}

// hedefNokta, X/Y'den (goreli ya da mutlak) hedefi hesaplar; X/Y yoksa
// imlecin yeri.
func hedefNokta(simdi fare.Nokta, x, y *int, goreli bool) fare.Nokta {
	if x == nil || y == nil {
		return simdi
	}
	if goreli {
		return fare.Nokta{X: simdi.X + *x, Y: simdi.Y + *y}
	}
	return fare.Nokta{X: *x, Y: *y}
}

func (k *Kumanda) fareIslem(ctx context.Context, f *fare.Fare, a protokol.FareArg, dugme fare.Dugme, sayi int, iz *izleyici, mon []protokol.Monitor, s *protokol.FareSonuc) *hata {
	simdi, err := f.Konum()
	if err != nil {
		return hataCevir(err, protokol.HataIcHata)
	}
	hedef := hedefNokta(simdi, a.X, a.Y, a.Goreli)
	denetle := func() error { return iz.denetle() }
	// Tiklama, basma ve tekerlek oncesinde hedefteki pencere denetlenir.
	pencereDenetle := func(n fare.Nokta) *hata {
		ne := fmt.Sprintf("(%d,%d) noktasındaki pencere", n.X, n.Y)
		p, err := pencereBilgisi(func() (*protokol.PencereBilgisi, error) { return k.a.Arka.NoktadakiPencere(n.X, n.Y, mon) })
		if err != nil {
			return okunamadiHatasi(ne, err)
		}
		if p == nil {
			return nil
		}
		s.Pencere = p
		if h := k.korunanDenetle(p, ne); h != nil { // 0.7.11: masa penceresinin onay kartina (ya da konsola) tiklanmaz
			return h
		}
		if p.Yukseltilmis {
			return hataYap(protokol.HataYukseltilmis, "(%d,%d) noktasındaki pencere yükseltilmiş (yönetici) bir sürecin (%s); Windows bu girdiyi engeller", n.X, n.Y, p.Surec)
		}
		return nil
	}
	if a.Islem != protokol.FareSurukle && (a.X != nil || a.Islem == protokol.FareTasi) {
		if err := k.tasi(ctx, f, hedef, a.SureMs, denetle); err != nil {
			return k.fareHatasi(err)
		}
		if h := k.imlecVardi(ctx, f, hedef, mon, denetle); h != nil {
			return h
		}
	}
	switch a.Islem {
	case protokol.FareTasi:
		return nil
	case protokol.FareTikla, protokol.FareCift, protokol.FareSag, protokol.FareOrta:
		if h := pencereDenetle(hedef); h != nil {
			return h
		}
		for i := 0; i < sayi; i++ {
			if err := denetle(); err != nil {
				return k.fareHatasi(err)
			}
			if err := f.Bas(dugme); err != nil {
				return k.fareHatasi(err)
			}
			if err := f.Birak(dugme); err != nil {
				return k.fareHatasi(err)
			}
			if i < sayi-1 {
				if err := k.a.Uyu(ctx, tikAraligi); err != nil {
					return k.fareHatasi(err)
				}
			}
		}
	case protokol.FareBas:
		if h := pencereDenetle(hedef); h != nil {
			return h
		}
		if err := f.Bas(dugme); err != nil {
			return k.fareHatasi(err)
		}
		s.Not = fmt.Sprintf("%s düğme basılı; birak ile bırakın (en geç %s sonra bekçi bırakır)", dugme, TutmaSiniri)
	case protokol.FareBirak:
		if err := f.Birak(dugme); err != nil {
			return k.fareHatasi(err)
		}
	case protokol.FareSurukle:
		bas := hedefNokta(simdi, a.X, a.Y, a.Goreli)
		bitis := hedefNokta(bas, a.HedefX, a.HedefY, a.Goreli)
		if !a.Goreli {
			bitis = fare.Nokta{X: *a.HedefX, Y: *a.HedefY}
		}
		if err := k.tasi(ctx, f, bas, 0, denetle); err != nil {
			return k.fareHatasi(err)
		}
		if h := k.imlecVardi(ctx, f, bas, mon, denetle); h != nil {
			return h
		}
		if h := pencereDenetle(bas); h != nil {
			return h
		}
		if err := f.Bas(dugme); err != nil {
			return k.fareHatasi(err)
		}
		sure := a.SureMs
		if sure == 0 {
			sure = VarsayilanSurukleMs
		}
		if err := k.tasi(ctx, f, bitis, sure, denetle); err != nil {
			return k.fareHatasi(err)
		}
		if err := f.Birak(dugme); err != nil {
			return k.fareHatasi(err)
		}
	case protokol.FareTekerlek:
		if a.Dikey == 0 && a.Yatay == 0 {
			return hataYap(protokol.HataGecersizArg, "tekerlek için dikey ya da yatay gerekir")
		}
		if h := pencereDenetle(hedef); h != nil {
			return h
		}
		kalanD, kalanY := a.Dikey, a.Yatay
		for kalanD != 0 || kalanY != 0 {
			if err := denetle(); err != nil {
				return k.fareHatasi(err)
			}
			d := sinirla(kalanD, 10)
			y := sinirla(kalanY, 10)
			if err := f.Tekerlek(d*120, y*120); err != nil {
				return k.fareHatasi(err)
			}
			kalanD, kalanY = kalanD-d, kalanY-y
		}
	}
	return nil
}

// imlecPayi, imlecin hedefte sayildigi uzakliktir (piksel).
const imlecPayi = 2

func sinirla(v, s int) int { return min(max(v, -s), s) }

func (k *Kumanda) fareHatasi(err error) *hata {
	if errors.Is(err, errKullanici) {
		return kullaniciHatasi(nil)
	}
	return hataCevir(err, protokol.HataIcHata)
}

// imlecVardi, imlecin gercekten hedefte oldugunu dogrular; degilse dugme
// basilmaz. Ondeki pencere yukseltilmisse SendInput "verildi" der ama imlec
// yerinde kalir (UIPI hata bildirmez): tiklama baska yere giderdi.
func (k *Kumanda) imlecVardi(ctx context.Context, f *fare.Fare, hedef fare.Nokta, mon []protokol.Monitor, denetle func() error) *hata {
	hedef = f.Durum().Ekran.Kirp(hedef)
	for i := 0; ; i++ {
		p, err := f.Konum()
		if err != nil {
			return hataCevir(err, protokol.HataIcHata)
		}
		if abs(p.X-hedef.X) <= imlecPayi && abs(p.Y-hedef.Y) <= imlecPayi {
			return nil
		}
		if on, err := k.a.Arka.OnPlan(mon); err == nil && on != nil && on.Yukseltilmis {
			return hataYap(protokol.HataYukseltilmis, "öndeki pencere yükseltilmiş (yönetici) bir sürecin (%s); Windows fareyi engelledi, hiçbir yere tıklanmadı", on.Surec)
		}
		if i == 4 {
			return hataYap(protokol.HataIcHata, "imleç hedefe gitmedi: (%d,%d) yerine (%d,%d); hiçbir yere tıklanmadı", hedef.X, hedef.Y, p.X, p.Y)
		}
		if err := k.a.Uyu(ctx, 10*time.Millisecond); err != nil {
			return k.fareHatasi(err)
		}
		f.AnaAnahtar(true, "imleç hedefte değil") // gercek konum yeniden okunsun
		// tasi: hiz siniri uzak hedefte de asilir; sahibi araya girerse durur.
		if err := k.tasi(ctx, f, hedef, 0, denetle); err != nil {
			return k.fareHatasi(err)
		}
	}
}

// tasi, imleci hedefe ara noktalarla goturur: sure verilirse o surede
// (adimAraligi'nda bir), verilmezse hiz siniriyla en kisa yoldan.
func (k *Kumanda) tasi(ctx context.Context, f *fare.Fare, hedef fare.Nokta, sureMs int, denetle func() error) error {
	bas, err := f.Konum()
	if err != nil {
		return err
	}
	uzak := math.Hypot(float64(hedef.X-bas.X), float64(hedef.Y-bas.Y))
	adim := int(math.Ceil(uzak / float64(max(k.a.FareHizSiniri, fare.VarsayilanHizSiniri))))
	aralik := 4 * time.Millisecond
	if sureMs > 0 {
		adim = max(adim, sureMs/int(adimAraligi.Milliseconds()))
		aralik = time.Duration(sureMs) * time.Millisecond / time.Duration(max(adim, 1))
	}
	adim = max(adim, 1)
	for i := 1; i <= adim; i++ {
		if err := denetle(); err != nil {
			return err
		}
		n := fare.Nokta{X: bas.X + int(math.Round(float64(hedef.X-bas.X)*float64(i)/float64(adim))), Y: bas.Y + int(math.Round(float64(hedef.Y-bas.Y)*float64(i)/float64(adim)))}
		if err := f.Tasi(n.X, n.Y); err != nil {
			return err
		}
		if i < adim {
			if err := k.a.Uyu(ctx, aralik); err != nil {
				return err
			}
		}
	}
	// Hiz siniri son adimi kisaltmis olabilir: hedefe varana dek suren.
	for i := 0; i < 64; i++ {
		p, err := f.Konum()
		if err != nil || p == hedef {
			break
		}
		if err := f.Tasi(hedef.X, hedef.Y); err != nil {
			return err
		}
		if d := f.Durum(); d.Son == hedef || d.Sayac.Kirpilan > 0 && d.Son == d.Ekran.Kirp(hedef) {
			break
		}
	}
	return nil
}

// --- klavye ---

func (k *Kumanda) klavyeYurut(ctx context.Context, ham json.RawMessage, cikti func(akis, veri string)) (int, string, any) {
	var a protokol.KlavyeArg
	if h := argCoz(ham, &a); h != nil {
		return bitir(cikti, nil, h)
	}
	akor, h := klavyeDenetle(a)
	if h != nil {
		return bitir(cikti, nil, h)
	}
	if h := k.oturumDenetle(); h != nil {
		return bitir(cikti, nil, h)
	}
	ozet, _ := protokol.KullanimOzeti(protokol.TurKlavye, ham)
	birakKilit, h := k.girdiKilidi(ctx, protokol.TurKlavye, ozet)
	if h != nil {
		return bitir(cikti, nil, h)
	}
	defer birakKilit()
	s, h := k.klavyeCalistir(ctx, a, akor, ozet)
	return bitir(cikti, s, h)
}

// klavyeDenetle, klavye argumanini denetler; tus isinde akoru cozer.
func klavyeDenetle(a protokol.KlavyeArg) (klavye.Akor, *hata) {
	var akor klavye.Akor
	switch a.Islem {
	case protokol.KlavyeYaz:
		if a.Metin == "" {
			return nil, hataYap(protokol.HataGecersizArg, "yazılacak metin boş")
		}
		if _, err := klavye.MetinOlaylari(a.Metin); err != nil {
			return nil, hataCevir(err, protokol.HataGecersizArg)
		}
		if a.GecikmeMs < 0 || time.Duration(a.GecikmeMs)*time.Millisecond > klavye.EnCokGecikme {
			return nil, hataYap(protokol.HataSinirAsildi, "gecikme 0-%d ms olmalı", klavye.EnCokGecikme.Milliseconds())
		}
	case protokol.KlavyeTus:
		var err error
		if akor, err = klavye.AkorCoz(a.Tuslar); err != nil {
			return nil, hataCevir(err, protokol.HataGecersizArg)
		}
		if y, neden := klavye.YasakMi(akor); y {
			return nil, hataYap(protokol.HataYasakKisayol, "%s", neden)
		}
		if a.Tekrar < 0 || a.Tekrar > klavye.EnCokTekrar {
			return nil, hataYap(protokol.HataSinirAsildi, "tekrar 1-%d olmalı", klavye.EnCokTekrar)
		}
	default:
		return nil, hataYap(protokol.HataGecersizArg, "bilinmeyen klavye işlemi: %q (yaz, tus)", a.Islem)
	}
	return akor, nil
}

// klavyeCalistir, denetlenmis klavye isini girdi kilidi tutulurken yapar
// (klavye gorevi ve adimlar dizisi ortak).
func (k *Kumanda) klavyeCalistir(ctx context.Context, a protokol.KlavyeArg, akor klavye.Akor, ozet string) (protokol.KlavyeSonuc, *hata) {
	s := protokol.KlavyeSonuc{Islem: a.Islem}
	if a.Islem == protokol.KlavyeTus {
		s.Tuslar = akor.Adlar()
	}
	bas := k.a.Simdi()
	mon, _, _ := k.a.Arka.Monitorler()
	on, hk := k.onPlanDenetle(mon)
	s.Pencere = on
	if hk != nil { // 0.7.11: Maestro'nun onay yuzeyine tus gitmez (Enter ile onay olmasin)
		k.gunluk("klavye: %s → %s", ozet, hataMetni(hk))
		return s, hk
	}
	if on != nil && on.Yukseltilmis {
		return s, hataYap(protokol.HataYukseltilmis, "ön plandaki pencere yükseltilmiş (yönetici) bir sürecin (%s); Windows klavye girdisini engeller", on.Surec)
	}
	surucu := k.a.Arka.KlavyeSurucu()
	birakilan, hh := k.degistiricileriDenetle(ctx, surucu, a.TakilanlariBirak)
	s.Birakilan = birakilan
	if hh != nil {
		return s, hh
	}
	iz, hh := k.izle(a.KullaniciGirdisi, a.Islem == protokol.KlavyeYaz)
	if hh != nil {
		return s, hh
	}
	defer iz.durdur()
	kl, err := klavye.Yeni(klavye.Ayar{Surucu: surucu, Bekle: k.a.Uyu})
	if err != nil {
		return s, hataCevir(err, protokol.HataIcHata)
	}
	defer kl.Kapat()
	odak := ""
	if on != nil {
		odak = on.Tutamac
	}
	var korunan *hata
	denetle := func() error {
		if err := iz.denetle(); err != nil {
			return err
		}
		g, h := k.onPlanDenetle(mon)
		if h != nil { // gorev surerken one gelen onay yuzeyine de tus gitmez
			korunan = h
			return errKorunan
		}
		if g != nil && a.Islem == protokol.KlavyeYaz && odak != "" && g.Tutamac != odak {
			return errOdak
		}
		return nil
	}
	switch a.Islem {
	case protokol.KlavyeYaz:
		s.Karakter, err = kl.Yaz(ctx, a.Metin, time.Duration(a.GecikmeMs)*time.Millisecond, denetle)
	case protokol.KlavyeTus:
		err = kl.Akor(ctx, akor, a.Tekrar, denetle)
	}
	kl.Kapat()
	s.OlaySayisi, _ = kl.Sayac()
	s.Kullanici = iz.sonuc()
	s.SureMs = k.a.Simdi().Sub(bas).Milliseconds()
	// Bizim bastigimiz degistirici hala basili gorunuyorsa (surucu birakmayi
	// yutmus olabilir) bir kez daha birakilir.
	if a.Islem == protokol.KlavyeTus {
		var takili []string
		for _, t := range akor {
			if t.Degistirici() {
				if b, e := surucu.Basili(t.VK); e == nil && b {
					takili = append(takili, t.Ad)
				}
			}
		}
		if len(takili) > 0 {
			_ = klavye.DegistiricileriBirak(surucu, takili)
		}
	}
	var hh2 *hata
	switch {
	case err == nil:
	case errors.Is(err, errKullanici):
		hh2 = kullaniciHatasi(s)
	case errors.Is(err, errOdak):
		hh2 = hataYap(protokol.HataOdakDegisti, "yazarken ön plandaki pencere değişti; yazma durduruldu (%d karakter yazıldı)", s.Karakter)
		hh2.sonuc = s
	case errors.Is(err, errKorunan):
		hh2 = korunan
		hh2.sonuc = s
	default:
		hh2 = hataCevir(err, protokol.HataIcHata)
	}
	k.gunluk("klavye: %s → %s", ozet, hataMetni(hh2))
	return s, hh2
}

var (
	errOdak    = errors.New("odak değişti")
	errKorunan = errors.New("korunan pencere öne geldi")
)

// degistiricileriDenetle: gorev baslarken Ctrl/Alt/Shift/Win basili
// gorunuyorsa (sahibi bir kisayola basiyor olabilir) kisa sure birakilmasi
// beklenir; birakilmazsa takilanlariBirak ise birakilir, degilse hata.
func (k *Kumanda) degistiricileriDenetle(ctx context.Context, s klavye.Surucu, takilanlariBirak bool) ([]string, *hata) {
	son := k.a.Simdi().Add(degistiriciBekleme)
	for {
		l, err := klavye.BasiliDegistiriciler(s)
		if err != nil {
			return nil, hataCevir(err, protokol.HataIcHata)
		}
		if len(l) == 0 {
			return nil, nil
		}
		if !k.a.Simdi().Before(son) {
			if takilanlariBirak {
				if err := klavye.DegistiricileriBirak(s, l); err != nil {
					return nil, hataCevir(err, protokol.HataIcHata)
				}
				return l, nil
			}
			return nil, hataYap(protokol.HataDegisticiBasili, "%s basılı görünüyor (sahibi basıyor olabilir ya da takılı kalmış olabilir); takılı kaldıysa takilanlari_birak ile yeniden deneyin", strings.Join(l, ", "))
		}
		if err := k.a.Uyu(ctx, 50*time.Millisecond); err != nil {
			return nil, hataCevir(err, protokol.HataIptal)
		}
	}
}
