package merkez

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"math"
	"net/http"
	"strings"
	"sync"
	"sync/atomic"
	"time"

	"github.com/coder/websocket"

	"github.com/ubden/maestro/protokol"
)

// baglanti, bir ajanin acik WebSocket baglantisidir.
type baglanti struct {
	ajanID     string
	c          *websocket.Conn
	ctx        context.Context
	iptal      context.CancelFunc
	sonGorulme atomic.Int64 // UnixNano
	// sonGirdi (0.7.23), nabizla bildirilen son kullanici girdisinin ani
	// (UnixNano; 0 bilinmiyor). Yalniz bellekte; kayda yazilmaz.
	sonGirdi atomic.Int64
	kapatBir sync.Once

	mu            sync.Mutex
	veda          string // ajanin bildirdigi ayrilis nedeni (bos: veda yok)
	kopus         string // kopusun merkezce gorulen bicimi (protokol.Kopus*)
	merkezKapatti bool   // baglantiyi merkez kapatti (iptal, yerine gecme, kapanis)

	// Ajan basina bilgi yazimi sinirli (bilgiAl): son yazim ve sirada bekleyen.
	sonBilgi      time.Time
	bekleyenBilgi *protokol.Bilgi
}

// enCokSonGirdiSn, kabul edilen en buyuk son girdi yasidir (bir yil);
// fazlasi ya da negatif deger bozuk sayilir ve bilinmiyor yapilir.
const enCokSonGirdiSn = 366 * 24 * 3600

// sonGirdiAl, nabiz yukundeki son girdi yasini mutlak ana cevirip saklar.
// Yuk var ama alan yoksa (eski ajan, Linux, parca yok) bilinmiyor yapar.
func (b *baglanti) sonGirdiAl(y *protokol.NabizYuku, simdi time.Time) {
	if y == nil {
		return
	}
	if y.SonGirdiSn == nil || *y.SonGirdiSn < 0 || *y.SonGirdiSn > enCokSonGirdiSn {
		b.sonGirdi.Store(0)
		return
	}
	b.sonGirdi.Store(simdi.Add(-time.Duration(*y.SonGirdiSn) * time.Second).UnixNano())
}

// vedaAl, ajanin veda nedenini kaydeder.
func (b *baglanti) vedaAl(neden string) {
	b.mu.Lock()
	b.veda = neden
	b.mu.Unlock()
}

// kopusKaydet, okuma dongusunun bitis nedenini kaydeder.
func (b *baglanti) kopusKaydet(neden string) {
	b.mu.Lock()
	if b.kopus == "" {
		b.kopus = neden
	}
	b.mu.Unlock()
}

// bitis, baglantinin nasil bittigini dondurur.
func (b *baglanti) bitis() (veda, kopus string, merkezKapatti bool) {
	b.mu.Lock()
	defer b.mu.Unlock()
	return b.veda, b.kopus, b.merkezKapatti
}

// yaz, cerceveyi ajana yollar. coder/websocket es zamanli yazmaya izin verir.
func (b *baglanti) yaz(m protokol.Mesaj) error {
	veri, err := protokol.Kodla(m)
	if err != nil {
		return err
	}
	ctx, iptal := context.WithTimeout(b.ctx, yazmaZamanAsimi)
	defer iptal()
	return b.c.Write(ctx, websocket.MessageText, veri)
}

// kapat, baglantiyi verilen kodla kapatir (bloklamaz).
func (b *baglanti) kapat(kod int, neden string) {
	b.mu.Lock()
	b.merkezKapatti = true
	b.mu.Unlock()
	b.kapatBir.Do(func() {
		go func() {
			_ = b.c.Close(websocket.StatusCode(kod), neden)
			b.iptal()
		}()
	})
}

// bearerAl, "Authorization: Bearer <belirtec>" basligindan belirteci ceker.
func bearerAl(r *http.Request) string {
	baslik := r.Header.Get("Authorization")
	const onek = "bearer "
	if len(baslik) > len(onek) && strings.EqualFold(baslik[:len(onek)], onek) {
		return strings.TrimSpace(baslik[len(onek):])
	}
	return ""
}

// sahteOzet, bilinmeyen ajan kimliginde de ayni karsilastirma isini yapmak
// icin kullanilir (zamanlama farki kimlik varligini ele vermesin).
var sahteOzet = belirtecOzeti("maestro-sahte-belirtec")

// kimlikDogrula, ajan kimligi ve belirteci denetler. Belirtec dogruysa kaydi
// dondurur (iptal edilmis olsa bile; cagiran durumuna bakar).
func (m *Merkez) kimlikDogrula(r *http.Request) *AjanKaydi {
	id := strings.TrimSpace(r.Header.Get(protokol.BaslikAjan))
	ozet := belirtecOzeti(bearerAl(r))
	kayit := m.depo.bul(id)
	beklenen := sahteOzet
	if kayit != nil {
		beklenen = kayit.BelirtecOzet
	}
	if !sabitEsit(ozet, beklenen) || kayit == nil {
		return nil
	}
	return kayit
}

