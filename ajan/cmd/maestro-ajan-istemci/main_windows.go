//go:build windows

package main

import (
	"context"
	"errors"
	"flag"
	"fmt"
	"io"
	"log"
	"os"
	"os/signal"
	"path/filepath"
	"syscall"
	"time"

	"golang.org/x/sys/windows/registry"
	"golang.org/x/sys/windows/svc"
	"golang.org/x/sys/windows/svc/mgr"

	"github.com/ubden/maestro/ajan/kaldirma"
	"github.com/ubden/maestro/ajan/kurulum"
	"github.com/ubden/maestro/ajan/oturum"
	"github.com/ubden/maestro/ajan/oturumipc"
	"github.com/ubden/maestro/ajan/servis"
	"github.com/ubden/maestro/protokol"
	"github.com/ubden/maestro/surum"
)

const kullanimPlatform = `
Windows servisi (yükseltilmiş komut istemi gerekenler *):
  kur --merkez URL --kod KOD [--ad AD]               * Servisi kurar ve başlatır (ikili Program Files'a, kimlik ProgramData'ya)
  kur --kimlik-tasi DİZİN [--eskiyi-durdur]          * Var olan kimliği taşıyarak kurar (yeniden eşleştirme yok)
  kur [--bildirim YOL] [--durdurma-kodu KOD]         * Servis kuruluysa yerinde günceller (eski sürümse; aynıysa
                                                       durumu yazar). Çalışan servis yeni ikiliyi imzalı bildirimle
                                                       kendisi doğrular; 0.3.0 servisi için --durdurma-kodu gerekir
      [--guncelleme-kapali]                          Yeni kurulumda servisi kendini güncellemeyecek biçimde kurar
      [--guvenlik-duvari-kurali=false]               Bu ikilinin iki güvenlik duvarı kuralını eklemeyi kapatır (kalıcı;
                                                       var olan Maestro kuralları silinir). Varsayılan açık
      [--defender-dislama]                           Yalnız kurulum klasörünü Defender taramasından çıkarır (yanlış alarm
                                                       çıkarsa). Yeni kurulumda verilmezse eklenmez; var olan kurulumda
                                                       verilmezse ayar değişmez; =false kalıcı kapatır, dışlamayı siler
      [--defender-dislama-zorla]                     EDR (Defender for Endpoint) bağlı makinede bile dışlamayı ajan
                                                       kendi ekler (kalıcı). Varsayılan: EDR'de ekleme, merkezi/Intune'a bırak
      [--masa=false]                                 Sesli masaüstünü (çift alkış dinleme, masa penceresi) kapatır
                                                       (kalıcı, veri klasöründe masa.json; =true yeniden açar). Varsayılan açık
  durdur --kod KOD                                   * Servisi durdurur (kod Maestro'dan: maestro-ajan durdurma-kodu <ajan>)
  kaldir --kod KOD [--veriyi-koru]                   * Servisi ve dosyalarını kaldırır (kaldırma kodu ister)
  servis [--onplan] [--guncelleme-kapali]              Servis süreci (SCM başlatır; --onplan: geliştirme için önplanda;
                                                       kendini günceller, güncellemede 75 koduyla çıkar)
  oturum                                               Kullanıcı oturumundaki parça (tepsi; servis başlatır)
  masa-dene <pencere|olcum|alkis|el|tunel|zincir> [...] Geliştirme: saydam masa penceresi, alkış dinleyicisi, el
                                                       hareketiyle fare denemesi (el: varsayılan alıştırma, girdi yok),
                                                       masa tüneli (tunel: deneme kimliğiyle vekil + pencere) ve
                                                       masa denetleyicisinin tamamı (zincir: alkış → pencere → kapanış)
  girdi-dene [--ekran] [--girdi] [--ses]               Geliştirme: Aşama 9 gerçek makine denetimi (ekran görüntüsü yalnız
                                                       bellekte; girdi yalnız kendi geçici penceresine)
  * komutları --yukselt ile UAC onayı isteyerek yeniden açılır.
`

