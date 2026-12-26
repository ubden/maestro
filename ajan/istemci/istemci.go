package istemci

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"log"
	"math/rand/v2"
	"net/http"
	"os"
	"path/filepath"
	"sync"
	"sync/atomic"
	"time"

	"github.com/coder/websocket"

	"github.com/ubden/maestro/ajan/tv"
	"github.com/ubden/maestro/protokol"
)

const (
	enKisaBekleme   = 1 * time.Second
	enUzunBekleme   = 60 * time.Second
	baglanmaSuresi  = 30 * time.Second
	hosgeldinSuresi = 15 * time.Second
	yazmaSuresi     = 10 * time.Second
	vedaSuresi      = 3 * time.Second
)

// Ayar, ajanin calisma ayarlaridir.
type Ayar struct {
	// VeriDizini, ajan.json dosyasinin klasorudur.
	VeriDizini string
	// Surum, merhaba mesajinda bildirilir.
	Surum string
	// Gunluk, Turkce gunluk satirlarinin yazildigi yerdir (varsayilan stderr).
	Gunluk *log.Logger
	// HTTP, WebSocket el sikismasinda kullanilir (varsayilan standart istemci).
	HTTP *http.Client
	// Claude, claude ikilisinin yoludur; bossa PATH'te ve bilinen kurulum
	// yerlerinde (~/.local/bin, npm) aranir.
	Claude string
	// AktarimHTTP, S3 aktarimlarinin HTTP istemcisidir (varsayilan: toplam
	// zaman asimi yok, vekil ortamdan).
	AktarimHTTP *http.Client
	// Klasorler, masaustu, belgeler ve indirilenler icin elle verilen
	// klasorlerdir (sinama icin); verilmeyen kok isletim sisteminden cozulur.
	Klasorler map[string]string
	// Acici, dosya_indir'de ac:true ise dosyayi acar (varsayilan isletim
	// sisteminin yolu; sinamada degistirilir).
	Acici func(yol string) error

	// --- Asama 3 (servis ve oturum parcasi). Hepsi bos birakilirsa ajan
	// konsol kipinde eskisi gibi calisir. ---

	// Yonlendir, gorevin bu surecte degil baska bir yerde (oturum parcasi)
	// yurutulmesini saglar: (y, true) donerse gorev y ile yurutulur; false
	// donerse yerel yurutucu kullanilir. Zaman asimi, iptal ve cikti akisi
	// her iki durumda da ayni koddan (gorevAl) gecer.
	Yonlendir func(tur string, arg json.RawMessage) (Yurutucu, bool)
	// BilgiDuzenle, merkeze bildirilen bilgiyi (yetenekler, oturumlar, kilit)
	// gondermeden once duzenler. Bilginin kopyasi verilir.
	BilgiDuzenle func(*protokol.Bilgi)
	// NabizDuzenle (bos olabilir; 0.7.23), her nabizdan once yuke ek alan
	// koyar (Windows servisi: son kullanici girdisi). Kisa surmeli.
	NabizDuzenle func(*protokol.NabizYuku)
	// DurumDegisti, baglanti ya da gorev durumu degisince cagrilir (tepsi ve
	// durum borusu icin). Kisa surmeli; bloklamamali.
	DurumDegisti func()
	// OturumIsleri, yalniz kullanici oturumunda anlamli gorevleri (kilitle)
	// acar. Oturum parcasi true verir; servis ve konsol kipi vermez.
	OturumIsleri bool
	// Kilitle, kilitle gorevinin yaptigi istir (varsayilan: Windows'ta
	// LockWorkStation). Sinamada kaydeden sahtesi verilir.
	Kilitle func() error
	// OturumGorevleri (Asama 9), yalniz kullanici oturumunda anlamli ek
	// gorevlerdir (ekran_goruntusu, pencereler, pencere, fare, klavye,
	// kisayol; ajan/kumanda). Yalniz OturumIsleri acikken yurutulur ve
	// yetenekleri (protokol.GerekenYetenek) bildirilir.
	OturumGorevleri map[string]Yurutucu
	// SurecKullanicisi, Linux servisinde kabuk ve claude sureclerinin hangi
	// kullanici olarak calisacagidir (nil: ajanin kendi kullanicisi).
	SurecKullanicisi *SurecKullanicisi

	// --- Asama 4 (kendini guncelleme). Bos birakilirsa guncelle gorevi
	// "desteklenmiyor" doner, guncelleme_var yok sayilir. ---

	// Baglaninca, her hosgeldin'den sonra (ayri bir goroutine'de) cagrilir.
	Baglaninca func()
	// GuncellemeIpucu, merkezden guncelleme_var gelince cagrilir (bloklamamali).
	GuncellemeIpucu func(*protokol.GuncellemeVar)
	// GuncelleGorevi, guncelle gorevinin yurutucusudur.
	GuncelleGorevi Yurutucu
	// GuncellemeBilgisi, merkeze bildirilen bilgi.guncelleme alanini verir.
	GuncellemeBilgisi func() *protokol.GuncellemeBilgisi

	// --- Asama 7.3 (masa tuneli) ---

	// MasaKapali, masa bileti istemeyi kapatir (ajan ayari "masa"; varsayilan
	// acik). Kapaliyken MasaBiletIste merkeze sormadan ErrMasaKapali doner.
	MasaKapali bool

	// IzinDegisti (bos olabilir), merkezden izinler cercevesi
	// gelince (her hosgeldin'den sonra ve sahibi degistirince) cagrilir.
	// Kisa surmeli; bloklamamali.
	IzinDegisti func(protokol.AjanIzinleri)

	// --- Asama 10 (agdaki cihazlar: televizyon, ADB) ---

	// TvKapali, tv gorevlerini ve "tv" yetenegini kapatir (ortam
	// MAESTRO_TV_KAPALI=1 de kapatir). Oturum parcasi tv yurutmez.
	TvKapali bool
	// TvAyar, tv yurutucusunun ayarini kurulmadan once degistirir (sinama:
	// sahte ag kartlari, port, tarama adaylari).
	TvAyar func(*tv.Ayar)
}

