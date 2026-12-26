package adb

import (
	"context"
	"errors"
	"fmt"
	"io"
	"net"
	"strings"
	"sync"
	"sync/atomic"
	"time"
)

// Baglanma hatalari. Cagiran bunlari kullaniciya anlasilir duruma cevirir
// (ajan/tv: onay_bekleniyor, eslesme_yok, adb_kapali...).
var (
	// ErrYetkisiz: cihaz imzamizi kabul etmedi (anahtarimizi tanimiyor) ve
	// eslesme istenmedi (Ayar.EslesmeIste false): acik anahtar gonderilmedi,
	// televizyonda hicbir pencere acilmadi.
	ErrYetkisiz = errors.New("adb: cihaz bu anahtarı tanımıyor (eşleşme yok)")
	// ErrOnayBekleniyor: acik anahtar gonderildi, televizyondaki izin sorusu
	// bekleme suresinde yanitlanmadi.
	ErrOnayBekleniyor = errors.New("adb: televizyonda izin bekleniyor")
	// ErrOnayReddedildi: acik anahtar gonderildikten sonra cihaz baglantiyi
	// kapatti (izin verilmedi).
	ErrOnayReddedildi = errors.New("adb: televizyon izin vermedi")
	// ErrTLS: cihaz STLS istedi (Android 11+ kablosuz hata ayiklama eslesmesi);
	// bu istemci TLS konusmaz.
	ErrTLS = errors.New("adb: cihaz TLS (kablosuz hata ayıklama eşleşmesi) istiyor")
	// ErrKapandi: baglanti kapandi.
	ErrKapandi = errors.New("adb: bağlantı kapandı")
	// ErrServisReddedildi: cihaz istenen servisi acmadi (OPEN'a CLSE).
	ErrServisReddedildi = errors.New("adb: cihaz servisi açmadı")
)

// BaglanmaHatasi, TCP baglantisinin kurulamadigini soyler (port kapali,
// cihaz kapali, ag yok).
type BaglanmaHatasi struct{ Err error }

func (h *BaglanmaHatasi) Error() string { return "adb: bağlanılamadı: " + h.Err.Error() }
func (h *BaglanmaHatasi) Unwrap() error { return h.Err }

// Ayar, baglantinin ayarlaridir.
type Ayar struct {
	Anahtar *Anahtar
	// AnahtarAdi, acik anahtarla birlikte gonderilen addir ("maestro@host");
	// bazi cihazlar izin penceresinde gosterir.
	AnahtarAdi string
	// EslesmeIste, imza reddedilirse acik anahtari gonderir (televizyonda
	// "USB hata ayiklamaya izin verilsin mi?" penceresi acilir). Yalniz
	// kullanicinin istedigi eslesmede (tv ekle) verilir; kesif ve kimlik denetimi
	// bunu HICBIR ZAMAN yapmaz.
	EslesmeIste bool
	// OnayBekleme, acik anahtar gonderildikten sonra CNXN icin en cok bekleme
	// suresidir (0: 45 sn).
	OnayBekleme time.Duration
	// OnayBekleniyor, acik anahtar gonderilince (parmak iziyle) cagrilir.
	OnayBekleniyor func(parmakIzi string)
	// Sure, TCP baglantisi ve el sikismanin en cok suresidir (0: 5 sn).
	Sure time.Duration
	// Cevirici, TCP baglantisini kurar (sinama icin; nil: net.Dialer).
	Cevirici func(ctx context.Context, ag, adres string) (net.Conn, error)
}

// Baglanti, kimligi dogrulanmis (CNXN alinmis) bir ADB baglantisidir.
type Baglanti struct {
	conn       net.Conn
	banner     string
	ozellikler map[string]bool
	surum      uint32
	enBuyuk    uint32
	saglama    bool // gelen saglama denetlenir (karsi uc eski surum)

	yazMu   sync.Mutex
	mu      sync.Mutex
	akislar map[uint32]*akis
	sayac   atomic.Uint32

	kapandi  chan struct{}
	kapatBir sync.Once
	hata     error
}

// hostKimligi, CNXN yukudur. Yalniz destekledigimiz ozellikler bildirilir.
const hostKimligi = "host::features=shell_v2,cmd"

