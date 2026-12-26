package istemci

import (
	"bufio"
	"bytes"
	"errors"
	"fmt"
	"os"
	"path"
	"path/filepath"
	"runtime"
	"strings"

	"github.com/ubden/maestro/protokol"
)

// klasorKaynagi, bilinen klasor (masaustu, belgeler, indirilenler) cozumunun
// dis bagimliliklaridir; sinamada sahteleri verilir.
type klasorKaynagi struct {
	goos string
	// bilinen, Windows Known Folder API'sidir (Masaustu ve Belgeler cogu zaman
	// OneDrive'a yonlendirilmistir; dogru yeri yalniz bu API bilir).
	bilinen  func(kok string) (string, error)
	ortam    func(string) string
	ev       func() (string, error)
	oku      func(string) ([]byte, error)
	klasorMu func(string) bool
}

func varsayilanKlasorKaynagi() klasorKaynagi {
	return klasorKaynagi{
		goos:    runtime.GOOS,
		bilinen: bilinenKlasorAPI,
		ortam:   os.Getenv,
		ev:      os.UserHomeDir,
		oku:     os.ReadFile,
		klasorMu: func(yol string) bool {
			b, err := os.Stat(yol)
			return err == nil && b.IsDir()
		},
	}
}

// yedekAdlar, API ya da XDG ayari yoksa ev klasoru altinda denenen adlardir.
var yedekAdlar = map[string][]string{
	protokol.KokMasaustu:     {"Desktop", "Masaüstü"},
	protokol.KokBelgeler:     {"Documents", "Belgeler"},
	protokol.KokIndirilenler: {"Downloads", "İndirilenler"},
}

// xdgAnahtarlari, user-dirs.dirs dosyasindaki anahtarlardir.
var xdgAnahtarlari = map[string]string{
	protokol.KokMasaustu:     "XDG_DESKTOP_DIR",
	protokol.KokBelgeler:     "XDG_DOCUMENTS_DIR",
	protokol.KokIndirilenler: "XDG_DOWNLOAD_DIR",
}

// coz, bilinen kokun klasorunu bulur. var_ false ise klasor diskte yoktur;
// donen yol olmasi gereken yerdir (indirme oraya klasoru olusturarak yazar).
func (k klasorKaynagi) coz(kok string) (yol string, var_ bool, err error) {
	adlar, bilinen := yedekAdlar[kok]
	if !bilinen {
		return "", false, fmt.Errorf("bilinmeyen klasör: %s", kok)
	}
	ev, evHata := k.ev()
	var adaylar []string
	tercih := ""
	// Unix'te yollar "/" ayiraclidir; path paketi kullanilir (Linux'ta
	// filepath ile aynidir, Windows'ta yapilan sinamada da dogru calisir).
	birlestir := path.Join
	if k.goos == "windows" {
		birlestir = filepath.Join
	}
	if k.goos == "windows" {
		if k.bilinen != nil {
			if y, err := k.bilinen(kok); err == nil && y != "" {
				adaylar = append(adaylar, y)
				tercih = y
			}
		}
		tabanlar := []string{}
		if evHata == nil {
			tabanlar = append(tabanlar, ev)
		}
		for _, d := range []string{"OneDrive", "OneDriveConsumer", "OneDriveCommercial"} {
			if v := k.ortam(d); v != "" {
				tabanlar = append(tabanlar, v)
			}
		}
		for _, t := range tabanlar {
			for _, ad := range adlar {
				adaylar = append(adaylar, filepath.Join(t, ad))
			}
		}
	} else {
		xdg := k.xdgKlasoru(kok, ev, evHata == nil)
		if xdg != "" {
			adaylar = append(adaylar, xdg)
			tercih = xdg
		}
		if evHata == nil {
			for _, ad := range adlar {
				adaylar = append(adaylar, path.Join(ev, ad))
			}
		}
	}
	for _, a := range adaylar {
		if k.klasorMu(a) {
			return a, true, nil
		}
	}
	if tercih == "" {
		if evHata != nil {
			return "", false, fmt.Errorf("kullanıcı klasörü bulunamadı: %v", evHata)
		}
		tercih = birlestir(ev, adlar[0])
	}
	return tercih, false, nil
}

