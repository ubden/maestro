//go:build windows

package kurulum

import (
	"bytes"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"syscall"
	"testing"
	"time"

	"github.com/ubden/maestro/ajan/istemci"
	"github.com/ubden/maestro/protokol"
)

// Bu sinamalar yalniz gecici klasorde calisir; servis kurmaz, gercek
// ProgramData klasorune dokunmaz.

const zamanEki = ".yabanci-20260102-030405"

// hazirla, veriDiziniHazirla'yi sahte sahip bilgisiyle calistirir: yabanci
// listesindeki yollar baska bir kullaniciya aittir. Donen dizi, izni
// ayarlanan klasorlerdir (sirasiyla).
func hazirla(t *testing.T, veri string, yabanci ...string) (korunan []string, cikti string, err error) {
	t.Helper()
	var b bytes.Buffer
	sahip := func(yol string) (bool, error) {
		for _, y := range yabanci {
			if strings.EqualFold(y, yol) {
				return false, nil
			}
		}
		return true, nil
	}
	koru := func(d string) error { korunan = append(korunan, d); return nil }
	yaz := func(bicim string, arg ...any) { fmt.Fprintf(&b, bicim+"\n", arg...) }
	err = veriDiziniHazirla(veri, time.Date(2026, 1, 2, 3, 4, 5, 0, time.Local), sahip, koru, yaz)
	return korunan, b.String(), err
}

