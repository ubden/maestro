// Paket masavekil, masa penceresinin (ajan/masa) sayfasini merkeze tasiyan
// yerel vekildir (Asama 7.3, "tepsi vekili"). Kullanici oturumundaki parcada
// calisir:
//
//	pencere --http/ws--> vekil (127.0.0.1) --https/wss + bilet--> merkez /pwa/ajan/masa/* --> panel
//
// # Guvenlik
//
//   - Yalniz 127.0.0.1'de, rastgele portta dinler; geri dongu disindan gelen
//     baglanti reddedilir.
//   - Her acilista 192 bitlik rastgele bir yol oneki uretir; sayfa
//     http://127.0.0.1:<port>/<onek>/ altindan acilir. Onek bilinmeden yapilan
//     istek 404 alir ve merkeze hic gitmez.
//   - Host tam olarak "127.0.0.1:<port>" olmali (DNS yeniden baglama), Origin
//     varsa kendi kokeni olmali, Sec-Fetch-Site varsa same-origin ya da none
//     olmali (baska yerel sayfalar), istek hedefi mutlak bicimli olmamali.
//   - Konsol sayfasi bazi yollari mutlak yazar (WebSocket "/ws", VAD
//     "/vad/...", simgeler "/pwa/..."). Bunlar oneksiz de kabul edilir, AMA
//     yalniz oneki bilen sayfanin aldigi oturum cereziyle: onekli her yanit
//     HttpOnly, SameSite=Strict, Path=/ bir cerez (her acilista rastgele 256
//     bit) koyar; oneksiz istek bu cerez olmadan 404 alir. Oneksiz WebSocket
//     ayrica Origin basligi ister (tarayici her zaman yollar). Ayrinti:
//     ajan/MASA-TASARIM.md "Mutlak yollar".
//   - Sayfa icerigi degistirilmez. Sayfadan gelen Cookie, Authorization,
//     Origin, Referer, X-Maestro-*, Cf-*, X-Forwarded-* ve atlamali basliklar
//     merkeze iletilmez (masatunel.IstekBasliklari izin listesi); merkezden
//     gelen Set-Cookie ve Location sayfaya iletilmez.
//   - Bilet BiletKaynagi'ndan (oturum borusu uzerinden servis) alinir,
//     bitmeden YenilemePayi kadar once yenilenir, merkez 401 derse bir kez
//     taze bilet alinip tekrarlanabilir istekler (GET, HEAD, OPTIONS,
//     WebSocket el sikismasi) yeniden denenir. Bilet yalniz X-Maestro-Bilet
//     basligiyla merkeze gider; gunluge, URL'ye ve sayfaya hic yazilmaz.
//   - Merkeze yalniz HTTPS ile (sistem kok sertifikalari, dogrulama acik)
//     gidilir; duz HTTP yalniz merkez adresi geri donguyse kabul edilir
//     (gelistirme ve sinama).
//   - Govde butunlugu (Asama 7.5 duzeltmesi): merkezle vekil arasindaki ara
//     katman (Cloudflare Rocket Loader) HTML'i degistirirse sayfanin hicbir
//     betigi calismaz. Merkez HTML ve JavaScript yanitlarinin ozetini
//     masatunel.GovdeOzetiBasligi ile yollar; vekil govdeyi ozetle
//     karsilastirir (ozetsiz eski merkezde HTML'de degisiklik izi arar),
//     uymazsa sayfaya 502 verir ve Ayar.Donusum'u cagirir. Sayfanin
//     /cdn-cgi/ istemesi de (degistirilmis sayfanin yukleyicisi) bildirilir.
package masavekil

import (
	"context"
	"crypto/rand"
	"crypto/subtle"
	"crypto/tls"
	"encoding/base64"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"log"
	"net"
	"net/http"
	"strconv"
	"strings"
	"sync"
	"sync/atomic"
	"time"

	"github.com/coder/websocket"

	"github.com/ubden/maestro/masatunel"
	"github.com/ubden/maestro/protokol"
)

// Varsayilanlar.
const (
	VarsayilanYenilemePayi = 2 * time.Minute
	VarsayilanEnCokWS      = 4
	VarsayilanGovdeSiniri  = 1 << 20
	VarsayilanYanitSiniri  = 64 << 20
	VarsayilanIstekSuresi  = 5 * time.Minute

	// CerezAdi, oneksiz mutlak yollari acan oturum cerezinin adidir.
	CerezAdi = "maestro_masa"

	onekBayti        = 24 // 192 bit
	cerezBayti       = 32 // 256 bit
	biletHataBekleme = 2 * time.Second
	merkezBaglanma   = 20 * time.Second
)

// Dokunus kaniti kipleri (Bilet.DokunusKaniti; servisin masa.json'undaki
// dokunus_kaniti): sayfadan gelen elle onayin arkasinda masa penceresinde
// gercek bir basma aranir mi. Bilinmeyen deger zorunlu, bos deger izle sayilir.
const (
	DokunusKapali  = "kapali"  // aranmaz
	DokunusIzle    = "izle"    // aranir, sonuc gunluge yazilir, onay engellenmez
	DokunusZorunlu = "zorunlu" // gorulmediyse onay merkeze gitmez

	// DokunusSuresi, gercek basmanin onaydan en cok ne kadar once olabilecegidir.
	DokunusSuresi = 1500 * time.Millisecond
)

// VarsayilanMutlakYollar, oneksiz de kabul edilen (cerezle) yollardir:
// "/" ile biten onektir. Konsol sayfasinin mutlak yazdigi yollardan izin
// listesinde olanlar (WebSocket, VAD dosyalari, simgeler).
var VarsayilanMutlakYollar = []string{"/ws", "/vad/", "/pwa/"}

