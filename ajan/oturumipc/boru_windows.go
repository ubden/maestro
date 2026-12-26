//go:build windows

package oturumipc

import (
	"context"
	"errors"
	"fmt"
	"net"
	"path/filepath"
	"strconv"
	"strings"
	"unsafe"

	"github.com/Microsoft/go-winio"
	"golang.org/x/sys/windows"
)

// VarsayilanOnek, kurulu servisin boru adi onekidir.
const VarsayilanOnek = "maestro-ajan"

// OnplanOnek, "servis --onplan" (gelistirme) kipinin boru onekidir; kurulu
// servisle karismaz.
const OnplanOnek = "maestro-ajan-onplan"

// IstemciErisimi, boru istemcilerinin istedigi ve SDDL'de istemcilere
// verilen erisimdir: okuma, yazma, ozellik ve eşzamanlama; FILE_APPEND_DATA
// (adli boruda FILE_CREATE_PIPE_INSTANCE) yoktur, boylece istemci ayni adla
// sahte boru ornegi acamaz. GENERIC_WRITE bu biti icerdigi icin istemciler
// GENERIC_* yerine bu maskeyle baglanir.
const IstemciErisimi = windows.FILE_READ_DATA | windows.FILE_WRITE_DATA |
	windows.FILE_READ_EA | windows.FILE_WRITE_EA |
	windows.FILE_READ_ATTRIBUTES | windows.FILE_WRITE_ATTRIBUTES |
	windows.READ_CONTROL | windows.SYNCHRONIZE // 0x12019b

// Bilinen SID'ler (SDDL kisaltmalari).
const (
	SIDSistem      = "SY" // LocalSystem
	SIDYoneticiler = "BA" // BUILTIN\Administrators
	SIDOturumAcmis = "AU" // Authenticated Users
)

