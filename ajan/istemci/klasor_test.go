package istemci

import (
	"errors"
	"os"
	"path"
	"path/filepath"
	"runtime"
	"strings"
	"testing"

	"github.com/ubden/maestro/protokol"
)

// sahteKaynak, verilen klasorlerin var oldugu sahte bir dosya sistemidir.
func sahteKaynak(goos, ev string, klasorler []string, ortam map[string]string, dosyalar map[string]string, api map[string]string) klasorKaynagi {
	var_ := map[string]bool{}
	for _, k := range klasorler {
		var_[k] = true
	}
	return klasorKaynagi{
		goos: goos,
		bilinen: func(kok string) (string, error) {
			if y, ok := api[kok]; ok {
				return y, nil
			}
			return "", errors.New("API yok")
		},
		ortam: func(ad string) string { return ortam[ad] },
		ev: func() (string, error) {
			if ev == "" {
				return "", errors.New("ev yok")
			}
			return ev, nil
		},
		oku: func(yol string) ([]byte, error) {
			if d, ok := dosyalar[yol]; ok {
				return []byte(d), nil
			}
			return nil, os.ErrNotExist
		},
		klasorMu: func(yol string) bool { return var_[yol] },
	}
}

func cozBekle(t *testing.T, k klasorKaynagi, kok, beklenen string, beklenenVar bool) {
	t.Helper()
	yol, var_, err := k.coz(kok)
	if err != nil || yol != beklenen || var_ != beklenenVar {
		t.Fatalf("%s: %q var=%v err=%v; beklenen %q var=%v", kok, yol, var_, err, beklenen, beklenenVar)
	}
}

func TestBilinenKlasorWindows(t *testing.T) {
	ev := filepath.Join("C:", "Users", "deniz")
	onedrive := filepath.Join(ev, "OneDrive - Ubden")
	// 1) Known Folder API OneDrive'a yonlendirilmis yeri verir; o kullanilir.
	api := map[string]string{
		protokol.KokMasaustu: filepath.Join(onedrive, "Masaüstü"),
		protokol.KokBelgeler: filepath.Join(onedrive, "Belgeler"),
	}
	k := sahteKaynak("windows", ev, []string{filepath.Join(onedrive, "Masaüstü"), filepath.Join(onedrive, "Belgeler"), filepath.Join(ev, "Downloads"), filepath.Join(ev, "Desktop")}, nil, nil, api)
	cozBekle(t, k, protokol.KokMasaustu, filepath.Join(onedrive, "Masaüstü"), true)
	cozBekle(t, k, protokol.KokBelgeler, filepath.Join(onedrive, "Belgeler"), true)
	// 2) API indirilenleri vermezse ev klasoru yedegi.
	cozBekle(t, k, protokol.KokIndirilenler, filepath.Join(ev, "Downloads"), true)
	// 3) API yok, ev altinda yok: OneDrive ortam degiskeni altindaki Turkce ad.
	k = sahteKaynak("windows", ev, []string{filepath.Join(onedrive, "Masaüstü")}, map[string]string{"OneDriveCommercial": onedrive}, nil, nil)
	cozBekle(t, k, protokol.KokMasaustu, filepath.Join(onedrive, "Masaüstü"), true)
	// 4) Hicbiri yok: API'nin yeri (var degil) ya da ev\Desktop.
	k = sahteKaynak("windows", ev, nil, nil, nil, map[string]string{protokol.KokMasaustu: filepath.Join(onedrive, "Desktop")})
	cozBekle(t, k, protokol.KokMasaustu, filepath.Join(onedrive, "Desktop"), false)
	cozBekle(t, k, protokol.KokBelgeler, filepath.Join(ev, "Documents"), false)
	// API var ama klasor diskte yok, ev altindaki varsa o secilir.
	k = sahteKaynak("windows", ev, []string{filepath.Join(ev, "Desktop")}, nil, nil, map[string]string{protokol.KokMasaustu: filepath.Join(onedrive, "Desktop")})
	cozBekle(t, k, protokol.KokMasaustu, filepath.Join(ev, "Desktop"), true)
}

