package komut

import (
	"context"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"strings"
	"time"

	"github.com/ubden/maestro/aktarim"
	"github.com/ubden/maestro/protokol"
)

const dosyaKullanim = `kullanım:
  dosya al --ajan A <yol | desen>
  dosya gonder --ajan A <başvuru | yerel yol> [--hedef masaustu|belgeler|indirilenler|YOL] [--ac] [--ustune-yaz]
  dosya aktar --kaynak X --hedef Y <yol | desen> [--hedef-yol YOL] [--ac] [--ustune-yaz]
  dosya indir-pi <başvuru> <yerel yol> [--ustune-yaz]
  dosya temizle`

// dosya, dosya alt komutlarini dagitir.
func dosya(arg []string, cikis, hataCikis io.Writer) (int, error) {
	if len(arg) == 0 {
		return 0, hataYap(CikisKullanim, "%s", dosyaKullanim)
	}
	switch arg[0] {
	case "al":
		return dosyaAl(arg[1:], cikis, hataCikis)
	case "gonder":
		return dosyaGonder(arg[1:], cikis, hataCikis)
	case "aktar":
		return dosyaAktar(arg[1:], cikis, hataCikis)
	case "indir-pi":
		return dosyaIndirPi(arg[1:], cikis, hataCikis)
	case "temizle":
		return 0, dosyaTemizle(arg[1:], cikis, hataCikis)
	}
	return 0, hataYap(CikisKullanim, "bilinmeyen dosya komutu: %s\n%s", arg[0], dosyaKullanim)
}

func jsonYazdir(w io.Writer, v any) {
	k := json.NewEncoder(w)
	k.SetIndent("", "  ")
	_ = k.Encode(v)
}

// nesneYaz, aktarim nesnesini Turkce yazar.
func nesneYaz(w io.Writer, baslik string, n protokol.AktarimNesnesi) {
	fmt.Fprintf(w, "%s: %s\n", baslik, n.Ref)
	fmt.Fprintf(w, "  Ad: %s\n", n.Ad)
	fmt.Fprintf(w, "  Boyut: %s (%d bayt)\n", aktarim.BoyutYaz(n.Boyut), n.Boyut)
	if n.Sha256 != "" {
		fmt.Fprintf(w, "  SHA-256: %s\n", n.Sha256)
	}
	if !n.SonGecerlilik.IsZero() {
		fmt.Fprintf(w, "  Geçerlilik: %s (sonra silinir)\n", n.SonGecerlilik.Local().Format("2006-01-02 15:04:05"))
	}
}

// adaylariYaz, cok_aday sonucundaki dosyalari yazar.
func adaylariYaz(w io.Writer, ham json.RawMessage) {
	var s protokol.CokAdaySonucu
	if json.Unmarshal(ham, &s) != nil || len(s.Adaylar) == 0 {
		return
	}
	fmt.Fprintln(w, "Adaylar:")
	for _, d := range s.Adaylar {
		zaman := d.Degisim
		if t, err := time.Parse(time.RFC3339, d.Degisim); err == nil {
			zaman = t.Local().Format("2006-01-02 15:04")
		}
		fmt.Fprintf(w, "  %s  (%s, %s)\n", d.Yol, aktarim.BoyutYaz(d.Boyut), zaman)
	}
	fmt.Fprintln(w, "Tam yolu verin.")
}

// islemSonu, bitti cercevesini cikis koduna cevirir; cok_aday ise adaylari yazar.
func islemSonu(b *protokol.Bitti, hataCikis io.Writer) (int, error) {
	if b.Hata == protokol.HataCokAday {
		adaylariYaz(hataCikis, b.Sonuc)
	}
	return bittiKodu(b)
}

func dosyaAl(arg []string, cikis, hataCikis io.Writer) (int, error) {
	fs := bayrakKumesi("dosya al", hataCikis)
	o := ortakBayraklar(fs)
	ajan := fs.String("ajan", "", "dosyanın bulunduğu ajan (boşsa varsayılan)")
	zaman := fs.Int("zaman-asimi", 0, "saniye (0: varsayılan)")
	hamJSON := fs.Bool("json", false, "sonucu JSON olarak ver")
	if err := ayristir(fs, bayraklariOneAl(fs, arg)); err != nil {
		return 0, err
	}
	if fs.NArg() == 0 || strings.TrimSpace(strings.Join(fs.Args(), " ")) == "" {
		return 0, hataYap(CikisKullanim, "kullanım: dosya al --ajan A <yol | desen>")
	}
	ist, err := o.istemci()
	if err != nil {
		return 0, err
	}
	b, err := ist.akisliIslem("/yerel/dosya/al", protokol.DosyaAlIstegi{Ajan: *ajan, Yol: strings.Join(fs.Args(), " "), ZamanAsimiSn: *zaman}, ciktiYazici(hataCikis, hataCikis))
	if err != nil {
		return 0, err
	}
	if b.Hata != "" || b.Kod != 0 {
		return islemSonu(b, hataCikis)
	}
	var n protokol.AktarimNesnesi
	_ = json.Unmarshal(b.Sonuc, &n)
	if *hamJSON {
		jsonYazdir(cikis, n)
	} else {
		nesneYaz(cikis, "Yüklendi", n)
	}
	return 0, nil
}

