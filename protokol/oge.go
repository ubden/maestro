package protokol

import (
	"encoding/json"
	"fmt"
	"strings"
	"unicode/utf8"
)

// Oge gorevleri (ajan 0.9.0): bir pencerenin ogelerini numaralariyla okumak
// (ogeler) ve birkac adimi tek gorevde sirayla yapmak (adimlar). Ogeye is
// yaptirmak koordinat istemez, imleci oynatmaz ve pencereyi one getirmez.
const (
	TurOgeler  = "ogeler"
	TurAdimlar = "adimlar"
	// YetenekOge, iki gorevin de yetenegidir.
	YetenekOge = "oge"
)

// Oge gorevlerinin hata kodlari.
const (
	HataOgeYok     = "oge_yok"    // oge bulunamadi, artik yok ya da okundugundan beri degisti
	HataCokOge     = "cok_oge"    // ada birden cok oge uydu
	HataOgeIslem   = "oge_islem"  // oge bu isi desteklemiyor ya da etkin degil
	HataOgeParola  = "oge_parola" // parola alanina ogeyle yazilmaz
	HataOnayGerek  = "onay_gerek" // gonderen, para harcayan ya da silen oge: sahibinin ayri onayi gerekir
	HataUygYanitsz = "uygulama_yanitsiz"
)

// Sinirlar.
const (
	EnCokAdim          = 25
	EnCokAdimMetni     = 2000  // karakter (klavye gorevinin siniriyla ayni)
	EnCokAdimlarMs     = 90000 // bir dizinin en uzun suresi
	EnCokBekleMs       = 30000 // tek bekleme adimi
	VarsayilanOgeSayi  = 150
	EnCokOgeSayi       = 600
	VarsayilanVarMs    = 5000
	VarsayilanDurulMs  = 3000
	VarsayilanAdimlaSn = 120 // gorevin zaman asimi
)

// Oge, numarali bir ogedir. No, ajan calistikca ayni oge icin degismez.
type Oge struct {
	No       int        `json:"no"`
	Rol      string     `json:"rol"`
	Ad       string     `json:"ad,omitempty"`
	Kimlik   string     `json:"kimlik,omitempty"` // AutomationId (yalniz adi yoksa)
	Deger    string     `json:"deger,omitempty"`  // metin alani; parola alaninda hicbir zaman
	Durum    []string   `json:"durum,omitempty"`  // odakta, etkin değil, işaretli, seçili, açık, kapalı, parola...
	Islemler []string   `json:"islemler,omitempty"`
	Bolge    Dikdortgen `json:"bolge"`
	Pencere  string     `json:"pencere,omitempty"` // hedeften baska bir pencerede (menu, iletisim kutusu) ise tutamaci
}

// OgelerArg, ogeler gorevinin argumanidir. Secici bossa on plan penceresi.
type OgelerArg struct {
	PencereSecici
	Ara       string `json:"ara,omitempty"`        // adinda, degerinde ya da rolunde gecen
	EkranDisi bool   `json:"ekran_disi,omitempty"` // kaydirilinca gorunecekler de
	EnCok     int    `json:"en_cok,omitempty"`     // 0: VarsayilanOgeSayi
	Oturum    string `json:"oturum,omitempty"`
}

// OgelerSonuc, ogeler gorevinin sonucudur.
type OgelerSonuc struct {
	Pencere *PencereBilgisi  `json:"pencere,omitempty"`
	Ogeler  []Oge            `json:"ogeler,omitempty"`
	Toplam  int              `json:"toplam"`            // listelenebilir oge sayisi (kesilmeden once)
	Kesildi bool             `json:"kesildi,omitempty"` // agac sinira takildi ya da liste EnCok'ta kesildi
	SureMs  int64            `json:"sure_ms"`
	Not     string           `json:"not,omitempty"`
	Adaylar []PencereBilgisi `json:"adaylar,omitempty"` // cok_pencere

	OgelerKaldirildi bool `json:"ogeler_kaldirildi,omitempty"`
}

