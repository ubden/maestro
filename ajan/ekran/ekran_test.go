package ekran

import (
	"bytes"
	"image/jpeg"
	"image/png"
	"testing"

	"github.com/ubden/maestro/protokol"
)

func dik(s, u, g, y int) protokol.Dikdortgen {
	return protokol.Dikdortgen{Sol: s, Ust: u, Genislik: g, Yukseklik: y}
}

// uc monitorlu duzen: solda 1920x1080 %100 (ust kenari -300'de), ortada
// birincil 2560x1440 %125, sagda 3840x2160 %200 (dikey kaydirilmis), ayrica
// %150'lik dizustu ekrani altta.
func duzen() []protokol.Monitor {
	return []protokol.Monitor{
		{Ad: `\\.\DISPLAY2`, Bolge: dik(2560, 200, 3840, 2160), Calisma: dik(2560, 200, 3840, 2100), DPI: 192, Olcek: 2},
		{Ad: `\\.\DISPLAY1`, Bolge: dik(0, 0, 2560, 1440), Calisma: dik(0, 0, 2560, 1392), DPI: 120, Olcek: 1.25, Birincil: true},
		{Ad: `\\.\DISPLAY3`, Bolge: dik(-1920, -300, 1920, 1080), Calisma: dik(-1920, -300, 1920, 1040), DPI: 96, Olcek: 1},
		{Ad: `\\.\DISPLAY4`, Bolge: dik(0, 1440, 1920, 1200), Calisma: dik(0, 1440, 1920, 1152), DPI: 144, Olcek: 1.5},
	}
}

func TestMonitorNumaralamaVeSanalEkran(t *testing.T) {
	l := MonitorleriNumarala(duzen())
	bek := []string{`\\.\DISPLAY3`, `\\.\DISPLAY1`, `\\.\DISPLAY4`, `\\.\DISPLAY2`} // soldan saga, eşitse yukarıdan aşağı
	for i, m := range l {
		if m.Ad != bek[i] || m.No != i+1 {
			t.Errorf("sıra %d: %s no %d, beklenen %s", i, m.Ad, m.No, bek[i])
		}
	}
	if s := SanalEkran(l); s != dik(-1920, -300, 1920+2560+3840, 2640+300) {
		t.Errorf("sanal ekran %v", s)
	}
	if n := MonitorBul(l, dik(-100, 100, 400, 300)); n != 2 {
		t.Errorf("çoğu birincilde olan pencere: monitör %d", n)
	}
	if n := MonitorBul(l, dik(-1500, -250, 100, 100)); n != 1 {
		t.Errorf("sol monitör: %d", n)
	}
	if n := MonitorBul(l, dik(9000, 9000, 10, 10)); n != 4 {
		t.Errorf("dışarıdaki pencere en yakın monitöre: %d", n)
	}
	if KomsuMonitor(l, 4, 1) != 1 || KomsuMonitor(l, 1, -1) != 4 || KomsuMonitor(l, 2, 1) != 3 {
		t.Error("komşu monitör sarmalı")
	}
	if KomsuMonitor(l[:1], 1, 1) != 1 {
		t.Error("tek monitörde kendisi")
	}
}

