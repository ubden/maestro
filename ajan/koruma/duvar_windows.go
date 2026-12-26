//go:build windows

package koruma

// Windows Guvenlik Duvari'nin (HNetCfg.FwPolicy2) gereken en kucuk COM
// parcasi: x/sys/windows ve syscall.SyscallN ile, CGO'suz ve yeni
// bagimliliksiz (ajan/ses ve ajan/masa ile ayni yol). Yontem siralari
// Windows SDK netfw.h / netfw.idl arayuz tanimlarindandir; INetFwPolicy2,
// INetFwRules ve INetFwRule IDispatch'ten turer (0-2 IUnknown, 3-6
// IDispatch). Okuyucularin siralari yukseltilmemis sinamada gercek
// kurallarla, yazicilarinki bagimsiz bir kural nesnesinde yaz-oku ile
// dogrulanir (com_windows_test.go); Add ve Remove (8, 9) Count (7) ile
// Item (10) arasindadir.
//
// netsh yerine COM secildi: netsh ciktisi Windows'un diline gore degisir
// (bu makine Turkce), COM degerleri ise dilden bagimsiz ve yapisaldir;
// kural basina ad, program, yon, profil okunur, metin ayristirilmaz.

import (
	"errors"
	"fmt"
	"strings"
	"syscall"
	"unsafe"

	"golang.org/x/sys/windows"
)

var (
	ole32                = windows.NewLazySystemDLL("ole32.dll")
	oleaut32             = windows.NewLazySystemDLL("oleaut32.dll")
	procCoCreateInstance = ole32.NewProc("CoCreateInstance")
	procSysAllocString   = oleaut32.NewProc("SysAllocString")
	procSysFreeString    = oleaut32.NewProc("SysFreeString")
	procVariantClear     = oleaut32.NewProc("VariantClear")
)

var (
	clsidNetFwPolicy2 = windows.GUID{Data1: 0xE2B3C97F, Data2: 0x6AE1, Data3: 0x41AC, Data4: [8]byte{0x81, 0x7A, 0xF6, 0xF9, 0x21, 0x66, 0xD7, 0xDD}}
	iidINetFwPolicy2  = windows.GUID{Data1: 0x98325047, Data2: 0xC671, Data3: 0x4174, Data4: [8]byte{0x8D, 0x81, 0xDE, 0xFC, 0xD3, 0xF0, 0x31, 0x86}}
	clsidNetFwRule    = windows.GUID{Data1: 0x2C5BC43E, Data2: 0x3369, Data3: 0x4C33, Data4: [8]byte{0xAB, 0x0C, 0xBE, 0x94, 0x69, 0x67, 0x7A, 0xF4}}
	iidINetFwRule     = windows.GUID{Data1: 0xAF230D27, Data2: 0xBABA, Data3: 0x4E42, Data4: [8]byte{0xAC, 0xED, 0xF5, 0x24, 0xF2, 0x2C, 0xFC, 0xE2}}
	iidIEnumVARIANT   = windows.GUID{Data1: 0x00020404, Data2: 0x0000, Data3: 0x0000, Data4: [8]byte{0xC0, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x46}}
)

const clsctxInprocServer = 0x1

// Vtable siralari.
const (
	// INetFwPolicy2 (yalniz okuyucular kullanilir; put_FirewallEnabled,
	// RestoreLocalFirewallDefaults ve varsayilan eylem yazicilari HIC cagrilmaz).
	politikaEtkinProfiller = 7  // get_CurrentProfileTypes
	politikaEtkinMi        = 8  // get_FirewallEnabled(profil)
	politikaKurallar       = 18 // get_Rules
	politikaYerelDurum     = 28 // get_LocalPolicyModifyState

	// INetFwRules
	kurallarSayi   = 7  // get_Count
	kurallarEkle   = 8  // Add
	kurallarSil    = 9  // Remove
	kurallarOge    = 10 // Item
	kurallarSirala = 11 // get__NewEnum

	// INetFwRule (her ozellik icin get, put)
	kuralAd       = 7  // get_Name (put 8)
	kuralAciklama = 9  // get_Description (put 10)
	kuralProgram  = 11 // get_ApplicationName (put 12)
	kuralProtokol = 15 // get_Protocol (put 16)
	kuralYon      = 27 // get_Direction (put 28)
	kuralEtkin    = 33 // get_Enabled (put 34)
	kuralGrup     = 35 // get_Grouping (put 36)
	kuralProfil   = 37 // get_Profiles (put 38)
	kuralEylem    = 41 // get_Action (put 42)

	// IEnumVARIANT
	siralaSonraki = 3 // Next
)

