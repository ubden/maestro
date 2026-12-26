//go:build windows

package istemci

import (
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"syscall"
)

// claudeKomutu, claude surecini hazirlar. npm'in .cmd kisayolu dogrudan
// calistirilmaz (cmd.exe tirnak kurallari argumanlari bozar): kisayolun
// gosterdigi claude.exe ya da node + cli.js bulunup o calistirilir. Bulunamazsa
// cmd.exe ile, argumanlar tirnaklanarak calistirilir.
func claudeKomutu(yol string, arg []string) (*exec.Cmd, error) {
	switch strings.ToLower(filepath.Ext(yol)) {
	case ".cmd", ".bat":
	default:
		return exec.Command(yol, arg...), nil
	}
	if d, err := os.Open(yol); err == nil {
		ham, _ := io.ReadAll(io.LimitReader(d, 64<<10))
		d.Close()
		dizin := filepath.Dir(yol)
		exe, js := shimHedefi(string(ham), dizin, dosyaMi)
		if exe != "" {
			return exec.Command(exe, arg...), nil
		}
		if js != "" {
			node := filepath.Join(dizin, "node.exe")
			if !dosyaMi(node) {
				node, err = exec.LookPath("node")
			}
			if err == nil {
				return exec.Command(node, append([]string{js}, arg...)...), nil
			}
		}
	}
	return cmdIleKomut(yol, arg)
}

// cmdIleKomut, .cmd dosyasini cmd.exe ile calistirir. cmd.exe'nin ozel
// karakterlerini tasiyan arguman guvenle tirnaklanamaz; reddedilir.
func cmdIleKomut(yol string, arg []string) (*exec.Cmd, error) {
	satir := `"` + yol + `"`
	for _, a := range arg {
		if strings.ContainsAny(a, "\"%!^&|<>\r\n") {
			return nil, fmt.Errorf("argüman cmd.exe ile güvenle aktarılamıyor (claude .cmd kısayolu çözülemedi): %q", a)
		}
		satir += ` "` + a + `"`
	}
	kabuk := os.Getenv("ComSpec")
	if kabuk == "" {
		kabuk = sistemYolu("cmd.exe")
	}
	cmd := exec.Command(kabuk)
	cmd.SysProcAttr = &syscall.SysProcAttr{CmdLine: `cmd.exe /d /s /c "` + satir + `"`}
	return cmd, nil
}
