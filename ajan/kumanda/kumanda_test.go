package kumanda

import (
	"bytes"
	"context"
	"crypto/sha256"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"errors"
	"image/png"
	"io"
	"log"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/ubden/maestro/protokol"
)

type sinama struct {
	t      *testing.T
	s      *Sahte
	k      *Kumanda
	gunluk *bytes.Buffer
	mu     sync.Mutex
	durum  []Durum
}

func yeni(t *testing.T) *sinama {
	t.Helper()
	sn := &sinama{t: t, s: YeniSahte(), gunluk: &bytes.Buffer{}}
	sn.k = Yeni(Ayar{
		Arka: sn.s, Gunluk: log.New(sn.gunluk, "", 0), KilitBekleme: 100 * time.Millisecond,
		Durum: func(d Durum) { sn.mu.Lock(); sn.durum = append(sn.durum, d); sn.mu.Unlock() },
		Uyu: func(ctx context.Context, d time.Duration) error {
			if d > 0 {
				time.Sleep(min(d, 2*time.Millisecond))
			}
			return ctx.Err()
		},
	})
	t.Cleanup(sn.k.Kapat)
	return sn
}

type cagriSonucu struct {
	kod   int
	hata  string
	sonuc any
	err   string
}

func (sn *sinama) calistir(tur string, arg any) cagriSonucu {
	sn.t.Helper()
	ham, err := json.Marshal(arg)
	if err != nil {
		sn.t.Fatal(err)
	}
	var b strings.Builder
	var mu sync.Mutex
	kod, h, sonuc := sn.k.Gorevler()[tur](context.Background(), ham, func(akis, veri string) {
		mu.Lock()
		defer mu.Unlock()
		if akis == protokol.AkisErr {
			b.WriteString(veri)
		}
	})
	return cagriSonucu{kod, h, sonuc, b.String()}
}

func coz[T any](t *testing.T, v any) T {
	t.Helper()
	var x T
	ham, err := json.Marshal(v)
	if err != nil {
		t.Fatal(err)
	}
	if err := json.Unmarshal(ham, &x); err != nil {
		t.Fatalf("%s: %v", ham, err)
	}
	return x
}

func ip(v int) *int { return &v }

func (sn *sinama) kayitVar(parca string) bool {
	for _, k := range sn.s.Kayitlar() {
		if strings.Contains(k, parca) {
			return true
		}
	}
	return false
}

func (sn *sinama) kayitlar(onek string) []string {
	var l []string
	for _, k := range sn.s.Kayitlar() {
		if strings.HasPrefix(k, onek) {
			l = append(l, k)
		}
	}
	return l
}

// --- ekran_goruntusu ---

func TestEkranGoruntusuBolgeVePikseller(t *testing.T) {
	sn := yeni(t)
	r := sn.calistir(protokol.TurEkranGoruntusu, protokol.EkranArg{Alan: protokol.AlanBolge, Bolge: &protokol.Dikdortgen{Sol: -10, Ust: 5, Genislik: 20, Yukseklik: 12}})
	if r.kod != 0 {
		t.Fatalf("%+v", r)
	}
	s := coz[protokol.EkranSonuc](t, r.sonuc)
	if !s.SatirIci || s.Genislik != 20 || s.Yukseklik != 12 || s.Olcek != 1 || s.Bicim != protokol.BicimPNG || s.Monitor != 1 {
		t.Fatalf("sonuç: %+v", s)
	}
	veri, _ := base64.StdEncoding.DecodeString(s.Veri)
	if int64(len(veri)) != s.Boyut || hexOzet(veri) != s.Sha256 {
		t.Fatal("boyut ya da özet tutmuyor")
	}
	img, err := png.Decode(bytes.NewReader(veri))
	if err != nil {
		t.Fatal(err)
	}
	for _, n := range [][2]int{{0, 0}, {19, 11}, {10, 3}} {
		bek := SentetikPiksel(-10+n[0], 5+n[1])
		r, g, b, a := img.At(n[0], n[1]).RGBA()
		if byte(r>>8) != bek[2] || byte(g>>8) != bek[1] || byte(b>>8) != bek[0] || a>>8 != 255 {
			t.Errorf("piksel %v: %d %d %d, beklenen BGRA %v", n, r>>8, g>>8, b>>8, bek)
		}
	}
	if len(s.Monitorler) != 2 || s.SanalEkran != (protokol.Dikdortgen{Sol: -1920, Ust: 0, Genislik: 4480, Yukseklik: 1440}) || s.OnPlan == nil || s.OnPlan.Tutamac != "0x1001" {
		t.Fatalf("üst veri: %+v", s)
	}
	if d := sn.k.Durumu(); d.SonEkran.IsZero() || !strings.Contains(d.EkranAlani, "bölge") || d.Kullaniyor {
		t.Errorf("tepsi durumu: %+v", d)
	}
}

func hexOzet(b []byte) string {
	t := sha256.Sum256(b)
	return hex.EncodeToString(t[:])
}