// nabizSn, ajana bildirilen nabiz araligidir (saniye, en az 1).
func (m *Merkez) nabizSn() int {
	sn := int(math.Ceil(m.nabiz.Seconds()))
	if sn < 1 {
		sn = 1
	}
	return sn
}

// wsIsle, ajanin kalici baglantisini yurutur.
func (m *Merkez) wsIsle(w http.ResponseWriter, r *http.Request) {
	kayit := m.kimlikDogrula(r)
	if kayit == nil {
		hataYaz(w, http.StatusUnauthorized, protokol.HataYetkisiz)
		return
	}
	if kayit.Durum != protokol.DurumEtkin {
		hataYaz(w, http.StatusForbidden, protokol.HataIptal)
		return
	}
	m.mu.Lock()
	if m.kapaniyor {
		m.mu.Unlock()
		hataYaz(w, http.StatusServiceUnavailable, "kapaniyor")
		return
	}
	m.wsGrup.Add(1)
	m.mu.Unlock()
	defer m.wsGrup.Done()
	c, err := websocket.Accept(w, r, nil)
	if err != nil {
		m.gunluk.Printf("WebSocket kurulamadı (%s): %v", kayit.ID, err)
		return
	}
	c.SetReadLimit(protokol.EnBuyukCerceve)

	ctx, iptal := context.WithCancel(context.Background())
	defer iptal()
	b := &baglanti{ajanID: kayit.ID, c: c, ctx: ctx, iptal: iptal}
	defer c.CloseNow()

	// Merkez kapanirsa baglanti da dussun.
	go func() {
		select {
		case <-m.kapandi:
			b.kapat(1001, "merkez kapaniyor")
		case <-ctx.Done():
		}
	}()

	// Ilk cerceve merhaba olmali.
	merhaba, err := m.merhabaBekle(b)
	if err != nil {
		m.gunluk.Printf("ajan merhaba demedi (%s): %v", kayit.ID, err)
		_ = c.Close(websocket.StatusPolicyViolation, "merhaba bekleniyordu")
		return
	}
	if merhaba.Protokol != protokol.ProtokolSurumu {
		m.gunluk.Printf("ajan desteklenmeyen protokol sürümü bildirdi (%s): %d", kayit.ID, merhaba.Protokol)
		_ = c.Close(websocket.StatusPolicyViolation, protokol.HataProtokolSurumu)
		return
	}

	metinleriTemizle(&merhaba.Bilgi, bilgiMetinEnCok)
	merhaba.Surum = metinTemizle(merhaba.Surum, surumEnCok)

	simdi := m.simdi().UTC()
	b.sonGorulme.Store(simdi.UnixNano())
	guncel, err := m.depo.guncelle(kayit.ID, func(a *AjanKaydi) error {
		if a.Durum != protokol.DurumEtkin {
			return errAjanYok // merhaba beklerken iptal edilmis
		}
		a.Bilgi = merhaba.Bilgi
		a.Surum = merhaba.Surum
		a.SonGorulme = simdi
		return nil
	})
	if err != nil {
		_ = c.Close(protokol.KapanisIptal, protokol.HataIptal)
		return
	}

	if m.sinamaBaglanirken != nil {
		m.sinamaBaglanirken()
	}
	// Ayni ajanin eski baglantisi varsa yerine gec.
	m.mu.Lock()
	eski := m.baglantilar[kayit.ID]
	m.baglantilar[kayit.ID] = b
	m.mu.Unlock()
	if eski != nil {
		m.gunluk.Printf("ajan yeniden bağlandı, eski bağlantı kapatılıyor: %s (%s)", guncel.ID, guncel.Ad)
		eski.kapat(protokol.KapanisYerineGecildi, "yerine_gecildi")
	}
	m.kopma.baglandi(kayit.ID)
	defer m.baglantiKoptu(b)
	// Iptal, yukaridaki durum denetimi ile haritaya ekleme arasina denk
	// geldiyse ajanIptalEt bu baglantiyi gormemistir; burada kapatilir.
	if k := m.depo.bul(kayit.ID); k == nil || k.Durum != protokol.DurumEtkin {
		b.kapat(protokol.KapanisIptal, protokol.HataIptal)
		<-ctx.Done()
		return
	}

	if err := b.yaz(&protokol.Hosgeldin{
		AjanID:      guncel.ID,
		Ad:          guncel.Ad,
		SunucuSurum: m.ayar.Surum,
		NabizSn:     m.nabizSn(),
	}); err != nil {
		return
	}
	// Izinler hosgeldin'in hemen ardindan (cevrimdisiyken degismis olabilir;
	// eski ajan cerceveyi yok sayar, zorlama merkezde ve panelde).
	if err := m.izinGonder(b, guncel.izinleri()); err != nil {
		return
	}
	m.gunluk.Printf("ajan bağlandı: %s (%s, %s/%s, sürüm %s)", guncel.ID, guncel.Ad, merhaba.Bilgi.OS, merhaba.Bilgi.Arch, merhaba.Surum)
	m.olaylar.yayinla(protokol.Olay{Olay: protokol.OlayBaglandi, Zaman: simdi, Ajan: guncel.ID, Ad: guncel.Ad})
	// Asama 4: surumu guncel bildirimdekinden farkliysa ipucu (eski ajan yok sayar).
	m.hosgeldinIpucu(b, merhaba.Surum, merhaba.Bilgi)

	// Ajan, merkezden bir sey almadan 3 aralik gecerse yeniden baglanir;
	// bu yuzden her aralikta WebSocket ping'i yollanir.
	go func() {
		t := time.NewTicker(m.nabiz)
		defer t.Stop()
		for {
			select {
			case <-ctx.Done():
				return
			case <-t.C:
				pctx, pi := context.WithTimeout(ctx, 2*m.nabiz+time.Second)
				err := c.Ping(pctx)
				pi()
				if err != nil {
					return
				}
			}
		}
	}()

	// Okuma dongusu: 3 aralik boyunca cerceve gelmezse baglanti duser.
	for {
		okuCtx, okuIptal := context.WithTimeout(ctx, 3*m.nabiz)
		tur, veri, err := c.Read(okuCtx)
		okuIptal()
		if err != nil {
			// okuIptal cagrildigi icin Err() her zaman doludur; yalniz sure
			// gercekten dolduysa DeadlineExceeded kalir.
			switch {
			case ctx.Err() == nil && errors.Is(okuCtx.Err(), context.DeadlineExceeded):
				m.gunluk.Printf("ajandan nabız gelmedi, bağlantı düşürülüyor: %s", b.ajanID)
				b.kopusKaydet(protokol.KopusNabizYok)
			case websocket.CloseStatus(err) != -1:
				b.kopusKaydet(protokol.KopusKapandi)
			default:
				b.kopusKaydet(protokol.KopusKoptu)
			}
			return
		}
		b.sonGorulme.Store(m.simdi().UnixNano())
		if tur != websocket.MessageText {
			continue
		}
		mesaj, err := protokol.Coz(veri)
		if err != nil {
			continue // bilinmeyen ya da bozuk cerceve yok sayilir
		}
		switch v := mesaj.(type) {
		case *protokol.Cikti:
			m.ciktiAl(b, v)
		case *protokol.Bitti:
			m.bittiAl(b, v)
		case *protokol.Nabiz:
			// son gorulme yukarida guncellendi; 0.7.23: son kullanici girdisi
			b.sonGirdiAl(v.Yuk, m.simdi())
		case *protokol.Veda:
			v.Neden = metinTemizle(v.Neden, nedenEnCok)
			b.vedaAl(v.Neden)
			m.gunluk.Printf("ajan veda etti: %s (%s)", b.ajanID, v.Neden)
			ad := ""
			if k := m.depo.bul(b.ajanID); k != nil {
				ad = k.Ad
			}
			m.olaylar.yayinla(protokol.Olay{Olay: protokol.OlayVeda, Zaman: m.simdi().UTC(), Ajan: b.ajanID, Ad: ad, Neden: v.Neden})
		case *protokol.BilgiMesaji:
			m.bilgiAl(b, v)
		case *protokol.MasaBiletIste:
			go m.masaBiletVer(b, v)
		case *protokol.MasaBiletIptal:
			m.masaBiletIptalAl(b, v)
		case *protokol.FirlatHedeflerIste: // Asama 13.8
			go m.firlatHedefleriVer(b, v)
		case *protokol.FirlatIste:
			go m.firlatIsle(b, v)
		}
	}
}

