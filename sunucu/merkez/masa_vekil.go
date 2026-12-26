package merkez

import (
	"bufio"
	"context"
	"errors"
	"fmt"
	"io"
	"net"
	"net/http"
	"net/url"
	"os"
	"strconv"
	"strings"
	"time"

	"github.com/coder/websocket"

	"github.com/ubden/maestro/masatunel"
	"github.com/ubden/maestro/protokol"
)

// Masa tuneli (Asama 7.3), merkez tarafi: /pwa/ajan/masa/* (tunel oneki
// olmadan /masa/*) isteklerini bilete gore dogrular ve yalniz izin
// listesindeki yollari panele iletir. Panel yapilandirilmamissa butun agac
// 404 doner ve bilet istekleri masa_yok alir.
//
// Siralama: yapilandirma (404) -> bilet (401, ayrinti yok) -> hedef ve izin
// listesi (404 / 405) -> ajan basina istek siniri (429) -> iletim. Boylece
// bileti olmayan biri izin listesini de yoklayamaz.

const (
	masaVarsayilanYanitSiniri = 64 << 20 // VAD/onnxruntime dosyalari ~10-20 MiB
	masaVarsayilanGovdeSiniri = 1 << 20
	masaVarsayilanIstekSuresi = 5 * time.Minute
	masaVarsayilanDenetim     = time.Second
	masaPanelBaglanmaSuresi   = 15 * time.Second
)

// masaTuneli, merkezin masa tuneli ayarlari ve durumudur.
type masaTuneli struct {
	panel          *url.URL
	anahtarDosyasi string
	kurallar       []masaKurali
	depo           *masaDeposu
	http           *http.Client
	sinir          masatunel.Sinir
	yanitSiniri    int64
	govdeSiniri    int64
	istekSuresi    time.Duration
}

// masaKur, ayardan masa tunelini kurar; panel verilmemisse nil (kapali).
func masaKur(a *Ayar) (*masaTuneli, error) {
	if strings.TrimSpace(a.MasaPanel) == "" {
		return nil, nil
	}
	u, err := url.Parse(strings.TrimSpace(a.MasaPanel))
	if err != nil || u.Host == "" || (u.Scheme != "http" && u.Scheme != "https") || u.RawQuery != "" || u.Fragment != "" || u.User != nil {
		return nil, fmt.Errorf("masa paneli adresi geçersiz: %q (örnek: http://127.0.0.1:8081)", a.MasaPanel)
	}
	u.Path = strings.TrimRight(u.Path, "/")
	if a.MasaPanelAnahtarDosyasi == "" {
		return nil, errors.New("masa paneli verildi ama panelin yerel anahtar dosyası verilmedi")
	}
	metin := a.MasaIzinleri
	if strings.TrimSpace(metin) == "" {
		metin = VarsayilanMasaIzinleri
	}
	kurallar, err := masaIzinleriCoz(metin)
	if err != nil {
		return nil, err
	}
	t := &masaTuneli{
		panel: u, anahtarDosyasi: a.MasaPanelAnahtarDosyasi, kurallar: kurallar,
		depo:        yeniMasaDeposu(a.Simdi, a.MasaBiletOmru, a.MasaEnCokWS),
		http:        a.MasaHTTP,
		sinir:       masatunel.Sinir{IletiSiniri: a.MasaIletiSiniri, BostaSure: a.MasaBostaSure, Nabiz: a.MasaNabiz},
		yanitSiniri: a.MasaYanitSiniri, govdeSiniri: a.MasaGovdeSiniri, istekSuresi: a.MasaIstekSuresi,
	}
	if t.yanitSiniri <= 0 {
		t.yanitSiniri = masaVarsayilanYanitSiniri
	}
	if t.govdeSiniri <= 0 {
		t.govdeSiniri = masaVarsayilanGovdeSiniri
	}
	if t.istekSuresi <= 0 {
		t.istekSuresi = masaVarsayilanIstekSuresi
	}
	if t.http == nil {
		tr := http.DefaultTransport.(*http.Transport).Clone()
		tr.Proxy = nil // panel ayni cihazda; ortamdaki vekil kullanilmaz
		tr.DisableCompression = true
		tr.ResponseHeaderTimeout = 30 * time.Second
		t.http = &http.Client{Transport: tr}
	}
	// Yonlendirme izlenmez: Location atilir, panelin yonlendirmesi sayfaya ulasmaz.
	hc := *t.http
	hc.CheckRedirect = func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }
	t.http = &hc
	return t, nil
}

