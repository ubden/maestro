// Paket tv, ajanin "tv" gorev ailesini uygular: ajanin KENDI yerel alt
// agindaki Fire TV / Android TV cihazlarina ADB (TCP 5555, ajan/adb) ile
// baglanip yalniz tanimli islemleri (protokol.TvIslemleri) yapar. Genel bir
// "adb shell" gecidi yoktur; gonderilen her komut komutlar.go'dadir.
//
// Kimlik: cihaz adresle degil seri no ile taninir (MAC yardimcidir). Kayitli
// adres tutmazsa ajan ARP tablosuna, mDNS/SSDP yanitlarina ve kendi /24'unde
// 5555 yoklamasina bakar; her adayda yalniz imzayla el sikisir (acik anahtar
// GONDERMEZ: televizyonda pencere acilmaz) ve seri no'yu denetler. Seri no
// tutmayan cihaza hicbir islem yapilmaz.
//
// Eslesme: ilk baglantida (yalniz "baglan", yani sahibin "tv ekle"si)
// ajanin acik anahtari gonderilir; televizyonda "USB hata ayiklamaya izin
// verilsin mi?" penceresi acilir. Yanitlanmazsa onay_bekleniyor doner.
// Ozel anahtar ajanin veri klasorunde (tv-adb-anahtar.pem; Windows'ta yalniz
// SYSTEM ve Administrators, Linux'ta 0600) durur ve hicbir gunluge yazilmaz.
package tv

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"log"
	"net"
	"net/http"
	"os"
	"path/filepath"
	"sort"
	"strconv"
	"strings"
	"sync"
	"time"

	"github.com/ubden/maestro/ajan/adb"
	"github.com/ubden/maestro/protokol"
)

// AnahtarDosyasi, ADB eslesme anahtarinin veri klasorundeki adidir.
const AnahtarDosyasi = "tv-adb-anahtar.pem"

// geciciKlasor, APK'nin indirildigi klasordur (veri klasorunde; is bitince silinir).
const geciciKlasor = "tv-gecici"

// Hata, Turkce iletili tv hatasidir (Kod protokol hata kodudur).
type Hata struct {
	Kod   string
	Ileti string
}

func (h *Hata) Error() string { return h.Ileti }

func hataYap(kod, bicim string, arg ...any) *Hata {
	return &Hata{Kod: kod, Ileti: fmt.Sprintf(bicim, arg...)}
}

// Ayar, tv yurutucusunun ayarlaridir.
type Ayar struct {
	// VeriDizini, anahtarin ve gecici APK'nin klasorudur (ajanin veri klasoru).
	VeriDizini string
	Gunluk     *log.Logger
	// Arayuzler, ajanin suzulmus ag kartlaridir (istemci.agArayuzleri);
	// yalniz ozel (RFC 1918) IPv4 aglari kullanilir.
	Arayuzler func() []protokol.AgArayuzu
	// KorunmusYaz, anahtar dosyasini korunmus olarak yazar (istemci.KorunmusYaz).
	KorunmusYaz func(yol string, veri []byte) error
	// AnahtarAdi, acik anahtarla giden addir ("maestro@<host>").
	AnahtarAdi string
	// HTTP, APK indirme ve ekran goruntusu yukleme istemcisidir.
	HTTP *http.Client

	// --- sinama kancalari (uretimde bos) ---

	// Port, kesifte yoklanan ADB portudur (0: 5555).
	Port int
	// TaramaAdaylari, bir agda yoklanacak adreslerdir (nil: agin /24'u).
	TaramaAdaylari func(ag *net.IPNet, kendi net.IP) []net.IP
	// ArpTablosu, IP -> MAC (nil: isletim sisteminin tablosu).
	ArpTablosu func() map[string]string
	// MdnsKapali, SsdpKapali: kesifte o yolu kapatir.
	MdnsKapali, SsdpKapali bool
	// Cevirici, ADB baglantisini kurar (nil: net.Dialer).
	Cevirici func(ctx context.Context, ag, adres string) (net.Conn, error)
	// BaglanmaSuresi, tek ADB baglantisinin suresi (0: 3 sn).
	BaglanmaSuresi time.Duration
	// Wol, sihirli paketi yollar (nil: yerel aglara UDP 9).
	Wol func(mac string) error
	// UyanmaBekleme, Wake-on-LAN'dan sonra cihazin beklendigi sure (0: 25 sn).
	UyanmaBekleme time.Duration
	// OnPlanBekleme, baglanti'dan sonra on planin izlendigi en uzun sure (0: 4 sn).
	OnPlanBekleme time.Duration
}

