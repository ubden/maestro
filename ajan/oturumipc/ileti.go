// Paket oturumipc, ajanin yerel borularindaki protokolu tanimlar: Windows
// servisi (SYSTEM, oturum 0) ile kullanici oturumundaki parca (tepsi +
// oturum gorevleri) ve yonetim komutlari (durum, durdur, kaldir) arasinda.
// Merkez protokolunun (PROTOKOL.md) parcasi degildir; yalniz ayni ikilinin
// surecleri arasinda konusulur ve iki uc her zaman ayni surumdur (servis
// surumu farkli parcayi kapatir).
//
// # Tasima
//
// Windows adli borusu (named pipe, bayt kipi). Her satir tek JSON nesnesidir
// ve "\n" ile biter; en buyuk satir EnBuyukSatir (4 MiB). Nesnenin "t" alani
// turudur; bilinmeyen tur yok sayilir.
//
// # Oturum borusu
//
// Ad: \\.\pipe\<onek>-oturum-<Windows oturum kimligi>. Sunucu servistir; her
// oturum icin ayri boru acar. Erisim: SYSTEM tam, o oturumun kullanicisi
// yalniz okuma/yazma (yeni boru ornegi acamaz; boru isgali onlenir). Servis
// baglanan istemcinin surec kimligini (GetNamedPipeClientProcessId) alir ve
// surecin oturumunu, imaj yolunu (kurulu ikili) ve belirtec kullanicisini
// denetler; tutmazsa baglantiyi kapatir. Parca da sunucunun oturum 0'da
// (servis) oldugunu denetler.
//
//	parca  -> servis  merhaba   {surum, pid, oturum, kullanici, claude, yetenekler}   ilk satir
//	servis -> parca   hosgeldin {surum}                                   kabul
//	servis -> parca   kapan     {neden}                                   surum farki, servis duruyor
//	servis -> parca   durum     {durum}                                   tepsi icin; her degisiklikte
//	servis -> parca   gorev     {gorev, tur, arg, zaman_asimi_sn}
//	servis -> parca   iptal     {gorev}
//	parca  -> servis  cikti     {gorev, akis, veri}
//	parca  -> servis  bitti     {gorev, kod, hata, sonuc}                 gorevin son satiri
//	parca  -> servis  gunluk    {veri}                                    servis gunlugune yazilir
//	parca  -> servis  masa_bilet_iste {istek, yenile}                     Asama 7.3: masa bileti
//	servis -> parca   masa_bilet {istek, bilet, sure_sn, merkez, hata, neden}
//	parca  -> servis  masa_durum {masa}                                   Asama 7.5: masa denetleyicisinin durumu
//	parca  -> servis  firlat_iste {istek, arg}                            Asama 13.8: hedef listesi ya da gonderim
//	servis -> parca   firlat_yanit {istek, sonuc, hata, neden}
//	parca  -> servis  son_girdi {son_girdi}                               0.7.23: son kullanici girdisi (Unix ms)
//
// son_girdi (0.7.23): parca oturumdaki son KULLANICI girdisinin anini
// (GetLastInputInfo; tus ya da icerik yok, yalniz zaman; Maestro'nun kendi
// girdi gorevleri suzulur) baglanir baglanmaz ve degistikce (en sik 10 sn'de
// bir) yollar; 0 bilinmiyor demektir. Servis boru basina saklar, tercih edilen
// oturumunkini merkeze nabiz.yuk.son_girdi_sn olarak bildirir.
//
// durum.izinler: merkezin izinler cercevesi servise gelince
// durum hemen yeniden yayinlanir; parca masa izni kapaliyken dinlemez ve
// pencere acmaz, dinleme izni kapaliyken dinlemez, el izni kapaliyken
// kamerayi acmaz.
//
// masa_bilet_iste (Asama 7.3): oturumdaki masa vekili bilet ister (yenile
// doluysa o bileti yeniler). Servis istegi merkeze kendi WebSocket'i
// uzerinden masa_bilet_iste olarak iletir; oturum kimligini parcanin
// beyanindan DEGIL, borunun dogrulanmis oturumundan koyar. Yanit ayni istek
// kimligiyle masa_bilet'tir: basarida bilet (gizli; gunluge yazilmaz),
// sure_sn (parca bitisi kendi saatiyle hesaplar) ve merkez (vekilin gidecegi
// taban adres, servisin kimligindeki merkez); hatada hata kodu (masa_kapali,
// masa_yok, cevrimdisi, bilet_gecersiz, cok_fazla_istek) ve Turkce neden.
// Ajan belirteci bu boruya hicbir zaman yazilmaz.
//
// masa_durum (Asama 7.5): parcadaki masa denetleyicisi (alkis dinleyicisi +
// pencere) durumu degisince ve her baglantida yollar; servis oturum basina
// saklar ve merkeze bilgi.masa olarak bildirir (protokol.MasaBilgisi). Servis
// kendi masa ayarini parcaya durum.masa_kapali ile bildirir; kapaliyken
// parca mikrofonu dinlemez.
//
// gorev kimligi servisin urettigi yerel kimliktir (merkezin g_... kimligi
// degil). Zaman asimi ve iptalin yetkisi serviste kalir: servis kendi gorev
// baglami kesilince iptal yollar; zaman_asimi_sn yalniz bir guvenlik agidir
// (servis yolladigi iptal kaybolursa parca gorevi kendi keser). Boru koparsa
// parca suren butun gorevleri oldurur; servis bekleyen gorevleri
// "oturum_koptu" ile bitirir.
//
// # Denetim ve durum borulari
//
// \\.\pipe\<onek>-denetim yalniz SYSTEM ve Administrators'a aciktir
// (yukseltilmis yonetici); \\.\pipe\<onek>-durum oturum acmis her kullaniciya
// (Authenticated Users) okuma/yazma acar ve yalniz "durum" komutunu kabul
// eder. Istemci tek satir Istek yollar, servis tek satir Yanit verir.
//
//	istek {komut: "durum" | "durdur" | "kaldir", kod, veriyi_koru}
//	istek {komut: "guncelle-yerine", yol, surum, bildirim, imza}   Asama 4, yalniz denetim borusu
//	yanit {tamam, hata, ileti, durum, surum}
package oturumipc

