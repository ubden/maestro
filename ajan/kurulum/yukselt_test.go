package kurulum

import (
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"testing"
	"time"

	"github.com/ubden/maestro/surum/bildirim"
	"github.com/ubden/maestro/surum/gelistirmeanahtari"
)

func TestYukseltmeKarari(t *testing.T) {
	denemeler := []struct {
		var_         bool
		kurulu, yeni string
		karar        YukseltmeKarari
	}{
		{false, "", "0.4.0", KararYeniKurulum},
		{true, "0.4.0", "0.4.0", KararAyniSurum},
		{true, "0.3.0", "0.4.0", KararYukselt},
		{true, "0.3.0", "0.10.0", KararYukselt},
		{true, "0.5.0", "0.4.0", KararDusurme},
		{true, "", "0.4.0", KararYukselt},           // kurulu surum okunamadi: servis karar verir
		{true, "gelistirme", "0.4.0", KararYukselt}, // gelistirme kurulu: imzali yayina gecer
		{true, "0.0.0-a", "0.0.0-b", KararYukselt},  // gelistirmeden gelistirmeye
		{true, "0.0.0-b", "0.0.0-a", KararYukselt},  // gelistirmede surum sirasi aranmaz
		{true, "0.4.0", "0.0.0-b", KararGelistirmeReddi},
		{true, "0.4.0", "gelistirme", KararGelistirmeReddi},
		{true, "0.4.0", "v0.4.0", KararAyniSurum},
		{true, "garip", "0.4.0", KararYukselt},
	}
	for _, d := range denemeler {
		if k := YukseltmeKarariVer(d.var_, d.kurulu, d.yeni); k != d.karar {
			t.Errorf("(%v, %q, %q) = %v; beklenen %v", d.var_, d.kurulu, d.yeni, k, d.karar)
		}
	}
}

func TestKurulumBildirimiOku(t *testing.T) {
	if kb, err := KurulumBildirimiOku("", "0.4.0"); kb != nil || err != nil {
		t.Fatal("bildirim verilmezse bos")
	}
	exe, _ := os.Executable()
	o, err := bildirim.DosyaOzeti(exe)
	if err != nil {
		t.Fatal(err)
	}
	ozel, _ := bildirim.OzelAnahtarCoz(gelistirmeanahtari.OzelAnahtar)
	yaz := func(s string, d bildirim.Dosya) string {
		dizin := t.TempDir()
		b := &bildirim.Bildirim{Surum: s, Sira: 5, Gecerlilik: time.Now().Add(time.Hour), Dosyalar: map[string]bildirim.Dosya{bildirim.Platform(runtime.GOOS, runtime.GOARCH): d}}
		ham, err := bildirim.Kodla(b)
		if err != nil {
			t.Fatal(err)
		}
		imza, _ := bildirim.Imzala(ozel, ham)
		yol := filepath.Join(dizin, bildirim.DosyaAdi)
		os.WriteFile(yol, ham, 0o644)
		os.WriteFile(yol+".imza", imza, 0o644)
		return yol
	}
	d := bildirim.Dosya{Ad: "maestro-ajan-istemci-0.0.0-b-x", Boyut: o.Boyut, Sha256: o.Sha256}
	// Gelistirme surumu gelistirme imzasina guvenir; ozet tutar.
	kb, err := KurulumBildirimiOku(yaz("0.0.0-b", d), "0.0.0-b")
	if err != nil || !kb.Tutuyor || kb.B.Sira != 5 {
		t.Fatalf("%#v %v", kb, err)
	}
	// Yayin surumu gelistirme imzasina guvenmez: uyari, Tutuyor yok.
	kb, err = KurulumBildirimiOku(yaz("0.4.0", d), "0.4.0")
	if err != nil || kb.Tutuyor || !strings.Contains(kb.Uyari, "doğrulanamadı") {
		t.Fatalf("%#v %v", kb, err)
	}
	// Ozet tutmazsa kurulum yapilmaz.
	d2 := d
	d2.Sha256 = strings.Repeat("0", 64)
	if _, err := KurulumBildirimiOku(yaz("0.0.0-b", d2), "0.0.0-b"); err == nil {
		t.Fatal("tutmayan ozet hata vermeli")
	}
	// Baska surumun bildirimi: uyari.
	if kb, err := KurulumBildirimiOku(yaz("0.0.0-c", d), "0.0.0-b"); err != nil || kb.Tutuyor || !strings.Contains(kb.Uyari, "0.0.0-c") {
		t.Fatalf("%#v %v", kb, err)
	}
	if _, err := KurulumBildirimiOku(filepath.Join(t.TempDir(), "yok.json"), "0.4.0"); err == nil {
		t.Fatal("olmayan dosya hata vermeli")
	}
}

// Kaynak ikili denetimden sonra degistirilirse kurulan kopya bildirimle
// tutmaz ve kurulum durur.
func TestKopyaDenetle(t *testing.T) {
	yol := filepath.Join(t.TempDir(), "maestro-ajan-istemci")
	if err := os.WriteFile(yol, []byte("ikili"), 0o600); err != nil {
		t.Fatal(err)
	}
	o, err := bildirim.DosyaOzeti(yol)
	if err != nil {
		t.Fatal(err)
	}
	kb := &KurulumBildirimi{Tutuyor: true, B: &bildirim.Bildirim{Dosyalar: map[string]bildirim.Dosya{
		bildirim.Platform(runtime.GOOS, runtime.GOARCH): {Boyut: o.Boyut, Sha256: o.Sha256}}}}
	if err := kopyaDenetle(yol, kb); err != nil {
		t.Fatalf("ayni dosya: %v", err)
	}
	if err := os.WriteFile(yol, []byte("IKILI"), 0o600); err != nil {
		t.Fatal(err)
	}
	if err := kopyaDenetle(yol, kb); err == nil || !strings.Contains(err.Error(), "tutmuyor") {
		t.Fatalf("degisen dosya reddedilmeli: %v", err)
	}
	if err := kopyaDenetle(yol+".yok", kb); err == nil {
		t.Fatal("okunamayan dosya reddedilmeli")
	}
	// Dogrulanmis bildirim yoksa (elle kurulum) denetlenecek bir sey yok.
	if err := kopyaDenetle(yol, nil); err != nil {
		t.Fatal(err)
	}
	if err := kopyaDenetle(yol, &KurulumBildirimi{}); err != nil {
		t.Fatal(err)
	}
}
