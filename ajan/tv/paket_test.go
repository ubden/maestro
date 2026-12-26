package tv

import (
	"archive/zip"
	"bytes"
	"errors"
	"hash/crc32"
	"io/fs"
	"os"
	"strings"
	"testing"

	"github.com/ubden/maestro/protokol"
)

// ham, zip girdisini dogrudan (CreateRaw: baslik degerleri oldugu gibi) yazar.
type ham struct {
	ad   string
	veri []byte
	kip  fs.FileMode // 0: duz dosya
	// bildirilen acilmis boyut (0: gercek)
	acilmis uint64
}

func hamZip(t *testing.T, girdiler ...ham) *zip.Reader {
	t.Helper()
	var b bytes.Buffer
	w := zip.NewWriter(&b)
	for _, g := range girdiler {
		h := &zip.FileHeader{Name: g.ad, Method: zip.Store, CRC32: crc32.ChecksumIEEE(g.veri), CompressedSize64: uint64(len(g.veri)), UncompressedSize64: uint64(len(g.veri))}
		if g.acilmis != 0 {
			h.UncompressedSize64 = g.acilmis
		}
		if g.kip != 0 {
			h.SetMode(g.kip)
		}
		f, err := w.CreateRaw(h)
		if err != nil {
			t.Fatal(err)
		}
		_, _ = f.Write(g.veri)
	}
	if err := w.Close(); err != nil {
		t.Fatal(err)
	}
	zr, err := zip.NewReader(bytes.NewReader(b.Bytes()), int64(b.Len()))
	if err != nil && !errors.Is(err, zip.ErrInsecurePath) {
		t.Fatal(err)
	}
	return zr
}

func paketAc(t *testing.T, girdiler map[string][]byte) ([]*paketParcasi, *Hata) {
	t.Helper()
	z := SahtePaket(girdiler)
	zr, err := zip.NewReader(bytes.NewReader(z), int64(len(z)))
	if err != nil && !errors.Is(err, zip.ErrInsecurePath) {
		t.Fatal(err)
	}
	return parcaliPaketAc(zr)
}

// apkmGirdileri, gercek GeForce NOW .apkm'sinin yerlesimidir (kucultulmus).
func apkmGirdileri() map[string][]byte {
	g := map[string][]byte{
		"info.json": []byte(`{"pname":"com.ornek.yeni"}`), "icon.png": []byte("png"), "APKM_installer.url": []byte("[InternetShortcut]"),
		"META-INF/MANIFEST.MF": []byte("Manifest-Version: 1.0"), "base.apk": SahteApk("base", sertA),
	}
	for _, q := range []string{"arm64_v8a", "armeabi_v7a", "ldpi", "mdpi", "tvdpi", "hdpi", "xhdpi", "xxhdpi", "xxxhdpi", "tr", "en", "de", "fr"} {
		g["split_config."+q+".apk"] = SahteApk(q, sertA)
	}
	g["split_ozellik_modulu.apk"] = SahteApk("ozellik", sertA)
	g["split_config.astc.apk"] = SahteApk("astc", sertA) // doku sikistirma: taninmaz
	return g
}

func adlarOf(l []*paketParcasi) string {
	var s []string
	for _, p := range l {
		s = append(s, p.ad)
	}
	return strings.Join(s, ",")
}

func TestZipOzeti(t *testing.T) {
	oku := func(b []byte) *zipOzeti {
		t.Helper()
		o, err := zipOzetiOku(bytes.NewReader(b), int64(len(b)))
		if err != nil {
			t.Fatal(err)
		}
		return o
	}
	if o := oku(SahteApk("x", sertA)); !o.manifest || o.apkler != 0 || o.girdi != 2 {
		t.Fatalf("tek APK: %+v", o)
	}
	if o := oku(SahtePaket(apkmGirdileri())); o.manifest || o.apkler != 16 || o.girdi != 20 || o.obb || o.splits {
		t.Fatalf("apkm: %+v", o)
	}
	o := oku(SahtePaket(map[string][]byte{"com.x.apk": []byte("a"), "Android/obb/com.x/main.1.com.x.obb": []byte("o"), "manifest.json": []byte("{}")}))
	if o.apkler != 1 || !o.obb {
		t.Fatalf("xapk: %+v", o)
	}
	if o := oku(SahtePaket(map[string][]byte{"toc.pb": []byte("t"), "splits/base-master.apk": []byte("a")})); o.apkler != 0 || !o.splits || o.manifest {
		t.Fatalf("bundletool apks: %+v", o)
	}
	if _, err := zipOzetiOku(bytes.NewReader([]byte("PK\x03\x04bozuk")), 10); err == nil {
		t.Fatal("bozuk zip")
	}
}

