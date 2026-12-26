// Paket sahteadb, sinamalar icin sahte bir ADB cihazidir (adbd'nin TCP
// tarafi): CNXN el sikismasi, AUTH (anahtar kabul / ret / "onay bekliyor"),
// STLS, shell,v2 / shell: / exec: servisleri (yanitlari Isleyici verir) ve
// sync: SEND (gonderilen dosyalari saklar). Gercek cihaz olmadan ajanin ADB
// istemcisini ve tv gorevlerini uctan uca sinamak icindir; uretimde
// kullanilmaz. Yalniz 127.0.0.1'de dinler.
package sahteadb

import (
	"bytes"
	"crypto/rand"
	"errors"
	"fmt"
	"io"
	"net"
	"strings"
	"sync"
	"time"

	"github.com/ubden/maestro/ajan/adb"
)

// OnayKipi, cihazin acik anahtar (RSAPUBLICKEY) gelince ne yaptigidir.
type OnayKipi int

const (
	OnayKabul  OnayKipi = iota // sahibi "her zaman izin ver" dedi: anahtar hatirlanir, CNXN
	OnayBekle                  // pencere yanitlanmadi: hicbir sey yollanmaz
	OnayReddet                 // izin verilmedi: baglanti kapanir
)

// Yanit, bir komutun sahte sonucudur.
type Yanit struct {
	Cikis string
	Hata  string
	Kod   int
	// Ham, exec: servisinin ikili ciktisidir (doluysa Cikis yerine).
	Ham []byte
	// Bekle, yanittan once beklenecek suredir (zaman asimi sinamasi).
	Bekle time.Duration
}

// Ayar, sahte cihazin ayarlaridir.
type Ayar struct {
	// Banner, CNXN yukudur (bossa Fire TV benzeri bir metin + Ozellikler).
	Banner     string
	Ozellikler []string // bossa shell_v2,cmd
	Surum      uint32   // bossa adb.SurumAtla
	EnBuyuk    uint32   // bossa 256 KiB
	Onay       OnayKipi
	// TLS, el sikismada STLS ister (kablosuz hata ayiklama).
	TLS bool
	// YetkiYok, AUTH istemeden CNXN yollar (ro.adb.secure=0).
	YetkiYok bool
	// Isleyici, shell ve exec komutlarinin yanitini verir (servis: "shell"
	// ya da "exec"). nil ise her komut 127 doner.
	Isleyici func(servis, komut string) Yanit
	// GonderimHatasi doluysa sync SEND bu iletiyle FAIL doner.
	GonderimHatasi string
}

// Sunucu, calisan sahte cihazdir.
type Sunucu struct {
	ln net.Listener

	mu          sync.Mutex
	ayar        Ayar
	yetkili     map[string]bool
	komutlar    []string
	dosyalar    map[string][]byte
	anahtarSay  int
	baglantiSay int
	acikAnahtar [][]byte
	bitti       chan struct{}
	wg          sync.WaitGroup
}

// Baslat, 127.0.0.1'de rastgele bir portta sahte cihazi baslatir.
func Baslat(a Ayar) (*Sunucu, error) {
	ln, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		return nil, err
	}
	s := &Sunucu{ln: ln, ayar: a, yetkili: map[string]bool{}, dosyalar: map[string][]byte{}, bitti: make(chan struct{})}
	s.wg.Add(1)
	go s.kabulDongusu()
	return s, nil
}

// Adres, dinlenen adrestir (127.0.0.1:port).
func (s *Sunucu) Adres() string { return s.ln.Addr().String() }

// Port, dinlenen porttur.
func (s *Sunucu) Port() int { return s.ln.Addr().(*net.TCPAddr).Port }

// Kapat, sunucuyu ve acik baglantilari kapatir.
func (s *Sunucu) Kapat() {
	select {
	case <-s.bitti:
	default:
		close(s.bitti)
	}
	_ = s.ln.Close()
	s.wg.Wait()
}

