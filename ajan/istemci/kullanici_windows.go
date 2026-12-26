//go:build windows

package istemci

import (
	"os/exec"

	"golang.org/x/sys/windows"
)

// surecHazirla, Windows'ta bir sey yapmaz: kullanici olarak calistirma
// oturum parcasinin isidir (surec zaten kullanicinin oturumunda doğar).
func (i *Istemci) surecHazirla(*exec.Cmd) {}

// sahipligiVer, Windows'ta gerekmez (dosyayi oturum parcasi kullanici olarak yazar).
func (i *Istemci) sahipligiVer(string) error { return nil }

var lockWorkStation = windows.NewLazySystemDLL("user32.dll").NewProc("LockWorkStation")

// oturumuKilitle, cagiranin oturumunu kilitler (user32 LockWorkStation).
// Yalniz etkilesimli masaustune bagli bir surecten calisir.
func oturumuKilitle() error {
	if err := lockWorkStation.Find(); err != nil {
		return err
	}
	r, _, err := lockWorkStation.Call()
	if r == 0 {
		return err
	}
	return nil
}
