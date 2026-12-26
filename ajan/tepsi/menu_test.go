package tepsi

import (
	"strings"
	"testing"
	"time"

	"github.com/ubden/maestro/ajan/oturumipc"
	"github.com/ubden/maestro/protokol"
)

// Markali menu ve ayrinti penceresinin icerigi: eski yerel
// menunun butun secenekleri ve davranislari korunur; merkez izni ust
// sinirdir; "Durdur…" yalniz gecerli kod varken; kod hicbir yerde
// gosterilmez.

func ozet(simdi time.Time) durumOzeti {
	return durumOzeti{
		Ayar: Ayar{Surum: "0.7.16", Exe: `C:\M\maestro-ajan-istemci.exe`, Masa: &MasaAyari{Islem: func(MasaIslemi) {}}, Kullanim: &KullanimAyari{}},
		Son: Gosterim{Servis: true, Durum: &oturumipc.Durum{Surum: "0.7.16", Bagli: true, AjanID: "aj_1", Ad: "Ana PC", Merkez: "wss://m/ajan",
			Oturumlar: []oturumipc.OturumDurumu{{OturumOzeti: protokol.OturumOzeti{Kimlik: 2, Kullanici: "deniz", Yardimci: true, Kilitli: true}}},
			Izinler:   &protokol.AjanIzinleri{Masa: true, Dinleme: false, El: true}}},
		Masa:  &MasaGosterim{Aciklama: "çift alkış dinleniyor", Mikrofon: true, Acilabilir: true},
		Simdi: simdi,
	}
}

func eylemBul(m menuModeli, e menuEylemi) (menuOgesi, bool) {
	for _, o := range m.Ogeler {
		if o.Tur == ogeEylem && o.Eylem == e {
			return o, true
		}
	}
	return menuOgesi{}, false
}

func TestMenuIcerigi(t *testing.T) {
	simdi := time.Now()
	d := ozet(simdi)
	m := menuKur(d)
	if m.Baslik != "Maestro" || m.Alt != "Ana PC" || m.Durum != "Bağlı" || m.DurumTon != tonIyi {
		t.Fatalf("baslik: %+v", m)
	}
	for _, e := range []menuEylemi{eylemPencereAc, eylemDuraklat, eylemAyrinti} {
		if o, ok := eylemBul(m, e); !ok || !o.Etkin {
			t.Errorf("eylem %d etkin olmali: %+v", e, o)
		}
	}
	for _, e := range []menuEylemi{eylemPencereKapat, eylemKameraKapat, eylemDurdur} {
		if _, ok := eylemBul(m, e); ok {
			t.Errorf("eylem %d gorunmemeli", e)
		}
	}
	// bilgi satirlari: kimlik, surum, son gorev; masa ve kullanim gruplari
	var metin []string
	for _, o := range m.Ogeler {
		metin = append(metin, o.Metin+"="+o.Deger)
	}
	hepsi := strings.Join(metin, "|")
	for _, w := range []string{"Kimlik=aj_1", "Sürüm=0.7.16", "Son görev=-", "MASA=", "çift alkış dinleniyor=", "KULLANIM=", "Maestro bu bilgisayarı kullanmıyor="} {
		if !strings.Contains(hepsi, w) {
			t.Errorf("menude %q yok: %s", w, hepsi)
		}
	}
	// gizlilik: mikrofon kullanilirken masa durum noktasi kirmizi
	for _, o := range m.Ogeler {
		if o.Tur == ogeDurum && o.Metin == "çift alkış dinleniyor" && o.Ton != tonHata {
			t.Errorf("mikrofon noktasi kirmizi olmali: %+v", o)
		}
	}
	// masa ve kullanim yoksa bolumler yok
	d2 := d
	d2.Ayar.Masa, d2.Ayar.Kullanim = nil, nil
	for _, o := range menuKur(d2).Ogeler {
		if o.Metin == "MASA" || o.Metin == "KULLANIM" || o.Eylem == eylemPencereAc {
			t.Errorf("masasiz/kullanimsiz menude %+v olmamali", o)
		}
	}
}

