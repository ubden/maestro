package merkez

import (
	"context"
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"log"
	"net/http"
	"os"
	"path"
	"path/filepath"
	"strings"
	"sync"
	"time"

	"github.com/ubden/maestro/aktarim"
	"github.com/ubden/maestro/protokol"
)

const (
	varsayilanURLOmru         = 30 * time.Minute
	varsayilanAktarimOmru     = 24 * time.Hour
	varsayilanTemizlikAraligi = time.Hour

	// enKucukParca ve enBuyukParca, S3'un parca siniridir (son parca haric).
	enKucukParca = 16 << 20
	enBuyukParca = 5 << 30
	// enCokParca, bir yuklemedeki en cok parca sayisidir: parca adresleri tek
	// gorev cercevesine (1 MiB) sigmalidir.
	enCokParca = 1000
	// enCokParcaTuru, tek dosya_yukle gorevinde yollanan en cok parca adresidir.
	enCokParcaTuru = 1000
	// enCokYuklemeTuru, adres yenileme dahil en cok dosya_yukle gorevi.
	enCokYuklemeTuru = 20
	aramaEnCok       = 20
	aramaZamanAsimi  = 120
)

// islemHatasi, merkezin zincirleme islemlerinin (dosya, uyandirma) hatasidir:
// bitti.hata koduna ve istege bagli sonuca donusur.
type islemHatasi struct {
	kod   string
	sonuc any
}

func islemHatasiYap(kod string) *islemHatasi { return &islemHatasi{kod: kod} }

// gorevHatasi, gorevYurut'un dondurdugu hatayi isleme cevirir.
func gorevHatasi(err error) *islemHatasi {
	switch {
	case errors.Is(err, errCevrimdisi):
		return islemHatasiYap(protokol.HataCevrimdisi)
	case errors.Is(err, context.Canceled), errors.Is(err, context.DeadlineExceeded):
		return islemHatasiYap(protokol.HataIptal)
	}
	return islemHatasiYap(protokol.HataIcHata)
}

// --- Aktarim dizini: anahtar -> ad, boyut, ozet ---

type aktarimKaydi struct {
	Ad        string    `json:"ad"`
	Boyut     int64     `json:"boyut"`
	Sha256    string    `json:"sha256"`
	Olusturma time.Time `json:"olusturma"`
	Kaynak    string    `json:"kaynak,omitempty"`
}

// aktarimDizini, yuklenen nesnelerin ozetlerini tutar (aktarimlar.json);
// boylece "dosya gonder <ref>" indirmeyi ozetle dogrulatabilir.
type aktarimDizini struct {
	mu       sync.Mutex
	yol      string
	kayitlar map[string]aktarimKaydi
}

func aktarimDiziniAc(yol string, gunluk *log.Logger) *aktarimDizini {
	d := &aktarimDizini{yol: yol, kayitlar: map[string]aktarimKaydi{}}
	ham, err := os.ReadFile(yol)
	if err == nil {
		if err := json.Unmarshal(ham, &d.kayitlar); err != nil {
			gunluk.Printf("aktarım dizini bozuk, boş başlanıyor (%s): %v", yol, err)
			d.kayitlar = map[string]aktarimKaydi{}
		}
	}
	return d
}

func (d *aktarimDizini) kaydetKilitli() error {
	ham, err := json.MarshalIndent(d.kayitlar, "", "  ")
	if err != nil {
		return err
	}
	return atomikYaz(d.yol, append(ham, '\n'), 0o600)
}

func (d *aktarimDizini) ekle(anahtar string, k aktarimKaydi) error {
	d.mu.Lock()
	defer d.mu.Unlock()
	d.kayitlar[anahtar] = k
	return d.kaydetKilitli()
}

func (d *aktarimDizini) al(anahtar string) (aktarimKaydi, bool) {
	d.mu.Lock()
	defer d.mu.Unlock()
	k, ok := d.kayitlar[anahtar]
	return k, ok
}

func (d *aktarimDizini) sil(anahtar string) {
	d.mu.Lock()
	defer d.mu.Unlock()
	if _, ok := d.kayitlar[anahtar]; ok {
		delete(d.kayitlar, anahtar)
		_ = d.kaydetKilitli()
	}
}

