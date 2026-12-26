// Paket oge, bir pencerenin ogelerini (dugme, alan, onay kutusu, liste...)
// Windows UI Automation ile okur ve onlara koordinat vermeden is yaptirir:
// basmak imleci oynatmaz, pencereyi one getirmez.
//
// Bu dosyadaki kararlar isletim sisteminden bagimsizdir ve her sistemde
// sinanir; COM cagrilari uia_windows.go'dadir.
//
// Gizlilik ve emniyet:
//   - Parola alaninin (ve altindakilerin) degeri hicbir zaman okunmaz; ogeye
//     yazma da parola alaninda yapilmaz (Planla).
//   - Deger yalniz metin alanlarindan ve acilir kutulardan okunur, en cok
//     EnCokDeger karakter.
//   - Is yapmadan hemen once oge tazelenir: turu ya da adi degistiyse is
//     yapilmaz (ErrDegisti); kapaliysa ErrKapali.
package oge

import (
	"errors"
	"fmt"
	"strings"
	"unicode"

	"github.com/ubden/maestro/protokol"
)

// Okuma sinirlari: buyuk bir uygulama oturumu bekletemesin.
const (
	EnCokOge      = 3000  // saklanan
	EnCokBakilan  = 40000 // bakilan (gorunmeyenler dahil)
	EnCokDerinlik = 60
	EnCokDeger    = 200 // karakter
	EnCokAd       = 160 // karakter
	degerOkunan   = 60  // degeri okunan alan sayisi (her biri ayri cagri)
)

// UIA_*ControlTypeId (UIAutomationCore.dll tur kitapligi).
const (
	TurDugme       = 50000
	TurTakvim      = 50001
	TurOnayKutusu  = 50002
	TurAcilirKutu  = 50003
	TurAlan        = 50004
	TurBaglanti    = 50005
	TurGorsel      = 50006
	TurListeOgesi  = 50007
	TurListe       = 50008
	TurMenu        = 50009
	TurMenuCubugu  = 50010
	TurMenuOgesi   = 50011
	TurIlerleme    = 50012
	TurSecenek     = 50013
	TurKaydirma    = 50014
	TurSurgu       = 50015
	TurDonerKutu   = 50016
	TurDurumCubugu = 50017
	TurSekmeler    = 50018
	TurSekme       = 50019
	TurMetin       = 50020
	TurAracCubugu  = 50021
	TurIpucu       = 50022
	TurAgac        = 50023
	TurAgacOgesi   = 50024
	TurOzel        = 50025
	TurGrup        = 50026
	TurTutamac     = 50027
	TurVeriTablosu = 50028
	TurVeriSatiri  = 50029
	TurBelge       = 50030
	TurBolunmus    = 50031
	TurPencere     = 50032
	TurBolme       = 50033
	TurBaslik      = 50034
	TurBaslikOgesi = 50035
	TurTablo       = 50036
	TurBaslikCub   = 50037
	TurAyirici     = 50038
)

var rolAdlari = map[int32]string{
	TurDugme: "düğme", TurTakvim: "takvim", TurOnayKutusu: "onay kutusu", TurAcilirKutu: "açılır kutu", TurAlan: "alan",
	TurBaglanti: "bağlantı", TurGorsel: "görsel", TurListeOgesi: "liste ögesi", TurListe: "liste", TurMenu: "menü",
	TurMenuCubugu: "menü çubuğu", TurMenuOgesi: "menü ögesi", TurIlerleme: "ilerleme", TurSecenek: "seçenek",
	TurKaydirma: "kaydırma", TurSurgu: "sürgü", TurDonerKutu: "sayı kutusu", TurDurumCubugu: "durum çubuğu",
	TurSekmeler: "sekmeler", TurSekme: "sekme", TurMetin: "metin", TurAracCubugu: "araç çubuğu", TurIpucu: "ipucu",
	TurAgac: "ağaç", TurAgacOgesi: "ağaç ögesi", TurOzel: "öge", TurGrup: "grup", TurTutamac: "tutamak",
	TurVeriTablosu: "tablo", TurVeriSatiri: "satır", TurBelge: "belge", TurBolunmus: "bölünmüş düğme", TurPencere: "pencere",
	TurBolme: "bölme", TurBaslik: "başlık", TurBaslikOgesi: "sütun başlığı", TurTablo: "tablo", TurBaslikCub: "başlık çubuğu",
	TurAyirici: "ayırıcı",
}

