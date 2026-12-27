// Paket sinama, merkez ile gercek ajan istemcisini ayni surecte calistirip
// ucuca sinar: kayit, baglanti, gorevler, zaman asimi, iptal, kimlik iptali,
// baglantinin yerine gecilmesi ve cevrimdisi durumu.
package sinama

import (
	"bufio"
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"log"
	"net"
	"net/http"
	"net/http/httptest"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"runtime"
	"strconv"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/coder/websocket"

	"github.com/ubden/maestro/ajan/istemci"
	"github.com/ubden/maestro/protokol"
	"github.com/ubden/maestro/sunucu/komut"
	"github.com/ubden/maestro/sunucu/merkez"
)

// oturumYardimcisi, Windows servis sinamasinin oturum parcasidir (servis_windows_test.go).
var oturumYardimcisi func(arg []string) int

// TestMain: sinama ikilisi "yardimci-ebeveyn" ile cagrilirsa sinama yerine
// bir alt surec dogurup bekleyen yardimci olur. Zaman asimi ve iptalin butun
// surec agacini oldurdugu bununla dogrulanir.
func TestMain(m *testing.M) {
	// Ayni ikili "claude" adiyla kopyalanip calistirilirsa sahte Claude Code olur.
	if sahteClaudeMi() {
		os.Exit(sahteClaude())
	}
	if len(os.Args) > 1 {
		switch os.Args[1] {
		case "oturum-yardimcisi":
			// Servis sinamasinin oturum parcasi (yalniz Windows'ta tanimli).
			// Sinama sureci (kok) olurse parca da biter: TestMain'in temizligi
			// calismadan (panik, zaman asimi) biten sinamada sinama ikilisini
			// kilitli tutmasin.
			if kok, _ := strconv.Atoi(os.Getenv(sinamaKokDegiskeni)); kok > 0 {
				go func() { kokBekle(kok, 24*time.Hour); os.Exit(70) }()
			}
			if oturumYardimcisi != nil {
				os.Exit(oturumYardimcisi(os.Args[2:]))
			}
			os.Exit(64)
		case "yardimci-ebeveyn":
			arg := []string{"yardimci-cocuk"}
			if len(os.Args) > 2 {
				arg = append(arg, os.Args[2]) // kok pid
			}
			cocuk := exec.Command(os.Args[0], arg...)
			if err := cocuk.Start(); err != nil {
				fmt.Println("cocuk baslatilamadi:", err)
				os.Exit(9)
			}
			fmt.Printf("ebeveyn=%d cocuk=%d\n", os.Getpid(), cocuk.Process.Pid)
			_ = cocuk.Wait()
			os.Exit(0)
		case "yardimci-cocuk":
			// Agac oldurmenin sinanmasi icin kendiliginden olmez (3 dk); ama
			// sinama sureci (kok, agacKomutu'nun verdigi pid) biterse hemen
			// biter: ajanin is nesnesinden kacmis bir yetim, sinama ikilisini
			// dakikalarca kilitli tutup go test'in silmesini engellemesin.
			kok := 0
			if len(os.Args) > 2 {
				kok, _ = strconv.Atoi(os.Args[2])
			}
			kokBekle(kok, 3*time.Minute)
			os.Exit(0)
		}
	}
	kod := m.Run()
	if n := artikSurecleriSonlandir(); n > 0 {
		fmt.Fprintf(os.Stderr, "sinama: %d artık alt süreç sonlandırıldı (bir test kendi sürecini kapatmadı)\n", n)
	}
	sahteClaudeTemizle()
	os.Exit(kod)
}

// guvenliTampon, es zamanli yazilabilen gunluk tamponudur.
type guvenliTampon struct {
	mu sync.Mutex
	b  bytes.Buffer
}

func (g *guvenliTampon) Write(p []byte) (int, error) {
	g.mu.Lock()
	defer g.mu.Unlock()
	return g.b.Write(p)
}

func (g *guvenliTampon) String() string {
	g.mu.Lock()
	defer g.mu.Unlock()
	return g.b.String()
}

type ortam struct {
	t            *testing.T
	m            *merkez.Merkez
	sunucu       *httptest.Server
	veri         string
	anahtar      string
	merkezGunluk *guvenliTampon
	kodlar       []string
}

func yeniOrtam(t *testing.T, degistir ...func(*merkez.Ayar)) *ortam {
	t.Helper()
	o := &ortam{t: t, veri: t.TempDir(), merkezGunluk: &guvenliTampon{}}
	ayar := merkez.Ayar{
		VeriDizini:   o.veri,
		Surum:        "sinama-merkez",
		NabizAraligi: time.Second,
		Gunluk:       log.New(o.merkezGunluk, "", 0),
	}
	for _, d := range degistir {
		d(&ayar)
	}
	m, err := merkez.Yeni(ayar)
	if err != nil {
		t.Fatal(err)
	}
	o.m = m
	o.sunucu = httptest.NewServer(m.Isleyici())
	o.anahtar, err = merkez.YerelAnahtarOku(o.veri)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() {
		m.Kapat()
		o.sunucu.CloseClientConnections()
		o.sunucu.Close()
	})
	return o
}

// yerel, yerel API'ye istek yollar.
func (o *ortam) yerel(yontem, yol string, govde any) *http.Response {
	o.t.Helper()
	var okuyucu io.Reader
	if govde != nil {
		ham, _ := json.Marshal(govde)
		okuyucu = bytes.NewReader(ham)
	}
	istek, err := http.NewRequest(yontem, o.sunucu.URL+yol, okuyucu)
	if err != nil {
		o.t.Fatal(err)
	}
	istek.Header.Set(protokol.BaslikYerel, o.anahtar)
	yanit, err := http.DefaultClient.Do(istek)
	if err != nil {
		o.t.Fatalf("%s %s: %v", yontem, yol, err)
	}
	return yanit
}

func jsonAl(t *testing.T, yanit *http.Response, hedef any) {
	t.Helper()
	defer yanit.Body.Close()
	ham, _ := io.ReadAll(yanit.Body)
	if err := json.Unmarshal(ham, hedef); err != nil {
		t.Fatalf("yanit cozulemedi (HTTP %d): %s", yanit.StatusCode, ham)
	}
}

// izinVer, ajanin izinlerini yerel API ile tumden ayarlar.
func (o *ortam) izinVer(id string, iz protokol.AjanIzinleri) protokol.IzinYaniti {
	o.t.Helper()
	var y protokol.IzinYaniti
	jsonAl(o.t, o.yerel("POST", "/yerel/ajan/"+id+"/izin", protokol.IzinIstegi{Masa: &iz.Masa, Dinleme: &iz.Dinleme, El: &iz.El, Kaynak: "sinama"}), &y)
	if !y.Ok || y.Izinler != iz {
		o.t.Fatalf("izin verilemedi: %+v", y)
	}
	return y
}

