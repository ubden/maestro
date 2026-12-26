package istemci

import (
	"context"
	"errors"
	"strconv"
	"time"

	"github.com/ubden/maestro/protokol"
)

// Masa bileti (Asama 7.3): oturum parcasindaki masa vekili bileti servisten
// ister; servis (ya da gelistirme komutunda konsol ajani) bu islevlerle
// merkeze kendi WebSocket'i uzerinden sorar. Ajan belirteci yalniz bu
// WebSocket'te kalir; bilet ayri, kisa omurlu bir degerdir.

var (
	// ErrMasaKapali, ajanda masa kipi kapaliyken (Ayar.MasaKapali) doner;
	// merkeze hic sorulmaz.
	ErrMasaKapali = errors.New("masa kipi bu ajanda kapalı")
	// ErrMerkezeBagliDegil, ajan o anda merkeze bagli degilken doner.
	ErrMerkezeBagliDegil = errors.New("merkeze bağlı değil")
	// ErrMerkezYanitsiz, merkez sure icinde masa_bilet ile yanit vermediginde
	// doner (eski merkez cerceveyi tanimaz).
	ErrMerkezYanitsiz = errors.New("merkez masa bileti isteğine yanıt vermedi")
)

// masaBiletSuresi, merkezin yanitinin en uzun bekleme suresidir.
const masaBiletSuresi = 15 * time.Second

// MasaBiletIste, merkezden oturum icin masa bileti ister (yenile bos degilse
// o bileti yeniler) ve merkezin yanitini dondurur. Yanittaki Hata doluysa
// merkez bileti vermemistir (masa_yok, bilet_gecersiz, cok_fazla_istek...).
func (i *Istemci) MasaBiletIste(ctx context.Context, oturum uint32, yenile string) (*protokol.MasaBilet, error) {
	if i.ayar.MasaKapali {
		return nil, ErrMasaKapali
	}
	i.mu.Lock()
	o := i.etkin
	i.mu.Unlock()
	if o == nil {
		return nil, ErrMerkezeBagliDegil
	}
	id := "mb" + strconv.FormatUint(i.masaSayac.Add(1), 10)
	k := make(chan *protokol.MasaBilet, 1)
	o.mu.Lock()
	if o.masaBekleyen == nil {
		o.masaBekleyen = map[string]chan *protokol.MasaBilet{}
	}
	o.masaBekleyen[id] = k
	o.mu.Unlock()
	defer func() {
		o.mu.Lock()
		delete(o.masaBekleyen, id)
		o.mu.Unlock()
	}()
	if err := o.yaz(&protokol.MasaBiletIste{Istek: id, Oturum: oturum, Yenile: yenile}); err != nil {
		return nil, ErrMerkezeBagliDegil
	}
	t := time.NewTimer(masaBiletSuresi)
	defer t.Stop()
	select {
	case y := <-k:
		return y, nil
	case <-o.ctx.Done():
		return nil, ErrMerkezeBagliDegil
	case <-t.C:
		return nil, ErrMerkezYanitsiz
	case <-ctx.Done():
		return nil, ctx.Err()
	}
}

// MasaBiletIptal, merkezden oturumun butun masa biletlerini iptal etmesini
// ister (oturumdaki parca ayrildi). Bagli degilse bir sey yapmaz: biletler
// ajan kopunca merkezde zaten duser.
func (i *Istemci) MasaBiletIptal(oturum uint32) error {
	i.mu.Lock()
	o := i.etkin
	i.mu.Unlock()
	if o == nil {
		return nil
	}
	return o.yaz(&protokol.MasaBiletIptal{Oturum: oturum})
}

// masaYanitAl, merkezden gelen masa_bilet cercevesini bekleyen istege verir.
func (o *oturum) masaYanitAl(v *protokol.MasaBilet) {
	o.mu.Lock()
	k := o.masaBekleyen[v.Istek]
	o.mu.Unlock()
	if k != nil {
		select {
		case k <- v:
		default:
		}
	}
}

// Izinler, merkezin bu ajan icin bildirdigi son izinlerdir;
// henuz gelmediyse (ya da merkez eskiyse) nil. Zorlama merkezde ve
// paneldedir; ajan bunu yalniz gorunumunu uydurmak icin kullanir.
func (i *Istemci) Izinler() *protokol.AjanIzinleri {
	if p := i.izinler.Load(); p != nil {
		k := *p
		return &k
	}
	return nil
}

// izinAl, merkezden gelen izinleri saklar; degistiyse (ya da ilkse)
// gunluge yazar. Geri cagri her cercevede cagrilir (gorunum uzlassin).
func (i *Istemci) izinAl(a protokol.AjanIzinleri) {
	eski := i.izinler.Swap(&a)
	if eski == nil || *eski != a {
		i.gunluk.Printf("merkezin izinleri: konuşma (masa) %s, dinleme %s, el kontrolü %s",
			acikKapali(a.Masa), acikKapali(a.Dinleme), acikKapali(a.El))
	}
	if f := i.ayar.IzinDegisti; f != nil {
		f(a)
	}
}

func acikKapali(v bool) string {
	if v {
		return "açık"
	}
	return "kapalı"
}
