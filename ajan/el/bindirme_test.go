package el

import (
	"strings"
	"testing"
)

// TestMetinAyari: kamera adi serbest metin ayaridir; bos
// (otomatik) varsayilan, uzun ya da denetim karakterli deger reddedilir.
func TestMetinAyari(t *testing.T) {
	if v := Varsayilan().Metin("kamera_adi"); v != "" {
		t.Fatalf("varsayılan kamera adı boş olmalı: %q", v)
	}
	a, err := Coz([]byte(`{"kamera_adi": "Ornek USB Webcam (1234:5678)"}`))
	if err != nil || a.Metin("kamera_adi") != "Ornek USB Webcam (1234:5678)" {
		t.Fatalf("geçerli ad: %v %v", a, err)
	}
	for ad, v := range map[string]string{
		"çok uzun":      `{"kamera_adi": "` + strings.Repeat("k", 161) + `"}`,
		"denetim kar.":  `{"kamera_adi": "kamera\u0007"}`,
		"metin değil":   `{"kamera_adi": 5}`,
		"bilinmeyen ad": `{"kamera": "x"}`,
	} {
		if _, err := Coz([]byte(v)); err == nil {
			t.Errorf("%s kabul edildi", ad)
		}
	}
	// Ayni ad yeniden yazilip okunur (kalici secim).
	yol := t.TempDir() + "/ayar.json"
	if err := a.Yaz(yol); err != nil {
		t.Fatal(err)
	}
	if b, err := Oku(yol); err != nil || b.Metin("kamera_adi") != a.Metin("kamera_adi") {
		t.Fatalf("kalıcı: %v %v", b, err)
	}
}

// TestMikrofonKisayollari: mikrofon isaretleri ic kisayoldur (kumandaya
// gitmez), denetimden gecer, yon almaz.
func TestMikrofonKisayollari(t *testing.T) {
	for _, ad := range []string{KisayolMikrofonKapat, KisayolMikrofonAc, KisayolMikrofonDegistir} {
		if !IcKisayol(ad) || !MikrofonKisayolu(ad) {
			t.Errorf("%s iç kısayol olmalı", ad)
		}
		if err := KisayolDenetle(Eylem{T: "kisayol", Ad: ad}); err != nil {
			t.Errorf("%s: %v", ad, err)
		}
		if err := KisayolDenetle(Eylem{T: "kisayol", Ad: ad, Yon: "sonraki"}); err == nil {
			t.Errorf("%s yön almamalı", ad)
		}
	}
	for _, ad := range []string{KisayolSesSessiz, KisayolMedyaOnceki, KisayolPencereKucult} {
		if IcKisayol(ad) || KisayolEtiketi(ad) == ad {
			t.Errorf("%s dış kısayol ve etiketli olmalı", ad)
		}
	}
	if !IcKisayol(KisayolKameraKapat) || IcKisayol(KisayolSesAc) {
		t.Error("eski iç kısayol kuralı bozuldu")
	}
}
