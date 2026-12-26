package kaldirma

import (
	"os"
	"path/filepath"
	"runtime"
	"testing"
	"time"
)

func TestIkiliKalintilari(t *testing.T) {
	l := IkiliKalintilari("/usr/local/bin/maestro-ajan-istemci")
	if len(l) != 4 || l[0] != "/usr/local/bin/maestro-ajan-istemci" || l[1] != l[0]+".eski" || l[2] != l[0]+".yeni" || l[3] != l[0]+".bozuk" {
		t.Fatalf("kalintilar: %v", l)
	}
	if IkiliKalintilari("") != nil {
		t.Fatal("bos ikili icin liste bos olmali")
	}
}

func TestPlanUygula(t *testing.T) {
	kok := t.TempDir()
	kurulum := filepath.Join(kok, "Maestro")
	veri := filepath.Join(kok, "veri", "ajan")
	dolu := filepath.Join(kok, "dolu")
	for _, d := range []string{kurulum, filepath.Join(veri, "gunluk"), dolu} {
		os.MkdirAll(d, 0o700)
	}
	ikili := filepath.Join(kurulum, "maestro-ajan-istemci.exe")
	for _, f := range []string{ikili, ikili + ".eski", filepath.Join(veri, "ajan.json"), filepath.Join(veri, "gunluk", "servis.log"), filepath.Join(dolu, "baskasinin.txt")} {
		os.WriteFile(f, []byte("x"), 0o600)
	}
	p := Plan{Dosyalar: IkiliKalintilari(ikili), Dizinler: []string{veri}, BossaSil: []string{kurulum, filepath.Dir(veri), dolu}}
	if kalan := p.Uygula(time.Second); len(kalan) != 0 {
		t.Fatalf("kalan: %v", kalan)
	}
	for _, y := range []string{ikili, ikili + ".eski", veri, kurulum, filepath.Dir(veri)} {
		if _, err := os.Lstat(y); err == nil {
			t.Fatalf("silinmeliydi: %s", y)
		}
	}
	if _, err := os.Stat(filepath.Join(dolu, "baskasinin.txt")); err != nil {
		t.Fatal("dolu klasor ve icindeki baskasinin dosyasi kalmali")
	}
	// Ikinci uygulama (her sey zaten yok) sorunsuz.
	if kalan := p.Uygula(time.Second); len(kalan) != 0 {
		t.Fatalf("ikinci uygulama: %v", kalan)
	}
}

func TestPlanKodlaCoz(t *testing.T) {
	kok := t.TempDir()
	p := Plan{Dosyalar: []string{filepath.Join(kok, "a b", "ş'ı.exe")}, Dizinler: []string{filepath.Join(kok, "veri")}, BossaSil: []string{kok},
		Profil: []KokluYol{{Kok: kok, Goreli: filepath.Join("Maestro", "ajan")}}}
	s, err := p.Kodla()
	if err != nil {
		t.Fatal(err)
	}
	g, err := PlanCoz(s)
	if err != nil || g.Dosyalar[0] != p.Dosyalar[0] || g.Dizinler[0] != p.Dizinler[0] || g.BossaSil[0] != kok || g.Profil[0] != p.Profil[0] {
		t.Fatalf("geri cozum: %#v %v", g, err)
	}
	kotu := []Plan{{Dosyalar: []string{"goreli.exe"}}, {Dizinler: []string{kok + string(filepath.Separator) + ".." + string(filepath.Separator) + "x"}}, {Dizinler: []string{"/"}}}
	if runtime.GOOS == "windows" {
		kotu = append(kotu, Plan{Dizinler: []string{`C:\`}})
	}
	kotu = append(kotu,
		Plan{Profil: []KokluYol{{Kok: "goreli", Goreli: "a"}}},
		Plan{Profil: []KokluYol{{Kok: kok, Goreli: filepath.Join("..", "x")}}},
		Plan{Profil: []KokluYol{{Kok: kok, Goreli: "."}}},
		Plan{ProfilBossa: []KokluYol{{Kok: kok, Goreli: filepath.Join(kok, "x")}}})
	for _, k := range kotu {
		s, _ := k.Kodla()
		if _, err := PlanCoz(s); err == nil {
			t.Fatalf("reddedilmeliydi: %#v", k)
		}
	}
	if _, err := PlanCoz("!!"); err == nil {
		t.Fatal("bozuk kodlama reddedilmeli")
	}
}
