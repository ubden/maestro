package protokol

import (
	"encoding/json"
	"fmt"
	"net/url"
	"strings"
	"time"
	"unicode/utf8"
)

// Bu dosya Asama 9 (ekrani gorme, fare/klavye gorevleri, kisayollar)
// eklerini tutar. Hepsi eklemelidir:
//   - eski ajan yeni gorev turlerini tanimaz ve "desteklenmiyor" ile bitirir;
//     yeni yetenekleri de bildirmez, bu yuzden yeni merkez ona bu gorevleri
//     hic gondermez (409 yetenek_yok);
//   - eski merkez yeni turleri oldugu gibi /yerel/gorev uzerinden iletir
//     (yetenek denetimi yapmaz, /yerel/ekran ucunu bilmez); yeni komut satiri
//     bu durumda ekran goruntusunu satir ici (base64) ister;
//   - GorevIstegi.Kaynak eski merkezde yok sayilir.
//
// Butun gorevler Windows servis kipinde kullanicinin oturum parcasinda
// (tepsi) yurutulur; oturum kilitliyse, baglantisizsa ya da giris masaustu
// guvenli masaustuyse (kilit ekrani, UAC) "oturum_kilitli" ile reddedilir.
// Koordinatlar her yerde SANAL MASAUSTU FIZIKSEL PIKSELIDIR (birincil
// ekranin sol ustu 0,0; solda/ustte ekran varsa eksi).

// Yeni gorev turleri.
const (
	TurEkranGoruntusu = "ekran_goruntusu"
	TurPencereler     = "pencereler"
	TurPencere        = "pencere"
	TurFare           = "fare"
	TurKlavye         = "klavye"
	TurKisayol        = "kisayol"
)

// Yeni yetenekler (bilgi.yetenekler). Ajan yalniz oturum parcasi bagliyken
// ve parca bu gorevleri yurutebiliyorsa bildirir.
const (
	YetenekEkran   = "ekran"   // ekran_goruntusu
	YetenekPencere = "pencere" // pencereler, pencere
	YetenekGirdi   = "girdi"   // fare, klavye
	YetenekKisayol = "kisayol" // kisayol
)

// GerekenYetenek, gorev turunun ajanda bulunmasi gereken yetenegidir. Bos
// donus, merkezin yetenek denetimi yapmadigi (eski) turdur.
func GerekenYetenek(tur string) string {
	switch tur {
	case TurEkranGoruntusu:
		return YetenekEkran
	case TurPencereler, TurPencere:
		return YetenekPencere
	case TurFare, TurKlavye:
		return YetenekGirdi
	case TurKisayol:
		return YetenekKisayol
	case TurTv: // Asama 10
		return YetenekTv
	case TurBildirim: // Asama 13.8
		return YetenekBildirim
	case TurTarayici: // gostererek ogretme
		return YetenekTarayici
	case TurOgeler, TurAdimlar: // 0.9.0
		return YetenekOge
	}
	return ""
}

// Asama9Turu, turun bu asamanin (oturumda calisan ekran/girdi) gorevi
// oldugunu soyler. (Asama 10'un tv turu yetenek ister ama oturumda degil,
// serviste calisir: burada sayilmaz.) Asama 13.8'in bildirim gorevi de
// oturum parcasinda calisir (tepsi balonu) ve ayni yoldan gider.
func Asama9Turu(tur string) bool {
	switch tur {
	case TurEkranGoruntusu, TurPencereler, TurPencere, TurFare, TurKlavye, TurKisayol, TurBildirim, TurTarayici, TurOgeler, TurAdimlar:
		return true
	}
	return false
}

// Asama9Yetenegi, adin bu asamanin yeteneklerinden biri oldugunu soyler.
func Asama9Yetenegi(y string) bool {
	switch y {
	case YetenekEkran, YetenekPencere, YetenekGirdi, YetenekKisayol, YetenekBildirim, YetenekTarayici, YetenekOge:
		return true
	}
	return false
}

// Yeni hata kodlari.
const (
	HataYetenekYok      = "yetenek_yok"          // merkez: ajan bu yetenegi bildirmiyor (eski surum, Linux, parca bagli degil)
	HataOturumKilitli   = "oturum_kilitli"       // oturum kilitli, bagli degil ya da giris masaustu guvenli masaustu (kilit, UAC)
	HataYukseltilmis    = "yukseltilmis_pencere" // hedef/on plan pencere yukseltilmis (yonetici) surecin; UIPI girdiyi engeller
	HataKullaniciEtkin  = "kullanici_etkin"      // sahibi bu arada fareyi ya da klavyeyi kullandi; is durduruldu
	HataGirdiMesgul     = "girdi_mesgul"         // bu oturumda baska bir girdi gorevi suruyor
	HataYasakKisayol    = "yasak_kisayol"        // akor uretilemez ya da uretilmemeli (Ctrl+Alt+Del, Win+L)
	HataPencereYok      = "pencere_yok"          // secime uyan pencere yok
	HataCokPencere      = "cok_pencere"          // secime birden cok pencere uydu; sonuc.adaylar
	HataMonitorYok      = "monitor_yok"          // istenen monitor yok
	HataSinirAsildi     = "sinir_asildi"         // metin, olay sayisi, sure ya da boyut siniri asildi
	HataGoruntuBuyuk    = "goruntu_buyuk"        // goruntu satir ici sinirdan buyuk ve yukleme adresi yok
	HataOdakDegisti     = "odak_degisti"         // yazarken on plan pencere degisti; yazma durduruldu
	HataDegisticiBasili = "degistirici_basili"   // gorev baslarken Ctrl/Alt/Shift/Win basili (takili ya da sahibi basiyor)
	HataKabukPenceresi  = "kabuk_penceresi"      // masaustu/gorev cubugu kapatilamaz, tasinamaz
	// HataKorunanPencere (0.7.11): fare/klavye gorevinin hedefi Maestro'nun kendi onay yuzeyi (masa penceresi, konsol
	// sekmesi): Maestro kendi onay kartina tiklayamasin / Enter basamasin.
	HataKorunanPencere = "korunan_pencere"
)

