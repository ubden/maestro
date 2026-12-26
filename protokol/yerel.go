package protokol

import (
	"encoding/json"
	"time"
)

// Bu dosya HTTP uclarinin (kayit ve yerel API) govdelerini tanimlar.

// HataYaniti, hata durumunda donen govdedir.
type HataYaniti struct {
	Hata    string    `json:"hata"`
	Adaylar []AjanAdi `json:"adaylar,omitempty"`
}

// AjanAdi, belirsiz ad cozumunde aday listesinin bir satiridir.
type AjanAdi struct {
	ID string `json:"id"`
	Ad string `json:"ad"`
}

// SaglikYaniti, /saglik ucunun govdesidir.
type SaglikYaniti struct {
	Ok    bool   `json:"ok"`
	Surum string `json:"surum"`
}

// KayitIstegi, ajanin eslestirme koduyla yolladigi govdedir.
type KayitIstegi struct {
	Kod   string `json:"kod"`
	Ad    string `json:"ad"`
	Bilgi Bilgi  `json:"bilgi"`
}

// KayitYaniti, basarili kaydin govdesidir. Belirtec yalniz burada gorunur.
type KayitYaniti struct {
	AjanID   string `json:"ajan_id"`
	Belirtec string `json:"belirtec"`
	Ad       string `json:"ad"`
}

// AjanOzeti, GET /yerel/ajanlar listesinin bir satiridir.
type AjanOzeti struct {
	ID         string    `json:"id"`
	Ad         string    `json:"ad"`
	Cevrimici  bool      `json:"cevrimici"`
	Varsayilan bool      `json:"varsayilan"`
	SonGorulme time.Time `json:"son_gorulme,omitzero"`
	Bilgi      Bilgi     `json:"bilgi"`
	Surum      string    `json:"surum"`
	Durum      string    `json:"durum"`
	// Izinler (2026-12-01), ajanin merkezdeki izinleridir (izin.go); eski
	// merkezde yok (okuyan taraf "bilinmiyor: hepsi acik" sayar).
	Izinler *AjanIzinleri `json:"izinler,omitempty"`
}

// KodIstegi, POST /yerel/kod govdesidir.
type KodIstegi struct {
	Ad string `json:"ad"`
}

// KodYaniti, uretilen eslestirme kodunu tasir.
type KodYaniti struct {
	Kod        string    `json:"kod"`
	Gecerlilik time.Time `json:"gecerlilik"`
}

// GorevIstegi, POST /yerel/gorev govdesidir.
type GorevIstegi struct {
	Ajan         string          `json:"ajan"`
	Tur          string          `json:"tur"`
	Arg          json.RawMessage `json:"arg,omitempty"`
	ZamanAsimiSn int             `json:"zaman_asimi_sn,omitempty"`
	Bekle        bool            `json:"bekle,omitempty"`
	// Kaynak (Asama 9, istege bagli), istegi kimin yaptigidir ("maestro-ajan:ubden",
	// "konsol:sahip@..."). Yalniz bilgi icindir (yerel surecler istedigini
	// yazabilir); merkez ekran ve girdi gorevlerinin kullanim kaydina yazar.
	Kaynak string `json:"kaynak,omitempty"`
}

// GorevYaniti, bekle:false iken donen govdedir.
type GorevYaniti struct {
	Gorev string `json:"gorev"`
}

// CiktiParcasi, birikmis ciktinin tek akistan gelen bir parcasidir.
type CiktiParcasi struct {
	Akis string `json:"akis"`
	Veri string `json:"veri"`
}

// GorevDurumu, GET /yerel/gorev/{id} govdesidir; ayni bicim diske de yazilir.
type GorevDurumu struct {
	Gorev        string          `json:"gorev"`
	Ajan         string          `json:"ajan"`
	AjanAd       string          `json:"ajan_ad"`
	Tur          string          `json:"tur"`
	Durum        string          `json:"durum"`
	Baslangic    time.Time       `json:"baslangic"`
	Bitis        time.Time       `json:"bitis,omitzero"`
	ZamanAsimiSn int             `json:"zaman_asimi_sn"`
	Kod          int             `json:"kod"`
	Hata         string          `json:"hata"`
	Sonuc        json.RawMessage `json:"sonuc,omitempty"`
	Cikti        []CiktiParcasi  `json:"cikti"`
}

// AjanIstegi, yalniz ajan adi/kimligi tasiyan govdedir (POST /yerel/varsayilan).
type AjanIstegi struct {
	Ajan string `json:"ajan"`
}

// AdIstegi, POST /yerel/ajan/{id}/ad govdesidir.
type AdIstegi struct {
	Ad string `json:"ad"`
}

