package oturum

import (
	"context"
	"encoding/json"
	"errors"
	"io"
	"log"
	"net"
	"testing"

	"github.com/ubden/maestro/ajan/istemci"
	"github.com/ubden/maestro/ajan/oturumipc"
	"github.com/ubden/maestro/protokol"
)

// Asama 13.8: el kontrolunun firlatma istekleri oturum borusu uzerinden
// servise gider; yanit istek kimligiyle eslesir; boru kopunca cevrimdisi.
func TestFirlaticiBoruUzerinden(t *testing.T) {
	servisUcu, parcaUcu := net.Pipe()
	f := &Firlatici{}
	ist := istemci.Yeni(istemci.Ayar{Gunluk: log.New(io.Discard, "", 0)})
	bitti := make(chan struct{})
	ctx, iptal := context.WithCancel(context.Background())
	go func() {
		defer close(bitti)
		_, _ = Hizmet(ctx, parcaUcu, HizmetAyari{Istemci: ist, Surum: "s", Oturum: 1, Kullanici: "k", Firlat: f})
	}()
	s := &sahteServis{ok: oturumipc.YeniOkuyucu(servisUcu), yz: oturumipc.YeniYazici(servisUcu), c: servisUcu}
	defer func() {
		iptal()
		servisUcu.Close()
		<-bitti
	}()
	if m := s.oku(t); m.T != oturumipc.TMerhaba {
		t.Fatalf("ilk satır merhaba olmalı: %#v", m)
	}
	_ = s.yz.Yaz(oturumipc.Ileti{T: oturumipc.THosgeldin, Surum: "s"})

	// Hedef listesi.
	type hs struct {
		h   *protokol.FirlatHedefler
		err error
	}
	hk := make(chan hs, 1)
	go func() { h, err := f.Hedefler(context.Background()); hk <- hs{h, err} }()
	m := s.oku(t)
	var arg oturumipc.FirlatHedeflerArg
	if m.T != oturumipc.TFirlatIste || m.Istek == "" || json.Unmarshal(m.Arg, &arg) != nil || !arg.Hedefler {
		t.Fatalf("istek: %#v", m)
	}
	ham, _ := json.Marshal(protokol.FirlatHedefler{Hedefler: []protokol.FirlatHedefi{{ID: "tv_0000000000b1", Ad: "Salon TV", Tur: "tv", Kabul: []string{"baglanti"}}}})
	_ = s.yz.Yaz(oturumipc.Ileti{T: oturumipc.TFirlatYanit, Istek: "baska", Sonuc: json.RawMessage(`{"hedefler":[]}`)}) // karismaz
	_ = s.yz.Yaz(oturumipc.Ileti{T: oturumipc.TFirlatYanit, Istek: m.Istek, Sonuc: ham})
	if r := <-hk; r.err != nil || len(r.h.Hedefler) != 1 || r.h.Hedefler[0].Ad != "Salon TV" {
		t.Fatalf("%+v %v", r.h, r.err)
	}

	// Gonderim: istegin parcadaki kimligi bos gider; servis hatasi kodlu hata olur.
	type gs struct {
		s   *protokol.FirlatSonuc
		err error
	}
	gk := make(chan gs, 1)
	go func() {
		r, err := f.Gonder(context.Background(), protokol.FirlatIste{Istek: "x", Hedef: "tv_0000000000b1", Icerik: protokol.FirlatIcerik{Tur: "baglanti", Baglanti: "https://ornek.com/"}})
		gk <- gs{r, err}
	}()
	m = s.oku(t)
	var fi protokol.FirlatIste
	if m.T != oturumipc.TFirlatIste || json.Unmarshal(m.Arg, &fi) != nil || fi.Istek != "" || fi.Hedef != "tv_0000000000b1" {
		t.Fatalf("gönderim isteği: %#v %+v", m, fi)
	}
	_ = s.yz.Yaz(oturumipc.Ileti{T: oturumipc.TFirlatYanit, Istek: m.Istek, Hata: protokol.HataCevrimdisi, Neden: "ajan merkeze bağlı değil"})
	r := <-gk
	var fh *FirlatHatasi
	if !errors.As(r.err, &fh) || fh.Kod != protokol.HataCevrimdisi || fh.Error() != "ajan merkeze bağlı değil" {
		t.Fatalf("kodlu hata: %v", r.err)
	}

	// Boru koparsa bekleyen istek cevrimdisi alir.
	go func() { h, err := f.Hedefler(context.Background()); hk <- hs{h, err} }()
	_ = s.oku(t)
	s.c.Close()
	if r := <-hk; !errors.As(r.err, &fh) || fh.Kod != protokol.HataCevrimdisi {
		t.Fatalf("kopunca: %v", r.err)
	}
}