// Baglan, adrese (ip:port) baglanir ve el sikisir. Imza reddedilirse ve
// EslesmeIste false ise ErrYetkisiz doner (acik anahtar gonderilmez).
func Baglan(ctx context.Context, adres string, ayar Ayar) (*Baglanti, error) {
	if ayar.Anahtar == nil {
		return nil, errors.New("adb: anahtar yok")
	}
	sure := ayar.Sure
	if sure <= 0 {
		sure = 5 * time.Second
	}
	onay := ayar.OnayBekleme
	if onay <= 0 {
		onay = 45 * time.Second
	}
	cevir := ayar.Cevirici
	if cevir == nil {
		d := &net.Dialer{Timeout: sure}
		cevir = d.DialContext
	}
	dctx, iptal := context.WithTimeout(ctx, sure)
	conn, err := cevir(dctx, "tcp", adres)
	iptal()
	if err != nil {
		return nil, &BaglanmaHatasi{Err: err}
	}
	// Baglam kesilirse el sikisma da kesilir.
	durdur := context.AfterFunc(ctx, func() { _ = conn.SetDeadline(time.Unix(1, 0)) })
	b, err := elSikis(conn, ayar, sure, onay)
	if !durdur() && err == nil {
		err = ctx.Err()
		if err == nil {
			err = context.Canceled
		}
	}
	if err != nil {
		conn.Close()
		if ctx.Err() != nil {
			return nil, ctx.Err()
		}
		return nil, err
	}
	_ = conn.SetDeadline(time.Time{})
	go b.okumaDongusu()
	return b, nil
}

func elSikis(conn net.Conn, ayar Ayar, sure, onay time.Duration) (*Baglanti, error) {
	_ = conn.SetDeadline(time.Now().Add(sure))
	if err := MesajYaz(conn, Mesaj{Komut: KomutCNXN, Arg0: SurumAtla, Arg1: EnBuyukYuk, Veri: append([]byte(hostKimligi), 0)}); err != nil {
		return nil, &BaglanmaHatasi{Err: err}
	}
	imzalandi, anahtarGitti := false, false
	for {
		m, err := MesajOku(conn, true)
		if err != nil {
			var ne net.Error
			zaman := errors.As(err, &ne) && ne.Timeout()
			switch {
			case anahtarGitti && zaman:
				return nil, ErrOnayBekleniyor
			case anahtarGitti:
				return nil, ErrOnayReddedildi
			case errors.Is(err, ErrProtokol):
				return nil, err
			case zaman:
				return nil, fmt.Errorf("%w: el sıkışma zaman aşımına uğradı", ErrProtokol)
			}
			return nil, fmt.Errorf("%w (el sıkışmada: %v)", ErrKapandi, err)
		}
		switch m.Komut {
		case KomutSTLS:
			return nil, ErrTLS
		case KomutAUTH:
			if m.Arg0 != AuthJeton {
				return nil, fmt.Errorf("%w: beklenmeyen AUTH türü %d", ErrProtokol, m.Arg0)
			}
			switch {
			case !imzalandi:
				imza, err := ayar.Anahtar.Imzala(m.Veri)
				if err != nil {
					return nil, err
				}
				imzalandi = true
				if err := MesajYaz(conn, Mesaj{Komut: KomutAUTH, Arg0: AuthImza, Veri: imza}); err != nil {
					return nil, &BaglanmaHatasi{Err: err}
				}
			case !anahtarGitti && ayar.EslesmeIste:
				anahtarGitti = true
				if err := MesajYaz(conn, Mesaj{Komut: KomutAUTH, Arg0: AuthAcikAnahtar, Veri: ayar.Anahtar.AcikAnahtarYuku(ayar.AnahtarAdi)}); err != nil {
					return nil, &BaglanmaHatasi{Err: err}
				}
				if ayar.OnayBekleniyor != nil {
					ayar.OnayBekleniyor(ayar.Anahtar.ParmakIzi())
				}
				_ = conn.SetDeadline(time.Now().Add(onay))
			case !anahtarGitti:
				return nil, ErrYetkisiz
			default:
				// Acik anahtardan sonra yeni jeton: cihaz izin vermedi.
				return nil, ErrOnayReddedildi
			}
		case KomutCNXN:
			b := &Baglanti{conn: conn, surum: m.Arg0, enBuyuk: min(m.Arg1, EnBuyukYuk), akislar: map[uint32]*akis{}, kapandi: make(chan struct{})}
			if b.enBuyuk == 0 {
				b.enBuyuk = 4096
			}
			b.saglama = m.Arg0 < SurumAtla
			b.banner = strings.TrimRight(string(m.Veri), "\x00")
			b.ozellikler = ozellikleriCoz(b.banner)
			return b, nil
		default:
			// El sikismada baska ileti beklenmez; yok sayilir.
		}
	}
}

