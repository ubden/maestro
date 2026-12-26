package masadenet

import (
	"encoding/json"
	"log"
	"net/http"
	"net/url"
	"os"
	"path/filepath"
	"strings"
	"unicode/utf8"

	"github.com/ubden/maestro/ajan/masa"
	"github.com/ubden/maestro/ajan/masavekil"
	"github.com/ubden/maestro/ajan/ses"
	"github.com/ubden/maestro/protokol"
)

// Gercek uygulamalar (isletim sisteminden bagimsiz kisim; pencere ve
// oturum izleyicisi Windows'a ozgudur: gercek_windows.go).

// VarsayilanKlasor, kullanici basina masa klasorudur:
// %LOCALAPPDATA%\Maestro\masa (WebView2 profili ve ayar.json).
func VarsayilanKlasor() string {
	if d := os.Getenv("LOCALAPPDATA"); d != "" {
		return filepath.Join(d, "Maestro", "masa")
	}
	if d, err := os.UserCacheDir(); err == nil {
		return filepath.Join(d, "Maestro", "masa")
	}
	return filepath.Join(os.TempDir(), "Maestro", "masa")
}

// GercekDinleyici, ajan/ses cift alkis dinleyicisidir: konsolda secilen
// mikrofonu (yoksa Windows varsayilanini) dinler; her cift alkis olculen
// degerleriyle gunluge yazilir (pencere acilisinin nedeni izlenebilsin).
func GercekDinleyici(gunluk *log.Logger) DinleyiciKurucu {
	return func(i DinleyiciIstegi, alkis func()) (Dinleyici, error) {
		d, err := ses.Baslat(ses.DinleyiciAyari{Algilayici: ses.VarsayilanAyarlar(i.Hassasiyet), Gunluk: gunluk,
			Aygit: ses.AygitSecimi{Kimlik: i.Mikrofon.Kimlik, Ad: i.Mikrofon.Ad},
			Algilandi: func(a ses.Algilama) {
				if gunluk != nil {
					gunluk.Printf("masa: %v", a)
				}
				alkis()
			}})
		if err != nil {
			return nil, err
		}
		return d, nil
	}
}

// GercekMikrofonlar, Ayar.Mikrofonlar'dir: etkin kayit aygitlari (salt
// okunur; ajan/ses), protokolun sinirlarina kirpilmis.
func GercekMikrofonlar() ([]protokol.MikrofonBilgisi, error) {
	l, err := ses.Aygitlar()
	if err != nil {
		return nil, err
	}
	return MikrofonListesi(l), nil
}

// MikrofonListesi, aygit listesini bilgi.masa.mikrofonlar bicimine cevirir:
// en cok protokol.MikrofonEnCok aygit; kimligi bos ya da sinirdan uzun olan
// atlanir, ad kisaltilir.
func MikrofonListesi(l []ses.AygitBilgisi) []protokol.MikrofonBilgisi {
	var m []protokol.MikrofonBilgisi
	for _, a := range l {
		if len(m) >= protokol.MikrofonEnCok {
			break
		}
		k := strings.TrimSpace(a.Kimlik)
		if k == "" || len(k) > protokol.MikrofonKimlikEnCok || !utf8.ValidString(k) {
			continue
		}
		ad := strings.ToValidUTF8(strings.TrimSpace(a.Ad), "?")
		if len(ad) > protokol.MikrofonAdEnCok {
			ad = kisalt(ad, protokol.MikrofonAdEnCok-len("…"))
		}
		if ad == "" {
			ad = "(adsız kayıt aygıtı)"
		}
		m = append(m, protokol.MikrofonBilgisi{Ad: ad, Kimlik: k, Varsayilan: a.Varsayilan})
	}
	return m
}

// GercekVekil, masa vekilidir: bilet onbellekten, icerik politikasi
// IcerikPolitikasi, 401'de bilet onbellekten de atilir.
func GercekVekil(o *BiletOnbellegi, gunluk *log.Logger) VekilKurucu {
	return GercekVekilDonusumlu(o, gunluk, nil)
}

// GercekVekilDonusumlu (Asama 7.5 duzeltmesi), GercekVekil'dir; donusum
// (bos olabilir) merkezden gelen sayfa yolda degismisse cagrilir
// (masavekil.Ayar.Donusum; kurulu ajanda Denetleyici.SayfaDegisti).
func GercekVekilDonusumlu(o *BiletOnbellegi, gunluk *log.Logger, donusum func(neden string)) VekilKurucu {
	return func() (Vekil, error) {
		v, err := masavekil.Baslat(masavekil.Ayar{Bilet: o.BiletAl, Gunluk: gunluk, BiletDustu: o.Unut, IcerikPolitikasi: IcerikPolitikasi, Donusum: donusum, Dokunus: masa.SonGercekBasma})
		if err != nil {
			return nil, err
		}
		return v, nil
	}
}

