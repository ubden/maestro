//go:build windows

package tepsi

import (
	"runtime"
	"sync"
	"sync/atomic"
	"time"
	"unsafe"

	"golang.org/x/sys/windows"
)

// Tepsi arayuzu: menu, ayrinti ve durdurma pencereleri kendi
// is parcaciginda (UI) yasar, kendi ileti dongusuyle. Tepsi simgesine (sol
// ya da sag) tiklaninca fyne.io/systray'in yerel menusu yerine bu menu
// acilir (systray.SetOnTapped/SetOnSecondaryTapped). Menu: imlecin
// monitorunde, o monitorun DPI'siyle, gorev cubugunun kenarina gore
// (konum.go); odagini kaybedince, Esc ile ya da secimden sonra kapanir;
// ok tuslari, Home/End, Enter/bosluk. Windows 11'de koseler DWM ile
// yuvarlatilir ve kenar rengi verilir; Windows 10'da kendi kenarimizi
// cizeriz. Maestro'nun fare/klavye gorevinin enjekte ettigi girdi (imza
// "MAES", ajan/masa kalkan ile ayni) bu yuzeylerde yok sayilir: Maestro
// tepsiden dinlemeyi surduremez, pencere acamaz.

// Pencere iletileri ve sabitler.
const (
	wmDestroy       = 0x0002
	wmActivate      = 0x0006
	wmPaint         = 0x000F
	wmClose         = 0x0010
	wmEraseBkgnd    = 0x0014
	wmNcHitTest     = 0x0084
	wmKeyDown       = 0x0100
	wmTimer         = 0x0113
	wmMouseMove     = 0x0200
	wmLButtonDown   = 0x0201
	wmLButtonUp     = 0x0202
	wmRButtonDown   = 0x0204
	wmRButtonUp     = 0x0205
	wmMouseLeave    = 0x02A3
	wmDpiChanged    = 0x02E0
	wmExitSizeMove  = 0x0232
	wmApp           = 0x8000
	wmTepsiAc       = wmApp + 1
	wmTepsiYenile   = wmApp + 2
	wmTepsiCik      = wmApp + 9
	htClient        = 1
	htCaption       = 2
	csDropShadow    = 0x00020000
	wsPopup         = 0x80000000
	wsExTopmost     = 0x00000008
	wsExToolWindow  = 0x00000080
	swpNoActivate   = 0x0010
	swpShowWindow   = 0x0040
	swpNoZOrder     = 0x0004
	tmeLeave        = 0x00000002
	idcArrow        = 32512
	vkTab           = 0x09
	vkReturn        = 0x0D
	vkShift         = 0x10
	vkControl       = 0x11
	vkEscape        = 0x1B
	vkSpace         = 0x20
	vkEnd           = 0x23
	vkHome          = 0x24
	vkUp            = 0x26
	vkDown          = 0x28
	vkC             = 0x43
	vkLButton       = 0x01
	vkRButton       = 0x02
	vkMButton       = 0x04
	gmemMoveable    = 0x0002
	cfUnicodeText   = 13
	dwmwaKose       = 33 // DWMWA_WINDOW_CORNER_PREFERENCE
	dwmwaKenarRengi = 34 // DWMWA_BORDER_COLOR
	dwmwcpYuvarlak  = 2
	monitorYakin    = 2
	saatOdak        = 1
	saatKopyalandi  = 2
	// gorevImzasi, Maestro'nun fare/klavye gorevinin girdi imzasidir
	// ("MAES"; fare.Imza, klavye.Imza ile ayni).
	gorevImzasi uintptr = 0x4D414553
)

