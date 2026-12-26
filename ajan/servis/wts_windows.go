//go:build windows

package servis

import (
	"errors"
	"fmt"
	"unsafe"

	"golang.org/x/sys/windows"
)

var (
	wtsapi32                       = windows.NewLazySystemDLL("wtsapi32.dll")
	procWTSQuerySessionInformation = wtsapi32.NewProc("WTSQuerySessionInformationW")
)

const (
	wtsSessionInfoEx       = 25 // WTS_INFO_CLASS.WTSSessionInfoEx
	wtsSessionStateLock    = 0  // WTS_SESSIONSTATE_LOCK
	wtsSessionStateUnlock  = 1  // WTS_SESSIONSTATE_UNLOCK
	wtsCurrentServerHandle = 0
)

// wtsInfoExLevel1, WTSINFOEX_LEVEL1_W'dir. Yalniz bastaki alanlar okunur;
// yapinin geri kalani sistemin ayirdigi tamponda durur.
type wtsInfoExLevel1 struct {
	SessionID      uint32
	SessionState   uint32
	SessionFlags   int32
	WinStationName [33]uint16
	UserName       [21]uint16
	DomainName     [18]uint16
}

// wtsInfoEx, WTSINFOEXW'dir: Level'dan sonra birlik 8 bayta hizalanir
// (icinde LARGE_INTEGER var).
type wtsInfoEx struct {
	Level uint32
	_     uint32
	Data  wtsInfoExLevel1
}

// wtsOturum, sistemdeki tek etkilesimli oturumdur.
type wtsOturum struct {
	kimlik    uint32
	durum     uint32 // WTSActive, WTSDisconnected...
	kullanici string
	alan      string
	kilitli   bool
	konsol    bool
}

// oturumAyrintisi, oturumun kullanicisini ve kilit durumunu okur. Windows 7
// ve 2008 R2'de SessionFlags ters doner (bilinen hata); desteklenen surumler
// (10/11) etkilenmez.
func oturumAyrintisi(kimlik uint32) (kullanici, alan string, kilitli bool, err error) {
	if err := procWTSQuerySessionInformation.Find(); err != nil {
		return "", "", false, err
	}
	var bilgi *wtsInfoEx // sistemin ayirdigi tampon (WTSFreeMemory ile birakilir)
	var n uint32
	r, _, e := procWTSQuerySessionInformation.Call(wtsCurrentServerHandle, uintptr(kimlik), wtsSessionInfoEx,
		uintptr(unsafe.Pointer(&bilgi)), uintptr(unsafe.Pointer(&n)))
	if r == 0 || bilgi == nil {
		return "", "", false, e
	}
	defer windows.WTSFreeMemory(uintptr(unsafe.Pointer(bilgi)))
	if uintptr(n) < unsafe.Sizeof(wtsInfoEx{}) {
		return "", "", false, errors.New("WTSSessionInfoEx yanıtı kısa")
	}
	if bilgi.Level != 1 {
		return "", "", false, fmt.Errorf("WTSSessionInfoEx düzeyi %d", bilgi.Level)
	}
	kullanici = windows.UTF16ToString(bilgi.Data.UserName[:])
	alan = windows.UTF16ToString(bilgi.Data.DomainName[:])
	kilitli = bilgi.Data.SessionFlags == wtsSessionStateLock
	return kullanici, alan, kilitli, nil
}

// oturumlariListele, kullanicisi olan etkin ve bagli olmayan (Active,
// Disconnected) oturumlari listeler; oturum 0 (servisler) atlanir.
func oturumlariListele() ([]wtsOturum, error) {
	var p *windows.WTS_SESSION_INFO
	var n uint32
	if err := windows.WTSEnumerateSessions(wtsCurrentServerHandle, 0, 1, &p, &n); err != nil {
		return nil, err
	}
	defer windows.WTSFreeMemory(uintptr(unsafe.Pointer(p)))
	konsol := windows.WTSGetActiveConsoleSessionId()
	var liste []wtsOturum
	for _, o := range unsafe.Slice(p, n) {
		if o.SessionID == 0 || (o.State != windows.WTSActive && o.State != windows.WTSDisconnected) {
			continue
		}
		k := wtsOturum{kimlik: o.SessionID, durum: o.State, konsol: o.SessionID == konsol}
		kullanici, alan, kilitli, err := oturumAyrintisi(o.SessionID)
		if err != nil || kullanici == "" {
			continue // oturum acma ekrani: kullanici yok
		}
		k.kullanici, k.alan, k.kilitli = kullanici, alan, kilitli
		liste = append(liste, k)
	}
	return liste, nil
}

