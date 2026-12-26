package guncelleme

import (
	"bytes"
	"context"
	"crypto/ed25519"
	"crypto/sha256"
	"encoding/hex"
	"errors"
	"io"
	"io/fs"
	"log"
	"net"
	"net/http"
	"net/http/httptest"
	"net/url"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"sync/atomic"
	"testing"
	"time"

	"github.com/ubden/maestro/protokol"
	"github.com/ubden/maestro/surum"
	"github.com/ubden/maestro/surum/bildirim"
)

// --- sahte dosya sistemi ---

// errSahteGecici, sinamada gecici (yeniden denenebilir) kilit/paylasim
// hatasini temsil eder.
var errSahteGecici = errors.New("sahte geçici kilit")

type sahteFS struct {
	mu      sync.Mutex
	d       map[string][]byte
	hatalar map[string]error // "islem yol" -> hata (her zaman)
	gecici  map[string]int   // "islem yol" -> kalan gecici hata sayisi (sonra basarir)
}

func yeniSahteFS() *sahteFS {
	return &sahteFS{d: map[string][]byte{}, hatalar: map[string]error{}, gecici: map[string]int{}}
}

func (f *sahteFS) hata(islem, yol string) error {
	return f.hatalar[islem+" "+yol]
}

// geciciKontrol, bu islem/yol icin kalan gecici hata varsa birini tuketip
// errSahteGecici doner (g.mu test tarafindan degil, sahteFS.mu altinda cagrilir).
func (f *sahteFS) geciciKontrol(islem, yol string) error {
	k := islem + " " + yol
	if f.gecici[k] > 0 {
		f.gecici[k]--
		return errSahteGecici
	}
	return nil
}

func (f *sahteFS) Oku(yol string) ([]byte, error) {
	f.mu.Lock()
	defer f.mu.Unlock()
	b, ok := f.d[yol]
	if !ok {
		return nil, fs.ErrNotExist
	}
	return append([]byte(nil), b...), nil
}

func (f *sahteFS) KorunmusYaz(yol string, veri []byte) error {
	f.mu.Lock()
	defer f.mu.Unlock()
	if err := f.geciciKontrol("yaz", yol); err != nil {
		return err
	}
	if err := f.hata("yaz", yol); err != nil {
		return err
	}
	f.d[yol] = append([]byte(nil), veri...)
	return nil
}

type sahteYazici struct {
	f   *sahteFS
	yol string
	b   bytes.Buffer
}

func (w *sahteYazici) Write(p []byte) (int, error) { return w.b.Write(p) }
func (w *sahteYazici) Close() error {
	w.f.mu.Lock()
	defer w.f.mu.Unlock()
	w.f.d[w.yol] = append([]byte(nil), w.b.Bytes()...)
	return nil
}

func (f *sahteFS) Olustur(yol string) (io.WriteCloser, error) {
	if err := f.hata("olustur", yol); err != nil {
		return nil, err
	}
	return &sahteYazici{f: f, yol: yol}, nil
}

func (f *sahteFS) Ac(yol string) (io.ReadCloser, error) {
	b, err := f.Oku(yol)
	if err != nil {
		return nil, err
	}
	return io.NopCloser(bytes.NewReader(b)), nil
}

func (f *sahteFS) YenidenAdlandir(eski, yeni string) error {
	f.mu.Lock()
	defer f.mu.Unlock()
	if err := f.geciciKontrol("ad", eski); err != nil {
		return err
	}
	if err := f.hata("ad", eski); err != nil {
		return err
	}
	b, ok := f.d[eski]
	if !ok {
		return fs.ErrNotExist
	}
	delete(f.d, eski)
	f.d[yeni] = b
	return nil
}

func (f *sahteFS) Bagla(eski, yeni string) error {
	f.mu.Lock()
	defer f.mu.Unlock()
	b, ok := f.d[eski]
	if !ok {
		return fs.ErrNotExist
	}
	f.d[yeni] = append([]byte(nil), b...)
	return nil
}

func (f *sahteFS) Sil(yol string) error {
	f.mu.Lock()
	defer f.mu.Unlock()
	delete(f.d, yol)
	return nil
}

func (f *sahteFS) Var(yol string) bool {
	f.mu.Lock()
	defer f.mu.Unlock()
	_, ok := f.d[yol]
	return ok
}

func (f *sahteFS) Calistirilabilir(string) error { return nil }

func (f *sahteFS) icerik(yol string) string {
	b, err := f.Oku(yol)
	if err != nil {
		return "<yok>"
	}
	return string(b)
}

// --- sahte saat, ajan ve merkez ---

type sahteSaat struct {
	mu sync.Mutex
	t  time.Time
}

func (s *sahteSaat) Simdi() time.Time {
	s.mu.Lock()
	defer s.mu.Unlock()
	return s.t
}

func (s *sahteSaat) ilerlet(d time.Duration) {
	s.mu.Lock()
	s.t = s.t.Add(d)
	s.mu.Unlock()
}

type sahteAjan struct {
	merkez  string
	bagli   atomic.Bool
	mesgul  atomic.Int32 // her soruda bir azalir (0'da kalir) eger azal ise
	azal    bool
	kabul   atomic.Bool
	kapandi atomic.Int32
	bilgi   atomic.Int32
}

func (a *sahteAjan) MerkezAdresi() string { return a.merkez }
func (a *sahteAjan) Bagli() bool          { return a.bagli.Load() }
func (a *sahteAjan) SurenGorevSayisi(haric ...string) int {
	if len(haric) != 1 || haric[0] != protokol.TurGuncelle {
		panic("guncelle gorevi haric tutulmali")
	}
	n := a.mesgul.Load()
	if a.azal && n > 0 {
		a.mesgul.Add(-1)
	}
	return int(n)
}
func (a *sahteAjan) GorevKabulu(acik bool) {
	a.kabul.Store(acik)
	if !acik {
		a.kapandi.Add(1)
	}
}
func (a *sahteAjan) BilgiDegisti() { a.bilgi.Add(1) }

type sahteMerkez struct {
	mu       sync.Mutex
	ham      []byte
	imza     []byte
	dosyalar map[string][]byte
	indirme  int
}

func (m *sahteMerkez) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	m.mu.Lock()
	defer m.mu.Unlock()
	switch {
	case r.URL.Path == "/surum/bildirim.json" && m.ham != nil:
		w.Write(m.ham)
	case r.URL.Path == "/surum/bildirim.json.imza" && m.imza != nil:
		w.Write(m.imza)
	case strings.HasPrefix(r.URL.Path, "/indir/"):
		b, ok := m.dosyalar[strings.TrimPrefix(r.URL.Path, "/indir/")]
		if !ok {
			http.NotFound(w, r)
			return
		}
		m.indirme++
		w.Write(b)
	default:
		w.WriteHeader(503)
		w.Write([]byte(`{"hata":"surum_yok"}`))
	}
}

const ikili = `C:\Program Files\Maestro\maestro-ajan-istemci.exe`
const veri = `C:\ProgramData\Maestro\ajan`

type ortam struct {
	t       *testing.T
	fs      *sahteFS
	saat    *sahteSaat
	ajan    *sahteAjan
	merkez  *sahteMerkez
	sunucu  *httptest.Server
	ozel    ed25519.PrivateKey
	anahtar surum.Anahtar
	acilis  string
	cikis   chan string
	gunluk  *bytes.Buffer
	kip     string
}

func yeniOrtam(t *testing.T) *ortam {
	t.Helper()
	acik, ozel, _ := bildirim.AnahtarUret()
	o := &ortam{
		t: t, fs: yeniSahteFS(), saat: &sahteSaat{t: time.Date(2026, 11, 29, 12, 0, 0, 0, time.UTC)},
		ajan: &sahteAjan{}, merkez: &sahteMerkez{dosyalar: map[string][]byte{}}, ozel: ozel,
		anahtar: surum.Anahtar{Ad: "birincil", Acik: acik, Kimlik: surum.AnahtarKimligi(acik)},
		acilis:  "acilis-1", cikis: make(chan string, 8), gunluk: &bytes.Buffer{}, kip: TakasWindows,
	}
	o.sunucu = httptest.NewServer(o.merkez)
	t.Cleanup(o.sunucu.Close)
	o.ajan.merkez = o.sunucu.URL
	o.ajan.kabul.Store(true)
	o.fs.d[ikili] = []byte("ikili 0.3.0")
	return o
}

