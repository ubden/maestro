// Paket aktarim, merkez ile ajanin ortak dosya aktarim kodudur: hazir imzali
// adreslere akitarak yukleme (tek parca ve cok parcali), indirme, SHA-256
// ozeti, ilerleme satirlari ve dosya adi temizligi. Dosya hicbir zaman
// tamamen bellege alinmaz.
package aktarim

import (
	"fmt"
	"path/filepath"
	"strings"
	"unicode"
	"unicode/utf8"
)

// enUzunAd, temizlenmis dosya adinin en cok harf sayisidir.
const enUzunAd = 120

// ayrilmisAdlar, Windows'ta dosya adi olamayan aygit adlaridir.
var ayrilmisAdlar = map[string]bool{
	"CON": true, "PRN": true, "AUX": true, "NUL": true,
	"COM1": true, "COM2": true, "COM3": true, "COM4": true, "COM5": true, "COM6": true, "COM7": true, "COM8": true, "COM9": true,
	"LPT1": true, "LPT2": true, "LPT3": true, "LPT4": true, "LPT5": true, "LPT6": true, "LPT7": true, "LPT8": true, "LPT9": true,
}

// YolTabani, hem "/" hem "\" ayiracli yolun son bolumunu dondurur (yol baska
// bir isletim sisteminden gelmis olabilir).
func YolTabani(yol string) string {
	yol = strings.TrimRight(yol, `/\`)
	if i := strings.LastIndexAny(yol, `/\`); i >= 0 {
		return yol[i+1:]
	}
	return yol
}

// AdTemizle, dosya adini hem S3 anahtarinda hem Windows ve Linux'ta guvenle
// kullanilacak bicime getirir: yol ayiraclari ve Windows'un yasakli harfleri
// (<>:"|?*) "_" olur, denetim karakterleri atilir, bosluklar teke iner, sondaki
// nokta ve bosluk atilir, ad 120 harfle sinirlanir (uzanti korunur). Turkce
// harfler ve diger Unicode harfler korunur. Bos sonuc "dosya" olur.
func AdTemizle(ad string) string {
	if !utf8.ValidString(ad) {
		ad = strings.ToValidUTF8(ad, "_")
	}
	var b strings.Builder
	bosluk := false
	for _, r := range ad {
		switch {
		case r == '/' || r == '\\' || r == '<' || r == '>' || r == ':' || r == '"' || r == '|' || r == '?' || r == '*':
			r = '_'
		case unicode.IsSpace(r):
			bosluk = b.Len() > 0
			continue
		case unicode.IsControl(r) || r == utf8.RuneError || unicode.Is(unicode.Cf, r):
			continue
		}
		if bosluk {
			b.WriteByte(' ')
			bosluk = false
		}
		b.WriteRune(r)
	}
	temiz := strings.TrimRight(b.String(), ". ")
	if temiz == "" || strings.Trim(temiz, ".") == "" {
		return "dosya"
	}
	if harfler := []rune(temiz); len(harfler) > enUzunAd {
		uzanti := []rune(uzantiAl(temiz))
		if len(uzanti) > 20 {
			uzanti = nil
		}
		govde := harfler[:enUzunAd-len(uzanti)]
		temiz = strings.TrimRight(string(govde), ". ") + string(uzanti)
	}
	govde := temiz
	if i := strings.IndexByte(govde, '.'); i > 0 {
		govde = govde[:i]
	}
	if ayrilmisAdlar[strings.ToUpper(govde)] {
		temiz = "_" + temiz
	}
	return temiz
}

// uzantiAl, adin uzantisini dondurur; nokta ile baslayan ve baska noktasi
// olmayan adlar (".bashrc") uzantisiz sayilir.
func uzantiAl(ad string) string {
	uz := filepath.Ext(ad)
	if uz == ad {
		return ""
	}
	return uz
}

// BosAdBul, klasorde ad varsa "ad (2).uzanti", "ad (3).uzanti"... biciminde
// kullanilmayan ilk adi dondurur. varMi, yolun dolu olup olmadigini soyler.
func BosAdBul(dizin, ad string, varMi func(yol string) bool) string {
	if !varMi(filepath.Join(dizin, ad)) {
		return ad
	}
	uzanti := uzantiAl(ad)
	govde := strings.TrimSuffix(ad, uzanti)
	for n := 2; n < 10000; n++ {
		aday := fmt.Sprintf("%s (%d)%s", govde, n, uzanti)
		if !varMi(filepath.Join(dizin, aday)) {
			return aday
		}
	}
	return fmt.Sprintf("%s (%d)%s", govde, 10000, uzanti)
}
