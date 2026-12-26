package guncelleme

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"log"
	"math/rand/v2"
	"net"
	"net/http"
	"net/url"
	"os"
	"runtime"
	"strings"
	"sync"
	"time"

	"github.com/ubden/maestro/ajan/istemci"
	"github.com/ubden/maestro/aktarim"
	"github.com/ubden/maestro/protokol"
	"github.com/ubden/maestro/surum"
	"github.com/ubden/maestro/surum/bildirim"
)

// Varsayilan sureler.
const (
	VarsayilanSaglikSuresi   = 60 * time.Second
	VarsayilanOnaySiniri     = 15 * time.Minute
	VarsayilanEnCokBaslama   = 3
	VarsayilanBosBekleme     = 30 * time.Minute
	VarsayilanYerelBekleme   = 2 * time.Minute
	VarsayilanKontrolAraligi = 6 * time.Hour
	VarsayilanIpucuSapmasi   = 60 * time.Second
	VarsayilanEnAzAralik     = 10 * time.Minute
	// VarsayilanHataAraligi, ag hatasiyla biten otomatik denetimden sonraki
	// denetimin araligidir (+-%10): tek bir ag kesintisi ajani KontrolAraligi
	// (6 sa) boyunca "hata"da birakmasin.
	VarsayilanHataAraligi = 15 * time.Minute
	// VarsayilanAgYenidenBekleme, yanit gelmeden olan gecici ag hatasinda
	// (DNS, baglanti kurulamadi, zaman asimi) yeniden denemeden onceki beklemedir.
	VarsayilanAgYenidenBekleme = 15 * time.Second
	// agDenemeSayisi, bir istegin gecici ag hatasinda toplam deneme sayisidir.
	agDenemeSayisi    = 3
	baglantiGecikmesi = 10 * time.Second
	cikisGecikmesi    = 1500 * time.Millisecond
	enCokDeneme       = 2
	kayitAraligi      = 30 * time.Second
	enUzunTik         = 5 * time.Second
	// Gecici Windows kilit/paylasim hatalarinda (bir AV taramasi dosyayi kisa
	// sure tuttugunda) yeniden deneme: en cok yenidenDenemeSayisi deneme,
	// aralarinda yenidenDenemeBekleme (≈2 sn toplam). Yalniz atomik yeniden
	// adlandirma ve durum dosyasi yazimi icin; mantik hatalari denenmez.
	yenidenDenemeSayisi  = 6
	yenidenDenemeBekleme = 400 * time.Millisecond
)

// CikisKodu, guncelleme ya da geri alma icin surecin ciktigi koddur
// (EX_TEMPFAIL): SCM kurtarma eylemi ve systemd Restart=always yeniden baslatir.
const CikisKodu = 75

// Hatalar (YerelGuncelle).
var (
	ErrDogrulanamadi = errors.New("yeni ikili doğrulanamadı")
	ErrMesgul        = errors.New("görevler sürüyor; güncelleme yapılmadı")
	ErrAyniSurum     = errors.New("bu sürüm zaten kurulu")
	ErrOnayBekliyor  = errors.New("önceki güncelleme sağlık onayı bekliyor; birkaç dakika sonra yeniden deneyin")
	ErrKonsol        = errors.New("konsol kipindeki ajan kendini güncellemez")
)

// Ajan, guncelleyicinin ajandan istedikleridir (istemci.Istemci uzerinden).
type Ajan interface {
	MerkezAdresi() string
	Bagli() bool
	SurenGorevSayisi(haric ...string) int
	GorevKabulu(acik bool)
	BilgiDegisti()
}

// Ayar, guncelleyicinin ayarlaridir.
type Ayar struct {
	VeriDizini string
	// Ikili, yerine konacak (kurulu, calisan) ikilinin yoludur.
	Ikili string
	// Surum, calisan surumdur.
	Surum string
	// Kip, protokol.GuncellemeKipServis ya da GuncellemeKipKonsol. Konsol
	// kipi yalniz bildirir, hicbir dosyaya dokunmaz.
	Kip string
	// Kapali, otomatik guncellemeyi kapatir (--guncelleme-kapali); bekleyen
	// guncellemenin saglik denetimi ve geri almasi yine calisir.
	Kapali bool
	// Anahtarlar, guvenilen anahtarlardir (nil: surum.GuvenilenAnahtarlar(Surum));
	// gelistirme anahtari ayrica merkezin geri dongude olmasini ister.
	Anahtarlar []surum.Anahtar
	// Platform, "windows/amd64" bicimidir (bos: calisma zamani).
	Platform string
	HTTP     *http.Client
	Gunluk   *log.Logger
	FS       DosyaSistemi
	Saat     func() time.Time
	Acilis   func() string
	// TakasKipi, TakasWindows ya da TakasUnix (bos: isletim sistemine gore).
	TakasKipi string
	// GeciciHata, bir dosya hatasinin gecici (yeniden denenebilir) Windows
	// paylasim/kilit hatasi olup olmadigini soyler (nil: isletim sistemine gore
	// geciciHata; Windows disinda her zaman false). Yalniz sinamada verilir.
	GeciciHata func(error) bool
	// Bekle, yeniden denemeler arasindaki beklemedir (nil: time.Sleep). Yalniz
	// sinamada verilir (gercek uyku olmadan).
	Bekle func(time.Duration)

	SaglikSuresi    time.Duration
	OnaySiniri      time.Duration
	EnCokBaslama    int
	BosBekleme      time.Duration
	YerelBosBekleme time.Duration
	BosYoklama      time.Duration
	KontrolAraligi  time.Duration
	IpucuSapmasi    time.Duration
	EnAzAralik      time.Duration
	HataAraligi     time.Duration
	// AgYenidenBekleme, gecici ag hatasinda yeniden denemeden onceki beklemedir.
	AgYenidenBekleme time.Duration
	CikisGecikmesi   time.Duration
	// Cikis, surecin yeniden baslatilmak uzere (CikisKodu ile) bitmesini
	// ister: merkeze veda neden'le gider. Bir kez cagrilir.
	Cikis func(neden string)
}

// BaslangicSonucu, Baslangic'in kararidir.
type BaslangicSonucu int

const (
	// BaslaNormal: bekleyen guncelleme yok; olagan calisma.
	BaslaNormal BaslangicSonucu = iota
	// BaslaOnayBekle: yeni surum calisiyor; saglik onayi bekleniyor.
	BaslaOnayBekle
	// BaslaCik: geri alindi; surec hemen CikisKodu ile cikmali (eski surum baslar).
	BaslaCik
)

