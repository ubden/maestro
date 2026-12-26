package masadenet

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"io/fs"
	"net/http"
	"os"
	"path/filepath"
	"sync"
	"time"

	"github.com/ubden/maestro/ajan/masavekil"
	"github.com/ubden/maestro/protokol"
)

// BiletOnbellegi, oturum borusundan alinan masa biletlerini paylastirir
// (Asama 7.5): bostaki ayar okumalari ve vekil ayni bileti kullanir;
// boylece bostayken saatte en cok ~ (60 dk / bilet omru) bilet alinir ve
// yenilenen bir bilet ailesi bostayken acik tutulmaz (yenilemeyi yalniz
// calisan vekil yapar). Merkezin siniri ajan basina dakikada 30 bilettir.
type BiletOnbellegi struct {
	kaynak masavekil.BiletKaynagi
	// EnAzKalan, onbellekteki biletin verilmesi icin kalmasi gereken en az
	// suredir (varsayilan 2 dk; vekil bitisten 2 dk once yeniler).
	EnAzKalan time.Duration
	// Simdi (bos olabilir; sinama), saattir.
	Simdi func() time.Time

	mu       sync.Mutex
	son      *masavekil.Bilet
	bitis    time.Time
	aliniyor chan struct{}
	sonHata  error
	alinan   int // kaynaktan alinan (yeni ve yenilenen) bilet sayisi
}

// YeniBiletOnbellegi, kaynagi onbellekle sarar.
func YeniBiletOnbellegi(kaynak masavekil.BiletKaynagi) *BiletOnbellegi {
	return &BiletOnbellegi{kaynak: kaynak, EnAzKalan: 2 * time.Minute}
}

func (o *BiletOnbellegi) simdi() time.Time {
	if o.Simdi != nil {
		return o.Simdi()
	}
	return time.Now()
}

// BiletAl, masavekil.BiletKaynagi'dir: yenile bossa onbellekte yeterince
// omru kalan bilet varsa onu (kalan omruyle) verir, yoksa (ayni anda tek
// istekle) kaynaktan alir; yenile doluysa kaynaga iletir ve sonucu saklar.
func (o *BiletOnbellegi) BiletAl(ctx context.Context, yenile string) (masavekil.Bilet, error) {
	if yenile != "" {
		b, err := o.kaynak(ctx, yenile)
		o.mu.Lock()
		if err == nil {
			o.alinan++
			o.sakla(b)
		} else if o.son != nil && o.son.Deger == yenile {
			o.son = nil
		}
		o.mu.Unlock()
		return b, err
	}
	for {
		o.mu.Lock()
		if o.son != nil {
			if kalan := o.bitis.Sub(o.simdi()); kalan >= o.EnAzKalan {
				b := *o.son
				b.Sure = kalan
				o.mu.Unlock()
				return b, nil
			}
		}
		if k := o.aliniyor; k != nil {
			o.mu.Unlock()
			select {
			case <-k:
			case <-ctx.Done():
				return masavekil.Bilet{}, ctx.Err()
			}
			o.mu.Lock()
			if o.son == nil && o.sonHata != nil {
				err := o.sonHata
				o.mu.Unlock()
				return masavekil.Bilet{}, err
			}
			o.mu.Unlock()
			continue
		}
		k := make(chan struct{})
		o.aliniyor = k
		o.mu.Unlock()
		b, err := o.kaynak(ctx, "")
		o.mu.Lock()
		o.aliniyor = nil
		close(k)
		o.sonHata = err
		if err == nil {
			o.alinan++
			o.sakla(b)
		}
		o.mu.Unlock()
		return b, err
	}
}

func (o *BiletOnbellegi) sakla(b masavekil.Bilet) {
	k := b
	o.son, o.bitis = &k, o.simdi().Add(b.Sure)
}

// Unut, bileti onbellekten atar (deger bossa hangisi olursa).
func (o *BiletOnbellegi) Unut(deger string) {
	o.mu.Lock()
	if o.son != nil && (deger == "" || o.son.Deger == deger) {
		o.son = nil
	}
	o.mu.Unlock()
}

// Alinan, kaynaktan alinan bilet sayisidir (tani ve sinama).
func (o *BiletOnbellegi) Alinan() int {
	o.mu.Lock()
	defer o.mu.Unlock()
	return o.alinan
}

// AyarYolu, panelin masa ayari ucudur (merkezde /pwa/ajan/masa/masa/ayar).
const AyarYolu = "/masa/ayar"

