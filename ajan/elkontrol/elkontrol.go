// Paket elkontrol, kamera ile el kontrolunun (Asama 8) calisma cekirdegidir:
// el takibi sayfasinin yerel sunucusu (ajan/el), ayri el penceresi
// (ajan/masa), fare koprusu (ajan/fare: SendInput emniyet katmani, gercek
// fare dinleyicisi, genel kisayollar), sayfa iletilerinin islenmesi, ara
// deger, bekci ve algilayici saglik denetimi. Hem gelistirme denemesi
// (maestro-ajan-istemci masa-dene el) hem kurulu urun (oturum parcasindaki
// masa denetleyicisinin kamera kurucusu, Asama 8.3 karari) bu paketi
// kullanir: deneme ile urun ayni kod yolundan gecer.
//
// Gizlilik: kamera goruntusu, kare ve el noktalari sayfadan CIKMAZ (panele,
// merkeze, Maestro'ya gitmez, diske yazilmaz). Go'ya yalniz imlec hedefi,
// eylemler ve sure olcumleri gelir (el.Kare). Sayfanin CSP'si baglantiyi
// kendi kokeniyle sinirlar; el penceresi kamera iznini yalniz el sayfasinin
// kokenine verir, mikrofon izni hic vermez (masa.Ayar.MikrofonYok), gezinti
// yalniz o kokene (masa.Ayar.GezintiKokenleri).
//
// Emniyetler (deneme ile ayni): gercek fare her zaman once gelir (imzasiz her
// fare olayi el kontrolunu ayarli sure duraklatir ve basili dugmeyi
// birakir); el kadrajdan cikinca sayfa 0,5 sn'de dugmeyi birakir, 1,5 sn'de
// BEKLEME'ye doner; bekci (basili dugme varken 500 ms kare gelmezse birakir);
// kisayol (ana anahtar) ve ✕; "dur" sozu (Beklet); sicrama siniri;
// kapanista butun dugmeler birakilir. Girdi yalniz faredir; Asama 13'ten beri
// ek olarak KAPALI bir listedeki adlandirilmis kisayollar (el.KisayolAdlari)
// yalniz Ayar.Kisayol verilmisse ve onun uzerinden yurutulur (serbest klavye
// yazimi hicbir yoldan yok; kurulu urunde kumanda, onay yuzeyi on plandayken
// ya da imlecin altindayken reddeder). Bu paket kendisi klavye girdisi vermez.
package elkontrol

import (
	"errors"
	"fmt"
	"log"
	"os"
	"path/filepath"
	"strings"
	"time"

	"github.com/ubden/maestro/ajan/el"
	"github.com/ubden/maestro/ajan/fare"
	"github.com/ubden/maestro/ajan/masa"
)

// Kipler ve kaynaklar.
const (
	// KipAlistirma: el izlenir, niyet edilen eylemler bildirilir ama fareye
	// hicbir girdi GONDERILMEZ (denemenin varsayilani).
	KipAlistirma = "alistirma"
	// KipGercek: SendInput ile gercek fare girdisi (kurulu urun).
	KipGercek = "gercek"
	// KaynakKamera: kamera + MediaPipe; KaynakSentetik: kamerasiz,
	// belirlenimci el akisi (sinama).
	KaynakKamera   = "kamera"
	KaynakSentetik = "sentetik"
)

// Kisayol isleri.
const (
	IsKontrol = 0 // el kontrolunu (ana anahtar) acar/kapatir
	IsPanel   = 1 // ayar panelini acar/kapatir
)

// Pencere boyutlari (mantiksal piksel; masa.AltSagOlcekli).
const (
	PencereGenislik    = 420
	PencereYukseklik   = 300
	PanelYukseklik     = 660
	PencereKenar       = 12
	VarsayilanYuklenme = 30 * time.Second
	VarsayilanHazir    = 90 * time.Second
)

// ErrKameraKaynagiDeposuz, kamera kaynagi icin varlik deposu verilmedi.
var ErrKameraKaynagiDeposuz = errors.New("el kontrolü: kamera kaynağı için MediaPipe varlık deposu gerekir")

