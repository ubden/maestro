package komut

import (
	"encoding/json"
	"fmt"
	"io"
	"strconv"
	"strings"
	"time"

	"github.com/ubden/maestro/protokol"
)

// android.go: `maestro-ajan bilgi`, televizyon uygulamasinin
// (Asama 11) bilgi.android blogunu okunakli satirlarla yazar. Sayfa ve tani
// ham JSON'dur (bicim uygulamanindir: TV sayfasinin durumBildir'i ve
// assets/tani/tani.js); bilinen alanlar okunur, bilinmeyen alan atlanir,
// bozuk JSON "okunamadı" der. Ham hali `bilgi --json` ile okunur.

type tvWebGL struct {
	Var     bool   `json:"var"`
	Surum   any    `json:"surum"`
	Cizici  string `json:"cizici"`
	Yazilim bool   `json:"yazilim"`
	Hata    string `json:"hata"`
}

type tvSayfaDurumu struct {
	Kip   string          `json:"kip"`
	WebGL json.RawMessage `json:"webgl"`
	Kare  *float64        `json:"kare"`
	Ses   string          `json:"ses"`
	WS    *bool           `json:"ws"`
	Ekran []float64       `json:"ekran"`
	Zaman string          `json:"zaman"`
}

type tvKareOlcumu struct {
	FPS     *float64 `json:"fps"`
	EnUzun  *float64 `json:"en_uzun_ms"`
	Atlandi string   `json:"atlandi"`
	Hata    string   `json:"hata"`
}

type tvBaglantiOlcumu struct {
	OK        *bool    `json:"ok"`
	MS        *float64 `json:"ms"`
	Hata      string   `json:"hata"`
	BiletHata string   `json:"bilet_hata"`
}

type tvTaniSonucu struct {
	Zaman    string `json:"zaman"`
	Kirpildi bool   `json:"kirpildi"`
	Chrome   string `json:"chrome"`
	Ekran    *struct {
		CSS      []float64 `json:"css"`
		Oran     float64   `json:"oran"`
		Cekirdek *float64  `json:"cekirdek"`
	} `json:"ekran"`
	WebGL json.RawMessage `json:"webgl"`
	Ses   *struct {
		IlkDurum  string   `json:"ilkDurum"`
		Durum     string   `json:"durum"`
		Ornekleme *float64 `json:"ornekleme"`
		Gecikme   *float64 `json:"gecikme"`
		MP3       string   `json:"mp3"`
		Ilerledi  *bool    `json:"ilerledi"`
		Hata      string   `json:"hata"`
	} `json:"ses"`
	WSYerel *tvBaglantiOlcumu `json:"ws_yerel"`
	WSPanel *tvBaglantiOlcumu `json:"ws_panel"`
	HTTP    *struct {
		Durum *float64 `json:"durum"`
		MS    *float64 `json:"ms"`
		Hata  string   `json:"hata"`
	} `json:"http"`
	Tuval  *tvKareOlcumu `json:"tuval"`
	Three  *tvKareOlcumu `json:"three"`
	Merkez *struct {
		Durum     string `json:"durum"`
		IzinMasa  *bool  `json:"izin_masa"`
		BiletHata string `json:"bilet_hata"`
	} `json:"merkez"`
}

// tvSayi, sayiyi Turkce yazar: tam sayi oldugu gibi, kesirli tek basamak virgulle.
func tvSayi(v float64) string {
	if v == float64(int64(v)) {
		return strconv.FormatInt(int64(v), 10)
	}
	return strings.Replace(strconv.FormatFloat(v, 'f', 1, 64), ".", ",", 1)
}

func tvZaman(s string) string {
	if t, err := time.Parse(time.RFC3339Nano, s); err == nil {
		return t.Local().Format("2006-01-02 15:04:05")
	}
	return s
}

func evetHayir(v *bool, evet, hayir string) string {
	if v == nil {
		return ""
	}
	if *v {
		return evet
	}
	return hayir
}