func TestParcaliPaketAc(t *testing.T) {
	l, h := paketAc(t, apkmGirdileri())
	if h != nil {
		t.Fatal(h)
	}
	turler := map[string]string{}
	for _, p := range l {
		turler[p.ad] = p.tur + ":" + p.deger
	}
	if l[0].ad != "base.apk" || len(l) != 16 {
		t.Fatalf("sıra: %s", adlarOf(l))
	}
	for ad, bek := range map[string]string{"base.apk": "ana:", "split_config.armeabi_v7a.apk": "abi:armeabi_v7a", "split_config.xhdpi.apk": "yogunluk:xhdpi",
		"split_config.tvdpi.apk": "yogunluk:tvdpi", "split_config.tr.apk": "dil:tr", "split_ozellik_modulu.apk": "diger:", "split_config.astc.apk": "diger:"} {
		if turler[ad] != bek {
			t.Fatalf("%s: %q (beklenen %q)", ad, turler[ad], bek)
		}
	}
	// XAPK: ana APK manifest.json'dan; config.<x>.apk adlari
	xapk := map[string][]byte{"com.ornek.yeni.apk": []byte("a"), "ozellik.apk": []byte("b"), "config.armeabi_v7a.apk": []byte("c"), "config.en.apk": []byte("d"),
		"manifest.json": []byte(`{"package_name":"com.ornek.yeni","split_apks":[{"file":"com.ornek.yeni.apk","id":"base"},{"file":"ozellik.apk","id":"ozellik"}]}`)}
	if l, h = paketAc(t, xapk); h != nil || l[0].ad != "com.ornek.yeni.apk" || l[0].tur != parcaAna {
		t.Fatalf("xapk: %v %s", h, adlarOf(l))
	}
	// manifest.json yoksa: config olmayan tek APK ana sayilir
	delete(xapk, "manifest.json")
	delete(xapk, "ozellik.apk")
	if l, h = paketAc(t, xapk); h != nil || l[0].ad != "com.ornek.yeni.apk" {
		t.Fatalf("manifest'siz xapk: %v %s", h, adlarOf(l))
	}
	// alt klasor, "..", mutlak yol okunmaz
	if l, h = paketAc(t, map[string][]byte{"base.apk": []byte("a"), "alt/base2.apk": []byte("x"), "../kacak.apk": []byte("x"), "/mutlak.apk": []byte("x"),
		`ters\bolu.apk`: []byte("x"), "Android/obb/x.obb": []byte("o")}); h != nil || adlarOf(l) != "base.apk" {
		t.Fatalf("kök dışı: %v %s", h, adlarOf(l))
	}

	kotu := map[string]map[string][]byte{
		"ana APK yok (iki aday)":       {"a.apk": []byte("a"), "b.apk": []byte("b"), "split_config.en.apk": []byte("c")},
		"yalnız config parçaları":      {"split_config.en.apk": []byte("c")},
		"kökte .apk yok":               {"info.json": []byte("{}")},
		"ad - ile başlıyor":            {"base.apk": []byte("a"), "-S.apk": []byte("b")},
		"adda boşluk":                  {"base.apk": []byte("a"), "split config.apk": []byte("b")},
		"adda tırnak":                  {"base.apk": []byte("a"), "x'y.apk": []byte("b")},
		"Türkçe harf":                  {"base.apk": []byte("a"), "çeviri.apk": []byte("b")},
		"büyük/küçük harf yinelenmesi": {"base.apk": []byte("a"), "BASE.apk": []byte("b")},
		"boş parça":                    {"base.apk": nil},
	}
	for ad, g := range kotu {
		if _, h := paketAc(t, g); h == nil || h.Kod != protokol.HataApkGecersiz {
			t.Fatalf("%s: kabul edildi (%v)", ad, h)
		}
	}
	// manifest.json'daki "base" kokte yoksa yok sayilir
	if _, h := paketAc(t, map[string][]byte{"a.apk": []byte("a"), "b.apk": []byte("b"),
		"manifest.json": []byte(`{"split_apks":[{"file":"../c.apk","id":"base"}]}`)}); h == nil {
		t.Fatal("kök dışını gösteren manifest.json")
	}
}

