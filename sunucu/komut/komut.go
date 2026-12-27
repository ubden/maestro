// Paket komut, merkezin yerel API'siyle konusan komut satiri aracidir
// (maestro-ajan). Maestro ve panel merkezle bunun uzerinden konusur.
package komut

import (
	"bufio"
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"io"
	"net"
	"net/http"
	"net/url"
	"os"
	"os/signal"
	"strings"
	"text/tabwriter"
	"time"

	"github.com/ubden/maestro/protokol"
	"github.com/ubden/maestro/sunucu/merkez"
	"github.com/ubden/maestro/surum"
)

// Cikis kodlari. calistir, gorevin kendi cikis kodunu dondurur; merkez ya da
// gorev tarafindaki hatalar 70 ve ustudur.
const (
	CikisTamam          = 0
	CikisKullanim       = 64
	CikisGenel          = 70 // beklenmeyen hata
	CikisMerkezYok      = 71 // merkeze ulasilamadi
	CikisAjanYok        = 72
	CikisBelirsiz       = 73
	CikisCevrimdisi     = 74
	CikisYetki          = 75 // yerel anahtar okunamadi ya da reddedildi
	CikisZamanAsimi     = 76
	CikisIptal          = 77
	CikisDesteklenmiyor = 78
	CikisMesgul         = 79
	CikisGorevHatasi    = 80  // gorev baska bir hata koduyla bitti
	CikisCokAday        = 81  // desene birden cok dosya uydu; aktarim yapilmadi
	CikisDosyaYok       = 82  // dosya ya da S3 nesnesi bulunamadi
	CikisS3Yok          = 83  // merkezde S3 ayari yok
	CikisOrtakAgYok     = 84  // hedefle ayni agda cevrimici ajan yok
	CikisUyanmadi       = 85  // hedef bekleme suresinde cevrimici olmadi
	CikisOturumYok      = 86  // servis kipindeki ajanda kullanici oturumu (parca) yok
	CikisOgretmeKapali  = 120 // ajanin gostererek ogretme izni kapali
	CikisAracYok        = 121 // ajanda playwright-cli ya da Chrome'da Playwright Extension yok
	CikisKayitDurumu    = 122 // kayit zaten suruyor ya da surmekte kayit yok
	CikisBetikHatasi    = 123 // tekrar betigi hatayla bitti
	CikisBaglanamadi    = 124 // tarayiciya baglanilamadi (eklenti onayi verilmedi)
	CikisAyaktaDegil    = 1   // yokla: hedef yanit vermedi
)

const varsayilanMerkez = "http://127.0.0.1:8085"

