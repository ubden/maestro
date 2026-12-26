package merkez

import (
	"context"
	"crypto/rand"
	"crypto/sha256"
	"crypto/subtle"
	"encoding/base64"
	"encoding/hex"
	"strings"
	"sync"
	"time"

	"github.com/coder/websocket"

	"github.com/ubden/maestro/masatunel"
	"github.com/ubden/maestro/protokol"
)

// Masa biletleri (Asama 7.3). Bilet "m1.<kimlik>.<gizli>" bicimindedir:
// kimlik 8 rastgele baytin onaltilik yazimi (gizli degil, arama anahtari),
// gizli 32 rastgele baytin base64url yazimidir (256 bit). Merkez yalniz
// gizlinin SHA-256 ozetini BELLEKTE tutar; diske yazmaz, gunluge yazmaz.
// Merkez yeniden baslarsa butun biletler duser.
//
// Bilet bir ajana, o ajanin o anki WebSocket baglantisina ve bir Windows
// oturumuna baglidir; yalniz o baglanti merkezin gozundeki gecerli baglanti
// oldugu surece gecerlidir (ajan kopunca, yerine yeni baglanti gecince ya da
// kimligi iptal edilince biter). Yenileme ayni "aile"de yeni bir bilet
// uretir; eski bilet en cok masaEskiPay kadar daha gecerli kalir (yoldaki
// istekler dusmesin). Masa WebSocket baglantilari aileye baglidir: ailenin
// son biletinin suresi yenilenmeden dolarsa ya da aile iptal edilirse
// kapanir.

const (
	masaBiletOneki     = "m1"
	masaVarsayilanOmur = protokol.MasaBiletOmruSn * time.Second
	masaEskiPay        = 30 * time.Second // yenilenen biletin kalan omru (en cok)
	masaBiletSiniri    = 30               // ajan basina dakikada bilet (yenileme dahil)
	masaEnCokBilet     = 32               // ajan basina canli bilet
	masaIstekSiniri    = 600              // ajan basina dakikada vekil istegi
	masaVarsayilanWS   = 4                // ajan basina es zamanli masa WebSocket'i
)

// masaAile, bir biletin ve yenilemelerinin ortak kaydidir.
type masaAile struct {
	ajanID string
	oturum uint32
	bag    *baglanti
	bitis  time.Time // ailenin en gec biten biletinin bitisi
	iptal  bool
	wsler  map[*masaWS]struct{}
}

// masaBilet, tek biletin kaydidir.
type masaBilet struct {
	ozet  [sha256.Size]byte
	aile  *masaAile
	bitis time.Time
}

// masaWS, acik bir masa WebSocket aktarimidir.
type masaWS struct {
	aile  *masaAile
	iptal context.CancelCauseFunc
}

// masaDeposu, biletleri ve masa baglantilarini tutar.
type masaDeposu struct {
	simdi    func() time.Time
	omur     time.Duration
	enCokWS  int
	sinir    *hizSiniri // bilet verme
	istekler *hizSiniri // vekil istekleri

	mu       sync.Mutex
	biletler map[string]*masaBilet // kimlik -> bilet
	aileler  map[*masaAile]struct{}
}

func yeniMasaDeposu(simdi func() time.Time, omur time.Duration, enCokWS int) *masaDeposu {
	if omur <= 0 {
		omur = masaVarsayilanOmur
	}
	if enCokWS <= 0 {
		enCokWS = masaVarsayilanWS
	}
	return &masaDeposu{
		simdi: simdi, omur: omur, enCokWS: enCokWS,
		sinir:    yeniHizSiniri(masaBiletSiniri, time.Minute, simdi),
		istekler: yeniHizSiniri(masaIstekSiniri, time.Minute, simdi),
		biletler: map[string]*masaBilet{},
		aileler:  map[*masaAile]struct{}{},
	}
}

// masaSahteOzet, bilinmeyen kimlikte de ayni karsilastirma yapilsin diye.
var masaSahteOzet = sha256.Sum256([]byte("maestro-sahte-masa-bileti"))

// masaBiletiUret, yeni bilet degerini, kimligini ve gizlinin ozetini uretir.
func masaBiletiUret() (deger, kimlik string, ozet [sha256.Size]byte, err error) {
	var k [8]byte
	var g [32]byte
	if _, err = rand.Read(k[:]); err != nil {
		return
	}
	if _, err = rand.Read(g[:]); err != nil {
		return
	}
	kimlik = hex.EncodeToString(k[:])
	gizli := base64.RawURLEncoding.EncodeToString(g[:])
	return masaBiletOneki + "." + kimlik + "." + gizli, kimlik, sha256.Sum256([]byte(gizli)), nil
}

