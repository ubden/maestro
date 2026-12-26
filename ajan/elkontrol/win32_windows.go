//go:build windows

package elkontrol

import (
	"errors"
	"fmt"
	"time"
	"unsafe"

	"golang.org/x/sys/windows"

	"github.com/ubden/maestro/ajan/el"
)

var (
	user32   = windows.NewLazySystemDLL("user32.dll")
	kernel32 = windows.NewLazySystemDLL("kernel32.dll")

	pGetDpiForWindow   = user32.NewProc("GetDpiForWindow")
	pMonitorFromWindow = user32.NewProc("MonitorFromWindow")
	pGetMonitorInfoW   = user32.NewProc("GetMonitorInfoW")
	pOpenClipboard     = user32.NewProc("OpenClipboard")
	pCloseClipboard    = user32.NewProc("CloseClipboard")
	pEmptyClipboard    = user32.NewProc("EmptyClipboard")
	pSetClipboardData  = user32.NewProc("SetClipboardData")
	pGlobalAlloc       = kernel32.NewProc("GlobalAlloc")
	pGlobalLock        = kernel32.NewProc("GlobalLock")
	pGlobalUnlock      = kernel32.NewProc("GlobalUnlock")
	pGlobalFree        = kernel32.NewProc("GlobalFree")
	pQPC               = kernel32.NewProc("QueryPerformanceCounter")
	pQPF               = kernel32.NewProc("QueryPerformanceFrequency")

	qpcHz = func() float64 {
		var f int64
		pQPF.Call(uintptr(unsafe.Pointer(&f)))
		return float64(f)
	}()
)

type w32rect struct{ Sol, Ust, Sag, Alt int32 }

// pencereEkrani, pencerenin bulundugu monitorun dikdortgeni (fiziksel
// piksel; surec monitor basina DPI farkinda v2) ve pencerenin DPI'sidir:
// mutlak imlec kipi bu monitore eslenir.
func pencereEkrani(h uintptr) (el.Dikdortgen, int, bool) {
	if h == 0 {
		return el.Dikdortgen{}, 0, false
	}
	d, _, _ := pGetDpiForWindow.Call(h)
	mon, _, _ := pMonitorFromWindow.Call(h, 2) // MONITOR_DEFAULTTONEAREST
	if mon == 0 {
		return el.Dikdortgen{}, int(d), false
	}
	mi := struct {
		Boyut   uint32
		Monitor w32rect
		Calisma w32rect
		Bayrak  uint32
	}{Boyut: 40}
	if r, _, _ := pGetMonitorInfoW.Call(mon, uintptr(unsafe.Pointer(&mi))); r == 0 {
		return el.Dikdortgen{}, int(d), false
	}
	m := mi.Monitor
	return el.Dikdortgen{Sol: int(m.Sol), Ust: int(m.Ust), Genislik: int(m.Sag - m.Sol), Yukseklik: int(m.Alt - m.Ust)}, int(d), true
}

// saatUs, yuksek cozunurluklu sayactir (mikrosaniye; time.Now Windows'ta
// saat kesmesi adimiyla ilerleyebilir, milisaniye alti sureler icin yetmez).
func saatUs() float64 {
	var c int64
	pQPC.Call(uintptr(unsafe.Pointer(&c)))
	return float64(c) / qpcHz * 1e6
}

// panoyaYaz, metni panoya (CF_UNICODETEXT) koyar. Pencere odak almadigi
// icin sayfanin kendi pano API'si calismaz; is Go'dadir.
func panoyaYaz(metin string) error {
	u, err := windows.UTF16FromString(metin)
	if err != nil {
		return err
	}
	var r uintptr
	for i := 0; i < 10; i++ {
		if r, _, err = pOpenClipboard.Call(0); r != 0 {
			break
		}
		time.Sleep(20 * time.Millisecond)
	}
	if r == 0 {
		return fmt.Errorf("OpenClipboard: %v", err)
	}
	defer pCloseClipboard.Call()
	pEmptyClipboard.Call()
	boyut := uintptr(len(u) * 2)
	h, _, err := pGlobalAlloc.Call(0x0002, boyut) // GMEM_MOVEABLE
	if h == 0 {
		return fmt.Errorf("GlobalAlloc: %v", err)
	}
	p, _, _ := pGlobalLock.Call(h)
	if p == 0 {
		pGlobalFree.Call(h)
		return errors.New("GlobalLock başarısız")
	}
	// p, GlobalLock'un dondugu (Go yigini disindaki) adrestir.
	copy(unsafe.Slice(*(**uint16)(unsafe.Pointer(&p)), len(u)), u)
	pGlobalUnlock.Call(h)
	if r, _, err := pSetClipboardData.Call(13, h); r == 0 { // CF_UNICODETEXT
		pGlobalFree.Call(h)
		return fmt.Errorf("SetClipboardData: %v", err)
	}
	return nil
}