// ElKonumu, el penceresinin yeridir: birincil ekranin sag alti (420x300
// mantiksal piksel, 12 bosluk); kacin bos degilse (kurulu urun: masa
// penceresinin konumu) onunla kesismeyecek yere tasinir.
func ElKonumu(kacin *masa.Konum) masa.Konum {
	return masa.AltSagOlcekli(PencereGenislik, PencereYukseklik, PencereKenar, kacin)
}

// panelKonumu, ayar paneli acikken pencerenin yeridir (yukari dogru buyur).
func panelKonumu(k masa.Konum) masa.Konum {
	k.Yukseklik = PanelYukseklik
	if k.Kacin != nil {
		i := *k.Kacin
		k.Kacin = &i
	}
	return k
}

// Ayar, bir el kontrolu oturumunun ayarlaridir.
type Ayar struct {
	// Kip: KipAlistirma (bos: alistirma) ya da KipGercek.
	Kip string
	// Kaynak: KaynakKamera (bos) ya da KaynakSentetik.
	Kaynak string
	// Senaryo, sentetik kaynagin senaryosu ("kare", "tam", "basili").
	Senaryo string
	// ElAyar, el takibi ayarlari (bos: el.Varsayilan()).
	ElAyar el.Ayar
	// AyarYolu (bos olabilir), ayar panelinin "Dosyaya kaydet"inin yazdigi dosya.
	AyarYolu string
	// Depo, dogrulanmis MediaPipe varliklari (kamera kaynaginda zorunlu).
	Depo *el.Depo
	// VeriKlasoru, el penceresinin WebView2 profil klasoru (zorunlu). Masa
	// penceresininkinden AYRI olmali: iki pencere ayni tarayici surecini
	// paylasirsa birinin kapanisi (is nesnesi) digerini oldurur.
	VeriKlasoru string
	// Konum (sifir: ElKonumu(nil)).
	Konum masa.Konum
	// Kisayollar, kaydedilecek kisayollar (KisayolGirdileri ile cozulmus).
	Kisayollar []KisayolGirdisi
	// TiklamaYok, dugme ve tekerlek girdisini engeller (yalniz imlec).
	TiklamaYok bool
	// FareYoksay (yalniz alistirma + sentetik sinama), masadaki kullanicinin
	// gercek faresi senaryoyu duraklatmasin (girdi zaten gonderilmez).
	FareYoksay bool
	// FareBosBekle (sinama), pencere kurulmadan once gercek farenin 1,5 sn
	// bos kalmasi en cok bu kadar beklenir (0: beklenmez).
	FareBosBekle time.Duration
	// Gelistirici, WebView2 gelistirici araclari.
	Gelistirici bool
	// Ipucu (bos olabilir), sayfanin alt yardim satiri.
	Ipucu string
	// HazirBekle (kurulu urun): Baslat sayfanin hazir iletisini (kamera ve
	// model calisiyor) bekler; hata, pencere kapanmasi ya da ctx bitince
	// oturumu kapatip hata doner. false: pencere kurulunca doner.
	HazirBekle bool
	// KendiKapan (kurulu urun): Cikis'a bir neden dusunce oturum kendini
	// kapatir. false: sahibi Cikis'i dinleyip KapatNeden'i cagirir
	// (gelistirme komutu kapanmadan once olcer).
	KendiKapan bool
	// YuklenmeSiniri, HazirSiniri: sayfa bu surelerde yuklenmez / hazir
	// olmazsa oturum biter (sifir: 30 sn, 90 sn).
	YuklenmeSiniri, HazirSiniri time.Duration
	// Gunluk (bos olabilir), olay satirlari.
	Gunluk func(bicim string, arg ...any)
	// PencereGunlugu (bos olabilir), masa.Ayar.Gunluk.
	PencereGunlugu *log.Logger
	// Kisayol (bos olabilir; Asama 13), el hareketlerinin adlandirilmis
	// kisayollarini GERCEK kipte yurutur (kurulu urunde kumanda.ElKisayol).
	// Bossa kisayol hareketleri "yurutucu yok" ile reddedilir.
	Kisayol KisayolYurutucu
	// Mikrofon (bos olabilir; bindirme), el isaretinin (basparmak asagi/yukari,
	// halka "Mikrofon") masa penceresinin mikrofonunu birakmasi/acmasidir
	// (kurulu urunde masa denetleyicisi). Fare ya da klavye girdisi degildir:
	// alistirma kipinde de cagrilir. Bossa "masa penceresi yok" ile reddedilir.
	Mikrofon MikrofonYurutucu
	// Etkinlik (bos olabilir; bindirme), el etkinken (ETKIN ve el gorunur ya
	// da eylem) en cok 20 sn'de bir cagrilir: masa penceresi sessizlikle
	// kapanmasin (mikrofon el ile kapaliyken konusma olmaz).
	Etkinlik func()
	// Firlat (bos olabilir; Asama 13.8), cihazlar arasi firlatma isidir
	// (kurulu urunde oturum parcasi: icerigi toplar, servis uzerinden merkeze
	// yollar). Bossa firlatma "yok" ile reddedilir.
	Firlat FirlatYurutucu
	// Kancalar (bos olabilir): gelistirme komutunun olcumleri ve sinamalar.
	Kancalar Kancalar
}

