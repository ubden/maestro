package masa

import (
	"testing"
	"time"

	"github.com/ubden/maestro/ajan/fare"
	"github.com/ubden/maestro/ajan/klavye"
)

// Masa penceresi yapay (enjekte) basma ve tus olaylarini yok sayar; gercek girdiyi ve el kontrolunu gecirir.

// eskiElImzasi, el kontrolunun 0.7.x'teki sabit imzasidir ("MAEL"): artik hicbir yetki vermez.
const eskiElImzasi uintptr = 0x4D41454C

func TestKalkanImzalari(t *testing.T) {
	if fare.Imza != klavye.Imza {
		t.Fatalf("gorev imzalari ayni olmali: %#x %#x", fare.Imza, klavye.Imza)
	}
	if fare.ImzaEl == fare.Imza || fare.ImzaEl == 0 || fare.ImzaEl == eskiElImzasi {
		t.Fatalf("el kontrolunun imzasi rastgele ve gorevinkinden ayri olmali: %#x", fare.ImzaEl)
	}
}

func TestKalkanFareKarari(t *testing.T) {
	masa, disari := func() bool { return true }, func() bool { return false }
	sorulmaz := func() bool { t.Fatal("masada mi sorulmamaliydi"); return false }
	for _, d := range []struct {
		ad     string
		ileti  uint32
		bayrak uint32
		ek     uintptr
		masada func() bool
		engel  bool
	}{
		{"gorev sol basma masada", wmFareSolBas, llmhfEnjekte, fare.Imza, masa, true},
		{"gorev sag basma masada", wmFareSagBas, llmhfEnjekte, fare.Imza, masa, true},
		{"gorev orta basma masada", wmFareOrtaBas, llmhfEnjekte, fare.Imza, masa, true},
		{"gorev X basma masada", wmFareXBas, llmhfEnjekte, fare.Imza, masa, true},
		{"gorev tekerlek masada", wmFareTeker, llmhfEnjekte, fare.Imza, masa, true},
		{"gorev yatay tekerlek masada", wmFareYTeker, llmhfEnjekte, fare.Imza, masa, true},
		{"gorev sol basma masa disi", wmFareSolBas, llmhfEnjekte, fare.Imza, disari, false},
		{"gorev birakma masada (takili dugme kalmasin)", wmFareSolBirak, llmhfEnjekte, fare.Imza, sorulmaz, false},
		{"gorev hareket masada", 0x0200, llmhfEnjekte, fare.Imza, sorulmaz, false},
		{"gercek fare (enjekte degil)", wmFareSolBas, 0, 0, sorulmaz, false},
		{"enjekte degil ama imzali (olamaz; yine gecer)", wmFareSolBas, 0, fare.Imza, sorulmaz, false},
		{"el kontrolu (kullanicinin eli)", wmFareSolBas, llmhfEnjekte, fare.ImzaEl, sorulmaz, false},
		{"baska program (imzasiz enjekte) masada", wmFareSolBas, llmhfEnjekte, 0, masa, true},
		{"baska program masa disi", wmFareSolBas, llmhfEnjekte, 0, disari, false},
		{"baska program, dusuk butunluk bayragiyla", wmFareSolBas, llmhfEnjekte | 0x02, 0, masa, true},
		{"baska program, eski sabit el imzasi", wmFareSolBas, llmhfEnjekte, eskiElImzasi, masa, true},
		{"baska program birakma (takili dugme kalmasin)", wmFareSolBirak, llmhfEnjekte, 0, sorulmaz, false},
		{"masada mi bilinmiyor", wmFareSolBas, llmhfEnjekte, fare.Imza, nil, false},
	} {
		if got := kalkanFareKarari(d.ileti, d.bayrak, d.ek, d.masada); got != d.engel {
			t.Errorf("%s: %v, beklenen %v", d.ad, got, d.engel)
		}
	}
}

