package merkez

import (
	"bufio"
	"context"
	"crypto/sha256"
	"encoding/hex"
	"fmt"
	"io"
	"net"
	"net/http"
	"strings"
	"testing"
	"time"

	"github.com/coder/websocket"

	"github.com/ubden/maestro/masatunel"
	"github.com/ubden/maestro/protokol"
)

// Alan adinda Cloudflare Rocket Loader acikken masa sayfasinin HTML'i yolda
// yeniden yazilir (her <script>'in turu degisir, yukleyici /cdn-cgi/'den
// istenir) ve tepsi vekilinin kokeninde hicbir betik calismaz: opak pencere,
// WebSocket yok.
// Merkez masa agacindaki her yanita Cache-Control: no-transform ekler ve
// HTML/JavaScript govdesinin ozetini yollar.

func noTransformVar(h http.Header) bool {
	for _, v := range h.Values("Cache-Control") {
		for _, p := range strings.Split(v, ",") {
			if strings.EqualFold(strings.TrimSpace(p), "no-transform") {
				return true
			}
		}
	}
	return false
}

func TestMasaYanitlariDonusumsuzVeOzetli(t *testing.T) {
	o := yeniMasaOrtami(t)
	_, bilet := o.biletli(t, "Ev PC")

	ozet := func(b []byte) string {
		s := sha256.Sum256(b)
		return "sha256=" + hex.EncodeToString(s[:])
	}
	// HTML ve JavaScript: no-transform ve dogru ozet.
	for yol, govde := range map[string]string{"/pwa/ajan/masa/": "<html>konsol</html>", "/pwa/ajan/masa/konsol.js": "// js", "/pwa/ajan/masa/app.js": "// js"} {
		y := o.istek(t, "GET", yol, bilet, nil, "")
		b, _ := io.ReadAll(y.Body)
		if y.StatusCode != 200 || string(b) != govde {
			t.Fatalf("%s: %d %q", yol, y.StatusCode, b)
		}
		if !noTransformVar(y.Header) {
			t.Errorf("%s: Cache-Control no-transform olmali: %v", yol, y.Header.Values("Cache-Control"))
		}
		if g := y.Header.Get(masatunel.GovdeOzetiBasligi); g != ozet(b) {
			t.Errorf("%s: ozet %q, beklenen %q", yol, g, ozet(b))
		}
	}
	// HEAD: ozet yok, no-transform var.
	if y := o.istek(t, "HEAD", "/pwa/ajan/masa/konsol.js", bilet, nil, ""); y.StatusCode != 200 || !noTransformVar(y.Header) || y.Header.Get(masatunel.GovdeOzetiBasligi) != "" {
		t.Errorf("HEAD: %d %v", y.StatusCode, y.Header)
	}
	// Ozetlenmeyen tur (wasm, JSON): no-transform var, ozet yok; buyuk dosya akar.
	for _, yol := range []string{"/pwa/ajan/masa/vad/buyuk.wasm", "/pwa/ajan/masa/api/stt-token"} {
		yontem := "GET"
		if strings.HasSuffix(yol, "stt-token") {
			yontem = "POST"
		}
		y := o.istek(t, yontem, yol, bilet, map[string]string{"Content-Type": "application/json"}, map[string]string{"POST": "{}"}[yontem])
		_, _ = io.Copy(io.Discard, y.Body)
		if y.StatusCode != 200 || !noTransformVar(y.Header) || y.Header.Get(masatunel.GovdeOzetiBasligi) != "" {
			t.Errorf("%s: %d %v", yol, y.StatusCode, y.Header)
		}
	}
	// Hata yanitlari (merkezin kendi JSON'u ve panelin 404'u) da donusumsuz.
	for _, d := range []struct {
		yol, bilet string
		durum      int
	}{
		{"/pwa/ajan/masa/", "", 401},
		{"/pwa/ajan/masa/", "gecersiz", 401},
		{"/pwa/ajan/masa/yok.js", bilet, 404},
		{"/pwa/ajan/masa/api/mcp", bilet, 404},
		{"/pwa/ajan/masa/..%2f", bilet, 404},
	} {
		y := o.istek(t, "GET", d.yol, d.bilet, nil, "")
		if y.StatusCode != d.durum || !noTransformVar(y.Header) {
			t.Errorf("%s: %d (beklenen %d) %v", d.yol, y.StatusCode, d.durum, y.Header.Values("Cache-Control"))
		}
		if d.durum == 401 && !strings.Contains(strings.Join(y.Header.Values("Cache-Control"), ","), "no-store") {
			t.Errorf("%s: merkezin no-store'u korunmali: %v", d.yol, y.Header.Values("Cache-Control"))
		}
	}
	// WebSocket reddi de donusumsuz.
	ctx, iptal := context.WithTimeout(context.Background(), 5*time.Second)
	defer iptal()
	if _, y, err := websocket.Dial(ctx, o.sunucu.URL+"/pwa/ajan/masa/ws", nil); err == nil || y == nil || y.StatusCode != 401 || !noTransformVar(y.Header) {
		t.Fatalf("biletsiz WebSocket: %v %v", y, err)
	}
}

