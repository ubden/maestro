package servis

import (
	"encoding/json"
	"strings"
	"testing"

	"github.com/ubden/maestro/protokol"
)

func TestYonlendirmeKarari(t *testing.T) {
	konsol := oturumAdayi{Kimlik: 1, Kullanici: "deniz", Etkin: true, Konsol: true, Bagli: true}
	rdp := oturumAdayi{Kimlik: 3, Kullanici: "ayse", Etkin: true, Bagli: true}
	kopuk := oturumAdayi{Kimlik: 2, Kullanici: "mehmet", Etkin: false, Bagli: true}
	parcasiz := oturumAdayi{Kimlik: 4, Kullanici: "zeynep", Etkin: true, Bagli: false}
	denemeler := []struct {
		ad      string
		tur     string
		secim   protokol.OturumSecimi
		adaylar []oturumAdayi
		yer     yer
		oturum  uint32
		hata    string
	}{
		{"tek oturum", protokol.TurKabuk, protokol.OturumSecimi{}, []oturumAdayi{rdp}, yerOturum, 3, ""},
		{"konsol oncelikli", protokol.TurClaude, protokol.OturumSecimi{}, []oturumAdayi{rdp, kopuk, konsol}, yerOturum, 1, ""},
		{"konsol yoksa etkin", protokol.TurKilitle, protokol.OturumSecimi{}, []oturumAdayi{kopuk, rdp}, yerOturum, 3, ""},
		{"hepsi kopuksa en kucuk", protokol.TurDosyaBul, protokol.OturumSecimi{}, []oturumAdayi{{Kimlik: 7, Bagli: true}, kopuk}, yerOturum, 2, ""},
		{"parcasiz oturum sayilmaz", protokol.TurKabuk, protokol.OturumSecimi{}, []oturumAdayi{parcasiz}, yerHata, 0, protokol.HataOturumYok},
		{"kimse yok", protokol.TurKabuk, protokol.OturumSecimi{}, nil, yerHata, 0, protokol.HataOturumYok},
		{"kimse yok, sistem:true kabuk", protokol.TurKabuk, protokol.OturumSecimi{Sistem: true}, nil, yerServis, 0, ""},
		{"sistem:true oturum varken de servis", protokol.TurKabuk, protokol.OturumSecimi{Sistem: true}, []oturumAdayi{konsol}, yerServis, 0, ""},
		{"sistem:true dosya_indir", protokol.TurDosyaIndir, protokol.OturumSecimi{Sistem: true}, nil, yerServis, 0, ""},
		{"sistem:true claude'da gecmez", protokol.TurClaude, protokol.OturumSecimi{Sistem: true}, nil, yerHata, 0, protokol.HataOturumYok},
		{"sistem:true kilitle'de gecmez", protokol.TurKilitle, protokol.OturumSecimi{Sistem: true}, []oturumAdayi{konsol}, yerOturum, 1, ""},
		{"kullanici adiyla", protokol.TurKabuk, protokol.OturumSecimi{Oturum: "AYSE"}, []oturumAdayi{konsol, rdp}, yerOturum, 3, ""},
		{"alan adli kullanici", protokol.TurKabuk, protokol.OturumSecimi{Oturum: `AzureAD\deniz`}, []oturumAdayi{konsol, rdp}, yerOturum, 1, ""},
		{"oturum kimligiyle", protokol.TurKabuk, protokol.OturumSecimi{Oturum: "2"}, []oturumAdayi{konsol, kopuk}, yerOturum, 2, ""},
		{"olmayan kullanici", protokol.TurKabuk, protokol.OturumSecimi{Oturum: "yok"}, []oturumAdayi{konsol}, yerHata, 0, protokol.HataOturumYok},
		{"parcasi olmayan kullanici", protokol.TurKabuk, protokol.OturumSecimi{Oturum: "zeynep"}, []oturumAdayi{konsol, parcasiz}, yerHata, 0, protokol.HataOturumYok},
		// Asama 9: ekran ve girdi yalniz oturumda; sistem:true servise indirmez.
		{"klavye konsol oturumunda", protokol.TurKlavye, protokol.OturumSecimi{}, []oturumAdayi{rdp, konsol}, yerOturum, 1, ""},
		{"ekran sistem:true'da da oturumda", protokol.TurEkranGoruntusu, protokol.OturumSecimi{Sistem: true}, []oturumAdayi{konsol}, yerOturum, 1, ""},
		{"fare: kimse yoksa oturum_yok", protokol.TurFare, protokol.OturumSecimi{Sistem: true}, nil, yerHata, 0, protokol.HataOturumYok},
		{"kisayol kullanici adiyla", protokol.TurKisayol, protokol.OturumSecimi{Oturum: "ayse"}, []oturumAdayi{konsol, rdp}, yerOturum, 3, ""},
	}
	for _, d := range denemeler {
		k := yonlendirmeKarari(d.tur, d.secim, d.adaylar)
		if k.yer != d.yer || k.oturum != d.oturum || k.hata != d.hata {
			t.Errorf("%s: %#v, beklenen yer %d oturum %d hata %q", d.ad, k, d.yer, d.oturum, d.hata)
		}
		if k.yer == yerHata && k.ileti == "" {
			t.Errorf("%s: hata iletisi bos", d.ad)
		}
	}
}