func TestAlanCoz(t *testing.T) {
	l := MonitorleriNumarala(duzen())
	s := SanalEkran(l)
	on := &protokol.PencereBilgisi{Bolge: dik(100, 100, 800, 600)}
	alan, mon, b, err := AlanCoz(protokol.EkranArg{}, l, s, on)
	if err != nil || alan != protokol.AlanHepsi || b != s || mon != 0 {
		t.Errorf("hepsi: %s %d %v %v", alan, mon, b, err)
	}
	alan, mon, b, err = AlanCoz(protokol.EkranArg{Monitor: 4}, l, s, on)
	if err != nil || alan != protokol.AlanMonitor || mon != 4 || b != dik(2560, 200, 3840, 2160) {
		t.Errorf("monitör 4: %s %d %v %v", alan, mon, b, err)
	}
	if _, _, _, err := AlanCoz(protokol.EkranArg{Alan: protokol.AlanMonitor, Monitor: 5}, l, s, on); HataKodu(err) != protokol.HataMonitorYok {
		t.Errorf("monitör 5: %v", err)
	}
	bolge := dik(-2000, -400, 500, 500)
	_, mon, b, err = AlanCoz(protokol.EkranArg{Bolge: &bolge}, l, s, on)
	if err != nil || b != dik(-1920, -300, 420, 400) || mon != 1 {
		t.Errorf("kırpılan bölge: %v %d %v", b, mon, err)
	}
	dis := dik(20000, 0, 10, 10)
	if _, _, _, err := AlanCoz(protokol.EkranArg{Bolge: &dis}, l, s, on); HataKodu(err) != protokol.HataGecersizArg {
		t.Errorf("dış bölge: %v", err)
	}
	_, mon, b, err = AlanCoz(protokol.EkranArg{Alan: protokol.AlanPencere}, l, s, on)
	if err != nil || b != on.Bolge || mon != 2 {
		t.Errorf("pencere: %v %d %v", b, mon, err)
	}
	if _, _, _, err := AlanCoz(protokol.EkranArg{Alan: protokol.AlanPencere}, l, s, nil); HataKodu(err) != protokol.HataPencereYok {
		t.Errorf("ön plansız: %v", err)
	}
	if _, _, _, err := AlanCoz(protokol.EkranArg{Alan: "tuhaf"}, l, s, nil); HataKodu(err) != protokol.HataGecersizArg {
		t.Errorf("bilinmeyen alan: %v", err)
	}
}

func TestCiktiBoyutu(t *testing.T) {
	durumlar := []struct {
		b       protokol.Dikdortgen
		olcek   float64
		enBuyuk int
		g, y    int
	}{
		{dik(0, 0, 1920, 1080), 0, 0, 1920, 1080},
		{dik(0, 0, 1920, 1080), 0.5, 0, 960, 540},
		{dik(-1920, -300, 8320, 2940), 0, 1600, 1600, 565},
		{dik(0, 0, 3840, 2160), 0.5, 1280, 1280, 720},
		{dik(0, 0, 3840, 2160), 0.25, 1280, 960, 540},
		{dik(0, 0, 1, 1), 0.1, 0, 1, 1},
	}
	for _, d := range durumlar {
		g, y, s, err := CiktiBoyutu(d.b, d.olcek, d.enBuyuk)
		if err != nil || g != d.g || y != d.y || s != float64(g)/float64(d.b.Genislik) {
			t.Errorf("%v %.2f %d → %dx%d %.4f %v, beklenen %dx%d", d.b, d.olcek, d.enBuyuk, g, y, s, err, d.g, d.y)
		}
	}
	for _, kotu := range []struct {
		b protokol.Dikdortgen
		o float64
		e int
	}{{dik(0, 0, 100, 100), 1.5, 0}, {dik(0, 0, 100, 100), -0.1, 0}, {dik(0, 0, 100, 100), 0, 8}, {dik(0, 0, 0, 10), 0, 0}, {dik(0, 0, 20000, 10), 0, 0}} {
		if _, _, _, err := CiktiBoyutu(kotu.b, kotu.o, kotu.e); err == nil {
			t.Errorf("kabul edildi: %+v", kotu)
		}
	}
}

