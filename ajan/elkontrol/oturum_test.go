package elkontrol

import (
	"encoding/json"
	"fmt"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/ubden/maestro/ajan/el"
	"github.com/ubden/maestro/ajan/fare"
	"github.com/ubden/maestro/ajan/masa"
)

// Bu dosya cekirdegi pencere, kamera ve gercek fare OLMADAN sinar: sahte
// pencere (sayfanin iletileri dogrudan ileti'ye verilir), kaydeden fare
// surucusu (SendInput yok) ve sahte dinleyici.

// kayitSurucu, verilen her girdiyi kaydeden fare surucusudur.
type kayitSurucu struct {
	mu      sync.Mutex
	konum   fare.Nokta
	olaylar []string // "tasi x,y", "bas sol", "birak sol", "tekerlek dy"
}

func (s *kayitSurucu) Konum() (fare.Nokta, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	return s.konum, nil
}
func (s *kayitSurucu) SanalEkran() (fare.Dikdortgen, error) {
	return fare.Dikdortgen{Sol: 0, Ust: 0, Genislik: 1920, Yukseklik: 1080}, nil
}
func (s *kayitSurucu) Tasi(n fare.Nokta, _ fare.Dikdortgen) error {
	s.mu.Lock()
	defer s.mu.Unlock()
	s.konum = n
	s.olaylar = append(s.olaylar, fmt.Sprintf("tasi %d,%d", n.X, n.Y))
	return nil
}
func (s *kayitSurucu) Dugme(d fare.Dugme, bas bool) error {
	s.mu.Lock()
	defer s.mu.Unlock()
	s.olaylar = append(s.olaylar, map[bool]string{true: "bas ", false: "birak "}[bas]+d.String())
	return nil
}
func (s *kayitSurucu) Tekerlek(dy, _ int) error {
	s.mu.Lock()
	defer s.mu.Unlock()
	s.olaylar = append(s.olaylar, fmt.Sprintf("tekerlek %d", dy))
	return nil
}

// dugmeler, yalniz dugme olaylaridir.
func (s *kayitSurucu) dugmeler() []string {
	s.mu.Lock()
	defer s.mu.Unlock()
	var l []string
	for _, o := range s.olaylar {
		if !strings.HasPrefix(o, "tasi") {
			l = append(l, o)
		}
	}
	return l
}

func (s *kayitSurucu) hareketSayisi() int {
	s.mu.Lock()
	defer s.mu.Unlock()
	n := 0
	for _, o := range s.olaylar {
		if strings.HasPrefix(o, "tasi") {
			n++
		}
	}
	return n
}

// sahtePencere, sayfaya yollananlari kaydeder; "kapaniyor"u sayfa gibi
// yanitlar.
type sahtePencere struct {
	mu       sync.Mutex
	giden    []string // tur
	veri     map[string][]json.RawMessage
	konumlar []masa.Konum
	gecirgen []bool
	bolgeler int
	bitti    chan struct{}
	kapandi  bool
	hata     error
	o        *Oturum
}

func yeniSahtePencere() *sahtePencere {
	return &sahtePencere{veri: map[string][]json.RawMessage{}, bitti: make(chan struct{})}
}

