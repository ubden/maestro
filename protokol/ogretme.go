package protokol

import (
	"encoding/json"
	"fmt"
	"regexp"
	"sort"
	"strings"
	"unicode/utf8"
)

// Gostererek ogretme: sahibi bir web isini kendi Chrome'unda BIR KEZ gosterir,
// ajan bunu Playwright koduna kaydeder (playwright-cli + Chrome'daki
// "Playwright Extension"; CDP portu acilmaz), Pi kaydi parametreli betige cevirir, sonraki seferlerde ajan
// betigi ayni Chrome'da (sahibinin oturumuyla, ayni cihazda) tekrar eder.
// Cerez ve oturum hicbir zaman cihazdan cikmaz.
//
// Tek gorev turu: tarayici (islem alaniyla). Butun islemler Windows servis
// kipinde kullanicinin oturum parcasinda calisir (Chrome orada). Eklemedir:
// eski ajan turu tanimaz ve "tarayici" yetenegini bildirmez, yeni merkez ona
// gondermez (409 yetenek_yok).
//
// Kayit (kayit_baslat) ve sahibinin Chrome'unda tekrar (tekrar, tarayici
// "uzanti") YALNIZ ajanin "ogretme" izni aciksa calisir; izin merkezde
// saklanir (AjanIzinleri.Ogretme, varsayilan KAPALI) ve merkez zorlar (403
// ogretme_kapali). Ayri profilde tekrar ve durum/bitir/iptal izne bagli
// degildir.
//
// Tekrar betigi sahibinin oturumunda calisan koddur: "kuru", betigin uydugu
// bir istektir; guvenlik siniri degildir. Betigin ne yapacagini kuru kosu
// degil, betigi okumak ve onay karti sinirlar.

// TurTarayici, gostererek ogretme gorevidir.
const TurTarayici = "tarayici"

// Yetenek: YetenekTarayici ("tarayici"; protokol.go, Asama 1'den beri ayrilmis
// ad) ajanin tarayici gorevini yurutebildigini soyler.

// Tarayici islemleri.
const (
	TarayiciKayitBaslat = "kayit_baslat"
	TarayiciKayitBitir  = "kayit_bitir"
	TarayiciKayitIptal  = "kayit_iptal"
	TarayiciKayitDurum  = "kayit_durum"
	TarayiciTekrar      = "tekrar"
)

// Tarayici kipleri.
const (
	// TarayiciUzanti (varsayilan): sahibinin kendi Chrome'una Playwright
	// Extension uzerinden baglanilir (sahibinin oturumu).
	TarayiciUzanti = "uzanti"
	// TarayiciAyri: ayri, gecici profilli bir Chrome acilir (sinama; sahibinin
	// oturumu YOK).
	TarayiciAyri = "ayri"
)

// Sinirlar.
const (
	TarayiciVarsayilanSureSn = 600
	TarayiciEnAzSureSn       = 30
	TarayiciEnCokSureSn      = 1800
	TarayiciEnCokBetik       = 64 << 10
	TarayiciEnCokParam       = 32
	TarayiciEnCokParamDeger  = 16 << 10
)

// Hata kodlari.
const (
	HataOgretmeKapali = "ogretme_kapali" // merkez: ajanin ogretme izni kapali (kayit ve sahibinin Chrome'unda tekrar; konsoldaki ajan karti)
	HataAracYok       = "arac_yok"       // ajan: playwright-cli (ya da node) bulunamadi
	HataEklentiYok    = "eklenti_yok"    // ajan: Chrome'da Playwright Extension kurulu degil
	HataKayitSuruyor  = "kayit_suruyor"  // ajan: bir kayit zaten suruyor (tek kayit)
	HataKayitYok      = "kayit_yok"      // ajan: surmekte olan ya da bekleyen kayit yok
	HataBaglanamadi   = "baglanamadi"    // ajan: tarayiciya baglanilamadi (eklenti onayi verilmedi, zaman asimi)
	HataBetikHatasi   = "betik_hatasi"   // ajan: tekrar betigi hatayla bitti (sonuc.hata)
)

// PlaywrightEklentiAdresi, Playwright Extension'in Chrome Web Store sayfasidir
// (kimlik playwright-core'un lib/tools/utils/extension.js dosyasindan).
const PlaywrightEklentiAdresi = "https://chromewebstore.google.com/detail/playwright-extension/mmlmfjhmonkocbjadbfplnigmagldckm"

