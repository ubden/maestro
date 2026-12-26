package aktarim

import (
	"context"
	"crypto/sha256"
	"encoding"
	"encoding/hex"
	"errors"
	"fmt"
	"hash"
	"io"
	"net/http"
	"strings"
	"time"

	"github.com/ubden/maestro/protokol"
)

// Aktarim hatalari.
var (
	// ErrSureDoldu, hazir imzali adres reddedildiginde (HTTP 403) doner;
	// adresin suresi dolmus olabilir, yenisiyle yeniden denenir.
	ErrSureDoldu = errors.New("hazır imzalı adres reddedildi (süresi dolmuş olabilir)")
	// ErrNesneYok, nesne bulunamadiginda (HTTP 404) doner.
	ErrNesneYok = errors.New("nesne bulunamadı")
	// ErrOzetUyusmuyor, indirilen verinin SHA-256 ozeti beklenenle tutmadiginda doner.
	ErrOzetUyusmuyor = errors.New("SHA-256 özeti uyuşmuyor")
)

// HTTPHatasi, sunucunun basarisiz yanitidir.
type HTTPHatasi struct {
	Durum int
	Ozet  string // yanit govdesinin kisa ozeti (S3 hata kodu ya da ilk satir)
	Neden error  // ErrSureDoldu, ErrNesneYok ya da nil
}

func (h *HTTPHatasi) Error() string {
	if h.Ozet != "" {
		return fmt.Sprintf("HTTP %d: %s", h.Durum, h.Ozet)
	}
	return fmt.Sprintf("HTTP %d", h.Durum)
}

func (h *HTTPHatasi) Unwrap() error { return h.Neden }

// YazmaHatasi, hedef dosya ya da klasor yazilamadiginda doner.
type YazmaHatasi struct{ Err error }

func (y *YazmaHatasi) Error() string { return "yazılamadı: " + y.Err.Error() }
func (y *YazmaHatasi) Unwrap() error { return y.Err }

// enCokDeneme, ag hatasinda ayni parcanin en cok kac kez yollanacagidir.
const enCokDeneme = 3

// beklemeTabani, yeniden denemeler arasindaki bekleme birimidir (sinamada kisaltilir).
var beklemeTabani = time.Second

// yanitHatasi, basarisiz yanittan hata uretir. Govde en cok 4 KiB okunur.
func yanitHatasi(y *http.Response) error {
	ham, _ := io.ReadAll(io.LimitReader(y.Body, 4<<10))
	h := &HTTPHatasi{Durum: y.StatusCode, Ozet: govdeOzeti(ham)}
	switch y.StatusCode {
	case http.StatusForbidden:
		h.Neden = ErrSureDoldu
	case http.StatusNotFound:
		h.Neden = ErrNesneYok
	}
	return h
}

// govdeOzeti, S3 XML hatasindan "Kod: ileti" ceker; degilse ilk satiri verir.
func govdeOzeti(ham []byte) string {
	s := string(ham)
	al := func(etiket string) string {
		bas := strings.Index(s, "<"+etiket+">")
		son := strings.Index(s, "</"+etiket+">")
		if bas < 0 || son <= bas {
			return ""
		}
		return strings.TrimSpace(s[bas+len(etiket)+2 : son])
	}
	if kod := al("Code"); kod != "" {
		if ileti := al("Message"); ileti != "" {
			return kod + ": " + ileti
		}
		return kod
	}
	s = strings.TrimSpace(s)
	if i := strings.IndexAny(s, "\r\n"); i >= 0 {
		s = s[:i]
	}
	if len(s) > 200 {
		s = s[:200]
	}
	return s
}

// tekrarlanabilir, hatanin ayni istegi yeniden denemeye deger olup olmadigini soyler.
func tekrarlanabilir(ctx context.Context, err error) bool {
	if ctx.Err() != nil {
		return false
	}
	var h *HTTPHatasi
	if errors.As(err, &h) {
		return h.Durum >= 500 || h.Durum == http.StatusTooManyRequests || h.Durum == http.StatusRequestTimeout
	}
	var y *YazmaHatasi
	return !errors.As(err, &y)
}

// bekle, yeniden denemeden once bekler; baglam iptal edilirse erken doner.
func bekle(ctx context.Context, deneme int) error {
	t := time.NewTimer(time.Duration(deneme) * beklemeTabani)
	defer t.Stop()
	select {
	case <-ctx.Done():
		return ctx.Err()
	case <-t.C:
		return nil
	}
}

// sayanOkuyucu, okunan veriyi ozete katar ve ilerlemeyi bildirir.
type sayanOkuyucu struct {
	r      io.Reader
	h      hash.Hash
	taban  int64 // ilerlemede bu parcadan onceki bayt sayisi
	n      int64
	ilerle *Ilerleme
}

func (s *sayanOkuyucu) Read(p []byte) (int, error) {
	n, err := s.r.Read(p)
	if n > 0 {
		s.h.Write(p[:n])
		s.n += int64(n)
		s.ilerle.Ayarla(s.taban + s.n)
	}
	return n, err
}

