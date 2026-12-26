package merkez

import (
	"bytes"
	"context"
	"encoding/base64"
	"encoding/json"
	"io"
	"log"
	"net/http/httptest"
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/coder/websocket"

	"github.com/ubden/maestro/protokol"
)

// sahteZamanlayici, bekleme sayaclarini kaydeder; sinama elle tetikler.
type sahteZamanlayici struct {
	mu      sync.Mutex
	kurulan []*sahteSayac
}

type sahteSayac struct {
	sure     time.Duration
	f        func()
	durdu    bool
	calisti  bool
	zamanlay *sahteZamanlayici
}

func (z *sahteZamanlayici) kur(d time.Duration, f func()) func() bool {
	z.mu.Lock()
	defer z.mu.Unlock()
	s := &sahteSayac{sure: d, f: f, zamanlay: z}
	z.kurulan = append(z.kurulan, s)
	return func() bool {
		z.mu.Lock()
		defer z.mu.Unlock()
		if s.durdu || s.calisti {
			return false
		}
		s.durdu = true
		return true
	}
}

// tetikle, durdurulmamis butun sayaclari (sure dolmus gibi) calistirir;
// durdurulmuslari da calistirir ki gec gelen geri cagri sinansin.
func (z *sahteZamanlayici) tetikle(durdurulanlarDahil bool) int {
	z.mu.Lock()
	var calisacak []*sahteSayac
	for _, s := range z.kurulan {
		if !s.calisti && (!s.durdu || durdurulanlarDahil) {
			s.calisti = true
			calisacak = append(calisacak, s)
		}
	}
	z.mu.Unlock()
	for _, s := range calisacak {
		s.f()
	}
	return len(calisacak)
}

func (z *sahteZamanlayici) bekleyen() int {
	z.mu.Lock()
	defer z.mu.Unlock()
	n := 0
	for _, s := range z.kurulan {
		if !s.durdu && !s.calisti {
			n++
		}
	}
	return n
}

// kancaKaydi, sahte kanca calistiricinin aldiklari.
type kancaKaydi struct {
	mu      sync.Mutex
	komut   []string
	ortamlr [][]string
}

func (k *kancaKaydi) calistir(komut string, ortam []string) {
	k.mu.Lock()
	defer k.mu.Unlock()
	k.komut = append(k.komut, komut)
	k.ortamlr = append(k.ortamlr, ortam)
}

func (k *kancaKaydi) sayi() int {
	k.mu.Lock()
	defer k.mu.Unlock()
	return len(k.komut)
}

type kopmaOrtami struct {
	m      *Merkez
	sunucu *httptest.Server
	z      *sahteZamanlayici
	kanca  *kancaKaydi
	olay   chan protokol.Olay
	saat   *saat
}

func yeniKopmaOrtami(t *testing.T, degistir ...func(*Ayar)) *kopmaOrtami {
	t.Helper()
	o := &kopmaOrtami{z: &sahteZamanlayici{}, kanca: &kancaKaydi{}, saat: yeniSaat()}
	o.m = sinamaMerkezi(t, func(a *Ayar) {
		a.Zamanlayici = o.z.kur
		a.KancaCalistirici = o.kanca.calistir
		a.KopmaKancasi = "bildir-slack --sabit-metin"
		a.Simdi = o.saat.simdi
		for _, d := range degistir {
			d(a)
		}
	})
	o.sunucu = httptest.NewServer(o.m.Isleyici())
	t.Cleanup(o.sunucu.Close)
	o.olay = o.m.olaylar.abone()
	t.Cleanup(func() { o.m.olaylar.ayril(o.olay) })
	return o
}

// baglan, ajani ham WebSocket ile baglar (merhaba + hosgeldin).
func (o *kopmaOrtami) baglan(t *testing.T, a protokol.KayitYaniti) *websocket.Conn {
	t.Helper()
	c, _, err := wsBaglan(t, o.sunucu.URL, a.AjanID, a.Belirtec)
	if err != nil {
		t.Fatal(err)
	}
	ctx, iptal := context.WithTimeout(context.Background(), 5*time.Second)
	defer iptal()
	veri, _ := protokol.Kodla(&protokol.Merhaba{Surum: "s", Protokol: 1, Bilgi: protokol.Bilgi{OS: "windows", Host: "PC-1"}})
	if err := c.Write(ctx, websocket.MessageText, veri); err != nil {
		t.Fatal(err)
	}
	if _, _, err := c.Read(ctx); err != nil {
		t.Fatalf("hosgeldin gelmedi: %v", err)
	}
	bekle(t, func() bool { return o.m.baglantiBul(a.AjanID) != nil }, "baglanti kaydedilmedi")
	return c
}

