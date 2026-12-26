package koruma

import (
	"encoding/json"
	"errors"
	"os"
	"reflect"
	"strings"
	"testing"

	"github.com/ubden/maestro/protokol"
)

const sinamaProgram = `C:\Program Files\Maestro\maestro-ajan-istemci.exe`

// sahteDuvar, bellekteki kural deposudur.
type sahteDuvar struct {
	kurallar []Kural
	// tekSil: Remove yinelenen adlardan yalniz ilkini siler (gercek
	// davranis belgelenmedigi icin iki durum da sinanir).
	tekSil   bool
	okuHata  error
	ekleHata error
	silHata  error
	// bozukEkle: Ekle kurali yanlis programla saklar (dogrulama sinamasi).
	bozukEkle bool
	ozet      DuvarOzeti
	eklenen   []Kural
	silinen   []string
}

func (d *sahteDuvar) Kurallar(adlar ...string) ([]Kural, error) {
	if d.okuHata != nil {
		return nil, d.okuHata
	}
	var l []Kural
	for _, k := range d.kurallar {
		for _, a := range adlar {
			if strings.EqualFold(k.Ad, a) {
				l = append(l, k)
				break
			}
		}
	}
	return l, nil
}

func (d *sahteDuvar) Ekle(k Kural) error {
	if d.ekleHata != nil {
		return d.ekleHata
	}
	d.eklenen = append(d.eklenen, k)
	if d.bozukEkle {
		k.Program = `C:\baska.exe`
	}
	d.kurallar = append(d.kurallar, k)
	return nil
}

func (d *sahteDuvar) Sil(ad string) error {
	if d.silHata != nil {
		return d.silHata
	}
	d.silinen = append(d.silinen, ad)
	var kalan []Kural
	silindi := false
	for _, k := range d.kurallar {
		if strings.EqualFold(k.Ad, ad) && !(d.tekSil && silindi) {
			silindi = true
			continue
		}
		kalan = append(kalan, k)
	}
	d.kurallar = kalan
	return nil
}

func (d *sahteDuvar) Ozet() (DuvarOzeti, error) { return d.ozet, nil }

// gercekOrnekler, testdata/kural-ornekleri.json'daki (gercek Windows
// kurallarinin biciminde uydurma, yalniz sistem yollu) kurallardir.
func gercekOrnekler(t *testing.T) []Kural {
	t.Helper()
	ham, err := os.ReadFile("testdata/kural-ornekleri.json")
	if err != nil {
		t.Fatal(err)
	}
	var l []struct {
		Ad, HamProgram           string
		Yon, Eylem, Profil, Prot int
		Etkin                    bool
	}
	if err := json.Unmarshal(ham, &l); err != nil {
		t.Fatal(err)
	}
	var k []Kural
	for _, o := range l {
		k = append(k, Kural{Ad: o.Ad, Program: o.HamProgram, Yon: o.Yon, Eylem: o.Eylem, Profiller: o.Profil, Protokol: o.Prot, Etkin: o.Etkin})
	}
	if len(k) == 0 {
		t.Fatal("örnek kural yok")
	}
	return k
}

type satirlar []string

func (s *satirlar) yaz(x string) { *s = append(*s, x) }

func TestIstenenKurallar(t *testing.T) {
	l := IstenenKurallar(sinamaProgram)
	if len(l) != 2 {
		t.Fatalf("%d kural", len(l))
	}
	giden, gelen := l[0], l[1]
	if giden.Ad != KuralGiden || giden.Yon != YonGiden || giden.Profiller != ProfilHepsi {
		t.Errorf("giden: %#v", giden)
	}
	// Gelen: yalniz Ozel ve Etki alani; Genel YOK.
	if gelen.Ad != KuralGelen || gelen.Yon != YonGelen || gelen.Profiller != ProfilEtkiAlani|ProfilOzel || gelen.Profiller&ProfilGenel != 0 {
		t.Errorf("gelen: %#v", gelen)
	}
	for _, k := range l {
		if k.Program != sinamaProgram || k.Eylem != EylemIzin || !k.Etkin || k.Grup != KuralGrubu || k.Aciklama == "" {
			t.Errorf("kural: %#v", k)
		}
	}
	// Gelen izin yalniz UDP (yerel ag kesfi); ajan disaridan TCP dinlemez.
	if giden.Protokol != ProtokolHepsi || gelen.Protokol != ProtokolUDP {
		t.Errorf("protokoller: giden %d, gelen %d", giden.Protokol, gelen.Protokol)
	}
}

