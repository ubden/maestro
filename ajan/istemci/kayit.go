package istemci

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"time"

	"github.com/ubden/maestro/protokol"
)

// ErrKodGecersiz, merkez eslestirme kodunu reddettiginde doner.
var ErrKodGecersiz = errors.New("eşleştirme kodu geçersiz, süresi dolmuş ya da kullanılmış")

// merkezIstemcisi, merkeze kod ya da belirtec tasiyan isteklerin istemcisidir:
// verilenin kopyasi (Transport ve Timeout korunur), yonlendirmeyi
// protokol.YonlendirmeDenetimi sinirlar.
func merkezIstemcisi(hc *http.Client) *http.Client {
	var k http.Client
	if hc != nil {
		k = *hc
	}
	k.CheckRedirect = protokol.YonlendirmeDenetimi
	return &k
}

// Kaydol, eslestirme koduyla merkeze kaydolur ve kimligi veri klasorune yazar.
// merkez, merkezin taban adresidir (ornegin https://maestro.ornek.com/pwa/ajan).
func Kaydol(ctx context.Context, merkez, kod, ad, veriDizini string, hc *http.Client) (*Kimlik, error) {
	u, err := protokol.MerkezAdresi(merkez)
	if err != nil {
		return nil, err
	}
	if hc == nil {
		hc = &http.Client{Timeout: 30 * time.Second}
	}
	govde, err := json.Marshal(protokol.KayitIstegi{Kod: kod, Ad: ad, Bilgi: BilgiTopla()})
	if err != nil {
		return nil, err
	}
	istek, err := http.NewRequestWithContext(ctx, http.MethodPost, u.String()+"/kayit", bytes.NewReader(govde))
	if err != nil {
		return nil, err
	}
	istek.Header.Set("Content-Type", "application/json")
	yanit, err := merkezIstemcisi(hc).Do(istek)
	if err != nil {
		return nil, fmt.Errorf("merkeze ulaşılamadı: %w", err)
	}
	defer yanit.Body.Close()
	ham, _ := io.ReadAll(io.LimitReader(yanit.Body, 64<<10))
	if yanit.StatusCode != http.StatusOK {
		var hy protokol.HataYaniti
		_ = json.Unmarshal(ham, &hy)
		switch {
		case hy.Hata == protokol.HataKodGecersiz:
			return nil, ErrKodGecersiz
		case yanit.StatusCode == http.StatusTooManyRequests:
			return nil, errors.New("çok fazla kayıt denemesi; bir dakika sonra yeniden deneyin")
		case hy.Hata != "":
			return nil, fmt.Errorf("merkez kaydı reddetti: %s (HTTP %d)", hy.Hata, yanit.StatusCode)
		}
		return nil, fmt.Errorf("merkez beklenmeyen yanıt verdi (HTTP %d); adres doğru mu?", yanit.StatusCode)
	}
	var ky protokol.KayitYaniti
	if err := json.Unmarshal(ham, &ky); err != nil || ky.AjanID == "" || ky.Belirtec == "" {
		return nil, errors.New("merkezin kayıt yanıtı anlaşılamadı; adres doğru mu?")
	}
	k := &Kimlik{Merkez: u.String(), AjanID: ky.AjanID, Belirtec: ky.Belirtec, Ad: ky.Ad, Durum: protokol.DurumEtkin}
	if err := KimlikYaz(veriDizini, k); err != nil {
		return nil, err
	}
	return k, nil
}
