//go:build windows

package main

// masa-dene gelistirme komutunun Win32 yardimcilari: pencere sorgulari,
// ekran yakalama (yalniz bellekte, piksel karsilastirmasi icin; diske
// yazilmaz), surec agaci CPU/bellek olcumu, tiklama benzetimi.

import (
	"fmt"
	"math"
	"runtime"
	"time"
	"unsafe"

	"golang.org/x/sys/windows"
	"golang.org/x/sys/windows/registry"

	"github.com/ubden/maestro/ajan/fare"
	"github.com/ubden/maestro/ajan/masa"
)

var (
	mdUser32   = windows.NewLazySystemDLL("user32.dll")
	mdGdi32    = windows.NewLazySystemDLL("gdi32.dll")
	mdDwmapi   = windows.NewLazySystemDLL("dwmapi.dll")
	mdShcore   = windows.NewLazySystemDLL("shcore.dll")
	mdKernel32 = windows.NewLazySystemDLL("kernel32.dll")

	pGetWindowLongPtrW    = mdUser32.NewProc("GetWindowLongPtrW")
	pWindowFromPoint      = mdUser32.NewProc("WindowFromPoint")
	pGetAncestor          = mdUser32.NewProc("GetAncestor")
	pGetWindowRect        = mdUser32.NewProc("GetWindowRect")
	pGetClientRect        = mdUser32.NewProc("GetClientRect")
	pClientToScreen       = mdUser32.NewProc("ClientToScreen")
	pGetDpiForWindow      = mdUser32.NewProc("GetDpiForWindow")
	pMonitorFromWindow    = mdUser32.NewProc("MonitorFromWindow")
	pGetMonitorInfoW      = mdUser32.NewProc("GetMonitorInfoW")
	pGetDC                = mdUser32.NewProc("GetDC")
	pReleaseDC            = mdUser32.NewProc("ReleaseDC")
	pSetCursorPos         = mdUser32.NewProc("SetCursorPos")
	pGetCursorPos         = mdUser32.NewProc("GetCursorPos")
	pSendInput            = mdUser32.NewProc("SendInput")
	pGetWindowTextW       = mdUser32.NewProc("GetWindowTextW")
	pIsWindowVisible      = mdUser32.NewProc("IsWindowVisible")
	pGetForegroundWindow  = mdUser32.NewProc("GetForegroundWindow")
	pGetWindowThreadPID   = mdUser32.NewProc("GetWindowThreadProcessId")
	pBitBlt               = mdGdi32.NewProc("BitBlt")
	pCreateCompatibleDC   = mdGdi32.NewProc("CreateCompatibleDC")
	pCreateDIBSection     = mdGdi32.NewProc("CreateDIBSection")
	pSelectObject         = mdGdi32.NewProc("SelectObject")
	pDeleteDC             = mdGdi32.NewProc("DeleteDC")
	pDeleteObject         = mdGdi32.NewProc("DeleteObject")
	pDwmGetWindowAttr     = mdDwmapi.NewProc("DwmGetWindowAttribute")
	pGetProcessDpiAware   = mdShcore.NewProc("GetProcessDpiAwareness")
	pK32GetProcessMemInfo = mdKernel32.NewProc("K32GetProcessMemoryInfo")
	pQueryProcessCycle    = mdKernel32.NewProc("QueryProcessCycleTime")
)

type w32rect struct{ Sol, Ust, Sag, Alt int32 }

func (r w32rect) String() string {
	return fmt.Sprintf("(%d,%d %dx%d)", r.Sol, r.Ust, r.Sag-r.Sol, r.Alt-r.Ust)
}

// pencereBilgisi, ust katman penceresinin Win32 gorunumudur.
type pencereBilgisi struct {
	ExStil      uintptr
	Gorunur     bool
	Dikdortgen  w32rect
	Istemci     w32rect
	DWMCerceve  w32rect
	Gizlenmis   uint32 // DWMWA_CLOAKED
	DPI         uint32
	Monitor     w32rect
	CalismaAlan w32rect
}