// Adim isleri.
const (
	AdimOdakla   = "odakla" // Pencere: hedef pencereyi degistirir ve one getirir
	AdimBas      = "bas"
	AdimYaz      = "yaz" // ogeye (alanin icerigi degisir) ya da odaga (imlecin yerine)
	AdimOdak     = "odak"
	AdimGor      = "gor"
	AdimAc       = "ac"
	AdimKapat    = "kapat"
	AdimIsaretle = "isaretle"
	AdimKaldir   = "isareti_kaldir"
	AdimTus      = "tus"
	AdimTikla    = "tikla"
	AdimKaydir   = "kaydir"
	AdimBekle    = "bekle"
)

// AdimIsleri, gecerli adim isleridir.
var AdimIsleri = []string{AdimOdakla, AdimBas, AdimYaz, AdimOdak, AdimGor, AdimAc, AdimKapat, AdimIsaretle, AdimKaldir, AdimTus,
	AdimTikla, AdimKaydir, AdimBekle}

// Bekleme kosullari.
const (
	BekleSure  = "sure"
	BekleDurul = "durul" // penceredeki goruntu durulana dek
	BekleVar   = "var"   // Ad'i tasiyan oge gorunene dek
	BekleYok   = "yok"   // Ad'i tasiyan oge kalmayana dek
)

// Adim, dizinin bir isidir. Metin GIZLIDIR (KlavyeArg.Metin gibi).
type Adim struct {
	Is      string         `json:"is"`
	Oge     int            `json:"oge,omitempty"`
	Ad      string         `json:"ad,omitempty"`
	Rol     string         `json:"rol,omitempty"`
	Metin   string         `json:"metin,omitempty"`
	Tuslar  []string       `json:"tuslar,omitempty"`
	Tekrar  int            `json:"tekrar,omitempty"`
	X       *int           `json:"x,omitempty"`
	Y       *int           `json:"y,omitempty"`
	Tik     string         `json:"tik,omitempty"` // tikla (bos) | cift | sag | orta
	Dikey   int            `json:"dikey,omitempty"`
	Pencere *PencereSecici `json:"pencere,omitempty"`
	Kosul   string         `json:"kosul,omitempty"`
	Ms      int            `json:"ms,omitempty"`
}

// AdimlarArg, adimlar gorevinin argumanidir.
type AdimlarArg struct {
	PencereSecici
	Adimlar []Adim `json:"adimlar"`
	// Onayli, gonderen / para harcayan / silen ogeye basmanin sahibine ayrica
	// soruldugunu bildirir; boyle bir ogenin adi adimda yazili olmalidir.
	Onayli bool   `json:"onayli,omitempty"`
	Ogeler bool   `json:"ogeler,omitempty"` // sonunda pencerenin ogeleri
	Ara    string `json:"ara,omitempty"`
	EnCok  int    `json:"en_cok,omitempty"`
	Oturum string `json:"oturum,omitempty"`
}

// AdimSonucu, bir adimin sonucudur. Yazilan metin ve alan degeri tasimaz.
type AdimSonucu struct {
	No     int    `json:"no"`
	Is     string `json:"is"`
	Ne     string `json:"ne,omitempty"` // "#4012 düğme Kaydet"
	Yontem string `json:"yontem,omitempty"`
	SureMs int64  `json:"sure_ms"`
	Not    string `json:"not,omitempty"`
	Hata   string `json:"hata,omitempty"`
	Ileti  string `json:"ileti,omitempty"`
	// Adaylar, cok_oge'de uyan ogelerdir.
	Adaylar []Oge `json:"adaylar,omitempty"`
}