// tvParcalar, bos olmayanlari " · " ile birlestirir.
func tvParcalar(p ...string) string {
	l := p[:0]
	for _, x := range p {
		if strings.TrimSpace(x) != "" {
			l = append(l, x)
		}
	}
	return strings.Join(l, " · ")
}

// tvWebGLMetni, sayfanin ya da taninin webgl alani (nesne; eski sayfada bool).
func tvWebGLMetni(ham json.RawMessage) string {
	if len(ham) == 0 {
		return ""
	}
	var b bool
	if json.Unmarshal(ham, &b) == nil {
		return map[bool]string{true: "WebGL var", false: "WebGL YOK (çekirdek 2B)"}[b]
	}
	var g tvWebGL
	if json.Unmarshal(ham, &g) != nil {
		return "WebGL okunamadı"
	}
	if !g.Var {
		s := "WebGL YOK (çekirdek 2B)"
		if g.Hata != "" {
			s += ": " + g.Hata
		}
		return s
	}
	s := "WebGL var"
	switch v := g.Surum.(type) {
	case float64:
		if v > 0 {
			s = "WebGL " + tvSayi(v)
		}
	case string:
		if v != "" {
			s = v
		}
	}
	if g.Cizici != "" {
		s += " (" + g.Cizici + ")"
	}
	if g.Yazilim {
		s += ", yazılımla çiziliyor"
	}
	return s
}

func tvKareMetni(ad string, k *tvKareOlcumu) string {
	switch {
	case k == nil:
		return ""
	case k.Hata != "":
		return ad + " hata: " + k.Hata
	case k.Atlandi != "":
		return ad + " atlandı (" + k.Atlandi + ")"
	case k.FPS == nil:
		return ""
	}
	s := ad + " " + tvSayi(*k.FPS) + " kare/sn"
	if k.EnUzun != nil {
		s += " (en uzun kare " + tvSayi(*k.EnUzun) + " ms)"
	}
	return s
}

func tvBaglantiMetni(ad string, b *tvBaglantiOlcumu) string {
	switch {
	case b == nil:
		return ""
	case b.OK != nil && *b.OK && b.MS != nil:
		return ad + " " + tvSayi(*b.MS) + " ms"
	}
	s := ad + " YOK"
	if b.Hata != "" {
		s += " (" + b.Hata + ")"
	}
	if b.BiletHata != "" {
		s += ", bilet: " + b.BiletHata
	}
	return s
}

