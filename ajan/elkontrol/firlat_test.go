package elkontrol

import (
	"context"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/ubden/maestro/ajan/el"
	"github.com/ubden/maestro/protokol"
)

// sahteFirlatici, firlatma yurutucusunun sahtesidir.
type sahteFirlatici struct {
	mu       sync.Mutex
	hedefler []protokol.FirlatHedefi
	sorulan  int
	gonderim []string
	sonuc    *protokol.FirlatSonuc
	bekle    chan struct{}
}

func (s *sahteFirlatici) Hedefler(context.Context) ([]protokol.FirlatHedefi, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	s.sorulan++
	return append([]protokol.FirlatHedefi(nil), s.hedefler...), nil
}

func (s *sahteFirlatici) Gonder(ctx context.Context, hedef, hareket string) (*protokol.FirlatSonuc, error) {
	s.mu.Lock()
	s.gonderim = append(s.gonderim, hedef+":"+hareket)
	r, b := s.sonuc, s.bekle
	s.mu.Unlock()
	if b != nil {
		select {
		case <-b:
		case <-ctx.Done():
			return nil, ctx.Err()
		}
	}
	if r == nil {
		return &protokol.FirlatSonuc{HedefAd: "Salon TV", Ozet: "bağlantı açıldı"}, nil
	}
	return r, nil
}

func (s *sahteFirlatici) gonderilen() []string {
	s.mu.Lock()
	defer s.mu.Unlock()
	return append([]string(nil), s.gonderim...)
}

func firlatEylem(hedef string) el.Eylem {
	return el.Eylem{T: "firlat", Hedef: hedef, Hareket: protokol.FirlatHareketHalka}
}

func TestFirlatHedeflerVeGonderim(t *testing.T) {
	sf := &sahteFirlatici{hedefler: []protokol.FirlatHedefi{
		{ID: "aj_0000000000a1", Ad: "Ofis PC", Tur: protokol.FirlatHedefAjan, Kabul: []string{protokol.FirlatBaglanti, protokol.FirlatMetin}},
		{ID: "../kotu", Ad: "kötü", Tur: "ajan", Kabul: []string{"baglanti"}}, // gecersiz kimlik sayfaya gitmez
		{ID: "tv_0000000000b1", Ad: "Salon TV", Tur: protokol.FirlatHedefTv, Kabul: []string{protokol.FirlatBaglanti}},
	}}
	k := sinamaOturumu(t, Ayar{Kaynak: KaynakSentetik, Firlat: sf})
	k.o.ileti(ileti("cihazlar_iste", struct{}{}))
	var c el.Cihazlar
	bekleKosul(t, "hedefler sayfaya", func() bool { return k.p.son("cihazlar", &c) && len(c.Hedefler) == 2 })
	if c.Hedefler[0].ID != "aj_0000000000a1" || c.Hedefler[1].Tur != protokol.FirlatHedefTv || c.Neden != "" {
		t.Fatalf("%+v", c)
	}
	// Onbellek: hemen yeniden sorulunca yurutucuye gidilmez.
	k.o.ileti(ileti("cihazlar_iste", struct{}{}))
	bekleKosul(t, "önbellekten", func() bool { return k.p.sayi("cihazlar") == 2 })
	if sf.sorulan != 1 {
		t.Fatalf("önbellek kullanılmadı: %d", sf.sorulan)
	}
	// Gonderim: sonuc sayfaya ve kancaya.
	var kanca []el.FirlatSonucu
	var km sync.Mutex
	k.o.a.Kancalar.Firlat = func(s el.FirlatSonucu) { km.Lock(); kanca = append(kanca, s); km.Unlock() }
	k.o.ileti(kareIletisi(1, "ETKIN", nil, "", firlatEylem("tv_0000000000b1")))
	var s el.FirlatSonucu
	bekleKosul(t, "gönderildi", func() bool {
		return k.p.son("firlat_sonuc", &s) && s.Tamam && s.Ozet == "bağlantı açıldı" && s.HedefAd == "Salon TV"
	})
	if g := sf.gonderilen(); len(g) != 1 || g[0] != "tv_0000000000b1:halka" {
		t.Fatalf("%v", g)
	}
	// Ayni hedefe hemen yeniden: atilir (yinelenen hareket).
	k.o.ileti(kareIletisi(2, "ETKIN", nil, "", firlatEylem("tv_0000000000b1")))
	time.Sleep(80 * time.Millisecond)
	if len(sf.gonderilen()) != 1 {
		t.Fatal("yinelenen fırlatma atılmadı")
	}
	// Merkezin reddi sayfaya neden olarak gider.
	sf.mu.Lock()
	sf.sonuc = &protokol.FirlatSonuc{Hata: protokol.HataFirlatIzinYok, Neden: "bu cihazdan el kontrolü merkezden kapalı"}
	sf.mu.Unlock()
	k.o.ileti(kareIletisi(3, "ETKIN", nil, "", firlatEylem("aj_0000000000a1")))
	bekleKosul(t, "red", func() bool {
		return k.p.son("firlat_sonuc", &s) && !s.Tamam && strings.Contains(s.Neden, "merkezden kapalı")
	})
	km.Lock()
	defer km.Unlock()
	if len(kanca) != 2 {
		t.Fatalf("kanca: %+v", kanca)
	}
}

