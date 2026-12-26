package masadenet

import (
	"errors"
	"fmt"
	"strings"
	"testing"
	"time"

	"github.com/ubden/maestro/protokol"
)

// eylemYazi, eylem listesinin kisa yazimidir (tablo karsilastirmasi icin).
func eylemYazi(l []eylem) string {
	var p []string
	for _, e := range l {
		switch e := e.(type) {
		case eDinleyiciBaslat:
			p = append(p, fmt.Sprintf("dinle(%d)", e.hassasiyet))
		case eDinleyiciDurdur:
			p = append(p, "dinleDur")
		case eVekilBaslat:
			p = append(p, "vekil")
		case eVekilKapat:
			p = append(p, "vekilKapat")
		case eVekilZamanla:
			p = append(p, "vekilBekle")
		case eVekilZamanIptal:
			p = append(p, "vekilBekleIptal")
		case ePencereAc:
			p = append(p, "ac")
		case ePencereGoster:
			p = append(p, "goster")
		case ePencereKapat:
			p = append(p, "kapat")
		case eAyarOku:
			p = append(p, "ayarOku")
		case eBildir:
			p = append(p, "bildir")
		case eKaydet:
			p = append(p, "kaydet")
		case eBiletUnut:
			p = append(p, "biletUnut")
		case eSayfaGonder:
			p = append(p, "sayfa("+e.t+")")
		case eKapatmaZamanla:
			p = append(p, "kapatmaZamanla")
		case eGunluk:
			p = append(p, "gunluk")
		case eKameraAc:
			p = append(p, "kameraAc")
		case eKameraKapat:
			p = append(p, "kameraKapat")
		case eKameraBeklet:
			p = append(p, "kameraBeklet")
		case eKameraMik:
			p = append(p, fmt.Sprintf("kameraMik(%v,%v)", e.acik, e.el))
		default:
			p = append(p, fmt.Sprintf("%T", e))
		}
	}
	return strings.Join(p, ",")
}

func yap(c *cekirdek, olaylar ...any) {
	for _, o := range olaylar {
		c.isle(o)
	}
}

var (
	servisOlayi = oServis{bagli: true, merkezBagli: true, ajan: "aj_000000000001"}
	ayarAcik    = oAyarSonucu{ayar: &MerkezAyari{Dinleme: true, Hassasiyet: 5}}
	hazirAcik   = oPencereHazir{ayar: &MerkezAyari{Dinleme: true, Hassasiyet: 5}}
)

// hazirDurum, adi verilen baslangic durumunu olaylarla kurar.
func hazirDurum(t *testing.T, ad string) cekirdek {
	t.Helper()
	var c cekirdek
	switch ad {
	case "bekliyor":
	case "dinliyor":
		yap(&c, servisOlayi, ayarAcik)
	case "kapali":
		yap(&c, oServis{bagli: true, merkezBagli: true, masaKapali: true, ajan: "aj_000000000001"})
	case "merkez_kapali":
		yap(&c, servisOlayi, oAyarSonucu{hata: ErrMerkezDesteklemiyor})
	case "duraklatildi":
		yap(&c, servisOlayi, ayarAcik, oYerelDuraklat{acik: true})
	case "konsol_kapali":
		yap(&c, servisOlayi, oAyarSonucu{ayar: &MerkezAyari{Dinleme: false, Hassasiyet: 5}})
	case "kilitli":
		yap(&c, servisOlayi, ayarAcik, oKilit{kilitli: true})
	case "aciliyor":
		yap(&c, servisOlayi, ayarAcik, oAlkis{})
	case "acik":
		yap(&c, servisOlayi, ayarAcik, oAlkis{}, hazirAcik)
	case "kapaniyor":
		yap(&c, servisOlayi, ayarAcik, oAlkis{}, hazirAcik, oElleKapat{})
	default:
		t.Fatalf("bilinmeyen durum %q", ad)
	}
	return c
}

