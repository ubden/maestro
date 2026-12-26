package merkez

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"net"
	"net/http"
	"os"
	"path/filepath"
	"sort"
	"strconv"
	"strings"
	"sync"
	"time"

	"github.com/ubden/maestro/aktarim"
	"github.com/ubden/maestro/protokol"
)

// Asama 10: agdaki cihazlar (televizyon). Merkez cihaz kaydini
// (cihazlar.json: ad, tur, seri, MAC, son adres, son ag) tutar ve islemi
// cihazla AYNI ALT AGDA cevrimici, "tv" yetenekli bir ajana yaptirir
// (uyandirmadaki kural: ortakAgSecenekleri). Cihaz son aginda bulunamazsa
// baska aglardaki tv ajanlari kendi aglarinda arar (cihaz tasindiysa o agdaki
// ajan devralir). Ajan seri no'yu denetler; merkez kaydi ajanin buldugu adres
// ve agla gunceller. tv gorevi YALNIZ bu uctan gider (/yerel/gorev reddeder):
// kimlik, ajan secimi, APK aktarimi ve kullanim kaydi burada.

// TvCihazlarDosyasi, cihaz kaydinin dosya adidir (veri klasorunde).
const TvCihazlarDosyasi = "cihazlar.json"

const (
	tvEnCokCihaz   = 64
	tvEnCokMac     = 6
	tvEnCokYetkili = 16
)

// tvYetkiSurumu, cihazlar.json'daki yetkili ajan listesinin bicim surumudur.
// 0 (alan yok): eski bicimli dosya; acilista her kaydin son ajani
// yetkili sayilir (son ajan yalniz basarili baglantida yazilir) ve dosya bir
// kez yeniden yazilir. Sonra bos liste "yetkili ajan yok" demektir.
const tvYetkiSurumu = 1

type tvDeposu struct {
	mu   sync.Mutex
	yol  string
	veri struct {
		Cihazlar    []*protokol.TvCihazi `json:"cihazlar"`
		YetkiSurumu int                  `json:"yetki_surumu,omitempty"`
	}
}

func tvDeposuAc(yol string) (*tvDeposu, error) {
	d := &tvDeposu{yol: yol}
	ham, err := os.ReadFile(yol)
	if errors.Is(err, os.ErrNotExist) {
		d.veri.YetkiSurumu = tvYetkiSurumu
		return d, nil
	}
	if err != nil {
		return nil, fmt.Errorf("cihaz kaydı okunamadı: %w", err)
	}
	if err := json.Unmarshal(ham, &d.veri); err != nil {
		return nil, fmt.Errorf("cihaz kaydı bozuk (%s): %w", yol, err)
	}
	if d.veri.YetkiSurumu < tvYetkiSurumu {
		for _, c := range d.veri.Cihazlar {
			if len(c.YetkiliAjanlar) == 0 && c.SonAjan != "" {
				c.YetkiliAjanlar = []protokol.TvYetkiliAjan{{Ajan: c.SonAjan, Ad: c.SonAjanAd, SonBasari: c.SonGorulme}}
			}
		}
		d.veri.YetkiSurumu = tvYetkiSurumu
		// En iyi caba: yazilamazsa gecis bir sonraki acilista yinelenir
		// (henuz yetki dusurulmediginden zararsiz).
		_ = d.kaydetKilitli()
	}
	return d, nil
}

func tvKopya(c *protokol.TvCihazi) *protokol.TvCihazi {
	k := *c
	k.Macler = append([]string(nil), c.Macler...)
	k.YetkiliAjanlar = append([]protokol.TvYetkiliAjan(nil), c.YetkiliAjanlar...)
	return &k
}

// tvYetkiliEkle, ajani cihazin yetkili listesine yazar. oneAl (merkezin
// kendi sectigi ajan): listenin basina koyar (en son basarili once). oneAl
// degilse (istekte --uzerinden ile acikca secilen ajan; one alinsaydi bir kez
// "--uzerinden Ana PC" denince sonraki varsayilan istekler hep Ana PC'ye
// giderdi) ajan listedeyse yeri degismez (yalniz adi ve son
// basarisi guncellenir), yoksa sona eklenir (liste doluysa sonuncunun
// yerine): acik secim varsayilan sirayi kalici olarak degistirmez.
func tvYetkiliEkle(c *protokol.TvCihazi, ajan *AjanKaydi, zaman time.Time, oneAl bool) {
	yeni := protokol.TvYetkiliAjan{Ajan: ajan.ID, Ad: ajan.Ad, SonBasari: zaman}
	if !oneAl {
		for i := range c.YetkiliAjanlar {
			if c.YetkiliAjanlar[i].Ajan == ajan.ID {
				c.YetkiliAjanlar[i] = yeni
				return
			}
		}
		if len(c.YetkiliAjanlar) < tvEnCokYetkili {
			c.YetkiliAjanlar = append(c.YetkiliAjanlar, yeni)
		} else {
			c.YetkiliAjanlar[len(c.YetkiliAjanlar)-1] = yeni
		}
		return
	}
	l := []protokol.TvYetkiliAjan{yeni}
	for _, y := range c.YetkiliAjanlar {
		if y.Ajan != ajan.ID && len(l) < tvEnCokYetkili {
			l = append(l, y)
		}
	}
	c.YetkiliAjanlar = l
}

// tvYetkiliMi, ajanin cihazda yetkili bilindigini soyler.
func tvYetkiliMi(c *protokol.TvCihazi, ajanID string) bool {
	for _, y := range c.YetkiliAjanlar {
		if y.Ajan == ajanID {
			return true
		}
	}
	return false
}

// tvYetkiDusur, televizyonun anahtarini tanimadigi (eslesme_yok,
// onay_reddedildi) ajani yetkili listesinden cikarir. Degisiklik olduysa
// true.
func (m *Merkez) tvYetkiDusur(seri string, ajan *AjanKaydi) bool {
	dustu := false
	_, err := m.tvler.guncelle(seri, nil, func(k *protokol.TvCihazi, _ func(string, string) bool) {
		var l []protokol.TvYetkiliAjan
		for _, y := range k.YetkiliAjanlar {
			if y.Ajan == ajan.ID {
				dustu = true
				continue
			}
			l = append(l, y)
		}
		k.YetkiliAjanlar = l
	})
	if err == nil && dustu {
		m.gunluk.Printf("tv yetkisi düştü: %s, %s (televizyon anahtarını tanımıyor)", seri, ajan.Ad)
	}
	return dustu
}

func (d *tvDeposu) tumu() []*protokol.TvCihazi {
	d.mu.Lock()
	defer d.mu.Unlock()
	l := make([]*protokol.TvCihazi, 0, len(d.veri.Cihazlar))
	for _, c := range d.veri.Cihazlar {
		l = append(l, tvKopya(c))
	}
	return l
}

// guncelle, seri no'su ayni kaydi (yoksa ve yeni verildiyse yenisini)
// degistirip diske yazar.
func (d *tvDeposu) guncelle(seri string, yeni func() (*protokol.TvCihazi, error), degistir func(c *protokol.TvCihazi, adKullanimda func(ad, haric string) bool)) (*protokol.TvCihazi, error) {
	d.mu.Lock()
	defer d.mu.Unlock()
	var c *protokol.TvCihazi
	for _, x := range d.veri.Cihazlar {
		if x.Seri == seri {
			c = x
		}
	}
	onceki := append([]*protokol.TvCihazi(nil), d.veri.Cihazlar...)
	var eski protokol.TvCihazi
	if c == nil {
		if yeni == nil {
			return nil, errTvYok
		}
		if len(d.veri.Cihazlar) >= tvEnCokCihaz {
			return nil, fmt.Errorf("en çok %d cihaz kaydedilir", tvEnCokCihaz)
		}
		var err error
		if c, err = yeni(); err != nil {
			return nil, err
		}
		d.veri.Cihazlar = append(d.veri.Cihazlar, c)
	} else {
		eski = *c
	}
	degistir(c, func(ad, haric string) bool {
		duz := AdDuzle(ad)
		for _, x := range d.veri.Cihazlar {
			if x.ID != haric && AdDuzle(x.Ad) == duz {
				return true
			}
		}
		return false
	})
	if err := d.kaydetKilitli(); err != nil {
		if eski.ID != "" {
			*c = eski
		}
		d.veri.Cihazlar = onceki
		return nil, err
	}
	return tvKopya(c), nil
}

