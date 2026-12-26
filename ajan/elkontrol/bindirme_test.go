package elkontrol

import (
	"encoding/json"
	"errors"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/ubden/maestro/ajan/el"
	"github.com/ubden/maestro/ajan/masa"
)

// Bindirme sinamalari: monitor secimi, tiklanabilir bolge
// denetimi, tam ekran oyun algisi, gorunum degisimi, mikrofon isareti, el
// etkinligi. Pencere, kamera ve gercek fare yok (sahteler).

func dik(s, u, g, y int) el.Dikdortgen {
	return el.Dikdortgen{Sol: s, Ust: u, Genislik: g, Yukseklik: y}
}

func TestMonitorSec(t *testing.T) {
	// Solda %150 2560x1600 (eksi koordinat), ortada birincil 1920x1080, ustte 1920x1080.
	l := []MonitorBilgisi{
		{Dikdortgen: dik(-2560, 0, 2560, 1600)},
		{Dikdortgen: dik(0, 0, 1920, 1080), Birincil: true},
		{Dikdortgen: dik(0, -1080, 1920, 1080)},
	}
	durum := []struct {
		ad    string
		imlec *el.Nokta
		secim string
		bek   el.Dikdortgen
	}{
		{"imleç birincilde", &el.Nokta{X: 100, Y: 100}, "imlec", l[1].Dikdortgen},
		{"imleç solda (eksi x)", &el.Nokta{X: -10, Y: 800}, "imlec", l[0].Dikdortgen},
		{"imleç üstte (eksi y)", &el.Nokta{X: 50, Y: -1}, "imlec", l[2].Dikdortgen},
		{"imleç boşlukta: en yakın", &el.Nokta{X: -100, Y: 1700}, "imlec", l[0].Dikdortgen},
		{"birincil seçimi", &el.Nokta{X: -10, Y: 800}, "birincil", l[1].Dikdortgen},
		{"imleç bilinmiyor", nil, "imlec", l[1].Dikdortgen},
	}
	for _, d := range durum {
		g, ok := MonitorSec(l, d.imlec, d.secim)
		if !ok || g != d.bek {
			t.Errorf("%s: %v %v, beklenen %v", d.ad, g, ok, d.bek)
		}
	}
	if _, ok := MonitorSec(nil, nil, "imlec"); ok {
		t.Error("boş liste")
	}
	// Birincil bayragi yoksa ilk monitor.
	if g, _ := MonitorSec([]MonitorBilgisi{{Dikdortgen: dik(5, 5, 10, 10)}}, nil, "birincil"); g != dik(5, 5, 10, 10) {
		t.Errorf("ilk monitör: %v", g)
	}
	k := BindirmeKonumu(dik(-2560, 0, 2560, 1600))
	if k.Tur != masa.KonumMonitor || k.X != -1280 || k.Y != 800 {
		t.Errorf("bindirme konumu: %+v", k)
	}
}

