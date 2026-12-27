//go:build windows && amd64

package oge

// UI Automation istemcisi (IUIAutomation, UIAutomationCore.dll). Yontem
// siralari ve kimlikler o kitapligin kendi tur kitapligindan okunmustur.
//
// Butun cagrilar tek, kilitli bir is parcaciginda (MTA) yapilir ve o parcacik
// yasadikca oge isaretcileri gecerli kalir: is yaparken agac yeniden
// okunmaz, yalniz o oge tazelenir. Uygulama yanit vermezse cagri islemSuresi
// sonunda doner (IUIAutomation2); o da olmazsa parcacik birakilir, yenisi
// kurulur (en cok enCokTakilan kez).

import (
	"context"
	"errors"
	"fmt"
	"runtime"
	"strings"
	"sync"
	"sync/atomic"
	"syscall"
	"time"
	"unsafe"

	"golang.org/x/sys/windows"

	"github.com/ubden/maestro/protokol"
)

// Destekleniyor, bu sistemde oge okunabildigini soyler.
const Destekleniyor = true

const (
	baglantiSuresi = 1500 // ms
	islemSuresi    = 8000 // ms
	enCokTakilan   = 3
	enCokDonmeyen  = 8                       // ayni anda donmemis basma (kutu acik bekleyen programlar)
	basSabri       = 1500 * time.Millisecond // bundan uzun suren basma cagirana birakilir (Sonuc.Suren)
	saklananPencer = 8
)

// okumaSuresi, bir pencerenin tek seferde okunmasina taninan en uzun suredir.
// Eski denetimli buyuk pencere (Outlook, 414 oge) yogun bilgisayarda 9-16 sn,
// bir kez 26 sn surdu; ozellik azaltmak ya da kosut okumak kisaltmiyor.
const okumaSuresi = 45 * time.Second

var cagriSuresi = 25 * time.Second // sinama kisaltir

var (
	ole32    = windows.NewLazySystemDLL("ole32.dll")
	oleaut32 = windows.NewLazySystemDLL("oleaut32.dll")

	pCoInitializeEx   = ole32.NewProc("CoInitializeEx")
	pCoUninitialize   = ole32.NewProc("CoUninitialize")
	pCoCreateInstance = ole32.NewProc("CoCreateInstance")
	pSysFreeString    = oleaut32.NewProc("SysFreeString")
	pSysAllocStrLen   = oleaut32.NewProc("SysAllocStringLen")
	pSafeArrayDestroy = oleaut32.NewProc("SafeArrayDestroy")
	pVariantClear     = oleaut32.NewProc("VariantClear")
	pPostMessageW     = windows.NewLazySystemDLL("user32.dll").NewProc("PostMessageW")

	clsidCUIAutomation8 = windows.GUID{Data1: 0xe22ad333, Data2: 0xb25f, Data3: 0x460c, Data4: [8]byte{0x83, 0xd0, 0x05, 0x81, 0x10, 0x73, 0x95, 0xc9}}
	iidIUIAutomation2   = windows.GUID{Data1: 0x34723aff, Data2: 0x0c9d, Data3: 0x49d0, Data4: [8]byte{0x98, 0x96, 0x7a, 0xb5, 0x2d, 0xf8, 0xcd, 0x8a}}
)