// buda, sinirdan eski kayitlari atar.
func (d *aktarimDizini) buda(sinir time.Time) {
	d.mu.Lock()
	defer d.mu.Unlock()
	degisti := false
	for k, v := range d.kayitlar {
		if v.Olusturma.Before(sinir) {
			delete(d.kayitlar, k)
			degisti = true
		}
	}
	if degisti {
		_ = d.kaydetKilitli()
	}
}

// --- Yardimcilar ---

// mutlakYolMu, yolun ajanin isletim sisteminde mutlak olup olmadigini soyler.
// Isletim sistemi bilinmiyorsa iki bicim de kabul edilir.
func mutlakYolMu(isletim, yol string) bool {
	windowsMutlak := len(yol) >= 3 && ((yol[0] >= 'A' && yol[0] <= 'Z') || (yol[0] >= 'a' && yol[0] <= 'z')) && yol[1] == ':' && (yol[2] == '\\' || yol[2] == '/') ||
		strings.HasPrefix(yol, `\\`)
	unixMutlak := strings.HasPrefix(yol, "/")
	switch isletim {
	case "windows":
		return windowsMutlak
	case "":
		return windowsMutlak || unixMutlak
	}
	return unixMutlak
}

// parcaBoyutuSec, cok parcali yuklemenin parca boyutunu secer: ayar verilmisse
// o; degilse 16 MiB'tan baslar, parca sayisi 1000'i gecmeyene dek ikiye katlar.
func parcaBoyutuSec(boyut, ayar int64) int64 {
	if ayar > 0 {
		return ayar
	}
	ps := int64(enKucukParca)
	for ps < enBuyukParca && (boyut+ps-1)/ps > enCokParca {
		ps *= 2
	}
	return ps
}

// anahtarUret, nesne anahtarini kurar: <onek><yyyy-aa-gg>/<16 hex>/<temiz ad>.
func (m *Merkez) anahtarUret(ad string) (string, error) {
	var r [8]byte
	if _, err := rand.Read(r[:]); err != nil {
		return "", err
	}
	return m.ayar.S3.Onek() + m.simdi().UTC().Format("2006-01-02") + "/" + hex.EncodeToString(r[:]) + "/" + aktarim.AdTemizle(ad), nil
}

// nesneKaydet, yuklenen nesneyi dizine yazar ve tanimini dondurur.
func (m *Merkez) nesneKaydet(anahtar, ad string, boyut int64, ozet, kaynak string) *protokol.AktarimNesnesi {
	simdi := m.simdi().UTC()
	if err := m.aktarimlar.ekle(anahtar, aktarimKaydi{Ad: ad, Boyut: boyut, Sha256: ozet, Olusturma: simdi, Kaynak: kaynak}); err != nil {
		m.gunluk.Printf("aktarım dizini yazılamadı: %v", err)
	}
	return &protokol.AktarimNesnesi{
		Ref: m.ayar.S3.Ref(anahtar), Anahtar: anahtar, Ad: ad, Boyut: boyut, Sha256: ozet,
		Olusturma: simdi, SonGecerlilik: simdi.Add(m.ayar.AktarimOmru), Kaynak: kaynak,
	}
}

// nesneBilgisi, anahtarin tanimini dizinden (yoksa yalniz anahtardan) kurar.
func (m *Merkez) nesneBilgisi(anahtar string) *protokol.AktarimNesnesi {
	n := &protokol.AktarimNesnesi{Ref: m.ayar.S3.Ref(anahtar), Anahtar: anahtar, Ad: aktarim.AdTemizle(path.Base(anahtar))}
	if k, ok := m.aktarimlar.al(anahtar); ok {
		n.Ad, n.Boyut, n.Sha256, n.Olusturma, n.Kaynak = k.Ad, k.Boyut, k.Sha256, k.Olusturma, k.Kaynak
		n.SonGecerlilik = k.Olusturma.Add(m.ayar.AktarimOmru)
	}
	return n
}

// --- Ajandan yukleme ---