var (
	hwndTopmost   = ^uintptr(0) // HWND_TOPMOST (-1)
	hwndIleti     = ^uintptr(2) // HWND_MESSAGE (-3)
	dpiMonitorV2  = ^uintptr(3) // DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 (-4)
	aKernel32     = windows.NewLazySystemDLL("kernel32.dll")
	aShcore       = windows.NewLazySystemDLL("shcore.dll")
	aDwmapi       = windows.NewLazySystemDLL("dwmapi.dll")
	pRegisterCls  = gUser32.NewProc("RegisterClassExW")
	pCreateWin    = gUser32.NewProc("CreateWindowExW")
	pDestroyWin   = gUser32.NewProc("DestroyWindow")
	pDefWinProc   = gUser32.NewProc("DefWindowProcW")
	pSetWinPos    = gUser32.NewProc("SetWindowPos")
	pGetMessage   = gUser32.NewProc("GetMessageW")
	pTranslate    = gUser32.NewProc("TranslateMessage")
	pDispatch     = gUser32.NewProc("DispatchMessageW")
	pPostMessage  = gUser32.NewProc("PostMessageW")
	pPostQuit     = gUser32.NewProc("PostQuitMessage")
	pBeginPaint   = gUser32.NewProc("BeginPaint")
	pEndPaint     = gUser32.NewProc("EndPaint")
	pInvalidate   = gUser32.NewProc("InvalidateRect")
	pGetCursorPos = gUser32.NewProc("GetCursorPos")
	pMonFromRect  = gUser32.NewProc("MonitorFromRect")
	pGetMonInfo   = gUser32.NewProc("GetMonitorInfoW")
	pSetFore      = gUser32.NewProc("SetForegroundWindow")
	pGetFore      = gUser32.NewProc("GetForegroundWindow")
	pSetFocus     = gUser32.NewProc("SetFocus")
	pSetTimer     = gUser32.NewProc("SetTimer")
	pKillTimer    = gUser32.NewProc("KillTimer")
	pTrackMouse   = gUser32.NewProc("TrackMouseEvent")
	pExtraInfo    = gUser32.NewProc("GetMessageExtraInfo")
	pLoadCursor   = gUser32.NewProc("LoadCursorW")
	pGetWinRect   = gUser32.NewProc("GetWindowRect")
	pAsyncKey     = gUser32.NewProc("GetAsyncKeyState")
	pKeyState     = gUser32.NewProc("GetKeyState")
	pOpenClip     = gUser32.NewProc("OpenClipboard")
	pEmptyClip    = gUser32.NewProc("EmptyClipboard")
	pSetClip      = gUser32.NewProc("SetClipboardData")
	pCloseClip    = gUser32.NewProc("CloseClipboard")
	pThreadDpi    = gUser32.NewProc("SetThreadDpiAwarenessContext")
	pGetDC        = gUser32.NewProc("GetDC")
	pReleaseDC    = gUser32.NewProc("ReleaseDC")
	pModuleHandle = aKernel32.NewProc("GetModuleHandleW")
	pGlobalAlloc  = aKernel32.NewProc("GlobalAlloc")
	pGlobalLock   = aKernel32.NewProc("GlobalLock")
	pGlobalUnlock = aKernel32.NewProc("GlobalUnlock")
	pGlobalFree   = aKernel32.NewProc("GlobalFree")
	pMoveMemory   = aKernel32.NewProc("RtlMoveMemory")
	pMonitorDpi   = aShcore.NewProc("GetDpiForMonitor")
	pDwmSetAttr   = aDwmapi.NewProc("DwmSetWindowAttribute")
)

type pencereSinifi struct {
	Boyut, Stil               uint32
	Islev                     uintptr
	SinifEk, PencereEk        int32
	Ornek, Simge, Imlec, Arka uintptr
	MenuAdi, SinifAdi         *uint16
	KucukSimge                uintptr
}

type ileti struct {
	Hwnd  uintptr
	Ileti uint32
	W, L  uintptr
	Zaman uint32
	X, Y  int32
	Ozel  uint32
}

type boyaYapisi struct {
	Hdc       uintptr
	Sil       int32
	Alan      gdiRect
	Geri, Art int32
	Ayrilmis  [32]byte
}

type monitorBilgisi struct {
	Boyut            uint32
	Monitor, Calisma gdiRect
	Bayrak           uint32
}

type fareIzi struct {
	Boyut, Bayrak uint32
	Hwnd          uintptr
	Sure          uint32
}

func dikdortgenden(r gdiRect) dikdortgen {
	return dikdortgen{int(r.Sol), int(r.Ust), int(r.Sag), int(r.Alt)}
}

// yuzeyTuru, arayuzun pencere turudur.
type yuzeyTuru int

const (
	yuzeyMenu yuzeyTuru = iota
	yuzeyAyrinti
	yuzeyDurdur
)

// yuzey, menu ya da bilgi penceresidir (yalniz UI is parcacigi).
type yuzey struct {
	a          *arayuz
	tur        yuzeyTuru
	hwnd       uintptr
	olcek      float64
	g, y       int
	dib        *dibTuval
	yt         *yaziTipleri
	izleniyor  bool // TrackMouseEvent
	kendiKenar bool // DWM kenar cizemedi (Windows 10): kenari biz cizeriz
	tasindi    bool // kullanici surukledi (yenilemede yeri korunur)
	kapaniyor  bool
	// menu
	model         menuModeli
	kutular       []dikdortgen
	vurgu, basili int
	klavye        bool
	// ayrinti / durdur
	amodel ayrintiModeli
	yer    ayrintiYerlesimi
	durum  ayrintiDurumu
	basH   ayrintiHedefi
}

