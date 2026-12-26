package sinama

import (
	"bufio"
	"os"
	"os/exec"
	"path/filepath"
	"slices"
	"strconv"
	"sync"
	"testing"
	"time"
)

// Sinama sureci, ikilisinin kopyalarindan ya da kendisinden yardimci surecler
// dogurur (sahte ajan, sahte claude, oturum parcasi...). Bu surecler test
// bitince de yasarsa Windows'ta go test, sinama.test.exe'yi silemez
// ("unlinkat ... Access is denied") ve butun calisma basarisiz sayilir.
// Her test kendi dogurdugunu Cleanup'ta sonlandirmali; burasi son guvenlik
// aginidir.
//
// Ata zinciriyle (soyunuListele) bulunamayan yetimler olabilir: kabuk
// gorevinin dogurdugu "yardimci-ebeveyn" ve "yardimci-cocuk" (sinama
// ikilisi), ajanin is nesnesinden kacar da kabuk olurse ParentProcessID
// zinciri kopar. (0.7.7'ye dek is nesnesi surec basladiktan sonra ataniyordu;
// yuk altinda kabuk ondan once cocuk dogurabiliyordu. Artik surec askida
// baslatilip ise atanir: ajan/istemci TestIsNesnesiAtamaYarisi. Ag yine
// durur: kacisin baska nedeni olursa test ikilisi kilitli kalmasin.)
// Bu yuzden ayni ikiliyi (sinama ikilisi ya da
// sahte claude kopyasi) calistiran her surec de sonlandirilir; ikili dosya
// kimligiyle (os.SameFile) karsilastirilir, baska hicbir surece dokunulmaz.

var (
	kayitMu       sync.Mutex
	kayitliPIDler = map[int]bool{}
)

// surecKaydet, testin dogurdugu bir yardimci surecin pid'ini merkezi listeye yazar.
func surecKaydet(pid int) {
	if pid <= 0 {
		return
	}
	kayitMu.Lock()
	kayitliPIDler[pid] = true
	kayitMu.Unlock()
}

// sinamaIkilileri, sinama sureclerinin calistirdigi dosyalardir: sinama
// ikilisi ve (hazirlandiysa) sahte claude kopyasi.
func sinamaIkilileri() []os.FileInfo {
	var yollar []string
	if exe, err := os.Executable(); err == nil {
		yollar = append(yollar, exe)
	}
	if sahteClaudeDizini != "" {
		yollar = append(yollar, filepath.Join(sahteClaudeDizini, claudeAdi()))
	}
	var l []os.FileInfo
	for _, y := range yollar {
		if fi, err := os.Stat(y); err == nil {
			l = append(l, fi)
		}
	}
	return l
}

// ayniIkiliMi, pid'li surecin verilen dosyalardan birini calistirdigini soyler
// (imgesi okunamazsa false).
func ayniIkiliMi(pid int, ikililer []os.FileInfo) bool {
	img := surecImgesi(pid)
	if img == "" {
		return false
	}
	fi, err := os.Stat(img)
	if err != nil {
		return false
	}
	for _, k := range ikililer {
		if os.SameFile(fi, k) {
			return true
		}
	}
	return false
}

// ayniIkiliSurecleri, verilen dosyalardan birini calistiran (bu surec
// disindaki) sureclerin pid'leridir.
func ayniIkiliSurecleri(ikililer []os.FileInfo) []int {
	if len(ikililer) == 0 {
		return nil
	}
	var l []int
	for _, pid := range tumSurecler() {
		if pid > 0 && pid != os.Getpid() && ayniIkiliMi(pid, ikililer) {
			l = append(l, pid)
		}
	}
	return l
}

// artikTur, bir tarama yapar ve yasayanlari sonlandirir: alt soy, ayni ikiliyi
// calistiran surecler ve kayitli pid'ler (pid'ler yeniden kullanildigindan
// kayitli pid yalniz hala ayni ikiliyi calistiriyorsa). Sonlandirilanlarin
// sayisini dondurur.
func artikTur() int {
	ikililer := sinamaIkilileri()
	hedef := map[int]bool{}
	kayitMu.Lock()
	kayitli := make([]int, 0, len(kayitliPIDler))
	for pid := range kayitliPIDler {
		kayitli = append(kayitli, pid)
	}
	kayitMu.Unlock()
	for _, pid := range kayitli {
		if ayniIkiliMi(pid, ikililer) {
			hedef[pid] = true
		}
	}
	for _, pid := range soyunuListele() {
		hedef[pid] = true
	}
	for _, pid := range ayniIkiliSurecleri(ikililer) {
		hedef[pid] = true
	}
	n := 0
	for pid := range hedef {
		if pid != os.Getpid() && surecYasiyor(pid) {
			surecOldur(pid)
			n++
		}
	}
	return n
}

