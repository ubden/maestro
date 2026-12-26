//go:build windows

package istemci

import (
	"errors"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"strconv"
	"sync"
	"syscall"
	"unsafe"

	"golang.org/x/sys/windows"

	"github.com/ubden/maestro/protokol"
)

// psOnEk, PowerShell ciktisini UTF-8'e cevirir; yoksa Turkce harfler konsolun
// kod sayfasinda gelir ve bozulur.
const psOnEk = "try{[Console]::OutputEncoding=[Text.Encoding]::UTF8;$OutputEncoding=[Text.Encoding]::UTF8}catch{};"

func sistemYolu(ad string) string {
	kok := os.Getenv("SystemRoot")
	if kok == "" {
		kok = `C:\Windows`
	}
	return filepath.Join(kok, "System32", ad)
}

// kabukKomutu, Windows'ta istenen kabuk icin sureci hazirlar. Bos kabuk
// PowerShell demektir.
func kabukKomutu(kabuk, komut string) (*exec.Cmd, string, error) {
	switch kabuk {
	case "", protokol.KabukPowershell:
		yol := sistemYolu(`WindowsPowerShell\v1.0\powershell.exe`)
		if _, err := os.Stat(yol); err != nil {
			var var_ bool
			if yol, var_ = kabukBul("powershell.exe", "pwsh.exe"); !var_ {
				return nil, protokol.HataKabukYok, fmt.Errorf("PowerShell bu cihazda bulunamadı")
			}
		}
		return exec.Command(yol, "-NoLogo", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", psOnEk+komut), "", nil
	case protokol.KabukCmd:
		yol := os.Getenv("ComSpec")
		if yol == "" {
			yol = sistemYolu("cmd.exe")
		}
		cmd := exec.Command(yol)
		// cmd.exe kendi tirnak kurallarini kullanir; satir oldugu gibi verilir.
		// /s /c "..." dis tirnaklari atar, icerigi aynen yorumlar.
		cmd.SysProcAttr = &syscall.SysProcAttr{
			CmdLine: `cmd.exe /d /s /c "` + komut + `"`,
		}
		return cmd, "", nil
	case protokol.KabukSh:
		yol, var_ := kabukBul("sh.exe", "bash.exe")
		if !var_ {
			return nil, protokol.HataKabukYok, fmt.Errorf("sh bu cihazda bulunamadı")
		}
		return exec.Command(yol, "-c", komut), "", nil
	}
	return nil, protokol.HataGecersizArg, fmt.Errorf("bilinmeyen kabuk: %s", kabuk)
}

// yedekCoz, UTF-8 olmayan ciktiyi konsolun OEM kod sayfasindan cevirir.
// cmd.exe kod sayfasini acilista okur; ayni satirdaki "chcp 65001" onu
// etkilemez, bu yuzden cikti burada cevrilir.
func yedekCoz(ham []byte) (string, bool) {
	if len(ham) == 0 {
		return "", true
	}
	const cpOEM = 1 // CP_OEMCP
	n, err := windows.MultiByteToWideChar(cpOEM, 0, &ham[0], int32(len(ham)), nil, 0)
	if err != nil || n <= 0 {
		return "", false
	}
	genis := make([]uint16, n)
	n, err = windows.MultiByteToWideChar(cpOEM, 0, &ham[0], int32(len(ham)), &genis[0], n)
	if err != nil || n <= 0 {
		return "", false
	}
	return windows.UTF16ToString(genis[:n]), true
}

// surec, baslatilmis komutu ve onu alt surecleriyle oldurmeye yarayan is
// nesnesini (job object) tutar.
type surec struct {
	mu     sync.Mutex
	pid    int
	cmd    *exec.Cmd
	is     windows.Handle
	kapali bool
}

// isNesnesiKur, gorev icin is nesnesi kurar: "son tutamak kapaninca oldur"
// (JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE). Tutamak yalniz ajanda durur
// (devredilmez); ajan sert oldurulurse (TerminateProcess, cokme, servisin
// zorla bitirilmesi) cekirdek tutamagi kapatir ve isteki butun surecler
// (gorev ve dogurdugu agac) olur. Ayrilma (breakaway) izni bilerek verilmez:
// alt surec CREATE_BREAKAWAY_FROM_JOB ile isten cikamaz.
//
// Bayrak kurulamazsa is nesnesi yine kullanilir (iptal ve zaman asimi
// TerminateJobObject ile calisir; yalniz sert olumde koruma olmaz).
func isNesnesiKur() (windows.Handle, error) {
	is, err := windows.CreateJobObject(nil, nil)
	if err != nil {
		return 0, err
	}
	_ = oldurBayragi(is, true)
	return is, nil
}

// oldurBayragi, is nesnesinin "kapaninca oldur" bayragini acar ya da
// kaldirir. Baska sinir kullanilmadigi icin genisletilmis sinir bilgisi
// yalniz bu bayragi tasir.
func oldurBayragi(is windows.Handle, acik bool) error {
	var bilgi windows.JOBOBJECT_EXTENDED_LIMIT_INFORMATION
	if acik {
		bilgi.BasicLimitInformation.LimitFlags = windows.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
	}
	_, err := windows.SetInformationJobObject(is, windows.JobObjectExtendedLimitInformation,
		uintptr(unsafe.Pointer(&bilgi)), uint32(unsafe.Sizeof(bilgi)))
	return err
}

// surecAtamaOncesi, yalniz sinama icindir (bos olabilir): surec olusturulduktan
// sonra, is nesnesine atanmadan ve surdurulmeden once surecin pid'iyle
// cagrilir. Sinama buraya gecikme koyarak atama yarisini yeniden uretir.
var surecAtamaOncesi func(pid int)

// surecBaslat, komutu penceresiz baslatir ve bir is nesnesine baglar. Is
// nesnesi surecin sonradan dogurdugu butun alt surecleri de kapsar.
// kayit Windows'ta kullanilmaz (sahipsiz sureci cekirdek oldurur; Linux'ta
// sonraki acilista supurulur).
//
// Surec askida (CREATE_SUSPENDED) olusturulur, ise atanir, sonra surdurulur:
// boylece ilk komutunu calistirmadan istedir ve dogurdugu her alt surec de
// iste dogar. Once baslatip sonra atamak yarisirdi: yuk altinda kabuk atamadan
// once cocuk dogurursa cocuk isten kacar, iptal ve zaman asiminda olmezdi.
//
// Is nesnesi "kapaninca oldur"dur (isNesnesiKur): ajan sert oldurulurse gorev
// agaci da olur. Gorev normal bitince bayrak kaldirilip tutamak kapatilir
// (kapat): komutun bilerek arkada biraktigi surecler (ornegin "start
// notepad") eskisi gibi yasar.
//
// Ic ice is nesneleri: ajan surecinin kendisi bir iste olabilir (baska bir
// servis sarmalayicisi, gelistirme ortami). Windows 8'den beri surec ikinci
// (ic ice) ise atanabilir; atama basarisizsa (cok eski Windows ya da UI
// sinirli dis is) is nesnesi yoktur ve oldur taskkill'e duser (sert olumde
// koruma yok).
func surecBaslat(cmd *exec.Cmd, _ *surecKaydi) (*surec, error) {
	if cmd.SysProcAttr == nil {
		cmd.SysProcAttr = &syscall.SysProcAttr{}
	}
	cmd.SysProcAttr.HideWindow = true
	cmd.SysProcAttr.CreationFlags |= windows.CREATE_NEW_PROCESS_GROUP | windows.CREATE_NO_WINDOW | windows.CREATE_SUSPENDED
	if err := cmd.Start(); err != nil {
		return nil, err
	}
	s := &surec{pid: cmd.Process.Pid, cmd: cmd}
	if surecAtamaOncesi != nil {
		surecAtamaOncesi(s.pid)
	}
	is, err := isNesnesiKur()
	if err == nil {
		var h windows.Handle
		h, err = windows.OpenProcess(windows.PROCESS_SET_QUOTA|windows.PROCESS_TERMINATE, false, uint32(s.pid))
		if err == nil {
			err = windows.AssignProcessToJobObject(is, h)
			windows.CloseHandle(h)
		}
		if err != nil {
			windows.CloseHandle(is)
			is = 0
		}
	}
	s.is = is
	// Is nesnesi kurulamasa da surec surdurulur (oldur o zaman taskkill'e
	// duser). Surdurulemezse askida surec hic calismaz: oldurulur, Wait
	// beklenir (borular ve kopyalayicilar birakilir) ve hata doner.
	if err := anaIsParcaciginiSurdur(uint32(s.pid)); err != nil {
		_ = cmd.Process.Kill()
		_ = cmd.Wait()
		s.kapat()
		return nil, fmt.Errorf("süreç sürdürülemedi: %w", err)
	}
	return s, nil
}

// anaIsParcaciginiSurdur, askida olusturulmus surecin is parcacigini
// surdurur. Askida olusturulan surecte tek is parcacigi (ana) vardir; disaridan
// eklenmis baska is parcacigi zaten calisiyorsa ResumeThread ona dokunmaz
// (askida sayisi 0 kalir). Surec tutamagi os.Process'te acik oldugundan pid
// bu arada baska surece gecemez.
func anaIsParcaciginiSurdur(pid uint32) error {
	snap, err := windows.CreateToolhelp32Snapshot(windows.TH32CS_SNAPTHREAD, 0)
	if err != nil {
		return err
	}
	defer windows.CloseHandle(snap)
	surdurulen := 0
	var e windows.ThreadEntry32
	e.Size = uint32(unsafe.Sizeof(e))
	for err := windows.Thread32First(snap, &e); err == nil; err = windows.Thread32Next(snap, &e) {
		if e.OwnerProcessID != pid {
			continue
		}
		h, err := windows.OpenThread(windows.THREAD_SUSPEND_RESUME, false, e.ThreadID)
		if err != nil {
			return fmt.Errorf("OpenThread: %w", err)
		}
		_, err = windows.ResumeThread(h)
		windows.CloseHandle(h)
		if err != nil {
			return fmt.Errorf("ResumeThread: %w", err)
		}
		surdurulen++
	}
	if surdurulen == 0 {
		return errors.New("sürecin iş parçacığı bulunamadı")
	}
	return nil
}

// oldur, sureci butun alt surecleriyle oldurur.
func (s *surec) oldur() {
	s.mu.Lock()
	defer s.mu.Unlock()
	if s.kapali {
		return
	}
	if s.is != 0 {
		if err := windows.TerminateJobObject(s.is, 1); err == nil {
			return
		}
	}
	// Is nesnesi kurulamadiysa agaci taskkill ile oldur.
	tk := exec.Command(sistemYolu("taskkill.exe"), "/T", "/F", "/PID", strconv.Itoa(s.pid))
	tk.SysProcAttr = &syscall.SysProcAttr{HideWindow: true, CreationFlags: windows.CREATE_NO_WINDOW}
	if err := tk.Run(); err != nil {
		_ = s.cmd.Process.Kill()
	}
}

// kapat, is nesnesini serbest birakir (surec bittikten sonra cagrilir).
// Once "kapaninca oldur" bayragi kaldirilir: gorev normal bittiyse geride
// biraktigi surecler yasamali. (Iptal ve zaman asiminda is zaten
// TerminateJobObject ile bosaltilmistir.) Bayrak kaldirilamazsa tutamak yine
// kapatilir; o zaman geride kalanlar olur.
func (s *surec) kapat() {
	s.mu.Lock()
	defer s.mu.Unlock()
	if s.kapali {
		return
	}
	s.kapali = true
	if s.is != 0 {
		_ = oldurBayragi(s.is, false)
		windows.CloseHandle(s.is)
		s.is = 0
	}
}