// androidYaz, Android ucunun (televizyon uygulamasi) tani blogunu yazar.
func androidYaz(w io.Writer, a protokol.AjanOzeti) {
	an := a.Bilgi.Android
	if an == nil {
		if a.Bilgi.OS == protokol.OSAndroid {
			fmt.Fprintln(w, "  Televizyon uygulaması: ayrıntı yok (merkez bu protokolle derlenmemiş olabilir)")
		}
		return
	}
	kod, imza := "", ""
	if an.SurumKodu > 0 {
		kod = "kod " + strconv.Itoa(an.SurumKodu)
	}
	if an.Derleme != "" || an.Imza != "" {
		imza = map[string]string{"yayin": "yayın imzası", "deneme": "deneme imzası (yayın için değil)"}[an.Derleme]
		if imza == "" {
			imza = an.Derleme
		}
		if len(an.Imza) >= 8 {
			imza = strings.TrimSpace(imza + " …" + an.Imza[len(an.Imza)-8:])
		}
	}
	fmt.Fprintf(w, "  Televizyon uygulaması: %s\n", tvParcalar(strings.TrimSpace(an.Uygulama+" ("+an.Paket+")"), kod, imza, "sürümü ayrı güncellenir (maestro-ajan tv kur)"))
	android := ""
	if an.Android != "" || an.SDK > 0 {
		android = strings.TrimSpace("Android " + an.Android)
		if an.SDK > 0 {
			android += " (SDK " + strconv.Itoa(an.SDK) + ")"
		}
	}
	yapi, abi := "", ""
	if an.Yapi != "" {
		yapi = "yapı " + an.Yapi
	}
	if len(an.ABI) > 0 {
		abi = "ABI " + strings.Join(an.ABI, ", ")
	}
	if s := tvParcalar(strings.TrimSpace(an.Uretici+" "+an.Model), android, yapi, abi); s != "" {
		fmt.Fprintf(w, "    Cihaz: %s\n", s)
	}
	if e := an.Ekran; e != nil && e.Genislik > 0 {
		s := fmt.Sprintf("%d×%d", e.Genislik, e.Yukseklik)
		if e.Yogunluk > 0 {
			s += fmt.Sprintf(", %d dpi", e.Yogunluk)
		}
		if e.Olcek > 0 {
			s += ", ölçek " + tvSayi(e.Olcek)
		}
		if e.Yenileme > 0 {
			s += ", " + tvSayi(e.Yenileme) + " Hz"
		}
		fmt.Fprintf(w, "    Ekran: %s\n", s)
	}
	if v := an.WebView; v != nil && (v.Paket != "" || v.Surum != "") {
		fmt.Fprintf(w, "    WebView: %s\n", strings.TrimSpace(v.Paket+" "+v.Surum))
	}
	if an.Keystore != "" {
		ks := map[string]string{"donanim": "donanım", "yazilim": "yazılım (donanım anahtarı yok)", "bilinmiyor": "bilinmiyor"}[an.Keystore]
		if ks == "" {
			ks = an.Keystore
		}
		fmt.Fprintf(w, "    Keystore: %s\n", ks)
	}
	if s := tvParcalar(evetHayir(an.EkranAcik, "ekran açık", "ekran KAPALI"), evetHayir(an.OnPlanda, "Maestro sayfası önde", "Maestro sayfası arka planda"),
		evetHayir(an.ArkaPlanSes, "arka plan sesi bağlı", "arka plan sesi bağlı değil")); s != "" {
		fmt.Fprintf(w, "    Durum: %s\n", s)
	}
	if len(an.Sayfa) > 0 {
		var s tvSayfaDurumu
		if json.Unmarshal(an.Sayfa, &s) != nil {
			fmt.Fprintln(w, "    Sayfa: okunamadı (bilgi --json ile ham hali)")
		} else {
			kare, kip, ses, ekran := "", "", "", ""
			if s.Kare != nil {
				kare = tvSayi(*s.Kare) + " kare/sn"
			}
			if s.Kip != "" {
				kip = "çekirdek " + s.Kip
			}
			if s.Ses != "" {
				ses = "ses bağlamı " + s.Ses
			}
			if len(s.Ekran) >= 2 {
				ekran = tvSayi(s.Ekran[0]) + "×" + tvSayi(s.Ekran[1])
				if len(s.Ekran) >= 3 {
					ekran += " @" + tvSayi(s.Ekran[2])
				}
			}
			bas := "    Sayfa"
			if s.Zaman != "" {
				bas += " (" + tvZaman(s.Zaman) + ")"
			}
			fmt.Fprintf(w, "%s: %s\n", bas, tvParcalar(kip, tvWebGLMetni(s.WebGL), kare, ses, evetHayir(s.WS, "panele bağlı", "panele bağlı DEĞİL"), ekran))
		}
	}
	if len(an.Tani) > 0 {
		taniYaz(w, an.Tani)
	}
	if len(an.Yoklama) > 0 {
		yoklamaYaz(w, an.Yoklama)
	}
}

// --- aygit yoklamasi (uygulama 0.1.2): televizyona takili
// mikrofon/kamera/USB aygitlari ve Tani ekraninda elle baslatilan denemeler.
// Bicim uygulamanindir (tv/.../yoklama/AygitYoklamasi.kt, Denemeler.kt,
// assets/tani/tani.js); bilinmeyen alan atlanir.

type tvSesGirisi struct {
	Tur      string `json:"tur"`
	Ad       string `json:"ad"`
	USB      bool   `json:"usb"`
	Hizlar   []int  `json:"hizlar"`
	Kanallar []int  `json:"kanallar"`
	Hata     string `json:"hata"`
}