// panelYerelMi, panel adresinin geri dongu olup olmadigini soyler (degilse
// yerel anahtar agdan gecer; gunluge uyari yazilir).
func (t *masaTuneli) panelYerelMi() bool {
	if t.panel.Hostname() == "localhost" {
		return true
	}
	ip := net.ParseIP(t.panel.Hostname())
	return ip != nil && ip.IsLoopback()
}

// anahtar, panelin yerel anahtarini dosyadan okur (her istekte; panel
// anahtari ilk acilista uretir, merkez panelden once baslayabilir).
func (t *masaTuneli) anahtar() (string, error) {
	ham, err := os.ReadFile(t.anahtarDosyasi)
	if err != nil {
		return "", err
	}
	a := strings.TrimSpace(string(ham))
	if len(a) < 16 {
		return "", errors.New("panel anahtarı boş ya da kısa")
	}
	for i := 0; i < len(a); i++ {
		if a[i] < 0x21 || a[i] > 0x7e {
			return "", errors.New("panel anahtarında geçersiz karakter")
		}
	}
	return a, nil
}

// hedef, panelde istenecek adrestir. yol ve sorgu masatunel kurallarindan
// gecmistir (yalniz ayrilmamis harfler), bu yuzden kodlama degistirmez.
func (t *masaTuneli) hedef(yol, sorgu string, ws bool) string {
	u := *t.panel
	u.Path = u.Path + yol
	u.RawPath = ""
	u.RawQuery = sorgu
	if ws {
		switch u.Scheme {
		case "http":
			u.Scheme = "ws"
		case "https":
			u.Scheme = "wss"
		}
	}
	return u.String()
}

// masaHedefi, istegin masa agacina ait olup olmadigini ham istek hedefinden
// (RequestURI; yol temizlenmeden ve kodlama cozulmeden) anlar ve onekten
// sonrasini dondurur. Mutlak bicimli hedef masa agacindaysa bos hedefle
// masaya yonlendirilir (iletilmez, 404 alir).
func masaHedefi(r *http.Request) (kalan string, masa bool) {
	onekler := [...]string{protokol.YolOneki + protokol.MasaYolu, protokol.MasaYolu}
	ham := r.RequestURI
	if !strings.HasPrefix(ham, "/") {
		yol := r.URL.Path
		for _, o := range onekler {
			if yol == o || strings.HasPrefix(yol, o+"/") {
				return "", true
			}
		}
		return "", false
	}
	for _, o := range onekler {
		if k, ok := strings.CutPrefix(ham, o); ok && (k == "" || k[0] == '/' || k[0] == '?') {
			return k, true
		}
	}
	return "", false
}

// masaBasliklari, panele giden istege masa kimligini ve panelin yerel
// anahtarini ekler (istemciden gelen ayni adli basliklar zaten atilmistir).
func masaBasliklari(h http.Header, aile *masaAile, anahtar string) {
	h.Set(protokol.BaslikMasa, aile.ajanID)
	h.Set(protokol.BaslikMasaOturum, strconv.FormatUint(uint64(aile.oturum), 10))
	h.Set(protokol.BaslikYerel, anahtar)
}

// masaYetkisiz, bilet yoksa, gecersizse ya da suresi dolmussa doner;
// govde nedeni soylemez.
func masaYetkisiz(w http.ResponseWriter) {
	hataYaz(w, http.StatusUnauthorized, protokol.HataYetkisiz)
}

// donusumsuzYazici, masa agacindaki her yanitin Cache-Control'una
// no-transform ekler (hata yanitlari dahil): aradaki Cloudflare (Rocket
// Loader, e-posta gizleme...) govdeyi degistirmesin (masatunel.DonusumYok).
// WebSocket (Hijack) ve akitma (Flush) icin alttaki yaziciya ulasilir.
type donusumsuzYazici struct {
	http.ResponseWriter
	yazildi bool
}

func (d *donusumsuzYazici) WriteHeader(durum int) {
	if !d.yazildi && durum >= 200 {
		d.yazildi = true
		h := d.Header()
		h.Set("Cache-Control", masatunel.DonusumYok(strings.Join(h.Values("Cache-Control"), ", ")))
	}
	d.ResponseWriter.WriteHeader(durum)
}

