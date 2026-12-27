package kumanda

import (
	"context"
	"strings"
	"testing"
	"time"

	"github.com/ubden/maestro/ajan/oge"
	"github.com/ubden/maestro/protokol"
)

const defter, gezgin = "0x1001", "0x2002"

func ogeli(t *testing.T) *sinama {
	t.Helper()
	sn := yeni(t)
	b := func(x int) protokol.Dikdortgen {
		return protokol.Dikdortgen{Sol: x, Ust: 300, Genislik: 80, Yukseklik: 20}
	}
	sn.s.OgeListesi = map[string][]oge.Ham{
		defter: {
			{Anahtar: "1", Tur: oge.TurDugme, Ad: "Kaydet", Etkin: true, Basilir: true, Bolge: b(300)},
			{Anahtar: "2", Tur: oge.TurAlan, Ad: "Ad", Etkin: true, Degerli: true, Odaklanir: true, Deger: "eski", Bolge: b(400)},
			{Anahtar: "3", Tur: oge.TurAlan, Ad: "Parola", Etkin: true, Degerli: true, Parola: true, Odaklanir: true, Deger: "gizli-deger", Bolge: b(500)},
			{Anahtar: "4", Tur: oge.TurDugme, Ad: "Gönder", Etkin: true, Basilir: true, Bolge: b(600)},
			{Anahtar: "5", Tur: oge.TurDugme, Ad: "Tamam", Etkin: false, Basilir: true, Bolge: b(700)},
			{Anahtar: "6", Tur: oge.TurMetin, Ad: "Eski çizim", Etkin: true, Bolge: b(800)},
			{Anahtar: "7", Tur: oge.TurBelge, Ad: "Metin düzenleyici", Etkin: true, Odaklanir: true, Bolge: b(900)},
			{Anahtar: "8", Tur: oge.TurDugme, Ad: "Seç", Etkin: true, Basilir: true, Bolge: b(1000)},
			{Anahtar: "9", Tur: oge.TurDugme, Ad: "Seç", Etkin: true, Basilir: true, Bolge: b(1100)},
		},
		gezgin: {{Anahtar: "1", Tur: oge.TurOnayKutusu, Ad: "Gizli ögeler", Etkin: true, Isaretli: true, Bolge: protokol.Dikdortgen{Sol: -1700, Ust: 200, Genislik: 90, Yukseklik: 20}}},
	}
	return sn
}

func (sn *sinama) oku(a protokol.OgelerArg) protokol.OgelerSonuc {
	sn.t.Helper()
	r := sn.calistir(protokol.TurOgeler, a)
	if r.kod != 0 {
		sn.t.Fatalf("ögeler: %+v", r)
	}
	return coz[protokol.OgelerSonuc](sn.t, r.sonuc)
}

func (sn *sinama) adimlar(a protokol.AdimlarArg) (cagriSonucu, protokol.AdimlarSonuc) {
	sn.t.Helper()
	r := sn.calistir(protokol.TurAdimlar, a)
	return r, coz[protokol.AdimlarSonuc](sn.t, r.sonuc)
}

func no(t *testing.T, s protokol.OgelerSonuc, ad string) int {
	t.Helper()
	for _, o := range s.Ogeler {
		if o.Ad == ad {
			return o.No
		}
	}
	t.Fatalf("%q listede yok: %+v", ad, s.Ogeler)
	return 0
}

func TestOgelerNumaraKaliciParolaGizli(t *testing.T) {
	sn := ogeli(t)
	s := sn.oku(protokol.OgelerArg{})
	if s.Toplam != 9 || s.Pencere == nil || s.Pencere.Tutamac != defter {
		t.Fatalf("%+v", s)
	}
	for _, o := range s.Ogeler {
		if strings.Contains(o.Deger, "gizli") || o.Ad == "Parola" && (o.Deger != "" || len(o.Islemler) != 0) {
			t.Fatalf("parola alanı: %+v", o)
		}
	}
	ilk := no(t, s, "Kaydet")
	sn.s.mu.Lock()
	sn.s.OgeListesi[defter] = append([]oge.Ham{{Anahtar: "0", Tur: oge.TurDugme, Ad: "Yeni", Etkin: true, Basilir: true, Bolge: protokol.Dikdortgen{Sol: 1, Ust: 1, Genislik: 5, Yukseklik: 5}}}, sn.s.OgeListesi[defter]...)
	sn.s.mu.Unlock()
	if iki := sn.oku(protokol.OgelerArg{}); no(t, iki, "Kaydet") != ilk || no(t, iki, "Yeni") == ilk {
		t.Fatal("numara değişmemeli")
	}
	if a := sn.oku(protokol.OgelerArg{Ara: "KAYDET"}); len(a.Ogeler) != 1 {
		t.Fatalf("arama: %+v", a)
	}
	if a := sn.oku(protokol.OgelerArg{EnCok: 2}); len(a.Ogeler) != 2 || !a.Kesildi || a.Toplam != 10 {
		t.Fatalf("sınır: %+v", a)
	}
	if len(sn.s.Kayitlar()) != 0 {
		t.Fatalf("okumak girdi vermemeli: %v", sn.s.Kayitlar())
	}
}

