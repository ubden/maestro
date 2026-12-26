package merkez

import (
	"net"
	"regexp"
	"strings"
	"testing"
	"time"

	"github.com/ubden/maestro/protokol"
	"github.com/ubden/maestro/sunucu/s3"
)

func kb(b bool) *bool { return &b }

func TestCidrVeYayin(t *testing.T) {
	denemeler := []struct{ girdi, kanon, yayin string }{
		{"192.168.1.20/24", "192.168.1.0/24", "192.168.1.255"},
		{" 10.1.2.3/16 ", "10.1.0.0/16", "10.1.255.255"},
		{"172.16.5.130/25", "172.16.5.128/25", "172.16.5.255"},
		{"100.64.0.3/32", "100.64.0.3/32", ""},
		{"10.0.0.4/31", "10.0.0.4/31", ""},
		{"0.0.0.0/0", "0.0.0.0/0", "255.255.255.255"},
	}
	for _, d := range denemeler {
		c, ag, ok := cidrDuzle(d.girdi)
		if !ok || c != d.kanon {
			t.Fatalf("cidrDuzle(%q) = %q %v", d.girdi, c, ok)
		}
		if y := yonluYayin(ag); y != d.yayin {
			t.Errorf("yonluYayin(%s) = %q, beklenen %q", c, y, d.yayin)
		}
	}
	for _, kotu := range []string{"", "192.168.1.1", "fe80::1/64", "300.1.1.1/24"} {
		if _, _, ok := cidrDuzle(kotu); ok {
			t.Errorf("%q reddedilmeliydi", kotu)
		}
	}
}

func ajan(id, ad string, kartlar ...protokol.AgArayuzu) *AjanKaydi {
	return &AjanKaydi{ID: id, Ad: ad, Durum: protokol.DurumEtkin, Bilgi: protokol.Bilgi{Ag: kartlar}}
}

func kart(ad, mac, cidr string, kablolu *bool) protokol.AgArayuzu {
	ip, _, _ := net.ParseCIDR(cidr)
	return protokol.AgArayuzu{Ad: ad, Mac: mac, IP: ip.String(), CIDR: cidr, Kablolu: kablolu}
}