// etkinlikAraligi, Ayar.Etkinlik'in en sik cagrilma araligidir.
const etkinlikAraligi = 20 * time.Second

// Kancalar, oturumun gozlem noktalaridir. Hepsi bos olabilir; bekletmemeli.
type Kancalar struct {
	// Kuruldu, pencere kurulunca, sayfa iletileri isleyicisi kaydedilmeden
	// hemen once Baslat'in icinde cagrilir (diger kancalar oturumu bundan
	// sonra gorur). Kisa olmali: o arada gelen sayfa iletisi atilir.
	Kuruldu func(o *Oturum)
	// Ileti, her sayfa iletisinden sonra (cekirdek isledikten sonra).
	Ileti func(i masa.Ileti)
	// Kare, her el_kare islenmeden once; imlec, karenin uygulanmasindan
	// once okunan gercek (alistirmada sanal) imlectir.
	Kare func(k el.Kare, imlec *el.Nokta)
	// KareBitti, ack yollandiktan sonra; goUs Go'daki isleme suresi (mikrosaniye).
	KareBitti func(k el.Kare, goUs float64)
	// Fare, fare koprusunun her olayi. Bossa yalniz emniyet birakmalari ve
	// hatalar gunluge yazilir.
	Fare func(e fare.Olay)
	// KullaniciFaresi, gercek fare el kontrolunu duraklatinca (yeni: yeni bir
	// duraklatma bolumu).
	KullaniciFaresi func(ev fare.FareOlayi, yeni bool, sure time.Duration)
	// Vardi, ara deger hedefe vardiktan sonraki ilk adimda (imlec dogrulamasi).
	Vardi func(n fare.Nokta)
	// Panel, ayar paneli acilip kapaninca.
	Panel func(neden string, acik bool)
	// Kisayol (Asama 13), her kisayol sonucunda: alistirma (yurutulmedi,
	// yalniz gosterildi) ya da err (reddedildi; nil: yapildi).
	Kisayol func(k ElKisayolu, alistirma bool, err error)
	// Firlat (Asama 13.8), her firlatma sonucunda.
	Firlat func(s el.FirlatSonucu)
}

// KisayolIstegi, bir is icin istenen kisayol ve (elle verilmediyse)
// yedekleridir.
type KisayolIstegi struct {
	Is      int // IsKontrol | IsPanel
	Metin   string
	Verildi bool // elle verildi: yedegi denenmez
	Yedek   []string
}

// KisayolGirdisi, cozulmus kisayol istegidir.
type KisayolGirdisi struct {
	Is      int
	Istenen fare.Kisayol
	Yedek   []fare.Kisayol
}