// AyarDegistir, ayari degistirir (onay kipi, isleyici...).
func (s *Sunucu) AyarDegistir(f func(*Ayar)) {
	s.mu.Lock()
	f(&s.ayar)
	s.mu.Unlock()
}

func (s *Sunucu) ayarAl() Ayar {
	s.mu.Lock()
	defer s.mu.Unlock()
	return s.ayar
}

// Yetkilendir, Android bicimli acik anahtari onceden yetkili yapar.
func (s *Sunucu) Yetkilendir(android []byte) {
	s.mu.Lock()
	s.yetkili[string(android)] = true
	s.mu.Unlock()
}

// YetkileriKaldir, butun yetkili anahtarlari unutur ("USB hata ayiklama
// yetkilerini iptal et").
func (s *Sunucu) YetkileriKaldir() {
	s.mu.Lock()
	s.yetkili = map[string]bool{}
	s.mu.Unlock()
}

// Komutlar, gelen shell/exec komutlarinin kaydidir ("shell: ..." / "exec: ...").
func (s *Sunucu) Komutlar() []string {
	s.mu.Lock()
	defer s.mu.Unlock()
	return append([]string(nil), s.komutlar...)
}

// KomutlariSil, komut kaydini bosaltir.
func (s *Sunucu) KomutlariSil() {
	s.mu.Lock()
	s.komutlar = nil
	s.mu.Unlock()
}

// Dosyalar, sync ile gonderilen dosyalardir (uzak yol -> icerik).
func (s *Sunucu) Dosyalar() map[string][]byte {
	s.mu.Lock()
	defer s.mu.Unlock()
	m := map[string][]byte{}
	for k, v := range s.dosyalar {
		m[k] = v
	}
	return m
}

// AnahtarIstekleri, gelen RSAPUBLICKEY sayisidir (televizyonda acilan izin penceresi).
func (s *Sunucu) AnahtarIstekleri() int {
	s.mu.Lock()
	defer s.mu.Unlock()
	return s.anahtarSay
}

// Baglantilar, kabul edilen TCP baglantisi sayisidir.
func (s *Sunucu) Baglantilar() int {
	s.mu.Lock()
	defer s.mu.Unlock()
	return s.baglantiSay
}

func (s *Sunucu) kabulDongusu() {
	defer s.wg.Done()
	for {
		c, err := s.ln.Accept()
		if err != nil {
			return
		}
		s.mu.Lock()
		s.baglantiSay++
		s.mu.Unlock()
		s.wg.Add(1)
		go func() {
			defer s.wg.Done()
			defer c.Close()
			kapat := make(chan struct{})
			go func() {
				select {
				case <-s.bitti:
					c.Close()
				case <-kapat:
				}
			}()
			s.baglantiIsle(c)
			close(kapat)
		}()
	}
}

func jeton() []byte {
	b := make([]byte, 20)
	_, _ = rand.Read(b)
	return b
}

func (s *Sunucu) banner() []byte {
	a := s.ayarAl()
	if a.Banner != "" {
		return append([]byte(a.Banner), 0)
	}
	oz := a.Ozellikler
	if oz == nil {
		oz = []string{"shell_v2", "cmd"}
	}
	return append([]byte("device::ro.product.name=sahte;ro.product.model=AFT Sahte;ro.product.device=sahte;features="+strings.Join(oz, ",")), 0)
}

