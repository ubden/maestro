package protokol

import (
	"encoding/json"
	"slices"
	"strings"
	"testing"
)

func TestGerekenYetenek(t *testing.T) {
	bek := map[string]string{
		TurEkranGoruntusu: YetenekEkran, TurPencereler: YetenekPencere, TurPencere: YetenekPencere,
		TurFare: YetenekGirdi, TurKlavye: YetenekGirdi, TurKisayol: YetenekKisayol,
		TurKabuk: "", TurKilitle: "", TurDosyaYukle: "", "bilinmeyen": "",
	}
	for tur, y := range bek {
		if g := GerekenYetenek(tur); g != y {
			t.Errorf("%s: %q, beklenen %q", tur, g, y)
		}
		if Asama9Turu(tur) != (y != "") {
			t.Errorf("Asama9Turu(%s)", tur)
		}
	}
}

// TestGoruntudenSanala: goruntu pikselinden sanal masaustu pikseline cevirme
// (eksi koken, olcek 1 / 0.5 / 0.333, yuvarlama) belgelenen formulle ayni.
func TestGoruntudenSanala(t *testing.T) {
	durumlar := []struct {
		s          EkranSonuc
		x, y       int
		bekX, bekY int
		aciklama   string
	}{
		{EkranSonuc{Bolge: Dikdortgen{0, 0, 1920, 1080}, Genislik: 1920, Yukseklik: 1080}, 640, 360, 640, 360, "ölçek 1"},
		{EkranSonuc{Bolge: Dikdortgen{0, 0, 1920, 1080}, Genislik: 960, Yukseklik: 540}, 640, 360, 1281, 721, "ölçek 0.5: piksel merkezi"},
		{EkranSonuc{Bolge: Dikdortgen{-1920, -300, 5760, 1380}, Genislik: 2880, Yukseklik: 690}, 0, 0, -1919, -299, "eksi köken, sol üst"},
		{EkranSonuc{Bolge: Dikdortgen{-1920, -300, 5760, 1380}, Genislik: 2880, Yukseklik: 690}, 2879, 689, 3839, 1079, "eksi köken, sağ alt"},
		{EkranSonuc{Bolge: Dikdortgen{2560, 0, 3840, 2160}, Genislik: 1280, Yukseklik: 720}, 100, 50, 2560 + 301, 151, "ölçek 1/3"},
	}
	for _, d := range durumlar {
		n := d.s.GoruntudenSanala(d.x, d.y)
		if n.X != d.bekX || n.Y != d.bekY {
			t.Errorf("%s: (%d,%d) → %v, beklenen (%d,%d)", d.aciklama, d.x, d.y, n, d.bekX, d.bekY)
		}
		if !d.s.Bolge.Icinde(n.X, n.Y) {
			t.Errorf("%s: %v bölgenin dışında", d.aciklama, n)
		}
	}
	// Her goruntu pikseli bolgeye duser ve tek yonlu artar.
	s := EkranSonuc{Bolge: Dikdortgen{-1280, -100, 1280, 1024}, Genislik: 853, Yukseklik: 683}
	onceki := -1 << 30
	for x := 0; x < s.Genislik; x++ {
		n := s.GoruntudenSanala(x, 0)
		if !s.Bolge.Icinde(n.X, s.Bolge.Ust) || n.X <= onceki {
			t.Fatalf("x=%d → %d (önceki %d)", x, n.X, onceki)
		}
		onceki = n.X
	}
}

func TestDikdortgenKesisim(t *testing.T) {
	a := Dikdortgen{-1920, 0, 3840, 1080}
	if k := a.Kesisim(Dikdortgen{-100, -50, 200, 100}); k != (Dikdortgen{-100, 0, 200, 50}) {
		t.Errorf("kesişim %v", k)
	}
	if k := a.Kesisim(Dikdortgen{5000, 0, 10, 10}); !k.Bos() {
		t.Errorf("ayrık kesişim boş olmalı: %v", k)
	}
	if !a.Icinde(-1920, 0) || a.Icinde(1920, 0) || a.Icinde(0, 1080) {
		t.Error("Icinde kenarları")
	}
}

// TestKullanimOzetiMetinIcermez: yazilan metin ve pano icerigi ozete hicbir
// bicimde girmez; yalniz uzunluk ve gizli isareti.
func TestKullanimOzetiMetinIcermez(t *testing.T) {
	gizli := "Parola-ŞğİıÇö-123 😀"
	ham, _ := json.Marshal(KlavyeArg{Islem: KlavyeYaz, Metin: gizli})
	o, g := KullanimOzeti(TurKlavye, ham)
	if !g || strings.Contains(o, "Parola") || strings.Contains(o, "😀") || !strings.Contains(o, "19 karakter") {
		t.Fatalf("klavye yaz özeti: %q gizli=%v", o, g)
	}
	ham, _ = json.Marshal(KisayolArg{Ad: KisayolPanoYaz, Metin: gizli})
	o, g = KullanimOzeti(TurKisayol, ham)
	if !g || strings.Contains(o, "Parola") {
		t.Fatalf("pano_yaz özeti: %q", o)
	}
	ham, _ = json.Marshal(KlavyeArg{Islem: KlavyeTus, Tuslar: []string{"ctrl", "shift", "esc"}})
	if o, g := KullanimOzeti(TurKlavye, ham); g || o != "tuş: ctrl+shift+esc" {
		t.Fatalf("tuş özeti: %q %v", o, g)
	}
	x, y := 812, -40
	ham, _ = json.Marshal(FareArg{Islem: FareTikla, X: &x, Y: &y, Dugme: "sag"})
	if o, _ := KullanimOzeti(TurFare, ham); o != "tikla sag (812,-40)" {
		t.Fatalf("fare özeti: %q", o)
	}
	ham, _ = json.Marshal(EkranArg{Alan: AlanMonitor, Monitor: 2, Olcek: 0.5, Bicim: BicimJPEG})
	if o, _ := KullanimOzeti(TurEkranGoruntusu, ham); o != "monitör 2, ölçek 0.50, jpeg" {
		t.Fatalf("ekran özeti: %q", o)
	}
	if o, _ := KullanimOzeti(TurEkranGoruntusu, nil); o != "bütün ekran" {
		t.Fatalf("boş ekran argümanı: %q", o)
	}
	if o, _ := KullanimOzeti(TurFare, json.RawMessage(`{bozuk`)); o != "(bozuk argüman)" {
		t.Fatalf("bozuk: %q", o)
	}
}

