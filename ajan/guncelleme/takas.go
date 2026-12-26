package guncelleme

import (
	"fmt"
	"runtime"
	"strconv"
	"strings"
)

// Takas kipleri.
const (
	// TakasWindows: calisan ikili yeniden adlandirilabilir ama uzerine
	// yazilamaz. Takas: ikili -> .eski, .yeni -> ikili.
	TakasWindows = "windows"
	// TakasUnix: calisan ikilinin uzerine atomik adlandirma yapilabilir.
	// Takas: ikili -> .eski sert baglanti, .yeni -> ikili (ikili yolu hic bos kalmaz).
	TakasUnix = "unix"
)

func varsayilanTakasKipi() string {
	if runtime.GOOS == "windows" {
		return TakasWindows
	}
	return TakasUnix
}

// deneFn, gecici Windows kilit/paylasim hatalarinda bir dosya islemini yeniden
// deneyen sarmalayicidir (Guncelleyici.dene; nil ise islem bir kez calisir).
// Atomik yeniden adlandirma, AV taramasi dosyayi kisa sure tuttugunda "Access
// is denied" / sharing violation alabilir; bu gecici hatalar yeniden denenir.
type deneFn func(ne string, fn func() error) error

func (d deneFn) cagir(ne string, fn func() error) error {
	if d == nil {
		return fn()
	}
	return d(ne, fn)
}

// takasYap, yeni ikiliyi calisanin yerine koyar; eskisi yedek olur. Hata
// olursa dosyalar ilk haline dondurulmeye calisilir. Yeniden adlandirmalar
// (ve eski yedegin silinmesi) gecici kilit hatalarinda dene ile tekrarlanir.
func takasYap(fs DosyaSistemi, dene deneFn, kip, ikili, yeni, yedek string) error {
	if err := dene.cagir("eski yedek silinemedi", func() error { return fs.Sil(yedek) }); err != nil {
		return fmt.Errorf("eski yedek silinemedi (%s): %w", yedek, err)
	}
	switch kip {
	case TakasWindows:
		if err := dene.cagir("çalışan ikili yedeğe taşınamadı", func() error { return fs.YenidenAdlandir(ikili, yedek) }); err != nil {
			return fmt.Errorf("çalışan ikili yedeğe taşınamadı: %w", err)
		}
		if err := dene.cagir("yeni ikili yerine konamadı", func() error { return fs.YenidenAdlandir(yeni, ikili) }); err != nil {
			if gerr := fs.YenidenAdlandir(yedek, ikili); gerr != nil {
				return fmt.Errorf("yeni ikili yerine konamadı (%v) ve eski geri konamadı: %w", err, gerr)
			}
			return fmt.Errorf("yeni ikili yerine konamadı: %w", err)
		}
		return nil
	default:
		if err := fs.Bagla(ikili, yedek); err != nil {
			return fmt.Errorf("yedek bağlantısı kurulamadı: %w", err)
		}
		if err := dene.cagir("yeni ikili yerine konamadı", func() error { return fs.YenidenAdlandir(yeni, ikili) }); err != nil {
			_ = fs.Sil(yedek)
			return fmt.Errorf("yeni ikili yerine konamadı: %w", err)
		}
		return nil
	}
}

// geriKoy, yedegi ikilinin yerine koyar. Windows'ta calisan (yeni) ikili
// once <ikili>.bozuk'a tasinir. Yeniden adlandirmalar gecici kilit hatalarinda
// dene ile tekrarlanir.
func geriKoy(fs DosyaSistemi, dene deneFn, kip, ikili, yedek string) error {
	switch kip {
	case TakasWindows:
		bozuk := ikili + ".bozuk"
		if err := dene.cagir("eski .bozuk silinemedi", func() error { return fs.Sil(bozuk) }); err != nil {
			return fmt.Errorf("eski .bozuk silinemedi: %w", err)
		}
		if err := dene.cagir("yeni ikili kenara alınamadı", func() error { return fs.YenidenAdlandir(ikili, bozuk) }); err != nil {
			return fmt.Errorf("yeni ikili kenara alınamadı: %w", err)
		}
		if err := dene.cagir("yedek geri konamadı", func() error { return fs.YenidenAdlandir(yedek, ikili) }); err != nil {
			if gerr := fs.YenidenAdlandir(bozuk, ikili); gerr != nil {
				return fmt.Errorf("yedek geri konamadı (%v) ve yeni ikili de yerine dönemedi: %w", err, gerr)
			}
			return fmt.Errorf("yedek geri konamadı: %w", err)
		}
		return nil
	default:
		if err := dene.cagir("yedek geri konamadı", func() error { return fs.YenidenAdlandir(yedek, ikili) }); err != nil {
			return fmt.Errorf("yedek geri konamadı: %w", err)
		}
		return nil
	}
}

// ayniAcilis, iki acilis kimliginin ayni acilisa ait olup olmadigini soyler.
// Sayisal kimlikler (Windows: acilis ani, Unix saniye) iki dakika
// toleransla, digerleri (Linux boot_id) birebir karsilastirilir.
func ayniAcilis(a, b string) bool {
	if a == "" || b == "" {
		return false
	}
	x, e1 := strconv.ParseInt(a, 10, 64)
	y, e2 := strconv.ParseInt(b, 10, 64)
	if e1 == nil && e2 == nil {
		d := x - y
		if d < 0 {
			d = -d
		}
		return d <= 120
	}
	return strings.EqualFold(a, b)
}
