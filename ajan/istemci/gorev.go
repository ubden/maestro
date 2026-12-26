package istemci

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"time"

	"github.com/ubden/maestro/protokol"
)

var (
	// ErrGorevZamanAsimi, gorev baglaminin zaman asimi nedenidir.
	ErrGorevZamanAsimi = errors.New("zaman asimi")
	// ErrGorevIptal, gorev baglaminin iptal nedenidir (merkez ya da servis iptali).
	ErrGorevIptal = errors.New("iptal edildi")
	// ErrOturumBitti, gorevin baglantisi (WebSocket ya da oturum borusu)
	// bittigi icin kesildigini soyler.
	ErrOturumBitti = errors.New("oturum bitti")

	errZamanAsimi  = ErrGorevZamanAsimi
	errIptalEdildi = ErrGorevIptal
	errOturumBitti = ErrOturumBitti

	errDesteklenmiyor = errors.New("bu işletim sisteminde desteklenmiyor")
)

// CiktiYaz, gorev ciktisinin bir parcasini yollar.
type CiktiYaz func(akis, veri string)

// Yurutucu, bir gorev turunu yurutur. Baglam iptal edilince (zaman asimi ya
// da iptal) isi birakip donmelidir; hata kodunu cagiran belirler.
type Yurutucu func(ctx context.Context, arg json.RawMessage, cikti CiktiYaz) (kod int, hata string, sonuc any)

// Paket ici eski adlar.
type (
	ciktiYaz = CiktiYaz
	yurutucu = Yurutucu
)

// yurutuculer, ajan ayarina bagli olmayan gorev turleridir.
var yurutuculer = map[string]yurutucu{
	protokol.TurYokla: yoklaYurut,
	protokol.TurWol:   wolYurut,
}

// yurutucuBul, gorev turunun bu surecteki yurutucusunu dondurur. Listede
// olmayan tur "desteklenmiyor" ile yanitlanir.
func (i *Istemci) yurutucuBul(tur string) (yurutucu, bool) {
	if i.ayar.OturumIsleri {
		if y, var_ := i.ayar.OturumGorevleri[tur]; var_ && y != nil {
			return y, true
		}
	}
	switch tur {
	case protokol.TurKabuk:
		return i.kabukYurut, true
	case protokol.TurClaude:
		return i.claudeYurut, true
	case protokol.TurDosyaBul:
		return i.dosyaBulYurut, true
	case protokol.TurDosyaYukle:
		return i.dosyaYukleYurut, true
	case protokol.TurDosyaIndir:
		return i.dosyaIndirYurut, true
	case protokol.TurKilitle:
		if i.ayar.OturumIsleri {
			return i.kilitleYurut, true
		}
		return nil, false
	case protokol.TurGuncelle:
		if i.ayar.GuncelleGorevi != nil {
			return i.ayar.GuncelleGorevi, true
		}
		return nil, false
	case protokol.TurTv: // Asama 10
		if i.tvEtkin() {
			return i.tvYurut, true
		}
		return nil, false
	}
	y, ok := yurutuculer[tur]
	return y, ok
}

// yurutucuSec, once Yonlendir'e (servis kipi) sorar, sonra yerel yurutucuyu
// arar.
func (i *Istemci) yurutucuSec(tur string, arg json.RawMessage) (yurutucu, bool) {
	if f := i.ayar.Yonlendir; f != nil {
		if y, ok := f(tur, arg); ok && y != nil {
			return y, true
		}
	}
	return i.yurutucuBul(tur)
}

// Destekler, gorev turunun bu surecte yerel olarak yurutulebildigini soyler.
func (i *Istemci) Destekler(tur string) bool {
	_, ok := i.yurutucuBul(tur)
	return ok
}

// kesilmeNedeni, kesilen gorev baglaminin nedenini hata koduna cevirir.
func kesilmeNedeni(ctx context.Context) string {
	switch context.Cause(ctx) {
	case errZamanAsimi:
		return protokol.HataZamanAsimi
	case errIptalEdildi:
		return protokol.HataIptal
	}
	return protokol.HataBaglantiKoptu
}

