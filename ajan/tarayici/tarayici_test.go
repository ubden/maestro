package tarayici

import (
	"context"
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/ubden/maestro/protokol"
)

// sahteCli, playwright-cli'nin yerine gecer: cagrilari kaydeder, komuta gore yanit verir.
type sahteCli struct {
	mu       sync.Mutex
	cagri    [][]string
	betikler []string
	yanit    map[string]string // komut -> --json ciktisi
	hata     map[string]bool
	ortamlar []string
}

func (s *sahteCli) calistir(_ context.Context, dizin string, ortam []string, arg []string) ([]byte, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	s.cagri = append(s.cagri, arg)
	s.ortamlar = append(s.ortamlar, strings.Join(ortam, ","))
	komut := arg[2]
	if komut == "run-code" {
		y := strings.TrimPrefix(arg[3], "--filename=")
		ham, _ := os.ReadFile(y)
		s.betikler = append(s.betikler, string(ham))
	}
	if s.hata[komut] {
		return []byte(`{"isError":true,"error":"Error: ` + komut + ` olmadı"}`), errSahte
	}
	if y, var_ := s.yanit[komut]; var_ {
		return []byte(y), nil
	}
	return []byte(`{"result":"tamam"}`), nil
}

type sahteHata struct{}

func (sahteHata) Error() string { return "exit status 1" }

var errSahte = sahteHata{}

func (s *sahteCli) komutlar() []string {
	s.mu.Lock()
	defer s.mu.Unlock()
	var l []string
	for _, c := range s.cagri {
		l = append(l, c[0]+" "+c[2])
	}
	return l
}

func yonetici(t *testing.T, s *sahteCli, eklenti bool) (*Yonetici, *[]string) {
	t.Helper()
	var bildirimler []string
	var mu sync.Mutex
	y := Yeni(Ayar{
		Dizin:      t.TempDir(),
		Calistir:   s.calistir,
		EklentiVar: func() bool { return eklenti },
		Bildir: func(b, m string) {
			mu.Lock()
			bildirimler = append(bildirimler, b+": "+m)
			mu.Unlock()
		},
	})
	return y, &bildirimler
}

func yurut(y *Yonetici, a protokol.TarayiciArg) (int, string, *protokol.TarayiciSonuc) {
	ham, _ := json.Marshal(a)
	kod, hata, sonuc := y.Yurut(context.Background(), ham, func(string, string) {})
	s, _ := sonuc.(*protokol.TarayiciSonuc)
	return kod, hata, s
}

const kayitCiktisi = `{"result":"Recording stopped. Recorded actions:\n\n` + "```js" + `\nawait page.getByRole('link', { name: 'Learn more' }).click();\nawait page.getByRole('textbox', { name: 'Metin' }).fill('gizli değer');\n` + "```" + `"}`