// Bilet, merkezin verdigi masa biletidir.
type Bilet struct {
	// Deger, gizli bilettir (gunluge yazilmaz).
	Deger string
	// Sure, biletin alindigi andan itibaren gecerlilik suresidir.
	Sure time.Duration
	// Merkez, merkezin taban adresidir (ornek https://maestro.ornek.com/pwa/ajan).
	Merkez string
	// DokunusKaniti, servisin okudugu kiptir (Dokunus*); bos izle sayilir.
	DokunusKaniti string
}

// BiletHatasi, bilet kaynaginin kodlu hatasidir (protokol.Hata* kodlari).
type BiletHatasi struct {
	Kod      string
	Aciklama string
}

func (h *BiletHatasi) Error() string {
	if h.Aciklama != "" {
		return h.Aciklama + " (" + h.Kod + ")"
	}
	return "masa bileti alınamadı (" + h.Kod + ")"
}

// BiletKaynagi, bilet alir; yenile bos degilse o bileti yeniler.
type BiletKaynagi func(ctx context.Context, yenile string) (Bilet, error)

// Ayar, vekilin ayarlaridir. Bilet disindakiler istege baglidir.
type Ayar struct {
	// Bilet, bilet kaynagidir (zorunlu).
	Bilet BiletKaynagi
	// HTTP, merkeze giden istemcidir (bos: sistem kok sertifikalariyla
	// dogrulayan, yonlendirme izlemeyen istemci). Timeout verilmemelidir.
	HTTP *http.Client
	// Gunluk (bos olabilir); bilet ve onek hicbir zaman yazilmaz.
	Gunluk *log.Logger
	// YenilemePayi, bilet bitmeden ne kadar once yenilenecegidir (en cok
	// biletin omrunun ucte biri kadar).
	YenilemePayi time.Duration
	// MutlakYollar, cerezle oneksiz kabul edilen yollardir (bos: VarsayilanMutlakYollar).
	MutlakYollar []string
	// EnCokWS, es zamanli WebSocket sayisidir.
	EnCokWS int
	// Sinir, WebSocket aktarim sinirlaridir (ileti boyutu, bosta sure, nabiz).
	Sinir masatunel.Sinir
	// GovdeSiniri, sayfadan gelen istek govdesinin en buyuk boyutudur.
	GovdeSiniri int64
	// YanitSiniri, merkezden gelen tek yanitin en buyuk boyutudur.
	YanitSiniri int64
	// IstekSuresi, tek HTTP isteginin en uzun suresidir.
	IstekSuresi time.Duration
	// BiletDustu (bos olabilir; Asama 7.5), merkez bir bileti 401 ile
	// reddedince o biletin degeriyle cagrilir (bilet onbellegi atsin).
	BiletDustu func(deger string)
	// Donusum (bos olabilir; Asama 7.5 duzeltmesi), merkezden gelen HTML ya
	// da JavaScript yolda degistirilmisse (ya da sayfa /cdn-cgi/ isterse)
	// kisa bir aciklamayla cagrilir (onek ve bilet icermez); bekletmemeli.
	Donusum func(neden string)
	// IcerikPolitikasi (bos olabilir; Asama 7.5), merkezden gelen her
	// yanita eklenen Content-Security-Policy'dir (merkezinki iletilmez).
	// Masa penceresi alt kaynaklarin (resim, fetch, iframe, WebSocket)
	// baska bir yerel porta gitmesini boyle engeller: oturum cerezi
	// 127.0.0.1'in her portuna gider.
	IcerikPolitikasi string
	// Dokunus (bos olabilir: denetim yok), masa penceresinde gorulen son
	// gercek basmanin anidir (masa.SonGercekBasma; sifir: hic gorulmedi).
	Dokunus func() time.Time
}

// Durum, vekilin saglik ozetidir (gizli deger icermez).
type Durum struct {
	Calisiyor  bool      `json:"calisiyor"`
	Koken      string    `json:"koken"`
	BiletVar   bool      `json:"bilet_var"`
	BiletBitis time.Time `json:"bilet_bitis,omitzero"`
	WS         int       `json:"ws"`
	Istek      uint64    `json:"istek"`      // merkeze iletilen istek
	Reddedilen uint64    `json:"reddedilen"` // vekilde reddedilen istek
	Yenileme   uint64    `json:"yenileme"`   // basarili bilet yenilemesi
	SonHata    string    `json:"son_hata,omitempty"`
}

type etkinBilet struct {
	Bilet
	bitis time.Time
}

// Vekil, calisan yerel vekildir.
type Vekil struct {
	ayar   Ayar
	http   *http.Client
	l      net.Listener
	srv    *http.Server
	host   string // 127.0.0.1:<port>
	koken  string // http://127.0.0.1:<port>
	onek   string
	cerez  string
	kapat  chan struct{}
	birKez sync.Once
	grup   sync.WaitGroup

	istek, reddedilen, yenileme atomic.Uint64

	mu         sync.Mutex
	bilet      *etkinBilet
	aliniyor   chan struct{}
	sonHata    string
	sonHataAni time.Time
	ws         map[*wsKaydi]struct{}
	degisti    chan struct{}
	kapandi    bool
}

type wsKaydi struct {
	iptal context.CancelCauseFunc
}

func rastgele(n int) (string, error) {
	b := make([]byte, n)
	if _, err := rand.Read(b); err != nil {
		return "", err
	}
	return base64.RawURLEncoding.EncodeToString(b), nil
}

// varsayilanHTTP, merkeze giden istemcidir: ortamdaki vekil (ajanin geri
// kalaniyla ayni), TLS 1.2+, sistem kokleriyle dogrulama, sikistirma kapali
// (govde oldugu gibi akar), yonlendirme izlenmez.
func varsayilanHTTP() *http.Client {
	tr := http.DefaultTransport.(*http.Transport).Clone()
	tr.DisableCompression = true
	tr.ResponseHeaderTimeout = 30 * time.Second
	tr.TLSClientConfig = &tls.Config{MinVersion: tls.VersionTLS12}
	return &http.Client{Transport: tr}
}

