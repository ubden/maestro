package servis

import (
	"context"
	"encoding/json"
	"errors"
	"io"
	"log"
	"math"
	"net"
	"strconv"
	"sync"
	"sync/atomic"
	"time"

	"github.com/ubden/maestro/ajan/istemci"
	"github.com/ubden/maestro/ajan/oturumipc"
	"github.com/ubden/maestro/protokol"
)

const (
	// iptalBeklemesi, iptal yollandiktan sonra parcanin "bitti" demesi icin
	// beklenen en uzun suredir; sonra gorev kesilmis sayilir.
	iptalBeklemesi = 15 * time.Second
	// guvenlikPayi, parcaya bildirilen zaman asimina eklenen suredir (asil
	// zaman asimi servistedir; parcanin suresi yalniz guvenlik agidir).
	guvenlikPayi = 30 * time.Second
	// merhabaSuresi, parcanin ilk satiri yollamasi icin beklenen suredir.
	merhabaSuresi = 10 * time.Second
)

// aktarilan, parcada suren tek gorevdir.
type aktarilan struct {
	cikti istemci.CiktiYaz
	bitti chan oturumipc.Ileti // 1 tamponlu
}

// yardimciBaglantisi, servisin tek oturum parcasiyla olan boru baglantisidir.
// Gorevleri parcaya aktarir, akan ciktiyi geri iletir.
type yardimciBaglantisi struct {
	conn    net.Conn
	yazici  *oturumipc.Yazici
	merhaba oturumipc.Ileti
	gunluk  *log.Logger

	mu       sync.Mutex
	bekleyen map[string]*aktarilan
	sayac    atomic.Uint64
	kapandi  chan struct{}
	kapanBir sync.Once

	// oturum, servisin bu boru icin DOGRULADIGI Windows oturumudur (parcanin
	// merhaba'daki beyani degil); masa biletleri bu oturuma baglanir.
	oturum uint32
	// biletIste (bos olabilir), parcanin masa_bilet_iste satirini yanitlar
	// (Asama 7.3). Donen satirin T ve Istek alanlarini cagiran doldurur.
	biletIste func(ctx context.Context, oturum uint32, istek oturumipc.Ileti) oturumipc.Ileti
	// biletSuruyor, parca basina suren bilet istegi sayisini sinirlar.
	biletSuruyor atomic.Int32
	// masa, parcanin son bildirdigi masa durumudur (Asama 7.5; yoksa nil);
	// masaDegisti (bos olabilir) her yeni bildirimde cagrilir.
	masa        atomic.Pointer[protokol.MasaBilgisi]
	masaDegisti func()
	// firlatIste (bos olabilir; Asama 13.8), parcanin firlat_iste satirini
	// yanitlar (merkeze sorar). Donen satirin T ve Istek alanlarini cagiran
	// doldurur.
	firlatIste func(ctx context.Context, istek oturumipc.Ileti) oturumipc.Ileti
	// firlatSuruyor, parca basina suren firlatma istegi sayisini sinirlar.
	firlatSuruyor atomic.Int32
	// sonGirdi (0.7.23), parcanin son bildirdigi gercek son kullanici
	// girdisinin anidir (Unix ms; 0 bilinmiyor). Merkeze nabizla gider.
	sonGirdi atomic.Int64
}

// enCokFirlatIstegi, bir parcanin ayni anda bekletebilecegi firlatma istegidir.
const enCokFirlatIstegi = 4

// enCokBiletIstegi, bir parcanin ayni anda bekletebilecegi bilet istegidir.
const enCokBiletIstegi = 4

// biletSuresi, bir bilet isteginin servisteki en uzun suresidir.
const biletSuresi = 20 * time.Second

// merhabaOku, yeni baglantinin ilk satirini (merhaba) bekler.
func merhabaOku(conn net.Conn) (*oturumipc.Okuyucu, oturumipc.Ileti, error) {
	ok := oturumipc.YeniOkuyucu(conn)
	_ = conn.SetReadDeadline(time.Now().Add(merhabaSuresi))
	var m oturumipc.Ileti
	err := ok.Oku(&m)
	_ = conn.SetReadDeadline(time.Time{})
	if err != nil {
		return nil, m, err
	}
	if m.T != oturumipc.TMerhaba {
		return nil, m, errors.New("ilk satır merhaba değil")
	}
	return ok, m, nil
}

