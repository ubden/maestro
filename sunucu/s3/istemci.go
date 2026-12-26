package s3

import (
	"bytes"
	"context"
	"encoding/xml"
	"errors"
	"fmt"
	"io"
	"net/http"
	"os"
	"sort"
	"strconv"
	"strings"
	"time"

	"github.com/ubden/maestro/aktarim"
	"github.com/ubden/maestro/protokol"
)

// Varsayilan ayarlar. Adresin ve kovanin varsayilani yoktur: kuruluma ozeldir,
// verilmezse S3 kapalidir (ErrAyarYok).
const (
	// VarsayilanBolge, bolge verilmediginde imzaya girer. S3 uyumlu depolarin
	// cogu bolgeyi denetlemez; denetleyende dogru bolge ayardan verilmelidir.
	VarsayilanBolge = "us-east-1"
	VarsayilanOnek  = "aktarim/"

	// islemSuresi, merkezin kendi yaptigi S3 istekleri icin adres omrudur.
	islemSuresi = 5 * time.Minute
)

// ErrKimlikYok, ortamda AWS_ACCESS_KEY_ID ya da AWS_SECRET_ACCESS_KEY yoksa doner.
var ErrKimlikYok = errors.New("S3 kimlik bilgisi yok (AWS_ACCESS_KEY_ID ve AWS_SECRET_ACCESS_KEY ortam değişkenleri)")

// ErrAyarYok, S3 adresi ya da kovasi verilmediginde doner.
var ErrAyarYok = errors.New("S3 ayarı yok (adres ve kova verilmeli)")

// Ayar, S3 istemcisinin ayarlaridir.
type Ayar struct {
	Adres  string // ornek https://s3.example.com
	Bolge  string // bos: VarsayilanBolge
	Kova   string
	Onek   string // anahtar oneki, ornek "aktarim/"
	Kimlik Kimlik
	// HTTP, merkezin kendi S3 istekleri icin istemcidir (varsayilan: vekilsiz standart istemci).
	HTTP *http.Client
	// Simdi, saat kaynagidir (sinamada degistirilir).
	Simdi func() time.Time
}

// OrtamdanKimlik, kimligi AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY ve (varsa)
// AWS_SESSION_TOKEN ortam degiskenlerinden okur.
func OrtamdanKimlik() (Kimlik, error) {
	k := Kimlik{
		Erisim: strings.TrimSpace(os.Getenv("AWS_ACCESS_KEY_ID")),
		Gizli:  strings.TrimSpace(os.Getenv("AWS_SECRET_ACCESS_KEY")),
		Oturum: strings.TrimSpace(os.Getenv("AWS_SESSION_TOKEN")),
	}
	if k.Erisim == "" || k.Gizli == "" {
		return Kimlik{}, ErrKimlikYok
	}
	return k, nil
}

// Istemci, tek bir kovadaki tek bir onek altinda calisir.
type Istemci struct {
	sema, host string
	bolge      string
	kova       string
	onek       string
	kimlik     Kimlik
	hc         *http.Client
	simdi      func() time.Time
}

// Yeni, ayari dogrulayip istemciyi kurar. Uzak adres https olmalidir
// (protokol.MerkezAdresi). Adres yol tarzindadir: <adres>/<kova>/<anahtar>.
func Yeni(a Ayar) (*Istemci, error) {
	if a.Kimlik.Erisim == "" || a.Kimlik.Gizli == "" {
		return nil, ErrKimlikYok
	}
	if strings.TrimSpace(a.Adres) == "" || strings.TrimSpace(a.Kova) == "" {
		return nil, ErrAyarYok
	}
	u, err := protokol.MerkezAdresi(a.Adres)
	if err != nil {
		return nil, fmt.Errorf("S3 adresi: %w", err)
	}
	if u.Path != "" {
		return nil, fmt.Errorf("S3 adresinde yol olmamalı (%s)", u.Host)
	}
	if a.Bolge == "" {
		a.Bolge = VarsayilanBolge
	}
	onek := strings.TrimLeft(a.Onek, "/")
	if onek != "" && !strings.HasSuffix(onek, "/") {
		onek += "/"
	}
	hc := a.HTTP
	if hc == nil {
		tr := http.DefaultTransport.(*http.Transport).Clone()
		tr.Proxy = nil
		hc = &http.Client{Transport: tr}
	}
	simdi := a.Simdi
	if simdi == nil {
		simdi = time.Now
	}
	return &Istemci{sema: u.Scheme, host: u.Host, bolge: a.Bolge, kova: a.Kova, onek: onek, kimlik: a.Kimlik, hc: hc, simdi: simdi}, nil
}

