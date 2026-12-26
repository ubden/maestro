package protokol

import (
	"encoding/json"
	"fmt"
	"net/url"
	"strings"
	"time"
	"unicode/utf8"
)

// Bu dosya Asama 10 (agdaki cihazlar: televizyon, ADB) eklerini tutar.
// Hepsi eklemelidir:
//   - eski ajan "tv" turunu tanimaz ("desteklenmiyor") ve "tv" yetenegini
//     bildirmez; yeni merkez ona tv gorevi hic gondermez (yetenek_yok);
//   - eski merkez /yerel/tv ucunu bilmez (404); komut satiri bunu acikca
//     soyler (merkez-kur.sh).
//
// Ajan, cihaza yalniz KENDI yerel alt aginda (ozel IPv4 agi) ulasir; baska ag
// taranmaz, genel bir "adb shell" gecidi yoktur: yalniz asagidaki islemler,
// argumanlari dogrulanarak yapilir. Cihaz adresle degil kimlikle (seri no +
// MAC) taninir: kayitli adres tutmazsa ajan kendi aginda arar, baglaninca seri
// no denetlenir; tutmuyorsa islem yapilmaz.

// TurTv, televizyon gorev ailesidir (TvArg.Islem). Yalniz merkezin /yerel/tv
// ucundan gonderilir (cihaz kaydi, kimlik ve ajan secimi orada);
// /yerel/gorev bu turu kabul etmez.
const TurTv = "tv"

// YetenekTv, ajanin ADB istemcisini ve tv gorevlerini yurutebildigini
// soyler (Windows ve Linux; servis ya da konsol kipinde, oturum parcasi
// degil).
const YetenekTv = "tv"

// YetenekTvParcali, ajanin "kur"da parcali paketleri (.apkm, .xapk, .apks:
// kokte base.apk ve split parcalari olan zip), imza sertifikasi denetimini
// (TvArg.Imza) ve dil secimini (TvArg.Diller) bildigini soyler (eklemedir,
// 2026-11-30). Eski ajan bu alanlari sessizce yok sayardi: merkez parcali
// paket, imza ya da dil iceren kur'u yalniz bu yetenegi bildiren ajana
// gonderir.
const YetenekTvParcali = "tv_parcali"

// TV islemleri (TvArg.Islem).
const (
	TvBul         = "bul"         // ajanin kendi alt aginda Fire TV/ADB cihazlarini arar (mDNS, SSDP/DIAL, 5555 yoklamasi)
	TvBaglan      = "baglan"      // adrese baglanir, eslesir (ilk seferde televizyonda onay), cihazin kimligini dondurur
	TvDurum       = "durum"       // guc (uyanik/uykuda), on plandaki uygulama, ses, model
	TvTus         = "tus"         // kumanda tuslari (sabit tablo)
	TvAc          = "ac"          // uygulama ac (paket adi ya da sabit takma ad)
	TvKapat       = "kapat"       // uygulamayi durdur (force-stop)
	TvUygulamalar = "uygulamalar" // kurulu uygulamalar
	TvBaglanti    = "baglanti"    // http/https adresi ac (VIEW)
	TvYaz         = "yaz"         // metin yaz (yalniz ASCII; metin GIZLIDIR)
	TvSes         = "ses"         // ses ac/kis/sessiz/ayarla/durum
	TvUyut        = "uyut"        // uyku (KEYCODE_SLEEP)
	TvUyandir     = "uyandir"     // uyandir (KEYCODE_WAKEUP; ulasilamazsa Wake-on-LAN)
	TvEkran       = "ekran"       // tek kare ekran goruntusu (Asama 9'un ozel sonuc yolu)
	TvKur         = "kur"         // APK ya da parcali paket (.apkm, .xapk, .apks) kur (her zaman onay karti)
	TvKaldir      = "kaldir"      // uygulama kaldir (her zaman onay karti)
)

// TvIslemleri, ajanin tanidigi islemlerdir (sirali).
var TvIslemleri = []string{TvBul, TvBaglan, TvDurum, TvTus, TvAc, TvKapat, TvUygulamalar, TvBaglanti, TvYaz, TvSes, TvUyut, TvUyandir, TvEkran, TvKur, TvKaldir}

// TvIslemiGecerli, adin ajanin tanidigi bir tv islemi oldugunu soyler.
func TvIslemiGecerli(s string) bool {
	for _, v := range TvIslemleri {
		if v == s {
			return true
		}
	}
	return false
}

// TvKimlikGerekir, islemin kayitli bir cihaza (seri no denetimiyle) yapildigini
// soyler; bul ve baglan haric hepsi.
func TvKimlikGerekir(islem string) bool {
	return islem != TvBul && islem != TvBaglan && TvIslemiGecerli(islem)
}

