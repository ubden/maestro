package merkez

import (
	"bufio"
	"bytes"
	"context"
	"encoding/json"
	"io"
	"log"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/coder/websocket"

	"github.com/ubden/maestro/protokol"
)

// saat, sinamada elle ilerletilen saattir.
type saat struct {
	mu sync.Mutex
	t  time.Time
}

func (s *saat) simdi() time.Time {
	s.mu.Lock()
	defer s.mu.Unlock()
	return s.t
}

func (s *saat) ilerlet(d time.Duration) {
	s.mu.Lock()
	s.t = s.t.Add(d)
	s.mu.Unlock()
}

func yeniSaat() *saat { return &saat{t: time.Date(2026, 11, 29, 12, 0, 0, 0, time.UTC)} }

func sinamaMerkezi(t *testing.T, degistir ...func(*Ayar)) *Merkez {
	t.Helper()
	ayar := Ayar{VeriDizini: t.TempDir(), Surum: "sinama", Gunluk: log.New(io.Discard, "", 0), IstemciIPBasligi: VarsayilanIstemciIPBasligi}
	for _, d := range degistir {
		d(&ayar)
	}
	m, err := Yeni(ayar)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(m.Kapat)
	return m
}

// istekYap, isleyiciyi dogrudan cagirir. uzak bos ise geri dongu adresi kullanilir.
func istekYap(m *Merkez, yontem, yol string, govde any, basliklar map[string]string, uzak string) *httptest.ResponseRecorder {
	var okuyucu io.Reader
	if govde != nil {
		ham, _ := json.Marshal(govde)
		okuyucu = bytes.NewReader(ham)
	}
	r := httptest.NewRequest(yontem, yol, okuyucu)
	if uzak == "" {
		uzak = "127.0.0.1:40000"
	}
	r.RemoteAddr = uzak
	for k, v := range basliklar {
		r.Header.Set(k, v)
	}
	w := httptest.NewRecorder()
	m.Isleyici().ServeHTTP(w, r)
	return w
}

func (m *Merkez) yerelBaslik() map[string]string {
	return map[string]string{protokol.BaslikYerel: m.yerelAnahtar}
}

func hataKodu(t *testing.T, w *httptest.ResponseRecorder) string {
	t.Helper()
	var hy protokol.HataYaniti
	if err := json.Unmarshal(w.Body.Bytes(), &hy); err != nil {
		t.Fatalf("hata govdesi JSON degil: %q", w.Body.String())
	}
	return hy.Hata
}

// kaydet, kod uretip bir ajan kaydeder.
func kaydet(t *testing.T, m *Merkez, kodAdi, istekAdi string) protokol.KayitYaniti {
	t.Helper()
	w := istekYap(m, "POST", "/yerel/kod", protokol.KodIstegi{Ad: kodAdi}, m.yerelBaslik(), "")
	if w.Code != 200 {
		t.Fatalf("kod uretilemedi: %d %s", w.Code, w.Body)
	}
	var ky protokol.KodYaniti
	json.Unmarshal(w.Body.Bytes(), &ky)
	w = istekYap(m, "POST", "/kayit", protokol.KayitIstegi{Kod: ky.Kod, Ad: istekAdi, Bilgi: protokol.Bilgi{OS: "linux", Host: "sinama-host"}}, nil, "")
	if w.Code != 200 {
		t.Fatalf("kayit basarisiz: %d %s", w.Code, w.Body)
	}
	var yanit protokol.KayitYaniti
	json.Unmarshal(w.Body.Bytes(), &yanit)
	return yanit
}

func TestAdDuzle(t *testing.T) {
	esitler := [][]string{
		{"Ev PC", "ev pc", "EV  PC", " ev\tpc "},
		{"IŞIK", "ışık", "isik", "ISIK", "İşik", "Işık"},
		{"Çağrı Göğüş", "cagri gogus", "ÇAĞRI GÖĞÜŞ"},
		{"İstanbul", "istanbul", "ISTANBUL", "ıstanbul", "i̇stanbul"},
		{"Ütü Öğle", "utu ogle"},
	}
	for _, grup := range esitler {
		ilk := AdDuzle(grup[0])
		for _, s := range grup[1:] {
			if AdDuzle(s) != ilk {
				t.Errorf("%q ile %q ayni duzlenmeli: %q != %q", grup[0], s, ilk, AdDuzle(s))
			}
		}
	}
	if AdDuzle("Ev PC") == AdDuzle("Ev PC 2") {
		t.Error("farkli adlar ayni duzlenmemeli")
	}
	if AdDuzle("  ") != "" {
		t.Error("bosluk bos duzlenmeli")
	}
}

func TestKodUretimi(t *testing.T) {
	gorulen := map[string]bool{}
	for i := 0; i < 500; i++ {
		kod, err := kodUret()
		if err != nil {
			t.Fatal(err)
		}
		if len(kod) != 8 {
			t.Fatalf("kod 8 karakter olmali: %q", kod)
		}
		for _, r := range kod {
			if !strings.ContainsRune(kodAlfabe, r) {
				t.Fatalf("kodda alfabe disi karakter: %q", kod)
			}
			if strings.ContainsRune("ILOU", r) {
				t.Fatalf("kodda karisan harf var: %q", kod)
			}
		}
		if gorulen[kod] {
			t.Fatalf("kod tekrarlandi: %q", kod)
		}
		gorulen[kod] = true
	}
}

