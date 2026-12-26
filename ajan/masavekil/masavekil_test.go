package masavekil

import (
	"bufio"
	"context"
	"crypto/tls"
	"crypto/x509"
	"errors"
	"fmt"
	"io"
	"net"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/coder/websocket"

	"github.com/ubden/maestro/protokol"
)

// merkezIstegi, sahte merkezin aldigi tek istektir.
type merkezIstegi struct {
	yontem, hedef string
	baslik        http.Header
}

// sahteMerkez, merkezin /pwa/ajan/masa/* ucunun yerine gecer: bileti
// gecerli kume ile denetler, istekleri kaydeder, /ws'de yanki yapar.
type sahteMerkez struct {
	srv     *httptest.Server
	mu      sync.Mutex
	gecerli map[string]bool
	ist     []merkezIstegi
	ozel    map[string]http.HandlerFunc // yola ozel yanit (biletten sonra)
}

func merkezIsleyici(m *sahteMerkez) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		kalan, ok := strings.CutPrefix(r.URL.Path, "/pwa/ajan/masa")
		if !ok {
			http.NotFound(w, r)
			return
		}
		m.mu.Lock()
		m.ist = append(m.ist, merkezIstegi{yontem: r.Method, hedef: r.RequestURI, baslik: r.Header.Clone()})
		gecerli := m.gecerli[r.Header.Get(protokol.BaslikBilet)]
		m.mu.Unlock()
		if !gecerli {
			w.WriteHeader(http.StatusUnauthorized)
			return
		}
		m.mu.Lock()
		oz := m.ozel[kalan]
		m.mu.Unlock()
		if oz != nil {
			oz(w, r)
			return
		}
		if kalan == "/ws" {
			c, err := websocket.Accept(w, r, nil)
			if err != nil {
				return
			}
			defer c.CloseNow()
			c.SetReadLimit(1 << 20)
			for {
				tur, v, err := c.Read(context.Background())
				if err != nil {
					return
				}
				if string(v) == "kapat4011" {
					c.Close(protokol.KapanisMasaBilet, "bilet_suresi_doldu")
					return
				}
				if err := c.Write(context.Background(), tur, append([]byte("yanki:"), v...)); err != nil {
					return
				}
			}
		}
		if kalan == "/yasak" {
			http.NotFound(w, r)
			return
		}
		w.Header().Set("Content-Type", "text/plain; charset=utf-8")
		w.Header().Set("Set-Cookie", "merkez=1")
		w.Header().Set("X-Gizli", "x")
		fmt.Fprintf(w, "%s %s", r.Method, kalan+"?"+r.URL.RawQuery)
	})
}

func yeniSahteMerkez(t *testing.T) *sahteMerkez {
	t.Helper()
	m := &sahteMerkez{gecerli: map[string]bool{}}
	m.srv = httptest.NewServer(merkezIsleyici(m))
	t.Cleanup(m.srv.Close)
	return m
}

func (m *sahteMerkez) istekler() []merkezIstegi {
	m.mu.Lock()
	defer m.mu.Unlock()
	return append([]merkezIstegi(nil), m.ist...)
}

func (m *sahteMerkez) sayi() int {
	m.mu.Lock()
	defer m.mu.Unlock()
	return len(m.ist)
}

func (m *sahteMerkez) iptal(bilet string) {
	m.mu.Lock()
	delete(m.gecerli, bilet)
	m.mu.Unlock()
}

// sahteKaynak, her cagrida yeni bilet uretip merkeze gecerli yazar.
type sahteKaynak struct {
	m      *sahteMerkez
	adres  string
	sure   time.Duration
	hata   error
	mu     sync.Mutex
	cagri  []string // yenile degerleri
	sayac  int
	redYen bool // yenilemeyi bilet_gecersiz ile reddet
	// dokunus, biletin DokunusKaniti alanidir.
	dokunus string
}

