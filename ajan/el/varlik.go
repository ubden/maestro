package el

import (
	"archive/tar"
	"compress/gzip"
	"context"
	"crypto/sha256"
	"crypto/sha512"
	"encoding/base64"
	"encoding/hex"
	"errors"
	"fmt"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"strings"
	"time"
)

// Ucuncu taraf varliklari (sayfa el takibini yerelde, cevrim disi yapar):
//
//   - @mediapipe/tasks-vision 1.2.3 (Apache-2.0), npm kayit defterindeki
//     resmi paket. Paketten yalniz ES modulu ve WASM yukleyicisi/ikilisi
//     alinir.
//   - hand_landmarker.task, float16 surum 1 (Apache-2.0; Google'in model
//     karti), paketin README'sinde belgelenen resmi Google depolama adresi.
//
// Varliklar ikiliye GOMULMEZ (~23 MB): gelistirme komutu ilk calismada
// indirir, SHA-256'yi asagidaki degerlerle dogrular ve onbellek klasorunden
// (varsayilan %LOCALAPPDATA%\Maestro\el-varliklar\<surum>) sunar. Her
// sunumdan once dosya yeniden dogrulanir.

// Dosya, depodaki bir varliktir.
type Dosya struct {
	// Yol, depo klasorundeki ve /varlik/ altindaki goreli yoldur ("/" ayracli).
	Yol string
	// PaketIci, npm paketindeki yoldur; bossa URL'den dogrudan indirilir.
	PaketIci string
	URL      string
	Boyut    int64
	SHA256   string
	Lisans   string
}

// Bildirim, bir varlik surumunun kaynaklari ve ozetleridir.
type Bildirim struct {
	Surum string
	// npm paketi (tar.gz).
	PaketURL      string
	PaketBoyut    int64
	PaketSHA256   string
	PaketButunluk string // npm "integrity" (sha512-<base64>)
	Dosyalar      []Dosya
}

// MediaPipeSurumu, kullanilan @mediapipe/tasks-vision surumudur.
const MediaPipeSurumu = "1.2.3"

// VarsayilanBildirim, resmi kaynaklardan indirilip olculen
// degerlerdir (npm integrity ve Google depolama md5'i de tutuyordu).
var VarsayilanBildirim = Bildirim{
	Surum:         MediaPipeSurumu,
	PaketURL:      "https://registry.npmjs.org/@mediapipe/tasks-vision/-/tasks-vision-1.2.3.tgz",
	PaketBoyut:    8798983,
	PaketSHA256:   "469602650dab70256df387983ea44e85fa66020335bae85a54fa8fda062ca0a0",
	PaketButunluk: "sha512-sxJyfhbN+EamexhaaCmUlw7v8vWWMum7VDsORe6d4c8Dk/xlI4qiIgoSw9cE9hpvYhVRRVLIA8y605FbqWkNeQ==",
	Dosyalar: []Dosya{
		{Yol: "vision_bundle.mjs", PaketIci: "package/vision_bundle.mjs", Boyut: 155990,
			SHA256: "fb0c02c296f44ce0cc324ba16bd646d8773eb4a7847db4019cc4d0430db7a9b5", Lisans: "Apache-2.0"},
		{Yol: "wasm/vision_wasm_internal.js", PaketIci: "package/wasm/vision_wasm_internal.js", Boyut: 336624,
			SHA256: "2aa5fd3fdd3d8208cd7587df0bb19fb6925c4ea16a76dd025aedc1f64d6a6309", Lisans: "Apache-2.0"},
		{Yol: "wasm/vision_wasm_internal.wasm", PaketIci: "package/wasm/vision_wasm_internal.wasm", Boyut: 14665716,
			SHA256: "225bc06c0f51a9cf31fea0e9e0b0243e9e01fb5ef332cc1a7fa6656dbdfdaabf", Lisans: "Apache-2.0"},
		{Yol: "hand_landmarker.task", URL: "https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task",
			Boyut: 7819105, SHA256: "fbc2a30080c3c557093b5ddfc334698132eb341044ccee322ccf8bcf3607cde1", Lisans: "Apache-2.0"},
	},
}

