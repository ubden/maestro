package tepsi

import (
	"strings"
	"testing"
	"time"
	"unicode/utf8"
)

// Mikrofon secimi ve sessiz mikrofon uyarisi: tepsi yalniz
// gosterir (secim konsoldan); uyari menude aygit adiyla, ayrinti
// penceresinde aygit, secim ve son taban; simgede sag ust Amber.

const dizi = "Mikrofon Dizisi (Dijital Mikrofonlar için Intel® Smart Sound Teknolojisi)"

func sessizOzet() durumOzeti {
	d := ozet(time.Now())
	d.Masa = &MasaGosterim{Kip: "mikrofon_sessiz", Aciklama: "mikrofon ses vermiyor: " + dizi, Mikrofon: true, Acilabilir: true,
		MikAygit: dizi, MikSessiz: true, MikTaban: -119, MikTabanVar: true}
	return d
}

func TestMenuMikrofonUyarisi(t *testing.T) {
	m := menuKur(sessizOzet())
	var uyari, bilgi *menuOgesi
	for i, o := range m.Ogeler {
		switch {
		case o.Tur == ogeDurum && strings.HasPrefix(o.Metin, "Mikrofon ses vermiyor: "):
			uyari = &m.Ogeler[i]
		case o.Tur == ogeBilgi && o.Metin == "Mikrofon":
			bilgi = &m.Ogeler[i]
		case o.Tur == ogeDurum && strings.HasPrefix(o.Metin, "mikrofon ses vermiyor"):
			t.Errorf("uyari varken kisa durum satiri yinelenmemeli: %+v", o)
		}
	}
	if uyari == nil || uyari.Metin != "Mikrofon ses vermiyor: "+dizi+". Kapak kapalı ya da mikrofon tuşu kapalı olabilir." ||
		uyari.Ton != tonUyari || uyari.MetinTon != tonUyari || !uyari.Sar {
		t.Fatalf("uyari satiri: %+v", uyari)
	}
	if bilgi == nil || bilgi.Deger != dizi {
		t.Fatalf("mikrofon bilgi satiri: %+v", bilgi)
	}
	if masaIsareti(sessizOzet().Masa) != IsaretMikSessiz {
		t.Fatal("simge isareti Amber olmali")
	}
	if ip := ipucuMetni(sessizOzet()); !strings.Contains(ip, "MİKROFON SES VERMİYOR") {
		t.Fatalf("ipucu: %q", ip)
	}
	// Pencere acikken durum satiri pencereyi soyler, uyari altinda.
	d := sessizOzet()
	d.Masa.Pencere, d.Masa.Aciklama = true, "masa penceresi açık"
	m = menuKur(d)
	var sira []string
	for _, o := range m.Ogeler {
		if o.Tur == ogeDurum {
			sira = append(sira, o.Metin)
		}
	}
	if len(sira) < 2 || sira[0] != "masa penceresi açık" || !strings.HasPrefix(sira[1], "Mikrofon ses vermiyor") {
		t.Fatalf("pencere acikken: %q", sira)
	}
	if masaIsareti(d.Masa) != IsaretPencere {
		t.Fatal("pencere acikken pencere isareti")
	}
	// Uyari yokken uyari satiri yok; mikrofon satiri Windows varsayilanini da gosterir.
	d = ozet(time.Now())
	d.Masa.MikAygit = "Mikrofon (C920)"
	for _, o := range menuKur(d).Ogeler {
		if strings.HasPrefix(o.Metin, "Mikrofon ses vermiyor") || strings.Contains(o.Metin, "takılı değil") {
			t.Fatalf("beklenmeyen uyari: %+v", o)
		}
	}
}

func TestMenuSeciliYedek(t *testing.T) {
	d := ozet(time.Now())
	d.Masa.MikAygit, d.Masa.MikSecim, d.Masa.MikYedek = dizi, "Mikrofon (HD Pro Webcam C920)", true
	var bulundu bool
	for _, o := range menuKur(d).Ogeler {
		if o.Tur == ogeDurum && o.Metin == "Seçili mikrofon takılı değil (Mikrofon (HD Pro Webcam C920)); Windows varsayılanı dinleniyor." && o.Ton == tonUyari && o.Sar {
			bulundu = true
		}
	}
	if !bulundu {
		t.Fatal("yedek uyarisi menude olmali")
	}
	a := ayrintiKur(d)
	for _, s := range a.Satirlar {
		if s.Etiket == "Seçim" && (s.Ton != tonUyari || !strings.Contains(s.Deger, "takılı değil")) {
			t.Fatalf("secim satiri: %+v", s)
		}
	}
}