// AdimlarSonuc, adimlar gorevinin sonucudur; dizi ilk hatada durur.
type AdimlarSonuc struct {
	Adimlar   []AdimSonucu        `json:"adimlar"`
	Istenen   int                 `json:"istenen"`
	Pencere   *PencereBilgisi     `json:"pencere,omitempty"` // son hedef
	OnPlan    *PencereBilgisi     `json:"on_plan,omitempty"`
	Ogeler    *OgelerSonuc        `json:"ogeler,omitempty"`
	Kullanici *KullaniciEtkinligi `json:"kullanici,omitempty"`
	SureMs    int64               `json:"sure_ms"`
	Adaylar   []PencereBilgisi    `json:"adaylar,omitempty"`
}

// AdimOzeti, adimin gunluge yazilabilir, gizli metin icermeyen ozetidir.
func AdimOzeti(a Adim) (ozet string, gizli bool) {
	hedef := ""
	switch {
	case a.Oge > 0:
		hedef = fmt.Sprintf(" #%d", a.Oge)
	case a.Ad != "":
		hedef = fmt.Sprintf(" %q", kisalt(a.Ad, 40))
	}
	switch a.Is {
	case AdimOdakla:
		if a.Pencere != nil {
			return a.Is + " " + seciciOzeti(*a.Pencere), false
		}
	case AdimYaz:
		return fmt.Sprintf("%s%s %d karakter (metin gizli)", a.Is, hedef, utf8.RuneCountInString(a.Metin)), true
	case AdimTus:
		return a.Is + " " + kisalt(strings.Join(a.Tuslar, "+"), 40), false
	case AdimTikla:
		if a.X != nil && a.Y != nil {
			return fmt.Sprintf("%s (%d,%d)", a.Is, *a.X, *a.Y), false
		}
	case AdimKaydir:
		return fmt.Sprintf("%s %d", a.Is, a.Dikey), false
	case AdimBekle:
		return strings.TrimSpace(a.Is + " " + a.Kosul + hedef), false
	}
	return a.Is + hedef, a.Metin != ""
}

// adimlarOzeti, KullanimOzeti'nin adimlar bolumudur.
func adimlarOzeti(a AdimlarArg) (string, bool) {
	var p []string
	gizli := false
	for i, x := range a.Adimlar {
		o, g := AdimOzeti(x)
		gizli = gizli || g
		if i < 8 {
			p = append(p, o)
		}
	}
	s := fmt.Sprintf("%d adım %s: %s", len(a.Adimlar), seciciOzeti(a.PencereSecici), strings.Join(p, "; "))
	if len(a.Adimlar) > 8 {
		s += "; …"
	}
	if a.Onayli {
		s = "onaylı " + s
	}
	return s, gizli
}

// ogeGizliKaldir, saklanacak sonuctan ekrandaki metni (oge listesi, adaylar
// ve is yapilan ogenin adi) cikarir: GizliAlanlariKaldir'in oge bolumu.
func ogeGizliKaldir(tur string, m map[string]json.RawMessage) bool {
	degisti := false
	if _, var_ := m["ogeler"]; var_ {
		delete(m, "ogeler")
		if tur == TurOgeler {
			m["ogeler_kaldirildi"] = json.RawMessage("true")
		}
		degisti = true
	}
	var l []map[string]json.RawMessage
	if tur != TurAdimlar || json.Unmarshal(m["adimlar"], &l) != nil {
		return degisti
	}
	kaldirildi := false
	for _, a := range l {
		if _, var_ := a["adaylar"]; var_ {
			delete(a, "adaylar")
			kaldirildi = true
		}
		var ne string
		if json.Unmarshal(a["ne"], &ne) == nil && strings.HasPrefix(ne, "#") { // "#12 düğme Kaydet" -> "#12"
			no, _, _ := strings.Cut(ne, " ")
			a["ne"], _ = json.Marshal(no)
			kaldirildi = true
		}
	}
	if kaldirildi {
		if ham, err := json.Marshal(l); err == nil {
			m["adimlar"] = ham
			degisti = true
		}
	}
	return degisti
}
