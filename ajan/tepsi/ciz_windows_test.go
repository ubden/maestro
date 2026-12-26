//go:build windows

package tepsi

import (
	"image"
	"image/color"
	"path/filepath"
	"testing"
	"time"

	"github.com/ubden/maestro/ajan/oturumipc"
	"github.com/ubden/maestro/protokol"
)

// Ekransiz cizim sinamasi: menu ve ayrinti penceresi bellek DC'sindeki DIB'e
// gercek GDI yazilariyla cizilir; piksel denetlenir, MAESTRO_TEPSI_ONIZLEME
// varsa PNG olarak yazilir. Pencere acilmaz.

func ornekOzet(simdi time.Time) durumOzeti {
	kanal := make(chan MasaGosterim)
	kk := make(chan KullanimGosterim)
	return durumOzeti{
		Ayar: Ayar{Surum: "0.7.16", Exe: `C:\Program Files\Maestro\maestro-ajan-istemci.exe`, Masa: &MasaAyari{Gosterimler: kanal}, Kullanim: &KullanimAyari{Gosterimler: kk}},
		Son: Gosterim{Servis: true, Durum: &oturumipc.Durum{
			Surum: "0.7.16", Bagli: true, AjanID: "aj_0123456789ab", Ad: "Ana PC", Merkez: "wss://maestro.ornek.com/ajan",
			SonGorev:  &oturumipc.SonGorev{Tur: "ekran", Kod: 0, Bitis: simdi.Add(-3 * time.Minute)},
			Kod:       &oturumipc.KodDurumu{Islem: protokol.IslemDurdur, Bitis: simdi.Add(10 * time.Minute)},
			Oturumlar: []oturumipc.OturumDurumu{{OturumOzeti: protokol.OturumOzeti{Kimlik: 1, Kullanici: "kullanici", Yardimci: true}}},
			Izinler:   &protokol.AjanIzinleri{Masa: true, Dinleme: true, El: false},
		}},
		Masa:     &MasaGosterim{Aciklama: "çift alkış dinleniyor", Mikrofon: true, KameraVar: true, Acilabilir: true, IzinVar: true, MasaIzni: true, DinlemeIzni: true},
		Kullanim: &KullanimGosterim{SonEkran: simdi.Add(-2 * time.Minute), EkranAlani: "monitör 1"},
		SonBagli: simdi,
		Simdi:    simdi,
	}
}

// cizPNG, tuvali RGBA goruntuye cevirir (GDI alfa yazmaz; opak).
func cizPNG(t *tuval) *image.RGBA {
	g := image.NewRGBA(image.Rect(0, 0, t.G, t.Y))
	for y := 0; y < t.Y; y++ {
		for x := 0; x < t.G; x++ {
			r := t.renk(x, y)
			g.SetRGBA(x, y, color.RGBA{r.R, r.G, r.B, 0xFF})
		}
	}
	return g
}

func menuCizimi(t *testing.T, m menuModeli, olcek float64, vurgu int) *image.RGBA {
	t.Helper()
	_, g, y := menuYerlesimi(m, olcek)
	d, err := yeniDibTuval(g, y)
	if err != nil {
		t.Fatal(err)
	}
	defer d.birak()
	yt := yaziTipleriKur(d.dc, olcek)
	defer yt.birak()
	yt.yaz(d.dc, menuCiz(d.tuval, m, olcek, vurgu, -1, yt.olcucu(d.dc)))
	return cizPNG(d.tuval)
}

func ayrintiCizimi(t *testing.T, m ayrintiModeli, olcek float64, durum ayrintiDurumu) (*image.RGBA, ayrintiYerlesimi) {
	t.Helper()
	gecici, err := yeniDibTuval(1, 1)
	if err != nil {
		t.Fatal(err)
	}
	defer gecici.birak()
	yt := yaziTipleriKur(gecici.dc, olcek)
	defer yt.birak()
	yer := ayrintiYerles(m, olcek, yt.olcucu(gecici.dc))
	d, err := yeniDibTuval(yer.G, yer.Y)
	if err != nil {
		t.Fatal(err)
	}
	defer d.birak()
	yt.yaz(d.dc, ayrintiCiz(d.tuval, m, yer, olcek, durum, yt.olcucu(d.dc)))
	return cizPNG(d.tuval), yer
}

func parlak(c color.RGBA) int { return (int(c.R) + int(c.G) + int(c.B)) / 3 }

