//go:build windows

package merkez

import (
	"context"
	"os"
	"os/exec"
	"path/filepath"
	"syscall"
)

// kancaKomutu, kancayi cmd.exe /d /s /c ile hazirlar (gelistirme merkezi).
func kancaKomutu(ctx context.Context, komut string) *exec.Cmd {
	kabuk := os.Getenv("ComSpec")
	if kabuk == "" {
		kok := os.Getenv("SystemRoot")
		if kok == "" {
			kok = `C:\Windows`
		}
		kabuk = filepath.Join(kok, "System32", "cmd.exe")
	}
	cmd := exec.CommandContext(ctx, kabuk)
	cmd.SysProcAttr = &syscall.SysProcAttr{CmdLine: `cmd.exe /d /s /c "` + komut + `"`, HideWindow: true}
	return cmd
}