// TvHerZamanOnay, islemin her zaman onay karti istedigini soyler (sahibin
// karari: APK kurma ve kaldirma). Merkez bunu zorlamaz; Maestro'nun izin
// onerisinde "ask" kurali olarak yazilir.
func TvHerZamanOnay(islem string) bool { return islem == TvKur || islem == TvKaldir }

// Ses alt islemleri (TvArg.Ses).
const (
	TvSesAc     = "ac"     // KEYCODE_VOLUME_UP x adim
	TvSesKis    = "kis"    // KEYCODE_VOLUME_DOWN x adim
	TvSesSessiz = "sessiz" // KEYCODE_VOLUME_MUTE (ac/kapa)
	TvSesAyarla = "ayarla" // yuzde 0-100 (cihazin ses araligina cevrilir)
	TvSesDurum  = "durum"  // yalniz okur
)

// TV sinirlari.
const (
	TvVarsayilanPort  = 5555
	TvEnCokTus        = 20        // tek istekte en cok tus
	TvEnCokTekrar     = 10        // tus dizisinin tekrari
	TvEnCokSesAdimi   = 15        // ses ac/kis adimi
	TvEnCokMetin      = 500       // yaz: en cok karakter
	TvEnCokURL        = 2048      // baglanti: en cok bayt
	TvEnCokApk        = 512 << 20 // kur: en buyuk APK ya da parcali paket (ve paketteki tek parcanin acilmis boyutu)
	TvEnCokAcilmis    = 1 << 30   // kur: parcali paketten secilen parcalarin acilmis toplami
	TvEnCokParca      = 256       // kur: parcali paketin kokundeki .apk girdisi (dil parcalari dahil)
	TvEnCokGirdi      = 4096      // kur: parcali paketin butun zip girdileri
	TvEnCokDil        = 20        // kur: --diller
	TvEnCokPaketAdi   = 150
	TvEnCokOnayBekle  = 120 // baglan: televizyonda onay icin en cok bekleme (sn)
	TvVarsayilanOnay  = 45  // baglan: varsayilan onay bekleme (sn)
	TvVarsayilanKesif = 3000
	TvEnCokKesif      = 10000
)

// Asama 10 hata kodlari.
const (
	HataTvYok           = "tv_yok"           // merkez: kayitli cihaz yok ya da ad cozulemedi
	HataOnayBekleniyor  = "onay_bekleniyor"  // televizyondaki "USB hata ayiklamaya izin verilsin mi?" sorusu yanitlanmadi
	HataOnayReddedildi  = "onay_reddedildi"  // televizyonda izin verilmedi (cihaz baglantiyi kapatti)
	HataEslesmeYok      = "eslesme_yok"      // cihaz ajanin anahtarini tanimiyor (eslesme yok ya da kaldirilmis): tv ekle
	HataCihazBulunamadi = "cihaz_bulunamadi" // kayitli adres tutmadi, ajanin aginda seri no'su uyan cihaz bulunamadi
	HataAdbKapali       = "adb_kapali"       // adreste ADB yanit vermiyor (gelistirici seceneklerinde ADB hata ayiklama kapali olabilir)
	// HataCihazUlasilamiyor (2026-12-01, eklemedir): kayitli adres yanit
	// vermiyor (zaman asimi, yol yok ya da ret; ARP'ta televizyonun MAC'i
	// yok) ve adresin degistigine dair iz yok: televizyon KAPALI YA DA AGDA
	// DEGIL. Ajan /24 taramasi yapmadan en gec ~5 sn'de doner (TvArg.Tara
	// verilirse tarar). Eski merkez bu kodu bilmez: sonraki ajani denemez,
	// eski komut satiri genel gorev hatasi (80) gosterir.
	HataCihazUlasilamiyor = "cihaz_ulasilamiyor"
	HataTLSGerekli        = "tls_gerekli"       // cihaz kablosuz hata ayiklama (TLS eslesmesi) istiyor; desteklenmiyor
	HataAgDisi            = "ag_disi"           // adres ajanin kendi yerel (ozel) alt aginda degil
	HataAsciiDisi         = "ascii_disi"        // yaz: metinde ASCII disi karakter (Turkce harf) var; ADBKeyboard olmadan yazilamaz
	HataPaketYok          = "paket_yok"         // uygulama kurulu degil
	HataTvKomut           = "tv_komut_hatasi"   // televizyondaki komut basarisiz (ayrinti err akisinda)
	HataKurulumBasarisiz  = "kurulum_basarisiz" // pm install/uninstall Failure dondu
	HataKorunanPaket      = "korunan_paket"     // sistem paketi kaldirilmaz
	HataApkGecersiz       = "apk_gecersiz"      // APK degil (zip imzasi yok), cok buyuk, adi gecersiz ya da parcali paket guvenlik denetiminden gecmedi
	HataSeciciAcik        = "secici_acik"       // baglanti: televizyon adresin hangi uygulamayla acilacagini soruyor ("Bununla ac" penceresi)
	HataKorumaliEkran     = "korumali_ekran"    // ekran: screencap 0 bayt dondu (on plandaki uygulama ekran goruntusune izin vermiyor)
	HataImzaUyusmuyor     = "imza_uyusmuyor"    // kur: imza sertifikasi --imza ile ya da parcalar arasinda tutmadi (ya da --imza verildi ama okunamadi); kurulmadi
	HataIslemciUyumsuz    = "islemci_uyumsuz"   // kur: parcali pakette cihazin islemcisine (ABI) uyan parca yok; kurulmadi
)