// dosyaAra, deseni masaustu, belgeler ve indirilenler altinda arar. Tam bir
// eslesme yoksa aktarim yapilmaz: hic yoksa dosya_yok, birden coksa cok_aday.
func (m *Merkez) dosyaAra(ctx context.Context, ajan *AjanKaydi, desen string, a *akisYanit) (protokol.Dosya, *islemHatasi) {
	var bulunan []protokol.Dosya
	gorulen := map[string]bool{}
	for _, kok := range []string{protokol.KokMasaustu, protokol.KokBelgeler, protokol.KokIndirilenler} {
		bt, err := m.gorevYurut(ctx, ajan, protokol.TurDosyaBul, protokol.DosyaBulArg{Desen: desen, Kok: kok, EnCok: aramaEnCok}, aramaZamanAsimi, nil)
		if err != nil {
			return protokol.Dosya{}, gorevHatasi(err)
		}
		if bt.Hata == protokol.HataGecersizArg {
			a.bilgi(fmt.Sprintf("[arama] %s: klasör yok", kok))
			continue
		}
		if bt.Hata != "" || bt.Kod != 0 {
			a.bilgi(fmt.Sprintf("[arama] %s: arama başarısız (%s)", kok, bt.Hata))
			return protokol.Dosya{}, islemHatasiYap(bt.Hata)
		}
		var s protokol.DosyaBulSonuc
		_ = json.Unmarshal(bt.Sonuc, &s)
		for _, d := range s.Dosyalar {
			k := d.Yol
			if ajan.Bilgi.OS == "windows" {
				k = strings.ToLower(k)
			}
			if !gorulen[k] {
				gorulen[k] = true
				bulunan = append(bulunan, d)
			}
		}
		a.bilgi(fmt.Sprintf("[arama] %s: %d eşleşme", kok, len(s.Dosyalar)))
	}
	switch len(bulunan) {
	case 0:
		a.bilgi(fmt.Sprintf("%q masaüstü, belgeler ve indirilenler altında bulunamadı", desen))
		return protokol.Dosya{}, islemHatasiYap(protokol.HataDosyaYok)
	case 1:
		return bulunan[0], nil
	}
	a.bilgi(fmt.Sprintf("%q birden çok dosyaya uydu (%d); aktarım yapılmadı", desen, len(bulunan)))
	return protokol.Dosya{}, &islemHatasi{kod: protokol.HataCokAday, sonuc: protokol.CokAdaySonucu{Adaylar: bulunan}}
}

// dosyaAl, ajandaki dosyayi S3'e yukletir. ifade mutlak yol degilse once aranir.
func (m *Merkez) dosyaAl(ctx context.Context, ajan *AjanKaydi, ifade string, zaman int, a *akisYanit) (*protokol.AktarimNesnesi, *islemHatasi) {
	yol := strings.TrimSpace(ifade)
	boyut := int64(-1)
	if !mutlakYolMu(ajan.Bilgi.OS, yol) {
		d, h := m.dosyaAra(ctx, ajan, yol, a)
		if h != nil {
			return nil, h
		}
		yol, boyut = d.Yol, d.Boyut
		a.bilgi(fmt.Sprintf("[arama] bulundu: %s (%s)", yol, aktarim.BoyutYaz(boyut)))
	}
	ad := aktarim.AdTemizle(aktarim.YolTabani(yol))
	anahtar, err := m.anahtarUret(ad)
	if err != nil {
		return nil, islemHatasiYap(protokol.HataIcHata)
	}
	sonuc, h := m.ajandanYukle(ctx, ajan, yol, anahtar, boyut, zaman, a)
	if h != nil {
		return nil, h
	}
	m.gunluk.Printf("dosya yüklendi: %s → %s (%d bayt)", ajan.ID, anahtar, sonuc.Boyut)
	return m.nesneKaydet(anahtar, ad, sonuc.Boyut, sonuc.Sha256, ajan.ID), nil
}

