package tepsi

import "math"

// simgeCiz, menu ve pencere simgelerini 16 birimlik kutuya gore cizer
// (cizgi simgeler, 1.5 birim kalinlik; marka: sade, tek renk). (cx, cy)
// kutunun merkezi, boy kutunun piksel boyu; zemin, ust uste binen
// sekillerin arkasini silmek icindir.
func simgeCiz(t *tuval, s menuSimgesi, cx, cy, boy float64, renk, zemin rgb) {
	u := boy / 16
	X := func(v float64) float64 { return cx + (v-8)*u }
	Y := func(v float64) float64 { return cy + (v-8)*u }
	k := 1.5 * u
	cerceve := func(x0, y0, x1, y1, r float64) {
		t.yuvarlakCerceve(X(x0), Y(y0), (x1-x0)*u, (y1-y0)*u, r*u, k, renk, 1)
	}
	cizgi := func(x0, y0, x1, y1, kal float64) { t.cizgi(X(x0), Y(y0), X(x1), Y(y1), kal, renk, 1) }
	switch s {
	case simgePencere:
		cerceve(1.75, 2.75, 14.25, 13.25, 2.2)
		cizgi(2.5, 6, 13.5, 6, k)
	case simgePencereKapat:
		cerceve(1.75, 2.75, 14.25, 13.25, 2.2)
		cizgi(2.5, 6, 13.5, 6, k)
		cizgi(6.4, 8.1, 9.6, 11.3, k)
		cizgi(9.6, 8.1, 6.4, 11.3, k)
	case simgeDuraklat:
		cizgi(5.5, 3.75, 5.5, 12.25, 2.2*u)
		cizgi(10.5, 3.75, 10.5, 12.25, 2.2*u)
	case simgeSurdur:
		t.ucgen(X(4.75), Y(3.25), X(13), Y(8), X(4.75), Y(12.75), 0.8*u, renk, 1)
	case simgeKamera:
		cerceve(1, 4, 10.5, 12, 2)
		t.ucgen(X(11.25), Y(8), X(15), Y(5.25), X(15), Y(10.75), 0.5*u, renk, 1)
	case simgeAyrinti:
		t.halka(cx, cy, 6.5*u, k, renk, 1)
		t.daire(X(8), Y(4.9), 1.05*u, renk, 1)
		cizgi(8, 7.4, 8, 11.2, k)
	case simgeDurdur:
		t.yay(X(8), Y(8.6), 5.75*u, k, -math.Pi/3, 4*math.Pi/3, renk, 1)
		cizgi(8, 1.9, 8, 8, k)
	case simgeKopyala:
		cerceve(5, 1.75, 14.25, 11, 2)
		t.yuvarlakDikdortgen(X(1.75)-k/2, Y(5)-k/2, 9.25*u+k, 9.25*u+k, 2*u, zemin, 1)
		cerceve(1.75, 5, 11, 14.25, 2)
	case simgeKapat:
		cizgi(4, 4, 12, 12, k)
		cizgi(12, 4, 4, 12, k)
	}
}