import (
	"bufio"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"sync"
	"time"

	"github.com/ubden/maestro/protokol"
)

// EnBuyukSatir, borudaki tek satirin en buyuk boyutudur.
const EnBuyukSatir = 4 << 20

// Ileti turleri.
const (
	TMerhaba   = "merhaba"
	THosgeldin = "hosgeldin"
	TKapan     = "kapan"
	TDurum     = "durum"
	TGorev     = "gorev"
	TIptal     = "iptal"
	TCikti     = "cikti"
	TBitti     = "bitti"
	TGunluk    = "gunluk"

	// Asama 7.3.
	TMasaBiletIste = "masa_bilet_iste"
	TMasaBilet     = "masa_bilet"

	// Asama 7.5.
	TMasaDurum = "masa_durum"

	// Asama 13.8: cihazlar arasi firlatma. Parca (el kontrolu) firlat_iste
	// yollar: Arg {"hedefler":true} (hedef listesi) ya da protokol.FirlatIste
	// (gonderim; Istek alani bos, servis merkeze kendi kimligini koyar).
	// Servis merkeze kendi WebSocket'inden sorar ve ayni Istek'le firlat_yanit
	// doner: Sonuc protokol.FirlatHedefler ya da protokol.FirlatSonuc; boru
	// ya da merkez hatasinda Hata + Neden.
	TFirlatIste  = "firlat_iste"
	TFirlatYanit = "firlat_yanit"

	// 0.7.23: son kullanici girdisinin ani (Ileti.SonGirdi, Unix ms).
	TSonGirdi = "son_girdi"
)

// FirlatHedeflerArg, firlat_iste'nin hedef listesi bicimidir.
type FirlatHedeflerArg struct {
	Hedefler bool `json:"hedefler"`
}

// Ileti, oturum borusundaki tek satirdir. Alanlarin hangisinin dolu oldugu
// ture baglidir (paket belgesine bakin).
type Ileti struct {
	T string `json:"t"`

	// merhaba / hosgeldin
	Surum     string `json:"surum,omitempty"`
	PID       int    `json:"pid,omitempty"`
	Oturum    uint32 `json:"oturum,omitempty"`
	Kullanici string `json:"kullanici,omitempty"`
	Claude    bool   `json:"claude,omitempty"`
	// Yetenekler (Asama 9, merhaba), parcanin yurutebildigi oturum
	// gorevlerinin yetenekleridir (ekran, pencere, girdi, kisayol); servis
	// tercih edilen oturumun parcasininkileri merkeze bildirir.
	Yetenekler []string `json:"yetenekler,omitempty"`

	// gorev / iptal / cikti / bitti
	Gorev        string          `json:"gorev,omitempty"`
	Tur          string          `json:"tur,omitempty"`
	Arg          json.RawMessage `json:"arg,omitempty"`
	ZamanAsimiSn int             `json:"zaman_asimi_sn,omitempty"`
	Akis         string          `json:"akis,omitempty"`
	Veri         string          `json:"veri,omitempty"`
	Kod          int             `json:"kod,omitempty"` // yoksa 0
	Hata         string          `json:"hata,omitempty"`
	Sonuc        json.RawMessage `json:"sonuc,omitempty"`

	// durum / kapan
	Durum *Durum `json:"durum,omitempty"`
	Neden string `json:"neden,omitempty"`

	// masa_bilet_iste / masa_bilet (Asama 7.3)
	Istek  string `json:"istek,omitempty"`
	Yenile string `json:"yenile,omitempty"`
	Bilet  string `json:"bilet,omitempty"`
	SureSn int    `json:"sure_sn,omitempty"`
	Merkez string `json:"merkez,omitempty"`
	// DokunusKaniti, servisin masa.json'dan okudugu kiptir (masavekil.Dokunus*).
	DokunusKaniti string `json:"dokunus_kaniti,omitempty"`

	// masa_durum (Asama 7.5)
	Masa *protokol.MasaBilgisi `json:"masa,omitempty"`

	// son_girdi (0.7.23): Unix milisaniye; 0 bilinmiyor.
	SonGirdi int64 `json:"son_girdi,omitempty"`
}