func TestEkranGoruntusuOlcekMonitorPencereVeYukleme(t *testing.T) {
	sn := yeni(t)
	r := sn.calistir(protokol.TurEkranGoruntusu, protokol.EkranArg{Monitor: 1, Olcek: 0.1})
	s := coz[protokol.EkranSonuc](t, r.sonuc)
	if r.kod != 0 || s.Bolge != (protokol.Dikdortgen{Sol: -1920, Ust: 0, Genislik: 1920, Yukseklik: 1080}) || s.Genislik != 192 || s.Yukseklik != 108 {
		t.Fatalf("monitör 1 ölçek 0.1: %+v %+v", r, s)
	}
	if n := s.GoruntudenSanala(0, 0); n != (protokol.Nokta{X: -1915, Y: 5}) {
		t.Errorf("koordinat çevirimi: %v", n)
	}
	r = sn.calistir(protokol.TurEkranGoruntusu, protokol.EkranArg{Alan: protokol.AlanPencere, EnBuyuk: 600, Bicim: "jpeg", Kalite: 60})
	s = coz[protokol.EkranSonuc](t, r.sonuc)
	if r.kod != 0 || s.Bolge != (protokol.Dikdortgen{Sol: 200, Ust: 150, Genislik: 1200, Yukseklik: 800}) || s.Genislik != 600 || s.Yukseklik != 400 || s.Bicim != protokol.BicimJPEG {
		t.Fatalf("ön plan penceresi: %+v", s)
	}
	// Buyuk goruntu: adres yoksa goruntu_buyuk; adres varsa PUT ile yuklenir.
	r = sn.calistir(protokol.TurEkranGoruntusu, protokol.EkranArg{SatirIciSiniri: 1000})
	if r.kod != -1 || r.hata != protokol.HataGoruntuBuyuk {
		t.Fatalf("büyük görüntü: %+v", r)
	}
	var gelen []byte
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, q *http.Request) {
		if q.Method != http.MethodPut {
			w.WriteHeader(405)
			return
		}
		gelen, _ = io.ReadAll(q.Body)
		w.Header().Set("ETag", `"x"`)
	}))
	defer srv.Close()
	r = sn.calistir(protokol.TurEkranGoruntusu, protokol.EkranArg{Monitor: 2, Olcek: 0.25, URL: srv.URL + "/kova/anahtar", SatirIciSiniri: 1000})
	s = coz[protokol.EkranSonuc](t, r.sonuc)
	if r.kod != 0 || !s.Yuklendi || s.SatirIci || s.Veri != "" || hexOzet(gelen) != s.Sha256 || int64(len(gelen)) != s.Boyut {
		t.Fatalf("yükleme: %+v (gelen %d bayt)", s, len(gelen))
	}
	for _, d := range []struct {
		a   protokol.EkranArg
		kod string
	}{
		{protokol.EkranArg{Monitor: 3}, protokol.HataMonitorYok},
		{protokol.EkranArg{Olcek: 2}, protokol.HataGecersizArg},
		{protokol.EkranArg{Alan: "x"}, protokol.HataGecersizArg},
		{protokol.EkranArg{Bicim: "bmp", Olcek: 0.01}, protokol.HataGecersizArg},
	} {
		if r := sn.calistir(protokol.TurEkranGoruntusu, d.a); r.hata != d.kod || r.err == "" {
			t.Errorf("%+v → %+v", d.a, r)
		}
	}
	sn.s.Kilitli = true
	if r := sn.calistir(protokol.TurEkranGoruntusu, protokol.EkranArg{}); r.hata != protokol.HataOturumKilitli || !strings.Contains(r.err, "kilit") {
		t.Fatalf("kilitli: %+v", r)
	}
	if sn.kayitVar("ekran yakala") && len(sn.kayitlar("ekran yakala")) != 5 {
		t.Errorf("kilitliyken yakalanmamalı: %v", sn.kayitlar("ekran yakala"))
	}
}

// --- pencereler / pencere ---