func pencereSorgula(h uintptr) pencereBilgisi {
	var b pencereBilgisi
	b.ExStil, _, _ = pGetWindowLongPtrW.Call(h, uintptr(0xFFFFFFFFFFFFFFEC)) // GWL_EXSTYLE (-20)
	v, _, _ := pIsWindowVisible.Call(h)
	b.Gorunur = v != 0
	pGetWindowRect.Call(h, uintptr(unsafe.Pointer(&b.Dikdortgen)))
	pGetClientRect.Call(h, uintptr(unsafe.Pointer(&b.Istemci)))
	pDwmGetWindowAttr.Call(h, 9, uintptr(unsafe.Pointer(&b.DWMCerceve)), unsafe.Sizeof(b.DWMCerceve)) // DWMWA_EXTENDED_FRAME_BOUNDS
	pDwmGetWindowAttr.Call(h, 14, uintptr(unsafe.Pointer(&b.Gizlenmis)), 4)                           // DWMWA_CLOAKED
	d, _, _ := pGetDpiForWindow.Call(h)
	b.DPI = uint32(d)
	mon, _, _ := pMonitorFromWindow.Call(h, 2) // MONITOR_DEFAULTTONEAREST
	mi := struct {
		Boyut   uint32
		Monitor w32rect
		Calisma w32rect
		Bayrak  uint32
	}{Boyut: 40}
	pGetMonitorInfoW.Call(mon, uintptr(unsafe.Pointer(&mi)))
	b.Monitor, b.CalismaAlan = mi.Monitor, mi.Calisma
	return b
}

func onPlanPenceresi() uintptr {
	h, _, _ := pGetForegroundWindow.Call()
	return h
}

func pencereAdi(h uintptr) string {
	if h == 0 {
		return "(yok)"
	}
	buf := make([]uint16, 256)
	pGetWindowTextW.Call(h, uintptr(unsafe.Pointer(&buf[0])), uintptr(len(buf)))
	var pid uint32
	pGetWindowThreadPID.Call(h, uintptr(unsafe.Pointer(&pid)))
	return fmt.Sprintf("0x%X %q (PID %d %s)", h, windows.UTF16ToString(buf), pid, surecAdi(pid))
}

func surecAdi(pid uint32) string {
	h, err := windows.OpenProcess(windows.PROCESS_QUERY_LIMITED_INFORMATION, false, pid)
	if err != nil {
		return "?"
	}
	defer windows.CloseHandle(h)
	buf := make([]uint16, windows.MAX_PATH)
	n := uint32(len(buf))
	if err := windows.QueryFullProcessImageName(h, 0, &buf[0], &n); err != nil {
		return "?"
	}
	yol := windows.UTF16ToString(buf[:n])
	for i := len(yol) - 1; i >= 0; i-- {
		if yol[i] == '\\' {
			return yol[i+1:]
		}
	}
	return yol
}

// noktadakiKok, ekranin o noktasinda fareyi alacak ust duzey penceredir.
func noktadakiKok(x, y int) uintptr {
	h, _, _ := pWindowFromPoint.Call(uintptr(uint32(int32(x))) | uintptr(uint32(int32(y)))<<32)
	if h == 0 {
		return 0
	}
	k, _, _ := pGetAncestor.Call(h, 2) // GA_ROOT
	return k
}

// surecDPI, surecin DPI farkindaligidir (0 farkinda degil, 1 sistem, 2 monitor basina).
func surecDPI(pid uint32) string {
	h, err := windows.OpenProcess(windows.PROCESS_QUERY_LIMITED_INFORMATION, false, pid)
	if err != nil {
		return "?"
	}
	defer windows.CloseHandle(h)
	var v int32 = -1
	if r, _, _ := pGetProcessDpiAware.Call(uintptr(h), uintptr(unsafe.Pointer(&v))); r != 0 {
		return fmt.Sprintf("hata 0x%X", r)
	}
	switch v {
	case 0:
		return "farkında değil"
	case 1:
		return "sistem"
	case 2:
		return "monitör başına"
	}
	return fmt.Sprint(v)
}

// goruntu, BGRA (ust-alt) ekran parcasidir; yalniz bellekte tutulur.
type goruntu struct {
	g, y int
	pix  []byte
}