func TestGizliAlanlariKaldir(t *testing.T) {
	ham, _ := json.Marshal(EkranSonuc{Genislik: 10, Veri: "QUJD", SatirIci: true, Sha256: "ab"})
	yeni, degisti := GizliAlanlariKaldir(TurEkranGoruntusu, ham)
	var s EkranSonuc
	if !degisti || json.Unmarshal(yeni, &s) != nil || s.Veri != "" || !s.VeriKaldirildi || s.Genislik != 10 || s.Sha256 != "ab" {
		t.Fatalf("ekran: %s %v", yeni, degisti)
	}
	pano := "gizli pano"
	ham, _ = json.Marshal(KisayolSonuc{Ad: KisayolPanoOku, Pano: &pano, Uzunluk: 10})
	yeni, degisti = GizliAlanlariKaldir(TurKisayol, ham)
	if !degisti || strings.Contains(string(yeni), "gizli pano") || !strings.Contains(string(yeni), `"pano_gizli":true`) {
		t.Fatalf("pano: %s", yeni)
	}
	ham = json.RawMessage(`{"ad":"ses_ac","ses":{"seviye":40,"sessiz":false}}`)
	if yeni, degisti := GizliAlanlariKaldir(TurKisayol, ham); degisti || string(yeni) != string(ham) {
		t.Fatalf("değişmemeli: %s", yeni)
	}
	if _, degisti := GizliAlanlariKaldir(TurKabuk, json.RawMessage(`{"veri":"x"}`)); degisti {
		t.Fatal("başka tür değişmemeli")
	}
}

// TestEskiMerkezYeniAlanlariAtar: eski merkezin bilmedigi alanlar (kaynak)
// cozulurken sorun cikarmaz; eski istek bicimi yeni yapiyla cozulur.
func TestGorevIstegiKaynakEkleme(t *testing.T) {
	var eski struct {
		Ajan string          `json:"ajan"`
		Tur  string          `json:"tur"`
		Arg  json.RawMessage `json:"arg"`
	}
	ham, _ := json.Marshal(GorevIstegi{Ajan: "Ana PC", Tur: TurKisayol, Arg: json.RawMessage(`{"ad":"ses_ac"}`), Kaynak: "konsol:x@y"})
	if err := json.Unmarshal(ham, &eski); err != nil || eski.Tur != TurKisayol {
		t.Fatalf("eski biçim: %v %+v", err, eski)
	}
	var yeni GorevIstegi
	if err := json.Unmarshal([]byte(`{"ajan":"a","tur":"kabuk","arg":{"komut":"x"}}`), &yeni); err != nil || yeni.Kaynak != "" {
		t.Fatalf("kaynaksız: %v", err)
	}
}

// 0.7.11: adres_ac yalniz http/https adres acar.
func TestAdresDenetle(t *testing.T) {
	for _, s := range []string{"https://www.ornek.com/", "http://192.168.1.1:8080/a?b=c#d", "https://ÖRNEK.com.tr/yol/ş", "HTTPS://X.COM"} {
		if err := AdresDenetle(s); err != nil {
			t.Errorf("%q kabul edilmeli: %v", s, err)
		}
	}
	for _, s := range []string{"", "notepad", `C:\Windows\notepad.exe`, `\\sunucu\pay\x.exe`, "file:///C:/x.exe", "javascript:alert(1)",
		"ms-settings:privacy", "mailto:a@b.c", "https:x.com", "https:///yol", "https://kul:parola@x.com/", "https://x.com/ a", "https://x.com/\ta",
		"https://x.com/\"a", "https://x.com/'a", "https://x.com/`id`", "https://x.com/<a>", `https://x.com/\..\`, " https://x.com/",
		"https://x.com/\x00", "https://x.com/" + strings.Repeat("a", EnCokAdres)} {
		if err := AdresDenetle(s); err == nil {
			t.Errorf("%q reddedilmeli", s)
		}
	}
	var var_ bool
	for _, ad := range KisayolAdlari {
		var_ = var_ || ad == KisayolAdresAc
	}
	if !var_ {
		t.Fatal("adres_ac kısayol adlarında olmalı")
	}
	if !slices.Contains(KisayolAdlari, KisayolMasaAc) { // 0.7.22: panel "Ana PC'ye geç" pencereyi uzaktan açar
		t.Fatal("masa_ac kısayol adlarında olmalı")
	}
	ham, _ := json.Marshal(KisayolArg{Ad: KisayolAdresAc, Hedef: "https://www.ornek.com/"})
	if o, gizli := KullanimOzeti(TurKisayol, ham); o != "adres_ac https://www.ornek.com/" || gizli {
		t.Fatalf("özet: %q %v", o, gizli)
	}
}
