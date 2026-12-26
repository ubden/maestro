package elkontrol

import (
	"encoding/json"
	"errors"
	"fmt"
	"math"
	"net/http"
	"strings"
	"sync"
	"time"

	"github.com/ubden/maestro/ajan/el"
	"github.com/ubden/maestro/ajan/fare"
	"github.com/ubden/maestro/ajan/masa"
)

// pencere, el penceresinin cekirdegin kullandigi yuzudur (masa.Pencere;
// sinamada sahte).
type pencere interface {
	Gonder(t string, veri any) error
	Bitti() <-chan struct{}
	Hata() error
	Kapat() error
	Konumla(k masa.Konum) error
	TiklamaGecirgen(acik bool) error
	TiklanabilirBolgeler(dpr float64, b []masa.Bolge) error
}

// dinleyici, gercek fare ve kisayol dinleyicisinin cekirdegin kullandigi
// yuzudur (fare.Dinleyici; sinamada sahte).
type dinleyici interface {
	Sayac() (bizim, harici uint64)
	Durdur()
}

// Oturum, calisan bir el kontrolu oturumudur (bir el penceresi). Yontemleri
// her goroutine'den cagrilabilir.
type Oturum struct {
	a      Ayar
	f      *fare.Fare
	p      pencere
	d      dinleyici
	okur   fare.Okuyucu
	pano   func(string) error
	sunucu *http.Server

	// Gercek nesneler (Baslat; sinamada bos): gelistirme komutunun olcumleri.
	mp     *masa.Pencere
	fd     *fare.Dinleyici
	gercek fare.Surucu
	koken  string
	adres  string
	ekran  el.Ekran
	tPID   uint32

	cikis        chan string
	kapanis      chan struct{} // KapatNeden basladi
	bitti        chan struct{} // KapatNeden bitti
	hazirC       chan struct{}
	kapanisHazir chan struct{}
	kapatBir     sync.Once
	hazirBir     sync.Once
	kapatHata    error

	mu             sync.Mutex
	ayar           el.Ayar
	baslat         el.Baslat
	kontrol        bool
	panel          bool
	beklet         bool // "dur": sayfa BEKLEME bildirene dek hedef ve eylem uygulanmaz
	fareBitis      time.Time
	sonFareYolla   time.Time
	yuklenmeSayisi int
	hazir          bool
	neden          string
	saglikUyarisi  string
	kisayolIs      []int
	kisayolSn      map[string][]string
	kisayolNotu    []string
	konum          masa.Konum

	// Ust dugme seridi (⚙ ✕): sayfanin bildirdigi CSS bolgesi; imlec
	// ustundeyken pencere tiklanabilir (masa.Pencere.TiklanabilirBolgeler).
	// gecirgenMu panel degisimini ve bolge bildirimini siraya koyar.
	gecirgenMu    sync.Mutex
	dugmeBolge    el.DugmeBolgesi
	dugmeBolgeVar bool

	ad araDeger
	// ks, Asama 13 kisayollari (kisayol.go) ve cimdik istatistigi gunlugu.
	ks kisayolDurumu
	// fl, Asama 13.8 cihazlar arasi firlatma (firlat.go).
	fl firlatDurumu

	// Bindirme: gorunum (el_gorunum), bindirmenin kapladigi
	// monitorun konumu, masa penceresinin mikrofonu (sayfaya mik_durum), son
	// etkinlik bildirimi, tam ekran oyun nedeniyle gizli mi.
	gorunum       string
	bindirmeKonum masa.Konum
	mik           el.MikDurum
	sonEtkinlik   time.Time
	oyunGizli     bool
}

// yeniOturum, bagimliliklari verilmis oturumu kurar (Baslat ve sinamalar).
func yeniOturum(a Ayar) *Oturum {
	if a.Kip == "" {
		a.Kip = KipAlistirma
	}
	if a.Kaynak == "" {
		a.Kaynak = KaynakKamera
	}
	if a.Senaryo == "" {
		a.Senaryo = "kare"
	}
	if a.ElAyar == nil {
		a.ElAyar = el.Varsayilan()
	}
	if a.Konum == (masa.Konum{}) {
		a.Konum = ElKonumu(nil)
	}
	if a.YuklenmeSiniri <= 0 {
		a.YuklenmeSiniri = VarsayilanYuklenme
	}
	if a.HazirSiniri <= 0 {
		a.HazirSiniri = VarsayilanHazir
	}
	return &Oturum{a: a, ayar: a.ElAyar, kontrol: true, konum: a.Konum, cikis: make(chan string, 8), kapanis: make(chan struct{}),
		bitti: make(chan struct{}), hazirC: make(chan struct{}), kapanisHazir: make(chan struct{}, 1), kisayolSn: map[string][]string{"kapat": {}, "panel": {}}}
}

func (o *Oturum) yaz(bicim string, arg ...any) {
	if o.a.Gunluk != nil {
		o.a.Gunluk(bicim, arg...)
	}
}

