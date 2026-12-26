//go:build !windows

package main

import (
	"context"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"log"
	"os"
	"os/exec"
	"os/signal"
	"path/filepath"
	"strings"
	"sync/atomic"
	"syscall"
	"time"

	"github.com/ubden/maestro/ajan/guncelleme"
	"github.com/ubden/maestro/ajan/istemci"
	"github.com/ubden/maestro/ajan/kurulum"
	"github.com/ubden/maestro/ajan/masayerel"
	"github.com/ubden/maestro/ajan/servis"
	"github.com/ubden/maestro/protokol"
	"github.com/ubden/maestro/surum"
)

const kullanimPlatform = `
Linux servisi (root):
  servis-kur [--merkez URL --kod KOD] [--ad AD] [--kullanici K] [--bildirim YOL] [--guncelleme-kapali]
             [--masa-yerel U | --masa-yerel-kapat]
                                                     systemd birimini yazar, etkinleştirir, başlatır
                                                     (görevler K olarak çalışır; varsayılan sudo'yu çağıran).
                                                     Birim kuruluysa ve sürüm eskiyse yerinde günceller.
                                                     --masa-yerel U: yalnız U'nun süreçlerine yerel masa
                                                     bileti soketi açar (systemd eki; varsayılan kapalı)
  servis-kaldir [--veriyi-sil] [--ikiliyi-sil]       Birimi durdurur ve kaldırır (--veriyi-sil: kimlik ve veri
                                                     klasörü de; --ikiliyi-sil: /usr/local/bin'deki ikili de)
  servis [--kullanici K] [--guncelleme-kapali] [--masa-yerel U] [--masa-yerel-soket YOL]
                                                     Servis süreci (systemd başlatır; kendini günceller,
                                                     güncellemede 75 koduyla çıkar)
Yerel masa bileti (izinli kullanıcı olarak):
  masa-bilet [--soket YOL] [--durum] [--bekle]       Soketten masa bileti alır ve JSON yazar (tanı).
                                                     Bağlantı kapanınca bilet iptal edilir; --bekle
                                                     Ctrl-C'ye dek açık tutar
`

func platformKomutu(ad string, arg []string) (int, bool) {
	switch ad {
	case "servis":
		return servisKomutu(arg), true
	case "servis-kur":
		return servisKurKomutu(arg), true
	case "servis-kaldir":
		return servisKaldirKomutu(arg), true
	case "masa-bilet":
		return masaBiletKomutu(arg), true
	case "kur", "kaldir", "durdur", "oturum", "masa-dene", "girdi-dene":
		hataYaz("%s Windows içindir; Linux'ta: servis-kur / servis-kaldir (systemctl stop maestro-ajan)", ad)
		return cikisKullanim, true
	}
	return 0, false
}

// servisDurumu, Linux'ta ek servis bolumu yazmaz (systemctl status kullanilir).
func servisDurumu(bool, string, bool) (int, bool) { return 0, false }

// sistemKapaniyor, systemd'nin kapanis/yeniden baslama yaptigini soyler
// (SIGTERM kapanistan mi elle durdurmadan mi geldi).
func sistemKapaniyor() bool {
	ctx, iptal := context.WithTimeout(context.Background(), time.Second)
	defer iptal()
	cikti, err := exec.CommandContext(ctx, "systemctl", "is-system-running").Output()
	if err != nil && len(cikti) == 0 {
		return false
	}
	return strings.TrimSpace(string(cikti)) == "stopping"
}