// TamamYaniti, govdesi onemsiz basarili islemlerde doner.
type TamamYaniti struct {
	Ok bool   `json:"ok"`
	ID string `json:"id,omitempty"`
	Ad string `json:"ad,omitempty"`
}

// --- Dosya aktarimi (Asama 2.2) ---
//
// Asagidaki uclarin yaniti, istek gecerliyse ve ajanlar cozulduyse akislidir:
// satir satir JSON, once "cikti" cerceveleri (ilerleme ve bilgi satirlari),
// sonda tek "bitti" cercevesi. Cercevelerdeki "gorev" alani bos olabilir.

// DosyaAlIstegi, POST /yerel/dosya/al govdesidir.
type DosyaAlIstegi struct {
	Ajan string `json:"ajan"`
	// Yol, ajandaki mutlak yol ya da desendir. Desen masaustu, belgeler ve
	// indirilenler altinda aranir; tek eslesme yoksa aktarim yapilmaz.
	Yol          string `json:"yol"`
	ZamanAsimiSn int    `json:"zaman_asimi_sn,omitempty"`
}

// AktarimNesnesi, S3'teki gecici aktarim nesnesidir.
type AktarimNesnesi struct {
	Ref           string    `json:"ref"` // s3://<kova>/<anahtar>
	Anahtar       string    `json:"anahtar"`
	Ad            string    `json:"ad"`
	Boyut         int64     `json:"boyut"`
	Sha256        string    `json:"sha256"`
	Olusturma     time.Time `json:"olusturma"`
	SonGecerlilik time.Time `json:"son_gecerlilik"`   // temizlikte silinecegi an
	Kaynak        string    `json:"kaynak,omitempty"` // yukleyen ajanin kimligi ya da "merkez"
}

// CokAdaySonucu, desene birden cok dosya uydugunda (hata cok_aday) bitti.sonuc alanidir.
type CokAdaySonucu struct {
	Adaylar []Dosya `json:"adaylar"`
}

// DosyaGonderIstegi, POST /yerel/dosya/gonder govdesidir. Ref ya da YerelYol
// verilir; YerelYol merkezin kendi diskindeki dosyadir (once S3'e yuklenir).
type DosyaGonderIstegi struct {
	Ajan         string `json:"ajan"`
	Ref          string `json:"ref,omitempty"`
	YerelYol     string `json:"yerel_yol,omitempty"`
	Hedef        string `json:"hedef,omitempty"` // dosya_indir.yol; bossa indirilenler
	Ac           bool   `json:"ac,omitempty"`
	UstuneYaz    bool   `json:"ustune_yaz,omitempty"`
	ZamanAsimiSn int    `json:"zaman_asimi_sn,omitempty"`
}

// DosyaGonderSonucu, gonder ve aktar islemlerinin bitti.sonuc alanidir.
type DosyaGonderSonucu struct {
	Nesne   AktarimNesnesi  `json:"nesne"`
	Indirme DosyaIndirSonuc `json:"indirme"`
	// Silindi, aktar isleminde nesnenin indirmeden sonra silindigini soyler.
	Silindi bool `json:"silindi,omitempty"`
}

// DosyaIndirPiIstegi, POST /yerel/dosya/indir-pi govdesidir: nesne merkezin
// kendi diskine indirilir.
type DosyaIndirPiIstegi struct {
	Ref       string `json:"ref"`
	Yol       string `json:"yol"` // dosya ya da klasor (var olan ya da ayiracla biten)
	UstuneYaz bool   `json:"ustune_yaz,omitempty"`
}

// DosyaAktarIstegi, POST /yerel/dosya/aktar govdesidir.
type DosyaAktarIstegi struct {
	Kaynak       string `json:"kaynak"`
	Hedef        string `json:"hedef"`
	Yol          string `json:"yol"`                 // kaynaktaki mutlak yol ya da desen
	HedefYol     string `json:"hedef_yol,omitempty"` // dosya_indir.yol; bossa indirilenler
	Ac           bool   `json:"ac,omitempty"`
	UstuneYaz    bool   `json:"ustune_yaz,omitempty"`
	ZamanAsimiSn int    `json:"zaman_asimi_sn,omitempty"`
}

// TemizlikSonucu, POST /yerel/dosya/temizle yanitidir (akissiz JSON).
type TemizlikSonucu struct {
	Silinen     int `json:"silinen"`      // silinen eski nesne
	IptalEdilen int `json:"iptal_edilen"` // iptal edilen yarim cok parcali yukleme
	Kalan       int `json:"kalan"`        // onekin altinda kalan nesne
}

// --- Yerel ag (Asama 2.3) ---

