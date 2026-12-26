package komut

import (
	"context"
	"encoding/base64"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"io"
	"net"
	"net/http"
	"net/url"
	"os"
	"path/filepath"
	"sort"
	"strconv"
	"strings"
	"text/tabwriter"
	"time"

	"github.com/ubden/maestro/aktarim"
	"github.com/ubden/maestro/protokol"
)

// Asama 10: "tv" komutlari (merkezin /yerel/tv uclari). Cihaz kimligi, ajan
// secimi ve APK aktarimi merkezdedir; burasi argumani hazirlar ve sonucu
// yazar. Yazilan metin (tv yaz) hicbir zaman ekrana geri yazilmaz.

// Asama 10 cikis kodlari.
const (
	CikisTvYok            = 97  // kayitli cihaz yok ya da ad cozulemedi
	CikisTvOnayBekleniyor = 98  // televizyonda "USB hata ayiklamaya izin verilsin mi?" yanitlanmadi
	CikisTvEslesmeYok     = 99  // eslesme yok ya da televizyon izin vermedi
	CikisTvBulunamadi     = 100 // cihaz agda bulunamadi ya da ADB yanit vermiyor
	CikisTvAsciiDisi      = 101 // metinde ASCII disi (Turkce) harf
	CikisTvPaketYok       = 102 // uygulama kurulu degil
	CikisTvKomutHatasi    = 103 // televizyondaki komut ya da kurulum basarisiz
	CikisTvKorunanPaket   = 104 // sistem paketi kaldirilmaz
	CikisTvSecici         = 105 // baglanti: televizyon adresin hangi uygulamayla acilacagini soruyor ("Bununla ac")
	CikisTvKorumali       = 106 // ekran: on plandaki uygulama ekran goruntusune izin vermiyor (0 bayt)
	CikisTvImza           = 107 // kur: imza sertifikasi --imza ile ya da parcalar arasinda tutmadi; kurulmadi
	CikisTvIslemci        = 108 // kur: parcali pakette televizyonun islemcisine uyan parca yok; kurulmadi
	// CikisTvUlasilamiyor: televizyon kapali ya da agda degil
	// (kayitli adres yanit vermedi, adres degismis gorunmuyor; ag taranmadi).
	// Kapali televizyonda ~5 sn'de doner; adres degistiyse --tara.
	CikisTvUlasilamiyor = 110
)

const tvKullanim = `Televizyon (Aşama 10; Fire TV / Android TV, ADB, aynı ağdaki ajan üzerinden):
  tv bul [--uzerinden A] [--sure 3s] [--json]
      Ajan(lar)ın kendi yerel ağında Fire TV'leri arar (mDNS, SSDP/DIAL; yanıt yoksa /24'te 5555 yoklaması).
      Yalnız imzayla el sıkışır: televizyonda pencere açılmaz.
  tv ekle <adres[:port]> [--ad AD] [--uzerinden A] [--bekle 45] [--json]
      Eşleştirir ve kaydeder. İlk seferde televizyonda "USB hata ayıklamaya izin verilsin
      mi?" çıkar: "Bu bilgisayardan her zaman izin ver" + TAMAM (çıkış 98: izin bekleniyor).
  tv ekle <cihaz> --uzerinden A [--bekle 45]
      Elle ajan yetkilendirme (çoğunlukla gerekmez: yetkili ajan televizyona ulaşamazsa merkez
      televizyona ulaşan ajanla izin penceresini kendisi açtırır). ADB anahtarı ajan başınadır;
      televizyon yalnız onayladığı ajanları tanır.
  tv liste [--json]                       Kayıtlı cihazlar ve yetkili ajanları
  tv sil <cihaz>                          Kaydı siler (televizyona dokunmaz)
  tv durum <cihaz> [--tara] [--json]      Uyanık/uykuda, ön plandaki uygulama, ses
      Ajan seçimi: televizyonun ağındaki çevrimiçi ajanlardan önce yetkili olanlar. Yetkili ajan
      ulaşamazsa televizyona ulaşan ajanla televizyonda izin penceresi açılır: kabul edilirse işlem
      yapılır; yanıtlanmazsa çıkış 98 ("her zaman izin ver" deyip yeniden çalıştırın; kabul
      edilince ajan yetkili olur). Televizyonun ağında olmayan ajan yalnız --tara ile arar (--uzerinden
      ile seçilse de: --tara yoksa ağ taranmaz, hemen çıkış 84). İşlemlerdeki --uzerinden varsayılan
      ajanı değiştirmez; varsayılanı seçmek için: tv ekle <cihaz> --uzerinden A (ajanı öne alır).
      Televizyon kapalıysa ağ taranmaz: ~5 sn'de çıkış 110. --tara: kayıtlı adreste yoksa ağı
      tarar (adres değiştiyse; yavaş). --tara her kimlikli komutta geçerlidir.
  tv tus <cihaz> <tuş> [tuş...] [--tekrar N]     tv tus --liste
  tv ac <cihaz> <paket | netflix | youtube | prime | ...>
  tv kapat <cihaz> <paket | takma ad>
  tv uygulamalar <cihaz> [--hepsi] [--json]
  tv baglanti <cihaz> <http/https adresi> [--uygulama <takma ad | paket | yok>]
      Adres uygulamaya yöneltilir: --uygulama verilmezse adresin makine adına göre (watch.amazon.com,
      app.primevideo.com → Prime Video; disneyplus.com → Disney+; …) yalnız o uygulama kuruluysa.
      "yok": seçilmez. Televizyon "Bununla aç" sorarsa çıkış 105.
  tv yaz <cihaz> -- <metin | ->           Yalnız ASCII (Türkçe harf: çıkış 101); metin günlüğe yazılmaz.
                                          Göründüğünü tv ekran ile doğrulayın (odak metin alanında olmalı)
  tv ses <cihaz> ac [N] | kis [N] | sessiz | ayarla <0-100> | durum
  tv uyut <cihaz>    tv uyandir <cihaz>   (uyandır: ulaşılamazsa Wake-on-LAN)
  tv ekran <cihaz> [-o DOSYA|KLASÖR/] [--png] [--en-buyuk 1920] [--kalite 85] [--ustune-yaz] [--json]
  tv kur <cihaz> <APK | .apkm | .xapk | .apks> [--imza SHA256] [--diller tr,en,de | hepsi]
      Dosya bu bilgisayardan (merkezin diskinden) gider; HER ZAMAN onay kartı. Tek APK mı parçalı paket mi içeriğe
      bakılarak anlaşılır. Parçalı pakette ana APK + televizyonun işlemcisine (ABI) ve ekran yoğunluğuna uyan parça +
      dil parçaları (varsayılan: televizyonun dili ve en) tek oturumda kurulur; tanınmayan parçalar alınmaz, listelenir.
      İmza sertifikasının SHA-256'sı her zaman yazılır; --imza verilirse tutmayan paket kurulmaz (çıkış 107).
      Adı maestro-tv- ile başlayan dosyada --imza verilmezse beklenen imza MAESTRO_TV_APK_IMZA ayarından alınır.
  tv kaldir <cihaz> <paket>               HER ZAMAN onay kartı
  Ortak: --uzerinden A (ajanı seç), --tara, --kaynak AD, --zaman-asimi SN, --json
  Çıkış: 97 cihaz kayıtlı değil · 98 televizyonda izin bekleniyor · 99 eşleşme yok/izin verilmedi
         (ajan televizyonda yetkili değil) · 100 bulunamadı/ADB kapalı · 101 ASCII dışı metin ·
         102 uygulama yok · 103 komut/kurulum başarısız · 104 sistem paketi · 105 "Bununla aç" penceresi
         (bağlantı) · 106 korumalı ekran (görüntü yok) · 107 imza tutmadı (kurulmadı) · 108 paket
         televizyonun işlemcisine uymuyor (kurulmadı) · 110 televizyon kapalı ya da ağda değil (ağ
         taranmadı) · 84 aynı ağda tv ajanı yok ya da seçilen ajan televizyonun ağında değil · 78 tv
         yeteneği yok (parçalı paket/--imza/--diller için ajan güncel olmalı)
`