// Rol, denetim turunun Turkce adidir.
func Rol(tur int32) string {
	if r, ok := rolAdlari[tur]; ok {
		return r
	}
	return "öge"
}

// Isaret ve acilir durumlari (UIA ToggleState, ExpandCollapseState).
const (
	IsaretYok     = 0
	IsaretVar     = 1
	AcilirKapali  = 0
	AcilirAcik    = 1
	AcilirYaprak  = 3
	durumBilinmez = -1
)

// Ham, bir ogenin okunan ozellikleridir.
type Ham struct {
	Tutamac   string // icinde bulundugu ust duzey pencere
	Anahtar   string // UIA RuntimeId (pencere yasadikca degismez)
	Tur       int32
	Ad        string
	Otomasyon string // AutomationId
	Bolge     protokol.Dikdortgen
	Etkin     bool
	Parola    bool // kendisi ya da ustu parola alani
	EkranDisi bool
	Odakta    bool
	Odaklanir bool
	Derinlik  int

	// Desteklenen kaliplar.
	Basilir    bool // Invoke
	Degerli    bool // Value
	SaltOkunur bool
	Isaretli   bool // Toggle
	Secilir    bool // SelectionItem
	Acilir     bool // ExpandCollapse
	Kaydirilir bool // ScrollItem

	IsaretDurumu int32
	AcilirDurumu int32
	Secili       bool
	Deger        string // yalniz DegerOkunur ise

	// WinForms, Tiklanir: yalniz is yapilmadan once okunur. WinForms ogesinin
	// Invoke cagrisi actigi iletisim kutusu kapanana dek programda kalir ve o
	// sure programin hicbir penceresi okunamaz; Tiklanir, ogenin tik iletisi
	// (BM_CLICK) alan kendi penceresi oldugunu soyler.
	WinForms, Tiklanir bool

	// Korunan, okundugunda penceresinin Maestro'nun onay yuzeyi oldugunu
	// tasir (cagiran doldurur): tarayici sekmesi sonradan degisse de ona is
	// yaptirilmaz.
	Korunan bool
}

// Okuma, bir pencerenin okunan ogeleridir (agac sirasiyla).
type Okuma struct {
	Ogeler  []Ham
	Bakilan int
	Kesildi bool // sinira takildi: agacin kalani okunmadi
}

var (
	// ErrYok, ogenin artik olmadigini (ya da hic okunmadigini) soyler.
	ErrYok = errors.New("öge artık yok")
	// ErrDegisti, ogenin okundugundan beri baskalastigini soyler.
	ErrDegisti = errors.New("öge okunduğundan beri değişti")
	// ErrKapali, ogenin etkin olmadigini soyler.
	ErrKapali = errors.New("öge etkin değil")
	// ErrParola, parola alanina ogeyle yazilmadigini soyler.
	ErrParola = errors.New("parola alanı: ögeyle okunmaz ve yazılmaz")
	// ErrIslemYok, ogenin istenen isi desteklemedigini soyler.
	ErrIslemYok = errors.New("öge bu işi desteklemiyor")
	// ErrYanitsiz, uygulamanin sure icinde yanit vermedigini soyler. Is
	// yapilmis olabilir: kendiliginden yinelenmez.
	ErrYanitsiz = errors.New("uygulama yanıt vermedi (iş yapılmış olabilir)")
	// ErrDesteklenmiyor, bu sistemde oge okunamadigini soyler.
	ErrDesteklenmiyor = errors.New("bu sistemde öge okunamıyor")
)

// Isler.
const (
	IsBas      = "bas"
	IsYaz      = "yaz"
	IsOdak     = "odak"
	IsGor      = "gor"
	IsAc       = "ac"
	IsKapat    = "kapat"
	IsIsaretle = "isaretle"
	IsKaldir   = "isareti_kaldir"
)

