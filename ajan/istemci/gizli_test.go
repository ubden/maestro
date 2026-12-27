package istemci

import (
	"strings"
	"testing"

	"github.com/ubden/maestro/protokol"
)

func TestGizliyiOrt(t *testing.T) {
	gizli := map[string]string{"A": "ornek-deger", "B": "1", "C": "ornek-deger-uzun", "D": "şifre"}
	for _, d := range []struct {
		parcalar []string
		beklenen string
	}{
		{[]string{"a ornek-deger b 1\n"}, "a ••• b 1\n"},
		{[]string{"a orn", "ek-de", "ger b"}, "a ••• b"},
		{[]string{"a orn", "ekler"}, "a ornekler"},
		{[]string{"ornek-dege"}, "ornek-dege"},
		{[]string{"ornek-degerornek-deger"}, "••••••"},
		{[]string{"ornek-deger-uzun."}, "•••."},
		{[]string{"ornek-deger", "-uzun."}, "•••."}, // kisa deger erken ortulup "-uzun" acikta kalmaz
		{[]string{"ornek-deger"}, "•••"},
		{[]string{"[şif", "re]"}, "[•••]"},
	} {
		var b strings.Builder
		yaz, bosalt := gizliyiOrt(func(_, veri string) { b.WriteString(veri) }, gizli)
		for _, p := range d.parcalar {
			yaz(protokol.AkisOut, p)
		}
		bosalt()
		if b.String() != d.beklenen {
			t.Errorf("%q: %q, beklenen %q", d.parcalar, b.String(), d.beklenen)
		}
	}
	// Akislar karismaz.
	var out, errc strings.Builder
	yaz, bosalt := gizliyiOrt(func(akis, veri string) {
		if akis == protokol.AkisErr {
			errc.WriteString(veri)
		} else {
			out.WriteString(veri)
		}
	}, gizli)
	yaz(protokol.AkisOut, "x ornek-")
	yaz(protokol.AkisErr, "deger")
	yaz(protokol.AkisOut, "deger")
	bosalt()
	if out.String() != "x •••" || errc.String() != "deger" {
		t.Errorf("out=%q err=%q", out.String(), errc.String())
	}
}
