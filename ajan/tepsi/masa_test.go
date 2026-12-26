package tepsi

import (
	"strings"
	"testing"
)

// TestMasaMenusuIzinler: merkez izni ust sinirdir; tepsi
// secenekleri yalniz daraltir. Izin acikken yerel tercih (duraklat/surdur)
// aynen calisir; izin bilinmiyorsa (eski merkez) bugunku davranis.
func TestMasaMenusuIzinler(t *testing.T) {
	tablo := []struct {
		ad                string
		g                 MasaGosterim
		acMetin, durMetin string
		acEtkin, durEtkin bool
	}{
		{"izin bilinmiyor (eski merkez)", MasaGosterim{Acilabilir: true}, "Pencereyi aç", "Dinlemeyi duraklat", true, true},
		{"hepsi acik", MasaGosterim{Acilabilir: true, IzinVar: true, MasaIzni: true, DinlemeIzni: true, ElIzni: true},
			"Pencereyi aç", "Dinlemeyi duraklat", true, true},
		{"hepsi acik, yerelde duraklatilmis", MasaGosterim{Acilabilir: true, Duraklatildi: true, IzinVar: true, MasaIzni: true, DinlemeIzni: true, ElIzni: true},
			"Pencereyi aç", "Dinlemeyi sürdür", true, true},
		{"masa kapali", MasaGosterim{IzinVar: true, DinlemeIzni: true, ElIzni: true},
			"Pencereyi aç (merkezden kapatıldı)", "Dinlemeyi duraklat (merkezden kapatıldı)", false, false},
		{"masa kapali (denetleyici acilabilir dese de)", MasaGosterim{Acilabilir: true, IzinVar: true, DinlemeIzni: true},
			"Pencereyi aç (merkezden kapatıldı)", "Dinlemeyi duraklat (merkezden kapatıldı)", false, false},
		{"yalniz dinleme kapali: pencere elle acilir", MasaGosterim{Acilabilir: true, IzinVar: true, MasaIzni: true, ElIzni: true},
			"Pencereyi aç", "Dinlemeyi duraklat (merkezden kapatıldı)", true, false},
		{"dinleme kapali, yerel tercih korunur ve gorunur", MasaGosterim{Acilabilir: true, Duraklatildi: true, IzinVar: true, MasaIzni: true},
			"Pencereyi aç", "Dinlemeyi sürdür (merkezden kapatıldı)", true, false},
		{"pencere acik (acilamaz) ama izinler acik", MasaGosterim{Pencere: true, IzinVar: true, MasaIzni: true, DinlemeIzni: true, ElIzni: true},
			"Pencereyi aç", "Dinlemeyi duraklat", false, true},
	}
	for _, d := range tablo {
		g := d.g
		m := masaMenusu(&g)
		if m.AcMetin != d.acMetin || m.AcEtkin != d.acEtkin || m.DurMetin != d.durMetin || m.DurEtkin != d.durEtkin {
			t.Errorf("%s: %+v", d.ad, m)
		}
	}
	if m := masaMenusu(nil); m.AcEtkin || !m.DurEtkin || m.AcMetin != "Pencereyi aç" {
		t.Fatalf("nil: %+v", m)
	}
	// Kamera ayrinti metni el iznini gosterir.
	if s := masaKameraMetni(&MasaGosterim{KameraVar: true, IzinVar: true, MasaIzni: true}); !strings.Contains(s, "merkezden kapatıldı") {
		t.Fatalf("el izni kapali: %s", s)
	}
	if s := masaKameraMetni(&MasaGosterim{KameraVar: true}); strings.Contains(s, "merkezden") {
		t.Fatalf("izin bilinmiyorken: %s", s)
	}
}
