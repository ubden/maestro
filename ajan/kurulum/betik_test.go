package kurulum

import (
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
)

// Kurulum betiklerinin merkez adresi denetimi. Betikler bu denetimlerde hicbir
// sey indirmeden durur; sinama hicbir sey kurmaz.

// yerTutucu, merkezin betigi sunarken kendi adresiyle degistirdigi metindir
// (iki betikte de tek yerde, bir atama satirinda durur).
const yerTutucu = "@MAESTRO_MERKEZ@"

func betikOku(t *testing.T, ad string) string {
	t.Helper()
	b, err := os.ReadFile(filepath.Join("..", "..", "sunucu", "kurulum", ad))
	if err != nil {
		t.Fatal(err)
	}
	return string(b)
}

func TestBetiklerdeMerkezYerTutucusu(t *testing.T) {
	for ad, satir := range map[string]string{
		"kur.sh":  "\nSUNAN_MERKEZ='" + yerTutucu + "'\n",
		"kur.ps1": "\n$sunanMerkez = '" + yerTutucu + "'\n",
	} {
		b := strings.ReplaceAll(betikOku(t, ad), "\r\n", "\n")
		if strings.Count(b, yerTutucu) != 1 || !strings.Contains(b, satir) {
			t.Errorf("%s: yer tutucu yalniz %q satirinda olmali", ad, strings.TrimSpace(satir))
		}
	}
}

type betikDenemesi struct {
	ad, sunan, merkez string
	beklenen          string // ciktida aranan metin
}

const (
	gerekliMetni  = "adresi gerekli"
	httpsMetni    = "https:// ile"
	doluMerkez    = "https://maestro.ornek.com/pwa/ajan"
	bozukGeriAdr1 = "http://127.0.0.1:x@baska.example"
	bozukGeriAdr2 = "http://127.0.0.1:80@baska.example/pwa/ajan"
	bozukGeriAdr3 = "http://localhost.baska.example/pwa/ajan"
)

func betikDenemeleri(sonraki string) []betikDenemesi {
	return []betikDenemesi{
		{"yer tutucu dolmamis", yerTutucu, "", gerekliMetni},
		{"merkez adresi bilinmiyor", "", "", gerekliMetni},
		{"merkez doldurmus", doluMerkez, "", sonraki},
		{"secenek", yerTutucu, doluMerkez, sonraki},
		{"geri dongu", yerTutucu, "http://127.0.0.1:8787/pwa/ajan", sonraki},
		{"geri dongu, ad", yerTutucu, "http://localhost:8787", sonraki},
		{"uzak http", yerTutucu, "http://maestro.ornek.com/pwa/ajan", httpsMetni},
		{"kullanici bilgisi, harf", yerTutucu, bozukGeriAdr1, httpsMetni},
		{"kullanici bilgisi, rakam", yerTutucu, bozukGeriAdr2, httpsMetni},
		{"geri donguye benzeyen ad", yerTutucu, bozukGeriAdr3, httpsMetni},
	}
}

// ortamsiz, sureci MAESTRO_* degiskenleri olmadan calistirir.
func ortamsiz() []string {
	var l []string
	for _, d := range os.Environ() {
		if !strings.HasPrefix(strings.ToUpper(d), "MAESTRO_") {
			l = append(l, d)
		}
	}
	return l
}

func TestKurShMerkezAdresi(t *testing.T) {
	sh, err := exec.LookPath("sh")
	if err != nil {
		t.Skip("sh yok")
	}
	betik := betikOku(t, "kur.sh")
	for _, d := range betikDenemeleri("root gerekir") {
		dizin := t.TempDir()
		// Sinama root olarak calissa bile betik adres denetiminden sonra dursun.
		// Komut degil islev: PATH'e dokunmadan iki isletim sisteminde de calisir.
		s := strings.Replace(betik, "set -eu\n", "set -eu\nid() { echo 1000; }\n", 1)
		s = strings.Replace(s, yerTutucu, d.sunan, 1)
		if err := os.WriteFile(filepath.Join(dizin, "kur.sh"), []byte(s), 0o600); err != nil {
			t.Fatal(err)
		}
		arg := []string{"kur.sh"}
		if d.merkez != "" {
			arg = append(arg, "--merkez", d.merkez)
		}
		c := exec.Command(sh, arg...)
		c.Dir, c.Env = dizin, ortamsiz()
		cikti, err := c.CombinedOutput()
		if err == nil || !strings.Contains(string(cikti), d.beklenen) {
			t.Errorf("%s: %q beklenirdi: %v %s", d.ad, d.beklenen, err, cikti)
		}
	}
}