// Vtable siralari (0-2 IUnknown).
const (
	uiaElementFromHandleBuildCache = 10
	uiaCreateCacheRequest          = 20
	uiaPutAutoSetFocus             = 59
	uiaPutConnectionTimeout        = 61
	uiaPutTransactionTimeout       = 63

	istekAddProperty  = 3
	istekAddPattern   = 4
	istekPutTreeScope = 7

	ogeSetFocus            = 3
	ogeGetRuntimeId        = 4
	ogeBuildUpdatedCache   = 9
	ogeGetCachedProperty   = 12
	ogeGetCurrentPattern   = 16
	ogeGetCachedChildren   = 19
	ogeCachedControlType   = 53
	ogeCachedName          = 55
	ogeCachedHasFocus      = 58
	ogeCachedFocusable     = 59
	ogeCachedIsEnabled     = 60
	ogeCachedAutomationId  = 61
	ogeCachedClassName     = 62
	ogeCachedIsPassword    = 67
	ogeCachedWindowHandle  = 68
	ogeCachedIsOffscreen   = 70
	ogeCachedFrameworkID   = 72
	ogeCachedBoundingRect  = 75
	diziUzunluk            = 3
	diziOge                = 4
	kalipBas               = 3 // Invoke, Toggle, Select, Expand, SetValue, ScrollIntoView
	kalipKapat             = 4 // Collapse
	degerCurrentValue      = 4
	treeScopeElement       = 1
	treeScopeSubtree       = 7
	kalipKimligiInvoke     = 10000
	kalipKimligiValue      = 10002
	kalipKimligiExpand     = 10005
	kalipKimligiSecim      = 10010
	kalipKimligiToggle     = 10015
	kalipKimligiScrollItem = 10017

	ozAcilirVar     = 30028
	ozBasVar        = 30031
	ozKaydirVar     = 30035
	ozSecimVar      = 30036
	ozIsaretVar     = 30041
	ozDegerVar      = 30043
	ozSaltOkunur    = 30046
	ozAcilirDurumu  = 30070
	ozSecili        = 30079
	ozIsaretDurumu  = 30086
	hrOgeYok        = 0x80040201 // UIA_E_ELEMENTNOTAVAILABLE
	hrOgeKapali     = 0x80040200 // UIA_E_ELEMENTNOTENABLED
	hrZamanAsimi    = 0x80131505 // UIA_E_TIMEOUT
	hrBaglantiKoptu = 0x80010108 // RPC_E_DISCONNECTED
	hrSunucuYok     = 0x800706BA // RPC_S_SERVER_UNAVAILABLE
)

// Onbellege alinan ozellikler. Deger (30045) bilerek burada degildir: parola
// alanindan hic istenmesin diye sonradan, yalniz DegerOkunur ogelerden okunur.
var onbellekOzellikleri = []int{30001, 30003, 30005, 30008, 30009, 30010, 30011, 30019, 30022,
	ozAcilirVar, ozBasVar, ozKaydirVar, ozSecimVar, ozIsaretVar, ozDegerVar, ozSaltOkunur, ozAcilirDurumu, ozSecili, ozIsaretDurumu}

// basmaOzellikleri, yalniz is yapilmadan once okunan sinif, pencere ve cerceve
// kimligidir (basma yolunu secer).
var basmaOzellikleri = []int{30012, 30020, 30024}

type nesne struct{ vtbl unsafe.Pointer }

func (o *nesne) yontem(i int) uintptr {
	return *(*uintptr)(unsafe.Add(o.vtbl, uintptr(i)*unsafe.Sizeof(uintptr(0))))
}

func (o *nesne) birak() {
	if o != nil {
		syscall.SyscallN(o.yontem(2), uintptr(unsafe.Pointer(o)))
	}
}

func hr(r uintptr, ne string) error {
	if int32(r) >= 0 {
		return nil
	}
	switch uint32(r) {
	case hrOgeYok, hrBaglantiKoptu, hrSunucuYok:
		return fmt.Errorf("%w (%s)", ErrYok, ne)
	case hrOgeKapali:
		return ErrKapali
	case hrZamanAsimi:
		return fmt.Errorf("%w (%s)", ErrYanitsiz, ne)
	}
	return fmt.Errorf("%s: HRESULT 0x%08X", ne, uint32(r))
}

func (o *nesne) mantik(i int) bool {
	var v int32
	r, _, _ := syscall.SyscallN(o.yontem(i), uintptr(unsafe.Pointer(o)), uintptr(unsafe.Pointer(&v)))
	return int32(r) >= 0 && v != 0
}

func (o *nesne) metin(i int) (string, error) {
	var b *uint16
	r, _, _ := syscall.SyscallN(o.yontem(i), uintptr(unsafe.Pointer(o)), uintptr(unsafe.Pointer(&b)))
	if err := hr(r, "metin"); err != nil {
		return "", err
	}
	if b == nil {
		return "", nil
	}
	s := windows.UTF16PtrToString(b)
	pSysFreeString.Call(uintptr(unsafe.Pointer(b)))
	return s, nil
}

type varyant struct {
	vt    uint16
	_     [3]uint16
	deger int64
	_     int64
}