func (k *sahteKaynak) al(ctx context.Context, yenile string) (Bilet, error) {
	k.mu.Lock()
	defer k.mu.Unlock()
	k.cagri = append(k.cagri, yenile)
	if k.hata != nil {
		return Bilet{}, k.hata
	}
	if yenile != "" && k.redYen {
		return Bilet{}, &BiletHatasi{Kod: protokol.HataBiletGecersiz}
	}
	k.sayac++
	b := fmt.Sprintf("bilet-%d", k.sayac)
	k.m.mu.Lock()
	k.m.gecerli[b] = true
	k.m.mu.Unlock()
	sure := k.sure
	if sure == 0 {
		sure = 10 * time.Minute
	}
	adres := k.adres
	if adres == "" {
		adres = k.m.srv.URL + "/pwa/ajan/"
	}
	return Bilet{Deger: b, Sure: sure, Merkez: adres, DokunusKaniti: k.dokunus}, nil
}

func (k *sahteKaynak) cagrilar() []string {
	k.mu.Lock()
	defer k.mu.Unlock()
	return append([]string(nil), k.cagri...)
}

func vekilKur(t *testing.T, m *sahteMerkez, ayarla ...func(*Ayar, *sahteKaynak)) (*Vekil, *sahteKaynak) {
	t.Helper()
	k := &sahteKaynak{m: m}
	a := Ayar{}
	for _, f := range ayarla {
		f(&a, k)
	}
	a.Bilet = k.al
	v, err := Baslat(a)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { v.Kapat() })
	return v, k
}

// iste, vekile istek yollar (istemci basliklari olduklari gibi).
func iste(t *testing.T, yontem, adres string, baslik map[string]string, govde string) *http.Response {
	t.Helper()
	var r io.Reader
	if govde != "" {
		r = strings.NewReader(govde)
	}
	ist, err := http.NewRequest(yontem, adres, r)
	if err != nil {
		t.Fatal(err)
	}
	for k, v := range baslik {
		if k == "Host" {
			ist.Host = v
			continue
		}
		ist.Header.Set(k, v)
	}
	y, err := http.DefaultTransport.RoundTrip(ist)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { y.Body.Close() })
	return y
}

func govdesi(t *testing.T, y *http.Response) string {
	t.Helper()
	b, _ := io.ReadAll(y.Body)
	return string(b)
}

// hamSatir, istek satirini vekile oldugu gibi yollar.
func hamSatir(t *testing.T, v *Vekil, satir string) int {
	t.Helper()
	c, err := net.Dial("tcp", v.host)
	if err != nil {
		t.Fatal(err)
	}
	defer c.Close()
	_ = c.SetDeadline(time.Now().Add(5 * time.Second))
	fmt.Fprintf(c, "%s\r\nHost: %s\r\nConnection: close\r\n\r\n", satir, v.host)
	y, err := http.ReadResponse(bufio.NewReader(c), nil)
	if err != nil {
		t.Fatalf("%q: %v", satir, err)
	}
	y.Body.Close()
	return y.StatusCode
}

func cerezAl(t *testing.T, y *http.Response) *http.Cookie {
	t.Helper()
	for _, c := range y.Cookies() {
		if c.Name == CerezAdi {
			return c
		}
	}
	t.Fatalf("oturum cerezi konmadi: %v", y.Header.Values("Set-Cookie"))
	return nil
}

