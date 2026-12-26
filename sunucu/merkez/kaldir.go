package merkez

import (
	"context"
	"encoding/json"
	"errors"
	"net/http"
	"time"

	"github.com/ubden/maestro/protokol"
)

// "Kaldir ve iptal et": konsolun ajan kartindaki
// dugme. Kod uretilir, ozeti ajana gider, kodun kendisi kendini_kaldir
// goreviyle iletilir; hicbir yanita, gunluge, olaya ya da gorev dosyasina
// yazilmaz (gorev dosyasi argumani tutmaz; ajan ciktisi kodu icermez).

const (
	// kaldirmaKodSuresi, bu akista uretilen kaldirma kodunun omrudur: kod
	// ajana hemen iletildigi icin kisadir (en az enAzDurdurmaSuresi).
	kaldirmaKodSuresi = 120 // sn
	// kendiniKaldirGorevSuresi, ajanin kodu dogrulayip yaniti yollamasi icin.
	kendiniKaldirGorevSuresi = 30 // sn
	kendiniKaldirBekleme     = 40 * time.Second
)

// ayrilmaBeklemesi, ajan kodu kabul ettikten sonra baglantisinin bitmesinin
// en cok ne kadar beklenecegidir (degisken: sinamada kisaltilir).
var ayrilmaBeklemesi = 30 * time.Second

// kendiniKaldirIsle, POST /yerel/kendini-kaldir: cevrimici ajani cihazdan
// kaldirir ve kimligini iptal eder. Cevrimdisi ya da yetenegi olmayan ajana
// dokunmaz (409); o durumda yalniz iptal (DELETE /yerel/ajan/{id}) kalir.
func (m *Merkez) kendiniKaldirIsle(w http.ResponseWriter, r *http.Request) {
	var istek protokol.KendiniKaldirIstegi
	if err := govdeOku(w, r, yerelGovdeSiniri, &istek); err != nil {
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
	if !yetenekVar(ajan.Bilgi.Yetenekler, protokol.YetenekKendiniKaldir) {
		m.gunluk.Printf("kaldırma reddedildi: %s (%s) kendini kaldırmayı bildirmiyor (eski sürüm ya da konsol kipi)", ajan.ID, ajan.Ad)
		hataYaz(w, http.StatusConflict, protokol.HataYetenekYok)
		return
	}
	if _, suruyor := m.kaldiriliyor.LoadOrStore(ajan.ID, struct{}{}); suruyor {
		hataYaz(w, http.StatusConflict, protokol.HataKaldirmaSuruyor)
		return
	}
	defer m.kaldiriliyor.Delete(ajan.ID)
	m.gunluk.Printf("kaldırma başladı: %s (%s)", ajan.ID, ajan.Ad)

	// 1) Kaldirma kodunun ozeti (kod bellekte kalir).
	k := m.durdurmaKoduGonder(r.Context(), ajan, b, protokol.IslemKaldir, kaldirmaKodSuresi)
	switch {
	case k.durum < 0:
		return
	case k.durum != 0:
		m.gunluk.Printf("kaldırma yapılmadı: %s (%s): kod iletilemedi (%s)", ajan.ID, ajan.Ad, k.hata)
		hataYaz(w, k.durum, k.hata)
		return
	}

	// 2) Kodun kendisi: ajan ozetle dogrular, kabul ederse kendini kaldirir.
	arg, _ := json.Marshal(protokol.KendiniKaldirArg{Kod: k.kod, VeriyiKoru: istek.VeriyiKoru})
	k.kod = ""
	g, err := m.gorevBaslat(ajan, b, &protokol.GorevIstegi{Tur: protokol.TurKendiniKaldir, Arg: arg, ZamanAsimiSn: kendiniKaldirGorevSuresi})
	clear(arg)
	if err != nil {
		hataYaz(w, http.StatusConflict, protokol.HataCevrimdisi)
		return
	}
	kod, hata, _, err := m.gorevSonucunuBekle(r.Context(), g, kendiniKaldirBekleme)
	if errors.Is(err, errGorevSuresi) {
		hataYaz(w, http.StatusGatewayTimeout, protokol.HataZamanAsimi)
		return
	}
	if err != nil {
		return
	}
	// Bitti cercevesi gelmeden baglanti kopsa da ajan "kaldirildi" vedasini
	// yolladiysa kod kabul edilmistir.
	veda, _, _ := b.bitis()
	kabul := (kod == 0 && hata == "") || veda == protokol.VedaKaldirildi
	if !kabul {
		if hata == "" {
			hata = protokol.HataIcHata
		}
		m.gunluk.Printf("kaldırma yapılmadı: %s (%s): ajan reddetti (%s)", ajan.ID, ajan.Ad, hata)
		hataYaz(w, http.StatusConflict, hata)
		return
	}

	// 3) Ajanin ayrilmasini bekle (veda + baglantinin kapanmasi).
	ayrildi := m.ayrilmayiBekle(r.Context(), b, ayrilmaBeklemesi)

	// 4) Kimligi iptal et (ajan ayrilmadiysa da: kodu kabul etti, kendini kaldiriyor).
	if err := m.ajanIptalEt(ajan); err != nil {
		m.icHata(w, "iptal kaydedilemedi", err)
		return
	}
	neden := protokol.KaldirmaAyrildi
	if !ayrildi {
		neden = protokol.KaldirmaAyrilmadi
	}
	m.gunluk.Printf("ajan cihazdan kaldırıldı ve kimliği iptal edildi: %s (%s, %s)", ajan.ID, ajan.Ad, neden)
	m.olaylar.yayinla(protokol.Olay{Olay: protokol.OlayKaldirildi, Zaman: m.simdi().UTC(), Ajan: ajan.ID, Ad: ajan.Ad, Neden: neden})
	jsonYaz(w, http.StatusOK, protokol.KendiniKaldirYaniti{Ok: true, ID: ajan.ID, Ad: ajan.Ad, Ayrildi: ayrildi, Iptal: true})
}

// ayrilmayiBekle, baglantinin bitmesini (ajanin ayrilmasini) bekler.
func (m *Merkez) ayrilmayiBekle(ctx context.Context, b *baglanti, sure time.Duration) bool {
	t := time.NewTimer(sure)
	defer t.Stop()
	select {
	case <-b.ctx.Done():
		return true
	case <-t.C:
	case <-ctx.Done():
	case <-m.kapandi:
	}
	return b.ctx.Err() != nil
}

// ajanIptalEt, kimligi iptal eder, masa biletlerini ve baglantiyi dusurur,
// iptal_edildi olayini yayinlar.
func (m *Merkez) ajanIptalEt(ajan *AjanKaydi) error {
	if _, err := m.depo.guncelle(ajan.ID, func(a *AjanKaydi) error {
		a.Durum = protokol.DurumIptal
		return nil
	}); err != nil {
		return err
	}
	if m.masa != nil {
		m.masa.depo.ajanIptal(ajan.ID)
	}
	if b := m.baglantiBul(ajan.ID); b != nil {
		b.kapat(protokol.KapanisIptal, protokol.HataIptal)
	}
	m.gunluk.Printf("ajan kimliği iptal edildi: %s (%s)", ajan.ID, ajan.Ad)
	m.olaylar.yayinla(protokol.Olay{Olay: protokol.OlayIptalEdildi, Zaman: m.simdi().UTC(), Ajan: ajan.ID, Ad: ajan.Ad})
	return nil
}
