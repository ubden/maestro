package tv

import (
	"archive/zip"
	"bytes"
	"context"
	"crypto/rand"
	"encoding/base64"
	"encoding/hex"
	"errors"
	"fmt"
	"image"
	"image/draw"
	"image/png"
	"io"
	"net"
	"net/http"
	"os"
	"path/filepath"
	"regexp"
	"slices"
	"strconv"
	"strings"
	"time"

	"github.com/ubden/maestro/ajan/adb"
	"github.com/ubden/maestro/ajan/ekran"
	"github.com/ubden/maestro/aktarim"
	"github.com/ubden/maestro/protokol"
)

// hazirlik, baglanmadan ONCE dogrulanmis islem verisidir: dogrulanamayan
// istek cihaza hic gitmez.
type hazirlik struct {
	kodlar []int
	adlar  []string
	// adaylar (ac, kapat, kaldir, baglanti): sirayla denenen paketler (takma
	// adda birden cok olabilir); paket, televizyonda kurulu olan ilk aday
	// (islem sirasinda secilir).
	adaylar  []string
	paket    string
	adres    string
	metin    []string
	karakter int
	ses      string
	deger    int
	bicim    string
	kalite   int
	enBuyuk  int
	apkAd    string
	imza     string   // kur: beklenen sertifika ozeti (bos: denetlenmez)
	diller   []string // kur: parcali pakette alinacak diller

	// paketVerildi (baglanti): paket istekte verildi (kurulu olmali); degilse
	// paket adresin makine adina gore tablodandir (kurulu degilse kullanilmaz).
	paketVerildi bool
}

var ozetDeseni = regexp.MustCompile(`^[0-9a-f]{64}$`)

func onDenetim(a *protokol.TvArg) (*hazirlik, error) {
	h := &hazirlik{}
	switch a.Islem {
	case protokol.TvTus:
		if len(a.Tuslar) == 0 {
			return nil, hataYap(protokol.HataGecersizArg, "tuş verilmedi (tuşlar: %s)", strings.Join(TusAdlari(), ", "))
		}
		if len(a.Tuslar) > protokol.TvEnCokTus {
			return nil, hataYap(protokol.HataSinirAsildi, "en çok %d tuş", protokol.TvEnCokTus)
		}
		tekrar := a.Tekrar
		if tekrar == 0 {
			tekrar = 1
		}
		if tekrar < 1 || tekrar > protokol.TvEnCokTekrar {
			return nil, hataYap(protokol.HataSinirAsildi, "tekrar 1-%d olmalı", protokol.TvEnCokTekrar)
		}
		for _, t := range a.Tuslar {
			ad, kod, ok := TusCoz(t)
			if !ok {
				return nil, hataYap(protokol.HataGecersizArg, "bilinmeyen tuş: %q (tuşlar: %s)", kisa(t, 30), strings.Join(TusAdlari(), ", "))
			}
			h.adlar = append(h.adlar, ad)
			h.kodlar = append(h.kodlar, kod)
		}
		tek := h.kodlar
		for i := 1; i < tekrar; i++ {
			h.kodlar = append(h.kodlar, tek...)
		}
	case protokol.TvAc, protokol.TvKapat, protokol.TvKaldir:
		l, err := PaketCoz(a.Paket)
		if err != nil {
			return nil, err
		}
		if a.Islem == protokol.TvKaldir {
			for _, p := range l {
				if KorunanPaket(p) {
					return nil, hataYap(protokol.HataKorunanPaket, "%s bir sistem paketi; kaldırılmaz", p)
				}
			}
		}
		h.adaylar = l
	case protokol.TvBaglanti:
		u, err := BaglantiDogrula(a.Baglanti)
		if err != nil {
			return nil, err
		}
		h.adres = u
		switch secim := strings.TrimSpace(a.Uygulama); {
		case secim == "":
			if p := BaglantiUygulamasi(u); p != "" {
				h.adaylar = []string{p}
			}
		case adDuzle(secim) == protokol.TvUygulamaYok:
		default:
			l, err := PaketCoz(secim)
			if err != nil {
				return nil, hataYap(err.Kod, "uygulama: %s (kendiliğinden seçimi kapatmak için: %s)", err.Ileti, protokol.TvUygulamaYok)
			}
			h.adaylar, h.paketVerildi = l, true
		}
	case protokol.TvYaz:
		k, n, err := MetinKomutlari(a.Metin)
		if err != nil {
			return nil, err
		}
		h.metin, h.karakter = k, n
	case protokol.TvSes:
		switch a.Ses {
		case protokol.TvSesAc, protokol.TvSesKis:
			h.deger = 1
			if a.Deger != nil {
				h.deger = *a.Deger
			}
			if h.deger < 1 || h.deger > protokol.TvEnCokSesAdimi {
				return nil, hataYap(protokol.HataSinirAsildi, "ses adımı 1-%d olmalı", protokol.TvEnCokSesAdimi)
			}
		case protokol.TvSesAyarla:
			if a.Deger == nil || *a.Deger < 0 || *a.Deger > 100 {
				return nil, hataYap(protokol.HataGecersizArg, "ses ayarla için 0-100 arası yüzde verin")
			}
			h.deger = *a.Deger
		case protokol.TvSesSessiz, protokol.TvSesDurum:
		default:
			return nil, hataYap(protokol.HataGecersizArg, "ses işlemi ac, kis, sessiz, ayarla ya da durum olmalı (%q)", kisa(a.Ses, 20))
		}
		h.ses = a.Ses
	case protokol.TvEkran:
		h.bicim = a.Bicim
		switch h.bicim {
		case "":
			h.bicim = protokol.BicimJPEG
		case protokol.BicimJPEG, protokol.BicimPNG:
		case "jpg":
			h.bicim = protokol.BicimJPEG
		default:
			return nil, hataYap(protokol.HataGecersizArg, "biçim png ya da jpeg olmalı (%q)", kisa(a.Bicim, 10))
		}
		h.kalite = a.Kalite
		if h.kalite < 0 || h.kalite > 100 {
			return nil, hataYap(protokol.HataGecersizArg, "JPEG kalitesi 1-100 olmalı")
		}
		h.enBuyuk = a.EnBuyuk
		if h.enBuyuk == 0 {
			h.enBuyuk = 1920
		}
		if h.enBuyuk < 64 || h.enBuyuk > 8192 {
			return nil, hataYap(protokol.HataGecersizArg, "en büyük kenar 64-8192 piksel olmalı")
		}
	case protokol.TvKur:
		if a.ApkURL == "" || (!strings.HasPrefix(a.ApkURL, "https://") && !strings.HasPrefix(a.ApkURL, "http://")) {
			return nil, hataYap(protokol.HataGecersizArg, "APK adresi yok (APK merkez üzerinden gönderilir: maestro-ajan tv kur)")
		}
		if !ozetDeseni.MatchString(a.ApkSha256) {
			return nil, hataYap(protokol.HataGecersizArg, "APK özeti (SHA-256) geçersiz")
		}
		if a.ApkBoyut <= 0 || a.ApkBoyut > protokol.TvEnCokApk {
			return nil, hataYap(protokol.HataApkGecersiz, "APK boyutu %d bayt (en çok %d MiB)", a.ApkBoyut, protokol.TvEnCokApk>>20)
		}
		ad := aktarim.AdTemizle(filepath.Base(strings.ReplaceAll(a.ApkAd, "\\", "/")))
		if !protokol.TvKurUzantisiGecerli(ad) {
			return nil, hataYap(protokol.HataApkGecersiz, "dosya adı %s ile bitmeli (%q)", strings.Join(protokol.TvKurUzantilari, ", "), kisa(a.ApkAd, 60))
		}
		h.apkAd = ad
		if a.Imza != "" {
			v, ok := protokol.TvImzaDuzle(a.Imza)
			if !ok {
				return nil, hataYap(protokol.HataGecersizArg, "imza sertifikası özeti SHA-256 olmalı (64 hex; iki nokta olabilir)")
			}
			h.imza = v
		}
		d, ok := protokol.TvDilleriDuzle(a.Diller)
		if !ok {
			return nil, hataYap(protokol.HataGecersizArg, "diller 2-3 harfli dil kodları (en çok %d; örnek tr,en,de) ya da %s olmalı", protokol.TvEnCokDil, protokol.TvDillerHepsi)
		}
		h.diller = d
	case protokol.TvDurum, protokol.TvUygulamalar, protokol.TvUyut, protokol.TvUyandir:
	}
	return h, nil
}

