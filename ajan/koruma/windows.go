//go:build windows

package koruma

import (
	"bytes"
	"context"
	"encoding/base64"
	"encoding/binary"
	"errors"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strconv"
	"strings"
	"syscall"
	"time"
	"unicode/utf16"
	"unsafe"

	"golang.org/x/sys/windows"
	"golang.org/x/sys/windows/registry"
	"golang.org/x/sys/windows/svc"
	"golang.org/x/sys/windows/svc/mgr"

	"github.com/ubden/maestro/protokol"
)

func init() {
	ortamGenislet = func(s string) string {
		if !strings.Contains(s, "%") {
			return s
		}
		if v, err := registry.ExpandString(s); err == nil {
			return v
		}
		return s
	}
}

// PowerShellSuresi, tek bir betik calistirmasinin en uzun suresidir.
const PowerShellSuresi = 60 * time.Second

// psDefender, Defender'in Windows PowerShell 5.1 uygulamasidir.
type psDefender struct {
	powershell string
	sure       time.Duration
}

// powerShellYolu, sistem klasorundeki Windows PowerShell'dir (PATH'e
// bakilmaz: SYSTEM olarak calisan servis yol aramasina guvenmez).
func powerShellYolu() string {
	d, err := windows.GetSystemDirectory()
	if err != nil || d == "" {
		d = `C:\Windows\System32`
	}
	return filepath.Join(d, "WindowsPowerShell", "v1.0", "powershell.exe")
}

// kodlanmisBetik, Betik'in -EncodedCommand bicimidir (UTF-16LE, base64).
func kodlanmisBetik() string {
	u := utf16.Encode([]rune(Betik))
	b := make([]byte, 2*len(u))
	for i, c := range u {
		binary.LittleEndian.PutUint16(b[2*i:], c)
	}
	return base64.StdEncoding.EncodeToString(b)
}

// sinirliTampon, en cok n bayt tutan yazicidir (fazlasi atilir).
type sinirliTampon struct {
	bytes.Buffer
	n int
}

func (t *sinirliTampon) Write(p []byte) (int, error) {
	if kalan := t.n - t.Len(); kalan > 0 {
		if len(p) > kalan {
			t.Buffer.Write(p[:kalan])
		} else {
			t.Buffer.Write(p)
		}
	}
	return len(p), nil
}

// Calistir, Defender.Calistir'dir: betigi pencere acmadan, profilsiz ve
// etkilesimsiz calistirir; islem ve yol yalniz ortam degiskeniyle gider.
func (p *psDefender) Calistir(ctx context.Context, islem, yol string) (*DefenderRaporu, error) {
	cikti, err := p.hamCalistir(ctx, islem, yol)
	if cikti == nil {
		return nil, err
	}
	r, perr := RaporCoz(cikti)
	if perr != nil {
		if err != nil {
			return nil, fmt.Errorf("PowerShell çalıştırılamadı: %w", err)
		}
		return nil, perr
	}
	return r, nil
}

