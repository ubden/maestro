package merkez

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"net/http"
	"regexp"
	"strings"
	"sync"
	"time"

	"github.com/ubden/maestro/protokol"
	"github.com/ubden/maestro/sunucu/kurulum"
	"github.com/ubden/maestro/sunucu/s3"
	"github.com/ubden/maestro/surum"
	"github.com/ubden/maestro/surum/bildirim"
)

// Surum dagitimi (Asama 4). Merkez HICBIR SEY IMZALAMAZ ve imza anahtari
// tutmaz: S3'teki surumler/guncel/bildirim.json ile ayri imzasini okur,
// gomulu ACIK anahtarlarla dogrular, dogrulanmis cifti sunar ve ajan
// ikililerini yalniz bildirimde adi gecenler icin kisa omurlu hazir imzali
// S3 adresine yonlendirir. Butunluk imzadan gelir; bu uclar kimlik istemez.

const (
	varsayilanSurumOnek     = "surumler/"
	varsayilanSurumOnbellek = time.Minute
	varsayilanSurumYoklama  = 5 * time.Minute
	varsayilanIndirOmru     = 5 * time.Minute
	surumAlmaSuresi         = 20 * time.Second
	indirSiniri             = 20 // IP basina dakikada /indir istegi
	surumSiniri             = 60 // IP basina dakikada bildirim ve betik istegi
	surumGuncelKlasor       = "guncel"
	// guncelleGorevSuresiSn, --simdi ile yollanan guncelle gorevinin suresidir
	// (indirme, dogrulama ve gorevlerin bitmesini bekleme).
	guncelleGorevSuresiSn = 900
)

// surumAnligi, merkezin sundugu dogrulanmis bildirim ciftidir.
type surumAnligi struct {
	ham, imza []byte
	b         *bildirim.Bildirim
	anahtar   surum.Anahtar
	alinma    time.Time
}

// surumDeposu, S3'teki guncel bildirimi onbellekte tutar.
type surumDeposu struct {
	m          *Merkez
	anahtarlar []surum.Anahtar

	mu         sync.Mutex
	an         surumAnligi // yalniz dogrulanmis cift; yoksa bos
	hata       string      // son alma ya da dogrulama hatasi
	deneme     time.Time   // son S3 denemesi
	suruyor    chan struct{}
	bildirilen int64 // ipucu yayinlanan son sira
}

func yeniSurumDeposu(m *Merkez) *surumDeposu {
	a := m.ayar.SurumAnahtarlari
	if a == nil {
		a = surum.GuvenilenAnahtarlar(m.ayar.Surum)
	}
	return &surumDeposu{m: m, anahtarlar: a}
}

func (d *surumDeposu) anahtar(ad string) string {
	return d.m.ayar.SurumOnek + surumGuncelKlasor + "/" + ad
}

// al, onbellekteki cifti dondurur; suresi dolduysa (ya da zorla) S3'ten
// yeniden alir. Ayni anda tek alma yapilir; digerleri onu bekler.
func (d *surumDeposu) al(ctx context.Context, zorla bool) (surumAnligi, string) {
	d.mu.Lock()
	for {
		taze := !d.deneme.IsZero() && d.m.simdi().Sub(d.deneme) < d.m.ayar.SurumOnbellek
		if d.suruyor == nil && (taze && !zorla) {
			an, h := d.an, d.hata
			d.mu.Unlock()
			return an, h
		}
		if d.suruyor == nil {
			break
		}
		bekle := d.suruyor
		d.mu.Unlock()
		select {
		case <-bekle:
		case <-ctx.Done():
			d.mu.Lock()
			an, h := d.an, d.hata
			d.mu.Unlock()
			return an, h
		}
		d.mu.Lock()
		if zorla {
			// Baskasinin bitirdigi alma zorlamayi karsilar.
			an, h := d.an, d.hata
			d.mu.Unlock()
			return an, h
		}
	}
	bitti := make(chan struct{})
	d.suruyor = bitti
	d.mu.Unlock()

	yeni, hata := d.getir()

	d.mu.Lock()
	d.deneme = d.m.simdi()
	d.hata = hata
	var ipucu *bildirim.Bildirim
	if yeni != nil {
		d.an = *yeni
		if yeni.b.Sira != d.bildirilen {
			d.bildirilen = yeni.b.Sira
			ipucu = yeni.b
		}
	} else if hata == protokol.HataSurumYok {
		d.an = surumAnligi{} // bildirim kovadan kaldirildi: geri cekilmis surum sunulmaz
	}
	an := d.an
	d.suruyor = nil
	close(bitti)
	d.mu.Unlock()
	if ipucu != nil {
		go d.m.surumIpucuYayinla(ipucu)
	}
	return an, hata
}

