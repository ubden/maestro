package merkez

import (
	"net/netip"
	"sync"
	"time"
)

// hizSiniri, anahtar (IP) basina kayan pencereli istek siniridir.
type hizSiniri struct {
	mu        sync.Mutex
	sinir     int
	pencere   time.Duration
	simdi     func() time.Time
	kayit     map[string][]time.Time
	sonTarama time.Time
}

func yeniHizSiniri(sinir int, pencere time.Duration, simdi func() time.Time) *hizSiniri {
	return &hizSiniri{sinir: sinir, pencere: pencere, simdi: simdi, kayit: map[string][]time.Time{}}
}

// sinirAnahtari, IPv6 adresini /64 onekine indirir: tek kullanicinin elinde en
// az bir /64 vardir ve icinde adres degistirmek siniri sifirlamamalidir. IPv4
// ve adres olmayan anahtar (ajan kimligi) oldugu gibi kalir.
func sinirAnahtari(anahtar string) string {
	ip, err := netip.ParseAddr(anahtar)
	if err != nil {
		return anahtar
	}
	if ip = ip.Unmap(); ip.Is4() {
		return ip.String()
	}
	onek, err := ip.Prefix(64)
	if err != nil {
		return anahtar
	}
	return onek.String()
}

// doluMu, anahtarin sinirinin doldugunu soyler; istegi saymaz.
func (h *hizSiniri) doluMu(anahtar string) bool {
	h.mu.Lock()
	defer h.mu.Unlock()
	z := h.kayit[sinirAnahtari(anahtar)]
	return len(z) >= h.sinir && z[len(z)-h.sinir].After(h.simdi().Add(-h.pencere))
}

// izinVer, anahtar icin pencere icinde sinir asilmadiysa istegi sayar ve
// true dondurur. Reddedilen istek sayilmaz.
func (h *hizSiniri) izinVer(anahtar string) bool {
	anahtar = sinirAnahtari(anahtar)
	h.mu.Lock()
	defer h.mu.Unlock()
	simdi := h.simdi()
	esik := simdi.Add(-h.pencere)

	// Harita sismesin: buyuyunce bosalmis anahtarlari temizle; saniyede en cok
	// bir kez, yoksa cok adresli bir sel her istekte butun haritayi taratir.
	if len(h.kayit) > 4096 && simdi.Sub(h.sonTarama) >= time.Second {
		h.sonTarama = simdi
		for a, z := range h.kayit {
			if len(z) == 0 || !z[len(z)-1].After(esik) {
				delete(h.kayit, a)
			}
		}
	}

	zamanlar := h.kayit[anahtar]
	ilk := 0
	for ilk < len(zamanlar) && !zamanlar[ilk].After(esik) {
		ilk++
	}
	zamanlar = zamanlar[ilk:]
	if len(zamanlar) >= h.sinir {
		h.kayit[anahtar] = zamanlar
		return false
	}
	h.kayit[anahtar] = append(zamanlar, simdi)
	return true
}
