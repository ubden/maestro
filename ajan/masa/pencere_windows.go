//go:build windows && amd64

package masa

import (
	"errors"
	"fmt"
	"io"
	"path/filepath"
	"runtime"
	"sync"
	"sync/atomic"
	"syscall"
	"time"
	"unsafe"

	"github.com/wailsapp/go-webview2/pkg/combridge"
	"github.com/wailsapp/go-webview2/webviewloader"
	"golang.org/x/sys/windows"
)

// Pencere, WebView2 barindiran ust katman penceresidir. Sifir degeri
// kullanilmaz; Yeni ile kurulur.
type Pencere struct {
	ayar    Ayar
	medya   map[string]bool
	ileti   map[string]bool
	gezinti map[string]bool // bos: gezinti kisitlanmaz

	hwnd        uintptr        // yalniz UI is parcacigi yazar
	hwndDis     atomic.Uintptr // diger goroutine'ler icin kopyasi
	yikildi     bool
	isParcacigi atomic.Uint32
	isler       chan func()
	olaylar     chan func()
	bitti       chan struct{}
	kapaniyor   atomic.Bool
	sonHata     atomic.Pointer[error]

	geriMu  sync.Mutex
	iletiFn func(Ileti)
	izinFn  func(IzinIstegi)
	gezFn   func(Gezinti)
	engelFn func(Engel)

	// Tiklanabilir bolgeler (Asama 7.5; bolge_windows.go).
	bolge bolgeIzleyici
	// Is nesnesi (Asama 7.5; isnesnesi_windows.go): tarayici sureci agaci
	// bu surec olunce de kapanir.
	is        *tarayiciIsi
	isBirakFn sync.Once
	isBitti   chan struct{}

	// Yalniz UI is parcacigi.
	hazirlik    chan<- error
	ortam       *comNesne
	denetleyici *comNesne
	gorunum     *comNesne
	comlar      []io.Closer
	cerceveler  []*comNesne // izin olayina abone olunan iframe'ler (ICoreWebView2Frame3)
	cerceveIzin *combridge.ComObject[cerceveIzinIsleyici]
	konum       Konum
	gorunur     bool
	gecirgen    bool
	cokmeSayisi int
}

// Bekleme sureleri.
const (
	kurulumSuresi = 60 * time.Second
	kapanisSuresi = 10 * time.Second
	betikSuresi   = 15 * time.Second
)

var (
	pencereler sync.Map // hwnd -> *Pencere
	olusanlar  sync.Map // is parcacigi kimligi -> *Pencere (CreateWindowEx suresince)

	sinifOnce sync.Once
	sinifHata error
	sinifAdi  = windows.StringToUTF16Ptr("MaestroMasaPenceresi")

	wndProcCagri = windows.NewCallback(wndProc)

	procSetProcessDpiAwarenessContext = user32.NewProc("SetProcessDpiAwarenessContext")
)

// CalismaZamaniSurumu, kurulu WebView2 calisma zamaninin surumudur
// (klasor bossa Evergreen). Kurulu degilse ErrCalismaZamaniYok doner.
func CalismaZamaniSurumu(klasor string) (string, error) {
	s, err := webviewloader.GetAvailableCoreWebView2BrowserVersionString(klasor)
	if err != nil {
		return "", fmt.Errorf("%w (%v)", ErrCalismaZamaniYok, err)
	}
	if s == "" {
		return "", ErrCalismaZamaniYok
	}
	return s, nil
}

// Yeni, pencereyi kurar, WebView2'yi baslatir ve Adres'i yuklemeye baslar;
// WebView2 hazir olunca (sayfa yuklemesi bitmeden) doner. Gizli degilse
// pencere odak calmadan gosterilir.
func Yeni(a Ayar) (*Pencere, error) {
	medya, ileti, err := ayarDenetle(a)
	if err != nil {
		return nil, err
	}
	gezinti, err := kokenKumesi(a.GezintiKokenleri)
	if err != nil {
		return nil, err
	}
	if k, ok := kokenNormal(a.Adres); ok && len(gezinti) > 0 {
		gezinti[k] = true // ilk sayfa (ve cokmede yeniden yukleme) her zaman izinli
	}
	if _, err := CalismaZamaniSurumu(a.TarayiciKlasoru); err != nil {
		return nil, err
	}
	if mutlak, err := filepath.Abs(a.VeriKlasoru); err == nil {
		a.VeriKlasoru = mutlak
	}
	if a.Baslik == "" {
		a.Baslik = "Maestro Masa"
	}
	if a.Yontem == YontemVarsayilan {
		a.Yontem = YontemYonlendirmesiz
	}
	// Tarayici sureci kendi DPI farkindaligini ana surecten alir; surec
	// duzeyinde henuz ayarlanmamissa monitor basina v2 yapilir (zaten
	// ayarlanmissa cagri basarisiz olur, zararsizdir).
	_, _, _ = procSetProcessDpiAwarenessContext.Call(dpiPerMonitorV2)

	p := &Pencere{
		ayar:    a,
		medya:   medya,
		ileti:   ileti,
		gezinti: gezinti,
		isler:   make(chan func(), 64),
		olaylar: make(chan func(), 256),
		bitti:   make(chan struct{}),
		isBitti: make(chan struct{}),
		konum:   a.Konum,
	}
	go p.olayDongusu()
	hazir := make(chan error, 1)
	go p.dongu(hazir)
	select {
	case err := <-hazir:
		if err != nil {
			select {
			case <-p.bitti:
			case <-time.After(kapanisSuresi):
			}
			return nil, err
		}
		return p, nil
	case <-p.bitti:
		if e := p.Hata(); e != nil {
			return nil, e
		}
		return nil, errors.New("masa penceresi kurulurken kapandı")
	case <-time.After(kurulumSuresi):
		_ = p.Kapat()
		return nil, fmt.Errorf("WebView2 %s içinde hazır olmadı", kurulumSuresi)
	}
}

// IletiIsleyici, sayfadan gelen iletileri alacak islevi belirler (nil:
// atilir). Islev ayri bir goroutine'de, iletiler geldigi sirayla cagrilir.
func (p *Pencere) IletiIsleyici(f func(Ileti)) {
	p.geriMu.Lock()
	p.iletiFn = f
	p.geriMu.Unlock()
}