func TestAdimlarOgeyleImlecOynatmaz(t *testing.T) {
	sn := ogeli(t)
	s := sn.oku(protokol.OgelerArg{})
	r, a := sn.adimlar(protokol.AdimlarArg{Adimlar: []protokol.Adim{
		{Is: protokol.AdimYaz, Oge: no(t, s, "Ad"), Metin: "çok gizli metin"},
		{Is: protokol.AdimBas, Ad: "kaydet"},
		{Is: protokol.AdimBekle, Kosul: protokol.BekleVar, Ad: "Tamam"},
	}, Ogeler: true})
	if r.kod != 0 || len(a.Adimlar) != 3 || a.Adimlar[0].Yontem != oge.YontemDeger || !strings.Contains(a.Adimlar[0].Not, "doğrulandı") {
		t.Fatalf("%+v %+v", r, a)
	}
	if len(sn.kayitlar("fare")) != 0 || len(sn.kayitlar("klavye")) != 0 || len(sn.kayitlar("oge bas")) != 1 {
		t.Fatalf("%v", sn.s.Kayitlar())
	}
	if a.Ogeler == nil || len(a.Ogeler.Ogeler) == 0 {
		t.Fatal("sondaki ögeler gelmeli")
	}
	if g := sn.gunluk.String(); strings.Contains(g, "çok gizli") || !strings.Contains(g, "metin gizli") {
		t.Fatalf("günlük: %s", g)
	}
	sn.mu.Lock()
	defer sn.mu.Unlock()
	for _, d := range sn.durum {
		if strings.Contains(d.Ozet, "çok gizli") {
			t.Fatal("durumda metin")
		}
	}
}

func TestAdimlarIlkHatadaDurur(t *testing.T) {
	for _, d := range []struct {
		ad   string
		a    protokol.Adim
		hata string
	}{
		{"kapalı düğme", protokol.Adim{Is: protokol.AdimBas, Ad: "Tamam"}, protokol.HataOgeIslem},
		{"parola", protokol.Adim{Is: protokol.AdimYaz, Ad: "Parola", Metin: "x"}, protokol.HataOgeParola},
		{"iki aday", protokol.Adim{Is: protokol.AdimBas, Ad: "Seç"}, protokol.HataCokOge},
		{"okunmamış numara", protokol.Adim{Is: protokol.AdimBas, Oge: 999999}, protokol.HataOgeYok},
		{"riskli", protokol.Adim{Is: protokol.AdimBas, Ad: "Gönder"}, protokol.HataOnayGerek},
	} {
		sn := ogeli(t)
		r, a := sn.adimlar(protokol.AdimlarArg{Adimlar: []protokol.Adim{d.a, {Is: protokol.AdimBas, Ad: "Kaydet"}}})
		if r.hata != d.hata || len(a.Adimlar) != 1 || a.Istenen != 2 || len(sn.s.Kayitlar()) != 0 {
			t.Errorf("%s: %+v %+v %v", d.ad, r, a, sn.s.Kayitlar())
		}
		if d.hata == protokol.HataCokOge && len(a.Adimlar[0].Adaylar) != 2 {
			t.Errorf("adaylar: %+v", a.Adimlar[0])
		}
	}
}

func TestAdimlarBozukAdimHicBaslamaz(t *testing.T) {
	for _, a := range []protokol.Adim{
		{Is: "uc"}, {Is: protokol.AdimBas}, {Is: protokol.AdimTikla}, {Is: protokol.AdimKaydir}, {Is: protokol.AdimOdakla},
		{Is: protokol.AdimBekle, Kosul: "?"}, {Is: protokol.AdimBekle, Kosul: protokol.BekleSure, Ms: 999999},
		{Is: protokol.AdimTus, Tuslar: []string{"win+l"}}, {Is: protokol.AdimYaz, Metin: strings.Repeat("a", protokol.EnCokAdimMetni+1)},
	} {
		sn := ogeli(t)
		r := sn.calistir(protokol.TurAdimlar, protokol.AdimlarArg{Adimlar: []protokol.Adim{{Is: protokol.AdimBas, Ad: "Kaydet"}, a}})
		if r.hata == "" || !strings.Contains(r.err, "2. adım") || len(sn.s.Kayitlar()) != 0 {
			t.Errorf("%+v: %+v %v", a, r, sn.s.Kayitlar())
		}
	}
	sn := ogeli(t)
	if r := sn.calistir(protokol.TurAdimlar, protokol.AdimlarArg{Adimlar: make([]protokol.Adim, protokol.EnCokAdim+1)}); r.hata != protokol.HataSinirAsildi {
		t.Fatalf("%+v", r)
	}
}

