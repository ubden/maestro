package masadenet

import (
	"context"
	"encoding/json"
	"strings"
	"testing"
	"time"

	"github.com/ubden/maestro/ajan/ses"
	"github.com/ubden/maestro/protokol"
)

// Mikrofon secimi ve sessiz mikrofon uyarisi.

var c920 = MikrofonSecimi{Kimlik: "{0.0.1.00000000}.{bbbb}", Ad: "Mikrofon (HD Pro Webcam C920)"}

// TestMikrofonSecimiDinleyiciyiYenidenBaslatir: konsolun mikrofon secimi
// dinleyiciye gider; secim degisince (hassasiyet gibi) dinleyici yeniden
// baslar, ayni secim yeniden okununca baslamaz.
func TestMikrofonSecimiDinleyiciyiYenidenBaslatir(t *testing.T) {
	var c cekirdek
	l := c.isle(servisOlayi)
	l = append(l, c.isle(oAyarSonucu{ayar: &MerkezAyari{Dinleme: true, Hassasiyet: 5, Mikrofon: c920}})...)
	var bas *eDinleyiciBaslat
	for _, e := range l {
		if b, ok := e.(eDinleyiciBaslat); ok {
			bas = &b
		}
	}
	if bas == nil || bas.mikrofon != c920 || bas.hassasiyet != 5 {
		t.Fatalf("ilk baslatma secimle olmali: %s %+v", eylemYazi(l), bas)
	}
	if g := c.gorunum(); g.MikSecim != c920.Ad {
		t.Fatalf("gorunum secimi: %+v", g)
	}
	if l := c.isle(oAyarSonucu{ayar: &MerkezAyari{Dinleme: true, Hassasiyet: 5, Mikrofon: c920}}); eylemYazi(l) != "kaydet" {
		t.Fatalf("ayni secim yeniden baslatmamali: %s", eylemYazi(l))
	}
	l = c.isle(oAyarSonucu{ayar: &MerkezAyari{Dinleme: true, Hassasiyet: 5}})
	if eylemYazi(l) != "dinleDur,dinle(5),kaydet" || l[1].(eDinleyiciBaslat).mikrofon != (MikrofonSecimi{}) {
		t.Fatalf("Windows varsayilanina donus: %s", eylemYazi(l))
	}
	// Sinir disi secim (uzun kimlik, denetim karakteri) varsayilan sayilir.
	kotu := MikrofonSecimi{Kimlik: strings.Repeat("k", protokol.MikrofonKimlikEnCok+1), Ad: "a\x07b"}
	if l := c.isle(oAyarSonucu{ayar: &MerkezAyari{Dinleme: true, Hassasiyet: 5, Mikrofon: kotu}}); eylemYazi(l) != "kaydet" {
		t.Fatalf("bozuk secim varsayilan sayilmali: %s", eylemYazi(l))
	}
}