func TestPencerelerVePencereIslemleri(t *testing.T) {
	sn := yeni(t)
	s := coz[protokol.PencerelerSonuc](t, sn.calistir(protokol.TurPencereler, nil).sonuc)
	if len(s.Pencereler) != 3 || s.OnPlan != "0x1001" || len(s.Monitorler) != 2 {
		t.Fatalf("uygulama pencereleri: %+v", s)
	}
	if s := coz[protokol.PencerelerSonuc](t, sn.calistir(protokol.TurPencereler, protokol.PencerelerArg{Hepsi: true}).sonuc); len(s.Pencereler) != 4 {
		t.Fatalf("hepsi: %d", len(s.Pencereler))
	}
	r := sn.calistir(protokol.TurPencere, protokol.PencereArg{PencereSecici: protokol.PencereSecici{Baslik: "GEZGİN"}, Islem: protokol.PencereOdakla})
	ps := coz[protokol.PencereSonuc](t, r.sonuc)
	if r.kod != 0 || ps.OnPlan == nil || ps.OnPlan.Tutamac != "0x2002" || !sn.kayitVar("pencere odakla 0x2002") {
		t.Fatalf("odakla: %+v %+v", r, ps)
	}
	// Not Defteri (monitor 2) sonraki monitore (1, solda): calisma alani oranli.
	r = sn.calistir(protokol.TurPencere, protokol.PencereArg{PencereSecici: protokol.PencereSecici{Surec: "notepad"}, Islem: protokol.PencereSonrakiMonitor})
	ps = coz[protokol.PencereSonuc](t, r.sonuc)
	if r.kod != 0 || ps.Pencere == nil || ps.Pencere.Monitor != 1 || ps.Pencere.Bolge.Sol < -1920 || ps.Pencere.Bolge.Sag() > 0 {
		t.Fatalf("sonraki monitör: %+v %+v", r, ps.Pencere)
	}
	r = sn.calistir(protokol.TurPencere, protokol.PencereArg{PencereSecici: protokol.PencereSecici{Surec: "notepad"}, Islem: protokol.PencereYaslaSag})
	ps = coz[protokol.PencereSonuc](t, r.sonuc)
	if r.kod != 0 || ps.Pencere.Bolge != (protokol.Dikdortgen{Sol: -960, Ust: 0, Genislik: 960, Yukseklik: 1040}) {
		t.Fatalf("sağa yasla: %+v", ps.Pencere)
	}
	x, y := 10, 20
	r = sn.calistir(protokol.TurPencere, protokol.PencereArg{PencereSecici: protokol.PencereSecici{Tutamac: "0x1001"}, Islem: protokol.PencereTasi, X: &x, Y: &y, Genislik: 640})
	if ps := coz[protokol.PencereSonuc](t, r.sonuc); r.kod != 0 || ps.Pencere.Bolge != (protokol.Dikdortgen{Sol: 10, Ust: 20, Genislik: 640, Yukseklik: 1040}) {
		t.Fatalf("taşı: %+v", ps.Pencere)
	}
	for _, d := range []struct {
		a   protokol.PencereArg
		kod string
	}{
		{protokol.PencereArg{PencereSecici: protokol.PencereSecici{Surec: "cmd"}, Islem: protokol.PencereKucult}, protokol.HataYukseltilmis},
		{protokol.PencereArg{PencereSecici: protokol.PencereSecici{Tutamac: "0x4004"}, Islem: protokol.PencereKapat}, protokol.HataKabukPenceresi},
		{protokol.PencereArg{PencereSecici: protokol.PencereSecici{Surec: "word"}, Islem: protokol.PencereKapat}, protokol.HataPencereYok},
		{protokol.PencereArg{Islem: "uc"}, protokol.HataGecersizArg},
		{protokol.PencereArg{Islem: protokol.PencereTasi}, protokol.HataGecersizArg},
		{protokol.PencereArg{Islem: protokol.PencereMonitor, Monitor: 9}, protokol.HataMonitorYok},
	} {
		if r := sn.calistir(protokol.TurPencere, d.a); r.hata != d.kod {
			t.Errorf("%+v → %+v", d.a, r)
		}
	}
	// Iki Not Defteri: cok_pencere ve adaylar.
	sn.s.mu.Lock()
	sn.s.PencereListe = append(sn.s.PencereListe, protokol.PencereBilgisi{Tutamac: "0x5005", Baslik: "Liste - Not Defteri", Surec: "notepad.exe", Uygulama: true})
	for i := range sn.s.PencereListe {
		sn.s.PencereListe[i].OnPlan = false
	}
	sn.s.mu.Unlock()
	r = sn.calistir(protokol.TurPencere, protokol.PencereArg{PencereSecici: protokol.PencereSecici{Surec: "notepad"}, Islem: protokol.PencereKapat})
	if ps := coz[protokol.PencereSonuc](t, r.sonuc); r.hata != protokol.HataCokPencere || len(ps.Adaylar) != 2 {
		t.Fatalf("çok pencere: %+v", r)
	}
	r = sn.calistir(protokol.TurPencere, protokol.PencereArg{PencereSecici: protokol.PencereSecici{Tutamac: "0x5005"}, Islem: protokol.PencereKapat})
	if r.kod != 0 || !sn.kayitVar("pencere kapat 0x5005") {
		t.Fatalf("kapat: %+v", r)
	}
}

// --- fare ---

func TestFareTiklamaSuruklemeTekerlek(t *testing.T) {
	sn := yeni(t)
	r := sn.calistir(protokol.TurFare, protokol.FareArg{Islem: protokol.FareTikla, X: ip(300), Y: ip(-5)})
	fs := coz[protokol.FareSonuc](t, r.sonuc)
	if r.kod != 0 || fs.Konum != (protokol.Nokta{X: 300, Y: 0}) || fs.Pencere != nil {
		t.Fatalf("tıkla (y kırpılır): %+v %+v", r, fs)
	}
	if l := sn.kayitlar("fare b"); strings.Join(l, ";") != "fare bas sol;fare birak sol" {
		t.Fatalf("düğmeler: %v", l)
	}
	sn.s.Temizle()
	r = sn.calistir(protokol.TurFare, protokol.FareArg{Islem: protokol.FareCift, X: ip(250), Y: ip(200)})
	if fs := coz[protokol.FareSonuc](t, r.sonuc); r.kod != 0 || len(sn.kayitlar("fare bas sol")) != 2 || fs.Pencere == nil || fs.Pencere.Tutamac != "0x1001" {
		t.Fatalf("çift tık: %+v %v", r, sn.s.Kayitlar())
	}
	sn.s.Temizle()
	r = sn.calistir(protokol.TurFare, protokol.FareArg{Islem: protokol.FareSag})
	if r.kod != 0 || strings.Join(sn.kayitlar("fare b"), ";") != "fare bas sag;fare birak sag" || len(sn.kayitlar("fare tasi")) != 0 {
		t.Fatalf("yerinde sağ tık: %v", sn.s.Kayitlar())
	}
	sn.s.Temizle()
	r = sn.calistir(protokol.TurFare, protokol.FareArg{Islem: protokol.FareTekerlek, Dikey: -13, Yatay: 2})
	if r.kod != 0 || strings.Join(sn.kayitlar("fare tekerlek"), ";") != "fare tekerlek -1200,240;fare tekerlek -360,0" {
		t.Fatalf("tekerlek: %v", sn.s.Kayitlar())
	}
	sn.s.Temizle()
	r = sn.calistir(protokol.TurFare, protokol.FareArg{Islem: protokol.FareSurukle, X: ip(-1000), Y: ip(100), HedefX: ip(-200), HedefY: ip(500), SureMs: 200})
	k := sn.s.Kayitlar()
	if r.kod != 0 || k[len(k)-1] != "fare birak sol" || coz[protokol.FareSonuc](t, r.sonuc).Konum != (protokol.Nokta{X: -200, Y: 500}) {
		t.Fatalf("sürükle: %+v son %v", r, k[len(k)-3:])
	}
	basSira := -1
	for i, x := range k {
		if x == "fare bas sol" {
			basSira = i
		}
	}
	if basSira < 0 || k[basSira-1] != "fare tasi -1000,100" || len(k)-basSira < 15 {
		t.Fatalf("sürükleme başlangıçta basmalı ve ara noktalarla gitmeli: %d olay, bas %d", len(k), basSira)
	}
	// bas ve birak ayri gorevlerde (basili tutma).
	sn.s.Temizle()
	if r := sn.calistir(protokol.TurFare, protokol.FareArg{Islem: protokol.FareBas}); r.kod != 0 || !strings.Contains(coz[protokol.FareSonuc](t, r.sonuc).Not, "basılı") {
		t.Fatalf("bas: %+v", r)
	}
	if r := sn.calistir(protokol.TurFare, protokol.FareArg{Islem: protokol.FareBirak}); r.kod != 0 || strings.Join(sn.kayitlar("fare b"), ";") != "fare bas sol;fare birak sol" {
		t.Fatalf("bırak: %v", sn.s.Kayitlar())
	}
	for _, d := range []struct {
		a   protokol.FareArg
		kod string
	}{
		{protokol.FareArg{Islem: "zipla"}, protokol.HataGecersizArg},
		{protokol.FareArg{Islem: protokol.FareTikla, Sayi: 4}, protokol.HataSinirAsildi},
		{protokol.FareArg{Islem: protokol.FareTekerlek, Dikey: 51}, protokol.HataSinirAsildi},
		{protokol.FareArg{Islem: protokol.FareSurukle, HedefX: ip(1), HedefY: ip(1), SureMs: 10001}, protokol.HataSinirAsildi},
		{protokol.FareArg{Islem: protokol.FareSurukle}, protokol.HataGecersizArg},
		{protokol.FareArg{Islem: protokol.FareTasi}, protokol.HataGecersizArg},
		{protokol.FareArg{Islem: protokol.FareTikla, X: ip(1)}, protokol.HataGecersizArg},
		{protokol.FareArg{Islem: protokol.FareTikla, Dugme: "dörtlü"}, protokol.HataGecersizArg},
		{protokol.FareArg{Islem: protokol.FareTikla, KullaniciGirdisi: "boşver"}, protokol.HataGecersizArg},
	} {
		if r := sn.calistir(protokol.TurFare, d.a); r.hata != d.kod {
			t.Errorf("%+v → %+v", d.a, r)
		}
	}
}

