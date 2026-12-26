package ses

// Sinama derlemi: alkislar ve yanlis tetikleyebilecek sesler programla
// uretilir (16 kHz, float64). Sesler fiziksel olarak makul ama BASIT
// modellerdir; gercek odadaki basarim bu derlemden cikarilamaz.

import (
	"math"
	"math/rand/v2"
)

const fs = float64(AnalizHizi)

type biquad struct{ b0, b1, b2, a1, a2, x1, x2, y1, y2 float64 }

// yeniBiquad, RBJ yemek kitabi suzgecleri: "ag" alcak geciren, "yg" yuksek
// geciren, "bg" bant geciren (0 dB tepe).
func yeniBiquad(tur string, f, q float64) *biquad {
	w := 2 * math.Pi * f / fs
	al := math.Sin(w) / (2 * q)
	c := math.Cos(w)
	var b0, b1, b2 float64
	switch tur {
	case "ag":
		b0, b1, b2 = (1-c)/2, 1-c, (1-c)/2
	case "yg":
		b0, b1, b2 = (1+c)/2, -(1 + c), (1+c)/2
	default:
		b0, b1, b2 = al, 0, -al
	}
	a0 := 1 + al
	return &biquad{b0: b0 / a0, b1: b1 / a0, b2: b2 / a0, a1: -2 * c / a0, a2: (1 - al) / a0}
}

func (b *biquad) isle(x []float64) []float64 {
	y := make([]float64, len(x))
	for i, v := range x {
		o := b.b0*v + b.b1*b.x1 + b.b2*b.x2 - b.a1*b.y1 - b.a2*b.y2
		b.x2, b.x1, b.y2, b.y1 = b.x1, v, b.y1, o
		y[i] = o
	}
	return y
}

func suz(x []float64, tur string, f, q float64) []float64 { return yeniBiquad(tur, f, q).isle(x) }

func beyaz(r *rand.Rand, n int) []float64 {
	x := make([]float64, n)
	for i := range x {
		x[i] = r.NormFloat64()
	}
	return x
}

func ekle(hedef []float64, kaynak []float64, bas int, kazanc float64) {
	for i, v := range kaynak {
		if j := bas + i; j >= 0 && j < len(hedef) {
			hedef[j] += kazanc * v
		}
	}
}

func rms(x []float64) float64 {
	var e float64
	for _, v := range x {
		e += v * v
	}
	return math.Sqrt(e / math.Max(1, float64(len(x))))
}

// tepeCerceveDb, 5 ms pencerelerde en buyuk RMS (dBFS).
func tepeCerceveDb(x []float64) float64 {
	enb := 0.0
	for i := 0; i+adimOrnek <= len(x); i += adimOrnek {
		enb = math.Max(enb, rms(x[i:i+adimOrnek]))
	}
	return 20 * math.Log10(enb+1e-12)
}

// seviyele, sesi 5 ms tepe cercevesi db dBFS olacak bicimde olcekler.
func seviyele(x []float64, db float64) []float64 {
	k := math.Pow(10, (db-tepeCerceveDb(x))/20)
	for i := range x {
		x[i] *= k
	}
	return x
}

func us(r *rand.Rand, a, b float64) float64 { return a + (b-a)*r.Float64() }

func ms(v float64) int { return int(v * fs / 1000) }

// odaGurultusu, kahverengimsi (alcak agirlikli) ortam gurultusu, RMS db dBFS.
func odaGurultusu(r *rand.Rand, n int, db float64) []float64 {
	x := suz(beyaz(r, n), "ag", 1500, 0.7)
	y := beyaz(r, n)
	for i := range x {
		x[i] += 0.3 * y[i]
	}
	k := math.Pow(10, db/20) / rms(x)
	for i := range x {
		x[i] *= k
	}
	return x
}

