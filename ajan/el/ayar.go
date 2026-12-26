package el

import (
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"math"
	"os"
	"slices"
	"sort"
	"strings"
	"sync"
	"unicode"
	"unicode/utf8"
)

// AyarTanimi, bir ayarin adi, turu, araligi ve aciklamasidir. Tanimlar
// web/ayar-tanim.json'dadir; Go dogrulamasi, sayfanin paneli ve Node
// sinamalari ayni dosyayi okur (tek kaynak).
type AyarTanimi struct {
	Ad string `json:"ad"`
	// Tur, "sayi" (bos), "secim" ya da "metin"dir. Secimde deger
	// Secenekler'den biri, sayida EnAz..EnCok arasidir; metinde (bindirme,
	// kamera adi) en cok EnCok bayt, denetim karakteri yok.
	Tur        string   `json:"tur,omitempty"`
	Secenekler []string `json:"secenekler,omitempty"`
	Grup       string   `json:"grup"` // "temel" | "gelismis"
	Etiket     string   `json:"etiket"`
	Birim      string   `json:"birim,omitempty"`
	// Varsayilan, sayida float64, secimde string.
	Varsayilan any     `json:"varsayilan"`
	EnAz       float64 `json:"en_az,omitempty"`
	EnCok      float64 `json:"en_cok,omitempty"`
	Adim       float64 `json:"adim,omitempty"`
	Aciklama   string  `json:"aciklama"`
}

// Secim, tanimin secim turunde oldugunu soyler.
func (t AyarTanimi) Secim() bool { return t.Tur == "secim" }

// Metin, tanimin serbest metin turunde oldugunu soyler.
func (t AyarTanimi) Metin() bool { return t.Tur == "metin" }

// metinGecerli, metin ayarinin degeri gecerli mi: en cok n bayt, gecerli
// UTF-8, denetim karakteri yok.
func metinGecerli(s string, n float64) bool {
	if float64(len(s)) > n || !utf8.ValidString(s) {
		return false
	}
	for _, r := range s {
		if unicode.IsControl(r) {
			return false
		}
	}
	return true
}

// Ayar, ayar adindan degere eslemedir (sayi: float64, secim: string).
// Bilinen her ad doludur (Varsayilan ya da Coz/Oku sonucu).
type Ayar map[string]any

var (
	tanimOnce  sync.Once
	tanimlar   []AyarTanimi
	tanimHata  error
	tanimDizin map[string]int
)

// Tanimlar, gomulu ayar tanimlaridir (dosyadaki sirayla).
func Tanimlar() ([]AyarTanimi, error) {
	tanimOnce.Do(func() {
		ham, err := webDosyalari.ReadFile("web/ayar-tanim.json")
		if err != nil {
			tanimHata = err
			return
		}
		d := json.NewDecoder(bytes.NewReader(ham))
		d.DisallowUnknownFields()
		if err := d.Decode(&tanimlar); err != nil {
			tanimHata = fmt.Errorf("ayar-tanim.json: %w", err)
			return
		}
		tanimDizin = map[string]int{}
		for i, t := range tanimlar {
			if _, var_ := tanimDizin[t.Ad]; var_ || t.Ad == "" {
				tanimHata = fmt.Errorf("ayar-tanim.json: yinelenen ya da boş ad %q", t.Ad)
				return
			}
			switch t.Tur {
			case "metin":
				v, ok := t.Varsayilan.(string)
				if !ok || t.EnCok <= 0 || !metinGecerli(v, t.EnCok) {
					tanimHata = fmt.Errorf("ayar-tanim.json: %s metin varsayılanı ya da uzunluğu geçersiz", t.Ad)
					return
				}
			case "secim":
				v, ok := t.Varsayilan.(string)
				if !ok || len(t.Secenekler) < 2 || !slices.Contains(t.Secenekler, v) {
					tanimHata = fmt.Errorf("ayar-tanim.json: %s seçim varsayılanı seçeneklerde değil", t.Ad)
					return
				}
			case "":
				v, ok := t.Varsayilan.(float64)
				if !ok || !(t.EnAz <= v && v <= t.EnCok) || t.Adim <= 0 {
					tanimHata = fmt.Errorf("ayar-tanim.json: %s varsayılanı aralık dışı ya da adım geçersiz", t.Ad)
					return
				}
			default:
				tanimHata = fmt.Errorf("ayar-tanim.json: %s bilinmeyen tür %q", t.Ad, t.Tur)
				return
			}
			tanimDizin[t.Ad] = i
		}
	})
	return tanimlar, tanimHata
}

