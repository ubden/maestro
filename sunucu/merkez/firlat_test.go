package merkez

import (
	"strings"
	"testing"
	"time"

	"github.com/ubden/maestro/protokol"
)

// Asama 13.8: hedef ajanin aldigi icerik. Windows alicisi gorunur bildirim
// gosteremiyorsa (eski surum, oturum yok) hic hedef olmaz. 0.7.18: Linux
// hicbir sey almaz; metin (.txt) ve dosya dosya yetenegi ve S3 ister.
func TestFirlatKabul(t *testing.T) {
	hepsi := []string{protokol.YetenekDosya, protokol.YetenekKisayol, protokol.YetenekBildirim}
	for _, d := range []struct {
		os  string
		y   []string
		s3  bool
		bek string
	}{
		{"windows", hepsi, true, "baglanti,metin,dosya"},
		{"windows", hepsi, false, "baglanti"},
		{"windows", []string{protokol.YetenekDosya, protokol.YetenekKisayol}, true, ""},
		{"windows", []string{protokol.YetenekDosya, protokol.YetenekBildirim}, true, "metin,dosya"},
		{"windows", []string{protokol.YetenekKisayol, protokol.YetenekBildirim}, true, "baglanti"},
		{"linux", hepsi, true, ""},
		{"linux", []string{protokol.YetenekDosya}, true, ""},
		{"darwin", hepsi, true, ""},
	} {
		a := &AjanKaydi{Bilgi: protokol.Bilgi{OS: d.os, Yetenekler: d.y}}
		if g := strings.Join(firlatKabul(a, d.s3), ","); g != d.bek {
			t.Errorf("%s %v s3=%v: %q (beklenen %q)", d.os, d.y, d.s3, g, d.bek)
		}
	}
	ad := firlatMetinAdi("Ana PC: ofis/üst", time.Date(2026, 12, 1, 23, 45, 7, 0, time.Local))
	if ad != "Maestro metni - Ana PC_ ofis_üst - 2026-12-01 23.45.07.txt" {
		t.Errorf("metin adı: %q", ad)
	}
	if kisaltRune("ağaç", 3) != "ağ…" || kisaltRune("ab", 3) != "ab" {
		t.Fatal("kisaltRune")
	}
	if sonSatir([]string{"[tv] birinci", "  ", "[tv] Salon TV yanıt vermiyor"}) != "Salon TV yanıt vermiyor" {
		t.Fatal("sonSatir")
	}
}