type tvOrtak struct {
	*ortak
	kaynak    *string
	zaman     *int
	json      *bool
	uzerinden *string
}

func tvBayraklari(ad string, hataCikis io.Writer) (*flag.FlagSet, *tvOrtak) {
	fs := bayrakKumesi("tv "+ad, hataCikis)
	g := &tvOrtak{ortak: ortakBayraklar(fs)}
	g.kaynak = fs.String("kaynak", kaynakVarsayilan(), "istek sahibi (kullanım kaydına yazılır)")
	g.zaman = fs.Int("zaman-asimi", 0, "saniye (0: işleme göre)")
	g.json = fs.Bool("json", false, "sonucu JSON olarak ver")
	g.uzerinden = fs.String("uzerinden", "", "işlemi yapacak ajan (boşsa merkez cihazın ağındaki ajanı seçer)")
	return fs, g
}

// tvKodu, Asama 10 hata kodunu cikis koduna ve kisa Turkce iletiye cevirir.
func tvKodu(b *protokol.Bitti) (int, error) {
	if b.Hata == "" && b.Kod == 0 {
		return 0, nil
	}
	m := map[string]struct {
		kod   int
		ileti string
	}{
		protokol.HataTvYok:             {CikisTvYok, "cihaz kayıtlı değil (maestro-ajan tv liste)"},
		protokol.HataOnayBekleniyor:    {CikisTvOnayBekleniyor, "televizyonda izin bekleniyor: çıkan pencerede 'her zaman izin ver' deyin, sonra yeniden çalıştırın"},
		protokol.HataOnayReddedildi:    {CikisTvEslesmeYok, "televizyon izin vermedi"},
		protokol.HataEslesmeYok:        {CikisTvEslesmeYok, "televizyon ajanın anahtarını tanımıyor (eşleşme yok)"},
		protokol.HataCihazBulunamadi:   {CikisTvBulunamadi, "cihaz ağda bulunamadı (kapalı, ağ değişti ya da ADB hata ayıklama kapalı)"},
		protokol.HataAdbKapali:         {CikisTvBulunamadi, "adreste ADB yanıt vermiyor"},
		protokol.HataCihazUlasilamiyor: {CikisTvUlasilamiyor, "televizyon kapalı ya da ağda değil (ağ taranmadı; açıksa ve adresi değiştiyse --tara)"},
		protokol.HataTLSGerekli:        {CikisDesteklenmiyor, "cihaz kablosuz hata ayıklama (TLS) istiyor; desteklenmiyor"},
		protokol.HataAgDisi:            {CikisOrtakAgYok, "ajan televizyonun ağında değil (ağ taranmadı): televizyonun ağındaki bir ajanı --uzerinden ile seçin ya da kayıtlı cihazda --tara ile ajanın kendi ağında aratın"},
		protokol.HataOrtakAgYok:        {CikisOrtakAgYok, "cihazın ağında çevrimiçi, tv yetenekli ajan yok (başka ağdaki ajanlar yalnız --tara ile arar)"},
		protokol.HataAsciiDisi:         {CikisTvAsciiDisi, "metinde ASCII dışı karakter var; televizyon yalnız ASCII yazar"},
		protokol.HataPaketYok:          {CikisTvPaketYok, "uygulama televizyonda kurulu değil"},
		protokol.HataTvKomut:           {CikisTvKomutHatasi, "televizyondaki komut başarısız"},
		protokol.HataKurulumBasarisiz:  {CikisTvKomutHatasi, "kurulum/kaldırma başarısız"},
		protokol.HataKorunanPaket:      {CikisTvKorunanPaket, "sistem paketi kaldırılmaz"},
		protokol.HataSeciciAcik:        {CikisTvSecici, "televizyon adresin hangi uygulamayla açılacağını soruyor (“Bununla aç”); kumandayla seçin ya da --uygulama verin"},
		protokol.HataKorumaliEkran:     {CikisTvKorumali, "ön plandaki uygulama ekran görüntüsüne izin vermiyor (korumalı içerik)"},
		protokol.HataImzaUyusmuyor:     {CikisTvImza, "imza sertifikası tutmadı ya da okunamadı; kurulmadı"},
		protokol.HataIslemciUyumsuz:    {CikisTvIslemci, "paket bu televizyonun işlemcisi için parça içermiyor; kurulmadı"},
		protokol.HataApkGecersiz:       {CikisKullanim, "APK ya da paket geçersiz (zip değil, çok büyük, adı .apk/.apkm/.xapk/.apks değil ya da parçalı paket denetimden geçmedi)"},
		protokol.HataGecersizArg:       {CikisKullanim, "argüman geçersiz"},
		protokol.HataSinirAsildi:       {CikisSinirAsildi, "sınır aşıldı"},
		protokol.HataGoruntuBuyuk:      {CikisGoruntuBuyuk, "görüntü satır içi sınırdan büyük ve merkezde S3 yok; --en-buyuk küçültün"},
		protokol.HataYetenekYok:        {CikisDesteklenmiyor, "ajan tv yeteneğini bildirmiyor"},
		protokol.HataUyanmadi:          {CikisUyanmadi, "televizyon uyanmadı"},
		protokol.HataMesgul:            {CikisMesgul, "bu televizyonda başka bir işlem sürüyor"},
	}
	if v, var_ := m[b.Hata]; var_ {
		return 0, hataYap(v.kod, "%s", v.ileti)
	}
	return bittiKodu(b)
}

