// Paket protokol, merkez ile ajanin ortak mesaj tanimlarini tutar.
// Tek dogruluk kaynagi ayni klasordeki PROTOKOL.md dosyasidir.
package protokol

import (
	"encoding/json"
	"errors"
	"fmt"
	"regexp"
	"strconv"
	"strings"
	"time"
)

const (
	// ProtokolSurumu, merhaba mesajinda bildirilen protokol surumudur.
	ProtokolSurumu = 1
	// EnBuyukCerceve, tek bir WebSocket cercevesinin en buyuk boyutudur (1 MiB).
	EnBuyukCerceve = 1 << 20
	// VarsayilanNabizSn, hosgeldin mesajindaki varsayilan nabiz araligidir.
	VarsayilanNabizSn = 20
	// EnCokEszamanliGorev, bir ajanin ayni anda yuruttugu en cok gorev sayisidir.
	EnCokEszamanliGorev = 4
	// VarsayilanZamanAsimiSn, gorevde zaman asimi verilmediginde kullanilir.
	VarsayilanZamanAsimiSn = 600
	// VarsayilanClaudeZamanAsimiSn, claude gorevinin varsayilan suresidir.
	VarsayilanClaudeZamanAsimiSn = 1800
	// VarsayilanAktarimZamanAsimiSn, dosya_yukle ve dosya_indir gorevlerinin
	// varsayilan suresidir (buyuk dosyalar yavas baglantida uzun surer).
	VarsayilanAktarimZamanAsimiSn = 4 * 60 * 60
	// EnCokZamanAsimiSn, kabul edilen en uzun gorev suresidir (24 saat).
	EnCokZamanAsimiSn = 24 * 60 * 60
	// TekParcaSiniri, tek hazir imzali PUT ile yuklenen en buyuk dosyadir
	// (64 MiB); daha buyugu cok parcali yuklenir.
	TekParcaSiniri = 64 << 20
	// ClaudeSonucSiniri, bitti.sonuc.sonuc metninin en cok bayt sayisidir.
	ClaudeSonucSiniri = 64 << 10

	// YolOneki, tunelin oldugu gibi ilettigi yol onekidir.
	YolOneki = "/pwa/ajan"

	// BaslikAjan, WebSocket isteginde ajan kimligini tasir.
	BaslikAjan = "X-Maestro-Ajan"
	// BaslikYerel, yerel API anahtarini tasir.
	BaslikYerel = "X-Maestro-Yerel"
	// BaslikGorev, akisli gorev yanitinda gorev kimligini tasir.
	BaslikGorev = "X-Maestro-Gorev"
)

// WebSocket kapanis kodlari (uygulamaya ozel aralik).
const (
	KapanisYerineGecildi = 4001 // ayni ajan ikinci kez baglandi
	KapanisIptal         = 4003 // ajan kimligi iptal edildi
)

// Mesaj turleri ("t" alani).
const (
	TMerhaba   = "merhaba"
	TCikti     = "cikti"
	TBitti     = "bitti"
	TNabiz     = "nabiz"
	THosgeldin = "hosgeldin"
	TGorev     = "gorev"
	TIptal     = "iptal"
)

// Gorev turleri ("tur" alani).
const (
	TurKabuk      = "kabuk"
	TurClaude     = "claude"
	TurDosyaYukle = "dosya_yukle"
	TurDosyaIndir = "dosya_indir"
	TurDosyaBul   = "dosya_bul"
	TurWol        = "wol"
	TurYokla      = "yokla"
	TurKilitle    = "kilitle"
	TurGuncelle   = "guncelle"
)

