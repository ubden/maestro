// Paket merkez, ajanlarin baglandigi merkezi (hub) uygular: eslestirme
// koduyla kayit, belirtecli WebSocket, kalp atisi, gorev yonlendirme ve
// yalniz geri dongu adresinden erisilen yerel yonetim API'si.
package merkez

import (
	"crypto/rand"
	"encoding/base64"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"log"
	"net"
	"net/http"
	"net/netip"
	"os"
	"path/filepath"
	"regexp"
	"runtime"
	"strings"
	"sync"
	"time"

	"github.com/ubden/maestro/protokol"
	"github.com/ubden/maestro/sunucu/s3"
	"github.com/ubden/maestro/surum"
	"github.com/ubden/maestro/surum/bildirim"
)

// Dosya adlari (veri klasoru icinde).
const (
	AjanlarDosyasi      = "ajanlar.json"
	YerelAnahtarDosyasi = "yerel-anahtar"
	GorevlerKlasoru     = "gorevler"
	AktarimlarDosyasi   = "aktarimlar.json"
)

const (
	kayitSiniri      = 10  // IP basina dakikada
	kayitHataSiniri  = 600 // butun adreslerden dakikada gecersiz kod
	kayitOkumaSuresi = 15 * time.Second
	bilgiAraligi     = time.Second // ajan basina bilgi yazimlari arasi en az sure
	saklananGorev    = 200
	enBuyukCikti     = 1 << 20 // gorev basina saklanan cikti
	kayitGovdeSiniri = 64 << 10
	yerelGovdeSiniri = 2 << 20
	merhabaBekleme   = 10 * time.Second
	yazmaZamanAsimi  = 10 * time.Second
	gorevEkSure      = 15 * time.Second // ajan zaman asimini bildirmezse merkezin bekledigi ek sure
	olayCanliTutma   = 15 * time.Second
	enCokZamanAsimi  = protokol.EnCokZamanAsimiSn
)

// VarsayilanIstemciIPBasligi, Cloudflare tunelinin istemci adresini yazdigi
// basliktir.
const VarsayilanIstemciIPBasligi = "Cf-Connecting-Ip"

var baslikAdi = regexp.MustCompile(`^[A-Za-z0-9-]*$`)

