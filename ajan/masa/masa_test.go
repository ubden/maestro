package masa

import (
	"encoding/json"
	"math"
	"strings"
	"testing"
)

func TestKokenNormal(t *testing.T) {
	durumlar := []struct {
		girdi, beklenen string
		ok              bool
	}{
		{"http://127.0.0.1:43123", "http://127.0.0.1:43123", true},
		{"http://127.0.0.1:43123/masa?x=1#y", "http://127.0.0.1:43123", true},
		{"HTTP://LocalHost:80/", "http://localhost:80", true},
		{"http://example.com", "http://example.com:80", true},
		{"https://example.com/a", "https://example.com:443", true},
		{"https://[::1]:8443/", "https://[::1]:8443", true},
		{"about:blank", "", false},
		{"data:text/html,x", "", false},
		{"file:///C:/x.html", "", false},
		{"ws://127.0.0.1:1", "", false},
		{"http://127.0.0.1:0", "", false},
		{"http://127.0.0.1:99999", "", false},
		{"", "", false},
	}
	for _, d := range durumlar {
		g, ok := kokenNormal(d.girdi)
		if g != d.beklenen || ok != d.ok {
			t.Errorf("kokenNormal(%q) = %q,%v; beklenen %q,%v", d.girdi, g, ok, d.beklenen, d.ok)
		}
	}
}

func TestIzinKarari(t *testing.T) {
	izinli, err := kokenKumesi([]string{"http://127.0.0.1:43123"})
	if err != nil {
		t.Fatal(err)
	}
	durumlar := []struct {
		adres string
		tur   IzinTuru
		ver   bool
	}{
		{"http://127.0.0.1:43123/masa", IzinMikrofon, true},
		{"http://127.0.0.1:43123/", IzinKamera, true},
		{"http://127.0.0.1:43123", IzinOtomatikOynatma, true},
		{"http://127.0.0.1:43124/", IzinMikrofon, false},  // baska port
		{"https://127.0.0.1:43123/", IzinMikrofon, false}, // baska sema
		{"http://localhost:43123/", IzinMikrofon, false},  // baska ana makine
		{"http://127.0.0.1:43123/", IzinKonum, false},     // medya disi
		{"http://127.0.0.1:43123/", IzinBildirim, false},
		{"http://127.0.0.1:43123/", IzinPanoOkuma, false},
		{"about:blank", IzinMikrofon, false},
	}
	for _, d := range durumlar {
		if _, ver := izinKarari(d.adres, d.tur, izinli, false, false); ver != d.ver {
			t.Errorf("izinKarari(%q, %v) = %v, beklenen %v", d.adres, d.tur, ver, d.ver)
		}
		// KameraYok (Asama 8.3, masa penceresi): kamera hicbir kokene; gerisi ayni.
		if _, ver := izinKarari(d.adres, d.tur, izinli, true, false); ver != (d.ver && d.tur != IzinKamera) {
			t.Errorf("KameraYok: izinKarari(%q, %v) = %v", d.adres, d.tur, ver)
		}
		// MikrofonYok (Asama 8.3, el penceresi): mikrofon hicbir kokene; kamera
		// yalniz el sayfasinin kokenine.
		if _, ver := izinKarari(d.adres, d.tur, izinli, false, true); ver != (d.ver && d.tur != IzinMikrofon) {
			t.Errorf("MikrofonYok: izinKarari(%q, %v) = %v", d.adres, d.tur, ver)
		}
	}
	// Masa penceresi (KameraYok) ile el penceresi (MikrofonYok) birlikte: iki
	// pencerenin hicbiri digerinin aygitini alamaz.
	for _, tur := range []IzinTuru{IzinMikrofon, IzinKamera} {
		if _, ver := izinKarari("http://127.0.0.1:43123/", tur, izinli, true, true); ver {
			t.Errorf("KameraYok+MikrofonYok: %v verildi", tur)
		}
	}
	elIzinli, _ := kokenKumesi([]string{"http://127.0.0.1:50001"})
	for _, d := range []struct {
		adres string
		tur   IzinTuru
		ver   bool
	}{
		{"http://127.0.0.1:50001/", IzinKamera, true},
		{"http://127.0.0.1:50001/", IzinMikrofon, false},
		{"http://127.0.0.1:43123/", IzinKamera, false}, // masa vekilinin kokeni el penceresinde kamera alamaz
		{"http://127.0.0.1:50001/", IzinKonum, false},
		{"http://127.0.0.1:50001/", IzinPanoOkuma, false},
		{"http://127.0.0.1:50001/", IzinBildirim, false},
	} {
		if _, ver := izinKarari(d.adres, d.tur, elIzinli, false, true); ver != d.ver {
			t.Errorf("el penceresi: izinKarari(%q, %v) = %v, beklenen %v", d.adres, d.tur, ver, d.ver)
		}
	}
	if _, err := kokenKumesi([]string{"127.0.0.1:43123"}); err == nil {
		t.Error("şemasız köken kabul edildi")
	}
}

