package masayerel

// Isletim sisteminden bagimsiz sinamalar: baglanti net.Pipe ile, karsi ucun
// kimligi (Linux'ta SO_PEERCRED'den gelen) elle verilir. Gercek Unix soketi
// ve cekirdek kimligi soket_linux_test.go'dadir.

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
	"reflect"
	"sort"
	"strings"
	"sync"
	"syscall"
	"testing"
	"time"

	"github.com/ubden/maestro/ajan/istemci"
	"github.com/ubden/maestro/protokol"
)

const sinamaUid = 1000

type sahteIstek struct {
	oturum uint32
	yenile string
}

// sahteAjan, merkeze soran ajanin sahtesidir.
type sahteAjan struct {
	mu        sync.Mutex
	istekler  []sahteIstek
	iptaller  []uint32
	err       error
	yanit     *protokol.MasaBilet // nil: her istekte yeni gecerli bilet
	iptalHata error
}

func (a *sahteAjan) MasaBiletIste(_ context.Context, oturum uint32, yenile string) (*protokol.MasaBilet, error) {
	a.mu.Lock()
	defer a.mu.Unlock()
	a.istekler = append(a.istekler, sahteIstek{oturum, yenile})
	if a.err != nil {
		return nil, a.err
	}
	if a.yanit != nil {
		y := *a.yanit
		return &y, nil
	}
	return &protokol.MasaBilet{Bilet: fmt.Sprintf("m1.%016x.%s", len(a.istekler), strings.Repeat("g", 43)), SureSn: 600}, nil
}

func (a *sahteAjan) MasaBiletIptal(oturum uint32) error {
	a.mu.Lock()
	defer a.mu.Unlock()
	a.iptaller = append(a.iptaller, oturum)
	return a.iptalHata
}

func (a *sahteAjan) Durum() istemci.Durum {
	return istemci.Durum{Bagli: true, AjanID: "aj_0123456789ab", Ad: "Salon Pi", Merkez: "https://maestro.example/pwa/ajan/"}
}

func (a *sahteAjan) sayilar() (istek, iptal int) {
	a.mu.Lock()
	defer a.mu.Unlock()
	return len(a.istekler), len(a.iptaller)
}

// tampon, es zamanli yazilabilen gunluktur.
type tampon struct {
	mu sync.Mutex
	b  bytes.Buffer
}

func (t *tampon) Write(p []byte) (int, error) {
	t.mu.Lock()
	defer t.mu.Unlock()
	return t.b.Write(p)
}

func (t *tampon) String() string {
	t.mu.Lock()
	defer t.mu.Unlock()
	return t.b.String()
}

// saat, elle ilerletilen saattir.
type saat struct {
	mu sync.Mutex
	ek time.Duration
}

func (s *saat) simdi() time.Time {
	s.mu.Lock()
	defer s.mu.Unlock()
	return time.Now().Add(s.ek)
}

func (s *saat) ilerlet(d time.Duration) {
	s.mu.Lock()
	s.ek += d
	s.mu.Unlock()
}

func sinamaSunucusu(t *testing.T, a *sahteAjan, degistir ...func(*Ayar)) (*Sunucu, *tampon) {
	t.Helper()
	g := &tampon{}
	ay := Ayar{Uid: sinamaUid, Kullanici: "ubden", Ajan: a, Surum: "sinama", Gunluk: log.New(g, "", 0)}
	for _, d := range degistir {
		d(&ay)
	}
	s, err := yeni(ay)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = s.Kapat() })
	return s, g
}

// bagla, sunucuya net.Pipe ile verilen kimlikle baglanir.
func bagla(t *testing.T, s *Sunucu, k Kimlik) net.Conn {
	t.Helper()
	istemciUcu, sunucuUcu := net.Pipe()
	s.kabulEt(sunucuUcu, k, nil)
	t.Cleanup(func() { _ = istemciUcu.Close() })
	return istemciUcu
}

func baglam(t *testing.T) context.Context {
	t.Helper()
	ctx, iptal := context.WithTimeout(context.Background(), 10*time.Second)
	t.Cleanup(iptal)
	return ctx
}

