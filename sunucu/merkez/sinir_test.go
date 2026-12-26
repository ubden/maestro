package merkez

import (
	"bufio"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io/fs"
	"net"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/coder/websocket"

	"github.com/ubden/maestro/protokol"
)

// Bir IPv6 kullanicisinin elinde en az bir /64 vardir; icinde adres
// degistirmek siniri sifirlamamali.
func TestHizSiniriIPv6Onegi(t *testing.T) {
	h := yeniHizSiniri(2, time.Minute, yeniSaat().simdi)
	if !h.izinVer("2001:db8:1:2::1") || !h.izinVer("2001:db8:1:2:ffff::9") {
		t.Fatal("ilk iki istek kabul edilmeli")
	}
	if h.izinVer("2001:db8:1:2:abcd::5") {
		t.Fatal("ayni /64 ayni sayacta olmali")
	}
	if !h.izinVer("2001:db8:1:3::1") {
		t.Fatal("baska /64 etkilenmemeli")
	}
	// IPv4 ve IPv6'ya gomulu IPv4 ayni adrestir; komsu adres degildir.
	if !h.izinVer("192.0.2.1") || !h.izinVer("::ffff:192.0.2.1") || h.izinVer("192.0.2.1") {
		t.Fatal("gomulu IPv4 ayni sayacta olmali")
	}
	if !h.izinVer("192.0.2.2") {
		t.Fatal("komsu IPv4 etkilenmemeli")
	}
}

// Buyuyen harita her istekte taranmaz: saniyede en cok bir tarama.
func TestHizSiniriTaramaSikligi(t *testing.T) {
	s := yeniSaat()
	h := yeniHizSiniri(5, time.Minute, s.simdi)
	for i := range 5000 {
		h.izinVer(fmt.Sprint("k", i))
	}
	s.ilerlet(2 * time.Minute)
	h.izinVer("a") // tarar: eskiler gider
	if len(h.kayit) != 1 {
		t.Fatalf("bosalmis anahtarlar silinmeli: %d", len(h.kayit))
	}
	for i := range 5000 {
		h.kayit[fmt.Sprint("k", i)] = nil
	}
	h.izinVer("b")
	if len(h.kayit) < 5000 {
		t.Fatalf("ayni saniyede ikinci tarama olmamali: %d", len(h.kayit))
	}
	s.ilerlet(time.Second)
	h.izinVer("c")
	if len(h.kayit) != 3 {
		t.Fatalf("bir saniye sonra taranmali: %d", len(h.kayit))
	}
}

// Cok adresli biri kod tahminini surdureremez: basarisiz denemelerin toplami da
// sinirlidir. Basarili kayit tavana sayilmaz.
func TestKayitToplamTavani(t *testing.T) {
	s := yeniSaat()
	m := sinamaMerkezi(t, func(a *Ayar) { a.Simdi = s.simdi })
	dene := func(kod string, i int) int {
		return istekYap(m, "POST", "/kayit", protokol.KayitIstegi{Kod: kod}, nil, fmt.Sprintf("10.1.%d.%d:5000", i/250, i%250)).Code
	}
	for i := range kayitHataSiniri {
		if kod := dene("AAAAAAAA", i); kod != 403 {
			t.Fatalf("%d. deneme 403 beklenirdi: %d", i+1, kod)
		}
	}
	if kod := dene("AAAAAAAA", 5000); kod != 429 {
		t.Fatalf("tavan dolunca 429 beklenirdi: %d", kod)
	}
	s.ilerlet(61 * time.Second)
	kaydet(t, m, "Ev PC", "")
	if kod := dene("AAAAAAAA", 5001); kod != 403 {
		t.Fatalf("pencere gecince istek kabul edilmeli: %d", kod)
	}
}