// TestCekirdekTablosu: (durum × olay) → eylemler ve yeni durum (Kip).
func TestCekirdekTablosu(t *testing.T) {
	olaylar := map[string]any{
		"alkis":         oAlkis{},
		"elle_ac":       oElleAc{},
		"elle_kapat":    oElleKapat{},
		"sayfa_kapat":   oSayfaKapat{neden: "soz"},
		"tunel_hatasi":  oPencereHazir{ayarHata: ErrUlasilamadi},
		"ayar_kapali":   oAyarSonucu{ayar: &MerkezAyari{Dinleme: false, Hassasiyet: 5}},
		"ayar_8":        oAyarSonucu{ayar: &MerkezAyari{Dinleme: true, Hassasiyet: 8}},
		"kilit":         oKilit{kilitli: true},
		"kilit_ac":      oKilit{kilitli: false},
		"merkez_404":    oAyarSonucu{hata: ErrMerkezDesteklemiyor},
		"merkez_koptu":  oServis{bagli: true, merkezBagli: false, ajan: "aj_000000000001"},
		"kapandi":       oPencereKapandi{},
		"duraklat":      oYerelDuraklat{acik: true},
		"surdur":        oYerelDuraklat{acik: false},
		"servis_kapadi": oServis{bagli: true, merkezBagli: true, masaKapali: true, ajan: "aj_000000000001"},
		// Asama 7.5 duzeltmesi: sayfa yolda degistirildi (Cloudflare Rocket Loader).
		"sayfa_degismis": oSayfaDegisti{},
		"giris_degismis": oPencereHazir{ayarHata: ErrSayfaDegisti},
	}
	tablo := []struct {
		durum, olay, eylem, kip string
	}{
		// Dinlerken. Asama 8.3: dinleyici pencere acilirken de surer.
		{"dinliyor", "alkis", "vekil,ac", protokol.MasaDurumPencere},
		{"dinliyor", "elle_ac", "vekil,ac", protokol.MasaDurumPencere},
		{"dinliyor", "elle_kapat", "", protokol.MasaDurumDinliyor},
		{"dinliyor", "sayfa_kapat", "", protokol.MasaDurumDinliyor},
		{"dinliyor", "tunel_hatasi", "", protokol.MasaDurumDinliyor}, // eski olay: yok sayilir
		{"dinliyor", "ayar_kapali", "dinleDur,kaydet", protokol.MasaDurumKonsolKapali},
		{"dinliyor", "ayar_8", "dinleDur,dinle(8),kaydet", protokol.MasaDurumDinliyor},
		{"dinliyor", "kilit", "dinleDur", protokol.MasaDurumKilitli},
		{"dinliyor", "kilit_ac", "", protokol.MasaDurumDinliyor},
		{"dinliyor", "merkez_404", "dinleDur,kaydet", protokol.MasaDurumMerkezKapali},
		{"dinliyor", "merkez_koptu", "biletUnut", protokol.MasaDurumDinliyor}, // son bilinen ayar korunur
		{"dinliyor", "duraklat", "dinleDur,kaydet", protokol.MasaDurumDuraklatildi},
		{"dinliyor", "servis_kapadi", "dinleDur", protokol.MasaDurumKapali},
		// Kapaliyken (servis ayari): mikrofon hic acilmaz, elle acma bildirir.
		{"kapali", "alkis", "", protokol.MasaDurumKapali},
		{"kapali", "elle_ac", "bildir", protokol.MasaDurumKapali},
		{"kapali", "ayar_8", "kaydet", protokol.MasaDurumKapali},
		{"kapali", "surdur", "", protokol.MasaDurumKapali},
		// Merkezde tunel yok (404 / masa_yok): dinlenmez, elle acma bildirir.
		{"merkez_kapali", "alkis", "", protokol.MasaDurumMerkezKapali},
		{"merkez_kapali", "elle_ac", "bildir", protokol.MasaDurumMerkezKapali},
		{"merkez_kapali", "ayar_8", "dinle(8),kaydet", protokol.MasaDurumDinliyor}, // tunel acildi
		{"merkez_kapali", "kilit_ac", "", protokol.MasaDurumMerkezKapali},
		// Yerel duraklatma konsoldan once gelir; elle acma yine calisir.
		{"duraklatildi", "alkis", "", protokol.MasaDurumDuraklatildi},
		{"duraklatildi", "elle_ac", "vekil,ac", protokol.MasaDurumPencere},
		{"duraklatildi", "ayar_8", "kaydet", protokol.MasaDurumDuraklatildi},
		{"duraklatildi", "surdur", "dinle(5),kaydet", protokol.MasaDurumDinliyor},
		{"duraklatildi", "kilit", "", protokol.MasaDurumDuraklatildi},
		// Konsoldan kapali: dinlenmez; konsol acinca dinler; elle acilir.
		{"konsol_kapali", "alkis", "", protokol.MasaDurumKonsolKapali},
		{"konsol_kapali", "elle_ac", "vekil,ac", protokol.MasaDurumPencere},
		{"konsol_kapali", "ayar_8", "dinle(8),kaydet", protokol.MasaDurumDinliyor},
		{"konsol_kapali", "duraklat", "kaydet", protokol.MasaDurumDuraklatildi},
		// Kilitliyken: alkis ve elle acma yok sayilir; acilinca dinler.
		{"kilitli", "alkis", "", protokol.MasaDurumKilitli},
		{"kilitli", "elle_ac", "", protokol.MasaDurumKilitli},
		{"kilitli", "kilit_ac", "dinle(5)", protokol.MasaDurumDinliyor},
		{"kilitli", "ayar_kapali", "kaydet", protokol.MasaDurumKilitli},
		// Aciliyorken: ikinci alkis tek pencere; kapanis istegi hazir olunca kapatir.
		{"aciliyor", "alkis", "", protokol.MasaDurumPencere},
		{"aciliyor", "elle_ac", "", protokol.MasaDurumPencere},
		{"aciliyor", "elle_kapat", "", protokol.MasaDurumPencere},
		{"aciliyor", "tunel_hatasi", "bildir,kapat", protokol.MasaDurumPencere},
		{"aciliyor", "kilit", "dinleDur", protokol.MasaDurumPencere},
		{"aciliyor", "merkez_koptu", "bildir,biletUnut", protokol.MasaDurumPencere},
		// Acikken: kapanis yollari; dinleyici surer; alkis kurala gore kapatir
		// (burada gosterim ani bilinmiyor: koruma, kapatmaz; TestAlkislaKapatma).
		{"acik", "alkis", "gunluk", protokol.MasaDurumPencere},
		{"acik", "elle_ac", "", protokol.MasaDurumPencere},
		{"acik", "elle_kapat", "kapat", protokol.MasaDurumPencere},
		{"acik", "sayfa_kapat", "kapat", protokol.MasaDurumPencere},
		{"acik", "kilit", "dinleDur,kapat", protokol.MasaDurumPencere},
		{"acik", "merkez_koptu", "bildir,biletUnut,kapat", protokol.MasaDurumPencere},
		{"acik", "duraklat", "dinleDur,kaydet,kapat", protokol.MasaDurumPencere},
		{"acik", "servis_kapadi", "dinleDur,kapat", protokol.MasaDurumPencere},
		{"acik", "ayar_kapali", "dinleDur,kaydet", protokol.MasaDurumPencere}, // pencere surer; alkis dinlenmez
		{"acik", "merkez_404", "dinleDur,kaydet", protokol.MasaDurumPencere},
		// Kapanirken: kapandi → vekil bekler, ayar yeniden okunur (dinleyici zaten calisiyor).
		{"kapaniyor", "kapandi", "vekilBekle,ayarOku", protokol.MasaDurumDinliyor},
		{"kapaniyor", "alkis", "", protokol.MasaDurumPencere},
		{"kapaniyor", "elle_kapat", "", protokol.MasaDurumPencere},
		// Sayfa yolda degismis: pencere gosterilmez ya da kapanir, bildirilir.
		{"aciliyor", "giris_degismis", "bildir,kapat", protokol.MasaDurumPencere},
		{"aciliyor", "sayfa_degismis", "bildir", protokol.MasaDurumPencere}, // hazir olunca kapanir
		{"acik", "sayfa_degismis", "bildir,kapat", protokol.MasaDurumPencere},
		{"dinliyor", "sayfa_degismis", "", protokol.MasaDurumDinliyor},
		{"kapaniyor", "sayfa_degismis", "", protokol.MasaDurumPencere},
		// Servis bilgisi yokken hic dinlenmez.
		{"bekliyor", "alkis", "", protokol.MasaDurumBekliyor},
		{"bekliyor", "elle_ac", "bildir", protokol.MasaDurumBekliyor},
		{"bekliyor", "ayar_8", "kaydet", protokol.MasaDurumBekliyor},
	}
	for _, d := range tablo {
		c := hazirDurum(t, d.durum)
		o, ok := olaylar[d.olay]
		if !ok {
			t.Fatalf("bilinmeyen olay %q", d.olay)
		}
		if g := eylemYazi(c.isle(o)); g != d.eylem {
			t.Errorf("%s + %s: eylemler %q; beklenen %q", d.durum, d.olay, g, d.eylem)
		}
		if g := c.gorunum().Kip; g != d.kip {
			t.Errorf("%s + %s: durum %q; beklenen %q", d.durum, d.olay, g, d.kip)
		}
	}
}

