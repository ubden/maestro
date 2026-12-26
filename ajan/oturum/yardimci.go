// Paket oturum, ajanin kullanici oturumunda calisan parcasini (oturum
// yardimcisi) uygular: servisin oturum borusuna baglanir, servisin aktardigi
// gorevleri (kabuk, claude, dosya_*, kilitle) kullanicinin kimligi, profili
// ve ortamiyla yurutur, tepsi simgesini servisten gelen durumla gunceller.
//
// Bu dosyadaki boru protokolu isletim sisteminden bagimsizdir; Windows'a
// ozgu baglanma, tek ornek kilidi ve tepsi calistir_windows.go'dadir.
package oturum

import (
	"context"
	"encoding/json"
	"errors"
	"io"
	"net"
	"os"
	"sync"
	"time"

	"github.com/ubden/maestro/ajan/istemci"
	"github.com/ubden/maestro/ajan/oturumipc"
)

// ErrKapanIstendi, servis parcadan kapanmasini istediginde (servis duruyor,
// surum farkli) Hizmet'in dondurdugu hatadir.
var ErrKapanIstendi = errors.New("servis kapanmamızı istedi")

// HizmetAyari, tek boru baglantisinin ayarlaridir.
type HizmetAyari struct {
	// Istemci, gorevleri yurutur (OturumIsleri acik olmali ki kilitle calissin).
	Istemci *istemci.Istemci
	// Surum, merhaba'da bildirilir; servis farkli surumu kapatir.
	Surum string
	// Oturum ve Kullanici, merhaba'da bildirilir.
	Oturum    uint32
	Kullanici string
	// Claude, claude ikilisinin bu kullanicida bulunup bulunmadigidir.
	Claude bool
	// Yetenekler (Asama 9), parcanin oturum gorevlerinin yetenekleridir
	// (Istemci.OturumYetenekleri); merhaba'da servise bildirilir.
	Yetenekler []string
	// Durum, servisten gelen her durumla cagrilir (tepsi).
	Durum func(*oturumipc.Durum)
	// Gunluk (bos olabilir), baglanti surdukce gunluk satirlarini servise
	// ayni yaziciyla iletir (satirlar karismasin).
	Gunluk *GunlukYazici
	// Bilet (bos olabilir), masa vekilinin bilet istemcisidir (Asama 7.3):
	// baglanti surdukce bu boruyu kullanir, masa_bilet yanitlarini alir.
	Bilet *MasaBiletci
	// BoruKaydi (bos olabilir; yalniz sinama), servisten gelen ham boru
	// baytlarinin kopyasinin yazildigi yerdir.
	BoruKaydi io.Writer
	// MasaDurum (bos olabilir; Asama 7.5), masa denetleyicisinin durumunu
	// servise iletir; baglanti surdukce bu boruyu kullanir.
	MasaDurum *MasaDurumYayini
	// Firlat (bos olabilir; Asama 13.8), el kontrolunun firlatma istemcisidir:
	// baglanti surdukce bu boruyu kullanir, firlat_yanit satirlarini alir.
	Firlat *Firlatici
	// SonGirdi (bos olabilir; 0.7.23), oturumdaki gercek son kullanici
	// girdisinin anini dondurur (sifir: bilinmiyor); baglanti surdukce
	// SonGirdiAraligi'nda okunur, degisince son_girdi olarak yollanir.
	SonGirdi func() time.Time
}