// Kova, kova adidir.
func (i *Istemci) Kova() string { return i.kova }

// Onek, anahtar onekidir ("aktarim/").
func (i *Istemci) Onek() string { return i.onek }

// Uc, sema ve host'tur (gunluk icin; gizli deger icermez).
func (i *Istemci) Uc() string { return i.sema + "://" + i.host }

// Ref, anahtarin "s3://<kova>/<anahtar>" bicimli basvurusudur.
func (i *Istemci) Ref(anahtar string) string { return "s3://" + i.kova + "/" + anahtar }

// RefCoz, "s3://<kova>/<anahtar>" ya da yalin anahtari anahtara cevirir.
// Anahtar bu istemcinin onekinin altinda olmalidir.
func (i *Istemci) RefCoz(ref string) (string, error) {
	ref = strings.TrimSpace(ref)
	anahtar := ref
	if kalan, ok := strings.CutPrefix(ref, "s3://"); ok {
		kova, a, ok := strings.Cut(kalan, "/")
		if !ok || kova != i.kova {
			return "", fmt.Errorf("başvuru bu kovaya ait değil (beklenen s3://%s/...): %s", i.kova, ref)
		}
		anahtar = a
	}
	if anahtar == "" || !strings.HasPrefix(anahtar, i.onek) || strings.Contains(anahtar, "..") {
		return "", fmt.Errorf("başvuru %s öneki altında değil: %s", i.onek, ref)
	}
	return anahtar, nil
}

// imza, nesne (anahtar bos ise kova) icin imza girdisini kurar.
func (i *Istemci) imza(yontem, anahtar string, sorgu map[string]string, sure time.Duration) *Imza {
	yol := "/" + i.kova
	if anahtar != "" {
		yol += "/" + anahtar
	}
	return &Imza{
		Yontem: yontem, Host: i.host, Yol: yol, Sorgu: sorgu,
		Kimlik: i.kimlik, Bolge: i.bolge, Servis: "s3", YukOzeti: ImzasizYuk,
		Zaman: i.simdi(), Sure: sure,
	}
}

// Adres, nesne icin hazir imzali adres uretir.
func (i *Istemci) Adres(yontem, anahtar string, sorgu map[string]string, sure time.Duration) string {
	return i.imza(yontem, anahtar, sorgu, sure).Adres(i.sema)
}

// ParcaAdresi, cok parcali yuklemenin bir parcasi icin PUT adresidir.
func (i *Istemci) ParcaAdresi(anahtar, yuklemeID string, no int, sure time.Duration) string {
	return i.Adres(http.MethodPut, anahtar, map[string]string{"partNumber": strconv.Itoa(no), "uploadId": yuklemeID}, sure)
}

// Hata, S3'un basarisiz yanitidir.
type Hata struct {
	Durum int
	Kod   string
	Ileti string
	Islem string
}

func (h *Hata) Error() string {
	if h.Kod != "" {
		return fmt.Sprintf("S3 %s: HTTP %d %s: %s", h.Islem, h.Durum, h.Kod, h.Ileti)
	}
	return fmt.Sprintf("S3 %s: HTTP %d", h.Islem, h.Durum)
}

type s3Hatasi struct {
	Code    string `xml:"Code"`
	Message string `xml:"Message"`
}

