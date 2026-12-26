//go:build windows && amd64

package masa

import (
	"fmt"
	"syscall"
	"unsafe"

	"github.com/wailsapp/go-webview2/pkg/combridge"
	"golang.org/x/sys/windows"
)

// Bu dosya WebView2 COM arayuzlerinin ince istemci katmanidir. Yontem
// siralari resmi WebView2.h'den (SDK 1.0.3179.45, C vtable tanimlari)
// alinmistir; ICoreWebView2* arayuzleri yalniz sona eklenerek buyur, bu
// yuzden siralar eski ve yeni calisma zamanlarinda aynidir.
//
// COM nesneleri Go'da *comNesne ile tutulur; yontem cagrilari
// syscall.SyscallN ile dogrudan yapilir (isaretci donusumu cagri ifadesinin
// icinde kalsin diye yardimci sarmalayici yoktur). Go'da yazilan geri cagri
// nesneleri (olay isleyicileri) baglayicinin combridge paketiyle kurulur.

// comNesne, bir COM arayuz isaretcisinin gosterdigi yerdir: ilk alan vtable.
type comNesne struct{ vtbl unsafe.Pointer }

// yontem, vtable'daki i. yontemin adresidir.
func (o *comNesne) yontem(i int) uintptr {
	return *(*uintptr)(unsafe.Add(o.vtbl, uintptr(i)*unsafe.Sizeof(uintptr(0))))
}

func (o *comNesne) addRef() {
	syscall.SyscallN(o.yontem(1), uintptr(unsafe.Pointer(o)))
}

func (o *comNesne) release() {
	if o != nil {
		syscall.SyscallN(o.yontem(2), uintptr(unsafe.Pointer(o)))
	}
}

func (o *comNesne) queryInterface(iid *windows.GUID) (*comNesne, error) {
	var p *comNesne
	r, _, _ := syscall.SyscallN(o.yontem(0), uintptr(unsafe.Pointer(o)), uintptr(unsafe.Pointer(iid)), uintptr(unsafe.Pointer(&p)))
	if err := hr(r, "QueryInterface"); err != nil {
		return nil, err
	}
	return p, nil
}

// metinAl, LPWSTR donduren bir okuyucuyu cagirir ve bellegi birakir.
func (o *comNesne) metinAl(i int, ne string) (string, error) {
	var p *uint16
	r, _, _ := syscall.SyscallN(o.yontem(i), uintptr(unsafe.Pointer(o)), uintptr(unsafe.Pointer(&p)))
	if err := hr(r, ne); err != nil {
		return "", err
	}
	if p == nil {
		return "", nil
	}
	defer windows.CoTaskMemFree(unsafe.Pointer(p))
	return windows.UTF16PtrToString(p), nil
}

// metinVer, LPCWSTR alan bir yontemi cagirir.
func (o *comNesne) metinVer(i int, s, ne string) error {
	p, err := windows.UTF16PtrFromString(s)
	if err != nil {
		return err
	}
	r, _, _ := syscall.SyscallN(o.yontem(i), uintptr(unsafe.Pointer(o)), uintptr(unsafe.Pointer(p)))
	return hr(r, ne)
}

// metinSayiVer, (LPCWSTR, tamsayi) alan bir yontemi cagirir.
func (o *comNesne) metinSayiVer(i int, s string, v uintptr, ne string) error {
	p, err := windows.UTF16PtrFromString(s)
	if err != nil {
		return err
	}
	r, _, _ := syscall.SyscallN(o.yontem(i), uintptr(unsafe.Pointer(o)), uintptr(unsafe.Pointer(p)), v)
	return hr(r, ne)
}

// sayiVer, BOOL ya da tamsayi alan bir yontemi cagirir.
func (o *comNesne) sayiVer(i int, v uintptr, ne string) error {
	r, _, _ := syscall.SyscallN(o.yontem(i), uintptr(unsafe.Pointer(o)), v)
	return hr(r, ne)
}

// sayiAl, BOOL/INT32/enum donduren bir okuyucuyu cagirir.
func (o *comNesne) sayiAl(i int, ne string) (int32, error) {
	var v int32
	r, _, _ := syscall.SyscallN(o.yontem(i), uintptr(unsafe.Pointer(o)), uintptr(unsafe.Pointer(&v)))
	return v, hr(r, ne)
}

// nesneAl, arayuz donduren bir okuyucuyu cagirir (donen nesnenin bir
// basvurusu cagirana aittir).
func (o *comNesne) nesneAl(i int, ne string) (*comNesne, error) {
	var p *comNesne
	r, _, _ := syscall.SyscallN(o.yontem(i), uintptr(unsafe.Pointer(o)), uintptr(unsafe.Pointer(&p)))
	if err := hr(r, ne); err != nil {
		return nil, err
	}
	if p == nil {
		return nil, fmt.Errorf("%s: boş arayüz döndü", ne)
	}
	return p, nil
}