// TestMenuSar: uzun durum satiri genislige gore bolunur; ilk satir noktayi
// tasir, sonrakiler Devam (noktasiz); diger satirlar ve sira korunur.
func TestMenuSar(t *testing.T) {
	m := menuKur(sessizOzet())
	olc := func(s string) int { return 7 * utf8.RuneCountInString(s) }
	s := menuSar(m, 240, olc)
	if len(s.Ogeler) <= len(m.Ogeler) {
		t.Fatalf("uzun satir bolunmeli: %d -> %d", len(m.Ogeler), len(s.Ogeler))
	}
	var parcalar []string
	for i, o := range s.Ogeler {
		if o.Sar {
			t.Fatalf("sarilmis modelde Sar kalmamali: %+v", o)
		}
		if olc(o.Metin) > 240 && o.Tur == ogeDurum {
			t.Errorf("satir sigmiyor: %q", o.Metin)
		}
		if o.MetinTon == tonUyari {
			parcalar = append(parcalar, o.Metin)
			if ilk := len(parcalar) == 1; ilk == o.Devam || (ilk && o.Ton != tonUyari) || (!ilk && o.Ton != tonYok) {
				t.Errorf("%d: nokta/devam yanlis: %+v", i, o)
			}
		}
	}
	if strings.Join(parcalar, " ") != mikSessizMetni(dizi) {
		t.Fatalf("parcalar birlesince metin: %q", strings.Join(parcalar, " "))
	}
	// Eylemler ayni sirada (isabet ve klavye sarilmis modelle calisir).
	var e1, e2 []menuEylemi
	for _, o := range m.Ogeler {
		if o.Tur == ogeEylem {
			e1 = append(e1, o.Eylem)
		}
	}
	for _, o := range s.Ogeler {
		if o.Tur == ogeEylem {
			e2 = append(e2, o.Eylem)
		}
	}
	if len(e1) != len(e2) {
		t.Fatalf("eylemler: %v %v", e1, e2)
	}
	for i := range e1 {
		if e1[i] != e2[i] {
			t.Fatalf("eylem sirasi: %v %v", e1, e2)
		}
	}
	// Sarilacak satir yoksa model aynen (ayni dilim) doner.
	z := ozet(time.Now())
	zm := menuKur(z)
	if zs := menuSar(zm, 240, olc); &zs.Ogeler[0] != &zm.Ogeler[0] {
		t.Fatal("sarilacak satir yokken model kopyalanmamali")
	}
	// Devam satiri daha alcaktir.
	if ogeBoyu(menuOgesi{Tur: ogeDurum, Devam: true}) >= ogeBoyu(menuOgesi{Tur: ogeDurum}) {
		t.Fatal("devam satiri daha alcak olmali")
	}
}

func TestAyrintiMikrofon(t *testing.T) {
	a := ayrintiKur(sessizOzet())
	deger := map[string]ayrintiSatiri{}
	var uyari *ayrintiSatiri
	for i, s := range a.Satirlar {
		if _, var_ := deger[s.Etiket]; s.Tur == satirDeger && s.Sutun == 1 && !var_ {
			deger[s.Etiket] = s // ilk "Durum" MASA'nin (KULLANIM'inki sonra)
		}
		if s.Tur == satirMetin && strings.HasPrefix(s.Deger, "Mikrofon ses vermiyor: ") {
			uyari = &a.Satirlar[i]
		}
	}
	if uyari == nil || uyari.Ton != tonUyari || uyari.Deger != mikSessizMetni(dizi) {
		t.Fatalf("ayrinti uyarisi: %+v", uyari)
	}
	if s := deger["Aygıt"]; s.Deger != dizi+" (Windows varsayılanı)" {
		t.Fatalf("aygit: %+v", s)
	}
	if s := deger["Seçim"]; s.Deger != "Windows varsayılanı (konsoldan seçilir)" || s.Ton != tonYok {
		t.Fatalf("secim: %+v", s)
	}
	if s := deger["Taban"]; s.Deger != "-119 dBFS (son ölçülen saniye)" || s.Ton != tonUyari {
		t.Fatalf("taban: %+v", s)
	}
	if s := deger["Durum"]; s.Ton != tonUyari {
		t.Fatalf("durum uyari renginde olmali: %+v", s)
	}
	// Olculmemis taban: "-".
	d := ozet(time.Now())
	for _, s := range ayrintiKur(d).Satirlar {
		if s.Etiket == "Taban" && s.Deger != "-" {
			t.Fatalf("olculmemis taban: %+v", s)
		}
	}
}

func TestMikSessizNoktasi(t *testing.T) {
	l := noktalar(true, IsaretMikSessiz)
	if len(l) != 2 || l[1].x != 0.79 || l[1].y != 0.21 || l[1].renk != renkBagliDeg || l[1].merkez {
		t.Fatalf("sag ust Amber nokta: %+v", l)
	}
	if string(Ikon(true, IsaretMikSessiz)) == string(Ikon(true, IsaretMikrofon)) {
		t.Fatal("simge mikrofon simgesinden farkli olmali")
	}
}