func TestFareYukseltilmisPencereyeTiklamaz(t *testing.T) {
	sn := yeni(t)
	r := sn.calistir(protokol.TurFare, protokol.FareArg{Islem: protokol.FareTikla, X: ip(1600), Y: ip(1000)})
	if r.hata != protokol.HataYukseltilmis || !strings.Contains(r.err, "cmd.exe") || len(sn.kayitlar("fare bas")) != 0 {
		t.Fatalf("yükseltilmiş: %+v %v", r, sn.s.Kayitlar())
	}
	if sn.s.Kilitli = true; sn.calistir(protokol.TurFare, protokol.FareArg{Islem: protokol.FareTikla}).hata != protokol.HataOturumKilitli {
		t.Fatal("kilitli oturumda tıklandı")
	}
}

// TestFareImlecHedefeVarmadanTiklamaz: girdi "verildi" sayilip imlec yerinde
// kaldiysa hicbir dugmeye basilmaz; neden yonetici penceresiyse soylenir.
func TestFareImlecHedefeVarmadanTiklamaz(t *testing.T) {
	isler := []protokol.FareArg{
		{Islem: protokol.FareTikla, X: ip(300), Y: ip(200)}, {Islem: protokol.FareTasi, X: ip(300), Y: ip(200)},
		{Islem: protokol.FareTekerlek, X: ip(300), Y: ip(200), Dikey: 3}, {Islem: protokol.FareBas, X: ip(300), Y: ip(200)},
		{Islem: protokol.FareSurukle, X: ip(300), Y: ip(200), HedefX: ip(900), HedefY: ip(400)},
	}
	for _, yonetici := range []bool{false, true} {
		for _, a := range isler {
			sn := yeni(t)
			sn.s.ImlecDonuk = true
			beklenen, metin := protokol.HataIcHata, "gitmedi"
			if yonetici {
				for i := range sn.s.PencereListe {
					sn.s.PencereListe[i].Yukseltilmis = sn.s.PencereListe[i].OnPlan
				}
				beklenen, metin = protokol.HataYukseltilmis, "öndeki pencere"
			}
			r := sn.calistir(protokol.TurFare, a)
			if r.hata != beklenen || !strings.Contains(r.err, metin) || len(sn.kayitlar("fare b")) != 0 || len(sn.kayitlar("fare tekerlek")) != 0 {
				t.Errorf("%s (yönetici %v): %+v %v", a.Islem, yonetici, r, sn.kayitlar("fare b"))
			}
		}
	}
}

// TestFareImlecSonradanVarir: ilk tasima dusse de uzak hedefe yeniden gidilir;
// bu arada sahibi fareyi oynatirsa iptal kurali gecerlidir.
func TestFareImlecSonradanVarir(t *testing.T) {
	for _, sahibi := range []bool{false, true} {
		sn := yeni(t)
		sn.s.ImlecDonuk = true
		var say int
		sn.s.OlayKancasi = func(k string) {
			if !strings.HasPrefix(k, "fare tasi 2400,300") {
				return
			}
			if say++; say == 2 { // ilk tasimanin son denemesi de dustu
				sn.s.ImlecDonuk = false
				if sahibi {
					sn.s.KullaniciFare()
				}
			}
		}
		r := sn.calistir(protokol.TurFare, protokol.FareArg{Islem: protokol.FareTikla, X: ip(2400), Y: ip(300), KullaniciGirdisi: protokol.KullaniciIptal})
		if sahibi {
			if r.hata != protokol.HataKullaniciEtkin || len(sn.kayitlar("fare b")) != 0 {
				t.Errorf("sahibi araya girince durmalı: %+v %v", r, sn.kayitlar("fare b"))
			}
			continue
		}
		if fs := coz[protokol.FareSonuc](t, r.sonuc); r.kod != 0 || fs.Konum != (protokol.Nokta{X: 2400, Y: 300}) || len(sn.kayitlar("fare bas")) != 1 {
			t.Errorf("imleç yeniden taşınınca tıklamalı: %+v %+v", r, fs)
		}
	}
}