// IzinKaydi, her izin isteginde verilen karari bildirecek islevi belirler.
func (p *Pencere) IzinKaydi(f func(IzinIstegi)) {
	p.geriMu.Lock()
	p.izinFn = f
	p.geriMu.Unlock()
}

// GezintiIsleyici, her sayfa yuklemesinin sonucunu bildirecek islevi belirler.
func (p *Pencere) GezintiIsleyici(f func(Gezinti)) {
	p.geriMu.Lock()
	p.gezFn = f
	p.geriMu.Unlock()
}

// EngelIsleyici, engellenen her gezinti ve yeni pencere istegini bildirecek
// islevi belirler (Ayar.GezintiKokenleri).
func (p *Pencere) EngelIsleyici(f func(Engel)) {
	p.geriMu.Lock()
	p.engelFn = f
	p.geriMu.Unlock()
}

func (p *Pencere) engelBildir(e Engel) {
	p.yaz("%s engellendi: %s", e.Tur, GunlukAdresi(e.Adres))
	p.geriMu.Lock()
	f := p.engelFn
	p.geriMu.Unlock()
	if f != nil {
		p.olayGonder(func() { f(e) })
	}
}

// Goster, pencereyi odak calmadan (etkinlestirmeden) en ustte gosterir.
func (p *Pencere) Goster() error { return p.isle(func() error { return p.goster() }) }

// Gizle, pencereyi gizler; sayfa canli kalir (zamanlayicilar yavaslar).
func (p *Pencere) Gizle() error { return p.isle(func() error { p.gizle(); return nil }) }

// TiklamaGecirgen, acikken pencere fareyi hic almaz (tiklamalar alttaki
// pencereye gider); kapaliyken pencerenin tamami (saydam yerleri dahil)
// tiklamayi alir.
func (p *Pencere) TiklamaGecirgen(acik bool) error {
	return p.isle(func() error { p.gecirgenUygula(acik); return nil })
}

// Konumla, pencerenin yerini ve boyutunu degistirir. Goreli konumlar
// (AltOrta, TamCalismaAlani) ekran ve DPI degisince yeniden hesaplanir.
func (p *Pencere) Konumla(k Konum) error {
	return p.isle(func() error { p.konum = k; return p.yerlestir() })
}

// Dikdortgen, pencerenin su anki hedef dikdortgenidir (fiziksel piksel).
func (p *Pencere) Dikdortgen() (Dikdortgen, error) {
	var d Dikdortgen
	err := p.isle(func() error {
		var r rect
		if ok, _, e := procGetWindowRect.Call(p.hwnd, uintptr(unsafe.Pointer(&r))); ok == 0 {
			return e
		}
		d = Dikdortgen{Sol: int(r.Left), Ust: int(r.Top), Sag: int(r.Right), Alt: int(r.Bottom)}
		return nil
	})
	return d, err
}

// Gonder, sayfaya {"t": t, "veri": veri} iletisini yollar
// (PostWebMessageAsJson; sayfada message olayinin e.data'si nesnedir).
func (p *Pencere) Gonder(t string, veri any) error {
	j, err := iletiKur(t, veri)
	if err != nil {
		return err
	}
	return p.GonderJSON(j)
}

// GonderJSON, hazir JSON metnini sayfaya yollar.
func (p *Pencere) GonderJSON(j string) error {
	return p.isle(func() error {
		if p.gorunum == nil {
			return ErrKapali
		}
		return p.gorunum.metinVer(gorIletiJSONYolla, j, "PostWebMessageAsJson")
	})
}

// Calistir, betigi sayfada calistirir ve sonucunu JSON olarak doner
// (ExecuteScript). IletiIsleyici icinden cagrilabilir; UI is parcacigindan
// cagrilamaz.
func (p *Pencere) Calistir(betik string) (string, error) {
	if p.uiIcinde() {
		return "", errors.New("Calistir UI iş parçacığında beklenemez")
	}
	b := &betikBekleyici{sonuc: make(chan betikSonucu, 1)}
	var c *combridge.ComObject[betikIsleyici]
	err := p.isle(func() error {
		if p.gorunum == nil {
			return ErrKapali
		}
		c = combridge.New[betikIsleyici](b)
		bp, err := windows.UTF16PtrFromString(betik)
		if err != nil {
			return err
		}
		r, _, _ := syscall.SyscallN(p.gorunum.yontem(gorBetikCalistir), uintptr(unsafe.Pointer(p.gorunum)), uintptr(unsafe.Pointer(bp)), c.Ref())
		return hr(r, "ExecuteScript")
	})
	if c != nil {
		defer c.Close()
	}
	if err != nil {
		return "", err
	}
	select {
	case s := <-b.sonuc:
		return s.json, s.err
	case <-p.bitti:
		return "", ErrKapali
	case <-time.After(betikSuresi):
		return "", errors.New("betik zaman aşımı")
	}
}

// AskiyaAl, gizli penceredeki sayfayi askiya alir (ICoreWebView2_3
// TrySuspend: zamanlayicilar durur, bellek azaltilir). Pencere gosterilince
// sayfa kendiliginden surer. Pencere gorunurken hata doner.
func (p *Pencere) AskiyaAl() error {
	if p.uiIcinde() {
		return errors.New("AskiyaAl UI iş parçacığında beklenemez")
	}
	b := &askiBekleyici{sonuc: make(chan error, 1)}
	var c *combridge.ComObject[askiIsleyici]
	err := p.isle(func() error {
		if p.gorunum == nil {
			return ErrKapali
		}
		if p.gorunur {
			return errors.New("askıya almak için önce Gizle")
		}
		g3, err := p.gorunum.queryInterface(&iidGorunum3)
		if err != nil {
			return fmt.Errorf("ICoreWebView2_3 yok: %w", err)
		}
		defer g3.release()
		c = combridge.New[askiIsleyici](b)
		r, _, _ := syscall.SyscallN(g3.yontem(gor3AskiyaAl), uintptr(unsafe.Pointer(g3)), c.Ref())
		return hr(r, "TrySuspend")
	})
	if c != nil {
		defer c.Close()
	}
	if err != nil {
		return err
	}
	select {
	case err := <-b.sonuc:
		return err
	case <-p.bitti:
		return ErrKapali
	case <-time.After(betikSuresi):
		return errors.New("askıya alma zaman aşımı")
	}
}

