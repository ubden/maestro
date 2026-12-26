package bildirim

import (
	"bytes"
	"crypto/ed25519"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/ubden/maestro/surum"
	"github.com/ubden/maestro/surum/gelistirmeanahtari"
)

var sinamaZamani = time.Date(2026, 11, 29, 12, 0, 0, 0, time.UTC)

func ozetMetni(s string) string {
	o := sha256.Sum256([]byte(s))
	return hex.EncodeToString(o[:])
}

func anahtarCifti(t *testing.T, ad string) (surum.Anahtar, ed25519.PrivateKey) {
	t.Helper()
	acik, ozel, err := AnahtarUret()
	if err != nil {
		t.Fatal(err)
	}
	return surum.Anahtar{Ad: ad, Acik: acik, Kimlik: surum.AnahtarKimligi(acik)}, ozel
}

func ornekBildirim() *Bildirim {
	return &Bildirim{
		Surum: "0.4.0", Sira: 1000, Gecerlilik: sinamaZamani.Add(90 * 24 * time.Hour),
		Dosyalar: map[string]Dosya{
			"windows/amd64": {Ad: "maestro-ajan-istemci-0.4.0-windows-amd64.exe", Boyut: 10, Sha256: strings.Repeat("a", 64)},
			"linux/arm64":   {Ad: "maestro-ajan-istemci-0.4.0-linux-arm64", Boyut: 11, Sha256: strings.Repeat("b", 64)},
		},
		Notlar: "commit abc",
	}
}

func imzali(t *testing.T, b *Bildirim, ozel ed25519.PrivateKey) ([]byte, []byte) {
	t.Helper()
	ham, err := Kodla(b)
	if err != nil {
		t.Fatal(err)
	}
	imza, err := Imzala(ozel, ham)
	if err != nil {
		t.Fatal(err)
	}
	return ham, imza
}

func TestDogrulaIyiImza(t *testing.T) {
	birincil, ozel := anahtarCifti(t, "birincil")
	yedek, ozelY := anahtarCifti(t, "yedek")
	ham, imza := imzali(t, ornekBildirim(), ozel)
	b, a, err := Dogrula(ham, imza, []surum.Anahtar{yedek, birincil})
	if err != nil || a.Ad != "birincil" || b.Surum != "0.4.0" || b.Sira != 1000 || b.Dosyalar["linux/arm64"].Boyut != 11 {
		t.Fatalf("dogrulama: %v %#v %#v", err, a, b)
	}
	// Yedek anahtarla imzalanan da kabul edilir.
	ham2, imza2 := imzali(t, ornekBildirim(), ozelY)
	if _, a, err := Dogrula(ham2, imza2, []surum.Anahtar{birincil, yedek}); err != nil || a.Ad != "yedek" {
		t.Fatalf("yedek: %v %#v", err, a)
	}
}

func TestDogrulaYanlisAnahtar(t *testing.T) {
	birincil, _ := anahtarCifti(t, "birincil")
	_, yabanci := anahtarCifti(t, "yabanci")
	ham, imza := imzali(t, ornekBildirim(), yabanci)
	if _, _, err := Dogrula(ham, imza, []surum.Anahtar{birincil}); !errors.Is(err, ErrAnahtarTaninmiyor) {
		t.Fatalf("yabanci anahtar reddedilmeli: %v", err)
	}
	// Imza dosyasindaki kimligi guvenilen anahtarinkiyle degistirmek de ise yaramaz.
	var d ImzaDosyasi
	_ = json.Unmarshal(imza, &d)
	d.Anahtar = birincil.Kimlik
	sahte, _ := json.Marshal(d)
	if _, _, err := Dogrula(ham, sahte, []surum.Anahtar{birincil}); !errors.Is(err, ErrImzaGecersiz) {
		t.Fatalf("kimligi degistirilmis imza reddedilmeli: %v", err)
	}
	if _, _, err := Dogrula(ham, imza, nil); !errors.Is(err, ErrAnahtarTaninmiyor) {
		t.Fatalf("anahtarsiz dogrulama reddedilmeli: %v", err)
	}
}