// VarsayilanKisayolIstekleri, denemenin ve kurulu urunun kisayollaridir:
// her is icin once F tussuz harf kisayolu (dizustunde Fn gerekmez), sonra F
// tuslu; her birinin yedekleri (bu makinede Ctrl+Alt+F12/F11 ve
// Ctrl+Alt+Shift+A baska uygulamaya kayitli cikti).
func VarsayilanKisayolIstekleri() []KisayolIstegi {
	return []KisayolIstegi{
		{Is: IsKontrol, Metin: "Ctrl+Alt+Shift+M", Yedek: []string{"Ctrl+Alt+Shift+K", "Ctrl+Alt+Shift+E"}},
		{Is: IsPanel, Metin: "Ctrl+Alt+Shift+P", Yedek: []string{"Ctrl+Alt+Shift+A", "Ctrl+Alt+Shift+S"}},
		{Is: IsKontrol, Metin: "Ctrl+Alt+F12", Yedek: []string{"Ctrl+Alt+Shift+F12", "Ctrl+Win+F12", "Ctrl+Alt+Pause"}},
		{Is: IsPanel, Metin: "Ctrl+Alt+F11", Yedek: []string{"Ctrl+Alt+Shift+F11", "Ctrl+Win+F11", "Ctrl+Alt+Shift+Pause"}},
	}
}

// KisayolGirdileri, istekleri cozer: bos metin o kaydi kapatir; elle
// verilen kisayolun yedegi yoktur; ayni kisayol iki kez istenemez.
func KisayolGirdileri(l []KisayolIstegi) ([]KisayolGirdisi, error) {
	var g []KisayolGirdisi
	gorulen := map[string]bool{}
	for _, i := range l {
		if strings.TrimSpace(i.Metin) == "" {
			continue
		}
		if i.Is != IsKontrol && i.Is != IsPanel {
			return nil, fmt.Errorf("bilinmeyen kısayol işi %d", i.Is)
		}
		k, err := fare.KisayolCoz(i.Metin)
		if err != nil {
			return nil, err
		}
		if gorulen[k.Metin] {
			return nil, fmt.Errorf("aynı kısayol iki kez verildi: %s", k)
		}
		gorulen[k.Metin] = true
		var y []fare.Kisayol
		if !i.Verildi {
			for _, s := range i.Yedek {
				if yk, err := fare.KisayolCoz(s); err == nil && yk.Metin != k.Metin {
					y = append(y, yk)
				}
			}
		}
		g = append(g, KisayolGirdisi{i.Is, k, y})
	}
	return g, nil
}

// IsAdi, kisayol isinin okunur adidir.
func IsAdi(is int) string {
	if is == IsPanel {
		return "ayar paneli"
	}
	return "el kontrolü aç/kapa"
}

// --------------------------------------------------------------- yollar

// VarsayilanKlasor, kurulu urunun kullanici basina el klasorudur:
// %LOCALAPPDATA%\Maestro\el (WebView2 profili "webview2", ayar "ayar.json").
// Varliklar ayri, surumlu klasordedir (VarlikDizini).
func VarsayilanKlasor() string {
	if d := os.Getenv("LOCALAPPDATA"); d != "" {
		return filepath.Join(d, "Maestro", "el")
	}
	if d, err := os.UserCacheDir(); err == nil {
		return filepath.Join(d, "Maestro", "el")
	}
	return filepath.Join(os.TempDir(), "Maestro", "el")
}

// VarlikDizini, MediaPipe varliklarinin klasorudur:
// %LOCALAPPDATA%\Maestro\el-varliklar\<surum> (gelistirme denemesiyle ayni;
// ilk acilista indirilir, SHA-256 ile dogrulanir, her sunumda yeniden).
func VarlikDizini() (string, error) {
	if d := os.Getenv("LOCALAPPDATA"); d != "" {
		return filepath.Join(d, "Maestro", "el-varliklar", el.MediaPipeSurumu), nil
	}
	return el.VarsayilanDizin(el.MediaPipeSurumu)
}

// VarlikEksik, dizindeki varliklardan boyutu tutmayan ya da olmayanlarin
// adlaridir (hizli on bakis; asil dogrulama el.Hazirla'nin SHA-256'sidir).
// Bos: hepsi yerinde (indirme gerekmeyecek).
func VarlikEksik(dizin string) []string {
	var l []string
	for _, d := range el.VarsayilanBildirim.Dosyalar {
		b, err := os.Stat(filepath.Join(dizin, filepath.FromSlash(d.Yol)))
		if err != nil || b.Size() != d.Boyut {
			l = append(l, d.Yol)
		}
	}
	return l
}
