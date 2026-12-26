package protokol

import (
	"bytes"
	"encoding/json"
	"reflect"
	"testing"
)

func TestAsama3MesajlariGidisDonus(t *testing.T) {
	kilitli := true
	for _, m := range []Mesaj{
		&Veda{Neden: VedaUyku},
		&BilgiMesaji{Bilgi: Bilgi{OS: "windows", Yetenekler: []string{"kabuk", "oturum"}, Ag: []AgArayuzu{}, Kilitli: &kilitli,
			Oturumlar: []OturumOzeti{{Kimlik: 2, Kullanici: "deniz", Etkin: true, Konsol: true, Kilitli: true, Yardimci: true}}}},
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
	veri, _ := Kodla(&Veda{Neden: VedaKapanis})
	if string(veri) != `{"t":"veda","neden":"kapanis"}` {
		t.Fatalf("veda bicimi: %s", veri)
	}
	// Konsol kipindeki bilgi (kilit ve oturum yok) eski bicimle aynidir.
	ham, _ := json.Marshal(Bilgi{OS: "linux"})
	if bytes.Contains(ham, []byte("kilitli")) || bytes.Contains(ham, []byte("oturumlar")) {
		t.Fatalf("bos alanlar yazilmamali: %s", ham)
	}
	// Servis kipinde oturum yoksa bos liste yazilir.
	ham, _ = json.Marshal(Bilgi{Oturumlar: []OturumOzeti{}})
	if !bytes.Contains(ham, []byte(`"oturumlar":[]`)) {
		t.Fatalf("bos oturum listesi yazilmali: %s", ham)
	}
	ham, _ = json.Marshal(KabukArg{Komut: "x", Sistem: true, Oturum: "deniz"})
	if string(ham) != `{"komut":"x","oturum":"deniz","sistem":true}` {
		t.Fatalf("kabuk argumani: %s", ham)
	}
}

func TestDurdurmaOzeti(t *testing.T) {
	tuz := []byte("0123456789abcdef")
	a, err := DurdurmaOzeti("ABCD-EFGH", tuz, 1000)
	if err != nil || len(a) != 32 {
		t.Fatalf("ozet: %v %d", err, len(a))
	}
	// Duzleme: kucuk harf, tire, bosluk, O->0, I/L->1.
	b, _ := DurdurmaOzeti(" abcd efgh ", tuz, 1000)
	if !bytes.Equal(a, b) {
		t.Fatal("duzlenmis kod ayni ozeti vermeli")
	}
	c, _ := DurdurmaOzeti("ABCD-EFGJ", tuz, 1000)
	d, _ := DurdurmaOzeti("ABCD-EFGH", []byte("baska-tuz-baska!"), 1000)
	e, _ := DurdurmaOzeti("ABCD-EFGH", tuz, 1001)
	if bytes.Equal(a, c) || bytes.Equal(a, d) || bytes.Equal(a, e) {
		t.Fatal("kod, tuz ya da yineleme degisince ozet degismeli")
	}
	if KodDuzle("o1-il") != "0111" {
		t.Fatalf("KodDuzle: %q", KodDuzle("o1-il"))
	}
	if _, err := DurdurmaOzeti("X", tuz, 0); err == nil {
		t.Fatal("yineleme 0 reddedilmeli")
	}
}