func (o *ortam) kodAl(ad string) string {
	o.t.Helper()
	var ky protokol.KodYaniti
	jsonAl(o.t, o.yerel("POST", "/yerel/kod", protokol.KodIstegi{Ad: ad}), &ky)
	if len(ky.Kod) != 8 {
		o.t.Fatalf("kod alinamadi: %#v", ky)
	}
	o.kodlar = append(o.kodlar, ky.Kod)
	return ky.Kod
}

func (o *ortam) ajanlar() []protokol.AjanOzeti {
	o.t.Helper()
	var liste []protokol.AjanOzeti
	jsonAl(o.t, o.yerel("GET", "/yerel/ajanlar", nil), &liste)
	return liste
}

func (o *ortam) ajanBul(id string) protokol.AjanOzeti {
	for _, a := range o.ajanlar() {
		if a.ID == id {
			return a
		}
	}
	o.t.Fatalf("ajan listede yok: %s", id)
	return protokol.AjanOzeti{}
}

func bekle(t *testing.T, sure time.Duration, ileti string, kosul func() bool) {
	t.Helper()
	son := time.Now().Add(sure)
	for time.Now().Before(son) {
		if kosul() {
			return
		}
		time.Sleep(25 * time.Millisecond)
	}
	t.Fatalf("zaman doldu: %s", ileti)
}

func (o *ortam) cevrimiciBekle(id string, istenen bool) {
	o.t.Helper()
	bekle(o.t, 15*time.Second, fmt.Sprintf("ajan cevrimici=%v olmadi", istenen), func() bool {
		return o.ajanBul(id).Cevrimici == istenen
	})
}

// calisanAjan, sinama surecinde calisan gercek ajan istemcisidir.
type calisanAjan struct {
	dizin  string
	kimlik *istemci.Kimlik
	ist    *istemci.Istemci
	ayar   istemci.Ayar
	gunluk *guvenliTampon
	iptal  context.CancelFunc
	bitti  chan error
	durdu  chan struct{}

	acMu     sync.Mutex
	acilan   []string // Acici ile "acilan" dosyalar
	acHatasi error
}

// acilanlar, Acici'nin aldigi yollarin kopyasidir.
func (a *calisanAjan) acilanlar() []string {
	a.acMu.Lock()
	defer a.acMu.Unlock()
	return append([]string(nil), a.acilan...)
}

// komut, maestro-ajan komutunu bu merkeze karsi calistirir. --merkez ve
// --veri alt komuttan hemen sonra eklenir ("dosya al" gibi iki kelimelilerde ikinciden sonra).
func (o *ortam) komut(arg ...string) (int, string, string) {
	o.t.Helper()
	n := 1
	if (arg[0] == "dosya" || arg[0] == "tv") && len(arg) > 1 {
		n = 2
	}
	tam := append(append([]string(nil), arg[:n]...), "--merkez", o.sunucu.URL, "--veri", o.veri)
	tam = append(tam, arg[n:]...)
	var out, errc bytes.Buffer
	kod := komut.Calistir(tam, &out, &errc)
	return kod, out.String(), errc.String()
}

// ajanKaydet, eslestirme koduyla gercek kayit yapar (merkez adresi tunel
// onekiyle verilir, uretimdeki gibi). Ajan sahte claude ile ve dosya acmayi
// kaydeden bir aciciyla kurulur; boylece yetenekler her makinede aynidir.
func (o *ortam) ajanKaydet(kodAdi, istekAdi string, degistir ...func(*istemci.Ayar)) *calisanAjan {
	o.t.Helper()
	a := &calisanAjan{dizin: filepath.Join(o.t.TempDir(), "ajan"), gunluk: &guvenliTampon{}}
	k, err := istemci.Kaydol(context.Background(), o.sunucu.URL+protokol.YolOneki+"/", o.kodAl(kodAdi), istekAdi, a.dizin, nil)
	if err != nil {
		o.t.Fatalf("kayit basarisiz: %v", err)
	}
	a.kimlik = k
	// 2026-12-01: yeni ajan butun izinleri kapali baslar (sahibi konsoldan
	// acar). Uctan uca sinamalar bugunku davranisi (hepsi acik) sinar; izin
	// sinamalari (TestMasaZinciriIzin) kapatip acar.
	o.izinVer(k.AjanID, protokol.TumuAcik())
	a.ayar = istemci.Ayar{
		VeriDizini: a.dizin, Surum: "sinama-ajan", Gunluk: log.New(a.gunluk, "", 0),
		Claude: sahteClaudeYolu(o.t),
		Acici: func(yol string) error {
			a.acMu.Lock()
			defer a.acMu.Unlock()
			a.acilan = append(a.acilan, yol)
			return a.acHatasi
		},
	}
	for _, d := range degistir {
		d(&a.ayar)
	}
	return a
}

func (a *calisanAjan) baslat() {
	a.ist = istemci.Yeni(a.ayar)
	ctx, iptal := context.WithCancel(context.Background())
	a.iptal = iptal
	a.bitti = make(chan error, 1)
	a.durdu = make(chan struct{})
	go func() {
		a.bitti <- a.ist.Calistir(ctx)
		close(a.durdu)
	}()
}

// kapatVeBekle, ajani durdurur ve gercekten durmasini bekler (temizlik icin).
func (a *calisanAjan) kapatVeBekle() {
	a.iptal()
	select {
	case <-a.durdu:
	case <-time.After(15 * time.Second):
	}
}

func (a *calisanAjan) durdur(t *testing.T) {
	t.Helper()
	a.iptal()
	select {
	case <-a.bitti:
	case <-time.After(15 * time.Second):
		t.Fatal("ajan durmadi")
	}
}

func (o *ortam) ajanBaslat(kodAdi, istekAdi string, degistir ...func(*istemci.Ayar)) *calisanAjan {
	o.t.Helper()
	a := o.ajanKaydet(kodAdi, istekAdi, degistir...)
	a.baslat()
	o.t.Cleanup(a.kapatVeBekle)
	o.cevrimiciBekle(a.kimlik.AjanID, true)
	return a
}

// akisSonucu, bekle:true ile yurutulen gorevin akisidir.
type akisSonucu struct {
	durum      int
	hata       protokol.HataYaniti
	gorev      string
	out, err   string
	bitti      *protokol.Bitti
	ilkCikti   time.Time
	bitisAni   time.Time
	cerceveler int
}