func TestVekilAdresVeOnek(t *testing.T) {
	m := yeniSahteMerkez(t)
	v, _ := vekilKur(t, m)
	if !strings.HasPrefix(v.Adres(), "http://127.0.0.1:") || !strings.HasSuffix(v.Adres(), "/") || v.Koken() != "http://"+v.host {
		t.Fatalf("adres: %s koken %s", v.Adres(), v.Koken())
	}
	onek := strings.TrimSuffix(strings.TrimPrefix(v.Adres(), v.Koken()+"/"), "/")
	if len(onek) < 22 || strings.ContainsAny(onek, "/?#%") {
		t.Fatalf("onek en az 128 bit ve URL-guvenli olmali: %q", onek)
	}
	v2, _ := vekilKur(t, m)
	if v2.onek == v.onek || v2.cerez == v.cerez {
		t.Fatal("her acilista onek ve cerez yeni olmali")
	}

	y := iste(t, "GET", v.Adres()+"?masa=1", nil, "")
	if y.StatusCode != 200 || govdesi(t, y) != "GET /?masa=1" {
		t.Fatalf("giris sayfasi: %d", y.StatusCode)
	}
	c := cerezAl(t, y)
	if !c.HttpOnly || c.SameSite != http.SameSiteStrictMode || c.Path != "/" || c.Value != v.cerez {
		t.Fatalf("cerez nitelikleri: %#v", c)
	}
	ist := m.istekler()
	if len(ist) != 1 || ist[0].hedef != "/pwa/ajan/masa/?masa=1" || ist[0].baslik.Get(protokol.BaslikBilet) != "bilet-1" {
		t.Fatalf("merkeze giden: %#v", ist)
	}
	if y := iste(t, "GET", v.Adres()+"konsol.js", nil, ""); y.StatusCode != 200 || govdesi(t, y) != "GET /konsol.js?" {
		t.Fatalf("onekli dosya: %d", y.StatusCode)
	}
	if y.Header.Get("Referrer-Policy") != "no-referrer" {
		t.Fatalf("Referrer-Policy: %v", y.Header)
	}
	onceki := m.sayi()
	for _, adres := range []string{
		v.Koken() + "/konsol.js",
		v.Koken() + "/",
		v.Koken() + "/" + onek,
		v.Koken() + "/" + onek[:len(onek)-1] + "/konsol.js",
		v.Koken() + "/" + onek + "x/konsol.js",
		v.Koken() + "/x" + onek + "/konsol.js",
		v.Koken() + "/api/mcp",
		v.Koken() + "/vad/x.wasm", // cerezsiz
		v.Koken() + "/ws",
	} {
		if y := iste(t, "GET", adres, nil, ""); y.StatusCode != 404 {
			t.Errorf("%s: 404 beklenirdi: %d", adres, y.StatusCode)
		}
	}
	for _, satir := range []string{
		"GET /" + onek + "/../konsol.js HTTP/1.1",
		"GET /" + onek + "/%2e%2e/api/mcp HTTP/1.1",
		"GET /" + onek + "//konsol.js HTTP/1.1",
		"GET /" + onek + `/vad\..\x HTTP/1.1`,
		"GET /" + onek + "/konsol.js?a=%2f HTTP/1.1",
		"GET /" + onek + "/" + strings.Repeat("a", 300) + " HTTP/1.1",
	} {
		if d := hamSatir(t, v, satir); d != 404 {
			t.Errorf("%q: 404 beklenirdi: %d", satir, d)
		}
	}
	if d := hamSatir(t, v, "GET http://"+v.host+"/"+onek+"/ HTTP/1.1"); d != 400 {
		t.Errorf("mutlak bicimli hedef 400 almali: %d", d)
	}
	if m.sayi() != onceki {
		t.Fatalf("reddedilen istekler merkeze gitmemeli: %#v", m.istekler()[onceki:])
	}
}