// ozellik, onbellekteki bir ozelligi tamsayi olarak okur (mantiksal: 0 / 1).
func (o *nesne) ozellik(kimlik int) (int32, bool) {
	var v varyant
	r, _, _ := syscall.SyscallN(o.yontem(ogeGetCachedProperty), uintptr(unsafe.Pointer(o)), uintptr(kimlik), uintptr(unsafe.Pointer(&v)))
	if int32(r) < 0 {
		return 0, false
	}
	switch v.vt {
	case 3: // VT_I4
		return int32(v.deger), true
	case 11: // VT_BOOL
		if int16(v.deger) != 0 {
			return 1, true
		}
		return 0, true
	}
	pVariantClear.Call(uintptr(unsafe.Pointer(&v)))
	return 0, false
}

type guvenliDizi struct {
	boyut   uint16
	_       uint16
	_       uint32
	_       uint32
	veri    unsafe.Pointer
	oge     uint32
	altSinr int32
}

func (o *nesne) calismaKimligi() string {
	var d *guvenliDizi
	r, _, _ := syscall.SyscallN(o.yontem(ogeGetRuntimeId), uintptr(unsafe.Pointer(o)), uintptr(unsafe.Pointer(&d)))
	if int32(r) < 0 || d == nil {
		return ""
	}
	defer pSafeArrayDestroy.Call(uintptr(unsafe.Pointer(d)))
	if d.boyut != 1 || d.veri == nil || d.oge == 0 || d.oge > 64 {
		return ""
	}
	var b strings.Builder
	for i, x := range unsafe.Slice((*int32)(d.veri), d.oge) {
		if i > 0 {
			b.WriteByte('.')
		}
		fmt.Fprintf(&b, "%x", uint32(x))
	}
	return b.String()
}

// hamOku, onbellegi dolu ogenin ozellikleridir (deger haric).
func (o *nesne) hamOku() Ham {
	h := Ham{IsaretDurumu: durumBilinmez, AcilirDurumu: durumBilinmez}
	syscall.SyscallN(o.yontem(ogeCachedControlType), uintptr(unsafe.Pointer(o)), uintptr(unsafe.Pointer(&h.Tur)))
	ad, _ := o.metin(ogeCachedName)
	h.Ad = Kirp(strings.Join(strings.Fields(ad), " "), EnCokAd)
	h.Otomasyon, _ = o.metin(ogeCachedAutomationId)
	var r struct{ sol, ust, sag, alt int32 }
	if x, _, _ := syscall.SyscallN(o.yontem(ogeCachedBoundingRect), uintptr(unsafe.Pointer(o)), uintptr(unsafe.Pointer(&r))); int32(x) >= 0 {
		h.Bolge = protokol.Dikdortgen{Sol: int(r.sol), Ust: int(r.ust), Genislik: int(r.sag - r.sol), Yukseklik: int(r.alt - r.ust)}
	}
	h.Etkin, h.Parola = o.mantik(ogeCachedIsEnabled), o.mantik(ogeCachedIsPassword)
	h.EkranDisi, h.Odakta, h.Odaklanir = o.mantik(ogeCachedIsOffscreen), o.mantik(ogeCachedHasFocus), o.mantik(ogeCachedFocusable)
	var_ := func(k int) bool { v, ok := o.ozellik(k); return ok && v != 0 }
	h.Basilir, h.Degerli, h.Isaretli = var_(ozBasVar), var_(ozDegerVar), var_(ozIsaretVar)
	h.Secilir, h.Acilir, h.Kaydirilir = var_(ozSecimVar), var_(ozAcilirVar), var_(ozKaydirVar)
	if h.Degerli {
		h.SaltOkunur = var_(ozSaltOkunur)
	}
	if h.Isaretli {
		if v, ok := o.ozellik(ozIsaretDurumu); ok {
			h.IsaretDurumu = v
		}
	}
	if h.Secilir {
		h.Secili = var_(ozSecili)
	}
	if h.Acilir {
		if v, ok := o.ozellik(ozAcilirDurumu); ok {
			h.AcilirDurumu = v
		}
	}
	return h
}

func (o *nesne) kalip(kimlik int) (*nesne, error) {
	var k *nesne
	r, _, _ := syscall.SyscallN(o.yontem(ogeGetCurrentPattern), uintptr(unsafe.Pointer(o)), uintptr(kimlik), uintptr(unsafe.Pointer(&k)))
	if err := hr(r, "kalıp"); err != nil {
		return nil, err
	}
	if k == nil {
		return nil, ErrIslemYok
	}
	return k, nil
}