func TestDuvarYokEkler(t *testing.T) {
	diger := gercekOrnekler(t)
	d := &sahteDuvar{kurallar: append([]Kural(nil), diger...)}
	var s satirlar
	sonuc := DuvarSagla(d, sinamaProgram, s.yaz)
	if sonuc.Durum != protokol.KorumaEklendi {
		t.Fatalf("durum %s (%s)", sonuc.Durum, sonuc.Ayrinti)
	}
	if !reflect.DeepEqual(d.eklenen, IstenenKurallar(sinamaProgram)) || len(d.silinen) != 0 {
		t.Fatalf("eklenen %#v, silinen %v", d.eklenen, d.silinen)
	}
	if len(s) != 2 || !strings.HasPrefix(s[0], "güvenlik duvarı kuralı eklendi: Maestro Ajan (giden)") {
		t.Fatalf("günlük: %q", s)
	}
	// Baska kurallara dokunulmadi.
	if !reflect.DeepEqual(d.kurallar[:len(diger)], diger) {
		t.Fatal("başka kurallar değişti")
	}
	// Ikinci calistirma: degisiklik yok.
	s = nil
	sonuc = DuvarSagla(d, sinamaProgram, s.yaz)
	if sonuc.Durum != protokol.KorumaVar || len(d.eklenen) != 2 || len(s) != 0 {
		t.Fatalf("ikinci: %s, eklenen %d, günlük %q", sonuc.Durum, len(d.eklenen), s)
	}
}

func TestDuvarDogruysaDokunmaz(t *testing.T) {
	var mevcut []Kural
	for _, k := range IstenenKurallar(sinamaProgram) {
		// Depodan okunan bicim: buyuk/kucuk harf farki, ortam degiskeni
		// acilmis yol, giden icin profil 7 (ALL yerine uc bit).
		k.Program = strings.ToUpper(k.Program)
		if k.Yon == YonGiden {
			k.Profiller = 7
		}
		mevcut = append(mevcut, k)
	}
	d := &sahteDuvar{kurallar: append(gercekOrnekler(t), mevcut...)}
	var s satirlar
	sonuc := DuvarSagla(d, sinamaProgram, s.yaz)
	if sonuc.Durum != protokol.KorumaVar || len(d.eklenen)+len(d.silinen) != 0 || len(s) != 0 {
		t.Fatalf("%s, eklenen %d, silinen %v, günlük %q", sonuc.Durum, len(d.eklenen), d.silinen, s)
	}
	if sonuc.Ayrinti != "iki kural var" {
		t.Fatalf("ayrıntı %q", sonuc.Ayrinti)
	}
}

func TestDuvarYanlisYoluDuzeltir(t *testing.T) {
	ist := IstenenKurallar(sinamaProgram)
	eski := ist[0]
	eski.Program = `D:\Eski\Maestro\maestro-ajan-istemci.exe` // yeniden kurulumdan kalan
	diger := gercekOrnekler(t)
	d := &sahteDuvar{kurallar: append(append([]Kural(nil), diger...), eski, ist[1])}
	var s satirlar
	sonuc := DuvarSagla(d, sinamaProgram, s.yaz)
	if sonuc.Durum != protokol.KorumaDuzeltildi {
		t.Fatalf("durum %s (%s)", sonuc.Durum, sonuc.Ayrinti)
	}
	if !reflect.DeepEqual(d.silinen, []string{KuralGiden}) || len(d.eklenen) != 1 || d.eklenen[0] != ist[0] {
		t.Fatalf("silinen %v, eklenen %#v", d.silinen, d.eklenen)
	}
	if len(s) != 1 || !strings.Contains(s[0], "düzeltildi") || !strings.Contains(s[0], `D:\Eski`) {
		t.Fatalf("günlük %q", s)
	}
	// Gelen kurala ve baska kurallara dokunulmadi.
	gelen, _ := d.Kurallar(KuralGelen)
	if len(gelen) != 1 || gelen[0] != ist[1] {
		t.Fatalf("gelen %#v", gelen)
	}
	baska := 0
	for _, k := range d.kurallar {
		if k.Ad != KuralGiden && k.Ad != KuralGelen {
			baska++
		}
	}
	if baska != len(diger) {
		t.Fatalf("başka kural sayısı %d; beklenen %d", baska, len(diger))
	}
}