// ajandanYukle, once tek PUT dener; ajan dosyanin buyuk oldugunu bildirirse
// (ya da boyut zaten biliniyorsa) cok parcali yukler.
func (m *Merkez) ajandanYukle(ctx context.Context, ajan *AjanKaydi, yol, anahtar string, boyut int64, zaman int, a *akisYanit) (protokol.DosyaYukleSonuc, *islemHatasi) {
	siniri := m.ayar.TekParcaSiniri
	if boyut < 0 || boyut <= siniri {
		arg := protokol.DosyaYukleArg{Yol: yol, URL: m.ayar.S3.Adres(http.MethodPut, anahtar, nil, m.ayar.URLOmru), TekSiniri: siniri}
		bt, err := m.gorevYurut(ctx, ajan, protokol.TurDosyaYukle, arg, zaman, a.cikti)
		if err != nil {
			return protokol.DosyaYukleSonuc{}, gorevHatasi(err)
		}
		var s protokol.DosyaYukleSonuc
		_ = json.Unmarshal(bt.Sonuc, &s)
		if bt.Kod == 0 && bt.Hata == "" {
			return s, nil
		}
		if bt.Hata != protokol.HataParcaliGerekli {
			return s, islemHatasiYap(hataKoduVeya(bt.Hata, protokol.HataAktarim))
		}
		boyut = s.Boyut
	}
	a.bilgi(fmt.Sprintf("[yukleme] dosya %s, tek parça sınırından (%s) büyük; çok parçalı yükleniyor", aktarim.BoyutYaz(boyut), aktarim.BoyutYaz(siniri)))
	return m.ajandanParcaliYukle(ctx, ajan, yol, anahtar, boyut, zaman, a)
}

func hataKoduVeya(kod, yedek string) string {
	if kod == "" {
		return yedek
	}
	return kod
}

// ajandanParcaliYukle, cok parcali yuklemeyi yurutur. Adreslerin suresi
// dolarsa (url_suresi_doldu) kalan parcalar icin yeni adreslerle yeni gorev
// yollanir; ajan yuklenen parcalari atlayip ozeti bastan hesaplar.
func (m *Merkez) ajandanParcaliYukle(ctx context.Context, ajan *AjanKaydi, yol, anahtar string, boyut int64, zaman int, a *akisYanit) (protokol.DosyaYukleSonuc, *islemHatasi) {
	ps := parcaBoyutuSec(boyut, m.ayar.ParcaBoyutu)
	toplam := aktarim.ParcaSayisi(boyut, ps)
	id, err := m.ayar.S3.ParcaliBaslat(ctx, anahtar)
	if err != nil {
		a.bilgi("[yukleme] " + err.Error())
		return protokol.DosyaYukleSonuc{}, islemHatasiYap(protokol.HataAktarim)
	}
	iptal := func() {
		ictx, ii := context.WithTimeout(context.Background(), 30*time.Second)
		defer ii()
		if err := m.ayar.S3.ParcaliIptal(ictx, anahtar, id); err != nil {
			m.gunluk.Printf("yarım yükleme iptal edilemedi (%s): %v", anahtar, err)
		}
	}
	etiketler := map[int]string{}
	var son protokol.DosyaYukleSonuc
	for tur := 1; ; tur++ {
		var eksik []int
		for no := 1; no <= toplam; no++ {
			if _, var_ := etiketler[no]; !var_ {
				eksik = append(eksik, no)
			}
		}
		if len(eksik) == 0 {
			break
		}
		if tur > enCokYuklemeTuru {
			iptal()
			a.bilgi("[yukleme] çok parçalı yükleme bitirilemedi")
			return protokol.DosyaYukleSonuc{}, islemHatasiYap(protokol.HataAktarim)
		}
		parti := eksik[:min(len(eksik), enCokParcaTuru)]
		arg := protokol.DosyaYukleArg{Yol: yol, Boyut: boyut, ParcaBoyutu: ps, ToplamParca: toplam}
		for _, no := range parti {
			arg.Parcalar = append(arg.Parcalar, protokol.ParcaAdresi{No: no, URL: m.ayar.S3.ParcaAdresi(anahtar, id, no, m.ayar.URLOmru)})
		}
		bt, err := m.gorevYurut(ctx, ajan, protokol.TurDosyaYukle, arg, zaman, a.cikti)
		if err != nil {
			iptal()
			return protokol.DosyaYukleSonuc{}, gorevHatasi(err)
		}
		var s protokol.DosyaYukleSonuc
		_ = json.Unmarshal(bt.Sonuc, &s)
		onceki := len(etiketler)
		for _, e := range s.Etiketler {
			if e.No >= 1 && e.No <= toplam && e.ETag != "" {
				etiketler[e.No] = e.ETag
			}
		}
		switch {
		case bt.Kod == 0 && bt.Hata == "":
			son = s
		case bt.Hata == protokol.HataURLSuresiDoldu && len(etiketler) > onceki:
			a.bilgi(fmt.Sprintf("[yukleme] adreslerin süresi doldu; kalan %d parça için yeni adresler", toplam-len(etiketler)))
		default:
			iptal()
			return protokol.DosyaYukleSonuc{}, islemHatasiYap(hataKoduVeya(bt.Hata, protokol.HataAktarim))
		}
	}
	var liste []protokol.ParcaEtiketi
	for no := 1; no <= toplam; no++ {
		liste = append(liste, protokol.ParcaEtiketi{No: no, ETag: etiketler[no]})
	}
	if err := m.ayar.S3.ParcaliTamamla(ctx, anahtar, id, liste); err != nil {
		iptal()
		a.bilgi("[yukleme] " + err.Error())
		return protokol.DosyaYukleSonuc{}, islemHatasiYap(protokol.HataAktarim)
	}
	son.Boyut = boyut
	son.Etiketler = nil
	return son, nil
}

