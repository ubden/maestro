package komut

import (
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"log"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"sync/atomic"
	"testing"

	"github.com/ubden/maestro/protokol"
	"github.com/ubden/maestro/sunucu/merkez"
)

func kodu(err error) int {
	var h *hata
	if errors.As(err, &h) {
		return h.kod
	}
	return -1
}

func TestGirdiAyristirEksiSayilar(t *testing.T) {
	fs, _ := girdiBayraklari("fare", io.Discard)
	s, err := fareCoz(fs, []string{"Ana PC", "tikla", "-1500", "-20", "--dugme", "sag", "--json"})
	if err != nil || *s.arg.X != -1500 || *s.arg.Y != -20 || s.arg.Dugme != "sag" || s.ajan != "Ana PC" {
		t.Fatalf("eksi koordinat: %+v %v", s, err)
	}
	fs, _ = girdiBayraklari("fare", io.Discard)
	s, err = fareCoz(fs, []string{"--goreli", "Ana PC", "tasi", "10", "-5"})
	if err != nil || !s.arg.Goreli || *s.arg.X != 10 || *s.arg.Y != -5 {
		t.Fatalf("göreli: %+v %v", s, err)
	}
}

func TestFareCozHatalarVeSurukle(t *testing.T) {
	fs, _ := girdiBayraklari("fare", io.Discard)
	s, err := fareCoz(fs, []string{"pc", "surukle", "0", "0", "--hedef", "-300,40", "--sure", "750ms"})
	if err != nil || *s.arg.HedefX != -300 || *s.arg.HedefY != 40 || s.arg.SureMs != 750 {
		t.Fatalf("sürükle: %+v %v", s, err)
	}
	kotu := [][]string{
		{"pc"}, {"pc", "zipla"}, {"pc", "tikla", "1"}, {"pc", "tikla", "a", "b"}, {"pc", "surukle", "1", "1"},
		{"pc", "tasi"}, {"pc", "tekerlek"}, {"pc", "surukle", "1", "1", "--hedef", "1;2"}, {"pc", "tikla", "--sure", "-1s"},
		{"pc", "tikla", "1", "1", "--goruntu", "x.png", "--goreli"},
	}
	for _, a := range kotu {
		fs, _ := girdiBayraklari("fare", io.Discard)
		if _, err := fareCoz(fs, a); err == nil || kodu(err) != CikisKullanim {
			t.Errorf("%q kabul edildi ya da yanlış kod: %v", a, err)
		}
	}
}

// TestFareGoruntuKoordinati: --goruntu, ekran komutunun yazdigi .json ust
// verisiyle goruntu pikselini sanal masaustu pikseline cevirir.
func TestFareGoruntuKoordinati(t *testing.T) {
	d := t.TempDir()
	goruntu := filepath.Join(d, "ekran.png")
	ust := protokol.EkranSonuc{Bolge: protokol.Dikdortgen{Sol: -1920, Ust: 0, Genislik: 4480, Yukseklik: 1440}, Genislik: 2240, Yukseklik: 720, Yol: goruntu}
	ham, _ := json.Marshal(ust)
	if err := os.WriteFile(goruntu+".json", ham, 0o600); err != nil {
		t.Fatal(err)
	}
	fs, _ := girdiBayraklari("fare", io.Discard)
	s, err := fareCoz(fs, []string{"pc", "surukle", "960", "360", "--hedef", "0,719", "--goruntu", goruntu})
	if err != nil {
		t.Fatal(err)
	}
	// x = -1920 + floor((960+0.5)*2) = 1, y = floor((360+0.5)*2) = 721; hedef (-1919, 1439)
	if *s.arg.X != 1 || *s.arg.Y != 721 || *s.arg.HedefX != -1919 || *s.arg.HedefY != 1439 {
		t.Fatalf("çevrim: (%d,%d) → (%d,%d)", *s.arg.X, *s.arg.Y, *s.arg.HedefX, *s.arg.HedefY)
	}
	fs, _ = girdiBayraklari("fare", io.Discard)
	if _, err := fareCoz(fs, []string{"pc", "tikla", "1", "1", "--goruntu", filepath.Join(d, "yok.png")}); kodu(err) != CikisDosyaYok {
		t.Fatalf("üst verisiz görüntü: %v", err)
	}
}

