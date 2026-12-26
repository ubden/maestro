package oturum

import (
	"context"
	"errors"
	"strconv"
	"sync"
	"time"

	"github.com/ubden/maestro/ajan/masavekil"
	"github.com/ubden/maestro/ajan/oturumipc"
	"github.com/ubden/maestro/protokol"
)

// MasaBiletci, masa vekilinin (ajan/masavekil) bilet kaynagidir: bileti
// oturum borusu uzerinden servisten ister. Servis merkeze kendi kimligiyle
// sorar; ajan belirteci bu surece hic gelmez. Boru kopukken istekler hemen
// "cevrimdisi" hatasi alir; boru yeniden kurulunca (Hizmet) kendiliginden
// baglanir.
type MasaBiletci struct {
	mu       sync.Mutex
	yazici   *oturumipc.Yazici
	bekleyen map[string]chan oturumipc.Ileti
	sayac    uint64
}

// masaBiletSuresi, servisin yanitinin en uzun bekleme suresidir (servis
// merkeze en cok 15 sn bekler).
const masaBiletSuresi = 25 * time.Second

// ErrServisYok, boru kopukken bilet istendiginde doner.
var ErrServisYok = errors.New("servisle bağlantı yok")

// bagla, biletcinin yazacagi boru yazicisini degistirir; nil verilince
// bekleyen istekler "cevrimdisi" ile biter.
func (b *MasaBiletci) bagla(y *oturumipc.Yazici) {
	b.mu.Lock()
	defer b.mu.Unlock()
	b.yazici = y
	if y == nil {
		for id, k := range b.bekleyen {
			k <- oturumipc.Ileti{T: oturumipc.TMasaBilet, Istek: id, Hata: protokol.HataCevrimdisi, Neden: "servisle bağlantı koptu"}
			delete(b.bekleyen, id)
		}
	}
}

// yanit, servisten gelen masa_bilet satirini bekleyen istege verir.
func (b *MasaBiletci) yanit(m oturumipc.Ileti) {
	b.mu.Lock()
	k := b.bekleyen[m.Istek]
	delete(b.bekleyen, m.Istek)
	b.mu.Unlock()
	if k != nil {
		k <- m
	}
}

// BiletAl, masavekil.BiletKaynagi'dir: servisten bilet ister (yenile doluysa
// o bileti yeniler).
func (b *MasaBiletci) BiletAl(ctx context.Context, yenile string) (masavekil.Bilet, error) {
	b.mu.Lock()
	y := b.yazici
	if y == nil {
		b.mu.Unlock()
		return masavekil.Bilet{}, &masavekil.BiletHatasi{Kod: protokol.HataCevrimdisi, Aciklama: ErrServisYok.Error()}
	}
	if b.bekleyen == nil {
		b.bekleyen = map[string]chan oturumipc.Ileti{}
	}
	b.sayac++
	id := "mbi" + strconv.FormatUint(b.sayac, 10)
	k := make(chan oturumipc.Ileti, 1)
	b.bekleyen[id] = k
	b.mu.Unlock()
	birak := func() {
		b.mu.Lock()
		delete(b.bekleyen, id)
		b.mu.Unlock()
	}
	if err := y.Yaz(oturumipc.Ileti{T: oturumipc.TMasaBiletIste, Istek: id, Yenile: yenile}); err != nil {
		birak()
		return masavekil.Bilet{}, &masavekil.BiletHatasi{Kod: protokol.HataCevrimdisi, Aciklama: "servise yazılamadı"}
	}
	t := time.NewTimer(masaBiletSuresi)
	defer t.Stop()
	var m oturumipc.Ileti
	select {
	case m = <-k:
	case <-t.C:
		birak()
		return masavekil.Bilet{}, &masavekil.BiletHatasi{Kod: protokol.HataCevrimdisi, Aciklama: "servis yanıt vermedi"}
	case <-ctx.Done():
		birak()
		return masavekil.Bilet{}, ctx.Err()
	}
	if m.Hata != "" {
		return masavekil.Bilet{}, &masavekil.BiletHatasi{Kod: m.Hata, Aciklama: m.Neden}
	}
	return masavekil.Bilet{Deger: m.Bilet, Sure: time.Duration(m.SureSn) * time.Second, Merkez: m.Merkez, DokunusKaniti: m.DokunusKaniti}, nil
}

// MasaDurumYayini (Asama 7.5), parcadaki masa denetleyicisinin durumunu
// servise masa_durum satiriyla iletir: her degisimde ve her yeni boru
// baglantisinda (son durum). Boru kopukken son durum saklanir.
type MasaDurumYayini struct {
	mu     sync.Mutex
	yazici *oturumipc.Yazici
	son    *protokol.MasaBilgisi
}

// Yolla, durumu servise iletir (bagli degilse yalniz saklar).
func (m *MasaDurumYayini) Yolla(b protokol.MasaBilgisi) {
	m.mu.Lock()
	k := b
	m.son = &k
	y := m.yazici
	m.mu.Unlock()
	if y != nil {
		_ = y.Yaz(oturumipc.Ileti{T: oturumipc.TMasaDurum, Masa: &k})
	}
}

// bagla, yaziciyi degistirir; yeni yaziciya son durum hemen yazilir
// (yalniz merhaba'dan SONRA cagrilmali: servis ilk satiri merhaba bekler).
func (m *MasaDurumYayini) bagla(y *oturumipc.Yazici) {
	m.mu.Lock()
	m.yazici = y
	son := m.son
	m.mu.Unlock()
	if y != nil && son != nil {
		_ = y.Yaz(oturumipc.Ileti{T: oturumipc.TMasaDurum, Masa: son})
	}
}
