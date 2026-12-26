//go:build windows

package sinama

import (
	"bufio"
	"context"
	"encoding/json"
	"fmt"
	"log"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"strconv"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/ubden/maestro/ajan/istemci"
	"github.com/ubden/maestro/ajan/masavekil"
	"github.com/ubden/maestro/ajan/oturum"
	"github.com/ubden/maestro/ajan/oturumipc"
	"github.com/ubden/maestro/ajan/servis"
	"github.com/ubden/maestro/protokol"
	"github.com/ubden/maestro/sunucu/komut"
	"github.com/ubden/maestro/sunucu/merkez"
)

const servisSurumu = "sinama-servis"

func init() {
	// TestMain bu islevi "oturum-yardimcisi" ile cagrilinca calistirir: sinama
	// ikilisi oturum parcasi olur. kilitle gercek LockWorkStation yerine
	// MAESTRO_SINAMA_KILIT dosyasina satir yazar (bu is istasyonu KILITLENMEZ).
	oturumYardimcisi = func(arg []string) int {
		os.Setenv("MAESTRO_SINAMA_YARDIMCI", "parca")
		dosya := os.Getenv("MAESTRO_SINAMA_KILIT")
		s := oturum.Secenekler{Istemci: func(a *istemci.Ayar) {
			a.Kilitle = func() error {
				f, err := os.OpenFile(dosya, os.O_CREATE|os.O_APPEND|os.O_WRONLY, 0o600)
				if err != nil {
					return err
				}
				defer f.Close()
				_, err = fmt.Fprintf(f, "kilitle %d\n", os.Getpid())
				return err
			}
		}}
		// Asama 7.3 (masa_windows_test.go): parca masa vekilini acar ve
		// adresini dosyaya yazar; servisten gelen boru trafigini kaydeder.
		if kayit := os.Getenv("MAESTRO_SINAMA_BORU_KAYIT"); kayit != "" {
			if f, err := os.OpenFile(kayit, os.O_CREATE|os.O_APPEND|os.O_WRONLY, 0o600); err == nil {
				s.BoruKaydi = f
			}
		}
		if adresDosyasi := os.Getenv("MAESTRO_SINAMA_MASA_VEKIL"); adresDosyasi != "" {
			s.Basladi = func(b *oturum.MasaBiletci) func() {
				v, err := masavekil.Baslat(masavekil.Ayar{Bilet: b.BiletAl})
				if err != nil {
					return nil
				}
				_ = os.WriteFile(adresDosyasi+".tmp", []byte(v.Adres()), 0o600)
				_ = os.Rename(adresDosyasi+".tmp", adresDosyasi)
				return func() { _ = v.Kapat() }
			}
		}
		// Asama 7.5 (masa_zincir_windows_test.go): parca masa denetleyicisini
		// sahte alkis ve sahte sayfayla calistirir.
		if masaYardimciKancasi != nil && os.Getenv("MAESTRO_SINAMA_MASA_DENETIM") != "" {
			s.Masa = masaYardimciKancasi
		}
		// Asama 9 (girdi_windows_test.go): parca kumandayi sahte arkayla
		// calistirir; verilecek girdi dosyaya kaydedilir, hicbiri verilmez.
		if kumandaYardimciKancasi != nil && os.Getenv("MAESTRO_SINAMA_KUMANDA") != "" {
			s.Kumanda = kumandaYardimciKancasi
		}
		return oturum.CalistirSecenekli(arg, servisSurumu, s)
	}
}

// olayToplayici, merkezin olay akisini (SSE) arka planda okur.
type olayToplayici struct {
	mu     sync.Mutex
	olaylr []protokol.Olay
}

func (o *ortam) olaylariTopla(t *testing.T) *olayToplayici {
	t.Helper()
	ot := &olayToplayici{}
	ctx, iptal := context.WithCancel(context.Background())
	t.Cleanup(iptal)
	istek, _ := http.NewRequestWithContext(ctx, "GET", o.sunucu.URL+"/yerel/olaylar", nil)
	istek.Header.Set(protokol.BaslikYerel, o.anahtar)
	yanit, err := http.DefaultClient.Do(istek)
	if err != nil {
		t.Fatal(err)
	}
	go func() {
		defer yanit.Body.Close()
		s := bufio.NewScanner(yanit.Body)
		for s.Scan() {
			if v, ok := strings.CutPrefix(s.Text(), "data: "); ok {
				var ol protokol.Olay
				if json.Unmarshal([]byte(v), &ol) == nil {
					ot.mu.Lock()
					ot.olaylr = append(ot.olaylr, ol)
					ot.mu.Unlock()
				}
			}
		}
	}()
	return ot
}