func (s *Sunucu) baglantiIsle(c net.Conn) {
	a := s.ayarAl()
	m, err := adb.MesajOku(c, true)
	if err != nil || m.Komut != adb.KomutCNXN {
		return
	}
	surum, enBuyuk := a.Surum, a.EnBuyuk
	if surum == 0 {
		surum = adb.SurumAtla
	}
	if enBuyuk == 0 {
		enBuyuk = 256 << 10
	}
	enBuyuk = min(enBuyuk, m.Arg1)
	cnxn := adb.Mesaj{Komut: adb.KomutCNXN, Arg0: surum, Arg1: enBuyuk, Veri: s.banner()}
	if a.TLS {
		_ = adb.MesajYaz(c, adb.Mesaj{Komut: adb.KomutSTLS, Arg0: 0x01000000})
		return
	}
	if !a.YetkiYok {
		j := jeton()
		if adb.MesajYaz(c, adb.Mesaj{Komut: adb.KomutAUTH, Arg0: adb.AuthJeton, Veri: j}) != nil {
			return
		}
		for yetkili := false; !yetkili; {
			m, err := adb.MesajOku(c, true)
			if err != nil || m.Komut != adb.KomutAUTH {
				return
			}
			switch m.Arg0 {
			case adb.AuthImza:
				if s.imzaYetkili(j, m.Veri) {
					yetkili = true
					continue
				}
				j = jeton()
				if adb.MesajYaz(c, adb.Mesaj{Komut: adb.KomutAUTH, Arg0: adb.AuthJeton, Veri: j}) != nil {
					return
				}
			case adb.AuthAcikAnahtar:
				_, ham, _, err := adb.AcikAnahtarYukuCoz(m.Veri)
				s.mu.Lock()
				s.anahtarSay++
				kip := s.ayar.Onay
				if err == nil {
					s.acikAnahtar = append(s.acikAnahtar, ham)
				}
				s.mu.Unlock()
				if err != nil {
					return
				}
				switch kip {
				case OnayKabul:
					s.Yetkilendir(ham)
					yetkili = true
				case OnayReddet:
					return
				case OnayBekle:
					// Pencere yanitlanmiyor: istemci vazgecip kapatana dek bekle.
					// Bu arada anahtar yetkilendirilirse (Yetkilendir: sahibi
					// pencerede "her zaman izin ver" dedi) gercek adbd gibi
					// bekleyen baglantiya CNXN yollanir.
					tampon := make([]byte, 512)
					for !yetkili {
						_ = c.SetReadDeadline(time.Now().Add(25 * time.Millisecond))
						if _, err := c.Read(tampon); err != nil {
							var ne net.Error
							if !errors.As(err, &ne) || !ne.Timeout() {
								return
							}
						}
						s.mu.Lock()
						yetkili = s.yetkili[string(ham)]
						s.mu.Unlock()
					}
					_ = c.SetReadDeadline(time.Time{})
				}
			default:
				return
			}
		}
	}
	if adb.MesajYaz(c, cnxn) != nil {
		return
	}
	(&oturum{s: s, c: c, enBuyuk: enBuyuk, akislar: map[uint32]*sAkis{}}).hizmet()
}

func (s *Sunucu) imzaYetkili(j, imza []byte) bool {
	s.mu.Lock()
	var l [][]byte
	for k := range s.yetkili {
		l = append(l, []byte(k))
	}
	s.mu.Unlock()
	for _, k := range l {
		pub, err := adb.AndroidAcikAnahtarCoz(k)
		if err == nil && adb.ImzaDogrula(pub, j, imza) {
			return true
		}
	}
	return false
}

// oturum, yetkili bir baglantinin servis tarafidir.
type oturum struct {
	s       *Sunucu
	c       net.Conn
	enBuyuk uint32
	yazMu   sync.Mutex
	mu      sync.Mutex
	akislar map[uint32]*sAkis
	sayac   uint32
}

type sAkis struct {
	o     *oturum
	biz   uint32
	karsi uint32
	gelen chan []byte
	okay  chan struct{}
	bitti chan struct{}
	kapat sync.Once
}

func (o *oturum) yaz(m adb.Mesaj) error {
	o.yazMu.Lock()
	defer o.yazMu.Unlock()
	return adb.MesajYaz(o.c, m)
}

