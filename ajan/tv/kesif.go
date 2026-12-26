package tv

import (
	"bufio"
	"bytes"
	"context"
	"encoding/xml"
	"errors"
	"fmt"
	"io"
	"net"
	"net/http"
	"net/url"
	"sort"
	"strconv"
	"strings"
	"sync"
	"time"

	"github.com/ubden/maestro/ajan/adb"
	"github.com/ubden/maestro/protokol"
)

// Kesif yalniz ajanin KENDI ozel IPv4 aglarinda yapilir (yerelAglar):
// baska ag argumanla verilemez, genel adresli aglar hic taranmaz. Uc yol
// birlikte calisir:
//   - mDNS: _amzn-wplay._tcp.local PTR sorusu (Amazon Whisperplay; Fire TV),
//   - SSDP: DIAL (urn:dial-multiscreen-org:service:dial:1) M-SEARCH,
//   - TCP 5555 yoklamasi: ajanin /24'u (aginin icinde kalan kismi).
// Yanit veren her adres yalniz yanitin geldigi IP'dir (kayitlarin icindeki
// adreslere gidilmez); SSDP aciklama belgesi yalniz LOCATION ayni IP'yi
// gosteriyorsa okunur. ADB acik adreslerde YALNIZ imzayla el sikisilir
// (acik anahtar gonderilmez, televizyonda pencere acilmaz).

const (
	mdnsAdi       = "_amzn-wplay._tcp.local"
	mdnsAdresi    = "224.0.0.251:5353"
	ssdpAdresi    = "239.255.255.250:1900"
	ssdpIstegi    = "M-SEARCH * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\nMAN: \"ssdp:discover\"\r\nMX: 2\r\nST: urn:dial-multiscreen-org:service:dial:1\r\nUSER-AGENT: Maestro/1 UPnP/1.1\r\n\r\n"
	taramaEsZaman = 48
	enCokTarama   = 254
)

type bulgu struct {
	mu   sync.Mutex
	adr  map[string]*protokol.TvBulunan
	aglr []yerelAg
}

func (b *bulgu) ekle(ip net.IP, kaynak string, f func(*protokol.TvBulunan)) {
	ip = ip.To4()
	if ip == nil {
		return
	}
	ag, ok := agBul(ip, b.aglr)
	if !ok {
		return // ajanin aginda olmayan yanitlar yok sayilir
	}
	b.mu.Lock()
	defer b.mu.Unlock()
	x := b.adr[ip.String()]
	if x == nil {
		x = &protokol.TvBulunan{Adres: ip.String(), Ag: ag.cidr}
		b.adr[ip.String()] = x
	}
	if !icinde(x.Kaynaklar, kaynak) {
		x.Kaynaklar = append(x.Kaynaklar, kaynak)
	}
	if f != nil {
		f(x)
	}
}

// Kesif kipleri.
const (
	// kesifYedekli: once mDNS ve SSDP; yanit veren adaylarda yalniz ADB
	// portu yoklanir; HIC yanit yoksa ajanin /24'unde 5555 yoklamasi (yedek).
	kesifYedekli = iota
	// kesifTarama: yalniz /24 yoklamasi (kimlik aramasinda son care).
	kesifTarama
	// kesifCokYayin: yalniz mDNS ve SSDP; yanit verenlerde ADB portu
	// yoklanir, yanit yoksa /24 yoklamasi YAPILMAZ (kapali televizyonda
	// hizli yanit; aramaGerekirse).
	kesifCokYayin
)