// Askida, sayfanin askida olup olmadigidir.
func (p *Pencere) Askida() (bool, error) {
	var v int32
	err := p.isle(func() error {
		if p.gorunum == nil {
			return ErrKapali
		}
		g3, err := p.gorunum.queryInterface(&iidGorunum3)
		if err != nil {
			return err
		}
		defer g3.release()
		v, err = g3.sayiAl(gor3Askida, "get_IsSuspended")
		return err
	})
	return v != 0, err
}

// TarayiciPID, WebView2 tarayici surecinin kimligidir (olcum ve tani icin).
func (p *Pencere) TarayiciPID() (uint32, error) {
	var v int32
	err := p.isle(func() error {
		if p.gorunum == nil {
			return ErrKapali
		}
		var e error
		v, e = p.gorunum.sayiAl(gorTarayiciPID, "get_BrowserProcessId")
		return e
	})
	return uint32(v), err
}

// Tutamac, pencerenin HWND'sidir (tani icin; pencere is parcacigi
// disindan yalniz sorgu yapilmalidir).
func (p *Pencere) Tutamac() uintptr { return p.hwndDis.Load() }

// Bitti, pencere kapaninca (Kapat ya da tarayici surecinin olmesi) kapanir.
func (p *Pencere) Bitti() <-chan struct{} { return p.bitti }

// Hata, pencere beklenmedik bicimde kapandiysa nedenidir.
func (p *Pencere) Hata() error {
	if e := p.sonHata.Load(); e != nil {
		return *e
	}
	return nil
}

// Kapat, WebView2'yi ve pencereyi kapatir, ileti dongusunun bitmesini
// bekler. Birden cok kez cagrilabilir.
func (p *Pencere) Kapat() error {
	if p.kapaniyor.CompareAndSwap(false, true) {
		if p.uiIcinde() {
			p.yokEt()
			return nil
		}
		if err := p.isle(func() error { p.yokEt(); return nil }); err != nil && !errors.Is(err, ErrKapali) {
			return err
		}
	}
	if p.uiIcinde() {
		return nil
	}
	select {
	case <-p.bitti:
	case <-time.After(kapanisSuresi):
		return errors.New("masa penceresi zamanında kapanmadı")
	}
	// Tarayici sureci kendiliginden cikar (en cok tarayiciCikisi beklenir);
	// kalan surecler is nesnesiyle sonlandirilir. Kapat donunce bu pencerenin
	// WebView2 surecleri kalmaz (ayni veri klasorlu ikinci pencere yoksa).
	select {
	case <-p.isBitti:
	case <-time.After(tarayiciCikisi + 2*time.Second):
	}
	return nil
}

// uiIcinde, cagiranin pencerenin UI is parcaciginda oldugunu soyler.
// Pencere kapandiktan sonra is parcacigi kimligi baska bir is parcacigina
// verilmis olabilir; o zaman hep false.
func (p *Pencere) uiIcinde() bool {
	select {
	case <-p.bitti:
		return false
	default:
	}
	id := p.isParcacigi.Load()
	return id != 0 && windows.GetCurrentThreadId() == id
}

// isle, f'yi UI is parcaciginda calistirir ve sonucunu doner.
func (p *Pencere) isle(f func() error) error {
	select {
	case <-p.bitti:
		return ErrKapali
	default:
	}
	if p.uiIcinde() {
		return f()
	}
	sonuc := make(chan error, 1)
	select {
	case p.isler <- func() { sonuc <- f() }:
	case <-p.bitti:
		return ErrKapali
	}
	if h := p.hwndDis.Load(); h != 0 {
		postMessage(h, wmIs, 0, 0)
	}
	select {
	case err := <-sonuc:
		return err
	case <-p.bitti:
		return ErrKapali
	}
}

func (p *Pencere) isleriCalistir() {
	for {
		select {
		case f := <-p.isler:
			f()
		default:
			return
		}
	}
}

// olayGonder, geri cagriyi olay goroutine'ine iletir (UI is parcacigini
// bekletmez; kuyruk doluysa atilir).
func (p *Pencere) olayGonder(f func()) {
	select {
	case p.olaylar <- f:
	default:
		p.yaz("olay kuyruğu dolu; bir olay atıldı")
	}
}

func (p *Pencere) olayDongusu() {
	for f := range p.olaylar {
		f()
	}
}

func (p *Pencere) yaz(bicim string, arg ...any) {
	if p.ayar.Gunluk != nil {
		p.ayar.Gunluk.Printf("masa: "+bicim, arg...)
	}
}

// dongu, pencerenin is parcacigidir: kurulum, ileti dongusu, temizlik.
func (p *Pencere) dongu(hazir chan<- error) {
	// Is parcacigi bilerek birakilmaz: goroutine bitince sistem is
	// parcacigi da sonlanir (COM ve pencere durumu baska goroutine'e gecmez).
	runtime.LockOSThread()
	// En son: tarayici surecinin cikmasi beklenir, kalanlar sonlandirilir.
	defer func() { go p.isBirak() }()
	defer close(p.olaylar)
	defer close(p.bitti)
	p.isParcacigi.Store(windows.GetCurrentThreadId())
	if err := coInit(); err != nil {
		hazir <- fmt.Errorf("COM başlatılamadı: %w", err)
		return
	}
	defer procCoUninitialize.Call()
	_, _, _ = procSetThreadDpiAwarenessContext.Call(dpiPerMonitorV2)

	if err := p.pencereKur(); err != nil {
		hazir <- err
		return
	}
	// 0.7.11: pencere acikken gorevin (Maestro) enjekte ettigi tik ve tus masaya ulasmaz (kalkan.go). Pencere
	// haritadan silindikten sonra kapanir (defer: dongu bitince).
	kalkanAc()
	defer kalkanKapat()
	p.hazirlik = hazir
	if err := p.ortamKur(); err != nil {
		p.hazirBildir(err)
	}
	var m msg
	for {
		r, _, _ := procGetMessageW.Call(uintptr(unsafe.Pointer(&m)), 0, 0, 0)
		if int32(r) <= 0 {
			break
		}
		procTranslateMessage.Call(uintptr(unsafe.Pointer(&m)))
		procDispatchMessageW.Call(uintptr(unsafe.Pointer(&m)))
	}
	p.yokEt()
	for _, c := range p.comlar {
		_ = c.Close()
	}
	p.comlar = nil
	pencereler.Delete(p.hwnd)
	if p.hazirlik != nil {
		p.hazirlik <- errors.New("masa penceresi kurulurken kapandı")
		p.hazirlik = nil
	}
}