// tvApiHatasi, merkezin akis oncesi hatasini tv baglamina cevirir.
func tvApiHatasi(err error) error {
	var h *hata
	if !errors.As(err, &h) {
		return err
	}
	switch {
	case h.kod == CikisGenel && strings.Contains(h.ileti, "beklenmeyen yanıt verdi (HTTP 404)"):
		return hataYap(CikisDesteklenmiyor, "merkez /yerel/tv ucunu bilmiyor (Aşama 10 öncesi sürüm; merkezi güncelleyin)")
	case h.kod == CikisDesteklenmiyor && strings.Contains(h.ileti, "yeteneği bildirmiyor"):
		return hataYap(CikisDesteklenmiyor, "çevrimiçi, tv yetenekli ajan yok (ajan Aşama 10 sürümünde değil ya da MAESTRO_TV_KAPALI=1)")
	case h.kod == CikisGenel && strings.Contains(h.ileti, protokol.HataOrtakAgYok):
		return hataYap(CikisOrtakAgYok, "bu adresin ağında çevrimiçi, tv yetenekli ajan yok (--uzerinden ile ajan seçin)")
	case h.kod == CikisGenel && strings.Contains(h.ileti, protokol.HataDosyaYok):
		return hataYap(CikisDosyaYok, "APK dosyası bu bilgisayarda (merkezin diskinde) bulunamadı")
	case h.kod == CikisBelirsiz:
		return hataYap(CikisBelirsiz, "%s", strings.Replace(h.ileti, "ajan adı belirsiz", "ad belirsiz", 1))
	}
	return err
}

// tvIstek, /yerel/tv'ye akisli istek yollar; err akisini hataCikis'a yazar.
func (g *tvOrtak) tvIstek(istek protokol.TvIstegi, hataCikis io.Writer) (*protokol.Bitti, *protokol.TvSonuc, error) {
	ist, err := g.istemci()
	if err != nil {
		return nil, nil, err
	}
	istek.Kaynak, istek.ZamanAsimiSn, istek.Uzerinden = *g.kaynak, *g.zaman, *g.uzerinden
	b, err := ist.akisliIslem("/yerel/tv", istek, func(c *protokol.Cikti) { io.WriteString(hataCikis, c.Veri) })
	if err != nil {
		return nil, nil, tvApiHatasi(err)
	}
	s := &protokol.TvSonuc{}
	if len(b.Sonuc) > 0 {
		_ = json.Unmarshal(b.Sonuc, s)
	}
	return b, s, nil
}

func tvKomut(arg []string, cikis, hataCikis io.Writer) (int, error) {
	if len(arg) == 0 || arg[0] == "-h" || arg[0] == "--help" || arg[0] == "yardim" {
		fmt.Fprint(cikis, tvKullanim)
		return 0, nil
	}
	alt, kalan := arg[0], arg[1:]
	switch alt {
	case "bul":
		return tvBul(kalan, cikis, hataCikis)
	case "ekle":
		return tvEkle(kalan, cikis, hataCikis)
	case "liste":
		return 0, tvListe(kalan, cikis, hataCikis)
	case "sil":
		return 0, tvSil(kalan, cikis, hataCikis)
	case "ekran":
		return tvEkran(kalan, cikis, hataCikis)
	case protokol.TvDurum, protokol.TvTus, protokol.TvAc, protokol.TvKapat, protokol.TvUygulamalar, protokol.TvBaglanti,
		protokol.TvYaz, protokol.TvSes, protokol.TvUyut, protokol.TvUyandir, protokol.TvKur, protokol.TvKaldir:
		return tvIslem(alt, kalan, cikis, hataCikis)
	}
	return 0, hataYap(CikisKullanim, "bilinmeyen tv komutu: %s (maestro-ajan tv yardim)", alt)
}

func tvBul(arg []string, cikis, hataCikis io.Writer) (int, error) {
	fs, g := tvBayraklari("bul", hataCikis)
	sure := fs.Duration("sure", 0, "keşif süresi (0: 3s, en çok 10s)")
	if err := girdiAyristir(fs, arg); err != nil {
		return 0, err
	}
	if fs.NArg() != 0 {
		return 0, hataYap(CikisKullanim, "kullanım: tv bul [--uzerinden A] [--sure 3s]")
	}
	if *sure < 0 || *sure > 10*time.Second {
		return 0, hataYap(CikisKullanim, "--sure 0-10s olmalı")
	}
	b, s, err := g.tvIstek(protokol.TvIstegi{Islem: protokol.TvBul, Arg: protokol.TvArg{SureMs: int(sure.Milliseconds())}}, hataCikis)
	if err != nil {
		return 0, err
	}
	if *g.json {
		jsonCikti(cikis, s)
		return tvKodu(b)
	}
	if s.Uzerinden != "" {
		tvBulunanlarYaz(cikis, s.UzerindenAd, s.Aglar, s.Bulunanlar)
		for _, d := range s.Diger {
			fmt.Fprintln(cikis)
			tvBulunanlarYaz(cikis, d.AjanAd, d.Aglar, d.Bulunanlar)
		}
	}
	for _, h := range s.Hatalar {
		fmt.Fprintf(hataCikis, "maestro-ajan: %s keşif yapamadı: %s\n", h.AjanAd, h.Hata)
	}
	if s.Not != "" {
		fmt.Fprintln(cikis, "Not: "+s.Not)
	}
	return tvKodu(b)
}