// cikisYolla, oturumun bitmesi gereken bir nedeni bildirir (bloklamaz).
func (o *Oturum) cikisYolla(neden string) {
	select {
	case o.cikis <- neden:
	default:
	}
}

// --------------------------------------------------------------- disa acik

// Cikis, oturumun bitmesi gereken nedenlerdir (✕, sayfa hatasi, pencere
// kapandi, zaman asimi, senaryo bitti). KendiKapan'da cekirdek kendisi okur.
func (o *Oturum) Cikis() <-chan string { return o.cikis }

// Hazir, sayfa hazir olunca (kamera ve model ya da sentetik kaynak) kapanir.
func (o *Oturum) Hazir() <-chan struct{} { return o.hazirC }

// Bitti, oturum kapaninca (KapatNeden bitince) kapanir.
func (o *Oturum) Bitti() <-chan struct{} { return o.bitti }

// Neden, oturumun neden bittigidir (bitmediyse bos).
func (o *Oturum) Neden() string {
	o.mu.Lock()
	defer o.mu.Unlock()
	return o.neden
}

// Kapat, oturumu kapatir (masadenet.Kamera; neden "kapat").
func (o *Oturum) Kapat() error { return o.KapatNeden("kapat") }

// KapatNeden, oturumu kapatir: ara deger durur, butun dugmeler birakilir,
// sayfa (kamera kaynaginda) elle pozlamayi geri alir (en cok 1 sn), fare
// koprusu ve dinleyici durur, pencere ve WebView2 surecleri kapanir, yerel
// sunucu kapanir. Birden cok kez ve her goroutine'den cagrilabilir; kapanis
// bitene dek bekler.
func (o *Oturum) KapatNeden(neden string) error {
	o.kapatBir.Do(func() {
		o.mu.Lock()
		if o.neden == "" {
			o.neden = neden
		}
		o.mu.Unlock()
		close(o.kapanis)
		o.araDurdur()
		if o.f != nil {
			o.f.HepsiniBirak("kapanış")
		}
		o.cimdikIstatistigi(nil, true) // son tik istatistigi (yazilmadiysa)
		if o.p != nil && o.a.Kaynak == KaynakKamera {
			if err := o.p.Gonder("kapaniyor", nil); err == nil {
				select {
				case <-o.kapanisHazir:
				case <-time.After(time.Second):
				case <-o.p.Bitti():
				}
			}
		}
		if o.f != nil {
			_ = o.f.Kapat()
		}
		if o.d != nil {
			o.d.Durdur()
		}
		if o.p != nil {
			o.kapatHata = o.p.Kapat()
		}
		if o.sunucu != nil {
			_ = o.sunucu.Close()
		}
		o.yaz("el kontrolü kapandı (%s)", o.Neden())
		close(o.bitti)
	})
	<-o.bitti
	return o.kapatHata
}

func (o *Oturum) kapaniyor() bool {
	select {
	case <-o.kapanis:
		return true
	default:
		return false
	}
}

// Beklet ("dur" sozu; masadenet.Kamera): el kontrolu BEKLEME'ye alinir,
// basili dugmeler hemen birakilir; sayfa BEKLEME bildirene dek gelen
// karelerin hedefi ve eylemleri uygulanmaz. Kamera ve takip acik kalir;
// yeniden baslatmak icin yumruk ya da eli kadrajdan cekip acik avuc.
func (o *Oturum) Beklet(neden string) {
	if o.kapaniyor() {
		return
	}
	p := o.pen()
	if p == nil {
		return
	}
	o.mu.Lock()
	o.beklet = true
	o.mu.Unlock()
	o.ad.mu.Lock()
	o.ad.etkin = false
	o.ad.mu.Unlock()
	o.f.HepsiniBirak("dur: " + neden)
	if err := p.Gonder("bekle", map[string]string{"neden": neden}); err != nil {
		o.yaz("bekle sayfaya yollanamadı: %v", err)
	}
	o.yaz("el kontrolü beklemeye alındı (%s): düğmeler bırakıldı; yeniden başlatmak için yumruk ya da eli çekip açık avuç", neden)
}

// Gonder, sayfaya ileti yollar (sinama: sina_dur).
func (o *Oturum) Gonder(t string, veri any) error {
	p := o.pen()
	if p == nil {
		return masa.ErrKapali
	}
	return p.Gonder(t, veri)
}

// Kip, Kaynak, Koken, Adres, Ekran, TarayiciPID: oturumun degismeyen bilgileri.
func (o *Oturum) Kip() string         { return o.a.Kip }
func (o *Oturum) Kaynak() string      { return o.a.Kaynak }
func (o *Oturum) Koken() string       { return o.koken }
func (o *Oturum) Adres() string       { return o.adres }
func (o *Oturum) Ekran() el.Ekran     { return o.ekran }
func (o *Oturum) TarayiciPID() uint32 { return o.tPID }

