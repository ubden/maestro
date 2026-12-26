package fare

import "sync"

// Alistirma, hicbir girdi gondermeyen surucudur: sanal bir imlec ve basili
// dugme durumu tutar. Okuyucu verilirse (Windows'ta Gercek()) imlecin ilk
// konumu ve sanal ekran oradan okunur (okumak girdi vermez); nil ise sanal
// ekran 1920x1080, imlec ortadadir.
func Alistirma(o Okuyucu) Surucu {
	return &alistirma{okuyucu: o}
}

type alistirma struct {
	okuyucu Okuyucu

	mu     sync.Mutex
	konum  Nokta
	var_   bool
	basili Dugme
}

var alistirmaEkrani = Dikdortgen{0, 0, 1920, 1080}

func (a *alistirma) SanalEkran() (Dikdortgen, error) {
	if a.okuyucu != nil {
		return a.okuyucu.SanalEkran()
	}
	return alistirmaEkrani, nil
}

func (a *alistirma) Konum() (Nokta, error) {
	a.mu.Lock()
	defer a.mu.Unlock()
	if !a.var_ {
		a.var_ = true
		a.konum = Nokta{alistirmaEkrani.Genislik / 2, alistirmaEkrani.Yukseklik / 2}
		if a.okuyucu != nil {
			if p, err := a.okuyucu.Konum(); err == nil {
				a.konum = p
			}
		}
	}
	return a.konum, nil
}

func (a *alistirma) Tasi(n Nokta, _ Dikdortgen) error {
	a.mu.Lock()
	a.konum, a.var_ = n, true
	a.mu.Unlock()
	return nil
}

func (a *alistirma) Dugme(d Dugme, bas bool) error {
	a.mu.Lock()
	if bas {
		a.basili |= d
	} else {
		a.basili &^= d
	}
	a.mu.Unlock()
	return nil
}

func (a *alistirma) Tekerlek(int, int) error { return nil }