// degerOku, ogenin su anki degeridir.
func (o *nesne) degerOku() (string, error) {
	k, err := o.kalip(kalipKimligiValue)
	if err != nil {
		return "", err
	}
	defer k.birak()
	return k.metin(degerCurrentValue)
}

// istemci, UIA parcaciginin durumudur; yalniz o parcacikta kullanilir.
type istemci struct {
	uia, agac, tek *nesne
	pencereler     map[string]map[string]*nesne // tutamac -> anahtar -> oge
	sira           []string
}

func istemciKur() (*istemci, error) {
	i := &istemci{pencereler: map[string]map[string]*nesne{}}
	r, _, _ := pCoCreateInstance.Call(uintptr(unsafe.Pointer(&clsidCUIAutomation8)), 0, 1 /* CLSCTX_INPROC_SERVER */, uintptr(unsafe.Pointer(&iidIUIAutomation2)), uintptr(unsafe.Pointer(&i.uia)))
	if int32(r) < 0 || i.uia == nil {
		return nil, fmt.Errorf("UI Automation açılamadı: HRESULT 0x%08X", uint32(r))
	}
	for _, a := range []struct{ y, v int }{{uiaPutAutoSetFocus, 0}, {uiaPutConnectionTimeout, baglantiSuresi}, {uiaPutTransactionTimeout, islemSuresi}} {
		syscall.SyscallN(i.uia.yontem(a.y), uintptr(unsafe.Pointer(i.uia)), uintptr(a.v))
	}
	var err error
	if i.agac, err = i.istek(treeScopeSubtree, onbellekOzellikleri); err == nil {
		i.tek, err = i.istek(treeScopeElement, append(basmaOzellikleri, onbellekOzellikleri...))
	}
	if err != nil {
		i.uia.birak()
		return nil, err
	}
	return i, nil
}

func (i *istemci) istek(kapsam int, ozellikler []int) (*nesne, error) {
	var c *nesne
	r, _, _ := syscall.SyscallN(i.uia.yontem(uiaCreateCacheRequest), uintptr(unsafe.Pointer(i.uia)), uintptr(unsafe.Pointer(&c)))
	if int32(r) < 0 || c == nil {
		return nil, fmt.Errorf("CreateCacheRequest: HRESULT 0x%08X", uint32(r))
	}
	for _, o := range ozellikler {
		if r, _, _ := syscall.SyscallN(c.yontem(istekAddProperty), uintptr(unsafe.Pointer(c)), uintptr(o)); int32(r) < 0 {
			c.birak()
			return nil, hr(r, fmt.Sprintf("AddProperty(%d)", o))
		}
	}
	if r, _, _ := syscall.SyscallN(c.yontem(istekPutTreeScope), uintptr(unsafe.Pointer(c)), uintptr(kapsam)); int32(r) < 0 {
		c.birak()
		return nil, hr(r, "TreeScope")
	}
	return c, nil // suzgec varsayilani denetim gorunumudur (ControlViewCondition)
}

func (i *istemci) pencereBirak(t string) {
	for _, o := range i.pencereler[t] {
		o.birak()
	}
	delete(i.pencereler, t)
	for j, x := range i.sira {
		if x == t {
			i.sira = append(i.sira[:j:j], i.sira[j+1:]...)
			break
		}
	}
}

