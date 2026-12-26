//go:build windows && amd64

package masa

import (
	"sync"
	"time"
)

// bolgeIzleyici, tiklama gecirgen pencerenin tiklanabilir bolgelerini izler
// (Asama 7.5; once masa-dene el komutundaydi): sayfa bolgeleri CSS pikseliyle
// bildirir, Go gercek imleci BolgeAraligi'nda okur ve imlec bir bolgenin
// ustundeyken pencereyi tiklanabilir yapar, cikinca (BolgePayi gecikmeli)
// yeniden tiklama gecirgen yapar. Gercek fare de el imleci de (SendInput) ayni
// imleci oynattigi icin ikisi de ayni sekilde calisir. Bolge yokken yoklama
// yoktur (bosta maliyet sifir).
type bolgeIzleyici struct {
	mu       sync.Mutex // degisim ve yoklama sirasi
	dpr      float64
	bolgeler []Bolge
	icerde   bool
	gecis    int
	ekran    []Dikdortgen
	dur      chan struct{}
	bitti    chan struct{}
}

// TiklanabilirBolgeler, tiklama gecirgen pencerede tiklamayi alacak sayfa
// bolgelerini (CSS pikseli, gorunum koordinati) ve sayfanin DPR'sini
// belirler. Bos liste izlemeyi durdurur ve pencereyi yeniden tiklama
// gecirgen yapar (imlec bir bolgedeydiyse). Pencerenin tamamini tiklanabilir
// yapmak icin once bos liste, sonra TiklamaGecirgen(false) cagrilir.
func (p *Pencere) TiklanabilirBolgeler(dpr float64, bolgeler []Bolge) error {
	select {
	case <-p.bitti:
		return ErrKapali
	default:
	}
	if len(bolgeler) > EnCokBolge {
		bolgeler = bolgeler[:EnCokBolge]
	}
	b := &p.bolge
	b.mu.Lock()
	b.dpr = dpr
	b.bolgeler = append([]Bolge(nil), bolgeler...)
	baslat := len(bolgeler) > 0 && b.dur == nil
	var dur, bitti chan struct{}
	if len(bolgeler) == 0 && b.dur != nil {
		dur, bitti = b.dur, b.bitti
		b.dur, b.bitti = nil, nil
	}
	if baslat {
		b.dur, b.bitti = make(chan struct{}), make(chan struct{})
		go p.bolgeDongusu(b.dur, b.bitti)
	}
	b.mu.Unlock()
	if dur != nil {
		close(dur)
		<-bitti
		b.mu.Lock()
		icerde := b.icerde
		b.icerde = false
		b.ekran = nil
		b.mu.Unlock()
		if icerde {
			return p.TiklamaGecirgen(true)
		}
	}
	return nil
}

// BolgeIzlemi, tiklanabilir bolge izleyicisinin ozetidir.
func (p *Pencere) BolgeIzlemi() BolgeIzlemi {
	b := &p.bolge
	b.mu.Lock()
	defer b.mu.Unlock()
	return BolgeIzlemi{Icerde: b.icerde, Gecis: b.gecis, Bolge: len(b.bolgeler), Ekran: append([]Dikdortgen(nil), b.ekran...)}
}

func (p *Pencere) bolgeDongusu(dur, bitti chan struct{}) {
	defer close(bitti)
	t := time.NewTicker(BolgeAraligi)
	defer t.Stop()
	for {
		select {
		case <-dur:
			return
		case <-p.bitti:
			return
		case <-t.C:
			p.bolgeYokla()
		}
	}
}

// bolgeYokla, imlecin bolgelere gore yerini denetler; durum degisince
// tiklama gecirgenligini degistirir.
func (p *Pencere) bolgeYokla() {
	b := &p.bolge
	b.mu.Lock()
	defer b.mu.Unlock()
	if len(b.bolgeler) == 0 {
		return
	}
	h := p.hwndDis.Load()
	if v, _, _ := procIsWindowVisible.Call(h); v == 0 {
		return
	}
	ist, ok := istemciEkrani(h)
	if !ok {
		return
	}
	x, y, ok := imlecKonumu()
	if !ok {
		return
	}
	ekr := make([]Dikdortgen, len(b.bolgeler))
	for i, r := range b.bolgeler {
		ekr[i] = BolgeEkran(ist, r, b.dpr)
	}
	b.ekran = ekr
	yeni := BolgeDurumu(b.icerde, x, y, ekr, BolgePayi)
	if yeni == b.icerde {
		return
	}
	if err := p.TiklamaGecirgen(!yeni); err != nil {
		return
	}
	b.icerde = yeni
	b.gecis++
}
