package protokol

import (
	"reflect"
	"time"
)

// Bu dosya Asama 7.3 (masa tuneli) eklerini tutar. Hepsi eklemelidir: eski
// merkez masa_bilet_iste ve masa_bilet_iptal cercevelerini tanimaz ve yok
// sayar (ajan yanit beklerken zaman asimina duser); eski ajan bunlari hic
// yollamaz ve masa_bilet cercevesini almaz.
//
// Akis (ayrinti PROTOKOL.md, "Masa tuneli"): kullanici oturumundaki parca
// bileti servisten boru uzerinden ister; servis merkeze kendi WebSocket'i
// uzerinden masa_bilet_iste yollar; merkez kisa omurlu bileti masa_bilet ile
// dondurur. Ajan belirteci kullanici oturumuna hic inmez; bilet yalniz
// /pwa/ajan/masa/* uclarinda ve yalniz o ajan bagliyken gecerlidir.

// Yeni mesaj turleri.
const (
	// TMasaBiletIste (ajan -> merkez): masa bileti ister ya da yeniler.
	TMasaBiletIste = "masa_bilet_iste"
	// TMasaBilet (merkez -> ajan): masa_bilet_iste'nin yanitidir.
	TMasaBilet = "masa_bilet"
	// TMasaBiletIptal (ajan -> merkez): bir oturumun butun biletlerini iptal
	// eder (o oturumdaki parca ayrildi).
	TMasaBiletIptal = "masa_bilet_iptal"
)

// MasaBiletIste, masa_bilet_iste cercevesidir.
type MasaBiletIste struct {
	// Istek, ajanin sectigi istek kimligidir; yanitta aynen doner.
	Istek string `json:"istek"`
	// Oturum, bileti isteyen parcanin Windows oturum kimligidir. Servis bunu
	// borunun dogruladigi oturumdan doldurur (parcanin beyanindan degil).
	Oturum uint32 `json:"oturum"`
	// Yenile, yenilenecek gecerli bilettir (bos: yeni bilet). Yenilenen
	// bilet ayni "aile"de kalir: o biletle acilmis masa baglantilari kapanmaz.
	Yenile string `json:"yenile,omitempty"`
}

// MasaBilet, masa_bilet cercevesidir. Hata doluysa bilet yoktur.
type MasaBilet struct {
	Istek string `json:"istek"`
	// Bilet, gizli degerdir; gunluge yazilmaz, URL'ye konmaz.
	Bilet string `json:"bilet,omitempty"`
	// SureSn, biletin verildigi andan itibaren gecerlilik suresidir. Alan
	// taraf bitisi KENDI saatiyle hesaplar (saat farki onemsizlesir).
	SureSn int `json:"sure_sn,omitempty"`
	// Gecerlilik, merkezin saatine gore bitis anidir (bilgi icin).
	Gecerlilik time.Time `json:"gecerlilik,omitzero"`
	// Hata: masa_yok, masa_kapali, masa_izin_yok, bilet_gecersiz, cok_fazla_istek, gecersiz_istek.
	Hata string `json:"hata,omitempty"`
}

// MasaBiletIptal, masa_bilet_iptal cercevesidir.
type MasaBiletIptal struct {
	Oturum uint32 `json:"oturum"`
}

func (*MasaBiletIste) MesajTuru() string  { return TMasaBiletIste }
func (*MasaBilet) MesajTuru() string      { return TMasaBilet }
func (*MasaBiletIptal) MesajTuru() string { return TMasaBiletIptal }

const (
	// MasaYolu, merkezde masa tunelinin yol onekidir (/pwa/ajan/masa/*;
	// tunel oneki olmadan /masa/*).
	MasaYolu = "/masa"
	// BaslikBilet, tepsi vekilinin merkeze yolladigi bileti tasir (HTTP ve
	// WebSocket el sikismasi). Bilet hicbir zaman sorguda (URL) tasinmaz.
	BaslikBilet = "X-Maestro-Bilet"
	// BaslikMasa, merkezin panele ilettigi istekte ajan kimligidir. Panel
	// bunu yalniz panelin yerel anahtariyla (X-Maestro-Yerel) birlikte
	// gelirse "masa baglantisi" sayar.
	BaslikMasa = "X-Maestro-Masa"
	// BaslikMasaOturum, merkezin panele ilettigi istekte biletin bagli
	// oldugu Windows oturum kimligidir (ondalik). Linux'taki yerel masa
	// biletinde (ajan/masayerel) bileti alan surecin uid'idir.
	BaslikMasaOturum = "X-Maestro-Masa-Oturum"
	// MasaBiletOmruSn, biletin varsayilan omrudur (10 dakika).
	MasaBiletOmruSn = 600
)

// YetenekMasaYerel (SENSEI, 2026-11-30), Linux ajaninin servis kipinde yerel
// masa bileti soketini actigini soyler (ajan/masayerel; servis --masa-yerel).
// Yalniz soket gercekten acildiysa bildirilir. Bilet kurali merkezde
// degismez: masa_bilet_iste'nin oturum alani bileti alan surecin uid'idir.
const YetenekMasaYerel = "masa_yerel"

// KapanisMasaBilet, masa WebSocket'inin bilet bittigi icin (suresi doldu,
// iptal edildi, ajan koptu) kapandigini soyler (uygulamaya ozel aralik).
const KapanisMasaBilet = 4011

// Masa hata kodlari.
const (
	HataMasaYok       = "masa_yok"       // merkezde masa tuneli yapilandirilmamis
	HataMasaKapali    = "masa_kapali"    // ajanda masa kipi kapali (ayar "masa")
	HataBiletGecersiz = "bilet_gecersiz" // yenilenmek istenen bilet gecersiz ya da suresi dolmus
)

