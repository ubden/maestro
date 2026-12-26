// Paket klavye, Asama 9'un klavye girdisidir: tus adi tablosu, akor cozumu
// ve yasak listesi, Unicode metin yazma (KEYEVENTF_UNICODE; Turkce harfler ve
// vekil ciftleri), emniyet katmani (bizim bastigimiz her tus her durumda
// birakilir, bekci uzun basili kalan tusu birakir, sinirlar) ve gercek
// kullanicinin yazdigini anlayan dusuk duzey klavye kancasi (yalniz "oldu
// mu"; tus icerigi hicbir zaman kaydedilmez).
//
// ajan/fare paketi bilerek klavye girdisi uretmez (el hareketiyle fare
// kontrolu yalniz faredir; sinamasi var). Klavye girdisi YALNIZ bu paketten
// cikar ve yalniz Asama 9 gorevleri (klavye, kisayol) kullanir.
//
// Imza (dwExtraInfo) fare paketininkiyle aynidir ("MAES"): iki kanca da
// bizim girdimizi ayni degerle tanir.
package klavye

import (
	"context"
	"errors"
	"fmt"
	"sort"
	"strings"
	"sync"
	"time"
	"unicode"
	"unicode/utf16"
	"unicode/utf8"
)

// Imza, bizim verdigimiz her klavye girdisinin dwExtraInfo degeridir ("MAES",
// fare.Imza ile ayni).
const Imza uintptr = 0x4D414553

// Sinirlar.
const (
	EnCokMetin    = 2000 // yaz: en cok karakter (rune)
	EnCokOlay     = 10000
	EnCokAkorTusu = 6
	EnCokTekrar   = 50
	EnCokGecikme  = 200 * time.Millisecond
	// Yaz'in karakter arasi taban beklemesi ve ilk karakterden sonraki
	// bekleme (bkz. Yaz).
	TabanGecikme       = 5 * time.Millisecond
	IlkKarakterGecikme = 80 * time.Millisecond
	// AkorAraligi, akorun tuslari arasindaki beklemedir: kabugun kisayollari
	// (Win+Shift+Sol...) degistiricinin basili oldugunu gorsun.
	AkorAraligi = 15 * time.Millisecond
	// VarsayilanBekci, bizim bastigimiz tus bu sure guncellemesiz basili
	// kalirsa birakilir.
	VarsayilanBekci = 2 * time.Second
)

// Hatalar.
var (
	ErrDesteklenmiyor = errors.New("klavye girdisi bu sistemde desteklenmiyor (yalnız Windows)")
	ErrBitti          = errors.New("klavye köprüsü kapatıldı")
	ErrSinir          = errors.New("klavye sınırı aşıldı")
	ErrYasak          = errors.New("bu tuş birleşimi üretilemez")
)

// KEYBDINPUT.dwFlags.
const (
	BayrakGenis   uint32 = 0x0001 // KEYEVENTF_EXTENDEDKEY
	BayrakBirak   uint32 = 0x0002 // KEYEVENTF_KEYUP
	BayrakUnicode uint32 = 0x0004 // KEYEVENTF_UNICODE
)

// Degistirici siniflari.
const (
	SinifCtrl  = "ctrl"
	SinifAlt   = "alt"
	SinifShift = "shift"
	SinifWin   = "win"
)

// Tus, tablodaki bir tustur.
type Tus struct {
	Ad     string // normal ad ("ctrl", "f5", "a", "medya_oynat_duraklat")
	VK     uint16 // sanal tus kodu
	Tarama uint16 // set 1 tarama kodu (E0 oneki Genis ile)
	Genis  bool   // KEYEVENTF_EXTENDEDKEY
	// Sinif, degistiricinin sinifidir (ctrl, alt, shift, win); degistirici
	// degilse bos.
	Sinif string
}

// Degistirici, tusun Ctrl/Alt/Shift/Win oldugunu soyler.
func (t Tus) Degistirici() bool { return t.Sinif != "" }

// Olay, tek bir tus olayidir (KEYBDINPUT'un gerekli alanlari).
type Olay struct {
	VK     uint16
	Tarama uint16
	Bayrak uint32
}

