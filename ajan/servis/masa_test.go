package servis

import (
	"context"
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/ubden/maestro/ajan/istemci"
	"github.com/ubden/maestro/ajan/masavekil"
	"github.com/ubden/maestro/ajan/oturumipc"
	"github.com/ubden/maestro/protokol"
)

type sahteBiletAjani struct {
	yanit  *protokol.MasaBilet
	err    error
	oturum uint32
	yenile string
}

func (s *sahteBiletAjani) MasaBiletIste(_ context.Context, oturum uint32, yenile string) (*protokol.MasaBilet, error) {
	s.oturum, s.yenile = oturum, yenile
	return s.yanit, s.err
}

func (s *sahteBiletAjani) MerkezAdresi() string { return "https://maestro.example/pwa/ajan" }

func TestMasaBiletiAlEslemesi(t *testing.T) {
	a := &sahteBiletAjani{yanit: &protokol.MasaBilet{Istek: "x", Bilet: "m1.a.b", SureSn: 600}}
	y := masaBiletiAl(context.Background(), a, 3, oturumipc.Ileti{Istek: "p1", Yenile: "eski", Oturum: 99})
	if y.Hata != "" || y.Bilet != "m1.a.b" || y.SureSn != 600 || y.Merkez != "https://maestro.example/pwa/ajan" {
		t.Fatalf("basarili yanit: %#v", y)
	}
	if a.oturum != 3 || a.yenile != "eski" {
		t.Fatalf("oturum borunun dogrulanmis oturumundan gelmeli (parcanin beyani 99 degil): %d %q", a.oturum, a.yenile)
	}
	for _, d := range []struct {
		err  error
		y    *protokol.MasaBilet
		kod  string
		ipuc string
	}{
		{istemci.ErrMasaKapali, nil, protokol.HataMasaKapali, "kapalı"},
		{istemci.ErrMerkezeBagliDegil, nil, protokol.HataCevrimdisi, "bağlı değil"},
		{istemci.ErrMerkezYanitsiz, nil, protokol.HataCevrimdisi, "yanıt vermedi"},
		{nil, &protokol.MasaBilet{Hata: protokol.HataMasaYok}, protokol.HataMasaYok, "yapılandırılmamış"},
		{nil, &protokol.MasaBilet{Hata: protokol.HataMasaIzinYok}, protokol.HataMasaIzinYok, "merkezden kapatıldı"},
		{nil, &protokol.MasaBilet{Hata: protokol.HataBiletGecersiz}, protokol.HataBiletGecersiz, "geçersiz"},
		{nil, &protokol.MasaBilet{Bilet: "x"}, protokol.HataIcHata, "eksik"},
		{errors.New("baska"), nil, protokol.HataCevrimdisi, "baska"},
	} {
		y := masaBiletiAl(context.Background(), &sahteBiletAjani{yanit: d.y, err: d.err}, 1, oturumipc.Ileti{})
		if y.Hata != d.kod || y.Bilet != "" || !strings.Contains(y.Neden, d.ipuc) {
			t.Errorf("%v %#v: %#v", d.err, d.y, y)
		}
	}
}

// TestMasaAyarDosyasi (Asama 7.5): dosya yok ya da alan eksik → acik (0.4.x
// kurulumlari); yazilan deger geri okunur; bozuk dosya → kapali + hata.
func TestMasaAyarDosyasi(t *testing.T) {
	d := t.TempDir()
	if acik, err := MasaAyarOku(d); !acik || err != nil {
		t.Fatalf("dosya yokken: %v %v", acik, err)
	}
	if err := MasaAyarYaz(d, false); err != nil {
		t.Fatal(err)
	}
	if acik, err := MasaAyarOku(d); acik || err != nil {
		t.Fatalf("kapali yazildi: %v %v", acik, err)
	}
	if err := MasaAyarYaz(d, true); err != nil {
		t.Fatal(err)
	}
	if acik, err := MasaAyarOku(d); !acik || err != nil {
		t.Fatalf("acik yazildi: %v %v", acik, err)
	}
	if _, err := os.Stat(filepath.Join(d, MasaAyarDosyasi+".yeni")); err == nil {
		t.Fatal("gecici dosya kalmamali")
	}
	_ = os.WriteFile(filepath.Join(d, MasaAyarDosyasi), []byte(`{}`), 0o600)
	if acik, err := MasaAyarOku(d); !acik || err != nil {
		t.Fatalf("alan eksik: %v %v", acik, err)
	}
	_ = os.WriteFile(filepath.Join(d, MasaAyarDosyasi), []byte(`{bozuk`), 0o600)
	if acik, err := MasaAyarOku(d); acik || err == nil {
		t.Fatalf("bozuk dosya kapali + hata olmali: %v %v", acik, err)
	}
}