// arayuz, tepsinin menu ve pencereleridir.
type arayuz struct {
	mu       sync.Mutex
	menuM    menuModeli
	ayrM     ayrintiModeli
	durM     ayrintiModeli
	eylemler chan menuEylemi // UI -> tepsinin goroutine'i
	kontrol  atomic.Uintptr  // ileti penceresi (PostMessage hedefi)
	hazir    chan struct{}
	bitti    chan struct{}

	// yalniz UI is parcacigi
	yuzeyler   map[uintptr]*yuzey
	olusan     *yuzey
	menu       *yuzey
	ayrinti    *yuzey
	durdur     *yuzey
	sonKapanis time.Time
	imlecX     int
	imlecY     int
}

var (
	etkin       atomic.Pointer[arayuz]
	sinifOnce   sync.Once
	sinifAdi    = windows.StringToUTF16Ptr("MaestroTepsiYuzeyi")
	kontrolAdi  = windows.StringToUTF16Ptr("MaestroTepsiKontrol")
	islevCagri  uintptr // tepsiPencereIslevi (sinifKaydet kurar; baslatma dongusu olmasin)
	sinifHatasi bool
)

// yeniArayuz, UI is parcacigini baslatir.
func yeniArayuz() *arayuz {
	a := &arayuz{eylemler: make(chan menuEylemi, 8), hazir: make(chan struct{}), bitti: make(chan struct{}), yuzeyler: map[uintptr]*yuzey{}}
	etkin.Store(a)
	go a.dongu()
	select {
	case <-a.hazir:
	case <-time.After(5 * time.Second):
	}
	return a
}

// guncelle, modelleri degistirir; acik pencereler yeniden cizilir.
func (a *arayuz) guncelle(m menuModeli, ay, du ayrintiModeli) {
	a.mu.Lock()
	a.menuM, a.ayrM, a.durM = m, ay, du
	a.mu.Unlock()
	a.gonder(wmTepsiYenile)
}

// tepsiTiklandi, systray'in tiklama geri cagrisidir (systray is parcacigi).
func (a *arayuz) tepsiTiklandi() { a.gonder(wmTepsiAc) }

// kapat, pencereleri kapatir ve UI is parcacigini bitirir.
func (a *arayuz) kapat() {
	a.gonder(wmTepsiCik)
	select {
	case <-a.bitti:
	case <-time.After(3 * time.Second):
	}
}

func (a *arayuz) gonder(m uintptr) {
	if h := a.kontrol.Load(); h != 0 {
		pPostMessage.Call(h, m, 0, 0)
	}
}

func sinifKaydet() {
	sinifOnce.Do(func() {
		islevCagri = windows.NewCallback(tepsiPencereIslevi)
		ornek, _, _ := pModuleHandle.Call(0)
		imlec, _, _ := pLoadCursor.Call(0, idcArrow)
		for _, s := range []struct {
			ad   *uint16
			stil uint32
		}{{sinifAdi, csDropShadow}, {kontrolAdi, 0}} {
			wc := pencereSinifi{Stil: s.stil, Islev: islevCagri, Ornek: ornek, Imlec: imlec, SinifAdi: s.ad}
			wc.Boyut = uint32(unsafe.Sizeof(wc))
			if r, _, _ := pRegisterCls.Call(uintptr(unsafe.Pointer(&wc))); r == 0 {
				sinifHatasi = true
			}
		}
	})
}

func (a *arayuz) dongu() {
	runtime.LockOSThread()
	defer close(a.bitti)
	pThreadDpi.Call(dpiMonitorV2)
	sinifKaydet()
	ornek, _, _ := pModuleHandle.Call(0)
	h, _, _ := pCreateWin.Call(0, uintptr(unsafe.Pointer(kontrolAdi)), 0, 0, 0, 0, 0, 0, hwndIleti, 0, ornek, 0)
	a.kontrol.Store(h)
	close(a.hazir)
	if h == 0 {
		return
	}
	var m ileti
	for {
		r, _, _ := pGetMessage.Call(uintptr(unsafe.Pointer(&m)), 0, 0, 0)
		if int32(r) <= 0 {
			break
		}
		pTranslate.Call(uintptr(unsafe.Pointer(&m)))
		pDispatch.Call(uintptr(unsafe.Pointer(&m)))
	}
	a.kontrol.Store(0)
}

