package adb

import (
	"crypto"
	"crypto/md5"
	"crypto/rand"
	"crypto/rsa"
	"crypto/x509"
	"encoding/base64"
	"encoding/hex"
	"encoding/pem"
	"errors"
	"fmt"
	"math/big"
	"os"
	"strings"
)

// ADB eslesme anahtari: 2048 bit RSA, ustel 65537. Cihaz bir kez "her zaman
// izin ver" dedikten sonra bu anahtarin acik yarisini hatirlar; ozel yari
// ajanin veri klasorunde (Windows'ta yalniz SYSTEM ve Administrators, Linux'ta
// 0600) durur ve hicbir gunluge, sonuca ya da merkeze gitmez.

const (
	anahtarBiti      = 2048
	androidKelime    = anahtarBiti / 32 // 64
	androidModulBoyu = anahtarBiti / 8  // 256
	// AndroidAnahtarBoyu, Android'in RSAPublicKey yapisinin boyudur:
	// kelime sayisi + n0inv + modul + R^2 + ustel.
	AndroidAnahtarBoyu = 4 + 4 + androidModulBoyu + androidModulBoyu + 4
)

// Anahtar, ADB eslesme anahtaridir.
type Anahtar struct {
	ozel    *rsa.PrivateKey
	android []byte // acik anahtarin Android bicimi (onbellek)
}

// AnahtarUret, yeni bir anahtar uretir.
func AnahtarUret() (*Anahtar, error) {
	k, err := rsa.GenerateKey(rand.Reader, anahtarBiti)
	if err != nil {
		return nil, err
	}
	return anahtarKur(k)
}

func anahtarKur(k *rsa.PrivateKey) (*Anahtar, error) {
	if k.N.BitLen() != anahtarBiti || k.E != 65537 {
		return nil, fmt.Errorf("adb: anahtar %d bit, üstel %d (2048 bit, 65537 olmalı)", k.N.BitLen(), k.E)
	}
	a, err := AndroidAcikAnahtar(&k.PublicKey)
	if err != nil {
		return nil, err
	}
	return &Anahtar{ozel: k, android: a}, nil
}

// AnahtarCoz, PEM (PKCS#8 ya da PKCS#1) ozel anahtari cozer.
func AnahtarCoz(veri []byte) (*Anahtar, error) {
	blok, _ := pem.Decode(veri)
	if blok == nil {
		return nil, errors.New("adb: anahtar dosyası PEM değil")
	}
	var k *rsa.PrivateKey
	switch blok.Type {
	case "PRIVATE KEY":
		v, err := x509.ParsePKCS8PrivateKey(blok.Bytes)
		if err != nil {
			return nil, fmt.Errorf("adb: anahtar çözülemedi: %w", err)
		}
		r, ok := v.(*rsa.PrivateKey)
		if !ok {
			return nil, errors.New("adb: anahtar RSA değil")
		}
		k = r
	case "RSA PRIVATE KEY":
		v, err := x509.ParsePKCS1PrivateKey(blok.Bytes)
		if err != nil {
			return nil, fmt.Errorf("adb: anahtar çözülemedi: %w", err)
		}
		k = v
	default:
		return nil, fmt.Errorf("adb: beklenmeyen PEM türü %q", blok.Type)
	}
	return anahtarKur(k)
}

// PEM, ozel anahtarin PKCS#8 PEM bicimidir (yalniz dosyaya yazmak icin).
func (a *Anahtar) PEM() ([]byte, error) {
	der, err := x509.MarshalPKCS8PrivateKey(a.ozel)
	if err != nil {
		return nil, err
	}
	return pem.EncodeToMemory(&pem.Block{Type: "PRIVATE KEY", Bytes: der}), nil
}

// AnahtarYukle, yoldaki anahtari okur; dosya yoksa uretip yaz ile (korunmus
// yazim) kaydeder. yeni, anahtarin simdi uretildigini soyler.
func AnahtarYukle(yol string, yaz func(yol string, veri []byte) error) (a *Anahtar, yeni bool, err error) {
	ham, err := os.ReadFile(yol)
	if err == nil {
		a, err := AnahtarCoz(ham)
		return a, false, err
	}
	if !errors.Is(err, os.ErrNotExist) {
		return nil, false, fmt.Errorf("adb: anahtar dosyası okunamadı: %w", err)
	}
	a, err = AnahtarUret()
	if err != nil {
		return nil, false, err
	}
	p, err := a.PEM()
	if err != nil {
		return nil, false, err
	}
	if err := yaz(yol, p); err != nil {
		return nil, false, fmt.Errorf("adb: anahtar dosyası yazılamadı: %w", err)
	}
	return a, true, nil
}

// Imzala, cihazin AUTH jetonunu imzalar. adb, 20 baytlik jetonu SHA-1 ozeti
// gibi ele alir: RSA_sign(NID_sha1, jeton) = PKCS#1 v1.5, SHA-1 DigestInfo.
func (a *Anahtar) Imzala(jeton []byte) ([]byte, error) {
	if len(jeton) != jetonBoyu {
		return nil, fmt.Errorf("%w: AUTH jetonu %d bayt (20 olmalı)", ErrProtokol, len(jeton))
	}
	return rsa.SignPKCS1v15(nil, a.ozel, crypto.SHA1, jeton)
}