// hazirBildir, Yeni'nin bekledigi sonucu bir kez yollar; hata varsa
// pencereyi kapatir.
func (p *Pencere) hazirBildir(err error) {
	if p.hazirlik != nil {
		p.hazirlik <- err
		p.hazirlik = nil
	}
	if err != nil {
		p.sonHata.Store(&err)
		p.kapaniyor.Store(true)
		p.yokEt()
	}
}

func sinifKaydet() error {
	sinifOnce.Do(func() {
		ornek, _, _ := procGetModuleHandleW.Call(0)
		imlec, _, _ := procLoadCursorW.Call(0, idcArrow)
		wc := wndClassEx{
			Size:      uint32(unsafe.Sizeof(wndClassEx{})),
			WndProc:   wndProcCagri,
			Instance:  ornek,
			Cursor:    imlec,
			ClassName: sinifAdi,
		}
		if r, _, err := procRegisterClassExW.Call(uintptr(unsafe.Pointer(&wc))); r == 0 {
			sinifHata = fmt.Errorf("pencere sınıfı kaydedilemedi: %w", err)
		}
	})
	return sinifHata
}

func (p *Pencere) pencereKur() error {
	if err := sinifKaydet(); err != nil {
		return err
	}
	ex := uintptr(wsExToolwindow | wsExTopmost | wsExNoActivate)
	switch p.ayar.Yontem {
	case YontemYonlendirmesiz:
		ex |= wsExNoRedirectionBitmap
	case YontemKatmanli:
		ex |= wsExLayered
	}
	r, err := p.hedefDikdortgen()
	if err != nil {
		return fmt.Errorf("çalışma alanı okunamadı: %w", err)
	}
	baslik, _ := windows.UTF16PtrFromString(p.ayar.Baslik)
	ornek, _, _ := procGetModuleHandleW.Call(0)
	tid := windows.GetCurrentThreadId()
	olusanlar.Store(tid, p)
	h, _, cerr := procCreateWindowExW.Call(ex, uintptr(unsafe.Pointer(sinifAdi)), uintptr(unsafe.Pointer(baslik)), wsPopup,
		uintptr(r.Sol), uintptr(r.Ust), uintptr(r.Genislik()), uintptr(r.Yukseklik()), 0, 0, ornek, 0)
	olusanlar.Delete(tid)
	if h == 0 {
		return fmt.Errorf("pencere oluşturulamadı: %w", cerr)
	}
	p.hwnd = h
	p.hwndDis.Store(h)
	pencereler.Store(h, p)
	if ex&wsExLayered != 0 {
		_, _, _ = procSetLayeredWindowAttributes.Call(h, 0, 255, lwaAlpha)
	}
	if p.ayar.Yontem == YontemBulanikArka {
		bolge, _, _ := procCreateRectRgn.Call(0, 0, ^uintptr(0), ^uintptr(0))
		bb := dwmBlurBehind{Flags: dwmBbEnable | dwmBbBlurRegion, Enable: 1, RgnBlur: bolge}
		_, _, _ = procDwmEnableBlurBehindWindow.Call(h, uintptr(unsafe.Pointer(&bb)))
		if bolge != 0 {
			procDeleteObject.Call(bolge)
		}
	}
	// Gosterme/gizlemede DWM gecis canlandirmasi olmasin (aninda gorunsun).
	var evet int32 = 1
	_, _, _ = procDwmSetWindowAttribute.Call(h, dwmwaTransitionsForceDisabled, uintptr(unsafe.Pointer(&evet)), 4)
	return nil
}

func (p *Pencere) ortamKur() error {
	o := &olayIsleyici{p: p}
	err := webviewloader.CreateCoreWebView2EnvironmentWithOptions(o,
		webviewloader.WithBrowserExecutableFolder(p.ayar.TarayiciKlasoru),
		webviewloader.WithUserDataFolder(p.ayar.VeriKlasoru),
		webviewloader.WithAdditionalBrowserArguments(tarayiciArgumanlari(p.ayar.EkArgumanlar)),
		webviewloader.WithLanguage(p.ayar.Dil),
	)
	if err != nil {
		return fmt.Errorf("WebView2 ortamı başlatılamadı: %w", err)
	}
	return nil
}

// yokEt, WebView2'yi ve pencereyi yok eder (UI is parcacigi).
func (p *Pencere) yokEt() {
	p.kapaniyor.Store(true)
	if p.denetleyici != nil {
		syscall.SyscallN(p.denetleyici.yontem(denKapat), uintptr(unsafe.Pointer(p.denetleyici)))
	}
	for _, c := range p.cerceveler {
		c.release()
	}
	p.cerceveler = nil
	p.gorunum.release()
	p.gorunum = nil
	p.denetleyici.release()
	p.denetleyici = nil
	p.ortam.release()
	p.ortam = nil
	if p.hwnd != 0 && !p.yikildi {
		p.yikildi = true
		procDestroyWindow.Call(p.hwnd)
	}
}

func (p *Pencere) goster() error {
	r, err := p.hedefDikdortgen()
	if err != nil {
		return err
	}
	if err := setWindowPos(p.hwnd, hwndTopmost, int32(r.Sol), int32(r.Ust), int32(r.Genislik()), int32(r.Yukseklik()),
		swpNoActivate|swpShowWindow|swpNoOwnerZOrder); err != nil {
		return fmt.Errorf("pencere gösterilemedi: %w", err)
	}
	p.sinirGuncelle()
	if p.denetleyici != nil {
		if err := p.denetleyici.sayiVer(denGorunurVer, 1, "put_IsVisible"); err != nil {
			return err
		}
	}
	p.gorunur = true
	return nil
}

func (p *Pencere) gizle() {
	if p.denetleyici != nil {
		_ = p.denetleyici.sayiVer(denGorunurVer, 0, "put_IsVisible")
	}
	procShowWindow.Call(p.hwnd, swHide)
	p.gorunur = false
}