// SonGorev, ajanin bitirdigi son gorevin ozetidir.
type SonGorev struct {
	Tur   string    `json:"tur"`
	Kod   int       `json:"kod"`
	Hata  string    `json:"hata,omitempty"`
	Bitis time.Time `json:"bitis"`
}

// Durum, ajanin o anki baglanti durumudur (belirtec icermez).
type Durum struct {
	Bagli       bool      `json:"bagli"`
	AjanID      string    `json:"ajan_id,omitempty"`
	Ad          string    `json:"ad,omitempty"`
	Merkez      string    `json:"merkez,omitempty"`
	SunucuSurum string    `json:"sunucu_surum,omitempty"`
	Gorevler    int       `json:"gorevler"`
	SonGorev    *SonGorev `json:"son_gorev,omitempty"`
	// Ayrildi, ajanin veda edip yeniden baglanmayi bekledigini soyler.
	Ayrildi string `json:"ayrildi,omitempty"`
}

// Istemci, merkeze bagli kalan ajandir.
type Istemci struct {
	ayar   Ayar
	gunluk *log.Logger
	bagli  atomic.Bool
	// kabulKapali, guncelleme sirasinda yeni gorev kabulunu kapatir.
	kabulKapali atomic.Bool
	// masaSayac, masa_bilet_iste istek kimliklerinin sayacidir.
	masaSayac atomic.Uint64
	// izinler, merkezin bildirdigi son izinlerdir (nil: henuz
	// gelmedi ya da eski merkez). Yeniden baglaninca merkez yeniden yollar.
	izinler atomic.Pointer[protokol.AjanIzinleri]

	mu          sync.Mutex
	etkin       *oturum // hosgeldin alinmis o anki oturum
	durum       Durum
	tabanBilgi  *protokol.Bilgi // son merhaba'daki duzenlenmemis bilgi
	ayrilma     chan struct{}   // nil degilse veda edildi; kapaninca yeniden baglanilir
	ayrilmaSonu time.Time       // sifir degilse en gec bu anda yeniden baglanilir

	// Asama 10: tv yurutucusu (ilk tv gorevinde kurulur).
	tvBir sync.Once
	tv    *tv.TV

	// kayitBir, gorev surecleri kaydini (Linux) bir kez kurar ve onceki
	// calismadan sahipsiz kalan gorev sureclerini supurur.
	kayitBir sync.Once
	kayit    *surecKaydi
}

