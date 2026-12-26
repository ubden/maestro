// Paket fare, imlec komutlarini (el hareketi denemesi, ileride masa
// penceresi) isletim sistemine FARE girdisi olarak verir. Windows'ta
// SendInput kullanir (CGO'suz, golang.org/x/sys/windows + tembel user32).
// Klavye girdisi hicbir yoldan gondermez: girdi yapilarinin turu her zaman
// INPUT_MOUSE'tur (girdi.go, sinamasi var).
//
// # Katmanlar
//
//   - Surucu: girdiyi veren alt katman. Gercek (Windows) SendInput ile
//     verir; Alistirma hicbir sey gondermez, sanal bir imlec tutar.
//   - Fare: emniyet katmani. Hedefi sanal ekrana kirpar, guncelleme basina
//     imlec adimini sinirlar (izleme hatasinda sicrama olmasin), duraklatma
//     ve ana anahtari uygular, yalniz KENDI bastigi dugmeleri birakir,
//     bekci belirli sure guncelleme gelmezse basili dugmeleri birakir,
//     Kapat her zaman hepsini birakir. Birakmak hicbir durumda engellenmez.
//   - Dinleyici (Windows): dusuk duzey fare kancasi (WH_MOUSE_LL) ve genel
//     kisayollar (RegisterHotKey) icin kilitli bir is parcacigi ve ileti
//     dongusu. Bizim imzamizi (EkBilgi) tasimayan her fare olayi "kullanici
//     faresi" sayilir; gercek fare ya da dokunmatik yuzey, el denetimini
//     duraklatmak icin kullanilir.
//
// Koordinatlar sanal ekran pikselidir (fiziksel piksel; surec ya da is
// parcacigi monitor basina DPI farkinda v2 calisir, Gercek surucu her
// cagrida is parcacigini buna ayarlar).
package fare

import (
	"errors"
	"fmt"
	"math"
	"strings"
	"sync"
	"time"
)

// Hatalar.
var (
	// ErrDesteklenmiyor, bu isletim sisteminde gercek fare girdisi olmadigini soyler.
	ErrDesteklenmiyor = errors.New("fare girdisi bu sistemde desteklenmiyor (yalnız Windows)")
	// ErrDuraklatildi, kullanici faresi ya da baska neden yuzunden girdinin
	// gecici olarak engellendigini soyler (hata degil, bilgi).
	ErrDuraklatildi = errors.New("fare denetimi duraklatıldı")
	// ErrAnahtarKapali, ana anahtarin kapali oldugunu soyler.
	ErrAnahtarKapali = errors.New("el kontrolü kapalı")
	// ErrTiklamaYok, dugme ve tekerlek girdisinin bu calismada yasak oldugunu soyler.
	ErrTiklamaYok = errors.New("düğme ve tekerlek girdisi bu çalışmada kapalı")
	// ErrBitti, kapatilmis Fare'ye yapilan cagrinin hatasidir.
	ErrBitti = errors.New("fare köprüsü kapatıldı")
)

// Dugme, fare dugmesidir.
type Dugme uint8

// Dugmeler.
const (
	Sol Dugme = 1 << iota
	Sag
	Orta
)

var dugmeler = []Dugme{Sol, Sag, Orta}

func (d Dugme) String() string {
	var s []string
	for _, b := range dugmeler {
		if d&b != 0 {
			s = append(s, map[Dugme]string{Sol: "sol", Sag: "sag", Orta: "orta"}[b])
		}
	}
	if len(s) == 0 {
		return "yok"
	}
	return strings.Join(s, "+")
}

// DugmeAdi, "sol", "sag", "orta" adini dugmeye cevirir.
func DugmeAdi(ad string) (Dugme, bool) {
	switch strings.ToLower(strings.TrimSpace(ad)) {
	case "sol":
		return Sol, true
	case "sag", "sağ":
		return Sag, true
	case "orta":
		return Orta, true
	}
	return 0, false
}

// Nokta, sanal ekran pikselidir.
type Nokta struct{ X, Y int }

