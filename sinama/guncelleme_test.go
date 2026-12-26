package sinama

import (
	"context"
	"crypto/ed25519"
	"crypto/sha256"
	"encoding/hex"
	"errors"
	"fmt"
	"net/http/httptest"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/ubden/maestro/ajan/guncelleme"
	"github.com/ubden/maestro/ajan/istemci"
	"github.com/ubden/maestro/protokol"
	"github.com/ubden/maestro/sunucu/merkez"
	"github.com/ubden/maestro/sunucu/s3"
	"github.com/ubden/maestro/sunucu/s3/sahte"
	"github.com/ubden/maestro/surum/bildirim"
	"github.com/ubden/maestro/surum/gelistirmeanahtari"
)

// Bu dosya kendini guncellemeyi gercek ikililerle uctan uca sinar: merkez
// (ayni surecte) + sahte S3 + gelistirme anahtariyla imzali bildirimler +
// sinama sirasinda derlenen uc ajan ikilisi (0.0.0-a, 0.0.0-b ve bilerek
// coken 0.0.0-c). Ajan servis kipinde (Windows'ta "servis --onplan", Linux'ta
// "servis") ayri surec olarak calisir; sinama servis yoneticisinin yerine
// gecer: surec cikinca (75 ya da cokme) yeniden baslatir.

// ikiliDerle, ajani verilen surumle (ve istege bagli ek -X ile) derler.
func ikiliDerle(t *testing.T, dizin, s, ek string) string {
	t.Helper()
	cikti := filepath.Join(dizin, "ajan-"+s)
	if runtime.GOOS == "windows" {
		cikti += ".exe"
	}
	ldflags := "-X github.com/ubden/maestro/surum.Surum=" + s
	if ek != "" {
		ldflags += " " + ek
	}
	cmd := exec.Command("go", "build", "-o", cikti, "-ldflags", ldflags, "github.com/ubden/maestro/ajan/cmd/maestro-ajan-istemci")
	cmd.Dir = ".."
	cmd.Env = append(os.Environ(), "GOTOOLCHAIN=local", "CGO_ENABLED=0")
	if out, err := cmd.CombinedOutput(); err != nil {
		t.Fatalf("%s derlenemedi: %v\n%s", s, err, out)
	}
	return cikti
}

// denetci, servis yoneticisinin yerine gecer: ajani calistirir, cikinca yeniden baslatir.
type denetci struct {
	t      *testing.T
	exe    string
	arg    []string
	gunluk *guvenliTampon

	mu       sync.Mutex
	cmd      *exec.Cmd
	cikislar []int
	durdu    bool
	dur      chan struct{}
	bitti    chan struct{}
}

func (d *denetci) baslat() {
	d.dur, d.bitti = make(chan struct{}), make(chan struct{})
	go func() {
		defer close(d.bitti)
		for {
			cmd := exec.Command(d.exe, d.arg...)
			cmd.Env = append(os.Environ(), "MAESTRO_GUNCELLEME_SAGLIK=2s")
			cmd.Stdout, cmd.Stderr = d.gunluk, d.gunluk
			surecGrubu(cmd)
			if err := cmd.Start(); err != nil {
				d.gunluk.Write([]byte("denetci: baslatilamadi: " + err.Error() + "\n"))
				return
			}
			d.mu.Lock()
			d.cmd = cmd
			d.mu.Unlock()
			err := cmd.Wait()
			kod := 0
			var ce *exec.ExitError
			if errors.As(err, &ce) {
				kod = ce.ExitCode()
			}
			d.mu.Lock()
			d.cikislar = append(d.cikislar, kod)
			d.cmd = nil
			durdu := d.durdu
			d.mu.Unlock()
			fmt.Fprintf(d.gunluk, "denetci: surec cikti (kod %d)\n", kod)
			if durdu {
				return
			}
			select {
			case <-d.dur:
				return
			case <-time.After(300 * time.Millisecond): // SCM 5 sn bekler; sinamada kisa
			}
		}
	}()
}

func (d *denetci) cikisKodlari() []int {
	d.mu.Lock()
	defer d.mu.Unlock()
	return append([]int(nil), d.cikislar...)
}

func (d *denetci) pid() int {
	d.mu.Lock()
	defer d.mu.Unlock()
	if d.cmd == nil || d.cmd.Process == nil {
		return 0
	}
	return d.cmd.Process.Pid
}