// UyandirIstegi, POST /yerel/uyandir govdesidir (yanit akislidir).
type UyandirIstegi struct {
	// Hedef, ajan adi/kimligi ya da ham MAC adresidir. Ham MAC icin Ag ya da
	// Uzerinden zorunludur.
	Hedef     string `json:"hedef"`
	Ag        string `json:"ag,omitempty"`        // CIDR, ornek 192.168.1.0/24
	Uzerinden string `json:"uzerinden,omitempty"` // paketi gonderecek ajan
	// BekleSn, hedef ajanin cevrimici olmasinin en cok kac saniye beklenecegidir
	// (bossa 90, 0 beklemez). Ham MAC bilinen bir ajana ait degilse beklenmez.
	BekleSn *int `json:"bekle_sn,omitempty"`
}

// UyandirSonucu, uyandir isleminin bitti.sonuc alanidir.
type UyandirSonucu struct {
	Hedef          string   `json:"hedef"` // ajan kimligi ya da MAC
	HedefAd        string   `json:"hedef_ad,omitempty"`
	Uzerinden      string   `json:"uzerinden,omitempty"`
	UzerindenAd    string   `json:"uzerinden_ad,omitempty"`
	Ag             string   `json:"ag,omitempty"`
	Yayin          string   `json:"yayin,omitempty"`
	Macler         []string `json:"macler,omitempty"`
	ZatenCevrimici bool     `json:"zaten_cevrimici,omitempty"`
	Beklendi       bool     `json:"beklendi,omitempty"`
	Uyandi         bool     `json:"uyandi"`
	SureSn         int      `json:"sure_sn,omitempty"`
}

// Olay adlari (GET /yerel/olaylar).
const (
	OlayBaglandi     = "baglandi"
	OlayKoptu        = "koptu"
	OlayGorevBasladi = "gorev_basladi"
	OlayGorevBitti   = "gorev_bitti"
	OlayKaydoldu     = "kaydoldu"
	OlayIptalEdildi  = "iptal_edildi"

	// Asama 3.
	OlayVeda             = "veda"                   // ajan bilerek ayriliyor (neden: Veda nedeni)
	OlayBilgiDegisti     = "bilgi_degisti"          // ajan bilgisini yeniledi (oturum, kilit, yetenekler)
	OlayBeklenmedikKoptu = "ajan_beklenmedik_koptu" // ajan veda etmeden koptu ve bekleme suresince donmedi
)

// Olay, sunucu-gonderimli olay akisinin veri govdesidir.
type Olay struct {
	Olay  string    `json:"olay"`
	Zaman time.Time `json:"zaman"`
	Ajan  string    `json:"ajan,omitempty"`
	Ad    string    `json:"ad,omitempty"`
	Gorev string    `json:"gorev,omitempty"`
	Tur   string    `json:"tur,omitempty"`
	Kod   *int      `json:"kod,omitempty"`
	Hata  string    `json:"hata,omitempty"`
	// Neden, veda'da ajanin bildirdigi neden, ajan_beklenmedik_koptu'da
	// kopusun merkezce gorulen bicimidir (nabiz_yok, kapandi, koptu).
	Neden string `json:"neden,omitempty"`
	// SonGorulme, ajan_beklenmedik_koptu'da ajandan son cercevenin geldigi andir.
	SonGorulme time.Time `json:"son_gorulme,omitzero"`
}

// Kopus nedenleri (ajan_beklenmedik_koptu.neden).
const (
	KopusNabizYok = "nabiz_yok" // 3 nabiz araligi boyunca cerceve gelmedi
	KopusKapandi  = "kapandi"   // ajan WebSocket'i veda etmeden kapatti
	KopusKoptu    = "koptu"     // baglanti hatayla kesildi
)

// --- Durdurma kodu (Asama 3.3) ---

// DurdurmaKoduIstegi, POST /yerel/durdurma-kodu govdesidir.
type DurdurmaKoduIstegi struct {
	Ajan   string `json:"ajan"`
	Islem  string `json:"islem,omitempty"`   // durdur (varsayilan) | kaldir
	SureSn int    `json:"sure_sn,omitempty"` // bossa 600; en cok 86400
}

// DurdurmaKoduYaniti, uretilen kodu bir kez tasir. Kod merkezde saklanmaz.
type DurdurmaKoduYaniti struct {
	Kod        string    `json:"kod"`
	Islem      string    `json:"islem"`
	Gecerlilik time.Time `json:"gecerlilik"` // ajanin bildirdigi (yoksa merkezin hesapladigi)
	Ajan       string    `json:"ajan"`
	Ad         string    `json:"ad"`
}
