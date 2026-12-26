// maestro-ajan-istemci, cihazlarda calisan ajandir: merkeze disari dogru
// baglanir ve gelen gorevleri yurutur.
//
//	maestro-ajan-istemci kayit --merkez <url> --kod <kod> [--ad AD] [--veri DIZIN]
//	maestro-ajan-istemci calistir [--veri DIZIN]
//	maestro-ajan-istemci durum [--veri DIZIN]
//
// Windows'ta ayrica: kur, durdur, kaldir, servis, oturum. Linux'ta ayrica:
// servis-kur, servis-kaldir, servis, masa-bilet.
package main

import (
	"bufio"
	"context"
	"errors"
	"flag"
	"fmt"
	"log"
	"os"
	"os/signal"
	"strings"
	"sync/atomic"
	"syscall"
	"time"

	"github.com/ubden/maestro/ajan/guncelleme"
	"github.com/ubden/maestro/ajan/istemci"
	"github.com/ubden/maestro/protokol"
	"github.com/ubden/maestro/surum"
)

const kullanimOrtak = `Kullanım: maestro-ajan-istemci <komut> [seçenekler]

Komutlar:
  kayit --merkez URL --kod KOD [--ad AD] [--zorla]   Merkeze kaydolur, kimliği yazar
  calistir [--claude YOL] [--guncelleme-kapali]      Merkeze bağlanır ve görev bekler (konsol kipi;
                                                     yeni sürümü yalnız bildirir, kendini güncellemez)
  durum                                              Servisi, bağlantıyı, kimliği ve yetenekleri yazar
  klasorler                                          Masaüstü, Belgeler ve İndirilenler klasörlerini yazar
  surum                                              Sürümü yazar
` + kullanimTvDene

const kullanimOrtakSon = `
Ortak seçenek:
  --veri DİZİN   Kimlik dosyasının klasörü (varsayılan: sistem klasörü, yazılamıyorsa kullanıcı klasörü)
`

// Cikis kodlari.
const (
	cikisTamam      = 0
	cikisHata       = 1
	cikisIptal      = 2 // kimlik merkezde iptal edilmis
	cikisKayitsiz   = 3 // kimlik dosyasi yok
	cikisYukseltme  = 5 // yukseltilmis (yonetici) istem gerekir
	cikisReddedildi = 6 // durdurma/kaldirma kodu reddedildi
	cikisKullanim   = 64
	// cikisGuncelleme (75): servis guncelleme ya da geri alma icin cikiyor;
	// SCM kurtarma eylemi / systemd Restart=always yeniden baslatir.
	cikisGuncelleme = guncelleme.CikisKodu
)

func main() {
	os.Exit(calis(os.Args[1:]))
}

func kullanimYaz(f *os.File) {
	fmt.Fprint(f, kullanimOrtak+kullanimPlatform+kullanimOrtakSon)
}

func calis(arg []string) int {
	if len(arg) == 0 {
		kullanimYaz(os.Stderr)
		return cikisKullanim
	}
	switch arg[0] {
	case "kayit":
		return kayit(arg[1:])
	case "calistir":
		return calistir(arg[1:])
	case "durum":
		return durum(arg[1:])
	case "klasorler":
		return klasorler()
	case "tv-dene":
		return tvDene(arg[1:])
	case "surum", "--surum", "-v":
		fmt.Println(surum.Surum)
		return cikisTamam
	case "yardim", "-h", "--help", "help":
		kullanimYaz(os.Stdout)
		return cikisTamam
	}
	if k, var_ := platformKomutu(arg[0], arg[1:]); var_ {
		return k
	}
	fmt.Fprintf(os.Stderr, "bilinmeyen komut: %s\n\n", arg[0])
	kullanimYaz(os.Stderr)
	return cikisKullanim
}

func bayraklar(ad string) (*flag.FlagSet, *string) {
	fs := flag.NewFlagSet(ad, flag.ContinueOnError)
	veri := fs.String("veri", "", "kimlik dosyasının klasörü")
	return fs, veri
}

func ayristir(fs *flag.FlagSet, arg []string) (int, bool) {
	if err := fs.Parse(arg); err != nil {
		if errors.Is(err, flag.ErrHelp) {
			return cikisTamam, false
		}
		return cikisKullanim, false
	}
	return 0, true
}

func veriDizini(verilen string) string {
	if verilen != "" {
		return verilen
	}
	return istemci.VarsayilanVeriDizini()
}

func hataYaz(bicim string, arg ...any) {
	fmt.Fprintf(os.Stderr, "maestro-ajan-istemci: "+bicim+"\n", arg...)
}

