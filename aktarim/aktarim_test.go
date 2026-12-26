package aktarim

import (
	"bytes"
	"context"
	"crypto/sha256"
	"encoding/hex"
	"errors"
	"fmt"
	"io"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"testing"
	"time"
	"unicode/utf8"
)

func TestAdTemizle(t *testing.T) {
	denemeler := map[string]string{
		"Rapor Ağustos.pdf":               "Rapor Ağustos.pdf",
		"ışık ĞÜŞÖÇİ.docx":                "ışık ĞÜŞÖÇİ.docx",
		`C:\Users\deniz\Desktop\a.txt`:    "C__Users_deniz_Desktop_a.txt",
		"../../etc/passwd":                ".._.._etc_passwd",
		"a<b>c:d\"e|f?g*h.txt":            "a_b_c_d_e_f_g_h.txt",
		"satır\nsonu\t\x00.txt":           "satır sonu .txt",
		"  çok   boşluk  .txt  ":          "çok boşluk .txt",
		"son nokta...":                    "son nokta",
		"":                                "dosya",
		"...":                             "dosya",
		"CON":                             "_CON",
		"nul.txt":                         "_nul.txt",
		"yön\u202Etersi.exe":              "yöntersi.exe",
		strings.Repeat("ğ", 200) + ".pdf": strings.Repeat("ğ", 116) + ".pdf",
	}
	for girdi, beklenen := range denemeler {
		got := AdTemizle(girdi)
		if got != beklenen {
			t.Errorf("AdTemizle(%q) = %q, beklenen %q", girdi, got, beklenen)
		}
		if !utf8.ValidString(got) || strings.ContainsAny(got, `/\`) {
			t.Errorf("AdTemizle(%q) guvensiz: %q", girdi, got)
		}
	}
	if got := AdTemizle(string([]byte{'a', 0xff, 'b'})); got != "a_b" {
		t.Errorf("gecersiz UTF-8: %q", got)
	}
}

func TestYolTabani(t *testing.T) {
	for girdi, beklenen := range map[string]string{
		`C:\Users\deniz\rapor.pdf`: "rapor.pdf",
		"/home/deniz/rapor.pdf":    "rapor.pdf",
		"rapor.pdf":                "rapor.pdf",
		`C:\klasor\`:               "klasor",
		"":                         "",
	} {
		if got := YolTabani(girdi); got != beklenen {
			t.Errorf("YolTabani(%q) = %q, beklenen %q", girdi, got, beklenen)
		}
	}
}

func TestBosAdBul(t *testing.T) {
	dolu := map[string]bool{}
	varMi := func(yol string) bool { return dolu[filepath.Base(yol)] }
	if got := BosAdBul("d", "rapor.pdf", varMi); got != "rapor.pdf" {
		t.Fatalf("bos klasorde ad degismemeli: %q", got)
	}
	dolu["rapor.pdf"] = true
	if got := BosAdBul("d", "rapor.pdf", varMi); got != "rapor (2).pdf" {
		t.Fatalf("ilk cakisma: %q", got)
	}
	dolu["rapor (2).pdf"] = true
	if got := BosAdBul("d", "rapor.pdf", varMi); got != "rapor (3).pdf" {
		t.Fatalf("ikinci cakisma: %q", got)
	}
	dolu["arsiv.tar.gz"], dolu[".bashrc"], dolu["uzantisiz"] = true, true, true
	for ad, beklenen := range map[string]string{"arsiv.tar.gz": "arsiv.tar (2).gz", ".bashrc": ".bashrc (2)", "uzantisiz": "uzantisiz (2)"} {
		if got := BosAdBul("d", ad, varMi); got != beklenen {
			t.Errorf("%q: %q, beklenen %q", ad, got, beklenen)
		}
	}
}

func TestIlerlemeSaniyedeBir(t *testing.T) {
	simdi := time.Date(2026, 1, 1, 0, 0, 0, 0, time.UTC)
	var satirlar []string
	il := YeniIlerlemeSaatli("yukleme", 30_408_704, func(s string) { satirlar = append(satirlar, s) }, func() time.Time { return simdi })
	for i := int64(1); i <= 20; i++ {
		simdi = simdi.Add(100 * time.Millisecond) // 2 saniyede 20 bildirim
		il.Ayarla(i * 640_000)
	}
	if len(satirlar) != 2 {
		t.Fatalf("2 saniyede en cok 2 satir beklenirdi: %q", satirlar)
	}
	il.Bitir()
	il.Bitir()
	if len(satirlar) != 3 || satirlar[2] != "[yukleme] %42 12.2/29.0 MB\n" {
		t.Fatalf("son satir yanlis: %q", satirlar)
	}
	if got := Bicimle("indirme", 512, 2048); got != "[indirme] %25 0.5/2.0 KB\n" {
		t.Errorf("KB: %q", got)
	}
	if got := Bicimle("indirme", 10, 100); got != "[indirme] %10 10/100 B\n" {
		t.Errorf("B: %q", got)
	}
	if got := Bicimle("indirme", 3<<20, 0); got != "[indirme] 3.0 MB\n" {
		t.Errorf("toplam bilinmiyor: %q", got)
	}
	var bos *Ilerleme
	bos.Ayarla(1) // nil guvenli
	bos.Bitir()
}

// sahteDepo, yalniz PUT ve GET bilen kucuk sunucudur; istenen sayida istegi
// 500 ya da 403 ile reddeder.
type sahteDepo struct {
	mu       sync.Mutex
	nesneler map[string][]byte
	ret500   int
	ret403   map[string]bool
	putSayi  int
}

func (s *sahteDepo) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	s.mu.Lock()
	defer s.mu.Unlock()
	switch r.Method {
	case http.MethodPut:
		veri, _ := io.ReadAll(r.Body)
		if s.ret500 > 0 {
			s.ret500--
			http.Error(w, "gecici", 500)
			return
		}
		if s.ret403[r.URL.String()] {
			w.WriteHeader(403)
			fmt.Fprint(w, "<Error><Code>AccessDenied</Code><Message>Request has expired</Message></Error>")
			return
		}
		s.putSayi++
		s.nesneler[r.URL.String()] = veri
		t := sha256.Sum256(veri)
		w.Header().Set("ETag", `"`+hex.EncodeToString(t[:8])+`"`)
	case http.MethodGet:
		veri, ok := s.nesneler[r.URL.Path]
		if !ok {
			w.WriteHeader(404)
			fmt.Fprint(w, "<Error><Code>NoSuchKey</Code><Message>yok</Message></Error>")
			return
		}
		w.Header().Set("Content-Length", fmt.Sprint(len(veri)))
		w.Write(veri)
	}
}

func depoKur(t *testing.T) (*sahteDepo, *httptest.Server) {
	t.Helper()
	eski := beklemeTabani
	beklemeTabani = time.Millisecond
	t.Cleanup(func() { beklemeTabani = eski })
	d := &sahteDepo{nesneler: map[string][]byte{}, ret403: map[string]bool{}}
	s := httptest.NewServer(d)
	t.Cleanup(s.Close)
	return d, s
}

func ozetHex(b []byte) string {
	t := sha256.Sum256(b)
	return hex.EncodeToString(t[:])
}

func TestTekYukleYenidenDener(t *testing.T) {
	d, s := depoKur(t)
	veri := bytes.Repeat([]byte("ab"), 5000)
	d.ret500 = 2
	ozet, err := TekYukle(context.Background(), nil, s.URL+"/n", map[string]string{"Content-Type": "application/pdf"}, bytes.NewReader(veri), int64(len(veri)), nil)
	if err != nil || ozet != ozetHex(veri) {
		t.Fatalf("iki 500'den sonra basarmali: %v %s", err, ozet)
	}
	if !bytes.Equal(d.nesneler["/n"], veri) || d.putSayi != 1 {
		t.Fatalf("nesne yanlis: %d bayt, put %d", len(d.nesneler["/n"]), d.putSayi)
	}
	d.ret500 = 5
	if _, err := TekYukle(context.Background(), nil, s.URL+"/n2", nil, bytes.NewReader(veri), int64(len(veri)), nil); err == nil {
		t.Fatal("3 denemede basarisiz olmali")
	}
	d.ret403["/n3"] = true
	_, err = TekYukle(context.Background(), nil, s.URL+"/n3", nil, bytes.NewReader(veri), int64(len(veri)), nil)
	if !errors.Is(err, ErrSureDoldu) || !strings.Contains(err.Error(), "Request has expired") {
		t.Fatalf("403 ErrSureDoldu olmali: %v", err)
	}
	// Bos dosya da yuklenir.
	if ozet, err := TekYukle(context.Background(), nil, s.URL+"/bos", nil, bytes.NewReader(nil), 0, nil); err != nil || ozet != ozetHex(nil) {
		t.Fatalf("bos dosya: %v %s", err, ozet)
	}
}

func TestParcaliYukleAtlananParcalarlaOzet(t *testing.T) {
	d, s := depoKur(t)
	veri := make([]byte, 1000)
	for i := range veri {
		veri[i] = byte(i * 7)
	}
	adres := func(no int) string { return fmt.Sprintf("%s/p?no=%d", s.URL, no) }
	// 1. tur: 3. parca reddedilir (suresi dolmus adres).
	d.ret403[fmt.Sprintf("/p?no=%d", 3)] = true
	_, etiketler, err := ParcaliYukle(context.Background(), nil, bytes.NewReader(veri), 1000, 300, func(no int) (string, bool) { return adres(no), true }, nil)
	if !errors.Is(err, ErrSureDoldu) || len(etiketler) != 2 || etiketler[0].No != 1 || etiketler[1].No != 2 {
		t.Fatalf("3. parcada durmali, 2 etiket donmeli: %v %v", etiketler, err)
	}
	// 2. tur: yalniz 3 ve 4 yuklenir; ozet yine butun dosyanindir.
	delete(d.ret403, "/p?no=3")
	d.ret500 = 1 // bir de gecici hata: ozet geri alinip yeniden denenmeli
	ozet, etiketler2, err := ParcaliYukle(context.Background(), nil, bytes.NewReader(veri), 1000, 300, func(no int) (string, bool) { return adres(no), no >= 3 }, nil)
	if err != nil || ozet != ozetHex(veri) || len(etiketler2) != 2 || etiketler2[0].No != 3 || etiketler2[1].No != 4 {
		t.Fatalf("ikinci tur: %v %v %s", etiketler2, err, ozet)
	}
	var birlesik []byte
	for no := 1; no <= 4; no++ {
		birlesik = append(birlesik, d.nesneler[fmt.Sprintf("/p?no=%d", no)]...)
	}
	if !bytes.Equal(birlesik, veri) {
		t.Fatalf("parcalar birlesince dosya cikmali: %d bayt", len(birlesik))
	}
	if n := len(d.nesneler["/p?no=4"]); n != 100 {
		t.Fatalf("son parca 100 bayt olmali: %d", n)
	}
	if ParcaSayisi(1000, 300) != 4 || ParcaSayisi(0, 300) != 1 || ParcaSayisi(900, 300) != 3 || ParcaSayisi(5, 0) != 0 {
		t.Fatal("ParcaSayisi yanlis")
	}
}

func TestDosyayaIndir(t *testing.T) {
	d, s := depoKur(t)
	veri := []byte("indirilecek içerik ğüşı")
	d.nesneler["/n"] = veri
	dizin := t.TempDir()
	var satirlar []string
	il := YeniIlerleme("indirme", 0, func(s string) { satirlar = append(satirlar, s) })
	yol, n, ozet, err := DosyayaIndir(context.Background(), nil, s.URL+"/n", dizin, "rapor.pdf", false, strings.ToUpper(ozetHex(veri)), il)
	if err != nil || n != int64(len(veri)) || ozet != ozetHex(veri) || yol != filepath.Join(dizin, "rapor.pdf") {
		t.Fatalf("indirme: %v %d %s %s", err, n, ozet, yol)
	}
	if len(satirlar) == 0 || !strings.Contains(satirlar[len(satirlar)-1], "%100") {
		t.Fatalf("son ilerleme satiri %%100 olmali: %q", satirlar)
	}
	// Cakisma: "rapor (2).pdf".
	yol2, _, _, err := DosyayaIndir(context.Background(), nil, s.URL+"/n", dizin, "rapor.pdf", false, "", nil)
	if err != nil || filepath.Base(yol2) != "rapor (2).pdf" {
		t.Fatalf("cakisma: %v %s", err, yol2)
	}
	// Ustune yazma: ad degismez, icerik yenilenir.
	os.WriteFile(filepath.Join(dizin, "rapor.pdf"), []byte("eski"), 0o600)
	yol3, _, _, err := DosyayaIndir(context.Background(), nil, s.URL+"/n", dizin, "rapor.pdf", true, "", nil)
	if got, _ := os.ReadFile(yol3); err != nil || filepath.Base(yol3) != "rapor.pdf" || !bytes.Equal(got, veri) {
		t.Fatalf("ustune yazma: %v %s %q", err, yol3, got)
	}
	// Ozet tutmazsa: hata, hedef ve gecici dosya kalmaz.
	_, _, _, err = DosyayaIndir(context.Background(), nil, s.URL+"/n", dizin, "yanlis.pdf", false, strings.Repeat("0", 64), nil)
	if !errors.Is(err, ErrOzetUyusmuyor) {
		t.Fatalf("ozet uyusmamali: %v", err)
	}
	girdiler, _ := os.ReadDir(dizin)
	for _, g := range girdiler {
		if g.Name() == "yanlis.pdf" || strings.HasSuffix(g.Name(), ".indiriliyor") {
			t.Fatalf("yarim dosya kaldi: %s", g.Name())
		}
	}
	if len(girdiler) != 2 {
		t.Fatalf("klasorde yalniz iki dosya olmali: %v", girdiler)
	}
	// Olmayan nesne ErrNesneYok.
	if _, _, _, err := DosyayaIndir(context.Background(), nil, s.URL+"/yok", dizin, "x", false, "", nil); !errors.Is(err, ErrNesneYok) {
		t.Fatalf("404 ErrNesneYok olmali: %v", err)
	}
	// Yazilamayan klasor YazmaHatasi.
	engel := filepath.Join(dizin, "rapor.pdf", "alt")
	var yh *YazmaHatasi
	if _, _, _, err := DosyayaIndir(context.Background(), nil, s.URL+"/n", engel, "x", false, "", nil); !errors.As(err, &yh) {
		t.Fatalf("yazilamayan klasor YazmaHatasi vermeli: %v", err)
	}
}