func (t *TV) islemYap(ctx context.Context, b *adb.Baglanti, a *protokol.TvArg, h *hazirlik, s *protokol.TvSonuc, bilgi func(string)) error {
	kabuk := func(komut string) (*adb.KabukSonucu, error) {
		r, err := b.Kabuk(ctx, komut, 0)
		if err != nil {
			if ctx.Err() != nil {
				return nil, ctx.Err()
			}
			return nil, hataYap(protokol.HataTvKomut, "televizyondaki komut tamamlanamadı: %v", err)
		}
		return r, nil
	}
	basarili := func(komut string) (*adb.KabukSonucu, error) {
		r, err := kabuk(komut)
		if err != nil {
			return nil, err
		}
		if r.KodVar && r.Kod != 0 {
			return r, hataYap(protokol.HataTvKomut, "televizyondaki komut %d koduyla bitti: %s", r.Kod, kisa(string(r.Hata)+" "+string(r.Cikis), 200))
		}
		return r, nil
	}
	// kurulu, adaylardan televizyonda kurulu olan ilkini h.paket'e koyar.
	kurulu := func() error {
		p, err := ilkKurulu(kabuk, h.adaylar)
		if err != nil {
			return err
		}
		if p == "" {
			return paketYokHatasi(h.adaylar)
		}
		h.paket = p
		return nil
	}
	switch a.Islem {
	case protokol.TvDurum:
		r, err := basarili(KomutDurum)
		if err != nil {
			return err
		}
		m := anahtarDeger(r.Cikis)
		s.Durum = &protokol.TvDurumu{Guc: gucCoz(m["guc"]), OnPlan: onPlanCoz(m["odak"]), Secici: seciciMi(m["odak"])}
		s.Durum.Ses = sesOku(kabuk)
		if r, err := kabuk(KomutOynatma); err == nil {
			s.Durum.Oynatma = oynatmaCoz(r.Cikis, s.Durum.OnPlan)
		}
		if r, err := kabuk(KomutCihazAdi); err == nil && r.Kod == 0 {
			if ad := kisa(strings.TrimSpace(string(r.Cikis)), 64); ad != "" && ad != "null" {
				s.Cihaz.Ad = ad
			}
		}
	case protokol.TvTus, protokol.TvUyut, protokol.TvUyandir:
		kodlar, adlar := h.kodlar, h.adlar
		switch a.Islem {
		case protokol.TvUyut:
			kodlar, adlar = []int{Tuslar["uyut"]}, []string{"uyut"}
		case protokol.TvUyandir:
			kodlar, adlar = []int{Tuslar["uyandir"]}, []string{"uyandir"}
		}
		if _, err := basarili(KomutTus(kodlar)); err != nil {
			return err
		}
		s.Tuslar = adlar
	case protokol.TvAc:
		if err := kurulu(); err != nil {
			return err
		}
		s.Paket = h.paket
		for _, kat := range []string{"LAUNCHER", "LEANBACK_LAUNCHER"} {
			r, err := kabuk(KomutAc(h.paket, kat))
			if err != nil {
				return err
			}
			cikti := string(r.Cikis) + string(r.Hata)
			if strings.Contains(cikti, "No activities found") || strings.Contains(cikti, "monkey aborted") {
				continue
			}
			if r.KodVar && r.Kod != 0 {
				return hataYap(protokol.HataTvKomut, "uygulama açılamadı (%d): %s", r.Kod, kisa(cikti, 200))
			}
			return nil
		}
		if slices.Contains(UygulamaTakmaAdlari["ayarlar"], h.paket) {
			r, err := kabuk(KomutAyarlar)
			if err != nil {
				return err
			}
			if !(r.KodVar && r.Kod != 0) && !baglantiAcilamadi(string(r.Cikis)+string(r.Hata)) {
				return nil
			}
		}
		return hataYap(protokol.HataTvKomut, "%s için açılabilir bir ekran (başlatıcı) bulunamadı", h.paket)
	case protokol.TvKapat:
		if err := kurulu(); err != nil {
			return err
		}
		if _, err := basarili(KomutKapat(h.paket)); err != nil {
			return err
		}
		s.Paket = h.paket
	case protokol.TvUygulamalar:
		r, err := basarili(KomutUygulamalar(a.Hepsi))
		if err != nil {
			return err
		}
		s.Uygulamalar = paketleriCoz(r.Cikis)
	case protokol.TvBaglanti:
		return t.baglanti(ctx, h, s, kabuk)
	case protokol.TvYaz:
		// Yalniz bilgi: Fire TV aramasinin harf izgarasinda klavye "kapali"
		// gorunur ama yazma calisir; engel ya da hata degildir.
		if r, err := kabuk(KomutKlavye); err == nil {
			s.KlavyeAcik = klavyeCoz(r.Cikis)
		}
		// Metin hicbir yere yazilmaz: yalniz karakter sayisi.
		if _, err := basarili(strings.Join(h.metin, " && ")); err != nil {
			return hataYap(protokol.HataTvKomut, "metin yazılamadı (televizyonda bir metin kutusu seçili olmalı)")
		}
		s.Karakter = h.karakter
	case protokol.TvSes:
		return t.ses(ctx, h, s, kabuk, basarili)
	case protokol.TvEkran:
		return t.ekran(ctx, b, a, h, s)
	case protokol.TvKur:
		return t.kur(ctx, b, a, h, s, kabuk, bilgi)
	case protokol.TvKaldir:
		if err := kurulu(); err != nil {
			return err
		}
		r, err := kabuk(KomutKaldir(h.paket))
		if err != nil {
			return err
		}
		s.Paket, s.Cikti = h.paket, pmSatiri(append(r.Cikis, r.Hata...))
		if !strings.HasPrefix(s.Cikti, "Success") {
			return hataYap(protokol.HataKurulumBasarisiz, "%s kaldırılamadı: %s", h.paket, s.Cikti)
		}
	}
	return nil
}