func (o Olay) String() string {
	yon := "↓"
	if o.Bayrak&BayrakBirak != 0 {
		yon = "↑"
	}
	if o.Bayrak&BayrakUnicode != 0 {
		return fmt.Sprintf("U+%04X%s", o.Tarama, yon)
	}
	g := ""
	if o.Bayrak&BayrakGenis != 0 {
		g = "e"
	}
	return fmt.Sprintf("vk%02X/%02X%s%s", o.VK, o.Tarama, g, yon)
}

func tus(ad string, vk, tarama uint16, genis bool) Tus {
	return Tus{Ad: ad, VK: vk, Tarama: tarama, Genis: genis}
}

func degistirici(ad string, vk, tarama uint16, genis bool, sinif string) Tus {
	t := tus(ad, vk, tarama, genis)
	t.Sinif = sinif
	return t
}

// tablo: normal ad -> tus. Adlar ASCII'dir; takma adlar ayrica.
var tablo = func() map[string]Tus {
	m := map[string]Tus{}
	ekle := func(t Tus) { m[t.Ad] = t }
	ekle(degistirici("ctrl", 0xA2, 0x1D, false, SinifCtrl))
	ekle(degistirici("rctrl", 0xA3, 0x1D, true, SinifCtrl))
	ekle(degistirici("shift", 0xA0, 0x2A, false, SinifShift))
	ekle(degistirici("rshift", 0xA1, 0x36, false, SinifShift))
	ekle(degistirici("alt", 0xA4, 0x38, false, SinifAlt))
	ekle(degistirici("altgr", 0xA5, 0x38, true, SinifAlt))
	ekle(degistirici("win", 0x5B, 0x5B, true, SinifWin))
	ekle(degistirici("rwin", 0x5C, 0x5C, true, SinifWin))
	ekle(tus("enter", 0x0D, 0x1C, false))
	ekle(tus("num_enter", 0x0D, 0x1C, true))
	ekle(tus("esc", 0x1B, 0x01, false))
	ekle(tus("tab", 0x09, 0x0F, false))
	ekle(tus("space", 0x20, 0x39, false))
	ekle(tus("backspace", 0x08, 0x0E, false))
	ekle(tus("delete", 0x2E, 0x53, true))
	ekle(tus("insert", 0x2D, 0x52, true))
	ekle(tus("home", 0x24, 0x47, true))
	ekle(tus("end", 0x23, 0x4F, true))
	ekle(tus("pageup", 0x21, 0x49, true))
	ekle(tus("pagedown", 0x22, 0x51, true))
	ekle(tus("up", 0x26, 0x48, true))
	ekle(tus("down", 0x28, 0x50, true))
	ekle(tus("left", 0x25, 0x4B, true))
	ekle(tus("right", 0x27, 0x4D, true))
	ekle(tus("capslock", 0x14, 0x3A, false))
	ekle(tus("printscreen", 0x2C, 0x37, true))
	ekle(tus("apps", 0x5D, 0x5D, true))
	ekle(tus("plus", 0xBB, 0x0D, false))
	ekle(tus("minus", 0xBD, 0x0C, false))
	ekle(tus("comma", 0xBC, 0x33, false))
	ekle(tus("period", 0xBE, 0x34, false))
	ekle(tus("num_plus", 0x6B, 0x4E, false))
	ekle(tus("num_minus", 0x6D, 0x4A, false))
	ekle(tus("num_multiply", 0x6A, 0x37, false))
	ekle(tus("num_divide", 0x6F, 0x35, true))
	ekle(tus("num_decimal", 0x6E, 0x53, false))
	ekle(tus("medya_oynat_duraklat", 0xB3, 0x22, true))
	ekle(tus("medya_durdur", 0xB2, 0x24, true))
	ekle(tus("medya_sonraki", 0xB0, 0x19, true))
	ekle(tus("medya_onceki", 0xB1, 0x10, true))
	ekle(tus("ses_ac", 0xAF, 0x30, true))
	ekle(tus("ses_kis", 0xAE, 0x2E, true))
	ekle(tus("ses_sessiz", 0xAD, 0x20, true))
	// F1-F24.
	fTarama := []uint16{0x3B, 0x3C, 0x3D, 0x3E, 0x3F, 0x40, 0x41, 0x42, 0x43, 0x44, 0x57, 0x58,
		0x64, 0x65, 0x66, 0x67, 0x68, 0x69, 0x6A, 0x6B, 0x6C, 0x6D, 0x6E, 0x76}
	for i, s := range fTarama {
		ekle(tus(fmt.Sprintf("f%d", i+1), uint16(0x70+i), s, false))
	}
	// Harfler (ABD dizilimi tarama kodlari; VK dizilimden bagimsizdir).
	harf := "qwertyuiopasdfghjklzxcvbnm"
	harfTarama := []uint16{0x10, 0x11, 0x12, 0x13, 0x14, 0x15, 0x16, 0x17, 0x18, 0x19,
		0x1E, 0x1F, 0x20, 0x21, 0x22, 0x23, 0x24, 0x25, 0x26,
		0x2C, 0x2D, 0x2E, 0x2F, 0x30, 0x31, 0x32}
	for i, h := range harf {
		ekle(tus(string(h), uint16(unicode.ToUpper(h)), harfTarama[i], false))
	}
	// Rakamlar (ust sira) ve sayi tuslari.
	rakamTarama := []uint16{0x0B, 0x02, 0x03, 0x04, 0x05, 0x06, 0x07, 0x08, 0x09, 0x0A}
	numTarama := []uint16{0x52, 0x4F, 0x50, 0x51, 0x4B, 0x4C, 0x4D, 0x47, 0x48, 0x49}
	for i := 0; i <= 9; i++ {
		ekle(tus(fmt.Sprint(i), uint16('0'+i), rakamTarama[i], false))
		ekle(tus(fmt.Sprintf("num%d", i), uint16(0x60+i), numTarama[i], false))
	}
	return m
}()

