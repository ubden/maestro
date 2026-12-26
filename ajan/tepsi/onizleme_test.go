package tepsi

import (
	"image"
	"image/color"
	"image/png"
	"os"
	"path/filepath"
	"strconv"
	"testing"
)

// Onizleme: MAESTRO_TEPSI_ONIZLEME bir klasorse simgeler PNG olarak oraya
// yazilir (gozle inceleme icin; CI'da atlanir). Her satir bir durum, her
// sutun bir boyut; koyu ve acik gorev cubugu zemininde 1x ve 8x buyutulmus.

// onizlemeOrtami, onizleme klasorudur (yoksa bos).
func onizlemeOrtami() string {
	k := os.Getenv("MAESTRO_TEPSI_ONIZLEME")
	if k != "" {
		_ = os.MkdirAll(k, 0o755)
	}
	return k
}

func onizlemeKlasoru(t *testing.T) string {
	k := onizlemeOrtami()
	if k == "" {
		t.Skip("MAESTRO_TEPSI_ONIZLEME yok")
	}
	return k
}

func pngYaz(t *testing.T, yol string, g image.Image) {
	f, err := os.Create(yol)
	if err != nil {
		t.Fatal(err)
	}
	defer f.Close()
	if err := png.Encode(f, g); err != nil {
		t.Fatal(err)
	}
	t.Logf("yazildi: %s", yol)
}

// bgraKoy, n px BGRA (ustten alta, onceden carpilmamis) goruntuyu zemine
// buyutme katsayisiyla yerlestirir.
func bgraKoy(hedef *image.RGBA, piks []byte, n, x0, y0, kat int) {
	for y := 0; y < n; y++ {
		for x := 0; x < n; x++ {
			i := (y*n + x) * 4
			a := float64(piks[i+3]) / 255
			for dy := 0; dy < kat; dy++ {
				for dx := 0; dx < kat; dx++ {
					z := hedef.RGBAAt(x0+x*kat+dx, y0+y*kat+dy)
					z.R = byte(float64(piks[i+2])*a + float64(z.R)*(1-a))
					z.G = byte(float64(piks[i+1])*a + float64(z.G)*(1-a))
					z.B = byte(float64(piks[i+0])*a + float64(z.B)*(1-a))
					hedef.SetRGBA(x0+x*kat+dx, y0+y*kat+dy, z)
				}
			}
		}
	}
}

func TestSimgeOnizleme(t *testing.T) {
	k := onizlemeKlasoru(t)
	type durum struct {
		bagli  bool
		isaret Isaret
	}
	durumlar := []durum{{true, IsaretYok}, {false, IsaretYok}, {true, IsaretMikrofon}, {true, IsaretPencere}, {true, IsaretDuraklat}, {true, IsaretKamera}}
	zeminler := []color.RGBA{{0x20, 0x20, 0x20, 0xFF}, {0xF3, 0xF3, 0xF3, 0xFF}}
	// 1x: her zeminde boyutlar yan yana
	for zi, z := range zeminler {
		g := image.NewRGBA(image.Rect(0, 0, 16+20+24+32+48+6*8, len(durumlar)*56))
		for i := range g.Pix {
			g.Pix[i] = []byte{z.R, z.G, z.B, z.A}[i%4]
		}
		for di, d := range durumlar {
			x := 8
			for _, n := range ikonBoyutlari {
				bgraKoy(g, goruntu(n, d.bagli, d.isaret), n, x, di*56+4, 1)
				x += n + 8
			}
		}
		ad := []string{"simge-koyu-1x.png", "simge-acik-1x.png"}[zi]
		pngYaz(t, filepath.Join(k, ad), g)
	}
	// 8x: 16, 20 ve 24 px buyutulmus (koyu ve acik)
	for _, n := range []int{16, 20, 24, 32} {
		kat := 8
		if n > 24 {
			kat = 4
		}
		g := image.NewRGBA(image.Rect(0, 0, len(durumlar)*(n*kat+8), 2*(n*kat+8)))
		for zi, z := range zeminler {
			for y := zi * (n*kat + 8); y < (zi+1)*(n*kat+8); y++ {
				for x := 0; x < g.Bounds().Dx(); x++ {
					g.SetRGBA(x, y, z)
				}
			}
			for di, d := range durumlar {
				bgraKoy(g, goruntu(n, d.bagli, d.isaret), n, di*(n*kat+8)+4, zi*(n*kat+8)+4, kat)
			}
		}
		pngYaz(t, filepath.Join(k, "simge-"+strconv.Itoa(n)+"px-buyuk.png"), g)
	}
}