// Ayar, merkezin calisma ayarlaridir.
type Ayar struct {
	// VeriDizini, ajanlar.json, yerel-anahtar ve gorevler/ klasorunun yeridir.
	VeriDizini string
	// Surum, /saglik ve hosgeldin mesajinda bildirilen surumdur.
	Surum string
	// NabizAraligi, ajanlardan beklenen nabiz araligidir (varsayilan 20 sn).
	// Ajana saniyeye yuvarlanarak bildirilir; sinamalarda kisaltilabilir.
	NabizAraligi time.Duration
	// IstemciIPBasligi, hiz siniri icin istemcinin adresini tasiyan ve onde
	// duran vekilin KENDISININ yazdigi basliktir (sunucu varsayilani
	// VarsayilanIstemciIPBasligi). Bossa baglantinin karsi ucu sayilir: vekil
	// yoksa istemci basligi uydurup siniri asabilir. Deger tek adres olmali;
	// adres listesi (X-Forwarded-For zinciri) okunmaz.
	IstemciIPBasligi string
	// KonsolAdres, merkezin disaridan gorunen alan adlaridir (virgullu;
	// MAESTRO_KONSOL_ADRES). Ilki kurulum betiklerine merkez adresi olarak
	// yazilir; bossa betikler --merkez ister. Istegin Host basligindan
	// turetilmez: yoksa istekle betige metin sokulabilirdi.
	KonsolAdres string
	// KayitOkumaSuresi, /kayit isteginin govdesini okuma suresidir (0: 15 sn).
	KayitOkumaSuresi time.Duration
	// Gunluk, Turkce gunluk satirlarinin yazildigi yerdir (varsayilan stderr).
	Gunluk *log.Logger
	// Simdi, saat kaynagidir (sinama icin degistirilebilir).
	Simdi func() time.Time

	// S3, dosya aktarimi icin nesne deposudur; nil ise dosya islemleri
	// "s3_yok" doner, merkezin geri kalani calisir.
	S3 *s3.Istemci
	// AktarimHTTP, merkezin kendi diskinden S3'e yukleme ve S3'ten indirme
	// icin HTTP istemcisidir (varsayilan: vekilsiz, toplam zaman asimi yok).
	AktarimHTTP *http.Client
	// TekParcaSiniri, tek PUT ile yuklenen en buyuk dosyadir (varsayilan 64 MiB).
	TekParcaSiniri int64
	// ParcaBoyutu, cok parcali yuklemenin parca boyutudur; 0 ise boyuta gore
	// secilir (en az 16 MiB, en cok 1000 parca). Sinamada kucultulur.
	ParcaBoyutu int64
	// URLOmru, hazir imzali adreslerin omrudur (varsayilan 30 dakika).
	URLOmru time.Duration
	// AktarimOmru, aktarim nesnesinin temizlikte silinmeden once kalacagi
	// suredir (varsayilan 24 saat).
	AktarimOmru time.Duration
	// TemizlikAraligi, eski nesnelerin kendiliginden silinme araligidir
	// (varsayilan 1 saat; eksi deger kapatir).
	TemizlikAraligi time.Duration

	// KopmaSuresi, veda etmeden kopan ajanin ajan_beklenmedik_koptu
	// sayilmadan once donmesi beklenen suredir (0: 3 dakika, eksi: kapali).
	KopmaSuresi time.Duration
	// KopmaKancasi, ajan_beklenmedik_koptu olayinda calistirilan komuttur
	// (bos: yok). Ajan bilgileri ortam degiskeni olarak verilir.
	KopmaKancasi string
	// Zamanlayici, bekleme sayaclarini kurar (sinamada sahte saat; varsayilan
	// time.AfterFunc). Donen islev sayaci durdurur.
	Zamanlayici func(time.Duration, func()) func() bool
	// KancaCalistirici, kancayi calistirir (sinamada kaydeden sahte; varsayilan kabuk).
	KancaCalistirici func(komut string, ortam []string)

	// --- Asama 4: surum dagitimi ---

	// SurumOnek, S3'te surum nesnelerinin onekidir (varsayilan "surumler/");
	// guncel bildirim <onek>guncel/bildirim.json(.imza), ikililer
	// <onek><surum>/<ad>.
	SurumOnek string
	// SurumOnbellek, S3'ten alinan bildirimin bellekte tutulma suresidir
	// (varsayilan 1 dakika).
	SurumOnbellek time.Duration
	// SurumYoklama, guncel bildirimin arka planda yoklanma araligidir
	// (varsayilan 5 dakika; eksi kapatir). Sira degisince bagli ajanlara
	// guncelleme_var ipucu gider.
	SurumYoklama time.Duration
	// IndirOmru, /indir yonlendirmesindeki hazir imzali adresin omrudur
	// (varsayilan 5 dakika).
	IndirOmru time.Duration
	// SurumAnahtarlari, bildirimi dogrulayan acik anahtarlardir (nil:
	// surum.GuvenilenAnahtarlar(Surum); sinamada degistirilir).
	SurumAnahtarlari []surum.Anahtar

	// --- Asama 7.3: masa tuneli (varsayilan kapali) ---

	// MasaPanel, panelin taban adresidir (ornek http://127.0.0.1:8081).
	// Bossa masa tuneli kapalidir: /pwa/ajan/masa/* 404 doner, bilet
	// istekleri masa_yok alir.
	MasaPanel string
	// MasaPanelAnahtarDosyasi, panelin yerel anahtarinin dosyasidir (panel
	// X-Maestro-Yerel ile dogrular; ornek ~/maestro-panel/.yerel-anahtar).
	// Her istekte okunur; okunamazsa istek 502 alir.
	MasaPanelAnahtarDosyasi string
	// MasaIzinleri, panele iletilebilen yollarin listesidir (bos:
	// VarsayilanMasaIzinleri; bicim orada).
	MasaIzinleri string
	// MasaBiletOmru, masa biletinin omrudur (varsayilan 10 dakika).
	MasaBiletOmru time.Duration
	// MasaEnCokWS, ajan basina es zamanli masa WebSocket'i (varsayilan 4).
	MasaEnCokWS int
	// MasaIletiSiniri, masa WebSocket'inde tek iletinin en buyuk boyutu (varsayilan 1 MiB).
	MasaIletiSiniri int64
	// MasaBostaSure, veri iletisi gecmeyen masa WebSocket'inin kapanma suresi (varsayilan 5 dk).
	MasaBostaSure time.Duration
	// MasaNabiz, masa WebSocket'inin iki ucuna ping araligi (varsayilan 30 sn; eksi kapatir).
	MasaNabiz time.Duration
	// MasaDenetimAraligi, suresi dolan biletlerin denetlenme araligidir (varsayilan 1 sn).
	MasaDenetimAraligi time.Duration
	// MasaYanitSiniri, panelden tek yanitin en buyuk boyutu (varsayilan 64 MiB).
	MasaYanitSiniri int64
	// MasaGovdeSiniri, panele giden istek govdesinin en buyuk boyutu (varsayilan 1 MiB).
	MasaGovdeSiniri int64
	// MasaIstekSuresi, tek HTTP isteginin en uzun suresi (varsayilan 5 dk).
	MasaIstekSuresi time.Duration
	// MasaHTTP, panele giden HTTP istemcisidir (varsayilan: vekilsiz).
	MasaHTTP *http.Client

	// TvOtoOnayBekle (Asama 10): yetkili ajan televizyona
	// ulasamayinca merkezin ayni agdaki yetkisiz ajanla actirdigi izin
	// penceresinin istek icinde en cok ne kadar beklenecegidir (varsayilan
	// 20 sn; istek zaman asimi verilmisse en cok onun yarisi). Sure dolarsa
	// istek onay_bekleniyor ile doner, pencere arka planda
	// protokol.TvVarsayilanOnay boyunca acik kalir; kabul edilince ajan
	// yetkili listesine girer. Sinamada kisaltilir.
	TvOtoOnayBekle time.Duration
}

