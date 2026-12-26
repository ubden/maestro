package merkez

import (
	"errors"
	"net/http"
	"os"
	"path"
	"path/filepath"
	"strings"

	"github.com/ubden/maestro/aktarim"
	"github.com/ubden/maestro/protokol"
)

// s3Hazir, S3 ayarli degilse 503 s3_yok yazar.
func (m *Merkez) s3Hazir(w http.ResponseWriter) bool {
	if m.ayar.S3 == nil {
		hataYaz(w, http.StatusServiceUnavailable, protokol.HataS3Yok)
		return false
	}
	return true
}

// cevrimiciAjan, ifadeyi etkin ve cevrimici ajana cozer; olmazsa yaniti yazar.
func (m *Merkez) cevrimiciAjan(w http.ResponseWriter, ifade string) *AjanKaydi {
	ajan, ch := m.ajanCoz(ifade)
	if ch != nil {
		jsonYaz(w, ch.durum, ch.govde)
		return nil
	}
	if m.baglantiBul(ajan.ID) == nil {
		hataYaz(w, http.StatusConflict, protokol.HataCevrimdisi)
		return nil
	}
	return ajan
}

// desenGecerli, mutlak yol olmayan deseni path.Match ile sinar.
func desenGecerli(desen string) bool {
	if mutlakYolMu("", strings.TrimSpace(desen)) {
		return true
	}
	_, err := path.Match(strings.ToLower(desen), "")
	return err == nil
}

func aktarimSuresi(sn int) int {
	if sn <= 0 {
		return protokol.VarsayilanAktarimZamanAsimiSn
	}
	return min(sn, enCokZamanAsimi)
}

// dosyaAlIsle, POST /yerel/dosya/al: ajandaki dosyayi S3'e yukletir.
func (m *Merkez) dosyaAlIsle(w http.ResponseWriter, r *http.Request) {
	var istek protokol.DosyaAlIstegi
	if err := govdeOku(w, r, yerelGovdeSiniri, &istek); err != nil || strings.TrimSpace(istek.Yol) == "" || !desenGecerli(istek.Yol) {
		hataYaz(w, http.StatusBadRequest, protokol.HataGecersizIstek)
		return
	}
	if !m.s3Hazir(w) {
		return
	}
	ajan := m.cevrimiciAjan(w, istek.Ajan)
	if ajan == nil {
		return
	}
	a := akisBaslat(w)
	n, h := m.dosyaAl(r.Context(), ajan, istek.Yol, aktarimSuresi(istek.ZamanAsimiSn), a)
	if h != nil {
		a.bitti(-1, h.kod, h.sonuc)
		return
	}
	a.bitti(0, "", n)
}

// dosyaGonderIsle, POST /yerel/dosya/gonder: nesneyi (ya da merkezin diskindeki
// dosyayi once S3'e yukleyip) ajana indirtir.
func (m *Merkez) dosyaGonderIsle(w http.ResponseWriter, r *http.Request) {
	var istek protokol.DosyaGonderIstegi
	err := govdeOku(w, r, yerelGovdeSiniri, &istek)
	ref, yerel := strings.TrimSpace(istek.Ref), strings.TrimSpace(istek.YerelYol)
	if err != nil || (ref == "") == (yerel == "") || (yerel != "" && !filepath.IsAbs(yerel)) {
		hataYaz(w, http.StatusBadRequest, protokol.HataGecersizIstek)
		return
	}
	if !m.s3Hazir(w) {
		return
	}
	var n *protokol.AktarimNesnesi
	if ref != "" {
		anahtar, err := m.ayar.S3.RefCoz(ref)
		if err != nil {
			hataYaz(w, http.StatusBadRequest, protokol.HataGecersizIstek)
			return
		}
		n = m.nesneBilgisi(anahtar)
	}
	ajan := m.cevrimiciAjan(w, istek.Ajan)
	if ajan == nil {
		return
	}
	a := akisBaslat(w)
	zaman := aktarimSuresi(istek.ZamanAsimiSn)
	if n == nil {
		var h *islemHatasi
		if n, h = m.yereldenYukle(r.Context(), yerel, a); h != nil {
			a.bitti(-1, h.kod, nil)
			return
		}
		a.bilgi("[yukleme] merkezden yüklendi: " + n.Ref)
	}
	indirme, h := m.ajanaIndir(r.Context(), ajan, n, istek.Hedef, istek.Ac, istek.UstuneYaz, zaman, a)
	if h != nil {
		a.bitti(-1, h.kod, protokol.DosyaGonderSonucu{Nesne: *n, Indirme: indirme})
		return
	}
	a.bitti(0, "", protokol.DosyaGonderSonucu{Nesne: *n, Indirme: indirme})
}