func TestKodTekKullanimVeSure(t *testing.T) {
	s := yeniSaat()
	d := yeniKodDeposu(s.simdi)

	kod, bitis, err := d.olustur("Ev PC")
	if err != nil {
		t.Fatal(err)
	}
	if got := bitis.Sub(s.simdi()); got != 15*time.Minute {
		t.Fatalf("gecerlilik 15 dakika olmali: %v", got)
	}
	if _, ok := d.kullan("YANLIS00"); ok {
		t.Fatal("yanlis kod kabul edildi")
	}
	if _, ok := d.kullan(""); ok {
		t.Fatal("bos kod kabul edildi")
	}
	// Elle yazim: kucuk harf, tire, bosluk kabul edilir.
	elle := strings.ToLower(kod[:4]) + "-" + kod[4:] + " "
	ad, ok := d.kullan(elle)
	if !ok || ad != "Ev PC" {
		t.Fatalf("gecerli kod reddedildi (%q): ok=%v ad=%q", elle, ok, ad)
	}
	if _, ok := d.kullan(kod); ok {
		t.Fatal("kod ikinci kez kullanilabildi")
	}

	// Suresi dolan kod.
	kod2, _, _ := d.olustur("")
	s.ilerlet(14*time.Minute + 59*time.Second)
	kod3, _, _ := d.olustur("")
	s.ilerlet(time.Second) // kod2 tam 15. dakikada
	if _, ok := d.kullan(kod2); ok {
		t.Fatal("suresi dolan kod kabul edildi")
	}
	if _, ok := d.kullan(kod3); !ok {
		t.Fatal("suresi dolmamis kod reddedildi")
	}
}

func TestKodDuzle(t *testing.T) {
	if got := KodDuzle(" ab-cd o1il "); got != "ABCD0111" {
		t.Fatalf("KodDuzle: %q", got)
	}
}

func TestBelirtecYalnizOzetSaklanir(t *testing.T) {
	m := sinamaMerkezi(t)
	yanit := kaydet(t, m, "", "Ev PC")
	if len(yanit.Belirtec) != 43 {
		t.Fatalf("belirtec 43 karakter olmali: %d", len(yanit.Belirtec))
	}
	if !strings.HasPrefix(yanit.AjanID, "aj_") || len(yanit.AjanID) != 15 {
		t.Fatalf("ajan kimligi bicimi yanlis: %q", yanit.AjanID)
	}
	ham, err := os.ReadFile(filepath.Join(m.ayar.VeriDizini, AjanlarDosyasi))
	if err != nil {
		t.Fatal(err)
	}
	if bytes.Contains(ham, []byte(yanit.Belirtec)) {
		t.Fatal("ajanlar.json belirtecin kendisini iceriyor")
	}
	if !bytes.Contains(ham, []byte(belirtecOzeti(yanit.Belirtec))) {
		t.Fatal("ajanlar.json belirtecin SHA-256 ozetini icermiyor")
	}
	// Gecici dosya kalmamali (atomik yazim).
	girdiler, _ := os.ReadDir(m.ayar.VeriDizini)
	for _, g := range girdiler {
		if strings.HasSuffix(g.Name(), ".tmp") {
			t.Fatalf("gecici dosya kaldi: %s", g.Name())
		}
	}
	// Yeniden acilan merkez ayni kaydi gorur.
	m2, err := Yeni(Ayar{VeriDizini: m.ayar.VeriDizini, Gunluk: log.New(io.Discard, "", 0)})
	if err != nil {
		t.Fatal(err)
	}
	defer m2.Kapat()
	if k := m2.depo.bul(yanit.AjanID); k == nil || k.Ad != "Ev PC" {
		t.Fatalf("kayit yeniden yuklenmedi: %#v", k)
	}
	if m2.yerelAnahtar != m.yerelAnahtar {
		t.Fatal("yerel anahtar yeniden baslatmada degisti")
	}
}

func TestKayitHataliKod(t *testing.T) {
	m := sinamaMerkezi(t)
	w := istekYap(m, "POST", "/pwa/ajan/kayit", protokol.KayitIstegi{Kod: "AAAAAAAA"}, nil, "")
	if w.Code != 403 || hataKodu(t, w) != protokol.HataKodGecersiz {
		t.Fatalf("hatali kod 403 kod_gecersiz vermeli: %d %s", w.Code, w.Body)
	}
	// Kullanilmis kod da gecersizdir.
	w = istekYap(m, "POST", "/yerel/kod", nil, m.yerelBaslik(), "")
	var ky protokol.KodYaniti
	json.Unmarshal(w.Body.Bytes(), &ky)
	if w = istekYap(m, "POST", "/kayit", protokol.KayitIstegi{Kod: ky.Kod}, nil, ""); w.Code != 200 {
		t.Fatalf("ilk kayit basarili olmali: %d", w.Code)
	}
	if w = istekYap(m, "POST", "/kayit", protokol.KayitIstegi{Kod: ky.Kod}, nil, ""); w.Code != 403 {
		t.Fatalf("ayni kodla ikinci kayit 403 vermeli: %d", w.Code)
	}
}