// Baslat, vekili 127.0.0.1'de rastgele portta acar.
func Baslat(a Ayar) (*Vekil, error) {
	if a.Bilet == nil {
		return nil, errors.New("masavekil: bilet kaynağı verilmedi")
	}
	if a.YenilemePayi <= 0 {
		a.YenilemePayi = VarsayilanYenilemePayi
	}
	if len(a.MutlakYollar) == 0 {
		a.MutlakYollar = VarsayilanMutlakYollar
	}
	if a.EnCokWS <= 0 {
		a.EnCokWS = VarsayilanEnCokWS
	}
	if a.GovdeSiniri <= 0 {
		a.GovdeSiniri = VarsayilanGovdeSiniri
	}
	if a.YanitSiniri <= 0 {
		a.YanitSiniri = VarsayilanYanitSiniri
	}
	if a.IstekSuresi <= 0 {
		a.IstekSuresi = VarsayilanIstekSuresi
	}
	hc := a.HTTP
	if hc == nil {
		hc = varsayilanHTTP()
	}
	kopya := *hc
	kopya.CheckRedirect = func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }
	onek, err := rastgele(onekBayti)
	if err != nil {
		return nil, err
	}
	cerez, err := rastgele(cerezBayti)
	if err != nil {
		return nil, err
	}
	l, err := net.Listen("tcp4", "127.0.0.1:0")
	if err != nil {
		return nil, fmt.Errorf("masavekil: dinlenemedi: %w", err)
	}
	port := strconv.Itoa(l.Addr().(*net.TCPAddr).Port)
	v := &Vekil{
		ayar: a, http: &kopya, l: l,
		host: "127.0.0.1:" + port, koken: "http://127.0.0.1:" + port,
		onek: onek, cerez: cerez,
		kapat: make(chan struct{}), ws: map[*wsKaydi]struct{}{}, degisti: make(chan struct{}, 1),
	}
	v.srv = &http.Server{Handler: v, ReadHeaderTimeout: 10 * time.Second, IdleTimeout: 2 * time.Minute,
		ErrorLog: log.New(io.Discard, "", 0)}
	v.grup.Add(2)
	go func() {
		defer v.grup.Done()
		_ = v.srv.Serve(l)
	}()
	go func() {
		defer v.grup.Done()
		v.yenilemeDongusu()
	}()
	return v, nil
}

// Adres, pencerenin yukleyecegi taban adrestir: http://127.0.0.1:<port>/<onek>/
// (gizli onek icerir; gunluge yazilmamali).
func (v *Vekil) Adres() string { return v.koken + "/" + v.onek + "/" }

// Koken, vekilin kokenidir (http://127.0.0.1:<port>); masa penceresi
// mikrofon/kamera iznini yalniz bu kokene verir (masa.Ayar.MedyaKokenleri).
func (v *Vekil) Koken() string { return v.koken }

// Durum, saglik ozetidir.
func (v *Vekil) Durum() Durum {
	v.mu.Lock()
	defer v.mu.Unlock()
	d := Durum{Calisiyor: !v.kapandi, Koken: v.koken, WS: len(v.ws), SonHata: v.sonHata,
		Istek: v.istek.Load(), Reddedilen: v.reddedilen.Load(), Yenileme: v.yenileme.Load()}
	if v.bilet != nil && time.Now().Before(v.bilet.bitis) {
		d.BiletVar, d.BiletBitis = true, v.bilet.bitis
	}
	return d
}

// Kapat, dinlemeyi ve acik WebSocket aktarimlarini kapatir, yenilemeyi
// durdurur ve hepsinin bitmesini bekler.
func (v *Vekil) Kapat() error {
	var err error
	v.birKez.Do(func() {
		v.mu.Lock()
		v.kapandi = true
		for k := range v.ws {
			k.iptal(&masatunel.Kapanis{Kod: websocket.StatusGoingAway, Aciklama: "vekil_kapaniyor"})
		}
		v.mu.Unlock()
		close(v.kapat)
		err = v.srv.Close()
		v.grup.Wait()
	})
	return err
}

func (v *Vekil) yaz(bicim string, arg ...any) {
	if v.ayar.Gunluk != nil {
		v.ayar.Gunluk.Printf("masa vekili: "+bicim, arg...)
	}
}

func (v *Vekil) hataKaydet(err error) {
	v.mu.Lock()
	v.sonHata, v.sonHataAni = err.Error(), time.Now()
	v.mu.Unlock()
}

// gunlukYolu, yolun gunluge yazilabilir bicimidir: onek "<önek>" olur,
// uzun yol kisaltilir (sorgu hic yazilmaz).
func (v *Vekil) gunlukYolu(yol string) string {
	if kalan, ok := v.onekAyir(yol); ok {
		yol = "/<önek>" + kalan
	}
	if len(yol) > 120 {
		yol = yol[:120] + "..."
	}
	return strings.ToValidUTF8(yol, "?")
}

// donustu, yolda degistirilmis govdeyi (ya da degistirilmis sayfanin
// /cdn-cgi/ istegini) gunluge yazar ve bildirir.
func (v *Vekil) donustu(yol, neden string) {
	m := fmt.Sprintf("merkezden gelen sayfa yolda değiştirilmiş (%s: %s); aradaki katman (Cloudflare Rocket Loader, e-posta gizleme...) HTML'i değiştiriyor, sayfa çalışmaz", yol, neden)
	v.hataKaydet(errors.New(m))
	v.yaz("%s", m)
	if v.ayar.Donusum != nil {
		v.ayar.Donusum(yol + ": " + neden)
	}
}

// reddet, istegi merkeze gondermeden kisa bir govdeyle yanitlar.
func (v *Vekil) reddet(w http.ResponseWriter, durum int) {
	v.reddedilen.Add(1)
	w.Header().Set("Content-Type", "text/plain; charset=utf-8")
	w.Header().Set("Cache-Control", "no-store")
	w.Header().Set("X-Content-Type-Options", "nosniff")
	w.WriteHeader(durum)
	_, _ = io.WriteString(w, http.StatusText(durum)+"\n")
}

