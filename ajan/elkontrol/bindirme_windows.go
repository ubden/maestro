//go:build windows

package elkontrol

import (
	"sync"
	"unsafe"

	"golang.org/x/sys/windows"

	"github.com/ubden/maestro/ajan/el"
)

var (
	shell32 = windows.NewLazySystemDLL("shell32.dll")

	pEnumDisplayMonitors          = user32.NewProc("EnumDisplayMonitors")
	pGetCursorPos                 = user32.NewProc("GetCursorPos")
	pSHQueryUserNotificationState = shell32.NewProc("SHQueryUserNotificationState")
	monitorSayaci                 = windows.NewCallback(monitorTopla)
	toplananMonitorler            []MonitorBilgisi
	monitorKilidi                 sync.Mutex
)

// monitorTopla, EnumDisplayMonitors geri cagrisidir (tek is parcacigindan,
// monitorlerVeImlec'in kilidiyle cagrilir).
func monitorTopla(mon, _, _, _ uintptr) uintptr {
	mi := struct {
		Boyut   uint32
		Monitor w32rect
		Calisma w32rect
		Bayrak  uint32
	}{Boyut: 40}
	if r, _, _ := pGetMonitorInfoW.Call(mon, uintptr(unsafe.Pointer(&mi))); r != 0 {
		m := mi.Monitor
		toplananMonitorler = append(toplananMonitorler, MonitorBilgisi{
			Dikdortgen: el.Dikdortgen{Sol: int(m.Sol), Ust: int(m.Ust), Genislik: int(m.Sag - m.Sol), Yukseklik: int(m.Alt - m.Ust)},
			Birincil:   mi.Bayrak&1 != 0, // MONITORINFOF_PRIMARY
		})
	}
	return 1
}

// monitorlerVeImlec, monitorler (fiziksel piksel; surec monitor basina DPI
// farkinda v2) ve gercek imlectir.
func monitorlerVeImlec() ([]MonitorBilgisi, *el.Nokta) {
	monitorKilidi.Lock()
	toplananMonitorler = nil
	pEnumDisplayMonitors.Call(0, 0, monitorSayaci, 0)
	l := toplananMonitorler
	toplananMonitorler = nil
	monitorKilidi.Unlock()
	var n struct{ X, Y int32 }
	if r, _, _ := pGetCursorPos.Call(uintptr(unsafe.Pointer(&n))); r == 0 {
		return l, nil
	}
	return l, &el.Nokta{X: float64(n.X), Y: float64(n.Y)}
}

// bildirimDurumu, SHQueryUserNotificationState'in sonucudur (QUNS_*; hata: -1).
func bildirimDurumu() int {
	if pSHQueryUserNotificationState.Find() != nil {
		return -1
	}
	var d int32
	if r, _, _ := pSHQueryUserNotificationState.Call(uintptr(unsafe.Pointer(&d))); r != 0 {
		return -1
	}
	return int(d)
}