func (i *istemci) oku(h uintptr, t string) (Okuma, error) {
	var kok *nesne
	r, _, _ := syscall.SyscallN(i.uia.yontem(uiaElementFromHandleBuildCache), uintptr(unsafe.Pointer(i.uia)), h, uintptr(unsafe.Pointer(i.agac)), uintptr(unsafe.Pointer(&kok)))
	if err := hr(r, "pencere okuma"); err != nil {
		return Okuma{}, err
	}
	if kok == nil {
		return Okuma{}, ErrYok
	}
	i.pencereBirak(t)
	saklanan := map[string]*nesne{}
	var o Okuma
	var gez func(n *nesne, derinlik int, parola bool)
	gez = func(n *nesne, derinlik int, parola bool) {
		o.Bakilan++
		x := n.hamOku()
		x.Tutamac, x.Derinlik, x.Anahtar = t, derinlik, n.calismaKimligi()
		x.Parola = x.Parola || parola
		sakla := false
		if x.Anahtar != "" && saklanan[x.Anahtar] == nil {
			saklanan[x.Anahtar] = n
			sakla = true
			o.Ogeler = append(o.Ogeler, x)
		}
		if derinlik < EnCokDerinlik {
			var d *nesne
			if r, _, _ := syscall.SyscallN(n.yontem(ogeGetCachedChildren), uintptr(unsafe.Pointer(n)), uintptr(unsafe.Pointer(&d))); int32(r) >= 0 && d != nil {
				var say int32
				syscall.SyscallN(d.yontem(diziUzunluk), uintptr(unsafe.Pointer(d)), uintptr(unsafe.Pointer(&say)))
				for j := int32(0); j < say; j++ {
					if len(o.Ogeler) >= EnCokOge || o.Bakilan >= EnCokBakilan {
						o.Kesildi = true
						break
					}
					var c *nesne
					if r, _, _ := syscall.SyscallN(d.yontem(diziOge), uintptr(unsafe.Pointer(d)), uintptr(j), uintptr(unsafe.Pointer(&c))); int32(r) >= 0 && c != nil {
						gez(c, derinlik+1, x.Parola)
					}
				}
				d.birak()
			}
		} else {
			o.Kesildi = true
		}
		if !sakla {
			n.birak()
		}
	}
	gez(kok, 0, false)
	okunan := 0
	for j := range o.Ogeler {
		x := &o.Ogeler[j]
		if !DegerOkunur(*x) || x.EkranDisi || x.Bolge.Bos() || okunan >= degerOkunan {
			continue
		}
		okunan++
		if v, err := saklanan[x.Anahtar].degerOku(); err == nil {
			x.Deger = Kirp(strings.Join(strings.Fields(v), " "), EnCokDeger)
		} else if errors.Is(err, ErrYanitsiz) {
			break // yanit vermeyen uygulamada her alan icin yeniden beklenmez
		}
	}
	i.pencereler[t] = saklanan
	i.sira = append(i.sira, t)
	for len(i.sira) > saklananPencer {
		i.pencereBirak(i.sira[0])
	}
	return o, nil
}