// TvDillerHepsi, TvArg.Diller'in ozel degeridir (tek basina): paketteki
// butun dil parcalari alinir.
const TvDillerHepsi = "hepsi"

// TvKurUzantilari, kur'un kabul ettigi dosya uzantilaridir. Dosyanin tek APK
// mi parcali paket mi oldugu uzantiya degil icerige bakilarak belirlenir;
// uzanti yalniz ilk elemedir.
var TvKurUzantilari = []string{".apk", ".apkm", ".xapk", ".apks"}

// TvKurUzantisiGecerli, dosya adinin kur'un kabul ettigi uzantilardan biriyle
// bittigini soyler (buyuk/kucuk harf duyarsiz).
func TvKurUzantisiGecerli(ad string) bool {
	k := strings.ToLower(strings.TrimSpace(ad))
	for _, u := range TvKurUzantilari {
		if strings.HasSuffix(k, u) && len(k) > len(u) {
			return true
		}
	}
	return false
}

// TvParcaliUzanti, adin parcali paket uzantisi (.apkm, .xapk, .apks) tasidigini soyler.
func TvParcaliUzanti(ad string) bool {
	return TvKurUzantisiGecerli(ad) && !strings.HasSuffix(strings.ToLower(strings.TrimSpace(ad)), ".apk")
}

// TvImzaDuzle, imza sertifikasi ozetini (SHA-256; 64 hex, iki nokta, bosluk
// ve buyuk harf olabilir: apksigner ve keytool bicimleri) 64 kucuk hex'e
// cevirir.
func TvImzaDuzle(s string) (string, bool) {
	s = strings.ToLower(strings.NewReplacer(":", "", " ", "", "-", "").Replace(strings.TrimSpace(s)))
	if len(s) != 64 {
		return "", false
	}
	for _, r := range s {
		if !(r >= '0' && r <= '9' || r >= 'a' && r <= 'f') {
			return "", false
		}
	}
	return s, true
}

// TvDilleriDuzle, dil listesini dogrular ve duzler: 2-3 harfli dil kodlari
// (kucuk harfe cevrilir, yinelenen atilir; en cok TvEnCokDil) ya da tek basina
// TvDillerHepsi. Bos liste gecerlidir (varsayilan: cihazin dili ve en).
func TvDilleriDuzle(l []string) ([]string, bool) {
	var d []string
	gorulen := map[string]bool{}
	for _, x := range l {
		x = strings.ToLower(strings.TrimSpace(x))
		if x == "" {
			continue
		}
		if x == TvDillerHepsi {
			if len(l) != 1 {
				return nil, false
			}
			return []string{TvDillerHepsi}, true
		}
		if len(x) < 2 || len(x) > 3 || strings.Trim(x, "abcdefghijklmnopqrstuvwxyz") != "" {
			return nil, false
		}
		if !gorulen[x] {
			gorulen[x] = true
			d = append(d, x)
		}
	}
	if len(d) > TvEnCokDil {
		return nil, false
	}
	return d, true
}

// TvUygulamaYok, baglanti isleminde TvArg.Uygulama'nin ozel degeridir:
// adresin makine adina gore uygulama secilmez (eski davranis; televizyon
// "Bununla ac" penceresi cikarabilir).
const TvUygulamaYok = "yok"

// TvHedef, islemin yapilacagi cihazin kimligidir (merkezin kaydindan).
type TvHedef struct {
	// Seri, cihazin seri numarasidir (getprop ro.serialno). Kimlik isteyen
	// islemlerde zorunludur; baglaninca denetlenir.
	Seri string `json:"seri,omitempty"`
	// Macler, cihazin bilinen MAC adresleridir: ajanin ARP tablosunda yeni
	// adresi bulmak ve Wake-on-LAN icin (kimlik denetimi seri no'dur).
	Macler []string `json:"macler,omitempty"`
	// Adres ve Port, son bilinen IPv4 adresi ve ADB portudur (0: 5555).
	Adres string `json:"adres,omitempty"`
	Port  int    `json:"port,omitempty"`
	// Ad, merkezin kaydindaki addir; yalniz bilgi (kullanim kaydi, iletiler).
	Ad string `json:"ad,omitempty"`
}