func (n Nokta) String() string { return fmt.Sprintf("(%d,%d)", n.X, n.Y) }

// Dikdortgen, sanal ekran dikdortgenidir; Sol+Genislik ve Ust+Yukseklik dahil degil.
type Dikdortgen struct{ Sol, Ust, Genislik, Yukseklik int }

func (d Dikdortgen) String() string {
	return fmt.Sprintf("(%d,%d %dx%d)", d.Sol, d.Ust, d.Genislik, d.Yukseklik)
}

// Bos, alani olmayan dikdortgendir.
func (d Dikdortgen) Bos() bool { return d.Genislik <= 0 || d.Yukseklik <= 0 }

// Icinde, noktanin dikdortgenin icinde oldugunu soyler.
func (d Dikdortgen) Icinde(n Nokta) bool {
	return !d.Bos() && n.X >= d.Sol && n.X < d.Sol+d.Genislik && n.Y >= d.Ust && n.Y < d.Ust+d.Yukseklik
}

// Kirp, noktayi dikdortgenin icine (son piksel dahil) ceker.
func (d Dikdortgen) Kirp(n Nokta) Nokta {
	if d.Bos() {
		return n
	}
	n.X = min(max(n.X, d.Sol), d.Sol+d.Genislik-1)
	n.Y = min(max(n.Y, d.Ust), d.Ust+d.Yukseklik-1)
	return n
}

// normalEksen, sanal ekran pikselini SendInput'un mutlak koordinatina
// (0..65535, MOUSEEVENTF_ABSOLUTE|MOUSEEVENTF_VIRTUALDESK) cevirir.
//
// Windows normal koordinati n'yi sanal ekranda floor(n*G/65536) pikseline
// esler (yuvarlayan surumleri de vardir). ceil(p*65536/G) her iki kurala
// gore de tam p'ye duser: n*G/65536, [p, p+G/65536) araligindadir ve
// G < 32768 icin G/65536 < 0.5'tir. Sinama her p icin iki kurali da dener.
func normalEksen(p, sol, genislik int) int32 {
	if genislik <= 1 {
		return 0
	}
	k := p - sol
	if k <= 0 {
		return 0
	}
	if k > genislik-1 {
		k = genislik - 1
	}
	n := (int64(k)*65536 + int64(genislik) - 1) / int64(genislik)
	if n > 65535 {
		n = 65535
	}
	return int32(n)
}

// normalKoordinat, noktanin sanal ekrana gore normal koordinatlaridir.
func normalKoordinat(n Nokta, e Dikdortgen) (int32, int32) {
	return normalEksen(n.X, e.Sol, e.Genislik), normalEksen(n.Y, e.Ust, e.Yukseklik)
}

// hizSinirla, oncekiden hedefe olan adimi en cok piksel uzunlugunda tutar
// (yon korunur, uzunluk asla siniri gecmez). enCok <= 0 sinirsizdir.
func hizSinirla(onceki, hedef Nokta, enCok int) (Nokta, bool) {
	if enCok <= 0 {
		return hedef, false
	}
	dx, dy := float64(hedef.X-onceki.X), float64(hedef.Y-onceki.Y)
	d := math.Hypot(dx, dy)
	if d <= float64(enCok) {
		return hedef, false
	}
	o := float64(enCok) / d
	return Nokta{onceki.X + int(math.Trunc(dx*o)), onceki.Y + int(math.Trunc(dy*o))}, true
}

// SinirliAdim, oncekiden hedefe en cok enCok piksellik adimdir (Fare'nin
// guncelleme basina hiz siniriyla ayni kural; ara deger ureten katmanlar
// kare hedefini buna gore kisaltir).
func SinirliAdim(onceki, hedef Nokta, enCok int) Nokta {
	n, _ := hizSinirla(onceki, hedef, enCok)
	return n
}

