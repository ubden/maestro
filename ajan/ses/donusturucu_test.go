package ses

import (
	"encoding/binary"
	"math"
	"testing"
)

// sinusKareleri, verilen bicimde (kanallarin hepsi ayni) sinus kareleri uretir.
func sinusKareleri(b Bicim, hz, genlik float64, kare int) []byte {
	boy := b.Tur.ornekBoyu()
	veri := make([]byte, kare*b.Kanal*boy)
	for f := 0; f < kare; f++ {
		v := genlik * math.Sin(2*math.Pi*hz*float64(f)/float64(b.Hz))
		for k := 0; k < b.Kanal; k++ {
			p := veri[(f*b.Kanal+k)*boy:]
			switch b.Tur {
			case OrnekFloat32:
				binary.LittleEndian.PutUint32(p, math.Float32bits(float32(v)))
			case OrnekPCM16:
				binary.LittleEndian.PutUint16(p, uint16(int16(v*32767)))
			case OrnekPCM24:
				i := int32(v * 8388607)
				p[0], p[1], p[2] = byte(i), byte(i>>8), byte(i>>16)
			case OrnekPCM32:
				binary.LittleEndian.PutUint32(p, uint32(int32(v*2147483647)))
			}
		}
	}
	return veri
}

func cikisRMS(t *testing.T, b Bicim, hz float64) (float64, int) {
	t.Helper()
	d, err := yeniDonusturucu(b)
	if err != nil {
		t.Fatal(err)
	}
	kare := b.Hz // 1 sn
	veri := sinusKareleri(b, hz, 0.5, kare)
	var cikis []float32
	// 10 ms'lik paketlerle besle.
	p := b.Hz / 100
	for i := 0; i < kare; i += p {
		n := min(p, kare-i)
		cikis = append(cikis, d.cevir(veri[i*b.Kanal*b.Tur.ornekBoyu():], n, false)...)
	}
	// Bastaki suzgec gecisini atla.
	var e float64
	parca := cikis[len(cikis)/4:]
	for _, v := range parca {
		e += float64(v) * float64(v)
	}
	return math.Sqrt(e / float64(len(parca))), len(cikis)
}

func TestDonusturucuBicimler(t *testing.T) {
	durumlar := []Bicim{
		{Hz: 48000, Kanal: 2, Tur: OrnekFloat32},
		{Hz: 44100, Kanal: 1, Tur: OrnekPCM16},
		{Hz: 96000, Kanal: 4, Tur: OrnekPCM24},
		{Hz: 16000, Kanal: 1, Tur: OrnekPCM32},
		{Hz: 32000, Kanal: 2, Tur: OrnekPCM16},
		{Hz: 8000, Kanal: 1, Tur: OrnekFloat32},
	}
	for _, b := range durumlar {
		r, n := cikisRMS(t, b, 1000)
		beklenenN := float64(AnalizHizi)
		if math.Abs(float64(n)-beklenenN) > 0.01*beklenenN {
			t.Errorf("%v: %d çıkış örneği, ~%v bekleniyordu", b, n, beklenenN)
		}
		// 0.5 genlikli sinusun RMS'i 0.3536; 1 kHz gecis bandinda kalmali.
		if math.Abs(r-0.3536) > 0.02 {
			t.Errorf("%v: 1 kHz RMS %.4f, 0.354 bekleniyordu", b, r)
		}
	}
}

func TestDonusturucuOrtusmeSuzgeci(t *testing.T) {
	// 48 kHz'de 12 kHz ton, 16 kHz'e inince 4 kHz'e katlanir; suzgec
	// en az 35 dB bastirmali.
	r, _ := cikisRMS(t, Bicim{Hz: 48000, Kanal: 1, Tur: OrnekFloat32}, 12000)
	if db := 20 * math.Log10(r/0.3536); db > -35 {
		t.Errorf("12 kHz bastırma %.1f dB, en az -35 dB bekleniyordu", db)
	}
}

func TestDonusturucuSessizVeHatalar(t *testing.T) {
	d, err := yeniDonusturucu(Bicim{Hz: 48000, Kanal: 2, Tur: OrnekFloat32})
	if err != nil {
		t.Fatal(err)
	}
	c := d.cevir(nil, 480, true)
	for _, v := range c {
		if v != 0 {
			t.Fatal("sessiz paket sıfır olmalı")
		}
	}
	if _, err := yeniDonusturucu(Bicim{Hz: 0, Kanal: 1, Tur: OrnekPCM16}); err == nil {
		t.Error("geçersiz biçim kabul edildi")
	}
	if _, err := yeniDonusturucu(Bicim{Hz: 48000, Kanal: 2, Tur: OrnekPCM16, Blok: 2}); err == nil {
		t.Error("küçük blok kabul edildi")
	}
}
