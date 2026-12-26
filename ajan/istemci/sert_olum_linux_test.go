//go:build linux

package istemci

import (
	"encoding/json"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strconv"
	"strings"
	"syscall"
	"testing"
	"time"

	"github.com/ubden/maestro/protokol"
)

// Elle (bir Linux'ta, kurulu ajana dokunmadan):
//
//	go test -count=1 -run 'SertOlum|Pdeathsig|Supur' -v ./ajan/istemci/
//
// ya da capraz derlenmis sinama ikilisiyle:
//
//	./istemci.test -test.run 'SertOlum|Pdeathsig|Supur' -test.v

// TestSertOlumGorevAgaci: ajan SIGKILL ile olunce (1) dogrudan cocuk
// Pdeathsig ile hemen olur; (2) torunlar (ayni surec grubu, ayni iz) ajan
// yeniden acilinca kayittan supurulur. systemd altinda KillMode=control-group
// torunlari zaten hemen oldurur; bu sinama systemd'siz yolu dogrular.
func TestSertOlumGorevAgaci(t *testing.T) {
	dizin := t.TempDir()
	// sh (cocuk) -> sh (torun) -> sleep ; sh (cocuk) -> sleep
	y := sertYardimciBaslat(t, "suren", protokol.KabukSh, "sh -c 'sleep 120; true' & sleep 120; wait", dizin, false)
	y.bekle(t, "HAZIR", 30*time.Second)
	ajan := y.cmd.Process.Pid
	var soy []int
	if !bekleKosul(20*time.Second, func() bool {
		soy = linuxSoy(ajan)
		return sayKomut(soy, "sleep") >= 2 && sayKomut(soy, "sh") >= 2
	}) {
		t.Fatalf("görev ağacı doğmadı: %s", komutlar(soy))
	}
	cocuklar := linuxCocuklar(ajan)
	if len(cocuklar) == 0 {
		t.Fatal("ajanın doğrudan çocuğu yok")
	}
	t.Cleanup(func() {
		for _, p := range soy {
			_ = syscall.Kill(p, syscall.SIGKILL)
		}
	})
	if n := kayitSayisi(t, dizin); n != 1 {
		t.Fatalf("suren görevin kaydı 1 olmalı: %d", n)
	}
	y.oldur()

	// (1) Pdeathsig: dogrudan cocuk hemen olur.
	if !bekleKosul(5*time.Second, func() bool { return hicYasamiyor(cocuklar) }) {
		t.Fatalf("ajan öldü ama doğrudan çocuk yaşıyor (Pdeathsig): %v", cocuklar)
	}
	// (2) Yeniden acilis: kayit supurulur, torunlar olur, kayit silinir.
	n, err := yeniSurecKaydi(dizin).supur()
	if err != nil {
		t.Fatal(err)
	}
	if !bekleKosul(10*time.Second, func() bool { return hicYasamiyor(soy) }) {
		t.Fatalf("süpürmeden sonra görev süreçleri yaşıyor: %s (öldürülen %d)", komutlar(soy), n)
	}
	if n == 0 {
		t.Fatal("süpürme hiç süreç öldürmedi (torunlar Pdeathsig'le ölmemeliydi)")
	}
	if k := kayitSayisi(t, dizin); k != 0 {
		t.Fatalf("süpürmeden sonra kayıt kalmamalı: %d", k)
	}
}