// sesOku, medya sesini okur: once cmd media_session, bos donerse dumpsys audio.
func sesOku(kabuk func(string) (*adb.KabukSonucu, error)) *protokol.TvSesDurumu {
	if r, err := kabuk(KomutSesOku); err == nil {
		if v, ok := sesCoz(r.Cikis); ok {
			return v
		}
	}
	if r, err := kabuk(KomutSesOkuYedek); err == nil {
		if v, ok := sesDokumCoz(r.Cikis); ok {
			return v
		}
	}
	return nil
}

// paketKurulu, paketin televizyonda kurulu oldugunu soyler (pm path).
func paketKurulu(kabuk func(string) (*adb.KabukSonucu, error), p string) (bool, error) {
	r, err := kabuk(KomutPaketYolu(p))
	if err != nil {
		return false, err
	}
	return bytes.Contains(r.Cikis, []byte("package:")), nil
}

// ilkKurulu, adaylari sirayla dener ve televizyonda kurulu olan ilkini
// dondurur (hicbiri kurulu degilse "").
func ilkKurulu(kabuk func(string) (*adb.KabukSonucu, error), adaylar []string) (string, error) {
	for _, p := range adaylar {
		var_, err := paketKurulu(kabuk, p)
		if err != nil {
			return "", err
		}
		if var_ {
			return p, nil
		}
	}
	return "", nil
}

// paketYokHatasi, adaylarin hicbiri kurulu olmadiginda doner (tek adayda
// bugunku ileti).
func paketYokHatasi(adaylar []string) *Hata {
	if len(adaylar) == 1 {
		return hataYap(protokol.HataPaketYok, "%s televizyonda kurulu değil (kurulu uygulamalar: maestro-ajan tv uygulamalar)", adaylar[0])
	}
	return hataYap(protokol.HataPaketYok, "adaylardan hiçbiri televizyonda kurulu değil: %s (kurulu uygulamalar: maestro-ajan tv uygulamalar)", strings.Join(adaylar, ", "))
}

// notEkle, sonucun notuna (varsa onceki notu koruyarak) yeni bir cumle ekler.
func notEkle(s *protokol.TvSonuc, not string) {
	if s.Not == "" {
		s.Not = not
		return
	}
	s.Not += "; " + not
}

// odakOku, on plandaki paketi ve "Bununla ac" penceresi olup olmadigini okur.
func odakOku(kabuk func(string) (*adb.KabukSonucu, error)) (paket string, secici, ok bool) {
	r, err := kabuk(KomutOdak)
	if err != nil {
		return "", false, false
	}
	v := string(r.Cikis)
	return onPlanCoz(v), seciciMi(v), true
}

// baglanti, adresi VIEW niyetiyle acar: paket istekte verildiyse (takma
// adin adaylarindan kurulu olan ilki; hicbiri kurulu degilse paket_yok) ya
// da adresin makine adina gore tablodan secildiyse (yalniz kuruluysa) niyet
// o pakete gider. Tablodaki paket adresi acamazsa niyet
// paketsiz yeniden gonderilir. Sonra on plan izlenir: "Bununla ac" penceresi
// cikarsa secici_acik (niyet gitmistir; televizyon secim bekliyor).
func (t *TV) baglanti(ctx context.Context, h *hazirlik, s *protokol.TvSonuc, kabuk func(string) (*adb.KabukSonucu, error)) error {
	paket := ""
	if len(h.adaylar) > 0 {
		p, err := ilkKurulu(kabuk, h.adaylar)
		if err != nil {
			return err
		}
		switch {
		case p != "":
			paket = p
		case h.paketVerildi:
			return paketYokHatasi(h.adaylar)
		}
	}
	once, _, _ := odakOku(kabuk)
	ac := func(p string) (string, bool, error) {
		r, err := kabuk(KomutBaglanti(h.adres, p))
		if err != nil {
			return "", false, err
		}
		c := string(r.Cikis) + string(r.Hata)
		if baglantiAcilamadi(c) {
			return c, true, nil
		}
		if r.KodVar && r.Kod != 0 {
			return c, false, hataYap(protokol.HataTvKomut, "televizyondaki komut %d koduyla bitti: %s", r.Kod, kisa(c, 200))
		}
		return c, false, nil
	}
	// Bazi uygulamalar aciksa yeni adresi islemez, eski ekranlarinda kalir
	// (Disney+, gercek cihaz): once durdurulur.
	if paket != "" && BaglantiOnceKapat[paket] {
		_, _ = kabuk(KomutKapat(paket))
	}
	c, acilamadi, err := ac(paket)
	if err != nil {
		return err
	}
	if acilamadi && paket != "" && !h.paketVerildi {
		notEkle(s, paket+" bu adresi açamadı; adres uygulama belirtilmeden açıldı")
		paket = ""
		if c, acilamadi, err = ac(""); err != nil {
			return err
		}
	}
	if acilamadi {
		if paket != "" {
			return hataYap(protokol.HataTvKomut, "%s bu adresi açamıyor: %s", paket, kisa(c, 200))
		}
		return hataYap(protokol.HataTvKomut, "adres açılamadı (açacak uygulama yok olabilir): %s", kisa(c, 200))
	}
	s.Paket = paket
	on, secici := t.onPlanBekle(ctx, kabuk, paket, once)
	s.OnPlan = on
	if secici {
		return hataYap(protokol.HataSeciciAcik, "televizyon adresin hangi uygulamayla açılacağını soruyor (ekranda “Bununla aç” penceresi): kumandayla seçin ya da --uygulama <takma ad | paket> ile yeniden gönderin")
	}
	if paket != "" && on != "" && on != paket {
		notEkle(s, fmt.Sprintf("adres %s uygulamasına gönderildi ama ön planda %s görünüyor (tv ekran ile bakın)", paket, on))
	}
	return nil
}

