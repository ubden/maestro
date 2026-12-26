//go:build windows

package tepsi

import (
	"os"
	"path/filepath"
	"runtime"
	"testing"
	"time"
	"unsafe"
)

// TestGercekPencere: gercek menu ve ayrinti penceresi (DWM koseleri,
// golge, DPI, klavye, Esc). Ekranda kisa sure pencere acar; yalniz
// MAESTRO_TEPSI_GERCEK=1 iken calisir (CI'da atlanir). Pencereler ekrandan
// yakalanir ve MAESTRO_TEPSI_ONIZLEME klasorune yazilir.
func TestGercekPencere(t *testing.T) {
	if os.Getenv("MAESTRO_TEPSI_GERCEK") != "1" {
		t.Skip("MAESTRO_TEPSI_GERCEK=1 degil")
	}
	runtime.LockOSThread()
	defer runtime.UnlockOSThread()
	pThreadDpi.Call(dpiMonitorV2)
	// imlec: birincil monitorun calisma alaninin sag altina (tepsinin yeri)
	mon, cal, olcek := monitorOlcusu(0, 0)
	ix, iy := cal.Sag-px(60, olcek), mon.Alt-px(20, olcek)
	imlecAl = func() (int, int) { return ix, iy }
	defer func() { imlecAl = imlec }()
	a := yeniArayuz()
	defer a.kapat()
	o := ornekOzet(time.Now())
	a.guncelle(menuKur(o), ayrintiKur(o), durdurKur(o))
	bekle := func() { time.Sleep(400 * time.Millisecond) }
	yakala := func(ad string, h uintptr) {
		var r gdiRect
		if ok, _, _ := pGetWinRect.Call(h, uintptr(unsafe.Pointer(&r))); ok == 0 {
			t.Fatalf("%s: pencere yok", ad)
		}
		pay := px(14, olcek)
		g, y := int(r.Sag-r.Sol)+2*pay, int(r.Alt-r.Ust)+2*pay
		d, err := yeniDibTuval(g, y)
		if err != nil {
			t.Fatal(err)
		}
		defer d.birak()
		ekran, _, _ := pGetDC.Call(0)
		pBitBlt.Call(d.dc, 0, 0, uintptr(g), uintptr(y), ekran, uintptr(int(r.Sol)-pay), uintptr(int(r.Ust)-pay), srcCopy)
		pReleaseDC.Call(0, ekran)
		pGdiFlush.Call()
		t.Logf("%s: %dx%d px @ (%d,%d), olcek %.2f", ad, r.Sag-r.Sol, r.Alt-r.Ust, r.Sol, r.Ust, olcek)
		if r.Alt > int32(cal.Alt) || r.Sag > int32(cal.Sag) || r.Sol < int32(cal.Sol) || r.Ust < int32(cal.Ust) {
			t.Errorf("%s calisma alaninin disinda: %+v / %+v", ad, r, cal)
		}
		if k := onizlemeOrtami(); k != "" {
			pngYaz(t, filepath.Join(k, "gercek-"+ad+".png"), cizPNG(d.tuval))
		}
	}
	// menu ac
	a.tepsiTiklandi()
	bekle()
	m := a.menu
	if m == nil || m.hwnd == 0 {
		t.Fatal("menu acilmadi")
	}
	t.Logf("kendi kenarimiz (DWM yuvarlatmadi): %v", m.kendiKenar)
	fg, _, _ := pGetFore.Call()
	t.Logf("menu on planda: %v (degilse disari tiklamada saat yedegiyle kapanir)", fg == m.hwnd)
	yakala("menu", m.hwnd)
	// klavye: asagi ok -> ilk etkin secenek vurgulu
	pPostMessage.Call(m.hwnd, wmKeyDown, vkDown, 0)
	bekle()
	if m.vurgu != sonrakiEtkin(m.model, -1, 1) {
		t.Errorf("asagi ok ilk etkin secenegi secmeli: %d", m.vurgu)
	}
	yakala("menu-klavye", m.hwnd)
	// End -> son secenek (Durdur…), yukari -> Ayrıntı…, Enter -> ayrinti penceresi
	pPostMessage.Call(m.hwnd, wmKeyDown, vkEnd, 0)
	pPostMessage.Call(m.hwnd, wmKeyDown, vkUp, 0)
	pPostMessage.Call(m.hwnd, wmKeyDown, vkReturn, 0)
	bekle()
	if a.menu != nil {
		t.Error("secimden sonra menu kapanmali")
	}
	if a.ayrinti == nil {
		t.Fatal("ayrinti penceresi acilmadi")
	}
	yakala("ayrinti", a.ayrinti.hwnd)
	// Esc kapatir
	pPostMessage.Call(a.ayrinti.hwnd, wmKeyDown, vkEscape, 0)
	bekle()
	if a.ayrinti != nil {
		t.Error("Esc ayrinti penceresini kapatmali")
	}
	// menu yeniden; Esc ile kapanir; tepsiye ikinci tiklama (acikken) kapatir
	a.tepsiTiklandi()
	bekle()
	if a.menu == nil {
		t.Fatal("menu ikinci kez acilmadi")
	}
	a.tepsiTiklandi()
	bekle()
	if a.menu != nil {
		t.Error("acik menuye tepsi tiklamasi menuyu kapatmali")
	}
	select {
	case e := <-a.eylemler:
		t.Errorf("beklenmeyen masa eylemi: %d", e)
	default:
	}
	_ = mon
}