// --- Merkezin kendi diskinden yukleme ve diskine indirme ---

// yereldenYukle, merkezin diskindeki dosyayi S3'e yukler (dosya bellege alinmaz).
func (m *Merkez) yereldenYukle(ctx context.Context, yerel string, a *akisYanit) (*protokol.AktarimNesnesi, *islemHatasi) {
	f, err := os.Open(yerel)
	if err != nil {
		a.bilgi("dosya açılamadı: " + err.Error())
		if errors.Is(err, os.ErrNotExist) {
			return nil, islemHatasiYap(protokol.HataDosyaYok)
		}
		return nil, islemHatasiYap(protokol.HataGecersizArg)
	}
	defer f.Close()
	bilgi, err := f.Stat()
	if err != nil || !bilgi.Mode().IsRegular() {
		a.bilgi("yalnız düz dosya gönderilebilir: " + yerel)
		return nil, islemHatasiYap(protokol.HataGecersizArg)
	}
	boyut := bilgi.Size()
	ad := aktarim.AdTemizle(filepath.Base(yerel))
	anahtar, err := m.anahtarUret(ad)
	if err != nil {
		return nil, islemHatasiYap(protokol.HataIcHata)
	}
	ilerleme := aktarim.YeniIlerleme("yukleme", boyut, func(s string) { a.cikti(protokol.AkisErr, s) })
	hc := m.ayar.AktarimHTTP
	var ozet string
	if boyut <= m.ayar.TekParcaSiniri {
		ozet, err = aktarim.TekYukle(ctx, hc, m.ayar.S3.Adres(http.MethodPut, anahtar, nil, m.ayar.URLOmru), nil, f, boyut, ilerleme)
	} else {
		ps := parcaBoyutuSec(boyut, m.ayar.ParcaBoyutu)
		var id string
		if id, err = m.ayar.S3.ParcaliBaslat(ctx, anahtar); err == nil {
			var etiketler []protokol.ParcaEtiketi
			// Merkez adresleri parca parca, tam gonderimden once imzalar; sure dolmaz.
			ozet, etiketler, err = aktarim.ParcaliYukle(ctx, hc, f, boyut, ps, func(no int) (string, bool) {
				return m.ayar.S3.ParcaAdresi(anahtar, id, no, m.ayar.URLOmru), true
			}, ilerleme)
			if err == nil {
				err = m.ayar.S3.ParcaliTamamla(ctx, anahtar, id, etiketler)
			}
			if err != nil {
				ictx, ii := context.WithTimeout(context.Background(), 30*time.Second)
				_ = m.ayar.S3.ParcaliIptal(ictx, anahtar, id)
				ii()
			}
		}
	}
	if err != nil {
		a.bilgi("[yukleme] " + err.Error())
		if ctx.Err() != nil {
			return nil, islemHatasiYap(protokol.HataIptal)
		}
		return nil, islemHatasiYap(protokol.HataAktarim)
	}
	m.gunluk.Printf("merkezden dosya yüklendi: %s (%d bayt)", anahtar, boyut)
	return m.nesneKaydet(anahtar, ad, boyut, ozet, "merkez"), nil
}

