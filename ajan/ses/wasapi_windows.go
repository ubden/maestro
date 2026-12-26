//go:build windows && (amd64 || arm64)

package ses

// WASAPI ve MMDevice API'nin gereken en kucuk COM parcasi. go-wca/go-ole
// yerine dogrudan x/sys/windows ile: yalniz ~15 yontem gerekir, yeni
// bagimlilik eklenmez. Yontem siralari Windows SDK (mmdeviceapi.h,
// audioclient.h, propsys.h) arayuz tanimlarindandir.

import (
	"encoding/binary"
	"fmt"
	"runtime"
	"syscall"
	"unsafe"

	"golang.org/x/sys/windows"
)

var (
	ole32                = windows.NewLazySystemDLL("ole32.dll")
	procCoCreateInstance = ole32.NewProc("CoCreateInstance")
	procPropVariantClear = ole32.NewProc("PropVariantClear")
)

var (
	clsidMMDeviceEnumerator = windows.GUID{Data1: 0xBCDE0395, Data2: 0xE52F, Data3: 0x467C, Data4: [8]byte{0x8E, 0x3D, 0xC4, 0x57, 0x92, 0x91, 0x69, 0x2E}}
	iidIMMDeviceEnumerator  = windows.GUID{Data1: 0xA95664D2, Data2: 0x9614, Data3: 0x4F35, Data4: [8]byte{0xA7, 0x46, 0xDE, 0x8D, 0xB6, 0x36, 0x17, 0xE6}}
	iidIAudioClient         = windows.GUID{Data1: 0x1CB9AD4C, Data2: 0xDBFA, Data3: 0x4C32, Data4: [8]byte{0xB1, 0x78, 0xC2, 0xF5, 0x68, 0xA7, 0x03, 0xB2}}
	iidIAudioClient2        = windows.GUID{Data1: 0x726778CD, Data2: 0xF60A, Data3: 0x4EDA, Data4: [8]byte{0x82, 0xDE, 0xE4, 0x76, 0x10, 0xCD, 0x78, 0xAA}}
	iidIAudioCaptureClient  = windows.GUID{Data1: 0xC8ADBD64, Data2: 0xE71E, Data3: 0x48A0, Data4: [8]byte{0xA4, 0xDE, 0x18, 0x5C, 0x39, 0x5C, 0xD3, 0x17}}

	// PKEY_Device_FriendlyName
	anahtarAygitAdi = propertyKey{Fmtid: windows.GUID{Data1: 0xA45C254E, Data2: 0xDF1C, Data3: 0x4EFD, Data4: [8]byte{0x80, 0x20, 0x67, 0xD1, 0x46, 0xA8, 0x50, 0xE0}}, Pid: 14}
)

// Vtable siralari (0-2 IUnknown).
const (
	numUclar         = 3 // IMMDeviceEnumerator::EnumAudioEndpoints
	numVarsayilanUc  = 4 // IMMDeviceEnumerator::GetDefaultAudioEndpoint
	numAygit         = 5 // IMMDeviceEnumerator::GetDevice
	kolSayi          = 3 // IMMDeviceCollection::GetCount
	kolOge           = 4 // IMMDeviceCollection::Item
	aygitEtkinlestir = 3 // IMMDevice::Activate
	aygitOzellikler  = 4 // IMMDevice::OpenPropertyStore
	aygitKimlik      = 5 // IMMDevice::GetId
	aygitDurumu      = 6 // IMMDevice::GetState
	ozellikDeger     = 5 // IPropertyStore::GetValue
	istKur           = 3 // IAudioClient::Initialize
	istKarisimBicimi = 8
	istBasla         = 10
	istDur           = 11
	istOlayVer       = 13
	istHizmet        = 14
	ist2IstemciOzel  = 16 // IAudioClient2::SetClientProperties
	yakTamponAl      = 3  // IAudioCaptureClient::GetBuffer
	yakTamponBirak   = 4
	yakSonrakiPaket  = 5
)

// HRESULT ve sabitler.
const (
	audclntEDeviceInvalidated = 0x88890004
	audclntSBufferEmpty       = 0x08890001
	eNotFound                 = 0x80070490
	eAccessDenied             = 0x80070005

	audclntStreamflagsEventcallback = 0x00040000
	audclntStreamflagsNopersist     = 0x00080000
	audclntBufferflagsSilent        = 0x2
	audclntStreamoptionsRaw         = 0x1

	eCapture          = 1
	eConsole          = 0
	clsctxAll         = 0x17
	stgmRead          = 0
	vtLpwstr          = 31
	deviceStateActive = 0x1

	// aygitListeSiniri, listelenen en cok kayit aygiti.
	aygitListeSiniri = 32
)