func TestKayitAdOnceligiVeVarsayilan(t *testing.T) {
	m := sinamaMerkezi(t)
	a := kaydet(t, m, "Kod Adı", "İstek Adı")
	if a.Ad != "Kod Adı" {
		t.Fatalf("kodun adi oncelikli olmali: %q", a.Ad)
	}
	b := kaydet(t, m, "", "İstek Adı")
	if b.Ad != "İstek Adı" {
		t.Fatalf("kodda ad yoksa istegin adi kullanilmali: %q", b.Ad)
	}
	c := kaydet(t, m, "", "")
	if c.Ad != "sinama-host" {
		t.Fatalf("ad verilmediyse host adi kullanilmali: %q", c.Ad)
	}
	d := kaydet(t, m, "", "istek adi") // Turkce harf duyarsiz cakisma
	if d.Ad != "istek adi 2" {
		t.Fatalf("cakisan ada sayi eklenmeli: %q", d.Ad)
	}
	// Ilk kaydolan ajan varsayilan olur; sonrakiler olmaz.
	_, varsayilan := m.depo.tumu()
	if varsayilan != a.AjanID {
		t.Fatalf("ilk ajan varsayilan olmali: %q != %q", varsayilan, a.AjanID)
	}
	w := istekYap(m, "GET", "/yerel/ajanlar", nil, m.yerelBaslik(), "")
	var liste []protokol.AjanOzeti
	json.Unmarshal(w.Body.Bytes(), &liste)
	if len(liste) != 4 {
		t.Fatalf("4 ajan beklenirdi: %d", len(liste))
	}
	for _, o := range liste {
		if o.Varsayilan != (o.ID == a.AjanID) {
			t.Errorf("varsayilan bayragi yanlis: %s %v", o.ID, o.Varsayilan)
		}
		if o.Cevrimici || o.Durum != protokol.DurumEtkin {
			t.Errorf("ajan cevrimdisi ve etkin olmali: %#v", o)
		}
	}
}

func TestHizSiniri(t *testing.T) {
	s := yeniSaat()
	h := yeniHizSiniri(10, time.Minute, s.simdi)
	for i := 0; i < 10; i++ {
		if !h.izinVer("1.2.3.4") {
			t.Fatalf("%d. istek kabul edilmeliydi", i+1)
		}
		s.ilerlet(time.Second)
	}
	if h.izinVer("1.2.3.4") {
		t.Fatal("11. istek reddedilmeliydi")
	}
	if !h.izinVer("5.6.7.8") {
		t.Fatal("baska IP etkilenmemeli")
	}
	s.ilerlet(50 * time.Second) // ilk istek penceresinden cikti (toplam 60 sn)
	if !h.izinVer("1.2.3.4") {
		t.Fatal("pencere kayinca istek kabul edilmeliydi")
	}
	if h.izinVer("1.2.3.4") {
		t.Fatal("pencerede yine 10 istek var, reddedilmeliydi")
	}
	s.ilerlet(2 * time.Minute)
	for i := 0; i < 10; i++ {
		if !h.izinVer("1.2.3.4") {
			t.Fatal("pencere bosalinca 10 istek kabul edilmeliydi")
		}
	}
}

func TestKayitHizSiniri(t *testing.T) {
	s := yeniSaat()
	m := sinamaMerkezi(t, func(a *Ayar) { a.Simdi = s.simdi })
	govde := protokol.KayitIstegi{Kod: "AAAAAAAA"}
	for i := 0; i < 10; i++ {
		if w := istekYap(m, "POST", "/kayit", govde, nil, "10.0.0.9:5000"); w.Code != 403 {
			t.Fatalf("%d. istek 403 beklenirdi: %d", i+1, w.Code)
		}
	}
	w := istekYap(m, "POST", "/kayit", govde, nil, "10.0.0.9:5001")
	if w.Code != 429 || hataKodu(t, w) != protokol.HataCokFazlaIstek {
		t.Fatalf("11. istek 429 vermeli: %d %s", w.Code, w.Body)
	}
	// Onekli yol ayni siniri paylasir.
	if w := istekYap(m, "POST", "/pwa/ajan/kayit", govde, nil, "10.0.0.9:5002"); w.Code != 429 {
		t.Fatalf("onekli yol da sinirli olmali: %d", w.Code)
	}
	// Baska IP etkilenmez.
	if w := istekYap(m, "POST", "/kayit", govde, nil, "10.0.0.10:5000"); w.Code != 403 {
		t.Fatalf("baska IP sinirlanmamali: %d", w.Code)
	}
	// Cf-Connecting-Ip varsa IP ondan alinir (tunel hep ayni adresten gelir).
	cf := func(ip string) int {
		return istekYap(m, "POST", "/kayit", govde, map[string]string{"Cf-Connecting-Ip": ip}, "127.0.0.1:7000").Code
	}
	for i := 0; i < 10; i++ {
		if kod := cf("203.0.113.5"); kod != 403 {
			t.Fatalf("Cf IP %d. istek 403 beklenirdi: %d", i+1, kod)
		}
	}
	if kod := cf("203.0.113.5"); kod != 429 {
		t.Fatalf("ayni Cf IP 11. istekte 429 almali: %d", kod)
	}
	if kod := cf("203.0.113.6"); kod != 403 {
		t.Fatalf("baska Cf IP sinirlanmamali: %d", kod)
	}
	// Bir dakika sonra sinir kalkar.
	s.ilerlet(61 * time.Second)
	if w := istekYap(m, "POST", "/kayit", govde, nil, "10.0.0.9:5003"); w.Code != 403 {
		t.Fatalf("pencere gecince istek kabul edilmeli: %d", w.Code)
	}
}