// TarayiciArg, tarayici gorevinin argumanidir.
type TarayiciArg struct {
	Islem string `json:"islem"`
	// Ad, kaydin adidir (kayit_baslat): kucuk harf, rakam ve tire, en cok 40.
	Ad string `json:"ad,omitempty"`
	// SureSn, kaydin sure siniridir (kayit_baslat; 0: varsayilan 600 sn).
	// Sure dolunca kayit kendiliginden biter ve dosyaya yazilir.
	SureSn int `json:"sure_sn,omitempty"`
	// Tarayici, uzanti (varsayilan) ya da ayri.
	Tarayici string `json:"tarayici,omitempty"`
	// Adres, baslangic adresi (bossa sahibinin sectigi sekmede kalinir; uzantida yeni sekme acilir).
	Adres string `json:"adres,omitempty"`
	// Betik (tekrar), Playwright kodunun GOVDESIDIR: ajan onu
	// "async page => { const P = {...}; <govde> }" icine koyar. Degerler
	// betige yazilmaz, P uzerinden okunur (P.metin, P.gorsel, P.kuru, P.ekran).
	Betik string `json:"betik,omitempty"`
	// Param (tekrar), P'ye giden metin degerleridir.
	Param map[string]string `json:"param,omitempty"`
	// Dosyalar (tekrar), P'ye yol olarak giden ajandaki dosyalardir; ajan
	// onlari calisma klasorune kopyalar ve kopyanin yolunu verir.
	Dosyalar map[string]string `json:"dosyalar,omitempty"`
	// Kuru (tekrar): betik P.kuru'yu gorunce son (yayin) dugmesinin onunde
	// durur ve P.ekran'a ekran goruntusu alir. Betigin uydugu bir istektir;
	// guvenlik siniri degildir (ne ajan ne merkez zorlar).
	Kuru bool `json:"kuru,omitempty"`
	// Oturum, servis kipinde oturum secimidir (OturumSecimi).
	Oturum string `json:"oturum,omitempty"`
	// Belirtec, Playwright Extension'in baglanti belirtecidir (eklentinin
	// ayarlarinda; Infisical'de saklanir, Pi cagri aninda verir). Verilirse
	// eklentinin baglanti sayfasi sahibine sormadan baglanir (tekrar). Gizlidir:
	// kullanim kaydina ve sonuca girmez, ajanda yalniz alt surecin ortamina.
	Belirtec string `json:"belirtec,omitempty"`
}

// TarayiciSonuc, tarayici gorevinin bitti.sonuc alanidir.
type TarayiciSonuc struct {
	Islem string `json:"islem"`
	// Durum: kayitta | bitti | iptal | yok | tamam | kuru_tamam | hata.
	Durum     string `json:"durum"`
	Ad        string `json:"ad,omitempty"`
	Tarayici  string `json:"tarayici,omitempty"`
	Baslangic string `json:"baslangic,omitempty"` // RFC 3339
	Bitis     string `json:"bitis,omitempty"`     // kayit_baslat/durum: sure sinirinin dolacagi an
	KalanSn   int    `json:"kalan_sn,omitempty"`
	// Neden (kayit_bitir): bitir | sure_doldu.
	Neden string `json:"neden,omitempty"`
	// Dosya (kayit_bitir), ham kaydin ajandaki yoludur (Pi "dosya al" ile alir,
	// isledikten sonra kayit_iptal ya da sonraki kayit onu siler). Kayit
	// kodu merkezin gorev kaydina girmesin diye sonuca konmaz.
	Dosya  string `json:"dosya,omitempty"`
	Eylem  int    `json:"eylem,omitempty"` // kayittaki "await" satiri sayisi
	SureSn int    `json:"sure_sn,omitempty"`
	// Tekrar sonucu: betigin dondurdugu deger (metin, kisaltilir), ekran
	// goruntusunun ajandaki yolu (varsa) ve hata iletisi.
	Deger string `json:"deger,omitempty"`
	Ekran string `json:"ekran,omitempty"`
	Hata  string `json:"hata,omitempty"`
	Not   string `json:"not,omitempty"`
}