// TestFareSuruklemeSahibiKullanincaDurur: surukleme surerken gercek fare
// kipirdarsa is durur, basili dugme birakilir; tek tik ise surer, bildirilir.
func TestFareSuruklemeSahibiKullanincaDurur(t *testing.T) {
	sn := yeni(t)
	var say int
	sn.s.OlayKancasi = func(k string) {
		if strings.HasPrefix(k, "fare tasi") {
			if say++; say == 8 {
				sn.s.KullaniciFare()
			}
		}
	}
	r := sn.calistir(protokol.TurFare, protokol.FareArg{Islem: protokol.FareSurukle, X: ip(0), Y: ip(0), HedefX: ip(2000), HedefY: ip(1000), SureMs: 1000})
	fs := coz[protokol.FareSonuc](t, r.sonuc)
	k := sn.s.Kayitlar()
	if r.hata != protokol.HataKullaniciEtkin || fs.Kullanici == nil || !fs.Kullanici.Fare || k[len(k)-1] != "fare birak sol" {
		t.Fatalf("sürükleme durmalı: %+v %+v son %v", r, fs, k[len(k)-1])
	}
	if fs.Konum == (protokol.Nokta{X: 2000, Y: 1000}) {
		t.Fatal("hedefe varmamalıydı")
	}
	sn.s.OlayKancasi = func(k string) {
		if strings.HasPrefix(k, "fare tasi") {
			sn.s.KullaniciKlavye()
		}
	}
	r = sn.calistir(protokol.TurFare, protokol.FareArg{Islem: protokol.FareTikla, X: ip(5), Y: ip(5)})
	if fs := coz[protokol.FareSonuc](t, r.sonuc); r.kod != 0 || fs.Kullanici == nil || !fs.Kullanici.Klavye {
		t.Fatalf("tık sürmeli ve bildirmeli: %+v", r)
	}
	r = sn.calistir(protokol.TurFare, protokol.FareArg{Islem: protokol.FareTikla, X: ip(9), Y: ip(9), KullaniciGirdisi: protokol.KullaniciIptal})
	if r.hata != protokol.HataKullaniciEtkin {
		t.Fatalf("iptal kuralıyla tık durmalı: %+v", r)
	}
}

// --- klavye ---

func TestKlavyeYazTurkceVeMetinGizli(t *testing.T) {
	sn := yeni(t)
	metin := "Gizli Parola: İıŞşĞğÜüÖöÇç 😀\nsatır2\t!"
	r := sn.calistir(protokol.TurKlavye, protokol.KlavyeArg{Islem: protokol.KlavyeYaz, Metin: metin})
	if r.kod != 0 {
		t.Fatalf("%+v", r)
	}
	if got := Yazilan(sn.s.Kayitlar()); got != metin {
		t.Fatalf("yazılan %q, beklenen %q", got, metin)
	}
	ks := coz[protokol.KlavyeSonuc](t, r.sonuc)
	ham, _ := json.Marshal(r.sonuc)
	if ks.Karakter != len([]rune(metin)) || strings.Contains(string(ham), "Parola") || strings.Contains(sn.gunluk.String(), "Parola") || ks.Pencere == nil {
		t.Fatalf("sonuç/günlük metin içermemeli: %s\n%s", ham, sn.gunluk.String())
	}
	if !strings.Contains(sn.gunluk.String(), "metin gizli") {
		t.Errorf("günlük özeti: %s", sn.gunluk.String())
	}
	if l := sn.s.Basili(); len(l) != 0 {
		t.Fatalf("basılı kalan tuş: %v", l)
	}
	sn.mu.Lock()
	var gordu bool
	for _, d := range sn.durum {
		if d.Kullaniyor && d.Tur == protokol.TurKlavye && !strings.Contains(d.Ozet, "Parola") {
			gordu = true
		}
	}
	son := sn.durum[len(sn.durum)-1]
	sn.mu.Unlock()
	if !gordu || son.Kullaniyor || son.SonGirdi.IsZero() {
		t.Fatalf("tepsi 'kullanıyor' durumu: %+v", son)
	}
}