// yayinla, merkeze imzali bildirim ve ikiliyi koyar.
func (o *ortam) yayinla(s string, sira int64, icerik string) *bildirim.Bildirim {
	o.t.Helper()
	ad := bildirim.IkiliAdi(s, "windows", "amd64")
	h := sha256.Sum256([]byte(icerik))
	b := &bildirim.Bildirim{Surum: s, Sira: sira, Gecerlilik: o.saat.Simdi().Add(90 * 24 * time.Hour),
		Dosyalar: map[string]bildirim.Dosya{"windows/amd64": {Ad: ad, Boyut: int64(len(icerik)), Sha256: hex.EncodeToString(h[:])}}}
	ham, err := bildirim.Kodla(b)
	if err != nil {
		o.t.Fatal(err)
	}
	imza, _ := bildirim.Imzala(o.ozel, ham)
	o.merkez.mu.Lock()
	o.merkez.ham, o.merkez.imza = ham, imza
	o.merkez.dosyalar[ad] = []byte(icerik)
	o.merkez.mu.Unlock()
	return b
}

func (o *ortam) guncelleyici(calisan string, degistir ...func(*Ayar)) *Guncelleyici {
	a := Ayar{
		VeriDizini: veri, Ikili: ikili, Surum: calisan, Anahtarlar: []surum.Anahtar{o.anahtar},
		Platform: "windows/amd64", Gunluk: log.New(o.gunluk, "", 0), FS: o.fs, Saat: o.saat.Simdi,
		Acilis: func() string { return o.acilis }, TakasKipi: o.kip,
		SaglikSuresi: 60 * time.Second, OnaySiniri: 15 * time.Minute, BosBekleme: 200 * time.Millisecond,
		BosYoklama: 5 * time.Millisecond, CikisGecikmesi: time.Millisecond,
		Cikis: func(neden string) { o.cikis <- neden },
	}
	for _, d := range degistir {
		d(&a)
	}
	return Yeni(a, o.ajan)
}

func (o *ortam) cikisBekle() string {
	o.t.Helper()
	select {
	case n := <-o.cikis:
		return n
	case <-time.After(5 * time.Second):
		o.t.Fatal("cikis istenmedi")
		return ""
	}
}

func (o *ortam) cikisYok() {
	o.t.Helper()
	select {
	case n := <-o.cikis:
		o.t.Fatalf("cikis istenmemeliydi: %s", n)
	case <-time.After(30 * time.Millisecond):
	}
}

func (o *ortam) kayit() Kayit {
	o.t.Helper()
	k, err := KayitOku(o.fs, veri)
	if err != nil {
		o.t.Fatal(err)
	}
	return *k
}

// saglikliCalis, bagli kalarak saglik suresi dolana dek Tik cagirir.
func (o *ortam) saglikliCalis(g *Guncelleyici, sure time.Duration) {
	o.t.Helper()
	o.ajan.bagli.Store(true)
	for gecen := time.Duration(0); gecen <= sure; gecen += time.Second {
		if g.Tik(true) {
			o.t.Fatal("saglikli calisma geri almamali")
		}
		o.saat.ilerlet(time.Second)
	}
}

// --- sinamalar ---

func TestMutluYolWindows(t *testing.T) {
	o := yeniOrtam(t)
	b := o.yayinla("0.4.0", 100, "ikili 0.4.0")
	g := o.guncelleyici("0.3.0")
	if g.Baslangic() != BaslaNormal {
		t.Fatal("bekleyen yokken normal")
	}
	var satirlar []string
	s := g.Denetle(context.Background(), func(m string) { satirlar = append(satirlar, m) })
	if s.Durum != protokol.GuncellemeUygulaniyor || s.HedefSurum != "0.4.0" || s.Sira != 100 {
		t.Fatalf("sonuc: %#v\n%s", s, o.gunluk)
	}
	if o.cikisBekle() != protokol.VedaGuncelleme {
		t.Fatal("veda nedeni guncelleme olmali")
	}
	// Surec cikmadan gelen ikinci denetim (otomatik ya da gorev) ikinci kez takas yapmaz.
	if s2 := g.Denetle(context.Background(), nil); s2.Durum != protokol.GuncellemeUygulaniyor || o.merkez.indirme != 1 {
		t.Fatalf("ikinci denetim yeniden indirmemeli: %#v (%d indirme)", s2, o.merkez.indirme)
	}
	o.cikisYok()
	if o.fs.icerik(ikili) != "ikili 0.4.0" || o.fs.icerik(ikili+".eski") != "ikili 0.3.0" || o.fs.Var(ikili+".yeni") {
		t.Fatalf("takas: ikili=%q eski=%q", o.fs.icerik(ikili), o.fs.icerik(ikili+".eski"))
	}
	if o.ajan.kabul.Load() {
		t.Fatal("takastan sonra yeni gorev kabul edilmemeli")
	}
	k := o.kayit()
	if k.Bekleyen == nil || k.Bekleyen.YeniSurum != "0.4.0" || k.Bekleyen.EskiSurum != "0.3.0" || k.Bekleyen.Sira != 100 || k.SonDeneme.Sayi != 1 || k.KabulSira != 0 {
		t.Fatalf("kayit: %#v", k)
	}
	if !strings.Contains(strings.Join(satirlar, ""), "SHA-256") {
		t.Fatalf("ilerleme satirlari: %q", satirlar)
	}

	// Yeni surum baslar: onay bekler, 60 sn bagli kalinca onaylar.
	g2 := o.guncelleyici("0.4.0")
	if g2.Baslangic() != BaslaOnayBekle || g2.Bilgi().Durum != protokol.GuncellemeOnayBekliyor {
		t.Fatalf("onay beklemeli: %#v", g2.Bilgi())
	}
	if s := g2.Denetle(context.Background(), nil); s.Durum != protokol.GuncellemeOnayBekliyor {
		t.Fatalf("onay beklerken yeni guncelleme yapilmaz: %#v", s)
	}
	// Kopup baglanan sayac sifirlanir.
	o.ajan.bagli.Store(true)
	for i := 0; i < 50; i++ {
		g2.Tik(true)
		o.saat.ilerlet(time.Second)
	}
	g2.Tik(false)
	o.saat.ilerlet(time.Second)
	if !g2.OnayBekliyor() {
		t.Fatal("kesintili baglanti onaylamamali")
	}
	o.saglikliCalis(g2, 61*time.Second)
	if g2.OnayBekliyor() {
		t.Fatal("60 sn bagli kalinca onaylanmali")
	}
	k = o.kayit()
	if k.Bekleyen != nil || k.KabulSira != b.Sira || k.SonOlay == nil || k.SonOlay.Tur != OlayGuncellendi || k.SonDeneme != nil {
		t.Fatalf("onay kaydi: %#v %#v", k, k.SonOlay)
	}
	if !o.fs.Var(ikili + ".eski") {
		t.Fatal("yedek elle donus icin kalmali")
	}
	// Ayni bildirim artik guncel.
	if s := g2.Denetle(context.Background(), nil); s.Durum != protokol.GuncellemeGuncel {
		t.Fatalf("guncel olmali: %#v", s)
	}
	o.cikisYok()
}

