package masavekil

import (
	"bytes"
	"context"
	"errors"
	"log"
	"net/http"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/coder/websocket"

	"github.com/ubden/maestro/masatunel"
)

// Asama 7.5 duzeltmesi: Cloudflare Rocket Loader masa sayfasinin HTML'ini
// degistiriyordu (her <script>'in turu degisir, yukleyici /cdn-cgi/'den
// istenir); vekil kokeninde hicbir betik calismiyordu.

// temizSayfa, panelin masa sayfasinin ozudur.
const temizSayfa = `<!doctype html><html><head><script>if (/(^|&)masa=1(&|$)/.test(location.search.slice(1))) document.documentElement.dataset.masa = '1';</script></head>` +
	`<body><script type="module" src="konsol.js"></script></body></html>`

// rocketSayfa, Cloudflare Rocket Loader'in ayni sayfayi
// yeniden yazdigi bicimdir.
const rocketSayfa = `<!doctype html><html><head><script type="5d3c1e2f0a9b8c7d6e5f4a3b-text/javascript">if (/(^|&)masa=1(&|$)/.test(location.search.slice(1))) document.documentElement.dataset.masa = '1';</script></head>` +
	`<body><script type="5d3c1e2f0a9b8c7d6e5f4a3b-module" src="konsol.js"></script>` +
	`<script src="/cdn-cgi/scripts/7d0fa10a/cloudflare-static/rocket-loader.min.js" data-cf-settings="5d3c1e2f0a9b8c7d6e5f4a3b-|49" defer></script></body></html>`

func sabitYanit(tur, govde, ozet string) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", tur)
		w.Header().Set("Cache-Control", "no-store, no-transform")
		if ozet != "" {
			w.Header().Set(masatunel.GovdeOzetiBasligi, ozet)
		}
		_, _ = w.Write([]byte(govde))
	}
}

type donusumKaydi struct {
	mu sync.Mutex
	l  []string
}

func (d *donusumKaydi) ekle(n string) { d.mu.Lock(); d.l = append(d.l, n); d.mu.Unlock() }
func (d *donusumKaydi) liste() []string {
	d.mu.Lock()
	defer d.mu.Unlock()
	return append([]string(nil), d.l...)
}

type kilitliYazici struct {
	mu sync.Mutex
	b  bytes.Buffer
}

func (k *kilitliYazici) Write(p []byte) (int, error) {
	k.mu.Lock()
	defer k.mu.Unlock()
	return k.b.Write(p)
}

func (k *kilitliYazici) String() string {
	k.mu.Lock()
	defer k.mu.Unlock()
	return k.b.String()
}

func TestVekilGovdeButunlugu(t *testing.T) {
	m := yeniSahteMerkez(t)
	gunluk := &kilitliYazici{}
	kayit := &donusumKaydi{}
	v, _ := vekilKur(t, m, func(a *Ayar, _ *sahteKaynak) {
		a.Donusum = kayit.ekle
		a.Gunluk = log.New(gunluk, "", 0)
	})
	js := "export const x = 1;\n"
	m.mu.Lock()
	m.ozel = map[string]http.HandlerFunc{
		// Yeni merkez: ozet dogru.
		"/":          sabitYanit("text/html; charset=utf-8", temizSayfa, masatunel.OzetDegeri([]byte(temizSayfa))),
		"/konsol.js": sabitYanit("text/javascript; charset=utf-8", js, masatunel.OzetDegeri([]byte(js))),
		// Yeni merkez, ama yolda degismis (ozet temiz govdenin).
		"/degismis.html": sabitYanit("text/html; charset=utf-8", rocketSayfa, masatunel.OzetDegeri([]byte(temizSayfa))),
		"/degismis.js":   sabitYanit("application/javascript", js+"//x", masatunel.OzetDegeri([]byte(js))),
		// Eski merkez (ozetsiz): degismis HTML izinden yakalanir, temiz HTML gecer.
		"/eski.html":       sabitYanit("text/html", rocketSayfa, ""),
		"/eski-temiz.html": sabitYanit("text/html", temizSayfa, ""),
		// Ozetsiz JS ve ozetlenmeyen turler denetlenmez.
		"/eski.js":   sabitYanit("text/javascript", js, ""),
		"/veri.json": sabitYanit("application/json", `{"a":"/cdn-cgi/"}`, ""),
	}
	m.mu.Unlock()

	for yol, govde := range map[string]string{"": temizSayfa, "konsol.js": js, "eski-temiz.html": temizSayfa, "eski.js": js, "veri.json": `{"a":"/cdn-cgi/"}`} {
		y := iste(t, "GET", v.Adres()+yol, nil, "")
		if g := govdesi(t, y); y.StatusCode != 200 || g != govde {
			t.Errorf("%q: %d %q", yol, y.StatusCode, g)
		}
		if y.Header.Get(masatunel.GovdeOzetiBasligi) != "" {
			t.Errorf("%q: ozet basligi sayfaya gitmemeli", yol)
		}
	}
	if l := kayit.liste(); len(l) != 0 {
		t.Fatalf("temiz yanitlarda donusum bildirilmemeli: %v", l)
	}
	for _, yol := range []string{"degismis.html", "degismis.js", "eski.html"} {
		y := iste(t, "GET", v.Adres()+yol, nil, "")
		if g := govdesi(t, y); y.StatusCode != http.StatusBadGateway || strings.Contains(g, "rocket") {
			t.Errorf("%q: 502 beklenirdi (degismis govde sayfaya gitmemeli): %d %q", yol, y.StatusCode, g)
		}
	}
	l := kayit.liste()
	if len(l) != 3 || !strings.Contains(l[0], "özeti uymuyor") || !strings.Contains(l[2], "değişiklik izi") {
		t.Fatalf("donusum bildirimleri: %q", l)
	}
	for _, n := range l {
		if !strings.HasPrefix(n, "/") || strings.Contains(n, v.onek) {
			t.Fatalf("bildirimde onek olmamali: %q", n)
		}
	}

	// Degistirilmis sayfanin yukleyicisi: cerezle /cdn-cgi/ istegi merkeze
	// gitmez, bildirilir.
	cerez := cerezAl(t, iste(t, "GET", v.Adres(), nil, ""))
	onceki := m.sayi()
	y := iste(t, "GET", v.Koken()+"/cdn-cgi/scripts/7d0fa10a/cloudflare-static/rocket-loader.min.js", map[string]string{"Cookie": CerezAdi + "=" + cerez.Value}, "")
	if y.StatusCode != 404 || m.sayi() != onceki {
		t.Fatalf("/cdn-cgi/: %d (merkeze gitmemeli)", y.StatusCode)
	}
	if l := kayit.liste(); len(l) != 4 || !strings.Contains(l[3], "/cdn-cgi/") {
		t.Fatalf("/cdn-cgi/ bildirilmeli: %q", l)
	}
	g := gunluk.String()
	if !strings.Contains(g, "yolda değiştirilmiş") || !strings.Contains(g, "Rocket Loader") {
		t.Fatalf("gunluk: %s", g)
	}
	if strings.Contains(g, v.onek) || strings.Contains(g, cerez.Value) || strings.Contains(g, "bilet-") {
		t.Fatalf("gunlukte gizli deger olmamali: %s", g)
	}
}