// servisKomutu, systemd altinda calisan ajandir: konsol kipiyle ayni, ama
// gorev surecleri --kullanici olarak baslatilir ve durdurmada merkeze veda
// edilir (kapanista "kapanis", elle durdurmada "durduruldu").
func servisKomutu(arg []string) int {
	fs := flag.NewFlagSet("servis", flag.ContinueOnError)
	veri := fs.String("veri", kurulum.LinuxVeriDizin, "veri klasörü")
	kullanici := fs.String("kullanici", "", "görev süreçlerinin kullanıcısı (boş: servisin kullanıcısı)")
	claude := fs.String("claude", os.Getenv("MAESTRO_CLAUDE"), "claude ikilisinin yolu")
	kapali := guncellemeKapaliBayragi(fs)
	masaYerel := fs.String("masa-yerel", os.Getenv(masayerel.OrtamKullanici),
		"yerel masa bileti soketini yalnız bu kullanıcıya aç (ortam "+masayerel.OrtamKullanici+"; boş: kapalı)")
	masaSoket := fs.String("masa-yerel-soket", masayerel.VarsayilanYol, "yerel masa bileti soketinin yolu")
	if k, tamam := ayristir(fs, arg); !tamam {
		return k
	}
	gunluk := log.New(os.Stderr, "", 0) // systemd gunlugu zaman damgasini kendisi koyar

	// Asama 4: kendini guncelleme. Kurulu ikili (bagi cozulmus) yerine konur;
	// cikis 75 ile systemd (Restart=always) yeni ikiliyi baslatir.
	exe, err := os.Executable()
	if err != nil {
		hataYaz("ikilinin yolu bulunamadı: %v", err)
		return cikisHata
	}
	if gercek, err := filepath.EvalSymlinks(exe); err == nil {
		exe = gercek
	}
	cik := make(chan string, 1)
	ajan := &guncelleme.IstemciAjani{}
	g := guncelleme.Yeni(guncelleme.Ayar{
		VeriDizini: *veri, Ikili: exe, Surum: surum.Surum, Kip: protokol.GuncellemeKipServis, Kapali: *kapali, Gunluk: gunluk,
		Cikis: func(n string) {
			select {
			case cik <- n:
			default:
			}
		},
	}, ajan)
	if g.Baslangic() == guncelleme.BaslaCik {
		gunluk.Printf("güncelleme geri alındı; eski ikili başlatılmak üzere çıkılıyor")
		return cikisGuncelleme
	}
	guncelleme.SinamaCokmesi()

	ayar := istemci.Ayar{VeriDizini: *veri, Surum: surum.Surum, Gunluk: gunluk, Claude: *claude}
	if *kullanici != "" {
		k, err := istemci.SurecKullanicisiCoz(*kullanici)
		if err != nil {
			hataYaz("%v", err)
			return cikisKullanim
		}
		ayar.SurecKullanicisi = k
		gunluk.Printf("görevler %s (uid %d) olarak çalışacak", k.Ad, k.Uid)
	}
	g.IstemciAyari(&ayar)
	// "Kaldir ve iptal et": merkezden gelen kaldirma koduyla
	// kendini kaldirma. Yalniz systemd altinda root calisan kurulu serviste;
	// kaldirmayi gecici bir systemd birimi yapar (kendi birimi durdurulurken
	// bu surec oldurulur). Yetenek yalniz uygunsa bildirilir.
	var ist *istemci.Istemci
	kendiUygun := kendiniKaldirmaUygun(exe)
	kapi := servis.YeniKaldirmaKapisi(*veri, gunluk, servis.KendiniKaldirma{
		Uygun:   func() error { return kendiniKaldirmaUygun(exe) },
		Hazirla: func(koru bool) error { return kendiniKaldirmayiZamanla(exe, *veri, koru, gunluk) },
		Ayril:   func(bool) { _ = ist.Veda(protokol.VedaKaldirildi, 0) },
	})
	ayar.Yonlendir = kapi.Yonlendir
	// Yerel masa bileti soketi: yalniz --masa-yerel verildiyse ve
	// soket acilabildiyse; yetenek de yalniz o zaman bildirilir.
	var yerelAcik atomic.Bool
	ayar.BilgiDuzenle = func(b *protokol.Bilgi) {
		if *masaYerel != "" && yerelAcik.Load() {
			masayerel.YetenekEkle(b)
		}
		if kendiUygun == nil {
			b.Yetenekler = append(b.Yetenekler, protokol.YetenekKendiniKaldir)
		}
	}
	ist = istemci.Yeni(ayar)
	ajan.Ist = ist
	if *masaYerel != "" {
		if s := masaYereliBaslat(ist, *masaYerel, *masaSoket, gunluk); s != nil {
			yerelAcik.Store(true)
			defer s.Kapat()
		}
	}
	gctx, giptal := context.WithCancel(context.Background())
	defer giptal()
	go g.Calistir(gctx)
	guncellemeIcin, err := konsolAjani(ist, gunluk, func() string {
		if sistemKapaniyor() {
			return protokol.VedaKapanis
		}
		return protokol.VedaDurduruldu
	}, cik)
	if guncellemeIcin {
		return cikisGuncelleme
	}
	if errors.Is(err, istemci.ErrIptal) {
		// Restart=always iptal edilmis kimlikle 5 sn'de bir
		// yeniden baslatip cikisIptal ile dusuyordu (sonsuz dongu). Kimlik
		// iptal edildiyse servis kendini durdurur ve etkisizlestirir.
		return iptaldeDur(gunluk)
	}
	return calismaSonucu(err, gunluk)
}