func TestKalkanKlavyeKarari(t *testing.T) {
	masa, disari := func() bool { return true }, func() bool { return false }
	sorulmaz := func() bool { t.Fatal("on plan sorulmamaliydi"); return false }
	for _, d := range []struct {
		ad     string
		ileti  uint32
		bayrak uint32
		ek     uintptr
		onPlan func() bool
		engel  bool
	}{
		{"gorev Enter, masa on planda", wmTusBas, llkhfEnjekte, fare.Imza, masa, true},
		{"gorev Alt+tus, masa on planda", wmSistemTusBas, llkhfEnjekte, fare.Imza, masa, true},
		{"gorev tus, baska pencere on planda", wmTusBas, llkhfEnjekte, fare.Imza, disari, false},
		{"gorev tus birakma (takili tus kalmasin)", 0x0101, llkhfEnjekte, fare.Imza, sorulmaz, false},
		{"gercek klavye", wmTusBas, 0, 0, sorulmaz, false},
		{"baska program (imzasiz)", wmTusBas, llkhfEnjekte, 0, masa, true},
		{"baska program, eski sabit el imzasi", wmTusBas, llkhfEnjekte, eskiElImzasi, masa, true},
		{"baska program, baska pencere on planda", wmTusBas, llkhfEnjekte, 0, disari, false},
		{"fare bayragi klavyede sayilmaz", wmTusBas, llmhfEnjekte, fare.Imza, sorulmaz, false},
	} {
		if got := kalkanKlavyeKarari(d.ileti, d.bayrak, d.ek, d.onPlan); got != d.engel {
			t.Errorf("%s: %v, beklenen %v", d.ad, got, d.engel)
		}
	}
}

// TestGercekBasma: elle onayin kaniti yalniz masa penceresindeki gercek (ya da el kontrolunun) dugme ve tus olaylarindan
// dogar; yapay olay, hareket, tekerlek ve baska pencere sayilmaz.
func TestGercekBasma(t *testing.T) {
	masa, disari := func() bool { return true }, func() bool { return false }
	for _, d := range []struct {
		ad     string
		islev  func(uint32, uint32, uintptr, func() bool) bool
		ileti  uint32
		bayrak uint32
		ek     uintptr
		masada func() bool
		bek    bool
	}{
		{"fare basma", gercekFareBasmasi, wmFareSolBas, 0, 0, masa, true},
		{"fare birakma", gercekFareBasmasi, wmFareSolBirak, 0, 0, masa, true},
		{"el kontrolu", gercekFareBasmasi, wmFareSolBirak, llmhfEnjekte, fare.ImzaEl, masa, true},
		{"fare masa disi", gercekFareBasmasi, wmFareSolBas, 0, 0, disari, false},
		{"fare hareketi", gercekFareBasmasi, 0x0200, 0, 0, masa, false},
		{"tekerlek", gercekFareBasmasi, wmFareTeker, 0, 0, masa, false},
		{"yapay fare", gercekFareBasmasi, wmFareSolBas, llmhfEnjekte, 0, masa, false},
		{"yapay fare birakma", gercekFareBasmasi, wmFareSolBirak, llmhfEnjekte, 0, masa, false},
		{"gorev faresi", gercekFareBasmasi, wmFareSolBas, llmhfEnjekte, fare.Imza, masa, false},
		{"tus basma", gercekTusBasmasi, wmTusBas, 0, 0, masa, true},
		{"tus birakma", gercekTusBasmasi, wmTusBirak, 0, 0, masa, true},
		{"tus baska pencerede", gercekTusBasmasi, wmTusBas, 0, 0, disari, false},
		{"yapay tus", gercekTusBasmasi, wmTusBas, llkhfEnjekte, 0, masa, false},
		{"masada mi bilinmiyor", gercekFareBasmasi, wmFareSolBas, 0, 0, nil, false},
	} {
		if got := d.islev(d.ileti, d.bayrak, d.ek, d.masada); got != d.bek {
			t.Errorf("%s: %v, beklenen %v", d.ad, got, d.bek)
		}
	}
	if !SonGercekBasma().IsZero() {
		t.Fatal("hic basma yokken sifir olmali")
	}
	gercekBasmaGoruldu()
	defer sonGercekBasma.Store(nil)
	if g := time.Since(SonGercekBasma()); g < 0 || g > time.Minute {
		t.Fatalf("son basma simdi olmali: %s", g)
	}
}