// baglanBilgi, ajani verilen bilgiyle baglar (televizyon uygulamasi gibi).
func (o *kopmaOrtami) baglanBilgi(t *testing.T, a protokol.KayitYaniti, bilgi protokol.Bilgi) *websocket.Conn {
	t.Helper()
	return o.baglanSurum(t, a, bilgi, "tv-0.1.1")
}

// baglanSurum, ajani verilen bilgi ve surumle baglar.
func (o *kopmaOrtami) baglanSurum(t *testing.T, a protokol.KayitYaniti, bilgi protokol.Bilgi, surum string) *websocket.Conn {
	t.Helper()
	c, _, err := wsBaglan(t, o.sunucu.URL, a.AjanID, a.Belirtec)
	if err != nil {
		t.Fatal(err)
	}
	ctx, iptal := context.WithTimeout(context.Background(), 5*time.Second)
	defer iptal()
	veri, _ := protokol.Kodla(&protokol.Merhaba{Surum: surum, Protokol: 1, Bilgi: bilgi})
	if err := c.Write(ctx, websocket.MessageText, veri); err != nil {
		t.Fatal(err)
	}
	if _, _, err := c.Read(ctx); err != nil {
		t.Fatalf("hosgeldin gelmedi: %v", err)
	}
	bekle(t, func() bool { return o.m.baglantiBul(a.AjanID) != nil }, "baglanti kaydedilmedi")
	return c
}

// olayBekle, verilen turdeki olayi bekler (digerlerini atlar).
func (o *kopmaOrtami) olayBekle(t *testing.T, tur string, sure time.Duration) (protokol.Olay, bool) {
	t.Helper()
	son := time.After(sure)
	for {
		select {
		case ol := <-o.olay:
			if ol.Olay == tur {
				return ol, true
			}
		case <-son:
			return protokol.Olay{}, false
		}
	}
}

func yaz(t *testing.T, c *websocket.Conn, m protokol.Mesaj) {
	t.Helper()
	veri, _ := protokol.Kodla(m)
	ctx, iptal := context.WithTimeout(context.Background(), 5*time.Second)
	defer iptal()
	if err := c.Write(ctx, websocket.MessageText, veri); err != nil {
		t.Fatal(err)
	}
}

func TestBeklenmedikKopusSureDolunca(t *testing.T) {
	o := yeniKopmaOrtami(t)
	a := kaydet(t, o.m, "Ana PC", "")
	c := o.baglan(t, a)
	c.CloseNow() // veda yok, kapanis cercevesi yok
	bekle(t, func() bool { return o.m.kopma.bekliyor(a.AjanID) }, "bekleme sayaci kurulmadi")
	if o.z.bekleyen() != 1 || o.z.kurulan[0].sure != VarsayilanKopmaSuresi {
		t.Fatalf("tek sayac ve varsayilan 3 dk beklenirdi: %d %v", o.z.bekleyen(), o.z.kurulan[0].sure)
	}
	if _, var_ := o.olayBekle(t, protokol.OlayBeklenmedikKoptu, 200*time.Millisecond); var_ {
		t.Fatal("sure dolmadan olay yayinlanmamali")
	}
	o.saat.ilerlet(4 * time.Minute)
	o.z.tetikle(false)
	ol, var_ := o.olayBekle(t, protokol.OlayBeklenmedikKoptu, 2*time.Second)
	if !var_ || ol.Ajan != a.AjanID || ol.Ad != "Ana PC" || ol.Neden != protokol.KopusKoptu || ol.SonGorulme.IsZero() {
		t.Fatalf("olay yanlis: %#v %v", ol, var_)
	}
	bekle(t, func() bool { return o.kanca.sayi() == 1 }, "kanca calismadi")
	o.kanca.mu.Lock()
	defer o.kanca.mu.Unlock()
	if o.kanca.komut[0] != "bildir-slack --sabit-metin" {
		t.Fatalf("kanca komutu degistirilmemeli: %q", o.kanca.komut[0])
	}
	ortam := strings.Join(o.kanca.ortamlr[0], "\n")
	for _, s := range []string{"MAESTRO_OLAY=ajan_beklenmedik_koptu", "MAESTRO_AJAN_ID=" + a.AjanID, "MAESTRO_AJAN_AD=Ana PC", "MAESTRO_AJAN_HOST=PC-1", "MAESTRO_KOPMA_NEDENI=koptu", "MAESTRO_CEVRIMDISI_SN=240"} {
		if !strings.Contains(ortam, s) {
			t.Errorf("ortamda %q yok:\n%s", s, ortam)
		}
	}
}

