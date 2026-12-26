package istemci

import (
	"context"
	"errors"
	"io"
	"log"
	"net/http"
	"net/http/httptest"
	"testing"
	"time"

	"github.com/coder/websocket"

	"github.com/ubden/maestro/protokol"
)

// masaMerkezi, merhaba'ya hosgeldin diyen ve masa_bilet_iste'yi yanitla ile
// cevaplayan en kucuk sahte merkezdir.
func masaMerkezi(t *testing.T, yanitla func(*protokol.MasaBiletIste) *protokol.MasaBilet, gelen chan<- *protokol.MasaBiletIste, kapat <-chan struct{}) *httptest.Server {
	t.Helper()
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		c, err := websocket.Accept(w, r, nil)
		if err != nil {
			return
		}
		defer c.CloseNow()
		ctx := context.Background()
		if _, _, err := c.Read(ctx); err != nil {
			return
		}
		h, _ := protokol.Kodla(&protokol.Hosgeldin{AjanID: "aj_1", Ad: "PC", NabizSn: 20})
		_ = c.Write(ctx, websocket.MessageText, h)
		go func() {
			<-kapat
			c.CloseNow()
		}()
		for {
			_, v, err := c.Read(ctx)
			if err != nil {
				return
			}
			m, err := protokol.Coz(v)
			if err != nil {
				continue
			}
			if i, ok := m.(*protokol.MasaBiletIste); ok {
				if gelen != nil {
					gelen <- i
				}
				if y := yanitla(i); y != nil {
					ham, _ := protokol.Kodla(y)
					_ = c.Write(ctx, websocket.MessageText, ham)
				}
			}
		}
	}))
	t.Cleanup(srv.Close)
	return srv
}

func baglanAjan(t *testing.T, srv *httptest.Server, kapali bool) *Istemci {
	t.Helper()
	dizin := t.TempDir()
	if err := KimlikYaz(dizin, &Kimlik{Merkez: srv.URL, AjanID: "aj_1", Belirtec: "belirtec", Ad: "PC"}); err != nil {
		t.Fatal(err)
	}
	ist := Yeni(Ayar{VeriDizini: dizin, Gunluk: log.New(io.Discard, "", 0), MasaKapali: kapali})
	ctx, iptal := context.WithCancel(context.Background())
	bitti := make(chan struct{})
	go func() { _ = ist.Calistir(ctx); close(bitti) }()
	t.Cleanup(func() { iptal(); <-bitti })
	son := time.Now().Add(5 * time.Second)
	for !ist.Bagli() && time.Now().Before(son) {
		time.Sleep(10 * time.Millisecond)
	}
	if !ist.Bagli() {
		t.Fatal("ajan baglanmadi")
	}
	return ist
}

func TestMasaBiletIste(t *testing.T) {
	gelen := make(chan *protokol.MasaBiletIste, 4)
	kapat := make(chan struct{})
	srv := masaMerkezi(t, func(i *protokol.MasaBiletIste) *protokol.MasaBilet {
		if i.Yenile == "sessiz" {
			return nil
		}
		return &protokol.MasaBilet{Istek: i.Istek, Bilet: "m1.x.y", SureSn: 600}
	}, gelen, kapat)

	// Bagli degilken.
	ist0 := Yeni(Ayar{Gunluk: log.New(io.Discard, "", 0)})
	if _, err := ist0.MasaBiletIste(context.Background(), 1, ""); !errors.Is(err, ErrMerkezeBagliDegil) {
		t.Fatalf("bagli degilken: %v", err)
	}
	if err := ist0.MasaBiletIptal(1); err != nil {
		t.Fatalf("bagli degilken iptal sessizce gecmeli: %v", err)
	}

	ist := baglanAjan(t, srv, false)
	y, err := ist.MasaBiletIste(context.Background(), 3, "eski")
	if err != nil || y.Bilet != "m1.x.y" || y.SureSn != 600 {
		t.Fatalf("bilet: %#v %v", y, err)
	}
	if i := <-gelen; i.Oturum != 3 || i.Yenile != "eski" || i.Istek == "" {
		t.Fatalf("merkeze giden: %#v", i)
	}
	if ist.MerkezAdresi() != srv.URL {
		t.Fatalf("merkez adresi: %s", ist.MerkezAdresi())
	}

	// Yanit beklerken baglanti koparsa hemen hata.
	sonuc := make(chan error, 1)
	go func() { _, err := ist.MasaBiletIste(context.Background(), 1, "sessiz"); sonuc <- err }()
	<-gelen
	close(kapat)
	select {
	case err := <-sonuc:
		if !errors.Is(err, ErrMerkezeBagliDegil) {
			t.Fatalf("kopunca: %v", err)
		}
	case <-time.After(5 * time.Second):
		t.Fatal("kopan baglantida istek beklememeli")
	}
}

func TestMasaKapaliysaMerkezeSorulmaz(t *testing.T) {
	gelen := make(chan *protokol.MasaBiletIste, 1)
	srv := masaMerkezi(t, func(i *protokol.MasaBiletIste) *protokol.MasaBilet {
		return &protokol.MasaBilet{Istek: i.Istek, Bilet: "b", SureSn: 1}
	}, gelen, make(chan struct{}))
	ist := baglanAjan(t, srv, true)
	if _, err := ist.MasaBiletIste(context.Background(), 1, ""); !errors.Is(err, ErrMasaKapali) {
		t.Fatalf("masa kapali: %v", err)
	}
	select {
	case i := <-gelen:
		t.Fatalf("masa kapaliyken merkeze sorulmamali: %#v", i)
	case <-time.After(200 * time.Millisecond):
	}
}