// Depo, dogrulanmis varliklarin klasorudur.
type Depo struct {
	Dizin    string
	Bildirim Bildirim
}

// VarsayilanDizin, surumun onbellek klasorudur:
// %LOCALAPPDATA%\Maestro\el-varliklar\<surum> (Windows), ~/.cache/... (Linux).
func VarsayilanDizin(surum string) (string, error) {
	k, err := os.UserCacheDir()
	if err != nil {
		return "", err
	}
	return filepath.Join(k, "Maestro", "el-varliklar", surum), nil
}

// HazirlaAyari, Hazirla'nin ayarlaridir.
type HazirlaAyari struct {
	// Dizin, depo klasoru (bos: VarsayilanDizin).
	Dizin string
	// Bildirim (bos: VarsayilanBildirim).
	Bildirim *Bildirim
	// Istemci (bos: 5 dk zaman asimli varsayilan).
	Istemci *http.Client
	// IndirmeYok, eksik ya da bozuk varlik icin indirmeyi yasaklar (hata verir).
	IndirmeYok bool
	// Gunluk (bos olabilir), ilerleme satirlaridir.
	Gunluk func(bicim string, arg ...any)
}

// HazirlaSonucu, Hazirla'nin ne yaptigidir.
type HazirlaSonucu struct {
	Depo      *Depo
	Indirilen []string // indirilen kaynak adresleri
	Yazilan   []string // yeniden yazilan dosyalar
	Sure      time.Duration
}

// Hazirla, depodaki her dosyayi dogrular; eksik ya da bozuk olanlari resmi
// kaynaktan indirir, ozetini dogrular ve yerine koyar. Dogrulanmamis hicbir
// bayt depoya girmez (gecici dosya + yeniden adlandirma).
func Hazirla(ctx context.Context, a HazirlaAyari) (*HazirlaSonucu, error) {
	t0 := time.Now()
	b := VarsayilanBildirim
	if a.Bildirim != nil {
		b = *a.Bildirim
	}
	if a.Dizin == "" {
		d, err := VarsayilanDizin(b.Surum)
		if err != nil {
			return nil, err
		}
		a.Dizin = d
	}
	if a.Istemci == nil {
		a.Istemci = &http.Client{Timeout: 5 * time.Minute}
	}
	yaz := a.Gunluk
	if yaz == nil {
		yaz = func(string, ...any) {}
	}
	if err := os.MkdirAll(a.Dizin, 0o700); err != nil {
		return nil, err
	}
	s := &HazirlaSonucu{Depo: &Depo{Dizin: a.Dizin, Bildirim: b}}
	var paketEksik, urlEksik []Dosya
	for _, d := range b.Dosyalar {
		if err := guvenliYol(d.Yol); err != nil {
			return nil, err
		}
		if err := dosyaDogrula(s.Depo.yol(d), d); err != nil {
			if !errors.Is(err, os.ErrNotExist) {
				yaz("varlık bozuk, yeniden alınacak: %s (%v)", d.Yol, err)
			}
			if d.PaketIci != "" {
				paketEksik = append(paketEksik, d)
			} else {
				urlEksik = append(urlEksik, d)
			}
		}
	}
	if len(paketEksik)+len(urlEksik) > 0 && a.IndirmeYok {
		var adlar []string
		for _, d := range append(paketEksik, urlEksik...) {
			adlar = append(adlar, d.Yol)
		}
		return nil, fmt.Errorf("varlıklar eksik ya da bozuk ve indirme kapalı: %s (klasör %s)", strings.Join(adlar, ", "), a.Dizin)
	}
	if len(paketEksik) > 0 {
		yaz("indiriliyor: %s (%.1f MB)", b.PaketURL, float64(b.PaketBoyut)/1e6)
		if err := paketiAc(ctx, a.Istemci, b, paketEksik, s.Depo); err != nil {
			return nil, err
		}
		s.Indirilen = append(s.Indirilen, b.PaketURL)
		for _, d := range paketEksik {
			s.Yazilan = append(s.Yazilan, d.Yol)
		}
	}
	for _, d := range urlEksik {
		yaz("indiriliyor: %s (%.1f MB)", d.URL, float64(d.Boyut)/1e6)
		if err := dogrudanIndir(ctx, a.Istemci, d, s.Depo.yol(d)); err != nil {
			return nil, err
		}
		s.Indirilen = append(s.Indirilen, d.URL)
		s.Yazilan = append(s.Yazilan, d.Yol)
	}
	for _, d := range b.Dosyalar {
		if err := dosyaDogrula(s.Depo.yol(d), d); err != nil {
			return nil, fmt.Errorf("son doğrulama: %s: %w", d.Yol, err)
		}
	}
	s.Sure = time.Since(t0)
	return s, nil
}