// masaBiletiAyir, bilet degerini kimlik ve gizliye ayirir (bicim denetimiyle).
func masaBiletiAyir(deger string) (kimlik, gizli string, ok bool) {
	if len(deger) > 128 {
		return "", "", false
	}
	p := strings.Split(deger, ".")
	if len(p) != 3 || p[0] != masaBiletOneki || len(p[1]) != 16 || len(p[2]) != 43 {
		return "", "", false
	}
	if _, err := hex.DecodeString(p[1]); err != nil {
		return "", "", false
	}
	if _, err := base64.RawURLEncoding.DecodeString(p[2]); err != nil {
		return "", "", false
	}
	return p[1], p[2], true
}

// bulKilitli, gecerli (suresi dolmamis, ailesi iptal edilmemis) bileti
// dondurur; karsilastirma sabit zamanlidir. d.mu tutulur.
func (d *masaDeposu) bulKilitli(deger string, simdi time.Time) *masaBilet {
	kimlik, gizli, bicimli := masaBiletiAyir(deger)
	var b *masaBilet
	if bicimli {
		b = d.biletler[kimlik]
	}
	beklenen := masaSahteOzet
	if b != nil {
		beklenen = b.ozet
	}
	ozet := sha256.Sum256([]byte(gizli))
	if subtle.ConstantTimeCompare(ozet[:], beklenen[:]) != 1 || b == nil || !bicimli {
		return nil
	}
	if !simdi.Before(b.bitis) || b.aile.iptal {
		return nil
	}
	return b
}

// ver, ajana bilet verir ya da yenile'yi (ayni ajan, ayni oturum, ayni
// baglanti) yeniler. Hata bos degilse bilet yoktur.
func (d *masaDeposu) ver(ajanID string, oturum uint32, bag *baglanti, yenile string) (deger string, bitis time.Time, yeniAile bool, hata string) {
	if !d.sinir.izinVer(ajanID) {
		return "", time.Time{}, false, protokol.HataCokFazlaIstek
	}
	simdi := d.simdi()
	d.mu.Lock()
	defer d.mu.Unlock()
	d.budaKilitli(simdi)
	var aile *masaAile
	var eski *masaBilet
	if yenile != "" {
		eski = d.bulKilitli(yenile, simdi)
		if eski == nil || eski.aile.ajanID != ajanID || eski.aile.oturum != oturum || eski.aile.bag != bag {
			return "", time.Time{}, false, protokol.HataBiletGecersiz
		}
		aile = eski.aile
	}
	canli := 0
	for _, b := range d.biletler {
		if b.aile.ajanID == ajanID {
			canli++
		}
	}
	if canli >= masaEnCokBilet {
		return "", time.Time{}, false, protokol.HataCokFazlaIstek
	}
	deger, kimlik, ozet, err := masaBiletiUret()
	if err != nil {
		return "", time.Time{}, false, protokol.HataIcHata
	}
	if _, var_ := d.biletler[kimlik]; var_ {
		return "", time.Time{}, false, protokol.HataIcHata // 64 bit cakisma: pratikte olmaz
	}
	bitis = simdi.Add(d.omur)
	if aile == nil {
		aile = &masaAile{ajanID: ajanID, oturum: oturum, bag: bag, wsler: map[*masaWS]struct{}{}}
		d.aileler[aile] = struct{}{}
		yeniAile = true
	}
	aile.bitis = bitis
	if eski != nil {
		if pay := simdi.Add(masaEskiPay); eski.bitis.After(pay) {
			eski.bitis = pay
		}
	}
	d.biletler[kimlik] = &masaBilet{ozet: ozet, aile: aile, bitis: bitis}
	return deger, bitis, yeniAile, ""
}

// dogrula, bileti denetler; gecerliyse ailesini dondurur.
func (d *masaDeposu) dogrula(deger string) *masaAile {
	simdi := d.simdi()
	d.mu.Lock()
	defer d.mu.Unlock()
	if b := d.bulKilitli(deger, simdi); b != nil {
		return b.aile
	}
	return nil
}