// Okuyucu, imlec konumunu ve sanal ekrani okuyan (girdi vermeyen) arayuzdur.
type Okuyucu interface {
	// Konum, imlecin su anki yeridir (sanal ekran pikseli).
	Konum() (Nokta, error)
	// SanalEkran, butun ekranlari kapsayan dikdortgendir.
	SanalEkran() (Dikdortgen, error)
}

// Surucu, fare girdisini veren alt katmandir. Fare yontemleri onu tek bir
// kilit altinda, sirayla cagirir.
type Surucu interface {
	Okuyucu
	// Tasi, imleci mutlak olarak noktaya goturur; e, noktanin kirpildigi
	// sanal ekrandir (normal koordinat ona gore hesaplanir).
	Tasi(n Nokta, e Dikdortgen) error
	// Dugme, dugmeye basar (bas=true) ya da birakir.
	Dugme(d Dugme, bas bool) error
	// Tekerlek, dikey (dy; arti: ileri/yukari kaydirma) ve yatay (dx; arti:
	// saga) tekerlek girdisidir; birim WHEEL_DELTA'nin 1/120'sidir.
	Tekerlek(dy, dx int) error
}

// OlayTuru, Fare'nin bildirdigi olayin turudur.
type OlayTuru string

// Olay turleri.
const (
	OlayHareket    OlayTuru = "hareket"
	OlayBas        OlayTuru = "bas"
	OlayBirak      OlayTuru = "birak"
	OlayTekerlek   OlayTuru = "tekerlek"
	OlayEngellendi OlayTuru = "engellendi" // duraklatma, ana anahtar ya da tiklama yasagi
	OlayHata       OlayTuru = "hata"       // surucu hatasi
)

// Olay, Fare'nin surucuye verdigi (ya da engelledigi) bir girdidir.
type Olay struct {
	Tur   OlayTuru
	Zaman time.Time
	// Nokta, harekette verilen hedef (kirpma ve sinirdan sonra), dugmede o
	// anki konum.
	Nokta Nokta
	// Istenen, harekette istenen hedef (kirpma ve sinirdan once).
	Istenen    Nokta
	Dugme      Dugme
	DY, DX     int
	Kirpildi   bool // hedef sanal ekran disindaydi
	Sinirlandi bool // adim hiz sinirina takildi
	// Neden, birakma (bekci, kapanis, duraklatma...) ya da engelleme nedeni.
	Neden string
	Hata  error
}

// Sayac, Fare'nin calisma boyunca saydiklaridir.
type Sayac struct {
	Hareket, Bas, Birak, Tekerlek uint64
	Engellenen                    uint64
	Kirpilan, Sinirlanan          uint64
	Bekci                         uint64 // bekcinin biraktigi dugme sayisi
	Hata                          uint64
}

// Girdi, surucuye verilen toplam girdi sayisidir.
func (s Sayac) Girdi() uint64 { return s.Hareket + s.Bas + s.Birak + s.Tekerlek }

// Varsayilanlar.
const (
	VarsayilanHizSiniri      = 300                    // piksel / guncelleme
	VarsayilanBekci          = 500 * time.Millisecond // basili dugme varken guncellemesiz en cok sure
	VarsayilanTekerlekSiniri = 1200                   // tek cagrida en cok tekerlek birimi (10 centik)
)

// Ayar, Fare'nin ayarlaridir.
type Ayar struct {
	// Surucu zorunlu (Gercek ya da Alistirma).
	Surucu Surucu
	// HizSiniri, bir Tasi'da imlecin en cok kac piksel ilerleyecegidir
	// (0: VarsayilanHizSiniri). Asan hedefe birkac guncellemede varilir.
	HizSiniri int
	// Bekci, basili dugme varken bu sure guncelleme (Tasi, Nabiz...)
	// gelmezse dugmeler birakilir (0: VarsayilanBekci).
	Bekci time.Duration
	// TekerlekSiniri, tek cagrida en cok tekerlek birimi (0: varsayilan).
	TekerlekSiniri int
	// TiklamaYok, dugmeye basmayi ve tekerlegi engeller (yalniz imlec).
	TiklamaYok bool
	// Olay (bos olabilir), her verilen ya da engellenen girdide, kilit
	// disinda ve sirayla cagrilir.
	Olay func(Olay)

	saat func() time.Time // sinama
}