func (p *sahtePencere) Gonder(t string, veri any) error {
	p.mu.Lock()
	defer p.mu.Unlock()
	if p.kapandi {
		return masa.ErrKapali
	}
	ham, _ := json.Marshal(veri)
	p.giden = append(p.giden, t)
	p.veri[t] = append(p.veri[t], ham)
	if t == "kapaniyor" && p.o != nil {
		go p.o.ileti(masa.Ileti{T: "kapanmaya_hazir", Veri: json.RawMessage(`{"pozlama":"dokunulmadı"}`)})
	}
	return nil
}
func (p *sahtePencere) Bitti() <-chan struct{} { return p.bitti }
func (p *sahtePencere) Hata() error            { return p.hata }
func (p *sahtePencere) Kapat() error {
	p.mu.Lock()
	defer p.mu.Unlock()
	if !p.kapandi {
		p.kapandi = true
		close(p.bitti)
	}
	return nil
}
func (p *sahtePencere) Konumla(k masa.Konum) error {
	p.mu.Lock()
	defer p.mu.Unlock()
	p.konumlar = append(p.konumlar, k)
	return nil
}
func (p *sahtePencere) TiklamaGecirgen(acik bool) error {
	p.mu.Lock()
	defer p.mu.Unlock()
	p.gecirgen = append(p.gecirgen, acik)
	return nil
}
func (p *sahtePencere) TiklanabilirBolgeler(float64, []masa.Bolge) error {
	p.mu.Lock()
	defer p.mu.Unlock()
	p.bolgeler++
	return nil
}

// oldur, tarayici surecinin olmesi gibi pencereyi kendiliginden kapatir.
func (p *sahtePencere) oldur(err error) {
	p.mu.Lock()
	defer p.mu.Unlock()
	p.hata = err
	if !p.kapandi {
		p.kapandi = true
		close(p.bitti)
	}
}

func (p *sahtePencere) sayi(t string) int {
	p.mu.Lock()
	defer p.mu.Unlock()
	return len(p.veri[t])
}

func (p *sahtePencere) son(t string, v any) bool {
	p.mu.Lock()
	defer p.mu.Unlock()
	l := p.veri[t]
	if len(l) == 0 {
		return false
	}
	return json.Unmarshal(l[len(l)-1], v) == nil
}

type sahteDinleyici struct {
	mu           sync.Mutex
	bizim, dis   uint64
	durduruldu   bool
	bizimDonmus  bool // saglik sinamasi: kanca bizim girdileri gormuyor
	sayacKaynagi *fare.Fare
}

func (d *sahteDinleyici) Sayac() (uint64, uint64) {
	d.mu.Lock()
	defer d.mu.Unlock()
	if !d.bizimDonmus && d.sayacKaynagi != nil {
		d.bizim = d.sayacKaynagi.Durum().Sayac.Girdi()
	}
	return d.bizim, d.dis
}
func (d *sahteDinleyici) Durdur() {
	d.mu.Lock()
	defer d.mu.Unlock()
	d.durduruldu = true
}

type gunlukTampon struct {
	mu sync.Mutex
	l  []string
}

func (g *gunlukTampon) yaz(b string, a ...any) {
	g.mu.Lock()
	defer g.mu.Unlock()
	g.l = append(g.l, fmt.Sprintf(b, a...))
}

func (g *gunlukTampon) var_(parca string) bool {
	g.mu.Lock()
	defer g.mu.Unlock()
	for _, s := range g.l {
		if strings.Contains(s, parca) {
			return true
		}
	}
	return false
}

type sinamaKurulumu struct {
	o *Oturum
	s *kayitSurucu
	p *sahtePencere
	d *sahteDinleyici
	g *gunlukTampon
}

// sinamaOturumu, Baslat'in gercek nesneler yerine sahtelerle kurdugu
// oturumdur (sunucu, pencere ve dinleyici yok).
func sinamaOturumu(t *testing.T, a Ayar) *sinamaKurulumu {
	t.Helper()
	g := &gunlukTampon{}
	if a.Gunluk == nil {
		a.Gunluk = g.yaz
	}
	if a.Kip == "" {
		a.Kip = KipGercek
	}
	o := yeniOturum(a)
	s := &kayitSurucu{konum: fare.Nokta{X: 960, Y: 540}}
	f, err := fare.Yeni(fare.Ayar{Surucu: s, Olay: o.fareOlayi})
	if err != nil {
		t.Fatal(err)
	}
	p := yeniSahtePencere()
	p.o = o
	d := &sahteDinleyici{sayacKaynagi: f}
	o.f, o.okur, o.p, o.d = f, s, p, d
	o.kisayolIs = []int{IsKontrol, IsPanel}
	o.pano = func(string) error { return nil }
	o.baslat = el.Baslat{Kip: o.a.Kip, Kaynak: o.a.Kaynak, Ayar: o.ayar, Ipucu: o.a.Ipucu}
	o.araBaslat()
	go o.izle()
	if o.a.KendiKapan {
		go o.kendiKapan()
	}
	t.Cleanup(func() { _ = o.KapatNeden("sınama bitti") })
	return &sinamaKurulumu{o: o, s: s, p: p, d: d, g: g}
}

