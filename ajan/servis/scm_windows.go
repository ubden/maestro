//go:build windows

package servis

import (
	"context"
	"errors"
	"time"
	"unsafe"

	"golang.org/x/sys/windows"
	"golang.org/x/sys/windows/svc"

	"github.com/ubden/maestro/ajan/guncelleme"
	"github.com/ubden/maestro/protokol"
)

// kabulEdilen, servisin kabul ettigi denetimlerdir. Stop BILEREK yoktur:
// "sc stop" ve Hizmetler penceresi servisi durduramaz; durdurma, merkezden
// alinan kodla denetim borusundan yapilir (maestro-ajan-istemci durdur).
const kabulEdilen = svc.AcceptShutdown | svc.AcceptSessionChange | svc.AcceptPowerEvent

// scmIsleyici, servis yoneticisinin (SCM) isleyicisidir.
type scmIsleyici struct {
	s *Servis
}

// Execute, svc.Handler'dir.
func (h *scmIsleyici) Execute(_ []string, r <-chan svc.ChangeRequest, st chan<- svc.Status) (bool, uint32) {
	st <- svc.Status{State: svc.StartPending}
	ctx, iptal := context.WithCancel(context.Background())
	defer iptal()
	bitti := make(chan error, 1)
	go func() { bitti <- h.s.Calistir(ctx) }()
	st <- svc.Status{State: svc.Running, Accepts: kabulEdilen}
	for {
		select {
		case err := <-bitti:
			st <- svc.Status{State: svc.StopPending}
			if errors.Is(err, ErrGuncellemeCikisi) {
				// Sifir olmayan cikis: kurtarma eylemi (5 sn sonra yeniden
				// baslatma) yeni ya da geri konan ikiliyi baslatir.
				h.s.gunluk.Printf("servis güncelleme için çıkıyor (kod %d)", guncelleme.CikisKodu)
				return true, guncelleme.CikisKodu
			}
			if err != nil {
				h.s.gunluk.Printf("servis hatayla durdu: %v", err)
				return true, 1
			}
			// Cikis kodu 0: kurtarma eylemleri (yeniden baslatma) tetiklenmez.
			return false, 0
		case c := <-r:
			switch c.Cmd {
			case svc.Interrogate:
				st <- c.CurrentStatus
			case svc.Shutdown, svc.PreShutdown:
				st <- svc.Status{State: svc.StopPending}
				h.s.DurdurIste(protokol.VedaKapanis)
				select {
				case <-bitti:
				case <-time.After(4 * time.Second):
				}
				return false, 0
			case svc.SessionChange:
				// EventData, WTSSESSION_NOTIFICATION'in adresidir (WireGuard'daki
				// gibi okunur). Okunamasa da oturumlar ayrica yeniden taranir.
				var kimlik uint32
				if c.EventData != 0 {
					kimlik = (*(**windows.WTSSESSION_NOTIFICATION)(unsafe.Pointer(&c.EventData))).SessionID
				}
				h.s.OturumOlayi(c.EventType, kimlik)
			case svc.PowerEvent:
				h.s.GucOlayi(c.EventType)
			}
		}
	}
}

// SCMIleCalistir, servisi Windows servis yoneticisi altinda calistirir.
func SCMIleCalistir(s *Servis) error {
	return svc.Run(ServisAdi, &scmIsleyici{s: s})
}

// SCMAltinda, surecin servis yoneticisi tarafindan baslatilip baslatilmadigini soyler.
func SCMAltinda() bool {
	ok, err := svc.IsWindowsService()
	return err == nil && ok
}