// TV, tv gorevlerinin yurutucusudur (ajan basina bir tane).
type TV struct {
	ayar Ayar

	anahtarMu sync.Mutex
	anahtar   *adb.Anahtar

	kilitMu  sync.Mutex
	kilitler map[string]chan struct{}
}

// Yeni, yurutucuyu kurar.
func Yeni(a Ayar) *TV {
	if a.Gunluk == nil {
		a.Gunluk = log.New(os.Stderr, "tv: ", log.LstdFlags)
	}
	if a.Arayuzler == nil {
		a.Arayuzler = func() []protokol.AgArayuzu { return nil }
	}
	if a.KorunmusYaz == nil {
		a.KorunmusYaz = func(yol string, veri []byte) error {
			if err := os.MkdirAll(filepath.Dir(yol), 0o700); err != nil {
				return err
			}
			return os.WriteFile(yol, veri, 0o600)
		}
	}
	if a.AnahtarAdi == "" {
		a.AnahtarAdi = "maestro"
	}
	if a.HTTP == nil {
		a.HTTP = &http.Client{}
	}
	return &TV{ayar: a, kilitler: map[string]chan struct{}{}}
}

func (t *TV) port() int {
	if t.ayar.Port > 0 {
		return t.ayar.Port
	}
	return protokol.TvVarsayilanPort
}

func (t *TV) baglanmaSuresi() time.Duration {
	if t.ayar.BaglanmaSuresi > 0 {
		return t.ayar.BaglanmaSuresi
	}
	return 3 * time.Second
}

// anahtarAl, eslesme anahtarini yukler; yoksa uretir ve korunmus olarak yazar.
func (t *TV) anahtarAl() (*adb.Anahtar, error) {
	t.anahtarMu.Lock()
	defer t.anahtarMu.Unlock()
	if t.anahtar != nil {
		return t.anahtar, nil
	}
	if t.ayar.VeriDizini == "" {
		return nil, errors.New("veri klasörü yok")
	}
	a, yeni, err := adb.AnahtarYukle(filepath.Join(t.ayar.VeriDizini, AnahtarDosyasi), t.ayar.KorunmusYaz)
	if err != nil {
		return nil, err
	}
	if yeni {
		t.ayar.Gunluk.Printf("tv: yeni ADB eşleşme anahtarı oluşturuldu (%s)", AnahtarDosyasi)
	}
	t.anahtar = a
	return a, nil
}

// kilitle, ayni cihazdaki islemleri sirayla yaptirir.
func (t *TV) kilitle(ctx context.Context, kimlik string) (func(), error) {
	t.kilitMu.Lock()
	k := t.kilitler[kimlik]
	if k == nil {
		k = make(chan struct{}, 1)
		t.kilitler[kimlik] = k
	}
	t.kilitMu.Unlock()
	select {
	case k <- struct{}{}:
		return func() { <-k }, nil
	case <-ctx.Done():
		return nil, ctx.Err()
	}
}

// --- yerel aglar ---

type yerelAg struct {
	ad   string
	ip   net.IP
	ag   *net.IPNet
	cidr string
}

// yerelAglar, ajanin ozel (ya da sinamada geri dongu) IPv4 aglaridir.
func (t *TV) yerelAglar() []yerelAg {
	var l []yerelAg
	gorulen := map[string]bool{}
	for _, k := range t.ayar.Arayuzler() {
		ip := net.ParseIP(strings.TrimSpace(k.IP)).To4()
		_, ag, err := net.ParseCIDR(strings.TrimSpace(k.CIDR))
		if ip == nil || err != nil || ag.IP.To4() == nil || !ag.Contains(ip) {
			continue
		}
		if !ip.IsPrivate() && !ip.IsLoopback() {
			continue // genel adresli ag (sunucu) taranmaz ve hedeflenmez
		}
		ag.IP = ag.IP.To4()
		if len(ag.Mask) == net.IPv6len {
			ag.Mask = ag.Mask[12:]
		}
		c := ag.String()
		if gorulen[c+ip.String()] {
			continue
		}
		gorulen[c+ip.String()] = true
		l = append(l, yerelAg{ad: k.Ad, ip: ip, ag: ag, cidr: c})
	}
	return l
}

func agBul(ip net.IP, aglar []yerelAg) (yerelAg, bool) {
	ip = ip.To4()
	if ip == nil {
		return yerelAg{}, false
	}
	for _, a := range aglar {
		if a.ag.Contains(ip) {
			return a, true
		}
	}
	return yerelAg{}, false
}