// Hata kodlari. Ilk bolum PROTOKOL.md'de adi gecenlerdir.
const (
	HataDesteklenmiyor = "desteklenmiyor"
	HataMesgul         = "mesgul"
	HataZamanAsimi     = "zaman_asimi"
	HataIptal          = "iptal"
	HataKodGecersiz    = "kod_gecersiz"
	HataAjanYok        = "ajan_yok"
	HataBelirsiz       = "belirsiz"
	HataCevrimdisi     = "cevrimdisi"

	// Asagidakiler belgede adi gecmeyen ama gereken ek kodlardir.
	HataGecersizArg    = "gecersiz_arg"    // gorev argumani eksik ya da bozuk
	HataKabukYok       = "kabuk_yok"       // istenen kabuk bu cihazda yok
	HataBaslatilamadi  = "baslatilamadi"   // surec baslatilamadi
	HataGonderilemedi  = "gonderilemedi"   // wol paketi hicbir hedefe gonderilemedi
	HataIcHata         = "ic_hata"         // beklenmeyen ic hata
	HataBaglantiKoptu  = "baglanti_koptu"  // gorev surerken ajan baglantisi koptu
	HataGecersizIstek  = "gecersiz_istek"  // istek govdesi bozuk
	HataCokFazlaIstek  = "cok_fazla_istek" // hiz siniri asildi
	HataYetkisiz       = "yetkisiz"        // belirtec ya da yerel anahtar gecersiz
	HataYasak          = "yasak"           // yerel API'ye disaridan erisim
	HataGorevYok       = "gorev_yok"       // gorev kimligi bilinmiyor
	HataGorevBitmis    = "bitmis"          // gorev zaten bitmis
	HataAdKullanimda   = "ad_kullanimda"   // ad baska bir ajanda
	HataProtokolSurumu = "protokol_surumu" // ajan baska bir protokol surumu konusuyor

	// Asama 2 (claude, dosya, yerel ag).
	HataClaudeYok      = "claude_yok"       // claude ikilisi bu cihazda bulunamadi
	HataDosyaYok       = "dosya_yok"        // dosya bulunamadi
	HataParcaliGerekli = "parcali_gerekli"  // dosya tek parca sinirindan buyuk; cok parcali yukleme gerekir
	HataURLSuresiDoldu = "url_suresi_doldu" // hazir imzali adres reddedildi (HTTP 403; suresi dolmus olabilir)
	HataAktarim        = "aktarim_hatasi"   // S3'e ya da S3'ten aktarim basarisiz
	HataOzetUyusmuyor  = "ozet_uyusmuyor"   // indirilen dosyanin SHA-256 ozeti tutmadi
	HataDosyaDegisti   = "dosya_degisti"    // dosya yuklenirken boyutu degisti
	HataYazilamadi     = "yazilamadi"       // hedef dosya ya da klasor yazilamadi
	HataS3Yok          = "s3_yok"           // merkezde S3 ayari ya da kimlik bilgisi yok
	HataCokAday        = "cok_aday"         // desene birden cok dosya uydu; aktarim yapilmadi
	HataNesneYok       = "nesne_yok"        // S3 nesnesi bulunamadi
	HataOrtakAgYok     = "ortak_ag_yok"     // hedefle ayni agda cevrimici ajan yok
	HataUyanmadi       = "uyanmadi"         // hedef bekleme suresinde cevrimici olmadi
)

// Cikti akislari.
const (
	AkisOut = "out"
	AkisErr = "err"
)

// Ajan durumlari.
const (
	DurumEtkin = "etkin"
	DurumIptal = "iptal"
)

// Gorev durumlari.
const (
	GorevCalisiyor = "calisiyor"
	GorevBitti     = "bitti"
)

// Yetenek adlari.
const (
	YetenekKabuk    = "kabuk"
	YetenekClaude   = "claude"
	YetenekDosya    = "dosya"
	YetenekWol      = "wol"
	YetenekYokla    = "yokla"
	YetenekOturum   = "oturum"
	YetenekTarayici = "tarayici"
	// YetenekKabukGizli: kabuk gorevindeki gizli alanini uygular. Eski ajan
	// alani sessizce yok sayardi; bu yuzden merkez yetenege bakar.
	YetenekKabukGizli = "kabuk_gizli"
)