func TestMonitoreTasiVeYasla(t *testing.T) {
	kaynak := dik(0, 0, 1920, 1040)   // %100
	hedef := dik(1920, 0, 3840, 2100) // %200: fiziksel boyut iki katı
	p := dik(480, 260, 960, 520)
	if r := MonitoreTasi(p, kaynak, hedef); r != dik(1920+960, 525, 1920, 1050) {
		t.Errorf("%%100 → %%200: %v", r)
	}
	// Hedefe sığmayan pencere küçülür ve içinde kalır.
	if r := MonitoreTasi(dik(-100, -50, 3000, 1200), kaynak, dik(0, 0, 1280, 720)); r.Sol < 0 || r.Ust < 0 || r.Sag() > 1280 || r.Alt() > 720 {
		t.Errorf("sığdırma: %v", r)
	}
	c := dik(-1920, -300, 1921, 1041)
	for yon, bek := range map[string]protokol.Dikdortgen{
		protokol.PencereYaslaSol: dik(-1920, -300, 960, 1041), protokol.PencereYaslaSag: dik(-960, -300, 961, 1041),
		protokol.PencereYaslaUst: dik(-1920, -300, 1921, 520), protokol.PencereYaslaAlt: dik(-1920, 220, 1921, 521),
	} {
		if r, ok := Yasla(c, yon); !ok || r != bek {
			t.Errorf("%s: %v", yon, r)
		}
	}
	if _, ok := Yasla(c, "capraz"); ok {
		t.Error("bilinmeyen yön")
	}
}

// TestCerceveDuzelt: Windows 10/11 pencerelerinin gorunmez kenarlari
// (GetWindowRect gorunen cerceveden 7 px genis, ustte 0) hesaba katilir.
func TestCerceveDuzelt(t *testing.T) {
	pencere := dik(93, 100, 814, 607)
	gorunen := dik(100, 100, 800, 600)
	if r := CerceveDuzelt(dik(0, 0, 960, 1040), pencere, gorunen); r != dik(-7, 0, 974, 1047) {
		t.Errorf("düzeltme: %v", r)
	}
	if r := CerceveDuzelt(dik(0, 0, 960, 1040), dik(0, 0, 0, 0), gorunen); r != dik(0, 0, 960, 1040) {
		t.Errorf("bilinmeyen çerçeve: %v", r)
	}
}

func pen(h, baslik, surec string, on, uyg bool) protokol.PencereBilgisi {
	return protokol.PencereBilgisi{Tutamac: h, Baslik: baslik, Surec: surec, OnPlan: on, Uygulama: uyg}
}

func TestPencereSec(t *testing.T) {
	l := []protokol.PencereBilgisi{
		pen("0x10", "Belge1 - Not Defteri", "notepad.exe", false, true),
		pen("0x20", "Gelen Kutusu - Outlook", "OUTLOOK.EXE", true, true),
		pen("0x30", "İŞ PLANI.xlsx - Excel", "EXCEL.EXE", false, true),
		pen("0x40", "Belge2 - Not Defteri", "notepad.exe", false, true),
		pen("0x50", "Not Defteri ipucu", "notepad.exe", false, false),
	}
	sec := func(s protokol.PencereSecici) (string, int, string) {
		p, ad, err := PencereSec(l, s)
		return p.Tutamac, len(ad), HataKodu(err)
	}
	durumlar := []struct {
		s    protokol.PencereSecici
		h    string
		aday int
		hata string
	}{
		{protokol.PencereSecici{}, "0x20", 0, ""},
		{protokol.PencereSecici{Tutamac: "0x30"}, "0x30", 0, ""},
		{protokol.PencereSecici{Tutamac: "48"}, "0x30", 0, ""},
		{protokol.PencereSecici{Tutamac: "0x99"}, "", 0, protokol.HataPencereYok},
		{protokol.PencereSecici{Tutamac: "kotu"}, "", 0, protokol.HataGecersizArg},
		{protokol.PencereSecici{Surec: "excel"}, "0x30", 0, ""},
		{protokol.PencereSecici{Baslik: "iş planı"}, "0x30", 0, ""},
		{protokol.PencereSecici{Baslik: "IS PLANI"}, "0x30", 0, ""},
		{protokol.PencereSecici{Surec: "notepad"}, "", 2, protokol.HataCokPencere},
		{protokol.PencereSecici{Surec: "notepad", Baslik: "belge2"}, "0x40", 0, ""},
		{protokol.PencereSecici{Baslik: "*outlook"}, "0x20", 0, ""},
		{protokol.PencereSecici{Baslik: "belge? - not defteri"}, "", 2, protokol.HataCokPencere},
		{protokol.PencereSecici{Baslik: "ipucu"}, "0x50", 0, ""},
		{protokol.PencereSecici{Surec: "word"}, "", 0, protokol.HataPencereYok},
	}
	for _, d := range durumlar {
		h, n, kod := sec(d.s)
		if h != d.h || n != d.aday || kod != d.hata {
			t.Errorf("%+v → %s aday %d hata %q, beklenen %s %d %q", d.s, h, n, kod, d.h, d.aday, d.hata)
		}
	}
	// Birden cok uyan icinde on plandaki secilir.
	l[3].OnPlan, l[1].OnPlan = true, false
	if h, _, kod := sec(protokol.PencereSecici{Surec: "notepad.exe"}); h != "0x40" || kod != "" {
		t.Errorf("ön plandaki: %s %s", h, kod)
	}
	if _, _, err := PencereSec(nil, protokol.PencereSecici{}); HataKodu(err) != protokol.HataPencereYok {
		t.Errorf("boş liste: %v", err)
	}
}