// SonGorev, servisin bitirdigi son gorevin ozetidir.
type SonGorev struct {
	Tur   string    `json:"tur"`
	Kod   int       `json:"kod"`
	Hata  string    `json:"hata,omitempty"`
	Bitis time.Time `json:"bitis"`
}

// KodDurumu, gecerli bir durdurma kodunun varligidir (kodun kendisi degil).
type KodDurumu struct {
	Islem string    `json:"islem"` // durdur | kaldir
	Bitis time.Time `json:"bitis"`
}

// OturumDurumu, servisin izledigi tek oturumdur.
type OturumDurumu struct {
	protokol.OturumOzeti
	YardimciPID  uint32 `json:"yardimci_pid,omitempty"`
	YenidenSayi  int    `json:"yeniden_sayi,omitempty"`   // parca kac kez yeniden baslatildi
	SonHata      string `json:"son_hata,omitempty"`       // son baslatma hatasi
	BirSonrakiSn int    `json:"bir_sonraki_sn,omitempty"` // yeniden baslatmaya kalan sure
}

// Durum, servisin durum ozetidir: tepsiye itilir, durum komutuna doner.
// Gizli deger (belirtec, kod) icermez.
type Durum struct {
	Surum       string         `json:"surum"`
	PID         int            `json:"pid"`
	Onplan      bool           `json:"onplan,omitempty"`
	VeriDizini  string         `json:"veri_dizini,omitempty"`
	Baslangic   time.Time      `json:"baslangic"`
	Bagli       bool           `json:"bagli"`
	AjanID      string         `json:"ajan_id,omitempty"`
	Ad          string         `json:"ad,omitempty"`
	Merkez      string         `json:"merkez,omitempty"`
	SunucuSurum string         `json:"sunucu_surum,omitempty"`
	Ayrildi     string         `json:"ayrildi,omitempty"` // veda nedeni (yeniden baglanma bekleniyor)
	Gorevler    int            `json:"gorevler"`
	SonGorev    *SonGorev      `json:"son_gorev,omitempty"`
	Kod         *KodDurumu     `json:"kod,omitempty"`
	Oturumlar   []OturumDurumu `json:"oturumlar"`
	// Guncelleme, Asama 4: kendini guncelleme durumu (eski serviste yok).
	Guncelleme *protokol.GuncellemeBilgisi `json:"guncelleme,omitempty"`
	// Koruma, gorev 3.6: acilistaki guvenlik duvari ve Defender denetiminin
	// sonucu (denetim bitmediyse ya da eski serviste yok).
	Koruma *protokol.KorumaBilgisi `json:"koruma,omitempty"`
	// MasaKapali, Asama 7.5: servisin masa ayari kapali (masa.json ya da
	// --masa=false); parca alkis dinlemez, pencere acmaz.
	MasaKapali bool `json:"masa_kapali,omitempty"`
	// Izinler, merkezin bu ajan icin son bildirdigi izinlerdir
	// (nil: henuz gelmedi ya da eski merkez). Parca dinleyiciyi, pencereyi
	// ve tepsiyi buna uydurur; zorlama merkezde ve paneldedir.
	Izinler *protokol.AjanIzinleri `json:"izinler,omitempty"`
}

// Denetim komutlari.
const (
	KomutDurum  = "durum"
	KomutDurdur = "durdur"
	KomutKaldir = "kaldir"
	// KomutGuncelleYerine (Asama 4, yalniz denetim borusu): yukseltilmis
	// kurulum (kur) calisan servisten yeni ikiliye gecmesini ister. Servis
	// Yol'daki dosyayi korumali yere kopyalar ve IMZALI bildirimle (Bildirim,
	// Imza; bossa merkezden alinir) dogrular; kurallar kendi guncellemesiyle
	// aynidir. Imzasiz ikili yalniz kurulu surum gelistirme surumuyse kabul
	// edilir. Dogrulanirsa yanit verir, sonra veda edip yeniden baslar.
	KomutGuncelleYerine = "guncelle-yerine"
)