// AgArayuzu, ajanin bir ag kartini anlatir.
type AgArayuzu struct {
	Ad   string `json:"ad"`
	Mac  string `json:"mac"`
	IP   string `json:"ip"`
	CIDR string `json:"cidr"`
	// Kablolu, kartin kablolu (Ethernet) mi kablosuz mu oldugudur; ajan
	// anlayamadiysa alan hic yazilmaz. Merkez uyandirmada kabloluyu one alir.
	Kablolu *bool `json:"kablolu,omitempty"`
}

// ArayuzUyanma, Linux'ta bir ag kartinin uyandirma ayaridir
// (/sys/class/net/<ad>/device/power/wakeup icerigi: "enabled" ya da "disabled").
type ArayuzUyanma struct {
	Ad    string `json:"ad"`
	Durum string `json:"durum"`
}

// UyanmaBilgisi, cihazin uzaktan uyandirilabilirligine dair salt okunur
// tanilamadir. Her alan istege baglidir; okunamayan alan yazilmaz.
type UyanmaBilgisi struct {
	// HizliBaslatma, Windows'ta Hizli Baslatma (HiberbootEnabled) acik mi.
	HizliBaslatma *bool `json:"hizli_baslatma,omitempty"`
	// Uyandiranlar, Windows'ta "powercfg /devicequery wake_armed" ciktisidir
	// (bos liste: hicbir aygit uyandiramaz).
	Uyandiranlar []string `json:"uyandiranlar,omitzero"`
	// Arayuzler, Linux'ta ag kartlarinin uyandirma ayaridir.
	Arayuzler []ArayuzUyanma `json:"arayuzler,omitzero"`
	// Hata, tanilamanin bir bolumu okunamadiysa kisa aciklamadir.
	Hata string `json:"hata,omitempty"`
}

// Bilgi, ajanin kendini tanittigi alandir.
type Bilgi struct {
	OS         string         `json:"os"`
	Arch       string         `json:"arch"`
	Host       string         `json:"host"`
	Kullanici  string         `json:"kullanici"`
	Yetenekler []string       `json:"yetenekler"`
	Ag         []AgArayuzu    `json:"ag"`
	Uyanma     *UyanmaBilgisi `json:"uyanma,omitempty"`
	// Kilitli, servis kipinde gorevlerin gittigi oturumun kilitli olup
	// olmadigidir; bilinmiyorsa (konsol kipi, oturum yok) yazilmaz.
	Kilitli *bool `json:"kilitli,omitempty"`
	// Oturumlar, servis kipinde etkilesimli oturumlardir (konsol kipinde yok).
	Oturumlar []OturumOzeti `json:"oturumlar,omitzero"`
	// Guncelleme, Asama 4: ajanin kendini guncelleme durumu (eski ajanda yok).
	Guncelleme *GuncellemeBilgisi `json:"guncelleme,omitempty"`
	// Koruma, gorev 3.6: Windows servisinin guvenlik duvari kurali ve
	// Defender dislamasi durumu (yalniz Windows servis kipinde, denetim
	// bittikten sonra; eski ajanda ve konsol kipinde yok).
	Koruma *KorumaBilgisi `json:"koruma,omitempty"`
	// Masa, Asama 7.5: Windows servisinin masa (sesli masaustu) durumu
	// (yalniz Windows servis kipinde; eski ajanda, konsol kipinde ve Linux'ta
	// yok). Eski merkez alani sessizce atar.
	Masa *MasaBilgisi `json:"masa,omitempty"`
	// Android, Asama 11: televizyon uygulamasinin cihaz, WebView ve tani
	// bilgisi (yalniz os "android"; eski merkez alani sessizce atar).
	Android *AndroidBilgisi `json:"android,omitempty"`
	// SonGirdi ve SonGirdiSn (0.7.23) ajanin YOLLADIGI alanlar degildir:
	// merkez yerel API'deki ajan ozetine, nabizla gelen son kullanici girdisi
	// zamanindan (NabizYuku.SonGirdiSn) yanit aninda doldurur. Ajanin bilgi
	// cercevesinde gelirse merkez yok sayar.
	SonGirdi   *time.Time `json:"son_girdi,omitempty"`
	SonGirdiSn *int64     `json:"son_girdi_sn,omitempty"`
}