var (
	tarayiciAdDeseni    = regexp.MustCompile(`^[a-z0-9][a-z0-9-]{0,39}$`)
	tarayiciParamDeseni = regexp.MustCompile(`^[a-z][a-z0-9_]{0,31}$`)
)

// TarayiciAdGecerli, kayit adinin gecerli oldugunu soyler.
func TarayiciAdGecerli(ad string) bool { return tarayiciAdDeseni.MatchString(ad) }

// TarayiciDenetle, argumani denetler.
func TarayiciDenetle(a TarayiciArg) error {
	switch a.Tarayici {
	case "", TarayiciUzanti, TarayiciAyri:
	default:
		return fmt.Errorf("tarayıcı uzanti ya da ayri olmalı: %q", a.Tarayici)
	}
	if a.Adres != "" && !strings.HasPrefix(a.Adres, "https://") && !strings.HasPrefix(a.Adres, "http://") {
		return fmt.Errorf("adres http(s) olmalı")
	}
	switch a.Islem {
	case TarayiciKayitBaslat:
		if !TarayiciAdGecerli(a.Ad) {
			return fmt.Errorf("kayıt adı küçük harf, rakam ve tire olmalı (en çok 40): %q", a.Ad)
		}
		if a.SureSn != 0 && (a.SureSn < TarayiciEnAzSureSn || a.SureSn > TarayiciEnCokSureSn) {
			return fmt.Errorf("süre %d-%d sn olmalı", TarayiciEnAzSureSn, TarayiciEnCokSureSn)
		}
	case TarayiciKayitBitir, TarayiciKayitIptal, TarayiciKayitDurum:
	case TarayiciTekrar:
		if strings.TrimSpace(a.Betik) == "" {
			return fmt.Errorf("betik boş")
		}
		if len(a.Betik) > TarayiciEnCokBetik {
			return fmt.Errorf("betik en çok %d KiB olmalı", TarayiciEnCokBetik>>10)
		}
		if len(a.Param)+len(a.Dosyalar) > TarayiciEnCokParam {
			return fmt.Errorf("en çok %d parametre", TarayiciEnCokParam)
		}
		for k, v := range a.Param {
			if !tarayiciParamDeseni.MatchString(k) || k == "kuru" || k == "ekran" {
				return fmt.Errorf("parametre adı geçersiz: %q", k)
			}
			if len(v) > TarayiciEnCokParamDeger || !utf8.ValidString(v) {
				return fmt.Errorf("parametre değeri geçersiz ya da çok uzun: %s", k)
			}
		}
		for k, v := range a.Dosyalar {
			if !tarayiciParamDeseni.MatchString(k) || k == "kuru" || k == "ekran" {
				return fmt.Errorf("dosya parametresi adı geçersiz: %q", k)
			}
			if _, cakisma := a.Param[k]; cakisma {
				return fmt.Errorf("aynı ad hem param hem dosya: %s", k)
			}
			if strings.TrimSpace(v) == "" {
				return fmt.Errorf("dosya yolu boş: %s", k)
			}
		}
	default:
		return fmt.Errorf("bilinmeyen işlem: %q", a.Islem)
	}
	return nil
}

// TarayiciOzeti, kullanim kaydinin ozetidir: param DEGERLERI yazilmaz.
func TarayiciOzeti(ham json.RawMessage) (string, bool) {
	var a TarayiciArg
	if json.Unmarshal(ham, &a) != nil {
		return "(bozuk argüman)", false
	}
	s := a.Islem
	if a.Ad != "" {
		s += " " + a.Ad
	}
	if a.Tarayici != "" {
		s += " (" + a.Tarayici + ")"
	}
	if a.Adres != "" {
		s += " " + baglantiOzeti(a.Adres)
	}
	if a.Islem == TarayiciTekrar {
		var adlar []string
		for k := range a.Param {
			adlar = append(adlar, k)
		}
		for k := range a.Dosyalar {
			adlar = append(adlar, k+"(dosya)")
		}
		sort.Strings(adlar)
		s += fmt.Sprintf(" betik %d bayt", len(a.Betik))
		if len(adlar) > 0 {
			s += ", param " + strings.Join(adlar, ",") + " (değerler gizli)"
		}
		if a.Kuru {
			s += ", kuru"
		}
		return s, len(a.Param) > 0
	}
	return s, false
}