// istek, merkezin kendi S3 istegini hazir imzali adresle yapar; govdeyi
// (en cok 16 MiB) dondurur.
func (i *Istemci) istek(ctx context.Context, islem, yontem, anahtar string, sorgu map[string]string, govde []byte) ([]byte, error) {
	var okuyucu io.Reader
	if govde != nil {
		okuyucu = bytes.NewReader(govde)
	}
	ist, err := http.NewRequestWithContext(ctx, yontem, i.Adres(yontem, anahtar, sorgu, islemSuresi), okuyucu)
	if err != nil {
		return nil, err
	}
	if govde != nil {
		ist.Header.Set("Content-Type", "application/xml")
	}
	yanit, err := i.hc.Do(ist)
	if err != nil {
		return nil, fmt.Errorf("S3 %s: %w", islem, aktarim.AdressizHata(err))
	}
	defer yanit.Body.Close()
	ham, err := io.ReadAll(io.LimitReader(yanit.Body, 16<<20))
	if err != nil {
		return nil, fmt.Errorf("S3 %s: yanıt okunamadı: %w", islem, err)
	}
	if yanit.StatusCode < 200 || yanit.StatusCode > 299 {
		var sh s3Hatasi
		_ = xml.Unmarshal(ham, &sh)
		return nil, &Hata{Durum: yanit.StatusCode, Kod: sh.Code, Ileti: sh.Message, Islem: islem}
	}
	return ham, nil
}

// ErrNesneYok, Getir'in istedigi nesne yokken (HTTP 404) doner.
var ErrNesneYok = errors.New("S3 nesnesi yok")

// Getir, kucuk bir nesneyi (en cok sinir bayt) okur. Nesne yoksa ErrNesneYok,
// sinirdan buyukse hata doner. Anahtar onekten bagimsizdir (cagiran secer).
func (i *Istemci) Getir(ctx context.Context, anahtar string, sinir int64) ([]byte, error) {
	if anahtar == "" || strings.Contains(anahtar, "..") {
		return nil, fmt.Errorf("S3 anahtarı geçersiz: %q", anahtar)
	}
	ist, err := http.NewRequestWithContext(ctx, http.MethodGet, i.Adres(http.MethodGet, anahtar, nil, islemSuresi), nil)
	if err != nil {
		return nil, err
	}
	yanit, err := i.hc.Do(ist)
	if err != nil {
		return nil, fmt.Errorf("S3 okuma: %w", aktarim.AdressizHata(err))
	}
	defer yanit.Body.Close()
	if yanit.StatusCode == http.StatusNotFound {
		return nil, ErrNesneYok
	}
	if yanit.StatusCode != http.StatusOK {
		ham, _ := io.ReadAll(io.LimitReader(yanit.Body, 64<<10))
		var sh s3Hatasi
		_ = xml.Unmarshal(ham, &sh)
		return nil, &Hata{Durum: yanit.StatusCode, Kod: sh.Code, Ileti: sh.Message, Islem: "okuma"}
	}
	ham, err := io.ReadAll(io.LimitReader(yanit.Body, sinir+1))
	if err != nil {
		return nil, fmt.Errorf("S3 okuma: %w", err)
	}
	if int64(len(ham)) > sinir {
		return nil, fmt.Errorf("S3 nesnesi %d bayttan büyük: %s", sinir, anahtar)
	}
	return ham, nil
}