// kesif, ajanin aglarinda aday cihazlari bulur (ADB'ye el sikismadan).
// tarandi, /24 yoklamasinin yapildigini soyler.
func (t *TV) kesif(ctx context.Context, aglar []yerelAg, sure time.Duration, kip int, bilgi func(string)) (l []protokol.TvBulunan, tarandi bool) {
	b := &bulgu{adr: map[string]*protokol.TvBulunan{}, aglr: aglar}
	taramaSuresi := max(sure, 5*time.Second)
	if kip == kesifYedekli || kip == kesifCokYayin {
		kctx, iptal := context.WithTimeout(ctx, sure)
		var wg sync.WaitGroup
		for _, a := range aglar {
			if a.ip.IsLoopback() {
				continue // cok yayin geri dongude yok (yalniz sinama)
			}
			if !t.ayar.MdnsKapali {
				wg.Add(1)
				go func(a yerelAg) { defer wg.Done(); mdnsSor(kctx, a, b) }(a)
			}
			if !t.ayar.SsdpKapali {
				wg.Add(1)
				go func(a yerelAg) { defer wg.Done(); t.ssdpSor(kctx, a, b) }(a)
			}
		}
		wg.Wait()
		iptal()
		var adaylar []net.IP
		for ip := range b.adr {
			adaylar = append(adaylar, net.ParseIP(ip).To4())
		}
		ysure := taramaSuresi
		if kip == kesifCokYayin {
			ysure = 2 * time.Second // yalniz yanit verenler; tek yoklama 600 ms
		}
		pctx, iptal2 := context.WithTimeout(ctx, ysure)
		t.portYokla(pctx, adaylar, b)
		iptal2()
	}
	if kip == kesifTarama || (kip == kesifYedekli && len(b.adr) == 0) {
		if kip == kesifYedekli && bilgi != nil {
			bilgi(fmt.Sprintf("mDNS/SSDP yanıtı yok; ajanın ağında %d portu yoklanıyor", t.port()))
		}
		tctx, iptal := context.WithTimeout(ctx, taramaSuresi)
		t.tara(tctx, aglar, b)
		iptal()
		tarandi = true
	}
	arp := t.arp()
	l = make([]protokol.TvBulunan, 0, len(b.adr))
	for ip, x := range b.adr {
		if x.Mac == "" {
			x.Mac = arp[ip]
		}
		sort.Strings(x.Kaynaklar)
		l = append(l, *x)
	}
	sort.Slice(l, func(i, j int) bool { return ipSirasi(l[i].Adres) < ipSirasi(l[j].Adres) })
	return l, tarandi
}

func ipSirasi(s string) uint32 {
	ip := net.ParseIP(s).To4()
	if ip == nil {
		return 0
	}
	return uint32(ip[0])<<24 | uint32(ip[1])<<16 | uint32(ip[2])<<8 | uint32(ip[3])
}

// taramaAdaylari, agin yoklanacak adresleridir: ajanin IP'sinin /24'u
// (ag daha kucukse agin kendisi); ag ve yayin adresi ile ajanin kendisi haric.
func taramaAdaylari(ag *net.IPNet, kendi net.IP) []net.IP {
	birler, _ := ag.Mask.Size()
	kapsam := ag
	if birler < 24 {
		kapsam = &net.IPNet{IP: kendi.To4().Mask(net.CIDRMask(24, 32)), Mask: net.CIDRMask(24, 32)}
		birler = 24
	}
	taban := ipSirasi(kapsam.IP.String())
	n := uint32(1) << (32 - birler)
	var l []net.IP
	for i := uint32(1); i+1 < n && len(l) < enCokTarama; i++ {
		v := taban + i
		ip := net.IPv4(byte(v>>24), byte(v>>16), byte(v>>8), byte(v)).To4()
		if ip.Equal(kendi) || !ag.Contains(ip) {
			continue
		}
		l = append(l, ip)
	}
	return l
}

// tara, ajanin aglarinda ADB portunu (TCP) yoklar.
func (t *TV) tara(ctx context.Context, aglar []yerelAg, b *bulgu) {
	f := t.ayar.TaramaAdaylari
	if f == nil {
		f = taramaAdaylari
	}
	var adaylar []net.IP
	for _, a := range aglar {
		if a.ip.IsLoopback() && t.ayar.TaramaAdaylari == nil {
			continue
		}
		adaylar = append(adaylar, f(a.ag, a.ip)...)
	}
	t.portYokla(ctx, adaylar, b)
}