func satirYaz(t *testing.T, c net.Conn, s string) {
	t.Helper()
	_ = c.SetWriteDeadline(time.Now().Add(5 * time.Second))
	if _, err := io.WriteString(c, s); err != nil {
		t.Fatalf("yazilamadi: %v", err)
	}
}

// satirOku, tek satir okur (ham metin ve cozulmus nesne).
func satirOku(t *testing.T, c net.Conn) (string, map[string]any) {
	t.Helper()
	_ = c.SetReadDeadline(time.Now().Add(5 * time.Second))
	var b []byte
	tek := make([]byte, 1)
	for {
		n, err := c.Read(tek)
		if n == 1 {
			if tek[0] == '\n' {
				break
			}
			b = append(b, tek[0])
			continue
		}
		if err != nil {
			t.Fatalf("satir okunamadi (%q): %v", b, err)
		}
	}
	var m map[string]any
	if err := json.Unmarshal(b, &m); err != nil {
		t.Fatalf("satir JSON degil: %q", b)
	}
	return string(b), m
}

// kapanmaBekle, karsi ucun baglantiyi veri yazmadan kapattigini dogrular.
func kapanmaBekle(t *testing.T, c net.Conn) {
	t.Helper()
	_ = c.SetReadDeadline(time.Now().Add(5 * time.Second))
	b := make([]byte, 64)
	n, err := c.Read(b)
	// Gercek Unix soketinde karsi uc okunmamis veriyle kapatirsa EOF yerine
	// ECONNRESET gelir (CI'da goruldu); ikisi de "kapandi" demektir.
	if n != 0 || !(errors.Is(err, io.EOF) || errors.Is(err, syscall.ECONNRESET)) {
		t.Fatalf("baglanti kapanmaliydi: %q %v", b[:n], err)
	}
}

func bekle(t *testing.T, ileti string, kosul func() bool) {
	t.Helper()
	son := time.Now().Add(5 * time.Second)
	for !kosul() {
		if time.Now().After(son) {
			t.Fatal(ileti)
		}
		time.Sleep(5 * time.Millisecond)
	}
}

// cikisBekle, sunucudaki baglanti sayisi n olana ve kapanan baglantinin
// iptal karari (merkezMu altinda) bitene dek bekler.
func cikisBekle(t *testing.T, s *Sunucu, n int) {
	t.Helper()
	bekle(t, fmt.Sprintf("baglanti sayisi %d olmadi", n), func() bool {
		s.mu.Lock()
		defer s.mu.Unlock()
		return len(s.baglantilar) == n
	})
	// cikar iptal kararini merkezMu altinda verir: kilidi bir kez almak,
	// kararin (ve varsa iptal cagrisinin) bittigini gosterir.
	s.merkezMu.Lock()
	s.merkezMu.Unlock()
}

func TestBiletVerir(t *testing.T) {
	a := &sahteAjan{}
	s, g := sinamaSunucusu(t, a)
	ist := YeniIstemci(bagla(t, s, Kimlik{Uid: sinamaUid, Pid: 42}))
	ctx := baglam(t)
	once := time.Now()
	y, err := ist.BiletIste(ctx, "")
	if err != nil {
		t.Fatal(err)
	}
	if y.T != TMasaBilet || y.Istek != "1" || !strings.HasPrefix(y.Bilet, "m1.") || y.SureSn != 600 ||
		y.Tunel != "https://maestro.example/pwa/ajan/masa" || y.AjanID != "aj_0123456789ab" || y.Ad != "Salon Pi" || y.Oturum != sinamaUid {
		t.Fatalf("yanit: %#v", y)
	}
	if y.Bitis.Nanosecond() != 0 || y.Bitis.Before(once.Add(598*time.Second)) || y.Bitis.After(time.Now().Add(600*time.Second)) {
		t.Fatalf("bitis ajanin saatiyle ~10 dk sonra, saniyeye kesik olmali: %v", y.Bitis)
	}
	y2, err := ist.BiletIste(ctx, y.Bilet)
	if err != nil || y2.Bilet == y.Bilet || y2.Istek != "2" {
		t.Fatalf("yenileme: %#v %v", y2, err)
	}
	a.mu.Lock()
	istekler := append([]sahteIstek(nil), a.istekler...)
	a.mu.Unlock()
	if !reflect.DeepEqual(istekler, []sahteIstek{{sinamaUid, ""}, {sinamaUid, y.Bilet}}) {
		t.Fatalf("merkeze giden istekler: oturum baglananin uid'i, yenile aynen: %#v", istekler)
	}
	if strings.Contains(g.String(), y.Bilet) || strings.Contains(g.String(), y2.Bilet) {
		t.Fatalf("bilet gunluge yazilmamali:\n%s", g.String())
	}
	if !strings.Contains(g.String(), "bilet verildi (uid 1000, pid 42)") {
		t.Fatalf("gunluk: %s", g.String())
	}
}