func TestKlavyeAkorYasakVeYukseltilmis(t *testing.T) {
	sn := yeni(t)
	r := sn.calistir(protokol.TurKlavye, protokol.KlavyeArg{Islem: protokol.KlavyeTus, Tuslar: []string{"ctrl", "shift", "esc"}})
	if r.kod != 0 || strings.Join(sn.kayitlar("klavye"), " ") != "klavye vkA2/1D↓ klavye vkA0/2A↓ klavye vk1B/01↓ klavye vk1B/01↑ klavye vkA0/2A↑ klavye vkA2/1D↑" {
		t.Fatalf("akor: %+v %v", r, sn.kayitlar("klavye"))
	}
	if ks := coz[protokol.KlavyeSonuc](t, r.sonuc); strings.Join(ks.Tuslar, "+") != "ctrl+shift+esc" || ks.OlaySayisi != 6 {
		t.Fatalf("sonuç: %+v", ks)
	}
	sn.s.Temizle()
	for _, d := range []struct {
		a   protokol.KlavyeArg
		kod string
	}{
		{protokol.KlavyeArg{Islem: protokol.KlavyeTus, Tuslar: []string{"win+l"}}, protokol.HataYasakKisayol},
		{protokol.KlavyeArg{Islem: protokol.KlavyeTus, Tuslar: []string{"ctrl", "alt", "del"}}, protokol.HataYasakKisayol},
		{protokol.KlavyeArg{Islem: protokol.KlavyeTus, Tuslar: []string{"ctrl", "uçan"}}, protokol.HataGecersizArg},
		{protokol.KlavyeArg{Islem: protokol.KlavyeTus, Tuslar: []string{"a"}, Tekrar: 51}, protokol.HataSinirAsildi},
		{protokol.KlavyeArg{Islem: protokol.KlavyeYaz}, protokol.HataGecersizArg},
		{protokol.KlavyeArg{Islem: protokol.KlavyeYaz, Metin: strings.Repeat("x", 2001)}, protokol.HataSinirAsildi},
		{protokol.KlavyeArg{Islem: protokol.KlavyeYaz, Metin: "x", GecikmeMs: 500}, protokol.HataSinirAsildi},
		{protokol.KlavyeArg{Islem: "bas"}, protokol.HataGecersizArg},
	} {
		if r := sn.calistir(protokol.TurKlavye, d.a); r.hata != d.kod {
			t.Errorf("%+v → %+v", d.a, r)
		}
	}
	if l := sn.kayitlar("klavye"); len(l) != 0 {
		t.Fatalf("reddedilen görevler tuş göndermemeli: %v", l)
	}
	// On plan yukseltilmis: hicbir tus gitmez.
	sn.calistir(protokol.TurPencere, protokol.PencereArg{PencereSecici: protokol.PencereSecici{Surec: "cmd"}, Islem: protokol.PencereOdakla})
	r = sn.calistir(protokol.TurKlavye, protokol.KlavyeArg{Islem: protokol.KlavyeYaz, Metin: "dir"})
	if r.hata != protokol.HataYukseltilmis || len(sn.kayitlar("klavye")) != 0 {
		t.Fatalf("yükseltilmiş ön plan: %+v", r)
	}
}

func TestKlavyeSahibiYazarsaVeOdakDegisirseDurur(t *testing.T) {
	sn := yeni(t)
	var n int
	sn.s.OlayKancasi = func(k string) {
		if strings.HasPrefix(k, "klavye U+") && strings.HasSuffix(k, "↓") {
			if n++; n == 3 {
				sn.s.KullaniciKlavye()
			}
		}
	}
	r := sn.calistir(protokol.TurKlavye, protokol.KlavyeArg{Islem: protokol.KlavyeYaz, Metin: "abcdefgh"})
	ks := coz[protokol.KlavyeSonuc](t, r.sonuc)
	if r.hata != protokol.HataKullaniciEtkin || ks.Karakter != 3 || ks.Kullanici == nil || !ks.Kullanici.Klavye {
		t.Fatalf("sahibi yazınca durmalı: %+v %+v", r, ks)
	}
	// Odak degisirse (baska pencere one gelirse) yazma durur.
	sn2 := yeni(t)
	var m int
	sn2.s.OlayKancasi = func(k string) {
		if strings.HasPrefix(k, "klavye U+") && strings.HasSuffix(k, "↓") {
			if m++; m == 2 {
				_, _ = sn2.s.Odakla("0x2002", false)
			}
		}
	}
	r = sn2.calistir(protokol.TurKlavye, protokol.KlavyeArg{Islem: protokol.KlavyeYaz, Metin: "parola"})
	if ks := coz[protokol.KlavyeSonuc](t, r.sonuc); r.hata != protokol.HataOdakDegisti || ks.Karakter != 2 {
		t.Fatalf("odak değişince durmalı: %+v %+v", r, ks)
	}
}

func TestKlavyeTakiliDegistirici(t *testing.T) {
	sn := yeni(t)
	sn.s.TusBas(0xA2, true) // ctrl basili (dis kaynak)
	r := sn.calistir(protokol.TurKlavye, protokol.KlavyeArg{Islem: protokol.KlavyeYaz, Metin: "a"})
	if r.hata != protokol.HataDegisticiBasili || !strings.Contains(r.err, "ctrl") || len(sn.kayitlar("klavye")) != 0 {
		t.Fatalf("takılı ctrl: %+v", r)
	}
	r = sn.calistir(protokol.TurKlavye, protokol.KlavyeArg{Islem: protokol.KlavyeYaz, Metin: "a", TakilanlariBirak: true})
	if ks := coz[protokol.KlavyeSonuc](t, r.sonuc); r.kod != 0 || strings.Join(ks.Birakilan, ",") != "ctrl" || sn.kayitlar("klavye")[0] != "klavye vkA2/1D↑" {
		t.Fatalf("takılanları bırak: %+v %v", r, sn.kayitlar("klavye"))
	}
}

// TestGirdiKilidiIcIceGirmez: ayni oturumda iki girdi gorevi ic ice girmez.
func TestGirdiKilidiIcIceGirmez(t *testing.T) {
	sn := yeni(t)
	sn.k.sem <- struct{}{}
	r := sn.calistir(protokol.TurKlavye, protokol.KlavyeArg{Islem: protokol.KlavyeTus, Tuslar: []string{"a"}})
	if r.hata != protokol.HataGirdiMesgul {
		t.Fatalf("meşgul: %+v", r)
	}
	<-sn.k.sem
	// Es zamanli surukleme ve yazma: olaylari karismaz.
	var wg sync.WaitGroup
	wg.Add(2)
	go func() {
		defer wg.Done()
		sn.calistir(protokol.TurFare, protokol.FareArg{Islem: protokol.FareSurukle, X: ip(0), Y: ip(0), HedefX: ip(500), HedefY: ip(0), SureMs: 100})
	}()
	go func() {
		defer wg.Done()
		sn.calistir(protokol.TurKlavye, protokol.KlavyeArg{Islem: protokol.KlavyeYaz, Metin: "xyz"})
	}()
	wg.Wait()
	k := sn.s.Kayitlar()
	ic := false
	basli := false
	for _, x := range k {
		switch {
		case x == "fare bas sol":
			basli = true
		case x == "fare birak sol":
			basli = false
		case strings.HasPrefix(x, "klavye") && basli:
			ic = true
		}
	}
	if ic {
		t.Fatalf("klavye olayı sürüklemenin içine girdi: %v", k)
	}
}