func (d *Depo) yol(f Dosya) string { return filepath.Join(d.Dizin, filepath.FromSlash(f.Yol)) }

// Bul, /varlik/ altindaki goreli yolun dosyasidir.
func (d *Depo) Bul(yol string) (Dosya, bool) {
	for _, f := range d.Bildirim.Dosyalar {
		if f.Yol == yol {
			return f, true
		}
	}
	return Dosya{}, false
}

// Ac, dosyayi acar ve SUNMADAN ONCE boyutunu ve SHA-256'sini yeniden
// dogrular; okuma konumu basa alinmis dosyayi doner.
func (d *Depo) Ac(f Dosya) (*os.File, error) {
	h, err := os.Open(d.yol(f))
	if err != nil {
		return nil, err
	}
	if err := okuDogrula(h, f); err != nil {
		h.Close()
		return nil, err
	}
	if _, err := h.Seek(0, io.SeekStart); err != nil {
		h.Close()
		return nil, err
	}
	return h, nil
}

// guvenliYol, bildirimdeki yolun depo disina cikmadigini denetler.
func guvenliYol(y string) error {
	if y == "" || strings.HasPrefix(y, "/") || strings.Contains(y, "\\") || strings.Contains(y, ":") {
		return fmt.Errorf("güvensiz varlık yolu %q", y)
	}
	for _, p := range strings.Split(y, "/") {
		if p == "" || p == "." || p == ".." {
			return fmt.Errorf("güvensiz varlık yolu %q", y)
		}
	}
	return nil
}

func dosyaDogrula(yol string, d Dosya) error {
	h, err := os.Open(yol)
	if err != nil {
		return err
	}
	defer h.Close()
	return okuDogrula(h, d)
}

func okuDogrula(h *os.File, d Dosya) error {
	b, err := h.Stat()
	if err != nil {
		return err
	}
	if b.Size() != d.Boyut {
		return fmt.Errorf("boyut %d, beklenen %d", b.Size(), d.Boyut)
	}
	o := sha256.New()
	if _, err := io.Copy(o, h); err != nil {
		return err
	}
	if g := hex.EncodeToString(o.Sum(nil)); g != d.SHA256 {
		return fmt.Errorf("SHA-256 %s, beklenen %s", g, d.SHA256)
	}
	return nil
}

func indir(ctx context.Context, ist *http.Client, url string, enCok int64, w io.Writer) error {
	r, err := http.NewRequestWithContext(ctx, http.MethodGet, url, nil)
	if err != nil {
		return err
	}
	r.Header.Set("User-Agent", "maestro-ajan-istemci (el varlıkları)")
	y, err := ist.Do(r)
	if err != nil {
		return fmt.Errorf("indirilemedi %s: %w", url, err)
	}
	defer y.Body.Close()
	if y.StatusCode != http.StatusOK {
		return fmt.Errorf("indirilemedi %s: HTTP %d", url, y.StatusCode)
	}
	n, err := io.Copy(w, io.LimitReader(y.Body, enCok+1))
	if err != nil {
		return fmt.Errorf("indirilemedi %s: %w", url, err)
	}
	if n != enCok {
		return fmt.Errorf("indirilen %s: %d bayt, beklenen %d", url, n, enCok)
	}
	return nil
}

