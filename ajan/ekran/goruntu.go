package ekran

import (
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"fmt"
	"image"
	"image/jpeg"
	"image/png"

	"github.com/ubden/maestro/protokol"
)

// Kare, yakalanmis ekran parcasidir: BGRA, yukaridan asagi, satir boyu
// 4*Genislik. Yalniz bellekte tutulur; diske hicbir zaman yazilmaz.
type Kare struct {
	Genislik, Yukseklik int
	BGRA                []byte
}

// YeniKare, siyah kare kurar.
func YeniKare(g, y int) *Kare { return &Kare{Genislik: g, Yukseklik: y, BGRA: make([]byte, 4*g*y)} }

// Gecerli, karenin boyutlarinin tutarli oldugunu soyler.
func (k *Kare) Gecerli() bool {
	return k != nil && k.Genislik > 0 && k.Yukseklik > 0 && len(k.BGRA) == 4*k.Genislik*k.Yukseklik
}

// RGBA, kareyi saydamsiz image.RGBA'ya cevirir (B ile R yer degistirir, A 255).
func (k *Kare) RGBA() *image.RGBA {
	img := image.NewRGBA(image.Rect(0, 0, k.Genislik, k.Yukseklik))
	p, s := img.Pix, k.BGRA
	for i := 0; i+3 < len(s); i += 4 {
		p[i], p[i+1], p[i+2], p[i+3] = s[i+2], s[i+1], s[i], 255
	}
	return img
}

// Olcekle, kareyi alan ortalamasiyla (kutu suzgeci) g x y'ye kucultur.
// Buyutmez: hedef kaynaktan buyukse ya da esitse kareyi aynen dondurur.
func Olcekle(k *Kare, g, y int) *Kare {
	if g <= 0 || y <= 0 || (g >= k.Genislik && y >= k.Yukseklik) {
		return k
	}
	g, y = min(g, k.Genislik), min(y, k.Yukseklik)
	xs := araliklar(k.Genislik, g)
	ys := araliklar(k.Yukseklik, y)
	out := YeniKare(g, y)
	satir := 4 * k.Genislik
	toplam := make([]uint32, 4*g)
	for oy := 0; oy < y; oy++ {
		for i := range toplam {
			toplam[i] = 0
		}
		y0, y1 := ys[oy], ys[oy+1]
		for sy := y0; sy < y1; sy++ {
			kaynak := k.BGRA[sy*satir : (sy+1)*satir]
			for ox := 0; ox < g; ox++ {
				var b, gr, r, a uint32
				for sx := xs[ox]; sx < xs[ox+1]; sx++ {
					j := 4 * sx
					b += uint32(kaynak[j])
					gr += uint32(kaynak[j+1])
					r += uint32(kaynak[j+2])
					a += uint32(kaynak[j+3])
				}
				t := toplam[4*ox : 4*ox+4]
				t[0] += b
				t[1] += gr
				t[2] += r
				t[3] += a
			}
		}
		hedef := out.BGRA[oy*4*g : (oy+1)*4*g]
		for ox := 0; ox < g; ox++ {
			n := uint32((xs[ox+1] - xs[ox]) * (y1 - y0))
			for c := 0; c < 4; c++ {
				hedef[4*ox+c] = byte((toplam[4*ox+c] + n/2) / n)
			}
		}
	}
	return out
}

// araliklar, kaynak eksenini hedef hucrelerine boler: hucre i
// [a[i], a[i+1]) kaynak pikselleridir; her hucre en az bir pikseldir.
func araliklar(kaynak, hedef int) []int {
	a := make([]int, hedef+1)
	for i := 0; i <= hedef; i++ {
		a[i] = i * kaynak / hedef
	}
	for i := 1; i <= hedef; i++ {
		if a[i] <= a[i-1] {
			a[i] = a[i-1] + 1
		}
	}
	a[hedef] = kaynak
	return a
}

// VarsayilanKalite, JPEG kalitesinin varsayilanidir.
const VarsayilanKalite = 85

// Kodla, kareyi PNG (hizli sikistirma) ya da JPEG olarak kodlar.
func Kodla(k *Kare, bicim string, kalite int) ([]byte, string, error) {
	if !k.Gecerli() {
		return nil, "", fmt.Errorf("geçersiz kare")
	}
	var b bytes.Buffer
	switch bicim {
	case "", protokol.BicimPNG:
		e := png.Encoder{CompressionLevel: png.BestSpeed}
		if err := e.Encode(&b, k.RGBA()); err != nil {
			return nil, "", err
		}
		return b.Bytes(), protokol.BicimPNG, nil
	case protokol.BicimJPEG, "jpg":
		if kalite == 0 {
			kalite = VarsayilanKalite
		}
		if kalite < 1 || kalite > 100 {
			return nil, "", hataYap(protokol.HataGecersizArg, "JPEG kalitesi 1-100 olmalı (%d)", kalite)
		}
		if err := jpeg.Encode(&b, k.RGBA(), &jpeg.Options{Quality: kalite}); err != nil {
			return nil, "", err
		}
		return b.Bytes(), protokol.BicimJPEG, nil
	}
	return nil, "", hataYap(protokol.HataGecersizArg, "bilinmeyen biçim: %q (png ya da jpeg)", bicim)
}

// Ozet, SHA-256'nin onaltilik bicimidir.
func Ozet(b []byte) string {
	t := sha256.Sum256(b)
	return hex.EncodeToString(t[:])
}

// Varyans, karenin parlaklik (luma) varyansidir (her 4. satir ve sutun
// orneklenir). Bos (tek renk) karede 0'a yakindir; icerigi anlatmaz.
func Varyans(k *Kare) float64 {
	if !k.Gecerli() {
		return 0
	}
	var n, top, kare float64
	for y := 0; y < k.Yukseklik; y += 4 {
		for x := 0; x < k.Genislik; x += 4 {
			i := 4 * (y*k.Genislik + x)
			l := 0.114*float64(k.BGRA[i]) + 0.587*float64(k.BGRA[i+1]) + 0.299*float64(k.BGRA[i+2])
			n++
			top += l
			kare += l * l
		}
	}
	if n == 0 {
		return 0
	}
	ort := top / n
	return kare/n - ort*ort
}

// Fark, ayni boyuttaki iki karenin orneklenen piksellerinden degisenlerin
// oranidir (0-1); boyut tutmazsa 1. Yanip sonen imlec gibi kucuk degisimler
// cagiranin esiginin altinda kalir.
func Fark(a, b *Kare) float64 {
	if a == nil || b == nil || !a.Gecerli() || !b.Gecerli() || a.Genislik != b.Genislik || a.Yukseklik != b.Yukseklik {
		return 1
	}
	const adim = 6
	bakilan, degisen := 0, 0
	for y := adim / 2; y < a.Yukseklik; y += adim {
		for x := adim / 2; x < a.Genislik; x += adim {
			i := 4 * (y*a.Genislik + x)
			bakilan++
			for c := 0; c < 3; c++ {
				if d := int(a.BGRA[i+c]) - int(b.BGRA[i+c]); d > 12 || d < -12 {
					degisen++
					break
				}
			}
		}
	}
	if bakilan == 0 {
		return 0
	}
	return float64(degisen) / float64(bakilan)
}