func ileti(t string, v any) masa.Ileti {
	ham, _ := json.Marshal(v)
	return masa.Ileti{T: t, Veri: ham}
}

func kareIletisi(n int64, durum string, hedef *el.Nokta, basili string, eylemler ...el.Eylem) masa.Ileti {
	return ileti("el_kare", el.Kare{N: n, Durum: durum, El: hedef != nil, Eller: 1, Hedef: hedef, Eylemler: eylemler, Basili: basili})
}

func bekleKosul(t *testing.T, ne string, f func() bool) {
	t.Helper()
	son := time.Now().Add(3 * time.Second)
	for time.Now().Before(son) {
		if f() {
			return
		}
		time.Sleep(5 * time.Millisecond)
	}
	t.Fatalf("%s: 3 sn içinde olmadı", ne)
}

func TestYasamDongusuVeKapanis(t *testing.T) {
	k := sinamaOturumu(t, Ayar{Kaynak: KaynakKamera, Ipucu: "ipucu"})
	o := k.o
	o.ileti(ileti("el_yuklendi", map[string]any{"kaynak": "kamera", "guvenli": true, "dpr": 1}))
	var b el.Baslat
	if !k.p.son("baslat", &b) || b.Kip != KipGercek || b.Kaynak != KaynakKamera || b.Ipucu != "ipucu" || b.Imlec == nil || b.Imlec.X != 960 {
		t.Fatalf("baslat: %+v", b)
	}
	select {
	case <-o.Hazir():
		t.Fatal("hazır olmadan Hazir kapandı")
	default:
	}
	o.ileti(ileti("el_hazir", map[string]any{"kaynak": "kamera", "temsilci": "GPU"}))
	select {
	case <-o.Hazir():
	case <-time.After(time.Second):
		t.Fatal("Hazir kapanmadı")
	}
	// ETKIN: imlec hedefe, sol bas.
	o.ileti(kareIletisi(1, "ETKIN", &el.Nokta{X: 1000, Y: 600}, "sol", el.Eylem{T: "bas", D: "sol"}))
	if got := k.s.dugmeler(); strings.Join(got, ",") != "bas sol" {
		t.Fatalf("bas: %v", got)
	}
	bekleKosul(t, "imleç hedefe", func() bool { n, _ := k.s.Konum(); return n == fare.Nokta{X: 1000, Y: 600} })
	var a el.Ack
	if !k.p.son("ack", &a) || a.N != 1 || a.Imlec == nil {
		t.Fatalf("ack: %+v", a)
	}
	// Kapanis: dugme birakilir, sayfa pozlamayi geri alir, pencere ve dinleyici kapanir.
	if err := o.KapatNeden("sınama"); err != nil {
		t.Fatal(err)
	}
	select {
	case <-o.Bitti():
	default:
		t.Fatal("Bitti kapanmadı")
	}
	if got := k.s.dugmeler(); strings.Join(got, ",") != "bas sol,birak sol" {
		t.Fatalf("kapanışta bırakma: %v", got)
	}
	if k.p.sayi("kapaniyor") != 1 || !k.p.kapandi || !k.d.durduruldu || o.Neden() != "sınama" {
		t.Fatalf("kapanış: kapaniyor %d, pencere %v, dinleyici %v, neden %q", k.p.sayi("kapaniyor"), k.p.kapandi, k.d.durduruldu, o.Neden())
	}
	if !k.g.var_("sayfa kapanışa hazır") {
		t.Error("sayfanın kapanmaya_hazir yanıtı beklenmedi")
	}
	// Kapandiktan sonra gelen kare hicbir girdi vermez; ikinci Kapat zararsiz.
	n := len(k.s.olaylar)
	o.ileti(kareIletisi(2, "ETKIN", &el.Nokta{X: 10, Y: 10}, "sag", el.Eylem{T: "bas", D: "sag"}))
	_ = o.Kapat()
	if len(k.s.olaylar) != n {
		t.Fatalf("kapandıktan sonra girdi verildi: %v", k.s.olaylar[n:])
	}
}

