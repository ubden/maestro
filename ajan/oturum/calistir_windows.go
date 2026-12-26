//go:build windows

package oturum

import (
	"context"
	"errors"
	"flag"
	"fmt"
	"io"
	"log"
	"net"
	"os"
	"os/user"
	"runtime"
	"strings"
	"time"

	"golang.org/x/sys/windows"

	"github.com/ubden/maestro/ajan/istemci"
	"github.com/ubden/maestro/ajan/oturumipc"
	"github.com/ubden/maestro/ajan/tepsi"
	"github.com/ubden/maestro/protokol"
)

// Cikis kodlari.
const (
	CikisTamam          = 0
	CikisHata           = 1
	CikisZatenCalisiyor = 3 // ayni oneke bagli parca bu oturumda zaten calisiyor
	CikisServisYok      = 4 // servise uzun sure baglanilamadi
	CikisKullanim       = 64
)

// servisBeklemesi, servisle baglanti yokken parcanin bekledigi en uzun
// suredir; sonra cikar (servis durdurulmus ya da kaldirilmis olabilir).
const servisBeklemesi = 2 * time.Minute

// sonDegeriGonder, tamponlu kanala son degeri koyar; dolu ise eskisini atar
// (tepsi yavaslarsa boru okuma dongusu beklemesin).
func sonDegeriGonder(k chan tepsi.Gosterim, g tepsi.Gosterim) {
	for {
		select {
		case k <- g:
			return
		default:
		}
		select {
		case <-k:
		default:
		}
	}
}

// kullaniciAdi, alan adi olmadan oturum kullanicisidir.
func kullaniciAdi() string {
	if u, err := user.Current(); err == nil {
		ad := u.Username
		if i := strings.LastIndexByte(ad, '\\'); i >= 0 {
			ad = ad[i+1:]
		}
		return ad
	}
	return os.Getenv("USERNAME")
}

// sunucuDogrula, borunun sunucusunu denetler: servis kipinde oturum 0'da bir
// surec (servisler yalniz orada calisir; kullanici sureci oraya giremez);
// onplan kipinde bu oturumda ve ayni ikili.
func sunucuDogrula(c net.Conn, onplan bool) error {
	if !onplan {
		// Servis kipi: sunucu oturum 0'da (servisler) olmali. Oturum, boru
		// tutamagindan sorulur; servis sureci acilamaz (erisim reddi).
		oturum, err := oturumipc.SunucuOturumu(c)
		if err != nil {
			return fmt.Errorf("boru sunucusunun oturumu okunamadı: %w", err)
		}
		if oturum != 0 {
			return fmt.Errorf("borunun sunucusu servis değil (oturum %d)", oturum)
		}
		return nil
	}
	pid, err := oturumipc.SunucuPID(c)
	if err != nil {
		return err
	}
	var oturum uint32
	if err := windows.ProcessIdToSessionId(pid, &oturum); err != nil {
		return err
	}
	if oturum != oturumipc.GecerliOturum() {
		return fmt.Errorf("borunun sunucusu başka oturumda (PID %d)", pid)
	}
	sk, err := oturumipc.SurecBilgisi(pid)
	if err != nil {
		return err
	}
	if exe, err := os.Executable(); err == nil && !oturumipc.YolEsit(sk.Imaj, exe) {
		return fmt.Errorf("borunun sunucusu başka bir ikili (%s)", sk.Imaj)
	}
	return nil
}

// Secenekler, Calistir'in istege bagli eklentileridir (sinama ve gelistirme;
// kurulu ajan hicbirini vermez).
type Secenekler struct {
	// Istemci (bos olabilir), istemci ayarini degistirir (sinama: kilitle sahtesi).
	Istemci func(*istemci.Ayar)
	// Basladi (bos olabilir), parca kurulunca bir kez, masa bilet istemcisiyle
	// cagrilir (Asama 7.3: masa vekili bu biletciyi bilet kaynagi yapar).
	// Donen islev (bos olabilir) parca biterken cagrilir.
	Basladi func(b *MasaBiletci) (bitince func())
	// BoruKaydi (bos olabilir), servisten gelen ham boru baytlarinin
	// kopyasinin yazildigi yerdir (sinama: belirtecin boruya inmedigi).
	BoruKaydi io.Writer
	// Masa (bos olabilir; Asama 7.5), parca kurulunca bir kez cagrilan masa
	// denetleyicisi kurucusudur (kurulu ajanda cmd/maestro-ajan-istemci
	// verir; sinama sahtelerle verir). Donen kancalar servis durumunu
	// denetleyiciye, denetleyicinin durumunu tepsiye ve servise tasir.
	Masa func(MasaBaglami) *MasaKancalari
	// Kumanda (bos olabilir; Asama 9), parca kurulunca bir kez cagrilan ekran
	// ve girdi gorevleri kurucusudur (kurulu ajanda cmd/maestro-ajan-istemci
	// gercek arkayla, sinama sahte arkayla verir).
	Kumanda func(KumandaBaglami) *KumandaKancalari
}