// Durum, Fare'nin anlik durumudur.
type Durum struct {
	Basili          Dugme
	AnahtarAcik     bool
	Duraklatildi    bool
	DuraklatmaKalan time.Duration
	DuraklatmaNeden string
	Son             Nokta // son verilen hedef
	Ekran           Dikdortgen
	Sayac           Sayac
	Bitti           bool
}

// Fare, emniyet katmanidir. Yontemleri her goroutine'den cagrilabilir.
type Fare struct {
	a     Ayar
	saat  func() time.Time
	olayC chan []Olay

	mu            sync.Mutex
	ekran         Dikdortgen
	son           Nokta
	sonGecerli    bool
	basili        Dugme
	sonGuncelleme time.Time
	duraklatBitis time.Time
	duraklatNeden string
	anahtar       bool
	bitti         bool
	sayac         Sayac

	dur      chan struct{}
	bekciBit chan struct{}
	olayBit  chan struct{}
}

// Yeni, Fare'yi kurar ve bekciyi baslatir. Ana anahtar acik baslar.
func Yeni(a Ayar) (*Fare, error) {
	if a.Surucu == nil {
		return nil, errors.New("fare: Surucu zorunlu")
	}
	if a.HizSiniri <= 0 {
		a.HizSiniri = VarsayilanHizSiniri
	}
	if a.Bekci <= 0 {
		a.Bekci = VarsayilanBekci
	}
	if a.TekerlekSiniri <= 0 {
		a.TekerlekSiniri = VarsayilanTekerlekSiniri
	}
	saat := a.saat
	if saat == nil {
		saat = time.Now
	}
	e, err := a.Surucu.SanalEkran()
	if err != nil {
		return nil, fmt.Errorf("sanal ekran okunamadı: %w", err)
	}
	if e.Bos() {
		return nil, fmt.Errorf("sanal ekran boş: %v", e)
	}
	f := &Fare{a: a, saat: saat, ekran: e, anahtar: true, sonGuncelleme: saat(),
		dur: make(chan struct{}), bekciBit: make(chan struct{}), olayBit: make(chan struct{}), olayC: make(chan []Olay, 256)}
	go f.olayDongusu()
	go f.bekciDongusu()
	return f, nil
}

func (f *Fare) olayDongusu() {
	defer close(f.olayBit)
	for l := range f.olayC {
		if f.a.Olay != nil {
			for _, o := range l {
				f.a.Olay(o)
			}
		}
	}
}

// bildir, olaylari kilit disinda calisan olay goroutine'ine iletir. Kuyruk
// doluysa (cagiran yavas) bekler: olay atilmaz.
func (f *Fare) bildir(l []Olay) {
	if len(l) == 0 || f.a.Olay == nil {
		return
	}
	defer func() { _ = recover() }() // Kapat'tan sonra kapali kanal
	f.olayC <- l
}

func (f *Fare) bekciDongusu() {
	defer close(f.bekciBit)
	aralik := f.a.Bekci / 10
	if aralik < 5*time.Millisecond {
		aralik = 5 * time.Millisecond
	}
	t := time.NewTicker(aralik)
	defer t.Stop()
	for {
		select {
		case <-f.dur:
			return
		case <-t.C:
			f.bekciDenetle()
		}
	}
}

// bekciDenetle, basili dugme varken guncelleme gecikmisse hepsini birakir.
func (f *Fare) bekciDenetle() {
	f.mu.Lock()
	var l []Olay
	if f.basili != 0 && !f.bitti {
		if g := f.saat().Sub(f.sonGuncelleme); g > f.a.Bekci {
			n := uint64(0)
			for _, d := range dugmeler {
				if f.basili&d != 0 {
					n++
				}
			}
			l = f.hepsiniBirakKilitli(fmt.Sprintf("bekçi: %d ms güncelleme yok", g.Milliseconds()))
			f.sayac.Bekci += n
		}
	}
	f.mu.Unlock()
	f.bildir(l)
}