// Guncelleyici, ajanin guncelleme durum makinesidir.
type Guncelleyici struct {
	ayar       Ayar
	ajan       Ajan
	fs         DosyaSistemi
	gunluk     *log.Logger
	anahtarlar []surum.Anahtar
	saltOku    bool

	denetim   chan struct{}
	baglandiK chan struct{}
	ipucuK    chan struct{}
	cikisBir  sync.Once

	mu           sync.Mutex
	kayit        *Kayit
	onayBekliyor bool
	uygulandi    bool // takas yapildi; surec yeniden baslamak uzere (ikinci takas yok)
	sonTik       time.Time
	bagliBas     time.Time
	sonKaydet    time.Time
	durum        protokol.GuncellemeBilgisi
	sonOtomatik  time.Time
}

// gelistirmeSuresi, yalniz gelistirme surumunde ortamdan okunan sinama ayaridir.
func gelistirmeSuresi(s, ad string, varsayilan time.Duration) time.Duration {
	if !surum.Gelistirme(s) {
		return varsayilan
	}
	if v := strings.TrimSpace(os.Getenv(ad)); v != "" {
		if d, err := time.ParseDuration(v); err == nil && d > 0 {
			return d
		}
	}
	return varsayilan
}

func sureVeya(d, v time.Duration) time.Duration {
	if d > 0 {
		return d
	}
	return v
}

// Yeni, guncelleyiciyi kurar.
func Yeni(a Ayar, ajan Ajan) *Guncelleyici {
	if a.Gunluk == nil {
		a.Gunluk = log.New(os.Stderr, "maestro-guncelleme: ", log.LstdFlags)
	}
	if a.FS == nil {
		a.FS = GercekFS()
	}
	if a.Saat == nil {
		a.Saat = time.Now
	}
	if a.Acilis == nil {
		a.Acilis = acilisKimligi
	}
	if a.Platform == "" {
		a.Platform = bildirim.Platform(runtime.GOOS, runtime.GOARCH)
	}
	if a.TakasKipi == "" {
		a.TakasKipi = varsayilanTakasKipi()
	}
	if a.GeciciHata == nil {
		a.GeciciHata = geciciHata
	}
	if a.Bekle == nil {
		a.Bekle = time.Sleep
	}
	if a.Kip == "" {
		a.Kip = protokol.GuncellemeKipServis
	}
	// Sinama ayarlari (yalniz gelistirme surumunde): MAESTRO_GUNCELLEME_SAGLIK, MAESTRO_GUNCELLEME_ONAY.
	a.SaglikSuresi = sureVeya(a.SaglikSuresi, gelistirmeSuresi(a.Surum, "MAESTRO_GUNCELLEME_SAGLIK", VarsayilanSaglikSuresi))
	a.OnaySiniri = sureVeya(a.OnaySiniri, gelistirmeSuresi(a.Surum, "MAESTRO_GUNCELLEME_ONAY", VarsayilanOnaySiniri))
	if a.EnCokBaslama <= 0 {
		a.EnCokBaslama = VarsayilanEnCokBaslama
	}
	a.BosBekleme = sureVeya(a.BosBekleme, VarsayilanBosBekleme)
	a.YerelBosBekleme = sureVeya(a.YerelBosBekleme, VarsayilanYerelBekleme)
	a.BosYoklama = sureVeya(a.BosYoklama, 2*time.Second)
	a.KontrolAraligi = sureVeya(a.KontrolAraligi, VarsayilanKontrolAraligi)
	a.IpucuSapmasi = sureVeya(a.IpucuSapmasi, VarsayilanIpucuSapmasi)
	a.EnAzAralik = sureVeya(a.EnAzAralik, VarsayilanEnAzAralik)
	a.HataAraligi = sureVeya(a.HataAraligi, VarsayilanHataAraligi)
	a.AgYenidenBekleme = sureVeya(a.AgYenidenBekleme, VarsayilanAgYenidenBekleme)
	a.CikisGecikmesi = sureVeya(a.CikisGecikmesi, cikisGecikmesi)
	if a.HTTP == nil {
		a.HTTP = &http.Client{Timeout: 30 * time.Minute}
	}
	anahtarlar := a.Anahtarlar
	if anahtarlar == nil {
		anahtarlar = surum.GuvenilenAnahtarlar(a.Surum)
	}
	g := &Guncelleyici{
		ayar: a, ajan: ajan, fs: a.FS, gunluk: a.Gunluk, anahtarlar: anahtarlar,
		saltOku:   a.Kip == protokol.GuncellemeKipKonsol,
		denetim:   make(chan struct{}, 1),
		baglandiK: make(chan struct{}, 1),
		ipucuK:    make(chan struct{}, 1),
		kayit:     &Kayit{},
	}
	g.durum = protokol.GuncellemeBilgisi{Kip: a.Kip, Kapali: a.Kapali}
	if k, err := KayitOku(g.fs, a.VeriDizini); err == nil {
		g.kayit = k
	} else {
		g.gunluk.Printf("güncelleme durumu okunamadı, boş başlanıyor: %v", err)
	}
	return g
}

// dene, fn'i gecici Windows kilit/paylasim hatalarinda (bir AV taramasi
// dosyayi kisa sure tuttugunda) en cok yenidenDenemeSayisi kez, aralarinda
// kisa beklemeyle yeniden dener. Mantik hatalari (ve Windows disi) yeniden
// denenmez: ilk cagri hatasiyla doner. Yalniz atomik yeniden adlandirma ve
// durum dosyasi yazimi icin kullanilir.
func (g *Guncelleyici) dene(ne string, fn func() error) error {
	err := fn()
	for i := 1; i < yenidenDenemeSayisi && g.ayar.GeciciHata(err); i++ {
		g.gunluk.Printf("%s geçici kilit/paylaşım hatası (deneme %d/%d): %v; yeniden deneniyor", ne, i, yenidenDenemeSayisi, err)
		g.ayar.Bekle(yenidenDenemeBekleme)
		err = fn()
	}
	return err
}

// kaydetKilitli, durumu diske yazar (g.mu tutulur). Konsol kipinde yazmaz.
// Gecici kilit/paylasim hatalarinda yeniden dener: rollback guvenligi bu
// yazimin kalici olmasina bagli (yakma isareti).
func (g *Guncelleyici) kaydetKilitli() error {
	if g.saltOku {
		return nil
	}
	g.sonKaydet = g.ayar.Saat()
	return g.dene("güncelleme durumu yazılamadı", func() error {
		return KayitYaz(g.fs, g.ayar.VeriDizini, g.kayit)
	})
}

func (g *Guncelleyici) olayKilitli(tur, eski, yeni string, sira int64, neden string) {
	g.kayit.SonOlay = &Olay{Tur: tur, Surum: eski, HedefSurum: yeni, Sira: sira, Neden: neden, Zaman: g.ayar.Saat().UTC()}
}