func TestAdimlarRiskliYalnizOnayliVeAdiyla(t *testing.T) {
	sn := ogeli(t)
	n := no(t, sn.oku(protokol.OgelerArg{}), "Gönder")
	r, _ := sn.adimlar(protokol.AdimlarArg{Onayli: true, Adimlar: []protokol.Adim{{Is: protokol.AdimBas, Oge: n}}})
	if r.hata != protokol.HataOnayGerek || !strings.Contains(r.err, "adı da yazılmalı") {
		t.Fatalf("adsız: %+v", r)
	}
	if r, _ = sn.adimlar(protokol.AdimlarArg{Onayli: true, Adimlar: []protokol.Adim{{Is: protokol.AdimBas, Oge: n, Ad: "Kaydet"}}}); r.hata != protokol.HataOgeYok {
		t.Fatalf("yanlış ad: %+v", r)
	}
	if len(sn.s.Kayitlar()) != 0 {
		t.Fatalf("%v", sn.s.Kayitlar())
	}
	if r, _ = sn.adimlar(protokol.AdimlarArg{Onayli: true, Adimlar: []protokol.Adim{{Is: protokol.AdimBas, Oge: n, Ad: "Gönder"}}}); r.kod != 0 || len(sn.kayitlar("oge bas")) != 1 {
		t.Fatalf("onaylı: %+v", r)
	}
}

// Maestro kendi onay yuzeyine ogeyle de basamaz; yukseltilmis pencereye de.
func TestAdimlarKorunanVeYukseltilmis(t *testing.T) {
	sn := ogeli(t)
	masaEkle(sn, false)
	sn.s.mu.Lock()
	sn.s.OgeListesi["0x7007"] = []oge.Ham{{Anahtar: "1", Tur: oge.TurDugme, Ad: "Onayla", Etkin: true, Basilir: true, Bolge: protokol.Dikdortgen{Sol: 900, Ust: 1150, Genislik: 80, Yukseklik: 20}}}
	sn.s.OgeListesi["0x3003"] = []oge.Ham{{Anahtar: "1", Tur: oge.TurDugme, Ad: "Evet", Etkin: true, Basilir: true, Bolge: protokol.Dikdortgen{Sol: 1600, Ust: 950, Genislik: 80, Yukseklik: 20}}}
	sn.s.mu.Unlock()
	for tutamac, d := range map[string][2]string{"0x7007": {"Onayla", protokol.HataKorunanPencere}, "0x3003": {"Evet", protokol.HataYukseltilmis}} {
		r, _ := sn.adimlar(protokol.AdimlarArg{PencereSecici: protokol.PencereSecici{Tutamac: tutamac}, Adimlar: []protokol.Adim{{Is: protokol.AdimBas, Ad: d[0]}}})
		if r.hata != d[1] {
			t.Errorf("%s: %+v", tutamac, r)
		}
	}
	// Windows yukseltilmis pencerenin ogelerini hic gostermez: nedeni soylenir,
	// beklenmez ve "kayboldu" sayilmaz.
	sn.s.mu.Lock()
	delete(sn.s.OgeListesi, "0x3003")
	sn.s.mu.Unlock()
	cmd := protokol.PencereSecici{Tutamac: "0x3003"}
	if s := sn.oku(protokol.OgelerArg{PencereSecici: cmd}); s.Toplam != 0 || !strings.Contains(s.Not, "yükseltilmiş") {
		t.Errorf("not: %+v", s)
	}
	for _, a := range []protokol.Adim{
		{Is: protokol.AdimBas, Ad: "Evet"},
		{Is: protokol.AdimBekle, Kosul: protokol.BekleVar, Ad: "Evet"},
		{Is: protokol.AdimBekle, Kosul: protokol.BekleYok, Ad: "Evet"},
	} {
		if r, s := sn.adimlar(protokol.AdimlarArg{PencereSecici: cmd, Adimlar: []protokol.Adim{a}}); r.hata != protokol.HataYukseltilmis || s.SureMs != 0 {
			t.Errorf("%s %s: %+v, %d ms", a.Is, a.Kosul, r, s.SureMs)
		}
	}
	// Kok pencere ogesi basligiyla gelir: baslikla beklenebilir.
	sn.s.mu.Lock()
	sn.s.OgeListesi["0x3003"] = []oge.Ham{{Anahtar: "0", Tur: oge.TurPencere, Ad: "Kurulum", Etkin: true, Bolge: protokol.Dikdortgen{Sol: 1500, Ust: 900, Genislik: 400, Yukseklik: 200}}}
	sn.s.mu.Unlock()
	for _, d := range []struct{ kosul, ad, hata string }{
		{protokol.BekleVar, "Kurulum", ""}, {protokol.BekleYok, "Kurulum", protokol.HataOgeYok},
		{protokol.BekleVar, "Evet", protokol.HataYukseltilmis}, {protokol.BekleYok, "Evet", protokol.HataYukseltilmis},
	} {
		if r, _ := sn.adimlar(protokol.AdimlarArg{PencereSecici: cmd, Adimlar: []protokol.Adim{{Is: protokol.AdimBekle, Kosul: d.kosul, Ad: d.ad, Ms: 300}}}); r.hata != d.hata {
			t.Errorf("%s %s: %+v", d.kosul, d.ad, r)
		}
	}
	if len(sn.s.Kayitlar()) != 0 {
		t.Fatalf("%v", sn.s.Kayitlar())
	}
	sn2 := ogeli(t)
	sn2.s.Kilitli = true
	if r, _ := sn2.adimlar(protokol.AdimlarArg{Adimlar: []protokol.Adim{{Is: protokol.AdimBas, Ad: "Kaydet"}}}); r.hata != protokol.HataOturumKilitli {
		t.Fatalf("kilitli: %+v", r)
	}
}

