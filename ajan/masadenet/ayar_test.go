package masadenet

import (
	"context"
	"errors"
	"fmt"
	"net/http"
	"net/http/httptest"
	"path/filepath"
	"strings"
	"sync"
	"sync/atomic"
	"testing"
	"time"

	"github.com/ubden/maestro/ajan/masavekil"
	"github.com/ubden/maestro/protokol"
)

// TestOncelikVeVarsayilan: yerel duraklatma > konsol ayari > varsayilan
// (acik, ama yalniz merkez destegi biliniyorsa).
func TestOncelikVeVarsayilan(t *testing.T) {
	acik, kapali := &MerkezAyari{Dinleme: true, Hassasiyet: 5}, &MerkezAyari{Dinleme: false, Hassasiyet: 5}
	for _, d := range []struct {
		ad      string
		duraklt bool
		konsol  *MerkezAyari
		destek  destekDurumu
		dinler  bool
	}{
		{"varsayilan, destek bilinmiyor: dinlemez", false, nil, destekBilinmiyor, false},
		{"varsayilan, destek var: dinler", false, nil, destekVar, true},
		{"varsayilan, destek yok: dinlemez", false, nil, destekYok, false},
		{"konsol acik", false, acik, destekVar, true},
		{"konsol kapali", false, kapali, destekVar, false},
		{"konsol acik ama destek yok", false, acik, destekYok, false},
		{"yerel duraklatma konsol acikken", true, acik, destekVar, false},
		{"yerel duraklatma varsayilanda", true, nil, destekVar, false},
		{"yerel duraklatma konsol kapaliyken", true, kapali, destekVar, false},
	} {
		c := cekirdek{servisBilgi: true, servisMasa: true, merkezBagli: true, yerelDuraklat: d.duraklt, konsol: d.konsol, destek: d.destek}
		if g := c.dinlemeIsteniyor(); g != d.dinler {
			t.Errorf("%s: dinler=%v; beklenen %v", d.ad, g, d.dinler)
		}
	}
	// Son bilinen (kalici) ayar cevrimdisi da gecer: servis "bagli degil" dese de dinlenir.
	c := cekirdek{destek: destekVar, konsol: acik}
	if l := eylemYazi(c.isle(oServis{bagli: true, merkezBagli: false})); l != "dinle(5)" {
		t.Errorf("cevrimdisi, son bilinen acik: %q", l)
	}
	// Bilinen yoksa cevrimdisi hic dinlenmez; baglaninca ayar okunur, sonra dinlenir.
	c = cekirdek{}
	if l := eylemYazi(c.isle(oServis{bagli: true, merkezBagli: false})); l != "" {
		t.Errorf("cevrimdisi, bilinen yok: %q", l)
	}
	if l := eylemYazi(c.isle(oServis{bagli: true, merkezBagli: true})); l != "biletUnut,ayarOku" {
		t.Errorf("baglaninca: %q", l)
	}
	if l := eylemYazi(c.isle(oAyarSonucu{hata: ErrUlasilamadi})); l != "" || c.dinlemeIsteniyor() {
		t.Errorf("ayar okunamadi: %q", l)
	}
	if l := eylemYazi(c.isle(oAyarZamani{})); l != "ayarOku" {
		t.Errorf("yeniden deneme: %q", l)
	}
	if l := eylemYazi(c.isle(ayarAcik)); l != "dinle(5),kaydet" {
		t.Errorf("ayar geldi: %q", l)
	}
	// Merkez tuneli yok (ilk okumada): hic dinlenmez.
	c = cekirdek{}
	yap(&c, servisOlayi)
	if l := eylemYazi(c.isle(oAyarSonucu{hata: fmt.Errorf("%w (masa_yok)", ErrMerkezDesteklemiyor)})); l != "kaydet" || c.gorunum().Kip != protokol.MasaDurumMerkezKapali {
		t.Errorf("merkez desteklemiyor: %q %s", l, c.gorunum().Kip)
	}
	// Baska ajan kimligi: eski ajanin ayari gecmez.
	c = cekirdek{ajan: "aj_eski0000000", destek: destekVar, konsol: acik}
	if l := eylemYazi(c.isle(servisOlayi)); l != "biletUnut,kaydet,ayarOku" || c.konsol != nil {
		t.Errorf("baska ajan: %q %+v", l, c.konsol)
	}
}

