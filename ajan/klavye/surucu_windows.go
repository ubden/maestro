//go:build windows

package klavye

import (
	"errors"
	"fmt"
	"runtime"
	"sync/atomic"
	"time"
	"unsafe"

	"golang.org/x/sys/windows"
)

var (
	user32 = windows.NewLazySystemDLL("user32.dll")

	pSendInput           = user32.NewProc("SendInput")
	pGetAsyncKeyState    = user32.NewProc("GetAsyncKeyState")
	pSetWindowsHookExW   = user32.NewProc("SetWindowsHookExW")
	pUnhookWindowsHookEx = user32.NewProc("UnhookWindowsHookEx")
	pCallNextHookEx      = user32.NewProc("CallNextHookEx")
	pGetMessageW         = user32.NewProc("GetMessageW")
	pPeekMessageW        = user32.NewProc("PeekMessageW")
	pPostThreadMessageW  = user32.NewProc("PostThreadMessageW")
	pGetModuleHandleW    = windows.NewLazySystemDLL("kernel32.dll").NewProc("GetModuleHandleW")
)

// Gercek, SendInput ile gercek klavye girdisi veren surucudur.
func Gercek() Surucu { return gercek{} }

type gercek struct{}

func (gercek) Gonder(l []Olay) error {
	if len(l) == 0 {
		return nil
	}
	g, err := girdiler(l)
	if err != nil {
		return err
	}
	for _, x := range g {
		if x.Tur != girdiKlavye {
			return fmt.Errorf("klavye dışı girdi reddedildi (tür %d)", x.Tur)
		}
	}
	n, _, e := pSendInput.Call(uintptr(len(g)), uintptr(unsafe.Pointer(&g[0])), unsafe.Sizeof(g[0]))
	if int(n) != len(g) {
		return fmt.Errorf("SendInput %d/%d klavye girdisi verdi: %v", n, len(g), e)
	}
	// Not: UIPI (yukseltilmis pencere, guvenli masaustu) girdiyi sessizce
	// atabilir; donus degeri bunu soylemez. Cagiran on plan penceresinin
	// butunluk duzeyini once denetler.
	return nil
}

func (gercek) Basili(vk uint16) (bool, error) {
	r, _, _ := pGetAsyncKeyState.Call(uintptr(vk))
	return uint16(r)&0x8000 != 0, nil
}

// --- dusuk duzey klavye kancasi: yalniz "gercek kullanici yazdi mi" ---

// Dinleyici, bizim imzamizi tasimayan her klavye olayini (gercek klavye, ya
// da baska bir yazilimin girdisi) "kullanici etkinligi" sayar. Hangi tusa
// basildigi HICBIR yerde tutulmaz: kanca yalniz sayac ve zaman yazar.
// Ayni anda tek Dinleyici calisabilir.
type Dinleyici struct {
	tid           uint32
	bizim, harici atomic.Uint64
	sonHarici     atomic.Int64
	bitti         chan struct{}
	durduruldu    atomic.Bool
}

const (
	whKlavyeLL      = 13 // WH_KEYBOARD_LL
	llkhfEnjekte    = 0x10
	wmQuit          = 0x0012
	pmNoRemove      = 0x0000
	kancaGecikmeSon = 5 * time.Second
)

type kbdllKanca struct {
	VK      uint32 // okunmaz
	Tarama  uint32 // okunmaz
	Bayrak  uint32
	Zaman   uint32
	EkBilgi uintptr
}

type araMesaj struct {
	Hwnd   uintptr
	Mesaj  uint32
	WParam uintptr
	LParam uintptr
	Zaman  uint32
	Pt     struct{ X, Y int32 }
	Ozel   uint32
}

var (
	etkinDinleyici atomic.Pointer[Dinleyici]
	kancaTutamaci  atomic.Uintptr
	kancaCagrisi   = windows.NewCallback(kancaIslevi)
)

func kancaIslevi(kod, w, l uintptr) uintptr {
	if int32(kod) >= 0 && l != 0 {
		if d := etkinDinleyici.Load(); d != nil {
			k := *(**kbdllKanca)(unsafe.Pointer(&l))
			if k.Bayrak&llkhfEnjekte != 0 && k.EkBilgi == Imza {
				d.bizim.Add(1)
			} else {
				d.harici.Add(1)
				d.sonHarici.Store(time.Now().UnixNano())
			}
		}
	}
	r, _, _ := pCallNextHookEx.Call(kancaTutamaci.Load(), kod, w, l)
	return r
}

// Dinle, kancayi kendi kilitli is parcaciginda kurar; kurulunca doner.
func Dinle() (*Dinleyici, error) {
	d := &Dinleyici{bitti: make(chan struct{})}
	if !etkinDinleyici.CompareAndSwap(nil, d) {
		return nil, errors.New("klavye dinleyicisi zaten çalışıyor")
	}
	hazir := make(chan error, 1)
	go d.dongu(hazir)
	if err := <-hazir; err != nil {
		<-d.bitti
		etkinDinleyici.CompareAndSwap(d, nil)
		return nil, err
	}
	return d, nil
}

func (d *Dinleyici) dongu(hazir chan<- error) {
	runtime.LockOSThread()
	defer close(d.bitti)
	d.tid = windows.GetCurrentThreadId()
	var m araMesaj
	pPeekMessageW.Call(uintptr(unsafe.Pointer(&m)), 0, 0, 0, pmNoRemove)
	ornek, _, _ := pGetModuleHandleW.Call(0)
	h, _, err := pSetWindowsHookExW.Call(whKlavyeLL, kancaCagrisi, ornek, 0)
	if h == 0 {
		hazir <- fmt.Errorf("düşük düzey klavye kancası kurulamadı: %v", err)
		return
	}
	kancaTutamaci.Store(h)
	defer func() {
		pUnhookWindowsHookEx.Call(h)
		kancaTutamaci.Store(0)
	}()
	hazir <- nil
	for {
		r, _, _ := pGetMessageW.Call(uintptr(unsafe.Pointer(&m)), 0, 0, 0)
		if int32(r) <= 0 {
			return
		}
	}
}

// SonHarici, son kullanici klavye olayinin zamanidir (yoksa sifir).
func (d *Dinleyici) SonHarici() time.Time {
	if n := d.sonHarici.Load(); n != 0 {
		return time.Unix(0, n)
	}
	return time.Time{}
}

// Sayac, kancanin gordugu bizim (imzali) ve harici klavye olaylarinin sayisidir.
func (d *Dinleyici) Sayac() (bizim, harici uint64) { return d.bizim.Load(), d.harici.Load() }

// Durdur, kancayi kaldirir ve is parcacigini bitirir.
func (d *Dinleyici) Durdur() {
	if !d.durduruldu.CompareAndSwap(false, true) {
		return
	}
	pPostThreadMessageW.Call(uintptr(d.tid), wmQuit, 0, 0)
	select {
	case <-d.bitti:
	case <-time.After(kancaGecikmeSon):
		return
	}
	etkinDinleyici.CompareAndSwap(d, nil)
}
