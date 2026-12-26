//go:build windows && amd64

package masa

import (
	"errors"
	"sync"
	"unsafe"
)

// Bindirme: monitoru kaplayan pencere (KonumMonitor) ve
// Maestro'nun kendi ekran goruntusunden gecici olarak gizlenme.

var (
	procSetWindowDisplayAffinity = user32.NewProc("SetWindowDisplayAffinity")
	procGetWindowDisplayAffinity = user32.NewProc("GetWindowDisplayAffinity")
	procDwmFlush                 = dwmapi.NewProc("DwmFlush")
)

const (
	monitorDefaultToNearest = 2
	wdaNone                 = 0x00
	wdaExcludeFromCapture   = 0x11
)

// hedefDikdortgen, pencerenin konumunun ekran dikdortgenidir (fiziksel
// piksel). KonumMonitor'da noktanin monitorunun tamami; otekilerde birincil
// calisma alanina gore (Olcekli ise DPI ile).
func (p *Pencere) hedefDikdortgen() (Dikdortgen, error) {
	if p.konum.Tur == KonumMonitor {
		m, ok := monitorDikdortgeni(p.konum.X, p.konum.Y)
		if !ok {
			return Dikdortgen{}, errors.New("monitör okunamadı")
		}
		return m, nil
	}
	alan, dpi, err := birincilCalismaAlani()
	if err != nil {
		return Dikdortgen{}, err
	}
	return konumHesapla(olcekle(p.konum, dpi), alan), nil
}

// monitorDikdortgeni, (x, y) noktasindaki (yoksa en yakin) monitorun tamamidir
// (fiziksel piksel; is parcacigi monitor basina DPI farkinda).
func monitorDikdortgeni(x, y int) (Dikdortgen, bool) {
	pt := uintptr(uint32(int32(x))) | uintptr(uint32(int32(y)))<<32
	mon, _, _ := procMonitorFromPoint.Call(pt, monitorDefaultToNearest)
	if mon == 0 {
		return Dikdortgen{}, false
	}
	mi := monitorInfo{Size: uint32(unsafe.Sizeof(monitorInfo{}))}
	if r, _, _ := procGetMonitorInfoW.Call(mon, uintptr(unsafe.Pointer(&mi))); r == 0 {
		return Dikdortgen{}, false
	}
	return Dikdortgen{Sol: int(mi.Monitor.Left), Ust: int(mi.Monitor.Top), Sag: int(mi.Monitor.Right), Alt: int(mi.Monitor.Bottom)}, true
}

// yakalamaMu, MaestroYakalamasi'nin ayni anda tek calismasi icindir.
var yakalamaMu sync.Mutex

// MaestroYakalamasi, Maestro'nun kendi ekran goruntusunden ONCE cagrilir:
// MaestroYakalamasindaGizli pencereleri WDA_EXCLUDEFROMCAPTURE yapar (DWM bir
// sonraki birlestirmede onlarsiz yakalar; DwmFlush ile beklenir) ve geri
// alma islevini doner (yakalamadan sonra cagrilir: WDA_NONE). Hata pencereyi
// ya da yakalamayi engellemez (Windows 10 2004 oncesinde EXCLUDE, WDA_MONITOR
// gibi davranir: pencere siyah kutu olarak cikar; bu yuzden yalniz bu
// pencereler icin ve yalniz yakalama suresince). Donen sayi gizlenen pencere.
func MaestroYakalamasi() (geriAl func(), gizlenen int) {
	yakalamaMu.Lock()
	var l []*Pencere
	pencereler.Range(func(_, v any) bool {
		if p := v.(*Pencere); p.ayar.MaestroYakalamasindaGizli && !p.kapaniyor.Load() {
			l = append(l, p)
		}
		return true
	})
	var gizli []*Pencere
	for _, p := range l {
		if p.isle(func() error { return p.yakalamaDisi(true) }) == nil {
			gizli = append(gizli, p)
		}
	}
	if len(gizli) > 0 {
		procDwmFlush.Call()
		procDwmFlush.Call()
	}
	return func() {
		for _, p := range gizli {
			_ = p.isle(func() error { return p.yakalamaDisi(false) })
		}
		yakalamaMu.Unlock()
	}, len(gizli)
}

// yakalamaDisi (UI is parcacigi): pencerenin goruntu yakinligi.
func (p *Pencere) yakalamaDisi(disi bool) error {
	if p.hwnd == 0 || p.yikildi {
		return ErrKapali
	}
	v := uintptr(wdaNone)
	if disi {
		v = wdaExcludeFromCapture
	}
	if r, _, err := procSetWindowDisplayAffinity.Call(p.hwnd, v); r == 0 {
		return err
	}
	return nil
}

// YakalamaYakinligi (tani ve sinama), pencerenin su anki goruntu yakinligidir
// (0: yok, 0x11: yakalamanin disinda).
func (p *Pencere) YakalamaYakinligi() (uint32, error) {
	var v uint32
	h := p.hwndDis.Load()
	if r, _, err := procGetWindowDisplayAffinity.Call(h, uintptr(unsafe.Pointer(&v))); r == 0 {
		return 0, err
	}
	return v, nil
}
