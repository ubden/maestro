package fare

import (
	"fmt"
	"math"
	"strings"
	"sync"
	"testing"
	"time"
	"unsafe"
)

// TestGirdiYerlesimi: Go yapisi Windows INPUT/MOUSEINPUT yerlesimiyle ayni
// (amd64/arm64: 40/32 bayt, birlesim 8'de; 386: 28/24, birlesim 4'te).
func TestGirdiYerlesimi(t *testing.T) {
	var g girdi
	boyut, birlesim, fBoyut, ekBilgi := unsafe.Sizeof(g), unsafe.Offsetof(g.Fare), unsafe.Sizeof(g.Fare), unsafe.Offsetof(g.Fare.EkBilgi)
	bek := [4]uintptr{40, 8, 32, 24}
	if unsafe.Sizeof(uintptr(0)) == 4 {
		bek = [4]uintptr{28, 4, 24, 20}
	}
	if got := [4]uintptr{boyut, birlesim, fBoyut, ekBilgi}; got != bek {
		t.Fatalf("INPUT boyut/birleşim/MOUSEINPUT/dwExtraInfo = %v, beklenen %v", got, bek)
	}
	alanlar := []struct {
		ad      string
		konum   uintptr
		beklene uintptr
	}{
		{"dx", unsafe.Offsetof(g.Fare.DX), 0}, {"dy", unsafe.Offsetof(g.Fare.DY), 4}, {"mouseData", unsafe.Offsetof(g.Fare.Veri), 8},
		{"dwFlags", unsafe.Offsetof(g.Fare.Bayrak), 12}, {"time", unsafe.Offsetof(g.Fare.Zaman), 16},
	}
	for _, a := range alanlar {
		if a.konum != a.beklene {
			t.Errorf("MOUSEINPUT.%s konumu %d, beklenen %d", a.ad, a.konum, a.beklene)
		}
	}
	var k msllKancaSinama
	if unsafe.Sizeof(uintptr(0)) == 8 && (unsafe.Sizeof(k) != 32 || unsafe.Offsetof(k.EkBilgi) != 24) {
		t.Errorf("MSLLHOOKSTRUCT boyut %d, dwExtraInfo %d (beklenen 32, 24)", unsafe.Sizeof(k), unsafe.Offsetof(k.EkBilgi))
	}
}

// msllKancaSinama, dinleyici_windows.go'daki MSLLHOOKSTRUCT ile ayni yerlesim
// (Linux'ta da sinansin diye burada tekrar).
type msllKancaSinama struct {
	Pt      struct{ X, Y int32 }
	Veri    uint32
	Bayrak  uint32
	Zaman   uint32
	EkBilgi uintptr
}

// TestGirdilerYalnizFare: kurulan her girdi INPUT_MOUSE ve bizim imzamizi tasir.
func TestGirdilerYalnizFare(t *testing.T) {
	var l []girdi
	l = append(l, hareketGirdisi(Nokta{10, 10}, Dikdortgen{0, 0, 100, 100}))
	for _, d := range dugmeler {
		for _, b := range []bool{true, false} {
			g, err := dugmeGirdisi(d, b)
			if err != nil {
				t.Fatal(err)
			}
			l = append(l, g)
		}
	}
	l = append(l, tekerlekGirdileri(120, -60)...)
	if len(l) != 9 {
		t.Fatalf("%d girdi", len(l))
	}
	for i, g := range l {
		if g.Tur != girdiFare || g.Fare.EkBilgi != Imza {
			t.Errorf("girdi %d: tür %d, ek bilgi %#x", i, g.Tur, g.Fare.EkBilgi)
		}
	}
	if _, err := dugmeGirdisi(Sol|Sag, true); err == nil {
		t.Error("iki düğmeli girdi kabul edildi")
	}
	h := hareketGirdisi(Nokta{10, 10}, Dikdortgen{0, 0, 100, 100})
	if h.Fare.Bayrak != mefHareket|mefMutlak|mefSanalMasa {
		t.Errorf("hareket bayrakları %#x", h.Fare.Bayrak)
	}
	tk := tekerlekGirdileri(-240, 0)
	if len(tk) != 1 || int32(tk[0].Fare.Veri) != -240 || tk[0].Fare.Bayrak != mefTekerlek {
		t.Errorf("dikey tekerlek: %+v", tk)
	}
}