// t0, cekirdek sinamalarinin sabit saatidir.
var t0 = time.Date(2026, 11, 30, 22, 0, 0, 0, time.UTC)

func sn(s float64) time.Duration { return time.Duration(s * float64(time.Second)) }

// TestAlkisKurali (Asama 8.3 karari): pencere acikken cift alkisin
// kapatma kosullari: gosterimden sonra koruma suresi, sayfa ses calarken
// ve ses sustuktan sonra geri bakis + kuyruk boyunca kapatmaz.
func TestAlkisKurali(t *testing.T) {
	k := AlkisKurali{Koruma: sn(3), GeriBakis: sn(2), SesKuyrugu: 800 * time.Millisecond}
	tablo := []struct {
		an      time.Duration
		acilis  bool
		caliyor bool
		sesSon  time.Duration // sifir: ses hic calmadi
		beklen  string
	}{
		{sn(10), false, false, 0, "koruma"}, // gosterim ani bilinmiyor
		{sn(0.5), true, false, 0, "koruma"},
		{sn(2.999), true, false, 0, "koruma"},
		{sn(3), true, false, 0, ""},
		{sn(10), true, true, 0, "ses"},
		{sn(10), true, true, sn(9), "ses"},
		{sn(10), true, false, sn(9.9), "ses_kuyrugu"},
		{sn(10), true, false, sn(7.3), "ses_kuyrugu"}, // 2,7 sn < 2 + 0,8
		{sn(10), true, false, sn(7.2), ""},            // tam sinir: kapatir
		{sn(10), true, false, sn(5), ""},
		{sn(2), true, false, sn(1), "koruma"}, // once koruma
	}
	for _, d := range tablo {
		var acilis, sesSon time.Time
		if d.acilis {
			acilis = t0
		}
		if d.sesSon != 0 {
			sesSon = t0.Add(d.sesSon)
		}
		if g := k.engel(t0.Add(d.an), acilis, d.caliyor, sesSon); g != d.beklen {
			t.Errorf("an %v, acilis %v, caliyor %v, sesSon %v: %q; beklenen %q", d.an, d.acilis, d.caliyor, d.sesSon, g, d.beklen)
		}
	}
	if VarsayilanAlkisKurali.Koruma < 2*time.Second || VarsayilanAlkisKurali.SesKuyrugu != 800*time.Millisecond || VarsayilanAlkisKurali.GeriBakis < sn(1.7) {
		t.Fatalf("varsayilan kural: %+v (geri bakis en az ucuncu vurus beklemesi + alkis araligi olmali)", VarsayilanAlkisKurali)
	}
}

