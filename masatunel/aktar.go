package masatunel

import (
	"context"
	"errors"
	"strings"
	"sync"
	"sync/atomic"
	"time"

	"github.com/coder/websocket"
)

// Varsayilan aktarim sinirlari.
const (
	VarsayilanIletiSiniri = 1 << 20         // panelin max_msg_size degeriyle ayni
	VarsayilanBostaSure   = 5 * time.Minute // iki yonde de veri iletisi yoksa
	VarsayilanNabiz       = 30 * time.Second
	yazmaSuresi           = 15 * time.Second
)

// Sinir, Aktar'in sinirlaridir. Sifir degerler varsayilandir.
type Sinir struct {
	// IletiSiniri, tek iletinin en buyuk boyutudur; asan ileti baglantiyi
	// 1009 (MessageTooBig) ile kapatir, karsi uc da 1009 alir.
	IletiSiniri int64
	// BostaSure, iki yonde de veri iletisi gecmezse aktarimin kapanacagi
	// suredir (kontrol cerceveleri sayilmaz); eksi deger kapatir.
	BostaSure time.Duration
	// Nabiz, iki uca da ping yollama araligidir (Cloudflare gibi aracilar
	// bosta baglantiyi kesmesin; yanit gelmezse aktarim biter). Eksi kapatir.
	Nabiz time.Duration
	// Suz (bos olabilir), a'dan gelen her veri iletisinden once b'ye yazilip
	// yazilmayacagini sorar. gecir false ise ileti b'ye gitmez; yanit doluysa
	// a'ya metin iletisi olarak yazilir. b'den a'ya giden iletiler suzulmez.
	Suz func(tur websocket.MessageType, veri []byte) (gecir bool, yanit []byte)
}

// Kapanis, aktarimi bitiren baglamin nedenidir (context.WithCancelCause ile
// verilir): iki uc da bu kod ve aciklamayla kapatilir.
type Kapanis struct {
	Kod      websocket.StatusCode
	Aciklama string
}

func (k *Kapanis) Error() string { return "kapanis: " + k.Aciklama }

// Bitis nedenleri.
const (
	NedenA      = "a"      // a ucu kapatti ya da koptu
	NedenB      = "b"      // b ucu kapatti ya da koptu
	NedenBosta  = "bosta"  // bosta sure doldu
	NedenNabiz  = "nabiz"  // ping yanitlanmadi
	NedenBaglam = "baglam" // baglam iptal edildi (Kapanis nedeniyle)
)

// Sonuc, aktarimin nasil bittigidir (gunluk icin; gizli deger icermez).
type Sonuc struct {
	Neden    string
	Kod      websocket.StatusCode
	Aciklama string
	AB, BA   int64 // a'dan b'ye ve b'den a'ya aktarilan ileti sayisi
}

// AciklamaEki, gunluk satiri icin kapanis aciklamasinin ekidir (bossa bos,
// degilse " <aciklama>").
func AciklamaEki(a string) string {
	if a == "" {
		return ""
	}
	return " " + a
}

// gonderilebilir, alinan kapanis kodunun karsi uca aynen yollanip
// yollanamayacagini soyler (1005, 1006, 1015 kablo uzerinde yollanmaz).
func gonderilebilir(k websocket.StatusCode) bool {
	switch {
	case k >= 1000 && k <= 1003, k >= 1007 && k <= 1014, k >= 3000 && k <= 4999:
		return true
	}
	return false
}

// sinirAsildi, okuma hatasinin ileti sinirindan geldigini soyler.
func sinirAsildi(err error) bool {
	return err != nil && strings.Contains(err.Error(), "read limited at")
}

