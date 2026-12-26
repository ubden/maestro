package masadenet

import (
	"strings"
	"testing"
	"time"

	"github.com/ubden/maestro/protokol"
)

// Ajan izinleri: merkez izni ust sinirdir; yerel duraklatma
// yalniz daraltir ve izin kapanip acilinca degismez.

func izinOlayi(iz protokol.AjanIzinleri) oServis {
	s := servisOlayi
	s.izinler = &iz
	return s
}

var (
	izinAcik     = protokol.TumuAcik()
	izinMasasiz  = protokol.AjanIzinleri{Masa: false, Dinleme: true, El: true}
	izinDinlemez = protokol.AjanIzinleri{Masa: true, Dinleme: false, El: true}
	izinElsiz    = protokol.AjanIzinleri{Masa: true, Dinleme: true, El: false}
)

// TestIzinTablosu: (durum × izin olayi) → eylemler ve yeni durum (Kip).
func TestIzinTablosu(t *testing.T) {
	tablo := []struct {
		durum  string
		izin   protokol.AjanIzinleri
		eylem  string
		kip    string
		dinler bool
	}{
		// Dinlerken: masa kapaninca dinleyici durur (mikrofon birakilir), biletler unutulur.
		{"dinliyor", izinMasasiz, "dinleDur,kaydet,gunluk,biletUnut", protokol.MasaDurumIzinKapali, false},
		{"dinliyor", izinDinlemez, "dinleDur,kaydet,gunluk", protokol.MasaDurumKonsolKapali, false},
		{"dinliyor", izinElsiz, "kaydet,gunluk", protokol.MasaDurumDinliyor, true},
		{"dinliyor", izinAcik, "kaydet,gunluk", protokol.MasaDurumDinliyor, true},
		// Pencere acikken masa kapaninca: bildirim ("konusma kapali") ve kapanis.
		{"acik", izinMasasiz, "dinleDur,kaydet,gunluk,bildir,biletUnut,kapat", protokol.MasaDurumPencere, false},
		{"aciliyor", izinMasasiz, "dinleDur,kaydet,gunluk,bildir,biletUnut", protokol.MasaDurumPencere, false},
		// Pencere acikken yalniz dinleme kapanirsa pencere surer (alkis dinlenmez).
		{"acik", izinDinlemez, "dinleDur,kaydet,gunluk", protokol.MasaDurumPencere, false},
		// Yerelde duraklatilmisken: merkez nedeni one cikar, yerel tercih korunur.
		{"duraklatildi", izinDinlemez, "kaydet,gunluk", protokol.MasaDurumKonsolKapali, false},
		{"duraklatildi", izinMasasiz, "kaydet,gunluk,biletUnut", protokol.MasaDurumIzinKapali, false},
	}
	for _, d := range tablo {
		c := hazirDurum(t, d.durum)
		l := c.isle(izinOlayi(d.izin))
		if y := eylemYazi(l); y != d.eylem {
			t.Errorf("%s + %+v: eylemler %q, beklenen %q", d.durum, d.izin, y, d.eylem)
		}
		if g := c.gorunum(); g.Kip != d.kip || g.Dinliyor != d.dinler || !g.IzinVar ||
			g.IzinMasa != d.izin.Masa || g.IzinDinleme != d.izin.Dinleme || g.IzinEl != d.izin.El {
			t.Errorf("%s + %+v: gorunum %+v", d.durum, d.izin, g)
		}
		// Ayni izin yeniden gelince bir sey olmaz (servis durumu sik yayinlanir).
		if l := c.isle(izinOlayi(d.izin)); len(l) != 0 {
			t.Errorf("%s: ayni izin eylem uretmemeli: %s", d.durum, eylemYazi(l))
		}
	}
}

