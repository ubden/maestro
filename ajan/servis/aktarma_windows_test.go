//go:build windows

package servis

import (
	"context"
	"encoding/json"
	"fmt"
	"io"
	"log"
	"os"
	"os/exec"
	"regexp"
	"strconv"
	"strings"
	"sync"
	"sync/atomic"
	"testing"
	"time"

	"golang.org/x/sys/windows"

	"github.com/ubden/maestro/ajan/istemci"
	"github.com/ubden/maestro/ajan/oturum"
	"github.com/ubden/maestro/ajan/oturumipc"
	"github.com/ubden/maestro/protokol"
)

// aktarmaOrtami, gercek adli boru uzerinde sahte servis tarafi (gercek
// yardimciBaglantisi) ile ayni surecte calisan gercek oturum parcasidir
// (oturum.Hizmet + istemci.GorevYurut).
type aktarmaOrtami struct {
	yb        *yardimciBaglantisi
	kilitSay  atomic.Int32
	parcaIpt  context.CancelFunc
	parcaBitt chan struct{}
}

// aktarmaSecenegi, ortamin iki ucuna sinama eklentisidir (Asama 7.3: bilet).
type aktarmaSecenegi struct {
	servis func(*yardimciBaglantisi) // basla'dan once
	parca  func(*oturum.HizmetAyari) // Hizmet'ten once
}

func yeniAktarmaOrtami(t *testing.T, secenekler ...aktarmaSecenegi) *aktarmaOrtami {
	t.Helper()
	sid, err := oturumipc.GecerliKullaniciSID()
	if err != nil {
		t.Fatal(err)
	}
	onek := fmt.Sprintf("maestro-sinama-aktarma-%d-%d", os.Getpid(), time.Now().UnixNano())
	kimlik := oturumipc.GecerliOturum()
	yol := oturumipc.OturumBorusu(onek, kimlik)
	l, err := oturumipc.Dinle(yol, oturumipc.SDDL([]string{oturumipc.SIDSistem, sid}, nil))
	if err != nil {
		t.Fatalf("boru acilamadi: %v", err)
	}
	t.Cleanup(func() { l.Close() })
	exe, _ := os.Executable()
	o := &aktarmaOrtami{parcaBitt: make(chan struct{})}

	// Servis tarafi: kabul, istemci dogrulama (gercek servisteki denetimlerle
	// ayni: oturum, imaj, kullanici), merhaba, hosgeldin.
	hazir := make(chan error, 1)
	go func() {
		conn, err := l.Accept()
		if err != nil {
			hazir <- err
			return
		}
		pid, err := oturumipc.IstemciPID(conn)
		if err == nil {
			var sk oturumipc.SurecKimligi
			sk, err = oturumipc.SurecBilgisi(pid)
			if err == nil && (sk.Oturum != kimlik || !oturumipc.YolEsit(sk.Imaj, exe) || !strings.EqualFold(sk.SID, sid)) {
				err = fmt.Errorf("istemci dogrulanamadi: %#v", sk)
			}
		}
		if err != nil {
			conn.Close()
			hazir <- err
			return
		}
		ok, merhaba, err := merhabaOku(conn)
		if err != nil {
			hazir <- err
			return
		}
		if merhaba.Surum != "sinama" || merhaba.Oturum != kimlik || merhaba.PID != os.Getpid() {
			hazir <- fmt.Errorf("merhaba yanlis: %#v", merhaba)
			return
		}
		o.yb = yeniYardimciBaglantisi(conn, merhaba, log.New(io.Discard, "", 0))
		o.yb.oturum = kimlik
		for _, s := range secenekler {
			if s.servis != nil {
				s.servis(o.yb)
			}
		}
		o.yb.basla(ok, nil)
		hazir <- o.yb.yaz(oturumipc.Ileti{T: oturumipc.THosgeldin, Surum: "sinama"})
	}()

	// Oturum parcasi: ayni surecte, gercek boru istemcisi.
	ist := istemci.Yeni(istemci.Ayar{Gunluk: log.New(io.Discard, "", 0), OturumIsleri: true,
		Kilitle: func() error { o.kilitSay.Add(1); return nil }})
	ctx, iptal := context.WithCancel(context.Background())
	o.parcaIpt = iptal
	bctx, biptal := context.WithTimeout(ctx, 5*time.Second)
	defer biptal()
	conn, err := oturumipc.Baglan(bctx, yol)
	if err != nil {
		t.Fatalf("parca baglanamadi: %v", err)
	}
	ha := oturum.HizmetAyari{Istemci: ist, Surum: "sinama", Oturum: kimlik, Kullanici: "sinama"}
	for _, s := range secenekler {
		if s.parca != nil {
			s.parca(&ha)
		}
	}
	go func() {
		defer close(o.parcaBitt)
		_, _ = oturum.Hizmet(ctx, conn, ha)
	}()
	if err := <-hazir; err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() {
		iptal()
		<-o.parcaBitt
		o.yb.kapat()
	})
	return o
}

