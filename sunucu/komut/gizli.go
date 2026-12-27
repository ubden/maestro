package komut

import (
	"os"
	"strings"

	"github.com/ubden/maestro/protokol"
)

const (
	gizliOrtu = "•••"
	// gizliEnKisa'dan kisa deger ciktida ortulmez: "1" gibi bir deger butun
	// ciktiyi bozardi.
	gizliEnKisa = 4
)

// gizliOku, adlari verilen degerleri bu surecin ortamindan okur. Deger komuta
// yazilmaz; yazildiysa istek hic gitmez.
func gizliOku(adlar, komut string) (map[string]string, error) {
	if strings.TrimSpace(adlar) == "" {
		return nil, nil
	}
	g := map[string]string{}
	for _, ad := range strings.Split(adlar, ",") {
		ad = strings.TrimSpace(ad)
		deger := os.Getenv(ad)
		if deger == "" {
			return nil, hataYap(CikisKullanim, "--gizli %s: bu adla bir ortam değişkeni yok; değeri maestro-secret run --env %s=<yol> -- ile verin", ad, ad)
		}
		if len(deger) >= gizliEnKisa && strings.Contains(komut, deger) {
			return nil, hataYap(CikisKullanim, "--gizli %s: değer komutun içinde açık yazılı; komutta adını kullanın", ad)
		}
		g[ad] = deger
	}
	if err := protokol.GizliDenetle(g); err != nil {
		return nil, hataYap(CikisKullanim, "%v", err)
	}
	return g, nil
}

// gizliyiOrt, ciktida gecen gizli degerin yerine gizliOrtu yazar. Deger iki
// parcaya bolunebilir: bir degerin basi olabilecek son baytlar sonraki parcaya
// kadar bekler; bosalt kalanlari yazar.
func gizliyiOrt(yaz func(*protokol.Cikti), gizli map[string]string) (func(*protokol.Cikti), func()) {
	var degerler []string
	for _, d := range gizli {
		if len(d) >= gizliEnKisa {
			degerler = append(degerler, d)
		}
	}
	if len(degerler) == 0 {
		return yaz, func() {}
	}
	bekleyen := map[string]string{}
	ort := func(c *protokol.Cikti) {
		s := bekleyen[c.Akis] + c.Veri
		for _, d := range degerler {
			s = strings.ReplaceAll(s, d, gizliOrtu)
		}
		kal := 0
		for _, d := range degerler {
			for n := min(len(d)-1, len(s)); n > kal; n-- {
				if strings.HasSuffix(s, d[:n]) {
					kal = n
					break
				}
			}
		}
		bekleyen[c.Akis] = s[len(s)-kal:]
		if s = s[:len(s)-kal]; s != "" {
			k := *c
			k.Veri = s
			yaz(&k)
		}
	}
	return ort, func() {
		for akis, s := range bekleyen {
			if s != "" {
				yaz(&protokol.Cikti{Akis: akis, Veri: s})
			}
		}
		clear(bekleyen)
	}
}
