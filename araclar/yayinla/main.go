// yayinla, imzali bir surumu S3'e (ozel kova) yukler:
//
//	surumler/<surum>/<ikili>...                ajan ikilileri ve ekler
//	surumler/<surum>/bildirim.json(.imza)      o surumun bildirimi
//	surumler/guncel/bildirim.json(.imza)       merkezin sundugu guncel bildirim (en son)
//
// Yuklemeden once bildirimin imzasini gomulu anahtarlarla dogrular, her
// dosyanin boyutunu ve SHA-256 ozetini denetler ve kovadaki guncel
// bildirimin sirasindan kucuk ya da esit sirali bir bildirimi (geri alma)
// --zorla olmadan yuklemez. Imzalamaz; anahtar tasimaz.
//
// Kimlik yalniz ortamdan: S3_ACCESS_KEY ve S3_SECRET_KEY (yoksa
// AWS_ACCESS_KEY_ID ve AWS_SECRET_ACCESS_KEY). Adres, bolge ve kova bayrakla
// ya da S3_ENDPOINT, S3_REGION, S3_BUCKET ortamindan; adres ve kova zorunludur.
//
//	go run ./araclar/yayinla --dizin dist [--surum 0.4.0] [--onek surumler/] [--deneme] [--zorla] [--gelistirme]
package main

import (
	"context"
	"errors"
	"flag"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"strings"
	"time"

	"github.com/ubden/maestro/sunucu/s3"
	"github.com/ubden/maestro/surum"
	"github.com/ubden/maestro/surum/bildirim"
)

// VarsayilanOnek, surum nesnelerinin kovadaki onekidir (merkezin
// --surum-onek varsayilaniyla ayni).
const VarsayilanOnek = "surumler/"

// GuncelKlasor, merkezin okudugu guncel bildirimin klasorudur.
const GuncelKlasor = "guncel"

func main() {
	os.Exit(calis(os.Args[1:], os.Stdout, os.Stderr))
}

func ortam(adlar ...string) string {
	for _, a := range adlar {
		if v := strings.TrimSpace(os.Getenv(a)); v != "" {
			return v
		}
	}
	return ""
}

func ortamVeya(varsayilan string, adlar ...string) string {
	if v := ortam(adlar...); v != "" {
		return v
	}
	return varsayilan
}

// ayar, yayinin girdileridir.
type ayar struct {
	dizin      string
	surum      string
	onek       string
	deneme     bool
	zorla      bool
	anahtarlar []surum.Anahtar
	cikis      io.Writer
}

