package protokol

import (
	"fmt"
	"net/url"
	"regexp"
	"strings"
	"unicode/utf8"
)

// Cihazlar arasi firlatma (Asama 13.8, 2026-12-01; hepsi eklemedir). Sahibi el
// kontrolu acikken halka menunun "Cihazlar" alt halkasindan (ya da "tut ve
// firlat" hareketiyle) bir icerigi baska bir cihaza gonderir: baska bir ajan
// ya da kayitli bir televizyon.
//
// Guvenlik (degismez kurallar):
//   - Gonderim merkez uzerinden ve merkezin yetkisiyle olur: kaynak ajan
//     yalniz istegi yollar; dosyayi merkezin S3 aktarimi tasir, hedefe giden
//     her is merkezin gorevidir. Ajanlar birbirine dogrudan baglanmaz.
//   - Kaynak ajanin "el" izni ust sinirdir: kapaliysa merkez istegi
//     reddeder (firlat_izin_yok).
//   - Alicida hicbir sey CALISTIRILMAZ: dosya ve metin (.txt; 0.7.18'den
//     beri panoya yazilmaz) yalniz Indirilenler'e kaydedilir (acilmaz),
//     baglanti yalniz http/https (AdresDenetle) ve varsayilan tarayicida
//     acilir; alici gorunur bildirim gosterir (bildirim gorevi).
//   - Yalniz Windows ajanlari hedef olur (0.7.18): Linux ajani hicbir sey almaz.
//   - Metin gizlidir: merkez gunlugune, kullanim kaydina ve sonuca yazilmaz.
//
// Eski merkez firlat cercevelerini tanimaz (yanit vermez; ajan sure dolunca
// "merkez yanit vermedi" der). Eski ajan cerceveleri yollamaz.

// Firlatma cerceveleri (WebSocket).
const (
	TFirlatHedeflerIste = "firlat_hedefler_iste" // ajan -> merkez: hedef listesi
	TFirlatHedefler     = "firlat_hedefler"      // merkez -> ajan
	TFirlatIste         = "firlat_iste"          // ajan -> merkez: gonder
	TFirlatSonuc        = "firlat_sonuc"         // merkez -> ajan
)

// Firlatma hedef turleri.
const (
	FirlatHedefAjan = "ajan"
	FirlatHedefTv   = "tv"
)

// Firlatma icerik turleri (FirlatIcerik.Tur ve FirlatHedefi.Kabul).
const (
	FirlatBaglanti = "baglanti" // http/https adres: ajanda varsayilan tarayicida, televizyonda tv baglanti
	FirlatMetin    = "metin"    // kaynagin pano metni: alicinin Indirilenler'ine .txt (0.7.18; panosuna yazilmaz; televizyona gitmez)
	FirlatDosya    = "dosya"    // tek dosya: alicinin Indirilenler klasorune (acilmaz)
)

// Firlatma hareketleri (FirlatIste.Hareket; yalniz kayit ve gunluk).
const (
	FirlatHareketHalka   = "halka"   // halka menu > Cihazlar
	FirlatHareketSavurma = "savurma" // tut ve firlat (cimdikle tut, savur)
)

// Firlatma sinirlari.
const (
	FirlatEnCokMetin  = 64 << 10 // pano_yaz ile ayni
	FirlatEnCokHedef  = 16
	FirlatEnCokDosya  = 2 << 30 // 2 GiB: elle hizli bir hareketin kazara buyuk aktarim baslatmasina karsi
	FirlatEnCokYol    = 1024
	FirlatEnCokIstekA = 64 // istek kimligi
)