var tvAdbMetni = map[string]string{
	protokol.TvAdbYetkili: "eşleşmiş", protokol.TvAdbEslesmemis: "açık, eşleşmemiş (ekle: televizyonda onay)", protokol.TvAdbKapali: "kapalı",
	protokol.TvAdbTLS: "TLS istiyor", protokol.TvAdbBilinmiyor: "açık (anlaşılamadı)",
}

func tvBulunanlarYaz(w io.Writer, ajan string, aglar []string, l []protokol.TvBulunan) {
	fmt.Fprintf(w, "%s üzerinden (%s):\n", ajan, strings.Join(aglar, ", "))
	if len(l) == 0 {
		fmt.Fprintln(w, "  Cihaz bulunamadı (televizyon kapalı, başka ağda ya da ADB hata ayıklama kapalı olabilir).")
		return
	}
	tw := tabwriter.NewWriter(w, 0, 4, 2, ' ', 0)
	fmt.Fprintln(tw, "  ADRES\tADB\tAD\tMODEL\tSERİ\tMAC\tKAYITLI\tKAYNAK")
	eslesmemis := ""
	for _, x := range l {
		adres := x.Adres
		if x.Port != 0 && x.Port != protokol.TvVarsayilanPort {
			adres += ":" + strconv.Itoa(x.Port)
		}
		model := strings.TrimSpace(strings.TrimSpace(x.Uretici + " " + x.Model))
		fmt.Fprintf(tw, "  %s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n", adres, tvAdbMetni[x.Adb], tire(x.Ad), tire(model), tire(x.Seri), tire(x.Mac), tire(x.Kayitli), strings.Join(x.Kaynaklar, ","))
		if x.Adb == protokol.TvAdbEslesmemis && x.Kayitli == "" && eslesmemis == "" {
			eslesmemis = adres
		}
	}
	tw.Flush()
	if eslesmemis != "" {
		fmt.Fprintf(w, "  Eklemek için: maestro-ajan tv ekle %s --ad \"Salon TV\" (televizyonda izin istenir)\n", eslesmemis)
	}
}

func tire(s string) string {
	if strings.TrimSpace(s) == "" {
		return "-"
	}
	return s
}

func tvEkle(arg []string, cikis, hataCikis io.Writer) (int, error) {
	fs, g := tvBayraklari("ekle", hataCikis)
	ad := fs.String("ad", "", "kayıt adı (boşsa televizyonun kendi adı)")
	bekle := fs.Int("bekle", protokol.TvVarsayilanOnay, "televizyonda izin için bekleme (sn, en çok 120)")
	if err := girdiAyristir(fs, arg); err != nil {
		return 0, err
	}
	if fs.NArg() != 1 {
		return 0, hataYap(CikisKullanim, "kullanım: tv ekle <adres[:port]> [--ad AD] | tv ekle <cihaz> --uzerinden A")
	}
	if *bekle < 1 || *bekle > protokol.TvEnCokOnayBekle {
		return 0, hataYap(CikisKullanim, "--bekle 1-%d sn olmalı", protokol.TvEnCokOnayBekle)
	}
	istek := protokol.TvIstegi{Islem: protokol.TvEkle, Adres: fs.Arg(0), Ad: *ad, Arg: protokol.TvArg{OnayBekleSn: *bekle}}
	yetkilendir := !tvAdresGibi(fs.Arg(0))
	if yetkilendir {
		// Kayitli cihaz: o cihaza (son adresinde) ajani yetkilendirir.
		if strings.TrimSpace(*g.uzerinden) == "" {
			return 0, hataYap(CikisKullanim, "kayıtlı cihaza ajan yetkilendirmek için --uzerinden gerekir: tv ekle %q --uzerinden <ajan> (adresle eklemek için IPv4 verin)", fs.Arg(0))
		}
		if *ad != "" {
			return 0, hataYap(CikisKullanim, "--ad yalnız adresle eklemede (kayıtlı cihazın adı değişmez)")
		}
		istek.Adres, istek.Cihaz = "", fs.Arg(0)
	}
	b, s, err := g.tvIstek(istek, hataCikis)
	if err != nil {
		return 0, err
	}
	if *g.json {
		jsonCikti(cikis, s)
		return tvKodu(b)
	}
	if b.Hata == protokol.HataOnayBekleniyor || b.Hata == protokol.HataOnayReddedildi {
		fmt.Fprintln(cikis, "Televizyonda izin gerekli:")
		fmt.Fprintln(cikis, "  1. Televizyonu açın; ekranda \"USB hata ayıklamaya izin verilsin mi?\" penceresi çıkar.")
		fmt.Fprintln(cikis, "  2. \"Bu bilgisayardan her zaman izin ver\" kutusunu işaretleyip TAMAM'a basın.")
		if s.ParmakIzi != "" {
			fmt.Fprintf(cikis, "  3. Penceredeki parmak izi şu olmalı: %s\n", s.ParmakIzi)
		}
		if yetkilendir {
			fmt.Fprintf(cikis, "  Sonra yeniden: maestro-ajan tv ekle %q --uzerinden %q\n", fs.Arg(0), *g.uzerinden)
		} else {
			fmt.Fprintf(cikis, "  Sonra yeniden: maestro-ajan tv ekle %s\n", fs.Arg(0))
		}
	}
	if b.Hata == "" && s.Kayit != nil {
		k := s.Kayit
		if yetkilendir {
			fmt.Fprintf(cikis, "Yetkilendirildi: %s artık %s (%s) televizyonuna bağlanabilir\n", s.UzerindenAd, k.Ad, k.ID)
		} else {
			fmt.Fprintf(cikis, "Eklendi: %s (%s)\n", k.Ad, k.ID)
		}
		fmt.Fprintf(cikis, "  %s · %s · seri %s · %s:%d · %s üzerinden\n", tire(strings.TrimSpace(k.Uretici+" "+k.Model)), tire(k.Surum), k.Seri, k.SonAdres, k.Port, s.UzerindenAd)
		fmt.Fprintf(cikis, "  Yetkili ajanlar: %s\n", tire(tvYetkiliAdlari(k.YetkiliAjanlar, false)))
	}
	return tvKodu(b)
}

// tvAdresGibi, ifadenin IPv4 ya da IPv4:port oldugunu soyler (degilse kayitli
// cihazin adi, kimligi ya da seri no'su sayilir).
func tvAdresGibi(s string) bool {
	s = strings.TrimSpace(s)
	host := s
	if h, _, err := net.SplitHostPort(s); err == nil {
		host = h
	}
	return net.ParseIP(host).To4() != nil
}