// Kayit, durumun kopyasidir (sinama ve tani).
func (g *Guncelleyici) Kayit() Kayit {
	g.mu.Lock()
	defer g.mu.Unlock()
	k := *g.kayit
	if k.Bekleyen != nil {
		b := *k.Bekleyen
		k.Bekleyen = &b
	}
	return k
}

// Baslangic, servis acilisinda (merkeze baglanmadan once) cagrilir: bekleyen
// guncellemeyi isler, gerekirse geri alir. Konsol kipinde bir sey yapmaz.
func (g *Guncelleyici) Baslangic() BaslangicSonucu {
	if g.saltOku {
		return BaslaNormal
	}
	g.mu.Lock()
	defer g.mu.Unlock()
	b := g.kayit.Bekleyen
	if b == nil {
		// Yarim kalmis indirme ve eski .bozuk temizlenir.
		_ = g.fs.Sil(g.ayar.Ikili + ".yeni")
		_ = g.fs.Sil(g.ayar.Ikili + ".bozuk")
		return BaslaNormal
	}
	if b.YeniSurum != g.ayar.Surum {
		// Yeni surum calismiyor: takas tamamlanmadi, geri alindi ya da elle degistirildi.
		g.gunluk.Printf("güncelleme tamamlanmamış (%s → %s, çalışan %s); işaret siliniyor", b.EskiSurum, b.YeniSurum, g.ayar.Surum)
		g.olayKilitli(OlayTamamlanmadi, b.EskiSurum, b.YeniSurum, b.Sira, "calisan "+g.ayar.Surum)
		g.kayit.Bekleyen = nil
		_ = g.kaydetKilitli()
		_ = g.fs.Sil(g.ayar.Ikili + ".yeni")
		return BaslaNormal
	}
	acilis := g.ayar.Acilis()
	if !ayniAcilis(b.Acilis, acilis) {
		b.Acilis, b.Baslama = acilis, 0
	}
	b.Baslama++
	g.gunluk.Printf("yeni sürüm başladı (%s → %s, bu açılışta %d. başlama, onaysız çalışma %s)", b.EskiSurum, b.YeniSurum, b.Baslama, time.Duration(b.CalismaMs)*time.Millisecond)
	if b.Baslama > g.ayar.EnCokBaslama {
		if g.geriAlKilitli(NedenCokme) {
			return BaslaCik
		}
		return BaslaNormal
	}
	if time.Duration(b.CalismaMs)*time.Millisecond >= g.ayar.OnaySiniri {
		if g.geriAlKilitli(NedenSaglikSure) {
			return BaslaCik
		}
		return BaslaNormal
	}
	if err := g.kaydetKilitli(); err != nil {
		g.gunluk.Printf("güncelleme durumu yazılamadı: %v", err)
	}
	g.onayBekliyor = true
	g.sonTik, g.bagliBas = time.Time{}, time.Time{}
	return BaslaOnayBekle
}

// yollar, kurulu ikili ve yedegidir. Durum dosyasindaki yollar (Bekleyen.Ikili,
// Bekleyen.Yedek) yalniz bilgi icindir, kullanilmaz: dosya servis kurulmadan
// once birakilmis olabilir ve islemler SYSTEM (root) olarak yapilir.
func (g *Guncelleyici) yollar() (ikili, yedek string) {
	return g.ayar.Ikili, g.ayar.Ikili + ".eski"
}

// geriAlKilitli, yedegi geri koyar (g.mu tutulur). Surec cikmaliysa true doner.
//
// Siralama (cift uygulamayi onler): "bu sira bir daha denenmesin" yakma
// isareti, TAKASTAN VE YENIDEN BASLATMADAN (geri donulmez noktadan) ONCE kalici
// yazilir; gecici kilit hatasinda yeniden denenir. Yakma yazilamazsa geri alma
// iptal edilir (takas yapilmaz): yoksa yazim kaybolup eski ikili yeniden
// baslayinca coken surum ikinci kez indirilip uygulanabilirdi. Iptal edilen
// durumda yeni surum bu acilista calismaya devam eder; coken surum bir
// sonraki acilista yeniden denenir (ve yakma yeniden yazilmaya calisilir).
func (g *Guncelleyici) geriAlKilitli(neden string) bool {
	b := g.kayit.Bekleyen
	g.onayBekliyor = false
	if b == nil {
		return false
	}
	ikili, yedek := g.yollar()
	if !g.fs.Var(yedek) {
		g.gunluk.Printf("GERİ ALINAMADI: yedek yok (%s); yeni sürüm %s çalışmaya devam ediyor", yedek, b.YeniSurum)
		g.kayit.Bekleyen = nil
		g.olayKilitli(OlayGeriAlinamadi, b.EskiSurum, b.YeniSurum, b.Sira, neden+"; yedek yok")
		_ = g.kaydetKilitli()
		return false
	}
	yak := neden == NedenCokme || (g.kayit.SonDeneme != nil && g.kayit.SonDeneme.Sira == b.Sira && g.kayit.SonDeneme.Sayi >= enCokDeneme)
	if yak && b.Sira > g.kayit.KabulSira {
		// Yakma isaretini TAKASTAN ÖNCE kalıcı yaz; yazılamazsa geri almayı iptal et.
		onceki := g.kayit.KabulSira
		g.kayit.KabulSira = b.Sira
		if err := g.kaydetKilitli(); err != nil {
			g.kayit.KabulSira = onceki
			g.gunluk.Printf("GERİ ALINAMADI: sıra kalıcı yazılamadı (%v); takas yapılmadı, %s bu açılışta kalıyor (sonraki açılışta yeniden denenecek)", err, b.YeniSurum)
			return false
		}
	}
	g.kayit.Bekleyen = nil
	if err := geriKoy(g.fs, g.dene, g.ayar.TakasKipi, ikili, yedek); err != nil {
		g.gunluk.Printf("GERİ ALINAMADI: %v; yeni sürüm %s çalışmaya devam ediyor", err, b.YeniSurum)
		g.olayKilitli(OlayGeriAlinamadi, b.EskiSurum, b.YeniSurum, b.Sira, neden+"; "+err.Error())
		_ = g.kaydetKilitli()
		return false
	}
	g.olayKilitli(OlayGeriAlindi, b.EskiSurum, b.YeniSurum, b.Sira, neden)
	if err := g.kaydetKilitli(); err != nil {
		g.gunluk.Printf("güncelleme durumu yazılamadı: %v", err)
	}
	ek := ""
	if yak {
		ek = "; bu sürüm bir daha denenmeyecek"
	}
	g.gunluk.Printf("güncelleme geri alındı (%s): %s → %s geri kondu%s; ajan yeniden başlıyor", neden, b.YeniSurum, b.EskiSurum, ek)
	return true
}

