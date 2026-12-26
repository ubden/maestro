package istemci

import (
	"context"
	"encoding/json"
	"fmt"
	"io/fs"
	"os"
	"path/filepath"
	"strings"
	"time"

	"github.com/ubden/maestro/protokol"
)

const (
	dosyaBulVarsayilan = 50
	dosyaBulEnCok      = 1000
)

// desenUyar, dosya adini desenle karsilastirir (buyuk/kucuk harf duyarsiz).
// Desende joker (* ? [) yoksa adin icinde gecmesi yeter.
func desenUyar(desen, ad string) bool {
	desen, ad = strings.ToLower(desen), strings.ToLower(ad)
	if !strings.ContainsAny(desen, "*?[") {
		return strings.Contains(ad, desen)
	}
	uydu, err := filepath.Match(desen, ad)
	return err == nil && uydu
}

// dosyaBulYurut, varsayilan ayarli ajanla dosya_bul yurutur (sinamalar icin).
func dosyaBulYurut(ctx context.Context, arg json.RawMessage, cikti ciktiYaz) (int, string, any) {
	return (&Istemci{}).dosyaBulYurut(ctx, arg, cikti)
}

// dosyaBulYurut, kok klasorun altinda adi desene uyan dosyalari listeler.
// Bilinen kokler (masaustu, belgeler, indirilenler) dosya_indir ile ayni
// cozumu kullanir (Windows'ta Known Folder API).
func (i *Istemci) dosyaBulYurut(ctx context.Context, arg json.RawMessage, cikti ciktiYaz) (int, string, any) {
	var a protokol.DosyaBulArg
	if err := argCoz(arg, &a); err != nil || strings.TrimSpace(a.Desen) == "" {
		cikti(protokol.AkisErr, "dosya_bul görevi: desen verilmedi ya da argüman bozuk\n")
		return -1, protokol.HataGecersizArg, nil
	}
	if _, err := filepath.Match(strings.ToLower(a.Desen), ""); err != nil {
		cikti(protokol.AkisErr, fmt.Sprintf("dosya_bul görevi: desen geçersiz: %s\n", a.Desen))
		return -1, protokol.HataGecersizArg, nil
	}
	kok, err := i.kokCoz(a.Kok)
	if err != nil {
		cikti(protokol.AkisErr, "dosya_bul görevi: "+err.Error()+"\n")
		return -1, protokol.HataGecersizArg, nil
	}
	if bilgi, err := os.Stat(kok); err != nil || !bilgi.IsDir() {
		cikti(protokol.AkisErr, fmt.Sprintf("dosya_bul görevi: klasör bulunamadı: %s\n", kok))
		return -1, protokol.HataGecersizArg, nil
	}
	enCok := a.EnCok
	if enCok <= 0 {
		enCok = dosyaBulVarsayilan
	}
	if enCok > dosyaBulEnCok {
		enCok = dosyaBulEnCok
	}

	sonuc := protokol.DosyaBulSonuc{Dosyalar: []protokol.Dosya{}}
	_ = filepath.WalkDir(kok, func(yol string, girdi fs.DirEntry, err error) error {
		if ctx.Err() != nil {
			return ctx.Err()
		}
		if err != nil {
			// Okunamayan klasor atlanir; arama surer.
			if girdi != nil && girdi.IsDir() {
				return fs.SkipDir
			}
			return nil
		}
		if girdi.IsDir() || !desenUyar(a.Desen, girdi.Name()) {
			return nil
		}
		bilgi, err := girdi.Info()
		if err != nil || !bilgi.Mode().IsRegular() {
			return nil
		}
		sonuc.Dosyalar = append(sonuc.Dosyalar, protokol.Dosya{
			Yol:     yol,
			Boyut:   bilgi.Size(),
			Degisim: bilgi.ModTime().UTC().Format(time.RFC3339),
		})
		if len(sonuc.Dosyalar) >= enCok {
			return fs.SkipAll
		}
		return nil
	})
	if ctx.Err() != nil {
		return -1, "", nil
	}
	return 0, "", sonuc
}
