package masadenet

import (
	"errors"
	"fmt"
	"math"
	"slices"
	"strings"
	"time"
	"unicode"
	"unicode/utf8"

	"github.com/ubden/maestro/protokol"
)

// Bu dosya denetleyicinin saf durum makinesidir: (durum, olay) → (yeni
// durum, eylemler). Hicbir yan etki yoktur; eylemleri Denetleyici (aktor)
// uygular ve sonuclarini yeni olay olarak geri yollar. Boylece butun
// gecisler tablo testleriyle sinanir (cekirdek_test.go).

// pencereDurumu, masa penceresinin yasam evresidir.
type pencereDurumu int

const (
	pKapali    pencereDurumu = iota
	pAciliyor                // vekil + pencere kuruluyor, on denetim (ayar okuma) suruyor
	pAcik                    // gosterildi
	pKapaniyor               // Kapat suruyor
)

func (p pencereDurumu) String() string {
	return [...]string{"kapali", "aciliyor", "acik", "kapaniyor"}[p]
}

// destekDurumu, merkezin masa tunelini destekleyip desteklemedigidir.
type destekDurumu int

const (
	destekBilinmiyor destekDurumu = iota
	destekVar                     // bilet alindi ve /masa/ayar yanit verdi
	destekYok                     // masa_yok ya da /masa/ayar 404: pencere hic acilamaz
)

// cekirdek, denetleyicinin butun durumudur.
type cekirdek struct {
	servisBilgi bool   // servisten en az bir durum geldi
	servisMasa  bool   // servisin masa ayari acik
	servisBagli bool   // oturum borusu bagli
	merkezBagli bool   // ajan merkeze bagli
	ajan        string // ajan kimligi (kalici kayit buna baglidir)

	destek destekDurumu
	konsol *MerkezAyari // konsolun son bilinen ayari (kalici)
	// izin, merkezin son bildirdigi izinlerdir (servisin
	// durumundan; kalici). nil: bilinmiyor (eski merkez) = bugunku davranis.
	// Merkez izni UST SINIRDIR: yerel duraklatma yalniz daraltir ve izin
	// kapanip acilinca kendiliginden degismez.
	izin *protokol.AjanIzinleri

	yerelDuraklat bool
	kilitli       bool // oturum kilitli ya da bagli degil (WTS)

	pencere      pencereDurumu
	kapatIstendi bool // aciliyorken kapanis istendi
	sayfaMik     bool // sayfanin bildirdigi mikrofon
	sayfaMikVar  bool // sayfa en az bir kez bildirdi
	sayfaMikEl   bool // (bindirme) mikrofon el isaretiyle kapatildi (masa_isaret.mik_el)

	dinleyici    bool // dinleyici calisiyor (baslatildi)
	hassasiyet   int  // calisan dinleyicinin hassasiyeti
	dinleyiciAc  bool // aygit acik, ses geliyor (Durum.Calisiyor)
	dinleyiciHat string

	// Mikrofon secimi ve sessiz mikrofon uyarisi.
	mikSecim          MikrofonSecimi // calisan dinleyicinin secimi (konsoldan)
	dinleyiciAygit    string         // dinleyicinin acik aygiti (calisirken)
	dinleyiciYedek    bool           // secili aygit takili degil; varsayilan dinleniyor
	dinleyiciTaban    float64        // son tam saniyenin tabani (dBFS)
	dinleyiciTabanVar bool
	mikSessiz         bool      // mikrofon ses vermiyor (dinleyicinin olcutu)
	sessizBildirim    time.Time // son "ses vermiyor" bildirimi (en erken SessizBildirimAraligi sonra yinelenir)
	// mikrofonlar, son okunan etkin kayit aygitlaridir; yalniz icerik
	// degisince yeni isaretci (Durum karsilastirilabilir kalir).
	mikrofonlar *[]protokol.MikrofonBilgisi

	vekil        bool // yerel vekil calisiyor
	vekilBekliyo bool // kapanistan sonra bekleme zamanlayicisi kurulu
	ayarOkunuyor bool

	calismaZamaniYok bool // WebView2 yok
	kapanmak         bool // Durdur cagrildi

	// Asama 8.3 karari: pencere acikken ikinci cift alkis
	// kapatir. Dinleyici pencere acikken de calisir; kapatma kosullari
	// AlkisKurali'dadir (acilistan hemen sonra ve sayfa ses calarken yok).
	acilisAn     time.Time   // pencere gosterildi (koruma suresi buradan sayilir)
	sesCaliyor   bool        // sayfa su an ses caliyor (SesBetigi: Maestro'nun sesi, karsilama, isaret sesleri)
	sesSon       time.Time   // sayfanin sesi en son ne zaman sustu
	sayfaBirak   bool        // sayfa vedali kapanisi (masa_birak) biliyor (masa_yetenek)
	birakIstendi bool        // ikinci cift alkis: sayfadan veda istendi, sayfanin masa_kapat'i bekleniyor
	kural        AlkisKurali // sifir degeri: VarsayilanAlkisKurali

	// Kamera ile el kontrolu (Asama 8.3 karari): varsayilan KAPALI; yalniz
	// pencere acikken sayfanin sesli istegiyle (masa_kamera) acilir, alkisla
	// hic acilmaz, pencere kapaninca (once) kapanir. Kamera kurucusu yoksa
	// (Ayar.Kamera nil) istek "yok" diye yanitlanir.
	kameraVar bool
	kamera    kameraDurumu
}

// kameraDurumu, kamera ile el kontrolu oturumunun evresidir.
type kameraDurumu int

const (
	kKapali   kameraDurumu = iota
	kAciliyor              // Ayar.Kamera calisiyor
	kAcik
)

// AlkisKurali, pencere acikken gelen cift alkisin pencereyi kapatma
// kosullaridir (yanlis tetikleme onlemleri).
type AlkisKurali struct {
	// Koruma: pencere gosterildikten sonra bu sure icinde gelen cift alkis
	// kapatmaz (acan alkisin ardindan cirpilan fazladan alkislar).
	Koruma time.Duration
	// GeriBakis: algilama ikinci alkistan sonra bildirilir (ucuncu vurus
	// beklemesi en cok ~1 sn) ve ilk alkis ikinciden en cok 0,7 sn once
	// gelir; algilamadan bu kadar geriye kadar ses calmamis olmali.
	GeriBakis time.Duration
	// SesKuyrugu: sayfanin sesi sustuktan sonra da bu kadar sure ses
	// sayilir (hoparlor gecikmesi, oda yankisi; panelin yanki kuyruguyla ayni).
	SesKuyrugu time.Duration
}