func (d *tvDeposu) sil(id string) error {
	d.mu.Lock()
	defer d.mu.Unlock()
	onceki := d.veri.Cihazlar
	var l []*protokol.TvCihazi
	for _, c := range d.veri.Cihazlar {
		if c.ID != id {
			l = append(l, c)
		}
	}
	d.veri.Cihazlar = l
	if err := d.kaydetKilitli(); err != nil {
		d.veri.Cihazlar = onceki
		return err
	}
	return nil
}

func (d *tvDeposu) kaydetKilitli() error {
	if d.veri.Cihazlar == nil {
		d.veri.Cihazlar = []*protokol.TvCihazi{}
	}
	ham, err := json.MarshalIndent(&d.veri, "", "  ")
	if err != nil {
		return err
	}
	return atomikYaz(d.yol, append(ham, '\n'), 0o600)
}

var errTvYok = errors.New("tv cihazı yok")

// tvCoz, kimlik, seri no ya da adi kayitli cihaza cevirir (ajanCoz kurali:
// tam kimlik/seri, tam ad, adin icinde gecen parca). Bos ifade: tek cihaz
// kayitliysa o.
func (m *Merkez) tvCoz(ifade string) (*protokol.TvCihazi, *cozumHatasi) {
	tum := m.tvler.tumu()
	yok := &cozumHatasi{http.StatusNotFound, protokol.HataYaniti{Hata: protokol.HataTvYok}}
	belirsiz := func(l []*protokol.TvCihazi) *cozumHatasi {
		g := protokol.HataYaniti{Hata: protokol.HataBelirsiz}
		for _, c := range l {
			g.Adaylar = append(g.Adaylar, protokol.AjanAdi{ID: c.ID, Ad: c.Ad})
		}
		return &cozumHatasi{http.StatusConflict, g}
	}
	ifade = strings.TrimSpace(ifade)
	if ifade == "" {
		switch len(tum) {
		case 0:
			return nil, yok
		case 1:
			return tum[0], nil
		}
		return nil, belirsiz(tum)
	}
	for _, c := range tum {
		if c.ID == ifade || c.Seri == ifade {
			return c, nil
		}
	}
	duz := AdDuzle(ifade)
	if duz == "" {
		return nil, yok
	}
	var tam, parca []*protokol.TvCihazi
	for _, c := range tum {
		ad := AdDuzle(c.Ad)
		if ad == duz {
			tam = append(tam, c)
		} else if strings.Contains(ad, duz) {
			parca = append(parca, c)
		}
	}
	adaylar := tam
	if len(adaylar) == 0 {
		adaylar = parca
	}
	switch len(adaylar) {
	case 0:
		return nil, yok
	case 1:
		return adaylar[0], nil
	}
	return nil, belirsiz(adaylar)
}

// tvAjanlari, cevrimici, etkin ve "tv" yetenekli ajanlardir (ada gore sirali).
func (m *Merkez) tvAjanlari() []*AjanKaydi {
	var l []*AjanKaydi
	for _, a := range m.cevrimiciAjanlar("") {
		if yetenekVar(a.Bilgi.Yetenekler, protokol.YetenekTv) {
			l = append(l, a)
		}
	}
	sort.SliceStable(l, func(i, j int) bool { return AdDuzle(l[i].Ad) < AdDuzle(l[j].Ad) })
	return l
}

// tvAjanSirasi, cihazin islemini deneyecek ajanlardir: once cihazin son
// agini paylasanlar (ortakAgSecenekleri), sonra baska aglardaki tv ajanlari
// (cihaz tasinmis olabilir: kendi aglarinda arar).
func (m *Merkez) tvAjanSirasi(c *protokol.TvCihazi) (ayni, diger []*AjanKaydi) {
	return tvAjanSirala(c, m.tvAjanlari())
}

// tvAjanSirala, tvAjanSirasi'nin saf bicimidir (ajanlar: cevrimici tv ajanlari).
func tvAjanSirala(c *protokol.TvCihazi, ajanlar []*AjanKaydi) (ayni, diger []*AjanKaydi) {
	gorulen := map[string]bool{}
	if cc, ag, ok := cidrDuzle(c.SonAg); ok {
		for _, s := range ortakAgSecenekleri([]*hedefAgi{{cidr: cc, ag: ag}}, ajanlar) {
			if !gorulen[s.aday.ID] {
				gorulen[s.aday.ID] = true
				ayni = append(ayni, s.aday)
			}
		}
	}
	for _, a := range ajanlar {
		if !gorulen[a.ID] {
			diger = append(diger, a)
		}
	}
	return tvYetkiliOnce(c, ayni), tvYetkiliOnce(c, diger)
}

// tvYetkiliOnce, cihazda yetkisi bilinen ajanlari (en son basarili once) one
// alir; yetkisi bilinmeyenler verilen sirada (ortakAgSecenekleri) arkada
// kalir. Televizyona ulasan her ajan islemi yapabilir; anahtari onayli olan
// once denenir ki televizyonda gereksiz ret olmasin.
func tvYetkiliOnce(c *protokol.TvCihazi, l []*AjanKaydi) []*AjanKaydi {
	sira := map[string]int{}
	for i, y := range c.YetkiliAjanlar {
		if _, var_ := sira[y.Ajan]; !var_ {
			sira[y.Ajan] = i
		}
	}
	var yetkili, diger []*AjanKaydi
	for _, a := range l {
		if _, ok := sira[a.ID]; ok {
			yetkili = append(yetkili, a)
		} else {
			diger = append(diger, a)
		}
	}
	sort.SliceStable(yetkili, func(i, j int) bool { return sira[yetkili[i].ID] < sira[yetkili[j].ID] })
	return append(yetkili, diger...)
}

// tvKarar, bir ajanin tv gorevi basarisiz olunca merkezin ne yapacagidir.
type tvKarar int

const (
	tvDur         tvKarar = iota // televizyonun kendisi ya da islem: baska ajan denenmez
	tvSonraki                    // ajana ozgu: siradaki ajan denenir
	tvAyniAgiAtla                // ajan kendi aginda bulamadi: ayni agdaki digerleri atlanir, baska aglardakiler denenir
)

// tvSonrakiKarari, ajanin hata koduna gore karardir. Anahtar ajan basinadir
// (eslesme_yok baska ajani denetir); ajanin kopmasi, mesgul olmasi ya da
// guncellenmesi de oyle. Televizyonun kapali (cihaz_ulasilamiyor), ADB'sinin
// kapali (adb_kapali) ya da TLS istemesi her ajanda aynidir: denenmez (kapali
// televizyonda hizli yanit). cihaz_bulunamadi (tam kesif yapildi) ayni agi
// paylasan obur ajanlarda da ayni taramadir; yalniz baska aglardakiler
// (cihaz tasinmis olabilir) denenir.
func tvSonrakiKarari(hata string) tvKarar {
	switch hata {
	case protokol.HataCihazBulunamadi:
		return tvAyniAgiAtla
	case protokol.HataEslesmeYok, protokol.HataOnayReddedildi, protokol.HataCevrimdisi, protokol.HataBaglantiKoptu,
		protokol.HataMesgul, protokol.HataGuncelleniyor, protokol.HataDesteklenmiyor, protokol.HataIcHata, protokol.HataYetenekYok:
		return tvSonraki
	}
	return tvDur
}