func (o *oturum) hizmet() {
	defer func() {
		o.mu.Lock()
		for _, a := range o.akislar {
			a.kapat.Do(func() { close(a.bitti) })
		}
		o.mu.Unlock()
	}()
	for {
		m, err := adb.MesajOku(o.c, true)
		if err != nil {
			return
		}
		switch m.Komut {
		case adb.KomutOPEN:
			servis := strings.TrimRight(string(m.Veri), "\x00")
			o.mu.Lock()
			o.sayac++
			a := &sAkis{o: o, biz: o.sayac + 1000, karsi: m.Arg0, gelen: make(chan []byte, 64), okay: make(chan struct{}, 1), bitti: make(chan struct{})}
			o.akislar[a.biz] = a
			o.mu.Unlock()
			go a.calis(servis)
		case adb.KomutWRTE:
			if a := o.bul(m.Arg1); a != nil {
				select {
				case a.gelen <- m.Veri:
				case <-a.bitti:
				}
				_ = o.yaz(adb.Mesaj{Komut: adb.KomutOKAY, Arg0: a.biz, Arg1: a.karsi})
			}
		case adb.KomutOKAY:
			if a := o.bul(m.Arg1); a != nil {
				select {
				case a.okay <- struct{}{}:
				default:
				}
			}
		case adb.KomutCLSE:
			if a := o.bul(m.Arg1); a != nil {
				a.kapat.Do(func() { close(a.bitti) })
				o.mu.Lock()
				delete(o.akislar, a.biz)
				o.mu.Unlock()
			}
		}
	}
}

func (o *oturum) bul(id uint32) *sAkis {
	o.mu.Lock()
	defer o.mu.Unlock()
	return o.akislar[id]
}

// gonder, veriyi akisa parca parca yollar; her parcada istemcinin OKAY'ini bekler.
func (a *sAkis) gonder(v []byte) error {
	for len(v) > 0 {
		n := min(len(v), int(a.o.enBuyuk))
		if err := a.o.yaz(adb.Mesaj{Komut: adb.KomutWRTE, Arg0: a.biz, Arg1: a.karsi, Veri: append([]byte(nil), v[:n]...)}); err != nil {
			return err
		}
		select {
		case <-a.okay:
		case <-a.bitti:
			return io.ErrClosedPipe
		case <-time.After(10 * time.Second):
			return errors.New("sahteadb: istemci OKAY yollamadı")
		}
		v = v[n:]
	}
	return nil
}

func (a *sAkis) kapatVeBildir() {
	a.kapat.Do(func() { close(a.bitti) })
	_ = a.o.yaz(adb.Mesaj{Komut: adb.KomutCLSE, Arg0: a.biz, Arg1: a.karsi})
	a.o.mu.Lock()
	delete(a.o.akislar, a.biz)
	a.o.mu.Unlock()
}

func (s *Sunucu) yanit(servis, komut string) Yanit {
	s.mu.Lock()
	s.komutlar = append(s.komutlar, servis+": "+komut)
	f := s.ayar.Isleyici
	s.mu.Unlock()
	if f == nil {
		return Yanit{Hata: "sahteadb: işleyici yok\n", Kod: 127}
	}
	return f(servis, komut)
}

func kabukPaketi(kimlik byte, v []byte) []byte {
	b := make([]byte, 5+len(v))
	b[0] = kimlik
	b[1], b[2], b[3], b[4] = byte(len(v)), byte(len(v)>>8), byte(len(v)>>16), byte(len(v)>>24)
	copy(b[5:], v)
	return b
}

