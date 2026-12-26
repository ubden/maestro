//go:build windows

package istemci

import (
	"context"
	"fmt"
	"path/filepath"
	"strings"
	"sync/atomic"
	"testing"
	"time"
	"unsafe"

	"golang.org/x/sys/windows"

	"github.com/ubden/maestro/protokol"
)

// atamaGecikmesi, sinamada surecin olusturulmasi ile is nesnesine atanmasi
// arasina konan gecikmedir. Surec bu arada calisabiliyorsa cmd cocugunu
// (ping) bu sure dolmadan cok once dogurur (onlarca ms).
const atamaGecikmesi = 700 * time.Millisecond

// TestIsNesnesiAtamaYarisi: gorev sureci is nesnesine calismaya baslamadan
// atanmali. Sinama kancasi olusturma ile atama arasina gecikme koyar (yuk
// altinda goroutine'in P beklemesi gibi). Surec o arada calisabiliyorsa kabuk
// cocugunu isten once dogurur; iptal ve zaman asimi yalniz kabugu oldurur,
// cocuk yasar. Dogru yolda surec askidadir, cocuk iste dogar ve butun agac
// olur. "En cok 4 gorev" ve TestKabukIptalSureciOldurur bunu dogrulamaz:
// cocuk boruyu tutsa da WaitDelay Wait'i birakir.
func TestIsNesnesiAtamaYarisi(t *testing.T) {
	var kok atomic.Int64
	surecAtamaOncesi = func(pid int) {
		kok.Store(int64(pid))
		time.Sleep(atamaGecikmesi)
	}
	t.Cleanup(func() { surecAtamaOncesi = nil })

	t.Run("iptal", func(t *testing.T) {
		kok.Store(0)
		ctx, iptal := context.WithCancel(context.Background())
		defer iptal()
		agacOlumunuSina(t, ctx, &kok, iptal)
	})
	t.Run("zaman asimi", func(t *testing.T) {
		kok.Store(0)
		ctx, iptal := context.WithTimeout(context.Background(), atamaGecikmesi+3*time.Second)
		defer iptal()
		agacOlumunuSina(t, ctx, &kok, nil)
	})
}

// agacOlumunuSina, uzun bir ping'i cmd altinda gorev olarak calistirir; ping
// dogunca kabugun butun alt soyunu tutar, bitir verildiyse cagirir (yoksa
// baglamin dolmasini bekler) ve gorev donunce alt soyun tamaminin oldugunu
// dogrular.
func agacOlumunuSina(t *testing.T, ctx context.Context, kok *atomic.Int64, bitir func()) {
	t.Helper()
	sonuc := make(chan int, 1)
	go func() {
		kod, _, _ := kabukYurut(ctx, argYap(t, protokol.KabukArg{Komut: "ping -n 60 127.0.0.1 >nul", Kabuk: protokol.KabukCmd}), (&toplayici{}).yaz)
		sonuc <- kod
	}()
	var soy []soyUyesi
	son := time.Now().Add(15 * time.Second)
	for {
		if p := kok.Load(); p > 0 {
			soy = altSoyuTut(uint32(p))
			if soyda(soy, "ping.exe") {
				break
			}
			soyuBirak(soy)
			soy = nil
		}
		if time.Now().After(son) {
			t.Fatal("ping dogmadi")
		}
		time.Sleep(20 * time.Millisecond)
	}
	t.Cleanup(func() {
		for _, u := range soy {
			_ = windows.TerminateProcess(u.h, 1)
		}
		soyuBirak(soy)
	})
	if bitir != nil {
		bitir()
	}
	select {
	case kod := <-sonuc:
		if kod != -1 {
			t.Fatalf("kesilen gorev -1 donmeli: %d", kod)
		}
	case <-time.After(20 * time.Second):
		t.Fatal("gorev donmedi")
	}
	son = time.Now().Add(10 * time.Second)
	var yasayan []string
	for _, u := range soy {
		k := max(time.Until(son), 0)
		if olay, _ := windows.WaitForSingleObject(u.h, uint32(k/time.Millisecond)); olay == uint32(windows.WAIT_TIMEOUT) {
			yasayan = append(yasayan, fmt.Sprintf("%s (PID %d)", u.ad, u.pid))
		}
	}
	if len(yasayan) > 0 {
		t.Fatalf("gorev kesildi ama alt surecler yasiyor (is nesnesinden kacmis): %s", strings.Join(yasayan, ", "))
	}
}

// soyUyesi, kabugun alt soyundan bir surectir; tutamak (SYNCHRONIZE |
// PROCESS_TERMINATE) pid yeniden kullanilsa da ayni sureci gosterir.
type soyUyesi struct {
	pid uint32
	ad  string
	h   windows.Handle
}

func soyda(soy []soyUyesi, ad string) bool {
	for _, u := range soy {
		if strings.EqualFold(u.ad, ad) {
			return true
		}
	}
	return false
}

func soyuBirak(soy []soyUyesi) {
	for _, u := range soy {
		windows.CloseHandle(u.h)
	}
}

// altSoyuTut, kokun yasayan alt soyunu (ParentProcessID zinciri) tutamaklariyla
// dondurur. Kokten once olusmus surec (ebeveyn pid'i yeniden kullanilmis
// yabanci) soydan sayilmaz.
func altSoyuTut(kok uint32) []soyUyesi {
	snap, err := windows.CreateToolhelp32Snapshot(windows.TH32CS_SNAPPROCESS, 0)
	if err != nil {
		return nil
	}
	defer windows.CloseHandle(snap)
	cocuklar := map[uint32][]windows.ProcessEntry32{}
	var e windows.ProcessEntry32
	e.Size = uint32(unsafe.Sizeof(e))
	for err := windows.Process32First(snap, &e); err == nil; err = windows.Process32Next(snap, &e) {
		cocuklar[e.ParentProcessID] = append(cocuklar[e.ParentProcessID], e)
	}
	kokDogum := surecDogumu(kok)
	var soy []soyUyesi
	kuyruk := []uint32{kok}
	for len(kuyruk) > 0 {
		p := kuyruk[0]
		kuyruk = kuyruk[1:]
		for _, c := range cocuklar[p] {
			h, err := windows.OpenProcess(windows.SYNCHRONIZE|windows.PROCESS_TERMINATE|windows.PROCESS_QUERY_LIMITED_INFORMATION, false, c.ProcessID)
			if err != nil {
				continue
			}
			if d := tutamakDogumu(h); kokDogum != 0 && d < kokDogum {
				windows.CloseHandle(h)
				continue
			}
			soy = append(soy, soyUyesi{pid: c.ProcessID, ad: filepath.Base(windows.UTF16ToString(c.ExeFile[:])), h: h})
			kuyruk = append(kuyruk, c.ProcessID)
		}
	}
	return soy
}

func surecDogumu(pid uint32) int64 {
	h, err := windows.OpenProcess(windows.PROCESS_QUERY_LIMITED_INFORMATION, false, pid)
	if err != nil {
		return 0
	}
	defer windows.CloseHandle(h)
	return tutamakDogumu(h)
}

func tutamakDogumu(h windows.Handle) int64 {
	var c, x, k, u windows.Filetime
	if windows.GetProcessTimes(h, &c, &x, &k, &u) != nil {
		return 0
	}
	return int64(c.HighDateTime)<<32 | int64(c.LowDateTime)
}