func TestVekilHostOriginVeYerelOlmayan(t *testing.T) {
	m := yeniSahteMerkez(t)
	v, _ := vekilKur(t, m)
	_, port, _ := net.SplitHostPort(v.host)
	reddet := []map[string]string{
		{"Host": "localhost:" + port},
		{"Host": "evil.example:" + port},
		{"Host": "127.0.0.1:1"},
		{"Host": "127.0.0.1"},
		{"Host": "[::1]:" + port},
		{"Origin": "http://evil.example"},
		{"Origin": "http://127.0.0.1:1"},
		{"Origin": "http://localhost:" + port},
		{"Origin": "null"},
		{"Sec-Fetch-Site": "cross-site"},
		{"Sec-Fetch-Site": "same-site"},
	}
	for _, b := range reddet {
		if y := iste(t, "GET", v.Adres(), b, ""); y.StatusCode != 403 {
			t.Errorf("%v: 403 beklenirdi: %d", b, y.StatusCode)
		}
	}
	if m.sayi() != 0 {
		t.Fatalf("hicbiri merkeze gitmemeli: %d", m.sayi())
	}
	for _, b := range []map[string]string{{"Origin": v.Koken()}, {"Sec-Fetch-Site": "same-origin"}, {"Sec-Fetch-Site": "none"}} {
		if y := iste(t, "GET", v.Adres(), b, ""); y.StatusCode != 200 {
			t.Errorf("%v: 200 beklenirdi: %d", b, y.StatusCode)
		}
	}
	// Geri dongu disindan gelen baglanti (dinleyici 127.0.0.1'e bagli; burada
	// isleyici dogrudan cagrilarak denenir).
	r := httptest.NewRequest("GET", "/"+v.onek+"/", nil)
	r.Host = v.host
	r.RemoteAddr = "192.168.1.20:50000"
	w := httptest.NewRecorder()
	onceki := m.sayi()
	v.ServeHTTP(w, r)
	if w.Code != 403 || m.sayi() != onceki {
		t.Fatalf("yerel olmayan es 403 almali: %d", w.Code)
	}
	if !strings.HasPrefix(v.l.Addr().String(), "127.0.0.1:") {
		t.Fatalf("yalniz 127.0.0.1 dinlenmeli: %s", v.l.Addr())
	}
}

func TestVekilMutlakYollarCerezle(t *testing.T) {
	m := yeniSahteMerkez(t)
	v, _ := vekilKur(t, m)
	cerez := cerezAl(t, iste(t, "GET", v.Adres(), nil, ""))
	ileCerez := map[string]string{"Cookie": CerezAdi + "=" + cerez.Value}
	y := iste(t, "GET", v.Koken()+"/vad/ort.wasm", ileCerez, "")
	if y.StatusCode != 200 || govdesi(t, y) != "GET /vad/ort.wasm?" {
		t.Fatalf("cerezli mutlak yol: %d", y.StatusCode)
	}
	if y := iste(t, "GET", v.Koken()+"/pwa/ikon-192.png", ileCerez, ""); y.StatusCode != 200 {
		t.Fatalf("simge: %d", y.StatusCode)
	}
	onceki := m.sayi()
	for _, d := range []struct {
		yol    string
		baslik map[string]string
	}{
		{"/vad/ort.wasm", map[string]string{"Cookie": CerezAdi + "=yanlis"}},
		{"/vad/ort.wasm", map[string]string{"Cookie": "baska=" + cerez.Value}},
		{"/vad/", ileCerez},
		{"/api/mcp", ileCerez},
		{"/api/stt-token", ileCerez},
		{"/konsol.js", ileCerez},
		{"/wsx", ileCerez},
	} {
		if y := iste(t, "GET", v.Koken()+d.yol, d.baslik, ""); y.StatusCode != 404 {
			t.Errorf("%s %v: 404 beklenirdi: %d", d.yol, d.baslik, y.StatusCode)
		}
	}
	if m.sayi() != onceki {
		t.Fatal("reddedilenler merkeze gitmemeli")
	}

	// Oneksiz WebSocket: cerez + Origin gerekir.
	ctx, iptal := context.WithTimeout(context.Background(), 5*time.Second)
	defer iptal()
	h := http.Header{}
	h.Set("Cookie", CerezAdi+"="+cerez.Value)
	if _, y, err := websocket.Dial(ctx, "ws://"+v.host+"/ws", &websocket.DialOptions{HTTPHeader: h}); err == nil || y == nil || y.StatusCode != 404 {
		t.Fatalf("Origin'siz oneksiz WebSocket 404 almali: %v %v", y, err)
	}
	h2 := http.Header{}
	h2.Set("Origin", v.Koken())
	if _, y, err := websocket.Dial(ctx, "ws://"+v.host+"/ws", &websocket.DialOptions{HTTPHeader: h2}); err == nil || y == nil || y.StatusCode != 404 {
		t.Fatalf("cerezsiz oneksiz WebSocket 404 almali: %v %v", y, err)
	}
	h.Set("Origin", v.Koken())
	c, _, err := websocket.Dial(ctx, "ws://"+v.host+"/ws", &websocket.DialOptions{HTTPHeader: h})
	if err != nil {
		t.Fatalf("cerezli ve Origin'li WebSocket: %v", err)
	}
	defer c.CloseNow()
	if err := c.Write(ctx, websocket.MessageText, []byte("merhaba")); err != nil {
		t.Fatal(err)
	}
	if _, b, err := c.Read(ctx); err != nil || string(b) != "yanki:merhaba" {
		t.Fatalf("yanki: %q %v", b, err)
	}
	ist := m.istekler()
	son := ist[len(ist)-1]
	if son.hedef != "/pwa/ajan/masa/ws" || son.baslik.Get("Cookie") != "" || son.baslik.Get("Origin") != "" || son.baslik.Get(protokol.BaslikBilet) == "" {
		t.Fatalf("merkeze giden WebSocket istegi: %#v", son)
	}
}

