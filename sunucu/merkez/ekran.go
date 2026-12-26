package merkez

import (
	"context"
	"crypto/sha256"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"net/http"
	"os"
	"path/filepath"
	"strings"

	"github.com/ubden/maestro/aktarim"
	"github.com/ubden/maestro/protokol"
)

// Asama 9: POST /yerel/ekran — ajandan tek bir ekran goruntusu ister ve
// merkezin diskine (istekteki mutlak yola) koyar. Akisli yanittir (dosya
// uclari gibi): bilgi satirlari, sonda tek "bitti" (sonuc: protokol.EkranSonuc;
// yol, nesne). Kucuk goruntu ajan → merkez WebSocket'inden satir ici gelir,
// buyuk goruntu ajan tarafindan dogrudan S3'e (hazir imzali PUT) yuklenir,
// merkez indirir ve diske yazinca S3 nesnesini hemen siler. Yol verilmezse
// nesne S3'te kalir ve 24 saatte temizlenir (sonuc.nesne). Canli yayin ya da
// dongulu yakalama BILEREK yoktur: her istek tek karedir ve kullanim
// kaydina gecer (piksel yazilmaz).

const ekranZamanAsimi = 120

func uzantiAl(bicim string) string {
	if bicim == protokol.BicimJPEG || bicim == "jpg" {
		return ".jpg"
	}
	return ".png"
}

// ekranAdi, goruntu dosyasinin adidir (ekran-<ajan>-<zaman>.png).
func (m *Merkez) ekranAdi(ajan *AjanKaydi, bicim string) string {
	ad := strings.ToLower(aktarim.AdTemizle(strings.ReplaceAll(ajan.Ad, " ", "-")))
	if ad == "" {
		ad = ajan.ID
	}
	return "ekran-" + ad + "-" + m.simdi().Local().Format("20060102-150405") + uzantiAl(bicim)
}

// hedefCoz, istekteki yolu klasor ve ada ayirir (indir-pi ile ayni kural).
func hedefCoz(yol, varsayilanAd string) (dizin, ad string) {
	if b, err := os.Stat(yol); strings.HasSuffix(yol, string(filepath.Separator)) || strings.HasSuffix(yol, "/") || (err == nil && b.IsDir()) {
		return filepath.Clean(yol), varsayilanAd
	}
	return filepath.Dir(yol), filepath.Base(yol)
}

// dosyaYazAtomik, veriyi klasore (gecici dosya + yeniden adlandirma) yazar;
// ad doluysa ve ustuneYaz yoksa "ad (2).png" secilir.
func dosyaYazAtomik(dizin, ad string, veri []byte, ustuneYaz bool) (string, error) {
	if err := os.MkdirAll(dizin, 0o700); err != nil {
		return "", &aktarim.YazmaHatasi{Err: err}
	}
	if !ustuneYaz {
		ad = aktarim.BosAdBul(dizin, ad, func(y string) bool { _, err := os.Stat(y); return err == nil })
	}
	hedef := filepath.Join(dizin, ad)
	if err := atomikYaz(hedef, veri, 0o600); err != nil {
		return "", &aktarim.YazmaHatasi{Err: err}
	}
	return hedef, nil
}

func (m *Merkez) ekranIsle(w http.ResponseWriter, r *http.Request) {
	var istek protokol.EkranIstegi
	if err := govdeOku(w, r, yerelGovdeSiniri, &istek); err != nil || (istek.Yol != "" && !filepath.IsAbs(istek.Yol)) {
		hataYaz(w, http.StatusBadRequest, protokol.HataGecersizIstek)
		return
	}
	ajan := m.cevrimiciAjan(w, istek.Ajan)
	if ajan == nil {
		return
	}
	if !yetenekVar(ajan.Bilgi.Yetenekler, protokol.YetenekEkran) {
		m.gunluk.Printf("ekran görüntüsü reddedildi: %s (%s) ekran yeteneğini bildirmiyor", ajan.ID, ajan.Ad)
		hataYaz(w, http.StatusConflict, protokol.HataYetenekYok)
		return
	}
	arg := istek.Arg
	arg.URL = ""
	ad := m.ekranAdi(ajan, arg.Bicim)
	anahtar := ""
	if m.ayar.S3 != nil {
		var err error
		if anahtar, err = m.anahtarUret(ad); err != nil {
			m.icHata(w, "nesne anahtarı üretilemedi", err)
			return
		}
		arg.URL = m.ayar.S3.Adres(http.MethodPut, anahtar, nil, m.ayar.URLOmru)
	} else if arg.SatirIciSiniri == 0 {
		// S3 yok: goruntu yalniz WebSocket cercevesine sigarsa gelebilir.
		arg.SatirIciSiniri = protokol.EnCokSatirIciSiniri
	}
	ham, err := json.Marshal(arg)
	if err != nil {
		hataYaz(w, http.StatusBadRequest, protokol.HataGecersizIstek)
		return
	}
	zaman := istek.ZamanAsimiSn
	if zaman <= 0 {
		zaman = ekranZamanAsimi
	}
	a := akisBaslat(w)
	bt, err := m.gorevYurutIstek(r.Context(), ajan, &protokol.GorevIstegi{Tur: protokol.TurEkranGoruntusu, Arg: ham, ZamanAsimiSn: zaman, Kaynak: istek.Kaynak}, a.cikti)
	if err != nil {
		a.bitti(-1, gorevHatasi(err).kod, nil)
		return
	}
	var s protokol.EkranSonuc
	_ = json.Unmarshal(bt.Sonuc, &s)
	if bt.Kod != 0 || bt.Hata != "" {
		s.Veri = ""
		a.bitti(-1, hataKoduVeya(bt.Hata, protokol.HataIcHata), s)
		return
	}
	s, h := m.ekranTeslim(r.Context(), ajan, &istek, s, anahtar, ad, a)
	if h != nil {
		a.bitti(-1, h.kod, s)
		return
	}
	a.bitti(0, "", s)
}

