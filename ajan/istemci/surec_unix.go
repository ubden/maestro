//go:build !windows

package istemci

import (
	"fmt"
	"os/exec"
	"runtime"
	"sync"
	"syscall"

	"github.com/ubden/maestro/protokol"
)

// kabukKomutu, Unix'te istenen kabuk icin sureci hazirlar. Bos kabuk sh demektir.
func kabukKomutu(kabuk, komut string) (*exec.Cmd, string, error) {
	switch kabuk {
	case "", protokol.KabukSh:
		yol, var_ := kabukBul("/bin/sh", "sh")
		if !var_ {
			return nil, protokol.HataKabukYok, fmt.Errorf("sh bu cihazda bulunamadı")
		}
		return exec.Command(yol, "-c", komut), "", nil
	case protokol.KabukPowershell:
		yol, var_ := kabukBul("pwsh", "powershell")
		if !var_ {
			return nil, protokol.HataKabukYok, fmt.Errorf("PowerShell (pwsh) bu cihazda kurulu değil")
		}
		return exec.Command(yol, "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", komut), "", nil
	case protokol.KabukCmd:
		return nil, protokol.HataKabukYok, fmt.Errorf("cmd yalnız Windows'ta var")
	}
	return nil, protokol.HataGecersizArg, fmt.Errorf("bilinmeyen kabuk: %s", kabuk)
}

// yedekCoz, Unix'te yoktur: cikti UTF-8 kabul edilir.
func yedekCoz([]byte) (string, bool) { return "", false }

// surec, kendi surec grubunda baslatilmis komuttur.
type surec struct {
	mu     sync.Mutex
	pid    int
	kapali bool
	// birak, surec bitince kapatilir: Pdeathsig icin kilitlenen is
	// parcacigini serbest birakir (bos olabilir).
	birak chan struct{}
	// kayit ve iz, sahipsiz kalan gorev sureclerini sonraki acilista bulmak
	// icindir (yalniz Linux; bos olabilir).
	kayit *surecKaydi
	iz    string
}

// surecBaslat, komutu yeni bir surec grubunda baslatir; boylece alt surecler
// de ayni grupta olur ve birlikte oldurulebilir.
//
// Ajan sert oldurulurse (SIGKILL, cokme):
//   - Linux'ta dogrudan cocuk Pdeathsig ile SIGKILL alir. Pdeathsig sureci
//     baslatan IS PARCACIGINA baglidir (sureci degil): Go o is parcacigini
//     sonradan sonlandirirsa (baska bir goroutine LockOSThread ile kilitleyip
//     kilidi acmadan biterse) gorev erken olurdu. Bu yuzden surec kendine
//     kilitlenmis ayri bir is parcacigindan baslatilir ve o is parcacigi
//     surec bitene (kapat) dek kilitli bekler.
//   - Torunlar ayni surec grubundadir ama Pdeathsig almaz (ozellik fork'ta
//     devredilmez). systemd biriminde KillMode=control-group servis olunce
//     butun cgroup'u oldurur (kurulumun yazdigi birim); systemd disinda ajan
//     bir sonraki acilista kayittan (kayit) kalanlari supurur.
func surecBaslat(cmd *exec.Cmd, kayit *surecKaydi) (*surec, error) {
	if cmd.SysProcAttr == nil {
		cmd.SysProcAttr = &syscall.SysProcAttr{}
	}
	cmd.SysProcAttr.Setpgid = true
	s := &surec{kayit: kayit}
	s.iz = kayit.hazirla(cmd)
	if !olumSinyali(cmd.SysProcAttr) {
		if err := cmd.Start(); err != nil {
			kayit.sil(s.iz)
			return nil, err
		}
		s.pid = cmd.Process.Pid
		kayit.basladi(s.iz, s.pid)
		return s, nil
	}
	hata := make(chan error, 1)
	birak := make(chan struct{})
	go func() {
		runtime.LockOSThread()
		err := cmd.Start()
		hata <- err
		if err == nil {
			<-birak
		}
		runtime.UnlockOSThread()
	}()
	if err := <-hata; err != nil {
		kayit.sil(s.iz)
		return nil, err
	}
	s.pid = cmd.Process.Pid
	s.birak = birak
	kayit.basladi(s.iz, s.pid)
	return s, nil
}

// oldur, butun surec grubuna SIGKILL yollar.
func (s *surec) oldur() {
	s.mu.Lock()
	defer s.mu.Unlock()
	if s.kapali {
		return
	}
	// Eksi pid: surec grubunun tamami.
	if err := syscall.Kill(-s.pid, syscall.SIGKILL); err != nil {
		_ = syscall.Kill(s.pid, syscall.SIGKILL)
	}
}

// kapat, surec bittikten sonra cagrilir; sonrasinda oldur bir sey yapmaz
// (pid baska surece gecmis olabilir). Kilitli is parcacigi birakilir, kayit
// silinir (gorev normal bitti: bilerek arkada birakilan surecler sonraki
// acilista supurulmez).
func (s *surec) kapat() {
	s.mu.Lock()
	defer s.mu.Unlock()
	if s.kapali {
		return
	}
	s.kapali = true
	if s.birak != nil {
		close(s.birak)
	}
	s.kayit.sil(s.iz)
}