// TestTelevizyonKopmasiBeklenen: televizyon uygulamasi ekran
// kapaninca veda etmez; Fire TV beklemede agi kesebilir. Son bildirdigi durum
// ekran_acik:false ise ya da tv_ekran yetenekli gosterim ucuysa sure dolunca
// ajan_beklenmedik_koptu olayi ve kopma kancasi (Slack DM) yok; gunluge bilgi
// satiri yazilir. Ayni anda kopan Windows ajani yine uyarir.
func TestTelevizyonKopmasiBeklenen(t *testing.T) {
	var gunluk bytes.Buffer
	var gmu sync.Mutex
	o := yeniKopmaOrtami(t, func(a *Ayar) {
		a.Gunluk = log.New(writerFunc(func(p []byte) (int, error) { gmu.Lock(); defer gmu.Unlock(); return gunluk.Write(p) }), "", 0)
	})
	acik, kapali := true, false
	tvler := []struct {
		ad    string
		bilgi protokol.Bilgi
	}{
		{"Salon TV ekranı", protokol.Bilgi{OS: protokol.OSAndroid, Arch: "arm", Host: "Deniz's Fire TV",
			Yetenekler: []string{protokol.YetenekTvEkran, protokol.YetenekSesCikis, protokol.YetenekIzin},
			Android:    &protokol.AndroidBilgisi{Uygulama: "0.1.1", EkranAcik: &acik}}},
		{"Yatak odası TV", protokol.Bilgi{OS: protokol.OSAndroid, Android: &protokol.AndroidBilgisi{Uygulama: "0.1.1", EkranAcik: &kapali}}},
	}
	for _, d := range tvler {
		a := kaydet(t, o.m, d.ad, "")
		c := o.baglanBilgi(t, a, d.bilgi)
		c.CloseNow()
		bekle(t, func() bool { return o.m.kopma.bekliyor(a.AjanID) }, "bekleme sayaci kurulmadi")
	}
	pc := kaydet(t, o.m, "Ana PC", "")
	c := o.baglan(t, pc)
	c.CloseNow()
	bekle(t, func() bool { return o.m.kopma.bekliyor(pc.AjanID) }, "PC sayaci kurulmadi")
	o.saat.ilerlet(4 * time.Minute)
	if n := o.z.tetikle(false); n != 3 {
		t.Fatalf("uc sayac beklenirdi: %d", n)
	}
	ol, var_ := o.olayBekle(t, protokol.OlayBeklenmedikKoptu, 2*time.Second)
	if !var_ || ol.Ajan != pc.AjanID {
		t.Fatalf("yalniz PC icin olay beklenirdi: %#v %v", ol, var_)
	}
	if ol2, var2 := o.olayBekle(t, protokol.OlayBeklenmedikKoptu, 300*time.Millisecond); var2 {
		t.Fatalf("televizyon icin olay olmamali: %#v", ol2)
	}
	bekle(t, func() bool { return o.kanca.sayi() == 1 }, "PC kancasi calismadi")
	time.Sleep(100 * time.Millisecond)
	if o.kanca.sayi() != 1 {
		t.Fatalf("kanca yalniz PC icin: %d", o.kanca.sayi())
	}
	gmu.Lock()
	g := gunluk.String()
	gmu.Unlock()
	for _, s := range []string{"kopma beklenen sayıldı (televizyon gösterim ucu)", "kopma beklenen sayıldı (televizyonun ekranı kapalıydı)"} {
		if !strings.Contains(g, s) {
			t.Errorf("gunlukte %q yok: %s", s, g)
		}
	}
	if beklenenKopma(protokol.Bilgi{OS: "windows"}) != "" || beklenenKopma(protokol.Bilgi{OS: protokol.OSAndroid}) != "" {
		t.Fatal("ekran durumu bilinmeyen yeteneksiz uç ve Windows ajanı beklenen sayılmaz")
	}
}

