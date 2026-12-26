//go:build windows

package istemci

import (
	"fmt"
	"path/filepath"
	"strconv"
	"strings"
	"testing"
	"time"
	"unsafe"

	"golang.org/x/sys/windows"

	"github.com/ubden/maestro/protokol"
)

// kokBildir, yardimcida gorevin kok pid'ini yazdirir (is nesnesine
// atanmadan hemen once).
func kokBildir() { surecAtamaOncesi = func(pid int) { fmt.Printf("KOK=%d\n", pid) } }

// disIseGir, yardimciyi ("ajan") bir dis is nesnesine koyar; gorevin isi ic
// ice olur (ajan bir servis sarmalayicisinin ya da gelistirme ortaminin
// isinde calisiyormus gibi). Tutamak bilerek acik kalir.
func disIseGir() error {
	is, err := windows.CreateJobObject(nil, nil)
	if err != nil {
		return err
	}
	return windows.AssignProcessToJobObject(is, windows.CurrentProcess())
}

// TestSertOlumGorevAgaciOlur: ajan sert oldurulunce (TerminateProcess)
// gorevin cocuk ve torun surecleri de olur ("kapaninca oldur" is nesnesi).
// Ajanin kendisi baska bir isteyken (ic ice is) de gecerli.
func TestSertOlumGorevAgaciOlur(t *testing.T) {
	for _, d := range []struct {
		ad    string
		icIce bool
	}{{"tek is", false}, {"ic ice is", true}} {
		t.Run(d.ad, func(t *testing.T) {
			y := sertYardimciBaslat(t, "suren", protokol.KabukCmd, "cmd /d /c ping -n 120 127.0.0.1 >nul", "", d.icIce)
			y.bekle(t, "HAZIR", 30*time.Second)
			var soy []soyUyesi
			if !bekleKosul(20*time.Second, func() bool {
				soyuBirak(soy)
				soy = altSoyuTut(uint32(y.cmd.Process.Pid))
				// cmd (cocuk) -> cmd (torun) -> ping (torunun cocugu)
				return soyda(soy, "ping.exe") && sayAd(soy, "cmd.exe") >= 2
			}) {
				t.Fatalf("görev ağacı doğmadı: %s", soyAdlari(soy))
			}
			t.Cleanup(func() {
				for _, u := range soy {
					_ = windows.TerminateProcess(u.h, 1)
				}
				soyuBirak(soy)
			})
			y.oldur()
			if yasayan := soyBekle(soy, 10*time.Second); len(yasayan) > 0 {
				t.Fatalf("ajan sert öldürüldü ama görev süreçleri yaşıyor: %s (ağaç: %s)", strings.Join(yasayan, ", "), soyAdlari(soy))
			}
		})
	}
}

// TestSertOlumBilerekBirakilanYasar: gorev normal bittikten sonra arkada
// biraktigi surec ("start /b ...") ajan sert olse de yasar (eski davranis:
// "kapaninca oldur" bayragi tutamak kapanmadan once kaldirilir).
func TestSertOlumBilerekBirakilanYasar(t *testing.T) {
	y := sertYardimciBaslat(t, "biten", protokol.KabukCmd, `start "" /b ping -n 60 127.0.0.1 >nul`, "", false)
	kokSatir := y.bekle(t, "KOK=", 30*time.Second)
	kok, err := strconv.Atoi(strings.TrimPrefix(kokSatir, "KOK="))
	if err != nil {
		t.Fatal(kokSatir)
	}
	if s := y.bekle(t, "BITTI", 30*time.Second); !strings.HasPrefix(s, "BITTI 0") {
		t.Fatalf("görev: %s", s)
	}
	var h windows.Handle
	if !bekleKosul(10*time.Second, func() bool {
		h = cocukAc(uint32(kok), "ping.exe", tutamakDogumu(windows.CurrentProcess()))
		return h != 0
	}) {
		t.Fatal("bırakılan ping bulunamadı")
	}
	t.Cleanup(func() {
		_ = windows.TerminateProcess(h, 1)
		windows.CloseHandle(h)
	})
	y.oldur()
	if olay, _ := windows.WaitForSingleObject(h, 1500); olay != uint32(windows.WAIT_TIMEOUT) {
		t.Fatal("görev normal bittikten sonra bilerek bırakılan süreç ajanla birlikte öldü")
	}
}

// soyBekle, soyun her uyesinin bitmesini (toplam en cok sure) bekler;
// yasayanlarin adlarini dondurur.
func soyBekle(soy []soyUyesi, sure time.Duration) []string {
	son := time.Now().Add(sure)
	var yasayan []string
	for _, u := range soy {
		k := max(time.Until(son), 0)
		if olay, _ := windows.WaitForSingleObject(u.h, uint32(k/time.Millisecond)); olay == uint32(windows.WAIT_TIMEOUT) {
			yasayan = append(yasayan, fmt.Sprintf("%s (PID %d)", u.ad, u.pid))
		}
	}
	return yasayan
}

func sayAd(soy []soyUyesi, ad string) int {
	n := 0
	for _, u := range soy {
		if strings.EqualFold(u.ad, ad) {
			n++
		}
	}
	return n
}

func soyAdlari(soy []soyUyesi) string {
	var l []string
	for _, u := range soy {
		l = append(l, fmt.Sprintf("%s:%d", u.ad, u.pid))
	}
	return strings.Join(l, " ")
}

// cocukAc, ebeveyni (artik olmus olabilir) ebeveyn olan, adi ad ve en erken
// enErken'de dogmus sureci SYNCHRONIZE|TERMINATE ile acar (yoksa 0).
func cocukAc(ebeveyn uint32, ad string, enErken int64) windows.Handle {
	snap, err := windows.CreateToolhelp32Snapshot(windows.TH32CS_SNAPPROCESS, 0)
	if err != nil {
		return 0
	}
	defer windows.CloseHandle(snap)
	var e windows.ProcessEntry32
	e.Size = uint32(unsafe.Sizeof(e))
	for err := windows.Process32First(snap, &e); err == nil; err = windows.Process32Next(snap, &e) {
		if e.ParentProcessID != ebeveyn || !strings.EqualFold(filepath.Base(windows.UTF16ToString(e.ExeFile[:])), ad) {
			continue
		}
		h, err := windows.OpenProcess(windows.SYNCHRONIZE|windows.PROCESS_TERMINATE|windows.PROCESS_QUERY_LIMITED_INFORMATION, false, e.ProcessID)
		if err != nil {
			continue
		}
		if tutamakDogumu(h) < enErken {
			windows.CloseHandle(h)
			continue
		}
		return h
	}
	return 0
}