// VarsayilanVeriDizini, merkezin varsayilan veri klasorunu dondurur:
// Linux'ta ~/.local/share/maestro-merkez (XDG_DATA_HOME varsa onun alti),
// Windows'ta %LOCALAPPDATA%\maestro-merkez.
func VarsayilanVeriDizini() string {
	const ad = "maestro-merkez"
	if runtime.GOOS == "windows" {
		if d := os.Getenv("LOCALAPPDATA"); d != "" {
			return filepath.Join(d, ad)
		}
	}
	if d := os.Getenv("XDG_DATA_HOME"); d != "" && filepath.IsAbs(d) {
		return filepath.Join(d, ad)
	}
	ev, err := os.UserHomeDir()
	if err != nil {
		return ad
	}
	return filepath.Join(ev, ".local", "share", ad)
}

// Merkez, calisan merkezin durumudur.
type Merkez struct {
	ayar         Ayar
	gunluk       *log.Logger
	simdi        func() time.Time
	nabiz        time.Duration
	depo         *depo
	kodlar       *kodDeposu
	sinir        *hizSiniri
	kayitHatali  *hizSiniri // gecersiz kodlu kayitlarin toplami (tek anahtar "")
	yerelAnahtar string
	olaylar      *olayYayini
	isleyici     http.Handler
	aktarimlar   *aktarimDizini
	kopma        *kopmaIzleyici
	surum        *surumDeposu
	indirSinir   *hizSiniri
	surumSinir   *hizSiniri
	masa         *masaTuneli // nil: masa tuneli kapali
	kullanim     *kullanimGunlugu
	tvler        *tvDeposu // Asama 10: cihaz kaydi (cihazlar.json)
	// Asama 13.8: firlatma sinirlari ve kaynak ajan basina suren gonderim.
	firlatSinir      *hizSiniri
	firlatHedefSinir *hizSiniri
	firlatSuren      sync.Map
	// tvEslesmeSuren: seri no -> ajan adi; televizyonda merkezin actirdigi
	// izin penceresi beklenirken ayni televizyona ikinci pencere acilmaz.
	tvEslesmeSuren sync.Map
	// kaldiriliyor: ajan kimligi -> suren "kaldir ve iptal et";
	// ayni ajana ikinci kaldirma istegi beklemeden reddedilir.
	kaldiriliyor sync.Map

	mu          sync.Mutex
	baglantilar map[string]*baglanti
	gorevler    map[string]*gorev
	bitenSira   []string
	kapaniyor   bool           // mu ile korunur; sonra yeni WebSocket kabul edilmez
	wsGrup      sync.WaitGroup // suren WebSocket isleyicileri

	kapatBir sync.Once
	kapandi  chan struct{}

	sinamaBaglanirken func() // yalniz sinama: durum denetimi ile haritaya ekleme arasi
}