func TestMenuIzinlerVeDurumlar(t *testing.T) {
	simdi := time.Now()
	d := ozet(simdi)
	// merkez: masa kapali -> pencere ve dinleme devre disi, notlu
	d.Masa = &MasaGosterim{Aciklama: "kapalı", Acilabilir: true, IzinVar: true}
	m := menuKur(d)
	for _, e := range []menuEylemi{eylemPencereAc, eylemDuraklat} {
		o, ok := eylemBul(m, e)
		if !ok || o.Etkin || o.Deger != "merkezden kapatıldı" || strings.Contains(o.Metin, "merkezden") {
			t.Errorf("izin kapali eylem %d: %+v", e, o)
		}
	}
	if _, ok := masaIslemi(d, eylemPencereAc); ok {
		t.Error("masa izni kapaliyken pencere acilmamali (tiklama aninda yeniden denetim)")
	}
	if _, ok := masaIslemi(d, eylemDuraklat); ok {
		t.Error("dinleme izni kapaliyken surdur/duraklat calismamali")
	}
	// yalniz dinleme kapali: pencere elle acilir
	d.Masa = &MasaGosterim{Acilabilir: true, IzinVar: true, MasaIzni: true, ElIzni: true}
	if i, ok := masaIslemi(d, eylemPencereAc); !ok || i != MasaAc {
		t.Error("dinleme kapali, masa acik: pencere acilmali")
	}
	// yerelde duraklatilmis: "Dinlemeyi sürdür", surdur simgesi, islem MasaSurdur
	d.Masa = &MasaGosterim{Duraklatildi: true, Acilabilir: true}
	o, _ := eylemBul(menuKur(d), eylemDuraklat)
	if o.Metin != "Dinlemeyi sürdür" || o.Simge != simgeSurdur || !o.Etkin {
		t.Errorf("surdur: %+v", o)
	}
	if i, ok := masaIslemi(d, eylemDuraklat); !ok || i != MasaSurdur {
		t.Error("surdur islemi")
	}
	if i, ok := masaIslemi(durumOzeti{Ayar: d.Ayar}, eylemDuraklat); !ok || i != MasaDuraklat {
		t.Error("baslangicta (durum yok) duraklat")
	}
	// pencere acik ve kamera acik: "Pencereyi kapat", "Kamerayı kapat" (her zaman etkin)
	d.Masa = &MasaGosterim{Pencere: true, Kamera: true, KameraVar: true, Mikrofon: true, IzinVar: true}
	m = menuKur(d)
	if _, ok := eylemBul(m, eylemPencereAc); ok {
		t.Error("pencere acikken 'Pencereyi aç' gorunmemeli")
	}
	for _, e := range []menuEylemi{eylemPencereKapat, eylemKameraKapat} {
		if o, ok := eylemBul(m, e); !ok || !o.Etkin {
			t.Errorf("eylem %d etkin olmali", e)
		}
	}
	if i, ok := masaIslemi(d, eylemKameraKapat); !ok || i != MasaKameraKapat {
		t.Error("kamera kapat")
	}
	if i, ok := masaIslemi(d, eylemPencereKapat); !ok || i != MasaKapat {
		t.Error("pencere kapat")
	}
	// masa islemi olmayan ayar
	if _, ok := masaIslemi(durumOzeti{}, eylemPencereKapat); ok {
		t.Error("masasiz ayarda islem olmamali")
	}
	// Ayrinti ve Durdur masa islemi degildir
	if _, ok := masaIslemi(d, eylemAyrinti); ok {
		t.Error("ayrinti masa islemi degil")
	}
}

func TestMenuDurdurVeServis(t *testing.T) {
	simdi := time.Now()
	d := ozet(simdi)
	d.Son.Durum.Kod = &oturumipc.KodDurumu{Islem: protokol.IslemKaldir, Bitis: simdi.Add(time.Minute)}
	o, ok := eylemBul(menuKur(d), eylemDurdur)
	if !ok || !o.Etkin || o.Metin != "Durdur…" || !strings.HasPrefix(o.Deger, "kaldırma kodu · ") {
		t.Fatalf("durdur: %+v %v", o, ok)
	}
	// suresi dolmus kod: Durdur yok
	d.Simdi = simdi.Add(2 * time.Minute)
	if _, ok := eylemBul(menuKur(d), eylemDurdur); ok {
		t.Error("suresi dolmus kodla Durdur gorunmemeli")
	}
	// servis yok: durum satiri, kisa durum, ad yerine sabit alt satir
	m := menuKur(durumOzeti{Ayar: Ayar{Surum: "1.0"}, Simdi: simdi})
	if m.Durum != "Servis yok" || m.DurumTon != tonHata || m.Ogeler[0].Metin != "Durum" || m.Ogeler[0].Deger != "Servisle bağlantı yok" {
		t.Fatalf("servis yok: %+v", m)
	}
	for _, c := range []struct {
		g    Gosterim
		kisa string
	}{
		{Gosterim{Servis: true, Durum: &oturumipc.Durum{Ayrildi: "kayitsiz"}}, "Kayıtsız"},
		{Gosterim{Servis: true, Durum: &oturumipc.Durum{Ayrildi: "kimlik_iptal"}}, "İptal"},
		{Gosterim{Servis: true, Durum: &oturumipc.Durum{Ayrildi: "ag"}}, "Bağlı değil"},
	} {
		if k, _ := kisaDurum(c.g); k != c.kisa {
			t.Errorf("kisa durum %q, beklenen %q", k, c.kisa)
		}
	}
}