// merhabaBekle, ilk cerceveyi okur.
func (m *Merkez) merhabaBekle(b *baglanti) (*protokol.Merhaba, error) {
	ctx, iptal := context.WithTimeout(b.ctx, merhabaBekleme)
	defer iptal()
	for {
		tur, veri, err := b.c.Read(ctx)
		if err != nil {
			return nil, err
		}
		if tur != websocket.MessageText {
			continue
		}
		mesaj, err := protokol.Coz(veri)
		if err != nil {
			continue
		}
		if mh, ok := mesaj.(*protokol.Merhaba); ok {
			return mh, nil
		}
	}
}

// baglantiKoptu, baglanti kapaninca kaydi siler ve o baglantidaki gorevleri
// "baglanti_koptu" ile bitirir.
func (m *Merkez) baglantiKoptu(b *baglanti) {
	b.iptal()
	m.mu.Lock()
	gecerli := m.baglantilar[b.ajanID] == b
	if gecerli {
		delete(m.baglantilar, b.ajanID)
	}
	m.mu.Unlock()
	// Masa biletleri bu baglantiya bagliydi: hepsi duser, masa baglantilari kapanir.
	if m.masa != nil {
		if n := m.masa.depo.bagIptal(b); n > 0 {
			m.gunluk.Printf("masa biletleri iptal edildi: %s (ajan bağlantısı bitti)", b.ajanID)
		}
	}
	m.mu.Lock()
	var yarim []*gorev
	for _, g := range m.gorevler {
		if g.bag == b {
			yarim = append(yarim, g)
		}
	}
	m.mu.Unlock()

	for _, g := range yarim {
		m.gorevBitir(g, -1, protokol.HataBaglantiKoptu, nil)
	}
	if !gecerli {
		return // yerine yeni baglanti gecti; ajan hala cevrimici
	}
	son := time.Unix(0, b.sonGorulme.Load()).UTC()
	ad := ""
	if k, err := m.depo.guncelle(b.ajanID, func(a *AjanKaydi) error {
		a.SonGorulme = son
		return nil
	}); err == nil {
		ad = k.Ad
	}
	veda, kopus, merkezKapatti := b.bitis()
	m.mu.Lock()
	kapaniyor := m.kapaniyor
	m.mu.Unlock()
	switch {
	case veda != "":
		m.gunluk.Printf("ajan ayrıldı: %s (%s, veda: %s)", b.ajanID, ad, veda)
	case merkezKapatti || kapaniyor:
		m.gunluk.Printf("ajan koptu: %s (%s)", b.ajanID, ad)
	default:
		m.gunluk.Printf("ajan koptu: %s (%s, veda yok: %s)", b.ajanID, ad, kopus)
		m.kopma.koptu(b.ajanID, ad, kopus, son)
	}
	m.olaylar.yayinla(protokol.Olay{Olay: protokol.OlayKoptu, Zaman: m.simdi().UTC(), Ajan: b.ajanID, Ad: ad, Neden: veda})
}