// Ekran goruntusunun satir ici (base64) sinirlari.
const (
	VarsayilanSatirIciSiniri = 256 << 10 // url varken bu boyuttan kucuk goruntu satir ici doner (bayt)
	EnCokSatirIciSiniri      = 640 << 10 // base64 + JSON bir WebSocket cercevesine (1 MiB) sigar
)

// Kullanici girdisi kurallari (fare ve klavye gorevlerinde
// kullanici_girdisi): gorev surerken sahibi fareyi ya da klavyeyi kullanirsa.
const (
	KullaniciIptal  = "iptal"  // is durur, basili tuslar/dugmeler birakilir, kullanici_etkin doner
	KullaniciBildir = "bildir" // is surer; sonuc.kullanici etkinligi bildirir
)

// Dikdortgen, sanal masaustu fiziksel piksel dikdortgenidir; sol+genislik ve
// ust+yukseklik dahil degildir.
type Dikdortgen struct {
	Sol       int `json:"sol"`
	Ust       int `json:"ust"`
	Genislik  int `json:"genislik"`
	Yukseklik int `json:"yukseklik"`
}

// Bos, alani olmayan dikdortgendir.
func (d Dikdortgen) Bos() bool { return d.Genislik <= 0 || d.Yukseklik <= 0 }

// Sag ve Alt, dahil olmayan kenarlardir.
func (d Dikdortgen) Sag() int { return d.Sol + d.Genislik }
func (d Dikdortgen) Alt() int { return d.Ust + d.Yukseklik }

// Kesisim, iki dikdortgenin ortak bolgesidir (yoksa bos).
func (d Dikdortgen) Kesisim(o Dikdortgen) Dikdortgen {
	sol, ust := max(d.Sol, o.Sol), max(d.Ust, o.Ust)
	sag, alt := min(d.Sag(), o.Sag()), min(d.Alt(), o.Alt())
	if sag <= sol || alt <= ust {
		return Dikdortgen{}
	}
	return Dikdortgen{sol, ust, sag - sol, alt - ust}
}

// Icinde, noktanin dikdortgende oldugunu soyler.
func (d Dikdortgen) Icinde(x, y int) bool {
	return !d.Bos() && x >= d.Sol && x < d.Sag() && y >= d.Ust && y < d.Alt()
}

func (d Dikdortgen) String() string {
	return fmt.Sprintf("%d,%d %dx%d", d.Sol, d.Ust, d.Genislik, d.Yukseklik)
}

// Nokta, sanal masaustu pikselidir.
type Nokta struct {
	X int `json:"x"`
	Y int `json:"y"`
}

// Monitor, bir ekrandir. No 1'den baslar ve monitorleri soldan saga (esitse
// yukaridan asagi) sayar; Windows'un "Ekran 1/2" numarasiyla ayni olmayabilir.
type Monitor struct {
	No       int        `json:"no"`
	Ad       string     `json:"ad,omitempty"` // \\.\DISPLAY1
	Bolge    Dikdortgen `json:"bolge"`
	Calisma  Dikdortgen `json:"calisma"` // gorev cubugu disi
	DPI      int        `json:"dpi"`
	Olcek    float64    `json:"olcek"` // DPI/96: 1, 1.25, 1.5, 2...
	Birincil bool       `json:"birincil,omitempty"`
}

// PencereBilgisi, ust duzey bir penceredir.
type PencereBilgisi struct {
	// Tutamac, pencere tutamacidir ("0x1a2b3c"); ayni oturumda pencere
	// kapanana dek gecerlidir.
	Tutamac      string     `json:"tutamac"`
	Baslik       string     `json:"baslik"`
	Sinif        string     `json:"sinif,omitempty"`
	Surec        string     `json:"surec,omitempty"` // imaj adi: notepad.exe
	PID          uint32     `json:"pid,omitempty"`
	Bolge        Dikdortgen `json:"bolge"` // gorunen cerceve (DWM), sanal masaustu px
	Monitor      int        `json:"monitor,omitempty"`
	Kucultulmus  bool       `json:"kucultulmus,omitempty"`
	Buyutulmus   bool       `json:"buyutulmus,omitempty"`
	OnPlan       bool       `json:"on_plan,omitempty"`
	Yukseltilmis bool       `json:"yukseltilmis,omitempty"` // butunluk duzeyi parcanin ustunde (yonetici)
	// Uygulama, pencerenin Alt+Tab'da ve gorev cubugunda gorunen bir
	// uygulama penceresi oldugunu soyler (listeleme varsayilan olarak yalniz bunlari verir).
	Uygulama bool `json:"uygulama,omitempty"`
	// Sahipli, pencerenin baska bir pencereye bagli oldugunu soyler (iletisim
	// kutusu, menu). Yalniz ajanin icinde kullanilir, disari yazilmaz.
	Sahipli bool `json:"-"`
}