func TestYanitAlanlari(t *testing.T) {
	s, _ := sinamaSunucusu(t, &sahteAjan{})
	c := bagla(t, s, Kimlik{Uid: sinamaUid})
	izinli := map[string][]string{
		TMasaBilet: {"ad", "ajan_id", "bilet", "bitis", "istek", "oturum", "sure_sn", "t", "tunel"},
		TDurum:     {"ad", "ajan_id", "bagli", "istek", "oturum", "surum", "t", "tunel"},
	}
	for istek, tur := range map[string]string{`{"t":"masa_bilet_iste","istek":"a"}`: TMasaBilet, `{"t":"durum","istek":"b"}`: TDurum} {
		satirYaz(t, c, istek+"\n")
		_, m := satirOku(t, c)
		var anahtarlar []string
		for k := range m {
			anahtarlar = append(anahtarlar, k)
		}
		sort.Strings(anahtarlar)
		if m["t"] != tur || !reflect.DeepEqual(anahtarlar, izinli[tur]) {
			t.Fatalf("%s yanitinin alanlari (ajan belirteci ya da baska bir sey olmamali): %v", tur, m)
		}
	}
}

func TestDurum(t *testing.T) {
	a := &sahteAjan{}
	s, _ := sinamaSunucusu(t, a)
	y, err := YeniIstemci(bagla(t, s, Kimlik{Uid: sinamaUid})).Durum(baglam(t))
	if err != nil {
		t.Fatal(err)
	}
	if y.T != TDurum || y.Bagli == nil || !*y.Bagli || y.AjanID != "aj_0123456789ab" || y.Ad != "Salon Pi" ||
		y.Tunel != "https://maestro.example/pwa/ajan/masa" || y.Oturum != sinamaUid || y.Surum != "sinama" || y.Bilet != "" {
		t.Fatalf("durum: %#v", y)
	}
	if n, _ := a.sayilar(); n != 0 {
		t.Fatal("durum merkezden bilet istememeli")
	}
}

func TestYanlisUidReddedilir(t *testing.T) {
	a := &sahteAjan{}
	s, g := sinamaSunucusu(t, a)
	for _, uid := range []uint32{sinamaUid + 1, 0} { // root da izinli kullanici degilse reddedilir
		c := bagla(t, s, Kimlik{Uid: uid, Pid: 7})
		ham, m := satirOku(t, c)
		if !reflect.DeepEqual(m, map[string]any{"t": THata, "hata": protokol.HataYetkisiz}) {
			t.Fatalf("uid %d: yalniz yetkisiz yazilmali: %s", uid, ham)
		}
		if strings.Contains(ham, "1000") || strings.Contains(ham, "ubden") {
			t.Fatalf("red iletisi izinli kullaniciyi sizdirmamali: %s", ham)
		}
		kapanmaBekle(t, c)
		if !strings.Contains(g.String(), fmt.Sprintf("izinsiz bağlantı reddedildi (uid %d, pid 7)", uid)) {
			t.Fatalf("gunluk: %s", g.String())
		}
	}
	if n, iptal := a.sayilar(); n != 0 || iptal != 0 {
		t.Fatal("izinsiz baglanti merkeze hicbir sey sormamali")
	}
	// Izinsiz baglanti es zamanli siniri tuketmez.
	s.mu.Lock()
	n := len(s.baglantilar)
	s.mu.Unlock()
	if n != 0 {
		t.Fatalf("reddedilen baglanti kayitli kalmamali: %d", n)
	}
}

