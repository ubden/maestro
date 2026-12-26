// Paket masa, oturum parcasinin "Jarvis" ust katman penceresidir: Windows'ta
// WebView2 (CGO'suz) barindiran, cercevesiz, gorev cubugunda ve Alt-Tab'da
// gorunmeyen, her zaman ustte duran, odagi calmadan acilan, arka plani saydam
// bir pencere. Sayfa ile Go arasinda iki yonlu ileti vardir; mikrofon ve kamera
// izni yalniz verilen kokenlere (sema+ana makine+port tam eslesmesi) sorusuz
// verilir, digerleri reddedilir; ses otomatik oynar.
//
// # Is parcacigi
//
// Butun pencere ve WebView2 isleri tek bir kilitli isletim sistemi is
// parcaciginda (STA, ileti dongusu) yurur. Disa acik yontemler her
// goroutine'den cagrilabilir: isi o is parcacigina iletir ve sonucunu bekler.
// IletiIsleyici ve IzinKaydi geri cagrilari ayri bir goroutine'de, sirayla
// cagrilir; icinden Pencere yontemleri cagrilabilir.
//
// # Kullanim
//
//	p, err := masa.Yeni(masa.Ayar{
//		Adres:          "http://127.0.0.1:43123/masa",
//		Konum:          masa.AltOrta(900, 260, 24),
//		VeriKlasoru:    dizin,
//		MedyaKokenleri: []string{"http://127.0.0.1:43123"},
//		Gizli:          true,
//	})
//	p.IletiIsleyici(func(i masa.Ileti) { ... })
//	p.Goster()
//	p.Gonder("altyazi", map[string]string{"metin": "Merhaba"})
//	p.TiklamaGecirgen(true)
//	p.Kapat()
//
// Windows disinda (ve windows/amd64 disinda) Yeni ErrDesteklenmiyor doner.
package masa

import (
	"encoding/json"
	"errors"
	"fmt"
	"log"
	"math"
	"net"
	"net/url"
	"strconv"
	"strings"
	"time"
)

// Hatalar.
var (
	// ErrDesteklenmiyor, bu isletim sisteminde/mimaride pencere olmadigini soyler.
	ErrDesteklenmiyor = errors.New("masa penceresi bu sistemde desteklenmiyor (yalnız Windows amd64)")
	// ErrCalismaZamaniYok, WebView2 Evergreen calisma zamaninin kurulu olmadigini soyler.
	ErrCalismaZamaniYok = errors.New("WebView2 çalışma zamanı bulunamadı; Microsoft Edge WebView2 Evergreen çalışma zamanını kurun: https://go.microsoft.com/fwlink/p/?LinkId=2124703")
	// ErrKapali, kapatilmis pencerede yapilan cagrinin hatasidir.
	ErrKapali = errors.New("masa penceresi kapalı")
)

// KonumTuru, pencerenin nereye yerlesecegidir.
type KonumTuru int

// Konum turleri.
const (
	// KonumMutlak: X, Y, Genislik, Yukseklik fiziksel piksel (sanal ekran koordinati).
	KonumMutlak KonumTuru = iota
	// KonumAltOrta: birincil ekranin calisma alaninin alt ortasi, Kenar kadar bosluk.
	KonumAltOrta
	// KonumTamCalismaAlani: birincil ekranin calisma alaninin tamami (gorev cubugu haric).
	KonumTamCalismaAlani
	// KonumAltSag: birincil ekranin calisma alaninin sag alt kosesi, iki
	// kenardan Kenar kadar bosluk.
	KonumAltSag
	// KonumMonitor (bindirme): (X, Y) noktasini iceren monitorun
	// TAMAMI (gorev cubugu dahil; calisma alani degil). Ekran duzeni ya da DPI
	// degisince yeniden hesaplanir; nokta hicbir monitorde degilse en yakini.
	KonumMonitor
)

// MonitorKonumu (bindirme), (x, y) noktasindaki monitoru kaplayan konumdur.
func MonitorKonumu(x, y int) Konum { return Konum{Tur: KonumMonitor, X: x, Y: y} }