func TestVekilHatalarGunluge(t *testing.T) {
	m := yeniSahteMerkez(t)
	gunluk := &kilitliYazici{}
	v, _ := vekilKur(t, m, func(a *Ayar, _ *sahteKaynak) { a.Gunluk = log.New(gunluk, "", 0) })
	if y := iste(t, "GET", v.Adres()+"yasak", nil, ""); y.StatusCode != 404 {
		t.Fatal(y.StatusCode)
	}
	// WebSocket el sikismasi merkezde reddedilir: durum gunlukte ve sayfada.
	m.mu.Lock()
	m.ozel = map[string]http.HandlerFunc{"/ws": func(w http.ResponseWriter, r *http.Request) { http.Error(w, "yok", http.StatusNotFound) }}
	m.mu.Unlock()
	ctx, iptal := context.WithTimeout(context.Background(), 5*time.Second)
	defer iptal()
	if c, y, err := websocket.Dial(ctx, "ws://"+v.host+"/"+v.onek+"/ws", nil); err == nil {
		c.CloseNow()
		t.Fatal("WebSocket acilmamali")
	} else if y == nil || y.StatusCode != 404 {
		t.Fatalf("sayfaya merkezin durumu gitmeli: %v %v", y, err)
	}
	g := gunluk.String()
	if !strings.Contains(g, "merkez 404 döndü (GET /yasak)") || !strings.Contains(g, "WebSocket merkeze açılamadı (/ws; merkez 404; sayfaya 404)") {
		t.Fatalf("gunluk: %s", g)
	}
	if strings.Contains(g, v.onek) || strings.Contains(g, "bilet-") {
		t.Fatalf("gunlukte gizli deger olmamali: %s", g)
	}
}

func TestGirisDenetle(t *testing.T) {
	m := yeniSahteMerkez(t)
	k := &sahteKaynak{m: m}
	b, err := k.al(context.Background(), "")
	if err != nil {
		t.Fatal(err)
	}
	ctx := context.Background()
	m.mu.Lock()
	m.ozel = map[string]http.HandlerFunc{"/": sabitYanit("text/html", temizSayfa, masatunel.OzetDegeri([]byte(temizSayfa)))}
	m.mu.Unlock()
	if g, err := GirisDenetle(ctx, nil, b); err != nil || !g.Ozetli || g.Bayt != len(temizSayfa) || !strings.Contains(g.CacheControl, "no-transform") {
		t.Fatalf("temiz sayfa: %v %+v", err, g)
	}
	ist := m.istekler()
	if son := ist[len(ist)-1]; son.hedef != "/pwa/ajan/masa/?masa=1" || son.baslik.Get("X-Maestro-Bilet") != b.Deger {
		t.Fatalf("giris istegi: %#v", son)
	}
	for _, h := range []http.HandlerFunc{
		sabitYanit("text/html", rocketSayfa, masatunel.OzetDegeri([]byte(temizSayfa))),
		sabitYanit("text/html", rocketSayfa, ""),
	} {
		m.mu.Lock()
		m.ozel["/"] = h
		m.mu.Unlock()
		var dh *DonusumHatasi
		if _, err := GirisDenetle(ctx, nil, b); !errors.As(err, &dh) {
			t.Fatalf("degismis sayfa DonusumHatasi vermeli: %v", err)
		}
	}
	m.iptal(b.Deger)
	var dh *DonusumHatasi
	if _, err := GirisDenetle(ctx, nil, b); err == nil || errors.As(err, &dh) {
		t.Fatalf("401 baska hata olmali: %v", err)
	}
}
