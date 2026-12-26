package sinama

import (
	"bytes"
	"context"
	"encoding/json"
	"net/http"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/coder/websocket"

	"github.com/ubden/maestro/protokol"
)

// sahteAjan, merkeze ham WebSocket ile baglanan, bilgisini (aglarini) sinamanin
// belirledigi ajandir. wol gorevini yalniz kaydeder ve basariyla yanitlar.
type sahteAjan struct {
	t      *testing.T
	o      *ortam
	kimlik protokol.KayitYaniti
	bilgi  protokol.Bilgi

	mu         sync.Mutex
	wollar     []protokol.WolArg
	wolGelince func(protokol.WolArg)
	iptal      context.CancelFunc
	bitti      chan struct{}
}

func kartTanimi(ad, mac, ip, cidr string, kablolu bool) protokol.AgArayuzu {
	return protokol.AgArayuzu{Ad: ad, Mac: mac, IP: ip, CIDR: cidr, Kablolu: &kablolu}
}

// sahteAjanKaydet, eslestirme koduyla (bilgisi elle verilmis) ajan kaydeder.
func (o *ortam) sahteAjanKaydet(ad string, bilgi protokol.Bilgi) *sahteAjan {
	o.t.Helper()
	ham, _ := json.Marshal(protokol.KayitIstegi{Kod: o.kodAl(ad), Bilgi: bilgi})
	yanit, err := http.Post(o.sunucu.URL+"/kayit", "application/json", bytes.NewReader(ham))
	if err != nil {
		o.t.Fatal(err)
	}
	a := &sahteAjan{t: o.t, o: o, bilgi: bilgi}
	jsonAl(o.t, yanit, &a.kimlik)
	o.t.Cleanup(a.kopar)
	return a
}

func (a *sahteAjan) baglan() {
	a.t.Helper()
	baslik := http.Header{}
	baslik.Set("Authorization", "Bearer "+a.kimlik.Belirtec)
	baslik.Set(protokol.BaslikAjan, a.kimlik.AjanID)
	ctx, iptal := context.WithCancel(context.Background())
	c, _, err := websocket.Dial(ctx, a.o.sunucu.URL+"/ws", &websocket.DialOptions{HTTPHeader: baslik})
	if err != nil {
		iptal()
		a.t.Fatalf("sahte ajan baglanamadi: %v", err)
	}
	yaz := func(m protokol.Mesaj) {
		veri, _ := protokol.Kodla(m)
		wctx, wi := context.WithTimeout(ctx, 5*time.Second)
		_ = c.Write(wctx, websocket.MessageText, veri)
		wi()
	}
	yaz(&protokol.Merhaba{Surum: "sahte", Protokol: protokol.ProtokolSurumu, Bilgi: a.bilgi})
	if _, _, err := c.Read(ctx); err != nil {
		iptal()
		a.t.Fatalf("hosgeldin gelmedi: %v", err)
	}
	a.mu.Lock()
	a.iptal = iptal
	a.bitti = make(chan struct{})
	bitti := a.bitti
	a.mu.Unlock()
	go func() {
		t := time.NewTicker(300 * time.Millisecond)
		defer t.Stop()
		for {
			select {
			case <-ctx.Done():
				return
			case <-t.C:
				yaz(&protokol.Nabiz{})
			}
		}
	}()
	go func() {
		defer close(bitti)
		defer c.CloseNow()
		for {
			_, veri, err := c.Read(ctx)
			if err != nil {
				return
			}
			m, err := protokol.Coz(veri)
			if err != nil {
				continue
			}
			g, ok := m.(*protokol.GorevMesaji)
			if !ok {
				continue
			}
			if g.Tur != protokol.TurWol {
				yaz(&protokol.Bitti{Gorev: g.Gorev, Kod: -1, Hata: protokol.HataDesteklenmiyor})
				continue
			}
			var w protokol.WolArg
			json.Unmarshal(g.Arg, &w)
			a.mu.Lock()
			a.wollar = append(a.wollar, w)
			geri := a.wolGelince
			a.mu.Unlock()
			sonuc, _ := json.Marshal(protokol.WolSonuc{Hedefler: []string{w.Yayin}, PaketSayisi: 3})
			yaz(&protokol.Cikti{Gorev: g.Gorev, Akis: protokol.AkisOut, Veri: "sihirli paket gönderildi: " + w.Mac + "\n"})
			yaz(&protokol.Bitti{Gorev: g.Gorev, Kod: 0, Sonuc: sonuc})
			if geri != nil {
				go geri(w)
			}
		}
	}()
	a.o.cevrimiciBekle(a.kimlik.AjanID, true)
}