// toplayici, aktarilan ciktiyi zamanlariyla biriktirir.
type toplayici struct {
	mu       sync.Mutex
	out, err strings.Builder
	ilk      time.Time
}

func (c *toplayici) yaz(akis, veri string) {
	c.mu.Lock()
	defer c.mu.Unlock()
	if c.ilk.IsZero() {
		c.ilk = time.Now()
	}
	if akis == protokol.AkisErr {
		c.err.WriteString(veri)
	} else {
		c.out.WriteString(veri)
	}
}

func (c *toplayici) metin() (string, string) {
	c.mu.Lock()
	defer c.mu.Unlock()
	return c.out.String(), c.err.String()
}

func kabukArgumani(komut, kabuk string) json.RawMessage {
	ham, _ := json.Marshal(protokol.KabukArg{Komut: komut, Kabuk: kabuk})
	return ham
}

func surecYasiyor(pid int) bool {
	h, err := windows.OpenProcess(windows.SYNCHRONIZE, false, uint32(pid))
	if err != nil {
		return false
	}
	defer windows.CloseHandle(h)
	olay, err := windows.WaitForSingleObject(h, 0)
	return err == nil && olay == uint32(windows.WAIT_TIMEOUT)
}

func olmesiniBekle(t *testing.T, pid int) {
	t.Helper()
	son := time.Now().Add(10 * time.Second)
	for time.Now().Before(son) {
		if !surecYasiyor(pid) {
			return
		}
		time.Sleep(50 * time.Millisecond)
	}
	t.Fatalf("surec (PID %d) olmedi", pid)
}

// TestMain: sinama ikilisi "yardimci-ebeveyn" ile cagrilirsa bir cocuk
// dogurup bekleyen yardimci olur (surec agacinin oldurulmesi boyle sinanir).
func TestMain(m *testing.M) {
	if len(os.Args) > 1 {
		switch os.Args[1] {
		case "yardimci-ebeveyn":
			cocuk := exec.Command(os.Args[0], "yardimci-cocuk")
			if err := cocuk.Start(); err != nil {
				os.Exit(9)
			}
			fmt.Printf("ebeveyn=%d cocuk=%d\n", os.Getpid(), cocuk.Process.Pid)
			_ = cocuk.Wait()
			os.Exit(0)
		case "yardimci-cocuk":
			time.Sleep(3 * time.Minute)
			os.Exit(0)
		}
	}
	os.Exit(m.Run())
}

// uzunKomut, kendi ve cocugunun PID'ini yazip dakikalarca bekleyen yardimcidir.
func uzunKomut(t *testing.T) json.RawMessage {
	t.Helper()
	exe, err := os.Executable()
	if err != nil {
		t.Fatal(err)
	}
	return kabukArgumani(`"`+exe+`" yardimci-ebeveyn`, protokol.KabukCmd)
}