func TestKonumHesapla(t *testing.T) {
	alan := Dikdortgen{Sol: 0, Ust: 0, Sag: 2560, Alt: 1528} // 150% ölçekte 1707x1019 mantıksal
	if r := konumHesapla(AltOrta(900, 260, 24), alan); r != (Dikdortgen{830, 1244, 1730, 1504}) {
		t.Errorf("AltOrta: %v", r)
	}
	if r := konumHesapla(AltSag(420, 300, 12), alan); r != (Dikdortgen{2128, 1216, 2548, 1516}) {
		t.Errorf("AltSag: %v", r)
	}
	if r := konumHesapla(AltSag(420, 300, 12), Dikdortgen{Sol: -1920, Ust: 100, Sag: 0, Alt: 1140}); r != (Dikdortgen{-432, 828, -12, 1128}) {
		t.Errorf("AltSag ikinci ekran: %v", r)
	}
	if r := konumHesapla(AltSag(5000, 300, 50), alan); r != (Dikdortgen{0, 1228, 2560, 1528}) {
		t.Errorf("AltSag kırpma: %v", r)
	}
	if r := konumHesapla(TamCalismaAlani(), alan); r != alan {
		t.Errorf("TamCalismaAlani: %v", r)
	}
	if r := konumHesapla(Mutlak(-100, 50, 300, 200), alan); r != (Dikdortgen{-100, 50, 200, 250}) {
		t.Errorf("Mutlak: %v", r)
	}
	// Calisma alanindan buyuk boyut kirpilir; ikinci ekran (sol ust kayik).
	ikinci := Dikdortgen{Sol: -1920, Ust: 100, Sag: 0, Alt: 1140}
	if r := konumHesapla(AltOrta(4000, 300, 2000), ikinci); r != (Dikdortgen{-1920, 840, 0, 1140}) {
		t.Errorf("kırpma: %v", r)
	}
}

// TestKonumKacin (Asama 8.3): el penceresi (sag alt) dar ekranda masa
// penceresinin (alt orta) uzerine binmez, ustune tasinir; genis ekranda
// yeri degismez; calisma alaninin ustunden tasmaz.
func TestKonumKacin(t *testing.T) {
	masaK := AltOrtaOlcekli(820, 460, 6)
	el := AltSagOlcekli(420, 300, 12, &masaK)
	// 1920x1080, %100: kesismez.
	genis := Dikdortgen{0, 0, 1920, 1040}
	if r := konumHesapla(olcekle(el, 96), genis); r != (Dikdortgen{1488, 728, 1908, 1028}) {
		t.Errorf("geniş ekran: %v", r)
	}
	// 1920x1080 fiziksel, %125 (mantiksal 1536 genislik): kesisir, ustune tasinir.
	dar := Dikdortgen{0, 0, 1920, 1032}
	m := konumHesapla(olcekle(masaK, 120), dar)
	r := konumHesapla(olcekle(el, 120), dar)
	if m != (Dikdortgen{447, 449, 1472, 1024}) || r != (Dikdortgen{1380, 59, 1905, 434}) || r.kesisir(m) {
		t.Errorf("%%125: masa %v, el %v", m, r)
	}
	// Yer yetmezse calisma alaninin ustune yapisir (tasmaz).
	alcak := Dikdortgen{0, 100, 1366, 828}
	if r := konumHesapla(olcekle(el, 96), alcak); r.Ust != 100 || r.Yukseklik() != 300 {
		t.Errorf("alçak ekran: %v", r)
	}
	// Kacin'in kendi Kacin'i yok sayilir; olcekle girdiyi degistirmez.
	ic := AltSagOlcekli(10, 10, 0, &el)
	_ = olcekle(ic, 144)
	if el.Kacin != &masaK || !el.Olcekli || el.Genislik != 420 {
		t.Errorf("olcekle girdiyi değiştirdi: %+v", el)
	}
	if konumHesapla(AltSag(420, 300, 12), genis) != konumHesapla(Konum{Tur: KonumAltSag, Genislik: 420, Yukseklik: 300, Kenar: 12, Kacin: &Konum{}}, Dikdortgen{0, 0, 1920, 1040}) {
		t.Error("kesişmeyen Kacin yeri değiştirmemeli")
	}
}