// tvYetkiliAdlari, yetkili ajanlari "Ana PC, SENSEI (çevrimdışı)" biciminde
// yazar (durum yalniz merkez bildirdiyse: GET /yerel/tv/cihazlar).
func tvYetkiliAdlari(l []protokol.TvYetkiliAjan, durum bool) string {
	var adlar []string
	for _, y := range l {
		ad := y.Ad
		if ad == "" {
			ad = y.Ajan
		}
		if durum && !y.Cevrimici {
			ad += " (çevrimdışı)"
		}
		adlar = append(adlar, ad)
	}
	return strings.Join(adlar, ", ")
}

func tvListe(arg []string, cikis, hataCikis io.Writer) error {
	fs, g := tvBayraklari("liste", hataCikis)
	if err := girdiAyristir(fs, arg); err != nil {
		return err
	}
	ist, err := g.istemci()
	if err != nil {
		return err
	}
	y, err := ist.istek(context.Background(), http.MethodGet, "/yerel/tv/cihazlar", nil)
	if err != nil {
		return tvApiHatasi(err)
	}
	var l []protokol.TvCihazi
	if err := jsonOku(y, &l); err != nil {
		return err
	}
	if *g.json {
		jsonCikti(cikis, l)
		return nil
	}
	if len(l) == 0 {
		fmt.Fprintln(cikis, "Kayıtlı televizyon yok. Bulmak için: maestro-ajan tv bul")
		return nil
	}
	tw := tabwriter.NewWriter(cikis, 0, 4, 2, ' ', 0)
	fmt.Fprintln(tw, "AD\tKİMLİK\tTÜR\tMODEL\tSÜRÜM\tSON ADRES\tAĞ\tSON AJAN\tSON GÖRÜLME\tULAŞILIR\tYETKİLİ AJANLAR")
	for _, c := range l {
		son := "-"
		if !c.SonGorulme.IsZero() {
			son = c.SonGorulme.Local().Format("2006-01-02 15:04")
		}
		u := "hayır"
		if c.Ulasilabilir {
			u = "evet"
		}
		fmt.Fprintf(tw, "%s\t%s\t%s\t%s\t%s\t%s:%d\t%s\t%s\t%s\t%s\t%s\n", c.Ad, c.ID, c.Tur, tire(strings.TrimSpace(c.Uretici+" "+c.Model)), tire(c.Surum), c.SonAdres, c.Port, tire(c.SonAg), tire(c.SonAjanAd), son, u, tire(tvYetkiliAdlari(c.YetkiliAjanlar, true)))
	}
	return tw.Flush()
}

func tvSil(arg []string, cikis, hataCikis io.Writer) error {
	fs, g := tvBayraklari("sil", hataCikis)
	if err := girdiAyristir(fs, arg); err != nil {
		return err
	}
	if fs.NArg() != 1 {
		return hataYap(CikisKullanim, "kullanım: tv sil <cihaz>")
	}
	ist, err := g.istemci()
	if err != nil {
		return err
	}
	y, err := ist.istek(context.Background(), http.MethodDelete, "/yerel/tv/cihaz/"+url.PathEscape(fs.Arg(0)), nil)
	if err != nil {
		return tvApiHatasi(err)
	}
	var ty protokol.TamamYaniti
	if err := jsonOku(y, &ty); err != nil {
		return err
	}
	fmt.Fprintf(cikis, "Kayıttan silindi: %s (%s). Televizyondaki ADB yetkisi kalır; kaldırmak için televizyonda Geliştirici seçenekleri → USB hata ayıklama yetkilerini iptal et.\n", ty.Ad, ty.ID)
	return nil
}

