package koruma

import (
	"errors"
	"fmt"
	"strings"
)

// Kural adlari ve grubu. Ad, bu ajanin ad alanidir: bu adlarla kural
// yalniz bu paket tarafindan yonetilir; baska hicbir kurala dokunulmaz.
const (
	KuralGiden = "Maestro Ajan (giden)"
	KuralGelen = "Maestro Ajan (gelen)"
	KuralGrubu = "Maestro Ajan"
)

// Windows Guvenlik Duvari sabitleri (netfw.h).
const (
	YonGelen = 1 // NET_FW_RULE_DIR_IN
	YonGiden = 2 // NET_FW_RULE_DIR_OUT

	EylemEngelle = 0 // NET_FW_ACTION_BLOCK
	EylemIzin    = 1 // NET_FW_ACTION_ALLOW

	ProtokolUDP   = 17  // NET_FW_IP_PROTOCOL_UDP
	ProtokolHepsi = 256 // NET_FW_IP_PROTOCOL_ANY

	ProfilEtkiAlani = 1          // NET_FW_PROFILE2_DOMAIN
	ProfilOzel      = 2          // NET_FW_PROFILE2_PRIVATE
	ProfilGenel     = 4          // NET_FW_PROFILE2_PUBLIC
	ProfilHepsi     = 0x7FFFFFFF // NET_FW_PROFILE2_ALL
	profilMaske     = ProfilEtkiAlani | ProfilOzel | ProfilGenel
)

// Kural, bir guvenlik duvari kuralinin bu paketin okudugu ve yazdigi
// alanlaridir. Program, ortam degiskenleri acilmis yoldur.
type Kural struct {
	Ad        string
	Aciklama  string
	Grup      string
	Program   string
	Yon       int
	Eylem     int
	Etkin     bool
	Profiller int
	Protokol  int
}

// DuvarOzeti, guvenlik duvarinin genel durumudur (yalniz okunur, hicbir
// zaman degistirilmez).
type DuvarOzeti struct {
	// Kapali: etkin ag profillerinin hepsinde guvenlik duvari kapali.
	Kapali bool
	// IlkeGecersizKilar: grup ilkesi yerel kurallari uygulamiyor
	// (NET_FW_MODIFY_STATE_GP_OVERRIDE).
	IlkeGecersizKilar bool
	// GelenEngelli: ilke butun gelen trafigi engelliyor (NET_FW_MODIFY_STATE_INBOUND_BLOCKED).
	GelenEngelli bool
}

// ErrDuvarYok, Windows Guvenlik Duvari hizmetine ulasilamadiginda (hizmet
// duruyor ya da devre disi) GuvenlikDuvari yontemlerinin sardigi hatadir.
var ErrDuvarYok = errors.New("Windows Güvenlik Duvarı hizmetine ulaşılamadı")

// GuvenlikDuvari, isletim sisteminin kural deposudur (Windows'ta COM
// INetFwPolicy2; sinamada sahte).
type GuvenlikDuvari interface {
	// Kurallar, adi verilen adlardan birine (buyuk/kucuk harf gozetmeden)
	// esit olan butun kurallari, yinelenenler dahil, dondurur.
	Kurallar(adlar ...string) ([]Kural, error)
	// Ekle, yeni kural ekler.
	Ekle(Kural) error
	// Sil, adi verilen kurali (ya da kurallari) siler.
	Sil(ad string) error
	// Ozet, guvenlik duvarinin genel durumunu okur.
	Ozet() (DuvarOzeti, error)
}

// IstenenKurallar, program icin kurulan iki kuraldir: butun profillerde
// giden izin ve yalniz Ozel ve Etki alani profillerinde gelen UDP izni (yerel
// ag kesfinin yanitlari; Genel profilde gelen izin YOK). Ajan geri dongu
// disinda TCP dinlemez, gelen TCP izni bu yuzden yoktur. Ikisi de yalniz bu
// programa aittir.
func IstenenKurallar(program string) []Kural {
	return []Kural{
		{
			Ad:       KuralGiden,
			Aciklama: "Maestro ajanı (MaestroAjan servisi) bu programın merkeze giden bağlantılarına izin verir. Ajan kendisi ekler; kaldırınca silinir.",
			Grup:     KuralGrubu, Program: program, Yon: YonGiden, Eylem: EylemIzin, Etkin: true,
			Profiller: ProfilHepsi, Protokol: ProtokolHepsi,
		},
		{
			Ad:       KuralGelen,
			Aciklama: "Maestro ajanı yalnız Özel ve Etki alanı ağlarında bu programa gelen UDP paketlerine (yerel ağ keşfi) izin verir; Genel ağda izin yoktur. Ajan kendisi ekler; kaldırınca silinir.",
			Grup:     KuralGrubu, Program: program, Yon: YonGelen, Eylem: EylemIzin, Etkin: true,
			Profiller: ProfilEtkiAlani | ProfilOzel, Protokol: ProtokolUDP,
		},
	}
}