func TestVekilBasliklar(t *testing.T) {
	m := yeniSahteMerkez(t)
	v, _ := vekilKur(t, m)
	y := iste(t, "GET", v.Adres()+"app.js", map[string]string{
		"Cookie": CerezAdi + "=x; diger=y", "Authorization": "Bearer z", "Referer": v.Adres(), "Origin": v.Koken(),
		"X-Maestro-Yerel": "sahte", "X-Maestro-Masa": "aj_sahte", "X-Maestro-Bilet": "sahte-bilet", "Cf-Connecting-Ip": "1.1.1.1",
		"X-Forwarded-For": "1.1.1.1", "X-Ozel": "1", "Connection": "X-Ozel", "Accept": "*/*", "User-Agent": "WebView2",
	}, "")
	if y.StatusCode != 200 {
		t.Fatalf("istek: %d", y.StatusCode)
	}
	ist := m.istekler()
	h := ist[len(ist)-1].baslik
	if vs := h.Values(protokol.BaslikBilet); len(vs) != 1 || vs[0] != "bilet-1" {
		t.Fatalf("yalniz vekilin bileti gitmeli: %v", vs)
	}
	for _, ad := range []string{"Cookie", "Authorization", "Referer", "Origin", "X-Maestro-Yerel", "X-Maestro-Masa", "Cf-Connecting-Ip", "X-Forwarded-For", "X-Ozel"} {
		if h.Get(ad) != "" {
			t.Errorf("%s merkeze gitmemeli: %q", ad, h.Get(ad))
		}
	}
	if h.Get("Accept") != "*/*" || h.Get("User-Agent") != "WebView2" {
		t.Fatalf("izinli basliklar: %v", h)
	}
	if strings.Contains(fmt.Sprint(h), v.onek) {
		t.Fatal("gizli onek merkeze gitmemeli")
	}
	for _, c := range y.Cookies() {
		if c.Name != CerezAdi {
			t.Fatalf("merkezin cerezi sayfaya gitmemeli: %v", c)
		}
	}
	if y.Header.Get("X-Gizli") != "" || y.Header.Get("Content-Type") != "text/plain; charset=utf-8" {
		t.Fatalf("yanit basliklari: %v", y.Header)
	}
}