// VarsayilanAlkisKurali, kurulu ajanin degerleridir.
var VarsayilanAlkisKurali = AlkisKurali{Koruma: 3 * time.Second, GeriBakis: 2 * time.Second, SesKuyrugu: 800 * time.Millisecond}

// engel, pencere acikken an'da bildirilen cift alkisin neden kapatmadigidir
// ("" kapatir): "koruma" (pencere yeni acildi), "ses" (Maestro konusuyor ya
// da sayfa ses caliyor), "ses_kuyrugu" (ses az once sustu; alkislar sesin
// ustune denk gelmis olabilir).
func (k AlkisKurali) engel(an, acilis time.Time, caliyor bool, sesSon time.Time) string {
	switch {
	case acilis.IsZero() || an.Before(acilis.Add(k.Koruma)):
		return "koruma"
	case caliyor:
		return "ses"
	case !sesSon.IsZero() && an.Sub(sesSon) < k.GeriBakis+k.SesKuyrugu:
		return "ses_kuyrugu"
	}
	return ""
}

func (c *cekirdek) alkisKurali() AlkisKurali {
	if c.kural == (AlkisKurali{}) {
		return VarsayilanAlkisKurali
	}
	return c.kural
}

// KameraDurumu, sayfaya bildirilen (masa_kamera_durum) kamera durumudur.
type KameraDurumu struct {
	Acik bool `json:"acik"`
	// Durum: "yok" (bu ajanda kamera ile kontrol yok), "izin_yok" (el
	// kontrolu bu cihazda merkezden kapali), "aciliyor" (istek
	// alindi; sayfanin 2 sn'lik "yanit yok" suresi biter), "hazirlaniyor" (el
	// takibi dosyalari ilk kez indiriliyor), "acik", "kapali", "hata".
	Durum string `json:"durum"`
	Neden string `json:"neden,omitempty"`
}

// KameraHazirlaniyor, kamera kurucusunun ilerleme bildirimidir (el takibi
// dosyalari indiriliyor); sayfaya aynen iletilir.
const KameraHazirlaniyor = "hazirlaniyor"

// Kamera ile ilgili sayfa iletileri.
const (
	sayfaKameraDurumu = "masa_kamera_durum"
	// Bindirme: masa_mik {acik, neden} (el isareti: sayfa
	// konusma tanimayi birakir/acar; alkis dinleyicisi surer) ve
	// masa_etkinlik {kaynak} (el etkin: sessizlik sayaci sifirlanir).
	sayfaMikrofon = "masa_mik"
	sayfaEtkinlik = "masa_etkinlik"
	sayfaBirak    = "masa_birak"
)

// MerkezAyari, konsolun ajan basina masa ayaridir (GET /masa/ayar).
type MerkezAyari struct {
	Dinleme    bool `json:"dinleme"`
	Hassasiyet int  `json:"hassasiyet"`
	// Mikrofon, konsolda secilen alkis mikrofonudur (bos:
	// Windows'un varsayilan kayit aygiti; eski panel alani yollamaz).
	Mikrofon MikrofonSecimi `json:"mikrofon,omitzero"`
}

// MikrofonSecimi, konsolda secilen kayit aygitidir (panelin masa-ayar.json'u
// "mikrofon": {kimlik, ad}). Ikisi de bossa Windows varsayilani.
type MikrofonSecimi struct {
	Kimlik string `json:"kimlik,omitempty"`
	Ad     string `json:"ad,omitempty"`
}

// Bos, Windows varsayilani mi.
func (m MikrofonSecimi) Bos() bool { return m.Kimlik == "" && m.Ad == "" }

// duzgun, secimi sinirlara getirir: bosluklar kirpilir, sinirdan uzun ya da
// denetim karakteri iceren alan atilir.
func (m MikrofonSecimi) duzgun() MikrofonSecimi {
	temiz := func(s string, sinir int) string {
		s = strings.TrimSpace(s)
		if len(s) > sinir || !utf8.ValidString(s) || strings.ContainsFunc(s, unicode.IsControl) {
			return ""
		}
		return s
	}
	return MikrofonSecimi{Kimlik: temiz(m.Kimlik, protokol.MikrofonKimlikEnCok), Ad: temiz(m.Ad, protokol.MikrofonAdEnCok)}
}

// adi, secimin gosterilen adidir (ad yoksa kimlik).
func (m MikrofonSecimi) adi() string {
	if m.Ad != "" {
		return m.Ad
	}
	return m.Kimlik
}

// SessizBildirimAraligi, "mikrofon ses vermiyor" bildiriminin en erken
// yinelenme suresidir (duzelip yeniden bozulursa).
const SessizBildirimAraligi = 30 * time.Minute

// MikSessizMetni, sessiz mikrofon uyarisinin metnidir (bildirim, tepsi).
func MikSessizMetni(aygit string) string {
	if aygit == "" {
		aygit = "mikrofon"
	}
	return "Mikrofon ses vermiyor: " + aygit + ". Kapak kapalı ya da mikrofon tuşu kapalı olabilir."
}

// VarsayilanHassasiyet, ayar bilinmezken dinleyicinin hassasiyetidir
// (ajan/ses ve panelin varsayilani).
const VarsayilanHassasiyet = 5

