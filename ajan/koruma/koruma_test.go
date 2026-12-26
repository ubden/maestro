package koruma

import (
	"context"
	"errors"
	"os"
	"path/filepath"
	"strings"
	"sync/atomic"
	"testing"
	"time"
	"unicode/utf8"

	"github.com/ubden/maestro/protokol"
)

// sinamaOrtami, sahte duvar ve Defender ile bir Ortam kurar; acilan duvar
// ve kilit sayilarini tutar.
type sinamaOrtami struct {
	duvar       *sahteDuvar
	defender    *sahteDefender
	acilis      int
	kilit       int
	kilitHata   error
	kilitBirak  int
	gunluk      satirlar
	duvarAcHata error
	edr         EDROkuyucu
}

func (s *sinamaOrtami) ortam(a Ayar) Ortam {
	return Ortam{
		Ayar:    a,
		Program: sinamaProgram,
		DuvarAc: func() (GuvenlikDuvari, func(), error) {
			s.acilis++
			if s.duvarAcHata != nil {
				return nil, nil, s.duvarAcHata
			}
			return s.duvar, func() {}, nil
		},
		Defender: s.defender,
		EDR:      s.edr,
		Kilit: func(time.Duration) (func(), error) {
			s.kilit++
			if s.kilitHata != nil {
				return nil, s.kilitHata
			}
			return func() { s.kilitBirak++ }, nil
		},
		Gunluk: s.gunluk.yaz,
		Simdi:  func() time.Time { return time.Date(2026, 11, 29, 12, 0, 0, 0, time.FixedZone("TR", 3*3600)) },
	}
}

func yeniSinamaOrtami() *sinamaOrtami {
	return &sinamaOrtami{duvar: &sahteDuvar{}, defender: &sahteDefender{oku: etkinRapor(), ekle: etkinRapor(sinamaDizin)}}
}

func TestSaglaIlkKurulum(t *testing.T) {
	s := yeniSinamaOrtami()
	k := Sagla(context.Background(), s.ortam(VarsayilanAyar()))
	if k.GuvenlikDuvari != protokol.KorumaEklendi || k.Defender != protokol.KorumaEklendi {
		t.Fatalf("%+v", k)
	}
	if !k.Zaman.Equal(time.Date(2026, 11, 29, 9, 0, 0, 0, time.UTC)) || k.Zaman.Location() != time.UTC {
		t.Fatalf("zaman %v", k.Zaman)
	}
	if !strings.HasPrefix(k.Ayrinti, "Güvenlik duvarı: kurallar eklendi. Defender: dışlama eklendi: ") {
		t.Fatalf("ayrıntı %q", k.Ayrinti)
	}
	if s.kilit != 1 || s.kilitBirak != 1 || len(s.gunluk) != 3 {
		t.Fatalf("kilit %d/%d, günlük %q", s.kilit, s.kilitBirak, s.gunluk)
	}
	// Servis yeniden basladi: hicbir sey degismez.
	s.gunluk = nil
	s.defender.oku = etkinRapor(sinamaDizin)
	k = Sagla(context.Background(), s.ortam(VarsayilanAyar()))
	if k.GuvenlikDuvari != protokol.KorumaVar || k.Defender != protokol.KorumaVar || len(s.gunluk) != 0 {
		t.Fatalf("yeniden başlama: %+v, günlük %q", k, s.gunluk)
	}
}

// TestSaglaEDR, Sagla'nin EDR okuyucusunu ve DefenderZorla ayarini Defender
// kararina gecirdigini dogrular; guvenlik duvari EDR'den etkilenmez.
func TestSaglaEDR(t *testing.T) {
	// EDR bagli, dislama yok, zorla kapali: Defender "merkezi", ekleme yok;
	// guvenlik duvari yine eklenir.
	s := yeniSinamaOrtami()
	s.edr = sahteEDR{onboarding: 1}
	s.defender = &sahteDefender{oku: etkinRapor(), ekle: etkinRapor(sinamaDizin)}
	k := Sagla(context.Background(), s.ortam(VarsayilanAyar()))
	if k.Defender != protokol.KorumaMerkezi || k.GuvenlikDuvari != protokol.KorumaEklendi {
		t.Fatalf("%+v", k)
	}
	for _, c := range s.defender.cagrilar {
		if strings.HasPrefix(c, IslemEkle+"|") {
			t.Fatalf("EDR'de dışlama eklenmemeli: %v", s.defender.cagrilar)
		}
	}
	// DefenderZorla açık: EDR'de bile eklenir.
	s = yeniSinamaOrtami()
	s.edr = sahteEDR{onboarding: 1}
	s.defender = &sahteDefender{oku: etkinRapor(), ekle: etkinRapor(sinamaDizin)}
	a := VarsayilanAyar()
	a.DefenderZorla = true
	k = Sagla(context.Background(), s.ortam(a))
	if k.Defender != protokol.KorumaEklendi {
		t.Fatalf("zorla: %+v", k)
	}
}