func (ot *olayToplayici) bul(tur, ajan string) *protokol.Olay {
	ot.mu.Lock()
	defer ot.mu.Unlock()
	for i := range ot.olaylr {
		if ot.olaylr[i].Olay == tur && ot.olaylr[i].Ajan == ajan {
			o := ot.olaylr[i]
			return &o
		}
	}
	return nil
}

// calisanServis, onplan kipinde ayni surecte calisan servis mantigidir.
type calisanServis struct {
	s      *servis.Servis
	onek   string
	kilit  string
	gunluk *guvenliTampon
	iptal  context.CancelFunc
	bitti  chan error    // Calistir'in sonucu (bir kez okunur)
	durdu  chan struct{} // Calistir donunce kapanir
}

func servisBaslat(t *testing.T, a *calisanAjan, ayarla ...func(*servis.Ayar)) *calisanServis {
	t.Helper()
	exe, err := os.Executable()
	if err != nil {
		t.Fatal(err)
	}
	cs := &calisanServis{
		onek:   fmt.Sprintf("maestro-sinama-%d-%d", os.Getpid(), time.Now().UnixNano()),
		kilit:  filepath.Join(t.TempDir(), "kilit.txt"),
		gunluk: &guvenliTampon{},
		bitti:  make(chan error, 1),
		durdu:  make(chan struct{}),
	}
	ayar := servis.Ayar{
		VeriDizini: a.dizin, Surum: servisSurumu, Gunluk: log.New(cs.gunluk, "", log.Ltime), Onplan: true, BoruOneki: cs.onek,
		YardimciKomutu: func(onek string) *exec.Cmd {
			c := exec.Command(exe, "oturum-yardimcisi", "--boru-onek", onek, "--onplan", "--tepsisiz")
			c.Env = append(os.Environ(), "MAESTRO_SINAMA_KILIT="+cs.kilit, sinamaKokDegiskeni+"="+strconv.Itoa(os.Getpid()))
			return c
		},
	}
	for _, f := range ayarla {
		f(&ayar)
	}
	s, err := servis.Yeni(ayar)
	if err != nil {
		t.Fatal(err)
	}
	cs.s = s
	ctx, iptal := context.WithCancel(context.Background())
	cs.iptal = iptal
	go func() {
		cs.bitti <- s.Calistir(ctx)
		close(cs.durdu)
	}()
	t.Cleanup(func() {
		// Baglam iptaliyle durma (VedaKapanis) oturum parcalarini kapatmaz
		// (isletim sistemi kapanirken zaten kapanirlar); sinama ikilisinin
		// kopyasi olan parcalar yasarsa go test ikiliyi silemez. Bu yuzden
		// parcalarin pid'leri durmadan once alinip sonra sonlandirilir.
		var parcalar []int
		for _, o := range s.Durum().Oturumlar {
			if o.YardimciPID != 0 {
				parcalar = append(parcalar, int(o.YardimciPID))
				surecKaydet(int(o.YardimciPID))
			}
		}
		iptal()
		select {
		case <-cs.durdu:
		case <-time.After(20 * time.Second):
		}
		for _, pid := range parcalar {
			surecOldur(pid)
		}
		if t.Failed() {
			t.Logf("servis gunlugu:\n%s", cs.gunluk.String())
		}
	})
	return cs
}

// parcaBekle, oturum parcasinin bagli olmasini bekler ve PID'ini dondurur.
func (cs *calisanServis) parcaBekle(t *testing.T, haric uint32) (uint32, uint32) {
	t.Helper()
	var pid, kimlik uint32
	bekle(t, 30*time.Second, "oturum parcasi baglanmadi", func() bool {
		for _, o := range cs.s.Durum().Oturumlar {
			if o.Yardimci && o.YardimciPID != 0 && o.YardimciPID != haric {
				pid, kimlik = o.YardimciPID, o.Kimlik
				return true
			}
		}
		return false
	})
	return pid, kimlik
}

func yetenekVar(b protokol.Bilgi, y string) bool {
	for _, v := range b.Yetenekler {
		if v == y {
			return true
		}
	}
	return false
}