// ekranTeslim, goruntuyu dogrular ve istenen yere koyar.
func (m *Merkez) ekranTeslim(ctx context.Context, ajan *AjanKaydi, istek *protokol.EkranIstegi, s protokol.EkranSonuc, anahtar, ad string, a *akisYanit) (protokol.EkranSonuc, *islemHatasi) {
	if s.Bicim != "" {
		ad = strings.TrimSuffix(ad, filepath.Ext(ad)) + uzantiAl(s.Bicim)
	}
	switch {
	case s.SatirIci:
		veri, err := base64.StdEncoding.DecodeString(s.Veri)
		t := sha256.Sum256(veri)
		if err != nil || int64(len(veri)) != s.Boyut || hex.EncodeToString(t[:]) != s.Sha256 {
			a.bilgi("[ekran] satır içi görüntünün boyutu ya da özeti tutmadı")
			s.Veri = ""
			return s, islemHatasiYap(protokol.HataOzetUyusmuyor)
		}
		if istek.Yol == "" {
			return s, nil // cagiran veriyi sonuctan alir
		}
		s.Veri = ""
		dizin, dosya := hedefCoz(istek.Yol, ad)
		yol, err := dosyaYazAtomik(dizin, dosya, veri, istek.UstuneYaz)
		if err != nil {
			a.bilgi("[ekran] " + err.Error())
			return s, islemHatasiYap(protokol.HataYazilamadi)
		}
		s.Yol = yol
	case s.Yuklendi:
		if anahtar == "" {
			return s, islemHatasiYap(protokol.HataIcHata)
		}
		n := m.nesneKaydet(anahtar, ad, s.Boyut, s.Sha256, ajan.ID)
		s.Nesne = n
		if istek.Yol == "" {
			a.bilgi("[ekran] görüntü S3'te: " + n.Ref + " (24 saat sonra silinir)")
			return s, nil
		}
		dizin, dosya := hedefCoz(istek.Yol, ad)
		yol, _, _, err := aktarim.DosyayaIndir(ctx, m.ayar.AktarimHTTP, m.ayar.S3.Adres(http.MethodGet, anahtar, nil, m.ayar.URLOmru), dizin, dosya, istek.UstuneYaz, s.Sha256, nil)
		if err != nil {
			kod := protokol.HataAktarim
			var yh *aktarim.YazmaHatasi
			switch {
			case errors.Is(err, aktarim.ErrOzetUyusmuyor):
				kod = protokol.HataOzetUyusmuyor
			case errors.As(err, &yh):
				kod = protokol.HataYazilamadi
			}
			a.bilgi("[ekran] indirilemedi: " + err.Error())
			return s, islemHatasiYap(kod)
		}
		s.Yol = yol
		// Goruntu diske kondu: S3'te bekletilmez.
		if err := m.ayar.S3.Sil(ctx, anahtar); err != nil {
			a.bilgi("[ekran] S3 nesnesi silinemedi (temizlikte silinecek): " + err.Error())
		} else {
			m.aktarimlar.sil(anahtar)
			s.Nesne = nil
		}
	default:
		return s, islemHatasiYap(protokol.HataIcHata)
	}
	m.gunluk.Printf("ekran görüntüsü teslim edildi: %s (%s) %dx%d %s %d bayt → %s", ajan.ID, ajan.Ad, s.Genislik, s.Yukseklik, s.Bicim, s.Boyut, ekranHedefi(s))
	return s, nil
}

func ekranHedefi(s protokol.EkranSonuc) string {
	switch {
	case s.Yol != "":
		return "merkezin diskine (" + filepath.Base(s.Yol) + ")"
	case s.Nesne != nil:
		return "S3 (" + s.Nesne.Ref + ")"
	}
	return fmt.Sprintf("satır içi (%d bayt)", s.Boyut)
}