func TestIstemciIPBasligi(t *testing.T) {
	kayitDurumu := func(m *Merkez, baslik map[string]string) int {
		return istekYap(m, "POST", "/kayit", protokol.KayitIstegi{Kod: "AAAAAAAA"}, baslik, "192.0.2.7:5000").Code
	}
	// Bos ayar: vekil yok; istemcinin uydurdugu baslik siniri asirmaz.
	m := sinamaMerkezi(t, func(a *Ayar) { a.IstemciIPBasligi = "" })
	for i := range kayitSiniri {
		if kod := kayitDurumu(m, map[string]string{"Cf-Connecting-Ip": fmt.Sprintf("203.0.113.%d", i)}); kod != 403 {
			t.Fatalf("%d. istek 403 beklenirdi: %d", i+1, kod)
		}
	}
	if kod := kayitDurumu(m, map[string]string{"Cf-Connecting-Ip": "203.0.113.99"}); kod != 429 {
		t.Fatalf("bos ayarda baslik yok sayilmali: %d", kod)
	}
	// Baska vekilin basligi; adres olmayan ya da iki kez gelen deger sayilmaz.
	m = sinamaMerkezi(t, func(a *Ayar) { a.IstemciIPBasligi = "x-real-ip" })
	r := httptest.NewRequest("GET", "/", nil)
	r.RemoteAddr = "192.0.2.7:5000"
	for _, d := range []struct {
		deger []string
		bek   string
	}{
		{nil, "192.0.2.7"},
		{[]string{"203.0.113.5"}, "203.0.113.5"},
		{[]string{"2001:db8::1"}, "2001:db8::1"},
		{[]string{"203.0.113.5, 203.0.113.6"}, "192.0.2.7"},
		{[]string{"203.0.113.5", "203.0.113.6"}, "192.0.2.7"},
		{[]string{"x\nSAHTE"}, "192.0.2.7"},
	} {
		r.Header["X-Real-Ip"] = d.deger
		if g := m.istemciIP(r); g != d.bek {
			t.Errorf("%q: %q (beklenen %q)", d.deger, g, d.bek)
		}
	}
	// O basligi tasiyan istek vekilden gelmistir: yerel uclara giremez.
	b := m.yerelBaslik()
	b["X-Real-Ip"] = "127.0.0.1"
	if w := istekYap(m, "GET", "/yerel/ajanlar", nil, b, ""); w.Code != 403 {
		t.Fatalf("vekilden gelen istek yerel uca giremez: %d", w.Code)
	}
	if _, err := Yeni(Ayar{VeriDizini: t.TempDir(), IstemciIPBasligi: "X Real:Ip"}); err == nil {
		t.Fatal("gecersiz baslik adi reddedilmeli")
	}
}

// Kodu olmayan biri govdeyi damlatarak baglanti tutamaz.
func TestYavasKayitGovdesiKesilir(t *testing.T) {
	m := sinamaMerkezi(t, func(a *Ayar) { a.KayitOkumaSuresi = 200 * time.Millisecond })
	s := httptest.NewServer(m.Isleyici())
	defer s.Close()
	c, err := net.Dial("tcp", s.Listener.Addr().String())
	if err != nil {
		t.Fatal(err)
	}
	defer c.Close()
	fmt.Fprintf(c, "POST /kayit HTTP/1.1\r\nHost: x\r\nContent-Type: application/json\r\nContent-Length: 1000\r\n\r\n{\"kod\":")
	basla := time.Now()
	_ = c.SetReadDeadline(basla.Add(5 * time.Second))
	y, err := http.ReadResponse(bufio.NewReader(c), nil)
	if err != nil {
		var zaman net.Error
		if errors.As(err, &zaman) && zaman.Timeout() {
			t.Fatal("yavas govde kesilmedi")
		}
		return // baglanti yanitsiz kapandi: o da olur
	}
	y.Body.Close()
	if y.StatusCode != 400 || time.Since(basla) > 4*time.Second {
		t.Fatalf("%d, %s", y.StatusCode, time.Since(basla))
	}
}