// NET_FW_MODIFY_STATE
const (
	yerelDurumTamam      = 0
	yerelDurumIlke       = 1
	yerelDurumGelenEngel = 2
)

const vtDispatch = 9

// comNesne, COM arayuz isaretcisinin gosterdigi yerdir: ilk alan vtable.
type comNesne struct{ vtbl unsafe.Pointer }

func (o *comNesne) yontem(i int) uintptr {
	return *(*uintptr)(unsafe.Add(o.vtbl, uintptr(i)*unsafe.Sizeof(uintptr(0))))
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

// comHatasi, basarisiz HRESULT'tur.
type comHatasi struct {
	Islem string
	Kod   uint32
}

func (h *comHatasi) Error() string {
	return fmt.Sprintf("%s başarısız: HRESULT 0x%08X", h.Islem, h.Kod)
}

// Guvenlik duvari hizmetine ulasilamadigini gosteren HRESULT'lar.
const (
	hrRPCSunucuYok   = 0x800706BA // RPC_S_SERVER_UNAVAILABLE
	hrUcNoktaYok     = 0x800706D9 // EPT_S_NOT_REGISTERED (MpsSvc durmus)
	hrHizmetDurmus   = 0x80070426 // ERROR_SERVICE_NOT_ACTIVE
	hrHizmetKapaliFW = 0x80070422 // ERROR_SERVICE_DISABLED
)

func (h *comHatasi) Unwrap() error {
	switch h.Kod {
	case hrRPCSunucuYok, hrUcNoktaYok, hrHizmetDurmus, hrHizmetKapaliFW:
		return ErrDuvarYok
	}
	return nil
}

func hr(r uintptr, ne string) error {
	if int32(r) < 0 {
		return &comHatasi{Islem: ne, Kod: uint32(r)}
	}
	return nil
}

// bstr, Go dizgesinden BSTR ayirir (SysFreeString ile birakilir).
func bstr(s string) (uintptr, error) {
	p, err := windows.UTF16PtrFromString(s)
	if err != nil {
		return 0, err
	}
	b, _, _ := procSysAllocString.Call(uintptr(unsafe.Pointer(p)))
	if b == 0 {
		return 0, errors.New("SysAllocString başarısız")
	}
	return b, nil
}

func bstrBirak(b uintptr) {
	if b != 0 {
		procSysFreeString.Call(b)
	}
}

// metinAl, BSTR donduren bir okuyucuyu cagirir.
func (o *comNesne) metinAl(i int, ne string) (string, error) {
	var b *uint16
	r, _, _ := syscall.SyscallN(o.yontem(i), uintptr(unsafe.Pointer(o)), uintptr(unsafe.Pointer(&b)))
	if err := hr(r, ne); err != nil {
		return "", err
	}
	if b == nil {
		return "", nil
	}
	defer bstrBirak(uintptr(unsafe.Pointer(b)))
	return windows.UTF16PtrToString(b), nil
}

// metinVer, BSTR alan bir yaziciyi cagirir.
func (o *comNesne) metinVer(i int, s, ne string) error {
	b, err := bstr(s)
	if err != nil {
		return err
	}
	defer bstrBirak(b)
	r, _, _ := syscall.SyscallN(o.yontem(i), uintptr(unsafe.Pointer(o)), b)
	return hr(r, ne)
}

// sayiAl, LONG / enum donduren bir okuyucuyu cagirir.
func (o *comNesne) sayiAl(i int, ne string) (int32, error) {
	var v int32
	r, _, _ := syscall.SyscallN(o.yontem(i), uintptr(unsafe.Pointer(o)), uintptr(unsafe.Pointer(&v)))
	return v, hr(r, ne)
}

// sayiVer, LONG / enum alan bir yaziciyi cagirir.
func (o *comNesne) sayiVer(i int, v int32, ne string) error {
	r, _, _ := syscall.SyscallN(o.yontem(i), uintptr(unsafe.Pointer(o)), uintptr(uint32(v)))
	return hr(r, ne)
}

// mantikAl, VARIANT_BOOL donduren bir okuyucuyu cagirir.
func (o *comNesne) mantikAl(i int, ne string) (bool, error) {
	var v int16
	r, _, _ := syscall.SyscallN(o.yontem(i), uintptr(unsafe.Pointer(o)), uintptr(unsafe.Pointer(&v)))
	return v != 0, hr(r, ne)
}

// mantikVer, VARIANT_BOOL alan bir yaziciyi cagirir (VARIANT_TRUE = -1).
func (o *comNesne) mantikVer(i int, v bool, ne string) error {
	var d uintptr
	if v {
		d = 0xFFFF
	}
	r, _, _ := syscall.SyscallN(o.yontem(i), uintptr(unsafe.Pointer(o)), d)
	return hr(r, ne)
}

// nesneAl, arayuz donduren bir okuyucuyu cagirir.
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

// variant, OLE VARIANT'tir (64 bitte 24, 32 bitte 16 bayt).
type variant struct {
	vt         uint16
	r1, r2, r3 uint16
	deger      unsafe.Pointer // VT_DISPATCH: IDispatch*
	_          uintptr
}

func olustur(clsid, iid *windows.GUID, ne string) (*comNesne, error) {
	var p *comNesne
	r, _, _ := procCoCreateInstance.Call(uintptr(unsafe.Pointer(clsid)), 0, clsctxInprocServer,
		uintptr(unsafe.Pointer(iid)), uintptr(unsafe.Pointer(&p)))
	if err := hr(r, "CoCreateInstance("+ne+")"); err != nil {
		return nil, err
	}
	return p, nil
}

// comDuvar, GuvenlikDuvari'nin COM uygulamasidir. COM'un baslatildigi
// (CoInitializeEx) ve kilitli (runtime.LockOSThread) is parcaciginda
// kullanilir.
type comDuvar struct {
	politika *comNesne // INetFwPolicy2
	kurallar *comNesne // INetFwRules
}

// comDuvarAc, guvenlik duvari politikasini acar.
func comDuvarAc() (*comDuvar, error) {
	p, err := olustur(&clsidNetFwPolicy2, &iidINetFwPolicy2, "NetFwPolicy2")
	if err != nil {
		return nil, err
	}
	k, err := p.nesneAl(politikaKurallar, "INetFwPolicy2.get_Rules")
	if err != nil {
		p.release()
		return nil, err
	}
	return &comDuvar{politika: p, kurallar: k}, nil
}

func (d *comDuvar) kapat() {
	d.kurallar.release()
	d.politika.release()
	d.kurallar, d.politika = nil, nil
}

// kuralOku, INetFwRule'un alanlarini okur.
func kuralOku(r *comNesne) (Kural, error) {
	var k Kural
	var err error
	if k.Ad, err = r.metinAl(kuralAd, "get_Name"); err != nil {
		return k, err
	}
	if k.Aciklama, err = r.metinAl(kuralAciklama, "get_Description"); err != nil {
		return k, err
	}
	if k.Grup, err = r.metinAl(kuralGrup, "get_Grouping"); err != nil {
		return k, err
	}
	if k.Program, err = r.metinAl(kuralProgram, "get_ApplicationName"); err != nil {
		return k, err
	}
	k.Program = ortamGenislet(k.Program)
	var v int32
	if v, err = r.sayiAl(kuralYon, "get_Direction"); err != nil {
		return k, err
	}
	k.Yon = int(v)
	if v, err = r.sayiAl(kuralEylem, "get_Action"); err != nil {
		return k, err
	}
	k.Eylem = int(v)
	if v, err = r.sayiAl(kuralProfil, "get_Profiles"); err != nil {
		return k, err
	}
	k.Profiller = int(v)
	if v, err = r.sayiAl(kuralProtokol, "get_Protocol"); err != nil {
		return k, err
	}
	k.Protokol = int(v)
	if k.Etkin, err = r.mantikAl(kuralEtkin, "get_Enabled"); err != nil {
		return k, err
	}
	return k, nil
}

// kuralYaz, INetFwRule'un alanlarini yazar (kural koleksiyona eklenmeden
// once yalniz bellekteki nesnedir). Protokol baglantilarindan once yazilir.
func kuralYaz(r *comNesne, k Kural) error {
	if err := r.metinVer(kuralAd+1, k.Ad, "put_Name"); err != nil {
		return err
	}
	if err := r.metinVer(kuralAciklama+1, k.Aciklama, "put_Description"); err != nil {
		return err
	}
	if err := r.metinVer(kuralGrup+1, k.Grup, "put_Grouping"); err != nil {
		return err
	}
	if err := r.metinVer(kuralProgram+1, k.Program, "put_ApplicationName"); err != nil {
		return err
	}
	if err := r.sayiVer(kuralProtokol+1, int32(k.Protokol), "put_Protocol"); err != nil {
		return err
	}
	if err := r.sayiVer(kuralYon+1, int32(k.Yon), "put_Direction"); err != nil {
		return err
	}
	if err := r.sayiVer(kuralProfil+1, int32(k.Profiller), "put_Profiles"); err != nil {
		return err
	}
	if err := r.sayiVer(kuralEylem+1, int32(k.Eylem), "put_Action"); err != nil {
		return err
	}
	return r.mantikVer(kuralEtkin+1, k.Etkin, "put_Enabled")
}

// sirala, butun kurallari gezer; her kural icin f'yi cagirir (f'nin
// dondurdugu hata gezmeyi durdurur). Kural nesnesi f donunce birakilir.
func (d *comDuvar) sirala(f func(r *comNesne) error) error {
	birim, err := d.kurallar.nesneAl(kurallarSirala, "INetFwRules.get__NewEnum")
	if err != nil {
		return err
	}
	defer birim.release()
	sira, err := birim.queryInterface(&iidIEnumVARIANT)
	if err != nil {
		return err
	}
	defer sira.release()
	for {
		var v variant
		var alinan uint32
		r, _, _ := syscall.SyscallN(sira.yontem(siralaSonraki), uintptr(unsafe.Pointer(sira)), 1, uintptr(unsafe.Pointer(&v)), uintptr(unsafe.Pointer(&alinan)))
		if err := hr(r, "IEnumVARIANT.Next"); err != nil {
			return err
		}
		if r != 0 || alinan == 0 { // S_FALSE: bitti
			return nil
		}
		var ferr error
		if v.vt == vtDispatch && v.deger != nil {
			disp := (*comNesne)(v.deger)
			if kural, err := disp.queryInterface(&iidINetFwRule); err == nil {
				ferr = f(kural)
				kural.release()
			}
		}
		procVariantClear.Call(uintptr(unsafe.Pointer(&v)))
		if ferr != nil {
			return ferr
		}
	}
}

// Kurallar, GuvenlikDuvari.Kurallar'dir.
func (d *comDuvar) Kurallar(adlar ...string) ([]Kural, error) {
	var l []Kural
	err := d.sirala(func(r *comNesne) error {
		ad, err := r.metinAl(kuralAd, "get_Name")
		if err != nil {
			return nil // okunamayan kural atlanir
		}
		for _, a := range adlar {
			if strings.EqualFold(ad, a) {
				k, err := kuralOku(r)
				if err != nil {
					return err
				}
				l = append(l, k)
				break
			}
		}
		return nil
	})
	return l, err
}

// TumKurallar, butun kurallari okur (salt okunur tani ve sinama icin).
func (d *comDuvar) TumKurallar() ([]Kural, error) {
	var l []Kural
	err := d.sirala(func(r *comNesne) error {
		if k, err := kuralOku(r); err == nil {
			l = append(l, k)
		}
		return nil
	})
	return l, err
}

// Sayi, kural sayisidir (sinama icin).
func (d *comDuvar) Sayi() (int, error) {
	n, err := d.kurallar.sayiAl(kurallarSayi, "INetFwRules.get_Count")
	return int(n), err
}

// Oge, adi verilen ilk kurali okur (sinama icin).
func (d *comDuvar) Oge(ad string) (Kural, error) {
	b, err := bstr(ad)
	if err != nil {
		return Kural{}, err
	}
	defer bstrBirak(b)
	var p *comNesne
	r, _, _ := syscall.SyscallN(d.kurallar.yontem(kurallarOge), uintptr(unsafe.Pointer(d.kurallar)), b, uintptr(unsafe.Pointer(&p)))
	if err := hr(r, "INetFwRules.Item"); err != nil {
		return Kural{}, err
	}
	defer p.release()
	return kuralOku(p)
}

// Ekle, GuvenlikDuvari.Ekle'dir.
func (d *comDuvar) Ekle(k Kural) error {
	r, err := olustur(&clsidNetFwRule, &iidINetFwRule, "NetFwRule")
	if err != nil {
		return err
	}
	defer r.release()
	if err := kuralYaz(r, k); err != nil {
		return err
	}
	s, _, _ := syscall.SyscallN(d.kurallar.yontem(kurallarEkle), uintptr(unsafe.Pointer(d.kurallar)), uintptr(unsafe.Pointer(r)))
	return hr(s, "INetFwRules.Add")
}

// Sil, GuvenlikDuvari.Sil'dir.
func (d *comDuvar) Sil(ad string) error {
	b, err := bstr(ad)
	if err != nil {
		return err
	}
	defer bstrBirak(b)
	r, _, _ := syscall.SyscallN(d.kurallar.yontem(kurallarSil), uintptr(unsafe.Pointer(d.kurallar)), b)
	return hr(r, "INetFwRules.Remove")
}

// Ozet, GuvenlikDuvari.Ozet'tir (yalniz okur).
func (d *comDuvar) Ozet() (DuvarOzeti, error) {
	var o DuvarOzeti
	profiller, err := d.politika.sayiAl(politikaEtkinProfiller, "get_CurrentProfileTypes")
	if err != nil {
		return o, err
	}
	kapali, bakilan := true, 0
	for _, p := range []int32{ProfilEtkiAlani, ProfilOzel, ProfilGenel} {
		if profiller&p == 0 {
			continue
		}
		var v int16
		r, _, _ := syscall.SyscallN(d.politika.yontem(politikaEtkinMi), uintptr(unsafe.Pointer(d.politika)), uintptr(p), uintptr(unsafe.Pointer(&v)))
		if err := hr(r, "get_FirewallEnabled"); err != nil {
			return o, err
		}
		bakilan++
		kapali = kapali && v == 0
	}
	o.Kapali = bakilan > 0 && kapali
	durum, err := d.politika.sayiAl(politikaYerelDurum, "get_LocalPolicyModifyState")
	if err != nil {
		return o, err
	}
	o.IlkeGecersizKilar = durum == yerelDurumIlke
	o.GelenEngelli = durum == yerelDurumGelenEngel
	return o, nil
}

// yeniKuralNesnesi, koleksiyona eklenmemis bagimsiz bir kural nesnesidir
// (sinama: yazicilarin sirasini guvenlik duvarina dokunmadan dogrulamak icin).
func yeniKuralNesnesi() (*comNesne, error) {
	return olustur(&clsidNetFwRule, &iidINetFwRule, "NetFwRule")
}