// TestMasaCloudflareBicimliWebSocket, Cloudflare Tunnel'in (cloudflared)
// merkeze getirdigi el sikismasi bicimidir: HTTP/1.1, kucuk harfli
// Connection/Upgrade degerleri, Cf-* ve X-Forwarded-* basliklari. El
// sikismasi kabul edilmeli, Cf-* basliklari panele gitmemeli, 101'den
// sonra aktarim calismali.
func TestMasaCloudflareBicimliWebSocket(t *testing.T) {
	o := yeniMasaOrtami(t)
	_, bilet := o.biletli(t, "Ev PC")
	c, err := net.Dial("tcp", strings.TrimPrefix(o.sunucu.URL, "http://"))
	if err != nil {
		t.Fatal(err)
	}
	defer c.Close()
	_ = c.SetDeadline(time.Now().Add(10 * time.Second))
	fmt.Fprintf(c, "GET /pwa/ajan/masa/ws HTTP/1.1\r\nHost: maestro.ornek.com\r\nconnection: upgrade\r\nupgrade: websocket\r\n"+
		"sec-websocket-version: 13\r\nsec-websocket-key: dGhlIHNhbXBsZSBub25jZQ==\r\n%s: %s\r\n"+
		"Cf-Connecting-Ip: 203.0.113.7\r\nCf-Ray: a62565d2a80f158b-IST\r\nCf-Ipcountry: TR\r\nCf-Visitor: {\"scheme\":\"https\"}\r\n"+
		"Cdn-Loop: cloudflare; loops=1\r\nX-Forwarded-For: 203.0.113.7\r\nX-Forwarded-Proto: https\r\nAccept-Encoding: gzip, br\r\n"+
		"User-Agent: Go-http-client/1.1\r\n\r\n", protokol.BaslikBilet, bilet)
	br := bufio.NewReader(c)
	y, err := http.ReadResponse(br, nil)
	if err != nil {
		t.Fatal(err)
	}
	if y.StatusCode != http.StatusSwitchingProtocols {
		b, _ := io.ReadAll(y.Body)
		t.Fatalf("Cloudflare bicimli el sikismasi 101 almali: %d %s", y.StatusCode, b)
	}
	// Maskeli tek metin cercevesi ("abc"), yanki "yanki:abc" gelmeli.
	maske := [4]byte{1, 2, 3, 4}
	veri := []byte("abc")
	cerceve := []byte{0x81, 0x80 | byte(len(veri)), maske[0], maske[1], maske[2], maske[3]}
	for i, b := range veri {
		cerceve = append(cerceve, b^maske[i%4])
	}
	if _, err := c.Write(cerceve); err != nil {
		t.Fatal(err)
	}
	bas := make([]byte, 2)
	if _, err := io.ReadFull(br, bas); err != nil {
		t.Fatal(err)
	}
	yuk := make([]byte, int(bas[1]&0x7f))
	if _, err := io.ReadFull(br, yuk); err != nil {
		t.Fatal(err)
	}
	if bas[0] != 0x81 || string(yuk) != "yanki:abc" {
		t.Fatalf("aktarim: %x %q", bas, yuk)
	}
	ist := o.panel.istekler()
	h := ist[len(ist)-1].baslik
	for _, ad := range []string{"Cf-Connecting-Ip", "Cf-Ray", "Cf-Ipcountry", "Cf-Visitor", "Cdn-Loop", "X-Forwarded-For", "X-Forwarded-Proto", protokol.BaslikBilet} {
		if h.Get(ad) != "" {
			t.Errorf("%s panele gitmemeli", ad)
		}
	}
}
