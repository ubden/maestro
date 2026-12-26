//go:build windows && amd64

package masa

import (
	"syscall"
	"unsafe"

	"golang.org/x/sys/windows"
)

var (
	user32   = windows.NewLazySystemDLL("user32.dll")
	dwmapi   = windows.NewLazySystemDLL("dwmapi.dll")
	gdi32    = windows.NewLazySystemDLL("gdi32.dll")
	ole32    = windows.NewLazySystemDLL("ole32.dll")
	kernel32 = windows.NewLazySystemDLL("kernel32.dll")

	procRegisterClassExW             = user32.NewProc("RegisterClassExW")
	procCreateWindowExW              = user32.NewProc("CreateWindowExW")
	procDefWindowProcW               = user32.NewProc("DefWindowProcW")
	procDestroyWindow                = user32.NewProc("DestroyWindow")
	procShowWindow                   = user32.NewProc("ShowWindow")
	procSetWindowPos                 = user32.NewProc("SetWindowPos")
	procGetMessageW                  = user32.NewProc("GetMessageW")
	procTranslateMessage             = user32.NewProc("TranslateMessage")
	procDispatchMessageW             = user32.NewProc("DispatchMessageW")
	procPostMessageW                 = user32.NewProc("PostMessageW")
	procPostQuitMessage              = user32.NewProc("PostQuitMessage")
	procGetWindowLongPtrW            = user32.NewProc("GetWindowLongPtrW")
	procSetWindowLongPtrW            = user32.NewProc("SetWindowLongPtrW")
	procSetLayeredWindowAttributes   = user32.NewProc("SetLayeredWindowAttributes")
	procMonitorFromPoint             = user32.NewProc("MonitorFromPoint")
	procGetMonitorInfoW              = user32.NewProc("GetMonitorInfoW")
	procSetThreadDpiAwarenessContext = user32.NewProc("SetThreadDpiAwarenessContext")
	procGetDpiForWindow              = user32.NewProc("GetDpiForWindow")
	procLoadCursorW                  = user32.NewProc("LoadCursorW")
	procBeginPaint                   = user32.NewProc("BeginPaint")
	procEndPaint                     = user32.NewProc("EndPaint")
	procFillRect                     = user32.NewProc("FillRect")
	procGetClientRect                = user32.NewProc("GetClientRect")
	procGetWindowRect                = user32.NewProc("GetWindowRect")
	procClientToScreen               = user32.NewProc("ClientToScreen")
	procGetCursorPos                 = user32.NewProc("GetCursorPos")
	procIsWindowVisible              = user32.NewProc("IsWindowVisible")

	shcore               = windows.NewLazySystemDLL("shcore.dll")
	procGetDpiForMonitor = shcore.NewProc("GetDpiForMonitor")

	procDwmEnableBlurBehindWindow = dwmapi.NewProc("DwmEnableBlurBehindWindow")
	procDwmSetWindowAttribute     = dwmapi.NewProc("DwmSetWindowAttribute")

	procCreateRectRgn  = gdi32.NewProc("CreateRectRgn")
	procDeleteObject   = gdi32.NewProc("DeleteObject")
	procGetStockObject = gdi32.NewProc("GetStockObject")

	procCoInitializeEx = ole32.NewProc("CoInitializeEx")
	procCoUninitialize = ole32.NewProc("CoUninitialize")

	procGetModuleHandleW = kernel32.NewProc("GetModuleHandleW")
)

// Pencere stilleri ve iletiler.
const (
	wsPopup = 0x80000000

	wsExTopmost             = 0x00000008
	wsExTransparent         = 0x00000020
	wsExToolwindow          = 0x00000080
	wsExLayered             = 0x00080000
	wsExNoRedirectionBitmap = 0x00200000
	wsExNoActivate          = 0x08000000

	gwlExStyle = -20

	lwaAlpha = 0x2

	swHide           = 0
	swShowNoActivate = 4

	swpNoSize        = 0x0001
	swpNoMove        = 0x0002
	swpNoZOrder      = 0x0004
	swpNoActivate    = 0x0010
	swpFrameChanged  = 0x0020
	swpShowWindow    = 0x0040
	swpNoOwnerZOrder = 0x0200

	wmDestroy       = 0x0002
	wmMove          = 0x0003
	wmSize          = 0x0005
	wmPaint         = 0x000F
	wmClose         = 0x0010
	wmEraseBkgnd    = 0x0014
	wmSettingChange = 0x001A
	wmMouseActivate = 0x0021
	wmDisplayChange = 0x007E
	wmDpiChanged    = 0x02E0
	wmApp           = 0x8000
	wmIs            = wmApp + 1 // is kuyrugunu bosalt

	maNoActivate = 3

	spiSetWorkArea = 0x002F

	monitorDefaultToPrimary = 1

	coinitApartmentThreaded = 0x2

	idcArrow = 32512

	blackBrush = 4

	dwmBbEnable     = 0x1
	dwmBbBlurRegion = 0x2

	dwmwaTransitionsForceDisabled = 3
)