func TestIzinsizBaglantiIstekYollasaDaYanitAlmaz(t *testing.T) {
	a := &sahteAjan{}
	s, _ := sinamaSunucusu(t, a)
	c := bagla(t, s, Kimlik{Uid: sinamaUid + 5})
	go func() { _, _ = io.WriteString(c, `{"t":"masa_bilet_iste","istek":"1"}`+"\n") }()
	_, m := satirOku(t, c)
	if m["hata"] != protokol.HataYetkisiz {
		t.Fatalf("yetkisiz beklenirdi: %v", m)
	}
	kapanmaBekle(t, c)
	if n, _ := a.sayilar(); n != 0 {
		t.Fatal("izinsiz istemcinin istegi merkeze gitmemeli")
	}
}

func TestKimlikAlinamazsaKapanir(t *testing.T) {
	s, g := sinamaSunucusu(t, &sahteAjan{})
	istemciUcu, sunucuUcu := net.Pipe()
	defer istemciUcu.Close()
	s.kabulEt(sunucuUcu, Kimlik{}, errors.New("getsockopt: sahte"))
	kapanmaBekle(t, istemciUcu)
	if !strings.Contains(g.String(), "kimliği alınamadı") {
		t.Fatalf("gunluk: %s", g.String())
	}
}

func TestKopuncaIptal(t *testing.T) {
	a := &sahteAjan{}
	st := &saat{}
	s, g := sinamaSunucusu(t, a, func(ay *Ayar) { ay.Simdi = st.simdi })
	ctx := baglam(t)

	// Bilet tutan baglanti kapaninca iptal.
	c := bagla(t, s, Kimlik{Uid: sinamaUid, Pid: 11})
	if _, err := YeniIstemci(c).BiletIste(ctx, ""); err != nil {
		t.Fatal(err)
	}
	_ = c.Close()
	cikisBekle(t, s, 0)
	a.mu.Lock()
	iptaller := append([]uint32(nil), a.iptaller...)
	a.mu.Unlock()
	if !reflect.DeepEqual(iptaller, []uint32{sinamaUid}) {
		t.Fatalf("kopan baglantinin oturumu iptal edilmeli: %v", iptaller)
	}
	if !strings.Contains(g.String(), "biletler iptal ettirildi (uid 1000, pid 11)") {
		t.Fatalf("gunluk: %s", g.String())
	}

	// Bilet almayan baglanti kapaninca iptal yok.
	c = bagla(t, s, Kimlik{Uid: sinamaUid})
	if _, err := YeniIstemci(c).Durum(ctx); err != nil {
		t.Fatal(err)
	}
	_ = c.Close()
	cikisBekle(t, s, 0)

	// Suresi dolmus bilet iptal ettirilmez.
	c = bagla(t, s, Kimlik{Uid: sinamaUid})
	if _, err := YeniIstemci(c).BiletIste(ctx, ""); err != nil {
		t.Fatal(err)
	}
	st.ilerlet(601 * time.Second)
	_ = c.Close()
	cikisBekle(t, s, 0)
	if _, n := a.sayilar(); n != 1 {
		t.Fatalf("yalniz ilk baglanti iptal ettirmeliydi: %d iptal", n)
	}
}

func TestIkiBaglantiSonKapanincaIptal(t *testing.T) {
	a := &sahteAjan{}
	s, _ := sinamaSunucusu(t, a)
	ctx := baglam(t)
	c1, c2 := bagla(t, s, Kimlik{Uid: sinamaUid}), bagla(t, s, Kimlik{Uid: sinamaUid})
	for _, c := range []net.Conn{c1, c2} {
		if _, err := YeniIstemci(c).BiletIste(ctx, ""); err != nil {
			t.Fatal(err)
		}
	}
	_ = c1.Close()
	cikisBekle(t, s, 1)
	if _, n := a.sayilar(); n != 0 {
		t.Fatal("ayni kullanicinin bilet tutan baska baglantisi varken iptal edilmemeli (merkezin iptali oturum basina)")
	}
	_ = c2.Close()
	cikisBekle(t, s, 0)
	if _, n := a.sayilar(); n != 1 {
		t.Fatalf("son bilet tutan baglanti kapaninca iptal: %d", n)
	}
}