// BoruYolu, onek ve ekten boru yolunu kurar: \\.\pipe\<onek>-<ek>.
func BoruYolu(onek, ek string) string {
	return `\\.\pipe\` + onek + "-" + ek
}

// OturumBorusu, oturumun boru yoludur.
func OturumBorusu(onek string, oturum uint32) string {
	return BoruYolu(onek, "oturum-"+strconv.FormatUint(uint64(oturum), 10))
}

// DenetimBorusu, yalniz yoneticilere acik denetim borusudur.
func DenetimBorusu(onek string) string { return BoruYolu(onek, "denetim") }

// DurumBorusu, oturum acmis her kullaniciya acik salt okunur durum borusudur.
func DurumBorusu(onek string) string { return BoruYolu(onek, "durum") }

// SDDL, boru icin guvenlik tanimlayicisi kurar: tam'daki SID'ler tam erisim
// (GA; yeni boru ornegi acabilir), istemci'dekiler yalniz IstemciErisimi
// alir. D:P devralmayi keser. SID'ler SDDL kisaltmasi (SY, BA, AU) ya da
// S-1-... bicimindedir.
func SDDL(tam []string, istemci []string) string {
	var b strings.Builder
	b.WriteString("D:P")
	for _, s := range tam {
		b.WriteString("(A;;GA;;;" + s + ")")
	}
	for _, s := range istemci {
		fmt.Fprintf(&b, "(A;;0x%x;;;%s)", uint32(IstemciErisimi), s)
	}
	return b.String()
}

// Dinle, boruyu verilen SDDL ile acar. Ayni adla boru zaten varsa hata
// doner (boru isgaline karsi: baskasinin actigi boru kullanilmaz).
func Dinle(yol, sddl string) (net.Listener, error) {
	return winio.ListenPipe(yol, &winio.PipeConfig{
		SecurityDescriptor: sddl,
		InputBufferSize:    64 << 10,
		OutputBufferSize:   64 << 10,
	})
}

// Baglan, boruya IstemciErisimi ile baglanir. Boru yoksa hemen hata doner;
// mesgulse baglam bitene dek dener.
func Baglan(ctx context.Context, yol string) (net.Conn, error) {
	return winio.DialPipeAccess(ctx, yol, IstemciErisimi)
}

// BoruYok, Baglan hatasinin borunun hic olmamasindan geldigini soyler.
func BoruYok(err error) bool {
	return errors.Is(err, windows.ERROR_FILE_NOT_FOUND) || errors.Is(err, windows.ERROR_PATH_NOT_FOUND)
}

type tutamakli interface{ Fd() uintptr }

// IstemciPID, sunucu tarafindaki baglantinin karsi ucundaki surecin kimligidir.
func IstemciPID(c net.Conn) (uint32, error) {
	t, ok := c.(tutamakli)
	if !ok {
		return 0, errors.New("bağlantı boru değil")
	}
	var pid uint32
	if err := windows.GetNamedPipeClientProcessId(windows.Handle(t.Fd()), &pid); err != nil {
		return 0, err
	}
	return pid, nil
}

// SunucuPID, istemci tarafindaki baglantinin sunucu surecinin kimligidir.
func SunucuPID(c net.Conn) (uint32, error) {
	t, ok := c.(tutamakli)
	if !ok {
		return 0, errors.New("bağlantı boru değil")
	}
	var pid uint32
	if err := windows.GetNamedPipeServerProcessId(windows.Handle(t.Fd()), &pid); err != nil {
		return 0, err
	}
	return pid, nil
}

var procGetNamedPipeServerSessionId = windows.NewLazySystemDLL("kernel32.dll").NewProc("GetNamedPipeServerSessionId")

// SunucuOturumu, borunun sunucu ucunun Windows oturum numarasini dondurur.
// Sureci acmayi gerektirmez: siradan kullanici LocalSystem servis surecine
// ProcessIdToSessionId ile soramaz (ERROR_ACCESS_DENIED), bu cagri ise boru tutamagi uzerinden calisir.
func SunucuOturumu(c net.Conn) (uint32, error) {
	t, ok := c.(tutamakli)
	if !ok {
		return 0, errors.New("bağlantı boru değil")
	}
	var oturum uint32
	r, _, e := procGetNamedPipeServerSessionId.Call(t.Fd(), uintptr(unsafe.Pointer(&oturum)))
	if r == 0 {
		return 0, e
	}
	return oturum, nil
}

// SurecKimligi, bir surecin oturumunu, imaj yolunu ve belirtec kullanicisini tutar.
type SurecKimligi struct {
	PID    uint32
	Oturum uint32
	Imaj   string
	SID    string // belirtec okunamadiysa bos
}

// SurecBilgisi, surecin oturumunu, imajini ve (okunabiliyorsa) belirtec
// kullanicisini okur.
func SurecBilgisi(pid uint32) (SurecKimligi, error) {
	k := SurecKimligi{PID: pid}
	if err := windows.ProcessIdToSessionId(pid, &k.Oturum); err != nil {
		return k, fmt.Errorf("sürecin oturumu okunamadı: %w", err)
	}
	h, err := windows.OpenProcess(windows.PROCESS_QUERY_LIMITED_INFORMATION, false, pid)
	if err != nil {
		return k, fmt.Errorf("süreç açılamadı: %w", err)
	}
	defer windows.CloseHandle(h)
	tampon := make([]uint16, windows.MAX_LONG_PATH)
	n := uint32(len(tampon))
	if err := windows.QueryFullProcessImageName(h, 0, &tampon[0], &n); err != nil {
		return k, fmt.Errorf("sürecin imajı okunamadı: %w", err)
	}
	k.Imaj = windows.UTF16ToString(tampon[:n])
	var tok windows.Token
	if err := windows.OpenProcessToken(h, windows.TOKEN_QUERY, &tok); err == nil {
		if tu, err := tok.GetTokenUser(); err == nil {
			k.SID = tu.User.Sid.String()
		}
		tok.Close()
	}
	return k, nil
}

// uzunYol, yolu tam ve uzun bicime cevirir (8.3 kisa adlar acilir).
func uzunYol(yol string) string {
	if m, err := filepath.Abs(yol); err == nil {
		yol = m
	}
	p, err := windows.UTF16PtrFromString(yol)
	if err != nil {
		return filepath.Clean(yol)
	}
	tampon := make([]uint16, windows.MAX_LONG_PATH)
	n, err := windows.GetLongPathName(p, &tampon[0], uint32(len(tampon)))
	if err != nil || n == 0 || int(n) > len(tampon) {
		return filepath.Clean(yol)
	}
	return filepath.Clean(windows.UTF16ToString(tampon[:n]))
}

// YolEsit, iki dosya yolunun ayni dosyayi gosterip gostermedigini (buyuk/kucuk
// harf ve kisa ad farki gozetmeden) soyler.
func YolEsit(a, b string) bool {
	return strings.EqualFold(uzunYol(a), uzunYol(b))
}

// GecerliKullaniciSID, bu surecin belirtec kullanicisinin SID'idir.
func GecerliKullaniciSID() (string, error) {
	tu, err := windows.GetCurrentProcessToken().GetTokenUser()
	if err != nil {
		return "", err
	}
	return tu.User.Sid.String(), nil
}

// GecerliOturum, bu surecin Windows oturum kimligidir.
func GecerliOturum() uint32 {
	var o uint32
	_ = windows.ProcessIdToSessionId(windows.GetCurrentProcessId(), &o)
	return o
}