// TestSertOlumBilerekBirakilanSupurulmez: gorev normal bitince kaydi silinir;
// arkada biraktigi surec ("nohup ... &") ajan olup yeniden acilinca
// supurulmez (Windows'taki "start notepad" davranisiyla ayni).
func TestSertOlumBilerekBirakilanSupurulmez(t *testing.T) {
	dizin := t.TempDir()
	y := sertYardimciBaslat(t, "biten", protokol.KabukSh, "sleep 60 >/dev/null 2>&1 & echo BIRAKILAN=$!", dizin, false)
	satir := y.bekle(t, "BIRAKILAN=", 30*time.Second)
	pid, err := strconv.Atoi(strings.TrimPrefix(satir, "BIRAKILAN="))
	if err != nil {
		t.Fatal(satir)
	}
	t.Cleanup(func() { _ = syscall.Kill(pid, syscall.SIGKILL) })
	if s := y.bekle(t, "BITTI", 30*time.Second); !strings.HasPrefix(s, "BITTI 0") {
		t.Fatalf("görev: %s", s)
	}
	if k := kayitSayisi(t, dizin); k != 0 {
		t.Fatalf("biten görevin kaydı silinmeli: %d", k)
	}
	y.oldur()
	if _, err := yeniSurecKaydi(dizin).supur(); err != nil {
		t.Fatal(err)
	}
	time.Sleep(300 * time.Millisecond)
	if !linuxYasiyor(pid) {
		t.Fatal("bilerek bırakılan süreç süpürüldü")
	}
}

// TestSupurYasayanAjaniniGoreviniBirakir: kaydi yazan ajan hala yasiyorsa
// (ayni veri dizinini kullanan ikinci ajan) onun gorevine dokunulmaz; ajan
// olunce supurulur. Pid yeniden kullanimi: lider yasiyor ama baslangici
// farkliysa grup hedef degildir.
func TestSupurYasayanAjaniniGoreviniBirakir(t *testing.T) {
	dizin := t.TempDir()
	k := yeniSurecKaydi(dizin)
	// "Ajan": baska bir surec (kaydin sahibi).
	sahte := exec.Command("sleep", "60")
	if err := sahte.Start(); err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = sahte.Process.Kill(); _ = sahte.Wait() })
	// Gorev: izli bir sleep, kendi grubunda.
	gorev := exec.Command("sleep", "60")
	gorev.SysProcAttr = &syscall.SysProcAttr{Setpgid: true}
	iz := k.hazirla(gorev)
	if err := gorev.Start(); err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = gorev.Process.Kill(); _ = gorev.Wait() })
	k.basladi(iz, gorev.Process.Pid)
	// Kaydin sahibini sahte ajana cevir.
	sahteBilgi, _ := procOku(sahte.Process.Pid)
	kaydiDuzenle(t, dizin, iz, func(r *gorevKaydi) { r.Ajan, r.AjanBaslangic = sahte.Process.Pid, sahteBilgi.baslangic })

	if n, _ := yeniSurecKaydi(dizin).supur(); n != 0 || !linuxYasiyor(gorev.Process.Pid) {
		t.Fatalf("yaşayan ajanın görevi süpürüldü (n=%d)", n)
	}
	if kayitSayisi(t, dizin) != 1 {
		t.Fatal("yaşayan ajanın kaydı silinmemeli")
	}
	// Sahip artik olu; kayittaki grup lideri ise izsiz baska bir surec ve
	// baslangici tutmuyor (pid yeniden kullanilmis gibi): o grup hedef degil.
	ortamsiz := exec.Command("sleep", "60")
	ortamsiz.SysProcAttr = &syscall.SysProcAttr{Setpgid: true}
	if err := ortamsiz.Start(); err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = ortamsiz.Process.Kill(); _ = ortamsiz.Wait() })
	kaydiDuzenle(t, dizin, iz, func(r *gorevKaydi) {
		b, _ := procOku(ortamsiz.Process.Pid)
		r.Ajan = 0
		r.Pid, r.Baslangic = ortamsiz.Process.Pid, b.baslangic+1
	})
	n, _ := yeniSurecKaydi(dizin).supur()
	if !linuxYasiyor(ortamsiz.Process.Pid) {
		t.Fatal("başlangıcı tutmayan grup lideri (pid yeniden kullanılmış) öldürüldü")
	}
	// Izli gorev ise (iz ortaminda) oldurulur: sahibi artik "olu".
	if n < 1 || !bekleKosul(5*time.Second, func() bool { return !linuxYasiyor(gorev.Process.Pid) }) {
		t.Fatalf("sahibi ölü görev süpürülmedi (n=%d)", n)
	}
}

