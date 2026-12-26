//go:build windows

package oturum

import (
	"time"
	"unsafe"

	"golang.org/x/sys/windows"
)

var (
	user32SonGirdi      = windows.NewLazySystemDLL("user32.dll")
	kernel32SonGirdi    = windows.NewLazySystemDLL("kernel32.dll")
	procGetLastInputInf = user32SonGirdi.NewProc("GetLastInputInfo")
	procGetTickCount    = kernel32SonGirdi.NewProc("GetTickCount")
)

// lastInputInfo, LASTINPUTINFO'dur.
type lastInputInfo struct {
	cbSize uint32
	dwTime uint32
}

// IsletimSonGirdi, bu oturumdaki son girdinin (klavye, fare, dokunma) anidir
// (GetLastInputInfo; yalniz zaman, icerik yok). Okunamazsa sifir doner.
// GetTickCount ile ayni 32 bitlik sayactan fark alinir; 49,7 gunluk sarma
// isaretsiz cikarmayla dogru kalir.
func IsletimSonGirdi() time.Time {
	if procGetLastInputInf.Find() != nil || procGetTickCount.Find() != nil {
		return time.Time{}
	}
	li := lastInputInfo{cbSize: uint32(unsafe.Sizeof(lastInputInfo{}))}
	if r, _, _ := procGetLastInputInf.Call(uintptr(unsafe.Pointer(&li))); r == 0 {
		return time.Time{}
	}
	simdi := time.Now()
	tik, _, _ := procGetTickCount.Call()
	bos := uint32(tik) - li.dwTime
	return simdi.Add(-time.Duration(bos) * time.Millisecond)
}