// gorevKaydi, gorev sureclerinin kaydidir (yalniz Linux ve VeriDizini
// verildiyse; yoksa nil). Ilk cagrida (Calistir'in basinda, gorev almadan
// once) ajanin sert olumunden kalan eski gorev surecleri oldurulur.
func (i *Istemci) gorevKaydi() *surecKaydi {
	i.kayitBir.Do(func() {
		if i.ayar.VeriDizini == "" {
			return
		}
		k := yeniSurecKaydi(filepath.Join(i.ayar.VeriDizini, "gorev-surecleri"))
		if k == nil {
			return
		}
		if n, err := k.supur(); err != nil {
			i.gunluk.Printf("sahipsiz görev süreçleri taranamadı: %v", err)
		} else if n > 0 {
			i.gunluk.Printf("önceki çalışmadan sahipsiz kalan %d görev süreci sonlandırıldı", n)
		}
		i.kayit = k
	})
	return i.kayit
}

// Yeni, ajani kurar.
func Yeni(a Ayar) *Istemci {
	if a.Gunluk == nil {
		a.Gunluk = log.New(os.Stderr, "maestro-ajan-istemci: ", log.LstdFlags)
	}
	if a.Surum == "" {
		a.Surum = "gelistirme"
	}
	return &Istemci{ayar: a, gunluk: a.Gunluk}
}

// Bagli, ajanin o anda merkeze bagli olup olmadigini soyler.
func (i *Istemci) Bagli() bool { return i.bagli.Load() }

// MerkezAdresi, kimlikteki merkez taban adresidir (Calistir kimligi okuduktan
// sonra dolu; ornek https://maestro.ornek.com/pwa/ajan).
func (i *Istemci) MerkezAdresi() string {
	i.mu.Lock()
	defer i.mu.Unlock()
	return i.durum.Merkez
}

// Durum, ajanin o anki durumunun kopyasini dondurur.
func (i *Istemci) Durum() Durum {
	i.mu.Lock()
	defer i.mu.Unlock()
	d := i.durum
	d.Bagli = i.bagli.Load()
	if d.SonGorev != nil {
		s := *d.SonGorev
		d.SonGorev = &s
	}
	return d
}

// durumDegisti, DurumDegisti geri cagrisini (varsa) yapar.
func (i *Istemci) durumDegisti() {
	if f := i.ayar.DurumDegisti; f != nil {
		f()
	}
}

// bekleme, n. basarisiz denemeden sonraki bekleme suresidir: 1 sn'den 60
// sn'ye ustel, +-%20 sapmali.
func bekleme(deneme int) time.Duration {
	sure := enKisaBekleme
	for n := 0; n < deneme && sure < enUzunBekleme; n++ {
		sure *= 2
	}
	if sure > enUzunBekleme {
		sure = enUzunBekleme
	}
	sapma := 0.8 + 0.4*rand.Float64()
	return time.Duration(float64(sure) * sapma)
}