// portYokla, verilen adreslerde (yalniz ajanin aginda olanlar kabul edilir)
// ADB portunu TCP ile yoklar.
func (t *TV) portYokla(ctx context.Context, adaylar []net.IP, b *bulgu) {
	port := strconv.Itoa(t.port())
	sem := make(chan struct{}, taramaEsZaman)
	var wg sync.WaitGroup
	for _, ip := range adaylar {
		select {
		case <-ctx.Done():
		case sem <- struct{}{}:
			wg.Add(1)
			go func(ip net.IP) {
				defer wg.Done()
				defer func() { <-sem }()
				d := net.Dialer{Timeout: 600 * time.Millisecond}
				c, err := d.DialContext(ctx, "tcp4", net.JoinHostPort(ip.String(), port))
				if err != nil {
					return
				}
				c.Close()
				b.ekle(ip, "adb", func(x *protokol.TvBulunan) { x.Port = t.port() })
			}(ip)
		}
	}
	wg.Wait()
}

// cokYayinBaglantisi, ajanin o agdaki adresinden cok yayin gondermek icin UDP baglantisidir.
func cokYayinBaglantisi(a yerelAg) (*net.UDPConn, error) {
	c, err := net.ListenUDP("udp4", &net.UDPAddr{IP: a.ip})
	if err != nil {
		return nil, err
	}
	cokYayinArayuzu(c, a.ip)
	return c, nil
}

func mdnsSor(ctx context.Context, a yerelAg, b *bulgu) {
	c, err := cokYayinBaglantisi(a)
	if err != nil {
		return
	}
	defer c.Close()
	context.AfterFunc(ctx, func() { c.Close() })
	hedef, _ := net.ResolveUDPAddr("udp4", mdnsAdresi)
	soru := dnsSorusu(mdnsAdi)
	_, _ = c.WriteToUDP(soru, hedef)
	go func() { // ikinci soru: ilk paket kaybolduysa
		select {
		case <-ctx.Done():
		case <-time.After(700 * time.Millisecond):
			_, _ = c.WriteToUDP(soru, hedef)
		}
	}()
	tampon := make([]byte, 9000)
	for {
		n, kaynak, err := c.ReadFromUDP(tampon)
		if err != nil {
			return
		}
		kayitlar, _ := dnsCoz(tampon[:n])
		ilgili, ad := false, ""
		for _, k := range kayitlar {
			if strings.EqualFold(k.ad, mdnsAdi) && k.tur == dnsPTR {
				ilgili = true
				if ad == "" {
					ad = strings.TrimSuffix(strings.TrimSuffix(k.ptr, "."+mdnsAdi), ".")
				}
			}
			if strings.HasSuffix(strings.ToLower(k.ad), "."+mdnsAdi) {
				ilgili = true
				for _, tx := range k.txt {
					if v, ok := strings.CutPrefix(tx, "n="); ok && v != "" {
						ad = v
					}
				}
			}
		}
		if !ilgili {
			continue
		}
		ad = kisa(metinTemizle(ad), 64)
		b.ekle(kaynak.IP, "mdns", func(x *protokol.TvBulunan) {
			if x.Ad == "" {
				x.Ad = ad
			}
		})
	}
}

type dialAciklama struct {
	Aygit struct {
		Ad      string `xml:"friendlyName"`
		Uretici string `xml:"manufacturer"`
		Model   string `xml:"modelName"`
	} `xml:"device"`
}