// Yeni, veri klasorunu hazirlar ve merkezi kurar.
func Yeni(ayar Ayar) (*Merkez, error) {
	if ayar.VeriDizini == "" {
		ayar.VeriDizini = VarsayilanVeriDizini()
	}
	if ayar.NabizAraligi <= 0 {
		ayar.NabizAraligi = protokol.VarsayilanNabizSn * time.Second
	}
	if ayar.Gunluk == nil {
		ayar.Gunluk = log.New(os.Stderr, "maestro-merkez: ", log.LstdFlags)
	}
	if ayar.Simdi == nil {
		ayar.Simdi = time.Now
	}
	if ayar.Surum == "" {
		ayar.Surum = "gelistirme"
	}
	if ayar.KayitOkumaSuresi <= 0 {
		ayar.KayitOkumaSuresi = kayitOkumaSuresi
	}
	ayar.IstemciIPBasligi = http.CanonicalHeaderKey(strings.TrimSpace(ayar.IstemciIPBasligi))
	if !baslikAdi.MatchString(ayar.IstemciIPBasligi) {
		return nil, fmt.Errorf("istemci IP başlığının adı geçersiz: %q", ayar.IstemciIPBasligi)
	}
	if ayar.TekParcaSiniri <= 0 {
		ayar.TekParcaSiniri = protokol.TekParcaSiniri
	}
	if ayar.URLOmru <= 0 {
		ayar.URLOmru = varsayilanURLOmru
	}
	if ayar.AktarimOmru <= 0 {
		ayar.AktarimOmru = varsayilanAktarimOmru
	}
	if ayar.TemizlikAraligi == 0 {
		ayar.TemizlikAraligi = varsayilanTemizlikAraligi
	}
	ayar.SurumOnek = surumOnekiDuzelt(ayar.SurumOnek)
	if ayar.SurumOnbellek <= 0 {
		ayar.SurumOnbellek = varsayilanSurumOnbellek
	}
	if ayar.SurumYoklama == 0 {
		ayar.SurumYoklama = varsayilanSurumYoklama
	}
	if ayar.IndirOmru <= 0 {
		ayar.IndirOmru = varsayilanIndirOmru
	}
	if ayar.AktarimHTTP == nil {
		tr := http.DefaultTransport.(*http.Transport).Clone()
		tr.Proxy = nil
		tr.ResponseHeaderTimeout = 2 * time.Minute
		ayar.AktarimHTTP = &http.Client{Transport: tr}
	}
	masa, err := masaKur(&ayar)
	if err != nil {
		return nil, err
	}
	if err := os.MkdirAll(filepath.Join(ayar.VeriDizini, GorevlerKlasoru), 0o700); err != nil {
		return nil, fmt.Errorf("veri klasoru olusturulamadi: %w", err)
	}
	d, err := depoAc(filepath.Join(ayar.VeriDizini, AjanlarDosyasi))
	if err != nil {
		return nil, err
	}
	anahtar, err := yerelAnahtarHazirla(filepath.Join(ayar.VeriDizini, YerelAnahtarDosyasi))
	if err != nil {
		return nil, err
	}
	tvler, err := tvDeposuAc(filepath.Join(ayar.VeriDizini, TvCihazlarDosyasi))
	if err != nil {
		return nil, err
	}
	m := &Merkez{
		ayar:         ayar,
		gunluk:       ayar.Gunluk,
		simdi:        ayar.Simdi,
		nabiz:        ayar.NabizAraligi,
		depo:         d,
		kodlar:       yeniKodDeposu(ayar.Simdi),
		sinir:        yeniHizSiniri(kayitSiniri, time.Minute, ayar.Simdi),
		kayitHatali:  yeniHizSiniri(kayitHataSiniri, time.Minute, ayar.Simdi),
		yerelAnahtar: anahtar,
		olaylar:      yeniOlayYayini(),
		baglantilar:  map[string]*baglanti{},
		gorevler:     map[string]*gorev{},
		kapandi:      make(chan struct{}),
		aktarimlar:   aktarimDiziniAc(filepath.Join(ayar.VeriDizini, AktarimlarDosyasi), ayar.Gunluk),
		indirSinir:   yeniHizSiniri(indirSiniri, time.Minute, ayar.Simdi),
		surumSinir:   yeniHizSiniri(surumSiniri, time.Minute, ayar.Simdi),
		masa:         masa,
		kullanim:     &kullanimGunlugu{yol: filepath.Join(ayar.VeriDizini, KullanimDosyasi), gunluk: ayar.Gunluk},
		tvler:        tvler,
	}
	m.firlatSinir = yeniHizSiniri(firlatDakikada, time.Minute, ayar.Simdi)
	m.firlatHedefSinir = yeniHizSiniri(firlatHedefDakikada, time.Minute, ayar.Simdi)
	m.kopma = yeniKopmaIzleyici(m, ayar)
	m.surum = yeniSurumDeposu(m)
	m.isleyici = m.yonlendirici()
	m.gorevDosyalariniBudama()
	if ayar.S3 != nil && ayar.TemizlikAraligi > 0 {
		go m.temizlikDongusu(ayar.TemizlikAraligi)
	}
	if ayar.S3 != nil && ayar.SurumYoklama > 0 {
		go m.surumDongusu(ayar.SurumYoklama)
	}
	if masa != nil {
		aralik := ayar.MasaDenetimAraligi
		if aralik <= 0 {
			aralik = masaVarsayilanDenetim
		}
		go m.masaDongusu(aralik)
		if !masa.panelYerelMi() {
			m.gunluk.Printf("UYARI: masa paneli geri döngü dışında (%s); panelin yerel anahtarı ağdan geçer", masa.panel.Host)
		}
		m.gunluk.Printf("masa tüneli açık: panel %s, %d izinli yol", masa.panel.Redacted(), len(masa.kurallar))
	}
	return m, nil
}