func TestMutluYolUnix(t *testing.T) {
	o := yeniOrtam(t)
	o.kip = TakasUnix
	o.yayinla("0.4.0", 100, "ikili 0.4.0")
	g := o.guncelleyici("0.3.0")
	if s := g.Denetle(context.Background(), nil); s.Durum != protokol.GuncellemeUygulaniyor {
		t.Fatalf("%#v", s)
	}
	o.cikisBekle()
	if o.fs.icerik(ikili) != "ikili 0.4.0" || o.fs.icerik(ikili+".eski") != "ikili 0.3.0" {
		t.Fatal("unix takasi")
	}
	g2 := o.guncelleyici("0.4.0")
	g2.Baslangic()
	// Cokme dongusu: geri alma .eski'yi ikilinin uzerine adlandirir.
	for i := 0; i < 3; i++ {
		o.guncelleyici("0.4.0").Baslangic()
	}
	if o.fs.icerik(ikili) != "ikili 0.3.0" || o.fs.Var(ikili+".eski") || o.fs.Var(ikili+".bozuk") {
		t.Fatalf("unix geri alma: %q", o.fs.icerik(ikili))
	}
}

func TestCokmeDongusuGeriAlir(t *testing.T) {
	o := yeniOrtam(t)
	o.yayinla("0.4.0", 100, "ikili 0.4.0")
	o.guncelleyici("0.3.0").Denetle(context.Background(), nil)
	o.cikisBekle()
	// Yeni surum uc kez baslar (her biri cokmus), dorduncusunde geri alinir.
	for i := 1; i <= VarsayilanEnCokBaslama; i++ {
		if r := o.guncelleyici("0.4.0").Baslangic(); r != BaslaOnayBekle {
			t.Fatalf("%d. baslama onay beklemeli: %v", i, r)
		}
		if k := o.kayit(); k.Bekleyen.Baslama != i || k.Bekleyen.Acilis != "acilis-1" {
			t.Fatalf("sayac: %#v", k.Bekleyen)
		}
	}
	if r := o.guncelleyici("0.4.0").Baslangic(); r != BaslaCik {
		t.Fatalf("dorduncu baslama geri almali: %v", r)
	}
	if o.fs.icerik(ikili) != "ikili 0.3.0" || o.fs.icerik(ikili+".bozuk") != "ikili 0.4.0" || o.fs.Var(ikili+".eski") {
		t.Fatalf("geri alma dosyalari: ikili=%q bozuk=%q", o.fs.icerik(ikili), o.fs.icerik(ikili+".bozuk"))
	}
	k := o.kayit()
	if k.Bekleyen != nil || k.KabulSira != 100 || k.SonOlay.Tur != OlayGeriAlindi || k.SonOlay.Neden != NedenCokme {
		t.Fatalf("cokmede sira yakilmali: %#v %#v", k, k.SonOlay)
	}
	// Eski surum baslar: normal; ayni bildirimi bir daha denemez.
	g := o.guncelleyici("0.3.0")
	if g.Baslangic() != BaslaNormal || o.fs.Var(ikili+".bozuk") {
		t.Fatal("eski surum normal baslamali ve .bozuk'u silmeli")
	}
	if s := g.Denetle(context.Background(), nil); s.Durum != protokol.GuncellemeGeriAlindi || o.merkez.indirme != 1 {
		t.Fatalf("geri alinan surum yeniden indirilmemeli: %#v (%d indirme)", s, o.merkez.indirme)
	}
	if g.Bilgi().Durum != protokol.GuncellemeGeriAlindi {
		t.Fatalf("bilgi: %#v", g.Bilgi())
	}
	// Daha yeni surum yine kurulur.
	o.yayinla("0.4.1", 101, "ikili 0.4.1")
	if s := g.Denetle(context.Background(), nil); s.Durum != protokol.GuncellemeUygulaniyor {
		t.Fatalf("yeni surum: %#v", s)
	}
}

// Acilisa dayaniklilik: yeniden baslatma (baska acilis) cokme sayilmaz;
// onaysiz calisma suresi diskte birikir.
func TestAcilisaDayanikli(t *testing.T) {
	o := yeniOrtam(t)
	o.yayinla("0.4.0", 100, "ikili 0.4.0")
	o.guncelleyici("0.3.0").Denetle(context.Background(), nil)
	o.cikisBekle()
	for i := 0; i < 3; i++ {
		o.guncelleyici("0.4.0").Baslangic()
	}
	o.acilis = "acilis-2" // makine yeniden basladi (ornegin gunler sonra)
	o.saat.ilerlet(72 * time.Hour)
	g := o.guncelleyici("0.4.0")
	if g.Baslangic() != BaslaOnayBekle || o.kayit().Bekleyen.Baslama != 1 {
		t.Fatalf("yeni acilista sayac sifirlanmali: %#v", o.kayit().Bekleyen)
	}
	// Bagli olmadan 10 dk calisir (her 30 sn diske yazilir), sonra surec kapanir.
	for i := 0; i < 600; i++ {
		if g.Tik(false) {
			t.Fatal("10 dk'da geri alinmamali")
		}
		o.saat.ilerlet(time.Second)
	}
	if ms := o.kayit().Bekleyen.CalismaMs; ms < 9*60*1000 {
		t.Fatalf("calisma suresi diske yazilmali: %d ms", ms)
	}
	// Saat sicramasi (uyku) calisma sayilmaz.
	o.saat.ilerlet(10 * time.Hour)
	g.Tik(false)
	if ms := o.kayit().Bekleyen.CalismaMs; ms > 11*60*1000 {
		t.Fatalf("uyku calisma sayilmamali: %d ms", ms)
	}
	// Yeniden baslayan surum kalan sureyle devam eder; 15 dk dolunca geri alir.
	g = o.guncelleyici("0.4.0")
	if g.Baslangic() != BaslaOnayBekle {
		t.Fatal("sure dolmadan geri almamali")
	}
	geri := false
	for i := 0; i < 10*60 && !geri; i++ {
		geri = g.Tik(false)
		o.saat.ilerlet(time.Second)
	}
	if !geri || o.fs.icerik(ikili) != "ikili 0.3.0" {
		t.Fatalf("15 dk onaysiz calisma geri almali: %v %q", geri, o.fs.icerik(ikili))
	}
	k := o.kayit()
	if k.SonOlay.Neden != NedenSaglikSure || k.KabulSira != 0 {
		t.Fatalf("ilk zaman asiminda sira yakilmamali (bir deneme daha): %#v", k)
	}
	// Ikinci deneme de zaman asimina ugrarsa sira yakilir.
	g = o.guncelleyici("0.3.0")
	g.Baslangic()
	if s := g.Denetle(context.Background(), nil); s.Durum != protokol.GuncellemeUygulaniyor {
		t.Fatalf("ikinci deneme: %#v", s)
	}
	o.cikisBekle()
	if k := o.kayit(); k.SonDeneme.Sayi != 2 {
		t.Fatalf("deneme sayisi: %#v", k.SonDeneme)
	}
	g = o.guncelleyici("0.4.0")
	g.Baslangic()
	for i := 0; i < 16*60; i++ {
		if g.Tik(false) {
			break
		}
		o.saat.ilerlet(time.Second)
	}
	if k := o.kayit(); k.KabulSira != 100 || k.Bekleyen != nil {
		t.Fatalf("ikinci basarisizlikta sira yakilmali: %#v", k)
	}
	g = o.guncelleyici("0.3.0")
	g.Baslangic()
	if s := g.Denetle(context.Background(), nil); s.Durum == protokol.GuncellemeUygulaniyor {
		t.Fatal("yakilan sira uygulanmamali")
	}
}