// Kimlik, durum denetimi ile baglantinin haritaya girmesi arasinda iptal
// edilirse baglanti acik kalmaz.
func TestIptalBaglanirkenKacmaz(t *testing.T) {
	o := yeniKopmaOrtami(t)
	a := kaydet(t, o.m, "Ev PC", "")
	o.m.sinamaBaglanirken = func() {
		if err := o.m.ajanIptalEt(o.m.depo.bul(a.AjanID)); err != nil {
			t.Error(err)
		}
	}
	c, _, err := wsBaglan(t, o.sunucu.URL, a.AjanID, a.Belirtec)
	if err != nil {
		t.Fatal(err)
	}
	defer c.CloseNow()
	yaz(t, c, &protokol.Merhaba{Surum: "s", Protokol: 1, Bilgi: protokol.Bilgi{OS: "windows", Host: "PC-1"}})
	ctx, iptal := context.WithTimeout(context.Background(), 5*time.Second)
	defer iptal()
	if _, veri, err := c.Read(ctx); websocket.CloseStatus(err) != protokol.KapanisIptal {
		t.Fatalf("iptal kapanisi beklenirdi: %s %v", veri, err)
	}
	bekle(t, func() bool { return o.m.baglantiBul(a.AjanID) == nil }, "baglanti haritada kalmamali")
	if o.z.bekleyen() != 0 {
		t.Fatal("iptal edilen ajan icin kopma sayaci kurulmamali")
	}
}

// Degismeyen bilgi diske yazilmaz; sik gelen bilgi saniyede bir yazilir ve
// sonuncusu kaybolmaz.
func TestBilgiYazimiSinirli(t *testing.T) {
	o := yeniKopmaOrtami(t)
	a := kaydet(t, o.m, "Ev PC", "")
	c := o.baglan(t, a)
	defer c.CloseNow()
	yaz(t, c, &protokol.BilgiMesaji{Bilgi: protokol.Bilgi{OS: "windows", Host: "bir"}})
	if _, ok := o.olayBekle(t, protokol.OlayBilgiDegisti, 3*time.Second); !ok {
		t.Fatal("ilk bilgi hemen yazilmali")
	}
	time.Sleep(bilgiAraligi + 100*time.Millisecond)
	dosya := filepath.Join(o.m.ayar.VeriDizini, AjanlarDosyasi)
	if err := os.Remove(dosya); err != nil {
		t.Fatal(err)
	}
	yaz(t, c, &protokol.BilgiMesaji{Bilgi: protokol.Bilgi{OS: "windows", Host: "bir"}})
	yaz(t, c, &protokol.Veda{Neden: "isaret"})
	if _, ok := o.olayBekle(t, protokol.OlayVeda, 3*time.Second); !ok {
		t.Fatal("veda gelmedi")
	}
	if _, err := os.Stat(dosya); !errors.Is(err, fs.ErrNotExist) {
		t.Fatalf("ayni bilgi yeniden yazildi: %v", err)
	}

	time.Sleep(bilgiAraligi + 100*time.Millisecond)
	for i := range 20 {
		yaz(t, c, &protokol.BilgiMesaji{Bilgi: protokol.Bilgi{OS: "windows", Host: fmt.Sprint("h", i)}})
	}
	bekle(t, func() bool { return o.m.depo.bul(a.AjanID).Bilgi.Host == "h19" }, "son bilgi kaybolmamali")
	n := 0
	for {
		if _, ok := o.olayBekle(t, protokol.OlayBilgiDegisti, 200*time.Millisecond); !ok {
			break
		}
		n++
	}
	if n != 2 {
		t.Fatalf("20 bilgi icin 2 yazma beklenirdi: %d", n)
	}
	ham, err := os.ReadFile(dosya)
	if err != nil || !strings.Contains(string(ham), `"h19"`) || !json.Valid(ham) {
		t.Fatalf("diskteki kayit: %v %s", err, ham)
	}
}
