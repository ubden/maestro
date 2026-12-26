package merkez

import (
	"context"
	"encoding/json"
	"errors"
	"net/http"
	"sync"

	"github.com/ubden/maestro/protokol"
)

var (
	errCevrimdisi = errors.New("ajan çevrimdışı")
	errKapandi    = errors.New("merkez kapanıyor")
)

// gorevYurut, ajanda gorev baslatir ve bitene dek bekler; cikti parcalarini
// ilet'e aktarir (ilet nil olabilir). ctx biterse ajana iptal yollar.
// Merkezin birden cok gorevi zincirleyen islemleri (dosya aktarimi,
// uyandirma) bununla yurutulur.
func (m *Merkez) gorevYurut(ctx context.Context, ajan *AjanKaydi, tur string, arg any, zaman int, ilet func(akis, veri string)) (*protokol.Bitti, error) {
	ham, err := json.Marshal(arg)
	if err != nil {
		return nil, err
	}
	return m.gorevYurutIstek(ctx, ajan, &protokol.GorevIstegi{Tur: tur, Arg: ham, ZamanAsimiSn: zaman}, ilet)
}

// gorevYurutIstek, gorevYurut'un hazir istekle (kaynak dahil) bicimidir.
func (m *Merkez) gorevYurutIstek(ctx context.Context, ajan *AjanKaydi, istek *protokol.GorevIstegi, ilet func(akis, veri string)) (*protokol.Bitti, error) {
	b := m.baglantiBul(ajan.ID)
	if b == nil {
		return nil, errCevrimdisi
	}
	g, err := m.gorevBaslat(ajan, b, istek)
	if err != nil {
		return nil, errCevrimdisi
	}
	sonraki := 0
	for {
		g.mu.Lock()
		bas := max(sonraki-g.atilan, 0)
		yeni := append([]protokol.CiktiParcasi(nil), g.parcalar[bas:]...)
		sonraki = g.atilan + len(g.parcalar)
		bitti := g.bitti
		son := protokol.Bitti{Gorev: g.id, Kod: g.kod, Hata: g.hata}
		if bitti {
			son.Sonuc = g.teslimSonucuKilitli()
		}
		degisti := g.degisti
		g.mu.Unlock()

		if ilet != nil {
			for _, p := range yeni {
				ilet(p.Akis, p.Veri)
			}
		}
		if bitti {
			return &son, nil
		}
		select {
		case <-degisti:
		case <-ctx.Done():
			if m.baglantiBul(g.ajanID) != g.bag || g.bag.yaz(&protokol.IptalMesaji{Gorev: g.id}) != nil {
				m.gorevBitir(g, -1, protokol.HataIptal, nil)
			}
			return nil, ctx.Err()
		case <-m.kapandi:
			return nil, errKapandi
		}
	}
}

// akisYanit, yerel API'nin akisli (satir satir JSON) yanitidir: "cikti"
// cerceveleri ve sonda tek "bitti".
type akisYanit struct {
	mu sync.Mutex
	w  http.ResponseWriter
	dc *http.ResponseController
}

func akisBaslat(w http.ResponseWriter) *akisYanit {
	w.Header().Set("Content-Type", "application/x-ndjson; charset=utf-8")
	w.Header().Set("Cache-Control", "no-store")
	w.Header().Set("X-Accel-Buffering", "no")
	w.WriteHeader(http.StatusOK)
	a := &akisYanit{w: w, dc: http.NewResponseController(w)}
	_ = a.dc.Flush()
	return a
}

func (a *akisYanit) yaz(m protokol.Mesaj) {
	veri, err := protokol.Kodla(m)
	if err != nil {
		return
	}
	a.mu.Lock()
	defer a.mu.Unlock()
	if _, err := a.w.Write(append(veri, '\n')); err == nil {
		_ = a.dc.Flush()
	}
}

// cikti, bir cikti satiri yollar.
func (a *akisYanit) cikti(akis, veri string) {
	if veri == "" {
		return
	}
	a.yaz(&protokol.Cikti{Akis: akis, Veri: veri})
}

// bilgi, err akisina tek satir yollar.
func (a *akisYanit) bilgi(satir string) {
	a.cikti(protokol.AkisErr, satir+"\n")
}

// bitti, son cerceveyi yollar.
func (a *akisYanit) bitti(kod int, hata string, sonuc any) {
	b := &protokol.Bitti{Kod: kod, Hata: hata}
	if sonuc != nil {
		if ham, err := json.Marshal(sonuc); err == nil {
			b.Sonuc = ham
		}
	}
	a.yaz(b)
}
