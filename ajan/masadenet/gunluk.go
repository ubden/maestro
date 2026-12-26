package masadenet

import (
	"bytes"
	"errors"
	"os"
	"path/filepath"
	"regexp"
	"sync"
	"time"
)

// Asama 7.5 duzeltmesi: kurulu tepsi parcasinin masa gunlugu yalniz servis
// gunlugune gidiyordu (kullanicinin okuyamadigi %ProgramData%) ve vekilin
// WebSocket hatalari hic yazilmiyordu; 0.5.0'daki opak pencere boyle zor
// teshis edildi. TaniGunlugu kullanici basina, boyutu sinirli kalici bir
// gunluk tutar.

const (
	// TaniGunluguAdi, masa klasorundeki tani gunlugudur.
	TaniGunluguAdi = "gunluk.txt"
	// TaniGunluguSiniri, gunlugun en buyuk boyutudur; asilinca gunluk.1.txt'ye
	// tasinir (oncekinin yerine): en cok iki dosya, ~2 MiB.
	TaniGunluguSiniri = 1 << 20
)

// DosyaGunlugu, boyutu sinirli, satir basina yerel saat yazan gunluk
// dosyasidir (io.Writer; log.Logger ile kullanilir). Yazanlar (denetleyici,
// vekil, pencere, sayfa) bilet, cerez ve vekil oneki yazmaz; ek onlem
// olarak sorgudaki token/bilet/key benzeri degerler "<gizli>" yapilir.
type DosyaGunlugu struct {
	yol   string
	sinir int64

	mu    sync.Mutex
	f     *os.File
	boyut int64
}

// TaniGunlugu, klasor\gunluk.txt'yi (klasoru kurarak) ekleme kipinde acar.
func TaniGunlugu(klasor string) (*DosyaGunlugu, error) {
	return DosyaGunluguAc(filepath.Join(klasor, TaniGunluguAdi), TaniGunluguSiniri)
}

// DosyaGunluguAc, yol'u ekleme kipinde acar; sinir bayti asilinca yol
// "<ad>.1<uzanti>"ya tasinir.
func DosyaGunluguAc(yol string, sinir int64) (*DosyaGunlugu, error) {
	if err := os.MkdirAll(filepath.Dir(yol), 0o700); err != nil {
		return nil, err
	}
	g := &DosyaGunlugu{yol: yol, sinir: sinir}
	if err := g.ac(); err != nil {
		return nil, err
	}
	return g, nil
}

func (g *DosyaGunlugu) ac() error {
	f, err := os.OpenFile(g.yol, os.O_CREATE|os.O_WRONLY|os.O_APPEND, 0o600)
	if err != nil {
		return err
	}
	g.f = f
	g.boyut = 0
	if st, err := f.Stat(); err == nil {
		g.boyut = st.Size()
	}
	return nil
}

// eskiYol, tasinan gunlugun adidir (gunluk.txt → gunluk.1.txt).
func (g *DosyaGunlugu) eskiYol() string {
	uz := filepath.Ext(g.yol)
	return g.yol[:len(g.yol)-len(uz)] + ".1" + uz
}

// gizliSorgu, sorguda tasinan gizli degerlerdir (sayfanin bildirdigi
// adresler; ornek ElevenLabs belirteci).
var gizliSorgu = regexp.MustCompile(`(?i)([?&;](?:token|single_use_token|bilet|key|api_key|xi-api-key|access_token|sig|signature)=)[^&\s"'<>]+`)

// Write, p'yi saatle yazar (log.Logger her iletiyi tek Write ile yollar).
func (g *DosyaGunlugu) Write(p []byte) (int, error) {
	n := len(p)
	satir := gizliSorgu.ReplaceAll(bytes.TrimRight(p, "\r\n"), []byte("$1<gizli>"))
	var b bytes.Buffer
	b.WriteString(time.Now().Format("2006-01-02 15:04:05.000 "))
	b.Write(bytes.ReplaceAll(satir, []byte("\n"), []byte("\n    ")))
	b.WriteString("\r\n")
	g.mu.Lock()
	defer g.mu.Unlock()
	if g.f == nil {
		return 0, errors.New("masa günlüğü kapalı")
	}
	if g.boyut > 0 && g.boyut+int64(b.Len()) > g.sinir {
		_ = g.f.Close()
		_ = os.Remove(g.eskiYol())
		_ = os.Rename(g.yol, g.eskiYol())
		if err := g.ac(); err != nil {
			g.f = nil
			return 0, err
		}
	}
	m, err := g.f.Write(b.Bytes())
	g.boyut += int64(m)
	if err != nil {
		return 0, err
	}
	return n, nil
}

// Yol, gunluk dosyasinin yoludur.
func (g *DosyaGunlugu) Yol() string { return g.yol }

// Kapat, dosyayi kapatir.
func (g *DosyaGunlugu) Kapat() error {
	g.mu.Lock()
	defer g.mu.Unlock()
	if g.f == nil {
		return nil
	}
	err := g.f.Close()
	g.f = nil
	return err
}
