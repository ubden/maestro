//go:build windows && amd64

package masa

import (
	"errors"
	"fmt"
	"net"
	"net/http"
	"os"
	"strings"
	"sync/atomic"
	"testing"
	"time"

	"golang.org/x/sys/windows"
)

// TestCalismaZamaniYok: olmayan sabit surum klasorunde Turkce hata.
func TestCalismaZamaniYok(t *testing.T) {
	_, err := CalismaZamaniSurumu(`C:\olmayan\webview2-klasoru`)
	if !errors.Is(err, ErrCalismaZamaniYok) {
		t.Fatalf("ErrCalismaZamaniYok bekleniyordu: %v", err)
	}
	if _, err := Yeni(Ayar{Adres: "http://127.0.0.1:1/", VeriKlasoru: t.TempDir(), TarayiciKlasoru: `C:\olmayan\webview2-klasoru`}); !errors.Is(err, ErrCalismaZamaniYok) {
		t.Fatalf("Yeni: ErrCalismaZamaniYok bekleniyordu: %v", err)
	}
}

// TestGizliPencereIleti, gizli pencerede sayfa yukler, iki yonlu ileti ve
// betik calistirmayi dener. Ekranda pencere gostermez ama WebView2 ve bir
// masaustu oturumu ister; MAESTRO_MASA_SINAMA=1 ile acilir.
func TestGizliPencereIleti(t *testing.T) {
	if os.Getenv("MAESTRO_MASA_SINAMA") == "" {
		t.Skip("MAESTRO_MASA_SINAMA=1 verilmedi (WebView2 ve masaüstü oturumu gerekir)")
	}
	l, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	defer l.Close()
	go http.Serve(l, http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "text/html; charset=utf-8")
		fmt.Fprint(w, `<!doctype html><script>
window.chrome.webview.addEventListener("message", e => window.chrome.webview.postMessage({t: "yanit", veri: e.data}));
window.chrome.webview.postMessage({t: "hazir", veri: {guvenli: window.isSecureContext}});
</script>`)
	}))
	koken := "http://" + l.Addr().String()
	p, err := Yeni(Ayar{Adres: koken + "/", VeriKlasoru: t.TempDir(), MedyaKokenleri: []string{koken}, Gizli: true})
	if err != nil {
		t.Fatal(err)
	}
	defer p.Kapat()
	gelen := make(chan Ileti, 4)
	p.IletiIsleyici(func(i Ileti) { gelen <- i })
	bekle := func(tur string) Ileti {
		t.Helper()
		for {
			select {
			case i := <-gelen:
				if i.T == tur {
					return i
				}
			case <-time.After(20 * time.Second):
				t.Fatalf("%q iletisi gelmedi", tur)
			}
		}
	}
	h := bekle("hazir")
	if string(h.Veri) != `{"guvenli":true}` {
		t.Errorf("güvenli bağlam: %s", h.Veri)
	}
	if err := p.Gonder("yanki", map[string]int{"n": 7}); err != nil {
		t.Fatal(err)
	}
	if y := bekle("yanit"); string(y.Veri) != `{"t":"yanki","veri":{"n":7}}` {
		t.Errorf("yankı: %s", y.Veri)
	}
	if s, err := p.Calistir("6*7"); err != nil || s != "42" {
		t.Errorf("Calistir: %q %v", s, err)
	}
	if err := p.Kapat(); err != nil {
		t.Fatal(err)
	}
	select {
	case <-p.Bitti():
	default:
		t.Error("Kapat sonrası Bitti kapanmadı")
	}
	if err := p.Goster(); !errors.Is(err, ErrKapali) {
		t.Errorf("kapalı pencerede Goster: %v", err)
	}
}

