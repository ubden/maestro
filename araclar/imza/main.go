// imza, surum bildirimi icin anahtar uretir, bildirimi kurar, imzalar ve
// dogrular. Yayin is akisi (.github/workflows/surum.yml) ve gelistirici
// bunu kullanir; merkez kullanmaz (merkez hicbir sey imzalamaz).
//
//	go run ./araclar/imza anahtar-uret [--ozel-dosya YOL]
//	go run ./araclar/imza bildirim --surum 0.4.0 --sira N --dizin dist [--notlar M] [--ek DOSYA]... [--cikti dist/bildirim.json]
//	go run ./araclar/imza imzala --bildirim dist/bildirim.json (--anahtar-ortam AD | --anahtar-dosya YOL | --gelistirme) [--uretim]
//	go run ./araclar/imza dogrula --bildirim dist/bildirim.json [--dizin dist] [--gelistirme]
//
// Ozel anahtar hicbir zaman ekrana ya da gunluge yazilmaz (anahtar-uret
// disinda; o da yalniz standart cikisa).
package main

import (
	"crypto/ed25519"
	"encoding/base64"
	"errors"
	"flag"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"strings"
	"time"

	"github.com/ubden/maestro/surum"
	"github.com/ubden/maestro/surum/bildirim"
	"github.com/ubden/maestro/surum/gelistirmeanahtari"
)

const kullanim = `Kullanım: imza <komut> [seçenekler]

Komutlar:
  anahtar-uret [--ozel-dosya YOL]
        Yeni Ed25519 anahtar çifti üretir. Açık yarı surum/anahtarlar.go içindir,
        özel yarı tek satır base64 (GitHub gizli değeri ya da çevrim dışı kasa).
        Varsayılan olarak yalnız standart çıkışa yazar; diske yazmaz.
  bildirim --surum S --sira N --dizin D [--gecerlilik 2160h] [--en-dusuk-sira N]
           [--notlar METİN] [--ek DOSYA]... [--cikti YOL]
        D'deki maestro-ajan-istemci-<S>-<os>-<arch>[.exe] dosyalarından bildirim.json kurar.
  imzala --bildirim YOL (--anahtar-ortam AD | --anahtar-dosya YOL | --gelistirme)
         [--uretim] [--cikti YOL]
        Bildirimin tam baytlarını imzalar, <bildirim>.imza yazar. --uretim: anahtarın
        açık yarısı surum/anahtarlar.go'daki üretim anahtarlarından biri olmalı.
  dogrula --bildirim YOL [--imza YOL] [--dizin D] [--gelistirme]
        İmzayı gömülü anahtarlarla doğrular; --dizin verilirse dosyaların boyut ve
        SHA-256 özetini de denetler. --gelistirme: geliştirme anahtarına da güven.
`

func main() {
	os.Exit(calis(os.Args[1:], os.Stdout, os.Stderr))
}

func calis(arg []string, cikis, hataCikis io.Writer) int {
	if len(arg) == 0 {
		fmt.Fprint(hataCikis, kullanim)
		return 64
	}
	var err error
	switch arg[0] {
	case "anahtar-uret":
		err = anahtarUret(arg[1:], cikis, hataCikis)
	case "bildirim":
		err = bildirimUret(arg[1:], cikis, hataCikis)
	case "imzala":
		err = imzala(arg[1:], cikis, hataCikis)
	case "dogrula":
		err = dogrula(arg[1:], cikis, hataCikis)
	case "-h", "--help", "yardim", "help":
		fmt.Fprint(cikis, kullanim)
		return 0
	default:
		fmt.Fprintf(hataCikis, "bilinmeyen komut: %s\n\n%s", arg[0], kullanim)
		return 64
	}
	if err != nil {
		if errors.Is(err, flag.ErrHelp) {
			return 0
		}
		fmt.Fprintf(hataCikis, "imza: %v\n", err)
		return 1
	}
	return 0
}

