package main

import (
	"bytes"
	"crypto/ed25519"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/ubden/maestro/surum"
	"github.com/ubden/maestro/surum/bildirim"
)

func calistir(t *testing.T, arg ...string) (int, string, string) {
	t.Helper()
	var out, errc bytes.Buffer
	kod := calis(arg, &out, &errc)
	return kod, out.String(), errc.String()
}

func TestAnahtarUretYalnizCikisa(t *testing.T) {
	dizin := t.TempDir()
	eski, _ := os.Getwd()
	os.Chdir(dizin)
	defer os.Chdir(eski)
	kod, out, _ := calistir(t, "anahtar-uret")
	if kod != 0 || !strings.Contains(out, "ACIK_ANAHTAR=") || !strings.Contains(out, "OZEL_ANAHTAR=") || !strings.Contains(out, "ANAHTAR_KIMLIGI=") {
		t.Fatalf("%d %s", kod, out)
	}
	if g, _ := os.ReadDir(dizin); len(g) != 0 {
		t.Fatalf("varsayilan olarak diske yazmamali: %v", g)
	}
	var acik, ozel string
	for _, s := range strings.Split(out, "\n") {
		if v, ok := strings.CutPrefix(s, "ACIK_ANAHTAR="); ok {
			acik = v
		}
		if v, ok := strings.CutPrefix(s, "OZEL_ANAHTAR="); ok {
			ozel = v
		}
	}
	a, err := surum.AcikAnahtarCoz(acik)
	if err != nil {
		t.Fatal(err)
	}
	o, err := bildirim.OzelAnahtarCoz(ozel)
	if err != nil || !o.Public().(ed25519.PublicKey).Equal(a) {
		t.Fatalf("cift tutarsiz: %v", err)
	}
	yol := filepath.Join(dizin, "ozel.txt")
	if kod, _, _ := calistir(t, "anahtar-uret", "--ozel-dosya", yol); kod != 0 {
		t.Fatal("ozel dosya")
	}
	if b, err := os.ReadFile(yol); err != nil || len(strings.TrimSpace(string(b))) != 44 {
		t.Fatalf("ozel dosya icerigi: %q %v", b, err)
	}
}

func TestBildirimImzalaDogrula(t *testing.T) {
	dizin := t.TempDir()
	for _, ad := range []string{"maestro-ajan-istemci-0.0.0-b-windows-amd64.exe", "maestro-ajan-istemci-0.0.0-b-linux-arm64", "maestro-merkez-0.0.0-b-linux-arm64"} {
		os.WriteFile(filepath.Join(dizin, ad), []byte("icerik "+ad), 0o644)
	}
	kod, out, errc := calistir(t, "bildirim", "--surum", "v0.0.0-b", "--sira", "42", "--dizin", dizin, "--notlar", "commit abc", "--ek", "maestro-merkez-0.0.0-b-linux-arm64")
	if kod != 0 || !strings.Contains(out, "2 platform") {
		t.Fatalf("bildirim: %d %s %s", kod, out, errc)
	}
	yol := filepath.Join(dizin, bildirim.DosyaAdi)
	// Uretim anahtari yer tutucuyken --uretim reddeder.
	if surum.YerTutucuVar() {
		t.Setenv("SINAMA_IMZA", "pA5RvNcSRTDyqSzC6Ye4Sfj7kXYe8f4xQGi2eXaehvE=")
		if kod, _, errc := calistir(t, "imzala", "--bildirim", yol, "--anahtar-ortam", "SINAMA_IMZA", "--uretim"); kod == 0 || !strings.Contains(errc, "yer tutucu") {
			t.Fatalf("--uretim yer tutucuyla reddetmeli: %d %s", kod, errc)
		}
	}
	if kod, _, errc := calistir(t, "imzala", "--bildirim", yol, "--anahtar-ortam", "BOYLE_BIR_DEGISKEN_YOK"); kod == 0 || !strings.Contains(errc, "boş") {
		t.Fatalf("bos ortam reddedilmeli: %s", errc)
	}
	kod, out, errc = calistir(t, "imzala", "--bildirim", yol, "--gelistirme")
	if kod != 0 || !strings.Contains(out, "gelistirme") {
		t.Fatalf("imzala: %d %s %s", kod, out, errc)
	}
	if strings.Contains(out+errc, "pA5RvNcSRTDy") {
		t.Fatal("ozel anahtar ciktiya yazilmamali")
	}
	// Uretim anahtarlariyla (gelistirmesiz) dogrulanmaz; gelistirmeyle dogrulanir.
	if kod, _, _ := calistir(t, "dogrula", "--bildirim", yol); kod == 0 {
		t.Fatal("gelistirme imzasi uretim anahtarlariyla dogrulanmamali")
	}
	if _, ok := surum.GelistirmeAnahtari(); !ok {
		// Yayin derlemesi (-tags surum): gelistirme acik anahtari bilerek yok.
		if kod, _, _ := calistir(t, "dogrula", "--bildirim", yol, "--gelistirme"); kod == 0 {
			t.Fatal("yayin derlemesi gelistirme imzasini dogrulamamali")
		}
		return
	}
	kod, out, errc = calistir(t, "dogrula", "--bildirim", yol, "--dizin", dizin, "--gelistirme")
	if kod != 0 || !strings.Contains(out, "İmza doğrulandı") || strings.Count(out, "tamam") != 3 || !strings.Contains(out, "commit abc") {
		t.Fatalf("dogrula: %d %s %s", kod, out, errc)
	}
	// Dosya degisirse dogrula basarisiz.
	os.WriteFile(filepath.Join(dizin, "maestro-ajan-istemci-0.0.0-b-linux-arm64"), []byte("degisti"), 0o644)
	if kod, out, _ := calistir(t, "dogrula", "--bildirim", yol, "--dizin", dizin, "--gelistirme"); kod == 0 || !strings.Contains(out, "TUTMUYOR") {
		t.Fatalf("degisen dosya: %d %s", kod, out)
	}
}
