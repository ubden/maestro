package komut

import (
	"bytes"
	"encoding/json"
	"io"
	"log"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"

	"github.com/ubden/maestro/protokol"
	"github.com/ubden/maestro/sunucu/merkez"
)

func TestIzinSatiri(t *testing.T) {
	if s := izinSatiri(protokol.AjanOzeti{}); s != "" {
		t.Fatalf("eski merkez: bos olmali: %q", s)
	}
	iz := protokol.AjanIzinleri{Masa: false, Dinleme: true, El: true}
	s := izinSatiri(protokol.AjanOzeti{Izinler: &iz})
	for _, p := range []string{"konuşma (masa) kapalı", "dinleme (çift alkış) açık", "el kontrolü (kamera) açık", "yalnız yönetilir"} {
		if !strings.Contains(s, p) {
			t.Fatalf("%q yok: %s", p, s)
		}
	}
	ac := protokol.TumuAcik()
	if s := izinSatiri(protokol.AjanOzeti{Izinler: &ac}); strings.Contains(s, "yalnız yönetilir") {
		t.Fatalf("masa acikken isaret olmamali: %s", s)
	}
	var w bytes.Buffer
	ayrintiYaz(&w, protokol.AjanOzeti{ID: "aj_1", Ad: "Ev PC", Izinler: &iz})
	if !strings.Contains(w.String(), "  İzinler: konuşma (masa) kapalı") {
		t.Fatalf("ayrinti dokumunde izinler yok:\n%s", w.String())
	}
	for _, d := range []struct {
		s      string
		v, gec bool
	}{{"acik", true, true}, {"açık", true, true}, {"KAPALI", false, true}, {"kapalı", false, true}, {"belki", false, false}} {
		if v, ok := izinDegeri(d.s); v != d.v || ok != d.gec {
			t.Errorf("%q: %v %v", d.s, v, ok)
		}
	}
}

// TestIzinKomutu: gercek merkeze karsi gosterme, degistirme ve kullanim hatalari.
func TestIzinKomutu(t *testing.T) {
	veri := t.TempDir()
	m, err := merkez.Yeni(merkez.Ayar{VeriDizini: veri, Surum: "sinama", Gunluk: log.New(io.Discard, "", 0)})
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(m.Kapat)
	srv := httptest.NewServer(m.Isleyici())
	t.Cleanup(srv.Close)
	anahtar, err := merkez.YerelAnahtarOku(veri)
	if err != nil {
		t.Fatal(err)
	}
	post := func(yol string, govde, hedef any) {
		ham, _ := json.Marshal(govde)
		ist, _ := http.NewRequest("POST", srv.URL+yol, bytes.NewReader(ham))
		ist.Header.Set(protokol.BaslikYerel, anahtar)
		y, err := http.DefaultClient.Do(ist)
		if err != nil {
			t.Fatal(err)
		}
		defer y.Body.Close()
		if err := json.NewDecoder(y.Body).Decode(hedef); err != nil || y.StatusCode != 200 {
			t.Fatalf("%s: %d %v", yol, y.StatusCode, err)
		}
	}
	var ky protokol.KodYaniti
	post("/yerel/kod", protokol.KodIstegi{Ad: "Ayşe'nin PC"}, &ky)
	ham, _ := json.Marshal(protokol.KayitIstegi{Kod: ky.Kod, Bilgi: protokol.Bilgi{OS: "windows"}})
	y, err := http.Post(srv.URL+"/kayit", "application/json", bytes.NewReader(ham))
	if err != nil || y.StatusCode != 200 {
		t.Fatalf("kayit: %v %v", y, err)
	}
	y.Body.Close()

	calis := func(arg ...string) (int, string, string) {
		var out, hata bytes.Buffer
		tam := append([]string{arg[0], "--merkez", srv.URL, "--veri", veri}, arg[1:]...)
		return Calistir(tam, &out, &hata), out.String(), hata.String()
	}
	kod, out, _ := calis("izin", "ayşe")
	if kod != 0 || !strings.Contains(out, "konuşma (masa) kapalı · dinleme (çift alkış) kapalı · el kontrolü (kamera) kapalı · göstererek öğretme (tarayıcı kaydı) kapalı — yalnız yönetilir") {
		t.Fatalf("yeni ajan hepsi kapali gorunmeli: %d %s", kod, out)
	}
	// Otonom Asama 3: ogretme izni ayri acilir, digerlerine dokunmaz.
	kod, out, _ = calis("izin", "ayşe", "ogretme", "acik")
	if kod != 0 || !strings.Contains(out, "el kontrolü (kamera) kapalı · göstererek öğretme (tarayıcı kaydı) açık") {
		t.Fatalf("ogretme acma: %d %s", kod, out)
	}
	if kod, out, _ = calis("izin", "ayşe", "ogretme", "kapali"); kod != 0 || !strings.Contains(out, "öğretme (tarayıcı kaydı) kapalı") {
		t.Fatalf("ogretme kapatma: %d %s", kod, out)
	}
	kod, out, _ = calis("izin", "ayşe", "masa", "acik", "dinleme", "açık")
	if kod != 0 || !strings.Contains(out, "izinler değişti (ajan çevrimdışı; bağlanınca iletilir)") || !strings.Contains(out, "konuşma (masa) açık · dinleme (çift alkış) açık · el kontrolü (kamera) kapalı") {
		t.Fatalf("degistirme: %d %s", kod, out)
	}
	kod, out, _ = calis("izin", "ayşe", "masa", "acik")
	if kod != 0 || !strings.Contains(out, "değişiklik yok") {
		t.Fatalf("ayni deger: %d %s", kod, out)
	}
	kod, out, _ = calis("liste", "--ayrinti")
	if kod != 0 || !strings.Contains(out, "  İzinler: konuşma (masa) açık") {
		t.Fatalf("liste --ayrinti izinleri gostermeli: %d %s", kod, out)
	}
	for _, arg := range [][]string{{"izin"}, {"izin", "ayşe", "masa"}, {"izin", "ayşe", "kamera", "acik"}, {"izin", "ayşe", "masa", "belki"}} {
		if kod, _, _ := calis(arg...); kod != CikisKullanim {
			t.Errorf("%v: kullanim hatasi beklenirdi: %d", arg, kod)
		}
	}
	if kod, _, _ := calis("izin", "yok-boyle-ajan", "el", "acik"); kod != CikisAjanYok {
		t.Fatalf("bilinmeyen ajan: %d", kod)
	}
}