func agListesi(aglar []yerelAg) []string {
	var l []string
	for _, a := range aglar {
		l = append(l, a.cidr)
	}
	return l
}

// adresCoz, "192.168.1.50" ya da "192.168.1.50:5555" bicimini cozer (makine adi yok).
func adresCoz(s string, varsayilanPort int) (net.IP, int, *Hata) {
	s = strings.TrimSpace(s)
	host, portS := s, ""
	if h, p, err := net.SplitHostPort(s); err == nil {
		host, portS = h, p
	}
	ip := net.ParseIP(host).To4()
	if ip == nil {
		return nil, 0, hataYap(protokol.HataGecersizArg, "adres IPv4 olmalı (örnek 192.168.1.50 ya da 192.168.1.50:5555): %q", kisa(s, 60))
	}
	port := varsayilanPort
	if portS != "" {
		p, err := strconv.Atoi(portS)
		if err != nil || p < 1 || p > 65535 {
			return nil, 0, hataYap(protokol.HataGecersizArg, "port geçersiz: %q", portS)
		}
		port = p
	}
	return ip, port, nil
}

// --- ADB baglantisi ---

func (t *TV) adbBaglan(ctx context.Context, adres string, eslesme bool, onay time.Duration, bilgi func(string)) (*adb.Baglanti, error) {
	a, err := t.anahtarAl()
	if err != nil {
		return nil, hataYap(protokol.HataIcHata, "ADB anahtarı hazırlanamadı: %v", err)
	}
	return adb.Baglan(ctx, adres, adb.Ayar{
		Anahtar: a, AnahtarAdi: t.ayar.AnahtarAdi, EslesmeIste: eslesme, OnayBekleme: onay, Sure: t.baglanmaSuresi(), Cevirici: t.ayar.Cevirici,
		OnayBekleniyor: func(iz string) {
			bilgi(fmt.Sprintf("televizyonda izin bekleniyor (en çok %d sn): ekranda 'USB hata ayıklamaya izin verilsin mi?' → 'Bu bilgisayardan her zaman izin ver' + TAMAM. Parmak izi: %s", int(onay.Seconds()), iz))
		},
	})
}

// adbHatasi, ADB hatasini tv hata koduna ve Turkce iletiye cevirir.
func adbHatasi(err error, adres, parmakIzi string) *Hata {
	var h *Hata
	var bh *adb.BaglanmaHatasi
	switch {
	case errors.As(err, &h):
		return h
	case errors.Is(err, adb.ErrYetkisiz):
		return hataYap(protokol.HataEslesmeYok, "%s: cihaz bu ajanın anahtarını tanımıyor (eşleşme yok ya da televizyonda USB hata ayıklama yetkileri iptal edilmiş). Eşleştirmek için: maestro-ajan tv ekle %s", adres, adres)
	case errors.Is(err, adb.ErrOnayBekleniyor):
		return hataYap(protokol.HataOnayBekleniyor, "televizyonda izin bekleniyor: ekrandaki 'USB hata ayıklamaya izin verilsin mi?' penceresinde 'Bu bilgisayardan her zaman izin ver'i işaretleyip TAMAM'a basın (parmak izi %s), sonra komutu yeniden çalıştırın. Pencere görünmüyorsa televizyonu açın ve yeniden deneyin.", parmakIzi)
	case errors.Is(err, adb.ErrOnayReddedildi):
		return hataYap(protokol.HataOnayReddedildi, "televizyon izin vermedi (pencerede İptal seçildi ya da cihaz bağlantıyı kapattı); yeniden denemek için: maestro-ajan tv ekle %s", adres)
	case errors.Is(err, adb.ErrTLS):
		return hataYap(protokol.HataTLSGerekli, "%s kablosuz hata ayıklama (TLS eşleşmesi) istiyor; bu ajan yalnız klasik ADB (TCP 5555) konuşur. Televizyonda Geliştirici seçenekleri → ADB hata ayıklama açık olmalı.", adres)
	case errors.As(err, &bh):
		return hataYap(protokol.HataAdbKapali, "%s adresinde ADB yanıt vermiyor (televizyon kapalı ya da ağda değil, ya da Ayarlar → Geliştirici seçenekleri → ADB hata ayıklama kapalı): %v", adres, bh.Err)
	case errors.Is(err, context.Canceled), errors.Is(err, context.DeadlineExceeded):
		return hataYap(protokol.HataIptal, "işlem kesildi")
	}
	return hataYap(protokol.HataTvKomut, "%s ile ADB konuşulamadı: %v", adres, err)
}

// denemeSonucu, kimlik aramasinda bir adresin sonucudur.
type denemeSonucu int