func geriDongu(uzak string) bool {
	host, _, err := net.SplitHostPort(uzak)
	if err != nil {
		return false
	}
	ip := net.ParseIP(host)
	return ip != nil && ip.IsLoopback()
}

// onekAyir, yol "/<onek>/..." ise onekten sonrasini ("/" ile) dondurur.
// Onek sabit zamanli karsilastirilir.
func (v *Vekil) onekAyir(yol string) (string, bool) {
	if len(yol) < 2 || yol[0] != '/' {
		return "", false
	}
	ilk, kalan, bolu := strings.Cut(yol[1:], "/")
	if subtle.ConstantTimeCompare([]byte(ilk), []byte(v.onek)) != 1 || !bolu {
		return "", false
	}
	return "/" + kalan, true
}

// mutlakMi, yolun oneksiz kabul edilen yollardan olup olmadigini soyler.
func (v *Vekil) mutlakMi(yol string) bool {
	for _, m := range v.ayar.MutlakYollar {
		if strings.HasSuffix(m, "/") {
			if strings.HasPrefix(yol, m) && len(yol) > len(m) {
				return true
			}
		} else if yol == m {
			return true
		}
	}
	return false
}

// cerezGecerli, istekte bu vekilin oturum cerezi var mi (sabit zamanli).
func (v *Vekil) cerezGecerli(r *http.Request) bool {
	tamam := false
	for _, c := range r.Cookies() {
		if c.Name == CerezAdi && subtle.ConstantTimeCompare([]byte(c.Value), []byte(v.cerez)) == 1 {
			tamam = true
		}
	}
	return tamam
}

// ServeHTTP, sayfanin her istegini denetler ve merkeze iletir.
func (v *Vekil) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	if !geriDongu(r.RemoteAddr) {
		v.reddet(w, http.StatusForbidden)
		return
	}
	if r.Host != v.host {
		v.reddet(w, http.StatusForbidden)
		return
	}
	koken := r.Header.Get("Origin")
	if koken != "" && koken != v.koken {
		v.reddet(w, http.StatusForbidden)
		return
	}
	if s := r.Header.Get("Sec-Fetch-Site"); s != "" && s != "same-origin" && s != "none" {
		v.reddet(w, http.StatusForbidden)
		return
	}
	yolHam, sorgu, ok := masatunel.HedefBol(r.RequestURI)
	if !ok {
		v.reddet(w, http.StatusBadRequest)
		return
	}
	ws := masatunel.WebSocketMi(r)
	kalan, onekli := v.onekAyir(yolHam)
	if !onekli {
		if strings.HasPrefix(yolHam, "/cdn-cgi/") && v.cerezGecerli(r) {
			// Degistirilmis sayfanin (Rocket Loader) yukleyicisi: merkeze
			// gitmez, ama nedeni gorunur olsun.
			v.donustu(v.gunlukYolu(yolHam), "sayfa /cdn-cgi/ istedi")
			v.reddet(w, http.StatusNotFound)
			return
		}
		// Oneksiz: yalniz mutlak yollar, yalniz oturum cereziyle; WebSocket
		// ayrica tarayicinin Origin basligini ister.
		if !v.mutlakMi(yolHam) || !v.cerezGecerli(r) || (ws && koken == "") {
			if v.cerezGecerli(r) && yolHam != "/favicon.ico" { // favicon: tarayicinin kendi istegi
				v.yaz("sayfanın isteği reddedildi: 404 (%s %s: izinli mutlak yol değil)", r.Method, v.gunlukYolu(yolHam))
			}
			v.reddet(w, http.StatusNotFound)
			return
		}
		kalan = yolHam
	}
	if !masatunel.YolGecerli(kalan) || !masatunel.SorguGecerli(sorgu) {
		v.yaz("sayfanın isteği reddedildi: 404 (%s %s: yol ya da sorgu kurala uymuyor)", r.Method, v.gunlukYolu(kalan))
		v.reddet(w, http.StatusNotFound)
		return
	}
	if onekli {
		http.SetCookie(w, &http.Cookie{Name: CerezAdi, Value: v.cerez, Path: "/", HttpOnly: true, SameSite: http.SameSiteStrictMode})
	}
	w.Header().Set("Referrer-Policy", "no-referrer")
	if ws {
		v.wsAktar(w, r, kalan, sorgu)
		return
	}
	v.httpAktar(w, r, kalan, sorgu)
}

// tekrarlanabilir, merkezin 401'inden sonra yeniden denenebilen yontemlerdir.
func tekrarlanabilir(r *http.Request) bool {
	switch r.Method {
	case http.MethodGet, http.MethodHead, http.MethodOptions:
		return r.ContentLength <= 0
	}
	return false
}

// merkezHedefi, merkezde istenecek adrestir.
func merkezHedefi(b etkinBilet, yol, sorgu string, ws bool) (string, error) {
	u, err := protokol.MerkezAdresi(b.Merkez)
	if err != nil {
		return "", err
	}
	u.Path = u.Path + protokol.MasaYolu + yol
	u.RawQuery = sorgu
	if ws {
		if u.Scheme == "https" {
			u.Scheme = "wss"
		} else {
			u.Scheme = "ws"
		}
	}
	return u.String(), nil
}