// takmaAdlar: (Turkce ve Ingilizce) takma ad -> normal ad. Adlar katla()
// ile sadelestirildikten sonra aranir.
var takmaAdlar = map[string]string{
	"control": "ctrl", "ctl": "ctrl", "kontrol": "ctrl", "lctrl": "ctrl", "lcontrol": "ctrl", "rcontrol": "rctrl",
	"lshift": "shift", "ustkarakter": "shift", "ust_karakter": "shift",
	"lalt": "alt", "ralt": "altgr", "menu_tusu": "apps",
	"windows": "win", "lwin": "win", "super": "win", "meta": "win", "cmd": "win", "pencere": "win",
	"return": "enter", "giris": "enter", "num_giris": "num_enter",
	"escape": "esc", "kacis": "esc",
	"sekme":  "tab",
	"bosluk": "space", "spacebar": "space",
	"geri": "backspace", "geri_sil": "backspace", "gerisil": "backspace", "bs": "backspace",
	"del": "delete", "sil": "delete",
	"ins": "insert", "ekle": "insert",
	"baslangic": "home", "basa": "home",
	"son": "end", "sona": "end",
	"pgup": "pageup", "page_up": "pageup", "sayfa_yukari": "pageup", "sayfayukari": "pageup",
	"pgdn": "pagedown", "page_down": "pagedown", "sayfa_asagi": "pagedown", "sayfaasagi": "pagedown",
	"yukari": "up", "asagi": "down", "sol": "left", "sag": "right",
	"yukari_ok": "up", "asagi_ok": "down", "sol_ok": "left", "sag_ok": "right",
	"caps": "capslock", "buyuk_harf": "capslock",
	"prtsc": "printscreen", "prtscn": "printscreen", "print": "printscreen", "ekran_yazdir": "printscreen",
	"menu": "apps", "baglam": "apps", "baglam_menusu": "apps",
	"arti": "plus", "eksi": "minus", "virgul": "comma", "nokta": "period",
	"num_arti": "num_plus", "num_eksi": "num_minus", "num_carpi": "num_multiply", "num_bolu": "num_divide",
	"play_pause": "medya_oynat_duraklat", "playpause": "medya_oynat_duraklat", "oynat_duraklat": "medya_oynat_duraklat",
	"oynat": "medya_oynat_duraklat", "duraklat": "medya_oynat_duraklat", "medya_oynat": "medya_oynat_duraklat",
	"stop": "medya_durdur", "media_stop": "medya_durdur",
	"next_track": "medya_sonraki", "sonraki_parca": "medya_sonraki", "medya_ileri": "medya_sonraki",
	"prev_track": "medya_onceki", "previous_track": "medya_onceki", "onceki_parca": "medya_onceki", "medya_geri": "medya_onceki",
	"volume_up": "ses_ac", "ses_arti": "ses_ac", "volume_down": "ses_kis", "ses_eksi": "ses_kis",
	"volume_mute": "ses_sessiz", "mute": "ses_sessiz", "sessiz": "ses_sessiz",
}