func TestAcikIptal(t *testing.T) {
	a := &sahteAjan{}
	s, _ := sinamaSunucusu(t, a)
	ctx := baglam(t)
	c := bagla(t, s, Kimlik{Uid: sinamaUid})
	ist := YeniIstemci(c)
	if _, err := ist.BiletIste(ctx, ""); err != nil {
		t.Fatal(err)
	}
	if err := ist.Iptal(ctx); err != nil {
		t.Fatal(err)
	}
	if _, n := a.sayilar(); n != 1 {
		t.Fatalf("iptal istegi merkeze gitmeli: %d", n)
	}
	_ = c.Close()
	cikisBekle(t, s, 0)
	if _, n := a.sayilar(); n != 1 {
		t.Fatalf("iptal edilmis bilet kapanista yeniden iptal ettirilmez: %d", n)
	}
	// Merkeze yazilamazsa hata doner.
	a.mu.Lock()
	a.iptalHata = errors.New("yazilamadi")
	a.mu.Unlock()
	err := YeniIstemci(bagla(t, s, Kimlik{Uid: sinamaUid})).Iptal(ctx)
	var h *Hata
	if !errors.As(err, &h) || h.Kod != protokol.HataCevrimdisi {
		t.Fatalf("cevrimdisi beklenirdi: %v", err)
	}
}

func TestHizSiniri(t *testing.T) {
	a := &sahteAjan{}
	st := &saat{}
	s, _ := sinamaSunucusu(t, a, func(ay *Ayar) { ay.DakikadaBilet = 2; ay.Simdi = st.simdi })
	ctx := baglam(t)
	ist := YeniIstemci(bagla(t, s, Kimlik{Uid: sinamaUid}))
	for i := 0; i < 2; i++ {
		if _, err := ist.BiletIste(ctx, ""); err != nil {
			t.Fatal(err)
		}
	}
	_, err := ist.BiletIste(ctx, "")
	var h *Hata
	if !errors.As(err, &h) || h.Kod != protokol.HataCokFazlaIstek {
		t.Fatalf("cok_fazla_istek beklenirdi: %v", err)
	}
	if n, _ := a.sayilar(); n != 2 {
		t.Fatalf("siniri asan istek merkeze gitmemeli: %d", n)
	}
	// Baska baglanti da ayni siniri paylasir.
	if _, err := YeniIstemci(bagla(t, s, Kimlik{Uid: sinamaUid})).BiletIste(ctx, ""); !errors.As(err, &h) || h.Kod != protokol.HataCokFazlaIstek {
		t.Fatalf("sinir baglanti basina degil sunucu basina: %v", err)
	}
	st.ilerlet(61 * time.Second)
	if _, err := ist.BiletIste(ctx, ""); err != nil {
		t.Fatalf("dakika dolunca yeniden verilmeli: %v", err)
	}
}

func TestEsZamanliBaglantiSiniri(t *testing.T) {
	s, g := sinamaSunucusu(t, &sahteAjan{}, func(ay *Ayar) { ay.EnCokBaglanti = 2 })
	ctx := baglam(t)
	c1, c2 := bagla(t, s, Kimlik{Uid: sinamaUid}), bagla(t, s, Kimlik{Uid: sinamaUid})
	for _, c := range []net.Conn{c1, c2} {
		if _, err := YeniIstemci(c).Durum(ctx); err != nil {
			t.Fatal(err)
		}
	}
	c3 := bagla(t, s, Kimlik{Uid: sinamaUid, Pid: 33})
	_, m := satirOku(t, c3)
	if m["t"] != THata || m["hata"] != protokol.HataMesgul {
		t.Fatalf("mesgul beklenirdi: %v", m)
	}
	kapanmaBekle(t, c3)
	if !strings.Contains(g.String(), "pid 33 reddedildi") {
		t.Fatalf("gunluk: %s", g.String())
	}
	_ = c1.Close()
	cikisBekle(t, s, 1)
	if _, err := YeniIstemci(bagla(t, s, Kimlik{Uid: sinamaUid})).Durum(ctx); err != nil {
		t.Fatalf("yer acilinca kabul edilmeli: %v", err)
	}
}