// KullaniciEtkinligi, gorev surerken sahibinin fare/klavye kullanimidir.
// Tus icerigi hicbir zaman kaydedilmez; yalniz "oldu mu".
type KullaniciEtkinligi struct {
	Fare   bool `json:"fare,omitempty"`
	Klavye bool `json:"klavye,omitempty"`
	// IlkMs, gorev basindan ilk etkinlige gecen suredir (yoksa yazilmaz).
	IlkMs int64 `json:"ilk_ms,omitempty"`
}

// Var, herhangi bir etkinlik oldugunu soyler.
func (k *KullaniciEtkinligi) Var() bool { return k != nil && (k.Fare || k.Klavye) }

// --- ekran_goruntusu ---

// Ekran alanlari.
const (
	AlanHepsi   = "hepsi"   // butun sanal masaustu (varsayilan)
	AlanMonitor = "monitor" // EkranArg.Monitor
	AlanPencere = "pencere" // on plan penceresinin gorunen cercevesi
	AlanBolge   = "bolge"   // EkranArg.Bolge
)

// Goruntu bicimleri.
const (
	BicimPNG  = "png"
	BicimJPEG = "jpeg"
)

// EkranArg, ekran_goruntusu gorevinin argumanidir.
type EkranArg struct {
	Alan    string      `json:"alan,omitempty"`
	Monitor int         `json:"monitor,omitempty"`
	Bolge   *Dikdortgen `json:"bolge,omitempty"`
	// Olcek (0 < olcek <= 1; 0: 1) ve EnBuyuk (uzun kenar en cok bu kadar
	// piksel; 0: sinirsiz) birlikte verilirse kucuk olani gecer.
	Olcek   float64 `json:"olcek,omitempty"`
	EnBuyuk int     `json:"en_buyuk,omitempty"`
	Bicim   string  `json:"bicim,omitempty"`  // png (varsayilan) | jpeg
	Kalite  int     `json:"kalite,omitempty"` // jpeg 1-100 (0: 85)
	Imlec   bool    `json:"imlec,omitempty"`  // imleci goruntuye ciz
	// URL, merkezin verdigi hazir imzali PUT adresidir. Goruntu
	// SatirIciSiniri'ndan buyukse buraya yuklenir; bossa ya da goruntu
	// kucukse sonuc.veri'de base64 doner.
	URL            string `json:"url,omitempty"`
	SatirIciSiniri int    `json:"satir_ici_siniri,omitempty"` // bayt; 0: 256 KiB, en cok 640 KiB
	Oturum         string `json:"oturum,omitempty"`
}

// EkranSonuc, ekran_goruntusu gorevinin sonucudur (merkez /yerel/ekran'da
// Nesne ve Yol alanlarini ekler, Veri'yi kaldirir).
//
// Goruntu pikselinden sanal masaustu pikseline cevirme:
//
//	x_sanal = bolge.sol + floor((x + 0.5) * bolge.genislik / genislik)
//	y_sanal = bolge.ust + floor((y + 0.5) * bolge.yukseklik / yukseklik)
type EkranSonuc struct {
	Zaman      time.Time       `json:"zaman"`
	SureMs     int64           `json:"sure_ms"`
	Alan       string          `json:"alan"`
	Monitor    int             `json:"monitor,omitempty"`
	Bolge      Dikdortgen      `json:"bolge"`
	Genislik   int             `json:"genislik"`
	Yukseklik  int             `json:"yukseklik"`
	Olcek      float64         `json:"olcek"`
	Bicim      string          `json:"bicim"`
	Boyut      int64           `json:"boyut"`
	Sha256     string          `json:"sha256"`
	Imlec      *Nokta          `json:"imlec,omitempty"` // imlecin sanal px konumu (okunabildiyse)
	SanalEkran Dikdortgen      `json:"sanal_ekran"`
	Monitorler []Monitor       `json:"monitorler"`
	OnPlan     *PencereBilgisi `json:"on_plan,omitempty"`
	SatirIci   bool            `json:"satir_ici,omitempty"`
	Veri       string          `json:"veri,omitempty"` // base64 (yalniz satir ici)
	Yuklendi   bool            `json:"yuklendi,omitempty"`

	// Merkezin ekledikleri (/yerel/ekran).
	Nesne          *AktarimNesnesi `json:"nesne,omitempty"`
	Yol            string          `json:"yol,omitempty"`
	VeriKaldirildi bool            `json:"veri_kaldirildi,omitempty"`
}

// GoruntudenSanala, goruntu pikselini (x, y) sanal masaustu pikseline cevirir.
func (s *EkranSonuc) GoruntudenSanala(x, y int) Nokta {
	return Nokta{X: olcekle(s.Bolge.Sol, x, s.Bolge.Genislik, s.Genislik), Y: olcekle(s.Bolge.Ust, y, s.Bolge.Yukseklik, s.Yukseklik)}
}

func olcekle(koken, p, kaynak, hedef int) int {
	if hedef <= 0 || kaynak <= 0 {
		return koken + p
	}
	// floor((p + 0.5) * kaynak / hedef), tamsayi aritmetigiyle (eksi p dahil).
	pay := (2*int64(p) + 1) * int64(kaynak)
	payda := 2 * int64(hedef)
	q := pay / payda
	if pay%payda != 0 && (pay < 0) != (payda < 0) {
		q--
	}
	return koken + int(q)
}