// hwndTopmost, SetWindowPos'un "en ustte" eklenme yeridir ((HWND)-1).
var hwndTopmost = ^uintptr(0)

// dpiPerMonitorV2, DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 ((HANDLE)-4).
var dpiPerMonitorV2 = ^uintptr(3)

type wndClassEx struct {
	Size       uint32
	Style      uint32
	WndProc    uintptr
	ClsExtra   int32
	WndExtra   int32
	Instance   uintptr
	Icon       uintptr
	Cursor     uintptr
	Background uintptr
	MenuName   *uint16
	ClassName  *uint16
	IconSm     uintptr
}

type msg struct {
	Hwnd    uintptr
	Message uint32
	WParam  uintptr
	LParam  uintptr
	Time    uint32
	Pt      struct{ X, Y int32 }
	Private uint32
}

type rect struct{ Left, Top, Right, Bottom int32 }

type monitorInfo struct {
	Size    uint32
	Monitor rect
	Work    rect
	Flags   uint32
}

type paintStruct struct {
	Hdc       uintptr
	Erase     int32
	Paint     rect
	Restore   int32
	IncUpdate int32
	Reserved  [32]byte
}

type dwmBlurBehind struct {
	Flags                uint32
	Enable               int32
	RgnBlur              uintptr
	TransitionOnMaximize int32
}

func getWindowLongPtr(h uintptr, i int32) uintptr {
	r, _, _ := procGetWindowLongPtrW.Call(h, uintptr(i))
	return r
}

func setWindowLongPtr(h uintptr, i int32, v uintptr) {
	_, _, _ = procSetWindowLongPtrW.Call(h, uintptr(i), v)
}

func setWindowPos(h, sonra uintptr, x, y, g, yk int32, bayrak uint32) error {
	r, _, err := procSetWindowPos.Call(h, sonra, uintptr(x), uintptr(y), uintptr(g), uintptr(yk), uintptr(bayrak))
	if r == 0 {
		return err
	}
	return nil
}

func postMessage(h uintptr, m uint32, w, l uintptr) {
	_, _, _ = procPostMessageW.Call(h, uintptr(m), w, l)
}

// birincilCalismaAlani, birincil ekranin calisma alani (cagiran is
// parcacigi monitor basina DPI farkindaysa fiziksel piksel) ve etkin
// DPI'sidir (okunamazsa 96).
func birincilCalismaAlani() (Dikdortgen, int, error) {
	mon, _, err := procMonitorFromPoint.Call(0, monitorDefaultToPrimary)
	if mon == 0 {
		return Dikdortgen{}, 0, err
	}
	mi := monitorInfo{Size: uint32(unsafe.Sizeof(monitorInfo{}))}
	r, _, err := procGetMonitorInfoW.Call(mon, uintptr(unsafe.Pointer(&mi)))
	if r == 0 {
		return Dikdortgen{}, 0, err
	}
	dpi := 96
	if procGetDpiForMonitor.Find() == nil {
		var x, y uint32
		if h, _, _ := procGetDpiForMonitor.Call(mon, 0 /* MDT_EFFECTIVE_DPI */, uintptr(unsafe.Pointer(&x)), uintptr(unsafe.Pointer(&y))); h == 0 && x > 0 {
			dpi = int(x)
		}
	}
	return Dikdortgen{Sol: int(mi.Work.Left), Ust: int(mi.Work.Top), Sag: int(mi.Work.Right), Alt: int(mi.Work.Bottom)}, dpi, nil
}

// istemciEkrani, pencerenin istemci alaninin ekran dikdortgenidir (fiziksel
// piksel). Her is parcacigindan cagrilabilir.
func istemciEkrani(h uintptr) (Dikdortgen, bool) {
	if h == 0 {
		return Dikdortgen{}, false
	}
	var r rect
	if ok, _, _ := procGetClientRect.Call(h, uintptr(unsafe.Pointer(&r))); ok == 0 {
		return Dikdortgen{}, false
	}
	var n struct{ X, Y int32 }
	if ok, _, _ := procClientToScreen.Call(h, uintptr(unsafe.Pointer(&n))); ok == 0 {
		return Dikdortgen{}, false
	}
	return Dikdortgen{Sol: int(n.X), Ust: int(n.Y), Sag: int(n.X + r.Right), Alt: int(n.Y + r.Bottom)}, true
}

// imlecKonumu, gercek imlecin ekran konumudur (fiziksel piksel).
func imlecKonumu() (int, int, bool) {
	var n struct{ X, Y int32 }
	if ok, _, _ := procGetCursorPos.Call(uintptr(unsafe.Pointer(&n))); ok == 0 {
		return 0, 0, false
	}
	return int(n.X), int(n.Y), true
}

func coInit() error {
	r, _, _ := procCoInitializeEx.Call(0, coinitApartmentThreaded)
	// S_OK (0) ya da S_FALSE (1, zaten acik) kabul.
	if int32(r) < 0 {
		return syscall.Errno(r)
	}
	return nil
}
