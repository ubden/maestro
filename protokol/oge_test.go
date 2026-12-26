package protokol

import (
	"encoding/json"
	"strings"
	"testing"
)

func TestOgeGorevleriOzetVeSaklama(t *testing.T) {
	if GerekenYetenek(TurOgeler) != YetenekOge || GerekenYetenek(TurAdimlar) != YetenekOge || !Asama9Turu(TurAdimlar) {
		t.Fatal("yetenek eşlemesi")
	}
	arg, _ := json.Marshal(AdimlarArg{PencereSecici: PencereSecici{Surec: "notepad"}, Onayli: true, Adimlar: []Adim{
		{Is: AdimYaz, Ad: "Ad", Metin: "çok gizli"}, {Is: AdimBas, Oge: 12}, {Is: AdimTus, Tuslar: []string{"ctrl+s"}}, {Is: AdimBekle, Kosul: BekleVar, Ad: "Tamam"}}})
	o, gizli := KullanimOzeti(TurAdimlar, arg)
	if !gizli || strings.Contains(o, "çok gizli") || !strings.Contains(o, "9 karakter (metin gizli)") || !strings.HasPrefix(o, "onaylı 4 adım") {
		t.Fatalf("%q %v", o, gizli)
	}
	for tur, v := range map[string]any{
		TurOgeler:  OgelerSonuc{Toplam: 1, Ogeler: []Oge{{No: 1, Ad: "x", Deger: "ekrandaki-metin"}}},
		TurAdimlar: AdimlarSonuc{Adimlar: []AdimSonucu{{No: 1, Is: AdimBas, Ne: "#12 düğme ekrandaki-metin", Adaylar: []Oge{{Deger: "ekrandaki-metin"}}}}, Ogeler: &OgelerSonuc{Ogeler: []Oge{{Deger: "ekrandaki-metin"}}}},
	} {
		ham, _ := json.Marshal(v)
		y, degisti := GizliAlanlariKaldir(tur, ham)
		if !degisti || strings.Contains(string(y), "ekrandaki-metin") {
			t.Fatalf("%s: %s", tur, y)
		}
		if tur == TurAdimlar && !strings.Contains(string(y), `"ne":"#12"`) {
			t.Fatalf("numara kalmalı: %s", y)
		}
	}
}
