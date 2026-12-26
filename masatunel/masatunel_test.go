package masatunel

import (
	"context"
	"errors"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"

	"github.com/coder/websocket"
)

func TestYolGecerli(t *testing.T) {
	gecerli := []string{"/", "/ws", "/app.js", "/vad/ort-wasm-simd-threaded.wasm", "/vad/silero_vad_v5.onnx",
		"/pwa/ikon-192.png", "/api/stt-token", "/masa/", "/masa/karsilama", "/a~b_c-d.e"}
	for _, y := range gecerli {
		if !YolGecerli(y) {
			t.Errorf("gecerli sayilmaliydi: %q", y)
		}
	}
	gecersiz := map[string]string{
		"bos":                  "",
		"bolusuz":              "ws",
		"cift bolu":            "//ws",
		"icte cift bolu":       "/vad//x.wasm",
		"nokta nokta":          "/../yerel/ajanlar",
		"icte nokta nokta":     "/vad/../api/mcp",
		"sonda nokta nokta":    "/vad/..",
		"tek nokta":            "/./ws",
		"gizli dosya":          "/.yerel-anahtar",
		"icte gizli":           "/vad/.git",
		"yuzde nokta":          "/%2e%2e/api/mcp",
		"buyuk yuzde":          "/%2E%2E/api/mcp",
		"kodlu bolu":           "/vad%2f..%2fapi%2fmcp",
		"cift kodlu":           "/%252e%252e/x",
		"ters bolu":            `/vad\..\api`,
		"kodlu ters bolu":      "/vad%5c..%5capi",
		"noktali virgul":       "/ws;x=1",
		"iki nokta":            "/C:/x",
		"bosluk":               "/a b",
		"soru isareti":         "/ws?x",
		"diyez":                "/ws#x",
		"artı":                 "/a+b",
		"utf8":                 "/çay",
		"nul":                  "/a\x00b",
		"satir sonu":           "/a\r\nX-Maestro-Yerel: x",
		"uzun":                 "/" + strings.Repeat("a", EnUzunYol),
		"uzun bolumlu":         strings.Repeat("/ab", EnUzunYol/3+1),
		"mutlak bicim":         "http://evil/ws",
		"at isareti":           "/@evil",
		"yildiz":               "*",
		"kodlu nokta tek":      "/vad/%2e",
		"kodlu bolu sonda":     "/ws%2f",
		"unicode nokta benzer": "/vad/\u2024\u2024/x",
	}
	for ad, y := range gecersiz {
		if YolGecerli(y) {
			t.Errorf("%s: reddedilmeliydi: %q", ad, y)
		}
	}
	if !YolGecerli("/" + strings.Repeat("a", EnUzunYol-1)) {
		t.Error("tam sinirdaki yol gecerli olmali")
	}
}

func TestSorguVeHedef(t *testing.T) {
	for _, s := range []string{"", "masa=1", "a=1&b=x.y", "v=1~2_3-4"} {
		if !SorguGecerli(s) {
			t.Errorf("sorgu gecerli olmali: %q", s)
		}
	}
	for _, s := range []string{"a=%2e", "a=1;b=2", "a b", "x=<s>", "a=1#", strings.Repeat("a", EnUzunSorgu+1), "bilet=x/y", "a=1?b"} {
		if SorguGecerli(s) {
			t.Errorf("sorgu reddedilmeli: %q", s)
		}
	}
	type sonuc struct {
		yol, sorgu string
		ok         bool
	}
	for hedef, beklenen := range map[string]sonuc{
		"/ws":               {"/ws", "", true},
		"/?masa=1":          {"/", "masa=1", true},
		"/a?b?c":            {"/a", "b?c", true},
		"http://h/ws":       {"", "", false},
		"https://h/ws":      {"", "", false},
		"*":                 {"", "", false},
		"//evil.com/x":      {"", "", false},
		"ws":                {"", "", false},
		"/ws#parca":         {"", "", false},
		"":                  {"", "", false},
		"/masa/../yerel/x?": {"/masa/../yerel/x", "", true}, // bolme ok; YolGecerli reddeder
	} {
		y, s, ok := HedefBol(hedef)
		if (sonuc{y, s, ok}) != beklenen {
			t.Errorf("HedefBol(%q) = %q %q %v, beklenen %#v", hedef, y, s, ok, beklenen)
		}
	}
}