// katla, tus adini aramaya hazirlar: Turkce harfler ASCII'ye (İ/I/ı -> i),
// kucuk harf, bosluk ve tire alt cizgiye. Tek harfli ASCII olmayan ad
// (ş, ğ...) katlanmaz (yanlis tusa donusmesin).
func katla(s string) string {
	s = strings.TrimSpace(s)
	if utf8.RuneCountInString(s) == 1 {
		if r, _ := utf8.DecodeRuneInString(s); r > unicode.MaxASCII {
			return s // tek Turkce harf: ASCII'ye cevrilmez (başka tuşa düşmesin)
		}
		return strings.ToLower(s)
	}
	var b strings.Builder
	for _, r := range s {
		switch r {
		case 'İ', 'I', 'ı':
			r = 'i'
		case 'Ş', 'ş':
			r = 's'
		case 'Ğ', 'ğ':
			r = 'g'
		case 'Ü', 'ü':
			r = 'u'
		case 'Ö', 'ö':
			r = 'o'
		case 'Ç', 'ç':
			r = 'c'
		case ' ', '-':
			r = '_'
		}
		b.WriteRune(unicode.ToLower(r))
	}
	return b.String()
}

// TusBul, adi (takma adlar dahil) tusa cevirir.
func TusBul(ad string) (Tus, bool) {
	k := katla(ad)
	if n, var_ := takmaAdlar[k]; var_ {
		k = n
	}
	t, var_ := tablo[k]
	return t, var_
}

// TusAdlari, tablodaki normal adlardir (sirali; belge ve yardim icin).
func TusAdlari() []string {
	l := make([]string, 0, len(tablo))
	for ad := range tablo {
		l = append(l, ad)
	}
	sort.Strings(l)
	return l
}

// TakmaAdlar, takma ad -> normal ad tablosunun kopyasidir.
func TakmaAdlar() map[string]string {
	m := make(map[string]string, len(takmaAdlar))
	for k, v := range takmaAdlar {
		m[k] = v
	}
	return m
}

// Akor, ayni anda basilan tuslardir (degistiriciler once).
type Akor []Tus

// Adlar, akorun normal adlaridir.
func (a Akor) Adlar() []string {
	l := make([]string, len(a))
	for i, t := range a {
		l[i] = t.Ad
	}
	return l
}

func (a Akor) String() string { return strings.Join(a.Adlar(), "+") }

// AkorCoz, tus adlarini akora cevirir. Her parca "ctrl+shift+esc" gibi '+'
// ile bolunmus olabilir ("+" tusunun adi "arti"/"plus"tir). Degistiriciler
// verildikleri sirayla one, diger tuslar sona alinir. Bos, bilinmeyen,
// yinelenen ya da EnCokAkorTusu'ndan fazla tus hatadir.
func AkorCoz(parcalar []string) (Akor, error) {
	var adlar []string
	for _, p := range parcalar {
		for _, s := range strings.Split(p, "+") {
			if strings.TrimSpace(s) == "" {
				return nil, fmt.Errorf("boş tuş adı (%q); artı tuşu için \"arti\" yazın", p)
			}
			adlar = append(adlar, s)
		}
	}
	if len(adlar) == 0 {
		return nil, errors.New("tuş verilmedi")
	}
	if len(adlar) > EnCokAkorTusu {
		return nil, fmt.Errorf("%w: bir akorda en çok %d tuş", ErrSinir, EnCokAkorTusu)
	}
	var degis, diger Akor
	gorulen := map[uint16]bool{}
	for _, ad := range adlar {
		t, var_ := TusBul(ad)
		if !var_ {
			ipucu := ""
			if r, _ := utf8.DecodeRuneInString(strings.TrimSpace(ad)); utf8.RuneCountInString(strings.TrimSpace(ad)) == 1 && r > unicode.MaxASCII {
				ipucu = " (Türkçe harfi yazmak için klavye yaz kullanın)"
			}
			return nil, fmt.Errorf("bilinmeyen tuş: %q%s", ad, ipucu)
		}
		if gorulen[t.VK] {
			return nil, fmt.Errorf("tuş iki kez: %s", t.Ad)
		}
		gorulen[t.VK] = true
		if t.Degistirici() {
			degis = append(degis, t)
		} else {
			diger = append(diger, t)
		}
	}
	return append(degis, diger...), nil
}