// acikPencere, t0'da gosterilmis acik pencereli cekirdektir.
func acikPencere(t *testing.T, kameraVar bool) cekirdek {
	t.Helper()
	c := cekirdek{kameraVar: kameraVar}
	yap(&c, servisOlayi, ayarAcik, oAlkis{an: t0.Add(-sn(1))}, oPencereHazir{ayar: &MerkezAyari{Dinleme: true, Hassasiyet: 5}, an: t0})
	if c.pencere != pAcik || !c.dinleyici {
		t.Fatalf("pencere acik ve dinleyici calisiyor olmali: %+v", c)
	}
	return c
}

// TestAlkislaKapatma (Asama 8.3 karari): pencere acikken ikinci cift alkis
// pencereyi kapatir; acilistan hemen sonra, Maestro'nun sesi calarken ve
// sustuktan hemen sonra sayilmaz. Sayfa vedayi biliyorsa once veda istenir,
// sayfa kapatmazsa sure dolunca kapanir. Dinleyici hic durmaz.
func TestAlkislaKapatma(t *testing.T) {
	c := acikPencere(t, false)
	adim := func(o any, beklen string, p pencereDurumu) {
		t.Helper()
		if g := eylemYazi(c.isle(o)); g != beklen {
			t.Fatalf("%T%+v: eylemler %q; beklenen %q", o, o, g, beklen)
		}
		if c.pencere != p {
			t.Fatalf("%T: pencere %v; beklenen %v", o, c.pencere, p)
		}
	}
	adim(oAlkis{an: t0.Add(sn(1))}, "gunluk", pAcik)               // koruma
	adim(oSayfaSes{caliyor: true, an: t0.Add(sn(1.2))}, "", pAcik) // karsilama caliyor
	adim(oAlkis{an: t0.Add(sn(4))}, "gunluk", pAcik)               // Maestro'nun sesi
	adim(oSayfaSes{caliyor: false, an: t0.Add(sn(4.5))}, "", pAcik)
	adim(oAlkis{an: t0.Add(sn(5))}, "gunluk", pAcik) // ses az once sustu
	if g := c.gorunum(); !g.Dinliyor || !g.Pencere || g.Aciklama != "masa penceresi açık (mikrofon sayfada; çift alkış kapatır)" {
		t.Fatalf("pencere acikken dinleyici surmeli: %+v", g)
	}
	adim(oAlkis{an: t0.Add(sn(8))}, "gunluk,kapat", pKapaniyor) // sayfa vedayi bilmiyor: dogrudan
	adim(oAlkis{an: t0.Add(sn(9))}, "", pKapaniyor)             // kapanirken yok sayilir
	adim(oPencereKapandi{}, "vekilBekle,ayarOku", pKapali)
	if !c.dinleyici {
		t.Fatal("dinleyici kapanista da surmeli (yeniden baslatilmaz)")
	}

	// Sayfa vedali kapanisi biliyor: once masa_birak, sayfanin masa_kapat'i kapatir.
	c = acikPencere(t, false)
	adim(oSayfaYetenek{birak: true}, "", pAcik)
	adim(oAlkis{an: t0.Add(sn(6))}, "gunluk,sayfa(masa_birak),kapatmaZamanla", pAcik)
	adim(oAlkis{an: t0.Add(sn(8))}, "", pAcik) // veda suruyor
	adim(oSayfaKamera{ac: true}, "", pAcik)    // kapanirken kamera acilmaz
	adim(oSayfaKapat{neden: "alkis"}, "kapat", pKapaniyor)
	adim(oKapatmaSuresi{}, "", pKapaniyor) // gec gelen sure: etkisiz

	// Sayfa vedayi bitirmedi: sure dolunca kapanir.
	c = acikPencere(t, false)
	adim(oSayfaYetenek{birak: true}, "", pAcik)
	adim(oAlkis{an: t0.Add(sn(6))}, "gunluk,sayfa(masa_birak),kapatmaZamanla", pAcik)
	adim(oKapatmaSuresi{}, "gunluk,kapat", pKapaniyor)

	// Yeni acilista onceki pencerenin ses ve veda durumu tasinmaz.
	adim(oPencereKapandi{}, "vekilBekle,ayarOku", pKapali)
	c.isle(oSayfaSes{caliyor: true, an: t0.Add(sn(20))})
	adim(oAlkis{an: t0.Add(sn(30))}, "vekilBekleIptal,ac", pAciliyor)
	if c.sesCaliyor || c.sayfaBirak || c.birakIstendi || !c.acilisAn.IsZero() {
		t.Fatalf("acilista sayfa durumu sifirlanmali: %+v", c)
	}
	adim(oAlkis{an: t0.Add(sn(30.5))}, "", pAciliyor) // acilirken yok sayilir
}

