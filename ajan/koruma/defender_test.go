package koruma

import (
	"context"
	"errors"
	"os"
	"reflect"
	"strings"
	"testing"

	"github.com/ubden/maestro/protokol"
)

const sinamaDizin = `C:\Program Files\Maestro`

// sahteDefender, islem basina rapor dondurur ve cagrilari kaydeder.
type sahteDefender struct {
	oku, ekle, cikar *DefenderRaporu
	hata             error // butun cagrilarda
	ekleHata         error
	ilke             Ilke
	cagrilar         []string
}

func (d *sahteDefender) Calistir(_ context.Context, islem, yol string) (*DefenderRaporu, error) {
	d.cagrilar = append(d.cagrilar, islem+"|"+yol)
	if d.hata != nil {
		return nil, d.hata
	}
	switch islem {
	case IslemEkle:
		if d.ekleHata != nil {
			return nil, d.ekleHata
		}
		return d.ekle, nil
	case IslemCikar:
		return d.cikar, nil
	}
	return d.oku, nil
}

func (d *sahteDefender) Ilke() Ilke { return d.ilke }

func etkinRapor(dislamalar ...string) *DefenderRaporu {
	return &DefenderRaporu{Surum: "5.1", Komut: true,
		Durum:      &DefenderDurumu{AMServis: true, Antivirus: true, RTP: true, Mod: "Normal"},
		Dislamalar: dislamalar, AV: []AVUrunu{{Ad: "Windows Defender", Durum: 0x061100}}}
}

func dosyaRaporu(t *testing.T, ad string) *DefenderRaporu {
	t.Helper()
	ham, err := os.ReadFile("testdata/" + ad)
	if err != nil {
		t.Fatal(err)
	}
	// PowerShell satirlari CRLF ile biter; depodaki dosyalar LF olabilir.
	ham = []byte(strings.ReplaceAll(strings.ReplaceAll(string(ham), "\r\n", "\n"), "\n", "\r\n"))
	r, err := RaporCoz(ham)
	if err != nil {
		t.Fatalf("%s: %v", ad, err)
	}
	return r
}

func TestRaporCozGercekCikti(t *testing.T) {
	// Bu makinede (Turkce Windows 11, yukseltilmemis) gercek betik ciktisi.
	r := dosyaRaporu(t, "defender-oku-yukseltilmemis.txt")
	if !r.Komut || r.Durum == nil || r.Durum.Mod != "Normal" || !r.Durum.AMServis || !r.Durum.Antivirus || !r.Durum.Kurcalama {
		t.Fatalf("durum: %#v %#v", r, r.Durum)
	}
	if !r.dislamaOkunamaz() {
		t.Fatalf("yer tutucu okunamaz sayılmalı: %q", r.Dislamalar)
	}
	if len(r.AV) != 1 || !r.AV[0].Etkin() || !r.AV[0].defenderMi() || len(r.digerAV()) != 0 {
		t.Fatalf("av: %#v", r.AV)
	}
	if s, bitti := defenderEtkinMi(r); bitti {
		t.Fatalf("Defender etkin sayılmalı: %#v", s)
	}
}

func TestRaporCozSentetik(t *testing.T) {
	r := dosyaRaporu(t, "sentetik-ekleme-reddedildi-gurultulu.txt")
	if r.IslemHata == nil || r.IslemHata.Kod() != 0x80070005 || !r.IslemHata.erisimHatasi() {
		t.Fatalf("işlem hatası: %#v", r.IslemHata)
	}
	if r.AVHata == nil || r.AVHata.Kod() != hrGecersizAlan || len(r.AV) != 0 {
		t.Fatalf("av hatası: %#v", r.AVHata)
	}
	r = dosyaRaporu(t, "sentetik-baska-av-defender-durmus.txt")
	if r.Durum != nil || !r.DurumHata.yokHatasi() || !reflect.DeepEqual(r.digerAV(), []string{"ESET Security"}) {
		t.Fatalf("başka AV: %#v %v", r.DurumHata, r.digerAV())
	}
	if _, err := RaporCoz([]byte("UYARI: rapor yok\r\n")); err == nil {
		t.Fatal("rapor satırı yoksa hata beklenir")
	}
	if _, err := RaporCoz([]byte(RaporOneki + "{bozuk")); err == nil {
		t.Fatal("bozuk JSON hata vermeli")
	}
}