func TestBekletDurSozu(t *testing.T) {
	k := sinamaOturumu(t, Ayar{Kaynak: KaynakSentetik})
	o := k.o
	o.ileti(kareIletisi(1, "ETKIN", &el.Nokta{X: 1000, Y: 600}, "sol", el.Eylem{T: "bas", D: "sol"}))
	o.Beklet("dur sözü")
	if got := strings.Join(k.s.dugmeler(), ","); got != "bas sol,birak sol" {
		t.Fatalf("dur: düğme hemen bırakılmalı: %s", got)
	}
	var v map[string]string
	if !k.p.son("bekle", &v) || v["neden"] != "dur sözü" {
		t.Fatalf("sayfaya bekle gitmedi: %v", v)
	}
	// Sayfa henuz BEKLEME demeden gelen ETKIN kareler uygulanmaz (hedef, bas).
	hareket := k.s.hareketSayisi()
	o.ileti(kareIletisi(2, "ETKIN", &el.Nokta{X: 1200, Y: 700}, "sol", el.Eylem{T: "bas", D: "sol"}))
	time.Sleep(60 * time.Millisecond)
	if got := strings.Join(k.s.dugmeler(), ","); got != "bas sol,birak sol" || k.s.hareketSayisi() != hareket {
		t.Fatalf("beklerken kare uygulandı: %s, hareket %d → %d", got, hareket, k.s.hareketSayisi())
	}
	if o.Fare().Durum().Basili != 0 {
		t.Fatal("beklerken sayfanın 'basılı' demesi düğmeyi bastırmamalı")
	}
	// Sayfa BEKLEME bildirince yeniden uygulanir (acik avucla ETKIN olunca).
	o.ileti(kareIletisi(3, "BEKLEME", nil, ""))
	o.ileti(ileti("el_beklendi", map[string]string{"neden": "dur sözü"}))
	o.ileti(kareIletisi(4, "ETKIN", &el.Nokta{X: 900, Y: 500}, "sol", el.Eylem{T: "bas", D: "sol"}))
	if got := strings.Join(k.s.dugmeler(), ","); got != "bas sol,birak sol,bas sol" {
		t.Fatalf("BEKLEME'den sonra: %s", got)
	}
	if !k.g.var_("beklemeye alındı") || !k.g.var_("sayfa el kontrolünü beklemeye aldı") {
		t.Errorf("günlük: %v", k.g.l)
	}
}

