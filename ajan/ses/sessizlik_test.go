package ses

import (
	"math"
	"math/rand"
	"testing"
)

// TestSessizlikOlcutu: saniyelik olcutun durum makinesi (sessizlik.go).
func TestSessizlikOlcutu(t *testing.T) {
	var s sessizlikDenetimi
	for i := 1; i < SessizSure; i++ {
		s.saniye(-119, -55) // kesilmis dahili dizinin olculen degerleri
	}
	if s.d.Vermiyor || s.d.OluSaniye != SessizSure-1 {
		t.Fatalf("%d sn sonra uyari erken: %+v", SessizSure-1, s.d)
	}
	s.saniye(-120, -100)
	if !s.d.Vermiyor || !s.d.Olculdu || s.d.TabanDbFS != -120 {
		t.Fatalf("%d sn olu saniyeden sonra uyari olmali: %+v", SessizSure, s.d)
	}
	// Arada kalan saniye (zayif ama -50'yi asan sizinti) durumu degistirmez, sayaci sifirlar.
	s.saniye(-119, -45)
	if !s.d.Vermiyor || s.d.OluSaniye != 0 {
		t.Fatalf("arada kalan saniye: %+v", s.d)
	}
	// Taban yukselince (kapak acildi) uc saniyede kalkar.
	s.saniye(-80, -70)
	s.saniye(-80, -70)
	if !s.d.Vermiyor {
		t.Fatal("iki canli saniyede kalkmamali")
	}
	s.saniye(-80, -70)
	if s.d.Vermiyor {
		t.Fatal("uc canli saniyede kalkmali")
	}
	// Yeniden bozulursa yeniden SessizSure gerekir.
	for i := 0; i < SessizSure; i++ {
		s.saniye(-119, -60)
	}
	if !s.d.Vermiyor {
		t.Fatal("yeniden bozulma")
	}
	// Guclu ses (alkis duzeyi) uyariyi hemen kaldirir (gurultu kapili mikrofon).
	s.saniye(-120, -20)
	if s.d.Vermiyor || s.d.OluSaniye != 0 {
		t.Fatalf("guclu ses kaldirmali: %+v", s.d)
	}
	// Sessiz ama gercek oda: taban -100'un ustunde; hic uyari yok.
	var oda sessizlikDenetimi
	for i := 0; i < 3*SessizSure; i++ {
		oda.saniye(-92, -85)
	}
	if oda.d.Vermiyor || oda.d.OluSaniye != 0 {
		t.Fatalf("sessiz oda uyari vermemeli: %+v", oda.d)
	}
}

// sabitGurultu, verilen RMS (dBFS) duzeyinde beyaz gurultu ornekleri uretir.
func sabitGurultu(r *rand.Rand, n int, dbfs float64) []float32 {
	g := math.Pow(10, dbfs/20)
	o := make([]float32, n)
	for i := range o {
		o[i] = float32(r.NormFloat64() * g)
	}
	return o
}

// TestAlgilayiciSessizlik: algilayici saniyelik tabani ve tepeyi olcer;
// dijital sessizlikte (kesilmis mikrofon) SessizSure sonunda uyari verir,
// gercek oda gurultusunde vermez, tek bir guclu vurus uyariyi kaldirir.
func TestAlgilayiciSessizlik(t *testing.T) {
	r := rand.New(rand.NewSource(7))
	a := YeniAlgilayici(VarsayilanAyarlar(8))
	sn := AnalizHizi
	// 61 sn neredeyse sifir: -125 dBFS sizinti, saniyede bir -60 dBFS'lik zayif tik.
	for i := 0; i <= SessizSure; i++ {
		o := sabitGurultu(r, sn, -125)
		for j := 0; j < 80; j++ {
			o[sn/2+j] += float32(0.001 * math.Sin(float64(j)))
		}
		a.Isle(o)
	}
	d := a.SesDurumu()
	if !d.Vermiyor || !d.Olculdu || d.TabanDbFS > SessizTabanDbFS || d.TepeDbFS > SessizTepeDbFS {
		t.Fatalf("kesilmis mikrofon: %+v", d)
	}
	// Guclu alkis benzeri vurus: uyari kalkar.
	o := sabitGurultu(r, sn, -125)
	for j := 0; j < 160; j++ {
		o[sn/3+j] = float32(0.5 * math.Exp(-float64(j)/20) * math.Sin(float64(j)*1.7))
	}
	a.Isle(o)
	if a.SesDurumu().Vermiyor {
		t.Fatalf("guclu vurustan sonra kalkmali: %+v", a.SesDurumu())
	}
	// Gercek oda: -75 dBFS gurultu, 90 sn: uyari yok.
	b := YeniAlgilayici(VarsayilanAyarlar(5))
	for i := 0; i < 90; i++ {
		b.Isle(sabitGurultu(r, sn, -75))
	}
	if d := b.SesDurumu(); d.Vermiyor || d.OluSaniye != 0 || d.TabanDbFS < -85 {
		t.Fatalf("gercek oda: %+v", d)
	}
	// Sifirla (aygit yeniden acildi) denetimi de sifirlar.
	a.Sifirla()
	if a.SesDurumu() != (SesDurumu{}) {
		t.Fatalf("sifirla: %+v", a.SesDurumu())
	}
}

// TestAygitBul: secim kimlikle, olmazsa adla bulunur.
func TestAygitBul(t *testing.T) {
	l := []AygitBilgisi{
		{Ad: "Mikrofon Dizisi (Realtek(R) Audio)", Kimlik: "{0.0.1.00000000}.{aaaa}", Varsayilan: true},
		{Ad: "Mikrofon (HD Pro Webcam C920)", Kimlik: "{0.0.1.00000000}.{bbbb}"},
	}
	durumlar := []struct {
		s    AygitSecimi
		sira int
	}{
		{AygitSecimi{}, -1},
		{AygitSecimi{Kimlik: "{0.0.1.00000000}.{BBBB}"}, 1},
		{AygitSecimi{Kimlik: "{0.0.1.00000000}.{cccc}", Ad: "Mikrofon (HD Pro Webcam C920)"}, 1},
		{AygitSecimi{Kimlik: "{0.0.1.00000000}.{cccc}", Ad: "mikrofon (hd pro webcam c920)"}, 1},
		{AygitSecimi{Kimlik: "{0.0.1.00000000}.{cccc}", Ad: "Mikrofon (USB)"}, -1},
		{AygitSecimi{Kimlik: "{0.0.1.00000000}.{aaaa}", Ad: "Mikrofon (HD Pro Webcam C920)"}, 0},
		{AygitSecimi{Kimlik: "  ", Ad: "  "}, -1},
	}
	for i, d := range durumlar {
		if g := AygitBul(l, d.s); g != d.sira {
			t.Errorf("%d: %+v → %d, %d bekleniyordu", i, d.s, g, d.sira)
		}
	}
}
