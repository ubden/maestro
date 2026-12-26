package oturum

import (
	"context"
	"encoding/json"
	"errors"
	"strconv"
	"sync"
	"time"

	"github.com/ubden/maestro/ajan/oturumipc"
	"github.com/ubden/maestro/protokol"
)

// Firlatici (Asama 13.8), el kontrolunun cihazlar arasi firlatma istemcisidir:
// hedef listesini ve gonderimi oturum borusu uzerinden servisten ister; servis
// merkeze kendi kimligiyle sorar, isi merkez yapar. Boru kopukken istekler
// hemen "cevrimdisi" alir.
type Firlatici struct {
	mu       sync.Mutex
	yazici   *oturumipc.Yazici
	bekleyen map[string]chan oturumipc.Ileti
	sayac    uint64
}

// FirlatHatasi, servis ya da merkeze ulasilamadiginda doner.
type FirlatHatasi struct {
	Kod, Neden string
}

func (h *FirlatHatasi) Error() string {
	if h.Neden != "" {
		return h.Neden
	}
	return h.Kod
}

// firlatHedefBekleme ve firlatBekleme, servisin yanitinin en uzun
// beklenmesidir (servis merkeze en cok 10 sn / 15 dk bekler).
const (
	firlatHedefBekleme = 20 * time.Second
	firlatBekleme      = 17 * time.Minute
)

// bagla, yaziciyi degistirir; nil verilince bekleyen istekler "cevrimdisi"
// ile biter.
func (f *Firlatici) bagla(y *oturumipc.Yazici) {
	f.mu.Lock()
	defer f.mu.Unlock()
	f.yazici = y
	if y == nil {
		for id, k := range f.bekleyen {
			k <- oturumipc.Ileti{T: oturumipc.TFirlatYanit, Istek: id, Hata: protokol.HataCevrimdisi, Neden: "servisle bağlantı koptu"}
			delete(f.bekleyen, id)
		}
	}
}

// yanit, servisten gelen firlat_yanit satirini bekleyen istege verir.
func (f *Firlatici) yanit(m oturumipc.Ileti) {
	f.mu.Lock()
	k := f.bekleyen[m.Istek]
	delete(f.bekleyen, m.Istek)
	f.mu.Unlock()
	if k != nil {
		k <- m
	}
}

func (f *Firlatici) sor(ctx context.Context, arg any, sure time.Duration) (json.RawMessage, error) {
	ham, err := json.Marshal(arg)
	if err != nil {
		return nil, err
	}
	f.mu.Lock()
	y := f.yazici
	if y == nil {
		f.mu.Unlock()
		return nil, &FirlatHatasi{Kod: protokol.HataCevrimdisi, Neden: ErrServisYok.Error()}
	}
	if f.bekleyen == nil {
		f.bekleyen = map[string]chan oturumipc.Ileti{}
	}
	f.sayac++
	id := "fli" + strconv.FormatUint(f.sayac, 10)
	k := make(chan oturumipc.Ileti, 1)
	f.bekleyen[id] = k
	f.mu.Unlock()
	birak := func() {
		f.mu.Lock()
		delete(f.bekleyen, id)
		f.mu.Unlock()
	}
	if err := y.Yaz(oturumipc.Ileti{T: oturumipc.TFirlatIste, Istek: id, Arg: ham}); err != nil {
		birak()
		return nil, &FirlatHatasi{Kod: protokol.HataCevrimdisi, Neden: "servise yazılamadı"}
	}
	t := time.NewTimer(sure)
	defer t.Stop()
	select {
	case m := <-k:
		if m.Hata != "" {
			return nil, &FirlatHatasi{Kod: m.Hata, Neden: m.Neden}
		}
		return m.Sonuc, nil
	case <-t.C:
		birak()
		return nil, &FirlatHatasi{Kod: protokol.HataCevrimdisi, Neden: "servis yanıt vermedi"}
	case <-ctx.Done():
		birak()
		return nil, ctx.Err()
	}
}

// Hedefler, merkezden firlatilabilecek cihazlari ister.
func (f *Firlatici) Hedefler(ctx context.Context) (*protokol.FirlatHedefler, error) {
	ham, err := f.sor(ctx, oturumipc.FirlatHedeflerArg{Hedefler: true}, firlatHedefBekleme)
	if err != nil {
		return nil, err
	}
	var h protokol.FirlatHedefler
	if err := json.Unmarshal(ham, &h); err != nil {
		return nil, errors.New("merkezin hedef listesi bozuk")
	}
	return &h, nil
}

// Gonder, icerigi merkez uzerinden hedefe gonderir.
func (f *Firlatici) Gonder(ctx context.Context, istek protokol.FirlatIste) (*protokol.FirlatSonuc, error) {
	istek.Istek = ""
	ham, err := f.sor(ctx, istek, firlatBekleme)
	if err != nil {
		return nil, err
	}
	var s protokol.FirlatSonuc
	if err := json.Unmarshal(ham, &s); err != nil {
		return nil, errors.New("merkezin yanıtı bozuk")
	}
	return &s, nil
}