const kullanim = `Kullanım: maestro-ajan <komut> [seçenekler]

Komutlar:
  liste [--json] [--ayrinti]             Ajanları listeler (--ayrinti: izinler, ağlar ve uyanma tanılaması)
  bilgi <ajan> [--json]                  Ajanın ağlarını ve uyanma tanılamasını gösterir
  kod [--ad AD]                          Tek kullanımlık eşleştirme kodu üretir
  calistir [--ajan A] [--kabuk powershell|cmd|sh] [--dizin D]
           [--oturum K] [--sistem] [--zaman-asimi SN] [--gizli AD,...] -- <komut>
                                         Ajanda komut çalıştırır (servis kipinde kullanıcı oturumunda;
                                         --sistem: servisin kendisinde, SYSTEM olarak;
                                         --gizli: parola komuta yazılmaz, bu ortam değişkeniyle gider)
  claude [--ajan A] [--dizin D] [--model M] [--devam OTURUM] [--izin-modu M]
         [--ek-arg X]... [--zaman-asimi SN] -- <istem | ->
                                         Ajanda Claude Code'u başsız çalıştırır ("-": istem standart girdiden)
  dosya al --ajan A <yol | desen>        Ajandaki dosyayı S3'e yükler, başvuruyu yazar
                                         (desen masaüstü, belgeler, indirilenler altında aranır)
  dosya gonder --ajan A <başvuru | yerel yol> [--hedef masaustu|belgeler|indirilenler|YOL]
               [--ac] [--ustune-yaz]     Ajana dosya indirtir (yerel yol önce S3'e yüklenir)
  dosya aktar --kaynak X --hedef Y <yol | desen> [--hedef-yol YOL] [--ac] [--ustune-yaz]
                                         X yükler, Y indirir, nesne silinir
  dosya indir-pi <başvuru> <yerel yol> [--ustune-yaz]
                                         Nesneyi merkezin diskine indirir
  dosya temizle                          24 saatten eski aktarım nesnelerini siler
  uyandir <ajan | MAC> [--ag CIDR] [--uzerinden A] [--bekle SN]
                                         Aynı ağdaki açık ajandan Wake-on-LAN gönderir
  yokla [--uzerinden A] <adres> [--port N]
                                         Ajanın ağından cihaz yoklar
  kilitle [--ajan A] [--oturum K]        Ajanın kullanıcı oturumunu kilitler (servis kipi)
  oturumlar [--ajan A] [--json]          Ajanın Windows oturumlarını ve kilit durumunu listeler (servis kipi)
  durdurma-kodu <ajan> [--islem durdur|kaldir] [--sure 10m]
                                         Ajanı cihazda durdurmak/kaldırmak için tek kullanımlık kod üretir
  guncelle [<ajan> | --hepsi] [--simdi] [--json]
                                         Ajana güncelleme denetimi yaptırır (varsayılan ipucu; --simdi:
                                         hemen, ajanın çıktısıyla). Ajan bildirimi kendisi doğrular
  surum-bilgi [--json]                   Merkezin sunduğu güncel sürüm bildirimini (S3) gösterir
  varsayilan <ajan>                      Varsayılan ajanı seçer
  ad <ajan> <yeni ad>                    Ajanın adını değiştirir
  iptal-et <ajan>                        Ajan kimliğini iptal eder
  izin <ajan> [masa|dinleme|el|ogretme acik|kapali]...
                                         Ajanın izinlerini gösterir ya da değiştirir: bu cihazdan
                                         Maestro'ya konuşma (masa), çift alkışla dinleme, kamerayla
                                         el kontrolü, göstererek öğretme (tarayıcı kaydı ve tekrarı;
                                         varsayılan kapalı). Maestro'nun ajanı yönetmesi etkilenmez
  tarayici-kayit <ajan> baslat <ad> [--sure SN] [--adres URL] [--ayri] | bitir | iptal | durum
                                         Göstererek öğretme: sahibinin Chrome'unda gösterdiği işi kaydeder
                                         (yalnız öğretme izni açıkken; Playwright Extension gerekir)
  tarayici-tekrar <ajan> <betik dosyası> [--param ad=değer]... [--param-dosya ad=yol]...
                  [--dosya ad=ajandaki yol]... [--kuru] [--ayri] [--adres URL]
                                         Kaydedilmiş betiği sahibinin Chrome'unda tekrar eder (yalnız
                                         öğretme izni açıkken; --ayri oturumsuz geçici profilde çalışır
                                         ve izin istemez). --kuru, betiğin uyduğu bir istektir; güvenlik
                                         sınırı değildir
  gorev-iptal <görev kimliği>            Süren görevi durdurur
  surum                                  Sürümü yazar

  ekran, pencereler, pencere, fare, klavye, kisayol, kullanim
                                         Ekran ve girdi: ayrıntı "maestro-ajan yardim"
  tv bul|ekle|liste|durum|tus|ac|kapat|uygulamalar|baglanti|yaz|ses|uyut|uyandir|ekran|kur|kaldir|sil
                                         Televizyon: ayrıntı "maestro-ajan tv yardim"

Dosya ve uyandırma komutları --json ile sonucu JSON olarak verir.

Ortak seçenekler (komuttan sonra):
  --merkez URL   Merkez adresi (varsayılan ` + varsayilanMerkez + `, ortam MAESTRO_MERKEZ)
  --veri DİZİN   Merkezin veri klasörü; yerel anahtar buradan okunur (ortam MAESTRO_MERKEZ_VERI)
`

// hata, kullaniciya gosterilecek tek satirlik ileti ve cikis kodu tasir.
type hata struct {
	kod   int
	ileti string
}

func (h *hata) Error() string { return h.ileti }

func hataYap(kod int, bicim string, arg ...any) *hata {
	return &hata{kod: kod, ileti: fmt.Sprintf(bicim, arg...)}
}

type istemci struct {
	taban   string
	anahtar string
	http    *http.Client
}

type ortak struct {
	merkez string
	veri   string
}

func ortakBayraklar(fs *flag.FlagSet) *ortak {
	o := &ortak{}
	varsayilan := os.Getenv("MAESTRO_MERKEZ")
	if varsayilan == "" {
		varsayilan = varsayilanMerkez
	}
	fs.StringVar(&o.merkez, "merkez", varsayilan, "merkez adresi")
	fs.StringVar(&o.veri, "veri", os.Getenv("MAESTRO_MERKEZ_VERI"), "merkezin veri klasörü")
	return o
}

// geriDongu, merkez adresinin bu cihazda oldugunu soyler: http(s), kullanici bilgisi yok, makine adi localhost ya da
// geri dongu IP'si (127.0.0.0/8, ::1).
func geriDongu(taban string) bool {
	u, err := url.Parse(taban)
	if err != nil || (u.Scheme != "http" && u.Scheme != "https") || u.User != nil {
		return false
	}
	h := u.Hostname()
	if strings.EqualFold(h, "localhost") {
		return true
	}
	ip := net.ParseIP(h)
	return ip != nil && ip.IsLoopback()
}