// TestSessizMikrofon: dinleyicinin "ses vermiyor" olcutu durumu (Kip, tepsi
// alanlari) degistirir, bir kez bildirilir; duzelince temizlenir; 30 dk
// icinde yeniden bozulursa bildirim yinelenmez, sonra yinelenir.
func TestSessizMikrofon(t *testing.T) {
	c := hazirDurum(t, "dinliyor")
	t0 := time.Date(2026, 12, 1, 9, 0, 0, 0, time.UTC)
	dizi := "Mikrofon Dizisi (Intel® Smart Sound)"
	durum := func(sessiz bool, an time.Time) oDinleyiciDurumu {
		return oDinleyiciDurumu{calisiyor: true, aygit: dizi, sessiz: sessiz, taban: -119.4, tabanVar: true, an: an}
	}
	if l := c.isle(durum(false, t0)); len(l) != 0 {
		t.Fatalf("calisan dinleyici: %s", eylemYazi(l))
	}
	g := c.gorunum()
	if g.Kip != protokol.MasaDurumDinliyor || g.MikAygit != dizi || !g.MikTabanVar || g.MikTaban != -119 || g.MikSessiz {
		t.Fatalf("dinliyor gorunumu: %+v", g)
	}
	l := c.isle(durum(true, t0.Add(time.Minute)))
	if eylemYazi(l) != "bildir" || l[0].(eBildir).metin != "Mikrofon ses vermiyor: "+dizi+". Kapak kapalı ya da mikrofon tuşu kapalı olabilir." {
		t.Fatalf("ilk bozulma bildirilmeli: %s %+v", eylemYazi(l), l)
	}
	g = c.gorunum()
	if g.Kip != protokol.MasaDurumMikrofonSessiz || !g.MikSessiz || !strings.Contains(g.Aciklama, dizi) || !g.Mikrofon {
		t.Fatalf("sessiz gorunumu: %+v", g)
	}
	if b := g.Bilgi(); !b.MikrofonSessiz || b.MikrofonAdi != dizi || b.Durum != protokol.MasaDurumMikrofonSessiz || !b.Dinleme {
		t.Fatalf("bilgi.masa: %+v", b)
	}
	if l := c.isle(durum(true, t0.Add(2*time.Minute))); len(l) != 0 {
		t.Fatalf("surerken yeniden bildirilmemeli: %s", eylemYazi(l))
	}
	// Duzeldi: durum temizlenir, bildirim yok.
	if l := c.isle(durum(false, t0.Add(3*time.Minute))); len(l) != 0 || c.gorunum().MikSessiz || c.gorunum().Kip != protokol.MasaDurumDinliyor {
		t.Fatalf("duzelme: %s %+v", eylemYazi(l), c.gorunum())
	}
	// 30 dk icinde yeniden bozuldu: yalniz gunluk.
	if l := c.isle(durum(true, t0.Add(20*time.Minute))); eylemYazi(l) != "gunluk" || !c.gorunum().MikSessiz {
		t.Fatalf("30 dk icinde: %s", eylemYazi(l))
	}
	c.isle(durum(false, t0.Add(25*time.Minute)))
	// Ilk bildirimden 30 dk sonra: yeniden bildirilir.
	if l := c.isle(durum(true, t0.Add(32*time.Minute))); eylemYazi(l) != "bildir" {
		t.Fatalf("30 dk sonra yeniden bildirilmeli: %s", eylemYazi(l))
	}
	// Dinleyici durunca (yerel duraklatma) uyari kalkar.
	c.isle(oYerelDuraklat{acik: true})
	if g := c.gorunum(); g.MikSessiz || g.MikAygit != "" || g.MikTabanVar {
		t.Fatalf("duraklatinca: %+v", g)
	}
	// Calismayan dinleyicinin "sessiz"i sayilmaz.
	c.isle(oYerelDuraklat{acik: false})
	if l := c.isle(oDinleyiciDurumu{calisiyor: false, hata: "aygıt yok", sessiz: true, an: t0.Add(2 * time.Hour)}); len(l) != 0 || c.gorunum().MikSessiz {
		t.Fatalf("calismayan dinleyici: %s %+v", eylemYazi(l), c.gorunum())
	}
}

// TestSeciliYedek: secili aygit takili degilken dinleyicinin "yedek" bildirimi
// gorunume ve bilgi.masa'ya gecer.
func TestSeciliYedek(t *testing.T) {
	var c cekirdek
	yap(&c, servisOlayi, oAyarSonucu{ayar: &MerkezAyari{Dinleme: true, Hassasiyet: 5, Mikrofon: c920}},
		oDinleyiciDurumu{calisiyor: true, aygit: "Mikrofon Dizisi", yedek: true, an: time.Now()})
	g := c.gorunum()
	if !g.MikYedek || g.MikAygit != "Mikrofon Dizisi" || g.MikSecim != c920.Ad {
		t.Fatalf("yedek gorunumu: %+v", g)
	}
	if b := g.Bilgi(); !b.MikrofonYedek || b.MikrofonAdi != "Mikrofon Dizisi" {
		t.Fatalf("bilgi.masa yedek: %+v", b)
	}
	c.isle(oDinleyiciDurumu{calisiyor: true, aygit: c920.Ad, an: time.Now()})
	if g := c.gorunum(); g.MikYedek || g.MikAygit != c920.Ad {
		t.Fatalf("seciliye donus: %+v", g)
	}
}