// Mesaj, WebSocket uzerinden giden her cercevenin ortak arayuzudur.
type Mesaj interface {
	// MesajTuru, cercevenin "t" alanini dondurur.
	MesajTuru() string
}

// Merhaba, ajanin baglaninca yolladigi ilk cercevedir.
type Merhaba struct {
	Surum    string `json:"surum"`
	Protokol int    `json:"protokol"`
	Bilgi    Bilgi  `json:"bilgi"`
}

// Cikti, gorevin akan ciktisinin bir parcasidir.
type Cikti struct {
	Gorev string `json:"gorev"`
	Akis  string `json:"akis"`
	Veri  string `json:"veri"`
}

// Bitti, gorevin sonucunu bildirir.
type Bitti struct {
	Gorev string          `json:"gorev"`
	Kod   int             `json:"kod"`
	Hata  string          `json:"hata"`
	Sonuc json.RawMessage `json:"sonuc,omitempty"`
}

// NabizYuku, nabiz mesajindaki istege bagli yuk bilgisidir.
type NabizYuku struct {
	GorevSayisi int `json:"gorev_sayisi"`
	// SonGirdiSn (0.7.23), Windows servis kipinde tercih edilen oturumdaki
	// SON KULLANICI GIRDISININ (klavye/fare; icerik degil, yalniz zaman) kac
	// saniye once oldugudur. Maestro'nun kendi girdi gorevleri sayilmaz.
	// Bilinmiyorsa (Linux, konsol kipi, parca yok) yazilmaz; eski merkez
	// alani sessizce atar.
	SonGirdiSn *int64 `json:"son_girdi_sn,omitempty"`
}

// Nabiz, ajanin duzenli yolladigi kalp atisidir.
type Nabiz struct {
	Yuk *NabizYuku `json:"yuk,omitempty"`
}

// Hosgeldin, merkezin merhabaya yanitidir.
type Hosgeldin struct {
	AjanID      string `json:"ajan_id"`
	Ad          string `json:"ad"`
	SunucuSurum string `json:"sunucu_surum"`
	NabizSn     int    `json:"nabiz_sn"`
}

// GorevMesaji, merkezin ajana yolladigi gorevdir.
type GorevMesaji struct {
	Gorev        string          `json:"gorev"`
	Tur          string          `json:"tur"`
	Arg          json.RawMessage `json:"arg,omitempty"`
	ZamanAsimiSn int             `json:"zaman_asimi_sn"`
}

// IptalMesaji, suren bir gorevi durdurur.
type IptalMesaji struct {
	Gorev string `json:"gorev"`
}

func (*Merhaba) MesajTuru() string     { return TMerhaba }
func (*Cikti) MesajTuru() string       { return TCikti }
func (*Bitti) MesajTuru() string       { return TBitti }
func (*Nabiz) MesajTuru() string       { return TNabiz }
func (*Hosgeldin) MesajTuru() string   { return THosgeldin }
func (*GorevMesaji) MesajTuru() string { return TGorev }
func (*IptalMesaji) MesajTuru() string { return TIptal }

// ErrBilinmeyenTur, taninmayan "t" degeri icin doner. Ileri uyum geregi
// cagiran bu hatayi yok sayar.
var ErrBilinmeyenTur = errors.New("bilinmeyen mesaj turu")

