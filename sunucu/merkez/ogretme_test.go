package merkez

import (
	"encoding/json"
	"testing"

	"github.com/ubden/maestro/protokol"
)

// TestOgretmeIzniKaydiKapilar: tarayici kaydi ve sahibinin Chrome'undaki
// tekrar yalniz ogretme izni acik ajana gider; ayri profilli tekrar, durum ve
// bitir izne bagli degildir; eski kayitlarin gecis degeri (TumuAcik) ogretmeyi
// ACMAZ.
func TestOgretmeIzniKaydiKapilar(t *testing.T) {
	arg := func(islem string) json.RawMessage {
		h, _ := json.Marshal(protokol.TarayiciArg{Islem: islem, Ad: "a"})
		return h
	}
	tekrar := func(tarayici string, kuru bool) protokol.GorevIstegi {
		h, _ := json.Marshal(protokol.TarayiciArg{Islem: protokol.TarayiciTekrar, Tarayici: tarayici, Betik: "return 1", Kuru: kuru})
		return protokol.GorevIstegi{Tur: protokol.TurTarayici, Arg: h}
	}
	kapali := &AjanKaydi{} // Izinler nil: gecis degeri
	acik := &AjanKaydi{Izinler: &protokol.AjanIzinleri{Ogretme: true}}
	durumlar := []struct {
		ad    string
		k     *AjanKaydi
		istek protokol.GorevIstegi
		ret   bool
	}{
		{"gecis degerinde kayit kapali", kapali, protokol.GorevIstegi{Tur: protokol.TurTarayici, Arg: arg(protokol.TarayiciKayitBaslat)}, true},
		{"izin acik kayit gider", acik, protokol.GorevIstegi{Tur: protokol.TurTarayici, Arg: arg(protokol.TarayiciKayitBaslat)}, false},
		{"tekrar varsayilan tarayicida izin ister", kapali, tekrar("", false), true},
		{"tekrar uzantida izin ister", kapali, tekrar(protokol.TarayiciUzanti, false), true},
		{"kuru tekrar da izin ister", kapali, tekrar(protokol.TarayiciUzanti, true), true},
		{"tekrar izin acikken gider", acik, tekrar(protokol.TarayiciUzanti, false), false},
		{"ayri profilde tekrar izne bagli degil", kapali, tekrar(protokol.TarayiciAyri, false), false},
		{"iki kez yazilan alanda ajanin gordugu gecerli", kapali, protokol.GorevIstegi{Tur: protokol.TurTarayici, Arg: json.RawMessage(`{"islem":"tekrar","tarayici":"ayri","TARAYICI":"uzanti"}`)}, true},
		{"bitir izne bagli degil", kapali, protokol.GorevIstegi{Tur: protokol.TurTarayici, Arg: arg(protokol.TarayiciKayitBitir)}, false},
		{"durum izne bagli degil", kapali, protokol.GorevIstegi{Tur: protokol.TurTarayici, Arg: arg(protokol.TarayiciKayitDurum)}, false},
		{"taninmayan islem izin kapaliyken gitmez", kapali, protokol.GorevIstegi{Tur: protokol.TurTarayici, Arg: arg("Tekrar ")}, true},
		{"bozuk arguman izin kapaliyken gitmez", kapali, protokol.GorevIstegi{Tur: protokol.TurTarayici, Arg: json.RawMessage(`{`)}, true},
		{"baska tur etkilenmez", kapali, protokol.GorevIstegi{Tur: protokol.TurKabuk, Arg: arg(protokol.TarayiciKayitBaslat)}, false},
	}
	for _, d := range durumlar {
		if g := ogretmeKapali(d.k, &d.istek); g != d.ret {
			t.Errorf("%s: %v", d.ad, g)
		}
	}
	yeni, degisen, err := izinUygula(protokol.TumuAcik(), protokol.IzinIstegi{Ogretme: ptr(true)})
	if err != nil || !yeni.Ogretme || !yeni.Masa || !degisen[protokol.IzinOgretme] || len(degisen) != 1 {
		t.Fatalf("izinUygula: %+v %v %v", yeni, degisen, err)
	}
	if izinOzeti(yeni, nil) != "masa:acik,dinleme:acik,el:acik,ogretme:acik" {
		t.Fatalf("ozet: %s", izinOzeti(yeni, nil))
	}
}
