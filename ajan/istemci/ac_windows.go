//go:build windows

package istemci

import (
	"errors"
	"path/filepath"

	"golang.org/x/sys/windows"
)

// dosyaAc, dosyayi varsayilan uygulamasiyla acar (ShellExecute "open").
// Ajan servis olarak (oturum 0) calisiyorsa ekran yoktur; hata doner.
func dosyaAc(yol string) error {
	var oturum uint32
	if err := windows.ProcessIdToSessionId(windows.GetCurrentProcessId(), &oturum); err == nil && oturum == 0 {
		return errors.New("etkileşimli oturum yok (ajan servis olarak çalışıyor)")
	}
	fiil, err := windows.UTF16PtrFromString("open")
	if err != nil {
		return err
	}
	dosya, err := windows.UTF16PtrFromString(yol)
	if err != nil {
		return err
	}
	dizin, err := windows.UTF16PtrFromString(filepath.Dir(yol))
	if err != nil {
		return err
	}
	return windows.ShellExecute(0, fiil, dosya, nil, dizin, windows.SW_SHOWNORMAL)
}
