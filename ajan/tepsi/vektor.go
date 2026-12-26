package tepsi

import (
	"image"
	"math"
)

// Kucuk vektor cizici: menu ve ayrinti penceresinin sekilleri
// (yuvarlak dikdortgen, daire, halka, yay, cizgi, ucgen) imzali uzaklik
// alaniyla yumusatilarak BGRA bellek tuvaline cizilir. Yazilar burada
// degil, Windows'ta GDI ile (ClearType) cizilir; sekiller once, yazilar
// sonra (ciz.go). Bagimlilik yok; her sistemde sinanir.

// rgb, 0..255 renk.
type rgb struct{ R, G, B uint8 }

func onalti(v uint32) rgb { return rgb{uint8(v >> 16), uint8(v >> 8), uint8(v)} }

// karistir, a'nin ustune b'yi alfa oraninda koyar.
func karistir(a, b rgb, alfa float64) rgb {
	k := func(x, y uint8) uint8 { return uint8(math.Round(float64(x)*(1-alfa) + float64(y)*alfa)) }
	return rgb{k(a.R, b.R), k(a.G, b.G), k(a.B, b.B)}
}

// tuval, opak BGRA piksellerdir (ustten alta; Windows DIB ile ayni duzen).
type tuval struct {
	G, Y int
	Piks []byte
}

func yeniTuval(g, y int) *tuval { return &tuval{G: g, Y: y, Piks: make([]byte, g*y*4)} }

func (t *tuval) koy(x, y int, r rgb, alfa float64) {
	if x < 0 || y < 0 || x >= t.G || y >= t.Y || alfa <= 0 {
		return
	}
	if alfa > 1 {
		alfa = 1
	}
	i := (y*t.G + x) * 4
	b := func(eski, yeni uint8) uint8 { return uint8(math.Round(float64(eski)*(1-alfa) + float64(yeni)*alfa)) }
	t.Piks[i] = b(t.Piks[i], r.B)
	t.Piks[i+1] = b(t.Piks[i+1], r.G)
	t.Piks[i+2] = b(t.Piks[i+2], r.R)
	t.Piks[i+3] = 0xFF
}

// Renk, (x, y) pikselinin rengidir (sinama ve onizleme).
func (t *tuval) renk(x, y int) rgb {
	i := (y*t.G + x) * 4
	return rgb{t.Piks[i+2], t.Piks[i+1], t.Piks[i]}
}

func (t *tuval) doldur(r rgb) {
	for i := 0; i < len(t.Piks); i += 4 {
		t.Piks[i], t.Piks[i+1], t.Piks[i+2], t.Piks[i+3] = r.B, r.G, r.R, 0xFF
	}
}

// alan, imzali uzaklik islevini (piksel; icerisi negatif) kutu icinde
// boyar. Ortulme 0.5-d ile yumusatilir (bir piksellik kenar).
func (t *tuval) alan(x0, y0, x1, y1 float64, r rgb, alfa float64, sdf func(x, y float64) float64) {
	ax, ay := int(math.Floor(x0-1)), int(math.Floor(y0-1))
	bx, by := int(math.Ceil(x1+1)), int(math.Ceil(y1+1))
	if ax < 0 {
		ax = 0
	}
	if ay < 0 {
		ay = 0
	}
	if bx > t.G {
		bx = t.G
	}
	if by > t.Y {
		by = t.Y
	}
	for y := ay; y < by; y++ {
		for x := ax; x < bx; x++ {
			d := sdf(float64(x)+0.5, float64(y)+0.5)
			if o := math.Max(0, math.Min(1, 0.5-d)); o > 0 {
				t.koy(x, y, r, o*alfa)
			}
		}
	}
}

func yuvarlakSDF(x, y, cx, cy, yg, yy, r float64) float64 {
	qx := math.Abs(x-cx) - (yg - r)
	qy := math.Abs(y-cy) - (yy - r)
	return math.Hypot(math.Max(qx, 0), math.Max(qy, 0)) + math.Min(math.Max(qx, qy), 0) - r
}

// yuvarlakDikdortgen, dolu yuvarlatilmis dikdortgendir.
func (t *tuval) yuvarlakDikdortgen(x, y, g, h, r float64, renk rgb, alfa float64) {
	r = math.Min(r, math.Min(g, h)/2)
	cx, cy := x+g/2, y+h/2
	t.alan(x, y, x+g, y+h, renk, alfa, func(px, py float64) float64 { return yuvarlakSDF(px, py, cx, cy, g/2, h/2, r) })
}

// yuvarlakCerceve, yuvarlatilmis dikdortgenin k kalinlikli kenaridir (ice dogru).
func (t *tuval) yuvarlakCerceve(x, y, g, h, r, k float64, renk rgb, alfa float64) {
	r = math.Min(r, math.Min(g, h)/2)
	cx, cy := x+g/2, y+h/2
	t.alan(x, y, x+g, y+h, renk, alfa, func(px, py float64) float64 {
		d := yuvarlakSDF(px, py, cx, cy, g/2, h/2, r)
		return math.Abs(d+k/2) - k/2
	})
}

