package istemci

import (
	"bytes"
	"context"
	"errors"
	"log"
	"net/http"
	"net/http/httptest"
	"net/url"
	"os"
	"path/filepath"
	"strings"
	"sync/atomic"
	"testing"
	"time"

	"github.com/ubden/maestro/protokol"
)

// Kod ve belirtec uzak merkeze duz http ile gitmez: istek hic yola cikmaz.
func TestKaydolUzakHttpReddeder(t *testing.T) {
	var istek atomic.Int32
	hc := &http.Client{Transport: tasiyiciIslevi(func(*http.Request) (*http.Response, error) {
		istek.Add(1)
		return nil, errors.New("sinama: ag yok")
	})}
	for _, adres := range []string{
		"http://maestro.ornek.com/pwa/ajan",
		"http://192.0.2.10:8085",
		"https://kullanici:parola@maestro.ornek.com",
		"https://maestro.ornek.com/?a=1",
	} {
		_, err := Kaydol(context.Background(), adres, "KOD12345", "PC", t.TempDir(), hc)
		if err == nil || strings.Contains(err.Error(), "ulaşılamadı") {
			t.Errorf("%s adres denetiminde durmalıydı: %v", adres, err)
		}
		if err != nil && strings.Contains(err.Error(), "parola") {
			t.Errorf("hata metni adresteki parolayı yazdı: %v", err)
		}
	}
	if n := istek.Load(); n != 0 {
		t.Fatalf("reddedilen adrese %d istek gitti", n)
	}
}

type tasiyiciIslevi func(*http.Request) (*http.Response, error)

func (f tasiyiciIslevi) RoundTrip(r *http.Request) (*http.Response, error) { return f(r) }

// yonlendirenMerkez, her istegi ikinci sunucuya 307 ile yonlendirir; sayac
// ikinci sunucuya ulasan istekleri sayar.
func yonlendirenMerkez(t *testing.T) (string, *atomic.Int32) {
	t.Helper()
	var sayac atomic.Int32
	ikinci := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		sayac.Add(1)
		w.WriteHeader(http.StatusTeapot)
	}))
	t.Cleanup(ikinci.Close)
	ilk := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		http.Redirect(w, r, ikinci.URL+r.URL.Path, http.StatusTemporaryRedirect)
	}))
	t.Cleanup(ilk.Close)
	return ilk.URL, &sayac
}

func TestKayitYonlendirmesiIzlenmez(t *testing.T) {
	adres, sayac := yonlendirenMerkez(t)
	_, err := Kaydol(context.Background(), adres, "KOD12345", "PC", t.TempDir(), nil)
	if err == nil || !strings.Contains(err.Error(), "son adresi yazın") {
		t.Errorf("hata son adresi istemeli: %v", err)
	}
	if n := sayac.Load(); n != 0 {
		t.Fatalf("eşleştirme kodu başka konağa gitti (%d istek)", n)
	}
}

func TestBaglantiYonlendirmesiIzlenmez(t *testing.T) {
	for ad, hc := range map[string]*http.Client{"varsayilan": nil, "verilen": {Timeout: 5 * time.Second}} {
		t.Run(ad, func(t *testing.T) {
			adres, sayac := yonlendirenMerkez(t)
			i := Yeni(Ayar{VeriDizini: t.TempDir(), HTTP: hc, Gunluk: log.New(&bytes.Buffer{}, "", 0)})
			_, err := i.oturum(context.Background(), &Kimlik{Merkez: adres, AjanID: "aj_1", Belirtec: "belirtec"})
			if err == nil {
				t.Error("yönlendiren merkeze bağlanılmamalı")
			}
			if n := sayac.Load(); n != 0 {
				t.Fatalf("belirteç başka konağa gitti (%d istek)", n)
			}
			if hc != nil && hc.CheckRedirect != nil {
				t.Error("verilen istemci değiştirilmemeli")
			}
		})
	}
}