// onPlanBekle, am start'tan sonra on plani izler: "Bununla ac" penceresi,
// hedef paket ya da (hedef yoksa) oncekinden farkli bir paket gorulunce
// hemen, degilse sure sonunda son gorulen paketi dondurur.
func (t *TV) onPlanBekle(ctx context.Context, kabuk func(string) (*adb.KabukSonucu, error), hedef, once string) (string, bool) {
	sure := t.ayar.OnPlanBekleme
	if sure <= 0 {
		sure = 4 * time.Second
	}
	aralik := min(500*time.Millisecond, sure/4)
	son := time.Now().Add(sure)
	gorulen := ""
	for {
		select {
		case <-ctx.Done():
			return gorulen, false
		case <-time.After(aralik):
		}
		if p, secici, ok := odakOku(kabuk); ok {
			if secici {
				return p, true
			}
			if p != "" {
				gorulen = p
				if (hedef != "" && p == hedef) || (hedef == "" && p != once) {
					return p, false
				}
			}
		}
		if !time.Now().Before(son) {
			return gorulen, false
		}
	}
}

func (t *TV) ses(ctx context.Context, h *hazirlik, s *protokol.TvSonuc, kabuk, basarili func(string) (*adb.KabukSonucu, error)) error {
	oku := func() *protokol.TvSesDurumu { return sesOku(kabuk) }
	switch h.ses {
	case protokol.TvSesAc, protokol.TvSesKis:
		kod := Tuslar["ses_ac"]
		if h.ses == protokol.TvSesKis {
			kod = Tuslar["ses_kis"]
		}
		kodlar := make([]int, h.deger)
		for i := range kodlar {
			kodlar[i] = kod
		}
		if _, err := basarili(KomutTus(kodlar)); err != nil {
			return err
		}
	case protokol.TvSesSessiz:
		if _, err := basarili(KomutTus([]int{Tuslar["sessiz"]})); err != nil {
			return err
		}
	case protokol.TvSesAyarla:
		v := oku()
		if v == nil || v.EnCok <= 0 {
			return hataYap(protokol.HataDesteklenmiyor, "bu televizyon sesin sayısal ayarını bildirmiyor ; ses ac/kis kullanın")
		}
		seviye := (h.deger*v.EnCok + 50) / 100
		if _, err := basarili(KomutSesAyarla(seviye)); err != nil {
			return err
		}
	}
	s.Ses = oku()
	if s.Ses == nil && h.ses == protokol.TvSesDurum {
		return hataYap(protokol.HataDesteklenmiyor, "bu televizyon ses düzeyini bildirmiyor")
	}
	return nil
}

// ekran, tek kare ekran goruntusu alir (screencap -p), olcekler, kodlar ve
// Asama 9 kuraliyla teslim eder: kucukse satir ici, degilse merkezin hazir
// imzali adresine. Pikseller diske yazilmaz.
func (t *TV) ekran(ctx context.Context, b *adb.Baglanti, a *protokol.TvArg, h *hazirlik, s *protokol.TvSonuc) error {
	bas := time.Now()
	var ham bytes.Buffer
	if _, err := b.Calistir(ctx, KomutEkran, &ham, 64<<20); err != nil {
		if ctx.Err() != nil {
			return ctx.Err()
		}
		if errors.Is(err, adb.ErrCiktiBuyuk) {
			return hataYap(protokol.HataSinirAsildi, "ekran görüntüsü 64 MiB'tan büyük")
		}
		return hataYap(protokol.HataTvKomut, "ekran görüntüsü alınamadı: %v", err)
	}
	if ham.Len() == 0 {
		// Gercek cihazda (Netflix) screencap -p korumali icerikte
		// hicbir bayt yazmaz; on plandaki paket iletiye eklenir.
		ileti := "ön plandaki uygulama"
		if r, err := b.Kabuk(ctx, KomutOdak, 64<<10); err == nil {
			if p := onPlanCoz(string(r.Cikis)); p != "" {
				s.OnPlan = p
				ileti += " (" + p + ")"
			}
		}
		return hataYap(protokol.HataKorumaliEkran, "televizyon ekran görüntüsü vermedi (0 bayt): %s ekran görüntüsüne izin vermiyor (korumalı içerik)", ileti)
	}
	img, err := png.Decode(bytes.NewReader(ham.Bytes()))
	if err != nil {
		return hataYap(protokol.HataTvKomut, "televizyon PNG döndürmedi (%d bayt): %s", ham.Len(), kisa(string(ham.Bytes()[:min(ham.Len(), 120)]), 120))
	}
	ham.Reset()
	r := img.Bounds()
	kare := ekran.YeniKare(r.Dx(), r.Dy())
	rgba := image.NewRGBA(image.Rect(0, 0, r.Dx(), r.Dy()))
	draw.Draw(rgba, rgba.Bounds(), img, r.Min, draw.Src)
	img = nil
	for i := 0; i < len(rgba.Pix); i += 4 {
		kare.BGRA[i], kare.BGRA[i+1], kare.BGRA[i+2], kare.BGRA[i+3] = rgba.Pix[i+2], rgba.Pix[i+1], rgba.Pix[i], 255
	}
	rgba = nil
	g, y := kare.Genislik, kare.Yukseklik
	olcek := 1.0
	if uzun := max(g, y); uzun > h.enBuyuk {
		olcek = float64(h.enBuyuk) / float64(uzun)
		g, y = max(1, int(float64(g)*olcek+0.5)), max(1, int(float64(y)*olcek+0.5))
	}
	veri, bicim, err := ekran.Kodla(ekran.Olcekle(kare, g, y), h.bicim, h.kalite)
	kare = nil
	if err != nil {
		return hataYap(protokol.HataIcHata, "görüntü kodlanamadı: %v", err)
	}
	tam := protokol.Dikdortgen{Genislik: r.Dx(), Yukseklik: r.Dy()}
	e := &protokol.EkranSonuc{Zaman: bas.UTC(), SureMs: time.Since(bas).Milliseconds(), Alan: "tv", Bolge: tam, Genislik: g, Yukseklik: y,
		Olcek: olcek, Bicim: bicim, Boyut: int64(len(veri)), Sha256: ekran.Ozet(veri), SanalEkran: tam, Monitorler: []protokol.Monitor{}}
	s.Ekran = e
	sinir := a.SatirIciSiniri
	if sinir <= 0 {
		sinir = protokol.VarsayilanSatirIciSiniri
	}
	sinir = min(sinir, protokol.EnCokSatirIciSiniri)
	switch {
	case len(veri) <= sinir:
		e.SatirIci, e.Veri = true, base64.StdEncoding.EncodeToString(veri)
	case a.URL != "":
		ozet, err := aktarim.TekYukle(ctx, t.ayar.HTTP, a.URL, nil, bytes.NewReader(veri), int64(len(veri)), nil)
		if err != nil {
			kod := protokol.HataAktarim
			var hh *aktarim.HTTPHatasi
			if errors.As(err, &hh) && hh.Durum == http.StatusForbidden {
				kod = protokol.HataURLSuresiDoldu
			}
			return hataYap(kod, "görüntü yüklenemedi: %v", err)
		}
		if ozet != e.Sha256 {
			return hataYap(protokol.HataAktarim, "yüklenen görüntünün özeti tutmadı")
		}
		e.Yuklendi = true
	default:
		return hataYap(protokol.HataGoruntuBuyuk, "görüntü %d bayt; satır içi sınır %d ve yükleme adresi yok (--en-buyuk küçültün ya da jpeg)", len(veri), sinir)
	}
	return nil
}

