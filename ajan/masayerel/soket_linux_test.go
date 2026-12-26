//go:build linux

package masayerel

// Yalniz Linux'ta kosar (CI'nin Linux isi): gercek Unix alan soketi,
// cekirdekten gelen kimlik (SO_PEERCRED), soketin ve dizinin izinleri.

import (
	"context"
	"errors"
	"io/fs"
	"log"
	"net"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"syscall"
	"testing"
	"time"

	"github.com/ubden/maestro/protokol"
)

// sinamaSoketi, gecici dizinde gercek soketle sunucu baslatir.
func sinamaSoketi(t *testing.T, a *sahteAjan, uid uint32, sahiplik bool) (*Sunucu, string, *tampon) {
	t.Helper()
	yol := filepath.Join(t.TempDir(), "masa.sock")
	g := &tampon{}
	s, err := baslat(Ayar{Yol: yol, Uid: uid, Kullanici: "sinama", Ajan: a, Surum: "sinama", Gunluk: log.New(g, "", 0)}, sahiplik)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = s.Kapat() })
	return s, yol, g
}

func TestSoketIzinleriVeKimlik(t *testing.T) {
	a := &sahteAjan{}
	uid := uint32(os.Getuid())
	s, yol, g := sinamaSoketi(t, a, uid, true)
	fi, err := os.Lstat(yol)
	if err != nil {
		t.Fatal(err)
	}
	st := fi.Sys().(*syscall.Stat_t)
	if fi.Mode().Type() != fs.ModeSocket || fi.Mode().Perm() != 0o600 || st.Uid != uid {
		t.Fatalf("soket 0600 ve sahibi izinli kullanici olmali: %v uid %d", fi.Mode(), st.Uid)
	}
	// Gecici ad kalmadi.
	girdiler, _ := os.ReadDir(filepath.Dir(yol))
	if len(girdiler) != 1 {
		t.Fatalf("dizinde yalniz soket olmali: %v", girdiler)
	}
	ctx, iptal := context.WithTimeout(context.Background(), 10*time.Second)
	defer iptal()
	ist, err := Baglan(ctx, yol)
	if err != nil {
		t.Fatal(err)
	}
	y, err := ist.BiletIste(ctx, "")
	if err != nil {
		t.Fatal(err)
	}
	if y.Oturum != uid || !strings.HasPrefix(y.Bilet, "m1.") {
		t.Fatalf("yanit: %#v", y)
	}
	a.mu.Lock()
	oturum := a.istekler[0].oturum
	a.mu.Unlock()
	if oturum != uid {
		t.Fatalf("merkeze giden oturum cekirdekten gelen uid olmali: %d", oturum)
	}
	if !strings.Contains(g.String(), "pid "+strconv.Itoa(os.Getpid())) {
		t.Fatalf("gunlukte cekirdekten gelen pid olmali:\n%s", g.String())
	}
	_ = ist.Kapat()
	cikisBekle(t, s, 0)
	if _, n := a.sayilar(); n != 1 {
		t.Fatalf("baglanti kapaninca bilet iptal ettirilmeli: %d", n)
	}
	if err := s.Kapat(); err != nil {
		t.Fatal(err)
	}
	if _, err := os.Lstat(yol); !errors.Is(err, fs.ErrNotExist) {
		t.Fatalf("kapanista soket silinmeli: %v", err)
	}
}

func TestGercekKimlikYanlisUid(t *testing.T) {
	a := &sahteAjan{}
	// Izinli uid bu surecinki degil (root olmadan sahiplik degistirilemez;
	// soketin dosya izni sinamayi etkilemesin diye sahibi bu surec kalir).
	_, yol, g := sinamaSoketi(t, a, uint32(os.Getuid())+1, false)
	c, err := net.Dial("unix", yol)
	if err != nil {
		t.Fatal(err)
	}
	defer c.Close()
	go func() { _, _ = c.Write([]byte(`{"t":"masa_bilet_iste","istek":"1"}` + "\n")) }()
	ham, m := satirOku(t, c)
	if m["t"] != THata || m["hata"] != protokol.HataYetkisiz || len(m) != 2 {
		t.Fatalf("yetkisiz beklenirdi: %s", ham)
	}
	kapanmaBekle(t, c)
	if n, _ := a.sayilar(); n != 0 {
		t.Fatal("izinsiz uid'in istegi merkeze gitmemeli")
	}
	if !strings.Contains(g.String(), "izinsiz bağlantı reddedildi (uid "+strconv.Itoa(os.Getuid())+", pid "+strconv.Itoa(os.Getpid())+")") {
		t.Fatalf("gunluk: %s", g.String())
	}
}