// guncellendi, bekci icin guncelleme zamanini isaretler (kilit altinda).
func (f *Fare) guncellendi() { f.sonGuncelleme = f.saat() }

// engelNedeni, girdinin neden verilemeyecegidir (nil: verilebilir).
func (f *Fare) engelNedeni() error {
	switch {
	case f.bitti:
		return ErrBitti
	case !f.anahtar:
		return ErrAnahtarKapali
	case f.saat().Before(f.duraklatBitis):
		return ErrDuraklatildi
	}
	return nil
}

func (f *Fare) engellendi(tur OlayTuru, err error, ek func(*Olay)) []Olay {
	f.sayac.Engellenen++
	o := Olay{Tur: OlayEngellendi, Zaman: f.saat(), Neden: string(tur) + ": " + err.Error(), Hata: err, Nokta: f.son}
	if ek != nil {
		ek(&o)
	}
	return []Olay{o}
}

// Nabiz, girdi vermeden "guncelleme geldi" der (bekci icin; sayfa her
// karede yollar).
func (f *Fare) Nabiz() {
	f.mu.Lock()
	f.guncellendi()
	f.mu.Unlock()
}

// Tasi, imleci (x, y) sanal ekran pikseline goturur: hedef sanal ekrana
// kirpilir, adim hiz siniriyla kisalir. Hedef son verilen noktayla ayniysa
// hicbir sey verilmez. Duraklatma ya da ana anahtar kapaliyken
// ErrDuraklatildi / ErrAnahtarKapali doner (girdi verilmez).
func (f *Fare) Tasi(x, y int) error {
	f.mu.Lock()
	l, err := f.tasiKilitli(Nokta{x, y})
	f.mu.Unlock()
	f.bildir(l)
	return err
}

// AraTasi, Tasi gibidir ama bekci icin "guncelleme geldi" SAYILMAZ: kare
// hedefleri arasinda ara deger ureten katman bunu kullanir; sayfa susarsa
// bekci yine yalniz sayfanin karelerine bakar.
func (f *Fare) AraTasi(x, y int) error {
	f.mu.Lock()
	l, err := f.tasiKilitliNabizli(Nokta{x, y}, false)
	f.mu.Unlock()
	f.bildir(l)
	return err
}

func (f *Fare) tasiKilitli(istenen Nokta) ([]Olay, error) {
	return f.tasiKilitliNabizli(istenen, true)
}

func (f *Fare) tasiKilitliNabizli(istenen Nokta, nabiz bool) ([]Olay, error) {
	if nabiz {
		f.guncellendi()
	}
	if err := f.engelNedeni(); err != nil {
		f.sonGecerli = false // duraklamadan sonra gercek konum yeniden okunur
		return f.engellendi(OlayHareket, err, func(o *Olay) { o.Istenen = istenen }), err
	}
	if e, err := f.a.Surucu.SanalEkran(); err == nil && !e.Bos() {
		f.ekran = e
	}
	if !f.sonGecerli {
		if p, err := f.a.Surucu.Konum(); err == nil {
			f.son = p
		} else {
			f.son = f.ekran.Kirp(istenen)
		}
		f.sonGecerli = true
	}
	hedef := f.ekran.Kirp(istenen)
	kirpildi := hedef != istenen
	verilen, sinirlandi := hizSinirla(f.son, hedef, f.a.HizSiniri)
	verilen = f.ekran.Kirp(verilen)
	if verilen == f.son {
		return nil, nil
	}
	o := Olay{Tur: OlayHareket, Zaman: f.saat(), Nokta: verilen, Istenen: istenen, Kirpildi: kirpildi, Sinirlandi: sinirlandi}
	if err := f.a.Surucu.Tasi(verilen, f.ekran); err != nil {
		f.sayac.Hata++
		o.Tur, o.Hata = OlayHata, err
		f.sonGecerli = false
		return []Olay{o}, err
	}
	f.son = verilen
	f.sayac.Hareket++
	if kirpildi {
		f.sayac.Kirpilan++
	}
	if sinirlandi {
		f.sayac.Sinirlanan++
	}
	return []Olay{o}, nil
}