// Calistir, baglanti dongusunu yurutur: baglanir, koparsa yeniden dener.
// Yalniz baglam iptal edilince (ctx.Err()), kimlik yoksa (ErrKayitsiz) ya da
// merkez kimligi iptal etmisse (ErrIptal) doner.
func (i *Istemci) Calistir(ctx context.Context) error {
	k, err := KimlikOku(i.ayar.VeriDizini)
	if err != nil {
		return err
	}
	if k.Durum == protokol.DurumIptal {
		return ErrIptal
	}
	i.mu.Lock()
	i.durum.AjanID, i.durum.Ad, i.durum.Merkez = k.AjanID, k.Ad, k.Merkez
	i.mu.Unlock()
	i.gunluk.Printf("başlıyor: %s (%s), merkez %s", k.AjanID, k.Ad, k.Merkez)
	if k.yukseltildi {
		i.gunluk.Printf("kimlik dosyasındaki http merkez adresi https'e yükseltildi (uzak merkeze düz http ile bağlanılmaz)")
	}
	i.gorevKaydi() // gorev almadan once: sahipsiz eski gorev surecleri (Linux)
	deneme := 0
	for {
		if err := i.ayrilmaBekle(ctx); err != nil {
			return err
		}
		sonuc, err := i.oturum(ctx, k)
		i.bagli.Store(false)
		i.durumDegisti()
		if ctx.Err() != nil {
			return ctx.Err()
		}
		if errors.Is(err, ErrIptal) {
			// Kimlik dosyasi silinmez; durum "iptal" olarak yazilir.
			k.Durum = protokol.DurumIptal
			if yazErr := KimlikYaz(i.ayar.VeriDizini, k); yazErr != nil {
				i.gunluk.Printf("iptal durumu kimlik dosyasına yazılamadı: %v", yazErr)
			}
			i.gunluk.Printf("merkez bu ajanın kimliğini iptal etmiş; yeniden denenmeyecek")
			return ErrIptal
		}
		if i.ayrildiMi() {
			// Veda edildi: bekleme ayrilmaBekle'de yapilir, hata sayilmaz.
			deneme = 0
			continue
		}
		// Duzgun kurulmus bir oturumdan sonra bekleme sifirlanir. Yerine baska
		// baglanti gectiyse sifirlanmaz: ayni kimligi tasiyan iki ajan
		// birbirini surekli dusurmesin.
		if sonuc.kuruldu && !sonuc.yerineGecildi {
			deneme = 0
		}
		sure := bekleme(deneme)
		deneme++
		if err != nil {
			i.gunluk.Printf("bağlantı yok (%v); %.1f sn sonra yeniden denenecek", err, sure.Seconds())
		}
		select {
		case <-ctx.Done():
			return ctx.Err()
		case <-time.After(sure):
		}
	}
}

// ayrildiMi, ajanin veda edip beklemede olup olmadigini soyler.
func (i *Istemci) ayrildiMi() bool {
	i.mu.Lock()
	defer i.mu.Unlock()
	return i.ayrilma != nil
}

// ayrilmaBekle, veda edildiyse Surdur cagrilana, sure dolana ya da baglam
// iptal edilene dek bekler.
func (i *Istemci) ayrilmaBekle(ctx context.Context) error {
	i.mu.Lock()
	k, son := i.ayrilma, i.ayrilmaSonu
	i.mu.Unlock()
	if k == nil {
		return nil
	}
	var zaman <-chan time.Time
	if !son.IsZero() {
		t := time.NewTimer(time.Until(son))
		defer t.Stop()
		zaman = t.C
	}
	select {
	case <-ctx.Done():
		return ctx.Err()
	case <-k:
	case <-zaman:
		i.gunluk.Printf("ayrılma süresi doldu; yeniden bağlanılıyor")
	}
	i.mu.Lock()
	if i.ayrilma == k {
		i.ayrilma = nil
		i.ayrilmaSonu = time.Time{}
		i.durum.Ayrildi = ""
	}
	i.mu.Unlock()
	return nil
}

// Veda, merkeze duzgun ayrilis bildirir (neden: protokol.Veda* sabitleri),
// baglantiyi kapatir ve yeniden baglanmayi durdurur. sure sifirsa ajan
// Surdur cagrilana (ya da baglam iptal edilene) dek baglanmaz; degilse en
// gec sure sonunda yeniden baglanir (uyku istegi geri cevrilirse diye).
// Baglanti yoksa yalniz yeniden baglanma durdurulur. Gonderim en cok 3 sn
// bekler; sonucunu dondurur.
func (i *Istemci) Veda(neden string, sure time.Duration) error {
	i.mu.Lock()
	if i.ayrilma == nil {
		i.ayrilma = make(chan struct{})
	}
	i.ayrilmaSonu = time.Time{}
	if sure > 0 {
		i.ayrilmaSonu = time.Now().Add(sure)
	}
	i.durum.Ayrildi = neden
	o := i.etkin
	i.mu.Unlock()
	if o == nil {
		return errors.New("merkeze bağlı değil; veda gönderilmedi")
	}
	err := o.yazSureli(&protokol.Veda{Neden: neden}, vedaSuresi)
	if err != nil {
		i.gunluk.Printf("veda gönderilemedi (%s): %v", neden, err)
	} else {
		i.gunluk.Printf("merkeze veda edildi (%s)", neden)
	}
	// Normal kapanis el sikismasi en cok 2 sn beklenir (kapanista zaman
	// dar); sonra baglanti kesilir. Merkez veda aldigi icin kopusu
	// beklenmedik saymaz.
	kapandi := make(chan struct{})
	go func() {
		_ = o.c.Close(websocket.StatusNormalClosure, neden)
		close(kapandi)
	}()
	select {
	case <-kapandi:
	case <-time.After(2 * time.Second):
	}
	o.iptal()
	return err
}

