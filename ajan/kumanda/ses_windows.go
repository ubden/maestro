//go:build windows && amd64

package kumanda

// Core Audio (MMDevice + IAudioEndpointVolume): varsayilan cikis aygitinin
// ses duzeyi ve sessizligi; tam deger (0-100) okunur ve ayarlanir, ses tusu
// gibi ekranda gosterge cikarmaz. Yontem siralari Windows SDK
// (mmdeviceapi.h, endpointvolume.h) arayuz tanimlarindandir.

import (
	"errors"
	"math"
	"syscall"
	"unsafe"

	"golang.org/x/sys/windows"

	"github.com/ubden/maestro/protokol"
)

var (
	clsidMMDeviceEnumerator = windows.GUID{Data1: 0xBCDE0395, Data2: 0xE52F, Data3: 0x467C, Data4: [8]byte{0x8E, 0x3D, 0xC4, 0x57, 0x92, 0x91, 0x69, 0x2E}}
	iidIMMDeviceEnumerator  = windows.GUID{Data1: 0xA95664D2, Data2: 0x9614, Data3: 0x4F35, Data4: [8]byte{0xA7, 0x46, 0xDE, 0x8D, 0xB6, 0x36, 0x17, 0xE6}}
	iidIAudioEndpointVolume = windows.GUID{Data1: 0x5CDF2C82, Data2: 0x841E, Data3: 0x4546, Data4: [8]byte{0x97, 0x22, 0x0C, 0xF7, 0x40, 0x78, 0x22, 0x9A}}
)

// Vtable siralari (0-2 IUnknown).
const (
	numVarsayilanUc   = 4  // IMMDeviceEnumerator::GetDefaultAudioEndpoint
	aygitEtkinlestir  = 3  // IMMDevice::Activate
	hacimDuzeyAyarla  = 7  // IAudioEndpointVolume::SetMasterVolumeLevelScalar(float, LPCGUID)
	hacimDuzeyOku     = 9  // GetMasterVolumeLevelScalar(float*)
	hacimSessizAyarla = 14 // SetMute(BOOL, LPCGUID)
	hacimSessizOku    = 15 // GetMute(BOOL*)
)

// hacimle, varsayilan cikis aygitinin IAudioEndpointVolume'u ile f'yi
// cagirir (MTA is parcaciginda).
func hacimle(f func(v *comNesne) error) error {
	return comIsParcacigi(false, func() error {
		var en *comNesne
		if r, _, _ := pCoCreateInstance.Call(uintptr(unsafe.Pointer(&clsidMMDeviceEnumerator)), 0, 0x17, uintptr(unsafe.Pointer(&iidIMMDeviceEnumerator)), uintptr(unsafe.Pointer(&en))); int32(r) < 0 || en == nil {
			return hr(r, "CoCreateInstance(MMDeviceEnumerator)")
		}
		defer en.birak()
		var aygit *comNesne
		if r, _, _ := syscall.SyscallN(en.yontem(numVarsayilanUc), uintptr(unsafe.Pointer(en)), 0 /* eRender */, 0 /* eConsole */, uintptr(unsafe.Pointer(&aygit))); int32(r) < 0 || aygit == nil {
			return hr(r, "GetDefaultAudioEndpoint (ses çıkış aygıtı yok)")
		}
		defer aygit.birak()
		var v *comNesne
		if r, _, _ := syscall.SyscallN(aygit.yontem(aygitEtkinlestir), uintptr(unsafe.Pointer(aygit)), uintptr(unsafe.Pointer(&iidIAudioEndpointVolume)), 0x17, 0, uintptr(unsafe.Pointer(&v))); int32(r) < 0 || v == nil {
			return hr(r, "Activate(IAudioEndpointVolume)")
		}
		defer v.birak()
		return f(v)
	})
}

func sesOku(v *comNesne) (protokol.SesDurumu, error) {
	var duzey float32
	if r, _, _ := syscall.SyscallN(v.yontem(hacimDuzeyOku), uintptr(unsafe.Pointer(v)), uintptr(unsafe.Pointer(&duzey))); int32(r) < 0 {
		return protokol.SesDurumu{}, hr(r, "GetMasterVolumeLevelScalar")
	}
	var sessiz int32
	if r, _, _ := syscall.SyscallN(v.yontem(hacimSessizOku), uintptr(unsafe.Pointer(v)), uintptr(unsafe.Pointer(&sessiz))); int32(r) < 0 {
		return protokol.SesDurumu{}, hr(r, "GetMute")
	}
	if math.IsNaN(float64(duzey)) {
		return protokol.SesDurumu{}, errors.New("ses düzeyi okunamadı")
	}
	return protokol.SesDurumu{Seviye: int(math.Round(float64(duzey) * 100)), Sessiz: sessiz != 0}, nil
}

func (gercek) Ses() (protokol.SesDurumu, error) {
	var s protokol.SesDurumu
	err := hacimle(func(v *comNesne) error {
		var e error
		s, e = sesOku(v)
		return e
	})
	return s, err
}

func (gercek) SesAyarla(seviye *int, sessiz *bool) (protokol.SesDurumu, error) {
	var s protokol.SesDurumu
	err := hacimle(func(v *comNesne) error {
		if seviye != nil {
			d := float32(min(max(*seviye, 0), 100)) / 100
			// float ikinci argumandir: Go'nun Windows cagri koprusu (asmstdcall)
			// ilk dort argumani XMM0-3'e de kopyalar, bitler XMM1'e duser.
			if r, _, _ := syscall.SyscallN(v.yontem(hacimDuzeyAyarla), uintptr(unsafe.Pointer(v)), uintptr(math.Float32bits(d)), 0); int32(r) < 0 {
				return hr(r, "SetMasterVolumeLevelScalar")
			}
		}
		if sessiz != nil {
			b := uintptr(0)
			if *sessiz {
				b = 1
			}
			if r, _, _ := syscall.SyscallN(v.yontem(hacimSessizAyarla), uintptr(unsafe.Pointer(v)), b, 0); int32(r) < 0 {
				return hr(r, "SetMute")
			}
		}
		var e error
		s, e = sesOku(v)
		return e
	})
	return s, err
}