func TestDogrulaDegistirilmisBildirim(t *testing.T) {
	birincil, ozel := anahtarCifti(t, "birincil")
	ham, imza := imzali(t, ornekBildirim(), ozel)
	degisikler := [][]byte{
		bytes.Replace(ham, []byte(strings.Repeat("a", 64)), []byte(strings.Repeat("c", 64)), 1), // ozet
		bytes.Replace(ham, []byte(`"sira": 1000`), []byte(`"sira": 1001`), 1),                   // sira
		bytes.Replace(ham, []byte("0.4.0-windows"), []byte("0.4.1-windows"), 1),                 // ad
		append(append([]byte(nil), ham...), ' '),                                                // tek bosluk bile
		bytes.TrimSuffix(ham, []byte("\n")),                                                     // satir sonu
	}
	for i, d := range degisikler {
		if bytes.Equal(d, ham) {
			t.Fatalf("%d. degisiklik uygulanmadi", i)
		}
		if _, _, err := Dogrula(d, imza, []surum.Anahtar{birincil}); !errors.Is(err, ErrImzaGecersiz) {
			t.Errorf("%d. degistirilmis bildirim reddedilmeli: %v", i, err)
		}
	}
}

func TestDogrulaDegistirilmisImza(t *testing.T) {
	birincil, ozel := anahtarCifti(t, "birincil")
	ham, imza := imzali(t, ornekBildirim(), ozel)
	var d ImzaDosyasi
	_ = json.Unmarshal(imza, &d)
	b := []byte(d.Imza)
	if b[0] == 'A' {
		b[0] = 'B'
	} else {
		b[0] = 'A'
	}
	d.Imza = string(b)
	bozuk, _ := json.Marshal(d)
	if _, _, err := Dogrula(ham, bozuk, []surum.Anahtar{birincil}); !errors.Is(err, ErrImzaGecersiz) {
		t.Fatalf("bozuk imza reddedilmeli: %v", err)
	}
	for _, kotu := range []string{``, `{}`, `{"yontem":"rsa","anahtar":"x","imza":"AA=="}`, `{"yontem":"ed25519","anahtar":"x","imza":"AA=="}`, `bozuk`} {
		if _, _, err := Dogrula(ham, []byte(kotu), []surum.Anahtar{birincil}); !errors.Is(err, ErrImzaBicim) {
			t.Errorf("bicimsiz imza %q ErrImzaBicim vermeli: %v", kotu, err)
		}
	}
}

func TestDenetleKurallari(t *testing.T) {
	b := ornekBildirim()
	b.EnDusukSira = 900
	simdi := sinamaZamani
	denemeler := []struct {
		ad      string
		simdi   time.Time
		durum   Durum
		calisan string
		karar   Karar
		hata    error
	}{
		{"yeni surum", simdi, Durum{KabulSira: 500}, "0.3.0", KararGuncelle, nil},
		{"ayni surum guncel", simdi, Durum{KabulSira: 500}, "0.4.0", KararGuncel, nil},
		{"kabul edilmis ayni surum guncel", simdi, Durum{KabulSira: 1000}, "0.4.0", KararGuncel, nil},
		{"suresi dolmus", b.Gecerlilik, Durum{}, "0.3.0", 0, ErrSuresiDolmus},
		{"suresi dolmus (ayni surum da)", b.Gecerlilik.Add(time.Hour), Durum{}, "0.4.0", 0, ErrSuresiDolmus},
		{"eski sira (geri alma)", simdi, Durum{KabulSira: 1001}, "0.3.0", 0, ErrSiraEski},
		{"ayni sira farkli surum (yakilmis)", simdi, Durum{KabulSira: 1000}, "0.3.0", 0, ErrSiraEski},
		{"taban alti", simdi, Durum{KabulSira: 10, TabanSira: 1001}, "0.3.0", 0, ErrTabanAlti},
		{"taban ustu", simdi, Durum{KabulSira: 10, TabanSira: 1000}, "0.3.0", KararGuncelle, nil},
		{"eski surum", simdi, Durum{KabulSira: 10}, "0.5.0", 0, ErrSurumEski},
		{"gelistirme surumu sirayla", simdi, Durum{KabulSira: 10}, "gelistirme", KararGuncelle, nil},
	}
	for _, d := range denemeler {
		k, err := Denetle(b, d.simdi, d.durum, d.calisan)
		if k != d.karar || !errors.Is(err, d.hata) || (d.hata == nil && err != nil) {
			t.Errorf("%s: karar %v hata %v; beklenen %v %v", d.ad, k, err, d.karar, d.hata)
		}
	}
}