// Kodla, mesaji {"t":"<tur>", ...} bicimli JSON'a cevirir.
func Kodla(m Mesaj) ([]byte, error) {
	if m == nil {
		return nil, errors.New("bos mesaj kodlanamaz")
	}
	govde, err := json.Marshal(m)
	if err != nil {
		return nil, err
	}
	if len(govde) < 2 || govde[0] != '{' {
		return nil, fmt.Errorf("mesaj nesne degil: %s", m.MesajTuru())
	}
	bas := `{"t":` + strconv.Quote(m.MesajTuru())
	if len(govde) == 2 {
		return []byte(bas + "}"), nil
	}
	cikti := make([]byte, 0, len(bas)+len(govde))
	cikti = append(cikti, bas...)
	cikti = append(cikti, ',')
	cikti = append(cikti, govde[1:]...)
	return cikti, nil
}

// Coz, JSON cercevesini "t" alanina gore ilgili mesaja cevirir.
// Taninmayan tur icin ErrBilinmeyenTur doner.
func Coz(veri []byte) (Mesaj, error) {
	var zarf struct {
		T string `json:"t"`
	}
	if err := json.Unmarshal(veri, &zarf); err != nil {
		return nil, fmt.Errorf("cerceve cozulemedi: %w", err)
	}
	var m Mesaj
	switch zarf.T {
	case TMerhaba:
		m = &Merhaba{}
	case TCikti:
		m = &Cikti{}
	case TBitti:
		m = &Bitti{}
	case TNabiz:
		m = &Nabiz{}
	case THosgeldin:
		m = &Hosgeldin{}
	case TGorev:
		m = &GorevMesaji{}
	case TIptal:
		m = &IptalMesaji{}
	case TVeda:
		m = &Veda{}
	case TBilgi:
		m = &BilgiMesaji{}
	case TGuncellemeVar:
		m = &GuncellemeVar{}
	case TMasaBiletIste:
		m = &MasaBiletIste{}
	case TMasaBilet:
		m = &MasaBilet{}
	case TMasaBiletIptal:
		m = &MasaBiletIptal{}
	case TIzinler:
		m = &Izinler{}
	case TFirlatHedeflerIste: // Asama 13.8
		m = &FirlatHedeflerIste{}
	case TFirlatHedefler:
		m = &FirlatHedefler{}
	case TFirlatIste:
		m = &FirlatIste{}
	case TFirlatSonuc:
		m = &FirlatSonuc{}
	default:
		return nil, fmt.Errorf("%w: %q", ErrBilinmeyenTur, zarf.T)
	}
	if err := json.Unmarshal(veri, m); err != nil {
		return nil, fmt.Errorf("%s cercevesi cozulemedi: %w", zarf.T, err)
	}
	return m, nil
}

// --- Gorev argumanlari ve sonuclari ---

// KabukArg, kabuk gorevinin argumanidir.
type KabukArg struct {
	Komut string `json:"komut"`
	Kabuk string `json:"kabuk,omitempty"`
	Dizin string `json:"dizin,omitempty"`
	// Oturum ve Sistem, servis kipinde gorevin nerede calisacagini secer
	// (OturumSecimi); konsol kipindeki ajan yok sayar.
	Oturum string `json:"oturum,omitempty"`
	Sistem bool   `json:"sistem,omitempty"`
	// Gizli, komuta yazilmayan degerlerdir (ad -> deger): ajan komutu bu
	// ortam degiskenleriyle baslatir ve ciktida gecerse orter. Merkez yalniz YetenekKabukGizli
	// bildiren ajana yollar ve degerleri hicbir yere yazmaz.
	Gizli map[string]string `json:"gizli,omitempty"`
}

// Gizli deger sinirlari.
const (
	EnCokGizli      = 8
	EnCokGizliDeger = 8 << 10
	// GizliEnKisaOrtu'dan kisa deger ciktida ortulmez: "1" gibi bir deger
	// butun ciktiyi bozardi.
	GizliEnKisaOrtu = 4
)

var gizliAdi = regexp.MustCompile(`^[A-Za-z_][A-Za-z0-9_]{0,63}$`)

