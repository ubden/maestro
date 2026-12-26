//go:build windows

package tepsi

import (
	"errors"
	"sync"
	"syscall"
	"unsafe"

	"golang.org/x/sys/windows"
)

// Bildir (Asama 7.5), tepsi simgesinden kisa bir bildirim (Windows 10/11'de
// bildirim merkezi tostu) gosterir: "Maestro'ya ulaşılamadı" gibi. Simge
// fyne.io/systray'in (bu surecteki "SystrayClass" penceresi, simge kimligi
// 100) simgesidir; yalniz NIF_INFO alanlari degisir. Sessizdir (ses yok).
// bildirimin simgesi sistemin genel bilgi simgesi degil, reaktor
// cekirdegidir (NIIF_USER + buyuk simge); kurulamazsa bilgi simgesine duser.
func Bildir(baslik, metin string) error {
	h := tepsiPenceresi()
	if h == 0 {
		return errors.New("tepsi simgesi yok")
	}
	nid := bildirimVerisi{Wnd: h, ID: 100, Flags: nifInfo, InfoFlags: niifInfo | niifNoSound}
	if s := balonSimgesi(); s != 0 {
		nid.InfoFlags, nid.BalloonIcon = niifUser|niifLargeIcon|niifNoSound, s
	}
	nid.Size = uint32(unsafe.Sizeof(nid))
	kopyala(nid.Info[:], metin)
	kopyala(nid.InfoTitle[:], baslik)
	if r, _, err := pShellNotifyIconW.Call(nimModify, uintptr(unsafe.Pointer(&nid))); r == 0 {
		return err
	}
	return nil
}

const (
	nimModify     = 0x1
	nifInfo       = 0x10
	niifInfo      = 0x1
	niifUser      = 0x4
	niifNoSound   = 0x10
	niifLargeIcon = 0x20
)

var (
	balonOnce  sync.Once
	balonTutac windows.Handle
	pIconFrom  = bUser32.NewProc("CreateIconFromResourceEx")
)

// balonSimgesi, bildirimin buyuk simgesidir (durum noktasiz cekirdek, 48 px;
// bir kez kurulur, surec boyunca yasar).
func balonSimgesi() windows.Handle {
	balonOnce.Do(func() {
		b := cekirdekDib(48)
		h, _, _ := pIconFrom.Call(uintptr(unsafe.Pointer(&b[0])), uintptr(len(b)), 1, 0x00030000, 48, 48, 0)
		balonTutac = windows.Handle(h)
	})
	return balonTutac
}

// bildirimVerisi, NOTIFYICONDATAW'dir (systray'inkiyle ayni yerlesim).
type bildirimVerisi struct {
	Size                       uint32
	Wnd                        windows.Handle
	ID, Flags, CallbackMessage uint32
	Icon                       windows.Handle
	Tip                        [128]uint16
	State, StateMask           uint32
	Info                       [256]uint16
	Timeout, Version           uint32
	InfoTitle                  [64]uint16
	InfoFlags                  uint32
	GuidItem                   windows.GUID
	BalloonIcon                windows.Handle
}

var (
	bShell32           = windows.NewLazySystemDLL("shell32.dll")
	bUser32            = windows.NewLazySystemDLL("user32.dll")
	pShellNotifyIconW  = bShell32.NewProc("Shell_NotifyIconW")
	pEnumWindows       = bUser32.NewProc("EnumWindows")
	pGetClassNameW     = bUser32.NewProc("GetClassNameW")
	pGetWindowThreadID = bUser32.NewProc("GetWindowThreadProcessId")

	bulMu    sync.Mutex
	bulunan  windows.Handle
	bulCagri = syscall.NewCallback(func(h uintptr, _ uintptr) uintptr {
		var pid uint32
		pGetWindowThreadID.Call(h, uintptr(unsafe.Pointer(&pid)))
		if pid != windows.GetCurrentProcessId() {
			return 1
		}
		var ad [64]uint16
		n, _, _ := pGetClassNameW.Call(h, uintptr(unsafe.Pointer(&ad[0])), uintptr(len(ad)))
		if n > 0 && windows.UTF16ToString(ad[:n]) == "SystrayClass" {
			bulunan = windows.Handle(h)
			return 0
		}
		return 1
	})
)

// tepsiPenceresi, bu surecin systray penceresidir (yoksa 0).
func tepsiPenceresi() windows.Handle {
	bulMu.Lock()
	defer bulMu.Unlock()
	bulunan = 0
	pEnumWindows.Call(bulCagri, 0)
	return bulunan
}

func kopyala(hedef []uint16, s string) {
	u, err := windows.UTF16FromString(s)
	if err != nil {
		return
	}
	if len(u) > len(hedef) {
		u = u[:len(hedef)-1]
		u = append(u, 0)
	}
	copy(hedef, u)
}
