package sinama

// Asama 7.3 masa tuneli, ucuca (sahtelerle): gercek merkez kodu + sahte
// panel (HTTP ve WebSocket yankisi; aldigi basliklari kaydeder) + gercek
// ajan istemcisi (bilet kaynagi) + tepsi vekili (ajan/masavekil). Windows'ta
// ayrica servis + oturum borusu + oturum parcasindaki vekil zinciri
// masa_windows_test.go'dadir.

import (
	"context"
	"errors"
	"fmt"
	"io"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"sync/atomic"
	"testing"
	"time"

	"github.com/coder/websocket"

	"github.com/ubden/maestro/ajan/istemci"
	"github.com/ubden/maestro/ajan/masavekil"
	"github.com/ubden/maestro/protokol"
	"github.com/ubden/maestro/sunucu/merkez"
)

const sinamaPanelAnahtari = "sinama-panel-yerel-anahtari-0123456789"

// panelKaydi, sahte panelin aldigi tek istektir.
type panelKaydi struct {
	yontem, hedef string
	baslik        http.Header
}

// masaPaneli, panelin (aiohttp, 127.0.0.1:8081) sahtesidir.
type masaPaneli struct {
	srv *httptest.Server
	mu  sync.Mutex
	ist []panelKaydi
}

func yeniMasaPaneli(t *testing.T) *masaPaneli {
	t.Helper()
	p := &masaPaneli{}
	p.srv = httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		p.mu.Lock()
		p.ist = append(p.ist, panelKaydi{yontem: r.Method, hedef: r.RequestURI, baslik: r.Header.Clone()})
		p.mu.Unlock()
		switch r.URL.Path {
		case "/":
			w.Header().Set("Content-Type", "text/html; charset=utf-8")
			fmt.Fprint(w, `<!doctype html><title>Maestro</title><script type="module" src="konsol.js"></script>`)
		case "/konsol.js":
			w.Header().Set("Content-Type", "text/javascript")
			fmt.Fprint(w, `new WebSocket('ws://' + location.host + '/ws');`)
		case "/vad/silero_vad_v5.onnx":
			w.Header().Set("Content-Type", "application/octet-stream")
			_, _ = w.Write([]byte(strings.Repeat("v", 200000)))
		case "/api/stt-token":
			w.Header().Set("Content-Type", "application/json")
			fmt.Fprint(w, `{"token":"tek"}`)
		case "/ws":
			c, err := websocket.Accept(w, r, nil)
			if err != nil {
				return
			}
			defer c.CloseNow()
			for {
				tur, v, err := c.Read(context.Background())
				if err != nil {
					return
				}
				if err := c.Write(context.Background(), tur, append([]byte("yanki:"), v...)); err != nil {
					return
				}
			}
		default:
			http.NotFound(w, r)
		}
	}))
	t.Cleanup(p.srv.Close)
	return p
}

func (p *masaPaneli) kayitlar() []panelKaydi {
	p.mu.Lock()
	defer p.mu.Unlock()
	return append([]panelKaydi(nil), p.ist...)
}

// son, yolu verilen son istegi dondurur.
func (p *masaPaneli) son(t *testing.T, hedef string) panelKaydi {
	t.Helper()
	k := p.kayitlar()
	for i := len(k) - 1; i >= 0; i-- {
		if k[i].hedef == hedef {
			return k[i]
		}
	}
	t.Fatalf("panel %s istegini almadi: %#v", hedef, k)
	return panelKaydi{}
}

// sinamaSaati, merkezin elle ilerletilen saatidir (bilet suresi icin).
type sinamaSaati struct {
	mu sync.Mutex
	ek time.Duration
}

func (s *sinamaSaati) simdi() time.Time {
	s.mu.Lock()
	defer s.mu.Unlock()
	return time.Now().Add(s.ek)
}

func (s *sinamaSaati) ilerlet(d time.Duration) {
	s.mu.Lock()
	s.ek += d
	s.mu.Unlock()
}

