//go:build !windows

package sinama

import (
	"os"
	"strconv"
	"strings"
	"syscall"
	"time"
)

// surecYasiyor, verilen pid'li surecin hala calisip calismadigini soyler.
// Olmus ama henuz toplanmamis (zombi) surec yasamiyor sayilir.
func surecYasiyor(pid int) bool {
	if err := syscall.Kill(pid, 0); err != nil {
		return false
	}
	if ham, err := os.ReadFile("/proc/" + strconv.Itoa(pid) + "/stat"); err == nil {
		// "pid (ad) durum ..." -- durum Z ise zombi.
		if i := strings.LastIndexByte(string(ham), ')'); i >= 0 && i+2 < len(ham) && ham[i+2] == 'Z' {
			return false
		}
	}
	return true
}

// surecOldur, pid'li sureci sonlandirir ve bitene kadar (en cok 10 sn) bekler.
func surecOldur(pid int) {
	_ = syscall.Kill(pid, syscall.SIGKILL)
	for i := 0; i < 200 && surecYasiyor(pid); i++ {
		time.Sleep(50 * time.Millisecond)
	}
}

// tumSurecler, /proc'taki butun surecelerin pid'leridir (/proc yoksa bos).
func tumSurecler() []int {
	girdiler, err := os.ReadDir("/proc")
	if err != nil {
		return nil
	}
	var l []int
	for _, g := range girdiler {
		if pid, err := strconv.Atoi(g.Name()); err == nil {
			l = append(l, pid)
		}
	}
	return l
}

// surecImgesi, pid'li surecin calistirdigi dosyanin yoludur (/proc/<pid>/exe; okunamazsa "").
func surecImgesi(pid int) string {
	y, err := os.Readlink("/proc/" + strconv.Itoa(pid) + "/exe")
	if err != nil {
		return ""
	}
	return y
}

// kokBekle, pid'li surec bitene ya da sure dolana kadar bekler (pid <= 0 ise yalniz bekler).
func kokBekle(pid int, sure time.Duration) {
	son := time.Now().Add(sure)
	for time.Now().Before(son) {
		if pid > 0 && !surecYasiyor(pid) {
			return
		}
		time.Sleep(200 * time.Millisecond)
	}
}

// soyunuListele, bu surecin alt soylarinin pid'lerini /proc'tan toplar
// (/proc yoksa bos doner; kayitli surecler yine temizlenir). Ata zinciri
// kopmus yetimleri artikSurecleriSonlandir ikili eslesmesiyle yakalar.
func soyunuListele() []int {
	girdiler, err := os.ReadDir("/proc")
	if err != nil {
		return nil
	}
	cocuklar := map[int][]int{}
	for _, g := range girdiler {
		pid, err := strconv.Atoi(g.Name())
		if err != nil {
			continue
		}
		ham, err := os.ReadFile("/proc/" + g.Name() + "/stat")
		if err != nil {
			continue
		}
		s := string(ham)
		i := strings.LastIndexByte(s, ')')
		if i < 0 {
			continue
		}
		alanlar := strings.Fields(s[i+1:]) // durum, ppid, ...
		if len(alanlar) < 2 {
			continue
		}
		if pp, err := strconv.Atoi(alanlar[1]); err == nil {
			cocuklar[pp] = append(cocuklar[pp], pid)
		}
	}
	var sonuc []int
	kuyruk := []int{os.Getpid()}
	goruldu := map[int]bool{kuyruk[0]: true}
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