// budaKilitli, suresi dolan biletleri ve bitmis aileleri siler; suresi
// dolan ailenin masa baglantilarini kapatir. d.mu tutulur.
func (d *masaDeposu) budaKilitli(simdi time.Time) {
	for k, b := range d.biletler {
		if !simdi.Before(b.bitis) || b.aile.iptal {
			delete(d.biletler, k)
		}
	}
	for a := range d.aileler {
		if !a.iptal && !simdi.Before(a.bitis) {
			a.iptal = true
			for ws := range a.wsler {
				ws.iptal(&masatunel.Kapanis{Kod: protokol.KapanisMasaBilet, Aciklama: "bilet_suresi_doldu"})
			}
		}
		if a.iptal && len(a.wsler) == 0 {
			delete(d.aileler, a)
		}
	}
}

// denetle, periyodik temizliktir (suresi dolan biletle acik WebSocket'leri kapatir).
func (d *masaDeposu) denetle() {
	simdi := d.simdi()
	d.mu.Lock()
	d.budaKilitli(simdi)
	d.mu.Unlock()
}

// iptalEt, kosulu tutan butun aileleri iptal eder; masa baglantilari
// neden'le kapanir. Iptal edilen aile sayisini dondurur.
func (d *masaDeposu) iptalEt(kosul func(*masaAile) bool, neden string) int {
	d.mu.Lock()
	defer d.mu.Unlock()
	n := 0
	for a := range d.aileler {
		if a.iptal || !kosul(a) {
			continue
		}
		a.iptal = true
		n++
		for ws := range a.wsler {
			ws.iptal(&masatunel.Kapanis{Kod: protokol.KapanisMasaBilet, Aciklama: neden})
		}
	}
	d.budaKilitli(d.simdi())
	return n
}

// bagIptal, bir ajan baglantisinin butun biletlerini iptal eder (ajan koptu).
func (d *masaDeposu) bagIptal(b *baglanti) int {
	return d.iptalEt(func(a *masaAile) bool { return a.bag == b }, "ajan_koptu")
}

// ajanIptal, bir ajanin butun biletlerini iptal eder (kimlik iptali).
func (d *masaDeposu) ajanIptal(ajanID string) int {
	return d.iptalEt(func(a *masaAile) bool { return a.ajanID == ajanID }, "kimlik_iptal")
}

// oturumIptal, bir ajanin bir oturumdaki biletlerini iptal eder.
func (d *masaDeposu) oturumIptal(ajanID string, oturum uint32) int {
	return d.iptalEt(func(a *masaAile) bool { return a.ajanID == ajanID && a.oturum == oturum }, "oturum_ayrildi")
}

// hepsiniKapat, butun masa baglantilarini kapatir (merkez kapaniyor).
func (d *masaDeposu) hepsiniKapat() {
	d.mu.Lock()
	defer d.mu.Unlock()
	for a := range d.aileler {
		for ws := range a.wsler {
			ws.iptal(&masatunel.Kapanis{Kod: websocket.StatusGoingAway, Aciklama: "merkez_kapaniyor"})
		}
	}
}

// wsKaydet, aileye yeni bir masa WebSocket'i ekler; ajanin es zamanli
// siniri asilmissa ya da aile artik gecerli degilse false doner.
func (d *masaDeposu) wsKaydet(aile *masaAile, iptal context.CancelCauseFunc) (*masaWS, bool) {
	d.mu.Lock()
	defer d.mu.Unlock()
	if aile.iptal || !d.simdi().Before(aile.bitis) {
		return nil, false
	}
	n := 0
	for a := range d.aileler {
		if a.ajanID == aile.ajanID {
			n += len(a.wsler)
		}
	}
	if n >= d.enCokWS {
		return nil, false
	}
	ws := &masaWS{aile: aile, iptal: iptal}
	aile.wsler[ws] = struct{}{}
	return ws, true
}

// wsSil, kapanan masa WebSocket'ini kayittan cikarir.
func (d *masaDeposu) wsSil(ws *masaWS) {
	d.mu.Lock()
	defer d.mu.Unlock()
	delete(ws.aile.wsler, ws)
	if ws.aile.iptal && len(ws.aile.wsler) == 0 {
		delete(d.aileler, ws.aile)
	}
}

// sayim, sinama ve tani icindir: canli bilet ve acik masa WebSocket'i sayisi.
func (d *masaDeposu) sayim(ajanID string) (bilet, ws int) {
	d.mu.Lock()
	defer d.mu.Unlock()
	simdi := d.simdi()
	for _, b := range d.biletler {
		if b.aile.ajanID == ajanID && simdi.Before(b.bitis) && !b.aile.iptal {
			bilet++
		}
	}
	for a := range d.aileler {
		if a.ajanID == ajanID {
			ws += len(a.wsler)
		}
	}
	return bilet, ws
}
