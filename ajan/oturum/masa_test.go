package oturum

import (
	"context"
	"errors"
	"io"
	"log"
	"net"
	"testing"
	"time"

	"github.com/ubden/maestro/ajan/istemci"
	"github.com/ubden/maestro/ajan/masavekil"
	"github.com/ubden/maestro/ajan/oturumipc"
	"github.com/ubden/maestro/protokol"
)

// sahteServis, borunun servis ucudur (net.Pipe).
type sahteServis struct {
	ok *oturumipc.Okuyucu
	yz *oturumipc.Yazici
	c  net.Conn
}

func (s *sahteServis) oku(t *testing.T) oturumipc.Ileti {
	t.Helper()
	_ = s.c.SetReadDeadline(time.Now().Add(5 * time.Second))
	var m oturumipc.Ileti
	for {
		if err := s.ok.Oku(&m); err != nil {
			t.Fatalf("servis okuyamadi: %v", err)
		}
		if m.T != oturumipc.TGunluk {
			return m
		}
	}
}

func biletciOrtami(t *testing.T) (*MasaBiletci, *sahteServis, chan struct{}) {
	t.Helper()
	servisUcu, parcaUcu := net.Pipe()
	b := &MasaBiletci{}
	ist := istemci.Yeni(istemci.Ayar{Gunluk: log.New(io.Discard, "", 0)})
	bitti := make(chan struct{})
	ctx, iptal := context.WithCancel(context.Background())
	go func() {
		defer close(bitti)
		_, _ = Hizmet(ctx, parcaUcu, HizmetAyari{Istemci: ist, Surum: "s", Oturum: 1, Kullanici: "k", Bilet: b})
	}()
	s := &sahteServis{ok: oturumipc.YeniOkuyucu(servisUcu), yz: oturumipc.YeniYazici(servisUcu), c: servisUcu}
	t.Cleanup(func() {
		iptal()
		servisUcu.Close()
		<-bitti
	})
	if m := s.oku(t); m.T != oturumipc.TMerhaba {
		t.Fatalf("ilk satir merhaba olmali: %#v", m)
	}
	if err := s.yz.Yaz(oturumipc.Ileti{T: oturumipc.THosgeldin, Surum: "s"}); err != nil {
		t.Fatal(err)
	}
	return b, s, bitti
}

type biletSonucu struct {
	b   masavekil.Bilet
	err error
}

func TestMasaBiletciBoruUzerinden(t *testing.T) {
	b, s, bitti := biletciOrtami(t)

	sonuc := make(chan biletSonucu, 1)
	go func() { bl, err := b.BiletAl(context.Background(), "eski-bilet"); sonuc <- biletSonucu{bl, err} }()
	m := s.oku(t)
	if m.T != oturumipc.TMasaBiletIste || m.Yenile != "eski-bilet" || m.Istek == "" || m.Oturum != 0 {
		t.Fatalf("istek satiri: %#v", m)
	}
	_ = s.yz.Yaz(oturumipc.Ileti{T: oturumipc.TMasaBilet, Istek: m.Istek, Bilet: "m1.x.y", SureSn: 600, Merkez: "https://maestro.example/pwa/ajan", DokunusKaniti: "zorunlu"})
	r := <-sonuc
	if r.err != nil || r.b.Deger != "m1.x.y" || r.b.Sure != 10*time.Minute || r.b.Merkez != "https://maestro.example/pwa/ajan" || r.b.DokunusKaniti != "zorunlu" {
		t.Fatalf("bilet: %#v %v", r.b, r.err)
	}

	// Hata yaniti kodlu hata olur.
	go func() { bl, err := b.BiletAl(context.Background(), ""); sonuc <- biletSonucu{bl, err} }()
	m = s.oku(t)
	_ = s.yz.Yaz(oturumipc.Ileti{T: oturumipc.TMasaBilet, Istek: m.Istek, Hata: protokol.HataMasaKapali, Neden: "masa kipi bu ajanda kapalı"})
	r = <-sonuc
	var bh *masavekil.BiletHatasi
	if !errors.As(r.err, &bh) || bh.Kod != protokol.HataMasaKapali {
		t.Fatalf("kodlu hata beklenirdi: %v", r.err)
	}

	// Baska istegin yaniti karismaz (istek kimligi eslesir).
	go func() { bl, err := b.BiletAl(context.Background(), ""); sonuc <- biletSonucu{bl, err} }()
	m = s.oku(t)
	_ = s.yz.Yaz(oturumipc.Ileti{T: oturumipc.TMasaBilet, Istek: "baska", Bilet: "yanlis", SureSn: 1})
	_ = s.yz.Yaz(oturumipc.Ileti{T: oturumipc.TMasaBilet, Istek: m.Istek, Bilet: "dogru", SureSn: 5, Merkez: "https://m"})
	if r = <-sonuc; r.err != nil || r.b.Deger != "dogru" {
		t.Fatalf("istek kimligi: %#v %v", r.b, r.err)
	}

	// Boru koparsa bekleyen istek cevrimdisi alir; sonrasi hemen cevrimdisi.
	go func() { bl, err := b.BiletAl(context.Background(), ""); sonuc <- biletSonucu{bl, err} }()
	_ = s.oku(t)
	s.c.Close()
	r = <-sonuc
	if !errors.As(r.err, &bh) || bh.Kod != protokol.HataCevrimdisi {
		t.Fatalf("kopunca cevrimdisi: %v", r.err)
	}
	<-bitti
	basla := time.Now()
	_, err := b.BiletAl(context.Background(), "")
	if !errors.As(err, &bh) || bh.Kod != protokol.HataCevrimdisi || time.Since(basla) > time.Second {
		t.Fatalf("boru yokken hemen cevrimdisi: %v", err)
	}
}