// alkis: gurultu patlamasi (0.4-1.2 ms yukselis, 2.5-7 ms ussel sonum),
// el boslugu tinlamasi, istege bagli oda
// kuyrugu (dogrudan/yansiyan farki drDb, RT60 sn).
func alkis(r *rand.Rand, db, drDb, rt60 float64) []float64 {
	n := ms(40)
	g := beyaz(r, n)
	yuk, tau := us(r, 0.4, 1.2), us(r, 2.5, 7)
	zarf := make([]float64, n)
	for i := range zarf {
		t := float64(i) / fs * 1000
		if t < yuk {
			zarf[i] = t / yuk
		} else {
			zarf[i] = math.Exp(-(t - yuk) / tau)
		}
	}
	for i := range g {
		g[i] *= zarf[i]
	}
	// Iki el bicimi: kubbeli (gercek kayitlardaki gibi tinlama 0.6-1.3 kHz,
	// az tiz) ve duz (1.3-2.4 kHz, daha genis bantli).
	fc, q, genisPay, tinPay := us(r, 600, 1300), 2.0, 0.15, 2.0
	if r.IntN(2) == 0 {
		fc, q, genisPay, tinPay = us(r, 1300, 2400), 1.2, 0.5, 1.6
	}
	genis := suz(suz(g, "yg", 500, 0.7), "ag", 7000, 0.7)
	tin := suz(g, "bg", fc, q)
	govde := make([]float64, n)
	for i := range govde {
		govde[i] = genisPay*genis[i] + tinPay*tin[i]
	}
	if rt60 <= 0 {
		return seviyele(govde, db)
	}
	kn := int(rt60 * 1.2 * fs)
	kuyruk := suz(beyaz(r, kn), "ag", 5000, 0.7)
	for i := range kuyruk {
		t := float64(i) / fs
		kuyruk[i] *= math.Exp(-6.9 * t / rt60)
	}
	cikti := make([]float64, ms(3)+kn)
	seviyele(govde, 0)
	ekle(cikti, govde, 0, 1)
	k := math.Pow(10, drDb/20) / (rms(kuyruk[:min(len(kuyruk), adimOrnek)]) + 1e-12)
	ekle(cikti, kuyruk, ms(3), k)
	return seviyele(cikti, db)
}

// klavyeTusu: basma (2-3 sonumlu tinlama 1.5-6 kHz, 0.3-1.5 ms), dibe
// vurma (8-25 ms sonra, daha zayif), birakma (60-120 ms sonra).
func klavyeTusu(r *rand.Rand, db float64) []float64 {
	darbe := func(guc float64) []float64 {
		x := make([]float64, ms(8))
		for m := 0; m < 3; m++ {
			f, tau := us(r, 1500, 6000), us(r, 0.3, 1.5)
			faz := us(r, 0, 2*math.Pi)
			for i := range x {
				t := float64(i) / fs * 1000
				x[i] += math.Sin(2*math.Pi*f*t/1000+faz) * math.Exp(-t/tau)
			}
		}
		tik := beyaz(r, ms(0.4))
		ekle(x, tik, 0, 0.8)
		for i := range x {
			x[i] *= guc
		}
		return x
	}
	x := make([]float64, ms(200))
	ekle(x, darbe(1), 0, 1)
	ekle(x, darbe(us(r, 0.3, 0.7)), ms(us(r, 8, 25)), 1)
	ekle(x, darbe(us(r, 0.3, 0.6)), ms(us(r, 60, 120)), 1)
	return seviyele(x, db)
}