// Konum, pencerenin yeri ve boyutudur. Butun degerler fiziksel piksel
// (DPI olceklemesi uygulanmis degil); pencere is parcacigi monitor basina
// DPI farkinda (v2) calistigi icin calisma alani da fiziksel pikseldir.
type Konum struct {
	Tur                 KonumTuru
	X, Y                int
	Genislik, Yukseklik int
	// Kenar, AltOrta'da alt kenardan bosluk (fiziksel piksel).
	Kenar int
	// Olcekli (Asama 7.5): Genislik, Yukseklik ve Kenar 96 DPI'lik mantiksal
	// piksel (CSS pikseli) sayilir ve birincil ekranin DPI'siyla fiziksel
	// piksele cevrilir (%150 ekranda 800 → 1200). X ve Y olceklenmez.
	Olcekli bool
	// Kacin (bos olabilir; Asama 8.3), yalniz KonumAltSag'da: ayni calisma
	// alaninda hesaplanan bu konumla kesisirse pencere onun ustune, araya
	// Kenar kadar bosluk birakarak tasinir (calisma alaninin ustunden tasmaz).
	// El penceresi dar ekranda masa penceresinin (kartlar, onay dugmeleri)
	// uzerine binmesin diye. Kacin'in kendi Kacin'i yok sayilir.
	Kacin *Konum
}

// AltOrta, birincil ekranin calisma alaninin alt ortasina genislik x
// yukseklik boyutunda, alttan kenar kadar bosluklu yerlesimdir.
func AltOrta(genislik, yukseklik, kenar int) Konum {
	return Konum{Tur: KonumAltOrta, Genislik: genislik, Yukseklik: yukseklik, Kenar: kenar}
}

// AltOrtaOlcekli, AltOrta'nin mantiksal piksel (96 DPI) bicimidir: boyut ve
// kenar ekranin olcegiyle carpilir (masa sayfasinin CSS duzeni ekranda ayni
// boyda kalsin).
func AltOrtaOlcekli(genislik, yukseklik, kenar int) Konum {
	return Konum{Tur: KonumAltOrta, Genislik: genislik, Yukseklik: yukseklik, Kenar: kenar, Olcekli: true}
}

// olcekle, Olcekli konumu verilen DPI'ya gore fiziksel piksele cevirir
// (dpi <= 0 ise 96). Olceksiz konum oldugu gibi doner.
func olcekle(k Konum, dpi int) Konum {
	if k.Kacin != nil {
		i := *k.Kacin
		i.Kacin = nil
		i = olcekle(i, dpi)
		k.Kacin = &i
	}
	if !k.Olcekli {
		return k
	}
	if dpi <= 0 {
		dpi = 96
	}
	c := func(v int) int { return int(math.Round(float64(v) * float64(dpi) / 96)) }
	k.Genislik, k.Yukseklik, k.Kenar, k.Olcekli = c(k.Genislik), c(k.Yukseklik), c(k.Kenar), false
	return k
}

// AltSagOlcekli (Asama 8.3), AltSag'in mantiksal piksel (96 DPI) bicimidir;
// kacin bos degilse onunla kesismeyecek yere (ustune) tasinir (Konum.Kacin).
func AltSagOlcekli(genislik, yukseklik, kenar int, kacin *Konum) Konum {
	return Konum{Tur: KonumAltSag, Genislik: genislik, Yukseklik: yukseklik, Kenar: kenar, Olcekli: true, Kacin: kacin}
}

// kesisir, iki dikdortgenin ortak alani olup olmadigidir.
func (d Dikdortgen) kesisir(o Dikdortgen) bool {
	return d.Sol < o.Sag && o.Sol < d.Sag && d.Ust < o.Alt && o.Ust < d.Alt
}

// AltSag, birincil ekranin calisma alaninin sag alt kosesine genislik x
// yukseklik boyutunda, sagdan ve alttan kenar kadar bosluklu yerlesimdir.
func AltSag(genislik, yukseklik, kenar int) Konum {
	return Konum{Tur: KonumAltSag, Genislik: genislik, Yukseklik: yukseklik, Kenar: kenar}
}

// TamCalismaAlani, birincil ekranin calisma alaninin tamamidir.
func TamCalismaAlani() Konum { return Konum{Tur: KonumTamCalismaAlani} }