func (o *ortak) istemci() (*istemci, error) {
	taban := strings.TrimRight(o.merkez, "/")
	if _, err := url.ParseRequestURI(taban); err != nil {
		return nil, hataYap(CikisKullanim, "merkez adresi geçersiz: %s", o.merkez)
	}
	// 0.7.11: yerel anahtar yalniz bu cihazdaki (geri dongu) merkeze gider; anahtar okunmadan once denetlenir. Baska adres
	// (--merkez, MAESTRO_MERKEZ) anahtari disari sizdirirdi; anahtarla /yerel API'si onay kartini atlar.
	if !geriDongu(taban) {
		return nil, hataYap(CikisKullanim, "merkez adresi bu cihazda olmalı (127.0.0.1, ::1 ya da localhost): yerel anahtar başka adrese gönderilmez")
	}
	veri := o.veri
	if veri == "" {
		veri = merkez.VarsayilanVeriDizini()
	}
	anahtar, err := merkez.YerelAnahtarOku(veri)
	if err != nil {
		return nil, hataYap(CikisYetki, "yerel anahtar okunamadı (%s): merkez bu klasörle çalışıyor mu?", veri)
	}
	return &istemci{
		taban:   taban,
		anahtar: anahtar,
		// Vekil kullanilmaz: istek dogrudan geri dongu adresine gitmeli.
		// Yonlendirme izlenmez: yerel anahtarin basligi hedefe de giderdi.
		http: &http.Client{
			Transport: &http.Transport{Proxy: nil},
			CheckRedirect: func(*http.Request, []*http.Request) error {
				return errors.New("merkez başka adrese yönlendiriyor; yerel istek yönlendirilmez")
			},
		},
	}, nil
}

// istek, yerel API'ye JSON istegi yollar. Basarisiz durum kodlarini hataya cevirir.
func (i *istemci) istek(ctx context.Context, yontem, yol string, govde any) (*http.Response, error) {
	var okuyucu io.Reader
	if govde != nil {
		ham, err := json.Marshal(govde)
		if err != nil {
			return nil, hataYap(CikisGenel, "istek hazırlanamadı: %v", err)
		}
		okuyucu = bytes.NewReader(ham)
	}
	ist, err := http.NewRequestWithContext(ctx, yontem, i.taban+yol, okuyucu)
	if err != nil {
		return nil, hataYap(CikisGenel, "istek hazırlanamadı: %v", err)
	}
	ist.Header.Set(protokol.BaslikYerel, i.anahtar)
	if govde != nil {
		ist.Header.Set("Content-Type", "application/json")
	}
	yanit, err := i.http.Do(ist)
	if err != nil {
		if ctx.Err() != nil {
			return nil, hataYap(CikisIptal, "işlem durduruldu")
		}
		return nil, hataYap(CikisMerkezYok, "merkeze ulaşılamadı (%s): %v", i.taban, err)
	}
	if yanit.StatusCode >= 200 && yanit.StatusCode < 300 {
		return yanit, nil
	}
	defer yanit.Body.Close()
	var hy protokol.HataYaniti
	ham, _ := io.ReadAll(io.LimitReader(yanit.Body, 64<<10))
	_ = json.Unmarshal(ham, &hy)
	return nil, apiHatasi(yanit.StatusCode, &hy)
}

// apiHatasi, merkezin hata yanitini Turkce iletiye ve cikis koduna cevirir.
func apiHatasi(durum int, hy *protokol.HataYaniti) *hata {
	switch hy.Hata {
	case protokol.HataAjanYok:
		return hataYap(CikisAjanYok, "ajan bulunamadı (ad verilmediyse varsayılan ajan yok)")
	case protokol.HataBelirsiz:
		var adlar []string
		for _, a := range hy.Adaylar {
			adlar = append(adlar, fmt.Sprintf("%s (%s)", a.Ad, a.ID))
		}
		return hataYap(CikisBelirsiz, "ajan adı belirsiz, adaylar: %s", strings.Join(adlar, ", "))
	case protokol.HataCevrimdisi:
		return hataYap(CikisCevrimdisi, "ajan çevrimdışı; görev kuyruğa alınmadı")
	case protokol.HataYetkisiz, protokol.HataYasak:
		return hataYap(CikisYetki, "merkez isteği reddetti (%s): yerel anahtar ya da adres yanlış", hy.Hata)
	case protokol.HataGorevYok:
		return hataYap(CikisGenel, "görev bulunamadı")
	case protokol.HataGorevBitmis:
		return hataYap(CikisGenel, "görev zaten bitmiş")
	case protokol.HataAdKullanimda:
		return hataYap(CikisGenel, "bu ad başka bir ajanda kullanılıyor")
	case protokol.HataGecersizIstek:
		return hataYap(CikisKullanim, "merkez isteği geçersiz buldu")
	case protokol.HataS3Yok:
		return hataYap(CikisS3Yok, "merkezde S3 ayarı yok (AWS_ACCESS_KEY_ID ve AWS_SECRET_ACCESS_KEY tanımlı değil); dosya aktarımı kapalı")
	case protokol.HataAktarim:
		return hataYap(CikisGorevHatasi, "S3 işlemi başarısız (merkez günlüğüne bakın)")
	case protokol.HataDesteklenmiyor:
		return hataYap(CikisDesteklenmiyor, "ajan bu işlemi desteklemiyor (konsol kipinde ya da eski sürüm)")
	case protokol.HataYetenekYok:
		return hataYap(CikisDesteklenmiyor, "ajan bu yeteneği bildirmiyor (eski sürüm, Linux ya da kullanıcı oturumunda tepsi parçası bağlı değil); görev gönderilmedi")
	case protokol.HataTvYok:
		return hataYap(CikisTvYok, "cihaz kayıtlı değil (maestro-ajan tv liste; eklemek için tv ekle <adres>)")
	case protokol.HataApkGecersiz:
		return hataYap(CikisKullanim, "APK geçersiz: düz dosya, en çok %d MiB olmalı", protokol.TvEnCokApk>>20)
	case protokol.HataOgretmeKapali:
		return hataYap(CikisOgretmeKapali, "bu ajanda göstererek öğretme izni kapalı; sahibi konsoldaki ajan kartından açar (Maestro açamaz)")
	case protokol.HataSurumYok:
		return hataYap(CikisDosyaYok, "merkezde geçerli sürüm bildirimi yok (S3'te surumler/guncel/bildirim.json yok, imzası tutmuyor ya da süresi dolmuş); ayrıntı: maestro-ajan surum-bilgi")
	case "":
		return hataYap(CikisGenel, "merkez beklenmeyen yanıt verdi (HTTP %d)", durum)
	}
	return hataYap(CikisGenel, "merkez hata verdi: %s (HTTP %d)", hy.Hata, durum)
}