const (
	denemeYok         denemeSonucu = iota // denenmedi (adres yok, gecersiz ya da zaten denendi)
	denemeTamam                           // seri no tuttu
	denemeAgDisi                          // adres ajanin yerel aginda degil
	denemeUlasilamadi                     // yanit yok: zaman asimi, yol yok (cihaz kapali ya da agda degil)
	denemeReddedildi                      // TCP RST: adreste bir makine var, ADB portu kapali
	denemeYetkisiz                        // ADB acik, anahtarimizi tanimiyor
	denemeTLS                             // kablosuz hata ayiklama (TLS) istiyor
	denemeBaskaCihaz                      // baska seri no
	denemeBelirsiz                        // el sikisma anlasilamadi ya da kimlik okunamadi
)

// denemeSiniflandir, ADB baglanti hatasini siniflar.
func denemeSiniflandir(err error) denemeSonucu {
	var bh *adb.BaglanmaHatasi
	switch {
	case errors.Is(err, adb.ErrYetkisiz):
		return denemeYetkisiz
	case errors.Is(err, adb.ErrTLS):
		return denemeTLS
	case errors.As(err, &bh):
		if baglantiReddi(bh.Err) {
			return denemeReddedildi
		}
		return denemeUlasilamadi
	}
	return denemeBelirsiz
}

// kisaNeden, aramada denenen adresin sonucunun kisa metnidir.
func kisaNeden(err error) string {
	switch denemeSiniflandir(err) {
	case denemeYetkisiz:
		return "ADB açık, anahtar tanınmıyor"
	case denemeTLS:
		return "TLS istiyor"
	case denemeReddedildi:
		return "ADB yanıt vermiyor (bağlantı reddedildi)"
	case denemeUlasilamadi:
		return "ADB yanıt vermiyor (yanıt yok)"
	}
	return kisa(err.Error(), 80)
}

// aramaKipi, kayitli adreste ve ARP'ta bulunamayan cihazin ne kadar
// aranacagidir (hedefeBaglan).
type aramaKipi int

const (
	// aramaYok: yalniz kayitli adres ve ARP (uyandirma beklemesindeki yoklama).
	aramaYok aramaKipi = iota
	// aramaGerekirse (varsayilan): adres degismis gorunuyorsa
	// (kayitli adreste baska cihaz ya da anlasilamayan yanit, ARP'ta o adreste
	// baska MAC, adres ajanin aginda degil ya da kayitli adres yok) tam kesif;
	// gorunmuyorsa /24 taramasi YAPILMAZ: kisa bir mDNS/SSDP sorusundan sonra
	// cihaz_ulasilamiyor ("kapali ya da agda degil"; kayitli adreste
	// anahtarimiz taninmiyorsa eslesme_yok, ret + ARP'ta televizyonun MAC'i
	// varsa adb_kapali). Televizyon kapaliyken en gec ~5 sn.
	aramaGerekirse
	// aramaTam: bulunamazsa mDNS/SSDP + /24 taramasi (eski davranis; --tara,
	// uyandir'in ilk denemesi).
	aramaTam
)

// hizliKesifSuresi, aramaGerekirse kipinde kayitli adres yanit vermeyince
// yapilan mDNS/SSDP sorusunun suresidir (DHCP ile adresi degismis ama acik
// televizyon yanit verir; /24 taramasi yoktur).
const hizliKesifSuresi = 1500 * time.Millisecond

// kimlikOku, cihazin seri no'sunu, MAC'lerini ve modelini okur.
func (t *TV) kimlikOku(ctx context.Context, b *adb.Baglanti) (*protokol.TvCihazBilgisi, error) {
	r, err := b.Kabuk(ctx, KomutKimlik, 64<<10)
	if err != nil {
		return nil, err
	}
	m := anahtarDeger(r.Cikis)
	c := &protokol.TvCihazBilgisi{
		Seri: m["ro.serialno"], Model: m["ro.product.model"], Uretici: m["ro.product.manufacturer"], Urun: m["ro.product.name"],
		Android: m["ro.build.version.release"],
	}
	if c.Seri == "" || c.Seri == "unknown" {
		c.Seri = m["ro.boot.serialno"]
	}
	if v := m["ro.build.version.name"]; strings.Contains(strings.ToLower(v), "fire os") {
		c.FireOS = v
	} else if v := m["ro.build.version.fireos"]; v != "" {
		c.FireOS = "Fire OS " + v
	}
	var adlar []string
	for k := range m {
		if strings.HasPrefix(k, "mac.") {
			adlar = append(adlar, k)
		}
	}
	sort.Strings(adlar)
	for _, k := range adlar {
		if hw, err := net.ParseMAC(m[k]); err == nil && len(hw) == 6 && hw.String() != "00:00:00:00:00:00" && !icinde(c.Macler, hw.String()) {
			c.Macler = append(c.Macler, hw.String())
		}
	}
	if c.Seri == "" || c.Seri == "unknown" {
		if len(c.Macler) == 0 {
			return nil, hataYap(protokol.HataTvKomut, "cihaz seri no ve MAC bildirmiyor; kimliği doğrulanamaz")
		}
		c.Seri = "mac:" + c.Macler[0]
	}
	c.Seri = kisa(c.Seri, 64)
	return c, nil
}

