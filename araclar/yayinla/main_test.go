package main

import (
	"bytes"
	"context"
	"crypto/ed25519"
	"io"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/ubden/maestro/sunucu/s3"
	"github.com/ubden/maestro/sunucu/s3/sahte"
	"github.com/ubden/maestro/surum"
	"github.com/ubden/maestro/surum/bildirim"
)

var kimlik = s3.Kimlik{Erisim: "SINAMA", Gizli: "sinama-gizli"}

func hazirla(t *testing.T, ozel ed25519.PrivateKey, s string, sira int64) string {
	t.Helper()
	dizin := t.TempDir()
	for _, p := range [][2]string{{"windows", "amd64"}, {"linux", "arm64"}} {
		if err := os.WriteFile(filepath.Join(dizin, bildirim.IkiliAdi(s, p[0], p[1])), []byte("ikili "+p[0]+s), 0o644); err != nil {
			t.Fatal(err)
		}
	}
	os.WriteFile(filepath.Join(dizin, "maestro-merkez-"+s+"-linux-arm64"), []byte("merkez"), 0o644)
	b, err := bildirim.Uret(dizin, s, sira, time.Now().Add(time.Hour), "sinama", []string{"maestro-merkez-" + s + "-linux-arm64"})
	if err != nil {
		t.Fatal(err)
	}
	ham, _ := bildirim.Kodla(b)
	imza, err := bildirim.Imzala(ozel, ham)
	if err != nil {
		t.Fatal(err)
	}
	os.WriteFile(filepath.Join(dizin, bildirim.DosyaAdi), ham, 0o644)
	os.WriteFile(filepath.Join(dizin, bildirim.ImzaDosyaAdi), imza, 0o644)
	return dizin
}

func TestYayinla(t *testing.T) {
	f := sahte.Yeni("kova", "bolge-1", kimlik)
	sunucu := httptest.NewServer(f)
	t.Cleanup(sunucu.Close)
	ist, err := s3.Yeni(s3.Ayar{Adres: sunucu.URL, Bolge: "bolge-1", Kova: "kova", Kimlik: kimlik})
	if err != nil {
		t.Fatal(err)
	}
	acik, ozel, _ := bildirim.AnahtarUret()
	anahtarlar := []surum.Anahtar{{Ad: "birincil", Acik: acik, Kimlik: surum.AnahtarKimligi(acik)}}
	var cikti bytes.Buffer
	ctx := context.Background()

	d1 := hazirla(t, ozel, "0.4.0", 100)
	// Deneme hicbir sey yuklemez.
	if err := yayinla(ctx, ist, ayar{dizin: d1, surum: "0.4.0", onek: "surumler", deneme: true, anahtarlar: anahtarlar, cikis: &cikti}); err != nil {
		t.Fatal(err)
	}
	if len(f.Anahtarlar()) != 0 {
		t.Fatalf("deneme yukledi: %v", f.Anahtarlar())
	}
	if err := yayinla(ctx, ist, ayar{dizin: d1, surum: "0.4.0", onek: "surumler/", anahtarlar: anahtarlar, cikis: &cikti}); err != nil {
		t.Fatal(err)
	}
	beklenen := []string{
		"surumler/0.4.0/bildirim.json", "surumler/0.4.0/bildirim.json.imza",
		"surumler/0.4.0/maestro-ajan-istemci-0.4.0-linux-arm64", "surumler/0.4.0/maestro-ajan-istemci-0.4.0-windows-amd64.exe",
		"surumler/0.4.0/maestro-merkez-0.4.0-linux-arm64",
		"surumler/guncel/bildirim.json", "surumler/guncel/bildirim.json.imza",
	}
	if got := strings.Join(f.Anahtarlar(), "\n"); got != strings.Join(beklenen, "\n") {
		t.Fatalf("anahtarlar:\n%s", got)
	}
	g, _ := f.Nesne("surumler/guncel/bildirim.json")
	yerel, _ := os.ReadFile(filepath.Join(d1, bildirim.DosyaAdi))
	if !bytes.Equal(g, yerel) {
		t.Fatal("guncel bildirim bayti baytina ayni olmali")
	}

	// Ayni ya da eski sira reddedilir (geri alma), --zorla ile yuklenir.
	d0 := hazirla(t, ozel, "0.3.9", 99)
	if err := yayinla(ctx, ist, ayar{dizin: d0, onek: "surumler/", anahtarlar: anahtarlar, cikis: &cikti}); err == nil || !strings.Contains(err.Error(), "büyük değil") {
		t.Fatalf("eski sira reddedilmeli: %v", err)
	}
	if err := yayinla(ctx, ist, ayar{dizin: d0, onek: "surumler/", zorla: true, anahtarlar: anahtarlar, cikis: &cikti}); err != nil {
		t.Fatalf("zorla: %v", err)
	}

	// Beklenen surum tutmazsa, imza tanınmazsa ya da dosya degistiyse yuklenmez.
	d2 := hazirla(t, ozel, "0.5.0", 200)
	if err := yayinla(ctx, ist, ayar{dizin: d2, surum: "0.5.1", onek: "surumler/", anahtarlar: anahtarlar, cikis: &cikti}); err == nil {
		t.Fatal("surum farki reddedilmeli")
	}
	if err := yayinla(ctx, ist, ayar{dizin: d2, onek: "surumler/", anahtarlar: nil, cikis: &cikti}); err == nil {
		t.Fatal("taninmayan anahtar reddedilmeli")
	}
	os.WriteFile(filepath.Join(d2, bildirim.IkiliAdi("0.5.0", "linux", "arm64")), []byte("degisti"), 0o644)
	if err := yayinla(ctx, ist, ayar{dizin: d2, onek: "surumler/", anahtarlar: anahtarlar, cikis: &cikti}); err == nil || !strings.Contains(err.Error(), "tutmuyor") {
		t.Fatalf("degismis dosya reddedilmeli: %v", err)
	}
	if _, ok := f.Nesne("surumler/0.5.0/bildirim.json"); ok {
		t.Fatal("reddedilen surumden hicbir sey yuklenmemeli")
	}
}

// Adres ve kova gomulu degildir; verilmezse arac neyin eksik oldugunu soyler.
func TestCalisAyarsiz(t *testing.T) {
	for _, ad := range []string{"S3_ENDPOINT", "MAESTRO_S3_ENDPOINT", "S3_REGION", "MAESTRO_S3_REGION", "S3_BUCKET", "MAESTRO_S3_BUCKET"} {
		t.Setenv(ad, "")
	}
	t.Setenv("S3_ACCESS_KEY", "SINAMA")
	t.Setenv("S3_SECRET_KEY", "sinama-gizli")
	var hata bytes.Buffer
	if kod := calis([]string{"--dizin", t.TempDir()}, io.Discard, &hata); kod != 64 {
		t.Fatalf("cikis %d", kod)
	}
	for _, p := range []string{"S3_ENDPOINT", "S3_BUCKET"} {
		if !strings.Contains(hata.String(), p) {
			t.Errorf("iletide %s yok: %s", p, hata.String())
		}
	}
}