func TestEkranCoz(t *testing.T) {
	fs, _ := girdiBayraklari("ekran", io.Discard)
	s, err := ekranCoz(fs, []string{"Ana PC", "--monitor", "2", "--olcek", "0.5", "--jpeg", "--kalite", "70", "-o", "/tmp/x/", "--imlec"})
	if err != nil || s.arg.Alan != protokol.AlanMonitor || s.arg.Monitor != 2 || s.arg.Olcek != 0.5 || s.arg.Bicim != protokol.BicimJPEG || s.arg.Kalite != 70 || !s.arg.Imlec {
		t.Fatalf("monitör: %+v %v", s, err)
	}
	if !filepath.IsAbs(s.cikti) || !strings.HasSuffix(s.cikti, string(filepath.Separator)) {
		t.Fatalf("klasör çıktısı mutlak ve ayıraçla bitmeli: %q", s.cikti)
	}
	fs, _ = girdiBayraklari("ekran", io.Discard)
	s, err = ekranCoz(fs, []string{"pc", "--bolge", "-100,-50,640,480", "-o", "ekran.png"})
	if err != nil || *s.arg.Bolge != (protokol.Dikdortgen{Sol: -100, Ust: -50, Genislik: 640, Yukseklik: 480}) || filepath.Base(s.cikti) != "ekran.png" || !filepath.IsAbs(s.cikti) {
		t.Fatalf("bölge: %+v %v", s, err)
	}
	fs, _ = girdiBayraklari("ekran", io.Discard)
	if s, err = ekranCoz(fs, []string{"pc", "--pencere"}); err != nil || s.arg.Alan != protokol.AlanPencere || !strings.HasSuffix(s.cikti, string(filepath.Separator)) {
		t.Fatalf("pencere, varsayılan çıktı klasörü: %+v %v", s, err)
	}
	for _, a := range [][]string{{}, {"pc", "--monitor", "1", "--pencere"}, {"pc", "--olcek", "1.5"}, {"pc", "--bolge", "1,2,3"}, {"pc", "--bolge", "0,0,0,10"}, {"pc", "--kalite", "50"}, {"a", "b"}} {
		fs, _ := girdiBayraklari("ekran", io.Discard)
		if _, err := ekranCoz(fs, a); kodu(err) != CikisKullanim {
			t.Errorf("%q: %v", a, err)
		}
	}
}

func TestPencereCoz(t *testing.T) {
	fs, _ := girdiBayraklari("pencere", io.Discard)
	ajan, a, err := pencereCoz(fs, []string{"pc", "tasi", "--surec", "notepad", "--x", "-1900", "--y", "10", "--genislik", "800"})
	if err != nil || ajan != "pc" || a.Islem != protokol.PencereTasi || a.Surec != "notepad" || *a.X != -1900 || *a.Y != 10 || a.Genislik != 800 {
		t.Fatalf("taşı: %+v %v", a, err)
	}
	for _, x := range [][]string{{"pc"}, {"pc", "ucur"}, {"pc", "tasi", "--x", "1"}, {"pc", "boyut", "--genislik", "5"}, {"pc", "monitor"}, {"pc", "tasi", "--x", "a", "--y", "1"}} {
		fs, _ := girdiBayraklari("pencere", io.Discard)
		if _, _, err := pencereCoz(fs, x); kodu(err) != CikisKullanim {
			t.Errorf("%q: %v", x, err)
		}
	}
}

func TestKlavyeCoz(t *testing.T) {
	fs, _ := girdiBayraklari("klavye", io.Discard)
	ajan, a, err := klavyeCoz(fs, []string{"Ana PC", "yaz", "--gecikme", "20ms", "--", "Merhaba", "dünya", "--x"}, strings.NewReader(""))
	if err != nil || ajan != "Ana PC" || a.Islem != protokol.KlavyeYaz || a.Metin != "Merhaba dünya --x" || a.GecikmeMs != 20 {
		t.Fatalf("yaz: %+v %v", a, err)
	}
	fs, _ = girdiBayraklari("klavye", io.Discard)
	_, a, err = klavyeCoz(fs, []string{"pc", "yaz", "-"}, strings.NewReader("Şifre: İıĞğ 😀\n"))
	if err != nil || a.Metin != "Şifre: İıĞğ 😀" {
		t.Fatalf("standart girdi: %q %v", a.Metin, err)
	}
	fs, _ = girdiBayraklari("klavye", io.Discard)
	_, a, err = klavyeCoz(fs, []string{"pc", "tus", "ctrl+shift+esc", "--tekrar", "2"}, nil)
	if err != nil || strings.Join(a.Tuslar, " ") != "ctrl+shift+esc" || a.Tekrar != 2 {
		t.Fatalf("tuş: %+v %v", a, err)
	}
	fs, _ = girdiBayraklari("klavye", io.Discard)
	if _, a, err = klavyeCoz(fs, []string{"pc", "tus", "win", "shift", "left"}, nil); err != nil || len(a.Tuslar) != 3 {
		t.Fatalf("ayrık tuşlar: %+v %v", a, err)
	}
	for _, x := range [][]string{{"pc", "yaz"}, {"pc", "bas", "x"}, {"pc", "yaz", "--gecikme", "1s", "--", "x"}} {
		fs, _ := girdiBayraklari("klavye", io.Discard)
		if _, _, err := klavyeCoz(fs, x, strings.NewReader("")); kodu(err) != CikisKullanim {
			t.Errorf("%q: %v", x, err)
		}
	}
	fs, _ = girdiBayraklari("klavye", io.Discard)
	if _, _, err := klavyeCoz(fs, []string{"pc", "yaz", "-"}, strings.NewReader(strings.Repeat("x", enCokStdin+1))); kodu(err) != CikisKullanim {
		t.Errorf("uzun standart girdi: %v", err)
	}
}

