package el

import (
	"encoding/json"
	"fmt"
	"math"
)

// Sayfa ile Go arasindaki iletiler (masa paketinin {"t": tur, "veri": ...}
// zarfinda). Sayfadan Go'ya giden hicbir iletide goruntu ya da el noktasi
// yoktur.
//
// Sayfa → Go:
//
//	el_yuklendi    Yuklendi   sayfa acildi (guvenli baglam, WebGL cizici)
//	el_hazir       Hazir      model ve kamera hazir (temsilci GPU/CPU, sureler)
//	el_hata        Hata       onarilamaz sayfa hatasi (kamera reddi, model)
//	el_kare        Kare       islenen her kare: durum, imlec hedefi, eylemler, gecikme
//	el_istatistik  Istatistik 2 sn'de bir toplu olcum
//	ayar_degisti / ayar_kaydet / ayar_kopyala   {"ayar": {...}}
//	senaryo, senaryo_bitti  sentetik kaynakta beklenen ve uretilen eylemler
//	el_kapat       paneldeki "Kapat" ya da ustteki ✕ dugmesi
//	panel_degistir ustteki ⚙ dugmesi (ayar panelini acar/kapatir)
//	dugme_bolgesi  DugmeBolgesi ust dugme seridinin yeri (yuklenince, boyut,
//	               DPR ya da yerlesim degisince); Go tiklama gecirgen pencerede
//	               imlec bu seridin ustundeyken pencereyi tiklanabilir yapar
//	el_beklendi    {neden} sayfa "bekle"yi uyguladi (BEKLEME; Asama 8.3)
//	el_not         {konu, ileti} hata olmayan not (kamera secimi, uzaklik ipucu; bindirme)
//	bindirme_bolgeleri  BindirmeBolgeleri  tam ekran bindirmenin tiklanabilir bolgeleri
//	kapanmaya_hazir {pozlama} "kapaniyor"un yaniti (kamera pozlamasi geri alindi)
//	cihazlar_iste  (Asama 13.8) firlatma hedeflerini ister (halka acilinca)
//
// Eylem (el_kare.eylemler) "firlat" {hedef, hareket} (Asama 13.8): icerigi
// Go gonderim aninda toplar; yalniz GERCEK kipte ve kapilardan gecerse gider.
//
// Go → sayfa:
//
//	baslat  Baslat  kip, ayar, tanimlar, ekran, kisayollar (sayfa bunu bekler)
//	ack     Ack     her el_kare'ye: sira ve Go'daki isleme suresi
//	durum   GoDurum ana anahtar, gercek fare duraklatmasi, panel
//	bekle   {neden} "dur" sozu (Asama 8.3, kurulu urun): BEKLEME'ye al; yeniden
//	                baslatmak icin yumruk ya da eli kadrajdan cekip acik avuc
//	kapaniyor       oturum kapaniyor (sayfa elle pozlamayi geri alir)
//	kisayol_sonuc  KisayolSonucu  (Asama 13) adlandirilmis kisayolun sonucu
//	               (yapildi / reddedildi ve nedeni); sayfa el penceresinde gosterir
//	mik_durum      MikDurum  (bindirme) masa penceresinin mikrofonu (rozet, halka)
//	bindirme_gizle {gizli, neden} (bindirme) tam ekran Direct3D uygulamasi: cizim durur
//	ekran          Ekran  gorunum degisince pencerenin yeni monitoru
//	cihazlar       Cihazlar  (Asama 13.8) firlatma hedefleri ("cihazlar_iste"ye yanit)
//	firlat_sonuc   FirlatSonucu  (Asama 13.8) gonderimin sonucu
//	kart_goster    {ms}  (sinama) hareket kartini goster
//	sina_dur        (sinama) sayfa kare yollamayi keser
//
// Eylemler ele bagli degildir: imleci her zaman birincil el surer. Asama 13
// hareketleri (halka menu, iki el, savurma, sallama) yalniz "kisayol"
// eylemi uretir: adi KisayolAdlari'ndan biri olmali (serbest klavye yazimi
// yok; Go bilinmeyen adi yurutmez). Go bilmedigi eylem turunu atlar.

// Yuklendi, sayfanin ilk iletisidir.
type Yuklendi struct {
	Kaynak  string  `json:"kaynak"`
	Guvenli bool    `json:"guvenli"`
	DPR     float64 `json:"dpr"`
	GPU     struct {
		WebGL   bool   `json:"webgl"`
		Cizici  string `json:"cizici"`
		Uretici string `json:"uretici"`
	} `json:"gpu"`
	RVFC bool `json:"rvfc"` // requestVideoFrameCallback var
}