func TestGercekFareOnceligiVeKisayol(t *testing.T) {
	k := sinamaOturumu(t, Ayar{Kaynak: KaynakSentetik})
	o := k.o
	o.ileti(kareIletisi(1, "ETKIN", &el.Nokta{X: 1000, Y: 600}, "sol", el.Eylem{T: "bas", D: "sol"}))
	o.kullaniciFaresi(fare.FareOlayi{Zaman: time.Now(), Tur: "hareket"})
	d := o.Fare().Durum()
	if !d.Duraklatildi || d.Basili != 0 {
		t.Fatalf("gerçek fare: duraklatma %v, basılı %v", d.Duraklatildi, d.Basili)
	}
	var g el.GoDurum
	if !k.p.son("durum", &g) || g.FareMs <= 0 || g.Neden != "gerçek fare" {
		t.Fatalf("sayfaya duraklatma bildirilmedi: %+v", g)
	}
	o.ileti(kareIletisi(2, "ETKIN", &el.Nokta{X: 1000, Y: 600}, "", el.Eylem{T: "bas", D: "sag"}))
	if strings.Contains(strings.Join(k.s.dugmeler(), ","), "bas sag") {
		t.Fatal("duraklamada tık verildi")
	}
	if !k.g.var_("el kontrolü 2s duraklatıldı") {
		t.Errorf("günlük: %v", k.g.l)
	}
	// FareYoksay (sinama) yalniz enjekte olmayanlari yok sayar.
	k2 := sinamaOturumu(t, Ayar{Kaynak: KaynakSentetik, Kip: KipAlistirma, FareYoksay: true})
	k2.o.kullaniciFaresi(fare.FareOlayi{Zaman: time.Now(), Tur: "hareket"})
	if k2.o.Fare().Durum().Duraklatildi {
		t.Fatal("FareYoksay: gerçek fare duraklatmamalı")
	}
	k2.o.kullaniciFaresi(fare.FareOlayi{Zaman: time.Now(), Tur: "hareket", Enjekte: true})
	if !k2.o.Fare().Durum().Duraklatildi {
		t.Fatal("FareYoksay: başka yazılımın girdisi yine duraklatmalı")
	}

	// Kisayol: ana anahtar kapanir (dugmeler birakilir, tik engellenir), yeniden acilir.
	k3 := sinamaOturumu(t, Ayar{Kaynak: KaynakSentetik})
	k3.o.ileti(kareIletisi(1, "ETKIN", &el.Nokta{X: 1000, Y: 600}, "sol", el.Eylem{T: "bas", D: "sol"}))
	k3.o.kisayolGeldi(0)
	if k3.o.Kontrol() || k3.o.Fare().Durum().AnahtarAcik || k3.o.Fare().Durum().Basili != 0 {
		t.Fatal("kısayol el kontrolünü kapatmadı")
	}
	if !k3.p.son("durum", &g) || g.Kontrol {
		t.Fatalf("sayfaya kontrol=false gitmedi: %+v", g)
	}
	k3.o.ileti(kareIletisi(2, "ETKIN", &el.Nokta{X: 1000, Y: 600}, "", el.Eylem{T: "bas", D: "sol"}))
	if got := strings.Join(k3.s.dugmeler(), ","); got != "bas sol,birak sol" {
		t.Fatalf("anahtar kapalıyken tık: %s", got)
	}
	k3.o.kisayolGeldi(0)
	if !k3.o.Kontrol() {
		t.Fatal("kısayol yeniden açmadı")
	}
	// Panel: pencere buyur ve tiklanabilir olur; kapaninca geri.
	k3.o.ileti(ileti("dugme_bolgesi", el.DugmeBolgesi{X: 340, Y: 6, Genislik: 70, Yukseklik: 28, DPR: 1}))
	k3.o.kisayolGeldi(1)
	k3.o.kisayolGeldi(1)
	k3.p.mu.Lock()
	kl, gc, bl := k3.p.konumlar, k3.p.gecirgen, k3.p.bolgeler
	k3.p.mu.Unlock()
	// Bolge cagrilari: bildirim, panel acilinca izleme durur, kapaninca geri.
	if len(kl) != 2 || kl[0].Yukseklik != PanelYukseklik || kl[1].Yukseklik != PencereYukseklik || fmt.Sprint(gc) != "[false true]" || bl != 3 {
		t.Fatalf("panel: konumlar %+v, geçirgen %v, bölge çağrısı %d", kl, gc, bl)
	}
	k3.o.kisayolGeldi(9) // bilinmeyen sira: yok sayilir
}