func TestUyandirmaPlaniSecimi(t *testing.T) {
	hedef := []protokol.AgArayuzu{
		kart("Wi-Fi", "02:00:00:00:00:02", "10.9.0.5/24", kb(false)),
		kart("Ethernet", "02:00:00:00:00:01", "192.168.50.20/24", kb(true)),
		kart("Ethernet 2", "02:00:00:00:00:03", "192.168.50.21/24", kb(true)),
		kart("Sanal", "02:00:00:00:00:09", "fe80::1/64", nil), // IPv6: yok sayilir
	}
	pi := ajan("aj_pi", "Pi", kart("eth0", "02:00:00:00:00:10", "192.168.50.2/24", kb(true)))
	piWifi := ajan("aj_pw", "Ahududu", kart("wlan0", "02:00:00:00:00:11", "192.168.50.3/24", kb(false)))
	laptop := ajan("aj_lp", "Laptop", kart("Wi-Fi", "02:00:00:00:00:12", "10.9.0.7/24", kb(false)))
	ofis := ajan("aj_of", "Ofis", kart("eth0", "02:00:00:00:00:13", "172.16.0.4/24", kb(true)))

	// Kablolu ag once; o agdaki adaylardan kablolu karti olan once.
	p, h := uyandirmaPlaniKur("Ev PC", hedef, []*AjanKaydi{laptop, piWifi, pi, ofis}, "")
	if h != nil {
		t.Fatal(h.ileti)
	}
	if p.uzerinden.ID != "aj_pi" || p.cidr != "192.168.50.0/24" || p.yayin != "192.168.50.255" {
		t.Fatalf("Pi secilmeliydi: %s %s %s", p.uzerinden.Ad, p.cidr, p.yayin)
	}
	if strings.Join(p.macler, ",") != "02:00:00:00:00:01,02:00:00:00:00:03" || !p.kablolu["02:00:00:00:00:01"] {
		t.Fatalf("o agdaki butun MAC'ler (kablolular once): %v", p.macler)
	}
	// Kablolu agda aday yoksa kablosuz aga duser.
	p, h = uyandirmaPlaniKur("Ev PC", hedef, []*AjanKaydi{laptop, ofis}, "")
	if h != nil || p.uzerinden.ID != "aj_lp" || p.cidr != "10.9.0.0/24" || p.yayin != "10.9.0.255" || strings.Join(p.macler, ",") != "02:00:00:00:00:02" {
		t.Fatalf("Laptop secilmeliydi: %#v %v", p, h)
	}
	// Ag zorunlu tutulursa yalniz o ag.
	p, h = uyandirmaPlaniKur("Ev PC", hedef, []*AjanKaydi{laptop, pi}, "10.9.0.0/24")
	if h != nil || p.uzerinden.ID != "aj_lp" {
		t.Fatalf("--ag ile Laptop secilmeliydi: %#v %v", p, h)
	}
	// Ortak ag yok: aciklama hedefin aglarini ve cevrimici ajanlarin aglarini sayar.
	_, h = uyandirmaPlaniKur("Ev PC", hedef, []*AjanKaydi{ofis}, "")
	if h == nil || h.kod != protokol.HataOrtakAgYok ||
		!strings.Contains(h.ileti, "Hedefin ağları: 10.9.0.0/24 (Wi-Fi, kablosuz), 192.168.50.0/24 (Ethernet, kablolu)") ||
		!strings.Contains(h.ileti, "Çevrimiçi ajanlar: Ofis: 172.16.0.0/24 (eth0, kablolu).") {
		t.Fatalf("ortak ag yok aciklamasi: %#v", h)
	}
	_, h = uyandirmaPlaniKur("Ev PC", hedef, nil, "")
	if h == nil || !strings.Contains(h.ileti, "Çevrimiçi başka ajan yok.") {
		t.Fatalf("aday yokken: %#v", h)
	}
	_, h = uyandirmaPlaniKur("Bos", nil, []*AjanKaydi{pi}, "")
	if h == nil || !strings.Contains(h.ileti, "hiç IPv4 ağı") {
		t.Fatalf("agsiz hedef: %#v", h)
	}
	_, h = uyandirmaPlaniKur("Ev PC", hedef, []*AjanKaydi{pi}, "172.16.0.0/24")
	if h == nil || !strings.Contains(h.ileti, "172.16.0.0/24 ağında bilinen MAC yok") {
		t.Fatalf("zorunlu agda MAC yok: %#v", h)
	}
	// Ham MAC + --ag.
	p, h = uyandirmaPlaniKur("02:00:00:00:00:aa", []protokol.AgArayuzu{{Ad: "MAC", Mac: "02-00-00-00-00-AA", CIDR: "172.16.0.0/24"}}, []*AjanKaydi{pi, ofis}, "172.16.0.0/24")
	if h != nil || p.uzerinden.ID != "aj_of" || p.yayin != "172.16.0.255" || p.macler[0] != "02:00:00:00:00:aa" {
		t.Fatalf("ham MAC: %#v %v", p, h)
	}
	// Ayni kosulda alfabetik ilk aday.
	p, _ = uyandirmaPlaniKur("Ev PC", hedef, []*AjanKaydi{ajan("aj_z", "Zeytin", kart("eth0", "02:00:00:00:00:20", "192.168.50.9/24", kb(true))), pi}, "")
	if p.uzerinden.ID != "aj_pi" {
		t.Fatalf("esitlikte alfabetik sira: %s", p.uzerinden.Ad)
	}
}

func TestMutlakYolMu(t *testing.T) {
	denemeler := []struct {
		os, yol string
		sonuc   bool
	}{
		{"windows", `C:\Users\deniz\a.pdf`, true},
		{"windows", `c:/Users/a.pdf`, true},
		{"windows", `\\sunucu\pay\a.pdf`, true},
		{"windows", `/home/a.pdf`, false},
		{"windows", `rapor`, false},
		{"windows", `C:rapor`, false},
		{"linux", `/home/deniz/a.pdf`, true},
		{"linux", `C:\a.pdf`, false},
		{"linux", `*.pdf`, false},
		{"", `/a`, true},
		{"", `D:\a`, true},
		{"", `a`, false},
	}
	for _, d := range denemeler {
		if got := mutlakYolMu(d.os, d.yol); got != d.sonuc {
			t.Errorf("mutlakYolMu(%q, %q) = %v", d.os, d.yol, got)
		}
	}
}

func TestParcaBoyutuSec(t *testing.T) {
	if parcaBoyutuSec(100<<20, 0) != 16<<20 {
		t.Fatal("kucuk dosyada 16 MiB")
	}
	ps := parcaBoyutuSec(100<<30, 0) // 100 GiB
	if (int64(100<<30)+ps-1)/ps > enCokParca || ps < 16<<20 {
		t.Fatalf("100 GiB icin parca boyutu %d", ps)
	}
	if parcaBoyutuSec(1<<40, 0) > enBuyukParca {
		t.Fatal("parca 5 GiB'i asmamali")
	}
	if parcaBoyutuSec(1000, 300) != 300 {
		t.Fatal("ayar verilmisse o kullanilmali")
	}
}