// TestKameraIskeleti (Asama 8.3 karari): kamera varsayilan kapali, alkisla
// hic acilmaz, yalniz acik pencerede sayfanin istegiyle acilir, pencere
// her yoldan kapaninca kapanir; ajanda kamera yoksa istek "yok" diye
// yanitlanir.
func TestKameraIskeleti(t *testing.T) {
	// Kurulu urun (kamera kurucusu yok): durust "yok".
	c := acikPencere(t, false)
	if g := c.gorunum(); g.Kamera || g.KameraVar {
		t.Fatalf("varsayilan kamera kapali ve yok: %+v", g)
	}
	l := c.isle(oSayfaKamera{ac: true, neden: "soz"})
	if g := eylemYazi(l); g != "gunluk,sayfa(masa_kamera_durum)" {
		t.Fatalf("kamera yok: %q", g)
	}
	if d := l[1].(eSayfaGonder).veri.(KameraDurumu); d != (KameraDurumu{Durum: "yok"}) || c.gorunum().Kamera {
		t.Fatalf("kamera yok yaniti: %+v", d)
	}
	if l := c.isle(oSayfaKamera{ac: false}); eylemYazi(l) != "sayfa(masa_kamera_durum)" || l[0].(eSayfaGonder).veri.(KameraDurumu).Durum != "yok" {
		t.Fatalf("kamera yokken kapat istegi: %q", eylemYazi(l))
	}

	// Kamera kurucusu olan ajan (sinama): acik pencerede sesle acilir.
	c = cekirdek{kameraVar: true}
	yap(&c, servisOlayi, ayarAcik)
	if g := eylemYazi(c.isle(oSayfaKamera{ac: true})); g != "" {
		t.Fatalf("pencere kapaliyken kamera acilmamali: %q", g)
	}
	if g := eylemYazi(c.isle(oAlkis{an: t0.Add(-sn(1))})); g != "vekil,ac" || c.kamera != kKapali {
		t.Fatalf("alkis pencereyi acar, kamerayi acmaz: %q %v", g, c.kamera)
	}
	if g := eylemYazi(c.isle(oSayfaKamera{ac: true})); g != "" {
		t.Fatalf("pencere acilirken kamera acilmamali: %q", g)
	}
	yap(&c, oPencereHazir{ayar: &MerkezAyari{Dinleme: true, Hassasiyet: 5}, an: t0})
	if c.kamera != kKapali || c.gorunum().Kamera {
		t.Fatal("pencere acilinca kamera kapali kalmali (sesle acilir)")
	}
	l = c.isle(oSayfaKamera{ac: true})
	if g := eylemYazi(l); g != "kameraAc,sayfa(masa_kamera_durum)" || !c.gorunum().Kamera || l[1].(eSayfaGonder).veri.(KameraDurumu) != (KameraDurumu{Durum: "aciliyor"}) {
		t.Fatalf("kamera acilmali, sayfaya hemen 'aciliyor': %q", g)
	}
	if g := eylemYazi(c.isle(oSayfaKamera{ac: true})); g != "" {
		t.Fatalf("acilirken ikinci istek: %q", g)
	}
	// Ilk acilista dosyalar indirilirken sayfaya "hazirlaniyor"; baska ilerleme yok sayilir.
	l = c.isle(oKameraIlerleme{durum: KameraHazirlaniyor})
	if g := eylemYazi(l); g != "gunluk,sayfa(masa_kamera_durum)" || l[1].(eSayfaGonder).veri.(KameraDurumu) != (KameraDurumu{Durum: "hazirlaniyor"}) {
		t.Fatalf("hazirlaniyor: %q", g)
	}
	if g := eylemYazi(c.isle(oKameraIlerleme{durum: "baska"})); g != "" {
		t.Fatalf("bilinmeyen ilerleme: %q", g)
	}
	// Acilirken "dur": el kontrolu henuz yok, yok sayilir.
	if g := eylemYazi(c.isle(oSayfaEl{dur: true})); g != "gunluk" {
		t.Fatalf("acilirken dur: %q", g)
	}
	l = c.isle(oKameraSonucu{})
	if eylemYazi(l) != "sayfa(masa_kamera_durum)" || l[0].(eSayfaGonder).veri.(KameraDurumu) != (KameraDurumu{Acik: true, Durum: "acik"}) {
		t.Fatalf("kamera acildi yaniti: %q", eylemYazi(l))
	}
	if g := c.gorunum(); !g.Kamera || g.Aciklama != "masa penceresi açık; kamera ve el kontrolü açık" || !g.Bilgi().Kamera {
		t.Fatalf("kamera acikken gorunum: %+v", g)
	}
	// "dur" sozu: el kontrolu BEKLEME'ye; kamera ve pencere acik kalir.
	l = c.isle(oSayfaEl{dur: true, neden: "dur sözü"})
	if g := eylemYazi(l); g != "kameraBeklet,gunluk" || l[0].(eKameraBeklet).neden != "dur sözü" || !c.gorunum().Kamera || c.pencere != pAcik {
		t.Fatalf("dur: %q", g)
	}
	if g := eylemYazi(c.isle(oSayfaEl{dur: false})); g != "" {
		t.Fatalf("dur:false: %q", g)
	}
	if c.isle(oKameraIlerleme{durum: KameraHazirlaniyor}) != nil {
		t.Fatal("acikken ilerleme yok sayilmali")
	}
	// Alkisla kapatma (koruma sonrasi): kamera hemen, sonra pencere.
	c.sayfaBirak = true
	if g := eylemYazi(c.isle(oAlkis{an: t0.Add(sn(10))})); g != "gunluk,kameraKapat,sayfa(masa_birak),kapatmaZamanla" || c.gorunum().Kamera {
		t.Fatalf("alkisla kapatmada kamera hemen kapanmali: %q", g)
	}

	// Her kapanis yolu kamerayi kapatir.
	for ad, o := range map[string]any{
		"elle_kapat":   oElleKapat{},
		"sayfa_kapat":  oSayfaKapat{neden: "soz"},
		"kilit":        oKilit{kilitli: true},
		"duraklat":     oYerelDuraklat{acik: true},
		"merkez_koptu": oServis{bagli: true, merkezBagli: false, ajan: "aj_000000000001"},
		"masa_kapali":  oServis{bagli: true, merkezBagli: true, masaKapali: true, ajan: "aj_000000000001"},
		"pencere_oldu": oPencereBitti{},
		"durdur":       oDurdur{},
	} {
		c := cekirdek{kameraVar: true}
		yap(&c, servisOlayi, ayarAcik, oAlkis{an: t0.Add(-sn(1))}, oPencereHazir{ayar: &MerkezAyari{Dinleme: true, Hassasiyet: 5}, an: t0},
			oSayfaKamera{ac: true}, oKameraSonucu{})
		if !c.gorunum().Kamera {
			t.Fatalf("%s: kamera acik olmali", ad)
		}
		g := eylemYazi(c.isle(o))
		kam, pen := -1, -1
		for i, e := range strings.Split(g, ",") {
			switch e {
			case "kameraKapat":
				kam = i
			case "kapat":
				pen = i
			}
		}
		if kam < 0 || pen < 0 || kam > pen {
			t.Errorf("%s: kamera pencereden once kapanmali: %q", ad, g)
		}
		if c.gorunum().Kamera || c.kamera != kKapali {
			t.Errorf("%s: kamera kapali olmali", ad)
		}
	}

	// Sesle kapatma, hata ve kendiliginden bitis.
	c = cekirdek{kameraVar: true}
	yap(&c, servisOlayi, ayarAcik, oAlkis{an: t0.Add(-sn(1))}, oPencereHazir{ayar: &MerkezAyari{Dinleme: true, Hassasiyet: 5}, an: t0},
		oSayfaKamera{ac: true}, oKameraSonucu{})
	if g := eylemYazi(c.isle(oSayfaKamera{ac: false})); g != "kameraKapat,sayfa(masa_kamera_durum)" || c.gorunum().Kamera || c.pencere != pAcik {
		t.Fatalf("sesle kapatma (pencere acik kalir): %q", g)
	}
	yap(&c, oSayfaKamera{ac: true})
	if l := c.isle(oKameraSonucu{hata: errors.New("kamera bulunamadı")}); eylemYazi(l) != "gunluk,sayfa(masa_kamera_durum)" ||
		l[1].(eSayfaGonder).veri.(KameraDurumu).Durum != "hata" || c.gorunum().Kamera {
		t.Fatalf("kamera acilamadi: %q", eylemYazi(l))
	}
	yap(&c, oSayfaKamera{ac: true}, oKameraSonucu{})
	if g := eylemYazi(c.isle(oKameraBitti{})); g != "gunluk,sayfa(masa_kamera_durum)" || c.gorunum().Kamera {
		t.Fatalf("kamera kendiliginden bitti: %q", g)
	}
	// Tepsiden "Kamerayı kapat": kamera kapanir, pencere acik kalir, sayfa "kapali/tepsi" alir.
	yap(&c, oSayfaKamera{ac: true}, oKameraSonucu{})
	l = c.isle(oElleKameraKapat{})
	if g := eylemYazi(l); g != "kameraKapat,sayfa(masa_kamera_durum)" || c.gorunum().Kamera || c.pencere != pAcik ||
		l[1].(eSayfaGonder).veri.(KameraDurumu) != (KameraDurumu{Durum: "kapali", Neden: "tepsi"}) {
		t.Fatalf("tepsiden kamera kapatma: %q", g)
	}
	if g := eylemYazi(c.isle(oElleKameraKapat{})); g != "" {
		t.Fatalf("kapaliyken tepsiden kapatma: %q", g)
	}
	yap(&c, oSayfaKamera{ac: true}, oElleKapat{})
	if g := eylemYazi(c.isle(oKameraSonucu{})); g != "" || c.gorunum().Kamera {
		t.Fatalf("pencere kapanirken gec gelen kamera sonucu: %q", g)
	}
}