// TvArg, tv gorevinin argumanidir.
type TvArg struct {
	Islem string   `json:"islem"`
	Hedef *TvHedef `json:"hedef,omitempty"`

	// Tara (kimlikli islemler; 2026-12-01, eklemedir): cihaz kayitli
	// adreste ve ARP'ta bulunamazsa ajanin aginda tam kesif yapilir (mDNS,
	// SSDP, /24'te ADB portu; eski davranis, ~5-15 sn). Verilmezse tarama
	// yalniz adres degismis gorunuyorsa yapilir (kayitli adreste baska cihaz,
	// ARP'ta o adreste baska MAC, adres ajanin aginda degil); gorunmuyorsa
	// ajan cihaz_ulasilamiyor ile hizla doner. Eski ajan alani tanimaz (her
	// zaman tarar).
	Tara bool `json:"tara,omitempty"`

	// bul: kesif suresi (ms; 0: 3000, en cok 10000).
	SureMs int `json:"sure_ms,omitempty"`

	// baglan: Adres (IPv4 ya da IPv4:port) ve televizyonda onay icin bekleme (sn).
	Adres       string `json:"adres,omitempty"`
	OnayBekleSn int    `json:"onay_bekle_sn,omitempty"`

	// tus: sabit tus adlari (ajan/tv tablosu) ve dizinin tekrari.
	Tuslar []string `json:"tuslar,omitempty"`
	Tekrar int      `json:"tekrar,omitempty"`

	// ac, kapat, kaldir: paket adi ya da sabit takma ad (netflix, youtube...).
	Paket string `json:"paket,omitempty"`

	// uygulamalar: sistem uygulamalari da (varsayilan: yalniz sonradan kurulanlar).
	Hepsi bool `json:"hepsi,omitempty"`

	// baglanti: acilacak adres (yalniz http/https).
	Baglanti string `json:"baglanti,omitempty"`
	// Uygulama (baglanti): adresin yoneltilecegi uygulama (paket adi ya da
	// sabit takma ad; kurulu olmali). Bossa ajan adresin makine adina gore
	// sabit tablodan secer (yalniz o paket kuruluysa); TvUygulamaYok: secmez.
	// Eski ajan bu alani tanimaz (paketsiz acar).
	Uygulama string `json:"uygulama,omitempty"`

	// yaz: GIZLIDIR (parola olabilir); merkez, ajan ve kayitlar metni yazmaz.
	Metin string `json:"metin,omitempty"`

	// ses: alt islem ve deger (ayarla: yuzde 0-100; ac/kis: adim 1-15).
	Ses   string `json:"ses,omitempty"`
	Deger *int   `json:"deger,omitempty"`

	// ekran: bicim (jpeg varsayilan | png), kalite, uzun kenar siniri (0:
	// 1920), merkezin hazir imzali PUT adresi ve satir ici siniri (Asama 9
	// EkranArg ile ayni kural).
	Bicim          string `json:"bicim,omitempty"`
	Kalite         int    `json:"kalite,omitempty"`
	EnBuyuk        int    `json:"en_buyuk,omitempty"`
	URL            string `json:"url,omitempty"`
	SatirIciSiniri int    `json:"satir_ici_siniri,omitempty"`

	// kur: merkezin S3'e koydugu APK'nin (ya da parcali paketin) hazir imzali
	// GET adresi, ozeti, boyutu ve adi (merkez doldurur).
	ApkURL    string `json:"apk_url,omitempty"`
	ApkSha256 string `json:"apk_sha256,omitempty"`
	ApkBoyut  int64  `json:"apk_boyut,omitempty"`
	ApkAd     string `json:"apk_ad,omitempty"`
	// Imza (kur): beklenen imza sertifikasinin SHA-256'si (64 kucuk hex;
	// TvImzaDuzle). Verilirse butun parcalarin sertifikasi bununla tutmali,
	// tutmazsa ya da okunamazsa kurulmaz (imza_uyusmuyor). Bossa denetlenmez;
	// ozet sonucta yine bildirilir. Yetenek: tv_parcali.
	Imza string `json:"imza,omitempty"`
	// Diller (kur, parcali paket): alinacak dil parcalari (TvDilleriDuzle).
	// Bossa cihazin dili ve "en"; [TvDillerHepsi]: hepsi. Yetenek: tv_parcali.
	Diller []string `json:"diller,omitempty"`
}

// TvCihazBilgisi, ajanin baglandigi cihazin kendi bildirdigidir.
type TvCihazBilgisi struct {
	Seri    string   `json:"seri"`
	Adres   string   `json:"adres"`
	Port    int      `json:"port"`
	Ag      string   `json:"ag,omitempty"` // ajanin bu adresi iceren agi (CIDR)
	Macler  []string `json:"macler,omitempty"`
	Model   string   `json:"model,omitempty"`
	Uretici string   `json:"uretici,omitempty"`
	Urun    string   `json:"urun,omitempty"`    // ro.product.name
	Android string   `json:"android,omitempty"` // ro.build.version.release
	FireOS  string   `json:"fire_os,omitempty"` // ro.build.version.name / fireos
	Ad      string   `json:"ad,omitempty"`      // cihazin kendi adi (settings global device_name)
	// AdresDegisti, cihazin kayitli adreste degil aranarak bulundugunu soyler.
	AdresDegisti bool `json:"adres_degisti,omitempty"`
	// MacDegisti, cihazin bildirdigi MAC'lerin kayittakilerle hic ortusmedigini
	// soyler (Wi-Fi MAC rastgelelestirmesi olabilir; kimlik seri no'dur).
	MacDegisti bool `json:"mac_degisti,omitempty"`
}

