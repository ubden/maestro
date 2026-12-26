package protokol

// Ajan izinleri (2026-12-01, sahibinin karari): her ajanin Maestro'YA soz
// ve komut gonderip gonderemeyecegi MERKEZDE saklanir ve merkez ile panel
// tarafindan zorlanir; ajana guvenilmez, ajan yalniz gorunumunu (dinleyici,
// pencere, tepsi) buna uydurur. Maestro'nun ajani yonetmesi (calistir, ekran,
// fare, dosya, tv...) bu izinlerden ETKILENMEZ.
//
// Hepsi eklemelidir: eski ajan "izinler" cercevesini tanimaz ve yok sayar
// (zorlama yine merkezde ve panelde calisir); eski merkez cerceveyi hic
// yollamaz, ajan izinleri bilinmez sayar (bugunku davranis: hepsi acik).

// TIzinler (merkez -> ajan): ajanin guncel izinleri. Merkez her hosgeldin'den
// hemen sonra ve izin degisince yollar (ajan cevrimdisiyken degisen izin
// baglaninca iletilir).
const TIzinler = "izinler"

// AjanIzinleri, ajan basina izinlerdir. Merkez izni UST SINIRDIR: ajanin
// yerel tercihi (tepsiden "Dinlemeyi duraklat") yalniz daraltir; etkin durum
// = merkez izni VE yerel tercih.
type AjanIzinleri struct {
	// Masa: bu ajandan Maestro'ya soz/komut gelebilir mi (masa penceresi,
	// SENSEI ses terminali). Kapaliyken merkez masa bileti vermez
	// (masa_izin_yok), panel bu ajanin masa baglantisini reddeder ve acik
	// baglantiyi kapatir; ajan cift alkis dinleyicisini durdurur.
	Masa bool `json:"masa"`
	// Dinleme: cift alkisla uyanma (surekli mikrofon dinleme). Kapaliyken
	// masa aciksa pencere tepsiden elle acilabilir. Masa kapaliyken dinleme
	// de etkin degildir.
	Dinleme bool `json:"dinleme"`
	// El: kamerayla el kontrolu bu cihazda kullanilabilir mi.
	El bool `json:"el"`
	// Ogretme (Otonom Asama 3, 2026-12-11): "gostererek ogretme"; Maestro bu
	// cihazda sahibinin tarayicida gosterdigi isi kaydedebilir mi
	// (tarayici/kayit_baslat). Varsayilan KAPALI; mevcut ajanlarin gecisinde
	// de kapali kalir (TumuAcik onu acmaz). Tekrar bu izne bagli degildir.
	Ogretme bool `json:"ogretme"`
}

// TumuAcik, mevcut ajanlarin gecis degeridir (bugunku davranis korunur;
// sonradan eklenen ogretme izni KAPALI kalir).
func TumuAcik() AjanIzinleri { return AjanIzinleri{Masa: true, Dinleme: true, El: true} }

// TumuKapali, yeni eklenen ajanin varsayilanidir (sahibi konsoldan acar).
func TumuKapali() AjanIzinleri { return AjanIzinleri{} }

// DinlemeEtkin, dinlemenin merkezce izinli olup olmadigidir (masa da acik olmali).
func (a AjanIzinleri) DinlemeEtkin() bool { return a.Masa && a.Dinleme }

// Izinler, izinler cercevesidir.
type Izinler struct {
	AjanIzinleri
}

func (*Izinler) MesajTuru() string { return TIzinler }

// Izin adlari (yerel API, komut satiri, gunluk).
const (
	IzinMasa    = "masa"
	IzinDinleme = "dinleme"
	IzinEl      = "el"
	IzinOgretme = "ogretme"
)

// IzinAdlari, izinlerin sabit sirasidir.
var IzinAdlari = []string{IzinMasa, IzinDinleme, IzinEl, IzinOgretme}

// Deger, adi verilen iznin degeridir (bilinmeyen ad false, false).
func (a AjanIzinleri) Deger(ad string) (deger, var_ bool) {
	switch ad {
	case IzinMasa:
		return a.Masa, true
	case IzinDinleme:
		return a.Dinleme, true
	case IzinEl:
		return a.El, true
	case IzinOgretme:
		return a.Ogretme, true
	}
	return false, false
}

// HataMasaIzinYok, masa_bilet_iste'nin yanitidir: bu ajandan Maestro'ya
// konusma merkezden (sahibi, konsol) kapatildi. masa_yok (tunel yok) ve
// masa_kapali'dan (ajanin kendi ayari) ayridir. Merkez bu kodu yalniz
// YetenekIzin bildiren ajana verir; eski ajana masa_yok verir (eski ajan
// masa_yok'ta mikrofonu birakir ve 10 dk'da bir yeniden bakar).
const HataMasaIzinYok = "masa_izin_yok"

// YetenekIzin, ajanin izinler cercevesini anladigini ve masa_izin_yok'u
// tanidigini soyler.
const YetenekIzin = "izin"

// KapanisNedenIzin, masa baglantisinin izin kapatildigi icin kapandigini
// soyler (KapanisMasaBilet'in aciklamasi).
const KapanisNedenIzin = "izin_kapali"

// MasaDurumIzinKapali (MasaBilgisi.Durum): bu cihazdan Maestro'ya konusma
// merkezden kapali (masa izni). Dinleme izni kapaliysa durum konsol_kapali'dir.
const MasaDurumIzinKapali = "izin_kapali"

// OlayIzinDegisti (GET /yerel/olaylar): ajanin izinleri degisti. Neden alani
// degisen izinlerin kisa ozetidir ("masa:kapali,el:acik").
const OlayIzinDegisti = "izin_degisti"

// IzinIstegi, POST /yerel/ajan/{id}/izin govdesidir: verilen alanlar
// degisir, verilmeyenler kalir. En az bir alan verilmelidir.
type IzinIstegi struct {
	Masa    *bool `json:"masa,omitempty"`
	Dinleme *bool `json:"dinleme,omitempty"`
	El      *bool `json:"el,omitempty"`
	Ogretme *bool `json:"ogretme,omitempty"`
	// Kaynak, istegi kimin yaptigidir ("konsol:sahip@...", "maestro-ajan:ubden");
	// yalniz gunluk icindir.
	Kaynak string `json:"kaynak,omitempty"`
}

// IzinYaniti, POST /yerel/ajan/{id}/izin yanitidir.
type IzinYaniti struct {
	Ok      bool         `json:"ok"`
	ID      string       `json:"id"`
	Ad      string       `json:"ad"`
	Izinler AjanIzinleri `json:"izinler"`
	// Degisti, en az bir izin gercekten degisti mi.
	Degisti bool `json:"degisti"`
	// Iletildi, yeni izinler ajana hemen iletildi mi (cevrimdisiyse baglaninca iletilir).
	Iletildi bool `json:"iletildi"`
}