// gorevAkit, gorevi bekle:true ile yollar ve satir satir JSON akisini okur.
func (o *ortam) gorevAkit(istek protokol.GorevIstegi) akisSonucu {
	o.t.Helper()
	istek.Bekle = true
	yanit := o.yerel("POST", "/yerel/gorev", istek)
	defer yanit.Body.Close()
	s := akisSonucu{durum: yanit.StatusCode, gorev: yanit.Header.Get(protokol.BaslikGorev)}
	if yanit.StatusCode != 200 {
		ham, _ := io.ReadAll(yanit.Body)
		json.Unmarshal(ham, &s.hata)
		return s
	}
	if !strings.HasPrefix(yanit.Header.Get("Content-Type"), "application/x-ndjson") {
		o.t.Fatalf("akisli yanit turu yanlis: %s", yanit.Header.Get("Content-Type"))
	}
	okuyucu := bufio.NewReader(yanit.Body)
	for {
		satir, err := okuyucu.ReadBytes('\n')
		if len(bytes.TrimSpace(satir)) > 0 {
			mesaj, cozErr := protokol.Coz(satir)
			if cozErr != nil {
				o.t.Fatalf("akis satiri cozulemedi: %q (%v)", satir, cozErr)
			}
			s.cerceveler++
			switch v := mesaj.(type) {
			case *protokol.Cikti:
				if v.Gorev != s.gorev {
					o.t.Fatalf("cikti baska goreve ait: %s != %s", v.Gorev, s.gorev)
				}
				if s.ilkCikti.IsZero() {
					s.ilkCikti = time.Now()
				}
				if v.Akis == protokol.AkisErr {
					s.err += v.Veri
				} else {
					s.out += v.Veri
				}
			case *protokol.Bitti:
				s.bitti = v
				s.bitisAni = time.Now()
			}
		}
		if err != nil {
			break
		}
	}
	if s.bitti == nil {
		o.t.Fatalf("akis bitti cercevesi olmadan kapandi (gorev %s, out=%q)", s.gorev, s.out)
	}
	return s
}

func (o *ortam) gorevDurumu(id string) protokol.GorevDurumu {
	o.t.Helper()
	yanit := o.yerel("GET", "/yerel/gorev/"+id, nil)
	if yanit.StatusCode != 200 {
		yanit.Body.Close()
		o.t.Fatalf("gorev durumu alinamadi: HTTP %d", yanit.StatusCode)
	}
	var d protokol.GorevDurumu
	jsonAl(o.t, yanit, &d)
	return d
}

func (o *ortam) gorevBaslat(istek protokol.GorevIstegi) string {
	o.t.Helper()
	yanit := o.yerel("POST", "/yerel/gorev", istek)
	if yanit.StatusCode != 200 {
		ham, _ := io.ReadAll(yanit.Body)
		yanit.Body.Close()
		o.t.Fatalf("gorev baslatilamadi: HTTP %d %s", yanit.StatusCode, ham)
	}
	var gy protokol.GorevYaniti
	jsonAl(o.t, yanit, &gy)
	if !regexp.MustCompile(`^g_[0-9a-f]{12}$`).MatchString(gy.Gorev) {
		o.t.Fatalf("gorev kimligi bicimi yanlis: %q", gy.Gorev)
	}
	return gy.Gorev
}

func (o *ortam) gorevBitisiniBekle(id string, sure time.Duration) protokol.GorevDurumu {
	o.t.Helper()
	var d protokol.GorevDurumu
	bekle(o.t, sure, "gorev bitmedi: "+id, func() bool {
		d = o.gorevDurumu(id)
		return d.Durum == protokol.GorevBitti
	})
	return d
}

func ciktiMetni(d protokol.GorevDurumu, akis string) string {
	var b strings.Builder
	for _, p := range d.Cikti {
		if p.Akis == akis {
			b.WriteString(p.Veri)
		}
	}
	return b.String()
}

// --- isletim sistemine gore komutlar ---

var pencere = runtime.GOOS == "windows"

// hizliKabuk, sinamalarda kullanilan hizli acilan kabuktur.
func hizliKabuk() string {
	if pencere {
		return protokol.KabukCmd
	}
	return protokol.KabukSh
}

func kabukArg(t *testing.T, komut string) json.RawMessage {
	t.Helper()
	ham, err := json.Marshal(protokol.KabukArg{Komut: komut, Kabuk: hizliKabuk()})
	if err != nil {
		t.Fatal(err)
	}
	return ham
}

// araliKomut, "bir" yazar, ~1,5 sn bekler, "iki" yazar.
func araliKomut() string {
	if pencere {
		return "echo bir& ping -n 3 127.0.0.1 >nul & echo iki"
	}
	return "echo bir; sleep 1.5; echo iki"
}

// agacKomutu, alt surec doguran ve dakikalarca bekleyen yardimciyi calistirir;
// ciktisinda "ebeveyn=<pid> cocuk=<pid>" yazar. Bu surecin pid'i (kok) de
// verilir: cocuk, kok bitince beklemeyi birakir.
func agacKomutu(t *testing.T) string {
	t.Helper()
	ikili, err := os.Executable()
	if err != nil {
		t.Fatal(err)
	}
	kok := strconv.Itoa(os.Getpid())
	if pencere {
		return `"` + ikili + `" yardimci-ebeveyn ` + kok
	}
	return `'` + ikili + `' yardimci-ebeveyn ` + kok
}

// sinamaKokDegiskeni, oturum parcasina sinama surecinin pid'ini verir (parca kok bitince biter).
const sinamaKokDegiskeni = "MAESTRO_SINAMA_KOK"

var agacDeseni = regexp.MustCompile(`ebeveyn=(\d+) cocuk=(\d+)`)

func agacPidleri(t *testing.T, cikti string) (ebeveyn, cocuk int) {
	t.Helper()
	e := agacDeseni.FindStringSubmatch(cikti)
	if e == nil {
		t.Fatalf("yardimci pid yazmadi: %q", cikti)
	}
	ebeveyn, _ = strconv.Atoi(e[1])
	cocuk, _ = strconv.Atoi(e[2])
	return
}

func agacOlduBekle(t *testing.T, ebeveyn, cocuk int) {
	t.Helper()
	bekle(t, 10*time.Second, fmt.Sprintf("surec agaci olmedi (ebeveyn %d yasiyor=%v, cocuk %d yasiyor=%v)", ebeveyn, surecYasiyor(ebeveyn), cocuk, surecYasiyor(cocuk)), func() bool {
		return !surecYasiyor(ebeveyn) && !surecYasiyor(cocuk)
	})
}

// --- sinamalar ---