// olayEkle, add_X(handler, &token) yontemini cagirir.
func (o *comNesne) olayEkle(i int, isleyici uintptr, ne string) error {
	var belirtec int64
	r, _, _ := syscall.SyscallN(o.yontem(i), uintptr(unsafe.Pointer(o)), isleyici, uintptr(unsafe.Pointer(&belirtec)))
	return hr(r, ne)
}

// comHatasi, basarisiz HRESULT'tur.
type comHatasi struct {
	Islem string
	Kod   uint32
}

func (h *comHatasi) Error() string {
	return fmt.Sprintf("%s başarısız: HRESULT 0x%08X (%s)", h.Islem, h.Kod, syscall.Errno(h.Kod).Error())
}

func hr(r uintptr, ne string) error {
	if int32(r) < 0 {
		return &comHatasi{Islem: ne, Kod: uint32(r)}
	}
	return nil
}

// Arayuz kimlikleri (WebView2.h).
var (
	iidDenetleyici2 = windows.GUID{Data1: 0xc979903e, Data2: 0xd4ca, Data3: 0x4228, Data4: [8]byte{0x92, 0xeb, 0x47, 0xee, 0x3f, 0xa9, 0x6e, 0xab}}
	iidGorunum3     = windows.GUID{Data1: 0xA0D6DF20, Data2: 0x3B92, Data3: 0x416D, Data4: [8]byte{0xAA, 0x0C, 0x43, 0x7A, 0x9C, 0x72, 0x78, 0x57}}
	iidAyarlar3     = windows.GUID{Data1: 0xfdb5ab74, Data2: 0xaf33, Data3: 0x4854, Data4: [8]byte{0x84, 0xf0, 0x0a, 0x63, 0x1d, 0xeb, 0x5e, 0xba}}
	iidGorunum4     = windows.GUID{Data1: 0x20d02d59, Data2: 0x6df2, Data3: 0x42dc, Data4: [8]byte{0xbd, 0x06, 0xf9, 0x8a, 0x69, 0x4b, 0x13, 0x02}}
	iidCerceve3     = windows.GUID{Data1: 0xb50d82cc, Data2: 0xcc28, Data3: 0x481d, Data4: [8]byte{0x96, 0x14, 0xcb, 0x04, 0x88, 0x95, 0xe6, 0xa0}}
	iidIzinArg2     = windows.GUID{Data1: 0x74d7127f, Data2: 0x9de6, Data3: 0x4200, Data4: [8]byte{0x87, 0x34, 0x42, 0xd6, 0xfb, 0x4f, 0xf7, 0x41}}
	iidIzinArg3     = windows.GUID{Data1: 0xe61670bc, Data2: 0x3dce, Data3: 0x4177, Data4: [8]byte{0x86, 0xd2, 0xc6, 0x29, 0xae, 0x3c, 0xb6, 0xac}}
)