// Olaylar.
type (
	oServis struct {
		bagli       bool // boru bagli (false: diger alanlar gecersiz)
		masaKapali  bool
		merkezBagli bool
		ajan        string
		kilitli     *bool                  // servisin bildirdigi kilit (yalniz WTS izleyicisi yoksa)
		izinler     *protokol.AjanIzinleri // merkezin izinleri (nil: henuz bilinmiyor; son bilinen korunur)
	}
	// oAlkis: dinleyicinin cift alkisi; an, bildirildigi andir (pencere
	// acikken kapatma kurali icin).
	oAlkis struct{ an time.Time }
	// oElleAc: pencere alkissiz acilsin (tepsi "Pencereyi aç" ya da
	// gelistirme araci); neden gunluge yazilir (AcilisTepsi ...).
	oElleAc        struct{ neden string }
	oElleKapat     struct{}
	oYerelDuraklat struct{ acik bool }
	oKilit         struct{ kilitli bool }
	oSayfaKapat    struct{ neden string }
	oSayfaMik      struct{ mik, el bool }
	// Bindirme: el isaretinin mikrofon istegi ve el etkinligi
	// (kamera acikken el penceresinden).
	oElMik struct {
		acik  bool
		neden string
	}
	oElEtkinlik     struct{}
	oPencereBitti   struct{}
	oPencereKapandi struct{}
	oPencereHazir   struct {
		pencereHata error // pencere kurulamadi
		ayar        *MerkezAyari
		ayarHata    error     // on denetim (bilet + /masa/ayar) basarisiz
		an          time.Time // olayin islendigi an (gosterilirse koruma suresi buradan)
	}
	// Asama 8.3 karari: sayfanin pencere sahibine bildirdikleri.
	oSayfaSes struct {
		caliyor bool
		an      time.Time
	}
	oSayfaYetenek struct{ birak bool }
	oSayfaKamera  struct {
		ac    bool
		neden string
	}
	// oKapatmaSuresi: alkisla kapatmada sayfa vedayi bitirip masa_kapat
	// yollamadi (eski sayfa ya da takilma): pencere yine de kapanir.
	oKapatmaSuresi  struct{}
	oKameraSonucu   struct{ hata error }
	oKameraBitti    struct{}
	oKameraIlerleme struct{ durum string }
	// oSayfaEl: kamera acikken sayfanin "dur" sozu (masa_el): el kontrolu
	// BEKLEME'ye alinir, kamera acik kalir.
	oSayfaEl struct {
		dur   bool
		neden string
	}
	// oElleKameraKapat: tepsi menusu "Kamerayı kapat" (pencere acik kalir).
	oElleKameraKapat struct{}
	oAyarZamani      struct{}
	oAyarSonucu      struct {
		ayar *MerkezAyari
		hata error
	}
	oVekilSuresi struct{}
	// oSayfaDegisti (Asama 7.5 duzeltmesi): vekil, merkezden gelen sayfanin
	// yolda degistirildigini gordu (Cloudflare Rocket Loader); sayfa calismaz.
	oSayfaDegisti    struct{}
	oDinleyiciDurumu struct {
		calisiyor bool
		hata      string
		// acik aygit, yedek (secili takili degil), sessizlik
		// olcutu (ses.Durum.Ses) ve olcum ani (bildirim araligi icin).
		aygit    string
		yedek    bool
		sessiz   bool
		taban    float64
		tabanVar bool
		an       time.Time
	}
	// oMikrofonlar: etkin kayit aygitlarinin son listesi
	// (hata: okunamadi; son bilinen korunur).
	oMikrofonlar struct {
		l    []protokol.MikrofonBilgisi
		hata error
	}
	oDurdur struct{}
)

// Pencerenin acilis nedenleri (gunluge yazilir).
const (
	AcilisAlkis      = "çift alkış"
	AcilisTepsi      = "tepsi"
	AcilisGelistirme = "geliştirme aracı"
	AcilisUzak       = "uzaktan (panel: Ana PC'ye geç)" // 0.7.22: kumanda masa_ac kisayolu
)

// Eylemler.
type (
	eDinleyiciBaslat struct {
		hassasiyet int
		mikrofon   MikrofonSecimi
	}
	eDinleyiciDurdur struct{}
	eVekilBaslat     struct{}
	eVekilKapat      struct{}
	eVekilZamanla    struct{}
	eVekilZamanIptal struct{}
	ePencereAc       struct{ neden string }
	ePencereGoster   struct{}
	ePencereKapat    struct{ neden string }
	eAyarOku         struct{}
	eBildir          struct{ metin string }
	eKaydet          struct{}
	eBiletUnut       struct{}
	// Asama 8.3 karari.
	eSayfaGonder struct {
		t    string
		veri any
	}
	eKapatmaZamanla struct{}
	eGunluk         struct{ metin string }
	eKameraAc       struct{}
	eKameraKapat    struct{ neden string }
	eKameraBeklet   struct{ neden string }
	// eKameraMik (bindirme): masa penceresinin mikrofon durumu el
	// penceresine (rozet) bildirilir.
	eKameraMik struct{ acik, el bool }
)

// Bildirim metinleri (tepside kisa bildirim).
const (
	bildirimUlasilamadi = "Maestro'ya ulaşılamadı; masa penceresi açılmadı."
	bildirimMerkezYok   = "Merkezde masa tüneli kapalı; masa penceresi açılamaz."
	bildirimMasaKapali  = "Masa bu bilgisayarda kapalı (kur --masa=true ile açılır)."
	bildirimWebView2Yok = "WebView2 çalışma zamanı yok; masa penceresi açılamaz. Microsoft Edge WebView2 Runtime kurulmalı."
	bildirimKoptu       = "Maestro bağlantısı koptu; masa penceresi kapandı."
	// bildirimIzinKapali: sahibi konsoldan bu cihazdan
	// Maestro'ya konusmayi kapatti (masa izni).
	bildirimIzinKapali = "Bu cihazdan Maestro'ya konuşma kapalı (konsoldan kapatıldı)."
	// bildirimSayfaDegisti (Asama 7.5 duzeltmesi).
	bildirimSayfaDegisti = "Masa sayfası yolda değiştirildi (Cloudflare gibi bir ara katman); masa penceresi açılmadı. Ayrıntı: %LOCALAPPDATA%\\Maestro\\masa\\gunluk.txt"
)

// Hata siniflari (AyarOku ve on denetim).
var (
	// ErrMerkezDesteklemiyor: merkezde masa tuneli yok (masa_yok) ya da
	// panel /masa/ayar'i bilmiyor (404). Pencere acilamaz; dinlenmez.
	ErrMerkezDesteklemiyor = errors.New("merkez masa tünelini desteklemiyor")
	// ErrAjanMasaKapali: servisin masa ayari kapali (masa_kapali).
	ErrAjanMasaKapali = errors.New("masa bu ajanda kapalı")
	// ErrMasaIzinYok: merkez bileti vermedi, bu cihazdan
	// Maestro'ya konusma kapali (masa_izin_yok).
	ErrMasaIzinYok = errors.New("bu cihazdan Maestro'ya konuşma merkezden kapalı")
	// ErrUlasilamadi: merkez ya da servis o an yanit vermedi (cevrimdisi,
	// 5xx, ag); son bilinen ayar korunur.
	ErrUlasilamadi = errors.New("Maestro'ya ulaşılamadı")
	// ErrSayfaDegisti (Asama 7.5 duzeltmesi): merkezden gelen masa sayfasi
	// yolda degistirilmis (ara katman, ornegin Cloudflare Rocket Loader);
	// sayfanin betikleri calismaz, pencere gosterilmez.
	ErrSayfaDegisti = errors.New("masa sayfası yolda değiştirilmiş")
)

func (c *cekirdek) konsolDinleme() bool {
	if c.konsol != nil {
		return c.konsol.Dinleme
	}
	// Varsayilan acik, ama yalniz merkezin tuneli
	// destekledigi biliniyorsa: pencere hic acilamayacaksa mikrofon dinlenmez.
	return c.destek == destekVar
}

