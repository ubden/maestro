// Package lisans, dağıtılan ikililere giren her modülün THIRD_PARTY_NOTICES.md'de geçtiğini sınar.
package lisans

import (
	"os"
	"os/exec"
	"strings"
	"testing"
)

func TestIkiliModulleriBildirilmis(t *testing.T) {
	ham, err := os.ReadFile("../../THIRD_PARTY_NOTICES.md")
	if err != nil {
		t.Fatal(err)
	}
	for _, h := range [][2]string{
		{"linux", "./sunucu/cmd/maestro-merkez"},
		{"linux", "./ajan/cmd/maestro-ajan-istemci"},
		{"windows", "./ajan/cmd/maestro-ajan-istemci"},
	} {
		k := exec.Command("go", "list", "-deps", "-f", "{{with .Module}}{{if not .Main}}{{.Path}}{{end}}{{end}}", h[1])
		k.Dir = "../.."
		k.Env = append(os.Environ(), "GOOS="+h[0], "CGO_ENABLED=0")
		cikti, err := k.Output()
		if err != nil {
			t.Fatalf("%s %s: %v", h[0], h[1], err)
		}
		for _, m := range strings.Fields(string(cikti)) {
			if !strings.Contains(string(ham), "`"+m+"`") {
				t.Errorf("%s: %s THIRD_PARTY_NOTICES.md'de yok", h[0], m)
			}
		}
	}
}