func platformKomutu(ad string, arg []string) (int, bool) {
	switch ad {
	case "servis":
		return servisKomutu(arg), true
	case "oturum":
		// Asama 7.5: oturum parcasi masa denetleyicisini de calistirir.
		// Asama 9: ekran ve girdi gorevleri de parcadadir.
		return oturum.CalistirSecenekli(arg, surum.Surum, oturum.Secenekler{Masa: masaKancasi, Kumanda: kumandaKancasi}), true
	case "kur":
		return kurKomutu(arg), true
	case "durdur":
		return kodluKomut(oturumipc.KomutDurdur, arg), true
	case "kaldir":
		return kodluKomut(oturumipc.KomutKaldir, arg), true
	case "servis-kur", "servis-kaldir":
		hataYaz("%s Linux içindir; Windows'ta: kur / kaldir", ad)
		return cikisKullanim, true
	case "masa-dene":
		return masaDene(arg), true
	case "girdi-dene":
		return girdiDene(arg), true
	case kaldirma.TemizleKomutAdi:
		// kendini kaldirmada servisin baslattigi gecici kopya
		// (servis cikinca ikiliyi ve veri klasorunu siler; elle kullanilmaz).
		return kaldirma.TemizleKomutu(arg, os.Stderr), true
	}
	return 0, false
}

// gunlukAc, servis gunluk dosyasini acar; 5 MiB'i asmissa bir oncekine tasir.
func gunlukAc(yol string) (io.Writer, error) {
	if err := os.MkdirAll(filepath.Dir(yol), 0o700); err != nil {
		return nil, err
	}
	if b, err := os.Stat(yol); err == nil && b.Size() > 5<<20 {
		_ = os.Rename(yol, yol+".1")
	}
	return os.OpenFile(yol, os.O_CREATE|os.O_APPEND|os.O_WRONLY, 0o600)
}

func servisKomutu(arg []string) int {
	fs := flag.NewFlagSet("servis", flag.ContinueOnError)
	veri := fs.String("veri", "", "veri klasörü (varsayılan servis için ProgramData\\Maestro\\ajan; önplanda zorunlu)")
	onplan := fs.Bool("onplan", false, "servisi siradan süreç olarak, bu oturumda çalıştır (geliştirme)")
	onek := fs.String("boru-onek", "", "boru öneki (varsayılan: maestro-ajan, önplanda maestro-ajan-onplan)")
	claude := fs.String("claude", os.Getenv("MAESTRO_CLAUDE"), "claude ikilisi (servis kendisi çalıştırmaz)")
	kapali := guncellemeKapaliBayragi(fs)
	tepsisiz := fs.Bool("tepsisiz", false, "önplan kipinde oturum parçasını tepsi simgesi olmadan başlat (sınama)")
	masaAcik := fs.Bool("masa", !ortamEvet("MAESTRO_MASA_KAPALI"), "masa (sesli masaüstü): =false zorla kapatır (ortam MAESTRO_MASA_KAPALI=1); verilmezse veri klasöründeki masa.json geçer (yoksa açık)")
	if k, tamam := ayristir(fs, arg); !tamam {
		return k
	}
	scm := servis.SCMAltinda()
	if !*onplan && !scm {
		hataYaz("bu komutu Windows servis yöneticisi çalıştırır. Kurmak için: kur --merkez URL --kod KOD; denemek için: servis --onplan --veri DİZİN")
		return cikisKullanim
	}
	if *veri == "" {
		if *onplan {
			hataYaz("--onplan ile --veri zorunlu (gerçek servisin kimliğini kullanmamak için)")
			return cikisKullanim
		}
		*veri = kurulum.VarsayilanVeriDizini()
	}
	var gunluk *log.Logger
	if *onplan {
		gunluk = log.New(os.Stderr, "maestro-ajan-servis: ", log.LstdFlags)
	} else {
		w, err := gunlukAc(kurulum.GunlukYolu(*veri))
		if err != nil {
			w = io.Discard
		}
		gunluk = log.New(w, "", log.LstdFlags)
	}
	s, err := servis.Yeni(servis.Ayar{VeriDizini: *veri, Surum: surum.Surum, Gunluk: gunluk, Claude: *claude, Onplan: *onplan, BoruOneki: *onek,
		GuncellemeKapali: *kapali, Tepsisiz: *tepsisiz && *onplan, MasaKapali: !*masaAcik})
	if err != nil {
		gunluk.Printf("servis kurulamadı: %v", err)
		hataYaz("%v", err)
		return cikisHata
	}
	gunluk.Printf("başlıyor: sürüm %s, veri %s, önek %s, önplan %v, güncelleme kapalı %v", surum.Surum, *veri, s.Onek(), *onplan, *kapali)
	if !*onplan {
		if err := servis.SCMIleCalistir(s); err != nil {
			gunluk.Printf("servis yöneticisi hatası: %v", err)
			return cikisHata
		}
		return cikisTamam
	}
	sinyal, iptal := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer iptal()
	go func() {
		<-sinyal.Done()
		s.DurdurIste(protokol.VedaDurduruldu)
	}()
	if err := s.Calistir(context.Background()); err != nil {
		if errors.Is(err, servis.ErrGuncellemeCikisi) {
			gunluk.Printf("güncelleme için çıkılıyor (kod %d)", cikisGuncelleme)
			return cikisGuncelleme
		}
		hataYaz("%v", err)
		return cikisHata
	}
	return cikisTamam
}

