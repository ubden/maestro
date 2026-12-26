//go:build windows

package main

// Bindirme gosterisinin sinama olaylari (masa-dene el --bindirme
// --sentetik ...): imleci OYNATMADAN tiklama gecirgenligi (WindowFromPoint) ve
// Maestro'nun kendi ekran goruntusunden gizlenme (WDA_EXCLUDEFROMCAPTURE).
// Girdi verilmez.

import (
	"fmt"
	"path/filepath"
	"sort"
	"strings"

	"github.com/ubden/maestro/ajan/ekran"
	"github.com/ubden/maestro/ajan/kumanda"
	"github.com/ubden/maestro/ajan/masa"
)

// gecirgenSina: bindirmenin kapladigi dikdortgende 7x7 noktada (ve sayfanin
// bildirdigi rozet bolgesinin ortasinda) WindowFromPoint'in kok penceresi:
// bindirme HIC donmemeli (imlec rozetin ustunde degilken rozet de gecirgen).
// Ayrica kumandanin "imlecin altindaki pencere" kurali (KorunanPencere) o
// noktalarda neyi gorur.
func (o *elOturumu) gecirgenSina() {
	p := o.ek.MasaPenceresi()
	if p == nil {
		o.sonuc("gecirgen: pencere yok")
		return
	}
	h := p.Tutamac()
	b := pencereSorgula(h)
	r := b.Dikdortgen
	mon, _, _ := ekran.Monitorler()
	donen, toplam, korunan := 0, 0, 0
	adlar := map[string]int{}
	for i := 0; i < 7; i++ {
		for j := 0; j < 7; j++ {
			x := int(r.Sol) + int(float64(r.Sag-r.Sol-1)*(0.02+0.16*float64(i)))
			y := int(r.Ust) + int(float64(r.Alt-r.Ust-1)*(0.02+0.16*float64(j)))
			k := noktadakiKok(x, y)
			toplam++
			if k == h {
				donen++
			}
			ad := "(masaüstü)"
			if pb, err := ekran.PencereOku(k, mon); err == nil {
				if v, _ := kumanda.KorunanPencere(&pb, ""); v {
					korunan++
				}
				if pb.Surec != "" {
					ad = filepath.Base(pb.Surec)
				}
			}
			adlar[ad]++
		}
	}
	bi := p.BolgeIzlemi()
	rozet := "rozet bölgesi bildirilmedi"
	if len(bi.Ekran) > 0 {
		e := bi.Ekran[0]
		k := noktadakiKok((e.Sol+e.Sag)/2, (e.Ust+e.Alt)/2)
		rozet = fmt.Sprintf("rozet %v ortası (imleç dışarıda) → bindirme döndü mü: %v", e, k == h)
	}
	var l []string
	for ad, n := range adlar {
		l = append(l, fmt.Sprintf("%s×%d", ad, n))
	}
	sort.Strings(l)
	durum := "TAMAM"
	if donen > 0 {
		durum = "OLMADI"
	}
	o.sonuc("gecirgen: pencere %v; WS_EX_TRANSPARENT=%v WS_EX_LAYERED=%v NOACTIVATE=%v TOPMOST=%v; %d/%d noktada WindowFromPoint bindirmeyi döndü (beklenen 0) — %s; %s; imleç bölgede=%v; korunan (masa/konsol) sayılan nokta %d; alttaki kök pencereler: %s",
		r, b.ExStil&0x20 != 0, b.ExStil&0x80000 != 0, b.ExStil&0x08000000 != 0, b.ExStil&0x8 != 0, donen, toplam, durum, rozet, bi.Icerde, korunan, strings.Join(l, ", "))
}

// yakalamaSina: ayni dikdortgen once olagan (sahibinin ekran goruntusu gibi),
// sonra Maestro'nun ekran goruntusu kancasiyla (masa.MaestroYakalamasi:
// WDA_EXCLUDEFROMCAPTURE) yakalanir; fark bindirmenin cizdigi piksellerdir.
// Maestro goruntusu goruntuYolu'nun yanina "-maestro" ekiyle yazilir.
func (o *elOturumu) yakalamaSina(goruntuYolu string) {
	p := o.ek.MasaPenceresi()
	dd, err := p.Dikdortgen()
	if err != nil {
		o.sonuc("yakalama: %v", err)
		return
	}
	a, err := ekranYakala(dd)
	if err != nil {
		o.sonuc("yakalama: olağan görüntü alınamadı: %v", err)
		return
	}
	geri, n := masa.MaestroYakalamasi()
	sirada, _ := p.YakalamaYakinligi()
	b, err := ekranYakala(dd)
	geri()
	sonra, _ := p.YakalamaYakinligi()
	if err != nil {
		o.sonuc("yakalama: Maestro görüntüsü alınamadı: %v", err)
		return
	}
	fark := 0
	for i := 0; i+3 < len(a.pix) && i+3 < len(b.pix); i += 4 {
		d := absInt(int(a.pix[i])-int(b.pix[i])) + absInt(int(a.pix[i+1])-int(b.pix[i+1])) + absInt(int(a.pix[i+2])-int(b.pix[i+2]))
		if d > 24 {
			fark++
		}
	}
	yol := ""
	if goruntuYolu != "" {
		yol = strings.TrimSuffix(goruntuYolu, filepath.Ext(goruntuYolu)) + "-maestro.png"
		if err := pngYaz(yol, b); err != nil {
			yol = "yazılamadı: " + err.Error()
		}
	}
	o.sonuc("yakalama: Maestro yakalamasında gizlenen pencere %d; görüntü yakınlığı yakalama sırasında 0x%X, sonra 0x%X; olağan ile Maestro görüntüsü arasında farklı piksel %d (%%%.2f; bindirmenin çizdiği yerler); Maestro görüntüsü %s",
		n, sirada, sonra, fark, 100*float64(fark)/float64(max(1, len(a.pix)/4)), yol)
}

func absInt(v int) int {
	if v < 0 {
		return -v
	}
	return v
}
