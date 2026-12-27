package istemci

import (
	"sort"
	"strings"
	"sync"

	"github.com/ubden/maestro/protokol"
)

const gizliOrtu = "•••"

// gizliyiOrt, ciktida gecen gizli degerin yerine gizliOrtu yazar. Ortme
// ajandadir: deger cihazdan hic cikmaz, merkezin gorev kaydi da konsol da onu
// gormez. Iki akis ayri goroutine'lerden yazar. bosalt, bekleyen son parcayi
// yazar (surec bittikten sonra cagrilir).
func gizliyiOrt(cikti ciktiYaz, gizli map[string]string) (yaz ciktiYaz, bosalt func()) {
	var degerler []string
	for _, d := range gizli {
		if len(d) >= protokol.GizliEnKisaOrtu {
			degerler = append(degerler, d)
		}
	}
	if len(degerler) == 0 {
		return cikti, func() {}
	}
	// Uzun once: biri otekinin basiysa uzun olan butun ortulur.
	sort.Slice(degerler, func(i, j int) bool { return len(degerler[i]) > len(degerler[j]) })
	var mu sync.Mutex
	bekleyen := map[string]string{}
	yaz = func(akis, veri string) {
		mu.Lock()
		defer mu.Unlock()
		metin, kalan := gizliSuz(bekleyen[akis]+veri, degerler, false)
		bekleyen[akis] = kalan
		if metin != "" {
			cikti(akis, metin)
		}
	}
	return yaz, func() {
		mu.Lock()
		defer mu.Unlock()
		for _, akis := range []string{protokol.AkisOut, protokol.AkisErr} {
			if metin, _ := gizliSuz(bekleyen[akis], degerler, true); metin != "" {
				cikti(akis, metin)
			}
			delete(bekleyen, akis)
		}
	}
}

// gizliSuz, s'yi bastan tarar. s'nin sonu bir degerin basi olabilirse (son
// parca degilse) oradan otesini bekletir. degerler uzundan kisaya siralidir.
func gizliSuz(s string, degerler []string, son bool) (metin, kalan string) {
	var b strings.Builder
	for i := 0; i < len(s); {
		n := 0
		for _, d := range degerler {
			if strings.HasPrefix(s[i:], d) {
				n = len(d)
				break
			}
			if !son && strings.HasPrefix(d, s[i:]) {
				return b.String(), s[i:]
			}
		}
		if n > 0 {
			b.WriteString(gizliOrtu)
			i += n
			continue
		}
		b.WriteByte(s[i])
		i++
	}
	return b.String(), ""
}
