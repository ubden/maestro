package merkez

import (
	"crypto/rand"
	"crypto/sha256"
	"crypto/subtle"
	"encoding/base64"
	"encoding/hex"
	"sync"
	"time"

	"github.com/ubden/maestro/protokol"
)

// kodAlfabe, Crockford base32 alfabesidir (I, L, O, U yok).
const kodAlfabe = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"

const (
	kodUzunlugu = 8
	kodOmru     = 15 * time.Minute
)

// kodUret, 8 karakterlik rastgele bir eslestirme kodu uretir (40 bit).
func kodUret() (string, error) {
	var ham [5]byte
	if _, err := rand.Read(ham[:]); err != nil {
		return "", err
	}
	// 5 bayt = 40 bit = 8 x 5 bit.
	var deger uint64
	for _, b := range ham {
		deger = deger<<8 | uint64(b)
	}
	cikti := make([]byte, kodUzunlugu)
	for i := kodUzunlugu - 1; i >= 0; i-- {
		cikti[i] = kodAlfabe[deger&31]
		deger >>= 5
	}
	return string(cikti), nil
}

// KodDuzle, elle yazilan kodu sadelestirir: buyuk harfe cevirir, tire ve
// boslugu atar, Crockford kuralina gore O->0, I/L->1 yapar. Kural ajanla
// ortaktir (protokol.KodDuzle; durdurma kodu da ayni kuralla dogrulanir).
func KodDuzle(s string) string { return protokol.KodDuzle(s) }

type kodKaydi struct {
	ad    string
	bitis time.Time
}

// kodDeposu, gecerli eslestirme kodlarini bellekte tutar. Kodlar kisa omurlu
// oldugu icin diske yazilmaz; merkez yeniden baslarsa bekleyen kodlar duser.
type kodDeposu struct {
	mu     sync.Mutex
	kodlar map[string]kodKaydi
	simdi  func() time.Time
}

func yeniKodDeposu(simdi func() time.Time) *kodDeposu {
	return &kodDeposu{kodlar: map[string]kodKaydi{}, simdi: simdi}
}

// olustur, yeni bir kod uretir ve saklar.
func (d *kodDeposu) olustur(ad string) (string, time.Time, error) {
	d.mu.Lock()
	defer d.mu.Unlock()
	d.suresiDolanlariAt()
	for {
		kod, err := kodUret()
		if err != nil {
			return "", time.Time{}, err
		}
		if _, var_ := d.kodlar[kod]; var_ {
			continue
		}
		bitis := d.simdi().Add(kodOmru)
		d.kodlar[kod] = kodKaydi{ad: ad, bitis: bitis}
		return kod, bitis, nil
	}
}

// kullan, kodu dogrular ve tuketir. Kod tek kullanimliktir: basarili
// dogrulamadan sonra silinir. Karsilastirma sabit zamanlidir.
func (d *kodDeposu) kullan(girilen string) (string, bool) {
	girilen = KodDuzle(girilen)
	d.mu.Lock()
	defer d.mu.Unlock()
	d.suresiDolanlariAt()
	bulunan := ""
	for kod := range d.kodlar {
		if subtle.ConstantTimeCompare([]byte(kod), []byte(girilen)) == 1 {
			bulunan = kod
		}
	}
	if bulunan == "" {
		return "", false
	}
	kayit := d.kodlar[bulunan]
	delete(d.kodlar, bulunan)
	return kayit.ad, true
}

func (d *kodDeposu) suresiDolanlariAt() {
	simdi := d.simdi()
	for kod, kayit := range d.kodlar {
		if !simdi.Before(kayit.bitis) {
			delete(d.kodlar, kod)
		}
	}
}

// belirtecUret, 32 baytlik rastgele belirtec (43 karakter base64url) ve
// onun SHA-256 ozetini (hex) dondurur. Merkez yalniz ozeti saklar.
func belirtecUret() (belirtec, ozet string, err error) {
	var ham [32]byte
	if _, err = rand.Read(ham[:]); err != nil {
		return "", "", err
	}
	belirtec = base64.RawURLEncoding.EncodeToString(ham[:])
	return belirtec, belirtecOzeti(belirtec), nil
}

// belirtecOzeti, belirtecin SHA-256 ozetini hex olarak dondurur.
func belirtecOzeti(belirtec string) string {
	toplam := sha256.Sum256([]byte(belirtec))
	return hex.EncodeToString(toplam[:])
}

// sabitEsit, iki gizli degeri sabit zamanda karsilastirir.
func sabitEsit(a, b string) bool {
	return subtle.ConstantTimeCompare([]byte(a), []byte(b)) == 1
}

// rastgeleKimlik, "<onek><12 hex>" bicimli kimlik uretir.
func rastgeleKimlik(onek string) (string, error) {
	var ham [6]byte
	if _, err := rand.Read(ham[:]); err != nil {
		return "", err
	}
	return onek + hex.EncodeToString(ham[:]), nil
}