// yerelAnahtarHazirla, anahtar dosyasini okur; yoksa uretir (0600).
func yerelAnahtarHazirla(yol string) (string, error) {
	ham, err := os.ReadFile(yol)
	if err == nil {
		if anahtar := strings.TrimSpace(string(ham)); len(anahtar) >= 32 {
			return anahtar, nil
		}
	} else if !errors.Is(err, os.ErrNotExist) {
		return "", fmt.Errorf("yerel anahtar okunamadi: %w", err)
	}
	var rastgele [32]byte
	if _, err := rand.Read(rastgele[:]); err != nil {
		return "", err
	}
	anahtar := base64.RawURLEncoding.EncodeToString(rastgele[:])
	if err := atomikYaz(yol, []byte(anahtar+"\n"), 0o600); err != nil {
		return "", fmt.Errorf("yerel anahtar yazilamadi: %w", err)
	}
	return anahtar, nil
}

// YerelAnahtarOku, komut tarafinin veri klasorundeki anahtari okumasini saglar.
func YerelAnahtarOku(veriDizini string) (string, error) {
	ham, err := os.ReadFile(filepath.Join(veriDizini, YerelAnahtarDosyasi))
	if err != nil {
		return "", err
	}
	return strings.TrimSpace(string(ham)), nil
}

// Isleyici, merkezin HTTP isleyicisini dondurur.
func (m *Merkez) Isleyici() http.Handler { return m.isleyici }