func TestServisOnplanUctanUca(t *testing.T) {
	o := yeniOrtam(t, func(a *merkez.Ayar) { a.KopmaSuresi = 1500 * time.Millisecond })
	olaylar := o.olaylariTopla(t)
	a := o.ajanKaydet("Servis PC", "")
	cs := servisBaslat(t, a)
	id := a.kimlik.AjanID
	o.cevrimiciBekle(id, true)
	pid, kimlik := cs.parcaBekle(t, 0)
	if kimlik != oturumipc.GecerliOturum() {
		t.Fatalf("parca bu oturumda olmali: %d", kimlik)
	}

	t.Run("bilgi: oturum yetenegi, kilit ve oturum listesi merkezde", func(t *testing.T) {
		bekle(t, 10*time.Second, "merkez oturum bilgisini almadi", func() bool {
			b := o.ajanBul(id).Bilgi
			return yetenekVar(b, protokol.YetenekOturum) && b.Kilitli != nil && len(b.Oturumlar) == 1 && b.Oturumlar[0].Yardimci
		})
		b := o.ajanBul(id).Bilgi
		if *b.Kilitli || b.Oturumlar[0].Kimlik != kimlik || b.Kullanici == "" {
			t.Fatalf("bilgi: %#v", b)
		}
	})

	t.Run("kabuk parcada calisir ve akar", func(t *testing.T) {
		s := o.gorevAkit(protokol.GorevIstegi{Ajan: id, Tur: protokol.TurKabuk, Arg: kabukArg(t, "echo bir& ping -n 3 127.0.0.1 >nul & echo %MAESTRO_SINAMA_YARDIMCI%")})
		if s.durum != 200 || s.bitti.Kod != 0 || s.bitti.Hata != "" {
			t.Fatalf("gorev: %#v %#v err=%q", s, s.bitti, s.err)
		}
		if strings.Join(strings.Fields(s.out), " ") != "bir parca" {
			t.Fatalf("cikti parcadan gelmeli: %q", s.out)
		}
		if fark := s.bitisAni.Sub(s.ilkCikti); fark < 700*time.Millisecond {
			t.Fatalf("cikti akmadi: %v", fark)
		}
		e := o.gorevAkit(protokol.GorevIstegi{Ajan: id, Tur: protokol.TurKabuk, Arg: kabukArg(t, "echo hata 1>&2 & exit 3")})
		if e.bitti.Kod != 3 || strings.TrimSpace(e.err) != "hata" {
			t.Fatalf("exit 3: %#v err=%q", e.bitti, e.err)
		}
	})

	t.Run("sistem:true serviste calisir", func(t *testing.T) {
		arg, _ := json.Marshal(protokol.KabukArg{Komut: "echo %MAESTRO_SINAMA_YARDIMCI%", Kabuk: protokol.KabukCmd, Sistem: true})
		s := o.gorevAkit(protokol.GorevIstegi{Ajan: id, Tur: protokol.TurKabuk, Arg: arg})
		if s.bitti.Kod != 0 || strings.TrimSpace(s.out) != "%MAESTRO_SINAMA_YARDIMCI%" {
			t.Fatalf("sistem:true serviste calismali: %#v out=%q", s.bitti, s.out)
		}
	})

	t.Run("kilitle parcaya gider (sahte)", func(t *testing.T) {
		kod, out, errc := o.komut("kilitle", "--ajan", id)
		if kod != 0 || !strings.Contains(out, "kilitlendi") {
			t.Fatalf("kilitle: kod=%d out=%q err=%q", kod, out, errc)
		}
		ham, err := os.ReadFile(cs.kilit)
		if err != nil || strings.TrimSpace(string(ham)) != fmt.Sprintf("kilitle %d", pid) {
			t.Fatalf("kilit sahtesi parcada cagrilmali (PID %d): %q %v", pid, ham, err)
		}
		// Olmayan kullanici: oturum_yok.
		kod, _, errc = o.komut("kilitle", "--ajan", id, "--oturum", "boyle-biri-yok")
		if kod != komut.CikisOturumYok || !strings.Contains(errc, "oturum") {
			t.Fatalf("olmayan oturum: kod=%d err=%q", kod, errc)
		}
	})

	t.Run("oturum_bilgi", func(t *testing.T) {
		kod, out, errc := o.komut("oturumlar", "--ajan", id, "--json")
		var s protokol.OturumBilgiSonuc
		if kod != 0 || json.Unmarshal([]byte(out), &s) != nil || len(s.Oturumlar) != 1 || !s.Oturumlar[0].Yardimci || s.Oturumlar[0].Kimlik != kimlik {
			t.Fatalf("oturumlar: kod=%d out=%q err=%q", kod, out, errc)
		}
	})

	t.Run("zaman asimi parcadaki surec agacini oldurur", func(t *testing.T) {
		basla := time.Now()
		s := o.gorevAkit(protokol.GorevIstegi{Ajan: id, Tur: protokol.TurKabuk, Arg: kabukArg(t, agacKomutu(t)), ZamanAsimiSn: 4})
		if s.bitti.Kod != -1 || s.bitti.Hata != protokol.HataZamanAsimi {
			t.Fatalf("zaman_asimi beklenirdi: %#v out=%q err=%q", s.bitti, s.out, s.err)
		}
		if g := time.Since(basla); g < 3900*time.Millisecond || g > 20*time.Second {
			t.Fatalf("sure: %v", g)
		}
		e, c := agacPidleri(t, s.out)
		agacOlduBekle(t, e, c)
	})

	t.Run("iptal parcadaki surec agacini oldurur", func(t *testing.T) {
		gorev := o.gorevBaslat(protokol.GorevIstegi{Ajan: id, Tur: protokol.TurKabuk, Arg: kabukArg(t, agacKomutu(t)), ZamanAsimiSn: 120})
		var d protokol.GorevDurumu
		bekle(t, 20*time.Second, "yardimci baslamadi", func() bool {
			d = o.gorevDurumu(gorev)
			return agacDeseni.MatchString(ciktiMetni(d, "out"))
		})
		e, c := agacPidleri(t, ciktiMetni(d, "out"))
		yanit := o.yerel("POST", "/yerel/gorev/"+gorev+"/iptal", nil)
		yanit.Body.Close()
		d = o.gorevBitisiniBekle(gorev, 20*time.Second)
		if d.Kod != -1 || d.Hata != protokol.HataIptal {
			t.Fatalf("iptal: %#v", d)
		}
		agacOlduBekle(t, e, c)
	})

	t.Run("komut satiri parcada calistirir", func(t *testing.T) {
		kod, out, errc := o.komut("calistir", "--ajan", id, "--kabuk", "cmd", "--", "echo", "merhaba %MAESTRO_SINAMA_YARDIMCI%")
		if kod != 0 || strings.TrimSpace(out) != "merhaba parca" {
			t.Fatalf("calistir: kod=%d out=%q err=%q", kod, out, errc)
		}
	})

	t.Run("olen parca yeniden baslatilir", func(t *testing.T) {
		if err := cs.s.ParcaSonlandir(kimlik); err != nil {
			t.Fatal(err)
		}
		bekle(t, 10*time.Second, "eski parca olmedi", func() bool { return !surecYasiyor(int(pid)) })
		yeni, _ := cs.parcaBekle(t, pid)
		if yeni == pid {
			t.Fatal("yeni parca baska PID'li olmali")
		}
		bekle(t, 10*time.Second, "yeni parca gorev calistirmadi", func() bool {
			s := o.gorevAkit(protokol.GorevIstegi{Ajan: id, Tur: protokol.TurKabuk, Arg: kabukArg(t, "echo %MAESTRO_SINAMA_YARDIMCI%")})
			return s.bitti.Kod == 0 && strings.TrimSpace(s.out) == "parca"
		})
		if d := cs.s.Durum(); len(d.Oturumlar) != 1 || d.Oturumlar[0].YenidenSayi < 1 {
			t.Fatalf("yeniden baslatma sayilmali: %#v", d.Oturumlar)
		}
		pid = yeni
	})

	t.Run("durdurma kodu: yanlis reddedilir, dogru servisi veda ile durdurur", func(t *testing.T) {
		// Kod yokken.
		y, err := servis.Iste(context.Background(), cs.onek, true, false, oturumipc.Istek{Komut: oturumipc.KomutDurdur, Kod: "AAAA-AAAA"})
		if err != nil || y.Tamam || y.Hata != oturumipc.HataKodYok {
			t.Fatalf("kod yokken: %#v %v", y, err)
		}
		kod, out, errc := o.komut("durdurma-kodu", id, "--sure", "2m", "--json")
		var dk protokol.DurdurmaKoduYaniti
		if kod != 0 || json.Unmarshal([]byte(out), &dk) != nil || len(dk.Kod) != 9 {
			t.Fatalf("durdurma-kodu: kod=%d out=%q err=%q", kod, out, errc)
		}
		// Servis kodu (yalniz varligini) tepsiye ve duruma yansitir.
		bekle(t, 5*time.Second, "durumda kod gorunmedi", func() bool {
			d := cs.s.Durum()
			return d.Kod != nil && d.Kod.Islem == protokol.IslemDurdur
		})
		// Durum borusu (yonetici olmayan) durduramaz.
		y, err = servis.Iste(context.Background(), cs.onek, false, false, oturumipc.Istek{Komut: oturumipc.KomutDurdur, Kod: dk.Kod})
		if err != nil || y.Tamam || y.Hata != oturumipc.HataYasak {
			t.Fatalf("durum borusu durdurmamali: %#v %v", y, err)
		}
		// Yanlis kod.
		y, err = servis.Iste(context.Background(), cs.onek, true, false, oturumipc.Istek{Komut: oturumipc.KomutDurdur, Kod: "ZZZZ-ZZZZ"})
		if err != nil || y.Tamam || y.Hata != oturumipc.HataKodGecersiz {
			t.Fatalf("yanlis kod: %#v %v", y, err)
		}
		// Durdurma kodu kaldirmaya yetmez.
		y, _ = servis.Iste(context.Background(), cs.onek, true, false, oturumipc.Istek{Komut: oturumipc.KomutKaldir, Kod: dk.Kod})
		if y.Tamam || y.Hata != oturumipc.HataKodYok {
			t.Fatalf("durdurma kodu kaldirmamali: %#v", y)
		}
		// Dogru kod (kucuk harf ve tiresiz de olur).
		y, err = servis.Iste(context.Background(), cs.onek, true, false, oturumipc.Istek{Komut: oturumipc.KomutDurdur, Kod: strings.ToLower(strings.ReplaceAll(dk.Kod, "-", ""))})
		if err != nil || !y.Tamam {
			t.Fatalf("dogru kod: %#v %v", y, err)
		}
		select {
		case err := <-cs.bitti:
			if err != nil {
				t.Fatalf("servis hatayla durdu: %v", err)
			}
		case <-time.After(20 * time.Second):
			t.Fatal("servis durmadi")
		}
		o.cevrimiciBekle(id, false)
		bekle(t, 5*time.Second, "veda olayi gelmedi", func() bool {
			v := olaylar.bul(protokol.OlayVeda, id)
			return v != nil && v.Neden == protokol.VedaDurduruldu
		})
		// Parca kapan alip cikar.
		bekle(t, 10*time.Second, "parca kapanmadi", func() bool { return !surecYasiyor(int(pid)) })
		// Bekleme suresi (1,5 sn) gecse de beklenmedik kopus olayi yok.
		time.Sleep(2500 * time.Millisecond)
		if b := olaylar.bul(protokol.OlayBeklenmedikKoptu, id); b != nil {
			t.Fatalf("veda eden servis icin beklenmedik kopus olmamali: %#v", b)
		}
		if strings.Contains(cs.gunluk.String(), strings.ReplaceAll(dk.Kod, "-", "")) || strings.Contains(o.merkezGunluk.String(), strings.ReplaceAll(dk.Kod, "-", "")) {
			t.Fatal("kod gunluklere yazilmamali")
		}
	})
}