// parcaGonder, govdeyi PUT ile yollar ve ETag'i dondurur.
func parcaGonder(ctx context.Context, hc *http.Client, adres string, basliklar map[string]string, govde io.Reader, boyut int64) (string, error) {
	var okuyucu io.Reader = govde
	if boyut == 0 {
		okuyucu = http.NoBody
	}
	istek, err := http.NewRequestWithContext(ctx, http.MethodPut, adres, okuyucu)
	if err != nil {
		return "", fmt.Errorf("adres geçersiz: %w", AdressizHata(err))
	}
	istek.ContentLength = boyut
	for k, v := range basliklar {
		istek.Header.Set(k, v)
	}
	yanit, err := hc.Do(istek)
	if err != nil {
		return "", AdressizHata(err)
	}
	defer yanit.Body.Close()
	if yanit.StatusCode < 200 || yanit.StatusCode > 299 {
		return "", yanitHatasi(yanit)
	}
	_, _ = io.Copy(io.Discard, io.LimitReader(yanit.Body, 64<<10))
	return yanit.Header.Get("ETag"), nil
}

// TekYukle, kaynagi tek hazir imzali PUT ile yukler ve SHA-256 ozetini (hex)
// dondurur. Ag hatasinda en cok 3 kez dener; her denemede ozet bastan hesaplanir.
func TekYukle(ctx context.Context, hc *http.Client, adres string, basliklar map[string]string, kaynak io.ReaderAt, boyut int64, ilerleme *Ilerleme) (string, error) {
	if hc == nil {
		hc = http.DefaultClient
	}
	for deneme := 1; ; deneme++ {
		s := &sayanOkuyucu{r: io.NewSectionReader(kaynak, 0, boyut), h: sha256.New(), ilerle: ilerleme}
		_, err := parcaGonder(ctx, hc, adres, basliklar, s, boyut)
		if err == nil {
			if s.n != boyut {
				return "", fmt.Errorf("dosyanın yalnız %d/%d baytı okunabildi", s.n, boyut)
			}
			ilerleme.Bitir()
			return hex.EncodeToString(s.h.Sum(nil)), nil
		}
		if deneme >= enCokDeneme || !tekrarlanabilir(ctx, err) {
			return "", err
		}
		if err := bekle(ctx, deneme); err != nil {
			return "", err
		}
	}
}

// ParcaSayisi, boyuttaki dosyanin parca sayisidir (bos dosya da tek parcadir).
func ParcaSayisi(boyut, parcaBoyutu int64) int {
	if parcaBoyutu <= 0 {
		return 0
	}
	if boyut <= 0 {
		return 1
	}
	return int((boyut + parcaBoyutu - 1) / parcaBoyutu)
}

// ParcaliYukle, dosyayi parca parca yukler ve butun dosyanin SHA-256 ozetini
// dondurur. adres(no) o parcanin adresini verir; ikinci deger false ise parca
// bu turda yuklenmez (onceki turda yuklenmistir) ama ozet icin yine okunur.
// Bir parca ErrSureDoldu ile reddedilirse o ana dek yuklenen parcalarin
// etiketleriyle birlikte hata doner; cagiran kalanlar icin yeni adres alir.
func ParcaliYukle(ctx context.Context, hc *http.Client, kaynak io.ReaderAt, boyut, parcaBoyutu int64, adres func(no int) (string, bool), ilerleme *Ilerleme) (string, []protokol.ParcaEtiketi, error) {
	if hc == nil {
		hc = http.DefaultClient
	}
	toplam := ParcaSayisi(boyut, parcaBoyutu)
	if toplam == 0 {
		return "", nil, errors.New("parça boyutu geçersiz")
	}
	h := sha256.New()
	var etiketler []protokol.ParcaEtiketi
	for no := 1; no <= toplam; no++ {
		bas := int64(no-1) * parcaBoyutu
		n := min(parcaBoyutu, boyut-bas)
		if n < 0 {
			n = 0
		}
		url, yukle := adres(no)
		if !yukle {
			s := &sayanOkuyucu{r: io.NewSectionReader(kaynak, bas, n), h: h, taban: bas, ilerle: ilerleme}
			if _, err := io.Copy(io.Discard, s); err != nil {
				return "", etiketler, fmt.Errorf("dosya okunamadı: %w", err)
			}
			if s.n != n {
				return "", etiketler, fmt.Errorf("dosyanın %d. parçası eksik okundu", no)
			}
			continue
		}
		durum, err := h.(encoding.BinaryMarshaler).MarshalBinary()
		if err != nil {
			return "", etiketler, err
		}
		for deneme := 1; ; deneme++ {
			s := &sayanOkuyucu{r: io.NewSectionReader(kaynak, bas, n), h: h, taban: bas, ilerle: ilerleme}
			etag, err := parcaGonder(ctx, hc, url, nil, s, n)
			if err == nil && s.n != n {
				err = fmt.Errorf("dosyanın %d. parçası eksik okundu", no)
			}
			if err == nil && etag == "" {
				err = fmt.Errorf("%d. parça için ETag gelmedi", no)
			}
			if err == nil {
				etiketler = append(etiketler, protokol.ParcaEtiketi{No: no, ETag: etag})
				break
			}
			// Ozeti parcanin basindaki duruma geri al.
			if gerr := h.(encoding.BinaryUnmarshaler).UnmarshalBinary(durum); gerr != nil {
				return "", etiketler, gerr
			}
			if deneme >= enCokDeneme || !tekrarlanabilir(ctx, err) {
				return "", etiketler, fmt.Errorf("%d. parça: %w", no, err)
			}
			if err := bekle(ctx, deneme); err != nil {
				return "", etiketler, err
			}
		}
	}
	ilerleme.Bitir()
	return hex.EncodeToString(h.Sum(nil)), etiketler, nil
}
