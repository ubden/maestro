package kumanda

import (
	"errors"
	"strings"
	"sync/atomic"
	"testing"

	"github.com/ubden/maestro/protokol"
)

// 0.7.11: Maestro kendi onay yuzeyine (masa penceresi, konsol sekmesi) fare/klavye ile girdi veremez.

func TestKorunanPencereKarari(t *testing.T) {
	for _, d := range []struct {
		p    protokol.PencereBilgisi
		var_ bool
	}{
		{protokol.PencereBilgisi{Sinif: MasaSinifi, Baslik: "", Surec: "maestro-ajan-istemci.exe"}, true},
		{protokol.PencereBilgisi{Sinif: "Chrome_WidgetWin_1", Baslik: "Maestro - Google Chrome", Surec: "chrome.exe"}, true},
		{protokol.PencereBilgisi{Sinif: "Chrome_WidgetWin_1", Baslik: "Maestro ve 2 sayfa daha - Kişisel - Microsoft​ Edge", Surec: "msedge.exe"}, true},
		{protokol.PencereBilgisi{Sinif: "Chrome_WidgetWin_1", Baslik: "Maestro", Surec: "msedge.exe"}, true}, // yuklu uygulama
		{protokol.PencereBilgisi{Sinif: "MozillaWindowClass", Baslik: "● Maestro: yeni yanıt — Mozilla Firefox", Surec: "firefox.exe"}, true},
		{protokol.PencereBilgisi{Sinif: "X", Baslik: "https://maestro.ornek.com/ - herhangi", Surec: "baska.exe"}, true},
		{protokol.PencereBilgisi{Sinif: "Chrome_WidgetWin_1", Baslik: "MAESTRO.ORNEK.COM", Surec: "C:\\Program Files\\Google\\Chrome\\Application\\CHROME.EXE"}, true},
		{protokol.PencereBilgisi{Sinif: "Chrome_WidgetWin_1", Baslik: "Maestro Pizza - Google Chrome", Surec: "chrome.exe"}, true}, // bilerek genis
		{protokol.PencereBilgisi{Sinif: "Chrome_WidgetWin_1", Baslik: "Maestrolar - Google Chrome", Surec: "chrome.exe"}, false},
		{protokol.PencereBilgisi{Sinif: "Notepad", Baslik: "Maestro - Not Defteri", Surec: "notepad.exe"}, false},
		{protokol.PencereBilgisi{Sinif: "Chrome_WidgetWin_1", Baslik: "Gmail - Google Chrome", Surec: "chrome.exe"}, false},
		{protokol.PencereBilgisi{Sinif: "Notepad", Baslik: "Adsız - Not Defteri", Surec: "notepad.exe"}, false},
	} {
		if v, neden := KorunanPencere(&d.p, "maestro.ornek.com"); v != d.var_ || (v && neden == "") {
			t.Errorf("%+v → %v %q", d.p, v, neden)
		}
	}
	if v, _ := KorunanPencere(nil, ""); v {
		t.Fatal("nil korunmaz")
	}
}

func masaEkle(sn *sinama, onPlan bool) {
	sn.s.mu.Lock()
	defer sn.s.mu.Unlock()
	if onPlan {
		for i := range sn.s.PencereListe {
			sn.s.PencereListe[i].OnPlan = false
		}
	}
	sn.s.PencereListe = append([]protokol.PencereBilgisi{{Tutamac: "0x7007", Sinif: MasaSinifi, Surec: "maestro-ajan-istemci.exe", PID: 700,
		Bolge: protokol.Dikdortgen{Sol: 800, Ust: 1100, Genislik: 900, Yukseklik: 260}, Monitor: 2, OnPlan: onPlan}}, sn.s.PencereListe...)
}