// onaylaKilitli, yeni surumu saglikli sayar (g.mu tutulur).
func (g *Guncelleyici) onaylaKilitli() {
	b := g.kayit.Bekleyen
	g.onayBekliyor = false
	if b == nil {
		return
	}
	if b.Sira > g.kayit.KabulSira {
		g.kayit.KabulSira = b.Sira
	}
	g.kayit.SonDeneme = nil
	g.kayit.Bekleyen = nil
	g.olayKilitli(OlayGuncellendi, b.EskiSurum, b.YeniSurum, b.Sira, "")
	if err := g.kaydetKilitli(); err != nil {
		g.gunluk.Printf("güncelleme durumu yazılamadı: %v", err)
	}
	ikili, yedek := g.yollar()
	_ = g.fs.Sil(ikili + ".bozuk")
	g.durum.Durum, g.durum.HedefSurum = protokol.GuncellemeGuncel, b.YeniSurum
	g.gunluk.Printf("güncelleme onaylandı: %s → %s (merkeze %s bağlı kalındı); yedek %s duruyor", b.EskiSurum, b.YeniSurum, g.ayar.SaglikSuresi, yedek)
}

// OnayBekliyor, yeni surumun saglik onayi bekleyip beklemedigini soyler.
func (g *Guncelleyici) OnayBekliyor() bool {
	g.mu.Lock()
	defer g.mu.Unlock()
	return g.onayBekliyor
}

// Tik, saglik denetiminin bir adimidir (Calistir saniyede bir cagirir).
// bagli, ajanin o an merkeze bagli olup olmadigidir. Geri alindiysa (surec
// cikmali) true doner.
func (g *Guncelleyici) Tik(bagli bool) bool {
	g.mu.Lock()
	defer g.mu.Unlock()
	if !g.onayBekliyor || g.kayit.Bekleyen == nil {
		return false
	}
	simdi := g.ayar.Saat()
	gecen := time.Duration(0)
	if !g.sonTik.IsZero() {
		gecen = simdi.Sub(g.sonTik)
		// Uyku ya da saat sicramasi calisma sayilmaz.
		if gecen < 0 {
			gecen = 0
		}
		if gecen > enUzunTik {
			gecen = enUzunTik
		}
	}
	g.sonTik = simdi
	b := g.kayit.Bekleyen
	b.CalismaMs += gecen.Milliseconds()
	if bagli {
		if g.bagliBas.IsZero() {
			g.bagliBas = simdi
		}
		if simdi.Sub(g.bagliBas) >= g.ayar.SaglikSuresi {
			g.onaylaKilitli()
			go g.ajan.BilgiDegisti()
			return false
		}
	} else {
		g.bagliBas = time.Time{}
	}
	if time.Duration(b.CalismaMs)*time.Millisecond >= g.ayar.OnaySiniri {
		g.gunluk.Printf("yeni sürüm %s içinde %s kesintisiz bağlı kalamadı", g.ayar.OnaySiniri, g.ayar.SaglikSuresi)
		return g.geriAlKilitli(NedenSaglikSure)
	}
	if simdi.Sub(g.sonKaydet) >= kayitAraligi {
		_ = g.kaydetKilitli()
	}
	return false
}

// Baglandi, ajan merkeze her baglandiginda cagrilir (istemci.Ayar.Baglaninca).
func (g *Guncelleyici) Baglandi() {
	select {
	case g.baglandiK <- struct{}{}:
	default:
	}
}

// Ipucu, merkezden guncelleme_var gelince cagrilir (istemci.Ayar.GuncellemeIpucu).
// Degerlere guvenilmez; yalniz denetimi one alir.
func (g *Guncelleyici) Ipucu(*protokol.GuncellemeVar) {
	select {
	case g.ipucuK <- struct{}{}:
	default:
	}
}

// Bilgi, merkeze bildirilen bilgi.guncelleme alanidir.
func (g *Guncelleyici) Bilgi() *protokol.GuncellemeBilgisi {
	g.mu.Lock()
	defer g.mu.Unlock()
	b := g.durum
	b.KabulSira = g.kayit.KabulSira
	if g.onayBekliyor && g.kayit.Bekleyen != nil {
		b.Durum, b.HedefSurum = protokol.GuncellemeOnayBekliyor, g.kayit.Bekleyen.YeniSurum
	} else if b.Durum == "" && g.kayit.SonOlay != nil && g.kayit.SonOlay.Tur == OlayGeriAlindi {
		b.Durum, b.HedefSurum = protokol.GuncellemeGeriAlindi, g.kayit.SonOlay.HedefSurum
	}
	return &b
}

// Calistir, otomatik denetim zamanlamasini ve saglik denetimini yurutur:
// baglanintan 10 sn sonra (son otomatik denetimden en az EnAzAralik gectiyse),
// sonra KontrolAraligi (6 sa) +-%10 arayla; ipucu gelince 0-IpucuSapmasi
// icinde. Baglam iptal edilince doner.
func (g *Guncelleyici) Calistir(ctx context.Context) {
	tik := time.NewTicker(time.Second)
	defer tik.Stop()
	var sonraki time.Time
	for {
		select {
		case <-ctx.Done():
			return
		case <-g.baglandiK:
			simdi := time.Now()
			if g.sonOtomatik.IsZero() || simdi.Sub(g.sonOtomatik) >= g.ayar.EnAzAralik {
				if t := simdi.Add(baglantiGecikmesi); sonraki.IsZero() || t.Before(sonraki) {
					sonraki = t
				}
			}
		case <-g.ipucuK:
			simdi := time.Now()
			t := simdi.Add(time.Duration(rand.Int64N(int64(g.ayar.IpucuSapmasi) + 1)))
			if !g.sonOtomatik.IsZero() && t.Sub(g.sonOtomatik) < time.Minute {
				t = g.sonOtomatik.Add(time.Minute)
			}
			if sonraki.IsZero() || t.Before(sonraki) {
				sonraki = t
			}
		case <-tik.C:
			if g.Tik(g.ajan.Bagli()) {
				g.cikisIste("geri alma")
				return
			}
			simdi := time.Now()
			if sonraki.IsZero() || simdi.Before(sonraki) {
				continue
			}
			g.sonOtomatik = simdi
			s := g.Denetle(ctx, nil)
			if s.Durum == protokol.GuncellemeUygulaniyor {
				return
			}
			sapma := time.Duration(float64(g.sonrakiAralik(s.Durum)) * (0.9 + 0.2*rand.Float64()))
			sonraki = time.Now().Add(sapma)
		}
	}
}