func TestSaglaKapatma(t *testing.T) {
	s := yeniSinamaOrtami()
	k := Sagla(context.Background(), s.ortam(Ayar{}))
	if k.GuvenlikDuvari != protokol.KorumaKapali || k.Defender != protokol.KorumaKapali {
		t.Fatalf("%+v", k)
	}
	if s.acilis != 0 || len(s.defender.cagrilar) != 0 || s.kilit != 0 {
		t.Fatalf("kapalıyken dokunulmamalı: açılış %d, Defender %v, kilit %d", s.acilis, s.defender.cagrilar, s.kilit)
	}
	// Yalniz Defender kapali.
	s = yeniSinamaOrtami()
	k = Sagla(context.Background(), s.ortam(Ayar{GuvenlikDuvari: true}))
	if k.GuvenlikDuvari != protokol.KorumaEklendi || k.Defender != protokol.KorumaKapali || len(s.defender.cagrilar) != 0 {
		t.Fatalf("%+v %v", k, s.defender.cagrilar)
	}
	// Yalniz guvenlik duvari kapali.
	s = yeniSinamaOrtami()
	k = Sagla(context.Background(), s.ortam(Ayar{Defender: true}))
	if k.GuvenlikDuvari != protokol.KorumaKapali || k.Defender != protokol.KorumaEklendi || s.acilis != 0 {
		t.Fatalf("%+v açılış %d", k, s.acilis)
	}
}

func TestSaglaAyarBozukVeKilit(t *testing.T) {
	s := yeniSinamaOrtami()
	o := s.ortam(VarsayilanAyar())
	o.AyarHata = ErrAyarBozuk
	k := Sagla(context.Background(), o)
	if k.GuvenlikDuvari != protokol.KorumaHata || k.Defender != protokol.KorumaHata || s.acilis+len(s.defender.cagrilar)+s.kilit != 0 {
		t.Fatalf("bozuk ayar: %+v", k)
	}
	s = yeniSinamaOrtami()
	s.kilitHata = errors.New("2m0s içinde kilit alınamadı")
	k = Sagla(context.Background(), s.ortam(Ayar{GuvenlikDuvari: true}))
	if k.GuvenlikDuvari != protokol.KorumaHata || k.Defender != protokol.KorumaKapali || s.acilis+len(s.defender.cagrilar) != 0 {
		t.Fatalf("kilit: %+v", k)
	}
	s = yeniSinamaOrtami()
	s.duvarAcHata = ErrDuvarYok
	k = Sagla(context.Background(), s.ortam(VarsayilanAyar()))
	if k.GuvenlikDuvari != protokol.KorumaYok || k.Defender != protokol.KorumaEklendi {
		t.Fatalf("duvar yok: %+v", k)
	}
}

func TestAyrintiKisaltilir(t *testing.T) {
	a := Ayrinti(strings.Repeat("ğ", 400), "x")
	if utf8.RuneCountInString(a) != enUzunAyrinti || !strings.HasSuffix(a, "…") {
		t.Fatalf("%d harf", utf8.RuneCountInString(a))
	}
}