func TestIletiCozKur(t *testing.T) {
	i := iletiCoz(`{"t":"mikrofon","veri":{"rms":-35.5}}`, "http://127.0.0.1:1/")
	if i.T != "mikrofon" || string(i.Veri) != `{"rms":-35.5}` || i.Kaynak != "http://127.0.0.1:1/" {
		t.Errorf("çözüm yanlış: %+v", i)
	}
	if i := iletiCoz(`"düz metin"`, ""); i.T != "" || string(i.Ham) != `"düz metin"` {
		t.Errorf("metin ileti: %+v", i)
	}
	if i := iletiCoz(`{"t":5}`, ""); i.T != "" {
		t.Errorf("sayı tür kabul edildi: %+v", i)
	}
	j, err := iletiKur("altyazi", map[string]string{"metin": "Merhaba"})
	if err != nil {
		t.Fatal(err)
	}
	var geri struct {
		T    string            `json:"t"`
		Veri map[string]string `json:"veri"`
	}
	if err := json.Unmarshal([]byte(j), &geri); err != nil || geri.T != "altyazi" || geri.Veri["metin"] != "Merhaba" {
		t.Errorf("kurulan ileti: %s %v", j, err)
	}
	if j, _ := iletiKur("goster", nil); j != `{"t":"goster"}` {
		t.Errorf("verisiz ileti: %s", j)
	}
	if _, err := iletiKur("", 1); err == nil {
		t.Error("boş tür kabul edildi")
	}
}

func TestTarayiciArgumanlari(t *testing.T) {
	a := tarayiciArgumanlari([]string{" --disable-features=X ", otomatikOynatmaArgumani, ""})
	if a != otomatikOynatmaArgumani+" --disable-features=X" {
		t.Errorf("argümanlar: %q", a)
	}
}

func TestAyarDenetle(t *testing.T) {
	if _, _, err := ayarDenetle(Ayar{VeriKlasoru: "x"}); err == nil {
		t.Error("adressiz ayar kabul edildi")
	}
	if _, _, err := ayarDenetle(Ayar{Adres: "http://127.0.0.1:1/"}); err == nil {
		t.Error("veri klasörsüz ayar kabul edildi")
	}
	_, ileti, err := ayarDenetle(Ayar{Adres: "http://127.0.0.1:5/masa", VeriKlasoru: "x"})
	if err != nil || !ileti["http://127.0.0.1:5"] || len(ileti) != 1 {
		t.Errorf("varsayılan ileti kökeni: %v %v", ileti, err)
	}
	if _, _, err := ayarDenetle(Ayar{Adres: "http://127.0.0.1:5/", VeriKlasoru: "x", MedyaKokenleri: []string{"yanlis"}}); err == nil || !strings.Contains(err.Error(), "geçersiz köken") {
		t.Errorf("geçersiz medya kökeni: %v", err)
	}
}

func TestYontemAdi(t *testing.T) {
	for y := YontemVarsayilan; y <= YontemYok; y++ {
		if g, ok := YontemAdi(y.String()); !ok || g != y {
			t.Errorf("yöntem %v gidiş-dönüş başarısız", y)
		}
	}
	if _, ok := YontemAdi("yok-boyle"); ok {
		t.Error("bilinmeyen yöntem kabul edildi")
	}
}

func TestBolgeEkran(t *testing.T) {
	durumlar := []struct {
		ad       string
		pencere  Dikdortgen
		b        Bolge
		dpr      float64
		beklenen Dikdortgen
	}{
		{"dpr 1", Dikdortgen{100, 200, 520, 500}, Bolge{350, 8, 60, 26}, 1, Dikdortgen{450, 208, 510, 234}},
		// 1,25: kenarlar disa yuvarlanir (350,625 → 350; 410,9375 → 411).
		{"dpr 1,25", Dikdortgen{100, 200, 520, 500}, Bolge{280.5, 6.5, 48.25, 20.75}, 1.25, Dikdortgen{450, 208, 511, 235}},
		{"dpr 1,5 eksi koordinatli monitor", Dikdortgen{-1700, -300, -1070, 150}, Bolge{10, 4, 40, 20}, 1.5, Dikdortgen{-1685, -294, -1625, -264}},
		{"dpr 2 eksi CSS", Dikdortgen{-50, -50, 50, 50}, Bolge{-0.25, -0.25, 1, 1}, 2, Dikdortgen{-51, -51, -48, -48}},
		{"dpr 0 → 1", Dikdortgen{10, 10, 100, 100}, Bolge{5, 5, 10, 10}, 0, Dikdortgen{15, 15, 25, 25}},
	}
	for _, d := range durumlar {
		if g := BolgeEkran(d.pencere, d.b, d.dpr); g != d.beklenen {
			t.Errorf("%s: BolgeEkran = %v; beklenen %v", d.ad, g, d.beklenen)
		}
	}
	// NaN ve sonsuz DPR da 1 sayilir.
	if g := BolgeEkran(Dikdortgen{0, 0, 10, 10}, Bolge{1, 1, 2, 2}, math.NaN()); g != (Dikdortgen{1, 1, 3, 3}) {
		t.Errorf("NaN dpr: %v", g)
	}
	if g := BolgeEkran(Dikdortgen{0, 0, 10, 10}, Bolge{1, 1, 2, 2}, math.Inf(1)); g != (Dikdortgen{1, 1, 3, 3}) {
		t.Errorf("sonsuz dpr: %v", g)
	}
}