// masaZinciri, merkez (masa acik) + sahte panel + merkez onunde istek sayaci.
type masaZinciri struct {
	o      *ortam
	panel  *masaPaneli
	saat   *sinamaSaati
	masaya atomic.Int64 // merkezin /masa agacina gelen istek
}

func yeniMasaZinciri(t *testing.T) *masaZinciri {
	t.Helper()
	z := &masaZinciri{panel: yeniMasaPaneli(t), saat: &sinamaSaati{}}
	anahtar := filepath.Join(t.TempDir(), ".yerel-anahtar")
	if err := os.WriteFile(anahtar, []byte(sinamaPanelAnahtari+"\n"), 0o600); err != nil {
		t.Fatal(err)
	}
	z.o = yeniOrtam(t, func(a *merkez.Ayar) {
		a.MasaPanel = z.panel.srv.URL
		a.MasaPanelAnahtarDosyasi = anahtar
		a.MasaDenetimAraligi = 50 * time.Millisecond
		a.Simdi = z.saat.simdi
	})
	// Merkezin onune masa isteklerini sayan bir sarmalayici konur; ajanlar
	// ve vekil merkeze bunun uzerinden gelir.
	ic := z.o.m.Isleyici()
	sayacli := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if strings.Contains(r.RequestURI, protokol.YolOneki+protokol.MasaYolu) {
			z.masaya.Add(1)
		}
		ic.ServeHTTP(w, r)
	}))
	t.Cleanup(func() {
		sayacli.CloseClientConnections()
		sayacli.Close()
	})
	z.o.sunucu = sayacli
	return z
}

// biletKaynagi, gercek ajan istemcisini masa vekilinin bilet kaynagi yapar
// (servisteki masaBiletiAl'in konsol karsiligi); son bileti sinama icin tutar.
type biletKaynagi struct {
	ist    *istemci.Istemci
	oturum uint32
	merkez string
	mu     sync.Mutex
	son    string
	cagri  int
}

func (k *biletKaynagi) al(ctx context.Context, yenile string) (masavekil.Bilet, error) {
	y, err := k.ist.MasaBiletIste(ctx, k.oturum, yenile)
	k.mu.Lock()
	k.cagri++
	k.mu.Unlock()
	if err != nil {
		return masavekil.Bilet{}, err
	}
	if y.Hata != "" {
		return masavekil.Bilet{}, &masavekil.BiletHatasi{Kod: y.Hata}
	}
	k.mu.Lock()
	k.son = y.Bilet
	k.mu.Unlock()
	return masavekil.Bilet{Deger: y.Bilet, Sure: time.Duration(y.SureSn) * time.Second, Merkez: k.merkez}, nil
}

func (k *biletKaynagi) sonBilet() string {
	k.mu.Lock()
	defer k.mu.Unlock()
	return k.son
}

func (z *masaZinciri) vekil(t *testing.T, a *calisanAjan) (*masavekil.Vekil, *biletKaynagi) {
	t.Helper()
	k := &biletKaynagi{ist: a.ist, oturum: 1, merkez: a.kimlik.Merkez}
	v, err := masavekil.Baslat(masavekil.Ayar{Bilet: k.al})
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { v.Kapat() })
	return v, k
}

func masaGet(t *testing.T, adres string, baslik map[string]string) (int, string, http.Header) {
	t.Helper()
	ist, _ := http.NewRequest("GET", adres, nil)
	for k, v := range baslik {
		if k == "Host" {
			ist.Host = v
		} else {
			ist.Header.Set(k, v)
		}
	}
	y, err := http.DefaultTransport.RoundTrip(ist)
	if err != nil {
		t.Fatalf("GET %s: %v", adres, err)
	}
	defer y.Body.Close()
	b, _ := io.ReadAll(y.Body)
	return y.StatusCode, string(b), y.Header
}