// Windows'un iki olasi esleme kurali: floor(n*G/65536) ve round(n*G/65536).
func eslemeTaban(n int32, g int) int   { return int(int64(n) * int64(g) / 65536) }
func eslemeYuvarla(n int32, g int) int { return int(math.Floor(float64(n)*float64(g)/65536 + 0.5)) }

// TestNormalEksenHerPiksel: her genislikte her piksel, iki esleme kuralina
// gore de tam kendisine doner; 0..65535 disina cikilmaz.
func TestNormalEksenHerPiksel(t *testing.T) {
	for _, g := range []int{1, 2, 3, 640, 800, 1080, 1366, 1440, 1920, 2560, 3840, 5120, 5760, 7680, 11520} {
		for p := 0; p < g; p++ {
			n := normalEksen(p, 0, g)
			if n < 0 || n > 65535 {
				t.Fatalf("G=%d p=%d: n=%d aralık dışı", g, p, n)
			}
			if g == 1 {
				continue
			}
			if a, b := eslemeTaban(n, g), eslemeYuvarla(n, g); a != p || b != p {
				t.Fatalf("G=%d p=%d: n=%d → taban %d, yuvarla %d", g, p, n, a, b)
			}
		}
	}
	// Disaridaki pikseller kenara cekilir.
	if normalEksen(-5, 0, 1920) != 0 || normalEksen(5000, 0, 1920) != normalEksen(1919, 0, 1920) {
		t.Error("dış piksel kenara çekilmedi")
	}
}

// TestNormalKoordinatEksiKoken: birincilin solunda ve ustunde ekran olan
// duzen (sanal ekran -1920,-300 5760x1380).
func TestNormalKoordinatEksiKoken(t *testing.T) {
	e := Dikdortgen{Sol: -1920, Ust: -300, Genislik: 1920 + 1920 + 1920, Yukseklik: 1080 + 300}
	durumlar := []struct {
		n      Nokta
		bx, by int32
	}{
		{Nokta{-1920, -300}, 0, 0},        // sol ekranin sol ustu
		{Nokta{0, 0}, 21846, 14247},       // birincilin sol ustu: ceil(1920*65536/5760), ceil(300*65536/1380)
		{Nokta{3839, 1079}, 65525, 65489}, // en sag alt: ceil(5759*65536/5760), ceil(1379*65536/1380)
		{Nokta{-3000, -1000}, 0, 0},       // disari: kirpilir
		{Nokta{9999, 9999}, 65525, 65489}, // disari: kirpilir
		{Nokta{959, 539}, normalEksen(959, -1920, 5760), normalEksen(539, -300, 1380)},
	}
	for _, d := range durumlar {
		x, y := normalKoordinat(d.n, e)
		if x != d.bx || y != d.by {
			t.Errorf("%v → (%d,%d), beklenen (%d,%d)", d.n, x, y, d.bx, d.by)
		}
		k := e.Kirp(d.n)
		if px, py := e.Sol+eslemeTaban(x, e.Genislik), e.Ust+eslemeTaban(y, e.Yukseklik); px != k.X || py != k.Y {
			t.Errorf("%v: geri eşleme (%d,%d), beklenen %v", d.n, px, py, k)
		}
	}
}

func TestDikdortgenKirp(t *testing.T) {
	e := Dikdortgen{-100, -50, 300, 200}
	for _, d := range []struct{ g, b Nokta }{
		{Nokta{0, 0}, Nokta{0, 0}}, {Nokta{-101, 0}, Nokta{-100, 0}}, {Nokta{200, 150}, Nokta{199, 149}},
		{Nokta{199, 149}, Nokta{199, 149}}, {Nokta{-1e6, 1e6}, Nokta{-100, 149}},
	} {
		if k := e.Kirp(d.g); k != d.b {
			t.Errorf("Kirp(%v) = %v, beklenen %v", d.g, k, d.b)
		}
		if !e.Icinde(e.Kirp(d.g)) {
			t.Errorf("Kirp(%v) dikdörtgenin içinde değil", d.g)
		}
	}
}