func TestCikisNedenleriVeKendiKapanma(t *testing.T) {
	for _, d := range []struct {
		ad    string
		yap   func(k *sinamaKurulumu)
		neden string
	}{
		{"✕", func(k *sinamaKurulumu) { k.o.ileti(ileti("el_kapat", nil)) }, "Kapat düğmesi"},
		{"sayfa hatası", func(k *sinamaKurulumu) {
			k.o.ileti(ileti("el_hata", el.Hata{Asama: "baslat", Ileti: "NotReadableError: Could not start video source"}))
		}, "sayfa hatası: NotReadableError"},
		{"pencere öldü", func(k *sinamaKurulumu) { k.p.oldur(fmt.Errorf("tarayıcı süreci çöktü")) }, "pencere kapandı: tarayıcı süreci çöktü"},
	} {
		t.Run(d.ad, func(t *testing.T) {
			k := sinamaOturumu(t, Ayar{Kaynak: KaynakSentetik, KendiKapan: true})
			k.o.ileti(kareIletisi(1, "ETKIN", &el.Nokta{X: 1000, Y: 600}, "sol", el.Eylem{T: "bas", D: "sol"}))
			d.yap(k)
			select {
			case <-k.o.Bitti():
			case <-time.After(3 * time.Second):
				t.Fatal("oturum kendini kapatmadı")
			}
			if !strings.HasPrefix(k.o.Neden(), d.neden) {
				t.Fatalf("neden %q, beklenen %q", k.o.Neden(), d.neden)
			}
			if k.o.Fare().Durum().Basili != 0 || !k.d.durduruldu {
				t.Fatal("kapanışta düğme bırakılmadı ya da dinleyici durmadı")
			}
		})
	}
	// Sayfa hic yuklenmezse (yuklenme siniri) oturum biter.
	k := sinamaOturumu(t, Ayar{Kaynak: KaynakSentetik, YuklenmeSiniri: 80 * time.Millisecond})
	select {
	case n := <-k.o.Cikis():
		if !strings.Contains(n, "başlamadı") {
			t.Fatalf("yüklenme sınırı: %q", n)
		}
	case <-time.After(3 * time.Second):
		t.Fatal("yüklenme sınırı dolmadı")
	}
	// Hazir siniri: yuklendi ama hazir gelmedi.
	k2 := sinamaOturumu(t, Ayar{Kaynak: KaynakSentetik, HazirSiniri: 80 * time.Millisecond})
	k2.o.ileti(ileti("el_yuklendi", map[string]any{}))
	select {
	case n := <-k2.o.Cikis():
		if !strings.Contains(n, "hazır olmadı") {
			t.Fatalf("hazır sınırı: %q", n)
		}
	case <-time.After(3 * time.Second):
		t.Fatal("hazır sınırı dolmadı")
	}
}

func TestBekciVeSayfaTutarliligi(t *testing.T) {
	k := sinamaOturumu(t, Ayar{Kaynak: KaynakSentetik})
	o := k.o
	// Sayfanin basili saymadigi dugme birakilir.
	o.ileti(kareIletisi(1, "ETKIN", &el.Nokta{X: 1000, Y: 600}, "sol", el.Eylem{T: "bas", D: "sol"}))
	o.ileti(kareIletisi(2, "ETKIN", &el.Nokta{X: 1000, Y: 600}, ""))
	if got := strings.Join(k.s.dugmeler(), ","); got != "bas sol,birak sol" {
		t.Fatalf("tutarlılık: %s", got)
	}
	// Bekci: basiliyken kare gelmezse ~500 ms'de birakir.
	o.ileti(kareIletisi(3, "ETKIN", &el.Nokta{X: 1000, Y: 600}, "sag", el.Eylem{T: "bas", D: "sag"}))
	bekleKosul(t, "bekçi", func() bool { return o.Fare().Durum().Basili == 0 })
	if got := strings.Join(k.s.dugmeler(), ","); got != "bas sol,birak sol,bas sag,birak sag" {
		t.Fatalf("bekçi: %s", got)
	}
	// Gunluk satiri durum degistikten hemen sonra yazilir; yuk altinda (CI) bir an gecikebilir.
	bekleKosul(t, "bekçi günlüğü", func() bool { return k.g.var_("sag düğmesi bırakıldı: bekçi") })
	// Sayfa yeniden yuklenince basili dugme birakilir.
	o.ileti(kareIletisi(4, "ETKIN", &el.Nokta{X: 1000, Y: 600}, "sol", el.Eylem{T: "bas", D: "sol"}))
	o.ileti(ileti("el_yuklendi", map[string]any{}))
	if o.Fare().Durum().Basili != 0 {
		t.Fatal("sayfa yüklenince düğme bırakılmadı")
	}
	if o.YuklenmeSayisi() != 1 {
		t.Fatal("yüklenme sayılmadı")
	}
}

