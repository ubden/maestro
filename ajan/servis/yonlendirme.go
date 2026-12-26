// Paket servis, ajanin Windows servisi kipini uygular: merkez baglantisini
// tutan SYSTEM sureci, her kullanici oturumunda oturum parcasini (tepsi +
// kullanici olarak calisan gorevler) baslatip denetler, oturuma bagli
// gorevleri ona aktarir, durdurma/kaldirma kodunu dogrular.
//
// Bu dosyadaki karar mantigi isletim sisteminden bagimsizdir ve birim
// sinamasiyla sinanir.
package servis

import (
	"encoding/json"
	"sort"
	"strconv"
	"strings"

	"github.com/ubden/maestro/protokol"
)

// oturumluTur, kullanici oturumunda calismasi gereken gorev turudur.
func oturumluTur(tur string) bool {
	switch tur {
	case protokol.TurKabuk, protokol.TurClaude, protokol.TurDosyaYukle,
		protokol.TurDosyaIndir, protokol.TurDosyaBul, protokol.TurKilitle:
		return true
	}
	// Asama 9: ekran, pencere, fare, klavye ve kisayol gorevleri yalniz
	// kullanicinin oturumunda (parcada) calisir; servis (SYSTEM, oturum 0)
	// ekrana ve girdiye erisemez.
	return protokol.Asama9Turu(tur)
}

// sistemdeCalisabilir, arg.sistem:true ile servisin kendisinde (SYSTEM)
// calistirilabilen turdur. claude (kullanici kimligi ister) ve kilitle
// (oturum ister) burada calismaz.
func sistemdeCalisabilir(tur string) bool {
	switch tur {
	case protokol.TurKabuk, protokol.TurDosyaYukle, protokol.TurDosyaIndir, protokol.TurDosyaBul:
		return true
	}
	return false
}

// oturumAdayi, yonlendirmenin gordugu tek oturumdur.
type oturumAdayi struct {
	Kimlik    uint32
	Kullanici string
	Etkin     bool // WTSActive
	Konsol    bool // fiziksel konsol oturumu
	Bagli     bool // oturum parcasi bagli
}

// yer, gorevin calisacagi yerdir.
type yer int

const (
	yerServis yer = iota // servisin kendisi (SYSTEM)
	yerOturum            // oturum parcasi
	yerHata              // calistirilamaz; hata doner
)

// karar, yonlendirmenin sonucudur.
type karar struct {
	yer    yer
	oturum uint32 // yerOturum ise
	hata   string // yerHata ise hata kodu
	ileti  string // yerHata ise Turkce aciklama (err akisina yazilir)
}

// secimCoz, argumandaki ortak oturum secimini okur; bozuk arguman bos secimdir
// (gorevin kendisi argumani ayrica denetler).
func secimCoz(arg json.RawMessage) protokol.OturumSecimi {
	var s protokol.OturumSecimi
	if len(arg) > 0 {
		_ = json.Unmarshal(arg, &s)
	}
	s.Oturum = strings.TrimSpace(s.Oturum)
	return s
}

// kullaniciEsit, oturum secimindeki adi oturumun kullanicisiyla karsilastirir
// (alan adi oneki ve buyuk/kucuk harf gozetmeden).
func kullaniciEsit(istenen, kullanici string) bool {
	if i := strings.LastIndexByte(istenen, '\\'); i >= 0 {
		istenen = istenen[i+1:]
	}
	return strings.EqualFold(istenen, kullanici)
}

// yonlendirmeKarari, oturuma bagli gorevin nerede calisacagini secer:
//
//   - arg.sistem:true ve tur sistemde calisabiliyorsa: servis.
//   - arg.oturum verildiyse: o kullanicinin (ya da o oturum kimliginin) bagli
//     parcasi; yoksa oturum_yok.
//   - bagli parca yoksa: oturum_yok (kabuk icin "sistem:true" onerilir).
//   - tek bagli parca varsa: o.
//   - birden coksa: fiziksel konsoldaki etkin oturum, yoksa etkin (RDP)
//     oturum, yoksa en kucuk oturum kimligi.
func yonlendirmeKarari(tur string, s protokol.OturumSecimi, adaylar []oturumAdayi) karar {
	if s.Sistem && sistemdeCalisabilir(tur) {
		return karar{yer: yerServis}
	}
	var bagli []oturumAdayi
	for _, a := range adaylar {
		if a.Bagli {
			bagli = append(bagli, a)
		}
	}
	sort.Slice(bagli, func(i, j int) bool { return bagli[i].Kimlik < bagli[j].Kimlik })
	if s.Oturum != "" {
		var uyan []oturumAdayi
		for _, a := range bagli {
			if kullaniciEsit(s.Oturum, a.Kullanici) || s.Oturum == strconv.FormatUint(uint64(a.Kimlik), 10) {
				uyan = append(uyan, a)
			}
		}
		if len(uyan) == 0 {
			return karar{yer: yerHata, hata: protokol.HataOturumYok,
				ileti: "istenen oturum (" + s.Oturum + ") için bağlı oturum parçası yok"}
		}
		return karar{yer: yerOturum, oturum: tercihEt(uyan).Kimlik}
	}
	if len(bagli) == 0 {
		ileti := "kullanıcı oturumu yok (kimse oturum açmamış ya da tepsi parçası bağlı değil)"
		if tur == protokol.TurKabuk {
			ileti += "; SYSTEM olarak çalıştırmak için sistem:true (komut: --sistem)"
		}
		return karar{yer: yerHata, hata: protokol.HataOturumYok, ileti: ileti}
	}
	return karar{yer: yerOturum, oturum: tercihEt(bagli).Kimlik}
}

// tercihEt, bos olmayan sirali listeden oturumu secer.
func tercihEt(l []oturumAdayi) oturumAdayi {
	for _, a := range l {
		if a.Konsol && a.Etkin {
			return a
		}
	}
	for _, a := range l {
		if a.Etkin {
			return a
		}
	}
	return l[0]
}

// yetenekEkle, yetenegi (yoksa) ekler; sonra verildiyse o yetenegin hemen
// arkasina, yoksa sona.
func yetenekEkle(l []string, yetenek, sonra string) []string {
	for _, y := range l {
		if y == yetenek {
			return l
		}
	}
	for i, y := range l {
		if sonra != "" && y == sonra {
			return append(l[:i+1], append([]string{yetenek}, l[i+1:]...)...)
		}
	}
	return append(l, yetenek)
}

// tercihliOturum, gorevlerin varsayilan olarak gittigi oturumdur (bilgi.kilitli
// bunun kilidini gosterir); bagli parca yoksa false.
func tercihliOturum(adaylar []oturumAdayi) (uint32, bool) {
	k := yonlendirmeKarari(protokol.TurKabuk, protokol.OturumSecimi{}, adaylar)
	return k.oturum, k.yer == yerOturum
}

// eskiParcaImaji, imajin bu ikilinin guncelleme yedegi (<exe>.eski) ya da
// geri alinan kopyasi (<exe>.bozuk) olup olmadigini soyler: guncellemeden
// kalan eski surumun surecidir; yeni servis onu sonlandirip parcayi kendi
// ikilisiyle yeniden baslatir. esit, yol karsilastirmasidir (Windows'ta
// buyuk/kucuk harf ve kisa ad duyarsiz).
func eskiParcaImaji(imaj, exe string, esit func(a, b string) bool) bool {
	if imaj == "" || exe == "" {
		return false
	}
	return esit(imaj, exe+".eski") || esit(imaj, exe+".bozuk")
}