// Firlatma hata kodlari.
const (
	HataFirlatIzinYok        = "firlat_izin_yok"       // kaynak ajanin el izni kapali
	HataHedefYok             = "hedef_yok"             // hedef bilinmiyor, cevrimdisi ya da kaynagin kendisi
	HataIcerikDesteklenmiyor = "icerik_desteklenmiyor" // hedef bu icerik turunu almaz (ornek: televizyona dosya)
	HataIcerikYok            = "icerik_yok"            // gonderilecek bir sey bulunamadi (pano bos, Gezgin'de secim yok)
	HataIcerikGecersiz       = "icerik_gecersiz"       // adres http/https degil, metin cok uzun, yol gecersiz
)

// FirlatHedefi, firlatilabilecek bir cihazdir.
type FirlatHedefi struct {
	ID  string `json:"id"`  // aj_<12 hex> ya da tv_<12 hex>
	Ad  string `json:"ad"`  // gosterim adi
	Tur string `json:"tur"` // FirlatHedefAjan | FirlatHedefTv
	// Kabul, hedefin aldigi icerik turleridir (bos degil).
	Kabul []string `json:"kabul"`
}

// FirlatHedeflerIste, ajanin hedef listesi istegidir.
type FirlatHedeflerIste struct {
	Istek string `json:"istek"`
}

// FirlatHedefler, merkezin hedef listesidir (kaynak ajan haric, cevrimici
// ajanlar ve ulasilabilir televizyonlar; ada gore, ajanlar once).
type FirlatHedefler struct {
	Istek    string         `json:"istek"`
	Hedefler []FirlatHedefi `json:"hedefler"`
	Hata     string         `json:"hata,omitempty"`
	Neden    string         `json:"neden,omitempty"`
}

// FirlatIcerik, gonderilen seydir. Metin GIZLIDIR.
type FirlatIcerik struct {
	Tur      string `json:"tur"`
	Baglanti string `json:"baglanti,omitempty"`
	Metin    string `json:"metin,omitempty"`
	// Yol, dosyanin kaynak ajandaki mutlak yoludur (Gezgin'de secili tek dosya).
	Yol string `json:"yol,omitempty"`
}

// FirlatIste, ajanin gonderim istegidir.
type FirlatIste struct {
	Istek   string       `json:"istek"`
	Hedef   string       `json:"hedef"`
	Icerik  FirlatIcerik `json:"icerik"`
	Hareket string       `json:"hareket,omitempty"`
}

// FirlatSonuc, merkezin gonderim yanitidir. Hata bossa gonderildi.
type FirlatSonuc struct {
	Istek   string `json:"istek"`
	Hata    string `json:"hata,omitempty"`
	Neden   string `json:"neden,omitempty"`
	HedefAd string `json:"hedef_ad,omitempty"`
	// Ozet, kisa Turkce sonuctur ("bağlantı açıldı", "dosya İndirilenler'e
	// kondu: rapor.pdf"); metnin kendisini icermez.
	Ozet string `json:"ozet,omitempty"`
	// Bildirildi, alicida gorunur bildirim gosterildi.
	Bildirildi bool `json:"bildirildi,omitempty"`
}

func (*FirlatHedeflerIste) MesajTuru() string { return TFirlatHedeflerIste }
func (*FirlatHedefler) MesajTuru() string     { return TFirlatHedefler }
func (*FirlatIste) MesajTuru() string         { return TFirlatIste }
func (*FirlatSonuc) MesajTuru() string        { return TFirlatSonuc }

var firlatHedefKalibi = regexp.MustCompile(`^(aj|tv)_[0-9a-f]{12}$`)

// FirlatHedefGecerli, hedef kimliginin bicimini denetler.
func FirlatHedefGecerli(id string) bool { return firlatHedefKalibi.MatchString(id) }

