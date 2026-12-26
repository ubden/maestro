package merkez

import (
	"encoding/json"
	"errors"
	"net/http"
	"strings"

	"github.com/ubden/maestro/protokol"
)

// Ajan izinleri (protokol/izin.go). Merkez izinleri saklar
// (ajanlar.json), ajana iletir (her hosgeldin'den sonra ve degisince) ve
// zorlar: masa izni kapaliysa masa bileti vermez, var olan biletleri ve o
// biletlerle acilmis masa baglantilarini hemen keser, masa agacindaki
// istegi reddeder. Panel ayrica kendi tarafinda zorlar (ws_masa). Ajanin
// kendisine guvenilmez; ajan yalniz gorunumunu (dinleyici, pencere, tepsi)
// izne uydurur. Izni yalniz yerel API degistirir (panelin Access dogrulamali
// konsol ucu ve maestro-ajan izin; ikisi de Maestro'nun kendiliginden
// acamayacagi "her zaman sor" kalibindadir).

// izinOzeti, gunluk ve olay icin kisa ozettir ("masa:kapali,dinleme:acik,el:acik").
func izinOzeti(a protokol.AjanIzinleri, yalniz map[string]bool) string {
	var l []string
	for _, ad := range protokol.IzinAdlari {
		if yalniz != nil && !yalniz[ad] {
			continue
		}
		v, _ := a.Deger(ad)
		l = append(l, ad+":"+acikKapali(v))
	}
	return strings.Join(l, ",")
}

func acikKapali(v bool) string {
	if v {
		return "acik"
	}
	return "kapali"
}

// izinGonder, izinleri ajanin baglantisina yazar (eski ajan cerceveyi yok sayar).
func (m *Merkez) izinGonder(b *baglanti, a protokol.AjanIzinleri) error {
	return b.yaz(&protokol.Izinler{AjanIzinleri: a})
}

// masaIzinYokKodu, masa izni kapali ajana verilecek bilet hatasidir: izinleri
// taniyan ajana masa_izin_yok, eski ajana masa_yok (eski ajan masa_yok'ta
// mikrofonu birakir ve seyrek yeniden bakar; masa_izin_yok'u tanimazdi).
func masaIzinYokKodu(k *AjanKaydi) string {
	if yetenekVar(k.Bilgi.Yetenekler, protokol.YetenekIzin) {
		return protokol.HataMasaIzinYok
	}
	return protokol.HataMasaYok
}

var errIzinIstegiBos = errors.New("en az bir izin verilmeli")

// izinIstegiBos, istekte hic izin verilmedigini soyler.
func izinIstegiBos(ist protokol.IzinIstegi) bool {
	return ist.Masa == nil && ist.Dinleme == nil && ist.El == nil && ist.Ogretme == nil
}

// ogretmeKapali, tarayici gorevinin ogretme izni istedigini ve ajanda bu iznin
// kapali oldugunu soyler. Kayit baslatmak ve sahibinin Chrome'unda (uzanti)
// betik tekrar etmek izin ister: ikisi de sahibinin acik oturumlarina erisir.
// Kuru tekrar da ister; kuruluga yalniz betik uyar, merkez denetleyemez. Izin
// istemeyenler: suren kaydi bitirmek, birakmak, sormak ve oturumsuz ayri
// profilde tekrar. Cozulemeyen ya da taninmayan istek izin kapaliyken gitmez.
func ogretmeKapali(k *AjanKaydi, istek *protokol.GorevIstegi) bool {
	if istek.Tur != protokol.TurTarayici {
		return false
	}
	// Ajanin kullandigi yapiyla cozulur: ikisi ayni istegi ayni okusun.
	var a protokol.TarayiciArg
	if json.Unmarshal(istek.Arg, &a) == nil {
		switch a.Islem {
		case protokol.TarayiciKayitBitir, protokol.TarayiciKayitIptal, protokol.TarayiciKayitDurum:
			return false
		case protokol.TarayiciTekrar:
			if a.Tarayici == protokol.TarayiciAyri {
				return false
			}
		}
	}
	return !k.izinleri().Ogretme
}