// yukseltmeGerekli, yukseltilmemis istemde mesaj yazar ya da --yukselt ile
// UAC onayli yeniden calistirir.
func yukseltmeGerekli(yukselt bool) int {
	if !yukselt {
		hataYaz("%v. Yönetici olarak açılmış bir komut isteminde çalıştırın ya da --yukselt ekleyin (UAC onayı istenir).", kurulum.ErrYukseltilmemis)
		return cikisYukseltme
	}
	if err := kurulum.YukselterekCalistir(os.Args[1:]); err != nil {
		hataYaz("yükseltilerek başlatılamadı: %v", err)
		return cikisYukseltme
	}
	fmt.Println("Yükseltilmiş pencere açıldı; işlem orada sürüyor.")
	return cikisTamam
}

func kurKomutu(arg []string) int {
	fs := flag.NewFlagSet("kur", flag.ContinueOnError)
	merkez := fs.String("merkez", "", "merkez adresi (örnek: https://maestro.ornek.com/pwa/ajan)")
	kod := fs.String("kod", "", "eşleştirme kodu (kimlik yoksa)")
	ad := fs.String("ad", "", "ajanın adı")
	tasi := fs.String("kimlik-tasi", "", "kimliği bu klasörden TAŞI (örnek: %LOCALAPPDATA%\\Maestro\\ajan)")
	eskiyiDurdur := fs.Bool("eskiyi-durdur", false, "çalışan elle başlatılmış maestro-ajan-istemci süreçlerini sonlandır")
	yukselt := fs.Bool("yukselt", false, "yükseltilmemişse UAC onayıyla yeniden aç")
	bekle := fs.Bool("sonda-bekle", false, "bitince Enter bekle")
	bildirimYolu := fs.String("bildirim", "", "kurulum betiğinin indirdiği bildirim.json (yanında .imza); yerinde güncellemede servise verilir")
	durdurmaKodu := fs.String("durdurma-kodu", "", "kendini güncelleyemeyen eski servisi (0.3.0) durdurmak için Maestro'dan alınan kod")
	kapali := guncellemeKapaliBayragi(fs)
	duvarKurali := fs.Bool("guvenlik-duvari-kurali", true, "bu ikili için güvenlik duvarı kurallarını ekle (false: kalıcı kapatır, var olanları siler)")
	defenderDislama := fs.Bool("defender-dislama", true, "kurulum klasörü için Defender dışlaması ekle (yeni kurulumda verilmezse eklenmez; var olan kurulumda verilmezse ayar değişmez; false: kalıcı kapatır, var olanı siler)")
	defenderZorla := fs.Bool("defender-dislama-zorla", false, "EDR (Defender for Endpoint) bağlı makinede bile dışlamayı ajan kendi eklesin (varsayılan: EDR'de ekleme, merkezi/Intune'a bırak)")
	masaBayragi := fs.Bool("masa", true, "sesli masaüstü (çift alkış dinleme ve masa penceresi); false kalıcı kapatır (masa.json)")
	if k, tamam := ayristir(fs, arg); !tamam {
		return k
	}
	// Yalniz acikca verilen koruma bayraklari ayari degistirir.
	var duvarAyari, defenderAyari, zorlaAyari, masaAyari *bool
	fs.Visit(func(f *flag.Flag) {
		switch f.Name {
		case "masa":
			masaAyari = masaBayragi
		case "guvenlik-duvari-kurali":
			duvarAyari = duvarKurali
		case "defender-dislama":
			defenderAyari = defenderDislama
		case "defender-dislama-zorla":
			zorlaAyari = defenderZorla
		}
	})
	if !kurulum.Yukseltilmis() {
		return yukseltmeGerekli(*yukselt)
	}
	// %LOCALAPPDATA% (PowerShell genisletmez) ve $env tarzi degiskenler acilir.
	kimlikDizini := os.ExpandEnv(*tasi)
	if acik, err := registry.ExpandString(kimlikDizini); err == nil {
		kimlikDizini = acik
	}
	err := kurulum.Kur(kurulum.KurAyari{
		Merkez: *merkez, Kod: *kod, Ad: *ad, KimlikTasi: kimlikDizini, EskiyiDurdur: *eskiyiDurdur, Cikis: os.Stdout,
		Surum: surum.Surum, Bildirim: *bildirimYolu, DurdurmaKodu: *durdurmaKodu, GuncellemeKapali: *kapali,
		GuvenlikDuvariKurali: duvarAyari, DefenderDislama: defenderAyari, DefenderDislamaZorla: zorlaAyari,
		Masa: masaAyari,
	})
	if err != nil {
		hataYaz("kurulum başarısız: %v", err)
		return sondaBekle(*bekle, cikisHata)
	}
	return sondaBekle(*bekle, cikisTamam)
}