// Mutlak, verilen fiziksel piksel dikdortgenidir.
func Mutlak(x, y, genislik, yukseklik int) Konum {
	return Konum{Tur: KonumMutlak, X: x, Y: y, Genislik: genislik, Yukseklik: yukseklik}
}

// Dikdortgen, fiziksel piksel dikdortgenidir (Sag ve Alt dahil degil).
type Dikdortgen struct {
	Sol, Ust, Sag, Alt int
}

// Genislik ve Yukseklik.
func (d Dikdortgen) Genislik() int  { return d.Sag - d.Sol }
func (d Dikdortgen) Yukseklik() int { return d.Alt - d.Ust }

func (d Dikdortgen) String() string {
	return fmt.Sprintf("(%d,%d %dx%d)", d.Sol, d.Ust, d.Genislik(), d.Yukseklik())
}

// konumHesapla, konumu calisma alanina gore dikdortgene cevirir. Calisma
// alanindan buyuk boyut calisma alanina kirpilir; sifir ya da eksi boyut
// calisma alaninin tamami sayilir.
func konumHesapla(k Konum, alan Dikdortgen) Dikdortgen {
	switch k.Tur {
	case KonumTamCalismaAlani, KonumMonitor:
		// KonumMonitor'da alan, noktanin monitorunun tamamidir (pencere_windows).
		return alan
	case KonumAltOrta:
		g, y := k.Genislik, k.Yukseklik
		if g <= 0 || g > alan.Genislik() {
			g = alan.Genislik()
		}
		if y <= 0 || y > alan.Yukseklik() {
			y = alan.Yukseklik()
		}
		kenar := k.Kenar
		if kenar < 0 || kenar > alan.Yukseklik()-y {
			kenar = 0
		}
		sol := alan.Sol + (alan.Genislik()-g)/2
		ust := alan.Alt - kenar - y
		return Dikdortgen{Sol: sol, Ust: ust, Sag: sol + g, Alt: ust + y}
	case KonumAltSag:
		g, y := k.Genislik, k.Yukseklik
		if g <= 0 || g > alan.Genislik() {
			g = alan.Genislik()
		}
		if y <= 0 || y > alan.Yukseklik() {
			y = alan.Yukseklik()
		}
		kenar := k.Kenar
		if kenar < 0 || kenar > alan.Yukseklik()-y || kenar > alan.Genislik()-g {
			kenar = 0
		}
		sol := alan.Sag - kenar - g
		ust := alan.Alt - kenar - y
		r := Dikdortgen{Sol: sol, Ust: ust, Sag: sol + g, Alt: ust + y}
		if k.Kacin != nil {
			i := *k.Kacin
			i.Kacin = nil
			if o := konumHesapla(i, alan); r.kesisir(o) {
				r.Alt = o.Ust - kenar
				r.Ust = r.Alt - y
				if r.Ust < alan.Ust {
					r.Ust, r.Alt = alan.Ust, alan.Ust+y
				}
			}
		}
		return r
	default:
		g, y := k.Genislik, k.Yukseklik
		if g <= 0 {
			g = 1
		}
		if y <= 0 {
			y = 1
		}
		return Dikdortgen{Sol: k.X, Ust: k.Y, Sag: k.X + g, Alt: k.Y + y}
	}
}

// Bolge, sayfa gorunumundeki (viewport) bir dikdortgendir, CSS pikseli
// (getBoundingClientRect). Tiklama geçirgen pencerede imlec boyle bir
// bolgenin ustundeyken pencere tiklamayi alir (TiklanabilirBolgeler).
type Bolge struct {
	X, Y, Genislik, Yukseklik float64
}

// BolgeEkran, CSS bolgesini ekran (fiziksel piksel, sanal ekran)
// dikdortgenine cevirir: pencerenin sol ust kosesi + CSS × dpr. Kenarlar
// disa yuvarlanir (bolgenin hicbir pikseli disarida kalmaz). dpr <= 0 ise 1.
func BolgeEkran(pencere Dikdortgen, b Bolge, dpr float64) Dikdortgen {
	if dpr <= 0 || math.IsNaN(dpr) || math.IsInf(dpr, 0) {
		dpr = 1
	}
	return Dikdortgen{
		Sol: pencere.Sol + int(math.Floor(b.X*dpr)),
		Ust: pencere.Ust + int(math.Floor(b.Y*dpr)),
		Sag: pencere.Sol + int(math.Ceil((b.X+b.Genislik)*dpr)),
		Alt: pencere.Ust + int(math.Ceil((b.Y+b.Yukseklik)*dpr)),
	}
}