// GizliDenetle, gizli degerlerin adini ve boyunu denetler; hata metni degeri
// tasimaz.
func GizliDenetle(g map[string]string) error {
	if len(g) > EnCokGizli {
		return fmt.Errorf("en çok %d gizli değer verilebilir", EnCokGizli)
	}
	for ad, deger := range g {
		if !gizliAdi.MatchString(ad) {
			return fmt.Errorf("gizli değerin adı geçersiz: %q (harf, rakam ve alt çizgi)", ad)
		}
		if deger == "" || len(deger) > EnCokGizliDeger || strings.ContainsRune(deger, 0) {
			return fmt.Errorf("%s: gizli değer boş, çok uzun ya da geçersiz", ad)
		}
	}
	return nil
}

// Kabuk adlari.
const (
	KabukPowershell = "powershell"
	KabukCmd        = "cmd"
	KabukSh         = "sh"
)

// YoklaArg, yokla gorevinin argumanidir.
type YoklaArg struct {
	Adres string `json:"adres"`
	Port  int    `json:"port,omitempty"`
}

// YoklaSonuc, yokla gorevinin sonucudur.
type YoklaSonuc struct {
	Ayakta bool  `json:"ayakta"`
	Ms     int64 `json:"ms"`
}

// WolArg, wol gorevinin argumanidir.
type WolArg struct {
	Mac   string `json:"mac"`
	Yayin string `json:"yayin,omitempty"`
}

// WolSonuc, wol gorevinin sonucudur (belgede tanimli degil; bilgi amacli).
type WolSonuc struct {
	Hedefler    []string `json:"hedefler"`
	PaketSayisi int      `json:"paket_sayisi"`
}

// DosyaBulArg, dosya_bul gorevinin argumanidir.
type DosyaBulArg struct {
	Desen string `json:"desen"`
	Kok   string `json:"kok"`
	EnCok int    `json:"en_cok,omitempty"`
}

// Dosya, dosya_bul sonucundaki tek kayittir. Degisim RFC 3339 (UTC) bicimindedir.
type Dosya struct {
	Yol     string `json:"yol"`
	Boyut   int64  `json:"boyut"`
	Degisim string `json:"degisim"`
}

// DosyaBulSonuc, dosya_bul gorevinin sonucudur.
type DosyaBulSonuc struct {
	Dosyalar []Dosya `json:"dosyalar"`
}

// Bilinen kok adlari.
const (
	KokMasaustu     = "masaustu"
	KokBelgeler     = "belgeler"
	KokIndirilenler = "indirilenler"
)

// BilinenKok, adin masaustu, belgeler ya da indirilenler olup olmadigini soyler.
func BilinenKok(ad string) bool {
	switch ad {
	case KokMasaustu, KokBelgeler, KokIndirilenler:
		return true
	}
	return false
}

// VarsayilanZamanAsimi, zaman asimi verilmeyen gorevin turune gore suresidir (sn).
func VarsayilanZamanAsimi(tur string) int {
	switch tur {
	case TurClaude:
		return VarsayilanClaudeZamanAsimiSn
	case TurDosyaYukle, TurDosyaIndir:
		return VarsayilanAktarimZamanAsimiSn
	case TurOgeler, TurAdimlar:
		return VarsayilanAdimlaSn
	}
	return VarsayilanZamanAsimiSn
}

// ClaudeArg, claude gorevinin argumanidir. Istem standart girdiden verilir.
type ClaudeArg struct {
	Istem    string   `json:"istem"`
	Dizin    string   `json:"dizin,omitempty"`     // bossa kullanicinin ev klasoru
	Model    string   `json:"model,omitempty"`     // --model
	EkArg    []string `json:"ek_arg,omitempty"`    // sona oldugu gibi eklenir
	Devam    string   `json:"devam,omitempty"`     // oturum kimligi: --resume
	IzinModu string   `json:"izin_modu,omitempty"` // --permission-mode; bossa bayrak verilmez
	Oturum   string   `json:"oturum,omitempty"`    // servis kipinde oturum secimi (OturumSecimi)
}