func tepsiPencereIslevi(h, m, w, l uintptr) uintptr {
	if a := etkin.Load(); a != nil {
		if h == a.kontrol.Load() {
			if r, ok := a.kontrolIletisi(uint32(m)); ok {
				return r
			}
		} else {
			y := a.yuzeyler[h]
			if y == nil && a.olusan != nil {
				y = a.olusan
				y.hwnd = h
				a.yuzeyler[h] = y
			}
			if y != nil {
				if r, ok := y.iletiIsle(uint32(m), w, l); ok {
					return r
				}
			}
		}
	}
	r, _, _ := pDefWinProc.Call(h, m, w, l)
	return r
}

func (a *arayuz) kontrolIletisi(m uint32) (uintptr, bool) {
	switch m {
	case wmTepsiAc:
		a.menuAcKapa()
		return 0, true
	case wmTepsiYenile:
		for _, y := range []*yuzey{a.menu, a.ayrinti, a.durdur} {
			if y != nil {
				y.yenile()
			}
		}
		return 0, true
	case wmTepsiCik:
		for _, y := range []*yuzey{a.menu, a.ayrinti, a.durdur} {
			if y != nil {
				y.kapat()
			}
		}
		pDestroyWin.Call(a.kontrol.Load())
		pPostQuit.Call(0)
		return 0, true
	}
	return 0, false
}

// monitorOlcusu, (x, y) noktasinin monitoru, calisma alani ve olcegidir.
func monitorOlcusu(x, y int) (monitor, calisma dikdortgen, olcek float64) {
	r := gdiRect{int32(x), int32(y), int32(x + 1), int32(y + 1)}
	mon, _, _ := pMonFromRect.Call(uintptr(unsafe.Pointer(&r)), monitorYakin)
	mi := monitorBilgisi{}
	mi.Boyut = uint32(unsafe.Sizeof(mi))
	monitor, calisma, olcek = dikdortgen{0, 0, 1920, 1080}, dikdortgen{0, 0, 1920, 1040}, 1
	if mon != 0 {
		if ok, _, _ := pGetMonInfo.Call(mon, uintptr(unsafe.Pointer(&mi))); ok != 0 {
			monitor, calisma = dikdortgenden(mi.Monitor), dikdortgenden(mi.Calisma)
		}
		var dx, dy uint32
		if pMonitorDpi.Find() == nil {
			if hr, _, _ := pMonitorDpi.Call(mon, 0, uintptr(unsafe.Pointer(&dx)), uintptr(unsafe.Pointer(&dy))); hr == 0 && dx > 0 {
				olcek = float64(dx) / 96
			}
		}
	}
	return monitor, calisma, olcek
}

// imlecAl, imlecin ekran konumudur (sinama yerini sabitleyebilir).
var imlecAl = imlec

func imlec() (int, int) {
	var p [2]int32
	pGetCursorPos.Call(uintptr(unsafe.Pointer(&p[0])))
	return int(p[0]), int(p[1])
}

// menuAcKapa, tepsi tiklamasinda menuyu acar; aciksa kapatir. Menu odak
// kaybiyla az once kapandiysa (tepsi simgesine tiklamak once menunun odagini
// alir) yeniden acilmaz.
func (a *arayuz) menuAcKapa() {
	if a.menu != nil {
		a.menu.kapat()
		return
	}
	if time.Since(a.sonKapanis) < 400*time.Millisecond {
		return
	}
	a.imlecX, a.imlecY = imlecAl()
	y := &yuzey{a: a, tur: yuzeyMenu, vurgu: -1, basili: -1}
	if y.olustur() {
		a.menu = y
	}
}

// pencereAc, ayrinti ya da durdurma penceresini acar (aciksa one getirir).
func (a *arayuz) pencereAc(tur yuzeyTuru) {
	var mevcut *yuzey
	if tur == yuzeyAyrinti {
		mevcut = a.ayrinti
	} else {
		mevcut = a.durdur
	}
	if mevcut != nil {
		mevcut.yenile()
		pSetFore.Call(mevcut.hwnd)
		return
	}
	y := &yuzey{a: a, tur: tur, durum: ayrintiDurumu{Kopyalandi: -1}}
	if y.olustur() {
		if tur == yuzeyAyrinti {
			a.ayrinti = y
		} else {
			a.durdur = y
		}
	}
}