// GorevYurut, tek gorevi bu surecte (Yonlendir'e sormadan) yurutur. Oturum
// parcasi servisten gelen gorevleri bununla yurutur. Baglam kesildiyse kod
// -1, hata baglamin nedenidir (ErrGorevZamanAsimi -> zaman_asimi,
// ErrGorevIptal -> iptal, diger -> baglanti_koptu); kesilen gorevin urettigi
// sonuc (claude: oturum kimligi) korunur.
func (i *Istemci) GorevYurut(ctx context.Context, tur string, arg json.RawMessage, cikti CiktiYaz) (int, string, any) {
	y, ok := i.yurutucuBul(tur)
	if !ok {
		return -1, protokol.HataDesteklenmiyor, nil
	}
	kod, hata, sonuc := guvenliYurut(ctx, y, arg, cikti)
	if ctx.Err() != nil {
		kod, hata = -1, kesilmeNedeni(ctx)
	}
	return kod, hata, sonuc
}

// bitir, gorevin sonucunu merkeze bildirir.
func (o *oturum) bitir(gorev string, kod int, hata string, sonuc any) {
	b := &protokol.Bitti{Gorev: gorev, Kod: kod, Hata: hata}
	if sonuc != nil {
		if ham, err := json.Marshal(sonuc); err == nil {
			b.Sonuc = ham
		}
	}
	if err := o.yaz(b); err != nil && o.ctx.Err() == nil {
		o.ist.gunluk.Printf("görev sonucu gönderilemedi (%s): %v", gorev, err)
	}
}

// sinirsizTur, es zamanli gorev sinirina sayilmayan denetim gorevleridir.
func sinirsizTur(tur string) bool {
	return tur == protokol.TurDurdurmaKodu || tur == protokol.TurKendiniKaldir || tur == protokol.TurOturumBilgi || tur == protokol.TurGuncelle
}

// GorevKabulu, yeni gorev kabulunu acar ya da kapatir. Kapaliyken gelen
// gorev (denetim gorevleri haric) baslatilmadan "guncelleniyor" ile biter;
// guncelleyici yeni ikiliye gecmeden hemen once kapatir.
func (i *Istemci) GorevKabulu(acik bool) { i.kabulKapali.Store(!acik) }

// SurenGorevSayisi, o an suren gorevlerin sayisidir; haric verilen turler
// (ornegin guncellemeyi baslatan guncelle gorevi) sayilmaz. Bagli degilken 0.
func (i *Istemci) SurenGorevSayisi(haric ...string) int {
	i.mu.Lock()
	o := i.etkin
	i.mu.Unlock()
	if o == nil {
		return 0
	}
	o.mu.Lock()
	defer o.mu.Unlock()
	n := 0
	for _, tur := range o.turler {
		say := true
		for _, h := range haric {
			if tur == h {
				say = false
			}
		}
		if say {
			n++
		}
	}
	return n
}

// gorevAl, merkezden gelen gorevi baslatir.
func (o *oturum) gorevAl(g *protokol.GorevMesaji) {
	yurut, var_ := o.ist.yurutucuSec(g.Tur, g.Arg)
	if !var_ {
		o.ist.gunluk.Printf("desteklenmeyen görev türü: %s (%s)", g.Tur, g.Gorev)
		o.bitir(g.Gorev, -1, protokol.HataDesteklenmiyor, nil)
		return
	}
	o.mu.Lock()
	if _, suruyor := o.gorevler[g.Gorev]; suruyor {
		o.mu.Unlock()
		return // ayni gorev iki kez gelmis; ilki suruyor
	}
	if !sinirsizTur(g.Tur) && o.ist.kabulKapali.Load() {
		o.mu.Unlock()
		o.ist.gunluk.Printf("görev başlatılmadı (ajan güncelleniyor): %s (%s)", g.Gorev, g.Tur)
		o.bitir(g.Gorev, -1, protokol.HataGuncelleniyor, nil)
		return
	}
	if !sinirsizTur(g.Tur) && o.sinirliSayiKilitli() >= protokol.EnCokEszamanliGorev {
		o.mu.Unlock()
		o.bitir(g.Gorev, -1, protokol.HataMesgul, nil)
		return
	}
	gctx, iptal := context.WithCancelCause(o.ctx)
	o.gorevler[g.Gorev] = iptal
	o.turler[g.Gorev] = g.Tur
	if sinirsizTur(g.Tur) {
		o.sinirsiz(g.Gorev, true)
	}
	o.bekleyen.Add(1)
	n := len(o.gorevler)
	o.mu.Unlock()
	o.ist.gorevSayisi(n)

	zaman := g.ZamanAsimiSn
	if zaman <= 0 {
		zaman = protokol.VarsayilanZamanAsimi(g.Tur)
	}
	o.ist.gunluk.Printf("görev başladı: %s (%s, zaman aşımı %d sn)", g.Gorev, g.Tur, zaman)

	go func() {
		defer o.bekleyen.Done()
		ctx, sureIptal := context.WithTimeoutCause(gctx, time.Duration(zaman)*time.Second, errZamanAsimi)
		defer sureIptal()

		kod, hata, sonuc := guvenliYurut(ctx, yurut, g.Arg, func(akis, veri string) {
			if veri == "" {
				return
			}
			_ = o.yaz(&protokol.Cikti{Gorev: g.Gorev, Akis: akis, Veri: veri})
		})
		if ctx.Err() != nil {
			// Gorev kesildi: neden zaman asimi mi, iptal mi? Yurutucu kesilmeye
			// ragmen sonuc verdiyse (claude: oturum kimligi) o korunur.
			kod = -1
			hata = kesilmeNedeni(ctx)
		}
		o.mu.Lock()
		delete(o.gorevler, g.Gorev)
		delete(o.turler, g.Gorev)
		o.sinirsiz(g.Gorev, false)
		n := len(o.gorevler)
		o.mu.Unlock()
		iptal(nil)

		if hata != "" {
			o.ist.gunluk.Printf("görev bitti: %s (kod %d, hata %s)", g.Gorev, kod, hata)
		} else {
			o.ist.gunluk.Printf("görev bitti: %s (kod %d)", g.Gorev, kod)
		}
		o.bitir(g.Gorev, kod, hata, sonuc)
		o.ist.gorevBitti(g.Tur, kod, hata, n)
	}()
}

