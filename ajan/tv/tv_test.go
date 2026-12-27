package tv

import (
	"bytes"
	"context"
	"crypto/sha256"
	"encoding/base64"
	"encoding/binary"
	"encoding/hex"
	"encoding/json"
	"image/jpeg"
	"io"
	"log"
	"net"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"runtime"
	"slices"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/ubden/maestro/ajan/adb/sahteadb"
	"github.com/ubden/maestro/protokol"
)

const sahteSeri = "G070VM2SAHTE0001"

type ortam struct {
	t       *testing.T
	d       *SahteCihaz
	tv      *TV
	veri    string
	tarama  []net.IP
	taranan int // TaramaAdaylari cagrisi (/24 taramasi)
	arp     map[string]string
	mu      sync.Mutex
	wol     []string
}

func yeniOrtam(t *testing.T, ayar sahteadb.Ayar, degistir ...func(*Ayar)) *ortam {
	t.Helper()
	d, err := SahteBaslat(sahteSeri, ayar)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(d.Sunucu.Kapat)
	o := &ortam{t: t, d: d, veri: t.TempDir(), tarama: []net.IP{net.IPv4(127, 0, 0, 1).To4()}}
	a := Ayar{
		VeriDizini: o.veri,
		Gunluk:     log.New(io.Discard, "", 0),
		Arayuzler: func() []protokol.AgArayuzu {
			return []protokol.AgArayuzu{{Ad: "sinama", Mac: "02:00:00:00:00:01", IP: "127.0.0.1", CIDR: "127.0.0.0/8"}}
		},
		Port: d.Sunucu.Port(),
		TaramaAdaylari: func(*net.IPNet, net.IP) []net.IP {
			o.mu.Lock()
			defer o.mu.Unlock()
			o.taranan++
			return append([]net.IP(nil), o.tarama...)
		},
		ArpTablosu: func() map[string]string {
			o.mu.Lock()
			defer o.mu.Unlock()
			return o.arp
		},
		MdnsKapali: true, SsdpKapali: true, BaglanmaSuresi: 2 * time.Second, UyanmaBekleme: 3 * time.Second, OnPlanBekleme: 400 * time.Millisecond,
		Wol: func(mac string) error {
			o.mu.Lock()
			o.wol = append(o.wol, mac)
			o.tarama = []net.IP{net.IPv4(127, 0, 0, 1).To4()} // paket gitti: televizyon ağa geldi
			o.mu.Unlock()
			return nil
		},
	}
	for _, f := range degistir {
		f(&a)
	}
	o.tv = Yeni(a)
	return o
}

type sonuc struct {
	kod   int
	hata  string
	s     *protokol.TvSonuc
	cikti string
}

func (o *ortam) calis(arg protokol.TvArg) sonuc {
	o.t.Helper()
	ham, _ := json.Marshal(arg)
	var b strings.Builder
	var mu sync.Mutex
	ctx, iptal := context.WithTimeout(context.Background(), 60*time.Second)
	defer iptal()
	kod, hata, s := o.tv.Yurut(ctx, ham, func(_, v string) { mu.Lock(); b.WriteString(v); mu.Unlock() })
	r := sonuc{kod: kod, hata: hata, cikti: b.String()}
	if s != nil {
		r.s = s.(*protokol.TvSonuc)
	}
	return r
}

func (o *ortam) hedef() *protokol.TvHedef {
	return &protokol.TvHedef{Seri: sahteSeri, Macler: []string{"aa:bb:cc:00:11:22"}, Adres: "127.0.0.1", Port: o.d.Sunucu.Port(), Ad: "Salon TV"}
}

// eslestir, cihazi sahibin "tv ekle"siyle eşleştirir (onay kabul).
func (o *ortam) eslestir() {
	o.t.Helper()
	r := o.calis(protokol.TvArg{Islem: protokol.TvBaglan, Adres: o.d.Sunucu.Adres()})
	if r.kod != 0 {
		o.t.Fatalf("eşleştirme: %+v", r)
	}
}

func (o *ortam) komutSayisi() int { return len(o.d.Sunucu.Komutlar()) }

func TestBaglanEslesme(t *testing.T) {
	t.Run("onay kabul", func(t *testing.T) {
		o := yeniOrtam(t, sahteadb.Ayar{Onay: sahteadb.OnayKabul})
		r := o.calis(protokol.TvArg{Islem: protokol.TvBaglan, Adres: o.d.Sunucu.Adres()})
		if r.kod != 0 || r.s == nil || r.s.Cihaz == nil {
			t.Fatalf("%+v", r)
		}
		c := r.s.Cihaz
		if c.Seri != sahteSeri || c.Model != "AFTKA002" || c.Uretici != "Xiaomi" || c.FireOS == "" || c.Ad != "Salon Fire TV" || c.Adres != "127.0.0.1" ||
			c.Port != o.d.Sunucu.Port() || c.Ag != "127.0.0.0/8" || len(c.Macler) != 2 || c.Macler[0] != "aa:bb:cc:00:11:23" {
			t.Fatalf("cihaz: %+v", c)
		}
		if r.s.ParmakIzi == "" || !strings.Contains(r.cikti, "televizyonda izin bekleniyor") || !strings.Contains(r.cikti, r.s.ParmakIzi) {
			t.Fatalf("parmak izi ve ileti: %q", r.cikti)
		}
		if o.d.Sunucu.AnahtarIstekleri() != 1 {
			t.Fatal("açık anahtar bir kez gitmeli")
		}
		yol := filepath.Join(o.veri, AnahtarDosyasi)
		b, err := os.Stat(yol)
		if err != nil {
			t.Fatal(err)
		}
		if runtime.GOOS != "windows" && b.Mode().Perm() != 0o600 {
			t.Fatalf("anahtar izni %v", b.Mode().Perm())
		}
		ham, _ := os.ReadFile(yol)
		if strings.Contains(r.cikti, string(ham[40:80])) {
			t.Fatal("anahtar çıktıya yazıldı")
		}
		// ikinci kez: yalnız imza, pencere yok
		r = o.calis(protokol.TvArg{Islem: protokol.TvBaglan, Adres: o.d.Sunucu.Adres()})
		if r.kod != 0 || o.d.Sunucu.AnahtarIstekleri() != 1 {
			t.Fatalf("ikinci bağlantı: %+v, istek %d", r, o.d.Sunucu.AnahtarIstekleri())
		}
	})
	t.Run("onay bekleniyor", func(t *testing.T) {
		o := yeniOrtam(t, sahteadb.Ayar{Onay: sahteadb.OnayBekle})
		bas := time.Now()
		r := o.calis(protokol.TvArg{Islem: protokol.TvBaglan, Adres: o.d.Sunucu.Adres(), OnayBekleSn: 1})
		if r.kod != -1 || r.hata != protokol.HataOnayBekleniyor || r.s == nil || r.s.ParmakIzi == "" {
			t.Fatalf("%+v", r)
		}
		if !strings.Contains(r.cikti, "Bu bilgisayardan her zaman izin ver") || time.Since(bas) > 10*time.Second {
			t.Fatalf("ileti/süre: %q %v", r.cikti, time.Since(bas))
		}
	})
	t.Run("onay reddedildi", func(t *testing.T) {
		o := yeniOrtam(t, sahteadb.Ayar{Onay: sahteadb.OnayReddet})
		r := o.calis(protokol.TvArg{Islem: protokol.TvBaglan, Adres: o.d.Sunucu.Adres(), OnayBekleSn: 5})
		if r.hata != protokol.HataOnayReddedildi {
			t.Fatalf("%+v", r)
		}
	})
	t.Run("TLS", func(t *testing.T) {
		o := yeniOrtam(t, sahteadb.Ayar{TLS: true})
		if r := o.calis(protokol.TvArg{Islem: protokol.TvBaglan, Adres: o.d.Sunucu.Adres()}); r.hata != protokol.HataTLSGerekli {
			t.Fatalf("%+v", r)
		}
	})
	t.Run("ağ dışı ve geçersiz adres", func(t *testing.T) {
		o := yeniOrtam(t, sahteadb.Ayar{})
		for adres, kod := range map[string]string{"192.168.77.5": protokol.HataAgDisi, "8.8.8.8:5555": protokol.HataAgDisi,
			"tv.local": protokol.HataGecersizArg, "127.0.0.1:99999": protokol.HataGecersizArg, "": protokol.HataGecersizArg} {
			if r := o.calis(protokol.TvArg{Islem: protokol.TvBaglan, Adres: adres}); r.hata != kod {
				t.Fatalf("%s: %+v", adres, r)
			}
		}
		if o.d.Sunucu.Baglantilar() != 0 {
			t.Fatal("geçersiz adreste bağlantı kuruldu")
		}
	})
	t.Run("kapalı port", func(t *testing.T) {
		o := yeniOrtam(t, sahteadb.Ayar{})
		ln, _ := net.Listen("tcp", "127.0.0.1:0")
		adres := ln.Addr().String()
		ln.Close()
		if r := o.calis(protokol.TvArg{Islem: protokol.TvBaglan, Adres: adres}); r.hata != protokol.HataAdbKapali {
			t.Fatalf("%+v", r)
		}
	})
}