func TestKlavyeGezintisi(t *testing.T) {
	m := menuModeli{Ogeler: []menuOgesi{
		{Tur: ogeBilgi}, {Tur: ogeEylem, Etkin: true}, {Tur: ogeEylem, Etkin: false}, {Tur: ogeAyirici}, {Tur: ogeEylem, Etkin: true},
	}}
	if sonrakiEtkin(m, -1, 1) != 1 || sonrakiEtkin(m, 1, 1) != 4 || sonrakiEtkin(m, 4, 1) != 1 {
		t.Error("asagi: soluk ve bilgi satirlari atlanmali, sarmali")
	}
	if sonrakiEtkin(m, -1, -1) != 4 || sonrakiEtkin(m, 4, -1) != 1 || sonrakiEtkin(m, 1, -1) != 4 {
		t.Error("yukari")
	}
	if sonrakiEtkin(menuModeli{Ogeler: []menuOgesi{{Tur: ogeBilgi}}}, -1, 1) != -1 || sonrakiEtkin(menuModeli{}, -1, 1) != -1 {
		t.Error("etkin yoksa -1")
	}
}

func TestIpucu(t *testing.T) {
	d := ozet(time.Now())
	if s := ipucuMetni(d); s != "Maestro Ajan: Maestro'ya bağlı (Ana PC) · mikrofon dinleniyor (çift alkış)" {
		t.Fatalf("ipucu: %q", s)
	}
	d.Kullanim = &KullanimGosterim{Kullaniyor: true}
	if s := ipucuMetni(d); s != "Maestro Ajan: Maestro bu bilgisayarı kullanıyor" {
		t.Fatalf("kullanim ipucu: %q", s)
	}
	d.Son.Durum.Ad = strings.Repeat("ç", 200)
	d.Kullanim = nil
	if n := len([]rune(ipucuMetni(d))); n != 120 {
		t.Fatalf("ipucu 120 harfe kisaltilmali: %d", n)
	}
}

func satirBul(m ayrintiModeli, etiket string) (ayrintiSatiri, bool) {
	for _, s := range m.Satirlar {
		if s.Etiket == etiket {
			return s, true
		}
	}
	return ayrintiSatiri{}, false
}