// tvHataMetni, ajan degistirirken yazilan kisa nedendir.
func tvHataMetni(hata string) string {
	switch hata {
	case protokol.HataCihazBulunamadi:
		return "cihazı ağında bulamadı"
	case protokol.HataEslesmeYok:
		return "televizyon bu ajanın anahtarını tanımıyor"
	case protokol.HataOnayReddedildi:
		return "televizyon bu ajana izin vermedi"
	case protokol.HataCevrimdisi:
		return "çevrimdışı"
	case protokol.HataBaglantiKoptu:
		return "bağlantısı koptu"
	case protokol.HataMesgul:
		return "meşgul"
	case protokol.HataGuncelleniyor:
		return "güncelleniyor"
	}
	return hata
}

// tvYetkiliMetni, cihazin yetkili ajanlarini "Ana PC (çevrimdışı), SENSEI"
// biciminde yazar (guncel adlarla).
func (m *Merkez) tvYetkiliMetni(c *protokol.TvCihazi) string {
	var l []string
	for _, y := range c.YetkiliAjanlar {
		ad, durum := y.Ad, " (çevrimdışı)"
		if k := m.depo.bul(y.Ajan); k != nil {
			if k.Durum != protokol.DurumEtkin {
				continue // kimligi iptal edilmis
			}
			ad = k.Ad
			if m.baglantiBul(k.ID) != nil {
				durum = ""
			}
		}
		if ad == "" {
			ad = y.Ajan
		}
		l = append(l, ad+durum)
	}
	return strings.Join(l, ", ")
}

// tvUzerinden, verilen ajani cozer: cevrimici ve tv yetenekli olmali.
func (m *Merkez) tvUzerinden(w http.ResponseWriter, ifade string) *AjanKaydi {
	a := m.cevrimiciAjan(w, ifade)
	if a == nil {
		return nil
	}
	if !yetenekVar(a.Bilgi.Yetenekler, protokol.YetenekTv) {
		hataYaz(w, http.StatusConflict, protokol.HataYetenekYok)
		return nil
	}
	return a
}

// tvGorev, tek ajanda tv gorevini yurutur.
func (m *Merkez) tvGorev(ctx context.Context, ajan *AjanKaydi, arg protokol.TvArg, zaman int, kaynak string, ilet func(akis, veri string)) (*protokol.Bitti, *protokol.TvSonuc, error) {
	ham, err := json.Marshal(arg)
	if err != nil {
		return nil, nil, err
	}
	bt, err := m.gorevYurutIstek(ctx, ajan, &protokol.GorevIstegi{Tur: protokol.TurTv, Arg: ham, ZamanAsimiSn: zaman, Kaynak: kaynak}, ilet)
	if err != nil {
		return nil, nil, err
	}
	return bt, tvSonucuCoz(arg.Islem, bt.Sonuc), nil
}

// tvSonucuCoz, ajanin tv sonucunu cozer ve metinlerini temizler: cihazin adi,
// modeli ve seri no'su televizyondan gelir; kayda, gunluge ve komut ciktisina
// girer. Uzunluk sinirlanmaz (satir ici ekran goruntusu buyuk bir metindir).
func tvSonucuCoz(islem string, ham json.RawMessage) *protokol.TvSonuc {
	s := &protokol.TvSonuc{Islem: islem}
	if len(ham) > 0 && string(ham) != "null" {
		_ = json.Unmarshal(ham, s)
		metinleriTemizle(s, 0)
	}
	return s
}

func tvBasarisiz(bt *protokol.Bitti) bool { return bt.Kod != 0 || bt.Hata != "" }

// tvOtoOnayVarsayilan, otomatik yetkilendirmede izin penceresinin istek
// icinde beklendigi varsayilan suredir (Ayar.TvOtoOnayBekle).
const tvOtoOnayVarsayilan = 20 * time.Second

// tvIzinIletisi, televizyonun izin penceresinde yapilacak olandir.
const tvIzinIletisi = "televizyonda çıkan pencerede 'her zaman izin ver' deyin: 'USB hata ayıklamaya izin verilsin mi?' → 'Bu bilgisayardan her zaman izin ver' + TAMAM"

// tvOtoYetki: televizyonda yetkisi bilinen ajan islemi yapamayinca
// televizyona ulasan (eslesme_yok) ajan cihazin son adresinde eslestirilir:
// televizyon ekraninda ADB izin penceresi acilir (televizyon kendisi sorar;
// onay karti ya da ayri komut yoktur). Pencere istek icinde en cok
// Ayar.TvOtoOnayBekle beklenir; kabul edilirse ajan yetkili listesine girer ve
// true doner (cagiran islemi yineler). Sure dolarsa onay_bekleniyor doner;
// pencere arka planda protokol.TvVarsayilanOnay boyunca acik kalir ve o surede
// kabul edilirse ajan yine yetkili listesine girer (sonraki istek dogrudan
// calisir). Ayni televizyonda ayni anda ikinci pencere acilmaz. Baglanan
// cihazin seri no'su kayittakiyle tutmazsa kayit degismez. secili: ajan
// istekte acikca secildi (yetkili listesinde one gecmez; tvYetkiliEkle).
func (m *Merkez) tvOtoYetki(ctx context.Context, c *protokol.TvCihazi, ajan *AjanKaydi, kaynak string, istekSn int, secili bool, a *akisYanit) (bool, string) {
	if strings.TrimSpace(c.SonAdres) == "" {
		return false, ""
	}
	if kim, suruyor := m.tvEslesmeSuren.LoadOrStore(c.Seri, ajan.Ad); suruyor {
		a.bilgi(fmt.Sprintf("[tv] %s: izin penceresi zaten açık (%v için); %s, sonra yeniden deneyin.", c.Ad, kim, tvIzinIletisi))
		return false, protokol.HataOnayBekleniyor
	}
	p := c.Port
	if p <= 0 {
		p = protokol.TvVarsayilanPort
	}
	adres := net.JoinHostPort(c.SonAdres, strconv.Itoa(p))
	bekle := m.ayar.TvOtoOnayBekle
	if bekle <= 0 {
		bekle = tvOtoOnayVarsayilan
	}
	if istekSn > 0 {
		bekle = min(bekle, max(5*time.Second, time.Duration(istekSn)*time.Second/2))
	}
	a.bilgi(fmt.Sprintf("[tv] %s: yetkisi bilinen ajan televizyona ulaşamadı; %s televizyona yetkilendiriliyor (%s), televizyon ekranında izin penceresi açılır", c.Ad, ajan.Ad, adres))
	var mu sync.Mutex
	acik := true // ajanin iletileri yalniz istek beklerken akisa yazilir
	ilet := func(akis, veri string) {
		mu.Lock()
		defer mu.Unlock()
		if acik {
			a.cikti(akis, veri)
		}
	}
	sonuc := make(chan string, 1)
	onay := protokol.TvVarsayilanOnay
	bctx, iptal := context.WithTimeout(context.Background(), time.Duration(onay+30)*time.Second)
	go func() {
		defer iptal()
		defer m.tvEslesmeSuren.Delete(c.Seri)
		go func() {
			select {
			case <-m.kapandi:
				iptal()
			case <-bctx.Done():
			}
		}()
		bt, s, err := m.tvGorev(bctx, ajan, protokol.TvArg{Islem: protokol.TvBaglan, Adres: adres, OnayBekleSn: onay}, onay+30, kaynak, ilet)
		h := ""
		switch {
		case err != nil:
			h = gorevHatasi(err).kod
		case tvBasarisiz(bt):
			h = hataKoduVeya(bt.Hata, protokol.HataIcHata)
		case s.Cihaz == nil || s.Cihaz.Seri != c.Seri:
			h = protokol.HataCihazBulunamadi
			m.gunluk.Printf("tv otomatik yetkilendirme: %s adresinde %s değil başka bir cihaz var; kayıt değişmedi (%s)", adres, c.Ad, ajan.Ad)
		default:
			if k, err := m.tvKaydet(s.Cihaz, ajan, "", false, secili); err != nil {
				h = protokol.HataIcHata
			} else {
				m.gunluk.Printf("tv ajanı yetkilendirildi (televizyonda onaylandı): %s (%s) ← %s", k.ID, k.Ad, ajan.Ad)
			}
		}
		if h != "" && h != protokol.HataCihazBulunamadi {
			m.gunluk.Printf("tv otomatik yetkilendirme olmadı: %s, %s: %s", c.Ad, ajan.Ad, h)
		}
		sonuc <- h
	}()
	sayac := time.NewTimer(bekle)
	defer sayac.Stop()
	h, geldi := "", false
	select {
	case h = <-sonuc:
		geldi = true
	case <-sayac.C:
	case <-ctx.Done():
	}
	mu.Lock()
	acik = false
	mu.Unlock()
	switch {
	case geldi && h == "":
		return true, ""
	case !geldi && ctx.Err() != nil:
		return false, protokol.HataIptal
	case !geldi || h == protokol.HataOnayBekleniyor:
		a.bilgi(fmt.Sprintf("[tv] %s: %s (%s için; pencere yaklaşık %d sn açık kalır). Kabul edilince %s yetkili ajanlara eklenir; sonra yeniden deneyin.", c.Ad, tvIzinIletisi, ajan.Ad, onay, ajan.Ad))
		return false, protokol.HataOnayBekleniyor
	}
	return false, h
}