func TestFirlatKapilari(t *testing.T) {
	sf := &sahteFirlatici{bekle: make(chan struct{})}
	k := sinamaOturumu(t, Ayar{Kaynak: KaynakSentetik, Firlat: sf})
	o := k.o
	var s el.FirlatSonucu
	// Gecersiz hedef: yurutucuye gitmez.
	o.ileti(kareIletisi(1, "ETKIN", nil, "", firlatEylem("aj_../x")))
	bekleKosul(t, "geçersiz", func() bool { return k.p.son("firlat_sonuc", &s) && !s.Tamam && strings.Contains(s.Neden, "geçersiz") })
	// Ana anahtar kapali, gercek fare duraklatmasi: gitmez.
	o.kisayol(IsKontrol)
	o.ileti(kareIletisi(2, "ETKIN", nil, "", firlatEylem("aj_0000000000a1")))
	bekleKosul(t, "kapalı", func() bool { return k.p.son("firlat_sonuc", &s) && strings.Contains(s.Neden, "el kontrolü kapalı") })
	o.kisayol(IsKontrol)
	o.f.Duraklat(300*time.Millisecond, "gerçek fare")
	o.ileti(kareIletisi(3, "ETKIN", nil, "", firlatEylem("aj_0000000000a1")))
	bekleKosul(t, "duraklatıldı", func() bool { return k.p.son("firlat_sonuc", &s) && strings.Contains(s.Neden, "duraklatıldı") })
	if len(sf.gonderilen()) != 0 {
		t.Fatalf("kapılar geçildi: %v", sf.gonderilen())
	}
	time.Sleep(400 * time.Millisecond) // duraklatma biter
	// Suren gonderim varken ikincisi reddedilir.
	o.ileti(kareIletisi(4, "ETKIN", nil, "", firlatEylem("aj_0000000000a1")))
	bekleKosul(t, "ilki sürüyor", func() bool { return len(sf.gonderilen()) == 1 })
	o.ileti(kareIletisi(5, "ETKIN", nil, "", firlatEylem("tv_0000000000b1")))
	bekleKosul(t, "ikincisi reddedildi", func() bool { return k.p.son("firlat_sonuc", &s) && strings.Contains(s.Neden, "sürüyor") })
	close(sf.bekle)
	bekleKosul(t, "ilki bitti", func() bool { return k.p.son("firlat_sonuc", &s) && s.Tamam })

	// Alistirma: yurutucuye gitmez, "alistirma" der.
	sf2 := &sahteFirlatici{}
	k2 := sinamaOturumu(t, Ayar{Kip: KipAlistirma, Kaynak: KaynakSentetik, Firlat: sf2})
	k2.o.ileti(kareIletisi(1, "ETKIN", nil, "", firlatEylem("tv_0000000000b1")))
	bekleKosul(t, "alıştırma", func() bool { return k2.p.son("firlat_sonuc", &s) && s.Tamam && s.Kip == KipAlistirma })
	if len(sf2.gonderilen()) != 0 {
		t.Fatal("alıştırmada gönderildi")
	}
	// Yurutucu yok: reddedilir; hedef listesi de "yok" der.
	k3 := sinamaOturumu(t, Ayar{Kaynak: KaynakSentetik})
	k3.o.ileti(kareIletisi(1, "ETKIN", nil, "", firlatEylem("tv_0000000000b1")))
	bekleKosul(t, "yürütücü yok", func() bool { return k3.p.son("firlat_sonuc", &s) && !s.Tamam && strings.Contains(s.Neden, "yok") })
	k3.o.ileti(ileti("cihazlar_iste", struct{}{}))
	var c el.Cihazlar
	bekleKosul(t, "liste yok", func() bool { return k3.p.son("cihazlar", &c) && c.Neden != "" && len(c.Hedefler) == 0 })
}

// Tut ve firlat (13.8): sayfanin "savurma" hareketi ayni yoldan gider; bilinmeyen
// hareket adi "halka" sayilir.
func TestFirlatSavurmaHareketi(t *testing.T) {
	sf := &sahteFirlatici{}
	k := sinamaOturumu(t, Ayar{Kaynak: KaynakSentetik, Firlat: sf})
	k.o.ileti(kareIletisi(1, "ETKIN", nil, "", el.Eylem{T: "firlat", Hedef: "tv_0000000000b1", Hareket: protokol.FirlatHareketSavurma}))
	bekleKosul(t, "savurma", func() bool { g := sf.gonderilen(); return len(g) == 1 && g[0] == "tv_0000000000b1:savurma" })
	var s el.FirlatSonucu
	bekleKosul(t, "sonuç", func() bool { return k.p.son("firlat_sonuc", &s) && s.Tamam })
	k.o.ileti(kareIletisi(2, "ETKIN", nil, "", el.Eylem{T: "firlat", Hedef: "aj_0000000000a1", Hareket: "bilinmez"}))
	bekleKosul(t, "halka sayılır", func() bool { g := sf.gonderilen(); return len(g) == 2 && g[1] == "aj_0000000000a1:halka" })
}
