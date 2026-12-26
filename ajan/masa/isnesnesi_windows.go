//go:build windows && amd64

package masa

import (
	"errors"
	"fmt"
	"os"
	"sync"
	"time"
	"unsafe"

	"golang.org/x/sys/windows"
)

// tarayiciCikisi, pencere kapaninca tarayici surecinin kendiliginden
// cikmasi icin beklenen en uzun suredir; sonra is nesnesindeki kalan surecler
// sonlandirilir.
const tarayiciCikisi = 3 * time.Second

// tarayiciIsi, bir WebView2 tarayici surecinin "son tutamac kapaninca
// oldur" (JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE) is nesnesidir. Ayni veri
// klasorunu kullanan pencereler ayni tarayici surecini paylasir; is nesnesi
// tarayici kimligine gore paylasilir ve son pencere kapaninca birakilir.
// Tutamak bu surecte acik kalir: surec (sert de olsa) olunce isletim sistemi
// tutamagi kapatir ve is nesnesindeki her sureci sonlandirir.
type tarayiciIsi struct {
	pid   uint32
	is    windows.Handle
	surec windows.Handle // SYNCHRONIZE: cikisi beklemek icin
	sayac int
}

var (
	pIsProcessInJob = kernel32.NewProc("IsProcessInJob")

	isMu        sync.Mutex
	tarayicilar = map[uint32]*tarayiciIsi{}
)

// tarayiciIsiAl, tarayici surecinin is nesnesini dondurur (yoksa kurar):
// tarayici ve o ana dek dogmus alt surecleri ise konur; sonradan dogan alt
// surecler kendiliginden ise girer.
func tarayiciIsiAl(pid uint32) (*tarayiciIsi, error) {
	if pid == 0 {
		return nil, errors.New("tarayıcı süreç kimliği yok")
	}
	isMu.Lock()
	defer isMu.Unlock()
	if t := tarayicilar[pid]; t != nil {
		t.sayac++
		return t, nil
	}
	is, err := windows.CreateJobObject(nil, nil)
	if err != nil {
		return nil, err
	}
	bilgi := windows.JOBOBJECT_EXTENDED_LIMIT_INFORMATION{}
	bilgi.BasicLimitInformation.LimitFlags = windows.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
	if _, err := windows.SetInformationJobObject(is, windows.JobObjectExtendedLimitInformation, uintptr(unsafe.Pointer(&bilgi)), uint32(unsafe.Sizeof(bilgi))); err != nil {
		windows.CloseHandle(is)
		return nil, err
	}
	h, err := windows.OpenProcess(windows.PROCESS_SET_QUOTA|windows.PROCESS_TERMINATE|windows.SYNCHRONIZE|windows.PROCESS_QUERY_LIMITED_INFORMATION, false, pid)
	if err != nil {
		windows.CloseHandle(is)
		return nil, err
	}
	if err := windows.AssignProcessToJobObject(is, h); err != nil {
		windows.CloseHandle(h)
		windows.CloseHandle(is)
		return nil, err
	}
	// Tarayicinin onceden dogmus alt surecleri (GPU, ag, depolama...). Ise
	// konamayanlar (kendi korumali isinde olanlar) tarayici olunce zaten cikar.
	// Kimligi yeniden kullanilmis bir ebeveynin eski cocugu ise konmasin diye
	// tarayicidan once dogan surec atlanir.
	anaDogum := dogumZamani(h)
	for _, c := range altSurecler(pid) {
		ch, err := windows.OpenProcess(windows.PROCESS_SET_QUOTA|windows.PROCESS_TERMINATE|windows.PROCESS_QUERY_LIMITED_INFORMATION, false, c)
		if err != nil {
			continue
		}
		if d := dogumZamani(ch); anaDogum == 0 || d >= anaDogum {
			_ = windows.AssignProcessToJobObject(is, ch)
		}
		windows.CloseHandle(ch)
	}
	t := &tarayiciIsi{pid: pid, is: is, surec: h, sayac: 1}
	tarayicilar[pid] = t
	return t, nil
}