// Vtable siralari (WebView2.h, C tanimlari; 0-2 IUnknown).
const (
	// ICoreWebView2Environment
	ortamDenetleyiciKur = 3 // CreateCoreWebView2Controller
	ortamYanitKur       = 4 // CreateWebResourceResponse
	ortamSurum          = 5 // get_BrowserVersionString

	// ICoreWebView2Controller (+2)
	denGorunurVer   = 4  // put_IsVisible
	denSinirVer     = 6  // put_Bounds
	denKonumDegisti = 23 // NotifyParentWindowPositionChanged
	denKapat        = 24 // Close
	denGorunum      = 25 // get_CoreWebView2
	den2ArkaPlanVer = 27 // ICoreWebView2Controller2::put_DefaultBackgroundColor

	// ICoreWebView2 (+_2, _3)
	gorAyarlar               = 3  // get_Settings
	gorGit                   = 5  // Navigate
	gorGezintiBasladi        = 7  // add_NavigationStarting
	gorGezintiBitti          = 15 // add_NavigationCompleted
	gorCerceveGezintiBasladi = 17 // add_FrameNavigationStarting
	gorIzinIstendi           = 23 // add_PermissionRequested
	gorSurecCoktu            = 25 // add_ProcessFailed
	gorBetikEkle             = 27 // AddScriptToExecuteOnDocumentCreated
	gorBetikCalistir         = 29 // ExecuteScript
	gorIletiJSONYolla        = 32 // PostWebMessageAsJson
	gorIletiGeldi            = 34 // add_WebMessageReceived
	gorTarayiciPID           = 37 // get_BrowserProcessId
	gorYeniPencere           = 44 // add_NewWindowRequested
	gorKaynakIstendi         = 55 // add_WebResourceRequested
	gorKaynakSuzgeci         = 57 // AddWebResourceRequestedFilter
	gor3AskiyaAl             = 68 // ICoreWebView2_3::TrySuspend
	gor3Askida               = 70 // ICoreWebView2_3::get_IsSuspended
	gor4CerceveOlustu        = 73 // ICoreWebView2_4::add_FrameCreated

	// ICoreWebView2FrameCreatedEventArgs
	cerceveArgCerceve = 3 // get_Frame
	// ICoreWebView2Frame3
	cerceve3IzinIstendi = 24 // add_PermissionRequested

	// ICoreWebView2PermissionRequestedEventArgs2/3
	izin2IslendiVer  = 10 // put_Handled
	izin3ProfildeVer = 12 // put_SavesInProfile

	// ICoreWebView2Settings (+3)
	ayarBetikPenceresi   = 8  // put_AreDefaultScriptDialogsEnabled
	ayarDurumCubugu      = 10 // put_IsStatusBarEnabled
	ayarGelistirici      = 12 // put_AreDevToolsEnabled
	ayarSagTikMenusu     = 14 // put_AreDefaultContextMenusEnabled
	ayarYakinlastirma    = 18 // put_IsZoomControlEnabled
	ayarHataSayfasi      = 20 // put_IsBuiltInErrorPageEnabled
	ayar3TarayiciTuslari = 24 // ICoreWebView2Settings3::put_AreBrowserAcceleratorKeysEnabled

	// ICoreWebView2PermissionRequestedEventArgs
	izinAdres    = 3 // get_Uri
	izinTurAl    = 4 // get_PermissionKind
	izinDurumVer = 7 // put_State

	// ICoreWebView2WebMessageReceivedEventArgs
	iletiKaynak = 3 // get_Source
	iletiJSON   = 4 // get_WebMessageAsJson

	// ICoreWebView2NavigationCompletedEventArgs
	gezBasarili = 3 // get_IsSuccess
	gezHata     = 4 // get_WebErrorStatus

	// ICoreWebView2WebResourceRequestedEventArgs / ICoreWebView2WebResourceRequest
	kaynakArgIstek    = 3 // get_Request
	kaynakArgYanitVer = 5 // put_Response
	kaynakIstekAdres  = 3 // get_Uri
	kaynakBaglamHepsi = 0 // COREWEBVIEW2_WEB_RESOURCE_CONTEXT_ALL

	// ICoreWebView2NavigationStartingEventArgs
	gezBasAdres    = 3 // get_Uri
	gezBasIptalVer = 8 // put_Cancel

	// ICoreWebView2ProcessFailedEventArgs
	surecTur = 3 // get_ProcessFailedKind

	// ICoreWebView2NewWindowRequestedEventArgs
	yeniAdres   = 3 // get_Uri
	yeniIslendi = 6 // put_Handled
)

// COREWEBVIEW2_PERMISSION_STATE
const (
	izinIzin = 1
	izinRet  = 2
)

// COREWEBVIEW2_PROCESS_FAILED_KIND
const (
	surecTarayiciCikti = 0
	surecIcerikCikti   = 1
	surecIcerikDondu   = 2
)

// Go'da yazilan geri cagri nesneleri. Her arayuz combridge'e GUID'i ve
// Invoke tramplenleriyle kaydedilir; Resolve, cagrilan nesnenin Go
// karsiligini bulur.

type denetleyiciIsleyici interface {
	combridge.IUnknown
	denetleyiciHazir(hata uintptr, d *comNesne) uintptr
}

type iletiIsleyici interface {
	combridge.IUnknown
	iletiGeldi(gonderen, arg *comNesne) uintptr
}

type izinIsleyici interface {
	combridge.IUnknown
	izinIstendi(gonderen, arg *comNesne) uintptr
}

type cerceveOlustuIsleyici interface {
	combridge.IUnknown
	cerceveOlustu(gonderen, arg *comNesne) uintptr
}

type cerceveIzinIsleyici interface {
	combridge.IUnknown
	cerceveIzinIstendi(cerceve, arg *comNesne) uintptr
}

type gezintiIsleyici interface {
	combridge.IUnknown
	gezintiBitti(gonderen, arg *comNesne) uintptr
}

type surecIsleyici interface {
	combridge.IUnknown
	surecCoktu(gonderen, arg *comNesne) uintptr
}

type yeniPencereIsleyici interface {
	combridge.IUnknown
	yeniPencereIstendi(gonderen, arg *comNesne) uintptr
}

// kaynakIsleyici, ICoreWebView2WebResourceRequestedEventHandler'dir.
type kaynakIsleyici interface {
	combridge.IUnknown
	kaynakIstendi(gonderen, arg *comNesne) uintptr
}

// gezintiBaslangicIsleyici, ICoreWebView2NavigationStartingEventHandler'dir
// (add_NavigationStarting ve add_FrameNavigationStarting ayni turu alir).
type gezintiBaslangicIsleyici interface {
	combridge.IUnknown
	gezintiBasladi(gonderen, arg *comNesne) uintptr
}