func (p *Pencere) gecirgenUygula(acik bool) {
	ex := getWindowLongPtr(p.hwnd, gwlExStyle)
	yeni := ex
	if acik {
		yeni |= wsExLayered | wsExTransparent
	} else {
		yeni &^= wsExTransparent
		if p.ayar.Yontem != YontemKatmanli {
			yeni &^= wsExLayered
		}
	}
	if yeni != ex {
		setWindowLongPtr(p.hwnd, gwlExStyle, yeni)
		if yeni&wsExLayered != 0 && ex&wsExLayered == 0 {
			_, _, _ = procSetLayeredWindowAttributes.Call(p.hwnd, 0, 255, lwaAlpha)
		}
		_ = setWindowPos(p.hwnd, 0, 0, 0, 0, 0, swpNoMove|swpNoSize|swpNoZOrder|swpNoActivate|swpFrameChanged)
	}
	p.gecirgen = acik
}

func (p *Pencere) yerlestir() error {
	r, err := p.hedefDikdortgen()
	if err != nil {
		return err
	}
	if err := setWindowPos(p.hwnd, 0, int32(r.Sol), int32(r.Ust), int32(r.Genislik()), int32(r.Yukseklik()),
		swpNoZOrder|swpNoActivate); err != nil {
		return err
	}
	p.sinirGuncelle()
	return nil
}

// sinirGuncelle, WebView'i pencerenin istemci alanina yayar.
func (p *Pencere) sinirGuncelle() {
	if p.denetleyici == nil {
		return
	}
	var r rect
	procGetClientRect.Call(p.hwnd, uintptr(unsafe.Pointer(&r)))
	// RECT 16 bayttir; x64 cagri kuralinda deger olarak gecen buyuk yapi
	// cagiranin kopyasina isaretciyle gecer.
	syscall.SyscallN(p.denetleyici.yontem(denSinirVer), uintptr(unsafe.Pointer(p.denetleyici)), uintptr(unsafe.Pointer(&r)))
}

func (p *Pencere) boya() {
	var ps paintStruct
	hdc, _, _ := procBeginPaint.Call(p.hwnd, uintptr(unsafe.Pointer(&ps)))
	if hdc != 0 && p.ayar.Yontem != YontemYonlendirmesiz {
		// Siyah (GDI alfa 0): bulanik-arka yonteminde saydam gorunur.
		firca, _, _ := procGetStockObject.Call(blackBrush)
		procFillRect.Call(hdc, uintptr(unsafe.Pointer(&ps.Paint)), firca)
	}
	procEndPaint.Call(p.hwnd, uintptr(unsafe.Pointer(&ps)))
}

func pencereBul(h uintptr) *Pencere {
	if v, ok := pencereler.Load(h); ok {
		return v.(*Pencere)
	}
	if v, ok := olusanlar.Load(windows.GetCurrentThreadId()); ok {
		return v.(*Pencere)
	}
	return nil
}

func wndProc(h, m, w, l uintptr) uintptr {
	if p := pencereBul(h); p != nil && p.hwnd == h {
		if r, islendi := p.pencereIletisi(uint32(m), w, l); islendi {
			return r
		}
	}
	r, _, _ := procDefWindowProcW.Call(h, m, w, l)
	return r
}

func (p *Pencere) pencereIletisi(m uint32, w, l uintptr) (sonuc uintptr, islendi bool) {
	defer func() {
		if e := recover(); e != nil {
			p.yaz("pencere iletisi 0x%X işlenirken panik: %v", m, e)
			sonuc, islendi = 0, false
		}
	}()
	switch m {
	case wmIs:
		p.isleriCalistir()
		return 0, true
	case wmEraseBkgnd:
		return 1, true
	case wmPaint:
		p.boya()
		return 0, true
	case wmMouseActivate:
		return maNoActivate, true
	case wmSize:
		p.sinirGuncelle()
		return 0, true
	case wmMove:
		if p.denetleyici != nil {
			syscall.SyscallN(p.denetleyici.yontem(denKonumDegisti), uintptr(unsafe.Pointer(p.denetleyici)))
		}
		return 0, false
	case wmDpiChanged, wmDisplayChange:
		_ = p.yerlestir()
		return 0, true
	case wmSettingChange:
		if w == spiSetWorkArea {
			_ = p.yerlestir()
		}
		return 0, false
	case wmClose:
		if !p.kapaniyor.Load() {
			// Alt+F4 pencereyi kapatmaz, gizler.
			p.gizle()
			return 0, true
		}
		return 0, false
	case wmDestroy:
		procPostQuitMessage.Call(0)
		return 0, true
	}
	return 0, false
}

// olayIsleyici, WebView2 olaylarinin Go karsiligidir (UI is parcacigi).
type olayIsleyici struct{ p *Pencere }

// EnvironmentCompleted, webviewloader'in ortam hazir geri cagrisidir.
func (o *olayIsleyici) EnvironmentCompleted(kod webviewloader.HRESULT, env *webviewloader.ICoreWebView2Environment) webviewloader.HRESULT {
	p := o.p
	if p.kapaniyor.Load() {
		return 0
	}
	if kod < 0 || env == nil {
		p.hazirBildir(fmt.Errorf("WebView2 ortamı kurulamadı: %w", &comHatasi{Islem: "CreateCoreWebView2Environment", Kod: uint32(kod)}))
		return 0
	}
	e := (*comNesne)(unsafe.Pointer(env))
	e.addRef()
	p.ortam = e
	c := combridge.New[denetleyiciIsleyici](o)
	p.comlar = append(p.comlar, c)
	r, _, _ := syscall.SyscallN(e.yontem(ortamDenetleyiciKur), uintptr(unsafe.Pointer(e)), p.hwnd, c.Ref())
	if err := hr(r, "CreateCoreWebView2Controller"); err != nil {
		p.hazirBildir(err)
	}
	return 0
}

func (o *olayIsleyici) denetleyiciHazir(hata uintptr, d *comNesne) uintptr {
	p := o.p
	if p.kapaniyor.Load() {
		return 0
	}
	if err := hr(hata, "CreateCoreWebView2Controller"); err != nil || d == nil {
		if err == nil {
			err = errors.New("WebView2 denetleyicisi boş döndü")
		}
		p.hazirBildir(err)
		return 0
	}
	d.addRef()
	p.denetleyici = d
	if err := p.denetleyiciKur(o); err != nil {
		p.hazirBildir(err)
		return 0
	}
	p.isKur()
	p.hazirBildir(nil)
	return 0
}