// ozellikleriCoz, "device::ro.product.name=x;...;features=shell_v2,cmd" yukundan ozellikleri cikarir.
func ozellikleriCoz(banner string) map[string]bool {
	o := map[string]bool{}
	_, kalan, _ := strings.Cut(banner, "::")
	for _, p := range strings.Split(kalan, ";") {
		if v, ok := strings.CutPrefix(p, "features="); ok {
			for _, f := range strings.Split(v, ",") {
				if f = strings.TrimSpace(f); f != "" {
					o[f] = true
				}
			}
		}
	}
	return o
}

// Banner, cihazin CNXN kimlik metnidir ("device::ro.product.model=...").
func (b *Baglanti) Banner() string { return b.banner }

// Ozellik, cihazin bildirdigi bir ozelligin (shell_v2, cmd...) varligini soyler.
func (b *Baglanti) Ozellik(ad string) bool { return b.ozellikler[ad] }

// Surum, cihazin protokol surumudur.
func (b *Baglanti) Surum() uint32 { return b.surum }

// UzakAdres, cihazin adresidir.
func (b *Baglanti) UzakAdres() string { return b.conn.RemoteAddr().String() }

// Kapat, baglantiyi kapatir; suren akislar ErrKapandi alir.
func (b *Baglanti) Kapat() error {
	b.bitir(ErrKapandi)
	return nil
}

func (b *Baglanti) bitir(err error) {
	b.kapatBir.Do(func() {
		b.mu.Lock()
		b.hata = err
		l := make([]*akis, 0, len(b.akislar))
		for _, a := range b.akislar {
			l = append(l, a)
		}
		b.akislar = map[uint32]*akis{}
		b.mu.Unlock()
		close(b.kapandi)
		_ = b.conn.Close()
		for _, a := range l {
			a.uzaktanKapandi(ErrKapandi)
		}
	})
}

func (b *Baglanti) yaz(m Mesaj) error {
	b.yazMu.Lock()
	defer b.yazMu.Unlock()
	select {
	case <-b.kapandi:
		return ErrKapandi
	default:
	}
	_ = b.conn.SetWriteDeadline(time.Now().Add(15 * time.Second))
	if err := MesajYaz(b.conn, m); err != nil {
		go b.bitir(err)
		return ErrKapandi
	}
	return nil
}

func (b *Baglanti) akisBul(yerel uint32) *akis {
	b.mu.Lock()
	defer b.mu.Unlock()
	return b.akislar[yerel]
}

func (b *Baglanti) akisSil(yerel uint32) {
	b.mu.Lock()
	delete(b.akislar, yerel)
	b.mu.Unlock()
}

// okumaDongusu, cihazdan gelen iletileri akislara dagitir.
func (b *Baglanti) okumaDongusu() {
	for {
		m, err := MesajOku(b.conn, b.saglama)
		if err != nil {
			b.bitir(err)
			return
		}
		switch m.Komut {
		case KomutOKAY:
			if a := b.akisBul(m.Arg1); a != nil {
				a.okayAl(m.Arg0)
			}
		case KomutWRTE:
			a := b.akisBul(m.Arg1)
			if a == nil {
				// Bilinmeyen akis: cihaz beklemesin diye kapat.
				_ = b.yaz(Mesaj{Komut: KomutCLSE, Arg0: m.Arg1, Arg1: m.Arg0})
				continue
			}
			if !a.veriAl(m.Veri) {
				return // baglanti kapandi
			}
		case KomutCLSE:
			if a := b.akisBul(m.Arg1); a != nil {
				b.akisSil(m.Arg1)
				a.uzaktanKapandi(nil)
			}
		default:
			// CNXN/AUTH yeniden gelirse ya da bilinmeyen ileti: yok sayilir.
		}
	}
}

// akis, tek bir ADB akisidir (bir servis).
type akis struct {
	b       *Baglanti
	yerel   uint32
	uzak    atomic.Uint32
	acildi  chan error    // OPEN'in yaniti
	gelen   chan []byte   // cihazdan gelen yukler (okunduktan sonra OKAY gider)
	okay    chan struct{} // yazdigimiz WRTE'nin onayi
	kapandi chan struct{}
	kapat   sync.Once
	sebep   error
	artan   []byte
	acik    atomic.Bool
}