func TestZipGuvenligi(t *testing.T) {
	ac := func(girdiler ...ham) *Hata {
		t.Helper()
		_, h := parcaliPaketAc(hamZip(t, girdiler...))
		return h
	}
	base := ham{ad: "base.apk", veri: []byte("PK\x03\x04base")}
	if h := ac(base, ham{ad: "split_config.en.apk", veri: []byte("../../etc/passwd"), kip: fs.ModeSymlink | 0o777}); h == nil || !strings.Contains(h.Ileti, "düz dosya değil") {
		t.Fatalf("simge bağlantı: %v", h)
	}
	if h := ac(base, ham{ad: "split_config.en.apk", veri: []byte("x"), acilmis: protokol.TvEnCokApk + 1}); h == nil || !strings.Contains(h.Ileti, "açılınca") {
		t.Fatalf("ölçüsüz boyut: %v", h)
	}
	if h := ac(base, ham{ad: "split_config.en.apk", veri: []byte("x"), acilmis: 50 << 20}); h == nil || !strings.Contains(h.Ileti, "zip bombası") {
		t.Fatalf("zip bombası (oran): %v", h)
	}
	// gercek bomba: 4 MiB sifir, sikistirilmis birkac KiB
	bomba := SahtePaket(map[string][]byte{"base.apk": []byte("a"), "split_config.en.apk": make([]byte, 4<<20)})
	zr, _ := zip.NewReader(bytes.NewReader(bomba), int64(len(bomba)))
	if _, h := parcaliPaketAc(zr); h == nil || !strings.Contains(h.Ileti, "zip bombası") {
		t.Fatalf("sıkıştırılmış bomba: %v", h)
	}
	// girdi sayisi siniri
	var cok []ham
	cok = append(cok, base)
	for i := 0; i < protokol.TvEnCokParca; i++ {
		cok = append(cok, ham{ad: "split_" + strings.Repeat("x", 1) + string(rune('a'+i%26)) + strings.Repeat("y", i/26) + ".apk", veri: []byte("p")})
	}
	if h := ac(cok...); h == nil || !strings.Contains(h.Ileti, "kökte") {
		t.Fatalf("parça sayısı: %v", h)
	}
	// bildirilenden uzun icerik: acarken yakalanir (LimitReader + archive/zip)
	zr = hamZip(t, base, ham{ad: "split_config.en.apk", veri: bytes.Repeat([]byte("z"), 100), acilmis: 50})
	l, h := parcaliPaketAc(zr)
	if h != nil {
		t.Fatal(h)
	}
	dizin := t.TempDir()
	for _, p := range l {
		_, _, err := parcaCikar(p, dizin)
		if p.ad == "split_config.en.apk" && err == nil {
			t.Fatal("bildirilenden uzun parça açıldı")
		}
		if p.ad == "base.apk" && err != nil {
			t.Fatal(err)
		}
	}
	if g, _ := os.ReadDir(dizin); len(g) != 1 {
		t.Fatalf("başarısız açmada geçici dosya kaldı: %d", len(g))
	}
}

