package protokol

import (
	"crypto/pbkdf2"
	"crypto/sha256"
	"errors"
	"strings"
	"time"
)

// Bu dosya Asama 3 (istemci kabugu: servis, oturum parcasi, durdurma kodu,
// veda) eklerini tutar. Hepsi eklemelidir: eski merkez yeni cerceveleri,
// eski ajan yeni gorev turlerini tanimaz ve yok sayar ("desteklenmiyor").

// Yeni mesaj turleri (ajan -> merkez).
const (
	// TVeda, ajanin bilerek ayrildigini bildirir (servis durdurma, kapanis,
	// uyku, guncelleme, kaldirma). Ardindan baglanti kapanir; merkez bu
	// kopusu "beklenmedik" saymaz.
	TVeda = "veda"
	// TBilgi, baglanti surerken degisen bilgiyi (oturum, kilit, yetenekler)
	// yeniden bildirir. Bicim merhaba.bilgi ile aynidir.
	TBilgi = "bilgi"
)

// Veda nedenleri.
const (
	VedaDurduruldu = "durduruldu" // durdurma koduyla ya da konsolda Ctrl-C ile
	VedaKapanis    = "kapanis"    // isletim sistemi kapaniyor ya da yeniden basliyor
	VedaUyku       = "uyku"       // cihaz uykuya geciyor
	VedaGuncelleme = "guncelleme" // ajan kendini guncelliyor (Asama 4.3)
	VedaKaldirildi = "kaldirildi" // ajan kaldirma koduyla kaldiriliyor
)

// Veda, ajanin duzgun ayrilis bildirimidir.
type Veda struct {
	Neden string `json:"neden"`
}

// BilgiMesaji, guncel bilgiyi tasir.
type BilgiMesaji struct {
	Bilgi Bilgi `json:"bilgi"`
}

func (*Veda) MesajTuru() string        { return TVeda }
func (*BilgiMesaji) MesajTuru() string { return TBilgi }

// Yeni gorev turleri.
const (
	// TurOturumBilgi, servis kipindeki ajanin etkilesimli oturumlarini listeler.
	TurOturumBilgi = "oturum_bilgi"
	// TurDurdurmaKodu, merkezin urettigi durdurma/kaldirma kodunun ozetini
	// ajana iletir. Yalniz /yerel/durdurma-kodu ile gonderilir.
	TurDurdurmaKodu = "durdurma_kodu"
)

// Yeni hata kodlari.
const (
	HataOturumYok   = "oturum_yok"   // kullanici oturumunda calisan parca bagli degil (kimse oturum acmamis)
	HataOturumKoptu = "oturum_koptu" // gorev surerken oturum parcasi kapandi
)

// OturumOzeti, servis kipindeki ajanin bir etkilesimli Windows oturumudur.
type OturumOzeti struct {
	Kimlik    uint32 `json:"oturum"`    // Windows oturum kimligi
	Kullanici string `json:"kullanici"` // alan adi olmadan
	Etkin     bool   `json:"etkin"`     // WTSActive (bagli degilse false: kullanici degistirme, kopuk RDP)
	Konsol    bool   `json:"konsol"`    // fiziksel konsoldaki oturum
	Kilitli   bool   `json:"kilitli"`
	Yardimci  bool   `json:"yardimci"` // oturum parcasi (tepsi) bagli
}

// OturumBilgiSonuc, oturum_bilgi gorevinin sonucudur.
type OturumBilgiSonuc struct {
	Oturumlar []OturumOzeti `json:"oturumlar"`
}

// OturumSecimi, oturuma bagli gorev turlerinin argumanindaki ortak secim
// alanlaridir (kabuk, claude, dosya_yukle, dosya_indir, dosya_bul, kilitle).
// Yalniz servis kipindeki ajan dikkate alir.
type OturumSecimi struct {
	// Oturum, gorevin calisacagi oturumun kullanici adi ya da oturum
	// kimligidir; bossa etkin konsol oturumu (ya da tek oturum) secilir.
	Oturum string `json:"oturum,omitempty"`
	// Sistem, gorevi servisin kendisinde (Windows'ta SYSTEM, Linux'ta servis
	// kullanicisi) calistirir. Yalniz kabuk ve dosya_* gorevlerinde gecerlidir.
	Sistem bool `json:"sistem,omitempty"`
}

// Durdurma kodu islemleri.
const (
	IslemDurdur = "durdur"
	IslemKaldir = "kaldir"
)

const (
	// DurdurmaYontemi, durdurma kodu ozetinin yontemidir.
	DurdurmaYontemi = "pbkdf2-sha256"
	// DurdurmaYinelemesi, merkezin kullandigi PBKDF2 yineleme sayisidir.
	DurdurmaYinelemesi = 100_000
	// VarsayilanDurdurmaSuresiSn, durdurma kodunun varsayilan omrudur (10 dk).
	VarsayilanDurdurmaSuresiSn = 10 * 60
	// EnCokDurdurmaSuresiSn, durdurma kodunun en uzun omrudur (24 saat).
	EnCokDurdurmaSuresiSn = 24 * 60 * 60
	// DurdurmaKoduUzunlugu, durdurma kodunun karakter sayisidir (Crockford base32).
	DurdurmaKoduUzunlugu = 8
)

// DurdurmaKoduArg, durdurma_kodu gorevinin argumanidir. Kodun kendisi
// gonderilmez; yalniz tuzlu ozeti gider. Tuz ve ozet base64 (std, dolgulu).
type DurdurmaKoduArg struct {
	Islem    string `json:"islem"`  // durdur | kaldir
	Yontem   string `json:"yontem"` // pbkdf2-sha256
	Tuz      string `json:"tuz"`
	Yineleme int    `json:"yineleme"`
	Ozet     string `json:"ozet"`
	SureSn   int    `json:"sure_sn"` // ajan gecerliligi kendi saatiyle hesaplar
}

// DurdurmaKoduSonuc, durdurma_kodu gorevinin sonucudur.
type DurdurmaKoduSonuc struct {
	Islem      string    `json:"islem"`
	Gecerlilik time.Time `json:"gecerlilik"` // ajanin saatiyle
}

// KodDuzle, elle yazilan kodu sadelestirir: buyuk harfe cevirir, tire ve
// boslugu atar, Crockford kuralina gore O->0, I/L->1 yapar.
func KodDuzle(s string) string {
	var b strings.Builder
	for _, r := range strings.ToUpper(s) {
		switch r {
		case '-', ' ', '\t', '\r', '\n':
			continue
		case 'O':
			r = '0'
		case 'I', 'L':
			r = '1'
		}
		b.WriteRune(r)
	}
	return b.String()
}

// DurdurmaOzeti, durdurma kodunun PBKDF2-HMAC-SHA256 ozetidir (32 bayt).
// Kod once KodDuzle ile sadelestirilir.
func DurdurmaOzeti(kod string, tuz []byte, yineleme int) ([]byte, error) {
	if yineleme < 1 {
		return nil, errors.New("yineleme sayisi gecersiz")
	}
	return pbkdf2.Key(sha256.New, KodDuzle(kod), tuz, yineleme, sha256.Size)
}