// getir, cifti S3'ten okur ve dogrular. Dogrulanamayan cift sunulmaz
// (onceki dogrulanmis cift kalir).
func (d *surumDeposu) getir() (*surumAnligi, string) {
	if d.m.ayar.S3 == nil {
		return nil, protokol.HataS3Yok
	}
	ctx, iptal := context.WithTimeout(context.Background(), surumAlmaSuresi)
	defer iptal()
	ham, err := d.m.ayar.S3.Getir(ctx, d.anahtar(bildirim.DosyaAdi), bildirim.EnBuyukBildirim)
	if errors.Is(err, s3.ErrNesneYok) {
		return nil, protokol.HataSurumYok
	}
	if err != nil {
		d.m.gunluk.Printf("sürüm bildirimi alınamadı: %v", err)
		return nil, "bildirim alınamadı: " + err.Error()
	}
	imza, err := d.m.ayar.S3.Getir(ctx, d.anahtar(bildirim.ImzaDosyaAdi), bildirim.EnBuyukImza)
	if errors.Is(err, s3.ErrNesneYok) {
		return nil, "bildirimin imzası yok"
	}
	if err != nil {
		d.m.gunluk.Printf("sürüm bildiriminin imzası alınamadı: %v", err)
		return nil, "imza alınamadı: " + err.Error()
	}
	b, a, err := bildirim.Dogrula(ham, imza, d.anahtarlar)
	if err != nil {
		d.m.gunluk.Printf("sürüm bildirimi doğrulanamadı (sunulmuyor): %v", err)
		return nil, "bildirim doğrulanamadı: " + err.Error()
	}
	d.mu.Lock()
	eski := d.an.b
	d.mu.Unlock()
	if eski == nil || eski.Sira != b.Sira {
		d.m.gunluk.Printf("sürüm bildirimi: %s (sıra %d, anahtar %s, geçerlilik %s)", b.Surum, b.Sira, a.Ad, b.Gecerlilik.Format(time.RFC3339))
	}
	return &surumAnligi{ham: ham, imza: imza, b: b, anahtar: a, alinma: d.m.simdi().UTC()}, ""
}

// ozet, yerel API icin bildirim ozetidir.
func (d *surumDeposu) ozet(an surumAnligi, hata string) protokol.SurumOzeti {
	o := protokol.SurumOzeti{Hata: hata}
	if an.b != nil {
		o.Var = true
		o.Surum, o.Sira, o.Gecerlilik = an.b.Surum, an.b.Sira, an.b.Gecerlilik
		o.SuresiDoldu = !d.m.simdi().Before(an.b.Gecerlilik)
		o.Platformlar = an.b.Platformlar()
		o.Anahtar, o.Alinma = an.anahtar.Ad, an.alinma
	}
	return o
}

// gecerliBildirim, ipucu icin kullanilabilir (dogrulanmis, suresi dolmamis) bildirimdir.
func (m *Merkez) gecerliBildirim(an surumAnligi) *bildirim.Bildirim {
	if an.b == nil || !m.simdi().Before(an.b.Gecerlilik) {
		return nil
	}
	return an.b
}