// EkranIstegi, POST /yerel/ekran govdesidir (yanit akislidir).
type EkranIstegi struct {
	Ajan string   `json:"ajan"`
	Arg  EkranArg `json:"arg"`
	// Yol, goruntunun merkezin diskine yazilacagi mutlak yoldur (dosya ya da
	// klasor: var olan ya da ayiracla biten). Bossa goruntu S3'te kalir (24
	// saat; sonuc.nesne) ya da satir ici donerse sonuc.veri'de gelir.
	Yol          string `json:"yol,omitempty"`
	UstuneYaz    bool   `json:"ustune_yaz,omitempty"`
	Kaynak       string `json:"kaynak,omitempty"`
	ZamanAsimiSn int    `json:"zaman_asimi_sn,omitempty"`
}

// --- pencereler ---

// PencerelerArg, pencereler gorevinin argumanidir.
type PencerelerArg struct {
	// Hepsi, uygulama penceresi olmayan gorunur pencereleri de verir.
	Hepsi  bool   `json:"hepsi,omitempty"`
	Oturum string `json:"oturum,omitempty"`
}

// PencerelerSonuc, pencereler gorevinin sonucudur (pencereler Z sirasiyla:
// en ustteki once).
type PencerelerSonuc struct {
	Pencereler []PencereBilgisi `json:"pencereler"`
	Monitorler []Monitor        `json:"monitorler"`
	SanalEkran Dikdortgen       `json:"sanal_ekran"`
	OnPlan     string           `json:"on_plan,omitempty"` // tutamac
}

// --- pencere ---

// Pencere islemleri.
const (
	PencereOdakla         = "odakla"
	PencereKucult         = "kucult"
	PencereBuyut          = "buyut"
	PencereGeri           = "geri" // eski boyutuna (restore)
	PencereKapat          = "kapat"
	PencereTasi           = "tasi"  // x, y (ve istege bagli genislik, yukseklik): gorunen cercevenin sol ustu
	PencereBoyut          = "boyut" // genislik, yukseklik
	PencereMonitor        = "monitor"
	PencereSonrakiMonitor = "sonraki_monitor"
	PencereOncekiMonitor  = "onceki_monitor"
	PencereYaslaSol       = "yasla_sol"
	PencereYaslaSag       = "yasla_sag"
	PencereYaslaUst       = "yasla_ust"
	PencereYaslaAlt       = "yasla_alt"
)

// PencereIslemleri, gecerli islem adlaridir.
var PencereIslemleri = []string{PencereOdakla, PencereKucult, PencereBuyut, PencereGeri, PencereKapat, PencereTasi, PencereBoyut,
	PencereMonitor, PencereSonrakiMonitor, PencereOncekiMonitor, PencereYaslaSol, PencereYaslaSag, PencereYaslaUst, PencereYaslaAlt}

// PencereSecici, islemin uygulanacagi pencereyi secer. Hicbiri verilmezse
// on plan penceresi secilir. Tutamac verilirse yalniz o; degilse surec (imaj
// adi, ".exe" olmadan da) ve baslik (icinde gecen; * ve ? joker; buyuk/kucuk
// harf ve Turkce harf duyarsiz) birlikte uyanlar. Birden cok uyarsa ve
// biri on plandaysa o; degilse cok_pencere (sonuc.adaylar).
type PencereSecici struct {
	Tutamac string `json:"tutamac,omitempty"`
	Baslik  string `json:"baslik,omitempty"`
	Surec   string `json:"surec,omitempty"`
}

// Bos, secicinin hicbir alan tasimadigini soyler.
func (s PencereSecici) Bos() bool {
	return strings.TrimSpace(s.Tutamac) == "" && strings.TrimSpace(s.Baslik) == "" && strings.TrimSpace(s.Surec) == ""
}

// PencereArg, pencere gorevinin argumanidir.
type PencereArg struct {
	PencereSecici
	Islem     string `json:"islem"`
	X         *int   `json:"x,omitempty"`
	Y         *int   `json:"y,omitempty"`
	Genislik  int    `json:"genislik,omitempty"`
	Yukseklik int    `json:"yukseklik,omitempty"`
	Monitor   int    `json:"monitor,omitempty"`
	Oturum    string `json:"oturum,omitempty"`
}

// Yontemler (sonuc.yontem): islemin hangi yolla yapildigi.
const (
	YontemAPI     = "api"     // Windows API (SetWindowPos, ShowWindow, Core Audio...)
	YontemKisayol = "kisayol" // klavye akoru uretildi (API olmadi ya da yok)
	YontemTus     = "tus"     // tek tus (medya tuslari)
)

// PencereSonuc, pencere gorevinin sonucudur.
type PencereSonuc struct {
	Islem   string           `json:"islem"`
	Yontem  string           `json:"yontem"`
	Pencere *PencereBilgisi  `json:"pencere,omitempty"` // islemden sonraki durum (kapatilmadiysa)
	OnPlan  *PencereBilgisi  `json:"on_plan,omitempty"`
	Adaylar []PencereBilgisi `json:"adaylar,omitempty"` // cok_pencere
	Not     string           `json:"not,omitempty"`
}

// --- fare ---