// kodluKomut, durdur ve kaldir komutlaridir.
func kodluKomut(komut string, arg []string) int {
	fs := flag.NewFlagSet(komut, flag.ContinueOnError)
	kod := fs.String("kod", "", "Maestro'dan alınan kod (maestro-ajan durdurma-kodu <ajan>)")
	onplan := fs.Bool("onplan", false, "önplan (geliştirme) kipindeki servise gönder")
	onek := fs.String("boru-onek", "", "boru öneki")
	koru := fs.Bool("veriyi-koru", false, "kaldırırken kimlik ve veri klasörünü silme")
	yukselt := fs.Bool("yukselt", false, "yükseltilmemişse UAC onayıyla yeniden aç")
	bekle := fs.Bool("sonda-bekle", false, "bitince Enter bekle")
	if k, tamam := ayristir(fs, arg); !tamam {
		return k
	}
	if *kod == "" {
		ek := ""
		if komut == oturumipc.KomutKaldir {
			ek = " --islem kaldir"
		}
		hataYaz("--kod zorunlu (Maestro'da: maestro-ajan durdurma-kodu <ajan>%s)", ek)
		return cikisKullanim
	}
	if !*onplan && !kurulum.Yukseltilmis() {
		return yukseltmeGerekli(*yukselt)
	}
	if *onek == "" {
		*onek = oturumipc.VarsayilanOnek
		if *onplan {
			*onek = oturumipc.OnplanOnek
		}
	}
	var bilgi kurulum.ServisBilgisi
	if komut == oturumipc.KomutKaldir && !*onplan {
		b, err := kurulum.ServisSorgula()
		if err != nil || !b.Kurulu {
			hataYaz("servis kurulu değil")
			return sondaBekle(*bekle, cikisHata)
		}
		bilgi = b
	}
	yanit, err := servis.Iste(context.Background(), *onek, true, !*onplan, oturumipc.Istek{Komut: komut, Kod: *kod, VeriyiKoru: *koru})
	if err != nil {
		if errors.Is(err, servis.ErrYetkiYok) {
			hataYaz("%v", err)
			return sondaBekle(*bekle, cikisYukseltme)
		}
		hataYaz("servise ulaşılamadı: %v", err)
		return sondaBekle(*bekle, cikisHata)
	}
	if !yanit.Tamam {
		hataYaz("reddedildi (%s): %s", yanit.Hata, yanit.Ileti)
		return sondaBekle(*bekle, cikisReddedildi)
	}
	fmt.Printf("Kod kabul edildi: %s.\n", yanit.Ileti)
	if err := kurulum.DurmasiniBekle(*onek, *onplan, 30*time.Second); err != nil {
		hataYaz("%v", err)
		return sondaBekle(*bekle, cikisHata)
	}
	fmt.Println("Servis durdu.")
	if komut == oturumipc.KomutKaldir {
		if *onplan {
			fmt.Println("Önplan kipi: kayıt ve dosyalar silinmedi.")
		} else {
			kurulum.KaldirmaSonrasi(bilgi, *koru, os.Stdout)
			fmt.Println("Merkezdeki kaydı da silmek için Maestro'da: maestro-ajan iptal-et <ajan>")
		}
	} else {
		fmt.Println("Bir sonraki açılışta servis yeniden başlar (otomatik başlangıç). Kalıcı kaldırmak için: kaldir --kod <KOD>")
	}
	return sondaBekle(*bekle, cikisTamam)
}

func durumAdi(s svc.State) string {
	switch s {
	case svc.Stopped:
		return "durdu"
	case svc.StartPending:
		return "başlıyor"
	case svc.StopPending:
		return "duruyor"
	case svc.Running:
		return "çalışıyor"
	}
	return fmt.Sprintf("durum %d", s)
}