func TestKaldirYalnizBizimkileri(t *testing.T) {
	s := yeniSinamaOrtami()
	ist := IstenenKurallar(sinamaProgram)
	baska := Kural{Ad: "Başka", Program: sinamaProgram}
	s.duvar.kurallar = []Kural{ist[0], ist[1], baska}
	s.defender.oku = etkinRapor(sinamaDizin, `C:\Program Files`)
	s.defender.cikar = etkinRapor(`C:\Program Files`)
	satir := Kaldir(context.Background(), s.ortam(Ayar{}), true, true)
	if len(s.duvar.kurallar) != 1 || s.duvar.kurallar[0] != baska {
		t.Fatalf("kalan kurallar %#v", s.duvar.kurallar)
	}
	if len(satir) != 3 || s.kilit != 1 || s.kilitBirak != 1 {
		t.Fatalf("satırlar %q, kilit %d", satir, s.kilit)
	}
	if s.defender.cagrilar[1] != "cikar|"+sinamaDizin {
		t.Fatalf("Defender %v", s.defender.cagrilar)
	}
	// Yalniz guvenlik duvari (kur --defender-dislama=true, --guvenlik-duvari-kurali=false).
	s = yeniSinamaOrtami()
	s.duvar.kurallar = ist
	satir = Kaldir(context.Background(), s.ortam(Ayar{}), true, false)
	if len(s.duvar.kurallar) != 0 || len(s.defender.cagrilar) != 0 || len(satir) != 2 {
		t.Fatalf("%q %v", satir, s.defender.cagrilar)
	}
	// Hicbiri yoksa bilgi satirlari.
	s = yeniSinamaOrtami()
	satir = Kaldir(context.Background(), s.ortam(Ayar{}), true, true)
	if strings.Join(satir, "|") != "güvenlik duvarı kuralı yoktu|Defender: Defender dışlaması yoktu" {
		t.Fatalf("%q", satir)
	}
}

func TestArkaPlandaZamanAsimi(t *testing.T) {
	tikali := make(chan struct{})
	defer close(tikali)
	var sonuc atomic.Pointer[protokol.KorumaBilgisi]
	basla := time.Now()
	ArkaPlanda(0, 50*time.Millisecond, nil, func(ctx context.Context) protokol.KorumaBilgisi {
		<-tikali // takilan COM cagrisi gibi: baglami dinlemez
		return protokol.KorumaBilgisi{}
	}, func(k protokol.KorumaBilgisi) { sonuc.Store(&k) })
	k := sonuc.Load()
	if k == nil || k.GuvenlikDuvari != protokol.KorumaHata || k.Defender != protokol.KorumaHata || !strings.Contains(k.Ayrinti, "bitmedi") {
		t.Fatalf("%+v", k)
	}
	if sure := time.Since(basla); sure > 3*time.Second {
		t.Fatalf("zaman aşımı geç geldi: %v", sure)
	}
}

func TestArkaPlandaGecikmeVeDurdurma(t *testing.T) {
	dur := make(chan struct{})
	bitti := make(chan struct{})
	cagrildi := atomic.Bool{}
	go func() {
		defer close(bitti)
		ArkaPlanda(time.Hour, time.Minute, dur, func(context.Context) protokol.KorumaBilgisi {
			cagrildi.Store(true)
			return protokol.KorumaBilgisi{}
		}, func(protokol.KorumaBilgisi) { cagrildi.Store(true) })
	}()
	close(dur)
	select {
	case <-bitti:
	case <-time.After(2 * time.Second):
		t.Fatal("durdurulunca dönmedi")
	}
	if cagrildi.Load() {
		t.Fatal("durdurulan denetim çalışmamalı")
	}
	// Olagan: sonuc aynen verilir; baglam suresi isleve gecer.
	var k protokol.KorumaBilgisi
	ArkaPlanda(time.Millisecond, time.Minute, nil, func(ctx context.Context) protokol.KorumaBilgisi {
		if _, var_ := ctx.Deadline(); !var_ {
			t.Error("bağlamın süresi olmalı")
		}
		return protokol.KorumaBilgisi{GuvenlikDuvari: protokol.KorumaVar, Defender: protokol.KorumaVar}
	}, func(x protokol.KorumaBilgisi) { k = x })
	if k.GuvenlikDuvari != protokol.KorumaVar {
		t.Fatalf("%+v", k)
	}
}