// Fare islemleri.
const (
	FareTasi     = "tasi"
	FareTikla    = "tikla"
	FareCift     = "cift" // cift tik (sol)
	FareSag      = "sag"  // sag tik
	FareOrta     = "orta" // orta tik
	FareBas      = "bas"
	FareBirak    = "birak"
	FareSurukle  = "surukle"
	FareTekerlek = "tekerlek"
)

// FareIslemleri, gecerli islem adlaridir.
var FareIslemleri = []string{FareTasi, FareTikla, FareCift, FareSag, FareOrta, FareBas, FareBirak, FareSurukle, FareTekerlek}

// FareArg, fare gorevinin argumanidir. X/Y verilmezse islem imlecin
// bulundugu yerde yapilir; Goreli ise X/Y imlece gore farktir.
type FareArg struct {
	Islem  string `json:"islem"`
	X      *int   `json:"x,omitempty"`
	Y      *int   `json:"y,omitempty"`
	Goreli bool   `json:"goreli,omitempty"`
	Dugme  string `json:"dugme,omitempty"` // sol (varsayilan) | sag | orta
	Sayi   int    `json:"sayi,omitempty"`  // tikla: 1-3
	// HedefX/HedefY, surukle'nin bitis noktasidir (mutlak; Goreli ise fark).
	HedefX *int `json:"hedef_x,omitempty"`
	HedefY *int `json:"hedef_y,omitempty"`
	// SureMs, tasima ve suruklemenin suresidir (ara noktalarla; 0: varsayilan).
	SureMs int `json:"sure_ms,omitempty"`
	// Dikey (arti: yukari) ve Yatay (arti: saga), tekerlek centigidir.
	Dikey int `json:"dikey,omitempty"`
	Yatay int `json:"yatay,omitempty"`
	// KullaniciGirdisi: iptal | bildir (bossa surukle iptal, digerleri bildir).
	KullaniciGirdisi string `json:"kullanici_girdisi,omitempty"`
	Oturum           string `json:"oturum,omitempty"`
}

// FareSonuc, fare gorevinin sonucudur.
type FareSonuc struct {
	Islem      string              `json:"islem"`
	Konum      Nokta               `json:"konum"`             // islemden sonra imlec
	Pencere    *PencereBilgisi     `json:"pencere,omitempty"` // islem noktasindaki pencere
	OlaySayisi int                 `json:"olay_sayisi"`
	Kullanici  *KullaniciEtkinligi `json:"kullanici,omitempty"`
	Not        string              `json:"not,omitempty"`
}

// --- klavye ---

// Klavye islemleri.
const (
	KlavyeYaz = "yaz"
	KlavyeTus = "tus"
)

// KlavyeArg, klavye gorevinin argumanidir.
//
// Metin GIZLIDIR: merkez, ajan ve oturum parcasi metni hicbir gunluge,
// sonuca ya da diske yazmaz (parola olabilir); yalniz uzunlugu ve
// "metin_gizli" isareti kaydedilir.
type KlavyeArg struct {
	Islem string `json:"islem"`
	Metin string `json:"metin,omitempty"`
	// Tuslar, ayni anda basilan akordur (["ctrl","shift","esc"]); tek
	// dizgede "ctrl+shift+esc" de olur.
	Tuslar    []string `json:"tuslar,omitempty"`
	Tekrar    int      `json:"tekrar,omitempty"`     // tus: akor kac kez (1-50)
	GecikmeMs int      `json:"gecikme_ms,omitempty"` // yaz: karakter basina bekleme (0-200)
	// KullaniciGirdisi: iptal | bildir (bossa yaz iptal, tus bildir).
	KullaniciGirdisi string `json:"kullanici_girdisi,omitempty"`
	// TakilanlariBirak, gorev baslarken basili gorunen degistiricileri
	// (Ctrl, Alt, Shift, Win) once birakir; vermezse degistirici_basili.
	TakilanlariBirak bool   `json:"takilanlari_birak,omitempty"`
	Oturum           string `json:"oturum,omitempty"`
}

// KlavyeSonuc, klavye gorevinin sonucudur. Yazilan metin icermez.
type KlavyeSonuc struct {
	Islem      string              `json:"islem"`
	Karakter   int                 `json:"karakter,omitempty"` // yaz: yazilan karakter (rune) sayisi
	OlaySayisi int                 `json:"olay_sayisi"`
	Tuslar     []string            `json:"tuslar,omitempty"`  // tus: normal adlar
	Pencere    *PencereBilgisi     `json:"pencere,omitempty"` // girdinin gittigi on plan pencere
	Kullanici  *KullaniciEtkinligi `json:"kullanici,omitempty"`
	Birakilan  []string            `json:"birakilan,omitempty"` // gorev baslarken birakilan takili degistiriciler
	SureMs     int64               `json:"sure_ms"`
}

// --- kisayol ---