func bayraklar(ad string, hataCikis io.Writer) *flag.FlagSet {
	fs := flag.NewFlagSet(ad, flag.ContinueOnError)
	fs.SetOutput(hataCikis)
	return fs
}

type cokluDeger []string

func (c *cokluDeger) String() string     { return strings.Join(*c, ",") }
func (c *cokluDeger) Set(v string) error { *c = append(*c, v); return nil }

func anahtarUret(arg []string, cikis, hataCikis io.Writer) error {
	fs := bayraklar("anahtar-uret", hataCikis)
	dosya := fs.String("ozel-dosya", "", "özel anahtarı ayrıca bu dosyaya yaz (0600; varsayılan: yazma)")
	if err := fs.Parse(arg); err != nil {
		return err
	}
	acik, ozel, err := bildirim.AnahtarUret()
	if err != nil {
		return err
	}
	ozelMetin := bildirim.OzelAnahtarYaz(ozel)
	fmt.Fprintf(cikis, "# Açık anahtar (surum/anahtarlar.go içindeki sabite):\nACIK_ANAHTAR=%s\n", base64Yaz(acik))
	fmt.Fprintf(cikis, "# Anahtar kimliği (imza dosyasında görünür):\nANAHTAR_KIMLIGI=%s\n", surum.AnahtarKimligi(acik))
	fmt.Fprintf(cikis, "# Özel anahtar (tek satır; birincil: GitHub gizli değeri SURUM_IMZA_ANAHTARI, yedek: çevrim dışı kasa).\n")
	fmt.Fprintf(cikis, "# Depoya, merkeze ya da S3'e KOYMAYIN:\nOZEL_ANAHTAR=%s\n", ozelMetin)
	if *dosya != "" {
		if err := os.WriteFile(*dosya, []byte(ozelMetin+"\n"), 0o600); err != nil {
			return err
		}
		fmt.Fprintf(hataCikis, "özel anahtar yazıldı: %s (0600)\n", *dosya)
	}
	return nil
}

// base64Yaz, acik anahtari surum.AcikAnahtarCoz'un okudugu bicimde (standart,
// dolgulu base64) yazar.
func base64Yaz(acik ed25519.PublicKey) string {
	return base64.StdEncoding.EncodeToString(acik)
}

func bildirimUret(arg []string, cikis, hataCikis io.Writer) error {
	fs := bayraklar("bildirim", hataCikis)
	s := fs.String("surum", "", "sürüm (örnek 0.4.0; v öneki atılır)")
	sira := fs.Int64("sira", 0, "kesin artan sıra (varsayılan: şimdiki Unix zamanı)")
	dizin := fs.String("dizin", "", "ikililerin klasörü")
	gecerlilik := fs.Duration("gecerlilik", bildirim.VarsayilanGecerlilik, "geçerlilik süresi")
	taban := fs.Int64("en-dusuk-sira", 0, "isteğe bağlı taban sıra (en çok --sira)")
	notlar := fs.String("notlar", "", "serbest metin (commit kimliği)")
	var ekler cokluDeger
	fs.Var(&ekler, "ek", "ajan dışı dosya (özeti imzalanır, /indir'den verilmez); tekrarlanabilir")
	cikti := fs.String("cikti", "", "çıktı dosyası (varsayılan <dizin>/bildirim.json)")
	if err := fs.Parse(arg); err != nil {
		return err
	}
	*s = strings.TrimPrefix(*s, "v")
	if *s == "" || *dizin == "" {
		return errors.New("--surum ve --dizin zorunlu")
	}
	if *sira == 0 {
		*sira = time.Now().Unix()
	}
	b, err := bildirim.Uret(*dizin, *s, *sira, time.Now().Add(*gecerlilik), *notlar, ekler)
	if err != nil {
		return err
	}
	b.EnDusukSira = *taban
	ham, err := bildirim.Kodla(b)
	if err != nil {
		return err
	}
	yol := *cikti
	if yol == "" {
		yol = filepath.Join(*dizin, bildirim.DosyaAdi)
	}
	if err := os.WriteFile(yol, ham, 0o644); err != nil {
		return err
	}
	fmt.Fprintf(cikis, "Bildirim yazıldı: %s (sürüm %s, sıra %d, %d platform: %s)\n", yol, b.Surum, b.Sira, len(b.Dosyalar), strings.Join(b.Platformlar(), ", "))
	return nil
}