// MasaPenceresi, Fare, Dinleyici, GercekSurucu: gercek nesneler (gelistirme
// komutunun olcumleri; sinamada bos).
func (o *Oturum) MasaPenceresi() *masa.Pencere { return o.mp }
func (o *Oturum) Fare() *fare.Fare             { return o.f }
func (o *Oturum) Dinleyici() *fare.Dinleyici   { return o.fd }
func (o *Oturum) GercekSurucu() fare.Surucu    { return o.gercek }
func (o *Oturum) Okuyucu() fare.Okuyucu        { return o.okur }
func (o *Oturum) KonumAyari() masa.Konum       { return o.konum }
func (o *Oturum) KisayolDurumu() map[string][]string {
	o.mu.Lock()
	defer o.mu.Unlock()
	m := map[string][]string{}
	for k, v := range o.kisayolSn {
		m[k] = append([]string(nil), v...)
	}
	return m
}

// KisayolNotlari, her kisayol kaydinin sonucudur ("... kayıtlı",
// "... KAYDEDİLEMEDİ (...)").
func (o *Oturum) KisayolNotlari() []string {
	o.mu.Lock()
	defer o.mu.Unlock()
	return append([]string(nil), o.kisayolNotu...)
}

// KisayolSirasi, isin dinleyicideki ilk kisayol sirasidir (yoksa -1).
func (o *Oturum) KisayolSirasi(is int) int {
	o.mu.Lock()
	defer o.mu.Unlock()
	for i, v := range o.kisayolIs {
		if v == is {
			return i
		}
	}
	return -1
}

// Kontrol, ana anahtar (kisayol) acik mi; Panel, ayar paneli acik mi.
func (o *Oturum) Kontrol() bool {
	o.mu.Lock()
	defer o.mu.Unlock()
	return o.kontrol
}

func (o *Oturum) Panel() bool {
	o.mu.Lock()
	defer o.mu.Unlock()
	return o.panel
}

// ElAyari, su anki el takibi ayaridir.
func (o *Oturum) ElAyari() el.Ayar {
	o.mu.Lock()
	defer o.mu.Unlock()
	return o.ayar
}

// DugmeBolgesi, sayfanin son bildirdigi ⚙ ✕ seridi.
func (o *Oturum) DugmeBolgesi() (el.DugmeBolgesi, bool) {
	o.mu.Lock()
	defer o.mu.Unlock()
	return o.dugmeBolge, o.dugmeBolgeVar
}

// SaglikUyarisi, algilayici saglik denetiminin uyarisidir (yoksa bos).
func (o *Oturum) SaglikUyarisi() string {
	o.mu.Lock()
	defer o.mu.Unlock()
	return o.saglikUyarisi
}

// YuklenmeSayisi, sayfanin kac kez yuklendigidir (cokmede yeniden yuklenir).
func (o *Oturum) YuklenmeSayisi() int {
	o.mu.Lock()
	defer o.mu.Unlock()
	return o.yuklenmeSayisi
}

// AraAdim, ara degerin attigi adim sayisidir.
func (o *Oturum) AraAdim() uint64 {
	o.ad.mu.Lock()
	defer o.ad.mu.Unlock()
	return o.ad.adim
}

// --------------------------------------------------------------- izleme

// izle: pencerenin olmesi, sayfa zaman asimlari ve (gercek kipte)
// algilayici saglik denetimi.
func (o *Oturum) izle() {
	yuk := time.NewTimer(o.a.YuklenmeSiniri)
	hz := time.NewTimer(o.a.HazirSiniri)
	defer yuk.Stop()
	defer hz.Stop()
	saglik := time.NewTicker(time.Second)
	defer saglik.Stop()
	pBitti := o.p.Bitti()
	var oncekiGirdi, oncekiBizim uint64
	for {
		select {
		case <-o.kapanis:
			return
		case <-pBitti:
			pBitti = nil
			n := "pencere kapandı"
			if e := o.p.Hata(); e != nil {
				n += ": " + e.Error()
			}
			o.f.HepsiniBirak("pencere kapandı")
			o.cikisYolla(n)
		case <-yuk.C:
			if o.YuklenmeSayisi() == 0 {
				o.cikisYolla(fmt.Sprintf("sayfa %v içinde başlamadı", o.a.YuklenmeSiniri))
			}
		case <-hz.C:
			o.mu.Lock()
			h := o.hazir
			o.mu.Unlock()
			if !h {
				o.cikisYolla(fmt.Sprintf("sayfa %v içinde hazır olmadı (model, kamera)", o.a.HazirSiniri))
			}
		case <-saglik.C:
			// Gercek kipte verdigimiz girdiler kancada "bizim" gorunmuyorsa kanca
			// olmus olabilir; kullanici faresi o zaman algilanamaz: el kontrolu
			// kapatilir (gercek fare onceligi algilanamadan surmez).
			if o.a.Kip != KipGercek || o.d == nil {
				continue
			}
			g := o.f.Durum().Sayac.Girdi()
			b, _ := o.d.Sayac()
			if g-oncekiGirdi >= 5 && b == oncekiBizim {
				o.mu.Lock()
				o.saglikUyarisi = fmt.Sprintf("%d girdi verildi ama kanca hiçbirini görmedi", g-oncekiGirdi)
				o.kontrol = false
				u := o.saglikUyarisi
				o.mu.Unlock()
				o.f.AnaAnahtar(false, "algılayıcı sağlıksız")
				o.yaz("UYARI: fiziksel fare algılayıcısı yanıt vermiyor (%s); el kontrolü KAPATILDI", u)
				o.durumYolla()
			}
			oncekiGirdi, oncekiBizim = g, b
		}
	}
}