func TestKayitBaslatBitir(t *testing.T) {
	s := &sahteCli{yanit: map[string]string{"recording-stop": kayitCiktisi}}
	y, bildirim := yonetici(t, s, true)
	kod, hata, son := yurut(y, protokol.TarayiciArg{Islem: protokol.TarayiciKayitBaslat, Ad: "google-guncelleme", SureSn: 120, Adres: "https://business.google.com/locations"})
	if kod != 0 || hata != "" || son.Durum != "kayitta" || son.KalanSn != 120 || son.Tarayici != protokol.TarayiciUzanti {
		t.Fatalf("baslat: %d %q %+v", kod, hata, son)
	}
	// Ikinci kayit reddedilir.
	if _, hata, _ := yurut(y, protokol.TarayiciArg{Islem: protokol.TarayiciKayitBaslat, Ad: "ikinci"}); hata != protokol.HataKayitSuruyor {
		t.Fatalf("ikinci kayit: %q", hata)
	}
	if _, _, d := yurut(y, protokol.TarayiciArg{Islem: protokol.TarayiciKayitDurum}); d.Durum != "kayitta" || d.Ad != "google-guncelleme" {
		t.Fatalf("durum: %+v", d)
	}
	kod, hata, son = yurut(y, protokol.TarayiciArg{Islem: protokol.TarayiciKayitBitir})
	if kod != 0 || hata != "" || son.Durum != "bitti" || son.Eylem != 3 || son.Neden != "bitir" {
		t.Fatalf("bitir: %d %q %+v", kod, hata, son)
	}
	ham, err := os.ReadFile(son.Dosya)
	if err != nil || !strings.Contains(string(ham), "getByRole('link'") || strings.Contains(string(ham), "```") ||
		!strings.HasPrefix(string(ham), `await page.goto("https://business.google.com/locations");`) {
		t.Fatalf("kayit dosyasi: %v %q", err, ham)
	}
	// Kod sonuca girmez (merkezin gorev kaydina).
	sj, _ := json.Marshal(son)
	if strings.Contains(string(sj), "gizli değer") {
		t.Fatal("kayit kodu sonuca girmemeli")
	}
	beklenen := []string{"-s=maestro-ogren detach", "-s=maestro-ogren close", "-s=maestro-ogren attach", "-s=maestro-ogren tab-new", "-s=maestro-ogren recording-start",
		"-s=maestro-ogren recording-stop", "-s=maestro-ogren detach"}
	if g := s.komutlar(); strings.Join(g, "|") != strings.Join(beklenen, "|") {
		t.Fatalf("komutlar:\n%v\nbeklenen:\n%v", g, beklenen)
	}
	if n := len(*bildirim); n != 2 {
		t.Fatalf("iki gorunur bildirim beklenirdi: %v", *bildirim)
	}
	if _, hata, _ := yurut(y, protokol.TarayiciArg{Islem: protokol.TarayiciKayitBitir}); hata != protokol.HataKayitYok {
		t.Fatalf("ikinci bitir: %q", hata)
	}
	// Suren kayit yokken iptal = temizlik: ham dosya (yazilan degerleri tasir) silinir.
	if _, hata, s := yurut(y, protokol.TarayiciArg{Islem: protokol.TarayiciKayitIptal}); hata != "" || s.Durum != "temizlendi" || s.Eylem != 1 {
		t.Fatalf("temizlik: %q %+v", hata, s)
	}
	if _, err := os.Stat(son.Dosya); !os.IsNotExist(err) {
		t.Fatalf("ham kayit silinmeli: %v", err)
	}
}

func TestEklentiYokVeAracYok(t *testing.T) {
	s := &sahteCli{}
	y, _ := yonetici(t, s, false)
	if _, hata, son := yurut(y, protokol.TarayiciArg{Islem: protokol.TarayiciKayitBaslat, Ad: "a"}); hata != protokol.HataEklentiYok || !strings.Contains(son.Hata, EklentiKimligi) {
		t.Fatalf("eklenti yok: %q %+v", hata, son)
	}
	// Ayri kipte eklenti gerekmez.
	if _, hata, _ := yurut(y, protokol.TarayiciArg{Islem: protokol.TarayiciKayitBaslat, Ad: "a", Tarayici: protokol.TarayiciAyri}); hata != "" {
		t.Fatalf("ayri: %q", hata)
	}
	y2 := Yeni(Ayar{Dizin: t.TempDir()})
	if _, hata, _ := yurut(y2, protokol.TarayiciArg{Islem: protokol.TarayiciKayitBaslat, Ad: "a"}); hata != protokol.HataAracYok {
		t.Fatalf("arac yok: %q", hata)
	}
}