func TestBaslikIzinListesi(t *testing.T) {
	kaynak := http.Header{}
	for _, ad := range []string{"Cookie", "Authorization", "Origin", "Referer", "Cf-Connecting-Ip", "Cf-Access-Jwt-Assertion", "Cf-Ray",
		"X-Forwarded-For", "X-Forwarded-Proto", "X-Maestro-Yerel", "X-Maestro-Masa", "X-Maestro-Bilet", "X-Maestro-Ajan",
		"Connection", "Upgrade", "Keep-Alive", "Proxy-Authorization", "Te", "Trailer", "Transfer-Encoding", "Accept-Encoding",
		"Sec-WebSocket-Key", "Sec-WebSocket-Protocol", "Forwarded", "X-Real-Ip", "Host"} {
		kaynak.Set(ad, "x")
	}
	kaynak.Set("Accept", "text/html")
	kaynak.Add("Accept-Language", "tr")
	kaynak.Add("Accept-Language", "en")
	kaynak.Set("Content-Type", "application/json")
	kaynak.Set("Range", "bytes=0-9")
	hedef := http.Header{}
	BaslikKopyala(hedef, kaynak, IstekBasliklari)
	if len(hedef) != 4 || hedef.Get("Accept") != "text/html" || len(hedef.Values("Accept-Language")) != 2 ||
		hedef.Get("Content-Type") != "application/json" || hedef.Get("Range") != "bytes=0-9" {
		t.Fatalf("yalniz izinli basliklar kopyalanmali: %v", hedef)
	}
	yk := http.Header{}
	yk.Set("Set-Cookie", "a=b")
	yk.Set("Location", "http://127.0.0.1:8081/x")
	yk.Set("Server", "aiohttp")
	yk.Set("Connection", "close")
	yk.Set("Content-Type", "text/javascript")
	yk.Set("X-Content-Type-Options", "nosniff")
	yh := http.Header{}
	BaslikKopyala(yh, yk, YanitBasliklari)
	if len(yh) != 2 || yh.Get("Set-Cookie") != "" || yh.Get("Location") != "" {
		t.Fatalf("yanit izin listesi: %v", yh)
	}
}

func TestWebSocketMi(t *testing.T) {
	r := httptest.NewRequest("GET", "/ws", nil)
	r.Header.Set("Upgrade", "WebSocket")
	r.Header.Set("Connection", "keep-alive, Upgrade")
	if !WebSocketMi(r) {
		t.Fatal("el sikisma taninmali")
	}
	r.Method = "POST"
	if WebSocketMi(r) {
		t.Fatal("POST el sikisma degildir")
	}
	r2 := httptest.NewRequest("GET", "/ws", nil)
	r2.Header.Set("Upgrade", "websocket")
	if WebSocketMi(r2) {
		t.Fatal("Connection: upgrade olmadan el sikisma degildir")
	}
}

// --- Aktar ---

// aktarOrtami, a ve b uclarini (istemci taraflari) birbirine aktaran bir sunucudur.
type aktarOrtami struct {
	srv   *httptest.Server
	sonuc chan Sonuc
	iptal chan context.CancelCauseFunc
	sinir Sinir
}