// sayfaWS, konsol sayfasinin yaptigi gibi oneksiz mutlak /ws'e cerez ve
// Origin ile baglanir.
func sayfaWS(t *testing.T, v *masavekil.Vekil, cerez string) *websocket.Conn {
	t.Helper()
	ctx, iptal := context.WithTimeout(context.Background(), 10*time.Second)
	defer iptal()
	h := http.Header{}
	h.Set("Origin", v.Koken())
	h.Set("Cookie", masavekil.CerezAdi+"="+cerez)
	c, _, err := websocket.Dial(ctx, strings.Replace(v.Koken(), "http://", "ws://", 1)+"/ws", &websocket.DialOptions{HTTPHeader: h})
	if err != nil {
		t.Fatalf("sayfa WebSocket'i: %v", err)
	}
	t.Cleanup(func() { c.CloseNow() })
	return c
}

func yankiSina(t *testing.T, c *websocket.Conn, ileti string) {
	t.Helper()
	ctx, iptal := context.WithTimeout(context.Background(), 10*time.Second)
	defer iptal()
	if err := c.Write(ctx, websocket.MessageText, []byte(ileti)); err != nil {
		t.Fatal(err)
	}
	if _, v, err := c.Read(ctx); err != nil || string(v) != "yanki:"+ileti {
		t.Fatalf("yanki: %q %v", v, err)
	}
}

func kapanisBekle(t *testing.T, c *websocket.Conn) websocket.CloseError {
	t.Helper()
	ctx, iptal := context.WithTimeout(context.Background(), 15*time.Second)
	defer iptal()
	for {
		_, _, err := c.Read(ctx)
		if err == nil {
			continue
		}
		var ke websocket.CloseError
		if !errors.As(err, &ke) {
			t.Fatalf("kapanis cercevesi beklenirdi: %v", err)
		}
		return ke
	}
}

func girisCerezi(t *testing.T, v *masavekil.Vekil) string {
	t.Helper()
	ist, _ := http.NewRequest("GET", v.Adres()+"?masa=1", nil)
	y, err := http.DefaultTransport.RoundTrip(ist)
	if err != nil {
		t.Fatal(err)
	}
	y.Body.Close()
	for _, c := range y.Cookies() {
		if c.Name == masavekil.CerezAdi {
			return c.Value
		}
	}
	t.Fatal("giris sayfasi cerez koymadi")
	return ""
}

