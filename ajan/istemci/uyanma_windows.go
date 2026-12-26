//go:build windows

package istemci

import (
	"context"
	"os/exec"
	"strings"
	"syscall"
	"time"

	"golang.org/x/sys/windows"
	"golang.org/x/sys/windows/registry"

	"github.com/ubden/maestro/protokol"
)

// powercfgSuresi, "powercfg /devicequery wake_armed" icin en uzun bekleme.
const powercfgSuresi = 3 * time.Second

// uyanmaTopla, salt okunur uyanma tanilamasidir: Hizli Baslatma (kapatilan
// PC'yi Wake-on-LAN ile uyandirmayi engeller) ve uyandirmaya yetkili aygitlar.
func uyanmaTopla([]protokol.AgArayuzu) *protokol.UyanmaBilgisi {
	u := &protokol.UyanmaBilgisi{}
	var hatalar []string
	if k, err := registry.OpenKey(registry.LOCAL_MACHINE, `SYSTEM\CurrentControlSet\Control\Session Manager\Power`, registry.QUERY_VALUE); err == nil {
		if v, _, err := k.GetIntegerValue("HiberbootEnabled"); err == nil {
			acik := v != 0
			u.HizliBaslatma = &acik
		} else {
			hatalar = append(hatalar, "HiberbootEnabled okunamadı")
		}
		k.Close()
	} else {
		hatalar = append(hatalar, "güç ayarı anahtarı açılamadı")
	}
	if aygitlar, err := uyandiranAygitlar(); err == nil {
		u.Uyandiranlar = aygitlar
	} else {
		hatalar = append(hatalar, "powercfg: "+err.Error())
	}
	u.Hata = strings.Join(hatalar, "; ")
	return u
}

// uyandiranAygitlar, powercfg ciktisini satirlara boler. "NONE" hicbir aygit
// yok demektir (bos liste).
func uyandiranAygitlar() ([]string, error) {
	ctx, iptal := context.WithTimeout(context.Background(), powercfgSuresi)
	defer iptal()
	cmd := exec.CommandContext(ctx, sistemYolu("powercfg.exe"), "/devicequery", "wake_armed")
	cmd.SysProcAttr = &syscall.SysProcAttr{HideWindow: true, CreationFlags: windows.CREATE_NO_WINDOW}
	ham, err := cmd.Output()
	if err != nil {
		if ctx.Err() != nil {
			return nil, ctx.Err()
		}
		return nil, err
	}
	return powercfgSatirlari(metneCevir(ham)), nil
}
