package komut

import (
	"strings"
	"testing"

	"github.com/ubden/maestro/protokol"
)

func TestGizliOku(t *testing.T) {
	t.Setenv("SINAMA_PAROLA", "ornek-deger")
	t.Setenv("SINAMA_BOS", "")
	if g, err := gizliOku("", "hostname"); g != nil || err != nil {
		t.Fatalf("bayraksiz: %v %v", g, err)
	}
	g, err := gizliOku(" SINAMA_PAROLA ", "net use $env:SINAMA_PAROLA")
	if err != nil || g["SINAMA_PAROLA"] != "ornek-deger" {
		t.Fatalf("okunmadi: %v %v", g, err)
	}
	for ad, komut := range map[string]string{"SINAMA_BOS": "x", "SINAMA_YOK": "x", "SINAMA_PAROLA": "net use ornek-deger", "SINAMA PAROLA": "x"} {
		_, err := gizliOku(ad, komut)
		if err == nil || strings.Contains(err.Error(), "ornek-deger") {
			t.Errorf("%s: hata beklenirdi, deger gecmemeli: %v", ad, err)
		}
	}
}

func TestGizliyiOrt(t *testing.T) {
	dene := func(parcalar ...string) string {
		var b strings.Builder
		yaz, bosalt := gizliyiOrt(func(c *protokol.Cikti) { b.WriteString(c.Veri) }, map[string]string{"A": "ornek-deger", "B": "1"})
		for _, p := range parcalar {
			yaz(&protokol.Cikti{Akis: protokol.AkisOut, Veri: p})
		}
		bosalt()
		return b.String()
	}
	for _, d := range []struct {
		parcalar []string
		beklenen string
	}{
		{[]string{"a ornek-deger b 1\n"}, "a ••• b 1\n"},
		{[]string{"a orn", "ek-de", "ger b"}, "a ••• b"},
		{[]string{"a orn", "ekler"}, "a ornekler"},
		{[]string{"ornek-dege"}, "ornek-dege"},
		{[]string{"ornek-degerornek-deger"}, "••••••"},
	} {
		if got := dene(d.parcalar...); got != d.beklenen {
			t.Errorf("%q: %q, beklenen %q", d.parcalar, got, d.beklenen)
		}
	}
}