// TestIzinPencereAcmaVeBildirim: masa kapaliyken alkis dinlenmez, "Pencereyi
// aç" bildirimle reddedilir; acilinca ayar hemen okunur ve dinleme doner.
func TestIzinPencereAcmaVeBildirim(t *testing.T) {
	c := hazirDurum(t, "dinliyor")
	yap(&c, izinOlayi(izinMasasiz))
	if l := c.isle(oAlkis{}); len(l) != 0 {
		t.Fatalf("masa kapaliyken alkis yok sayilmali: %s", eylemYazi(l))
	}
	l := c.isle(oElleAc{})
	if eylemYazi(l) != "bildir" || l[0].(eBildir).metin != bildirimIzinKapali || !strings.HasPrefix(bildirimIzinKapali, "Bu cihazdan Maestro'ya konuşma kapalı") {
		t.Fatalf("elle acma izin bildirimi vermeli: %s %#v", eylemYazi(l), l)
	}
	if g := c.gorunum(); g.Acilabilir || g.Mikrofon {
		t.Fatalf("acilamaz ve mikrofon kapali olmali: %+v", g)
	}
	// Konusma kapaliyken ayar yoklamasi bilet istemez.
	if l := c.isle(oAyarZamani{}); len(l) != 0 {
		t.Fatalf("izin kapaliyken ayar okunmamali: %s", eylemYazi(l))
	}
	// Acilinca: ayar hemen okunur, dinleme doner.
	if y := eylemYazi(c.isle(izinOlayi(izinAcik))); y != "dinle(5),kaydet,gunluk,ayarOku" {
		t.Fatalf("izin acilinca: %s", y)
	}
	if g := c.gorunum(); g.Kip != protokol.MasaDurumDinliyor {
		t.Fatalf("izin acilinca dinlemeli: %+v", g)
	}
}

// TestIzinYerelTercihKorunur: izin kapanip acilinca yerel duraklatma
// kendiliginden degismez; izin acikken yerel tercih aynen gecerlidir.
func TestIzinYerelTercihKorunur(t *testing.T) {
	c := hazirDurum(t, "duraklatildi")
	yap(&c, izinOlayi(izinDinlemez), izinOlayi(izinAcik))
	if g := c.gorunum(); !g.Duraklatildi || g.Kip != protokol.MasaDurumDuraklatildi || g.Dinliyor {
		t.Fatalf("izin acilinca yerel duraklatma surmeli: %+v", g)
	}
	yap(&c, izinOlayi(izinMasasiz), izinOlayi(izinAcik))
	if g := c.gorunum(); !g.Duraklatildi || g.Dinliyor {
		t.Fatalf("masa izni kapanip acilinca da yerel duraklatma surmeli: %+v", g)
	}
	yap(&c, oYerelDuraklat{acik: false})
	if g := c.gorunum(); g.Duraklatildi || !g.Dinliyor {
		t.Fatalf("izin acikken surdurulunce dinlemeli: %+v", g)
	}
	if b := c.gorunum().Bilgi(); b.YerelDuraklat {
		t.Fatalf("bilgi.masa.yerel_duraklat: %+v", b)
	}
	yap(&c, oYerelDuraklat{acik: true})
	if b := c.gorunum().Bilgi(); !b.YerelDuraklat || b.Durum != protokol.MasaDurumDuraklatildi {
		t.Fatalf("bilgi.masa yerel duraklatmayi ayrica bildirmeli: %+v", b)
	}
}

// TestIzinBiletReddi: merkez bileti masa_izin_yok ile reddederse (servisin
// izinleri henuz gelmemis) masa izni kapali sayilir; pencere gosterilmez.
func TestIzinBiletReddi(t *testing.T) {
	c := hazirDurum(t, "dinliyor")
	if y := eylemYazi(c.isle(oAyarSonucu{hata: ErrMasaIzinYok})); y != "dinleDur,kaydet" {
		t.Fatalf("ayar okumasinda masa_izin_yok: %s", y)
	}
	if g := c.gorunum(); g.Kip != protokol.MasaDurumIzinKapali || g.Dinliyor {
		t.Fatalf("masa_izin_yok sonrasi: %+v", g)
	}
	c = hazirDurum(t, "aciliyor")
	l := c.isle(oPencereHazir{ayarHata: ErrMasaIzinYok})
	if y := eylemYazi(l); y != "dinleDur,kaydet,bildir,kapat" {
		t.Fatalf("on denetimde masa_izin_yok: %s", y)
	}
	if b, _ := l[2].(eBildir); b.metin != bildirimIzinKapali {
		t.Fatalf("bildirim: %#v", l[2])
	}
	// Ajan kimligi degisince eski ajanin izni gecmez.
	yap(&c, oPencereKapandi{}, oServis{bagli: true, merkezBagli: true, ajan: "aj_000000000002"})
	if c.izin != nil {
		t.Fatalf("baska ajan kimliginde izin atilmali: %+v", c.izin)
	}
}