// tvIslem, kayitli cihaza kimlikli islem (ekran haric).
func tvIslem(islem string, arg []string, cikis, hataCikis io.Writer) (int, error) {
	fs, g := tvBayraklari(islem, hataCikis)
	tekrar := fs.Int("tekrar", 0, "tuş dizisini tekrarla (1-10)")
	liste := fs.Bool("liste", false, "tuş adlarını listele")
	hepsi := fs.Bool("hepsi", false, "sistem uygulamaları da")
	uygulama := fs.String("uygulama", "", "baglanti: adresi bu uygulamayla aç (takma ad ya da paket; \"yok\": makine adına göre seçme)")
	imza := fs.String("imza", "", "kur: beklenen imza sertifikasının SHA-256'sı (64 hex; iki nokta olabilir); tutmazsa kurulmaz")
	diller := fs.String("diller", "", "kur (parçalı paket): alınacak dil parçaları, virgülle (tr,en,de) ya da hepsi; boşsa televizyonun dili ve en")
	tara := fs.Bool("tara", false, "kayıtlı adreste bulunamazsa ajanın ağını tara (adres değiştiyse; yavaş)")
	if err := girdiAyristir(fs, arg); err != nil {
		return 0, err
	}
	if islem == protokol.TvTus && *liste {
		tvTusListesi(cikis)
		return 0, nil
	}
	if *uygulama != "" && islem != protokol.TvBaglanti {
		return 0, hataYap(CikisKullanim, "--uygulama yalnız tv baglanti için")
	}
	if (*imza != "" || *diller != "") && islem != protokol.TvKur {
		return 0, hataYap(CikisKullanim, "--imza ve --diller yalnız tv kur için")
	}
	if fs.NArg() < 1 {
		return 0, hataYap(CikisKullanim, "kullanım: tv %s <cihaz> ... (maestro-ajan tv yardim)", islem)
	}
	istek := protokol.TvIstegi{Islem: islem, Cihaz: fs.Arg(0)}
	a := &istek.Arg
	a.Tara = *tara
	kalan := fs.Args()[1:]
	gerek := func(n int, kullanim string) error {
		if len(kalan) != n {
			return hataYap(CikisKullanim, "kullanım: tv %s <cihaz> %s", islem, kullanim)
		}
		return nil
	}
	switch islem {
	case protokol.TvTus:
		if len(kalan) == 0 {
			return 0, hataYap(CikisKullanim, "kullanım: tv tus <cihaz> <tuş> [tuş...] (tv tus --liste)")
		}
		for _, t := range kalan {
			a.Tuslar = append(a.Tuslar, strings.Split(t, "+")...)
		}
		a.Tekrar = *tekrar
	case protokol.TvAc, protokol.TvKapat, protokol.TvKaldir:
		if err := gerek(1, "<paket | takma ad>"); err != nil {
			return 0, err
		}
		a.Paket = kalan[0]
	case protokol.TvUygulamalar:
		a.Hepsi = *hepsi
	case protokol.TvBaglanti:
		if err := gerek(1, "<http/https adresi> [--uygulama <takma ad | paket | yok>]"); err != nil {
			return 0, err
		}
		a.Baglanti, a.Uygulama = kalan[0], *uygulama
	case protokol.TvYaz:
		if err := gerek(1, "-- <metin | ->"); err != nil {
			return 0, err
		}
		metin := kalan[0]
		if metin == "-" {
			ham, err := io.ReadAll(io.LimitReader(os.Stdin, 64<<10))
			if err != nil {
				return 0, hataYap(CikisGenel, "standart girdi okunamadı: %v", err)
			}
			metin = strings.TrimRight(string(ham), "\r\n")
		}
		a.Metin = metin
	case protokol.TvSes:
		if len(kalan) < 1 || len(kalan) > 2 {
			return 0, hataYap(CikisKullanim, "kullanım: tv ses <cihaz> ac [N] | kis [N] | sessiz | ayarla <0-100> | durum")
		}
		a.Ses = kalan[0]
		if len(kalan) == 2 {
			n, err := strconv.Atoi(kalan[1])
			if err != nil {
				return 0, hataYap(CikisKullanim, "ses değeri tamsayı olmalı: %q", kalan[1])
			}
			a.Deger = &n
		}
	case protokol.TvKur:
		if err := gerek(1, "<APK | .apkm | .xapk | .apks> [--imza SHA256] [--diller tr,en | hepsi]"); err != nil {
			return 0, err
		}
		y, err := filepath.Abs(kalan[0])
		if err != nil {
			return 0, hataYap(CikisKullanim, "yol çözülemedi: %v", err)
		}
		istek.YerelYol = y
		if *imza != "" {
			v, ok := protokol.TvImzaDuzle(*imza)
			if !ok {
				return 0, hataYap(CikisKullanim, "--imza SHA-256 olmalı (64 hex; örnek 1473f8f5…81d ya da 14:73:F8:…)")
			}
			a.Imza = v
		} else if v, err := tvAyarImzasi(y); err != nil {
			return 0, err
		} else if v != "" {
			a.Imza = v
			fmt.Fprintf(hataCikis, "beklenen imza ayardan: %s…\n", v[:16])
		}
		if *diller != "" {
			d, ok := protokol.TvDilleriDuzle(strings.Split(*diller, ","))
			if !ok || len(d) == 0 {
				return 0, hataYap(CikisKullanim, "--diller 2-3 harfli dil kodları olmalı (virgülle, en çok %d: tr,en,de) ya da %s", protokol.TvEnCokDil, protokol.TvDillerHepsi)
			}
			a.Diller = d
		}
	default:
		if err := gerek(0, ""); err != nil {
			return 0, err
		}
	}
	b, s, err := g.tvIstek(istek, hataCikis)
	if err != nil {
		return 0, err
	}
	tvOynatmaSuz(s.Durum)
	if *g.json {
		jsonCikti(cikis, s)
		return tvKodu(b)
	}
	if b.Hata == "" && b.Kod == 0 {
		tvSonucYaz(cikis, islem, s)
	}
	return tvKodu(b)
}

// tvApkOneki, kendi televizyon uygulamamizin yayin dosyasinin adinin basidir;
// tvImzaAyari, onun imza sertifikasinin beklenen SHA-256'sidir.
const (
	tvApkOneki  = "maestro-tv-"
	tvImzaAyari = "MAESTRO_TV_APK_IMZA"
)

// tvAyarImzasi, kendi televizyon uygulamamiz icin ayardaki beklenen imzayi
// dondurur; baska dosyada ya da ayar bosken bos doner. Android imza
// surekliligini yalniz guncellemede korur, ilk kurulumda bu denetim korur.
// Ayar okunamiyor ya da gecersizse kurulum durur (denetimsiz surmez).
func tvAyarImzasi(yol string) (string, error) {
	if !strings.HasPrefix(strings.ToLower(filepath.Base(yol)), tvApkOneki) {
		return "", nil
	}
	ham, err := ayarOku(tvImzaAyari)
	if err != nil {
		return "", hataYap(CikisGenel, "%s okunamadı (%v); beklenen imzayı --imza ile verin", tvImzaAyari, err)
	}
	if ham == "" {
		return "", nil
	}
	v, ok := protokol.TvImzaDuzle(ham)
	if !ok {
		return "", hataYap(CikisGenel, "%s tek bir SHA-256 özeti olmalı (64 hex); beklenen imzayı --imza ile verin", tvImzaAyari)
	}
	return v, nil
}

// tvOynatmaSuz, gosterilmeye deger olmayan oynatma bilgisini (eski ajanin
// sectigi durdurulmus ya da on planda olmayan duraklatilmis oturum) siler:
// metinde de JSON'da da yalniz anlamli oturum kalir (protokol.TvOynatmaAnlamli).
func tvOynatmaSuz(d *protokol.TvDurumu) {
	if d != nil && d.Oynatma != nil && !protokol.TvOynatmaAnlamli(d.Oynatma.DurumKodu, d.Oynatma.Paket, d.OnPlan) {
		d.Oynatma = nil
	}
}

func tvTusListesi(w io.Writer) {
	type tus struct {
		ad  string
		kod int
	}
	var l []tus
	for ad, kod := range tvTuslari() {
		l = append(l, tus{ad, kod})
	}
	sort.Slice(l, func(i, j int) bool { return l[i].ad < l[j].ad })
	fmt.Fprintln(w, "Tuşlar (birden çok: tv tus salon yukari yukari tamam; '+' ile de: yukari+tamam):")
	for _, t := range l {
		fmt.Fprintf(w, "  %-16s KEYCODE %d\n", t.ad, t.kod)
	}
}