// yap, isi yapar. basla, isten hemen once sorulur: tazeleme surerken cagiran
// gorevi biraktiysa hata verir ve gec kalan is sonradan yapilmaz.
func (i *istemci) yap(t string, is Is, basla func() error) (Sonuc, error) {
	n := i.pencereler[t][is.Anahtar]
	if n == nil {
		return Sonuc{}, ErrYok
	}
	var taze *nesne
	r, _, _ := syscall.SyscallN(n.yontem(ogeBuildUpdatedCache), uintptr(unsafe.Pointer(n)), uintptr(unsafe.Pointer(i.tek)), uintptr(unsafe.Pointer(&taze)))
	if err := hr(r, "tazeleme"); err != nil {
		return Sonuc{}, err
	}
	if taze == nil {
		return Sonuc{}, ErrYok
	}
	defer taze.birak()
	s := Sonuc{Oge: taze.hamOku()}
	s.Oge.Tutamac, s.Oge.Anahtar = t, is.Anahtar
	var pencere uintptr
	if c, _ := taze.metin(ogeCachedFrameworkID); c == "WinForm" {
		syscall.SyscallN(taze.yontem(ogeCachedWindowHandle), uintptr(unsafe.Pointer(taze)), uintptr(unsafe.Pointer(&pencere)))
		sinif, _ := taze.metin(ogeCachedClassName)
		s.Oge.WinForms = true
		s.Oge.Tiklanir = pencere != 0 && strings.HasPrefix(strings.ToUpper(sinif), "WINDOWSFORMS10.BUTTON.")
	}
	var err error
	if s.Yontem, err = Planla(s.Oge, is); err != nil {
		return s, err
	}
	if err := basla(); err != nil {
		return s, err
	}
	cagir := func(kimlik, yontem int, ne string) error {
		if donmeyen.Load() >= enCokDonmeyen {
			return errors.New("önceki basmaların çoğu hâlâ dönmedi: açık kalan kutuları kapatın")
		}
		k, err := taze.kalip(kimlik)
		if err != nil {
			return err
		}
		// Nesneler cok parcacikli dairededir (MTA): cagri baska bir
		// parcaciktan da yapilabilir. Uzun surerse okuma parcacigi serbest kalir.
		c := make(chan error, 1)
		donmeyen.Add(1)
		go func() {
			defer donmeyen.Add(-1)
			runtime.LockOSThread()
			defer runtime.UnlockOSThread()
			if r, _, _ := pCoInitializeEx.Call(0, 0 /* COINIT_MULTITHREADED */); int32(r) >= 0 {
				defer pCoUninitialize.Call()
			}
			defer k.birak()
			r, _, _ := syscall.SyscallN(k.yontem(yontem), uintptr(unsafe.Pointer(k)))
			c <- hr(r, ne)
		}()
		sabir := time.NewTimer(basSabri)
		defer sabir.Stop()
		select {
		case err := <-c:
			return err
		case <-sabir.C:
			s.Suren = c
			return nil
		}
	}
	switch s.Yontem {
	case YontemBas:
		err = cagir(kalipKimligiInvoke, kalipBas, "bas")
	case YontemIleti:
		if r, _, e := pPostMessageW.Call(pencere, 0x00F5 /* BM_CLICK */, 0, 0); r == 0 {
			err = fmt.Errorf("tık iletisi gönderilemedi: %w", e)
		}
	case YontemIsaret:
		err = cagir(kalipKimligiToggle, kalipBas, "işaret")
	case YontemSec:
		err = cagir(kalipKimligiSecim, kalipBas, "seç")
	case YontemAc:
		err = cagir(kalipKimligiExpand, kalipBas, "aç")
	case YontemKapat:
		err = cagir(kalipKimligiExpand, kalipKapat, "kapat")
	case YontemGor:
		err = cagir(kalipKimligiScrollItem, kalipBas, "göster")
	case YontemOdak:
		r, _, _ := syscall.SyscallN(taze.yontem(ogeSetFocus), uintptr(unsafe.Pointer(taze)))
		return s, hr(r, "odak")
	case YontemDeger:
		k, err := taze.kalip(kalipKimligiValue)
		if err != nil {
			return s, err
		}
		defer k.birak()
		u, err := windows.UTF16FromString(is.Metin)
		if err != nil {
			return s, err
		}
		b, _, _ := pSysAllocStrLen.Call(uintptr(unsafe.Pointer(&u[0])), uintptr(len(u)-1))
		if b == 0 {
			return s, errors.New("bellek ayrılamadı")
		}
		defer pSysFreeString.Call(b)
		r, _, _ := syscall.SyscallN(k.yontem(kalipBas), uintptr(unsafe.Pointer(k)), b)
		if err := hr(r, "yaz"); err != nil {
			return s, err
		}
		v, err := k.metin(degerCurrentValue)
		s.Dogrulanmaz = err != nil
		s.Dogrulandi = err == nil && duzSatir(v) == duzSatir(is.Metin)
		return s, nil
	}
	return s, err // fare, klavye ve gerekmez: cagiranin isi
}

func duzSatir(s string) string {
	return strings.TrimRight(strings.NewReplacer("\r\n", "\n", "\r", "\n").Replace(s), "\n")
}

// isci, UIA parcacigina is veren kuyruktur.
type isci struct {
	is    chan func(*istemci)
	durum atomic.Int32 // 0 calisiyor, 1 takildi (birakildi), 2 bitti
}

// takildi, yanit vermeyen parcacigi birakir: kuyrugu kapanir, is bitince
// kendini temizler ve takilanlardan duser.
func (w *isci) takildi() {
	if w.durum.CompareAndSwap(0, 1) {
		takilan.Add(1)
	}
	close(w.is)
}

func (w *isci) bitti() {
	if !w.durum.CompareAndSwap(0, 2) {
		takilan.Add(-1)
	}
}

var (
	kilit    sync.Mutex
	simdiki  *isci
	takilan  atomic.Int32 // birakilmis ama henuz donmemis parcaciklar
	donmeyen atomic.Int32 // suren basmalar
	errKurma error
)