// sonrakiAralik, otomatik denetimin sonucuna gore bir sonrakine kadarki
// (sapmasiz) suredir: hatayla biten denetim (ag kesintisi, merkez yanit
// vermedi) HataAraligi sonra, digerleri KontrolAraligi sonra yinelenir.
func (g *Guncelleyici) sonrakiAralik(durum string) time.Duration {
	if durum == protokol.GuncellemeHata && g.ayar.HataAraligi < g.ayar.KontrolAraligi {
		return g.ayar.HataAraligi
	}
	return g.ayar.KontrolAraligi
}

// agHatasi, istegin yanit gelmeden gecici bir ag hatasiyla dusup dusmedigini
// soyler: DNS, baglanti kurulamadi ("network is unreachable", reddedildi) ya
// da zaman asimi. Ust baglamin iptali ag hatasi sayilmaz.
func agHatasi(err error) bool {
	if err == nil || errors.Is(err, context.Canceled) {
		return false
	}
	var dns *net.DNSError
	var op *net.OpError
	if errors.As(err, &dns) || errors.As(err, &op) {
		return true
	}
	var ne net.Error
	return errors.As(err, &ne) && ne.Timeout()
}

// getir, GET istegini yapar; yanit gelmeden olan gecici ag hatalarinda
// AgYenidenBekleme arayla en cok agDenemeSayisi kez dener (HTTP durum kodlari
// ve govde okuma hatalari denenmez). sure > 0 ise her deneme o sureyle
// sinirlanir. Donen bitir, govde kapatildiktan sonra cagrilir.
func (g *Guncelleyici) getir(ctx context.Context, adres string, sure time.Duration) (*http.Response, func(), error) {
	for deneme := 1; ; deneme++ {
		cctx, iptal := ctx, context.CancelFunc(func() {})
		if sure > 0 {
			cctx, iptal = context.WithTimeout(ctx, sure)
		}
		ist, err := http.NewRequestWithContext(cctx, http.MethodGet, adres, nil)
		if err != nil {
			iptal()
			return nil, nil, err
		}
		yanit, err := g.ayar.HTTP.Do(ist)
		if err == nil {
			return yanit, iptal, nil
		}
		iptal()
		if deneme >= agDenemeSayisi || ctx.Err() != nil || !agHatasi(err) {
			return nil, nil, aktarim.AdressizHata(err)
		}
		// /indir imzali S3 adresine yonlendirir; hata metni onu yazmamali.
		err = aktarim.AdressizHata(err)
		g.gunluk.Printf("ağ hatası (deneme %d/%d): %v; %s sonra yeniden deneniyor", deneme, agDenemeSayisi, err, g.ayar.AgYenidenBekleme)
		select {
		case <-ctx.Done():
			return nil, nil, err
		case <-time.After(g.ayar.AgYenidenBekleme):
		}
	}
}

// cikisIste, sureci bir kez yeniden baslatilmak uzere bitirir.
func (g *Guncelleyici) cikisIste(neden string) {
	g.cikisBir.Do(func() {
		if g.ayar.Cikis != nil {
			g.ayar.Cikis(neden)
		}
	})
}

// GorevYurut, guncelle gorevidir (istemci.Yurutucu): hemen denetler. Merkezin
// verdigi argumanlar yalniz ipucudur; bildirim her zaman imzayla dogrulanir.
func (g *Guncelleyici) GorevYurut(ctx context.Context, ham json.RawMessage, cikti istemci.CiktiYaz) (int, string, any) {
	var a protokol.GuncelleArg
	_ = json.Unmarshal(ham, &a)
	if a.URL != "" || a.Sha256 != "" || a.Imza != "" {
		cikti(protokol.AkisErr, "not: görevdeki url/sha256/imza kullanılmaz; bildirim merkezden alınıp imzayla doğrulanır\n")
	}
	s := g.Denetle(ctx, func(satir string) { cikti(protokol.AkisOut, satir) })
	switch s.Durum {
	case protokol.GuncellemeGuncel, protokol.GuncellemeUygulaniyor, protokol.GuncellemeMevcut, protokol.GuncellemeKapali, protokol.GuncellemeOnayBekliyor:
		return 0, "", s
	}
	return 1, "", s
}

// Denetle, bildirimi alir, dogrular ve gerekiyorsa guncellemeyi uygular.
// cikti (bos olabilir) ilerleme satirlarini alir. Ayni anda tek denetim yapilir.
func (g *Guncelleyici) Denetle(ctx context.Context, cikti func(string)) protokol.GuncelleSonuc {
	yaz := func(bicim string, arg ...any) {
		m := fmt.Sprintf(bicim, arg...)
		g.gunluk.Printf("%s", m)
		if cikti != nil {
			cikti(m + "\n")
		}
	}
	select {
	case g.denetim <- struct{}{}:
		defer func() { <-g.denetim }()
	case <-ctx.Done():
		return protokol.GuncelleSonuc{Durum: protokol.GuncellemeHata, Surum: g.ayar.Surum, Ileti: "denetim başlamadan iptal edildi"}
	}
	s := g.denetle(ctx, yaz)
	g.mu.Lock()
	onceki := g.durum
	g.durum.SonKontrol = g.ayar.Saat().UTC()
	if s.Durum != protokol.GuncellemeUygulaniyor {
		g.durum.Durum, g.durum.HedefSurum = s.Durum, s.HedefSurum
		g.durum.SonHata = ""
		if s.Durum == protokol.GuncellemeReddedildi || s.Durum == protokol.GuncellemeHata {
			g.durum.SonHata = s.Ileti
		}
	}
	degisti := onceki.Durum != g.durum.Durum || onceki.HedefSurum != g.durum.HedefSurum || onceki.SonHata != g.durum.SonHata
	g.mu.Unlock()
	if degisti && g.ajan != nil {
		g.ajan.BilgiDegisti()
	}
	return s
}