// Ayni konakta https -> http inisinde Go Authorization basligini silmez;
// denetim istegi durdurur.
func TestBaglantiHttpyeInmez(t *testing.T) {
	var duz atomic.Int32
	hc := &http.Client{Transport: tasiyiciIslevi(func(r *http.Request) (*http.Response, error) {
		if r.URL.Scheme == "http" {
			duz.Add(1)
			return nil, errors.New("sinama: duz http")
		}
		hedef := url.URL{Scheme: "http", Host: r.URL.Host, Path: r.URL.Path}
		return &http.Response{
			StatusCode: http.StatusTemporaryRedirect, Header: http.Header{"Location": {hedef.String()}},
			Body: http.NoBody, Request: r,
		}, nil
	})}
	i := Yeni(Ayar{VeriDizini: t.TempDir(), HTTP: hc, Gunluk: log.New(&bytes.Buffer{}, "", 0)})
	if _, err := i.oturum(context.Background(), &Kimlik{Merkez: "https://maestro.ornek.com/pwa/ajan", AjanID: "aj_1", Belirtec: "belirtec"}); err == nil {
		t.Error("http'ye inen merkeze bağlanılmamalı")
	}
	if n := duz.Load(); n != 0 {
		t.Fatalf("belirteç düz http ile gitti (%d istek)", n)
	}
}

func TestKimlikOkuHttpsyeYukseltir(t *testing.T) {
	for eski, yeni := range map[string]string{
		"http://maestro.ornek.com/pwa/ajan":    "https://maestro.ornek.com/pwa/ajan",
		"http://maestro.ornek.com:80/pwa/ajan": "https://maestro.ornek.com/pwa/ajan",
		"http://[2001:db8::1]:80/pwa/ajan":     "https://[2001:db8::1]/pwa/ajan",
		// Portlu adres yukseltilmez: orada TLS oldugu bilinmiyor.
		"http://maestro.ornek.com:8085/pwa/ajan": "http://maestro.ornek.com:8085/pwa/ajan",
		"http://127.0.0.1/pwa/ajan":              "http://127.0.0.1/pwa/ajan",
		"http://localhost:80/pwa/ajan":           "http://localhost:80/pwa/ajan",
		"https://maestro.ornek.com/pwa/ajan":     "https://maestro.ornek.com/pwa/ajan",
	} {
		dizin := t.TempDir()
		if err := KimlikYaz(dizin, &Kimlik{Merkez: eski, AjanID: "aj_1", Belirtec: "belirtec", Ad: "PC"}); err != nil {
			t.Fatal(err)
		}
		once, _ := os.ReadFile(filepath.Join(dizin, KimlikDosyasi))
		k, err := KimlikOku(dizin)
		if err != nil {
			t.Fatal(err)
		}
		if k.Merkez != yeni {
			t.Errorf("%s -> %s, beklenen %s", eski, k.Merkez, yeni)
		}
		if sonra, _ := os.ReadFile(filepath.Join(dizin, KimlikDosyasi)); !bytes.Equal(once, sonra) {
			t.Errorf("%s: okuma dosyayı değiştirdi", eski)
		}
	}
}

// Yukseltme gunluge bir kez yazilir.
func TestYukseltmeGunlugeBirKezYazilir(t *testing.T) {
	dizin := t.TempDir()
	if err := KimlikYaz(dizin, &Kimlik{Merkez: "http://maestro.ornek.com/pwa/ajan", AjanID: "aj_1", Belirtec: "belirtec", Durum: protokol.DurumEtkin}); err != nil {
		t.Fatal(err)
	}
	var gunluk bytes.Buffer
	i := Yeni(Ayar{VeriDizini: dizin, Gunluk: log.New(&gunluk, "", 0), HTTP: &http.Client{Transport: tasiyiciIslevi(func(*http.Request) (*http.Response, error) {
		return nil, errors.New("sinama: ag yok")
	})}})
	ctx, iptal := context.WithTimeout(context.Background(), 1500*time.Millisecond)
	defer iptal()
	_ = i.Calistir(ctx)
	if n := strings.Count(gunluk.String(), "https'e yükseltildi"); n != 1 {
		t.Fatalf("yükseltme günlüğe %d kez yazıldı:\n%s", n, gunluk.String())
	}
	if i.MerkezAdresi() != "https://maestro.ornek.com/pwa/ajan" {
		t.Fatalf("güncelleyici ve masa yükseltilmiş adresi almalı: %s", i.MerkezAdresi())
	}
}