// isKur, tarayici surecini ve o ana dek dogmus alt sureclerini "son
// tutamac kapaninca oldur" is nesnesine koyar (UI is parcacigi). Bu surec
// sert sonlandirilsa da (gorev yoneticisi, servisin parcayi oldurmesi)
// WebView2 surecleri kalmaz.
func (p *Pencere) isKur() {
	pid, err := p.gorunum.sayiAl(gorTarayiciPID, "get_BrowserProcessId")
	if err != nil || pid <= 0 {
		p.yaz("tarayıcı süreci okunamadı; iş nesnesi kurulmadı: %v", err)
		return
	}
	is, err := tarayiciIsiAl(uint32(pid))
	if err != nil {
		p.yaz("tarayıcı süreci iş nesnesine konamadı (sert sonlandırmada WebView2 süreçleri kalabilir): %v", err)
		return
	}
	p.is = is
}

// isBirak, pencere kapaninca (dongunun sonunda, ayri goroutine) tarayici
// surecinin cikmasini bekler ve is nesnesinde kalanlari sonlandirir.
func (p *Pencere) isBirak() {
	p.isBirakFn.Do(func() {
		defer close(p.isBitti)
		if p.is != nil {
			p.is.birak(tarayiciCikisi)
		}
	})
}

// Surecler, pencerenin is nesnesindeki surec kimlikleridir (tarayici ve alt
// surecleri; olcum ve sinama icin). Is nesnesi yoksa bos.
func (p *Pencere) Surecler() []uint32 {
	if p.is == nil {
		return nil
	}
	return p.is.surecler()
}

func (p *Pencere) denetleyiciKur(o *olayIsleyici) error {
	d := p.denetleyici
	if d2, err := d.queryInterface(&iidDenetleyici2); err == nil {
		err = d2.sayiVer(den2ArkaPlanVer, renkDegeri(p.ayar.ArkaPlan), "put_DefaultBackgroundColor")
		d2.release()
		if err != nil {
			return err
		}
	} else {
		return fmt.Errorf("saydam arka plan desteklenmiyor (ICoreWebView2Controller2 yok): %w", err)
	}
	w, err := d.nesneAl(denGorunum, "get_CoreWebView2")
	if err != nil {
		return err
	}
	p.gorunum = w
	if err := p.ayarlariUygula(); err != nil {
		return err
	}
	ekle := func(i int, c interface {
		io.Closer
		Ref() uintptr
	}, ne string) error {
		p.comlar = append(p.comlar, c)
		return w.olayEkle(i, c.Ref(), ne)
	}
	if err := ekle(gorIletiGeldi, combridge.New[iletiIsleyici](o), "add_WebMessageReceived"); err != nil {
		return err
	}
	if err := ekle(gorIzinIstendi, combridge.New[izinIsleyici](o), "add_PermissionRequested"); err != nil {
		return err
	}
	if err := ekle(gorGezintiBitti, combridge.New[gezintiIsleyici](o), "add_NavigationCompleted"); err != nil {
		return err
	}
	if err := ekle(gorSurecCoktu, combridge.New[surecIsleyici](o), "add_ProcessFailed"); err != nil {
		return err
	}
	if err := ekle(gorYeniPencere, combridge.New[yeniPencereIsleyici](o), "add_NewWindowRequested"); err != nil {
		return err
	}
	// Gezinti kisiti (Asama 7.5): masa penceresi yalniz kendi kokeninde kalir
	// (oturum cerezi baska bir yerel porta gitmesin).
	if len(p.gezinti) > 0 {
		if err := ekle(gorGezintiBasladi, combridge.New[gezintiBaslangicIsleyici](&gezintiDenetcisi{o: o}), "add_NavigationStarting"); err != nil {
			return err
		}
		if err := ekle(gorCerceveGezintiBasladi, combridge.New[gezintiBaslangicIsleyici](&gezintiDenetcisi{o: o, cerceve: true}), "add_FrameNavigationStarting"); err != nil {
			return err
		}
		// NavigationStarting iptali istegin yola cikmasini her zaman
		// onlemiyor (bu makinede olculdu: iptal edilen gezintinin GET'i yine
		// de sunucuya ulasti). Cerez geri dongu adresine (127.0.0.1) bagli
		// oldugu icin geri dongu adreslerine giden her istek (gezinti ve alt
		// kaynak) tarayicidan cikmadan burada yanitlanir; izinli koken
		// disindakiler 403 alir.
		if err := ekle(gorKaynakIstendi, combridge.New[kaynakIsleyici](o), "add_WebResourceRequested"); err != nil {
			return err
		}
		for _, suzgec := range yerelSuzgecler {
			if err := w.metinSayiVer(gorKaynakSuzgeci, suzgec, kaynakBaglamHepsi, "AddWebResourceRequestedFilter"); err != nil {
				return err
			}
		}
	}
	// Belge betikleri sayfanin kendi betiklerinden once calisir; Navigate'ten
	// once eklenir ki ilk belgede de olsunlar.
	for _, b := range p.ayar.BelgeBetikleri {
		bp, err := windows.UTF16PtrFromString(b)
		if err != nil {
			return fmt.Errorf("belge betiği: %w", err)
		}
		r, _, _ := syscall.SyscallN(w.yontem(gorBetikEkle), uintptr(unsafe.Pointer(w)), uintptr(unsafe.Pointer(bp)), 0)
		if err := hr(r, "AddScriptToExecuteOnDocumentCreated"); err != nil {
			return err
		}
	}
	// iframe izinleri: WebView2, allow="microphone" ile yetki devredilmis
	// bir iframe'in istegini ust duzey olayda UST belgenin kokeniyle
	// bildirir (bu makinede goruldu). Bu yuzden her iframe'in kendi izin
	// olayina abone olunur; orada her istek reddedilir ve islendi
	// isaretlenir (ust duzey olay hic tetiklenmez).
	w4, err := w.queryInterface(&iidGorunum4)
	if err != nil {
		return fmt.Errorf("WebView2 çok eski (ICoreWebView2_4 yok), iframe izinleri denetlenemez: %w", err)
	}
	p.cerceveIzin = combridge.New[cerceveIzinIsleyici](o)
	p.comlar = append(p.comlar, p.cerceveIzin)
	c := combridge.New[cerceveOlustuIsleyici](o)
	p.comlar = append(p.comlar, c)
	err = w4.olayEkle(gor4CerceveOlustu, c.Ref(), "add_FrameCreated")
	w4.release()
	if err != nil {
		return err
	}
	if p.ayar.Gizli {
		if err := d.sayiVer(denGorunurVer, 0, "put_IsVisible"); err != nil {
			return err
		}
	}
	p.sinirGuncelle()
	if err := w.metinVer(gorGit, p.ayar.Adres, "Navigate"); err != nil {
		return err
	}
	// Tiklama gecirgenligi WebView kurulduktan sonra eklenir: WS_EX_LAYERED
	// pencere olusturulurken verilirse saydamlik bozuluyor (bu makinede
	// olculdu); sonradan eklemek saydamligi koruyor.
	if p.ayar.TiklamaGecirgen {
		p.gecirgenUygula(true)
	}
	if !p.ayar.Gizli {
		return p.goster()
	}
	return nil
}

