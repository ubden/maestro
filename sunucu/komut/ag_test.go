package komut

import (
	"bytes"
	"strings"
	"testing"
	"time"

	"github.com/ubden/maestro/protokol"
)

func TestKorumaSatirlari(t *testing.T) {
	yaz := func(b protokol.Bilgi) string {
		var w bytes.Buffer
		ayrintiYaz(&w, protokol.AjanOzeti{ID: "aj_1", Ad: "Ev PC", Bilgi: b})
		return w.String()
	}
	// Linux ajani: koruma satiri yok.
	if s := yaz(protokol.Bilgi{OS: "linux"}); strings.Contains(s, "Koruma") {
		t.Fatalf("linux:\n%s", s)
	}
	// Eski Windows ajani.
	if s := yaz(protokol.Bilgi{OS: "windows"}); !strings.Contains(s, "  Koruma: bildirilmedi") {
		t.Fatalf("eski:\n%s", s)
	}
	z := time.Date(2026, 11, 29, 12, 0, 0, 0, time.UTC)
	s := yaz(protokol.Bilgi{OS: "windows", Koruma: &protokol.KorumaBilgisi{GuvenlikDuvari: protokol.KorumaVar, Defender: protokol.KorumaEklendi,
		Ayrinti: `Güvenlik duvarı: iki kural var. Defender: dışlama eklendi: C:\Program Files\Maestro`, Zaman: z}})
	for _, p := range []string{"    Güvenlik duvarı kuralı: var\n", "    Defender dışlaması: eklendi\n", "    Ayrıntı: Güvenlik duvarı: iki kural var."} {
		if !strings.Contains(s, p) {
			t.Fatalf("%q yok:\n%s", p, s)
		}
	}
	if strings.Contains(s, "UYARI") {
		t.Fatalf("uyarı olmamalı:\n%s", s)
	}
	for _, d := range []struct{ gd, df, uyari string }{
		{protokol.KorumaHata, protokol.KorumaVar, "güvenlik duvarı kuralı denetlenemedi"},
		{protokol.KorumaVar, protokol.KorumaYonetiliyor, "Defender dışlaması eklenemedi"},
		{protokol.KorumaVar, protokol.KorumaHata, "Defender dışlaması eklenemedi"},
	} {
		s := yaz(protokol.Bilgi{OS: "windows", Koruma: &protokol.KorumaBilgisi{GuvenlikDuvari: d.gd, Defender: d.df}})
		if !strings.Contains(s, "    UYARI: ") || !strings.Contains(s, d.uyari) {
			t.Fatalf("%s/%s:\n%s", d.gd, d.df, s)
		}
	}
	// Uyari kurali protokoldekiyle ayni.
	for _, d := range []string{protokol.KorumaBaskaAV, protokol.KorumaBilinmiyor, protokol.KorumaYok, protokol.KorumaKapali} {
		k := &protokol.KorumaBilgisi{GuvenlikDuvari: protokol.KorumaKapali, Defender: d}
		if strings.Contains(yaz(protokol.Bilgi{OS: "windows", Koruma: k}), "UYARI") != k.Uyari() {
			t.Fatalf("%s: komut ve protokol uyarı kuralı farklı", d)
		}
	}
}