func TestParcaSec(t *testing.T) {
	l, h := paketAc(t, apkmGirdileri())
	if h != nil {
		t.Fatal(h)
	}
	salon := cihazOzellikleri{abiler: []string{"armeabi-v7a", "armeabi"}, sdk: 30, dil: "tr", yogunluk: 320}
	sec := func(c cihazOzellikleri, diller ...string) (string, *parcaSecimi) {
		t.Helper()
		s, h := parcaSec(l, c, diller)
		if h != nil {
			t.Fatalf("%+v: %v", c, h)
		}
		return adlarOf(s.secilen), s
	}
	ile := func(c cihazOzellikleri, f func(*cihazOzellikleri)) cihazOzellikleri { f(&c); return c }
	for ad, d := range map[string]struct {
		c      cihazOzellikleri
		diller []string
		bek    string
	}{
		"salon (32 bit, xhdpi, tr)":     {salon, nil, "base.apk,split_config.armeabi_v7a.apk,split_config.xhdpi.apk,split_config.tr.apk,split_config.en.apk"},
		"64 bit":                        {ile(salon, func(c *cihazOzellikleri) { c.abiler = []string{"arm64-v8a", "armeabi-v7a", "armeabi"} }), nil, "base.apk,split_config.arm64_v8a.apk,split_config.xhdpi.apk,split_config.tr.apk,split_config.en.apk"},
		"280 dpi: bir üst kova (xhdpi)": {ile(salon, func(c *cihazOzellikleri) { c.yogunluk = 280 }), nil, "base.apk,split_config.armeabi_v7a.apk,split_config.xhdpi.apk,split_config.tr.apk,split_config.en.apk"},
		"213 dpi: tvdpi":                {ile(salon, func(c *cihazOzellikleri) { c.yogunluk = 213 }), nil, "base.apk,split_config.armeabi_v7a.apk,split_config.tvdpi.apk,split_config.tr.apk,split_config.en.apk"},
		"480 dpi: xxhdpi":               {ile(salon, func(c *cihazOzellikleri) { c.yogunluk = 480 }), nil, "base.apk,split_config.armeabi_v7a.apk,split_config.xxhdpi.apk,split_config.tr.apk,split_config.en.apk"},
		"700 dpi: en büyük":             {ile(salon, func(c *cihazOzellikleri) { c.yogunluk = 700 }), nil, "base.apk,split_config.armeabi_v7a.apk,split_config.xxxhdpi.apk,split_config.tr.apk,split_config.en.apk"},
		"100 dpi: ldpi":                 {ile(salon, func(c *cihazOzellikleri) { c.yogunluk = 100 }), nil, "base.apk,split_config.armeabi_v7a.apk,split_config.ldpi.apk,split_config.tr.apk,split_config.en.apk"},
		"İngilizce televizyon":          {ile(salon, func(c *cihazOzellikleri) { c.dil = "en" }), nil, "base.apk,split_config.armeabi_v7a.apk,split_config.xhdpi.apk,split_config.en.apk"},
		"dil okunamadı":                 {ile(salon, func(c *cihazOzellikleri) { c.dil = "" }), nil, "base.apk,split_config.armeabi_v7a.apk,split_config.xhdpi.apk,split_config.en.apk"},
		"pakette olmayan dil (ja)":      {ile(salon, func(c *cihazOzellikleri) { c.dil = "ja" }), nil, "base.apk,split_config.armeabi_v7a.apk,split_config.xhdpi.apk,split_config.en.apk"},
		"--diller de,tr":                {salon, []string{"de", "tr"}, "base.apk,split_config.armeabi_v7a.apk,split_config.xhdpi.apk,split_config.de.apk,split_config.tr.apk"},
		"--diller hepsi (paket sırası)": {salon, []string{"hepsi"}, "base.apk,split_config.armeabi_v7a.apk,split_config.xhdpi.apk,split_config.de.apk,split_config.en.apk,split_config.fr.apk,split_config.tr.apk"},
	} {
		if g, _ := sec(d.c, d.diller...); g != d.bek {
			t.Fatalf("%s:\n  %s\n  beklenen %s", ad, g, d.bek)
		}
	}
	_, s := sec(salon)
	if strings.Join(s.atlanan, ",") != "split_config.astc.apk,split_ozellik_modulu.apk" || len(s.notlar) != 0 {
		t.Fatalf("atlanan/not: %v %v", s.atlanan, s.notlar)
	}
	if g, s := sec(ile(salon, func(c *cihazOzellikleri) { c.yogunluk = 0 })); !strings.Contains(g, "xhdpi") || len(s.notlar) != 1 || !strings.Contains(s.notlar[0], "yoğunluğu okunamadı") {
		t.Fatalf("yoğunluk yok: %s %v", g, s.notlar)
	}
	if _, s := sec(salon, "tr", "ja"); len(s.notlar) != 1 || !strings.Contains(s.notlar[0], "dil parçası yok: ja") {
		t.Fatalf("eksik dil notu: %v", s.notlar)
	}

	// islemci: pakette yalniz arm64 var, televizyon 32 bit
	yalniz64 := apkmGirdileri()
	delete(yalniz64, "split_config.armeabi_v7a.apk")
	l64, _ := paketAc(t, yalniz64)
	_, h = parcaSec(l64, salon, nil)
	if h == nil || h.Kod != protokol.HataIslemciUyumsuz || !strings.Contains(h.Ileti, "paket bu cihazın işlemcisi için parça içermiyor (cihaz armeabi-v7a, armeabi; pakette arm64_v8a)") {
		t.Fatalf("işlemci: %v", h)
	}
	if _, h = parcaSec(l64, cihazOzellikleri{}, nil); h == nil || h.Kod != protokol.HataIslemciUyumsuz || !strings.Contains(h.Ileti, "okunamadı") {
		t.Fatalf("ABI okunamadı: %v", h)
	}
	// islemci parcasi olmayan paket (yalniz Java): ABI denetlenmez
	saf, _ := paketAc(t, map[string][]byte{"base.apk": []byte("a"), "split_config.mdpi.apk": []byte("b"), "split_config.hdpi.apk": []byte("c")})
	if s, h := parcaSec(saf, cihazOzellikleri{yogunluk: 320}, nil); h != nil || adlarOf(s.secilen) != "base.apk,split_config.hdpi.apk" {
		t.Fatalf("ABI'siz, üstte kova yok: %v %v", h, s)
	}
}

