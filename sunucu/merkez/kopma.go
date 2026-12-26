package merkez

import (
	"context"
	"log"
	"os"
	"slices"
	"strconv"
	"sync"
	"time"

	"github.com/ubden/maestro/protokol"
)

const (
	// VarsayilanKopmaSuresi, veda etmeden kopan ajanin "beklenmedik koptu"
	// sayilmadan once donmesi beklenen suredir.
	VarsayilanKopmaSuresi = 3 * time.Minute
	kancaZamanAsimi       = 60 * time.Second
	kancaCiktiSiniri      = 2000
)

// kopmaIzleyici, veda etmeden kopan ajanlari izler: ajan bekleme suresi
// boyunca geri donmezse ajan_beklenmedik_koptu olayini yayinlar ve (varsa)
// kopma kancasini calistirir. Merkez yeniden baslarsa bekleyen sayaclar
// kaybolur (bilerek; sayac diske yazilmaz).
type kopmaIzleyici struct {
	m        *Merkez
	sure     time.Duration
	kanca    string
	sonra    func(time.Duration, func()) func() bool
	calistir func(komut string, ortam []string)

	mu       sync.Mutex
	bekleyen map[string]bekleyenKopus
	sayac    uint64
}

type bekleyenKopus struct {
	no     uint64
	durdur func() bool
}

func yeniKopmaIzleyici(m *Merkez, a Ayar) *kopmaIzleyici {
	k := &kopmaIzleyici{m: m, sure: a.KopmaSuresi, kanca: a.KopmaKancasi, sonra: a.Zamanlayici, calistir: a.KancaCalistirici, bekleyen: map[string]bekleyenKopus{}}
	if k.sure == 0 {
		k.sure = VarsayilanKopmaSuresi
	}
	if k.sonra == nil {
		k.sonra = func(d time.Duration, f func()) func() bool { return time.AfterFunc(d, f).Stop }
	}
	if k.calistir == nil {
		gunluk := m.gunluk
		k.calistir = func(komut string, ortam []string) { kancaCalistir(gunluk, komut, ortam) }
	}
	return k
}

// koptu, veda etmeden kopan ajan icin bekleme sayacini kurar (varsa eskisinin yerine).
func (k *kopmaIzleyici) koptu(ajanID, ad, neden string, son time.Time) {
	if k.sure < 0 {
		return
	}
	kopusAni := k.m.simdi().UTC()
	k.mu.Lock()
	defer k.mu.Unlock()
	if eski, var_ := k.bekleyen[ajanID]; var_ {
		eski.durdur()
	}
	k.sayac++
	no := k.sayac
	k.bekleyen[ajanID] = bekleyenKopus{no: no, durdur: k.sonra(k.sure, func() { k.doldu(ajanID, no, ad, neden, son, kopusAni) })}
}

// baglandi, ajan geri donunce bekleyen sayaci iptal eder.
func (k *kopmaIzleyici) baglandi(ajanID string) {
	k.mu.Lock()
	defer k.mu.Unlock()
	if b, var_ := k.bekleyen[ajanID]; var_ {
		b.durdur()
		delete(k.bekleyen, ajanID)
	}
}

// bekliyor, ajan icin bekleyen sayac olup olmadigini soyler (sinama).
func (k *kopmaIzleyici) bekliyor(ajanID string) bool {
	k.mu.Lock()
	defer k.mu.Unlock()
	_, var_ := k.bekleyen[ajanID]
	return var_
}