// AcikAnahtarYuku, AUTH RSAPUBLICKEY iletisinin yukudur:
// base64(Android anahtari) + " " + ad + NUL.
func (a *Anahtar) AcikAnahtarYuku(ad string) []byte {
	ad = strings.Map(func(r rune) rune {
		if r < 0x21 || r > 0x7e {
			return '_'
		}
		return r
	}, ad)
	if ad == "" {
		ad = "maestro"
	}
	return append([]byte(base64.StdEncoding.EncodeToString(a.android)+" "+ad), 0)
}

// ParmakIzi, televizyonun izin penceresinde gosterdigi parmak izidir (Android
// AdbDebuggingManager: Android bicimli acik anahtarin MD5'i, iki noktali,
// buyuk harf).
func (a *Anahtar) ParmakIzi() string { return ParmakIzi(a.android) }

// ParmakIzi, Android bicimli acik anahtarin parmak izidir.
func ParmakIzi(android []byte) string {
	t := md5.Sum(android)
	h := strings.ToUpper(hex.EncodeToString(t[:]))
	var p []string
	for i := 0; i < len(h); i += 2 {
		p = append(p, h[i:i+2])
	}
	return strings.Join(p, ":")
}

// AndroidAcikAnahtar, RSA acik anahtarini Android'in RSAPublicKey yapisina
// cevirir (android_pubkey.cpp): kelime sayisi, n0inv = -1/n[0] mod 2^32,
// modul (kucuk uclu), R^2 mod n (R = 2^2048, kucuk uclu), ustel.
func AndroidAcikAnahtar(k *rsa.PublicKey) ([]byte, error) {
	if k.N.BitLen() != anahtarBiti {
		return nil, fmt.Errorf("adb: anahtar %d bit (2048 olmalı)", k.N.BitLen())
	}
	b := make([]byte, AndroidAnahtarBoyu)
	le.PutUint32(b[0:], androidKelime)
	r32 := new(big.Int).Lsh(big.NewInt(1), 32)
	n0 := new(big.Int).Mod(k.N, r32)
	ters := new(big.Int).ModInverse(n0, r32)
	if ters == nil {
		return nil, errors.New("adb: modül tek sayı değil")
	}
	n0inv := new(big.Int).Sub(r32, ters)
	le.PutUint32(b[4:], uint32(n0inv.Uint64()))
	kucukUclu(b[8:8+androidModulBoyu], k.N)
	rr := new(big.Int).Lsh(big.NewInt(1), 2*anahtarBiti)
	rr.Mod(rr, k.N)
	kucukUclu(b[8+androidModulBoyu:8+2*androidModulBoyu], rr)
	le.PutUint32(b[8+2*androidModulBoyu:], uint32(k.E))
	return b, nil
}

func kucukUclu(hedef []byte, x *big.Int) {
	x.FillBytes(hedef)
	for i, j := 0, len(hedef)-1; i < j; i, j = i+1, j-1 {
		hedef[i], hedef[j] = hedef[j], hedef[i]
	}
}

// AndroidAcikAnahtarCoz, Android bicimli acik anahtari cozer (sahte cihaz
// imzayi bununla dogrular). n0inv ve R^2 de denetlenir.
func AndroidAcikAnahtarCoz(b []byte) (*rsa.PublicKey, error) {
	if len(b) != AndroidAnahtarBoyu || le.Uint32(b[0:]) != androidKelime {
		return nil, fmt.Errorf("%w: Android açık anahtarı %d bayt", ErrProtokol, len(b))
	}
	ters := func(x []byte) []byte {
		y := append([]byte(nil), x...)
		for i, j := 0, len(y)-1; i < j; i, j = i+1, j-1 {
			y[i], y[j] = y[j], y[i]
		}
		return y
	}
	n := new(big.Int).SetBytes(ters(b[8 : 8+androidModulBoyu]))
	e := le.Uint32(b[8+2*androidModulBoyu:])
	k := &rsa.PublicKey{N: n, E: int(e)}
	yeniden, err := AndroidAcikAnahtar(k)
	if err != nil || string(yeniden) != string(b) {
		return nil, fmt.Errorf("%w: Android açık anahtarının alanları tutarsız", ErrProtokol)
	}
	return k, nil
}

// AcikAnahtarYukuCoz, RSAPUBLICKEY yukunu (base64 + " ad" + NUL) cozer.
func AcikAnahtarYukuCoz(yuk []byte) (*rsa.PublicKey, []byte, string, error) {
	s := strings.TrimRight(string(yuk), "\x00")
	b64, ad, _ := strings.Cut(s, " ")
	ham, err := base64.StdEncoding.DecodeString(b64)
	if err != nil {
		return nil, nil, "", fmt.Errorf("%w: açık anahtar base64 değil", ErrProtokol)
	}
	k, err := AndroidAcikAnahtarCoz(ham)
	if err != nil {
		return nil, nil, "", err
	}
	return k, ham, ad, nil
}

// ImzaDogrula, jeton imzasini acik anahtarla dogrular (sahte cihaz icin).
func ImzaDogrula(k *rsa.PublicKey, jeton, imza []byte) bool {
	return rsa.VerifyPKCS1v15(k, crypto.SHA1, jeton, imza) == nil
}

// AndroidBicimi, anahtarin acik yarisinin Android bicimidir.
func (a *Anahtar) AndroidBicimi() []byte { return append([]byte(nil), a.android...) }