// indirmeYaz, gonder ve aktar sonucunu yazar.
func indirmeYaz(w io.Writer, s protokol.DosyaGonderSonucu) {
	fmt.Fprintf(w, "İndirildi: %s (%s)\n", s.Indirme.Yol, aktarim.BoyutYaz(s.Indirme.Boyut))
	if s.Nesne.Sha256 != "" && strings.EqualFold(s.Nesne.Sha256, s.Indirme.Sha256) {
		fmt.Fprintf(w, "  SHA-256: %s (doğrulandı)\n", s.Indirme.Sha256)
	} else {
		fmt.Fprintf(w, "  SHA-256: %s\n", s.Indirme.Sha256)
	}
	if s.Indirme.Acildi {
		fmt.Fprintln(w, "  Dosya açıldı.")
	}
	if s.Indirme.Acilamadi != "" {
		fmt.Fprintf(w, "  Açılamadı: %s\n", s.Indirme.Acilamadi)
	}
}

func dosyaGonder(arg []string, cikis, hataCikis io.Writer) (int, error) {
	fs := bayrakKumesi("dosya gonder", hataCikis)
	o := ortakBayraklar(fs)
	ajan := fs.String("ajan", "", "dosyayı indirecek ajan (boşsa varsayılan)")
	hedef := fs.String("hedef", "", "masaustu, belgeler, indirilenler ya da ajandaki yol (boşsa indirilenler)")
	ac := fs.Bool("ac", false, "indirince ekranda aç")
	ustune := fs.Bool("ustune-yaz", false, "aynı adlı dosyanın üzerine yaz (yoksa \"ad (2)\" seçilir)")
	zaman := fs.Int("zaman-asimi", 0, "saniye (0: varsayılan)")
	hamJSON := fs.Bool("json", false, "sonucu JSON olarak ver")
	if err := ayristir(fs, bayraklariOneAl(fs, arg)); err != nil {
		return 0, err
	}
	if fs.NArg() != 1 {
		return 0, hataYap(CikisKullanim, "kullanım: dosya gonder --ajan A <başvuru | yerel yol> [--hedef ...] [--ac]")
	}
	istek := protokol.DosyaGonderIstegi{Ajan: *ajan, Hedef: *hedef, Ac: *ac, UstuneYaz: *ustune, ZamanAsimiSn: *zaman}
	kaynak := fs.Arg(0)
	if strings.HasPrefix(kaynak, "s3://") {
		istek.Ref = kaynak
	} else if b, err := os.Stat(kaynak); err == nil && !b.IsDir() {
		mutlak, err := filepath.Abs(kaynak)
		if err != nil {
			return 0, hataYap(CikisKullanim, "yol çözülemedi: %v", err)
		}
		istek.YerelYol = mutlak
	} else if strings.Contains(kaynak, "/") && !filepath.IsAbs(kaynak) {
		istek.Ref = kaynak // yalin anahtar (aktarim/...)
	} else {
		return 0, hataYap(CikisDosyaYok, "yerel dosya bulunamadı ve başvuru değil (s3://...): %s", kaynak)
	}
	ist, err := o.istemci()
	if err != nil {
		return 0, err
	}
	b, err := ist.akisliIslem("/yerel/dosya/gonder", istek, ciktiYazici(hataCikis, hataCikis))
	if err != nil {
		return 0, err
	}
	if b.Hata != "" || b.Kod != 0 {
		return islemSonu(b, hataCikis)
	}
	var s protokol.DosyaGonderSonucu
	_ = json.Unmarshal(b.Sonuc, &s)
	if *hamJSON {
		jsonYazdir(cikis, s)
	} else {
		indirmeYaz(cikis, s)
	}
	return 0, nil
}

