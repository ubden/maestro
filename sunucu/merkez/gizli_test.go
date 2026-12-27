package merkez

import (
	"encoding/json"
	"strings"
	"testing"

	"github.com/ubden/maestro/protokol"
)

func TestKabukGizliYetenek(t *testing.T) {
	o, gunluk := kaldirOrtami(t)
	yolla := func(ajan string, gizli map[string]string) (int, string) {
		arg, _ := json.Marshal(protokol.KabukArg{Komut: "hostname", Gizli: gizli})
		w := istekYap(o.m, "POST", "/yerel/gorev", protokol.GorevIstegi{Ajan: ajan, Tur: protokol.TurKabuk, Arg: arg}, o.m.yerelBaslik(), "")
		if w.Code == 200 {
			return 200, ""
		}
		return w.Code, hataKodu(t, w)
	}
	gizli := map[string]string{"PAROLA": "ornek-deger"}

	eski := kaydet(t, o.m, "Eski PC", "")
	c := o.baglanBilgi(t, eski, protokol.Bilgi{OS: "windows", Yetenekler: []string{protokol.YetenekKabuk}})
	defer c.CloseNow()
	if kod, h := yolla(eski.AjanID, gizli); kod != 409 || h != protokol.HataYetenekYok {
		t.Fatalf("eski ajana gizli deger gitmemeli: %d %s", kod, h)
	}
	if kod, h := yolla(eski.AjanID, nil); kod != 200 {
		t.Fatalf("gizlisiz komut eski ajana gitmeli: %d %s", kod, h)
	}

	yeni := kaydet(t, o.m, "Yeni PC", "")
	c2 := o.baglanBilgi(t, yeni, protokol.Bilgi{OS: "windows", Yetenekler: []string{protokol.YetenekKabuk, protokol.YetenekKabukGizli}})
	defer c2.CloseNow()
	if kod, h := yolla(yeni.AjanID, gizli); kod != 200 {
		t.Fatalf("yeni ajana gitmeli: %d %s", kod, h)
	}
	if strings.Contains(gunluk(), "ornek-deger") {
		t.Fatal("gunlukte gizli deger var")
	}
}
