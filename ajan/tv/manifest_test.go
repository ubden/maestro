package tv

import (
	"archive/zip"
	"bytes"
	"encoding/binary"
	"errors"
	"math/rand"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestAxmlPaketi(t *testing.T) {
	for _, d := range []struct {
		ad             string
		utf8, hamDeger bool
	}{{"UTF-8 (aapt2)", true, true}, {"UTF-16 (aapt)", false, true}, {"yalnız tipli değer", true, false}, {"UTF-16 yalnız tipli değer", false, false}} {
		if p, err := axmlPaketi(SahteManifest("com.nvidia.geforcenow", d.utf8, d.hamDeger)); err != nil || p != "com.nvidia.geforcenow" {
			t.Fatalf("%s: %q %v", d.ad, p, err)
		}
	}
	// kok oge manifest degilse okunmaz
	m := SahteManifest("a.b", true, true)
	bozuk := bytes.Replace(m, []byte("manifest"), []byte("manifesx"), 1)
	if _, err := axmlPaketi(bozuk); !errors.Is(err, errAxml) {
		t.Fatalf("kök öğe: %v", err)
	}
	// package ozniteligi ad alanli ise (android:package) sayilmaz
	nsli := append([]byte(nil), m...)
	i := bytes.Index(nsli, binary.LittleEndian.AppendUint32(binary.LittleEndian.AppendUint32(binary.LittleEndian.AppendUint32(nil, 0xffffffff), 1), 3))
	if i < 0 {
		t.Fatal("öznitelik bulunamadı")
	}
	binary.LittleEndian.PutUint32(nsli[i:], 5)
	if _, err := axmlPaketi(nsli); !errors.Is(err, errAxml) {
		t.Fatalf("ad alanlı package: %v", err)
	}
	for _, kotu := range [][]byte{nil, []byte("sahte-manifest base"), []byte("<?xml version=\"1.0\"?><manifest package=\"a.b\"/>"), m[:8], m[:40]} {
		if _, err := axmlPaketi(kotu); err == nil {
			t.Fatalf("%q kabul edildi", kotu)
		}
	}
	// kesilmis ve bozulmus girdiler panik yapmaz
	for n := 0; n < len(m); n++ {
		_, _ = axmlPaketi(m[:n])
	}
	r := rand.New(rand.NewSource(1))
	for k := 0; k < 3000; k++ {
		b := append([]byte(nil), m...)
		for j := 0; j < 1+r.Intn(4); j++ {
			b[r.Intn(len(b))] = byte(r.Intn(256))
		}
		_, _ = axmlPaketi(b)
		x := SahteManifest(strings.Repeat("a", r.Intn(200)), k%2 == 0, k%3 == 0)
		_, _ = axmlPaketi(x[:r.Intn(len(x)+1)])
	}
}

func TestManifestPaketi(t *testing.T) {
	oku := func(apk []byte) (string, error) {
		oz, err := zipOzetiOku(bytes.NewReader(apk), int64(len(apk)))
		if err != nil {
			return "", err
		}
		return manifestPaketi(bytes.NewReader(apk), int64(len(apk)), oz)
	}
	// Deflate (sahteZip) ve imza blogu olan APK
	if p, err := oku(SahteApkPaketli("org.xbmc.kodi", "x", sertA)); err != nil || p != "org.xbmc.kodi" {
		t.Fatalf("deflate: %q %v", p, err)
	}
	// Store
	var b bytes.Buffer
	w := zip.NewWriter(&b)
	f, _ := w.CreateHeader(&zip.FileHeader{Name: "AndroidManifest.xml", Method: zip.Store})
	_, _ = f.Write(SahteManifest("com.ornek.store", false, true))
	_ = w.Close()
	if p, err := oku(b.Bytes()); err != nil || p != "com.ornek.store" {
		t.Fatalf("store: %q %v", p, err)
	}
	// manifest yok, metin manifest, gecersiz paket adi, iki manifest
	if _, err := oku(sahteZip(map[string][]byte{"classes.dex": []byte("d")})); !errors.Is(err, errManifestYok) {
		t.Fatalf("manifest yok: %v", err)
	}
	if _, err := oku(SahteApk("x", sertA)); !errors.Is(err, errAxml) {
		t.Fatalf("metin manifest: %v", err)
	}
	if _, err := oku(SahteApkPaketli("x';reboot;'", "x", nil)); !errors.Is(err, errAxml) {
		t.Fatalf("geçersiz ad: %v", err)
	}
	b.Reset()
	w = zip.NewWriter(&b)
	for _, p := range []string{"a.b", "c.d"} {
		f, _ := w.CreateHeader(&zip.FileHeader{Name: "AndroidManifest.xml", Method: zip.Store})
		_, _ = f.Write(SahteManifest(p, true, true))
	}
	_ = w.Close()
	if _, err := oku(b.Bytes()); !errors.Is(err, errManifestYok) {
		t.Fatalf("iki manifest: %v", err)
	}
	// CRC tutmuyor (veri bozulmus): okunmaz
	apk := SahteApkPaketli("org.xbmc.kodi", "x", nil)
	oz, _ := zipOzetiOku(bytes.NewReader(apk), int64(len(apk)))
	g := *oz.manifestGirdi
	g.crc ^= 1
	if _, err := zipGirdisiOku(bytes.NewReader(apk), int64(len(apk)), &g, manifestEnCok); !errors.Is(err, errManifestBozuk) {
		t.Fatalf("crc: %v", err)
	}
	// sinir: acilmis boyu cok buyuk ya da ofset disarida
	for _, d := range []func(*zipGirdisi){
		func(g *zipGirdisi) { g.acik = manifestEnCok + 1 },
		func(g *zipGirdisi) { g.ofset = int64(len(apk)) },
		func(g *zipGirdisi) { g.sikisik = int64(len(apk)) },
		func(g *zipGirdisi) { g.yontem = 12 },
	} {
		g := *oz.manifestGirdi
		d(&g)
		if _, err := zipGirdisiOku(bytes.NewReader(apk), int64(len(apk)), &g, manifestEnCok); err == nil {
			t.Fatalf("sınır: %+v", g)
		}
	}
	// diskteki dosyadan (parcali paketin ana APK'si boyle okunur)
	yol := filepath.Join(t.TempDir(), "base.apk")
	if err := os.WriteFile(yol, SahteApkPaketli("com.ornek.yeni", "b", sertA), 0o600); err != nil {
		t.Fatal(err)
	}
	if p := dosyaManifestPaketi(yol); p != "com.ornek.yeni" {
		t.Fatal(p)
	}
	if p := dosyaManifestPaketi(yol + ".yok"); p != "" {
		t.Fatal(p)
	}
}

// TestGercekManifest, gercek bir APK'nin (ya da .apkm/.xapk icindeki ana
// APK'nin) manifestinden paket adini okur. Yalniz MAESTRO_TV_GERCEK_APK bir
// dosyayi gosterirse calisir; MAESTRO_TV_GERCEK_PAKET verilirse onunla
// karsilastirir.
func TestGercekManifest(t *testing.T) {
	yol := os.Getenv("MAESTRO_TV_GERCEK_APK")
	if yol == "" {
		t.Skip("MAESTRO_TV_GERCEK_APK verilmedi")
	}
	f, err := os.Open(yol)
	if err != nil {
		t.Fatal(err)
	}
	defer f.Close()
	st, err := f.Stat()
	if err != nil {
		t.Fatal(err)
	}
	oz, err := zipOzetiOku(f, st.Size())
	if err != nil {
		t.Fatal(err)
	}
	var p string
	if oz.manifest {
		p, err = manifestPaketi(f, st.Size(), oz)
	} else {
		zr, zerr := zip.NewReader(f, st.Size())
		if zerr != nil && !errors.Is(zerr, zip.ErrInsecurePath) {
			t.Fatal(zerr)
		}
		parcalar, herr := parcaliPaketAc(zr)
		if herr != nil {
			t.Fatal(herr)
		}
		ana, _, cerr := parcaCikar(parcalar[0], t.TempDir())
		if cerr != nil {
			t.Fatal(cerr)
		}
		t.Logf("parçalı paket, ana APK: %s", parcalar[0].ad)
		if p = dosyaManifestPaketi(ana); p == "" {
			err = errors.New("ana APK'nin manifesti okunamadı")
		}
	}
	if err != nil {
		t.Fatal(err)
	}
	t.Logf("paket: %s", p)
	if bek := os.Getenv("MAESTRO_TV_GERCEK_PAKET"); bek != "" && p != bek {
		t.Fatalf("paket %q, beklenen %q", p, bek)
	}
}