// Koy, nesneyi govdeyi bellege almadan (akitarak) tek PUT ile yukler. boyut
// govdenin tam bayt sayisidir (S3 Content-Length ister); tur bossa
// application/octet-stream. S3 tek PUT'u 5 GiB ile sinirlar.
func (i *Istemci) Koy(ctx context.Context, anahtar string, govde io.Reader, boyut int64, tur string) error {
	if anahtar == "" || strings.Contains(anahtar, "..") {
		return fmt.Errorf("S3 anahtarı geçersiz: %q", anahtar)
	}
	if boyut < 0 {
		return errors.New("S3 yükleme: boyut bilinmeli")
	}
	if tur == "" {
		tur = "application/octet-stream"
	}
	ist, err := http.NewRequestWithContext(ctx, http.MethodPut, i.Adres(http.MethodPut, anahtar, nil, islemSuresi), io.NopCloser(govde))
	if err != nil {
		return err
	}
	ist.ContentLength = boyut
	if boyut == 0 {
		ist.Body = http.NoBody
	}
	ist.Header.Set("Content-Type", tur)
	yanit, err := i.hc.Do(ist)
	if err != nil {
		return fmt.Errorf("S3 yükleme: %w", aktarim.AdressizHata(err))
	}
	defer yanit.Body.Close()
	ham, _ := io.ReadAll(io.LimitReader(yanit.Body, 64<<10))
	if yanit.StatusCode < 200 || yanit.StatusCode > 299 {
		var sh s3Hatasi
		_ = xml.Unmarshal(ham, &sh)
		return &Hata{Durum: yanit.StatusCode, Kod: sh.Code, Ileti: sh.Message, Islem: "yükleme"}
	}
	return nil
}

// Sil, nesneyi siler (yoksa da basarilidir).
func (i *Istemci) Sil(ctx context.Context, anahtar string) error {
	_, err := i.istek(ctx, "silme", http.MethodDelete, anahtar, nil, nil)
	var h *Hata
	if errors.As(err, &h) && h.Durum == http.StatusNotFound {
		return nil
	}
	return err
}

// ParcaliBaslat, cok parcali yukleme acar ve yukleme kimligini dondurur.
func (i *Istemci) ParcaliBaslat(ctx context.Context, anahtar string) (string, error) {
	ham, err := i.istek(ctx, "çok parçalı başlatma", http.MethodPost, anahtar, map[string]string{"uploads": ""}, nil)
	if err != nil {
		return "", err
	}
	var y struct {
		UploadID string `xml:"UploadId"`
	}
	if err := xml.Unmarshal(ham, &y); err != nil || y.UploadID == "" {
		return "", fmt.Errorf("S3 çok parçalı başlatma: yükleme kimliği okunamadı")
	}
	return y.UploadID, nil
}

type tamamlaParca struct {
	PartNumber int    `xml:"PartNumber"`
	ETag       string `xml:"ETag"`
}

type tamamlaGovdesi struct {
	XMLName  xml.Name       `xml:"CompleteMultipartUpload"`
	Parcalar []tamamlaParca `xml:"Part"`
}

// ParcaliTamamla, parcalari birlestirir. S3 200 donup govdede hata da
// verebilir; o durum da hatadir.
func (i *Istemci) ParcaliTamamla(ctx context.Context, anahtar, yuklemeID string, etiketler []protokol.ParcaEtiketi) error {
	sirali := append([]protokol.ParcaEtiketi(nil), etiketler...)
	sort.Slice(sirali, func(a, b int) bool { return sirali[a].No < sirali[b].No })
	var g tamamlaGovdesi
	for _, e := range sirali {
		g.Parcalar = append(g.Parcalar, tamamlaParca{PartNumber: e.No, ETag: e.ETag})
	}
	govde, err := xml.Marshal(g)
	if err != nil {
		return err
	}
	ham, err := i.istek(ctx, "çok parçalı tamamlama", http.MethodPost, anahtar, map[string]string{"uploadId": yuklemeID}, govde)
	if err != nil {
		return err
	}
	if bytes.Contains(ham, []byte("<Error>")) {
		var sh s3Hatasi
		_ = xml.Unmarshal(ham, &sh)
		return &Hata{Durum: http.StatusOK, Kod: sh.Code, Ileti: sh.Message, Islem: "çok parçalı tamamlama"}
	}
	return nil
}