// YasakMi, akorun uretilmemesi gerektigini ve nedenini soyler: Ctrl+Alt+Del
// (ve uzak masaustundeki karsiligi Ctrl+Alt+End) guvenli giris dizisidir,
// yazilimla uretilemez; Win+L icin kilitle gorevi vardir.
func YasakMi(a Akor) (bool, string) {
	var ctrl, alt, win bool
	var tuslar []string
	for _, t := range a {
		switch t.Sinif {
		case SinifCtrl:
			ctrl = true
		case SinifAlt:
			alt = true
		case SinifWin:
			win = true
		case "":
			tuslar = append(tuslar, t.Ad)
		}
	}
	for _, t := range tuslar {
		switch {
		case ctrl && alt && (t == "delete" || t == "num_decimal" || t == "end"):
			return true, "Ctrl+Alt+Del güvenli giriş dizisidir; yazılımla üretilemez (Windows bunu yalnız gerçek klavyeden kabul eder)"
		case win && t == "l":
			return true, "Win+L oturumu kilitler; bunun için kilitle görevini kullanın (maestro-ajan kilitle)"
		}
	}
	return false, ""
}

// AkorOlaylari, akorun bir kez basilip birakilmasidir: tuslar sirayla basilir,
// ters sirayla birakilir.
func AkorOlaylari(a Akor) []Olay {
	l := make([]Olay, 0, 2*len(a))
	for _, t := range a {
		l = append(l, basOlayi(t))
	}
	for i := len(a) - 1; i >= 0; i-- {
		l = append(l, birakOlayi(a[i]))
	}
	return l
}

func basOlayi(t Tus) Olay {
	o := Olay{VK: t.VK, Tarama: t.Tarama}
	if t.Genis {
		o.Bayrak |= BayrakGenis
	}
	return o
}

func birakOlayi(t Tus) Olay {
	o := basOlayi(t)
	o.Bayrak |= BayrakBirak
	return o
}

// Karakter, metindeki tek karakterin olaylaridir.
type Karakter struct {
	Olaylar []Olay
}

// MetinOlaylari, metni karakter karakter olaylara cevirir: her UTF-16 birimi
// KEYEVENTF_UNICODE ile basilip birakilir (BMP disindaki karakterler iki
// birimdir: yuksek↓ yuksek↑ dusuk↓ dusuk↑); "\n" ve "\r\n" Enter, "\t" Tab
// tusudur. Diger denetim karakterleri, gecersiz UTF-8 ve EnCokMetin'den uzun
// metin hatadir.
func MetinOlaylari(metin string) ([]Karakter, error) {
	if !utf8.ValidString(metin) {
		return nil, errors.New("metin geçerli UTF-8 değil")
	}
	if n := utf8.RuneCountInString(metin); n > EnCokMetin {
		return nil, fmt.Errorf("%w: metin %d karakter, en çok %d", ErrSinir, n, EnCokMetin)
	}
	enter, tab := tablo["enter"], tablo["tab"]
	rl := []rune(metin)
	var l []Karakter
	toplam := 0
	for i := 0; i < len(rl); i++ {
		r := rl[i]
		var k Karakter
		switch {
		case r == '\r':
			if i+1 < len(rl) && rl[i+1] == '\n' {
				continue // "\r\n": tek Enter (\n'de)
			}
			k.Olaylar = []Olay{basOlayi(enter), birakOlayi(enter)}
		case r == '\n':
			k.Olaylar = []Olay{basOlayi(enter), birakOlayi(enter)}
		case r == '\t':
			k.Olaylar = []Olay{basOlayi(tab), birakOlayi(tab)}
		case unicode.IsControl(r):
			return nil, fmt.Errorf("metinde yazılamayan denetim karakteri: U+%04X (sıra %d)", r, i+1)
		default:
			birimler := utf16.Encode([]rune{r})
			for _, b := range birimler {
				k.Olaylar = append(k.Olaylar, Olay{Tarama: b, Bayrak: BayrakUnicode}, Olay{Tarama: b, Bayrak: BayrakUnicode | BayrakBirak})
			}
		}
		toplam += len(k.Olaylar)
		if toplam > EnCokOlay {
			return nil, fmt.Errorf("%w: en çok %d tuş olayı", ErrSinir, EnCokOlay)
		}
		l = append(l, k)
	}
	return l, nil
}