// BolgeDurumu, imlecin bolgelerin icinde sayilip sayilmayacagidir; sinirda
// titresmesin diye gecikmelidir: disaridayken yalniz bir dikdortgenin
// ICINE girince ice gecer; icerideyken dikdortgenin pay piksel
// genisletilmisinin DISINA cikinca disari gecer.
func BolgeDurumu(icerde bool, x, y int, bolgeler []Dikdortgen, pay int) bool {
	if pay < 0 {
		pay = 0
	}
	for _, d := range bolgeler {
		if icerde {
			if x >= d.Sol-pay && x < d.Sag+pay && y >= d.Ust-pay && y < d.Alt+pay {
				return true
			}
		} else if x >= d.Sol && x < d.Sag && y >= d.Ust && y < d.Alt {
			return true
		}
	}
	return false
}

// Renk, WebView2'nin bos sayfa (arka plan) rengidir. WebView2 yalniz tam
// opak (A=255) ya da tam saydam (A=0) arka plan kabul eder; ara degerler
// 255 sayilir. Sayfanin kendi CSS'inde yari saydamlik serbesttir.
type Renk struct{ A, R, G, B uint8 }

// Saydam, tam saydam arka plandir (masaustu gorunur).
var Saydam = Renk{}

// Ayar, pencerenin kurulus ayarlaridir.
type Ayar struct {
	// Adres, yuklenecek sayfa (zorunlu).
	Adres string
	// Konum, ilk yer ve boyut.
	Konum Konum
	// VeriKlasoru, WebView2 kullanici veri klasoru (zorunlu; tarayici profili,
	// onbellek). Her pencere sahibi (oturum parcasi, gelistirme komutu) kendi
	// klasorunu verir.
	VeriKlasoru string
	// MedyaKokenleri, mikrofon, kamera ve otomatik oynatma izninin sorusuz
	// verildigi ust belge kokenleridir ("http://127.0.0.1:43123" bicimi;
	// sema, ana makine ve port tam eslesir, varsayilan port yazilmasa da
	// olur). Burada olmayan kokenin, bu uc tur disindaki ve herhangi bir
	// iframe'den gelen her izin istegi sorulmadan reddedilir.
	MedyaKokenleri []string
	// KameraYok (Asama 8.3), kamera izni MedyaKokenleri'ne de verilmesin
	// (yalniz mikrofon ve otomatik oynatma). Masa penceresi boyle kurulur:
	// panelin sayfasi kamerayi kullanmaz, kamera surekli acik beklemez.
	KameraYok bool
	// MikrofonYok (Asama 8.3), mikrofon izni MedyaKokenleri'ne de verilmesin
	// (yalniz kamera ve otomatik oynatma). El takibi penceresi boyle kurulur:
	// sayfasi yalniz kamerayi kullanir, ses o pencereden hic alinmaz.
	MikrofonYok bool
	// IletiKokenleri, ileti kabul edilen belge kokenleridir. Bossa yalniz
	// Adres'in kokeni. Baska kokenden gelen ileti atilir.
	IletiKokenleri []string
	// EkArgumanlar, tarayici surecine ek komut satiri anahtarlaridir
	// (--autoplay-policy=no-user-gesture-required her zaman eklenir).
	EkArgumanlar []string
	// Gizli, pencere kurulunca gosterilmesin (Goster ile acilir).
	Gizli bool
	// TiklamaGecirgen, baslangicta fare tiklamalari alttaki pencereye gecsin.
	TiklamaGecirgen bool
	// ArkaPlan, sayfanin bos alan rengi; sifir degeri Saydam'dir.
	ArkaPlan Renk
	// GelistiriciAraclari, F12 ve sag tik menusu acik olsun (gelistirme).
	GelistiriciAraclari bool
	// TarayiciKlasoru, sabit surum WebView2 klasoru; bossa kurulu Evergreen.
	TarayiciKlasoru string
	// Dil, tarayici arayuz dili ("tr-TR"); bossa sistemin dili.
	Dil string
	// Yontem, saydamlik yontemidir (deneme; sifir degeri onerilen yontem).
	Yontem SaydamlikYontemi
	// Baslik, pencere basligi (gorunmez; Gorev Yoneticisi ve erisilebilirlik icin).
	Baslik string
	// Gunluk (bos olabilir), reddedilen ileti/izin, surec cokmesi gibi
	// olaylarin yazildigi yerdir.
	Gunluk *log.Logger
	// BelgeBetikleri (Asama 7.5), her belge olusturulurken sayfanin kendi
	// betiklerinden ONCE calisan betiklerdir (AddScriptToExecuteOnDocumentCreated;
	// iframe'lerde de calisir, betik kendisi window.top'u denetlemeli).
	BelgeBetikleri []string
	// GezintiKokenleri (Asama 7.5), bos degilse ust duzey ve iframe
	// gezintisinin izinli oldugu kokenlerdir; baska kokene (ve http(s)
	// olmayan adreslere; about:blank ve about:srcdoc haric) her gezinti
	// iptal edilir ve EngelIsleyici'ye bildirilir. Ayrica geri dongu
	// adreslerine (127.*, localhost, [::1]) izinli koken disinda giden her
	// istek (gezinti ve alt kaynak) tarayicidan cikmadan 403 ile yanitlanir:
	// gezinti iptali istegin yola cikmasini her zaman onlemiyor ve masa
	// cerezi 127.0.0.1'in her portuna gider. Yeni pencere istekleri her
	// zaman engellenir. Bos: gezinti kisitlanmaz (gelistirme komutlari
	// yabanci kokene bilerek gider).
	GezintiKokenleri []string
	// MaestroYakalamasindaGizli (bindirme): Maestro'nun KENDI ekran
	// goruntusu (ajan/ekran Yakala; kumandanin ekran_goruntusu gorevi) alinirken
	// pencere SetWindowDisplayAffinity(WDA_EXCLUDEFROMCAPTURE) ile gecici olarak
	// yakalamanin disinda tutulur (MaestroYakalamasi). Baska zaman (sahibinin
	// ekran goruntusu, ekran paylasimi) gorunur kalir.
	MaestroYakalamasindaGizli bool
}