func TestIstekBoyutu(t *testing.T) {
	s, _ := sinamaSunucusu(t, &sahteAjan{})
	// Tam sinirda ("\n" dahil EnBuyukIstek bayt) kabul.
	c := bagla(t, s, Kimlik{Uid: sinamaUid})
	istek := `{"t":"durum","istek":"s"}`
	tam := istek + strings.Repeat(" ", EnBuyukIstek-len(istek)-1) + "\n"
	go func() { _, _ = io.WriteString(c, tam) }()
	if _, m := satirOku(t, c); m["t"] != TDurum {
		t.Fatalf("sinirdaki istek kabul edilmeli: %v", m)
	}
	// Bir bayt fazlasi: hata ve kapanis.
	c = bagla(t, s, Kimlik{Uid: sinamaUid})
	go func() { _, _ = io.WriteString(c, istek+strings.Repeat(" ", EnBuyukIstek-len(istek))+"\n") }()
	if _, m := satirOku(t, c); m["hata"] != protokol.HataGecersizIstek || m["neden"] != "istek çok büyük" {
		t.Fatalf("buyuk istek: %v", m)
	}
	kapanmaBekle(t, c)
	// Satir sonu hic gelmeyen buyuk akis da ayni.
	c = bagla(t, s, Kimlik{Uid: sinamaUid})
	go func() { _, _ = c.Write(bytes.Repeat([]byte("a"), 3*EnBuyukIstek)) }()
	if _, m := satirOku(t, c); m["hata"] != protokol.HataGecersizIstek {
		t.Fatalf("satir sonsuz akis: %v", m)
	}
	kapanmaBekle(t, c)
}

func TestBozukIstek(t *testing.T) {
	a := &sahteAjan{}
	s, _ := sinamaSunucusu(t, a)
	c := bagla(t, s, Kimlik{Uid: sinamaUid})
	for _, d := range []struct {
		istek string
		tur   string
		neden string
	}{
		{"{bozuk", THata, "istek JSON değil"},
		{`{"t":"bilinmeyen","istek":"9"}`, THata, "bilinmeyen istek türü"},
		{`{"t":"durum","istek":"` + strings.Repeat("x", 65) + `"}`, THata, "istek alanı geçersiz"},
		{`{"t":"durum","istek":"a\u0001"}`, THata, "istek alanı geçersiz"},
	} {
		satirYaz(t, c, d.istek+"\n")
		_, m := satirOku(t, c)
		if m["t"] != d.tur || m["hata"] != protokol.HataGecersizIstek || m["neden"] != d.neden {
			t.Fatalf("%s: %v", d.istek, m)
		}
	}
	// Bos satir yok sayilir; gecerli istek ayni baglantida calisir.
	satirYaz(t, c, "\n  \n"+`{"t":"durum","istek":"7"}`+"\n")
	if _, m := satirOku(t, c); m["t"] != TDurum || m["istek"] != "7" {
		t.Fatalf("bozuk istekten sonra baglanti surmeli: %v", m)
	}
	// Yenile siniri: merkeze sorulmaz. Bu besinci gecersiz istek: yanittan
	// sonra baglanti kapanir.
	satirYaz(t, c, `{"t":"masa_bilet_iste","istek":"8","yenile":"`+strings.Repeat("y", 129)+`"}`+"\n")
	if _, m := satirOku(t, c); m["t"] != TMasaBilet || m["istek"] != "8" || m["hata"] != protokol.HataGecersizIstek {
		t.Fatalf("uzun yenile: %v", m)
	}
	kapanmaBekle(t, c)
	if n, _ := a.sayilar(); n != 0 {
		t.Fatal("gecersiz istek merkeze gitmemeli")
	}
}