// TV ADB durumlari (TvBulunan.Adb).
const (
	TvAdbYetkili    = "yetkili"    // anahtarimiz taniniyor
	TvAdbEslesmemis = "eslesmemis" // ADB acik ama anahtarimiz tanimiyor (ilk baglantida televizyonda onay gerekir)
	TvAdbKapali     = "kapali"     // 5555 yanit vermiyor
	TvAdbTLS        = "tls"        // kablosuz hata ayiklama (TLS) istiyor
	TvAdbBilinmiyor = "bilinmiyor" // port acik ama el sikisma anlasilamadi
)

// TvBulunan, kesifte bulunan bir cihazdir.
type TvBulunan struct {
	Adres     string   `json:"adres"`
	Port      int      `json:"port,omitempty"`
	Ag        string   `json:"ag,omitempty"`
	Kaynaklar []string `json:"kaynaklar"` // mdns | ssdp | adb
	Ad        string   `json:"ad,omitempty"`
	Model     string   `json:"model,omitempty"`
	Uretici   string   `json:"uretici,omitempty"`
	Mac       string   `json:"mac,omitempty"` // ajanin ARP tablosundan
	Adb       string   `json:"adb,omitempty"`
	Seri      string   `json:"seri,omitempty"` // yalniz yetkili baglantida
	Kayitli   string   `json:"kayitli,omitempty"`
}

// TvSesDurumu, varsayilan medya akisinin (STREAM_MUSIC) sesidir.
type TvSesDurumu struct {
	Seviye int `json:"seviye"`
	EnCok  int `json:"en_cok,omitempty"`
	Yuzde  int `json:"yuzde"`
}

// TV guc durumlari (TvDurumu.Guc).
const (
	TvGucUyanik     = "uyanik"
	TvGucUykuda     = "uykuda"
	TvGucUyukluyor  = "uyukluyor" // Dozing / Dreaming (ekran koruyucu)
	TvGucBilinmiyor = "bilinmiyor"
)

// TV oynatma durumlari (TvOynatma.Durum; Android PlaybackState.state).
const (
	TvOynatmaDurdu        = "durdu"             // 1 STATE_STOPPED
	TvOynatmaDuraklatildi = "duraklatildi"      // 2 STATE_PAUSED
	TvOynatmaOynuyor      = "oynuyor"           // 3 STATE_PLAYING
	TvOynatmaIleriSariyor = "ileri_sariyor"     // 4 STATE_FAST_FORWARDING
	TvOynatmaGeriSariyor  = "geri_sariyor"      // 5 STATE_REWINDING
	TvOynatmaArabellek    = "arabellege_aliyor" // 6 STATE_BUFFERING
	TvOynatmaHata         = "hata"              // 7 STATE_ERROR
	TvOynatmaBaglaniyor   = "baglaniyor"        // 8 STATE_CONNECTING
	TvOynatmaAtliyor      = "atliyor"           // 9-11 STATE_SKIPPING_*
	TvOynatmaBilinmiyor   = "bilinmiyor"        // baska deger
)

// TvOynatma, etkin medya oturumunun durumudur (dumpsys media_session).
// Birden cok oturumda oynayan (3), yoksa gosterilmeye deger
// (TvOynatmaAnlamli) ilk oturum; hicbiri degilse alan bos kalir.
type TvOynatma struct {
	Paket     string `json:"paket"`
	Durum     string `json:"durum"`      // TvOynatma* sabitleri
	DurumKodu int    `json:"durum_kodu"` // PlaybackState.state
	// KonumMs, oynatma konumudur (ms; -1: bilinmiyor). Oynarken cihazin
	// acilistan beri suresiyle (/proc/uptime) o ana tasinir.
	KonumMs int64 `json:"konum_ms"`
}

// TvOynatmaAnlamli, medya oturumunun "durum"da gosterilmeye deger oldugunu
// soyler; eski oturum gosterilmez (0.7.6'da gercek cihaz ana ekranda ve
// uykudayken "durdu 0:00 (com.netflix.ninja)" yaziyordu). Oynuyor (3) ve
// arabellege aliyor (6) her zaman; durdu (1) ve yok (0) hicbir zaman; diger
// durumlar (duraklatildi 2, sarma, baglaniyor, atliyor, hata, bilinmeyen)
// yalniz oturumun paketi on plandaki paketse. Ajan oturumu secerken, komut
// eski ajandan gelen sonucu yazarken kullanir.
func TvOynatmaAnlamli(durumKodu int, paket, onPlan string) bool {
	switch durumKodu {
	case 3, 6:
		return true
	case 0, 1:
		return false
	}
	return paket != "" && paket == onPlan
}