// Aktar, a ile b arasinda iletileri (tur korunarak) iki yonlu aktarir ve
// biri bitene dek bekler. Bir uc kapatirsa diger uc ayni kodla (yollanamaz
// koddaysa 1001) kapatilir; ileti siniri asilirsa iki uc da 1009 alir; bosta
// sure dolarsa ya da ping yanitlanmazsa iki uc 1001 ile kapanir; baglam
// iptal edilirse iki uc nedenin (Kapanis) koduyla kapanir. Dondugunde iki
// baglanti da kapanmistir.
func Aktar(ctx context.Context, a, b *websocket.Conn, s Sinir) Sonuc {
	if s.IletiSiniri <= 0 {
		s.IletiSiniri = VarsayilanIletiSiniri
	}
	if s.BostaSure == 0 {
		s.BostaSure = VarsayilanBostaSure
	}
	if s.Nabiz == 0 {
		s.Nabiz = VarsayilanNabiz
	}
	a.SetReadLimit(s.IletiSiniri)
	b.SetReadLimit(s.IletiSiniri)

	var son atomic.Int64
	son.Store(time.Now().UnixNano())
	var ab, ba atomic.Int64
	bitti := make(chan Sonuc, 4)
	var grup sync.WaitGroup
	yazSureli := func(c *websocket.Conn, tur websocket.MessageType, veri []byte) error {
		wctx, iptal := context.WithTimeout(context.Background(), yazmaSuresi)
		defer iptal()
		return c.Write(wctx, tur, veri)
	}
	tasi := func(kaynak, hedef *websocket.Conn, ad string, sayac *atomic.Int64) {
		defer grup.Done()
		for {
			tur, veri, err := kaynak.Read(context.Background())
			if err != nil {
				sn := Sonuc{Neden: ad, Kod: websocket.CloseStatus(err)}
				var ke websocket.CloseError
				if errors.As(err, &ke) {
					sn.Aciklama = ke.Reason
				}
				if sinirAsildi(err) {
					sn.Kod, sn.Aciklama = websocket.StatusMessageTooBig, "ileti çok büyük"
				}
				bitti <- sn
				return
			}
			son.Store(time.Now().UnixNano())
			if ad == NedenA && s.Suz != nil {
				if gecir, yanit := s.Suz(tur, veri); !gecir {
					if len(yanit) > 0 {
						if err := yazSureli(kaynak, websocket.MessageText, yanit); err != nil {
							bitti <- Sonuc{Neden: ad, Kod: -1}
							return
						}
					}
					continue
				}
			}
			sayac.Add(1)
			if err := yazSureli(hedef, tur, veri); err != nil {
				// Hedef yazilamiyor: hedef ucun koptugu sayilir.
				diger := NedenB
				if ad == NedenB {
					diger = NedenA
				}
				bitti <- Sonuc{Neden: diger, Kod: -1}
				return
			}
		}
	}
	grup.Add(2)
	go tasi(a, b, NedenA, &ab)
	go tasi(b, a, NedenB, &ba)

	dur := make(chan struct{})
	if s.Nabiz > 0 {
		grup.Add(1)
		go func() {
			defer grup.Done()
			t := time.NewTicker(s.Nabiz)
			defer t.Stop()
			for {
				select {
				case <-dur:
					return
				case <-t.C:
				}
				for _, c := range []*websocket.Conn{a, b} {
					pctx, iptal := context.WithTimeout(context.Background(), s.Nabiz)
					err := c.Ping(pctx)
					iptal()
					if err != nil {
						select {
						case <-dur:
						default:
							bitti <- Sonuc{Neden: NedenNabiz, Kod: websocket.StatusGoingAway, Aciklama: "nabız yanıtsız"}
						}
						return
					}
				}
			}
		}()
	}
	var bosta <-chan time.Time
	if s.BostaSure > 0 {
		aralik := s.BostaSure / 4
		if aralik > time.Second {
			aralik = time.Second
		}
		t := time.NewTicker(aralik)
		defer t.Stop()
		bosta = t.C
	}

	var sonuc Sonuc
bekle:
	for {
		select {
		case sonuc = <-bitti:
			break bekle
		case <-ctx.Done():
			sonuc = Sonuc{Neden: NedenBaglam, Kod: websocket.StatusGoingAway, Aciklama: "kapanıyor"}
			var k *Kapanis
			if errors.As(context.Cause(ctx), &k) {
				sonuc.Kod, sonuc.Aciklama = k.Kod, k.Aciklama
			}
			break bekle
		case <-bosta:
			if time.Since(time.Unix(0, son.Load())) >= s.BostaSure {
				sonuc = Sonuc{Neden: NedenBosta, Kod: websocket.StatusGoingAway, Aciklama: "boşta"}
				break bekle
			}
		}
	}
	close(dur)

	kod, aciklama := sonuc.Kod, sonuc.Aciklama
	if !gonderilebilir(kod) {
		kod, aciklama = websocket.StatusGoingAway, "karşı uç koptu"
	}
	if len(aciklama) > 120 {
		aciklama = aciklama[:120]
	}
	var kapat sync.WaitGroup
	kapatUc := func(c *websocket.Conn) {
		defer kapat.Done()
		_ = c.Close(kod, aciklama)
		_ = c.CloseNow()
	}
	kapat.Add(2)
	switch sonuc.Neden {
	case NedenA:
		go func() { defer kapat.Done(); _ = a.CloseNow() }()
		go kapatUc(b)
	case NedenB:
		go func() { defer kapat.Done(); _ = b.CloseNow() }()
		go kapatUc(a)
	default:
		go kapatUc(a)
		go kapatUc(b)
	}
	kapat.Wait()
	grup.Wait()
	sonuc.AB, sonuc.BA = ab.Load(), ba.Load()
	return sonuc
}