func TestUctanUca(t *testing.T) {
	o := yeniOrtam(t)
	a := o.ajanBaslat("", "Sınama Ajanı")
	id := a.kimlik.AjanID

	t.Run("kayit ve merhaba-hosgeldin", func(t *testing.T) {
		if !regexp.MustCompile(`^aj_[0-9a-f]{12}$`).MatchString(id) || len(a.kimlik.Belirtec) != 43 {
			t.Fatalf("kimlik bicimi yanlis: %s / belirtec %d karakter", id, len(a.kimlik.Belirtec))
		}
		if a.kimlik.Ad != "Sınama Ajanı" || a.kimlik.Merkez != o.sunucu.URL+protokol.YolOneki {
			t.Fatalf("kimlik yanlis: %#v", a.kimlik)
		}
		// Kimlik dosyasi diskte ve okunabilir.
		diskten, err := istemci.KimlikOku(a.dizin)
		if err != nil || diskten.AjanID != id || diskten.Belirtec != a.kimlik.Belirtec || diskten.Durum != protokol.DurumEtkin {
			t.Fatalf("kimlik dosyasi yanlis: %#v %v", diskten, err)
		}
		oz := o.ajanBul(id)
		if !oz.Cevrimici || !oz.Varsayilan || oz.Durum != protokol.DurumEtkin {
			t.Fatalf("ajan cevrimici, varsayilan ve etkin olmali: %#v", oz)
		}
		// merhaba ile gelen bilgi merkeze islenmis olmali.
		if oz.Surum != "sinama-ajan" || oz.Bilgi.OS != runtime.GOOS || oz.Bilgi.Arch != runtime.GOARCH || oz.Bilgi.Host == "" {
			t.Fatalf("merhaba bilgisi eksik: %#v", oz)
		}
		if strings.Join(oz.Bilgi.Yetenekler, ",") != "kabuk,kabuk_gizli,claude,dosya,wol,yokla,tv,tv_parcali,izin" { // tv, tv_parcali: Asama 10 (veri klasoru olan ajan); izin: 2026-12-01
			t.Fatalf("yetenekler: %v", oz.Bilgi.Yetenekler)
		}
		// Son bilgi diskte kalir (cevrimdisi ajanin MAC'leri uyandirmada bilinir).
		ham, _ := os.ReadFile(filepath.Join(o.veri, merkez.AjanlarDosyasi))
		if !bytes.Contains(ham, []byte(`"yetenekler"`)) || !bytes.Contains(ham, []byte(`"ag"`)) {
			t.Fatalf("ajanlar.json bilgiyi saklamiyor: %s", ham)
		}
		if oz.SonGorulme.IsZero() || time.Since(oz.SonGorulme) > time.Minute {
			t.Fatalf("son gorulme guncel degil: %v", oz.SonGorulme)
		}
		// Ajan hosgeldin almis olmali (ad ve merkez surumu gunlukte).
		if !a.ist.Bagli() {
			t.Fatal("ajan bagli gorunmeli")
		}
		bekle(t, 5*time.Second, "ajan hosgeldin gunlugu yok", func() bool {
			g := a.gunluk.String()
			return strings.Contains(g, "merkeze bağlandı") && strings.Contains(g, "sinama-merkez") && strings.Contains(g, "nabız 1 sn")
		})
		// Belirtec merkezde yalniz ozet olarak durur.
		ham, _ = os.ReadFile(filepath.Join(o.veri, merkez.AjanlarDosyasi))
		if bytes.Contains(ham, []byte(a.kimlik.Belirtec)) {
			t.Fatal("merkez belirteci acik sakliyor")
		}
	})

	t.Run("kabuk: akan cikti ve cikis kodu 0", func(t *testing.T) {
		s := o.gorevAkit(protokol.GorevIstegi{Tur: protokol.TurKabuk, Arg: kabukArg(t, araliKomut())})
		if s.durum != 200 || s.bitti.Kod != 0 || s.bitti.Hata != "" {
			t.Fatalf("gorev basarisiz: %#v bitti=%#v", s, s.bitti)
		}
		satirlar := strings.Fields(s.out)
		if len(satirlar) != 2 || satirlar[0] != "bir" || satirlar[1] != "iki" {
			t.Fatalf("cikti yanlis: %q", s.out)
		}
		// "bir" komut bitmeden gelmis olmali: cikti gercekten akiyor.
		if fark := s.bitisAni.Sub(s.ilkCikti); fark < 700*time.Millisecond {
			t.Fatalf("cikti akmadi; ilk parca ile bitis arasi yalniz %v", fark)
		}
		if s.cerceveler < 3 {
			t.Fatalf("en az iki cikti ve bir bitti cercevesi beklenirdi: %d", s.cerceveler)
		}
		// Gorev sonradan da sorgulanabilir; diske de yazilmistir.
		d := o.gorevDurumu(s.gorev)
		if d.Durum != protokol.GorevBitti || d.Kod != 0 || d.Ajan != id || d.Tur != protokol.TurKabuk || strings.Join(strings.Fields(ciktiMetni(d, "out")), " ") != "bir iki" {
			t.Fatalf("gorev durumu yanlis: %#v", d)
		}
		// Merkez dosyayi durumu bildirdikten hemen sonra yazar; yuk altindaki makinede kisa bir gecikme olabilir.
		dosya := filepath.Join(o.veri, merkez.GorevlerKlasoru, s.gorev+".json")
		var statHata error
		for son := time.Now().Add(5 * time.Second); ; {
			if _, statHata = os.Stat(dosya); statHata == nil || time.Now().After(son) {
				break
			}
			time.Sleep(50 * time.Millisecond)
		}
		if statHata != nil {
			t.Fatalf("gorev ciktisi diske yazilmamis: %v", statHata)
		}
	})

	t.Run("kabuk: sifirdan farkli cikis kodu ve stderr", func(t *testing.T) {
		komut := "echo hata 1>&2; exit 3"
		if pencere {
			komut = "echo hata 1>&2 & exit 3"
		}
		s := o.gorevAkit(protokol.GorevIstegi{Ajan: id, Tur: protokol.TurKabuk, Arg: kabukArg(t, komut)})
		if s.bitti.Kod != 3 || s.bitti.Hata != "" {
			t.Fatalf("cikis kodu 3 ve bos hata beklenirdi: %#v", s.bitti)
		}
		if strings.TrimSpace(s.err) != "hata" || s.out != "" {
			t.Fatalf("stderr ayri akmali: out=%q err=%q", s.out, s.err)
		}
	})

	if pencere {
		t.Run("kabuk: varsayilan PowerShell", func(t *testing.T) {
			arg, _ := json.Marshal(protokol.KabukArg{Komut: "echo merhaba; exit 7"})
			s := o.gorevAkit(protokol.GorevIstegi{Tur: protokol.TurKabuk, Arg: arg})
			if s.bitti.Kod != 7 || strings.TrimSpace(s.out) != "merhaba" {
				t.Fatalf("powershell: %#v out=%q err=%q", s.bitti, s.out, s.err)
			}
		})
	}

	t.Run("zaman asimi surec agacini oldurur", func(t *testing.T) {
		basla := time.Now()
		s := o.gorevAkit(protokol.GorevIstegi{Tur: protokol.TurKabuk, Arg: kabukArg(t, agacKomutu(t)), ZamanAsimiSn: 6})
		gecen := time.Since(basla)
		if s.bitti.Kod != -1 || s.bitti.Hata != protokol.HataZamanAsimi {
			t.Fatalf("zaman_asimi beklenirdi: %#v (out=%q err=%q)", s.bitti, s.out, s.err)
		}
		if gecen < 5900*time.Millisecond || gecen > 20*time.Second {
			t.Fatalf("zaman asimi 6 sn civarinda olmali: %v", gecen)
		}
		ebeveyn, cocuk := agacPidleri(t, s.out)
		agacOlduBekle(t, ebeveyn, cocuk)
	})

	t.Run("iptal surec agacini oldurur", func(t *testing.T) {
		gorev := o.gorevBaslat(protokol.GorevIstegi{Tur: protokol.TurKabuk, Arg: kabukArg(t, agacKomutu(t)), ZamanAsimiSn: 120})
		var d protokol.GorevDurumu
		bekle(t, 20*time.Second, "yardimci baslamadi", func() bool {
			d = o.gorevDurumu(gorev)
			return agacDeseni.MatchString(ciktiMetni(d, "out"))
		})
		if d.Durum != protokol.GorevCalisiyor {
			t.Fatalf("gorev calisiyor olmali: %#v", d)
		}
		ebeveyn, cocuk := agacPidleri(t, ciktiMetni(d, "out"))
		if !surecYasiyor(ebeveyn) || !surecYasiyor(cocuk) {
			t.Fatal("iptalden once surecler yasiyor olmali")
		}
		yanit := o.yerel("POST", "/yerel/gorev/"+gorev+"/iptal", nil)
		yanit.Body.Close()
		if yanit.StatusCode != 200 {
			t.Fatalf("iptal istegi: HTTP %d", yanit.StatusCode)
		}
		d = o.gorevBitisiniBekle(gorev, 15*time.Second)
		if d.Kod != -1 || d.Hata != protokol.HataIptal {
			t.Fatalf("hata:iptal beklenirdi: kod=%d hata=%q", d.Kod, d.Hata)
		}
		agacOlduBekle(t, ebeveyn, cocuk)
		// Bitmis gorevi yeniden iptal etmek 409 verir.
		yanit = o.yerel("POST", "/yerel/gorev/"+gorev+"/iptal", nil)
		yanit.Body.Close()
		if yanit.StatusCode != 409 {
			t.Fatalf("bitmis gorev iptali 409 vermeli: %d", yanit.StatusCode)
		}
	})

	t.Run("bilinmeyen ve desteklenmeyen gorev turu", func(t *testing.T) {
		for _, tur := range []string{"boyle_bir_tur_yok", protokol.TurKilitle, protokol.TurGuncelle} {
			s := o.gorevAkit(protokol.GorevIstegi{Tur: tur, Arg: json.RawMessage(`{}`)})
			if s.bitti.Kod != -1 || s.bitti.Hata != protokol.HataDesteklenmiyor {
				t.Fatalf("%s: desteklenmiyor beklenirdi: %#v", tur, s.bitti)
			}
		}
	})

	t.Run("yokla, dosya_bul ve wol", func(t *testing.T) {
		_, portMetni, _ := net.SplitHostPort(strings.TrimPrefix(o.sunucu.URL, "http://"))
		port, _ := strconv.Atoi(portMetni)
		arg, _ := json.Marshal(protokol.YoklaArg{Adres: "127.0.0.1", Port: port})
		s := o.gorevAkit(protokol.GorevIstegi{Tur: protokol.TurYokla, Arg: arg})
		var ys protokol.YoklaSonuc
		if err := json.Unmarshal(s.bitti.Sonuc, &ys); err != nil || s.bitti.Kod != 0 || !ys.Ayakta {
			t.Fatalf("yokla: %#v sonuc=%s", s.bitti, s.bitti.Sonuc)
		}

		kok := t.TempDir()
		os.WriteFile(filepath.Join(kok, "Rapor.PDF"), []byte("12345"), 0o600)
		os.WriteFile(filepath.Join(kok, "not.txt"), []byte("x"), 0o600)
		arg, _ = json.Marshal(protokol.DosyaBulArg{Desen: "*.pdf", Kok: kok})
		s = o.gorevAkit(protokol.GorevIstegi{Tur: protokol.TurDosyaBul, Arg: arg})
		var ds protokol.DosyaBulSonuc
		if err := json.Unmarshal(s.bitti.Sonuc, &ds); err != nil || s.bitti.Kod != 0 || len(ds.Dosyalar) != 1 || ds.Dosyalar[0].Boyut != 5 || filepath.Base(ds.Dosyalar[0].Yol) != "Rapor.PDF" {
			t.Fatalf("dosya_bul: %#v sonuc=%s", s.bitti, s.bitti.Sonuc)
		}

		// wol: paket geri dongude dinlenemez (port 9 sabit); gecersiz MAC'in
		// hata, gecerli istegin kod 0 dondugu dogrulanir.
		arg, _ = json.Marshal(protokol.WolArg{Mac: "bozuk"})
		if s = o.gorevAkit(protokol.GorevIstegi{Tur: protokol.TurWol, Arg: arg}); s.bitti.Kod != -1 || s.bitti.Hata != protokol.HataGecersizArg {
			t.Fatalf("wol gecersiz MAC: %#v", s.bitti)
		}
		arg, _ = json.Marshal(protokol.WolArg{Mac: "02:00:00:00:00:01", Yayin: "127.0.0.1"})
		s = o.gorevAkit(protokol.GorevIstegi{Tur: protokol.TurWol, Arg: arg})
		var ws protokol.WolSonuc
		if err := json.Unmarshal(s.bitti.Sonuc, &ws); err != nil || s.bitti.Kod != 0 || ws.PaketSayisi != 3 {
			t.Fatalf("wol: %#v sonuc=%s err=%q", s.bitti, s.bitti.Sonuc, s.err)
		}
	})

	t.Run("ayni anda en cok 4 gorev", func(t *testing.T) {
		var gorevler []string
		for i := 0; i < protokol.EnCokEszamanliGorev; i++ {
			gorevler = append(gorevler, o.gorevBaslat(protokol.GorevIstegi{Tur: protokol.TurKabuk, Arg: kabukArg(t, agacKomutu(t)), ZamanAsimiSn: 120}))
		}
		s := o.gorevAkit(protokol.GorevIstegi{Tur: protokol.TurKabuk, Arg: kabukArg(t, "echo fazla")})
		if s.bitti.Kod != -1 || s.bitti.Hata != protokol.HataMesgul {
			t.Fatalf("5. gorev mesgul almali: %#v", s.bitti)
		}
		for _, g := range gorevler {
			yanit := o.yerel("POST", "/yerel/gorev/"+g+"/iptal", nil)
			yanit.Body.Close()
		}
		for _, g := range gorevler {
			if d := o.gorevBitisiniBekle(g, 15*time.Second); d.Hata != protokol.HataIptal {
				t.Fatalf("gorev iptal olmali: %#v", d)
			}
		}
		// Yer acilinca yeni gorev calisir.
		if s := o.gorevAkit(protokol.GorevIstegi{Tur: protokol.TurKabuk, Arg: kabukArg(t, "echo tamam")}); s.bitti.Kod != 0 || strings.TrimSpace(s.out) != "tamam" {
			t.Fatalf("iptalden sonra gorev calismali: %#v", s.bitti)
		}
	})

	t.Run("komut satiri", func(t *testing.T) {
		calis := func(arg ...string) (int, string, string) {
			var out, errc bytes.Buffer
			tam := append(arg[:1:1], "--merkez", o.sunucu.URL, "--veri", o.veri)
			tam = append(tam, arg[1:]...)
			kod := komut.Calistir(tam, &out, &errc)
			return kod, out.String(), errc.String()
		}
		kod, out, errc := calis("liste")
		if kod != 0 || !strings.Contains(out, "Sınama Ajanı") || !strings.Contains(out, id) || !strings.Contains(out, "çevrimiçi") || !strings.Contains(out, "evet") {
			t.Fatalf("liste: kod=%d\n%s\n%s", kod, out, errc)
		}
		kod, out, _ = calis("liste", "--json")
		var liste []protokol.AjanOzeti
		if err := json.Unmarshal([]byte(out), &liste); kod != 0 || err != nil || len(liste) != 1 || liste[0].ID != id {
			t.Fatalf("liste --json: kod=%d %v %s", kod, err, out)
		}
		kod, out, errc = calis("calistir", "--kabuk", hizliKabuk(), "--", "echo", "merhaba")
		if kod != 0 || strings.TrimSpace(out) != "merhaba" || errc != "" {
			t.Fatalf("calistir echo: kod=%d out=%q err=%q", kod, out, errc)
		}
		// Gizli deger ajana gider, ciktida ortulur, komutta acik yazilamaz.
		t.Setenv("SINAMA_GIZLI", "ornek-deger")
		degisken := "$SINAMA_GIZLI"
		if runtime.GOOS == "windows" {
			degisken = "%SINAMA_GIZLI%"
		}
		kod, out, errc = calis("calistir", "--kabuk", hizliKabuk(), "--gizli", "SINAMA_GIZLI", "--", "echo", "bas-"+degisken+"-son")
		if kod != 0 || strings.TrimSpace(out) != "bas-•••-son" || errc != "" {
			t.Fatalf("calistir --gizli: kod=%d out=%q err=%q", kod, out, errc)
		}
		kayitlar, _ := filepath.Glob(filepath.Join(o.veri, merkez.GorevlerKlasoru, "*.json"))
		ortulu := false
		for _, d := range kayitlar {
			ham, _ := os.ReadFile(d)
			if bytes.Contains(ham, []byte("ornek-deger")) {
				t.Fatalf("gorev kaydinda gizli deger var: %s", d)
			}
			ortulu = ortulu || bytes.Contains(ham, []byte("bas-•••-son"))
		}
		if !ortulu {
			t.Fatalf("gorev kaydinda ortulu cikti bulunamadi (%d kayit)", len(kayitlar))
		}
		kod, out, errc = calis("calistir", "--gizli", "SINAMA_GIZLI", "--", "echo ornek-deger")
		if kod != komut.CikisKullanim || out != "" || strings.Contains(errc, "ornek-deger") {
			t.Fatalf("acik yazilan deger reddedilmeli: kod=%d out=%q err=%q", kod, out, errc)
		}
		// Ad buyuk/kucuk ve Turkce harf duyarsiz cozulur.
		kod, out, errc = calis("calistir", "--ajan", "SINAMA AJANI", "--kabuk", hizliKabuk(), "--", "exit 3")
		if kod != 3 || out != "" || errc != "" {
			t.Fatalf("calistir exit 3: kod=%d out=%q err=%q", kod, out, errc)
		}
		kod, _, errc = calis("calistir", "--kabuk", hizliKabuk(), "--zaman-asimi", "1", "--", agacKomutu(t))
		if kod != komut.CikisZamanAsimi || !strings.Contains(errc, "zaman aşımı") {
			t.Fatalf("calistir zaman asimi: kod=%d err=%q", kod, errc)
		}
		kod, _, errc = calis("calistir", "--ajan", "yok-boyle-ajan", "--", "echo x")
		if kod != komut.CikisAjanYok || strings.Count(strings.TrimSpace(errc), "\n") != 0 || !strings.Contains(errc, "bulunamadı") {
			t.Fatalf("bilinmeyen ajan: kod=%d err=%q", kod, errc)
		}
		kod, out, _ = calis("kod", "--ad", "Yeni Cihaz")
		if kod != 0 || !regexp.MustCompile(`Eşleştirme kodu: [0-9A-HJKMNP-TV-Z]{8}\n`).MatchString(out) {
			t.Fatalf("kod: kod=%d %q", kod, out)
		}
		o.kodlar = append(o.kodlar, regexp.MustCompile(`[0-9A-HJKMNP-TV-Z]{8}`).FindString(strings.SplitN(out, ": ", 2)[1]))
		kod, out, _ = calis("ad", id, "Yeni", "Ad")
		if kod != 0 || o.ajanBul(id).Ad != "Yeni Ad" {
			t.Fatalf("ad: kod=%d %q", kod, out)
		}
		if kod, _, _ = calis("ad", "yeni ad", "Sınama Ajanı"); kod != 0 || o.ajanBul(id).Ad != "Sınama Ajanı" {
			t.Fatalf("ad geri alinamadi: kod=%d", kod)
		}
		if kod, out, _ = calis("varsayilan", "sinama"); kod != 0 || !strings.Contains(out, id) {
			t.Fatalf("varsayilan: kod=%d %q", kod, out)
		}
		// Yanlis veri klasoru: yerel anahtar okunamaz.
		var bos, hatalar bytes.Buffer
		if kod := komut.Calistir([]string{"liste", "--merkez", o.sunucu.URL, "--veri", t.TempDir()}, &bos, &hatalar); kod != komut.CikisYetki {
			t.Fatalf("anahtarsiz liste %d vermeli: %d %q", komut.CikisYetki, kod, hatalar.String())
		}
		// Merkez kapaliyken 71.
		kapali := httptest.NewServer(http.NotFoundHandler())
		kapaliAdres := kapali.URL
		kapali.Close()
		bos.Reset()
		hatalar.Reset()
		if kod := komut.Calistir([]string{"liste", "--merkez", kapaliAdres, "--veri", o.veri}, &bos, &hatalar); kod != komut.CikisMerkezYok {
			t.Fatalf("merkez yokken %d vermeli: %d %q", komut.CikisMerkezYok, kod, hatalar.String())
		}
	})

	t.Run("ikinci baglanti birincinin yerine gecer", func(t *testing.T) {
		baslik := http.Header{}
		baslik.Set("Authorization", "Bearer "+a.kimlik.Belirtec)
		baslik.Set(protokol.BaslikAjan, id)
		ctx, iptal := context.WithTimeout(context.Background(), 20*time.Second)
		defer iptal()
		c, _, err := websocket.Dial(ctx, o.sunucu.URL+"/ws", &websocket.DialOptions{HTTPHeader: baslik})
		if err != nil {
			t.Fatalf("ikinci baglanti kurulamadi: %v", err)
		}
		defer c.CloseNow()
		veri, _ := protokol.Kodla(&protokol.Merhaba{Surum: "ham-istemci", Protokol: protokol.ProtokolSurumu, Bilgi: protokol.Bilgi{OS: "sinama"}})
		if err := c.Write(ctx, websocket.MessageText, veri); err != nil {
			t.Fatal(err)
		}
		_, gelen, err := c.Read(ctx)
		if err != nil {
			t.Fatalf("hosgeldin gelmedi: %v", err)
		}
		if mesaj, _ := protokol.Coz(gelen); mesaj == nil || mesaj.MesajTuru() != protokol.THosgeldin {
			t.Fatalf("hosgeldin beklenirdi: %s", gelen)
		}
		// Nabiz gondermeyen baglantiyi merkez 3 aralikta (3 sn) dusurur; bu, gercek
		// ajanin donusuyle yarisir ve kapanis kodu yerine EOF gorulurdu.
		go func() {
			nabiz, _ := protokol.Kodla(&protokol.Nabiz{})
			for c.Write(ctx, websocket.MessageText, nabiz) == nil {
				time.Sleep(500 * time.Millisecond)
			}
		}()
		// Yeni baglanti gecerli: merkez ajani ham istemcinin bildirdigi surumle gorur.
		if s := o.ajanBul(id).Surum; s != "ham-istemci" {
			t.Fatalf("yeni baglanti kayda gecmedi: surum %q", s)
		}
		// Gercek ajanin (ilk) baglantisi kapatildi; ajan bunu gunlukler.
		bekle(t, 10*time.Second, "ilk baglanti kapatilmadi", func() bool {
			return strings.Contains(a.gunluk.String(), "aynı kimlikle başka bir bağlantı kuruldu")
		})
		// Gercek ajan yeniden baglaninca bu kez ham baglanti kapatilir (4001).
		for {
			_, _, err = c.Read(ctx)
			if err != nil {
				break
			}
		}
		if kod := websocket.CloseStatus(err); kod != protokol.KapanisYerineGecildi {
			t.Fatalf("eski baglanti %d koduyla kapanmali: %v", protokol.KapanisYerineGecildi, err)
		}
		bekle(t, 10*time.Second, "gercek ajan geri donmedi", func() bool {
			oz := o.ajanBul(id)
			return oz.Cevrimici && oz.Surum == "sinama-ajan"
		})
		// Hala tek ajan var ve gorev calisiyor.
		if n := len(o.ajanlar()); n != 1 {
			t.Fatalf("tek ajan olmali: %d", n)
		}
		var s akisSonucu
		bekle(t, 10*time.Second, "yeniden baglandiktan sonra gorev calismadi", func() bool {
			s = o.gorevAkit(protokol.GorevIstegi{Tur: protokol.TurKabuk, Arg: kabukArg(t, "echo geri")})
			return s.durum == 200 && s.bitti.Hata == ""
		})
		if strings.TrimSpace(s.out) != "geri" {
			t.Fatalf("cikti: %q", s.out)
		}
	})

	t.Run("ajan cevrimdisiyken cevrimdisi", func(t *testing.T) {
		a.durdur(t)
		o.cevrimiciBekle(id, false)
		oz := o.ajanBul(id)
		if oz.Durum != protokol.DurumEtkin || oz.SonGorulme.IsZero() {
			t.Fatalf("cevrimdisi ajan etkin kalmali ve son gorulmesi olmali: %#v", oz)
		}
		s := o.gorevAkit(protokol.GorevIstegi{Tur: protokol.TurKabuk, Arg: kabukArg(t, "echo x")})
		if s.durum != 409 || s.hata.Hata != protokol.HataCevrimdisi {
			t.Fatalf("409 cevrimdisi beklenirdi: %d %#v", s.durum, s.hata)
		}
		var out, errc bytes.Buffer
		kod := komut.Calistir([]string{"calistir", "--merkez", o.sunucu.URL, "--veri", o.veri, "--", "echo x"}, &out, &errc)
		if kod != komut.CikisCevrimdisi || !strings.Contains(errc.String(), "çevrimdışı") {
			t.Fatalf("komut cevrimdisi icin %d vermeli: %d %q", komut.CikisCevrimdisi, kod, errc.String())
		}
		if !strings.Contains(o.merkezGunluk.String(), "ajan koptu") {
			t.Fatal("merkez kopusu gunluklemeli")
		}
	})

	t.Run("gunluklerde gizli deger yok", func(t *testing.T) {
		for ad, g := range map[string]string{"merkez": o.merkezGunluk.String(), "ajan": a.gunluk.String()} {
			if g == "" {
				t.Fatalf("%s gunlugu bos", ad)
			}
			if strings.Contains(g, a.kimlik.Belirtec) {
				t.Errorf("%s gunlugunde belirtec var", ad)
			}
			if strings.Contains(g, o.anahtar) {
				t.Errorf("%s gunlugunde yerel anahtar var", ad)
			}
			for _, kod := range o.kodlar {
				if strings.Contains(g, kod) {
					t.Errorf("%s gunlugunde eslestirme kodu var", ad)
				}
			}
		}
	})
}

