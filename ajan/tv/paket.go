package tv

import (
	"archive/zip"
	"bufio"
	"encoding/binary"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"regexp"
	"sort"
	"strings"

	"github.com/ubden/maestro/protokol"
)

// Bu dosya "kur"un paket tarafidir. Indirilen dosyanin tek APK mi parcali
// paket mi (.apkm, .xapk, .apks: kokte base.apk ya da tek "ana" APK ve
// split_config.*.apk / config.*.apk parcalari olan zip) oldugu uzantiya degil
// ICERIGE bakilarak belirlenir. Parcali paket yalniz diskteki dosyadan
// (rastgele erisim) okunur, bellege tumden alinmaz: once merkez dizin akarak
// taranir (girdi sayisi siniri), sonra yalniz kokteki *.apk girdileri
// (alt klasor, "..", mutlak yol okunmaz; simge baglanti, klasor, yinelenen ad,
// olcusuz boyut ve olagandisi sikistirma orani reddedilir) siniflandirilir;
// secilen parcalar bildirilen boyutla sinirli olarak gecici dosyalara acilir.

// zipOzeti, merkez dizinden akarak okunan ozettir (bellege ad listesi alinmaz).
type zipOzeti struct {
	girdi    int
	manifest bool // kokte AndroidManifest.xml: tek APK
	// manifestGirdi, kokteki AndroidManifest.xml'in okuma bilgisidir (birden
	// cok kez varsa nil: hangisinin gecerli oldugu belirsiz).
	manifestGirdi *zipGirdisi
	apkler        int  // kokteki .apk girdileri
	obb           bool // Android/obb/ altinda dosya (XAPK; kurulmaz)
	splits        bool // splits/ altinda .apk (bundletool .apks; desteklenmez)
}

// zipGirdisi, merkez dizin kaydindan bir girdiyi okumak icin gerekenlerdir.
type zipGirdisi struct {
	yontem  uint16 // 0 Store, 8 Deflate
	crc     uint32
	sikisik int64
	acik    int64
	ofset   int64 // yerel basligin dosyadaki yeri
}