// --- emniyet katmani ---

// Surucu, klavye girdisini veren alt katmandir.
type Surucu interface {
	// Gonder, olaylari sirayla verir.
	Gonder(l []Olay) error
	// Basili, sanal tusun su an (mantiksal) basili oldugunu soyler
	// (GetAsyncKeyState).
	Basili(vk uint16) (bool, error)
}

// Ayar, Klavye'nin ayarlaridir.
type Ayar struct {
	Surucu Surucu
	// Bekci, bizim bastigimiz tus bu sure guncellemesiz basili kalirsa
	// birakilir (0: VarsayilanBekci).
	Bekci time.Duration
	// EnCokOlay, bu Klavye'nin omru boyunca verilebilecek en cok olaydir
	// (0: EnCokOlay).
	EnCokOlay int
	// Bekle, bekleme islevidir (sinamada sahte; varsayilan ctx'e duyarli uyku).
	Bekle func(ctx context.Context, d time.Duration) error

	saat func() time.Time
}

// Klavye, emniyet katmanidir: bastigi her tusu izler ve birakir.
type Klavye struct {
	a    Ayar
	saat func() time.Time

	mu       sync.Mutex
	basili   map[uint16]Tus
	sonGunc  time.Time
	sayac    int
	bitti    bool
	bekciler int // bekcinin biraktigi tus sayisi

	dur      chan struct{}
	bekciBit chan struct{}
}

// Yeni, Klavye'yi kurar ve bekciyi baslatir.
func Yeni(a Ayar) (*Klavye, error) {
	if a.Surucu == nil {
		return nil, errors.New("klavye: Surucu zorunlu")
	}
	if a.Bekci <= 0 {
		a.Bekci = VarsayilanBekci
	}
	if a.EnCokOlay <= 0 {
		a.EnCokOlay = EnCokOlay
	}
	if a.Bekle == nil {
		a.Bekle = uyu
	}
	saat := a.saat
	if saat == nil {
		saat = time.Now
	}
	k := &Klavye{a: a, saat: saat, basili: map[uint16]Tus{}, sonGunc: saat(), dur: make(chan struct{}), bekciBit: make(chan struct{})}
	go k.bekciDongusu()
	return k, nil
}

func uyu(ctx context.Context, d time.Duration) error {
	if d <= 0 {
		return ctx.Err()
	}
	t := time.NewTimer(d)
	defer t.Stop()
	select {
	case <-ctx.Done():
		return ctx.Err()
	case <-t.C:
		return nil
	}
}

func (k *Klavye) bekciDongusu() {
	defer close(k.bekciBit)
	aralik := k.a.Bekci / 10
	if aralik < 10*time.Millisecond {
		aralik = 10 * time.Millisecond
	}
	t := time.NewTicker(aralik)
	defer t.Stop()
	for {
		select {
		case <-k.dur:
			return
		case <-t.C:
			k.bekciDenetle()
		}
	}
}

// bekciDenetle, basili tus varken guncelleme gecikmisse hepsini birakir.
func (k *Klavye) bekciDenetle() {
	k.mu.Lock()
	defer k.mu.Unlock()
	if len(k.basili) > 0 && !k.bitti && k.saat().Sub(k.sonGunc) > k.a.Bekci {
		k.bekciler += len(k.basili)
		k.hepsiniBirakKilitli()
	}
}

