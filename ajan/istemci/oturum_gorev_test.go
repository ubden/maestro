package istemci

import (
	"context"
	"encoding/json"
	"strings"
	"testing"

	"github.com/ubden/maestro/protokol"
)

// TestOturumGorevleriYalnizOturumIsleriyle: Asama 9 gorevleri yalniz oturum
// parcasinda (OturumIsleri) yurutulur ve yetenekleri bildirilir; konsol
// kipinde ayni tablo verilse de "desteklenmiyor".
func TestOturumGorevleriYalnizOturumIsleriyle(t *testing.T) {
	sahte := func(context.Context, json.RawMessage, CiktiYaz) (int, string, any) { return 0, "", "tamam" }
	tablo := map[string]Yurutucu{protokol.TurKlavye: sahte, protokol.TurFare: sahte, protokol.TurEkranGoruntusu: sahte}
	konsol := Yeni(Ayar{OturumGorevleri: tablo})
	if k, h, _ := konsol.GorevYurut(context.Background(), protokol.TurKlavye, nil, func(string, string) {}); k != -1 || h != protokol.HataDesteklenmiyor {
		t.Fatalf("konsol kipi: %d %s", k, h)
	}
	if y := konsol.OturumYetenekleri(); len(y) != 0 {
		t.Fatalf("konsol kipi yetenek bildirmemeli: %v", y)
	}
	parca := Yeni(Ayar{OturumIsleri: true, OturumGorevleri: tablo})
	if k, h, s := parca.GorevYurut(context.Background(), protokol.TurKlavye, nil, func(string, string) {}); k != 0 || h != "" || s != "tamam" {
		t.Fatalf("parça: %d %s %v", k, h, s)
	}
	if y := strings.Join(parca.OturumYetenekleri(), ","); y != "ekran,girdi" {
		t.Fatalf("yetenekler: %s", y)
	}
	if b := parca.bilgi(); !strings.Contains(strings.Join(b.Yetenekler, ","), "ekran,girdi") {
		t.Fatalf("bilgi.yetenekler: %v", b.Yetenekler)
	}
	if k, h, _ := parca.GorevYurut(context.Background(), protokol.TurKisayol, nil, func(string, string) {}); k != -1 || h != protokol.HataDesteklenmiyor {
		t.Fatalf("tabloda olmayan tür: %d %s", k, h)
	}
}