// Kisayol adlari.
const (
	KisayolMasaustuGoster     = "masaustu_goster"
	KisayolGorevGorunumu      = "gorev_gorunumu"
	KisayolUygulamaDegistir   = "uygulama_degistir"
	KisayolSonrakiMonitor     = "pencere_sonraki_monitor"
	KisayolOncekiMonitor      = "pencere_onceki_monitor"
	KisayolTamEkran           = "pencere_tam_ekran"
	KisayolPencereKucult      = "pencere_kucult"
	KisayolPencereKapat       = "pencere_kapat"
	KisayolMedyaOynatDuraklat = "medya_oynat_duraklat"
	KisayolMedyaSonraki       = "medya_sonraki"
	KisayolMedyaOnceki        = "medya_onceki"
	KisayolSesAc              = "ses_ac"
	KisayolSesKis             = "ses_kis"
	KisayolSesSessiz          = "ses_sessiz"
	KisayolSesAyarla          = "ses_ayarla"
	KisayolSesDurum           = "ses_durum"
	KisayolParlaklik          = "parlaklik"
	KisayolPanoOku            = "pano_oku"
	KisayolPanoYaz            = "pano_yaz"
	KisayolEkranKapat         = "ekran_kapat"
	KisayolUygulamaAc         = "uygulama_ac"
	// KisayolAdresAc (0.7.11): varsayilan tarayicida YALNIZ http/https adres acar (AdresDenetle). uygulama_ac'tan
	// dar: program, belge, dosya ya da baska sema acilamaz; arguman yoktur.
	KisayolAdresAc = "adres_ac"
	// KisayolMasaAc (0.7.22, 2026-12-03 gece): oturumdaki Maestro masa penceresini acar (tepsi "Pencereyi aç" ile ayni;
	// masa izni kapaliysa pencere acilmaz). Panel "Ana PC'ye geç" dendiginde pencere kapaliysa bununla acar. Arguman yok.
	KisayolMasaAc = "masa_ac"
)

// KisayolAdlari, gecerli kisayol adlaridir (komut satiri ve belgeler icin sirali).
var KisayolAdlari = []string{
	KisayolMasaustuGoster, KisayolGorevGorunumu, KisayolUygulamaDegistir, KisayolSonrakiMonitor, KisayolOncekiMonitor,
	KisayolTamEkran, KisayolPencereKucult, KisayolPencereKapat, KisayolMedyaOynatDuraklat, KisayolMedyaSonraki,
	KisayolMedyaOnceki, KisayolSesAc, KisayolSesKis, KisayolSesSessiz, KisayolSesAyarla, KisayolSesDurum,
	KisayolParlaklik, KisayolPanoOku, KisayolPanoYaz, KisayolEkranKapat, KisayolUygulamaAc, KisayolAdresAc,
	KisayolMasaAc,
}

// EnCokAdres, adres_ac adresinin en cok bayt uzunlugudur.
const EnCokAdres = 2048

// AdresDenetle, adres_ac'in kabul ettigi adresi denetler: yalniz http ya da https, makine adi var, kullanici adi/parola
// yok, bosluk ve denetim karakteri yok, en cok EnCokAdres bayt, gecerli UTF-8. Kabuk yorumlamasi hic yoktur (ajan adresi
// ShellExecute'a tek parca, argumansiz verir); bu denetim adresin bir program ya da dosya acmasini (file:, javascript:,
// ms-*:, \\sunucu\pay, C:\...) onler. Doner: nil ya da Turkce neden.
func AdresDenetle(s string) error {
	if s == "" {
		return fmt.Errorf("adres boş")
	}
	if len(s) > EnCokAdres || !utf8.ValidString(s) {
		return fmt.Errorf("adres en çok %d bayt geçerli UTF-8 olmalı", EnCokAdres)
	}
	for _, r := range s {
		if r <= 0x20 || r == 0x7f || (r >= 0x80 && r <= 0x9f) || r == '\\' || r == '"' || r == '\'' || r == '`' || r == '<' || r == '>' {
			return fmt.Errorf("adreste boşluk, tırnak, ters bölü ya da denetim karakteri olamaz")
		}
	}
	u, err := url.Parse(s)
	if err != nil {
		return fmt.Errorf("adres çözümlenemedi")
	}
	if sema := strings.ToLower(u.Scheme); sema != "http" && sema != "https" {
		return fmt.Errorf("yalnız http ya da https adres açılır (%q)", kisalt(u.Scheme, 20))
	}
	if !strings.HasPrefix(strings.ToLower(s), strings.ToLower(u.Scheme)+"://") {
		return fmt.Errorf("adres http:// ya da https:// ile başlamalı")
	}
	if u.User != nil {
		return fmt.Errorf("adreste kullanıcı adı ya da parola olamaz")
	}
	if u.Hostname() == "" || u.Opaque != "" {
		return fmt.Errorf("adreste makine adı yok")
	}
	return nil
}

// Pano sinirlari.
const (
	EnCokPano = 64 << 10 // pano_oku/pano_yaz: en cok bayt (UTF-8)
)

// KisayolArg, kisayol gorevinin argumanidir.
type KisayolArg struct {
	Ad string `json:"ad"`
	// Deger: ses_ayarla seviyesi (0-100), ses_ac/ses_kis adimi (1-100; 0:
	// 10), parlaklik (0-100; verilmezse yalniz okunur).
	Deger *int `json:"deger,omitempty"`
	// Sessiz: ses_sessiz icin true/false; verilmezse tersine cevirir.
	Sessiz *bool `json:"sessiz,omitempty"`
	// Yon: uygulama_degistir icin sonraki (varsayilan) | onceki.
	Yon string `json:"yon,omitempty"`
	// Metin: pano_yaz icerigi. GIZLIDIR (klavye metni gibi): gunluge ve
	// sonuca yazilmaz.
	Metin string `json:"metin,omitempty"`
	// Hedef ve HedefArg: uygulama_ac icin program adi/yolu ya da adres ve argumanlari.
	Hedef    string `json:"hedef,omitempty"`
	HedefArg string `json:"hedef_arg,omitempty"`
	Oturum   string `json:"oturum,omitempty"`
}