// Is, bir ogeye yaptirilacak istir. Beklenen, okundugu andaki turu ve adidir.
type Is struct {
	Anahtar string
	Is      string
	Metin   string
	Tur     int32
	Ad      string
	// Parola, ogenin parola alaninin altinda okundugunu tasir (tazelemede
	// ustler yeniden okunmaz).
	Parola bool
}

// Yontemler: isin nasil yapilacagi / yapildigi.
const (
	YontemBas      = "bas"      // InvokePattern
	YontemIleti    = "ileti"    // dugmenin penceresine tik iletisi (beklemez)
	YontemIsaret   = "isaret"   // TogglePattern
	YontemSec      = "sec"      // SelectionItemPattern
	YontemAc       = "ac"       // ExpandCollapsePattern.Expand
	YontemKapat    = "kapat"    // ExpandCollapsePattern.Collapse
	YontemDeger    = "deger"    // ValuePattern.SetValue
	YontemOdak     = "odak"     // SetFocus
	YontemGor      = "gor"      // ScrollIntoView
	YontemFare     = "fare"     // cagiran ogenin ortasina gercek tik verir
	YontemKlavye   = "klavye"   // cagiran ogeyi odaklayip metni klavyeyle yazar
	YontemGerekmez = "gerekmez" // zaten istenen durumda
)

// Sonuc, bir ogeye yapilan isin sonucudur.
type Sonuc struct {
	Yontem      string
	Oge         Ham // isten hemen onceki taze hali
	Dogrulandi  bool
	Dogrulanmaz bool // geri okunamadi (dogrulama bilgisi yok)
	// Suren, cagri basSabri icinde bitmediyse sonucunun gelecegi kanaldir
	// (yoksa nil). Klasik uygulamada bir dugme iletisim kutusu acinca cagri
	// kutu kapanana dek donmez: is yapilmistir, cagiran yeni pencereye bakar.
	Suren <-chan error
}

// DegerOkunur, ogenin degerinin okunup okunmayacagini soyler.
func DegerOkunur(h Ham) bool {
	if h.Parola || !h.Degerli {
		return false
	}
	switch h.Tur {
	case TurAlan, TurAcilirKutu, TurDonerKutu, TurBelge:
		return true
	}
	return false
}

// Planla, taze okunmus ogeye isin hangi yolla yapilacagini secer.
func Planla(h Ham, is Is) (string, error) {
	if h.Tur != is.Tur || h.Ad != is.Ad {
		return "", fmt.Errorf("%w (%s, şimdi %s)", ErrDegisti, Rol(is.Tur), Rol(h.Tur)) // ekrandaki ad hataya yazilmaz: hata saklanir
	}
	if (h.Parola || is.Parola) && is.Is == IsYaz {
		return "", ErrParola
	}
	if !h.Etkin && is.Is != IsGor {
		return "", ErrKapali
	}
	yok := func() (string, error) { return "", fmt.Errorf("%w: %s, %s", ErrIslemYok, Rol(h.Tur), is.Is) }
	switch is.Is {
	case IsBas:
		switch {
		case h.Basilir && h.WinForms && h.Tiklanir:
			return YontemIleti, nil
		case h.Basilir && h.WinForms && !h.Bolge.Bos() && !h.EkranDisi: // arac cubugu, menu
			return YontemFare, nil
		case h.Basilir:
			return YontemBas, nil
		case h.Isaretli:
			return YontemIsaret, nil
		case h.Secilir:
			return YontemSec, nil
		case h.Acilir && h.AcilirDurumu != AcilirYaprak:
			if h.AcilirDurumu == AcilirAcik {
				return YontemKapat, nil
			}
			return YontemAc, nil
		case !h.Bolge.Bos() && !h.EkranDisi:
			return YontemFare, nil
		}
		return yok()
	case IsYaz:
		if h.Degerli && !h.SaltOkunur && h.Tur != TurBelge {
			return YontemDeger, nil
		}
		if h.Odaklanir && (h.Tur == TurBelge || h.Tur == TurAlan || h.Tur == TurAcilirKutu || h.Tur == TurOzel) && !(h.Degerli && h.SaltOkunur && h.Tur != TurBelge) {
			return YontemKlavye, nil
		}
		return yok()
	case IsOdak:
		if h.Odakta {
			return YontemGerekmez, nil
		}
		if h.Odaklanir {
			return YontemOdak, nil
		}
		return yok()
	case IsGor:
		if h.Kaydirilir {
			return YontemGor, nil
		}
		if !h.EkranDisi {
			return YontemGerekmez, nil
		}
		return yok()
	case IsAc, IsKapat:
		if !h.Acilir || h.AcilirDurumu == AcilirYaprak {
			return yok()
		}
		if (h.AcilirDurumu == AcilirAcik) == (is.Is == IsAc) {
			return YontemGerekmez, nil
		}
		if is.Is == IsAc {
			return YontemAc, nil
		}
		return YontemKapat, nil
	case IsIsaretle, IsKaldir:
		istenen := int32(IsaretVar)
		if is.Is == IsKaldir {
			istenen = IsaretYok
		}
		switch {
		case h.Isaretli && h.IsaretDurumu == istenen:
			return YontemGerekmez, nil
		case h.Isaretli:
			return YontemIsaret, nil
		case h.Secilir && is.Is == IsIsaretle:
			if h.Secili {
				return YontemGerekmez, nil
			}
			return YontemSec, nil
		}
		return yok()
	}
	return "", fmt.Errorf("bilinmeyen öge işi: %q", is.Is)
}