// systemdServisi, surecin systemd biriminde calistigini soyler (systemd her
// servis surecine INVOCATION_ID verir).
func systemdServisi() bool { return os.Getenv("INVOCATION_ID") != "" }

// iptaldeDur, kimligi iptal edilmis servisin birimini durdurur ve
// etkisizlestirir (yeniden kayit icin: servis-kaldir --veriyi-sil, sonra
// servis-kur --merkez --kod). systemd disinda ya da basarisizsa cikisIptal.
func iptaldeDur(gunluk *log.Logger) int {
	if !systemdServisi() || os.Geteuid() != 0 {
		return calismaSonucu(istemci.ErrIptal, gunluk)
	}
	gunluk.Printf("ajan kimliği merkezde iptal edilmiş; servis durduruluyor ve açılışta başlamayacak. Kaldırmak için: sudo %s servis-kaldir --veriyi-sil --ikiliyi-sil", kurulum.LinuxIkili)
	ctx, iptal := context.WithTimeout(context.Background(), 15*time.Second)
	defer iptal()
	// --no-block: durdurma isi kuyruga girer, bu surec SIGTERM ile biter;
	// systemd elle durdurulan birimi Restart=always olsa da yeniden baslatmaz.
	if c, err := exec.CommandContext(ctx, "systemctl", "disable", "--now", "--no-block", kurulum.LinuxBirimAdi).CombinedOutput(); err != nil {
		gunluk.Printf("servis durdurulamadı: %v: %s", err, strings.TrimSpace(string(c)))
		return calismaSonucu(istemci.ErrIptal, gunluk)
	}
	sinyal, sinyalIptal := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer sinyalIptal()
	select {
	case <-sinyal.Done():
	case <-time.After(30 * time.Second):
	}
	return cikisTamam
}

// kendiniKaldirmaUygun, kendini kaldirmanin bu surecte yapilabilecegini
// denetler (yan etkisiz).
func kendiniKaldirmaUygun(exe string) error {
	switch {
	case !systemdServisi():
		return errors.New("servis systemd altında çalışmıyor (kurulu servis değil)")
	case os.Geteuid() != 0:
		return errors.New("servis root olarak çalışmıyor")
	case exe != kurulum.LinuxIkili:
		return fmt.Errorf("ikili kurulu yolda değil (%s)", exe)
	}
	if _, err := os.Stat(kurulum.LinuxBirim); err != nil {
		return fmt.Errorf("systemd birimi yok: %s", kurulum.LinuxBirim)
	}
	if _, err := exec.LookPath("systemd-run"); err != nil {
		return errors.New("systemd-run bulunamadı")
	}
	return nil
}