// sondaBekle, yukseltilerek acilan pencerede ciktinin okunabilmesi icin
// Enter bekler.
func sondaBekle(bekle bool, kod int) int {
	if bekle {
		fmt.Print("\nKapatmak için Enter'a basın...")
		_, _ = bufio.NewReader(os.Stdin).ReadString('\n')
	}
	return kod
}

func kayit(arg []string) int {
	fs, veri := bayraklar("kayit")
	merkez := fs.String("merkez", "", "merkez adresi (örnek: https://maestro.ornek.com/pwa/ajan)")
	kod := fs.String("kod", "", "eşleştirme kodu")
	ad := fs.String("ad", "", "ajanın adı (kodda ad verildiyse o geçerlidir)")
	zorla := fs.Bool("zorla", false, "kayıtlı kimliğin üzerine yaz")
	if k, tamam := ayristir(fs, arg); !tamam {
		return k
	}
	if *merkez == "" || *kod == "" {
		hataYaz("--merkez ve --kod zorunlu")
		return cikisKullanim
	}
	dizin := veriDizini(*veri)
	if eski, err := istemci.KimlikOku(dizin); err == nil && eski.Durum == protokol.DurumEtkin && !*zorla {
		hataYaz("bu cihaz zaten kayıtlı: %s (%s). Üzerine yazmak için --zorla ekleyin", eski.AjanID, eski.Ad)
		return cikisHata
	}
	ctx, iptal := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer iptal()
	ctx, sure := context.WithTimeout(ctx, 45*time.Second)
	defer sure()
	k, err := istemci.Kaydol(ctx, *merkez, *kod, *ad, dizin, nil)
	if err != nil {
		hataYaz("kayıt başarısız: %v", err)
		return cikisHata
	}
	fmt.Printf("Kayıt tamam.\n  Ajan kimliği: %s\n  Ad: %s\n  Merkez: %s\n  Kimlik dosyası: %s\n", k.AjanID, k.Ad, k.Merkez, dizin+string(os.PathSeparator)+istemci.KimlikDosyasi)
	return cikisTamam
}

// konsolAjani, istemciyi calistirir; Ctrl-C (ya da SIGTERM, Windows'ta
// konsol kapanisi) gelince merkeze veda edip durur. Merkez boylece bu
// duruşu "beklenmedik kopus" saymaz. cik'tan (bos olabilir) bir neden
// gelirse (guncelleme, geri alma) merkeze "guncelleme" vedasi gider ve
// ilk donus degeri true olur: surec guncelleme.CikisKodu ile cikmalidir.
func konsolAjani(ist *istemci.Istemci, gunluk *log.Logger, neden func() string, cik <-chan string) (bool, error) {
	sinyal, sinyalIptal := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer sinyalIptal()
	ctx, iptal := context.WithCancel(context.Background())
	defer iptal()
	var guncellemeIcin atomic.Bool
	go func() {
		select {
		case <-sinyal.Done():
			_ = ist.Veda(neden(), 0)
			iptal()
		case n := <-cik:
			gunluk.Printf("yeniden başlatılıyor (%s)", n)
			guncellemeIcin.Store(true)
			_ = ist.Veda(protokol.VedaGuncelleme, 0)
			iptal()
		case <-ctx.Done():
		}
	}()
	err := ist.Calistir(ctx)
	return guncellemeIcin.Load(), err
}

// guncellemeYaz, durum ciktisinin guncelleme satiridir.
func guncellemeYaz(g *protokol.GuncellemeBilgisi) {
	if g == nil {
		return
	}
	durum := g.Durum
	if durum == "" {
		durum = "henüz denetlenmedi"
	}
	satir := "Güncelleme: " + durum
	if g.HedefSurum != "" {
		satir += ", bildirim " + g.HedefSurum
	}
	if g.Kapali {
		satir += " (otomatik güncelleme KAPALI)"
	}
	if !g.SonKontrol.IsZero() {
		satir += ", son denetim " + g.SonKontrol.Local().Format("2006-01-02 15:04:05")
	}
	fmt.Println(satir)
	if g.SonHata != "" {
		fmt.Printf("  Son güncelleme hatası: %s\n", g.SonHata)
	}
}

// ortamEvet, ortam degiskeninin acik (1, evet, true, yes) oldugunu soyler.
func ortamEvet(ad string) bool {
	switch strings.ToLower(strings.TrimSpace(os.Getenv(ad))) {
	case "1", "evet", "true", "yes", "acik":
		return true
	}
	return false
}

// guncellemeKapaliBayragi, --guncelleme-kapali bayragini tanimlar.
func guncellemeKapaliBayragi(fs *flag.FlagSet) *bool {
	return fs.Bool("guncelleme-kapali", ortamEvet("MAESTRO_GUNCELLEME_KAPALI"), "kendini güncellemeyi kapat (ortam MAESTRO_GUNCELLEME_KAPALI=1); durumda ve merkezde görünür")
}

