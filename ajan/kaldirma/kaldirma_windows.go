//go:build windows

package kaldirma

import (
	"flag"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"syscall"
	"time"

	"golang.org/x/sys/windows"
	"golang.org/x/sys/windows/registry"
)

// TemizleKomutAdi, yardimcinin komut adidir (maestro-ajan-istemci kaldir-temizle).
const TemizleKomutAdi = "kaldir-temizle"

const (
	// surecBeklemesi, servis surecinin cikmasinin en cok ne kadar beklenecegidir.
	surecBeklemesi = 2 * time.Minute
	// silmeSuresi, kilitli kalan dosyalar icin yeniden deneme suresidir
	// (oturum parcalari ve WebView2 surecleri kapanirken).
	silmeSuresi = 45 * time.Second
)

// ProfilKlasorleri, ajanin kullanici oturumlarinda (tepsi, masa, el) actigi
// klasorlerdir: her profilde %LOCALAPPDATA%\Maestro altindaki BIZIM alt
// klasorlerimiz ve bossa Maestro klasorunun kendisi. Baska bir "Maestro"
// uygulamasinin dosyalarina dokunulmaz (yalniz bilinen alt klasorler).
func ProfilKlasorleri() (dizinler, bossa []KokluYol) {
	k, err := registry.OpenKey(registry.LOCAL_MACHINE, `SOFTWARE\Microsoft\Windows NT\CurrentVersion\ProfileList`, registry.ENUMERATE_SUB_KEYS|registry.READ)
	if err != nil {
		return nil, nil
	}
	defer k.Close()
	sidler, _ := k.ReadSubKeyNames(-1)
	for _, sid := range sidler {
		if !strings.HasPrefix(sid, "S-1-5-21-") { // yalniz gercek kullanici hesaplari
			continue
		}
		p, err := registry.OpenKey(k, sid, registry.QUERY_VALUE)
		if err != nil {
			continue
		}
		yol, _, err := p.GetStringValue("ProfileImagePath")
		p.Close()
		if err != nil || yol == "" {
			continue
		}
		if acik, err := registry.ExpandString(yol); err == nil {
			yol = acik
		}
		if _, err := os.Stat(filepath.Join(yol, maestroGoreli)); err != nil {
			continue
		}
		d, b := profilYollari(yol)
		dizinler = append(dizinler, d...)
		bossa = append(bossa, b)
	}
	return dizinler, bossa
}

// maestroGoreli, profil klasorune gore bizim klasorumuzdur.
const maestroGoreli = `AppData\Local\Maestro`

// profilYollari, tek bir profilde silineceklerdir.
func profilYollari(profil string) (dizinler []KokluYol, bossa KokluYol) {
	for _, alt := range []string{"ajan", "el", "el-varliklar", "masa", "ogretme"} {
		dizinler = append(dizinler, KokluYol{Kok: profil, Goreli: filepath.Join(maestroGoreli, alt)})
	}
	return dizinler, KokluYol{Kok: profil, Goreli: maestroGoreli}
}

// YardimciBaslat, exe'nin (calisan ajan ikilisi) gecici bir kopyasini
// "kaldir-temizle" komutuyla ayrik ve pencereisiz baslatir. Kopya, pid'li
// surecin (servis) cikmasini bekler, plani uygular ve en sonda kendi
// kopyasini da siler. Kopya kurulum klasorunun disinda oldugu icin kurulum
// klasoru silinebilir.
func YardimciBaslat(exe string, pid int, p Plan) error {
	_, err := yardimciBaslat(exe, pid, p)
	return err
}

// yardimciBaslat, YardimciBaslat'tir; gecici klasoru de dondurur (sinama).
func yardimciBaslat(exe string, pid int, p Plan) (string, error) {
	kodlu, err := p.Kodla()
	if err != nil {
		return "", err
	}
	dizin, err := os.MkdirTemp("", "maestro-kaldir-")
	if err != nil {
		return "", err
	}
	kopya := filepath.Join(dizin, "maestro-kaldir.exe")
	if err := dosyaKopyala(exe, kopya); err != nil {
		_ = os.RemoveAll(dizin)
		return "", fmt.Errorf("yardımcı kopyalanamadı: %w", err)
	}
	c := exec.Command(kopya, TemizleKomutAdi, "--pid", fmt.Sprint(pid), "--plan", kodlu)
	c.Dir = filepath.Dir(dizin)
	c.SysProcAttr = &syscall.SysProcAttr{HideWindow: true, CreationFlags: windows.CREATE_NO_WINDOW | windows.CREATE_NEW_PROCESS_GROUP}
	if err := c.Start(); err != nil {
		_ = os.RemoveAll(dizin)
		return "", fmt.Errorf("yardımcı başlatılamadı: %w", err)
	}
	_ = c.Process.Release()
	return dizin, nil
}