var agacDeseni = regexp.MustCompile(`ebeveyn=(\d+) cocuk=(\d+)`)

func agacBekle(t *testing.T, c *toplayici) (int, int) {
	t.Helper()
	son := time.Now().Add(30 * time.Second)
	for time.Now().Before(son) {
		out, _ := c.metin()
		if e := agacDeseni.FindStringSubmatch(out); e != nil {
			a, _ := strconv.Atoi(e[1])
			b, _ := strconv.Atoi(e[2])
			return a, b
		}
		time.Sleep(50 * time.Millisecond)
	}
	out, errs := c.metin()
	t.Fatalf("PID satiri gelmedi: out=%q err=%q", out, errs)
	return 0, 0
}

func TestAktarmaAkanCiktiVeCikisKodu(t *testing.T) {
	o := yeniAktarmaOrtami(t)
	c := &toplayici{}
	basla := time.Now()
	kod, hata, sonuc := o.yb.yurut(protokol.TurKabuk)(context.Background(), kabukArgumani("echo bir& ping -n 3 127.0.0.1 >nul & echo iki", protokol.KabukCmd), c.yaz)
	bitis := time.Now()
	out, _ := c.metin()
	if kod != 0 || hata != "" || sonuc != nil {
		t.Fatalf("sonuc: %d %q %v", kod, hata, sonuc)
	}
	if strings.Join(strings.Fields(out), " ") != "bir iki" {
		t.Fatalf("cikti: %q", out)
	}
	// Ilk parca komut bitmeden geldi: cikti gercekten akiyor.
	if bitis.Sub(c.ilk) < 700*time.Millisecond || c.ilk.Sub(basla) > 1500*time.Millisecond {
		t.Fatalf("cikti akmadi: ilk %v, bitis %v", c.ilk.Sub(basla), bitis.Sub(basla))
	}
	c2 := &toplayici{}
	kod, hata, _ = o.yb.yurut(protokol.TurKabuk)(context.Background(), kabukArgumani("echo hata 1>&2 & exit 3", protokol.KabukCmd), c2.yaz)
	out, errs := c2.metin()
	if kod != 3 || hata != "" || out != "" || strings.TrimSpace(errs) != "hata" {
		t.Fatalf("exit 3: %d %q out=%q err=%q", kod, hata, out, errs)
	}
	// Bozuk arguman parcanin kendi hata koduyla doner.
	kod, hata, _ = o.yb.yurut(protokol.TurKabuk)(context.Background(), json.RawMessage(`{}`), (&toplayici{}).yaz)
	if kod != -1 || hata != protokol.HataGecersizArg {
		t.Fatalf("bos komut: %d %q", kod, hata)
	}
	// Parcada olmayan tur.
	kod, hata, _ = o.yb.yurut(protokol.TurGuncelle)(context.Background(), nil, (&toplayici{}).yaz)
	if kod != -1 || hata != protokol.HataDesteklenmiyor {
		t.Fatalf("guncelle: %d %q", kod, hata)
	}
}

func TestAktarmaKilitleSahtesi(t *testing.T) {
	o := yeniAktarmaOrtami(t)
	c := &toplayici{}
	kod, hata, _ := o.yb.yurut(protokol.TurKilitle)(context.Background(), nil, c.yaz)
	out, _ := c.metin()
	if kod != 0 || hata != "" || o.kilitSay.Load() != 1 || !strings.Contains(out, "kilitlendi") {
		t.Fatalf("kilitle: %d %q sayi=%d out=%q", kod, hata, o.kilitSay.Load(), out)
	}
}

