package tarayici

import (
	"context"
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/ubden/maestro/protokol"
)

// TestGercekZincir, gercek playwright-cli ile kayit -> betik -> tekrar zincirini
// AYRI (gecici profilli) Chrome'da sinar; sahibinin Chrome'una ve hesaplarina
// dokunmaz. Yalniz MAESTRO_TARAYICI_GERCEK=1 iken calisir (Chrome ve
// npm install -g @playwright/cli@0.1.25 gerekir). Sahibinin "gosterdigi" eylem
// burada ayni oturuma playwright-cli komutuyla verilir (kaydedici DOM
// olaylarini yakalar). MAESTRO_TARAYICI_BETIK verilirse (Pi'nin isledigi
// betik govdesi) kayit adimi atlanir ve o betik kuru + gercek tekrar edilir.
func TestGercekZincir(t *testing.T) {
	if os.Getenv("MAESTRO_TARAYICI_GERCEK") != "1" {
		t.Skip("MAESTRO_TARAYICI_GERCEK=1 değil")
	}
	a := GercekAyar()
	dizin := os.Getenv("MAESTRO_TARAYICI_DIZIN")
	if dizin == "" {
		dizin = t.TempDir()
	}
	a.Dizin = dizin
	a.Bildir = func(b, m string) { t.Logf("bildirim: %s: %s", b, m) }
	y := Yeni(a)
	if !y.aracVar() {
		t.Fatal("playwright-cli bulunamadı")
	}
	adres := os.Getenv("MAESTRO_TARAYICI_ADRES")
	if adres == "" {
		adres = "https://example.com"
	}
	if govdeYolu := os.Getenv("MAESTRO_TARAYICI_BETIK"); govdeYolu != "" {
		govde, err := os.ReadFile(govdeYolu)
		if err != nil {
			t.Fatal(err)
		}
		var param map[string]string
		_ = json.Unmarshal([]byte(os.Getenv("MAESTRO_TARAYICI_PARAM")), &param)
		for _, kuru := range []bool{true, false} {
			if !kuru && os.Getenv("MAESTRO_TARAYICI_GERCEK_KOS") != "1" {
				break
			}
			kod, hata, s := yurut(y, protokol.TarayiciArg{Islem: protokol.TarayiciTekrar, Tarayici: protokol.TarayiciAyri, Adres: adres,
				Betik: string(govde), Param: param, Kuru: kuru})
			t.Logf("tekrar kuru=%v: kod %d hata %q sonuc %+v", kuru, kod, hata, s)
			if kod != 0 {
				t.Fatal("tekrar başarısız")
			}
			if kuru && (s.Durum != "kuru_tamam" || s.Ekran == "") {
				t.Fatalf("kuru koşu ekran görüntüsüyle durmalıydı: %+v", s)
			}
			if !kuru && s.Durum != "tamam" {
				t.Fatalf("gerçek koşu tamamlanmalıydı: %+v", s)
			}
		}
		return
	}
	kod, hata, s := yurut(y, protokol.TarayiciArg{Islem: protokol.TarayiciKayitBaslat, Ad: "sinama", SureSn: 120, Tarayici: protokol.TarayiciAyri, Adres: adres})
	if kod != 0 {
		t.Fatalf("baslat: %q %+v", hata, s)
	}
	for _, e := range strings.Split(os.Getenv("MAESTRO_TARAYICI_EYLEM"), "\n") {
		if strings.TrimSpace(e) == "" {
			continue
		}
		komut, hedef, _ := strings.Cut(e, " ")
		arg := []string{komut}
		if komut == "fill" {
			h, deger, _ := strings.Cut(hedef, " || ")
			arg = append(arg, h, deger)
		} else {
			arg = append(arg, hedef)
		}
		if _, err := y.cli(context.Background(), KayitOturumu, arg...); err != nil {
			t.Fatalf("eylem %q: %v", e, err)
		}
	}
	kod, hata, s = yurut(y, protokol.TarayiciArg{Islem: protokol.TarayiciKayitBitir})
	if kod != 0 || s.Dosya == "" {
		t.Fatalf("bitir: %q %+v", hata, s)
	}
	ham, _ := os.ReadFile(s.Dosya)
	t.Logf("kayıt (%d eylem) %s:\n%s", s.Eylem, s.Dosya, ham)
	if hedef := os.Getenv("MAESTRO_TARAYICI_KAYIT_KOPYA"); hedef != "" {
		_ = os.WriteFile(hedef, ham, 0o600)
	}
	if l, _ := filepath.Glob(filepath.Join(dizin, ".playwright-cli", "*")); len(l) != 0 {
		t.Fatalf("sayfa anlıkları temizlenmeli: %v", l)
	}
}