func TestAyrintiIcerigi(t *testing.T) {
	simdi := time.Now()
	d := ozet(simdi)
	d.Son.Durum.Kod = &oturumipc.KodDurumu{Islem: protokol.IslemDurdur, Bitis: simdi.Add(time.Minute)}
	d.Son.Durum.Onplan = true
	m := ayrintiKur(d)
	if m.Alt != "Ayrıntı · Ana PC" || m.Durum != "Bağlı" {
		t.Fatalf("baslik: %+v", m)
	}
	beklenen := map[string]string{"Durum": "Maestro'ya bağlı", "Ad": "Ana PC", "Kimlik": "aj_1", "Sürüm": "0.7.16", "Son görülme": "şimdi (bağlı)",
		"Merkez": "wss://m/ajan", "Oturum 2": "deniz · kilitli", "Son görev": "-", "Mikrofon": "kullanılıyor", "Pencere": "kapalı"}
	for e, v := range beklenen {
		if s, ok := satirBul(m, e); !ok || s.Deger != v {
			t.Errorf("%s: %q (%v), beklenen %q", e, s.Deger, ok, v)
		}
	}
	if s, _ := satirBul(m, "Kimlik"); !s.Kopyala || !s.Mono {
		t.Error("kimlik kopyalanabilir ve es aralikli olmali")
	}
	if s, ok := satirBul(m, "Kod"); !ok || !strings.Contains(s.Deger, "Geçerli durdurma kodu var") || s.Ton != tonUyari {
		t.Errorf("kod satiri: %+v", s)
	}
	// izinler: Konusma acik, Dinleme kapali, El acik
	var cip []izinCipi
	for _, s := range m.Satirlar {
		if s.Tur == satirIzin {
			cip = s.Cipler
		}
	}
	if len(cip) != 3 || cip[0] != (izinCipi{"Konuşma", "açık", tonIyi}) || cip[1] != (izinCipi{"Dinleme", "kapalı", tonHata}) || cip[2] != (izinCipi{"El", "açık", tonIyi}) {
		t.Errorf("izin cipleri: %+v", cip)
	}
	onplan := false
	for _, s := range m.Satirlar {
		if s.Deger == "Önplan (geliştirme) kipi" {
			onplan = true
		}
	}
	if !onplan {
		t.Error("onplan kipi yazilmali")
	}
	// izin bilinmiyor (eski merkez) ve masa izinleri yalniz masa durumunda
	d.Son.Durum.Izinler = nil
	d.Masa = nil
	for _, c := range izinCipleri(izinler(d)) {
		if c.Durum != "bilinmiyor" {
			t.Errorf("izin yokken bilinmiyor: %+v", c)
		}
	}
	d.Masa = &MasaGosterim{IzinVar: true, MasaIzni: true, DinlemeIzni: true}
	if c := izinCipleri(izinler(d)); c[0].Durum != "açık" || c[1].Durum != "açık" || c[2].Durum != "kapalı" {
		t.Errorf("masa durumundan izinler: %+v", c)
	}
	// bagli degilken son gorulme son bagli an
	d.Son.Durum.Bagli = false
	d.SonBagli = time.Date(2026, 12, 1, 9, 8, 7, 0, time.Local)
	if s, _ := satirBul(ayrintiKur(d), "Son görülme"); s.Deger != "09:08:07" {
		t.Errorf("son gorulme: %q", s.Deger)
	}
}

func TestDurdurIcerigi(t *testing.T) {
	simdi := time.Now()
	d := ozet(simdi)
	if m := durdurKur(d); len(m.Satirlar) != 1 || !strings.Contains(m.Satirlar[0].Deger, "geçerli bir durdurma ya da kaldırma kodu yok") {
		t.Fatalf("kodsuz: %+v", m)
	}
	d.Son.Durum.Kod = &oturumipc.KodDurumu{Islem: protokol.IslemDurdur, Bitis: simdi.Add(time.Minute)}
	m := durdurKur(d)
	var komutlar []string
	for _, s := range m.Satirlar {
		if s.Tur == satirKomut {
			if !s.Kopyala || !s.Mono {
				t.Error("komut kopyalanabilir ve es aralikli olmali")
			}
			komutlar = append(komutlar, s.Deger)
		}
	}
	if len(komutlar) != 1 || komutlar[0] != `"C:\M\maestro-ajan-istemci.exe" durdur --kod <KOD>` {
		t.Fatalf("durdur komutu: %q", komutlar)
	}
	d.Son.Durum.Kod.Islem = protokol.IslemKaldir
	d.Ayar.Exe = ""
	m = durdurKur(d)
	komutlar = nil
	for _, s := range m.Satirlar {
		if s.Tur == satirKomut {
			komutlar = append(komutlar, s.Deger)
		}
	}
	if m.Alt != "Kaldırma" || len(komutlar) != 2 || !strings.HasSuffix(komutlar[1], `" kaldir --kod <KOD>`) || !strings.HasPrefix(komutlar[0], `"maestro-ajan-istemci.exe"`) {
		t.Fatalf("kaldir: %+v", komutlar)
	}
}

func TestSarmala(t *testing.T) {
	olc := func(s string) int { return len([]rune(s)) }
	if l := sarmala("bir iki üç dört", 7, olc); strings.Join(l, "|") != "bir iki|üç dört" {
		t.Errorf("sozcuk: %q", l)
	}
	if l := sarmala(`"C:\Program Files\Maestro\maestro-ajan-istemci.exe" durdur`, 20, olc); strings.Join(l, "|") != `"C:\Program|Files\Maestro\|maestro-ajan-|istemci.exe" durdur` {
		t.Errorf("yol: %q", l)
	}
	if l := sarmala("abcdefghij", 4, olc); strings.Join(l, "|") != "abcd|efgh|ij" {
		t.Errorf("harf: %q", l)
	}
	if l := sarmala("", 10, olc); len(l) != 1 {
		t.Errorf("bos: %q", l)
	}
	for _, s := range sarmala(strings.Repeat("uzun-sozcuk ", 20), 15, olc) {
		if olc(s) > 15 {
			t.Errorf("sigmayan satir: %q", s)
		}
	}
}