// modelAl, yuzeyin guncel modelini alir ve yerlesimi hesaplar (boyut degisir).
func (y *yuzey) modelAl() {
	a := y.a
	a.mu.Lock()
	switch y.tur {
	case yuzeyMenu:
		y.model = a.menuM
	case yuzeyAyrinti:
		y.amodel = a.ayrM
	default:
		y.amodel = a.durM
	}
	a.mu.Unlock()
	if y.yt == nil {
		dc, _, _ := pGetDC.Call(0)
		y.yt = yaziTipleriKur(dc, y.olcek)
		pReleaseDC.Call(0, dc)
	}
	if y.tur == yuzeyMenu {
		// Uzun durum satirlari (mikrofon uyarisi) menunun genisligine sarilir;
		// sarilmis model hem cizimde hem isabet denetiminde kullanilir.
		dc, _, _ := pGetDC.Call(0)
		olc := y.yt.olcucu(dc)
		y.model = menuSar(y.model, px(menuGenislik, y.olcek)-px(46, y.olcek)-px(14, y.olcek), func(s string) int { return olc(s, yaziDeger) })
		pReleaseDC.Call(0, dc)
		y.kutular, y.g, y.y = menuYerlesimi(y.model, y.olcek)
		if y.vurgu >= len(y.model.Ogeler) || (y.vurgu >= 0 && !(y.model.Ogeler[y.vurgu].Tur == ogeEylem && y.model.Ogeler[y.vurgu].Etkin)) {
			y.vurgu = -1
		}
		return
	}
	dc, _, _ := pGetDC.Call(0)
	y.yer = ayrintiYerles(y.amodel, y.olcek, y.yt.olcucu(dc))
	pReleaseDC.Call(0, dc)
	y.g, y.y = y.yer.G, y.yer.Y
}

// yerHesapla, yuzeyin ekran yeridir (tepsi imlecine gore).
func (y *yuzey) yerHesapla() (int, int) {
	mon, cal, _ := monitorOlcusu(y.a.imlecX, y.a.imlecY)
	return acilirKonum(y.a.imlecX, y.a.imlecY, mon, cal, y.g, y.y, px(8, y.olcek))
}

func (y *yuzey) olustur() bool {
	sinifKaydet()
	if sinifHatasi {
		return false
	}
	if y.a.imlecX == 0 && y.a.imlecY == 0 {
		y.a.imlecX, y.a.imlecY = imlecAl()
	}
	_, _, y.olcek = monitorOlcusu(y.a.imlecX, y.a.imlecY)
	y.modelAl()
	x, yy := y.yerHesapla()
	ornek, _, _ := pModuleHandle.Call(0)
	baslik := windows.StringToUTF16Ptr("Maestro")
	y.a.olusan = y
	h, _, _ := pCreateWin.Call(wsExTopmost|wsExToolWindow, uintptr(unsafe.Pointer(sinifAdi)), uintptr(unsafe.Pointer(baslik)), wsPopup,
		uintptr(x), uintptr(yy), uintptr(y.g), uintptr(y.y), 0, 0, ornek, 0)
	y.a.olusan = nil
	if h == 0 {
		y.serbest()
		return false
	}
	y.hwnd = h
	y.a.yuzeyler[h] = y
	kose := uint32(dwmwcpYuvarlak)
	if r, _, _ := pDwmSetAttr.Call(h, dwmwaKose, uintptr(unsafe.Pointer(&kose)), 4); r != 0 {
		y.kendiKenar = true
	} else {
		renk := uint32(pCizgi2.R) | uint32(pCizgi2.G)<<8 | uint32(pCizgi2.B)<<16
		pDwmSetAttr.Call(h, dwmwaKenarRengi, uintptr(unsafe.Pointer(&renk)), 4)
	}
	y.ciz()
	pSetWinPos.Call(h, hwndTopmost, uintptr(x), uintptr(yy), uintptr(y.g), uintptr(y.y), swpShowWindow)
	pSetFore.Call(h)
	pSetFocus.Call(h)
	if y.tur == yuzeyMenu {
		pSetTimer.Call(h, saatOdak, 100, 0)
	}
	return true
}