// TemizleKomutu, "kaldir-temizle --pid N --plan P" komutudur (yardimci kopya).
func TemizleKomutu(arg []string, cikis io.Writer) int {
	fs := flag.NewFlagSet(TemizleKomutAdi, flag.ContinueOnError)
	pid := fs.Int("pid", 0, "çıkması beklenecek süreç")
	plan := fs.String("plan", "", "silinecekler (kodlu)")
	if err := fs.Parse(arg); err != nil {
		return 64
	}
	p, err := PlanCoz(*plan)
	if err != nil {
		fmt.Fprintln(cikis, err)
		return 64
	}
	if *pid > 0 {
		SurecBekle(*pid, surecBeklemesi)
	}
	kalan := p.Uygula(silmeSuresi)
	for _, y := range kalan {
		fmt.Fprintf(cikis, "silinemedi: %s\n", y)
	}
	kendiniSil()
	if len(kalan) > 0 {
		return 1
	}
	return 0
}

// SurecBekle, pid'li surecin cikmasini en cok sure kadar bekler.
func SurecBekle(pid int, sure time.Duration) {
	h, err := windows.OpenProcess(windows.SYNCHRONIZE, false, uint32(pid))
	if err != nil {
		return // surec zaten yok (ya da erisim yok: bekleme suresiz kalmasin)
	}
	defer windows.CloseHandle(h)
	_, _ = windows.WaitForSingleObject(h, uint32(sure/time.Millisecond))
}

// kendiniSil, yardimci kopyayi ve gecici klasorunu siler: calisan ikili
// kendini silemedigi icin cmd biraz bekleyip siler. Yol bizim actigimiz
// gecici klasordur; cmd'nin ozel karakterlerini icerirse yeniden baslatmada
// silinmek uzere isaretlenir.
func kendiniSil() {
	exe, err := os.Executable()
	if err != nil || !strings.HasPrefix(filepath.Base(filepath.Dir(exe)), "maestro-kaldir-") {
		return // gecici kopya degil (elle calistirilmis): kendine dokunmaz
	}
	dizin := filepath.Dir(exe)
	if strings.ContainsAny(dizin, "\"%&^|<>!") {
		if p, err := windows.UTF16PtrFromString(exe); err == nil {
			_ = windows.MoveFileEx(p, nil, windows.MOVEFILE_DELAY_UNTIL_REBOOT)
		}
		if p, err := windows.UTF16PtrFromString(dizin); err == nil {
			_ = windows.MoveFileEx(p, nil, windows.MOVEFILE_DELAY_UNTIL_REBOOT)
		}
		return
	}
	cmd := filepath.Join(os.Getenv("SystemRoot"), "System32", "cmd.exe")
	if os.Getenv("SystemRoot") == "" {
		cmd = `C:\Windows\System32\cmd.exe`
	}
	c := exec.Command(cmd)
	c.Dir = filepath.Dir(dizin) // calisma klasoru silinecek klasor olursa rd basarisiz olur
	c.SysProcAttr = &syscall.SysProcAttr{
		HideWindow:    true,
		CreationFlags: windows.CREATE_NO_WINDOW | windows.CREATE_NEW_PROCESS_GROUP,
		CmdLine:       fmt.Sprintf(`"%s" /d /c ping -n 4 127.0.0.1 >nul & del /f /q "%s" & rd /s /q "%s"`, cmd, exe, dizin),
	}
	if err := c.Start(); err == nil {
		_ = c.Process.Release()
	}
}

func dosyaKopyala(kaynak, hedef string) error {
	k, err := os.Open(kaynak)
	if err != nil {
		return err
	}
	defer k.Close()
	h, err := os.OpenFile(hedef, os.O_CREATE|os.O_EXCL|os.O_WRONLY, 0o700)
	if err != nil {
		return err
	}
	if _, err := io.Copy(h, k); err != nil {
		h.Close()
		return err
	}
	return h.Close()
}