func TestAktarmaIptalSurecAgaciniOldurur(t *testing.T) {
	o := yeniAktarmaOrtami(t)
	c := &toplayici{}
	ctx, iptal := context.WithCancelCause(context.Background())
	sonuc := make(chan [2]any, 1)
	go func() {
		kod, hata, _ := o.yb.yurut(protokol.TurKabuk)(ctx, uzunKomut(t), c.yaz)
		sonuc <- [2]any{kod, hata}
	}()
	ebeveyn, cocuk := agacBekle(t, c)
	if !surecYasiyor(ebeveyn) || !surecYasiyor(cocuk) {
		t.Fatal("iptalden once surecler yasamali")
	}
	basla := time.Now()
	iptal(istemci.ErrGorevIptal)
	var s [2]any
	select {
	case s = <-sonuc:
	case <-time.After(20 * time.Second):
		t.Fatal("iptal edilen gorev donmedi")
	}
	if s[0].(int) != -1 || time.Since(basla) > 10*time.Second {
		t.Fatalf("iptal: %v (%v)", s, time.Since(basla))
	}
	olmesiniBekle(t, ebeveyn)
	olmesiniBekle(t, cocuk)
}

func TestAktarmaZamanAsimiSurecAgaciniOldurur(t *testing.T) {
	o := yeniAktarmaOrtami(t)
	c := &toplayici{}
	ctx, iptal := context.WithTimeoutCause(context.Background(), 3*time.Second, istemci.ErrGorevZamanAsimi)
	defer iptal()
	basla := time.Now()
	kod, _, _ := o.yb.yurut(protokol.TurKabuk)(ctx, uzunKomut(t), c.yaz)
	gecen := time.Since(basla)
	if kod != -1 || gecen < 2900*time.Millisecond || gecen > 15*time.Second {
		t.Fatalf("zaman asimi: kod %d, %v", kod, gecen)
	}
	if context.Cause(ctx) != istemci.ErrGorevZamanAsimi {
		t.Fatal("neden zaman asimi olmali")
	}
	ebeveyn, cocuk := agacBekle(t, c)
	olmesiniBekle(t, ebeveyn)
	olmesiniBekle(t, cocuk)
}

func TestAktarmaEsZamanliGorevlerKarismaz(t *testing.T) {
	o := yeniAktarmaOrtami(t)
	var wg sync.WaitGroup
	hatalar := make(chan string, 4)
	for i := 0; i < 4; i++ {
		wg.Add(1)
		go func(i int) {
			defer wg.Done()
			c := &toplayici{}
			komut := fmt.Sprintf("echo g%d-a& ping -n 2 127.0.0.1 >nul & echo g%d-b& exit %d", i, i, i)
			kod, _, _ := o.yb.yurut(protokol.TurKabuk)(context.Background(), kabukArgumani(komut, protokol.KabukCmd), c.yaz)
			out, _ := c.metin()
			if kod != i || strings.Join(strings.Fields(out), " ") != fmt.Sprintf("g%d-a g%d-b", i, i) {
				hatalar <- fmt.Sprintf("gorev %d: kod %d out %q", i, kod, out)
			}
		}(i)
	}
	wg.Wait()
	close(hatalar)
	for h := range hatalar {
		t.Error(h)
	}
}

func TestAktarmaParcaKapanirsaOturumKoptu(t *testing.T) {
	o := yeniAktarmaOrtami(t)
	c := &toplayici{}
	sonuc := make(chan [2]any, 1)
	go func() {
		kod, hata, _ := o.yb.yurut(protokol.TurKabuk)(context.Background(), uzunKomut(t), c.yaz)
		sonuc <- [2]any{kod, hata}
	}()
	ebeveyn, cocuk := agacBekle(t, c)
	o.parcaIpt() // parca kapanir (oturum kapandi ya da parca coktu gibi)
	select {
	case s := <-sonuc:
		if s[0].(int) != -1 || s[1].(string) != protokol.HataOturumKoptu {
			t.Fatalf("oturum_koptu beklenirdi: %v", s)
		}
	case <-time.After(20 * time.Second):
		t.Fatal("parca kapaninca gorev donmedi")
	}
	// Parca kapanirken surdurdugu surec agacini oldurur.
	olmesiniBekle(t, ebeveyn)
	olmesiniBekle(t, cocuk)
	// Kapanmis baglantiya yeni gorev hemen oturum_koptu doner.
	kod, hata, _ := o.yb.yurut(protokol.TurKabuk)(context.Background(), kabukArgumani("echo x", protokol.KabukCmd), (&toplayici{}).yaz)
	if kod != -1 || hata != protokol.HataOturumKoptu {
		t.Fatalf("kapali baglanti: %d %q", kod, hata)
	}
}