// yapisal, tek basina anlam tasimayan kapsayici turlerdir.
func yapisal(tur int32) bool {
	switch tur {
	case TurBolme, TurGrup, TurOzel, TurAyirici, TurKaydirma, TurTutamac, TurBaslikCub, TurPencere, TurAracCubugu, TurMenuCubugu,
		TurSekmeler, TurListe, TurAgac, TurTablo, TurVeriTablosu, TurBaslik, TurDurumCubugu, TurMenu:
		return true
	}
	return false
}

// IsYapilir, ogeye dogrudan bir is yaptirilabilecegini soyler.
func IsYapilir(h Ham) bool {
	return h.Basilir || h.Isaretli || h.Secilir || h.Acilir && h.AcilirDurumu != AcilirYaprak || h.Degerli && !h.SaltOkunur ||
		h.Tur == TurAlan || h.Tur == TurBelge && h.Odaklanir
}

// Listelenir, ogenin listede yer alip almayacagini soyler. ekranDisi,
// gorunmeyenlerin de istenip istenmedigidir.
func Listelenir(h Ham, ekranDisi bool) bool {
	if (h.EkranDisi || h.Bolge.Bos()) && !ekranDisi {
		return false
	}
	if h.Tur == TurKaydirma || h.Tur == TurTutamac || h.Tur == TurAyirici {
		return false
	}
	if yapisal(h.Tur) {
		return h.Ad != "" && (h.Basilir || h.Isaretli || h.Secilir || h.Degerli && !h.SaltOkunur)
	}
	if IsYapilir(h) {
		return true
	}
	return strings.TrimSpace(h.Ad) != "" || h.Deger != ""
}

// Islemler, ogeye yaptirilabilecek islerdir (listede gosterilir).
func Islemler(h Ham) []string {
	var l []string
	if h.Basilir || h.Isaretli || h.Secilir || h.Acilir && h.AcilirDurumu != AcilirYaprak {
		l = append(l, IsBas)
	}
	if !h.Parola {
		if y, err := Planla(h, Is{Is: IsYaz, Tur: h.Tur, Ad: h.Ad}); err == nil && y != "" {
			l = append(l, IsYaz)
		}
	}
	return l
}

// Katla, adlari karsilastirmak icin metni sadelestirir: kucuk harf (Turkce
// I/i ayrimi yok sayilir), tek bosluk, kisayol ve uc nokta ekleri atilir.
func Katla(s string) string {
	s = strings.Map(func(r rune) rune {
		switch r {
		case 'İ', 'I', 'ı':
			return 'i'
		case '&', '\u200b', '\u200e', '\u200f', '\u00ad':
			return -1
		case '\u00a0':
			return ' '
		}
		if unicode.Is(unicode.Cf, r) { // yon isaretleri: "Gönder \u202a(Ctrl-Enter)\u202c"
			return -1
		}
		return unicode.ToLower(r)
	}, s)
	s = strings.Join(strings.Fields(s), " ")
	s = strings.TrimRight(s, " .…:*")
	return s
}

