package masadenet

import (
	"context"
	"encoding/json"
	"fmt"
	"log"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"testing"

	"github.com/ubden/maestro/protokol"
)

// Asama 7.5 duzeltmesi: merkezden gelen masa sayfasi yolda (Cloudflare
// Rocket Loader) degistirilmisse pencere gosterilmez ya da kapanir ve
// bildirilir; masa gunlugu kalici ve sinirlidir.

type kilitliTampon struct {
	mu sync.Mutex
	b  strings.Builder
}

func (k *kilitliTampon) Write(p []byte) (int, error) {
	k.mu.Lock()
	defer k.mu.Unlock()
	return k.b.Write(p)
}

func (k *kilitliTampon) String() string {
	k.mu.Lock()
	defer k.mu.Unlock()
	return k.b.String()
}

func TestDenetleyiciSayfaDegisti(t *testing.T) {
	var giris struct {
		mu  sync.Mutex
		err error
	}
	gunluk := &kilitliTampon{}
	d, dn := baslatSahte(t, func(_ *sahteDunya, a *Ayar) {
		a.Gunluk = log.New(gunluk, "", 0)
		a.GirisDenetle = func(context.Context) (string, error) {
			giris.mu.Lock()
			defer giris.mu.Unlock()
			return "900 bayt, merkez özet yollamadı", giris.err
		}
	})
	dn.ServisDurumu(ServisBilgisi{Bagli: true, MerkezBagli: true, Ajan: "aj_000000000001"})
	kipBekle(t, dn, protokol.MasaDurumDinliyor)

	// On denetim: sayfa girisi yolda degismis → pencere gosterilmez, bildirim.
	giris.mu.Lock()
	giris.err = fmt.Errorf("%w (HTML'de değişiklik izi \"/cdn-cgi/\")", ErrSayfaDegisti)
	giris.mu.Unlock()
	dn.Alkis()
	kosulBekle(t, "bildirim", func() bool {
		return d.oku(func(d *sahteDunya) bool {
			return len(d.bildirim) == 1 && strings.Contains(d.bildirim[0], "yolda değiştirildi")
		})
	})
	kipBekle(t, dn, protokol.MasaDurumDinliyor)
	if !d.oku(func(d *sahteDunya) bool { return d.goster == 0 && d.pencereAcik == 0 && d.dinleyiciAcik == 1 }) {
		t.Fatal("degismis sayfada pencere gosterilmemeli; dinleme surmeli")
	}
	if g := gunluk.String(); !strings.Contains(g, "ön denetim: masa sayfası yolda değiştirilmiş") || !strings.Contains(g, "/cdn-cgi/") {
		t.Fatalf("gunluk: %s", g)
	}

	// Giris temiz, pencere acilir; sonra vekil degisiklik gorur → kapanir.
	giris.mu.Lock()
	giris.err = nil
	giris.mu.Unlock()
	dn.Alkis()
	kosulBekle(t, "pencere gosterilmeli", func() bool { return d.oku(func(d *sahteDunya) bool { return d.goster == 1 }) })
	if g := gunluk.String(); !strings.Contains(g, "ön denetim: sayfa girişi yolda değişmemiş (") || !strings.Contains(g, "900 bayt") {
		t.Fatalf("temiz on denetim gunlukte: %s", g)
	}
	dn.SayfaDegisti("/konsol.js: gövde özeti uymuyor")
	kosulBekle(t, "kapanmali", func() bool { return d.oku(func(d *sahteDunya) bool { return d.pencereAcik == 0 }) })
	kipBekle(t, dn, protokol.MasaDurumDinliyor)
	g := gunluk.String()
	for _, b := range []string{"sayfa yolda değiştirilmiş: /konsol.js", "pencere kapanıyor (sayfa_degismis)", "durum: pencere", "durum: dinliyor"} {
		if !strings.Contains(g, b) {
			t.Errorf("gunlukte %q yok:\n%s", b, g)
		}
	}
}