func TestKimlikliIslemler(t *testing.T) {
	o := yeniOrtam(t, sahteadb.Ayar{Onay: sahteadb.OnayKabul})
	o.eslestir()
	h := o.hedef()
	islem := func(a protokol.TvArg) sonuc {
		t.Helper()
		a.Hedef = h
		return o.calis(a)
	}
	tamam := func(a protokol.TvArg) *protokol.TvSonuc {
		t.Helper()
		r := islem(a)
		if r.kod != 0 || r.hata != "" || r.s == nil || r.s.Cihaz == nil || r.s.Cihaz.Seri != sahteSeri {
			t.Fatalf("%s: %+v (%s)", a.Islem, r, r.cikti)
		}
		return r.s
	}
	reddet := func(a protokol.TvArg, kod string) {
		t.Helper()
		n := o.komutSayisi()
		r := islem(a)
		if r.kod != -1 || r.hata != kod {
			t.Fatalf("%s: beklenen %s, gelen %+v", a.Islem, kod, r)
		}
		if o.komutSayisi() != n {
			t.Fatalf("%s: doğrulanamayan istek cihaza komut gönderdi: %q", a.Islem, o.d.Sunucu.Komutlar()[n:])
		}
	}

	s := tamam(protokol.TvArg{Islem: protokol.TvDurum})
	if s.Durum == nil || s.Durum.Guc != protokol.TvGucUyanik || s.Durum.OnPlan != "com.amazon.tv.launcher" || s.Durum.Ses == nil || s.Durum.Ses.Seviye != 7 || s.Durum.Ses.Yuzde != 46 ||
		s.Durum.Secici || s.Durum.Oynatma != nil {
		t.Fatalf("durum: %+v", s.Durum)
	}
	// oynatma: gercek cihazin dumpsys media_session satirlari
	o.d.Kilitli(func(d *SahteCihaz) { d.Oynatma = gercekOynatma })
	if s = tamam(protokol.TvArg{Islem: protokol.TvDurum}); s.Durum.Oynatma == nil || s.Durum.Oynatma.Paket != "com.amazon.firebat" ||
		s.Durum.Oynatma.Durum != protokol.TvOynatmaOynuyor || s.Durum.Oynatma.KonumMs != 1036849 || s.Durum.Ses == nil {
		t.Fatalf("oynatma: %+v", s.Durum.Oynatma)
	}
	// eski (durdurulmus) oturum ana ekrandayken gosterilmez
	o.d.Kilitli(func(d *SahteCihaz) { d.Oynatma = eskiOynatma })
	if s = tamam(protokol.TvArg{Islem: protokol.TvDurum}); s.Durum.Oynatma != nil || s.Durum.OnPlan != "com.amazon.tv.launcher" {
		t.Fatalf("eski oturum: %+v", s.Durum.Oynatma)
	}
	o.d.Kilitli(func(d *SahteCihaz) { d.Oynatma = "" })
	if s.Cihaz.AdresDegisti || s.Cihaz.MacDegisti {
		t.Fatal("adres ya da MAC değişmedi")
	}

	s = tamam(protokol.TvArg{Islem: protokol.TvTus, Tuslar: []string{"yukari", "OK", "Aşağı", "ana-ekran"}, Tekrar: 2})
	if strings.Join(s.Tuslar, ",") != "yukari,tamam,asagi,ana_ekran" {
		t.Fatalf("tuşlar: %v", s.Tuslar)
	}
	o.d.Kilitli(func(d *SahteCihaz) {
		if got := d.Basilanlar; len(got) != 8 || got[0] != 19 || got[1] != 23 || got[2] != 20 || got[3] != 3 || got[4] != 19 {
			t.Fatalf("basılanlar: %v", got)
		}
	})
	reddet(protokol.TvArg{Islem: protokol.TvTus, Tuslar: []string{"yukari", "reboot"}}, protokol.HataGecersizArg)
	reddet(protokol.TvArg{Islem: protokol.TvTus, Tuslar: []string{"19; reboot"}}, protokol.HataGecersizArg)
	reddet(protokol.TvArg{Islem: protokol.TvTus}, protokol.HataGecersizArg)
	reddet(protokol.TvArg{Islem: protokol.TvTus, Tuslar: []string{"yukari"}, Tekrar: 11}, protokol.HataSinirAsildi)

	s = tamam(protokol.TvArg{Islem: protokol.TvAc, Paket: "Netflix"})
	if s.Paket != "com.netflix.ninja" {
		t.Fatal(s.Paket)
	}
	if r := islem(protokol.TvArg{Islem: protokol.TvAc, Paket: "com.olmayan.uygulama"}); r.hata != protokol.HataPaketYok {
		t.Fatalf("kurulu olmayan: %+v", r)
	}
	// Ayar paketinin baslaticisi yok: Android'in ayarlar niyetiyle acilir.
	if s = tamam(protokol.TvArg{Islem: protokol.TvAc, Paket: "ayarlar"}); s.Paket != "com.amazon.tv.settings.v2" {
		t.Fatalf("ayarlar: %+v", s)
	}
	o.d.Kilitli(func(d *SahteCihaz) {
		if d.OnPlan != "com.amazon.tv.settings.v2" {
			t.Fatalf("ayarlar öne gelmedi: %s", d.OnPlan)
		}
		d.AyarlarYok = true
	})
	if r := islem(protokol.TvArg{Islem: protokol.TvAc, Paket: "ayarlar"}); r.hata != protokol.HataTvKomut || !strings.Contains(r.cikti, "başlatıcı") {
		t.Fatalf("ayarlar açılamayınca: %+v", r)
	}
	reddet(protokol.TvArg{Islem: protokol.TvAc, Paket: "com.x;reboot"}, protokol.HataGecersizArg)
	reddet(protokol.TvArg{Islem: protokol.TvAc, Paket: "com.x' && reboot && '"}, protokol.HataGecersizArg)
	reddet(protokol.TvArg{Islem: protokol.TvAc, Paket: "$(reboot)"}, protokol.HataGecersizArg)
	tamam(protokol.TvArg{Islem: protokol.TvKapat, Paket: "kodi"})

	s = tamam(protokol.TvArg{Islem: protokol.TvUygulamalar})
	if strings.Join(s.Uygulamalar, ",") != "com.amazon.firetv.youtube,com.netflix.ninja,org.xbmc.kodi" {
		t.Fatalf("uygulamalar: %v", s.Uygulamalar)
	}
	if s = tamam(protokol.TvArg{Islem: protokol.TvUygulamalar, Hepsi: true}); len(s.Uygulamalar) != 7 {
		t.Fatalf("hepsi: %v", s.Uygulamalar)
	}

	// adresin makine adina gore tablodan (YouTube kurulu): -p ile, "Bununla ac" yok
	if s = tamam(protokol.TvArg{Islem: protokol.TvBaglanti, Baglanti: "https://www.youtube.com/watch?v=abc&t=10s"}); s.Paket != "com.amazon.firetv.youtube" || s.OnPlan != "com.amazon.firetv.youtube" {
		t.Fatalf("tablodan: %+v", s)
	}
	// tabloda yok: paketsiz VIEW (tek aday: Silk)
	if s = tamam(protokol.TvArg{Islem: protokol.TvBaglanti, Baglanti: "HTTP://ornek.com/a'b"}); s.Paket != "" || s.OnPlan != "com.amazon.cloud9" {
		t.Fatalf("paketsiz: %+v", s)
	}
	o.d.Kilitli(func(d *SahteCihaz) {
		if len(d.Baglantilar) != 2 || d.Baglantilar[0] != "https://www.youtube.com/watch?v=abc&t=10s" || d.Baglantilar[1] != "http://ornek.com/a%27b" ||
			d.Yoneltilen[0] != "com.amazon.firetv.youtube" || d.Yoneltilen[1] != "" {
			t.Fatalf("bağlantılar: %q %q", d.Baglantilar, d.Yoneltilen)
		}
	})
	// kendiliginden secim kapali: iki aday (YouTube, Silk) -> "Bununla ac" penceresi
	r := islem(protokol.TvArg{Islem: protokol.TvBaglanti, Baglanti: "https://www.youtube.com/watch?v=abc", Uygulama: "Yok"})
	if r.kod != -1 || r.hata != protokol.HataSeciciAcik || r.s == nil || r.s.OnPlan != "android" || r.s.Paket != "" || !strings.Contains(r.cikti, "Bununla aç") {
		t.Fatalf("seçici: %+v %s", r, r.cikti)
	}
	if s = tamam(protokol.TvArg{Islem: protokol.TvDurum}); s.Durum.OnPlan != "android" || !s.Durum.Secici {
		t.Fatalf("durum seçici: %+v", s.Durum)
	}
	// uygulama verildi (takma ad): o pakete gider
	if s = tamam(protokol.TvArg{Islem: protokol.TvBaglanti, Baglanti: "https://www.youtube.com/watch?v=abc", Uygulama: "YouTube"}); s.Paket != "com.amazon.firetv.youtube" || s.OnPlan != s.Paket {
		t.Fatalf("takma ad: %+v", s)
	}
	baglantiSayisi := func() int {
		n := 0
		o.d.Kilitli(func(d *SahteCihaz) { n = len(d.Baglantilar) })
		return n
	}
	// verilen uygulama kurulu degil: paket_yok, niyet gonderilmez
	n := baglantiSayisi()
	if r = islem(protokol.TvArg{Islem: protokol.TvBaglanti, Baglanti: "https://www.disneyplus.com/video/x", Uygulama: "disney"}); r.hata != protokol.HataPaketYok || baglantiSayisi() != n {
		t.Fatalf("kurulu değil: %+v", r)
	}
	// verilen uygulama adresi acamiyor: tv_komut_hatasi, paketsize dusulmez
	if r = islem(protokol.TvArg{Islem: protokol.TvBaglanti, Baglanti: "https://ornek.com/", Uygulama: "kodi"}); r.hata != protokol.HataTvKomut ||
		!strings.Contains(r.cikti, "org.xbmc.kodi bu adresi açamıyor") || baglantiSayisi() != n+1 {
		t.Fatalf("açamıyor: %+v %s", r, r.cikti)
	}
	// tablodaki paket adresi acamiyor: niyet paketsiz yeniden gider, notta yazar
	o.d.Kilitli(func(d *SahteCihaz) { d.Isleyiciler["www.netflix.com"] = nil })
	if s = tamam(protokol.TvArg{Islem: protokol.TvBaglanti, Baglanti: "https://www.netflix.com/title/1"}); s.Paket != "" || s.OnPlan != "com.amazon.cloud9" ||
		!strings.Contains(s.Not, "com.netflix.ninja bu adresi açamadı") {
		t.Fatalf("geri düşme: %+v", s)
	}
	o.d.Kilitli(func(d *SahteCihaz) {
		if l := d.Yoneltilen; len(l) != n+3 || l[n+1] != "com.netflix.ninja" || l[n+2] != "" {
			t.Fatalf("geri düşme paketleri: %q", l)
		}
	})
	// tablodaki paket kurulu degil (Disney+): -p denenmez, paketsiz acilir
	if s = tamam(protokol.TvArg{Islem: protokol.TvBaglanti, Baglanti: "https://www.disneyplus.com/video/x"}); s.Paket != "" || baglantiSayisi() != n+4 {
		t.Fatalf("tablodaki kurulu değil: %+v", s)
	}
	o.d.Kilitli(func(d *SahteCihaz) { d.Paketler = append(d.Paketler, "com.disney.disneyplus") })
	if s = tamam(protokol.TvArg{Islem: protokol.TvBaglanti, Baglanti: "https://www.disneyplus.com/video/x"}); s.Paket != "com.disney.disneyplus" || s.OnPlan != s.Paket {
		t.Fatalf("Disney+: %+v", s)
	}
	// takma adin adaylari sirayla denenir (prime: com.amazon.firebat, sonra com.amazon.avod)
	n = baglantiSayisi()
	for _, a := range []protokol.TvArg{{Islem: protokol.TvAc, Paket: "prime"}, {Islem: protokol.TvKapat, Paket: "Prime Video"},
		{Islem: protokol.TvBaglanti, Baglanti: "https://watch.amazon.com/detail?asin=B0X", Uygulama: "prime"}} {
		if r = islem(a); r.hata != protokol.HataPaketYok || !strings.Contains(r.cikti, "adaylardan hiçbiri televizyonda kurulu değil: com.amazon.firebat, com.amazon.avod") {
			t.Fatalf("%s prime (hiçbiri kurulu değil): %+v %s", a.Islem, r, r.cikti)
		}
	}
	if baglantiSayisi() != n {
		t.Fatal("aday kurulu değilken niyet gönderildi")
	}
	o.d.Kilitli(func(d *SahteCihaz) { d.Sistem = append(d.Sistem, "com.amazon.avod") })
	if s = tamam(protokol.TvArg{Islem: protokol.TvKapat, Paket: "prime"}); s.Paket != "com.amazon.avod" {
		t.Fatalf("yalnız ikinci aday kurulu: %+v", s)
	}
	o.d.Kilitli(func(d *SahteCihaz) { d.Sistem = append(d.Sistem, "com.amazon.firebat") })
	if s = tamam(protokol.TvArg{Islem: protokol.TvAc, Paket: "prime_video"}); s.Paket != "com.amazon.firebat" {
		t.Fatalf("ikisi de kurulu: ilk aday seçilmeli: %+v", s)
	}
	if s = tamam(protokol.TvArg{Islem: protokol.TvBaglanti, Baglanti: "https://watch.amazon.com/detail?asin=B0X", Uygulama: "prime"}); s.Paket != "com.amazon.firebat" || s.OnPlan != s.Paket {
		t.Fatalf("bağlantı --uygulama prime: %+v", s)
	}
	o.d.Kilitli(func(d *SahteCihaz) {
		if l := d.Acilanlar; len(l) == 0 || l[len(l)-1] != "com.amazon.firebat" {
			t.Fatalf("açılan: %v", l)
		}
		if l := d.Durdurulan; len(l) == 0 || l[len(l)-1] != "com.amazon.avod" {
			t.Fatalf("durdurulan: %v", l)
		}
		if l := d.Yoneltilen; l[len(l)-1] != "com.amazon.firebat" {
			t.Fatalf("yöneltilen: %v", l)
		}
	})
	// diger takma adlar degismedi (tek aday)
	if s = tamam(protokol.TvArg{Islem: protokol.TvAc, Paket: "youtube"}); s.Paket != "com.amazon.firetv.youtube" {
		t.Fatalf("youtube: %+v", s)
	}
	// kaldirmada adaylarin biri bile sistem paketiyse reddedilir (cihaza gitmeden)
	reddet(protokol.TvArg{Islem: protokol.TvKaldir, Paket: "prime"}, protokol.HataKorunanPaket)
	reddet(protokol.TvArg{Islem: protokol.TvBaglanti, Baglanti: "https://x.com/", Uygulama: "com.x;reboot"}, protokol.HataGecersizArg)
	reddet(protokol.TvArg{Islem: protokol.TvBaglanti, Baglanti: "https://x.com/", Uygulama: "a.b' -n 'c.d/.X"}, protokol.HataGecersizArg)
	reddet(protokol.TvArg{Islem: protokol.TvBaglanti, Baglanti: "https://x.com/", Uygulama: "android"}, protokol.HataGecersizArg)
	for _, kotu := range []string{"javascript:alert(1)", "file:///sdcard/x", "intent://x#Intent;end", "ftp://a/b", "https://a b/", "https://x.com/`id`",
		"https://user:pw@x.com/", "https://x.com/\"; reboot", "content://settings/system", "https://x.com/\\..\\"} {
		reddet(protokol.TvArg{Islem: protokol.TvBaglanti, Baglanti: kotu}, protokol.HataGecersizArg)
	}

	s = tamam(protokol.TvArg{Islem: protokol.TvYaz, Metin: "Bay Cem's 100% %sifre\nikinci\tsatir"})
	if s.Karakter != 34 || s.KlavyeAcik == nil || *s.KlavyeAcik {
		t.Fatal(s.Karakter, s.KlavyeAcik)
	}
	o.d.Kilitli(func(d *SahteCihaz) {
		if len(d.Yazilanlar) != 1 || d.Yazilanlar[0] != "Bay Cem's 100% %sifre\nikinci\tsatir" {
			t.Fatalf("yazılan: %q", d.Yazilanlar)
		}
	})
	if b, _ := json.Marshal(s); bytes.Contains(b, []byte("sifre")) {
		t.Fatal("metin sonuçta")
	}
	// klavye acik: yalniz bilgi (yazma her iki durumda da yapilir)
	o.d.Kilitli(func(d *SahteCihaz) { d.Klavye = true })
	if s = tamam(protokol.TvArg{Islem: protokol.TvYaz, Metin: "abc"}); s.Karakter != 3 || s.KlavyeAcik == nil || !*s.KlavyeAcik {
		t.Fatal(s.Karakter, s.KlavyeAcik)
	}
	reddet(protokol.TvArg{Islem: protokol.TvYaz, Metin: "Çağrı şöyle"}, protokol.HataAsciiDisi)
	reddet(protokol.TvArg{Islem: protokol.TvYaz, Metin: "a\x00b"}, protokol.HataAsciiDisi)
	reddet(protokol.TvArg{Islem: protokol.TvYaz, Metin: strings.Repeat("a", 501)}, protokol.HataSinirAsildi)
	reddet(protokol.TvArg{Islem: protokol.TvYaz}, protokol.HataGecersizArg)

	if s = tamam(protokol.TvArg{Islem: protokol.TvSes, Ses: protokol.TvSesAc, Deger: ip(3)}); s.Ses == nil || s.Ses.Seviye != 10 {
		t.Fatalf("ses aç: %+v", s.Ses)
	}
	if s = tamam(protokol.TvArg{Islem: protokol.TvSes, Ses: protokol.TvSesAyarla, Deger: ip(20)}); s.Ses.Seviye != 3 {
		t.Fatalf("ses ayarla: %+v", s.Ses)
	}
	tamam(protokol.TvArg{Islem: protokol.TvSes, Ses: protokol.TvSesSessiz})
	reddet(protokol.TvArg{Islem: protokol.TvSes, Ses: protokol.TvSesAyarla, Deger: ip(101)}, protokol.HataGecersizArg)
	reddet(protokol.TvArg{Islem: protokol.TvSes, Ses: "patlat"}, protokol.HataGecersizArg)
	reddet(protokol.TvArg{Islem: protokol.TvSes, Ses: protokol.TvSesAc, Deger: ip(16)}, protokol.HataSinirAsildi)
	o.d.Kilitli(func(d *SahteCihaz) { d.SesYok = true })
	if r := islem(protokol.TvArg{Islem: protokol.TvSes, Ses: protokol.TvSesAyarla, Deger: ip(50)}); r.hata != protokol.HataDesteklenmiyor {
		t.Fatalf("media_session yok: %+v", r)
	}
	o.d.Kilitli(func(d *SahteCihaz) { d.SesYok = false })
	// Fire OS 8.1 (gercek cihaz): --get bos doner, ses dumpsys audio'dan okunur.
	o.d.Kilitli(func(d *SahteCihaz) { d.SesGetBos = true })
	if s = tamam(protokol.TvArg{Islem: protokol.TvSes, Ses: protokol.TvSesAyarla, Deger: ip(40)}); s.Ses == nil || s.Ses.Seviye != 6 {
		t.Fatalf("ses ayarla (get boş): %+v", s.Ses)
	}
	if s = tamam(protokol.TvArg{Islem: protokol.TvDurum}); s.Durum.Ses == nil || s.Durum.Ses.Seviye != 6 {
		t.Fatalf("durum sesi (get boş): %+v", s.Durum.Ses)
	}
	o.d.Kilitli(func(d *SahteCihaz) { d.SesGetBos = false })

	tamam(protokol.TvArg{Islem: protokol.TvUyut})
	o.d.Kilitli(func(d *SahteCihaz) {
		if d.Guc != "Asleep" {
			t.Fatal("uyumadı")
		}
	})
	tamam(protokol.TvArg{Islem: protokol.TvUyandir})
	if s = tamam(protokol.TvArg{Islem: protokol.TvDurum}); s.Durum.Guc != protokol.TvGucUyanik {
		t.Fatal("uyanmadı")
	}

	reddet(protokol.TvArg{Islem: protokol.TvKaldir, Paket: "com.amazon.tv.launcher"}, protokol.HataKorunanPaket)
	reddet(protokol.TvArg{Islem: protokol.TvKaldir, Paket: "com.android.settings"}, protokol.HataKorunanPaket)
	reddet(protokol.TvArg{Islem: protokol.TvKaldir, Paket: "android"}, protokol.HataGecersizArg)
	s = tamam(protokol.TvArg{Islem: protokol.TvKaldir, Paket: "org.xbmc.kodi"})
	if s.Cikti != "Success" {
		t.Fatal(s.Cikti)
	}
	if r := islem(protokol.TvArg{Islem: protokol.TvKaldir, Paket: "org.xbmc.kodi"}); r.hata != protokol.HataPaketYok {
		t.Fatalf("ikinci kaldırma: %+v", r)
	}

	reddet(protokol.TvArg{Islem: "kabuk"}, protokol.HataGecersizArg)
	reddet(protokol.TvArg{Islem: "shell"}, protokol.HataGecersizArg)
	if r := o.calis(protokol.TvArg{Islem: protokol.TvDurum}); r.hata != protokol.HataGecersizArg {
		t.Fatalf("hedefsiz: %+v", r)
	}
	o.d.Kilitli(func(d *SahteCihaz) {
		if len(d.Bilinmeyen) != 0 {
			t.Fatalf("cihaz tanımadığı komut aldı: %q", d.Bilinmeyen)
		}
	})
	for _, k := range o.d.Sunucu.Komutlar() {
		if strings.Contains(k, "reboot") || strings.Contains(k, "$(") && !strings.HasPrefix(k, "shell: for p in") && !strings.HasPrefix(k, "shell: echo \"guc=") {
			t.Fatalf("enjeksiyon izi: %q", k)
		}
	}
	if o.d.Sunucu.AnahtarIstekleri() != 1 {
		t.Fatal("kimlikli işlemler eşleşme penceresi açmamalı")
	}
}