type tvKamera struct {
	Kimlik  string `json:"kimlik"`
	Yon     string `json:"yon"`
	EnBuyuk string `json:"en_buyuk"`
	Duzey   string `json:"duzey"`
	FPS     int    `json:"fps_en_cok"`
	Hata    string `json:"hata"`
}

type tvUSB struct {
	VID      string   `json:"vid"`
	PID      string   `json:"pid"`
	Uretici  string   `json:"uretici"`
	Urun     string   `json:"urun"`
	Siniflar []string `json:"siniflar"`
	Hata     string   `json:"hata"`
}

type tvDeneme struct {
	Zaman      string          `json:"zaman"`
	Sonuc      string          `json:"sonuc"`
	Hata       string          `json:"hata"`
	Not        string          `json:"not"`
	TepeDbfs   *float64        `json:"tepe_dbfs"`
	OrtDbfs    *float64        `json:"ortalama_dbfs"`
	Hiz        int             `json:"hiz"`
	Aygit      json.RawMessage `json:"aygit"`
	AygitAdi   string          `json:"aygit_adi"`
	IzinSonra  string          `json:"izin_sonra"`
	Cozunurluk string          `json:"cozunurluk"`
	EnBuyuk    string          `json:"en_buyuk"`
	Parlaklik  *float64        `json:"parlaklik_yuzde"`
	Yon        string          `json:"yon"`
	ADB        string          `json:"adb"`
	Ayarlar    *struct {
		YankiGiderme *bool `json:"yanki_giderme"`
	} `json:"ayarlar"`
}

type tvYoklama struct {
	Zaman        string            `json:"zaman"`
	Neden        string            `json:"neden"`
	Hata         string            `json:"hata"`
	Kirpildi     bool              `json:"kirpildi"`
	Ozellikler   map[string]bool   `json:"ozellikler"`
	SesGirisleri []tvSesGirisi     `json:"ses_girisleri"`
	Kameralar    []tvKamera        `json:"kameralar"`
	KameraHata   string            `json:"kamera_hata"`
	USB          []tvUSB           `json:"usb"`
	Izinler      map[string]string `json:"izinler"`
	Mikrofon     *tvDeneme         `json:"mikrofon_denemesi"`
	Kamera       *tvDeneme         `json:"kamera_denemesi"`
	WebView      *struct {
		Aygitlar *struct {
			Yok          bool     `json:"yok"`
			SesGiris     *int     `json:"ses_giris"`
			VideoGiris   *int     `json:"video_giris"`
			SesCikis     *int     `json:"ses_cikis"`
			Adlar        []string `json:"adlar"`
			GetUserMedia *bool    `json:"getUserMedia"`
			Hata         string   `json:"hata"`
		} `json:"aygitlar"`
		Mikrofon *tvDeneme `json:"mikrofon"`
	} `json:"webview"`
}

var tvYoklamaNedeni = map[string]string{"acilis": "açılış", "zamanlayici": "düzenli", "istek": "istek", "tani": "tanı ekranı",
	"deneme": "deneme", "aygit_degisti": "ses aygıtı değişti", "usb_degisti": "USB değişti", "kamera_degisti": "kamera değişti",
	"on_plan": "uygulama açıldı"}

func tvDbfs(v *float64) string {
	if v == nil {
		return "–"
	}
	return tvSayi(*v) + " dBFS"
}