// TestMikrofonIsareti: mikrofon kullanimi her zaman gorunur (dinleyici
// acilirken, pencere acilirken ve sayfa bildirene dek).
func TestMikrofonIsareti(t *testing.T) {
	c := hazirDurum(t, "dinliyor")
	if g := c.gorunum(); !g.Mikrofon || !g.Dinliyor {
		t.Errorf("dinlerken: %+v", g)
	}
	c.isle(oDinleyiciDurumu{calisiyor: false, hata: "varsayılan kayıt aygıtı (mikrofon) yok"})
	if g := c.gorunum(); g.Mikrofon || g.Kip != protokol.MasaDurumHata {
		t.Errorf("aygit yokken: %+v", g)
	}
	c.isle(oDinleyiciDurumu{calisiyor: true})
	if g := c.gorunum(); !g.Mikrofon || g.Kip != protokol.MasaDurumDinliyor {
		t.Errorf("aygit gelince: %+v", g)
	}
	// Asama 8.3: pencere acilirken ve acikken alkis dinleyicisi surer (ikinci
	// cift alkis kapatir): mikrofon isareti sayfa ne derse desin yanar.
	c = hazirDurum(t, "aciliyor")
	if g := c.gorunum(); !g.Mikrofon || !g.Dinliyor || !g.Pencere {
		t.Errorf("aciliyor: %+v", g)
	}
	c.isle(hazirAcik)
	c.isle(oSayfaMik{mik: false})
	if g := c.gorunum(); !g.Mikrofon || !g.Dinliyor {
		t.Errorf("pencere acik, dinleyici suruyor: %+v", g)
	}
	// Konsoldan dinleme kapaliyken tepsiden acilan pencere: dinleyici yok,
	// isaret yalniz sayfanin mikrofonuna bagli.
	c = hazirDurum(t, "konsol_kapali")
	yap(&c, oElleAc{}, oPencereHazir{ayar: &MerkezAyari{Dinleme: false, Hassasiyet: 5}})
	if g := c.gorunum(); !g.Mikrofon || g.Dinliyor || !g.Pencere {
		t.Errorf("konsol kapali, elle acik pencere: %+v", g)
	}
	c.isle(oSayfaMik{mik: false})
	if g := c.gorunum(); g.Mikrofon {
		t.Errorf("sayfa mikrofonu kapali bildirdi: %+v", g)
	}
	c.isle(oSayfaMik{mik: true})
	if g := c.gorunum(); !g.Mikrofon {
		t.Errorf("sayfa mikrofonu acik: %+v", g)
	}
	c = hazirDurum(t, "duraklatildi")
	if g := c.gorunum(); g.Mikrofon || !g.Duraklatildi || !g.Acilabilir {
		t.Errorf("duraklatildi: %+v", g)
	}
}

// sahteBiletKaynagi, her cagrida yeni bilet uretir (sayar).
type sahteBiletKaynagi struct {
	mu     sync.Mutex
	sayi   int
	yenile int
	sure   time.Duration
	hata   error
	merkez string
	bekle  time.Duration
}

func (k *sahteBiletKaynagi) al(ctx context.Context, yenile string) (masavekil.Bilet, error) {
	if k.bekle > 0 {
		time.Sleep(k.bekle)
	}
	k.mu.Lock()
	defer k.mu.Unlock()
	if k.hata != nil {
		return masavekil.Bilet{}, k.hata
	}
	k.sayi++
	if yenile != "" {
		k.yenile++
	}
	s := k.sure
	if s == 0 {
		s = protokol.MasaBiletOmruSn * time.Second
	}
	m := k.merkez
	if m == "" {
		m = "http://127.0.0.1:1/pwa/ajan"
	}
	return masavekil.Bilet{Deger: fmt.Sprintf("m1.%016x.gizli", k.sayi), Sure: s, Merkez: m}, nil
}

func (k *sahteBiletKaynagi) say() int {
	k.mu.Lock()
	defer k.mu.Unlock()
	return k.sayi
}

