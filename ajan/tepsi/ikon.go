// Paket tepsi, oturum parcasinin bildirim alani (tepsi) simgesidir: markali
// acilir menu (durum, masa bolumu, kullanim, "Ayrıntı…", gecerli kod varken
// "Durdur…") ve ayrinti penceresi. Menu ve pencere Windows'ta kendi
// cizdigimiz yuzeylerdir (arayuz_windows.go); metinler ve secenek durumlari
// isletim sisteminden bagimsiz dosyalardadir (menu.go, ayrinti.go, masa.go,
// kullanim.go).
//
// Simge: web konsolunun ortasindaki reaktor
// cekirdegi (sunucu/pi/panel/static/app.js: parlayan cekirdek, kesik halkalar,
// camgobegi cizgi) koyu (Night) bir disk uzerinde. Logo kullanilmaz; kimligi
// cekirdek ve marka renkleri tasir. Her boyut piksel izgarasina oturtulmus
// olculerle ayri cizilir (16/20/24/32/48 px; 100-300 % olcek): dis halka
// eksenlerde tam bir piksel satirina duser, kucuk boyutta ic halka ve ince
// ayrintilar atlanir. Dis halkanin bosluklari kosegenlerdedir; durum noktalari
// tam o bosluklara oturur. Durum, onayli duzenle kose noktalaridir:
//   - sag alt: baglanti (Emerald bagli, Amber bagli degil); her zaman.
//   - sag ust: masa ve mikrofon (gizlilik kurali: mikrofon kullanilirken
//     her zaman kirmizi; pencere aciksa ortasi beyaz; dinleme tepsiden
//     duraklatildiysa gri).
//   - sol ust: kamera ile el kontrolu acik (Cyan; el bindirmesinin birincil
//     el rengiyle ayni).
//   - sag ust Amber: mikrofon ses vermiyor (dinleyici calisiyor
//     ama ses dijital sessizlikte: kapak ya da mikrofon tusu kapali olabilir).
//
// Noktalarin cevresinde Night halka vardir (acik ve koyu gorev cubugunda
// ayrissin). Cekirdek duruma gore degismez.
package tepsi

import (
	"bytes"
	"encoding/binary"
	"image"
	"image/color"
	"math"
	"sync"
)

// Isaret, simgenin masa noktasidir (Asama 7.5; yeri ve rengi yukarida).
type Isaret int

const (
	IsaretYok      Isaret = iota
	IsaretMikrofon        // sag ust kirmizi: alkis dinleyicisi mikrofonu dinliyor
	IsaretPencere         // sag ust ortasi beyaz kirmizi: masa penceresi acik (mikrofon sayfada)
	IsaretDuraklat        // sag ust gri: dinleme tepsiden duraklatildi (mikrofon kapali)
	// IsaretKamera (Asama 8.3): pencere isaretine ek olarak sol ustte Cyan
	// nokta: kamera ile el kontrolu acik.
	IsaretKamera
	// IsaretMikSessiz: sag ust Amber (uyari): alkis dinleyicisi
	// calisiyor ama mikrofon ses vermiyor (kapak ya da mikrofon tusu).
	IsaretMikSessiz
)

// Marka renkleri (sunucu/pi/panel/static/index.html :root ile ayni degerler).
var (
	renkBagli    = color.RGBA{0x10, 0xB9, 0x81, 0xFF} // Emerald
	renkBagliDeg = color.RGBA{0xF5, 0x9E, 0x0B, 0xFF} // Amber
	renkMikrofon = color.RGBA{0xD9, 0x77, 0x7A, 0xFF} // hata rengi (kilavuzda yok; panelle ayni)
	renkDuraklat = color.RGBA{0x98, 0xA0, 0xB8, 0xFF} // ikincil metin grisi (Night'tan turetilmis)
	renkKamera   = color.RGBA{0x00, 0xD4, 0xFF, 0xFF} // Cyan
	renkHalka    = color.RGBA{0x05, 0x06, 0x0F, 0xFF} // Night
	renkBeyaz    = color.RGBA{0xFF, 0xFF, 0xFF, 0xFF}
)

// ikonBoyutlari, ICO dosyasindaki goruntulerin kenar boylaridir (100, 125,
// 150, 200 ve 300 % olcek).
var ikonBoyutlari = []int{16, 20, 24, 32, 48}

