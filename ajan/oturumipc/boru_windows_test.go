//go:build windows

package oturumipc

import (
	"context"
	"fmt"
	"os"
	"strings"
	"testing"
	"time"

	"golang.org/x/sys/windows"
)

func benzersizOnek(t *testing.T) string {
	return fmt.Sprintf("maestro-sinama-%d-%d", os.Getpid(), time.Now().UnixNano())
}

func TestSDDLKurulumu(t *testing.T) {
	sid := "S-1-5-21-1-2-3-1001"
	s := SDDL([]string{SIDSistem}, []string{sid})
	if s != "D:P(A;;GA;;;SY)(A;;0x12019b;;;"+sid+")" {
		t.Fatalf("SDDL: %s", s)
	}
	sd, err := windows.SecurityDescriptorFromString(s)
	if err != nil {
		t.Fatalf("SDDL cozulemedi: %v", err)
	}
	ctl, _, _ := sd.Control()
	if ctl&windows.SE_DACL_PROTECTED == 0 {
		t.Fatal("DACL korumali (devralmasiz) olmali")
	}
	// Istemci maskesinde FILE_APPEND_DATA (= FILE_CREATE_PIPE_INSTANCE) yok.
	if IstemciErisimi&windows.FILE_APPEND_DATA != 0 || IstemciErisimi != 0x12019b {
		t.Fatalf("istemci erisimi yanlis: %#x", IstemciErisimi)
	}
	if got := SDDL([]string{"SY", "BA"}, []string{"AU"}); got != "D:P(A;;GA;;;SY)(A;;GA;;;BA)(A;;0x12019b;;;AU)" {
		t.Fatalf("durum borusu SDDL: %s", got)
	}
	if !strings.HasPrefix(OturumBorusu("maestro-ajan", 3), `\\.\pipe\maestro-ajan-oturum-3`) || DenetimBorusu("x") != `\\.\pipe\x-denetim` {
		t.Fatal("boru adlari yanlis")
	}
}

func TestBoruBaglantisiVeSurecKimligi(t *testing.T) {
	sid, err := GecerliKullaniciSID()
	if err != nil {
		t.Fatal(err)
	}
	yol := OturumBorusu(benzersizOnek(t), GecerliOturum())
	l, err := Dinle(yol, SDDL([]string{SIDSistem, sid}, nil))
	if err != nil {
		t.Fatalf("boru acilamadi: %v", err)
	}
	defer l.Close()
	// Ayni adla ikinci sunucu acilamaz (boru isgaline karsi).
	if l2, err := Dinle(yol, SDDL([]string{SIDSistem, sid}, nil)); err == nil {
		l2.Close()
		t.Fatal("ayni adla ikinci boru acilmamali")
	}
	kabul := make(chan error, 1)
	go func() {
		c, err := l.Accept()
		if err != nil {
			kabul <- err
			return
		}
		defer c.Close()
		pid, err := IstemciPID(c)
		if err != nil {
			kabul <- err
			return
		}
		if pid != uint32(os.Getpid()) {
			kabul <- fmt.Errorf("istemci pid %d, beklenen %d", pid, os.Getpid())
			return
		}
		var m Ileti
		if err := YeniOkuyucu(c).Oku(&m); err != nil || m.T != TMerhaba {
			kabul <- fmt.Errorf("merhaba okunamadi: %v %#v", err, m)
			return
		}
		kabul <- YeniYazici(c).Yaz(Ileti{T: THosgeldin, Surum: m.Surum})
	}()
	ctx, iptal := context.WithTimeout(context.Background(), 5*time.Second)
	defer iptal()
	c, err := Baglan(ctx, yol)
	if err != nil {
		t.Fatalf("baglanilamadi: %v", err)
	}
	defer c.Close()
	if pid, err := SunucuPID(c); err != nil || pid != uint32(os.Getpid()) {
		t.Fatalf("sunucu pid: %d %v", pid, err)
	}
	if err := YeniYazici(c).Yaz(Ileti{T: TMerhaba, Surum: "s1"}); err != nil {
		t.Fatal(err)
	}
	var h Ileti
	if err := YeniOkuyucu(c).Oku(&h); err != nil || h.T != THosgeldin || h.Surum != "s1" {
		t.Fatalf("hosgeldin: %#v %v", h, err)
	}
	if err := <-kabul; err != nil {
		t.Fatal(err)
	}
	k, err := SurecBilgisi(uint32(os.Getpid()))
	if err != nil {
		t.Fatal(err)
	}
	exe, _ := os.Executable()
	if k.Oturum != GecerliOturum() || !YolEsit(k.Imaj, exe) || !strings.EqualFold(k.SID, sid) {
		t.Fatalf("surec kimligi yanlis: %#v (exe %s, sid %s)", k, exe, sid)
	}
	// Boru yoksa hemen BoruYok.
	_, err = Baglan(ctx, OturumBorusu(benzersizOnek(t)+"-yok", 99))
	if !BoruYok(err) {
		t.Fatalf("olmayan boru BoruYok vermeli: %v", err)
	}
}

func TestErisimListesiYabanciKullaniciyiReddeder(t *testing.T) {
	// Yalniz SYSTEM'e acik boruya bu kullanici (SYSTEM degil) baglanamaz.
	if tu, err := windows.GetCurrentProcessToken().GetTokenUser(); err == nil && tu.User.Sid.String() == "S-1-5-18" {
		t.Skip("SYSTEM olarak calisiyor")
	}
	yol := DenetimBorusu(benzersizOnek(t))
	l, err := Dinle(yol, SDDL([]string{SIDSistem}, nil))
	if err != nil {
		t.Fatalf("boru acilamadi: %v", err)
	}
	defer l.Close()
	ctx, iptal := context.WithTimeout(context.Background(), 3*time.Second)
	defer iptal()
	c, err := Baglan(ctx, yol)
	if err == nil {
		c.Close()
		t.Fatal("erisim listesi disindaki kullanici baglanmamali")
	}
	if !strings.Contains(strings.ToLower(err.Error()), "access") && !strings.Contains(err.Error(), "erişim") {
		t.Logf("hata: %v", err)
	}
}

// Denetim borusu (SYSTEM + Administrators) yukseltilmemis yoneticiyi de
// reddeder: UAC'li oturumda Administrators grubu belirtecte "yalniz reddet"
// olarak durur. "durdur --kod" bu yuzden yukseltilmis istem ister.
func TestYoneticiBorusuYukseltilmemisiReddeder(t *testing.T) {
	if windows.GetCurrentProcessToken().IsElevated() {
		t.Skip("surec yukseltilmis; bu sinama yukseltilmemis istem ister")
	}
	yol := DenetimBorusu(benzersizOnek(t))
	l, err := Dinle(yol, SDDL([]string{SIDSistem, SIDYoneticiler}, nil))
	if err != nil {
		t.Fatalf("boru acilamadi: %v", err)
	}
	defer l.Close()
	ctx, iptal := context.WithTimeout(context.Background(), 3*time.Second)
	defer iptal()
	c, err := Baglan(ctx, yol)
	if err == nil {
		c.Close()
		t.Fatal("yukseltilmemis surec yonetici borusuna baglanmamali")
	}
	if !strings.Contains(err.Error(), "Access is denied") && !strings.Contains(strings.ToLower(err.Error()), "erişim") {
		t.Logf("beklenen erisim reddi, gelen: %v", err)
	}
}
