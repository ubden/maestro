//go:build !windows

package kurulum

import (
	"bytes"
	"errors"
	"io/fs"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestMasaYerelEkiUygula(t *testing.T) {
	dizin := filepath.Join(t.TempDir(), "maestro-ajan.service.d")
	yol := filepath.Join(dizin, "masa-yerel.conf")
	var cikis bytes.Buffer
	s := func(v string) *string { return &v }

	// Istenmediyse (nil) dokunulmaz.
	if d, err := masaYerelEkiUygula(yol, nil, &cikis); d || err != nil {
		t.Fatalf("nil: %v %v", d, err)
	}
	if _, err := os.Stat(dizin); !errors.Is(err, fs.ErrNotExist) {
		t.Fatal("istenmeyen ek yazilmamali")
	}
	// Yazilir.
	if d, err := masaYerelEkiUygula(yol, s("ubden"), &cikis); !d || err != nil {
		t.Fatalf("yazma: %v %v", d, err)
	}
	b, err := os.ReadFile(yol)
	if err != nil || !strings.Contains(string(b), "Environment=MAESTRO_MASA_YEREL=ubden\n") {
		t.Fatalf("ek: %v\n%s", err, b)
	}
	if fi, _ := os.Stat(yol); fi.Mode().Perm() != 0o644 {
		t.Fatalf("ek izni: %v", fi.Mode())
	}
	if !strings.Contains(cikis.String(), "masa-bilet --durum") {
		t.Fatalf("cikti: %s", cikis.String())
	}
	// Ayni icerik: degisiklik yok (yeniden baslatma gerekmez).
	if d, err := masaYerelEkiUygula(yol, s("ubden"), &cikis); d || err != nil {
		t.Fatalf("ayni ek: %v %v", d, err)
	}
	// Baska kullanici: degisir.
	if d, err := masaYerelEkiUygula(yol, s("ornek"), &cikis); !d || err != nil {
		t.Fatalf("kullanici degisti: %v %v", d, err)
	}
	// Gecersiz ad yazilmaz, var olan ek degismez.
	if _, err := masaYerelEkiUygula(yol, s("a b"), &cikis); err == nil {
		t.Fatal("gecersiz ad reddedilmeli")
	}
	if b, _ := os.ReadFile(yol); !strings.Contains(string(b), "=ornek\n") {
		t.Fatal("gecersiz istek var olan eki bozmamali")
	}
	// Bos: silinir, bos dizin de.
	if d, err := masaYerelEkiUygula(yol, s(""), &cikis); !d || err != nil {
		t.Fatalf("silme: %v %v", d, err)
	}
	if _, err := os.Stat(dizin); !errors.Is(err, fs.ErrNotExist) {
		t.Fatal("bos ek dizini silinmeli")
	}
	// Zaten yoksa: degisiklik yok.
	if d, err := masaYerelEkiUygula(yol, s(""), &cikis); d || err != nil {
		t.Fatalf("olmayan eki silme: %v %v", d, err)
	}
}

func TestMasaYerelKullanicisiRootOlamaz(t *testing.T) {
	if err := masaYerelKullanicisiDenetle("root"); err == nil || !strings.Contains(err.Error(), "root olamaz") {
		t.Fatalf("root reddedilmeli: %v", err)
	}
	if err := masaYerelKullanicisiDenetle("boyle-bir-kullanici-yok-12345"); err == nil {
		t.Fatal("olmayan kullanici reddedilmeli")
	}
}