func TestBaglanamazsaKayitBirakilir(t *testing.T) {
	s := &sahteCli{hata: map[string]bool{"attach": true}}
	y, _ := yonetici(t, s, true)
	if _, hata, son := yurut(y, protokol.TarayiciArg{Islem: protokol.TarayiciKayitBaslat, Ad: "a"}); hata != protokol.HataBaglanamadi || !strings.Contains(son.Hata, "olmadı") {
		t.Fatalf("baglanamadi: %q %+v", hata, son)
	}
	if _, _, d := yurut(y, protokol.TarayiciArg{Islem: protokol.TarayiciKayitDurum}); d.Durum != "yok" {
		t.Fatalf("kayit birakilmali: %+v", d)
	}
}

func TestSureDolunca(t *testing.T) {
	s := &sahteCli{yanit: map[string]string{"recording-stop": kayitCiktisi}}
	y, _ := yonetici(t, s, true)
	if _, hata, _ := yurut(y, protokol.TarayiciArg{Islem: protokol.TarayiciKayitBaslat, Ad: "kisa", SureSn: 30}); hata != "" {
		t.Fatal(hata)
	}
	y.mu.Lock()
	k := y.kayit
	y.mu.Unlock()
	y.sureDoldu(k) // sayaci beklemeden
	_, _, d := yurut(y, protokol.TarayiciArg{Islem: protokol.TarayiciKayitDurum})
	if d.Durum != "bitti" || d.Neden != "sure_doldu" {
		t.Fatalf("durum: %+v", d)
	}
	kod, hata, son := yurut(y, protokol.TarayiciArg{Islem: protokol.TarayiciKayitBitir})
	if kod != 0 || hata != "" || son.Neden != "sure_doldu" || son.Dosya == "" {
		t.Fatalf("bitir: %d %q %+v", kod, hata, son)
	}
}

func TestIptalDosyaYazmaz(t *testing.T) {
	s := &sahteCli{yanit: map[string]string{"recording-stop": kayitCiktisi}}
	y, _ := yonetici(t, s, true)
	yurut(y, protokol.TarayiciArg{Islem: protokol.TarayiciKayitBaslat, Ad: "a"})
	_, hata, son := yurut(y, protokol.TarayiciArg{Islem: protokol.TarayiciKayitIptal})
	if hata != "" || son.Durum != "iptal" || son.Dosya != "" {
		t.Fatalf("iptal: %q %+v", hata, son)
	}
	if l, _ := filepath.Glob(filepath.Join(y.ayar.Dizin, "kayitlar", "*")); len(l) != 0 {
		t.Fatalf("iptalde dosya kalmamali: %v", l)
	}
}