func rastgeleHex(n int) string {
	b := make([]byte, n)
	_, _ = rand.Read(b)
	return hex.EncodeToString(b)
}

// kur, APK'yi ya da parcali paketi merkezin hazir imzali adresinden indirir
// (ozet denetimli) ve turunu ICERIGINE bakarak belirler: kokte
// AndroidManifest.xml varsa tek APK (bugunku yol: sync SEND + pm install),
// yoksa ve kokte .apk parcalari varsa parcali paket (parcaliKur). Imza
// sertifikasi her iki yolda da okunur ve sonuca yazilir; Imza verildiyse
// tutmayan ya da okunamayan paket televizyona hic gitmez. Gecici dosyalar iki
// uctan da silinir. Basarida paketin adi ve guncelleme olup olmadigi
// kurulanPaket'le bulunur (var olan uygulamanin uzerine kurulumda ad ana
// APK'nin manifestinden okunur).
func (t *TV) kur(ctx context.Context, b *adb.Baglanti, a *protokol.TvArg, h *hazirlik, s *protokol.TvSonuc, kabuk func(string) (*adb.KabukSonucu, error), bilgi func(string)) error {
	if t.ayar.VeriDizini == "" {
		return hataYap(protokol.HataIcHata, "veri klasörü yok")
	}
	dizin := filepath.Join(t.ayar.VeriDizini, geciciKlasor)
	if err := os.MkdirAll(dizin, 0o700); err != nil {
		return hataYap(protokol.HataYazilamadi, "geçici klasör oluşturulamadı: %v", err)
	}
	bilgi(fmt.Sprintf("APK indiriliyor: %s (%s)", h.apkAd, aktarim.BoyutYaz(a.ApkBoyut)))
	ilerleme := aktarim.YeniIlerleme("indirme", a.ApkBoyut, func(satir string) { bilgi(strings.TrimSpace(satir)) })
	yerel, n, _, err := aktarim.DosyayaIndir(ctx, t.ayar.HTTP, a.ApkURL, dizin, "maestro-"+rastgeleHex(8)+".apk", true, a.ApkSha256, ilerleme)
	if yerel != "" {
		defer os.Remove(yerel)
	}
	if err != nil {
		if ctx.Err() != nil {
			return ctx.Err()
		}
		if errors.Is(err, aktarim.ErrOzetUyusmuyor) {
			return hataYap(protokol.HataOzetUyusmuyor, "indirilen APK'nin özeti tutmadı; kurulmadı")
		}
		return hataYap(protokol.HataAktarim, "APK indirilemedi: %v", err)
	}
	if n != a.ApkBoyut {
		return hataYap(protokol.HataApkGecersiz, "APK boyutu tutmadı (%d / %d)", n, a.ApkBoyut)
	}
	f, err := os.Open(yerel)
	if err != nil {
		return hataYap(protokol.HataIcHata, "APK açılamadı: %v", err)
	}
	defer f.Close()
	var imza [4]byte
	if _, err := io.ReadFull(f, imza[:]); err != nil || string(imza[:]) != "PK\x03\x04" {
		return hataYap(protokol.HataApkGecersiz, "%s bir APK (zip) değil; kurulmadı", h.apkAd)
	}
	if _, err := f.Seek(0, io.SeekStart); err != nil {
		return hataYap(protokol.HataIcHata, "APK okunamadı: %v", err)
	}
	// Merkez dizini okunamayan zip tek APK sayilir (bugunku yol; pm karar verir).
	oz, ozHata := zipOzetiOku(f, n)
	if ozHata == nil && !oz.manifest {
		if oz.apkler > 0 {
			return t.parcaliKur(ctx, b, f, n, oz, h, s, kabuk, bilgi, dizin)
		}
		ek := ""
		if oz.splits {
			ek = " (bundletool .apks biçimi, parçalar splits/ klasöründe, desteklenmiyor)"
		}
		return hataYap(protokol.HataApkGecersiz, "%s ne APK (kökte AndroidManifest.xml yok) ne de parçalı paket (kökte .apk parçası yok)%s; kurulmadı", h.apkAd, ek)
	}
	if ozet, err := apkImzasi(f, n); err == nil {
		s.Imza = ozet
	} else {
		s.ImzaOkunamadi = imzaHatasiMetni(err)
	}
	if err := imzaDenetle(h.imza, s); err != nil {
		return err
	}
	if s.Imza != "" {
		bilgi("imza sertifikası (SHA-256): " + s.Imza)
	}
	once, onceOk := kuruluPaketler(kabuk)
	uzak := UzakApkYolu(rastgeleHex(8))
	bilgi("APK televizyona gönderiliyor")
	if err := b.Gonder(ctx, uzak, 0o644, io.NewSectionReader(f, 0, n), time.Now()); err != nil {
		if ctx.Err() != nil {
			return ctx.Err()
		}
		return hataYap(protokol.HataTvKomut, "APK televizyona gönderilemedi: %v", err)
	}
	bilgi("kuruluyor (televizyonda doğrulama sorusu çıkarsa yanıtlanmalı)")
	r, err := b.Kabuk(ctx, KomutKur(uzak), 0)
	sctx, iptal := context.WithTimeout(context.WithoutCancel(ctx), 10*time.Second)
	_, _ = b.Kabuk(sctx, KomutSil(uzak), 0)
	iptal()
	if err != nil {
		if ctx.Err() != nil {
			return ctx.Err()
		}
		return hataYap(protokol.HataTvKomut, "kurulum tamamlanamadı: %v", err)
	}
	s.Cikti = pmSatiri(append(r.Cikis, r.Hata...))
	if !strings.HasPrefix(s.Cikti, "Success") {
		// Ileti icin cihazin SDK'si ve islemcisi (yalniz basarisizlikta okunur).
		var c cihazOzellikleri
		if r, err := kabuk(KomutCihazOzellikleri); err == nil {
			c = cihazOzellikleriCoz(r.Cikis)
		}
		return kurulumHatasi(s.Cikti, c)
	}
	manifest := ""
	if ozHata == nil {
		manifest, _ = manifestPaketi(f, n, oz)
	}
	s.Paket, s.Guncellendi = kurulanPaket(kabuk, once, onceOk, manifest)
	return nil
}