// Veda etmeden kopan ajan (surec oldurulmus gibi) icin merkez bekleme
// suresinden sonra ajan_beklenmedik_koptu yayinlar; geri donen icin yayinlamaz.
func TestBeklenmedikKopusOlayi(t *testing.T) {
	o := yeniOrtam(t, func(a *merkez.Ayar) { a.KopmaSuresi = 1500 * time.Millisecond })
	olaylar := o.olaylariTopla(t)
	a := o.ajanBaslat("", "Kopan")
	a.durdur(t) // baglam iptali: veda yok, baglanti kesilir
	o.cevrimiciBekle(a.kimlik.AjanID, false)
	bekle(t, 10*time.Second, "beklenmedik kopus olayi gelmedi", func() bool {
		return olaylar.bul(protokol.OlayBeklenmedikKoptu, a.kimlik.AjanID) != nil
	})
	ol := olaylar.bul(protokol.OlayBeklenmedikKoptu, a.kimlik.AjanID)
	if ol.Ad != "Kopan" || ol.Neden == "" || ol.SonGorulme.IsZero() {
		t.Fatalf("olay: %#v", ol)
	}

	// Geri donen ajan: olay yok.
	b := o.ajanBaslat("", "Donen")
	b.durdur(t)
	o.cevrimiciBekle(b.kimlik.AjanID, false)
	b.baslat()
	t.Cleanup(b.kapatVeBekle)
	o.cevrimiciBekle(b.kimlik.AjanID, true)
	time.Sleep(2500 * time.Millisecond)
	if ol := olaylar.bul(protokol.OlayBeklenmedikKoptu, b.kimlik.AjanID); ol != nil {
		t.Fatalf("sure icinde donen ajan icin olay olmamali: %#v", ol)
	}

	// Konsol ajani da Veda ile ayrilirsa olay yok.
	c := o.ajanBaslat("", "Vedali")
	o.cevrimiciBekle(c.kimlik.AjanID, true) // Veda bağlı ajandan gider; bağlanmadan çağrılırsa "merkeze bağlı değil" (CI'da oynaktı)
	if err := c.ist.Veda(protokol.VedaDurduruldu, 0); err != nil {
		t.Fatalf("veda: %v", err)
	}
	o.cevrimiciBekle(c.kimlik.AjanID, false)
	time.Sleep(2500 * time.Millisecond)
	if ol := olaylar.bul(protokol.OlayBeklenmedikKoptu, c.kimlik.AjanID); ol != nil {
		t.Fatalf("veda eden konsol ajani icin olay olmamali: %#v", ol)
	}
	if v := olaylar.bul(protokol.OlayVeda, c.kimlik.AjanID); v == nil || v.Neden != protokol.VedaDurduruldu {
		t.Fatalf("veda olayi: %#v", v)
	}
	// Veda eden ajan yeniden baglanmaz (Surdur'e dek).
	if c.ist.Bagli() {
		t.Fatal("veda eden ajan bagli kalmamali")
	}
	c.ist.Surdur()
	o.cevrimiciBekle(c.kimlik.AjanID, true)
}