// TestMikrofonListesi: liste yalniz degisince yeni isaretci olur (Durum
// karsilastirilabilir; bilgi gereksiz yere yollanmaz) ve bilgi.masa'ya gecer.
func TestMikrofonListesi(t *testing.T) {
	var c cekirdek
	yap(&c, servisOlayi, ayarAcik)
	l1 := []protokol.MikrofonBilgisi{{Ad: "Dizi", Kimlik: "a", Varsayilan: true}, {Ad: "C920", Kimlik: "b"}}
	if l := c.isle(oMikrofonlar{l: l1}); eylemYazi(l) != "gunluk" || !strings.Contains(l[0].(eGunluk).metin, "Dizi (varsayılan); C920") {
		t.Fatalf("ilk liste: %s %+v", eylemYazi(l), l)
	}
	g1 := c.gorunum()
	if l := c.isle(oMikrofonlar{l: append([]protokol.MikrofonBilgisi(nil), l1...)}); len(l) != 0 || c.gorunum() != g1 {
		t.Fatalf("ayni liste: %s", eylemYazi(l))
	}
	if l := c.isle(oMikrofonlar{hata: ses.ErrDesteklenmiyor}); len(l) != 0 || c.gorunum() != g1 {
		t.Fatal("okuma hatasi son listeyi korumali")
	}
	l1[1].Varsayilan = true // cagiranin dilimi degisse de saklanan degismez
	if (*c.gorunum().Mikrofonlar)[1].Varsayilan {
		t.Fatal("liste kopyalanmali")
	}
	if b := c.gorunum().Bilgi(); len(b.Mikrofonlar) != 2 || b.Mikrofonlar[0].Ad != "Dizi" {
		t.Fatalf("bilgi.masa listesi: %+v", b)
	}
	if l := c.isle(oMikrofonlar{l: l1}); eylemYazi(l) != "gunluk" || c.gorunum() == g1 {
		t.Fatal("degisen liste yeni isaretci olmali")
	}
}

// TestAcilisNedeni: pencere acma eyleminde neden tasinir (gunluge yazilir).
func TestAcilisNedeni(t *testing.T) {
	for _, d := range []struct {
		olay  any
		neden string
	}{{oAlkis{}, AcilisAlkis}, {oElleAc{}, AcilisTepsi}, {oElleAc{neden: AcilisGelistirme}, AcilisGelistirme}} {
		c := hazirDurum(t, "dinliyor")
		var ac *ePencereAc
		for _, e := range c.isle(d.olay) {
			if a, ok := e.(ePencereAc); ok {
				ac = &a
			}
		}
		if ac == nil || ac.neden != d.neden {
			t.Errorf("%T: %+v, %q bekleniyordu", d.olay, ac, d.neden)
		}
	}
}