func TestIptalEdilenAjan(t *testing.T) {
	o := yeniOrtam(t)
	a := o.ajanBaslat("İptal Edilecek", "")
	id := a.kimlik.AjanID
	if a.kimlik.Ad != "İptal Edilecek" {
		t.Fatalf("kodun adi kullanilmali: %q", a.kimlik.Ad)
	}

	yanit := o.yerel("DELETE", "/yerel/ajan/"+id, nil)
	yanit.Body.Close()
	if yanit.StatusCode != 200 {
		t.Fatalf("iptal: HTTP %d", yanit.StatusCode)
	}
	// Ajan baglantisi duser, yeniden denediginde 403 alir ve birakir.
	select {
	case err := <-a.bitti:
		if !errors.Is(err, istemci.ErrIptal) {
			t.Fatalf("ajan ErrIptal ile durmali: %v", err)
		}
	case <-time.After(20 * time.Second):
		t.Fatal("iptal edilen ajan durmadi")
	}
	// Kimlik dosyasi silinmez; durum iptal yazilir.
	k, err := istemci.KimlikOku(a.dizin)
	if err != nil || k.Durum != protokol.DurumIptal || k.AjanID != id || k.Belirtec != a.kimlik.Belirtec {
		t.Fatalf("kimlik dosyasi durum:iptal ile kalmali: %#v %v", k, err)
	}
	// Yeniden baslatilan ajan merkeze hic gitmeden durur.
	basla := time.Now()
	yeniden := istemci.Yeni(istemci.Ayar{VeriDizini: a.dizin, Gunluk: log.New(io.Discard, "", 0)})
	if err := yeniden.Calistir(context.Background()); !errors.Is(err, istemci.ErrIptal) || time.Since(basla) > 2*time.Second {
		t.Fatalf("iptal durumundaki ajan hemen ErrIptal vermeli: %v (%v)", err, time.Since(basla))
	}
	// Merkez ayni kimlige 403 {"hata":"iptal"} verir.
	baslik := http.Header{}
	baslik.Set("Authorization", "Bearer "+a.kimlik.Belirtec)
	baslik.Set(protokol.BaslikAjan, id)
	ctx, iptal := context.WithTimeout(context.Background(), 5*time.Second)
	defer iptal()
	_, ham, err := websocket.Dial(ctx, o.sunucu.URL+"/ws", &websocket.DialOptions{HTTPHeader: baslik})
	if err == nil || ham == nil || ham.StatusCode != 403 {
		t.Fatalf("iptal edilen kimlik 403 almali: %v %v", ham, err)
	}
	govde, _ := io.ReadAll(ham.Body)
	if !strings.Contains(string(govde), `"hata":"iptal"`) {
		t.Fatalf("govde hata:iptal olmali: %s", govde)
	}
	oz := o.ajanBul(id)
	if oz.Durum != protokol.DurumIptal || oz.Cevrimici || oz.Varsayilan {
		t.Fatalf("ajan iptal, cevrimdisi ve varsayilan degil olmali: %#v", oz)
	}
	// Iptal edilen ajana gorev gitmez.
	if s := o.gorevAkit(protokol.GorevIstegi{Ajan: id, Tur: protokol.TurKabuk, Arg: kabukArg(t, "echo x")}); s.durum != 404 || s.hata.Hata != protokol.HataAjanYok {
		t.Fatalf("iptal edilen ajan 404 ajan_yok vermeli: %d %#v", s.durum, s.hata)
	}
	// Iptal durumunu durdurmak icin yazilan "ajan" gunlugunde belirtec yok.
	if strings.Contains(a.gunluk.String(), a.kimlik.Belirtec) || !strings.Contains(a.gunluk.String(), "iptal") {
		t.Fatalf("ajan gunlugu: %q", a.gunluk.String())
	}
}