// KumandaBaglami, kumanda kurucusuna verilenlerdir (Asama 9).
type KumandaBaglami struct {
	Oturum uint32
	// Gunluk, servis gunlugune de giden gunluktur (yazilan metin yazilmaz).
	Gunluk *log.Logger
	// Tepsisiz, tepsi simgesi yok (sinama).
	Tepsisiz bool
}

// KumandaKancalari, kumandanin parcaya baglantilaridir; alanlar bos olabilir.
type KumandaKancalari struct {
	// Gorevler, oturum gorevleridir (istemci.Ayar.OturumGorevleri).
	Gorevler map[string]istemci.Yurutucu
	// Tepsi, tepsinin kullanim bolumudur.
	Tepsi *tepsi.KullanimAyari
	// Bitince, parca biterken cagrilir (basili birakilmis dugme birakilir).
	Bitince func()
	// MaestroGirdi (bos olabilir; 0.7.23), Maestro'nun girdi gorevinin
	// surup surmedigini ve son bitisini verir; son kullanici girdisinden
	// Maestro'nun kendi girdisi bununla ayiklanir.
	MaestroGirdi func() (suruyor bool, son time.Time)
	// Merkez (bos olabilir), servisin bildirdigi merkez adresiyle cagrilir
	// (her durum satirinda; kisa surmeli).
	Merkez func(adres string)
}

// MasaBaglami, masa denetleyicisi kurucusuna verilenlerdir (Asama 7.5).
type MasaBaglami struct {
	// Biletci, masa biletinin servisteki kaynagidir (oturum borusu).
	Biletci *MasaBiletci
	// Oturum, bu parcanin Windows oturumu.
	Oturum uint32
	// Gunluk, servis gunlugune de giden gunluktur.
	Gunluk *log.Logger
	// Tepsisiz, tepsi simgesi yok (sinama).
	Tepsisiz bool
	// Durum, denetleyicinin durumunu servise iletir (bilgi.masa).
	Durum func(protokol.MasaBilgisi)
	// Firlatici (Asama 13.8), el kontrolunun cihazlar arasi firlatma
	// istemcisidir (oturum borusu → servis → merkez).
	Firlatici *Firlatici
}

// MasaKancalari, denetleyicinin parcaya baglantilaridir; alanlar bos olabilir.
type MasaKancalari struct {
	// Bitince, parca biterken cagrilir (pencere kapanir, mikrofon birakilir).
	Bitince func()
	// ServisDurumu, servisten her durumda (bagli=true) ve boru kopunca
	// (bagli=false, d=nil) cagrilir.
	ServisDurumu func(bagli bool, d *oturumipc.Durum)
	// Tepsi, tepsinin masa bolumudur.
	Tepsi *tepsi.MasaAyari
}

// Calistir, "oturum" alt komutudur: kullanici oturumundaki parca. ek
// (bos olabilir) istemci ayarini degistirir (sinama: kilitle sahtesi).
func Calistir(arg []string, surum string, ek func(*istemci.Ayar)) int {
	return CalistirSecenekli(arg, surum, Secenekler{Istemci: ek})
}

