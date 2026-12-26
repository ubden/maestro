package elkontrol

import (
	"context"
	"errors"
	"fmt"
	"log"
	"net/http"
	"os"
	"path/filepath"
	"strings"
	"time"

	"github.com/ubden/maestro/ajan/el"
	"github.com/ubden/maestro/ajan/masa"
)

// Kurulu urun (Asama 8.3 karari): masa penceresindeki "kamera
// ile kontrolu ac" sozu oturum parcasindaki masa denetleyicisinin kamera
// kurucusunu calistirir; o da UrunAc'i. Kamera surekli acik beklemez:
// oturum yalniz sozle acilir, sozle, tepsiden, ✕ ile ya da masa penceresi
// hangi yoldan kapanirsa kapansin (once) kapanir.

// UrunIpucu, el penceresinin alt satiridir (kurulu urun).
const UrunIpucu = "Açık avuç 0,4 sn: başlat · yumruk: duraklat · başparmak+yüzük tut: halka · başparmak aşağı/yukarı tut: mikrofon · “dur”: beklet · gerçek fare önce gelir"

// DurumHazirlaniyor, ilerleme bildirimidir: MediaPipe varliklari eksik,
// indiriliyor (ilk acilis; ~23 MB).
const DurumHazirlaniyor = "hazirlaniyor"

// UrunAyari, kurulu urunun el kontrolu ayarlaridir.
type UrunAyari struct {
	// Klasor (bos: VarsayilanKlasor()): WebView2 profili (webview2) ve el
	// takibi ayari (ayar.json; ayar panelinin "Dosyaya kaydet"i buraya yazar).
	Klasor string
	// VarlikDizini (bos: VarlikDizini()).
	VarlikDizini string
	// Konum (sifir: ElKonumu(nil)); kurulu urunde masa penceresinden kacar.
	Konum masa.Konum
	// Istemci (bos: 5 dk zaman asimli), varlik indirmesi.
	Istemci *http.Client
	// Gunluk (bos olabilir).
	Gunluk func(bicim string, arg ...any)
	// PencereGunlugu (bos olabilir), el penceresinin kendi gunlugu.
	PencereGunlugu *log.Logger
	// Kisayol (bos olabilir; Asama 13), el hareketlerinin kisayol yurutucusu
	// (oturum parcasindaki kumanda.ElKisayol).
	Kisayol KisayolYurutucu
	// Mikrofon (bos olabilir; bindirme), el isaretinin masa penceresinin
	// mikrofonunu birakmasi/acmasi (masa denetleyicisi).
	Mikrofon MikrofonYurutucu
	// Etkinlik (bos olabilir; bindirme), el etkinken masa penceresinin
	// sessizlik sayacini sifirlar.
	Etkinlik func()
	// Firlat (bos olabilir; Asama 13.8), cihazlar arasi firlatma isi.
	Firlat FirlatYurutucu
	// Kancalar (sinama).
	Kancalar Kancalar
}

// UrunAc, kurulu urunde kamera ile el kontrolunu acar: varliklari
// dogrular (eksikse ilerleme(DurumHazirlaniyor) bildirip resmi kaynaktan
// indirir ve SHA-256 ile dogrular), el ayarini okur (bozuksa varsayilan),
// el penceresini GERCEK girdi kipinde, kamera kaynagiyla kurar ve sayfa
// hazir olana dek bekler. El kontrolu BEKLEME'de baslar (fareyi ancak acik
// avuc ~0,4 sn ETKIN yapar). Oturum Cikis nedeninde (✕, sayfa hatasi,
// pencere oldu) kendini kapatir; Bitti kapanir.
func UrunAc(ctx context.Context, u UrunAyari, ilerleme func(durum string)) (*Oturum, error) {
	yaz := u.Gunluk
	if yaz == nil {
		yaz = func(string, ...any) {}
	}
	klasor := u.Klasor
	if klasor == "" {
		klasor = VarsayilanKlasor()
	}
	if err := os.MkdirAll(klasor, 0o700); err != nil {
		return nil, err
	}
	dizin := u.VarlikDizini
	if dizin == "" {
		d, err := VarlikDizini()
		if err != nil {
			return nil, err
		}
		dizin = d
	}
	t0 := time.Now()
	if eksik := VarlikEksik(dizin); len(eksik) > 0 {
		yaz("MediaPipe varlıkları eksik ya da bozuk (%s); resmî kaynaktan indirilecek: %s", strings.Join(eksik, ", "), dizin)
		if ilerleme != nil {
			ilerleme(DurumHazirlaniyor)
		}
	}
	hs, err := el.Hazirla(ctx, el.HazirlaAyari{Dizin: dizin, Istemci: u.Istemci, Gunluk: yaz})
	if err != nil {
		return nil, fmt.Errorf("el takibi dosyaları hazırlanamadı: %w", err)
	}
	ne := "önbellekten"
	if len(hs.Indirilen) > 0 {
		ne = "indirildi: " + strings.Join(hs.Indirilen, ", ")
	}
	yaz("varlıklar: MediaPipe tasks-vision %s, %d dosya SHA-256 doğrulandı (%v; %s; klasör %s)", el.MediaPipeSurumu, len(hs.Depo.Bildirim.Dosyalar),
		hs.Sure.Round(time.Millisecond), ne, hs.Depo.Dizin)

	ayarYolu := filepath.Join(klasor, "ayar.json")
	ea, err := el.Oku(ayarYolu)
	switch {
	case err == nil:
		yaz("el ayarı: %s", ayarYolu)
	case errors.Is(err, os.ErrNotExist):
		ea = el.Varsayilan()
	default:
		yaz("el ayarı okunamadı, varsayılanlar kullanılıyor: %v", err)
		ea = el.Varsayilan()
	}
	girdiler, err := KisayolGirdileri(VarsayilanKisayolIstekleri())
	if err != nil {
		return nil, err
	}
	o, err := Baslat(ctx, Ayar{Kip: KipGercek, Kaynak: KaynakKamera, ElAyar: ea, AyarYolu: ayarYolu, Depo: hs.Depo,
		VeriKlasoru: filepath.Join(klasor, "webview2"), Konum: u.Konum, Kisayollar: girdiler, Ipucu: UrunIpucu,
		HazirBekle: true, KendiKapan: true, Gunluk: yaz, PencereGunlugu: u.PencereGunlugu, Kisayol: u.Kisayol, Mikrofon: u.Mikrofon,
		Etkinlik: u.Etkinlik, Firlat: u.Firlat, Kancalar: u.Kancalar})
	if err != nil {
		return nil, err
	}
	ks := o.KisayolDurumu()
	yaz("el kontrolü açık (%v; GERÇEK girdi, BEKLEME'de; açık avuç ~0,4 sn ile etkin; görünüm %s): kısayollar aç/kapa %v, ayar paneli %v",
		time.Since(t0).Round(time.Millisecond), o.Gorunum(), ks["kapat"], ks["panel"])
	for _, n := range o.KisayolNotlari() {
		if !strings.HasSuffix(n, "kayıtlı") {
			yaz("kısayol notu: %s", n)
		}
	}
	return o, nil
}