// kokApk, adin kokte (klasorsuz) .apk girdisi oldugunu soyler.
func kokApk(ad string) bool {
	return !strings.ContainsAny(ad, `/\`) && strings.HasSuffix(strings.ToLower(ad), ".apk")
}

// zipOzetiOku, merkez dizini akarak tarar (kayit basina 46 bayt + ad + ek +
// yorum; adlar bellekte tutulmaz).
func zipOzetiOku(r io.ReaderAt, boyut int64) (*zipOzeti, error) {
	z, err := zipSonuBul(r, boyut)
	if err != nil {
		return nil, err
	}
	o := &zipOzeti{girdi: z.girdi}
	br := bufio.NewReaderSize(io.NewSectionReader(r, z.cdOfset, z.cdBoyut), 64<<10)
	var bas [46]byte
	ad := make([]byte, 0, 256)
	le := binary.LittleEndian
	for i := 0; i < z.girdi; i++ {
		if _, err := io.ReadFull(br, bas[:]); err != nil || le.Uint32(bas[:]) != 0x02014b50 {
			return nil, errZipBozuk
		}
		n, ek := int(le.Uint16(bas[28:])), int(le.Uint16(bas[30:]))+int(le.Uint16(bas[32:]))
		if cap(ad) < n {
			ad = make([]byte, n)
		}
		ad = ad[:n]
		if _, err := io.ReadFull(br, ad); err != nil {
			return nil, errZipBozuk
		}
		if _, err := br.Discard(ek); err != nil {
			return nil, errZipBozuk
		}
		s := string(ad)
		alt := strings.ToLower(strings.ReplaceAll(s, `\`, "/"))
		switch {
		case s == "AndroidManifest.xml":
			if !o.manifest {
				o.manifestGirdi = &zipGirdisi{yontem: le.Uint16(bas[10:]), crc: le.Uint32(bas[16:]), sikisik: int64(le.Uint32(bas[20:])),
					acik: int64(le.Uint32(bas[24:])), ofset: int64(le.Uint32(bas[42:]))}
			} else {
				o.manifestGirdi = nil
			}
			o.manifest = true
		case kokApk(s):
			o.apkler++
		case strings.HasPrefix(alt, "android/obb/") && !strings.HasSuffix(alt, "/"):
			o.obb = true
		case strings.HasPrefix(alt, "splits/") && strings.HasSuffix(alt, ".apk"):
			o.splits = true
		}
	}
	return o, nil
}

// Parca turleri.
const (
	parcaAna      = "ana"
	parcaAbi      = "abi"
	parcaYogunluk = "yogunluk"
	parcaDil      = "dil"
	parcaDiger    = "diger" // ozellik modulu ya da taninmayan config parcasi: alinmaz
)

// paketParcasi, parcali paketin kokundeki bir .apk girdisidir.
type paketParcasi struct {
	ad    string // paketteki adi (ParcaAdiGecerli)
	tur   string
	deger string // abi: armeabi_v7a; yogunluk: xhdpi; dil: tr
	dosya *zip.File
}

var (
	// ayarParcaDeseni: split_config.<x>.apk (APKM, SAI) ya da config.<x>.apk (XAPK).
	ayarParcaDeseni = regexp.MustCompile(`^(?:split_)?config\.([a-z0-9_]+)\.apk$`)
	abiTablosu      = map[string]bool{"armeabi_v7a": true, "arm64_v8a": true, "x86": true, "x86_64": true, "armeabi": true, "mips": true, "mips64": true, "riscv64": true}
	// yogunlukTablosu: Android yogunluk kovalari (dpi).
	yogunlukTablosu = map[string]int{"ldpi": 120, "mdpi": 160, "tvdpi": 213, "hdpi": 240, "xhdpi": 320, "xxhdpi": 480, "xxxhdpi": 640}
)

// parcaliPaketAc, parcali paketin kokundeki .apk girdilerini guvenlik
// denetimleriyle okur, ana APK'yi bulur (base.apk; yoksa XAPK manifest.json'da
// id "base"; o da yoksa config olmayan tek APK) ve parcalari siniflandirir.
func parcaliPaketAc(zr *zip.Reader) ([]*paketParcasi, *Hata) {
	gecersiz := func(bicim string, arg ...any) ([]*paketParcasi, *Hata) {
		return nil, hataYap(protokol.HataApkGecersiz, "parçalı paket: "+bicim, arg...)
	}
	if len(zr.File) > protokol.TvEnCokGirdi {
		return gecersiz("%d girdi içeriyor (en çok %d)", len(zr.File), protokol.TvEnCokGirdi)
	}
	var kok []*zip.File
	var manifestJSON *zip.File
	gorulen := map[string]bool{}
	for _, f := range zr.File {
		ad := f.Name
		if ad == "manifest.json" {
			manifestJSON = f
			continue
		}
		if !kokApk(ad) {
			continue // alt klasor, "..", mutlak yol ve diger dosyalar okunmaz
		}
		if !ParcaAdiGecerli(ad) {
			return gecersiz("parça adı geçersiz: %q (yalnız harf, rakam, . _ -)", kisa(ad, 80))
		}
		k := strings.ToLower(ad)
		if gorulen[k] {
			return gecersiz("aynı adlı iki parça var: %s", ad)
		}
		gorulen[k] = true
		if !f.Mode().IsRegular() {
			return gecersiz("%s düz dosya değil (simge bağlantı ya da klasör)", ad)
		}
		if f.Method != zip.Store && f.Method != zip.Deflate {
			return gecersiz("%s desteklenmeyen sıkıştırmayla (%d) saklanmış", ad, f.Method)
		}
		if f.UncompressedSize64 == 0 || f.UncompressedSize64 > protokol.TvEnCokApk {
			return gecersiz("%s açılınca %d bayt (1 bayt - %d MiB olmalı)", ad, f.UncompressedSize64, protokol.TvEnCokApk>>20)
		}
		if f.UncompressedSize64 > 1<<20 && f.CompressedSize64*100 < f.UncompressedSize64 {
			return gecersiz("%s olağandışı sıkıştırılmış (%d → %d bayt; zip bombası olabilir)", ad, f.CompressedSize64, f.UncompressedSize64)
		}
		kok = append(kok, f)
		if len(kok) > protokol.TvEnCokParca {
			return gecersiz("kökte %d'den çok .apk var", protokol.TvEnCokParca)
		}
	}
	if len(kok) == 0 {
		return gecersiz("kökte .apk parçası yok")
	}
	ana := ""
	for _, f := range kok {
		if strings.EqualFold(f.Name, "base.apk") {
			ana = f.Name
		}
	}
	if ana == "" && manifestJSON != nil {
		ana = xapkAnaParca(manifestJSON, gorulen)
	}
	var ayarsiz []string
	for _, f := range kok {
		if ayarParcaDeseni.FindStringSubmatch(strings.ToLower(f.Name)) == nil {
			ayarsiz = append(ayarsiz, f.Name)
		}
	}
	if ana == "" && len(ayarsiz) == 1 {
		ana = ayarsiz[0]
	}
	if ana == "" {
		return gecersiz("ana APK belirlenemedi (kökte base.apk yok; adaylar: %s)", kisa(strings.Join(ayarsiz, ", "), 200))
	}
	l := make([]*paketParcasi, 0, len(kok))
	for _, f := range kok {
		p := &paketParcasi{ad: f.Name, tur: parcaDiger, dosya: f}
		if f.Name == ana {
			p.tur = parcaAna
		} else if m := ayarParcaDeseni.FindStringSubmatch(strings.ToLower(f.Name)); m != nil {
			q := m[1]
			switch {
			case abiTablosu[q]:
				p.tur, p.deger = parcaAbi, q
			case yogunlukTablosu[q] > 0:
				p.tur, p.deger = parcaYogunluk, q
			case dilKoduDeseni.MatchString(q):
				p.tur, p.deger = parcaDil, q
			}
		}
		l = append(l, p)
	}
	// Ana APK once; digerleri ad sirasiyla.
	sort.SliceStable(l, func(i, j int) bool {
		if (l[i].tur == parcaAna) != (l[j].tur == parcaAna) {
			return l[i].tur == parcaAna
		}
		return l[i].ad < l[j].ad
	})
	return l, nil
}

// xapkAnaParca, XAPK manifest.json'unda id'si "base" olan parcanin adidir
// (yoksa, okunamazsa ya da paketin kokunde yoksa "").
func xapkAnaParca(f *zip.File, kokteki map[string]bool) string {
	if f.UncompressedSize64 > 1<<20 {
		return ""
	}
	r, err := f.Open()
	if err != nil {
		return ""
	}
	defer r.Close()
	var m struct {
		SplitApks []struct {
			File string `json:"file"`
			ID   string `json:"id"`
		} `json:"split_apks"`
	}
	if json.NewDecoder(io.LimitReader(r, 1<<20)).Decode(&m) != nil {
		return ""
	}
	for _, s := range m.SplitApks {
		if s.ID == "base" && kokApk(s.File) && kokteki[strings.ToLower(s.File)] {
			return s.File
		}
	}
	return ""
}

// parcaSecimi, cihaza gore secilen parcalardir (ilki ana APK).
type parcaSecimi struct {
	secilen []*paketParcasi
	atlanan []string // taninmayan, alinmayan parcalar
	notlar  []string
}

// abiDuzle, cihazin ABI adini parca bicimine cevirir (armeabi-v7a -> armeabi_v7a).
func abiDuzle(s string) string { return strings.ReplaceAll(strings.ToLower(s), "-", "_") }

// parcaSec, cihaza uyan parcalari secer: ana APK; cihazin ABI listesindeki
// sirayla ilk uyan islemci parcasi (pakette islemci parcasi var ama hicbiri
// uymuyorsa islemci_uyumsuz); ekran yogunluguna esit, yoksa bir ustteki
// (ustte yoksa en buyuk) yogunluk parcasi; dil parcalari (diller bossa
// cihazin dili ve en; [hepsi]: tumu). Taninmayan parcalar (ozellik
// modulleri, bilinmeyen config parcalari) alinmaz, atlanan'da listelenir.
func parcaSec(parcalar []*paketParcasi, c cihazOzellikleri, diller []string) (*parcaSecimi, *Hata) {
	s := &parcaSecimi{}
	var abiler, yogunluklar []*paketParcasi
	dilParcasi := map[string]*paketParcasi{}
	var dilSirasi []string
	for _, p := range parcalar {
		switch p.tur {
		case parcaAna:
			s.secilen = append([]*paketParcasi{p}, s.secilen...)
		case parcaAbi:
			abiler = append(abiler, p)
		case parcaYogunluk:
			yogunluklar = append(yogunluklar, p)
		case parcaDil:
			dilParcasi[p.deger] = p
			dilSirasi = append(dilSirasi, p.deger)
		default:
			s.atlanan = append(s.atlanan, p.ad)
		}
	}
	if len(s.secilen) == 0 {
		return nil, hataYap(protokol.HataApkGecersiz, "parçalı paket: ana APK yok")
	}
	if len(abiler) > 0 {
		var sec *paketParcasi
		for _, a := range c.abiler {
			for _, p := range abiler {
				if p.deger == abiDuzle(a) {
					sec = p
					break
				}
			}
			if sec != nil {
				break
			}
		}
		if sec == nil {
			var paketteki []string
			for _, p := range abiler {
				paketteki = append(paketteki, p.deger)
			}
			cihaz := strings.Join(c.abiler, ", ")
			if cihaz == "" {
				cihaz = "işlemci türü okunamadı"
			}
			return nil, hataYap(protokol.HataIslemciUyumsuz, "paket bu cihazın işlemcisi için parça içermiyor (cihaz %s; pakette %s); kurulmadı", cihaz, strings.Join(paketteki, ", "))
		}
		s.secilen = append(s.secilen, sec)
	}
	if len(yogunluklar) > 0 {
		dpi := c.yogunluk
		if dpi <= 0 {
			dpi = 320
			s.notlar = append(s.notlar, "ekran yoğunluğu okunamadı; xhdpi (320) varsayıldı")
		}
		sort.Slice(yogunluklar, func(i, j int) bool {
			return yogunlukTablosu[yogunluklar[i].deger] < yogunlukTablosu[yogunluklar[j].deger]
		})
		sec := yogunluklar[len(yogunluklar)-1] // ustte yoksa en buyuk
		for _, p := range yogunluklar {
			if yogunlukTablosu[p.deger] >= dpi {
				sec = p
				break
			}
		}
		s.secilen = append(s.secilen, sec)
	}
	istenen := diller
	hepsi := len(diller) == 1 && diller[0] == protokol.TvDillerHepsi
	if len(diller) == 0 {
		istenen = nil
		if c.dil != "" {
			istenen = append(istenen, c.dil)
		}
		if c.dil != "en" {
			istenen = append(istenen, "en")
		}
	}
	if hepsi {
		istenen = dilSirasi
	}
	var yok []string
	for _, d := range istenen {
		if p := dilParcasi[d]; p != nil {
			s.secilen = append(s.secilen, p)
			delete(dilParcasi, d)
		} else if len(diller) > 0 && !hepsi && len(dilSirasi) > 0 {
			yok = append(yok, d)
		}
	}
	if len(yok) > 0 {
		s.notlar = append(s.notlar, "pakette dil parçası yok: "+strings.Join(yok, ", "))
	}
	return s, nil
}

// parcaCikar, parcayi zip'ten gecici dosyaya acar. Okunan bayt bildirilen
// acilmis boyutla sinirlidir (archive/zip ayrica boyutu ve CRC-32'yi denetler).
func parcaCikar(p *paketParcasi, dizin string) (string, int64, error) {
	r, err := p.dosya.Open()
	if err != nil {
		return "", 0, err
	}
	defer r.Close()
	f, err := os.CreateTemp(dizin, "maestro-parca-*.apk")
	if err != nil {
		return "", 0, err
	}
	yol := f.Name()
	beklenen := int64(p.dosya.UncompressedSize64)
	n, err := io.Copy(f, io.LimitReader(r, beklenen+1))
	if err == nil && n != beklenen {
		err = fmt.Errorf("açılan boyut tutmadı (%d / %d bayt)", n, beklenen)
	}
	if cerr := f.Close(); err == nil {
		err = cerr
	}
	if err != nil {
		_ = os.Remove(yol)
		return "", 0, err
	}
	return yol, n, nil
}

// dosyaImzasi, diskteki APK'nin imza sertifikasi ozetidir (apkImzasi).
func dosyaImzasi(yol string) (string, error) {
	f, err := os.Open(yol)
	if err != nil {
		return "", err
	}
	defer f.Close()
	b, err := f.Stat()
	if err != nil {
		return "", err
	}
	return apkImzasi(f, b.Size())
}

// parcaImzalari, parcalarin imza sonuclarini birlestirir: hepsi ayni ozeti
// tasimali (s.Imza); hicbiri okunamadiysa s.ImzaOkunamadi; bir kismi
// okunamadi ya da ozetler farkliysa imza_uyusmuyor.
func parcaImzalari(adlar, ozetler []string, hatalar []error, s *protokol.TvSonuc) *Hata {
	okunan := ""
	farkli := false
	okunamayan := 0
	for i := range adlar {
		if hatalar[i] != nil {
			okunamayan++
			continue
		}
		if okunan == "" {
			okunan = ozetler[i]
		} else if ozetler[i] != okunan {
			farkli = true
		}
	}
	if okunamayan == len(adlar) {
		s.ImzaOkunamadi = imzaHatasiMetni(hatalar[0])
		if len(adlar) > 1 {
			s.ImzaOkunamadi = adlar[0] + ": " + s.ImzaOkunamadi
		}
		return nil
	}
	if okunamayan == 0 && !farkli {
		s.Imza = okunan
		return nil
	}
	var l []string
	for i, ad := range adlar {
		if hatalar[i] != nil {
			l = append(l, ad+": okunamadı ("+imzaHatasiMetni(hatalar[i])+")")
		} else {
			l = append(l, ad+": "+ozetler[i][:16]+"…")
		}
	}
	return hataYap(protokol.HataImzaUyusmuyor, "parçaların imza sertifikaları aynı değil; kurulmadı (%s)", kisa(strings.Join(l, "; "), 600))
}

// imzaDenetle, beklenen sertifika verildiyse sonuctaki ozetle karsilastirir.
func imzaDenetle(beklenen string, s *protokol.TvSonuc) *Hata {
	switch {
	case beklenen == "":
		return nil
	case s.Imza == "":
		return hataYap(protokol.HataImzaUyusmuyor, "imza sertifikası okunamadı (%s); --imza verildiği için kurulmadı", s.ImzaOkunamadi)
	case s.Imza != beklenen:
		return hataYap(protokol.HataImzaUyusmuyor, "imza sertifikası beklenenle tutmuyor (paket %s, beklenen %s); kurulmadı", s.Imza, beklenen)
	}
	return nil
}

// imzaHatasiMetni, okuma hatasinin sonuca yazilan kisa metnidir.
func imzaHatasiMetni(err error) string {
	var ch *cokSertifikaHatasi
	if errors.As(err, &ch) {
		return ch.Error()
	}
	return kisa(err.Error(), 160)
}