func (p *Pencere) ayarlariUygula() error {
	s, err := p.gorunum.nesneAl(gorAyarlar, "get_Settings")
	if err != nil {
		return err
	}
	defer s.release()
	gel := uintptr(0)
	if p.ayar.GelistiriciAraclari {
		gel = 1
	}
	for _, a := range []struct {
		i  int
		v  uintptr
		ne string
	}{
		{ayarBetikPenceresi, 0, "put_AreDefaultScriptDialogsEnabled"},
		{ayarDurumCubugu, 0, "put_IsStatusBarEnabled"},
		{ayarGelistirici, gel, "put_AreDevToolsEnabled"},
		{ayarSagTikMenusu, gel, "put_AreDefaultContextMenusEnabled"},
		{ayarYakinlastirma, 0, "put_IsZoomControlEnabled"},
		{ayarHataSayfasi, 0, "put_IsBuiltInErrorPageEnabled"},
	} {
		if err := s.sayiVer(a.i, a.v, a.ne); err != nil {
			return err
		}
	}
	if s3, err := s.queryInterface(&iidAyarlar3); err == nil {
		_ = s3.sayiVer(ayar3TarayiciTuslari, gel, "put_AreBrowserAcceleratorKeysEnabled")
		s3.release()
	}
	return nil
}

func (o *olayIsleyici) iletiGeldi(_, arg *comNesne) uintptr {
	p := o.p
	kaynak, err := arg.metinAl(iletiKaynak, "get_Source")
	if err != nil {
		p.yaz("ileti kaynağı okunamadı: %v", err)
		return 0
	}
	koken, ok := kokenNormal(kaynak)
	if !ok || !p.ileti[koken] {
		p.yaz("izinsiz kökenden ileti atıldı: %s", kaynak)
		return 0
	}
	ham, err := arg.metinAl(iletiJSON, "get_WebMessageAsJson")
	if err != nil {
		p.yaz("ileti okunamadı: %v", err)
		return 0
	}
	i := iletiCoz(ham, kaynak)
	p.geriMu.Lock()
	f := p.iletiFn
	p.geriMu.Unlock()
	if f != nil {
		p.olayGonder(func() { f(i) })
	}
	return 0
}

func (o *olayIsleyici) izinIstendi(_, arg *comNesne) uintptr {
	p := o.p
	adres, _ := arg.metinAl(izinAdres, "get_Uri")
	tur, err := arg.sayiAl(izinTurAl, "get_PermissionKind")
	if err != nil {
		tur = int32(IzinBilinmeyen)
	}
	koken, ver := izinKarari(adres, IzinTuru(tur), p.medya, p.ayar.KameraYok, p.ayar.MikrofonYok)
	p.izinYaz(arg, IzinIstegi{Adres: adres, Koken: koken, Tur: IzinTuru(tur), Verildi: ver}, false)
	return 0
}

// izinYaz, karari olay arguman nesnesine yazar (profile kaydetmeden) ve
// kaydi bildirir.
func (p *Pencere) izinYaz(arg *comNesne, k IzinIstegi, islendi bool) {
	durum := uintptr(izinRet)
	if k.Verildi {
		durum = izinIzin
	}
	// Karar profile yazilmasin: yazilirsa sonraki istekler olayi hic
	// tetiklemez ve izin listesi degisse de eski izin surer.
	if a3, err := arg.queryInterface(&iidIzinArg3); err == nil {
		if err := a3.sayiVer(izin3ProfildeVer, 0, "put_SavesInProfile"); err != nil {
			p.yaz("izin profile yazılmasın denemesi başarısız: %v", err)
		}
		a3.release()
	}
	if err := arg.sayiVer(izinDurumVer, durum, "put_State"); err != nil {
		p.yaz("izin kararı yazılamadı: %v", err)
	}
	if islendi {
		if a2, err := arg.queryInterface(&iidIzinArg2); err == nil {
			_ = a2.sayiVer(izin2IslendiVer, 1, "put_Handled")
			a2.release()
		}
	}
	if !k.Verildi {
		ek := ""
		if k.Cerceve {
			ek = " (iframe)"
		}
		p.yaz("izin reddedildi%s: %s %s", ek, k.Tur, k.Adres)
	}
	p.geriMu.Lock()
	f := p.izinFn
	p.geriMu.Unlock()
	if f != nil {
		p.olayGonder(func() { f(k) })
	}
}

func (o *olayIsleyici) cerceveOlustu(_, arg *comNesne) uintptr {
	p := o.p
	c, err := arg.nesneAl(cerceveArgCerceve, "get_Frame")
	if err != nil {
		p.yaz("iframe okunamadı: %v", err)
		return 0
	}
	defer c.release()
	c3, err := c.queryInterface(&iidCerceve3)
	if err != nil {
		p.yaz("iframe izin olayı yok (ICoreWebView2Frame3): %v", err)
		return 0
	}
	if err := c3.olayEkle(cerceve3IzinIstendi, p.cerceveIzin.Ref(), "Frame add_PermissionRequested"); err != nil {
		p.yaz("%v", err)
		c3.release()
		return 0
	}
	p.cerceveler = append(p.cerceveler, c3)
	return 0
}

// cerceveIzinIstendi: iframe'lerden (ve icindekilerden) gelen her izin
// istegi reddedilir; ust belge medyayi kendisi kullanir.
func (o *olayIsleyici) cerceveIzinIstendi(_, arg *comNesne) uintptr {
	p := o.p
	adres, _ := arg.metinAl(izinAdres, "get_Uri")
	tur, err := arg.sayiAl(izinTurAl, "get_PermissionKind")
	if err != nil {
		tur = int32(IzinBilinmeyen)
	}
	koken, _ := kokenNormal(adres)
	p.izinYaz(arg, IzinIstegi{Adres: adres, Koken: koken, Tur: IzinTuru(tur), Verildi: false, Cerceve: true}, true)
	return 0
}

