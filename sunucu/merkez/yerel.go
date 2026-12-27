package merkez

import (
	"encoding/json"
	"errors"
	"net"
	"net/http"
	"os"
	"sort"
	"strings"
	"time"

	"github.com/ubden/maestro/protokol"
)

// yerelKoru, /yerel/* isteklerini denetler:
//   - X-Forwarded-For, Cf-Connecting-Ip ya da ayarlanan istemci IP basligini
//     (Ayar.IstemciIPBasligi) tasiyan istek vekilden gelmistir, reddedilir;
//   - baglantinin karsi ucu geri dongu adresi olmali;
//   - X-Maestro-Yerel basligi yerel anahtarla ayni olmali (sabit zamanli karsilastirma).
func (m *Merkez) yerelKoru(sonraki http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		for _, ad := range []string{"X-Forwarded-For", VarsayilanIstemciIPBasligi, m.ayar.IstemciIPBasligi} {
			if _, var_ := r.Header[ad]; var_ {
				hataYaz(w, http.StatusForbidden, protokol.HataYasak)
				return
			}
		}
		host, _, err := net.SplitHostPort(r.RemoteAddr)
		if err != nil {
			host = r.RemoteAddr
		}
		ip := net.ParseIP(host)
		if ip == nil || !ip.IsLoopback() {
			hataYaz(w, http.StatusForbidden, protokol.HataYasak)
			return
		}
		if !sabitEsit(r.Header.Get(protokol.BaslikYerel), m.yerelAnahtar) {
			hataYaz(w, http.StatusUnauthorized, protokol.HataYetkisiz)
			return
		}
		sonraki.ServeHTTP(w, r)
	})
}

func (m *Merkez) yerelYollar() http.Handler {
	mux := http.NewServeMux()
	mux.HandleFunc("GET /yerel/ajanlar", m.ajanlarIsle)
	mux.HandleFunc("POST /yerel/kod", m.kodIsle)
	mux.HandleFunc("POST /yerel/gorev", m.gorevIsle)
	mux.HandleFunc("GET /yerel/gorev/{id}", m.gorevDurumIsle)
	mux.HandleFunc("POST /yerel/gorev/{id}/iptal", m.gorevIptalIsle)
	mux.HandleFunc("POST /yerel/varsayilan", m.varsayilanIsle)
	mux.HandleFunc("POST /yerel/ajan/{id}/ad", m.adIsle)
	mux.HandleFunc("POST /yerel/ajan/{id}/izin", m.izinIsle)
	mux.HandleFunc("DELETE /yerel/ajan/{id}", m.ajanIptalIsle)
	mux.HandleFunc("GET /yerel/ajan/{id}", m.ajanIsle)
	mux.HandleFunc("GET /yerel/olaylar", m.olaylarIsle)
	mux.HandleFunc("POST /yerel/dosya/al", m.dosyaAlIsle)
	mux.HandleFunc("POST /yerel/dosya/gonder", m.dosyaGonderIsle)
	mux.HandleFunc("POST /yerel/dosya/aktar", m.dosyaAktarIsle)
	mux.HandleFunc("POST /yerel/dosya/indir-pi", m.dosyaIndirPiIsle)
	mux.HandleFunc("POST /yerel/dosya/temizle", m.dosyaTemizleIsle)
	mux.HandleFunc("POST /yerel/uyandir", m.uyandirIsle)
	mux.HandleFunc("POST /yerel/durdurma-kodu", m.durdurmaKoduIsle)
	mux.HandleFunc("POST /yerel/kendini-kaldir", m.kendiniKaldirIsle)
	mux.HandleFunc("GET /yerel/surum", m.yerelSurumIsle)
	mux.HandleFunc("POST /yerel/guncelle", m.yerelGuncelleIsle)
	mux.HandleFunc("POST /yerel/ekran", m.ekranIsle)
	mux.HandleFunc("GET /yerel/kullanim", m.kullanimIsle)
	mux.HandleFunc("POST /yerel/tv", m.tvIsle)
	mux.HandleFunc("GET /yerel/tv/cihazlar", m.tvCihazlarIsle)
	mux.HandleFunc("DELETE /yerel/tv/cihaz/{id}", m.tvSilIsle)
	return mux
}

