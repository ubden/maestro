package istemci

import (
	"context"
	"errors"
	"strconv"
	"time"

	"github.com/ubden/maestro/protokol"
)

// Cihazlar arasi firlatma (Asama 13.8): oturum parcasindaki el kontrolu
// hedef listesini ve gonderimi servisten ister; servis (ya da konsol kipinde
// ajanin kendisi) bu islevlerle merkeze kendi WebSocket'i uzerinden sorar.
// Isi merkez yapar (izin, hedef, aktarim); ajan yalniz istegi yollar.

var (
	// ErrFirlatYanitsiz, merkez sure icinde yanit vermediginde doner (eski
	// merkez cerceveyi tanimaz).
	ErrFirlatYanitsiz = errors.New("merkez fırlatma isteğine yanıt vermedi (merkez eski sürüm olabilir)")
)

const (
	// firlatHedefSuresi, hedef listesinin en uzun beklenmesidir.
	firlatHedefSuresi = 10 * time.Second
	// FirlatSuresi, gonderimin en uzun beklenmesidir (dosya aktarimi: kaynak
	// yukler, hedef indirir).
	FirlatSuresi = 15 * time.Minute
)

// FirlatHedefleri, merkezden firlatilabilecek cihazlari ister.
func (i *Istemci) FirlatHedefleri(ctx context.Context) (*protokol.FirlatHedefler, error) {
	y, err := i.firlatSor(ctx, func(id string) protokol.Mesaj { return &protokol.FirlatHedeflerIste{Istek: id} }, firlatHedefSuresi)
	if err != nil {
		return nil, err
	}
	h, ok := y.(*protokol.FirlatHedefler)
	if !ok {
		return nil, ErrFirlatYanitsiz
	}
	return h, nil
}

// Firlat, icerigi merkez uzerinden hedefe gonderir ve merkezin sonucunu
// dondurur (Hata doluysa gonderilmedi).
func (i *Istemci) Firlat(ctx context.Context, istek protokol.FirlatIste) (*protokol.FirlatSonuc, error) {
	y, err := i.firlatSor(ctx, func(id string) protokol.Mesaj { istek.Istek = id; return &istek }, FirlatSuresi)
	if err != nil {
		return nil, err
	}
	s, ok := y.(*protokol.FirlatSonuc)
	if !ok {
		return nil, ErrFirlatYanitsiz
	}
	return s, nil
}

// firlatSor, cerceveyi yollar ve ayni istek kimlikli yaniti bekler.
func (i *Istemci) firlatSor(ctx context.Context, kur func(id string) protokol.Mesaj, sure time.Duration) (protokol.Mesaj, error) {
	i.mu.Lock()
	o := i.etkin
	i.mu.Unlock()
	if o == nil {
		return nil, ErrMerkezeBagliDegil
	}
	id := "fl" + strconv.FormatUint(i.masaSayac.Add(1), 10)
	k := make(chan protokol.Mesaj, 1)
	o.mu.Lock()
	if o.firlatBekleyen == nil {
		o.firlatBekleyen = map[string]chan protokol.Mesaj{}
	}
	o.firlatBekleyen[id] = k
	o.mu.Unlock()
	defer func() {
		o.mu.Lock()
		delete(o.firlatBekleyen, id)
		o.mu.Unlock()
	}()
	if err := o.yaz(kur(id)); err != nil {
		return nil, ErrMerkezeBagliDegil
	}
	t := time.NewTimer(sure)
	defer t.Stop()
	select {
	case y := <-k:
		return y, nil
	case <-o.ctx.Done():
		return nil, ErrMerkezeBagliDegil
	case <-t.C:
		return nil, ErrFirlatYanitsiz
	case <-ctx.Done():
		return nil, ctx.Err()
	}
}

// firlatYanitAl, merkezden gelen firlatma yanitini bekleyen istege verir.
func (o *oturum) firlatYanitAl(id string, m protokol.Mesaj) {
	o.mu.Lock()
	k := o.firlatBekleyen[id]
	o.mu.Unlock()
	if k != nil {
		select {
		case k <- m:
		default:
		}
	}
}
