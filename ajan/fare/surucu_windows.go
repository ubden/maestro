//go:build windows

package fare

import (
	"fmt"
	"runtime"
	"unsafe"

	"golang.org/x/sys/windows"
)

var (
	user32 = windows.NewLazySystemDLL("user32.dll")

	pSendInput                                   = user32.NewProc("SendInput")
	pGetSystemMetrics                            = user32.NewProc("GetSystemMetrics")
	pGetCursorPos                                = user32.NewProc("GetCursorPos")
	pSetThreadDpiAwarenessContext                = user32.NewProc("SetThreadDpiAwarenessContext")
	pGetThreadDpiAwarenessContext                = user32.NewProc("GetThreadDpiAwarenessContext")
	pGetAwarenessFromDpiAwarenessContext         = user32.NewProc("GetAwarenessFromDpiAwarenessContext")
	pAreDpiAwarenessContextsEqual                = user32.NewProc("AreDpiAwarenessContextsEqual")
	pGetDpiAwarenessContextForProcess            = user32.NewProc("GetDpiAwarenessContextForProcess")
	pSetWindowsHookExW                           = user32.NewProc("SetWindowsHookExW")
	pUnhookWindowsHookEx                         = user32.NewProc("UnhookWindowsHookEx")
	pCallNextHookEx                              = user32.NewProc("CallNextHookEx")
	pGetMessageW                                 = user32.NewProc("GetMessageW")
	pPeekMessageW                                = user32.NewProc("PeekMessageW")
	pPostThreadMessageW                          = user32.NewProc("PostThreadMessageW")
	pRegisterHotKey                              = user32.NewProc("RegisterHotKey")
	pUnregisterHotKey                            = user32.NewProc("UnregisterHotKey")
	procGetModuleHandleW                         = windows.NewLazySystemDLL("kernel32.dll").NewProc("GetModuleHandleW")
	dpiBaglamiMonitorV2                  uintptr = ^uintptr(3) // DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 ((HANDLE)-4)
)

// GetSystemMetrics dizinleri.
const (
	smSanalX  = 76 // SM_XVIRTUALSCREEN
	smSanalY  = 77 // SM_YVIRTUALSCREEN
	smSanalG  = 78 // SM_CXVIRTUALSCREEN
	smSanalY2 = 79 // SM_CYVIRTUALSCREEN
)

// monitorV2, f'yi monitor basina DPI farkinda (v2) bir is parcaciginda
// calistirir: GetSystemMetrics ve GetCursorPos fiziksel piksel doner, mutlak
// SendInput ayni uzayda yorumlanir. Is parcacigi baglami sonra geri konur.
func monitorV2(f func()) {
	runtime.LockOSThread()
	defer runtime.UnlockOSThread()
	eski, _, _ := pSetThreadDpiAwarenessContext.Call(dpiBaglamiMonitorV2)
	defer func() {
		if eski != 0 {
			pSetThreadDpiAwarenessContext.Call(eski)
		}
	}()
	f()
}

// Gercek, SendInput ile gercek fare girdisi veren surucudur (girdiler Imza ile; gorevler: ajan/kumanda).
func Gercek() Surucu { return gercek{imza: Imza} }

// GercekEl (0.7.11), kamera ile el kontrolunun surucusudur: girdiler ImzaEl ile isaretlenir.
func GercekEl() Surucu { return gercek{imza: ImzaEl} }

type gercek struct{ imza uintptr }

func gonder(l []girdi) error {
	if len(l) == 0 {
		return nil
	}
	for _, g := range l {
		if g.Tur != girdiFare {
			return fmt.Errorf("fare dışı girdi reddedildi (tür %d)", g.Tur)
		}
	}
	var n uintptr
	var err error
	monitorV2(func() {
		n, _, err = pSendInput.Call(uintptr(len(l)), uintptr(unsafe.Pointer(&l[0])), unsafe.Sizeof(l[0]))
	})
	if int(n) != len(l) {
		return fmt.Errorf("SendInput %d/%d girdi verdi: %v", n, len(l), err)
	}
	// Not: UIPI (yukseltilmis pencere, UAC, kilit ekrani) girdiyi sessizce
	// atabilir; ne donus degeri ne GetLastError bunu soyler.
	return nil
}

func (g gercek) Tasi(n Nokta, e Dikdortgen) error {
	return gonder(imzala([]girdi{hareketGirdisi(n, e)}, g.imza))
}