func sesGirisiMetni(g tvSesGirisi) string {
	if g.Hata != "" {
		return "okunamadı (" + g.Hata + ")"
	}
	ic := g.Tur
	if g.USB && !strings.Contains(strings.ToLower(ic), "usb") {
		ic += ", USB"
	}
	if n := len(g.Hizlar); n > 0 {
		en, eb := g.Hizlar[0], g.Hizlar[0]
		for _, h := range g.Hizlar {
			en, eb = min(en, h), max(eb, h)
		}
		if en == eb {
			ic += "; " + strconv.Itoa(en) + " Hz"
		} else {
			ic += "; " + strconv.Itoa(en) + "-" + strconv.Itoa(eb) + " Hz"
		}
	}
	if len(g.Kanallar) > 0 {
		k := make([]string, len(g.Kanallar))
		for i, x := range g.Kanallar {
			k[i] = strconv.Itoa(x)
		}
		ic += "; " + strings.Join(k, "/") + " kanal"
	}
	ad := g.Ad
	if ad == "" {
		ad = g.Tur
	}
	return ad + " (" + ic + ")"
}

// tvAygitAdi, denemenin aygit alani: uygulamada nesne {tur, ad, usb}, WebView'da metin (aygit_adi).
func tvAygitAdi(d *tvDeneme) string {
	if d.AygitAdi != "" {
		return d.AygitAdi
	}
	var a struct {
		Tur string `json:"tur"`
		Ad  string `json:"ad"`
		USB bool   `json:"usb"`
	}
	if len(d.Aygit) == 0 || json.Unmarshal(d.Aygit, &a) != nil {
		var s string
		if json.Unmarshal(d.Aygit, &s) == nil {
			return s
		}
		return ""
	}
	ad := a.Ad
	if ad == "" {
		ad = a.Tur
	}
	if a.USB {
		ad += " (USB)"
	}
	return ad
}

// tvDenemeMetni, mikrofon ya da kamera denemesinin tek satiri.
func tvDenemeMetni(d *tvDeneme, kamera bool) string {
	if d == nil {
		return "yapılmadı (Tanı ekranında düğmeyle)"
	}
	zaman := ""
	if d.Zaman != "" {
		zaman = "(" + tvZaman(d.Zaman) + ")"
	}
	geri := ""
	if d.IzinSonra == "geri_alindi" {
		geri = "izin kayıttan sonra GERİ ALINDI"
	}
	switch d.Sonuc {
	case "tamam":
		if kamera {
			p := ""
			if d.Parlaklik != nil {
				p = "parlaklık %" + tvSayi(*d.Parlaklik)
			}
			eb := ""
			if d.EnBuyuk != "" {
				eb = "en çok " + d.EnBuyuk
			}
			return tvParcalar("ÇALIŞTI", d.Cozunurluk, p, eb, d.Yon, zaman)
		}
		hiz, yanki := "", ""
		if d.Hiz > 0 {
			hiz = strconv.Itoa(d.Hiz) + " Hz"
		}
		if d.Ayarlar != nil && d.Ayarlar.YankiGiderme != nil {
			yanki = evetHayir(d.Ayarlar.YankiGiderme, "yankı giderme açık", "yankı giderme kapalı")
		}
		return tvParcalar("ÇALIŞTI", "tepe "+tvDbfs(d.TepeDbfs), "ortalama "+tvDbfs(d.OrtDbfs), tvAygitAdi(d), hiz, yanki, geri, zaman)
	case "sessiz":
		return tvParcalar("kayıt SESSİZ (bütün örnekler sıfır; sistem mikrofonu susturuyor olabilir)", tvAygitAdi(d), geri, zaman)
	case "izin_yok":
		h := d.Hata
		if h == "" {
			h = "izin yok"
		}
		elle := ""
		if d.ADB != "" {
			elle = "elle: " + d.ADB
		}
		return tvParcalar("İZİN YOK: "+h, geri, elle, zaman)
	}
	s := d.Sonuc
	if s == "" {
		s = "olmadı"
	}
	if d.Hata != "" {
		s += ": " + d.Hata
	}
	return tvParcalar(s, d.Not, geri, zaman)
}