// surumDongusu, S3'teki guncel bildirimi arka planda yoklar; sira degisince
// bagli ajanlara ipucu gider.
func (m *Merkez) surumDongusu(aralik time.Duration) {
	m.surum.al(context.Background(), true)
	t := time.NewTicker(aralik)
	defer t.Stop()
	for {
		select {
		case <-m.kapandi:
			return
		case <-t.C:
			m.surum.al(context.Background(), true)
		}
	}
}

// surumIpucuYayinla, surumu bildirimdekinden farkli olan bagli ajanlara
// guncelleme_var yollar. Surumu bu akistan bagimsiz ajan (televizyon
// uygulamasi; protokol.AyriSurumluMu) atlanir.
func (m *Merkez) surumIpucuYayinla(b *bildirim.Bildirim) {
	if !m.simdi().Before(b.Gecerlilik) {
		return
	}
	m.mu.Lock()
	baglar := make([]*baglanti, 0, len(m.baglantilar))
	for _, bg := range m.baglantilar {
		baglar = append(baglar, bg)
	}
	m.mu.Unlock()
	n := 0
	for _, bg := range baglar {
		k := m.depo.bul(bg.ajanID)
		if k == nil || k.Surum == b.Surum || protokol.AyriSurumluMu(k.Bilgi, k.Surum) {
			continue
		}
		if bg.yaz(&protokol.GuncellemeVar{Surum: b.Surum, Sira: b.Sira}) == nil {
			n++
		}
	}
	if n > 0 {
		m.gunluk.Printf("yeni sürüm %s (sıra %d) için %d ajana güncelleme ipucu gönderildi", b.Surum, b.Sira, n)
	}
}

// hosgeldinIpucu, yeni baglanan ajanin surumu bildirimdekinden farkliysa ipucu
// yollar (surumu bu akistan bagimsiz televizyon uygulamasina yollamaz).
func (m *Merkez) hosgeldinIpucu(bg *baglanti, ajanSurum string, bilgi protokol.Bilgi) {
	if protokol.AyriSurumluMu(bilgi, ajanSurum) {
		return
	}
	m.surum.mu.Lock()
	an := m.surum.an
	m.surum.mu.Unlock()
	if b := m.gecerliBildirim(an); b != nil && b.Surum != ajanSurum {
		_ = bg.yaz(&protokol.GuncellemeVar{Surum: b.Surum, Sira: b.Sira})
	}
}

// --- Acik uclar ---

func guvenlikBasliklari(w http.ResponseWriter, tur string) {
	w.Header().Set("Content-Type", tur)
	w.Header().Set("X-Content-Type-Options", "nosniff")
	w.Header().Set("Cache-Control", "no-cache")
}

// sinirla, IP basina hiz sinirini uygular; asilirsa 429 yazar.
func (m *Merkez) sinirla(w http.ResponseWriter, r *http.Request, h *hizSiniri) bool {
	if h.izinVer(m.istemciIP(r)) {
		return true
	}
	w.Header().Set("Retry-After", "60")
	hataYaz(w, http.StatusTooManyRequests, protokol.HataCokFazlaIstek)
	return false
}

// bildirimIsle, GET /surum/bildirim.json ve .imza: dogrulanmis cifti bayti baytina sunar.
func (m *Merkez) bildirimIsle(imza bool) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		if !m.sinirla(w, r, m.surumSinir) {
			return
		}
		an, _ := m.surum.al(r.Context(), false)
		if an.b == nil {
			hataYaz(w, http.StatusServiceUnavailable, protokol.HataSurumYok)
			return
		}
		govde := an.ham
		if imza {
			govde = an.imza
		}
		guvenlikBasliklari(w, "application/json")
		w.WriteHeader(http.StatusOK)
		_, _ = w.Write(govde)
	}
}