func ip(n int) *int { return &n }

func TestKimlikDenetimi(t *testing.T) {
	o := yeniOrtam(t, sahteadb.Ayar{Onay: sahteadb.OnayKabul})
	o.eslestir()
	t.Run("seri tutmuyor: işlem yapılmaz", func(t *testing.T) {
		h := o.hedef()
		h.Seri = "BASKA-CIHAZ"
		o.d.Sunucu.KomutlariSil()
		r := o.calis(protokol.TvArg{Islem: protokol.TvTus, Tuslar: []string{"guc"}, Hedef: h})
		if r.hata != protokol.HataCihazBulunamadi || !strings.Contains(r.cikti, "başka cihaz (seri "+sahteSeri+")") {
			t.Fatalf("%+v %s", r, r.cikti)
		}
		for _, k := range o.d.Sunucu.Komutlar() {
			if k != "shell: "+KomutKimlik {
				t.Fatalf("kimliği tutmayan cihaza komut gitti: %q", k)
			}
		}
	})
	t.Run("adres değişti: ARP'taki MAC ile bulunur", func(t *testing.T) {
		h := o.hedef()
		ln, _ := net.Listen("tcp", "127.0.0.1:0")
		h.Port = ln.Addr().(*net.TCPAddr).Port // kayıtlı adres artık yanıt vermiyor
		ln.Close()
		o.mu.Lock()
		o.tarama = nil
		o.arp = map[string]string{"127.0.0.1": "AA-BB-CC-00-11-22"}
		o.mu.Unlock()
		r := o.calis(protokol.TvArg{Islem: protokol.TvDurum, Hedef: h})
		if r.kod != 0 || !r.s.Cihaz.AdresDegisti || r.s.Cihaz.Port != o.d.Sunucu.Port() || !strings.Contains(r.cikti, "yeni adreste") {
			t.Fatalf("%+v %s", r, r.cikti)
		}
	})
	t.Run("adres değişti: --tara ile taramayla bulunur", func(t *testing.T) {
		h := o.hedef()
		h.Adres = "127.0.0.9" // geri döngüde başka adres: kimse dinlemiyor
		o.mu.Lock()
		o.tarama = []net.IP{net.IPv4(127, 0, 0, 1).To4()}
		o.arp = nil
		o.mu.Unlock()
		r := o.calis(protokol.TvArg{Islem: protokol.TvDurum, Hedef: h, Tara: true})
		if r.kod != 0 || !r.s.Cihaz.AdresDegisti || r.s.Cihaz.Adres != "127.0.0.1" {
			t.Fatalf("%+v %s", r, r.cikti)
		}
	})
	t.Run("kapalı ya da ağda değil: taranmaz, hızlı döner", func(t *testing.T) {
		// Kayıtlı adres yanıt vermiyor (ret ya da zaman aşımı), ARP'ta
		// başka MAC yok: adres değişmiş görünmüyor -> /24 taraması yapılmaz.
		taranan := 0
		o2 := yeniOrtam(t, sahteadb.Ayar{Onay: sahteadb.OnayKabul}, func(a *Ayar) {
			onceki := a.TaramaAdaylari
			a.TaramaAdaylari = func(n *net.IPNet, ip net.IP) []net.IP { taranan++; return onceki(n, ip) }
		})
		o2.eslestir()
		h := o2.hedef()
		h.Adres = "127.0.0.9" // geri döngüde: bağlantı reddedilir
		bas := time.Now()
		r := o2.calis(protokol.TvArg{Islem: protokol.TvDurum, Hedef: h})
		if r.hata != protokol.HataCihazUlasilamiyor || !strings.Contains(r.cikti, "kapalı ya da ağda değil") || !strings.Contains(r.cikti, "--tara") {
			t.Fatalf("%+v %s", r, r.cikti)
		}
		if taranan != 0 || time.Since(bas) > 5*time.Second {
			t.Fatalf("tarandı (%d) ya da yavaş (%v)", taranan, time.Since(bas))
		}
		// zaman aşımı (yanıt yok): ARP'taki eski kayıt televizyonun kendi MAC'i
		var cevrildi int
		o3 := yeniOrtam(t, sahteadb.Ayar{Onay: sahteadb.OnayKabul}, func(a *Ayar) {
			a.Cevirici = func(ctx context.Context, ag, adres string) (net.Conn, error) {
				cevrildi++
				<-ctx.Done()
				return nil, &net.OpError{Op: "dial", Net: ag, Err: ctx.Err()}
			}
			a.BaglanmaSuresi = 300 * time.Millisecond
			a.TaramaAdaylari = func(*net.IPNet, net.IP) []net.IP { taranan++; return nil }
			a.ArpTablosu = func() map[string]string {
				return map[string]string{"127.0.0.1": "aa-bb-cc-00-11-22", "127.0.0.7": "00-00-00-00-00-00"}
			}
		})
		bas = time.Now()
		r = o3.calis(protokol.TvArg{Islem: protokol.TvTus, Tuslar: []string{"guc"}, Hedef: o3.hedef()})
		if r.hata != protokol.HataCihazUlasilamiyor || !strings.Contains(r.cikti, "yanıt yok") || taranan != 0 || cevrildi != 1 {
			t.Fatalf("%+v çevrildi=%d tarandı=%d %s", r, cevrildi, taranan, r.cikti)
		}
		if d := time.Since(bas); d > 5*time.Second {
			t.Fatalf("yavaş: %v", d)
		}
	})
	t.Run("ret + ARP'ta televizyonun MAC'i: adb_kapali, taranmaz", func(t *testing.T) {
		h := o.hedef()
		ln, _ := net.Listen("tcp", "127.0.0.1:0")
		h.Port = ln.Addr().(*net.TCPAddr).Port
		ln.Close()
		h.Adres = "127.0.0.1"
		// ARP'taki MAC (televizyonun) kayıtlı adresi gösterir ve o adreste
		// ADB portu kapalı. Ajanın varsayılan portu da kapalı olsun ki ARP
		// adımı cihazı başka portta bulmasın.
		o4 := yeniOrtam(t, sahteadb.Ayar{Onay: sahteadb.OnayKabul}, func(a *Ayar) {
			a.Port = h.Port // kapalı port
			a.ArpTablosu = func() map[string]string { return map[string]string{"127.0.0.1": "aa:bb:cc:00:11:22"} }
		})
		r := o4.calis(protokol.TvArg{Islem: protokol.TvDurum, Hedef: h})
		if r.hata != protokol.HataAdbKapali || !strings.Contains(r.cikti, "ADB bağlantıyı reddediyor") {
			t.Fatalf("%+v %s", r, r.cikti)
		}
	})
	t.Run("ARP'ta kayıtlı adreste başka MAC: adres değişti, taranır", func(t *testing.T) {
		h := o.hedef()
		h.Adres = "127.0.0.9"
		o.mu.Lock()
		o.tarama = []net.IP{net.IPv4(127, 0, 0, 1).To4()}
		o.arp = map[string]string{"127.0.0.9": "02:99:99:99:99:99"}
		o.mu.Unlock()
		r := o.calis(protokol.TvArg{Islem: protokol.TvDurum, Hedef: h})
		if r.kod != 0 || r.s.Cihaz.Adres != "127.0.0.1" || !strings.Contains(r.cikti, "adres değişmiş görünüyor") {
			t.Fatalf("%+v %s", r, r.cikti)
		}
		o.mu.Lock()
		o.arp = nil
		o.mu.Unlock()
	})
	t.Run("MAC değişti uyarısı", func(t *testing.T) {
		h := o.hedef()
		h.Macler = []string{"11:22:33:44:55:66"}
		r := o.calis(protokol.TvArg{Islem: protokol.TvDurum, Hedef: h})
		if r.kod != 0 || !r.s.Cihaz.MacDegisti || !strings.Contains(r.s.Not, "MAC") {
			t.Fatalf("%+v", r)
		}
	})
	t.Run("başarılı bağlantıda ARP MAC'i öğrenilir", func(t *testing.T) {
		o.mu.Lock()
		o.arp = map[string]string{"127.0.0.1": "02-00-00-00-00-10"}
		o.mu.Unlock()
		r := o.calis(protokol.TvArg{Islem: protokol.TvDurum, Hedef: o.hedef()})
		o.mu.Lock()
		o.arp = nil
		o.mu.Unlock()
		if r.kod != 0 || !slices.Contains(r.s.Cihaz.Macler, "02:00:00:00:00:10") {
			t.Fatalf("%+v", r.s.Cihaz)
		}
	})
	t.Run("eşleşme kaldırıldı: yeniden pencere açılmaz, ARP'taki başka MAC'e karşın ağ taranmaz", func(t *testing.T) {
		o.d.Sunucu.YetkileriKaldir()
		n := o.d.Sunucu.AnahtarIstekleri()
		// Gercek cihaz: kayittaki MAC ile ARP'taki Wi-Fi MAC'i
		// farkli; kayitli adreste ADB acik, anahtar taninmiyor. Bu "adres
		// degisti" degildir: hemen eslesme_yok, tarama yok.
		o.mu.Lock()
		o.taranan = 0
		o.arp = map[string]string{"127.0.0.1": "02:00:00:00:00:10"}
		o.mu.Unlock()
		r := o.calis(protokol.TvArg{Islem: protokol.TvDurum, Hedef: o.hedef()})
		o.mu.Lock()
		taranan := o.taranan
		o.arp = nil
		o.mu.Unlock()
		if r.hata != protokol.HataEslesmeYok || !strings.Contains(r.cikti, "televizyon yerinde") || !strings.Contains(r.cikti, "Ağ taranmadı") || taranan != 0 {
			t.Fatalf("%+v taranan=%d %s", r, taranan, r.cikti)
		}
		if o.d.Sunucu.AnahtarIstekleri() != n {
			t.Fatal("kimlikli işlem eşleşme penceresi açtı")
		}
	})
}