// Istek, denetim ya da durum borusundaki tek istektir.
type Istek struct {
	Komut      string `json:"komut"`
	Kod        string `json:"kod,omitempty"`
	VeriyiKoru bool   `json:"veriyi_koru,omitempty"`

	// guncelle-yerine alanlari.
	Yol      string `json:"yol,omitempty"`      // yeni ikilinin yolu
	Surum    string `json:"surum,omitempty"`    // yeni ikilinin bildirdigi surum
	Bildirim string `json:"bildirim,omitempty"` // bildirim.json icerigi (bayti baytina)
	Imza     string `json:"imza,omitempty"`     // bildirim.json.imza icerigi
}

// Yanit, denetim istegine verilen tek yanittir.
type Yanit struct {
	Tamam bool   `json:"tamam"`
	Hata  string `json:"hata,omitempty"`  // kisa kod: kod_gecersiz, kod_yok, cok_deneme, yasak...
	Ileti string `json:"ileti,omitempty"` // Turkce aciklama
	Durum *Durum `json:"durum,omitempty"`
	// Surum, guncelle-yerine'de gecilecek surumdur.
	Surum string `json:"surum,omitempty"`
}

// Denetim hata kodlari.
const (
	HataKodYok       = "kod_yok"       // gecerli durdurma kodu yok (merkezden alinmamis ya da suresi dolmus)
	HataKodGecersiz  = "kod_gecersiz"  // kod tutmadi
	HataCokDeneme    = "cok_deneme"    // cok fazla yanlis deneme; kod gecersiz kilindi
	HataYasak        = "yasak"         // bu boruda bu komut yok
	HataBilinmeyen   = "bilinmeyen"    // komut bilinmiyor
	HataServisHatasi = "servis_hatasi" // servis islemi yapamadi

	// guncelle-yerine hatalari.
	HataDogrulanamadi = "dogrulanamadi" // yeni ikili imzali bildirimle dogrulanamadi
	HataMesgul        = "mesgul"        // gorevler suruyor; sonra yeniden deneyin
	HataAyniSurum     = "ayni_surum"    // bu surum zaten kurulu
	HataOnayBekliyor  = "onay_bekliyor" // onceki guncelleme saglik onayi bekliyor
)

// Yazici, boruya satir satir JSON yazar; es zamanli kullanilabilir.
type Yazici struct {
	mu sync.Mutex
	w  io.Writer
}

// YeniYazici, w'ya yazan yazici kurar.
func YeniYazici(w io.Writer) *Yazici { return &Yazici{w: w} }

// Yaz, degeri tek satir olarak yazar.
func (y *Yazici) Yaz(v any) error {
	ham, err := json.Marshal(v)
	if err != nil {
		return err
	}
	if len(ham)+1 > EnBuyukSatir {
		return fmt.Errorf("satir cok buyuk (%d bayt)", len(ham))
	}
	ham = append(ham, '\n')
	y.mu.Lock()
	defer y.mu.Unlock()
	_, err = y.w.Write(ham)
	return err
}

// Okuyucu, borudan satir satir JSON okur.
type Okuyucu struct {
	s *bufio.Scanner
}

// YeniOkuyucu, r'den okuyan okuyucu kurar.
func YeniOkuyucu(r io.Reader) *Okuyucu {
	s := bufio.NewScanner(r)
	s.Buffer(make([]byte, 0, 64<<10), EnBuyukSatir)
	return &Okuyucu{s: s}
}

// ErrSatirBuyuk, sinirdan buyuk satir geldiginde doner (baglanti kapatilmali).
var ErrSatirBuyuk = errors.New("satir siniri asildi")

// Oku, siradaki satiri hedefe cozer. Akis bittiyse io.EOF doner. Bos
// satirlar atlanir; cozulemeyen satir hata degildir, atlanir (ileri uyum).
func (o *Okuyucu) Oku(hedef any) error {
	for o.s.Scan() {
		satir := o.s.Bytes()
		if len(satir) == 0 {
			continue
		}
		if err := json.Unmarshal(satir, hedef); err != nil {
			continue
		}
		return nil
	}
	if err := o.s.Err(); err != nil {
		if errors.Is(err, bufio.ErrTooLong) {
			return ErrSatirBuyuk
		}
		return err
	}
	return io.EOF
}