func (d *donusumsuzYazici) Write(b []byte) (int, error) {
	if !d.yazildi {
		d.WriteHeader(http.StatusOK)
	}
	return d.ResponseWriter.Write(b)
}

// Unwrap, http.ResponseController icindir (Flush, Hijack).
func (d *donusumsuzYazici) Unwrap() http.ResponseWriter { return d.ResponseWriter }

// Hijack, websocket.Accept icindir.
func (d *donusumsuzYazici) Hijack() (net.Conn, *bufio.ReadWriter, error) {
	return http.NewResponseController(d.ResponseWriter).Hijack()
}

// Flush, akitma icindir.
func (d *donusumsuzYazici) Flush() { _ = http.NewResponseController(d.ResponseWriter).Flush() }

// masaIsle, masa agacindaki her istegin girisidir.
func (m *Merkez) masaIsle(w http.ResponseWriter, r *http.Request, kalan string) {
	w = &donusumsuzYazici{ResponseWriter: w}
	t := m.masa
	if t == nil {
		hataYaz(w, http.StatusNotFound, "bulunamadi")
		return
	}
	aile := t.depo.dogrula(r.Header.Get(protokol.BaslikBilet))
	if aile == nil || m.baglantiBul(aile.ajanID) != aile.bag {
		masaYetkisiz(w)
		return
	}
	if k := m.depo.bul(aile.ajanID); k == nil || k.Durum != protokol.DurumEtkin {
		masaYetkisiz(w)
		return
	} else if !k.izinleri().Masa {
		// Izin kapaninca aileler zaten iptal edilir; bu, yaris icin ikinci kapidir.
		hataYaz(w, http.StatusForbidden, protokol.HataMasaIzinYok)
		return
	}
	yol, sorgu, ok := masatunel.HedefBol(kalan)
	if !ok || !masatunel.YolGecerli(yol) || !masatunel.SorguGecerli(sorgu) {
		hataYaz(w, http.StatusNotFound, "bulunamadi")
		return
	}
	ws := masatunel.WebSocketMi(r)
	yontem := r.Method
	if ws {
		yontem = YontemWS
	}
	yolVar, izinli := masaIzni(t.kurallar, yontem, yol)
	if !yolVar {
		hataYaz(w, http.StatusNotFound, "bulunamadi")
		return
	}
	if !izinli {
		hataYaz(w, http.StatusMethodNotAllowed, "yontem_yok")
		return
	}
	if !t.depo.istekler.izinVer(aile.ajanID) {
		w.Header().Set("Retry-After", "60")
		hataYaz(w, http.StatusTooManyRequests, protokol.HataCokFazlaIstek)
		return
	}
	if ws {
		m.masaWSAktar(w, r, aile, yol, sorgu)
		return
	}
	m.masaHTTPAktar(w, r, aile, yol, sorgu)
}