func jsonOku(yanit *http.Response, hedef any) error {
	defer yanit.Body.Close()
	if err := json.NewDecoder(yanit.Body).Decode(hedef); err != nil {
		return hataYap(CikisGenel, "merkezin yanıtı okunamadı: %v", err)
	}
	return nil
}

// Calistir, komutu yurutur ve surecin cikis kodunu dondurur. Hata iletisi
// hataCikis'a tek satir Turkce olarak yazilir.
func Calistir(arg []string, cikis, hataCikis io.Writer) int {
	if len(arg) == 0 {
		fmt.Fprint(hataCikis, kullanim)
		return CikisKullanim
	}
	var err error
	kod := CikisTamam
	switch arg[0] {
	case "liste":
		err = liste(arg[1:], cikis, hataCikis)
	case "kod":
		err = kodUret(arg[1:], cikis, hataCikis)
	case "calistir":
		kod, err = calistir(arg[1:], cikis, hataCikis)
	case "varsayilan":
		err = varsayilan(arg[1:], cikis, hataCikis)
	case "ad":
		err = adDegistir(arg[1:], cikis, hataCikis)
	case "iptal-et":
		err = iptalEt(arg[1:], cikis, hataCikis)
	case "izin":
		err = izin(arg[1:], cikis, hataCikis)
	case "gorev-iptal":
		err = gorevIptal(arg[1:], cikis, hataCikis)
	case "claude":
		kod, err = claudeCalistir(arg[1:], cikis, hataCikis)
	case "dosya":
		kod, err = dosya(arg[1:], cikis, hataCikis)
	case "uyandir":
		kod, err = uyandir(arg[1:], cikis, hataCikis)
	case "yokla":
		kod, err = yokla(arg[1:], cikis, hataCikis)
	case "bilgi":
		err = bilgi(arg[1:], cikis, hataCikis)
	case "kilitle":
		kod, err = kilitle(arg[1:], cikis, hataCikis)
	case "oturumlar":
		kod, err = oturumlar(arg[1:], cikis, hataCikis)
	case "durdurma-kodu":
		err = durdurmaKodu(arg[1:], cikis, hataCikis)
	case "guncelle":
		kod, err = guncelle(arg[1:], cikis, hataCikis)
	case "surum-bilgi":
		err = surumBilgi(arg[1:], cikis, hataCikis)
	case "ekran":
		kod, err = ekranKomut(arg[1:], cikis, hataCikis)
	case "pencereler":
		kod, err = pencerelerKomut(arg[1:], cikis, hataCikis)
	case "pencere":
		kod, err = pencereKomut(arg[1:], cikis, hataCikis)
	case "fare":
		kod, err = fareKomut(arg[1:], cikis, hataCikis)
	case "klavye":
		kod, err = klavyeKomut(arg[1:], cikis, hataCikis)
	case "ogeler":
		kod, err = ogelerKomut(arg[1:], cikis, hataCikis)
	case "adim":
		kod, err = adimKomut(false, arg[1:], cikis, hataCikis)
	case "adim-onayli":
		kod, err = adimKomut(true, arg[1:], cikis, hataCikis)
	case "kisayol":
		kod, err = kisayolKomut(arg[1:], cikis, hataCikis)
	case "kullanim":
		err = kullanimKomut(arg[1:], cikis, hataCikis)
	case "tv":
		kod, err = tvKomut(arg[1:], cikis, hataCikis)
	case "tarayici-kayit":
		kod, err = tarayiciKayitKomut(arg[1:], cikis, hataCikis)
	case "tarayici-tekrar":
		kod, err = tarayiciTekrarKomut(arg[1:], cikis, hataCikis)
	case "surum", "--surum", "-v":
		fmt.Fprintln(cikis, surum.Surum)
	case "yardim", "-h", "--help", "help":
		fmt.Fprint(cikis, kullanim)
		fmt.Fprint(cikis, "\n"+girdiKullanim)
		fmt.Fprint(cikis, "\n"+ogeKullanim)
		fmt.Fprint(cikis, "\n"+tvKullanim)
	default:
		fmt.Fprintf(hataCikis, "bilinmeyen komut: %s\n\n%s", arg[0], kullanim)
		return CikisKullanim
	}
	if err != nil {
		var h *hata
		if errors.As(err, &h) {
			fmt.Fprintf(hataCikis, "maestro-ajan: %s\n", h.ileti)
			return h.kod
		}
		if errors.Is(err, flag.ErrHelp) {
			return CikisTamam
		}
		fmt.Fprintf(hataCikis, "maestro-ajan: %v\n", err)
		return CikisGenel
	}
	return kod
}