// kendiKapan (KendiKapan): ilk cikis nedeninde oturumu kapatir.
func (o *Oturum) kendiKapan() {
	select {
	case n := <-o.cikis:
		o.yaz("el kontrolü bitiyor: %s", n)
		_ = o.KapatNeden(n)
	case <-o.kapanis:
	}
}

// --------------------------------------------------------------- sayfa iletileri

func (o *Oturum) ileti(i masa.Ileti) {
	defer func() {
		if r := recover(); r != nil {
			o.f.HepsiniBirak("ileti işlenirken panik")
			o.yaz("HATA: ileti %q işlenirken panik: %v", i.T, r)
			o.cikisYolla(fmt.Sprintf("panik: %v", r))
		}
	}()
	if o.kapaniyor() && i.T != "kapanmaya_hazir" {
		return
	}
	o.iletiIsle(i)
	if h := o.a.Kancalar.Ileti; h != nil {
		h(i)
	}
}

func (o *Oturum) iletiIsle(i masa.Ileti) {
	switch i.T {
	case "el_kare":
		var k el.Kare
		if err := json.Unmarshal(i.Veri, &k); err != nil {
			o.yaz("bozuk el_kare: %v", err)
			return
		}
		o.kare(k)
	case "el_yuklendi":
		var y el.Yuklendi
		_ = json.Unmarshal(i.Veri, &y)
		// Yeni (ya da yeniden yuklenen) sayfa basili dugme bilmez: hepsi birakilir.
		o.f.HepsiniBirak("sayfa yüklendi")
		o.mu.Lock()
		o.yuklenmeSayisi++
		n := o.yuklenmeSayisi
		o.baslat.Ayar = o.ayar
		mik := o.mik
		o.baslat.Mik = &mik
		b := o.baslat
		o.mu.Unlock()
		o.yaz("sayfa yüklendi (%d. kez): güvenli bağlam %v, DPR %.2f, WebGL %v çizici %q, requestVideoFrameCallback %v", n, y.Guvenli, y.DPR, y.GPU.WebGL, y.GPU.Cizici, y.RVFC)
		if k, err := o.f.Konum(); err == nil {
			b.Imlec = &el.Nokta{X: float64(k.X), Y: float64(k.Y)}
		}
		if err := o.p.Gonder("baslat", b); err != nil {
			o.yaz("baslat gönderilemedi: %v", err)
		}
		o.durumYolla()
		if o.a.Firlat != nil {
			o.cihazlarIste() // Asama 13.8: halka acilmadan once hedefler hazir olsun
		}
	case "el_hazir":
		var h el.Hazir
		_ = json.Unmarshal(i.Veri, &h)
		if h.Kaynak == KaynakKamera {
			o.yaz("hazır: temsilci %s, model kurulumu %.0f ms (WASM + model + ilk kare), ES modülü %.0f ms, MediaPipe tuvali çizici %q, kamera %q %dx%d@%.0f, el sayısı %d",
				h.Temsilci, h.ModelMs, h.WasmMs, h.Cizici, h.Kamera.Etiket, h.Kamera.Genislik, h.Kamera.Yukseklik, h.Kamera.KareHizi, h.ElSayisi)
			if h.GPUHata != "" {
				o.yaz("GPU temsilcisi kurulamadı, CPU'ya düşüldü: %s", h.GPUHata)
			}
			o.yaz("kamera kare hızı isteği: %s; yetenekler %s", h.Kamera.Kisit, string(h.Kamera.Yetenek))
		} else {
			o.yaz("hazır: sentetik kaynak")
		}
		o.mu.Lock()
		o.hazir = true
		o.mu.Unlock()
		o.hazirBir.Do(func() { close(o.hazirC) })
	case "el_hata":
		var h el.Hata
		_ = json.Unmarshal(i.Veri, &h)
		o.yaz("SAYFA HATASI (%s): %s", h.Asama, h.Ileti)
		if h.Asama == "baslat" || h.Asama == "betik" {
			o.cikisYolla("sayfa hatası: " + h.Ileti)
		}
	case "el_not":
		// Bindirme: sayfanin hata olmayan notlari (kamera secimi:
		// karanlik kamera atlandi / kayitli kamera yok; uzaklik ipucu gosterildi).
		var v struct {
			Konu  string `json:"konu"`
			Ileti string `json:"ileti"`
		}
		if json.Unmarshal(i.Veri, &v) == nil && v.Ileti != "" {
			o.yaz("sayfa notu (%s): %s", kisaltMetin(v.Konu, 16), kisaltMetin(v.Ileti, 240))
		}
	case "el_istatistik":
		// Olcumler kancaya (gelistirme komutu); tik istatistigi dakikada bir gunluge (8.3a).
		o.cimdikIstatistigi(i.Veri, false)
	case "senaryo":
		var s el.SenaryoBilgi
		_ = json.Unmarshal(i.Veri, &s)
		o.yaz("senaryo %q: beklenen eylemler %v", s.Ad, s.Beklenen)
	case "senaryo_bitti":
		var s el.SenaryoBitti
		_ = json.Unmarshal(i.Veri, &s)
		o.yaz("senaryo bitti: %d kare, sayfanın ürettiği %v", s.Kare, s.Uretilen)
		go func() {
			time.Sleep(400 * time.Millisecond)
			o.cikisYolla("senaryo bitti")
		}()
	case "ayar_degisti", "ayar_kaydet", "ayar_kopyala":
		o.ayarIletisi(i.T, i.Veri)
	case "kapanmaya_hazir":
		var v struct {
			Pozlama string `json:"pozlama"`
		}
		_ = json.Unmarshal(i.Veri, &v)
		o.yaz("sayfa kapanışa hazır (kamera pozlaması: %s)", v.Pozlama)
		select {
		case o.kapanisHazir <- struct{}{}:
		default:
		}
	case "el_kapat":
		o.cikisYolla("Kapat düğmesi (✕ ya da paneldeki)")
	case "panel_degistir":
		o.panelDegistir("⚙ düğmesi")
	case "el_beklendi":
		o.yaz("sayfa el kontrolünü beklemeye aldı")
	case "cihazlar_iste":
		o.cihazlarIste() // Asama 13.8 (firlat.go)
	case "bindirme_bolgeleri":
		// Bindirme: tiklanabilir bolgeler (rozet, acik ayar paneli). Yalniz
		// bindirme gorunumunde ve kurala uyuyorsa (BindirmeBolgeleriCoz).
		dpr, l, err := BindirmeBolgeleriCoz(i.Veri)
		if err != nil {
			o.yaz("bindirme bölgeleri reddedildi: %v", err)
			return
		}
		o.gecirgenMu.Lock()
		if o.Gorunum() == GorunumBindirme && !o.oyunda() {
			_ = o.p.TiklanabilirBolgeler(dpr, l)
		}
		o.gecirgenMu.Unlock()
	case "dugme_bolgesi":
		if o.Gorunum() == GorunumBindirme {
			return // bindirmede ust serit yok (sayfa yuklenirken bir kez gelir)
		}
		var b el.DugmeBolgesi
		if err := json.Unmarshal(i.Veri, &b); err != nil || !b.Gecerli() {
			o.yaz("geçersiz düğme bölgesi: %s", string(i.Veri))
			return
		}
		o.gecirgenMu.Lock()
		o.mu.Lock()
		o.dugmeBolge, o.dugmeBolgeVar = b, true
		panel := o.panel
		o.mu.Unlock()
		if !panel {
			_ = o.p.TiklanabilirBolgeler(b.DPR, dugmeBolgesi(b))
		}
		o.gecirgenMu.Unlock()
	default:
		o.yaz("bilinmeyen sayfa iletisi %q", i.T)
	}
}