// masaHTTPAktar, istegi panele iletir ve yaniti sinirli olarak akitir.
func (m *Merkez) masaHTTPAktar(w http.ResponseWriter, r *http.Request, aile *masaAile, yol, sorgu string) {
	t := m.masa
	anahtar, err := t.anahtar()
	if err != nil {
		m.gunluk.Printf("masa: panelin yerel anahtarı okunamadı: %v", err)
		hataYaz(w, http.StatusBadGateway, "panel_yok")
		return
	}
	if r.ContentLength > t.govdeSiniri {
		hataYaz(w, http.StatusRequestEntityTooLarge, "govde_buyuk")
		return
	}
	ctx, iptal := context.WithTimeout(r.Context(), t.istekSuresi)
	defer iptal()
	var govde io.Reader = http.NoBody
	if r.Body != nil && r.ContentLength != 0 {
		govde = http.MaxBytesReader(w, r.Body, t.govdeSiniri)
	}
	istek, err := http.NewRequestWithContext(ctx, r.Method, t.hedef(yol, sorgu, false), govde)
	if err != nil {
		m.icHata(w, "masa isteği kurulamadı", err)
		return
	}
	if r.ContentLength > 0 {
		istek.ContentLength = r.ContentLength
	}
	masatunel.BaslikKopyala(istek.Header, r.Header, masatunel.IstekBasliklari)
	masaBasliklari(istek.Header, aile, anahtar)
	yanit, err := t.http.Do(istek)
	if err != nil {
		var mb *http.MaxBytesError
		if errors.As(err, &mb) {
			hataYaz(w, http.StatusRequestEntityTooLarge, "govde_buyuk")
			return
		}
		m.gunluk.Printf("masa: panele ulaşılamadı (%s %s): %v", r.Method, yol, err)
		hataYaz(w, http.StatusBadGateway, "panel_yok")
		return
	}
	defer yanit.Body.Close()
	if yanit.ContentLength > t.yanitSiniri {
		hataYaz(w, http.StatusBadGateway, "yanit_buyuk")
		return
	}
	// HTML ve JavaScript: govde once okunur, ozeti basliga yazilir (vekil,
	// aradaki katmanin govdeyi degistirmedigini dogrular). Govde
	// OzetSiniri'ni asarsa ozetsiz akar.
	var bas []byte
	ozet := ""
	if yanit.StatusCode == http.StatusOK && r.Method == http.MethodGet && masatunel.OzetliTur(yanit.Header.Get("Content-Type")) &&
		yanit.ContentLength <= masatunel.OzetSiniri {
		b, err := io.ReadAll(io.LimitReader(yanit.Body, masatunel.OzetSiniri+1))
		if err != nil {
			m.gunluk.Printf("masa: panelin yanıtı okunamadı (%s): %v", yol, err)
			hataYaz(w, http.StatusBadGateway, "panel_yok")
			return
		}
		if int64(len(b)) > t.yanitSiniri {
			hataYaz(w, http.StatusBadGateway, "yanit_buyuk")
			return
		}
		bas = b
		if len(b) <= masatunel.OzetSiniri {
			ozet = masatunel.OzetDegeri(b)
		}
	}
	masatunel.BaslikKopyala(w.Header(), yanit.Header, masatunel.YanitBasliklari)
	if ozet != "" {
		w.Header().Set(masatunel.GovdeOzetiBasligi, ozet)
	}
	w.WriteHeader(yanit.StatusCode)
	if r.Method == http.MethodHead {
		return
	}
	if len(bas) > 0 {
		if _, err := w.Write(bas); err != nil {
			return
		}
	}
	if err := sinirliAkit(w, yanit.Body, t.yanitSiniri-int64(len(bas))); err != nil {
		// Baslik gitti; baglanti kesilerek yarim yanit belli edilir.
		panic(http.ErrAbortHandler)
	}
}

// errYanitBuyuk, yanit sinirdan buyuk oldugunda doner.
var errYanitBuyuk = errors.New("yanıt sınırı aşıldı")