// ParcaliIptal, yarim cok parcali yuklemeyi iptal eder (yuklenmis parcalar silinir).
func (i *Istemci) ParcaliIptal(ctx context.Context, anahtar, yuklemeID string) error {
	_, err := i.istek(ctx, "çok parçalı iptal", http.MethodDelete, anahtar, map[string]string{"uploadId": yuklemeID}, nil)
	var h *Hata
	if errors.As(err, &h) && h.Durum == http.StatusNotFound {
		return nil
	}
	return err
}

// Nesne, listelemedeki tek nesnedir.
type Nesne struct {
	Anahtar string
	Boyut   int64
	Degisim time.Time
}

// Listele, onekin altindaki butun nesneleri (sayfa sayfa) listeler.
func (i *Istemci) Listele(ctx context.Context, onek string) ([]Nesne, error) {
	var liste []Nesne
	devam := ""
	for sayfa := 0; sayfa < 10000; sayfa++ {
		sorgu := map[string]string{"list-type": "2", "prefix": onek}
		if devam != "" {
			sorgu["continuation-token"] = devam
		}
		ham, err := i.istek(ctx, "listeleme", http.MethodGet, "", sorgu, nil)
		if err != nil {
			return nil, err
		}
		var y struct {
			IsTruncated           bool   `xml:"IsTruncated"`
			NextContinuationToken string `xml:"NextContinuationToken"`
			Contents              []struct {
				Key          string `xml:"Key"`
				Size         int64  `xml:"Size"`
				LastModified string `xml:"LastModified"`
			} `xml:"Contents"`
		}
		if err := xml.Unmarshal(ham, &y); err != nil {
			return nil, fmt.Errorf("S3 listeleme: yanıt çözülemedi: %w", err)
		}
		for _, c := range y.Contents {
			z, _ := time.Parse(time.RFC3339Nano, c.LastModified)
			liste = append(liste, Nesne{Anahtar: c.Key, Boyut: c.Size, Degisim: z})
		}
		if !y.IsTruncated || y.NextContinuationToken == "" {
			return liste, nil
		}
		devam = y.NextContinuationToken
	}
	return liste, nil
}

// YarimYukleme, tamamlanmamis cok parcali yuklemedir.
type YarimYukleme struct {
	Anahtar   string
	YuklemeID string
	Baslangic time.Time
}

// YarimlariListele, onekin altindaki tamamlanmamis cok parcali yuklemeleri listeler.
func (i *Istemci) YarimlariListele(ctx context.Context, onek string) ([]YarimYukleme, error) {
	var liste []YarimYukleme
	anahtarIsareti, kimlikIsareti := "", ""
	for sayfa := 0; sayfa < 10000; sayfa++ {
		sorgu := map[string]string{"uploads": "", "prefix": onek}
		if anahtarIsareti != "" {
			sorgu["key-marker"] = anahtarIsareti
			sorgu["upload-id-marker"] = kimlikIsareti
		}
		ham, err := i.istek(ctx, "yarım yükleme listesi", http.MethodGet, "", sorgu, nil)
		if err != nil {
			return nil, err
		}
		var y struct {
			IsTruncated        bool   `xml:"IsTruncated"`
			NextKeyMarker      string `xml:"NextKeyMarker"`
			NextUploadIDMarker string `xml:"NextUploadIdMarker"`
			Upload             []struct {
				Key       string `xml:"Key"`
				UploadID  string `xml:"UploadId"`
				Initiated string `xml:"Initiated"`
			} `xml:"Upload"`
		}
		if err := xml.Unmarshal(ham, &y); err != nil {
			return nil, fmt.Errorf("S3 yarım yükleme listesi: yanıt çözülemedi: %w", err)
		}
		for _, u := range y.Upload {
			z, _ := time.Parse(time.RFC3339Nano, u.Initiated)
			liste = append(liste, YarimYukleme{Anahtar: u.Key, YuklemeID: u.UploadID, Baslangic: z})
		}
		if !y.IsTruncated || y.NextKeyMarker == "" {
			return liste, nil
		}
		anahtarIsareti, kimlikIsareti = y.NextKeyMarker, y.NextUploadIDMarker
	}
	return liste, nil
}
