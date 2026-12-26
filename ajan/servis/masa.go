package servis

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io/fs"
	"os"
	"path/filepath"
	"time"

	"github.com/ubden/maestro/ajan/istemci"
	"github.com/ubden/maestro/ajan/masavekil"
	"github.com/ubden/maestro/ajan/oturumipc"
	"github.com/ubden/maestro/protokol"
)

// masaBiletAjani, masa biletini merkezden isteyen ajandir (istemci.Istemci).
type masaBiletAjani interface {
	MasaBiletIste(ctx context.Context, oturum uint32, yenile string) (*protokol.MasaBilet, error)
	MerkezAdresi() string
}

// masaBiletiAl, oturum parcasinin masa_bilet_iste satirini merkeze iletir ve
// boru yanitini kurar (Asama 7.3). oturum, servisin borudan dogruladigi
// oturumdur. Yanitta yalniz bilet, sure ve merkezin taban adresi bulunur.
func masaBiletiAl(ctx context.Context, ajan masaBiletAjani, oturum uint32, istek oturumipc.Ileti) oturumipc.Ileti {
	y, err := ajan.MasaBiletIste(ctx, oturum, istek.Yenile)
	switch {
	case errors.Is(err, istemci.ErrMasaKapali):
		return oturumipc.Ileti{Hata: protokol.HataMasaKapali, Neden: "masa kipi bu ajanda kapalı"}
	case errors.Is(err, istemci.ErrMerkezeBagliDegil):
		return oturumipc.Ileti{Hata: protokol.HataCevrimdisi, Neden: "ajan merkeze bağlı değil"}
	case err != nil:
		return oturumipc.Ileti{Hata: protokol.HataCevrimdisi, Neden: err.Error()}
	case y.Hata != "":
		return oturumipc.Ileti{Hata: y.Hata, Neden: masaHataAciklamasi(y.Hata)}
	case y.Bilet == "" || y.SureSn <= 0:
		return oturumipc.Ileti{Hata: protokol.HataIcHata, Neden: "merkezin yanıtı eksik"}
	}
	return oturumipc.Ileti{Bilet: y.Bilet, SureSn: y.SureSn, Merkez: ajan.MerkezAdresi()}
}

// firlatAjani, firlatma isteklerini merkeze soran ajandir (istemci.Istemci).
type firlatAjani interface {
	FirlatHedefleri(ctx context.Context) (*protokol.FirlatHedefler, error)
	Firlat(ctx context.Context, istek protokol.FirlatIste) (*protokol.FirlatSonuc, error)
}

// firlatYaniti, parcanin firlat_iste satirini merkeze iletir (Asama 13.8) ve
// boru yanitini kurar: Sonuc merkezin yanitidir; merkeze ulasilamazsa Hata.
// Isin yetkisi ve denetimi merkezdedir (el izni, hedef, icerik).
func firlatYaniti(ctx context.Context, ajan firlatAjani, istek oturumipc.Ileti) oturumipc.Ileti {
	hata := func(err error) oturumipc.Ileti {
		if errors.Is(err, istemci.ErrMerkezeBagliDegil) {
			return oturumipc.Ileti{Hata: protokol.HataCevrimdisi, Neden: "ajan merkeze bağlı değil"}
		}
		return oturumipc.Ileti{Hata: protokol.HataCevrimdisi, Neden: err.Error()}
	}
	var h oturumipc.FirlatHedeflerArg
	if json.Unmarshal(istek.Arg, &h) == nil && h.Hedefler {
		y, err := ajan.FirlatHedefleri(ctx)
		if err != nil {
			return hata(err)
		}
		ham, _ := json.Marshal(y)
		return oturumipc.Ileti{Sonuc: ham}
	}
	var f protokol.FirlatIste
	if err := json.Unmarshal(istek.Arg, &f); err != nil || f.Hedef == "" {
		return oturumipc.Ileti{Hata: protokol.HataGecersizIstek, Neden: "fırlatma isteği bozuk"}
	}
	f.Istek = ""
	s, err := ajan.Firlat(ctx, f)
	if err != nil {
		return hata(err)
	}
	ham, _ := json.Marshal(s)
	return oturumipc.Ileti{Sonuc: ham}
}

// masaHataAciklamasi, merkezin masa hata kodunun Turkce aciklamasidir.
func masaHataAciklamasi(kod string) string {
	switch kod {
	case protokol.HataMasaYok:
		return "merkezde masa tüneli yapılandırılmamış"
	case protokol.HataMasaIzinYok:
		return "bu cihazdan Maestro'ya konuşma merkezden kapatıldı (konsoldan açılabilir)"
	case protokol.HataBiletGecersiz:
		return "yenilenmek istenen bilet geçersiz"
	case protokol.HataCokFazlaIstek:
		return "çok fazla bilet isteği"
	}
	return "merkez bileti vermedi"
}

// Asama 7.5: kalici masa ayari ve bilgi.masa.