// TestBosBiletKullanimi: bostayken dakikada bir ayar okunsa da saatte en cok
// 8 bilet alinir (10 dk'lik bilet, en az 2 dk kala yenisi) ve hic yenileme
// (aile acik tutma) yapilmaz.
func TestBosBiletKullanimi(t *testing.T) {
	k := &sahteBiletKaynagi{}
	o := YeniBiletOnbellegi(k.al)
	simdi := time.Date(2026, 11, 30, 12, 0, 0, 0, time.UTC)
	o.Simdi = func() time.Time { return simdi }
	for dk := 0; dk < 60; dk++ {
		b, err := o.BiletAl(context.Background(), "")
		if err != nil || b.Sure < o.EnAzKalan {
			t.Fatalf("%d. dk: %v %v", dk, b.Sure, err)
		}
		simdi = simdi.Add(time.Minute)
	}
	if n := k.say(); n > 8 || n < 6 {
		t.Fatalf("bir saatte %d bilet alindi (beklenen 6-8)", n)
	}
	if k.yenile != 0 {
		t.Fatalf("bostayken yenileme yapilmamali: %d", k.yenile)
	}
	if o.Alinan() != k.say() {
		t.Fatalf("sayac: %d / %d", o.Alinan(), k.say())
	}
	// Unut: sonraki istek taze bilet alir.
	once := k.say()
	b, _ := o.BiletAl(context.Background(), "")
	o.Unut(b.Deger)
	if _, err := o.BiletAl(context.Background(), ""); err != nil || k.say() != once+1 {
		t.Fatalf("unut sonrasi taze bilet: %d %v", k.say(), err)
	}
	// Yenileme kaynaga gider ve sonucu saklanir.
	y, err := o.BiletAl(context.Background(), "m1.eski")
	if err != nil || k.yenile != 1 {
		t.Fatalf("yenileme: %v %d", err, k.yenile)
	}
	if b, _ := o.BiletAl(context.Background(), ""); b.Deger != y.Deger {
		t.Fatalf("yenilenen bilet paylasilmali: %s %s", b.Deger, y.Deger)
	}
}

// TestBiletTekIstek: ayni anda gelen istekler tek bilet alir.
func TestBiletTekIstek(t *testing.T) {
	k := &sahteBiletKaynagi{bekle: 50 * time.Millisecond}
	o := YeniBiletOnbellegi(k.al)
	var wg sync.WaitGroup
	for i := 0; i < 8; i++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			if _, err := o.BiletAl(context.Background(), ""); err != nil {
				t.Error(err)
			}
		}()
	}
	wg.Wait()
	if n := k.say(); n != 1 {
		t.Fatalf("es zamanli istekler %d bilet aldi", n)
	}
	// Kaynak hatasi bekleyenlere de doner.
	k2 := &sahteBiletKaynagi{hata: &masavekil.BiletHatasi{Kod: protokol.HataMasaYok}}
	o2 := YeniBiletOnbellegi(k2.al)
	if _, err := o2.BiletAl(context.Background(), ""); err == nil {
		t.Fatal("hata beklenirdi")
	}
}

// sahtePanelMerkezi, merkezin /pwa/ajan/masa/masa/ayar ucudur.
type sahtePanelMerkezi struct {
	srv     *httptest.Server
	durum   atomic.Int32
	govde   atomic.Value
	istek   atomic.Int32
	reddet  atomic.Value // bu biletler 401
	sonBlt  atomic.Value
	yanlisY atomic.Int32
}

func yeniSahtePanelMerkezi(t *testing.T) *sahtePanelMerkezi {
	m := &sahtePanelMerkezi{}
	m.durum.Store(200)
	m.govde.Store(`{"dinleme": true, "hassasiyet": 7}`)
	m.reddet.Store("")
	m.srv = httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		m.istek.Add(1)
		b := r.Header.Get(protokol.BaslikBilet)
		m.sonBlt.Store(b)
		if r.URL.Path != "/pwa/ajan/masa/masa/ayar" || r.URL.RawQuery != "" {
			m.yanlisY.Add(1)
			http.NotFound(w, r)
			return
		}
		if red, _ := m.reddet.Load().(string); red != "" && strings.Contains(red, b) {
			w.WriteHeader(401)
			return
		}
		w.WriteHeader(int(m.durum.Load()))
		fmt.Fprint(w, m.govde.Load().(string))
	}))
	t.Cleanup(m.srv.Close)
	return m
}