// dugmeBolgesi, seridin masa paketine verilecek bolgesidir.
func dugmeBolgesi(b el.DugmeBolgesi) []masa.Bolge {
	return []masa.Bolge{{X: b.X, Y: b.Y, Genislik: b.Genislik, Yukseklik: b.Yukseklik}}
}

// izin, el penceresinin izin kararlarini gunluge yazar.
func (o *Oturum) izin(i masa.IzinIstegi) {
	if i.Verildi {
		o.yaz("izin verildi: %s (%s)", i.Tur, masa.GunlukAdresi(i.Koken))
	} else {
		o.yaz("izin reddedildi: %s %s", i.Tur, masa.GunlukAdresi(i.Adres))
	}
}

// kare, sayfanin bir karesini uygular: imlec hedefi (ara degerle), eylemler
// (tik ve tekerlekten once imlec hedefe varir), sayfayla basili dugme
// tutarliligi, ack.
func (o *Oturum) kare(k el.Kare) {
	q0 := saatUs()
	// Bu kare uygulanmadan once gercek (alistirmada sanal) imlec: sayfaya ack ile doner.
	var imlec *el.Nokta
	if n, err := o.f.Konum(); err == nil {
		imlec = &el.Nokta{X: float64(n.X), Y: float64(n.Y)}
	}
	o.f.Nabiz()
	if h := o.a.Kancalar.Kare; h != nil {
		h(k, imlec)
	}
	o.mu.Lock()
	yumusak := o.ayar.Metin("yumusatma") == "acik"
	hizSiniri := int(o.ayar.Sayi("hiz_siniri_px"))
	if o.beklet && k.Durum == "BEKLEME" {
		o.beklet = false
	}
	beklet := o.beklet
	o.mu.Unlock()
	if !beklet {
		if k.Hedef != nil {
			x, y := k.Hedef.Tam()
			o.hedefVer(x, y, yumusak, hizSiniri)
		}
		if len(k.Eylemler) > 0 {
			o.yetis()
		}
		for _, e := range k.Eylemler {
			switch e.T {
			case "bas", "birak":
				d, ok := fare.DugmeAdi(e.D)
				if !ok {
					o.yaz("bilinmeyen düğme %q", e.D)
					continue
				}
				if e.T == "bas" {
					_ = o.f.Bas(d)
				} else {
					_ = o.f.Birak(d)
				}
			case "tekerlek":
				_ = o.f.Tekerlek(e.DY, e.DX)
			case "kisayol":
				o.kisayolEylemi(e) // Asama 13 (kisayol.go)
			case "firlat":
				o.firlatEylemi(e) // Asama 13.8 (firlat.go)
			}
		}
	}
	// Sayfa ile tutarlilik: sayfanin basili saymadigi dugme birakilir ("dur"
	// beklerken sayfa henuz basili sayiyor olabilir: o zaman da birakilmis kalir).
	sayfada := fare.Dugme(0)
	if k.Basili != "" && !beklet {
		sayfada, _ = fare.DugmeAdi(k.Basili)
	}
	if fazla := o.f.Durum().Basili &^ sayfada; fazla != 0 {
		for _, d := range []fare.Dugme{fare.Sol, fare.Sag, fare.Orta} {
			if fazla&d != 0 {
				o.f.BirakNeden(d, "sayfa basılı saymıyor")
			}
		}
	}
	o.etkinlikBildir(k)
	us := saatUs() - q0
	_ = o.p.Gonder("ack", el.Ack{N: k.N, GoUs: int64(us), Imlec: imlec})
	if h := o.a.Kancalar.KareBitti; h != nil {
		h(k, us)
	}
}