func icinde(l []string, s string) bool {
	for _, v := range l {
		if v == s {
			return true
		}
	}
	return false
}

func macDuzle(s string) string {
	hw, err := net.ParseMAC(strings.TrimSpace(s))
	if err != nil || len(hw) != 6 {
		return ""
	}
	return hw.String()
}

// hedefeBaglan, hedefin seri no'suyla eslesen cihaza baglanir: once kayitli
// adres, sonra ARP'ta bilinen MAC, sonra (kipe gore) kesif. Her adayda yalniz
// imzayla el sikisir (eslesme istemez) ve seri no'yu denetler.
func (t *TV) hedefeBaglan(ctx context.Context, h *protokol.TvHedef, bilgi func(string), kip aramaKipi) (*adb.Baglanti, *protokol.TvCihazBilgisi, []protokol.TvDeneme, error) {
	if h == nil || strings.TrimSpace(h.Seri) == "" {
		return nil, nil, nil, hataYap(protokol.HataGecersizArg, "hedef cihazın seri no'su yok (cihaz kaydı: maestro-ajan tv liste)")
	}
	aglar := t.yerelAglar()
	if len(aglar) == 0 {
		return nil, nil, nil, hataYap(protokol.HataCihazBulunamadi, "bu ajanın özel bir yerel ağı yok (yalnız 10/8, 172.16/12, 192.168/16 ağlarında çalışır)")
	}
	var macler []string
	for _, m := range h.Macler {
		if d := macDuzle(m); d != "" {
			macler = append(macler, d)
		}
	}
	port := h.Port
	if port <= 0 {
		port = protokol.TvVarsayilanPort
	}
	var denenen []protokol.TvDeneme
	gorulen := map[string]bool{}
	yetkisiz := "" // ADB acik ama anahtarimizi tanimayan ilk adres
	dene := func(ip net.IP, p int) (*adb.Baglanti, *protokol.TvCihazBilgisi, denemeSonucu) {
		adres := net.JoinHostPort(ip.String(), strconv.Itoa(p))
		if gorulen[adres] || ctx.Err() != nil {
			return nil, nil, denemeYok
		}
		gorulen[adres] = true
		ag, ok := agBul(ip, aglar)
		if !ok {
			denenen = append(denenen, protokol.TvDeneme{Adres: adres, Sonuc: "ajanın yerel ağında değil"})
			return nil, nil, denemeAgDisi
		}
		b, err := t.adbBaglan(ctx, adres, false, 0, bilgi)
		if err != nil {
			if errors.Is(err, adb.ErrYetkisiz) && yetkisiz == "" {
				yetkisiz = adres
			}
			denenen = append(denenen, protokol.TvDeneme{Adres: adres, Sonuc: kisaNeden(err)})
			return nil, nil, denemeSiniflandir(err)
		}
		c, err := t.kimlikOku(ctx, b)
		if err != nil {
			b.Kapat()
			denenen = append(denenen, protokol.TvDeneme{Adres: adres, Sonuc: "kimlik okunamadı: " + kisa(err.Error(), 60)})
			return nil, nil, denemeBelirsiz
		}
		if c.Seri != h.Seri {
			b.Kapat()
			denenen = append(denenen, protokol.TvDeneme{Adres: adres, Sonuc: "başka cihaz (seri " + c.Seri + ")"})
			return nil, nil, denemeBaskaCihaz
		}
		c.Adres, c.Port, c.Ag = ip.String(), p, ag.cidr
		return b, c, denemeTamam
	}
	adaylariDene := func(l []protokol.TvBulunan) (*adb.Baglanti, *protokol.TvCihazBilgisi) {
		for _, a := range l {
			if ip := net.ParseIP(a.Adres).To4(); ip != nil {
				p := a.Port
				if p == 0 {
					p = t.port()
				}
				if b, c, _ := dene(ip, p); b != nil {
					return b, c
				}
			}
		}
		return nil, nil
	}
	bitir := func(b *adb.Baglanti, c *protokol.TvCihazBilgisi) (*adb.Baglanti, *protokol.TvCihazBilgisi, []protokol.TvDeneme, error) {
		// Basarili baglantida adresin ARP'taki MAC'i ogrenilir (cihazin
		// bildirdigi MAC baska arayuzun olabilir; merkez kayda ekler).
		c.Macler = t.arpMaciEkle(c.Macler, c.Adres)
		if c.Adres != strings.TrimSpace(h.Adres) || c.Port != port {
			c.AdresDegisti = true
			bilgi(fmt.Sprintf("cihaz yeni adreste bulundu: %s:%d (kayıtlı: %s)", c.Adres, c.Port, adresMetni(h.Adres, port)))
		}
		if len(macler) > 0 && len(c.Macler) > 0 {
			ortak := false
			for _, m := range c.Macler {
				ortak = ortak || icinde(macler, m)
			}
			c.MacDegisti = !ortak
		}
		return b, c, denenen, nil
	}
	ad := h.Ad
	if ad == "" {
		ad = h.Seri
	}
	// 1. Kayitli adres.
	kayitliIP := net.ParseIP(strings.TrimSpace(h.Adres)).To4()
	kayitli := denemeYok
	if kayitliIP != nil {
		var b *adb.Baglanti
		var c *protokol.TvCihazBilgisi
		if b, c, kayitli = dene(kayitliIP, port); b != nil {
			return bitir(b, c)
		}
	}
	if err := ctx.Err(); err != nil {
		return nil, nil, denenen, err
	}
	// 2. ARP tablosunda bilinen MAC.
	arp := t.arp()
	if len(macler) > 0 {
		for ip, mac := range arp {
			if icinde(macler, mac) {
				if a := net.ParseIP(ip).To4(); a != nil {
					if b, c, _ := dene(a, port); b != nil {
						return bitir(b, c)
					}
					if b, c, _ := dene(a, t.port()); b != nil {
						return bitir(b, c)
					}
				}
			}
		}
	}
	if err := ctx.Err(); err != nil {
		return nil, nil, denenen, err
	}
	// 2b. Kayitli adreste ADB acik ama anahtarimiz taninmiyor: televizyon
	// yerinde, bu ajan yetkisiz. Ag TARANMAZ (gercek cihaz:
	// kayittaki MAC ile ARP'taki Wi-Fi MAC'i farkli cikinca "adres degisti"
	// sanilip ag taraniyor, 10 sn'den uzun surup "bulunamadi" donuyordu).
	if kip == aramaGerekirse && kayitli == denemeYetkisiz {
		return nil, nil, denenen, hataYap(protokol.HataEslesmeYok, "%s kayıtlı adresinde (%s) ADB açık ama bu ajanın anahtarını tanımıyor: televizyon yerinde, bu ajan televizyonda yetkili değil (ya da yetkisi kaldırılmış). Ağ taranmadı.", ad, adresMetni(h.Adres, port))
	}
	// 3. Arama karari: adres degismis gorunuyor mu?
	arpMac := ""
	if kayitliIP != nil {
		arpMac = arp[kayitliIP.String()]
	}
	arpFarkli := arpMac != "" && len(macler) > 0 && !icinde(macler, arpMac)
	degisti := ""
	switch {
	case kayitliIP == nil:
		degisti = "kayıtlı adres yok"
	case kayitli == denemeAgDisi:
		degisti = "kayıtlı adres bu ajanın ağında değil"
	case kayitli == denemeBaskaCihaz:
		degisti = "kayıtlı adreste başka bir cihaz var"
	case kayitli == denemeBelirsiz:
		degisti = "kayıtlı adresteki yanıt anlaşılamadı"
	case arpFarkli && kayitli == denemeReddedildi:
		// Adreste bir makine var (TCP ret), ARP'ta MAC'i kayitta yok. Yalniz
		// MAC farki (yanitsiz adres) degisim sayilmaz: kayittaki MAC baska
		// arayuzun olabilir (basarili baglantida ARP MAC'i ogrenilir).
		degisti = "kayıtlı adreste başka bir makine var (bağlantı reddedildi, ARP'ta MAC " + arpMac + ")"
	}
	if kip == aramaGerekirse && degisti == "" {
		switch kayitli {
		case denemeTLS:
			return nil, nil, denenen, hataYap(protokol.HataTLSGerekli, "%s (%s) kablosuz hata ayıklama (TLS eşleşmesi) istiyor; bu ajan yalnız klasik ADB (TCP 5555) konuşur. Televizyonda Geliştirici seçenekleri → ADB hata ayıklama açık olmalı.", ad, adresMetni(h.Adres, port))
		case denemeReddedildi, denemeUlasilamadi:
			if kayitli == denemeReddedildi && arpMac != "" && icinde(macler, arpMac) {
				return nil, nil, denenen, hataYap(protokol.HataAdbKapali, "%s ağda (%s, MAC %s) ama ADB bağlantıyı reddediyor: televizyon açılıyor olabilir ya da Ayarlar → Geliştirici seçenekleri → ADB hata ayıklama kapalı.", ad, adresMetni(h.Adres, port), arpMac)
			}
			// Adresi DHCP ile degismis ama acik televizyon cok yayina yanit
			// verir; /24 taramasi yapilmaz.
			l, _ := t.kesif(ctx, aglar, hizliKesifSuresi, kesifCokYayin, nil)
			if b, c := adaylariDene(l); b != nil {
				return bitir(b, c)
			}
			if err := ctx.Err(); err != nil {
				return nil, nil, denenen, err
			}
			neden := "yanıt yok"
			if kayitli == denemeReddedildi {
				neden = "bağlantı reddedildi"
			}
			if arpFarkli {
				neden += "; ARP'ta bu adreste kayıtta olmayan MAC " + arpMac
			}
			return nil, nil, denenen, hataYap(protokol.HataCihazUlasilamiyor, "%s yanıt vermiyor: televizyon kapalı ya da ağda değil (%s: %s; mDNS/SSDP yanıtı yok). Ağ taranmadı; televizyon açıksa ve adresi değiştiyse --tara ile arayın, uyandırmak için: tv uyandir.", ad, adresMetni(h.Adres, port), neden)
		}
	}
	// 4. Kesif (yalniz ajanin kendi aglari): once mDNS/SSDP adaylari, olmazsa
	// /24'te ADB portu yoklamasi.
	if kip == aramaTam || (kip == aramaGerekirse && degisti != "") {
		if degisti != "" && kip == aramaGerekirse {
			bilgi(fmt.Sprintf("adres değişmiş görünüyor (%s); ajanın ağında aranıyor (%s)", degisti, strings.Join(agListesi(aglar), ", ")))
		} else {
			bilgi(fmt.Sprintf("kayıtlı adreste bulunamadı; ajanın ağında aranıyor (%s)", strings.Join(agListesi(aglar), ", ")))
		}
		l, tarandi := t.kesif(ctx, aglar, protokol.TvVarsayilanKesif*time.Millisecond, kesifYedekli, bilgi)
		if b, c := adaylariDene(l); b != nil {
			return bitir(b, c)
		}
		if !tarandi && ctx.Err() == nil {
			l, _ = t.kesif(ctx, aglar, protokol.TvVarsayilanKesif*time.Millisecond, kesifTarama, bilgi)
			if b, c := adaylariDene(l); b != nil {
				return bitir(b, c)
			}
		}
	}
	if err := ctx.Err(); err != nil {
		return nil, nil, denenen, err
	}
	var ozet []string
	for i, d := range denenen {
		if i == 6 {
			ozet = append(ozet, fmt.Sprintf("… (%d adres daha)", len(denenen)-6))
			break
		}
		ozet = append(ozet, d.Adres+": "+d.Sonuc)
	}
	ileti := fmt.Sprintf("%s (seri %s) bu ajanın ağında (%s) bulunamadı", ad, h.Seri, strings.Join(agListesi(aglar), ", "))
	if len(ozet) > 0 {
		ileti += "; denenen: " + strings.Join(ozet, "; ")
	} else {
		ileti += "; ADB yanıt veren cihaz yok (televizyon kapalı ya da ADB hata ayıklama kapalı olabilir)"
	}
	if yetkisiz != "" {
		// Kimligi okunamayan (anahtarimizi tanimayan) bir ADB cihazi var:
		// buyuk olasilikla ayni televizyon bu ajanin anahtarini onaylamamis
		// ya da unutmus. Ajan kendiliginden eslesme ISTEMEZ; yetkili ajan
		// yoksa merkez bu ajanla izin penceresi actirir (baglan).
		return nil, nil, denenen, hataYap(protokol.HataEslesmeYok, "%s. %s adresindeki cihaz ADB'yi açık tutuyor ama bu ajanın anahtarını tanımıyor (bu ajan televizyonda yetkili değil ya da yetkisi kaldırılmış)", ileti, yetkisiz)
	}
	return nil, nil, denenen, hataYap(protokol.HataCihazBulunamadi, "%s", ileti)
}