// cekirdekOlcusu, n px cekirdegin piksel izgarasina oturtulmus olculeridir
// (piksel cinsinden; merkez n/2).
type cekirdekOlcusu struct {
	halkaR, halkaK float64 // dis halka yaricapi ve kalinligi
	bosluk         float64 // dis halkanin kosegen bosluklarinin yari acisi (radyan)
	icR, icK, icA  float64 // ic halka (yoksa icK 0) ve ortulmesi
	cekR           float64 // parlak cekirdegin yaricapi
	isikS          float64 // isiltinin yayilimi
	centik         bool    // dis halkanin disinda olcek centikleri (buyuk boyut)
}

func cekirdekOlculeri(n int) cekirdekOlcusu {
	f := float64(n)
	k := math.Max(1, math.Round(0.055*f))
	var r float64
	if int(k)%2 == 1 {
		r = math.Round(0.40*f-0.5) + 0.5 // tek kalinlik: eksende piksel merkezine
	} else {
		r = math.Round(0.40 * f) // cift kalinlik: piksel sinirina
	}
	o := cekirdekOlcusu{halkaR: r, halkaK: k, bosluk: 0.21, cekR: math.Max(1.6, 0.12*f), isikS: math.Max(1.9, 0.13*f)}
	if n >= 30 {
		o.icK = math.Max(1, math.Round(0.03*f))
		o.icR = math.Round(0.26*f-0.5) + 0.5
		o.icA = 0.55
	}
	o.centik = n >= 40
	return o
}

// Cekirdek renkleri.
var (
	cekCyan  = [3]float64{0x00, 0xD4, 0xFF}
	cekBeyaz = [3]float64{0xE6, 0xFB, 0xFF}
	diskIc   = [3]float64{0x0E, 0x16, 0x30} // diskin ortasi (Night'in acik tonu: derinlik)
	diskDis  = [3]float64{0x05, 0x06, 0x0F} // Night
)

// aciFarki, iki aci arasindaki en kisa fark (radyan, 0..pi).
func aciFarki(a, b float64) float64 {
	d := math.Mod(math.Abs(a-b), 2*math.Pi)
	if d > math.Pi {
		d = 2*math.Pi - d
	}
	return d
}

// cekirdekOrnek, n px cekirdegin (x, y) piksel noktasindaki rengi ve
// ortulmesidir (onceden carpilmamis; 0..255, 0..1).
func cekirdekOrnek(o cekirdekOlcusu, n int, x, y float64) (r, g, b, a float64) {
	m := float64(n) / 2
	dx, dy := x-m, y-m
	d := math.Hypot(dx, dy)
	if d > m {
		return 0, 0, 0, 0
	}
	aci := math.Atan2(dy, dx)
	// disk: ortasi biraz acik Night
	t := math.Min(1, d/m)
	c := [3]float64{}
	for i := range c {
		c[i] = diskIc[i] + (diskDis[i]-diskIc[i])*t*t
	}
	ust := func(renk [3]float64, alfa float64) {
		for i := range c {
			c[i] = c[i]*(1-alfa) + renk[i]*alfa
		}
	}
	// isilti (cekirdegin cevresi; eklemeli)
	isik := math.Exp(-(d * d) / (2 * o.isikS * o.isikS))
	for i := range c {
		c[i] = math.Min(255, c[i]+cekCyan[i]*isik*0.42)
	}
	// ic halka: uc yay, 60 derece donuk (web'deki egik halkalari cagristirir)
	if o.icK > 0 && math.Abs(d-o.icR) <= o.icK/2 {
		yay := false
		for _, merkez := range []float64{math.Pi / 6, math.Pi/6 + 2*math.Pi/3, math.Pi/6 + 4*math.Pi/3} {
			if aciFarki(aci, merkez) <= 0.85 {
				yay = true
			}
		}
		if yay {
			ust(cekCyan, o.icA)
		}
	}
	// dis halka: dort yay, bosluklar kosegenlerde (durum noktalarinin yeri)
	if math.Abs(d-o.halkaR) <= o.halkaK/2 {
		kosegen := false
		for _, kd := range []float64{math.Pi / 4, 3 * math.Pi / 4, -math.Pi / 4, -3 * math.Pi / 4} {
			if aciFarki(aci, kd) <= o.bosluk {
				kosegen = true
			}
		}
		if !kosegen {
			ust(cekCyan, 1)
		}
	}
	// olcek centikleri (buyuk boyut): her 30 derecede kisa cizgi
	if o.centik {
		ic, dis := o.halkaR+o.halkaK/2+1.2, o.halkaR+o.halkaK/2+2.6
		if d >= ic && d <= dis {
			for i := 0; i < 12; i++ {
				ca := float64(i) * math.Pi / 6
				if aciFarki(aci, ca) < 0.6/d && aciFarki(aci, math.Pi/4) > o.bosluk && aciFarki(aci, 3*math.Pi/4) > o.bosluk &&
					aciFarki(aci, -math.Pi/4) > o.bosluk && aciFarki(aci, -3*math.Pi/4) > o.bosluk {
					ust(cekCyan, 0.5)
				}
			}
		}
	}
	// parlak cekirdek: ortasi beyaza yakin, kenari Cyan
	if d <= o.cekR {
		k := d / o.cekR
		renk := [3]float64{}
		for i := range renk {
			renk[i] = cekBeyaz[i] + (cekCyan[i]-cekBeyaz[i])*k*k
		}
		ust(renk, 1)
	}
	return c[0], c[1], c[2], 1
}