// fareOlayi, fare koprusunun olayidir: kanca varsa ona; yoksa yalniz
// emniyet birakmalari ve hatalar gunluge (kurulu urun her tiki yazmaz).
func (o *Oturum) fareOlayi(e fare.Olay) {
	if h := o.a.Kancalar.Fare; h != nil {
		h(e)
		return
	}
	switch {
	case e.Tur == fare.OlayBirak && e.Neden != "":
		o.yaz("%s düğmesi bırakıldı: %s", e.Dugme, e.Neden)
	case e.Tur == fare.OlayHata:
		o.yaz("FARE HATASI: %v", e.Hata)
	}
}

// kullaniciFaresi: imzamizi tasimayan her fare olayi (gercek fare,
// dokunmatik yuzey, baska yazilim) el kontrolunu ayarli sure duraklatir.
func (o *Oturum) kullaniciFaresi(ev fare.FareOlayi) {
	if o.a.FareYoksay && !ev.Enjekte {
		return // sinama: masadaki gercek fare yok sayilir (alistirma + sentetik)
	}
	o.mu.Lock()
	sure := time.Duration(o.ayar.Sayi("fare_duraklatma_ms")) * time.Millisecond
	o.mu.Unlock()
	o.f.Duraklat(sure, "gerçek fare")
	o.mu.Lock()
	yeni := !o.fareBitis.After(ev.Zaman)
	o.fareBitis = ev.Zaman.Add(sure)
	yolla := time.Since(o.sonFareYolla) > 200*time.Millisecond
	if yolla {
		o.sonFareYolla = time.Now()
	}
	o.mu.Unlock()
	if yeni {
		kim := "gerçek fare / dokunmatik yüzey"
		if ev.Enjekte {
			kim = "başka bir yazılımın fare girdisi"
		}
		o.yaz("%s (%s): el kontrolü %v duraklatıldı", kim, ev.Tur, sure)
	}
	if h := o.a.Kancalar.KullaniciFaresi; h != nil {
		h(ev, yeni, sure)
	}
	if yolla || yeni {
		o.durumYolla()
	}
}

// kisayolGeldi, dinleyicinin kisayol sirasidir.
func (o *Oturum) kisayolGeldi(sira int) {
	o.mu.Lock()
	is := -1
	if sira >= 0 && sira < len(o.kisayolIs) {
		is = o.kisayolIs[sira]
	}
	o.mu.Unlock()
	o.kisayol(is)
}

func (o *Oturum) kisayol(is int) {
	switch is {
	case IsKontrol:
		o.mu.Lock()
		o.kontrol = !o.kontrol
		acik := o.kontrol
		o.mu.Unlock()
		o.f.AnaAnahtar(acik, "kısayol")
		o.yaz("kısayol: el kontrolü %s", map[bool]string{true: "AÇILDI", false: "KAPATILDI (düğmeler bırakıldı)"}[acik])
		o.durumYolla()
	case IsPanel:
		o.panelDegistir("kısayol")
	}
}