func calistir(arg []string) int {
	fs, veri := bayraklar("calistir")
	claude := fs.String("claude", os.Getenv("MAESTRO_CLAUDE"), "claude ikilisinin yolu (boşsa PATH ve bilinen yerler; ortam MAESTRO_CLAUDE)")
	kapali := guncellemeKapaliBayragi(fs)
	if k, tamam := ayristir(fs, arg); !tamam {
		return k
	}
	gunluk := log.New(os.Stderr, "maestro-ajan-istemci: ", log.LstdFlags)
	dizin := veriDizini(*veri)
	// Konsol kipi yeni surumu yalniz bildirir; ikiliyi degistirmez.
	ajan := &guncelleme.IstemciAjani{}
	g := guncelleme.Yeni(guncelleme.Ayar{VeriDizini: dizin, Surum: surum.Surum, Kip: protokol.GuncellemeKipKonsol, Kapali: *kapali, Gunluk: gunluk}, ajan)
	ayar := istemci.Ayar{VeriDizini: dizin, Surum: surum.Surum, Gunluk: gunluk, Claude: *claude}
	g.IstemciAyari(&ayar)
	ist := istemci.Yeni(ayar)
	ajan.Ist = ist
	gctx, giptal := context.WithCancel(context.Background())
	defer giptal()
	go g.Calistir(gctx)
	_, err := konsolAjani(ist, gunluk, func() string { return protokol.VedaDurduruldu }, nil)
	return calismaSonucu(err, gunluk)
}

// calismaSonucu, istemcinin donus hatasini cikis koduna cevirir.
func calismaSonucu(err error, gunluk *log.Logger) int {
	switch {
	case errors.Is(err, istemci.ErrKayitsiz):
		hataYaz("bu cihaz kayıtlı değil; önce: maestro-ajan-istemci kayit --merkez URL --kod KOD")
		return cikisKayitsiz
	case errors.Is(err, istemci.ErrIptal):
		hataYaz("ajan kimliği merkezde iptal edilmiş; yeniden kayıt gerekir")
		return cikisIptal
	case errors.Is(err, context.Canceled):
		gunluk.Printf("durduruldu")
		return cikisTamam
	case err != nil:
		hataYaz("%v", err)
		return cikisHata
	}
	return cikisTamam
}

// klasorler, dosya_bul ve dosya_indir'in kullandigi bilinen klasorleri yazar.
func klasorler() int {
	for _, kok := range []string{protokol.KokMasaustu, protokol.KokBelgeler, protokol.KokIndirilenler} {
		yol, var_, err := istemci.BilinenKlasor(kok)
		switch {
		case err != nil:
			fmt.Printf("%-13s çözülemedi: %v\n", kok+":", err)
		case var_:
			fmt.Printf("%-13s %s\n", kok+":", yol)
		default:
			fmt.Printf("%-13s %s (yok; indirmede oluşturulur)\n", kok+":", yol)
		}
	}
	return cikisTamam
}

func durum(arg []string) int {
	fs, veri := bayraklar("durum")
	onplan := fs.Bool("onplan", false, "önplan (geliştirme) kipindeki servisi sorgula (Windows)")
	onek := fs.String("boru-onek", "", "servisin boru öneki (Windows; varsayılan kurulu servis)")
	if k, tamam := ayristir(fs, arg); !tamam {
		return k
	}
	// Windows'ta kurulu (ya da onplan) servis varsa once onun durumu yazilir.
	if k, yazildi := servisDurumu(*onplan, *onek, *veri != ""); yazildi {
		return k
	}
	dizin := veriDizini(*veri)
	fmt.Printf("Sürüm: %s\nVeri klasörü: %s\n", surum.Surum, dizin)
	k, err := istemci.KimlikOku(dizin)
	if errors.Is(err, istemci.ErrKayitsiz) {
		fmt.Println("Kayıtlı: hayır")
		return cikisKayitsiz
	}
	if err != nil {
		hataYaz("%v", err)
		return cikisHata
	}
	// Belirtec bilerek yazilmaz.
	fmt.Printf("Kayıtlı: evet\nAjan kimliği: %s\nAd: %s\nMerkez: %s\nDurum: %s\n", k.AjanID, k.Ad, k.Merkez, k.Durum)
	if c := istemci.ClaudeBul(); c != "" {
		fmt.Printf("Claude: %s\n", c)
	} else {
		fmt.Println("Claude: bulunamadı")
	}
	if k.Durum == protokol.DurumIptal {
		return cikisIptal
	}
	return cikisTamam
}