// ozelAnahtarAl, ozel anahtari ortamdan, dosyadan ya da gelistirme anahtarindan okur.
func ozelAnahtarAl(ortam, dosya string, gelistirme bool) (ed25519.PrivateKey, string, error) {
	n := 0
	for _, v := range []bool{ortam != "", dosya != "", gelistirme} {
		if v {
			n++
		}
	}
	if n != 1 {
		return nil, "", errors.New("tam olarak biri gerekli: --anahtar-ortam, --anahtar-dosya ya da --gelistirme")
	}
	var ham, kaynak string
	switch {
	case ortam != "":
		ham, kaynak = os.Getenv(ortam), "ortam değişkeni "+ortam
		if strings.TrimSpace(ham) == "" {
			return nil, "", fmt.Errorf("%s boş", kaynak)
		}
	case dosya != "":
		b, err := os.ReadFile(dosya)
		if err != nil {
			return nil, "", err
		}
		ham, kaynak = string(b), "dosya "+dosya
	default:
		ham, kaynak = gelistirmeanahtari.OzelAnahtar, "geliştirme anahtarı"
	}
	ozel, err := bildirim.OzelAnahtarCoz(ham)
	if err != nil {
		// Hata iletisi anahtarin kendisini icermez.
		return nil, "", fmt.Errorf("%s okunamadı: %w", kaynak, err)
	}
	return ozel, kaynak, nil
}

func imzala(arg []string, cikis, hataCikis io.Writer) error {
	fs := bayraklar("imzala", hataCikis)
	yol := fs.String("bildirim", "", "bildirim.json yolu")
	ortam := fs.String("anahtar-ortam", "", "özel anahtarı taşıyan ortam değişkeninin adı (örnek SURUM_IMZA_ANAHTARI)")
	dosya := fs.String("anahtar-dosya", "", "özel anahtar dosyası")
	gelistirme := fs.Bool("gelistirme", false, "geliştirme anahtarıyla imzala (yalnız 0.0.0-... sürümleri buna güvenir)")
	uretim := fs.Bool("uretim", false, "anahtar, gömülü üretim anahtarlarından biri olmalı")
	cikti := fs.String("cikti", "", "imza dosyası (varsayılan <bildirim>.imza)")
	if err := fs.Parse(arg); err != nil {
		return err
	}
	if *yol == "" {
		return errors.New("--bildirim zorunlu")
	}
	ozel, kaynak, err := ozelAnahtarAl(*ortam, *dosya, *gelistirme)
	if err != nil {
		return err
	}
	acik := ozel.Public().(ed25519.PublicKey)
	kimlik := surum.AnahtarKimligi(acik)
	ad := ""
	for _, a := range surum.UretimAnahtarlari() {
		if a.Acik.Equal(acik) {
			ad = a.Ad
		}
	}
	if *uretim && ad == "" {
		if surum.YerTutucuVar() {
			return fmt.Errorf("surum/anahtarlar.go'da yer tutucu anahtar var; önce üretim anahtarlarını yerleştirin (anahtar kimliği %s)", kimlik)
		}
		return fmt.Errorf("imza anahtarı (kimlik %s) gömülü üretim anahtarlarından biri değil; ajanlar bu imzaya güvenmez", kimlik)
	}
	ham, err := os.ReadFile(*yol)
	if err != nil {
		return err
	}
	b, err := bildirim.Coz(ham)
	if err != nil {
		return err
	}
	if *gelistirme && !surum.Gelistirme(b.Surum) {
		fmt.Fprintf(hataCikis, "UYARI: %s bir geliştirme sürümü değil; yayın ajanları geliştirme anahtarına güvenmez.\n", b.Surum)
	}
	imza, err := bildirim.Imzala(ozel, ham)
	if err != nil {
		return err
	}
	hedef := *cikti
	if hedef == "" {
		hedef = *yol + ".imza"
	}
	if err := os.WriteFile(hedef, imza, 0o644); err != nil {
		return err
	}
	if ad == "" {
		ad = "üretim dışı"
		if *gelistirme {
			ad = surum.AnahtarGelistirme
		}
	}
	fmt.Fprintf(cikis, "İmzalandı: %s (sürüm %s, sıra %d; anahtar %s, kimlik %s, kaynak %s)\n", hedef, b.Surum, b.Sira, ad, kimlik, kaynak)
	return nil
}