// hamCalistir, betigi calistirir ve standart ciktisini dondurur (zaman
// asiminda nil).
func (p *psDefender) hamCalistir(ctx context.Context, islem, yol string) ([]byte, error) {
	ctx, iptal := context.WithTimeout(ctx, p.sure)
	defer iptal()
	cmd := exec.CommandContext(ctx, p.powershell, "-NoLogo", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-EncodedCommand", kodlanmisBetik())
	cmd.Env = append(os.Environ(), "MAESTRO_KORUMA_ISLEM="+islem, "MAESTRO_KORUMA_YOL="+yol)
	cmd.SysProcAttr = &syscall.SysProcAttr{HideWindow: true, CreationFlags: windows.CREATE_NO_WINDOW}
	cmd.WaitDelay = 5 * time.Second
	cikti := &sinirliTampon{n: 1 << 20}
	hataCikti := &sinirliTampon{n: 8 << 10}
	cmd.Stdout, cmd.Stderr = cikti, hataCikti
	err := cmd.Run()
	if ctx.Err() != nil {
		return nil, fmt.Errorf("PowerShell %s içinde bitmedi", p.sure)
	}
	return cikti.Bytes(), err
}

// Ilke, Defender.Ilke'dir: kayit defterinden okunur (okunamayan deger yok sayilir).
func (p *psDefender) Ilke() Ilke {
	return Ilke{
		YerelBirlesmeKapali: degerBir(`SOFTWARE\Policies\Microsoft\Windows Defender`, "DisableLocalAdminMerge") ||
			degerBir(`SOFTWARE\Policies\Microsoft\Windows Defender\Policy Manager`, "DisableLocalAdminMerge") ||
			degerBir(`SOFTWARE\Microsoft\PolicyManager\current\device\Defender`, "DisableLocalAdminMerge"),
		DislamaKurcalamaKorumali: degerBir(`SOFTWARE\Microsoft\Windows Defender\Features`, "TPExclusions"),
	}
}

// edrDurumu, Windows'ta EDROkuyucu'dur: Microsoft Defender for Endpoint
// sinyallerini kayit defterinden ve hizmet yoneticisinden salt okur.
type edrDurumu struct{}

// AtpDurumYolu, EDR onboarding durumunun kayit defteri yoludur.
const AtpDurumYolu = `SOFTWARE\Microsoft\Windows Advanced Threat Protection\Status`

// OnboardingDurumu, OnboardingState degerini okur (1 = onboarded; okunamazsa -1).
func (edrDurumu) OnboardingDurumu() int {
	k, err := registry.OpenKey(registry.LOCAL_MACHINE, AtpDurumYolu, registry.QUERY_VALUE|registry.WOW64_64KEY)
	if err != nil {
		return -1
	}
	defer k.Close()
	if v, _, err := k.GetIntegerValue("OnboardingState"); err == nil {
		return int(v)
	}
	return -1
}

// SenseCalisiyor, Sense (Defender for Endpoint sensoru) hizmetinin kurulu ve
// calisir durumda olup olmadigidir.
func (edrDurumu) SenseCalisiyor() bool {
	m, err := mgr.Connect()
	if err != nil {
		return false
	}
	defer m.Disconnect()
	s, err := m.OpenService("Sense")
	if err != nil {
		return false // hizmet yok (EDR kurulu degil)
	}
	defer s.Close()
	st, err := s.Query()
	if err != nil {
		return false
	}
	return st.State == svc.Running
}

// degerBir, HKLM altindaki degerin 1 olup olmadigini soyler.
func degerBir(yol, ad string) bool {
	k, err := registry.OpenKey(registry.LOCAL_MACHINE, yol, registry.QUERY_VALUE|registry.WOW64_64KEY)
	if err != nil {
		return false
	}
	defer k.Close()
	if v, _, err := k.GetIntegerValue(ad); err == nil {
		return v == 1
	}
	if s, _, err := k.GetStringValue(ad); err == nil {
		v, err := strconv.Atoi(strings.TrimSpace(s))
		return err == nil && v == 1
	}
	return false
}

// KilitAdi, kurulum ve servisin paylastigi surecler arasi kilittir.
// Global ad alani SeCreateGlobalPrivilege ister (servis ve yukseltilmis
// yonetici); erisim listesi yalniz SYSTEM ve Administrators.
const KilitAdi = `Global\MaestroAjanKoruma`

const kilitSDDL = "D:P(A;;GA;;;SY)(A;;GA;;;BA)"

// kilitAl, adli bir mutex ile surecler arasi kilit kurar. Mutex sahipligi
// is parcacigina baglidir: cagiran runtime.LockOSThread altinda olmalidir.
func kilitAl(ad string) func(time.Duration) (func(), error) {
	return func(sure time.Duration) (func(), error) {
		sd, err := windows.SecurityDescriptorFromString(kilitSDDL)
		if err != nil {
			return nil, err
		}
		sa := &windows.SecurityAttributes{Length: uint32(unsafe.Sizeof(windows.SecurityAttributes{})), SecurityDescriptor: sd}
		adp, err := windows.UTF16PtrFromString(ad)
		if err != nil {
			return nil, err
		}
		h, err := windows.CreateMutex(sa, false, adp)
		if h == 0 {
			return nil, fmt.Errorf("kilit açılamadı: %w", err)
		}
		olay, err := windows.WaitForSingleObject(h, uint32(sure/time.Millisecond))
		switch olay {
		case windows.WAIT_OBJECT_0, windows.WAIT_ABANDONED:
			return func() {
				_ = windows.ReleaseMutex(h)
				_ = windows.CloseHandle(h)
			}, nil
		case uint32(windows.WAIT_TIMEOUT):
			_ = windows.CloseHandle(h)
			return nil, fmt.Errorf("%s içinde kilit alınamadı", sure)
		}
		_ = windows.CloseHandle(h)
		if err == nil {
			err = errors.New("bilinmeyen bekleme sonucu")
		}
		return nil, err
	}
}

// comBaslat, bu is parcaciginda COM'u (MTA) baslatir; bitir'i dondurur.
func comBaslat() (func(), error) {
	err := windows.CoInitializeEx(0, windows.COINIT_MULTITHREADED)
	switch {
	case err == nil, errors.Is(err, syscall.Errno(1)): // S_OK, S_FALSE
		return windows.CoUninitialize, nil
	case errors.Is(err, syscall.Errno(0x80010106)): // RPC_E_CHANGED_MODE: zaten STA; kullanilabilir
		return func() {}, nil
	}
	return nil, fmt.Errorf("COM başlatılamadı: %w", err)
}

// gercekOrtam, Windows'taki gercek ortamdir.
func gercekOrtam(veri, program string, gunluk func(string)) Ortam {
	o := Ortam{
		Program: program,
		DuvarAc: func() (GuvenlikDuvari, func(), error) {
			d, err := comDuvarAc()
			if err != nil {
				return nil, nil, err
			}
			return d, d.kapat, nil
		},
		Defender: &psDefender{powershell: powerShellYolu(), sure: PowerShellSuresi},
		EDR:      edrDurumu{},
		Kilit:    kilitAl(KilitAdi),
		Gunluk:   gunluk,
	}
	if veri != "" {
		o.Ayar, o.AyarHata = AyarOku(veri)
	} else {
		o.Ayar = VarsayilanAyar()
	}
	return o
}

// Denetle, servis acilisinda ve kurulumda calisan tam denetimdir: veri
// klasorundeki ayari okur, kilitli bir is parcaciginda COM'u baslatir ve
// Sagla'yi calistirir. Yukseltilmis (yonetici ya da SYSTEM) surec ister.
func Denetle(ctx context.Context, veri, program string, gunluk func(string)) protokol.KorumaBilgisi {
	runtime.LockOSThread()
	defer runtime.UnlockOSThread()
	bitir, err := comBaslat()
	if err != nil {
		return protokol.KorumaBilgisi{GuvenlikDuvari: durumHata, Defender: durumHata, Ayrinti: err.Error(), Zaman: time.Now().UTC()}
	}
	defer bitir()
	return Sagla(ctx, gercekOrtam(veri, program, gunluk))
}

// Temizle, kaldirmada (ya da kur ile kapatilan koruma icin) bizim kural
// ve dislamamizi kaldirir; yapilanlari satir olarak dondurur.
func Temizle(ctx context.Context, program string, duvar, defender bool, gunluk func(string)) []string {
	runtime.LockOSThread()
	defer runtime.UnlockOSThread()
	bitir, err := comBaslat()
	if err != nil {
		return []string{err.Error()}
	}
	defer bitir()
	return Kaldir(ctx, gercekOrtam("", program, gunluk), duvar, defender)
}