// gonderKilitli, olaylari surucuye verir ve bizim basili tuslarimizi izler.
func (k *Klavye) gonderKilitli(l []Olay, tuslar map[uint16]Tus) error {
	if k.bitti {
		return ErrBitti
	}
	if k.sayac+len(l) > k.a.EnCokOlay {
		return fmt.Errorf("%w: en çok %d tuş olayı", ErrSinir, k.a.EnCokOlay)
	}
	k.sonGunc = k.saat()
	err := k.a.Surucu.Gonder(l)
	// Surucu hata verse de olaylar verilmis sayilir (birakmalar yine denenir).
	k.sayac += len(l)
	for _, o := range l {
		if o.Bayrak&BayrakUnicode != 0 {
			continue
		}
		if o.Bayrak&BayrakBirak != 0 {
			delete(k.basili, o.VK)
		} else if t, var_ := tuslar[o.VK]; var_ {
			k.basili[o.VK] = t
		}
	}
	return err
}

// hepsiniBirakKilitli, bizim basili tuttugumuz butun tuslari (degistiriciler
// en son) birakir. Birakmak hicbir durumda engellenmez.
func (k *Klavye) hepsiniBirakKilitli() {
	if len(k.basili) == 0 {
		return
	}
	var normal, degis []Tus
	for _, t := range k.basili {
		if t.Degistirici() {
			degis = append(degis, t)
		} else {
			normal = append(normal, t)
		}
	}
	sort.Slice(normal, func(i, j int) bool { return normal[i].VK < normal[j].VK })
	sort.Slice(degis, func(i, j int) bool { return degis[i].VK < degis[j].VK })
	var l []Olay
	for _, t := range append(normal, degis...) {
		l = append(l, birakOlayi(t))
	}
	_ = k.a.Surucu.Gonder(l)
	k.sayac += len(l)
	k.basili = map[uint16]Tus{}
}

// HepsiniBirak, bizim basili tuttugumuz butun tuslari birakir.
func (k *Klavye) HepsiniBirak() {
	k.mu.Lock()
	k.hepsiniBirakKilitli()
	k.mu.Unlock()
}

// Basili, bizim su an basili tuttugumuz tuslarin adlaridir.
func (k *Klavye) Basili() []string {
	k.mu.Lock()
	defer k.mu.Unlock()
	var l []string
	for _, t := range k.basili {
		l = append(l, t.Ad)
	}
	sort.Strings(l)
	return l
}

// Sayac, verilen olay sayisi ve bekcinin biraktigi tus sayisidir.
func (k *Klavye) Sayac() (olay, bekci int) {
	k.mu.Lock()
	defer k.mu.Unlock()
	return k.sayac, k.bekciler
}

// Akor, akoru tekrar kez basip birakir. Her tekrardan once denetle (bos
// olabilir) cagrilir; hata donerse is durur. Tuslar arasinda AkorAraligi
// beklenir. Hata ya da iptalde bizim bastigimiz tuslar birakilir.
func (k *Klavye) Akor(ctx context.Context, a Akor, tekrar int, denetle func() error) error {
	if len(a) == 0 {
		return errors.New("boş akor")
	}
	if y, neden := YasakMi(a); y {
		return fmt.Errorf("%w: %s", ErrYasak, neden)
	}
	if tekrar <= 0 {
		tekrar = 1
	}
	if tekrar > EnCokTekrar {
		return fmt.Errorf("%w: akor en çok %d kez", ErrSinir, EnCokTekrar)
	}
	tuslar := map[uint16]Tus{}
	for _, t := range a {
		tuslar[t.VK] = t
	}
	defer k.HepsiniBirak()
	for i := 0; i < tekrar; i++ {
		if denetle != nil {
			if err := denetle(); err != nil {
				return err
			}
		}
		if err := ctx.Err(); err != nil {
			return err
		}
		olaylar := AkorOlaylari(a)
		for j, o := range olaylar {
			k.mu.Lock()
			err := k.gonderKilitli([]Olay{o}, tuslar)
			k.mu.Unlock()
			if err != nil {
				return err
			}
			if j < len(olaylar)-1 {
				if err := k.a.Bekle(ctx, AkorAraligi); err != nil {
					return err
				}
			}
		}
		if i < tekrar-1 {
			if err := k.a.Bekle(ctx, 4*AkorAraligi); err != nil {
				return err
			}
		}
	}
	return nil
}

