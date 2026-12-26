package istemci

import (
	"errors"
	"os/user"
	"strings"
	"testing"
)

func sahteKullanicilar(ad string) (*user.User, error) {
	switch ad {
	case "deniz":
		return &user.User{Uid: "1000", Gid: "1000", Username: "deniz", HomeDir: "/home/deniz"}, nil
	case "bozuk":
		return &user.User{Uid: "abc", Gid: "1", Username: "bozuk"}, nil
	}
	return nil, user.UnknownUserError(ad)
}

func TestKullaniciCoz(t *testing.T) {
	gruplar := func(u *user.User) ([]string, error) { return []string{"1000", "27", "44", "27", "x"}, nil }
	k, err := kullaniciCoz("deniz", sahteKullanicilar, gruplar)
	if err != nil {
		t.Fatal(err)
	}
	if k.Ad != "deniz" || k.Uid != 1000 || k.Gid != 1000 || k.Ev != "/home/deniz" {
		t.Fatalf("kullanici: %#v", k)
	}
	// Birincil grup basta, tekrar ve bozuk grup yok.
	if len(k.Gruplar) != 3 || k.Gruplar[0] != 1000 || k.Gruplar[1] != 27 || k.Gruplar[2] != 44 {
		t.Fatalf("gruplar: %v", k.Gruplar)
	}
	if _, err := kullaniciCoz("yok", sahteKullanicilar, gruplar); err == nil {
		t.Fatal("olmayan kullanici hata vermeli")
	}
	if _, err := kullaniciCoz("bozuk", sahteKullanicilar, gruplar); err == nil {
		t.Fatal("sayi olmayan uid hata vermeli")
	}
	if _, err := kullaniciCoz(" ", sahteKullanicilar, gruplar); err == nil {
		t.Fatal("bos ad hata vermeli")
	}
	if _, err := kullaniciCoz("deniz", sahteKullanicilar, func(*user.User) ([]string, error) { return nil, errors.New("okunamadi") }); err == nil {
		t.Fatal("grup okunamazsa hata vermeli")
	}
}

func TestSurecKullanicisiOrtami(t *testing.T) {
	k := &SurecKullanicisi{Ad: "deniz", Uid: 1000, Gid: 1000, Ev: "/home/deniz"}
	ortam := k.ortam([]string{"PATH=/usr/bin", "HOME=/root", "USER=root", "LANG=tr_TR.UTF-8", "XDG_RUNTIME_DIR=/run/user/0"})
	metin := strings.Join(ortam, "\n")
	for _, s := range []string{"PATH=/usr/bin", "LANG=tr_TR.UTF-8", "HOME=/home/deniz", "USER=deniz", "LOGNAME=deniz", "XDG_RUNTIME_DIR=/run/user/1000"} {
		if !strings.Contains(metin, s) {
			t.Errorf("ortamda %q yok:\n%s", s, metin)
		}
	}
	for _, s := range []string{"HOME=/root", "USER=root", "/run/user/0"} {
		if strings.Contains(metin, s) {
			t.Errorf("ortamda %q kalmamali", s)
		}
	}
	i := &Istemci{ayar: Ayar{SurecKullanicisi: k}}
	if i.evDizini() != "/home/deniz" {
		t.Fatalf("ev dizini: %q", i.evDizini())
	}
}