// Varsayilan, butun ayarlarin varsayilan degerleridir.
func Varsayilan() Ayar {
	t, err := Tanimlar()
	if err != nil {
		panic(err) // gomulu dosya bozuk: derleme hatasi gibidir, sinama yakalar
	}
	a := Ayar{}
	for _, d := range t {
		a[d.Ad] = d.Varsayilan
	}
	return a
}

// Denetle, her ayarin tanimli, dogru turde ve araligi icinde oldugunu ve
// ayarlar arasi kurallari denetler.
func (a Ayar) Denetle() error {
	t, err := Tanimlar()
	if err != nil {
		return err
	}
	var hatalar []string
	for ad := range a {
		if _, ok := tanimDizin[ad]; !ok {
			hatalar = append(hatalar, fmt.Sprintf("bilinmeyen ayar %q", ad))
		}
	}
	for _, d := range t {
		v, ok := a[d.Ad]
		if !ok {
			hatalar = append(hatalar, fmt.Sprintf("%s eksik", d.Ad))
			continue
		}
		if d.Metin() {
			s, ok := v.(string)
			if !ok || !metinGecerli(s, d.EnCok) {
				hatalar = append(hatalar, fmt.Sprintf("%s metin değil ya da %g bayttan uzun / denetim karakterli", d.Ad, d.EnCok))
			}
			continue
		}
		if d.Secim() {
			s, ok := v.(string)
			if !ok || !slices.Contains(d.Secenekler, s) {
				hatalar = append(hatalar, fmt.Sprintf("%s = %v, seçenekler %s", d.Ad, v, strings.Join(d.Secenekler, ", ")))
			}
			continue
		}
		f, ok := v.(float64)
		switch {
		case !ok || math.IsNaN(f) || math.IsInf(f, 0):
			hatalar = append(hatalar, fmt.Sprintf("%s sayı değil (%v)", d.Ad, v))
		case f < d.EnAz || f > d.EnCok:
			hatalar = append(hatalar, fmt.Sprintf("%s = %g, aralık %g..%g", d.Ad, f, d.EnAz, d.EnCok))
		}
	}
	if len(hatalar) == 0 {
		kural := func(kosul bool, ileti string) {
			if !kosul {
				hatalar = append(hatalar, ileti)
			}
		}
		s := a.Sayi
		kural(s("kapanma") < s("acilma"), fmt.Sprintf("kapanma (%g) açılmadan (%g) küçük olmalı", s("kapanma"), s("acilma")))
		kural(s("acilma") < s("yaklasma"), fmt.Sprintf("açılma (%g) yaklaşmadan (%g) küçük olmalı", s("acilma"), s("yaklasma")))
		kural(s("kenar_sol")+s("kenar_sag") <= 0.9, "kenar_sol + kenar_sag en çok 0.9")
		kural(s("kenar_ust")+s("kenar_alt") <= 0.9, "kenar_ust + kenar_alt en çok 0.9")
		kural(s("kivrik_oran") < s("acik_oran"), "kivrik_oran acik_oran'dan küçük olmalı")
		kural(s("kayip_birak_ms") <= s("kayip_ms"), "kayip_birak_ms kayip_ms'den büyük olamaz")
		kural(s("el_sayisi") == math.Round(s("el_sayisi")), "el_sayisi tam sayı olmalı")
		kural(s("goreli_kazanc") <= s("goreli_en_kazanc"), "goreli_kazanc goreli_en_kazanc'tan büyük olamaz")
		// Asama 13 (sayfadaki ayarDuzelt ile ayni kurallar).
		kural(!(a.Metin("sag_tik") == "yuzuk" && a.Metin("halka_tetik") == "yuzuk"),
			"yüzük parmağı aynı anda sağ tık ve halka tetiği olamaz (halka_tetik uclu olmalı)")
		kural(s("uzun_tik_ms") >= s("surukleme_bekle_ms")+100, "uzun_tik_ms surukleme_bekle_ms'den en az 100 ms uzun olmalı")
	}
	if len(hatalar) > 0 {
		sort.Strings(hatalar)
		return errors.New("ayar geçersiz: " + strings.Join(hatalar, "; "))
	}
	return nil
}