func TestFareMasaKartinaVeKonsolaTiklamaz(t *testing.T) {
	sn := yeni(t)
	masaEkle(sn, false) // masa on planda degil (tiklama gecirgen; kart bolgesi noktada)
	r := sn.calistir(protokol.TurFare, protokol.FareArg{Islem: protokol.FareTikla, X: ip(1000), Y: ip(1200)})
	if r.hata != protokol.HataKorunanPencere || !strings.Contains(r.err, "masa penceresi") || len(sn.kayitlar("fare bas")) != 0 {
		t.Fatalf("masa kartına tık: %+v %v", r, sn.s.Kayitlar())
	}
	for _, a := range []protokol.FareArg{
		{Islem: protokol.FareCift, X: ip(1000), Y: ip(1200)}, {Islem: protokol.FareBas, X: ip(1000), Y: ip(1200)},
		{Islem: protokol.FareTekerlek, X: ip(1000), Y: ip(1200), Dikey: -2},
		{Islem: protokol.FareSurukle, X: ip(1000), Y: ip(1200), HedefX: ip(10), HedefY: ip(10)},
	} {
		if r := sn.calistir(protokol.TurFare, a); r.hata != protokol.HataKorunanPencere {
			t.Errorf("%s: %+v", a.Islem, r)
		}
	}
	if len(sn.kayitlar("fare bas")) != 0 || len(sn.kayitlar("fare teker")) != 0 {
		t.Fatalf("korunan pencereye düğme/tekerlek gitmemeli: %v", sn.s.Kayitlar())
	}
	// Masanin disina tik serbest.
	if r := sn.calistir(protokol.TurFare, protokol.FareArg{Islem: protokol.FareTikla, X: ip(300), Y: ip(200)}); r.kod != 0 {
		t.Fatalf("not defterine tık: %+v", r)
	}
	// Konsol sekmesi on plandayken hicbir fare gorevi yok (tasima dahil).
	sn2 := yeni(t)
	sn2.s.mu.Lock()
	sn2.s.PencereListe[0].Baslik, sn2.s.PencereListe[0].Surec, sn2.s.PencereListe[0].Sinif = "Maestro - Google Chrome", "chrome.exe", "Chrome_WidgetWin_1"
	sn2.s.mu.Unlock()
	for _, a := range []protokol.FareArg{{Islem: protokol.FareTasi, X: ip(10), Y: ip(10)}, {Islem: protokol.FareTikla, X: ip(-1500), Y: ip(200)}} {
		r := sn2.calistir(protokol.TurFare, a)
		if r.hata != protokol.HataKorunanPencere || !strings.Contains(r.err, "konsolu") {
			t.Errorf("konsol ön planda %s: %+v", a.Islem, r)
		}
	}
	if l := sn2.kayitlar("fare"); len(l) != 0 {
		t.Fatalf("konsol ön plandayken fare olayı: %v", l)
	}
	if !strings.Contains(sn2.gunluk.String(), protokol.HataKorunanPencere) {
		t.Errorf("günlük: %s", sn2.gunluk.String())
	}
}

func TestKlavyeKorunanPencereyeYazmaz(t *testing.T) {
	sn := yeni(t)
	masaEkle(sn, true)
	for _, a := range []protokol.KlavyeArg{{Islem: protokol.KlavyeTus, Tuslar: []string{"enter"}}, {Islem: protokol.KlavyeYaz, Metin: "onaylıyorum"}} {
		if r := sn.calistir(protokol.TurKlavye, a); r.hata != protokol.HataKorunanPencere || !strings.Contains(r.err, "masa penceresi") {
			t.Errorf("%s: %+v", a.Islem, r)
		}
	}
	if l := sn.kayitlar("klavye"); len(l) != 0 {
		t.Fatalf("masa ön plandayken tuş: %v", l)
	}
	// Yazarken konsol sekmesi one gelirse durur (Alt+Tab ile gecis).
	sn2 := yeni(t)
	sn2.s.mu.Lock()
	sn2.s.PencereListe[1].Baslik, sn2.s.PencereListe[1].Surec = "Maestro - Google Chrome", "chrome.exe"
	sn2.s.mu.Unlock()
	var n int
	sn2.s.OlayKancasi = func(k string) {
		if strings.HasPrefix(k, "klavye U+") && strings.HasSuffix(k, "↓") {
			if n++; n == 2 {
				_, _ = sn2.s.Odakla("0x2002", false)
			}
		}
	}
	r := sn2.calistir(protokol.TurKlavye, protokol.KlavyeArg{Islem: protokol.KlavyeYaz, Metin: "abcdef"})
	if ks := coz[protokol.KlavyeSonuc](t, r.sonuc); r.hata != protokol.HataKorunanPencere || ks.Karakter != 2 {
		t.Fatalf("konsol öne gelince durmalı: %+v %+v", r, ks)
	}
	// Tus dizisinde de (tekrarli Enter) one gelen konsol durdurur.
	sn3 := yeni(t)
	sn3.s.mu.Lock()
	sn3.s.PencereListe[1].Baslik, sn3.s.PencereListe[1].Surec = "Maestro", "msedge.exe"
	sn3.s.mu.Unlock()
	var m int
	sn3.s.OlayKancasi = func(k string) {
		if strings.HasPrefix(k, "klavye vk0D") && strings.HasSuffix(k, "↑") {
			if m++; m == 1 {
				_, _ = sn3.s.Odakla("0x2002", false)
			}
		}
	}
	r = sn3.calistir(protokol.TurKlavye, protokol.KlavyeArg{Islem: protokol.KlavyeTus, Tuslar: []string{"enter"}, Tekrar: 5})
	basilan := 0
	for _, k := range sn3.kayitlar("klavye vk0D") {
		if strings.HasSuffix(k, "↓") {
			basilan++
		}
	}
	if r.hata != protokol.HataKorunanPencere || basilan != 1 {
		t.Fatalf("tekrarlı Enter konsol öne gelince durmalı: %+v %v", r, sn3.kayitlar("klavye"))
	}
}