// ac, servisi acar ("shell,v2,raw:...", "exec:...", "sync:").
func (b *Baglanti) ac(ctx context.Context, servis string) (*akis, error) {
	yerel := b.sayac.Add(1)
	a := &akis{b: b, yerel: yerel, acildi: make(chan error, 1), gelen: make(chan []byte, 64), okay: make(chan struct{}, 1), kapandi: make(chan struct{})}
	b.mu.Lock()
	select {
	case <-b.kapandi:
		b.mu.Unlock()
		return nil, ErrKapandi
	default:
	}
	b.akislar[yerel] = a
	b.mu.Unlock()
	if err := b.yaz(Mesaj{Komut: KomutOPEN, Arg0: yerel, Veri: append([]byte(servis), 0)}); err != nil {
		b.akisSil(yerel)
		return nil, err
	}
	select {
	case err := <-a.acildi:
		if err != nil {
			b.akisSil(yerel)
			return nil, err
		}
		a.acik.Store(true)
		return a, nil
	case <-ctx.Done():
		a.Close()
		return nil, ctx.Err()
	case <-b.kapandi:
		return nil, ErrKapandi
	}
}

func (a *akis) okayAl(uzak uint32) {
	if a.uzak.Load() == 0 {
		a.uzak.Store(uzak)
		select {
		case a.acildi <- nil:
		default:
		}
		return
	}
	select {
	case a.okay <- struct{}{}:
	default:
	}
}

func (a *akis) veriAl(v []byte) bool {
	select {
	case a.gelen <- v:
		return true
	case <-a.kapandi:
		return true
	case <-a.b.kapandi:
		return false
	}
}

func (a *akis) uzaktanKapandi(err error) {
	a.kapat.Do(func() {
		a.sebep = err
		if a.uzak.Load() == 0 {
			if err == nil {
				err = ErrServisReddedildi
			}
			select {
			case a.acildi <- err:
			default:
			}
		}
		close(a.kapandi)
	})
}

// Read, cihazdan gelen veriyi okur; akis kapaninca io.EOF (baglanti
// koptuysa ErrKapandi).
func (a *akis) Read(p []byte) (int, error) {
	if len(a.artan) > 0 {
		n := copy(p, a.artan)
		a.artan = a.artan[n:]
		return n, nil
	}
	var v []byte
	select {
	case v = <-a.gelen:
	default:
		select {
		case v = <-a.gelen:
		case <-a.kapandi:
			select {
			case v = <-a.gelen:
			default:
				if a.sebep != nil {
					return 0, a.sebep
				}
				return 0, io.EOF
			}
		}
	}
	// Okundu: cihaz bir sonrakini yollayabilir.
	_ = a.b.yaz(Mesaj{Komut: KomutOKAY, Arg0: a.yerel, Arg1: a.uzak.Load()})
	n := copy(p, v)
	a.artan = v[n:]
	return n, nil
}

// Write, veriyi cihazin sinirina gore bolerek yollar; her parcanin onayini bekler.
func (a *akis) Write(p []byte) (int, error) {
	yazilan := 0
	for len(p) > 0 {
		n := min(len(p), int(a.b.enBuyuk))
		select {
		case <-a.kapandi:
			return yazilan, io.ErrClosedPipe
		default:
		}
		if err := a.b.yaz(Mesaj{Komut: KomutWRTE, Arg0: a.yerel, Arg1: a.uzak.Load(), Veri: append([]byte(nil), p[:n]...)}); err != nil {
			return yazilan, err
		}
		select {
		case <-a.okay:
		case <-a.kapandi:
			return yazilan, io.ErrClosedPipe
		}
		yazilan += n
		p = p[n:]
	}
	return yazilan, nil
}

// Close, akisi kapatir (cihaza CLSE).
func (a *akis) Close() error {
	kapat := false
	a.kapat.Do(func() {
		kapat = true
		close(a.kapandi)
	})
	a.b.akisSil(a.yerel)
	if kapat && a.uzak.Load() != 0 {
		_ = a.b.yaz(Mesaj{Komut: KomutCLSE, Arg0: a.yerel, Arg1: a.uzak.Load()})
	}
	return nil
}

// baglamaBagla, ctx kesilince akisi kapatir; donen islev baglantiyi koparir.
func baglamaBagla(ctx context.Context, a *akis) func() bool {
	return context.AfterFunc(ctx, func() { _ = a.Close() })
}