// MasaAyarDosyasi, servisin veri klasorundeki masa ayaridir:
// {"masa": true|false}. Yalniz yukseltilmis kurulum (kur --masa=...) acikca
// verilen bayrakla yazar; servis acilista ve sonra MasaAyarAraligi'nda bir
// okur (yeniden baslatma gerekmez). Dosya yoksa ya da alan eksikse masa
// ACIKTIR (0.4.x kurulumlari: ayar yok, acik). Dosya bozuksa masa KAPALI
// sayilir (mikrofon gizliligi: yonetici kapatmis olabilir) ve gunluge yazilir.
const MasaAyarDosyasi = "masa.json"

// MasaAyarAraligi, servisin masa ayarini yeniden okuma araligidir.
const MasaAyarAraligi = 15 * time.Second

type masaAyarDosyasi struct {
	Masa *bool `json:"masa,omitempty"`
	// DokunusKaniti (kapali | izle | zorunlu), yoneticinin dosyaya elle
	// yazdigi kiptir: masadan elle verilen onayda gercek basma aranir mi
	// (masavekil.Dokunus*). Dosyayi yalniz SYSTEM ve Administrators yazar.
	DokunusKaniti string `json:"dokunus_kaniti,omitempty"`
}

// masaAyariDosyasi, veri klasorundeki dosyayi okur (yoksa bos deger).
func masaAyariDosyasi(veri string) (masaAyarDosyasi, error) {
	ham, err := os.ReadFile(filepath.Join(veri, MasaAyarDosyasi))
	if errors.Is(err, fs.ErrNotExist) {
		return masaAyarDosyasi{}, nil
	}
	if err != nil {
		return masaAyarDosyasi{}, err
	}
	var a masaAyarDosyasi
	if err := json.Unmarshal(ham, &a); err != nil {
		return masaAyarDosyasi{}, fmt.Errorf("%s bozuk: %w", MasaAyarDosyasi, err)
	}
	return a, nil
}

// MasaAyarOku, veri klasorundeki masa ayarini okur: dosya yoksa (true, nil);
// bozuksa (false, hata).
func MasaAyarOku(veri string) (bool, error) {
	a, err := masaAyariDosyasi(veri)
	if err != nil {
		return false, err
	}
	return a.Masa == nil || *a.Masa, nil
}

// MasaDokunusKaniti, masa ayarindaki dokunus_kaniti kipidir: dosya ya da alan
// yoksa izle; bilinmeyen deger ya da okunamayan dosya zorunlu.
func MasaDokunusKaniti(veri string) string {
	a, err := masaAyariDosyasi(veri)
	switch {
	case err != nil:
		return masavekil.DokunusZorunlu
	case a.DokunusKaniti == "":
		return masavekil.DokunusIzle
	case a.DokunusKaniti == masavekil.DokunusKapali, a.DokunusKaniti == masavekil.DokunusIzle:
		return a.DokunusKaniti
	}
	return masavekil.DokunusZorunlu
}

// MasaAyarYaz, masa ayarini atomik yazar (gecici dosya + yeniden adlandirma);
// dokunus_kaniti korunur (dosya bozuksa kaybolur).
func MasaAyarYaz(veri string, acik bool) error {
	a, _ := masaAyariDosyasi(veri)
	a.Masa = &acik
	ham, _ := json.Marshal(a)
	yol := filepath.Join(veri, MasaAyarDosyasi)
	gecici := yol + ".yeni"
	if err := os.WriteFile(gecici, append(ham, '\n'), 0o600); err != nil {
		return err
	}
	return os.Rename(gecici, yol)
}

// oturumMasasi, bir oturum parcasinin son bildirdigi masa durumudur.
type oturumMasasi struct {
	oturum uint32
	masa   protokol.MasaBilgisi
}

// masaBirlestir, servisin bilgi.masa alanini kurar: Acik servisin ayaridir;
// dinleme, pencere, mikrofon ve kamera herhangi bir oturumda varsa true;
// durum tercih edilen oturumun (yoksa ilk bildirenin) durumudur. Mikrofon
// listesi, kullanilan aygit, yedek ve sessizlik de o oturumun
// parcasindandir (konsoldaki secim ajan basinadir; her oturumun parcasi ayni
// secimi okur).
func masaBirlestir(acik bool, l []oturumMasasi, tercih uint32, tercihVar bool) *protokol.MasaBilgisi {
	b := &protokol.MasaBilgisi{Acik: acik}
	for _, o := range l {
		b.Dinleme = b.Dinleme || o.masa.Dinleme
		b.Pencere = b.Pencere || o.masa.Pencere
		b.Mikrofon = b.Mikrofon || o.masa.Mikrofon
		b.Kamera = b.Kamera || o.masa.Kamera
	}
	if len(l) > 0 {
		sec := l[0].masa
		for _, o := range l {
			if tercihVar && o.oturum == tercih {
				sec = o.masa
			}
		}
		b.Mikrofonlar = append([]protokol.MikrofonBilgisi(nil), sec.Mikrofonlar...)
		b.MikrofonAdi, b.MikrofonYedek, b.MikrofonSessiz = sec.MikrofonAdi, sec.MikrofonYedek, sec.MikrofonSessiz
		b.Durum = sec.Durum
	}
	switch {
	case !acik:
		b.Durum = protokol.MasaDurumKapali
	case len(l) == 0:
		b.Durum = protokol.MasaDurumParcaYok
	}
	return b
}
