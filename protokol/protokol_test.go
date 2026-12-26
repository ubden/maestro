package protokol

import (
	"encoding/json"
	"errors"
	"reflect"
	"strings"
	"testing"
)

func TestKodlaCozGidisDonus(t *testing.T) {
	mesajlar := []Mesaj{
		&Merhaba{Surum: "1.2.3", Protokol: ProtokolSurumu, Bilgi: Bilgi{
			OS: "windows", Arch: "amd64", Host: "DESKTOP-1", Kullanici: "deniz",
			Yetenekler: []string{YetenekKabuk, YetenekWol},
			Ag:         []AgArayuzu{{Ad: "Ethernet", Mac: "aa:bb:cc:dd:ee:ff", IP: "192.168.1.20", CIDR: "192.168.1.0/24"}},
		}},
		&Cikti{Gorev: "g_0123456789ab", Akis: AkisOut, Veri: "merhaba dünya\nığüşöç \"tırnak\" \u0000"},
		&Bitti{Gorev: "g_0123456789ab", Kod: 3, Hata: ""},
		&Bitti{Gorev: "g_0123456789ab", Kod: -1, Hata: HataZamanAsimi},
		&Bitti{Gorev: "g_0123456789ab", Kod: 0, Sonuc: json.RawMessage(`{"ayakta":true,"ms":12}`)},
		&Nabiz{},
		&Nabiz{Yuk: &NabizYuku{GorevSayisi: 2}},
		&Hosgeldin{AjanID: "aj_0123456789ab", Ad: "Ev PC", SunucuSurum: "gelistirme", NabizSn: 20},
		&GorevMesaji{Gorev: "g_0123456789ab", Tur: TurKabuk, Arg: json.RawMessage(`{"komut":"echo 1"}`), ZamanAsimiSn: 60},
		&IptalMesaji{Gorev: "g_0123456789ab"},
	}
	for _, m := range mesajlar {
		veri, err := Kodla(m)
		if err != nil {
			t.Fatalf("%s kodlanamadi: %v", m.MesajTuru(), err)
		}
		var ham map[string]any
		if err := json.Unmarshal(veri, &ham); err != nil {
			t.Fatalf("%s gecerli JSON degil: %v (%s)", m.MesajTuru(), err, veri)
		}
		if ham["t"] != m.MesajTuru() {
			t.Fatalf("t alani yanlis: %v, beklenen %s", ham["t"], m.MesajTuru())
		}
		geri, err := Coz(veri)
		if err != nil {
			t.Fatalf("%s cozulemedi: %v", m.MesajTuru(), err)
		}
		if !reflect.DeepEqual(m, geri) {
			t.Fatalf("gidis-donus farkli:\n giden %#v\n donen %#v", m, geri)
		}
	}
}

func TestKodlaAlanAdlari(t *testing.T) {
	// Tel uzerindeki alan adlari PROTOKOL.md ile ayni olmali.
	denemeler := []struct {
		m        Mesaj
		beklenen string
	}{
		{&Nabiz{}, `{"t":"nabiz"}`},
		{&Bitti{Gorev: "g_1", Kod: 0}, `{"t":"bitti","gorev":"g_1","kod":0,"hata":""}`},
		{&Cikti{Gorev: "g_1", Akis: "err", Veri: "x"}, `{"t":"cikti","gorev":"g_1","akis":"err","veri":"x"}`},
		{&IptalMesaji{Gorev: "g_1"}, `{"t":"iptal","gorev":"g_1"}`},
		{&Hosgeldin{AjanID: "aj_1", Ad: "a", SunucuSurum: "s", NabizSn: 20}, `{"t":"hosgeldin","ajan_id":"aj_1","ad":"a","sunucu_surum":"s","nabiz_sn":20}`},
		{&GorevMesaji{Gorev: "g_1", Tur: "yokla", Arg: json.RawMessage(`{"adres":"a"}`), ZamanAsimiSn: 5}, `{"t":"gorev","gorev":"g_1","tur":"yokla","arg":{"adres":"a"},"zaman_asimi_sn":5}`},
	}
	for _, d := range denemeler {
		veri, err := Kodla(d.m)
		if err != nil {
			t.Fatal(err)
		}
		if string(veri) != d.beklenen {
			t.Errorf("kodlama farkli:\n gelen    %s\n beklenen %s", veri, d.beklenen)
		}
	}
	veri, _ := Kodla(&Merhaba{Protokol: 1})
	for _, alan := range []string{`"surum"`, `"protokol":1`, `"bilgi"`, `"os"`, `"arch"`, `"host"`, `"kullanici"`, `"yetenekler"`, `"ag"`} {
		if !strings.Contains(string(veri), alan) {
			t.Errorf("merhaba cercevesinde %s yok: %s", alan, veri)
		}
	}
}