func (g *Guncelleyici) denetle(ctx context.Context, yaz func(string, ...any)) protokol.GuncelleSonuc {
	s := protokol.GuncelleSonuc{Surum: g.ayar.Surum}
	sonuc := func(durum, bicim string, arg ...any) protokol.GuncelleSonuc {
		s.Durum, s.Ileti = durum, fmt.Sprintf(bicim, arg...)
		if durum == protokol.GuncellemeReddedildi || durum == protokol.GuncellemeHata {
			yaz("güncelleme: %s", s.Ileti)
		}
		return s
	}
	if g.OnayBekliyor() {
		return sonuc(protokol.GuncellemeOnayBekliyor, "yeni sürüm sağlık onayı bekliyor")
	}
	if h, ok := g.uygulanan(); ok {
		s.HedefSurum = h
		return sonuc(protokol.GuncellemeUygulaniyor, "yeni ikili (%s) zaten yerine kondu; ajan yeniden başlıyor", h)
	}
	merkez := g.ajan.MerkezAdresi()
	if merkez == "" {
		return sonuc(protokol.GuncellemeHata, "merkez adresi yok (ajan kayıtlı değil)")
	}
	if surum.Gelistirme(g.ayar.Surum) && !geriDonguMerkezi(merkez) {
		yaz("güncelleme: geliştirme sürümü (%s) kendini güncellemez; yayın sürümünü kurun", g.ayar.Surum)
		return sonuc(protokol.GuncellemeKapali, "geliştirme sürümü kendini güncellemez")
	}
	yaz("Sürüm bildirimi alınıyor: %s/surum/%s", merkez, bildirim.DosyaAdi)
	ham, imza, err := g.bildirimAl(ctx, merkez)
	if err != nil {
		return sonuc(protokol.GuncellemeHata, "bildirim alınamadı: %v", err)
	}
	b, a, err := bildirim.Dogrula(ham, imza, g.guvenilen())
	if err != nil {
		return sonuc(protokol.GuncellemeReddedildi, "bildirim reddedildi: %v", err)
	}
	s.HedefSurum, s.Sira = b.Surum, b.Sira
	yaz("Bildirim imzası doğrulandı: sürüm %s, sıra %d (anahtar %s)", b.Surum, b.Sira, a.Ad)
	simdi := g.ayar.Saat()
	if !simdi.Before(b.Gecerlilik) {
		return sonuc(protokol.GuncellemeReddedildi, "bildirim reddedildi: %v", bildirim.ErrSuresiDolmus)
	}
	g.tabanYukselt(b.EnDusukSira)
	durum := g.kabulDurumu()
	karar, err := bildirim.Denetle(b, simdi, durum, g.ayar.Surum)
	if err != nil {
		if g.geriAlinanSira(b.Sira) {
			return sonuc(protokol.GuncellemeGeriAlindi, "%s daha önce sağlık denetimini geçemedi ve geri alındı; daha yeni sürüm bekleniyor", b.Surum)
		}
		return sonuc(protokol.GuncellemeReddedildi, "bildirim reddedildi: %v", err)
	}
	if karar == bildirim.KararGuncel {
		g.kabulYaz(b.Sira)
		return sonuc(protokol.GuncellemeGuncel, "çalışan sürüm güncel")
	}
	dosya, ok := b.Dosyalar[g.ayar.Platform]
	if !ok {
		return sonuc(protokol.GuncellemeHata, "%v (%s)", bildirim.ErrPlatformYok, g.ayar.Platform)
	}
	if g.denemeBitti(b.Sira) {
		return sonuc(protokol.GuncellemeReddedildi, "%s iki kez denendi ve sağlık onayı alamadı; daha yeni sürüm bekleniyor", b.Surum)
	}
	if g.ayar.Kip == protokol.GuncellemeKipKonsol {
		return sonuc(protokol.GuncellemeMevcut, "yeni sürüm var (%s); konsol kipindeki ajan kendini güncellemez: servis olarak kurun (kur / servis-kur)", b.Surum)
	}
	if g.ayar.Kapali {
		return sonuc(protokol.GuncellemeMevcut, "yeni sürüm var (%s); otomatik güncelleme kapalı (--guncelleme-kapali)", b.Surum)
	}
	yeni := g.ayar.Ikili + ".yeni"
	yaz("İndiriliyor: %s (%d bayt)", dosya.Ad, dosya.Boyut)
	if err := g.indir(ctx, merkez, dosya, yeni); err != nil {
		if errors.Is(err, errOzet) {
			return sonuc(protokol.GuncellemeReddedildi, "indirilen ikili reddedildi: %v", err)
		}
		return sonuc(protokol.GuncellemeHata, "ikili indirilemedi: %v", err)
	}
	yaz("İkilinin boyutu ve SHA-256 özeti bildirimle tutuyor")
	return g.bosBekleUygula(ctx, s, b.Surum, b.Sira, yeni, KaynakOtomatik, g.ayar.BosBekleme, yaz)
}

// bosBekleUygula, gorevlerin bitmesini bekler (en cok sinir) ve takasi yapar.
func (g *Guncelleyici) bosBekleUygula(ctx context.Context, s protokol.GuncelleSonuc, hedef string, sira int64, yeni, kaynak string, sinir time.Duration, yaz func(string, ...any)) protokol.GuncelleSonuc {
	bas := time.Now()
	bildirildi := false
	for {
		n := g.ajan.SurenGorevSayisi(protokol.TurGuncelle)
		if n == 0 {
			g.ajan.GorevKabulu(false)
			if g.ajan.SurenGorevSayisi(protokol.TurGuncelle) == 0 {
				break
			}
			g.ajan.GorevKabulu(true)
			continue
		}
		if time.Since(bas) >= sinir {
			_ = g.fs.Sil(yeni)
			s.Durum, s.Ileti = protokol.GuncellemeErtelendi, fmt.Sprintf("%d görev sürüyor; güncelleme sonraki denetime ertelendi", n)
			yaz("güncelleme ertelendi: %s", s.Ileti)
			return s
		}
		if !bildirildi {
			yaz("%d görev sürüyor; bitmeleri bekleniyor (en çok %s)", n, sinir)
			bildirildi = true
		}
		select {
		case <-ctx.Done():
			_ = g.fs.Sil(yeni)
			s.Durum, s.Ileti = protokol.GuncellemeErtelendi, "görevler beklenirken iptal edildi"
			return s
		case <-time.After(g.ayar.BosYoklama):
		}
	}
	if err := g.uygula(hedef, sira, yeni, kaynak); err != nil {
		g.ajan.GorevKabulu(true)
		_ = g.fs.Sil(yeni)
		s.Durum, s.Ileti = protokol.GuncellemeHata, "yeni ikili yerine konamadı: "+err.Error()
		yaz("güncelleme: %s", s.Ileti)
		return s
	}
	s.Durum, s.Ileti = protokol.GuncellemeUygulaniyor, fmt.Sprintf("%s → %s yerine kondu; ajan yeniden başlıyor", g.ayar.Surum, hedef)
	yaz("Yeni ikili yerine kondu (%s → %s); ajan yeniden başlıyor", g.ayar.Surum, hedef)
	time.AfterFunc(g.ayar.CikisGecikmesi, func() { g.cikisIste(protokol.VedaGuncelleme) })
	return s
}