type propertyKey struct {
	Fmtid windows.GUID
	Pid   uint32
}

type propVariant struct {
	Vt         uint16
	r1, r2, r3 uint16
	Deger      unsafe.Pointer
	ek         uintptr
}

type istemciOzellikleri struct {
	Boyut    uint32
	Bosaltma int32
	Kategori uint32
	Secenek  uint32
}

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
	ne := ""
	switch h.Kod {
	case audclntEDeviceInvalidated:
		ne = "aygıt geçersiz (çıkarıldı ya da değişti)"
	case eNotFound:
		ne = "aygıt yok"
	case eAccessDenied:
		ne = "erişim reddedildi (Windows Gizlilik > Mikrofon ayarında masaüstü uygulamalarına izin kapalı olabilir)"
	default:
		ne = syscall.Errno(h.Kod).Error()
	}
	return fmt.Sprintf("%s: HRESULT 0x%08X (%s)", h.Islem, h.Kod, ne)
}

func hr(r uintptr, ne string) error {
	if int32(r) < 0 {
		return &comHatasi{Islem: ne, Kod: uint32(r)}
	}
	return nil
}

func hrKodu(err error) uint32 {
	if h, ok := err.(*comHatasi); ok {
		return h.Kod
	}
	return 0
}

func numaralandiriciKur() (*comNesne, error) {
	var p *comNesne
	r, _, _ := procCoCreateInstance.Call(uintptr(unsafe.Pointer(&clsidMMDeviceEnumerator)), 0, clsctxAll,
		uintptr(unsafe.Pointer(&iidIMMDeviceEnumerator)), uintptr(unsafe.Pointer(&p)))
	if err := hr(r, "CoCreateInstance(MMDeviceEnumerator)"); err != nil {
		return nil, err
	}
	return p, nil
}

func varsayilanAygit(num *comNesne) (*comNesne, error) {
	var p *comNesne
	r, _, _ := syscall.SyscallN(num.yontem(numVarsayilanUc), uintptr(unsafe.Pointer(num)), eCapture, eConsole, uintptr(unsafe.Pointer(&p)))
	if err := hr(r, "GetDefaultAudioEndpoint"); err != nil {
		if hrKodu(err) == eNotFound {
			return nil, ErrAygitYok
		}
		return nil, err
	}
	return p, nil
}

func aygitKimligi(a *comNesne) (string, error) {
	var p *uint16
	r, _, _ := syscall.SyscallN(a.yontem(aygitKimlik), uintptr(unsafe.Pointer(a)), uintptr(unsafe.Pointer(&p)))
	if err := hr(r, "IMMDevice::GetId"); err != nil {
		return "", err
	}
	defer windows.CoTaskMemFree(unsafe.Pointer(p))
	return windows.UTF16PtrToString(p), nil
}

func aygitAdi(a *comNesne) string {
	var ps *comNesne
	r, _, _ := syscall.SyscallN(a.yontem(aygitOzellikler), uintptr(unsafe.Pointer(a)), stgmRead, uintptr(unsafe.Pointer(&ps)))
	if hr(r, "OpenPropertyStore") != nil || ps == nil {
		return ""
	}
	defer ps.release()
	var pv propVariant
	r, _, _ = syscall.SyscallN(ps.yontem(ozellikDeger), uintptr(unsafe.Pointer(ps)), uintptr(unsafe.Pointer(&anahtarAygitAdi)), uintptr(unsafe.Pointer(&pv)))
	if hr(r, "IPropertyStore::GetValue") != nil {
		return ""
	}
	defer procPropVariantClear.Call(uintptr(unsafe.Pointer(&pv)))
	if pv.Vt != vtLpwstr || pv.Deger == nil {
		return ""
	}
	return windows.UTF16PtrToString((*uint16)(pv.Deger))
}

// aygitEtkin, aygitin durumu DEVICE_STATE_ACTIVE mi (takili ve etkin).
func aygitEtkin(a *comNesne) bool {
	var d uint32
	r, _, _ := syscall.SyscallN(a.yontem(aygitDurumu), uintptr(unsafe.Pointer(a)), uintptr(unsafe.Pointer(&d)))
	return hr(r, "IMMDevice::GetState") == nil && d&deviceStateActive != 0
}