// ciz, yuzeyi DIB'e cizer ve pencereyi gecersiz kilar.
func (y *yuzey) ciz() {
	if y.dib == nil || y.dib.G != y.g || y.dib.Y != y.y {
		if y.dib != nil {
			y.dib.birak()
		}
		d, err := yeniDibTuval(y.g, y.y)
		if err != nil {
			y.dib = nil
			return
		}
		y.dib = d
	}
	olc := y.yt.olcucu(y.dib.dc)
	var isler []yaziIsi
	if y.tur == yuzeyMenu {
		isler = menuCiz(y.dib.tuval, y.model, y.olcek, y.vurgu, y.basili, olc)
	} else {
		isler = ayrintiCiz(y.dib.tuval, y.amodel, y.yer, y.olcek, y.durum, olc)
	}
	if y.kendiKenar {
		k := float64(cizgiKalinligi(y.olcek))
		y.dib.tuval.yuvarlakCerceve(0, 0, float64(y.g), float64(y.y), 0, k, pCizgi2, 1)
	}
	y.yt.yaz(y.dib.dc, isler)
	if y.hwnd != 0 {
		pInvalidate.Call(y.hwnd, 0, 0)
	}
}

// yenile, model degisince yerlesimi ve boyutu gunceller.
func (y *yuzey) yenile() {
	if y.hwnd == 0 {
		return
	}
	g, h := y.g, y.y
	y.modelAl()
	if g != y.g || h != y.y {
		if y.tasindi {
			var r gdiRect
			pGetWinRect.Call(y.hwnd, uintptr(unsafe.Pointer(&r)))
			pSetWinPos.Call(y.hwnd, 0, uintptr(r.Sol), uintptr(r.Ust), uintptr(y.g), uintptr(y.y), swpNoZOrder|swpNoActivate)
		} else {
			x, yy := y.yerHesapla()
			pSetWinPos.Call(y.hwnd, 0, uintptr(x), uintptr(yy), uintptr(y.g), uintptr(y.y), swpNoZOrder|swpNoActivate)
		}
	}
	y.ciz()
}

func (y *yuzey) serbest() {
	if y.dib != nil {
		y.dib.birak()
		y.dib = nil
	}
	if y.yt != nil {
		y.yt.birak()
		y.yt = nil
	}
}

// kapat, pencereyi yok eder.
func (y *yuzey) kapat() {
	if y.hwnd != 0 && !y.kapaniyor {
		y.kapaniyor = true
		pDestroyWin.Call(y.hwnd)
	}
}

// gorevGirdisi, islenen girdinin Maestro'nun fare/klavye gorevinden
// (enjekte, imzali) gelip gelmedigidir; oyleyse yok sayilir.
func gorevGirdisi() bool {
	r, _, _ := pExtraInfo.Call()
	return r == gorevImzasi
}

func lParamNokta(l uintptr) (int, int) {
	return int(int16(uint16(l))), int(int16(uint16(l >> 16)))
}

func dugmeBasili(vk uintptr) bool {
	r, _, _ := pAsyncKey.Call(vk)
	return r&0x8000 != 0
}

func tusBasili(vk uintptr) bool {
	r, _, _ := pKeyState.Call(vk)
	return r&0x8000 != 0
}

