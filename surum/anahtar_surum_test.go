//go:build surum

package surum

import "testing"

// TestSurumAnahtarlariYerTutucuDegil, YAYIN derlemesinin ("-tags surum")
// on kosuludur: surum/anahtarlar.go'daki iki uretim anahtari gercek Ed25519
// acik anahtarlariyla degistirilmeden yayin yapilamaz. Yer tutucular
// dururken bu sinama BILEREK basarisiz olur; varsayilan sinama kosusunda
// (etiketsiz) derlenmez. Yayin is akisi bunu derlemeden once calistirir:
//
//	go test -tags surum -run TestSurumAnahtarlariYerTutucuDegil ./surum/
func TestSurumAnahtarlariYerTutucuDegil(t *testing.T) {
	if YerTutucuVar() {
		t.Fatal("surum/anahtarlar.go'da YER TUTUCU uretim anahtari var: once `go run ./araclar/imza anahtar-uret` ile " +
			"birincil ve yedek anahtar uretip BirincilAcikAnahtar ve YedekAcikAnahtar sabitlerine yazin")
	}
	l := UretimAnahtarlari()
	if len(l) != 2 || l[0].Kimlik == l[1].Kimlik {
		t.Fatalf("iki farkli uretim anahtari gerekli: %#v", l)
	}
}

// Yayin derlemesinde gelistirme anahtari hic yoktur; surum dizgesi
// "gelistirme" olsa bile ona guvenilmez.
func TestSurumDerlemesindeGelistirmeAnahtariYok(t *testing.T) {
	if _, ok := GelistirmeAnahtari(); ok {
		t.Fatal("yayin derlemesinde gelistirme anahtari olmamali")
	}
	if n := len(GuvenilenAnahtarlar("gelistirme")); n != len(UretimAnahtarlari()) {
		t.Fatalf("yayin derlemesinde yalniz uretim anahtarlarina guvenilmeli: %d", n)
	}
}