// TvDurumu, durum isleminin sonucudur.
type TvDurumu struct {
	Guc    string       `json:"guc"`
	OnPlan string       `json:"on_plan,omitempty"` // on plandaki uygulamanin paketi ("Bununla ac" penceresinde "android")
	Ses    *TvSesDurumu `json:"ses,omitempty"`
	// Secici, on planda Android'in "Bununla ac" (ResolverActivity) penceresi
	// oldugunu soyler: televizyon bir adresin hangi uygulamayla acilacagini soruyor.
	Secici bool `json:"secici,omitempty"`
	// Oynatma, etkin medya oturumu (okunamazsa ya da oturum yoksa bos).
	Oynatma *TvOynatma `json:"oynatma,omitempty"`
}

// TvDeneme, cihaz aranirken denenen bir adresin sonucudur.
type TvDeneme struct {
	Adres string `json:"adres"`
	Sonuc string `json:"sonuc"`
}

// TvSonuc, tv gorevinin sonucudur. Merkez Kayit ve Uzerinden alanlarini
// ekler; ekran goruntusunun pikselleri (Ekran.Veri) saklanmaz (Asama 9 kurali).
type TvSonuc struct {
	Islem       string          `json:"islem"`
	Cihaz       *TvCihazBilgisi `json:"cihaz,omitempty"`
	Bulunanlar  []TvBulunan     `json:"bulunanlar,omitempty"`
	Aglar       []string        `json:"aglar,omitempty"` // bul: taranan aglar
	Durum       *TvDurumu       `json:"durum,omitempty"`
	Uygulamalar []string        `json:"uygulamalar,omitempty"`
	Paket       string          `json:"paket,omitempty"` // baglanti: adresin yoneltildigi paket (bos: uygulama belirtilmeden acildi); ac/kapat/kaldir: takma adin kurulu ilk adayi; kur: kurulan paket
	Tuslar      []string        `json:"tuslar,omitempty"`
	Karakter    int             `json:"karakter,omitempty"`    // yaz: televizyona gonderilen karakter sayisi (ekranda gorundugu dogrulanmaz)
	KlavyeAcik  *bool           `json:"klavye_acik,omitempty"` // yaz: yazmadan once ekran klavyesi acik miydi (mInputShown; bos: okunamadi; yalniz bilgi)
	OnPlan      string          `json:"on_plan,omitempty"`     // baglanti: komuttan sonra on plandaki paket; ekran (korumali_ekran): goruntuye izin vermeyen paket
	Ses         *TvSesDurumu    `json:"ses,omitempty"`
	Ekran       *EkranSonuc     `json:"ekran,omitempty"`
	Cikti       string          `json:"cikti,omitempty"` // kur/kaldir: pm'in ham yanit satiri (Success / Failure [...])
	// Guncellendi (kur): Paket kurulumdan once de televizyondaydi (var olan
	// uygulamanin uzerine kuruldu). Paket bossa adi bulunamadi; eski ajan
	// guncellemede Paket'i bos birakir.
	Guncellendi bool `json:"guncellendi,omitempty"`
	// Imza (kur): kurulan paketin (parcali pakette butun parcalarin ortak)
	// imza sertifikasinin SHA-256'si (APK Signature Scheme v2/v3 blogundan).
	// Okunamadiysa bos ve ImzaOkunamadi nedeni soyler (yalniz v1 imzali, birden
	// cok sertifika...).
	Imza          string `json:"imza,omitempty"`
	ImzaOkunamadi string `json:"imza_okunamadi,omitempty"`
	// Parcalar (kur, parcali paket): secilen parcalar (paketteki adlariyla;
	// ilki ana APK; kurulum basarisiz olsa da doldurulur). Atlanan: taninmayan,
	// varsayilan olarak alinmayan parcalar (ozellik modulleri, bilinmeyen config
	// parcalari).
	Parcalar    []string        `json:"parcalar,omitempty"`
	Atlanan     []string        `json:"atlanan,omitempty"`
	ParmakIzi   string          `json:"parmak_izi,omitempty"` // baglan: anahtarin televizyonda gorunen parmak izi
	Wol         bool            `json:"wol,omitempty"`        // uyandir: Wake-on-LAN gonderildi
	Denenen     []TvDeneme      `json:"denenen,omitempty"`
	Not         string          `json:"not,omitempty"`
	Kayit       *TvCihazi       `json:"kayit,omitempty"` // merkez: guncel cihaz kaydi
	Uzerinden   string          `json:"uzerinden,omitempty"`
	UzerindenAd string          `json:"uzerinden_ad,omitempty"`
	Diger       []TvAjanBulgusu `json:"diger,omitempty"` // merkez: bul birden cok ajanda yapildiysa diger ajanlarin bulgusu
	Hatalar     []TvAjanHatasi  `json:"hatalar,omitempty"`
}