func dogrula(arg []string, cikis, hataCikis io.Writer) error {
	fs := bayraklar("dogrula", hataCikis)
	yol := fs.String("bildirim", "", "bildirim.json yolu")
	imzaYol := fs.String("imza", "", "imza dosyası (varsayılan <bildirim>.imza)")
	dizin := fs.String("dizin", "", "dosyaların klasörü (verilirse boyut ve özet denetlenir)")
	gelistirme := fs.Bool("gelistirme", false, "geliştirme anahtarına da güven")
	if err := fs.Parse(arg); err != nil {
		return err
	}
	if *yol == "" {
		return errors.New("--bildirim zorunlu")
	}
	if *imzaYol == "" {
		*imzaYol = *yol + ".imza"
	}
	ham, err := os.ReadFile(*yol)
	if err != nil {
		return err
	}
	imza, err := os.ReadFile(*imzaYol)
	if err != nil {
		return err
	}
	anahtarlar := surum.UretimAnahtarlari()
	if *gelistirme {
		if g, ok := surum.GelistirmeAnahtari(); ok {
			anahtarlar = append(anahtarlar, g)
		}
	}
	b, a, err := bildirim.Dogrula(ham, imza, anahtarlar)
	if err != nil {
		return err
	}
	durum := "geçerli"
	if !time.Now().Before(b.Gecerlilik) {
		durum = "SÜRESİ DOLMUŞ"
	}
	fmt.Fprintf(cikis, "İmza doğrulandı: anahtar %s (%s)\nSürüm %s, sıra %d, geçerlilik %s (%s)\n", a.Ad, a.Kimlik, b.Surum, b.Sira, b.Gecerlilik.Format(time.RFC3339), durum)
	if b.EnDusukSira > 0 {
		fmt.Fprintf(cikis, "En düşük sıra: %d\n", b.EnDusukSira)
	}
	if b.Notlar != "" {
		fmt.Fprintf(cikis, "Notlar: %s\n", b.Notlar)
	}
	hatali := 0
	yaz := func(etiket string, d bildirim.Dosya) {
		satir := fmt.Sprintf("  %-14s %s  %d bayt  %s", etiket, d.Ad, d.Boyut, d.Sha256)
		if *dizin != "" {
			g, err := bildirim.DosyaOzeti(filepath.Join(*dizin, d.Ad))
			switch {
			case err != nil:
				satir += "  YOK"
				hatali++
			case g.Boyut != d.Boyut || g.Sha256 != d.Sha256:
				satir += "  TUTMUYOR"
				hatali++
			default:
				satir += "  tamam"
			}
		}
		fmt.Fprintln(cikis, satir)
	}
	for _, p := range b.Platformlar() {
		yaz(p, b.Dosyalar[p])
	}
	for _, d := range b.Ekler {
		yaz("ek", d)
	}
	if durum != "geçerli" {
		return errors.New("bildirimin süresi dolmuş")
	}
	if hatali > 0 {
		return fmt.Errorf("%d dosya bildirimle tutmuyor", hatali)
	}
	return nil
}