// yeniden baslatmayi keser; calisan surec kendiliginden durmali (nazikDurdur).
func (d *denetci) birak() {
	d.mu.Lock()
	d.durdu = true
	d.mu.Unlock()
	select {
	case <-d.dur:
	default:
		close(d.dur)
	}
}

func (d *denetci) oldur() {
	d.birak()
	d.mu.Lock()
	if d.cmd != nil && d.cmd.Process != nil {
		_ = d.cmd.Process.Kill()
	}
	d.mu.Unlock()
}

// guncellemeOrtami, sahte S3'lu merkez ve gelistirme anahtaridir.
type guncellemeOrtami struct {
	*ortam
	f    *sahte.Sunucu
	ozel ed25519.PrivateKey
}

func yeniGuncellemeOrtami(t *testing.T) *guncellemeOrtami {
	t.Helper()
	f := sahte.Yeni("ornek-maestro", "nbg1", sinamaS3Kimligi)
	sunucu := httptest.NewServer(f)
	t.Cleanup(sunucu.Close)
	ist, err := s3.Yeni(s3.Ayar{Adres: sunucu.URL, Bolge: "nbg1", Kova: "ornek-maestro", Onek: "aktarim/", Kimlik: sinamaS3Kimligi})
	if err != nil {
		t.Fatal(err)
	}
	o := yeniOrtam(t, func(a *merkez.Ayar) {
		a.S3 = ist
		a.Surum = "0.0.0-sinama" // gelistirme surumu: gelistirme anahtarina guvenir
		a.SurumYoklama = -1
		a.TemizlikAraligi = -1
	})
	ozel, err := bildirim.OzelAnahtarCoz(gelistirmeanahtari.OzelAnahtar)
	if err != nil {
		t.Fatal(err)
	}
	return &guncellemeOrtami{ortam: o, f: f, ozel: ozel}
}

// yayinla, ikiliyi ve imzali guncel bildirimi sahte kovaya koyar. kovadaki
// ikili, verilirse (bozuk) yerine konur; bildirimdeki ozet gercek ikilinindir.
func (g *guncellemeOrtami) yayinla(t *testing.T, s string, sira int64, ikili, kovadaki []byte) {
	t.Helper()
	ad := bildirim.IkiliAdi(s, runtime.GOOS, runtime.GOARCH)
	h := sha256.Sum256(ikili)
	if kovadaki == nil {
		kovadaki = ikili
	}
	g.f.Koy("surumler/"+s+"/"+ad, kovadaki, time.Now())
	b := &bildirim.Bildirim{Surum: s, Sira: sira, Gecerlilik: time.Now().Add(90 * 24 * time.Hour), Notlar: "uctan uca sinama",
		Dosyalar: map[string]bildirim.Dosya{bildirim.Platform(runtime.GOOS, runtime.GOARCH): {Ad: ad, Boyut: int64(len(ikili)), Sha256: hex.EncodeToString(h[:])}}}
	ham, err := bildirim.Kodla(b)
	if err != nil {
		t.Fatal(err)
	}
	imza, err := bildirim.Imzala(g.ozel, ham)
	if err != nil {
		t.Fatal(err)
	}
	g.f.Koy("surumler/guncel/bildirim.json.imza", imza, time.Now())
	g.f.Koy("surumler/guncel/bildirim.json", ham, time.Now())
}

func dosyaOku(t *testing.T, yol string) []byte {
	t.Helper()
	b, err := os.ReadFile(yol)
	if err != nil {
		t.Fatal(err)
	}
	return b
}