// TestMerkezAyarla: konsolun konagi ajanin merkez adresinden gelir; tek parcali
// ad baska basliklari da yakalayacagindan kullanilmaz.
func TestMerkezAyarla(t *testing.T) {
	for _, d := range []struct {
		merkez, baslik string
		korunan        bool
	}{
		{"", "https://asistan.ornek.net/ - herhangi", false},
		{"https://Asistan.Ornek.NET:8443/pwa/ajan", "https://asistan.ornek.net/ - herhangi", true},
		{"https://asistan.ornek.net/pwa/ajan", "https://baska.ornek.net/ - herhangi", false},
		{"https://pi/pwa/ajan", "Kapital - Not Defteri", false},
		{"%zz", "Adsız - Not Defteri", false},
	} {
		sn := yeni(t)
		sn.k.MerkezAyarla(d.merkez)
		h := sn.k.korunanDenetle(&protokol.PencereBilgisi{Sinif: "X", Baslik: d.baslik, Surec: "baska.exe"}, "pencere")
		if (h != nil) != d.korunan {
			t.Errorf("%q, %q: %v", d.merkez, d.baslik, h)
		}
	}
}

// okunamayan, pencere okuma cagrilarinin ilk N'inde hata veren arkadir.
type okunamayan struct {
	*Sahte
	onPlan, nokta atomic.Int32
}

func (o *okunamayan) OnPlan(m []protokol.Monitor) (*protokol.PencereBilgisi, error) {
	if o.onPlan.Add(-1) >= 0 {
		return nil, errors.New("okunamadı (sınama)")
	}
	return o.Sahte.OnPlan(m)
}

func (o *okunamayan) NoktadakiPencere(x, y int, m []protokol.Monitor) (*protokol.PencereBilgisi, error) {
	if o.nokta.Add(-1) >= 0 {
		return nil, errors.New("okunamadı (sınama)")
	}
	return o.Sahte.NoktadakiPencere(x, y, m)
}

// TestPencereOkunamazsaGirdiYok: pencerenin ne oldugu bilinmiyorsa tiklama,
// tekerlek ve tus verilmez; pencere tam okunurken kapandiysa (tek hata) ikinci
// okuma gorevi surdurur; pencere yoksa (hata yok) gorev bugunku gibi surer.
func TestPencereOkunamazsaGirdiYok(t *testing.T) {
	const hep = 1 << 20
	tikla := protokol.FareArg{Islem: protokol.FareTikla, X: ip(300), Y: ip(200)}
	for _, d := range []struct {
		ad            string
		onPlan, nokta int32
		tur           string
		arg           any
		reddedilir    bool
	}{
		{"tıklama, noktadaki pencere okunamıyor", 0, hep, protokol.TurFare, tikla, true},
		{"tıklama, ön plan okunamıyor", hep, 0, protokol.TurFare, tikla, true},
		{"tekerlek, noktadaki pencere okunamıyor", 0, hep, protokol.TurFare, protokol.FareArg{Islem: protokol.FareTekerlek, X: ip(300), Y: ip(200), Dikey: -2}, true},
		{"tuş, ön plan okunamıyor", hep, 0, protokol.TurKlavye, protokol.KlavyeArg{Islem: protokol.KlavyeTus, Tuslar: []string{"enter"}}, true},
		{"yazma, ön plan okunamıyor", hep, 0, protokol.TurKlavye, protokol.KlavyeArg{Islem: protokol.KlavyeYaz, Metin: "abc"}, true},
		{"kısayolun klavye yolu, ön plan okunamıyor", hep, 0, protokol.TurKisayol, protokol.KisayolArg{Ad: protokol.KisayolMasaustuGoster}, true},
		{"tıklama, tek seferlik hata", 1, 1, protokol.TurFare, tikla, false},
		{"tuş, tek seferlik hata", 1, 0, protokol.TurKlavye, protokol.KlavyeArg{Islem: protokol.KlavyeTus, Tuslar: []string{"enter"}}, false},
	} {
		sn := yeni(t)
		sn.s.MasaustuYok = true // kisayol klavye yoluna dussun
		o := &okunamayan{Sahte: sn.s}
		o.onPlan.Store(d.onPlan)
		o.nokta.Store(d.nokta)
		sn.k.a.Arka = o
		r := sn.calistir(d.tur, d.arg)
		girdi := len(sn.kayitlar("fare bas")) + len(sn.kayitlar("fare teker")) + len(sn.kayitlar("klavye"))
		if d.reddedilir && (r.hata != protokol.HataIcHata || girdi != 0) || !d.reddedilir && (r.kod != 0 || girdi == 0) {
			t.Errorf("%s: %+v, girdi %d: %v", d.ad, r, girdi, sn.s.Kayitlar())
		}
	}
	// Yazarken on plan okunamaz olursa durur.
	sn := yeni(t)
	o := &okunamayan{Sahte: sn.s}
	sn.k.a.Arka = o
	var n int
	sn.s.OlayKancasi = func(k string) {
		if strings.HasPrefix(k, "klavye U+") && strings.HasSuffix(k, "↓") {
			if n++; n == 2 {
				o.onPlan.Store(hep)
			}
		}
	}
	r := sn.calistir(protokol.TurKlavye, protokol.KlavyeArg{Islem: protokol.KlavyeYaz, Metin: "abcdef"})
	if ks := coz[protokol.KlavyeSonuc](t, r.sonuc); r.hata != protokol.HataIcHata || ks.Karakter != 2 {
		t.Fatalf("ön plan okunamayınca yazma durmalı: %+v %+v", r, ks)
	}
	// On plan penceresi hic yoksa (hata yok) gorev surer.
	sn2 := yeni(t)
	sn2.s.PencereListe = nil
	if r := sn2.calistir(protokol.TurKlavye, protokol.KlavyeArg{Islem: protokol.KlavyeTus, Tuslar: []string{"enter"}}); r.kod != 0 {
		t.Fatalf("pencere yokken tuş: %+v", r)
	}
}

