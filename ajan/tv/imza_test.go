package tv

import (
	"bytes"
	"encoding/binary"
	"errors"
	"strings"
	"testing"
)

// Sertifikalar test icinde uretilen anlamsiz baytlardir: ozet DER baytlarinin
// SHA-256'si oldugundan X.509 olmalari gerekmez (ayristirilmaz).
var (
	sertA = bytes.Repeat([]byte("sertifika-A "), 40)
	sertB = bytes.Repeat([]byte("sertifika-B "), 40)
)

func apkYap(blok []byte) []byte {
	z := sahteZip(map[string][]byte{"AndroidManifest.xml": []byte("m"), "classes.dex": []byte("dex")})
	if blok == nil {
		return z
	}
	return imzaBloguEkle(z, blok)
}

func imzaOku(b []byte) (string, error) { return apkImzasi(bytes.NewReader(b), int64(len(b))) }

func TestApkImzasi(t *testing.T) {
	ozetA, ozetB := hexOzet(sertA), hexOzet(sertB)
	iyi := map[string]struct {
		apk []byte
		bek string
	}{
		"v2 + v3 (SahteApk)": {SahteApk("x", sertA), ozetA},
		"yalnız v2":          {apkYap(imzaBloguKur(imzaCifti{imzaKimlikV2, imzacilarDegeri(false, sertA)})), ozetA},
		"yalnız v3":          {apkYap(imzaBloguKur(imzaCifti{imzaKimlikV3, imzacilarDegeri(true, sertB)})), ozetB},
		"dolgu çifti ve v2 (apksigner hizalaması)": {apkYap(imzaBloguKur(imzaCifti{0x42726577, make([]byte, 3000)}, imzaCifti{imzaKimlikV2, imzacilarDegeri(false, sertA)})), ozetA},
		"v3 iki imzacı, aynı sertifika":            {apkYap(imzaBloguKur(imzaCifti{imzaKimlikV3, imzacilarDegeri(true, sertA, sertA)})), ozetA},
		"v3 + aynı sertifikalı v3.1":               {apkYap(imzaBloguKur(imzaCifti{imzaKimlikV3, imzacilarDegeri(true, sertA)}, imzaCifti{imzaKimlikV31, imzacilarDegeri(true, sertA)})), ozetA},
	}
	for ad, d := range iyi {
		if g, err := imzaOku(d.apk); err != nil || g != d.bek {
			t.Fatalf("%s: %q %v", ad, g, err)
		}
	}
	// zip yorumu (EOCD sondan geriye aranır, yorum boyu tutmalı)
	yorumlu := SahteApk("x", sertA)
	yorum := append([]byte("PK\x05\x06"), bytes.Repeat([]byte("y"), 26)...) // yorumun içinde sahte EOCD imzası
	binary.LittleEndian.PutUint16(yorumlu[len(yorumlu)-2:], uint16(len(yorum)))
	yorumlu = append(yorumlu, yorum...)
	if g, err := imzaOku(yorumlu); err != nil || g != ozetA {
		t.Fatalf("yorumlu zip: %q %v", g, err)
	}

	// Birden çok sertifika: Android'in seçeceği imzacı SDK'ya bağlı olabilir; özet okunamaz.
	for ad, apk := range map[string][]byte{
		"v2 A, v3 B (anahtar döndürme)": apkYap(imzaBloguKur(imzaCifti{imzaKimlikV2, imzacilarDegeri(false, sertA)}, imzaCifti{imzaKimlikV3, imzacilarDegeri(true, sertB)})),
		"v3 iki imzacı, farklı":         apkYap(imzaBloguKur(imzaCifti{imzaKimlikV3, imzacilarDegeri(true, sertA, sertB)})),
		"v3 A, v3.1 B":                  apkYap(imzaBloguKur(imzaCifti{imzaKimlikV3, imzacilarDegeri(true, sertA)}, imzaCifti{imzaKimlikV31, imzacilarDegeri(true, sertB)})),
	} {
		_, err := imzaOku(apk)
		var ch *cokSertifikaHatasi
		if !errors.As(err, &ch) || len(ch.ozetler) != 2 || !strings.Contains(err.Error(), ozetA[:16]) || !strings.Contains(err.Error(), ozetB[:16]) {
			t.Fatalf("%s: %v", ad, err)
		}
	}

	blokluHata := func(ad string, apk []byte, bek error) {
		t.Helper()
		if _, err := imzaOku(apk); !errors.Is(err, bek) {
			t.Fatalf("%s: %v (beklenen %v)", ad, err, bek)
		}
	}
	blokluHata("blok yok (yalnız v1)", SahteApk("x", nil), errImzaBloguYok)
	blokluHata("v2/v3 yok", apkYap(imzaBloguKur(imzaCifti{0x42726577, make([]byte, 16)})), errImzaV2V3Yok)
	blokluHata("zip değil", []byte("bu bir zip değil, yalnız metin"), errZipSonuYok)
	blokluHata("boş", nil, errZipSonuYok)

	// Bozuk bloklar: her biri bir alanı bozar.
	v2 := imzaBloguKur(imzaCifti{imzaKimlikV2, imzacilarDegeri(false, sertA)})
	boz := func(f func(b []byte) []byte) []byte { return apkYap(f(append([]byte(nil), v2...))) }
	for ad, apk := range map[string][]byte{
		"baştaki boyut tutmuyor": boz(func(b []byte) []byte { b[0]++; return b }),
		"sondaki boyut çok büyük": boz(func(b []byte) []byte {
			binary.LittleEndian.PutUint64(b[len(b)-24:], imzaBlokEnCok+1)
			return b
		}),
		"sondaki boyut dosyayı aşıyor": boz(func(b []byte) []byte {
			binary.LittleEndian.PutUint64(b[len(b)-24:], 1<<20)
			return b
		}),
		"çift boyu taşıyor":     boz(func(b []byte) []byte { binary.LittleEndian.PutUint64(b[8:], 1<<30); return b }),
		"çift boyu 4'ten küçük": boz(func(b []byte) []byte { binary.LittleEndian.PutUint64(b[8:], 2); return b }),
		"imzacı dizisi taşıyor": boz(func(b []byte) []byte { binary.LittleEndian.PutUint32(b[20:], 1<<30); return b }),
		"aynı kimlik iki kez":   apkYap(imzaBloguKur(imzaCifti{imzaKimlikV2, imzacilarDegeri(false, sertA)}, imzaCifti{imzaKimlikV2, imzacilarDegeri(false, sertA)})),
		"boş imzacı dizisi":     apkYap(imzaBloguKur(imzaCifti{imzaKimlikV2, onekli(nil)})),
		"boş sertifika":         apkYap(imzaBloguKur(imzaCifti{imzaKimlikV2, imzacilarDegeri(false, []byte{})})),
		"kesik imzacı": apkYap(imzaBloguKur(imzaCifti{imzaKimlikV2, func() []byte {
			d := imzacilarDegeri(false, sertA)
			return d[:len(d)-30]
		}()})),
	} {
		g, err := imzaOku(apk)
		if err == nil || !errors.Is(err, errImzaBozuk) {
			t.Fatalf("%s: %q %v", ad, g, err)
		}
	}
	// sihir yanlış: blok yok sayılır
	blokluHata("sihir yanlış", boz(func(b []byte) []byte { b[len(b)-1] = 'X'; return b }), errImzaBloguYok)

	// zip64 işareti ve merkez dizini taşan EOCD
	z := SahteApk("x", sertA)
	z64 := append([]byte(nil), z...)
	binary.LittleEndian.PutUint32(z64[len(z64)-22+16:], 0xffffffff)
	blokluHata("zip64", z64, errZip64)
	tasan := append([]byte(nil), z...)
	binary.LittleEndian.PutUint32(tasan[len(tasan)-22+16:], uint32(len(tasan)))
	blokluHata("merkez dizin taşıyor", tasan, errZipBozuk)
}