// TestIzinKamera: el izni kapaliyken kamera acilmaz (sayfaya izin_yok);
// kamera acikken el izni kapaninca kamera kapanir, pencere acik kalir.
func TestIzinKamera(t *testing.T) {
	c := hazirDurum(t, "acik")
	c.kameraVar = true
	yap(&c, izinOlayi(izinElsiz))
	l := c.isle(oSayfaKamera{ac: true})
	if y := eylemYazi(l); y != "gunluk,sayfa(masa_kamera_durum)" || l[1].(eSayfaGonder).veri.(KameraDurumu).Durum != kameraIzinYok {
		t.Fatalf("el izni kapaliyken: %s %#v", y, l)
	}
	yap(&c, izinOlayi(izinAcik), oSayfaKamera{ac: true}, oKameraSonucu{})
	if c.kamera != kAcik {
		t.Fatal("izin acikken kamera acilmali")
	}
	l = c.isle(izinOlayi(izinElsiz))
	if y := eylemYazi(l); y != "kaydet,gunluk,kameraKapat,sayfa(masa_kamera_durum)" || c.kamera != kKapali || c.pencere != pAcik {
		t.Fatalf("el izni kapaninca kamera kapanmali, pencere kalmali: %s", y)
	}
}

// TestDenetleyiciIzin: gercek denetleyici + sahte dinleyici. Servisin
// durumundaki izinlerle dinleyici durur/baslar (mikrofon birakilir), acik
// pencere bildirimle kapanir; izin kalicidir (yeniden baslatmada mikrofon
// acilmaz).
func TestDenetleyiciIzin(t *testing.T) {
	d, dn := baslatSahte(t)
	servis := func(iz protokol.AjanIzinleri) {
		dn.ServisDurumu(ServisBilgisi{Bagli: true, MerkezBagli: true, Ajan: "aj_000000000001", Izinler: &iz})
	}
	servis(izinAcik)
	kipBekle(t, dn, protokol.MasaDurumDinliyor)
	dn.Alkis()
	kosulBekle(t, "pencere", func() bool { return d.oku(func(d *sahteDunya) bool { return d.goster == 1 }) })
	servis(izinMasasiz)
	kipBekle(t, dn, protokol.MasaDurumIzinKapali)
	if !d.oku(func(d *sahteDunya) bool {
		return d.dinleyiciAcik == 0 && d.pencereAcik == 0 && len(d.bildirim) == 1 && d.bildirim[0] == bildirimIzinKapali
	}) {
		t.Fatalf("masa kapaninca dinleyici durmali, pencere bildirimle kapanmali: %+v", d)
	}
	if g := dn.Durum(); g.Mikrofon || g.Acilabilir || !g.IzinVar || g.IzinMasa {
		t.Fatalf("durum: %+v", g)
	}
	n := 0
	d.oku(func(d *sahteDunya) bool { n = d.ayarSayi; return true })
	dn.Ac()        // tepsiden zorla acma denemesi (ayni bildirim kisa surede yinelenmez)
	_ = dn.Durum() // olay islendi
	time.Sleep(200 * time.Millisecond)
	if d.oku(func(d *sahteDunya) bool { return d.pencereKurma != 1 || d.ayarSayi != n }) {
		t.Fatal("izin kapaliyken pencere kurulmamali, bilet istenmemeli")
	}
	if !d.oku(func(d *sahteDunya) bool { return d.kayit.Izin != nil && !d.kayit.Izin.Masa }) {
		t.Fatal("izin kalici kayda yazilmali")
	}
	// Dinleme izni: masa acik, dinleme kapali → dinlenmez ama elle acilir.
	servis(izinDinlemez)
	kipBekle(t, dn, protokol.MasaDurumKonsolKapali)
	dn.Ac()
	kosulBekle(t, "elle acilmali", func() bool { return d.oku(func(d *sahteDunya) bool { return d.goster == 2 }) })
	if d.oku(func(d *sahteDunya) bool { return d.dinleyiciAcik != 0 }) {
		t.Fatal("dinleme izni kapaliyken alkis dinleyicisi acilmamali")
	}
	dn.Kapat()
	servis(izinAcik)
	kipBekle(t, dn, protokol.MasaDurumDinliyor)
	if !d.oku(func(d *sahteDunya) bool { return d.dinleyiciAcik == 1 }) {
		t.Fatal("izin acilinca dinleyici baslamali")
	}
	servis(izinMasasiz)
	kipBekle(t, dn, protokol.MasaDurumIzinKapali)
	dn.Durdur()

	// Yeniden baslatma: kalici kayittaki kapali izinle servis izin bildirmese de dinlenmez.
	d2, dn2 := baslatSahte(t, func(_ *sahteDunya, a *Ayar) { a.Kayitci = bellekKayitci{d: d} })
	dn2.ServisDurumu(ServisBilgisi{Bagli: true, MerkezBagli: true, Ajan: "aj_000000000001"})
	kipBekle(t, dn2, protokol.MasaDurumIzinKapali)
	if d2.oku(func(d *sahteDunya) bool { return d.dinleyiciBaslama != 0 }) {
		t.Fatal("kalici kapali izinle mikrofon acilmamali")
	}
}