// PencereSecenekleri, gercek pencerenin ayarlaridir.
type PencereSecenekleri struct {
	// VeriKlasoru, WebView2 profil klasoru (bos: VarsayilanKlasor()\webview2).
	VeriKlasoru string
	// Konum (sifir: alt orta serit, 820x460 mantiksal piksel).
	Konum masa.Konum
	// EkBetikler, BolgeBetigi'nden sonra eklenen belge betikleri (gelistirme).
	EkBetikler []string
	// Gelistirici, F12.
	Gelistirici bool
	// Izin, Engel (bos olabilir), pencerenin izin ve engel kayitlari.
	Izin  func(masa.IzinIstegi)
	Engel func(masa.Engel)
	// Ileti (bos olabilir), sayfanin her iletisinin kopyasi (gelistirme).
	Ileti func(masa.Ileti)
	// Kuruldu (bos olabilir), kurulan pencereyle cagrilir (gelistirme: olcum).
	Kuruldu func(*masa.Pencere)
	Gunluk  *log.Logger
}

// VarsayilanKonum, masa penceresinin yeridir: birincil ekranin alt ortasi,
// sayfanin seridi (en cok 760 CSS px) ve uzerindeki kartlar sigacak kadar.
var VarsayilanKonum = masa.AltOrtaOlcekli(820, 460, 6)

// GercekPencere, WebView2 masa penceresidir: gizli, saydam, ustte, odak
// calmaz, tiklama gecirgen (yalniz sayfanin bildirdigi bolgeler
// tiklanir), mikrofon yalniz vekil kokenine sorusuz, gezinti yalniz
// vekil kokenine; WebView2 surecleri is nesnesindedir. Kamera izni hicbir
// kokene verilmez (Asama 8.3 karari: kamera surekli acik beklemez; panelin
// sayfasi kamerayi hic kullanmaz, el kontrolu ayri bir oturumdur).
func GercekPencere(s PencereSecenekleri) PencereKurucu {
	return func(a PencereAyari) (Pencere, error) {
		veri := s.VeriKlasoru
		if veri == "" {
			veri = filepath.Join(VarsayilanKlasor(), "webview2")
		}
		k := s.Konum
		if k == (masa.Konum{}) {
			k = VarsayilanKonum
		}
		p, err := masa.Yeni(masa.Ayar{
			Adres: a.Adres, Konum: k, VeriKlasoru: veri,
			MedyaKokenleri: []string{a.Koken}, IletiKokenleri: []string{a.Koken}, GezintiKokenleri: []string{a.Koken}, KameraYok: true,
			BelgeBetikleri: append([]string{TaniBetigi, BolgeBetigi, SesBetigi}, s.EkBetikler...),
			Gizli:          true, TiklamaGecirgen: true, Dil: "tr-TR", Baslik: "Maestro Masa",
			GelistiriciAraclari: s.Gelistirici, Gunluk: s.Gunluk,
		})
		if err != nil {
			return nil, err
		}
		if s.Izin != nil {
			p.IzinKaydi(s.Izin)
		}
		if s.Engel != nil {
			p.EngelIsleyici(s.Engel)
		}
		onek := adresOneki(a.Adres)
		p.IletiIsleyici(func(i masa.Ileti) {
			if s.Ileti != nil {
				s.Ileti(i)
			}
			if i.T == "masa_tani" {
				if s.Gunluk != nil {
					s.Gunluk.Printf("masa: sayfa: %s", SayfaTanisi(i.Veri, onek))
				}
				return
			}
			if i.T == "masa_bolge" {
				if dpr, b, err := masa.BolgeIletisiCoz(i.Veri); err == nil {
					_ = p.TiklanabilirBolgeler(dpr, b)
				}
				return
			}
			if a.Ileti != nil {
				a.Ileti(i)
			}
		})
		if s.Kuruldu != nil {
			s.Kuruldu(p)
		}
		return p, nil
	}
}

// adresOneki, vekil adresinin gizli onekidir (http://127.0.0.1:p/<onek>/).
func adresOneki(adres string) string {
	u, err := url.Parse(adres)
	if err != nil {
		return ""
	}
	ilk, _, _ := strings.Cut(strings.TrimPrefix(u.Path, "/"), "/")
	if len(ilk) < 16 {
		return ""
	}
	return ilk
}

// SayfaTanisi, TaniBetigi'nin {tur, ileti} verisinin gunluk satiridir:
// tek satir, en cok 320 bayt, vekil oneki "<önek>".
func SayfaTanisi(veri json.RawMessage, onek string) string {
	var v struct {
		Tur   string `json:"tur"`
		Ileti string `json:"ileti"`
	}
	if json.Unmarshal(veri, &v) != nil {
		return "(okunamayan tanı iletisi)"
	}
	m := v.Tur + ": " + v.Ileti
	if onek != "" {
		m = strings.ReplaceAll(m, onek, "<önek>")
	}
	m = strings.Map(func(r rune) rune {
		if r == '\n' || r == '\r' || r == '\t' {
			return ' '
		}
		return r
	}, m)
	if len(m) > 320 {
		m = m[:320] + "..."
	}
	return strings.ToValidUTF8(m, "?")
}

// HTTPIstemcisi, ayar okumanin istemcisidir (nil: masavekil'in varsayilani).
var HTTPIstemcisi *http.Client