func (y *yuzey) iletiIsle(m uint32, w, l uintptr) (uintptr, bool) {
	switch m {
	case wmEraseBkgnd:
		return 1, true
	case wmPaint:
		var ps boyaYapisi
		dc, _, _ := pBeginPaint.Call(y.hwnd, uintptr(unsafe.Pointer(&ps)))
		if dc != 0 && y.dib != nil {
			pBitBlt.Call(dc, 0, 0, uintptr(y.g), uintptr(y.y), y.dib.dc, 0, 0, srcCopy)
		}
		pEndPaint.Call(y.hwnd, uintptr(unsafe.Pointer(&ps)))
		return 0, true
	case wmActivate:
		if w&0xFFFF == 0 && y.tur == yuzeyMenu && !y.kapaniyor { // WA_INACTIVE
			y.a.sonKapanis = time.Now()
			y.kapat()
		}
		return 0, true
	case wmTimer:
		switch w {
		case saatOdak:
			// SetForegroundWindow reddedildiyse WM_ACTIVATE gelmez: disariya
			// tiklaninca yine kapansin.
			if fg, _, _ := pGetFore.Call(); fg != y.hwnd && (dugmeBasili(vkLButton) || dugmeBasili(vkRButton) || dugmeBasili(vkMButton)) {
				var r gdiRect
				pGetWinRect.Call(y.hwnd, uintptr(unsafe.Pointer(&r)))
				if x, yy := imlec(); !dikdortgenden(r).icinde(x, yy) {
					y.a.sonKapanis = time.Now()
					y.kapat()
				}
			}
		case saatKopyalandi:
			pKillTimer.Call(y.hwnd, saatKopyalandi)
			y.durum.Kopyalandi = -1
			y.ciz()
		}
		return 0, true
	case wmNcHitTest:
		if y.tur != yuzeyMenu {
			var r gdiRect
			pGetWinRect.Call(y.hwnd, uintptr(unsafe.Pointer(&r)))
			x, yy := lParamNokta(l)
			x, yy = x-int(r.Sol), yy-int(r.Ust)
			if y.yer.Baslik.icinde(x, yy) {
				return htCaption, true
			}
		}
		return htClient, true
	case wmExitSizeMove:
		y.tasindi = true
		return 0, true
	case wmDpiChanged:
		y.olcek = float64(w&0xFFFF) / 96
		if y.yt != nil {
			y.yt.birak()
			y.yt = nil
		}
		y.modelAl()
		var r gdiRect // onerilen dikdortgen (lParam RECT*); yukseklik bizim yerlesimimizden
		pMoveMemory.Call(uintptr(unsafe.Pointer(&r)), l, unsafe.Sizeof(r))
		pSetWinPos.Call(y.hwnd, 0, uintptr(r.Sol), uintptr(r.Ust), uintptr(y.g), uintptr(y.y), swpNoZOrder|swpNoActivate)
		y.ciz()
		return 0, true
	case wmMouseMove:
		if gorevGirdisi() {
			return 0, true
		}
		if !y.izleniyor {
			iz := fareIzi{Bayrak: tmeLeave, Hwnd: y.hwnd}
			iz.Boyut = uint32(unsafe.Sizeof(iz))
			pTrackMouse.Call(uintptr(unsafe.Pointer(&iz)))
			y.izleniyor = true
		}
		y.fareUzerinde(lParamNokta(l))
		return 0, true
	case wmMouseLeave:
		// fare ayrildi: basili tutulup disarida birakilan secim sayilmaz
		y.izleniyor = false
		if y.tur == yuzeyMenu {
			if (!y.klavye && y.vurgu != -1) || y.basili != -1 {
				if !y.klavye {
					y.vurgu = -1
				}
				y.basili = -1
				y.ciz()
			}
		} else if y.durum.Uzerinde.Tur != hedefYok || y.basH.Tur != hedefYok {
			y.durum.Uzerinde, y.basH = ayrintiHedefi{}, ayrintiHedefi{}
			y.ciz()
		}
		return 0, true
	case wmLButtonDown, wmRButtonDown:
		if gorevGirdisi() {
			return 0, true
		}
		x, yy := lParamNokta(l)
		if y.tur == yuzeyMenu {
			y.basili = menuIsabet(y.model, y.kutular, x, yy)
		} else {
			y.basH = ayrintiIsabet(y.yer, x, yy)
		}
		y.ciz()
		return 0, true
	case wmLButtonUp, wmRButtonUp:
		if gorevGirdisi() {
			return 0, true
		}
		x, yy := lParamNokta(l)
		if y.tur == yuzeyMenu {
			i, b := menuIsabet(y.model, y.kutular, x, yy), y.basili
			y.basili = -1
			if i >= 0 && i == b {
				y.secimYap(i)
				return 0, true
			}
			y.ciz()
			return 0, true
		}
		h, b := ayrintiIsabet(y.yer, x, yy), y.basH
		y.basH = ayrintiHedefi{}
		if h.Tur != hedefYok && h == b {
			y.hedefYap(h)
			return 0, true
		}
		y.ciz()
		return 0, true
	case wmKeyDown:
		if gorevGirdisi() {
			return 0, true
		}
		y.tus(w)
		return 0, true
	case wmClose:
		y.kapat()
		return 0, true
	case wmDestroy:
		pKillTimer.Call(y.hwnd, saatOdak)
		pKillTimer.Call(y.hwnd, saatKopyalandi)
		delete(y.a.yuzeyler, y.hwnd)
		switch y {
		case y.a.menu:
			y.a.menu = nil
		case y.a.ayrinti:
			y.a.ayrinti = nil
		case y.a.durdur:
			y.a.durdur = nil
		}
		y.hwnd = 0
		y.serbest()
		return 0, true
	}
	return 0, false
}

