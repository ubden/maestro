//go:build !windows

package istemci

import (
	"os"
	"path/filepath"
	"runtime"
	"strings"

	"github.com/ubden/maestro/protokol"
)

// uyanmaTopla, Linux'ta her ag kartinin uyandirma ayarini sysfs'ten okur
// (/sys/class/net/<ad>/device/power/wakeup: "enabled" ya da "disabled").
// ethtool gerekmez; okunamayan kart atlanir.
func uyanmaTopla(ag []protokol.AgArayuzu) *protokol.UyanmaBilgisi {
	if runtime.GOOS != "linux" {
		return nil
	}
	u := &protokol.UyanmaBilgisi{Arayuzler: []protokol.ArayuzUyanma{}}
	gorulen := map[string]bool{}
	for _, a := range ag {
		if gorulen[a.Ad] {
			continue
		}
		gorulen[a.Ad] = true
		ham, err := os.ReadFile(filepath.Join(sinifKlasoru, a.Ad, "device", "power", "wakeup"))
		if err != nil {
			continue
		}
		u.Arayuzler = append(u.Arayuzler, protokol.ArayuzUyanma{Ad: a.Ad, Durum: strings.TrimSpace(string(ham))})
	}
	if len(u.Arayuzler) == 0 && len(ag) > 0 {
		u.Hata = "ağ kartlarının uyandırma ayarı okunamadı"
	}
	return u
}