// uygula, bekleyen isaretini yazar ve takasi yapar.
func (g *Guncelleyici) uygula(hedef string, sira int64, yeni, kaynak string) error {
	g.mu.Lock()
	defer g.mu.Unlock()
	if g.saltOku {
		return ErrKonsol
	}
	ikili, yedek := g.yollar()
	g.kayit.Bekleyen = &Bekleyen{
		EskiSurum: g.ayar.Surum, YeniSurum: hedef, Sira: sira, Ikili: ikili, Yedek: yedek,
		Zaman: g.ayar.Saat().UTC(), Kaynak: kaynak,
	}
	if sira > 0 {
		if d := g.kayit.SonDeneme; d != nil && d.Sira == sira {
			d.Sayi++
		} else {
			g.kayit.SonDeneme = &Deneme{Sira: sira, Sayi: 1}
		}
	}
	// Deneme isareti (bekleyen + son_deneme) TAKASTAN ÖNCE kalıcı yazılır:
	// takas "geri dönülmez nokta"dır; işaret kaybolursa çöken sürüm ikinci kez
	// uygulanabilir. Gecici kilit hatasinda yeniden denenir; yine yazilamazsa
	// güncelleme iptal edilir (takas yapılmaz).
	if err := g.kaydetKilitli(); err != nil {
		g.kayit.Bekleyen = nil
		return fmt.Errorf("durum yazılamadı: %w", err)
	}
	if err := takasYap(g.fs, g.dene, g.ayar.TakasKipi, ikili, yeni, yedek); err != nil {
		g.kayit.Bekleyen = nil
		_ = g.kaydetKilitli()
		return err
	}
	g.uygulandi = true
	return nil
}

// uygulanan, takas yapildiysa (surec yeniden baslamak uzereyse) hedef surumu verir.
func (g *Guncelleyici) uygulanan() (string, bool) {
	g.mu.Lock()
	defer g.mu.Unlock()
	if !g.uygulandi || g.kayit.Bekleyen == nil {
		return "", false
	}
	return g.kayit.Bekleyen.YeniSurum, true
}

func (g *Guncelleyici) tabanYukselt(t int64) {
	g.mu.Lock()
	defer g.mu.Unlock()
	if t > g.kayit.TabanSira {
		g.kayit.TabanSira = t
		_ = g.kaydetKilitli()
	}
}

func (g *Guncelleyici) kabulDurumu() bildirim.Durum {
	g.mu.Lock()
	defer g.mu.Unlock()
	return bildirim.Durum{KabulSira: g.kayit.KabulSira, TabanSira: g.kayit.TabanSira}
}

func (g *Guncelleyici) kabulYaz(sira int64) {
	g.mu.Lock()
	defer g.mu.Unlock()
	if sira > g.kayit.KabulSira {
		g.kayit.KabulSira = sira
		_ = g.kaydetKilitli()
	}
}

func (g *Guncelleyici) geriAlinanSira(sira int64) bool {
	g.mu.Lock()
	defer g.mu.Unlock()
	o := g.kayit.SonOlay
	return o != nil && o.Tur == OlayGeriAlindi && o.Sira == sira
}

func (g *Guncelleyici) denemeBitti(sira int64) bool {
	g.mu.Lock()
	defer g.mu.Unlock()
	d := g.kayit.SonDeneme
	return d != nil && d.Sira == sira && d.Sayi >= enCokDeneme
}

// bildirimAl, merkezden bildirimi ve imzasini alir.
func (g *Guncelleyici) bildirimAl(ctx context.Context, merkez string) ([]byte, []byte, error) {
	al := func(ad string, sinir int64) ([]byte, error) {
		yanit, bitir, err := g.getir(ctx, merkez+"/surum/"+ad, 30*time.Second)
		if err != nil {
			return nil, err
		}
		defer bitir()
		defer yanit.Body.Close()
		ham, err := io.ReadAll(io.LimitReader(yanit.Body, sinir+1))
		if err != nil {
			return nil, err
		}
		if yanit.StatusCode != http.StatusOK {
			var hy protokol.HataYaniti
			_ = json.Unmarshal(ham, &hy)
			if hy.Hata == protokol.HataSurumYok {
				return nil, errors.New("merkezde geçerli sürüm bildirimi yok")
			}
			return nil, fmt.Errorf("HTTP %d", yanit.StatusCode)
		}
		if int64(len(ham)) > sinir {
			return nil, fmt.Errorf("%s %d bayttan büyük", ad, sinir)
		}
		return ham, nil
	}
	ham, err := al(bildirim.DosyaAdi, bildirim.EnBuyukBildirim)
	if err != nil {
		return nil, nil, err
	}
	imza, err := al(bildirim.ImzaDosyaAdi, bildirim.EnBuyukImza)
	if err != nil {
		return nil, nil, err
	}
	return ham, imza, nil
}

// geriDonguMerkezi, merkezin bu cihazda calisip calismadigini soyler.
func geriDonguMerkezi(merkez string) bool {
	u, err := protokol.MerkezAdresi(merkez)
	return err == nil && protokol.GeriDonguKonagi(u.Hostname())
}

// guvenilen, bildirimi o an dogrulayabilecek anahtarlardir. Gelistirme
// anahtarina (ozel yarisi depodadir, herkes imzalayabilir) yalniz merkez geri
// dongudeyken guvenilir.
func (g *Guncelleyici) guvenilen() []surum.Anahtar {
	if geriDonguMerkezi(g.ajan.MerkezAdresi()) {
		return g.anahtarlar
	}
	var l []surum.Anahtar
	for _, a := range g.anahtarlar {
		if a.Ad != surum.AnahtarGelistirme {
			l = append(l, a)
		}
	}
	return l
}

var errOzet = errors.New("boyut ya da SHA-256 özeti bildirimle tutmuyor")

// indir, ikiliyi merkezin /indir ucundan (S3'e yonlendirme izlenir) hedefe
// indirir ve boyutunu ve ozetini denetler; tutmazsa hedefi siler.
func (g *Guncelleyici) indir(ctx context.Context, merkez string, d bildirim.Dosya, hedef string) error {
	yanit, bitir, err := g.getir(ctx, merkez+"/indir/"+url.PathEscape(d.Ad), 0)
	if err != nil {
		return err
	}
	defer bitir()
	defer yanit.Body.Close()
	if yanit.StatusCode != http.StatusOK {
		return fmt.Errorf("HTTP %d", yanit.StatusCode)
	}
	w, err := g.fs.Olustur(hedef)
	if err != nil {
		return err
	}
	h := sha256.New()
	n, err := io.Copy(io.MultiWriter(w, h), io.LimitReader(yanit.Body, d.Boyut+1))
	if cerr := w.Close(); err == nil {
		err = cerr
	}
	if err != nil {
		_ = g.fs.Sil(hedef)
		return err
	}
	if n != d.Boyut || hex.EncodeToString(h.Sum(nil)) != d.Sha256 {
		_ = g.fs.Sil(hedef)
		return fmt.Errorf("%w (%d/%d bayt)", errOzet, n, d.Boyut)
	}
	return g.fs.Calistirilabilir(hedef)
}