func TestBolgeDurumu(t *testing.T) {
	b := []Dikdortgen{{100, 100, 160, 126}}
	const pay = 6
	// Disaridayken yalniz dikdortgenin kendisi (Sag/Alt dahil degil).
	for _, d := range []struct {
		x, y int
		ic   bool
	}{{99, 110, false}, {100, 110, true}, {159, 125, true}, {160, 110, false}, {130, 126, false}, {130, 99, false}} {
		if g := BolgeDurumu(false, d.x, d.y, b, pay); g != d.ic {
			t.Errorf("disaridan (%d,%d) = %v; beklenen %v", d.x, d.y, g, d.ic)
		}
	}
	// Icerideyken pay kadar genisletilmis dikdortgen.
	for _, d := range []struct {
		x, y int
		ic   bool
	}{{160, 110, true}, {165, 110, true}, {166, 110, false}, {94, 110, true}, {93, 110, false}, {130, 131, true}, {130, 132, false}, {130, 94, true}, {130, 93, false}} {
		if g := BolgeDurumu(true, d.x, d.y, b, pay); g != d.ic {
			t.Errorf("iceriden (%d,%d) = %v; beklenen %v", d.x, d.y, g, d.ic)
		}
	}
	// Sinirda titreyen imlec: her gecis sayilir; sinirin iki yaninda 1-3 px
	// gidip gelen imlec durumu degistirmez.
	yol := []int{90, 99, 100, 98, 101, 95, 99, 97, 101, 94, 93, 97, 99, 98, 100, 99, 95}
	icerde, gecis := false, 0
	var durumlar []bool
	for _, x := range yol {
		yeni := BolgeDurumu(icerde, x, 110, b, pay)
		if yeni != icerde {
			gecis++
		}
		icerde = yeni
		durumlar = append(durumlar, icerde)
	}
	beklenen := []bool{false, false, true, true, true, true, true, true, true, true, false, false, false, false, true, true, true}
	if gecis != 3 {
		t.Errorf("gecis sayisi %d; beklenen 3 (gir, cik, gir); durumlar %v", gecis, durumlar)
	}
	for i := range beklenen {
		if durumlar[i] != beklenen[i] {
			t.Errorf("adim %d (x=%d): %v; beklenen %v", i, yol[i], durumlar[i], beklenen[i])
		}
	}
	// Birden cok bolge, bos liste, eksi pay.
	iki := []Dikdortgen{{0, 0, 10, 10}, {-40, -40, -20, -20}}
	if !BolgeDurumu(false, -30, -30, iki, pay) || BolgeDurumu(false, -10, -10, iki, pay) {
		t.Error("ikinci (eksi koordinatli) bolge taninmadi ya da aradaki nokta icerde sayildi")
	}
	if BolgeDurumu(true, 0, 0, nil, pay) {
		t.Error("bos bolge listesi icerde saydi")
	}
	if BolgeDurumu(true, 10, 5, iki, -3) {
		t.Error("eksi pay sifir sayilmadi")
	}
}