func TestBindirmeBolgeleriCoz(t *testing.T) {
	iyi := `{"dpr":1.5,"bolgeler":[{"x":1500,"y":12,"w":380,"h":40},{"x":1460,"y":60,"w":432,"h":612}]}`
	dpr, l, err := BindirmeBolgeleriCoz(json.RawMessage(iyi))
	if err != nil || dpr != 1.5 || len(l) != 2 || l[1].Genislik != 432 {
		t.Fatalf("iyi ileti: %v %v %v", dpr, l, err)
	}
	// Surukleme (genisletilmis rozet) + panel: sinirda kabul.
	if _, _, err := BindirmeBolgeleriCoz(json.RawMessage(`{"dpr":1,"bolgeler":[{"x":0,"y":0,"w":700,"h":360},{"x":0,"y":0,"w":432,"h":612}]}`)); err != nil {
		t.Errorf("sürükleme bölgesi: %v", err)
	}
	kotu := map[string]string{
		"tam ekran bölge":   `{"dpr":1,"bolgeler":[{"x":0,"y":0,"w":1920,"h":1080}]}`,
		"çok bölge":         `{"dpr":1,"bolgeler":[{"x":0,"y":0,"w":10,"h":10},{"x":0,"y":0,"w":10,"h":10},{"x":0,"y":0,"w":10,"h":10},{"x":0,"y":0,"w":10,"h":10},{"x":0,"y":0,"w":10,"h":10}]}`,
		"toplam alan büyük": `{"dpr":1,"bolgeler":[{"x":0,"y":0,"w":750,"h":900},{"x":0,"y":0,"w":200,"h":200}]}`,
		"sıfır boyut":       `{"dpr":1,"bolgeler":[{"x":0,"y":0,"w":0,"h":10}]}`,
		"eksi boyut":        `{"dpr":1,"bolgeler":[{"x":0,"y":0,"w":-5,"h":10}]}`,
		"geçersiz DPR":      `{"dpr":0,"bolgeler":[]}`,
		"aşırı DPR":         `{"dpr":12,"bolgeler":[]}`,
		"bozuk JSON":        `{"dpr":`,
		"büyük koordinat":   `{"dpr":1,"bolgeler":[{"x":1e9,"y":0,"w":10,"h":10}]}`,
	}
	for ad, v := range kotu {
		if _, _, err := BindirmeBolgeleriCoz(json.RawMessage(v)); err == nil {
			t.Errorf("%s kabul edildi", ad)
		}
	}
	// Bos liste gecerli (bolge yok: tamamen tiklama gecirgen).
	if _, l, err := BindirmeBolgeleriCoz(json.RawMessage(`{"dpr":1,"bolgeler":[]}`)); err != nil || len(l) != 0 {
		t.Errorf("boş: %v %v", l, err)
	}
}

func TestOyunOndeVeGorunum(t *testing.T) {
	for d, bek := range map[int]bool{3: true, 2: false, 4: false, 5: false, -1: false} {
		if OyunOnde(d) != bek {
			t.Errorf("QUNS %d: %v", d, !bek)
		}
	}
	a := el.Varsayilan()
	if Gorunum(a) != GorunumBindirme {
		t.Error("varsayılan görünüm bindirme olmalı")
	}
	a["el_gorunum"] = "pencere"
	if Gorunum(a) != GorunumPencere {
		t.Error("pencere")
	}
}

// bindirmeOturumu: bindirme gorunumunde sahte oturum.
func bindirmeOturumu(t *testing.T, a Ayar) *sinamaKurulumu {
	t.Helper()
	k := sinamaOturumu(t, a)
	k.o.mu.Lock()
	k.o.gorunum = GorunumBindirme
	k.o.bindirmeKonum = BindirmeKonumu(dik(0, 0, 1920, 1080))
	k.o.mu.Unlock()
	return k
}

func (p *sahtePencere) durum() (konum []masa.Konum, gecirgen []bool, bolge int) {
	p.mu.Lock()
	defer p.mu.Unlock()
	return append([]masa.Konum(nil), p.konumlar...), append([]bool(nil), p.gecirgen...), p.bolgeler
}