// yeniAktarOrtami: "/a" ve "/b" iki baglanti kabul eder, ikisi de gelince Aktar'i calistirir.
func yeniAktarOrtami(t *testing.T, s Sinir) (*aktarOrtami, *websocket.Conn, *websocket.Conn) {
	t.Helper()
	o := &aktarOrtami{sonuc: make(chan Sonuc, 1), iptal: make(chan context.CancelCauseFunc, 1), sinir: s}
	uclar := make(chan *websocket.Conn, 2)
	aktarimBitti := make(chan struct{})
	o.srv = httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		c, err := websocket.Accept(w, r, nil)
		if err != nil {
			return
		}
		uclar <- c
		if r.URL.Path == "/b" {
			sa := <-uclar
			sb := <-uclar
			if sa == c {
				sa, sb = sb, sa
			}
			// sa: /a'nin, sb: /b'nin sunucu ucu.
			ctx, iptal := context.WithCancelCause(context.Background())
			o.iptal <- iptal
			o.sonuc <- Aktar(ctx, sa, sb, o.sinir)
			close(aktarimBitti)
		} else {
			<-aktarimBitti // /a isleyicisi aktarim bitene dek acik kalir
		}
	}))
	t.Cleanup(o.srv.Close)
	ctx, iptal := context.WithTimeout(context.Background(), 5*time.Second)
	defer iptal()
	a, _, err := websocket.Dial(ctx, o.srv.URL+"/a", nil)
	if err != nil {
		t.Fatal(err)
	}
	time.Sleep(50 * time.Millisecond) // /a once kabul edilsin
	b, _, err := websocket.Dial(ctx, o.srv.URL+"/b", nil)
	if err != nil {
		t.Fatal(err)
	}
	a.SetReadLimit(8 << 20)
	b.SetReadLimit(8 << 20)
	t.Cleanup(func() { a.CloseNow(); b.CloseNow() })
	return o, a, b
}

func (o *aktarOrtami) bitis(t *testing.T) Sonuc {
	t.Helper()
	select {
	case s := <-o.sonuc:
		return s
	case <-time.After(10 * time.Second):
		t.Fatal("aktarim bitmedi")
	}
	return Sonuc{}
}

func oku(t *testing.T, c *websocket.Conn) (websocket.MessageType, string, error) {
	t.Helper()
	ctx, iptal := context.WithTimeout(context.Background(), 5*time.Second)
	defer iptal()
	tur, v, err := c.Read(ctx)
	return tur, string(v), err
}

func yazWS(t *testing.T, c *websocket.Conn, tur websocket.MessageType, v string) {
	t.Helper()
	ctx, iptal := context.WithTimeout(context.Background(), 5*time.Second)
	defer iptal()
	if err := c.Write(ctx, tur, []byte(v)); err != nil {
		t.Fatal(err)
	}
}

func TestAktarIkiYonVeKapanisYayilir(t *testing.T) {
	o, a, b := yeniAktarOrtami(t, Sinir{Nabiz: -1})
	yazWS(t, a, websocket.MessageText, "merhaba")
	if tur, v, err := oku(t, b); err != nil || tur != websocket.MessageText || v != "merhaba" {
		t.Fatalf("a->b: %v %q %v", tur, v, err)
	}
	yazWS(t, b, websocket.MessageBinary, "\x00\x01ikili")
	if tur, v, err := oku(t, a); err != nil || tur != websocket.MessageBinary || v != "\x00\x01ikili" {
		t.Fatalf("b->a: %v %q %v", tur, v, err)
	}
	// a 4321 ile kapatir: b ayni kodu ve nedeni alir.
	go a.Close(4321, "gule gule")
	_, _, err := oku(t, b)
	if websocket.CloseStatus(err) != 4321 {
		t.Fatalf("kapanis kodu yayilmali: %v", err)
	}
	var ke websocket.CloseError
	if !errors.As(err, &ke) || ke.Reason != "gule gule" {
		t.Fatalf("neden yayilmali: %v", err)
	}
	s := o.bitis(t)
	if s.Neden != NedenA || s.Kod != 4321 || s.AB != 1 || s.BA != 1 {
		t.Fatalf("sonuc: %#v", s)
	}
}

func TestAktarIletiSiniri(t *testing.T) {
	o, a, b := yeniAktarOrtami(t, Sinir{IletiSiniri: 1024, Nabiz: -1})
	yazWS(t, a, websocket.MessageText, strings.Repeat("x", 1024)) // tam sinir gecer
	if _, v, err := oku(t, b); err != nil || len(v) != 1024 {
		t.Fatalf("sinirdaki ileti gecmeli: %d %v", len(v), err)
	}
	ctx, iptal := context.WithTimeout(context.Background(), 5*time.Second)
	defer iptal()
	_ = a.Write(ctx, websocket.MessageText, []byte(strings.Repeat("y", 1025)))
	_, _, err := oku(t, b)
	if websocket.CloseStatus(err) != websocket.StatusMessageTooBig {
		t.Fatalf("karsi uc 1009 almali: %v", err)
	}
	if _, _, err := oku(t, a); websocket.CloseStatus(err) != websocket.StatusMessageTooBig {
		t.Fatalf("gonderen 1009 almali: %v", err)
	}
	if s := o.bitis(t); s.Kod != websocket.StatusMessageTooBig {
		t.Fatalf("sonuc: %#v", s)
	}
}

