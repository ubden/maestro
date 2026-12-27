package istemci

import (
	"context"
	"encoding/json"
	"io"
	"log"
	"net/http"
	"net/http/httptest"
	"slices"
	"testing"
	"time"

	"github.com/coder/websocket"

	"github.com/ubden/maestro/protokol"
)

// TestIzinlerCercevesi: merkezin izinler cercevesi saklanir ve
// geri cagriya verilir; ajan merhaba'da "izin" yetenegini bildirir.
func TestIzinlerCercevesi(t *testing.T) {
	merhaba := make(chan protokol.Bilgi, 1)
	yolla := make(chan protokol.AjanIzinleri, 4)
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		c, err := websocket.Accept(w, r, nil)
		if err != nil {
			return
		}
		defer c.CloseNow()
		ctx := context.Background()
		_, v, err := c.Read(ctx)
		if err != nil {
			return
		}
		var mh protokol.Merhaba
		_ = json.Unmarshal(v, &mh)
		merhaba <- mh.Bilgi
		h, _ := protokol.Kodla(&protokol.Hosgeldin{AjanID: "aj_1", Ad: "PC", NabizSn: 20})
		_ = c.Write(ctx, websocket.MessageText, h)
		go func() {
			for iz := range yolla {
				ham, _ := protokol.Kodla(&protokol.Izinler{AjanIzinleri: iz})
				_ = c.Write(ctx, websocket.MessageText, ham)
			}
		}()
		for {
			if _, _, err := c.Read(ctx); err != nil {
				return
			}
		}
	}))
	t.Cleanup(srv.Close)
	dizin := t.TempDir()
	if err := KimlikYaz(dizin, &Kimlik{Merkez: srv.URL, AjanID: "aj_1", Belirtec: "belirtec", Ad: "PC"}); err != nil {
		t.Fatal(err)
	}
	gelen := make(chan protokol.AjanIzinleri, 4)
	ist := Yeni(Ayar{VeriDizini: dizin, Gunluk: log.New(io.Discard, "", 0), IzinDegisti: func(a protokol.AjanIzinleri) { gelen <- a }})
	if ist.Izinler() != nil {
		t.Fatal("baslangicta izinler bilinmemeli")
	}
	ctx, iptal := context.WithCancel(context.Background())
	bitti := make(chan struct{})
	go func() { _ = ist.Calistir(ctx); close(bitti) }()
	t.Cleanup(func() { close(yolla); iptal(); <-bitti })
	select {
	case b := <-merhaba:
		if !slices.Contains(b.Yetenekler, protokol.YetenekIzin) {
			t.Fatalf("merhaba izin yetenegini bildirmeli: %v", b.Yetenekler)
		}
	case <-time.After(30 * time.Second):
		t.Fatal("merhaba gelmedi")
	}
	for _, iz := range []protokol.AjanIzinleri{protokol.TumuKapali(), {Masa: true, El: true}} {
		yolla <- iz
		select {
		case a := <-gelen:
			if a != iz {
				t.Fatalf("geri cagri: %+v != %+v", a, iz)
			}
		case <-time.After(5 * time.Second):
			t.Fatal("izinler geri cagrisi gelmedi")
		}
		if p := ist.Izinler(); p == nil || *p != iz {
			t.Fatalf("Izinler(): %+v", p)
		}
	}
}