func ekranYakala(d masa.Dikdortgen) (*goruntu, error) {
	g, y := d.Genislik(), d.Yukseklik()
	if g <= 0 || y <= 0 {
		return nil, fmt.Errorf("geçersiz bölge %v", d)
	}
	ekran, _, _ := pGetDC.Call(0)
	if ekran == 0 {
		return nil, fmt.Errorf("ekran DC alınamadı")
	}
	defer pReleaseDC.Call(0, ekran)
	mdc, _, _ := pCreateCompatibleDC.Call(ekran)
	defer pDeleteDC.Call(mdc)
	bi := struct {
		Boyut                     uint32
		Genislik, Yukseklik       int32
		Duzlem, Bit               uint16
		Sikistirma, GoruntuBoyutu uint32
		XPM, YPM                  int32
		Renk, Onemli              uint32
	}{Boyut: 40, Genislik: int32(g), Yukseklik: -int32(y), Duzlem: 1, Bit: 32}
	var bitler unsafe.Pointer
	bmp, _, _ := pCreateDIBSection.Call(ekran, uintptr(unsafe.Pointer(&bi)), 0, uintptr(unsafe.Pointer(&bitler)), 0, 0)
	if bmp == 0 || bitler == nil {
		return nil, fmt.Errorf("DIB oluşturulamadı")
	}
	defer pDeleteObject.Call(bmp)
	eski, _, _ := pSelectObject.Call(mdc, bmp)
	defer pSelectObject.Call(mdc, eski)
	const srccopyCaptureblt = 0x00CC0020 | 0x40000000
	if r, _, err := pBitBlt.Call(mdc, 0, 0, uintptr(g), uintptr(y), ekran, uintptr(d.Sol), uintptr(d.Ust), srccopyCaptureblt); r == 0 {
		return nil, fmt.Errorf("BitBlt: %v", err)
	}
	out := &goruntu{g: g, y: y, pix: make([]byte, g*y*4)}
	copy(out.pix, unsafe.Slice((*byte)(bitler), g*y*4))
	return out, nil
}

// pikselBolge, pencere icinde fiziksel piksel dikdortgenidir.
type pikselBolge struct{ x0, y0, x1, y1 int }

func (b pikselBolge) String() string { return fmt.Sprintf("[%d,%d-%d,%d]", b.x0, b.y0, b.x1, b.y1) }

// cssBolge, sayfanin CSS piksel dikdortgenini (kenar payi kirpilmis)
// fiziksel piksele cevirir.
func cssBolge(x, y, w, h, dpr float64, pay int, g, yk int) pikselBolge {
	b := pikselBolge{int(math.Ceil(x*dpr)) + pay, int(math.Ceil(y*dpr)) + pay, int(math.Floor((x+w)*dpr)) - pay, int(math.Floor((y+h)*dpr)) - pay}
	b.x0, b.y0 = max(b.x0, 0), max(b.y0, 0)
	b.x1, b.y1 = min(b.x1, g), min(b.y1, yk)
	return b
}

func (g *goruntu) rgb(x, y int) (float64, float64, float64) {
	i := (y*g.g + x) * 4
	return float64(g.pix[i+2]), float64(g.pix[i+1]), float64(g.pix[i])
}

// bolgeFarki, iki goruntunun bolgedeki ortalama mutlak farki ve 8'den buyuk
// farkli piksel oranidir.
func bolgeFarki(a, b *goruntu, r pikselBolge) (ort, oran float64) {
	var top float64
	n, farkli := 0, 0
	for y := r.y0; y < r.y1; y++ {
		for x := r.x0; x < r.x1; x++ {
			r1, g1, b1 := a.rgb(x, y)
			r2, g2, b2 := b.rgb(x, y)
			d := math.Max(math.Abs(r1-r2), math.Max(math.Abs(g1-g2), math.Abs(b1-b2)))
			top += (math.Abs(r1-r2) + math.Abs(g1-g2) + math.Abs(b1-b2)) / 3
			if d > 8 {
				farkli++
			}
			n++
		}
	}
	if n == 0 {
		return math.NaN(), math.NaN()
	}
	return top / float64(n), float64(farkli) / float64(n)
}

func bolgeOrtalama(a *goruntu, r pikselBolge) [3]float64 {
	var s [3]float64
	n := 0
	for y := r.y0; y < r.y1; y++ {
		for x := r.x0; x < r.x1; x++ {
			rr, gg, bb := a.rgb(x, y)
			s[0] += rr
			s[1] += gg
			s[2] += bb
			n++
		}
	}
	if n > 0 {
		for i := range s {
			s[i] /= float64(n)
		}
	}
	return s
}