// Yaz, metni yazar (MetinOlaylari). Her karakterden once denetle (bos
// olabilir) cagrilir; hata donerse yazma durur ve o ana dek yazilan
// karakter sayisi doner. gecikme karakterler arasi beklemedir (en cok
// EnCokGecikme).
func (k *Klavye) Yaz(ctx context.Context, metin string, gecikme time.Duration, denetle func() error) (int, error) {
	karakterler, err := MetinOlaylari(metin)
	if err != nil {
		return 0, err
	}
	if gecikme < 0 || gecikme > EnCokGecikme {
		return 0, fmt.Errorf("%w: gecikme 0-%d ms", ErrSinir, EnCokGecikme.Milliseconds())
	}
	tuslar := map[uint16]Tus{tablo["enter"].VK: tablo["enter"], tablo["tab"].VK: tablo["tab"]}
	defer k.HepsiniBirak()
	yazilan := 0
	for i, kr := range karakterler {
		if denetle != nil {
			if err := denetle(); err != nil {
				return yazilan, err
			}
		}
		if err := ctx.Err(); err != nil {
			return yazilan, err
		}
		k.mu.Lock()
		err := k.gonderKilitli(kr.Olaylar, tuslar)
		k.mu.Unlock()
		if err != nil {
			return yazilan, err
		}
		yazilan++
		if i < len(karakterler)-1 {
			// Unicode paketinin (VK_PACKET) karakteri, hedef uygulama iletiyi
			// ISLEDIGI anda okunur: uygulama yavassa (ilk tus vurusunda duzen
			// yukleme, JIT) arkadan gelen paketin harfini alir. Gercek sinamada
			// yeni acilmis pencerede ilk harf boyle bozuldu; 10 ms duzeltti.
			// Bu yuzden ilk karakterden sonra uzun, sonrakilerde kisa bir
			// taban bekleme hep vardir.
			b := gecikme
			if b < TabanGecikme {
				b = TabanGecikme
			}
			if i == 0 && b < IlkKarakterGecikme {
				b = IlkKarakterGecikme
			}
			if err := k.a.Bekle(ctx, b); err != nil {
				return yazilan, err
			}
		}
	}
	return yazilan, nil
}

// Kapat, basili butun tuslari birakir ve bekciyi durdurur. Birden cok kez
// cagrilabilir.
func (k *Klavye) Kapat() {
	k.mu.Lock()
	if k.bitti {
		k.mu.Unlock()
		return
	}
	k.hepsiniBirakKilitli()
	k.bitti = true
	k.mu.Unlock()
	close(k.dur)
	<-k.bekciBit
}

// Degistiriciler, sol ve sag Ctrl/Alt/Shift/Win tuslaridir.
func Degistiriciler() []Tus {
	return []Tus{tablo["ctrl"], tablo["rctrl"], tablo["shift"], tablo["rshift"], tablo["alt"], tablo["altgr"], tablo["win"], tablo["rwin"]}
}

// BasiliDegistiriciler, su an mantiksal olarak basili gorunen
// degistiricilerin adlaridir (sahibi basiyor olabilir ya da baska bir
// yazilimin girdisi takili kalmis olabilir).
func BasiliDegistiriciler(s Surucu) ([]string, error) {
	var l []string
	for _, t := range Degistiriciler() {
		b, err := s.Basili(t.VK)
		if err != nil {
			return nil, err
		}
		if b {
			l = append(l, t.Ad)
		}
	}
	return l, nil
}

// DegistiricileriBirak, adi verilen degistiriciler icin tus birakma olayi
// yollar (takili kalan degistiriciyi cozmek icin; yalniz acikca istenince).
func DegistiricileriBirak(s Surucu, adlar []string) error {
	var l []Olay
	for _, ad := range adlar {
		t, var_ := tablo[ad]
		if !var_ || !t.Degistirici() {
			return fmt.Errorf("degistirici değil: %s", ad)
		}
		l = append(l, birakOlayi(t))
	}
	if len(l) == 0 {
		return nil
	}
	return s.Gonder(l)
}