// izinUygula, istegi izinlere uygular; degisen izin adlarini dondurur.
func izinUygula(eski protokol.AjanIzinleri, ist protokol.IzinIstegi) (protokol.AjanIzinleri, map[string]bool, error) {
	if izinIstegiBos(ist) {
		return eski, nil, errIzinIstegiBos
	}
	yeni := eski
	degisen := map[string]bool{}
	for ad, p := range map[string]*bool{protokol.IzinMasa: ist.Masa, protokol.IzinDinleme: ist.Dinleme, protokol.IzinEl: ist.El, protokol.IzinOgretme: ist.Ogretme} {
		if p == nil {
			continue
		}
		switch ad {
		case protokol.IzinMasa:
			yeni.Masa = *p
		case protokol.IzinDinleme:
			yeni.Dinleme = *p
		case protokol.IzinEl:
			yeni.El = *p
		case protokol.IzinOgretme:
			yeni.Ogretme = *p
		}
		if v, _ := eski.Deger(ad); v != *p {
			degisen[ad] = true
		}
	}
	return yeni, degisen, nil
}

// izinIsle, POST /yerel/ajan/{id}/izin: verilen izinleri degistirir,
// gunluge ve olay akisina yazar, ajana hemen iletir; masa kapandiysa o
// ajanin butun masa biletlerini ve masa baglantilarini keser.
func (m *Merkez) izinIsle(w http.ResponseWriter, r *http.Request) {
	var istek protokol.IzinIstegi
	if err := govdeOku(w, r, yerelGovdeSiniri, &istek); err != nil {
		hataYaz(w, http.StatusBadRequest, protokol.HataGecersizIstek)
		return
	}
	if izinIstegiBos(istek) {
		hataYaz(w, http.StatusBadRequest, protokol.HataGecersizIstek)
		return
	}
	ajan, ch := m.ajanCoz(r.PathValue("id"))
	if ch != nil {
		jsonYaz(w, ch.durum, ch.govde)
		return
	}
	var eski protokol.AjanIzinleri
	var degisen map[string]bool
	guncel, err := m.depo.guncelle(ajan.ID, func(a *AjanKaydi) error {
		if a.Durum != protokol.DurumEtkin {
			return errAjanYok
		}
		eski = a.izinleri()
		yeni, d, err := izinUygula(eski, istek)
		if err != nil {
			return err
		}
		degisen = d
		a.Izinler = &yeni
		return nil
	})
	if errors.Is(err, errAjanYok) {
		hataYaz(w, http.StatusNotFound, protokol.HataAjanYok)
		return
	}
	if err != nil {
		m.icHata(w, "izinler kaydedilemedi", err)
		return
	}
	iz := guncel.izinleri()
	y := protokol.IzinYaniti{Ok: true, ID: guncel.ID, Ad: guncel.Ad, Izinler: iz, Degisti: len(degisen) > 0}
	if y.Degisti {
		m.gunluk.Printf("ajan izinleri değişti: %s (%s): %s → %s (kaynak %s)", guncel.ID, guncel.Ad,
			izinOzeti(eski, degisen), izinOzeti(iz, degisen), kaynakTemizle(istek.Kaynak))
		if !iz.Masa && m.masa != nil {
			// Guvenli olan: acik masa baglantisi ve suren konusma hemen kesilir.
			if n := m.masa.depo.iptalEt(func(a *masaAile) bool { return a.ajanID == guncel.ID }, protokol.KapanisNedenIzin); n > 0 {
				m.gunluk.Printf("masa biletleri iptal edildi: %s (masa izni kapatıldı; %d aile)", guncel.ID, n)
			}
		}
		m.olaylar.yayinla(protokol.Olay{Olay: protokol.OlayIzinDegisti, Zaman: m.simdi().UTC(), Ajan: guncel.ID, Ad: guncel.Ad,
			Neden: izinOzeti(iz, degisen)})
	}
	// Degismese de ajana yazilir (ajanin gorunumu uzlassin); cevrimdisiysa
	// baglaninca hosgeldin'in ardindan gider.
	if b := m.baglantiBul(guncel.ID); b != nil {
		y.Iletildi = m.izinGonder(b, iz) == nil
	}
	jsonYaz(w, http.StatusOK, y)
}