// konusma: unlu heceler (gırtlak darbe dizisi + 3 bicimlendirici,
// 25 ms yukselis), surtunmeli /s/, patlamali /t/ (kisa patlama + unlu).
func konusma(r *rand.Rand, sure, db float64) []float64 {
	x := make([]float64, int(sure*fs))
	t := ms(us(r, 50, 200))
	for t < len(x)-ms(300) {
		switch r.IntN(6) {
		case 0: // surtunmeli
			n := ms(us(r, 80, 150))
			s := suz(beyaz(r, n), "yg", 3500, 0.7)
			for i := range s {
				s[i] *= math.Min(1, float64(i)/float64(ms(20))) * math.Min(1, float64(n-i)/float64(ms(30)))
			}
			ekle(x, s, t, 0.25)
			t += n
		case 1: // patlamali + unlu
			p := beyaz(r, ms(us(r, 8, 15)))
			p = suz(p, "yg", 1500, 0.7)
			ekle(x, p, t, 0.5)
			t += len(p) + ms(us(r, 10, 30))
			fallthrough
		default: // unlu
			n := ms(us(r, 120, 260))
			f0 := us(r, 100, 220)
			kaynak := make([]float64, n)
			for i := 0.0; int(i) < n; i += fs / (f0 * us(r, 0.97, 1.03)) {
				kaynak[int(i)] = 1
			}
			ekle(kaynak, beyaz(r, n), 0, 0.02)
			u := make([]float64, n)
			for _, b := range [][2]float64{{us(r, 450, 800), 1}, {us(r, 1100, 2000), 0.6}, {us(r, 2300, 3000), 0.3}} {
				ekle(u, suz(kaynak, "bg", b[0], 8), 0, b[1])
			}
			for i := range u {
				u[i] *= math.Min(1, float64(i)/float64(ms(25))) * math.Min(1, float64(n-i)/float64(ms(40)))
			}
			ekle(x, u, t, 1)
			t += n
		}
		t += ms(us(r, 30, 120))
	}
	return seviyele(x, db)
}

// kapi: alcak frekansli darbe (50-120 Hz sonumlu sinusler, 300 Hz alti
// gurultu) + zayif genis bantli sakirti.
func kapi(r *rand.Rand, db float64) []float64 {
	n := ms(400)
	x := make([]float64, n)
	for m := 0; m < 2; m++ {
		f, tau := us(r, 50, 120), us(r, 60, 150)
		for i := range x {
			tt := float64(i) / fs * 1000
			x[i] += math.Sin(2*math.Pi*f*tt/1000) * math.Exp(-tt/tau)
		}
	}
	gum := beyaz(r, ms(30))
	for i := range gum {
		gum[i] *= math.Exp(-float64(i) / float64(ms(8)))
	}
	ekle(x, suz(gum, "ag", 300, 0.7), 0, 2)
	sak := beyaz(r, ms(40))
	for i := range sak {
		sak[i] *= math.Exp(-float64(i) / float64(ms(12)))
	}
	ekle(x, suz(sak, "yg", 800, 0.7), 0, 0.15)
	return seviyele(x, db)
}

// muzik: davul (bas her vurusta, trampet 2 ve 4'te, zil sekizliklerde)
// ve surekli akor; trampet alkisa en cok benzeyen sestir.
func muzik(r *rand.Rand, sure, bpm, db float64) []float64 {
	x := make([]float64, int(sure*fs))
	vurus := 60 / bpm * fs
	akor := []float64{us(r, 200, 260), us(r, 300, 330), us(r, 380, 400)}
	for i := range x {
		tt := float64(i) / fs
		for _, f := range akor {
			x[i] += 0.05 * math.Sin(2*math.Pi*f*tt) * (0.8 + 0.2*math.Sin(2*math.Pi*0.5*tt))
		}
	}
	for k := 0; float64(k)*vurus/2 < float64(len(x)); k++ {
		bas := int(float64(k) * vurus / 2)
		if k%2 == 0 { // bas davul
			d := make([]float64, ms(150))
			for i := range d {
				tt := float64(i) / fs
				d[i] = math.Sin(2*math.Pi*(55+40*math.Exp(-tt*30))*tt) * math.Exp(-tt*1000/80)
			}
			ekle(x, d, bas, 0.9)
		}
		if k%4 == 2 { // trampet
			n := ms(200)
			s := suz(suz(beyaz(r, n), "yg", 200, 0.7), "ag", 8000, 0.7)
			tau := us(r, 40, 70)
			for i := range s {
				tt := float64(i) / fs * 1000
				s[i] = s[i]*math.Exp(-tt/tau) + 0.5*math.Sin(2*math.Pi*190*tt/1000)*math.Exp(-tt/30)
			}
			ekle(x, s, bas, 0.6)
		}
		z := suz(beyaz(r, ms(30)), "yg", 7000, 0.7)
		for i := range z {
			z[i] *= math.Exp(-float64(i) / float64(ms(8)))
		}
		ekle(x, z, bas, 0.15)
	}
	return seviyele(x, db)
}