// MasaBilgisi, bilgi.masa alanidir (Asama 7.5): ajanin sesli masaustu
// durumu. Alanlar her zaman yazilir (false da); alanin kendisi istege
// baglidir.
type MasaBilgisi struct {
	// Acik, ajan ayari "masa"dir (servisin masa.json'u ya da --masa;
	// varsayilan acik). Kapaliyken oturum parcalari mikrofonu hic dinlemez.
	Acik bool `json:"acik"`
	// Dinleme, bir oturumda alkis dinleyicisi mikrofonu yakaliyor.
	Dinleme bool `json:"dinleme"`
	// Pencere, bir oturumda masa penceresi acik (ya da aciliyor).
	Pencere bool `json:"pencere"`
	// Mikrofon, ajan su anda mikrofonu kullaniyor (dinleyici ya da pencere).
	Mikrofon bool `json:"mikrofon"`
	// Kamera (Asama 8.3), bir oturumda kamera ile el kontrolu acik (ya da
	// aciliyor). Yalniz acikken yazilir (eski merkez ve konsol alani bilmez).
	Kamera bool `json:"kamera,omitempty"`
	// Durum, tercih edilen oturumdaki parcanin kisa durum kodudur (bos
	// olabilir): MasaDurum* sabitleri.
	Durum string `json:"durum,omitempty"`
	// YerelDuraklat (2026-12-01, izinler), dinleme tepsiden yerelde
	// duraklatildi (merkez izninden ayri; merkez izni acilinca da surer).
	// Yalniz doluyken yazilir.
	YerelDuraklat bool `json:"yerel_duraklat,omitempty"`
	// Mikrofon secimi ve sessizlik uyarisi (2026-12-01). Hepsi eklemedir ve
	// yalniz doluyken yazilir: eski merkez ve konsol alanlari bilmez, atar.
	//
	// Mikrofonlar, tercih edilen oturumdaki etkin kayit aygitlaridir (en cok
	// MikrofonEnCok; konsoldaki ajan kartinda alkis mikrofonu secimi icin).
	Mikrofonlar []MikrofonBilgisi `json:"mikrofonlar,omitempty"`
	// MikrofonAdi, alkis dinleyicisinin su an kullandigi kayit aygitidir.
	MikrofonAdi string `json:"mikrofon_adi,omitempty"`
	// MikrofonYedek: konsolda secilen mikrofon takili degil; dinleyici
	// Windows'un varsayilan kayit aygitini kullaniyor (takilinca seciliye doner).
	MikrofonYedek bool `json:"mikrofon_yedek,omitempty"`
	// MikrofonSessiz: dinleyici calisiyor ama mikrofon ses vermiyor (gurultu
	// tabani dijital sessizlikte; kapak ya da mikrofon tusu kapali olabilir).
	MikrofonSessiz bool `json:"mikrofon_sessiz,omitempty"`
}

// MikrofonBilgisi, bir kayit aygitidir (bilgi.masa.mikrofonlar).
type MikrofonBilgisi struct {
	// Ad, Windows'taki aygit adidir (PKEY_Device_FriendlyName).
	Ad string `json:"ad"`
	// Kimlik, Windows uc nokta kimligidir (IMMDevice::GetId).
	Kimlik string `json:"kimlik"`
	// Varsayilan: Windows'un varsayilan kayit aygiti.
	Varsayilan bool `json:"varsayilan,omitempty"`
}

// Mikrofon listesinin sinirlari (ajan kirpar; panel de denetler).
const (
	MikrofonEnCok       = 16
	MikrofonAdEnCok     = 160 // bayt
	MikrofonKimlikEnCok = 256 // bayt
)

// Esit, iki masa bilgisinin ayni olup olmadigidir (Mikrofonlar dilim
// oldugu icin yapi == ile karsilastirilamaz; bos ve nil liste esittir).
func (b MasaBilgisi) Esit(o MasaBilgisi) bool {
	if len(b.Mikrofonlar) == 0 {
		b.Mikrofonlar = nil
	}
	if len(o.Mikrofonlar) == 0 {
		o.Mikrofonlar = nil
	}
	return reflect.DeepEqual(b, o)
}

// Masa durum kodlari (MasaBilgisi.Durum; konsol ve tepsi icin).
const (
	MasaDurumKapali       = "kapali"        // ajan ayari masa kapali
	MasaDurumMerkezKapali = "merkez_kapali" // merkezde masa tuneli yok (ya da panel masa uclarini bilmiyor)
	MasaDurumBekliyor     = "bekliyor"      // merkez destegi henuz bilinmiyor (baglanti bekleniyor)
	MasaDurumDuraklatildi = "duraklatildi"  // tepsiden yerel olarak duraklatildi
	MasaDurumKonsolKapali = "konsol_kapali" // konsoldaki ajan kartindan dinleme kapatildi
	MasaDurumKilitli      = "kilitli"       // oturum kilitli ya da bagli degil
	MasaDurumDinliyor     = "dinliyor"      // cift alkis dinleniyor
	MasaDurumPencere      = "pencere"       // masa penceresi acik ya da aciliyor
	MasaDurumHata         = "hata"          // dinleyici ya da pencere acilamiyor (mikrofon yok, WebView2 yok)
	MasaDurumParcaYok     = "parca_yok"     // oturumda bagli parca yok
	// MasaDurumMikrofonSessiz (2026-12-01): dinleyici calisiyor ama mikrofon
	// ses vermiyor (bkz. MasaBilgisi.MikrofonSessiz). Eski konsol kodu bilmez.
	MasaDurumMikrofonSessiz = "mikrofon_sessiz"
)