func adresMetni(adres string, port int) string {
	if strings.TrimSpace(adres) == "" {
		return "yok"
	}
	return net.JoinHostPort(strings.TrimSpace(adres), strconv.Itoa(port))
}

// arpMaciEkle, adresin ARP tablosundaki MAC'ini (yoksa) listeye ekler.
func (t *TV) arpMaciEkle(l []string, adres string) []string {
	if mac := t.arp()[strings.TrimSpace(adres)]; mac != "" && !icinde(l, mac) {
		l = append(l, mac)
	}
	return l
}

func (t *TV) arp() map[string]string {
	f := t.ayar.ArpTablosu
	if f == nil {
		f = arpTablosu
	}
	m := map[string]string{}
	for ip, mac := range f() {
		// Sifir MAC: cozulmemis (incomplete) komsu kaydi (Windows, yanit
		// vermeyen adres icin); "baska MAC" sayilmasin.
		if d := macDuzle(mac); d != "" && d != "ff:ff:ff:ff:ff:ff" && d != "00:00:00:00:00:00" {
			m[ip] = d
		}
	}
	return m
}

// --- gorev ---

// Yurut, tv gorevini yurutur (istemci.Yurutucu bicimi).
func (t *TV) Yurut(ctx context.Context, ham json.RawMessage, cikti func(akis, veri string)) (int, string, any) {
	bilgi := func(s string) { cikti(protokol.AkisErr, "[tv] "+s+"\n") }
	var a protokol.TvArg
	if len(ham) > 0 {
		if err := json.Unmarshal(ham, &a); err != nil {
			bilgi("argüman bozuk")
			return -1, protokol.HataGecersizArg, nil
		}
	}
	sonuc, err := t.yurut(ctx, &a, bilgi)
	if err != nil {
		if ctx.Err() != nil {
			return -1, "", sonucVeyaNil(sonuc)
		}
		var h *Hata
		if !errors.As(err, &h) {
			h = hataYap(protokol.HataIcHata, "%v", err)
		}
		bilgi(h.Ileti)
		return -1, h.Kod, sonucVeyaNil(sonuc)
	}
	return 0, "", sonuc
}

