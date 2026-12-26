package merkez

import (
	"bytes"
	"encoding/json"
	"reflect"
	"strings"
	"unicode"
)

// AdDuzle, adi karsilastirma icin sadelestirir: kucuk harfe cevirir, Turkce
// harfleri ASCII karsiligina indirir (ı/i, ş/s, ğ/g, ü/u, ö/o, ç/c) ve
// bosluklari teke dusurur. "Ev PC", "ev pc" ve "EV  PC" ayni sonucu verir.
func AdDuzle(s string) string {
	var b strings.Builder
	b.Grow(len(s))
	boslukBekliyor := false
	for _, r := range s {
		switch r {
		case 'I', 'İ', 'ı', 'i':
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
		case '̇': // birlesen nokta (i̇); "İ" kucultulunce cikar
			continue
		}
		if unicode.IsSpace(r) {
			boslukBekliyor = b.Len() > 0
			continue
		}
		if boslukBekliyor {
			b.WriteByte(' ')
			boslukBekliyor = false
		}
		b.WriteRune(unicode.ToLower(r))
	}
	return b.String()
}

// adTemizle, kullanicidan gelen adi saklanacak bicime getirir: denetim
// karakterlerini atar, bosluklari teke dusurur, 64 harfle sinirlar.
func adTemizle(s string) string {
	return strings.TrimSpace(metinTemizle(strings.Join(strings.Fields(metinTemizle(s, 0)), " "), 64))
}

// Ajandan gelen metinlerin uzunluk sinirlari (harf). Sinir diski ve komut
// ciktisini korur; saglam ajanin degerleri bunun cok altindadir.
const (
	bilgiMetinEnCok = 1024
	surumEnCok      = 64
	nedenEnCok      = 200
)

// metinTemizle, ajandan gelen metni gunlukte ve komut ciktisinda guvenle
// yazilacak hale getirir: satir sonu ve oteki denetim karakterleri (terminal
// kodlari dahil) bosluk olur, gorunmeyen bicim karakterleri (yon degistirme,
// sifir genislik) atilir. enCok harfle sinirlar; 0: sinirsiz. Kalan bosluklara
// dokunmaz: ajana geri giden adlar ve yollar bozulmasin.
func metinTemizle(s string, enCok int) string {
	s = strings.Map(func(r rune) rune {
		switch {
		case unicode.IsControl(r), unicode.In(r, unicode.Zl, unicode.Zp):
			return ' '
		case unicode.Is(unicode.Cf, r):
			return -1
		}
		return r
	}, s)
	if enCok > 0 && len(s) > enCok {
		if l := []rune(s); len(l) > enCok {
			s = string(l[:enCok])
		}
	}
	return s
}

var hamJSONTuru = reflect.TypeFor[json.RawMessage]()

// metinleriTemizle, isaret edilen yapidaki butun metinlere (ic ice yapilar,
// diziler ve ham JSON dahil) metinTemizle uygular; sonradan eklenen alan
// unutulmasin diye alan adi saymaz. Ajandan gelen yapi merkeze girerken
// cagrilir; gorevin ham ciktisina uygulanmaz.
func metinleriTemizle(isaret any, enCok int) {
	var gez func(v reflect.Value)
	gez = func(v reflect.Value) {
		if v.Type() == hamJSONTuru {
			if y, degisti := hamJSONTemizle(v.Bytes(), enCok); degisti {
				v.SetBytes(y)
			}
			return
		}
		switch v.Kind() {
		case reflect.String:
			v.SetString(metinTemizle(v.String(), enCok))
		case reflect.Pointer:
			if !v.IsNil() {
				gez(v.Elem())
			}
		case reflect.Struct:
			for i := range v.NumField() {
				if a := v.Field(i); a.CanSet() {
					gez(a)
				}
			}
		case reflect.Slice, reflect.Array:
			for i := range v.Len() {
				gez(v.Index(i))
			}
		}
	}
	gez(reflect.ValueOf(isaret))
}

// hamJSONTemizle, ham JSON'daki metinleri ve alan adlarini temizler. Hicbiri
// degismediyse false doner ve cagiran ham hali korur.
func hamJSONTemizle(ham []byte, enCok int) ([]byte, bool) {
	coz := json.NewDecoder(bytes.NewReader(ham))
	coz.UseNumber()
	var kok any
	if coz.Decode(&kok) != nil {
		return nil, false
	}
	degisti := false
	temizle := func(s string) string {
		y := metinTemizle(s, enCok)
		degisti = degisti || y != s
		return y
	}
	var gez func(v any) any
	gez = func(v any) any {
		switch x := v.(type) {
		case string:
			return temizle(x)
		case []any:
			for i := range x {
				x[i] = gez(x[i])
			}
		case map[string]any:
			y := make(map[string]any, len(x))
			for ad, d := range x {
				y[temizle(ad)] = gez(d)
			}
			return y
		}
		return v
	}
	kok = gez(kok)
	if !degisti {
		return nil, false
	}
	y, err := json.Marshal(kok)
	return y, err == nil
}
