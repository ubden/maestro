//go:build !windows

package istemci

import (
	"errors"
	"os"
	"os/exec"
)

// dosyaAc, dosyayi xdg-open ile acar. Grafik oturum (DISPLAY ya da
// WAYLAND_DISPLAY) yoksa hata doner. xdg-open beklenmez.
func dosyaAc(yol string) error {
	if os.Getenv("DISPLAY") == "" && os.Getenv("WAYLAND_DISPLAY") == "" {
		return errors.New("grafik oturum yok (DISPLAY ve WAYLAND_DISPLAY boş)")
	}
	ac, err := exec.LookPath("xdg-open")
	if err != nil {
		return errors.New("xdg-open bulunamadı")
	}
	cmd := exec.Command(ac, yol)
	if err := cmd.Start(); err != nil {
		return err
	}
	go func() { _ = cmd.Wait() }()
	return nil
}
