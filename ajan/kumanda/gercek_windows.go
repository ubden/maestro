//go:build windows

package kumanda

import (
	"context"
	"errors"
	"fmt"
	"os/exec"
	"runtime"
	"strconv"
	"strings"
	"syscall"
	"time"
	"unicode/utf16"
	"unsafe"

	"golang.org/x/sys/windows"

	"github.com/ubden/maestro/ajan/ekran"
	"github.com/ubden/maestro/ajan/fare"
	"github.com/ubden/maestro/ajan/klavye"
	"github.com/ubden/maestro/ajan/oge"
	"github.com/ubden/maestro/protokol"
)

// Destekleniyor, bu sistemde gercek arkanin oldugunu soyler.
const Destekleniyor = true

// Gercek, Windows arkasidir: ekran ve pencereler ajan/ekran, fare ajan/fare
// (SendInput, imzali), klavye ajan/klavye, ses Core Audio, pano, kabuk ve
// ShellExecuteEx. Kullanici oturumundaki parcada calismalidir (oturum 0'da
// ekran yoktur).
func Gercek() Arka { return gercek{} }

type gercek struct{}

var (
	wtsapi32  = windows.NewLazySystemDLL("wtsapi32.dll")
	user32    = windows.NewLazySystemDLL("user32.dll")
	kernel32  = windows.NewLazySystemDLL("kernel32.dll")
	ole32     = windows.NewLazySystemDLL("ole32.dll")
	shell32   = windows.NewLazySystemDLL("shell32.dll")
	pWTSQuery = wtsapi32.NewProc("WTSQuerySessionInformationW")

	pOpenInputDesktop           = user32.NewProc("OpenInputDesktop")
	pCloseDesktop               = user32.NewProc("CloseDesktop")
	pGetUserObjectInformationW  = user32.NewProc("GetUserObjectInformationW")
	pOpenClipboard              = user32.NewProc("OpenClipboard")
	pCloseClipboard             = user32.NewProc("CloseClipboard")
	pEmptyClipboard             = user32.NewProc("EmptyClipboard")
	pGetClipboardData           = user32.NewProc("GetClipboardData")
	pSetClipboardData           = user32.NewProc("SetClipboardData")
	pIsClipboardFormatAvailable = user32.NewProc("IsClipboardFormatAvailable")
	pRegisterClassExW           = user32.NewProc("RegisterClassExW")
	pCreateWindowExW            = user32.NewProc("CreateWindowExW")
	pDestroyWindow              = user32.NewProc("DestroyWindow")
	pDefWindowProcW             = user32.NewProc("DefWindowProcW")
	pPostMessageW               = user32.NewProc("PostMessageW")
	pGlobalAlloc                = kernel32.NewProc("GlobalAlloc")
	pGlobalFree                 = kernel32.NewProc("GlobalFree")
	pGlobalLock                 = kernel32.NewProc("GlobalLock")
	pGlobalUnlock               = kernel32.NewProc("GlobalUnlock")
	pGlobalSize                 = kernel32.NewProc("GlobalSize")
	pGetModuleHandleW           = kernel32.NewProc("GetModuleHandleW")
	pCoInitializeEx             = ole32.NewProc("CoInitializeEx")
	pCoUninitialize             = ole32.NewProc("CoUninitialize")
	pCoCreateInstance           = ole32.NewProc("CoCreateInstance")
	pShellExecuteExW            = shell32.NewProc("ShellExecuteExW")
)

// --- oturum ---