func TestCihazOzellikleriVePm(t *testing.T) {
	// Gercek cihaz degerleri (Fire OS 8.1.8.6).
	c := cihazOzellikleriCoz([]byte("ro.product.cpu.abilist=armeabi-v7a,armeabi\nro.product.cpu.abi=armeabi-v7a\nro.build.version.sdk=30\npersist.sys.locale=tr-TR\nro.product.locale=en-US\npersist.sys.language=\nPhysical density: 320\n"))
	if strings.Join(c.abiler, ",") != "armeabi-v7a,armeabi" || c.sdk != 30 || c.dil != "tr" || c.yogunluk != 320 {
		t.Fatalf("%+v", c)
	}
	c = cihazOzellikleriCoz([]byte("ro.product.cpu.abilist=\nro.product.cpu.abi=arm64-v8a\nro.build.version.sdk=x\npersist.sys.locale=\nro.product.locale=de_DE\nPhysical density: 320\nOverride density: 280\n"))
	if strings.Join(c.abiler, ",") != "arm64-v8a" || c.sdk != 0 || c.dil != "de" || c.yogunluk != 280 {
		t.Fatalf("yedekler ve Override: %+v", c)
	}
	if c = cihazOzellikleriCoz([]byte("ro.product.cpu.abilist=arm;reboot,../x\n")); len(c.abiler) != 0 {
		t.Fatalf("geçersiz ABI: %+v", c)
	}

	if n, ok := oturumNoCoz([]byte("Success: created install session [531217093]\n")); !ok || n != 531217093 {
		t.Fatal(n, ok)
	}
	for _, kotu := range []string{"", "Failure [x]", "Success: created install session []", "Success: created install session [12a]", "Success: created install session [0]",
		"Success: created install session [99999999999]", "Error: Success: created install session [5]"} {
		if _, ok := oturumNoCoz([]byte(kotu)); ok {
			t.Fatalf("%q kabul edildi", kotu)
		}
	}
	if k := KomutOturumYaz(531217093, "split_config.xhdpi.apk", "/data/local/tmp/maestro-0123456789abcdef.apk"); k != "pm install-write 531217093 'split_config.xhdpi.apk' '/data/local/tmp/maestro-0123456789abcdef.apk'" {
		t.Fatal(k)
	}
	if KomutOturumBitir(7) != "pm install-commit 7" || KomutOturumIptal(7) != "pm install-abandon 7" {
		t.Fatal("oturum komutları")
	}
	for ad, bek := range map[string]bool{"base.apk": true, "split_config.armeabi_v7a.apk": true, "com.x-1.apk": true, "-S.apk": false, ".apk": false, "a b.apk": false,
		"a'b.apk": false, "a/b.apk": false, "base.APK": false, "base.apk\n": false} {
		if ParcaAdiGecerli(ad) != bek {
			t.Fatalf("%q: %v olmalı", ad, bek)
		}
	}

	// Gercek cihazin pm satiri (GeForce NOW Android 12L paketi).
	gercek := "Failure [INSTALL_FAILED_OLDER_SDK: Failed parse during installPackageLI: /data/app/vmdl531217093.tmp/base.apk (at Binary XML file line #17): Requires newer sdk version #32 (current version is #30)]"
	if pmSatiri([]byte(gercek+"\n")) != gercek {
		t.Fatal("ham satır kısaltıldı")
	}
	salon := cihazOzellikleri{abiler: []string{"armeabi-v7a", "armeabi"}, sdk: 30}
	if a := pmHatasiAcikla(gercek, salon); !strings.Contains(a, "paket daha yeni bir Android istiyor (cihaz SDK 30)") || !strings.Contains(a, "32") {
		t.Fatal(a)
	}
	if h := kurulumHatasi(gercek, salon); h.Kod != protokol.HataKurulumBasarisiz || !strings.Contains(h.Ileti, "(cihaz SDK 30)") || !strings.Contains(h.Ileti, gercek) {
		t.Fatal(h)
	}
	for satir, bek := range map[string]string{
		"Failure [INSTALL_FAILED_UPDATE_INCOMPATIBLE: Package com.x signatures do not match previously installed version; ignoring!]": "kurulu sürüm başka imzayla imzalı; önce kaldırılmalı (kullanıcıya sorun)",
		"Failure [INSTALL_FAILED_NO_MATCHING_ABIS: Failed to extract native libraries, res=-113]":                                     "işlemcisine uymuyor (cihaz armeabi-v7a, armeabi)",
		"Failure [INSTALL_FAILED_VERSION_DOWNGRADE]":                                                                                  "eski sürüm",
		"Failure [INSTALL_FAILED_INSUFFICIENT_STORAGE]":                                                                               "boş yer yok",
		"Failure [INSTALL_FAILED_MISSING_SPLIT: Missing split for com.x]":                                                             "gerekli bir parçası eksik",
		"Failure [INSTALL_PARSE_FAILED_NO_CERTIFICATES: no certs]":                                                                    "imza doğrulanamadı",
		"Failure [INSTALL_PARSE_FAILED_MANIFEST_MALFORMED: x]":                                                                        "paket çözümlenemedi",
		"Failure [INSTALL_FAILED_INTERNAL_ERROR]":                                                                                     "",
		"Success": "",
	} {
		if a := pmHatasiAcikla(satir, salon); (bek == "" && a != "") || !strings.Contains(a, bek) {
			t.Fatalf("%s: %q", satir, a)
		}
	}
	// SDK bilinmiyorsa yazilmaz
	if a := pmHatasiAcikla("Failure [INSTALL_FAILED_OLDER_SDK]", cihazOzellikleri{}); a != "paket daha yeni bir Android istiyor" {
		t.Fatal(a)
	}
}