func TestOlcekle(t *testing.T) {
	k := AltOrtaOlcekli(800, 440, 8)
	for _, d := range []struct {
		dpi       int
		g, y, kny int
	}{{96, 800, 440, 8}, {120, 1000, 550, 10}, {144, 1200, 660, 12}, {0, 800, 440, 8}} {
		o := olcekle(k, d.dpi)
		if o.Olcekli || o.Genislik != d.g || o.Yukseklik != d.y || o.Kenar != d.kny || o.Tur != KonumAltOrta {
			t.Errorf("dpi %d: %+v", d.dpi, o)
		}
	}
	// Olceksiz konum oldugu gibi kalir.
	if o := olcekle(AltOrta(900, 260, 24), 144); o != AltOrta(900, 260, 24) {
		t.Errorf("olceksiz: %+v", o)
	}
	alan := Dikdortgen{Sol: 0, Ust: 0, Sag: 2560, Alt: 1528}
	if r := konumHesapla(olcekle(k, 144), alan); r != (Dikdortgen{680, 856, 1880, 1516}) {
		t.Errorf("%%150 alt orta: %v", r)
	}
}

func TestGezintiIzinli(t *testing.T) {
	izinli, _ := kokenKumesi([]string{"http://127.0.0.1:43123"})
	for _, d := range []struct {
		adres string
		izin  bool
	}{
		{"http://127.0.0.1:43123/onek/?masa=1", true},
		{"http://127.0.0.1:43123", true},
		{"HTTP://127.0.0.1:43123/x", true},
		{"about:blank", true},
		{"about:srcdoc", true},
		{"http://127.0.0.1:43124/", false},  // baska yerel port: cerez sizardi
		{"https://127.0.0.1:43123/", false}, // sema farkli
		{"http://localhost:43123/", false},
		{"http://evil.example/", false},
		{"data:text/html,x", false},
		{"javascript:alert(1)", false},
		{"file:///C:/Windows/win.ini", false},
		{"", false},
	} {
		if g := gezintiIzinli(d.adres, izinli); g != d.izin {
			t.Errorf("gezintiIzinli(%q) = %v; beklenen %v", d.adres, g, d.izin)
		}
	}
}

func TestBolgeIletisiCoz(t *testing.T) {
	dpr, b, err := BolgeIletisiCoz(json.RawMessage(`{"dpr":1.25,"bolgeler":[{"x":10,"y":20,"w":300,"h":40},{"x":1,"y":2,"w":0,"h":5},{"x":5,"y":5,"w":-1,"h":5}]}`))
	if err != nil || dpr != 1.25 || len(b) != 1 || b[0] != (Bolge{10, 20, 300, 40}) {
		t.Fatalf("cozum: %v %v %v", dpr, b, err)
	}
	if _, _, err := BolgeIletisiCoz(json.RawMessage(`{"dpr":0,"bolgeler":[]}`)); err == nil {
		t.Error("DPR 0 kabul edildi")
	}
	if _, _, err := BolgeIletisiCoz(json.RawMessage(`{"dpr":1,"bolgeler":[{"x":1e300,"y":0,"w":1,"h":1}]}`)); err != nil {
		t.Errorf("asiri buyuk sayi atilmali, hata olmamali: %v", err)
	}
	if _, b, _ := BolgeIletisiCoz(json.RawMessage(`{"dpr":1,"bolgeler":[{"x":1e300,"y":0,"w":1,"h":1}]}`)); len(b) != 0 {
		t.Errorf("asiri buyuk bolge atilmali: %v", b)
	}
	if _, _, err := BolgeIletisiCoz(json.RawMessage(`bozuk`)); err == nil {
		t.Error("bozuk ileti kabul edildi")
	}
	var cok strings.Builder
	cok.WriteString(`{"dpr":1,"bolgeler":[`)
	for i := 0; i < EnCokBolge+10; i++ {
		if i > 0 {
			cok.WriteString(",")
		}
		cok.WriteString(`{"x":1,"y":1,"w":2,"h":2}`)
	}
	cok.WriteString(`]}`)
	if _, b, err := BolgeIletisiCoz(json.RawMessage(cok.String())); err != nil || len(b) != EnCokBolge {
		t.Errorf("sinir: %d %v", len(b), err)
	}
}

// TestKonumMonitor (bindirme): monitoru kaplayan konum, verilen
// monitor dikdortgeninin tamamidir (gorev cubugu dahil; pencere_windows
// noktanin monitorunu verir); olcekleme ve kacinma uygulanmaz.
func TestKonumMonitor(t *testing.T) {
	m := Dikdortgen{Sol: -2560, Ust: 0, Sag: 0, Alt: 1600}
	k := MonitorKonumu(-1280, 800)
	if k.Tur != KonumMonitor || k.X != -1280 || k.Y != 800 {
		t.Fatalf("konum: %+v", k)
	}
	if r := konumHesapla(olcekle(k, 144), m); r != m {
		t.Fatalf("monitör: %v", r)
	}
}