func TestYerelReddi(t *testing.T) {
	m := sinamaMerkezi(t)
	anahtar := m.yerelAnahtar
	denemeler := []struct {
		ad        string
		basliklar map[string]string
		uzak      string
		durum     int
		hata      string
	}{
		{"gecerli", map[string]string{protokol.BaslikYerel: anahtar}, "127.0.0.1:5000", 200, ""},
		{"gecerli IPv6 geri dongu", map[string]string{protokol.BaslikYerel: anahtar}, "[::1]:5000", 200, ""},
		{"anahtar yok", nil, "127.0.0.1:5000", 401, protokol.HataYetkisiz},
		{"anahtar yanlis", map[string]string{protokol.BaslikYerel: anahtar + "x"}, "127.0.0.1:5000", 401, protokol.HataYetkisiz},
		{"anahtar bos", map[string]string{protokol.BaslikYerel: ""}, "127.0.0.1:5000", 401, protokol.HataYetkisiz},
		{"X-Forwarded-For", map[string]string{protokol.BaslikYerel: anahtar, "X-Forwarded-For": "127.0.0.1"}, "127.0.0.1:5000", 403, protokol.HataYasak},
		{"Cf-Connecting-Ip", map[string]string{protokol.BaslikYerel: anahtar, "Cf-Connecting-Ip": "1.2.3.4"}, "127.0.0.1:5000", 403, protokol.HataYasak},
		{"bos X-Forwarded-For", map[string]string{protokol.BaslikYerel: anahtar, "X-Forwarded-For": ""}, "127.0.0.1:5000", 403, protokol.HataYasak},
		{"geri dongu disi", map[string]string{protokol.BaslikYerel: anahtar}, "192.168.1.50:5000", 403, protokol.HataYasak},
		{"genel IP", map[string]string{protokol.BaslikYerel: anahtar}, "8.8.8.8:5000", 403, protokol.HataYasak},
		{"adres bozuk", map[string]string{protokol.BaslikYerel: anahtar}, "bozuk", 403, protokol.HataYasak},
	}
	for _, d := range denemeler {
		w := istekYap(m, "GET", "/yerel/ajanlar", nil, d.basliklar, d.uzak)
		if w.Code != d.durum {
			t.Errorf("%s: durum %d, beklenen %d (%s)", d.ad, w.Code, d.durum, w.Body)
			continue
		}
		if d.hata != "" && hataKodu(t, w) != d.hata {
			t.Errorf("%s: hata %q, beklenen %q", d.ad, hataKodu(t, w), d.hata)
		}
	}
	// Yerel API tunel onekinin altinda hic sunulmaz (anahtar dogru olsa bile).
	for _, yol := range []string{"/pwa/ajan/yerel/ajanlar", "/pwa/ajan/yerel", "/pwa/ajan/yerel/kod"} {
		if w := istekYap(m, "GET", yol, nil, m.yerelBaslik(), ""); w.Code != 404 {
			t.Errorf("%s 404 vermeli: %d", yol, w.Code)
		}
	}
	// Butun yerel uclar korunur.
	for _, u := range [][2]string{
		{"POST", "/yerel/kod"}, {"POST", "/yerel/gorev"}, {"GET", "/yerel/gorev/g_000000000000"},
		{"POST", "/yerel/gorev/g_000000000000/iptal"}, {"POST", "/yerel/varsayilan"},
		{"POST", "/yerel/ajan/x/ad"}, {"DELETE", "/yerel/ajan/x"}, {"GET", "/yerel/olaylar"}, {"GET", "/yerel/yok"},
	} {
		if w := istekYap(m, u[0], u[1], nil, nil, ""); w.Code != 401 {
			t.Errorf("%s %s anahtarsiz 401 vermeli: %d", u[0], u[1], w.Code)
		}
		if w := istekYap(m, u[0], u[1], nil, m.yerelBaslik(), "10.1.1.1:99"); w.Code != 403 {
			t.Errorf("%s %s disaridan 403 vermeli: %d", u[0], u[1], w.Code)
		}
	}
}

func TestYerelAnahtarDosyasi(t *testing.T) {
	m := sinamaMerkezi(t)
	okunan, err := YerelAnahtarOku(m.ayar.VeriDizini)
	if err != nil || okunan != m.yerelAnahtar || len(okunan) != 43 {
		t.Fatalf("yerel anahtar dosyasi yanlis: %q %v", okunan, err)
	}
}