// indirIsle, GET /indir/{ad}: ad guncel bildirimde (ajan ikilileri) varsa
// kisa omurlu hazir imzali S3 adresine 302 ile yonlendirir; yoksa 404.
// Kova listelenmez, keyfi anahtar istenemez.
func (m *Merkez) indirIsle(w http.ResponseWriter, r *http.Request) {
	if !m.sinirla(w, r, m.indirSinir) {
		return
	}
	ad := r.PathValue("ad")
	an, _ := m.surum.al(r.Context(), false)
	if an.b == nil || m.ayar.S3 == nil {
		hataYaz(w, http.StatusNotFound, "bulunamadi")
		return
	}
	d, ok := an.b.DosyaBul(ad)
	if !ok || !bildirim.GecerliAd(d.Ad) {
		hataYaz(w, http.StatusNotFound, "bulunamadi")
		return
	}
	adres := m.ayar.S3.Adres(http.MethodGet, m.ayar.SurumOnek+an.b.Surum+"/"+d.Ad, nil, m.ayar.IndirOmru)
	m.gunluk.Printf("ikili indirme yönlendirildi: %s (istemci %s)", d.Ad, m.istemciIP(r))
	w.Header().Set("Cache-Control", "no-store")
	w.Header().Set("Location", adres)
	w.WriteHeader(http.StatusFound)
}

// betikYerTutucu, kurulum betiklerinde (sunucu/kurulum) betigi sunan merkezin
// kendi adresini yazdigi yerdir. Doldurulmazsa betik --merkez ister.
const betikYerTutucu = "@MAESTRO_MERKEZ@"

// Betige yazilan adres kabukta ve PowerShell'de tek tirnak icinde durur;
// kaliplar tirnak, bosluk ve kabuk isaretlerini disarida birakir.
var (
	konsolAdi   = regexp.MustCompile(`^[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?(?::[0-9]{1,5})?$`)
	betikAdresi = regexp.MustCompile(`^https://[A-Za-z0-9./:_~-]+$`)
)

// sunulanMerkez, konsol adlarinin (virgullu) ilkinden betige yazilacak merkez
// adresini kurar. Ayar bossa bos doner.
func sunulanMerkez(konsolAdres string) (string, error) {
	ad, _, _ := strings.Cut(konsolAdres, ",")
	if ad = strings.TrimSpace(ad); ad == "" {
		return "", nil
	}
	if !konsolAdi.MatchString(ad) {
		return "", errors.New("ilk ad makine adı olmalı (örnek: maestro.ornek.com)")
	}
	u, err := protokol.MerkezAdresi("https://" + ad + protokol.YolOneki)
	if err != nil {
		return "", err
	}
	if s := u.String(); betikAdresi.MatchString(s) {
		return s, nil
	}
	return "", errors.New("adres kurulum betiğine yazılamaz")
}

// betikIsle, GET /kur.sh ve /kur.ps1: gomulu kurulum betikleri; merkezin adresi
// ayardan yazilir.
func (m *Merkez) betikIsle(govde []byte) http.HandlerFunc {
	if adres, err := sunulanMerkez(m.ayar.KonsolAdres); err != nil {
		m.gunluk.Printf("UYARI: MAESTRO_KONSOL_ADRES kurulum betiklerine yazılmadı: %v; betikler --merkez ister", err)
	} else if adres != "" {
		govde = bytes.ReplaceAll(govde, []byte(betikYerTutucu), []byte(adres))
	}
	return func(w http.ResponseWriter, r *http.Request) {
		if !m.sinirla(w, r, m.surumSinir) {
			return
		}
		guvenlikBasliklari(w, "text/plain; charset=utf-8")
		w.WriteHeader(http.StatusOK)
		_, _ = w.Write(govde)
	}
}

func (m *Merkez) acikSurumYollari(mux *http.ServeMux) {
	mux.HandleFunc("GET /surum/"+bildirim.DosyaAdi, m.bildirimIsle(false))
	mux.HandleFunc("GET /surum/"+bildirim.ImzaDosyaAdi, m.bildirimIsle(true))
	mux.HandleFunc("GET /indir/{ad}", m.indirIsle)
	mux.HandleFunc("GET /kur.sh", m.betikIsle(kurulum.KurSh))
	mux.HandleFunc("GET /kur.ps1", m.betikIsle(kurulum.KurPs1))
}

// --- Yerel uclar ---