func (a *sahteAjan) kopar() {
	a.mu.Lock()
	iptal, bitti := a.iptal, a.bitti
	a.iptal = nil
	a.mu.Unlock()
	if iptal == nil {
		return
	}
	iptal()
	<-bitti
}

func (a *sahteAjan) gelenWollar() []protokol.WolArg {
	a.mu.Lock()
	defer a.mu.Unlock()
	return append([]protokol.WolArg(nil), a.wollar...)
}

func TestUyandir(t *testing.T) {
	o := yeniOrtam(t)
	hizli := true
	evPC := o.sahteAjanKaydet("Ev PC", protokol.Bilgi{OS: "windows", Arch: "amd64", Host: "EV-PC", Yetenekler: []string{"kabuk", "wol"},
		Ag: []protokol.AgArayuzu{
			kartTanimi("Wi-Fi", "02:00:00:00:00:02", "10.9.0.5", "10.9.0.0/24", false),
			kartTanimi("Ethernet", "02:00:00:00:00:01", "192.168.50.20", "192.168.50.0/24", true),
		},
		Uyanma: &protokol.UyanmaBilgisi{HizliBaslatma: &hizli, Uyandiranlar: []string{"Realtek PCIe GbE Family Controller"}},
	})
	pi := o.sahteAjanKaydet("Pi", protokol.Bilgi{OS: "linux", Ag: []protokol.AgArayuzu{kartTanimi("eth0", "02:00:00:00:00:10", "192.168.50.2", "192.168.50.0/24", true)}})
	laptop := o.sahteAjanKaydet("Laptop", protokol.Bilgi{OS: "windows", Ag: []protokol.AgArayuzu{kartTanimi("Wi-Fi", "02:00:00:00:00:12", "10.9.0.7", "10.9.0.0/24", false)}})
	ofis := o.sahteAjanKaydet("Ofis", protokol.Bilgi{OS: "linux", Ag: []protokol.AgArayuzu{kartTanimi("eth0", "02:00:00:00:00:13", "172.16.0.4", "172.16.0.0/24", true)}})

	// Ev PC bir kez baglanip ayrilir: merkez son bilgisini (MAC'ler) saklar.
	evPC.baglan()
	evPC.kopar()
	o.cevrimiciBekle(evPC.kimlik.AjanID, false)
	pi.baglan()
	laptop.baglan()
	ofis.baglan()

	t.Run("bilgi: aglar ve Hizli Baslatma uyarisi", func(t *testing.T) {
		kod, out, errc := o.komut("bilgi", "ev pc")
		if kod != 0 || !strings.Contains(out, "192.168.50.0/24") || !strings.Contains(out, "kablolu") || !strings.Contains(out, "UYARI: Hızlı Başlatma açık: kapatılmış PC uzaktan uyandırılamaz") || !strings.Contains(out, "Realtek PCIe GbE") {
			t.Fatalf("kod=%d out=%q err=%q", kod, out, errc)
		}
		if kod, out, _ := o.komut("liste", "--ayrinti"); kod != 0 || strings.Count(out, "Ağlar:") != 4 || !strings.Contains(out, "çevrimdışı") {
			t.Fatalf("liste --ayrinti: %d %q", kod, out)
		}
	})

	t.Run("kablolu agdaki acik ajan secilir ve hedef uyanir", func(t *testing.T) {
		pi.mu.Lock()
		pi.wolGelince = func(protokol.WolArg) { evPC.baglan() } // paket gelince "uyanir"
		pi.mu.Unlock()
		kod, out, errc := o.komut("uyandir", "Ev PC", "--bekle", "20")
		if kod != 0 || !strings.Contains(out, "Uyandı: Ev PC çevrimiçi") {
			t.Fatalf("kod=%d out=%q err=%q", kod, out, errc)
		}
		if !strings.Contains(errc, "Uyandırma: Ev PC → Pi üzerinden, ağ 192.168.50.0/24, yayın 192.168.50.255; MAC: 02:00:00:00:00:01 (kablolu)") {
			t.Fatalf("secim iletisi: %q", errc)
		}
		w := pi.gelenWollar()
		if len(w) != 1 || w[0].Mac != "02:00:00:00:00:01" || w[0].Yayin != "192.168.50.255" || len(laptop.gelenWollar()) != 0 {
			t.Fatalf("wol: pi=%v laptop=%v", w, laptop.gelenWollar())
		}
		pi.mu.Lock()
		pi.wolGelince = nil
		pi.mu.Unlock()
		// Hedef artik cevrimici: paket gonderilmez.
		if kod, out, _ := o.komut("uyandir", "ev pc"); kod != 0 || !strings.Contains(out, "zaten çevrimiçi") || len(pi.gelenWollar()) != 1 {
			t.Fatalf("zaten cevrimici: %d %q", kod, out)
		}
		evPC.kopar()
		o.cevrimiciBekle(evPC.kimlik.AjanID, false)
	})

	t.Run("kablolu agda ajan yoksa kablosuz ag, beklemesiz", func(t *testing.T) {
		pi.kopar()
		o.cevrimiciBekle(pi.kimlik.AjanID, false)
		kod, out, errc := o.komut("uyandir", "--bekle", "0", "ev pc")
		if kod != 0 || !strings.Contains(out, "Sihirli paket gönderildi: Ev PC (Laptop üzerinden); bekleme yapılmadı.") {
			t.Fatalf("kod=%d out=%q err=%q", kod, out, errc)
		}
		if w := laptop.gelenWollar(); len(w) != 1 || w[0].Mac != "02:00:00:00:00:02" || w[0].Yayin != "10.9.0.255" {
			t.Fatalf("laptop wol: %v", w)
		}
	})

	t.Run("ortak ag yok: aglar ve cevrimici ajanlar yazilir", func(t *testing.T) {
		laptop.kopar()
		o.cevrimiciBekle(laptop.kimlik.AjanID, false)
		kod, _, errc := o.komut("uyandir", "ev pc")
		if kod != 84 || !strings.Contains(errc, "Hedefin ağları: 10.9.0.0/24 (Wi-Fi, kablosuz), 192.168.50.0/24 (Ethernet, kablolu)") ||
			!strings.Contains(errc, "Çevrimiçi ajanlar: Ofis: 172.16.0.0/24 (eth0, kablolu).") {
			t.Fatalf("kod=%d err=%q", kod, errc)
		}
	})

	t.Run("ham MAC", func(t *testing.T) {
		if kod, _, errc := o.komut("uyandir", "02:00:00:00:00:99"); kod != 64 || !strings.Contains(errc, "--ag") {
			t.Fatalf("ham MAC bayraksiz kullanim hatasi vermeli: %d %q", kod, errc)
		}
		kod, out, errc := o.komut("uyandir", "--ag", "172.16.0.0/24", "02-00-00-00-00-99")
		if kod != 0 || !strings.Contains(out, "bekleme yapılmadı") || !strings.Contains(errc, "Ofis üzerinden, ağ 172.16.0.0/24, yayın 172.16.0.255") {
			t.Fatalf("kod=%d out=%q err=%q", kod, out, errc)
		}
		kod, _, errc = o.komut("uyandir", "--uzerinden", "ofis", "02:00:00:00:00:98")
		if w := ofis.gelenWollar(); kod != 0 || len(w) != 2 || w[1].Mac != "02:00:00:00:00:98" || w[1].Yayin != "172.16.0.255" {
			t.Fatalf("--uzerinden: kod=%d wol=%v err=%q", kod, w, errc)
		}
	})

	t.Run("hedef uyanmazsa Hizli Baslatma ipucu", func(t *testing.T) {
		pi.baglan()
		kod, _, errc := o.komut("uyandir", "ev pc", "--bekle", "2")
		if kod != 85 || !strings.Contains(errc, "Ev PC 2 sn içinde çevrimiçi olmadı; Hızlı Başlatma açık: kapatılmış PC uzaktan uyandırılamaz") {
			t.Fatalf("kod=%d err=%q", kod, errc)
		}
		if kod, _, _ := o.komut("uyandir", "--uzerinden", "ev pc", "ev pc"); kod != 64 {
			t.Fatalf("hedef kendi uzerinden uyandirilamaz: %d", kod)
		}
	})

	t.Run("yokla --uzerinden", func(t *testing.T) {
		o.ajanBaslat("", "Yoklayan")
		adres := strings.TrimPrefix(o.sunucu.URL, "http://")
		host, port, _ := strings.Cut(adres, ":")
		kod, out, errc := o.komut("yokla", "--uzerinden", "yoklayan", host, "--port", port)
		if kod != 0 || !strings.Contains(out, host+" ayakta") {
			t.Fatalf("kod=%d out=%q err=%q", kod, out, errc)
		}
		kod, out, _ = o.komut("yokla", "--uzerinden", "yoklayan", "--port", "1", "127.0.0.1")
		if kod != 1 || !strings.Contains(out, "yanıt vermedi") {
			t.Fatalf("kapali port: %d %q", kod, out)
		}
	})
}