func TestGorevSirasindaAjanKopar(t *testing.T) {
	o := yeniOrtam(t)
	a := o.ajanBaslat("", "Kopacak")
	gorev := o.gorevBaslat(protokol.GorevIstegi{Tur: protokol.TurKabuk, Arg: kabukArg(t, agacKomutu(t)), ZamanAsimiSn: 120})
	var d protokol.GorevDurumu
	bekle(t, 20*time.Second, "yardimci baslamadi", func() bool {
		d = o.gorevDurumu(gorev)
		return agacDeseni.MatchString(ciktiMetni(d, "out"))
	})
	ebeveyn, cocuk := agacPidleri(t, ciktiMetni(d, "out"))
	a.durdur(t)
	d = o.gorevBitisiniBekle(gorev, 15*time.Second)
	if d.Kod != -1 || d.Hata != protokol.HataBaglantiKoptu {
		t.Fatalf("baglanti_koptu beklenirdi: %#v", d)
	}
	// Ajan dururken surdurdugu surecleri de oldurur.
	agacOlduBekle(t, ebeveyn, cocuk)
}

func TestKayitHatalari(t *testing.T) {
	o := yeniOrtam(t)
	dizin := filepath.Join(t.TempDir(), "ajan")
	_, err := istemci.Kaydol(context.Background(), o.sunucu.URL, "AAAAAAAA", "x", dizin, nil)
	if !errors.Is(err, istemci.ErrKodGecersiz) {
		t.Fatalf("gecersiz kod ErrKodGecersiz vermeli: %v", err)
	}
	if _, err := istemci.KimlikOku(dizin); !errors.Is(err, istemci.ErrKayitsiz) {
		t.Fatalf("basarisiz kayit kimlik yazmamali: %v", err)
	}
	// Kod tek kullanimliktir.
	kod := o.kodAl("Bir")
	if _, err := istemci.Kaydol(context.Background(), o.sunucu.URL, strings.ToLower(kod), "", dizin, nil); err != nil {
		t.Fatalf("gecerli kod (kucuk harfle) kabul edilmeli: %v", err)
	}
	if _, err := istemci.Kaydol(context.Background(), o.sunucu.URL, kod, "", filepath.Join(t.TempDir(), "iki"), nil); !errors.Is(err, istemci.ErrKodGecersiz) {
		t.Fatalf("kullanilmis kod reddedilmeli: %v", err)
	}
	// Kayitsiz ajan calismaz.
	bos := istemci.Yeni(istemci.Ayar{VeriDizini: t.TempDir(), Gunluk: log.New(io.Discard, "", 0)})
	if err := bos.Calistir(context.Background()); !errors.Is(err, istemci.ErrKayitsiz) {
		t.Fatalf("kayitsiz ajan ErrKayitsiz vermeli: %v", err)
	}
}

