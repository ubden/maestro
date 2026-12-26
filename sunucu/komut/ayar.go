package komut

import (
	"context"
	"errors"
	"fmt"
	"io/fs"
	"os"
	"os/exec"
	"strings"
	"time"
)

// Ayar katmaninin betigi ve onu calistiran yorumlayici (mutlak yol: PATH'e
// konan ayni adli dosya calismaz). Betik yalniz merkezin cihazindadir.
var (
	ayarBetigi  = "/usr/local/lib/maestro/ayar.py"
	ayarPythonu = "/usr/bin/python3"
)

// ayarOku, guvenlik ayarini ayar katmanindan okur. Ortam degiskenine bakmaz:
// komutu calistiran, denetimi ortamla kapatamasin. Ayar katmani kurulu degilse
// bos doner; kurulu ama okunamiyorsa hata doner. Sinamada degistirilir.
var ayarOku = func(ad string) (string, error) {
	if _, err := os.Stat(ayarBetigi); errors.Is(err, fs.ErrNotExist) {
		return "", nil
	}
	ctx, iptal := context.WithTimeout(context.Background(), 15*time.Second)
	defer iptal()
	cikti, err := exec.CommandContext(ctx, ayarPythonu, "-I", ayarBetigi, "al", ad).Output()
	if err != nil {
		return "", fmt.Errorf("%s: %w", ayarBetigi, err)
	}
	return strings.TrimSpace(string(cikti)), nil
}