// TestGezintiKisitiBetikVeIsNesnesi (Asama 7.5): izinli kokenden baska yere
// ust duzey gezinti, iframe gezintisi ve yeni pencere engellenir (yabanci
// sunucuya hic istek gitmez); belge betigi sayfanin betiginden once calisir;
// tarayici ve alt surecleri is nesnesindedir ve Kapat donunce hicbiri
// yasamaz. MAESTRO_MASA_SINAMA=1 ister.
func TestGezintiKisitiBetikVeIsNesnesi(t *testing.T) {
	if os.Getenv("MAESTRO_MASA_SINAMA") == "" {
		t.Skip("MAESTRO_MASA_SINAMA=1 verilmedi (WebView2 ve masaüstü oturumu gerekir)")
	}
	var yabanciIstek atomic.Int32
	yl, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	defer yl.Close()
	go http.Serve(yl, http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		yabanciIstek.Add(1)
		t.Logf("%s yabanci istek: %s %s (Sec-Fetch-Dest %s, Cookie %q)", time.Now().Format("15:04:05.000"), r.Method, r.URL, r.Header.Get("Sec-Fetch-Dest"), r.Header.Get("Cookie"))
		fmt.Fprint(w, "yabanci")
	}))
	yabanci := "http://" + yl.Addr().String()
	l, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	defer l.Close()
	go http.Serve(l, http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "text/html; charset=utf-8")
		// Masa vekilinin koydugu turden icerik politikasi: alt kaynaklar
		// (iframe, resim, fetch) yalniz kendi kokenine (ust duzey gezinti
		// CSP disindadir; onu pencere engeller).
		w.Header().Set("Content-Security-Policy", "default-src 'self'; script-src 'self' 'unsafe-inline'; frame-src 'self'")
		fmt.Fprintf(w, `<!doctype html><script>
const Y = %q;
window.chrome.webview.addEventListener("message", e => {
  const t = e.data.t;
  if (t === "git") location.href = Y + "/ust";
  if (t === "cerceve") { const f = document.createElement("iframe"); f.src = Y + "/cerceve"; document.body.append(f); }
  if (t === "ac") window.open(Y + "/yeni");
  if (t === "alt") { const i = new Image(); i.src = Y + "/resim.png"; fetch(Y + "/getir").then(r => r.text().then(x => window.chrome.webview.postMessage({t: "getir", veri: {durum: r.status, govde: x}}))).catch(e => window.chrome.webview.postMessage({t: "getir", veri: {hata: String(e)}})); }
});
window.chrome.webview.postMessage({t: "hazir", veri: {betik: window.__masaBetik || 0}});
</script>`, yabanci)
	}))
	koken := "http://" + l.Addr().String()
	p, err := Yeni(Ayar{Adres: koken + "/", VeriKlasoru: t.TempDir(), GezintiKokenleri: []string{koken}, Gizli: true,
		BelgeBetikleri: []string{`if (window.top === window) window.__masaBetik = 7;`}})
	if err != nil {
		t.Fatal(err)
	}
	defer p.Kapat()
	gelen := make(chan Ileti, 8)
	engel := make(chan Engel, 8)
	p.IletiIsleyici(func(i Ileti) { gelen <- i })
	p.EngelIsleyici(func(e Engel) { engel <- e })
	select {
	case i := <-gelen:
		if i.T != "hazir" || string(i.Veri) != `{"betik":7}` {
			t.Fatalf("hazir: %s %s (belge betigi sayfadan once calismali)", i.T, i.Veri)
		}
	case <-time.After(20 * time.Second):
		t.Fatal("sayfa hazir demedi")
	}
	engelBekle := func(tur string) {
		t.Helper()
		son := time.After(10 * time.Second)
		for {
			select {
			case e := <-engel:
				t.Logf("%s engel: %+v", time.Now().Format("15:04:05.000"), e)
				if !strings.HasPrefix(e.Adres, yabanci) {
					t.Fatalf("%s engeli: %+v", tur, e)
				}
				if e.Tur == tur {
					return
				}
			case <-son:
				t.Fatalf("%s engellenmedi", tur)
			}
		}
	}
	for _, d := range []struct{ ileti, tur string }{{"git", "gezinti"}, {"ac", "yeni_pencere"}} {
		if err := p.Gonder(d.ileti, nil); err != nil {
			t.Fatal(err)
		}
		engelBekle(d.tur)
	}
	// Alt kaynaklar (iframe, resim, fetch) icerik politikasiyla yabanci
	// yerel porta hic cikmaz.
	for _, ileti := range []string{"cerceve", "alt"} {
		if err := p.Gonder(ileti, nil); err != nil {
			t.Fatal(err)
		}
	}
	time.Sleep(700 * time.Millisecond)
	for len(gelen) > 0 {
		i := <-gelen
		t.Logf("sayfa: %s %s", i.T, i.Veri)
	}
	if n := yabanciIstek.Load(); n != 0 {
		t.Fatalf("yabanci sunucuya %d istek gitti", n)
	}
	if s, err := p.Calistir("location.origin"); err != nil || s != `"`+koken+`"` {
		t.Fatalf("sayfa yerinde kalmali: %s %v", s, err)
	}
	pid, _ := p.TarayiciPID()
	surecler := p.Surecler()
	bulundu := false
	for _, s := range surecler {
		bulundu = bulundu || s == pid
	}
	if pid == 0 || !bulundu || len(surecler) < 2 {
		t.Fatalf("is nesnesi: tarayici %d, surecler %v", pid, surecler)
	}
	if err := p.TiklanabilirBolgeler(1, []Bolge{{X: 1, Y: 1, Genislik: 10, Yukseklik: 10}}); err != nil || p.BolgeIzlemi().Bolge != 1 {
		t.Fatalf("bolge: %v %+v", err, p.BolgeIzlemi())
	}
	if err := p.TiklanabilirBolgeler(1, nil); err != nil || p.BolgeIzlemi().Bolge != 0 {
		t.Fatalf("bolge temizle: %v %+v", err, p.BolgeIzlemi())
	}
	if err := p.Kapat(); err != nil {
		t.Fatal(err)
	}
	for _, s := range surecler {
		if h, err := windows.OpenProcess(windows.SYNCHRONIZE, false, s); err == nil {
			olay, _ := windows.WaitForSingleObject(h, 0)
			windows.CloseHandle(h)
			if olay == uint32(windows.WAIT_TIMEOUT) {
				t.Errorf("Kapat sonrasi WebView2 sureci yasiyor: %d", s)
			}
		}
	}
}
