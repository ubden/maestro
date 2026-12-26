//go:build windows

package masa

import (
	"runtime"
	"sync"
	"sync/atomic"
	"unsafe"

	"golang.org/x/sys/windows"
)

// Kalkanin Windows yuzu (kalkan.go): bu surecte en az bir masa penceresi varken WH_MOUSE_LL ve WH_KEYBOARD_LL kancalari
// kendi kilitli is parcaciginda kurulur ve o is parcaciginin ileti dongusu doner (pencerenin UI is parcacigi WebView2 ile
// mesgul olsa da sistemin girdisi gecikmez). Kanca islevi yalniz kisa API cagrilari yapar: WindowFromPoint/GetAncestor
// (fare dugme ve tekerlek olaylarinda) ya da GetForegroundWindow/GetAncestor (tus olaylarinda), sonra pencereler
// haritasina bakar.

var (
	procSetWindowsHookExW   = user32.NewProc("SetWindowsHookExW")
	procUnhookWindowsHookEx = user32.NewProc("UnhookWindowsHookEx")
	procCallNextHookEx      = user32.NewProc("CallNextHookEx")
	procPostThreadMessageW  = user32.NewProc("PostThreadMessageW")
	procWindowFromPoint     = user32.NewProc("WindowFromPoint")
	procGetAncestor         = user32.NewProc("GetAncestor")
	procGetForegroundWindow = user32.NewProc("GetForegroundWindow")
	procPeekMessageW        = user32.NewProc("PeekMessageW")

	kalkanFareCagri   = windows.NewCallback(kalkanFareIslevi)
	kalkanKlavyeCagri = windows.NewCallback(kalkanKlavyeIslevi)

	kalkanMu      sync.Mutex
	kalkanSayi    int           // acik masa penceresi sayisi (kalkanAc/kalkanKapat)
	kalkanTid     atomic.Uint32 // kanca is parcacigi (0: calismiyor)
	kalkanBitti   chan struct{}
	kalkanEngel   atomic.Uint64 // engellenen olay sayisi (tani)
	kalkanSonHata atomic.Pointer[string]
)

const (
	whFareLL   = 14 // WH_MOUSE_LL
	whKlavyeLL = 13 // WH_KEYBOARD_LL
	gaKok      = 2  // GA_ROOT
	wmCik      = 0x0012
)

type kalkanFareYapi struct { // MSLLHOOKSTRUCT
	Pt      struct{ X, Y int32 }
	Veri    uint32
	Bayrak  uint32
	Zaman   uint32
	EkBilgi uintptr
}

type kalkanKlavyeYapi struct { // KBDLLHOOKSTRUCT
	VK, Tarama, Bayrak, Zaman uint32
	EkBilgi                   uintptr
}

// masaPenceresi, ust duzey pencerenin bu surecin masa penceresi (ya da el penceresi) olup olmadigidir.
func masaPenceresi(h uintptr) bool {
	if h == 0 {
		return false
	}
	k, _, _ := procGetAncestor.Call(h, gaKok)
	if k == 0 {
		k = h
	}
	_, var_ := pencereler.Load(k)
	return var_
}

func kalkanFareIslevi(kod, w, l uintptr) uintptr {
	if int32(kod) >= 0 && l != 0 {
		k := *(**kalkanFareYapi)(unsafe.Pointer(&l))
		masadaMi := func() bool {
			// POINT deger olarak verilir: amd64'te tek 64 bit yazmac (ajan/ekran NoktadakiPencere ile ayni).
			h, _, _ := procWindowFromPoint.Call(uintptr(uint32(k.Pt.X)) | uintptr(uint32(k.Pt.Y))<<32)
			return masaPenceresi(h)
		}
		if kalkanFareKarari(uint32(w), k.Bayrak, k.EkBilgi, masadaMi) {
			kalkanEngel.Add(1)
			return 1
		}
		if gercekFareBasmasi(uint32(w), k.Bayrak, k.EkBilgi, masadaMi) {
			gercekBasmaGoruldu()
		}
	}
	r, _, _ := procCallNextHookEx.Call(0, kod, w, l)
	return r
}

