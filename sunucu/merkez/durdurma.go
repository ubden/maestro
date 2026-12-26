package merkez

import (
	"context"
	"crypto/rand"
	"encoding/base64"
	"encoding/json"
	"errors"
	"net/http"
	"strings"
	"time"

	"github.com/ubden/maestro/protokol"
)

const (
	durdurmaGorevSuresi = 30 // sn; ajanin ozeti kaydetmesi icin
	enAzDurdurmaSuresi  = 30 // sn
	durdurmaTuzBoyu     = 16 // bayt
	durdurmaBekleme     = 40 * time.Second
)

var (
	errGorevSuresi   = errors.New("görev süresinde bitmedi")
	errMerkezKapandi = errors.New("merkez kapanıyor")
)

// durdurmaKoduBicimle, kodu okunakli yazar: ABCD-EFGH.
func durdurmaKoduBicimle(kod string) string {
	if len(kod) == 8 {
		return kod[:4] + "-" + kod[4:]
	}
	return kod
}

// gorevSonucunuBekle, gorev bitene, sure dolana, baglam ya da merkez
// kapanana dek bekler. Bitmediyse err doludur.
func (m *Merkez) gorevSonucunuBekle(ctx context.Context, g *gorev, sure time.Duration) (kod int, hata string, sonuc json.RawMessage, err error) {
	son := time.NewTimer(sure)
	defer son.Stop()
	for {
		g.mu.Lock()
		bitti, degisti := g.bitti, g.degisti
		kod, hata, sonuc = g.kod, g.hata, g.sonuc
		g.mu.Unlock()
		if bitti {
			return kod, hata, sonuc, nil
		}
		select {
		case <-degisti:
		case <-son.C:
			return 0, "", nil, errGorevSuresi
		case <-ctx.Done():
			return 0, "", nil, ctx.Err()
		case <-m.kapandi:
			return 0, "", nil, errMerkezKapandi
		}
	}
}

// kodGonderimi, durdurmaKoduGonder'in sonucudur. Kod yalniz cagirana doner.
type kodGonderimi struct {
	kod        string // bicimlenmemis (8 harf)
	gecerlilik time.Time
	// durum ve hata, basarisizlikta HTTP durumu ve protokol hata kodudur
	// (durum 0: basarili; -1: istek baglami bitti, yanit yazilmaz).
	durum int
	hata  string
}

// durdurmaKoduGonder, yeni bir durdurma/kaldirma kodu uretir ve tuzlu ozetini
// durdurma_kodu goreviyle ajana gonderir. Merkez kodu saklamaz ve gunluge
// yazmaz; kod yalniz donen degerde bulunur.
func (m *Merkez) durdurmaKoduGonder(ctx context.Context, ajan *AjanKaydi, b *baglanti, islem string, sure int) kodGonderimi {
	kod, err := kodUret()
	if err != nil {
		m.gunluk.Printf("durdurma kodu üretilemedi: %v", err)
		return kodGonderimi{durum: http.StatusInternalServerError, hata: protokol.HataIcHata}
	}
	tuz := make([]byte, durdurmaTuzBoyu)
	if _, err := rand.Read(tuz); err != nil {
		m.gunluk.Printf("tuz üretilemedi: %v", err)
		return kodGonderimi{durum: http.StatusInternalServerError, hata: protokol.HataIcHata}
	}
	ozet, err := protokol.DurdurmaOzeti(kod, tuz, protokol.DurdurmaYinelemesi)
	if err != nil {
		m.gunluk.Printf("durdurma özeti hesaplanamadı: %v", err)
		return kodGonderimi{durum: http.StatusInternalServerError, hata: protokol.HataIcHata}
	}
	arg, _ := json.Marshal(protokol.DurdurmaKoduArg{
		Islem: islem, Yontem: protokol.DurdurmaYontemi, Tuz: base64.StdEncoding.EncodeToString(tuz),
		Yineleme: protokol.DurdurmaYinelemesi, Ozet: base64.StdEncoding.EncodeToString(ozet), SureSn: sure,
	})
	g, err := m.gorevBaslat(ajan, b, &protokol.GorevIstegi{Tur: protokol.TurDurdurmaKodu, Arg: arg, ZamanAsimiSn: durdurmaGorevSuresi})
	if err != nil {
		return kodGonderimi{durum: http.StatusConflict, hata: protokol.HataCevrimdisi}
	}
	kodu, hata, sonuc, err := m.gorevSonucunuBekle(ctx, g, durdurmaBekleme)
	switch {
	case errors.Is(err, errGorevSuresi):
		return kodGonderimi{durum: http.StatusGatewayTimeout, hata: protokol.HataZamanAsimi}
	case err != nil:
		return kodGonderimi{durum: -1}
	}
	if hata != "" || kodu != 0 {
		if hata == "" {
			hata = protokol.HataIcHata
		}
		m.gunluk.Printf("durdurma kodu ajana iletilemedi: %s (%s): %s", ajan.ID, ajan.Ad, hata)
		return kodGonderimi{durum: http.StatusConflict, hata: hata}
	}
	gecerlilik := m.simdi().UTC().Add(time.Duration(sure) * time.Second)
	var s protokol.DurdurmaKoduSonuc
	if json.Unmarshal(sonuc, &s) == nil && !s.Gecerlilik.IsZero() {
		gecerlilik = s.Gecerlilik
	}
	return kodGonderimi{kod: kod, gecerlilik: gecerlilik}
}

// durdurmaKoduIsle, POST /yerel/durdurma-kodu: ajana tuzlu ozetini
// gondererek kisa omurlu bir durdurma (ya da kaldirma) kodu uretir. Kod
// yalniz bu yanitta gorunur; merkez kodu saklamaz ve gunluge yazmaz.
func (m *Merkez) durdurmaKoduIsle(w http.ResponseWriter, r *http.Request) {
	var istek protokol.DurdurmaKoduIstegi
	if err := govdeOku(w, r, yerelGovdeSiniri, &istek); err != nil {
		hataYaz(w, http.StatusBadRequest, protokol.HataGecersizIstek)
		return
	}
	islem := strings.TrimSpace(istek.Islem)
	if islem == "" {
		islem = protokol.IslemDurdur
	}
	if islem != protokol.IslemDurdur && islem != protokol.IslemKaldir {
		hataYaz(w, http.StatusBadRequest, protokol.HataGecersizIstek)
		return
	}
	sure := istek.SureSn
	if sure == 0 {
		sure = protokol.VarsayilanDurdurmaSuresiSn
	}
	if sure < enAzDurdurmaSuresi || sure > protokol.EnCokDurdurmaSuresiSn {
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
	k := m.durdurmaKoduGonder(r.Context(), ajan, b, islem, sure)
	switch {
	case k.durum < 0:
		return
	case k.durum != 0:
		hataYaz(w, k.durum, k.hata)
		return
	}
	m.gunluk.Printf("%s kodu üretildi: %s (%s), %d sn geçerli", islem, ajan.ID, ajan.Ad, sure)
	jsonYaz(w, http.StatusOK, protokol.DurdurmaKoduYaniti{
		Kod: durdurmaKoduBicimle(k.kod), Islem: islem, Gecerlilik: k.gecerlilik, Ajan: ajan.ID, Ad: ajan.Ad,
	})
}
