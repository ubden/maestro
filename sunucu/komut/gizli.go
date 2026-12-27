package komut

import (
	"os"
	"strings"

	"github.com/ubden/maestro/protokol"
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
		if len(deger) >= protokol.GizliEnKisaOrtu && strings.Contains(komut, deger) {
			return nil, hataYap(CikisKullanim, "--gizli %s: değer komutun içinde açık yazılı; komutta adını kullanın", ad)
		}
		g[ad] = deger
	}
	if err := protokol.GizliDenetle(g); err != nil {
		return nil, hataYap(CikisKullanim, "%v", err)
	}
	return g, nil
}
