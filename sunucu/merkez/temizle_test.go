package merkez

import (
	"bytes"
	"encoding/json"
	"log"
	"reflect"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/ubden/maestro/protokol"
)

func TestMetinTemizle(t *testing.T) {
	for _, d := range []struct {
		ham   string
		enCok int
		bek   string
	}{
		{"Ev PC", 0, "Ev PC"},
		{"Çift  boşluklu yol", 0, "Çift  boşluklu yol"},
		{"a\nb\r\nc\td", 0, "a b  c d"},
		{"\x1b[31mkırmızı\x1b[0m\x07", 0, " [31mkırmızı [0m "},
		{"\u009b31m", 0, " 31m"},
		{"gizli\u202eters\u2066\u200b\ufeff", 0, "gizliters"},
		{"satır\u2028paragraf\u2029son", 0, "satır paragraf son"},
		{"ışık", 2, "ış"},
	} {
		if g := metinTemizle(d.ham, d.enCok); g != d.bek {
			t.Errorf("%q: %q (beklenen %q)", d.ham, g, d.bek)
		}
	}
	if g := adTemizle("  Ev\u200b\n\x1b PC\u202e "); g != "Ev PC" {
		t.Errorf("ad: %q", g)
	}
}

// kotuKalmadi, metinde satir sonu, terminal kodu ya da yon karakteri
// kalmadigini soyler (JSON'da kacisli yazilislari dahil).
func kotuKalmadi(t *testing.T, ne, s string) {
	t.Helper()
	for _, k := range []string{"\x1b", `\u001b`, "\u202e", `\u202e`, `\n`} {
		if strings.Contains(s, k) {
			t.Errorf("%s: %q kaldi: %s", ne, k, s)
		}
	}
}

const kotu = "x\nSAHTE satir\x1b[2J\u202e"

func kotuBilgi() protokol.Bilgi {
	sayfa, _ := json.Marshal(map[string]any{"kip" + kotu: kotu, "liste": []any{kotu, 12345678901234567}, "bos": nil})
	return protokol.Bilgi{OS: "windows", Arch: "amd64", Host: kotu, Kullanici: kotu, Yetenekler: []string{protokol.YetenekIzin, kotu},
		Ag:         []protokol.AgArayuzu{{Ad: kotu, IP: "192.0.2.10", CIDR: "192.0.2.10/24"}},
		Oturumlar:  []protokol.OturumOzeti{{Kullanici: kotu}},
		Guncelleme: &protokol.GuncellemeBilgisi{SonHata: kotu, SonKontrol: time.Date(2026, 12, 1, 0, 0, 0, 0, time.UTC)},
		Android:    &protokol.AndroidBilgisi{Uygulama: kotu, ABI: []string{kotu}, Sayfa: sayfa, Tani: json.RawMessage(`{"a":  "temiz"}`)},
	}
}

func TestMetinleriTemizle(t *testing.T) {
	b := kotuBilgi()
	metinleriTemizle(&b, bilgiMetinEnCok)
	ham, err := json.Marshal(b)
	if err != nil {
		t.Fatal(err)
	}
	kotuKalmadi(t, "bilgi", string(ham))
	if b.OS != "windows" || b.Ag[0].CIDR != "192.0.2.10/24" || !b.Guncelleme.SonKontrol.Equal(time.Date(2026, 12, 1, 0, 0, 0, 0, time.UTC)) {
		t.Fatalf("saglam alanlar degismemeli: %+v", b)
	}
	if !strings.Contains(string(b.Android.Sayfa), "12345678901234567") {
		t.Fatalf("sayi bozulmamali: %s", b.Android.Sayfa)
	}
	if string(b.Android.Tani) != `{"a":  "temiz"}` {
		t.Fatalf("temiz ham JSON oldugu gibi kalmali: %s", b.Android.Tani)
	}
	uzun := protokol.Bilgi{Host: strings.Repeat("a", 5000)}
	metinleriTemizle(&uzun, bilgiMetinEnCok)
	if len(uzun.Host) != bilgiMetinEnCok {
		t.Fatalf("uzunluk siniri: %d", len(uzun.Host))
	}
}

