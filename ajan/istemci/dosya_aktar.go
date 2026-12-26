package istemci

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"net/http"
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"time"

	"github.com/ubden/maestro/aktarim"
	"github.com/ubden/maestro/protokol"
)

// varsayilanAktarimHTTP, S3 aktarimlarinin istemcisidir: toplam zaman asimi
// yoktur (buyuk dosyalar uzun surer; gorev baglami keser), yanit basligi
// icin 2 dakika beklenir. Vekil ortamdan (HTTPS_PROXY) alinir.
var varsayilanAktarimHTTP = func() *http.Client {
	tr := http.DefaultTransport.(*http.Transport).Clone()
	tr.ResponseHeaderTimeout = 2 * time.Minute
	return &http.Client{Transport: tr}
}()

func (i *Istemci) aktarimIstemcisi() *http.Client {
	if i.ayar.AktarimHTTP != nil {
		return i.ayar.AktarimHTTP
	}
	return varsayilanAktarimHTTP
}

// aktarimHatasi, aktarim hatasini gorev hata koduna cevirir ve err akisina yazar.
func aktarimHatasi(ctx context.Context, err error, cikti ciktiYaz, sonuc any) (int, string, any) {
	if ctx.Err() != nil {
		return -1, "", sonuc
	}
	kod := protokol.HataAktarim
	var yh *aktarim.YazmaHatasi
	switch {
	case errors.Is(err, aktarim.ErrSureDoldu):
		kod = protokol.HataURLSuresiDoldu
	case errors.Is(err, aktarim.ErrNesneYok):
		kod = protokol.HataNesneYok
	case errors.Is(err, aktarim.ErrOzetUyusmuyor):
		kod = protokol.HataOzetUyusmuyor
	case errors.As(err, &yh):
		kod = protokol.HataYazilamadi
	}
	cikti(protokol.AkisErr, "aktarım hatası: "+err.Error()+"\n")
	return -1, kod, sonuc
}

// dosyaYukleYurut, dosyayi diskten akitarak hazir imzali adrese (ya da
// adreslere) yukler, yuklerken SHA-256 ozetini hesaplar. Dosya tek parca
// sinirindan buyukse ve yalniz url verildiyse hic yuklemeden
// "parcali_gerekli" doner; merkez cok parcali adreslerle yeniden ister.
func (i *Istemci) dosyaYukleYurut(ctx context.Context, arg json.RawMessage, cikti ciktiYaz) (int, string, any) {
	var a protokol.DosyaYukleArg
	if err := argCoz(arg, &a); err != nil || strings.TrimSpace(a.Yol) == "" || (a.URL == "" && len(a.Parcalar) == 0) {
		cikti(protokol.AkisErr, "dosya_yukle görevi: yol ve url (ya da parcalar) verilmeli\n")
		return -1, protokol.HataGecersizArg, nil
	}
	f, err := os.Open(a.Yol)
	if err != nil {
		if errors.Is(err, os.ErrNotExist) {
			cikti(protokol.AkisErr, fmt.Sprintf("dosya bulunamadı: %s\n", a.Yol))
			return -1, protokol.HataDosyaYok, nil
		}
		cikti(protokol.AkisErr, fmt.Sprintf("dosya açılamadı: %v\n", err))
		return -1, protokol.HataGecersizArg, nil
	}
	defer f.Close()
	bilgi, err := f.Stat()
	if err != nil || !bilgi.Mode().IsRegular() {
		cikti(protokol.AkisErr, fmt.Sprintf("yalnız düz dosya yüklenebilir (klasör değil): %s\n", a.Yol))
		return -1, protokol.HataGecersizArg, nil
	}
	boyut := bilgi.Size()
	sonuc := protokol.DosyaYukleSonuc{Ad: filepath.Base(a.Yol), Boyut: boyut}
	ilerleme := aktarim.YeniIlerleme("yukleme", boyut, func(s string) { cikti(protokol.AkisErr, s) })
	hc := i.aktarimIstemcisi()

	if len(a.Parcalar) == 0 {
		siniri := a.TekSiniri
		if siniri <= 0 {
			siniri = protokol.TekParcaSiniri
		}
		if boyut > siniri {
			return -1, protokol.HataParcaliGerekli, sonuc
		}
		ozet, err := aktarim.TekYukle(ctx, hc, a.URL, a.Basliklar, f, boyut, ilerleme)
		if err != nil {
			return aktarimHatasi(ctx, err, cikti, sonuc)
		}
		sonuc.Sha256 = ozet
	} else {
		if a.ParcaBoyutu <= 0 {
			cikti(protokol.AkisErr, "dosya_yukle görevi: parca_boyutu verilmeli\n")
			return -1, protokol.HataGecersizArg, nil
		}
		toplam := aktarim.ParcaSayisi(boyut, a.ParcaBoyutu)
		if (a.Boyut > 0 && a.Boyut != boyut) || (a.ToplamParca > 0 && a.ToplamParca != toplam) {
			cikti(protokol.AkisErr, fmt.Sprintf("dosyanın boyutu değişmiş: beklenen %d, şimdi %d bayt\n", a.Boyut, boyut))
			return -1, protokol.HataDosyaDegisti, sonuc
		}
		adresler := map[int]string{}
		for _, p := range a.Parcalar {
			if p.No < 1 || p.No > toplam || p.URL == "" {
				cikti(protokol.AkisErr, fmt.Sprintf("dosya_yukle görevi: geçersiz parça %d (toplam %d)\n", p.No, toplam))
				return -1, protokol.HataGecersizArg, nil
			}
			adresler[p.No] = p.URL
		}
		ozet, etiketler, err := aktarim.ParcaliYukle(ctx, hc, f, boyut, a.ParcaBoyutu, func(no int) (string, bool) {
			u, ok := adresler[no]
			return u, ok
		}, ilerleme)
		sonuc.Etiketler = etiketler
		if err != nil {
			return aktarimHatasi(ctx, err, cikti, sonuc)
		}
		sonuc.Sha256 = ozet
	}
	if b, err := os.Stat(a.Yol); err == nil && b.Size() != boyut {
		sonuc.Sha256 = ""
		cikti(protokol.AkisErr, "dosya yüklenirken değişti; yükleme geçersiz\n")
		return -1, protokol.HataDosyaDegisti, sonuc
	}
	cikti(protokol.AkisOut, fmt.Sprintf("yüklendi: %s (%s)\n", sonuc.Ad, aktarim.BoyutYaz(boyut)))
	return 0, "", sonuc
}