var (
	tabanKilit sync.Mutex
	tabanlar   = map[int]*image.NRGBA{}
)

// taban, n px reaktor cekirdegidir (bir kez cizilir; 6x6 ornekle yumusatilir).
// Menu ve ayrinti penceresinin basligi da bunu kullanir.
func taban(n int) *image.NRGBA {
	tabanKilit.Lock()
	defer tabanKilit.Unlock()
	if t, ok := tabanlar[n]; ok {
		return t
	}
	const ornek = 6
	o := cekirdekOlculeri(n)
	t := image.NewNRGBA(image.Rect(0, 0, n, n))
	for py := 0; py < n; py++ {
		for px := 0; px < n; px++ {
			var tr, tg, tb, ta float64
			for sy := 0; sy < ornek; sy++ {
				for sx := 0; sx < ornek; sx++ {
					r, g, b, a := cekirdekOrnek(o, n, float64(px)+(float64(sx)+0.5)/ornek, float64(py)+(float64(sy)+0.5)/ornek)
					tr += r * a
					tg += g * a
					tb += b * a
					ta += a
				}
			}
			if ta > 0 {
				t.SetNRGBA(px, py, color.NRGBA{byte(math.Round(tr / ta)), byte(math.Round(tg / ta)), byte(math.Round(tb / ta)), byte(math.Round(255 * ta / (ornek * ornek)))})
			}
		}
	}
	tabanlar[n] = t
	return t
}

// nokta, kosedeki bir durum noktasidir (birim karede merkez ve renk).
type nokta struct {
	x, y   float64
	renk   color.RGBA
	merkez bool // ortasi beyaz
}

const (
	noktaYaricap  = 0.16
	halkaYaricap  = 0.235
	merkezYaricap = 0.065
)

// noktalar, baglanti ve masa durumuna gore kose noktalaridir.
func noktalar(bagli bool, i Isaret) []nokta {
	l := []nokta{{x: 0.79, y: 0.79, renk: renkBagliDeg}}
	if bagli {
		l[0].renk = renkBagli
	}
	switch i {
	case IsaretMikrofon:
		l = append(l, nokta{x: 0.79, y: 0.21, renk: renkMikrofon})
	case IsaretPencere:
		l = append(l, nokta{x: 0.79, y: 0.21, renk: renkMikrofon, merkez: true})
	case IsaretDuraklat:
		l = append(l, nokta{x: 0.79, y: 0.21, renk: renkDuraklat})
	case IsaretMikSessiz:
		l = append(l, nokta{x: 0.79, y: 0.21, renk: renkBagliDeg}) // Amber: uyari
	case IsaretKamera:
		l = append(l, nokta{x: 0.79, y: 0.21, renk: renkMikrofon, merkez: true}, nokta{x: 0.21, y: 0.21, renk: renkKamera})
	}
	return l
}

// ustRenk, birim karedeki noktanin uzerindeki nokta rengidir (yoksa false).
func ustRenk(x, y float64, l []nokta) (color.RGBA, bool) {
	for _, n := range l {
		switch u := math.Hypot(x-n.x, y-n.y); {
		case n.merkez && u <= merkezYaricap:
			return renkBeyaz, true
		case u <= noktaYaricap:
			return n.renk, true
		case u <= halkaYaricap:
			return renkHalka, true
		}
	}
	return color.RGBA{}, false
}

// goruntu, n x n BGRA pikselleri (ustten alta): cekirdek + kose noktalari
// (noktalar 4x4 orneklemeyle yumusatilir).
func goruntu(n int, bagli bool, isaret Isaret) []byte {
	return noktaliGoruntu(n, noktalar(bagli, isaret))
}

