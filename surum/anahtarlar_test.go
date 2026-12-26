//go:build !surum

// Bu sinamalar gelistirme derlemesi icindir; yayin derlemesinin ("-tags
// surum") karsiligi anahtar_surum_test.go'dadir.

package surum

import (
	"crypto/ed25519"
	"encoding/base64"
	"testing"

	"github.com/ubden/maestro/surum/gelistirmeanahtari"
)

func TestAcikAnahtarCoz(t *testing.T) {
	acik, _, _ := ed25519.GenerateKey(nil)
	k, err := AcikAnahtarCoz(base64.StdEncoding.EncodeToString(acik))
	if err != nil || !k.Equal(acik) {
		t.Fatalf("gecerli anahtar cozulemedi: %v", err)
	}
	for _, kotu := range []string{"", "YER-TUTUCU", base64.StdEncoding.EncodeToString(acik[:31]), "YER-TUTUCU-BIRINCIL-ACIK-ANAHTAR", "YER-TUTUCU-YEDEK-ACIK-ANAHTAR"} {
		if _, err := AcikAnahtarCoz(kotu); err == nil {
			t.Errorf("gecersiz anahtar kabul edildi: %q", kotu)
		}
	}
	if len(AnahtarKimligi(acik)) != 16 {
		t.Fatalf("kimlik 16 harf olmali: %q", AnahtarKimligi(acik))
	}
}

// Yer tutucular gecerli anahtar sayilmaz: hicbir imzayi dogrulamazlar.
func TestYerTutucuAlgilanir(t *testing.T) {
	if !YerTutucuVar() {
		t.Skip("uretim anahtarlari yerlestirilmis; yer tutucu yok")
	}
	for _, a := range UretimAnahtarlari() {
		if a.Ad == AnahtarBirincil && BirincilAcikAnahtar == "" {
			t.Fatal("bos birincil anahtar listede")
		}
	}
	if len(UretimAnahtarlari()) == 2 {
		t.Fatal("yer tutucu varken iki uretim anahtari olamaz")
	}
}

// Gelistirme ozel anahtari acik yarisiyla tutarli olmali (smoke test ve
// sinamalar bununla imzalar, gelistirme ikilisi bununla dogrular).
func TestGelistirmeAnahtarCiftiTutarli(t *testing.T) {
	tohum, err := base64.StdEncoding.DecodeString(gelistirmeanahtari.OzelAnahtar)
	if err != nil || len(tohum) != ed25519.SeedSize {
		t.Fatalf("gelistirme ozel anahtari bozuk: %v", err)
	}
	acik := ed25519.NewKeyFromSeed(tohum).Public().(ed25519.PublicKey)
	g, ok := GelistirmeAnahtari()
	if !ok || !g.Acik.Equal(acik) || g.Ad != AnahtarGelistirme {
		t.Fatalf("gelistirme acik anahtari ozel yariyla tutmuyor: %#v", g)
	}
	for _, u := range UretimAnahtarlari() {
		if u.Acik.Equal(acik) {
			t.Fatal("gelistirme anahtari uretim anahtari olamaz")
		}
	}
}

// Gelistirme anahtarina yalniz gelistirme surumleri guvenir.
func TestGelistirmeAnahtarinaYalnizGelistirmeSurumuGuvenir(t *testing.T) {
	g, ok := GelistirmeAnahtari()
	if !ok {
		t.Fatal("gelistirme derlemesinde gelistirme anahtari olmali")
	}
	icerir := func(l []Anahtar) bool {
		for _, a := range l {
			if a.Kimlik == g.Kimlik {
				return true
			}
		}
		return false
	}
	for _, s := range []string{"gelistirme", "0.0.0-a", "0.0.0-sinama"} {
		if !icerir(GuvenilenAnahtarlar(s)) {
			t.Errorf("%s gelistirme anahtarina guvenmeli", s)
		}
	}
	for _, s := range []string{"0.4.0", "1.0.0", "0.0.1-a", "1.0.0-gelistirme", ""} {
		if icerir(GuvenilenAnahtarlar(s)) {
			t.Errorf("%s gelistirme anahtarina GUVENMEMELI", s)
		}
	}
}