// --- kisayol ---

// TestMasaAcKisayolu (0.7.22): panel "Ana PC'ye geç" dendiginde masa penceresi kapaliysa masa_ac
// kisayolunu yollar; kumanda Ayar.MasaAc'i cagirir, girdi uretmez. Kanca yoksa (masa kipi bu oturumda yok) desteklenmiyor.
func TestMasaAcKisayolu(t *testing.T) {
	sn := yeni(t)
	r := sn.calistir(protokol.TurKisayol, protokol.KisayolArg{Ad: protokol.KisayolMasaAc})
	if r.hata != protokol.HataDesteklenmiyor {
		t.Fatalf("kanca yokken: %+v", r)
	}
	acildi := 0
	sn.k.a.MasaAc = func() error { acildi++; return nil }
	r = sn.calistir(protokol.TurKisayol, protokol.KisayolArg{Ad: protokol.KisayolMasaAc})
	s := coz[protokol.KisayolSonuc](t, r.sonuc)
	if r.kod != 0 || acildi != 1 || s.Not == "" || len(sn.kayitlar("klavye")) != 0 {
		t.Fatalf("masa_ac: %+v %+v açıldı=%d klavye=%v", r, s, acildi, sn.kayitlar("klavye"))
	}
	sn.k.a.MasaAc = func() error { return errors.New("denetleyici yok") }
	if r = sn.calistir(protokol.TurKisayol, protokol.KisayolArg{Ad: protokol.KisayolMasaAc}); r.hata != protokol.HataIcHata {
		t.Fatalf("kanca hatası: %+v", r)
	}
}

