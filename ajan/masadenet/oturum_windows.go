//go:build windows

package masadenet

import (
	"errors"
	"runtime"
	"unsafe"

	"golang.org/x/sys/windows"
)

// OturumIzle, bu oturumun kilit ve baglanti degisimlerini (WTS bildirimleri:
// kilit/acma, konsol/uzak baglanti kopmasi ve gelmesi, oturum kapanisi)
// bildirir: kilitli = kilitli ya da bagli degil. Ilk durum hemen bildirilir.
// Gizli, yalniz ileti alan bir pencere ve kendi ileti dongusuyle calisir
// (bostayken CPU harcamaz). Donen islev izlemeyi durdurur.
func OturumIzle(f func(kilitli bool)) (func(), error) {
	hazir := make(chan error, 1)
	var hwnd uintptr
	bitti := make(chan struct{})
	go func() {
		runtime.LockOSThread()
		defer close(bitti)
		h, err := wtsPenceresi(f)
		if err != nil {
			hazir <- err
			return
		}
		hwnd = h
		ilk, ilkVar := false, false
		if kilitli, kopuk, err := oturumKilitli(); err == nil {
			wtsDurum.kilitli, wtsDurum.kopuk = kilitli, kopuk
			ilk, ilkVar = kilitli || kopuk, true
		}
		hazir <- nil
		if ilkVar {
			f(ilk)
		}
		var m [48]byte
		for {
			r, _, _ := pGetMessageW.Call(uintptr(unsafe.Pointer(&m[0])), 0, 0, 0)
			if int32(r) <= 0 {
				break
			}
			pDispatchMessageW.Call(uintptr(unsafe.Pointer(&m[0])))
		}
		pWTSUnRegister.Call(hwnd)
	}()
	if err := <-hazir; err != nil {
		return nil, err
	}
	return func() {
		pPostMessageW.Call(hwnd, 0x0010, 0, 0) // WM_CLOSE → DestroyWindow → WM_DESTROY → PostQuitMessage
		<-bitti
	}, nil
}

var (
	wUser32   = windows.NewLazySystemDLL("user32.dll")
	wWtsapi32 = windows.NewLazySystemDLL("wtsapi32.dll")

	pRegisterClassExW = wUser32.NewProc("RegisterClassExW")
	pCreateWindowExW  = wUser32.NewProc("CreateWindowExW")
	pDefWindowProcW   = wUser32.NewProc("DefWindowProcW")
	pDestroyWindow    = wUser32.NewProc("DestroyWindow")
	pGetMessageW      = wUser32.NewProc("GetMessageW")
	pDispatchMessageW = wUser32.NewProc("DispatchMessageW")
	pPostMessageW     = wUser32.NewProc("PostMessageW")
	pPostQuitMessage  = wUser32.NewProc("PostQuitMessage")

	pWTSRegister   = wWtsapi32.NewProc("WTSRegisterSessionNotification")
	pWTSUnRegister = wWtsapi32.NewProc("WTSUnRegisterSessionNotification")
	pWTSQuery      = wWtsapi32.NewProc("WTSQuerySessionInformationW")

	wtsSinif  = windows.StringToUTF16Ptr("MaestroMasaOturumIzleyici")
	wtsCagri  = windows.NewCallback(wtsWndProc)
	wtsIslevi func(kilitli bool)
	wtsDurum  struct{ kilitli, kopuk bool }
)

const (
	wmWTSSessionChange   = 0x02B1
	wtsConsoleConnect    = 0x1
	wtsConsoleDisconnect = 0x2
	wtsRemoteConnect     = 0x3
	wtsRemoteDisconnect  = 0x4
	wtsSessionLogoff     = 0x6
	wtsSessionLock       = 0x7
	wtsSessionUnlock     = 0x8
	notifyForThisSession = 0
)

func wtsPenceresi(f func(bool)) (uintptr, error) {
	if err := pWTSRegister.Find(); err != nil {
		return 0, err
	}
	wtsIslevi = f
	wc := struct {
		Boyut, Stil         uint32
		WndProc             uintptr
		SinifEk, PencereEk  int32
		Ornek, Simge, Imlec uintptr
		ArkaPlan            uintptr
		Menu, Sinif         *uint16
		KucukSimge          uintptr
	}{WndProc: wtsCagri, Sinif: wtsSinif}
	wc.Boyut = uint32(unsafe.Sizeof(wc))
	pRegisterClassExW.Call(uintptr(unsafe.Pointer(&wc)))
	const hwndMessage = ^uintptr(2) // (HWND)-3: yalniz ileti alan pencere
	h, _, e := pCreateWindowExW.Call(0, uintptr(unsafe.Pointer(wtsSinif)), 0, 0, 0, 0, 0, 0, hwndMessage, 0, 0, 0)
	if h == 0 {
		return 0, e
	}
	if r, _, e := pWTSRegister.Call(h, notifyForThisSession); r == 0 {
		pDestroyWindow.Call(h)
		return 0, e
	}
	return h, nil
}

func wtsWndProc(h, m, w, l uintptr) uintptr {
	switch m {
	case wmWTSSessionChange:
		degisti := true
		switch w {
		case wtsSessionLock:
			wtsDurum.kilitli = true
		case wtsSessionUnlock:
			wtsDurum.kilitli = false
		case wtsConsoleDisconnect, wtsRemoteDisconnect, wtsSessionLogoff:
			wtsDurum.kopuk = true
		case wtsConsoleConnect, wtsRemoteConnect:
			wtsDurum.kopuk = false
		default:
			degisti = false
		}
		if degisti && wtsIslevi != nil {
			wtsIslevi(wtsDurum.kilitli || wtsDurum.kopuk)
		}
		return 0
	case 0x0002: // WM_DESTROY
		pPostQuitMessage.Call(0)
		return 0
	}
	r, _, _ := pDefWindowProcW.Call(h, m, w, l)
	return r
}

// oturumKilitli, bu oturumun kilitli olup olmadigini ve bagli olmadigini
// okur (WTSSessionInfoEx; Windows 10/11).
func oturumKilitli() (kilitli, kopuk bool, err error) {
	var oturum uint32
	if err := windows.ProcessIdToSessionId(windows.GetCurrentProcessId(), &oturum); err != nil {
		return false, false, err
	}
	type level1 struct {
		SessionID      uint32
		SessionState   uint32
		SessionFlags   int32
		WinStationName [33]uint16
		UserName       [21]uint16
		DomainName     [18]uint16
	}
	type infoEx struct {
		Level uint32
		_     uint32
		Data  level1
	}
	var bilgi *infoEx
	var n uint32
	r, _, e := pWTSQuery.Call(0, uintptr(oturum), 25 /* WTSSessionInfoEx */, uintptr(unsafe.Pointer(&bilgi)), uintptr(unsafe.Pointer(&n)))
	if r == 0 || bilgi == nil {
		return false, false, e
	}
	defer windows.WTSFreeMemory(uintptr(unsafe.Pointer(bilgi)))
	if uintptr(n) < unsafe.Sizeof(infoEx{}) || bilgi.Level != 1 {
		return false, false, errors.New("WTSSessionInfoEx yanıtı beklenmedik")
	}
	return bilgi.Data.SessionFlags == 0 /* WTS_SESSIONSTATE_LOCK */, bilgi.Data.SessionState != windows.WTSActive, nil
}