// indirmeHedefi, dosya_indir'in hedef klasorunu ve dosya adini belirler.
func (i *Istemci) indirmeHedefi(yol, ad string) (string, string, error) {
	temizAd := func() (string, error) {
		if strings.TrimSpace(aktarim.YolTabani(ad)) == "" {
			return "", errors.New("hedef bir klasör; dosya adı (ad) verilmeli")
		}
		return aktarim.AdTemizle(aktarim.YolTabani(ad)), nil
	}
	yol = strings.TrimSpace(yol)
	if yol == "" {
		yol = protokol.KokIndirilenler
	}
	if k := strings.ToLower(yol); protokol.BilinenKok(k) {
		dizin, _, err := i.bilinenKlasor(k)
		if err != nil {
			return "", "", err
		}
		a, err := temizAd()
		return dizin, a, err
	}
	if !filepath.IsAbs(yol) {
		return "", "", fmt.Errorf("hedef mutlak yol ya da masaustu, belgeler, indirilenler olmalı: %s", yol)
	}
	ayiracla := strings.HasSuffix(yol, "/") || (runtime.GOOS == "windows" && strings.HasSuffix(yol, `\`))
	if b, err := os.Stat(yol); ayiracla || (err == nil && b.IsDir()) {
		a, err := temizAd()
		return filepath.Clean(yol), a, err
	}
	return filepath.Dir(yol), filepath.Base(yol), nil
}

// dosyaIndirYurut, hazir imzali adresten ayni klasordeki gecici dosyaya
// indirir, ozeti dogrular, yerine koyar ve istenirse ekranda acar.
func (i *Istemci) dosyaIndirYurut(ctx context.Context, arg json.RawMessage, cikti ciktiYaz) (int, string, any) {
	var a protokol.DosyaIndirArg
	if err := argCoz(arg, &a); err != nil || strings.TrimSpace(a.URL) == "" {
		cikti(protokol.AkisErr, "dosya_indir görevi: url verilmeli\n")
		return -1, protokol.HataGecersizArg, nil
	}
	dizin, ad, err := i.indirmeHedefi(a.Yol, a.Ad)
	if err != nil {
		cikti(protokol.AkisErr, "dosya_indir görevi: "+err.Error()+"\n")
		return -1, protokol.HataGecersizArg, nil
	}
	ilerleme := aktarim.YeniIlerleme("indirme", a.Boyut, func(s string) { cikti(protokol.AkisErr, s) })
	yol, n, ozet, err := aktarim.DosyayaIndir(ctx, i.aktarimIstemcisi(), a.URL, dizin, ad, a.UstuneYaz, a.Sha256, ilerleme)
	if err != nil {
		if errors.Is(err, aktarim.ErrOzetUyusmuyor) {
			cikti(protokol.AkisErr, fmt.Sprintf("özet uyuşmuyor: beklenen %s, gelen %s; yarım dosya silindi\n", a.Sha256, ozet))
			return -1, protokol.HataOzetUyusmuyor, nil
		}
		return aktarimHatasi(ctx, err, cikti, nil)
	}
	sonuc := protokol.DosyaIndirSonuc{Yol: yol, Ad: filepath.Base(yol), Boyut: n, Sha256: ozet}
	if err := i.sahipligiVer(yol); err != nil {
		cikti(protokol.AkisErr, "dosyanın sahibi değiştirilemedi: "+err.Error()+"\n")
	}
	cikti(protokol.AkisOut, fmt.Sprintf("indirildi: %s (%s)\n", yol, aktarim.BoyutYaz(n)))
	if a.Ac {
		acici := i.ayar.Acici
		if acici == nil {
			acici = dosyaAc
		}
		if err := acici(yol); err != nil {
			sonuc.Acilamadi = err.Error()
			cikti(protokol.AkisErr, "dosya açılamadı: "+err.Error()+"\n")
		} else {
			sonuc.Acildi = true
		}
	}
	return 0, "", sonuc
}