func TestSaglikVeOnek(t *testing.T) {
	m := sinamaMerkezi(t)
	for _, yol := range []string{"/saglik", "/pwa/ajan/saglik"} {
		w := istekYap(m, "GET", yol, nil, nil, "8.8.8.8:1")
		var sy protokol.SaglikYaniti
		json.Unmarshal(w.Body.Bytes(), &sy)
		if w.Code != 200 || !sy.Ok || sy.Surum != "sinama" {
			t.Errorf("%s: %d %s", yol, w.Code, w.Body)
		}
	}
	if w := istekYap(m, "GET", "/pwa/ajanx/saglik", nil, nil, ""); w.Code != 404 {
		t.Errorf("benzer onek eslesmemeli: %d", w.Code)
	}
	if w := istekYap(m, "GET", "/kayit", nil, nil, ""); w.Code != 405 {
		t.Errorf("GET /kayit 405 vermeli: %d", w.Code)
	}
}

func TestAdCozumu(t *testing.T) {
	m := sinamaMerkezi(t)
	ev := kaydet(t, m, "Ev PC", "")
	is := kaydet(t, m, "İş Dizüstü", "")
	isik := kaydet(t, m, "Işık Sunucu", "")

	coz := func(ifade string) (string, int, protokol.HataYaniti) {
		a, h := m.ajanCoz(ifade)
		if h != nil {
			return "", h.durum, h.govde
		}
		return a.ID, 200, protokol.HataYaniti{}
	}
	tekler := map[string]string{
		"":            ev.AjanID, // varsayilan
		ev.AjanID:     ev.AjanID,
		"Ev PC":       ev.AjanID,
		"ev pc":       ev.AjanID,
		"EV  PC":      ev.AjanID,
		"iş dizüstü":  is.AjanID,
		"is dizustu":  is.AjanID,
		"IS DIZUSTU":  is.AjanID,
		"İŞ DİZÜSTÜ":  is.AjanID,
		"dizustu":     is.AjanID, // parca eslesme
		"ışık sunucu": isik.AjanID,
		"isik sunucu": isik.AjanID,
		"ISIK":        isik.AjanID,
		"  ev pc  ":   ev.AjanID,
	}
	for ifade, beklenen := range tekler {
		id, durum, _ := coz(ifade)
		if durum != 200 || id != beklenen {
			t.Errorf("%q: %s (%d), beklenen %s", ifade, id, durum, beklenen)
		}
	}
	if _, durum, govde := coz("yok boyle"); durum != 404 || govde.Hata != protokol.HataAjanYok {
		t.Errorf("eslesme yoksa 404 ajan_yok: %d %v", durum, govde)
	}
	// "s" hem "İş Dizüstü" hem "Işık Sunucu" icinde gecer.
	_, durum, govde := coz("s")
	if durum != 409 || govde.Hata != protokol.HataBelirsiz || len(govde.Adaylar) != 2 {
		t.Errorf("birden cok eslesme 409 belirsiz ve adaylar vermeli: %d %#v", durum, govde)
	}
	// Tam ad eslesmesi parca eslesmelerinden once gelir.
	ek := kaydet(t, m, "Ev", "")
	if id, durum, _ := coz("ev"); durum != 200 || id != ek.AjanID {
		t.Errorf("tam ad eslesmesi oncelikli olmali: %s %d", id, durum)
	}

	// HTTP uzerinden: gorev istegi ad cozumunu kullanir.
	w := istekYap(m, "POST", "/yerel/gorev", protokol.GorevIstegi{Ajan: "yok", Tur: "kabuk"}, m.yerelBaslik(), "")
	if w.Code != 404 || hataKodu(t, w) != protokol.HataAjanYok {
		t.Errorf("gorev: bilinmeyen ajan 404: %d %s", w.Code, w.Body)
	}
	w = istekYap(m, "POST", "/yerel/gorev", protokol.GorevIstegi{Ajan: "s", Tur: "kabuk"}, m.yerelBaslik(), "")
	if w.Code != 409 || hataKodu(t, w) != protokol.HataBelirsiz {
		t.Errorf("gorev: belirsiz ad 409: %d %s", w.Code, w.Body)
	}
	w = istekYap(m, "POST", "/yerel/gorev", protokol.GorevIstegi{Ajan: "ev pc", Tur: "kabuk"}, m.yerelBaslik(), "")
	if w.Code != 409 || hataKodu(t, w) != protokol.HataCevrimdisi {
		t.Errorf("gorev: cevrimdisi ajan 409 cevrimdisi: %d %s", w.Code, w.Body)
	}

	// Iptal edilen ajan cozumde gorunmez; varsayilan idiyse varsayilan bosalir.
	if w := istekYap(m, "DELETE", "/yerel/ajan/ev%20pc", nil, m.yerelBaslik(), ""); w.Code != 200 {
		t.Fatalf("iptal basarisiz: %d %s", w.Code, w.Body)
	}
	if _, durum, _ := coz(ev.AjanID); durum != 404 {
		t.Errorf("iptal edilen ajan cozulmemeli: %d", durum)
	}
	if _, durum, _ := coz(""); durum != 404 {
		t.Errorf("varsayilan iptal edilince bos ifade 404 vermeli: %d", durum)
	}
	// Etkin varsayilan yokken kaydolan ajan varsayilan olur.
	yeni := kaydet(t, m, "Yeni", "")
	if id, _, _ := coz(""); id != yeni.AjanID {
		t.Errorf("varsayilan yokken kaydolan ajan varsayilan olmali: %s", id)
	}
}