// tvKaydet, ajanin baglandigi cihazi kayda gecirir (ekle: yoksa yeni kayit).
// secili: kimlikli islemde ajan istekte --uzerinden ile acikca secildi;
// yetkili listesinde one gecmez ve kayit bos degilse son ajan degismez;
// varsayilan secim (merkezin sectigi) yerinde kalir. ekle (tv ekle <cihaz>
// --uzerinden A) secili sayilmaz: ajani one alir. Adres, ag, MAC'ler ve son
// gorulme her durumda guncellenir.
func (m *Merkez) tvKaydet(c *protokol.TvCihazBilgisi, ajan *AjanKaydi, ad string, ekle, secili bool) (*protokol.TvCihazi, error) {
	if c == nil || strings.TrimSpace(c.Seri) == "" {
		return nil, errors.New("cihaz kimliği yok")
	}
	var yeni func() (*protokol.TvCihazi, error)
	if ekle {
		yeni = func() (*protokol.TvCihazi, error) {
			id, err := rastgeleKimlik("tv_")
			if err != nil {
				return nil, err
			}
			return &protokol.TvCihazi{ID: id, Eklenme: m.simdi().UTC()}, nil
		}
	}
	return m.tvler.guncelle(c.Seri, yeni, func(k *protokol.TvCihazi, adKullanimda func(string, string) bool) {
		if a := adTemizle(ad); a != "" {
			k.Ad = a
		}
		if k.Ad == "" {
			k.Ad = adTemizle(c.Ad)
		}
		if k.Ad == "" {
			k.Ad = adTemizle(c.Model)
		}
		if k.Ad == "" {
			k.Ad = "Televizyon"
		}
		temel := k.Ad
		for n := 2; adKullanimda(k.Ad, k.ID); n++ {
			k.Ad = fmt.Sprintf("%s %d", temel, n)
		}
		k.Seri = c.Seri
		k.Tur = protokol.TvTurAndroidTV
		if c.FireOS != "" || strings.HasPrefix(c.Model, "AFT") {
			k.Tur = protokol.TvTurFireTV
		}
		for _, mac := range c.Macler {
			if !icinde(k.Macler, mac) && len(k.Macler) < tvEnCokMac {
				k.Macler = append(k.Macler, mac)
			}
		}
		if c.Model != "" {
			k.Model = c.Model
		}
		if c.Uretici != "" {
			k.Uretici = c.Uretici
		}
		switch {
		case c.FireOS != "":
			k.Surum = c.FireOS
		case c.Android != "":
			k.Surum = "Android " + c.Android
		}
		k.SonAdres, k.Port = c.Adres, c.Port
		if cc, _, ok := cidrDuzle(c.Ag); ok {
			k.SonAg = cc
		}
		k.SonGorulme = m.simdi().UTC()
		if !secili || k.SonAjan == "" {
			k.SonAjan, k.SonAjanAd = ajan.ID, ajan.Ad
		}
		// Ajan cihaza imzayla baglandi: anahtari televizyonda onayli.
		tvYetkiliEkle(k, ajan, k.SonGorulme, !secili)
	})
}

func (m *Merkez) tvIsle(w http.ResponseWriter, r *http.Request) {
	var istek protokol.TvIstegi
	if err := govdeOku(w, r, yerelGovdeSiniri, &istek); err != nil {
		hataYaz(w, http.StatusBadRequest, protokol.HataGecersizIstek)
		return
	}
	istek.Islem = strings.TrimSpace(istek.Islem)
	istek.Kaynak = kaynakTemizle(istek.Kaynak)
	switch {
	case istek.Islem == protokol.TvBul:
		m.tvBulIsle(w, r, &istek)
	case istek.Islem == protokol.TvEkle:
		m.tvEkleIsle(w, r, &istek)
	case protokol.TvKimlikGerekir(istek.Islem):
		m.tvCihazIsle(w, r, &istek)
	default:
		hataYaz(w, http.StatusBadRequest, protokol.HataGecersizIstek)
	}
}