// yerelSurumIsle, GET /yerel/surum[?yenile=1]: guncel bildirimin ozeti.
func (m *Merkez) yerelSurumIsle(w http.ResponseWriter, r *http.Request) {
	an, hata := m.surum.al(r.Context(), r.URL.Query().Get("yenile") != "")
	jsonYaz(w, http.StatusOK, m.surum.ozet(an, hata))
}

// yerelGuncelleIsle, POST /yerel/guncelle: bildirimi hemen yeniler, hedef
// ajanlara ipucu (guncelleme_var) ya da Simdi ise guncelle gorevi yollar.
func (m *Merkez) yerelGuncelleIsle(w http.ResponseWriter, r *http.Request) {
	var istek protokol.GuncelleIstegi
	if err := govdeOku(w, r, yerelGovdeSiniri, &istek); err != nil {
		hataYaz(w, http.StatusBadRequest, protokol.HataGecersizIstek)
		return
	}
	an, hata := m.surum.al(r.Context(), true)
	b := m.gecerliBildirim(an)
	if b == nil && !istek.Simdi {
		// Ipucunun bir anlami yok; ajan gecerli bildirim bulamaz.
		jsonYaz(w, http.StatusServiceUnavailable, protokol.HataYaniti{Hata: protokol.HataSurumYok})
		return
	}
	var hedefler []*AjanKaydi
	if istek.Hepsi {
		tum, _ := m.depo.tumu()
		for _, a := range tum {
			if a.Durum == protokol.DurumEtkin {
				hedefler = append(hedefler, a)
			}
		}
	} else {
		a, ch := m.ajanCoz(istek.Ajan)
		if ch != nil {
			jsonYaz(w, ch.durum, ch.govde)
			return
		}
		hedefler = []*AjanKaydi{a}
	}
	yanit := protokol.GuncelleYaniti{Bildirim: m.surum.ozet(an, hata), Ajanlar: []protokol.GuncelleSatiri{}}
	for _, a := range hedefler {
		s := protokol.GuncelleSatiri{ID: a.ID, Ad: a.Ad, Surum: a.Surum}
		bg := m.baglantiBul(a.ID)
		switch {
		case protokol.AyriSurumluMu(a.Bilgi, a.Surum):
			s.Durum = protokol.GuncelleAyri // televizyon uygulamasi: tv kur ile guncellenir
		case bg == nil:
			s.Durum = protokol.GuncelleCevrimdisi
		case istek.Simdi:
			arg := protokol.GuncelleArg{Simdi: true}
			if b != nil {
				arg.Surum, arg.Sira = b.Surum, b.Sira
			}
			ham, _ := json.Marshal(arg)
			g, err := m.gorevBaslat(a, bg, &protokol.GorevIstegi{Tur: protokol.TurGuncelle, Arg: ham, ZamanAsimiSn: guncelleGorevSuresiSn})
			if err != nil {
				s.Durum = protokol.GuncelleGonderilemedi
			} else {
				s.Durum, s.Gorev = protokol.GuncelleGorevGonderildi, g.id
			}
		case a.Surum == b.Surum:
			s.Durum = protokol.GuncelleZatenGuncel
		default:
			if bg.yaz(&protokol.GuncellemeVar{Surum: b.Surum, Sira: b.Sira}) != nil {
				s.Durum = protokol.GuncelleGonderilemedi
			} else {
				s.Durum = protokol.GuncelleIpucuGonderildi
			}
		}
		yanit.Ajanlar = append(yanit.Ajanlar, s)
	}
	m.gunluk.Printf("güncelleme istendi (%d ajan, şimdi=%v)", len(yanit.Ajanlar), istek.Simdi)
	jsonYaz(w, http.StatusOK, yanit)
}

// surumOnekiDuzelt, oneki "x/" bicimine getirir.
func surumOnekiDuzelt(o string) string {
	o = strings.TrimLeft(strings.TrimSpace(o), "/")
	if o == "" {
		o = varsayilanSurumOnek
	}
	if !strings.HasSuffix(o, "/") {
		o += "/"
	}
	return o
}