func TestHizSinirla(t *testing.T) {
	o := Nokta{100, 100}
	if h, s := hizSinirla(o, Nokta{150, 100}, 300); h != (Nokta{150, 100}) || s {
		t.Errorf("sınır altı: %v %v", h, s)
	}
	h, s := hizSinirla(o, Nokta{1100, 100}, 300)
	if h != (Nokta{400, 100}) || !s {
		t.Errorf("yatay sınır: %v %v", h, s)
	}
	h, _ = hizSinirla(o, Nokta{-900, 1100}, 300)
	if d := math.Hypot(float64(h.X-o.X), float64(h.Y-o.Y)); d > 300 || d < 298 || h.X >= o.X || h.Y <= o.Y {
		t.Errorf("çapraz sınır: %v (uzaklık %.2f)", h, d)
	}
	if h, _ := hizSinirla(o, Nokta{5000, 5000}, 0); h != (Nokta{5000, 5000}) {
		t.Errorf("sınırsız: %v", h)
	}
}

// sahteSurucu, girdileri kaydeder (hicbir sey gondermez).
type sahteSurucu struct {
	mu     sync.Mutex
	ekran  Dikdortgen
	konum  Nokta
	basili Dugme
	kayit  []string
}

func (s *sahteSurucu) SanalEkran() (Dikdortgen, error) { return s.ekran, nil }
func (s *sahteSurucu) Konum() (Nokta, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	return s.konum, nil
}
func (s *sahteSurucu) Tasi(n Nokta, _ Dikdortgen) error {
	s.mu.Lock()
	defer s.mu.Unlock()
	s.konum = n
	s.kayit = append(s.kayit, fmt.Sprintf("tasi %d,%d", n.X, n.Y))
	return nil
}
func (s *sahteSurucu) Dugme(d Dugme, bas bool) error {
	s.mu.Lock()
	defer s.mu.Unlock()
	if bas {
		s.basili |= d
		s.kayit = append(s.kayit, "bas "+d.String())
	} else {
		s.basili &^= d
		s.kayit = append(s.kayit, "birak "+d.String())
	}
	return nil
}
func (s *sahteSurucu) Tekerlek(dy, dx int) error {
	s.mu.Lock()
	defer s.mu.Unlock()
	s.kayit = append(s.kayit, fmt.Sprintf("tekerlek %d,%d", dy, dx))
	return nil
}
func (s *sahteSurucu) al() string {
	s.mu.Lock()
	defer s.mu.Unlock()
	r := strings.Join(s.kayit, "; ")
	s.kayit = nil
	return r
}

type sahteSaat struct {
	mu sync.Mutex
	t  time.Time
}

func (s *sahteSaat) simdi() time.Time {
	s.mu.Lock()
	defer s.mu.Unlock()
	return s.t
}
func (s *sahteSaat) ilerlet(d time.Duration) {
	s.mu.Lock()
	s.t = s.t.Add(d)
	s.mu.Unlock()
}

func yeniSinama(t *testing.T, a Ayar) (*Fare, *sahteSurucu, *sahteSaat) {
	t.Helper()
	s := &sahteSurucu{ekran: Dikdortgen{-1920, 0, 3840, 1080}, konum: Nokta{100, 100}}
	saat := &sahteSaat{t: time.Unix(1000, 0)}
	a.Surucu = s
	a.saat = saat.simdi
	if a.Bekci == 0 {
		a.Bekci = time.Hour // sinamalar bekciyi elle (bekciDenetle) cagirir
	}
	f, err := Yeni(a)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = f.Kapat() })
	return f, s, saat
}

func TestFareKirpmaSinirVeTekrar(t *testing.T) {
	f, s, _ := yeniSinama(t, Ayar{HizSiniri: 300})
	if err := f.Tasi(250, 100); err != nil {
		t.Fatal(err)
	}
	if k := s.al(); k != "tasi 250,100" {
		t.Errorf("ilk hareket: %q", k)
	}
	_ = f.Tasi(250, 100) // ayni hedef: girdi yok
	if k := s.al(); k != "" {
		t.Errorf("aynı hedef girdi verdi: %q", k)
	}
	_ = f.Tasi(5000, 100) // sag kenar 1919; adim 300
	_ = f.Tasi(5000, 100)
	_ = f.Tasi(5000, 100)
	if k := s.al(); k != "tasi 550,100; tasi 850,100; tasi 1150,100" {
		t.Errorf("hız sınırı: %q", k)
	}
	for i := 0; i < 10; i++ {
		_ = f.Tasi(5000, -5000)
	}
	if d := f.Durum(); d.Son != (Nokta{1919, 0}) || d.Sayac.Kirpilan == 0 || d.Sayac.Sinirlanan == 0 {
		t.Errorf("kenar: son %v, sayaç %+v", d.Son, d.Sayac)
	}
	if !f.Durum().Ekran.Icinde(f.Durum().Son) {
		t.Error("son nokta sanal ekran dışında")
	}
}

