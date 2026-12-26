package istemci

import (
	"context"
	"encoding/json"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"runtime"
	"strings"
	"time"

	"github.com/ubden/maestro/protokol"
)

// claudeOrtamdanAtilan, ust bir Claude Code oturumunun cocuk sureclere
// biraktigi ve yeni oturumu o oturuma baglayan degiskenlerdir (ajan bir
// Claude Code oturumundan baslatildiysa). Cocuk bunlara gerek duymaz; kalirsa
// kendini baskasinin alt oturumu sanar. Kullanicinin kendi ayarlari
// (ANTHROPIC_*, CLAUDE_CONFIG_DIR, CLAUDE_CODE_GIT_BASH_PATH...) korunur.
var claudeOrtamdanAtilan = map[string]bool{
	"CLAUDECODE":                   true,
	"CLAUDE_CODE_ENTRYPOINT":       true,
	"CLAUDE_CODE_CHILD_SESSION":    true,
	"CLAUDE_CODE_SESSION_ID":       true,
	"CLAUDE_CODE_SESSION_ATTENDED": true,
	"CLAUDE_CODE_MESSAGING_SOCKET": true,
	"CLAUDE_CODE_MESSAGING_TOKEN":  true,
	"CLAUDE_CODE_CHILD_NOTES_DIR":  true,
	"CLAUDE_CODE_EXECPATH":         true,
	"CLAUDE_CODE_SSE_PORT":         true,
	"CLAUDE_PID":                   true,
	"CLAUDE_EFFORT":                true,
	"AI_AGENT":                     true,
}

// claudeOrtami, ajanin ortamindan ust oturum degiskenlerini cikarir; geri
// kalan her sey (PATH, kullanici ayarlari, kimlik bilgileri) oldugu gibi gecer.
func claudeOrtami(ortam []string) []string {
	cikti := make([]string, 0, len(ortam))
	for _, d := range ortam {
		ad, _, _ := strings.Cut(d, "=")
		if claudeOrtamdanAtilan[strings.ToUpper(ad)] {
			continue
		}
		cikti = append(cikti, d)
	}
	return cikti
}

func dosyaMi(yol string) bool {
	b, err := os.Stat(yol)
	return err == nil && !b.IsDir()
}

// claudeAdaylari, PATH'te bulunamazsa denenen kurulum yerleridir.
func claudeAdaylari(goos string, ortam func(string) string, ev string) []string {
	var l []string
	if goos == "windows" {
		if ev != "" {
			l = append(l, filepath.Join(ev, ".local", "bin", "claude.exe"))
		}
		if ad := ortam("APPDATA"); ad != "" {
			l = append(l, filepath.Join(ad, "npm", "claude.cmd"))
		}
		if ev != "" {
			l = append(l,
				filepath.Join(ev, "AppData", "Roaming", "npm", "claude.cmd"),
				filepath.Join(ev, ".claude", "local", "claude.exe"),
				filepath.Join(ev, ".claude", "local", "claude.cmd"),
			)
		}
		return l
	}
	if ev != "" {
		l = append(l,
			filepath.Join(ev, ".local", "bin", "claude"),
			filepath.Join(ev, ".claude", "local", "claude"),
			filepath.Join(ev, ".npm-global", "bin", "claude"),
		)
	}
	return append(l, "/usr/local/bin/claude", "/usr/bin/claude", "/opt/homebrew/bin/claude")
}

// ClaudeBul, claude ikilisini once PATH'te, sonra bilinen kurulum yerlerinde
// arar; bulamazsa bos dondurur.
func ClaudeBul() string {
	ev, _ := os.UserHomeDir()
	return claudeBul(ev)
}

// claudeBul, ClaudeBul'un ev klasoru verilen bicimidir (Linux servisi
// SurecKullanicisi'nin evinde arar).
func claudeBul(ev string) string {
	if yol, err := exec.LookPath("claude"); err == nil {
		if mutlak, err := filepath.Abs(yol); err == nil {
			return mutlak
		}
		return yol
	}
	for _, a := range claudeAdaylari(runtime.GOOS, os.Getenv, ev) {
		if dosyaMi(a) {
			return a
		}
	}
	return ""
}

// claudeYolu, ajanin kullanacagi claude ikilisidir (Ayar.Claude verilmisse o).
func (i *Istemci) claudeYolu() string {
	if i.ayar.Claude != "" {
		if dosyaMi(i.ayar.Claude) {
			return i.ayar.Claude
		}
		return ""
	}
	if i.ayar.SurecKullanicisi != nil {
		return claudeBul(i.evDizini())
	}
	return ClaudeBul()
}

var tirnakliDeseni = regexp.MustCompile(`"([^"]+)"`)