// aygitGetir, kimligi verilen aygiti acar; yoksa ya da etkin degilse nil.
func aygitGetir(num *comNesne, kimlik string) *comNesne {
	p16, err := windows.UTF16PtrFromString(kimlik)
	if err != nil || kimlik == "" {
		return nil
	}
	var p *comNesne
	r, _, _ := syscall.SyscallN(num.yontem(numAygit), uintptr(unsafe.Pointer(num)), uintptr(unsafe.Pointer(p16)), uintptr(unsafe.Pointer(&p)))
	if hr(r, "IMMDeviceEnumerator::GetDevice") != nil || p == nil {
		return nil
	}
	if !aygitEtkin(p) {
		p.release()
		return nil
	}
	return p
}

// aygitListesi, etkin kayit aygitlaridir (ad, kimlik, varsayilan mi).
func aygitListesi(num *comNesne) ([]AygitBilgisi, error) {
	var kol *comNesne
	r, _, _ := syscall.SyscallN(num.yontem(numUclar), uintptr(unsafe.Pointer(num)), eCapture, deviceStateActive, uintptr(unsafe.Pointer(&kol)))
	if err := hr(r, "EnumAudioEndpoints"); err != nil {
		return nil, err
	}
	defer kol.release()
	var n uint32
	r, _, _ = syscall.SyscallN(kol.yontem(kolSayi), uintptr(unsafe.Pointer(kol)), uintptr(unsafe.Pointer(&n)))
	if err := hr(r, "IMMDeviceCollection::GetCount"); err != nil {
		return nil, err
	}
	vars := ""
	if v, err := varsayilanAygit(num); err == nil {
		vars, _ = aygitKimligi(v)
		v.release()
	}
	var l []AygitBilgisi
	for i := uint32(0); i < n && len(l) < aygitListeSiniri; i++ {
		var a *comNesne
		r, _, _ = syscall.SyscallN(kol.yontem(kolOge), uintptr(unsafe.Pointer(kol)), uintptr(i), uintptr(unsafe.Pointer(&a)))
		if hr(r, "IMMDeviceCollection::Item") != nil || a == nil {
			continue
		}
		kimlik, err := aygitKimligi(a)
		ad := aygitAdi(a)
		a.release()
		if err != nil || kimlik == "" {
			continue
		}
		l = append(l, AygitBilgisi{Ad: ad, Kimlik: kimlik, Varsayilan: kimlik == vars})
	}
	return l, nil
}

// seciliAygit, secime uyan etkin aygiti acar (once kimlikle, olmazsa
// listede ada gore); yoksa nil.
func seciliAygit(num *comNesne, s AygitSecimi) *comNesne {
	if a := aygitGetir(num, s.Kimlik); a != nil {
		return a
	}
	if s.Ad == "" {
		return nil
	}
	l, err := aygitListesi(num)
	if err != nil {
		return nil
	}
	if i := AygitBul(l, AygitSecimi{Ad: s.Ad}); i >= 0 {
		return aygitGetir(num, l[i].Kimlik)
	}
	return nil
}

// comBaslat, bu is parcaciginda COM'u (MTA) baslatir; zaten baslatilmissa
// (S_FALSE) da basarilidir. Basariliysa CoUninitialize cagrilmalidir.
func comBaslat() error {
	err := windows.CoInitializeEx(0, windows.COINIT_MULTITHREADED)
	if err == nil || err == syscall.Errno(1) { // S_FALSE
		return nil
	}
	return err
}

// Aygitlar, etkin kayit aygitlarinin listesidir (salt okunur: hicbir aygit
// acilmaz, sistem ayari degismez). Kendi kilitli is parcaciginda COM kurar;
// her goroutine'den cagrilabilir.
func Aygitlar() ([]AygitBilgisi, error) {
	type sonuc struct {
		l   []AygitBilgisi
		err error
	}
	k := make(chan sonuc, 1)
	go func() {
		runtime.LockOSThread()
		defer runtime.UnlockOSThread()
		if err := comBaslat(); err != nil {
			k <- sonuc{err: fmt.Errorf("COM başlatılamadı: %w", err)}
			return
		}
		defer windows.CoUninitialize()
		num, err := numaralandiriciKur()
		if err != nil {
			k <- sonuc{err: err}
			return
		}
		defer num.release()
		l, err := aygitListesi(num)
		k <- sonuc{l, err}
	}()
	s := <-k
	return s.l, s.err
}

