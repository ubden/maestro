package ses

import (
	"encoding/binary"
	"math"
	"math/rand/v2"
	"testing"
)

// BenchmarkHatBirSaniye, 1 sn'lik 48 kHz stereo float32 sesi 10 ms'lik
// paketlerle donusturucu + algilayicidan gecirir (yakalamanin Go'daki isi;
// WASAPI uyanmalari haric). ns/op, bir saniyelik sesin islem suresidir:
// 1e7 ns/op = bir cekirdegin %1'i.
func BenchmarkHatBirSaniye(b *testing.B) {
	r := rand.New(rand.NewPCG(1, 2))
	bic := Bicim{Hz: 48000, Kanal: 2, Tur: OrnekFloat32}
	veri := make([]byte, 48000*8)
	for i := 0; i < 48000*2; i++ {
		binary.LittleEndian.PutUint32(veri[i*4:], math.Float32bits(float32(0.003*r.NormFloat64())))
	}
	d, _ := yeniDonusturucu(bic)
	a := YeniAlgilayici(VarsayilanAyarlar(5))
	b.ReportAllocs()
	b.ResetTimer()
	for n := 0; n < b.N; n++ {
		for p := 0; p < 100; p++ {
			a.Isle(d.cevir(veri[p*480*8:], 480, false))
		}
	}
}
