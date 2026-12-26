//go:build windows

package oturum

import (
	"context"
	"encoding/json"
	"io"
	"log"
	"net"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
	"unsafe"

	"golang.org/x/sys/windows"

	"github.com/ubden/maestro/ajan/istemci"
	"github.com/ubden/maestro/ajan/oturumipc"
	"github.com/ubden/maestro/protokol"
)

// TestServisOlunceOturumGorevleriOlur: servis kipinde gorevler kullanicinin
// oturumundaki parcada (servisin CreateProcessAsUser ile baslattigi tepsi
// sureci) calisir. Servis sert olurse borusu kopar; parca suren gorevleri
// butun agaclariyla oldurur (parcanin kendisi bilerek yasar ve servisi
// bekler). Parca da olurse agaci "kapaninca oldur" is nesnesi oldurur
// (istemci paketindeki sert olum sinamasi).
func TestServisOlunceOturumGorevleriOlur(t *testing.T) {
	servisUcu, parcaUcu := net.Pipe()
	ist := istemci.Yeni(istemci.Ayar{Gunluk: log.New(io.Discard, "", 0), OturumIsleri: true})
	bitti := make(chan struct{})
	go func() {
		defer close(bitti)
		_, _ = Hizmet(context.Background(), parcaUcu, HizmetAyari{Istemci: ist, Surum: "s", Oturum: 1, Kullanici: "k"})
	}()
	s := &sahteServis{ok: oturumipc.YeniOkuyucu(servisUcu), yz: oturumipc.YeniYazici(servisUcu), c: servisUcu}
	if m := s.oku(t); m.T != oturumipc.TMerhaba {
		t.Fatalf("ilk satir merhaba olmali: %#v", m)
	}
	if err := s.yz.Yaz(oturumipc.Ileti{T: oturumipc.THosgeldin, Surum: "s"}); err != nil {
		t.Fatal(err)
	}
	arg, _ := json.Marshal(protokol.KabukArg{Komut: "cmd /d /c ping -n 120 127.0.0.1 >nul", Kabuk: protokol.KabukCmd})
	if err := s.yz.Yaz(oturumipc.Ileti{T: oturumipc.TGorev, Gorev: "g1", Tur: protokol.TurKabuk, Arg: arg, ZamanAsimiSn: 300}); err != nil {
		t.Fatal(err)
	}
	// Boruyu okumaya devam et (parca cikti yazarken tikanmasin).
	_ = servisUcu.SetReadDeadline(time.Time{})
	go func() {
		var m oturumipc.Ileti
		for s.ok.Oku(&m) == nil {
		}
	}()
	var soy []soyUye
	son := time.Now().Add(20 * time.Second)
	for {
		soyBirak(soy)
		soy = soyTut(uint32(os.Getpid()))
		if soyAdVar(soy, "ping.exe") {
			break
		}
		if time.Now().After(son) {
			t.Fatal("görev ağacı doğmadı")
		}
		time.Sleep(25 * time.Millisecond)
	}
	t.Cleanup(func() {
		for _, u := range soy {
			_ = windows.TerminateProcess(u.h, 1)
		}
		soyBirak(soy)
	})

	servisUcu.Close() // servis sert oldu: boru koptu
	select {
	case <-bitti:
	case <-time.After(20 * time.Second):
		t.Fatal("parça boru kopunca dönmedi")
	}
	son = time.Now().Add(10 * time.Second)
	var yasayan []string
	for _, u := range soy {
		k := max(time.Until(son), 0)
		if olay, _ := windows.WaitForSingleObject(u.h, uint32(k/time.Millisecond)); olay == uint32(windows.WAIT_TIMEOUT) {
			yasayan = append(yasayan, u.ad)
		}
	}
	if len(yasayan) > 0 {
		t.Fatalf("servis öldü ama oturumdaki görev süreçleri yaşıyor: %s", strings.Join(yasayan, ", "))
	}
}

type soyUye struct {
	ad string
	h  windows.Handle
}

func soyAdVar(soy []soyUye, ad string) bool {
	for _, u := range soy {
		if strings.EqualFold(u.ad, ad) {
			return true
		}
	}
	return false
}

func soyBirak(soy []soyUye) {
	for _, u := range soy {
		windows.CloseHandle(u.h)
	}
}

// soyTut, kokun yasayan alt soyunu tutamaklariyla dondurur; kokten once
// dogmus (ebeveyn pid'i yeniden kullanilmis) surec sayilmaz.
func soyTut(kok uint32) []soyUye {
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
	kokDogum := dogum(windows.CurrentProcess())
	var soy []soyUye
	kuyruk := []uint32{kok}
	for len(kuyruk) > 0 {
		p := kuyruk[0]
		kuyruk = kuyruk[1:]
		for _, c := range cocuklar[p] {
			h, err := windows.OpenProcess(windows.SYNCHRONIZE|windows.PROCESS_TERMINATE|windows.PROCESS_QUERY_LIMITED_INFORMATION, false, c.ProcessID)
			if err != nil {
				continue
			}
			if d := dogum(h); d < kokDogum {
				windows.CloseHandle(h)
				continue
			}
			soy = append(soy, soyUye{ad: filepath.Base(windows.UTF16ToString(c.ExeFile[:])), h: h})
			kuyruk = append(kuyruk, c.ProcessID)
		}
	}
	return soy
}

func dogum(h windows.Handle) int64 {
	var c, x, k, u windows.Filetime
	if windows.GetProcessTimes(h, &c, &x, &k, &u) != nil {
		return 0
	}
	return int64(c.HighDateTime)<<32 | int64(c.LowDateTime)
}