func TestKisayolCoz(t *testing.T) {
	fs, _ := girdiBayraklari("kisayol", io.Discard)
	ajan, a, liste, err := kisayolCoz(fs, []string{"pc", "ses_ayarla", "30"}, nil)
	if err != nil || liste || ajan != "pc" || a.Ad != protokol.KisayolSesAyarla || *a.Deger != 30 {
		t.Fatalf("ses_ayarla: %+v %v", a, err)
	}
	fs, _ = girdiBayraklari("kisayol", io.Discard)
	if _, a, _, err = kisayolCoz(fs, []string{"pc", "ses_sessiz", "--sessiz=false"}, nil); err != nil || a.Sessiz == nil || *a.Sessiz {
		t.Fatalf("sessiz: %+v %v", a, err)
	}
	fs, _ = girdiBayraklari("kisayol", io.Discard)
	if _, a, _, err = kisayolCoz(fs, []string{"pc", "pano_yaz", "--metin", "-"}, strings.NewReader("gizli")); err != nil || a.Metin != "gizli" {
		t.Fatalf("pano: %+v %v", a, err)
	}
	fs, _ = girdiBayraklari("kisayol", io.Discard)
	if _, _, liste, err = kisayolCoz(fs, []string{"--liste"}, nil); err != nil || !liste {
		t.Fatalf("liste: %v", err)
	}
	for _, x := range [][]string{{"pc"}, {"pc", "ucak_modu"}, {"pc", "ses_ayarla"}, {"pc", "uygulama_ac"}, {"pc", "pano_yaz"}, {"pc", "ses_ac", "on"}, {"pc", "ses_sessiz", "--sessiz", "belki"}} {
		fs, _ := girdiBayraklari("kisayol", io.Discard)
		if _, _, _, err := kisayolCoz(fs, x, strings.NewReader("")); kodu(err) != CikisKullanim {
			t.Errorf("%q: %v", x, err)
		}
	}
}

// 0.7.11: adres_ac yalniz http/https adres alir, arguman almaz.
func TestKisayolAdresAc(t *testing.T) {
	fs, _ := girdiBayraklari("kisayol", io.Discard)
	ajan, a, _, err := kisayolCoz(fs, []string{"Ana PC", "adres_ac", "--hedef", "https://www.ornek.com/a?b=1"}, nil)
	if err != nil || ajan != "Ana PC" || a.Ad != protokol.KisayolAdresAc || a.Hedef != "https://www.ornek.com/a?b=1" {
		t.Fatalf("adres_ac: %+v %v", a, err)
	}
	for _, x := range [][]string{
		{"pc", "adres_ac"}, {"pc", "adres_ac", "--hedef", "notepad"}, {"pc", "adres_ac", "--hedef", "file:///C:/x.exe"},
		{"pc", "adres_ac", "--hedef", "javascript:alert(1)"}, {"pc", "adres_ac", "--hedef", "https://x.com/", "--hedef-arg", "-a"},
		{"pc", "adres_ac", "--hedef", "https://x.com/", "5"}, {"pc", "adres_ac", "--hedef", "https://a b.com/"},
	} {
		fs, _ := girdiBayraklari("kisayol", io.Discard)
		if _, _, _, err := kisayolCoz(fs, x, strings.NewReader("")); kodu(err) != CikisKullanim {
			t.Errorf("%q: %v", x, err)
		}
	}
}