// TvAjanBulgusu, birden cok ajanda yapilan kesifte bir ajanin sonucudur.
type TvAjanBulgusu struct {
	Ajan       string      `json:"ajan"`
	AjanAd     string      `json:"ajan_ad"`
	Aglar      []string    `json:"aglar,omitempty"`
	Bulunanlar []TvBulunan `json:"bulunanlar"`
}

// TvAjanHatasi, merkezin denedigi bir ajanin hatasidir.
type TvAjanHatasi struct {
	Ajan   string `json:"ajan"`
	AjanAd string `json:"ajan_ad"`
	Hata   string `json:"hata"`
}

// Cihaz turleri.
const (
	TvTurFireTV    = "firetv"
	TvTurAndroidTV = "androidtv"
)

// TvCihazi, merkezin cihaz kaydidir (veri klasorunde cihazlar.json).
type TvCihazi struct {
	ID         string    `json:"id"` // tv_<12 hex>
	Ad         string    `json:"ad"`
	Tur        string    `json:"tur"`
	Seri       string    `json:"seri"`
	Macler     []string  `json:"macler,omitempty"`
	Model      string    `json:"model,omitempty"`
	Uretici    string    `json:"uretici,omitempty"`
	Surum      string    `json:"surum,omitempty"`
	SonAdres   string    `json:"son_adres"`
	Port       int       `json:"port,omitempty"`
	SonAg      string    `json:"son_ag"`
	SonAjan    string    `json:"son_ajan,omitempty"`
	SonAjanAd  string    `json:"son_ajan_ad,omitempty"`
	SonGorulme time.Time `json:"son_gorulme,omitzero"`
	Eklenme    time.Time `json:"eklenme"`
	// YetkiliAjanlar (2026-12-01, eklemedir): bu televizyona basariyla
	// baglanmis, yani ADB anahtari televizyonda onayli bilinen ajanlar; en
	// son basarili once. Merkez islemi once bunlarla dener. Ajan
	// eslesme_yok / onay_reddedildi alirsa listeden cikar. Yetkili ajan
	// televizyona ulasamazsa merkez televizyona ulasan ajanla izin
	// penceresi actirir (0.7.18, otomatik yetkilendirme); kabul edilince o
	// ajan eklenir. "tv ekle <cihaz> --uzerinden A" elle yoldur (A'yi one
	// alir: varsayilan ajani elle secmenin yolu). Kimlikli islemde uzerinden
	// ile acikca secilen ajan (2026-12-02) one gecmez: listedeyse yeri
	// degismez, yoksa sona eklenir; SonAjan'i da (bos degilse) degistirmez.
	// SonAjan, merkezin kendi sectigi (ya da ekle ile secilen) ve cihaza en
	// son ulasan ajandir. Alani olmayan eski kayitta son ajan yetkili sayilir
	// (merkez bir kez yazar).
	YetkiliAjanlar []TvYetkiliAjan `json:"yetkili_ajanlar,omitempty"`
	// Ulasilabilir (yalniz GET /yerel/tv/cihazlar): cihazin son aginda
	// cevrimici, tv yetenekli bir ajan var.
	Ulasilabilir bool `json:"ulasilabilir"`
}

// TvYetkiliAjan, televizyonda anahtari onayli bilinen bir ajandir.
type TvYetkiliAjan struct {
	Ajan string `json:"ajan"`
	// Ad, ajanin son basari anindaki adidir (yalniz gosterim; merkez
	// listelerken guncel adi yazar).
	Ad        string    `json:"ad,omitempty"`
	SonBasari time.Time `json:"son_basari,omitzero"`
	// Cevrimici (yalniz GET /yerel/tv/cihazlar): ajan su an bagli.
	Cevrimici bool `json:"cevrimici,omitempty"`
}

// Merkezin tv islemleri (yalniz /yerel/tv; ajana "baglan" olarak gider).
const (
	TvEkle = "ekle"
)

// TvIstegi, POST /yerel/tv govdesidir (yanit akislidir).
type TvIstegi struct {
	Islem string `json:"islem"`
	// Cihaz, kayitli cihazin kimligi, adi (harf ve Turkce harf duyarsiz) ya da
	// seri no'sudur; bossa ve tek cihaz kayitliysa o. ekle'de Adres yerine
	// verilirse (2026-12-01) kayitli cihaz son adresinde Uzerinden ajanina
	// eslestirilir: o ajan televizyona yetkilendirilir (televizyonda izin
	// penceresi; her zaman onay karti).
	Cihaz string `json:"cihaz,omitempty"`
	// Uzerinden, islemi yapacak ajanin adi ya da kimligidir (bossa merkez
	// cihazin aginda cevrimici tv yetenekli ajani secer).
	Uzerinden string `json:"uzerinden,omitempty"`
	Arg       TvArg  `json:"arg"`
	// ekle: cihazin adresi ve kayit adi.
	Adres string `json:"adres,omitempty"`
	Ad    string `json:"ad,omitempty"`
	// ekran: goruntunun merkezin diskine yazilacagi mutlak yol (EkranIstegi.Yol kurali).
	Yol       string `json:"yol,omitempty"`
	UstuneYaz bool   `json:"ustune_yaz,omitempty"`
	// kur: APK'nin ya da parcali paketin (.apkm, .xapk, .apks) merkezin
	// diskindeki mutlak yolu.
	YerelYol     string `json:"yerel_yol,omitempty"`
	Kaynak       string `json:"kaynak,omitempty"`
	ZamanAsimiSn int    `json:"zaman_asimi_sn,omitempty"`
}