func bayrakKumesi(ad string, hataCikis io.Writer) *flag.FlagSet {
	fs := flag.NewFlagSet(ad, flag.ContinueOnError)
	fs.SetOutput(hataCikis)
	return fs
}

// ayristir, bayraklari cozer; hata kullanim hatasidir.
func ayristir(fs *flag.FlagSet, arg []string) error {
	if err := fs.Parse(arg); err != nil {
		if errors.Is(err, flag.ErrHelp) {
			return err
		}
		return hataYap(CikisKullanim, "seçenekler anlaşılamadı: %v", err)
	}
	return nil
}

// bayraklariOneAl, "ad <ajan> --veri X" gibi yazimlarda bayraklarin konumsal
// argumanlardan sonra da calismasi icin bayraklari one tasir.
func bayraklariOneAl(fs *flag.FlagSet, arg []string) []string {
	var bayraklar, konumsal []string
	for i := 0; i < len(arg); i++ {
		a := arg[i]
		if a == "--" {
			konumsal = append(konumsal, arg[i+1:]...)
			break
		}
		if strings.HasPrefix(a, "-") && len(a) > 1 {
			bayraklar = append(bayraklar, a)
			ad := strings.TrimLeft(a, "-")
			if !strings.Contains(ad, "=") {
				if f := fs.Lookup(ad); f != nil {
					if b, ok := f.Value.(interface{ IsBoolFlag() bool }); !ok || !b.IsBoolFlag() {
						if i+1 < len(arg) {
							i++
							bayraklar = append(bayraklar, arg[i])
						}
					}
				}
			}
			continue
		}
		konumsal = append(konumsal, a)
	}
	return append(append(bayraklar, "--"), konumsal...)
}

func liste(arg []string, cikis, hataCikis io.Writer) error {
	fs := bayrakKumesi("liste", hataCikis)
	o := ortakBayraklar(fs)
	hamJSON := fs.Bool("json", false, "çıktıyı JSON olarak ver")
	ayrinti := fs.Bool("ayrinti", false, "ağları ve uyanma tanılamasını da göster")
	if err := ayristir(fs, arg); err != nil {
		return err
	}
	ist, err := o.istemci()
	if err != nil {
		return err
	}
	yanit, err := ist.istek(context.Background(), http.MethodGet, "/yerel/ajanlar", nil)
	if err != nil {
		return err
	}
	var ajanlar []protokol.AjanOzeti
	if err := jsonOku(yanit, &ajanlar); err != nil {
		return err
	}
	if *hamJSON {
		kodlayici := json.NewEncoder(cikis)
		kodlayici.SetIndent("", "  ")
		return kodlayici.Encode(ajanlar)
	}
	if len(ajanlar) == 0 {
		fmt.Fprintln(cikis, "Kayıtlı ajan yok. Eklemek için: maestro-ajan kod")
		return nil
	}
	if *ayrinti {
		for i, a := range ajanlar {
			if i > 0 {
				fmt.Fprintln(cikis)
			}
			ayrintiYaz(cikis, a)
		}
		return nil
	}
	// Guncel surum bildirimi (yoksa ya da eski merkezse sutun "-").
	var bildirim *protokol.SurumOzeti
	if y, err := ist.istek(context.Background(), http.MethodGet, "/yerel/surum", nil); err == nil {
		var b protokol.SurumOzeti
		if jsonOku(y, &b) == nil {
			bildirim = &b
		}
	}
	tw := tabwriter.NewWriter(cikis, 0, 4, 2, ' ', 0)
	fmt.Fprintln(tw, "AD\tKİMLİK\tDURUM\tVARSAYILAN\tSİSTEM\tHOST\tSÜRÜM\tGÜNCELLEME\tSON GÖRÜLME")
	for _, a := range ajanlar {
		durum := "çevrimdışı"
		switch {
		case a.Durum == protokol.DurumIptal:
			durum = "iptal"
		case a.Cevrimici:
			durum = "çevrimiçi"
			if a.Bilgi.Kilitli != nil && *a.Bilgi.Kilitli {
				durum = "çevrimiçi (kilitli)"
			}
		}
		vars := ""
		if a.Varsayilan {
			vars = "evet"
		}
		sistem := a.Bilgi.OS
		if a.Bilgi.Arch != "" {
			sistem += "/" + a.Bilgi.Arch
		}
		son := "-"
		if !a.SonGorulme.IsZero() {
			son = a.SonGorulme.Local().Format("2006-01-02 15:04:05")
		}
		fmt.Fprintf(tw, "%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n", a.Ad, a.ID, durum, vars, sistem, a.Bilgi.Host, a.Surum, guncellemeSutunu(a, bildirim), son)
	}
	return tw.Flush()
}