// Hazir, model ve kaynak hazir olunca gelir.
type Hazir struct {
	Kaynak   string  `json:"kaynak"`
	Temsilci string  `json:"temsilci"` // "GPU" | "CPU" | "" (sentetik)
	GPUHata  string  `json:"gpu_hata,omitempty"`
	ModelMs  float64 `json:"model_ms"`
	WasmMs   float64 `json:"wasm_ms"`
	// Cizici, MediaPipe'in GPU temsilcisine verilen tuvalin WebGL ciziciidir.
	Cizici   string `json:"cizici"`
	ElSayisi int    `json:"el_sayisi"`
	Kamera   struct {
		Etiket    string  `json:"etiket"`
		Genislik  int     `json:"genislik"`
		Yukseklik int     `json:"yukseklik"`
		KareHizi  float64 `json:"kare_hizi"`
		// Kisit, istenen frameRate.min'in kabul edilip edilmedigidir.
		Kisit string `json:"kisit,omitempty"`
		// Yetenek, getCapabilities ozeti (kare hizi araligi, pozlama kipleri).
		Yetenek json.RawMessage `json:"yetenek,omitempty"`
	} `json:"kamera"`
	MediaPipe string `json:"mediapipe"`
}

// Hata, sayfanin onarilamaz hatasidir.
type Hata struct {
	Asama string `json:"asama"`
	Ileti string `json:"ileti"`
}

// Nokta, sanal ekran pikselidir.
type Nokta struct {
	X float64 `json:"x"`
	Y float64 `json:"y"`
}

// Tam, en yakin tam sayilara yuvarlanmis noktadir.
func (n Nokta) Tam() (int, int) { return int(math.Round(n.X)), int(math.Round(n.Y)) }

// Eylem, sayfanin istedigi tek bir fare eylemi ya da (Asama 13) adlandirilmis
// kisayoldur.
type Eylem struct {
	T  string `json:"t"`           // "bas" | "birak" | "tekerlek" | "kisayol"
	D  string `json:"d,omitempty"` // dugme: "sol" | "sag" | "orta"
	DY int    `json:"dy,omitempty"`
	DX int    `json:"dx,omitempty"` // tekerlek; pencere_tasi'da ekran pikseli
	// Kisayol: Ad (KisayolAdlari), Yon (uygulama_degistir: sonraki | onceki),
	// Adim (yakinlastir / uzaklastir: centik sayisi). pencere_tasi DX, DY kullanir.
	Ad   string `json:"ad,omitempty"`
	Yon  string `json:"yon,omitempty"`
	Adim int    `json:"adim,omitempty"`
	// Firlat (Asama 13.8; T "firlat"): Hedef merkezin verdigi hedef kimligi
	// (aj_<12 hex> | tv_<12 hex>), Hareket "halka" | "savurma". Icerigi sayfa
	// SECMEZ: Go gonderim aninda toplar (Gezgin'de secili tek dosya, yoksa pano).
	Hedef   string `json:"hedef,omitempty"`
	Hareket string `json:"hareket,omitempty"`
}

// Cihazlar (Asama 13.8, Go → sayfa "cihazlar"), firlatma hedefleridir (halka
// menunun "Cihazlar" alt halkasi). Neden doluysa liste alinamadi.
type Cihazlar struct {
	Hedefler []CihazHedefi `json:"hedefler"`
	Neden    string        `json:"neden,omitempty"`
}

// CihazHedefi, sayfaya giden hedeftir (protokol.FirlatHedefi'nin gosterimi).
type CihazHedefi struct {
	ID    string   `json:"id"`
	Ad    string   `json:"ad"`
	Tur   string   `json:"tur"`
	Kabul []string `json:"kabul"`
}

// FirlatSonucu (Go → sayfa "firlat_sonuc"), gonderimin sonucudur.
type FirlatSonucu struct {
	Hedef   string `json:"hedef"`
	HedefAd string `json:"hedef_ad,omitempty"`
	Tamam   bool   `json:"tamam"`
	Neden   string `json:"neden,omitempty"`
	Ozet    string `json:"ozet,omitempty"`
	Kip     string `json:"kip,omitempty"` // "alistirma": gonderilmedi
}