// daire, dolu dairedir.
func (t *tuval) daire(cx, cy, r float64, renk rgb, alfa float64) {
	t.alan(cx-r, cy-r, cx+r, cy+r, renk, alfa, func(x, y float64) float64 { return math.Hypot(x-cx, y-cy) - r })
}

// halka, k kalinlikli cemberdir.
func (t *tuval) halka(cx, cy, r, k float64, renk rgb, alfa float64) {
	t.alan(cx-r-k, cy-r-k, cx+r+k, cy+r+k, renk, alfa, func(x, y float64) float64 { return math.Abs(math.Hypot(x-cx, y-cy)-r) - k/2 })
}

// yay, bas'tan bit'e (radyan; saat yonunde, y asagi) k kalinlikli yuvarlak
// uclu yaydir.
func (t *tuval) yay(cx, cy, r, k, bas, bit float64, renk rgb, alfa float64) {
	for bit < bas {
		bit += 2 * math.Pi
	}
	u1x, u1y := cx+r*math.Cos(bas), cy+r*math.Sin(bas)
	u2x, u2y := cx+r*math.Cos(bit), cy+r*math.Sin(bit)
	t.alan(cx-r-k, cy-r-k, cx+r+k, cy+r+k, renk, alfa, func(x, y float64) float64 {
		a := math.Atan2(y-cy, x-cx)
		for a < bas {
			a += 2 * math.Pi
		}
		if a <= bit {
			return math.Abs(math.Hypot(x-cx, y-cy)-r) - k/2
		}
		return math.Min(math.Hypot(x-u1x, y-u1y), math.Hypot(x-u2x, y-u2y)) - k/2
	})
}

func parcaUzakligi(x, y, ax, ay, bx, by float64) float64 {
	dx, dy := bx-ax, by-ay
	l := dx*dx + dy*dy
	h := 0.0
	if l > 0 {
		h = math.Max(0, math.Min(1, ((x-ax)*dx+(y-ay)*dy)/l))
	}
	return math.Hypot(x-ax-h*dx, y-ay-h*dy)
}

// cizgi, k kalinlikli yuvarlak uclu dogru parcasidir.
func (t *tuval) cizgi(ax, ay, bx, by, k float64, renk rgb, alfa float64) {
	t.alan(math.Min(ax, bx)-k, math.Min(ay, by)-k, math.Max(ax, bx)+k, math.Max(ay, by)+k, renk, alfa, func(x, y float64) float64 {
		return parcaUzakligi(x, y, ax, ay, bx, by) - k/2
	})
}

// ucgen, dolu ucgendir (kose yumusatmasi r).
func (t *tuval) ucgen(ax, ay, bx, by, cx, cy, r float64, renk rgb, alfa float64) {
	kenar := func(x, y, px, py, qx, qy float64) float64 {
		// (p->q) kenarina imzali uzaklik (saat yonundeki ucgen icin icerisi negatif)
		nx, ny := qy-py, -(qx - px)
		l := math.Hypot(nx, ny)
		return ((x-px)*nx + (y-py)*ny) / l
	}
	// yon: saat yonu degilse cevir
	if (bx-ax)*(cy-ay)-(by-ay)*(cx-ax) < 0 {
		bx, by, cx, cy = cx, cy, bx, by
	}
	t.alan(math.Min(ax, math.Min(bx, cx))-r, math.Min(ay, math.Min(by, cy))-r, math.Max(ax, math.Max(bx, cx))+r, math.Max(ay, math.Max(by, cy))+r, renk, alfa,
		func(x, y float64) float64 {
			d := math.Max(kenar(x, y, ax, ay, bx, by), math.Max(kenar(x, y, bx, by, cx, cy), kenar(x, y, cx, cy, ax, ay)))
			return d - r
		})
}

// yatayGecis, soldan saga renk duraklariyla doldurulmus dikdortgendir
// (marka spektrumu: Cyan -> Violet %45 -> Emerald).
func (t *tuval) yatayGecis(x, y, g, h int, duraklar []rgb, konumlar []float64, alfa float64) {
	for px := x; px < x+g; px++ {
		u := float64(px-x) / math.Max(1, float64(g-1))
		r := duraklar[len(duraklar)-1]
		for i := 1; i < len(konumlar); i++ {
			if u <= konumlar[i] {
				k := (u - konumlar[i-1]) / (konumlar[i] - konumlar[i-1])
				r = karistir(duraklar[i-1], duraklar[i], k)
				break
			}
		}
		for py := y; py < y+h; py++ {
			t.koy(px, py, r, alfa)
		}
	}
}

// resim, onceden carpilmamis NRGBA goruntuyu (x, y)'ye koyar.
func (t *tuval) resim(g *image.NRGBA, x, y int) {
	b := g.Bounds()
	for py := b.Min.Y; py < b.Max.Y; py++ {
		for px := b.Min.X; px < b.Max.X; px++ {
			c := g.NRGBAAt(px, py)
			t.koy(x+px-b.Min.X, y+py-b.Min.Y, rgb{c.R, c.G, c.B}, float64(c.A)/255)
		}
	}
}