func TestAcilirKonum(t *testing.T) {
	mon := dikdortgen{0, 0, 1920, 1080}
	for _, c := range []struct {
		ad             string
		cal            dikdortgen
		ix, iy, bx, by int
		monitor        dikdortgen
	}{
		{"alt", dikdortgen{0, 0, 1920, 1032}, 1800, 1050, 1920 - 8 - 300, 1032 - 8 - 400, mon},
		{"alt orta", dikdortgen{0, 0, 1920, 1032}, 900, 1050, 900 - 150, 1032 - 8 - 400, mon},
		{"ust", dikdortgen{0, 48, 1920, 1080}, 1800, 20, 1920 - 8 - 300, 48 + 8, mon},
		{"sol", dikdortgen{60, 0, 1920, 1080}, 30, 500, 60 + 8, 500 - 200, mon},
		{"sol, alta yakin", dikdortgen{60, 0, 1920, 1080}, 30, 1000, 60 + 8, 1080 - 8 - 400, mon},
		{"sag", dikdortgen{0, 0, 1860, 1080}, 1890, 300, 1860 - 8 - 300, 300 - 200, mon},
		{"sag ust kose", dikdortgen{0, 0, 1860, 1080}, 1890, 10, 1860 - 8 - 300, 8, mon},
		{"otomatik gizli (alt)", dikdortgen{0, 0, 1920, 1080}, 1800, 1079, 1920 - 8 - 300, 1080 - 8 - 400, mon},
		{"ikinci monitor solda, eksi koordinat", dikdortgen{-2560, 0, 0, 1392}, -100, 1420, -8 - 300, 1392 - 8 - 400, dikdortgen{-2560, 0, 0, 1440}},
	} {
		x, y := acilirKonum(c.ix, c.iy, c.monitor, c.cal, 300, 400, 8)
		if x != c.bx || y != c.by {
			t.Errorf("%s: (%d,%d), beklenen (%d,%d)", c.ad, x, y, c.bx, c.by)
		}
		if x < c.cal.Sol || y < c.cal.Ust || x+300 > c.cal.Sag || y+400 > c.cal.Alt {
			t.Errorf("%s: calisma alaninin disinda", c.ad)
		}
	}
	// yuzey calisma alanindan buyukse ust/sol kenara yaslanir
	if x, y := acilirKonum(10, 10, mon, dikdortgen{0, 0, 200, 200}, 300, 400, 8); x != 8 || y != 8 {
		t.Errorf("buyuk yuzey: %d %d", x, y)
	}
}

func TestMenuYerlesimiVeIsabet(t *testing.T) {
	m := menuKur(ozet(time.Now()))
	for _, olcek := range []float64{1, 1.25, 1.5, 2, 3} {
		kutular, g, y := menuYerlesimi(m, olcek)
		if g != px(menuGenislik, olcek) || len(kutular) != len(m.Ogeler) {
			t.Fatalf("%.2f: genislik %d", olcek, g)
		}
		onceki := px(menuBasBoyu, olcek)
		for i, k := range kutular {
			if k.Ust < onceki || k.Alt <= k.Ust {
				t.Fatalf("%.2f: %d. kutu sirasiz: %+v", olcek, i, k)
			}
			onceki = k.Alt
			ix, iy := k.Sol+k.genislik()/2, k.Ust+k.yukseklik()/2
			o := m.Ogeler[i]
			if want := o.Tur == ogeEylem && o.Etkin; (menuIsabet(m, kutular, ix, iy) == i) != want {
				t.Errorf("%.2f: %d. satir isabeti", olcek, i)
			}
		}
		if y <= onceki || menuIsabet(m, kutular, g/2, 2) != -1 {
			t.Errorf("%.2f: baslik tiklanmaz, yukseklik %d", olcek, y)
		}
	}
}