func (e Eylem) String() string {
	switch e.T {
	case "bas", "birak":
		return e.T + ":" + e.D
	case "tekerlek":
		return fmt.Sprintf("tekerlek:%d,%d", e.DY, e.DX)
	case "firlat":
		return "firlat:" + e.Hedef + ":" + e.Hareket
	case "kisayol":
		switch {
		case e.Ad == KisayolPencereTasi:
			return fmt.Sprintf("kisayol:%s:%d,%d", e.Ad, e.DX, e.DY)
		case e.Yon != "":
			return "kisayol:" + e.Ad + ":" + e.Yon
		case e.Adim != 0:
			return fmt.Sprintf("kisayol:%s:%d", e.Ad, e.Adim)
		}
		return "kisayol:" + e.Ad
	}
	return e.T
}

// KisayolSonucu, Go'nun sayfaya bildirdigi kisayol sonucudur (kisayol_sonuc).
type KisayolSonucu struct {
	Ad     string `json:"ad"`
	Tamam  bool   `json:"tamam"`
	Neden  string `json:"neden,omitempty"`  // reddedildiyse kisa Turkce neden
	Kip    string `json:"kip,omitempty"`    // "alistirma": gonderilmedi, yalniz gosterildi
	Etiket string `json:"etiket,omitempty"` // okunur ad (KisayolEtiketi)
}

// CimdikIstatistigi, sayfanin tik istatistigidir (el_istatistik.cimdik;
// gunluk icin; Asama 8.3a).
type CimdikIstatistigi struct {
	Sayi       int     `json:"sayi"`
	OranBasOrt float64 `json:"oran_bas_ort"` // basma anindaki cimdik orani (ortalama)
	EnDusukOrt float64 `json:"en_dusuk_ort"` // basiliyken en dusuk oran (ortalama)
	SureOrtMs  float64 `json:"sure_ort_ms"`
	KaymaOrtPx float64 `json:"kayma_ort_px"` // basiliyken elin temas yerinden kaymasi
	Surukleme  int     `json:"surukleme"`
	UzunSag    int     `json:"uzun_sag"`
}

// KareGecikme, bir karenin asama sureleridir (ms; sayfanin saatiyle).
type KareGecikme struct {
	Yakalama float64 `json:"yakalama_ms"` // kamera yakalama → karenin islenmeye baslamasi
	Model    float64 `json:"model_ms"`    // detectForVideo
	Toplam   float64 `json:"toplam_ms"`   // kamera yakalama → ileti yollandi
}

// Kare, sayfanin islenen her kare icin yolladigi iletidir. Her Kare bekci
// icin nabizdir.
type Kare struct {
	N      int64  `json:"n"`
	Durum  string `json:"durum"` // "BEKLEME" | "ETKIN" | "DURAKLADI"
	El     bool   `json:"el"`    // birincil el gorunuyor
	Eller  int    `json:"eller"` // gorunen el sayisi
	Birinc int    `json:"birincil"`
	// Hedef, imlecin gitmesi istenen yerdir; bos: imlec oynatilmaz.
	Hedef    *Nokta      `json:"hedef,omitempty"`
	Eylemler []Eylem     `json:"eylemler,omitempty"`
	Gecikme  KareGecikme `json:"gecikme"`
	// Harici, sayfanin Go'dan aldigi duraklatma nedenidir ("fare", "kapali").
	Harici string `json:"harici,omitempty"`
	Poz    string `json:"poz,omitempty"`
	// Kip, "goreli" | "mutlak"; Kavrama, goreli kipte el kenara yaklastigi
	// icin imlecin durdugunu; Kenar, elin kenar bandinda oldugunu soyler.
	Kip     string `json:"kip,omitempty"`
	Kavrama bool   `json:"kavrama,omitempty"`
	Kenar   bool   `json:"kenar,omitempty"`
	// Basili, sayfanin bu kareden sonra basili saydigi dugmedir ("" yok).
	// Go, sayfanin basili saymadigi dugmeyi birakir (sayfa yeniden yuklenince
	// ya da herhangi bir uyusmazlikta dugme takili kalmasin).
	Basili string `json:"basili,omitempty"`
}

// Dagilim, bir olcumun ozetidir.
type Dagilim struct {
	Ort float64 `json:"ort"`
	P95 float64 `json:"p95"`
	En  float64 `json:"en"`
	N   int     `json:"n"`
}