func istemciEtkinlestir(a *comNesne) (*comNesne, error) {
	var p *comNesne
	r, _, _ := syscall.SyscallN(a.yontem(aygitEtkinlestir), uintptr(unsafe.Pointer(a)), uintptr(unsafe.Pointer(&iidIAudioClient)), clsctxAll, 0, uintptr(unsafe.Pointer(&p)))
	if err := hr(r, "IMMDevice::Activate(IAudioClient)"); err != nil {
		return nil, err
	}
	return p, nil
}

// hamIste, IAudioClient2 ile ham (RAW, sistem ses islemesi yok) akis ister.
func hamIste(ist *comNesne) bool {
	i2, err := ist.queryInterface(&iidIAudioClient2)
	if err != nil {
		return false
	}
	defer i2.release()
	oz := istemciOzellikleri{Boyut: uint32(unsafe.Sizeof(istemciOzellikleri{})), Secenek: audclntStreamoptionsRaw}
	r, _, _ := syscall.SyscallN(i2.yontem(ist2IstemciOzel), uintptr(unsafe.Pointer(i2)), uintptr(unsafe.Pointer(&oz)))
	return hr(r, "SetClientProperties") == nil
}

// karisimBicimi, paylasimli kipin karisim bicimini okur ve cozer; donen
// isaretci Initialize'a verilip CoTaskMemFree ile birakilmalidir.
func karisimBicimi(ist *comNesne) (*byte, Bicim, error) {
	var p *byte
	r, _, _ := syscall.SyscallN(ist.yontem(istKarisimBicimi), uintptr(unsafe.Pointer(ist)), uintptr(unsafe.Pointer(&p)))
	if err := hr(r, "GetMixFormat"); err != nil {
		return nil, Bicim{}, err
	}
	b, err := bicimCoz(unsafe.Slice(p, bicimUzunlugu(unsafe.Slice(p, 18))))
	if err != nil {
		windows.CoTaskMemFree(unsafe.Pointer(p))
		return nil, Bicim{}, err
	}
	return p, b, nil
}

// bicimUzunlugu, WAVEFORMATEX basligina gore okunacak bayt sayisidir:
// WAVEFORMATEXTENSIBLE (etiket 0xFFFE, cbSize >= 22) icin 40, digerleri 18.
func bicimUzunlugu(h []byte) int {
	if binary.LittleEndian.Uint16(h[0:]) == 0xFFFE && binary.LittleEndian.Uint16(h[16:]) >= 22 {
		return 40
	}
	return 18
}

// bicimCoz, WAVEFORMATEX (18 bayt) ya da WAVEFORMATEXTENSIBLE (40 bayt)
// baytlarini cozer.
func bicimCoz(h []byte) (Bicim, error) {
	etiket := binary.LittleEndian.Uint16(h[0:])
	b := Bicim{
		Kanal: int(binary.LittleEndian.Uint16(h[2:])),
		Hz:    int(binary.LittleEndian.Uint32(h[4:])),
		Blok:  int(binary.LittleEndian.Uint16(h[12:])),
	}
	bit := int(binary.LittleEndian.Uint16(h[14:]))
	b.Gecerl = bit
	if etiket == 0xFFFE && len(h) >= 40 {
		b.Gecerl = int(binary.LittleEndian.Uint16(h[18:]))
		// KSDATAFORMAT_SUBTYPE_*: Data1 bicim etiketidir, kalan 00000000-0010-8000-00AA00389B71.
		etiket = uint16(binary.LittleEndian.Uint32(h[24:]))
	}
	switch {
	case etiket == 3 && bit == 32:
		b.Tur = OrnekFloat32
	case etiket == 3 && bit == 64:
		b.Tur = OrnekFloat64
	case etiket == 1 && bit == 16:
		b.Tur = OrnekPCM16
	case etiket == 1 && bit == 24:
		b.Tur = OrnekPCM24
	case etiket == 1 && bit == 32:
		b.Tur = OrnekPCM32
	default:
		return Bicim{}, fmt.Errorf("desteklenmeyen karışım biçimi: etiket 0x%X, %d bit", etiket, bit)
	}
	return b, nil
}