// ClaudeSonuc, claude gorevinin bitti.sonuc alanidir.
type ClaudeSonuc struct {
	Oturum     string   `json:"oturum"`
	SureMs     int64    `json:"sure_ms"`
	Tur        int      `json:"tur"`
	MaliyetUSD *float64 `json:"maliyet_usd,omitempty"`
	Sonuc      string   `json:"sonuc"`
	// Hatali, claude'un son "result" olayinda is_error:true bildirdigini soyler.
	Hatali bool `json:"hatali,omitempty"`
}

// ParcaAdresi, cok parcali yuklemede bir parcanin hazir imzali PUT adresidir.
// No 1'den baslar; parca i, dosyanin [(i-1)*parca_boyutu, i*parca_boyutu) araligidir.
type ParcaAdresi struct {
	No  int    `json:"no"`
	URL string `json:"url"`
}

// ParcaEtiketi, yuklenen parcanin S3'un dondurdugu ETag degeridir.
type ParcaEtiketi struct {
	No   int    `json:"no"`
	ETag string `json:"etag"`
}

// DosyaYukleArg, dosya_yukle gorevinin argumanidir. Ya URL (tek PUT) ya da
// Parcalar (cok parcali) verilir.
type DosyaYukleArg struct {
	Yol       string            `json:"yol"`
	URL       string            `json:"url,omitempty"`
	Basliklar map[string]string `json:"basliklar,omitempty"`
	// TekSiniri, URL ile yuklenecek en buyuk boyuttur (bossa TekParcaSiniri).
	// Dosya daha buyukse ajan hic yuklemeden "parcali_gerekli" doner.
	TekSiniri int64 `json:"tek_siniri,omitempty"`

	// Cok parcali alanlar.
	Boyut       int64         `json:"boyut,omitempty"`        // merkezin bildigi boyut; tutmazsa dosya_degisti
	ParcaBoyutu int64         `json:"parca_boyutu,omitempty"` // son parca disindaki parcalarin boyutu
	ToplamParca int           `json:"toplam_parca,omitempty"` // dosyanin toplam parca sayisi
	Parcalar    []ParcaAdresi `json:"parcalar,omitempty"`     // bu turda yuklenecek parcalar (hepsi olmayabilir)
}

// DosyaYukleSonuc, dosya_yukle gorevinin sonucudur. Sha256 yalniz dosyanin
// tamami okunduysa doludur; Etiketler yalniz cok parcali yuklemede vardir.
type DosyaYukleSonuc struct {
	Ad        string         `json:"ad"`
	Boyut     int64          `json:"boyut"`
	Sha256    string         `json:"sha256,omitempty"`
	Etiketler []ParcaEtiketi `json:"etiketler,omitempty"`
}

// DosyaIndirArg, dosya_indir gorevinin argumanidir.
type DosyaIndirArg struct {
	URL string `json:"url"`
	// Yol: hedef dosya, hedef klasor (var olan ya da ayiracla biten) ya da
	// masaustu, belgeler, indirilenler. Bossa indirilenler.
	Yol       string `json:"yol,omitempty"`
	Ad        string `json:"ad,omitempty"`     // Yol klasorse dosya adi
	Sha256    string `json:"sha256,omitempty"` // verilirse dogrulanir
	Boyut     int64  `json:"boyut,omitempty"`  // ilerleme icin beklenen boyut
	UstuneYaz bool   `json:"ustune_yaz,omitempty"`
	Ac        bool   `json:"ac,omitempty"`
}

// DosyaIndirSonuc, dosya_indir gorevinin sonucudur.
type DosyaIndirSonuc struct {
	Yol    string `json:"yol"`
	Ad     string `json:"ad"`
	Boyut  int64  `json:"boyut"`
	Sha256 string `json:"sha256"`
	Acildi bool   `json:"acildi,omitempty"`
	// Acilamadi, ac:true iken dosya acilamadiysa nedendir (indirme yine basarilidir).
	Acilamadi string `json:"acilamadi,omitempty"`
}