func TestCozBilinmeyenTur(t *testing.T) {
	_, err := Coz([]byte(`{"t":"gelecekten","x":1}`))
	if !errors.Is(err, ErrBilinmeyenTur) {
		t.Fatalf("bilinmeyen tur icin ErrBilinmeyenTur beklenirdi, gelen: %v", err)
	}
	if _, err := Coz([]byte(`{"x":1}`)); !errors.Is(err, ErrBilinmeyenTur) {
		t.Fatalf("t alani olmayan cerceve bilinmeyen sayilmali, gelen: %v", err)
	}
	if _, err := Coz([]byte(`bozuk`)); err == nil || errors.Is(err, ErrBilinmeyenTur) {
		t.Fatalf("bozuk JSON ayri bir hata vermeli, gelen: %v", err)
	}
	if _, err := Coz([]byte(`{"t":"bitti","kod":"metin"}`)); err == nil {
		t.Fatal("yanlis tipli alan hata vermeli")
	}
}

func TestCozFazlaAlanYokSayilir(t *testing.T) {
	m, err := Coz([]byte(`{"t":"nabiz","yuk":{"gorev_sayisi":3,"yeni_alan":true},"baska":"x"}`))
	if err != nil {
		t.Fatal(err)
	}
	n, ok := m.(*Nabiz)
	if !ok || n.Yuk == nil || n.Yuk.GorevSayisi != 3 {
		t.Fatalf("nabiz yanlis cozuldu: %#v", m)
	}
}

func TestKodlaBosMesaj(t *testing.T) {
	if _, err := Kodla(nil); err == nil {
		t.Fatal("nil mesaj hata vermeli")
	}
}

func TestAsama2AlanAdlari(t *testing.T) {
	evet, maliyet := true, 0.25
	denemeler := []struct {
		v        any
		beklenen string
	}{
		{AgArayuzu{Ad: "Ethernet", Mac: "aa:bb:cc:dd:ee:ff", IP: "192.168.1.2", CIDR: "192.168.1.0/24", Kablolu: &evet},
			`{"ad":"Ethernet","mac":"aa:bb:cc:dd:ee:ff","ip":"192.168.1.2","cidr":"192.168.1.0/24","kablolu":true}`},
		{AgArayuzu{Ad: "x"}, `{"ad":"x","mac":"","ip":"","cidr":""}`},
		{UyanmaBilgisi{HizliBaslatma: &evet, Uyandiranlar: []string{}}, `{"hizli_baslatma":true,"uyandiranlar":[]}`},
		{UyanmaBilgisi{Arayuzler: []ArayuzUyanma{{Ad: "eth0", Durum: "enabled"}}}, `{"arayuzler":[{"ad":"eth0","durum":"enabled"}]}`},
		{ClaudeArg{Istem: "i", Dizin: "d", Model: "m", EkArg: []string{"a"}, Devam: "o", IzinModu: "plan"},
			`{"istem":"i","dizin":"d","model":"m","ek_arg":["a"],"devam":"o","izin_modu":"plan"}`},
		{ClaudeSonuc{Oturum: "o", SureMs: 5, Tur: 2, MaliyetUSD: &maliyet, Sonuc: "s"}, `{"oturum":"o","sure_ms":5,"tur":2,"maliyet_usd":0.25,"sonuc":"s"}`},
		{DosyaYukleArg{Yol: "y", URL: "u", TekSiniri: 9}, `{"yol":"y","url":"u","tek_siniri":9}`},
		{DosyaYukleArg{Yol: "y", Boyut: 10, ParcaBoyutu: 4, ToplamParca: 3, Parcalar: []ParcaAdresi{{No: 2, URL: "u2"}}},
			`{"yol":"y","boyut":10,"parca_boyutu":4,"toplam_parca":3,"parcalar":[{"no":2,"url":"u2"}]}`},
		{DosyaYukleSonuc{Ad: "a", Boyut: 1, Sha256: "h", Etiketler: []ParcaEtiketi{{No: 1, ETag: `"e"`}}}, `{"ad":"a","boyut":1,"sha256":"h","etiketler":[{"no":1,"etag":"\"e\""}]}`},
		{DosyaIndirArg{URL: "u", Yol: "masaustu", Ad: "a", Sha256: "h", UstuneYaz: true, Ac: true}, `{"url":"u","yol":"masaustu","ad":"a","sha256":"h","ustune_yaz":true,"ac":true}`},
		{DosyaIndirSonuc{Yol: "y", Ad: "a", Boyut: 1, Sha256: "h", Acilamadi: "n"}, `{"yol":"y","ad":"a","boyut":1,"sha256":"h","acilamadi":"n"}`},
	}
	for _, d := range denemeler {
		ham, err := json.Marshal(d.v)
		if err != nil || string(ham) != d.beklenen {
			t.Errorf("%T:\n gelen    %s\n beklenen %s", d.v, ham, d.beklenen)
		}
	}
	if VarsayilanZamanAsimi(TurClaude) != 1800 || VarsayilanZamanAsimi(TurKabuk) != 600 || VarsayilanZamanAsimi(TurDosyaYukle) != 14400 {
		t.Fatal("varsayilan zaman asimlari yanlis")
	}
	// Eski ajanin bilgisi (kablolu/uyanma yok) sorunsuz cozulur.
	var b Bilgi
	if err := json.Unmarshal([]byte(`{"os":"linux","ag":[{"ad":"eth0","mac":"m","ip":"i","cidr":"c"}]}`), &b); err != nil || b.Ag[0].Kablolu != nil || b.Uyanma != nil {
		t.Fatalf("eski bilgi: %#v %v", b, err)
	}
}