// masaIzni, dinlemeIzni, elIzni: merkezin izinleri (bilinmiyorsa acik:
// eski merkez, bugunku davranis).
func (c *cekirdek) masaIzni() bool    { return c.izin == nil || c.izin.Masa }
func (c *cekirdek) dinlemeIzni() bool { return c.izin == nil || c.izin.DinlemeEtkin() }
func (c *cekirdek) elIzni() bool      { return c.izin == nil || c.izin.El }

// izinUygula, merkezden gelen izinleri uygular. Masa izni
// kapaninca acik pencere "konusma kapali" bildirimiyle kapanir (kamera
// once), biletler unutulur (merkez iptal etti); el izni kapaninca kamera
// kapanir. Dinleyici uzlastir'da durur. Yerel duraklatma degismez.
func (c *cekirdek) izinUygula(yeni protokol.AjanIzinleri) []eylem {
	eski := c.izin
	if eski != nil && *eski == yeni {
		return nil
	}
	k := yeni
	c.izin = &k
	l := []eylem{eKaydet{}, eGunluk{metin: "merkezin izinleri: konuşma " + acikKapali(yeni.Masa) + ", dinleme " + acikKapali(yeni.Dinleme) + ", el " + acikKapali(yeni.El)}}
	masaKapandi := !yeni.Masa && (eski == nil || eski.Masa)
	switch {
	case masaKapandi:
		if c.pencere == pAcik || c.pencere == pAciliyor {
			l = append(l, eBildir{metin: bildirimIzinKapali})
		}
		l = append(l, eBiletUnut{})
		l = append(l, c.kapat("izin_kapali")...)
	case !yeni.El && c.kamera != kKapali:
		l = append(l, c.kameraKapat("izin")...)
		if c.pencere == pAcik {
			l = append(l, eSayfaGonder{t: sayfaKameraDurumu, veri: KameraDurumu{Durum: kameraIzinYok, Neden: "izin"}})
		}
	}
	if yeni.Masa && eski != nil && !eski.Masa && c.merkezBagli && c.servisMasa && !c.ayarOkunuyor && !c.kapanmak {
		// Konusma yeniden acildi: ayar (ve tunel destegi) hemen okunur.
		c.ayarOkunuyor = true
		l = append(l, eAyarOku{})
	}
	return l
}

// izinMasaKapali, merkez bileti masa_izin_yok ile reddedince (servisin
// durumundaki izinler henuz gelmemis ya da eski) masa iznini kapali sayar.
func (c *cekirdek) izinMasaKapali() []eylem {
	if !c.masaIzni() {
		return nil
	}
	k := protokol.AjanIzinleri{}
	if c.izin != nil {
		k = *c.izin
	}
	k.Masa = false
	c.izin = &k
	return []eylem{eKaydet{}}
}

func acikKapali(v bool) string {
	if v {
		return "açık"
	}
	return "kapalı"
}

// kameraIzinYok, sayfaya bildirilen kamera durumudur: el kontrolu bu cihazda
// merkezden kapali (sayfa kamera_izin_yok sozunu soyletir).
const kameraIzinYok = "izin_yok"

func (c *cekirdek) istenenHassasiyet() int {
	if c.konsol != nil && c.konsol.Hassasiyet >= 1 && c.konsol.Hassasiyet <= 10 {
		return c.konsol.Hassasiyet
	}
	return VarsayilanHassasiyet
}

// dinlemeIsteniyor, alkis dinleyicisinin calismasi gerekip gerekmedigidir.
// Oncelik: yerel duraklatma > konsol ayari > varsayilan (acik, destek varsa).
// Asama 8.3 karari: pencere acikken de calisir (ikinci cift
// alkis pencereyi kapatir; AlkisKurali). Sayfanin mikrofonuyla ayni anda
// paylasimli yakalama 7.5'te olculdu (birbirini engellemiyor).
func (c *cekirdek) dinlemeIsteniyor() bool {
	return !c.kapanmak && c.servisBilgi && c.servisMasa && c.destek != destekYok &&
		!c.yerelDuraklat && !c.kilitli && c.dinlemeIzni() && c.konsolDinleme()
}

// istenenMikrofon, konsolun alkis mikrofonu secimidir (bilinmiyorsa
// Windows varsayilani).
func (c *cekirdek) istenenMikrofon() MikrofonSecimi {
	if c.konsol != nil {
		return c.konsol.Mikrofon.duzgun()
	}
	return MikrofonSecimi{}
}

// dinleyiciSifirla, dinleyicinin bildirdigi durumu unutur (yeniden baslar
// ya da durur). Sessizlik bildiriminin son ani korunur.
func (c *cekirdek) dinleyiciSifirla() {
	c.dinleyiciAc, c.dinleyiciHat = false, ""
	c.dinleyiciAygit, c.dinleyiciYedek, c.dinleyiciTaban, c.dinleyiciTabanVar, c.mikSessiz = "", false, 0, false, false
}

// uzlastir, dinleyiciyi istenen duruma getirir: hassasiyet ya da mikrofon
// secimi degisince yeniden baslatilir.
func (c *cekirdek) uzlastir() []eylem {
	ist, h, m := c.dinlemeIsteniyor(), c.istenenHassasiyet(), c.istenenMikrofon()
	switch {
	case ist && !c.dinleyici:
		c.dinleyici, c.hassasiyet, c.mikSecim = true, h, m
		c.dinleyiciSifirla()
		return []eylem{eDinleyiciBaslat{hassasiyet: h, mikrofon: m}}
	case !ist && c.dinleyici:
		c.dinleyici = false
		c.dinleyiciSifirla()
		return []eylem{eDinleyiciDurdur{}}
	case ist && c.dinleyici && (h != c.hassasiyet || m != c.mikSecim):
		c.hassasiyet, c.mikSecim = h, m
		c.dinleyiciSifirla()
		return []eylem{eDinleyiciDurdur{}, eDinleyiciBaslat{hassasiyet: h, mikrofon: m}}
	}
	return nil
}

// sessizlik, dinleyicinin "ses vermiyor" olcutunun gecisidir: bozulunca bir
// kez bildirim (en erken SessizBildirimAraligi sonra yinelenir), duzelince
// durum temizlenir. Gunluk satirini dinleyici yazar (olculen degerlerle).
func (c *cekirdek) sessizlik(yeni bool, an time.Time) []eylem {
	if yeni == c.mikSessiz {
		return nil
	}
	c.mikSessiz = yeni
	if !yeni {
		return nil
	}
	if !c.sessizBildirim.IsZero() && an.Sub(c.sessizBildirim) < SessizBildirimAraligi {
		return []eylem{eGunluk{metin: fmt.Sprintf("mikrofon yine ses vermiyor (%s); bildirim yinelenmedi (son bildirimden bu yana %d dk < %d dk)",
			c.dinleyiciAygit, int(an.Sub(c.sessizBildirim).Minutes()), int(SessizBildirimAraligi.Minutes()))}}
	}
	c.sessizBildirim = an
	return []eylem{eBildir{metin: MikSessizMetni(c.dinleyiciAygit)}}
}