func TestVarsayilanVeAdDegistirme(t *testing.T) {
	m := sinamaMerkezi(t)
	a := kaydet(t, m, "Bir", "")
	b := kaydet(t, m, "İki", "")
	w := istekYap(m, "POST", "/yerel/varsayilan", protokol.AjanIstegi{Ajan: "iki"}, m.yerelBaslik(), "")
	if w.Code != 200 {
		t.Fatalf("varsayilan degismedi: %d %s", w.Code, w.Body)
	}
	if _, v := m.depo.tumu(); v != b.AjanID {
		t.Fatalf("varsayilan %s olmali: %s", b.AjanID, v)
	}
	if w := istekYap(m, "POST", "/yerel/varsayilan", protokol.AjanIstegi{Ajan: "yok"}, m.yerelBaslik(), ""); w.Code != 404 {
		t.Errorf("bilinmeyen ajan 404: %d", w.Code)
	}
	w = istekYap(m, "POST", "/yerel/ajan/"+a.AjanID+"/ad", protokol.AdIstegi{Ad: "  Salon   PC "}, m.yerelBaslik(), "")
	if w.Code != 200 || m.depo.bul(a.AjanID).Ad != "Salon PC" {
		t.Fatalf("ad degismedi: %d %s", w.Code, w.Body)
	}
	w = istekYap(m, "POST", "/yerel/ajan/"+a.AjanID+"/ad", protokol.AdIstegi{Ad: "IKI"}, m.yerelBaslik(), "")
	if w.Code != 409 || hataKodu(t, w) != protokol.HataAdKullanimda {
		t.Errorf("kullanimdaki ad 409 vermeli: %d %s", w.Code, w.Body)
	}
	if w := istekYap(m, "POST", "/yerel/ajan/"+a.AjanID+"/ad", protokol.AdIstegi{Ad: " "}, m.yerelBaslik(), ""); w.Code != 400 {
		t.Errorf("bos ad 400 vermeli: %d", w.Code)
	}
}

func TestGorevSorgusu(t *testing.T) {
	m := sinamaMerkezi(t)
	for _, id := range []string{"g_000000000000", "..%2F..%2Fajanlar", "yerel-anahtar", "g_00000000000g"} {
		w := istekYap(m, "GET", "/yerel/gorev/"+id, nil, m.yerelBaslik(), "")
		if w.Code != 404 || hataKodu(t, w) != protokol.HataGorevYok {
			t.Errorf("%s: 404 gorev_yok beklenirdi: %d %s", id, w.Code, w.Body)
		}
	}
	if w := istekYap(m, "POST", "/yerel/gorev/g_000000000000/iptal", nil, m.yerelBaslik(), ""); w.Code != 404 {
		t.Errorf("bilinmeyen gorev iptali 404: %d", w.Code)
	}
	if w := istekYap(m, "POST", "/yerel/gorev", map[string]any{"ajan": "x"}, m.yerelBaslik(), ""); w.Code != 400 {
		t.Errorf("tur olmadan 400: %d", w.Code)
	}
}

// --- WebSocket kimlik dogrulama ve kalp atisi ---

func wsBaglan(t *testing.T, adres, ajanID, belirtec string) (*websocket.Conn, *http.Response, error) {
	t.Helper()
	baslik := http.Header{}
	if belirtec != "" {
		baslik.Set("Authorization", "Bearer "+belirtec)
	}
	if ajanID != "" {
		baslik.Set(protokol.BaslikAjan, ajanID)
	}
	ctx, iptal := context.WithTimeout(context.Background(), 5*time.Second)
	defer iptal()
	return websocket.Dial(ctx, adres+"/ws", &websocket.DialOptions{HTTPHeader: baslik})
}