// Kirp, metni en cok n karakterde keser.
func Kirp(s string, n int) string {
	if r := []rune(s); len(r) > n {
		return string(r[:n-1]) + "…"
	}
	return s
}

// Bul, ada (ve verilmisse role) uyan ogeleri dondurur: once tam ad, yoksa
// adin basi. Is yaptirilabilen ve gorunen ogeler one alinir.
func Bul(l []Ham, ad, rol string) []Ham {
	aranan, rolu := Katla(ad), Katla(rol)
	if aranan == "" {
		return nil
	}
	uyan := func(kosul func(string) bool) []Ham {
		var iyi, kalan []Ham
		for _, h := range l {
			if rolu != "" && Katla(Rol(h.Tur)) != rolu {
				continue
			}
			if !kosul(gorunenAd(h)) {
				continue
			}
			if IsYapilir(h) && h.Etkin && !h.EkranDisi && !h.Bolge.Bos() {
				iyi = append(iyi, h)
			} else {
				kalan = append(kalan, h)
			}
		}
		if len(iyi) > 0 {
			return iyi
		}
		return kalan
	}
	if s := uyan(func(k string) bool { return k == aranan }); len(s) > 0 {
		return s
	}
	return uyan(func(k string) bool { return basindaMi(k, aranan) })
}

// Tekille, birkac pencerede birden okunan ogeyi bir kez birakir: Windows bir
// pencerenin actigi iletisim kutusunu o pencerenin agacinda da gosterir. Oge,
// kokune en yakin gorundugu pencereye (kutunun kendisine) sayilir.
func Tekille(l []Ham) []Ham {
	en := make(map[string]int, len(l))
	for i, h := range l {
		if j, var_ := en[h.Anahtar]; !var_ || h.Derinlik < l[j].Derinlik {
			en[h.Anahtar] = i
		}
	}
	s := l[:0:0]
	for i, h := range l {
		if en[h.Anahtar] == i {
			s = append(s, h)
		}
	}
	return s
}

// gorunenAd, karsilastirilan addir: adi yoksa otomasyon kimligi.
func gorunenAd(h Ham) string {
	if h.Ad == "" {
		return Katla(h.Otomasyon)
	}
	return Katla(h.Ad)
}

func basindaMi(k, aranan string) bool {
	return strings.HasPrefix(k, aranan+" ") || strings.HasPrefix(k, aranan+"(")
}

// AdUyar, ogenin yazilan ada (tam ya da basindan) uyup uymadigidir.
func AdUyar(h Ham, ad string) bool {
	k, a := gorunenAd(h), Katla(ad)
	return a != "" && (k == a || basindaMi(k, a))
}

// AdTam, yazilan adin ogenin tam adi oldugunu soyler; yalniz sondaki parantez
// (kisayol: "Gönder (Ctrl+Enter)") eksik olabilir.
func AdTam(h Ham, ad string) bool {
	k, a := gorunenAd(h), Katla(ad)
	return a != "" && (k == a || strings.HasPrefix(k, a+" (") || strings.HasPrefix(k, a+"("))
}