// TestSaglikDenetimi: gercek kipte verilen girdiler fare kancasinda "bizim"
// gorunmuyorsa (kanca olmus: kullanici faresi algilanamaz) el kontrolu
// kapatilir; saglikli kancada kapatilmaz.
func TestSaglikDenetimi(t *testing.T) {
	saglikli := sinamaOturumu(t, Ayar{Kaynak: KaynakSentetik})
	olu := sinamaOturumu(t, Ayar{Kaynak: KaynakSentetik})
	olu.d.mu.Lock()
	olu.d.bizimDonmus = true
	olu.d.mu.Unlock()
	// Sayfa gibi ~30 kare/sn, 1,6 sn: her saniyede >= 5 girdi.
	for i := 0; i < 48; i++ {
		for _, k := range []*sinamaKurulumu{saglikli, olu} {
			k.o.ileti(kareIletisi(int64(i+1), "ETKIN", &el.Nokta{X: 800 + 20*float64(i%10), Y: 600}, ""))
		}
		time.Sleep(33 * time.Millisecond)
	}
	bekleKosul(t, "ölü kancada el kontrolü kapanır", func() bool { return !olu.o.Kontrol() })
	if olu.o.SaglikUyarisi() == "" || olu.o.Fare().Durum().AnahtarAcik || !olu.g.var_("algılayıcısı yanıt vermiyor") {
		t.Fatalf("uyarı %q, anahtar %v", olu.o.SaglikUyarisi(), olu.o.Fare().Durum().AnahtarAcik)
	}
	if !saglikli.o.Kontrol() || saglikli.o.SaglikUyarisi() != "" {
		t.Fatal("sağlıklı kancada el kontrolü kapatıldı")
	}
}

// TestAyarIletisi: sayfanin ayari Go'da dogrulanir; gecersizi reddedilir,
// kayit AyarYolu'na yazilir.
func TestAyarIletisi(t *testing.T) {
	yol := t.TempDir() + "/ayar.json"
	k := sinamaOturumu(t, Ayar{Kaynak: KaynakSentetik, AyarYolu: yol})
	a := el.Varsayilan()
	a["hiz_siniri_px"] = 120.0
	k.o.ileti(ileti("ayar_kaydet", map[string]any{"ayar": a}))
	if b, err := el.Oku(yol); err != nil || b.Sayi("hiz_siniri_px") != 120 {
		t.Fatalf("kayıt: %v %v", b, err)
	}
	if k.o.ElAyari().Sayi("hiz_siniri_px") != 120 {
		t.Fatal("canlı ayar uygulanmadı")
	}
	k.o.ileti(ileti("ayar_degisti", map[string]any{"ayar": map[string]any{"kapanma": 5}}))
	var b map[string]string
	if !k.p.son("bilgi", &b) || !strings.Contains(b["metin"], "reddedildi") || k.o.ElAyari().Sayi("kapanma") == 5 {
		t.Fatalf("geçersiz ayar: %v", b)
	}
}