func TestEnDusukSiraKendiSirasindanBuyukOlamaz(t *testing.T) {
	b := ornekBildirim()
	b.EnDusukSira = b.Sira + 1
	if _, err := Kodla(b); !errors.Is(err, ErrBicim) {
		t.Fatalf("en_dusuk_sira > sira reddedilmeli: %v", err)
	}
	// Elle yazilip imzalanmis olsa bile Coz reddeder.
	ham, _ := json.Marshal(b)
	if _, err := Coz(ham); !errors.Is(err, ErrBicim) {
		t.Fatalf("Coz da reddetmeli: %v", err)
	}
}

func TestBicimDenetimi(t *testing.T) {
	kotuler := map[string]func(*Bildirim){
		"surum anlamsal degil": func(b *Bildirim) { b.Surum = "gelistirme" },
		"surumde bolu":         func(b *Bildirim) { b.Surum = "0.4.0/../x" },
		"sira sifir":           func(b *Bildirim) { b.Sira = 0 },
		"gecerlilik yok":       func(b *Bildirim) { b.Gecerlilik = time.Time{} },
		"dosya yok":            func(b *Bildirim) { b.Dosyalar = nil },
		"platform bilinmiyor":  func(b *Bildirim) { b.Dosyalar["plan9/amd64"] = b.Dosyalar["linux/arm64"] },
		"adda bolu": func(b *Bildirim) {
			d := b.Dosyalar["linux/arm64"]
			d.Ad = "../aktarim/gizli"
			b.Dosyalar["linux/arm64"] = d
		},
		"adda nokta nokta": func(b *Bildirim) {
			d := b.Dosyalar["linux/arm64"]
			d.Ad = "a..b"
			b.Dosyalar["linux/arm64"] = d
		},
		"ozet kisa": func(b *Bildirim) {
			d := b.Dosyalar["linux/arm64"]
			d.Sha256 = "abc"
			b.Dosyalar["linux/arm64"] = d
		},
		"boyut sifir": func(b *Bildirim) {
			d := b.Dosyalar["linux/arm64"]
			d.Boyut = 0
			b.Dosyalar["linux/arm64"] = d
		},
		"ayni ad iki kez": func(b *Bildirim) {
			d := b.Dosyalar["linux/arm64"]
			d.Ad = b.Dosyalar["windows/amd64"].Ad
			b.Dosyalar["linux/arm64"] = d
		},
	}
	for ad, f := range kotuler {
		b := ornekBildirim()
		f(b)
		if err := b.Gecerli(); !errors.Is(err, ErrBicim) {
			t.Errorf("%s: ErrBicim beklenirdi, gelen %v", ad, err)
		}
	}
	if err := ornekBildirim().Gecerli(); err != nil {
		t.Fatal(err)
	}
}

// Kodla ayni bildirim icin bayti baytina ayni ciktiyi verir (imza tam
// baytlar uzerindedir; uretici tek bicim yazar).
func TestKodlaKararli(t *testing.T) {
	a, _ := Kodla(ornekBildirim())
	for i := 0; i < 20; i++ {
		b, _ := Kodla(ornekBildirim())
		if !bytes.Equal(a, b) {
			t.Fatal("Kodla kararli degil")
		}
	}
	if !bytes.HasSuffix(a, []byte("}\n")) || !bytes.Contains(a, []byte("\n  \"surum\": \"0.4.0\",\n")) {
		t.Fatalf("bicim: %s", a)
	}
	// Harita anahtarlari sirali.
	if bytes.Index(a, []byte("linux/arm64")) > bytes.Index(a, []byte("windows/amd64")) {
		t.Fatal("platformlar sirali yazilmali")
	}
}