type betikIsleyici interface {
	combridge.IUnknown
	betikBitti(hata uintptr, sonuc *uint16) uintptr
}

type askiIsleyici interface {
	combridge.IUnknown
	askiBitti(hata uintptr, basarili uintptr) uintptr
}

func init() {
	combridge.RegisterVTable[combridge.IUnknown, denetleyiciIsleyici]("{6c4819f3-c9b7-4260-8127-c9f5bde7f68c}",
		func(this uintptr, hata uintptr, d *comNesne) uintptr {
			return combridge.Resolve[denetleyiciIsleyici](this).denetleyiciHazir(hata, d)
		})
	combridge.RegisterVTable[combridge.IUnknown, iletiIsleyici]("{57213f19-00e6-49fa-8e07-898ea01ecbd2}",
		func(this uintptr, g, a *comNesne) uintptr {
			return combridge.Resolve[iletiIsleyici](this).iletiGeldi(g, a)
		})
	combridge.RegisterVTable[combridge.IUnknown, izinIsleyici]("{15e1c6a3-c72a-4df3-91d7-d097fbec6bfd}",
		func(this uintptr, g, a *comNesne) uintptr {
			return combridge.Resolve[izinIsleyici](this).izinIstendi(g, a)
		})
	combridge.RegisterVTable[combridge.IUnknown, cerceveOlustuIsleyici]("{38059770-9baa-11eb-a8b3-0242ac130003}",
		func(this uintptr, g, a *comNesne) uintptr {
			return combridge.Resolve[cerceveOlustuIsleyici](this).cerceveOlustu(g, a)
		})
	combridge.RegisterVTable[combridge.IUnknown, cerceveIzinIsleyici]("{845d0edd-8bd8-429b-9915-4821789f23e9}",
		func(this uintptr, c, a *comNesne) uintptr {
			return combridge.Resolve[cerceveIzinIsleyici](this).cerceveIzinIstendi(c, a)
		})
	combridge.RegisterVTable[combridge.IUnknown, gezintiIsleyici]("{d33a35bf-1c49-4f98-93ab-006e0533fe1c}",
		func(this uintptr, g, a *comNesne) uintptr {
			return combridge.Resolve[gezintiIsleyici](this).gezintiBitti(g, a)
		})
	combridge.RegisterVTable[combridge.IUnknown, surecIsleyici]("{79e0aea4-990b-42d9-aa1d-0fcc2e5bc7f1}",
		func(this uintptr, g, a *comNesne) uintptr {
			return combridge.Resolve[surecIsleyici](this).surecCoktu(g, a)
		})
	combridge.RegisterVTable[combridge.IUnknown, yeniPencereIsleyici]("{d4c185fe-c81c-4989-97af-2d3fa7ab5651}",
		func(this uintptr, g, a *comNesne) uintptr {
			return combridge.Resolve[yeniPencereIsleyici](this).yeniPencereIstendi(g, a)
		})
	combridge.RegisterVTable[combridge.IUnknown, kaynakIsleyici]("{ab00b74c-15f1-4646-80e8-e76341d25d71}",
		func(this uintptr, g, a *comNesne) uintptr {
			return combridge.Resolve[kaynakIsleyici](this).kaynakIstendi(g, a)
		})
	combridge.RegisterVTable[combridge.IUnknown, gezintiBaslangicIsleyici]("{9adbe429-f36d-432b-9ddc-f8881fbd76e3}",
		func(this uintptr, g, a *comNesne) uintptr {
			return combridge.Resolve[gezintiBaslangicIsleyici](this).gezintiBasladi(g, a)
		})
	combridge.RegisterVTable[combridge.IUnknown, betikIsleyici]("{49511172-cc67-4bca-9923-137112f4c4cc}",
		func(this uintptr, hata uintptr, sonuc *uint16) uintptr {
			return combridge.Resolve[betikIsleyici](this).betikBitti(hata, sonuc)
		})
	combridge.RegisterVTable[combridge.IUnknown, askiIsleyici]("{00f206a7-9d17-4605-91f6-4e8e4de192e3}",
		func(this uintptr, hata uintptr, basarili uintptr) uintptr {
			return combridge.Resolve[askiIsleyici](this).askiBitti(hata, basarili)
		})
}

// renkDegeri, COREWEBVIEW2_COLOR'un deger olarak (4 bayt, A en dusuk bayt)
// gecirilen bicimidir. WebView2 yalniz A=0 ya da A=255 kabul eder.
func renkDegeri(r Renk) uintptr {
	a := r.A
	if a != 0 {
		a = 255
	}
	return uintptr(uint32(a) | uint32(r.R)<<8 | uint32(r.G)<<16 | uint32(r.B)<<24)
}