// SesDurumu, varsayilan cikis aygitinin ses durumudur.
type SesDurumu struct {
	Seviye int  `json:"seviye"` // 0-100
	Sessiz bool `json:"sessiz"`
}

// KisayolSonuc, kisayol gorevinin sonucudur.
type KisayolSonuc struct {
	Ad        string          `json:"ad"`
	Yontem    string          `json:"yontem"`
	Not       string          `json:"not,omitempty"`
	Ses       *SesDurumu      `json:"ses,omitempty"`
	OnPlan    *PencereBilgisi `json:"on_plan,omitempty"` // islemden sonraki on plan penceresi
	Pencere   *PencereBilgisi `json:"pencere,omitempty"` // islemin uygulandigi pencere
	Parlaklik *int            `json:"parlaklik,omitempty"`
	// Pano, pano_oku sonucudur. Merkez bunu yalniz isteyen cagirana iletir;
	// diske ve GET /yerel/gorev yanitina yazmaz (pano_gizli).
	Pano      *string `json:"pano,omitempty"`
	PanoGizli bool    `json:"pano_gizli,omitempty"`
	Uzunluk   int     `json:"uzunluk,omitempty"` // pano_oku/pano_yaz: karakter sayisi
	PID       uint32  `json:"pid,omitempty"`     // uygulama_ac
}

// --- merkezde kullanim kaydi ---

// KullanimKaydi, merkezin kullanim.jsonl dosyasindaki satirdir: ekran ve
// girdi gorevlerinin kim/ne zaman/hangi ajan/ne ozeti. Piksel, yazilan metin
// ve pano icerigi BULUNMAZ.
type KullanimKaydi struct {
	Zaman  time.Time `json:"zaman"`
	Olay   string    `json:"olay"` // basladi | bitti
	Gorev  string    `json:"gorev,omitempty"`
	Ajan   string    `json:"ajan"`
	AjanAd string    `json:"ajan_ad,omitempty"`
	Tur    string    `json:"tur"`
	Ozet   string    `json:"ozet"`
	Kaynak string    `json:"kaynak,omitempty"`
	Kod    *int      `json:"kod,omitempty"`
	Hata   string    `json:"hata,omitempty"`
	// Gizli, ozetin gizli bir metin (yazilan metin, pano) iceren bir istegi
	// anlattigini soyler; metnin kendisi yoktur.
	Gizli bool `json:"metin_gizli,omitempty"`
}