// tvTuslari, ajan/tv tablosunun kopyasidir (komut ajan paketine bagli
// degildir; ajan yine kendi tablosuyla dogrular).
func tvTuslari() map[string]int {
	return map[string]int{
		"yukari": 19, "asagi": 20, "sol": 21, "sag": 22, "tamam": 23, "geri": 4, "ana_ekran": 3, "menu": 82,
		"oynat_duraklat": 85, "oynat": 126, "duraklat": 127, "durdur": 86, "ileri_sar": 90, "geri_sar": 89,
		"sonraki": 87, "onceki": 88, "ses_ac": 24, "ses_kis": 25, "sessiz": 164, "uyut": 223, "uyandir": 224,
		"guc": 26, "ara": 84, "ayarlar": 176, "enter": 66, "sil": 67, "bosluk": 62, "tab": 61,
		"kanal_yukari": 166, "kanal_asagi": 167, "giris": 178, "bilgi": 165,
	}
}

func tvSesMetni(s *protokol.TvSesDurumu) string {
	if s == nil {
		return "bilinmiyor"
	}
	return fmt.Sprintf("%d/%d (%%%d)", s.Seviye, s.EnCok, s.Yuzde)
}

var tvGucMetni = map[string]string{protokol.TvGucUyanik: "uyanık", protokol.TvGucUykuda: "uykuda", protokol.TvGucUyukluyor: "ekran koruyucu / uyukluyor", protokol.TvGucBilinmiyor: "bilinmiyor"}

var tvOynatmaAdi = map[string]string{
	protokol.TvOynatmaDurdu: "durdu", protokol.TvOynatmaDuraklatildi: "duraklatıldı", protokol.TvOynatmaOynuyor: "oynuyor",
	protokol.TvOynatmaIleriSariyor: "ileri sarıyor", protokol.TvOynatmaGeriSariyor: "geri sarıyor", protokol.TvOynatmaArabellek: "arabelleğe alıyor",
	protokol.TvOynatmaHata: "oynatma hatası", protokol.TvOynatmaBaglaniyor: "bağlanıyor", protokol.TvOynatmaAtliyor: "atlıyor",
}

// tvOnPlanMetni, on plandaki uygulamanin kisa metnidir ("Bununla ac" penceresi dahil).
func tvOnPlanMetni(d *protokol.TvDurumu) string {
	if d.Secici {
		return "“Bununla aç” penceresi (televizyon uygulama seçimi bekliyor)"
	}
	return tire(d.OnPlan)
}

// tvKonumMetni, milisaniyeyi "17:16" ya da "1:02:03" bicimine cevirir (bilinmiyorsa "").
func tvKonumMetni(ms int64) string {
	if ms < 0 {
		return ""
	}
	sn := ms / 1000
	if sn >= 3600 {
		return fmt.Sprintf("%d:%02d:%02d", sn/3600, sn%3600/60, sn%60)
	}
	return fmt.Sprintf("%d:%02d", sn/60, sn%60)
}

// tvOynatmaMetni, "oynuyor 17:16 (com.amazon.firebat)" bicimidir (oturum yoksa "").
func tvOynatmaMetni(o *protokol.TvOynatma) string {
	if o == nil {
		return ""
	}
	ad := tvOynatmaAdi[o.Durum]
	if ad == "" {
		ad = fmt.Sprintf("oynatma durumu %d", o.DurumKodu)
	}
	if k := tvKonumMetni(o.KonumMs); k != "" {
		ad += " " + k
	}
	return fmt.Sprintf("%s (%s)", ad, o.Paket)
}

func tvSonucYaz(w io.Writer, islem string, s *protokol.TvSonuc) {
	ad := ""
	if s.Kayit != nil {
		ad = s.Kayit.Ad
	}
	switch islem {
	case protokol.TvDurum:
		if s.Durum != nil {
			tvOynatmaSuz(s.Durum)
			oynatma := ""
			if o := tvOynatmaMetni(s.Durum.Oynatma); o != "" {
				oynatma = " · " + o
			}
			fmt.Fprintf(w, "%s: %s · ön planda %s · ses %s%s\n", ad, tvGucMetni[s.Durum.Guc], tvOnPlanMetni(s.Durum), tvSesMetni(s.Durum.Ses), oynatma)
		}
		if c := s.Cihaz; c != nil {
			fmt.Fprintf(w, "  %s · %s · %s:%d · %s üzerinden\n", tire(strings.TrimSpace(c.Uretici+" "+c.Model)), tire(c.FireOS), c.Adres, c.Port, s.UzerindenAd)
		}
	case protokol.TvTus:
		fmt.Fprintf(w, "%s: gönderildi: %s\n", ad, strings.Join(s.Tuslar, ", "))
	case protokol.TvAc:
		fmt.Fprintf(w, "%s: açıldı: %s\n", ad, s.Paket)
	case protokol.TvKapat:
		fmt.Fprintf(w, "%s: durduruldu: %s\n", ad, s.Paket)
	case protokol.TvUygulamalar:
		for _, p := range s.Uygulamalar {
			fmt.Fprintln(w, p)
		}
	case protokol.TvBaglanti:
		switch {
		case s.Paket != "":
			fmt.Fprintf(w, "%s: adres açıldı: %s\n", ad, s.Paket)
		case s.OnPlan != "":
			fmt.Fprintf(w, "%s: adres açıldı (uygulama belirtilmeden; ön planda %s)\n", ad, s.OnPlan)
		default:
			fmt.Fprintf(w, "%s: adres açıldı\n", ad)
		}
	case protokol.TvYaz:
		// Televizyon komutu kabul etse de odak metin alaninda degilse metin
		// kaybolur: "yazildi" denmez.
		klavye := ""
		if s.KlavyeAcik != nil {
			klavye = " · ekran klavyesi kapalıydı (Fire TV aramasının harf ızgarasında olağan)"
			if *s.KlavyeAcik {
				klavye = " · ekran klavyesi açıktı"
			}
		}
		fmt.Fprintf(w, "%s: %d karakter gönderildi (ekranda göründüğünü tv ekran ile doğrulayın)%s\n", ad, s.Karakter, klavye)
	case protokol.TvSes:
		fmt.Fprintf(w, "%s: ses %s\n", ad, tvSesMetni(s.Ses))
	case protokol.TvUyut:
		fmt.Fprintf(w, "%s: uyku tuşu gönderildi\n", ad)
	case protokol.TvUyandir:
		ek := ""
		if s.Wol {
			ek = " (önce Wake-on-LAN gönderildi)"
		}
		fmt.Fprintf(w, "%s: uyandırıldı%s\n", ad, ek)
	case protokol.TvKur:
		fiil, p := "kuruldu", s.Paket
		if s.Guncellendi && p != "" {
			fiil = "güncellendi"
		}
		if p == "" {
			p = "(paket adı: güncelleme ya da bilinmiyor)"
		}
		fmt.Fprintf(w, "%s: %s: %s · %s\n", ad, fiil, p, s.Cikti)
		if len(s.Parcalar) > 0 {
			fmt.Fprintf(w, "  parçalar (%d): %s\n", len(s.Parcalar), strings.Join(s.Parcalar, ", "))
		}
		if len(s.Atlanan) > 0 {
			fmt.Fprintf(w, "  alınmayan (tanınmayan) parçalar: %s\n", strings.Join(s.Atlanan, ", "))
		}
		switch {
		case s.Imza != "":
			fmt.Fprintf(w, "  imza sertifikası (SHA-256): %s\n", s.Imza)
		case s.ImzaOkunamadi != "":
			fmt.Fprintf(w, "  imza sertifikası: okunamadı (%s)\n", s.ImzaOkunamadi)
		}
	case protokol.TvKaldir:
		fmt.Fprintf(w, "%s: kaldırıldı: %s\n", ad, s.Paket)
	}
	if s.Cihaz != nil && s.Cihaz.AdresDegisti {
		fmt.Fprintf(w, "Not: cihaz yeni adreste bulundu (%s:%d); kayıt güncellendi.\n", s.Cihaz.Adres, s.Cihaz.Port)
	}
	if s.Not != "" {
		fmt.Fprintln(w, "Not: "+s.Not)
	}
}