func sonucVeyaNil(s *protokol.TvSonuc) any {
	if s == nil {
		return nil
	}
	return s
}

func (t *TV) yurut(ctx context.Context, a *protokol.TvArg, bilgi func(string)) (*protokol.TvSonuc, error) {
	switch a.Islem {
	case protokol.TvBul:
		return t.bul(ctx, a, bilgi)
	case protokol.TvBaglan:
		return t.baglan(ctx, a, bilgi)
	}
	if !protokol.TvKimlikGerekir(a.Islem) {
		return nil, hataYap(protokol.HataGecersizArg, "bilinmeyen tv işlemi: %q (geçerli: %s)", kisa(a.Islem, 30), strings.Join(protokol.TvIslemleri, ", "))
	}
	if a.Hedef == nil || strings.TrimSpace(a.Hedef.Seri) == "" {
		return nil, hataYap(protokol.HataGecersizArg, "hedef cihazın seri no'su yok (cihaz kaydı: maestro-ajan tv liste)")
	}
	on, err := onDenetim(a)
	if err != nil {
		return nil, err
	}
	birak, err := t.kilitle(ctx, a.Hedef.Seri)
	if err != nil {
		return nil, err
	}
	defer birak()
	sonuc := &protokol.TvSonuc{Islem: a.Islem}
	// Varsayilan: adres degismis gorunmuyorsa ag taranmaz (kapali televizyon
	// ~5 sn'de cihaz_ulasilamiyor). uyandir eski davranisini korur: bulunamazsa
	// tam arama, sonra Wake-on-LAN.
	kip := aramaGerekirse
	if a.Tara || a.Islem == protokol.TvUyandir {
		kip = aramaTam
	}
	b, c, denenen, err := t.hedefeBaglan(ctx, a.Hedef, bilgi, kip)
	sonuc.Denenen = denenen
	if err != nil && a.Islem == protokol.TvUyandir {
		b, c, err = t.wolIleUyandir(ctx, a.Hedef, err, sonuc, bilgi)
	}
	if err != nil {
		return sonuc, err
	}
	defer b.Kapat()
	sonuc.Cihaz = c
	if c.MacDegisti {
		sonuc.Not = "cihazın MAC adresi kayıttakinden farklı (Wi-Fi MAC rastgeleleştirmesi olabilir); kimlik seri no ile doğrulandı"
	}
	return sonuc, t.islemYap(ctx, b, a, on, sonuc, bilgi)
}
