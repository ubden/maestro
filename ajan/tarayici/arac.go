package tarayici

import (
	"bytes"
	"context"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strings"
	"time"
)

// SabitSurum, kurulumda onerilen playwright-cli surumudur (npm
// @playwright/cli; kullanici kapsaminda: npm install -g @playwright/cli@0.1.25).
const SabitSurum = "0.1.25"

// EklentiKimligi, Playwright Extension'in Chrome kimligidir.
const EklentiKimligi = "mmlmfjhmonkocbjadbfplnigmagldckm"

// AracBul, playwright-cli'nin node betigini ve node ikilisini bulur.
// MAESTRO_PLAYWRIGHT_CLI (betik yolu) ve MAESTRO_NODE once bakilir; sonra
// npm'in kullanici kapsamindaki kuresel klasoru (%APPDATA%\npm).
func AracBul() (node, betik string, ok bool) {
	betik = os.Getenv("MAESTRO_PLAYWRIGHT_CLI")
	if betik == "" {
		for _, kok := range npmKokleri() {
			y := filepath.Join(kok, "node_modules", "@playwright", "cli", "playwright-cli.js")
			if dosyaVar(y) {
				betik = y
				break
			}
		}
	}
	if betik == "" || !dosyaVar(betik) {
		return "", "", false
	}
	node = os.Getenv("MAESTRO_NODE")
	if node == "" {
		if y, err := exec.LookPath("node"); err == nil {
			node = y
		}
	}
	if node == "" && runtime.GOOS == "windows" {
		for _, y := range []string{os.Getenv("ProgramFiles") + `\nodejs\node.exe`, os.Getenv("ProgramFiles(x86)") + `\nodejs\node.exe`} {
			if dosyaVar(y) {
				node = y
				break
			}
		}
	}
	if node == "" {
		return "", "", false
	}
	return node, betik, true
}

func npmKokleri() []string {
	var l []string
	if runtime.GOOS == "windows" {
		if d := os.Getenv("APPDATA"); d != "" {
			l = append(l, filepath.Join(d, "npm"))
		}
	} else {
		if ev, err := os.UserHomeDir(); err == nil {
			l = append(l, filepath.Join(ev, ".npm-global", "lib"), filepath.Join(ev, ".local", "lib"))
		}
		l = append(l, "/usr/local/lib", "/usr/lib")
	}
	return l
}

func dosyaVar(y string) bool {
	b, err := os.Stat(y)
	return err == nil && b.Mode().IsRegular()
}

// GercekCalistirici, node ile playwright-cli'yi calistirir (Windows'ta
// konsol penceresi acilmaz). Her cagri en cok 5 dakika surer.
func GercekCalistirici(node, betik string) Calistirici {
	return func(ctx context.Context, dizin string, ortam []string, arg []string) ([]byte, error) {
		ctx, iptal := context.WithTimeout(ctx, 5*time.Minute)
		defer iptal()
		c := exec.CommandContext(ctx, node, append([]string{betik}, arg...)...)
		c.Dir = dizin
		c.Env = append(append(os.Environ(), "PLAYWRIGHT_CLI_SESSION=", "NO_COLOR=1"), ortam...)
		gizle(c)
		var cikti bytes.Buffer
		c.Stdout = &cikti
		c.Stderr = &cikti
		err := c.Run()
		return cikti.Bytes(), err
	}
}

// GercekAyar, kurulu urunun ayaridir: playwright-cli her cagrida yeniden
// aranir (oturum parcasi acikken kurulursa da bulunur).
func GercekAyar() Ayar {
	return Ayar{
		Dizin: VarsayilanDizin(),
		Calistir: func(ctx context.Context, dizin string, ortam []string, arg []string) ([]byte, error) {
			node, betik, ok := AracBul()
			if !ok {
				return nil, errArac
			}
			return GercekCalistirici(node, betik)(ctx, dizin, ortam, arg)
		},
		AracVar:    func() bool { _, _, ok := AracBul(); return ok },
		EklentiVar: ChromeEklentiVar,
	}
}

// ChromeEklentiVar, Chrome'un kullanici verisinde (her profil) Playwright
// Extension'in kurulu oldugunu soyler (playwright-core'un denetimiyle ayni:
// Extensions/<kimlik> klasoru ya da Preferences kaydi).
func ChromeEklentiVar() bool {
	kok := chromeVeriKoku()
	if kok == "" {
		return false
	}
	girdiler, err := os.ReadDir(kok)
	if err != nil {
		return false
	}
	for _, g := range girdiler {
		ad := g.Name()
		if !g.IsDir() || (ad != "Default" && !strings.HasPrefix(ad, "Profile ")) {
			continue
		}
		if b, err := os.Stat(filepath.Join(kok, ad, "Extensions", EklentiKimligi)); err == nil && b.IsDir() {
			return true
		}
		for _, f := range []string{"Preferences", "Secure Preferences"} {
			if ham, err := os.ReadFile(filepath.Join(kok, ad, f)); err == nil && bytes.Contains(ham, []byte(`"`+EklentiKimligi+`"`)) {
				return true
			}
		}
	}
	return false
}

func chromeVeriKoku() string {
	switch runtime.GOOS {
	case "windows":
		if d := os.Getenv("LOCALAPPDATA"); d != "" {
			return filepath.Join(d, "Google", "Chrome", "User Data")
		}
	case "darwin":
		if ev, err := os.UserHomeDir(); err == nil {
			return filepath.Join(ev, "Library", "Application Support", "Google", "Chrome")
		}
	default:
		if ev, err := os.UserHomeDir(); err == nil {
			return filepath.Join(ev, ".config", "google-chrome")
		}
	}
	return ""
}

// VarsayilanDizin, calisma kokudur: %LOCALAPPDATA%\Maestro\ogretme (Windows),
// ~/.cache/maestro/ogretme (diger).
func VarsayilanDizin() string {
	if d, err := os.UserCacheDir(); err == nil {
		if runtime.GOOS == "windows" {
			return filepath.Join(d, "Maestro", "ogretme")
		}
		return filepath.Join(d, "maestro", "ogretme")
	}
	return filepath.Join(os.TempDir(), "maestro-ogretme")
}