// kuruluPaketler, sonradan kurulan paketlerin kumesidir (pm list packages
// -3; okunamazsa false).
func kuruluPaketler(kabuk func(string) (*adb.KabukSonucu, error)) (map[string]bool, bool) {
	r, err := kabuk(KomutUygulamalar(false))
	if err != nil || (r.KodVar && r.Kod != 0) {
		return nil, false
	}
	l := map[string]bool{}
	for _, p := range paketleriCoz(r.Cikis) {
		l[p] = true
	}
	return l, true
}

// kurulanPaket, basarili kurulumdan sonra paketin adini ve var olan
// uygulamanin uzerine kurulup kurulmadigini bulur. manifest (kurulan ana
// APK'nin kendi AndroidManifest.xml'inden; "" okunamadi) varsa: sonradan
// kurulanlar listesinde artik varsa once de varsa guncellendi, yoksa
// kuruldu; listede yoksa (sistem uygulamasinin guncellemesi: yeni kurulan
// uygulama listede gorunurdu) ya da liste okunamadiysa televizyonda oldugu
// pm path ile dogrulanir. manifest yoksa onceki kural: listede yeni gorunen
// tek paket. Emin olunamazsa "" (sonuc satiri adi bilinmiyor der).
func kurulanPaket(kabuk func(string) (*adb.KabukSonucu, error), once map[string]bool, onceOk bool, manifest string) (string, bool) {
	var sonra map[string]bool
	if onceOk {
		if l, ok := kuruluPaketler(kabuk); ok {
			sonra = l
		}
	}
	if manifest != "" {
		if sonra != nil && sonra[manifest] {
			return manifest, once[manifest]
		}
		if var_, err := paketKurulu(kabuk, manifest); err == nil && var_ {
			return manifest, sonra != nil
		}
		return "", false
	}
	yeni := ""
	for p := range sonra {
		if !once[p] {
			if yeni != "" {
				return "", false
			}
			yeni = p
		}
	}
	return yeni, false
}