func calis(arg []string, cikis, hataCikis io.Writer) int {
	fs := flag.NewFlagSet("yayinla", flag.ContinueOnError)
	fs.SetOutput(hataCikis)
	dizin := fs.String("dizin", "", "bildirim.json, bildirim.json.imza ve ikililerin klasörü")
	s := fs.String("surum", "", "beklenen sürüm (verilirse bildirimle aynı olmalı; v öneki atılır)")
	adres := fs.String("adres", ortam("S3_ENDPOINT", "MAESTRO_S3_ENDPOINT"), "S3 adresi (ortam S3_ENDPOINT)")
	bolge := fs.String("bolge", ortamVeya(s3.VarsayilanBolge, "S3_REGION", "MAESTRO_S3_REGION"), "S3 bölgesi (ortam S3_REGION)")
	kova := fs.String("kova", ortam("S3_BUCKET", "MAESTRO_S3_BUCKET"), "S3 kovası (ortam S3_BUCKET)")
	onek := fs.String("onek", ortamVeya(VarsayilanOnek, "MAESTRO_SURUM_ONEK"), "sürüm nesnelerinin öneki")
	deneme := fs.Bool("deneme", false, "yalnız denetle ve ne yükleneceğini yaz; yükleme yapma")
	zorla := fs.Bool("zorla", false, "kovadaki güncel bildirimden eski ya da aynı sıralı bildirimi de yükle (geri alma; dikkat)")
	gelistirme := fs.Bool("gelistirme", false, "geliştirme anahtarıyla imzalanmış bildirime de izin ver (yalnız sınama kovası)")
	if err := fs.Parse(arg); err != nil {
		if errors.Is(err, flag.ErrHelp) {
			return 0
		}
		return 64
	}
	if *dizin == "" {
		fmt.Fprintln(hataCikis, "yayinla: --dizin zorunlu")
		return 64
	}
	kimlik := s3.Kimlik{Erisim: ortam("S3_ACCESS_KEY", "AWS_ACCESS_KEY_ID"), Gizli: ortam("S3_SECRET_KEY", "AWS_SECRET_ACCESS_KEY")}
	if kimlik.Erisim == "" || kimlik.Gizli == "" {
		fmt.Fprintln(hataCikis, "yayinla: S3 kimliği yok (S3_ACCESS_KEY ve S3_SECRET_KEY)")
		return 64
	}
	ist, err := s3.Yeni(s3.Ayar{Adres: *adres, Bolge: *bolge, Kova: *kova, Kimlik: kimlik})
	if errors.Is(err, s3.ErrAyarYok) {
		fmt.Fprintln(hataCikis, "yayinla: S3 adresi ve kovası zorunlu (--adres, --kova ya da S3_ENDPOINT, S3_BUCKET)")
		return 64
	}
	if err != nil {
		fmt.Fprintf(hataCikis, "yayinla: %v\n", err)
		return 64
	}
	a := ayar{dizin: *dizin, surum: strings.TrimPrefix(*s, "v"), onek: *onek, deneme: *deneme, zorla: *zorla, anahtarlar: surum.UretimAnahtarlari(), cikis: cikis}
	if *gelistirme {
		if g, ok := surum.GelistirmeAnahtari(); ok {
			a.anahtarlar = append(a.anahtarlar, g)
		}
	}
	ctx, iptal := context.WithTimeout(context.Background(), 30*time.Minute)
	defer iptal()
	if err := yayinla(ctx, ist, a); err != nil {
		fmt.Fprintf(hataCikis, "yayinla: %v\n", err)
		return 1
	}
	return 0
}

// yukleme, kovaya konacak tek dosyadir.
type yukleme struct {
	yerel, anahtar, tur string
	boyut               int64
}

func onekDuzelt(o string) string {
	o = strings.TrimLeft(strings.TrimSpace(o), "/")
	if o != "" && !strings.HasSuffix(o, "/") {
		o += "/"
	}
	return o
}