func TestUygulamaDegistirHedef(t *testing.T) {
	l := []protokol.PencereBilgisi{
		pen("0x1", "A", "", true, true), pen("0x2", "ipucu", "", false, false), pen("0x3", "B", "", false, true), pen("0x4", "C", "", false, true),
	}
	if p, ok := UygulamaDegistirHedef(l, "sonraki"); !ok || p.Tutamac != "0x3" {
		t.Errorf("sonraki: %v %v", p, ok)
	}
	if p, ok := UygulamaDegistirHedef(l, "onceki"); !ok || p.Tutamac != "0x4" {
		t.Errorf("önceki: %v %v", p, ok)
	}
	l[0].OnPlan, l[3].OnPlan = false, true // on plan en altta
	if p, ok := UygulamaDegistirHedef(l, "sonraki"); !ok || p.Tutamac != "0x1" {
		t.Errorf("sarma: %v %v", p, ok)
	}
	if _, ok := UygulamaDegistirHedef(l[:1], "sonraki"); !ok {
		t.Error("ön plan olmayan tek pencere seçilebilmeli")
	}
	tek := []protokol.PencereBilgisi{pen("0x1", "A", "", true, true)}
	if _, ok := UygulamaDegistirHedef(tek, "sonraki"); ok {
		t.Error("tek (ön plan) pencerede hedef yok")
	}
	if _, ok := UygulamaDegistirHedef(nil, "onceki"); ok {
		t.Error("boş")
	}
}

func TestBaslikVeSurecUyar(t *testing.T) {
	if !BaslikUyar("ŞUBAT RAPORU", "şubat raporu.docx - Word") || !BaslikUyar("istanbul", "İSTANBUL Haritası") || BaslikUyar("ankara", "İstanbul") {
		t.Error("Türkçe harf duyarsız içinde geçme")
	}
	if !BaslikUyar("*.pdf - adobe*", "Teklif 2026.pdf - Adobe Acrobat") || BaslikUyar("*.pdf", "teklif.docx") || !BaslikUyar("a/b*", "a/b c") {
		t.Error("joker")
	}
	if !SurecUyar("Notepad", "notepad.exe") || !SurecUyar("notepad.EXE", "Notepad.exe") || SurecUyar("note", "notepad.exe") || SurecUyar("", "x") {
		t.Error("süreç adı")
	}
	if h, err := TutamacCoz(" 0x1A2b "); err != nil || h != 0x1a2b || TutamacYaz(h) != "0x1a2b" {
		t.Errorf("tutamaç: %v %v", h, err)
	}
	if _, err := TutamacCoz("0"); err == nil {
		t.Error("sıfır tutamaç")
	}
	if !KabukPenceresi("Progman") || KabukPenceresi("Notepad") {
		t.Error("kabuk penceresi")
	}
}