func dosyaAktar(arg []string, cikis, hataCikis io.Writer) (int, error) {
	fs := bayrakKumesi("dosya aktar", hataCikis)
	o := ortakBayraklar(fs)
	kaynak := fs.String("kaynak", "", "dosyanın bulunduğu ajan")
	hedef := fs.String("hedef", "", "dosyayı alacak ajan")
	hedefYol := fs.String("hedef-yol", "", "masaustu, belgeler, indirilenler ya da hedefteki yol (boşsa indirilenler)")
	ac := fs.Bool("ac", false, "indirince ekranda aç")
	ustune := fs.Bool("ustune-yaz", false, "aynı adlı dosyanın üzerine yaz")
	zaman := fs.Int("zaman-asimi", 0, "saniye (0: varsayılan)")
	hamJSON := fs.Bool("json", false, "sonucu JSON olarak ver")
	if err := ayristir(fs, bayraklariOneAl(fs, arg)); err != nil {
		return 0, err
	}
	if fs.NArg() == 0 || *kaynak == "" || *hedef == "" {
		return 0, hataYap(CikisKullanim, "kullanım: dosya aktar --kaynak X --hedef Y <yol | desen> [--hedef-yol YOL] [--ac]")
	}
	ist, err := o.istemci()
	if err != nil {
		return 0, err
	}
	istek := protokol.DosyaAktarIstegi{Kaynak: *kaynak, Hedef: *hedef, Yol: strings.Join(fs.Args(), " "), HedefYol: *hedefYol, Ac: *ac, UstuneYaz: *ustune, ZamanAsimiSn: *zaman}
	b, err := ist.akisliIslem("/yerel/dosya/aktar", istek, ciktiYazici(hataCikis, hataCikis))
	if err != nil {
		return 0, err
	}
	var s protokol.DosyaGonderSonucu
	_ = json.Unmarshal(b.Sonuc, &s)
	if b.Hata != "" || b.Kod != 0 {
		if s.Nesne.Ref != "" && b.Hata != protokol.HataCokAday {
			fmt.Fprintf(hataCikis, "Nesne S3'te kaldı: %s\n", s.Nesne.Ref)
		}
		return islemSonu(b, hataCikis)
	}
	if *hamJSON {
		jsonYazdir(cikis, s)
		return 0, nil
	}
	indirmeYaz(cikis, s)
	if s.Silindi {
		fmt.Fprintln(cikis, "  Aktarım nesnesi silindi.")
	}
	return 0, nil
}

func dosyaIndirPi(arg []string, cikis, hataCikis io.Writer) (int, error) {
	fs := bayrakKumesi("dosya indir-pi", hataCikis)
	o := ortakBayraklar(fs)
	ustune := fs.Bool("ustune-yaz", false, "aynı adlı dosyanın üzerine yaz")
	hamJSON := fs.Bool("json", false, "sonucu JSON olarak ver")
	if err := ayristir(fs, bayraklariOneAl(fs, arg)); err != nil {
		return 0, err
	}
	if fs.NArg() != 2 {
		return 0, hataYap(CikisKullanim, "kullanım: dosya indir-pi <başvuru> <yerel yol>")
	}
	hedef := fs.Arg(1)
	ayiracla := strings.HasSuffix(hedef, "/") || strings.HasSuffix(hedef, string(filepath.Separator))
	mutlak, err := filepath.Abs(hedef)
	if err != nil {
		return 0, hataYap(CikisKullanim, "yol çözülemedi: %v", err)
	}
	if ayiracla {
		mutlak += string(filepath.Separator)
	}
	ist, err := o.istemci()
	if err != nil {
		return 0, err
	}
	b, err := ist.akisliIslem("/yerel/dosya/indir-pi", protokol.DosyaIndirPiIstegi{Ref: fs.Arg(0), Yol: mutlak, UstuneYaz: *ustune}, ciktiYazici(hataCikis, hataCikis))
	if err != nil {
		return 0, err
	}
	if b.Hata != "" || b.Kod != 0 {
		return islemSonu(b, hataCikis)
	}
	var s protokol.DosyaIndirSonuc
	_ = json.Unmarshal(b.Sonuc, &s)
	if *hamJSON {
		jsonYazdir(cikis, s)
	} else {
		fmt.Fprintf(cikis, "İndirildi: %s (%s, SHA-256 %s)\n", s.Yol, aktarim.BoyutYaz(s.Boyut), s.Sha256)
	}
	return 0, nil
}

func dosyaTemizle(arg []string, cikis, hataCikis io.Writer) error {
	fs := bayrakKumesi("dosya temizle", hataCikis)
	o := ortakBayraklar(fs)
	hamJSON := fs.Bool("json", false, "sonucu JSON olarak ver")
	if err := ayristir(fs, arg); err != nil {
		return err
	}
	ist, err := o.istemci()
	if err != nil {
		return err
	}
	ctx, iptal := context.WithTimeout(context.Background(), 10*time.Minute)
	defer iptal()
	yanit, err := ist.istek(ctx, http.MethodPost, "/yerel/dosya/temizle", nil)
	if err != nil {
		return err
	}
	var t protokol.TemizlikSonucu
	if err := jsonOku(yanit, &t); err != nil {
		return err
	}
	if *hamJSON {
		jsonYazdir(cikis, t)
		return nil
	}
	fmt.Fprintf(cikis, "Temizlik: %d nesne silindi, %d yarım yükleme iptal edildi, %d nesne kaldı.\n", t.Silinen, t.IptalEdilen, t.Kalan)
	return nil
}
