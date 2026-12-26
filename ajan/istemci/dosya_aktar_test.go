package istemci

import (
	"bytes"
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"testing"

	"github.com/ubden/maestro/protokol"
)

// kucukDepo, PUT ile yazilan ve GET ile okunan bellek ici depodur.
type kucukDepo struct {
	mu   sync.Mutex
	veri map[string][]byte
}

func (d *kucukDepo) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	d.mu.Lock()
	defer d.mu.Unlock()
	anahtar := r.URL.RequestURI()
	switch r.Method {
	case http.MethodPut:
		b, _ := io.ReadAll(r.Body)
		d.veri[anahtar] = b
		w.Header().Set("ETag", fmt.Sprintf(`"%d"`, len(b)))
	case http.MethodGet:
		b, ok := d.veri[anahtar]
		if !ok {
			http.NotFound(w, r)
			return
		}
		w.Write(b)
	}
}

func depoSunucusu(t *testing.T) (*kucukDepo, *httptest.Server) {
	d := &kucukDepo{veri: map[string][]byte{}}
	s := httptest.NewServer(d)
	t.Cleanup(s.Close)
	return d, s
}

func ozetMetni(b []byte) string {
	t := sha256.Sum256(b)
	return hex.EncodeToString(t[:])
}

func TestDosyaYukleGorevi(t *testing.T) {
	d, s := depoSunucusu(t)
	i := &Istemci{}
	dizin := t.TempDir()
	yol := filepath.Join(dizin, "Rapor Ağustos.pdf")
	veri := bytes.Repeat([]byte("0123456789"), 100) // 1000 bayt
	os.WriteFile(yol, veri, 0o600)
	yukle := func(a protokol.DosyaYukleArg) (int, string, protokol.DosyaYukleSonuc, string) {
		var top toplayici
		kod, hata, sonuc := i.dosyaYukleYurut(context.Background(), argYap(t, a), top.yaz)
		var s protokol.DosyaYukleSonuc
		if sonuc != nil {
			ham, _ := json.Marshal(sonuc)
			json.Unmarshal(ham, &s)
		}
		_, e := top.cikti()
		return kod, hata, s, e
	}
	// Tek parca.
	kod, hata, sonuc, errc := yukle(protokol.DosyaYukleArg{Yol: yol, URL: s.URL + "/tek"})
	if kod != 0 || hata != "" || sonuc.Sha256 != ozetMetni(veri) || sonuc.Boyut != 1000 || sonuc.Ad != "Rapor Ağustos.pdf" || !bytes.Equal(d.veri["/tek"], veri) {
		t.Fatalf("tek parca: %d %q %#v", kod, hata, sonuc)
	}
	if !strings.Contains(errc, "[yukleme] %100") {
		t.Fatalf("ilerleme satiri yok: %q", errc)
	}
	// Siniri asan dosya yuklenmeden parcali_gerekli doner.
	onceki := len(d.veri)
	kod, hata, sonuc, _ = yukle(protokol.DosyaYukleArg{Yol: yol, URL: s.URL + "/buyuk", TekSiniri: 999})
	if kod != -1 || hata != protokol.HataParcaliGerekli || sonuc.Boyut != 1000 || sonuc.Sha256 != "" || len(d.veri) != onceki {
		t.Fatalf("parcali_gerekli: %d %q %#v", kod, hata, sonuc)
	}
	// Cok parcali: yalniz verilen parcalar yuklenir, ozet butun dosyanindir.
	kod, hata, sonuc, _ = yukle(protokol.DosyaYukleArg{Yol: yol, Boyut: 1000, ParcaBoyutu: 300, ToplamParca: 4, Parcalar: []protokol.ParcaAdresi{{No: 2, URL: s.URL + "/p2"}, {No: 4, URL: s.URL + "/p4"}}})
	if kod != 0 || hata != "" || sonuc.Sha256 != ozetMetni(veri) || len(sonuc.Etiketler) != 2 || sonuc.Etiketler[1].No != 4 || sonuc.Etiketler[1].ETag != `"100"` {
		t.Fatalf("cok parcali: %d %q %#v", kod, hata, sonuc)
	}
	if !bytes.Equal(d.veri["/p2"], veri[300:600]) || !bytes.Equal(d.veri["/p4"], veri[900:]) {
		t.Fatal("parca icerikleri yanlis")
	}
	// Boyut degismis.
	if kod, hata, _, _ := yukle(protokol.DosyaYukleArg{Yol: yol, Boyut: 999, ParcaBoyutu: 300, ToplamParca: 4, Parcalar: []protokol.ParcaAdresi{{No: 1, URL: s.URL + "/x"}}}); kod != -1 || hata != protokol.HataDosyaDegisti {
		t.Fatalf("degisen boyut dosya_degisti vermeli: %d %q", kod, hata)
	}
	hatalar := []struct {
		a    protokol.DosyaYukleArg
		hata string
	}{
		{protokol.DosyaYukleArg{Yol: filepath.Join(dizin, "yok.pdf"), URL: s.URL + "/y"}, protokol.HataDosyaYok},
		{protokol.DosyaYukleArg{Yol: dizin, URL: s.URL + "/y"}, protokol.HataGecersizArg},
		{protokol.DosyaYukleArg{Yol: yol}, protokol.HataGecersizArg},
		{protokol.DosyaYukleArg{Yol: yol, ParcaBoyutu: 300, Parcalar: []protokol.ParcaAdresi{{No: 9, URL: s.URL + "/y"}}}, protokol.HataGecersizArg},
		{protokol.DosyaYukleArg{Yol: yol, URL: "http://127.0.0.1:1/kapali"}, protokol.HataAktarim},
	}
	for _, h := range hatalar {
		if kod, hata, _, _ := yukle(h.a); kod != -1 || hata != h.hata {
			t.Errorf("%#v: %d %q, beklenen %q", h.a, kod, hata, h.hata)
		}
	}
}

