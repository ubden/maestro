//go:build windows

package sinama

import (
	"context"
	"encoding/json"
	"os"
	"os/exec"
	"testing"
	"time"

	"github.com/ubden/maestro/ajan/oturumipc"
	"github.com/ubden/maestro/ajan/servis"
	"github.com/ubden/maestro/protokol"
)

// servisArgumanlari, Windows'ta onplan servis kipidir (oturum parcasi tepsisiz).
func servisArgumanlari(veri, onek string) []string {
	return []string{"servis", "--onplan", "--tepsisiz", "--veri", veri, "--boru-onek", onek}
}

func surecGrubu(*exec.Cmd) {}

func servisDurumu(onek string) *oturumipc.Durum {
	ctx, iptal := context.WithTimeout(context.Background(), 3*time.Second)
	defer iptal()
	y, err := servis.Iste(ctx, onek, false, false, oturumipc.Istek{Komut: oturumipc.KomutDurum})
	if err != nil {
		return nil
	}
	return y.Durum
}

// parcaBekle, servis s surumundeyken bagli oturum parcasini (haric disinda)
// bekler; parca yalniz servisle ayni surumdeyse baglanabilir.
func parcaBekle(t *testing.T, onek, s string, haric int) int {
	t.Helper()
	pid := 0
	bekle(t, 60*time.Second, "oturum parcasi "+s+" servisine baglanmadi", func() bool {
		d := servisDurumu(onek)
		if d == nil || d.Surum != s {
			return false
		}
		for _, o := range d.Oturumlar {
			if o.Yardimci && o.YardimciPID != 0 && int(o.YardimciPID) != haric {
				pid = int(o.YardimciPID)
				return true
			}
		}
		return false
	})
	return pid
}

// nazikDurdur, servisi durdurma koduyla (veda ile) durdurur ki parcalar
// kapan alip ciksin ve gecici klasorler silinebilsin; olmazsa oldurur.
func nazikDurdur(t *testing.T, o *ortam, d *denetci, id, onek string) {
	d.birak()
	var parcalar []int
	if ds := servisDurumu(onek); ds != nil {
		for _, ot := range ds.Oturumlar {
			if ot.YardimciPID != 0 {
				parcalar = append(parcalar, int(ot.YardimciPID))
			}
		}
	}
	if kod, out, _ := o.komut("durdurma-kodu", id, "--sure", "2m", "--json"); kod == 0 {
		var dk protokol.DurdurmaKoduYaniti
		if json.Unmarshal([]byte(out), &dk) == nil {
			ctx, iptal := context.WithTimeout(context.Background(), 10*time.Second)
			_, _ = servis.Iste(ctx, onek, true, false, oturumipc.Istek{Komut: oturumipc.KomutDurdur, Kod: dk.Kod})
			iptal()
		}
	}
	select {
	case <-d.bitti:
	case <-time.After(20 * time.Second):
		d.oldur()
		<-d.bitti
	}
	for _, p := range parcalar {
		son := time.Now().Add(10 * time.Second)
		for surecYasiyor(p) && time.Now().Before(son) {
			time.Sleep(100 * time.Millisecond)
		}
		if surecYasiyor(p) {
			if pr, err := os.FindProcess(p); err == nil {
				_ = pr.Kill()
			}
		}
	}
	time.Sleep(500 * time.Millisecond)
}