// yeniYardimciBaglantisi, merhabasi okunmus baglantiyi kurar; okuma dongusu
// basla ile baslar.
func yeniYardimciBaglantisi(conn net.Conn, merhaba oturumipc.Ileti, gunluk *log.Logger) *yardimciBaglantisi {
	return &yardimciBaglantisi{
		conn:     conn,
		yazici:   oturumipc.YeniYazici(conn),
		merhaba:  merhaba,
		gunluk:   gunluk,
		bekleyen: map[string]*aktarilan{},
		kapandi:  make(chan struct{}),
	}
}

// basla, okuma dongusunu baslatir. bitince (bos olabilir) baglanti
// kapaninca cagrilir.
func (y *yardimciBaglantisi) basla(ok *oturumipc.Okuyucu, bitince func()) {
	go func() {
		y.okumaDongusu(ok)
		y.kapat()
		if bitince != nil {
			bitince()
		}
	}()
}

// kapat, baglantiyi kapatir; bekleyen gorevler oturum_koptu ile biter.
func (y *yardimciBaglantisi) kapat() {
	y.kapanBir.Do(func() {
		close(y.kapandi)
		_ = y.conn.Close()
	})
}

// yaz, satiri parcaya yollar.
func (y *yardimciBaglantisi) yaz(m oturumipc.Ileti) error {
	select {
	case <-y.kapandi:
		return io.ErrClosedPipe
	default:
	}
	return y.yazici.Yaz(m)
}

func (y *yardimciBaglantisi) okumaDongusu(ok *oturumipc.Okuyucu) {
	for {
		var m oturumipc.Ileti
		if err := ok.Oku(&m); err != nil {
			return
		}
		switch m.T {
		case oturumipc.TCikti:
			y.mu.Lock()
			a := y.bekleyen[m.Gorev]
			y.mu.Unlock()
			if a != nil && m.Veri != "" {
				akis := protokol.AkisOut
				if m.Akis == protokol.AkisErr {
					akis = protokol.AkisErr
				}
				a.cikti(akis, m.Veri)
			}
		case oturumipc.TBitti:
			y.mu.Lock()
			a := y.bekleyen[m.Gorev]
			delete(y.bekleyen, m.Gorev)
			y.mu.Unlock()
			if a != nil {
				a.bitti <- m
			}
		case oturumipc.TGunluk:
			if y.gunluk != nil && m.Veri != "" {
				y.gunluk.Printf("[oturum %d] %s", y.merhaba.Oturum, m.Veri)
			}
		case oturumipc.TMasaBiletIste:
			y.masaBiletIstegi(m)
		case oturumipc.TFirlatIste:
			y.firlatIstegi(m)
		case oturumipc.TSonGirdi:
			if m.SonGirdi >= 0 {
				y.sonGirdi.Store(m.SonGirdi)
			}
		case oturumipc.TMasaDurum:
			if m.Masa != nil {
				k := *m.Masa
				if eski := y.masa.Swap(&k); eski == nil || !eski.Esit(k) {
					if y.masaDegisti != nil {
						y.masaDegisti()
					}
				}
			}
		}
	}
}

// masaBiletIstegi, parcanin bilet istegini (ayri goroutine'de) yanitlar.
// Yanit yalniz bileti, suresini ve merkez adresini tasir; ajan belirteci
// hicbir zaman boruya yazilmaz.
func (y *yardimciBaglantisi) masaBiletIstegi(m oturumipc.Ileti) {
	yanit := func(i oturumipc.Ileti) {
		i.T, i.Istek = oturumipc.TMasaBilet, m.Istek
		_ = y.yaz(i)
	}
	if y.biletIste == nil {
		yanit(oturumipc.Ileti{Hata: protokol.HataDesteklenmiyor})
		return
	}
	if len(m.Istek) > 64 || len(m.Yenile) > 128 {
		yanit(oturumipc.Ileti{Hata: protokol.HataGecersizIstek})
		return
	}
	if y.biletSuruyor.Add(1) > enCokBiletIstegi {
		y.biletSuruyor.Add(-1)
		yanit(oturumipc.Ileti{Hata: protokol.HataCokFazlaIstek})
		return
	}
	go func() {
		defer y.biletSuruyor.Add(-1)
		ctx, iptal := context.WithTimeout(context.Background(), biletSuresi)
		defer iptal()
		yanit(y.biletIste(ctx, y.oturum, m))
	}()
}