func TestDosyaIndirGorevi(t *testing.T) {
	d, s := depoSunucusu(t)
	veri := []byte("indirilen içerik")
	d.veri["/n"] = veri
	kok := t.TempDir()
	belgeler := filepath.Join(kok, "Belgeler")
	var acilan []string
	i := &Istemci{ayar: Ayar{
		Klasorler: map[string]string{protokol.KokBelgeler: belgeler, protokol.KokIndirilenler: filepath.Join(kok, "Indirilenler")},
		Acici:     func(yol string) error { acilan = append(acilan, yol); return nil },
	}}
	indir := func(a protokol.DosyaIndirArg) (int, string, protokol.DosyaIndirSonuc) {
		var top toplayici
		kod, hata, sonuc := i.dosyaIndirYurut(context.Background(), argYap(t, a), top.yaz)
		var s protokol.DosyaIndirSonuc
		if sonuc != nil {
			ham, _ := json.Marshal(sonuc)
			json.Unmarshal(ham, &s)
		}
		return kod, hata, s
	}
	// Bilinen klasor (yoksa olusturulur) + ac.
	kod, hata, s1 := indir(protokol.DosyaIndirArg{URL: s.URL + "/n", Yol: "belgeler", Ad: "rapor.pdf", Sha256: ozetMetni(veri), Ac: true})
	if kod != 0 || hata != "" || s1.Yol != filepath.Join(belgeler, "rapor.pdf") || !s1.Acildi || len(acilan) != 1 || acilan[0] != s1.Yol {
		t.Fatalf("belgeler: %d %q %#v %v", kod, hata, s1, acilan)
	}
	// Bos yol: indirilenler; ad yol iceriyorsa temizlenir.
	kod, _, s2 := indir(protokol.DosyaIndirArg{URL: s.URL + "/n", Ad: `..\..\kotu:ad.txt`})
	if kod != 0 || s2.Yol != filepath.Join(kok, "Indirilenler", "kotu_ad.txt") {
		t.Fatalf("indirilenler: %d %#v", kod, s2)
	}
	// Mutlak klasor (ayiracla) ve mutlak dosya yolu; cakisma "(2)".
	kod, _, s3 := indir(protokol.DosyaIndirArg{URL: s.URL + "/n", Yol: belgeler + string(filepath.Separator), Ad: "rapor.pdf"})
	if kod != 0 || filepath.Base(s3.Yol) != "rapor (2).pdf" {
		t.Fatalf("cakisma: %d %#v", kod, s3)
	}
	hedef := filepath.Join(kok, "ozel", "ad.bin")
	if kod, _, s4 := indir(protokol.DosyaIndirArg{URL: s.URL + "/n", Yol: hedef, Ad: "yok-sayilir"}); kod != 0 || s4.Yol != hedef {
		t.Fatalf("mutlak dosya yolu: %d %#v", kod, s4)
	}
	// Acici hata verirse indirme yine basarili, acilamadi dolu.
	i.ayar.Acici = func(string) error { return fmt.Errorf("etkileşimli oturum yok") }
	if kod, _, s5 := indir(protokol.DosyaIndirArg{URL: s.URL + "/n", Yol: "belgeler", Ad: "x.pdf", Ac: true}); kod != 0 || s5.Acildi || s5.Acilamadi != "etkileşimli oturum yok" {
		t.Fatalf("acilamadi: %d %#v", kod, s5)
	}
	// Ozet uyusmazligi.
	if kod, hata, _ := indir(protokol.DosyaIndirArg{URL: s.URL + "/n", Yol: "belgeler", Ad: "bozuk.pdf", Sha256: strings.Repeat("a", 64)}); kod != -1 || hata != protokol.HataOzetUyusmuyor {
		t.Fatalf("ozet: %d %q", kod, hata)
	}
	if _, err := os.Stat(filepath.Join(belgeler, "bozuk.pdf")); err == nil {
		t.Fatal("ozeti tutmayan dosya kalmamali")
	}
	for _, a := range []protokol.DosyaIndirArg{{URL: ""}, {URL: s.URL + "/n", Yol: "goreli/yol"}, {URL: s.URL + "/n", Yol: "belgeler"}} {
		if kod, hata, _ := indir(a); kod != -1 || hata != protokol.HataGecersizArg {
			t.Errorf("%#v gecersiz_arg vermeli: %d %q", a, kod, hata)
		}
	}
	if kod, hata, _ := indir(protokol.DosyaIndirArg{URL: s.URL + "/yok", Yol: "belgeler", Ad: "y"}); kod != -1 || hata != protokol.HataNesneYok {
		t.Fatalf("olmayan nesne nesne_yok vermeli: %d %q", kod, hata)
	}
}
