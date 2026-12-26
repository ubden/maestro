// Paket ses, oturum parcasinin surekli acik, kucuk izli cift alkis
// dinleyicisidir. Iki parcadir:
//
//   - Algilayici (her isletim sisteminde): 16 kHz tek kanal float ornekleri
//     isler; uyarlanir gurultu tabanina gore keskin gecici sesleri (vurus
//     adaylari) bulur, her adayin yukselis/sonum/genislik ve spektrum
//     ozelliklerine bakarak alkis olup olmadigina karar verir, iki alkisi
//     eslestirir (150-700 ms arayla, benzer seviyede, oncesi ve sonrasi
//     sessiz, ucuncu vurus yok), sonra bir sure susar. Istege bagli Aciklama
//     geri cagrisi her reddin nedenini bildirir (ayar icin).
//   - Dinleyici (Windows): varsayilan kayit aygitindan WASAPI paylasimli,
//     olay gudumlu kurulan (paketler 50 ms.de bir toplu bosaltilir) yakalama
//     (CGO'suz COM); karisim bicimini (float32/PCM,
//     her ornekleme hizi ve kanal sayisi) 16 kHz tek kanala cevirir,
//     varsayilan aygit degisince, aygit cikinca, akis bozulunca ve uykudan
//     donunce geri cekilerek yeniden acar; duraklatilip surdurulebilir;
//     aygit adini ve kaba seviyeyi bildirir. Belirli bir
//     aygit secilebilir (aygit.go; takili degilse varsayilana duser, takilinca
//     doner) ve mikrofon dijital sessizlikte kalirsa "ses vermiyor" der
//     (sessizlik.go).
//
// Ses hicbir yere yazilmaz ve surecten cikmaz; yalniz turetilmis sayilar
// (seviye, taban, ozellikler) disari verilir.
package ses

import (
	"errors"
	"fmt"
	"time"
)

// AnalizHizi, algilayicinin ornekleme hizidir (Hz).
const AnalizHizi = 16000

// ErrDesteklenmiyor, bu sistemde yakalama olmadigini soyler.
var ErrDesteklenmiyor = errors.New("ses yakalama bu sistemde desteklenmiyor (yalnız Windows)")

// ErrAygitYok, varsayilan kayit aygiti olmadigini soyler.
var ErrAygitYok = errors.New("varsayılan kayıt aygıtı (mikrofon) yok")

// Algilama, bulunan bir cift alkistir.
type Algilama struct {
	// Zaman, ikinci alkisin akis icindeki zamanidir (dinleyici basladigindan beri).
	Zaman time.Duration
	// Aralik, iki alkisin baslangiclari arasidir.
	Aralik time.Duration
	// Seviye1, Seviye2: alkislarin tepe seviyeleri (dBFS, 5 ms pencere).
	Seviye1, Seviye2 float64
	// TabanDbFS, algilama anindaki gurultu tabani.
	TabanDbFS float64
}

func (a Algilama) String() string {
	return fmt.Sprintf("çift alkış: %s'de, aralık %d ms, seviyeler %.1f / %.1f dBFS, taban %.1f dBFS",
		sureYaz(a.Zaman), a.Aralik.Milliseconds(), a.Seviye1, a.Seviye2, a.TabanDbFS)
}

// Ozellikler, bir vurus adayinin olculen degerleridir.
type Ozellikler struct {
	TepeDbFS      float64 // 5 ms pencerede tepe enerji
	SNRDb         float64 // tepe - gurultu tabani
	YukselisDb    float64 // tepe - oncesindeki en dusuk
	BaslangicMs   float64 // baslangictan tepeye
	SonumMs       float64 // tepeden -12 dB'ye
	KuyrukFarkiDb float64 // tepe - baslangictan 45-125 ms sonraki ortalama
	GenislikMs    float64 // 1 ms cozunurlukte -10 dB genisligi
	YuksekOran    float64 // 2-7.5 kHz enerjinin 100 Hz-7.5 kHz'e orani
	AlcakOran     float64 // 40-300 Hz enerjinin 40 Hz-7.5 kHz'e orani
	Duzluk        float64 // 300 Hz-7.5 kHz spektral duzluk (0 tonal, 1 beyaz gurultu)
	MerkezHz      float64 // spektral agirlik merkezi
}

func (o Ozellikler) String() string {
	return fmt.Sprintf("tepe %.1f dBFS, snr %.1f, yükseliş %.1f dB, başlangıç %.0f ms, sönüm %.0f ms, kuyruk farkı %.1f dB, genişlik %.0f ms, tiz %.2f, bas %.2f, düzlük %.2f, merkez %.0f Hz",
		o.TepeDbFS, o.SNRDb, o.YukselisDb, o.BaslangicMs, o.SonumMs, o.KuyrukFarkiDb, o.GenislikMs, o.YuksekOran, o.AlcakOran, o.Duzluk, o.MerkezHz)
}

// Gerekce, reddedilen bir adayin ya da cift adayinin nedenidir.
type Gerekce struct {
	Zaman time.Duration
	// Asama: "vurus" (tek gecici ses alkis sayilmadi), "cift" (iki alkis
	// eslesmedi) ya da "tek" (eslesecek ikinci alkis gelmedi).
	Asama string
	// Neden, kisa koddur (ornek: "yukselis_yavas", "ucuncu_vurus").
	Neden string
	// Aciklama, Turkce aciklamadir.
	Aciklama string
	// Ozellik, vurus asamasinda adayin ozellikleri.
	Ozellik Ozellikler
}

func (g Gerekce) String() string {
	s := fmt.Sprintf("%s reddi (%s) %s: %s", g.Asama, g.Neden, sureYaz(g.Zaman), g.Aciklama)
	if g.Asama == "vurus" {
		s += " [" + g.Ozellik.String() + "]"
	}
	return s
}

func sureYaz(d time.Duration) string {
	return fmt.Sprintf("%.2f sn", d.Seconds())
}