// Bas, dugmeye basar. Zaten basiliysa (bizim bastigimiz) yeniden basilmaz.
func (f *Fare) Bas(d Dugme) error {
	f.mu.Lock()
	l, err := f.basKilitli(d)
	f.mu.Unlock()
	f.bildir(l)
	return err
}

func (f *Fare) basKilitli(d Dugme) ([]Olay, error) {
	f.guncellendi()
	if !tekDugme(d) {
		return nil, fmt.Errorf("geçersiz düğme: %v", d)
	}
	err := f.engelNedeni()
	if err == nil && f.a.TiklamaYok {
		err = ErrTiklamaYok
	}
	if err != nil {
		return f.engellendi(OlayBas, err, func(o *Olay) { o.Dugme = d }), err
	}
	if f.basili&d != 0 {
		return nil, nil
	}
	o := Olay{Tur: OlayBas, Zaman: f.saat(), Dugme: d, Nokta: f.son}
	if err := f.a.Surucu.Dugme(d, true); err != nil {
		f.sayac.Hata++
		o.Tur, o.Hata = OlayHata, err
		return []Olay{o}, err
	}
	f.basili |= d
	f.sayac.Bas++
	return []Olay{o}, nil
}

// Birak, bizim bastigimiz dugmeyi birakir. Basmadigimiz dugme icin hicbir
// sey yollanmaz (kullanicinin kendi tiklamasina dokunulmaz). Birakmak hicbir
// durumda (duraklatma, ana anahtar) engellenmez.
func (f *Fare) Birak(d Dugme) error {
	f.mu.Lock()
	f.guncellendi()
	var l []Olay
	var err error
	if f.basili&d != 0 && tekDugme(d) {
		l, err = f.birakKilitli(d, "")
	}
	f.mu.Unlock()
	f.bildir(l)
	return err
}

// BirakNeden, Birak gibidir; olaya birakma nedeni yazilir.
func (f *Fare) BirakNeden(d Dugme, neden string) {
	f.mu.Lock()
	f.guncellendi()
	var l []Olay
	if f.basili&d != 0 && tekDugme(d) {
		l, _ = f.birakKilitli(d, neden)
	}
	f.mu.Unlock()
	f.bildir(l)
}

func (f *Fare) birakKilitli(d Dugme, neden string) ([]Olay, error) {
	o := Olay{Tur: OlayBirak, Zaman: f.saat(), Dugme: d, Nokta: f.son, Neden: neden}
	// Surucu hata verse de dugme bizim icin birakilmis sayilir (yeniden
	// denemek sonsuz donguye girebilir); hata olay olarak bildirilir.
	f.basili &^= d
	f.sayac.Birak++
	if err := f.a.Surucu.Dugme(d, false); err != nil {
		f.sayac.Hata++
		o.Tur, o.Hata = OlayHata, err
		return []Olay{o}, err
	}
	return []Olay{o}, nil
}

func (f *Fare) hepsiniBirakKilitli(neden string) []Olay {
	var l []Olay
	for _, d := range dugmeler {
		if f.basili&d != 0 {
			ol, _ := f.birakKilitli(d, neden)
			l = append(l, ol...)
		}
	}
	return l
}

// HepsiniBirak, bizim basili tuttugumuz butun dugmeleri birakir.
func (f *Fare) HepsiniBirak(neden string) {
	f.mu.Lock()
	l := f.hepsiniBirakKilitli(neden)
	f.mu.Unlock()
	f.bildir(l)
}

func tekDugme(d Dugme) bool { return d == Sol || d == Sag || d == Orta }