func TestKisayollar(t *testing.T) {
	sn := yeni(t)
	ks := func(a protokol.KisayolArg) (cagriSonucu, protokol.KisayolSonuc) {
		r := sn.calistir(protokol.TurKisayol, a)
		return r, coz[protokol.KisayolSonuc](t, r.sonuc)
	}
	r, s := ks(protokol.KisayolArg{Ad: protokol.KisayolMasaustuGoster})
	if r.kod != 0 || s.Yontem != protokol.YontemAPI || !sn.kayitVar("kabuk masaustu") || len(sn.kayitlar("klavye")) != 0 {
		t.Fatalf("masaüstü (API): %+v %+v", r, s)
	}
	sn.s.MasaustuYok = true
	r, s = ks(protokol.KisayolArg{Ad: protokol.KisayolMasaustuGoster})
	if r.kod != 0 || s.Yontem != protokol.YontemKisayol || strings.Join(sn.kayitlar("klavye"), " ") != "klavye vk5B/5Be↓ klavye vk44/20↓ klavye vk44/20↑ klavye vk5B/5Be↑" {
		t.Fatalf("masaüstü (Win+D yedeği): %+v %v", s, sn.kayitlar("klavye"))
	}
	sn.s.Temizle()
	if r, s := ks(protokol.KisayolArg{Ad: protokol.KisayolGorevGorunumu}); r.kod != 0 || s.Yontem != protokol.YontemKisayol || len(sn.kayitlar("klavye vk09/0F↓")) != 1 {
		t.Fatalf("görev görünümü: %+v", s)
	}
	r, s = ks(protokol.KisayolArg{Ad: protokol.KisayolUygulamaDegistir})
	if r.kod != 0 || s.Yontem != protokol.YontemAPI || s.OnPlan == nil || s.OnPlan.Tutamac != "0x2002" {
		t.Fatalf("uygulama değiştir: %+v %+v", r, s.OnPlan)
	}
	if r, s = ks(protokol.KisayolArg{Ad: protokol.KisayolUygulamaDegistir, Yon: "onceki"}); r.kod != 0 || s.OnPlan.Tutamac != "0x3003" {
		t.Fatalf("önceki: %+v", s.OnPlan)
	}
	sn.calistir(protokol.TurPencere, protokol.PencereArg{PencereSecici: protokol.PencereSecici{Surec: "notepad"}, Islem: protokol.PencereOdakla})
	sn.s.Temizle()
	if r, s = ks(protokol.KisayolArg{Ad: protokol.KisayolMedyaOynatDuraklat}); r.kod != 0 || s.Yontem != protokol.YontemTus || strings.Join(sn.kayitlar("klavye"), " ") != "klavye vkB3/22e↓ klavye vkB3/22e↑" {
		t.Fatalf("medya: %v", sn.kayitlar("klavye"))
	}
	if _, s = ks(protokol.KisayolArg{Ad: protokol.KisayolSesAc}); *s.Ses != (protokol.SesDurumu{Seviye: 50}) {
		t.Fatalf("ses aç: %+v", s.Ses)
	}
	if _, s = ks(protokol.KisayolArg{Ad: protokol.KisayolSesKis, Deger: ip(15)}); s.Ses.Seviye != 35 {
		t.Fatalf("ses kıs 15: %+v", s.Ses)
	}
	if _, s = ks(protokol.KisayolArg{Ad: protokol.KisayolSesSessiz}); !s.Ses.Sessiz {
		t.Fatalf("sessiz: %+v", s.Ses)
	}
	if _, s = ks(protokol.KisayolArg{Ad: protokol.KisayolSesAc}); s.Ses.Sessiz || s.Ses.Seviye != 45 {
		t.Fatalf("ses aç sessizi kaldırmalı: %+v", s.Ses)
	}
	if _, s = ks(protokol.KisayolArg{Ad: protokol.KisayolSesAyarla, Deger: ip(30)}); s.Ses.Seviye != 30 {
		t.Fatalf("ses ayarla: %+v", s.Ses)
	}
	if r, _ = ks(protokol.KisayolArg{Ad: protokol.KisayolSesAyarla}); r.hata != protokol.HataGecersizArg {
		t.Fatalf("değersiz ses ayarla: %+v", r)
	}
	// Kilitliyken ses okunur ve ayarlanir; masaustune dokunanlar reddedilir.
	sn.s.Kilitli = true
	if r, s = ks(protokol.KisayolArg{Ad: protokol.KisayolSesDurum}); r.kod != 0 || s.Ses.Seviye != 30 {
		t.Fatalf("kilitliyken ses durumu: %+v", r)
	}
	if r, _ = ks(protokol.KisayolArg{Ad: protokol.KisayolSesAyarla, Deger: ip(30)}); r.kod != 0 {
		t.Fatalf("kilitliyken ses ayarla: %+v", r)
	}
	for _, ad := range []string{protokol.KisayolMasaustuGoster, protokol.KisayolMedyaSonraki, protokol.KisayolPanoOku, protokol.KisayolUygulamaAc} {
		if r, _ = ks(protokol.KisayolArg{Ad: ad, Hedef: "notepad"}); r.hata != protokol.HataOturumKilitli {
			t.Errorf("kilitliyken %s: %+v", ad, r)
		}
	}
	sn.s.Kilitli = false
	// Ses arayuzu yoksa ses tuslarina duser.
	sn.s.SesYok = true
	sn.s.Temizle()
	if r, s = ks(protokol.KisayolArg{Ad: protokol.KisayolSesKis}); r.kod != 0 || s.Yontem != protokol.YontemTus || len(sn.kayitlar("klavye vkAE/2Ee↓")) != 5 {
		t.Fatalf("ses tuşu yedeği: %+v %v", s, sn.kayitlar("klavye"))
	}
	if r, _ = ks(protokol.KisayolArg{Ad: protokol.KisayolSesAyarla, Deger: ip(10)}); r.hata != protokol.HataIcHata && r.hata != protokol.HataDesteklenmiyor {
		t.Fatalf("API'siz ses ayarla: %+v", r)
	}
	gizli := "kopyalanan gizli değer 🔑"
	if r, s = ks(protokol.KisayolArg{Ad: protokol.KisayolPanoYaz, Metin: gizli}); r.kod != 0 || s.Uzunluk != len([]rune(gizli)) || s.Pano != nil {
		t.Fatalf("pano yaz: %+v", s)
	}
	if r, s = ks(protokol.KisayolArg{Ad: protokol.KisayolPanoOku}); r.kod != 0 || s.Pano == nil || *s.Pano != gizli {
		t.Fatalf("pano oku: %+v", s)
	}
	if strings.Contains(sn.gunluk.String(), "gizli değer") {
		t.Fatal("pano içeriği günlüğe yazılmamalı")
	}
	if r, s = ks(protokol.KisayolArg{Ad: protokol.KisayolUygulamaAc, Hedef: "notepad"}); r.kod != 0 || s.PID != 4242 || s.OnPlan == nil || s.OnPlan.PID != 4242 {
		t.Fatalf("uygulama aç: %+v", s)
	}
	if r, s = ks(protokol.KisayolArg{Ad: protokol.KisayolTamEkran}); r.kod != 0 || !sn.kayitVar("buyut") {
		t.Fatalf("tam ekran: %+v", r)
	}
	if r, _ = ks(protokol.KisayolArg{Ad: protokol.KisayolEkranKapat}); r.kod != 0 || !sn.kayitVar("ekran kapat") {
		t.Fatalf("ekran kapat: %+v", r)
	}
	if r, s = ks(protokol.KisayolArg{Ad: protokol.KisayolParlaklik}); r.kod != 0 || *s.Parlaklik != 70 {
		t.Fatalf("parlaklık oku: %+v", s)
	}
	sn.s.ParlaklikYok = true
	if r, _ = ks(protokol.KisayolArg{Ad: protokol.KisayolParlaklik, Deger: ip(50)}); r.hata != protokol.HataDesteklenmiyor {
		t.Fatalf("parlaklık yok: %+v", r)
	}
	// On plandaki yukseltilmis pencere kapatilamaz; Alt+F4 yedegi YOK.
	sn.calistir(protokol.TurPencere, protokol.PencereArg{PencereSecici: protokol.PencereSecici{Surec: "cmd"}, Islem: protokol.PencereOdakla})
	sn.s.Temizle()
	if r, _ = ks(protokol.KisayolArg{Ad: protokol.KisayolPencereKapat}); r.hata != protokol.HataYukseltilmis || len(sn.kayitlar("klavye")) != 0 {
		t.Fatalf("yükseltilmiş pencere kapat: %+v %v", r, sn.kayitlar("klavye"))
	}
	if r, _ = ks(protokol.KisayolArg{Ad: protokol.KisayolMedyaSonraki}); r.hata != protokol.HataYukseltilmis {
		t.Fatalf("yükseltilmiş ön planda medya tuşu: %+v", r)
	}
	if r, _ = ks(protokol.KisayolArg{Ad: "uc"}); r.hata != protokol.HataGecersizArg {
		t.Fatalf("bilinmeyen: %+v", r)
	}
}