func TestWSKimlikDogrulama(t *testing.T) {
	m := sinamaMerkezi(t)
	sunucu := httptest.NewServer(m.Isleyici())
	defer sunucu.Close()
	a := kaydet(t, m, "Ev PC", "")
	b := kaydet(t, m, "Diğer", "")

	reddedilenler := []struct {
		ad, id, belirtec string
	}{
		{"belirtec yok", a.AjanID, ""},
		{"belirtec yanlis", a.AjanID, strings.Repeat("A", 43)},
		{"baska ajanin belirteci", a.AjanID, b.Belirtec},
		{"ajan bilinmiyor", "aj_000000000000", a.Belirtec},
		{"kimlik yok", "", a.Belirtec},
		{"belirtecin ozeti", a.AjanID, belirtecOzeti(a.Belirtec)},
	}
	for _, d := range reddedilenler {
		c, yanit, err := wsBaglan(t, sunucu.URL, d.id, d.belirtec)
		if err == nil {
			c.CloseNow()
			t.Errorf("%s: baglanti kabul edildi", d.ad)
			continue
		}
		if yanit == nil || yanit.StatusCode != 401 {
			t.Errorf("%s: 401 beklenirdi: %v %v", d.ad, yanit, err)
		}
	}

	// Dogru kimlik: merhaba -> hosgeldin (onekli yoldan).
	c, _, err := wsBaglan(t, sunucu.URL+protokol.YolOneki, a.AjanID, a.Belirtec)
	if err != nil {
		t.Fatalf("gecerli kimlik reddedildi: %v", err)
	}
	defer c.CloseNow()
	ctx, iptal := context.WithTimeout(context.Background(), 5*time.Second)
	defer iptal()
	veri, _ := protokol.Kodla(&protokol.Merhaba{Surum: "1.0", Protokol: 1, Bilgi: protokol.Bilgi{OS: "linux", Arch: "arm64", Host: "pi"}})
	// Once bilinmeyen bir cerceve: yok sayilmali.
	c.Write(ctx, websocket.MessageText, []byte(`{"t":"gelecek"}`))
	c.Write(ctx, websocket.MessageText, veri)
	_, gelen, err := c.Read(ctx)
	if err != nil {
		t.Fatal(err)
	}
	mesaj, _ := protokol.Coz(gelen)
	h, ok := mesaj.(*protokol.Hosgeldin)
	if !ok || h.AjanID != a.AjanID || h.Ad != "Ev PC" || h.SunucuSurum != "sinama" || h.NabizSn != 20 {
		t.Fatalf("hosgeldin yanlis: %s", gelen)
	}
	k := m.depo.bul(a.AjanID)
	if k.Surum != "1.0" || k.Bilgi.Host != "pi" || k.Bilgi.Arch != "arm64" {
		t.Fatalf("merhaba bilgisi kaydedilmedi: %#v", k)
	}
	w := istekYap(m, "GET", "/yerel/ajanlar", nil, m.yerelBaslik(), "")
	var liste []protokol.AjanOzeti
	json.Unmarshal(w.Body.Bytes(), &liste)
	for _, o := range liste {
		if o.Cevrimici != (o.ID == a.AjanID) {
			t.Errorf("cevrimici bayragi yanlis: %s %v", o.Ad, o.Cevrimici)
		}
	}

	// Iptal edilen ajan 403 {"hata":"iptal"} alir.
	istekYap(m, "DELETE", "/yerel/ajan/"+b.AjanID, nil, m.yerelBaslik(), "")
	_, yanit, err := wsBaglan(t, sunucu.URL, b.AjanID, b.Belirtec)
	if err == nil || yanit == nil || yanit.StatusCode != 403 {
		t.Fatalf("iptal edilen ajan 403 almali: %v %v", yanit, err)
	}
	govde, _ := io.ReadAll(yanit.Body)
	var hy protokol.HataYaniti
	json.Unmarshal(govde, &hy)
	if hy.Hata != protokol.HataIptal {
		t.Fatalf("govde hata:iptal olmali: %s", govde)
	}
	// Iptal edilmis ajanda yanlis belirtec yine 401 (durum sizdirilmaz).
	if _, yanit, _ := wsBaglan(t, sunucu.URL, b.AjanID, strings.Repeat("B", 43)); yanit == nil || yanit.StatusCode != 401 {
		t.Fatalf("iptal edilmis ajan + yanlis belirtec 401 vermeli: %v", yanit)
	}
}

func TestWSProtokolSurumuVeMerhabaZorunlu(t *testing.T) {
	m := sinamaMerkezi(t)
	sunucu := httptest.NewServer(m.Isleyici())
	defer sunucu.Close()
	a := kaydet(t, m, "Ev PC", "")
	c, _, err := wsBaglan(t, sunucu.URL, a.AjanID, a.Belirtec)
	if err != nil {
		t.Fatal(err)
	}
	defer c.CloseNow()
	ctx, iptal := context.WithTimeout(context.Background(), 5*time.Second)
	defer iptal()
	veri, _ := protokol.Kodla(&protokol.Merhaba{Surum: "9", Protokol: 2})
	c.Write(ctx, websocket.MessageText, veri)
	if _, _, err := c.Read(ctx); websocket.CloseStatus(err) != websocket.StatusPolicyViolation {
		t.Fatalf("yanlis protokol surumu baglantiyi kapatmali: %v", err)
	}
	if m.baglantiBul(a.AjanID) != nil {
		t.Fatal("reddedilen baglanti kayitli kalmamali")
	}
}