// Surdur, Veda ile durdurulan yeniden baglanmayi hemen baslatir.
func (i *Istemci) Surdur() {
	i.mu.Lock()
	defer i.mu.Unlock()
	if i.ayrilma != nil {
		close(i.ayrilma)
		i.ayrilma = nil
		i.ayrilmaSonu = time.Time{}
		i.durum.Ayrildi = ""
	}
}

// BilgiGonder, bilgiyi (BilgiDuzenle uygulanmis olarak) yeniden merkeze
// bildirir. Bagli degilse bir sey yapmaz; bilgi bir sonraki merhaba ile gider.
func (i *Istemci) BilgiGonder() error {
	i.mu.Lock()
	o, taban := i.etkin, i.tabanBilgi
	i.mu.Unlock()
	if o == nil || taban == nil {
		return nil
	}
	return o.yaz(&protokol.BilgiMesaji{Bilgi: i.bilgiDuzenle(*taban)})
}

// bilgiDuzenle, BilgiDuzenle'yi bilginin derin olmayan kopyasina uygular;
// dilimler kopyalanir ki taban bilgi degismesin.
func (i *Istemci) bilgiDuzenle(b protokol.Bilgi) protokol.Bilgi {
	b.Yetenekler = append([]string(nil), b.Yetenekler...)
	b.Ag = append([]protokol.AgArayuzu(nil), b.Ag...)
	if b.Ag == nil {
		b.Ag = []protokol.AgArayuzu{}
	}
	if f := i.ayar.GuncellemeBilgisi; f != nil {
		b.Guncelleme = f()
	}
	if f := i.ayar.BilgiDuzenle; f != nil {
		f(&b)
	}
	return b
}

type oturumSonucu struct {
	kuruldu       bool // hosgeldin alindi
	yerineGecildi bool // merkez baglantiyi "yerine_gecildi" ile kapatti
}

// oturum, tek bir WebSocket baglantisinin omrudur.
type oturum struct {
	ist   *Istemci
	c     *websocket.Conn
	ctx   context.Context
	iptal context.CancelFunc

	sonAlinan atomic.Int64 // UnixNano; cerceve ya da ping
	sessiz    atomic.Bool  // merkezden 3 aralik boyunca ses gelmedi

	mu        sync.Mutex
	gorevler  map[string]context.CancelCauseFunc
	turler    map[string]string // gorev kimligi -> tur (suren gorevler)
	sinirDisi map[string]bool   // es zamanli gorev sinirina sayilmayan suren gorevler
	bekleyen  sync.WaitGroup
	// masaBekleyen, yanit bekleyen masa_bilet_iste istekleridir (istek kimligine gore).
	masaBekleyen map[string]chan *protokol.MasaBilet
	// firlatBekleyen (Asama 13.8), yanit bekleyen firlat_hedefler_iste ve
	// firlat_iste istekleridir (istek kimligine gore).
	firlatBekleyen map[string]chan protokol.Mesaj
}