// yetenekVar, listede yetenegin bulundugunu soyler.
func yetenekVar(l []string, y string) bool {
	for _, v := range l {
		if v == y {
			return true
		}
	}
	return false
}

// ajanOzeti, kaydi liste satirina cevirir (cevrimici durumu baglantidan).
func (m *Merkez) ajanOzeti(a *AjanKaydi, varsayilan string) protokol.AjanOzeti {
	o := protokol.AjanOzeti{
		ID:         a.ID,
		Ad:         a.Ad,
		Varsayilan: a.ID == varsayilan,
		SonGorulme: a.SonGorulme,
		Bilgi:      a.Bilgi,
		Surum:      a.Surum,
		Durum:      a.Durum,
	}
	iz := a.izinleri()
	o.Izinler = &iz
	if o.Bilgi.Yetenekler == nil {
		o.Bilgi.Yetenekler = []string{}
	}
	if o.Bilgi.Ag == nil {
		o.Bilgi.Ag = []protokol.AgArayuzu{}
	}
	o.Bilgi.SonGirdi, o.Bilgi.SonGirdiSn = nil, nil
	if b := m.baglantiBul(a.ID); b != nil && a.Durum == protokol.DurumEtkin {
		o.Cevrimici = true
		o.SonGorulme = time.Unix(0, b.sonGorulme.Load()).UTC()
		// 0.7.23: son kullanici girdisi (nabizdan; yas yanit aninda)
		if n := b.sonGirdi.Load(); n > 0 {
			t := time.Unix(0, n).UTC().Truncate(time.Second)
			yas := int64(m.simdi().Sub(t) / time.Second)
			if yas < 0 {
				yas = 0
			}
			o.Bilgi.SonGirdi, o.Bilgi.SonGirdiSn = &t, &yas
		}
	}
	return o
}

// ajanIsle, GET /yerel/ajan/{id}: tek ajanin ozeti (ad cozumuyle).
func (m *Merkez) ajanIsle(w http.ResponseWriter, r *http.Request) {
	ajan, ch := m.ajanCoz(r.PathValue("id"))
	if ch != nil {
		jsonYaz(w, ch.durum, ch.govde)
		return
	}
	_, varsayilan := m.depo.tumu()
	jsonYaz(w, http.StatusOK, m.ajanOzeti(ajan, varsayilan))
}

// cozumHatasi, ad cozumu basarisiz oldugunda donen HTTP durumunu ve govdeyi tasir.
type cozumHatasi struct {
	durum int
	govde protokol.HataYaniti
}