func TestFareYalnizKendiDugmesiniBirakir(t *testing.T) {
	f, s, _ := yeniSinama(t, Ayar{})
	if err := f.Birak(Sol); err != nil {
		t.Fatal(err)
	}
	if k := s.al(); k != "" {
		t.Errorf("basmadığımız düğme bırakıldı: %q", k)
	}
	_ = f.Bas(Sol)
	_ = f.Bas(Sol) // ikinci kez basilmaz
	_ = f.Birak(Sol)
	_ = f.Birak(Sol)
	if k := s.al(); k != "bas sol; birak sol" {
		t.Errorf("bas/bırak: %q", k)
	}
	if err := f.Bas(Sol | Sag); err == nil {
		t.Error("iki düğme birden kabul edildi")
	}
}

func TestFareBekci(t *testing.T) {
	f, s, saat := yeniSinama(t, Ayar{Bekci: 500 * time.Millisecond})
	_ = f.Bas(Sol)
	s.al()
	saat.ilerlet(400 * time.Millisecond)
	f.bekciDenetle()
	if k := s.al(); k != "" {
		t.Errorf("400 ms'de bırakıldı: %q", k)
	}
	f.Nabiz()
	saat.ilerlet(450 * time.Millisecond)
	f.bekciDenetle()
	if k := s.al(); k != "" {
		t.Errorf("nabızdan 450 ms sonra bırakıldı: %q", k)
	}
	saat.ilerlet(100 * time.Millisecond)
	f.bekciDenetle()
	if k := s.al(); k != "birak sol" {
		t.Errorf("550 ms güncellemesiz: %q", k)
	}
	if d := f.Durum(); d.Basili != 0 || d.Sayac.Bekci != 1 {
		t.Errorf("bekçi sonrası durum %+v", d)
	}
	// Dugme basili degilken bekci bir sey yapmaz.
	saat.ilerlet(time.Hour)
	f.bekciDenetle()
	if k := s.al(); k != "" {
		t.Errorf("boşta bekçi: %q", k)
	}
}

// TestFareBekciGercekSaat: bekci goroutine'i gercek zamanla calisir.
func TestFareBekciGercekSaat(t *testing.T) {
	s := &sahteSurucu{ekran: Dikdortgen{0, 0, 1920, 1080}}
	var mu sync.Mutex
	var olaylar []Olay
	f, err := Yeni(Ayar{Surucu: s, Bekci: 60 * time.Millisecond, Olay: func(o Olay) { mu.Lock(); olaylar = append(olaylar, o); mu.Unlock() }})
	if err != nil {
		t.Fatal(err)
	}
	defer f.Kapat()
	bas := time.Now() // basmadan once: sonra alinirsa zamanlayici arada gecen sureyi yutar
	_ = f.Bas(Sag)
	for time.Since(bas) < 2*time.Second && f.Durum().Basili != 0 {
		time.Sleep(5 * time.Millisecond)
	}
	gecen := time.Since(bas)
	if f.Durum().Basili != 0 {
		t.Fatal("bekçi 2 sn içinde bırakmadı")
	}
	if gecen < 60*time.Millisecond {
		t.Errorf("bekçi erken bıraktı: %v", gecen)
	}
	_ = f.Kapat()
	mu.Lock()
	defer mu.Unlock()
	son := olaylar[len(olaylar)-1]
	if son.Tur != OlayBirak || son.Dugme != Sag || !strings.HasPrefix(son.Neden, "bekçi") {
		t.Errorf("son olay %+v", son)
	}
}