// desenKare, her pikseli (x, y)'den turetilen sentetik karedir.
func desenKare(g, y int) *Kare {
	k := YeniKare(g, y)
	for j := 0; j < y; j++ {
		for i := 0; i < g; i++ {
			p := 4 * (j*g + i)
			k.BGRA[p], k.BGRA[p+1], k.BGRA[p+2], k.BGRA[p+3] = byte(i), byte(j), byte(i+j), 0
		}
	}
	return k
}

func TestOlcekleAlanOrtalamasi(t *testing.T) {
	k := YeniKare(4, 2)
	// sol 2x2 blok: B 0,100,200,100 → ort 100; sag blok sabit 50.
	vals := []byte{0, 100, 50, 50, 200, 100, 50, 50}
	for i, v := range vals {
		k.BGRA[4*i], k.BGRA[4*i+1], k.BGRA[4*i+2] = v, v, v
	}
	o := Olcekle(k, 2, 1)
	if o.Genislik != 2 || o.Yukseklik != 1 || o.BGRA[0] != 100 || o.BGRA[4] != 50 {
		t.Fatalf("2x2 ortalama: %v", o.BGRA)
	}
	if Olcekle(k, 4, 2) != k || Olcekle(k, 10, 10) != k {
		t.Error("büyütme/eşit boyut kareyi aynen döndürmeli")
	}
	// Tek sayili boyutlarda her kaynak pikseli tam bir hucreye girer.
	for _, b := range [][4]int{{1921, 1081, 960, 540}, {7, 5, 3, 2}, {1000, 3, 999, 1}, {5, 5, 1, 1}} {
		src := desenKare(b[0], b[1])
		o := Olcekle(src, b[2], b[3])
		if !o.Gecerli() || o.Genislik != b[2] || o.Yukseklik != b[3] {
			t.Fatalf("%v: %dx%d", b, o.Genislik, o.Yukseklik)
		}
		a := araliklar(b[0], b[2])
		if a[0] != 0 || a[len(a)-1] != b[0] {
			t.Fatalf("aralık uçları %v", a)
		}
		for i := 1; i < len(a); i++ {
			if a[i] <= a[i-1] {
				t.Fatalf("boş hücre %v", a)
			}
		}
	}
}

func TestKodlaVeOzet(t *testing.T) {
	k := desenKare(64, 48)
	b, bicim, err := Kodla(k, "", 0)
	if err != nil || bicim != protokol.BicimPNG {
		t.Fatal(err)
	}
	img, err := png.Decode(bytes.NewReader(b))
	if err != nil || img.Bounds().Dx() != 64 || img.Bounds().Dy() != 48 {
		t.Fatalf("PNG: %v %v", err, img.Bounds())
	}
	r, g, bb, a := img.At(10, 20).RGBA()
	if r>>8 != 30 || g>>8 != 20 || bb>>8 != 10 || a>>8 != 255 {
		t.Errorf("piksel (10,20): %d %d %d %d (BGRA→RGBA, saydamsız)", r>>8, g>>8, bb>>8, a>>8)
	}
	j, bicim, err := Kodla(k, protokol.BicimJPEG, 70)
	if err != nil || bicim != protokol.BicimJPEG {
		t.Fatal(err)
	}
	if ji, err := jpeg.Decode(bytes.NewReader(j)); err != nil || ji.Bounds().Dx() != 64 {
		t.Fatalf("JPEG: %v", err)
	}
	if _, _, err := Kodla(k, "gif", 0); HataKodu(err) != protokol.HataGecersizArg {
		t.Errorf("bilinmeyen biçim: %v", err)
	}
	if _, _, err := Kodla(k, protokol.BicimJPEG, 101); err == nil {
		t.Error("kalite 101")
	}
	if Ozet([]byte("abc")) != "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad" {
		t.Error("SHA-256")
	}
	if v := Varyans(YeniKare(100, 100)); v != 0 {
		t.Errorf("boş kare varyansı %f", v)
	}
	if v := Varyans(desenKare(200, 120)); v < 100 {
		t.Errorf("desenli kare varyansı %f", v)
	}
}
