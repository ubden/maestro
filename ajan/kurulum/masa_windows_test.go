package kurulum

import (
	"testing"

	"github.com/ubden/maestro/ajan/servis"
)

func TestMasaVarsayilani(t *testing.T) {
	acik, kapali := true, false
	for _, s := range []struct {
		ad      string
		verilen *bool
		kayitli *bool
		sunucu  bool
		beklen  bool
	}{
		{"istemci", nil, nil, false, true},
		{"sunucu", nil, nil, true, false},
		{"sunucu, acikca acik", &acik, nil, true, true},
		{"sunucu, onceden acik birakilmis", nil, &acik, true, true},
		{"istemci, onceden kapatilmis", nil, &kapali, false, false},
	} {
		t.Run(s.ad, func(t *testing.T) {
			veri := t.TempDir()
			if s.kayitli != nil {
				if err := servis.MasaAyarYaz(veri, *s.kayitli); err != nil {
					t.Fatal(err)
				}
			}
			a := KurAyari{Masa: s.verilen, Cikis: t.Output()}
			masaVarsayilani(&a, veri, s.sunucu)
			masaKur(&a, veri)
			if got, err := servis.MasaAyarOku(veri); err != nil || got != s.beklen {
				t.Fatalf("masa %v (%v), beklenen %v", got, err, s.beklen)
			}
		})
	}
}

func TestSunucuMu(t *testing.T) { t.Logf("sunucu: %v", sunucuMu()) }
