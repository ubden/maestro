//go:build windows

package kaldirma

import (
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"syscall"
	"testing"
	"time"
)

// TestMain, sinama ikilisini iki ek kipte calistirir: "servis" benzetimi
// (gunluk dosyasini acik tutar, oldurulene dek bekler) ve yardimci kopyanin
// "kaldir-temizle" komutu (gercek yardimci yolu).
func TestMain(m *testing.M) {
	if os.Getenv("MAESTRO_KALDIRMA_SINAMA") == "servis" {
		f, err := os.OpenFile(os.Getenv("MAESTRO_KALDIRMA_GUNLUK"), os.O_CREATE|os.O_WRONLY|os.O_APPEND, 0o600)
		if err != nil {
			os.Exit(3)
		}
		f.WriteString("calisiyor\n")
		time.Sleep(10 * time.Minute)
		os.Exit(0)
	}
	if len(os.Args) > 1 && os.Args[1] == TemizleKomutAdi {
		os.Exit(TemizleKomutu(os.Args[2:], os.Stderr))
	}
	os.Exit(m.Run())
}

func kopyala(t *testing.T, kaynak, hedef string) {
	t.Helper()
	k, err := os.Open(kaynak)
	if err != nil {
		t.Fatal(err)
	}
	defer k.Close()
	h, err := os.Create(hedef)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := io.Copy(h, k); err != nil {
		t.Fatal(err)
	}
	h.Close()
}

// Calisan servis kendi ikilisini ve actigi gunlugu silemez: yardimci servis
// sureci cikana dek bekler, sonra kurulum ve veri klasorlerini siler, en
// sonda kendi gecici kopyasini da siler.
func TestYardimciCalisanSurecinIkilisiniSiler(t *testing.T) {
	kok := t.TempDir()
	kurulum := filepath.Join(kok, "Program Files", "Maestro")
	veri := filepath.Join(kok, "ProgramData", "Maestro", "ajan")
	gunluk := filepath.Join(veri, "gunluk", "servis.log")
	for _, d := range []string{kurulum, filepath.Dir(gunluk)} {
		if err := os.MkdirAll(d, 0o700); err != nil {
			t.Fatal(err)
		}
	}
	exe, err := os.Executable()
	if err != nil {
		t.Fatal(err)
	}
	ikili := filepath.Join(kurulum, "maestro-ajan-istemci.exe")
	kopyala(t, exe, ikili)
	os.WriteFile(ikili+".eski", []byte("eski surum"), 0o600)
	os.WriteFile(filepath.Join(veri, "ajan.json"), []byte(`{"durum":"etkin"}`), 0o600)

	servis := exec.Command(ikili)
	servis.Env = append(os.Environ(), "MAESTRO_KALDIRMA_SINAMA=servis", "MAESTRO_KALDIRMA_GUNLUK="+gunluk)
	if err := servis.Start(); err != nil {
		t.Fatal(err)
	}
	defer servis.Process.Kill()
	son := time.Now().Add(15 * time.Second)
	for {
		if b, err := os.ReadFile(gunluk); err == nil && len(b) > 0 {
			break
		}
		if time.Now().After(son) {
			t.Fatal("servis benzetimi baslamadi")
		}
		time.Sleep(100 * time.Millisecond)
	}
	if err := os.Remove(ikili); err == nil {
		t.Fatal("calisan ikili silinememeliydi (sinama varsayimi)")
	}

	plan := Plan{
		Dosyalar: IkiliKalintilari(ikili),
		Dizinler: []string{veri},
		BossaSil: []string{kurulum, filepath.Dir(kurulum), filepath.Dir(veri), filepath.Dir(filepath.Dir(veri))},
	}
	gecici, err := yardimciBaslat(exe, servis.Process.Pid, plan)
	if err != nil {
		t.Fatal(err)
	}
	// Servis yasarken yardimci bekler: hicbir sey silinmez.
	time.Sleep(2 * time.Second)
	for _, y := range []string{ikili, ikili + ".eski", gunluk} {
		if _, err := os.Stat(y); err != nil {
			t.Fatalf("servis cikmadan silinmemeliydi: %s", y)
		}
	}
	if err := servis.Process.Kill(); err != nil {
		t.Fatal(err)
	}
	servis.Wait()
	son = time.Now().Add(60 * time.Second)
	for {
		kalan := []string{}
		for _, y := range []string{ikili, ikili + ".eski", veri, kurulum, filepath.Join(kok, "Program Files"), filepath.Join(kok, "ProgramData"), gecici} {
			if _, err := os.Lstat(y); err == nil {
				kalan = append(kalan, y)
			}
		}
		if len(kalan) == 0 {
			break
		}
		if time.Now().After(son) {
			t.Fatalf("silinmeyenler: %v", kalan)
		}
		time.Sleep(250 * time.Millisecond)
	}
}