func TestMenuCizimi(t *testing.T) {
	simdi := time.Now()
	o := ornekOzet(simdi)
	m := menuKur(o)
	for _, olcek := range []float64{1, 1.5, 2} {
		g := menuCizimi(t, m, olcek, sonrakiEtkin(m, -1, 1))
		// zemin yuzey-1, baslikta parlak cekirdek, altinda spektrum
		if c := g.RGBAAt(g.Bounds().Dx()-2, g.Bounds().Dy()-2); c.R != pYuzey1.R || c.G != pYuzey1.G || c.B != pYuzey1.B {
			t.Errorf("%.1fx: zemin yuzey-1 olmali: %v", olcek, c)
		}
		cx, cy := px(15, olcek)+px(32, olcek)/2, px(menuBasBoyu, olcek)/2
		if c := g.RGBAAt(cx, cy); c.B < 220 || parlak(c) < 180 {
			t.Errorf("%.1fx: baslik cekirdegi parlak olmali: %v", olcek, c)
		}
		sy := px(menuBasBoyu, olcek) - 1
		if sol, sag := g.RGBAAt(2, sy), g.RGBAAt(g.Bounds().Dx()-3, sy); sol.B < 150 || sag.G < 120 || sag.R > 100 {
			t.Errorf("%.1fx: spektrum cizgisi (Cyan -> Emerald) olmali: %v %v", olcek, sol, sag)
		}
		// yazilar cizildi: baslik satirinda acik pikseller
		acik := 0
		for y := 0; y < px(menuBasBoyu, olcek)/2; y++ {
			for x := px(59, olcek); x < px(130, olcek); x++ {
				if parlak(g.RGBAAt(x, y)) > 180 {
					acik++
				}
			}
		}
		if acik < 20 {
			t.Errorf("%.1fx: \"Maestro\" basligi cizilmemis (%d acik piksel)", olcek, acik)
		}
		if k := onizlemeYolu(); k != "" {
			pngYaz(t, filepath.Join(k, "menu-"+olcekAdi(olcek)+".png"), g)
		}
	}
	if k := onizlemeYolu(); k != "" {
		// devre disi secenekler (merkezden kapali), kamera acik, servis yok
		kapali := ornekOzet(simdi)
		kapali.Masa = &MasaGosterim{Aciklama: "Maestro'ya konuşma merkezden kapalı (yalnız yönetilir)", IzinVar: true}
		kapali.Son.Durum.Izinler = &protokol.AjanIzinleri{}
		pngYaz(t, filepath.Join(k, "menu-izin-kapali.png"), menuCizimi(t, menuKur(kapali), 1.5, -1))
		kamera := ornekOzet(simdi)
		kamera.Masa = &MasaGosterim{Aciklama: "masa penceresi açık", Mikrofon: true, Pencere: true, Kamera: true, KameraVar: true, IzinVar: true, MasaIzni: true, DinlemeIzni: true, ElIzni: true}
		kamera.Kullanim = &KullanimGosterim{Kullaniyor: true, Tur: "fare"}
		pngYaz(t, filepath.Join(k, "menu-kamera.png"), menuCizimi(t, menuKur(kamera), 1.5, -1))
		yok := durumOzeti{Ayar: Ayar{Surum: "0.7.16"}, Simdi: simdi}
		pngYaz(t, filepath.Join(k, "menu-servis-yok.png"), menuCizimi(t, menuKur(yok), 1.5, -1))
	}
}

func TestAyrintiCizimi(t *testing.T) {
	simdi := time.Now()
	o := ornekOzet(simdi)
	for _, olcek := range []float64{1, 1.5, 2} {
		g, yer := ayrintiCizimi(t, ayrintiKur(o), olcek, ayrintiDurumu{Kopyalandi: -1, Uzerinde: ayrintiHedefi{Tur: hedefKopyala, Sira: 3}})
		if g.Bounds().Dx() != px(aGenislikIk, olcek) || yer.Y < px(300, olcek) {
			t.Errorf("%.1fx: boyut %v", olcek, g.Bounds())
		}
		if len(yer.Kopyala) != 1 {
			t.Errorf("%.1fx: kimlik icin tek kopyala dugmesi olmali: %v", olcek, yer.Kopyala)
		}
		if h := ayrintiIsabet(yer, (yer.Kapat.Sol+yer.Kapat.Sag)/2, (yer.Kapat.Ust+yer.Kapat.Alt)/2); h.Tur != hedefKapat {
			t.Errorf("%.1fx: kapat isabeti: %+v", olcek, h)
		}
		if k := onizlemeYolu(); k != "" {
			pngYaz(t, filepath.Join(k, "ayrinti-"+olcekAdi(olcek)+".png"), g)
		}
	}
	g, _ := ayrintiCizimi(t, durdurKur(o), 1.5, ayrintiDurumu{Kopyalandi: 2})
	if k := onizlemeYolu(); k != "" {
		pngYaz(t, filepath.Join(k, "durdur.png"), g)
	}
}

func onizlemeYolu() string { return onizlemeOrtami() }

func olcekAdi(o float64) string {
	switch o {
	case 1:
		return "100"
	case 1.5:
		return "150"
	case 2:
		return "200"
	}
	return "x"
}

// TestBalonSimgesi: bildirim balonunun buyuk simgesi (noktasiz cekirdek)
// Windows simgesi olarak kurulabilir.
func TestBalonSimgesi(t *testing.T) {
	if balonSimgesi() == 0 {
		t.Fatal("bildirim simgesi kurulamadi")
	}
	if balonSimgesi() != balonSimgesi() {
		t.Fatal("simge bir kez kurulmali")
	}
}