// Kapat, butun baglantilari ve acik akislari sonlandirir; WebSocket
// isleyicilerinin (son gorulme kaydi dahil) bitmesini en cok 5 sn bekler.
func (m *Merkez) Kapat() {
	m.kapatBir.Do(func() {
		close(m.kapandi)
		m.mu.Lock()
		m.kapaniyor = true
		baglar := make([]*baglanti, 0, len(m.baglantilar))
		for _, b := range m.baglantilar {
			baglar = append(baglar, b)
		}
		m.mu.Unlock()
		for _, b := range baglar {
			b.kapat(1001, "merkez kapaniyor")
		}
		bitti := make(chan struct{})
		go func() {
			m.wsGrup.Wait()
			close(bitti)
		}()
		select {
		case <-bitti:
		case <-time.After(5 * time.Second):
			m.gunluk.Printf("kapanışta bazı ajan bağlantıları 5 sn içinde bitmedi")
		}
	})
}

// yonlendirici, yollari kurar. Ajan uclari hem /pwa/ajan onekiyle hem
// oneksiz calisir; /yerel/* yalniz oneksiz sunulur.
func (m *Merkez) yonlendirici() http.Handler {
	acik := http.NewServeMux()
	acik.HandleFunc("POST /kayit", m.kayitIsle)
	acik.HandleFunc("GET /ws", m.wsIsle)
	acik.HandleFunc("GET /saglik", m.saglikIsle)
	m.acikSurumYollari(acik)

	yerel := m.yerelKoru(m.yerelYollar())

	yerelMi := func(yol string) bool {
		return yol == "/yerel" || strings.HasPrefix(yol, "/yerel/")
	}
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		// Masa tuneli (Asama 7.3) ham istek hedefiyle, ServeMux'un yol
		// temizligi ve yonlendirmesinden ONCE ayrilir.
		if kalan, masa := masaHedefi(r); masa {
			m.masaIsle(w, r, kalan)
			return
		}
		yol := r.URL.Path
		// ServeMux yolu temizlemeden önce geçersiz indirme adlarını reddet;
		// yalnız GET/HEAD, öteki yöntemler indirme kotasını tüketmesin.
		if ad, indir := strings.CutPrefix(strings.TrimPrefix(yol, protokol.YolOneki), "/indir/"); indir &&
			(r.Method == http.MethodGet || r.Method == http.MethodHead) && !bildirim.GecerliAd(ad) {
			if m.sinirla(w, r, m.indirSinir) {
				hataYaz(w, http.StatusNotFound, "bulunamadi")
			}
			return
		}
		if yerelMi(yol) {
			yerel.ServeHTTP(w, r)
			return
		}
		if kalan, ok := strings.CutPrefix(yol, protokol.YolOneki); ok && (kalan == "" || kalan[0] == '/') {
			if kalan == "" {
				kalan = "/"
			}
			if yerelMi(kalan) {
				// Yerel API tunel onekinin altinda hic sunulmaz.
				hataYaz(w, http.StatusNotFound, "bulunamadi")
				return
			}
			r2 := r.Clone(r.Context())
			r2.URL.Path = kalan
			r2.URL.RawPath = ""
			acik.ServeHTTP(w, r2)
			return
		}
		acik.ServeHTTP(w, r)
	})
}

func jsonYaz(w http.ResponseWriter, durum int, govde any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.Header().Set("Cache-Control", "no-store")
	w.WriteHeader(durum)
	_ = json.NewEncoder(w).Encode(govde)
}

func hataYaz(w http.ResponseWriter, durum int, kod string) {
	jsonYaz(w, durum, protokol.HataYaniti{Hata: kod})
}

// govdeOku, JSON govdesini sinirli boyutta okur.
func govdeOku(w http.ResponseWriter, r *http.Request, sinir int64, hedef any) error {
	ham, err := io.ReadAll(http.MaxBytesReader(w, r.Body, sinir))
	if err != nil {
		return err
	}
	if len(strings.TrimSpace(string(ham))) == 0 {
		return nil
	}
	return json.Unmarshal(ham, hedef)
}

// istemciIP, hiz siniri ve gunluk icin istemci adresini bulur: ayarlanan vekil
// basliginda tek bir gecerli adres varsa o, yoksa baglantinin karsi ucu.
func (m *Merkez) istemciIP(r *http.Request) string {
	if m.ayar.IstemciIPBasligi != "" {
		if d := r.Header.Values(m.ayar.IstemciIPBasligi); len(d) == 1 {
			if ip, err := netip.ParseAddr(strings.TrimSpace(d[0])); err == nil {
				return ip.String()
			}
		}
	}
	host, _, err := net.SplitHostPort(r.RemoteAddr)
	if err != nil {
		return r.RemoteAddr
	}
	return host
}