// CalistirSecenekli, Calistir'in eklentili bicimidir.
func CalistirSecenekli(arg []string, surum string, s Secenekler) int {
	ek := s.Istemci
	fs := flag.NewFlagSet("oturum", flag.ContinueOnError)
	onek := fs.String("boru-onek", oturumipc.VarsayilanOnek, "boru adı öneki")
	onplan := fs.Bool("onplan", false, "önplan (geliştirme) kipindeki servise bağlan")
	tepsisiz := fs.Bool("tepsisiz", false, "tepsi simgesi gösterme (sınama)")
	claude := fs.String("claude", os.Getenv("MAESTRO_CLAUDE"), "claude ikilisinin yolu")
	if err := fs.Parse(arg); err != nil {
		if errors.Is(err, flag.ErrHelp) {
			return CikisTamam
		}
		return CikisKullanim
	}

	// Tek ornek: ayni oturumda ayni onekli ikinci parca calismaz.
	kilitAdi, _ := windows.UTF16PtrFromString(`Local\Maestro-` + *onek + `-oturum`)
	kilit, err := windows.CreateMutex(nil, false, kilitAdi)
	if errors.Is(err, windows.ERROR_ALREADY_EXISTS) {
		if kilit != 0 {
			windows.CloseHandle(kilit)
		}
		return CikisZatenCalisiyor
	}
	if err != nil {
		fmt.Fprintf(os.Stderr, "maestro-ajan-istemci oturum: kilit alınamadı: %v\n", err)
		return CikisHata
	}
	defer windows.CloseHandle(kilit)

	gy := &GunlukYazici{}
	gunluk := log.New(io.MultiWriter(gy, os.Stderr), "", 0)
	ayar := istemci.Ayar{Surum: surum, Gunluk: gunluk, Claude: *claude, OturumIsleri: true}
	kimlik := oturumipc.GecerliOturum()
	var kumanda *KumandaKancalari
	if s.Kumanda != nil {
		if kumanda = s.Kumanda(KumandaBaglami{Oturum: kimlik, Gunluk: gunluk, Tepsisiz: *tepsisiz}); kumanda != nil {
			ayar.OturumGorevleri = kumanda.Gorevler
			if kumanda.Bitince != nil {
				defer kumanda.Bitince()
			}
		}
	}
	if ek != nil {
		ek(&ayar)
	}
	ist := istemci.Yeni(ayar)
	claudeVar := *claude != "" || istemci.ClaudeBul() != ""
	yol := oturumipc.OturumBorusu(*onek, kimlik)
	exe, _ := os.Executable()
	biletci := &MasaBiletci{}
	if s.Basladi != nil {
		if bitince := s.Basladi(biletci); bitince != nil {
			defer bitince()
		}
	}
	suzgec := &GirdiSuzgeci{}
	sonGirdi := func() time.Time {
		var suruyor bool
		var son time.Time
		if kumanda != nil && kumanda.MaestroGirdi != nil {
			suruyor, son = kumanda.MaestroGirdi()
		}
		return suzgec.Guncelle(IsletimSonGirdi(), suruyor, son)
	}
	masaYayini := &MasaDurumYayini{}
	firlatici := &Firlatici{}
	var masa *MasaKancalari
	if s.Masa != nil {
		masa = s.Masa(MasaBaglami{Biletci: biletci, Oturum: kimlik, Gunluk: gunluk, Tepsisiz: *tepsisiz, Durum: masaYayini.Yolla, Firlatici: firlatici})
		if masa != nil && masa.Bitince != nil {
			defer masa.Bitince()
		}
	}
	masaServis := func(bagli bool, d *oturumipc.Durum) {
		if masa != nil && masa.ServisDurumu != nil {
			masa.ServisDurumu(bagli, d)
		}
	}

	gosterimler := make(chan tepsi.Gosterim, 1)
	bitir := make(chan struct{})
	sonuc := make(chan int, 1)
	go func() {
		defer close(bitir)
		sonBaglanti := time.Now()
		uyarildi := false
		for {
			ctx, iptal := context.WithTimeout(context.Background(), 5*time.Second)
			conn, err := oturumipc.Baglan(ctx, yol)
			iptal()
			if err == nil {
				if derr := sunucuDogrula(conn, *onplan); derr != nil {
					if !uyarildi {
						gunluk.Printf("boru sunucusu doğrulanamadı: %v", derr)
						uyarildi = true
					}
					conn.Close()
					err = derr
				}
			}
			if err != nil {
				if time.Since(sonBaglanti) > servisBeklemesi {
					sonuc <- CikisServisYok
					return
				}
				time.Sleep(time.Second)
				continue
			}
			uyarildi = false
			sonDegeriGonder(gosterimler, tepsi.Gosterim{Servis: true})
			neden, err := Hizmet(context.Background(), conn, HizmetAyari{
				Istemci: ist, Surum: surum, Oturum: kimlik, Kullanici: kullaniciAdi(), Claude: claudeVar, Yetenekler: ist.OturumYetenekleri(),
				Durum: func(d *oturumipc.Durum) {
					sonDegeriGonder(gosterimler, tepsi.Gosterim{Servis: true, Durum: d})
					masaServis(true, d)
					if kumanda != nil && kumanda.Merkez != nil && d != nil && d.Merkez != "" {
						kumanda.Merkez(d.Merkez)
					}
				},
				Gunluk: gy, Bilet: biletci, BoruKaydi: s.BoruKaydi, MasaDurum: masaYayini, Firlat: firlatici,
				SonGirdi: sonGirdi,
			})
			masaServis(false, nil)
			sonBaglanti = time.Now()
			if errors.Is(err, ErrKapanIstendi) {
				gunluk.Printf("servis kapanmamızı istedi (%s)", neden)
				sonuc <- CikisTamam
				return
			}
			sonDegeriGonder(gosterimler, tepsi.Gosterim{Servis: false})
			time.Sleep(time.Second)
		}
	}()
	if *tepsisiz {
		<-bitir
	} else {
		// systray ana is parcacigini ister (paketin init'i kilitler).
		runtime.LockOSThread()
		ta := tepsi.Ayar{Surum: surum, Exe: exe}
		if masa != nil {
			ta.Masa = masa.Tepsi
		}
		if kumanda != nil {
			ta.Kullanim = kumanda.Tepsi
		}
		tepsi.Calistir(ta, gosterimler, bitir)
	}
	select {
	case k := <-sonuc:
		return k
	default:
		return CikisTamam
	}
}