func TestOturumluTurler(t *testing.T) {
	for _, tur := range []string{protokol.TurKabuk, protokol.TurClaude, protokol.TurDosyaYukle, protokol.TurDosyaIndir, protokol.TurDosyaBul, protokol.TurKilitle,
		protokol.TurEkranGoruntusu, protokol.TurPencereler, protokol.TurPencere, protokol.TurFare, protokol.TurKlavye, protokol.TurKisayol} {
		if !oturumluTur(tur) {
			t.Errorf("%s oturumda calismali", tur)
		}
	}
	for _, tur := range []string{protokol.TurEkranGoruntusu, protokol.TurFare, protokol.TurKlavye, protokol.TurKisayol} {
		if sistemdeCalisabilir(tur) {
			t.Errorf("%s SYSTEM olarak calismamali", tur)
		}
	}
	for _, tur := range []string{protokol.TurWol, protokol.TurYokla, protokol.TurGuncelle, protokol.TurOturumBilgi, protokol.TurDurdurmaKodu, "bilinmeyen"} {
		if oturumluTur(tur) {
			t.Errorf("%s serviste kalmali", tur)
		}
	}
}

func TestSecimCoz(t *testing.T) {
	s := secimCoz(json.RawMessage(`{"komut":"x","oturum":" deniz ","sistem":true}`))
	if s.Oturum != "deniz" || !s.Sistem {
		t.Fatalf("secim: %#v", s)
	}
	if s := secimCoz(json.RawMessage(`bozuk`)); s.Oturum != "" || s.Sistem {
		t.Fatalf("bozuk arguman bos secim olmali: %#v", s)
	}
	if s := secimCoz(nil); s.Oturum != "" || s.Sistem {
		t.Fatal("bos arguman bos secim olmali")
	}
}

func TestTercihliOturum(t *testing.T) {
	if _, var_ := tercihliOturum(nil); var_ {
		t.Fatal("bos listede tercih olmamali")
	}
	k, var_ := tercihliOturum([]oturumAdayi{{Kimlik: 5, Bagli: true, Etkin: true}, {Kimlik: 1, Bagli: true, Etkin: true, Konsol: true}})
	if !var_ || k != 1 {
		t.Fatalf("konsol oturumu tercih edilmeli: %d %v", k, var_)
	}
}

func TestYetenekEkle(t *testing.T) {
	l := yetenekEkle([]string{"kabuk", "dosya", "wol"}, "claude", "kabuk")
	if l = yetenekEkle(l, "oturum", ""); len(l) != 5 || l[1] != "claude" || l[4] != "oturum" {
		t.Fatalf("yetenekler: %v", l)
	}
	if l2 := yetenekEkle(l, "claude", "kabuk"); len(l2) != 5 {
		t.Fatalf("var olan yetenek eklenmemeli: %v", l2)
	}
}

func TestEskiParcaImaji(t *testing.T) {
	esit := func(a, b string) bool { return strings.EqualFold(a, b) }
	exe := `C:\Program Files\Maestro\maestro-ajan-istemci.exe`
	for imaj, beklenen := range map[string]bool{
		exe + ".eski":  true,
		exe + ".BOZUK": true,
		exe:            false, // ayni ikili: surum denetimi karar verir
		exe + ".yeni":  false,
		`C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe`: false,
		"": false,
	} {
		if eskiParcaImaji(imaj, exe, esit) != beklenen {
			t.Errorf("%q: %v beklenirdi", imaj, beklenen)
		}
	}
	if eskiParcaImaji(exe+".eski", "", esit) {
		t.Error("bos exe")
	}
}