func TestFareKapatHepsiniBirakir(t *testing.T) {
	f, s, _ := yeniSinama(t, Ayar{})
	_ = f.Bas(Sol)
	_ = f.Bas(Sag)
	s.al()
	if err := f.Kapat(); err != nil {
		t.Fatal(err)
	}
	if k := s.al(); k != "birak sol; birak sag" {
		t.Errorf("kapanış: %q", k)
	}
	for _, err := range []error{f.Tasi(1, 1), f.Bas(Sol), f.Tekerlek(120, 0)} {
		if err != ErrBitti {
			t.Errorf("kapalıyken hata %v", err)
		}
	}
	if k := s.al(); k != "" {
		t.Errorf("kapalıyken girdi: %q", k)
	}
	_ = f.Kapat() // ikinci kez zararsiz
}

func TestFareDuraklatVeAnahtar(t *testing.T) {
	f, s, saat := yeniSinama(t, Ayar{})
	_ = f.Tasi(200, 200)
	_ = f.Bas(Sol)
	s.al()
	f.Duraklat(2*time.Second, "gerçek fare")
	if k := s.al(); k != "birak sol" {
		t.Errorf("duraklatma bırakmadı: %q", k)
	}
	if err := f.Tasi(300, 300); err != ErrDuraklatildi {
		t.Errorf("duraklatmada Tasi: %v", err)
	}
	if err := f.Bas(Sol); err != ErrDuraklatildi {
		t.Errorf("duraklatmada Bas: %v", err)
	}
	if err := f.Tekerlek(120, 0); err != ErrDuraklatildi {
		t.Errorf("duraklatmada Tekerlek: %v", err)
	}
	if k := s.al(); k != "" {
		t.Errorf("duraklatmada girdi: %q", k)
	}
	if d := f.Durum(); !d.Duraklatildi || d.DuraklatmaNeden != "gerçek fare" || d.Sayac.Engellenen != 3 {
		t.Errorf("durum %+v", d)
	}
	// Kullanici imleci baska yere goturdu; duraklama bitince gercek konum okunur.
	s.mu.Lock()
	s.konum = Nokta{1000, 900}
	s.mu.Unlock()
	saat.ilerlet(2001 * time.Millisecond)
	if err := f.Tasi(1010, 900); err != nil {
		t.Fatal(err)
	}
	if k := s.al(); k != "tasi 1010,900" {
		t.Errorf("duraklama sonrası: %q", k)
	}
	f.AnaAnahtar(false, "kısayol")
	if err := f.Tasi(1, 1); err != ErrAnahtarKapali {
		t.Errorf("anahtar kapalı Tasi: %v", err)
	}
	f.AnaAnahtar(true, "kısayol")
	_ = f.Bas(Sag)
	f.AnaAnahtar(false, "kısayol")
	if k := s.al(); !strings.HasSuffix(k, "bas sag; birak sag") {
		t.Errorf("anahtar kapanınca bırakmadı: %q", k)
	}
}

// TestAraTasiBekciyiBeslemez: ara deger hareketleri bekci icin nabiz sayilmaz.
func TestAraTasiBekciyiBeslemez(t *testing.T) {
	f, s, saat := yeniSinama(t, Ayar{Bekci: 500 * time.Millisecond})
	_ = f.Bas(Sol)
	s.al()
	for i := 0; i < 10; i++ {
		saat.ilerlet(60 * time.Millisecond)
		_ = f.AraTasi(200+i, 200)
	}
	f.bekciDenetle()
	if k := s.al(); !strings.HasSuffix(k, "birak sol") {
		t.Errorf("ara hareketler bekçiyi susturdu: %q", k)
	}
	if got := SinirliAdim(Nokta{0, 0}, Nokta{1000, 0}, 300); got != (Nokta{300, 0}) {
		t.Errorf("SinirliAdim: %v", got)
	}
}

func TestFareTiklamaYok(t *testing.T) {
	f, s, _ := yeniSinama(t, Ayar{TiklamaYok: true})
	if err := f.Bas(Sol); err != ErrTiklamaYok {
		t.Errorf("Bas: %v", err)
	}
	if err := f.Tekerlek(120, 0); err != ErrTiklamaYok {
		t.Errorf("Tekerlek: %v", err)
	}
	if err := f.Tasi(300, 300); err != nil {
		t.Errorf("Tasi: %v", err)
	}
	if k := s.al(); k != "tasi 300,300" {
		t.Errorf("yalnız hareket bekleniyordu: %q", k)
	}
}