// sinirliAkit, govdeyi parca parca yazar ve her parcada bosaltir (buyuk
// statik dosyalar bellege alinmaz); sinir asilirsa hata doner.
func sinirliAkit(w http.ResponseWriter, r io.Reader, sinir int64) error {
	denetci := http.NewResponseController(w)
	tampon := make([]byte, 32<<10)
	var toplam int64
	for {
		n, err := r.Read(tampon)
		if n > 0 {
			toplam += int64(n)
			if toplam > sinir {
				return errYanitBuyuk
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

// masaWSAktar, panele WebSocket acar, istemcinin el sikismasini kabul eder
// ve iki yonlu aktarir. Bilet ailesinin suresi dolunca, aile iptal edilince
// (ajan koptu, kimlik iptal) ya da merkez kapaninca iki uc da kapanir.
func (m *Merkez) masaWSAktar(w http.ResponseWriter, r *http.Request, aile *masaAile, yol, sorgu string) {
	t := m.masa
	anahtar, err := t.anahtar()
	if err != nil {
		m.gunluk.Printf("masa: panelin yerel anahtarı okunamadı: %v", err)
		hataYaz(w, http.StatusBadGateway, "panel_yok")
		return
	}
	ctx, iptal := context.WithCancelCause(context.Background())
	defer iptal(nil)
	ws, ok := t.depo.wsKaydet(aile, iptal)
	if !ok {
		w.Header().Set("Retry-After", "5")
		hataYaz(w, http.StatusTooManyRequests, protokol.HataCokFazlaIstek)
		return
	}
	defer t.depo.wsSil(ws)
	go func() {
		select {
		case <-m.kapandi:
			iptal(&masatunel.Kapanis{Kod: websocket.StatusGoingAway, Aciklama: "merkez_kapaniyor"})
		case <-ctx.Done():
		}
	}()
	baslik := http.Header{}
	masaBasliklari(baslik, aile, anahtar)
	dctx, dIptal := context.WithTimeout(ctx, masaPanelBaglanmaSuresi)
	panel, _, err := websocket.Dial(dctx, t.hedef(yol, sorgu, true), &websocket.DialOptions{
		HTTPClient: t.http, HTTPHeader: baslik, CompressionMode: websocket.CompressionDisabled,
	})
	dIptal()
	if err != nil {
		m.gunluk.Printf("masa: panelin WebSocket'i açılamadı (%s, %s): %v", aile.ajanID, yol, err)
		hataYaz(w, http.StatusBadGateway, "panel_yok")
		return
	}
	istemci, err := websocket.Accept(w, r, &websocket.AcceptOptions{CompressionMode: websocket.CompressionDisabled})
	if err != nil {
		_ = panel.Close(websocket.StatusGoingAway, "")
		return
	}
	basla := time.Now()
	m.gunluk.Printf("masa bağlantısı açıldı: %s (oturum %d, %s)", aile.ajanID, aile.oturum, yol)
	s := masatunel.Aktar(ctx, istemci, panel, t.sinir)
	kim := map[string]string{masatunel.NedenA: "vekil", masatunel.NedenB: "panel"}[s.Neden]
	if kim == "" {
		kim = s.Neden
	}
	m.gunluk.Printf("masa bağlantısı kapandı: %s (oturum %d, %s, kapatan %s, kod %d%s, %s, ileti %d/%d)",
		aile.ajanID, aile.oturum, yol, kim, s.Kod, masatunel.AciklamaEki(s.Aciklama), time.Since(basla).Round(time.Second), s.AB, s.BA)
}

// masaBiletVer, ajanin masa_bilet_iste cercevesini yanitlar.
func (m *Merkez) masaBiletVer(b *baglanti, v *protokol.MasaBiletIste) {
	y := &protokol.MasaBilet{Istek: v.Istek}
	k := m.depo.bul(b.ajanID)
	switch {
	case m.baglantiBul(b.ajanID) != b || k == nil || k.Durum != protokol.DurumEtkin:
		return // baglanti degismis ya da kimlik iptal edilmis: yanit yok
	case m.masa == nil:
		y.Hata = protokol.HataMasaYok
	case !k.izinleri().Masa:
		// Sahibi bu ajandan Maestro'ya konusmayi kapatti (yalniz yonetilir).
		y.Hata = masaIzinYokKodu(k)
		if v.Yenile == "" {
			m.gunluk.Printf("masa bileti verilmedi: %s (%s, oturum %d): masa izni kapalı", b.ajanID, k.Ad, v.Oturum)
		}
	case len(v.Istek) > 64 || len(v.Yenile) > 128:
		y.Hata = protokol.HataGecersizIstek
	default:
		deger, bitis, yeni, hata := m.masa.depo.ver(b.ajanID, v.Oturum, b, v.Yenile)
		if hata != "" {
			y.Hata = hata
			if hata != protokol.HataBiletGecersiz {
				m.gunluk.Printf("masa bileti verilmedi: %s (oturum %d, %s)", b.ajanID, v.Oturum, hata)
			}
			break
		}
		y.Bilet, y.Gecerlilik = deger, bitis.UTC()
		y.SureSn = int(m.masa.depo.omur / time.Second)
		if y.SureSn < 1 {
			y.SureSn = 1
		}
		if yeni {
			m.gunluk.Printf("masa bileti verildi: %s (%s, oturum %d)", b.ajanID, k.Ad, v.Oturum)
		}
	}
	_ = b.yaz(y)
}

// masaBiletIptalAl, ajanin masa_bilet_iptal cercevesini isler.
func (m *Merkez) masaBiletIptalAl(b *baglanti, v *protokol.MasaBiletIptal) {
	if m.masa == nil || m.baglantiBul(b.ajanID) != b {
		return
	}
	if n := m.masa.depo.oturumIptal(b.ajanID, v.Oturum); n > 0 {
		m.gunluk.Printf("masa biletleri iptal edildi: %s (oturum %d ayrıldı)", b.ajanID, v.Oturum)
	}
}

// masaDongusu, suresi dolan biletleri temizler ve o biletlerle acilmis
// masa baglantilarini kapatir; merkez kapaninca butun masa baglantilarini kapatir.
func (m *Merkez) masaDongusu(aralik time.Duration) {
	t := time.NewTicker(aralik)
	defer t.Stop()
	for {
		select {
		case <-m.kapandi:
			m.masa.depo.hepsiniKapat()
			return
		case <-t.C:
			m.masa.depo.denetle()
		}
	}
}