func TestVekilBilet401TazeBiletVeTekrar(t *testing.T) {
	m := yeniSahteMerkez(t)
	v, k := vekilKur(t, m)
	if y := iste(t, "GET", v.Adres(), nil, ""); y.StatusCode != 200 {
		t.Fatal(y.StatusCode)
	}
	m.iptal("bilet-1") // merkez yeniden basladi gibi
	y := iste(t, "GET", v.Adres()+"konsol.js", nil, "")
	if y.StatusCode != 200 {
		t.Fatalf("401'den sonra taze biletle tekrar: %d", y.StatusCode)
	}
	if c := k.cagrilar(); len(c) != 2 || c[1] != "" {
		t.Fatalf("taze bilet (yenileme degil) istenmeli: %q", c)
	}
	// Tekrarlanamayan istek (POST) yeniden denenmez; 401 sayfaya gider, sonraki istek taze bilet alir.
	m.iptal("bilet-2")
	onceki := m.sayi()
	if y := iste(t, "POST", v.Adres()+"api/stt-token", nil, ""); y.StatusCode != 401 {
		t.Fatalf("POST 401 almali: %d", y.StatusCode)
	}
	if m.sayi() != onceki+1 {
		t.Fatalf("POST bir kez gitmeli: %d", m.sayi()-onceki)
	}
	if y := iste(t, "POST", v.Adres()+"api/stt-token", nil, ""); y.StatusCode != 200 {
		t.Fatalf("sonraki POST taze biletle: %d", y.StatusCode)
	}
	// WebSocket el sikismasi da 401'de taze biletle tekrarlanir.
	m.iptal("bilet-3")
	ctx, iptal := context.WithTimeout(context.Background(), 5*time.Second)
	defer iptal()
	c, _, err := websocket.Dial(ctx, "ws://"+v.host+"/"+v.onek+"/ws", nil)
	if err != nil {
		t.Fatalf("WebSocket 401 sonrasi tekrar: %v", err)
	}
	c.CloseNow()
	if n := len(k.cagrilar()); n != 4 {
		t.Fatalf("bilet cagrisi sayisi: %d", n)
	}
}

func TestVekilBiletYenilenir(t *testing.T) {
	m := yeniSahteMerkez(t)
	v, k := vekilKur(t, m, func(a *Ayar, k *sahteKaynak) { k.sure = 1500 * time.Millisecond })
	if y := iste(t, "GET", v.Adres(), nil, ""); y.StatusCode != 200 {
		t.Fatal(y.StatusCode)
	}
	bekleKosul(t, 5*time.Second, func() bool { return v.Durum().Yenileme >= 1 })
	c := k.cagrilar()
	if len(c) < 2 || c[0] != "" || c[1] != "bilet-1" {
		t.Fatalf("yenileme eski bileti vermeli: %q", c)
	}
	d := v.Durum()
	if !d.BiletVar || !d.Calisiyor {
		t.Fatalf("durum: %#v", d)
	}
	if y := iste(t, "GET", v.Adres(), nil, ""); y.StatusCode != 200 {
		t.Fatal(y.StatusCode)
	}
	ist := m.istekler()
	if ist[len(ist)-1].baslik.Get(protokol.BaslikBilet) == "bilet-1" {
		t.Fatal("yenilenen bilet kullanilmali")
	}
	// Yenileme reddedilirse (bilet_gecersiz) taze bilet alinir.
	k.mu.Lock()
	k.redYen = true
	n := len(k.cagri)
	k.mu.Unlock()
	bekleKosul(t, 5*time.Second, func() bool {
		c := k.cagrilar()
		return len(c) >= n+2 && c[len(c)-1] == ""
	})
}