// alfaTahmini, olculen = a*renk + (1-a)*taban modeline en kucuk kareler
// uyumudur; taban renge cok yakinsa NaN doner.
func alfaTahmini(olc, taban *goruntu, r pikselBolge, renk [3]float64) float64 {
	var pay, payda float64
	for y := r.y0; y < r.y1; y++ {
		for x := r.x0; x < r.x1; x++ {
			m := [3]float64{}
			b := [3]float64{}
			m[0], m[1], m[2] = olc.rgb(x, y)
			b[0], b[1], b[2] = taban.rgb(x, y)
			for k := 0; k < 3; k++ {
				pay += (m[k] - b[k]) * (renk[k] - b[k])
				payda += (renk[k] - b[k]) * (renk[k] - b[k])
			}
		}
	}
	if payda < 1 {
		return math.NaN()
	}
	return pay / payda
}

// agacOlcumu, bir surec agacinin toplam CPU zamani ve bellegidir.
type agacOlcumu struct {
	zaman   time.Time
	cpu     map[uint32]time.Duration
	dongu   map[uint32]uint64 // QueryProcessCycleTime (TSC dongusu; kesin)
	ozel    uint64            // ozel bayt (PrivateUsage) toplami
	calisma uint64            // calisma kumesi toplami (paylasilan sayfalar birden cok sayilir)
	adlar   map[uint32]string
}

// surecAgaci, kokten baslayarak alt surecleri (WebView2 tarayici, GPU,
// icerik surecleri) bulur.
func surecAgaci(kok uint32) map[uint32]string {
	sonuc := map[uint32]string{kok: surecAdi(kok)}
	snap, err := windows.CreateToolhelp32Snapshot(windows.TH32CS_SNAPPROCESS, 0)
	if err != nil {
		return sonuc
	}
	defer windows.CloseHandle(snap)
	ebeveyn := map[uint32]uint32{}
	adlar := map[uint32]string{}
	var e windows.ProcessEntry32
	e.Size = uint32(unsafe.Sizeof(e))
	for err := windows.Process32First(snap, &e); err == nil; err = windows.Process32Next(snap, &e) {
		ebeveyn[e.ProcessID] = e.ParentProcessID
		adlar[e.ProcessID] = windows.UTF16ToString(e.ExeFile[:])
	}
	for degisti := true; degisti; {
		degisti = false
		for pid, ana := range ebeveyn {
			if _, var_ := sonuc[pid]; !var_ {
				if _, anaVar := sonuc[ana]; anaVar && pid != ana {
					sonuc[pid] = adlar[pid]
					degisti = true
				}
			}
		}
	}
	return sonuc
}

func agacOlc(kok uint32) agacOlcumu {
	o := agacOlcumu{zaman: time.Now(), cpu: map[uint32]time.Duration{}, dongu: map[uint32]uint64{}, adlar: surecAgaci(kok)}
	for pid := range o.adlar {
		h, err := windows.OpenProcess(windows.PROCESS_QUERY_LIMITED_INFORMATION, false, pid)
		if err != nil {
			continue
		}
		var c, x, k, u windows.Filetime
		if windows.GetProcessTimes(h, &c, &x, &k, &u) == nil {
			o.cpu[pid] = time.Duration((int64(k.HighDateTime)<<32|int64(k.LowDateTime))+(int64(u.HighDateTime)<<32|int64(u.LowDateTime))) * 100
		}
		var c64 uint64
		if r, _, _ := pQueryProcessCycle.Call(uintptr(h), uintptr(unsafe.Pointer(&c64))); r != 0 {
			o.dongu[pid] = c64
		}
		var pmc struct {
			Boyut                      uint32
			SayfaHatasi                uint32
			TepeCalisma, Calisma       uintptr
			TepeSayfali, Sayfali       uintptr
			TepeSayfasiz, Sayfasiz     uintptr
			SayfaDosyasi, TepeSayfaDos uintptr
			Ozel                       uintptr
		}
		pmc.Boyut = uint32(unsafe.Sizeof(pmc))
		if r, _, _ := pK32GetProcessMemInfo.Call(uintptr(h), uintptr(unsafe.Pointer(&pmc)), uintptr(pmc.Boyut)); r != 0 {
			o.ozel += uint64(pmc.Ozel)
			o.calisma += uint64(pmc.Calisma)
		}
		windows.CloseHandle(h)
	}
	return o
}