func (o *olayIsleyici) gezintiBitti(_, arg *comNesne) uintptr {
	p := o.p
	b, _ := arg.sayiAl(gezBasarili, "get_IsSuccess")
	h, _ := arg.sayiAl(gezHata, "get_WebErrorStatus")
	g := Gezinti{Basarili: b != 0, HataKodu: int(h)}
	if !g.Basarili {
		p.yaz("sayfa yüklenemedi (WebView2 hata durumu %d): %s", h, kokenAdresi(p.ayar.Adres))
	}
	p.geriMu.Lock()
	f := p.gezFn
	p.geriMu.Unlock()
	if f != nil {
		p.olayGonder(func() { f(g) })
	}
	return 0
}

func (o *olayIsleyici) surecCoktu(_, arg *comNesne) uintptr {
	p := o.p
	tur, _ := arg.sayiAl(surecTur, "get_ProcessFailedKind")
	switch tur {
	case surecTarayiciCikti:
		err := errors.New("WebView2 tarayıcı süreci sonlandı")
		p.yaz("%v; pencere kapatılıyor", err)
		p.sonHata.Store(&err)
		p.kapaniyor.Store(true)
		p.yokEt()
	case surecIcerikCikti, surecIcerikDondu:
		p.cokmeSayisi++
		if p.cokmeSayisi > 5 {
			p.yaz("içerik süreci %d kez çöktü; yeniden yüklenmiyor", p.cokmeSayisi)
			return 0
		}
		p.yaz("içerik süreci çöktü ya da dondu (tür %d); sayfa yeniden yükleniyor", tur)
		if p.gorunum != nil {
			_ = p.gorunum.metinVer(gorGit, p.ayar.Adres, "Navigate")
		}
	default:
		p.yaz("WebView2 yardımcı süreci sonlandı (tür %d)", tur)
	}
	return 0
}

func (o *olayIsleyici) yeniPencereIstendi(_, arg *comNesne) uintptr {
	adres, _ := arg.metinAl(yeniAdres, "get_Uri")
	_ = arg.sayiVer(yeniIslendi, 1, "put_Handled")
	o.p.engelBildir(Engel{Tur: "yeni_pencere", Adres: adres})
	return 0
}

// yerelSuzgecler, WebResourceRequested'in yakaladigi adreslerdir (geri dongu).
var yerelSuzgecler = []string{"http://127.*", "https://127.*", "ws://127.*", "wss://127.*",
	"http://localhost*", "https://localhost*", "http://[::1]*", "https://[::1]*"}

// kaynakIstendi, geri dongu adresine giden istegi denetler: izinli kokene
// gidene dokunulmaz; digerine tarayicidan cikmadan 403 verilir.
func (o *olayIsleyici) kaynakIstendi(_, arg *comNesne) uintptr {
	p := o.p
	ist, err := arg.nesneAl(kaynakArgIstek, "get_Request")
	if err != nil {
		return 0
	}
	adres, err := ist.metinAl(kaynakIstekAdres, "get_Uri")
	ist.release()
	if err == nil && gezintiIzinli(adres, p.gezinti) {
		return 0
	}
	if p.ortam == nil {
		return 0
	}
	neden, _ := windows.UTF16PtrFromString("Forbidden")
	bos, _ := windows.UTF16PtrFromString("")
	var yanit *comNesne
	r, _, _ := syscall.SyscallN(p.ortam.yontem(ortamYanitKur), uintptr(unsafe.Pointer(p.ortam)), 0, 403,
		uintptr(unsafe.Pointer(neden)), uintptr(unsafe.Pointer(bos)), uintptr(unsafe.Pointer(&yanit)))
	if err := hr(r, "CreateWebResourceResponse"); err != nil || yanit == nil {
		p.yaz("yerel istek engellenemedi: %v", err)
		return 0
	}
	r, _, _ = syscall.SyscallN(arg.yontem(kaynakArgYanitVer), uintptr(unsafe.Pointer(arg)), uintptr(unsafe.Pointer(yanit)))
	yanit.release()
	if err := hr(r, "put_Response"); err != nil {
		p.yaz("yerel istek engellenemedi: %v", err)
		return 0
	}
	p.engelBildir(Engel{Tur: "istek", Adres: adres})
	return 0
}

// gezintiDenetcisi, NavigationStarting (ust duzey) ve FrameNavigationStarting
// (iframe) olaylarinin isleyicisidir: izinli kokene gitmeyen gezinti iptal
// edilir.
type gezintiDenetcisi struct {
	o       *olayIsleyici
	cerceve bool
}

func (g *gezintiDenetcisi) gezintiBasladi(_, arg *comNesne) uintptr {
	p := g.o.p
	adres, err := arg.metinAl(gezBasAdres, "get_Uri")
	if err == nil && gezintiIzinli(adres, p.gezinti) {
		return 0
	}
	if err := arg.sayiVer(gezBasIptalVer, 1, "put_Cancel"); err != nil {
		p.yaz("gezinti iptal edilemedi: %v", err)
	}
	tur := "gezinti"
	if g.cerceve {
		tur = "cerceve"
	}
	p.engelBildir(Engel{Tur: tur, Adres: adres})
	return 0
}

type betikSonucu struct {
	json string
	err  error
}

type betikBekleyici struct{ sonuc chan betikSonucu }

func (b *betikBekleyici) betikBitti(hata uintptr, sonuc *uint16) uintptr {
	s := betikSonucu{err: hr(hata, "ExecuteScript")}
	if sonuc != nil {
		s.json = windows.UTF16PtrToString(sonuc)
	}
	select {
	case b.sonuc <- s:
	default:
	}
	return 0
}

type askiBekleyici struct{ sonuc chan error }

func (b *askiBekleyici) askiBitti(hata uintptr, basarili uintptr) uintptr {
	err := hr(hata, "TrySuspend")
	if err == nil && basarili == 0 {
		err = errors.New("WebView2 askıya almayı reddetti")
	}
	select {
	case b.sonuc <- err:
	default:
	}
	return 0
}