// Cevrimdisiyken iptal edilen ajan, baglanmayi denediginde 403 alir ve birakir.
func TestIptalEdilenAjan403AlirVeDurur(t *testing.T) {
	o := yeniOrtam(t)
	a := o.ajanKaydet("", "Sonradan İptal")
	yanit := o.yerel("DELETE", "/yerel/ajan/"+a.kimlik.AjanID, nil)
	yanit.Body.Close()
	if yanit.StatusCode != 200 {
		t.Fatalf("iptal: HTTP %d", yanit.StatusCode)
	}
	a.baslat()
	defer a.iptal()
	select {
	case err := <-a.bitti:
		if !errors.Is(err, istemci.ErrIptal) {
			t.Fatalf("403 alan ajan ErrIptal ile durmali: %v", err)
		}
	case <-time.After(15 * time.Second):
		t.Fatal("403 alan ajan yeniden denemeyi birakmadi")
	}
	if k, err := istemci.KimlikOku(a.dizin); err != nil || k.Durum != protokol.DurumIptal {
		t.Fatalf("kimlik dosyasina durum:iptal yazilmali: %#v %v", k, err)
	}
	if g := a.gunluk.String(); !strings.Contains(g, "yeniden denenmeyecek") || strings.Contains(g, "merkeze bağlandı") {
		t.Fatalf("ajan gunlugu beklenmedik: %q", g)
	}
	if o.ajanBul(a.kimlik.AjanID).Cevrimici {
		t.Fatal("iptal edilen ajan cevrimici gorunmemeli")
	}
}
