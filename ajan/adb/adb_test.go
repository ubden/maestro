package adb_test

import (
	"bytes"
	"context"
	"crypto/rand"
	"encoding/binary"
	"errors"
	"math/big"
	"net"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"testing"
	"time"

	"github.com/ubden/maestro/ajan/adb"
	"github.com/ubden/maestro/ajan/adb/sahteadb"
)

var ortakAnahtar *adb.Anahtar

func anahtar(t *testing.T) *adb.Anahtar {
	t.Helper()
	if ortakAnahtar == nil {
		a, err := adb.AnahtarUret()
		if err != nil {
			t.Fatal(err)
		}
		ortakAnahtar = a
	}
	return ortakAnahtar
}

func sahte(t *testing.T, a sahteadb.Ayar) *sahteadb.Sunucu {
	t.Helper()
	s, err := sahteadb.Baslat(a)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(s.Kapat)
	return s
}

func yankici(servis, komut string) sahteadb.Yanit {
	switch {
	case komut == "echo merhaba":
		return sahteadb.Yanit{Cikis: "merhaba\n"}
	case komut == "hatali":
		return sahteadb.Yanit{Cikis: "yarım\n", Hata: "olmadı\n", Kod: 3}
	case strings.HasPrefix(komut, "uyu"):
		return sahteadb.Yanit{Cikis: "geç\n", Bekle: 5 * time.Second}
	case komut == "buyuk":
		v := make([]byte, 1<<20+77)
		for i := range v {
			v[i] = byte(i * 7)
		}
		return sahteadb.Yanit{Ham: v}
	}
	return sahteadb.Yanit{Hata: "yok\n", Kod: 127}
}

func TestMesajKodlama(t *testing.T) {
	var b bytes.Buffer
	m := adb.Mesaj{Komut: adb.KomutWRTE, Arg0: 7, Arg1: 9, Veri: []byte("merhaba")}
	if err := adb.MesajYaz(&b, m); err != nil {
		t.Fatal(err)
	}
	ham := b.Bytes()
	if len(ham) != 24+7 || binary.LittleEndian.Uint32(ham[20:]) != adb.KomutWRTE^0xffffffff {
		t.Fatalf("başlık: % x", ham[:24])
	}
	g, err := adb.MesajOku(bytes.NewReader(ham), true)
	if err != nil || g.Komut != m.Komut || g.Arg0 != 7 || g.Arg1 != 9 || string(g.Veri) != "merhaba" {
		t.Fatalf("geri okuma: %+v %v", g, err)
	}
	bozuk := append([]byte(nil), ham...)
	bozuk[20] ^= 1
	if _, err := adb.MesajOku(bytes.NewReader(bozuk), false); !errors.Is(err, adb.ErrProtokol) {
		t.Fatalf("sihirli sayı: %v", err)
	}
	bozuk = append([]byte(nil), ham...)
	bozuk[24] ^= 1 // yük değişti, sağlama tutmaz
	if _, err := adb.MesajOku(bytes.NewReader(bozuk), true); !errors.Is(err, adb.ErrProtokol) {
		t.Fatalf("sağlama: %v", err)
	}
	if _, err := adb.MesajOku(bytes.NewReader(bozuk), false); err != nil {
		t.Fatalf("yeni sürümde sağlama denetlenmez: %v", err)
	}
	buyuk := append([]byte(nil), ham[:24]...)
	binary.LittleEndian.PutUint32(buyuk[12:], 2<<20)
	if _, err := adb.MesajOku(bytes.NewReader(buyuk), false); !errors.Is(err, adb.ErrProtokol) {
		t.Fatalf("çok büyük yük: %v", err)
	}
	if adb.KomutAdi(adb.KomutCNXN) != "CNXN" || adb.KomutAdi(1) != "0x00000001" {
		t.Fatal("komut adı")
	}
}