func kodUret(arg []string, cikis, hataCikis io.Writer) error {
	fs := bayrakKumesi("kod", hataCikis)
	o := ortakBayraklar(fs)
	ad := fs.String("ad", "", "ajana verilecek ad")
	if err := ayristir(fs, arg); err != nil {
		return err
	}
	ist, err := o.istemci()
	if err != nil {
		return err
	}
	yanit, err := ist.istek(context.Background(), http.MethodPost, "/yerel/kod", protokol.KodIstegi{Ad: *ad})
	if err != nil {
		return err
	}
	var ky protokol.KodYaniti
	if err := jsonOku(yanit, &ky); err != nil {
		return err
	}
	fmt.Fprintf(cikis, "Eşleştirme kodu: %s\n", ky.Kod)
	fmt.Fprintf(cikis, "Geçerlilik: %s (tek kullanımlık)\n", ky.Gecerlilik.Local().Format("2006-01-02 15:04:05"))
	return nil
}

// calistir, ajanda kabuk komutu yurutur; ciktiyi geldikce yazar.
func calistir(arg []string, cikis, hataCikis io.Writer) (int, error) {
	fs := bayrakKumesi("calistir", hataCikis)
	o := ortakBayraklar(fs)
	ajan := fs.String("ajan", "", "ajan adı ya da kimliği (boşsa varsayılan)")
	kabuk := fs.String("kabuk", "", "powershell, cmd ya da sh (boşsa ajanın varsayılanı)")
	dizin := fs.String("dizin", "", "komutun çalışacağı klasör")
	zaman := fs.Int("zaman-asimi", 0, "saniye (0: merkezin varsayılanı)")
	oturum := fs.String("oturum", "", "servis kipinde hangi kullanıcının oturumunda (boşsa etkin konsol oturumu)")
	sistem := fs.Bool("sistem", false, "servis kipinde komutu servisin kendisinde (Windows'ta SYSTEM) çalıştır")
	gizliAd := fs.String("gizli", "", "komuta ortam değişkeni olarak verilecek gizli değerlerin adları (virgülle; değer bu komutun ortamından okunur)")
	if err := ayristir(fs, arg); err != nil {
		return 0, err
	}
	komut := strings.Join(fs.Args(), " ")
	gizli, err := gizliOku(*gizliAd, komut)
	if err != nil {
		return 0, err
	}
	if strings.TrimSpace(komut) == "" {
		return 0, hataYap(CikisKullanim, "çalıştırılacak komut verilmedi (örnek: calistir -- hostname)")
	}
	switch *kabuk {
	case "", protokol.KabukPowershell, protokol.KabukCmd, protokol.KabukSh:
	default:
		return 0, hataYap(CikisKullanim, "bilinmeyen kabuk: %s (powershell, cmd ya da sh)", *kabuk)
	}
	if *zaman < 0 {
		return 0, hataYap(CikisKullanim, "zaman aşımı eksi olamaz")
	}
	ist, err := o.istemci()
	if err != nil {
		return 0, err
	}
	kabukArg, _ := json.Marshal(protokol.KabukArg{Komut: komut, Kabuk: *kabuk, Dizin: *dizin, Oturum: *oturum, Sistem: *sistem, Gizli: gizli})
	yaz, bosalt := gizliyiOrt(ciktiYazici(cikis, hataCikis), gizli)
	b, err := ist.akisliGorev(protokol.GorevIstegi{
		Ajan: *ajan, Tur: protokol.TurKabuk, Arg: kabukArg, ZamanAsimiSn: *zaman,
	}, yaz)
	bosalt()
	if err != nil {
		return 0, err
	}
	return bittiKodu(b)
}

// ciktiYazici, out akisini cikis'a, err akisini hataCikis'a yazar.
func ciktiYazici(cikis, hataCikis io.Writer) func(*protokol.Cikti) {
	return func(c *protokol.Cikti) {
		if c.Akis == protokol.AkisErr {
			io.WriteString(hataCikis, c.Veri)
		} else {
			io.WriteString(cikis, c.Veri)
		}
	}
}

// akisOku, satir satir JSON yanitini okur; her cikti cercevesini yaz'a verir
// ve bitti cercevesini dondurur.
func akisOku(ctx context.Context, govde io.Reader, yaz func(*protokol.Cikti), kesilme string) (*protokol.Bitti, error) {
	okuyucu := bufio.NewReaderSize(govde, 64<<10)
	for {
		satir, err := okuyucu.ReadBytes('\n')
		if len(bytes.TrimSpace(satir)) > 0 {
			if mesaj, cozErr := protokol.Coz(satir); cozErr == nil {
				switch v := mesaj.(type) {
				case *protokol.Cikti:
					yaz(v)
				case *protokol.Bitti:
					return v, nil
				}
			}
		}
		if err != nil {
			if ctx.Err() != nil {
				return nil, hataYap(CikisIptal, "işlem durduruldu")
			}
			return nil, hataYap(CikisGenel, "%s", kesilme)
		}
	}
}