func TestDuvarGenelProfildeGelenDuzeltilir(t *testing.T) {
	ist := IstenenKurallar(sinamaProgram)
	gelen := ist[1]
	gelen.Profiller = ProfilHepsi // Genel dahil: istenmez
	d := &sahteDuvar{kurallar: []Kural{ist[0], gelen}}
	sonuc := DuvarSagla(d, sinamaProgram, func(string) {})
	if sonuc.Durum != protokol.KorumaDuzeltildi {
		t.Fatalf("durum %s", sonuc.Durum)
	}
	son, _ := d.Kurallar(KuralGelen)
	if len(son) != 1 || son[0].Profiller != ProfilEtkiAlani|ProfilOzel {
		t.Fatalf("gelen %#v", son)
	}
}

// Eski surumun butun protokollere acik gelen kurali ilk acilista daralir.
func TestDuvarEskiGelenKuralUDPyeDaralir(t *testing.T) {
	ist := IstenenKurallar(sinamaProgram)
	eski := ist[1]
	eski.Protokol = ProtokolHepsi
	d := &sahteDuvar{kurallar: []Kural{ist[0], eski}}
	if sonuc := DuvarSagla(d, sinamaProgram, func(string) {}); sonuc.Durum != protokol.KorumaDuzeltildi {
		t.Fatalf("durum %s", sonuc.Durum)
	}
	if son, _ := d.Kurallar(KuralGelen); len(son) != 1 || son[0].Protokol != ProtokolUDP {
		t.Fatalf("gelen %#v", son)
	}
}

func TestDuvarYinelenenleriTekeIndirir(t *testing.T) {
	for _, tekSil := range []bool{false, true} {
		ist := IstenenKurallar(sinamaProgram)
		d := &sahteDuvar{tekSil: tekSil, kurallar: []Kural{ist[0], ist[0], ist[0], ist[1]}}
		sonuc := DuvarSagla(d, sinamaProgram, func(string) {})
		if sonuc.Durum != protokol.KorumaDuzeltildi {
			t.Fatalf("tekSil=%v: durum %s (%s)", tekSil, sonuc.Durum, sonuc.Ayrinti)
		}
		for _, ad := range []string{KuralGiden, KuralGelen} {
			if l, _ := d.Kurallar(ad); len(l) != 1 {
				t.Fatalf("tekSil=%v: %s için %d kural", tekSil, ad, len(l))
			}
		}
	}
}

func TestDuvarHatalari(t *testing.T) {
	ist := IstenenKurallar(sinamaProgram)
	denemeler := []struct {
		ad    string
		d     *sahteDuvar
		durum string
		parca string
	}{
		{"ekleme reddi", &sahteDuvar{ekleHata: errors.New("HRESULT 0x80070005")}, protokol.KorumaHata, "eklenemedi"},
		{"hizmet yok", &sahteDuvar{okuHata: ErrDuvarYok}, protokol.KorumaYok, "çalışmıyor"},
		{"okuma hatası", &sahteDuvar{okuHata: errors.New("bozuk")}, protokol.KorumaHata, "okunamadı"},
		{"silme hatası", &sahteDuvar{kurallar: []Kural{{Ad: KuralGiden, Program: `C:\x.exe`}}, silHata: errors.New("ret")}, protokol.KorumaHata, "düzeltilemedi"},
		{"doğrulanamadı", &sahteDuvar{bozukEkle: true}, protokol.KorumaHata, "geri okumada"},
		{"program yok", &sahteDuvar{kurallar: ist}, protokol.KorumaHata, "program yolu"},
	}
	for _, d := range denemeler {
		program := sinamaProgram
		if d.ad == "program yok" {
			program = ""
		}
		s := DuvarSagla(d.d, program, func(string) {})
		if s.Durum != d.durum || !strings.Contains(s.Ayrinti, d.parca) {
			t.Errorf("%s: %s %q", d.ad, s.Durum, s.Ayrinti)
		}
	}
}