// Engel, pencerenin engelledigi bir gezinti ya da yeni pencere istegidir.
type Engel struct {
	// Tur: "gezinti" (ust duzey), "cerceve" (iframe gezintisi), "istek"
	// (geri dongu adresine izinli koken disinda giden istek; tarayicidan
	// cikmadan 403) ya da "yeni_pencere".
	Tur   string
	Adres string
}

// gezintiIzinli, gezintinin izinli olup olmadigidir: about:blank ve
// about:srcdoc (ag istegi yok) her zaman; http(s) yalniz izinli kokene.
func gezintiIzinli(adres string, izinli map[string]bool) bool {
	a := strings.TrimSpace(adres)
	if alt := strings.ToLower(a); alt == "about:blank" || alt == "about:srcdoc" {
		return true
	}
	koken, ok := kokenNormal(a)
	return ok && izinli[koken]
}

// BolgeIletisi, sayfanin tiklanabilir bolge bildirimidir (masa_bolge
// iletisinin verisi): {"dpr": 1.25, "bolgeler": [{"x":..,"y":..,"w":..,"h":..}]}.
type BolgeIletisi struct {
	DPR      float64 `json:"dpr"`
	Bolgeler []struct {
		X float64 `json:"x"`
		Y float64 `json:"y"`
		W float64 `json:"w"`
		H float64 `json:"h"`
	} `json:"bolgeler"`
}

// EnCokBolge, kabul edilen en cok tiklanabilir bolge sayisidir.
const EnCokBolge = 32