func TestBindirmeBolgeVePanel(t *testing.T) {
	k := bindirmeOturumu(t, Ayar{Kaynak: KaynakSentetik})
	o, p := k.o, k.p
	// Eski ust seridin bolgesi bindirmede yok sayilir.
	o.ileti(ileti("dugme_bolgesi", el.DugmeBolgesi{X: 380, Y: 8, Genislik: 74, Yukseklik: 28, DPR: 1}))
	if _, _, b := p.durum(); b != 0 {
		t.Fatalf("bindirmede düğme bölgesi uygulandı (%d)", b)
	}
	// Gecerli bindirme bolgeleri uygulanir; gecersizi reddedilir.
	o.ileti(masa.Ileti{T: "bindirme_bolgeleri", Veri: json.RawMessage(`{"dpr":1,"bolgeler":[{"x":1500,"y":12,"w":380,"h":40}]}`)})
	o.ileti(masa.Ileti{T: "bindirme_bolgeleri", Veri: json.RawMessage(`{"dpr":1,"bolgeler":[{"x":0,"y":0,"w":1920,"h":1080}]}`)})
	if _, _, b := p.durum(); b != 1 {
		t.Fatalf("bölge sayısı %d, beklenen 1 (tam ekran bölge reddedilmeli)", b)
	}
	if !k.g.var_("bindirme bölgeleri reddedildi") {
		t.Error("ret günlüğe yazılmadı")
	}
	// Panel bindirmede pencereyi yeniden konumlamaz ve tiklanabilir yapmaz.
	o.panelDegistir("⚙ düğmesi")
	if !o.Panel() {
		t.Fatal("panel açılmadı")
	}
	if kl, gc, _ := p.durum(); len(kl) != 0 || len(gc) != 0 {
		t.Fatalf("bindirmede panel pencereyi değiştirdi: konum %v geçirgen %v", kl, gc)
	}
	var d el.GoDurum
	if !p.son("durum", &d) || !d.Panel {
		t.Error("sayfaya panel durumu gitmedi")
	}
}

func TestGorunumCanliDegisir(t *testing.T) {
	k := bindirmeOturumu(t, Ayar{Kaynak: KaynakSentetik})
	o, p := k.o, k.p
	ayarYolla := func(gorunum string) {
		a := el.Varsayilan()
		a["el_gorunum"] = gorunum
		ham, _ := json.Marshal(map[string]any{"ayar": a})
		o.ileti(masa.Ileti{T: "ayar_degisti", Veri: ham})
	}
	ayarYolla("pencere")
	kl, gc, _ := p.durum()
	if o.Gorunum() != GorunumPencere || len(kl) != 1 || kl[0].Tur != masa.KonumAltSag || len(gc) == 0 || !gc[len(gc)-1] {
		t.Fatalf("pencere kipine geçilmedi: %v konum %+v geçirgen %v", o.Gorunum(), kl, gc)
	}
	ayarYolla("bindirme")
	kl, gc, _ = p.durum()
	if o.Gorunum() != GorunumBindirme || kl[len(kl)-1].Tur != masa.KonumMonitor || !gc[len(gc)-1] {
		t.Fatalf("bindirmeye geçilmedi: konum %+v geçirgen %v", kl, gc)
	}
	// Ayni gorunum yeniden: pencereye dokunulmaz.
	n := len(kl)
	ayarYolla("bindirme")
	if kl, _, _ = p.durum(); len(kl) != n {
		t.Error("aynı görünümde yeniden konumlandı")
	}
}

type sahteMikrofon struct {
	mu sync.Mutex
	l  []string
	h  error
}

func (m *sahteMikrofon) yurut(acik bool, neden string) error {
	m.mu.Lock()
	defer m.mu.Unlock()
	m.l = append(m.l, map[bool]string{true: "ac", false: "kapat"}[acik]+":"+neden)
	return m.h
}

func (m *sahteMikrofon) liste() []string {
	m.mu.Lock()
	defer m.mu.Unlock()
	return append([]string(nil), m.l...)
}