// mikrofonListesi, etkin kayit aygitlarinin yeni listesini saklar (yalniz
// degisince; gunluge kisa ozet).
func (c *cekirdek) mikrofonListesi(o oMikrofonlar) []eylem {
	if o.hata != nil {
		return nil
	}
	if c.mikrofonlar != nil && slices.Equal(*c.mikrofonlar, o.l) {
		return nil
	}
	k := slices.Clone(o.l)
	c.mikrofonlar = &k
	var adlar []string
	for _, m := range k {
		a := m.Ad
		if m.Varsayilan {
			a += " (varsayılan)"
		}
		adlar = append(adlar, a)
	}
	return []eylem{eGunluk{metin: fmt.Sprintf("kayıt aygıtları (%d): %s", len(k), strings.Join(adlar, "; "))}}
}

// eylem, aktorun uygulayacagi yan etkidir.
type eylem any

// isle, olayi isler; uzlastirma eylemleri (dinleyici) once gelir: pencere
// acilirken mikrofon sayfadan once birakilir.
func (c *cekirdek) isle(o any) []eylem {
	l := c.olay(o)
	return append(c.uzlastir(), l...)
}

// kapat, pencereyi kapatir; kamera aciksa ONCE o kapanir (pencere kapaninca
// kamera da kapanir: hicbir kapanis yolu kamerayi acik birakmaz).
func (c *cekirdek) kapat(neden string) []eylem {
	switch c.pencere {
	case pAcik:
		l := c.kameraKapat("pencere_kapaniyor")
		c.pencere = pKapaniyor
		return append(l, ePencereKapat{neden: neden})
	case pAciliyor:
		c.kapatIstendi = true
	}
	return nil
}

// kameraKapat, kamera aciksa (ya da aciliyorsa) kapatir.
func (c *cekirdek) kameraKapat(neden string) []eylem {
	if c.kamera == kKapali {
		return nil
	}
	c.kamera = kKapali
	return []eylem{eKameraKapat{neden: neden}}
}

// alkisKapat, pencere acikken gelen cift alkistir: kural engel gormezse
// pencere kapanir. Sayfa vedali kapanisi biliyorsa once ona birakilir
// (kisa sesli veda, sonra sayfanin masa_kapat'i); bilmiyorsa ya da zamaninda
// kapatmazsa denetleyici kapatir. Kamera hemen kapanir.
func (c *cekirdek) alkisKapat(an time.Time) []eylem {
	if c.birakIstendi {
		return nil
	}
	if neden := c.alkisKurali().engel(an, c.acilisAn, c.sesCaliyor, c.sesSon); neden != "" {
		return []eylem{eGunluk{metin: "pencere açıkken çift alkış kapatma sayılmadı (" + alkisEngelAdi[neden] + ")"}}
	}
	if !c.sayfaBirak {
		return append([]eylem{eGunluk{metin: "ikinci çift alkış: pencere kapanıyor (sayfa vedayı bilmiyor)"}}, c.kapat("alkis")...)
	}
	c.birakIstendi = true
	l := []eylem{eGunluk{metin: "ikinci çift alkış: sayfadan veda istendi"}}
	l = append(l, c.kameraKapat("alkis")...)
	return append(l, eSayfaGonder{t: sayfaBirak, veri: map[string]string{"neden": "alkis"}}, eKapatmaZamanla{})
}

// kisalt, metni en cok n bayta (UTF-8 bozulmadan) indirir.
func kisalt(s string, n int) string {
	if len(s) <= n {
		return s
	}
	for n > 0 && s[n]&0xC0 == 0x80 {
		n--
	}
	return s[:n] + "…"
}

var alkisEngelAdi = map[string]string{
	"koruma":      "pencere yeni açıldı",
	"ses":         "Maestro'nun sesi çalıyor",
	"ses_kuyrugu": "Maestro'nun sesi az önce sustu",
}

// kameraIstegi, sayfanin "kamera ile kontrolu ac/kapat" sozudur.
func (c *cekirdek) kameraIstegi(o oSayfaKamera) []eylem {
	if !o.ac {
		l := c.kameraKapat("istek")
		if c.pencere != pAcik {
			return l
		}
		d := KameraDurumu{Durum: "kapali"}
		if !c.kameraVar {
			d.Durum = "yok"
		}
		return append(l, eSayfaGonder{t: sayfaKameraDurumu, veri: d})
	}
	if c.pencere != pAcik || c.birakIstendi {
		return nil // yalniz acik pencerede; kapanirken yok sayilir
	}
	switch {
	case !c.elIzni():
		return []eylem{eGunluk{metin: "kamera isteği: el kontrolü bu cihazda merkezden kapalı"}, eSayfaGonder{t: sayfaKameraDurumu, veri: KameraDurumu{Durum: kameraIzinYok}}}
	case !c.kameraVar:
		return []eylem{eGunluk{metin: "kamera isteği: bu ajanda kamera ile kontrol yok"}, eSayfaGonder{t: sayfaKameraDurumu, veri: KameraDurumu{Durum: "yok"}}}
	case c.kamera == kAcik:
		return []eylem{eSayfaGonder{t: sayfaKameraDurumu, veri: KameraDurumu{Acik: true, Durum: "acik"}}}
	case c.kamera == kAciliyor:
		return nil
	}
	c.kamera = kAciliyor
	// Hemen "aciliyor": sayfa 2 sn yanit gelmezse "yok" sayar; kamera ve
	// model acilisi (ilk kez dosya indirmesi) daha uzun surebilir.
	return []eylem{eKameraAc{}, eSayfaGonder{t: sayfaKameraDurumu, veri: KameraDurumu{Durum: "aciliyor"}}}
}

// elDur, kamera acikken sayfanin "dur" sozudur: el kontrolu BEKLEME'ye.
func (c *cekirdek) elDur(o oSayfaEl) []eylem {
	if !o.dur {
		return nil
	}
	if c.kamera != kAcik || c.pencere != pAcik {
		return []eylem{eGunluk{metin: "\"dur\" sözü: el kontrolü açık değil; yok sayıldı"}}
	}
	n := o.neden
	if n == "" {
		n = "dur sözü"
	}
	return []eylem{eKameraBeklet{neden: n}, eGunluk{metin: "\"dur\" sözü: el kontrolü beklemeye alındı"}}
}