func TestTekrarParametreleriJSONIleGirer(t *testing.T) {
	s := &sahteCli{yanit: map[string]string{"run-code": `{"result":"\"KURU_TAMAM\""}`}}
	y, _ := yonetici(t, s, true)
	gorsel := filepath.Join(t.TempDir(), "gorsel.jpg")
	os.WriteFile(gorsel, []byte("jpg"), 0o600)
	kotu := "'); await page.goto('https://kotu.example'); ('"
	kod, hata, son := yurut(y, protokol.TarayiciArg{Islem: protokol.TarayiciTekrar, Betik: "await page.getByRole('textbox').fill(P.metin);\nif (P.kuru) return 'KURU_TAMAM';",
		Param: map[string]string{"metin": kotu}, Dosyalar: map[string]string{"gorsel": gorsel}, Kuru: true, Belirtec: "gizli-belirtec"})
	if kod != 0 || hata != "" || son.Durum != "kuru_tamam" || son.Deger != "KURU_TAMAM" {
		t.Fatalf("tekrar: %d %q %+v", kod, hata, son)
	}
	if len(s.betikler) != 1 {
		t.Fatal("betik yazilmadi")
	}
	// Belirtec yalniz alt surecin ortaminda; sonucta ve betikte yok.
	if !strings.Contains(strings.Join(s.ortamlar, "|"), "PLAYWRIGHT_MCP_EXTENSION_TOKEN=gizli-belirtec") {
		t.Fatalf("belirtec ortama girmeli: %v", s.ortamlar)
	}
	if sj, _ := json.Marshal(son); strings.Contains(string(sj)+s.betikler[0], "gizli-belirtec") {
		t.Fatal("belirtec sonuca ya da betige girmemeli")
	}
	if oz, _ := protokol.TarayiciOzeti(mustJSON(protokol.TarayiciArg{Islem: protokol.TarayiciTekrar, Betik: "x", Belirtec: "gizli-belirtec", Param: map[string]string{"metin": "gizli metin"}})); strings.Contains(oz, "gizli metin") || strings.Contains(oz, "gizli-belirtec") {
		t.Fatalf("kullanim ozeti: %s", oz)
	}
	b := s.betikler[0]
	if !strings.HasPrefix(b, "async page => {\n  const P = {") || !strings.Contains(b, `"kuru":true`) || !strings.Contains(b, "fill(P.metin)") {
		t.Fatalf("betik bicimi:\n%s", b)
	}
	// Deger JSON icinde kacisli: betige kod olarak karismaz.
	var p map[string]any
	satir := strings.TrimSuffix(strings.TrimPrefix(strings.Split(b, "\n")[1], "  const P = "), ";")
	if err := json.Unmarshal([]byte(satir), &p); err != nil || p["metin"] != kotu {
		t.Fatalf("P cozulemedi: %v %v", err, p)
	}
	if g, _ := p["gorsel"].(string); g == gorsel || filepath.Base(g) != "gorsel.jpg" {
		t.Fatalf("dosya calisma klasorune kopyalanmali: %v", g)
	}
	// Betik dosyasi (degerleri tasir) ve girdi kopyasi silinir.
	if l, _ := filepath.Glob(filepath.Join(y.ayar.Dizin, "tekrar", "*")); len(l) != 0 {
		t.Fatalf("betik dosyasi silinmeli: %v", l)
	}
	if l, _ := filepath.Glob(filepath.Join(y.ayar.Dizin, "girdi", "*")); len(l) != 0 {
		t.Fatalf("girdi silinmeli: %v", l)
	}
}

func mustJSON(v any) json.RawMessage { h, _ := json.Marshal(v); return h }

func TestTekrarBetikHatasi(t *testing.T) {
	s := &sahteCli{hata: map[string]bool{"run-code": true}}
	y, _ := yonetici(t, s, true)
	_, hata, son := yurut(y, protokol.TarayiciArg{Islem: protokol.TarayiciTekrar, Betik: "throw new Error('x')"})
	if hata != protokol.HataBetikHatasi || !strings.Contains(son.Hata, "olmadı") {
		t.Fatalf("%q %+v", hata, son)
	}
}

func TestKodAyikla(t *testing.T) {
	if k := KodAyikla("Recording stopped. Recorded actions:\n\n```js\nawait a();\nawait b();\n```"); k != "await a();\nawait b();\n" {
		t.Fatalf("%q", k)
	}
	if k := KodAyikla("bos"); k != "" {
		t.Fatalf("%q", k)
	}
}

func TestDenetim(t *testing.T) {
	for _, a := range []protokol.TarayiciArg{
		{Islem: protokol.TarayiciKayitBaslat, Ad: "Buyuk"},
		{Islem: protokol.TarayiciKayitBaslat, Ad: "a", SureSn: 5},
		{Islem: protokol.TarayiciTekrar},
		{Islem: protokol.TarayiciTekrar, Betik: "x", Param: map[string]string{"kuru": "1"}},
		{Islem: protokol.TarayiciKayitBaslat, Ad: "a", Adres: "javascript:alert(1)"},
		{Islem: "sil"},
	} {
		y := Yeni(Ayar{Dizin: t.TempDir()})
		if _, hata, _ := yurut(y, a); hata != protokol.HataGecersizArg {
			t.Errorf("%+v: %q", a, hata)
		}
	}
	_ = time.Second
}