// kullaniciBelirteci, oturumdaki kullanicinin birincil belirtecinin kopyasini
// alir (WTSQueryUserToken yalniz SYSTEM'de calisir). Yukseltilmis (bagli)
// belirtec kullanilmaz: parca kullanicinin olagan, orta butunluk duzeyindeki
// belirteciyle calisir.
func kullaniciBelirteci(kimlik uint32) (windows.Token, error) {
	var t windows.Token
	if err := windows.WTSQueryUserToken(kimlik, &t); err != nil {
		return 0, fmt.Errorf("WTSQueryUserToken: %w", err)
	}
	defer t.Close()
	var birincil windows.Token
	if err := windows.DuplicateTokenEx(t, windows.MAXIMUM_ALLOWED, nil, windows.SecurityImpersonation, windows.TokenPrimary, &birincil); err != nil {
		return 0, fmt.Errorf("DuplicateTokenEx: %w", err)
	}
	return birincil, nil
}

// belirtecSID, belirtecin kullanici SID'idir.
func belirtecSID(t windows.Token) (string, error) {
	tu, err := t.GetTokenUser()
	if err != nil {
		return "", err
	}
	return tu.User.Sid.String(), nil
}

// oturumKullaniciSID, oturumdaki kullanicinin SID'idir (SYSTEM gerekir).
func oturumKullaniciSID(kimlik uint32) (string, error) {
	t, err := kullaniciBelirteci(kimlik)
	if err != nil {
		return "", err
	}
	defer t.Close()
	return belirtecSID(t)
}

// kullaniciOlarakBaslat, exe'yi oturumdaki kullanici olarak, o oturumun
// etkilesimli masaustunde (winsta0\default), kullanicinin ortam blogu ve
// profil klasoruyle baslatir. Konsol penceresi acilmaz (CREATE_NO_WINDOW).
// Surec tutamagini ve kimligini dondurur.
func kullaniciOlarakBaslat(kimlik uint32, exe string, arg []string) (windows.Handle, uint32, error) {
	t, err := kullaniciBelirteci(kimlik)
	if err != nil {
		return 0, 0, err
	}
	defer t.Close()
	var ortam *uint16
	if err := windows.CreateEnvironmentBlock(&ortam, t, false); err != nil {
		return 0, 0, fmt.Errorf("CreateEnvironmentBlock: %w", err)
	}
	defer windows.DestroyEnvironmentBlock(ortam)
	profil, err := t.GetUserProfileDirectory()
	if err != nil {
		profil = ""
	}
	exe16, err := windows.UTF16PtrFromString(exe)
	if err != nil {
		return 0, 0, err
	}
	satir16, err := windows.UTF16PtrFromString(windows.ComposeCommandLine(append([]string{exe}, arg...)))
	if err != nil {
		return 0, 0, err
	}
	masaustu, _ := windows.UTF16PtrFromString(`winsta0\default`)
	var dizin *uint16
	if profil != "" {
		dizin, _ = windows.UTF16PtrFromString(profil)
	}
	si := &windows.StartupInfo{Desktop: masaustu}
	si.Cb = uint32(unsafe.Sizeof(*si))
	var pi windows.ProcessInformation
	bayrak := uint32(windows.CREATE_UNICODE_ENVIRONMENT | windows.CREATE_NO_WINDOW | windows.CREATE_DEFAULT_ERROR_MODE)
	if err := windows.CreateProcessAsUser(t, exe16, satir16, nil, nil, false, bayrak, ortam, dizin, si, &pi); err != nil {
		return 0, 0, fmt.Errorf("CreateProcessAsUser: %w", err)
	}
	windows.CloseHandle(pi.Thread)
	return pi.Process, pi.ProcessId, nil
}
