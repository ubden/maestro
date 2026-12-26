package elkontrol

import (
	"context"
	"errors"
	"sync"
	"time"

	"github.com/ubden/maestro/ajan/el"
	"github.com/ubden/maestro/protokol"
)

// Cihazlar arasi firlatma (Asama 13.8). Sayfa halka acilinca hedefleri
// ister ("cihazlar_iste"); Go yurutucuden (kurulu urunde oturum parcasi →
// servis → merkez) alir ve kisa sure onbellekte tutar. "Cihazlar" alt
// halkasindan (ya da "tut ve firlat" hareketinden) gelen "firlat" eylemi
// kisayollarla ayni kapilardan gecer (ana anahtar, gercek fare duraklatmasi,
// TiklamaYok); ALISTIRMA kipinde yalniz gosterilir. Icerigi sayfa SECMEZ:
// yurutucu gonderim aninda toplar (Gezgin'de secili tek dosya, yoksa pano).
// Isin yetkisi merkezdedir (el izni, hedef, icerik denetimi).

// FirlatYurutucu, el kontrolunun firlatma isidir.
type FirlatYurutucu interface {
	// Hedefler, firlatilabilecek cihazlardir (kaynak haric).
	Hedefler(ctx context.Context) ([]protokol.FirlatHedefi, error)
	// Gonder, icerigi toplayip hedefe gonderir; sonucun Hata'si doluysa
	// gonderilmedi (merkezin ya da icerik toplamanin nedeni).
	Gonder(ctx context.Context, hedef, hareket string) (*protokol.FirlatSonuc, error)
}

const (
	cihazOnbellek  = 15 * time.Second
	cihazSuresi    = 12 * time.Second
	firlatEnUzun   = 16 * time.Minute
	firlatAraligiT = 1500 * time.Millisecond // ayni hedefe yinelenen firlatma
)

// firlatDurumu, oturumun firlatma durumudur.
type firlatDurumu struct {
	mu        sync.Mutex
	hedefler  []el.CihazHedefi
	zaman     time.Time
	soruluyor bool
	suruyor   bool
	sonHedef  string
	sonZaman  time.Time
}

// cihazlarIste, sayfanin hedef istegini yanitlar (onbellek tazeyse hemen).
func (o *Oturum) cihazlarIste() {
	if o.a.Firlat == nil {
		o.cihazlarYolla(nil, "cihazlar arası gönderim bu çalışmada yok")
		return
	}
	fl := &o.fl
	fl.mu.Lock()
	if time.Since(fl.zaman) < cihazOnbellek && fl.hedefler != nil {
		l := append([]el.CihazHedefi(nil), fl.hedefler...)
		fl.mu.Unlock()
		o.cihazlarYolla(l, "")
		return
	}
	if fl.soruluyor {
		fl.mu.Unlock()
		return
	}
	fl.soruluyor = true
	fl.mu.Unlock()
	go func() {
		ctx, iptal := context.WithTimeout(context.Background(), cihazSuresi)
		defer iptal()
		l, err := o.a.Firlat.Hedefler(ctx)
		var h []el.CihazHedefi
		for _, x := range l {
			if protokol.FirlatHedefGecerli(x.ID) && len(x.Kabul) > 0 {
				h = append(h, el.CihazHedefi{ID: x.ID, Ad: kisaltMetin(x.Ad, 40), Tur: x.Tur, Kabul: x.Kabul})
			}
		}
		if h == nil {
			h = []el.CihazHedefi{}
		}
		fl.mu.Lock()
		fl.soruluyor = false
		if err == nil {
			fl.hedefler, fl.zaman = h, time.Now()
		}
		fl.mu.Unlock()
		if err != nil {
			o.yaz("fırlatma hedefleri alınamadı: %v", err)
			o.cihazlarYolla(nil, kisaltMetin(err.Error(), 120))
			return
		}
		o.cihazlarYolla(h, "")
	}()
}

func (o *Oturum) cihazlarYolla(l []el.CihazHedefi, neden string) {
	if l == nil {
		l = []el.CihazHedefi{}
	}
	if p := o.pen(); p != nil {
		_ = p.Gonder("cihazlar", el.Cihazlar{Hedefler: l, Neden: neden})
	}
}