func TestAyarDosyasi(t *testing.T) {
	dizin := t.TempDir()
	a, err := AyarOku(dizin)
	if err != nil || a != VarsayilanAyar() {
		t.Fatalf("yok: %+v %v", a, err)
	}
	hayir := false
	a, err = AyarYaz(dizin, nil, &hayir, nil)
	if err != nil || a != (Ayar{GuvenlikDuvari: true, Defender: false}) {
		t.Fatalf("yaz: %+v %v", a, err)
	}
	if a2, err := AyarOku(dizin); err != nil || a2 != a {
		t.Fatalf("oku: %+v %v", a2, err)
	}
	// Verilmeyen ayar korunur.
	a, _ = AyarYaz(dizin, &hayir, nil, nil)
	if a != (Ayar{}) {
		t.Fatalf("ikisi de kapalı olmalı: %+v", a)
	}
	evet := true
	a, _ = AyarYaz(dizin, nil, &evet, nil)
	if a != (Ayar{GuvenlikDuvari: false, Defender: true}) {
		t.Fatalf("%+v", a)
	}
	// defender_zorla ayri tutulur, verilmeyince korunur.
	a, _ = AyarYaz(dizin, nil, nil, &evet)
	if a != (Ayar{GuvenlikDuvari: false, Defender: true, DefenderZorla: true}) {
		t.Fatalf("zorla açıldı: %+v", a)
	}
	a, _ = AyarYaz(dizin, &evet, nil, nil)
	if a != (Ayar{GuvenlikDuvari: true, Defender: true, DefenderZorla: true}) {
		t.Fatalf("zorla korunmalı: %+v", a)
	}
	a, _ = AyarYaz(dizin, nil, nil, &hayir)
	if a != (Ayar{GuvenlikDuvari: true, Defender: true}) {
		t.Fatalf("zorla kapandı: %+v", a)
	}
	// Bozuk dosya: hata; hicbir sey yapilmamali (Sagla bunu AyarHata ile ele alir).
	yol := filepath.Join(dizin, AyarDosyasi)
	if err := os.WriteFile(yol, []byte("{bozuk"), 0o600); err != nil {
		t.Fatal(err)
	}
	if _, err := AyarOku(dizin); !errors.Is(err, ErrAyarBozuk) {
		t.Fatalf("bozuk: %v", err)
	}
	// Bozuk dosyanin uzerine yazilabilir (varsayilandan baslanir).
	a, err = AyarYaz(dizin, &hayir, nil, nil)
	if err != nil || a != (Ayar{GuvenlikDuvari: false, Defender: true}) {
		t.Fatalf("bozuk üstüne: %+v %v", a, err)
	}
	// Eksik alan varsayilan (acik) sayilir.
	if err := os.WriteFile(yol, []byte(`{"defender_dislama":false}`), 0o600); err != nil {
		t.Fatal(err)
	}
	if a, err := AyarOku(dizin); err != nil || a != (Ayar{GuvenlikDuvari: true, Defender: false}) {
		t.Fatalf("eksik alan: %+v %v", a, err)
	}
}

// Yeni kurulum Defender dislamasini kapali yazar; var olan ayar ve acikca
// verilen bayrak degismez.
func TestYeniKurulumAyari(t *testing.T) {
	evet, hayir := true, false
	oku := func(dizin string) Ayar {
		t.Helper()
		a, err := AyarOku(dizin)
		if err != nil {
			t.Fatal(err)
		}
		return a
	}
	dizin := t.TempDir()
	if err := YeniKurulumAyari(dizin, nil, nil); err != nil {
		t.Fatal(err)
	}
	if a := oku(dizin); a != (Ayar{GuvenlikDuvari: true}) {
		t.Fatalf("yeni kurulum: %+v", a)
	}
	// Sonradan acilan ayar, veri korunarak yeniden kurulumda degismez.
	if _, err := AyarYaz(dizin, nil, &evet, nil); err != nil {
		t.Fatal(err)
	}
	if err := YeniKurulumAyari(dizin, nil, nil); err != nil || !oku(dizin).Defender {
		t.Fatalf("var olan ayar korunmali: %v", err)
	}
	// Bayrak verildiyse yazmayi kur'un kendisi yapar.
	for _, b := range [][2]*bool{{&evet, nil}, {&hayir, nil}, {nil, &evet}} {
		dizin := t.TempDir()
		if err := YeniKurulumAyari(dizin, b[0], b[1]); err != nil {
			t.Fatal(err)
		}
		if _, err := os.Stat(filepath.Join(dizin, AyarDosyasi)); !errors.Is(err, os.ErrNotExist) {
			t.Fatalf("bayrak verilmisken dosya yazilmamali: %v", err)
		}
	}
}