func TestAndroidAcikAnahtar(t *testing.T) {
	a := anahtar(t)
	ham := a.AndroidBicimi()
	if adb.AndroidAnahtarBoyu != 524 {
		t.Fatalf("Android anahtar boyu %d, beklenen 524", adb.AndroidAnahtarBoyu)
	}
	if len(ham) != adb.AndroidAnahtarBoyu {
		t.Fatalf("boy %d", len(ham))
	}
	le := binary.LittleEndian
	if le.Uint32(ham[0:]) != 64 || le.Uint32(ham[520:]) != 65537 {
		t.Fatal("kelime sayısı ya da üstel")
	}
	// n0inv * n[0] ≡ -1 (mod 2^32)
	n0 := le.Uint32(ham[8:])
	if n0*le.Uint32(ham[4:]) != 0xffffffff {
		t.Fatalf("n0inv tutmuyor")
	}
	// R^2 mod n: modülle birlikte yeniden hesapla
	ters := func(x []byte) []byte {
		y := append([]byte(nil), x...)
		for i, j := 0, len(y)-1; i < j; i, j = i+1, j-1 {
			y[i], y[j] = y[j], y[i]
		}
		return y
	}
	n := new(big.Int).SetBytes(ters(ham[8:264]))
	rr := new(big.Int).SetBytes(ters(ham[264:520]))
	bek := new(big.Int).Exp(big.NewInt(2), big.NewInt(4096), n)
	if rr.Cmp(bek) != 0 {
		t.Fatal("R^2 mod n tutmuyor")
	}
	yuk := a.AcikAnahtarYuku("maestro@ana pc\x07")
	if yuk[len(yuk)-1] != 0 || !bytes.HasSuffix(yuk, []byte(" maestro@ana_pc_\x00")) {
		t.Fatalf("yük sonu: %q", yuk[len(yuk)-24:])
	}
	pub, ham2, ad, err := adb.AcikAnahtarYukuCoz(yuk)
	if err != nil || !bytes.Equal(ham2, ham) || ad != "maestro@ana_pc_" || pub.E != 65537 {
		t.Fatalf("çöz: %v %q", err, ad)
	}
	if !regexp.MustCompile(`^([0-9A-F]{2}:){15}[0-9A-F]{2}$`).MatchString(a.ParmakIzi()) {
		t.Fatalf("parmak izi biçimi: %s", a.ParmakIzi())
	}
	jeton := make([]byte, 20)
	_, _ = rand.Read(jeton)
	imza, err := a.Imzala(jeton)
	if err != nil || !adb.ImzaDogrula(pub, jeton, imza) {
		t.Fatalf("imza: %v", err)
	}
	if _, err := a.Imzala(make([]byte, 19)); err == nil {
		t.Fatal("20 bayttan farklı jeton imzalanmamalı")
	}
	bozuk := append([]byte(nil), ham...)
	bozuk[300] ^= 1
	if _, err := adb.AndroidAcikAnahtarCoz(bozuk); err == nil {
		t.Fatal("tutarsız anahtar kabul edildi")
	}
}

func TestAnahtarYukle(t *testing.T) {
	d := t.TempDir()
	yol := filepath.Join(d, "tv", "adb.pem")
	var yazilan []string
	yaz := func(y string, v []byte) error {
		yazilan = append(yazilan, y)
		if err := os.MkdirAll(filepath.Dir(y), 0o700); err != nil {
			return err
		}
		return os.WriteFile(y, v, 0o600)
	}
	a, yeni, err := adb.AnahtarYukle(yol, yaz)
	if err != nil || !yeni || len(yazilan) != 1 {
		t.Fatalf("ilk: %v %v %v", err, yeni, yazilan)
	}
	b, yeni, err := adb.AnahtarYukle(yol, yaz)
	if err != nil || yeni || len(yazilan) != 1 || b.ParmakIzi() != a.ParmakIzi() {
		t.Fatalf("ikinci: %v %v", err, yeni)
	}
	ham, _ := os.ReadFile(yol)
	if !bytes.HasPrefix(ham, []byte("-----BEGIN PRIVATE KEY-----")) {
		t.Fatal("PKCS#8 PEM değil")
	}
	if err := os.WriteFile(yol, []byte("bozuk"), 0o600); err != nil {
		t.Fatal(err)
	}
	if _, _, err := adb.AnahtarYukle(yol, yaz); err == nil {
		t.Fatal("bozuk anahtar dosyası sessizce yenilenmemeli (eşleşme kaybolur)")
	}
}