// riskliKokler, basildiginda disariya ileti gonderen, para harcayan,
// onaylayan, kabul eden, imzalayan ya da geri alinamaz sekilde silen
// dugmelerin sozleridir (Katla'dan gecmis). tam:
// baska anlami da sik olan soz, yalniz adin tamamiysa ("Kaldır" evet,
// "Filtreyi kaldır" hayir); otekiler adin basinda ya da sonunda da aranir
// ("Öde 1.250 TL", "Onayla ve öde").
var riskliKokler = []struct {
	kok, neden string
	tam        bool
}{
	{"gönder", "dışarıya gönderir", false}, {"send", "dışarıya gönderir", false},
	{"paylaş", "yayımlar", false}, {"yayinla", "yayımlar", false}, {"yayimla", "yayımlar", false}, {"publish", "yayımlar", false},
	{"post", "yayımlar", false}, {"tweet", "yayımlar", false}, {"share", "yayımlar", true},
	{"satin al", "para harcar", false}, {"öde", "para harcar", false}, {"ödeme yap", "para harcar", false}, {"ödemeyi tamamla", "para harcar", false},
	{"ödemeyi onayla", "para harcar", false}, {"sipariş ver", "para harcar", false}, {"siparişi ver", "para harcar", false},
	{"siparişi onayla", "para harcar", false}, {"siparişi tamamla", "para harcar", false}, {"buy", "para harcar", false}, {"buy now", "para harcar", false},
	{"pay", "para harcar", false}, {"pay now", "para harcar", false}, {"place order", "para harcar", false}, {"checkout", "para harcar", true},
	{"transfer et", "para harcar", false}, {"havale yap", "para harcar", false}, {"purchase", "para harcar", true},
	{"abone ol", "para harcar", false}, {"subscribe", "para harcar", false},
	{"submit", "onaylar ya da gönderir", false}, {"onayla", "onaylar ya da gönderir", false}, {"onayliyorum", "onaylar ya da gönderir", false},
	{"confirm", "onaylar ya da gönderir", false}, {"approve", "onaylar ya da gönderir", false},
	{"kabul et", "kabul eder", false}, {"kabul ediyorum", "kabul eder", false}, {"accept", "kabul eder", false},
	{"imzala", "imzalar", false}, {"sign", "imzalar", true}, {"sign document", "imzalar", false},
	{"sil", "siler", false}, {"delete", "siler", false}, {"delete permanently", "siler", false}, {"uninstall", "siler", false}, {"remove", "siler", true},
	{"uygulamayi kaldir", "siler", false}, {"programi kaldir", "siler", false}, {"hesabi kaldir", "siler", false}, {"kaldir", "siler", true},
	{"biçimlendir", "siler", true}, {"format", "siler", true}, {"sifirla", "siler", true}, {"reset", "siler", true},
	{"çöp kutusunu boşalt", "siler", false}, {"empty recycle bin", "siler", false},
}

// yalnizSozcuk, harf ve rakam disini bosluga cevirir.
func yalnizSozcuk(s string) string {
	return strings.Join(strings.FieldsFunc(s, func(r rune) bool { return !unicode.IsLetter(r) && !unicode.IsDigit(r) }), " ")
}

// kimlikSozcuk, "btnSendMail" ve "send_button" gibi kimligi sozcuklerine ayirir.
func kimlikSozcuk(s string) string {
	var b strings.Builder
	once := rune(0)
	for _, r := range s {
		if unicode.IsUpper(r) && unicode.IsLower(once) {
			b.WriteByte(' ')
		}
		b.WriteRune(r)
		once = r
	}
	return yalnizSozcuk(Katla(b.String()))
}

// Riskli, ogeye is yaptirmanin sahibinin ayri onayini isteyip istemedigini
// soyler. Adi olmayan ogede otomasyon kimligine bakilir. Tanima ada goredir:
// gereksiz yere sormak, sormadan basmaktan iyidir.
func Riskli(h Ham) (bool, string) {
	k, kimlik := Katla(h.Ad), h.Ad == ""
	if kimlik {
		k = kimlikSozcuk(h.Otomasyon)
	}
	tam := k
	if i := strings.IndexByte(k, '('); i > 0 {
		tam = strings.TrimSpace(k[:i])
	}
	k = yalnizSozcuk(k)
	// Liste, satir ve agac ogesinin adi icerigin kendisidir (posta konusu, dosya
	// adi): uzunsa yalniz tam ada bakilir.
	icerik := (h.Tur == TurListeOgesi || h.Tur == TurVeriSatiri || h.Tur == TurAgacOgesi) && strings.Count(k, " ") >= 4
	for _, r := range riskliKokler {
		if k == r.kok || tam == r.kok || !r.tam && !icerik && (strings.HasPrefix(k, r.kok+" ") || strings.HasSuffix(k, " "+r.kok) || kimlik && strings.Contains(k, " "+r.kok+" ")) {
			return true, r.neden
		}
	}
	return false, ""
}

// RiskliIs, isin ogeyi calistirabilecegini soyler: acma, isaretleme de bir
// tarayici dugmesinde basmakla ayni sonucu verir.
func RiskliIs(is string) bool { return is != IsOdak && is != IsGor && is != IsYaz }