// Gorev 3.6: onplan kipinde koruma denetimi kendiliginden HIC calismaz (bu
// makinenin guvenlik duvarina ve Defender'ina dokunulmaz); verilen denetimin
// sonucu ise bilgi.koruma olarak merkeze gider, saklanir ve komutta gorunur.
func TestServisKorumaBilgisi(t *testing.T) {
	o := yeniOrtam(t)

	a := o.ajanKaydet("Korumasiz", "")
	cs := servisBaslat(t, a, func(s *servis.Ayar) { s.KorumaGecikmesi = time.Millisecond })
	o.cevrimiciBekle(a.kimlik.AjanID, true)
	time.Sleep(1500 * time.Millisecond)
	if k := cs.s.Durum().Koruma; k != nil {
		t.Fatalf("önplan kipinde denetim çalışmamalı: %#v", k)
	}
	if k := o.ajanBul(a.kimlik.AjanID).Bilgi.Koruma; k != nil {
		t.Fatalf("merkezde koruma olmamalı: %#v", k)
	}

	b := o.ajanKaydet("Korumali", "")
	cagri := make(chan struct{}, 4)
	sahte := protokol.KorumaBilgisi{GuvenlikDuvari: protokol.KorumaEklendi, Defender: protokol.KorumaYonetiliyor,
		Ayrinti: "Güvenlik duvarı: kurallar eklendi. Defender: dışlamalar ilkeyle yönetiliyor", Zaman: time.Now().UTC().Truncate(time.Second)}
	cs2 := servisBaslat(t, b, func(s *servis.Ayar) {
		s.KorumaGecikmesi = 300 * time.Millisecond
		s.Koruma = func(ctx context.Context) protokol.KorumaBilgisi {
			if _, var_ := ctx.Deadline(); !var_ {
				t.Error("denetimin bağlamı süreli olmalı")
			}
			cagri <- struct{}{}
			return sahte
		}
	})
	id := b.kimlik.AjanID
	o.cevrimiciBekle(id, true)
	bekle(t, 15*time.Second, "merkez koruma bilgisini almadi", func() bool {
		k := o.ajanBul(id).Bilgi.Koruma
		return k != nil && *k == sahte
	})
	if k := cs2.s.Durum().Koruma; k == nil || *k != sahte {
		t.Fatalf("durum borusu: %#v", k)
	}
	kod, out, errc := o.komut("bilgi", id)
	if kod != 0 || !strings.Contains(out, "Güvenlik duvarı kuralı: eklendi") || !strings.Contains(out, "Defender dışlaması: ilkeyle yönetiliyor") || !strings.Contains(out, "UYARI") {
		t.Fatalf("bilgi çıktısı: kod=%d\n%s\n%s", kod, out, errc)
	}
	time.Sleep(time.Second)
	if n := len(cagri); n != 1 {
		t.Fatalf("açılış başına bir denetim olmalı: %d", n)
	}
}