func yoklamaYaz(w io.Writer, ham json.RawMessage) {
	var y tvYoklama
	if json.Unmarshal(ham, &y) != nil {
		fmt.Fprintln(w, "    Aygıt yoklaması: okunamadı (bilgi --json ile ham hali)")
		return
	}
	bas := "    Aygıt yoklaması"
	parca := []string{}
	if y.Zaman != "" {
		parca = append(parca, tvZaman(y.Zaman))
	}
	if neden := tvYoklamaNedeni[y.Neden]; neden != "" {
		parca = append(parca, neden)
	} else if y.Neden != "" {
		parca = append(parca, y.Neden)
	}
	if len(parca) > 0 {
		bas += " (" + strings.Join(parca, ", ") + ")"
	}
	if y.Kirpildi {
		bas += ", kırpılmış"
	}
	fmt.Fprintln(w, bas+":")
	satir := func(ad, s string) {
		if s != "" {
			fmt.Fprintf(w, "      %s: %s\n", ad, s)
		}
	}
	if y.Hata != "" {
		satir("Hata", y.Hata)
	}
	if len(y.Ozellikler) > 0 {
		oz := []string{}
		for _, k := range [][2]string{{"mikrofon", "mikrofon"}, {"kamera", "kamera"}, {"kamera_harici", "harici kamera"}, {"usb_host", "USB host"}} {
			if v, ok := y.Ozellikler[k[0]]; ok {
				oz = append(oz, k[1]+map[bool]string{true: " var", false: " YOK"}[v])
			}
		}
		satir("Sistem özellikleri", strings.Join(oz, " · "))
	}
	if y.SesGirisleri != nil {
		l := []string{}
		for _, g := range y.SesGirisleri {
			l = append(l, sesGirisiMetni(g))
		}
		if len(l) == 0 {
			l = append(l, "yok")
		}
		satir("Ses girişleri", strings.Join(l, " · "))
	}
	if y.Kameralar != nil || y.KameraHata != "" {
		l := []string{}
		for _, k := range y.Kameralar {
			fps, duzey := "", ""
			if k.FPS > 0 {
				fps = strconv.Itoa(k.FPS) + " kare/sn"
			}
			if k.Duzey != "" {
				duzey = "düzey " + k.Duzey
			}
			l = append(l, strings.Join(strings.Fields(strings.Join([]string{k.Kimlik + ":", k.Yon, k.EnBuyuk, duzey, fps, k.Hata}, " ")), " "))
		}
		s := strings.Join(l, " · ")
		if len(l) == 0 {
			s = "yok (Android kamera görmüyor: Camera2 listesi boş)"
		}
		if y.KameraHata != "" {
			s = tvParcalar(s, "hata: "+y.KameraHata)
		}
		satir("Kameralar", s)
	}
	if y.USB != nil {
		l := []string{}
		for _, u := range y.USB {
			if u.Hata != "" {
				l = append(l, "okunamadı ("+u.Hata+")")
				continue
			}
			s := strings.TrimSpace(u.Uretici + " " + u.Urun)
			s = strings.TrimSpace(s + " " + u.VID + ":" + u.PID)
			if len(u.Siniflar) > 0 {
				s += " [" + strings.Join(u.Siniflar, ", ") + "]"
			}
			l = append(l, s)
		}
		if len(l) == 0 {
			l = append(l, "takılı aygıt yok")
		}
		satir("USB", strings.Join(l, " · "))
	}
	if len(y.Izinler) > 0 {
		satir("İzinler", tvParcalar(tvIzin("mikrofon", y.Izinler["mikrofon"]), tvIzin("kamera", y.Izinler["kamera"])))
	}
	satir("Mikrofon denemesi", tvDenemeMetni(y.Mikrofon, false))
	satir("Kamera denemesi", tvDenemeMetni(y.Kamera, true))
	if wv := y.WebView; wv != nil {
		ay := ""
		if a := wv.Aygitlar; a != nil {
			switch {
			case a.Yok:
				ay = "navigator.mediaDevices YOK"
			case a.Hata != "":
				ay = "aygıt listesi okunamadı: " + a.Hata
			default:
				say := func(p *int) string {
					if p == nil {
						return "?"
					}
					return strconv.Itoa(*p)
				}
				ay = say(a.SesGiris) + " mikrofon, " + say(a.VideoGiris) + " kamera, " + say(a.SesCikis) + " ses çıkışı"
				if a.GetUserMedia != nil && !*a.GetUserMedia {
					ay += ", getUserMedia YOK"
				}
			}
		}
		mik := ""
		if wv.Mikrofon != nil {
			mik = "getUserMedia: " + tvDenemeMetni(wv.Mikrofon, false)
		}
		satir("WebView", tvParcalar(ay, mik))
	}
}