func dosyaYaz(t *testing.T, yol, icerik string) {
	t.Helper()
	if err := os.MkdirAll(filepath.Dir(yol), 0o700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(yol, []byte(icerik), 0o600); err != nil {
		t.Fatal(err)
	}
}

func baglantiNoktasi(t *testing.T, yol, hedef string) {
	t.Helper()
	if err := os.MkdirAll(filepath.Dir(yol), 0o700); err != nil {
		t.Fatal(err)
	}
	c := exec.Command("cmd", "/c", "mklink", "/J", yol, hedef)
	c.SysProcAttr = &syscall.SysProcAttr{HideWindow: true}
	if cikti, err := c.CombinedOutput(); err != nil {
		t.Fatalf("baglanti noktasi: %v (%s)", err, cikti)
	}
}

func varMi(yol string) bool {
	_, err := os.Lstat(yol)
	return err == nil
}

func TestVeriDiziniHazirla(t *testing.T) {
	t.Run("ilk kurulum", func(t *testing.T) {
		veri := filepath.Join(t.TempDir(), "Maestro", "ajan")
		korunan, cikti, err := hazirla(t, veri)
		if err != nil || !varMi(veri) || cikti != "" {
			t.Fatalf("%v %q", err, cikti)
		}
		if len(korunan) != 2 || korunan[0] != filepath.Dir(veri) || korunan[1] != veri {
			t.Fatalf("once ust klasor, sonra veri klasoru korunmali: %v", korunan)
		}
	})
	t.Run("kendi klasorumuz korunur", func(t *testing.T) {
		veri := filepath.Join(t.TempDir(), "Maestro", "ajan")
		dosyaYaz(t, filepath.Join(veri, istemci.KimlikDosyasi), "{}")
		if _, cikti, err := hazirla(t, veri); err != nil || cikti != "" || !varMi(filepath.Join(veri, istemci.KimlikDosyasi)) {
			t.Fatalf("veriyi koruyarak yeniden kurulum bozuldu: %v %q", err, cikti)
		}
	})
	for _, ad := range []string{"klasor baskasinin", "icindeki dosya baskasinin"} {
		t.Run(ad, func(t *testing.T) {
			veri := filepath.Join(t.TempDir(), "Maestro", "ajan")
			kimlik := filepath.Join(veri, istemci.KimlikDosyasi)
			dosyaYaz(t, kimlik, `{"merkez":"https://baska.example"}`)
			yabanci := veri
			if ad != "klasor baskasinin" {
				yabanci = kimlik
			}
			_, cikti, err := hazirla(t, veri, yabanci)
			if err != nil {
				t.Fatal(err)
			}
			if !varMi(veri) || varMi(kimlik) {
				t.Fatal("yeni klasor bos olmali")
			}
			if !varMi(filepath.Join(veri+zamanEki, istemci.KimlikDosyasi)) {
				t.Fatal("eski klasor silinmemeli, kenara alinmali")
			}
			if !strings.Contains(cikti, veri+zamanEki) || !strings.Contains(cikti, "--kimlik-tasi") {
				t.Fatalf("yol gosterilmeli: %q", cikti)
			}
		})
	}
	t.Run("veri klasoru baglanti noktasi", func(t *testing.T) {
		kok, disari := t.TempDir(), t.TempDir()
		veri := filepath.Join(kok, "Maestro", "ajan")
		baglantiNoktasi(t, veri, disari)
		if _, _, err := hazirla(t, veri); err != nil {
			t.Fatal(err)
		}
		if b, err := istemci.BaglantiNoktasi(veri); err != nil || b {
			t.Fatalf("yeni klasor olagan olmali: %v %v", b, err)
		}
		if !varMi(disari) {
			t.Fatal("baglantinin hedefine dokunulmamali")
		}
	})
	t.Run("ust klasor baglanti noktasi", func(t *testing.T) {
		kok, disari := t.TempDir(), t.TempDir()
		dosyaYaz(t, filepath.Join(disari, "ajan", istemci.KimlikDosyasi), "{}")
		veri := filepath.Join(kok, "Maestro", "ajan")
		baglantiNoktasi(t, filepath.Dir(veri), disari)
		if _, _, err := hazirla(t, veri); err != nil {
			t.Fatal(err)
		}
		if b, _ := istemci.BaglantiNoktasi(filepath.Dir(veri)); b || varMi(filepath.Join(veri, istemci.KimlikDosyasi)) {
			t.Fatal("baglanti noktasi izlendi")
		}
	})
	t.Run("kenara alinamazsa kurulum durur", func(t *testing.T) {
		veri := filepath.Join(t.TempDir(), "Maestro", "ajan")
		dosyaYaz(t, filepath.Join(veri, istemci.KimlikDosyasi), "{}")
		dosyaYaz(t, filepath.Join(veri+zamanEki, "dolu.txt"), "x")
		if _, _, err := hazirla(t, veri, veri); err == nil {
			t.Fatal("hata beklenirdi")
		}
	})
	t.Run("ust klasor bizim degil", func(t *testing.T) {
		veri := filepath.Join(t.TempDir(), "ozel", "veri")
		if korunan, _, err := hazirla(t, veri); err != nil || len(korunan) != 1 || korunan[0] != veri {
			t.Fatalf("elle verilen klasorun ustune dokunulmamali: %v %v", korunan, err)
		}
	})
}

// Gercek sahip okumasi (yalniz okur): ProgramData'nin sahibi SYSTEM'dir,
// siradan kullanicinin actigi klasorunki kendisidir.
func TestSahibiGuvenilir(t *testing.T) {
	pd := os.Getenv("ProgramData")
	if pd == "" {
		t.Skip("ProgramData yok")
	}
	if tamam, err := istemci.SahibiGuvenilir(pd); err != nil || !tamam {
		t.Fatalf("ProgramData: %v %v", tamam, err)
	}
	if Yukseltilmis() {
		t.Skip("yukseltilmis surecin dosyalari Administrators'a ait olabilir")
	}
	if tamam, err := istemci.SahibiGuvenilir(t.TempDir()); err != nil || tamam {
		t.Fatalf("siradan kullanicinin klasoru guvenilir sayildi: %v %v", tamam, err)
	}
}

func TestBaskaMerkezinKimligiKullanilmaz(t *testing.T) {
	kimlikYaz := func(t *testing.T) string {
		t.Helper()
		dizin := t.TempDir()
		k := &istemci.Kimlik{AjanID: "aj_1", Ad: "Ofis PC", Merkez: "https://maestro.ornek.com/pwa/ajan", Belirtec: "sinama", Durum: protokol.DurumEtkin}
		if err := istemci.KimlikYaz(dizin, k); err != nil {
			t.Fatal(err)
		}
		return dizin
	}
	for _, d := range []struct {
		merkez string
		olur   bool
	}{
		{"", true},
		{"https://maestro.ornek.com/pwa/ajan", true},
		{"https://MAESTRO.ornek.com/", true},
		{"https://baska.example/pwa/ajan", false},
		{"https://maestro.ornek.com:8443/pwa/ajan", false},
	} {
		dizin := kimlikYaz(t)
		k, err := kimlikHazirla(&KurAyari{VeriDizini: dizin, Merkez: d.merkez, Kod: "ABCD-EFGH", Cikis: &bytes.Buffer{}})
		if (err == nil) != d.olur || (d.olur && k.AjanID != "aj_1") {
			t.Errorf("var olan kimlik, --merkez %q: %v", d.merkez, err)
		}
		// Tasinan kimlik: reddedilince kaynak yerinde kalir.
		kaynak, veri := kimlikYaz(t), t.TempDir()
		_, err = kimlikHazirla(&KurAyari{VeriDizini: veri, Merkez: d.merkez, KimlikTasi: kaynak, Cikis: &bytes.Buffer{}})
		if (err == nil) != d.olur {
			t.Errorf("tasinan kimlik, --merkez %q: %v", d.merkez, err)
		}
		if varMi(filepath.Join(kaynak, istemci.KimlikDosyasi)) == d.olur {
			t.Errorf("tasinan kimlik, --merkez %q: kaynak dosyanin durumu yanlis", d.merkez)
		}
	}
}