func (m *Merkez) saglikIsle(w http.ResponseWriter, r *http.Request) {
	jsonYaz(w, http.StatusOK, protokol.SaglikYaniti{Ok: true, Surum: m.ayar.Surum})
}

// kayitIsle, eslestirme koduyla yeni ajan kaydeder.
func (m *Merkez) kayitIsle(w http.ResponseWriter, r *http.Request) {
	// Kimligi olmayan biri govdeyi damlatarak baglanti tutamasin. Sure sonraki
	// istege tasinmaz (net/http her istekte yeniden kurar); sinamadaki
	// ResponseRecorder desteklemez.
	_ = http.NewResponseController(w).SetReadDeadline(time.Now().Add(m.ayar.KayitOkumaSuresi))
	ip := m.istemciIP(r)
	if !m.sinir.izinVer(ip) || m.kayitHatali.doluMu("") {
		w.Header().Set("Retry-After", "60")
		hataYaz(w, http.StatusTooManyRequests, protokol.HataCokFazlaIstek)
		return
	}
	var istek protokol.KayitIstegi
	if err := govdeOku(w, r, kayitGovdeSiniri, &istek); err != nil {
		hataYaz(w, http.StatusBadRequest, protokol.HataGecersizIstek)
		return
	}
	kodAdi, gecerli := m.kodlar.kullan(istek.Kod)
	if !gecerli {
		m.kayitHatali.izinVer("") // toplam sayac: cok adresle kod tahmini
		m.gunluk.Printf("kayıt reddedildi: geçersiz eşleştirme kodu (istemci %s)", ip)
		hataYaz(w, http.StatusForbidden, protokol.HataKodGecersiz)
		return
	}
	metinleriTemizle(&istek.Bilgi, bilgiMetinEnCok)
	// Ad onceligi: kodu ureten yoneticinin verdigi ad, sonra ajanin istedigi
	// ad, sonra cihazin host adi.
	ad := adTemizle(kodAdi)
	if ad == "" {
		ad = adTemizle(istek.Ad)
	}
	if ad == "" {
		ad = adTemizle(istek.Bilgi.Host)
	}
	if ad == "" {
		ad = "ajan"
	}
	id, err := rastgeleKimlik("aj_")
	if err != nil {
		m.icHata(w, "kimlik üretilemedi", err)
		return
	}
	belirtec, ozet, err := belirtecUret()
	if err != nil {
		m.icHata(w, "belirteç üretilemedi", err)
		return
	}
	// Yeni ajan Maestro'ya konusamaz, dinlemez, el kontrolu yok (en az
	// yetki): sahibi konsoldan acar. Maestro'nun ajani yonetmesi etkilenmez.
	izin := protokol.TumuKapali()
	kayit, err := m.depo.ekle(&AjanKaydi{
		ID:           id,
		Ad:           ad,
		BelirtecOzet: ozet,
		Durum:        protokol.DurumEtkin,
		Olusturma:    m.simdi().UTC(),
		Bilgi:        istek.Bilgi,
		Izinler:      &izin,
	})
	if err != nil {
		m.icHata(w, "ajan kaydedilemedi", err)
		return
	}
	m.gunluk.Printf("yeni ajan kaydoldu: %s (%s)", kayit.ID, kayit.Ad)
	m.olaylar.yayinla(protokol.Olay{Olay: protokol.OlayKaydoldu, Zaman: m.simdi().UTC(), Ajan: kayit.ID, Ad: kayit.Ad})
	jsonYaz(w, http.StatusOK, protokol.KayitYaniti{AjanID: kayit.ID, Belirtec: belirtec, Ad: kayit.Ad})
}

func (m *Merkez) icHata(w http.ResponseWriter, ne string, err error) {
	m.gunluk.Printf("iç hata: %s: %v", ne, err)
	hataYaz(w, http.StatusInternalServerError, protokol.HataIcHata)
}