// sinirsiz, gorevi sinir disi isaretler ya da isareti kaldirir (o.mu tutulur).
func (o *oturum) sinirsiz(gorev string, ekle bool) {
	if ekle {
		if o.sinirDisi == nil {
			o.sinirDisi = map[string]bool{}
		}
		o.sinirDisi[gorev] = true
		return
	}
	delete(o.sinirDisi, gorev)
}

// sinirliSayiKilitli, sinira sayilan suren gorev sayisidir (o.mu tutulur).
func (o *oturum) sinirliSayiKilitli() int {
	return len(o.gorevler) - len(o.sinirDisi)
}

// gorevSayisi, durum ozetindeki suren gorev sayisini gunceller.
func (i *Istemci) gorevSayisi(n int) {
	i.mu.Lock()
	i.durum.Gorevler = n
	i.mu.Unlock()
	i.durumDegisti()
}

// gorevBitti, son gorev ozetini gunceller.
func (i *Istemci) gorevBitti(tur string, kod int, hata string, n int) {
	i.mu.Lock()
	i.durum.Gorevler = n
	i.durum.SonGorev = &SonGorev{Tur: tur, Kod: kod, Hata: hata, Bitis: time.Now()}
	i.mu.Unlock()
	i.durumDegisti()
}

// guvenliYurut, yurutucudeki beklenmeyen panigi "ic_hata"ya cevirir; tek
// gorevin hatasi ajani dusurmesin.
func guvenliYurut(ctx context.Context, y yurutucu, arg json.RawMessage, cikti ciktiYaz) (kod int, hata string, sonuc any) {
	defer func() {
		if r := recover(); r != nil {
			cikti(protokol.AkisErr, fmt.Sprintf("ajan iç hatası: %v\n", r))
			kod, hata, sonuc = -1, protokol.HataIcHata, nil
		}
	}()
	return y(ctx, arg, cikti)
}

// gorevIptal, suren gorevi durdurur. Gorev bilinmiyorsa (bitmis olabilir)
// bir sey yapmaz.
func (o *oturum) gorevIptal(gorev string) {
	o.mu.Lock()
	iptal := o.gorevler[gorev]
	o.mu.Unlock()
	if iptal != nil {
		iptal(errIptalEdildi)
	}
}

// argCoz, gorev argumanini cozer; bos arguman bos nesne sayilir.
func argCoz(arg json.RawMessage, hedef any) error {
	if len(arg) == 0 {
		return nil
	}
	return json.Unmarshal(arg, hedef)
}

// kilitleYurut, kullanici oturumunu kilitler (yalniz oturum parcasinda).
func (i *Istemci) kilitleYurut(ctx context.Context, _ json.RawMessage, cikti ciktiYaz) (int, string, any) {
	kilitle := i.ayar.Kilitle
	if kilitle == nil {
		kilitle = oturumuKilitle
	}
	if err := kilitle(); err != nil {
		cikti(protokol.AkisErr, "oturum kilitlenemedi: "+err.Error()+"\n")
		return -1, protokol.HataBaslatilamadi, nil
	}
	cikti(protokol.AkisOut, "oturum kilitlendi\n")
	return 0, "", nil
}