// httpAktar, istegi merkeze iletir ve yaniti sinirli olarak akitir.
func (v *Vekil) httpAktar(w http.ResponseWriter, r *http.Request, yol, sorgu string) {
	if r.ContentLength > v.ayar.GovdeSiniri {
		v.reddet(w, http.StatusRequestEntityTooLarge)
		return
	}
	ctx, iptal := context.WithTimeout(r.Context(), v.ayar.IstekSuresi)
	defer iptal()
	b, err := v.biletAl(ctx)
	if err != nil {
		v.yaz("sayfanın isteği yanıtlanamadı: 503 (%s %s: bilet yok: %v)", r.Method, v.gunlukYolu(yol), err)
		v.reddet(w, http.StatusServiceUnavailable)
		return
	}
	yanit, err := v.ilet(ctx, b, r, yol, sorgu)
	if err == nil && yanit.StatusCode == http.StatusUnauthorized {
		v.biletDusur(b.Deger)
		if tekrarlanabilir(r) {
			yanit.Body.Close()
			v.yaz("merkez bileti reddetti (401, %s %s); taze biletle yeniden deneniyor", r.Method, v.gunlukYolu(yol))
			if b, err = v.biletAl(ctx); err != nil {
				v.yaz("sayfanın isteği yanıtlanamadı: 503 (%s %s: bilet yok: %v)", r.Method, v.gunlukYolu(yol), err)
				v.reddet(w, http.StatusServiceUnavailable)
				return
			}
			yanit, err = v.ilet(ctx, b, r, yol, sorgu)
		}
	}
	if err != nil {
		v.hataKaydet(err)
		v.yaz("merkeze iletilemedi (%s %s): %v", r.Method, v.gunlukYolu(yol), err)
		v.reddet(w, http.StatusBadGateway)
		return
	}
	defer yanit.Body.Close()
	if yanit.StatusCode >= 400 {
		v.yaz("merkez %d döndü (%s %s)", yanit.StatusCode, r.Method, v.gunlukYolu(yol))
	}
	if yanit.ContentLength > v.ayar.YanitSiniri {
		v.yaz("merkezin yanıtı çok büyük (%s, %d bayt)", v.gunlukYolu(yol), yanit.ContentLength)
		v.reddet(w, http.StatusBadGateway)
		return
	}
	// HTML ve JavaScript once tamamen okunur ve yolda degisip degismedigi
	// denetlenir (paket belgesi: "Govde butunlugu").
	var govde []byte
	if r.Method == http.MethodGet && yanit.StatusCode == http.StatusOK && masatunel.OzetliTur(yanit.Header.Get("Content-Type")) &&
		yanit.ContentLength <= masatunel.OzetSiniri {
		govde, err = io.ReadAll(io.LimitReader(yanit.Body, min(masatunel.OzetSiniri, v.ayar.YanitSiniri)+1))
		if err != nil {
			v.hataKaydet(err)
			v.yaz("merkezin yanıtı okunamadı (%s): %v", v.gunlukYolu(yol), err)
			v.reddet(w, http.StatusBadGateway)
			return
		}
		if int64(len(govde)) > v.ayar.YanitSiniri {
			v.reddet(w, http.StatusBadGateway)
			return
		}
		if int64(len(govde)) <= masatunel.OzetSiniri {
			if neden, degismis := GovdeDegismis(yanit.Header, govde); degismis {
				v.donustu(v.gunlukYolu(yol), neden)
				v.reddet(w, http.StatusBadGateway)
				return
			}
		}
	}
	masatunel.BaslikKopyala(w.Header(), yanit.Header, masatunel.YanitBasliklari)
	if v.ayar.IcerikPolitikasi != "" {
		w.Header().Set("Content-Security-Policy", v.ayar.IcerikPolitikasi)
	}
	w.WriteHeader(yanit.StatusCode)
	if r.Method == http.MethodHead {
		return
	}
	if govde != nil {
		if _, err := w.Write(govde); err != nil {
			return
		}
		if int64(len(govde)) <= masatunel.OzetSiniri {
			return
		}
	}
	if err := akit(w, yanit.Body, v.ayar.YanitSiniri-int64(len(govde))); err != nil {
		panic(http.ErrAbortHandler) // yarim yanit: baglanti kesilir
	}
}

// GovdeDegismis (Asama 7.5 duzeltmesi), merkezden gelen HTML ya da
// JavaScript govdesinin yolda degisip degismedigini soyler: merkez ozet
// yolladiysa (masatunel.GovdeOzetiBasligi) govde ozetle karsilastirilir;
// ozetsiz (eski merkez) HTML'de ara katman izi aranir.
func GovdeDegismis(baslik http.Header, govde []byte) (neden string, degismis bool) {
	if ozet := baslik.Get(masatunel.GovdeOzetiBasligi); ozet != "" {
		if masatunel.OzetDegeri(govde) != strings.TrimSpace(ozet) {
			return "gövde özeti uymuyor", true
		}
		return "", false
	}
	if t, _, _ := strings.Cut(baslik.Get("Content-Type"), ";"); strings.EqualFold(strings.TrimSpace(t), "text/html") {
		if iz, ok := masatunel.HTMLDonusmus(govde); ok {
			return "HTML'de değişiklik izi " + strconv.Quote(iz), true
		}
	}
	return "", false
}

// ilet, tek istegi merkeze yollar.
func (v *Vekil) ilet(ctx context.Context, b etkinBilet, r *http.Request, yol, sorgu string) (*http.Response, error) {
	hedef, err := merkezHedefi(b, yol, sorgu, false)
	if err != nil {
		return nil, err
	}
	var govde io.Reader = http.NoBody
	if r.Body != nil && r.ContentLength != 0 {
		govde = io.LimitReader(r.Body, v.ayar.GovdeSiniri+1)
	}
	istek, err := http.NewRequestWithContext(ctx, r.Method, hedef, govde)
	if err != nil {
		return nil, err
	}
	if r.ContentLength > 0 {
		istek.ContentLength = r.ContentLength
	}
	masatunel.BaslikKopyala(istek.Header, r.Header, masatunel.IstekBasliklari)
	istek.Header.Set(protokol.BaslikBilet, b.Deger)
	v.istek.Add(1)
	return v.http.Do(istek)
}