func TestUyandirWol(t *testing.T) {
	o := yeniOrtam(t, sahteadb.Ayar{Onay: sahteadb.OnayKabul})
	o.eslestir()
	h := o.hedef()
	h.Adres = "127.0.0.9"
	o.mu.Lock()
	o.tarama = nil // televizyon derin uykuda: ağda yok
	o.mu.Unlock()
	r := o.calis(protokol.TvArg{Islem: protokol.TvUyandir, Hedef: h})
	if r.kod != 0 || !r.s.Wol || len(o.wol) != 1 || o.wol[0] != "aa:bb:cc:00:11:22" {
		t.Fatalf("%+v wol=%v %s", r, o.wol, r.cikti)
	}
	o.d.Kilitli(func(d *SahteCihaz) {
		if d.Basilanlar[len(d.Basilanlar)-1] != 224 {
			t.Fatal("uyandır tuşu basılmadı")
		}
	})
	// MAC bilinmiyorsa Wake-on-LAN yok
	h.Macler = nil
	o.mu.Lock()
	o.tarama = nil
	o.mu.Unlock()
	if r := o.calis(protokol.TvArg{Islem: protokol.TvUyandir, Hedef: h}); r.hata != protokol.HataCihazBulunamadi || !strings.Contains(r.cikti, "MAC") {
		t.Fatalf("%+v", r)
	}
}