func TestBosBeklemeVeErteleme(t *testing.T) {
	o := yeniOrtam(t)
	o.yayinla("0.4.0", 100, "ikili 0.4.0")
	o.ajan.mesgul.Store(2)
	g := o.guncelleyici("0.3.0")
	var satirlar strings.Builder
	s := g.Denetle(context.Background(), func(m string) { satirlar.WriteString(m) })
	if s.Durum != protokol.GuncellemeErtelendi || !strings.Contains(satirlar.String(), "2 görev sürüyor") {
		t.Fatalf("ertelenmeli: %#v %q", s, satirlar.String())
	}
	if o.fs.icerik(ikili) != "ikili 0.3.0" || o.fs.Var(ikili+".yeni") || !o.ajan.kabul.Load() || o.kayit().Bekleyen != nil {
		t.Fatal("ertelemede hicbir sey degismemeli, gorev kabulu acik kalmali")
	}
	if g.Bilgi().Durum != protokol.GuncellemeErtelendi || o.ajan.bilgi.Load() == 0 {
		t.Fatalf("durum merkeze bildirilmeli: %#v", g.Bilgi())
	}
	o.cikisYok()
	// Gorevler beklenirken biterse uygulanir.
	o.ajan.mesgul.Store(3)
	o.ajan.azal = true
	if s := g.Denetle(context.Background(), nil); s.Durum != protokol.GuncellemeUygulaniyor {
		t.Fatalf("gorevler bitince uygulanmali: %#v", s)
	}
	o.cikisBekle()
}

func TestReddedilenler(t *testing.T) {
	t.Run("degistirilmis ikili", func(t *testing.T) {
		o := yeniOrtam(t)
		b := o.yayinla("0.4.0", 100, "ikili 0.4.0")
		o.merkez.dosyalar[b.Dosyalar["windows/amd64"].Ad] = []byte("ikili 0.4.X")
		g := o.guncelleyici("0.3.0")
		if s := g.Denetle(context.Background(), nil); s.Durum != protokol.GuncellemeReddedildi || !strings.Contains(s.Ileti, "SHA-256") {
			t.Fatalf("%#v", s)
		}
		if o.fs.icerik(ikili) != "ikili 0.3.0" || o.fs.Var(ikili+".yeni") || o.kayit().Bekleyen != nil {
			t.Fatal("reddedilen ikili diskte kalmamali")
		}
		if g.Bilgi().SonHata == "" {
			t.Fatal("son hata bildirilmeli")
		}
		o.cikisYok()
	})
	t.Run("eski sira", func(t *testing.T) {
		o := yeniOrtam(t)
		o.fs.d[filepath.Join(veri, DosyaAdi)] = []byte(`{"kabul_sira":200}`)
		o.yayinla("0.5.0", 150, "ikili 0.5.0")
		if s := o.guncelleyici("0.4.0").Denetle(context.Background(), nil); s.Durum != protokol.GuncellemeReddedildi || !strings.Contains(s.Ileti, "sırası") {
			t.Fatalf("%#v", s)
		}
		if o.merkez.indirme != 0 {
			t.Fatal("eski sirali bildirimin ikilisi indirilmemeli")
		}
	})
	t.Run("taban", func(t *testing.T) {
		o := yeniOrtam(t)
		b := o.yayinla("0.6.0", 300, "ikili 0.6.0")
		b.EnDusukSira = 300
		ham, _ := bildirim.Kodla(b)
		imza, _ := bildirim.Imzala(o.ozel, ham)
		o.merkez.ham, o.merkez.imza = ham, imza
		o.ajan.mesgul.Store(9) // ertelenir; ama taban yazilir
		g := o.guncelleyici("0.4.0")
		if s := g.Denetle(context.Background(), nil); s.Durum != protokol.GuncellemeErtelendi {
			t.Fatalf("%#v", s)
		}
		if o.kayit().TabanSira != 300 {
			t.Fatalf("taban yazilmali: %#v", o.kayit())
		}
		// Merkez artik daha eski (suresi dolmamis, imzali) bir bildirim sunsa da reddedilir.
		o.yayinla("0.5.0", 200, "ikili 0.5.0")
		if s := g.Denetle(context.Background(), nil); s.Durum != protokol.GuncellemeReddedildi || !strings.Contains(s.Ileti, "en düşük") {
			t.Fatalf("taban alti reddedilmeli: %#v", s)
		}
	})
	t.Run("yabanci imza", func(t *testing.T) {
		o := yeniOrtam(t)
		o.yayinla("0.4.0", 100, "ikili 0.4.0")
		_, yabanci, _ := bildirim.AnahtarUret()
		imza, _ := bildirim.Imzala(yabanci, o.merkez.ham)
		o.merkez.imza = imza
		if s := o.guncelleyici("0.3.0").Denetle(context.Background(), nil); s.Durum != protokol.GuncellemeReddedildi || o.merkez.indirme != 0 {
			t.Fatalf("%#v", s)
		}
	})
	t.Run("suresi dolmus", func(t *testing.T) {
		o := yeniOrtam(t)
		o.yayinla("0.4.0", 100, "ikili 0.4.0")
		o.saat.ilerlet(91 * 24 * time.Hour)
		if s := o.guncelleyici("0.3.0").Denetle(context.Background(), nil); s.Durum != protokol.GuncellemeReddedildi || !strings.Contains(s.Ileti, "süresi") {
			t.Fatalf("%#v", s)
		}
	})
	t.Run("eski surum", func(t *testing.T) {
		o := yeniOrtam(t)
		o.yayinla("0.2.0", 100, "ikili 0.2.0")
		if s := o.guncelleyici("0.3.0").Denetle(context.Background(), nil); s.Durum != protokol.GuncellemeReddedildi {
			t.Fatalf("%#v", s)
		}
	})
	t.Run("bildirim yok", func(t *testing.T) {
		o := yeniOrtam(t)
		if s := o.guncelleyici("0.3.0").Denetle(context.Background(), nil); s.Durum != protokol.GuncellemeHata || !strings.Contains(s.Ileti, "bildirimi yok") {
			t.Fatalf("%#v", s)
		}
	})
}

func TestKonsolVeKapaliKip(t *testing.T) {
	o := yeniOrtam(t)
	o.yayinla("0.4.0", 100, "ikili 0.4.0")
	k := o.guncelleyici("0.3.0", func(a *Ayar) { a.Kip = protokol.GuncellemeKipKonsol })
	if s := k.Denetle(context.Background(), nil); s.Durum != protokol.GuncellemeMevcut || !strings.Contains(s.Ileti, "konsol") {
		t.Fatalf("konsol: %#v", s)
	}
	if o.merkez.indirme != 0 || o.fs.Var(filepath.Join(veri, DosyaAdi)) {
		t.Fatal("konsol kipi indirmemeli ve durum dosyasi yazmamali")
	}
	if k.Baslangic() != BaslaNormal || k.Bilgi().Kip != protokol.GuncellemeKipKonsol {
		t.Fatal("konsol baslangici")
	}
	kp := o.guncelleyici("0.3.0", func(a *Ayar) { a.Kapali = true })
	if s := kp.Denetle(context.Background(), nil); s.Durum != protokol.GuncellemeMevcut || !strings.Contains(s.Ileti, "kapalı") || !kp.Bilgi().Kapali {
		t.Fatalf("kapali: %#v", s)
	}
	if o.merkez.indirme != 0 || o.fs.icerik(ikili) != "ikili 0.3.0" {
		t.Fatal("kapaliyken uygulanmamali")
	}
	o.cikisYok()
}