func TestDizinDenetimi(t *testing.T) {
	ay := func(yol string) Ayar {
		return Ayar{Yol: yol, Uid: uint32(os.Getuid()), Ajan: &sahteAjan{}, Gunluk: log.New(&tampon{}, "", 0)}
	}
	// Grup ya da digerlerince yazilabilen dizin reddedilir.
	d := filepath.Join(t.TempDir(), "acik")
	if err := os.Mkdir(d, 0o700); err != nil {
		t.Fatal(err)
	}
	if err := os.Chmod(d, 0o770); err != nil {
		t.Fatal(err)
	}
	if _, err := Baslat(ay(filepath.Join(d, "masa.sock"))); err == nil || !strings.Contains(err.Error(), "yazabiliyor") {
		t.Fatalf("grup yazabilen dizin reddedilmeli: %v", err)
	}
	// Dizin yerine baglanti (symlink) reddedilir.
	gercek := filepath.Join(t.TempDir(), "gercek")
	if err := os.Mkdir(gercek, 0o700); err != nil {
		t.Fatal(err)
	}
	bag := filepath.Join(t.TempDir(), "bag")
	if err := os.Symlink(gercek, bag); err != nil {
		t.Fatal(err)
	}
	if _, err := Baslat(ay(filepath.Join(bag, "masa.sock"))); err == nil || !strings.Contains(err.Error(), "dizin değil") {
		t.Fatalf("baglanti dizin reddedilmeli: %v", err)
	}
	// Yolda soket olmayan dosya varsa acilmaz (silinmez).
	d = t.TempDir()
	dosya := filepath.Join(d, "masa.sock")
	if err := os.WriteFile(dosya, []byte("x"), 0o600); err != nil {
		t.Fatal(err)
	}
	if _, err := Baslat(ay(dosya)); err == nil || !strings.Contains(err.Error(), "başka bir dosya") {
		t.Fatalf("soket olmayan dosya: %v", err)
	}
	if b, _ := os.ReadFile(dosya); string(b) != "x" {
		t.Fatal("soket olmayan dosya silinmemeli")
	}
	// Goreli yol reddedilir.
	if _, err := Baslat(ay("masa.sock")); err == nil {
		t.Fatal("goreli yol reddedilmeli")
	}
	// Yoksa dizin 0711 olusturulur.
	yeniDizin := filepath.Join(t.TempDir(), "maestro-ajan")
	s, err := Baslat(ay(filepath.Join(yeniDizin, "masa.sock")))
	if err != nil {
		t.Fatal(err)
	}
	defer s.Kapat()
	if fi, err := os.Stat(yeniDizin); err != nil || fi.Mode().Perm() != 0o711 {
		t.Fatalf("olusturulan dizin 0711 olmali: %v %v", fi, err)
	}
}

func TestEskiSoketDegistirilir(t *testing.T) {
	yol := filepath.Join(t.TempDir(), "masa.sock")
	// Onceki surecten kalmis soket (dinleyen yok).
	l, err := net.ListenUnix("unix", &net.UnixAddr{Name: yol, Net: "unix"})
	if err != nil {
		t.Fatal(err)
	}
	l.SetUnlinkOnClose(false)
	_ = l.Close()
	s, err := Baslat(Ayar{Yol: yol, Uid: uint32(os.Getuid()), Ajan: &sahteAjan{}, Gunluk: log.New(&tampon{}, "", 0)})
	if err != nil {
		t.Fatalf("eski soket silinip yenisi acilmali: %v", err)
	}
	defer s.Kapat()
	ctx, iptal := context.WithTimeout(context.Background(), 10*time.Second)
	defer iptal()
	ist, err := Baglan(ctx, yol)
	if err != nil {
		t.Fatal(err)
	}
	defer ist.Kapat()
	if _, err := ist.Durum(ctx); err != nil {
		t.Fatal(err)
	}
}