func TestKurArgumanlari(t *testing.T) {
	for g, bek := range map[string]string{
		"1473f8f59ab9385e5d607ea51c8f122e2c44251bf5a2f5232c456405fcf9481d":                                  "1473f8f59ab9385e5d607ea51c8f122e2c44251bf5a2f5232c456405fcf9481d",
		" 14:73:F8:F5:9A:B9:38:5E:5D:60:7E:A5:1C:8F:12:2E:2C:44:25:1B:F5:A2:F5:23:2C:45:64:05:FC:F9:48:1D ": "1473f8f59ab9385e5d607ea51c8f122e2c44251bf5a2f5232c456405fcf9481d",
	} {
		if v, ok := protokol.TvImzaDuzle(g); !ok || v != bek {
			t.Fatalf("%q: %q %v", g, v, ok)
		}
	}
	for _, kotu := range []string{"", "abc", strings.Repeat("g", 64), strings.Repeat("a", 63), strings.Repeat("a", 65), strings.Repeat("a", 62) + "';"} {
		if _, ok := protokol.TvImzaDuzle(kotu); ok {
			t.Fatalf("%q kabul edildi", kotu)
		}
	}
	if d, ok := protokol.TvDilleriDuzle([]string{"TR", " en", "tr", ""}); !ok || strings.Join(d, ",") != "tr,en" {
		t.Fatal(d, ok)
	}
	if d, ok := protokol.TvDilleriDuzle([]string{"Hepsi"}); !ok || len(d) != 1 || d[0] != protokol.TvDillerHepsi {
		t.Fatal(d, ok)
	}
	for _, kotu := range [][]string{{"hepsi", "tr"}, {"türkçe"}, {"t"}, {"tr;x"}, {"zh-CN"}, strings.Split("aa,ab,ac,ad,ae,af,ag,ah,ai,aj,ak,al,am,an,ao,ap,aq,ar,as,at,au", ",")} {
		if _, ok := protokol.TvDilleriDuzle(kotu); ok {
			t.Fatalf("%q kabul edildi", kotu)
		}
	}
	for ad, bek := range map[string]bool{"a.apk": true, "GeForce NOW.apkm": true, "x.XAPK": true, "y.apks": true, ".apk": false, "a.zip": false, "a.apk.txt": false} {
		if protokol.TvKurUzantisiGecerli(ad) != bek {
			t.Fatalf("%q: %v olmalı", ad, bek)
		}
	}
	if protokol.TvParcaliUzanti("a.apk") || !protokol.TvParcaliUzanti("a.apkm") {
		t.Fatal("parçalı uzantı")
	}
}