// yayinla, denetler ve yukler.
func yayinla(ctx context.Context, ist *s3.Istemci, a ayar) error {
	onek := onekDuzelt(a.onek)
	bYol := filepath.Join(a.dizin, bildirim.DosyaAdi)
	ham, err := os.ReadFile(bYol)
	if err != nil {
		return err
	}
	imza, err := os.ReadFile(bYol + ".imza")
	if err != nil {
		return err
	}
	b, anahtar, err := bildirim.Dogrula(ham, imza, a.anahtarlar)
	if err != nil {
		return fmt.Errorf("bildirim doğrulanamadı: %w", err)
	}
	if a.surum != "" && b.Surum != a.surum {
		return fmt.Errorf("bildirimdeki sürüm %s, beklenen %s", b.Surum, a.surum)
	}
	if !time.Now().Before(b.Gecerlilik) {
		return errors.New("bildirimin geçerlilik süresi dolmuş")
	}
	var liste []yukleme
	denetle := func(d bildirim.Dosya) error {
		yol := filepath.Join(a.dizin, d.Ad)
		g, err := bildirim.DosyaOzeti(yol)
		if err != nil {
			return err
		}
		if g.Boyut != d.Boyut || g.Sha256 != d.Sha256 {
			return fmt.Errorf("%s bildirimle tutmuyor (boyut %d/%d)", d.Ad, g.Boyut, d.Boyut)
		}
		liste = append(liste, yukleme{yerel: yol, anahtar: onek + b.Surum + "/" + d.Ad, boyut: d.Boyut})
		return nil
	}
	for _, p := range b.Platformlar() {
		if err := denetle(b.Dosyalar[p]); err != nil {
			return err
		}
	}
	for _, d := range b.Ekler {
		if err := denetle(d); err != nil {
			return err
		}
	}
	// Kovadaki guncel bildirimden geriye gidilmez (--zorla haric).
	guncelAnahtar := onek + GuncelKlasor + "/" + bildirim.DosyaAdi
	if eski, err := ist.Getir(ctx, guncelAnahtar, bildirim.EnBuyukBildirim); err == nil {
		if eb, err := bildirim.Coz(eski); err == nil {
			fmt.Fprintf(a.cikis, "Kovadaki güncel bildirim: sürüm %s, sıra %d\n", eb.Surum, eb.Sira)
			if b.Sira <= eb.Sira && !a.zorla {
				return fmt.Errorf("yeni bildirimin sırası (%d) kovadakinden (%d) büyük değil; ajanlar reddeder (geri almak için --zorla)", b.Sira, eb.Sira)
			}
		} else {
			fmt.Fprintf(a.cikis, "UYARI: kovadaki güncel bildirim okunamadı (%v); üzerine yazılacak\n", err)
		}
	} else if !errors.Is(err, s3.ErrNesneYok) {
		return fmt.Errorf("kovadaki güncel bildirim okunamadı: %w", err)
	}
	surumKlasor := onek + b.Surum + "/"
	json := "application/json"
	liste = append(liste,
		yukleme{yerel: bYol, anahtar: surumKlasor + bildirim.DosyaAdi, tur: json, boyut: int64(len(ham))},
		yukleme{yerel: bYol + ".imza", anahtar: surumKlasor + bildirim.ImzaDosyaAdi, tur: json, boyut: int64(len(imza))},
		// Guncel cift en son: once imza, sonra bildirim. Merkez arada uyumsuz
		// cift gorurse dogrulayamaz ve oncekini sunmayi surdurur.
		yukleme{yerel: bYol + ".imza", anahtar: onek + GuncelKlasor + "/" + bildirim.ImzaDosyaAdi, tur: json, boyut: int64(len(imza))},
		yukleme{yerel: bYol, anahtar: guncelAnahtar, tur: json, boyut: int64(len(ham))},
	)
	fmt.Fprintf(a.cikis, "Bildirim doğrulandı: sürüm %s, sıra %d, anahtar %s (%s), %d platform\n", b.Surum, b.Sira, anahtar.Ad, anahtar.Kimlik, len(b.Dosyalar))
	for _, y := range liste {
		if a.deneme {
			fmt.Fprintf(a.cikis, "  (deneme) %s -> s3://%s/%s (%d bayt)\n", filepath.Base(y.yerel), ist.Kova(), y.anahtar, y.boyut)
			continue
		}
		if err := dosyaKoy(ctx, ist, y); err != nil {
			return fmt.Errorf("%s yüklenemedi: %w", y.anahtar, err)
		}
		fmt.Fprintf(a.cikis, "  yüklendi: s3://%s/%s (%d bayt)\n", ist.Kova(), y.anahtar, y.boyut)
	}
	if a.deneme {
		fmt.Fprintln(a.cikis, "Deneme: hiçbir şey yüklenmedi.")
	} else {
		fmt.Fprintf(a.cikis, "Yayımlandı: %s (sıra %d). Merkez en geç bir dakika içinde yeni bildirimi sunar.\n", b.Surum, b.Sira)
	}
	return nil
}

func dosyaKoy(ctx context.Context, ist *s3.Istemci, y yukleme) error {
	f, err := os.Open(y.yerel)
	if err != nil {
		return err
	}
	defer f.Close()
	bilgi, err := f.Stat()
	if err != nil {
		return err
	}
	if bilgi.Size() != y.boyut {
		return fmt.Errorf("dosya denetimden sonra değişti (%d/%d bayt)", bilgi.Size(), y.boyut)
	}
	return ist.Koy(ctx, y.anahtar, f, y.boyut, y.tur)
}