func TestPSHataKodu(t *testing.T) {
	for _, d := range []struct {
		h   PSHata
		kod uint32
	}{
		{PSHata{Kimlik: "HRESULT 0x800106ba,Get-MpComputerStatus", HResult: -2146233088}, 0x800106BA},
		{PSHata{Kimlik: "HRESULT 0x80041010,Microsoft.Management.Infrastructure.CimCmdlets.GetCimInstanceCommand"}, 0x80041010},
		{PSHata{Kimlik: "CommandNotFoundException", HResult: -2147024894}, 0x80070002},
	} {
		if k := d.h.Kod(); k != d.kod {
			t.Errorf("%q: 0x%08X; beklenen 0x%08X", d.h.Kimlik, k, d.kod)
		}
	}
}

func TestDefenderZatenVar(t *testing.T) {
	eski := ortamGenislet
	defer func() { ortamGenislet = eski }()
	ortamGenislet = func(s string) string { return strings.ReplaceAll(s, "%ProgramFiles%", `C:\Program Files`) }
	for _, liste := range [][]string{
		{`C:\Program Files\Maestro`},
		{`c:\program files\maestro\`},
		{`%ProgramFiles%\Maestro`},
		{`C:\Program Files\Maestro\*`},
		{`D:\x`, `C:\Program Files`}, // ust klasor
	} {
		d := &sahteDefender{oku: etkinRapor(liste...)}
		s := DefenderSagla(context.Background(), d, nil, false, sinamaDizin, func(string) { t.Error("işlem yapılmamalı") })
		if s.Durum != protokol.KorumaVar || len(d.cagrilar) != 1 {
			t.Errorf("%q: %s %q, çağrılar %v", liste, s.Durum, s.Ayrinti, d.cagrilar)
		}
	}
	// Benzer ama farkli klasor kapsamaz.
	d := &sahteDefender{oku: etkinRapor(`C:\Program Files\Maestro2`, `C:\Program Files\Maes`), ekle: etkinRapor(sinamaDizin)}
	if s := DefenderSagla(context.Background(), d, nil, false, sinamaDizin, func(string) {}); s.Durum != protokol.KorumaEklendi {
		t.Fatalf("benzer klasör: %s", s.Durum)
	}
}

func TestDefenderEklerVeDogrular(t *testing.T) {
	d := &sahteDefender{oku: etkinRapor(`D:\Baska`), ekle: dosyaRaporu(t, "sentetik-ekle-sonrasi-yonetici.txt")}
	var s satirlar
	sonuc := DefenderSagla(context.Background(), d, nil, false, sinamaDizin, s.yaz)
	if sonuc.Durum != protokol.KorumaEklendi {
		t.Fatalf("%s %q", sonuc.Durum, sonuc.Ayrinti)
	}
	// Yalniz tek yol dislamasi, tam kurulum klasoruyle.
	if !reflect.DeepEqual(d.cagrilar, []string{"|" + sinamaDizin, "ekle|" + sinamaDizin}) {
		t.Fatalf("çağrılar %v", d.cagrilar)
	}
	if !reflect.DeepEqual([]string(s), []string{`Defender dışlaması eklendi: C:\Program Files\Maestro`}) {
		t.Fatalf("günlük %q", s)
	}
}

func TestDefenderListeOkunamiyorsa(t *testing.T) {
	// Gercek yukseltilmemis cikti: liste okunamiyor; ekleme denenir, geri
	// okuma da okunamiyorsa sonuc tahmin edilmez.
	gercek := dosyaRaporu(t, "defender-oku-yukseltilmemis.txt")
	ekleSonrasi := *gercek
	ekleSonrasi.Islem = IslemEkle
	d := &sahteDefender{oku: gercek, ekle: &ekleSonrasi}
	var s satirlar
	sonuc := DefenderSagla(context.Background(), d, nil, false, sinamaDizin, s.yaz)
	if sonuc.Durum != protokol.KorumaBilinmiyor || len(d.cagrilar) != 2 || len(s) != 2 {
		t.Fatalf("%s %q, çağrılar %v, günlük %q", sonuc.Durum, sonuc.Ayrinti, d.cagrilar, s)
	}
	// Okunamayan ilk liste + okunabilir geri okuma: eklendi.
	d = &sahteDefender{oku: gercek, ekle: etkinRapor(sinamaDizin)}
	if sonuc := DefenderSagla(context.Background(), d, nil, false, sinamaDizin, func(string) {}); sonuc.Durum != protokol.KorumaEklendi {
		t.Fatalf("%s", sonuc.Durum)
	}
}

func TestDefenderIlkeYonetiyor(t *testing.T) {
	for _, ilke := range []Ilke{{YerelBirlesmeKapali: true}, {DislamaKurcalamaKorumali: true}} {
		d := &sahteDefender{oku: etkinRapor(), ilke: ilke}
		s := DefenderSagla(context.Background(), d, nil, false, sinamaDizin, func(string) { t.Error("işlem yapılmamalı") })
		if s.Durum != protokol.KorumaYonetiliyor || len(d.cagrilar) != 1 {
			t.Errorf("%+v: %s, çağrılar %v", ilke, s.Durum, d.cagrilar)
		}
	}
	// Ilke yonetse de dislama etkin listede varsa "var".
	d := &sahteDefender{oku: etkinRapor(sinamaDizin), ilke: Ilke{YerelBirlesmeKapali: true}}
	if s := DefenderSagla(context.Background(), d, nil, false, sinamaDizin, func(string) {}); s.Durum != protokol.KorumaVar {
		t.Fatalf("ilke + var: %s", s.Durum)
	}
}

func TestDefenderEklemeSonuclari(t *testing.T) {
	reddedildi := dosyaRaporu(t, "sentetik-ekleme-reddedildi-gurultulu.txt")
	baskaHata := etkinRapor()
	baskaHata.IslemHata = &PSHata{Kimlik: "HRESULT 0x80004005,Add-MpPreference", Kategori: "NotSpecified"}
	denemeler := []struct {
		ad    string
		d     *sahteDefender
		durum string
	}{
		{"erişim reddi", &sahteDefender{oku: etkinRapor(), ekle: reddedildi}, protokol.KorumaYonetiliyor},
		{"başka hata", &sahteDefender{oku: etkinRapor(), ekle: baskaHata}, protokol.KorumaHata},
		{"geri okumada yok", &sahteDefender{oku: etkinRapor(), ekle: etkinRapor(`D:\x`)}, protokol.KorumaYonetiliyor},
		{"ekleme zaman aşımı", &sahteDefender{oku: etkinRapor(), ekleHata: errors.New("PowerShell 1m0s içinde bitmedi")}, protokol.KorumaHata},
		{"okuma zaman aşımı", &sahteDefender{hata: errors.New("PowerShell 1m0s içinde bitmedi")}, protokol.KorumaHata},
	}
	for _, d := range denemeler {
		if s := DefenderSagla(context.Background(), d.d, nil, false, sinamaDizin, func(string) {}); s.Durum != d.durum || s.Ayrinti == "" {
			t.Errorf("%s: %s %q", d.ad, s.Durum, s.Ayrinti)
		}
	}
}

func TestDefenderYokVeBaskaAV(t *testing.T) {
	pasif := etkinRapor()
	pasif.Durum.Mod = "Passive Mode"
	pasif.AV = append(pasif.AV, AVUrunu{Ad: "Kaspersky", Durum: 0x041000})
	kapali := etkinRapor()
	kapali.Durum.AMServis, kapali.Durum.Antivirus, kapali.Durum.Mod = false, false, "Not running"
	modulYokAV := &DefenderRaporu{Komut: false, AV: []AVUrunu{{Ad: "Norton", Durum: 0x061000}}}
	kapaliAV := etkinRapor()
	kapaliAV.Durum.Mod = "EDR Block Mode"
	kapaliAV.AV = []AVUrunu{{Ad: "Windows Defender", Durum: 0x060100}, {Ad: "Sophos", Durum: 0x060100}} // ikisi de kapali
	denemeler := []struct {
		ad    string
		r     *DefenderRaporu
		durum string
	}{
		{"modül yok (sunucu)", dosyaRaporu(t, "sentetik-defender-yok-sunucu.txt"), protokol.KorumaYok},
		{"modül yok, başka AV", modulYokAV, protokol.KorumaBaskaAV},
		{"hizmet durmuş, başka AV", dosyaRaporu(t, "sentetik-baska-av-defender-durmus.txt"), protokol.KorumaBaskaAV},
		{"pasif kip, başka AV", pasif, protokol.KorumaBaskaAV},
		{"kapalı, başka AV yok", kapali, protokol.KorumaYok},
		{"EDR kipi, kapalı AV", kapaliAV, protokol.KorumaYok},
	}
	for _, d := range denemeler {
		ds := &sahteDefender{oku: d.r}
		s := DefenderSagla(context.Background(), ds, nil, false, sinamaDizin, func(string) { t.Error("işlem yapılmamalı") })
		if s.Durum != d.durum || len(ds.cagrilar) != 1 {
			t.Errorf("%s: %s %q, çağrılar %v", d.ad, s.Durum, s.Ayrinti, ds.cagrilar)
		}
	}
	// Durum okunamadi ama "yok" hatasi degil: hata.
	r := etkinRapor()
	r.Durum, r.DurumHata = nil, &PSHata{Kimlik: "HRESULT 0x80004005,Get-MpComputerStatus"}
	if s := DefenderSagla(context.Background(), &sahteDefender{oku: r}, nil, false, sinamaDizin, func(string) {}); s.Durum != protokol.KorumaHata {
		t.Fatalf("bilinmeyen hata: %s", s.Durum)
	}
}

func TestDefenderKaldir(t *testing.T) {
	var s satirlar
	// Tam eslesen kalem, saklandigi bicimiyle kaldirilir; ust klasor kalir.
	d := &sahteDefender{oku: etkinRapor(`c:\program files\maestro\`, `C:\Program Files`), cikar: etkinRapor(`C:\Program Files`)}
	not, err := DefenderKaldir(context.Background(), d, sinamaDizin, s.yaz)
	if err != nil || !reflect.DeepEqual(d.cagrilar, []string{"|" + sinamaDizin, `cikar|c:\program files\maestro\`}) {
		t.Fatalf("%q %v %v", not, err, d.cagrilar)
	}
	if len(s) != 1 || !strings.HasPrefix(s[0], "Defender dışlaması kaldırıldı") {
		t.Fatalf("günlük %q", s)
	}
	// Yalniz ust klasor ya da joker: dokunulmaz.
	d = &sahteDefender{oku: etkinRapor(`C:\Program Files`, `C:\Program Files\Maestro\*`)}
	if not, err := DefenderKaldir(context.Background(), d, sinamaDizin, s.yaz); err != nil || len(d.cagrilar) != 1 || not != "Defender dışlaması yoktu" {
		t.Fatalf("%q %v %v", not, err, d.cagrilar)
	}
	// Liste okunamiyor: Remove-MpPreference yalniz tam yolu kaldirabilir; calistirilir.
	gercek := dosyaRaporu(t, "defender-oku-yukseltilmemis.txt")
	d = &sahteDefender{oku: gercek, cikar: gercek}
	if _, err := DefenderKaldir(context.Background(), d, sinamaDizin, func(string) {}); err != nil || len(d.cagrilar) != 2 || d.cagrilar[1] != "cikar|"+sinamaDizin {
		t.Fatalf("%v %v", err, d.cagrilar)
	}
	// Defender yok: dokunulmaz.
	d = &sahteDefender{oku: dosyaRaporu(t, "sentetik-defender-yok-sunucu.txt")}
	if _, err := DefenderKaldir(context.Background(), d, sinamaDizin, func(string) {}); err != nil || len(d.cagrilar) != 1 {
		t.Fatalf("%v %v", err, d.cagrilar)
	}
}

func TestAVUrunuDurumu(t *testing.T) {
	for _, d := range []struct {
		durum int64
		etkin bool
	}{{0x061100, true}, {0x041000, true}, {0x060100, false}, {0x040000, false}, {397568, true}} {
		if (AVUrunu{Durum: d.durum}).Etkin() != d.etkin {
			t.Errorf("0x%06X etkin %v değil", d.durum, d.etkin)
		}
	}
}

// sahteEDR, EDROkuyucu'nun sinama uygulamasidir (gercek makineye dokunmaz).
type sahteEDR struct {
	onboarding int
	sense      bool
}

func (e sahteEDR) OnboardingDurumu() int { return e.onboarding }
func (e sahteEDR) SenseCalisiyor() bool  { return e.sense }

func TestEDRBagli(t *testing.T) {
	for _, d := range []struct {
		ad    string
		r     EDROkuyucu
		bagli bool
	}{
		{"nil okuyucu", nil, false},
		{"kayıt ile onboarded", sahteEDR{onboarding: 1}, true},
		{"Sense çalışıyor", sahteEDR{onboarding: -1, sense: true}, true},
		{"ikisi de", sahteEDR{onboarding: 1, sense: true}, true},
		{"hiçbiri", sahteEDR{onboarding: -1}, false},
		{"onboarding 0, Sense yok", sahteEDR{onboarding: 0}, false},
	} {
		if EDRBagli(d.r) != d.bagli {
			t.Errorf("%s: EDRBagli %v beklenmiyordu", d.ad, EDRBagli(d.r))
		}
	}
}

// TestDefenderEDRKarariMatrisi, {onboarded, değil} × {dışlama var, yok} ×
// {zorla false, true} matrisinin dogru durumu ve ekleme yapilip yapilmadigini
// dogrular. Sahte Defender ve EDR kullanilir; gercek makineye dokunulmaz.
func TestDefenderEDRKarariMatrisi(t *testing.T) {
	edrBagli := sahteEDR{onboarding: 1}
	edrYok := sahteEDR{onboarding: -1}
	for _, d := range []struct {
		ad      string
		edr     EDROkuyucu
		zorla   bool
		dislama bool // dislama zaten var mi
		durum   string
		ekleme  bool // "ekle" cagrisi yapildi mi
	}{
		{"EDR yok, dışlama yok, zorla kapalı", edrYok, false, false, protokol.KorumaEklendi, true},
		{"EDR yok, dışlama var", edrYok, false, true, protokol.KorumaVar, false},
		{"EDR bağlı, dışlama var", edrBagli, false, true, protokol.KorumaVar, false},
		{"EDR bağlı, dışlama var, zorla açık", edrBagli, true, true, protokol.KorumaVar, false},
		{"EDR bağlı, dışlama yok, zorla kapalı", edrBagli, false, false, protokol.KorumaMerkezi, false},
		{"EDR bağlı, dışlama yok, zorla açık", edrBagli, true, false, protokol.KorumaEklendi, true},
		{"EDR okuyucu nil, dışlama yok", nil, false, false, protokol.KorumaEklendi, true},
	} {
		t.Run(d.ad, func(t *testing.T) {
			var okuListe []string
			if d.dislama {
				okuListe = []string{sinamaDizin}
			}
			ds := &sahteDefender{oku: etkinRapor(okuListe...), ekle: etkinRapor(sinamaDizin)}
			var g satirlar
			s := DefenderSagla(context.Background(), ds, d.edr, d.zorla, sinamaDizin, g.yaz)
			if s.Durum != d.durum {
				t.Fatalf("durum %s, beklenen %s (ayrıntı %q)", s.Durum, d.durum, s.Ayrinti)
			}
			eklemeYapildi := false
			for _, c := range ds.cagrilar {
				if strings.HasPrefix(c, IslemEkle+"|") {
					eklemeYapildi = true
				}
			}
			if eklemeYapildi != d.ekleme {
				t.Fatalf("ekleme %v, beklenen %v (çağrılar %v)", eklemeYapildi, d.ekleme, ds.cagrilar)
			}
			if d.durum == protokol.KorumaMerkezi && !strings.Contains(s.Ayrinti, "Intune") {
				t.Fatalf("merkezi ayrıntısı Intune demeli: %q", s.Ayrinti)
			}
			if d.durum == protokol.KorumaEklendi && d.edr != nil && EDRBagli(d.edr) && !strings.Contains(s.Ayrinti, "EDR") {
				t.Fatalf("zorla ekleme EDR'ye rağmen zorlandığını belirtmeli: %q", s.Ayrinti)
			}
		})
	}
}