func TestDosyaGunluguSinirVeGizlilik(t *testing.T) {
	dir := t.TempDir()
	g, err := DosyaGunluguAc(filepath.Join(dir, "gunluk.txt"), 600)
	if err != nil {
		t.Fatal(err)
	}
	l := log.New(g, "", 0)
	l.Printf("masa: sayfa: ws: hata: wss://api.elevenlabs.io/v1/speech-to-text/realtime?model_id=x&token=sk_GIZLI123&a=1")
	for i := 0; i < 20; i++ {
		l.Printf("masa: satır %02d %s", i, strings.Repeat("x", 40))
	}
	if err := g.Kapat(); err != nil {
		t.Fatal(err)
	}
	yeni, err := os.ReadFile(filepath.Join(dir, "gunluk.txt"))
	if err != nil {
		t.Fatal(err)
	}
	eski, err := os.ReadFile(filepath.Join(dir, "gunluk.1.txt"))
	if err != nil {
		t.Fatalf("sinir asilinca gunluk.1.txt olmali: %v", err)
	}
	if len(yeni) > 600 || len(eski) > 600 {
		t.Fatalf("dosyalar sinirda kalmali: %d %d", len(yeni), len(eski))
	}
	hepsi := string(eski) + string(yeni)
	if strings.Contains(hepsi, "sk_GIZLI123") {
		t.Fatal("sorgudaki belirtec gizlenmeli")
	}
	if !strings.Contains(hepsi, "satır 19") || !strings.Contains(string(yeni), "\r\n") {
		t.Fatalf("son satir ve CRLF: %q", yeni)
	}
	for _, s := range strings.Split(strings.TrimSpace(string(yeni)), "\r\n") {
		if len(s) < 24 || s[4] != '-' || s[10] != ' ' || s[19] != '.' {
			t.Fatalf("satir saatle baslamali: %q", s)
		}
	}
	// Yeniden acilinca eklenir.
	g2, err := TaniGunlugu(dir)
	if err != nil {
		t.Fatal(err)
	}
	fmt.Fprintln(g2, "devam")
	_ = g2.Kapat()
	if b, _ := os.ReadFile(filepath.Join(dir, "gunluk.txt")); !strings.HasPrefix(string(b), string(yeni)) || !strings.Contains(string(b), "devam") {
		t.Fatalf("ekleme kipi: %q", b)
	}
}

func TestSayfaTanisi(t *testing.T) {
	onek := "Zx9_aBcDeFgHiJkLmNoPqRsTuVwXyZ01"
	veri, _ := json.Marshal(map[string]string{"tur": "kaynak", "ileti": "script yüklenemedi: http://127.0.0.1:5000/" + onek + "/konsol.js\nikinci satır"})
	s := SayfaTanisi(veri, onek)
	if strings.Contains(s, onek) || !strings.Contains(s, "/<önek>/konsol.js") || strings.ContainsAny(s, "\r\n") || !strings.HasPrefix(s, "kaynak: ") {
		t.Fatalf("SayfaTanisi: %q", s)
	}
	uzun, _ := json.Marshal(map[string]string{"tur": "hata", "ileti": strings.Repeat("ş", 400)})
	if s := SayfaTanisi(uzun, ""); len(s) > 324 || !strings.HasSuffix(s, "...") {
		t.Fatalf("uzun ileti kisaltilmali: %d", len(s))
	}
	if adresOneki("http://127.0.0.1:5000/"+onek+"/?masa=1") != onek || adresOneki("http://127.0.0.1:5000/kisa/") != "" {
		t.Fatal("adresOneki")
	}
	// Tani betigi sayfaya gidecek bicimde: tek ifade, gizli onek ve sorgu atilir.
	if !strings.Contains(TaniBetigi, "masa_tani") || !strings.Contains(TaniBetigi, "<önek>") || !strings.Contains(TaniBetigi, "securitypolicyviolation") {
		t.Fatal("TaniBetigi")
	}
}
