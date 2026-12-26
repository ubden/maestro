//go:build !windows

package istemci

import (
	"os"
	"path/filepath"
	"strings"
)

// sinifKlasoru, Linux'ta ag kartlarinin sysfs klasorudur (sinamada degistirilir).
var sinifKlasoru = "/sys/class/net"

// arayuzAyrintilari, Linux'ta sysfs'ten kartin turunu okur: "device"
// baglantisi olmayan kart (veth, br-, docker, tun, wg) sanaldir; "wireless" ya
// da "phy80211" varsa kablosuzdur; turu 1 (ARPHRD_ETHER) olan gercek kart
// kablolu sayilir. sysfs yoksa (baska Unix) ayrinti verilmez.
func arayuzAyrintilari() func(indeks int, ad string) (kartAyrintisi, bool) {
	return func(_ int, ad string) (kartAyrintisi, bool) {
		kok := filepath.Join(sinifKlasoru, ad)
		if _, err := os.Stat(kok); err != nil {
			return kartAyrintisi{}, false
		}
		var d kartAyrintisi
		if _, err := os.Stat(filepath.Join(kok, "device")); err != nil {
			d.sanal = true
			return d, true
		}
		_, kablosuz := os.Stat(filepath.Join(kok, "wireless"))
		_, phy := os.Stat(filepath.Join(kok, "phy80211"))
		if kablosuz == nil || phy == nil {
			d.kablolu = hayir()
			return d, true
		}
		if tur, err := os.ReadFile(filepath.Join(kok, "type")); err == nil && strings.TrimSpace(string(tur)) == "1" {
			d.kablolu = evet()
		}
		return d, true
	}
}