func TestEkran(t *testing.T) {
	o := yeniOrtam(t, sahteadb.Ayar{Onay: sahteadb.OnayKabul})
	o.eslestir()
	r := o.calis(protokol.TvArg{Islem: protokol.TvEkran, Hedef: o.hedef()})
	if r.kod != 0 || r.s.Ekran == nil || !r.s.Ekran.SatirIci || r.s.Ekran.Bicim != protokol.BicimJPEG || r.s.Ekran.Genislik != 320 || r.s.Ekran.Yukseklik != 180 {
		t.Fatalf("%+v", r)
	}
	veri, _ := base64.StdEncoding.DecodeString(r.s.Ekran.Veri)
	if int64(len(veri)) != r.s.Ekran.Boyut || hexOzet(veri) != r.s.Ekran.Sha256 {
		t.Fatal("özet")
	}
	if _, err := jpeg.Decode(bytes.NewReader(veri)); err != nil {
		t.Fatal(err)
	}
	// saklanacak sonuçtan pikseller çıkar (Aşama 9 kuralı)
	ham, _ := json.Marshal(r.s)
	gizli, degisti := protokol.GizliAlanlariKaldir(protokol.TurTv, ham)
	if !degisti || bytes.Contains(gizli, []byte(r.s.Ekran.Veri[:32])) || !bytes.Contains(gizli, []byte(`"veri_kaldirildi":true`)) {
		t.Fatalf("gizli alan: %s", gizli)
	}
	// büyük görüntü: ölçeklenir; satır içi sınırı aşınca adres yoksa hata, varsa yüklenir
	o.d.Kilitli(func(d *SahteCihaz) { d.PNG = SahtePNG(1600, 900) })
	r = o.calis(protokol.TvArg{Islem: protokol.TvEkran, Hedef: o.hedef(), Bicim: "png", EnBuyuk: 800, SatirIciSiniri: 1024})
	if r.hata != protokol.HataGoruntuBuyuk {
		t.Fatalf("%+v", r)
	}
	var yuklenen []byte
	sunucu := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, q *http.Request) {
		yuklenen, _ = io.ReadAll(q.Body)
	}))
	defer sunucu.Close()
	r = o.calis(protokol.TvArg{Islem: protokol.TvEkran, Hedef: o.hedef(), Bicim: "png", EnBuyuk: 800, SatirIciSiniri: 1024, URL: sunucu.URL + "/yukle"})
	if r.kod != 0 || !r.s.Ekran.Yuklendi || r.s.Ekran.Genislik != 800 || r.s.Ekran.Yukseklik != 450 || hexOzet(yuklenen) != r.s.Ekran.Sha256 || r.s.Ekran.Veri != "" {
		t.Fatalf("%+v", r.s.Ekran)
	}
	o.d.Kilitli(func(d *SahteCihaz) { d.PNG = []byte("bozuk") })
	if r := o.calis(protokol.TvArg{Islem: protokol.TvEkran, Hedef: o.hedef()}); r.hata != protokol.HataTvKomut {
		t.Fatalf("%+v", r)
	}
	// korumali icerik (gercek cihazda Netflix): screencap 0 bayt
	o.d.Kilitli(func(d *SahteCihaz) { d.PNG, d.OnPlan = nil, "com.netflix.ninja" })
	r = o.calis(protokol.TvArg{Islem: protokol.TvEkran, Hedef: o.hedef()})
	if r.hata != protokol.HataKorumaliEkran || r.s == nil || r.s.OnPlan != "com.netflix.ninja" || r.s.Ekran != nil ||
		!strings.Contains(r.cikti, "(com.netflix.ninja) ekran görüntüsüne izin vermiyor (korumalı içerik)") {
		t.Fatalf("%+v %s", r, r.cikti)
	}
}

