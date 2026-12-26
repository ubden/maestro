//go:build windows

package sinama

import (
	"os"
	"time"
	"unsafe"

	"golang.org/x/sys/windows"
)

// surecYasiyor, verilen pid'li surecin hala calisip calismadigini soyler.
func surecYasiyor(pid int) bool {
	h, err := windows.OpenProcess(windows.SYNCHRONIZE, false, uint32(pid))
	if err != nil {
		return false
	}
	defer windows.CloseHandle(h)
	olay, err := windows.WaitForSingleObject(h, 0)
	return err == nil && olay == uint32(windows.WAIT_TIMEOUT)
}

// surecOldur, pid'li sureci sonlandirir ve gercekten bitene kadar (en cok 10
// sn) bekler; surec zaten yoksa sessizce doner.
func surecOldur(pid int) {
	h, err := windows.OpenProcess(windows.SYNCHRONIZE|windows.PROCESS_TERMINATE, false, uint32(pid))
	if err != nil {
		return
	}
	defer windows.CloseHandle(h)
	_ = windows.TerminateProcess(h, 1)
	_, _ = windows.WaitForSingleObject(h, 10000)
}

// surecAgaci, anlik goruntudeki her surecin cocuklarini (ParentProcessID'ye gore) dondurur.
func surecAgaci() map[uint32][]uint32 {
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
	return cocuklar
}

// tumSurecler, makinedeki butun surecelerin pid'leridir.
func tumSurecler() []int {
	var l []int
	for _, cocuklar := range surecAgaci() {
		for _, c := range cocuklar {
			l = append(l, int(c))
		}
	}
	return l
}

// surecImgesi, pid'li surecin calistirdigi dosyanin yoludur (okunamazsa "").
func surecImgesi(pid int) string {
	h, err := windows.OpenProcess(windows.PROCESS_QUERY_LIMITED_INFORMATION, false, uint32(pid))
	if err != nil {
		return ""
	}
	defer windows.CloseHandle(h)
	b := make([]uint16, windows.MAX_LONG_PATH)
	n := uint32(len(b))
	if windows.QueryFullProcessImageName(h, 0, &b[0], &n) != nil {
		return ""
	}
	return windows.UTF16ToString(b[:n])
}

// kokBekle, pid'li surec bitene ya da sure dolana kadar bekler. pid verilip
// surec acilamiyorsa (zaten bitmis) hemen doner; pid <= 0 ise yalniz bekler.
func kokBekle(pid int, sure time.Duration) {
	if pid <= 0 {
		time.Sleep(sure)
		return
	}
	h, err := windows.OpenProcess(windows.SYNCHRONIZE, false, uint32(pid))
	if err != nil {
		return
	}
	defer windows.CloseHandle(h)
	_, _ = windows.WaitForSingleObject(h, uint32(sure.Milliseconds()))
}

// soyunuListele, bu surecin hala yasayan alt soyunun (cocuk, torun...)
// pid'lerini dondurur. Zincir ParentProcessID ile kurulur: aradaki bir ata
// (ornegin kabuk) olmusse onun altindakiler buradan BULUNAMAZ; onlari
// artikSurecleriSonlandir ikili eslesmesiyle yakalar. Windows pid'leri cabuk
// yeniden kullanir: ebeveyni olmus eski bir surecin ParentProcessID'si bu
// surecin pid'ine denk gelebilir; bu surecten ONCE olusmus surec soydan
// sayilmaz (ona ve altina dokunulmaz).
func soyunuListele() []int {
	cocuklar := surecAgaci()
	ben, benVar := olusmaZamani(uint32(os.Getpid()))
	var sonuc []int
	kuyruk := []uint32{uint32(os.Getpid())}
	goruldu := map[uint32]bool{kuyruk[0]: true}
	for len(kuyruk) > 0 {
		p := kuyruk[0]
		kuyruk = kuyruk[1:]
		for _, c := range cocuklar[p] {
			if goruldu[c] {
				continue
			}
			goruldu[c] = true
			if z, ok := olusmaZamani(c); benVar && ok && z < ben {
				continue
			}
			sonuc = append(sonuc, int(c))
			kuyruk = append(kuyruk, c)
		}
	}
	return sonuc
}

// olusmaZamani, surecin olusma zamanidir (FILETIME, 100 ns; okunamazsa false).
func olusmaZamani(pid uint32) (uint64, bool) {
	h, err := windows.OpenProcess(windows.PROCESS_QUERY_LIMITED_INFORMATION, false, pid)
	if err != nil {
		return 0, false
	}
	defer windows.CloseHandle(h)
	var olusma, cikis, cekirdek, kullanici windows.Filetime
	if windows.GetProcessTimes(h, &olusma, &cikis, &cekirdek, &kullanici) != nil {
		return 0, false
	}
	return uint64(olusma.HighDateTime)<<32 | uint64(olusma.LowDateTime), true
}