func (i *Istemci) oturum(ctx context.Context, k *Kimlik) (oturumSonucu, error) {
	var sonuc oturumSonucu
	u, err := protokol.MerkezAdresi(k.Merkez)
	if err != nil {
		return sonuc, err
	}
	baslik := http.Header{}
	baslik.Set("Authorization", "Bearer "+k.Belirtec)
	baslik.Set(protokol.BaslikAjan, k.AjanID)

	o := &oturum{ist: i, gorevler: map[string]context.CancelCauseFunc{}, turler: map[string]string{}}
	o.sonAlinan.Store(time.Now().UnixNano())
	// Bilgi baglanmadan once toplanir (uyanma tanilamasi birkac yuz ms surebilir).
	taban := i.bilgi()
	bilgi := i.bilgiDuzenle(taban)

	baglanCtx, baglanIptal := context.WithTimeout(ctx, baglanmaSuresi)
	c, yanit, err := websocket.Dial(baglanCtx, u.String()+"/ws", &websocket.DialOptions{
		HTTPClient: merkezIstemcisi(i.ayar.HTTP),
		HTTPHeader: baslik,
		OnPingReceived: func(context.Context, []byte) bool {
			o.sonAlinan.Store(time.Now().UnixNano())
			return true
		},
	})
	baglanIptal()
	if err != nil {
		if yanit != nil {
			switch yanit.StatusCode {
			case http.StatusForbidden:
				var hy protokol.HataYaniti
				if yanit.Body != nil {
					ham, _ := io.ReadAll(io.LimitReader(yanit.Body, 4096))
					_ = json.Unmarshal(ham, &hy)
				}
				if hy.Hata == protokol.HataIptal {
					return sonuc, ErrIptal
				}
				return sonuc, errors.New("merkez bağlantıyı reddetti (HTTP 403)")
			case http.StatusUnauthorized:
				return sonuc, errors.New("merkez kimliği tanımadı (HTTP 401)")
			}
			return sonuc, fmt.Errorf("merkez el sıkışmayı reddetti (HTTP %d)", yanit.StatusCode)
		}
		return sonuc, fmt.Errorf("merkeze ulaşılamadı: %w", err)
	}
	defer c.CloseNow()
	c.SetReadLimit(protokol.EnBuyukCerceve)

	o.c = c
	o.ctx, o.iptal = context.WithCancel(ctx)
	defer o.gorevleriDurdur()
	defer o.iptal()

	if err := o.yaz(&protokol.Merhaba{Surum: i.ayar.Surum, Protokol: protokol.ProtokolSurumu, Bilgi: bilgi}); err != nil {
		return sonuc, fmt.Errorf("merhaba gönderilemedi: %w", err)
	}
	hosgeldin, err := o.hosgeldinBekle()
	if err != nil {
		return sonuc, o.kapanisHatasi(err, &sonuc)
	}
	sonuc.kuruldu = true
	nabiz := time.Duration(hosgeldin.NabizSn) * time.Second
	if nabiz <= 0 {
		nabiz = protokol.VarsayilanNabizSn * time.Second
	}
	if hosgeldin.Ad != "" && hosgeldin.Ad != k.Ad {
		// Ad merkezde degismis; kimlik dosyasi guncel kalsin.
		k.Ad = hosgeldin.Ad
		if err := KimlikYaz(i.ayar.VeriDizini, k); err != nil {
			i.gunluk.Printf("yeni ad kimlik dosyasına yazılamadı: %v", err)
		}
	}
	i.gunluk.Printf("merkeze bağlandı: %s (%s), merkez sürümü %s, nabız %d sn", hosgeldin.AjanID, hosgeldin.Ad, hosgeldin.SunucuSurum, hosgeldin.NabizSn)
	i.mu.Lock()
	if i.ayrilma != nil {
		// Baglanirken veda edildi: bu baglanti hic kullanilmaz.
		i.mu.Unlock()
		_ = o.yazSureli(&protokol.Veda{Neden: i.Durum().Ayrildi}, vedaSuresi)
		_ = c.Close(websocket.StatusNormalClosure, "veda")
		return sonuc, nil
	}
	i.etkin = o
	i.tabanBilgi = &taban
	i.durum.Ad, i.durum.SunucuSurum = hosgeldin.Ad, hosgeldin.SunucuSurum
	i.mu.Unlock()
	defer func() {
		i.mu.Lock()
		if i.etkin == o {
			i.etkin = nil
		}
		i.mu.Unlock()
	}()
	i.bagli.Store(true)
	i.durumDegisti()
	o.sonAlinan.Store(time.Now().UnixNano())

	go o.nabizDongusu(nabiz)
	if f := i.ayar.Baglaninca; f != nil {
		go f()
	}

	for {
		tur, veri, err := c.Read(o.ctx)
		if err != nil {
			return sonuc, o.kapanisHatasi(err, &sonuc)
		}
		o.sonAlinan.Store(time.Now().UnixNano())
		if tur != websocket.MessageText {
			continue
		}
		mesaj, err := protokol.Coz(veri)
		if err != nil {
			continue // bilinmeyen tur yok sayilir (ileri uyum)
		}
		switch v := mesaj.(type) {
		case *protokol.GorevMesaji:
			o.gorevAl(v)
		case *protokol.IptalMesaji:
			o.gorevIptal(v.Gorev)
		case *protokol.GuncellemeVar:
			if f := i.ayar.GuncellemeIpucu; f != nil {
				f(v)
			}
		case *protokol.MasaBilet:
			o.masaYanitAl(v)
		case *protokol.FirlatHedefler:
			o.firlatYanitAl(v.Istek, v)
		case *protokol.FirlatSonuc:
			o.firlatYanitAl(v.Istek, v)
		case *protokol.Izinler:
			i.izinAl(v.AjanIzinleri)
		}
	}
}