func hexOzet(b []byte) string {
	t := sha256.Sum256(b)
	return hex.EncodeToString(t[:])
}

func TestKur(t *testing.T) {
	o := yeniOrtam(t, sahteadb.Ayar{Onay: sahteadb.OnayKabul})
	o.eslestir()
	apk := append([]byte("PK\x03\x04"), bytes.Repeat([]byte("apk-icerigi "), 20000)...)
	var istek int
	ek := map[string][]byte{
		"/kodi.apk": SahteApkPaketli("org.xbmc.kodi", "kodi", sertA), "/metin.apk": SahteApk("metin", sertA),
		"/ayarlar.apk": SahteApkPaketli("com.amazon.tv.settings.v2", "ayarlar", sertA), "/iki.apk": SahteApkPaketli("com.ornek.iki", "iki", sertA),
		"/hayalet.apk": SahteApkPaketli("com.ornek.hayalet", "hayalet", sertA),
	}
	sunucu := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, q *http.Request) {
		istek++
		if v, var_ := ek[q.URL.Path]; var_ {
			_, _ = w.Write(v)
			return
		}
		if q.URL.Path == "/bozuk.apk" {
			_, _ = w.Write([]byte("<html>değil</html>"))
			return
		}
		_, _ = w.Write(apk)
	}))
	defer sunucu.Close()
	arg := func(yol string, veri []byte) protokol.TvArg {
		return protokol.TvArg{Islem: protokol.TvKur, Hedef: o.hedef(), ApkURL: sunucu.URL + yol, ApkSha256: hexOzet(veri), ApkBoyut: int64(len(veri)), ApkAd: "Yeni Uygulama.apk"}
	}
	r := o.calis(arg("/iyi.apk", apk))
	if r.kod != 0 || r.s.Paket != "com.ornek.yeni" || r.s.Guncellendi || r.s.Cikti != "Success" {
		t.Fatalf("%+v %s", r, r.cikti)
	}
	dosyalar := o.d.Sunucu.Dosyalar()
	if len(dosyalar) != 1 {
		t.Fatalf("gönderilen: %d", len(dosyalar))
	}
	for yol, v := range dosyalar {
		if !uzakApkDeseni.MatchString(yol) || !bytes.Equal(v, apk) {
			t.Fatalf("uzak yol %q", yol)
		}
	}
	o.d.Kilitli(func(d *SahteCihaz) {
		if len(d.Silinenler) != 1 || d.Silinenler[0] != d.Kurulanlar[0] {
			t.Fatalf("geçici APK cihazda silinmedi: %v", d.Silinenler)
		}
	})
	if l, _ := os.ReadDir(filepath.Join(o.veri, geciciKlasor)); len(l) != 0 {
		t.Fatalf("ajanda geçici APK kaldı: %v", l)
	}
	// Var olan uygulamanin uzerine kurulum: sonradan kurulanlar listesi
	// degismez; paket adi APK'nin ikili manifestinden okunur ve televizyonda
	// dogrulanir (listede: guncellendi; listede yok ama pm path var: sistem
	// uygulamasinin guncellemesi). Okunamazsa ya da dogrulanamazsa ad bos.
	o.d.Kilitli(func(d *SahteCihaz) { d.YeniPaket = "" })
	for _, d := range []struct {
		yol, paket  string
		guncellendi bool
	}{{"/kodi.apk", "org.xbmc.kodi", true}, {"/ayarlar.apk", "com.amazon.tv.settings.v2", true}, {"/metin.apk", "", false}, {"/hayalet.apk", "", false}} {
		if r = o.calis(arg(d.yol, ek[d.yol])); r.kod != 0 || r.s.Paket != d.paket || r.s.Guncellendi != d.guncellendi || r.s.Cikti != "Success" {
			t.Fatalf("%s: %+v %s", d.yol, r.s, r.cikti)
		}
	}
	// yeni kurulum, manifest okunuyor: kuruldu
	o.d.Kilitli(func(d *SahteCihaz) { d.YeniPaket = "com.ornek.iki" })
	if r = o.calis(arg("/iki.apk", ek["/iki.apk"])); r.kod != 0 || r.s.Paket != "com.ornek.iki" || r.s.Guncellendi {
		t.Fatalf("yeni (manifestli): %+v %s", r.s, r.cikti)
	}
	o.d.Kilitli(func(d *SahteCihaz) { d.YeniPaket = "com.ornek.yeni" })
	n := len(o.d.Sunucu.Dosyalar())
	// özet tutmuyor: gönderilmez
	kotu := arg("/iyi.apk", apk)
	kotu.ApkSha256 = strings.Repeat("0", 64)
	if r := o.calis(kotu); r.hata != protokol.HataOzetUyusmuyor {
		t.Fatalf("%+v", r)
	}
	// zip değil
	bozuk := []byte("<html>değil</html>")
	if r := o.calis(arg("/bozuk.apk", bozuk)); r.hata != protokol.HataApkGecersiz {
		t.Fatalf("%+v", r)
	}
	if len(o.d.Sunucu.Dosyalar()) != n {
		t.Fatal("doğrulanamayan APK televizyona gönderildi")
	}
	// pm Failure
	o.d.Kilitli(func(d *SahteCihaz) { d.KurYaniti = "Failure [INSTALL_FAILED_VERSION_DOWNGRADE]" })
	if r := o.calis(arg("/iyi.apk", apk)); r.hata != protokol.HataKurulumBasarisiz || !strings.Contains(r.cikti, "VERSION_DOWNGRADE") {
		t.Fatalf("%+v", r)
	}
	// argüman denetimi bağlanmadan
	b0 := o.d.Sunucu.Baglantilar()
	for _, a := range []protokol.TvArg{
		{Islem: protokol.TvKur, Hedef: o.hedef()},
		{Islem: protokol.TvKur, Hedef: o.hedef(), ApkURL: "file:///etc/passwd", ApkSha256: hexOzet(apk), ApkBoyut: 10, ApkAd: "a.apk"},
		{Islem: protokol.TvKur, Hedef: o.hedef(), ApkURL: sunucu.URL, ApkSha256: hexOzet(apk), ApkBoyut: protokol.TvEnCokApk + 1, ApkAd: "a.apk"},
		{Islem: protokol.TvKur, Hedef: o.hedef(), ApkURL: sunucu.URL, ApkSha256: hexOzet(apk), ApkBoyut: 10, ApkAd: "a.exe"},
	} {
		if r := o.calis(a); r.kod != -1 {
			t.Fatalf("%+v", r)
		}
	}
	if o.d.Sunucu.Baglantilar() != b0 {
		t.Fatal("geçersiz kur isteği televizyona bağlandı")
	}
}