// TvOzeti, tv gorev argumaninin gunluge yazilabilir, GIZLI METIN ICERMEYEN
// ozetidir (KullanimOzeti'nin tv bolumu). gizli: argumanda yazilacak metin var.
func TvOzeti(arg json.RawMessage) (string, bool) {
	var a TvArg
	if len(arg) > 0 && json.Unmarshal(arg, &a) != nil {
		return "(bozuk argüman)", false
	}
	on := ""
	if a.Hedef != nil {
		ad := a.Hedef.Ad
		if ad == "" {
			ad = a.Hedef.Seri
		}
		if ad != "" {
			on = kisalt(ad, 40) + ": "
		}
	}
	s := a.Islem
	switch a.Islem {
	case TvYaz:
		return fmt.Sprintf("%syaz: %d karakter (metin gizli)", on, utf8.RuneCountInString(a.Metin)), true
	case TvTus:
		s = "tuş: " + kisalt(strings.Join(a.Tuslar, "+"), 120)
		if a.Tekrar > 1 {
			s += fmt.Sprintf(" ×%d", a.Tekrar)
		}
	case TvAc, TvKapat, TvKaldir:
		s += " " + kisalt(a.Paket, 80)
	case TvBaglanti:
		s += " " + baglantiOzeti(a.Baglanti)
		if u := strings.TrimSpace(a.Uygulama); u != "" {
			s += " (uygulama: " + kisalt(u, 60) + ")"
		}
	case TvSes:
		s += " " + a.Ses
		if a.Deger != nil {
			s += fmt.Sprintf(" %d", *a.Deger)
		}
	case TvKur:
		s += fmt.Sprintf(" %s (%d bayt, sha256 %s…)", kisalt(a.ApkAd, 60), a.ApkBoyut, kisalt(a.ApkSha256, 12))
		if a.Imza != "" {
			s += " imza " + kisalt(a.Imza, 16)
		}
		if len(a.Diller) > 0 {
			s += " diller " + kisalt(strings.Join(a.Diller, ","), 80)
		}
	case TvBaglan:
		s += " " + kisalt(a.Adres, 40)
	case TvEkran:
		if a.Bicim != "" {
			s += " " + a.Bicim
		}
		if a.EnBuyuk > 0 {
			s += fmt.Sprintf(", en çok %d px", a.EnBuyuk)
		}
	case TvUygulamalar:
		if a.Hepsi {
			s += " (hepsi)"
		}
	}
	if a.Tara {
		s += " (tara)"
	}
	return on + s, a.Metin != ""
}

// baglantiOzeti, adresi sema + makine + yol olarak kisaltir; sorgu ve parca
// (belirtec tasiyabilir) yazilmaz.
func baglantiOzeti(s string) string {
	u, err := url.Parse(strings.TrimSpace(s))
	if err != nil || u.Host == "" {
		return "(geçersiz adres)"
	}
	ek := ""
	if u.RawQuery != "" || u.Fragment != "" {
		ek = " (sorgu gizli)"
	}
	return kisalt(u.Scheme+"://"+u.Host+u.EscapedPath(), 100) + ek
}

// tvGizliKaldir, tv sonucundan ekran goruntusunun piksellerini cikarir.
func tvGizliKaldir(m map[string]json.RawMessage) bool {
	ham, var_ := m["ekran"]
	if !var_ {
		return false
	}
	var e map[string]json.RawMessage
	if json.Unmarshal(ham, &e) != nil {
		return false
	}
	if _, v := e["veri"]; !v {
		return false
	}
	delete(e, "veri")
	e["veri_kaldirildi"] = json.RawMessage("true")
	yeni, err := json.Marshal(e)
	if err != nil {
		return false
	}
	m["ekran"] = yeni
	return true
}

// KayitliTur, merkezin kullanim kaydina (kullanim.jsonl) gecirdigi ve ozel
// sonuc yolunu (piksel/pano yalniz ilk tuketiciye) uyguladigi turlerdir:
// Asama 9 ekran/girdi gorevleri ve Asama 10 tv.
func KayitliTur(tur string) bool { return Asama9Turu(tur) || tur == TurTv }
