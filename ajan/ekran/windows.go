//go:build windows

package ekran

import (
	"errors"
	"fmt"
	"path/filepath"
	"runtime"
	"sync"
	"time"
	"unsafe"

	"golang.org/x/sys/windows"

	"github.com/ubden/maestro/protokol"
)

var (
	user32 = windows.NewLazySystemDLL("user32.dll")
	gdi32  = windows.NewLazySystemDLL("gdi32.dll")
	shcore = windows.NewLazySystemDLL("shcore.dll")
	dwmapi = windows.NewLazySystemDLL("dwmapi.dll")

	pSetThreadDpiAwarenessContext = user32.NewProc("SetThreadDpiAwarenessContext")
	pEnumDisplayMonitors          = user32.NewProc("EnumDisplayMonitors")
	pGetMonitorInfoW              = user32.NewProc("GetMonitorInfoW")
	pGetDpiForMonitor             = shcore.NewProc("GetDpiForMonitor")
	pGetDC                        = user32.NewProc("GetDC")
	pReleaseDC                    = user32.NewProc("ReleaseDC")
	pGetCursorInfo                = user32.NewProc("GetCursorInfo")
	pGetCursorPos                 = user32.NewProc("GetCursorPos")
	pGetIconInfo                  = user32.NewProc("GetIconInfo")
	pDrawIconEx                   = user32.NewProc("DrawIconEx")
	pEnumWindows                  = user32.NewProc("EnumWindows")
	pIsWindow                     = user32.NewProc("IsWindow")
	pIsWindowVisible              = user32.NewProc("IsWindowVisible")
	pIsIconic                     = user32.NewProc("IsIconic")
	pIsZoomed                     = user32.NewProc("IsZoomed")
	pGetWindowTextW               = user32.NewProc("GetWindowTextW")
	pGetClassNameW                = user32.NewProc("GetClassNameW")
	pGetWindowThreadProcessId     = user32.NewProc("GetWindowThreadProcessId")
	pGetWindowRect                = user32.NewProc("GetWindowRect")
	pGetWindow                    = user32.NewProc("GetWindow")
	pGetWindowLongPtrW            = user32.NewProc("GetWindowLongPtrW")
	pGetWindowLongW               = user32.NewProc("GetWindowLongW")
	pGetForegroundWindow          = user32.NewProc("GetForegroundWindow")
	pSetForegroundWindow          = user32.NewProc("SetForegroundWindow")
	pBringWindowToTop             = user32.NewProc("BringWindowToTop")
	pAttachThreadInput            = user32.NewProc("AttachThreadInput")
	pShowWindowAsync              = user32.NewProc("ShowWindowAsync")
	pSetWindowPos                 = user32.NewProc("SetWindowPos")
	pPostMessageW                 = user32.NewProc("PostMessageW")
	pWindowFromPoint              = user32.NewProc("WindowFromPoint")
	pGetAncestor                  = user32.NewProc("GetAncestor")
	pCreateCompatibleDC           = gdi32.NewProc("CreateCompatibleDC")
	pDeleteDC                     = gdi32.NewProc("DeleteDC")
	pCreateDIBSection             = gdi32.NewProc("CreateDIBSection")
	pSelectObject                 = gdi32.NewProc("SelectObject")
	pDeleteObject                 = gdi32.NewProc("DeleteObject")
	pBitBlt                       = gdi32.NewProc("BitBlt")
	pDwmGetWindowAttribute        = dwmapi.NewProc("DwmGetWindowAttribute")

	dpiBaglamiMonitorV2 uintptr = ^uintptr(3) // DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 ((HANDLE)-4)
)

const (
	dwmaKucukCerceve  = 9            // DWMWA_EXTENDED_FRAME_BOUNDS
	dwmaGizli         = 14           // DWMWA_CLOAKED
	gwSahip           = 4            // GW_OWNER
	gwlExStil         = ^uintptr(19) // GWL_EXSTYLE (-20)
	wsExAracPenceresi = 0x00000080
	wsExUygulama      = 0x00040000
	wsExEtkinlesmez   = 0x08000000
	gaKok             = 2 // GA_ROOT
	wmKapat           = 0x0010
	swGeri            = 9
	swKucult          = 6
	swBuyut           = 3
	swpBoyutYok       = 0x0001
	swpSiraYok        = 0x0004
	swpEtkinYok       = 0x0010
	swpZamansiz       = 0x4000 // SWP_ASYNCWINDOWPOS
	imlecGorunur      = 0x00000001
	diNormal          = 0x0003
	srccopyCaptureblt = 0x00CC0020 | 0x40000000
)