func TestUret(t *testing.T) {
	dizin := t.TempDir()
	yaz := func(ad, icerik string) {
		if err := os.WriteFile(filepath.Join(dizin, ad), []byte(icerik), 0o644); err != nil {
			t.Fatal(err)
		}
	}
	yaz("maestro-ajan-istemci-0.4.0-windows-amd64.exe", "windows")
	yaz("maestro-ajan-istemci-0.4.0-linux-arm64", "arm")
	yaz("maestro-ajan-istemci-0.4.0-linux-amd64", "amd")
	yaz("maestro-ajan-istemci-0.3.0-linux-amd64", "eski surum, alinmamali")
	yaz("maestro-ajan-istemci-0.4.0-linux-amd64.exe", "linux'ta .exe, alinmamali")
	yaz("maestro-merkez-0.4.0-linux-arm64", "merkez")
	yaz("baska.txt", "x")
	b, err := Uret(dizin, "0.4.0", 77, sinamaZamani, "commit 123", []string{"maestro-merkez-0.4.0-linux-arm64"})
	if err != nil {
		t.Fatal(err)
	}
	if got := strings.Join(b.Platformlar(), ","); got != "linux/amd64,linux/arm64,windows/amd64" {
		t.Fatalf("platformlar: %s", got)
	}
	w := b.Dosyalar["windows/amd64"]
	if w.Ad != "maestro-ajan-istemci-0.4.0-windows-amd64.exe" || w.Boyut != 7 || w.Sha256 != ozetMetni("windows") {
		t.Fatalf("windows: %#v", w)
	}
	o, _ := DosyaOzeti(filepath.Join(dizin, w.Ad))
	if o != w {
		t.Fatalf("ozet: %#v %#v", o, w)
	}
	if e := b.Ekler["maestro-merkez-0.4.0-linux-arm64"]; e.Boyut != 6 {
		t.Fatalf("ek: %#v", b.Ekler)
	}
	if _, ok := b.DosyaBul("maestro-merkez-0.4.0-linux-arm64"); ok {
		t.Fatal("ekler indirme listesinde (DosyaBul) olmamali")
	}
	if !b.Gecerlilik.Equal(sinamaZamani) || b.Sira != 77 || b.Notlar != "commit 123" {
		t.Fatalf("alanlar: %#v", b)
	}
	if _, err := Uret(t.TempDir(), "0.4.0", 1, sinamaZamani, "", nil); !errors.Is(err, ErrBicim) {
		t.Fatalf("bos klasor: %v", err)
	}
	if _, err := Uret(dizin, "gelistirme", 1, sinamaZamani, "", nil); err == nil {
		t.Fatal("anlamsal olmayan surum reddedilmeli")
	}
}

func TestOzelAnahtarYazCoz(t *testing.T) {
	_, ozel, _ := AnahtarUret()
	metin := OzelAnahtarYaz(ozel)
	geri, err := OzelAnahtarCoz(" " + metin + "\n")
	if err != nil || !geri.Equal(ozel) {
		t.Fatalf("gidis donus: %v", err)
	}
	if _, err := OzelAnahtarCoz("bozuk!"); err == nil || strings.Contains(err.Error(), "bozuk!") {
		t.Fatalf("hata anahtari icermemeli: %v", err)
	}
	if _, err := OzelAnahtarCoz(gelistirmeanahtari.OzelAnahtar); err != nil {
		t.Fatalf("gelistirme anahtari cozulmeli: %v", err)
	}
}

// Gelistirme anahtariyla imzalanmis bildirimi yalniz gelistirme surumleri
// dogrular; yayin surumunun guvendigi anahtarlar onu reddeder.
func TestGelistirmeImzasiYalnizGelistirmeSurumunde(t *testing.T) {
	ozel, err := OzelAnahtarCoz(gelistirmeanahtari.OzelAnahtar)
	if err != nil {
		t.Fatal(err)
	}
	b := ornekBildirim()
	b.Surum = "0.0.0-b"
	ham, imza := imzali(t, b, ozel)
	if _, ok := surum.GelistirmeAnahtari(); !ok {
		t.Skip("yayin derlemesi: gelistirme anahtari yok")
	}
	if _, a, err := Dogrula(ham, imza, surum.GuvenilenAnahtarlar("0.0.0-a")); err != nil || a.Ad != surum.AnahtarGelistirme {
		t.Fatalf("gelistirme surumu dogrulamali: %v", err)
	}
	if _, _, err := Dogrula(ham, imza, surum.GuvenilenAnahtarlar("0.4.0")); !errors.Is(err, ErrAnahtarTaninmiyor) {
		t.Fatalf("yayin surumu gelistirme imzasini reddetmeli: %v", err)
	}
}
