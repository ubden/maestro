package merkez

import (
	"context"
	"errors"
	"strings"
	"testing"
	"time"

	"github.com/ubden/maestro/masatunel"
	"github.com/ubden/maestro/protokol"
)

func TestMasaBiletBicimi(t *testing.T) {
	gorulen := map[string]bool{}
	for i := 0; i < 200; i++ {
		deger, kimlik, _, err := masaBiletiUret()
		if err != nil {
			t.Fatal(err)
		}
		if gorulen[deger] {
			t.Fatal("bilet tekrarlandi")
		}
		gorulen[deger] = true
		k, g, ok := masaBiletiAyir(deger)
		if !ok || k != kimlik || len(g) != 43 || !strings.HasPrefix(deger, "m1.") || len(deger) != 3+16+1+43 {
			t.Fatalf("bilet bicimi: %q", deger)
		}
	}
	for _, kotu := range []string{"", "m1", "m1..", "m2.0011223344556677." + strings.Repeat("A", 43),
		"m1.0011223344556677." + strings.Repeat("A", 42), "m1.001122334455667." + strings.Repeat("A", 43),
		"m1.zz11223344556677." + strings.Repeat("A", 43), "m1.0011223344556677." + strings.Repeat("A", 42) + "=",
		"m1.0011223344556677." + strings.Repeat("A", 42) + "+", "m1.0011223344556677." + strings.Repeat("A", 43) + ".x",
		strings.Repeat("m", 200)} {
		if _, _, ok := masaBiletiAyir(kotu); ok {
			t.Errorf("bozuk bilet kabul edildi: %q", kotu)
		}
	}
}

func TestMasaBiletVerDogrulaSureYenileme(t *testing.T) {
	s := yeniSaat()
	d := yeniMasaDeposu(s.simdi, 0, 0)
	bag := &baglanti{ajanID: "aj_1"}
	deger, bitis, yeni, hata := d.ver("aj_1", 2, bag, "")
	if hata != "" || !yeni || bitis.Sub(s.simdi()) != 10*time.Minute {
		t.Fatalf("ilk bilet: %q %v %v", hata, bitis, yeni)
	}
	aile := d.dogrula(deger)
	if aile == nil || aile.ajanID != "aj_1" || aile.oturum != 2 || aile.bag != bag {
		t.Fatalf("dogrulama: %#v", aile)
	}
	// Gizlinin tek harfi degisince gecersiz.
	son := deger[len(deger)-1]
	yanlis := deger[:len(deger)-1] + string(map[bool]byte{true: 'A', false: 'B'}[son != 'A'])
	if d.dogrula(yanlis) != nil || d.dogrula("") != nil || d.dogrula("rastgele") != nil {
		t.Fatal("yanlis bilet kabul edildi")
	}
	// Kimligi dogru, gizlisi baska bir biletin gizlisi: kabul edilmez.
	diger, _, _, _ := d.ver("aj_1", 2, bag, "")
	k1, _, _ := masaBiletiAyir(deger)
	_, g2, _ := masaBiletiAyir(diger)
	if d.dogrula("m1."+k1+"."+g2) != nil {
		t.Fatal("karisik bilet kabul edildi")
	}

	// Yenileme: ayni aile, eski bilet en cok 30 sn daha gecerli.
	s.ilerlet(8 * time.Minute)
	yenisi, bitis2, yeni2, hata := d.ver("aj_1", 2, bag, deger)
	if hata != "" || yeni2 || bitis2.Sub(s.simdi()) != 10*time.Minute || yenisi == deger {
		t.Fatalf("yenileme: %q yeni=%v", hata, yeni2)
	}
	if d.dogrula(yenisi) != aile || d.dogrula(deger) != aile {
		t.Fatal("yenilenen ve eski bilet ayni aileye bagli ve gecerli olmali")
	}
	if !aile.bitis.Equal(bitis2) {
		t.Fatal("ailenin bitisi uzamali")
	}
	s.ilerlet(31 * time.Second)
	if d.dogrula(deger) != nil {
		t.Fatal("yenilenen eski bilet 30 sn sonra gecersiz olmali")
	}
	if d.dogrula(yenisi) == nil {
		t.Fatal("yeni bilet gecerli kalmali")
	}
	// Baska ajan, baska oturum ya da baska baglanti yenileyemez.
	for _, d2 := range []struct {
		ajan   string
		oturum uint32
		b      *baglanti
	}{{"aj_2", 2, bag}, {"aj_1", 3, bag}, {"aj_1", 2, &baglanti{ajanID: "aj_1"}}} {
		if _, _, _, h := d.ver(d2.ajan, d2.oturum, d2.b, yenisi); h != protokol.HataBiletGecersiz {
			t.Fatalf("yabanci yenileme reddedilmeli: %#v -> %q", d2, h)
		}
	}
	if _, _, _, h := d.ver("aj_1", 2, bag, "m1.0011223344556677."+strings.Repeat("A", 43)); h != protokol.HataBiletGecersiz {
		t.Fatalf("olmayan bilet yenilenemez: %q", h)
	}
	// Sure dolunca gecersiz; yenileme de reddedilir.
	s.ilerlet(10 * time.Minute)
	if d.dogrula(yenisi) != nil {
		t.Fatal("suresi dolan bilet gecersiz olmali")
	}
	if _, _, _, h := d.ver("aj_1", 2, bag, yenisi); h != protokol.HataBiletGecersiz {
		t.Fatalf("suresi dolan bilet yenilenemez: %q", h)
	}
	d.denetle()
	if n, _ := d.sayim("aj_1"); n != 0 {
		t.Fatalf("suresi dolanlar temizlenmeli: %d", n)
	}
}