func tvIzin(ad, v string) string {
	switch v {
	case "":
		return ""
	case "verildi":
		return ad + " izni verildi"
	case "verilmedi":
		return ad + " izni yok"
	}
	return ad + " izni " + v
}

func taniYaz(w io.Writer, ham json.RawMessage) {
	var t tvTaniSonucu
	if json.Unmarshal(ham, &t) != nil {
		fmt.Fprintln(w, "    Tanı: okunamadı (bilgi --json ile ham hali)")
		return
	}
	bas := "    Tanı"
	if t.Zaman != "" {
		bas += " (" + tvZaman(t.Zaman) + ")"
	}
	if t.Kirpildi {
		bas += ", kırpılmış özet"
	}
	fmt.Fprintln(w, bas+":")
	satir := func(ad, s string) {
		if s != "" {
			fmt.Fprintf(w, "      %s: %s\n", ad, s)
		}
	}
	sayfa := ""
	if e := t.Ekran; e != nil && len(e.CSS) >= 2 {
		sayfa = "sayfa " + tvSayi(e.CSS[0]) + "×" + tvSayi(e.CSS[1])
		if e.Oran > 0 {
			sayfa += " @" + tvSayi(e.Oran)
		}
		if e.Cekirdek != nil {
			sayfa += ", " + tvSayi(*e.Cekirdek) + " çekirdek"
		}
	}
	if t.Chrome != "" || sayfa != "" {
		ch := ""
		if t.Chrome != "" {
			ch = "Chromium " + t.Chrome
		}
		satir("Tarayıcı", tvParcalar(ch, sayfa))
	}
	satir("Grafik", tvWebGLMetni(t.WebGL))
	if s := t.Ses; s != nil {
		if s.Hata != "" {
			satir("Web Audio", "HATA: "+s.Hata)
		} else {
			durum := s.Durum
			if s.IlkDurum != "" && s.IlkDurum != s.Durum {
				durum = s.IlkDurum + " → " + s.Durum
			}
			orn, gec, mp3, den := "", "", "", ""
			if s.Ornekleme != nil {
				orn = tvSayi(*s.Ornekleme) + " Hz"
			}
			if s.Gecikme != nil {
				gec = "gecikme " + tvSayi(*s.Gecikme) + " ms"
			}
			if s.MP3 != "" {
				mp3 = "MP3 " + s.MP3
			}
			den = evetHayir(s.Ilerledi, "deneme sesi çaldı", "deneme sesi İLERLEMEDİ")
			satir("Web Audio", tvParcalar(durum, orn, gec, mp3, den))
		}
	}
	satir("Kare hızı", tvParcalar(tvKareMetni("2B", t.Tuval), tvKareMetni("three.js", t.Three)))
	satir("WebSocket", tvParcalar(tvBaglantiMetni("yerel", t.WSYerel), tvBaglantiMetni("panel", t.WSPanel)))
	if h := t.HTTP; h != nil {
		switch {
		case h.Hata != "":
			satir("HTTP tüneli", "HATA: "+h.Hata)
		case h.Durum != nil:
			s := tvSayi(*h.Durum)
			if h.MS != nil {
				s += " (" + tvSayi(*h.MS) + " ms)"
			}
			satir("HTTP tüneli", s)
		}
	}
	if m := t.Merkez; m != nil {
		bilet := ""
		if m.BiletHata != "" {
			bilet = "bilet: " + m.BiletHata
		}
		satir("Merkez", tvParcalar(m.Durum, evetHayir(m.IzinMasa, "masa izni açık", "masa izni KAPALI"), bilet))
	}
}
