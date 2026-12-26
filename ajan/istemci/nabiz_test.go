package istemci

import (
	"context"
	"io"
	"log"
	"net/http"
	"net/http/httptest"
	"testing"
	"time"

	"github.com/coder/websocket"

	"github.com/ubden/maestro/protokol"
)

// TestNabizDuzenle (0.7.23): NabizDuzenle nabiz yukune son girdi yasini koyar;
// gorev sayisi yine yazilir.
func TestNabizDuzenle(t *testing.T) {
	nabizlar := make(chan protokol.NabizYuku, 8)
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
		h, _ := protokol.Kodla(&protokol.Hosgeldin{AjanID: "aj_1", Ad: "PC", NabizSn: 1})
		_ = c.Write(ctx, websocket.MessageText, h)
		for {
			_, v, err := c.Read(ctx)
			if err != nil {
				return
			}
			if m, _ := protokol.Coz(v); m != nil {
				if n, ok := m.(*protokol.Nabiz); ok && n.Yuk != nil {
					select {
					case nabizlar <- *n.Yuk:
					default:
					}
				}
			}
		}
	}))
	t.Cleanup(srv.Close)
	dizin := t.TempDir()
	if err := KimlikYaz(dizin, &Kimlik{Merkez: srv.URL, AjanID: "aj_1", Belirtec: "belirtec", Ad: "PC"}); err != nil {
		t.Fatal(err)
	}
	ist := Yeni(Ayar{VeriDizini: dizin, Gunluk: log.New(io.Discard, "", 0), NabizDuzenle: func(y *protokol.NabizYuku) {
		sn := int64(77)
		y.SonGirdiSn = &sn
	}})
	ctx, iptal := context.WithCancel(context.Background())
	bitti := make(chan struct{})
	go func() { _ = ist.Calistir(ctx); close(bitti) }()
	t.Cleanup(func() { iptal(); <-bitti })
	select {
	case y := <-nabizlar:
		if y.SonGirdiSn == nil || *y.SonGirdiSn != 77 || y.GorevSayisi != 0 {
			t.Fatalf("nabiz yuku yanlis: %+v", y)
		}
	case <-time.After(5 * time.Second):
		t.Fatal("nabiz gelmedi")
	}
}