// TestKisayolKorunanPencereyeBasmaz: kisayolun klavye yolu da onay yuzeyine tus gondermez.
func TestKisayolKorunanPencereyeBasmaz(t *testing.T) {
	sn := yeni(t)
	sn.s.MasaustuYok = true
	masaEkle(sn, true)
	r := sn.calistir(protokol.TurKisayol, protokol.KisayolArg{Ad: protokol.KisayolMasaustuGoster})
	if r.hata != protokol.HataKorunanPencere || len(sn.kayitlar("klavye")) != 0 {
		t.Fatalf("masa ön plandayken kısayol tuşu: %+v %v", r, sn.s.Kayitlar())
	}
}

func TestAdresAc(t *testing.T) {
	sn := yeni(t)
	r := sn.calistir(protokol.TurKisayol, protokol.KisayolArg{Ad: protokol.KisayolAdresAc, Hedef: "https://www.ornek.com/a?b=c#d"})
	s := coz[protokol.KisayolSonuc](t, r.sonuc)
	if r.kod != 0 || s.PID == 0 || !sn.kayitVar("uygulama ac https://www.ornek.com/a?b=c#d ") {
		t.Fatalf("adres aç: %+v %+v %v", r, s, sn.s.Kayitlar())
	}
	if !strings.Contains(sn.gunluk.String(), "adres_ac https://www.ornek.com") {
		t.Errorf("günlük özeti: %s", sn.gunluk.String())
	}
	sn.s.Temizle()
	for _, a := range []protokol.KisayolArg{
		{Ad: protokol.KisayolAdresAc},
		{Ad: protokol.KisayolAdresAc, Hedef: "notepad"},
		{Ad: protokol.KisayolAdresAc, Hedef: "file:///C:/Windows/System32/calc.exe"},
		{Ad: protokol.KisayolAdresAc, Hedef: "javascript:alert(1)"},
		{Ad: protokol.KisayolAdresAc, Hedef: "ms-settings:privacy"},
		{Ad: protokol.KisayolAdresAc, Hedef: `\\sunucu\pay\x.exe`},
		{Ad: protokol.KisayolAdresAc, Hedef: "C:\\Windows\\notepad.exe"},
		{Ad: protokol.KisayolAdresAc, Hedef: "https://x.com/ a"},
		{Ad: protokol.KisayolAdresAc, Hedef: "https://kul:parola@x.com/"},
		{Ad: protokol.KisayolAdresAc, Hedef: "https:///yol"},
		{Ad: protokol.KisayolAdresAc, Hedef: "https://x.com/", HedefArg: "--incognito"},
	} {
		if r := sn.calistir(protokol.TurKisayol, a); r.hata != protokol.HataGecersizArg {
			t.Errorf("%q %q: %+v", a.Hedef, a.HedefArg, r)
		}
	}
	if sn.kayitVar("uygulama ac") {
		t.Fatalf("reddedilen adres açılmamalı: %v", sn.s.Kayitlar())
	}
	sn.s.Kilitli = true
	if r := sn.calistir(protokol.TurKisayol, protokol.KisayolArg{Ad: protokol.KisayolAdresAc, Hedef: "https://x.com/"}); r.hata != protokol.HataOturumKilitli {
		t.Fatalf("kilitliyken adres: %+v", r)
	}
}
