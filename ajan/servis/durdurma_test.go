package servis

import (
	"crypto/rand"
	"encoding/base64"
	"errors"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/ubden/maestro/protokol"
)

type elleSaat struct {
	mu sync.Mutex
	t  time.Time
}

func (s *elleSaat) simdi() time.Time { s.mu.Lock(); defer s.mu.Unlock(); return s.t }
func (s *elleSaat) ilerlet(d time.Duration) {
	s.mu.Lock()
	s.t = s.t.Add(d)
	s.mu.Unlock()
}

// kodArg, merkezin yaptigi gibi kod icin arguman hazirlar (sinamada az yineleme).
func kodArg(t *testing.T, kod, islem string, sure int) protokol.DurdurmaKoduArg {
	t.Helper()
	tuz := make([]byte, 16)
	rand.Read(tuz)
	ozet, err := protokol.DurdurmaOzeti(kod, tuz, 10_000)
	if err != nil {
		t.Fatal(err)
	}
	return protokol.DurdurmaKoduArg{Islem: islem, Yontem: protokol.DurdurmaYontemi, Tuz: base64.StdEncoding.EncodeToString(tuz),
		Yineleme: 10_000, Ozet: base64.StdEncoding.EncodeToString(ozet), SureSn: sure}
}

func TestDurdurmaKoduDogrulama(t *testing.T) {
	saat := &elleSaat{t: time.Date(2026, 11, 29, 12, 0, 0, 0, time.UTC)}
	yol := filepath.Join(t.TempDir(), DurdurmaDosyasi)
	d := yeniDurdurmaDeposu(yol, saat.simdi)
	if err := d.dogrula("ABCD-EFGH", protokol.IslemDurdur); !errors.Is(err, errKodYok) {
		t.Fatalf("kod yokken errKodYok: %v", err)
	}
	bitis, err := d.ekle(kodArg(t, "ABCD-EFGH", protokol.IslemDurdur, 600))
	if err != nil || !bitis.Equal(saat.simdi().Add(10*time.Minute)) {
		t.Fatalf("ekle: %v %v", bitis, err)
	}
	if islem, b, var_ := d.etkin(); !var_ || islem != protokol.IslemDurdur || !b.Equal(bitis) {
		t.Fatalf("etkin: %s %v %v", islem, b, var_)
	}
	// Dosyada kodun kendisi yok; yalniz ozet ve tuz.
	ham, err := os.ReadFile(yol)
	if err != nil || strings.Contains(string(ham), "ABCD") || strings.Contains(string(ham), "EFGH") {
		t.Fatalf("dosya: %s %v", ham, err)
	}
	// Durdurma kodu kaldirmayi karsilamaz.
	if err := d.dogrula("ABCD-EFGH", protokol.IslemKaldir); !errors.Is(err, errKodYok) {
		t.Fatalf("durdurma kodu kaldirmaya izin vermemeli: %v", err)
	}
	if err := d.dogrula("ABCD-EFGJ", protokol.IslemDurdur); !errors.Is(err, errKodGecersiz) {
		t.Fatalf("yanlis kod: %v", err)
	}
	// Yeniden acilan servis dosyadan okur (yanlis sayaci dahil).
	d2 := yeniDurdurmaDeposu(yol, saat.simdi)
	if err := d2.yukle(); err != nil {
		t.Fatal(err)
	}
	if err := d2.dogrula(" abcd efgh ", protokol.IslemDurdur); err != nil {
		t.Fatalf("dogru kod (duzlenmis) kabul edilmeli: %v", err)
	}
	// Tek kullanimlik: ikinci kez gecmez, dosya silinir.
	if err := d2.dogrula("ABCD-EFGH", protokol.IslemDurdur); !errors.Is(err, errKodYok) {
		t.Fatalf("kod ikinci kez kullanilmamali: %v", err)
	}
	if _, err := os.Stat(yol); !errors.Is(err, os.ErrNotExist) {
		t.Fatalf("kod kalmayinca dosya silinmeli: %v", err)
	}
}