func TestKurParcali(t *testing.T) {
	o := yeniOrtam(t, sahteadb.Ayar{Onay: sahteadb.OnayKabul})
	o.eslestir()
	dosyalar := map[string][]byte{}
	sunucu := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, q *http.Request) { _, _ = w.Write(dosyalar[q.URL.Path]) }))
	defer sunucu.Close()
	kur := func(ad string, veri []byte, degistir ...func(*protokol.TvArg)) sonuc {
		t.Helper()
		dosyalar["/"+ad] = veri
		a := protokol.TvArg{Islem: protokol.TvKur, Hedef: o.hedef(), ApkURL: sunucu.URL + "/" + ad, ApkSha256: hexOzet(veri), ApkBoyut: int64(len(veri)), ApkAd: ad}
		for _, f := range degistir {
			f(&a)
		}
		return o.calis(a)
	}
	gonderilen := func() int { return len(o.d.Sunucu.Dosyalar()) }
	oturumSayisi := func() (n, iptal int) {
		o.d.Kilitli(func(d *SahteCihaz) { n, iptal = len(d.Oturumlar), len(d.Iptaller) })
		return
	}
	temiz := func() {
		t.Helper()
		if l, _ := os.ReadDir(filepath.Join(o.veri, geciciKlasor)); len(l) != 0 {
			t.Fatalf("ajanda geçici dosya kaldı: %v", l)
		}
		o.d.Kilitli(func(d *SahteCihaz) {
			gonder := map[string]bool{}
			for y := range d.Sunucu.Dosyalar() {
				gonder[y] = true
			}
			for _, y := range d.Silinenler {
				delete(gonder, y)
			}
			if len(gonder) != 0 {
				t.Fatalf("televizyonda geçici dosya kaldı: %v", gonder)
			}
		})
	}
	ozetA := hexOzet(sertA)
	apkm := SahtePaket(apkmGirdileri())

	// 1. GeForce NOW benzeri .apkm: 32 bit, xhdpi, tr + en; tek oturum; imza bildirildi.
	r := kur("GeForce NOW.apkm", apkm)
	if r.kod != 0 || r.s.Paket != "com.ornek.yeni" || r.s.Cikti != "Success" || r.s.Imza != ozetA || r.s.ImzaOkunamadi != "" {
		t.Fatalf("%+v\n%s", r, r.cikti)
	}
	bek := "base.apk,split_config.armeabi_v7a.apk,split_config.xhdpi.apk,split_config.tr.apk,split_config.en.apk"
	if strings.Join(r.s.Parcalar, ",") != bek || strings.Join(r.s.Atlanan, ",") != "split_config.astc.apk,split_ozellik_modulu.apk" {
		t.Fatalf("parçalar: %v atlanan: %v", r.s.Parcalar, r.s.Atlanan)
	}
	o.d.Kilitli(func(d *SahteCihaz) {
		if len(d.Oturumlar) != 1 || strings.Join(d.Oturumlar[0], ",") != bek || len(d.Iptaller) != 0 || len(d.Kurulanlar) != 0 {
			t.Fatalf("oturum: %v iptal %v tek kurulum %v", d.Oturumlar, d.Iptaller, d.Kurulanlar)
		}
		if len(d.Silinenler) != 5 {
			t.Fatalf("silinen: %v", d.Silinenler)
		}
	})
	if gonderilen() != 5 || !strings.Contains(r.cikti, "5 seçildi") || !strings.Contains(r.cikti, "parça 5/5 televizyona gönderiliyor") || !strings.Contains(r.cikti, ozetA) {
		t.Fatalf("gönderilen %d\n%s", gonderilen(), r.cikti)
	}
	for yol, v := range o.d.Sunucu.Dosyalar() {
		if !uzakApkDeseni.MatchString(yol) || !bytes.HasPrefix(v, []byte("PK\x03\x04")) {
			t.Fatalf("uzak yol %q", yol)
		}
	}
	temiz()

	// 2. --imza (iki noktalı büyük harf bile) tutuyor; --diller hepsi
	r = kur("p.apkm", apkm, func(a *protokol.TvArg) { a.Imza, a.Diller = strings.ToUpper(ozetA), []string{protokol.TvDillerHepsi} })
	if r.kod != 0 || len(r.s.Parcalar) != 7 || r.s.Imza != ozetA {
		t.Fatalf("hepsi: %+v\n%s", r, r.cikti)
	}
	temiz()

	// 3. aynı paket yeniden (güncelleme): liste değişmez, ad ana APK'nin manifestinden
	guncel := apkmGirdileri()
	guncel["base.apk"] = SahteApkPaketli("com.ornek.yeni", "base", sertA)
	if r = kur("guncel.apkm", SahtePaket(guncel)); r.kod != 0 || r.s.Paket != "com.ornek.yeni" || !r.s.Guncellendi || len(r.s.Parcalar) != 5 {
		t.Fatalf("güncelleme: %+v\n%s", r.s, r.cikti)
	}
	temiz()

	// Hiçbir şey göndermeden reddedilenler: televizyona dosya gitmez, oturum açılmaz.
	reddet := func(ad string, veri []byte, kod string, ileti string, degistir ...func(*protokol.TvArg)) sonuc {
		t.Helper()
		n, k := gonderilen(), o.komutSayisi()
		oturum, _ := oturumSayisi()
		r := kur(ad, veri, degistir...)
		if r.kod != -1 || r.hata != kod || !strings.Contains(r.cikti, ileti) {
			t.Fatalf("%s: beklenen %s %q, gelen %+v\n%s", ad, kod, ileti, r, r.cikti)
		}
		if gonderilen() != n {
			t.Fatalf("%s: reddedilen paket televizyona gönderildi", ad)
		}
		for _, x := range o.d.Sunucu.Komutlar()[k:] {
			if strings.Contains(x, "pm install") {
				t.Fatalf("%s: reddedilen pakette kurulum komutu: %q", ad, x)
			}
		}
		if s, _ := oturumSayisi(); s != oturum {
			t.Fatal("oturum")
		}
		temiz()
		return r
	}
	ozetB := hexOzet(sertB)
	r = reddet("yanlis.apkm", apkm, protokol.HataImzaUyusmuyor, "beklenenle tutmuyor (paket "+ozetA, func(a *protokol.TvArg) { a.Imza = ozetB })
	if r.s == nil || r.s.Imza != ozetA {
		t.Fatalf("imza sonucu: %+v", r.s)
	}
	// parçalardan biri başka sertifikayla: --imza olmadan da kurulmaz
	karisik := apkmGirdileri()
	karisik["split_config.tr.apk"] = SahteApk("tr", sertB)
	reddet("karisik.apkm", SahtePaket(karisik), protokol.HataImzaUyusmuyor, "parçaların imza sertifikaları aynı değil")
	// yalnız v1 imzalı parçalar: --imza ile kurulmaz, onsuz kurulur ("okunamadı")
	v1 := map[string][]byte{"base.apk": SahteApk("base", nil), "split_config.armeabi_v7a.apk": SahteApk("abi", nil)}
	reddet("v1.apkm", SahtePaket(v1), protokol.HataImzaUyusmuyor, "imza sertifikası okunamadı", func(a *protokol.TvArg) { a.Imza = ozetA })
	if r = kur("v1.apkm", SahtePaket(v1)); r.kod != 0 || r.s.Imza != "" || !strings.Contains(r.s.ImzaOkunamadi, "v1") {
		t.Fatalf("v1 imzasız --imza: %+v", r.s)
	}
	temiz()
	// 64 bit paket, 32 bit televizyon
	yalniz64 := apkmGirdileri()
	delete(yalniz64, "split_config.armeabi_v7a.apk")
	reddet("64.apkm", SahtePaket(yalniz64), protokol.HataIslemciUyumsuz, "paket bu cihazın işlemcisi için parça içermiyor (cihaz armeabi-v7a, armeabi; pakette arm64_v8a)")
	// ne APK ne parçalı paket; bundletool .apks
	reddet("bos.apkm", SahtePaket(map[string][]byte{"info.json": []byte("{}")}), protokol.HataApkGecersiz, "ne APK")
	reddet("bt.apks", SahtePaket(map[string][]byte{"toc.pb": []byte("t"), "splits/base-master.apk": SahteApk("b", sertA)}), protokol.HataApkGecersiz, "bundletool")
	// güvenlik: tırnaklı parça adı, yinelenen ad
	reddet("tirnak.apkm", SahtePaket(map[string][]byte{"base.apk": SahteApk("b", sertA), "x';reboot;'.apk": SahteApk("x", sertA)}), protokol.HataApkGecersiz, "parça adı geçersiz")

	// XAPK: ana APK paket adlı, config.<x>.apk parçaları, OBB kurulmaz
	xapk := SahtePaket(map[string][]byte{"com.ornek.yeni.apk": SahteApk("ana", sertA), "config.armeabi_v7a.apk": SahteApk("abi", sertA), "config.xhdpi.apk": SahteApk("dpi", sertA),
		"config.en.apk": SahteApk("en", sertA), "icon.png": []byte("png"), "Android/obb/com.ornek.yeni/main.1.com.ornek.yeni.obb": []byte("obb"),
		"manifest.json": []byte(`{"package_name":"com.ornek.yeni","split_apks":[{"file":"com.ornek.yeni.apk","id":"base"}]}`)})
	if r = kur("Uygulama.xapk", xapk); r.kod != 0 || strings.Join(r.s.Parcalar, ",") != "com.ornek.yeni.apk,config.armeabi_v7a.apk,config.xhdpi.apk,config.en.apk" || !strings.Contains(r.s.Not, "OBB") {
		t.Fatalf("xapk: %+v\n%s", r.s, r.cikti)
	}
	temiz()

	// Kurulum hataları: oturum bırakılır, geçici dosyalar silinir, Türkçe ileti + ham satır.
	gercek := "Failure [INSTALL_FAILED_OLDER_SDK: Failed parse during installPackageLI: /data/app/vmdl531217093.tmp/base.apk (at Binary XML file line #17): Requires newer sdk version #32 (current version is #30)]"
	birakma := func() int {
		n := 0
		for _, k := range o.d.Sunucu.Komutlar() {
			if strings.HasPrefix(k, "shell: pm install-abandon ") {
				n++
			}
		}
		return n
	}
	o.d.Kilitli(func(d *SahteCihaz) { d.KurYaniti = gercek })
	_, iptal := oturumSayisi()
	r = kur("yeni-android.apkm", apkm)
	if r.hata != protokol.HataKurulumBasarisiz || r.s.Cikti != gercek || !strings.Contains(r.cikti, "paket daha yeni bir Android istiyor (cihaz SDK 30)") || len(r.s.Parcalar) != 5 {
		t.Fatalf("commit hatası: %+v\n%s", r, r.cikti)
	}
	// Başarısız commit oturumu kapatır (gerçek pm gibi); bırakma yine denenir, zararsızdır.
	if birakma() != 1 {
		t.Fatal("başarısız commit'ten sonra oturum bırakılmadı")
	}
	temiz()
	o.d.Kilitli(func(d *SahteCihaz) { d.KurYaniti, d.ParcaYaniti = "", "Failure [INSTALL_FAILED_INSUFFICIENT_STORAGE]" })
	r = kur("yer.apkm", apkm)
	if r.hata != protokol.HataKurulumBasarisiz || !strings.Contains(r.cikti, "base.apk kuruluma eklenemedi: televizyonda yeterli boş yer yok") {
		t.Fatalf("yazma hatası: %+v\n%s", r, r.cikti)
	}
	if _, i := oturumSayisi(); i != iptal+1 || birakma() != 2 {
		t.Fatal("yazma hatasında oturum bırakılmadı")
	}
	temiz()
	o.d.Kilitli(func(d *SahteCihaz) { d.ParcaYaniti = "" })

	// Tek APK: bugünkü yol (pm install -r), imza okunur ve denetlenir.
	tek := SahteApk("tek", sertA)
	if r = kur("tek.apk", tek); r.kod != 0 || r.s.Imza != ozetA || len(r.s.Parcalar) != 0 {
		t.Fatalf("tek APK: %+v\n%s", r.s, r.cikti)
	}
	o.d.Kilitli(func(d *SahteCihaz) {
		if len(d.Kurulanlar) != 1 {
			t.Fatalf("tek APK pm install ile kurulmalı: %v", d.Kurulanlar)
		}
	})
	temiz()
	reddet("tek-yanlis.apk", tek, protokol.HataImzaUyusmuyor, "beklenenle tutmuyor", func(a *protokol.TvArg) { a.Imza = ozetB })
	// parçalı paket .apk adıyla gelse de içeriğe bakılır
	if r = kur("aslinda-paket.apk", apkm); r.kod != 0 || len(r.s.Parcalar) != 5 {
		t.Fatalf("içerik: %+v", r.s)
	}
	temiz()
	o.d.Kilitli(func(d *SahteCihaz) { d.KurYaniti = gercek })
	if r = kur("tek-eski.apk", tek); r.hata != protokol.HataKurulumBasarisiz || !strings.Contains(r.cikti, "(cihaz SDK 30)") || r.s.Cikti != gercek {
		t.Fatalf("tek APK hata iletisi: %+v\n%s", r, r.cikti)
	}
	o.d.Kilitli(func(d *SahteCihaz) { d.KurYaniti = "" })
	temiz()

	// argüman denetimi bağlanmadan
	b0 := o.d.Sunucu.Baglantilar()
	for _, f := range []func(*protokol.TvArg){
		func(a *protokol.TvArg) { a.Imza = "12345" },
		func(a *protokol.TvArg) { a.Diller = []string{"türkçe"} },
		func(a *protokol.TvArg) { a.Diller = []string{"hepsi", "tr"} },
		func(a *protokol.TvArg) { a.ApkAd = "paket.zip" },
	} {
		if r := kur("x.apkm", apkm, f); r.kod != -1 {
			t.Fatalf("%+v", r)
		}
	}
	if o.d.Sunucu.Baglantilar() != b0 {
		t.Fatal("geçersiz kur isteği televizyona bağlandı")
	}
	o.d.Kilitli(func(d *SahteCihaz) {
		if len(d.Bilinmeyen) != 0 {
			t.Fatalf("cihaz tanımadığı komut aldı: %q", d.Bilinmeyen)
		}
	})
}

