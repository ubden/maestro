package el

import (
	"encoding/json"
	"os"
	"path/filepath"
	"regexp"
	"slices"
	"strings"
	"testing"
)

// TestKisayolAdlariSayfaylaAyni: sayfanin KISAYOLLAR nesnesi Go'nun kapali
// listesiyle birebir ayni (sayfa listede olmayan ad uretemez; Go da yurutmez).
func TestKisayolAdlariSayfaylaAyni(t *testing.T) {
	ham, err := os.ReadFile(filepath.Join("web", "el-mantik.mjs"))
	if err != nil {
		t.Fatal(err)
	}
	m := regexp.MustCompile(`(?s)export const KISAYOLLAR = Object\.freeze\(\{(.*?)\}\);`).FindSubmatch(ham)
	if m == nil {
		t.Fatal("el-mantik.mjs içinde KISAYOLLAR bulunamadı")
	}
	var sayfa []string
	for _, a := range regexp.MustCompile(`(?m)([a-z_]+):\s*"`).FindAllSubmatch(m[1], -1) {
		sayfa = append(sayfa, string(a[1]))
	}
	gl := slices.Clone(KisayolAdlari)
	slices.Sort(sayfa)
	slices.Sort(gl)
	if strings.Join(sayfa, ",") != strings.Join(gl, ",") {
		t.Fatalf("sayfa %v, Go %v", sayfa, gl)
	}
	for _, ad := range KisayolAdlari {
		if KisayolEtiketi(ad) == ad {
			t.Errorf("%s etiketsiz", ad)
		}
	}
}

func TestKisayolDenetle(t *testing.T) {
	iyi := []Eylem{
		{T: "kisayol", Ad: "ses_ac"}, {T: "kisayol", Ad: "uygulama_degistir", Yon: "onceki"}, {T: "kisayol", Ad: "uygulama_degistir"},
		{T: "kisayol", Ad: "yakinlastir", Adim: 2}, {T: "kisayol", Ad: "pencere_tasi", DX: -12, DY: 3}, {T: "kisayol", Ad: "kamera_kapat"},
	}
	for _, e := range iyi {
		if err := KisayolDenetle(e); err != nil {
			t.Errorf("%v reddedildi: %v", e, err)
		}
	}
	kotu := []Eylem{
		{T: "bas", D: "sol"}, {T: "kisayol", Ad: "pencere_kapat"}, {T: "kisayol", Ad: "klavye_yaz"}, {T: "kisayol", Ad: ""},
		{T: "kisayol", Ad: "uygulama_degistir", Yon: "yukari"}, {T: "kisayol", Ad: "yakinlastir", Adim: 50},
		{T: "kisayol", Ad: "pencere_tasi", DX: 5000}, {T: "kisayol", Ad: "pencere_tasi"}, {T: "kisayol", Ad: "ses_ac", Yon: "sonraki"},
	}
	for _, e := range kotu {
		if err := KisayolDenetle(e); err == nil {
			t.Errorf("%v kabul edildi", e)
		}
	}
	if !IcKisayol("kamera_kapat") || IcKisayol("ses_ac") {
		t.Error("iç kısayol")
	}
}

func TestEylemOzetiKisayol(t *testing.T) {
	g := EylemOzeti([]Eylem{{T: "kisayol", Ad: "yakinlastir", Adim: 1}, {T: "kisayol", Ad: "yakinlastir", Adim: 2},
		{T: "kisayol", Ad: "uygulama_degistir", Yon: "sonraki"}, {T: "kisayol", Ad: "ses_ac"}, {T: "kisayol", Ad: "ses_ac"},
		{T: "kisayol", Ad: "pencere_tasi", DX: 3}, {T: "kisayol", Ad: "pencere_tasi", DX: 4}, {T: "bas", D: "sol"}})
	if strings.Join(g, ",") != "kisayol:yakinlastir,kisayol:uygulama_degistir:sonraki,kisayol:ses_ac,kisayol:ses_ac,kisayol:pencere_tasi,bas:sol" {
		t.Fatalf("özet: %v", g)
	}
	if s := (Eylem{T: "kisayol", Ad: "pencere_tasi", DX: 3, DY: -2}).String(); s != "kisayol:pencere_tasi:3,-2" {
		t.Fatal(s)
	}
	var e Eylem
	if err := json.Unmarshal([]byte(`{"t":"kisayol","ad":"uzaklastir","adim":2}`), &e); err != nil || e.Ad != "uzaklastir" || e.Adim != 2 {
		t.Fatalf("%v %+v", err, e)
	}
}

func TestAyarKurallariAsama13(t *testing.T) {
	a := Varsayilan()
	if err := a.Denetle(); err != nil {
		t.Fatal(err)
	}
	// Varsayilanlarda yalniz halka acik (dusuk riskli); iki el ve savurmalar kapali.
	if a.Metin("hareket_halka") != "acik" {
		t.Error("halka varsayılan açık olmalı")
	}
	for _, k := range []string{"hareket_yakinlastir", "hareket_pencere", "hareket_tasi", "hareket_firlat", "hareket_sallama"} {
		if a.Metin(k) != "kapali" {
			t.Errorf("%s varsayılan kapalı olmalı", k)
		}
	}
	b := Varsayilan()
	b["sag_tik"], b["halka_tetik"] = "yuzuk", "yuzuk"
	if err := b.Denetle(); err == nil || !strings.Contains(err.Error(), "yüzük") {
		t.Fatalf("yüzük çakışması kabul edildi: %v", err)
	}
	c := Varsayilan()
	c["uzun_tik_ms"], c["surukleme_bekle_ms"] = 400.0, 350.0
	if err := c.Denetle(); err == nil {
		t.Fatal("uzun tık sürükleme hazırlığından kısa kabul edildi")
	}
	// Eski surumun dosyasi (yeni ayarlar yok) yuklenir; yeni ayarlar varsayilan.
	if d, err := Coz([]byte(`{"kapanma": 0.3, "acilma": 0.45}`)); err != nil || d.Metin("surukleme") != "tut" {
		t.Fatalf("%v %v", err, d["surukleme"])
	}
}