// TestAyarOkuyucuMikrofon: /masa/ayar'in "mikrofon" alani okunur; yoksa ya
// da bozuksa (eski panel, Windows varsayilani) bos secim, yanit yine gecerli.
func TestAyarOkuyucuMikrofon(t *testing.T) {
	m := yeniSahtePanelMerkezi(t)
	k := &sahteBiletKaynagi{merkez: m.srv.URL + "/pwa/ajan"}
	oku := AyarOkuyucu(YeniBiletOnbellegi(k.al), nil)
	for _, d := range []struct {
		govde string
		mik   MikrofonSecimi
	}{
		{`{"dinleme": true, "hassasiyet": 7, "mikrofon": {"kimlik": "{0.0.1.00000000}.{bbbb}", "ad": "Mikrofon (HD Pro Webcam C920)"}}`, c920},
		{`{"dinleme": true, "hassasiyet": 7, "mikrofon": {"ad": "  Mikrofon (HD Pro Webcam C920) "}}`, MikrofonSecimi{Ad: c920.Ad}},
		{`{"dinleme": true, "hassasiyet": 7}`, MikrofonSecimi{}},
		{`{"dinleme": true, "hassasiyet": 7, "mikrofon": null}`, MikrofonSecimi{}},
		{`{"dinleme": true, "hassasiyet": 7, "mikrofon": "Mikrofon"}`, MikrofonSecimi{}},
		{`{"dinleme": true, "hassasiyet": 7, "mikrofon": {"kimlik": 5}}`, MikrofonSecimi{}},
	} {
		m.govde.Store(d.govde)
		a, err := oku(context.Background())
		if err != nil || a.Mikrofon != d.mik || !a.Dinleme || a.Hassasiyet != 7 {
			t.Errorf("%s: %+v %v", d.govde, a, err)
		}
	}
	// Kalici kayitta secim korunur (cevrimdisi acilista da gecerli).
	ham, _ := json.Marshal(Kayit{Konsol: &MerkezAyari{Dinleme: true, Hassasiyet: 5, Mikrofon: c920}})
	var geri Kayit
	if err := json.Unmarshal(ham, &geri); err != nil || geri.Konsol == nil || geri.Konsol.Mikrofon != c920 {
		t.Fatalf("kayit: %s %v", ham, err)
	}
	if ham, _ := json.Marshal(MerkezAyari{Dinleme: true, Hassasiyet: 5}); strings.Contains(string(ham), "mikrofon") {
		t.Fatalf("bos secim yazilmamali: %s", ham)
	}
}

// TestDenetleyiciMikrofon: denetleyici kayit aygitlarini okur (gercek
// dunyada ses.Aygitlar), dinleyiciye secimi verir ve dinleyicinin sessizlik
// bildirimini bir kez tepsiye iletir.
func TestDenetleyiciMikrofon(t *testing.T) {
	d := &sahteDunya{ayar: MerkezAyari{Dinleme: true, Hassasiyet: 6, Mikrofon: c920}}
	d.mikrofonlar = []protokol.MikrofonBilgisi{{Ad: "Dizi", Kimlik: "a", Varsayilan: true}}
	a := d.ayarla()
	a.Sureler.MikrofonListesi = 50 * time.Millisecond
	a.Mikrofonlar = func() ([]protokol.MikrofonBilgisi, error) {
		d.mu.Lock()
		defer d.mu.Unlock()
		d.mikOkuma++
		return append([]protokol.MikrofonBilgisi(nil), d.mikrofonlar...), nil
	}
	dn := Baslat(a)
	defer dn.Durdur()
	dn.ServisDurumu(ServisBilgisi{Bagli: true, MerkezBagli: true, Ajan: "aj_000000000001"})
	kosulBekle(t, "dinleyici secimle baslamali", func() bool {
		return d.oku(func(d *sahteDunya) bool { return d.dinleyiciAcik == 1 && d.sonMikrofon == c920 && d.sonHassasiyet == 6 })
	})
	kosulBekle(t, "liste durumda", func() bool {
		s := dn.Durum()
		return s.Mikrofonlar != nil && len(*s.Mikrofonlar) == 1 && d.oku(func(d *sahteDunya) bool { return d.mikOkuma >= 2 })
	})
	d.mu.Lock()
	d.dinDurum = &ses.Durum{Calisiyor: true, Aygit: "Dizi", Yedek: true, Ses: ses.SesDurumu{Vermiyor: true, Olculdu: true, TabanDbFS: -119.6}}
	d.mu.Unlock()
	kosulBekle(t, "sessiz durum ve tek bildirim", func() bool {
		s := dn.Durum()
		return s.MikSessiz && s.MikYedek && s.MikTaban == -120 && s.Kip == protokol.MasaDurumMikrofonSessiz &&
			d.oku(func(d *sahteDunya) bool {
				return len(d.bildirim) == 1 && strings.HasPrefix(d.bildirim[0], "Mikrofon ses vermiyor: Dizi.")
			})
	})
	time.Sleep(200 * time.Millisecond) // birkac yoklama daha: yinelenmez
	if d.oku(func(d *sahteDunya) bool { return len(d.bildirim) != 1 }) {
		t.Fatalf("bildirim yinelendi: %v", d.bildirim)
	}
}
