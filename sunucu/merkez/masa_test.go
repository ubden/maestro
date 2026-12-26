package merkez

import (
	"bufio"
	"bytes"
	"context"
	"errors"
	"fmt"
	"io"
	"log"
	"net"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/coder/websocket"

	"github.com/ubden/maestro/protokol"
)

// panelIstegi, sahte panelin aldigi tek istektir.
type panelIstegi struct {
	yontem, hedef string
	baslik        http.Header
	govde         string
}

// sahtePanel, panelin (aiohttp, 127.0.0.1:8081) yerine gecer: aldigi her
// istegi baslikleriyle kaydeder.
type sahtePanel struct {
	srv *httptest.Server
	mu  sync.Mutex
	ist []panelIstegi
}

var buyukDosya = bytes.Repeat([]byte("0123456789abcdef"), 3<<16) // 3 MiB

func yeniSahtePanel(t *testing.T) *sahtePanel {
	t.Helper()
	p := &sahtePanel{}
	p.srv = httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		govde, _ := io.ReadAll(r.Body)
		p.mu.Lock()
		p.ist = append(p.ist, panelIstegi{yontem: r.Method, hedef: r.RequestURI, baslik: r.Header.Clone(), govde: string(govde)})
		p.mu.Unlock()
		switch r.URL.Path {
		case "/":
			w.Header().Set("Content-Type", "text/html; charset=utf-8")
			w.Header().Set("Set-Cookie", "panel=1")
			w.Header().Set("X-Gizli", "panel-ici")
			fmt.Fprint(w, "<html>konsol</html>")
		case "/konsol.js", "/app.js":
			w.Header().Set("Content-Type", "text/javascript")
			fmt.Fprint(w, "// js")
		case "/vad/buyuk.wasm":
			w.Header().Set("Content-Type", "application/wasm")
			w.Header().Set("Content-Length", fmt.Sprint(len(buyukDosya)))
			_, _ = w.Write(buyukDosya)
		case "/api/stt-token":
			w.Header().Set("Content-Type", "application/json")
			fmt.Fprint(w, `{"token":"tek-kullanimlik"}`)
		case "/masa/yonlen":
			w.Header().Set("Location", "http://127.0.0.1:8081/gizli")
			w.WriteHeader(http.StatusFound)
		case "/ws":
			c, err := websocket.Accept(w, r, nil)
			if err != nil {
				return
			}
			defer c.CloseNow()
			ctx := context.Background()
			for {
				tur, v, err := c.Read(ctx)
				if err != nil {
					return
				}
				if err := c.Write(ctx, tur, append([]byte("yanki:"), v...)); err != nil {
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

func (p *sahtePanel) istekler() []panelIstegi {
	p.mu.Lock()
	defer p.mu.Unlock()
	return append([]panelIstegi(nil), p.ist...)
}

func (p *sahtePanel) sayi() int {
	p.mu.Lock()
	defer p.mu.Unlock()
	return len(p.ist)
}

// masaOrtami, masa tuneli acik bir merkezdir.
type masaOrtami struct {
	m       *Merkez
	sunucu  *httptest.Server
	panel   *sahtePanel
	anahtar string
	saat    *saat
}

const sinamaPanelAnahtari = "panel-yerel-anahtari-0123456789abcdef"

func yeniMasaOrtami(t *testing.T, degistir ...func(*Ayar)) *masaOrtami {
	t.Helper()
	o := &masaOrtami{panel: yeniSahtePanel(t), anahtar: sinamaPanelAnahtari, saat: yeniSaat()}
	dosya := filepath.Join(t.TempDir(), ".yerel-anahtar")
	if err := os.WriteFile(dosya, []byte(o.anahtar+"\n"), 0o600); err != nil {
		t.Fatal(err)
	}
	o.m = sinamaMerkezi(t, func(a *Ayar) {
		a.MasaPanel = o.panel.srv.URL
		a.MasaPanelAnahtarDosyasi = dosya
		a.Simdi = o.saat.simdi
		a.MasaDenetimAraligi = 20 * time.Millisecond
		for _, d := range degistir {
			d(a)
		}
	})
	o.sunucu = httptest.NewServer(o.m.Isleyici())
	t.Cleanup(o.sunucu.Close)
	return o
}

// masaAjani, merkeze ham WebSocket ile bagli ajandir; gelen masa_bilet
// cercevelerini kanala koyar (okuma surdugu icin ping'ler de yanitlanir).
type masaAjani struct {
	c        *websocket.Conn
	id       string
	biletler chan *protokol.MasaBilet
	izinler  chan *protokol.Izinler
}

// ajanBagla, ajani baglar. Yeni kayit butun izinleri kapali baslar;
// masa sinamalari hepsi acikken olan davranisi sinar, bu yuzden once izinler yerel API ile acilir (izinKapali: acmadan baglan).
func (o *masaOrtami) ajanBagla(t *testing.T, a protokol.KayitYaniti, izinKapali ...bool) *masaAjani {
	t.Helper()
	if len(izinKapali) == 0 || !izinKapali[0] {
		izinVer(t, o.m, a.AjanID, protokol.TumuAcik())
	}
	c, _, err := wsBaglan(t, o.sunucu.URL+protokol.YolOneki, a.AjanID, a.Belirtec)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { c.CloseNow() })
	ctx, iptal := context.WithTimeout(context.Background(), 5*time.Second)
	defer iptal()
	veri, _ := protokol.Kodla(&protokol.Merhaba{Surum: "s", Protokol: 1, Bilgi: protokol.Bilgi{OS: "windows", Host: "PC"}})
	if err := c.Write(ctx, websocket.MessageText, veri); err != nil {
		t.Fatal(err)
	}
	if _, _, err := c.Read(ctx); err != nil {
		t.Fatalf("hosgeldin gelmedi: %v", err)
	}
	s := &masaAjani{c: c, id: a.AjanID, biletler: make(chan *protokol.MasaBilet, 8), izinler: make(chan *protokol.Izinler, 8)}
	go func() {
		for {
			_, v, err := c.Read(context.Background())
			if err != nil {
				return
			}
			if m, err := protokol.Coz(v); err == nil {
				switch b := m.(type) {
				case *protokol.MasaBilet:
					s.biletler <- b
				case *protokol.Izinler:
					select {
					case s.izinler <- b:
					default:
					}
				}
			}
		}
	}()
	bekle(t, func() bool { return o.m.baglantiBul(a.AjanID) != nil }, "baglanti kaydedilmedi")
	return s
}

// biletIste, ajanin WebSocket'inden masa_bilet_iste yollar ve yaniti bekler.
func (s *masaAjani) biletIste(t *testing.T, oturum uint32, yenile string) *protokol.MasaBilet {
	t.Helper()
	yaz(t, s.c, &protokol.MasaBiletIste{Istek: "i1", Oturum: oturum, Yenile: yenile})
	select {
	case b := <-s.biletler:
		if b.Istek != "i1" {
			t.Fatalf("istek kimligi donmeli: %#v", b)
		}
		return b
	case <-time.After(5 * time.Second):
		t.Fatal("masa_bilet gelmedi")
	}
	return nil
}

// biletli, gecerli biletli bir ajan kurar.
func (o *masaOrtami) biletli(t *testing.T, ad string) (*masaAjani, string) {
	t.Helper()
	a := o.ajanBagla(t, kaydet(t, o.m, ad, ""))
	b := a.biletIste(t, 2, "")
	if b.Hata != "" || b.Bilet == "" || b.SureSn != 600 {
		t.Fatalf("bilet verilmedi: %#v", b)
	}
	return a, b.Bilet
}

func (o *masaOrtami) istek(t *testing.T, yontem, yol, bilet string, baslik map[string]string, govde string) *http.Response {
	t.Helper()
	var r io.Reader
	if govde != "" {
		r = strings.NewReader(govde)
	}
	ist, err := http.NewRequest(yontem, o.sunucu.URL+yol, r)
	if err != nil {
		t.Fatal(err)
	}
	if bilet != "" {
		ist.Header.Set(protokol.BaslikBilet, bilet)
	}
	for k, v := range baslik {
		ist.Header.Set(k, v)
	}
	y, err := http.DefaultTransport.RoundTrip(ist)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { y.Body.Close() })
	return y
}

// hamIstek, istek satirini oldugu gibi (istemci temizligi olmadan) yollar ve durum kodunu dondurur.
func (o *masaOrtami) hamIstek(t *testing.T, satir, bilet string) int {
	t.Helper()
	c, err := net.Dial("tcp", strings.TrimPrefix(o.sunucu.URL, "http://"))
	if err != nil {
		t.Fatal(err)
	}
	defer c.Close()
	_ = c.SetDeadline(time.Now().Add(5 * time.Second))
	fmt.Fprintf(c, "%s\r\nHost: %s\r\n%s: %s\r\nConnection: close\r\n\r\n", satir, strings.TrimPrefix(o.sunucu.URL, "http://"), protokol.BaslikBilet, bilet)
	y, err := http.ReadResponse(bufio.NewReader(c), nil)
	if err != nil {
		t.Fatalf("%q: yanit okunamadi: %v", satir, err)
	}
	y.Body.Close()
	return y.StatusCode
}

func TestMasaKapaliyken404VeMasaYok(t *testing.T) {
	m := sinamaMerkezi(t)
	sunucu := httptest.NewServer(m.Isleyici())
	defer sunucu.Close()
	for _, yol := range []string{"/pwa/ajan/masa/", "/pwa/ajan/masa/ws", "/masa/", "/pwa/ajan/masa"} {
		y, err := http.Get(sunucu.URL + yol)
		if err != nil {
			t.Fatal(err)
		}
		y.Body.Close()
		if y.StatusCode != 404 {
			t.Errorf("%s: masa kapaliyken 404 beklenirdi: %d", yol, y.StatusCode)
		}
	}
	o := &masaOrtami{m: m, sunucu: sunucu}
	a := o.ajanBagla(t, kaydet(t, m, "Masasiz", ""))
	if b := a.biletIste(t, 1, ""); b.Hata != protokol.HataMasaYok || b.Bilet != "" {
		t.Fatalf("masa kapaliyken masa_yok beklenirdi: %#v", b)
	}
	if _, err := Yeni(Ayar{VeriDizini: t.TempDir(), MasaPanel: "ftp://x"}); err == nil {
		t.Fatal("gecersiz panel adresi reddedilmeli")
	}
	if _, err := Yeni(Ayar{VeriDizini: t.TempDir(), MasaPanel: "http://127.0.0.1:1"}); err == nil {
		t.Fatal("anahtar dosyasi olmadan panel reddedilmeli")
	}
	if _, err := Yeni(Ayar{VeriDizini: t.TempDir(), MasaPanel: "http://127.0.0.1:1", MasaPanelAnahtarDosyasi: "x", MasaIzinleri: "GET /a/../b"}); err == nil {
		t.Fatal("gecersiz izin listesi reddedilmeli")
	}
}

func TestMasaYetkiDenetimi(t *testing.T) {
	o := yeniMasaOrtami(t)
	a, bilet := o.biletli(t, "Ev PC")
	if y := o.istek(t, "GET", "/pwa/ajan/masa/konsol.js", bilet, nil, ""); y.StatusCode != 200 {
		t.Fatalf("gecerli bilet: %d", y.StatusCode)
	}
	onceki := o.panel.sayi()
	for ad, b := range map[string]string{
		"bilet yok":     "",
		"bozuk":         "rastgele",
		"degistirilmis": bilet[:len(bilet)-2] + "xx",
		"sahte bicim":   "m1.0011223344556677." + strings.Repeat("A", 43),
	} {
		y := o.istek(t, "GET", "/pwa/ajan/masa/konsol.js", b, nil, "")
		govde, _ := io.ReadAll(y.Body)
		if y.StatusCode != 401 || strings.TrimSpace(string(govde)) != `{"hata":"yetkisiz"}` {
			t.Errorf("%s: 401 ve ayrintisiz govde beklenirdi: %d %s", ad, y.StatusCode, govde)
		}
	}
	// Bilet yalniz baslikla: sorgudaki bilet sayilmaz.
	if y := o.istek(t, "GET", "/pwa/ajan/masa/konsol.js?bilet="+bilet, "", nil, ""); y.StatusCode != 401 {
		t.Errorf("sorgudaki bilet kabul edilmemeli: %d", y.StatusCode)
	}
	// Bileti olmayan izin listesini de yoklayamaz (izinsiz yol da 401).
	if y := o.istek(t, "GET", "/pwa/ajan/masa/api/mcp", "", nil, ""); y.StatusCode != 401 {
		t.Errorf("biletsiz izinsiz yol 401 olmali: %d", y.StatusCode)
	}
	if o.panel.sayi() != onceki {
		t.Fatal("reddedilen istekler panele gitmemeli")
	}
	// Sure dolunca 401.
	o.saat.ilerlet(10*time.Minute + time.Second)
	if y := o.istek(t, "GET", "/pwa/ajan/masa/konsol.js", bilet, nil, ""); y.StatusCode != 401 {
		t.Fatalf("suresi dolan bilet 401 almali: %d", y.StatusCode)
	}
	// Yeni bilet; ajan kopunca gecersiz.
	b := a.biletIste(t, 2, "")
	if y := o.istek(t, "GET", "/pwa/ajan/masa/konsol.js", b.Bilet, nil, ""); y.StatusCode != 200 {
		t.Fatalf("yeni bilet: %d", y.StatusCode)
	}
	a.c.CloseNow()
	bekle(t, func() bool { return o.m.baglantiBul(a.id) == nil }, "ajan kopmadi")
	if y := o.istek(t, "GET", "/pwa/ajan/masa/konsol.js", b.Bilet, nil, ""); y.StatusCode != 401 {
		t.Fatalf("kopan ajanin bileti 401 almali: %d", y.StatusCode)
	}
	// Kimlik iptali: bilet aninda gecersiz.
	c, b2 := o.biletli(t, "Iptal")
	istekYap(o.m, "DELETE", "/yerel/ajan/"+c.id, nil, o.m.yerelBaslik(), "")
	if y := o.istek(t, "GET", "/pwa/ajan/masa/konsol.js", b2, nil, ""); y.StatusCode != 401 {
		t.Fatalf("iptal edilen ajanin bileti 401 almali: %d", y.StatusCode)
	}
}

func TestMasaIzinListesiVeYolGecisi(t *testing.T) {
	o := yeniMasaOrtami(t)
	_, bilet := o.biletli(t, "Ev PC")
	izinli := []struct{ yontem, yol, panelHedef string }{
		{"GET", "/pwa/ajan/masa/", "/"},
		{"GET", "/pwa/ajan/masa/?masa=1", "/?masa=1"},
		{"HEAD", "/pwa/ajan/masa/", "/"},
		{"GET", "/masa/konsol.js", "/konsol.js"}, // tunel oneki olmadan da
		{"GET", "/pwa/ajan/masa/app.js", "/app.js"},
		{"GET", "/pwa/ajan/masa/vad/buyuk.wasm", "/vad/buyuk.wasm"},
		{"POST", "/pwa/ajan/masa/api/stt-token", "/api/stt-token"},
		{"GET", "/pwa/ajan/masa/masa/karsilama", "/masa/karsilama"},
	}
	for _, d := range izinli {
		onceki := o.panel.sayi()
		y := o.istek(t, d.yontem, d.yol, bilet, nil, "")
		ist := o.panel.istekler()
		if len(ist) != onceki+1 || ist[len(ist)-1].hedef != d.panelHedef || ist[len(ist)-1].yontem != d.yontem {
			t.Errorf("%s %s panele %s olarak gitmeliydi (HTTP %d): %#v", d.yontem, d.yol, d.panelHedef, y.StatusCode, ist[onceki:])
		}
	}
	reddedilen := []struct {
		yontem, yol string
		durum       int
	}{
		{"GET", "/pwa/ajan/masa/api/mcp", 404},
		{"POST", "/pwa/ajan/masa/api/mcp", 404},
		{"POST", "/pwa/ajan/masa/api/onay", 404},
		{"POST", "/pwa/ajan/masa/api/posta/onay", 404},
		{"GET", "/pwa/ajan/masa/api/ag/ajanlar", 404},
		{"GET", "/pwa/ajan/masa/sw.js", 404},
		{"GET", "/pwa/ajan/masa/gelen/x.png", 404},
		{"GET", "/pwa/ajan/masa/terminal/", 404},
		{"GET", "/pwa/ajan/masa/vad/", 404}, // onek tek basina dosya degil
		{"GET", "/pwa/ajan/masa", 404},
		{"GET", "/pwa/ajan/masa?x=1", 404},
		{"GET", "/pwa/ajan/masa/konsol.js?a=%2e", 404},
		{"GET", "/pwa/ajan/masa/" + strings.Repeat("a", 300), 404},
		{"POST", "/pwa/ajan/masa/konsol.js", 405},
		{"DELETE", "/pwa/ajan/masa/", 405},
		{"GET", "/pwa/ajan/masa/api/stt-token", 405},
		{"PUT", "/pwa/ajan/masa/api/stt-token", 405},
		{"GET", "/pwa/ajan/masa/ws", 405}, // WebSocket el sikismasi olmadan
	}
	for _, d := range reddedilen {
		onceki := o.panel.sayi()
		if y := o.istek(t, d.yontem, d.yol, bilet, nil, ""); y.StatusCode != d.durum {
			t.Errorf("%s %s: %d beklenirdi, %d", d.yontem, d.yol, d.durum, y.StatusCode)
		}
		if o.panel.sayi() != onceki {
			t.Errorf("%s %s panele gitmemeliydi", d.yontem, d.yol)
		}
	}
	// Ham istek satirlari: istemci kutuphanesi temizlemesin diye TCP'den.
	onceki := o.panel.sayi()
	for _, satir := range []string{
		"GET /pwa/ajan/masa/../../yerel/ajanlar HTTP/1.1",
		"GET /pwa/ajan/masa/vad/../api/mcp HTTP/1.1",
		"GET /pwa/ajan/masa/%2e%2e/api/mcp HTTP/1.1",
		"GET /pwa/ajan/masa/%2E%2E/%2E%2E/yerel/ajanlar HTTP/1.1",
		"GET /pwa/ajan/masa/vad%2f..%2fapi%2fmcp HTTP/1.1",
		"GET /pwa/ajan/masa/vad/%252e%252e/x HTTP/1.1",
		"GET /pwa/ajan/masa//api/mcp HTTP/1.1",
		"GET /pwa/ajan/masa/vad//buyuk.wasm HTTP/1.1",
		`GET /pwa/ajan/masa/vad\..\api\mcp HTTP/1.1`,
		"GET /pwa/ajan/masa/vad/%5c..%5capi HTTP/1.1",
		"GET /pwa/ajan/masa/./konsol.js HTTP/1.1",
		"GET /pwa/ajan/masa/.yerel-anahtar HTTP/1.1",
		"GET /pwa/ajan/masa/konsol.js;x=1 HTTP/1.1",
		"GET http://127.0.0.1/pwa/ajan/masa/konsol.js HTTP/1.1",
		"GET http://panel/masa/konsol.js HTTP/1.1",
		"GET /pwa/ajan/masa/vad/" + strings.Repeat("x", 300) + ".wasm HTTP/1.1",
	} {
		if d := o.hamIstek(t, satir, bilet); d != 404 && d != 400 {
			t.Errorf("%q: 404 beklenirdi: %d", satir, d)
		}
	}
	if o.panel.sayi() != onceki {
		t.Fatalf("yol gecisi denemeleri panele gitmemeli: %#v", o.panel.istekler()[onceki:])
	}
	// Ham yolla gecerli istek gecer (denetimin kendisi ham satira uygulanir).
	if d := o.hamIstek(t, "GET /pwa/ajan/masa/konsol.js HTTP/1.1", bilet); d != 200 {
		t.Fatalf("ham gecerli istek: %d", d)
	}
	// Yerel API tunel altinda hala yok; masa onekinin benzeri masaya dusmez.
	if w := istekYap(o.m, "GET", "/pwa/ajan/masaX/konsol.js", nil, nil, ""); w.Code != 404 {
		t.Fatalf("masaX: %d", w.Code)
	}
}

func TestMasaBasliklarSuzulurVeEklenir(t *testing.T) {
	o := yeniMasaOrtami(t)
	a, bilet := o.biletli(t, "Ev PC")
	y := o.istek(t, "GET", "/pwa/ajan/masa/", bilet, map[string]string{
		"Cookie": "maestro_masa=gizli; CF_Authorization=jwt", "Authorization": "Bearer ajan-belirteci",
		"Origin": "http://127.0.0.1:5555", "Referer": "http://127.0.0.1:5555/gizli-onek/", "Cf-Connecting-Ip": "1.2.3.4",
		"Cf-Access-Jwt-Assertion": "jwt", "Cf-Ray": "x", "X-Forwarded-For": "1.2.3.4", "X-Forwarded-Host": "evil",
		"X-Maestro-Yerel": "sahte-anahtar", "X-Maestro-Masa": "aj_sahte", "X-Maestro-Masa-Oturum": "99",
		"X-Maestro-Ajan": "aj_x", "X-Ozel": "1", "Connection": "X-Ozel", "Accept": "text/html", "Accept-Language": "tr-TR",
	}, "")
	if y.StatusCode != 200 {
		t.Fatalf("istek: %d", y.StatusCode)
	}
	ist := o.panel.istekler()
	h := ist[len(ist)-1].baslik
	if h.Get(protokol.BaslikMasa) != a.id || h.Get(protokol.BaslikMasaOturum) != "2" || h.Get(protokol.BaslikYerel) != o.anahtar {
		t.Fatalf("merkezin eklemesi gereken basliklar: %v", h)
	}
	if len(h.Values(protokol.BaslikYerel)) != 1 || len(h.Values(protokol.BaslikMasa)) != 1 {
		t.Fatalf("istemcinin X-Maestro-* basliklari atilmali: %v", h)
	}
	for _, ad := range []string{"Cookie", "Authorization", "Origin", "Referer", "Cf-Connecting-Ip", "Cf-Access-Jwt-Assertion", "Cf-Ray",
		"X-Forwarded-For", "X-Forwarded-Host", "X-Maestro-Ajan", "X-Maestro-Bilet", "X-Ozel"} {
		if h.Get(ad) != "" {
			t.Errorf("%s panele gitmemeli: %q", ad, h.Get(ad))
		}
	}
	if h.Get("Accept") != "text/html" || h.Get("Accept-Language") != "tr-TR" {
		t.Fatalf("izinli basliklar gitmeli: %v", h)
	}
	if strings.Contains(fmt.Sprint(h), bilet) {
		t.Fatal("bilet panele gitmemeli")
	}
	if y.Header.Get("Set-Cookie") != "" || y.Header.Get("X-Gizli") != "" || y.Header.Get("Content-Type") != "text/html; charset=utf-8" {
		t.Fatalf("yanit basliklari suzulmeli: %v", y.Header)
	}
	// Yonlendirme izlenmez, Location iletilmez.
	y = o.istek(t, "GET", "/pwa/ajan/masa/masa/yonlen", bilet, nil, "")
	if y.StatusCode != 302 || y.Header.Get("Location") != "" {
		t.Fatalf("yonlendirme: %d %v", y.StatusCode, y.Header)
	}
	// POST govdesi gecer; sinir asilinca 413.
	y = o.istek(t, "POST", "/pwa/ajan/masa/api/stt-token", bilet, map[string]string{"Content-Type": "application/json"}, `{"a":1}`)
	ist = o.panel.istekler()
	if y.StatusCode != 200 || ist[len(ist)-1].govde != `{"a":1}` {
		t.Fatalf("POST govdesi: %d %#v", y.StatusCode, ist[len(ist)-1])
	}
	onceki := o.panel.sayi()
	if y := o.istek(t, "POST", "/pwa/ajan/masa/api/stt-token", bilet, nil, strings.Repeat("x", 2<<20)); y.StatusCode != 413 {
		t.Fatalf("buyuk govde 413 almali: %d", y.StatusCode)
	}
	if o.panel.sayi() != onceki {
		t.Fatal("buyuk govdeli istek panele gitmemeli")
	}
	// Buyuk statik dosya akar.
	y = o.istek(t, "GET", "/pwa/ajan/masa/vad/buyuk.wasm", bilet, nil, "")
	govde, _ := io.ReadAll(y.Body)
	if y.StatusCode != 200 || !bytes.Equal(govde, buyukDosya) {
		t.Fatalf("buyuk dosya: %d %d bayt", y.StatusCode, len(govde))
	}
}

func TestMasaYanitSiniriVePanelAnahtariYok(t *testing.T) {
	o := yeniMasaOrtami(t, func(a *Ayar) { a.MasaYanitSiniri = 1 << 20 })
	_, bilet := o.biletli(t, "Ev PC")
	if y := o.istek(t, "GET", "/pwa/ajan/masa/vad/buyuk.wasm", bilet, nil, ""); y.StatusCode != 502 {
		t.Fatalf("sinirdan buyuk yanit 502 almali: %d", y.StatusCode)
	}
	if err := os.Remove(o.m.masa.anahtarDosyasi); err != nil {
		t.Fatal(err)
	}
	onceki := o.panel.sayi()
	if y := o.istek(t, "GET", "/pwa/ajan/masa/konsol.js", bilet, nil, ""); y.StatusCode != 502 {
		t.Fatalf("panel anahtari yokken 502: %d", y.StatusCode)
	}
	if o.panel.sayi() != onceki {
		t.Fatal("anahtarsiz istek panele gitmemeli")
	}
}

// masaWS, merkezin masa WebSocket'ine bilet basligiyla baglanir.
func (o *masaOrtami) masaWS(t *testing.T, bilet string) (*websocket.Conn, *http.Response, error) {
	t.Helper()
	ctx, iptal := context.WithTimeout(context.Background(), 5*time.Second)
	defer iptal()
	h := http.Header{}
	h.Set(protokol.BaslikBilet, bilet)
	c, y, err := websocket.Dial(ctx, o.sunucu.URL+"/pwa/ajan/masa/ws", &websocket.DialOptions{HTTPHeader: h})
	if c != nil {
		t.Cleanup(func() { c.CloseNow() })
	}
	return c, y, err
}

func wsGidisDonus(t *testing.T, c *websocket.Conn, ileti string) {
	t.Helper()
	ctx, iptal := context.WithTimeout(context.Background(), 5*time.Second)
	defer iptal()
	if err := c.Write(ctx, websocket.MessageText, []byte(ileti)); err != nil {
		t.Fatal(err)
	}
	_, v, err := c.Read(ctx)
	if err != nil || string(v) != "yanki:"+ileti {
		t.Fatalf("yanki: %q %v", v, err)
	}
}

func wsKapanisBekle(t *testing.T, c *websocket.Conn) websocket.CloseError {
	t.Helper()
	ctx, iptal := context.WithTimeout(context.Background(), 10*time.Second)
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

func TestMasaWebSocket(t *testing.T) {
	o := yeniMasaOrtami(t)
	a, bilet := o.biletli(t, "Ev PC")

	if _, y, err := o.masaWS(t, ""); err == nil || y == nil || y.StatusCode != 401 {
		t.Fatalf("biletsiz WebSocket 401 almali: %v %v", y, err)
	}
	c, _, err := o.masaWS(t, bilet)
	if err != nil {
		t.Fatal(err)
	}
	wsGidisDonus(t, c, "merhaba")
	ist := o.panel.istekler()
	h := ist[len(ist)-1].baslik
	if ist[len(ist)-1].hedef != "/ws" || h.Get(protokol.BaslikMasa) != a.id || h.Get(protokol.BaslikYerel) != o.anahtar || h.Get("Origin") != "" || h.Get(protokol.BaslikBilet) != "" {
		t.Fatalf("panel WebSocket basliklari: %s %v", ist[len(ist)-1].hedef, h)
	}

	// Es zamanli sinir: 4 (ilki dahil); besincisi 429.
	var acik []*websocket.Conn
	for i := 0; i < 3; i++ {
		ci, _, err := o.masaWS(t, bilet)
		if err != nil {
			t.Fatalf("%d. WebSocket: %v", i+2, err)
		}
		acik = append(acik, ci)
	}
	if _, y, err := o.masaWS(t, bilet); err == nil || y == nil || y.StatusCode != 429 {
		t.Fatalf("besinci WebSocket 429 almali: %v %v", y, err)
	}
	for _, ci := range acik {
		ci.Close(websocket.StatusNormalClosure, "")
	}
	bekle(t, func() bool { _, n := o.m.masa.depo.sayim(a.id); return n == 1 }, "kapanan WebSocket'ler kayittan dusmeli")

	// Yenilenen bilet ailedeki WebSocket'i yasatir; yenilenmeyen bitince 4011.
	o.saat.ilerlet(9 * time.Minute)
	yb := a.biletIste(t, 2, bilet)
	if yb.Hata != "" {
		t.Fatalf("yenileme: %#v", yb)
	}
	o.saat.ilerlet(2 * time.Minute) // ilk bilet bitti; aile yenisiyle yasiyor
	time.Sleep(100 * time.Millisecond)
	wsGidisDonus(t, c, "hala-acik")
	o.saat.ilerlet(9 * time.Minute) // yenisi de bitti
	ke := wsKapanisBekle(t, c)
	if ke.Code != protokol.KapanisMasaBilet || ke.Reason != "bilet_suresi_doldu" {
		t.Fatalf("bilet bitince 4011 beklenirdi: %v", ke)
	}

	// Ajan kopunca masa baglantisi kapanir.
	b2 := a.biletIste(t, 2, "")
	c2, _, err := o.masaWS(t, b2.Bilet)
	if err != nil {
		t.Fatal(err)
	}
	wsGidisDonus(t, c2, "x")
	a.c.CloseNow()
	ke = wsKapanisBekle(t, c2)
	if ke.Code != protokol.KapanisMasaBilet || ke.Reason != "ajan_koptu" {
		t.Fatalf("ajan kopunca 4011 ajan_koptu beklenirdi: %v", ke)
	}
	bekle(t, func() bool { _, n := o.m.masa.depo.sayim(a.id); return n == 0 }, "masa WebSocket kaydi dusmeli")

	// Oturum parcasi ayrilinca (masa_bilet_iptal) o oturumun baglantisi kapanir.
	d, b3 := o.biletli(t, "Diger")
	c3, _, err := o.masaWS(t, b3)
	if err != nil {
		t.Fatal(err)
	}
	wsGidisDonus(t, c3, "y")
	yaz(t, d.c, &protokol.MasaBiletIptal{Oturum: 2})
	if ke := wsKapanisBekle(t, c3); ke.Code != protokol.KapanisMasaBilet || ke.Reason != "oturum_ayrildi" {
		t.Fatalf("oturum iptali: %v", ke)
	}
	if y := o.istek(t, "GET", "/pwa/ajan/masa/konsol.js", b3, nil, ""); y.StatusCode != 401 {
		t.Fatalf("iptal edilen oturumun bileti 401 almali: %d", y.StatusCode)
	}
}

// guvenliYazici, es zamanli yazilabilen gunluk tamponudur.
type guvenliYazici struct {
	mu sync.Mutex
	b  bytes.Buffer
}

func (g *guvenliYazici) Write(p []byte) (int, error) {
	g.mu.Lock()
	defer g.mu.Unlock()
	return g.b.Write(p)
}

func (g *guvenliYazici) String() string {
	g.mu.Lock()
	defer g.mu.Unlock()
	return g.b.String()
}

func TestMasaGunlukBileteYazmaz(t *testing.T) {
	var gunluk guvenliYazici
	o := yeniMasaOrtami(t, func(a *Ayar) { a.Gunluk = log.New(&gunluk, "", 0) })
	a, bilet := o.biletli(t, "Ev PC")
	c, _, err := o.masaWS(t, bilet)
	if err != nil {
		t.Fatal(err)
	}
	wsGidisDonus(t, c, "z")
	c.Close(websocket.StatusNormalClosure, "")
	bekle(t, func() bool { return strings.Contains(gunluk.String(), "masa bağlantısı kapandı") }, "kapanis satiri yazilmadi")
	metin := gunluk.String()
	_, gizli, _ := masaBiletiAyir(bilet)
	if strings.Contains(metin, gizli) || strings.Contains(metin, o.anahtar) {
		t.Fatalf("gunlukte bilet ya da panel anahtari olmamali:\n%s", metin)
	}
	if !strings.Contains(metin, "masa bağlantısı açıldı: "+a.id) || !strings.Contains(metin, "masa bileti verildi: "+a.id) {
		t.Fatalf("acilis satirlari:\n%s", metin)
	}
}
