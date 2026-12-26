package tepsi

// Acilir yuzeyin yeri: gorev cubugunun hangi kenarda oldugu
// monitorun tamami ile calisma alaninin farkindan anlasilir; menu imlecin
// yaninda, gorev cubugunun ustunde (ya da yaninda) acilir ve calisma alanina
// sigdirilir. Saf islev; dort kenar, otomatik gizlenen gorev cubugu ve
// eksi koordinatli ikinci monitor sinanir.

// dikdortgen, fiziksel piksel dikdortgenidir (Sag ve Alt dahil degil).
type dikdortgen struct{ Sol, Ust, Sag, Alt int }

func (d dikdortgen) genislik() int  { return d.Sag - d.Sol }
func (d dikdortgen) yukseklik() int { return d.Alt - d.Ust }

func (d dikdortgen) icinde(x, y int) bool { return x >= d.Sol && x < d.Sag && y >= d.Ust && y < d.Alt }

// kenar, gorev cubugunun konumudur.
type kenar int

const (
	kenarAlt kenar = iota
	kenarUst
	kenarSol
	kenarSag
)

// gorevCubugu, gorev cubugunun kenaridir. Calisma alani monitoru
// kapliyorsa (otomatik gizlenen cubuk) imlecin en yakin oldugu kenar alinir.
func gorevCubugu(imlecX, imlecY int, monitor, calisma dikdortgen) kenar {
	switch {
	case calisma.Alt < monitor.Alt:
		return kenarAlt
	case calisma.Ust > monitor.Ust:
		return kenarUst
	case calisma.Sol > monitor.Sol:
		return kenarSol
	case calisma.Sag < monitor.Sag:
		return kenarSag
	}
	en, k := imlecY-monitor.Ust, kenarUst
	if v := monitor.Alt - imlecY; v < en {
		en, k = v, kenarAlt
	}
	if v := imlecX - monitor.Sol; v < en {
		en, k = v, kenarSol
	}
	if v := monitor.Sag - imlecX; v < en {
		k = kenarSag
	}
	return k
}

// acilirKonum, g x y boyutundaki yuzeyin sol ust kosesidir: gorev
// cubugunun kenarina bosluk birakarak imlece hizali, calisma alaninin
// icinde (bosluk kadar payla).
func acilirKonum(imlecX, imlecY int, monitor, calisma dikdortgen, g, y, bosluk int) (int, int) {
	sinirla := func(v, en, boy, alt, ust int) int {
		if v+boy > ust-en {
			v = ust - en - boy
		}
		if v < alt+en {
			v = alt + en
		}
		return v
	}
	var x, yy int
	switch gorevCubugu(imlecX, imlecY, monitor, calisma) {
	case kenarAlt:
		x, yy = imlecX-g/2, calisma.Alt-bosluk-y
	case kenarUst:
		x, yy = imlecX-g/2, calisma.Ust+bosluk
	case kenarSol:
		x, yy = calisma.Sol+bosluk, imlecY-y/2
	default:
		x, yy = calisma.Sag-bosluk-g, imlecY-y/2
	}
	x = sinirla(x, bosluk, g, calisma.Sol, calisma.Sag)
	yy = sinirla(yy, bosluk, y, calisma.Ust, calisma.Alt)
	return x, yy
}
