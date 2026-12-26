package merkez

import (
	"encoding/json"
	"strings"
	"testing"

	"github.com/ubden/maestro/protokol"
)

func TestKaynakTemizle(t *testing.T) {
	for g, b := range map[string]string{
		"": "bilinmiyor", "  konsol:sahip@ornek.com ": "konsol:sahip@ornek.com", "a\nb\tc\x00d‎": "a b cd",
		strings.Repeat("ş", 100): strings.Repeat("ş", kaynakEnCok),
	} {
		if k := kaynakTemizle(g); k != b {
			t.Errorf("%q → %q, beklenen %q", g, k, b)
		}
	}
}

// TestGizliSonucBirKezTeslim: ekran goruntusunun pikselleri ve pano icerigi
// yalniz ilk tuketiciye gider; saklanan sonuc ve sonraki okumalar temizdir.
func TestGizliSonucBirKezTeslim(t *testing.T) {
	pano := "gizli pano"
	ham, _ := json.Marshal(protokol.KisayolSonuc{Ad: protokol.KisayolPanoOku, Pano: &pano, Uzunluk: 10})
	g := &gorev{tur: protokol.TurKisayol}
	g.mu.Lock()
	g.sonucuAyirKilitli(ham)
	ilk := g.teslimSonucuKilitli()
	ikinci := g.teslimSonucuKilitli()
	saklanan := g.sonuc
	g.mu.Unlock()
	if !strings.Contains(string(ilk), pano) || strings.Contains(string(ikinci), pano) || strings.Contains(string(saklanan), pano) {
		t.Fatalf("ilk %s\nikinci %s\nsaklanan %s", ilk, ikinci, saklanan)
	}
	// Asama 9 disindaki turler ve gizli alani olmayan sonuclar degismez.
	k := &gorev{tur: protokol.TurKabuk}
	k.mu.Lock()
	k.sonucuAyirKilitli(json.RawMessage(`{"veri":"x"}`))
	if string(k.teslimSonucuKilitli()) != `{"veri":"x"}` || k.ozelSonuc != nil {
		t.Fatal("kabuk sonucu değişmemeli")
	}
	k.mu.Unlock()
}