// parcaliKur, parcali paketi kurar: paketi guvenle acar (parcaliPaketAc),
// cihazin islemcisini, SDK'sini, dilini ve ekran yogunlugunu okur, parcalari
// secer (parcaSec), secilenleri gecici dosyalara acip imzalarini okur (hepsi
// ayni sertifikayi tasimali; Imza verildiyse o), ancak ondan sonra cihaza
// gonderir ve tek oturumda kurar (install-create -> install-write x N ->
// install-commit). Hata olursa oturum birakilir (install-abandon).
func (t *TV) parcaliKur(ctx context.Context, b *adb.Baglanti, f *os.File, boyut int64, oz *zipOzeti, h *hazirlik, s *protokol.TvSonuc, kabuk func(string) (*adb.KabukSonucu, error), bilgi func(string), dizin string) error {
	if oz.girdi > protokol.TvEnCokGirdi {
		return hataYap(protokol.HataApkGecersiz, "parçalı paket: %d girdi içeriyor (en çok %d)", oz.girdi, protokol.TvEnCokGirdi)
	}
	zr, err := zip.NewReader(f, boyut)
	if err != nil && !errors.Is(err, zip.ErrInsecurePath) {
		return hataYap(protokol.HataApkGecersiz, "parçalı paket açılamadı: %v", err)
	}
	parcalar, herr := parcaliPaketAc(zr)
	if herr != nil {
		return herr
	}
	if oz.obb {
		notEkle(s, "paketteki OBB dosyaları (Android/obb/) kurulmadı")
	}
	r, err := kabuk(KomutCihazOzellikleri)
	if err != nil {
		return err
	}
	c := cihazOzellikleriCoz(r.Cikis)
	secim, herr := parcaSec(parcalar, c, h.diller)
	if herr != nil {
		return herr
	}
	for _, x := range secim.notlar {
		notEkle(s, x)
	}
	s.Atlanan = secim.atlanan
	adlar := make([]string, len(secim.secilen))
	for i, p := range secim.secilen {
		adlar[i] = p.ad
	}
	s.Parcalar = adlar
	bilgi(fmt.Sprintf("parçalı paket: %d parçadan %d seçildi: %s (cihaz %s, %d dpi, SDK %d)", len(parcalar), len(adlar), strings.Join(adlar, ", "),
		strings.Join(c.abiler, ","), c.yogunluk, c.sdk))
	if len(secim.atlanan) > 0 {
		bilgi("alınmayan (tanınmayan) parçalar: " + kisa(strings.Join(secim.atlanan, ", "), 300))
	}
	// Parcalar once ajanda acilir ve imzalari okunur: hepsi tutmadan
	// televizyona hicbir sey gitmez.
	yereller := make([]string, len(secim.secilen))
	defer func() {
		for _, y := range yereller {
			if y != "" {
				_ = os.Remove(y)
			}
		}
	}()
	ozetler := make([]string, len(secim.secilen))
	hatalar := make([]error, len(secim.secilen))
	var toplam int64
	for i, p := range secim.secilen {
		if ctx.Err() != nil {
			return ctx.Err()
		}
		if toplam += int64(p.dosya.UncompressedSize64); toplam > protokol.TvEnCokAcilmis {
			return hataYap(protokol.HataApkGecersiz, "parçalı paket: seçilen parçalar açılınca %s'tan büyük", aktarim.BoyutYaz(protokol.TvEnCokAcilmis))
		}
		y, _, err := parcaCikar(p, dizin)
		if err != nil {
			return hataYap(protokol.HataApkGecersiz, "parçalı paket: %s açılamadı: %v", p.ad, err)
		}
		yereller[i] = y
		ozetler[i], hatalar[i] = dosyaImzasi(y)
	}
	if herr := parcaImzalari(adlar, ozetler, hatalar, s); herr != nil {
		return herr
	}
	if herr := imzaDenetle(h.imza, s); herr != nil {
		return herr
	}
	if s.Imza != "" {
		bilgi("imza sertifikası (SHA-256, bütün parçalar): " + s.Imza)
	}
	once, onceOk := kuruluPaketler(kabuk)
	var uzaklar []string
	defer func() {
		sctx, iptal := context.WithTimeout(context.WithoutCancel(ctx), 15*time.Second)
		defer iptal()
		for _, u := range uzaklar {
			_, _ = b.Kabuk(sctx, KomutSil(u), 0)
		}
	}()
	for i, p := range secim.secilen {
		uzak := UzakApkYolu(rastgeleHex(8))
		uzaklar = append(uzaklar, uzak)
		bilgi(fmt.Sprintf("parça %d/%d televizyona gönderiliyor: %s (%s)", i+1, len(adlar), p.ad, aktarim.BoyutYaz(int64(p.dosya.UncompressedSize64))))
		g, err := os.Open(yereller[i])
		if err != nil {
			return hataYap(protokol.HataIcHata, "parça açılamadı: %v", err)
		}
		err = b.Gonder(ctx, uzak, 0o644, g, time.Now())
		g.Close()
		if err != nil {
			if ctx.Err() != nil {
				return ctx.Err()
			}
			return hataYap(protokol.HataTvKomut, "%s televizyona gönderilemedi: %v", p.ad, err)
		}
	}
	bilgi(fmt.Sprintf("kuruluyor: tek oturumda %d parça (televizyonda doğrulama sorusu çıkarsa yanıtlanmalı)", len(adlar)))
	if r, err = kabuk(KomutOturumAc); err != nil {
		return err
	}
	no, ok := oturumNoCoz(r.Cikis)
	if !ok {
		s.Cikti = pmSatiri(append(r.Cikis, r.Hata...))
		return hataYap(protokol.HataKurulumBasarisiz, "kurulum oturumu açılamadı: %s", s.Cikti)
	}
	birak := func() {
		sctx, iptal := context.WithTimeout(context.WithoutCancel(ctx), 10*time.Second)
		defer iptal()
		_, _ = b.Kabuk(sctx, KomutOturumIptal(no), 0)
	}
	komutHatasi := func(err error, ne string) error {
		birak()
		if ctx.Err() != nil {
			return ctx.Err()
		}
		return hataYap(protokol.HataTvKomut, "%s tamamlanamadı: %v", ne, err)
	}
	for i, p := range secim.secilen {
		r, err := b.Kabuk(ctx, KomutOturumYaz(no, p.ad, uzaklar[i]), 0)
		if err != nil {
			return komutHatasi(err, p.ad+" kuruluma eklenmesi")
		}
		if satir := pmSatiri(append(r.Cikis, r.Hata...)); !strings.HasPrefix(satir, "Success") {
			birak()
			s.Cikti = satir
			return hataYap(protokol.HataKurulumBasarisiz, "%s kuruluma eklenemedi: %s", p.ad, pmIletisi(satir, c))
		}
	}
	if r, err = b.Kabuk(ctx, KomutOturumBitir(no), 0); err != nil {
		return komutHatasi(err, "kurulum")
	}
	s.Cikti = pmSatiri(append(r.Cikis, r.Hata...))
	if !strings.HasPrefix(s.Cikti, "Success") {
		// Basarisiz commit oturumu zaten kapatir; birakmak zararsizdir.
		birak()
		return kurulumHatasi(s.Cikti, c)
	}
	// Paket adi ana APK'nin (secimin ilki) manifestinden; parcalar ayni paketi tasir.
	s.Paket, s.Guncellendi = kurulanPaket(kabuk, once, onceOk, dosyaManifestPaketi(yereller[0]))
	return nil
}