func TestAdimlarSahibiEtkinken(t *testing.T) {
	arka := protokol.PencereSecici{Tutamac: gezgin}
	isaretle := protokol.Adim{Is: protokol.AdimIsaretle, Ad: "Gizli ögeler"}
	bekle := protokol.Adim{Is: protokol.AdimBekle, Kosul: protokol.BekleSure, Ms: 1}
	kur := func(onde string) *sinama {
		sn := ogeli(t)
		// Ilk is yapilinca sahibi klavyeye dokunur.
		sn.s.OgeKancasi = func(string, oge.Ham, string) { time.Sleep(time.Millisecond); sn.s.KullaniciKlavye() }
		return sn
	}
	// Sahibi on plandaki baska pencerede: arkadaki is surer.
	sn := kur(defter)
	r, _ := sn.adimlar(protokol.AdimlarArg{PencereSecici: arka, Adimlar: []protokol.Adim{isaretle, bekle, {Is: protokol.AdimKaldir, Ad: "Gizli ögeler"}}})
	if r.kod != 0 || len(sn.kayitlar("oge isaret")) != 2 || len(sn.kayitlar("odakla")) != 0 {
		t.Fatalf("arkada: %+v %v", r, sn.s.Kayitlar())
	}
	// Ayni pencerede ya da girdi gerekirken: durur.
	sn = kur(defter)
	if r, _ = sn.adimlar(protokol.AdimlarArg{Adimlar: []protokol.Adim{{Is: protokol.AdimBas, Ad: "Kaydet"}, {Is: protokol.AdimBas, Ad: "Kaydet"}}}); r.hata != protokol.HataKullaniciEtkin || len(sn.kayitlar("oge bas")) != 1 {
		t.Fatalf("önde: %+v %v", r, sn.s.Kayitlar())
	}
	sn = kur(defter)
	if r, _ = sn.adimlar(protokol.AdimlarArg{PencereSecici: arka, Adimlar: []protokol.Adim{isaretle, {Is: protokol.AdimTus, Tuslar: []string{"enter"}}}}); r.hata != protokol.HataKullaniciEtkin || len(sn.kayitlar("klavye")) != 0 {
		t.Fatalf("tuş: %+v %v", r, sn.s.Kayitlar())
	}
}

func TestAdimlarFareVeKlavyeyeDusme(t *testing.T) {
	sn := ogeli(t)
	r, a := sn.adimlar(protokol.AdimlarArg{Adimlar: []protokol.Adim{
		{Is: protokol.AdimBas, Ad: "Eski çizim"}, {Is: protokol.AdimYaz, Ad: "Metin düzenleyici", Metin: "ığüşöç"}, {Is: protokol.AdimTus, Tuslar: []string{"ctrl+s"}},
	}})
	if r.kod != 0 || a.Adimlar[0].Yontem != oge.YontemFare || a.Adimlar[1].Yontem != oge.YontemKlavye {
		t.Fatalf("%+v %+v", r, a)
	}
	if len(sn.kayitlar("fare bas")) != 1 || len(sn.kayitlar("oge odak")) != 1 || !strings.Contains(Yazilan(sn.s.Kayitlar()), "ığüşöç") {
		t.Fatalf("%v", sn.s.Kayitlar())
	}
	if len(sn.s.Basili()) != 0 {
		t.Fatal("tuş basılı kaldı")
	}
}