func TestAnahtarUret(t *testing.T) {
	ist, err := s3.Yeni(s3.Ayar{Adres: "https://s3.ornek", Bolge: "bolge-1", Kova: "k", Onek: "aktarim/", Kimlik: s3.Kimlik{Erisim: "a", Gizli: "b"}})
	if err != nil {
		t.Fatal(err)
	}
	s := yeniSaat()
	m := sinamaMerkezi(t, func(a *Ayar) { a.S3 = ist; a.Simdi = s.simdi; a.TemizlikAraligi = -1 })
	desen := regexp.MustCompile(`^aktarim/2026-11-29/[0-9a-f]{16}/(.+)$`)
	gorulen := map[string]bool{}
	for ad, beklenen := range map[string]string{
		"Rapor Ağustos.pdf":         "Rapor Ağustos.pdf",
		`C:\Users\x\gizli/../a.txt`: "C__Users_x_gizli_.._a.txt",
	} {
		a, err := m.anahtarUret(ad)
		if err != nil {
			t.Fatal(err)
		}
		e := desen.FindStringSubmatch(a)
		if e == nil || e[1] != beklenen || gorulen[a] {
			t.Fatalf("anahtar bicimi yanlis: %q", a)
		}
		gorulen[a] = true
	}
	// Nesne tanimi 24 saat gecerli.
	n := m.nesneKaydet("aktarim/2026-11-29/0011223344556677/a.txt", "a.txt", 3, "ozet", "aj_1")
	if n.Ref != "s3://k/aktarim/2026-11-29/0011223344556677/a.txt" || n.SonGecerlilik.Sub(n.Olusturma) != 24*time.Hour {
		t.Fatalf("nesne: %#v", n)
	}
	if b := m.nesneBilgisi(n.Anahtar); b.Sha256 != "ozet" || b.Boyut != 3 || b.Kaynak != "aj_1" {
		t.Fatalf("dizinden okunamadi: %#v", b)
	}
	if b := m.nesneBilgisi("aktarim/x/y/bilinmeyen.bin"); b.Ad != "bilinmeyen.bin" || b.Sha256 != "" {
		t.Fatalf("dizinde olmayan: %#v", b)
	}
	// Dizin yeniden acilinca korunur.
	m2 := sinamaMerkezi(t, func(a *Ayar) { a.VeriDizini = m.ayar.VeriDizini; a.S3 = ist; a.TemizlikAraligi = -1 })
	if b := m2.nesneBilgisi(n.Anahtar); b.Sha256 != "ozet" {
		t.Fatal("aktarim dizini diske yazilmamis")
	}
}

func TestDosyaUclariS3Yok(t *testing.T) {
	m := sinamaMerkezi(t)
	for _, u := range []struct {
		yol   string
		govde any
	}{
		{"/yerel/dosya/al", protokol.DosyaAlIstegi{Ajan: "x", Yol: "a"}},
		{"/yerel/dosya/gonder", protokol.DosyaGonderIstegi{Ajan: "x", Ref: "s3://k/aktarim/a"}},
		{"/yerel/dosya/aktar", protokol.DosyaAktarIstegi{Kaynak: "x", Hedef: "y", Yol: "a"}},
		{"/yerel/dosya/indir-pi", protokol.DosyaIndirPiIstegi{Ref: "s3://k/aktarim/a", Yol: "/tmp"}},
		{"/yerel/dosya/temizle", nil},
	} {
		w := istekYap(m, "POST", u.yol, u.govde, m.yerelBaslik(), "")
		if u.yol == "/yerel/dosya/indir-pi" && w.Code == 400 {
			continue // Windows'ta "/tmp" mutlak sayilmaz; istek gecersiz bulunur
		}
		if w.Code != 503 || hataKodu(t, w) != protokol.HataS3Yok {
			t.Errorf("%s: 503 s3_yok beklenirdi: %d %s", u.yol, w.Code, w.Body)
		}
	}
	// Bozuk istekler S3'e bakilmadan 400 alir.
	if w := istekYap(m, "POST", "/yerel/dosya/al", protokol.DosyaAlIstegi{Ajan: "x", Yol: "["}, m.yerelBaslik(), ""); w.Code != 400 {
		t.Errorf("gecersiz desen 400 vermeli: %d", w.Code)
	}
	if w := istekYap(m, "POST", "/yerel/dosya/gonder", protokol.DosyaGonderIstegi{Ajan: "x"}, m.yerelBaslik(), ""); w.Code != 400 {
		t.Errorf("ref ve yerel yol yokken 400 vermeli: %d", w.Code)
	}
	if w := istekYap(m, "POST", "/yerel/uyandir", protokol.UyandirIstegi{Hedef: "aa:bb:cc:dd:ee:ff"}, m.yerelBaslik(), ""); w.Code != 400 {
		t.Errorf("ham MAC --ag/--uzerinden olmadan 400 vermeli: %d", w.Code)
	}
}