func (t *TV) ssdpSor(ctx context.Context, a yerelAg, b *bulgu) {
	c, err := cokYayinBaglantisi(a)
	if err != nil {
		return
	}
	defer c.Close()
	context.AfterFunc(ctx, func() { c.Close() })
	hedef, _ := net.ResolveUDPAddr("udp4", ssdpAdresi)
	_, _ = c.WriteToUDP([]byte(ssdpIstegi), hedef)
	go func() {
		select {
		case <-ctx.Done():
		case <-time.After(800 * time.Millisecond):
			_, _ = c.WriteToUDP([]byte(ssdpIstegi), hedef)
		}
	}()
	okunan := map[string]bool{}
	var wg sync.WaitGroup
	defer wg.Wait()
	tampon := make([]byte, 4096)
	for {
		n, kaynak, err := c.ReadFromUDP(tampon)
		if err != nil {
			return
		}
		r, err := http.ReadResponse(bufio.NewReader(bytes.NewReader(tampon[:n])), nil)
		if err != nil {
			continue
		}
		konum := r.Header.Get("Location")
		sunucu := kisa(metinTemizle(r.Header.Get("Server")), 80)
		r.Body.Close()
		ip := kaynak.IP.To4()
		b.ekle(ip, "ssdp", func(x *protokol.TvBulunan) {
			if x.Model == "" && sunucu != "" {
				x.Model = sunucu
			}
		})
		if okunan[ip.String()] {
			continue
		}
		okunan[ip.String()] = true
		u, err := url.Parse(konum)
		if err != nil || u.Scheme != "http" || u.Hostname() != ip.String() {
			continue // aciklama belgesi yalniz yanit veren cihazin kendisinden okunur
		}
		wg.Add(1)
		go func() {
			defer wg.Done()
			ad, uretici, model := t.dialAciklamasi(ctx, u.String())
			if ad == "" && model == "" {
				return
			}
			b.ekle(ip, "ssdp", func(x *protokol.TvBulunan) {
				if ad != "" {
					x.Ad = ad
				}
				if model != "" {
					x.Model = model
				}
				if uretici != "" {
					x.Uretici = uretici
				}
			})
		}()
	}
}

func (t *TV) dialAciklamasi(ctx context.Context, adres string) (ad, uretici, model string) {
	ictx, iptal := context.WithTimeout(ctx, 2*time.Second)
	defer iptal()
	ist, err := http.NewRequestWithContext(ictx, http.MethodGet, adres, nil)
	if err != nil {
		return
	}
	hc := &http.Client{Transport: &http.Transport{Proxy: nil}, CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}
	y, err := hc.Do(ist)
	if err != nil {
		return
	}
	defer y.Body.Close()
	if y.StatusCode != http.StatusOK {
		return
	}
	var d dialAciklama
	if xml.NewDecoder(io.LimitReader(y.Body, 64<<10)).Decode(&d) != nil {
		return
	}
	return kisa(metinTemizle(d.Aygit.Ad), 64), kisa(metinTemizle(d.Aygit.Uretici), 64), kisa(metinTemizle(d.Aygit.Model), 64)
}

// metinTemizle, agdan gelen metindeki denetim karakterlerini atar.
func metinTemizle(s string) string {
	return strings.Map(func(r rune) rune {
		if r < 0x20 || r == 0x7f || (r >= 0x200b && r <= 0x200f) || (r >= 0x202a && r <= 0x202e) {
			return -1
		}
		return r
	}, s)
}