// Basinca acilan iletisim kutusu (ayni surec) hedef degistirmeden kullanilir.
func TestAdimlarAcilanPencereKapsamda(t *testing.T) {
	sn := ogeli(t)
	var bir bool
	sn.s.OgeKancasi = func(_ string, h oge.Ham, _ string) {
		if bir || h.Ad != "Kaydet" {
			return
		}
		bir = true
		sn.s.mu.Lock()
		defer sn.s.mu.Unlock()
		sn.s.PencereListe[0].OnPlan = false
		sn.s.PencereListe = append([]protokol.PencereBilgisi{{Tutamac: "0x5005", Baslik: "Farklı Kaydet", Sinif: "#32770", Surec: "notepad.exe", PID: 100,
			Bolge: protokol.Dikdortgen{Sol: 400, Ust: 300, Genislik: 500, Yukseklik: 300}, Monitor: 2, OnPlan: true}}, sn.s.PencereListe...)
		sn.s.OgeListesi["0x5005"] = []oge.Ham{{Anahtar: "1", Tur: oge.TurDugme, Ad: "Evet", Etkin: true, Basilir: true, Bolge: protokol.Dikdortgen{Sol: 450, Ust: 500, Genislik: 80, Yukseklik: 20}}}
	}
	r, a := sn.adimlar(protokol.AdimlarArg{PencereSecici: protokol.PencereSecici{Tutamac: defter}, Adimlar: []protokol.Adim{{Is: protokol.AdimBas, Ad: "Kaydet"}, {Is: protokol.AdimBas, Ad: "Evet"}}})
	if r.kod != 0 || len(a.Adimlar) != 2 || len(sn.kayitlar("oge bas 0x5005")) != 1 {
		t.Fatalf("%+v %+v %v", r, a, sn.s.Kayitlar())
	}
}

func TestAdimlarOdakla(t *testing.T) {
	sn := ogeli(t)
	r, a := sn.adimlar(protokol.AdimlarArg{Adimlar: []protokol.Adim{{Is: protokol.AdimOdakla, Pencere: &protokol.PencereSecici{Tutamac: gezgin}}, {Is: protokol.AdimIsaretle, Ad: "Gizli ögeler"}}})
	if r.kod != 0 || a.OnPlan == nil || a.OnPlan.Tutamac != gezgin || a.Pencere == nil || a.Pencere.Tutamac != gezgin {
		t.Fatalf("%+v %+v", r, a)
	}
}

func dugme(anahtar, ad, kimlik string, x int) oge.Ham {
	return oge.Ham{Anahtar: anahtar, Tur: oge.TurDugme, Ad: ad, Otomasyon: kimlik, Etkin: true, Basilir: true, Isaretli: true, Acilir: true,
		Bolge: protokol.Dikdortgen{Sol: x, Ust: 500, Genislik: 80, Yukseklik: 20}}
}

// Riskli dugme, basmaktan baska islerle de calistirilabilir; adinin devami
// (tutar) ve yalniz kimligi olan dugme de denetlenir.
func TestAdimlarRiskliHerIste(t *testing.T) {
	sn := ogeli(t)
	sn.s.OgeListesi[defter] = []oge.Ham{dugme("1", "Öde 1.250 TL", "", 300), dugme("2", "", "sendButton", 400)}
	for _, a := range []protokol.Adim{{Is: protokol.AdimBas, Ad: "Öde"}, {Is: protokol.AdimIsaretle, Ad: "Öde"}, {Is: protokol.AdimAc, Ad: "Öde"}, {Is: protokol.AdimBas, Ad: "sendButton"}} {
		if r, _ := sn.adimlar(protokol.AdimlarArg{Adimlar: []protokol.Adim{a}}); r.hata != protokol.HataOnayGerek {
			t.Errorf("%+v: %+v", a, r)
		}
	}
	// Onay kartinda tutar da gorunmeli.
	if r, _ := sn.adimlar(protokol.AdimlarArg{Onayli: true, Adimlar: []protokol.Adim{{Is: protokol.AdimBas, Ad: "Öde"}}}); r.hata != protokol.HataOnayGerek || !strings.Contains(r.err, "tam adı") {
		t.Errorf("eksik ad: %+v", r)
	}
	if len(sn.s.Kayitlar()) != 0 {
		t.Fatalf("%v", sn.s.Kayitlar())
	}
	if r, _ := sn.adimlar(protokol.AdimlarArg{Onayli: true, Adimlar: []protokol.Adim{{Is: protokol.AdimBas, Ad: "Öde 1.250 TL"}}}); r.kod != 0 || len(sn.kayitlar("oge bas")) != 1 {
		t.Errorf("tam ad: %+v", r)
	}
}