// tvBulIsle: ajan(lar)in kendi aglarinda kesif. Uzerinden yoksa butun
// cevrimici tv ajanlarinda (paralel).
func (m *Merkez) tvBulIsle(w http.ResponseWriter, r *http.Request, istek *protokol.TvIstegi) {
	var ajanlar []*AjanKaydi
	if strings.TrimSpace(istek.Uzerinden) != "" {
		a := m.tvUzerinden(w, istek.Uzerinden)
		if a == nil {
			return
		}
		ajanlar = []*AjanKaydi{a}
	} else if ajanlar = m.tvAjanlari(); len(ajanlar) == 0 {
		hataYaz(w, http.StatusConflict, protokol.HataYetenekYok)
		return
	}
	a := akisBaslat(w)
	zaman := istek.ZamanAsimiSn
	if zaman <= 0 {
		zaman = 45
	}
	type sonucu struct {
		bt  *protokol.Bitti
		s   *protokol.TvSonuc
		err error
	}
	sonuclar := make([]sonucu, len(ajanlar))
	var wg sync.WaitGroup
	for i, ajan := range ajanlar {
		wg.Add(1)
		go func() {
			defer wg.Done()
			ilet := a.cikti
			if len(ajanlar) > 1 {
				ilet = func(akis, veri string) { a.cikti(akis, onekle("["+ajan.Ad+"] ", veri)) }
			}
			bt, s, err := m.tvGorev(r.Context(), ajan, protokol.TvArg{Islem: protokol.TvBul, SureMs: istek.Arg.SureMs}, zaman, istek.Kaynak, ilet)
			sonuclar[i] = sonucu{bt, s, err}
		}()
	}
	wg.Wait()
	kayitli := m.tvler.tumu()
	isaretle := func(l []protokol.TvBulunan) {
		for i := range l {
			for _, c := range kayitli {
				if (l[i].Seri != "" && l[i].Seri == c.Seri) || (l[i].Seri == "" && l[i].Adres == c.SonAdres && l[i].Ag == c.SonAg) {
					l[i].Kayitli = c.Ad
				}
			}
		}
	}
	var son *protokol.TvSonuc
	ilkHata := ""
	for i, x := range sonuclar {
		ajan := ajanlar[i]
		if x.err != nil || tvBasarisiz(x.bt) {
			h := ""
			if x.err != nil {
				h = gorevHatasi(x.err).kod
			} else {
				h = hataKoduVeya(x.bt.Hata, protokol.HataIcHata)
			}
			if ilkHata == "" {
				ilkHata = h
			}
			if son == nil {
				son = &protokol.TvSonuc{Islem: protokol.TvBul, Bulunanlar: []protokol.TvBulunan{}}
			}
			son.Hatalar = append(son.Hatalar, protokol.TvAjanHatasi{Ajan: ajan.ID, AjanAd: ajan.Ad, Hata: h})
			continue
		}
		isaretle(x.s.Bulunanlar)
		if son == nil || son.Uzerinden == "" {
			hatalar := []protokol.TvAjanHatasi(nil)
			if son != nil {
				hatalar = son.Hatalar
			}
			son = x.s
			son.Hatalar = hatalar
			if son.Bulunanlar == nil {
				son.Bulunanlar = []protokol.TvBulunan{}
			}
			son.Uzerinden, son.UzerindenAd = ajan.ID, ajan.Ad
			continue
		}
		son.Diger = append(son.Diger, protokol.TvAjanBulgusu{Ajan: ajan.ID, AjanAd: ajan.Ad, Aglar: x.s.Aglar, Bulunanlar: x.s.Bulunanlar})
	}
	if son.Uzerinden == "" {
		a.bitti(-1, ilkHata, son)
		return
	}
	n := len(son.Bulunanlar)
	for _, d := range son.Diger {
		n += len(d.Bulunanlar)
	}
	m.gunluk.Printf("tv keşfi: %d ajan, %d cihaz", len(ajanlar), n)
	a.bitti(0, "", son)
}

func onekle(on, veri string) string {
	var b strings.Builder
	for _, s := range strings.SplitAfter(veri, "\n") {
		if s != "" {
			b.WriteString(on + s)
		}
	}
	return b.String()
}

// tvAdresCoz, "ip" ya da "ip:port" bicimini cozer.
func tvAdresCoz(s string) (net.IP, int, bool) {
	s = strings.TrimSpace(s)
	host, port := s, protokol.TvVarsayilanPort
	if h, p, err := net.SplitHostPort(s); err == nil {
		n, err := strconv.Atoi(p)
		if err != nil || n < 1 || n > 65535 {
			return nil, 0, false
		}
		host, port = h, n
	}
	ip := net.ParseIP(host).To4()
	return ip, port, ip != nil
}

// tvEkleIsle: adresteki cihaza (adresin aginda) eslesmeyle baglanir; ilk
// seferde televizyonda onay gerekir. Basarili olursa kayda gecer ve ajan o
// cihazda yetkili sayilir. Adres yerine kayitli cihaz verilirse
// cihazin son adresi kullanilir: bir ajani (Uzerinden) televizyona elle
// yetkilendirme yolu (0.7.18'den beri cogunlukla gerekmez: tvOtoYetki);
// baglanan cihazin seri no'su kayittakiyle tutmalidir.
func (m *Merkez) tvEkleIsle(w http.ResponseWriter, r *http.Request, istek *protokol.TvIstegi) {
	var kayitli *protokol.TvCihazi
	adresIfadesi := istek.Adres
	if strings.TrimSpace(istek.Adres) == "" && strings.TrimSpace(istek.Cihaz) != "" {
		c, ch := m.tvCoz(istek.Cihaz)
		if ch != nil {
			jsonYaz(w, ch.durum, ch.govde)
			return
		}
		if strings.TrimSpace(c.SonAdres) == "" {
			hataYaz(w, http.StatusConflict, protokol.HataCihazBulunamadi)
			return
		}
		kayitli = c
		p := c.Port
		if p <= 0 {
			p = protokol.TvVarsayilanPort
		}
		adresIfadesi = net.JoinHostPort(c.SonAdres, strconv.Itoa(p))
	}
	ip, port, ok := tvAdresCoz(adresIfadesi)
	if !ok {
		hataYaz(w, http.StatusBadRequest, protokol.HataGecersizIstek)
		return
	}
	var ajan *AjanKaydi
	if strings.TrimSpace(istek.Uzerinden) != "" {
		if ajan = m.tvUzerinden(w, istek.Uzerinden); ajan == nil {
			return
		}
	} else {
		type aday struct {
			a       *AjanKaydi
			kablolu bool
		}
		var adaylar []aday
		for _, a := range m.tvAjanlari() {
			for _, k := range a.Bilgi.Ag {
				if _, ag, ok := cidrDuzle(k.CIDR); ok && ag.Contains(ip) {
					adaylar = append(adaylar, aday{a, kabloluMu(k)})
					break
				}
			}
		}
		sort.SliceStable(adaylar, func(i, j int) bool { return adaylar[i].kablolu && !adaylar[j].kablolu })
		if len(adaylar) == 0 {
			hataYaz(w, http.StatusConflict, protokol.HataOrtakAgYok)
			return
		}
		ajan = adaylar[0].a
	}
	a := akisBaslat(w)
	onay := istek.Arg.OnayBekleSn
	if onay <= 0 {
		onay = protokol.TvVarsayilanOnay
	}
	onay = min(onay, protokol.TvEnCokOnayBekle)
	zaman := istek.ZamanAsimiSn
	if zaman <= 0 {
		zaman = onay + 30
	}
	if kayitli != nil {
		a.bilgi(fmt.Sprintf("[tv] %s (%s) için %s yetkilendiriliyor: ajan televizyonda yetkili değilse ekranda izin penceresi açılır", kayitli.Ad, net.JoinHostPort(ip.String(), strconv.Itoa(port)), ajan.Ad))
	} else {
		a.bilgi(fmt.Sprintf("[tv] %s, %s üzerinden bağlanılıyor (ilk seferde televizyonda izin istenir)", net.JoinHostPort(ip.String(), strconv.Itoa(port)), ajan.Ad))
	}
	arg := protokol.TvArg{Islem: protokol.TvBaglan, Adres: net.JoinHostPort(ip.String(), strconv.Itoa(port)), OnayBekleSn: onay}
	bt, s, err := m.tvGorev(r.Context(), ajan, arg, zaman, istek.Kaynak, a.cikti)
	if err != nil {
		a.bitti(-1, gorevHatasi(err).kod, nil)
		return
	}
	s.Uzerinden, s.UzerindenAd = ajan.ID, ajan.Ad
	if tvBasarisiz(bt) {
		if kayitli != nil && (bt.Hata == protokol.HataOnayReddedildi || bt.Hata == protokol.HataEslesmeYok) {
			m.tvYetkiDusur(kayitli.Seri, ajan)
		}
		a.bitti(-1, hataKoduVeya(bt.Hata, protokol.HataIcHata), s)
		return
	}
	if kayitli != nil && (s.Cihaz == nil || s.Cihaz.Seri != kayitli.Seri) {
		seri := ""
		if s.Cihaz != nil {
			seri = s.Cihaz.Seri
		}
		a.bilgi(fmt.Sprintf("[tv] %s adresinde %s değil başka bir cihaz var (seri %s); kayıt değişmedi. Televizyonun yeni adresini bulun: maestro-ajan tv bul, sonra tv ekle <adres> --uzerinden %q", net.JoinHostPort(ip.String(), strconv.Itoa(port)), kayitli.Ad, seri, ajan.Ad))
		a.bitti(-1, protokol.HataCihazBulunamadi, s)
		return
	}
	// ekle bir yonetim islemidir: --uzerinden verilse de ajan one gecer ve son
	// ajan olur ("tv ekle <cihaz> --uzerinden A", varsayilan ajani elle
	// secmenin yoludur; islemlerdeki --uzerinden varsayilani degistirmez).
	k, err := m.tvKaydet(s.Cihaz, ajan, istek.Ad, kayitli == nil, false)
	if err != nil {
		a.bilgi("[tv] cihaz kaydedilemedi: " + err.Error())
		a.bitti(-1, protokol.HataIcHata, s)
		return
	}
	s.Kayit = k
	if kayitli != nil {
		m.gunluk.Printf("tv ajanı yetkilendirildi: %s (%s) ← %s", k.ID, k.Ad, ajan.Ad)
	} else {
		m.gunluk.Printf("tv cihazı kaydedildi: %s (%s, seri %s) %s:%d, %s üzerinden", k.ID, k.Ad, k.Seri, k.SonAdres, k.Port, ajan.Ad)
	}
	a.bitti(0, "", s)
}