// BolgeIletisiCoz, masa_bolge verisini cozer ve denetler: sonlu sayilar,
// pozitif boyut, en cok EnCokBolge bolge (fazlasi atilir), DPR 0,25-8.
func BolgeIletisiCoz(ham json.RawMessage) (float64, []Bolge, error) {
	var b BolgeIletisi
	if err := json.Unmarshal(ham, &b); err != nil {
		return 0, nil, fmt.Errorf("bölge iletisi çözülemedi: %w", err)
	}
	sonlu := func(v ...float64) bool {
		for _, x := range v {
			if math.IsNaN(x) || math.IsInf(x, 0) || math.Abs(x) > 1e6 {
				return false
			}
		}
		return true
	}
	if !sonlu(b.DPR) || b.DPR < 0.25 || b.DPR > 8 {
		return 0, nil, fmt.Errorf("geçersiz DPR: %v", b.DPR)
	}
	var l []Bolge
	for _, r := range b.Bolgeler {
		if len(l) >= EnCokBolge {
			break
		}
		if !sonlu(r.X, r.Y, r.W, r.H) || r.W <= 0 || r.H <= 0 {
			continue
		}
		l = append(l, Bolge{X: r.X, Y: r.Y, Genislik: r.W, Yukseklik: r.H})
	}
	return b.DPR, l, nil
}

// BolgeIzlemi, tiklanabilir bolge izleyicisinin ozetidir (tani ve sinama).
type BolgeIzlemi struct {
	// Icerde, imlec su anda bir bolgenin icinde (pencere tiklanabilir).
	Icerde bool
	// Gecis, imlecin bolgelere kac kez girip ciktigi (tiklama gecirgenligi
	// degisimi).
	Gecis int
	// Bolge, su anki bolge sayisi; Ekran, son yoklamadaki ekran dikdortgenleri.
	Bolge int
	Ekran []Dikdortgen
}

// Bolge izleyicisinin sureleri: imlec ~33 Hz okunur, cikista bolge
// BolgePayi piksel genisletilir (sinirda titresmesin).
const (
	BolgeAraligi = 30 * time.Millisecond
	BolgePayi    = 6
)

// Gezinti, bir sayfa yuklemesinin sonucudur.
type Gezinti struct {
	Basarili bool
	// HataKodu, COREWEBVIEW2_WEB_ERROR_STATUS (basariliysa 0 ya da 1).
	HataKodu int
}

// SaydamlikYontemi, ust pencerenin saydam arka plani nasil elde ettigidir.
type SaydamlikYontemi int

// Saydamlik yontemleri.
const (
	// YontemVarsayilan, onerilen yontemdir (YontemYonlendirmesiz).
	YontemVarsayilan SaydamlikYontemi = iota
	// YontemYonlendirmesiz: WS_EX_NOREDIRECTIONBITMAP; ust pencerenin kendi
	// yuzeyi yoktur, WebView2'nin DirectComposition icerigi masaustunun
	// uzerine piksel basina alfa ile bindirilir.
	YontemYonlendirmesiz
	// YontemBulanikArka: DwmEnableBlurBehindWindow (bos bolge) ile yuzeyin
	// alfa kanali etkinlestirilir.
	YontemBulanikArka
	// YontemKatmanli: WS_EX_LAYERED + LWA_ALPHA 255 bastan acik.
	YontemKatmanli
	// YontemYok: saydamlik denemesi yok (karsilastirma icin).
	YontemYok
)

func (y SaydamlikYontemi) String() string {
	switch y {
	case YontemVarsayilan:
		return "varsayilan"
	case YontemYonlendirmesiz:
		return "yonlendirmesiz"
	case YontemBulanikArka:
		return "bulanik-arka"
	case YontemKatmanli:
		return "katmanli"
	case YontemYok:
		return "yok"
	}
	return "yontem-" + strconv.Itoa(int(y))
}

// YontemAdi, adi yonteme cevirir (gelistirme komutu icin).
func YontemAdi(ad string) (SaydamlikYontemi, bool) {
	for y := YontemVarsayilan; y <= YontemYok; y++ {
		if y.String() == ad {
			return y, true
		}
	}
	return 0, false
}

// Ileti, sayfadan gelen iletidir. Sayfa
// window.chrome.webview.postMessage({t: "tur", veri: {...}}) yollar.
type Ileti struct {
	// T, iletinin turudur ({"t": ...}); nesne olmayan iletide bos.
	T string `json:"t"`
	// Veri, "veri" alani (yoksa bos).
	Veri json.RawMessage `json:"veri,omitempty"`
	// Ham, iletinin tamami (JSON).
	Ham json.RawMessage `json:"-"`
	// Kaynak, iletiyi yollayan belgenin adresi.
	Kaynak string `json:"-"`
}