// cpuYuzdesi, iki olcum arasindaki toplam CPU'nun bir cekirdege orani (%).
func cpuYuzdesi(a, b agacOlcumu) float64 {
	var top time.Duration
	for pid, t := range b.cpu {
		top += t - a.cpu[pid]
	}
	sure := b.zaman.Sub(a.zaman)
	if sure <= 0 {
		return math.NaN()
	}
	return 100 * float64(top) / float64(sure)
}

func mib(b uint64) float64 { return float64(b) / (1 << 20) }

// surecBitmesiniBekle, surecin cikmasini en cok sure kadar bekler.
func surecBitmesiniBekle(pid uint32, sure time.Duration) bool {
	h, err := windows.OpenProcess(windows.SYNCHRONIZE, false, pid)
	if err != nil {
		return true // zaten yok
	}
	defer windows.CloseHandle(h)
	s, _ := windows.WaitForSingleObject(h, uint32(sure/time.Millisecond))
	return s == windows.WAIT_OBJECT_0
}

// zemin, saydamlik olcumu icin ust pencerenin altina konan, bilinen tek
// renkli (GDI ile boyanan) bir penceredir: olcum masaustunun icerigine
// bagli kalmasin diye.
var (
	pRegisterClassExW = mdUser32.NewProc("RegisterClassExW")
	pCreateWindowExW  = mdUser32.NewProc("CreateWindowExW")
	pDefWindowProcW   = mdUser32.NewProc("DefWindowProcW")
	pDestroyWindow    = mdUser32.NewProc("DestroyWindow")
	pSetWindowPos     = mdUser32.NewProc("SetWindowPos")
	pGetMessageW      = mdUser32.NewProc("GetMessageW")
	pDispatchMessageW = mdUser32.NewProc("DispatchMessageW")
	pPostMessageW     = mdUser32.NewProc("PostMessageW")
	pPostQuitMessage  = mdUser32.NewProc("PostQuitMessage")
	pBeginPaint       = mdUser32.NewProc("BeginPaint")
	pEndPaint         = mdUser32.NewProc("EndPaint")
	pFillRect         = mdUser32.NewProc("FillRect")
	pCreateSolidBrush = mdGdi32.NewProc("CreateSolidBrush")

	zeminFirca  uintptr
	zeminCagri  = windows.NewCallback(zeminWndProc)
	zeminSinifi = windows.StringToUTF16Ptr("MaestroMasaDeneZemin")
)

func zeminWndProc(h, m, w, l uintptr) uintptr {
	switch m {
	case 0x000F: // WM_PAINT
		var ps struct {
			Hdc   uintptr
			Erase int32
			Paint w32rect
			Diger [40]byte
		}
		hdc, _, _ := pBeginPaint.Call(h, uintptr(unsafe.Pointer(&ps)))
		pFillRect.Call(hdc, uintptr(unsafe.Pointer(&ps.Paint)), zeminFirca)
		pEndPaint.Call(h, uintptr(unsafe.Pointer(&ps)))
		return 0
	case 0x0014: // WM_ERASEBKGND
		return 1
	case 0x0021: // WM_MOUSEACTIVATE
		return 3
	case 0x0002: // WM_DESTROY
		pPostQuitMessage.Call(0)
		return 0
	}
	r, _, _ := pDefWindowProcW.Call(h, m, w, l)
	return r
}