// panelDegistir, ayar panelini acar ya da kapatir (kisayol ya da ⚙).
// Acikken pencerenin tamami tiklanabilir; kapaliyken pencere tiklama
// gecirir, yalniz imlec ust dugme seridinin ustundeyken tiklanabilir olur.
func (o *Oturum) panelDegistir(neden string) {
	o.gecirgenMu.Lock()
	o.mu.Lock()
	if o.p == nil {
		o.mu.Unlock()
		o.gecirgenMu.Unlock()
		return // pencere daha kurulmadi
	}
	o.panel = !o.panel
	acik := o.panel
	b, bolgeVar := o.dugmeBolge, o.dugmeBolgeVar
	k := o.konum
	bindirme := o.gorunum == GorunumBindirme
	o.mu.Unlock()
	if bindirme {
		// Bindirmede pencere yerinde ve tiklama gecirgen kalir: panel rozetin
		// yaninda acilir, sayfa yeni bolgeleri (rozet + panel) bildirir.
	} else if acik {
		_ = o.p.TiklanabilirBolgeler(0, nil) // izleme durur; pencerenin tamami tiklanir
		_ = o.p.Konumla(panelKonumu(k))
		_ = o.p.TiklamaGecirgen(false)
	} else {
		_ = o.p.TiklamaGecirgen(true)
		_ = o.p.Konumla(k)
		if bolgeVar {
			_ = o.p.TiklanabilirBolgeler(b.DPR, dugmeBolgesi(b))
		}
	}
	o.gecirgenMu.Unlock()
	o.yaz("%s: ayar paneli %s", neden, map[bool]string{true: "AÇIK (pencere tıklanabilir)", false: "kapalı (pencere tıklama geçirgen; ⚙ ✕ şeridi imleç üstündeyken tıklanabilir)"}[acik])
	if h := o.a.Kancalar.Panel; h != nil {
		h(neden, acik)
	}
	o.durumYolla()
}

// pen, pencereyi kilit altinda okur: dinleyicinin geri cagrilari
// (kullanici faresi, kisayol) pencere kurulmadan da gelebilir (nil).
func (o *Oturum) pen() pencere {
	o.mu.Lock()
	defer o.mu.Unlock()
	return o.p
}

func (o *Oturum) durumYolla() {
	p := o.pen()
	if p == nil {
		return // pencere daha kurulmadi
	}
	o.mu.Lock()
	g := el.GoDurum{Kontrol: o.kontrol, Panel: o.panel}
	if k := time.Until(o.fareBitis); k > 0 {
		g.FareMs = k.Milliseconds()
		g.Neden = "gerçek fare"
	}
	o.mu.Unlock()
	if n, err := o.f.Konum(); err == nil {
		g.Imlec = &el.Nokta{X: float64(n.X), Y: float64(n.Y)}
	}
	_ = p.Gonder("durum", g)
}

// ayarIletisi: sayfanin canli ayar degisimi, kaydi ve kopyasi (Go dogrular).
func (o *Oturum) ayarIletisi(tur string, ham json.RawMessage) {
	var m el.AyarIletisi
	_ = json.Unmarshal(ham, &m)
	a, err := el.Coz(m.Ayar)
	if err != nil {
		o.yaz("sayfadan gelen ayar reddedildi: %v", err)
		_ = o.p.Gonder("bilgi", map[string]string{"metin": "Ayar reddedildi: " + err.Error()})
		return
	}
	o.mu.Lock()
	eskiGorunum := Gorunum(o.ayar)
	o.ayar = a
	o.mu.Unlock()
	o.f.HizSiniriVer(int(a.Sayi("hiz_siniri_px")))
	if yeni := Gorunum(a); yeni != eskiGorunum {
		o.gorunumUygula(yeni) // bindirme <-> pencere (canli)
	}
	switch tur {
	case "ayar_kopyala":
		metin := string(a.JSON())
		if err := o.panoyaYaz(metin); err != nil {
			o.yaz("panoya yazılamadı: %v", err)
			_ = o.p.Gonder("bilgi", map[string]string{"metin": "Panoya yazılamadı: " + err.Error()})
		} else {
			_ = o.p.Gonder("bilgi", map[string]string{"metin": "Ayar JSON'u panoya kopyalandı (günlüğe de yazıldı)."})
		}
		o.yaz("ayar JSON'u:\n%s", strings.TrimRight(metin, "\n"))
	case "ayar_kaydet":
		if o.a.AyarYolu == "" {
			_ = o.p.Gonder("bilgi", map[string]string{"metin": "Ayar dosyası verilmedi; kaydedilemez."})
			return
		}
		if err := a.Yaz(o.a.AyarYolu); err != nil {
			o.yaz("ayar kaydedilemedi: %v", err)
			_ = o.p.Gonder("bilgi", map[string]string{"metin": "Kaydedilemedi: " + err.Error()})
			return
		}
		o.yaz("ayar kaydedildi: %s", o.a.AyarYolu)
		_ = o.p.Gonder("bilgi", map[string]string{"metin": "Kaydedildi: " + o.a.AyarYolu})
	}
}