// kendiniKaldirmayiZamanla, birkac saniye sonra gecici bir systemd biriminde
// "servis-kaldir --veriyi-sil --ikiliyi-sil" calistirir. Gecici birim bu
// servisin denetim grubunda olmadigi icin servis durdurulurken calismasini
// surdurur; servis o arada merkeze veda eder.
func kendiniKaldirmayiZamanla(exe, veri string, veriyiKoru bool, gunluk *log.Logger) error {
	birim := fmt.Sprintf("maestro-ajan-kaldir-%d", time.Now().Unix())
	arg := []string{"--quiet", "--collect", "--unit", birim, "--description", "Maestro ajanını kaldırma (Kaldır ve iptal et)",
		"--on-active=4", exe, "servis-kaldir", "--ikiliyi-sil", "--veri", veri}
	if !veriyiKoru {
		arg = append(arg, "--veriyi-sil")
	}
	ctx, iptal := context.WithTimeout(context.Background(), 15*time.Second)
	defer iptal()
	if c, err := exec.CommandContext(ctx, "systemd-run", arg...).CombinedOutput(); err != nil {
		return fmt.Errorf("systemd-run: %v: %s", err, strings.TrimSpace(string(c)))
	}
	gunluk.Printf("kaldırma zamanlandı: %s (4 sn sonra; birim, ikili%s silinecek)", birim, map[bool]string{true: "", false: " ve veri klasörü"}[veriyiKoru])
	return nil
}

// masaYereliBaslat, yerel masa bileti soketini acar; acilamazsa nedeni
// gunluge yazar ve nil doner (ajan sokete bagli degildir: merkez baglantisi
// ve gorevler soket olmadan da surer).
func masaYereliBaslat(ist *istemci.Istemci, kullanici, yol string, gunluk *log.Logger) *masayerel.Sunucu {
	k, err := istemci.SurecKullanicisiCoz(kullanici)
	if err != nil {
		gunluk.Printf("yerel masa bileti soketi AÇILMADI: %v", err)
		return nil
	}
	if k.Uid == 0 {
		gunluk.Printf("yerel masa bileti soketi AÇILMADI: --masa-yerel root olamaz (soket ayrıcalıksız bir kullanıcı içindir)")
		return nil
	}
	s, err := masayerel.Baslat(masayerel.Ayar{Yol: yol, Uid: k.Uid, Kullanici: k.Ad, Ajan: ist, Surum: surum.Surum, Gunluk: gunluk})
	if err != nil {
		gunluk.Printf("yerel masa bileti soketi AÇILMADI: %v", err)
		return nil
	}
	return s
}

// masaBiletKomutu, yerel masa bileti soketinden bilet (ya da durum) alip
// JSON yazar: tani araci. Izinli kullanici olarak calistirilir (sudo -u K).
func masaBiletKomutu(arg []string) int {
	fs := flag.NewFlagSet("masa-bilet", flag.ContinueOnError)
	yol := fs.String("soket", masayerel.VarsayilanYol, "yerel masa bileti soketi")
	yalnizDurum := fs.Bool("durum", false, "bilet istemeden ajanın durumunu yaz")
	bekle := fs.Bool("bekle", false, "bileti yazdıktan sonra Ctrl-C'ye dek bağlantıyı açık tut (kapanınca bilet iptal edilir)")
	if k, tamam := ayristir(fs, arg); !tamam {
		return k
	}
	ctx, iptal := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer iptal()
	bctx, bitti := context.WithTimeout(ctx, 30*time.Second)
	defer bitti()
	c, err := masayerel.Baglan(bctx, *yol)
	if err != nil {
		hataYaz("sokete bağlanılamadı (%s): %v\n(servis --masa-yerel ile mi çalışıyor, bu kullanıcı izinli mi?)", *yol, err)
		return cikisHata
	}
	defer c.Kapat()
	var y *masayerel.Yanit
	if *yalnizDurum {
		y, err = c.Durum(bctx)
	} else {
		y, err = c.BiletIste(bctx, "")
	}
	if y != nil {
		e := json.NewEncoder(os.Stdout)
		e.SetIndent("", "  ")
		_ = e.Encode(y)
	}
	if err != nil {
		hataYaz("%v", err)
		return cikisHata
	}
	if *bekle && !*yalnizDurum {
		fmt.Fprintf(os.Stderr, "Bağlantı açık, bilet %d sn geçerli (yenilenmez). Ctrl-C ile kapatın: bilet iptal edilir.\n", y.SureSn)
		<-ctx.Done()
	}
	return cikisTamam
}