// bilgiAl, baglanti surerken gelen guncel bilgiyi kayda isler. Kayit butun
// ajanlarin dosyasini yeniden yazdigi icin ajan basina saniyede en cok bir
// yazilir: araya dusen bilgi bekletilir ve sure dolunca sonuncusu yazilir.
func (m *Merkez) bilgiAl(b *baglanti, v *protokol.BilgiMesaji) {
	metinleriTemizle(&v.Bilgi, bilgiMetinEnCok)
	v.Bilgi.SonGirdi, v.Bilgi.SonGirdiSn = nil, nil // merkezin doldurdugu alanlar (0.7.23)
	b.mu.Lock()
	sayacKurulu := b.bekleyenBilgi != nil
	b.bekleyenBilgi = &v.Bilgi
	kalan := bilgiAraligi - time.Since(b.sonBilgi)
	b.mu.Unlock()
	switch {
	case sayacKurulu:
	case kalan > 0:
		time.AfterFunc(kalan, func() { m.bilgiYaz(b) })
	default:
		m.bilgiYaz(b)
	}
}

// errDegismedi, kayitta degisiklik olmadigini soyler; depo diske yazmaz.
var errDegismedi = errors.New("degismedi")

// bilgiYaz, bekleyen bilgiyi kayda isler; kayittakiyle ayniysa yazmaz.
func (m *Merkez) bilgiYaz(b *baglanti) {
	b.mu.Lock()
	yeni := b.bekleyenBilgi
	b.bekleyenBilgi = nil
	b.sonBilgi = time.Now()
	b.mu.Unlock()
	if yeni == nil || m.baglantiBul(b.ajanID) != b {
		return
	}
	yeniHam, _ := json.Marshal(yeni)
	k, err := m.depo.guncelle(b.ajanID, func(a *AjanKaydi) error {
		if a.Durum != protokol.DurumEtkin {
			return errAjanYok
		}
		if eskiHam, err := json.Marshal(a.Bilgi); err == nil && bytes.Equal(eskiHam, yeniHam) {
			return errDegismedi
		}
		a.Bilgi = *yeni
		return nil
	})
	if err != nil {
		return
	}
	m.olaylar.yayinla(protokol.Olay{Olay: protokol.OlayBilgiDegisti, Zaman: m.simdi().UTC(), Ajan: k.ID, Ad: k.Ad})
}

// baglantiBul, ajanin acik baglantisini dondurur; yoksa nil.
func (m *Merkez) baglantiBul(ajanID string) *baglanti {
	m.mu.Lock()
	defer m.mu.Unlock()
	return m.baglantilar[ajanID]
}