func TestBul(t *testing.T) {
	o := yeniOrtam(t, sahteadb.Ayar{Onay: sahteadb.OnayKabul})
	r := o.calis(protokol.TvArg{Islem: protokol.TvBul, SureMs: 800})
	if r.kod != 0 || len(r.s.Bulunanlar) != 1 {
		t.Fatalf("%+v", r)
	}
	b := r.s.Bulunanlar[0]
	if b.Adres != "127.0.0.1" || b.Adb != protokol.TvAdbEslesmemis || b.Seri != "" || strings.Join(b.Kaynaklar, ",") != "adb" || len(r.s.Aglar) != 1 {
		t.Fatalf("%+v", b)
	}
	if o.d.Sunucu.AnahtarIstekleri() != 0 {
		t.Fatal("bul eşleşme penceresi açmamalı")
	}
	o.eslestir()
	r = o.calis(protokol.TvArg{Islem: protokol.TvBul, SureMs: 800})
	if b = r.s.Bulunanlar[0]; b.Adb != protokol.TvAdbYetkili || b.Seri != sahteSeri || b.Model != "AFTKA002" {
		t.Fatalf("%+v", b)
	}
	// özel ağı olmayan ajan taramaz
	o2 := yeniOrtam(t, sahteadb.Ayar{}, func(a *Ayar) {
		a.Arayuzler = func() []protokol.AgArayuzu {
			return []protokol.AgArayuzu{{Ad: "eth0", Mac: "02:00:00:00:00:02", IP: "203.0.113.189", CIDR: "203.0.113.184/29"}}
		}
		a.TaramaAdaylari = nil
	})
	r = o2.calis(protokol.TvArg{Islem: protokol.TvBul, SureMs: 300})
	if r.kod != 0 || len(r.s.Bulunanlar) != 0 || len(r.s.Aglar) != 0 || r.s.Not == "" {
		t.Fatalf("genel ağ taranmamalı: %+v", r.s)
	}
}

func TestTaramaAdaylari(t *testing.T) {
	ag := func(s string) *net.IPNet { _, n, _ := net.ParseCIDR(s); return n }
	l := taramaAdaylari(ag("192.168.1.0/24"), net.ParseIP("192.168.1.20").To4())
	if len(l) != 253 || l[0].String() != "192.168.1.1" || l[len(l)-1].String() != "192.168.1.254" {
		t.Fatalf("/24: %d %v", len(l), l[:2])
	}
	for _, x := range l {
		if x.String() == "192.168.1.20" {
			t.Fatal("ajanın kendisi yoklanmamalı")
		}
	}
	l = taramaAdaylari(ag("10.0.0.0/8"), net.ParseIP("10.20.30.40").To4())
	if len(l) != 253 || l[0].String() != "10.20.30.1" {
		t.Fatalf("/8 yalnız kendi /24'ü: %d %v", len(l), l[0])
	}
	l = taramaAdaylari(ag("192.168.1.8/30"), net.ParseIP("192.168.1.9").To4())
	if len(l) != 1 || l[0].String() != "192.168.1.10" {
		t.Fatalf("/30: %v", l)
	}
	if len(taramaAdaylari(ag("192.168.1.8/31"), net.ParseIP("192.168.1.9").To4())) != 0 {
		t.Fatal("/31")
	}
}

func TestYerelAglar(t *testing.T) {
	tv := Yeni(Ayar{Arayuzler: func() []protokol.AgArayuzu {
		return []protokol.AgArayuzu{
			{Ad: "eth0", IP: "203.0.113.189", CIDR: "203.0.113.184/29"},
			{Ad: "wlan0", IP: "192.168.1.20", CIDR: "192.168.1.0/24"},
			{Ad: "bozuk", IP: "x", CIDR: "y"},
			{Ad: "tutarsiz", IP: "10.0.0.5", CIDR: "192.168.9.0/24"},
			{Ad: "wlan0", IP: "192.168.1.20", CIDR: "192.168.1.0/24"},
		}
	}})
	l := tv.yerelAglar()
	if len(l) != 1 || l[0].cidr != "192.168.1.0/24" {
		t.Fatalf("%+v", l)
	}
}

func TestDNS(t *testing.T) {
	q := dnsSorusu(mdnsAdi)
	if binary.BigEndian.Uint16(q[4:]) != 1 || binary.BigEndian.Uint16(q[len(q)-2:]) != dnsIN|dnsQU {
		t.Fatalf("soru: % x", q)
	}
	// yanıt: soru + PTR (sıkıştırılmış ad) + TXT + A
	m := append([]byte(nil), q...)
	binary.BigEndian.PutUint16(m[2:], 0x8400)
	binary.BigEndian.PutUint16(m[6:], 3)
	adKonum := 12
	kayit := func(ad []byte, tur uint16, veri []byte) {
		m = append(m, ad...)
		m = binary.BigEndian.AppendUint16(m, tur)
		m = binary.BigEndian.AppendUint16(m, 1)
		m = binary.BigEndian.AppendUint32(m, 120)
		m = binary.BigEndian.AppendUint16(m, uint16(len(veri)))
		m = append(m, veri...)
	}
	isaret := []byte{0xc0, byte(adKonum)}
	ornek := append([]byte{7}, "amzn-tv"...)
	ornek = append(ornek, isaret...)
	ornekKonum := len(m) + 12 // PTR'nin verisi başlığın arkasında
	kayit(isaret, dnsPTR, ornek)
	kayit([]byte{0xc0, byte(ornekKonum)}, dnsTXT, append([]byte{8}, "n=Salon\x01"...))
	kayit([]byte{0xc0, byte(ornekKonum)}, dnsA, []byte{192, 168, 1, 50})
	l, err := dnsCoz(m)
	if err != nil || len(l) != 3 {
		t.Fatalf("%v %d", err, len(l))
	}
	if l[0].ad != mdnsAdi || l[0].ptr != "amzn-tv."+mdnsAdi || l[1].txt[0] != "n=Salon\x01" || l[2].ip.String() != "192.168.1.50" {
		t.Fatalf("%+v", l)
	}
	// döngüye giren sıkıştırma reddedilir
	dongu := append([]byte(nil), m[:12]...)
	binary.BigEndian.PutUint16(dongu[4:], 1)
	dongu = append(dongu, 0xc0, 12)
	if _, err := dnsCoz(dongu); err == nil {
		t.Fatal("döngü")
	}
	if _, err := dnsCoz([]byte{1, 2, 3}); err == nil {
		t.Fatal("kısa")
	}
}