func TestVekilBiletKaynagiHatasi(t *testing.T) {
	m := yeniSahteMerkez(t)
	v, _ := vekilKur(t, m, func(a *Ayar, k *sahteKaynak) {
		k.hata = &BiletHatasi{Kod: protokol.HataMasaKapali, Aciklama: "masa kipi bu ajanda kapalı"}
	})
	y := iste(t, "GET", v.Adres(), nil, "")
	if y.StatusCode != 503 || m.sayi() != 0 {
		t.Fatalf("bilet yoksa 503 ve merkeze istek yok: %d %d", y.StatusCode, m.sayi())
	}
	if d := v.Durum(); d.BiletVar || !strings.Contains(d.SonHata, "masa_kapali") {
		t.Fatalf("durum: %#v", d)
	}
	// HTTPS olmayan, geri dongu disi merkez reddedilir (bilet gonderilmez).
	v2, _ := vekilKur(t, m, func(a *Ayar, k *sahteKaynak) { k.adres = "http://maestro.example/pwa/ajan" })
	if y := iste(t, "GET", v2.Adres(), nil, ""); y.StatusCode != 503 {
		t.Fatalf("duz HTTP uzak merkez reddedilmeli: %d", y.StatusCode)
	}
}

func TestVekilHTTPSSertifikaDogrulanir(t *testing.T) {
	m := &sahteMerkez{gecerli: map[string]bool{}}
	m.srv = httptest.NewTLSServer(merkezIsleyici(m))
	t.Cleanup(m.srv.Close)
	// Varsayilan istemci (sistem kokleri): sinama sertifikasi taninmaz.
	v, _ := vekilKur(t, m)
	if y := iste(t, "GET", v.Adres(), nil, ""); y.StatusCode != 502 {
		t.Fatalf("taninmayan sertifika reddedilmeli: %d", y.StatusCode)
	}
	if m.sayi() != 0 {
		t.Fatal("dogrulanmayan sunucuya istek (bilet) gitmemeli")
	}
	// Sertifikaya guvenen istemciyle gecer.
	havuz := x509.NewCertPool()
	havuz.AddCert(m.srv.Certificate())
	tr := http.DefaultTransport.(*http.Transport).Clone()
	tr.TLSClientConfig = &tls.Config{RootCAs: havuz, MinVersion: tls.VersionTLS12}
	v2, _ := vekilKur(t, m, func(a *Ayar, k *sahteKaynak) { a.HTTP = &http.Client{Transport: tr} })
	if y := iste(t, "GET", v2.Adres(), nil, ""); y.StatusCode != 200 {
		t.Fatalf("guvenilen sertifika: %d", y.StatusCode)
	}
}

func TestVekilWebSocketSinirVeKapanis(t *testing.T) {
	m := yeniSahteMerkez(t)
	v, _ := vekilKur(t, m, func(a *Ayar, k *sahteKaynak) { a.EnCokWS = 2 })
	ctx, iptal := context.WithTimeout(context.Background(), 10*time.Second)
	defer iptal()
	ws := func() (*websocket.Conn, *http.Response, error) {
		return websocket.Dial(ctx, "ws://"+v.host+"/"+v.onek+"/ws", nil)
	}
	c1, _, err := ws()
	if err != nil {
		t.Fatal(err)
	}
	defer c1.CloseNow()
	c2, _, err := ws()
	if err != nil {
		t.Fatal(err)
	}
	defer c2.CloseNow()
	if _, y, err := ws(); err == nil || y == nil || y.StatusCode != 429 {
		t.Fatalf("ucuncu WebSocket 429 almali: %v %v", y, err)
	}
	// Merkez 4011 ile kapatirsa sayfa da 4011 alir.
	if err := c1.Write(ctx, websocket.MessageText, []byte("kapat4011")); err != nil {
		t.Fatal(err)
	}
	_, _, err = c1.Read(ctx)
	var ke websocket.CloseError
	if !errors.As(err, &ke) || ke.Code != protokol.KapanisMasaBilet {
		t.Fatalf("merkezin kapanisi sayfaya gitmeli: %v", err)
	}
	bekleKosul(t, 5*time.Second, func() bool { return v.Durum().WS == 1 })
	// Merkezin reddettigi yol sayfaya ayni durumla doner.
	if _, y, err := websocket.Dial(ctx, "ws://"+v.host+"/"+v.onek+"/yasak", nil); err == nil || y == nil || y.StatusCode != 404 {
		t.Fatalf("merkezin 404'u: %v %v", y, err)
	}
	// Vekil kapaninca acik WebSocket 1001 alir.
	go v.Kapat()
	_, _, err = c2.Read(ctx)
	if websocket.CloseStatus(err) != websocket.StatusGoingAway {
		t.Fatalf("vekil kapaninca 1001: %v", err)
	}
	if d := v.Durum(); d.Calisiyor {
		t.Fatal("kapandiktan sonra calismiyor olmali")
	}
}