// ajanCoz, kimlik ya da adi etkin bir ajana cevirir. Bos ifade varsayilan
// ajani verir. Sira: tam kimlik, tam ad (harf ve Turkce harf duyarsiz), adin
// icinde gecen parca. Birden cok aday varsa 409 belirsiz doner.
func (m *Merkez) ajanCoz(ifade string) (*AjanKaydi, *cozumHatasi) {
	yok := &cozumHatasi{http.StatusNotFound, protokol.HataYaniti{Hata: protokol.HataAjanYok}}
	tum, varsayilan := m.depo.tumu()
	var etkin []*AjanKaydi
	for _, a := range tum {
		if a.Durum == protokol.DurumEtkin {
			etkin = append(etkin, a)
		}
	}
	ifade = strings.TrimSpace(ifade)
	if ifade == "" {
		for _, a := range etkin {
			if a.ID == varsayilan {
				return a, nil
			}
		}
		return nil, yok
	}
	for _, a := range etkin {
		if a.ID == ifade {
			return a, nil
		}
	}
	duz := AdDuzle(ifade)
	if duz == "" {
		return nil, yok
	}
	var tam, parca []*AjanKaydi
	for _, a := range etkin {
		ad := AdDuzle(a.Ad)
		if ad == duz {
			tam = append(tam, a)
		} else if strings.Contains(ad, duz) {
			parca = append(parca, a)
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
	govde := protokol.HataYaniti{Hata: protokol.HataBelirsiz}
	for _, a := range adaylar {
		govde.Adaylar = append(govde.Adaylar, protokol.AjanAdi{ID: a.ID, Ad: a.Ad})
	}
	return nil, &cozumHatasi{http.StatusConflict, govde}
}

func (m *Merkez) ajanlarIsle(w http.ResponseWriter, r *http.Request) {
	tum, varsayilan := m.depo.tumu()
	liste := make([]protokol.AjanOzeti, 0, len(tum))
	for _, a := range tum {
		liste = append(liste, m.ajanOzeti(a, varsayilan))
	}
	sort.SliceStable(liste, func(i, j int) bool { return AdDuzle(liste[i].Ad) < AdDuzle(liste[j].Ad) })
	jsonYaz(w, http.StatusOK, liste)
}

func (m *Merkez) kodIsle(w http.ResponseWriter, r *http.Request) {
	var istek protokol.KodIstegi
	if err := govdeOku(w, r, yerelGovdeSiniri, &istek); err != nil {
		hataYaz(w, http.StatusBadRequest, protokol.HataGecersizIstek)
		return
	}
	kod, bitis, err := m.kodlar.olustur(adTemizle(istek.Ad))
	if err != nil {
		m.icHata(w, "eşleştirme kodu üretilemedi", err)
		return
	}
	m.gunluk.Printf("eşleştirme kodu üretildi (geçerlilik %s)", bitis.Local().Format("15:04:05"))
	jsonYaz(w, http.StatusOK, protokol.KodYaniti{Kod: kod, Gecerlilik: bitis.UTC()})
}

// gorevIsle, POST /yerel/gorev: gorevi ajana yollar; bekle:true ise ciktiyi
// satir satir JSON olarak akitir.
func (m *Merkez) gorevIsle(w http.ResponseWriter, r *http.Request) {
	var istek protokol.GorevIstegi
	if err := govdeOku(w, r, yerelGovdeSiniri, &istek); err != nil || strings.TrimSpace(istek.Tur) == "" {
		hataYaz(w, http.StatusBadRequest, protokol.HataGecersizIstek)
		return
	}
	if istek.Tur == protokol.TurDurdurmaKodu || istek.Tur == protokol.TurKendiniKaldir || istek.Tur == protokol.TurTv || istek.Tur == protokol.TurBildirim {
		// Durdurma kodu yalniz /yerel/durdurma-kodu ile verilir (kod orada
		// uretilir ve bir kez gosterilir); kendini_kaldir yalniz
		// /yerel/kendini-kaldir ile (kod orada uretilir, hic gosterilmez).
		// Asama 10: tv gorevi yalniz
		// /yerel/tv ile (cihaz kaydi, kimlik, ajan secimi, APK aktarimi orada).
		// Asama 13.8: bildirim gorevini yalniz merkezin firlatma isi gonderir.
		hataYaz(w, http.StatusBadRequest, protokol.HataGecersizIstek)
		return
	}
	ajan, ch := m.ajanCoz(istek.Ajan)
	if ch != nil {
		jsonYaz(w, ch.durum, ch.govde)
		return
	}
	b := m.baglantiBul(ajan.ID)
	if b == nil {
		hataYaz(w, http.StatusConflict, protokol.HataCevrimdisi)
		return
	}
	// Asama 9: ekran ve girdi gorevleri yalniz yetenegi bildiren ajana gider
	// (eski surum, Linux, parcasi bagli olmayan servis: 409 yetenek_yok).
	if y := protokol.GerekenYetenek(istek.Tur); y != "" && !yetenekVar(ajan.Bilgi.Yetenekler, y) {
		m.gunluk.Printf("görev reddedildi: %s → %s (%s): ajan %q yeteneğini bildirmiyor", istek.Tur, ajan.ID, ajan.Ad, y)
		hataYaz(w, http.StatusConflict, protokol.HataYetenekYok)
		return
	}
	// Gizli degerli komut yalniz alani taniyan ajana gider: eski surum onu
	// yok sayar, komut bos degerle calisirdi.
	if istek.Tur == protokol.TurKabuk && !yetenekVar(ajan.Bilgi.Yetenekler, protokol.YetenekKabukGizli) {
		var a protokol.KabukArg
		if json.Unmarshal(istek.Arg, &a) == nil && len(a.Gizli) > 0 {
			m.gunluk.Printf("görev reddedildi: gizli değerli komut → %s (%s): ajan eski", ajan.ID, ajan.Ad)
			hataYaz(w, http.StatusConflict, protokol.HataYetenekYok)
			return
		}
	}
	// Tarayici kaydi ve sahibinin Chrome'unda tekrar yalniz ajanin ogretme
	// izni aciksa (konsoldaki ajan karti; varsayilan kapali).
	if ogretmeKapali(ajan, &istek) {
		m.gunluk.Printf("görev reddedildi: tarayıcı kaydı ya da tekrarı → %s (%s): öğretme izni kapalı", ajan.ID, ajan.Ad)
		hataYaz(w, http.StatusForbidden, protokol.HataOgretmeKapali)
		return
	}
	g, err := m.gorevBaslat(ajan, b, &istek)
	if err != nil {
		// Yazilamadiysa baglanti kopmustur; gorev kuyruga alinmaz.
		hataYaz(w, http.StatusConflict, protokol.HataCevrimdisi)
		return
	}
	if !istek.Bekle {
		w.Header().Set(protokol.BaslikGorev, g.id)
		jsonYaz(w, http.StatusOK, protokol.GorevYaniti{Gorev: g.id})
		return
	}
	m.gorevAkit(w, r, g)
}

// gorevAkit, gorevin cikti ve bitti cercevelerini NDJSON olarak yazar.
func (m *Merkez) gorevAkit(w http.ResponseWriter, r *http.Request, g *gorev) {
	denetci := http.NewResponseController(w)
	w.Header().Set("Content-Type", "application/x-ndjson; charset=utf-8")
	w.Header().Set("Cache-Control", "no-store")
	w.Header().Set("X-Accel-Buffering", "no")
	w.Header().Set(protokol.BaslikGorev, g.id)
	w.WriteHeader(http.StatusOK)
	_ = denetci.Flush()

	satirYaz := func(msj protokol.Mesaj) bool {
		veri, err := protokol.Kodla(msj)
		if err != nil {
			return false
		}
		_, err = w.Write(append(veri, '\n'))
		return err == nil
	}

	sonraki := 0 // gorevin basindan beri okunan parca sayisi
	for {
		g.mu.Lock()
		bas := sonraki - g.atilan
		if bas < 0 {
			bas = 0
		}
		yeni := append([]protokol.CiktiParcasi(nil), g.parcalar[bas:]...)
		sonraki = g.atilan + len(g.parcalar)
		bitti := g.bitti
		son := protokol.Bitti{Gorev: g.id, Kod: g.kod, Hata: g.hata}
		if bitti {
			son.Sonuc = g.teslimSonucuKilitli() // Asama 9: tam sonuc yalniz bir kez
		}
		degisti := g.degisti
		g.mu.Unlock()

		for _, p := range yeni {
			if !satirYaz(&protokol.Cikti{Gorev: g.id, Akis: p.Akis, Veri: p.Veri}) {
				return
			}
		}
		if bitti {
			satirYaz(&son)
			_ = denetci.Flush()
			return
		}
		if err := denetci.Flush(); err != nil {
			return
		}
		select {
		case <-degisti:
		case <-r.Context().Done():
			return // istemci gitti; gorev surer, kimligiyle sorgulanabilir
		case <-m.kapandi:
			return
		}
	}
}

func (m *Merkez) gorevDurumIsle(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	if g := m.gorevBul(id); g != nil {
		jsonYaz(w, http.StatusOK, g.durum())
		return
	}
	d, err := m.gorevDisktenOku(id)
	if err != nil {
		if !errors.Is(err, os.ErrNotExist) {
			m.gunluk.Printf("görev dosyası okunamadı (%s): %v", id, err)
		}
		hataYaz(w, http.StatusNotFound, protokol.HataGorevYok)
		return
	}
	jsonYaz(w, http.StatusOK, d)
}

func (m *Merkez) gorevIptalIsle(w http.ResponseWriter, r *http.Request) {
	g := m.gorevBul(r.PathValue("id"))
	if g == nil {
		hataYaz(w, http.StatusNotFound, protokol.HataGorevYok)
		return
	}
	g.mu.Lock()
	bitti := g.bitti
	g.mu.Unlock()
	if bitti {
		hataYaz(w, http.StatusConflict, protokol.HataGorevBitmis)
		return
	}
	// Ajan sureci oldurup "bitti hata:iptal" yollar. Baglanti yoksa ya da
	// yazilamiyorsa gorev burada kapatilir.
	if m.baglantiBul(g.ajanID) != g.bag || g.bag.yaz(&protokol.IptalMesaji{Gorev: g.id}) != nil {
		m.gorevBitir(g, -1, protokol.HataIptal, nil)
	}
	jsonYaz(w, http.StatusOK, protokol.TamamYaniti{Ok: true, ID: g.id})
}

func (m *Merkez) varsayilanIsle(w http.ResponseWriter, r *http.Request) {
	var istek protokol.AjanIstegi
	if err := govdeOku(w, r, yerelGovdeSiniri, &istek); err != nil || strings.TrimSpace(istek.Ajan) == "" {
		hataYaz(w, http.StatusBadRequest, protokol.HataGecersizIstek)
		return
	}
	ajan, ch := m.ajanCoz(istek.Ajan)
	if ch != nil {
		jsonYaz(w, ch.durum, ch.govde)
		return
	}
	if err := m.depo.varsayilanYap(ajan.ID); err != nil {
		m.icHata(w, "varsayılan ajan kaydedilemedi", err)
		return
	}
	m.gunluk.Printf("varsayılan ajan: %s (%s)", ajan.ID, ajan.Ad)
	jsonYaz(w, http.StatusOK, protokol.TamamYaniti{Ok: true, ID: ajan.ID, Ad: ajan.Ad})
}

func (m *Merkez) adIsle(w http.ResponseWriter, r *http.Request) {
	var istek protokol.AdIstegi
	if err := govdeOku(w, r, yerelGovdeSiniri, &istek); err != nil {
		hataYaz(w, http.StatusBadRequest, protokol.HataGecersizIstek)
		return
	}
	yeni := adTemizle(istek.Ad)
	if yeni == "" {
		hataYaz(w, http.StatusBadRequest, protokol.HataGecersizIstek)
		return
	}
	ajan, ch := m.ajanCoz(r.PathValue("id"))
	if ch != nil {
		jsonYaz(w, ch.durum, ch.govde)
		return
	}
	guncel, err := m.depo.adDegistir(ajan.ID, yeni)
	if errors.Is(err, errAdKullanimda) {
		hataYaz(w, http.StatusConflict, protokol.HataAdKullanimda)
		return
	}
	if err != nil {
		m.icHata(w, "ad kaydedilemedi", err)
		return
	}
	m.gunluk.Printf("ajan adı değişti: %s (%s → %s)", ajan.ID, ajan.Ad, guncel.Ad)
	jsonYaz(w, http.StatusOK, protokol.TamamYaniti{Ok: true, ID: guncel.ID, Ad: guncel.Ad})
}

// ajanIptalIsle, DELETE /yerel/ajan/{id}: kimligi iptal eder, baglantiyi dusurur.
func (m *Merkez) ajanIptalIsle(w http.ResponseWriter, r *http.Request) {
	ajan, ch := m.ajanCoz(r.PathValue("id"))
	if ch != nil {
		jsonYaz(w, ch.durum, ch.govde)
		return
	}
	if err := m.ajanIptalEt(ajan); err != nil {
		m.icHata(w, "iptal kaydedilemedi", err)
		return
	}
	jsonYaz(w, http.StatusOK, protokol.TamamYaniti{Ok: true, ID: ajan.ID, Ad: ajan.Ad})
}