// kopyala, kaynak dosyayi hedefe kopyalar ve ozetini cikarir (yukseltilmis
// kurulumun verdigi ikili once korumali yere alinir, sonra dogrulanir).
func (g *Guncelleyici) kopyala(kaynak, hedef string) (bildirim.Dosya, error) {
	r, err := g.fs.Ac(kaynak)
	if err != nil {
		return bildirim.Dosya{}, err
	}
	defer r.Close()
	w, err := g.fs.Olustur(hedef)
	if err != nil {
		return bildirim.Dosya{}, err
	}
	h := sha256.New()
	n, err := io.Copy(io.MultiWriter(w, h), io.LimitReader(r, bildirim.EnBuyukIkili+1))
	if cerr := w.Close(); err == nil {
		err = cerr
	}
	if err == nil && n > bildirim.EnBuyukIkili {
		err = errors.New("ikili çok büyük")
	}
	if err != nil {
		_ = g.fs.Sil(hedef)
		return bildirim.Dosya{}, err
	}
	if err := g.fs.Calistirilabilir(hedef); err != nil {
		return bildirim.Dosya{}, err
	}
	return bildirim.Dosya{Boyut: n, Sha256: hex.EncodeToString(h.Sum(nil))}, nil
}

// YerelGuncelle, yukseltilmis kurulumun (kur, denetim borusunda
// guncelle-yerine) istegidir: verilen ikili korumali yere kopyalanir ve
// IMZALI bildirimle dogrulanir (bildirim verilmediyse merkezden alinir);
// kurallar kendi denetimiyle aynidir (sure, taban, sira, surum, ozet).
// Imzasiz ikili yalniz calisan surum bir gelistirme surumuyse kabul edilir.
func (g *Guncelleyici) YerelGuncelle(ctx context.Context, kaynak, iddiaSurum string, bildirimHam, imzaHam []byte) (protokol.GuncelleSonuc, error) {
	s := protokol.GuncelleSonuc{Surum: g.ayar.Surum}
	if g.saltOku {
		return s, ErrKonsol
	}
	select {
	case g.denetim <- struct{}{}:
		defer func() { <-g.denetim }()
	case <-ctx.Done():
		return s, ctx.Err()
	}
	if g.OnayBekliyor() {
		return s, ErrOnayBekliyor
	}
	if h, ok := g.uygulanan(); ok {
		return s, fmt.Errorf("%w: %s zaten yerine kondu, ajan yeniden başlıyor", ErrMesgul, h)
	}
	yaz := func(bicim string, arg ...any) { g.gunluk.Printf(bicim, arg...) }
	yeni := g.ayar.Ikili + ".yeni"
	d, err := g.kopyala(kaynak, yeni)
	if err != nil {
		return s, fmt.Errorf("yeni ikili okunamadı: %w", err)
	}
	reddet := func(err error) (protokol.GuncelleSonuc, error) {
		_ = g.fs.Sil(yeni)
		g.gunluk.Printf("yerinde güncelleme reddedildi: %v", err)
		return s, err
	}
	if len(bildirimHam) == 0 {
		if merkez := g.ajan.MerkezAdresi(); merkez != "" {
			bildirimHam, imzaHam, err = g.bildirimAl(ctx, merkez)
			if err != nil {
				g.gunluk.Printf("yerinde güncelleme: bildirim merkezden alınamadı: %v", err)
			}
		}
	}
	var hedef string
	var sira int64
	var verr error = errors.New("bildirim yok")
	var b *bildirim.Bildirim
	if len(bildirimHam) > 0 {
		b, _, verr = bildirim.Dogrula(bildirimHam, imzaHam, g.guvenilen())
	}
	switch {
	case verr == nil:
		simdi := g.ayar.Saat()
		if !simdi.Before(b.Gecerlilik) {
			return reddet(fmt.Errorf("%w: %v", ErrDogrulanamadi, bildirim.ErrSuresiDolmus))
		}
		g.tabanYukselt(b.EnDusukSira)
		karar, err := bildirim.Denetle(b, simdi, g.kabulDurumu(), g.ayar.Surum)
		if err != nil {
			return reddet(fmt.Errorf("%w: %v", ErrDogrulanamadi, err))
		}
		if karar == bildirim.KararGuncel {
			g.kabulYaz(b.Sira)
			_ = g.fs.Sil(yeni)
			return s, ErrAyniSurum
		}
		dosya, ok := b.Dosyalar[g.ayar.Platform]
		if !ok {
			return reddet(fmt.Errorf("%w: %v (%s)", ErrDogrulanamadi, bildirim.ErrPlatformYok, g.ayar.Platform))
		}
		if dosya.Boyut != d.Boyut || dosya.Sha256 != d.Sha256 {
			return reddet(fmt.Errorf("%w: ikili imzalı bildirimdekiyle tutmuyor (SHA-256 %s, beklenen %s)", ErrDogrulanamadi, d.Sha256, dosya.Sha256))
		}
		if iddiaSurum != "" && iddiaSurum != b.Surum {
			return reddet(fmt.Errorf("%w: ikili sürümünü %s bildiriyor, bildirim %s", ErrDogrulanamadi, iddiaSurum, b.Surum))
		}
		hedef, sira = b.Surum, b.Sira
		s.HedefSurum, s.Sira = b.Surum, b.Sira
		yaz("yerinde güncelleme: ikili imzalı bildirimle doğrulandı (%s, sıra %d)", b.Surum, b.Sira)
	case surum.Gelistirme(g.ayar.Surum) && iddiaSurum != "" && iddiaSurum != g.ayar.Surum:
		hedef = iddiaSurum
		s.HedefSurum = iddiaSurum
		yaz("UYARI: yerinde güncelleme imzasız ikiliyle (%s): kurulu sürüm %s bir geliştirme sürümü (bildirim: %v)", iddiaSurum, g.ayar.Surum, verr)
	case iddiaSurum == g.ayar.Surum:
		_ = g.fs.Sil(yeni)
		return s, ErrAyniSurum
	default:
		return reddet(fmt.Errorf("%w: %v", ErrDogrulanamadi, verr))
	}
	s = g.bosBekleUygula(ctx, s, hedef, sira, yeni, KaynakKurulum, g.ayar.YerelBosBekleme, yaz)
	switch s.Durum {
	case protokol.GuncellemeUygulaniyor:
		return s, nil
	case protokol.GuncellemeErtelendi:
		return s, ErrMesgul
	}
	return s, errors.New(s.Ileti)
}