func (o *Oturum) panoyaYaz(metin string) error {
	if o.pano == nil {
		return errors.New("pano yok")
	}
	return o.pano(metin)
}

// --------------------------------------------------------------- ara deger

// araDeger, kare hedefleri arasinda imleci kare araligi boyunca dogrusal
// ilerletir (15 fps kamera adim adim gorunmesin). Ara adimlar bekciyi
// beslemez (fare.AraTasi); kare basina hiz siniri hedefe uygulanir; tik ve
// tekerlekten once imlec hedefe getirilir (yetis).
type araDeger struct {
	mu       sync.Mutex
	bas, son fare.Nokta
	t0       time.Time
	sure     time.Duration
	etkin    bool
	sonKare  time.Time
	aralik   time.Duration
	dur      chan struct{}
	bitti    chan struct{}
	adim     uint64
	// denetle: kesim hedefe varinca bir sonraki adimda Kancalar.Vardi cagrilir
	// (gercek kip dogrulamasi).
	denetle *fare.Nokta
}

func (o *Oturum) araBaslat() {
	o.ad.dur, o.ad.bitti = make(chan struct{}), make(chan struct{})
	go func() {
		defer close(o.ad.bitti)
		t := time.NewTicker(8 * time.Millisecond)
		defer t.Stop()
		for {
			select {
			case <-o.ad.dur:
				return
			case <-t.C:
				o.ad.mu.Lock()
				d := o.ad.denetle
				o.ad.denetle = nil
				o.ad.mu.Unlock()
				if d != nil {
					if h := o.a.Kancalar.Vardi; h != nil {
						h(*d)
					}
				}
				o.ad.mu.Lock()
				if o.ad.etkin {
					k := float64(time.Since(o.ad.t0)) / float64(o.ad.sure)
					n := o.ad.son
					if k < 1 {
						n = fare.Nokta{X: o.ad.bas.X + int(math.Round(float64(o.ad.son.X-o.ad.bas.X)*k)), Y: o.ad.bas.Y + int(math.Round(float64(o.ad.son.Y-o.ad.bas.Y)*k))}
					} else {
						o.ad.etkin = false
					}
					if err := o.f.AraTasi(n.X, n.Y); err != nil {
						o.ad.etkin = false // duraklatma, ana anahtar ya da kapanis
					} else if !o.ad.etkin {
						son := n
						o.ad.denetle = &son
					}
					o.ad.adim++
				}
				o.ad.mu.Unlock()
			}
		}
	}()
}

func (o *Oturum) araDurdur() {
	if o.ad.dur != nil {
		select {
		case <-o.ad.dur:
		default:
			close(o.ad.dur)
		}
		<-o.ad.bitti
	}
}

// hedefVer, kare hedefidir: ara deger aciksa imlec oraya kare araligi
// boyunca kayar, kapaliysa dogrudan gider.
func (o *Oturum) hedefVer(x, y int, yumusak bool, hizSiniri int) {
	simdi := time.Now()
	o.ad.mu.Lock()
	defer o.ad.mu.Unlock()
	if !o.ad.sonKare.IsZero() {
		d := min(max(simdi.Sub(o.ad.sonKare), 16*time.Millisecond), 120*time.Millisecond)
		if o.ad.aralik == 0 {
			o.ad.aralik = d
		} else {
			o.ad.aralik = (3*o.ad.aralik + d) / 4
		}
	}
	o.ad.sonKare = simdi
	if !yumusak || o.ad.aralik == 0 || o.ad.dur == nil {
		o.ad.etkin = false
		_ = o.f.Tasi(x, y)
		return
	}
	// Baslangic GERCEK imlectir (alistirmada sanal): duraklamada kullanici
	// imleci oynattiysa eski noktadan sicrama olmaz.
	bas, err := o.f.Konum()
	if err != nil {
		bas = o.f.Durum().Son
	}
	hedef := fare.SinirliAdim(bas, fare.Nokta{X: x, Y: y}, hizSiniri)
	if hedef == bas {
		o.ad.etkin = false
		o.f.Nabiz()
		return
	}
	o.ad.bas, o.ad.son, o.ad.t0, o.ad.sure, o.ad.etkin = bas, hedef, simdi, o.ad.aralik, true
	o.f.Nabiz()
}

// yetis, suren ara degeri bitirir (tik ve tekerlek hedefin TAM ustunde olsun).
func (o *Oturum) yetis() {
	o.ad.mu.Lock()
	defer o.ad.mu.Unlock()
	if o.ad.etkin {
		o.ad.etkin = false
		_ = o.f.AraTasi(o.ad.son.X, o.ad.son.Y)
	}
}