func (a *sAkis) calis(servis string) {
	s := a.o.s
	acil := func() bool {
		return a.o.yaz(adb.Mesaj{Komut: adb.KomutOKAY, Arg0: a.biz, Arg1: a.karsi}) == nil
	}
	reddet := func() {
		_ = a.o.yaz(adb.Mesaj{Komut: adb.KomutCLSE, Arg0: 0, Arg1: a.karsi})
		a.o.mu.Lock()
		delete(a.o.akislar, a.biz)
		a.o.mu.Unlock()
	}
	switch {
	case strings.HasPrefix(servis, "shell,v2,raw:") || strings.HasPrefix(servis, "shell,v2:"):
		_, komut, _ := strings.Cut(servis, ":")
		if !acil() {
			return
		}
		y := s.yanit("shell", komut)
		if y.Bekle > 0 {
			select {
			case <-time.After(y.Bekle):
			case <-a.bitti:
				return
			}
		}
		var b bytes.Buffer
		if y.Cikis != "" {
			b.Write(kabukPaketi(1, []byte(y.Cikis)))
		}
		if y.Hata != "" {
			b.Write(kabukPaketi(2, []byte(y.Hata)))
		}
		b.Write(kabukPaketi(3, []byte{byte(y.Kod)}))
		if a.gonder(b.Bytes()) == nil {
			a.kapatVeBildir()
		}
	case strings.HasPrefix(servis, "shell:"), strings.HasPrefix(servis, "exec:"):
		tur, komut, _ := strings.Cut(servis, ":")
		if !acil() {
			return
		}
		y := s.yanit(tur, komut)
		v := y.Ham
		if v == nil {
			v = []byte(y.Cikis + y.Hata)
		}
		if a.gonder(v) == nil {
			a.kapatVeBildir()
		}
	case servis == "sync:":
		if !acil() {
			return
		}
		a.esitle()
	default:
		reddet()
	}
}

// esitle, sync: akisinda SEND/DATA/DONE/QUIT'i isler.
func (a *sAkis) esitle() {
	s := a.o.s
	var tampon []byte
	oku := func(n int) ([]byte, bool) {
		for len(tampon) < n {
			select {
			case v := <-a.gelen:
				tampon = append(tampon, v...)
			case <-a.bitti:
				return nil, false
			case <-time.After(10 * time.Second):
				return nil, false
			}
		}
		v := tampon[:n]
		tampon = tampon[n:]
		return v, true
	}
	for {
		bas, ok := oku(8)
		if !ok {
			return
		}
		kimlik, n := string(bas[:4]), int(uint32(bas[4])|uint32(bas[5])<<8|uint32(bas[6])<<16|uint32(bas[7])<<24)
		switch kimlik {
		case "SEND":
			yk, ok := oku(n)
			if !ok {
				return
			}
			yol, _, _ := strings.Cut(string(yk), ",")
			var icerik []byte
			for {
				b2, ok := oku(8)
				if !ok {
					return
				}
				k2, n2 := string(b2[:4]), int(uint32(b2[4])|uint32(b2[5])<<8|uint32(b2[6])<<16|uint32(b2[7])<<24)
				if k2 == "DATA" {
					if n2 > 64<<10 {
						return
					}
					v, ok := oku(n2)
					if !ok {
						return
					}
					icerik = append(icerik, v...)
					continue
				}
				if k2 != "DONE" {
					return
				}
				break
			}
			s.mu.Lock()
			hata := s.ayar.GonderimHatasi
			if hata == "" {
				s.dosyalar[yol] = icerik
			}
			s.mu.Unlock()
			if hata != "" {
				msj := []byte(hata)
				_ = a.gonder(append([]byte{'F', 'A', 'I', 'L', byte(len(msj)), 0, 0, 0}, msj...))
				continue
			}
			if a.gonder([]byte{'O', 'K', 'A', 'Y', 0, 0, 0, 0}) != nil {
				return
			}
		case "QUIT":
			a.kapatVeBildir()
			return
		default:
			msj := []byte(fmt.Sprintf("bilinmeyen %q", kimlik))
			_ = a.gonder(append([]byte{'F', 'A', 'I', 'L', byte(len(msj)), 0, 0, 0}, msj...))
			a.kapatVeBildir()
			return
		}
	}
}

// AcikAnahtarlar, gelen RSAPUBLICKEY'lerin Android bicimidir.
func (s *Sunucu) AcikAnahtarlar() [][]byte {
	s.mu.Lock()
	defer s.mu.Unlock()
	return append([][]byte(nil), s.acikAnahtar...)
}