// zeminAc, d dikdortgeninde renk (R,G,B) boyali, en ustte, odak almayan bir
// pencere acar; kapat cagrilinca yok eder.
func zeminAc(d masa.Dikdortgen, r, g, b uint8) (kapat func(), err error) {
	hazir := make(chan error, 1)
	var hwnd uintptr
	go func() {
		runtime.LockOSThread()
		zeminFirca, _, _ = pCreateSolidBrush.Call(uintptr(r) | uintptr(g)<<8 | uintptr(b)<<16)
		wc := struct {
			Boyut, Stil         uint32
			WndProc             uintptr
			SinifEk, PencereEk  int32
			Ornek, Simge, Imlec uintptr
			ArkaPlan            uintptr
			Menu, Sinif         *uint16
			KucukSimge          uintptr
		}{WndProc: zeminCagri, Sinif: zeminSinifi}
		wc.Boyut = uint32(unsafe.Sizeof(wc))
		pRegisterClassExW.Call(uintptr(unsafe.Pointer(&wc)))
		const ex = 0x80 | 0x8 | 0x08000000 // TOOLWINDOW | TOPMOST | NOACTIVATE
		h, _, e := pCreateWindowExW.Call(ex, uintptr(unsafe.Pointer(zeminSinifi)), 0, 0x80000000,
			uintptr(d.Sol), uintptr(d.Ust), uintptr(d.Genislik()), uintptr(d.Yukseklik()), 0, 0, 0, 0)
		if h == 0 {
			hazir <- fmt.Errorf("zemin penceresi: %v", e)
			return
		}
		hwnd = h
		pSetWindowPos.Call(h, ^uintptr(0), 0, 0, 0, 0, 0x1|0x2|0x10|0x40) // HWND_TOPMOST, NOSIZE|NOMOVE|NOACTIVATE|SHOWWINDOW
		hazir <- nil
		var m [48]byte
		for {
			r, _, _ := pGetMessageW.Call(uintptr(unsafe.Pointer(&m[0])), 0, 0, 0)
			if int32(r) <= 0 {
				return
			}
			pDispatchMessageW.Call(uintptr(unsafe.Pointer(&m[0])))
		}
	}()
	if err := <-hazir; err != nil {
		return nil, err
	}
	return func() {
		pPostMessageW.Call(hwnd, 0x0010, 0, 0) // WM_CLOSE → DefWindowProc → DestroyWindow
	}, nil
}

// tikla, imleci noktaya goturur, sol tiklar ve imleci eski yerine koyar.
func tikla(x, y int) error {
	var eski struct{ X, Y int32 }
	pGetCursorPos.Call(uintptr(unsafe.Pointer(&eski)))
	if r, _, err := pSetCursorPos.Call(uintptr(x), uintptr(y)); r == 0 {
		return err
	}
	type fareGirdisi struct {
		Tur     uint32
		_       uint32
		DX, DY  int32
		Veri    uint32
		Bayrak  uint32
		Zaman   uint32
		_       uint32
		EkBilgi uintptr
	}
	// INPUT_MOUSE, LEFTDOWN, LEFTUP. Masa kalkani imzasiz yapay tiklamayi yutar; deneme el kontrolunun imzasini tasir.
	girdi := [2]fareGirdisi{{Tur: 0, Bayrak: 0x0002, EkBilgi: fare.ImzaEl}, {Tur: 0, Bayrak: 0x0004, EkBilgi: fare.ImzaEl}}
	n, _, err := pSendInput.Call(2, uintptr(unsafe.Pointer(&girdi[0])), unsafe.Sizeof(girdi[0]))
	time.Sleep(50 * time.Millisecond)
	pSetCursorPos.Call(uintptr(eski.X), uintptr(eski.Y))
	if n != 2 {
		return fmt.Errorf("SendInput %d/2: %v", n, err)
	}
	return nil
}

// tscMHz, islemcinin anma frekansidir (QueryProcessCycleTime TSC sayar;
// degismez TSC'li islemcilerde anma frekansinda ilerler).
var tscMHz = func() float64 {
	k, err := registry.OpenKey(registry.LOCAL_MACHINE, `HARDWARE\DESCRIPTION\System\CentralProcessor\0`, registry.QUERY_VALUE)
	if err != nil {
		return 0
	}
	defer k.Close()
	v, _, err := k.GetIntegerValue("~MHz")
	if err != nil {
		return 0
	}
	return float64(v)
}()

// donguYuzdesi, iki olcum arasindaki TSC dongusunun bir cekirdege orani
// (%). GetProcessTimes saat kesmesi (15.6 ms) ornekleriyle sayar ve kisa
// sik uyanan is parcaciklarinda cok yanlis olabilir; bu deger kesindir.
func donguYuzdesi(a, b agacOlcumu) float64 {
	if tscMHz <= 0 {
		return math.NaN()
	}
	var top uint64
	for pid, c := range b.dongu {
		top += c - a.dongu[pid]
	}
	sure := b.zaman.Sub(a.zaman).Seconds()
	return 100 * float64(top) / (tscMHz * 1e6 * sure)
}