func TestBilinenKlasorLinux(t *testing.T) {
	ev := "/home/deniz"
	userDirs := "# yorum\nXDG_DESKTOP_DIR=\"$HOME/Masaüstü\"\nXDG_DOCUMENTS_DIR=\"$HOME/Belgeler\"\nXDG_DOWNLOAD_DIR=\"/srv/indir\"\nXDG_MUSIC_DIR=\"$HOME/Müzik\"\n"
	dosyalar := map[string]string{path.Join(ev, ".config", "user-dirs.dirs"): userDirs}
	k := sahteKaynak("linux", ev, []string{path.Join(ev, "Masaüstü"), path.Join(ev, "Belgeler"), "/srv/indir", path.Join(ev, "Desktop")}, nil, dosyalar, nil)
	cozBekle(t, k, protokol.KokMasaustu, path.Join(ev, "Masaüstü"), true)
	cozBekle(t, k, protokol.KokBelgeler, path.Join(ev, "Belgeler"), true)
	cozBekle(t, k, protokol.KokIndirilenler, "/srv/indir", true)
	// Ortam degiskeni ve XDG_CONFIG_HOME onceliklidir.
	ortam := map[string]string{"XDG_DOCUMENTS_DIR": "$HOME/Evrak", "XDG_CONFIG_HOME": "/etc/xdg-ozel"}
	dosyalar2 := map[string]string{"/etc/xdg-ozel/user-dirs.dirs": "XDG_DOWNLOAD_DIR=\"$HOME/Inenler\"\n"}
	k = sahteKaynak("linux", ev, []string{path.Join(ev, "Evrak"), path.Join(ev, "Inenler")}, ortam, dosyalar2, nil)
	cozBekle(t, k, protokol.KokBelgeler, path.Join(ev, "Evrak"), true)
	cozBekle(t, k, protokol.KokIndirilenler, path.Join(ev, "Inenler"), true)
	// XDG yok: ~/Desktop, sonra ~/Masaüstü yedegi; hicbiri yoksa ~/Downloads (var degil).
	k = sahteKaynak("linux", ev, []string{path.Join(ev, "Masaüstü")}, nil, nil, nil)
	cozBekle(t, k, protokol.KokMasaustu, path.Join(ev, "Masaüstü"), true)
	cozBekle(t, k, protokol.KokIndirilenler, path.Join(ev, "Downloads"), false)
	// XDG degeri var ama klasor yok: tercih yine XDG degeridir.
	k = sahteKaynak("linux", ev, nil, nil, dosyalar, nil)
	cozBekle(t, k, protokol.KokMasaustu, path.Join(ev, "Masaüstü"), false)
	// Goreli XDG degeri yok sayilir.
	k = sahteKaynak("linux", ev, nil, map[string]string{"XDG_DESKTOP_DIR": "goreli/yol"}, nil, nil)
	cozBekle(t, k, protokol.KokMasaustu, path.Join(ev, "Desktop"), false)
	// Ev klasoru de yoksa hata.
	k = sahteKaynak("linux", "", nil, nil, nil, nil)
	if _, _, err := k.coz(protokol.KokMasaustu); err == nil {
		t.Fatal("ev klasoru yokken hata beklenirdi")
	}
	if _, _, err := k.coz("muzik"); err == nil {
		t.Fatal("bilinmeyen kok hata vermeli")
	}
}

func TestBilinenKlasorGercek(t *testing.T) {
	// Bu makinede cozum hata vermemeli ve mutlak yol donmeli.
	for _, kok := range []string{protokol.KokMasaustu, protokol.KokBelgeler, protokol.KokIndirilenler} {
		yol, _, err := BilinenKlasor(kok)
		if err != nil || !filepath.IsAbs(yol) {
			t.Fatalf("%s: %q %v", kok, yol, err)
		}
	}
	if runtime.GOOS == "windows" {
		// Known Folder API'nin verdigi masaustu diskte olmali.
		yol, var_, _ := BilinenKlasor(protokol.KokMasaustu)
		if !var_ {
			t.Fatalf("masaustu bulunamadi: %s", yol)
		}
	}
}

func TestKokCozAyarliKlasor(t *testing.T) {
	d := t.TempDir()
	i := &Istemci{ayar: Ayar{Klasorler: map[string]string{protokol.KokMasaustu: d, protokol.KokBelgeler: filepath.Join(d, "yok")}}}
	if y, err := i.kokCoz("MASAUSTU"); err != nil || y != d {
		t.Fatalf("ayarli masaustu: %q %v", y, err)
	}
	if _, err := i.kokCoz(protokol.KokBelgeler); err == nil || !strings.Contains(err.Error(), "bulunamadı") {
		t.Fatalf("olmayan ayarli klasor hata vermeli: %v", err)
	}
	if _, err := i.kokCoz(""); err == nil {
		t.Fatal("bos kok hata vermeli")
	}
}