func TestElSikisma(t *testing.T) {
	a := anahtar(t)
	ctx := context.Background()

	t.Run("eşleşmemiş: anahtar gönderilmez", func(t *testing.T) {
		s := sahte(t, sahteadb.Ayar{Isleyici: yankici})
		_, err := adb.Baglan(ctx, s.Adres(), adb.Ayar{Anahtar: a})
		if !errors.Is(err, adb.ErrYetkisiz) {
			t.Fatalf("hata: %v", err)
		}
		if s.AnahtarIstekleri() != 0 {
			t.Fatal("eşleşme istenmeden açık anahtar gönderildi (televizyonda pencere açılırdı)")
		}
	})

	t.Run("eşleşme: onay kabul, sonra yalnız imza", func(t *testing.T) {
		s := sahte(t, sahteadb.Ayar{Isleyici: yankici, Onay: sahteadb.OnayKabul})
		var iz string
		b, err := adb.Baglan(ctx, s.Adres(), adb.Ayar{Anahtar: a, AnahtarAdi: "maestro@sinama", EslesmeIste: true, OnayBekleniyor: func(p string) { iz = p }})
		if err != nil {
			t.Fatal(err)
		}
		b.Kapat()
		if iz != a.ParmakIzi() || s.AnahtarIstekleri() != 1 {
			t.Fatalf("parmak izi %q, istek %d", iz, s.AnahtarIstekleri())
		}
		b, err = adb.Baglan(ctx, s.Adres(), adb.Ayar{Anahtar: a})
		if err != nil {
			t.Fatalf("hatırlanan anahtarla imza: %v", err)
		}
		if !b.Ozellik("shell_v2") || !strings.Contains(b.Banner(), "ro.product.model=AFT Sahte") {
			t.Fatalf("banner: %q", b.Banner())
		}
		b.Kapat()
		if s.AnahtarIstekleri() != 1 {
			t.Fatal("ikinci bağlantıda yeniden anahtar gönderildi")
		}
	})

	t.Run("onay bekleniyor", func(t *testing.T) {
		s := sahte(t, sahteadb.Ayar{Onay: sahteadb.OnayBekle})
		bas := time.Now()
		_, err := adb.Baglan(ctx, s.Adres(), adb.Ayar{Anahtar: a, EslesmeIste: true, OnayBekleme: 300 * time.Millisecond})
		if !errors.Is(err, adb.ErrOnayBekleniyor) {
			t.Fatalf("hata: %v", err)
		}
		if time.Since(bas) > 4*time.Second {
			t.Fatal("onay beklemesi uzadı")
		}
	})

	t.Run("onay reddedildi", func(t *testing.T) {
		s := sahte(t, sahteadb.Ayar{Onay: sahteadb.OnayReddet})
		_, err := adb.Baglan(ctx, s.Adres(), adb.Ayar{Anahtar: a, EslesmeIste: true, OnayBekleme: 3 * time.Second})
		if !errors.Is(err, adb.ErrOnayReddedildi) {
			t.Fatalf("hata: %v", err)
		}
	})

	t.Run("TLS isteyen cihaz", func(t *testing.T) {
		s := sahte(t, sahteadb.Ayar{TLS: true})
		if _, err := adb.Baglan(ctx, s.Adres(), adb.Ayar{Anahtar: a, EslesmeIste: true}); !errors.Is(err, adb.ErrTLS) {
			t.Fatalf("hata: %v", err)
		}
	})

	t.Run("kapalı port", func(t *testing.T) {
		ln, _ := net.Listen("tcp", "127.0.0.1:0")
		adres := ln.Addr().String()
		ln.Close()
		_, err := adb.Baglan(ctx, adres, adb.Ayar{Anahtar: a, Sure: time.Second})
		var bh *adb.BaglanmaHatasi
		if !errors.As(err, &bh) {
			t.Fatalf("hata: %v", err)
		}
	})

	t.Run("bağlam kesilince el sıkışma durur", func(t *testing.T) {
		s := sahte(t, sahteadb.Ayar{Onay: sahteadb.OnayBekle})
		c, iptal := context.WithTimeout(ctx, 200*time.Millisecond)
		defer iptal()
		bas := time.Now()
		_, err := adb.Baglan(c, s.Adres(), adb.Ayar{Anahtar: a, EslesmeIste: true, OnayBekleme: time.Minute})
		if err == nil || time.Since(bas) > 3*time.Second {
			t.Fatalf("hata %v, süre %v", err, time.Since(bas))
		}
	})
}

func yetkili(t *testing.T, ayar sahteadb.Ayar) (*sahteadb.Sunucu, *adb.Baglanti) {
	t.Helper()
	s := sahte(t, ayar)
	s.Yetkilendir(anahtar(t).AndroidBicimi())
	b, err := adb.Baglan(context.Background(), s.Adres(), adb.Ayar{Anahtar: anahtar(t)})
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { b.Kapat() })
	return s, b
}

