package servis

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"log"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/ubden/maestro/protokol"
)

type kaldirKaydi struct {
	mu      sync.Mutex
	hazirla []bool
	ayril   chan bool
	cikti   strings.Builder
}

func (k *kaldirKaydi) yaz(akis, veri string) {
	k.mu.Lock()
	defer k.mu.Unlock()
	k.cikti.WriteString(akis + ":" + veri)
}

func kaldirKapisiKur(t *testing.T, uygun error, hazirla error) (*KaldirmaKapisi, *kaldirKaydi, *bytes.Buffer) {
	t.Helper()
	kayit := &kaldirKaydi{ayril: make(chan bool, 1)}
	var gunluk bytes.Buffer
	kp := YeniKaldirmaKapisi(t.TempDir(), log.New(&gunluk, "", 0), KendiniKaldirma{
		Uygun: func() error { return uygun },
		Hazirla: func(koru bool) error {
			kayit.mu.Lock()
			kayit.hazirla = append(kayit.hazirla, koru)
			kayit.mu.Unlock()
			return hazirla
		},
		Ayril:   func(koru bool) { kayit.ayril <- koru },
		Gecikme: 10 * time.Millisecond,
	})
	return kp, kayit, &gunluk
}

func (kp *KaldirmaKapisi) yurut(t *testing.T, tur string, arg any, k *kaldirKaydi) (int, string, any) {
	t.Helper()
	y, ok := kp.Yonlendir(tur, nil)
	if !ok {
		t.Fatalf("%s yonlendirilmedi", tur)
	}
	ham, _ := json.Marshal(arg)
	return y(context.Background(), ham, k.yaz)
}

func TestKendiniKaldirKodlaKabul(t *testing.T) {
	kp, k, gunluk := kaldirKapisiKur(t, nil, nil)
	if _, ok := kp.Yonlendir(protokol.TurKabuk, nil); ok {
		t.Fatal("kapı yalnız iki görevi yönlendirmeli")
	}
	if kod, hata, _ := kp.yurut(t, protokol.TurDurdurmaKodu, kodArg(t, "KLMN-PQRS", protokol.IslemKaldir, 120), k); kod != 0 || hata != "" {
		t.Fatalf("durdurma_kodu: %d %s", kod, hata)
	}
	kod, hata, sonuc := kp.yurut(t, protokol.TurKendiniKaldir, protokol.KendiniKaldirArg{Kod: "klmnpqrs", VeriyiKoru: true}, k)
	if kod != 0 || hata != "" || sonuc.(protokol.KendiniKaldirSonuc) != (protokol.KendiniKaldirSonuc{Kabul: true}) {
		t.Fatalf("kendini_kaldir: %d %s %#v", kod, hata, sonuc)
	}
	select {
	case koru := <-k.ayril:
		if !koru {
			t.Fatal("veriyi koru Ayril'a gecmeli")
		}
	case <-time.After(2 * time.Second):
		t.Fatal("Ayril cagrilmadi")
	}
	k.mu.Lock()
	hazirla, cikti := append([]bool(nil), k.hazirla...), k.cikti.String()
	k.mu.Unlock()
	if len(hazirla) != 1 || !hazirla[0] {
		t.Fatalf("Hazirla bir kez, veriyi koru ile: %v", hazirla)
	}
	for _, metin := range []string{cikti, gunluk.String()} {
		if strings.Contains(strings.ToUpper(metin), "KLMN") || strings.Contains(strings.ToUpper(metin), "PQRS") {
			t.Fatalf("kod cikti ya da gunlukte: %q", metin)
		}
	}
	// Kod tek kullanimlik: ikinci deneme reddedilir, bir sey baslamaz.
	kod, hata, _ = kp.yurut(t, protokol.TurKendiniKaldir, protokol.KendiniKaldirArg{Kod: "KLMN-PQRS"}, k)
	k.mu.Lock()
	n := len(k.hazirla)
	k.mu.Unlock()
	if kod != -1 || hata != protokol.HataKodReddedildi || n != 1 {
		t.Fatalf("ikinci kullanim reddedilmeli: %d %s %d", kod, hata, n)
	}
}