// bul, ajanin aglarindaki cihazlari bulur ve ADB durumlarini (yalniz imzayla) siniflar.
func (t *TV) bul(ctx context.Context, a *protokol.TvArg, bilgi func(string)) (*protokol.TvSonuc, error) {
	s := &protokol.TvSonuc{Islem: protokol.TvBul, Bulunanlar: []protokol.TvBulunan{}}
	aglar := t.yerelAglar()
	s.Aglar = agListesi(aglar)
	if len(aglar) == 0 {
		s.Not = "bu ajanın özel bir yerel ağı yok; taranmadı"
		return s, nil
	}
	sure := time.Duration(a.SureMs) * time.Millisecond
	if sure <= 0 {
		sure = protokol.TvVarsayilanKesif * time.Millisecond
	}
	sure = min(sure, protokol.TvEnCokKesif*time.Millisecond)
	bilgi(fmt.Sprintf("aranıyor: %s (mDNS, SSDP/DIAL, %d portu; %.1f sn)", strings.Join(s.Aglar, ", "), t.port(), sure.Seconds()))
	l, _ := t.kesif(ctx, aglar, sure, kesifYedekli, bilgi)
	if err := ctx.Err(); err != nil {
		return s, err
	}
	sem := make(chan struct{}, 4)
	var wg sync.WaitGroup
	for i := range l {
		x := &l[i]
		if !icinde(x.Kaynaklar, "adb") {
			x.Adb = protokol.TvAdbKapali
			continue
		}
		wg.Add(1)
		sem <- struct{}{}
		go func() {
			defer wg.Done()
			defer func() { <-sem }()
			t.siniflandir(ctx, x, bilgi)
		}()
	}
	wg.Wait()
	s.Bulunanlar = l
	return s, nil
}

// Siniflandir, tek bir adresi (ajanin yerel aginda olmali) yalniz imzayla
// yoklar: eslesmis / eslesmemis / kapali / TLS. Acik anahtar GONDERMEZ
// (televizyonda pencere acilmaz). Deneme komutu (tv-dene yokla) icindir.
func (t *TV) Siniflandir(ctx context.Context, adres string) (protokol.TvBulunan, error) {
	ip, port, h := adresCoz(adres, protokol.TvVarsayilanPort)
	if h != nil {
		return protokol.TvBulunan{}, h
	}
	ag, ok := agBul(ip, t.yerelAglar())
	if !ok {
		return protokol.TvBulunan{}, hataYap(protokol.HataAgDisi, "%s bu bilgisayarın özel yerel ağlarında değil", ip)
	}
	x := protokol.TvBulunan{Adres: ip.String(), Port: port, Ag: ag.cidr, Kaynaklar: []string{"adb"}}
	d := net.Dialer{Timeout: t.baglanmaSuresi()}
	c, err := d.DialContext(ctx, "tcp4", net.JoinHostPort(ip.String(), strconv.Itoa(port)))
	if err != nil {
		x.Adb = protokol.TvAdbKapali
		return x, nil
	}
	c.Close()
	t.siniflandir(ctx, &x, func(string) {})
	x.Mac = t.arp()[x.Adres]
	return x, nil
}

// Bul, kesfi gorev olmadan yurutur (deneme komutu icin).
func (t *TV) Bul(ctx context.Context, sure time.Duration, bilgi func(string)) (*protokol.TvSonuc, error) {
	return t.bul(ctx, &protokol.TvArg{Islem: protokol.TvBul, SureMs: int(sure.Milliseconds())}, bilgi)
}

// siniflandir, ADB acik adreste yalniz imzayla el sikisir; yetkiliyse kimligi okur.
func (t *TV) siniflandir(ctx context.Context, x *protokol.TvBulunan, bilgi func(string)) {
	port := x.Port
	if port == 0 {
		port = t.port()
	}
	adres := net.JoinHostPort(x.Adres, strconv.Itoa(port))
	b, err := t.adbBaglan(ctx, adres, false, 0, bilgi)
	switch {
	case err == nil:
		defer b.Kapat()
		x.Adb = protokol.TvAdbYetkili
		if c, err := t.kimlikOku(ctx, b); err == nil {
			x.Seri = c.Seri
			if c.Model != "" {
				x.Model = c.Model
			}
			if c.Uretici != "" {
				x.Uretici = c.Uretici
			}
			if x.Mac == "" && len(c.Macler) > 0 {
				x.Mac = c.Macler[0]
			}
		}
	case errors.Is(err, adb.ErrYetkisiz):
		x.Adb = protokol.TvAdbEslesmemis
	case errors.Is(err, adb.ErrTLS):
		x.Adb = protokol.TvAdbTLS
	default:
		x.Adb = protokol.TvAdbBilinmiyor
	}
}