// iletiCoz, sayfanin JSON iletisini cozer. Nesne olmayan ya da "t" alani
// metin olmayan ileti T bos olarak doner (Ham dolu).
func iletiCoz(ham string, kaynak string) Ileti {
	i := Ileti{Ham: json.RawMessage(ham), Kaynak: kaynak}
	var nesne struct {
		T    json.RawMessage `json:"t"`
		Veri json.RawMessage `json:"veri"`
	}
	if err := json.Unmarshal([]byte(ham), &nesne); err != nil {
		return i
	}
	var t string
	if json.Unmarshal(nesne.T, &t) == nil {
		i.T = t
	}
	if len(nesne.Veri) > 0 && string(nesne.Veri) != "null" {
		i.Veri = nesne.Veri
	}
	return i
}

// iletiKur, Go'dan sayfaya giden iletinin JSON'udur: {"t": t, "veri": veri}.
// Sayfa window.chrome.webview.addEventListener("message", e => e.data) ile
// nesne olarak alir.
func iletiKur(t string, veri any) (string, error) {
	if t == "" {
		return "", errors.New("ileti türü boş")
	}
	ham, err := json.Marshal(struct {
		T    string `json:"t"`
		Veri any    `json:"veri,omitempty"`
	}{t, veri})
	if err != nil {
		return "", fmt.Errorf("ileti kodlanamadı: %w", err)
	}
	return string(ham), nil
}

// IzinTuru, WebView2'nin izin turudur (COREWEBVIEW2_PERMISSION_KIND).
type IzinTuru int

// Izin turleri (WebView2.h sirasiyla).
const (
	IzinBilinmeyen IzinTuru = iota
	IzinMikrofon
	IzinKamera
	IzinKonum
	IzinBildirim
	IzinDigerAlgilayicilar
	IzinPanoOkuma
	IzinCokluIndirme
	IzinDosyaOkumaYazma
	IzinOtomatikOynatma
	IzinYerelYazitipleri
	IzinMIDI
	IzinPencereYonetimi
)

func (t IzinTuru) String() string {
	adlar := []string{"bilinmeyen", "mikrofon", "kamera", "konum", "bildirim", "diger-algilayicilar", "pano-okuma",
		"coklu-indirme", "dosya-okuma-yazma", "otomatik-oynatma", "yerel-yazitipleri", "midi", "pencere-yonetimi"}
	if int(t) >= 0 && int(t) < len(adlar) {
		return adlar[t]
	}
	return "izin-" + strconv.Itoa(int(t))
}

// medyaIzni, kokene bagli olarak sorusuz verilen turlerdir.
func medyaIzni(t IzinTuru) bool {
	return t == IzinMikrofon || t == IzinKamera || t == IzinOtomatikOynatma
}

// IzinIstegi, sayfanin bir izin istegi ve verilen karardir (kayit icin).
// Kararlar tarayici profiline kaydedilmez: her istek yeniden degerlendirilir.
type IzinIstegi struct {
	Adres   string   // istegi yapan icerigin adresi (WebView2 Uri)
	Koken   string   // normal bicimli koken
	Tur     IzinTuru // istenen izin
	Verildi bool     // true: izin verildi, false: reddedildi
	// Cerceve, istek bir iframe'den (ya da icindeki bir iframe'den) geldi.
	// iframe'ler kokeni ne olursa olsun hicbir izin alamaz.
	Cerceve bool
}

// kokenNormal, adresi ya da kokeni "sema://anamakine:port" bicimine cevirir
// (sema ve ana makine kucuk harf, varsayilan port acik yazilir). Kokeni
// olmayan adreslerde (about:, data:, file:) ok false doner.
func kokenNormal(adres string) (string, bool) {
	u, err := url.Parse(strings.TrimSpace(adres))
	if err != nil || u.Host == "" {
		return "", false
	}
	sema := strings.ToLower(u.Scheme)
	if sema != "http" && sema != "https" {
		return "", false
	}
	makine := strings.ToLower(u.Hostname())
	if makine == "" {
		return "", false
	}
	port := u.Port()
	if port == "" {
		port = "80"
		if sema == "https" {
			port = "443"
		}
	}
	if n, err := strconv.Atoi(port); err != nil || n <= 0 || n > 65535 {
		return "", false
	}
	return sema + "://" + net.JoinHostPort(makine, port), true
}