// AyarOkuyucu, Ayar.AyarOku'dur: onbellekten bilet alir ve GET /masa/ayar'i
// merkeze dogrudan (vekilsiz) yollar. 401'de bilet atilip bir kez taze
// biletle denenir. Hata siniflari: bilet masa_yok ya da yanit 404 →
// ErrMerkezDesteklemiyor; masa_kapali → ErrAjanMasaKapali; digerleri
// ErrUlasilamadi. hc bos olabilir (masavekil'in varsayilan istemcisi).
func AyarOkuyucu(o *BiletOnbellegi, hc *http.Client) func(context.Context) (MerkezAyari, error) {
	return func(ctx context.Context) (MerkezAyari, error) {
		for deneme := 0; ; deneme++ {
			b, err := o.BiletAl(ctx, "")
			if err != nil {
				return MerkezAyari{}, biletHatasiSinifi(err)
			}
			y, err := masavekil.MerkezGet(ctx, hc, b, AyarYolu)
			if err != nil {
				return MerkezAyari{}, fmt.Errorf("%w: %v", ErrUlasilamadi, err)
			}
			govde, err := io.ReadAll(io.LimitReader(y.Body, 4096))
			y.Body.Close()
			switch {
			case y.StatusCode == http.StatusUnauthorized && deneme == 0:
				o.Unut(b.Deger)
				continue
			case y.StatusCode == http.StatusNotFound:
				return MerkezAyari{}, fmt.Errorf("%w (GET %s: 404)", ErrMerkezDesteklemiyor, AyarYolu)
			case y.StatusCode != http.StatusOK || err != nil:
				return MerkezAyari{}, fmt.Errorf("%w (GET %s: HTTP %d)", ErrUlasilamadi, AyarYolu, y.StatusCode)
			}
			var a struct {
				Dinleme    *bool           `json:"dinleme"`
				Hassasiyet int             `json:"hassasiyet"`
				Mikrofon   json.RawMessage `json:"mikrofon"`
			}
			if err := json.Unmarshal(govde, &a); err != nil || a.Dinleme == nil {
				return MerkezAyari{}, fmt.Errorf("%w (masa ayarı yanıtı bozuk)", ErrUlasilamadi)
			}
			m := MerkezAyari{Dinleme: *a.Dinleme, Hassasiyet: a.Hassasiyet, Mikrofon: mikrofonCoz(a.Mikrofon)}
			if m.Hassasiyet < 1 || m.Hassasiyet > 10 {
				m.Hassasiyet = VarsayilanHassasiyet
			}
			return m, nil
		}
	}
}

// mikrofonCoz, /masa/ayar yanitindaki "mikrofon" alanidir:
// {kimlik, ad}. Alan yoksa (eski panel, Windows varsayilani secili) ya da
// bozuksa bos secim: dinleyici Windows'un varsayilan aygitini dinler.
func mikrofonCoz(ham json.RawMessage) MikrofonSecimi {
	var m MikrofonSecimi
	if len(ham) == 0 || json.Unmarshal(ham, &m) != nil {
		return MikrofonSecimi{}
	}
	return m.duzgun()
}

// GirisDenetleyici (Asama 7.5 duzeltmesi), Ayar.GirisDenetle'dir:
// onbellekten bilet alir ve masavekil.GirisDenetle ile sayfanin girisini
// denetler. Yolda degismisse ErrSayfaDegisti sarar; 401'de bilet atilip bir
// kez taze biletle denenir.
func GirisDenetleyici(o *BiletOnbellegi, hc *http.Client) func(context.Context) (string, error) {
	return func(ctx context.Context) (string, error) {
		b, err := o.BiletAl(ctx, "")
		if err != nil {
			return "", biletHatasiSinifi(err)
		}
		g, err := masavekil.GirisDenetle(ctx, hc, b)
		var dh *masavekil.DonusumHatasi
		if errors.As(err, &dh) {
			return g.String(), fmt.Errorf("%w (%s)", ErrSayfaDegisti, dh.Neden)
		}
		return g.String(), err
	}
}

// biletHatasiSinifi, bilet kaynaginin hatasini siniflar.
func biletHatasiSinifi(err error) error {
	var bh *masavekil.BiletHatasi
	if errors.As(err, &bh) {
		switch bh.Kod {
		case protokol.HataMasaYok:
			return fmt.Errorf("%w (%s)", ErrMerkezDesteklemiyor, bh.Kod)
		case protokol.HataMasaKapali:
			return fmt.Errorf("%w (%s)", ErrAjanMasaKapali, bh.Kod)
		case protokol.HataMasaIzinYok:
			return fmt.Errorf("%w (%s)", ErrMasaIzinYok, bh.Kod)
		}
	}
	return fmt.Errorf("%w: %v", ErrUlasilamadi, err)
}

// DosyaKayitci, kalici yerel durumu bir JSON dosyasinda tutar (kullanici
// basina: %LOCALAPPDATA%\Maestro\masa\ayar.json). Yazim atomiktir.
type DosyaKayitci struct{ Yol string }

// Oku, kaydi okur; dosya yoksa bos kayit.
func (k DosyaKayitci) Oku() (Kayit, error) {
	var r Kayit
	ham, err := os.ReadFile(k.Yol)
	if errors.Is(err, fs.ErrNotExist) {
		return r, nil
	}
	if err != nil {
		return r, err
	}
	if err := json.Unmarshal(ham, &r); err != nil {
		return Kayit{}, fmt.Errorf("%s bozuk: %w", k.Yol, err)
	}
	return r, nil
}

// Yaz, kaydi atomik yazar.
func (k DosyaKayitci) Yaz(r Kayit) error {
	if err := os.MkdirAll(filepath.Dir(k.Yol), 0o700); err != nil {
		return err
	}
	ham, err := json.MarshalIndent(r, "", " ")
	if err != nil {
		return err
	}
	gecici := k.Yol + ".yeni"
	if err := os.WriteFile(gecici, append(ham, '\n'), 0o600); err != nil {
		return err
	}
	return os.Rename(gecici, k.Yol)
}