// wolIleUyandir, ulasilamayan cihaza Wake-on-LAN yollar ve gelmesini bekler.
func (t *TV) wolIleUyandir(ctx context.Context, h *protokol.TvHedef, ilk error, s *protokol.TvSonuc, bilgi func(string)) (*adb.Baglanti, *protokol.TvCihazBilgisi, error) {
	var th *Hata
	if !errors.As(ilk, &th) || (th.Kod != protokol.HataCihazBulunamadi && th.Kod != protokol.HataCihazUlasilamiyor) {
		return nil, nil, ilk
	}
	var macler []string
	for _, m := range h.Macler {
		if d := macDuzle(m); d != "" {
			macler = append(macler, d)
		}
	}
	if len(macler) == 0 {
		return nil, nil, hataYap(protokol.HataCihazBulunamadi, "%s; MAC adresi bilinmediği için Wake-on-LAN gönderilemedi", th.Ileti)
	}
	gonder := t.ayar.Wol
	if gonder == nil {
		gonder = func(mac string) error { return sihirliPaketGonder(mac, t.yerelAglar()) }
	}
	for _, m := range macler {
		if err := gonder(m); err == nil {
			s.Wol = true
		}
	}
	if !s.Wol {
		return nil, nil, hataYap(protokol.HataGonderilemedi, "%s; Wake-on-LAN paketi de gönderilemedi", th.Ileti)
	}
	bekle := t.ayar.UyanmaBekleme
	if bekle <= 0 {
		bekle = 25 * time.Second
	}
	bilgi(fmt.Sprintf("ulaşılamadı; Wake-on-LAN gönderildi (%s), en çok %d sn bekleniyor", strings.Join(macler, ", "), int(bekle.Seconds())))
	son := time.Now().Add(bekle)
	for time.Now().Before(son) {
		select {
		case <-ctx.Done():
			return nil, nil, ctx.Err()
		case <-time.After(2 * time.Second):
		}
		b, c, d, err := t.hedefeBaglan(ctx, h, func(string) {}, aramaYok)
		s.Denenen = append(s.Denenen, d...)
		if err == nil {
			return b, c, nil
		}
	}
	b, c, d, err := t.hedefeBaglan(ctx, h, bilgi, aramaTam)
	s.Denenen = append(s.Denenen, d...)
	if err != nil {
		return nil, nil, hataYap(protokol.HataUyanmadi, "Wake-on-LAN gönderildi ama televizyon %d sn içinde ağda görünmedi (derin uykuda ağ kapalı olabilir; televizyonun 'ağ üzerinden açma' ayarına bakın)", int(bekle.Seconds()))
	}
	return b, c, nil
}

// sihirliPaketGonder, MAC'e Wake-on-LAN paketini (UDP 9) ajanin yerel
// aglarinin yonlu yayinina ve 255.255.255.255'e yollar.
func sihirliPaketGonder(mac string, aglar []yerelAg) error {
	hw, err := net.ParseMAC(mac)
	if err != nil || len(hw) != 6 {
		return fmt.Errorf("MAC geçersiz")
	}
	paket := bytes.Repeat([]byte{0xff}, 6)
	for i := 0; i < 16; i++ {
		paket = append(paket, hw...)
	}
	type hedef struct{ yerel, uzak string }
	var hedefler []hedef
	for _, a := range aglar {
		if a.ip.IsLoopback() {
			continue
		}
		y := make(net.IP, 4)
		for i := range y {
			y[i] = a.ag.IP[i] | ^a.ag.Mask[i]
		}
		hedefler = append(hedefler, hedef{a.ip.String(), y.String()}, hedef{a.ip.String(), "255.255.255.255"})
	}
	if len(hedefler) == 0 {
		hedefler = []hedef{{"", "255.255.255.255"}}
	}
	gitti := false
	for tekrar := 0; tekrar < 3; tekrar++ {
		for _, h := range hedefler {
			c, err := net.ListenPacket("udp4", net.JoinHostPort(h.yerel, "0"))
			if err != nil {
				continue
			}
			u, err := net.ResolveUDPAddr("udp4", net.JoinHostPort(h.uzak, strconv.Itoa(9)))
			if err == nil {
				_ = c.SetWriteDeadline(time.Now().Add(2 * time.Second))
				if _, err := c.WriteTo(paket, u); err == nil {
					gitti = true
				}
			}
			c.Close()
		}
		time.Sleep(100 * time.Millisecond)
	}
	if !gitti {
		return fmt.Errorf("paket gönderilemedi")
	}
	return nil
}

// baglan, adrese eslesmeyle baglanir (ilk seferde televizyonda onay) ve
// cihazin kimligini dondurur. Yalniz okuma komutlari calisir.
func (t *TV) baglan(ctx context.Context, a *protokol.TvArg, bilgi func(string)) (*protokol.TvSonuc, error) {
	s := &protokol.TvSonuc{Islem: protokol.TvBaglan}
	ip, port, herr := adresCoz(a.Adres, protokol.TvVarsayilanPort)
	if herr != nil {
		return nil, herr
	}
	aglar := t.yerelAglar()
	ag, ok := agBul(ip, aglar)
	if !ok {
		return nil, hataYap(protokol.HataAgDisi, "%s bu ajanın yerel ağlarında değil (ağlar: %s); başka ağdaki cihaza o ağdaki ajan bağlanır", ip, strings.Join(agListesiYoksa(aglar), ", "))
	}
	onay := a.OnayBekleSn
	if onay <= 0 {
		onay = protokol.TvVarsayilanOnay
	}
	onay = min(onay, protokol.TvEnCokOnayBekle)
	anahtar, err := t.anahtarAl()
	if err != nil {
		return nil, hataYap(protokol.HataIcHata, "ADB anahtarı hazırlanamadı: %v", err)
	}
	s.ParmakIzi = anahtar.ParmakIzi()
	adres := net.JoinHostPort(ip.String(), strconv.Itoa(port))
	if ok, kilitli := t.kilitDene(adres); !ok {
		return s, hataYap(protokol.HataMesgul, "bu adreste başka bir tv işlemi sürüyor")
	} else {
		defer kilitli()
	}
	b, err := t.adbBaglan(ctx, adres, true, time.Duration(onay)*time.Second, bilgi)
	if err != nil {
		return s, adbHatasi(err, adres, s.ParmakIzi)
	}
	defer b.Kapat()
	c, err := t.kimlikOku(ctx, b)
	if err != nil {
		return s, adbHatasi(err, adres, s.ParmakIzi)
	}
	c.Adres, c.Port, c.Ag = ip.String(), port, ag.cidr
	c.Macler = t.arpMaciEkle(c.Macler, c.Adres)
	if r, err := b.Kabuk(ctx, KomutCihazAdi, 4096); err == nil && r.Kod == 0 {
		if ad := kisa(strings.TrimSpace(string(r.Cikis)), 64); ad != "" && ad != "null" {
			c.Ad = ad
		}
	}
	s.Cihaz = c
	return s, nil
}

func agListesiYoksa(aglar []yerelAg) []string {
	if l := agListesi(aglar); len(l) > 0 {
		return l
	}
	return []string{"özel yerel ağ yok"}
}

// kilitDene, adres kilidini beklemeden almaya calisir.
func (t *TV) kilitDene(kimlik string) (bool, func()) {
	t.kilitMu.Lock()
	k := t.kilitler["adres:"+kimlik]
	if k == nil {
		k = make(chan struct{}, 1)
		t.kilitler["adres:"+kimlik] = k
	}
	t.kilitMu.Unlock()
	select {
	case k <- struct{}{}:
		return true, func() { <-k }
	default:
		return false, nil
	}
}