// Ayni surecin ikinci ana penceresi (tarayici) hedef sayilmaz: girdi oraya gitmez.
func TestAdimlarAyniSurecinBaskaPenceresi(t *testing.T) {
	sn := ogeli(t)
	sn.s.PencereListe[0].OnPlan = false
	sn.s.PencereListe = append([]protokol.PencereBilgisi{{Tutamac: "0x5005", Baslik: "Başka belge", Sinif: "Notepad", Surec: "notepad.exe", PID: 100,
		Bolge: protokol.Dikdortgen{Sol: 100, Ust: 100, Genislik: 1200, Yukseklik: 900}, Monitor: 2, OnPlan: true, Uygulama: true}}, sn.s.PencereListe...)
	sn.s.OgeListesi["0x5005"] = []oge.Ham{dugme("1", "Evet", "", 450)}
	sec := protokol.PencereSecici{Tutamac: defter}
	if r, _ := sn.adimlar(protokol.AdimlarArg{PencereSecici: sec, Adimlar: []protokol.Adim{{Is: protokol.AdimBas, Ad: "Evet"}}}); r.hata != protokol.HataOgeYok {
		t.Fatalf("kapsam: %+v", r)
	}
	r, _ := sn.adimlar(protokol.AdimlarArg{PencereSecici: sec, Adimlar: []protokol.Adim{{Is: protokol.AdimTus, Tuslar: []string{"enter"}}}})
	if r.kod != 0 || len(sn.kayitlar("pencere odakla "+defter)) != 1 {
		t.Fatalf("hedef öne gelmeli: %+v %v", r, sn.s.Kayitlar())
	}
}

// Numara baska pencerenin ogesiyse: hedef verilmisse durur, verilmemisse hedef o pencere olur.
func TestAdimlarNumaraBaskaPencerede(t *testing.T) {
	sn := ogeli(t)
	sn.s.OgeListesi[gezgin] = []oge.Ham{{Anahtar: "5", Tur: oge.TurMetin, Ad: "Eski liste", Etkin: true, Bolge: protokol.Dikdortgen{Sol: -1700, Ust: 200, Genislik: 90, Yukseklik: 20}}}
	n := no(t, sn.oku(protokol.OgelerArg{PencereSecici: protokol.PencereSecici{Tutamac: gezgin}}), "Eski liste")
	bas := []protokol.Adim{{Is: protokol.AdimBas, Oge: n}}
	if r, _ := sn.adimlar(protokol.AdimlarArg{PencereSecici: protokol.PencereSecici{Tutamac: defter}, Adimlar: bas}); r.hata != protokol.HataOgeYok || len(sn.s.Kayitlar()) != 0 {
		t.Fatalf("seçili hedef: %+v %v", r, sn.s.Kayitlar())
	}
	r, a := sn.adimlar(protokol.AdimlarArg{Adimlar: bas})
	if r.kod != 0 || a.Pencere == nil || a.Pencere.Tutamac != gezgin || len(sn.kayitlar("pencere odakla "+gezgin)) != 1 || len(sn.kayitlar("fare bas")) != 1 {
		t.Fatalf("hedefsiz: %+v %+v %v", r, a, sn.s.Kayitlar())
	}
}

// Ogenin ustunu baska pencere ortuyorsa gercek tik verilmez.
func TestAdimlarOrtuluOgeyeTikYok(t *testing.T) {
	sn := ogeli(t)
	sn.s.PencereListe = append([]protokol.PencereBilgisi{{Tutamac: "0x6006", Baslik: "Bildirim", Surec: "baska.exe", PID: 600,
		Bolge: protokol.Dikdortgen{Sol: 780, Ust: 280, Genislik: 200, Yukseklik: 100}, Monitor: 2}}, sn.s.PencereListe...)
	r, _ := sn.adimlar(protokol.AdimlarArg{Adimlar: []protokol.Adim{{Is: protokol.AdimBas, Ad: "Eski çizim"}}})
	if r.hata != protokol.HataOdakDegisti || len(sn.kayitlar("fare bas")) != 0 {
		t.Fatalf("%+v %v", r, sn.s.Kayitlar())
	}
}