// akit, govdeyi parca parca yazar ve bosaltir; sinir asilirsa hata doner.
func akit(w http.ResponseWriter, r io.Reader, sinir int64) error {
	denetci := http.NewResponseController(w)
	tampon := make([]byte, 32<<10)
	var toplam int64
	for {
		n, err := r.Read(tampon)
		if n > 0 {
			toplam += int64(n)
			if toplam > sinir {
				return errors.New("yanıt sınırı aşıldı")
			}
			if _, yerr := w.Write(tampon[:n]); yerr != nil {
				return yerr
			}
			_ = denetci.Flush()
		}
		if errors.Is(err, io.EOF) {
			return nil
		}
		if err != nil {
			return err
		}
	}
}

// wsYerAl, es zamanli WebSocket sinirini uygular.
func (v *Vekil) wsYerAl(iptal context.CancelCauseFunc) (*wsKaydi, bool) {
	v.mu.Lock()
	defer v.mu.Unlock()
	if v.kapandi || len(v.ws) >= v.ayar.EnCokWS {
		return nil, false
	}
	k := &wsKaydi{iptal: iptal}
	v.ws[k] = struct{}{}
	return k, true
}

func (v *Vekil) wsBirak(k *wsKaydi) {
	v.mu.Lock()
	delete(v.ws, k)
	v.mu.Unlock()
}

// merkezWS, merkeze bilet basligiyla WebSocket acar.
func (v *Vekil) merkezWS(ctx context.Context, b etkinBilet, yol, sorgu string) (*websocket.Conn, *http.Response, error) {
	hedef, err := merkezHedefi(b, yol, sorgu, true)
	if err != nil {
		return nil, nil, err
	}
	baslik := http.Header{}
	baslik.Set(protokol.BaslikBilet, b.Deger)
	dctx, iptal := context.WithTimeout(ctx, merkezBaglanma)
	defer iptal()
	v.istek.Add(1)
	return websocket.Dial(dctx, hedef, &websocket.DialOptions{HTTPClient: v.http, HTTPHeader: baslik, CompressionMode: websocket.CompressionDisabled})
}

// wsAktar, sayfanin WebSocket'ini merkeze aktarir.
func (v *Vekil) wsAktar(w http.ResponseWriter, r *http.Request, yol, sorgu string) {
	ctx, iptal := context.WithCancelCause(context.Background())
	defer iptal(nil)
	k, ok := v.wsYerAl(iptal)
	if !ok {
		v.reddet(w, http.StatusTooManyRequests)
		return
	}
	defer v.wsBirak(k)
	b, err := v.biletAl(r.Context())
	if err != nil {
		v.yaz("WebSocket açılamadı: 503 (%s: bilet yok: %v)", v.gunlukYolu(yol), err)
		v.reddet(w, http.StatusServiceUnavailable)
		return
	}
	merkez, yanit, err := v.merkezWS(ctx, b, yol, sorgu)
	if err != nil && yanit != nil && yanit.StatusCode == http.StatusUnauthorized {
		v.biletDusur(b.Deger)
		v.yaz("merkez WebSocket biletini reddetti (401, %s); taze biletle yeniden deneniyor", v.gunlukYolu(yol))
		if b, err = v.biletAl(r.Context()); err != nil {
			v.yaz("WebSocket açılamadı: 503 (%s: bilet yok: %v)", v.gunlukYolu(yol), err)
			v.reddet(w, http.StatusServiceUnavailable)
			return
		}
		merkez, yanit, err = v.merkezWS(ctx, b, yol, sorgu)
	}
	if err != nil {
		durum := http.StatusBadGateway
		if yanit != nil && yanit.StatusCode >= 400 && yanit.StatusCode < 600 {
			durum = yanit.StatusCode // 401, 404, 405, 429... sayfaya aynen
		}
		if durum == http.StatusBadGateway {
			v.hataKaydet(err)
		}
		merkezDurum := "merkezden yanıt yok"
		if yanit != nil {
			merkezDurum = "merkez " + strconv.Itoa(yanit.StatusCode)
		}
		v.yaz("WebSocket merkeze açılamadı (%s; %s; sayfaya %d): %v", v.gunlukYolu(yol), merkezDurum, durum, err)
		v.reddet(w, durum)
		return
	}
	sayfa, err := websocket.Accept(w, r, &websocket.AcceptOptions{CompressionMode: websocket.CompressionDisabled})
	if err != nil {
		v.yaz("sayfanın WebSocket el sıkışması kabul edilemedi (%s): %v", v.gunlukYolu(yol), err)
		_ = merkez.Close(websocket.StatusGoingAway, "")
		return
	}
	basla := time.Now()
	v.yaz("WebSocket açıldı (%s)", v.gunlukYolu(yol))
	sinir := v.ayar.Sinir
	if v.ayar.Dokunus != nil {
		sinir.Suz = func(tur websocket.MessageType, veri []byte) (bool, []byte) {
			return v.dokunusSuz(b.DokunusKaniti, tur, veri)
		}
	}
	s := masatunel.Aktar(ctx, sayfa, merkez, sinir)
	kim := map[string]string{masatunel.NedenA: "sayfa", masatunel.NedenB: "merkez"}[s.Neden]
	if kim == "" {
		kim = s.Neden
	}
	v.yaz("WebSocket kapandı (%s, kapatan %s, kod %d%s, %s)", v.gunlukYolu(yol), kim, s.Kod, masatunel.AciklamaEki(s.Aciklama), time.Since(basla).Round(time.Second))
}