func TestAktarBostaSure(t *testing.T) {
	o, a, b := yeniAktarOrtami(t, Sinir{BostaSure: 400 * time.Millisecond, Nabiz: -1})
	basla := time.Now()
	_, _, err := oku(t, a)
	if websocket.CloseStatus(err) != websocket.StatusGoingAway {
		t.Fatalf("bosta baglanti 1001 ile kapanmali: %v", err)
	}
	if _, _, err := oku(t, b); websocket.CloseStatus(err) != websocket.StatusGoingAway {
		t.Fatalf("iki uc da kapanmali: %v", err)
	}
	if g := time.Since(basla); g < 350*time.Millisecond || g > 5*time.Second {
		t.Fatalf("bosta sure: %v", g)
	}
	if s := o.bitis(t); s.Neden != NedenBosta {
		t.Fatalf("sonuc: %#v", s)
	}
}

func TestAktarBaglamNedeniIleKapanir(t *testing.T) {
	o, a, b := yeniAktarOrtami(t, Sinir{Nabiz: -1})
	iptal := <-o.iptal
	iptal(&Kapanis{Kod: 4011, Aciklama: "bilet_suresi_doldu"})
	for _, c := range []*websocket.Conn{a, b} {
		_, _, err := oku(t, c)
		var ke websocket.CloseError
		if !errors.As(err, &ke) || ke.Code != 4011 || ke.Reason != "bilet_suresi_doldu" {
			t.Fatalf("baglam nedeni iki uca gitmeli: %v", err)
		}
	}
	if s := o.bitis(t); s.Neden != NedenBaglam || s.Kod != 4011 {
		t.Fatalf("sonuc: %#v", s)
	}
}

func TestAktarKopanUc(t *testing.T) {
	o, a, b := yeniAktarOrtami(t, Sinir{Nabiz: -1})
	a.CloseNow() // kapanis cercevesi yok: karsi uca 1001 gider
	_, _, err := oku(t, b)
	if websocket.CloseStatus(err) != websocket.StatusGoingAway {
		t.Fatalf("kopan ucun karsisi 1001 almali: %v", err)
	}
	if s := o.bitis(t); s.Neden != NedenA {
		t.Fatalf("sonuc: %#v", s)
	}
}

// TestAktarSuzgec: suzgec yalniz a'dan b'ye bakar; gecmeyen ileti b'ye gitmez
// ve sayilmaz, yaniti a'ya doner; b'den a'ya giden ileti suzulmez.
func TestAktarSuzgec(t *testing.T) {
	o, a, b := yeniAktarOrtami(t, Sinir{Nabiz: -1, Suz: func(tur websocket.MessageType, veri []byte) (bool, []byte) {
		switch string(veri) {
		case "red":
			return false, []byte("yanit")
		case "sessiz":
			return false, nil
		}
		return true, nil
	}})
	yazWS(t, b, websocket.MessageText, "red")
	if _, v, err := oku(t, a); err != nil || v != "red" {
		t.Fatalf("b->a suzulmemeli: %q %v", v, err)
	}
	yazWS(t, a, websocket.MessageBinary, "red")
	if tur, v, err := oku(t, a); err != nil || tur != websocket.MessageText || v != "yanit" {
		t.Fatalf("suzgecin yaniti a'ya metin olarak donmeli: %v %q %v", tur, v, err)
	}
	yazWS(t, a, websocket.MessageText, "sessiz")
	yazWS(t, a, websocket.MessageText, "gecen")
	if _, v, err := oku(t, b); err != nil || v != "gecen" {
		t.Fatalf("b'ye yalniz gecen ileti gitmeli: %q %v", v, err)
	}
	a.Close(websocket.StatusNormalClosure, "")
	if s := o.bitis(t); s.AB != 1 || s.BA != 1 {
		t.Fatalf("sayac: %#v", s)
	}
}