func TestVedaEdenAjanIcinOlayYok(t *testing.T) {
	o := yeniKopmaOrtami(t)
	a := kaydet(t, o.m, "Ana PC", "")
	c := o.baglan(t, a)
	yaz(t, c, &protokol.Veda{Neden: protokol.VedaUyku})
	ol, var_ := o.olayBekle(t, protokol.OlayVeda, 2*time.Second)
	if !var_ || ol.Neden != protokol.VedaUyku || ol.Ajan != a.AjanID {
		t.Fatalf("veda olayi yanlis: %#v %v", ol, var_)
	}
	c.Close(websocket.StatusNormalClosure, "uyku")
	bekle(t, func() bool { return o.m.baglantiBul(a.AjanID) == nil }, "baglanti dusmedi")
	time.Sleep(100 * time.Millisecond)
	if o.z.bekleyen() != 0 || o.m.kopma.bekliyor(a.AjanID) {
		t.Fatal("veda eden ajan icin sayac kurulmamali")
	}
	o.z.tetikle(true)
	if _, var_ := o.olayBekle(t, protokol.OlayBeklenmedikKoptu, 200*time.Millisecond); var_ || o.kanca.sayi() != 0 {
		t.Fatal("veda eden ajan icin olay ya da kanca olmamali")
	}
}

func TestSureIcindeDonenAjanIcinOlayYok(t *testing.T) {
	o := yeniKopmaOrtami(t)
	a := kaydet(t, o.m, "Ana PC", "")
	c := o.baglan(t, a)
	c.Close(websocket.StatusNormalClosure, "") // kapanis cercevesi var ama veda yok
	bekle(t, func() bool { return o.m.kopma.bekliyor(a.AjanID) }, "bekleme sayaci kurulmadi")
	c2 := o.baglan(t, a)
	defer c2.CloseNow()
	if o.m.kopma.bekliyor(a.AjanID) || o.z.bekleyen() != 0 {
		t.Fatal("geri donen ajanin sayaci iptal edilmeli")
	}
	// Iptal edilmis sayacin gec gelen geri cagrisi da bir sey yapmamali.
	o.z.tetikle(true)
	if _, var_ := o.olayBekle(t, protokol.OlayBeklenmedikKoptu, 200*time.Millisecond); var_ || o.kanca.sayi() != 0 {
		t.Fatal("geri donen ajan icin olay olmamali")
	}
}

func TestMerkezinKapattigiVeIptalEdilenAjan(t *testing.T) {
	o := yeniKopmaOrtami(t)
	a := kaydet(t, o.m, "Ana PC", "")
	b := kaydet(t, o.m, "Diğer", "")
	// Kimligi iptal edilen ajanin baglantisini merkez kapatir: olay yok.
	c := o.baglan(t, a)
	defer c.CloseNow()
	go func() { // kapanis el sikismasi yanitlansin
		for {
			if _, _, err := c.Read(context.Background()); err != nil {
				return
			}
		}
	}()
	istekYap(o.m, "DELETE", "/yerel/ajan/"+a.AjanID, nil, o.m.yerelBaslik(), "")
	bekle(t, func() bool { return o.m.baglantiBul(a.AjanID) == nil }, "iptal edilen baglanti dusmedi")
	if o.m.kopma.bekliyor(a.AjanID) {
		t.Fatal("merkezin kapattigi baglanti icin sayac kurulmamali")
	}
	// Koptuktan sonra iptal edilen ajan: sure dolunca olay yok.
	c2 := o.baglan(t, b)
	c2.CloseNow()
	bekle(t, func() bool { return o.m.kopma.bekliyor(b.AjanID) }, "sayac kurulmadi")
	istekYap(o.m, "DELETE", "/yerel/ajan/"+b.AjanID, nil, o.m.yerelBaslik(), "")
	o.z.tetikle(false)
	if _, var_ := o.olayBekle(t, protokol.OlayBeklenmedikKoptu, 200*time.Millisecond); var_ {
		t.Fatal("iptal edilen ajan icin olay olmamali")
	}
}

func TestKopmaIzlemeKapali(t *testing.T) {
	o := yeniKopmaOrtami(t, func(a *Ayar) { a.KopmaSuresi = -1 })
	a := kaydet(t, o.m, "Ana PC", "")
	c := o.baglan(t, a)
	c.CloseNow()
	bekle(t, func() bool { return o.m.baglantiBul(a.AjanID) == nil }, "baglanti dusmedi")
	time.Sleep(100 * time.Millisecond)
	if o.z.bekleyen() != 0 {
		t.Fatal("izleme kapaliyken sayac kurulmamali")
	}
}