// kameraElleKapat, tepsinin "Kamerayı kapat"idir: kamera kapanir, pencere
// acik kalir; sayfa (aciksa) "kapali" yanitini alir.
func (c *cekirdek) kameraElleKapat() []eylem {
	l := c.kameraKapat("tepsi")
	if len(l) > 0 && c.pencere == pAcik {
		l = append(l, eSayfaGonder{t: sayfaKameraDurumu, veri: KameraDurumu{Durum: "kapali", Neden: "tepsi"}})
	}
	return l
}

// acilabilir, pencerenin acilmasinin onundeki engeli dondurur ("" engel yok).
func (c *cekirdek) acmaEngeli() string {
	switch {
	case c.kapanmak, c.kilitli:
		return "-" // sessizce yok sayilir
	case !c.servisBilgi:
		return bildirimUlasilamadi
	case !c.servisMasa:
		return bildirimMasaKapali
	case !c.masaIzni():
		return bildirimIzinKapali
	case c.destek == destekYok:
		return bildirimMerkezYok
	case c.calismaZamaniYok:
		return bildirimWebView2Yok
	case !c.merkezBagli:
		return bildirimUlasilamadi
	}
	return ""
}

func (c *cekirdek) ac(neden string) []eylem {
	c.pencere, c.kapatIstendi, c.sayfaMik, c.sayfaMikVar, c.sayfaMikEl = pAciliyor, false, false, false, false
	c.acilisAn, c.sesCaliyor, c.sesSon, c.sayfaBirak, c.birakIstendi = time.Time{}, false, time.Time{}, false, false
	l := []eylem{}
	if c.vekilBekliyo {
		c.vekilBekliyo = false
		l = append(l, eVekilZamanIptal{})
	}
	if !c.vekil {
		c.vekil = true
		l = append(l, eVekilBaslat{})
	}
	return append(l, ePencereAc{neden: neden})
}

func (c *cekirdek) ayarKullan(a *MerkezAyari) {
	k := *a
	if k.Hassasiyet < 1 || k.Hassasiyet > 10 {
		k.Hassasiyet = VarsayilanHassasiyet
	}
	c.konsol, c.destek = &k, destekVar
}