func TestOkumaZamanAsimi(t *testing.T) {
	a := &sahteAjan{}
	s, _ := sinamaSunucusu(t, a, func(ay *Ayar) { ay.IlkIstekSuresi = 100 * time.Millisecond; ay.BostaSure = 300 * time.Millisecond })
	// Ilk istek gelmezse kapanir.
	kapanmaBekle(t, bagla(t, s, Kimlik{Uid: sinamaUid}))
	// Istekten sonra bosta kalan (bilet tutan) baglanti kapanir ve bilet iptal ettirilir.
	c := bagla(t, s, Kimlik{Uid: sinamaUid})
	if _, err := YeniIstemci(c).BiletIste(baglam(t), ""); err != nil {
		t.Fatal(err)
	}
	kapanmaBekle(t, c)
	cikisBekle(t, s, 0)
	if _, n := a.sayilar(); n != 1 {
		t.Fatalf("zaman asiminda kapanan baglantinin bileti iptal ettirilmeli: %d", n)
	}
}

// izinliAjan, merkezin izinlerini de bildiren ajandir (*istemci.Istemci gibi).
type izinliAjan struct {
	sahteAjan
	iz *protokol.AjanIzinleri
}

func (a *izinliAjan) Izinler() *protokol.AjanIzinleri { return a.iz }

// TestDurumIzinleri: durum yaniti merkezin izinlerini tasir
// (biliniyorsa); istemci bilet istemeden "konusma kapali" gosterebilir.
func TestDurumIzinleri(t *testing.T) {
	iz := protokol.AjanIzinleri{Masa: false, Dinleme: true}
	a := &izinliAjan{iz: &iz}
	s, _ := sinamaSunucusu(t, &a.sahteAjan, func(ay *Ayar) { ay.Ajan = a })
	c := bagla(t, s, Kimlik{Uid: sinamaUid})
	satirYaz(t, c, `{"t":"durum","istek":"d"}`+"\n")
	ham, m := satirOku(t, c)
	izm, _ := m["izinler"].(map[string]any)
	if m["t"] != TDurum || izm == nil || izm["masa"] != false || izm["dinleme"] != true || izm["el"] != false {
		t.Fatalf("durum izinleri tasimali: %s", ham)
	}
	// Bilinmiyorsa alan yazilmaz.
	b := &izinliAjan{}
	s2, _ := sinamaSunucusu(t, &b.sahteAjan, func(ay *Ayar) { ay.Ajan = b })
	c2 := bagla(t, s2, Kimlik{Uid: sinamaUid})
	satirYaz(t, c2, `{"t":"durum","istek":"d"}`+"\n")
	if ham, m := satirOku(t, c2); m["izinler"] != nil {
		t.Fatalf("bilinmeyen izinler yazilmamali: %s", ham)
	}
}

func TestHataEslemesi(t *testing.T) {
	for _, d := range []struct {
		err   error
		yanit *protokol.MasaBilet
		kod   string
		neden string
	}{
		{istemci.ErrMerkezeBagliDegil, nil, protokol.HataCevrimdisi, "ajan merkeze bağlı değil"},
		{istemci.ErrMasaKapali, nil, protokol.HataMasaKapali, "masa kipi bu ajanda kapalı"},
		{istemci.ErrMerkezYanitsiz, nil, protokol.HataCevrimdisi, "merkez yanıt vermedi"},
		{errors.New("gizli ayrinti /var/lib/maestro-ajan/ajan.json"), nil, protokol.HataCevrimdisi, "merkeze ulaşılamadı"},
		{nil, &protokol.MasaBilet{Hata: protokol.HataMasaYok}, protokol.HataMasaYok, "merkezde masa tüneli yapılandırılmamış"},
		// sahibi bu cihazdan konusmayi kapatti; istemci acik bir durum gosterebilsin diye ayri kod.
		{nil, &protokol.MasaBilet{Hata: protokol.HataMasaIzinYok}, protokol.HataMasaIzinYok, "bu cihazdan Maestro'ya konuşma merkezden kapatıldı (konsoldan açılabilir)"},
		{nil, &protokol.MasaBilet{Hata: protokol.HataBiletGecersiz}, protokol.HataBiletGecersiz, "yenilenmek istenen bilet geçersiz"},
		{nil, &protokol.MasaBilet{Hata: protokol.HataCokFazlaIstek}, protokol.HataCokFazlaIstek, "merkez çok fazla bilet isteği dedi"},
		{nil, &protokol.MasaBilet{Bilet: ""}, protokol.HataIcHata, "merkezin yanıtı eksik"},
		{nil, &protokol.MasaBilet{Bilet: "m1.x", SureSn: 0}, protokol.HataIcHata, "merkezin yanıtı eksik"},
	} {
		a := &sahteAjan{err: d.err, yanit: d.yanit}
		s, _ := sinamaSunucusu(t, a)
		c := bagla(t, s, Kimlik{Uid: sinamaUid})
		satirYaz(t, c, `{"t":"masa_bilet_iste","istek":"h"}`+"\n")
		ham, m := satirOku(t, c)
		if m["t"] != TMasaBilet || m["istek"] != "h" || m["hata"] != d.kod || m["neden"] != d.neden || m["bilet"] != nil || m["tunel"] != nil {
			t.Errorf("%v %#v: %s", d.err, d.yanit, ham)
		}
		if strings.Contains(ham, "ajan.json") {
			t.Errorf("hata ayrintisi sizmamali: %s", ham)
		}
		_ = c.Close()
		cikisBekle(t, s, 0)
		if _, n := a.sayilar(); n != 0 {
			t.Errorf("bilet verilmediyse kapanista iptal yok: %v", d.err)
		}
	}
}