func (g gercek) Dugme(d Dugme, bas bool) error {
	gi, err := dugmeGirdisi(d, bas)
	if err != nil {
		return err
	}
	return gonder(imzala([]girdi{gi}, g.imza))
}

func (g gercek) Tekerlek(dy, dx int) error { return gonder(imzala(tekerlekGirdileri(dy, dx), g.imza)) }

func (gercek) Konum() (Nokta, error) {
	var p struct{ X, Y int32 }
	var r uintptr
	var err error
	monitorV2(func() { r, _, err = pGetCursorPos.Call(uintptr(unsafe.Pointer(&p))) })
	if r == 0 {
		return Nokta{}, fmt.Errorf("GetCursorPos: %v", err)
	}
	return Nokta{int(p.X), int(p.Y)}, nil
}

func (gercek) SanalEkran() (Dikdortgen, error) { return SanalEkran() }

// SanalEkran, butun ekranlari kapsayan dikdortgendir (fiziksel piksel;
// birincil ekranin sol ustu 0,0; solda/ustte ekran varsa koordinat eksidir).
func SanalEkran() (Dikdortgen, error) {
	var d Dikdortgen
	monitorV2(func() {
		x, _, _ := pGetSystemMetrics.Call(smSanalX)
		y, _, _ := pGetSystemMetrics.Call(smSanalY)
		g, _, _ := pGetSystemMetrics.Call(smSanalG)
		h, _, _ := pGetSystemMetrics.Call(smSanalY2)
		d = Dikdortgen{int(int32(x)), int(int32(y)), int(int32(g)), int(int32(h))}
	})
	if d.Bos() {
		return d, fmt.Errorf("GetSystemMetrics sanal ekran boş döndü: %v", d)
	}
	return d, nil
}

// DPIBilgisi, surecin ve cagiran is parcaciginin DPI farkindaligidir.
type DPIBilgisi struct {
	Surec, IsParcacigi string // "farkında değil", "sistem", "monitör başına", "monitör başına v2"
	SurecV2            bool
}

func farkindalikAdi(baglam uintptr) string {
	if baglam == 0 {
		return "bilinmiyor"
	}
	if r, _, _ := pAreDpiAwarenessContextsEqual.Call(baglam, dpiBaglamiMonitorV2); r != 0 {
		return "monitör başına v2"
	}
	a, _, _ := pGetAwarenessFromDpiAwarenessContext.Call(baglam)
	switch int32(a) {
	case 0:
		return "farkında değil"
	case 1:
		return "sistem"
	case 2:
		return "monitör başına (v1)"
	}
	return fmt.Sprintf("bilinmeyen (%d)", int32(a))
}

// DPIDurumu, surecin (Windows 10 1803+) ve bu is parcaciginin DPI
// farkindaligini okur. Surec v2 degilse Gercek surucu yine her cagrida is
// parcacigini v2'ye alir; bu bilgi tani icindir.
func DPIDurumu() DPIBilgisi {
	var b DPIBilgisi
	if pGetDpiAwarenessContextForProcess.Find() == nil {
		c, _, _ := pGetDpiAwarenessContextForProcess.Call(uintptr(windows.CurrentProcess()))
		b.Surec = farkindalikAdi(c)
		r, _, _ := pAreDpiAwarenessContextsEqual.Call(c, dpiBaglamiMonitorV2)
		b.SurecV2 = r != 0
	} else {
		b.Surec = "okunamadı (Windows 10 1803 öncesi)"
	}
	c, _, _ := pGetThreadDpiAwarenessContext.Call()
	b.IsParcacigi = farkindalikAdi(c)
	return b
}

// SinaYabanciOlay, kullanici faresini benzetir: IMZASIZ iki mutlak hareketle
// imleci bir piksel kaydirip tam eski yerine koyar (sifir uzunlukta goreli
// hareket kancaya hic ulasmiyor; bu makinede goruldu). Dinleyici bunlari
// kullanici faresi sayar. Yalniz emniyet sinamasi icindir.
func SinaYabanciOlay() error {
	e, err := SanalEkran()
	if err != nil {
		return err
	}
	k, err := gercek{}.Konum()
	if err != nil {
		return err
	}
	yan := Nokta{k.X + 1, k.Y}
	if !e.Icinde(yan) {
		yan.X = k.X - 1
	}
	l := []girdi{hareketGirdisi(yan, e), hareketGirdisi(k, e)}
	for i := range l {
		l[i].Fare.EkBilgi = 0 // imzasiz: "bizim" sayilmasin
	}
	return gonder(l)
}