func bekleKosul(t *testing.T, sure time.Duration, f func() bool) {
	t.Helper()
	son := time.Now().Add(sure)
	for time.Now().Before(son) {
		if f() {
			return
		}
		time.Sleep(20 * time.Millisecond)
	}
	t.Fatal("kosul saglanmadi")
}

// TestVekilIcerikPolitikasiVeBiletDustu (Asama 7.5): verilen icerik
// politikasi her yanita eklenir (merkezinki yerine); merkez 401 dediginde
// BiletDustu o biletle cagrilir.
func TestVekilIcerikPolitikasiVeBiletDustu(t *testing.T) {
	m := yeniSahteMerkez(t)
	var mu sync.Mutex
	var dusen []string
	v, _ := vekilKur(t, m, func(a *Ayar, k *sahteKaynak) {
		a.IcerikPolitikasi = "default-src 'self'"
		a.BiletDustu = func(d string) { mu.Lock(); dusen = append(dusen, d); mu.Unlock() }
	})
	y := iste(t, "GET", v.Adres(), nil, "")
	if y.StatusCode != 200 || y.Header.Get("Content-Security-Policy") != "default-src 'self'" {
		t.Fatalf("CSP: %d %v", y.StatusCode, y.Header)
	}
	m.iptal("bilet-1")
	if y := iste(t, "GET", v.Adres()+"x.js", nil, ""); y.StatusCode != 200 {
		t.Fatalf("taze biletle: %d", y.StatusCode)
	}
	mu.Lock()
	defer mu.Unlock()
	if len(dusen) != 1 || dusen[0] != "bilet-1" {
		t.Fatalf("BiletDustu: %q", dusen)
	}
}

// TestMerkezGet (Asama 7.5): vekilsiz biletli GET; bilet yalniz baslikta,
// yol denetlenir, duz HTTP yalniz geri donguye.
func TestMerkezGet(t *testing.T) {
	m := yeniSahteMerkez(t)
	k := &sahteKaynak{m: m}
	b, _ := k.al(context.Background(), "")
	y, err := MerkezGet(context.Background(), nil, b, "/masa/ayar")
	if err != nil {
		t.Fatal(err)
	}
	govde, _ := io.ReadAll(y.Body)
	y.Body.Close()
	if y.StatusCode != 200 || string(govde) != "GET /masa/ayar?" {
		t.Fatalf("yanit: %d %q", y.StatusCode, govde)
	}
	son := m.istekler()[len(m.istekler())-1]
	if son.hedef != "/pwa/ajan/masa/masa/ayar" || son.baslik.Get(protokol.BaslikBilet) != b.Deger {
		t.Fatalf("istek: %#v", son)
	}
	if _, err := MerkezGet(context.Background(), nil, b, "/../x"); err == nil {
		t.Fatal("yol gecisi kabul edildi")
	}
	if _, err := MerkezGet(context.Background(), nil, Bilet{Deger: "x", Sure: time.Minute, Merkez: "http://maestro.example/pwa/ajan"}, "/masa/ayar"); err == nil {
		t.Fatal("duz HTTP uzak merkeze gidilmemeli")
	}
	if _, err := MerkezGet(context.Background(), nil, Bilet{}, "/masa/ayar"); err == nil {
		t.Fatal("bos bilet kabul edildi")
	}
}