// GunlukAdresi (Asama 7.5 duzeltmesi), adresin gunluge yazilabilir
// bicimidir: kullanici bilgisi, sorgu ve parca atilir (bilet ve belirtec
// sorguda tasinabilir), en cok 160 bayt.
func GunlukAdresi(adres string) string {
	if u, err := url.Parse(strings.TrimSpace(adres)); err == nil {
		u.User, u.RawQuery, u.ForceQuery, u.Fragment, u.RawFragment = nil, "", false, "", ""
		adres = u.String()
	} else if i := strings.IndexAny(adres, "?#"); i >= 0 {
		adres = adres[:i]
	}
	if len(adres) > 160 {
		adres = adres[:160] + "..."
	}
	return strings.ToValidUTF8(adres, "?")
}

// kokenAdresi, adresin yalniz kokenidir (masa sayfasinin adresi gizli
// vekil onekini tasir; gunluge yalniz koken yazilir).
func kokenAdresi(adres string) string {
	if k, ok := kokenNormal(adres); ok {
		return k
	}
	return "(adres)"
}

// kokenKumesi, verilen kokenleri normal bicimde kumeler; gecersiz olani
// hata olarak doner.
func kokenKumesi(liste []string) (map[string]bool, error) {
	k := map[string]bool{}
	for _, a := range liste {
		n, ok := kokenNormal(a)
		if !ok {
			return nil, fmt.Errorf("geçersiz köken: %q (örnek: http://127.0.0.1:43123)", a)
		}
		k[n] = true
	}
	return k, nil
}

// izinKarari, izin isteginin verilip verilmeyecegidir: yalniz medya turleri
// ve yalniz izinli kokenden; kameraYok ise kamera, mikrofonYok ise mikrofon
// hicbir kokene verilmez.
func izinKarari(adres string, tur IzinTuru, izinli map[string]bool, kameraYok, mikrofonYok bool) (koken string, ver bool) {
	koken, ok := kokenNormal(adres)
	if !ok {
		return "", false
	}
	return koken, medyaIzni(tur) && izinli[koken] && !(kameraYok && tur == IzinKamera) && !(mikrofonYok && tur == IzinMikrofon)
}

// otomatikOynatmaArgumani, her pencereye eklenen tarayici anahtaridir.
const otomatikOynatmaArgumani = "--autoplay-policy=no-user-gesture-required"

// tarayiciArgumanlari, ek anahtarlari birlestirir (otomatik oynatma her
// zaman, bir kez).
func tarayiciArgumanlari(ek []string) string {
	sonuc := []string{otomatikOynatmaArgumani}
	for _, a := range ek {
		a = strings.TrimSpace(a)
		if a == "" || a == otomatikOynatmaArgumani {
			continue
		}
		sonuc = append(sonuc, a)
	}
	return strings.Join(sonuc, " ")
}

// ayarDenetle, zorunlu alanlari ve kokenleri denetler; izinli medya ve
// ileti kokenlerini doner.
func ayarDenetle(a Ayar) (medya, ileti map[string]bool, err error) {
	if a.Adres == "" {
		return nil, nil, errors.New("masa: Adres zorunlu")
	}
	if a.VeriKlasoru == "" {
		return nil, nil, errors.New("masa: VeriKlasoru zorunlu (WebView2 kullanıcı veri klasörü)")
	}
	medya, err = kokenKumesi(a.MedyaKokenleri)
	if err != nil {
		return nil, nil, err
	}
	iletiListe := a.IletiKokenleri
	if len(iletiListe) == 0 {
		if k, ok := kokenNormal(a.Adres); ok {
			iletiListe = []string{k}
		}
	}
	ileti, err = kokenKumesi(iletiListe)
	if err != nil {
		return nil, nil, err
	}
	return medya, ileti, nil
}