func TestWSNabizGelmezseDuser(t *testing.T) {
	m := sinamaMerkezi(t, func(a *Ayar) { a.NabizAraligi = 100 * time.Millisecond })
	sunucu := httptest.NewServer(m.Isleyici())
	defer sunucu.Close()
	a := kaydet(t, m, "Ev PC", "")
	c, _, err := wsBaglan(t, sunucu.URL, a.AjanID, a.Belirtec)
	if err != nil {
		t.Fatal(err)
	}
	defer c.CloseNow()
	ctx, iptal := context.WithTimeout(context.Background(), 5*time.Second)
	defer iptal()
	veri, _ := protokol.Kodla(&protokol.Merhaba{Surum: "1", Protokol: 1})
	c.Write(ctx, websocket.MessageText, veri)
	if _, _, err := c.Read(ctx); err != nil {
		t.Fatalf("hosgeldin gelmedi: %v", err)
	}
	// hosgeldin'in ardindan izinler gelir (yeni ajan: hepsi kapali).
	if _, v, err := c.Read(ctx); err != nil {
		t.Fatalf("izinler gelmedi: %v", err)
	} else if mj, _ := protokol.Coz(v); mj == nil || mj.(*protokol.Izinler).AjanIzinleri != protokol.TumuKapali() {
		t.Fatalf("hosgeldin'den sonra izinler beklenirdi: %s", v)
	}
	nabiz, _ := protokol.Kodla(&protokol.Nabiz{})

	// Nabiz yollandikca baglanti yasar (3 araliktan uzun sure).
	okuma := make(chan error, 1)
	go func() {
		_, _, err := c.Read(ctx)
		okuma <- err
	}()
	for i := 0; i < 8; i++ {
		time.Sleep(60 * time.Millisecond)
		if err := c.Write(ctx, websocket.MessageText, nabiz); err != nil {
			t.Fatalf("nabiz yollanirken baglanti dustu: %v", err)
		}
	}
	select {
	case err := <-okuma:
		t.Fatalf("nabiz yollanirken baglanti kapandi: %v", err)
	default:
	}
	if m.baglantiBul(a.AjanID) == nil {
		t.Fatal("nabiz yollayan ajan cevrimici olmali")
	}
	// Susunca 3 aralik (300 ms) sonra duser.
	basla := time.Now()
	select {
	case <-okuma:
	case <-time.After(3 * time.Second):
		t.Fatal("sessiz baglanti dusurulmedi")
	}
	if gecen := time.Since(basla); gecen < 200*time.Millisecond {
		t.Fatalf("baglanti cok erken dustu: %v", gecen)
	}
	bekle(t, func() bool { return m.baglantiBul(a.AjanID) == nil }, "baglanti kaydi silinmedi")
}

func bekle(t *testing.T, kosul func() bool, ileti string) {
	t.Helper()
	son := time.Now().Add(5 * time.Second)
	for time.Now().Before(son) {
		if kosul() {
			return
		}
		time.Sleep(10 * time.Millisecond)
	}
	t.Fatal(ileti)
}

func TestOlayAkisi(t *testing.T) {
	m := sinamaMerkezi(t)
	sunucu := httptest.NewServer(m.Isleyici())
	defer sunucu.Close()
	ctx, iptal := context.WithTimeout(context.Background(), 10*time.Second)
	defer iptal()
	istek, _ := http.NewRequestWithContext(ctx, "GET", sunucu.URL+"/yerel/olaylar", nil)
	istek.Header.Set(protokol.BaslikYerel, m.yerelAnahtar)
	yanit, err := http.DefaultClient.Do(istek)
	if err != nil {
		t.Fatal(err)
	}
	defer yanit.Body.Close()
	if yanit.StatusCode != 200 || !strings.HasPrefix(yanit.Header.Get("Content-Type"), "text/event-stream") {
		t.Fatalf("olay akisi acilmadi: %d %s", yanit.StatusCode, yanit.Header.Get("Content-Type"))
	}
	okuyucu := bufio.NewReader(yanit.Body)
	if satir, _ := okuyucu.ReadString('\n'); !strings.HasPrefix(satir, ":") {
		t.Fatalf("ilk satir yorum olmali: %q", satir)
	}
	a := kaydet(t, m, "Ev PC", "")
	var olayAdi, veri string
	for veri == "" {
		satir, err := okuyucu.ReadString('\n')
		if err != nil {
			t.Fatalf("olay okunamadi: %v", err)
		}
		satir = strings.TrimSpace(satir)
		if v, ok := strings.CutPrefix(satir, "event: "); ok {
			olayAdi = v
		}
		if v, ok := strings.CutPrefix(satir, "data: "); ok {
			veri = v
		}
	}
	var o protokol.Olay
	if err := json.Unmarshal([]byte(veri), &o); err != nil {
		t.Fatal(err)
	}
	if olayAdi != protokol.OlayKaydoldu || o.Olay != protokol.OlayKaydoldu || o.Ajan != a.AjanID || o.Ad != "Ev PC" {
		t.Fatalf("olay yanlis: %s %s", olayAdi, veri)
	}
}

func TestGorevDosyaBudama(t *testing.T) {
	m := sinamaMerkezi(t)
	klasor := filepath.Join(m.ayar.VeriDizini, GorevlerKlasoru)
	taban := time.Now().Add(-time.Hour)
	for i := 0; i < saklananGorev+5; i++ {
		yol := filepath.Join(klasor, "g_"+strings.Repeat("0", 9)+string(rune('a'+i/26/26%26))+string(rune('a'+i/26%26))+string(rune('a'+i%26))+".json")
		os.WriteFile(yol, []byte("{}"), 0o600)
		os.Chtimes(yol, taban.Add(time.Duration(i)*time.Second), taban.Add(time.Duration(i)*time.Second))
	}
	m.gorevDosyalariniBudama()
	girdiler, _ := os.ReadDir(klasor)
	if len(girdiler) != saklananGorev {
		t.Fatalf("%d dosya kalmali: %d", saklananGorev, len(girdiler))
	}
	// En eski 5 dosya silinmis olmali.
	if _, err := os.Stat(filepath.Join(klasor, "g_000000000aaa.json")); !os.IsNotExist(err) {
		t.Fatal("en eski dosya silinmeliydi")
	}
}