// KullanimOzeti, Asama 9 gorev argumaninin gunluge yazilabilir, GIZLI METIN
// ICERMEYEN ozetidir. gizli, argumanda gizli metin (klavye yaz, pano_yaz)
// oldugunu soyler. Bozuk arguman icin "(bozuk argüman)" doner.
func KullanimOzeti(tur string, arg json.RawMessage) (ozet string, gizli bool) {
	bozuk := "(bozuk argüman)"
	coz := func(v any) bool { return len(arg) == 0 || json.Unmarshal(arg, v) == nil }
	switch tur {
	case TurEkranGoruntusu:
		var a EkranArg
		if !coz(&a) {
			return bozuk, false
		}
		alan := a.Alan
		if alan == "" {
			alan = AlanHepsi
		}
		switch alan {
		case AlanMonitor:
			alan = fmt.Sprintf("monitör %d", a.Monitor)
		case AlanBolge:
			if a.Bolge != nil {
				alan = "bölge " + a.Bolge.String()
			}
		case AlanPencere:
			alan = "ön plan penceresi"
		case AlanHepsi:
			alan = "bütün ekran"
		}
		s := alan
		if a.Olcek > 0 && a.Olcek < 1 {
			s += fmt.Sprintf(", ölçek %.2f", a.Olcek)
		}
		if a.EnBuyuk > 0 {
			s += fmt.Sprintf(", en çok %d px", a.EnBuyuk)
		}
		if a.Bicim != "" {
			s += ", " + a.Bicim
		}
		if a.Imlec {
			s += ", imleçli"
		}
		return s, false
	case TurPencereler:
		var a PencerelerArg
		if !coz(&a) {
			return bozuk, false
		}
		if a.Hepsi {
			return "pencere listesi (hepsi)", false
		}
		return "pencere listesi", false
	case TurPencere:
		var a PencereArg
		if !coz(&a) {
			return bozuk, false
		}
		s := a.Islem + " " + seciciOzeti(a.PencereSecici)
		switch a.Islem {
		case PencereTasi:
			if a.X != nil && a.Y != nil {
				s += fmt.Sprintf(" → (%d,%d)", *a.X, *a.Y)
			}
			if a.Genislik > 0 || a.Yukseklik > 0 {
				s += fmt.Sprintf(" %dx%d", a.Genislik, a.Yukseklik)
			}
		case PencereBoyut:
			s += fmt.Sprintf(" %dx%d", a.Genislik, a.Yukseklik)
		case PencereMonitor:
			s += fmt.Sprintf(" → monitör %d", a.Monitor)
		}
		return s, false
	case TurFare:
		var a FareArg
		if !coz(&a) {
			return bozuk, false
		}
		s := a.Islem
		if a.Dugme != "" {
			s += " " + a.Dugme
		}
		if a.X != nil && a.Y != nil {
			k := "(%d,%d)"
			if a.Goreli {
				k = "göreli (%+d,%+d)"
			}
			s += " " + fmt.Sprintf(k, *a.X, *a.Y)
		}
		if a.Islem == FareSurukle && a.HedefX != nil && a.HedefY != nil {
			s += fmt.Sprintf(" → (%d,%d)", *a.HedefX, *a.HedefY)
		}
		if a.Islem == FareTekerlek {
			s += fmt.Sprintf(" dikey %d yatay %d", a.Dikey, a.Yatay)
		}
		if a.Sayi > 1 {
			s += fmt.Sprintf(" ×%d", a.Sayi)
		}
		return s, false
	case TurKlavye:
		var a KlavyeArg
		if !coz(&a) {
			return bozuk, false
		}
		switch a.Islem {
		case KlavyeYaz:
			return fmt.Sprintf("yaz: %d karakter (metin gizli)", utf8.RuneCountInString(a.Metin)), true
		case KlavyeTus:
			s := "tuş: " + strings.Join(a.Tuslar, "+")
			if a.Tekrar > 1 {
				s += fmt.Sprintf(" ×%d", a.Tekrar)
			}
			return s, false
		}
		return a.Islem, a.Metin != ""
	case TurKisayol:
		var a KisayolArg
		if !coz(&a) {
			return bozuk, false
		}
		s := a.Ad
		switch a.Ad {
		case KisayolPanoYaz:
			return fmt.Sprintf("%s: %d karakter (metin gizli)", a.Ad, utf8.RuneCountInString(a.Metin)), true
		case KisayolUygulamaAc:
			s += " " + kisalt(a.Hedef, 80)
		case KisayolAdresAc:
			// 2026-12-01 (firlatma): adresin sorgusu ve parcasi (belirtec
			// tasiyabilir) kayda yazilmaz; tv baglanti ile ayni kural.
			s += " " + baglantiOzeti(a.Hedef)
		case KisayolUygulamaDegistir:
			if a.Yon != "" {
				s += " " + a.Yon
			}
		case KisayolSesSessiz:
			if a.Sessiz != nil {
				s += fmt.Sprintf(" %v", *a.Sessiz)
			}
		}
		if a.Deger != nil {
			s += fmt.Sprintf(" %d", *a.Deger)
		}
		return s, a.Metin != ""
	case TurTv:
		return TvOzeti(arg)
	case TurBildirim:
		var a BildirimArg
		if !coz(&a) {
			return bozuk, false
		}
		return fmt.Sprintf("bildirim: %d karakter", utf8.RuneCountInString(a.Metin)), false
	case TurTarayici: // gostererek ogretme
		return TarayiciOzeti(arg)
	case TurOgeler:
		var a OgelerArg
		if !coz(&a) {
			return bozuk, false
		}
		s := "ögeler " + seciciOzeti(a.PencereSecici)
		if a.Ara != "" {
			s += " ~" + kisalt(a.Ara, 40)
		}
		return s, false
	case TurAdimlar:
		var a AdimlarArg
		if !coz(&a) {
			return bozuk, false
		}
		return adimlarOzeti(a)
	}
	return tur, false
}

func seciciOzeti(s PencereSecici) string {
	var p []string
	if s.Tutamac != "" {
		p = append(p, "tutamaç "+kisalt(s.Tutamac, 24))
	}
	if s.Surec != "" {
		p = append(p, "süreç "+kisalt(s.Surec, 40))
	}
	if s.Baslik != "" {
		p = append(p, "başlık ~"+kisalt(s.Baslik, 40))
	}
	if len(p) == 0 {
		return "(ön plan)"
	}
	return "(" + strings.Join(p, ", ") + ")"
}

func kisalt(s string, n int) string {
	s = strings.Join(strings.Fields(s), " ")
	if r := []rune(s); len(r) > n {
		return string(r[:n]) + "…"
	}
	return s
}

// GizliAlanlariKaldir, Asama 9 gorev sonucundan saklanmamasi gereken
// alanlari (ekran goruntusunun pikselleri, pano icerigi) cikarir. Degisiklik
// olmadiysa ham sonucu aynen dondurur; ikinci donus degeri bir sey
// cikarilip cikarilmadigidir.
func GizliAlanlariKaldir(tur string, ham json.RawMessage) (json.RawMessage, bool) {
	if len(ham) == 0 {
		return ham, false
	}
	var m map[string]json.RawMessage
	if json.Unmarshal(ham, &m) != nil {
		return ham, false
	}
	degisti := false
	switch tur {
	case TurEkranGoruntusu:
		if _, var_ := m["veri"]; var_ {
			delete(m, "veri")
			m["veri_kaldirildi"] = json.RawMessage("true")
			degisti = true
		}
	case TurKisayol:
		if _, var_ := m["pano"]; var_ {
			delete(m, "pano")
			m["pano_gizli"] = json.RawMessage("true")
			degisti = true
		}
	case TurTv: // Asama 10: televizyonun ekran goruntusu (sonuc.ekran.veri)
		degisti = tvGizliKaldir(m)
	case TurOgeler, TurAdimlar:
		degisti = ogeGizliKaldir(tur, m)
	}
	if !degisti {
		return ham, false
	}
	yeni, err := json.Marshal(m)
	if err != nil {
		return ham, false
	}
	return yeni, true
}