// servisDurumu, kurulu ya da onplan servisin durumunu yazar. Servis yoksa
// ve onplan istenmediyse false doner (konsol kipinin durumu yazilir).
func servisDurumu(onplan bool, onek string, veriVerildi bool) (int, bool) {
	if onek == "" {
		onek = oturumipc.VarsayilanOnek
		if onplan {
			onek = oturumipc.OnplanOnek
		}
	}
	if !onplan {
		if veriVerildi {
			return 0, false
		}
		b, err := kurulum.ServisSorgula()
		if err != nil || !b.Kurulu {
			return 0, false
		}
		baslangic := "elle"
		switch b.Baslangic {
		case mgr.StartAutomatic:
			baslangic = "otomatik"
			if b.Gecikmeli {
				baslangic = "otomatik (gecikmeli)"
			}
		case mgr.StartDisabled:
			baslangic = "devre dışı"
		}
		fmt.Printf("Servis: %s (%s), %s, başlangıç %s\n  İkili: %s\n  Veri: %s\n", servis.ServisAdi, servis.GorunenAd, durumAdi(b.Durum), baslangic, b.Ikili, b.VeriDizini)
		if b.Durum != svc.Running {
			return cikisHata, true
		}
	}
	yanit, err := servis.Iste(context.Background(), onek, false, !onplan, oturumipc.Istek{Komut: oturumipc.KomutDurum})
	if err != nil || yanit.Durum == nil {
		if onplan {
			fmt.Printf("Önplan servisi (%s) yanıt vermiyor: %v\n", onek, err)
		} else {
			fmt.Printf("Servisin durum borusuna ulaşılamadı: %v\n", err)
		}
		return cikisHata, true
	}
	d := yanit.Durum
	kip := ""
	if d.Onplan {
		kip = " (önplan)"
	}
	fmt.Printf("Servis süreci%s: PID %d, sürüm %s, başlangıç %s\n", kip, d.PID, d.Surum, d.Baslangic.Local().Format("2006-01-02 15:04:05"))
	baglanti := "bağlı değil"
	switch {
	case d.Bagli:
		baglanti = "bağlı"
		if d.SunucuSurum != "" {
			baglanti += " (merkez sürümü " + d.SunucuSurum + ")"
		}
	case d.Ayrildi != "":
		baglanti = "bağlı değil (" + d.Ayrildi + ")"
	}
	fmt.Printf("Merkez: %s — %s\n", d.Merkez, baglanti)
	fmt.Printf("Ajan: %s (%s)\n", d.Ad, d.AjanID)
	fmt.Printf("Süren görev: %d\n", d.Gorevler)
	if d.SonGorev != nil {
		fmt.Printf("Son görev: %s, kod %d %s (%s)\n", d.SonGorev.Tur, d.SonGorev.Kod, d.SonGorev.Hata, d.SonGorev.Bitis.Local().Format("15:04:05"))
	}
	if len(d.Oturumlar) == 0 {
		fmt.Println("Oturumlar: yok (kimse oturum açmamış)")
	}
	for _, o := range d.Oturumlar {
		kilit := "açık"
		if o.Kilitli {
			kilit = "kilitli"
		}
		parca := "parça bağlı değil"
		if o.Yardimci {
			parca = fmt.Sprintf("parça bağlı (PID %d)", o.YardimciPID)
		} else if o.SonHata != "" {
			parca += ": " + o.SonHata
		}
		etkin := "etkin"
		if !o.Etkin {
			etkin = "bağlantısız"
		}
		konsol := ""
		if o.Konsol {
			konsol = ", konsol"
		}
		fmt.Printf("Oturum %d: %s (%s%s), %s, %s, yeniden başlatma %d\n", o.Kimlik, o.Kullanici, etkin, konsol, kilit, parca, o.YenidenSayi)
	}
	if d.Kod != nil {
		ad := "durdurma"
		if d.Kod.Islem == protokol.IslemKaldir {
			ad = "kaldırma"
		}
		fmt.Printf("Geçerli %s kodu: var (bitiş %s)\n", ad, d.Kod.Bitis.Local().Format("15:04:05"))
	} else {
		fmt.Println("Geçerli durdurma kodu: yok")
	}
	guncellemeYaz(d.Guncelleme)
	if k := d.Koruma; k != nil {
		fmt.Printf("Koruma: güvenlik duvarı kuralı %s, Defender dışlaması %s (%s)\n", k.GuvenlikDuvari, k.Defender, k.Zaman.Local().Format("2006-01-02 15:04:05"))
		if k.Ayrinti != "" {
			fmt.Printf("  %s\n", k.Ayrinti)
		}
	} else if !d.Onplan {
		fmt.Println("Koruma: henüz denetlenmedi (açılıştan ~10 sn sonra) ya da servis sürümü bunu bildirmiyor")
	}
	if !d.Bagli {
		return cikisHata, true
	}
	return cikisTamam, true
}
