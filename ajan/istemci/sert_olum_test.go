package istemci

import (
	"bufio"
	"bytes"
	"context"
	"fmt"
	"os"
	"os/exec"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/ubden/maestro/protokol"
)

// Sert olum sinamalari: test ikilisinin kendisi "ajan" olarak yeniden
// calistirilir (TestSertOlumYardimcisi), bir kabuk gorevi baslatir; sinama o
// sureci sert oldurur (Windows TerminateProcess, Linux SIGKILL) ve gorevin
// alt soyunun (cocuk, torun) oldugunu dogrular.

const (
	ortamSertOlum  = "MAESTRO_SINAMA_SERT_OLUM" // kip: suren | biten
	ortamSertKabuk = "MAESTRO_SINAMA_KABUK"
	ortamSertKomut = "MAESTRO_SINAMA_KOMUT"
	ortamSertKayit = "MAESTRO_SINAMA_KAYIT" // Linux: gorev surecleri kaydi dizini
	ortamSertIcIce = "MAESTRO_SINAMA_IC_ICE"
)

// TestSertOlumYardimcisi, yalniz sert olum sinamasinin yardimcisi olarak
// (ortamSertOlum verilince) calisir: gorevi baslatir, "HAZIR" (suren) ya da
// "BITTI <kod>" (biten) yazar ve oldurulmeyi bekler.
func TestSertOlumYardimcisi(t *testing.T) {
	kip := os.Getenv(ortamSertOlum)
	if kip == "" {
		t.Skip("yalnız sert ölüm sınamasının yardımcısı olarak çalışır")
	}
	if os.Getenv(ortamSertIcIce) == "1" {
		if err := disIseGir(); err != nil {
			fmt.Printf("HATA dış iş: %v\n", err)
			return
		}
	}
	kayit := yeniSurecKaydi(os.Getenv(ortamSertKayit))
	var mu sync.Mutex
	cikti := func(_, veri string) {
		mu.Lock()
		fmt.Print(veri)
		mu.Unlock()
	}
	arg := argYap(t, protokol.KabukArg{Komut: os.Getenv(ortamSertKomut), Kabuk: os.Getenv(ortamSertKabuk)})
	kokBildir() // Windows: gorevin kok pid'i "KOK=<pid>" olarak yazilir
	switch kip {
	case "suren":
		go kabukCalistir(context.Background(), arg, cikti, nil, kayit)
		fmt.Println("HAZIR")
	case "biten":
		kod, hata, _ := kabukCalistir(context.Background(), arg, cikti, nil, kayit)
		fmt.Printf("BITTI %d %s\n", kod, hata)
	default:
		fmt.Printf("HATA bilinmeyen kip %q\n", kip)
		return
	}
	time.Sleep(10 * time.Minute) // sinama oldurur
}

// sertYardimci, calisan yardimci "ajan" surecidir.
type sertYardimci struct {
	cmd      *exec.Cmd
	satirlar chan string
	hata     *bytes.Buffer
	oldu     bool
}

// sertYardimciBaslat, yardimciyi baslatir; ciktisinin satirlari kanala gelir.
func sertYardimciBaslat(t *testing.T, kip, kabuk, komut, kayitDizini string, icIce bool) *sertYardimci {
	t.Helper()
	cmd := exec.Command(os.Args[0], "-test.run=^TestSertOlumYardimcisi$", "-test.count=1", "-test.timeout=15m")
	cmd.Env = append(os.Environ(),
		ortamSertOlum+"="+kip, ortamSertKabuk+"="+kabuk, ortamSertKomut+"="+komut, ortamSertKayit+"="+kayitDizini)
	if icIce {
		cmd.Env = append(cmd.Env, ortamSertIcIce+"=1")
	}
	y := &sertYardimci{cmd: cmd, satirlar: make(chan string, 256), hata: &bytes.Buffer{}}
	cmd.Stderr = y.hata
	cikis, err := cmd.StdoutPipe()
	if err != nil {
		t.Fatal(err)
	}
	if err := cmd.Start(); err != nil {
		t.Fatal(err)
	}
	go func() {
		s := bufio.NewScanner(cikis)
		for s.Scan() {
			select {
			case y.satirlar <- strings.TrimSpace(s.Text()):
			default:
			}
		}
		close(y.satirlar)
	}()
	t.Cleanup(y.oldur)
	return y
}

// bekle, onekle baslayan satiri (en cok sure kadar) bekler ve dondurur.
func (y *sertYardimci) bekle(t *testing.T, onek string, sure time.Duration) string {
	t.Helper()
	son := time.After(sure)
	for {
		select {
		case s, ok := <-y.satirlar:
			if !ok {
				t.Fatalf("yardımcı %q yazmadan bitti; stderr:\n%s", onek, y.hata.String())
			}
			if strings.HasPrefix(s, "HATA") {
				t.Fatalf("yardımcı: %s", s)
			}
			if strings.HasPrefix(s, onek) {
				return s
			}
		case <-son:
			t.Fatalf("yardımcı %v içinde %q yazmadı; stderr:\n%s", sure, onek, y.hata.String())
		}
	}
}

// oldur, yardimciyi sert oldurur (Windows TerminateProcess, Unix SIGKILL) ve
// toplar.
func (y *sertYardimci) oldur() {
	if y.oldu {
		return
	}
	y.oldu = true
	_ = y.cmd.Process.Kill()
	_ = y.cmd.Wait()
}

// bekleKosul, kosul saglanana dek (en cok sure) yoklar.
func bekleKosul(sure time.Duration, kosul func() bool) bool {
	son := time.Now().Add(sure)
	for {
		if kosul() {
			return true
		}
		if time.Now().After(son) {
			return false
		}
		time.Sleep(25 * time.Millisecond)
	}
}