// ajanaIndir, ajana nesneyi indirtir (ozet biliniyorsa dogrulatir).
func (m *Merkez) ajanaIndir(ctx context.Context, ajan *AjanKaydi, n *protokol.AktarimNesnesi, hedef string, ac, ustuneYaz bool, zaman int, a *akisYanit) (protokol.DosyaIndirSonuc, *islemHatasi) {
	arg := protokol.DosyaIndirArg{
		URL: m.ayar.S3.Adres(http.MethodGet, n.Anahtar, nil, m.ayar.URLOmru),
		Yol: hedef, Ad: n.Ad, Sha256: n.Sha256, Boyut: n.Boyut, UstuneYaz: ustuneYaz, Ac: ac,
	}
	bt, err := m.gorevYurut(ctx, ajan, protokol.TurDosyaIndir, arg, zaman, a.cikti)
	if err != nil {
		return protokol.DosyaIndirSonuc{}, gorevHatasi(err)
	}
	var s protokol.DosyaIndirSonuc
	_ = json.Unmarshal(bt.Sonuc, &s)
	if bt.Kod != 0 || bt.Hata != "" {
		return s, islemHatasiYap(hataKoduVeya(bt.Hata, protokol.HataAktarim))
	}
	m.gunluk.Printf("dosya indirildi: %s → %s", n.Anahtar, ajan.ID)
	return s, nil
}

// --- Temizlik ---

// temizle, omru dolan nesneleri siler ve yarim kalan cok parcali yuklemeleri iptal eder.
func (m *Merkez) temizle(ctx context.Context) (protokol.TemizlikSonucu, error) {
	var t protokol.TemizlikSonucu
	sinir := m.simdi().Add(-m.ayar.AktarimOmru)
	onek := m.ayar.S3.Onek()
	nesneler, err := m.ayar.S3.Listele(ctx, onek)
	if err != nil {
		return t, err
	}
	for _, n := range nesneler {
		if !n.Degisim.IsZero() && n.Degisim.Before(sinir) {
			if err := m.ayar.S3.Sil(ctx, n.Anahtar); err != nil {
				return t, err
			}
			m.aktarimlar.sil(n.Anahtar)
			t.Silinen++
			continue
		}
		t.Kalan++
	}
	yarimlar, err := m.ayar.S3.YarimlariListele(ctx, onek)
	if err != nil {
		return t, err
	}
	for _, y := range yarimlar {
		if !y.Baslangic.IsZero() && y.Baslangic.Before(sinir) {
			if err := m.ayar.S3.ParcaliIptal(ctx, y.Anahtar, y.YuklemeID); err != nil {
				return t, err
			}
			t.IptalEdilen++
		}
	}
	m.aktarimlar.buda(sinir)
	if t.Silinen > 0 || t.IptalEdilen > 0 {
		m.gunluk.Printf("aktarım temizliği: %d nesne silindi, %d yarım yükleme iptal edildi, %d nesne kaldı", t.Silinen, t.IptalEdilen, t.Kalan)
	}
	return t, nil
}

// temizlikDongusu, merkez acik kaldikca belirli aralikla temizlik yapar.
func (m *Merkez) temizlikDongusu(aralik time.Duration) {
	t := time.NewTicker(aralik)
	defer t.Stop()
	for {
		select {
		case <-m.kapandi:
			return
		case <-t.C:
			ctx, iptal := context.WithTimeout(context.Background(), 10*time.Minute)
			if _, err := m.temizle(ctx); err != nil {
				m.gunluk.Printf("aktarım temizliği başarısız: %v", err)
			}
			iptal()
		}
	}
}