func TestKendiniKaldirRed(t *testing.T) {
	t.Run("yanlis kod hicbir sey baslatmaz", func(t *testing.T) {
		kp, k, _ := kaldirKapisiKur(t, nil, nil)
		kp.yurut(t, protokol.TurDurdurmaKodu, kodArg(t, "KLMN-PQRS", protokol.IslemKaldir, 120), k)
		kod, hata, _ := kp.yurut(t, protokol.TurKendiniKaldir, protokol.KendiniKaldirArg{Kod: "AAAA-AAAA"}, k)
		if kod != -1 || hata != protokol.HataKodReddedildi || len(k.hazirla) != 0 || len(k.ayril) != 0 {
			t.Fatalf("yanlis kod: %d %s", kod, hata)
		}
		if !strings.Contains(k.cikti.String(), "hiçbir şey silinmedi") {
			t.Fatalf("cikti: %q", k.cikti.String())
		}
	})
	t.Run("durdurma kodu kaldirmaya yetmez", func(t *testing.T) {
		kp, k, _ := kaldirKapisiKur(t, nil, nil)
		kp.yurut(t, protokol.TurDurdurmaKodu, kodArg(t, "KLMN-PQRS", protokol.IslemDurdur, 120), k)
		if kod, hata, _ := kp.yurut(t, protokol.TurKendiniKaldir, protokol.KendiniKaldirArg{Kod: "KLMN-PQRS"}, k); kod != -1 || hata != protokol.HataKodReddedildi {
			t.Fatalf("durdurma kodu: %d %s", kod, hata)
		}
	})
	t.Run("uygun degilse kod denenmez", func(t *testing.T) {
		kp, k, _ := kaldirKapisiKur(t, errors.New("systemd yok"), nil)
		kp.yurut(t, protokol.TurDurdurmaKodu, kodArg(t, "KLMN-PQRS", protokol.IslemKaldir, 120), k)
		if kod, hata, _ := kp.yurut(t, protokol.TurKendiniKaldir, protokol.KendiniKaldirArg{Kod: "KLMN-PQRS"}, k); kod != -1 || hata != protokol.HataDesteklenmiyor {
			t.Fatalf("uygun degil: %d %s", kod, hata)
		}
		if _, _, var_ := kp.kodlar.etkin(); !var_ {
			t.Fatal("kod tuketilmemeli")
		}
	})
	t.Run("hazirlanamazsa ayrilmaz", func(t *testing.T) {
		kp, k, _ := kaldirKapisiKur(t, nil, errors.New("systemd-run hata"))
		kp.yurut(t, protokol.TurDurdurmaKodu, kodArg(t, "KLMN-PQRS", protokol.IslemKaldir, 120), k)
		if kod, hata, _ := kp.yurut(t, protokol.TurKendiniKaldir, protokol.KendiniKaldirArg{Kod: "KLMN-PQRS"}, k); kod != -1 || hata != protokol.HataBaslatilamadi {
			t.Fatalf("hazirla hata: %d %s", kod, hata)
		}
		select {
		case <-k.ayril:
			t.Fatal("hazirlanamayan kaldirmada ayrilmamali")
		case <-time.After(100 * time.Millisecond):
		}
	})
	t.Run("bos arguman", func(t *testing.T) {
		kp, k, _ := kaldirKapisiKur(t, nil, nil)
		if kod, hata, _ := kp.yurut(t, protokol.TurKendiniKaldir, protokol.KendiniKaldirArg{}, k); kod != -1 || hata != protokol.HataGecersizArg {
			t.Fatalf("bos kod: %d %s", kod, hata)
		}
	})
}