// dokunusSuz, sayfadan merkeze giden iletide elle verilen onayi arar ve
// arkasinda gercek bir basma olup olmadigina bakar (masatunel.Sinir.Suz).
// Reddetme ve sesle onay her zaman gecer (sesin kurallari paneldedir).
// Reddedilen onaya sayfanin tanidigi masa_onay_red ile yanit verilir.
func (v *Vekil) dokunusSuz(kip string, tur websocket.MessageType, veri []byte) (bool, []byte) {
	v.mu.Lock()
	if v.bilet != nil { // uzun suren baglantida ayar degisikligi yeni biletle gelir
		kip = v.bilet.DokunusKaniti
	}
	v.mu.Unlock()
	if kip == DokunusKapali || tur != websocket.MessageText { // panel yalniz metin iletisi okur
		return true, nil
	}
	id, onay := elleOnay(veri)
	if !onay {
		return true, nil
	}
	ne := "hiç görülmedi"
	if son := v.ayar.Dokunus(); !son.IsZero() {
		gecen := time.Since(son)
		if gecen <= DokunusSuresi {
			v.yaz("elle onay: gerçek basma görüldü (%d ms önce)", gecen.Milliseconds())
			return true, nil
		}
		ne = "son gerçek basma " + gecen.Round(time.Second).String() + " önce"
	}
	if kip == "" || kip == DokunusIzle {
		v.yaz("elle onay: gerçek basma görülmedi (%s); kip izle, onay iletildi", ne)
		return true, nil
	}
	v.yaz("elle onay REDDEDİLDİ: gerçek basma görülmedi (%s)", ne)
	yanit, _ := json.Marshal(struct {
		T     string          `json:"t"`
		ID    json.RawMessage `json:"id,omitempty"`
		Kod   string          `json:"kod"`
		Metin string          `json:"metin"`
	}{"masa_onay_red", id, "dokunus", "Gerçek tıklama görülmedi. Konsoldan ya da Slack'ten onaylayın."})
	return false, yanit
}

// elleOnay, iletinin sesle verilmemis bir onay (onay_yanit, karar izin) olup
// olmadigini ve kartin kimligini soyler. Sayfa yalniz JSON nesnesi yollar;
// ayristirilamayan ileti guvenli yonde onay sayilir. Alan adlari haritadan
// birebir okunur (yapi etiketleri buyuk/kucuk harf ayirmaz, panel ayirir).
func elleOnay(veri []byte) (id json.RawMessage, onay bool) {
	var m map[string]json.RawMessage
	if json.Unmarshal(veri, &m) != nil {
		return nil, true
	}
	metin := func(ad string) string {
		var s string
		_ = json.Unmarshal(m[ad], &s)
		return s
	}
	return m["id"], metin("t") == "onay_yanit" && metin("karar") == "izin" && metin("kaynak") != "ses"
}

// biletAl, gecerli bileti dondurur; yoksa (ayni anda tek istekle) alir.
func (v *Vekil) biletAl(ctx context.Context) (etkinBilet, error) {
	for {
		v.mu.Lock()
		if v.bilet != nil && time.Now().Before(v.bilet.bitis) {
			b := *v.bilet
			v.mu.Unlock()
			return b, nil
		}
		if k := v.aliniyor; k != nil {
			v.mu.Unlock()
			select {
			case <-k:
			case <-ctx.Done():
				return etkinBilet{}, ctx.Err()
			}
			v.mu.Lock()
			yeniHata := v.bilet == nil && !v.sonHataAni.IsZero() && time.Since(v.sonHataAni) < biletHataBekleme
			h := v.sonHata
			v.mu.Unlock()
			if yeniHata {
				return etkinBilet{}, errors.New(h)
			}
			continue
		}
		k := make(chan struct{})
		v.aliniyor = k
		v.mu.Unlock()
		b, err := v.ayar.Bilet(ctx, "")
		if err == nil {
			err = biletDenetle(b)
		}
		v.mu.Lock()
		v.aliniyor = nil
		close(k)
		if err != nil {
			v.sonHata, v.sonHataAni = err.Error(), time.Now()
			v.mu.Unlock()
			v.yaz("bilet alınamadı: %v", err)
			return etkinBilet{}, err
		}
		e := &etkinBilet{Bilet: b, bitis: time.Now().Add(b.Sure)}
		v.bilet = e
		v.sonHata = ""
		v.mu.Unlock()
		v.uyar()
		return *e, nil
	}
}

// biletDenetle, kaynagin verdigi biletin bicimini denetler.
func biletDenetle(b Bilet) error {
	if b.Deger == "" || b.Sure <= 0 {
		return errors.New("bilet boş ya da süresiz")
	}
	if _, err := protokol.MerkezAdresi(b.Merkez); err != nil {
		return err
	}
	return nil
}

// biletDusur, merkez 401 dediginde o bileti (hala gecerli bilet oysa) atar.
func (v *Vekil) biletDusur(deger string) {
	v.mu.Lock()
	if v.bilet != nil && v.bilet.Deger == deger {
		v.bilet = nil
	}
	v.mu.Unlock()
	if v.ayar.BiletDustu != nil {
		v.ayar.BiletDustu(deger)
	}
	v.uyar()
}

// MerkezGet (Asama 7.5), vekilsiz dogrudan merkeze biletli GET istegidir:
// {Merkez}/masa{yol} (ornek yol "/masa/ayar" → /pwa/ajan/masa/masa/ayar).
// Merkez adresi vekilinkiyle ayni kurallarla denetlenir (HTTPS; duz HTTP
// yalniz geri donguye); bilet yalniz X-Maestro-Bilet basligiyla gider.
// hc bossa vekilin varsayilan istemcisi (yonlendirme izlenmez) kullanilir.
func MerkezGet(ctx context.Context, hc *http.Client, b Bilet, yol string) (*http.Response, error) {
	if err := biletDenetle(b); err != nil {
		return nil, err
	}
	if !masatunel.YolGecerli(yol) {
		return nil, fmt.Errorf("geçersiz yol: %q", yol)
	}
	if hc == nil {
		hc = varsayilanHTTP()
		hc.CheckRedirect = func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }
	}
	hedef, err := merkezHedefi(etkinBilet{Bilet: b}, yol, "", false)
	if err != nil {
		return nil, err
	}
	istek, err := http.NewRequestWithContext(ctx, http.MethodGet, hedef, nil)
	if err != nil {
		return nil, err
	}
	istek.Header.Set(protokol.BaslikBilet, b.Deger)
	istek.Header.Set("Accept", "application/json")
	return hc.Do(istek)
}