// 0.7.11: yerel anahtar yalniz geri dongu merkezine gider.
func TestMerkezGeriDongu(t *testing.T) {
	for _, s := range []string{"http://127.0.0.1:8085", "http://127.1.2.3:9", "http://localhost:8085", "https://LOCALHOST", "http://[::1]:8085"} {
		if !geriDongu(s) {
			t.Errorf("%s geri döngü sayılmalı", s)
		}
	}
	for _, s := range []string{"https://kotu.example", "http://192.168.1.10:8085", "http://127.0.0.1.kotu.example", "http://kul:p@127.0.0.1:8085",
		"ftp://127.0.0.1", "http://0.0.0.0:8085", "http://[::ffff:8.8.8.8]", "//127.0.0.1"} {
		if geriDongu(s) {
			t.Errorf("%s geri döngü sayılmamalı", s)
		}
	}
	dizin := t.TempDir()
	var cikti, hata strings.Builder
	if kod := Calistir([]string{"liste", "--merkez", "https://kotu.example", "--veri", dizin}, &cikti, &hata); kod != CikisKullanim ||
		!strings.Contains(hata.String(), "bu cihazda olmalı") {
		t.Fatalf("uzak merkez: %d %s", kod, hata.String())
	}
}

func TestAsama9CikisKodlari(t *testing.T) {
	bek := map[string]int{
		protokol.HataOturumKilitli: CikisOturumKilitli, protokol.HataYukseltilmis: CikisYukseltilmis,
		protokol.HataKullaniciEtkin: CikisKullaniciEtkin, protokol.HataPencereYok: CikisPencereYok, protokol.HataMonitorYok: CikisPencereYok,
		protokol.HataCokPencere: CikisCokPencere, protokol.HataYasakKisayol: CikisYasakKisayol, protokol.HataGoruntuBuyuk: CikisGoruntuBuyuk,
		protokol.HataSinirAsildi: CikisSinirAsildi, protokol.HataOdakDegisti: CikisOdakDegisti, protokol.HataDegisticiBasili: CikisDegistirici,
		protokol.HataGirdiMesgul: CikisMesgul, protokol.HataDesteklenmiyor: CikisDesteklenmiyor, protokol.HataZamanAsimi: CikisZamanAsimi,
		protokol.HataOturumYok: CikisOturumYok, protokol.HataKorunanPencere: CikisKorunanPencere,
	}
	for h, k := range bek {
		if _, err := girdiSonu(&protokol.Bitti{Kod: -1, Hata: h}); kodu(err) != k {
			t.Errorf("%s → %v, beklenen %d", h, err, k)
		}
	}
	if k, err := girdiSonu(&protokol.Bitti{}); k != 0 || err != nil {
		t.Errorf("başarı: %d %v", k, err)
	}
	if h := apiHatasi(409, &protokol.HataYaniti{Hata: protokol.HataYetenekYok}); h.kod != CikisDesteklenmiyor || !strings.Contains(h.ileti, "yeteneği") {
		t.Errorf("yetenek_yok: %+v", h)
	}
}

func TestKaynakVarsayilan(t *testing.T) {
	t.Setenv("MAESTRO_KAYNAK", "maestro:sohbet-42")
	if k := kaynakVarsayilan(); k != "maestro:sohbet-42" {
		t.Fatalf("ortam: %q", k)
	}
	t.Setenv("MAESTRO_KAYNAK", "")
	if k := kaynakVarsayilan(); !strings.HasPrefix(k, "maestro-ajan:") {
		t.Fatalf("varsayılan: %q", k)
	}
}

// Yerel anahtar basligi yonlendirmeyle baska yere tasinmaz (Go, Authorization
// disindaki basliklari yonlendirmede silmez).
func TestYerelAnahtarYonlendirilmez(t *testing.T) {
	dizin := t.TempDir()
	m, err := merkez.Yeni(merkez.Ayar{VeriDizini: dizin, Gunluk: log.New(io.Discard, "", 0)}) // yerel-anahtar dosyasini yazar
	if err != nil {
		t.Fatal(err)
	}
	m.Kapat()
	var gelen atomic.Int32
	hedef := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { gelen.Add(1); fmt.Fprint(w, "[]") }))
	defer hedef.Close()
	s := httptest.NewServer(http.RedirectHandler(hedef.URL, http.StatusFound))
	defer s.Close()
	var cikti, hata strings.Builder
	if kod := Calistir([]string{"liste", "--merkez", s.URL, "--veri", dizin}, &cikti, &hata); kod != CikisMerkezYok || gelen.Load() != 0 {
		t.Fatalf("yonlendirme izlenmemeli: %d, %d istek, %s", kod, gelen.Load(), hata.String())
	}
}