func TestGorevArgumanlari(t *testing.T) {
	var k KabukArg
	if err := json.Unmarshal([]byte(`{"komut":"dir","kabuk":"cmd","dizin":"C:\\"}`), &k); err != nil {
		t.Fatal(err)
	}
	if k.Komut != "dir" || k.Kabuk != KabukCmd || k.Dizin != `C:\` {
		t.Fatalf("kabuk argumani yanlis: %#v", k)
	}
	ham, _ := json.Marshal(YoklaSonuc{Ayakta: true, Ms: 7})
	if string(ham) != `{"ayakta":true,"ms":7}` {
		t.Fatalf("yokla sonucu: %s", ham)
	}
	ham, _ = json.Marshal(DosyaBulSonuc{Dosyalar: []Dosya{{Yol: "/a", Boyut: 1, Degisim: "2026-01-01T00:00:00Z"}}})
	if string(ham) != `{"dosyalar":[{"yol":"/a","boyut":1,"degisim":"2026-01-01T00:00:00Z"}]}` {
		t.Fatalf("dosya_bul sonucu: %s", ham)
	}
}

func TestAsama4Cerceveleri(t *testing.T) {
	m := &GuncellemeVar{Surum: "0.4.0", Sira: 1764400000}
	veri, err := Kodla(m)
	if err != nil || string(veri) != `{"t":"guncelleme_var","surum":"0.4.0","sira":1764400000}` {
		t.Fatalf("guncelleme_var: %s %v", veri, err)
	}
	geri, err := Coz(veri)
	if err != nil || !reflect.DeepEqual(geri, m) {
		t.Fatalf("gidis donus: %#v %v", geri, err)
	}
	// Eski bilgi (guncelleme alani yok) ve yeni bilgi sorunsuz cozulur.
	var b Bilgi
	if err := json.Unmarshal([]byte(`{"os":"windows","guncelleme":{"kip":"servis","durum":"guncel","kabul_sira":5}}`), &b); err != nil || b.Guncelleme == nil || b.Guncelleme.KabulSira != 5 {
		t.Fatalf("bilgi.guncelleme: %#v %v", b, err)
	}
	ham, _ := json.Marshal(Bilgi{OS: "linux"})
	if strings.Contains(string(ham), "guncelleme") {
		t.Fatalf("bos guncelleme yazilmamali: %s", ham)
	}
	ham, _ = json.Marshal(GuncelleArg{Simdi: true, Sira: 7})
	if string(ham) != `{"simdi":true,"sira":7}` {
		t.Fatalf("guncelle arg: %s", ham)
	}
	ham, _ = json.Marshal(GuncelleSonuc{Durum: GuncellemeGuncel, Surum: "0.4.0"})
	if string(ham) != `{"durum":"guncel","surum":"0.4.0"}` {
		t.Fatalf("guncelle sonuc: %s", ham)
	}
}
