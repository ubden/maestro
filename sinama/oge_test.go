package sinama

import (
	"encoding/json"
	"regexp"
	"strings"
	"testing"

	"github.com/ubden/maestro/ajan/oge"
	"github.com/ubden/maestro/protokol"
	"github.com/ubden/maestro/sunucu/komut"
)

// Oge komutlari uctan uca: gercek merkez + gercek istemci, sahte arka.
func TestOgeKomutlariUctanUca(t *testing.T) {
	o, _ := yeniAktarimOrtami(t)
	a, s, kg := o.kumandaliAjan("Öge PC")
	id := a.kimlik.AjanID
	b := protokol.Dikdortgen{Sol: 300, Ust: 300, Genislik: 80, Yukseklik: 20}
	s.OgeListesi = map[string][]oge.Ham{"0x1001": {
		{Anahtar: "1", Tur: oge.TurDugme, Ad: "Kaydet", Etkin: true, Basilir: true, Bolge: b},
		{Anahtar: "2", Tur: oge.TurAlan, Ad: "Dosya adı", Etkin: true, Degerli: true, Odaklanir: true, Deger: "alandaki-eski-deger", Bolge: b},
		{Anahtar: "3", Tur: oge.TurAlan, Ad: "Parola", Etkin: true, Degerli: true, Parola: true, Deger: "parola-degeri", Bolge: b},
		{Anahtar: "4", Tur: oge.TurDugme, Ad: "Gönder", Etkin: true, Basilir: true, Bolge: b},
	}}
	kod, out, errc := o.komut("ogeler", id)
	m := regexp.MustCompile(`#(\d+) düğme "Kaydet" \[bas\]`).FindStringSubmatch(out)
	if kod != 0 || m == nil || !strings.Contains(out, `="alandaki-eski-deger" [yaz]`) || strings.Contains(out, "parola-degeri") {
		t.Fatalf("ogeler: %d %q %q", kod, out, errc)
	}
	gizli := "Çok Gizli Metin 😀"
	kod, out, errc = o.komut("adim", id, `yaz "Dosya adı" "`+gizli+`"`, "bas #"+m[1], "tus ctrl+s", "--ogeler")
	if kod != 0 || !strings.Contains(out, "✓ 3. tus") || !strings.Contains(out, "doğrulandı") || len(s.Kayitlar()) == 0 {
		t.Fatalf("adim: %d %q %q", kod, out, errc)
	}
	for ad, metin := range map[string]string{"merkez görev kayıtları": o.gorevDosyalari(), "kullanım kaydı": o.kullanimKaydi(),
		"merkez günlüğü": o.merkezGunluk.String(), "ajan günlüğü": a.gunluk.String(), "kumanda günlüğü": kg.String()} {
		for _, x := range []string{"Gizli Metin", "alandaki-eski-deger", "parola-degeri"} {
			if strings.Contains(metin, x) {
				t.Errorf("%s %q içeriyor", ad, x)
			}
		}
	}
	if k := o.kullanimKaydi(); !strings.Contains(k, `"metin_gizli":true`) || !strings.Contains(k, "3 adım") {
		t.Fatalf("kullanım kaydı: %s", k)
	}
	s.Temizle()
	if kod, out, errc = o.komut("adim", id, `bas "Gönder"`); kod != komut.CikisOnayGerek || !strings.Contains(errc, "adim-onayli") || len(s.Kayitlar()) != 0 {
		t.Fatalf("onaysız gönder: %d %q %q", kod, out, errc)
	}
	if kod, out, errc = o.komut("adim-onayli", id, `bas "Gönder"`, "--json"); kod != 0 || len(s.Kayitlar()) != 1 {
		t.Fatalf("onaylı gönder: %d %q %q", kod, out, errc)
	}
	var as protokol.AdimlarSonuc
	if err := json.Unmarshal([]byte(out), &as); err != nil || len(as.Adimlar) != 1 {
		t.Fatalf("json: %v %q", err, out)
	}
	if kod, _, _ = o.komut("adim", id, `bas #1`); kod != komut.CikisOgeYok {
		t.Fatalf("okunmamış numara: %d", kod)
	}
	eski := o.ajanBaslat("", "Eski PC")
	if kod, _, errc = o.komut("ogeler", eski.kimlik.AjanID); kod != komut.CikisDesteklenmiyor || !strings.Contains(errc, "yeteneği bildirmiyor") {
		t.Fatalf("eski ajan: %d %q", kod, errc)
	}
}