func tvVarsayilanSure(islem string) int {
	switch islem {
	case protokol.TvKur:
		return 900
	case protokol.TvEkran:
		return ekranZamanAsimi
	case protokol.TvUyandir:
		return 120
	}
	return 90
}

// tvCihazIsle: kayitli cihaza kimlikli islem.
func (m *Merkez) tvCihazIsle(w http.ResponseWriter, r *http.Request, istek *protokol.TvIstegi) {
	c, ch := m.tvCoz(istek.Cihaz)
	if ch != nil {
		jsonYaz(w, ch.durum, ch.govde)
		return
	}
	if istek.Islem == protokol.TvEkran && istek.Yol != "" && !filepath.IsAbs(istek.Yol) {
		hataYaz(w, http.StatusBadRequest, protokol.HataGecersizIstek)
		return
	}
	var apkBoyut int64
	// parcali: kur'u yalniz YetenekTvParcali bildiren ajan yapar (parcali
	// paket, imza ya da dil secimi; eski ajan bunlari sessizce yok sayardi).
	parcali := false
	imza, diller := "", []string(nil)
	if istek.Islem == protokol.TvKur {
		y := strings.TrimSpace(istek.YerelYol)
		if y == "" || !filepath.IsAbs(y) || !protokol.TvKurUzantisiGecerli(y) {
			hataYaz(w, http.StatusBadRequest, protokol.HataGecersizIstek)
			return
		}
		var ok bool
		if istek.Arg.Imza != "" {
			if imza, ok = protokol.TvImzaDuzle(istek.Arg.Imza); !ok {
				hataYaz(w, http.StatusBadRequest, protokol.HataGecersizIstek)
				return
			}
		}
		if diller, ok = protokol.TvDilleriDuzle(istek.Arg.Diller); !ok {
			hataYaz(w, http.StatusBadRequest, protokol.HataGecersizIstek)
			return
		}
		parcali = protokol.TvParcaliUzanti(y) || imza != "" || len(diller) > 0
		b, err := os.Stat(y)
		if err != nil {
			hataYaz(w, http.StatusNotFound, protokol.HataDosyaYok)
			return
		}
		if !b.Mode().IsRegular() || b.Size() <= 0 || b.Size() > protokol.TvEnCokApk {
			hataYaz(w, http.StatusBadRequest, protokol.HataApkGecersiz)
			return
		}
		apkBoyut = b.Size()
		if !m.s3Hazir(w) {
			return
		}
	}
	// adaylar sirayla denenir; yedek (televizyonun son aginda olmayan
	// ajanlar) yalniz ayni agdaki ajan tam kesifte cihazi bulamazsa
	// (cihaz_bulunamadi: televizyon tasinmis olabilir) ve hicbir ajan
	// televizyona ulasmamissa siraya eklenir (baska agdaki ajan
	// kendi agini taramasin, "agda bulunamadi" yanlis sonucu donmesin).
	var adaylar, yedek []*AjanKaydi
	ayniAg := map[string]bool{} // cihazin son agini paylasan adaylar
	secili := strings.TrimSpace(istek.Uzerinden) != ""
	if secili {
		u := m.tvUzerinden(w, istek.Uzerinden)
		if u == nil {
			return
		}
		adaylar = []*AjanKaydi{u}
	}
	a := akisBaslat(w)
	adlari := func(l []*AjanKaydi) string {
		var adlar []string
		for _, x := range l {
			adlar = append(adlar, x.Ad)
		}
		return strings.Join(adlar, ", ")
	}
	// Acikca secilen ajan televizyonun son aginda degilse --tara verilmedikce
	// ajana gidilmez: hemen ag_disi (yoksa ajan kendi agini saniyelerce
	// tarayip yaniltici "ağda bulunamadı" dondururdu). Varsayilan secimdeki kuralin aynisi: baska
	// agdaki ajan yalniz --tara ile arar. Son agi bilinmeyen eski kayitta
	// denetlenmez (ajan kendi aginda arar).
	if secili && !istek.Arg.Tara {
		if cc, ag, ok := cidrDuzle(c.SonAg); ok && len(ortakAgSecenekleri([]*hedefAgi{{cidr: cc, ag: ag}}, adaylar)) == 0 {
			u := adaylar[0]
			oneri := "televizyonun ağında çevrimiçi tv ajanı yok"
			if ayni, _ := m.tvAjanSirasi(c); len(ayni) > 0 {
				oneri = "televizyonun ağındaki ajanlar: " + adlari(ayni)
			}
			a.bilgi(fmt.Sprintf("[tv] %s: %s televizyonun ağında (%s) değil (ajanın ağları: %s); ağ taranmadı. --tara ile ajanın kendi ağında aratabilir ya da televizyonun ağındaki bir ajanı --uzerinden ile seçebilirsiniz (%s).", c.Ad, u.Ad, cc, agOzeti(u.Bilgi.Ag), oneri))
			a.bitti(-1, protokol.HataAgDisi, nil)
			return
		}
	}
	if !secili {
		ayni, diger := m.tvAjanSirasi(c)
		for _, x := range ayni {
			ayniAg[x.ID] = true
		}
		_, _, agBilinir := cidrDuzle(c.SonAg)
		switch {
		case !agBilinir:
			adaylar = diger // eski kayit: son ag bilinmiyor; her ajan kendi aginda arar
		case istek.Arg.Tara:
			if len(ayni) == 0 && len(diger) > 0 {
				a.bilgi(fmt.Sprintf("[tv] %s cihazının son ağında (%s) çevrimiçi tv ajanı yok; --tara: başka ağlardaki ajanlar kendi ağlarında arayacak: %s", c.Ad, tvAgMetni(c.SonAg), adlari(diger)))
			}
			adaylar = append(ayni, diger...)
		default:
			adaylar, yedek = ayni, diger
			if len(ayni) == 0 && len(diger) > 0 {
				a.bilgi(fmt.Sprintf("[tv] %s cihazının son ağında (%s) çevrimiçi tv ajanı yok; başka ağlardaki ajanlar (%s) denenmedi. Televizyon başka bir ağa taşındıysa --tara ile o ağlardaki ajanlar arar.", c.Ad, tvAgMetni(c.SonAg), adlari(diger)))
				a.bitti(-1, protokol.HataOrtakAgYok, nil)
				return
			}
		}
		if len(adaylar) > 0 && !tvYetkiliMi(c, adaylar[0].ID) {
			yetkili := m.tvYetkiliMetni(c)
			if yetkili == "" {
				yetkili = "yok"
			}
			a.bilgi(fmt.Sprintf("[tv] %s: yetkisi bilinen ajan çevrimiçi değil (yetkili: %s); %s deneniyor (televizyon anahtarı tanımazsa ekranında izin penceresi açılır)", c.Ad, yetkili, adlari(adaylar)))
		}
	}
	yetkiliBas := map[string]bool{} // istek basinda televizyonda yetkisi bilinen adaylar
	for _, x := range append(append([]*AjanKaydi(nil), adaylar...), yedek...) {
		yetkiliBas[x.ID] = tvYetkiliMi(c, x.ID)
	}
	if len(adaylar) == 0 {
		a.bilgi(fmt.Sprintf("[tv] %s ile aynı ağda (%s) ya da başka bir ağda çevrimiçi, tv yetenekli ajan yok", c.Ad, tvAgMetni(c.SonAg)))
		a.bitti(-1, protokol.HataOrtakAgYok, nil)
		return
	}
	if parcali {
		var uygun []*AjanKaydi
		var eski []string
		for _, x := range adaylar {
			if yetenekVar(x.Bilgi.Yetenekler, protokol.YetenekTvParcali) {
				uygun = append(uygun, x)
			} else {
				eski = append(eski, x.Ad)
			}
		}
		if len(uygun) == 0 {
			a.bilgi(fmt.Sprintf("[tv] kurulmadı: %s parçalı paket, imza (--imza) ve dil (--diller) denetimini bilmiyor (eski ajan sürümü; ajanı güncelleyin)", strings.Join(eski, ", ")))
			a.bitti(-1, protokol.HataYetenekYok, nil)
			return
		}
		adaylar = uygun
		var yedekUygun []*AjanKaydi
		for _, x := range yedek {
			if yetenekVar(x.Bilgi.Yetenekler, protokol.YetenekTvParcali) {
				yedekUygun = append(yedekUygun, x)
			}
		}
		yedek = yedekUygun
	}
	arg := istek.Arg
	arg.Islem = istek.Islem
	arg.Hedef = &protokol.TvHedef{Seri: c.Seri, Macler: c.Macler, Adres: c.SonAdres, Port: c.Port, Ad: c.Ad}
	// Merkezin doldurdugu alanlar istekten gelmez; imza ve diller yalniz kur'da.
	arg.URL, arg.ApkURL, arg.ApkSha256, arg.ApkBoyut, arg.ApkAd = "", "", "", 0, ""
	arg.Imza, arg.Diller = imza, diller
	ctx := r.Context()
	var temizle func()
	bitir := func(kod int, hata string, sonuc any) {
		if temizle != nil {
			temizle()
			temizle = nil
		}
		a.bitti(kod, hata, sonuc)
	}
	if istek.Islem == protokol.TvKur {
		a.bilgi(fmt.Sprintf("[tv] APK merkezden S3'e yükleniyor (%s)", aktarim.BoyutYaz(apkBoyut)))
		n, h := m.yereldenYukle(ctx, strings.TrimSpace(istek.YerelYol), a)
		if h != nil {
			bitir(-1, h.kod, nil)
			return
		}
		// APK S3'te bekletilmez: sonuc yazilmadan once (basarili ya da degil) silinir.
		temizle = func() {
			sctx, iptal := context.WithTimeout(context.WithoutCancel(ctx), 30*time.Second)
			defer iptal()
			if err := m.ayar.S3.Sil(sctx, n.Anahtar); err == nil {
				m.aktarimlar.sil(n.Anahtar)
			} else {
				a.bilgi("[tv] APK S3'ten silinemedi (temizlikte silinecek): " + err.Error())
			}
		}
		arg.ApkURL = m.ayar.S3.Adres(http.MethodGet, n.Anahtar, nil, m.ayar.URLOmru)
		arg.ApkSha256, arg.ApkBoyut, arg.ApkAd = n.Sha256, n.Boyut, n.Ad
	}
	anahtar, ad := "", ""
	if istek.Islem == protokol.TvEkran {
		ad = tvEkranAdi(m, c, arg.Bicim)
		if m.ayar.S3 != nil {
			var err error
			if anahtar, err = m.anahtarUret(ad); err != nil {
				bitir(-1, protokol.HataIcHata, nil)
				return
			}
			arg.URL = m.ayar.S3.Adres(http.MethodPut, anahtar, nil, m.ayar.URLOmru)
		} else if arg.SatirIciSiniri == 0 {
			arg.SatirIciSiniri = protokol.EnCokSatirIciSiniri
		}
	}
	zaman := istek.ZamanAsimiSn
	if zaman <= 0 {
		zaman = tvVarsayilanSure(istek.Islem)
	}
	// Adaylar sirayla denenir: yetkisi bilinenler once; ajana
	// ozgu hatada (anahtar taninmiyor, ajan koptu, mesgul) siradaki ajan;
	// televizyonun kendisinden gelen hatada (kapali, ADB kapali) durulur.
	// Bir ajan televizyona ulasip anahtari taninmazsa (eslesme_yok)
	// televizyon yerinde demektir: ardindan yalniz yetkisi bilinen ajanlar
	// denenir, baska agdakiler hic denenmez. Hicbir yetkili ajan islemi
	// yapamazsa merkez o ajanla izin penceresi actirir (tvOtoYetki).
	var (
		bt            *protokol.Bitti
		s             *protokol.TvSonuc
		ajan          *AjanKaydi
		hatalar       []protokol.TvAjanHatasi
		ayniAtla      bool
		eslesmeAday   *AjanKaydi      // televizyona ulasan, anahtari taninmayan ilk ajan
		ulasildi      bool            // bir ajan televizyona anahtariyla baglandi (islem hatasi televizyonun kendisinden)
		yetkiliMesgul *protokol.Bitti // yetkisi bilinen bir ajan mesgul ya da guncelleniyor
	)
	yurut := func(aday *AjanKaydi) error {
		ajan = aday
		var err error
		bt, s, err = m.tvGorev(ctx, ajan, arg, zaman, istek.Kaynak, a.cikti)
		if err != nil {
			if ctx.Err() != nil {
				return err
			}
			bt, s = &protokol.Bitti{Kod: -1, Hata: gorevHatasi(err).kod}, &protokol.TvSonuc{Islem: istek.Islem}
		}
		if s.Cihaz != nil && s.Cihaz.Seri == c.Seri {
			ulasildi = true
			if k, err := m.tvKaydet(s.Cihaz, ajan, "", false, secili); err == nil {
				s.Kayit = k
				if s.Cihaz.AdresDegisti {
					m.gunluk.Printf("tv cihazının adresi güncellendi: %s (%s) → %s:%d (%s)", k.ID, k.Ad, k.SonAdres, k.Port, ajan.Ad)
				}
			}
		} else if bt.Hata == protokol.HataEslesmeYok || bt.Hata == protokol.HataOnayReddedildi {
			m.tvYetkiDusur(c.Seri, ajan)
		}
		if tvBasarisiz(bt) {
			hatalar = append(hatalar, protokol.TvAjanHatasi{Ajan: ajan.ID, AjanAd: ajan.Ad, Hata: hataKoduVeya(bt.Hata, protokol.HataIcHata)})
		}
		return nil
	}
	var onceki *AjanKaydi
	for i := 0; i < len(adaylar); i++ {
		aday := adaylar[i]
		if (ayniAtla && ayniAg[aday.ID]) || (eslesmeAday != nil && !yetkiliBas[aday.ID]) {
			continue
		}
		if onceki != nil {
			a.bilgi(fmt.Sprintf("[tv] %s: %s; %s deneniyor", onceki.Ad, tvHataMetni(bt.Hata), aday.Ad))
		}
		if err := yurut(aday); err != nil {
			bitir(-1, gorevHatasi(err).kod, nil)
			return
		}
		onceki = aday
		if !tvBasarisiz(bt) {
			break
		}
		switch bt.Hata {
		case protokol.HataEslesmeYok:
			if eslesmeAday == nil {
				eslesmeAday = ajan
			}
		case protokol.HataMesgul, protokol.HataGuncelleniyor:
			if yetkiliBas[ajan.ID] && yetkiliMesgul == nil {
				yetkiliMesgul = bt
			}
		}
		karar := tvSonrakiKarari(bt.Hata)
		if karar == tvDur {
			break
		}
		if karar == tvAyniAgiAtla && ayniAg[ajan.ID] {
			ayniAtla = true
			if eslesmeAday == nil && len(yedek) > 0 {
				a.bilgi(fmt.Sprintf("[tv] %s cihazı son ağında bulunamadı (taşınmış olabilir); başka ağlardaki ajanlar kendi ağlarında arayacak: %s", c.Ad, adlari(yedek)))
				adaylar = append(adaylar, yedek...)
				yedek = nil
			}
		}
	}
	// Otomatik yetkilendirme: yetkisi bilinen ajanlardan hicbiri
	// televizyona ulasamadiysa (cevrimdisi, anahtari unutulmus) ve mesgul
	// bir yetkili yoksa, televizyona ulasan ajanla izin penceresi acilir.
	if tvBasarisiz(bt) && eslesmeAday != nil && !ulasildi && bt.Hata != protokol.HataTLSGerekli {
		if yetkiliMesgul != nil {
			a.bilgi(fmt.Sprintf("[tv] %s: yetkisi bilinen ajan meşgul; televizyonda izin penceresi açılmadı, biraz sonra yeniden deneyin", c.Ad))
			bt = yetkiliMesgul
		} else {
			ok, h := m.tvOtoYetki(ctx, c, eslesmeAday, istek.Kaynak, istek.ZamanAsimiSn, secili, a)
			switch {
			case ok:
				a.bilgi(fmt.Sprintf("[tv] %s artık %s televizyonunda yetkili; işlem yineleniyor", eslesmeAday.Ad, c.Ad))
				if err := yurut(eslesmeAday); err != nil {
					bitir(-1, gorevHatasi(err).kod, nil)
					return
				}
			case h != "":
				ajan, bt = eslesmeAday, &protokol.Bitti{Kod: -1, Hata: h}
				s = &protokol.TvSonuc{Islem: istek.Islem}
			}
		}
	}
	s.Uzerinden, s.UzerindenAd = ajan.ID, ajan.Ad
	if len(hatalar) > 1 || (len(hatalar) == 1 && !tvBasarisiz(bt)) {
		s.Hatalar = hatalar
	}
	if tvBasarisiz(bt) {
		if s.Ekran != nil {
			s.Ekran.Veri = ""
		}
		if bt.Hata == protokol.HataEslesmeYok || bt.Hata == protokol.HataOnayReddedildi {
			guncel := c
			if g, ch := m.tvCoz(c.ID); ch == nil {
				guncel = g
			}
			yetkili := m.tvYetkiliMetni(guncel)
			if yetkili == "" {
				yetkili = "yok"
			}
			if bt.Hata == protokol.HataOnayReddedildi {
				a.bilgi(fmt.Sprintf("[tv] %s: televizyon %s için izin vermedi (yetkisi bilinen ajanlar: %s). Yeniden denendiğinde pencere yeniden açılır: \"Bu bilgisayardan her zaman izin ver\" + TAMAM.", c.Ad, ajan.Ad, yetkili))
			} else {
				a.bilgi(fmt.Sprintf("[tv] %s: denenen ajanların anahtarını televizyon tanımıyor (yetkisi bilinen ajanlar: %s); kayıtlı adres bilinmediğinden izin penceresi açılamadı. Televizyonun adresiyle: maestro-ajan tv ekle <adres> --uzerinden %q", c.Ad, yetkili, ajan.Ad))
			}
		}
		bitir(-1, hataKoduVeya(bt.Hata, protokol.HataIcHata), s)
		return
	}
	if istek.Islem == protokol.TvEkran {
		if s.Ekran == nil {
			bitir(-1, protokol.HataIcHata, s)
			return
		}
		e, h := m.ekranTeslim(ctx, ajan, &protokol.EkranIstegi{Yol: istek.Yol, UstuneYaz: istek.UstuneYaz}, *s.Ekran, anahtar, ad, a)
		s.Ekran = &e
		if h != nil {
			bitir(-1, h.kod, s)
			return
		}
	}
	bitir(0, "", s)
}