// Istatistik, sayfanin toplu olcumudur.
type Istatistik struct {
	SureSn    float64 `json:"sure_sn"`
	Kare      int64   `json:"kare"`
	FPS       float64 `json:"fps"`        // islenen kare/sn (son pencere)
	KameraFPS float64 `json:"kamera_fps"` // kameradan gelen kare/sn (rVFC)
	// Iz, MediaStreamTrack.stats: kameranin urettigi (toplam) ve teslim
	// ettigi kare hizi (yoksa bos).
	Iz *struct {
		TeslimFPS float64 `json:"teslim_fps"`
		ToplamFPS float64 `json:"toplam_fps"`
		Atilan    int64   `json:"atilan"`
	} `json:"iz,omitempty"`
	Atlanan  int64              `json:"atlanan"`  // ayni kare iki kez gelmedi; islenmeden gecen
	Gecikme  map[string]Dagilim `json:"gecikme"`  // yakalama, model, toplam, gidis_donus, go_isleme
	Durumlar map[string]float64 `json:"durumlar"` // durum → sure (ms)
	Eylem    int64              `json:"eylem"`
	ElKare   int64              `json:"el_kare"` // en az bir el gorulen kare
	// Cimdik (bos olabilir), tik istatistigi (Asama 8.3a).
	Cimdik *CimdikIstatistigi `json:"cimdik,omitempty"`
}

// Baslat, Go'nun sayfaya ilk iletisidir.
type Baslat struct {
	Kip      string       `json:"kip"` // "alistirma" | "gercek"
	Kaynak   string       `json:"kaynak"`
	Senaryo  string       `json:"senaryo,omitempty"`
	Ayar     Ayar         `json:"ayar"`
	Tanimlar []AyarTanimi `json:"tanimlar"`
	Ekran    Ekran        `json:"ekran"`
	// Kisayollar, gercekten kaydedilen kisayollardir: "kapat" (el kontrolu
	// ac/kapa) ve "panel" (ayar paneli), her biri kayit sirasiyla; bos liste:
	// o is icin hic kisayol kaydedilemedi.
	Kisayollar map[string][]string `json:"kisayollar"`
	AyarDosya  string              `json:"ayar_dosya,omitempty"`
	// Imlec, gercek imlecin yeri (goreli kip buradan baslar).
	Imlec *Nokta `json:"imlec,omitempty"`
	// Ipucu (bos olabilir), pencerenin altindaki kisa yardim satiri (kurulu
	// urunde sesli komutlari da anar; bossa sayfanin varsayilani).
	Ipucu string `json:"ipucu,omitempty"`
	// Mik (bindirme), masa penceresinin mikrofonunun bilinen son durumu.
	Mik *MikDurum `json:"mik,omitempty"`
}

// MikDurum (bindirme), masa penceresinin mikrofonudur (Go →
// sayfa "mik_durum"; rozette gosterilir). Bilinen false: masa penceresi yok
// ya da henuz bildirmedi. El: mikrofon el isaretiyle kapatildi. Kapaliyken
// de cift alkis dinleyicisi (tepsi parcasi, ayri yakalama) calisir.
type MikDurum struct {
	Bilinen bool   `json:"bilinen"`
	Acik    bool   `json:"acik"`
	El      bool   `json:"el,omitempty"`
	Not     string `json:"not,omitempty"`
}

// BindirmeBolgeleri (bindirme, sayfa → Go "bindirme_bolgeleri"): tam ekran
// bindirmede tiklanabilir bolgeler (rozet, acik ayar paneli; CSS pikseli,
// gorunum koordinati) ve devicePixelRatio.
type BindirmeBolgeleri struct {
	DPR      float64 `json:"dpr"`
	Bolgeler []struct {
		X float64 `json:"x"`
		Y float64 `json:"y"`
		W float64 `json:"w"`
		H float64 `json:"h"`
	} `json:"bolgeler"`
}

// DugmeBolgesi, sayfanin ust dugme seridinin gorunumdeki yeridir (CSS
// pikseli, getBoundingClientRect) ve o anki devicePixelRatio'dur. Go
// bunu pencerenin istemci alani kosesiyle ekran pikseline cevirir.
type DugmeBolgesi struct {
	X         float64 `json:"x"`
	Y         float64 `json:"y"`
	Genislik  float64 `json:"genislik"`
	Yukseklik float64 `json:"yukseklik"`
	DPR       float64 `json:"dpr"`
}