// kayitTamponu, es zamanli yazilabilen bayt tamponudur.
type kayitTamponu struct {
	mu sync.Mutex
	b  []byte
}

func (k *kayitTamponu) Write(p []byte) (int, error) {
	k.mu.Lock()
	defer k.mu.Unlock()
	k.b = append(k.b, p...)
	return len(p), nil
}

func (k *kayitTamponu) String() string {
	k.mu.Lock()
	defer k.mu.Unlock()
	return string(k.b)
}

// Asama 7.3: parcanin masa bileti istegi gercek boru uzerinden servise gider;
// servis oturumu parcanin beyanindan degil borunun dogrulanmis oturumundan
// koyar; yanit ayni istek kimligiyle parcaya doner.
func TestMasaBiletiBoruUzerinden(t *testing.T) {
	biletci := &oturum.MasaBiletci{}
	kayit := &kayitTamponu{}
	var gelen atomic.Uint32
	gelen.Store(1 << 31)
	ajan := &sahteBiletAjani{yanit: &protokol.MasaBilet{Bilet: "m1.0011223344556677.gizli-deger", SureSn: 600}}
	yeniAktarmaOrtami(t, aktarmaSecenegi{
		servis: func(yb *yardimciBaglantisi) {
			// Gercek serviste yb.oturum borunun dogrulanan oturumudur
			// (baglantiKabul); burada merhaba'dakinden farkli bir deger
			// verilerek bilet isteginin o alani kullandigi gosterilir.
			yb.oturum = 7777
			yb.biletIste = func(ctx context.Context, oturum uint32, istek oturumipc.Ileti) oturumipc.Ileti {
				gelen.Store(oturum)
				if istek.Yenile == "kotu" {
					return oturumipc.Ileti{Hata: protokol.HataBiletGecersiz, Neden: "geçersiz"}
				}
				return masaBiletiAl(ctx, ajan, oturum, istek)
			}
		},
		parca: func(h *oturum.HizmetAyari) {
			h.Bilet = biletci
			h.BoruKaydi = kayit
		},
	})
	ctx, iptal := context.WithTimeout(context.Background(), 10*time.Second)
	defer iptal()
	b, err := biletci.BiletAl(ctx, "")
	if err != nil || b.Deger != "m1.0011223344556677.gizli-deger" || b.Sure != 10*time.Minute || b.Merkez != "https://maestro.example/pwa/ajan" {
		t.Fatalf("bilet: %#v %v", b, err)
	}
	if gelen.Load() != 7777 || ajan.oturum != 7777 {
		t.Fatalf("servis parcanin beyanini degil dogrulanmis oturumu koymali: %d %d", gelen.Load(), ajan.oturum)
	}
	if _, err := biletci.BiletAl(ctx, "kotu"); err == nil || !strings.Contains(err.Error(), protokol.HataBiletGecersiz) {
		t.Fatalf("yenileme reddi: %v", err)
	}
	if ajan.yenile != "" {
		t.Fatalf("ilk istek yenileme degildi: %q", ajan.yenile)
	}
	if k := kayit.String(); !strings.Contains(k, `"t":"masa_bilet"`) || !strings.Contains(k, "gizli-deger") {
		t.Fatalf("boru kaydi yanitlari icermeli: %s", k)
	}
}
