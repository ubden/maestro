//go:build windows

package tepsi

import (
	"image"
	"path/filepath"
	"testing"
	"time"
)

// TestMikrofonUyarisiCizimi: sessiz mikrofon uyarisi gercek GDI olcumuyle
// menunun genisligine sarilir (modelAl ile ayni), her satir sigar, uyari
// Amber cizilir. MAESTRO_TEPSI_ONIZLEME varsa menu ve ayrinti PNG'leri.
func TestMikrofonUyarisiCizimi(t *testing.T) {
	o := ornekOzet(time.Now())
	o.Masa = &MasaGosterim{Kip: "mikrofon_sessiz", Aciklama: "mikrofon ses vermiyor: " + dizi, Mikrofon: true, KameraVar: true, Acilabilir: true,
		IzinVar: true, MasaIzni: true, DinlemeIzni: true, MikAygit: dizi, MikSessiz: true, MikTaban: -119, MikTabanVar: true}
	for _, olcek := range []float64{1, 1.5, 2} {
		gecici, err := yeniDibTuval(1, 1)
		if err != nil {
			t.Fatal(err)
		}
		yt := yaziTipleriKur(gecici.dc, olcek)
		olc := yt.olcucu(gecici.dc)
		genislik := px(menuGenislik, olcek) - px(46, olcek) - px(14, olcek)
		m := menuSar(menuKur(o), genislik, func(s string) int { return olc(s, yaziDeger) })
		satir := 0
		for _, x := range m.Ogeler {
			if x.Tur == ogeDurum && olc(x.Metin, yaziDeger) > genislik {
				t.Errorf("%.1fx: sigmayan satir %q", olcek, x.Metin)
			}
			if x.MetinTon == tonUyari {
				satir++
			}
		}
		yt.birak()
		gecici.birak()
		if satir < 2 {
			t.Errorf("%.1fx: uyari en az iki satira sarilmali (%d)", olcek, satir)
		}
		g := menuCizimi(t, m, olcek, -1)
		if n := amberSay(g); n < 30 {
			t.Errorf("%.1fx: Amber uyari cizilmemis (%d piksel)", olcek, n)
		}
		if k := onizlemeYolu(); k != "" {
			pngYaz(t, filepath.Join(k, "menu-mik-sessiz-"+olcekAdi(olcek)+".png"), g)
		}
	}
	if k := onizlemeYolu(); k != "" {
		g, _ := ayrintiCizimi(t, ayrintiKur(o), 1.5, ayrintiDurumu{Kopyalandi: -1})
		pngYaz(t, filepath.Join(k, "ayrinti-mik-sessiz.png"), g)
		y := ornekOzet(time.Now())
		y.Masa.MikAygit, y.Masa.MikSecim, y.Masa.MikYedek, y.Masa.MikTaban, y.Masa.MikTabanVar = dizi, "Mikrofon (HD Pro Webcam C920)", true, -71, true
		pngYaz(t, filepath.Join(k, "menu-mik-yedek.png"), menuCizimi(t, menuSar(menuKur(y), 244, func(s string) int { return 7 * len([]rune(s)) }), 1.5, -1))
		g, _ = ayrintiCizimi(t, ayrintiKur(y), 1.5, ayrintiDurumu{Kopyalandi: -1})
		pngYaz(t, filepath.Join(k, "ayrinti-mik-yedek.png"), g)
	}
}

// amberSay, Amber'e yakin piksel sayisidir.
func amberSay(g *image.RGBA) int {
	n := 0
	b := g.Bounds()
	for y := b.Min.Y; y < b.Max.Y; y++ {
		for x := b.Min.X; x < b.Max.X; x++ {
			c := g.RGBAAt(x, y)
			if c.R > 200 && c.G > 120 && c.G < 185 && c.B < 70 {
				n++
			}
		}
	}
	return n
}
