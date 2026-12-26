//go:build windows

package kurulum

import (
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"syscall"
	"testing"
)

// TestKurPs1MerkezAdresi, betigi belgelendigi bicimde (betik blogu) Windows
// PowerShell 5.1'de calistirir. Adresi gecerli denemeler yukseltme denetiminde
// durur; surec yukseltilmisse atlanir.
func TestKurPs1MerkezAdresi(t *testing.T) {
	ps := filepath.Join(os.Getenv("SystemRoot"), "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
	if _, err := os.Stat(ps); err != nil {
		t.Skip("Windows PowerShell yok")
	}
	betik := betikOku(t, "kur.ps1")
	const sonraki = "PowerShell ister"
	for _, d := range betikDenemeleri(sonraki) {
		if d.beklenen == sonraki && Yukseltilmis() {
			continue
		}
		yol := filepath.Join(t.TempDir(), "kur.ps1")
		if err := os.WriteFile(yol, []byte(strings.Replace(betik, yerTutucu, d.sunan, 1)), 0o600); err != nil {
			t.Fatal(err)
		}
		komut := "[Console]::OutputEncoding = [Text.Encoding]::UTF8; & ([scriptblock]::Create((Get-Content -Raw -Encoding UTF8 -LiteralPath '" + strings.ReplaceAll(yol, "'", "''") + "')))"
		if d.merkez != "" {
			komut += " -Merkez '" + d.merkez + "'"
		}
		c := exec.Command(ps, "-NoProfile", "-NonInteractive", "-Command", komut)
		c.Env = ortamsiz()
		c.SysProcAttr = &syscall.SysProcAttr{HideWindow: true}
		cikti, err := c.CombinedOutput()
		if err != nil || !strings.Contains(string(cikti), d.beklenen) {
			t.Errorf("%s: %q beklenirdi: %v %s", d.ad, d.beklenen, err, cikti)
		}
	}
}
