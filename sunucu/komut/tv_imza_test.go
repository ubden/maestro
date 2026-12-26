package komut

import (
	"bytes"
	"encoding/json"
	"errors"
	"io"
	"log"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/ubden/maestro/protokol"
	"github.com/ubden/maestro/sunucu/merkez"
)

// Kendi televizyon uygulamamiz (maestro-tv-*.apk) kurulurken beklenen imza
// ayardan gelir: ilk kurulumda Android imza surekliligini koruyamaz.
func TestTvKurImzasiAyardan(t *testing.T) {
	dizin := t.TempDir()
	m, err := merkez.Yeni(merkez.Ayar{VeriDizini: dizin, Gunluk: log.New(io.Discard, "", 0)}) // yerel-anahtar dosyasini yazar
	if err != nil {
		t.Fatal(err)
	}
	m.Kapat()
	paketinki, baska := strings.Repeat("ab", 32), strings.Repeat("cd", 32)
	var gelen []string
	s := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { // sahte merkez + ajan
		var istek protokol.TvIstegi
		if err := json.NewDecoder(r.Body).Decode(&istek); err != nil {
			t.Error(err)
		}
		gelen = append(gelen, istek.Arg.Imza)
		b := protokol.Bitti{}
		if istek.Arg.Imza != "" && istek.Arg.Imza != paketinki {
			b = protokol.Bitti{Kod: -1, Hata: protokol.HataImzaUyusmuyor}
		}
		ham, _ := protokol.Kodla(&b)
		w.Write(append(ham, '\n'))
	}))
	defer s.Close()
	eski := ayarOku
	defer func() { ayarOku = eski }()

	const bizim, yabanci = "maestro-tv-1.2.3.apk", "baska-uygulama.apk"
	for _, d := range []struct {
		ad, dosya, ayar string
		ayarHata        error
		bayrak          []string
		kod             int
		imza            string
		ayardan         bool
	}{
		{ad: "bos ayar", dosya: bizim},
		{ad: "uyan", dosya: bizim, ayar: strings.ToUpper(paketinki), imza: paketinki, ayardan: true},
		{ad: "uymayan", dosya: bizim, ayar: baska, kod: CikisTvImza, imza: baska, ayardan: true},
		{ad: "baska uygulama", dosya: yabanci, ayar: baska},
		{ad: "bayrak once gelir", dosya: bizim, ayar: baska, bayrak: []string{"--imza", paketinki}, imza: paketinki},
		{ad: "ayar okunamadi", dosya: bizim, ayarHata: errors.New("bozuk"), kod: CikisGenel, imza: "-"},
		{ad: "ayar gecersiz", dosya: bizim, ayar: "1234", kod: CikisGenel, imza: "-"},
		{ad: "iki imza", dosya: bizim, ayar: paketinki + "," + baska, kod: CikisGenel, imza: "-"},
	} {
		t.Run(d.ad, func(t *testing.T) {
			gelen = nil
			ayarOku = func(ad string) (string, error) {
				if ad != "MAESTRO_TV_APK_IMZA" {
					t.Errorf("okunan ayar: %s", ad)
				}
				return d.ayar, d.ayarHata
			}
			var cikti, hata bytes.Buffer
			kod := Calistir(append([]string{"tv", "kur", "salon", filepath.Join(dizin, d.dosya), "--merkez", s.URL, "--veri", dizin}, d.bayrak...), &cikti, &hata)
			if kod != d.kod {
				t.Fatalf("cikis %d (beklenen %d): %s", kod, d.kod, hata.String())
			}
			if d.imza == "-" {
				if len(gelen) != 0 || !strings.Contains(hata.String(), "MAESTRO_TV_APK_IMZA") {
					t.Fatalf("istek gitmemeli ve neden yazilmali: %q %s", gelen, hata.String())
				}
				return
			}
			if len(gelen) != 1 || gelen[0] != d.imza {
				t.Fatalf("giden imza: %q (beklenen %q)", gelen, d.imza)
			}
			if strings.Contains(hata.String(), "beklenen imza ayardan") != d.ayardan {
				t.Fatalf("bildirim: %s", hata.String())
			}
		})
	}
}

// Ayar katmani kurulu degilse (gelistirme bilgisayari) ayar bos sayilir; betik
// var ama calismiyorsa hata doner. Ortam degiskeni sayilmaz.
func TestAyarBetigindenOkuma(t *testing.T) {
	eski := ayarBetigi
	defer func() { ayarBetigi = eski }()
	t.Setenv("MAESTRO_TV_APK_IMZA", strings.Repeat("ef", 32))
	ayarBetigi = filepath.Join(t.TempDir(), "ayar.py")
	if v, err := ayarOku("MAESTRO_TV_APK_IMZA"); v != "" || err != nil {
		t.Fatalf("betik yokken: %q %v", v, err)
	}
	if err := os.WriteFile(ayarBetigi, []byte("import sys\nsys.exit(4)\n"), 0o600); err != nil {
		t.Fatal(err)
	}
	if _, err := ayarOku("MAESTRO_TV_APK_IMZA"); err == nil {
		t.Fatal("calismayan betik hata vermeli")
	}
	if _, err := os.Stat(ayarPythonu); err != nil {
		t.Skip("bu bilgisayarda " + ayarPythonu + " yok; okuma sinanmadi")
	}
	if err := os.WriteFile(ayarBetigi, []byte("import sys\nprint(' '.join(sys.argv[1:]))\n"), 0o600); err != nil {
		t.Fatal(err)
	}
	if v, err := ayarOku("MAESTRO_TV_APK_IMZA"); v != "al MAESTRO_TV_APK_IMZA" || err != nil {
		t.Fatalf("%q %v", v, err)
	}
}