// firlatEylemi, sayfanin firlat eylemini isler (kare'nin eylem dongusunden).
func (o *Oturum) firlatEylemi(e el.Eylem) {
	s := el.FirlatSonucu{Hedef: e.Hedef}
	hareket := e.Hareket
	if hareket != protokol.FirlatHareketSavurma {
		hareket = protokol.FirlatHareketHalka
	}
	if !protokol.FirlatHedefGecerli(e.Hedef) {
		o.firlatSonucu(s, errors.New("hedef geçersiz"))
		return
	}
	fl := &o.fl
	fl.mu.Lock()
	for _, h := range fl.hedefler {
		if h.ID == e.Hedef {
			s.HedefAd = h.Ad
		}
	}
	fl.mu.Unlock()
	d := o.f.Durum()
	var neden string
	switch {
	case !d.AnahtarAcik:
		neden = "el kontrolü kapalı"
	case d.Duraklatildi:
		neden = "el kontrolü duraklatıldı (" + d.DuraklatmaNeden + ")"
	case o.a.TiklamaYok:
		neden = "tıklama ve kısayollar bu çalışmada kapalı"
	}
	if neden != "" {
		o.firlatSonucu(s, errors.New(neden))
		return
	}
	if o.a.Kip != KipGercek {
		s.Kip = KipAlistirma
		o.firlatSonucu(s, nil)
		return
	}
	if o.a.Firlat == nil {
		o.firlatSonucu(s, errors.New("cihazlar arası gönderim bu çalışmada yok"))
		return
	}
	fl.mu.Lock()
	switch {
	case fl.suruyor:
		fl.mu.Unlock()
		o.firlatSonucu(s, errors.New("bir gönderim sürüyor"))
		return
	case fl.sonHedef == e.Hedef && time.Since(fl.sonZaman) < firlatAraligiT:
		fl.mu.Unlock()
		o.yaz("fırlatma çok sık geldi, atıldı: %s", e)
		return
	}
	fl.suruyor, fl.sonHedef, fl.sonZaman = true, e.Hedef, time.Now()
	fl.mu.Unlock()
	go func() {
		defer func() {
			fl.mu.Lock()
			fl.suruyor = false
			fl.mu.Unlock()
		}()
		ctx, iptal := context.WithTimeout(context.Background(), firlatEnUzun)
		defer iptal()
		go func() {
			select {
			case <-o.kapanis:
				iptal()
			case <-ctx.Done():
			}
		}()
		r, err := o.a.Firlat.Gonder(ctx, e.Hedef, hareket)
		if err == nil && r != nil {
			if r.HedefAd != "" {
				s.HedefAd = r.HedefAd
			}
			s.Ozet = r.Ozet
			if r.Hata != "" {
				err = errors.New(firlatNedeni(r))
			}
		} else if err == nil {
			err = errors.New("yanıt yok")
		}
		o.firlatSonucu(s, err)
	}()
}

// firlatNedeni, merkezin hata kodunu ve nedenini kisa Turkce metne cevirir.
func firlatNedeni(r *protokol.FirlatSonuc) string {
	if r.Neden != "" {
		return kisaltMetin(r.Neden, 200)
	}
	switch r.Hata {
	case protokol.HataFirlatIzinYok:
		return "el izni merkezden kapalı"
	case protokol.HataIcerikYok:
		return "gönderilecek bir şey yok (pano boş, Gezgin'de seçim yok)"
	case protokol.HataIcerikDesteklenmiyor:
		return "hedef bu içeriği almıyor"
	case protokol.HataHedefYok:
		return "hedef çevrimdışı"
	}
	return r.Hata
}

// firlatSonucu, sonucu gunluge ve sayfaya yazar (metin icerigi yazilmaz).
func (o *Oturum) firlatSonucu(s el.FirlatSonucu, err error) {
	ad := s.HedefAd
	if ad == "" {
		ad = s.Hedef
	}
	switch {
	case err != nil:
		s.Neden = err.Error()
		o.yaz("fırlatma %s yapılmadı: %v", ad, err)
	case s.Kip == KipAlistirma:
		s.Tamam = true
		o.yaz("ALIŞTIRMA fırlatma: %s (gönderilmedi)", ad)
	default:
		s.Tamam = true
		o.yaz("fırlatma: %s: %s", ad, s.Ozet)
	}
	if p := o.pen(); p != nil {
		_ = p.Gonder("firlat_sonuc", s)
	}
	if h := o.a.Kancalar.Firlat; h != nil {
		h(s)
	}
}