func TestAyrintiYerlesimi(t *testing.T) {
	olc := func(s string, _ yaziStili) int { return 8 * len([]rune(s)) }
	d := ozet(time.Now())
	d.Masa.KameraVar = true
	d.Masa.IzinVar = true // el izni kapali: uzun kamera metni sarilir
	m := ayrintiKur(d)
	y := ayrintiYerles(m, 1.5, olc)
	if y.G != px(aGenislikIk, 1.5) || len(y.Satirlar) != len(m.Satirlar) {
		t.Fatalf("yerlesim: %+v", y)
	}
	ki := -1
	for i, s := range m.Satirlar {
		if s.Etiket == "Kimlik" {
			ki = i
		}
		if s.Etiket == "Kamera" {
			if len(y.Sarilmis[i]) < 2 {
				t.Errorf("uzun kamera metni sarilmali: %q", y.Sarilmis[i])
			}
		}
	}
	k, ok := y.Kopyala[ki]
	if !ok || len(y.Kopyala) != 1 {
		t.Fatalf("yalniz kimlikte kopyala: %v", y.Kopyala)
	}
	if h := ayrintiIsabet(y, (k.Sol+k.Sag)/2, (k.Ust+k.Alt)/2); h != (ayrintiHedefi{Tur: hedefKopyala, Sira: ki}) {
		t.Errorf("kopyala isabeti: %+v", h)
	}
	if h := ayrintiIsabet(y, (y.KapatDugme.Sol+y.KapatDugme.Sag)/2, (y.KapatDugme.Ust+y.KapatDugme.Alt)/2); h.Tur != hedefKapatDugme {
		t.Errorf("Kapat dugmesi: %+v", h)
	}
	if y.Baslik.icinde((y.Kapat.Sol+y.Kapat.Sag)/2, (y.Kapat.Ust+y.Kapat.Alt)/2) {
		t.Error("x dugmesi surukleme alaninda olmamali")
	}
	if y.KapatDugme.Alt > y.Y {
		t.Error("Kapat dugmesi pencerenin icinde olmali")
	}
	// iki sutun: sol (ajan) ve sag (izinler, masa, kullanim) satirlari ust uste binmez
	for i, s := range m.Satirlar {
		k := y.Satirlar[i]
		if (s.Sutun == 1) != (k.Sol > y.G/2) {
			t.Errorf("%d. satir yanlis sutunda: %+v %+v", i, s, k)
		}
		for j := i + 1; j < len(m.Satirlar); j++ {
			if o := y.Satirlar[j]; k.Sol < o.Sag && o.Sol < k.Sag && k.Ust < o.Alt && o.Ust < k.Alt {
				t.Errorf("%d ve %d. satir ust uste", i, j)
			}
		}
	}
	// 150 % olcekte 1080p calisma alanina (688 DIP) sigar
	if y.Y > px(640, 1.5) {
		t.Errorf("ayrinti penceresi cok uzun: %d px", y.Y)
	}
	// durdurma penceresi tek sutun
	d.Son.Durum.Kod = &oturumipc.KodDurumu{Islem: protokol.IslemDurdur, Bitis: d.Simdi.Add(time.Minute)}
	if yd := ayrintiYerles(durdurKur(d), 1, olc); yd.G != px(aGenislik, 1) {
		t.Errorf("durdur tek sutun: %d", yd.G)
	}
}

func TestVektor(t *testing.T) {
	tv := yeniTuval(40, 40)
	tv.doldur(pYuzey1)
	tv.ucgen(5, 5, 35, 20, 5, 35, 0, pCyan, 1)
	if c := tv.renk(15, 20); c != pCyan {
		t.Errorf("ucgenin ici dolu olmali: %+v", c)
	}
	if c := tv.renk(35, 35); c != pYuzey1 {
		t.Errorf("ucgenin disi bos olmali: %+v", c)
	}
	tv.doldur(pYuzey1)
	tv.yuvarlakDikdortgen(0, 0, 40, 40, 12, pAmber, 1)
	if tv.renk(20, 20) != pAmber || tv.renk(0, 0) != pYuzey1 {
		t.Error("yuvarlak dikdortgen: orta dolu, kose bos")
	}
	tv.doldur(pYuzey1)
	tv.halka(20, 20, 10, 2, pEmerald, 1)
	if tv.renk(20, 20) != pYuzey1 || tv.renk(30, 20) == pYuzey1 {
		t.Error("halka: orta bos, cevre dolu")
	}
	// her simge cizilir ve kutusunun icinde kalir
	for s := simgePencere; s <= simgeKapat; s++ {
		tv.doldur(pYuzey1)
		simgeCiz(tv, s, 20, 20, 32, pMetin, pYuzey1)
		dolu := 0
		for y := 0; y < 40; y++ {
			for x := 0; x < 40; x++ {
				if tv.renk(x, y) != pYuzey1 {
					dolu++
					if x < 3 || y < 3 || x > 37 || y > 37 {
						t.Errorf("simge %d kutunun disina tasiyor (%d,%d)", s, x, y)
					}
				}
			}
		}
		if dolu < 20 {
			t.Errorf("simge %d cizilmemis (%d piksel)", s, dolu)
		}
	}
}