// dosyaAktarIsle, POST /yerel/dosya/aktar: kaynak ajan yukler, hedef ajan
// indirir, sonra nesne silinir. Indirme basarisizsa nesne kalir (gonder ile
// yeniden denenebilir; 24 saat sonra temizlenir).
func (m *Merkez) dosyaAktarIsle(w http.ResponseWriter, r *http.Request) {
	var istek protokol.DosyaAktarIstegi
	if err := govdeOku(w, r, yerelGovdeSiniri, &istek); err != nil || strings.TrimSpace(istek.Yol) == "" ||
		strings.TrimSpace(istek.Kaynak) == "" || strings.TrimSpace(istek.Hedef) == "" || !desenGecerli(istek.Yol) {
		hataYaz(w, http.StatusBadRequest, protokol.HataGecersizIstek)
		return
	}
	if !m.s3Hazir(w) {
		return
	}
	kaynak := m.cevrimiciAjan(w, istek.Kaynak)
	if kaynak == nil {
		return
	}
	hedef := m.cevrimiciAjan(w, istek.Hedef)
	if hedef == nil {
		return
	}
	a := akisBaslat(w)
	zaman := aktarimSuresi(istek.ZamanAsimiSn)
	n, h := m.dosyaAl(r.Context(), kaynak, istek.Yol, zaman, a)
	if h != nil {
		a.bitti(-1, h.kod, h.sonuc)
		return
	}
	a.bilgi("[aktarim] " + kaynak.Ad + " yükledi: " + n.Ref + " (" + aktarim.BoyutYaz(n.Boyut) + ")")
	indirme, h := m.ajanaIndir(r.Context(), hedef, n, istek.HedefYol, istek.Ac, istek.UstuneYaz, zaman, a)
	if h != nil {
		a.bilgi("[aktarim] indirme başarısız; nesne silinmedi, yeniden denemek için: maestro-ajan dosya gonder --ajan " + hedef.ID + " " + n.Ref)
		a.bitti(-1, h.kod, protokol.DosyaGonderSonucu{Nesne: *n, Indirme: indirme})
		return
	}
	silindi := true
	if err := m.ayar.S3.Sil(r.Context(), n.Anahtar); err != nil {
		silindi = false
		a.bilgi("[aktarim] nesne silinemedi (temizlikte silinecek): " + err.Error())
	} else {
		m.aktarimlar.sil(n.Anahtar)
	}
	a.bitti(0, "", protokol.DosyaGonderSonucu{Nesne: *n, Indirme: indirme, Silindi: silindi})
}

// dosyaIndirPiIsle, POST /yerel/dosya/indir-pi: nesneyi merkezin diskine indirir.
func (m *Merkez) dosyaIndirPiIsle(w http.ResponseWriter, r *http.Request) {
	var istek protokol.DosyaIndirPiIstegi
	if err := govdeOku(w, r, yerelGovdeSiniri, &istek); err != nil || strings.TrimSpace(istek.Ref) == "" || !filepath.IsAbs(istek.Yol) {
		hataYaz(w, http.StatusBadRequest, protokol.HataGecersizIstek)
		return
	}
	if !m.s3Hazir(w) {
		return
	}
	anahtar, err := m.ayar.S3.RefCoz(istek.Ref)
	if err != nil {
		hataYaz(w, http.StatusBadRequest, protokol.HataGecersizIstek)
		return
	}
	n := m.nesneBilgisi(anahtar)
	dizin, ad := filepath.Dir(istek.Yol), filepath.Base(istek.Yol)
	if b, err := os.Stat(istek.Yol); strings.HasSuffix(istek.Yol, string(filepath.Separator)) || strings.HasSuffix(istek.Yol, "/") || (err == nil && b.IsDir()) {
		dizin, ad = filepath.Clean(istek.Yol), n.Ad
	}
	a := akisBaslat(w)
	ilerleme := aktarim.YeniIlerleme("indirme", n.Boyut, func(s string) { a.cikti(protokol.AkisErr, s) })
	yol, boyut, ozet, err := aktarim.DosyayaIndir(r.Context(), m.ayar.AktarimHTTP, m.ayar.S3.Adres(http.MethodGet, anahtar, nil, m.ayar.URLOmru), dizin, ad, istek.UstuneYaz, n.Sha256, ilerleme)
	if err != nil {
		kod := protokol.HataAktarim
		var yh *aktarim.YazmaHatasi
		switch {
		case errors.Is(err, aktarim.ErrOzetUyusmuyor):
			kod = protokol.HataOzetUyusmuyor
		case errors.Is(err, aktarim.ErrNesneYok):
			kod = protokol.HataNesneYok
		case errors.As(err, &yh):
			kod = protokol.HataYazilamadi
		}
		a.bilgi("[indirme] " + err.Error())
		a.bitti(-1, kod, nil)
		return
	}
	m.gunluk.Printf("nesne merkeze indirildi: %s (%d bayt)", anahtar, boyut)
	a.bitti(0, "", protokol.DosyaIndirSonuc{Yol: yol, Ad: filepath.Base(yol), Boyut: boyut, Sha256: ozet})
}

// dosyaTemizleIsle, POST /yerel/dosya/temizle: omru dolan nesneleri siler.
func (m *Merkez) dosyaTemizleIsle(w http.ResponseWriter, r *http.Request) {
	if !m.s3Hazir(w) {
		return
	}
	t, err := m.temizle(r.Context())
	if err != nil {
		m.gunluk.Printf("aktarım temizliği başarısız: %v", err)
		hataYaz(w, http.StatusBadGateway, protokol.HataAktarim)
		return
	}
	jsonYaz(w, http.StatusOK, t)
}
