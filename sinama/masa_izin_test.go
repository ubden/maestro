package sinama

import (
	"context"
	"strings"
	"sync/atomic"
	"testing"
	"time"

	"github.com/ubden/maestro/ajan/istemci"
	"github.com/ubden/maestro/ajan/masadenet"
	"github.com/ubden/maestro/protokol"
	"github.com/ubden/maestro/sunucu/merkez"
)

// TestMasaZinciriIzin (2026-12-01, ajan izinleri): gercek merkez + gercek
// panel + gercek ajan istemcisi + masa denetleyicisi. Servisin isini (merkezin
// izinler cercevesini denetleyiciye iletmek) ajanin IzinDegisti geri cagrisi
// yapar. Sahibi "maestro-ajan izin <ajan> masa kapali" deyince: acik masa
// sayfasinin baglantisi merkezde kesilir, pencere "konusma kapali"
// bildirimiyle kapanir, alkis dinleyicisi durur, yeni bilet masa_izin_yok
// alir. Acilinca dinleme ve pencere doner. Dinleme izni kapaliyken dinleyici
// durur ama pencere elle acilir.
func TestMasaZinciriIzin(t *testing.T) {
	p := gercekPanelBaslat(t)
	o := yeniOrtam(t, func(a *merkez.Ayar) {
		a.MasaPanel = p.adres()
		a.MasaPanelAnahtarDosyasi = p.anahtar
		a.MasaDenetimAraligi = 50 * time.Millisecond
	})
	var dnp atomic.Pointer[masadenet.Denetleyici]
	var ajanID atomic.Value
	a := o.ajanBaslat("Izin Zincir", "", func(ay *istemci.Ayar) {
		ay.IzinDegisti = func(iz protokol.AjanIzinleri) {
			// Servisin yaptigi: izinler parcaya durumla gider.
			if dn := dnp.Load(); dn != nil {
				id, _ := ajanID.Load().(string)
				go dn.ServisDurumu(masadenet.ServisBilgisi{Bagli: true, MerkezBagli: true, Ajan: id, Izinler: &iz})
			}
		}
	})
	ajanID.Store(a.kimlik.AjanID)
	z := zincirKur(t, a)
	dnp.Store(z.dn)
	z.kipBekle(t, protokol.MasaDurumDinliyor)

	// Pencere acik, sayfa panele bagli.
	z.alkis.cirp(t)
	var s *sahteSayfa
	select {
	case s = <-z.sayfalar:
	case <-time.After(15 * time.Second):
		t.Fatalf("sayfa acilmadi (durum %+v, bildirim %v)", z.dn.Durum(), z.bildirimler())
	}
	bekle(t, 15*time.Second, "karsilama gelmedi", s.karsilamaVar)

	// Sahibi konusmayi kapatir (komut satiri; konsoldaki anahtar ayni uca gider).
	kod, cikti, hata := o.komut("izin", "Izin Zincir", "masa", "kapali")
	if kod != 0 || !strings.Contains(cikti, "ajana iletildi") {
		t.Fatalf("izin komutu: %d %s %s", kod, cikti, hata)
	}
	select {
	case <-s.Bitti():
	case <-time.After(10 * time.Second):
		t.Fatal("masa izni kapaninca acik sayfa kapanmali")
	}
	z.kipBekle(t, protokol.MasaDurumIzinKapali)
	if acik, _ := z.alkis.durum(); acik != 0 {
		t.Fatal("masa izni kapaliyken alkis dinleyicisi durmali (mikrofon birakilir)")
	}
	bekle(t, 5*time.Second, "konusma kapali bildirimi", func() bool {
		for _, b := range z.bildirimler() {
			if strings.HasPrefix(b, "Bu cihazdan Maestro'ya konuşma kapalı") {
				return true
			}
		}
		return false
	})
	ctx, iptal := context.WithTimeout(context.Background(), 10*time.Second)
	defer iptal()
	if y, err := a.ist.MasaBiletIste(ctx, 1, ""); err != nil || y.Hata != protokol.HataMasaIzinYok {
		t.Fatalf("izin kapaliyken bilet masa_izin_yok almali: %+v %v", y, err)
	}
	// Elle acma (tepsi) de reddedilir: pencere kurulmaz.
	z.dn.Ac()
	time.Sleep(300 * time.Millisecond)
	if len(z.sayfalar) != 0 {
		t.Fatal("izin kapaliyken pencere acilmamali")
	}

	// Yalniz dinleme kapali: dinlenmez, pencere elle acilir.
	o.izinVer(a.kimlik.AjanID, protokol.AjanIzinleri{Masa: true, Dinleme: false, El: true})
	z.kipBekle(t, protokol.MasaDurumKonsolKapali)
	z.dn.Ac()
	select {
	case s = <-z.sayfalar:
	case <-time.After(15 * time.Second):
		t.Fatalf("dinleme kapaliyken pencere elle acilmali (durum %+v, bildirim %v)", z.dn.Durum(), z.bildirimler())
	}
	bekle(t, 15*time.Second, "karsilama gelmedi", s.karsilamaVar)
	if acik, _ := z.alkis.durum(); acik != 0 {
		t.Fatal("dinleme izni kapaliyken alkis dinlenmemeli")
	}
	s.kapatSoz()
	z.kipBekle(t, protokol.MasaDurumKonsolKapali)

	// Hepsi acilir: dinleme doner.
	kod, cikti, _ = o.komut("izin", "Izin Zincir", "dinleme", "acik")
	if kod != 0 {
		t.Fatalf("izin acma: %d %s", kod, cikti)
	}
	z.kipBekle(t, protokol.MasaDurumDinliyor)
	if acik, _ := z.alkis.durum(); acik != 1 {
		t.Fatal("izin acilinca dinleyici baslamali")
	}
}