// FirlatIcerikDenetle, icerigi turune gore denetler (merkez ve ajan ayri
// ayri). Dosya yolunun mutlakligini merkez kaynak ajanin isletim sistemine
// gore ayrica denetler.
func FirlatIcerikDenetle(i FirlatIcerik) error {
	switch i.Tur {
	case FirlatBaglanti:
		if i.Metin != "" || i.Yol != "" {
			return fmt.Errorf("bağlantıda metin ya da yol olamaz")
		}
		return AdresDenetle(i.Baglanti)
	case FirlatMetin:
		if i.Baglanti != "" || i.Yol != "" {
			return fmt.Errorf("metinde bağlantı ya da yol olamaz")
		}
		if i.Metin == "" || !utf8.ValidString(i.Metin) || len(i.Metin) > FirlatEnCokMetin {
			return fmt.Errorf("metin boş olmamalı, en çok %d bayt geçerli UTF-8 olmalı", FirlatEnCokMetin)
		}
		return nil
	case FirlatDosya:
		if i.Baglanti != "" || i.Metin != "" {
			return fmt.Errorf("dosyada bağlantı ya da metin olamaz")
		}
		if i.Yol == "" || len(i.Yol) > FirlatEnCokYol || !utf8.ValidString(i.Yol) || strings.ContainsAny(i.Yol, "*?\x00\n\r") {
			return fmt.Errorf("dosya yolu geçersiz")
		}
		return nil
	}
	return fmt.Errorf("bilinmeyen içerik türü %q", kisalt(i.Tur, 20))
}

// FirlatOzeti, icerigin gunluge ve bildirime yazilabilir, GIZLI METIN
// ICERMEYEN ozetidir: baglantida sema + makine + yol (sorgu ve parca
// yazilmaz), metinde karakter sayisi, dosyada dosya adi.
func FirlatOzeti(i FirlatIcerik) string {
	switch i.Tur {
	case FirlatBaglanti:
		return "bağlantı " + baglantiOzeti(i.Baglanti)
	case FirlatMetin:
		return fmt.Sprintf("metin (%d karakter)", utf8.RuneCountInString(i.Metin))
	case FirlatDosya:
		return "dosya " + kisalt(YolAdi(i.Yol), 80)
	}
	return i.Tur
}

// BaglantiMakinesi, adresin makine adidir (bildirim icin; cozulemezse bos).
func BaglantiMakinesi(s string) string {
	u, err := url.Parse(strings.TrimSpace(s))
	if err != nil {
		return ""
	}
	return u.Hostname()
}

// YolAdi, Windows ya da Unix yolunun son bolumudur (dosya adi).
func YolAdi(yol string) string {
	yol = strings.TrimRight(yol, `\/`)
	if i := strings.LastIndexAny(yol, `\/`); i >= 0 {
		return yol[i+1:]
	}
	return yol
}

// Bildirim gorevi (Asama 13.8): alici ajanin Windows oturum parcasi tepsi
// simgesinden sessiz bir balon gosterir. Yalniz merkezin firlatma isi
// gonderir (/yerel/gorev kabul etmez). Linux ajani bildirmez.
const (
	TurBildirim     = "bildirim"
	YetenekBildirim = "bildirim"
	// BildirimEnCok, baslik ve metnin en cok karakter sayisidir (Windows
	// NOTIFYICONDATA: baslik 63, metin 255).
	BildirimEnCokBaslik = 63
	BildirimEnCokMetin  = 255
)

// BildirimArg, bildirim gorevinin argumanidir.
type BildirimArg struct {
	Baslik string `json:"baslik"`
	Metin  string `json:"metin"`
}

// BildirimDenetle, argumani denetler.
func BildirimDenetle(a BildirimArg) error {
	if strings.TrimSpace(a.Metin) == "" || !utf8.ValidString(a.Baslik) || !utf8.ValidString(a.Metin) ||
		utf8.RuneCountInString(a.Baslik) > BildirimEnCokBaslik || utf8.RuneCountInString(a.Metin) > BildirimEnCokMetin {
		return fmt.Errorf("bildirim başlığı en çok %d, metni 1-%d karakter olmalı", BildirimEnCokBaslik, BildirimEnCokMetin)
	}
	return nil
}