func TestBilgiMesajiKaydiGunceller(t *testing.T) {
	o := yeniKopmaOrtami(t)
	a := kaydet(t, o.m, "Ana PC", "")
	c := o.baglan(t, a)
	defer c.CloseNow()
	kilitli := true
	yaz(t, c, &protokol.BilgiMesaji{Bilgi: protokol.Bilgi{OS: "windows", Host: "PC-1", Kilitli: &kilitli,
		Yetenekler: []string{"kabuk", "oturum"}, Oturumlar: []protokol.OturumOzeti{{Kimlik: 1, Kullanici: "deniz", Kilitli: true, Yardimci: true}}}})
	if _, var_ := o.olayBekle(t, protokol.OlayBilgiDegisti, 2*time.Second); !var_ {
		t.Fatal("bilgi_degisti olayi gelmedi")
	}
	w := istekYap(o.m, "GET", "/yerel/ajan/"+a.AjanID, nil, o.m.yerelBaslik(), "")
	var oz protokol.AjanOzeti
	json.Unmarshal(w.Body.Bytes(), &oz)
	if oz.Bilgi.Kilitli == nil || !*oz.Bilgi.Kilitli || len(oz.Bilgi.Oturumlar) != 1 || oz.Bilgi.Oturumlar[0].Kullanici != "deniz" {
		t.Fatalf("bilgi guncellenmedi: %s", w.Body)
	}
}

// sahteServisAjani, durdurma_kodu gorevine yanit veren ham ajandir.
func sahteServisAjani(t *testing.T, c *websocket.Conn, hata string, arg chan<- protokol.DurdurmaKoduArg) {
	go func() {
		for {
			_, veri, err := c.Read(context.Background())
			if err != nil {
				return
			}
			m, err := protokol.Coz(veri)
			if err != nil {
				continue
			}
			g, ok := m.(*protokol.GorevMesaji)
			if !ok {
				continue
			}
			b := &protokol.Bitti{Gorev: g.Gorev}
			if g.Tur != protokol.TurDurdurmaKodu || hata != "" {
				b.Kod, b.Hata = -1, hata
				if hata == "" {
					b.Hata = protokol.HataDesteklenmiyor
				}
			} else {
				var a protokol.DurdurmaKoduArg
				json.Unmarshal(g.Arg, &a)
				arg <- a
				b.Sonuc, _ = json.Marshal(protokol.DurdurmaKoduSonuc{Islem: a.Islem, Gecerlilik: time.Date(2030, 1, 1, 0, 0, 0, 0, time.UTC)})
			}
			veri, _ = protokol.Kodla(b)
			_ = c.Write(context.Background(), websocket.MessageText, veri)
		}
	}()
}