// Gecerli, bolgenin sonlu ve akla yatkin oldugunu soyler: bozuk bir
// sayfa iletisi pencerenin buyuk bir kismini tiklanabilir yapmasin (serit
// iki kucuk dugmedir; en cok 200x100 CSS pikseli).
func (b DugmeBolgesi) Gecerli() bool {
	for _, v := range []float64{b.X, b.Y, b.Genislik, b.Yukseklik, b.DPR} {
		if math.IsNaN(v) || math.IsInf(v, 0) {
			return false
		}
	}
	return b.Genislik > 0 && b.Yukseklik > 0 && b.Genislik <= 200 && b.Yukseklik <= 100 &&
		b.DPR > 0 && b.DPR <= 8 && b.X > -100 && b.Y > -100 && b.X < 4000 && b.Y < 4000
}

// Dikdortgen, sanal ekran dikdortgenidir (piksel).
type Dikdortgen struct {
	Sol       int `json:"sol"`
	Ust       int `json:"ust"`
	Genislik  int `json:"genislik"`
	Yukseklik int `json:"yukseklik"`
}

// Ekran, imlecin eslendigi monitor ve butun sanal ekrandir.
type Ekran struct {
	Monitor Dikdortgen `json:"monitor"`
	Sanal   Dikdortgen `json:"sanal"`
	DPI     int        `json:"dpi"`
}

// Ack, el_kare yanitidir.
type Ack struct {
	N    int64 `json:"n"`
	GoUs int64 `json:"go_us"`
	// Imlec, bu kare uygulanmadan ONCE okunan gercek imlectir (alistirmada
	// sanal imlec). Goreli kip, ETKIN'e giriste ve donuslerde buradan baslar.
	Imlec *Nokta `json:"imlec,omitempty"`
}

// GoDurum, Go'nun sayfaya bildirdigi emniyet durumudur.
type GoDurum struct {
	Kontrol bool   `json:"kontrol"` // ana anahtar (kisayol)
	FareMs  int64  `json:"fare_ms"` // gercek fare duraklatmasinin kalani
	Panel   bool   `json:"panel"`
	Neden   string `json:"neden,omitempty"`
	Imlec   *Nokta `json:"imlec,omitempty"`
}

// SenaryoBilgi, sentetik kaynagin baslangic iletisidir.
type SenaryoBilgi struct {
	Ad       string   `json:"ad"`
	Beklenen []string `json:"beklenen"` // ozet eylem dizisi ("bas:sol", "tekerlek-")
	// Kare, "kare" senaryosunda imlecin izlemesi beklenen karenin dis
	// sinirlaridir (suzgecsiz esleme).
	Kare *struct {
		Sol, Ust, Sag, Alt float64
	} `json:"kare,omitempty"`
	// Goreli, goreli kipte imlecin baslangici (monitor ortasi) ve beklenen
	// kapanma (son nokta ile ilk nokta arasi, px).
	Goreli *struct {
		Bas     Nokta   `json:"bas"`
		Kapanma float64 `json:"kapanma"`
	} `json:"goreli,omitempty"`
}

// SenaryoBitti, sentetik kaynagin son iletisidir.
type SenaryoBitti struct {
	Ad       string   `json:"ad"`
	Uretilen []string `json:"uretilen"`
	Kare     int64    `json:"kare"`
}

// AyarIletisi, ayar_degisti / ayar_kaydet / ayar_kopyala govdesidir.
type AyarIletisi struct {
	Ayar json.RawMessage `json:"ayar"`
}

// EylemOzeti, eylem dizisini sayfanin senaryo ozetine cevirir: dugme
// eylemleri oldugu gibi, ust uste ayni isaretli tekerlekler tek
// "tekerlek+" / "tekerlek-" olur; kisayol "kisayol:<ad>" (yonlu:
// "kisayol:<ad>:<yon>"), ust uste ayni surekli kisayol (yakinlastir,
// uzaklastir, pencere_tasi) teke iner (sayfa ve Go ayni kurali kullanir).
func EylemOzeti(l []Eylem) []string {
	var o []string
	for _, e := range l {
		var s string
		switch e.T {
		case "bas", "birak":
			s = e.T + ":" + e.D
		case "tekerlek":
			if e.DY == 0 {
				continue
			}
			s = "tekerlek+"
			if e.DY < 0 {
				s = "tekerlek-"
			}
			if len(o) > 0 && o[len(o)-1] == s {
				continue
			}
		case "kisayol":
			s = "kisayol:" + e.Ad
			if e.Yon != "" {
				s += ":" + e.Yon
			}
			if surekliKisayol(e.Ad) && len(o) > 0 && o[len(o)-1] == s {
				continue
			}
		default:
			s = e.T
		}
		o = append(o, s)
	}
	return o
}