// TestMasaDokunusKaniti: varsayilan izle; bilinmeyen deger ve bozuk dosya
// zorunlu; --masa ile yazmak yoneticinin yazdigi kipi silmez.
func TestMasaDokunusKaniti(t *testing.T) {
	d := t.TempDir()
	yol := filepath.Join(d, MasaAyarDosyasi)
	if k := MasaDokunusKaniti(d); k != masavekil.DokunusIzle {
		t.Fatalf("dosya yokken: %q", k)
	}
	for ham, bek := range map[string]string{
		`{"masa":true}`:                masavekil.DokunusIzle,
		`{"dokunus_kaniti":"kapali"}`:  masavekil.DokunusKapali,
		`{"dokunus_kaniti":"izle"}`:    masavekil.DokunusIzle,
		`{"dokunus_kaniti":"zorunlu"}`: masavekil.DokunusZorunlu,
		`{"dokunus_kaniti":"Kapali"}`:  masavekil.DokunusZorunlu,
		`{"dokunus_kaniti":7}`:         masavekil.DokunusZorunlu,
		`{bozuk`:                       masavekil.DokunusZorunlu,
	} {
		if err := os.WriteFile(yol, []byte(ham), 0o600); err != nil {
			t.Fatal(err)
		}
		if k := MasaDokunusKaniti(d); k != bek {
			t.Errorf("%s: %q, beklenen %q", ham, k, bek)
		}
	}
	_ = os.WriteFile(yol, []byte(`{"dokunus_kaniti":"zorunlu"}`), 0o600)
	if err := MasaAyarYaz(d, false); err != nil {
		t.Fatal(err)
	}
	if acik, err := MasaAyarOku(d); acik || err != nil || MasaDokunusKaniti(d) != masavekil.DokunusZorunlu {
		t.Fatalf("kip korunmalı: %v %v %q", acik, err, MasaDokunusKaniti(d))
	}
}

func TestMasaBirlestir(t *testing.T) {
	dinliyor := protokol.MasaBilgisi{Acik: true, Dinleme: true, Mikrofon: true, Durum: protokol.MasaDurumDinliyor}
	pencere := protokol.MasaBilgisi{Acik: true, Pencere: true, Mikrofon: true, Durum: protokol.MasaDurumPencere}
	if b := masaBirlestir(true, nil, 0, false); !b.Esit(protokol.MasaBilgisi{Acik: true, Durum: protokol.MasaDurumParcaYok}) {
		t.Errorf("parcasiz: %#v", b)
	}
	if b := masaBirlestir(false, []oturumMasasi{{1, dinliyor}}, 1, true); b.Acik || b.Durum != protokol.MasaDurumKapali || !b.Dinleme {
		t.Errorf("servis kapali (parca henuz bildirmedi): %#v", b)
	}
	b := masaBirlestir(true, []oturumMasasi{{1, dinliyor}, {2, pencere}}, 2, true)
	if !b.Acik || !b.Dinleme || !b.Pencere || !b.Mikrofon || b.Durum != protokol.MasaDurumPencere {
		t.Errorf("iki oturum, tercih 2: %#v", b)
	}
	if b := masaBirlestir(true, []oturumMasasi{{1, dinliyor}, {2, pencere}}, 0, false); b.Durum != protokol.MasaDurumDinliyor {
		t.Errorf("tercih yok: ilk oturumun durumu: %#v", b)
	}
	// Asama 8.3: kamera herhangi bir oturumda aciksa bilgi.masa.kamera; JSON'da
	// yalniz acikken yazilir.
	if b.Kamera {
		t.Error("kamera kapaliyken true")
	}
	kamera := pencere
	kamera.Kamera = true
	b = masaBirlestir(true, []oturumMasasi{{1, dinliyor}, {2, kamera}}, 1, true)
	if !b.Kamera {
		t.Errorf("kamera birlesmedi: %#v", b)
	}
	if j, _ := json.Marshal(protokol.MasaBilgisi{Acik: true}); strings.Contains(string(j), "kamera") {
		t.Errorf("kamera kapaliyken JSON'da yazilmamali: %s", j)
	}
	// mikrofon listesi, kullanilan aygit, yedek ve sessizlik
	// tercih edilen oturumun parcasindandir.
	birinci := dinliyor
	birinci.Mikrofonlar = []protokol.MikrofonBilgisi{{Ad: "Dizi", Kimlik: "a", Varsayilan: true}}
	birinci.MikrofonAdi, birinci.MikrofonSessiz = "Dizi", true
	ikinci := dinliyor
	ikinci.Mikrofonlar = []protokol.MikrofonBilgisi{{Ad: "C920", Kimlik: "b"}}
	ikinci.MikrofonAdi, ikinci.MikrofonYedek = "C920", true
	b = masaBirlestir(true, []oturumMasasi{{1, birinci}, {2, ikinci}}, 2, true)
	if b.MikrofonAdi != "C920" || !b.MikrofonYedek || b.MikrofonSessiz || len(b.Mikrofonlar) != 1 || b.Mikrofonlar[0].Kimlik != "b" {
		t.Errorf("tercih 2'nin mikrofonu: %#v", b)
	}
	b = masaBirlestir(true, []oturumMasasi{{1, birinci}, {2, ikinci}}, 0, false)
	if b.MikrofonAdi != "Dizi" || !b.MikrofonSessiz || b.MikrofonYedek {
		t.Errorf("tercih yok: ilk oturumun mikrofonu: %#v", b)
	}
	b.Mikrofonlar[0].Ad = "degisti"
	if birinci.Mikrofonlar[0].Ad != "Dizi" {
		t.Error("liste kopyalanmali (parcanin son durumu degismemeli)")
	}
}