func TestKabukVeExec(t *testing.T) {
	ctx := context.Background()
	s, b := yetkili(t, sahteadb.Ayar{Isleyici: yankici, EnBuyuk: 4096})
	r, err := b.Kabuk(ctx, "echo merhaba", 0)
	if err != nil || string(r.Cikis) != "merhaba\n" || r.Kod != 0 || !r.KodVar {
		t.Fatalf("echo: %+v %v", r, err)
	}
	r, err = b.Kabuk(ctx, "hatali", 0)
	if err != nil || string(r.Cikis) != "yarım\n" || string(r.Hata) != "olmadı\n" || r.Kod != 3 {
		t.Fatalf("hatali: %+v %v", r, err)
	}
	var v bytes.Buffer
	n, err := b.Calistir(ctx, "buyuk", &v, 4<<20)
	bek := yankici("exec", "buyuk").Ham
	if err != nil || n != int64(len(bek)) || !bytes.Equal(v.Bytes(), bek) {
		t.Fatalf("exec: %d %v", n, err)
	}
	if _, err := b.Calistir(ctx, "buyuk", &bytes.Buffer{}, 1000); !errors.Is(err, adb.ErrCiktiBuyuk) {
		t.Fatalf("sınır: %v", err)
	}
	// aynı bağlantıda eşzamanlı iki komut
	hata := make(chan error, 2)
	for i := 0; i < 2; i++ {
		go func() {
			r, err := b.Kabuk(ctx, "echo merhaba", 0)
			if err == nil && string(r.Cikis) != "merhaba\n" {
				err = errors.New("çıktı karıştı")
			}
			hata <- err
		}()
	}
	for i := 0; i < 2; i++ {
		if err := <-hata; err != nil {
			t.Fatal(err)
		}
	}
	// bağlam kesilirse komut beklenmez
	c, iptal := context.WithTimeout(ctx, 150*time.Millisecond)
	defer iptal()
	bas := time.Now()
	if _, err := b.Kabuk(c, "uyu 5", 0); err == nil || time.Since(bas) > 2*time.Second {
		t.Fatalf("iptal: %v %v", err, time.Since(bas))
	}
	if r, err := b.Kabuk(ctx, "echo merhaba", 0); err != nil || r.Kod != 0 {
		t.Fatalf("iptalden sonra bağlantı sağlam olmalı: %v", err)
	}
	if k := s.Komutlar(); len(k) < 5 || k[0] != "shell: echo merhaba" || k[2] != "exec: buyuk" {
		t.Fatalf("komut kaydı: %q", k)
	}
}

func TestEskiCihaz(t *testing.T) {
	// shell_v2 yok, eski protokol sürümü (sağlama denetlenir), küçük yük.
	_, b := yetkili(t, sahteadb.Ayar{Isleyici: yankici, Ozellikler: []string{"cmd"}, Surum: adb.SurumEski, EnBuyuk: 4096})
	r, err := b.Kabuk(context.Background(), "echo merhaba", 0)
	if err != nil || string(r.Cikis) != "merhaba\n" || r.KodVar {
		t.Fatalf("eski shell: %+v %v", r, err)
	}
	if b.Surum() != adb.SurumEski {
		t.Fatal("sürüm")
	}
}

func TestGonder(t *testing.T) {
	ctx := context.Background()
	s, b := yetkili(t, sahteadb.Ayar{Isleyici: yankici, EnBuyuk: 4096})
	veri := make([]byte, 200<<10+13)
	_, _ = rand.Read(veri)
	if err := b.Gonder(ctx, "/data/local/tmp/maestro-ab.apk", 0o644, bytes.NewReader(veri), time.Unix(1700000000, 0)); err != nil {
		t.Fatal(err)
	}
	if !bytes.Equal(s.Dosyalar()["/data/local/tmp/maestro-ab.apk"], veri) {
		t.Fatal("gönderilen dosya tutmuyor")
	}
	if err := b.Gonder(ctx, "/data/local/tmp/bos.apk", 0o644, bytes.NewReader(nil), time.Now()); err != nil {
		t.Fatal(err)
	}
	if v, ok := s.Dosyalar()["/data/local/tmp/bos.apk"]; !ok || len(v) != 0 {
		t.Fatal("boş dosya")
	}
	s.AyarDegistir(func(a *sahteadb.Ayar) { a.GonderimHatasi = "Read-only file system" })
	var gh *adb.GonderimHatasi
	if err := b.Gonder(ctx, "/system/x.apk", 0o644, bytes.NewReader([]byte("x")), time.Now()); !errors.As(err, &gh) || gh.Ileti != "Read-only file system" {
		t.Fatalf("FAIL: %v", err)
	}
	for _, kotu := range []string{"goreli.apk", "/a,b.apk", "/a\nb"} {
		if err := b.Gonder(ctx, kotu, 0o644, bytes.NewReader(nil), time.Now()); err == nil {
			t.Fatalf("geçersiz yol kabul edildi: %q", kotu)
		}
	}
}

func TestBaglantiKopunca(t *testing.T) {
	s, b := yetkili(t, sahteadb.Ayar{Isleyici: yankici})
	s.Kapat()
	if _, err := b.Kabuk(context.Background(), "echo merhaba", 0); err == nil {
		t.Fatal("kopan bağlantıda komut başarılı göründü")
	}
}