func (y *yuzey) fareUzerinde(x, yy int) {
	if y.tur == yuzeyMenu {
		if i := menuIsabet(y.model, y.kutular, x, yy); i != y.vurgu || y.klavye {
			if i == -1 && y.klavye {
				return // klavyeyle secilen, fare bos yerdeyken korunur
			}
			y.vurgu, y.klavye = i, false
			y.ciz()
		}
		return
	}
	if h := ayrintiIsabet(y.yer, x, yy); h != y.durum.Uzerinde {
		y.durum.Uzerinde = h
		y.ciz()
	}
}

func (y *yuzey) tus(vk uintptr) {
	if vk == vkEscape {
		y.kapat()
		return
	}
	if y.tur != yuzeyMenu {
		switch {
		case vk == vkReturn:
			y.kapat()
		case vk == vkC && tusBasili(vkControl):
			for i, s := range y.amodel.Satirlar {
				if s.Kopyala {
					y.hedefYap(ayrintiHedefi{Tur: hedefKopyala, Sira: i})
					break
				}
			}
		}
		return
	}
	yeni := y.vurgu
	switch vk {
	case vkDown:
		yeni = sonrakiEtkin(y.model, y.vurgu, 1)
	case vkUp:
		yeni = sonrakiEtkin(y.model, y.vurgu, -1)
	case vkTab:
		if tusBasili(vkShift) {
			yeni = sonrakiEtkin(y.model, y.vurgu, -1)
		} else {
			yeni = sonrakiEtkin(y.model, y.vurgu, 1)
		}
	case vkHome:
		yeni = sonrakiEtkin(y.model, -1, 1)
	case vkEnd:
		yeni = sonrakiEtkin(y.model, -1, -1)
	case vkReturn, vkSpace:
		if y.vurgu >= 0 {
			y.secimYap(y.vurgu)
		}
		return
	default:
		return
	}
	y.vurgu, y.klavye = yeni, true
	y.ciz()
}

// secimYap, menudeki etkin secenegi calistirir: menu kapanir; ayrinti ve
// durdurma pencereleri burada acilir, masa islemleri tepsinin goroutine'ine
// gider (orada guncel durumla yeniden denetlenir).
func (y *yuzey) secimYap(i int) {
	if i < 0 || i >= len(y.model.Ogeler) {
		return
	}
	o := y.model.Ogeler[i]
	if o.Tur != ogeEylem || !o.Etkin {
		return
	}
	a := y.a
	y.kapat()
	switch o.Eylem {
	case eylemAyrinti:
		a.pencereAc(yuzeyAyrinti)
	case eylemDurdur:
		a.pencereAc(yuzeyDurdur)
	default:
		select {
		case a.eylemler <- o.Eylem:
		default:
		}
	}
}

func (y *yuzey) hedefYap(h ayrintiHedefi) {
	switch h.Tur {
	case hedefKapat, hedefKapatDugme:
		y.kapat()
	case hedefKopyala:
		if h.Sira < 0 || h.Sira >= len(y.amodel.Satirlar) {
			return
		}
		if panoyaKopyala(y.hwnd, y.amodel.Satirlar[h.Sira].Deger) {
			y.durum.Kopyalandi = h.Sira
			pSetTimer.Call(y.hwnd, saatKopyalandi, 1500, 0)
		}
		y.ciz()
	}
}

// panoyaKopyala, metni panoya (CF_UNICODETEXT) koyar.
func panoyaKopyala(hwnd uintptr, metin string) bool {
	u, err := windows.UTF16FromString(metin)
	if err != nil {
		return false
	}
	if r, _, _ := pOpenClip.Call(hwnd); r == 0 {
		return false
	}
	defer pCloseClip.Call()
	pEmptyClip.Call()
	boy := uintptr(len(u) * 2)
	mem, _, _ := pGlobalAlloc.Call(gmemMoveable, boy)
	if mem == 0 {
		return false
	}
	hedef, _, _ := pGlobalLock.Call(mem)
	if hedef == 0 {
		pGlobalFree.Call(mem)
		return false
	}
	pMoveMemory.Call(hedef, uintptr(unsafe.Pointer(&u[0])), boy)
	pGlobalUnlock.Call(mem)
	if r, _, _ := pSetClip.Call(cfUnicodeText, mem); r == 0 {
		pGlobalFree.Call(mem)
		return false
	}
	return true
}