func TestDuvarOzetNotlari(t *testing.T) {
	d := &sahteDuvar{ozet: DuvarOzeti{Kapali: true, IlkeGecersizKilar: true}}
	s := DuvarSagla(d, sinamaProgram, func(string) {})
	if s.Durum != protokol.KorumaEklendi || !strings.Contains(s.Ayrinti, "kapalı (açılmadı)") || !strings.Contains(s.Ayrinti, "grup ilkesi") {
		t.Fatalf("%s %q", s.Durum, s.Ayrinti)
	}
}

func TestDuvarKaldirYalnizBizimkileri(t *testing.T) {
	ist := IstenenKurallar(sinamaProgram)
	baskaGelen := ist[1]
	baskaGelen.Program = `C:\Baska\program.exe`
	diger := gercekOrnekler(t)
	d := &sahteDuvar{kurallar: append(append([]Kural(nil), diger...), ist[0], baskaGelen)}
	var s satirlar
	n, not, err := DuvarKaldir(d, sinamaProgram, s.yaz)
	if err != nil || n != 1 {
		t.Fatalf("%d %v", n, err)
	}
	if !reflect.DeepEqual(d.silinen, []string{KuralGiden}) || !strings.Contains(not, KuralGelen) {
		t.Fatalf("silinen %v, not %q", d.silinen, not)
	}
	if len(s) != 1 || !strings.HasPrefix(s[0], "güvenlik duvarı kuralı kaldırıldı: Maestro Ajan (giden)") {
		t.Fatalf("günlük %q", s)
	}
	if len(d.kurallar) != len(diger)+1 {
		t.Fatalf("kalan %d", len(d.kurallar))
	}
	// Kural yoksa bir sey yapilmaz.
	d = &sahteDuvar{kurallar: append([]Kural(nil), diger...)}
	if n, not, err := DuvarKaldir(d, sinamaProgram, s.yaz); n != 0 || not != "" || err != nil || len(d.silinen) != 0 {
		t.Fatalf("boş: %d %q %v %v", n, not, err, d.silinen)
	}
}

func TestYolEsit(t *testing.T) {
	eski := ortamGenislet
	defer func() { ortamGenislet = eski }()
	ortamGenislet = func(s string) string { return strings.ReplaceAll(s, "%ProgramFiles%", `C:\Program Files`) }
	for _, d := range []struct {
		a, b string
		esit bool
	}{
		{sinamaProgram, strings.ToLower(sinamaProgram), true},
		{`C:\Program Files\Maestro\`, `c:/program files/maestro`, true},
		{`%ProgramFiles%\Maestro`, `C:\Program Files\Maestro`, true},
		{`C:\Program Files\Maestro`, `C:\Program Files\Maestro2`, false},
		{"", "", false},
		{`C:\`, `c:\`, true},
		{"System", "system", true},
	} {
		if YolEsit(d.a, d.b) != d.esit {
			t.Errorf("YolEsit(%q, %q) != %v", d.a, d.b, d.esit)
		}
	}
	// Gercek orneklerin hicbiri bizim programimiz degil.
	for _, k := range gercekOrnekler(t) {
		if YolEsit(k.Program, sinamaProgram) {
			t.Errorf("örnek bizim sayıldı: %#v", k)
		}
	}
	if dizinAl(sinamaProgram) != `C:\Program Files\Maestro` || dizinAl(`C:\a.exe`) != `C:\` || dizinAl("a.exe") != "" {
		t.Errorf("dizinAl: %q %q", dizinAl(sinamaProgram), dizinAl(`C:\a.exe`))
	}
}
