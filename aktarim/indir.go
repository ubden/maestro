package aktarim

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"errors"
	"fmt"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"strings"
)

// Indir, adresi GET ile indirip w'ye akitir; SHA-256 ozetini (hex) ve bayt
// sayisini dondurur. Toplam boyut bilinmiyorsa Content-Length'ten alinir.
func Indir(ctx context.Context, hc *http.Client, adres string, w io.Writer, ilerleme *Ilerleme) (string, int64, error) {
	if hc == nil {
		hc = http.DefaultClient
	}
	istek, err := http.NewRequestWithContext(ctx, http.MethodGet, adres, nil)
	if err != nil {
		return "", 0, fmt.Errorf("adres geçersiz: %w", AdressizHata(err))
	}
	yanit, err := hc.Do(istek)
	if err != nil {
		return "", 0, AdressizHata(err)
	}
	defer yanit.Body.Close()
	if yanit.StatusCode != http.StatusOK {
		return "", 0, yanitHatasi(yanit)
	}
	if yanit.ContentLength > 0 {
		ilerleme.Toplam(yanit.ContentLength)
	}
	s := &sayanOkuyucu{r: yanit.Body, h: sha256.New(), ilerle: ilerleme}
	tampon := make([]byte, 256<<10)
	n, err := io.CopyBuffer(yazanSarmal{w}, s, tampon)
	if err != nil {
		return "", n, err
	}
	if yanit.ContentLength >= 0 && n != yanit.ContentLength {
		return "", n, fmt.Errorf("eksik indirildi: %d/%d bayt", n, yanit.ContentLength)
	}
	ilerleme.Bitir()
	return hex.EncodeToString(s.h.Sum(nil)), n, nil
}

// yazanSarmal, hedefe yazma hatasini YazmaHatasi'na cevirir; boylece okuma
// (ag) hatasi ile yazma (disk) hatasi ayirt edilir.
type yazanSarmal struct{ w io.Writer }

func (y yazanSarmal) Write(p []byte) (int, error) {
	n, err := y.w.Write(p)
	if err != nil {
		return n, &YazmaHatasi{Err: err}
	}
	return n, nil
}

// DosyayaIndir, adresi klasordeki gecici dosyaya indirir, ozeti dogrular ve
// "ad" adiyla yerine koyar. ustuneYaz false ise ve ad doluysa "ad (2).uzanti"
// secilir. Ozet tutmazsa gecici dosya silinir ve ErrOzetUyusmuyor doner.
// Donen yol son dosyanin yoludur.
func DosyayaIndir(ctx context.Context, hc *http.Client, adres, dizin, ad string, ustuneYaz bool, beklenenOzet string, ilerleme *Ilerleme) (string, int64, string, error) {
	if err := os.MkdirAll(dizin, 0o755); err != nil {
		return "", 0, "", &YazmaHatasi{Err: err}
	}
	on := ad
	if r := []rune(on); len(r) > 40 {
		on = string(r[:40])
	}
	gecici, err := os.CreateTemp(dizin, "."+on+".*.indiriliyor")
	if err != nil {
		return "", 0, "", &YazmaHatasi{Err: err}
	}
	geciciYol := gecici.Name()
	basarisiz := func(err error) (string, int64, string, error) {
		gecici.Close()
		_ = os.Remove(geciciYol)
		return "", 0, "", err
	}
	ozet, n, err := Indir(ctx, hc, adres, gecici, ilerleme)
	if err != nil {
		return basarisiz(err)
	}
	if err := gecici.Sync(); err != nil {
		return basarisiz(&YazmaHatasi{Err: err})
	}
	if err := gecici.Close(); err != nil {
		return basarisiz(&YazmaHatasi{Err: err})
	}
	if beklenenOzet != "" && !strings.EqualFold(strings.TrimSpace(beklenenOzet), ozet) {
		_ = os.Remove(geciciYol)
		return "", n, ozet, ErrOzetUyusmuyor
	}
	_ = os.Chmod(geciciYol, 0o644)
	hedefAd := ad
	if !ustuneYaz {
		hedefAd = BosAdBul(dizin, ad, func(yol string) bool {
			_, err := os.Lstat(yol)
			return err == nil || !errors.Is(err, os.ErrNotExist)
		})
	}
	hedef := filepath.Join(dizin, hedefAd)
	if err := os.Rename(geciciYol, hedef); err != nil {
		_ = os.Remove(geciciYol)
		return "", n, ozet, &YazmaHatasi{Err: err}
	}
	return hedef, n, ozet, nil
}