type rect struct{ L, T, R, B int32 }

func (r rect) dik() protokol.Dikdortgen {
	return protokol.Dikdortgen{Sol: int(r.L), Ust: int(r.T), Genislik: int(r.R - r.L), Yukseklik: int(r.B - r.T)}
}

// PMv2, f'yi monitor basina DPI farkinda (v2) bir is parcaciginda calistirir:
// koordinatlar fiziksel pikseldir. Is parcacigi baglami sonra geri konur.
func PMv2(f func()) {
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

// --- monitorler ---

type monitorBilgisiEx struct {
	Boyut   uint32
	Monitor rect
	Calisma rect
	Bayrak  uint32
	Aygit   [32]uint16
}

var (
	monMu        sync.Mutex
	monTopla     []protokol.Monitor
	monitorCagri = windows.NewCallback(func(hm, hdc, lprc, veri uintptr) uintptr {
		mi := monitorBilgisiEx{}
		mi.Boyut = uint32(unsafe.Sizeof(mi))
		if r, _, _ := pGetMonitorInfoW.Call(hm, uintptr(unsafe.Pointer(&mi))); r == 0 {
			return 1
		}
		var dx, dy uint32 = 96, 96
		if pGetDpiForMonitor.Find() == nil {
			pGetDpiForMonitor.Call(hm, 0 /* MDT_EFFECTIVE_DPI */, uintptr(unsafe.Pointer(&dx)), uintptr(unsafe.Pointer(&dy)))
		}
		if dx == 0 {
			dx = 96
		}
		monTopla = append(monTopla, protokol.Monitor{
			Ad: windows.UTF16ToString(mi.Aygit[:]), Bolge: mi.Monitor.dik(), Calisma: mi.Calisma.dik(),
			DPI: int(dx), Olcek: float64(dx) / 96, Birincil: mi.Bayrak&1 != 0,
		})
		return 1
	})
)

// Monitorler, monitorleri (soldan saga numarali) ve sanal ekrani verir.
func Monitorler() ([]protokol.Monitor, protokol.Dikdortgen, error) {
	monMu.Lock()
	defer monMu.Unlock()
	monTopla = nil
	var err error
	PMv2(func() {
		if r, _, e := pEnumDisplayMonitors.Call(0, 0, monitorCagri, 0); r == 0 {
			err = fmt.Errorf("EnumDisplayMonitors: %v", e)
		}
	})
	l := MonitorleriNumarala(monTopla)
	monTopla = nil
	if err == nil && len(l) == 0 {
		err = errors.New("monitör bulunamadı")
	}
	return l, SanalEkran(l), err
}

// --- yakalama ---

type imlecBilgisi struct {
	Boyut  uint32
	Bayrak uint32
	Imlec  uintptr
	Konum  struct{ X, Y int32 }
}

type simgeBilgisi struct {
	Simge          int32
	SicakX, SicakY uint32
	Maske, Renk    uintptr
}

// Yakala, sanal masaustunun b bolgesini yakalar (imlec verilirse imleci de
// cizer). Imlecin sanal px konumu okunabildiyse doner.
func Yakala(b protokol.Dikdortgen, imlec bool) (*Kare, *protokol.Nokta, error) {
	// Bindirme: el hologrami Maestro'nun goruntusunde cikmasin (kanca.go).
	geriAl := yakalamaOncesi()
	defer geriAl()
	return yakala(b, imlec)
}

// IzlemeKaresi, yalniz degisim olcmek icin alinan karedir: imlecsizdir,
// yakalama kancasini cagirmaz ve ajandan disari hic cikmaz.
func IzlemeKaresi(b protokol.Dikdortgen) (*Kare, error) {
	k, _, err := yakala(b, false)
	return k, err
}

func yakala(b protokol.Dikdortgen, imlec bool) (*Kare, *protokol.Nokta, error) {
	if b.Bos() || b.Genislik > EnBuyukKenar || b.Yukseklik > EnBuyukKenar {
		return nil, nil, fmt.Errorf("geçersiz bölge %v", b)
	}
	var (
		kare  *Kare
		konum *protokol.Nokta
		err   error
	)
	PMv2(func() {
		ekran, _, _ := pGetDC.Call(0)
		if ekran == 0 {
			err = errors.New("ekran DC alınamadı (etkileşimli masaüstü yok)")
			return
		}
		defer pReleaseDC.Call(0, ekran)
		mdc, _, _ := pCreateCompatibleDC.Call(ekran)
		if mdc == 0 {
			err = errors.New("uyumlu DC oluşturulamadı")
			return
		}
		defer pDeleteDC.Call(mdc)
		bi := struct {
			Boyut                     uint32
			Genislik, Yukseklik       int32
			Duzlem, Bit               uint16
			Sikistirma, GoruntuBoyutu uint32
			XPM, YPM                  int32
			Renk, Onemli              uint32
		}{Boyut: 40, Genislik: int32(b.Genislik), Yukseklik: -int32(b.Yukseklik), Duzlem: 1, Bit: 32}
		var bitler unsafe.Pointer
		bmp, _, _ := pCreateDIBSection.Call(ekran, uintptr(unsafe.Pointer(&bi)), 0, uintptr(unsafe.Pointer(&bitler)), 0, 0)
		if bmp == 0 || bitler == nil {
			err = errors.New("DIB oluşturulamadı (bellek)")
			return
		}
		defer pDeleteObject.Call(bmp)
		eski, _, _ := pSelectObject.Call(mdc, bmp)
		defer pSelectObject.Call(mdc, eski)
		if r, _, e := pBitBlt.Call(mdc, 0, 0, uintptr(b.Genislik), uintptr(b.Yukseklik), ekran, uintptr(b.Sol), uintptr(b.Ust), srccopyCaptureblt); r == 0 {
			err = fmt.Errorf("BitBlt: %v", e)
			return
		}
		ii := imlecBilgisi{}
		ii.Boyut = uint32(unsafe.Sizeof(ii))
		if r, _, _ := pGetCursorInfo.Call(uintptr(unsafe.Pointer(&ii))); r != 0 {
			konum = &protokol.Nokta{X: int(ii.Konum.X), Y: int(ii.Konum.Y)}
			if imlec && ii.Bayrak&imlecGorunur != 0 && ii.Imlec != 0 {
				var si simgeBilgisi
				sx, sy := int32(0), int32(0)
				if r, _, _ := pGetIconInfo.Call(ii.Imlec, uintptr(unsafe.Pointer(&si))); r != 0 {
					sx, sy = int32(si.SicakX), int32(si.SicakY)
					if si.Maske != 0 {
						pDeleteObject.Call(si.Maske)
					}
					if si.Renk != 0 {
						pDeleteObject.Call(si.Renk)
					}
				}
				x, y := ii.Konum.X-int32(b.Sol)-sx, ii.Konum.Y-int32(b.Ust)-sy
				pDrawIconEx.Call(mdc, uintptr(x), uintptr(y), ii.Imlec, 0, 0, 0, 0, diNormal)
			}
		}
		kare = &Kare{Genislik: b.Genislik, Yukseklik: b.Yukseklik, BGRA: make([]byte, 4*b.Genislik*b.Yukseklik)}
		copy(kare.BGRA, unsafe.Slice((*byte)(bitler), len(kare.BGRA)))
	})
	return kare, konum, err
}

// ImlecKonumu, imlecin sanal px konumudur.
func ImlecKonumu() (protokol.Nokta, error) {
	var p struct{ X, Y int32 }
	var r uintptr
	var e error
	PMv2(func() { r, _, e = pGetCursorPos.Call(uintptr(unsafe.Pointer(&p))) })
	if r == 0 {
		return protokol.Nokta{}, fmt.Errorf("GetCursorPos: %v", e)
	}
	return protokol.Nokta{X: int(p.X), Y: int(p.Y)}, nil
}

// --- butunluk duzeyi ---

var (
	kendiDuzeyiBir sync.Once
	kendiDuzeyi    uint32
)

func belirtecDuzeyi(t windows.Token) (uint32, error) {
	var n uint32
	_ = windows.GetTokenInformation(t, windows.TokenIntegrityLevel, nil, 0, &n)
	if n == 0 {
		return 0, errors.New("bütünlük düzeyi okunamadı")
	}
	tampon := make([]byte, n)
	if err := windows.GetTokenInformation(t, windows.TokenIntegrityLevel, &tampon[0], n, &n); err != nil {
		return 0, err
	}
	etiket := (*windows.Tokenmandatorylabel)(unsafe.Pointer(&tampon[0]))
	sid := etiket.Label.Sid
	c := sid.SubAuthorityCount()
	if c == 0 {
		return 0, errors.New("bütünlük SID'i boş")
	}
	return sid.SubAuthority(uint32(c) - 1), nil
}

// KendiButunlugu, bu surecin butunluk duzeyidir (orta: 0x2000).
func KendiButunlugu() uint32 {
	kendiDuzeyiBir.Do(func() {
		if d, err := belirtecDuzeyi(windows.GetCurrentProcessToken()); err == nil {
			kendiDuzeyi = d
		} else {
			kendiDuzeyi = 0x2000
		}
	})
	return kendiDuzeyi
}

// SurecYukseltilmis, surecin butunluk duzeyinin bu surecinkinden yuksek
// oldugunu soyler (UIPI: girdi ve bazi iletiler engellenir). Duzey
// okunamazsa (erisim reddi) temkinli davranilir: yukseltilmis sayilir.
func SurecYukseltilmis(pid uint32) bool {
	if pid == 0 || pid == windows.GetCurrentProcessId() {
		return false
	}
	h, err := windows.OpenProcess(windows.PROCESS_QUERY_LIMITED_INFORMATION, false, pid)
	if err != nil {
		return errors.Is(err, windows.ERROR_ACCESS_DENIED)
	}
	defer windows.CloseHandle(h)
	var t windows.Token
	if err := windows.OpenProcessToken(h, windows.TOKEN_QUERY, &t); err != nil {
		return true
	}
	defer t.Close()
	d, err := belirtecDuzeyi(t)
	if err != nil {
		return true
	}
	return d > KendiButunlugu()
}

func surecAdi(pid uint32) string {
	h, err := windows.OpenProcess(windows.PROCESS_QUERY_LIMITED_INFORMATION, false, pid)
	if err != nil {
		return ""
	}
	defer windows.CloseHandle(h)
	tampon := make([]uint16, windows.MAX_LONG_PATH)
	n := uint32(len(tampon))
	if err := windows.QueryFullProcessImageName(h, 0, &tampon[0], &n); err != nil {
		return ""
	}
	return filepath.Base(windows.UTF16ToString(tampon[:n]))
}

// --- pencereler ---

var (
	penMu        sync.Mutex
	penTopla     []uintptr
	pencereCagri = windows.NewCallback(func(h, _ uintptr) uintptr {
		penTopla = append(penTopla, h)
		return 1
	})
)

func pencereListesi() []uintptr {
	penMu.Lock()
	defer penMu.Unlock()
	penTopla = nil
	pEnumWindows.Call(pencereCagri, 0)
	l := penTopla
	penTopla = nil
	return l
}

func exStil(h uintptr) uintptr {
	if pGetWindowLongPtrW.Find() == nil {
		r, _, _ := pGetWindowLongPtrW.Call(h, gwlExStil)
		return r
	}
	r, _, _ := pGetWindowLongW.Call(h, gwlExStil)
	return r
}

func metin(p *windows.LazyProc, h uintptr) string {
	var t [512]uint16
	n, _, _ := p.Call(h, uintptr(unsafe.Pointer(&t[0])), uintptr(len(t)))
	return windows.UTF16ToString(t[:n])
}

func gizliMi(h uintptr) bool {
	var g uint32
	r, _, _ := pDwmGetWindowAttribute.Call(h, dwmaGizli, uintptr(unsafe.Pointer(&g)), 4)
	return r == 0 && g != 0
}

// pencereSiniri, gorunen cerceveyi (DWM) ve GetWindowRect'i verir (PMv2
// is parcaciginda cagrilmali).
func pencereSiniri(h uintptr) (gorunen, pencere protokol.Dikdortgen) {
	var r rect
	if s, _, _ := pGetWindowRect.Call(h, uintptr(unsafe.Pointer(&r))); s != 0 {
		pencere = r.dik()
	}
	var d rect
	if s, _, _ := pDwmGetWindowAttribute.Call(h, dwmaKucukCerceve, uintptr(unsafe.Pointer(&d)), unsafe.Sizeof(d)); s == 0 {
		gorunen = d.dik()
	} else {
		gorunen = pencere
	}
	return gorunen, pencere
}

type pencereOkuyucu struct {
	monitorler []protokol.Monitor
	onPlan     uintptr
	adlar      map[uint32]string
	yuksek     map[uint32]bool
}

func (o *pencereOkuyucu) oku(h uintptr) protokol.PencereBilgisi {
	var pid uint32
	pGetWindowThreadProcessId.Call(h, uintptr(unsafe.Pointer(&pid)))
	if o.adlar == nil {
		o.adlar, o.yuksek = map[uint32]string{}, map[uint32]bool{}
	}
	ad, var_ := o.adlar[pid]
	if !var_ {
		ad = surecAdi(pid)
		o.adlar[pid] = ad
		o.yuksek[pid] = SurecYukseltilmis(pid)
	}
	gorunen, _ := pencereSiniri(h)
	kucuk, _, _ := pIsIconic.Call(h)
	buyuk, _, _ := pIsZoomed.Call(h)
	p := protokol.PencereBilgisi{
		Tutamac: TutamacYaz(h), Baslik: metin(pGetWindowTextW, h), Sinif: metin(pGetClassNameW, h), Surec: ad, PID: pid,
		Bolge: gorunen, Kucultulmus: kucuk != 0, Buyutulmus: buyuk != 0, OnPlan: h == o.onPlan, Yukseltilmis: o.yuksek[pid],
	}
	if !p.Kucultulmus {
		p.Monitor = MonitorBul(o.monitorler, gorunen)
	}
	sahip, _, _ := pGetWindow.Call(h, gwSahip)
	p.Sahipli = sahip != 0
	ex := exStil(h)
	p.Uygulama = p.Baslik != "" && ex&wsExAracPenceresi == 0 && (sahip == 0 || ex&wsExUygulama != 0) &&
		(ex&wsExEtkinlesmez == 0 || ex&wsExUygulama != 0) && !KabukPenceresi(p.Sinif)
	return p
}

// Pencereler, gorunur ust duzey pencereleri Z sirasiyla (en ustteki once)
// verir; hepsi=false ise yalniz uygulama pencereleri (Alt+Tab'dakiler).
func Pencereler(hepsi bool, monitorler []protokol.Monitor) ([]protokol.PencereBilgisi, error) {
	var l []protokol.PencereBilgisi
	PMv2(func() {
		on, _, _ := pGetForegroundWindow.Call()
		o := &pencereOkuyucu{monitorler: monitorler, onPlan: on}
		for _, h := range pencereListesi() {
			if v, _, _ := pIsWindowVisible.Call(h); v == 0 || gizliMi(h) {
				continue
			}
			p := o.oku(h)
			if !hepsi && !p.Uygulama {
				continue
			}
			if p.Bolge.Bos() && !p.Kucultulmus {
				continue
			}
			l = append(l, p)
		}
	})
	return l, nil
}

// PencereOku, tek pencerenin guncel bilgisidir.
func PencereOku(h uintptr, monitorler []protokol.Monitor) (protokol.PencereBilgisi, error) {
	if v, _, _ := pIsWindow.Call(h); v == 0 {
		return protokol.PencereBilgisi{}, hataYap(protokol.HataPencereYok, "pencere yok (kapanmış)")
	}
	var p protokol.PencereBilgisi
	PMv2(func() {
		on, _, _ := pGetForegroundWindow.Call()
		p = (&pencereOkuyucu{monitorler: monitorler, onPlan: on}).oku(h)
	})
	return p, nil
}

// OnPlan, on plan penceresinin tutamacidir (yoksa 0).
func OnPlan() uintptr {
	h, _, _ := pGetForegroundWindow.Call()
	return h
}

// NoktadakiPencere, sanal px noktasindaki ust duzey penceredir (yoksa 0).
func NoktadakiPencere(x, y int) uintptr {
	var h uintptr
	PMv2(func() {
		// POINT deger olarak verilir: amd64'te tek 64 bit yazmac.
		p := uintptr(uint32(int32(x))) | uintptr(uint32(int32(y)))<<32
		w, _, _ := pWindowFromPoint.Call(p)
		if w != 0 {
			h, _, _ = pGetAncestor.Call(w, gaKok)
		}
	})
	return h
}

// --- pencere islemleri ---

func bekleKosul(sure time.Duration, kosul func() bool) bool {
	son := time.Now().Add(sure)
	for {
		if kosul() {
			return true
		}
		if time.Now().After(son) {
			return false
		}
		time.Sleep(15 * time.Millisecond)
	}
}

// Goster, pencereyi kucultur, buyutur ya da geri getirir (ShowWindowAsync:
// asili uygulama ajani bekletmez) ve durumun degismesini 1 sn bekler.
func Goster(h uintptr, islem string) error {
	sw := map[string]uintptr{protokol.PencereKucult: swKucult, protokol.PencereBuyut: swBuyut, protokol.PencereGeri: swGeri}[islem]
	if sw == 0 {
		return fmt.Errorf("bilinmeyen gösterme işlemi: %s", islem)
	}
	// Donus degeri pencerenin onceden gorunur olup olmadigidir, hata degil.
	pShowWindowAsync.Call(h, sw)
	ok := bekleKosul(time.Second, func() bool {
		k, _, _ := pIsIconic.Call(h)
		b, _, _ := pIsZoomed.Call(h)
		switch islem {
		case protokol.PencereKucult:
			return k != 0
		case protokol.PencereBuyut:
			return b != 0
		}
		return k == 0 && b == 0
	})
	if !ok {
		var pid uint32
		pGetWindowThreadProcessId.Call(h, uintptr(unsafe.Pointer(&pid)))
		if SurecYukseltilmis(pid) {
			return hataYap(protokol.HataYukseltilmis, "pencere yükseltilmiş bir sürecin; değiştirilemedi")
		}
		return fmt.Errorf("pencere 1 sn içinde %s durumuna geçmedi", islem)
	}
	return nil
}

// Konumla, pencerenin gorunen cercevesini istenen dikdortgene koyar
// (kucultulmus ya da buyutulmusse once geri getirir).
func Konumla(h uintptr, istenen protokol.Dikdortgen) error {
	k, _, _ := pIsIconic.Call(h)
	b, _, _ := pIsZoomed.Call(h)
	if k != 0 || b != 0 {
		if err := Goster(h, protokol.PencereGeri); err != nil {
			return err
		}
	}
	var hata error
	PMv2(func() {
		gorunen, pencere := pencereSiniri(h)
		r := CerceveDuzelt(istenen, pencere, gorunen)
		if s, _, e := pSetWindowPos.Call(h, 0, uintptr(r.Sol), uintptr(r.Ust), uintptr(r.Genislik), uintptr(r.Yukseklik), swpSiraYok|swpEtkinYok|swpZamansiz); s == 0 {
			if errors.Is(e, windows.ERROR_ACCESS_DENIED) {
				hata = hataYap(protokol.HataYukseltilmis, "pencere yükseltilmiş bir sürecin; taşınamadı")
			} else {
				hata = fmt.Errorf("SetWindowPos: %v", e)
			}
			return
		}
		bekleKosul(time.Second, func() bool {
			g, _ := pencereSiniri(h)
			return yakin(g, istenen, 2)
		})
	})
	return hata
}

func yakin(a, b protokol.Dikdortgen, pay int) bool {
	d := func(x, y int) bool { return x-y <= pay && y-x <= pay }
	return d(a.Sol, b.Sol) && d(a.Ust, b.Ust) && d(a.Genislik, b.Genislik) && d(a.Yukseklik, b.Yukseklik)
}

// KapatIste, pencereye WM_CLOSE yollar (nazik kapatma: uygulama kaydetmek
// isteyebilir). Masaustu ve gorev cubugu kapatilmaz.
func KapatIste(h uintptr) error {
	if KabukPenceresi(metin(pGetClassNameW, h)) {
		return hataYap(protokol.HataKabukPenceresi, "masaüstü ya da görev çubuğu kapatılamaz")
	}
	if r, _, e := pPostMessageW.Call(h, wmKapat, 0, 0); r == 0 {
		if errors.Is(e, windows.ERROR_ACCESS_DENIED) {
			return hataYap(protokol.HataYukseltilmis, "pencere yükseltilmiş bir sürecin; kapatma iletisi engellendi")
		}
		return fmt.Errorf("PostMessage(WM_CLOSE): %v", e)
	}
	return nil
}

// ErrOdakAlinamadi, on plan kilidi yuzunden pencere one getirilemedigini soyler.
var ErrOdakAlinamadi = errors.New("pencere ön plana getirilemedi (Windows ön plan kilidi)")

// Odakla, pencereyi on plana getirir: kucultulmusse geri getirir,
// SetForegroundWindow dener; olmazsa on plan penceresinin is parcacigina
// gecici olarak baglanir (AttachThreadInput). alt verilirse son care olarak
// Alt tusunu basip birakir (Windows Alt'a basilinca on plan kilidini kaldirir;
// eski on plan penceresinde menu cubugu kisa sure secili kalabilir).
func Odakla(h uintptr, alt func() error) (OdakYontemi, error) {
	if v, _, _ := pIsWindow.Call(h); v == 0 {
		return "", hataYap(protokol.HataPencereYok, "pencere yok (kapanmış)")
	}
	if k, _, _ := pIsIconic.Call(h); k != 0 {
		_ = Goster(h, protokol.PencereGeri)
	}
	onde := func() bool { return OnPlan() == h }
	if onde() {
		return OdakDogrudan, nil
	}
	pSetForegroundWindow.Call(h)
	if bekleKosul(250*time.Millisecond, onde) {
		return OdakDogrudan, nil
	}
	var y OdakYontemi
	func() {
		runtime.LockOSThread()
		defer runtime.UnlockOSThread()
		on := OnPlan()
		if on == 0 {
			return
		}
		onIs, _, _ := pGetWindowThreadProcessId.Call(on, 0)
		ben := windows.GetCurrentThreadId()
		if onIs == 0 || uint32(onIs) == ben {
			return
		}
		if r, _, _ := pAttachThreadInput.Call(uintptr(ben), onIs, 1); r == 0 {
			return
		}
		pBringWindowToTop.Call(h)
		pSetForegroundWindow.Call(h)
		pAttachThreadInput.Call(uintptr(ben), onIs, 0)
		if bekleKosul(250*time.Millisecond, onde) {
			y = OdakBagli
		}
	}()
	if y != "" {
		return y, nil
	}
	if alt != nil {
		if err := alt(); err == nil {
			pSetForegroundWindow.Call(h)
			if bekleKosul(300*time.Millisecond, onde) {
				return OdakAlt, nil
			}
		}
	}
	yukseltilmis := func(p uintptr) bool {
		var pid uint32
		pGetWindowThreadProcessId.Call(p, uintptr(unsafe.Pointer(&pid)))
		return pid != 0 && SurecYukseltilmis(pid)
	}
	return "", odakHatasi(yukseltilmis(h), yukseltilmis(OnPlan()))
}

// odakHatasi, one getirilemeyen pencerenin hatasidir. Ondeki pencere
// yukseltilmisse Windows hicbir yolu kabul etmez: yinelemek bosunadir.
func odakHatasi(hedef, onde bool) error {
	switch {
	case hedef:
		return hataYap(protokol.HataYukseltilmis, "pencere yükseltilmiş bir sürecin; ön plana getirilemedi")
	case onde:
		return hataYap(protokol.HataYukseltilmis, "öndeki pencere yükseltilmiş (yönetici) bir sürecin; başka pencere öne getirilemez, kullanıcı istenen pencereye bir kez tıklamalı")
	}
	return ErrOdakAlinamadi
}