// Coz, JSON nesnesini varsayilanlarin uzerine yazar ve denetler. Eksik
// ayar varsayilanini alir (eski surumun kaydettigi dosya yeni ayarlar
// olmadan da yuklenir); bilinmeyen ad, yanlis turde ya da aralik disi
// deger hatadir (yazim yanlisi sessizce yok sayilmasin).
func Coz(veri []byte) (Ayar, error) {
	var ham map[string]json.RawMessage
	if err := json.Unmarshal(veri, &ham); err != nil {
		return nil, fmt.Errorf("ayar JSON nesnesi değil: %w", err)
	}
	if _, err := Tanimlar(); err != nil {
		return nil, err
	}
	a := Varsayilan()
	var hatalar []string
	for ad, v := range ham {
		i, ok := tanimDizin[ad]
		if !ok {
			hatalar = append(hatalar, fmt.Sprintf("bilinmeyen ayar %q", ad))
			continue
		}
		if tanimlar[i].Secim() || tanimlar[i].Metin() {
			var s string
			if err := json.Unmarshal(v, &s); err != nil {
				hatalar = append(hatalar, fmt.Sprintf("%s metin değil (%s)", ad, string(v)))
				continue
			}
			a[ad] = s
			continue
		}
		var f float64
		if err := json.Unmarshal(v, &f); err != nil {
			hatalar = append(hatalar, fmt.Sprintf("%s sayı değil (%s)", ad, string(v)))
			continue
		}
		a[ad] = f
	}
	if len(hatalar) > 0 {
		sort.Strings(hatalar)
		return nil, errors.New("ayar geçersiz: " + strings.Join(hatalar, "; "))
	}
	if err := a.Denetle(); err != nil {
		return nil, err
	}
	return a, nil
}

// Oku, ayar dosyasini okur (Coz kurallariyla).
func Oku(yol string) (Ayar, error) {
	veri, err := os.ReadFile(yol)
	if err != nil {
		return nil, err
	}
	a, err := Coz(veri)
	if err != nil {
		return nil, fmt.Errorf("%s: %w", yol, err)
	}
	return a, nil
}

// JSON, ayarin girintili JSON'udur (adlar sirali).
func (a Ayar) JSON() []byte {
	b, _ := json.MarshalIndent(map[string]any(a), "", "  ")
	return append(b, '\n')
}

// Yaz, ayari denetleyip dosyaya (gecici dosya + yeniden adlandirma) yazar.
func (a Ayar) Yaz(yol string) error {
	if err := a.Denetle(); err != nil {
		return err
	}
	gecici := yol + ".yaziliyor"
	if err := os.WriteFile(gecici, a.JSON(), 0o600); err != nil {
		return err
	}
	return os.Rename(gecici, yol)
}

// Sayi, sayisal ayarin degeridir (yoksa ya da sayi degilse varsayilani; o da
// yoksa 0).
func (a Ayar) Sayi(ad string) float64 {
	if v, ok := a[ad].(float64); ok {
		return v
	}
	if v, ok := Varsayilan()[ad].(float64); ok {
		return v
	}
	return 0
}

// ImlecKipi, gecerli imlec kipidir ("mutlak" | "goreli"): bindirme
// gorunumunde bindirme_imlec_kipi (varsayilan mutlak: imlec elin
// hologramdaki yerinde), pencere gorunumunde imlec_kipi
// (varsayilan goreli). Sayfadaki bindirme.mjs imlecKipi ile ayni kural; eski
// surumlerin dosyasindaki imlec_kipi bindirmeyi etkilemez.
func (a Ayar) ImlecKipi() string {
	k := a.Metin("imlec_kipi")
	if a.Metin("el_gorunum") == "bindirme" {
		k = a.Metin("bindirme_imlec_kipi")
	}
	if k == "goreli" {
		return "goreli"
	}
	return "mutlak"
}

// Metin, secim ayarinin degeridir (yoksa varsayilani).
func (a Ayar) Metin(ad string) string {
	if v, ok := a[ad].(string); ok {
		return v
	}
	if v, ok := Varsayilan()[ad].(string); ok {
		return v
	}
	return ""
}
