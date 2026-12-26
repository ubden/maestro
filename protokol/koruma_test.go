package protokol

import (
	"encoding/json"
	"strings"
	"testing"
	"time"
)

func TestKorumaBilgisiBicimi(t *testing.T) {
	// Eski bilgi (koruma alani yok) sorunsuz cozulur, bos alan yazilmaz.
	var b Bilgi
	if err := json.Unmarshal([]byte(`{"os":"windows"}`), &b); err != nil || b.Koruma != nil {
		t.Fatalf("eski bilgi: %#v %v", b, err)
	}
	ham, _ := json.Marshal(Bilgi{OS: "linux"})
	if strings.Contains(string(ham), "koruma") {
		t.Fatalf("bos koruma yazilmamali: %s", ham)
	}
	// Yeni bilgi gidis-donus.
	z := time.Date(2026, 11, 29, 12, 0, 0, 0, time.UTC)
	b = Bilgi{OS: "windows", Koruma: &KorumaBilgisi{GuvenlikDuvari: KorumaEklendi, Defender: KorumaYonetiliyor, Ayrinti: "x", Zaman: z}}
	ham, _ = json.Marshal(b)
	if !strings.Contains(string(ham), `"koruma":{"guvenlik_duvari":"eklendi","defender":"yonetiliyor","ayrinti":"x","zaman":"2026-11-29T12:00:00Z"}`) {
		t.Fatalf("koruma bicimi: %s", ham)
	}
	var geri Bilgi
	if err := json.Unmarshal(ham, &geri); err != nil || geri.Koruma == nil || *geri.Koruma != *b.Koruma {
		t.Fatalf("gidis-donus: %#v %v", geri.Koruma, err)
	}
	// Zaman yoksa yazilmaz.
	ham, _ = json.Marshal(KorumaBilgisi{GuvenlikDuvari: KorumaVar, Defender: KorumaKapali})
	if string(ham) != `{"guvenlik_duvari":"var","defender":"kapali"}` {
		t.Fatalf("kisa bicim: %s", ham)
	}
}

func TestKorumaUyari(t *testing.T) {
	denemeler := []struct {
		gd, df string
		uyari  bool
	}{
		{KorumaVar, KorumaVar, false},
		{KorumaEklendi, KorumaEklendi, false},
		{KorumaDuzeltildi, KorumaBilinmiyor, false},
		{KorumaYok, KorumaBaskaAV, false},
		{KorumaKapali, KorumaKapali, false},
		{KorumaHata, KorumaVar, true},
		{KorumaVar, KorumaHata, true},
		{KorumaVar, KorumaYonetiliyor, true},
	}
	for _, d := range denemeler {
		k := &KorumaBilgisi{GuvenlikDuvari: d.gd, Defender: d.df}
		if k.Uyari() != d.uyari {
			t.Errorf("(%s, %s) uyari = %v; beklenen %v", d.gd, d.df, k.Uyari(), d.uyari)
		}
	}
	var bos *KorumaBilgisi
	if bos.Uyari() {
		t.Error("nil koruma uyari vermemeli")
	}
}
