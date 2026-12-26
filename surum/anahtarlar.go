package surum

import (
	"crypto/ed25519"
	"crypto/sha256"
	"encoding/base64"
	"encoding/hex"
	"errors"
	"strings"
)

// Surum bildirimini (bildirim.json) imzalayan Ed25519 anahtarlarinin ACIK
// yarilari. Ajan yalniz bu anahtarlardan biriyle imzalanmis bildirime gore
// kendini gunceller; merkez ve S3 hicbir anahtar tutmaz.
//
// Kendi yayinini yapan (catallayan) iki anahtar uretip bu iki sabiti
// degistirir:
//
//	go run ./araclar/imza anahtar-uret        (iki kez: birincil, yedek)
//
// Birincilin ozel yarisi yayin is akisinin gizli degerine
// (SURUM_IMZA_ANAHTARI), yedeginki cevrim disi bir yere gider; ikisi de merkeze,
// S3'e ya da depoya girmez. Gecerli olmayan deger (yer tutucu) hicbir imzayi
// dogrulamaz ve "-tags surum" sinamasini (TestSurumAnahtarlariYerTutucuDegil)
// dusurur.
//
// Yayin ikilisi "-tags surum" ile derlenir. Etiketsiz derlenen ikili
// gelistirme surumudur: kendini yalniz geri dongudeki merkezden gunceller
// (GelistirmeAnahtari'nin ozel yarisi depodadir, onunla herkes imzalayabilir).
const (
	BirincilAcikAnahtar = "u3C6Kt0gk3vncTmT0iCTbw13OM+m68KMiHFtbBJzYMQ="
	YedekAcikAnahtar    = "iTl9SLVc2gMVZoBzZ3758dTg4aDefe2KJOoP0mi7vxs="
)

// Anahtar adlari.
const (
	AnahtarBirincil   = "birincil"
	AnahtarYedek      = "yedek"
	AnahtarGelistirme = "gelistirme"
)

// Anahtar, imza dogrulamada guvenilen tek anahtardir.
type Anahtar struct {
	Ad     string            // birincil | yedek | gelistirme
	Acik   ed25519.PublicKey // 32 bayt
	Kimlik string            // AnahtarKimligi(Acik)
}

// AnahtarKimligi, acik anahtarin kisa kimligidir: SHA-256 ozetinin ilk 8
// baytinin onaltilik yazimi (16 harf). Imza dosyasi hangi anahtarla
// imzalandigini bununla soyler.
func AnahtarKimligi(acik ed25519.PublicKey) string {
	o := sha256.Sum256(acik)
	return hex.EncodeToString(o[:8])
}

// AcikAnahtarCoz, base64 (standart, dolgulu) yazilmis 32 baytlik Ed25519
// acik anahtarini cozer.
func AcikAnahtarCoz(ham string) (ed25519.PublicKey, error) {
	b, err := base64.StdEncoding.DecodeString(strings.TrimSpace(ham))
	if err != nil {
		return nil, errors.New("açık anahtar base64 değil")
	}
	if len(b) != ed25519.PublicKeySize {
		return nil, errors.New("açık anahtar 32 bayt değil")
	}
	return ed25519.PublicKey(b), nil
}

func anahtarKur(ad, ham string) (Anahtar, bool) {
	acik, err := AcikAnahtarCoz(ham)
	if err != nil {
		return Anahtar{}, false
	}
	return Anahtar{Ad: ad, Acik: acik, Kimlik: AnahtarKimligi(acik)}, true
}

// YerTutucuVar, uretim anahtarlarindan biri hala yer tutucu (gecerli bir
// acik anahtar degil) ise true doner.
func YerTutucuVar() bool {
	_, b := anahtarKur(AnahtarBirincil, BirincilAcikAnahtar)
	_, y := anahtarKur(AnahtarYedek, YedekAcikAnahtar)
	return !b || !y
}

// UretimAnahtarlari, gecerli uretim anahtarlaridir (yer tutucular atlanir).
func UretimAnahtarlari() []Anahtar {
	var l []Anahtar
	if a, ok := anahtarKur(AnahtarBirincil, BirincilAcikAnahtar); ok {
		l = append(l, a)
	}
	if a, ok := anahtarKur(AnahtarYedek, YedekAcikAnahtar); ok {
		l = append(l, a)
	}
	return l
}

// GelistirmeAnahtari, gelistirme acik anahtaridir; "-tags surum" ile
// derlenmis ikilide bulunmaz (false).
func GelistirmeAnahtari() (Anahtar, bool) {
	if gelistirmeAcikAnahtari == "" {
		return Anahtar{}, false
	}
	return anahtarKur(AnahtarGelistirme, gelistirmeAcikAnahtari)
}

// GuvenilenAnahtarlar, s surumundeki bir ikilinin guvendigi anahtarlardir:
// uretim anahtarlari, ve yalniz s bir gelistirme surumuyse (Gelistirme)
// gelistirme anahtari. Yayin surumu (ornek "0.4.0") gelistirme anahtarina
// hicbir kosulda guvenmez. Ajanin guncelleyicisi gelistirme anahtarini ayrica
// yalniz geri dongudeki merkezle kullanir (ajan/guncelleme).
func GuvenilenAnahtarlar(s string) []Anahtar {
	l := UretimAnahtarlari()
	if Gelistirme(s) {
		if g, ok := GelistirmeAnahtari(); ok {
			l = append(l, g)
		}
	}
	return l
}