// doldu, bekleme suresi doldugunda calisir.
func (k *kopmaIzleyici) doldu(ajanID string, no uint64, ad, neden string, son, kopusAni time.Time) {
	k.mu.Lock()
	b, var_ := k.bekleyen[ajanID]
	if !var_ || b.no != no {
		k.mu.Unlock()
		return // iptal edildi ya da yenisi kuruldu
	}
	delete(k.bekleyen, ajanID)
	k.mu.Unlock()
	if k.m.baglantiBul(ajanID) != nil {
		return
	}
	kayit := k.m.depo.bul(ajanID)
	if kayit == nil || kayit.Durum != protokol.DurumEtkin {
		return
	}
	if kayit.Ad != "" {
		ad = kayit.Ad
	}
	if b := beklenenKopma(kayit.Bilgi); b != "" {
		k.m.gunluk.Printf("ajan %s içinde dönmedi ama kopma beklenen sayıldı (%s), uyarı yok: %s (%s, %s)", k.sure, b, ajanID, ad, neden)
		return
	}
	simdi := k.m.simdi().UTC()
	k.m.gunluk.Printf("ajan beklenmedik şekilde koptu ve %s içinde dönmedi: %s (%s, %s)", k.sure, ajanID, ad, neden)
	k.m.olaylar.yayinla(protokol.Olay{Olay: protokol.OlayBeklenmedikKoptu, Zaman: simdi, Ajan: ajanID, Ad: ad, Neden: neden, SonGorulme: son})
	if k.kanca == "" {
		return
	}
	cevrimdisi := simdi.Sub(son)
	if son.IsZero() {
		cevrimdisi = simdi.Sub(kopusAni)
	}
	ortam := []string{
		"MAESTRO_OLAY=" + protokol.OlayBeklenmedikKoptu,
		"MAESTRO_AJAN_ID=" + ajanID,
		"MAESTRO_AJAN_AD=" + ad,
		"MAESTRO_AJAN_HOST=" + kayit.Bilgi.Host,
		"MAESTRO_AJAN_OS=" + kayit.Bilgi.OS,
		"MAESTRO_KOPMA_NEDENI=" + neden,
		"MAESTRO_KOPMA_ZAMANI=" + kopusAni.Format(time.RFC3339),
		"MAESTRO_SON_GORULME=" + son.Format(time.RFC3339),
		"MAESTRO_CEVRIMDISI_SN=" + strconv.Itoa(int(cevrimdisi.Seconds())),
	}
	go k.calistir(k.kanca, ortam)
}

// beklenenKopma, veda etmeden kopan ajanin kopmasinin beklenen
// sayilip sayilmayacagini soyler; beklenense kisa nedeni, degilse "" doner.
// Televizyon uygulamasi (Android ucu) ekran kapaninca veda etmez, bagli
// kalmaya calisir; ama Fire TV beklemede agi kesebilir: son bildirdigi durum
// ekran_acik:false ise ya da tv_ekran yetenekli bir gosterim ucuysa kopma
// uyari (olay, kopma kancasi, Slack DM) uretmez, gunluge bilgi satiri yazilir.
func beklenenKopma(b protokol.Bilgi) string {
	if b.Android != nil && b.Android.EkranAcik != nil && !*b.Android.EkranAcik {
		return "televizyonun ekranı kapalıydı"
	}
	if slices.Contains(b.Yetenekler, protokol.YetenekTvEkran) {
		return "televizyon gösterim ucu"
	}
	return ""
}

// kancaCalistir, kopma kancasini calistirir. Komut yoneticinin verdigi
// metindir ve kabukla (Unix'te sh -c, Windows'ta cmd /c) calisir; ajana ait
// degerler komut metnine HIC eklenmez, yalniz ortam degiskeni olarak verilir.
func kancaCalistir(gunluk *log.Logger, komut string, ortam []string) {
	ctx, iptal := context.WithTimeout(context.Background(), kancaZamanAsimi)
	defer iptal()
	cmd := kancaKomutu(ctx, komut)
	cmd.Env = append(os.Environ(), ortam...)
	cikti, err := cmd.CombinedOutput()
	metin := string(cikti)
	if len(metin) > kancaCiktiSiniri {
		metin = metin[:kancaCiktiSiniri] + "…"
	}
	if err != nil {
		gunluk.Printf("kopma kancası başarısız: %v: %s", err, metin)
		return
	}
	gunluk.Printf("kopma kancası çalıştı")
}