// Hizmet, kurulmus boru baglantisi uzerinde servisle konusur: merhaba yollar,
// hosgeldin bekler, gorevleri yurutur. Baglanti koparsa ya da baglam
// iptal edilirse suren gorevleri oldurup doner. Servis kapan derse
// ErrKapanIstendi (neden ile) doner.
func Hizmet(ctx context.Context, conn net.Conn, a HizmetAyari) (neden string, err error) {
	defer conn.Close()
	ctx, iptal := context.WithCancelCause(ctx)
	defer iptal(nil)
	go func() {
		<-ctx.Done()
		_ = conn.Close()
	}()
	yazici := oturumipc.YeniYazici(conn)
	var kaynak io.Reader = conn
	if a.BoruKaydi != nil {
		kaynak = io.TeeReader(conn, a.BoruKaydi)
	}
	okuyucu := oturumipc.YeniOkuyucu(kaynak)
	if a.Gunluk != nil {
		a.Gunluk.Bagla(yazici)
		defer a.Gunluk.Bagla(nil)
	}
	if a.Bilet != nil {
		a.Bilet.bagla(yazici)
		defer a.Bilet.bagla(nil)
	}
	if a.Firlat != nil {
		a.Firlat.bagla(yazici)
		defer a.Firlat.bagla(nil)
	}
	if err := yazici.Yaz(oturumipc.Ileti{
		T: oturumipc.TMerhaba, Surum: a.Surum, PID: os.Getpid(),
		Oturum: a.Oturum, Kullanici: a.Kullanici, Claude: a.Claude, Yetenekler: a.Yetenekler,
	}); err != nil {
		return "", err
	}
	if a.MasaDurum != nil {
		a.MasaDurum.bagla(yazici) // merhaba'dan sonra: son masa durumu
		defer a.MasaDurum.bagla(nil)
	}
	if a.SonGirdi != nil {
		go sonGirdiYayini(ctx, yazici, a.SonGirdi, SonGirdiAraligi)
	}

	var (
		mu       sync.Mutex
		gorevler = map[string]context.CancelCauseFunc{}
		bekleyen sync.WaitGroup
	)
	defer func() {
		mu.Lock()
		for _, g := range gorevler {
			g(istemci.ErrOturumBitti)
		}
		mu.Unlock()
		bekleyen.Wait()
	}()

	kabul := false
	for {
		var m oturumipc.Ileti
		if err := okuyucu.Oku(&m); err != nil {
			if ctx.Err() != nil {
				return "", context.Cause(ctx)
			}
			if errors.Is(err, io.EOF) {
				return "", errors.New("servis boruyu kapattı")
			}
			return "", err
		}
		switch m.T {
		case oturumipc.THosgeldin:
			kabul = true
		case oturumipc.TKapan:
			return m.Neden, ErrKapanIstendi
		case oturumipc.TDurum:
			if a.Durum != nil && m.Durum != nil {
				a.Durum(m.Durum)
			}
		case oturumipc.TGorev:
			if !kabul {
				continue
			}
			g := m
			gctx, giptal := context.WithCancelCause(ctx)
			if g.ZamanAsimiSn > 0 {
				var sureIptal context.CancelFunc
				gctx, sureIptal = context.WithTimeoutCause(gctx, time.Duration(g.ZamanAsimiSn)*time.Second, istemci.ErrGorevZamanAsimi)
				ust := giptal
				giptal = func(e error) { ust(e); sureIptal() }
			}
			mu.Lock()
			if _, var_ := gorevler[g.Gorev]; var_ {
				mu.Unlock()
				giptal(nil)
				continue
			}
			gorevler[g.Gorev] = giptal
			bekleyen.Add(1)
			mu.Unlock()
			go func() {
				defer bekleyen.Done()
				kod, hata, sonuc := a.Istemci.GorevYurut(gctx, g.Tur, g.Arg, func(akis, veri string) {
					if veri == "" {
						return
					}
					_ = yazici.Yaz(oturumipc.Ileti{T: oturumipc.TCikti, Gorev: g.Gorev, Akis: akis, Veri: veri})
				})
				mu.Lock()
				delete(gorevler, g.Gorev)
				mu.Unlock()
				giptal(nil)
				b := oturumipc.Ileti{T: oturumipc.TBitti, Gorev: g.Gorev, Kod: kod, Hata: hata}
				if sonuc != nil {
					if ham, err := json.Marshal(sonuc); err == nil && string(ham) != "null" {
						b.Sonuc = ham
					}
				}
				_ = yazici.Yaz(b)
			}()
		case oturumipc.TIptal:
			mu.Lock()
			g := gorevler[m.Gorev]
			mu.Unlock()
			if g != nil {
				g(istemci.ErrGorevIptal)
			}
		case oturumipc.TMasaBilet:
			if a.Bilet != nil {
				a.Bilet.yanit(m)
			}
		case oturumipc.TFirlatYanit:
			if a.Firlat != nil {
				a.Firlat.yanit(m)
			}
		}
	}
}

// GunlukYazici, gunluk satirlarini servise ileten io.Writer'dir (log.Logger
// ile kullanilir). Baglanti yokken satirlar atilir.
type GunlukYazici struct {
	mu     sync.Mutex
	yazici *oturumipc.Yazici
}

// Bagla, gunlugun yazilacagi boru yazicisini degistirir (nil: atilir).
func (g *GunlukYazici) Bagla(y *oturumipc.Yazici) {
	g.mu.Lock()
	g.yazici = y
	g.mu.Unlock()
}

func (g *GunlukYazici) Write(p []byte) (int, error) {
	g.mu.Lock()
	y := g.yazici
	g.mu.Unlock()
	if y != nil {
		metin := string(p)
		for len(metin) > 0 && (metin[len(metin)-1] == '\n' || metin[len(metin)-1] == '\r') {
			metin = metin[:len(metin)-1]
		}
		_ = y.Yaz(oturumipc.Ileti{T: oturumipc.TGunluk, Veri: metin})
	}
	return len(p), nil
}
