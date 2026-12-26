package ses

import (
	"encoding/binary"
	"fmt"
	"math"
)

// OrnekTuru, yakalanan ornegin bicimidir.
type OrnekTuru int

// Ornek turleri.
const (
	OrnekFloat32 OrnekTuru = iota + 1
	OrnekFloat64
	OrnekPCM16
	OrnekPCM24 // 3 bayt
	OrnekPCM32 // 4 bayt (24 gecerli bitli 32 bitlik kap dahil)
)

// Bicim, yakalama akisinin bicimidir.
type Bicim struct {
	Hz     int
	Kanal  int
	Tur    OrnekTuru
	Blok   int // bir karenin bayti (Kanal * ornek boyu)
	Gecerl int // gecerli bit (bilgi)
}

func (b Bicim) String() string {
	ad := map[OrnekTuru]string{OrnekFloat32: "float32", OrnekFloat64: "float64", OrnekPCM16: "PCM16", OrnekPCM24: "PCM24", OrnekPCM32: "PCM32"}[b.Tur]
	return fmt.Sprintf("%d Hz, %d kanal, %s", b.Hz, b.Kanal, ad)
}

// ornekBoyu, turun bayt boyudur.
func (t OrnekTuru) ornekBoyu() int {
	switch t {
	case OrnekFloat32, OrnekPCM32:
		return 4
	case OrnekFloat64:
		return 8
	case OrnekPCM16:
		return 2
	case OrnekPCM24:
		return 3
	}
	return 0
}

// gecmisMaske, donusturucu girdi halkasinin maskesidir (512 ornek; en uzun suzgec 255).
const gecmisMaske = 511

// donusturucu, yakalanan kareleri tek kanala indirip AnalizHizi'na
// yeniden ornekler: kaynak hizinda kesimi ~6.8 kHz olan Hamming pencereli
// sinc alcak geciren suzgec, sonra kesirli adimla dogrusal araya koyma
// (tamsayi oranda araya koyma gerekmez). 16 kHz kaynak oldugu gibi gecer.
type donusturucu struct {
	b      Bicim
	katsay []float64 // suzgec katsayilari (bos: suzgec yok)
	gecmis []float64 // tek kanal girdi halkasi
	yazI   int64     // gecmise yazilan ornek sayisi
	adim   float64   // kaynak ornegi / cikis ornegi
	konum  float64   // bir sonraki cikis orneginin kaynak konumu
	cikis  []float32
}

func yeniDonusturucu(b Bicim) (*donusturucu, error) {
	if b.Hz <= 0 || b.Kanal <= 0 || b.Tur.ornekBoyu() == 0 {
		return nil, fmt.Errorf("desteklenmeyen biçim: %+v", b)
	}
	if b.Blok == 0 {
		b.Blok = b.Kanal * b.Tur.ornekBoyu()
	}
	if b.Blok < b.Kanal*b.Tur.ornekBoyu() {
		return nil, fmt.Errorf("blok boyu %d, %d kanal x %d bayttan küçük", b.Blok, b.Kanal, b.Tur.ornekBoyu())
	}
	d := &donusturucu{b: b, adim: float64(b.Hz) / AnalizHizi}
	n := 1
	if b.Hz > AnalizHizi {
		// Gecis bandi ~ 3.3*Hz/N (Hamming); N oranla buyur (48 kHz'de 63).
		n = int(math.Round(63*float64(b.Hz)/48000)) | 1
		n = min(max(n, 31), 255)
		fc := 6800.0 / float64(b.Hz)
		d.katsay = make([]float64, n)
		var top float64
		for i := range d.katsay {
			m := float64(i - (n-1)/2)
			s := 2 * fc
			if m != 0 {
				s = math.Sin(2*math.Pi*fc*m) / (math.Pi * m)
			}
			w := 0.54 - 0.46*math.Cos(2*math.Pi*float64(i)/float64(n-1))
			d.katsay[i] = s * w
			top += d.katsay[i]
		}
		for i := range d.katsay {
			d.katsay[i] /= top
		}
	}
	d.gecmis = make([]float64, gecmisMaske+1)
	// Suzgecin grup gecikmesi kadar geriden basla ki ilk cikis tam pencere gorsun.
	d.konum = float64(n - 1)
	return d, nil
}

// orneklerAyir, ham bayttan tek kanal (kanallarin ortalamasi) degeri.
func (d *donusturucu) kareDegeri(veri []byte) float64 {
	boy := d.b.Tur.ornekBoyu()
	var top float64
	for k := 0; k < d.b.Kanal; k++ {
		p := veri[k*boy : k*boy+boy]
		var v float64
		switch d.b.Tur {
		case OrnekFloat32:
			v = float64(math.Float32frombits(binary.LittleEndian.Uint32(p)))
		case OrnekFloat64:
			v = math.Float64frombits(binary.LittleEndian.Uint64(p))
		case OrnekPCM16:
			v = float64(int16(binary.LittleEndian.Uint16(p))) / 32768
		case OrnekPCM24:
			v = float64(int32(uint32(p[0])<<8|uint32(p[1])<<16|uint32(p[2])<<24)>>8) / 8388608
		case OrnekPCM32:
			v = float64(int32(binary.LittleEndian.Uint32(p))) / 2147483648
		}
		top += v
	}
	return top / float64(d.b.Kanal)
}

func (d *donusturucu) suzulmus(i int64) float64 {
	if d.katsay == nil {
		return d.gecmis[i&gecmisMaske]
	}
	var t float64
	for k, c := range d.katsay {
		j := i - int64(k)
		if j < 0 {
			break
		}
		t += c * d.gecmis[j&gecmisMaske]
	}
	return t
}

// cevir, kareler kadar ham veriyi (sessiz ise sifir) cevirir; cikis dilimi
// bir sonraki cagriya kadar gecerlidir.
func (d *donusturucu) cevir(veri []byte, kareler int, sessiz bool) []float32 {
	d.cikis = d.cikis[:0]
	for f := 0; f < kareler; f++ {
		v := 0.0
		if !sessiz {
			v = d.kareDegeri(veri[f*d.b.Blok:])
		}
		d.gecmis[d.yazI&gecmisMaske] = v
		d.yazI++
		for math.Ceil(d.konum) <= float64(d.yazI-1) {
			i := int64(d.konum)
			kesir := d.konum - float64(i)
			y := d.suzulmus(i)
			if kesir > 1e-9 {
				y += kesir * (d.suzulmus(i+1) - y)
			}
			d.cikis = append(d.cikis, float32(y))
			d.konum += d.adim
		}
	}
	return d.cikis
}
