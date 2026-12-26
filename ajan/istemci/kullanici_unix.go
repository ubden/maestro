//go:build !windows

package istemci

import (
	"os"
	"os/exec"
	"syscall"
)

// surecHazirla, SurecKullanicisi verildiyse sureci o kullanici olarak
// (gruplariyla) baslatacak bicimde duzenler; ortamdaki HOME, USER, LOGNAME
// ve XDG_RUNTIME_DIR o kullaniciya cevrilir, klasor verilmediyse ev klasoru
// kullanilir. Calisma aninda sinanmadi (Linux servisi, Asama 3.4).
func (i *Istemci) surecHazirla(cmd *exec.Cmd) {
	k := i.ayar.SurecKullanicisi
	if k == nil {
		return
	}
	if cmd.SysProcAttr == nil {
		cmd.SysProcAttr = &syscall.SysProcAttr{}
	}
	cmd.SysProcAttr.Credential = &syscall.Credential{Uid: k.Uid, Gid: k.Gid, Groups: k.Gruplar}
	taban := cmd.Env
	if taban == nil {
		taban = os.Environ()
	}
	cmd.Env = k.ortam(taban)
	if cmd.Dir == "" && k.Ev != "" {
		cmd.Dir = k.Ev
	}
}

// sahipligiVer, indirilen dosyayi SurecKullanicisi'na verir (root servis
// kullanicinin klasorune yazdiginda dosya root'a ait kalmasin).
func (i *Istemci) sahipligiVer(yol string) error {
	k := i.ayar.SurecKullanicisi
	if k == nil || os.Geteuid() != 0 {
		return nil
	}
	return os.Lchown(yol, int(k.Uid), int(k.Gid))
}

// oturumuKilitle, Unix'te yoktur (oturum parcasi yalniz Windows'ta).
func oturumuKilitle() error { return errDesteklenmiyor }