func servisKurKomutu(arg []string) int {
	fs := flag.NewFlagSet("servis-kur", flag.ContinueOnError)
	merkez := fs.String("merkez", "", "merkez adresi (kimlik yoksa)")
	kod := fs.String("kod", "", "eşleştirme kodu (kimlik yoksa)")
	ad := fs.String("ad", "", "ajanın adı")
	kullanici := fs.String("kullanici", "", "görev süreçlerinin kullanıcısı (varsayılan: sudo'yu çağıran, yoksa root)")
	bildirimYolu := fs.String("bildirim", "", "kurulum betiğinin indirdiği bildirim.json (yanında .imza)")
	kapali := guncellemeKapaliBayragi(fs)
	masaYerel := fs.String("masa-yerel", "", "yerel masa bileti soketini yalnız bu kullanıcıya aç (systemd eki; verilmezse ek değişmez)")
	masaYerelKapat := fs.Bool("masa-yerel-kapat", false, "yerel masa bileti soketini kapat (eki sil)")
	if k, tamam := ayristir(fs, arg); !tamam {
		return k
	}
	var masa *string
	verildi := false
	fs.Visit(func(f *flag.Flag) { verildi = verildi || f.Name == "masa-yerel" })
	switch {
	case verildi && *masaYerelKapat:
		hataYaz("--masa-yerel ve --masa-yerel-kapat birlikte verilemez")
		return cikisKullanim
	case verildi && *masaYerel == "":
		hataYaz("--masa-yerel bir kullanıcı adı ister (kapatmak için --masa-yerel-kapat)")
		return cikisKullanim
	case verildi:
		masa = masaYerel
	case *masaYerelKapat:
		bos := ""
		masa = &bos
	}
	if err := kurulum.ServisKur(kurulum.LinuxKurAyari{Merkez: *merkez, Kod: *kod, Ad: *ad, Kullanici: *kullanici, Cikis: os.Stdout,
		Surum: surum.Surum, Bildirim: *bildirimYolu, GuncellemeKapali: *kapali, MasaYerel: masa}); err != nil {
		hataYaz("%v", err)
		return cikisHata
	}
	return cikisTamam
}

func servisKaldirKomutu(arg []string) int {
	fs := flag.NewFlagSet("servis-kaldir", flag.ContinueOnError)
	sil := fs.Bool("veriyi-sil", false, "kimlik ve veri klasörünü de sil")
	ikili := fs.Bool("ikiliyi-sil", false, "kurulu ikiliyi ("+kurulum.LinuxIkili+") ve yedeklerini de sil")
	veri := fs.String("veri", kurulum.LinuxVeriDizin, "veri klasörü (--veriyi-sil ile silinir)")
	if k, tamam := ayristir(fs, arg); !tamam {
		return k
	}
	if err := kurulum.ServisKaldirAyarli(kurulum.LinuxKaldirAyari{VeriyiSil: *sil, IkiliyiSil: *ikili, VeriDizini: *veri}, os.Stdout); err != nil {
		hataYaz("%v", err)
		return cikisHata
	}
	return cikisTamam
}