func TestMasaBiletIptalleri(t *testing.T) {
	s := yeniSaat()
	d := yeniMasaDeposu(s.simdi, time.Minute, 0)
	b1, b2 := &baglanti{ajanID: "aj_1"}, &baglanti{ajanID: "aj_2"}
	v1, _, _, _ := d.ver("aj_1", 1, b1, "")
	v1b, _, _, _ := d.ver("aj_1", 2, b1, "")
	v2, _, _, _ := d.ver("aj_2", 1, b2, "")

	if n := d.oturumIptal("aj_1", 2); n != 1 || d.dogrula(v1b) != nil || d.dogrula(v1) == nil {
		t.Fatalf("oturum iptali yalniz o oturumu dusurmeli: %d", n)
	}
	if n := d.bagIptal(b1); n != 1 || d.dogrula(v1) != nil || d.dogrula(v2) == nil {
		t.Fatalf("baglanti iptali yalniz o baglantiyi dusurmeli: %d", n)
	}
	if n := d.ajanIptal("aj_2"); n != 1 || d.dogrula(v2) != nil {
		t.Fatalf("ajan iptali: %d", n)
	}
	// Iptal edilen ailenin bileti yenilenemez.
	if _, _, _, h := d.ver("aj_2", 1, b2, v2); h != protokol.HataBiletGecersiz {
		t.Fatalf("iptal edilmis bilet yenilenemez: %q", h)
	}
}

func TestMasaBiletHizSiniriVeTavan(t *testing.T) {
	s := yeniSaat()
	d := yeniMasaDeposu(s.simdi, time.Hour, 0)
	bag := &baglanti{ajanID: "aj_1"}
	for i := 0; i < masaBiletSiniri; i++ {
		if _, _, _, h := d.ver("aj_1", 1, bag, ""); h != "" {
			t.Fatalf("%d. bilet: %q", i+1, h)
		}
	}
	if _, _, _, h := d.ver("aj_1", 1, bag, ""); h != protokol.HataCokFazlaIstek {
		t.Fatalf("dakikadaki sinir asilinca cok_fazla_istek: %q", h)
	}
	// Baska ajan etkilenmez.
	if _, _, _, h := d.ver("aj_2", 1, &baglanti{ajanID: "aj_2"}, ""); h != "" {
		t.Fatalf("baska ajan: %q", h)
	}
	// Bir dakika sonra yeniden verilir, ama canli bilet tavani (32) asilmaz.
	s.ilerlet(61 * time.Second)
	for i := 0; i < masaEnCokBilet-masaBiletSiniri; i++ {
		if _, _, _, h := d.ver("aj_1", 1, bag, ""); h != "" {
			t.Fatalf("tavana dek: %q", h)
		}
	}
	if _, _, _, h := d.ver("aj_1", 1, bag, ""); h != protokol.HataCokFazlaIstek {
		t.Fatalf("canli bilet tavani: %q", h)
	}
}

func TestMasaWSKaydiVeSureDolunca(t *testing.T) {
	s := yeniSaat()
	d := yeniMasaDeposu(s.simdi, time.Minute, 2)
	bag := &baglanti{ajanID: "aj_1"}
	v, _, _, _ := d.ver("aj_1", 1, bag, "")
	aile := d.dogrula(v)
	ctx1, i1 := context.WithCancelCause(context.Background())
	ctx2, i2 := context.WithCancelCause(context.Background())
	w1, ok1 := d.wsKaydet(aile, i1)
	_, ok2 := d.wsKaydet(aile, i2)
	_, ok3 := d.wsKaydet(aile, func(error) {})
	if !ok1 || !ok2 || ok3 {
		t.Fatalf("es zamanli sinir 2: %v %v %v", ok1, ok2, ok3)
	}
	d.wsSil(w1)
	if _, ok := d.wsKaydet(aile, i1); !ok {
		t.Fatal("silinen yer yeniden kullanilabilmeli")
	}
	s.ilerlet(61 * time.Second)
	d.denetle()
	for _, c := range []context.Context{ctx1, ctx2} {
		var k *masatunel.Kapanis
		if !errors.As(context.Cause(c), &k) || k.Kod != protokol.KapanisMasaBilet || k.Aciklama != "bilet_suresi_doldu" {
			t.Fatalf("suresi dolunca WebSocket 4011 ile kapanmali: %v", context.Cause(c))
		}
	}
	if _, ok := d.wsKaydet(aile, func(error) {}); ok {
		t.Fatal("suresi dolmus aileye WebSocket eklenmemeli")
	}
}