// agacBaslat, sinama ikilisini "yardimci-ebeveyn [kok]" kipinde dogrudan
// baslatir ve yazdigi ebeveyn/cocuk pid'lerini dondurur; Cleanup ikisini de
// sonlandirir.
func agacBaslat(t *testing.T, kok int) (*exec.Cmd, int, int) {
	t.Helper()
	exe, err := os.Executable()
	if err != nil {
		t.Fatal(err)
	}
	arg := []string{"yardimci-ebeveyn"}
	if kok > 0 {
		arg = append(arg, strconv.Itoa(kok))
	}
	cmd := exec.Command(exe, arg...)
	cikti, err := cmd.StdoutPipe()
	if err != nil {
		t.Fatal(err)
	}
	if err := cmd.Start(); err != nil {
		t.Fatal(err)
	}
	satir := make(chan string, 1)
	go func() {
		s, _ := bufio.NewReader(cikti).ReadString('\n')
		satir <- s
	}()
	var s string
	select {
	case s = <-satir:
	case <-time.After(30 * time.Second):
		_ = cmd.Process.Kill()
		_ = cmd.Wait()
		t.Fatal("yardimci-ebeveyn pid yazmadi")
	}
	ebeveyn, cocuk := agacPidleri(t, s)
	t.Cleanup(func() {
		surecOldur(cocuk)
		surecOldur(ebeveyn)
		_ = cmd.Wait()
	})
	return cmd, ebeveyn, cocuk
}

// TestYetimSurecIkiliyleBulunur: ebeveyni olmus (ata zinciri kopmus) sinama
// sureci alt soy listesinden bulunamayabilir; ayni ikiliyi calistirdigi icin
// guvenlik agi onu yine bulur. Kok pid'i verilen "yardimci-cocuk" ise kok
// bitince kendiliginden biter.
func TestYetimSurecIkiliyleBulunur(t *testing.T) {
	cmd, ebeveyn, cocuk := agacBaslat(t, 0)
	surecOldur(ebeveyn)
	_ = cmd.Wait()
	if !surecYasiyor(cocuk) {
		t.Fatal("ebeveyn ölünce çocuk yaşamaya devam etmeli (yetim)")
	}
	if slices.Contains(soyunuListele(), cocuk) {
		t.Logf("yetim çocuk (%d) alt soy listesinde de görünüyor", cocuk)
	} else {
		t.Logf("yetim çocuk (%d) alt soy listesinde yok: yalnız ikili eşleşmesiyle bulunur", cocuk)
	}
	if len(tumSurecler()) == 0 {
		t.Skip("süreç listesi okunamıyor (/proc yok)")
	}
	if l := ayniIkiliSurecleri(sinamaIkilileri()); !slices.Contains(l, cocuk) || slices.Contains(l, os.Getpid()) {
		t.Fatalf("ikili eşleşmesi yetimi bulmalı, kendini saymamalı: çocuk %d, bulunan %v", cocuk, l)
	}
	surecOldur(cocuk)
	if surecYasiyor(cocuk) {
		t.Fatal("yetim sonlandırılamadı")
	}

	// kok: kisa omurlu baska bir sinama sureci; o bitince cocuk ve ebeveyn de biter.
	_, kokEbeveyn, kokCocuk := agacBaslat(t, 0)
	_, e2, c2 := agacBaslat(t, kokCocuk)
	surecOldur(kokCocuk)
	surecOldur(kokEbeveyn)
	bekle(t, 10*time.Second, "kök bitince yardımcı çocuk ve ebeveyni bitmeli", func() bool {
		return !surecYasiyor(c2) && !surecYasiyor(e2)
	})
}

// artikSurecleriSonlandir, TestMain'in sonunda cagrilir (artikTur); sonlandirma
// sirasinda dogmus olabilecekler icin tarama bos donene kadar, en cok uc kez
// yinelenir. Sonlandirilan surecin sayisini dondurur.
func artikSurecleriSonlandir() int {
	n := 0
	for tur := 0; tur < 3; tur++ {
		k := artikTur()
		n += k
		if k == 0 {
			break
		}
	}
	return n
}
