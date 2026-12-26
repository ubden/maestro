package protokol

import (
	"encoding/json"
	"reflect"
	"strings"
	"testing"
	"time"
)

func TestMasaMesajlariGidisDonus(t *testing.T) {
	for _, m := range []Mesaj{
		&MasaBiletIste{Istek: "mb1", Oturum: 2},
		&MasaBiletIste{Istek: "mb2", Oturum: 1, Yenile: "m1.0011223344556677.abc"},
		&MasaBilet{Istek: "mb1", Bilet: "m1.x.y", SureSn: 600, Gecerlilik: time.Date(2026, 11, 29, 12, 10, 0, 0, time.UTC)},
		&MasaBilet{Istek: "mb3", Hata: HataMasaYok},
		&MasaBiletIptal{Oturum: 3},
	} {
		veri, err := Kodla(m)
		if err != nil {
			t.Fatal(err)
		}
		geri, err := Coz(veri)
		if err != nil {
			t.Fatalf("%s cozulemedi: %v", m.MesajTuru(), err)
		}
		if !reflect.DeepEqual(m, geri) {
			t.Fatalf("gidis-donus farkli: %#v %#v", m, geri)
		}
	}
	veri, _ := Kodla(&MasaBiletIste{Istek: "mb1", Oturum: 1})
	if string(veri) != `{"t":"masa_bilet_iste","istek":"mb1","oturum":1}` {
		t.Fatalf("masa_bilet_iste bicimi: %s", veri)
	}
	veri, _ = Kodla(&MasaBilet{Istek: "mb1", Hata: HataMasaKapali})
	if string(veri) != `{"t":"masa_bilet","istek":"mb1","hata":"masa_kapali"}` {
		t.Fatalf("hatali masa_bilet bos alan yazmamali: %s", veri)
	}
}

// TestMasaBilgisiBicimi (Asama 7.5): eski merkez/ajan uyumu. Alan yoksa
// bilgi sorunsuz cozulur ve bos alan yazilmaz; varsa butun alt alanlar
// (false da) yazilir; eski bicimde cozulen bilgi (alan tanimayan merkez)
// diger alanlari kaybetmez.
func TestMasaBilgisiBicimi(t *testing.T) {
	var b Bilgi
	if err := json.Unmarshal([]byte(`{"os":"windows","kullanici":"deniz"}`), &b); err != nil || b.Masa != nil {
		t.Fatalf("masa alansiz bilgi: %#v %v", b, err)
	}
	ham, _ := json.Marshal(Bilgi{OS: "windows"})
	if strings.Contains(string(ham), "masa") {
		t.Fatalf("bos masa yazilmamali: %s", ham)
	}
	b = Bilgi{OS: "windows", Kullanici: "deniz", Masa: &MasaBilgisi{Acik: true, Dinleme: true, Durum: MasaDurumDinliyor}}
	ham, _ = json.Marshal(b)
	if !strings.Contains(string(ham), `"masa":{"acik":true,"dinleme":true,"pencere":false,"mikrofon":false,"durum":"dinliyor"}`) {
		t.Fatalf("masa bicimi: %s", ham)
	}
	var geri Bilgi
	if err := json.Unmarshal(ham, &geri); err != nil || geri.Masa == nil || !geri.Masa.Esit(*b.Masa) {
		t.Fatalf("gidis-donus: %#v %v", geri.Masa, err)
	}
	// Alani tanimayan (eski) merkez: bilinmeyen alan atilir, digerleri kalir.
	var eski struct {
		OS        string `json:"os"`
		Kullanici string `json:"kullanici"`
	}
	if err := json.Unmarshal(ham, &eski); err != nil || eski.OS != "windows" || eski.Kullanici != "deniz" {
		t.Fatalf("eski merkez cozumu: %#v %v", eski, err)
	}
	// Merhaba cercevesi icinde de gidis-donus.
	veri, err := Kodla(&Merhaba{Surum: "0.4.5", Protokol: 1, Bilgi: b})
	if err != nil {
		t.Fatal(err)
	}
	m, err := Coz(veri)
	if err != nil {
		t.Fatal(err)
	}
	if mm, ok := m.(*Merhaba); !ok || mm.Bilgi.Masa == nil || !mm.Bilgi.Masa.Dinleme {
		t.Fatalf("merhaba: %#v", m)
	}
	ham, _ = json.Marshal(MasaBilgisi{})
	if string(ham) != `{"acik":false,"dinleme":false,"pencere":false,"mikrofon":false}` {
		t.Fatalf("kapali masa bicimi: %s", ham)
	}
}

// TestMasaBilgisiMikrofon (2026-12-01): mikrofon listesi, kullanilan aygit,
// yedek ve sessizlik alanlari eklemedir (bos/false iken yazilmaz); Esit
// dilimi icerikle karsilastirir.
func TestMasaBilgisiMikrofon(t *testing.T) {
	b := MasaBilgisi{Acik: true, Dinleme: true, Durum: MasaDurumMikrofonSessiz, MikrofonAdi: "Mikrofon Dizisi", MikrofonSessiz: true,
		Mikrofonlar: []MikrofonBilgisi{{Ad: "Mikrofon Dizisi", Kimlik: "{0.0.1.00000000}.{a}", Varsayilan: true}, {Ad: "Mikrofon (C920)", Kimlik: "{0.0.1.00000000}.{b}"}}}
	ham, _ := json.Marshal(b)
	for _, p := range []string{`"mikrofonlar":[{"ad":"Mikrofon Dizisi","kimlik":"{0.0.1.00000000}.{a}","varsayilan":true},{"ad":"Mikrofon (C920)","kimlik":"{0.0.1.00000000}.{b}"}]`,
		`"mikrofon_adi":"Mikrofon Dizisi"`, `"mikrofon_sessiz":true`, `"durum":"mikrofon_sessiz"`} {
		if !strings.Contains(string(ham), p) {
			t.Fatalf("%s yok: %s", p, ham)
		}
	}
	if strings.Contains(string(ham), "mikrofon_yedek") {
		t.Fatalf("false yedek yazilmamali: %s", ham)
	}
	var geri MasaBilgisi
	if err := json.Unmarshal(ham, &geri); err != nil || !geri.Esit(b) || !b.Esit(geri) {
		t.Fatalf("gidis-donus: %#v %v", geri, err)
	}
	c := b
	c.Mikrofonlar = append([]MikrofonBilgisi(nil), b.Mikrofonlar...)
	c.Mikrofonlar[1].Varsayilan = true
	if b.Esit(c) {
		t.Fatal("liste icerigi farkli ama esit")
	}
	c = b
	c.MikrofonSessiz = false
	if b.Esit(c) {
		t.Fatal("sessizlik farkli ama esit")
	}
	if !(MasaBilgisi{Acik: true}).Esit(MasaBilgisi{Acik: true, Mikrofonlar: []MikrofonBilgisi{}}) {
		t.Fatal("bos ve nil liste esit olmali")
	}
	// Alani tanimayan (eski) konsol/merkez: eski alanlar okunur.
	var eski struct {
		Durum   string `json:"durum"`
		Dinleme bool   `json:"dinleme"`
	}
	if err := json.Unmarshal(ham, &eski); err != nil || !eski.Dinleme || eski.Durum != MasaDurumMikrofonSessiz {
		t.Fatalf("eski cozum: %#v %v", eski, err)
	}
}