func (gercek) Oturum() error {
	var oturum uint32
	if err := windows.ProcessIdToSessionId(windows.GetCurrentProcessId(), &oturum); err != nil {
		return err
	}
	if oturum == 0 {
		return &KilitHatasi{Neden: "oturum 0'da (servis) etkileşimli masaüstü yok"}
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
	if r, _, _ := pWTSQuery.Call(0, uintptr(oturum), 25 /* WTSSessionInfoEx */, uintptr(unsafe.Pointer(&bilgi)), uintptr(unsafe.Pointer(&n))); r != 0 && bilgi != nil {
		durum, bayrak := bilgi.Data.SessionState, bilgi.Data.SessionFlags
		windows.WTSFreeMemory(uintptr(unsafe.Pointer(bilgi)))
		if bayrak == 0 /* WTS_SESSIONSTATE_LOCK */ {
			return &KilitHatasi{Neden: "oturum kilitli"}
		}
		if durum != windows.WTSActive {
			return &KilitHatasi{Neden: "oturum bağlı değil (kullanıcı değiştirildi ya da uzak masaüstü koptu)"}
		}
	}
	// Giris masaustu: kilit ekrani ve UAC "Winlogon" guvenli masaustudur;
	// kullanici ona erisemez (acilamaz) ya da adi Default degildir.
	h, _, e := pOpenInputDesktop.Call(0, 0, 0x0001 /* DESKTOP_READOBJECTS */)
	if h == 0 {
		return &KilitHatasi{Neden: "giriş masaüstü açılamadı (kilit ekranı ya da UAC onayı açık): " + e.Error()}
	}
	defer pCloseDesktop.Call(h)
	var ad [64]uint16
	var gerek uint32
	if r, _, _ := pGetUserObjectInformationW.Call(h, 2 /* UOI_NAME */, uintptr(unsafe.Pointer(&ad[0])), unsafe.Sizeof(ad), uintptr(unsafe.Pointer(&gerek))); r != 0 {
		if s := windows.UTF16ToString(ad[:]); !strings.EqualFold(s, "Default") {
			return &KilitHatasi{Neden: "giriş masaüstü " + s + " (güvenli masaüstü: kilit ekranı ya da UAC)"}
		}
	}
	return nil
}

// --- ekran ve pencereler ---

func (gercek) Monitorler() ([]protokol.Monitor, protokol.Dikdortgen, error) {
	return ekran.Monitorler()
}

func (gercek) Yakala(b protokol.Dikdortgen, imlec bool) (*ekran.Kare, *protokol.Nokta, error) {
	return ekran.Yakala(b, imlec)
}

func (gercek) IzlemeKaresi(b protokol.Dikdortgen) (*ekran.Kare, error) { return ekran.IzlemeKaresi(b) }

func (gercek) Ogeler(ctx context.Context, t string) (oge.Okuma, error) {
	h, err := ekran.TutamacCoz(t)
	if err != nil {
		return oge.Okuma{}, err
	}
	return oge.Oku(ctx, h, t)
}

func (gercek) OgeYap(ctx context.Context, t string, is oge.Is) (oge.Sonuc, error) {
	return oge.Yap(ctx, t, is)
}

func (gercek) Pencereler(hepsi bool, m []protokol.Monitor) ([]protokol.PencereBilgisi, error) {
	return ekran.Pencereler(hepsi, m)
}

func (gercek) PencereOku(t string, m []protokol.Monitor) (protokol.PencereBilgisi, error) {
	h, err := ekran.TutamacCoz(t)
	if err != nil {
		return protokol.PencereBilgisi{}, err
	}
	return ekran.PencereOku(h, m)
}

func (gercek) OnPlan(m []protokol.Monitor) (*protokol.PencereBilgisi, error) {
	h := ekran.OnPlan()
	if h == 0 {
		return nil, nil
	}
	p, err := ekran.PencereOku(h, m)
	if err != nil {
		return nil, err
	}
	return &p, nil
}

func (gercek) NoktadakiPencere(x, y int, m []protokol.Monitor) (*protokol.PencereBilgisi, error) {
	h := ekran.NoktadakiPencere(x, y)
	if h == 0 {
		return nil, nil
	}
	p, err := ekran.PencereOku(h, m)
	if err != nil {
		return nil, err
	}
	return &p, nil
}

func tutamac(t string) (uintptr, error) { return ekran.TutamacCoz(t) }

func (gercek) Goster(t, islem string) error {
	h, err := tutamac(t)
	if err != nil {
		return err
	}
	return ekran.Goster(h, islem)
}

func (gercek) Konumla(t string, r protokol.Dikdortgen) error {
	h, err := tutamac(t)
	if err != nil {
		return err
	}
	return ekran.Konumla(h, r)
}

func (gercek) KapatIste(t string) error {
	h, err := tutamac(t)
	if err != nil {
		return err
	}
	return ekran.KapatIste(h)
}

func (gercek) Odakla(t string, altIzni bool) (string, error) {
	h, err := tutamac(t)
	if err != nil {
		return "", err
	}
	var alt func() error
	if altIzni {
		alt = func() error {
			a, _ := klavye.TusBul("alt")
			return klavye.Gercek().Gonder([]klavye.Olay{{VK: a.VK, Tarama: a.Tarama}, {VK: a.VK, Tarama: a.Tarama, Bayrak: klavye.BayrakBirak}})
		}
	}
	y, err := ekran.Odakla(h, alt)
	return string(y), err
}

func (gercek) FareSurucu() fare.Surucu     { return fare.Gercek() }
func (gercek) KlavyeSurucu() klavye.Surucu { return klavye.Gercek() }

// --- kullanici etkinligi ---

type gercekEtkinlik struct {
	f *fare.Dinleyici
	k *klavye.Dinleyici
}

func (gercek) Etkinlik() (Etkinlik, error) {
	g := &gercekEtkinlik{}
	var hatalar []string
	if f, err := fare.Dinle(fare.DinleyiciAyari{}); err == nil {
		g.f = f
	} else {
		hatalar = append(hatalar, "fare: "+err.Error())
	}
	if k, err := klavye.Dinle(); err == nil {
		g.k = k
	} else {
		hatalar = append(hatalar, "klavye: "+err.Error())
	}
	if g.f == nil && g.k == nil {
		return nil, errors.New(strings.Join(hatalar, "; "))
	}
	return g, nil
}

func (g *gercekEtkinlik) Fare() time.Time {
	if g.f == nil {
		return time.Time{}
	}
	return g.f.SonHarici()
}

func (g *gercekEtkinlik) Klavye() time.Time {
	if g.k == nil {
		return time.Time{}
	}
	return g.k.SonHarici()
}

func (g *gercekEtkinlik) Durdur() {
	if g.f != nil {
		g.f.Durdur()
	}
	if g.k != nil {
		g.k.Durdur()
	}
}

// --- COM ---

// comIsParcacigi, f'yi COM'u baslatilmis kilitli bir is parcaciginda calistirir.
func comIsParcacigi(sta bool, f func() error) error {
	runtime.LockOSThread()
	defer runtime.UnlockOSThread()
	kip := uintptr(0x0) // COINIT_MULTITHREADED
	if sta {
		kip = 0x2 | 0x4 // COINIT_APARTMENTTHREADED | COINIT_DISABLE_OLE1DDE
	}
	r, _, _ := pCoInitializeEx.Call(0, kip)
	if int32(r) >= 0 { // S_OK ya da S_FALSE
		defer pCoUninitialize.Call()
	}
	return f()
}

type comNesne struct{ vtbl unsafe.Pointer }

func (o *comNesne) yontem(i int) uintptr {
	return *(*uintptr)(unsafe.Add(o.vtbl, uintptr(i)*unsafe.Sizeof(uintptr(0))))
}

func (o *comNesne) birak() {
	if o != nil {
		syscall.SyscallN(o.yontem(2), uintptr(unsafe.Pointer(o)))
	}
}

func hr(r uintptr, ne string) error {
	if int32(r) < 0 {
		return fmt.Errorf("%s: HRESULT 0x%08X", ne, uint32(r))
	}
	return nil
}

var (
	clsidShell  = windows.GUID{Data1: 0x13709620, Data2: 0xC279, Data3: 0x11CE, Data4: [8]byte{0xA4, 0x9E, 0x44, 0x45, 0x53, 0x54, 0x00, 0x00}}
	iidDispatch = windows.GUID{Data1: 0x00020400, Data2: 0x0000, Data3: 0x0000, Data4: [8]byte{0xC0, 0, 0, 0, 0, 0, 0, 0x46}}
	iidBos      = windows.GUID{}
)

// shellCagir, Shell.Application nesnesinin bagimsiz degiskensiz yontemini
// adiyla (IDispatch::GetIDsOfNames + Invoke) cagirir.
func shellCagir(yontemAdi string) error {
	return comIsParcacigi(true, func() error {
		var d *comNesne
		if r, _, _ := pCoCreateInstance.Call(uintptr(unsafe.Pointer(&clsidShell)), 0, 0x17 /* CLSCTX_ALL */, uintptr(unsafe.Pointer(&iidDispatch)), uintptr(unsafe.Pointer(&d))); hr(r, "CoCreateInstance(Shell.Application)") != nil || d == nil {
			return hr(r, "CoCreateInstance(Shell.Application)")
		}
		defer d.birak()
		ad, _ := windows.UTF16PtrFromString(yontemAdi)
		adlar := []*uint16{ad}
		var kimlik int32
		if r, _, _ := syscall.SyscallN(d.yontem(5), uintptr(unsafe.Pointer(d)), uintptr(unsafe.Pointer(&iidBos)), uintptr(unsafe.Pointer(&adlar[0])), 1, 0x400, uintptr(unsafe.Pointer(&kimlik))); hr(r, "GetIDsOfNames") != nil {
			return hr(r, "GetIDsOfNames("+yontemAdi+")")
		}
		var param struct {
			Arg, Adli    uintptr
			Sayi, AdliSy uint32
		}
		r, _, _ := syscall.SyscallN(d.yontem(6), uintptr(unsafe.Pointer(d)), uintptr(kimlik), uintptr(unsafe.Pointer(&iidBos)), 0x400, 1 /* DISPATCH_METHOD */, uintptr(unsafe.Pointer(&param)), 0, 0, 0)
		return hr(r, "Invoke("+yontemAdi+")")
	})
}

func (gercek) MasaustuGoster() error { return shellCagir("ToggleDesktop") }

// --- gizli pencere (pano sahibi) ---

var gizliSinif = func() *uint16 { p, _ := windows.UTF16PtrFromString("MaestroKumandaGizli"); return p }()

func gizliPencere() (uintptr, error) {
	ornek, _, _ := pGetModuleHandleW.Call(0)
	wc := struct {
		Boyut, Stil         uint32
		WndProc             uintptr
		SinifEk, PencereEk  int32
		Ornek, Simge, Imlec uintptr
		ArkaPlan            uintptr
		Menu, Sinif         *uint16
		KucukSimge          uintptr
	}{WndProc: pDefWindowProcW.Addr(), Ornek: ornek, Sinif: gizliSinif}
	wc.Boyut = uint32(unsafe.Sizeof(wc))
	pRegisterClassExW.Call(uintptr(unsafe.Pointer(&wc))) // ikinci kez: zaten var, sorun degil
	h, _, e := pCreateWindowExW.Call(0, uintptr(unsafe.Pointer(gizliSinif)), 0, 0x80000000 /* WS_POPUP */, 0, 0, 0, 0, 0, 0, ornek, 0)
	if h == 0 {
		return 0, fmt.Errorf("gizli pencere oluşturulamadı: %v", e)
	}
	return h, nil
}

func panoAc(h uintptr) error {
	for i := 0; i < 20; i++ {
		if r, _, _ := pOpenClipboard.Call(h); r != 0 {
			return nil
		}
		time.Sleep(25 * time.Millisecond)
	}
	return errors.New("pano başka bir uygulamada açık; 0,5 sn içinde açılamadı")
}

const cfUnicodeText = 13

func (gercek) PanoOku() (string, error) {
	runtime.LockOSThread()
	defer runtime.UnlockOSThread()
	if err := panoAc(0); err != nil {
		return "", err
	}
	defer pCloseClipboard.Call()
	if r, _, _ := pIsClipboardFormatAvailable.Call(cfUnicodeText); r == 0 {
		return "", nil
	}
	h, _, _ := pGetClipboardData.Call(cfUnicodeText)
	if h == 0 {
		return "", nil
	}
	p, _, _ := pGlobalLock.Call(h)
	if p == 0 {
		return "", errors.New("pano verisi kilitlenemedi")
	}
	defer pGlobalUnlock.Call(h)
	boyut, _, _ := pGlobalSize.Call(h)
	n := min(int(boyut/2), protokol.EnCokPano+1)
	// p, Windows'un kilitledigi kuresel bellegin adresidir (Go yigini degil).
	birimler := unsafe.Slice(*(**uint16)(unsafe.Pointer(&p)), n)
	for i, b := range birimler {
		if b == 0 {
			birimler = birimler[:i]
			break
		}
	}
	return string(utf16.Decode(birimler)), nil
}

func (gercek) PanoYaz(m string) error {
	runtime.LockOSThread()
	defer runtime.UnlockOSThread()
	birimler, err := windows.UTF16FromString(m)
	if err != nil {
		return fmt.Errorf("metinde NUL karakteri var: %w", err)
	}
	h, err := gizliPencere()
	if err != nil {
		return err
	}
	// Pencere sonda yok edilir: sahibi gecersiz olunca baska uygulamanin
	// EmptyClipboard'u bize (ileti donmeyen pencereye) WM_DESTROYCLIPBOARD
	// yollayip beklemez.
	defer pDestroyWindow.Call(h)
	if err := panoAc(h); err != nil {
		return err
	}
	defer pCloseClipboard.Call()
	pEmptyClipboard.Call()
	g, _, _ := pGlobalAlloc.Call(0x0002 /* GMEM_MOVEABLE */, uintptr(len(birimler)*2))
	if g == 0 {
		return errors.New("pano belleği ayrılamadı")
	}
	p, _, _ := pGlobalLock.Call(g)
	if p == 0 {
		pGlobalFree.Call(g)
		return errors.New("pano belleği kilitlenemedi")
	}
	copy(unsafe.Slice(*(**uint16)(unsafe.Pointer(&p)), len(birimler)), birimler)
	pGlobalUnlock.Call(g)
	if r, _, e := pSetClipboardData.Call(cfUnicodeText, g); r == 0 {
		pGlobalFree.Call(g)
		return fmt.Errorf("SetClipboardData: %v", e)
	}
	return nil
}

// --- ekran gucu, parlaklik, uygulama ---

func (gercek) EkranKapat() error {
	// HWND_BROADCAST'e POST: bekletmez; her pencerenin DefWindowProc'u
	// SC_MONITORPOWER'i isler (2: kapat).
	if r, _, e := pPostMessageW.Call(0xFFFF, 0x0112 /* WM_SYSCOMMAND */, 0xF170 /* SC_MONITORPOWER */, 2); r == 0 {
		return fmt.Errorf("PostMessage(SC_MONITORPOWER): %v", e)
	}
	return nil
}

func powershell(ctx context.Context, betik string) (string, error) {
	ctx, iptal := context.WithTimeout(ctx, 20*time.Second)
	defer iptal()
	c := exec.CommandContext(ctx, "powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", betik)
	c.SysProcAttr = &syscall.SysProcAttr{HideWindow: true, CreationFlags: windows.CREATE_NO_WINDOW}
	out, err := c.CombinedOutput()
	return strings.TrimSpace(string(out)), err
}

func (gercek) Parlaklik(d *int) (int, error) {
	oku := `(Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightness -ErrorAction Stop | Select-Object -First 1).CurrentBrightness`
	betik := oku
	if d != nil {
		betik = fmt.Sprintf(`$m = Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightnessMethods -ErrorAction Stop | Select-Object -First 1; `+
			`Invoke-CimMethod -InputObject $m -MethodName WmiSetBrightness -Arguments @{Timeout=[uint32]0; Brightness=[byte]%d} -ErrorAction Stop | Out-Null; Start-Sleep -Milliseconds 300; %s`, *d, oku)
	}
	out, err := powershell(context.Background(), betik)
	if err != nil {
		return 0, fmt.Errorf("parlaklık denetimi yok ya da okunamadı (yalnız dizüstü dahili ekranında; dış ekran DDC/CI desteklenmiyor): %s", ilkSatir(out))
	}
	v, err := strconv.Atoi(ilkSatir(out))
	if err != nil {
		return 0, fmt.Errorf("parlaklık okunamadı: %q", ilkSatir(out))
	}
	return v, nil
}

func ilkSatir(s string) string {
	s = strings.TrimSpace(s)
	if i := strings.IndexAny(s, "\r\n"); i >= 0 {
		s = s[:i]
	}
	if r := []rune(s); len(r) > 200 {
		s = string(r[:200])
	}
	return s
}

type shellExecuteInfo struct {
	Boyut        uint32
	Maske        uint32
	Hwnd         uintptr
	Fiil         *uint16
	Dosya        *uint16
	Parametre    *uint16
	Dizin        *uint16
	Goster       int32
	OrnekUyg     uintptr
	IDListe      uintptr
	Sinif        *uint16
	SinifAnahtar uintptr
	KisayolTusu  uint32
	SimgeMonitor uintptr
	Surec        uintptr
}

func (gercek) UygulamaAc(hedef, arg string) (uint32, error) {
	var pid uint32
	err := comIsParcacigi(true, func() error {
		fiil, _ := windows.UTF16PtrFromString("open")
		dosya, err := windows.UTF16PtrFromString(hedef)
		if err != nil {
			return err
		}
		si := shellExecuteInfo{Maske: 0x40 | 0x400 /* SEE_MASK_NOCLOSEPROCESS | SEE_MASK_FLAG_NO_UI */, Fiil: fiil, Dosya: dosya, Goster: 1 /* SW_SHOWNORMAL */}
		if arg != "" {
			if si.Parametre, err = windows.UTF16PtrFromString(arg); err != nil {
				return err
			}
		}
		si.Boyut = uint32(unsafe.Sizeof(si))
		if r, _, e := pShellExecuteExW.Call(uintptr(unsafe.Pointer(&si))); r == 0 {
			return fmt.Errorf("ShellExecuteEx(%s): %v", hedef, e)
		}
		if si.Surec != 0 {
			pid, _ = windows.GetProcessId(windows.Handle(si.Surec))
			windows.CloseHandle(windows.Handle(si.Surec))
		}
		return nil
	})
	return pid, err
}