// birak, pencerenin is nesnesi payini birakir. Son pay birakilinca tarayici
// surecinin cikmasi en cok bekle kadar beklenir, sonra is nesnesinde kalan
// her surec sonlandirilir ve tutamaklar kapanir.
func (t *tarayiciIsi) birak(bekle time.Duration) {
	isMu.Lock()
	t.sayac--
	if t.sayac > 0 {
		isMu.Unlock()
		return
	}
	delete(tarayicilar, t.pid)
	isMu.Unlock()
	_, _ = windows.WaitForSingleObject(t.surec, uint32(bekle/time.Millisecond))
	// Kalanlar sonlandirilir ve gercekten cikmalari (en cok 2 sn) beklenir:
	// TerminateJobObject sonlandirmayi baslatir, bitmesini beklemez.
	var kalan []windows.Handle
	for _, pid := range isSurecleri(t.is) {
		if h, err := windows.OpenProcess(windows.SYNCHRONIZE, false, pid); err == nil {
			kalan = append(kalan, h)
		}
	}
	_ = windows.TerminateJobObject(t.is, 0)
	son := time.Now().Add(2 * time.Second)
	for _, h := range kalan {
		if k := time.Until(son); k > 0 {
			_, _ = windows.WaitForSingleObject(h, uint32(k/time.Millisecond))
		}
		windows.CloseHandle(h)
	}
	// Tani (gelistirme): MAESTRO_MASA_IS_TANI=1 ile is nesnesi birakildiktan
	// sonra yasayan alt surecler stderr'e yazilir.
	if os.Getenv("MAESTRO_MASA_IS_TANI") != "" {
		for _, c := range altSurecler(t.pid) {
			ic := false
			if h, err := windows.OpenProcess(windows.PROCESS_QUERY_LIMITED_INFORMATION, false, c); err == nil {
				var b int32
				pIsProcessInJob.Call(uintptr(h), uintptr(t.is), uintptr(unsafe.Pointer(&b)))
				ic = b != 0
				windows.CloseHandle(h)
			}
			fmt.Fprintf(os.Stderr, "masa: iş nesnesi bırakıldı; tarayıcının (%d) alt süreci hâlâ var: %d (işte %v)\n", t.pid, c, ic)
		}
	}
	windows.CloseHandle(t.surec)
	windows.CloseHandle(t.is)
}

// surecler, is nesnesindeki surec kimlikleridir.
func (t *tarayiciIsi) surecler() []uint32 {
	isMu.Lock()
	defer isMu.Unlock()
	if t.sayac <= 0 {
		return nil
	}
	return isSurecleri(t.is)
}

// isSurecleri, is nesnesindeki surec kimlikleridir.
func isSurecleri(is windows.Handle) []uint32 {
	const enCok = 256
	var tampon struct {
		Atanan, Listede uint32
		Kimlik          [enCok]uintptr
	}
	if err := windows.QueryInformationJobObject(is, windows.JobObjectBasicProcessIdList, uintptr(unsafe.Pointer(&tampon)), uint32(unsafe.Sizeof(tampon)), nil); err != nil {
		return nil
	}
	n := min(int(tampon.Listede), enCok)
	l := make([]uint32, 0, n)
	for _, k := range tampon.Kimlik[:n] {
		l = append(l, uint32(k))
	}
	return l
}

// dogumZamani, surecin olusturulma zamanidir (100 ns; okunamazsa 0).
func dogumZamani(h windows.Handle) int64 {
	var c, x, k, u windows.Filetime
	if windows.GetProcessTimes(h, &c, &x, &k, &u) != nil {
		return 0
	}
	return int64(c.HighDateTime)<<32 | int64(c.LowDateTime)
}

// altSurecler, kokun butun alt soyunu (cocuk, torun...) listeler.
func altSurecler(kok uint32) []uint32 {
	snap, err := windows.CreateToolhelp32Snapshot(windows.TH32CS_SNAPPROCESS, 0)
	if err != nil {
		return nil
	}
	defer windows.CloseHandle(snap)
	cocuklar := map[uint32][]uint32{}
	var e windows.ProcessEntry32
	e.Size = uint32(unsafe.Sizeof(e))
	for err := windows.Process32First(snap, &e); err == nil; err = windows.Process32Next(snap, &e) {
		cocuklar[e.ParentProcessID] = append(cocuklar[e.ParentProcessID], e.ProcessID)
	}
	var sonuc []uint32
	kuyruk, goruldu := []uint32{kok}, map[uint32]bool{kok: true}
	for len(kuyruk) > 0 {
		p := kuyruk[0]
		kuyruk = kuyruk[1:]
		for _, c := range cocuklar[p] {
			if !goruldu[c] {
				goruldu[c] = true
				sonuc = append(sonuc, c)
				kuyruk = append(kuyruk, c)
			}
		}
	}
	return sonuc
}