func TestDurdurmaKoduSuresiVeDenemeSiniri(t *testing.T) {
	saat := &elleSaat{t: time.Date(2026, 11, 29, 12, 0, 0, 0, time.UTC)}
	d := yeniDurdurmaDeposu("", saat.simdi)
	d.ekle(kodArg(t, "AAAA-BBBB", protokol.IslemDurdur, 60))
	saat.ilerlet(61 * time.Second)
	if err := d.dogrula("AAAA-BBBB", protokol.IslemDurdur); !errors.Is(err, errKodYok) {
		t.Fatalf("suresi dolan kod gecmemeli: %v", err)
	}
	if _, _, var_ := d.etkin(); var_ {
		t.Fatal("suresi dolan kod etkin gorunmemeli")
	}
	d.ekle(kodArg(t, "CCCC-DDDD", protokol.IslemDurdur, 600))
	for i := 1; i < enCokYanlis; i++ {
		if err := d.dogrula("ZZZZ-ZZZZ", protokol.IslemDurdur); !errors.Is(err, errKodGecersiz) {
			t.Fatalf("%d. yanlis: %v", i, err)
		}
	}
	if err := d.dogrula("ZZZZ-ZZZZ", protokol.IslemDurdur); !errors.Is(err, errCokDeneme) {
		t.Fatalf("5. yanlis cok_deneme vermeli: %v", err)
	}
	if err := d.dogrula("CCCC-DDDD", protokol.IslemDurdur); !errors.Is(err, errKodYok) {
		t.Fatalf("cok denemeden sonra dogru kod da gecmemeli: %v", err)
	}
}

func TestKaldirmaKoduDurdurmayiKapsar(t *testing.T) {
	d := yeniDurdurmaDeposu("", nil)
	d.ekle(kodArg(t, "KKKK-1111", protokol.IslemKaldir, 600))
	if err := d.dogrula("KKKK-1111", protokol.IslemDurdur); err != nil {
		t.Fatalf("kaldirma kodu durdurmaya da yetmeli: %v", err)
	}
	// Yeni kod ayni islemin eskisinin yerine gecer.
	d.ekle(kodArg(t, "ESKI-0000", protokol.IslemKaldir, 600))
	d.ekle(kodArg(t, "YEN1-0000", protokol.IslemKaldir, 600))
	if err := d.dogrula("ESKI-0000", protokol.IslemKaldir); !errors.Is(err, errKodGecersiz) {
		t.Fatalf("eski kod gecersiz olmali: %v", err)
	}
	if err := d.dogrula("YEN1-0000", protokol.IslemKaldir); err != nil {
		t.Fatalf("yeni kod gecmeli: %v", err)
	}
}

func TestDurdurmaKoduArgumanDenetimi(t *testing.T) {
	d := yeniDurdurmaDeposu("", nil)
	iyi := kodArg(t, "ABCD-EFGH", protokol.IslemDurdur, 600)
	bozuklar := []func(a *protokol.DurdurmaKoduArg){
		func(a *protokol.DurdurmaKoduArg) { a.Islem = "sil" },
		func(a *protokol.DurdurmaKoduArg) { a.Yontem = "sha1" },
		func(a *protokol.DurdurmaKoduArg) { a.Yineleme = 10 },
		func(a *protokol.DurdurmaKoduArg) { a.SureSn = 0 },
		func(a *protokol.DurdurmaKoduArg) { a.SureSn = protokol.EnCokDurdurmaSuresiSn + 1 },
		func(a *protokol.DurdurmaKoduArg) { a.Tuz = "!!" },
		func(a *protokol.DurdurmaKoduArg) { a.Tuz = base64.StdEncoding.EncodeToString([]byte("kisa")) },
		func(a *protokol.DurdurmaKoduArg) { a.Ozet = base64.StdEncoding.EncodeToString([]byte("kisa")) },
	}
	for i, boz := range bozuklar {
		a := iyi
		boz(&a)
		if _, err := d.ekle(a); err == nil {
			t.Errorf("%d. bozuk arguman kabul edildi: %#v", i, a)
		}
	}
	if _, _, var_ := d.etkin(); var_ {
		t.Fatal("bozuk arguman kod eklememeli")
	}
}