func TestMikrofonIsareti(t *testing.T) {
	m := &sahteMikrofon{}
	// ALISTIRMA kipinde bile cagrilir (fare/klavye girdisi degil).
	k := bindirmeOturumu(t, Ayar{Kaynak: KaynakSentetik, Kip: KipAlistirma, Mikrofon: m.yurut})
	o, p := k.o, k.p
	n := int64(0)
	kare := func(e ...el.Eylem) { n++; o.ileti(kareIletisi(n, "ETKIN", &el.Nokta{X: 10, Y: 10}, "", e...)) }
	kare(el.Eylem{T: "kisayol", Ad: el.KisayolMikrofonKapat})
	bekleKosul(t, "kapat yürütüldü", func() bool { return len(m.liste()) == 1 })
	var s el.KisayolSonucu
	if !p.son("kisayol_sonuc", &s) || !s.Tamam || s.Kip != "" || s.Ad != el.KisayolMikrofonKapat {
		t.Fatalf("sonuç: %+v", s)
	}
	// Masa penceresi durum bildirir: rozete gider.
	o.MasaMikrofonu(false, true)
	var d el.MikDurum
	if !p.son("mik_durum", &d) || !d.Bilinen || d.Acik || !d.El {
		t.Fatalf("mik_durum: %+v", d)
	}
	// Halka "Mikrofon" (degistir): kapaliyken acar.
	kare(el.Eylem{T: "kisayol", Ad: el.KisayolMikrofonDegistir})
	bekleKosul(t, "değiştir → aç", func() bool { return len(m.liste()) == 2 })
	if l := m.liste(); l[1] != "ac:el" {
		t.Fatalf("değiştir: %v", l)
	}
	o.MasaMikrofonu(true, false)
	kare(el.Eylem{T: "kisayol", Ad: el.KisayolMikrofonDegistir})
	bekleKosul(t, "değiştir → kapat", func() bool { return len(m.liste()) == 3 })
	if l := m.liste(); l[2] != "kapat:el" {
		t.Fatalf("değiştir: %v", l)
	}
	// Gercek fare duraklatmasi mikrofon isaretini engellemez (fare girdisi degil).
	o.f.Duraklat(2*time.Second, "gerçek fare")
	kare(el.Eylem{T: "kisayol", Ad: el.KisayolMikrofonAc})
	bekleKosul(t, "duraklamada da", func() bool { return len(m.liste()) == 4 })
	// Yurutucu hatasi sayfaya.
	m.h = errors.New("pencere kapalı")
	kare(el.Eylem{T: "kisayol", Ad: el.KisayolMikrofonKapat})
	bekleKosul(t, "hata sonucu", func() bool {
		return p.son("kisayol_sonuc", &s) && !s.Tamam && strings.Contains(s.Neden, "pencere kapalı")
	})
}

func TestMikrofonYurutucusuYok(t *testing.T) {
	k := bindirmeOturumu(t, Ayar{Kaynak: KaynakSentetik})
	k.o.ileti(kareIletisi(1, "BEKLEME", &el.Nokta{X: 1, Y: 1}, "", el.Eylem{T: "kisayol", Ad: el.KisayolMikrofonKapat}))
	var s el.KisayolSonucu
	bekleKosul(t, "masa yok sonucu", func() bool {
		return k.p.son("kisayol_sonuc", &s) && !s.Tamam && strings.Contains(s.Neden, "masa penceresi yok")
	})
}

func TestElEtkinligiSeyrek(t *testing.T) {
	var mu sync.Mutex
	n := 0
	k := bindirmeOturumu(t, Ayar{Kaynak: KaynakSentetik, Etkinlik: func() { mu.Lock(); n++; mu.Unlock() }})
	sayi := func() int { mu.Lock(); defer mu.Unlock(); return n }
	// BEKLEME'de el: etkinlik sayilmaz.
	k.o.ileti(kareIletisi(1, "BEKLEME", &el.Nokta{X: 1, Y: 1}, ""))
	time.Sleep(30 * time.Millisecond)
	if sayi() != 0 {
		t.Fatal("BEKLEME etkinlik sayıldı")
	}
	for i := int64(2); i < 40; i++ {
		k.o.ileti(kareIletisi(i, "ETKIN", &el.Nokta{X: 1, Y: 1}, ""))
	}
	bekleKosul(t, "bir etkinlik", func() bool { return sayi() == 1 })
	time.Sleep(30 * time.Millisecond)
	if sayi() != 1 {
		t.Fatalf("etkinlik 20 sn'de birden sık: %d", sayi())
	}
}