func (v *Vekil) uyar() {
	select {
	case v.degisti <- struct{}{}:
	default:
	}
}

// yenilemeZamani, bilet icin yenileme anidir: bitisten payi kadar once
// (en cok omrun ucte biri kadar once).
func (v *Vekil) yenilemeZamani(b *etkinBilet) time.Time {
	pay := v.ayar.YenilemePayi
	if ucte := b.Sure / 3; pay > ucte {
		pay = ucte
	}
	return b.bitis.Add(-pay)
}

// yenilemeDongusu, gecerli bileti bitmeden yeniler. Yenileme reddedilirse
// (bilet_gecersiz) taze bilet alir; ag hatasinda kisa araliklarla dener,
// bilet biterse atar (sonraki istek taze bilet alir).
func (v *Vekil) yenilemeDongusu() {
	deneme := 0
	for {
		v.mu.Lock()
		b := v.bilet
		v.mu.Unlock()
		var bekle <-chan time.Time
		var t *time.Timer
		if b != nil {
			zaman := v.yenilemeZamani(b)
			if deneme > 0 {
				zaman = time.Now().Add(time.Duration(min(deneme, 6)) * 5 * time.Second)
			}
			t = time.NewTimer(time.Until(zaman))
			bekle = t.C
		}
		durdur := func() {
			if t != nil {
				t.Stop()
			}
		}
		select {
		case <-v.kapat:
			durdur()
			return
		case <-v.degisti:
			durdur()
			deneme = 0
			continue
		case <-bekle:
		}
		v.mu.Lock()
		gecerli := v.bilet == b
		v.mu.Unlock()
		if !gecerli {
			deneme = 0
			continue
		}
		ctx, iptal := context.WithTimeout(context.Background(), merkezBaglanma)
		yeni, err := v.ayar.Bilet(ctx, b.Deger)
		var bh *BiletHatasi
		if errors.As(err, &bh) && bh.Kod == protokol.HataBiletGecersiz {
			yeni, err = v.ayar.Bilet(ctx, "")
		}
		iptal()
		if err == nil {
			err = biletDenetle(yeni)
		}
		v.mu.Lock()
		if err != nil {
			v.sonHata, v.sonHataAni = err.Error(), time.Now()
			if v.bilet == b && !time.Now().Before(b.bitis) {
				v.bilet = nil
			}
			v.mu.Unlock()
			v.yaz("bilet yenilenemedi: %v", err)
			deneme++
			continue
		}
		if v.bilet == b || v.bilet == nil {
			v.bilet = &etkinBilet{Bilet: yeni, bitis: time.Now().Add(yeni.Sure)}
		}
		v.sonHata = ""
		v.mu.Unlock()
		v.yenileme.Add(1)
		deneme = 0
	}
}

// DonusumHatasi (Asama 7.5 duzeltmesi), merkezden gelen sayfanin yolda
// degistirildigini bildirir (GirisDenetle).
type DonusumHatasi struct {
	// Neden, kisa aciklamadir (onek ve bilet icermez).
	Neden string
}

func (h *DonusumHatasi) Error() string {
	return "masa sayfası yolda değiştirilmiş (" + h.Neden + ")"
}

// GirisBilgisi, GirisDenetle'nin gunluk icin ozetidir (gizli deger icermez).
type GirisBilgisi struct {
	// Bayt, govdenin boyutu; Ozetli, merkez govde ozeti yolladi.
	Bayt   int
	Ozetli bool
	// CacheControl, merkezden gelen Cache-Control (no-transform var mi).
	CacheControl string
}

func (g GirisBilgisi) String() string {
	o := "merkez gövde özeti yollamadı (eski merkez)"
	if g.Ozetli {
		o = "merkez gövde özeti yolladı"
	}
	return fmt.Sprintf("%d bayt, %s, Cache-Control %q", g.Bayt, o, g.CacheControl)
}

// GirisDenetle (Asama 7.5 duzeltmesi), masa sayfasinin girisini
// ({Merkez}/masa/?masa=1) vekilsiz, biletle ister ve govdenin yolda
// degisip degismedigini denetler (GovdeDegismis). Degismisse
// *DonusumHatasi, ulasilamazsa ya da merkez 200 donmezse diger hatalar
// doner. Pencere gosterilmeden once (on denetim) cagrilir.
func GirisDenetle(ctx context.Context, hc *http.Client, b Bilet) (GirisBilgisi, error) {
	var g GirisBilgisi
	if err := biletDenetle(b); err != nil {
		return g, err
	}
	if hc == nil {
		hc = varsayilanHTTP()
		hc.CheckRedirect = func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }
	}
	hedef, err := merkezHedefi(etkinBilet{Bilet: b}, "/", "masa=1", false)
	if err != nil {
		return g, err
	}
	istek, err := http.NewRequestWithContext(ctx, http.MethodGet, hedef, nil)
	if err != nil {
		return g, err
	}
	istek.Header.Set(protokol.BaslikBilet, b.Deger)
	istek.Header.Set("Accept", "text/html,application/xhtml+xml,*/*;q=0.8")
	y, err := hc.Do(istek)
	if err != nil {
		return g, err
	}
	defer y.Body.Close()
	g.CacheControl = strings.Join(y.Header.Values("Cache-Control"), ", ")
	if y.StatusCode != http.StatusOK {
		return g, fmt.Errorf("masa sayfası: merkez %d döndü", y.StatusCode)
	}
	govde, err := io.ReadAll(io.LimitReader(y.Body, masatunel.OzetSiniri+1))
	if err != nil {
		return g, err
	}
	g.Bayt = len(govde)
	g.Ozetli = y.Header.Get(masatunel.GovdeOzetiBasligi) != ""
	if len(govde) > masatunel.OzetSiniri {
		return g, nil
	}
	if neden, degismis := GovdeDegismis(y.Header, govde); degismis {
		return g, &DonusumHatasi{Neden: neden}
	}
	return g, nil
}