func TestTamamlanmamisVeYedeksizGeriAlma(t *testing.T) {
	o := yeniOrtam(t)
	// Takas yarida kaldi (bekleyen yazildi, ikili hala eski): eski surum isareti siler.
	o.fs.d[filepath.Join(veri, DosyaAdi)] = []byte(`{"kabul_sira":5,"bekleyen":{"eski_surum":"0.3.0","yeni_surum":"0.4.0","sira":100,"ikili":"x","yedek":"y"}}`)
	o.fs.d[ikili+".yeni"] = []byte("yarim")
	if o.guncelleyici("0.3.0").Baslangic() != BaslaNormal {
		t.Fatal("normal baslamali")
	}
	k := o.kayit()
	if k.Bekleyen != nil || k.SonOlay.Tur != OlayTamamlanmadi || k.KabulSira != 5 || o.fs.Var(ikili+".yeni") {
		t.Fatalf("%#v", k)
	}
	// Yedek yoksa geri alinamaz; yeni surum calismaya devam eder.
	o.fs.d[filepath.Join(veri, DosyaAdi)] = []byte(`{"bekleyen":{"eski_surum":"0.3.0","yeni_surum":"0.4.0","sira":100,"ikili":"` + strings.ReplaceAll(ikili, `\`, `\\`) + `","yedek":"yok","acilis":"acilis-1","baslama":3}}`)
	if r := o.guncelleyici("0.4.0").Baslangic(); r != BaslaNormal {
		t.Fatalf("yedeksiz: %v", r)
	}
	if k := o.kayit(); k.Bekleyen != nil || k.SonOlay.Tur != OlayGeriAlinamadi {
		t.Fatalf("%#v", k.SonOlay)
	}
}

func TestTakasHatasiGeriCevrilir(t *testing.T) {
	o := yeniOrtam(t)
	o.yayinla("0.4.0", 100, "ikili 0.4.0")
	o.fs.hatalar["ad "+ikili+".yeni"] = errors.New("erişim engellendi")
	g := o.guncelleyici("0.3.0")
	if s := g.Denetle(context.Background(), nil); s.Durum != protokol.GuncellemeHata {
		t.Fatalf("%#v", s)
	}
	if o.fs.icerik(ikili) != "ikili 0.3.0" || o.fs.Var(ikili+".eski") || o.kayit().Bekleyen != nil || !o.ajan.kabul.Load() {
		t.Fatalf("takas hatasi geri cevrilmeli: ikili=%q", o.fs.icerik(ikili))
	}
	o.cikisYok()
}

func TestYerelGuncelle(t *testing.T) {
	o := yeniOrtam(t)
	b := o.yayinla("0.4.0", 100, "ikili 0.4.0")
	o.fs.d[`C:\Temp\yeni.exe`] = []byte("ikili 0.4.0")
	o.fs.d[`C:\Temp\sahte.exe`] = []byte("baska ikili")
	ham, imza := append([]byte(nil), o.merkez.ham...), append([]byte(nil), o.merkez.imza...)
	g := o.guncelleyici("0.3.0")
	if _, err := g.YerelGuncelle(context.Background(), `C:\Temp\sahte.exe`, "0.4.0", ham, imza); !errors.Is(err, ErrDogrulanamadi) {
		t.Fatalf("tutmayan ikili reddedilmeli: %v", err)
	}
	if o.fs.Var(ikili+".yeni") || o.fs.icerik(ikili) != "ikili 0.3.0" {
		t.Fatal("reddedilen ikili diskte kalmamali")
	}
	if _, err := g.YerelGuncelle(context.Background(), `C:\Temp\yeni.exe`, "0.4.0", ham, []byte(`{"yontem":"ed25519","anahtar":"x","imza":"`+strings.Repeat("A", 86)+`=="}`)); !errors.Is(err, ErrDogrulanamadi) {
		t.Fatalf("imzasi tutmayan bildirim reddedilmeli: %v", err)
	}
	// Yayin surumu imzasiz ikiliyi kabul etmez (bildirim verilmedi, merkezde de yok).
	o.merkez.ham = nil
	if _, err := g.YerelGuncelle(context.Background(), `C:\Temp\yeni.exe`, "0.4.0", nil, nil); !errors.Is(err, ErrDogrulanamadi) {
		t.Fatalf("imzasiz reddedilmeli: %v", err)
	}
	s, err := g.YerelGuncelle(context.Background(), `C:\Temp\yeni.exe`, "0.4.0", ham, imza)
	if err != nil || s.Durum != protokol.GuncellemeUygulaniyor || s.Sira != b.Sira {
		t.Fatalf("dogru ikili uygulanmali: %#v %v", s, err)
	}
	o.cikisBekle()
	k := o.kayit()
	if o.fs.icerik(ikili) != "ikili 0.4.0" || k.Bekleyen == nil || k.Bekleyen.Kaynak != KaynakKurulum {
		t.Fatalf("yerinde guncelleme: %#v", k.Bekleyen)
	}
}

func TestYerelGuncelleGelistirmeImzasiz(t *testing.T) {
	o := yeniOrtam(t)
	o.fs.d[`C:\Temp\yeni.exe`] = []byte("ikili gelistirme b")
	// Yayin surumu kabul etmez; gelistirme surumu kabul eder.
	if _, err := o.guncelleyici("0.3.0").YerelGuncelle(context.Background(), `C:\Temp\yeni.exe`, "0.0.0-b", nil, nil); !errors.Is(err, ErrDogrulanamadi) {
		t.Fatalf("yayin surumu imzasizi reddetmeli: %v", err)
	}
	g := o.guncelleyici("0.0.0-a")
	if _, err := g.YerelGuncelle(context.Background(), `C:\Temp\yeni.exe`, "0.0.0-a", nil, nil); !errors.Is(err, ErrAyniSurum) {
		t.Fatalf("ayni surum: %v", err)
	}
	s, err := g.YerelGuncelle(context.Background(), `C:\Temp\yeni.exe`, "0.0.0-b", nil, nil)
	if err != nil || s.Durum != protokol.GuncellemeUygulaniyor {
		t.Fatalf("gelistirme surumu imzasizi kabul etmeli: %#v %v", s, err)
	}
	o.cikisBekle()
	if k := o.kayit(); k.Bekleyen.YeniSurum != "0.0.0-b" || k.Bekleyen.Sira != 0 || k.SonDeneme != nil {
		t.Fatalf("%#v", k)
	}
	if !strings.Contains(o.gunluk.String(), "imzasız") {
		t.Fatal("imzasiz kabul gunlukte yazmali")
	}
}

func TestYerelGuncelleMesgul(t *testing.T) {
	o := yeniOrtam(t)
	o.yayinla("0.4.0", 100, "ikili 0.4.0")
	o.fs.d[`C:\Temp\yeni.exe`] = []byte("ikili 0.4.0")
	o.ajan.mesgul.Store(1)
	g := o.guncelleyici("0.3.0", func(a *Ayar) { a.YerelBosBekleme = 50 * time.Millisecond })
	if _, err := g.YerelGuncelle(context.Background(), `C:\Temp\yeni.exe`, "0.4.0", nil, nil); !errors.Is(err, ErrMesgul) {
		t.Fatalf("mesgul: %v", err)
	}
	if o.fs.icerik(ikili) != "ikili 0.3.0" {
		t.Fatal("mesgulken degismemeli")
	}
}

// Gorev arguman ipuclari kullanilmaz; sonuc gorev sonucu olarak doner.
func TestGuncelleGorevi(t *testing.T) {
	o := yeniOrtam(t)
	o.yayinla("0.3.0", 100, "ikili 0.3.0")
	g := o.guncelleyici("0.3.0")
	var cikti strings.Builder
	kod, hata, sonuc := g.GorevYurut(context.Background(), []byte(`{"simdi":true,"url":"http://kotu/x","sha256":"00"}`), func(akis, veri string) { cikti.WriteString(akis + ":" + veri) })
	s, _ := sonuc.(protokol.GuncelleSonuc)
	if kod != 0 || hata != "" || s.Durum != protokol.GuncellemeGuncel || !strings.Contains(cikti.String(), "kullanılmaz") {
		t.Fatalf("%d %q %#v %q", kod, hata, s, cikti.String())
	}
	if o.kayit().KabulSira != 100 {
		t.Fatal("guncel bulunan sira kabul edilmeli")
	}
}

// Gercek dosya sisteminde kayit gidis donusu ve korumali yazim.
func TestKayitGercekDosya(t *testing.T) {
	d := t.TempDir()
	if err := KurulumBekleyeniYaz(d, "0.3.0", "0.4.0", "/x", "/x.eski", 7, time.Now()); err != nil {
		t.Fatal(err)
	}
	if err := KurulumKabulYaz(d, 9, 3); err != nil {
		t.Fatal(err)
	}
	k, err := KayitOku(GercekFS(), d)
	if err != nil || k.Bekleyen == nil || k.Bekleyen.Kaynak != KaynakKurulum || k.KabulSira != 9 || k.TabanSira != 3 {
		t.Fatalf("%#v %v", k, err)
	}
	if _, err := os.Stat(filepath.Join(d, DosyaAdi)); err != nil {
		t.Fatal(err)
	}
	os.WriteFile(filepath.Join(d, DosyaAdi), []byte("bozuk"), 0o600)
	if _, err := KayitOku(GercekFS(), d); err == nil {
		t.Fatal("bozuk kayit hata vermeli")
	}
}

// geciciAyar, sahte geçici hatayı tanıyan ve uyumayan bir güncelleyici kurar.
func geciciAyar(a *Ayar) {
	a.GeciciHata = func(err error) bool { return errors.Is(err, errSahteGecici) }
	a.Bekle = func(time.Duration) {}
}

// TestYenidenDenemeGeciciKilit, kilitli dosyada yeniden denemeyi sınar:
// N geçici hatadan sonra başarır; cap aşılınca güncelleme iptal edilir;
// mantık (geçici olmayan) hata yeniden denenmez; deneme işareti takastan
// önce kalıcıdır.
func TestYenidenDenemeGeciciKilit(t *testing.T) {
	t.Run("N denemeden sonra başarır", func(t *testing.T) {
		o := yeniOrtam(t)
		o.yayinla("0.4.0", 100, "ikili 0.4.0")
		var bekleme int
		g := o.guncelleyici("0.3.0", geciciAyar, func(a *Ayar) { a.Bekle = func(time.Duration) { bekleme++ } })
		// Hem takastaki yeniden adlandırma hem durum yazımı birkaç kez geçici hata verip sonra başarır.
		o.fs.gecici["ad "+ikili] = 2
		o.fs.gecici["yaz "+filepath.Join(veri, DosyaAdi)] = 3
		s := g.Denetle(context.Background(), nil)
		if s.Durum != protokol.GuncellemeUygulaniyor {
			t.Fatalf("takas sonunda uygulanmalı: %#v\n%s", s, o.gunluk)
		}
		o.cikisBekle()
		if o.fs.icerik(ikili) != "ikili 0.4.0" || o.fs.icerik(ikili+".eski") != "ikili 0.3.0" {
			t.Fatalf("takas geçici hatalardan sonra tamamlanmalı: ikili=%q", o.fs.icerik(ikili))
		}
		if bekleme == 0 {
			t.Fatal("yeniden deneme beklemesi olmalı")
		}
		// Deneme işareti (son_deneme) takastan önce kalıcı yazılmış olmalı.
		if k := o.kayit(); k.SonDeneme == nil || k.SonDeneme.Sayi != 1 || k.Bekleyen == nil {
			t.Fatalf("deneme işareti takastan önce yazılmalı: %#v", k)
		}
	})
	t.Run("cap aşılınca güncelleme iptal", func(t *testing.T) {
		o := yeniOrtam(t)
		o.yayinla("0.4.0", 100, "ikili 0.4.0")
		g := o.guncelleyici("0.3.0", geciciAyar)
		// Durum dosyası cap'ten çok geçici hata verir → uygula abort (takas yok).
		o.fs.gecici["yaz "+filepath.Join(veri, DosyaAdi)] = 100
		s := g.Denetle(context.Background(), nil)
		if s.Durum != protokol.GuncellemeHata {
			t.Fatalf("yazılamayan durum güncellemeyi iptal etmeli: %#v", s)
		}
		if o.fs.icerik(ikili) != "ikili 0.3.0" || o.fs.Var(ikili+".eski") || !o.ajan.kabul.Load() {
			t.Fatalf("iptalde takas yapılmamalı, görev kabulü açık kalmalı: ikili=%q", o.fs.icerik(ikili))
		}
		o.cikisYok()
	})
	t.Run("mantık hatası yeniden denenmez", func(t *testing.T) {
		o := yeniOrtam(t)
		o.yayinla("0.4.0", 100, "ikili 0.4.0")
		var bekleme int
		g := o.guncelleyici("0.3.0", geciciAyar, func(a *Ayar) { a.Bekle = func(time.Duration) { bekleme++ } })
		// GeciciHata yalnız errSahteGecici'yi tanır; bu düz hata geçici değil → denenmez.
		o.fs.hatalar["yaz "+filepath.Join(veri, DosyaAdi)] = errors.New("mantık")
		s := g.Denetle(context.Background(), nil)
		if s.Durum != protokol.GuncellemeHata || bekleme != 0 {
			t.Fatalf("mantık hatası denenmemeli: %#v bekleme=%d", s, bekleme)
		}
	})
}

// TestGeriAlmaYakmaKalici, çökme döngüsünde "bu sürümü bir daha deneme"
// (yakma) işaretinin takastan ÖNCE kalıcı olduğunu sınar: işaret yazılamazsa
// geri alma iptal edilir (takas yok, sıra yakılmaz) ve çöken sürüm ikinci kez
// uygulanmaz; kilit kalkınca bir sonraki açılış geri alır ve sırayı yakar.
func TestGeriAlmaYakmaKalici(t *testing.T) {
	o := yeniOrtam(t)
	o.yayinla("0.4.0", 100, "ikili 0.4.0")
	o.guncelleyici("0.3.0", geciciAyar).Denetle(context.Background(), nil)
	o.cikisBekle()
	for i := 0; i < VarsayilanEnCokBaslama; i++ {
		o.guncelleyici("0.4.0", geciciAyar).Baslangic()
	}
	// Dördüncü başlama geri alır; ama yakma yazımı kalıcı olarak başaramaz →
	// geri alma iptal: takas yok, sıra yakılmaz (çöken sürüm yeniden indirilmemeli).
	o.fs.gecici["yaz "+filepath.Join(veri, DosyaAdi)] = 100
	o.merkez.indirme = 0
	if r := o.guncelleyici("0.4.0", geciciAyar).Baslangic(); r != BaslaNormal {
		t.Fatalf("yakma yazılamayınca geri alma iptal (BaslaNormal) olmalı: %v", r)
	}
	if o.fs.icerik(ikili) != "ikili 0.4.0" || o.kayit().KabulSira == 100 {
		t.Fatalf("iptalde takas yapılmamalı, sıra yakılmamalı: ikili=%q kabul=%d", o.fs.icerik(ikili), o.kayit().KabulSira)
	}
	// Kilit kalkınca bir sonraki açılış geri alır ve sırayı yakar.
	o.fs.gecici["yaz "+filepath.Join(veri, DosyaAdi)] = 0
	if r := o.guncelleyici("0.4.0", geciciAyar).Baslangic(); r != BaslaCik {
		t.Fatalf("kilit kalkınca geri almalı: %v", r)
	}
	if o.fs.icerik(ikili) != "ikili 0.3.0" || o.kayit().KabulSira != 100 {
		t.Fatalf("geri alma: ikili=%q kabul=%d", o.fs.icerik(ikili), o.kayit().KabulSira)
	}
	// Yakılan sıra eski sürümde yeniden uygulanmaz (çift uygulama önlendi).
	g := o.guncelleyici("0.3.0", geciciAyar)
	if g.Baslangic() != BaslaNormal {
		t.Fatal("eski sürüm normal başlamalı")
	}
	if s := g.Denetle(context.Background(), nil); s.Durum == protokol.GuncellemeUygulaniyor {
		t.Fatalf("yakılan sıra ikinci kez uygulanmamalı: %#v", s)
	}
}

func TestAyniAcilis(t *testing.T) {
	if !ayniAcilis("1000", "1100") || ayniAcilis("1000", "1200") || !ayniAcilis("ABC-1", "abc-1") || ayniAcilis("", "") || ayniAcilis("a", "b") {
		t.Fatal("ayniAcilis")
	}
	if acilisKimligi() == "" && os.Getenv("CI") == "" {
		t.Log("bu sistemde acilis kimligi okunamadi")
	}
}

// --- gecici ag hatalari (DNS anlik yanit vermedi) ---

// bozukAktarim, ilk kalan istegi verilen hatayla dusurur, sonrakileri gercek
// aktarima birakir; toplam istek sayisini tutar.
type bozukAktarim struct {
	mu    sync.Mutex
	kalan int
	hata  error
	sayi  int
}

func (b *bozukAktarim) RoundTrip(r *http.Request) (*http.Response, error) {
	b.mu.Lock()
	b.sayi++
	if b.kalan > 0 {
		b.kalan--
		b.mu.Unlock()
		return nil, b.hata
	}
	b.mu.Unlock()
	return http.DefaultTransport.RoundTrip(r)
}

func (b *bozukAktarim) istekSayisi() int {
	b.mu.Lock()
	defer b.mu.Unlock()
	return b.sayi
}

// dnsHatasi, sahada gorulen hatanin bicimidir: yolu olmayan IPv6 DNS sunucusu.
func dnsHatasi() error {
	return &net.OpError{Op: "dial", Net: "tcp", Err: &net.DNSError{
		Err: "dial udp [2001:db8::1]:53: connect: network is unreachable", Name: "maestro.ornek.com", Server: "[2001:db8::1]:53"}}
}

func (o *ortam) bozukGuncelleyici(b *bozukAktarim) *Guncelleyici {
	return o.guncelleyici("0.3.0", func(a *Ayar) {
		a.HTTP = &http.Client{Transport: b}
		a.AgYenidenBekleme = time.Millisecond
	})
}

func TestAgHatasindaYenidenDener(t *testing.T) {
	o := yeniOrtam(t)
	o.yayinla("0.4.0", 100, "ikili 0.4.0")
	b := &bozukAktarim{kalan: 2, hata: dnsHatasi()}
	g := o.bozukGuncelleyici(b)
	s := g.Denetle(context.Background(), nil)
	if s.Durum != protokol.GuncellemeUygulaniyor || s.HedefSurum != "0.4.0" {
		t.Fatalf("iki gecici DNS hatasindan sonra guncellemeli: %#v\n%s", s, o.gunluk)
	}
	o.cikisBekle()
	// 2 dusen + bildirim + imza + indirme
	if n := b.istekSayisi(); n != 5 {
		t.Fatalf("istek sayisi %d, beklenen 5", n)
	}
	if !strings.Contains(o.gunluk.String(), "ağ hatası (deneme 2/3)") {
		t.Fatalf("yeniden deneme gunluge yazilmali:\n%s", o.gunluk)
	}
}

func TestAgHatasiIndirmedeDeDenenir(t *testing.T) {
	o := yeniOrtam(t)
	o.yayinla("0.4.0", 100, "ikili 0.4.0")
	b := &bozukAktarim{hata: dnsHatasi()}
	g := o.guncelleyici("0.3.0", func(a *Ayar) {
		a.HTTP = &http.Client{Transport: aktarimFn(func(r *http.Request) (*http.Response, error) {
			if strings.HasPrefix(r.URL.Path, "/indir/") {
				b.mu.Lock()
				ilk := b.sayi == 0
				b.sayi++
				b.mu.Unlock()
				if ilk {
					return nil, &net.OpError{Op: "dial", Net: "tcp", Err: errors.New("connect: network is unreachable")}
				}
			}
			return http.DefaultTransport.RoundTrip(r)
		})}
		a.AgYenidenBekleme = time.Millisecond
	})
	if s := g.Denetle(context.Background(), nil); s.Durum != protokol.GuncellemeUygulaniyor {
		t.Fatalf("indirme bir kez dusunce yeniden denemeli: %#v\n%s", s, o.gunluk)
	}
	o.cikisBekle()
	if b.istekSayisi() != 2 || o.merkez.indirme != 1 {
		t.Fatalf("indirme denemesi %d, merkez indirme %d", b.istekSayisi(), o.merkez.indirme)
	}
}

type aktarimFn func(*http.Request) (*http.Response, error)

func (f aktarimFn) RoundTrip(r *http.Request) (*http.Response, error) { return f(r) }

func TestAgHatasiTukeninceHata(t *testing.T) {
	o := yeniOrtam(t)
	o.yayinla("0.4.0", 100, "ikili 0.4.0")
	b := &bozukAktarim{kalan: 100, hata: dnsHatasi()}
	g := o.bozukGuncelleyici(b)
	s := g.Denetle(context.Background(), nil)
	if s.Durum != protokol.GuncellemeHata || !strings.Contains(s.Ileti, "network is unreachable") {
		t.Fatalf("hata beklenirdi: %#v", s)
	}
	if n := b.istekSayisi(); n != agDenemeSayisi {
		t.Fatalf("istek sayisi %d, beklenen %d", n, agDenemeSayisi)
	}
	if g.Bilgi().SonHata == "" {
		t.Fatal("son hata bilgiye yazilmali")
	}
	o.cikisYok()
}

func TestAgDisiHatalarDenenmez(t *testing.T) {
	o := yeniOrtam(t)
	// Merkezde bildirim yok: 503 doner; HTTP durum kodu yeniden denenmez.
	b := &bozukAktarim{}
	g := o.bozukGuncelleyici(b)
	if s := g.Denetle(context.Background(), nil); s.Durum != protokol.GuncellemeHata {
		t.Fatalf("hata beklenirdi: %#v", s)
	}
	if n := b.istekSayisi(); n != 1 {
		t.Fatalf("503 denenmemeli: %d istek", n)
	}
	// Ust baglamin iptali de denenmez.
	b2 := &bozukAktarim{kalan: 100, hata: context.Canceled}
	g2 := o.bozukGuncelleyici(b2)
	_ = g2.Denetle(context.Background(), nil)
	if n := b2.istekSayisi(); n != 1 {
		t.Fatalf("iptal denenmemeli: %d istek", n)
	}
}

func TestAgHatasi(t *testing.T) {
	zamanAsimi := &url.Error{Op: "Get", URL: "x", Err: context.DeadlineExceeded}
	for _, d := range []struct {
		err  error
		olur bool
	}{
		{nil, false},
		{dnsHatasi(), true},
		{&url.Error{Op: "Get", URL: "x", Err: dnsHatasi()}, true},
		{&net.DNSError{Err: "i/o timeout", IsTimeout: true}, true},
		{zamanAsimi, true},
		{&url.Error{Op: "Get", URL: "x", Err: context.Canceled}, false},
		{errors.New("HTTP 503"), false},
	} {
		if agHatasi(d.err) != d.olur {
			t.Errorf("agHatasi(%v) = %v, beklenen %v", d.err, !d.olur, d.olur)
		}
	}
}

func TestSonrakiAralik(t *testing.T) {
	o := yeniOrtam(t)
	g := o.guncelleyici("0.3.0")
	if d := g.sonrakiAralik(protokol.GuncellemeHata); d != VarsayilanHataAraligi {
		t.Fatalf("hatadan sonra %s, beklenen %s", d, VarsayilanHataAraligi)
	}
	for _, durum := range []string{protokol.GuncellemeGuncel, protokol.GuncellemeReddedildi, protokol.GuncellemeErtelendi, protokol.GuncellemeMevcut} {
		if d := g.sonrakiAralik(durum); d != VarsayilanKontrolAraligi {
			t.Fatalf("%s sonrasi %s, beklenen %s", durum, d, VarsayilanKontrolAraligi)
		}
	}
	// Hata araligi kontrol araligindan uzunsa kontrol araligi gecerli.
	g2 := o.guncelleyici("0.3.0", func(a *Ayar) { a.KontrolAraligi, a.HataAraligi = 5*time.Minute, time.Hour })
	if d := g2.sonrakiAralik(protokol.GuncellemeHata); d != 5*time.Minute {
		t.Fatalf("kisa kontrol araligi korunmali: %s", d)
	}
}

// Durum dosyasi servis kurulmadan once birakilmis olabilir: geri alma ve onay
// kayittaki yollara degil, yalniz kendi ikilisine ve yedegine dokunur.
func TestKayittakiYollarKullanilmaz(t *testing.T) {
	const yabanci = `C:\Windows\System32\baska.exe`
	kur := func(t *testing.T, baslama int) *ortam {
		o := yeniOrtam(t)
		o.fs.d[ikili] = []byte("ikili 0.4.0")
		o.fs.d[ikili+".eski"] = []byte("ikili 0.3.0")
		o.fs.d[yabanci] = []byte("sistem")
		o.fs.d[yabanci+".bozuk"] = []byte("sistem bozuk")
		o.fs.d[`C:\Temp\kotu.exe`] = []byte("kotu")
		if err := KayitYaz(o.fs, veri, &Kayit{Bekleyen: &Bekleyen{
			EskiSurum: "0.3.0", YeniSurum: "0.4.0", Sira: 100, Ikili: yabanci, Yedek: `C:\Temp\kotu.exe`,
			Baslama: baslama, Acilis: o.acilis, Zaman: o.saat.Simdi()}}); err != nil {
			t.Fatal(err)
		}
		return o
	}
	dokunulmadi := func(t *testing.T, o *ortam) {
		t.Helper()
		if o.fs.icerik(yabanci) != "sistem" || o.fs.icerik(yabanci+".bozuk") != "sistem bozuk" || o.fs.icerik(`C:\Temp\kotu.exe`) != "kotu" {
			t.Fatalf("kayittaki yollara dokunuldu: %q %q", o.fs.icerik(yabanci), o.fs.icerik(`C:\Temp\kotu.exe`))
		}
	}
	t.Run("geri alma", func(t *testing.T) {
		o := kur(t, VarsayilanEnCokBaslama)
		if r := o.guncelleyici("0.4.0").Baslangic(); r != BaslaCik {
			t.Fatalf("geri alinmali: %v\n%s", r, o.gunluk)
		}
		dokunulmadi(t, o)
		if o.fs.icerik(ikili) != "ikili 0.3.0" {
			t.Fatalf("kendi yedegi geri konmali: %q", o.fs.icerik(ikili))
		}
	})
	t.Run("onay", func(t *testing.T) {
		o := kur(t, 0)
		g := o.guncelleyici("0.4.0")
		if r := g.Baslangic(); r != BaslaOnayBekle {
			t.Fatalf("onay beklemeli: %v", r)
		}
		o.saglikliCalis(g, 61*time.Second)
		if o.kayit().Bekleyen != nil {
			t.Fatal("onaylanmali")
		}
		dokunulmadi(t, o)
	})
}

// /indir imzali depolama adresine yonlendirir; ag hatasi o adresi (imzasiyla)
// gunluge ve merkeze giden sonuca yazmamali.
func TestAgHatasiImzaliAdresiYazmaz(t *testing.T) {
	const imzali = "https://depo.ornek.com/ikili?X-Amz-Signature=gizliimza"
	o := yeniOrtam(t)
	o.yayinla("0.4.0", 100, "ikili 0.4.0")
	g := o.guncelleyici("0.3.0", func(a *Ayar) {
		a.HTTP = &http.Client{Transport: aktarimFn(func(r *http.Request) (*http.Response, error) {
			if r.URL.Host == "depo.ornek.com" {
				return nil, &net.OpError{Op: "dial", Net: "tcp", Err: errors.New("connect: network is unreachable")}
			}
			if strings.HasPrefix(r.URL.Path, "/indir/") {
				return &http.Response{StatusCode: 302, Status: "302 Found", Header: http.Header{"Location": {imzali}}, Body: http.NoBody, Request: r}, nil
			}
			return http.DefaultTransport.RoundTrip(r)
		})}
		a.AgYenidenBekleme = time.Millisecond
	})
	s := g.Denetle(context.Background(), nil)
	if s.Durum != protokol.GuncellemeHata || !strings.Contains(s.Ileti, "network is unreachable") {
		t.Fatalf("hata nedeni gorunmeli: %#v", s)
	}
	for ad, metin := range map[string]string{"sonuc": s.Ileti, "bilgi": g.Bilgi().SonHata, "gunluk": o.gunluk.String()} {
		if strings.Contains(metin, "gizliimza") || strings.Contains(metin, "X-Amz") {
			t.Errorf("%s imzali adresi iceriyor: %s", ad, metin)
		}
	}
}

// uzakMerkez, istekleri sinama sunucusuna goturen uzak merkez adresidir.
func (o *ortam) uzakMerkez() func(*Ayar) {
	o.ajan.merkez = "https://maestro.ornek.com/pwa/ajan"
	hedef, _ := url.Parse(o.sunucu.URL)
	return func(a *Ayar) {
		a.HTTP = &http.Client{Transport: aktarimFn(func(r *http.Request) (*http.Response, error) {
			k := r.Clone(r.Context())
			k.URL.Scheme, k.URL.Host, k.Host = hedef.Scheme, hedef.Host, ""
			k.URL.Path = strings.TrimPrefix(k.URL.Path, "/pwa/ajan")
			return http.DefaultTransport.RoundTrip(k)
		})}
	}
}

// Gelistirme anahtarinin ozel yarisi depodadir: yalniz geri dongudeki merkezle
// kullanilir, gelistirme surumu uzak merkezden kendini guncellemez.
func TestGelistirmeAnahtariYalnizGeriDongude(t *testing.T) {
	for _, d := range []struct {
		ad, surum, anahtar string
		uzak               bool
		durum              string
	}{
		{"gelistirme, geri dongu", "0.0.0-a", surum.AnahtarGelistirme, false, protokol.GuncellemeUygulaniyor},
		{"gelistirme, uzak", "0.0.0-a", surum.AnahtarGelistirme, true, protokol.GuncellemeKapali},
		{"gelistirme, uzak, yayin anahtari", "0.0.0-a", surum.AnahtarBirincil, true, protokol.GuncellemeKapali},
		{"yayin, uzak, gelistirme anahtari", "0.3.0", surum.AnahtarGelistirme, true, protokol.GuncellemeReddedildi},
		{"yayin, uzak", "0.3.0", surum.AnahtarBirincil, true, protokol.GuncellemeUygulaniyor},
	} {
		t.Run(d.ad, func(t *testing.T) {
			o := yeniOrtam(t)
			o.anahtar.Ad = d.anahtar
			o.yayinla("0.4.0", 100, "ikili 0.4.0")
			var ek []func(*Ayar)
			if d.uzak {
				ek = append(ek, o.uzakMerkez())
			}
			s := o.guncelleyici(d.surum, ek...).Denetle(context.Background(), nil)
			if s.Durum != d.durum {
				t.Fatalf("durum %s (%s); beklenen %s", s.Durum, s.Ileti, d.durum)
			}
			if d.durum == protokol.GuncellemeKapali && !strings.Contains(o.gunluk.String(), "geliştirme sürümü (0.0.0-a) kendini güncellemez") {
				t.Fatalf("neden gunluge yazilmali:\n%s", o.gunluk)
			}
			if d.durum != protokol.GuncellemeUygulaniyor {
				o.cikisYok()
			}
		})
	}

	// Yerel yukseltme (yukseltilmis kur): uzak merkezli gelistirme ajaninda
	// gelistirme imzasi "dogrulandi" sayilmaz (imzasiz gibi uyariyla gecer),
	// yayin imzasi sayilir.
	for _, d := range []struct {
		anahtar  string
		dogrular bool
	}{{surum.AnahtarGelistirme, false}, {surum.AnahtarBirincil, true}} {
		o := yeniOrtam(t)
		o.anahtar.Ad = d.anahtar
		o.yayinla("0.4.0", 100, "ikili 0.4.0")
		o.fs.d[`C:\Temp\yeni.exe`] = []byte("ikili 0.4.0")
		if _, err := o.guncelleyici("0.0.0-a", o.uzakMerkez()).YerelGuncelle(context.Background(), `C:\Temp\yeni.exe`, "0.4.0", o.merkez.ham, o.merkez.imza); err != nil {
			t.Fatal(err)
		}
		if strings.Contains(o.gunluk.String(), "imzalı bildirimle doğrulandı") != d.dogrular {
			t.Errorf("yerel yukseltme, %s anahtari:\n%s", d.anahtar, o.gunluk)
		}
	}
}