// Kayitli ama ele gecirilmis bir ajan, makine adina, surume, veda nedenine ya
// da hata koduna satir sonu ve terminal kodu koyarak gunluge ve komut
// ciktisina sahte satir yazamaz.
func TestAjanMetniGiristeTemizlenir(t *testing.T) {
	var gunluk bytes.Buffer
	var mu sync.Mutex
	o := yeniKopmaOrtami(t, func(a *Ayar) {
		a.Gunluk = log.New(writerFunc(func(p []byte) (int, error) { mu.Lock(); defer mu.Unlock(); return gunluk.Write(p) }), "", 0)
	})
	a := kaydet(t, o.m, "Ev PC", "")
	c := o.baglanSurum(t, a, kotuBilgi(), "1.0"+kotu)
	liste := func() string { return istekYap(o.m, "GET", "/yerel/ajanlar", nil, o.m.yerelBaslik(), "").Body.String() }
	if s := liste(); !strings.Contains(s, "SAHTE") {
		t.Fatalf("bilgi kayda gecmeli: %s", s)
	}
	kotuKalmadi(t, "merhaba", strings.TrimSpace(liste()))

	yaz(t, c, &protokol.BilgiMesaji{Bilgi: protokol.Bilgi{OS: "windows", Host: "ikinci" + kotu}})
	bekle(t, func() bool { return strings.Contains(liste(), "ikinci") }, "bilgi islenmeli")
	kotuKalmadi(t, "bilgi", strings.TrimSpace(liste()))

	// Gorevin hata kodu.
	w := istekYap(o.m, "POST", "/yerel/gorev", protokol.GorevIstegi{Ajan: a.AjanID, Tur: protokol.TurKabuk, Arg: json.RawMessage(`{"komut":"x"}`)}, o.m.yerelBaslik(), "")
	var gy protokol.GorevYaniti
	if err := json.Unmarshal(w.Body.Bytes(), &gy); err != nil || gy.Gorev == "" {
		t.Fatalf("gorev: %d %s", w.Code, w.Body)
	}
	yaz(t, c, &protokol.Cikti{Gorev: gy.Gorev, Akis: protokol.AkisOut, Veri: "ham\n\x1b[1mçıktı"})
	yaz(t, c, &protokol.Bitti{Gorev: gy.Gorev, Kod: 1, Hata: "olmadi" + kotu})
	if _, ok := o.olayBekle(t, protokol.OlayGorevBitti, 5*time.Second); !ok {
		t.Fatal("gorev bitmedi")
	}
	if g := o.m.gorevBul(gy.Gorev); g == nil || g.hata != "olmadix SAHTE satir [2J" {
		t.Fatalf("hata kodu: %+v", g)
	}

	yaz(t, c, &protokol.Veda{Neden: "gidiyor" + kotu})
	if ol, ok := o.olayBekle(t, protokol.OlayVeda, 5*time.Second); !ok || ol.Neden != "gidiyorx SAHTE satir [2J" {
		t.Fatalf("veda: %+v", ol)
	}
	c.CloseNow()
	bekle(t, func() bool { return o.m.baglantiBul(a.AjanID) == nil }, "baglanti dusmeli")
	mu.Lock()
	defer mu.Unlock()
	for _, satir := range strings.Split(gunluk.String(), "\n") {
		if strings.HasPrefix(satir, "SAHTE") || strings.ContainsAny(satir, "\x1b\u202e") {
			t.Errorf("gunlukte sahte satir ya da terminal kodu: %q", satir)
		}
	}
}

// Kayit istegindeki bilgi de temizlenir.
func TestKayitBilgisiTemizlenir(t *testing.T) {
	m := sinamaMerkezi(t)
	w := istekYap(m, "POST", "/yerel/kod", nil, m.yerelBaslik(), "")
	var ky protokol.KodYaniti
	json.Unmarshal(w.Body.Bytes(), &ky)
	w = istekYap(m, "POST", "/kayit", protokol.KayitIstegi{Kod: ky.Kod, Bilgi: kotuBilgi()}, nil, "")
	var y protokol.KayitYaniti
	if json.Unmarshal(w.Body.Bytes(), &y); w.Code != 200 || y.Ad != "x SAHTE satir [2J" {
		t.Fatalf("%d %s", w.Code, w.Body)
	}
	kotuKalmadi(t, "kayit", strings.TrimSpace(istekYap(m, "GET", "/yerel/ajanlar", nil, m.yerelBaslik(), "").Body.String()))
}

// Televizyon sonucu: cihazin adi, modeli ve seri no'su temizlenir; satir ici
// ekran goruntusu (buyuk base64) kisaltilmaz.
func TestTvSonucuCoz(t *testing.T) {
	veri := strings.Repeat("QUJD", 1<<18)
	ham, _ := json.Marshal(protokol.TvSonuc{Islem: protokol.TvBaglan, Cikti: kotu, Not: kotu,
		Cihaz:      &protokol.TvCihazBilgisi{Seri: "G070A" + kotu, Ad: kotu, Model: kotu, Adres: "192.0.2.20", Port: 5555},
		Bulunanlar: []protokol.TvBulunan{{Adres: "192.0.2.21", Ad: kotu}},
		Ekran:      &protokol.EkranSonuc{Veri: veri}})
	s := tvSonucuCoz(protokol.TvBaglan, ham)
	if s.Ekran == nil || s.Ekran.Veri != veri {
		t.Fatal("ekran goruntusu degismemeli")
	}
	if s.Cihaz.Adres != "192.0.2.20" || s.Cihaz.Seri != "G070Ax SAHTE satir [2J" {
		t.Fatalf("cihaz: %+v", s.Cihaz)
	}
	s.Ekran = nil
	cikti, _ := json.Marshal(s)
	kotuKalmadi(t, "tv", string(cikti))
	if s := tvSonucuCoz(protokol.TvBul, nil); s == nil || s.Islem != protokol.TvBul {
		t.Fatalf("bos sonuc: %+v", s)
	}
}

// Temizlik yalniz tanidigi turlere iner; ajandan gelen yapilara baska turde
// (harita, arayuz) alan eklenirse metinleriTemizle genisletilmelidir.
func TestTemizlikTurleriTam(t *testing.T) {
	gorulen := map[reflect.Type]bool{}
	var gez func(yol string, tur reflect.Type)
	gez = func(yol string, tur reflect.Type) {
		if gorulen[tur] || tur == hamJSONTuru || tur == reflect.TypeFor[time.Time]() {
			return
		}
		gorulen[tur] = true
		switch tur.Kind() {
		case reflect.Map, reflect.Interface:
			t.Errorf("%s: %s temizlenmiyor", yol, tur)
		case reflect.Pointer, reflect.Slice, reflect.Array:
			gez(yol, tur.Elem())
		case reflect.Struct:
			for i := range tur.NumField() {
				gez(yol+"."+tur.Field(i).Name, tur.Field(i).Type)
			}
		}
	}
	gez("Bilgi", reflect.TypeFor[protokol.Bilgi]())
	gez("TvSonuc", reflect.TypeFor[protokol.TvSonuc]())
}