func TestKendiniGuncellemeUctanUca(t *testing.T) {
	if testing.Short() {
		t.Skip("ikili derler; -short ile atlanir")
	}
	if runtime.GOOS != "windows" && runtime.GOOS != "linux" {
		t.Skip("yalniz Windows ve Linux")
	}
	if _, err := exec.LookPath("go"); err != nil {
		t.Skip("go araci yok")
	}
	derleme := t.TempDir()
	ikiliA := ikiliDerle(t, derleme, "0.0.0-a", "")
	ikiliB := ikiliDerle(t, derleme, "0.0.0-b", "")
	ikiliC := ikiliDerle(t, derleme, "0.0.0-c", "-X github.com/ubden/maestro/ajan/guncelleme.sinamaCokmesi=evet")
	baytA, baytB, baytC := dosyaOku(t, ikiliA), dosyaOku(t, ikiliB), dosyaOku(t, ikiliC)

	g := yeniGuncellemeOrtami(t)
	g.yayinla(t, "0.0.0-a", 100, baytA, nil)

	// Kurulu ajan: gecici kurulum klasorunde A; kimlik gercek kayitla.
	kur := t.TempDir()
	ad := "maestro-ajan-istemci"
	if runtime.GOOS == "windows" {
		ad += ".exe"
	}
	kurulu := filepath.Join(kur, ad)
	if err := os.WriteFile(kurulu, baytA, 0o755); err != nil {
		t.Fatal(err)
	}
	veri := filepath.Join(t.TempDir(), "veri")
	k, err := istemci.Kaydol(context.Background(), g.sunucu.URL+protokol.YolOneki+"/", g.kodAl(""), "Guncellenen PC", veri, nil)
	if err != nil {
		t.Fatal(err)
	}
	id := k.AjanID
	onek := fmt.Sprintf("maestro-gsinama-%d-%d", os.Getpid(), time.Now().UnixNano())
	d := &denetci{t: t, exe: kurulu, arg: servisArgumanlari(veri, onek), gunluk: &guvenliTampon{}}
	d.baslat()
	t.Cleanup(func() {
		nazikDurdur(t, g.ortam, d, id, onek)
		if t.Failed() {
			t.Logf("ajan gunlugu:\n%s", d.gunluk.String())
			t.Logf("merkez gunlugu:\n%s", g.merkezGunluk.String())
		}
	})
	surumBekle := func(s string, sure time.Duration) {
		t.Helper()
		bekle(t, sure, "ajan "+s+" surumuyle cevrimici olmadi", func() bool {
			a := g.ajanBul(id)
			return a.Cevrimici && a.Surum == s
		})
	}
	kayit := func() guncelleme.Kayit {
		t.Helper()
		// Ajan kaydi tam o anda yeniden yaziyor olabilir (Windows'ta paylasim
		// ihlali; CI'da goruldu): kisa sure yeniden dene.
		var kk *guncelleme.Kayit
		var err error
		for son := time.Now().Add(3 * time.Second); ; time.Sleep(50 * time.Millisecond) {
			if kk, err = guncelleme.KayitOku(guncelleme.GercekFS(), veri); err == nil {
				return *kk
			}
			if time.Now().After(son) {
				t.Fatal(err)
			}
		}
	}
	surumBekle("0.0.0-a", 30*time.Second)
	eskiParca := parcaBekle(t, onek, "0.0.0-a", 0)

	t.Run("A'dan B'ye guncelleme, saglik onayi, parca yeniden baslar", func(t *testing.T) {
		g.yayinla(t, "0.0.0-b", 200, baytB, nil)
		kod, out, errc := g.komut("guncelle", id, "--simdi")
		if kod != 0 || !strings.Contains(out, "güncelleniyor") || !strings.Contains(out, "imzası doğrulandı") {
			t.Fatalf("guncelle: kod=%d\n%s\n%s", kod, out, errc)
		}
		surumBekle("0.0.0-b", 60*time.Second)
		bekle(t, 30*time.Second, "saglik onayi gelmedi", func() bool {
			k := kayit()
			return k.Bekleyen == nil && k.KabulSira == 200 && k.SonOlay != nil && k.SonOlay.Tur == guncelleme.OlayGuncellendi
		})
		if !bytesEsit(dosyaOku(t, kurulu), baytB) || !bytesEsit(dosyaOku(t, kurulu+".eski"), baytA) {
			t.Fatal("kurulu ikili B, yedek A olmali")
		}
		if kc := d.cikisKodlari(); len(kc) != 1 || kc[0] != guncelleme.CikisKodu {
			t.Fatalf("A tek kez 75 ile cikmali: %v", kc)
		}
		if strings.Contains(g.merkezGunluk.String(), "veda yok") {
			t.Fatal("guncelleme beklenmedik kopus sayilmamali")
		}
		if !strings.Contains(g.merkezGunluk.String(), "(guncelleme)") {
			t.Fatal("merkez guncelleme vedasini gormeli")
		}
		yeni := parcaBekle(t, onek, "0.0.0-b", eskiParca)
		if eskiParca != 0 {
			bekle(t, 20*time.Second, "eski surumun parcasi olmedi", func() bool { return !surecYasiyor(eskiParca) })
		}
		_ = yeni
		// Onaydan sonra ajan bilgisini yeniler (bilgi cercevesi); liste "güncel" gosterir.
		bekle(t, 10*time.Second, "liste guncel gostermedi", func() bool {
			kod, out, _ = g.komut("liste")
			return kod == 0 && strings.Contains(out, "0.0.0-b") && strings.Contains(out, "güncel") && !strings.Contains(out, "onay bekliyor")
		})
	})

	t.Run("degistirilmis ikili reddedilir, B calismaya devam eder", func(t *testing.T) {
		bozuk := append([]byte(nil), baytC...)
		bozuk[len(bozuk)/2] ^= 0xff
		g.yayinla(t, "0.0.0-c", 300, baytC, bozuk)
		pid := d.pid()
		kod, out, errc := g.komut("guncelle", id, "--simdi")
		if kod == 0 || !strings.Contains(out, "REDDEDİLDİ") || !strings.Contains(out, "SHA-256") {
			t.Fatalf("bozuk ikili reddedilmeli: kod=%d\n%s\n%s", kod, out, errc)
		}
		time.Sleep(time.Second)
		if d.pid() != pid || len(d.cikisKodlari()) != 1 || !bytesEsit(dosyaOku(t, kurulu), baytB) {
			t.Fatal("reddedilen guncellemede surec ve ikili degismemeli")
		}
		if _, err := os.Stat(kurulu + ".yeni"); err == nil {
			t.Fatal("reddedilen ikili diskte kalmamali")
		}
	})

	t.Run("eski sirali bildirim reddedilir", func(t *testing.T) {
		g.yayinla(t, "0.0.0-d", 150, baytA, nil)
		kod, out, errc := g.komut("guncelle", id, "--simdi")
		if kod == 0 || !strings.Contains(out, "REDDEDİLDİ") || !strings.Contains(out, "sırası") {
			t.Fatalf("eski sira reddedilmeli: kod=%d\n%s\n%s", kod, out, errc)
		}
		if len(d.cikisKodlari()) != 1 || g.ajanBul(id).Surum != "0.0.0-b" {
			t.Fatal("B calismaya devam etmeli")
		}
	})

	t.Run("yeni surum cokuyor: geri alinir, B geri gelir", func(t *testing.T) {
		g.yayinla(t, "0.0.0-c", 400, baytC, nil)
		kod, out, errc := g.komut("guncelle", id, "--simdi")
		if kod != 0 || !strings.Contains(out, "güncelleniyor") {
			t.Fatalf("guncelle: kod=%d\n%s\n%s", kod, out, errc)
		}
		bekle(t, 90*time.Second, "geri alma olmadi", func() bool {
			k := kayit()
			return k.SonOlay != nil && k.SonOlay.Tur == guncelleme.OlayGeriAlindi && k.Bekleyen == nil
		})
		surumBekle("0.0.0-b", 60*time.Second)
		k := kayit()
		if k.SonOlay.Neden != guncelleme.NedenCokme || k.KabulSira != 400 || k.SonOlay.HedefSurum != "0.0.0-c" {
			t.Fatalf("geri alma kaydi: %#v %#v", k, k.SonOlay)
		}
		if !bytesEsit(dosyaOku(t, kurulu), baytB) {
			t.Fatal("kurulu ikili yeniden B olmali")
		}
		// 75 (A->B), 75 (B->C), uc cokme (2), 75 (C geri aldi), sonra B calisiyor.
		kc := d.cikisKodlari()
		if len(kc) != 6 || kc[1] != guncelleme.CikisKodu || kc[2] == 0 || kc[3] == 0 || kc[4] == 0 || kc[5] != guncelleme.CikisKodu {
			t.Fatalf("cikis kodlari: %v", kc)
		}
		// Ayni bildirim bir daha denenmez.
		kod, out, _ = g.komut("guncelle", id, "--simdi")
		if kod == 0 || !strings.Contains(out, "geri alındı") {
			t.Fatalf("geri alinan surum yeniden denenmemeli: kod=%d %s", kod, out)
		}
		if len(d.cikisKodlari()) != 6 {
			t.Fatal("yeniden deneme olmamali")
		}
	})
}

func bytesEsit(a, b []byte) bool {
	if len(a) != len(b) {
		return false
	}
	for i := range a {
		if a[i] != b[i] {
			return false
		}
	}
	return true
}