func TestDurdurmaKoduUcu(t *testing.T) {
	var gunluk bytes.Buffer
	var gmu sync.Mutex
	o := yeniKopmaOrtami(t, func(a *Ayar) {
		a.Gunluk = log.New(writerFunc(func(p []byte) (int, error) { gmu.Lock(); defer gmu.Unlock(); return gunluk.Write(p) }), "", 0)
	})
	a := kaydet(t, o.m, "Ana PC", "")
	c := o.baglan(t, a)
	defer c.CloseNow()
	argK := make(chan protokol.DurdurmaKoduArg, 1)
	sahteServisAjani(t, c, "", argK)

	w := istekYap(o.m, "POST", "/yerel/durdurma-kodu", protokol.DurdurmaKoduIstegi{Ajan: "ana pc", Islem: protokol.IslemKaldir, SureSn: 120}, o.m.yerelBaslik(), "")
	if w.Code != 200 {
		t.Fatalf("durdurma kodu: %d %s", w.Code, w.Body)
	}
	var y protokol.DurdurmaKoduYaniti
	json.Unmarshal(w.Body.Bytes(), &y)
	if len(y.Kod) != 9 || y.Kod[4] != '-' || y.Islem != protokol.IslemKaldir || y.Ajan != a.AjanID || !y.Gecerlilik.Equal(time.Date(2030, 1, 1, 0, 0, 0, 0, time.UTC)) {
		t.Fatalf("yanit yanlis: %#v", y)
	}
	g := <-argK
	if g.Yontem != protokol.DurdurmaYontemi || g.Yineleme != protokol.DurdurmaYinelemesi || g.SureSn != 120 || g.Islem != protokol.IslemKaldir {
		t.Fatalf("gorev argumani yanlis: %#v", g)
	}
	tuz, _ := base64.StdEncoding.DecodeString(g.Tuz)
	ozet, _ := protokol.DurdurmaOzeti(strings.ToLower(y.Kod), tuz, g.Yineleme) // kucuk harf ve tire duzlenir
	if base64.StdEncoding.EncodeToString(ozet) != g.Ozet || len(tuz) != 16 {
		t.Fatal("ajana giden ozet kodla tutmuyor")
	}
	// Kod gunluge ve gorev dosyalarina yazilmaz.
	gmu.Lock()
	g1 := gunluk.String()
	gmu.Unlock()
	duz := strings.ReplaceAll(y.Kod, "-", "")
	if strings.Contains(g1, duz) || strings.Contains(g1, y.Kod) || !strings.Contains(g1, "kaldir kodu üretildi") {
		t.Fatalf("gunluk: %s", g1)
	}
	dosyalar, _ := filepath.Glob(filepath.Join(o.m.ayar.VeriDizini, GorevlerKlasoru, "*.json"))
	for _, d := range dosyalar {
		ham, _ := os.ReadFile(d)
		if bytes.Contains(ham, []byte(duz)) || bytes.Contains(ham, []byte(g.Ozet)) {
			t.Fatalf("gorev dosyasinda kod ya da ozet var: %s", d)
		}
	}
	// Genel gorev ucu durdurma_kodu kabul etmez.
	if w := istekYap(o.m, "POST", "/yerel/gorev", protokol.GorevIstegi{Tur: protokol.TurDurdurmaKodu}, o.m.yerelBaslik(), ""); w.Code != 400 {
		t.Fatalf("/yerel/gorev durdurma_kodu reddetmeli: %d", w.Code)
	}
	// Gecersiz istekler.
	for _, ist := range []protokol.DurdurmaKoduIstegi{{Ajan: a.AjanID, Islem: "sil"}, {Ajan: a.AjanID, SureSn: 5}, {Ajan: a.AjanID, SureSn: 90000}} {
		if w := istekYap(o.m, "POST", "/yerel/durdurma-kodu", ist, o.m.yerelBaslik(), ""); w.Code != 400 {
			t.Fatalf("%#v 400 vermeli: %d", ist, w.Code)
		}
	}
}

func TestDurdurmaKoduKonsolAjani(t *testing.T) {
	o := yeniKopmaOrtami(t)
	a := kaydet(t, o.m, "Konsol", "")
	c := o.baglan(t, a)
	defer c.CloseNow()
	sahteServisAjani(t, c, protokol.HataDesteklenmiyor, nil)
	w := istekYap(o.m, "POST", "/yerel/durdurma-kodu", protokol.DurdurmaKoduIstegi{Ajan: a.AjanID}, o.m.yerelBaslik(), "")
	if w.Code != 409 || hataKodu(t, w) != protokol.HataDesteklenmiyor {
		t.Fatalf("konsol ajani 409 desteklenmiyor vermeli: %d %s", w.Code, w.Body)
	}
	if w := istekYap(o.m, "POST", "/yerel/durdurma-kodu", protokol.DurdurmaKoduIstegi{Ajan: "yok"}, o.m.yerelBaslik(), ""); w.Code != 404 {
		t.Fatalf("bilinmeyen ajan 404: %d", w.Code)
	}
}

type writerFunc func([]byte) (int, error)

func (f writerFunc) Write(p []byte) (int, error) { return f(p) }

func TestKancaGercekKomutOrtamdanAlir(t *testing.T) {
	dizin := t.TempDir()
	hedef := filepath.Join(dizin, "cikti.txt")
	ad := `Ana PC; echo SIZINTI`
	komut := `printf '%s|%s' "$MAESTRO_AJAN_ID" "$MAESTRO_AJAN_AD" > '` + hedef + `'`
	if runtime.GOOS == "windows" {
		ad = "Ana PC" // cmd %DEGISKEN% genisletmesi metni yeniden ayristirir; Windows'ta ozel karakter sinanmaz
		komut = `echo %MAESTRO_AJAN_ID%^|%MAESTRO_AJAN_AD%> "` + hedef + `"`
	}
	kancaCalistir(log.New(io.Discard, "", 0), komut, []string{"MAESTRO_AJAN_ID=aj_123", "MAESTRO_AJAN_AD=" + ad})
	ham, err := os.ReadFile(hedef)
	if err != nil {
		t.Fatalf("kanca calismadi: %v", err)
	}
	if got := strings.TrimSpace(string(ham)); got != "aj_123|"+ad {
		t.Fatalf("kanca ciktisi: %q", got)
	}
}