// geciciYaz, r'yi hedefin yanindaki gecici dosyaya yazar, ozetini
// dogrular ve hedefin yerine koyar.
func geciciYaz(hedef string, d Dosya, yazici func(io.Writer) error) error {
	if err := os.MkdirAll(filepath.Dir(hedef), 0o700); err != nil {
		return err
	}
	g, err := os.CreateTemp(filepath.Dir(hedef), filepath.Base(hedef)+".*.indiriliyor")
	if err != nil {
		return err
	}
	gAd := g.Name()
	defer os.Remove(gAd)
	o := sha256.New()
	err = yazici(io.MultiWriter(g, o))
	if kerr := g.Close(); err == nil {
		err = kerr
	}
	if err != nil {
		return err
	}
	if s := hex.EncodeToString(o.Sum(nil)); s != d.SHA256 {
		return fmt.Errorf("%s: SHA-256 %s, beklenen %s (dosya kullanılmadı)", d.Yol, s, d.SHA256)
	}
	return os.Rename(gAd, hedef)
}

func dogrudanIndir(ctx context.Context, ist *http.Client, d Dosya, hedef string) error {
	return geciciYaz(hedef, d, func(w io.Writer) error { return indir(ctx, ist, d.URL, d.Boyut, w) })
}

// paketiAc, npm paketini gecici dosyaya indirir, paket ozetlerini
// (SHA-256 ve npm sha512 butunlugu) dogrular, yalniz istenen dosyalari
// cikarir ve her birini kendi ozetiyle dogrular. Paketteki diger kayitlar
// (ve depo disina isaret eden adlar) yazilmaz.
func paketiAc(ctx context.Context, ist *http.Client, b Bildirim, istenen []Dosya, depo *Depo) error {
	g, err := os.CreateTemp(depo.Dizin, "paket-*.tgz.indiriliyor")
	if err != nil {
		return err
	}
	gAd := g.Name()
	defer func() { g.Close(); os.Remove(gAd) }()
	o256, o512 := sha256.New(), sha512.New()
	if err := indir(ctx, ist, b.PaketURL, b.PaketBoyut, io.MultiWriter(g, o256, o512)); err != nil {
		return err
	}
	if s := hex.EncodeToString(o256.Sum(nil)); s != b.PaketSHA256 {
		return fmt.Errorf("npm paketi SHA-256 %s, beklenen %s (paket kullanılmadı)", s, b.PaketSHA256)
	}
	if b.PaketButunluk != "" {
		if s := "sha512-" + base64.StdEncoding.EncodeToString(o512.Sum(nil)); s != b.PaketButunluk {
			return fmt.Errorf("npm paketi bütünlüğü %s, beklenen %s", s, b.PaketButunluk)
		}
	}
	if _, err := g.Seek(0, io.SeekStart); err != nil {
		return err
	}
	gz, err := gzip.NewReader(g)
	if err != nil {
		return fmt.Errorf("npm paketi açılamadı: %w", err)
	}
	defer gz.Close()
	bekleyen := map[string]Dosya{}
	for _, d := range istenen {
		bekleyen[d.PaketIci] = d
	}
	tr := tar.NewReader(gz)
	for len(bekleyen) > 0 {
		h, err := tr.Next()
		if err == io.EOF {
			break
		}
		if err != nil {
			return fmt.Errorf("npm paketi okunamadı: %w", err)
		}
		d, ok := bekleyen[h.Name]
		if !ok || h.Typeflag != tar.TypeReg {
			continue
		}
		if h.Size != d.Boyut {
			return fmt.Errorf("%s: paketteki boyut %d, beklenen %d", h.Name, h.Size, d.Boyut)
		}
		if err := geciciYaz(depo.yol(d), d, func(w io.Writer) error {
			_, err := io.Copy(w, io.LimitReader(tr, d.Boyut))
			return err
		}); err != nil {
			return err
		}
		delete(bekleyen, h.Name)
	}
	if len(bekleyen) > 0 {
		var adlar []string
		for a := range bekleyen {
			adlar = append(adlar, a)
		}
		return fmt.Errorf("npm paketinde bulunamadı: %s", strings.Join(adlar, ", "))
	}
	return nil
}