// yolDuzle, Windows yolunu karsilastirma icin sadelestirir: ortam
// degiskenleri acilir, "/" "\" olur, yinelenen ve sondaki ayirac atilir,
// kucuk harfe cevrilir (Windows dosya adlari buyuk/kucuk harf duyarsizdir).
func yolDuzle(s string) string {
	s = strings.TrimSpace(ortamGenislet(strings.TrimSpace(s)))
	s = strings.ReplaceAll(s, "/", `\`)
	for strings.Contains(s, `\\`) {
		s = strings.ReplaceAll(s, `\\`, `\`)
	}
	for len(s) > 3 && strings.HasSuffix(s, `\`) {
		s = strings.TrimSuffix(s, `\`)
	}
	return strings.ToLower(s)
}

// YolEsit, iki Windows yolunun ayni yeri gosterip gostermedigini soyler.
func YolEsit(a, b string) bool {
	return a != "" && b != "" && yolDuzle(a) == yolDuzle(b)
}

// uygun, var olan kuralin istenenle (bizi ilgilendiren alanlarda) ayni
// olup olmadigini soyler.
func uygun(var_, iste Kural) bool {
	return YolEsit(var_.Program, iste.Program) && var_.Yon == iste.Yon && var_.Eylem == iste.Eylem && var_.Etkin &&
		var_.Profiller&profilMaske == iste.Profiller&profilMaske && var_.Protokol == iste.Protokol
}

func adliKurallar(l []Kural, ad string) []Kural {
	var s []Kural
	for _, k := range l {
		if strings.EqualFold(k.Ad, ad) {
			s = append(s, k)
		}
	}
	return s
}

// farkAnlat, yanlis kuralin neden yanlis oldugunu kisaca anlatir.
func farkAnlat(var_ []Kural, iste Kural) string {
	if len(var_) > 1 {
		return fmt.Sprintf("%d yinelenen kural", len(var_))
	}
	k := var_[0]
	var f []string
	if !YolEsit(k.Program, iste.Program) {
		p := k.Program
		if p == "" {
			p = "programsız"
		}
		f = append(f, "program "+p)
	}
	if k.Yon != iste.Yon {
		f = append(f, "yön")
	}
	if k.Eylem != iste.Eylem {
		f = append(f, "eylem engelle")
	}
	if !k.Etkin {
		f = append(f, "kapalı")
	}
	if k.Profiller&profilMaske != iste.Profiller&profilMaske {
		f = append(f, "profil")
	}
	if k.Protokol != iste.Protokol {
		f = append(f, "protokol")
	}
	return strings.Join(f, ", ")
}

// silinceyeDek, adli kurallar kalmayana dek siler (Remove'un yinelenen
// adlarda birini mi hepsini mi sildigine bagli kalmamak icin).
func silinceyeDek(d GuvenlikDuvari, ad string, en int) error {
	for i := 0; i < en+2; i++ {
		if err := d.Sil(ad); err != nil {
			return err
		}
		kalan, err := d.Kurallar(ad)
		if err != nil {
			return err
		}
		if len(kalan) == 0 {
			return nil
		}
	}
	return fmt.Errorf("%q adlı kurallar silinemedi", ad)
}

// DuvarSonucu, guvenlik duvari denetiminin sonucudur.
type DuvarSonucu struct {
	Durum   string // protokol.Koruma*
	Ayrinti string
}

// DuvarSagla, program icin iki kuralin var ve dogru oldugunu saglar:
// yoksa ekler, ayni adla yanlis ya da yinelenen kural varsa onlari silip
// dogrusunu ekler, sonra geri okuyarak dogrular. Baska ada sahip hicbir
// kurala, guvenlik duvarinin acik/kapali durumuna ve varsayilan
// ilkelerine dokunmaz. yaz, yapilan her islem icin bir Turkce satir alir.
func DuvarSagla(d GuvenlikDuvari, program string, yaz func(string)) DuvarSonucu {
	if program == "" {
		return DuvarSonucu{Durum: durumHata, Ayrinti: "program yolu bilinmiyor"}
	}
	istenen := IstenenKurallar(program)
	mevcut, err := d.Kurallar(KuralGiden, KuralGelen)
	if err != nil {
		return duvarHatasi("kurallar okunamadı", err)
	}
	eklendi, duzeltildi := false, false
	for _, iste := range istenen {
		var_ := adliKurallar(mevcut, iste.Ad)
		switch {
		case len(var_) == 1 && uygun(var_[0], iste):
			continue
		case len(var_) == 0:
			if err := d.Ekle(iste); err != nil {
				return duvarHatasi(iste.Ad+" eklenemedi", err)
			}
			yaz(fmt.Sprintf("güvenlik duvarı kuralı eklendi: %s (%s)", iste.Ad, program))
			eklendi = true
		default:
			fark := farkAnlat(var_, iste)
			if err := silinceyeDek(d, iste.Ad, len(var_)); err != nil {
				return duvarHatasi(iste.Ad+" düzeltilemedi", err)
			}
			if err := d.Ekle(iste); err != nil {
				return duvarHatasi(iste.Ad+" düzeltilirken eklenemedi", err)
			}
			yaz(fmt.Sprintf("güvenlik duvarı kuralı düzeltildi: %s (%s; önceki: %s)", iste.Ad, program, fark))
			duzeltildi = true
		}
	}
	s := DuvarSonucu{Durum: durumVar}
	if eklendi || duzeltildi {
		// Geri okuyarak dogrula.
		son, err := d.Kurallar(KuralGiden, KuralGelen)
		if err != nil {
			return duvarHatasi("eklenen kurallar doğrulanamadı", err)
		}
		for _, iste := range istenen {
			if var_ := adliKurallar(son, iste.Ad); len(var_) != 1 || !uygun(var_[0], iste) {
				return DuvarSonucu{Durum: durumHata, Ayrinti: iste.Ad + " eklendi ama geri okumada doğru görünmedi"}
			}
		}
		s.Durum = durumEklendi
		if duzeltildi {
			s.Durum = durumDuzeltildi
		}
	}
	var notlar []string
	switch s.Durum {
	case durumVar:
		notlar = append(notlar, "iki kural var")
	case durumEklendi:
		notlar = append(notlar, "kurallar eklendi")
	case durumDuzeltildi:
		notlar = append(notlar, "kurallar düzeltildi")
	}
	if o, err := d.Ozet(); err == nil {
		if o.Kapali {
			notlar = append(notlar, "güvenlik duvarı etkin profilde kapalı (açılmadı)")
		}
		if o.IlkeGecersizKilar {
			notlar = append(notlar, "grup ilkesi yerel kuralları uygulamıyor")
		}
		if o.GelenEngelli {
			notlar = append(notlar, "ilke tüm gelen bağlantıları engelliyor")
		}
	}
	s.Ayrinti = strings.Join(notlar, "; ")
	return s
}

func duvarHatasi(ne string, err error) DuvarSonucu {
	if errors.Is(err, ErrDuvarYok) {
		return DuvarSonucu{Durum: durumYok, Ayrinti: "Windows Güvenlik Duvarı hizmeti çalışmıyor"}
	}
	return DuvarSonucu{Durum: durumHata, Ayrinti: ne + ": " + kisalt(err.Error(), 120)}
}

// DuvarKaldir, kaldirmada iki kurali siler; yalniz adi bizim ve programi
// verilen program olan kurallari. Ayni adla baska programi gosteren kural
// varsa o ada dokunulmaz ve ayrintida bildirilir.
func DuvarKaldir(d GuvenlikDuvari, program string, yaz func(string)) (silinen int, ayrinti string, err error) {
	mevcut, err := d.Kurallar(KuralGiden, KuralGelen)
	if err != nil {
		return 0, "", err
	}
	var notlar []string
	for _, ad := range []string{KuralGiden, KuralGelen} {
		var_ := adliKurallar(mevcut, ad)
		if len(var_) == 0 {
			continue
		}
		bizim := true
		for _, k := range var_ {
			bizim = bizim && YolEsit(k.Program, program)
		}
		if !bizim {
			notlar = append(notlar, fmt.Sprintf("%s başka bir programı gösteriyor; dokunulmadı", ad))
			continue
		}
		if err := silinceyeDek(d, ad, len(var_)); err != nil {
			return silinen, strings.Join(notlar, "; "), err
		}
		silinen += len(var_)
		yaz(fmt.Sprintf("güvenlik duvarı kuralı kaldırıldı: %s (%s)", ad, program))
	}
	return silinen, strings.Join(notlar, "; "), nil
}