// xdgKlasoru, once ortam degiskenine, sonra user-dirs.dirs dosyasina bakar.
func (k klasorKaynagi) xdgKlasoru(kok, ev string, evVar bool) string {
	anahtar := xdgAnahtarlari[kok]
	genislet := func(v string) string {
		v = strings.TrimSpace(v)
		if evVar {
			if v == "$HOME" {
				v = ev
			} else if kalan, ok := strings.CutPrefix(v, "$HOME/"); ok {
				v = path.Join(ev, kalan)
			}
		}
		if !strings.HasPrefix(v, "/") {
			return ""
		}
		return path.Clean(v)
	}
	if v := k.ortam(anahtar); v != "" {
		if y := genislet(v); y != "" {
			return y
		}
	}
	ayar := k.ortam("XDG_CONFIG_HOME")
	if !strings.HasPrefix(ayar, "/") {
		if !evVar {
			return ""
		}
		ayar = path.Join(ev, ".config")
	}
	ham, err := k.oku(path.Join(ayar, "user-dirs.dirs"))
	if err != nil {
		return ""
	}
	tarayici := bufio.NewScanner(bytes.NewReader(ham))
	for tarayici.Scan() {
		satir := strings.TrimSpace(tarayici.Text())
		if satir == "" || strings.HasPrefix(satir, "#") {
			continue
		}
		a, v, ok := strings.Cut(satir, "=")
		if !ok || strings.TrimSpace(a) != anahtar {
			continue
		}
		v = strings.Trim(strings.TrimSpace(v), `"`)
		return genislet(v)
	}
	return ""
}

// bilinenKlasor, Ayar.Klasorler ile verilmisse onu, degilse isletim
// sisteminin bilinen klasorunu dondurur.
func (i *Istemci) bilinenKlasor(kok string) (string, bool, error) {
	if y, ok := i.ayar.Klasorler[kok]; ok {
		b, err := os.Stat(y)
		return y, err == nil && b.IsDir(), nil
	}
	kaynak := varsayilanKlasorKaynagi()
	if k := i.ayar.SurecKullanicisi; k != nil && k.Ev != "" {
		// Linux servisi root calisir; klasorler SurecKullanicisi'nin evinden
		// ve onun user-dirs.dirs dosyasindan cozulur (servisin XDG_* ortami
		// root'a aittir, kullanilmaz).
		ev := k.Ev
		kaynak.ev = func() (string, error) { return ev, nil }
		kaynak.ortam = func(ad string) string {
			if strings.HasPrefix(ad, "XDG_") {
				return ""
			}
			return os.Getenv(ad)
		}
	}
	return kaynak.coz(kok)
}

// BilinenKlasor, masaustu, belgeler ya da indirilenler klasorunu cozer (tani
// ve komut satiri icin). Ikinci deger klasorun diskte olup olmadigidir.
func BilinenKlasor(kok string) (string, bool, error) {
	return varsayilanKlasorKaynagi().coz(kok)
}

var errKokYok = errors.New("kök verilmedi (masaustu, belgeler, indirilenler ya da mutlak yol)")

// kokCoz, dosya_bul'un kokunu cozer: bilinen ad ya da mutlak yol. Bilinen
// klasor diskte yoksa hata verir.
func (i *Istemci) kokCoz(kok string) (string, error) {
	kok = strings.TrimSpace(kok)
	if kok == "" {
		return "", errKokYok
	}
	if ad := strings.ToLower(kok); protokol.BilinenKok(ad) {
		yol, var_, err := i.bilinenKlasor(ad)
		if err != nil {
			return "", err
		}
		if !var_ {
			return "", fmt.Errorf("%s klasörü bu kullanıcıda bulunamadı (%s)", ad, yol)
		}
		return yol, nil
	}
	if !filepath.IsAbs(kok) {
		return "", fmt.Errorf("kök mutlak yol olmalı: %s", kok)
	}
	return filepath.Clean(kok), nil
}