// akisliGorev, gorevi bekle:true ile yollar ve ciktiyi geldikce yaz'a verir.
// Ctrl-C gorevi ajanda da durdurur.
func (i *istemci) akisliGorev(istek protokol.GorevIstegi, yaz func(*protokol.Cikti)) (*protokol.Bitti, error) {
	ctx, iptal := signal.NotifyContext(context.Background(), os.Interrupt)
	defer iptal()
	istek.Bekle = true
	yanit, err := i.istek(ctx, http.MethodPost, "/yerel/gorev", istek)
	if err != nil {
		return nil, err
	}
	defer yanit.Body.Close()
	gorevID := yanit.Header.Get(protokol.BaslikGorev)

	durdu := make(chan struct{})
	defer close(durdu)
	go func() {
		select {
		case <-ctx.Done():
			if gorevID != "" {
				ictx, ii := context.WithTimeout(context.Background(), 5*time.Second)
				defer ii()
				if y, err := i.istek(ictx, http.MethodPost, "/yerel/gorev/"+gorevID+"/iptal", nil); err == nil {
					y.Body.Close()
				}
			}
		case <-durdu:
		}
	}()
	b, err := akisOku(ctx, yanit.Body, yaz, fmt.Sprintf("merkezle bağlantı görev bitmeden kesildi (görev %s)", gorevID))
	var h *hata
	if errors.As(err, &h) && h.kod == CikisIptal {
		return nil, hataYap(CikisIptal, "görev durduruldu")
	}
	return b, err
}

// akisliIslem, merkezin zincirleme islemini (dosya, uyandirma) akisli yurutur.
// Ctrl-C istegi keser; merkez suren alt gorevi iptal eder.
func (i *istemci) akisliIslem(yol string, govde any, yaz func(*protokol.Cikti)) (*protokol.Bitti, error) {
	ctx, iptal := signal.NotifyContext(context.Background(), os.Interrupt)
	defer iptal()
	yanit, err := i.istek(ctx, http.MethodPost, yol, govde)
	if err != nil {
		return nil, err
	}
	defer yanit.Body.Close()
	return akisOku(ctx, yanit.Body, yaz, "merkezle bağlantı işlem bitmeden kesildi")
}

// bittiKodu, bitti cercevesini cikis koduna cevirir.
func bittiKodu(b *protokol.Bitti) (int, error) {
	switch b.Hata {
	case "":
		if b.Kod < 0 || b.Kod > 255 {
			// Kabuklar 0-255 disini tasiyamaz; sifira yuvarlanmasin.
			return 0, hataYap(1, "komut %d koduyla çıktı (0-255 dışı, 1 olarak bildirildi)", b.Kod)
		}
		return b.Kod, nil
	case protokol.HataZamanAsimi:
		return 0, hataYap(CikisZamanAsimi, "görev zaman aşımına uğradı; süreç öldürüldü")
	case protokol.HataIptal:
		return 0, hataYap(CikisIptal, "görev iptal edildi")
	case protokol.HataDesteklenmiyor:
		return 0, hataYap(CikisDesteklenmiyor, "ajan bu görev türünü desteklemiyor")
	case protokol.HataMesgul:
		return 0, hataYap(CikisMesgul, "ajan meşgul (aynı anda en çok %d görev)", protokol.EnCokEszamanliGorev)
	case protokol.HataBaglantiKoptu:
		return 0, hataYap(CikisCevrimdisi, "görev sürerken ajanın bağlantısı koptu")
	case protokol.HataCevrimdisi:
		return 0, hataYap(CikisCevrimdisi, "ajan çevrimdışı")
	case protokol.HataClaudeYok:
		return 0, hataYap(CikisDesteklenmiyor, "claude bu ajanda bulunamadı")
	case protokol.HataDosyaYok:
		return 0, hataYap(CikisDosyaYok, "dosya bulunamadı")
	case protokol.HataNesneYok:
		return 0, hataYap(CikisDosyaYok, "S3 nesnesi bulunamadı (silinmiş ya da süresi geçmiş olabilir)")
	case protokol.HataCokAday:
		return 0, hataYap(CikisCokAday, "birden çok dosya uydu; aktarım yapılmadı (tam yolu verin)")
	case protokol.HataS3Yok:
		return 0, hataYap(CikisS3Yok, "merkezde S3 ayarı yok; dosya aktarımı kapalı")
	case protokol.HataOzetUyusmuyor:
		return 0, hataYap(CikisGorevHatasi, "SHA-256 özeti uyuşmuyor; yarım dosya silindi")
	case protokol.HataOrtakAgYok:
		return 0, hataYap(CikisOrtakAgYok, "hedefle aynı ağda çevrimiçi ajan yok")
	case protokol.HataUyanmadi:
		return 0, hataYap(CikisUyanmadi, "hedef bekleme süresinde çevrimiçi olmadı")
	case protokol.HataOturumYok:
		return 0, hataYap(CikisOturumYok, "ajanda kullanıcı oturumu yok (kimse oturum açmamış ya da tepsi parçası bağlı değil); kabuk için --sistem")
	case protokol.HataOturumKoptu:
		return 0, hataYap(CikisOturumYok, "görev sürerken kullanıcı oturumundaki parça kapandı")
	case protokol.HataGuncelleniyor:
		return 0, hataYap(CikisMesgul, "ajan kendini güncelliyor; görev başlatılmadı, yeni sürüm bağlanınca yeniden deneyin")
	}
	return 0, hataYap(CikisGorevHatasi, "görev hatayla bitti: %s", b.Hata)
}