// kapanisHatasi, okuma hatasini anlamlandirir.
func (o *oturum) kapanisHatasi(err error, sonuc *oturumSonucu) error {
	switch websocket.CloseStatus(err) {
	case protokol.KapanisYerineGecildi:
		sonuc.yerineGecildi = true
		return errors.New("aynı kimlikle başka bir bağlantı kuruldu")
	case protokol.KapanisIptal:
		return ErrIptal
	}
	if o.sessiz.Load() {
		return errors.New("merkezden uzun süredir ses yok")
	}
	return fmt.Errorf("bağlantı koptu: %w", err)
}

func (o *oturum) hosgeldinBekle() (*protokol.Hosgeldin, error) {
	ctx, iptal := context.WithTimeout(o.ctx, hosgeldinSuresi)
	defer iptal()
	for {
		tur, veri, err := o.c.Read(ctx)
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
		if h, ok := mesaj.(*protokol.Hosgeldin); ok {
			return h, nil
		}
	}
}

// nabizDongusu, her aralikta nabiz yollar; 3 aralik boyunca merkezden hicbir
// sey (cerceve ya da ping) gelmediyse baglantiyi keser ki yeniden baglanilsin.
func (o *oturum) nabizDongusu(aralik time.Duration) {
	t := time.NewTicker(aralik)
	defer t.Stop()
	for {
		select {
		case <-o.ctx.Done():
			return
		case <-t.C:
		}
		if time.Since(time.Unix(0, o.sonAlinan.Load())) > 3*aralik {
			o.sessiz.Store(true)
			o.c.CloseNow()
			o.iptal()
			return
		}
		o.mu.Lock()
		n := len(o.gorevler)
		o.mu.Unlock()
		yuk := &protokol.NabizYuku{GorevSayisi: n}
		if f := o.ist.ayar.NabizDuzenle; f != nil {
			f(yuk)
		}
		if err := o.yaz(&protokol.Nabiz{Yuk: yuk}); err != nil {
			return
		}
	}
}

// yaz, cerceveyi merkeze yollar.
func (o *oturum) yaz(m protokol.Mesaj) error {
	return o.yazSureli(m, yazmaSuresi)
}

// yazSureli, cerceveyi en cok sure bekleyerek yollar.
func (o *oturum) yazSureli(m protokol.Mesaj, sure time.Duration) error {
	veri, err := protokol.Kodla(m)
	if err != nil {
		return err
	}
	ust := o.ctx
	if ust == nil {
		ust = context.Background()
	}
	ctx, iptal := context.WithTimeout(ust, sure)
	defer iptal()
	return o.c.Write(ctx, websocket.MessageText, veri)
}

// gorevleriDurdur, oturum biterken suren gorevleri oldurur ve bitmelerini bekler.
func (o *oturum) gorevleriDurdur() {
	o.mu.Lock()
	for _, iptal := range o.gorevler {
		iptal(errOturumBitti)
	}
	o.mu.Unlock()
	o.bekleyen.Wait()
}