// shimHedefi, npm'in Windows'ta urettigi .cmd kisayolunun calistirdigi gercek
// dosyayi bulur: "%dp0%\...\claude.exe" (yeni paketler) ya da
// "%dp0%\...\cli.js" (eski paketler; node ile calisir). dizin, .cmd'nin
// klasorudur; varMi dosyanin varligini soyler.
func shimHedefi(icerik, dizin string, varMi func(string) bool) (exe, js string) {
	taban := strings.TrimRight(dizin, `\/`) + `\`
	for _, e := range tirnakliDeseni.FindAllStringSubmatch(icerik, -1) {
		s := e[1]
		ks := strings.ToLower(s)
		i := strings.Index(ks, "%dp0%")
		uzunluk := len("%dp0%")
		if i < 0 {
			i = strings.Index(ks, "%~dp0")
			uzunluk = len("%~dp0")
		}
		if i != 0 {
			continue // "_prog=%dp0%..." gibi atamalar ya da %dp0% icermeyenler
		}
		yol := taban + strings.TrimLeft(s[uzunluk:], `\/`)
		yol = strings.ReplaceAll(yol, "/", `\`)
		if strings.Contains(yol, "%") {
			continue
		}
		kucuk := strings.ToLower(yol)
		switch {
		case strings.HasSuffix(kucuk, `\node.exe`):
			continue
		case strings.HasSuffix(kucuk, ".exe") && exe == "" && varMi(yol):
			exe = yol
		case (strings.HasSuffix(kucuk, ".js") || strings.HasSuffix(kucuk, ".cjs") || strings.HasSuffix(kucuk, ".mjs")) && js == "" && varMi(yol):
			js = yol
		}
	}
	return exe, js
}

// claudeYurut, Claude Code'u basiz (-p) calistirir. Istem standart girdiden
// verilir; stream-json ciktisi cikti cercevelerine cevrilir.
func (i *Istemci) claudeYurut(ctx context.Context, arg json.RawMessage, cikti ciktiYaz) (int, string, any) {
	var a protokol.ClaudeArg
	if err := argCoz(arg, &a); err != nil || strings.TrimSpace(a.Istem) == "" {
		cikti(protokol.AkisErr, "claude görevi: istem verilmedi ya da argüman bozuk\n")
		return -1, protokol.HataGecersizArg, nil
	}
	yol := i.claudeYolu()
	if yol == "" {
		cikti(protokol.AkisErr, "claude bu cihazda bulunamadı (PATH, ~/.local/bin, npm)\n")
		return -1, protokol.HataClaudeYok, nil
	}
	dizin := strings.TrimSpace(a.Dizin)
	if dizin == "" {
		dizin = i.evDizini()
	}
	if dizin != "" {
		if b, err := os.Stat(dizin); err != nil || !b.IsDir() {
			cikti(protokol.AkisErr, fmt.Sprintf("çalışma klasörü bulunamadı: %s\n", dizin))
			return -1, protokol.HataBaslatilamadi, nil
		}
	}
	argumanlar := []string{"-p", "--output-format", "stream-json", "--verbose"}
	if m := strings.TrimSpace(a.Model); m != "" {
		argumanlar = append(argumanlar, "--model", m)
	}
	if d := strings.TrimSpace(a.Devam); d != "" {
		argumanlar = append(argumanlar, "--resume", d)
	}
	if im := strings.TrimSpace(a.IzinModu); im != "" {
		argumanlar = append(argumanlar, "--permission-mode", im)
	}
	argumanlar = append(argumanlar, a.EkArg...)

	cmd, err := claudeKomutu(yol, argumanlar)
	if err != nil {
		cikti(protokol.AkisErr, "claude başlatılamadı: "+err.Error()+"\n")
		return -1, protokol.HataBaslatilamadi, nil
	}
	cmd.Dir = dizin
	cmd.Env = claudeOrtami(os.Environ())
	i.surecHazirla(cmd)
	cmd.Stdin = strings.NewReader(a.Istem)
	cevirici := yeniClaudeCevirici(cikti)
	errw := &akisYazici{akis: protokol.AkisErr, gonder: cikti}
	cmd.Stdout = cevirici
	cmd.Stderr = errw
	cmd.WaitDelay = 3 * time.Second

	baslangic := time.Now()
	surec, err := surecBaslat(cmd, i.gorevKaydi())
	if err != nil {
		cikti(protokol.AkisErr, fmt.Sprintf("claude başlatılamadı: %v\n", err))
		return -1, protokol.HataBaslatilamadi, nil
	}
	bitti := make(chan struct{})
	go func() {
		select {
		case <-ctx.Done():
			surec.oldur()
		case <-bitti:
		}
	}()
	_ = cmd.Wait()
	close(bitti)
	surec.kapat()
	cevirici.bitir()
	errw.bosalt()

	sonuc := cevirici.sonuc(time.Since(baslangic))
	if ctx.Err() != nil {
		// Kesilen gorevde de oturum kimligi doner; --devam ile surdurulebilir.
		return -1, "", sonuc
	}
	if cmd.ProcessState == nil {
		return -1, protokol.HataIcHata, sonuc
	}
	return cmd.ProcessState.ExitCode(), "", sonuc
}