func varsayilan(arg []string, cikis, hataCikis io.Writer) error {
	fs := bayrakKumesi("varsayilan", hataCikis)
	o := ortakBayraklar(fs)
	if err := ayristir(fs, bayraklariOneAl(fs, arg)); err != nil {
		return err
	}
	if fs.NArg() != 1 {
		return hataYap(CikisKullanim, "kullanım: varsayilan <ajan>")
	}
	ist, err := o.istemci()
	if err != nil {
		return err
	}
	yanit, err := ist.istek(context.Background(), http.MethodPost, "/yerel/varsayilan", protokol.AjanIstegi{Ajan: fs.Arg(0)})
	if err != nil {
		return err
	}
	var ty protokol.TamamYaniti
	if err := jsonOku(yanit, &ty); err != nil {
		return err
	}
	fmt.Fprintf(cikis, "Varsayılan ajan: %s (%s)\n", ty.Ad, ty.ID)
	return nil
}

func adDegistir(arg []string, cikis, hataCikis io.Writer) error {
	fs := bayrakKumesi("ad", hataCikis)
	o := ortakBayraklar(fs)
	if err := ayristir(fs, bayraklariOneAl(fs, arg)); err != nil {
		return err
	}
	if fs.NArg() < 2 {
		return hataYap(CikisKullanim, "kullanım: ad <ajan> <yeni ad>")
	}
	ist, err := o.istemci()
	if err != nil {
		return err
	}
	yeni := strings.Join(fs.Args()[1:], " ")
	yanit, err := ist.istek(context.Background(), http.MethodPost, "/yerel/ajan/"+url.PathEscape(fs.Arg(0))+"/ad", protokol.AdIstegi{Ad: yeni})
	if err != nil {
		return err
	}
	var ty protokol.TamamYaniti
	if err := jsonOku(yanit, &ty); err != nil {
		return err
	}
	fmt.Fprintf(cikis, "Ajanın yeni adı: %s (%s)\n", ty.Ad, ty.ID)
	return nil
}

func iptalEt(arg []string, cikis, hataCikis io.Writer) error {
	fs := bayrakKumesi("iptal-et", hataCikis)
	o := ortakBayraklar(fs)
	if err := ayristir(fs, bayraklariOneAl(fs, arg)); err != nil {
		return err
	}
	if fs.NArg() != 1 {
		return hataYap(CikisKullanim, "kullanım: iptal-et <ajan>")
	}
	ist, err := o.istemci()
	if err != nil {
		return err
	}
	yanit, err := ist.istek(context.Background(), http.MethodDelete, "/yerel/ajan/"+url.PathEscape(fs.Arg(0)), nil)
	if err != nil {
		return err
	}
	var ty protokol.TamamYaniti
	if err := jsonOku(yanit, &ty); err != nil {
		return err
	}
	fmt.Fprintf(cikis, "Ajan kimliği iptal edildi: %s (%s)\n", ty.Ad, ty.ID)
	fmt.Fprintln(cikis, "Not: cihazdaki servis ve dosyalar kalır. Uzaktan kaldırma konsolda (ajan kartı → Kaldır ve iptal et; ajan çevrimiçiyken); iptalden sonra cihazda elle kaldırılır.")
	return nil
}

func gorevIptal(arg []string, cikis, hataCikis io.Writer) error {
	fs := bayrakKumesi("gorev-iptal", hataCikis)
	o := ortakBayraklar(fs)
	if err := ayristir(fs, bayraklariOneAl(fs, arg)); err != nil {
		return err
	}
	if fs.NArg() != 1 {
		return hataYap(CikisKullanim, "kullanım: gorev-iptal <görev kimliği>")
	}
	ist, err := o.istemci()
	if err != nil {
		return err
	}
	yanit, err := ist.istek(context.Background(), http.MethodPost, "/yerel/gorev/"+url.PathEscape(fs.Arg(0))+"/iptal", nil)
	if err != nil {
		return err
	}
	yanit.Body.Close()
	fmt.Fprintf(cikis, "İptal isteği gönderildi: %s\n", fs.Arg(0))
	return nil
}