func baglantiNoktasi(t *testing.T, yol, hedef string) {
	t.Helper()
	c := exec.Command("cmd", "/c", "mklink", "/J", yol, hedef)
	c.SysProcAttr = &syscall.SysProcAttr{HideWindow: true}
	if cikti, err := c.CombinedOutput(); err != nil {
		t.Fatalf("baglanti noktasi: %v (%s)", err, cikti)
	}
}

// Kullanici, profilindeki Maestro klasorunu (ya da bir alt klasorunu) baska
// yeri gosteren baglanti noktasi yapmissa SYSTEM olarak calisan yardimci
// oradakileri silmemeli.
func TestProfilBaglantiNoktasiIzlenmez(t *testing.T) {
	yazili := func(t *testing.T, yol string) string {
		t.Helper()
		if err := os.MkdirAll(filepath.Dir(yol), 0o700); err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(yol, []byte("x"), 0o600); err != nil {
			t.Fatal(err)
		}
		return yol
	}
	uygula := func(profil string) []string {
		d, b := profilYollari(profil)
		return Plan{Profil: d, ProfilBossa: []KokluYol{b}}.Uygula(0)
	}

	t.Run("olagan", func(t *testing.T) {
		profil := t.TempDir()
		yazili(t, filepath.Join(profil, maestroGoreli, "masa", "EBWebView", "a.db"))
		yazili(t, filepath.Join(profil, maestroGoreli, "ogretme", "is.jsonl"))
		if kalan := uygula(profil); len(kalan) != 0 {
			t.Fatalf("kalan: %v", kalan)
		}
		if _, err := os.Lstat(filepath.Join(profil, maestroGoreli)); err == nil {
			t.Fatal("bosalan Maestro klasoru silinmeliydi")
		}
	})
	t.Run("maestro disariyi gosteriyor", func(t *testing.T) {
		profil, disari := t.TempDir(), t.TempDir()
		dosya := yazili(t, filepath.Join(disari, "ajan", "baskasinin.txt"))
		if err := os.MkdirAll(filepath.Dir(filepath.Join(profil, maestroGoreli)), 0o700); err != nil {
			t.Fatal(err)
		}
		baglantiNoktasi(t, filepath.Join(profil, maestroGoreli), disari)
		kalan := uygula(profil)
		if _, err := os.Stat(dosya); err != nil {
			t.Fatalf("profilin disindaki dosya silindi: %v", err)
		}
		if len(kalan) == 0 {
			t.Fatal("silinemeyen yollar bildirilmeli")
		}
	})
	t.Run("alt klasor disariyi gosteriyor", func(t *testing.T) {
		profil, disari := t.TempDir(), t.TempDir()
		dosya := yazili(t, filepath.Join(disari, "baskasinin.txt"))
		yazili(t, filepath.Join(profil, maestroGoreli, "el", "ayar.json"))
		baglantiNoktasi(t, filepath.Join(profil, maestroGoreli, "masa"), disari)
		uygula(profil)
		if _, err := os.Stat(dosya); err != nil {
			t.Fatalf("profilin disindaki dosya silindi: %v", err)
		}
		if _, err := os.Lstat(filepath.Join(profil, maestroGoreli, "el")); err == nil {
			t.Fatal("bizim klasorumuz silinmeliydi")
		}
	})
}
