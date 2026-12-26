package ses

import (
	"math"
	"math/cmplx"
)

// fft, yerinde, uzunlugu ikinin kuvveti olan karmasik dizinin hizli Fourier
// donusumudur (yinelemeli Cooley-Tukey). Yalniz aday vuruslarda (saniyede
// birkac kez) cagrilir.
func fft(x []complex128) {
	n := len(x)
	for i, j := 1, 0; i < n; i++ {
		bit := n >> 1
		for ; j&bit != 0; bit >>= 1 {
			j ^= bit
		}
		j ^= bit
		if i < j {
			x[i], x[j] = x[j], x[i]
		}
	}
	for boy := 2; boy <= n; boy <<= 1 {
		w := cmplx.Exp(complex(0, -2*math.Pi/float64(boy)))
		for i := 0; i < n; i += boy {
			wk := complex(1, 0)
			for k := 0; k < boy/2; k++ {
				u, v := x[i+k], x[i+k+boy/2]*wk
				x[i+k], x[i+k+boy/2] = u+v, u-v
				wk *= w
			}
		}
	}
}

// hannPenceresi, n uzunlukta Hann penceresidir.
func hannPenceresi(n int) []float64 {
	w := make([]float64, n)
	for i := range w {
		w[i] = 0.5 - 0.5*math.Cos(2*math.Pi*float64(i)/float64(n-1))
	}
	return w
}