func kalkanKlavyeIslevi(kod, w, l uintptr) uintptr {
	if int32(kod) >= 0 && l != 0 {
		k := *(**kalkanKlavyeYapi)(unsafe.Pointer(&l))
		onPlanMasaMi := func() bool {
			h, _, _ := procGetForegroundWindow.Call()
			return masaPenceresi(h)
		}
		if kalkanKlavyeKarari(uint32(w), k.Bayrak, k.EkBilgi, onPlanMasaMi) {
			kalkanEngel.Add(1)
			return 1
		}
		if gercekTusBasmasi(uint32(w), k.Bayrak, k.EkBilgi, onPlanMasaMi) {
			gercekBasmaGoruldu()
		}
	}
	r, _, _ := procCallNextHookEx.Call(0, kod, w, l)
	return r
}

// kalkanAc, bir masa penceresi acildiginda cagrilir; ilk pencerede kancalari kurar. Kurulamazsa pencere yine acilir
// (kumandanin kendi denetimi gecerli kalir), neden KalkanDurumu'nda okunur.
func kalkanAc() {
	kalkanMu.Lock()
	defer kalkanMu.Unlock()
	kalkanSayi++
	if kalkanSayi > 1 || kalkanTid.Load() != 0 {
		return
	}
	hazir := make(chan struct{})
	bitti := make(chan struct{})
	kalkanBitti = bitti
	go kalkanDongu(hazir, bitti)
	<-hazir
}

// kalkanKapat, bir masa penceresi kapandiginda cagrilir; son pencerede kancalar kaldirilir.
func kalkanKapat() {
	kalkanMu.Lock()
	defer kalkanMu.Unlock()
	if kalkanSayi > 0 {
		kalkanSayi--
	}
	if kalkanSayi > 0 {
		return
	}
	if tid := kalkanTid.Load(); tid != 0 {
		procPostThreadMessageW.Call(uintptr(tid), wmCik, 0, 0)
		<-kalkanBitti
	}
}

func kalkanDongu(hazir, bitti chan struct{}) {
	runtime.LockOSThread()
	defer runtime.UnlockOSThread()
	defer close(bitti)
	_, _, _ = procSetThreadDpiAwarenessContext.Call(dpiPerMonitorV2) // kanca noktasi fiziksel piksel
	ornek, _, _ := procGetModuleHandleW.Call(0)
	fk, _, ferr := procSetWindowsHookExW.Call(whFareLL, kalkanFareCagri, ornek, 0)
	kk, _, kerr := procSetWindowsHookExW.Call(whKlavyeLL, kalkanKlavyeCagri, ornek, 0)
	if fk == 0 || kk == 0 {
		s := "kalkan kancası kurulamadı"
		if fk == 0 {
			s += " (fare: " + ferr.Error() + ")"
		}
		if kk == 0 {
			s += " (klavye: " + kerr.Error() + ")"
		}
		kalkanSonHata.Store(&s)
	} else {
		kalkanSonHata.Store(nil)
	}
	var m msg
	procPeekMessageW.Call(uintptr(unsafe.Pointer(&m)), 0, 0, 0, 0) // ileti kuyrugu olussun (PostThreadMessage kaybolmasin)
	kalkanTid.Store(windows.GetCurrentThreadId())
	close(hazir)
	for {
		r, _, _ := procGetMessageW.Call(uintptr(unsafe.Pointer(&m)), 0, 0, 0)
		if int32(r) <= 0 {
			break
		}
	}
	if fk != 0 {
		procUnhookWindowsHookEx.Call(fk)
	}
	if kk != 0 {
		procUnhookWindowsHookEx.Call(kk)
	}
	kalkanTid.Store(0)
}

// KalkanDurumu (tani): kancalar kurulu mu, engellenen olay sayisi, son kurulum hatasi.
func KalkanDurumu() (kurulu bool, engellenen uint64, hata string) {
	if s := kalkanSonHata.Load(); s != nil {
		hata = *s
	}
	return kalkanTid.Load() != 0 && hata == "", kalkanEngel.Load(), hata
}