func TestFareTekerlekKirpma(t *testing.T) {
	f, s, _ := yeniSinama(t, Ayar{TekerlekSiniri: 600})
	_ = f.Tekerlek(5000, -5000)
	_ = f.Tekerlek(0, 0)
	if k := s.al(); k != "tekerlek 600,-600" {
		t.Errorf("tekerlek: %q", k)
	}
}

func TestAlistirmaGirdiVermez(t *testing.T) {
	a := Alistirma(nil)
	f, err := Yeni(Ayar{Surucu: a})
	if err != nil {
		t.Fatal(err)
	}
	defer f.Kapat()
	_ = f.Tasi(10, 10)
	// Sanal imlec ortadan (960,540) baslar; ilk adim hiz sinirina (300 px) takilir.
	p, _ := f.Konum()
	if d := math.Hypot(float64(p.X-960), float64(p.Y-540)); d > 300 || d < 298 || p.X >= 960 || p.Y >= 540 {
		t.Errorf("alıştırma ilk adım: %v (ortadan %.1f px)", p, d)
	}
	_ = f.Bas(Sol)
	if d := f.Durum(); d.Basili != Sol {
		t.Errorf("alıştırmada basılı izlenmiyor: %v", d.Basili)
	}
}

func TestKisayolCoz(t *testing.T) {
	iyi := []struct {
		s, metin string
		mod, vk  uint32
	}{
		{"Ctrl+Alt+F12", "Ctrl+Alt+F12", modKontrol | modAlt, 0x7B},
		{" ctrl + alt + f11 ", "Ctrl+Alt+F11", modKontrol | modAlt, 0x7A},
		{"Alt+Ctrl+F1", "Ctrl+Alt+F1", modKontrol | modAlt, 0x70},
		{"Win+Shift+A", "Shift+Win+A", modShift | modWin, 'A'},
		{"Control+9", "Ctrl+9", modKontrol, '9'},
		{"Ctrl+Alt+Pause", "Ctrl+Alt+Pause", modKontrol | modAlt, 0x13},
		{"Ctrl+Alt+F24", "Ctrl+Alt+F24", modKontrol | modAlt, 0x87},
		{"Alt+Del", "Alt+Delete", modAlt, 0x2E},
	}
	for _, d := range iyi {
		k, err := KisayolCoz(d.s)
		if err != nil {
			t.Errorf("%q: %v", d.s, err)
			continue
		}
		if k.Metin != d.metin || k.Degistirici != d.mod || k.Tus != d.vk {
			t.Errorf("%q → %+v, beklenen %s %#x %#x", d.s, k, d.metin, d.mod, d.vk)
		}
	}
	for _, s := range []string{"", "F12", "Shift+A", "Ctrl+Alt", "Ctrl+Ctrl+A", "Ctrl+A+B", "Ctrl+F25", "Ctrl+F0", "Ctrl+F012", "Ctrl+Ü", "Ctrl++A", "Ctrl+Esc"} {
		if k, err := KisayolCoz(s); err == nil {
			t.Errorf("%q kabul edildi: %+v", s, k)
		}
	}
}

func TestDugmeAdi(t *testing.T) {
	for ad, d := range map[string]Dugme{"sol": Sol, "SAG": Sag, "sağ": Sag, " orta": Orta} {
		if g, ok := DugmeAdi(ad); !ok || g != d {
			t.Errorf("DugmeAdi(%q) = %v %v", ad, g, ok)
		}
	}
	if _, ok := DugmeAdi("x"); ok {
		t.Error("bilinmeyen düğme kabul edildi")
	}
	if (Sol|Sag).String() != "sol+sag" || Dugme(0).String() != "yok" {
		t.Error("String")
	}
}

// TestImzaEl: el kontrolunun imzasi surec basina rastgeledir ve gorevinkinden ayridir.
func TestImzaEl(t *testing.T) {
	gorulen := map[uintptr]bool{ImzaEl: true}
	for range 64 {
		gorulen[rastgeleImza()] = true
	}
	if len(gorulen) < 60 || gorulen[0] || gorulen[Imza] {
		t.Fatalf("imza rastgele, sıfırdan ve görev imzasından farklı olmalı: %d ayrı değer", len(gorulen))
	}
}