func (c *cekirdek) olay(o any) []eylem {
	switch o := o.(type) {
	case oServis:
		if !o.bagli {
			// Boru koptu (servis yeniden basliyor): son durum korunur.
			c.servisBagli = false
			return nil
		}
		var l []eylem
		ilk := !c.servisBilgi
		c.servisBilgi, c.servisBagli = true, true
		if c.ajan != "" && o.ajan != "" && o.ajan != c.ajan {
			// Baska bir ajan kimligi (yeniden kayit): eski ajanin ayari gecmez.
			c.konsol, c.destek, c.izin = nil, destekBilinmiyor, nil
			l = append(l, eBiletUnut{}, eKaydet{})
		}
		if o.ajan != "" {
			c.ajan = o.ajan
		}
		if o.kilitli != nil {
			c.kilitli = *o.kilitli
			if c.kilitli {
				l = append(l, c.kapat("kilit")...)
			}
		}
		eskiMasa, eskiBagli := c.servisMasa, c.merkezBagli
		c.servisMasa, c.merkezBagli = !o.masaKapali, o.merkezBagli
		if !c.servisMasa && (eskiMasa || ilk) {
			l = append(l, c.kapat("masa_kapali")...)
		}
		if eskiBagli && !c.merkezBagli {
			// Merkez koptu: biletler merkezde oldu; pencere kapanir.
			if c.pencere == pAcik || c.pencere == pAciliyor {
				l = append(l, eBildir{metin: bildirimKoptu})
			}
			l = append(l, eBiletUnut{})
			l = append(l, c.kapat("merkez_koptu")...)
		}
		if o.izinler != nil {
			l = append(l, c.izinUygula(*o.izinler)...)
		}
		if c.merkezBagli && c.servisMasa && c.masaIzni() && (!eskiBagli || !eskiMasa || ilk) && !c.ayarOkunuyor {
			if !eskiBagli && !ilk {
				l = append(l, eBiletUnut{}) // yeniden baglanti: eski biletler gecersiz
			}
			c.ayarOkunuyor = true
			l = append(l, eAyarOku{})
		}
		return l
	case oAlkis:
		// Yalniz dinleyici calisirken (kilit, duraklatmada yok sayilir).
		// Pencere kapaliyken acar, acikken (kurala gore) kapatir; acilirken
		// ve kapanirken yok sayilir. Kamerayi hicbir zaman acmaz.
		if !c.dinleyici {
			return nil
		}
		switch c.pencere {
		case pAcik:
			return c.alkisKapat(o.an)
		case pKapali:
		default:
			return nil
		}
		switch e := c.acmaEngeli(); e {
		case "":
			return c.ac(AcilisAlkis)
		case "-":
			return nil
		default:
			return []eylem{eBildir{metin: e}} // ornek: merkeze bagli degil
		}
	case oSayfaSes:
		c.sesCaliyor = o.caliyor
		if !o.caliyor {
			c.sesSon = o.an
		}
		return nil
	case oSayfaYetenek:
		c.sayfaBirak = o.birak
		return nil
	case oSayfaKamera:
		return c.kameraIstegi(o)
	case oSayfaEl:
		return c.elDur(o)
	case oElleKameraKapat:
		return c.kameraElleKapat()
	case oKameraIlerleme:
		if c.kamera != kAciliyor || c.pencere != pAcik || o.durum != KameraHazirlaniyor {
			return nil
		}
		return []eylem{eGunluk{metin: "kamera hazırlanıyor: el takibi dosyaları indiriliyor"},
			eSayfaGonder{t: sayfaKameraDurumu, veri: KameraDurumu{Durum: KameraHazirlaniyor}}}
	case oKapatmaSuresi:
		if c.pencere != pAcik || !c.birakIstendi {
			return nil
		}
		return append([]eylem{eGunluk{metin: "sayfa vedayı zamanında bitirmedi; pencere kapatılıyor"}}, c.kapat("alkis")...)
	case oKameraSonucu:
		if c.kamera != kAciliyor {
			return nil // bu arada kapatildi (denetleyici gec gelen oturumu kapatir)
		}
		if o.hata != nil {
			c.kamera = kKapali
			return []eylem{eGunluk{metin: "kamera açılamadı: " + o.hata.Error()},
				eSayfaGonder{t: sayfaKameraDurumu, veri: KameraDurumu{Durum: "hata", Neden: kisalt(o.hata.Error(), 120)}}}
		}
		c.kamera = kAcik
		l := []eylem{eSayfaGonder{t: sayfaKameraDurumu, veri: KameraDurumu{Acik: true, Durum: "acik"}}}
		if c.sayfaMikVar {
			l = append(l, eKameraMik{acik: c.sayfaMik, el: c.sayfaMikEl}) // rozet bilinen mikrofonla baslasin
		}
		return l
	case oKameraBitti:
		if c.kamera != kAcik {
			return nil
		}
		c.kamera = kKapali
		return []eylem{eGunluk{metin: "kamera oturumu kendiliğinden kapandı"}, eSayfaGonder{t: sayfaKameraDurumu, veri: KameraDurumu{Durum: "kapali", Neden: "bitti"}}}
	case oElleAc:
		if c.pencere != pKapali {
			return nil
		}
		neden := o.neden
		if neden == "" {
			neden = AcilisTepsi
		}
		switch e := c.acmaEngeli(); e {
		case "":
			return c.ac(neden)
		case "-":
			return nil
		default:
			return []eylem{eBildir{metin: e}}
		}
	case oElleKapat:
		return c.kapat("elle")
	case oSayfaKapat:
		return c.kapat("sayfa:" + o.neden)
	case oSayfaDegisti:
		if c.pencere != pAcik && c.pencere != pAciliyor {
			return nil
		}
		return append([]eylem{eBildir{metin: bildirimSayfaDegisti}}, c.kapat("sayfa_degismis")...)
	case oPencereBitti:
		// Pencere kendiliginden kapandi (tarayici sureci oldu, Alt+F4 degil).
		if c.pencere == pAcik {
			return c.kapat("pencere_bitti")
		}
		return nil
	case oYerelDuraklat:
		if c.yerelDuraklat == o.acik {
			return nil
		}
		c.yerelDuraklat = o.acik
		l := []eylem{eKaydet{}}
		if o.acik {
			l = append(l, c.kapat("duraklat")...) // mikrofon hemen birakilsin
		}
		return l
	case oKilit:
		c.kilitli = o.kilitli
		if o.kilitli {
			return c.kapat("kilit")
		}
		return nil
	case oSayfaMik:
		degisti := !c.sayfaMikVar || c.sayfaMik != o.mik || c.sayfaMikEl != o.el
		c.sayfaMik, c.sayfaMikVar, c.sayfaMikEl = o.mik, true, o.el
		if degisti && c.kamera == kAcik {
			return []eylem{eKameraMik{acik: o.mik, el: o.el}}
		}
		return nil
	case oElMik:
		// Bindirme: el isareti masa penceresinin mikrofonunu birakir/acar. Yalniz
		// pencere ve kamera acikken (isaret kameradan gelir); sayfa masa_mik'i
		// uygular ve masa_isaret ile yeni durumu bildirir.
		if c.pencere != pAcik || c.kamera != kAcik {
			return []eylem{eGunluk{metin: "el işareti (mikrofon) yok sayıldı: pencere ya da kamera açık değil"}}
		}
		ne := map[bool]string{true: "açılsın", false: "dinlemeyi bıraksın"}[o.acik]
		return []eylem{eSayfaGonder{t: sayfaMikrofon, veri: map[string]any{"acik": o.acik, "neden": kisalt(o.neden, 16)}},
			eGunluk{metin: "el işareti: masa penceresinin mikrofonu " + ne + " (çift alkış dinleyicisi sürer)"}}
	case oElEtkinlik:
		if c.pencere != pAcik || c.kamera != kAcik {
			return nil
		}
		return []eylem{eSayfaGonder{t: sayfaEtkinlik, veri: map[string]string{"kaynak": "el"}}}
	case oPencereHazir:
		if c.pencere != pAciliyor {
			return nil
		}
		var l []eylem
		if o.ayarHata == nil && o.ayar != nil {
			c.ayarKullan(o.ayar)
			l = append(l, eKaydet{})
		}
		switch {
		case o.pencereHata != nil:
			c.pencere = pKapali
			if errors.Is(o.pencereHata, errCalismaZamaniYok) {
				c.calismaZamaniYok = true
				l = append(l, eBildir{metin: bildirimWebView2Yok})
			} else {
				l = append(l, eBildir{metin: "Masa penceresi açılamadı: " + o.pencereHata.Error()})
			}
			return append(l, c.kapandiSonrasi()...)
		case o.ayarHata != nil:
			c.pencere = pKapaniyor
			switch {
			case errors.Is(o.ayarHata, ErrMerkezDesteklemiyor):
				c.destek = destekYok
				l = append(l, eKaydet{}, eBildir{metin: bildirimMerkezYok})
			case errors.Is(o.ayarHata, ErrAjanMasaKapali):
				l = append(l, eBildir{metin: bildirimMasaKapali})
			case errors.Is(o.ayarHata, ErrMasaIzinYok):
				l = append(l, c.izinMasaKapali()...)
				l = append(l, eBildir{metin: bildirimIzinKapali})
			case errors.Is(o.ayarHata, ErrSayfaDegisti):
				l = append(l, eBildir{metin: bildirimSayfaDegisti})
			default:
				l = append(l, eBildir{metin: bildirimUlasilamadi})
			}
			return append(l, ePencereKapat{neden: "on_denetim"})
		case c.kapatIstendi:
			c.pencere = pKapaniyor
			return append(l, ePencereKapat{neden: "acilirken_kapatildi"})
		}
		c.pencere, c.acilisAn = pAcik, o.an
		return append(l, ePencereGoster{})
	case oPencereKapandi:
		if c.pencere == pKapali {
			return nil
		}
		c.pencere = pKapali
		return c.kapandiSonrasi()
	case oVekilSuresi:
		c.vekilBekliyo = false
		if c.pencere == pKapali && c.vekil {
			c.vekil = false
			return []eylem{eVekilKapat{}}
		}
		return nil
	case oAyarZamani:
		// Konusma merkezden kapaliyken ayar okunmaz (bilet istenmez); izin
		// acilinca izinUygula hemen okur.
		if c.ayarOkunuyor || !c.servisMasa || !c.merkezBagli || c.kapanmak || !c.masaIzni() {
			return nil
		}
		c.ayarOkunuyor = true
		return []eylem{eAyarOku{}}
	case oAyarSonucu:
		c.ayarOkunuyor = false
		switch {
		case o.hata == nil && o.ayar != nil:
			c.ayarKullan(o.ayar)
			return []eylem{eKaydet{}}
		case errors.Is(o.hata, ErrMerkezDesteklemiyor):
			if c.destek != destekYok {
				c.destek = destekYok
				return []eylem{eKaydet{}}
			}
		case errors.Is(o.hata, ErrMasaIzinYok):
			return c.izinMasaKapali()
		}
		// Ulasilamadi / ajan masasi kapali: son bilinen korunur (servis
		// durumu masa_kapali'yi zaten bildirir).
		return nil
	case oDinleyiciDurumu:
		if !c.dinleyici {
			return nil
		}
		c.dinleyiciAc, c.dinleyiciHat = o.calisiyor, o.hata
		c.dinleyiciAygit, c.dinleyiciYedek, c.dinleyiciTaban, c.dinleyiciTabanVar = "", false, 0, false
		if o.calisiyor {
			c.dinleyiciAygit, c.dinleyiciYedek, c.dinleyiciTaban, c.dinleyiciTabanVar = o.aygit, o.yedek, o.taban, o.tabanVar
		}
		return c.sessizlik(o.calisiyor && o.sessiz, o.an)
	case oMikrofonlar:
		return c.mikrofonListesi(o)
	case oDurdur:
		c.kapanmak = true
		l := c.kapat("kapanis")
		if c.pencere == pKapali && c.vekil {
			c.vekil, c.vekilBekliyo = false, false
			l = append(l, eVekilKapat{})
		}
		return l
	}
	return nil
}