// Tekerlek, tekerlek girdisi verir (birim: WHEEL_DELTA/120; arti dy
// yukari kaydirir). Deger TekerlekSiniri'na kirpilir; ikisi de sifirsa
// hicbir sey verilmez.
func (f *Fare) Tekerlek(dy, dx int) error {
	f.mu.Lock()
	l, err := f.tekerlekKilitli(dy, dx)
	f.mu.Unlock()
	f.bildir(l)
	return err
}

func (f *Fare) tekerlekKilitli(dy, dx int) ([]Olay, error) {
	f.guncellendi()
	s := f.a.TekerlekSiniri
	dy, dx = min(max(dy, -s), s), min(max(dx, -s), s)
	if dy == 0 && dx == 0 {
		return nil, nil
	}
	err := f.engelNedeni()
	if err == nil && f.a.TiklamaYok {
		err = ErrTiklamaYok
	}
	if err != nil {
		return f.engellendi(OlayTekerlek, err, func(o *Olay) { o.DY, o.DX = dy, dx }), err
	}
	o := Olay{Tur: OlayTekerlek, Zaman: f.saat(), DY: dy, DX: dx, Nokta: f.son}
	if err := f.a.Surucu.Tekerlek(dy, dx); err != nil {
		f.sayac.Hata++
		o.Tur, o.Hata = OlayHata, err
		return []Olay{o}, err
	}
	f.sayac.Tekerlek++
	return []Olay{o}, nil
}

// Konum, imlecin gercek (Alistirma'da sanal) konumudur.
func (f *Fare) Konum() (Nokta, error) {
	f.mu.Lock()
	defer f.mu.Unlock()
	return f.a.Surucu.Konum()
}

// Duraklat, girdiyi sure boyunca engeller ve basili dugmeleri birakir.
// Sure, var olan duraklatmadan kisaysa duraklatma kisalmaz.
func (f *Fare) Duraklat(sure time.Duration, neden string) {
	f.mu.Lock()
	bitis := f.saat().Add(sure)
	if bitis.After(f.duraklatBitis) {
		f.duraklatBitis = bitis
	}
	f.duraklatNeden = neden
	f.sonGecerli = false
	l := f.hepsiniBirakKilitli(neden)
	f.mu.Unlock()
	f.bildir(l)
}

// AnaAnahtar, el denetimini acar ya da kapatir. Kapatmak basili dugmeleri
// birakir ve sonraki her girdiyi (birakma disinda) engeller.
func (f *Fare) AnaAnahtar(acik bool, neden string) {
	f.mu.Lock()
	f.anahtar = acik
	f.sonGecerli = false
	var l []Olay
	if !acik {
		l = f.hepsiniBirakKilitli(neden)
	}
	f.mu.Unlock()
	f.bildir(l)
}

// HizSiniriVer, guncelleme basina en cok adimi degistirir (<= 0: varsayilan).
func (f *Fare) HizSiniriVer(px int) {
	if px <= 0 {
		px = VarsayilanHizSiniri
	}
	f.mu.Lock()
	f.a.HizSiniri = px
	f.mu.Unlock()
}

// Durum, anlik durumdur.
func (f *Fare) Durum() Durum {
	f.mu.Lock()
	defer f.mu.Unlock()
	d := Durum{Basili: f.basili, AnahtarAcik: f.anahtar, Son: f.son, Ekran: f.ekran, Sayac: f.sayac, Bitti: f.bitti}
	if k := f.duraklatBitis.Sub(f.saat()); k > 0 {
		d.Duraklatildi, d.DuraklatmaKalan, d.DuraklatmaNeden = true, k, f.duraklatNeden
	}
	return d
}

// Kapat, basili butun dugmeleri birakir, bekciyi durdurur ve sonraki her
// girdiyi reddeder. Birden cok kez cagrilabilir.
func (f *Fare) Kapat() error {
	f.mu.Lock()
	if f.bitti {
		f.mu.Unlock()
		return nil
	}
	l := f.hepsiniBirakKilitli("kapanış")
	f.bitti = true
	f.mu.Unlock()
	f.bildir(l)
	close(f.dur)
	<-f.bekciBit
	close(f.olayC)
	<-f.olayBit
	return nil
}