func TestKapatBiletleriIptalEder(t *testing.T) {
	a := &sahteAjan{}
	s, _ := sinamaSunucusu(t, a)
	c := bagla(t, s, Kimlik{Uid: sinamaUid})
	if _, err := YeniIstemci(c).BiletIste(baglam(t), ""); err != nil {
		t.Fatal(err)
	}
	if err := s.Kapat(); err != nil {
		t.Fatal(err)
	}
	kapanmaBekle(t, c)
	if _, n := a.sayilar(); n != 1 {
		t.Fatalf("kapanista gecerli bilet iptal ettirilmeli: %d", n)
	}
	// Kapanmis sunucu yeni baglanti kabul etmez.
	c2 := bagla(t, s, Kimlik{Uid: sinamaUid})
	kapanmaBekle(t, c2)
}

func TestIstemciAyriIstekKimlikleri(t *testing.T) {
	s, _ := sinamaSunucusu(t, &sahteAjan{})
	c := bagla(t, s, Kimlik{Uid: sinamaUid})
	ist := YeniIstemci(c)
	ctx := baglam(t)
	for i := 1; i <= 3; i++ {
		y, err := ist.Durum(ctx)
		if err != nil || y.Istek != fmt.Sprint(i) {
			t.Fatalf("%d: %#v %v", i, y, err)
		}
	}
	// Iptal edilen baglam istegi keser.
	kisa, iptal := context.WithCancel(context.Background())
	iptal()
	if _, err := ist.Durum(kisa); !errors.Is(err, context.Canceled) {
		t.Fatalf("iptal edilmis baglam: %v", err)
	}
}

func TestYetenekEkle(t *testing.T) {
	b := protokol.Bilgi{Yetenekler: []string{protokol.YetenekKabuk}}
	YetenekEkle(&b)
	YetenekEkle(&b)
	if !reflect.DeepEqual(b.Yetenekler, []string{protokol.YetenekKabuk, "masa_yerel"}) {
		t.Fatalf("yetenekler: %v", b.Yetenekler)
	}
}

func TestTunelAdresi(t *testing.T) {
	for merkez, beklenen := range map[string]string{
		"https://maestro.ornek.com/pwa/ajan":  "https://maestro.ornek.com/pwa/ajan/masa",
		"https://maestro.ornek.com/pwa/ajan/": "https://maestro.ornek.com/pwa/ajan/masa",
		"":                                    "",
	} {
		if g := tunelAdresi(merkez); g != beklenen {
			t.Errorf("%q: %q", merkez, g)
		}
	}
}

// Satir okuyucunun istemci tarafi: Yanit cozumu bilinmeyen alanlari yok sayar.
func TestYanitIleriUyum(t *testing.T) {
	var y Yanit
	if err := json.NewDecoder(bufio.NewReader(strings.NewReader(`{"t":"durum","yeni_alan":1,"bagli":false}`))).Decode(&y); err != nil {
		t.Fatal(err)
	}
	if y.Bagli == nil || *y.Bagli {
		t.Fatalf("bagli false okunmali: %#v", y)
	}
}