func TestAyarOkuyucu(t *testing.T) {
	m := yeniSahtePanelMerkezi(t)
	k := &sahteBiletKaynagi{merkez: m.srv.URL + "/pwa/ajan"}
	o := YeniBiletOnbellegi(k.al)
	oku := AyarOkuyucu(o, nil)
	a, err := oku(context.Background())
	if err != nil || a != (MerkezAyari{Dinleme: true, Hassasiyet: 7}) {
		t.Fatalf("ayar: %+v %v", a, err)
	}
	if m.yanlisY.Load() != 0 || m.sonBlt.Load() == "" {
		t.Fatal("istek yolu ya da bilet basligi yanlis")
	}
	// Aralik disi hassasiyet varsayilana.
	m.govde.Store(`{"dinleme": false, "hassasiyet": 42}`)
	if a, err := oku(context.Background()); err != nil || a != (MerkezAyari{Dinleme: false, Hassasiyet: 5}) {
		t.Fatalf("aralik disi: %+v %v", a, err)
	}
	// 401: bilet atilip bir kez taze biletle denenir.
	m.reddet.Store(m.sonBlt.Load().(string))
	once := k.say()
	if _, err := oku(context.Background()); err != nil || k.say() != once+1 {
		t.Fatalf("401 sonrasi taze bilet: %v %d", err, k.say()-once)
	}
	m.reddet.Store("")
	// 404 → desteklemiyor; 502 → ulasilamadi; bozuk govde → ulasilamadi.
	for _, d := range []struct {
		durum int
		govde string
		hata  error
	}{
		{404, "yok", ErrMerkezDesteklemiyor},
		{502, "", ErrUlasilamadi},
		{200, `{"hassasiyet":5}`, ErrUlasilamadi},
		{200, `bozuk`, ErrUlasilamadi},
	} {
		m.durum.Store(int32(d.durum))
		m.govde.Store(d.govde)
		if _, err := oku(context.Background()); !errors.Is(err, d.hata) {
			t.Errorf("HTTP %d %q: %v; beklenen %v", d.durum, d.govde, err, d.hata)
		}
	}
	// Bilet hatalari.
	for _, d := range []struct {
		kod  string
		hata error
	}{{protokol.HataMasaYok, ErrMerkezDesteklemiyor}, {protokol.HataMasaKapali, ErrAjanMasaKapali}, {protokol.HataMasaIzinYok, ErrMasaIzinYok}, {protokol.HataCevrimdisi, ErrUlasilamadi}} {
		k := &sahteBiletKaynagi{hata: &masavekil.BiletHatasi{Kod: d.kod}}
		if _, err := AyarOkuyucu(YeniBiletOnbellegi(k.al), nil)(context.Background()); !errors.Is(err, d.hata) {
			t.Errorf("bilet %s: %v; beklenen %v", d.kod, err, d.hata)
		}
	}
	// Ulasilamayan merkez.
	k3 := &sahteBiletKaynagi{merkez: "http://127.0.0.1:1/pwa/ajan"}
	if _, err := AyarOkuyucu(YeniBiletOnbellegi(k3.al), nil)(context.Background()); !errors.Is(err, ErrUlasilamadi) {
		t.Errorf("kapali port: %v", err)
	}
}

func TestDosyaKayitci(t *testing.T) {
	k := DosyaKayitci{Yol: filepath.Join(t.TempDir(), "alt", "ayar.json")}
	if r, err := k.Oku(); err != nil || r != (Kayit{}) {
		t.Fatalf("dosya yok: %+v %v", r, err)
	}
	r := Kayit{YerelDuraklat: true, Ajan: "aj_000000000001", Destek: "var", Konsol: &MerkezAyari{Dinleme: false, Hassasiyet: 3}, Zaman: time.Date(2026, 11, 30, 1, 2, 3, 0, time.UTC)}
	if err := k.Yaz(r); err != nil {
		t.Fatal(err)
	}
	g, err := k.Oku()
	if err != nil || g.YerelDuraklat != r.YerelDuraklat || g.Ajan != r.Ajan || g.Destek != "var" || *g.Konsol != *r.Konsol || !g.Zaman.Equal(r.Zaman) {
		t.Fatalf("gidis-donus: %+v %v", g, err)
	}
}

func TestBetikVePolitika(t *testing.T) {
	for _, parca := range []string{BolgeSecicisi, "masa_bolge", "window.top !== window", "data-masa-tiklanir", "devicePixelRatio", "MutationObserver"} {
		if !strings.Contains(BolgeBetigi, parca) {
			t.Errorf("bolge betigi %q icermeli", parca)
		}
	}
	for _, parca := range []string{"default-src 'self'", "connect-src 'self'", "wss://api.elevenlabs.io", "frame-src 'none'", "'wasm-unsafe-eval'", "worker-src 'self' blob:"} {
		if !strings.Contains(IcerikPolitikasi, parca) {
			t.Errorf("icerik politikasi %q icermeli", parca)
		}
	}
	if strings.Contains(IcerikPolitikasi, "http:") || strings.Contains(IcerikPolitikasi, " ws:") || strings.Contains(IcerikPolitikasi, "127.0.0.1") {
		t.Error("politika baska yerel portlara izin vermemeli")
	}
}