// Konsol sekmesi okunduktan sonra pencere basligi degisse de ogesine is yaptirilmaz.
func TestAdimlarKonsoldaOkunanOgeKorunur(t *testing.T) {
	sn := ogeli(t)
	sn.s.PencereListe[0].Baslik, sn.s.PencereListe[0].Surec = "Maestro - Google Chrome", "chrome.exe"
	sn.s.OgeListesi[defter] = []oge.Ham{dugme("1", "Onayla", "", 300)}
	n := no(t, sn.oku(protokol.OgelerArg{}), "Onayla")
	sn.s.PencereListe[0].Baslik = "Haberler - Google Chrome"
	if r, _ := sn.adimlar(protokol.AdimlarArg{Adimlar: []protokol.Adim{{Is: protokol.AdimBas, Oge: n}}}); r.hata != protokol.HataKorunanPencere || len(sn.s.Kayitlar()) != 0 {
		t.Fatalf("%+v %v", r, sn.s.Kayitlar())
	}
}

// Klasik uygulamada iletisim kutusu acan dugmenin cagrisi donmez: yeni pencere gorulunce adim biter.
func TestAdimlarDonmeyenBasma(t *testing.T) {
	sn := ogeli(t)
	sn.s.OgeSuren = func(h oge.Ham) <-chan error {
		c := make(chan error, 1)
		switch h.Ad {
		case "Kaydet":
			sn.s.PencereListe = append([]protokol.PencereBilgisi{{Tutamac: "0x5005", Baslik: "Sonuç", Sinif: "#32770", Surec: "notepad.exe", PID: 100,
				Bolge: protokol.Dikdortgen{Sol: 400, Ust: 300, Genislik: 500, Yukseklik: 300}, Monitor: 2, Uygulama: true, Sahipli: true}}, sn.s.PencereListe...)
			sn.s.OgeListesi["0x5005"] = []oge.Ham{dugme("1", "Kapat", "", 450)}
		case "Metin düzenleyici":
			return nil
		default:
			c <- oge.ErrYanitsiz
		}
		return c
	}
	r, a := sn.adimlar(protokol.AdimlarArg{Adimlar: []protokol.Adim{{Is: protokol.AdimBas, Ad: "Kaydet"}, {Is: protokol.AdimBas, Ad: "Kapat"}}})
	if len(a.Adimlar) != 2 || a.Adimlar[0].Hata != "" || !strings.Contains(a.Adimlar[0].Not, "yeni pencere") {
		t.Fatalf("%+v %+v", r, a)
	}
	// Yeni pencere yoksa cagrinin hatasi donmeli.
	if r.hata != protokol.HataUygYanitsz {
		t.Fatalf("%+v", r)
	}
}

// Iletisim kutusunun ogeleri sahibinin agacinda da okunur: bir kez, kutunun ogesi olarak listelenir.
func TestAdimlarKutuIkiAgacta(t *testing.T) {
	sn := ogeli(t)
	sn.s.PencereListe = append([]protokol.PencereBilgisi{{Tutamac: "0x5005", Baslik: "Sonuç", Sinif: "#32770", Surec: "notepad.exe", PID: 100,
		Bolge: protokol.Dikdortgen{Sol: 400, Ust: 300, Genislik: 500, Yukseklik: 300}, Monitor: 2, Sahipli: true}}, sn.s.PencereListe...)
	kutuda, sahibinde := dugme("ortak1", "Kabul", "", 450), dugme("ortak1", "Kabul", "", 450)
	kutuda.Derinlik, sahibinde.Derinlik = 1, 2
	sn.s.OgeListesi["0x5005"] = []oge.Ham{kutuda}
	sn.s.OgeListesi[defter] = append(sn.s.OgeListesi[defter], sahibinde)
	r, _ := sn.adimlar(protokol.AdimlarArg{Adimlar: []protokol.Adim{{Is: protokol.AdimBas, Ad: "Kabul"}}})
	if r.kod != 0 || len(sn.kayitlar("oge bas 0x5005")) != 1 {
		t.Fatalf("%+v %v", r, sn.s.Kayitlar())
	}
}

