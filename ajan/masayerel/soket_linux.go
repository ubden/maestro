//go:build linux

package masayerel

import (
	"context"
	"crypto/rand"
	"encoding/hex"
	"errors"
	"fmt"
	"io/fs"
	"net"
	"os"
	"path/filepath"
	"syscall"
	"time"

	"golang.org/x/sys/unix"
)

// Baslat, soketi acar ve baglanti kabul etmeye baslar. Dizin yoksa 0711
// olusturulur (ust dizin var olmali); varsa baglanti olmamali, sahibi bu
// surec olmali ve grup/digerleri yazamamali. Yolda eski bir soket varsa
// silinir; soket olmayan bir dosya varsa acilmaz.
func Baslat(a Ayar) (*Sunucu, error) {
	return baslat(a, true)
}

// baslat, Baslat'tir; sahiplik false ise soketin sahibi degistirilmez
// (sinama: root olmadan baska bir uid'e izin verilen sunucu).
func baslat(a Ayar, sahiplik bool) (*Sunucu, error) {
	s, err := yeni(a)
	if err != nil {
		return nil, err
	}
	yol := s.ayar.Yol
	if !filepath.IsAbs(yol) {
		return nil, fmt.Errorf("yerel masa: soket yolu mutlak olmalı: %s", yol)
	}
	dizin := filepath.Dir(yol)
	if err := dizinHazirla(dizin); err != nil {
		return nil, err
	}
	if fi, err := os.Stat(dizin); err == nil && s.ayar.Uid != uint32(os.Geteuid()) && fi.Mode().Perm()&0o001 == 0 {
		s.gunluk.Printf("yerel masa: UYARI: %s dizinine diğerleri giremiyor (%#o); uid %d sokete ulaşamaz", dizin, fi.Mode().Perm(), s.ayar.Uid)
	}
	if fi, err := os.Lstat(yol); err == nil {
		if fi.Mode().Type() != fs.ModeSocket {
			return nil, fmt.Errorf("yerel masa: soket yolunda başka bir dosya var: %s", yol)
		}
		if err := os.Remove(yol); err != nil {
			return nil, fmt.Errorf("yerel masa: eski soket silinemedi: %w", err)
		}
	} else if !errors.Is(err, fs.ErrNotExist) {
		return nil, err
	}

	// Soket gecici adla dinlenir, izni ve sahibi ayarlanir, sonra yerine
	// adlandirilir: istemci soketi ancak dar izinle gorur.
	var r [6]byte
	if _, err := rand.Read(r[:]); err != nil {
		return nil, err
	}
	gecici := yol + ".yeni-" + hex.EncodeToString(r[:])
	l, err := net.ListenUnix("unix", &net.UnixAddr{Name: gecici, Net: "unix"})
	if err != nil {
		return nil, fmt.Errorf("yerel masa: soket açılamadı: %w", err)
	}
	l.SetUnlinkOnClose(false)
	vazgec := func(err error) (*Sunucu, error) {
		_ = l.Close()
		_ = os.Remove(gecici)
		return nil, err
	}
	if err := os.Chmod(gecici, 0o600); err != nil {
		return vazgec(fmt.Errorf("yerel masa: soketin izni ayarlanamadı: %w", err))
	}
	if sahiplik {
		if err := os.Lchown(gecici, int(s.ayar.Uid), -1); err != nil {
			return vazgec(fmt.Errorf("yerel masa: soketin sahibi ayarlanamadı: %w", err))
		}
	}
	if err := os.Rename(gecici, yol); err != nil {
		return vazgec(fmt.Errorf("yerel masa: soket yerine konamadı: %w", err))
	}
	s.dinleyici = l
	s.temizle = func() { soketiSil(yol) }
	s.wg.Add(1)
	go s.dinle(l)
	ad := s.ayar.Kullanici
	if ad == "" {
		ad = "?"
	}
	s.gunluk.Printf("yerel masa bileti soketi açık: %s (yalnız %s, uid %d)", yol, ad, s.ayar.Uid)
	return s, nil
}

// dizinHazirla, soketin dizinini denetler (yoksa olusturur).
func dizinHazirla(dizin string) error {
	fi, err := os.Lstat(dizin)
	if errors.Is(err, fs.ErrNotExist) {
		if err := os.Mkdir(dizin, 0o711); err != nil && !errors.Is(err, fs.ErrExist) {
			return fmt.Errorf("yerel masa: dizin oluşturulamadı: %w", err)
		} else if err == nil {
			_ = os.Chmod(dizin, 0o711) // umask'tan bagimsiz
		}
		fi, err = os.Lstat(dizin)
	}
	if err != nil {
		return fmt.Errorf("yerel masa: dizin okunamadı: %w", err)
	}
	if !fi.IsDir() {
		return fmt.Errorf("yerel masa: %s dizin değil (bağlantı olabilir)", dizin)
	}
	st, ok := fi.Sys().(*syscall.Stat_t)
	if !ok || st.Uid != uint32(os.Geteuid()) {
		return fmt.Errorf("yerel masa: %s dizininin sahibi bu süreç değil", dizin)
	}
	if fi.Mode().Perm()&0o022 != 0 {
		return fmt.Errorf("yerel masa: %s dizinine grup ya da diğerleri yazabiliyor (%#o)", dizin, fi.Mode().Perm())
	}
	return nil
}

// soketiSil, yoldaki soketi siler (yalniz soketse).
func soketiSil(yol string) {
	if fi, err := os.Lstat(yol); err == nil && fi.Mode().Type() == fs.ModeSocket {
		_ = os.Remove(yol)
	}
}

// dinle, baglantilari kabul eder ve her birinin kimligini alir.
func (s *Sunucu) dinle(l *net.UnixListener) {
	defer s.wg.Done()
	bekleme := 5 * time.Millisecond
	for {
		c, err := l.AcceptUnix()
		if err != nil {
			if errors.Is(err, net.ErrClosed) {
				return
			}
			s.gunluk.Printf("yerel masa: kabul hatası: %v", err)
			time.Sleep(bekleme)
			if bekleme < time.Second {
				bekleme *= 2
			}
			continue
		}
		bekleme = 5 * time.Millisecond
		k, kerr := esKimligi(c)
		s.kabulEt(c, k, kerr)
	}
}

// esKimligi, bagli surecin kimligini cekirdekten (SO_PEERCRED) alir.
func esKimligi(c *net.UnixConn) (Kimlik, error) {
	ham, err := c.SyscallConn()
	if err != nil {
		return Kimlik{}, err
	}
	var cred *unix.Ucred
	var cerr error
	if err := ham.Control(func(fd uintptr) {
		cred, cerr = unix.GetsockoptUcred(int(fd), unix.SOL_SOCKET, unix.SO_PEERCRED)
	}); err != nil {
		return Kimlik{}, err
	}
	if cerr != nil {
		return Kimlik{}, cerr
	}
	return Kimlik{Uid: cred.Uid, Gid: cred.Gid, Pid: cred.Pid}, nil
}

// Baglan, yerel masa bileti soketine baglanir.
func Baglan(ctx context.Context, yol string) (*Istemci, error) {
	if yol == "" {
		yol = VarsayilanYol
	}
	var d net.Dialer
	c, err := d.DialContext(ctx, "unix", yol)
	if err != nil {
		return nil, err
	}
	return YeniIstemci(c), nil
}