func isciKur() (*isci, error) {
	w := &isci{is: make(chan func(*istemci))}
	hazir := make(chan error, 1)
	go func() {
		runtime.LockOSThread() // parcacik gorevle birlikte biter: kilit acilmaz
		defer w.bitti()
		if r, _, _ := pCoInitializeEx.Call(0, 0 /* COINIT_MULTITHREADED */); int32(r) < 0 {
			hazir <- fmt.Errorf("COM açılamadı: 0x%08X", uint32(r))
			return
		}
		defer pCoUninitialize.Call()
		i, err := istemciKur()
		hazir <- err
		if err != nil {
			return
		}
		for f := range w.is {
			f(i)
		}
		for len(i.sira) > 0 {
			i.pencereBirak(i.sira[0])
		}
		i.tek.birak()
		i.agac.birak()
		i.uia.birak()
	}()
	select {
	case err := <-hazir:
		if err != nil {
			return nil, err
		}
		return w, nil
	case <-time.After(cagriSuresi):
		w.takildi()
		return nil, ErrYanitsiz
	}
}

// tekKarar, isin ya yapilacagina ya vazgecildigine tek kez karar verdirir:
// zaman asimindan sonra is yapilmaz, baslamis isten vazgecilmis sayilmaz.
type tekKarar struct{ d atomic.Int32 }

func (t *tekKarar) basla() bool  { return t.d.CompareAndSwap(0, 1) }
func (t *tekKarar) vazgec() bool { return t.d.CompareAndSwap(0, 2) }

// calistir, isi UIA parcaciginda yapar. karar (nil olabilir), zaman asiminda
// kilit birakilmadan once vazgecilir; takilan parcacik birakilir.
func calistir(ctx context.Context, sure time.Duration, karar *tekKarar, f func(*istemci)) error {
	kilit.Lock()
	defer kilit.Unlock()
	if err := ctx.Err(); err != nil { // sirada beklerken durdurulmus
		return err
	}
	if simdiki == nil {
		if takilan.Load() >= enCokTakilan {
			return errors.New("öge okuma şu an kapalı: birkaç uygulama yanıt vermiyor (yanıt verince ya da kapanınca kendiliğinden açılır)")
		}
		w, err := isciKur()
		if err != nil {
			return err
		}
		simdiki = w
	}
	bitti := make(chan struct{})
	t := time.NewTimer(sure)
	defer t.Stop()
	select {
	case simdiki.is <- func(i *istemci) { defer close(bitti); f(i) }:
	case <-ctx.Done():
		return ctx.Err()
	}
	select {
	case <-bitti:
		return nil
	case <-t.C:
		if karar != nil {
			karar.vazgec()
		}
		simdiki.takildi()
		simdiki = nil
		return ErrYanitsiz
	}
}

// okumaSiniri, okumaya taninan suredir: gorevin kalan suresinden uzun olmaz,
// ama cagriSuresi'nden de kisalmaz (gec baslayan okuma hemen takili sayilmasin).
func okumaSiniri(ctx context.Context) time.Duration {
	son, var_ := ctx.Deadline()
	if !var_ {
		return okumaSuresi
	}
	return min(okumaSuresi, max(time.Until(son), cagriSuresi))
}

// Oku, pencerenin ogelerini okur; isaretcileri Yap icin saklar.
func Oku(ctx context.Context, h uintptr, tutamac string) (Okuma, error) {
	var (
		o   Okuma
		err error
	)
	if e := calistir(ctx, okumaSiniri(ctx), nil, func(i *istemci) { o, err = i.oku(h, tutamac) }); e != nil {
		return Okuma{}, e
	}
	return o, err
}

// Yap, daha once okunmus ogeye isi yaptirir.
func Yap(ctx context.Context, tutamac string, is Is) (Sonuc, error) {
	var (
		s   Sonuc
		err error
	)
	var karar tekKarar
	basla := func() error {
		if err := ctx.Err(); err != nil {
			return err
		}
		if !karar.basla() {
			return ErrYanitsiz
		}
		return nil
	}
	if e := calistir(ctx, cagriSuresi, &karar, func(i *istemci) { s, err = i.yap(tutamac, is, basla) }); e != nil {
		return Sonuc{}, e
	}
	return s, err
}

// Birak, saklanan ogeleri ve parcacigi birakir.
func Birak() {
	kilit.Lock()
	defer kilit.Unlock()
	if simdiki != nil {
		close(simdiki.is)
		simdiki = nil
	}
}