// TestPdeathsigIsParcacigiTuzagi: Pdeathsig sureci baslatan is parcacigina
// baglidir. Gorevi baslatan goroutine is parcacigini kilitleyip kilidi
// acmadan biterse Go o is parcacigini sonlandirir; surec o is parcacigindan
// baslatilsaydi gorev erken olurdu. surecBaslat sureci kendi kilitli is
// parcacigindan baslatir: gorev yasamali.
func TestPdeathsigIsParcacigiTuzagi(t *testing.T) {
	cmd := exec.Command("sleep", "30")
	var s *surec
	var err error
	bitti := make(chan struct{})
	go func() {
		defer close(bitti)
		runtime.LockOSThread() // bilerek acilmaz: is parcacigi sonlandirilir
		s, err = surecBaslat(cmd, nil)
	}()
	<-bitti
	if err != nil {
		t.Fatal(err)
	}
	defer func() {
		s.oldur()
		_ = cmd.Wait()
		s.kapat()
	}()
	time.Sleep(700 * time.Millisecond)
	if !linuxYasiyor(cmd.Process.Pid) {
		t.Fatal("görev, başlatan goroutine'in iş parçacığı sonlanınca öldü (Pdeathsig tuzağı)")
	}
}

func kaydiDuzenle(t *testing.T, dizin, iz string, f func(*gorevKaydi)) {
	t.Helper()
	yol := filepath.Join(dizin, iz+".json")
	ham, err := os.ReadFile(yol)
	if err != nil {
		t.Fatal(err)
	}
	var r gorevKaydi
	if err := json.Unmarshal(ham, &r); err != nil {
		t.Fatal(err)
	}
	f(&r)
	ham, _ = json.Marshal(r)
	if err := os.WriteFile(yol, ham, 0o600); err != nil {
		t.Fatal(err)
	}
}

func kayitSayisi(t *testing.T, dizin string) int {
	t.Helper()
	l, err := filepath.Glob(filepath.Join(dizin, "*.json"))
	if err != nil {
		t.Fatal(err)
	}
	return len(l)
}

// linuxYasiyor: zombi yasamiyor sayilir.
func linuxYasiyor(pid int) bool {
	b, ok := procOku(pid)
	return ok && !b.zombi
}

func hicYasamiyor(l []int) bool {
	for _, p := range l {
		if linuxYasiyor(p) {
			return false
		}
	}
	return true
}

func ebeveyn(pid int) int {
	ham, err := os.ReadFile("/proc/" + strconv.Itoa(pid) + "/stat")
	if err != nil {
		return 0
	}
	s := string(ham)
	i := strings.LastIndexByte(s, ')')
	if i < 0 {
		return 0
	}
	a := strings.Fields(s[i+1:])
	if len(a) < 2 {
		return 0
	}
	p, _ := strconv.Atoi(a[1])
	return p
}

func linuxCocuklar(kok int) []int {
	var l []int
	for pid := range procTara() {
		if ebeveyn(pid) == kok {
			l = append(l, pid)
		}
	}
	return l
}

func linuxSoy(kok int) []int {
	var soy []int
	kuyruk := []int{kok}
	for len(kuyruk) > 0 {
		p := kuyruk[0]
		kuyruk = kuyruk[1:]
		for _, c := range linuxCocuklar(p) {
			soy = append(soy, c)
			kuyruk = append(kuyruk, c)
		}
	}
	return soy
}

func komutAdi(pid int) string {
	ham, _ := os.ReadFile("/proc/" + strconv.Itoa(pid) + "/comm")
	return strings.TrimSpace(string(ham))
}

func sayKomut(l []int, ad string) int {
	n := 0
	for _, p := range l {
		if komutAdi(p) == ad {
			n++
		}
	}
	return n
}

func komutlar(l []int) string {
	var s []string
	for _, p := range l {
		s = append(s, fmt.Sprintf("%s:%d", komutAdi(p), p))
	}
	return strings.Join(s, " ")
}