// firlatIstegi, parcanin firlatma istegini (ayri goroutine'de) yanitlar.
func (y *yardimciBaglantisi) firlatIstegi(m oturumipc.Ileti) {
	yanit := func(i oturumipc.Ileti) {
		i.T, i.Istek = oturumipc.TFirlatYanit, m.Istek
		_ = y.yaz(i)
	}
	if y.firlatIste == nil {
		yanit(oturumipc.Ileti{Hata: protokol.HataDesteklenmiyor})
		return
	}
	if len(m.Istek) > 64 || len(m.Arg) == 0 || len(m.Arg) > protokol.FirlatEnCokMetin+8<<10 {
		yanit(oturumipc.Ileti{Hata: protokol.HataGecersizIstek})
		return
	}
	if y.firlatSuruyor.Add(1) > enCokFirlatIstegi {
		y.firlatSuruyor.Add(-1)
		yanit(oturumipc.Ileti{Hata: protokol.HataCokFazlaIstek})
		return
	}
	go func() {
		defer y.firlatSuruyor.Add(-1)
		ctx, iptal := context.WithTimeout(context.Background(), istemci.FirlatSuresi+time.Minute)
		defer iptal()
		yanit(y.firlatIste(ctx, m))
	}()
}

// sonucCevir, parcanin ham sonucunu gorev sonucuna cevirir (bos ise nil:
// merkeze "sonuc" alani hic gitmez).
func sonucCevir(ham json.RawMessage) any {
	if len(ham) == 0 || string(ham) == "null" {
		return nil
	}
	return ham
}

// yurut, gorevi parcada yurutur; istemci.Yurutucu bicimindedir. Cikti
// geldikce cikti'ya verilir. Baglam kesilirse parcaya iptal yollanir ve
// parcanin bitirmesi (surec agacini oldurmesi) beklenir; hata kodunu cagiran
// (istemci.gorevAl) baglamin nedenine gore koyar, boylece zaman asimi ve
// iptal yerel gorevle ayni sonucu verir.
func (y *yardimciBaglantisi) yurut(tur string) istemci.Yurutucu {
	return func(ctx context.Context, arg json.RawMessage, cikti istemci.CiktiYaz) (int, string, any) {
		id := "y" + strconv.FormatUint(y.sayac.Add(1), 10)
		a := &aktarilan{cikti: cikti, bitti: make(chan oturumipc.Ileti, 1)}
		y.mu.Lock()
		y.bekleyen[id] = a
		y.mu.Unlock()
		defer func() {
			y.mu.Lock()
			delete(y.bekleyen, id)
			y.mu.Unlock()
		}()
		zaman := 0
		if son, var_ := ctx.Deadline(); var_ {
			zaman = int(math.Ceil((time.Until(son) + guvenlikPayi).Seconds()))
		}
		if err := y.yaz(oturumipc.Ileti{T: oturumipc.TGorev, Gorev: id, Tur: tur, Arg: arg, ZamanAsimiSn: zaman}); err != nil {
			cikti(protokol.AkisErr, "oturum parçasına görev iletilemedi: "+err.Error()+"\n")
			return -1, protokol.HataOturumKoptu, nil
		}
		select {
		case b := <-a.bitti:
			return b.Kod, b.Hata, sonucCevir(b.Sonuc)
		case <-y.kapandi:
			cikti(protokol.AkisErr, "oturum parçası görev sürerken kapandı\n")
			return -1, protokol.HataOturumKoptu, nil
		case <-ctx.Done():
		}
		_ = y.yaz(oturumipc.Ileti{T: oturumipc.TIptal, Gorev: id})
		t := time.NewTimer(iptalBeklemesi)
		defer t.Stop()
		select {
		case b := <-a.bitti:
			return -1, b.Hata, sonucCevir(b.Sonuc)
		case <-y.kapandi:
		case <-t.C:
			if y.gunluk != nil {
				y.gunluk.Printf("oturum parçası iptal edilen görevi %s içinde bitirmedi (%s)", iptalBeklemesi, id)
			}
		}
		return -1, "", nil
	}
}

// durumYolla, tepsiye durum iter.
func (y *yardimciBaglantisi) durumYolla(d *oturumipc.Durum) error {
	return y.yaz(oturumipc.Ileti{T: oturumipc.TDurum, Durum: d})
}

// kapanIste, parcadan cikmasini ister.
func (y *yardimciBaglantisi) kapanIste(neden string) error {
	return y.yaz(oturumipc.Ileti{T: oturumipc.TKapan, Neden: neden})
}