// noktaliGoruntu, cekirdegin ustune verilen noktalari koyar (l bos: yalniz
// cekirdek; bildirim balonu).
func noktaliGoruntu(n int, l []nokta) []byte {
	const ornek = 4
	t := taban(n)
	pikseller := make([]byte, n*n*4)
	for py := 0; py < n; py++ {
		for px := 0; px < n; px++ {
			tc := t.NRGBAAt(px, py)
			var tr, tg, tb, ta float64
			for sy := 0; sy < ornek; sy++ {
				for sx := 0; sx < ornek; sx++ {
					x := (float64(px) + (float64(sx)+0.5)/ornek) / float64(n)
					y := (float64(py) + (float64(sy)+0.5)/ornek) / float64(n)
					c, a := color.RGBA{tc.R, tc.G, tc.B, 0xFF}, float64(tc.A)/255
					if u, ok := ustRenk(x, y, l); ok {
						c, a = u, 1
					}
					tr += float64(c.R) * a
					tg += float64(c.G) * a
					tb += float64(c.B) * a
					ta += a
				}
			}
			i := (py*n + px) * 4
			if ta > 0 {
				pikseller[i+0] = byte(math.Round(tb / ta))
				pikseller[i+1] = byte(math.Round(tg / ta))
				pikseller[i+2] = byte(math.Round(tr / ta))
			}
			pikseller[i+3] = byte(math.Round(255 * ta / (ornek * ornek)))
		}
	}
	return pikseller
}

// dib, tek boyutun ICO icindeki DIB govdesidir: BITMAPINFOHEADER (yukseklik
// iki kat), alttan uste BGRA pikseller, sonra AND maskesi.
func dib(n int, bagli bool, isaret Isaret) []byte {
	return dibGovdesi(n, goruntu(n, bagli, isaret))
}

// cekirdekDib, durum noktasiz cekirdegin DIB govdesidir (bildirim balonu).
func cekirdekDib(n int) []byte { return dibGovdesi(n, noktaliGoruntu(n, nil)) }

func dibGovdesi(n int, pikseller []byte) []byte {
	maskeSatiri := ((n + 31) / 32) * 4
	var b bytes.Buffer
	baslik := struct {
		Boyut       uint32
		Genislik    int32
		Yukseklik   int32
		Duzlem      uint16
		Bit         uint16
		Sikistirma  uint32
		GoruntuBoyu uint32
		XPPM, YPPM  int32
		Renk, Onem  uint32
	}{40, int32(n), int32(2 * n), 1, 32, 0, uint32(n*n*4 + maskeSatiri*n), 0, 0, 0, 0}
	_ = binary.Write(&b, binary.LittleEndian, baslik)
	for y := n - 1; y >= 0; y-- {
		b.Write(pikseller[y*n*4 : (y+1)*n*4])
	}
	for y := n - 1; y >= 0; y-- {
		satir := make([]byte, maskeSatiri)
		for x := 0; x < n; x++ {
			if pikseller[(y*n+x)*4+3] == 0 {
				satir[x/8] |= 0x80 >> (x % 8) // saydam
			}
		}
		b.Write(satir)
	}
	return b.Bytes()
}

// ikonUret, baglanti ve masa durumuna gore cok boyutlu .ico dosyasini uretir.
func ikonUret(bagli bool, isaret Isaret) []byte {
	var govdeler [][]byte
	for _, n := range ikonBoyutlari {
		govdeler = append(govdeler, dib(n, bagli, isaret))
	}
	var b bytes.Buffer
	_ = binary.Write(&b, binary.LittleEndian, [3]uint16{0, 1, uint16(len(govdeler))})
	konum := 6 + 16*len(govdeler)
	for i, n := range ikonBoyutlari {
		_ = binary.Write(&b, binary.LittleEndian, struct {
			G, Y, Renk, Ayrilmis byte
			Duzlem, Bit          uint16
			Boyut, Konum         uint32
		}{byte(n), byte(n), 0, 0, 1, 32, uint32(len(govdeler[i])), uint32(konum)})
		konum += len(govdeler[i])
	}
	for _, g := range govdeler {
		b.Write(g)
	}
	return b.Bytes()
}

// Simgeler (bir kez uretilir).
var (
	IkonBagli      = ikonUret(true, IsaretYok)
	IkonBagliDegil = ikonUret(false, IsaretYok)

	ikonlar sync.Map // [2]int{bagli, isaret} -> []byte
)

// Ikon, baglanti noktasi ve masa isaretiyle simgedir (uretilip saklanir).
func Ikon(bagli bool, i Isaret) []byte {
	if i == IsaretYok {
		if bagli {
			return IkonBagli
		}
		return IkonBagliDegil
	}
	b := 0
	if bagli {
		b = 1
	}
	if v, ok := ikonlar.Load([2]int{b, int(i)}); ok {
		return v.([]byte)
	}
	v, _ := ikonlar.LoadOrStore([2]int{b, int(i)}, ikonUret(bagli, i))
	return v.([]byte)
}