func tvAgMetni(ag string) string {
	if ag == "" {
		return "bilinmiyor"
	}
	return ag
}

// tvEkranAdi, televizyon goruntusunun dosya adidir (tv-<ad>-<zaman>.jpg).
func tvEkranAdi(m *Merkez, c *protokol.TvCihazi, bicim string) string {
	ad := strings.ToLower(aktarim.AdTemizle(strings.ReplaceAll(c.Ad, " ", "-")))
	if ad == "" {
		ad = c.ID
	}
	if bicim == "" {
		bicim = protokol.BicimJPEG
	}
	return "tv-" + ad + "-" + m.simdi().Local().Format("20060102-150405") + uzantiAl(bicim)
}

// tvCihazlarIsle, GET /yerel/tv/cihazlar: kayitli cihazlar (ada gore) ve
// ulasilabilirlik (son aginda cevrimici tv ajani var mi).
func (m *Merkez) tvCihazlarIsle(w http.ResponseWriter, r *http.Request) {
	tum := m.tvler.tumu()
	ajanlar := m.tvAjanlari()
	for _, c := range tum {
		if cc, ag, ok := cidrDuzle(c.SonAg); ok {
			c.Ulasilabilir = len(ortakAgSecenekleri([]*hedefAgi{{cidr: cc, ag: ag}}, ajanlar)) > 0
		}
		// Yetkili ajanlar guncel adlariyla; kimligi iptal edilmis ajan yazilmaz.
		var l []protokol.TvYetkiliAjan
		for _, y := range c.YetkiliAjanlar {
			if k := m.depo.bul(y.Ajan); k != nil {
				if k.Durum != protokol.DurumEtkin {
					continue
				}
				y.Ad = k.Ad
				y.Cevrimici = m.baglantiBul(k.ID) != nil
			}
			l = append(l, y)
		}
		c.YetkiliAjanlar = l
	}
	sort.SliceStable(tum, func(i, j int) bool { return AdDuzle(tum[i].Ad) < AdDuzle(tum[j].Ad) })
	jsonYaz(w, http.StatusOK, tum)
}

// tvSilIsle, DELETE /yerel/tv/cihaz/{id}: kaydi siler (televizyona dokunmaz;
// televizyondaki ADB yetkisi kalir, kaldirmak televizyonun ayarindandir).
func (m *Merkez) tvSilIsle(w http.ResponseWriter, r *http.Request) {
	c, ch := m.tvCoz(r.PathValue("id"))
	if ch != nil {
		jsonYaz(w, ch.durum, ch.govde)
		return
	}
	if err := m.tvler.sil(c.ID); err != nil {
		m.icHata(w, "cihaz kaydı silinemedi", err)
		return
	}
	m.gunluk.Printf("tv cihazı kayıttan silindi: %s (%s)", c.ID, c.Ad)
	jsonYaz(w, http.StatusOK, protokol.TamamYaniti{Ok: true, ID: c.ID, Ad: c.Ad})
}