func TestMasaTuneliUctanUca(t *testing.T) {
	z := yeniMasaZinciri(t)
	a := z.o.ajanBaslat("Masa PC", "")
	v, k := z.vekil(t, a)

	t.Run("a: statik dosyalar zincirden gecer", func(t *testing.T) {
		d, govde, _ := masaGet(t, v.Adres()+"?masa=1", nil)
		if d != 200 || !strings.Contains(govde, "<title>Maestro</title>") {
			t.Fatalf("sayfa: %d %q", d, govde)
		}
		d, govde, _ = masaGet(t, v.Adres()+"konsol.js", nil)
		if d != 200 || !strings.Contains(govde, "new WebSocket") {
			t.Fatalf("konsol.js: %d", d)
		}
		cerez := girisCerezi(t, v)
		d, govde, _ = masaGet(t, v.Koken()+"/vad/silero_vad_v5.onnx", map[string]string{"Cookie": masavekil.CerezAdi + "=" + cerez})
		if d != 200 || len(govde) != 200000 {
			t.Fatalf("mutlak /vad/ yolu (cerezle): %d %d bayt", d, len(govde))
		}
		if p := z.panel.son(t, "/?masa=1"); p.yontem != "GET" {
			t.Fatalf("panel: %#v", p)
		}
	})

	t.Run("b: WebSocket gidis donus (sayfanin mutlak /ws yolu)", func(t *testing.T) {
		c := sayfaWS(t, v, girisCerezi(t, v))
		yankiSina(t, c, "merhaba efendim")
		yankiSina(t, c, strings.Repeat("ş", 1000))
		c.Close(websocket.StatusNormalClosure, "")
	})

	t.Run("c: panel X-Maestro-Masa ve yerel anahtari gordu, cerez/yetki/bilet gormedi", func(t *testing.T) {
		d, _, _ := masaGet(t, v.Adres()+"konsol.js", map[string]string{
			"Cookie": "maestro_masa=x; CF_Authorization=jwt", "Authorization": "Bearer " + a.kimlik.Belirtec,
			"Referer": v.Adres(), "X-Maestro-Yerel": "sahte", "X-Maestro-Masa": "aj_sahte", "Cf-Connecting-Ip": "1.2.3.4",
		})
		if d != 200 {
			t.Fatalf("istek: %d", d)
		}
		for _, hedef := range []string{"/konsol.js", "/ws"} {
			h := z.panel.son(t, hedef).baslik
			if h.Get(protokol.BaslikMasa) != a.kimlik.AjanID || h.Get(protokol.BaslikYerel) != sinamaPanelAnahtari || h.Get(protokol.BaslikMasaOturum) != "1" {
				t.Fatalf("%s: merkezin basliklari: %v", hedef, h)
			}
			metin := fmt.Sprint(h)
			for _, yasak := range []string{"Cookie", "Authorization", "Referer", "Origin", "Cf-Connecting-Ip", protokol.BaslikBilet} {
				if h.Get(yasak) != "" {
					t.Errorf("%s: panel %s gormemeli: %q", hedef, yasak, h.Get(yasak))
				}
			}
			if b := k.sonBilet(); b == "" || strings.Contains(metin, b) || strings.Contains(metin, a.kimlik.Belirtec) {
				t.Fatalf("%s: panelde bilet ya da ajan belirteci olmamali", hedef)
			}
		}
	})

	t.Run("d: izinsiz yol 404, panele ulasmaz", func(t *testing.T) {
		onceki := len(z.panel.kayitlar())
		for _, yol := range []string{"api/mcp", "api/onay", "api/posta/onay", "api/ag/ajanlar", "sw.js", "gelen/x.png"} {
			if d, _, _ := masaGet(t, v.Adres()+yol, nil); d != 404 {
				t.Errorf("%s: 404 beklenirdi: %d", yol, d)
			}
		}
		if n := len(z.panel.kayitlar()); n != onceki {
			t.Fatalf("izinsiz yollar panele gitmemeli: %#v", z.panel.kayitlar()[onceki:])
		}
	})

	t.Run("e: biletsiz ya da gecersiz biletle merkez 401", func(t *testing.T) {
		onceki := len(z.panel.kayitlar())
		adres := z.o.sunucu.URL + protokol.YolOneki + protokol.MasaYolu + "/konsol.js"
		for _, b := range []string{"", "gecersiz", "m1.0011223344556677." + strings.Repeat("A", 43), a.kimlik.Belirtec} {
			if d, govde, _ := masaGet(t, adres, map[string]string{protokol.BaslikBilet: b}); d != 401 || strings.Contains(govde, "sure") {
				t.Errorf("bilet %q: 401 beklenirdi: %d %s", b, d, govde)
			}
		}
		// Ajan belirteciyle (Authorization) masa acilmaz.
		if d, _, _ := masaGet(t, adres, map[string]string{"Authorization": "Bearer " + a.kimlik.Belirtec, protokol.BaslikAjan: a.kimlik.AjanID}); d != 401 {
			t.Errorf("ajan belirteci masa bileti yerine gecmemeli: %d", d)
		}
		if len(z.panel.kayitlar()) != onceki {
			t.Fatal("401 alan istekler panele gitmemeli")
		}
	})

	t.Run("i: oneksiz, yabanci Host ya da Origin vekilde kalir, merkeze gitmez", func(t *testing.T) {
		onceki := z.masaya.Load()
		port := v.Koken()[strings.LastIndexByte(v.Koken(), ':')+1:]
		for _, d := range []struct {
			adres  string
			baslik map[string]string
			durum  int
		}{
			{v.Koken() + "/konsol.js", nil, 404},
			{v.Koken() + "/", nil, 404},
			{v.Koken() + "/ws", nil, 404},
			{v.Koken() + "/vad/silero_vad_v5.onnx", nil, 404}, // cerezsiz
			{v.Koken() + "/tahmin/konsol.js", nil, 404},
			{v.Adres(), map[string]string{"Host": "evil.example:" + port}, 403},
			{v.Adres(), map[string]string{"Host": "localhost:" + port}, 403},
			{v.Adres(), map[string]string{"Origin": "http://evil.example"}, 403},
			{v.Adres(), map[string]string{"Origin": "http://127.0.0.1:1"}, 403},
			{v.Adres(), map[string]string{"Sec-Fetch-Site": "cross-site"}, 403},
		} {
			if durum, _, _ := masaGet(t, d.adres, d.baslik); durum != d.durum {
				t.Errorf("%s %v: %d beklenirdi: %d", d.adres, d.baslik, d.durum, durum)
			}
		}
		if n := z.masaya.Load(); n != onceki {
			t.Fatalf("reddedilen istekler merkeze gitmemeli (%d istek gitti)", n-onceki)
		}
	})

	t.Run("f: bilet suresi yenilenmeden dolunca WebSocket kapanir", func(t *testing.T) {
		c := sayfaWS(t, v, girisCerezi(t, v))
		yankiSina(t, c, "once")
		z.saat.ilerlet(protokol.MasaBiletOmruSn*time.Second + time.Second) // vekilin saati ilerlemez: yenilemez
		ke := kapanisBekle(t, c)
		if ke.Code != protokol.KapanisMasaBilet || ke.Reason != "bilet_suresi_doldu" {
			t.Fatalf("4011 bilet_suresi_doldu beklenirdi: %v", ke)
		}
		// Sonraki istek: merkez 401, vekil taze bilet alip tekrar dener.
		if d, _, _ := masaGet(t, v.Adres()+"konsol.js", nil); d != 200 {
			t.Fatalf("taze biletle: %d", d)
		}
	})

	t.Run("g: ajan kopunca bilet duser ve masa baglantilari kapanir", func(t *testing.T) {
		c := sayfaWS(t, v, girisCerezi(t, v))
		yankiSina(t, c, "kopmadan once")
		bilet := k.sonBilet()
		a.durdur(t)
		ke := kapanisBekle(t, c)
		if ke.Code != protokol.KapanisMasaBilet || ke.Reason != "ajan_koptu" {
			t.Fatalf("4011 ajan_koptu beklenirdi: %v", ke)
		}
		adres := z.o.sunucu.URL + protokol.YolOneki + protokol.MasaYolu + "/konsol.js"
		if d, _, _ := masaGet(t, adres, map[string]string{protokol.BaslikBilet: bilet}); d != 401 {
			t.Fatalf("kopan ajanin bileti 401 almali: %d", d)
		}
		if d, _, _ := masaGet(t, v.Adres()+"konsol.js", nil); d != 503 {
			t.Fatalf("ajan bagli degilken vekil bilet alamaz (503): %d", d)
		}
	})
}

func TestMasaKapaliAjanBiletAlamaz(t *testing.T) {
	z := yeniMasaZinciri(t)
	a := z.o.ajanBaslat("Masasiz", "", func(ay *istemci.Ayar) { ay.MasaKapali = true })
	if _, err := a.ist.MasaBiletIste(context.Background(), 1, ""); !errors.Is(err, istemci.ErrMasaKapali) {
		t.Fatalf("masa kapali ajan: %v", err)
	}
	v, _ := z.vekil(t, a)
	if d, _, _ := masaGet(t, v.Adres(), nil); d != 503 {
		t.Fatalf("vekil biletsiz 503 vermeli: %d", d)
	}
	if n := z.masaya.Load(); n != 0 {
		t.Fatalf("merkezin masa agacina istek gitmemeli: %d", n)
	}
	if !strings.Contains(v.Durum().SonHata, "kapalı") {
		t.Fatalf("vekil durumu nedeni gostermeli: %#v", v.Durum())
	}
	// Merkezin gunlugunde bilet verildi satiri yok.
	if strings.Contains(z.o.merkezGunluk.String(), "masa bileti verildi: "+a.kimlik.AjanID) {
		t.Fatal("masa kapali ajana bilet verilmemeli")
	}
}