// kapandiSonrasi, pencere kapanip yok edildikten sonraki eylemlerdir: vekil
// kisa bir sure acik kalir (hemen yeniden acilis hizli olsun), ayar hemen
// yeniden okunur.
func (c *cekirdek) kapandiSonrasi() []eylem {
	c.sayfaMik, c.sayfaMikVar, c.sayfaMikEl, c.kapatIstendi = false, false, false, false
	c.birakIstendi, c.sayfaBirak, c.sesCaliyor = false, false, false
	var l []eylem
	if c.kamera != kKapali { // olmamali (kapat once kapatir); yine de kamera acik kalmasin
		l = append(l, c.kameraKapat("pencere_kapandi")...)
	}
	if c.vekil {
		if c.kapanmak {
			c.vekil = false
			l = append(l, eVekilKapat{})
		} else if !c.vekilBekliyo {
			c.vekilBekliyo = true
			l = append(l, eVekilZamanla{})
		}
	}
	if !c.kapanmak && c.merkezBagli && c.servisMasa && c.masaIzni() && !c.ayarOkunuyor {
		c.ayarOkunuyor = true
		l = append(l, eAyarOku{})
	}
	return l
}

// gorunum, disariya (tepsi, servis) bildirilen durumdur.
func (c *cekirdek) gorunum() Durum {
	d := Durum{
		Duraklatildi: c.yerelDuraklat,
		Hassasiyet:   c.istenenHassasiyet(),
		Pencere:      c.pencere != pKapali,
		Dinliyor:     c.dinleyici,
		Kamera:       c.kamera != kKapali,
		KameraVar:    c.kameraVar,
	}
	dinleyiciMik := c.dinleyici && (c.dinleyiciAc || c.dinleyiciHat == "")
	sayfaMik := (c.pencere == pAcik || c.pencere == pAciliyor) && (c.sayfaMik || !c.sayfaMikVar)
	d.Mikrofon = dinleyiciMik || sayfaMik
	d.Acilabilir = c.pencere == pKapali && c.acmaEngeli() == ""
	if c.konsol != nil {
		d.KonsolVar, d.KonsolDinleme = true, c.konsol.Dinleme
	}
	if c.izin != nil {
		d.IzinVar, d.IzinMasa, d.IzinDinleme, d.IzinEl = true, c.izin.Masa, c.izin.Dinleme, c.izin.El
	}
	// Mikrofon secimi ve sessizlik.
	d.MikSecim = c.istenenMikrofon().adi()
	d.Mikrofonlar = c.mikrofonlar
	if c.dinleyici {
		d.MikAygit, d.MikYedek, d.MikSessiz = c.dinleyiciAygit, c.dinleyiciYedek, c.mikSessiz
		if c.dinleyiciTabanVar {
			d.MikTaban, d.MikTabanVar = int(math.Round(c.dinleyiciTaban)), true
		}
	}
	switch {
	case !c.servisBilgi:
		d.Kip, d.Aciklama = protokol.MasaDurumBekliyor, "masa: servis bekleniyor"
	case d.Pencere:
		d.Kip, d.Aciklama = protokol.MasaDurumPencere, "masa penceresi açık (mikrofon sayfada)"
		switch {
		case d.Kamera:
			d.Aciklama = "masa penceresi açık; kamera ve el kontrolü açık"
		case c.dinleyici:
			d.Aciklama = "masa penceresi açık (mikrofon sayfada; çift alkış kapatır)"
		}
	case !c.servisMasa:
		d.Kip, d.Aciklama = protokol.MasaDurumKapali, "masa kapalı (bu bilgisayarda)"
	case !c.masaIzni():
		d.Kip, d.Aciklama = protokol.MasaDurumIzinKapali, "Maestro'ya konuşma merkezden kapalı (yalnız yönetilir)"
	case c.destek == destekYok:
		d.Kip, d.Aciklama = protokol.MasaDurumMerkezKapali, "masa kapalı (merkez)"
	case !c.dinlemeIzni():
		// Merkez izni ust sinirdir: yerel duraklatma da olsa neden budur
		// (yerel tercih Durum.Duraklatildi ile ayrica bildirilir).
		d.Kip, d.Aciklama = protokol.MasaDurumKonsolKapali, "dinleme merkezden kapalı (pencere tepsiden açılabilir)"
	case c.yerelDuraklat:
		d.Kip, d.Aciklama = protokol.MasaDurumDuraklatildi, "dinleme duraklatıldı (tepsiden)"
	case c.kilitli:
		d.Kip, d.Aciklama = protokol.MasaDurumKilitli, "oturum kilitli: dinlenmiyor"
	case !c.konsolDinleme():
		if c.konsol != nil {
			d.Kip, d.Aciklama = protokol.MasaDurumKonsolKapali, "dinleme konsoldan kapatıldı"
		} else {
			d.Kip, d.Aciklama = protokol.MasaDurumBekliyor, "masa: merkez bekleniyor"
		}
	case c.calismaZamaniYok:
		d.Kip, d.Aciklama = protokol.MasaDurumHata, "WebView2 yok: pencere açılamaz"
	case c.dinleyici && !c.dinleyiciAc && c.dinleyiciHat != "":
		d.Kip, d.Aciklama = protokol.MasaDurumHata, "mikrofon açılamadı: "+c.dinleyiciHat
	case c.dinleyici && c.mikSessiz:
		ad := c.dinleyiciAygit
		if ad == "" {
			ad = "mikrofon"
		}
		d.Kip, d.Aciklama = protokol.MasaDurumMikrofonSessiz, "mikrofon ses vermiyor: "+ad
	case c.dinleyici:
		d.Kip, d.Aciklama = protokol.MasaDurumDinliyor, "çift alkış dinleniyor (mikrofon açık)"
	default:
		d.Kip, d.Aciklama = protokol.MasaDurumBekliyor, "masa: bekliyor"
	}
	return d
}