// odak pencereyi one alabilir: sahibi baska pencerede yazarken yapilmaz, yazmiyorken pencere once one gelir.
func TestAdimlarOdakGirdiSayilir(t *testing.T) {
	arka := protokol.PencereSecici{Tutamac: gezgin}
	alan := oge.Ham{Anahtar: "2", Tur: oge.TurAlan, Ad: "Ara", Etkin: true, Odaklanir: true, Bolge: protokol.Dikdortgen{Sol: -1500, Ust: 200, Genislik: 90, Yukseklik: 20}}
	odak := protokol.Adim{Is: protokol.AdimOdak, Ad: "Ara"}
	sn := ogeli(t)
	sn.s.OgeListesi[gezgin] = append(sn.s.OgeListesi[gezgin], alan)
	sn.s.OgeKancasi = func(string, oge.Ham, string) { time.Sleep(time.Millisecond); sn.s.KullaniciKlavye() }
	r, _ := sn.adimlar(protokol.AdimlarArg{PencereSecici: arka, Adimlar: []protokol.Adim{{Is: protokol.AdimIsaretle, Ad: "Gizli ögeler"}, odak}})
	if r.hata != protokol.HataKullaniciEtkin || len(sn.kayitlar("oge odak")) != 0 || len(sn.kayitlar("pencere odakla")) != 0 {
		t.Fatalf("sahibi yazarken: %+v %v", r, sn.s.Kayitlar())
	}
	sn = ogeli(t)
	sn.s.OgeListesi[gezgin] = append(sn.s.OgeListesi[gezgin], alan)
	if r, _ = sn.adimlar(protokol.AdimlarArg{PencereSecici: arka, Adimlar: []protokol.Adim{odak}}); r.kod != 0 || len(sn.kayitlar("pencere odakla "+gezgin)) != 1 || len(sn.kayitlar("oge odak")) != 1 {
		t.Fatalf("sahibi yokken: %+v %v", r, sn.s.Kayitlar())
	}
}

// Gercek tik, kapsayicinin ortasindaki riskli dugmeye denk gelmemeli.
func TestAdimlarTikAltindaRiskli(t *testing.T) {
	sn := ogeli(t)
	kap := oge.Ham{Anahtar: "k", Tur: oge.TurGrup, Ad: "Alt bölüm", Etkin: true, Bolge: protokol.Dikdortgen{Sol: 300, Ust: 500, Genislik: 400, Yukseklik: 20}}
	sn.s.OgeListesi[defter] = []oge.Ham{kap, dugme("1", "Gönder", "", 460)}
	a := protokol.AdimlarArg{Adimlar: []protokol.Adim{{Is: protokol.AdimBas, Ad: "Alt bölüm"}}}
	for _, a.Onayli = range []bool{false, true} {
		if r, _ := sn.adimlar(a); r.hata != protokol.HataOnayGerek || len(sn.kayitlar("fare")) != 0 {
			t.Fatalf("%+v %v", r, sn.s.Kayitlar())
		}
	}
	sn.s.OgeListesi[defter][1].Bolge.Sol = 310
	if r, _ := sn.adimlar(a); r.kod != 0 || len(sn.kayitlar("fare bas")) != 1 {
		t.Fatalf("altında değil: %+v %v", r, sn.s.Kayitlar())
	}
}

// Bozuk adim varsa dizi hic baslamaz: yazilamayan karakter de bastan bulunur.
func TestAdimlarYazilamayanMetin(t *testing.T) {
	for _, yaz := range []protokol.Adim{{Is: protokol.AdimYaz, Metin: "a\x07b"}, {Is: protokol.AdimYaz, Ad: "Metin düzenleyici", Metin: "a\x1bb"}} {
		sn := ogeli(t)
		r, a := sn.adimlar(protokol.AdimlarArg{Adimlar: []protokol.Adim{{Is: protokol.AdimBas, Ad: "Kaydet"}, yaz}})
		if r.hata != protokol.HataGecersizArg || len(a.Adimlar) != 0 || len(sn.s.Kayitlar()) != 0 {
			t.Fatalf("%+v %+v %v", r, a, sn.s.Kayitlar())
		}
	}
}

// Dizinin suresi donmeyen basmada dolarsa sonuc "yapilmis olabilir"dir, sahibinin durdurmasi ise iptaldir.
func TestSurenBekleSuresiDolunca(t *testing.T) {
	sn := ogeli(t)
	p := &sn.s.PencereListe[0]
	for bekle, kod := range map[time.Duration]string{20 * time.Millisecond: protokol.HataUygYanitsz, time.Hour: protokol.HataIptal} {
		ctx, kes := context.WithTimeout(context.Background(), bekle)
		if bekle == time.Hour {
			kes()
		}
		h := sn.k.surenBekle(ctx, &dizi{}, p, sn.s.PencereListe, make(chan error), &protokol.AdimSonucu{})
		kes()
		if h == nil || h.kod != kod {
			t.Errorf("%v: %+v", bekle, h)
		}
	}
}