func tvEkran(arg []string, cikis, hataCikis io.Writer) (int, error) {
	fs, g := tvBayraklari("ekran", hataCikis)
	pngB := fs.Bool("png", false, "JPEG yerine PNG")
	enBuyuk := fs.Int("en-buyuk", 0, "uzun kenar en çok bu kadar piksel (0: 1920)")
	kalite := fs.Int("kalite", 0, "JPEG kalitesi 1-100 (0: 85)")
	cikti := fs.String("o", "", "çıktı dosyası ya da klasörü (/ ile biten; boşsa bu klasör)")
	ustune := fs.Bool("ustune-yaz", false, "aynı adlı dosyanın üzerine yaz")
	tara := fs.Bool("tara", false, "kayıtlı adreste bulunamazsa ajanın ağını tara (adres değiştiyse; yavaş)")
	if err := girdiAyristir(fs, arg); err != nil {
		return 0, err
	}
	if fs.NArg() != 1 {
		return 0, hataYap(CikisKullanim, "kullanım: tv ekran <cihaz> [-o DOSYA|KLASÖR/]")
	}
	istek := protokol.TvIstegi{Islem: protokol.TvEkran, Cihaz: fs.Arg(0), UstuneYaz: *ustune, Arg: protokol.TvArg{EnBuyuk: *enBuyuk, Kalite: *kalite, Tara: *tara}}
	if *pngB {
		istek.Arg.Bicim = protokol.BicimPNG
		if *kalite != 0 {
			return 0, hataYap(CikisKullanim, "--kalite yalnız JPEG için")
		}
	}
	hedef := *cikti
	if hedef == "" {
		hedef = "." + string(filepath.Separator)
	}
	ayiracla := strings.HasSuffix(hedef, "/") || strings.HasSuffix(hedef, string(filepath.Separator))
	mutlak, err := filepath.Abs(hedef)
	if err != nil {
		return 0, hataYap(CikisKullanim, "yol çözülemedi: %v", err)
	}
	if ayiracla {
		mutlak += string(filepath.Separator)
	}
	istek.Yol = mutlak
	b, s, err := g.tvIstek(istek, hataCikis)
	if err != nil {
		return 0, err
	}
	if b.Hata == "" && b.Kod == 0 && s.Ekran != nil && s.Ekran.Yol == "" && s.Ekran.SatirIci && s.Ekran.Veri != "" {
		// Merkez yolu yazmadiysa (beklenmez) veriyi bu komut yazar.
		veri, err := base64.StdEncoding.DecodeString(s.Ekran.Veri)
		if err != nil || ozetHex(veri) != s.Ekran.Sha256 {
			return 0, hataYap(CikisGorevHatasi, "görüntünün özeti tutmadı")
		}
		dizin, dosya := filepath.Dir(mutlak), filepath.Base(mutlak)
		if ayiracla {
			dizin, dosya = filepath.Clean(mutlak), "tv-ekran-"+time.Now().Format("20060102-150405")+map[bool]string{true: ".png", false: ".jpg"}[s.Ekran.Bicim == protokol.BicimPNG]
		}
		if !*ustune {
			dosya = aktarim.BosAdBul(dizin, dosya, func(y string) bool { _, err := os.Stat(y); return err == nil })
		}
		s.Ekran.Yol = filepath.Join(dizin, dosya)
		if err := os.WriteFile(s.Ekran.Yol, veri, 0o600); err != nil {
			return 0, hataYap(CikisGorevHatasi, "görüntü yazılamadı: %v", err)
		}
	}
	if s.Ekran != nil {
		s.Ekran.Veri = ""
	}
	kodu := func() (int, error) {
		if b.Hata == protokol.HataKorumaliEkran && s.OnPlan != "" {
			return 0, hataYap(CikisTvKorumali, "ön plandaki uygulama (%s) ekran görüntüsüne izin vermiyor (korumalı içerik)", s.OnPlan)
		}
		return tvKodu(b)
	}
	if *g.json {
		jsonCikti(cikis, s)
		return kodu()
	}
	if b.Hata == "" && b.Kod == 0 && s.Ekran != nil {
		ad := ""
		if s.Kayit != nil {
			ad = s.Kayit.Ad
		}
		fmt.Fprintf(cikis, "Ekran görüntüsü (%s): %s\n", ad, s.Ekran.Yol)
		fmt.Fprintf(cikis, "  %dx%d %s, %s (televizyonun ekranı %dx%d; DRM'li içerik siyah görünür)\n", s.Ekran.Genislik, s.Ekran.Yukseklik, strings.ToUpper(s.Ekran.Bicim),
			aktarim.BoyutYaz(s.Ekran.Boyut), s.Ekran.Bolge.Genislik, s.Ekran.Bolge.Yukseklik)
	}
	return kodu()
}
