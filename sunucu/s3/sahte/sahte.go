// Paket sahte, sinamalar icin bellekte calisan kucuk bir S3 sunucusudur.
// Yol tarzi adresleri, hazir imzali (SigV4 sorgu) istekleri, nesne yukleme,
// indirme, silme, listeleme ve cok parcali yuklemeyi destekler. Her istegin
// imzasini, suresini ve adresin AWS kurallarina gore bayti baytina kodlanmis
// olmasini denetler; boylece imzalanan adres ile gonderilen adresin ayni
// oldugu da sinanir. Yalniz sinamada kullanilir.
package sahte

import (
	"bytes"
	"crypto/md5"
	"crypto/rand"
	"encoding/hex"
	"encoding/xml"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"sort"
	"strconv"
	"strings"
	"sync"
	"time"

	"github.com/ubden/maestro/sunucu/s3"
)

// Sunucu, sahte S3'tur; http.Handler olarak kullanilir.
type Sunucu struct {
	Kova   string
	Bolge  string
	Kimlik s3.Kimlik
	// Simdi, saat kaynagidir.
	Simdi func() time.Time
	// SayfaBoyutu, listelemede sayfa basina en cok kayittir (sayfalamayi sinamak icin).
	SayfaBoyutu int

	mu         sync.Mutex
	nesneler   map[string]*Nesne
	yuklemeler map[string]*yukleme
	parcaAtla  int
	parcaReddi int
	sayac      map[string]int
}

// Nesne, saklanan nesnedir.
type Nesne struct {
	Veri    []byte
	Degisim time.Time
	ETag    string
}

type yukleme struct {
	anahtar   string
	baslangic time.Time
	parcalar  map[int][]byte
}

// Yeni, bos sahte S3 kurar.
func Yeni(kova, bolge string, k s3.Kimlik) *Sunucu {
	return &Sunucu{Kova: kova, Bolge: bolge, Kimlik: k, Simdi: time.Now, nesneler: map[string]*Nesne{}, yuklemeler: map[string]*yukleme{}, sayac: map[string]int{}}
}

// Nesne, anahtardaki verinin kopyasini dondurur.
func (s *Sunucu) Nesne(anahtar string) ([]byte, bool) {
	s.mu.Lock()
	defer s.mu.Unlock()
	n, ok := s.nesneler[anahtar]
	if !ok {
		return nil, false
	}
	return append([]byte(nil), n.Veri...), true
}

// Anahtarlar, saklanan nesnelerin sirali anahtarlaridir.
func (s *Sunucu) Anahtarlar() []string {
	s.mu.Lock()
	defer s.mu.Unlock()
	var l []string
	for k := range s.nesneler {
		l = append(l, k)
	}
	sort.Strings(l)
	return l
}

// Koy, nesneyi dogrudan yerlestirir.
func (s *Sunucu) Koy(anahtar string, veri []byte, degisim time.Time) {
	s.mu.Lock()
	defer s.mu.Unlock()
	s.nesneler[anahtar] = &Nesne{Veri: append([]byte(nil), veri...), Degisim: degisim, ETag: etiket(veri)}
}

// Degistir, nesnenin icerigini (bozulma sinamasi icin) degistirir.
func (s *Sunucu) Degistir(anahtar string, veri []byte) {
	s.mu.Lock()
	defer s.mu.Unlock()
	if n, ok := s.nesneler[anahtar]; ok {
		n.Veri = append([]byte(nil), veri...)
		n.ETag = etiket(veri)
	}
}

// Yaslandir, nesnenin degisim zamanini geri alir.
func (s *Sunucu) Yaslandir(anahtar string, sure time.Duration) {
	s.mu.Lock()
	defer s.mu.Unlock()
	if n, ok := s.nesneler[anahtar]; ok {
		n.Degisim = n.Degisim.Add(-sure)
	}
}

// YarimBaslat, sinama icin dogrudan yarim cok parcali yukleme acar.
func (s *Sunucu) YarimBaslat(anahtar string, baslangic time.Time) string {
	s.mu.Lock()
	defer s.mu.Unlock()
	id := rastgele()
	s.yuklemeler[id] = &yukleme{anahtar: anahtar, baslangic: baslangic, parcalar: map[int][]byte{}}
	return id
}

// YarimSayisi, tamamlanmamis cok parcali yukleme sayisidir.
func (s *Sunucu) YarimSayisi() int {
	s.mu.Lock()
	defer s.mu.Unlock()
	return len(s.yuklemeler)
}

// ParcaReddet, sonraki "sonra" parca yuklemesini kabul edip ardindan gelen
// "adet" parca yuklemesini "suresi doldu" (403) ile reddeder.
func (s *Sunucu) ParcaReddet(sonra, adet int) {
	s.mu.Lock()
	s.parcaAtla, s.parcaReddi = sonra, adet
	s.mu.Unlock()
}

// Sayac, islem turune gore basarili istek sayisidir: "put", "parca",
// "baslat", "tamamla", "iptal", "sil", "get", "liste", "yarimliste".
func (s *Sunucu) Sayac(islem string) int {
	s.mu.Lock()
	defer s.mu.Unlock()
	return s.sayac[islem]
}

func etiket(veri []byte) string {
	t := md5.Sum(veri)
	return `"` + hex.EncodeToString(t[:]) + `"`
}

func rastgele() string {
	var b [12]byte
	_, _ = rand.Read(b[:])
	return hex.EncodeToString(b[:])
}

func hataYaz(w http.ResponseWriter, durum int, kod, ileti string) {
	w.Header().Set("Content-Type", "application/xml")
	w.WriteHeader(durum)
	fmt.Fprintf(w, `<?xml version="1.0" encoding="UTF-8"?><Error><Code>%s</Code><Message>%s</Message></Error>`, kod, xmlKac(ileti))
}

func xmlKac(s string) string {
	var b bytes.Buffer
	_ = xml.EscapeText(&b, []byte(s))
	return b.String()
}

// hamSorgu, sorgu dizgesini kodu cozulmus anahtar/deger ciftlerine ayirir.
// "+" bosluk sayilmaz (AWS kodlamasinda bosluk %20'dir).
func hamSorgu(ham string) (map[string]string, error) {
	d := map[string]string{}
	if ham == "" {
		return d, nil
	}
	for _, parca := range strings.Split(ham, "&") {
		k, v, _ := strings.Cut(parca, "=")
		kc, err := url.PathUnescape(k)
		if err != nil {
			return nil, err
		}
		vc, err := url.PathUnescape(v)
		if err != nil {
			return nil, err
		}
		d[kc] = vc
	}
	return d, nil
}

// dogrula, hazir imzayi, suresini ve adresin kodlamasini denetler. Imzadan
// arta kalan (X-Amz-* disi) sorgu degistirgenlerini dondurur.
func (s *Sunucu) dogrula(r *http.Request) (map[string]string, int, string, string) {
	hamYol, hamSorguMetni, _ := strings.Cut(r.RequestURI, "?")
	sorgu, err := hamSorgu(hamSorguMetni)
	if err != nil {
		return nil, 400, "InvalidRequest", "sorgu çözülemedi"
	}
	if hamYol != s3.UriKodla(r.URL.Path, true) {
		return nil, 403, "SignatureDoesNotMatch", "yol AWS kurallarına göre kodlanmamış: " + hamYol
	}
	if hamSorguMetni != "" {
		// Gonderilen sorgu imzalanan kanonik sorgunun aynisi (imza sonda) olmali.
		imzasiz, _, _ := strings.Cut(hamSorguMetni, "&X-Amz-Signature=")
		kopya := map[string]string{}
		for k, v := range sorgu {
			if k != "X-Amz-Signature" {
				kopya[k] = v
			}
		}
		if imzasiz != s3.KanonikSorgu(kopya) {
			return nil, 403, "SignatureDoesNotMatch", "sorgu kanonik biçimde değil"
		}
	}
	al := func(k string) string {
		v := sorgu[k]
		delete(sorgu, k)
		return v
	}
	if al("X-Amz-Algorithm") != s3.Algoritma {
		return nil, 403, "AccessDenied", "imza yok"
	}
	kimlik := al("X-Amz-Credential")
	tarih := al("X-Amz-Date")
	sureMetni := al("X-Amz-Expires")
	baslik := al("X-Amz-SignedHeaders")
	imza := al("X-Amz-Signature")
	belirtec := al("X-Amz-Security-Token")
	parcalar := strings.Split(kimlik, "/")
	if len(parcalar) != 5 || parcalar[4] != "aws4_request" || parcalar[3] != "s3" {
		return nil, 403, "AuthorizationQueryParametersError", "kimlik kapsamı bozuk"
	}
	if parcalar[0] != s.Kimlik.Erisim {
		return nil, 403, "InvalidAccessKeyId", "erişim anahtarı tanınmıyor"
	}
	if parcalar[2] != s.Bolge {
		return nil, 403, "AuthorizationQueryParametersError", "bölge yanlış: " + parcalar[2]
	}
	zaman, err := time.Parse("20060102T150405Z", tarih)
	if err != nil || parcalar[1] != zaman.Format("20060102") {
		return nil, 403, "AuthorizationQueryParametersError", "tarih bozuk"
	}
	sure, err := strconv.Atoi(sureMetni)
	if err != nil || sure < 1 || sure > 7*24*3600 {
		return nil, 403, "AuthorizationQueryParametersError", "süre bozuk"
	}
	if baslik != "host" {
		return nil, 403, "AuthorizationQueryParametersError", "imzalı başlık yalnız host olmalı"
	}
	if belirtec != s.Kimlik.Oturum {
		return nil, 403, "InvalidToken", "oturum belirteci yanlış"
	}
	if s.Simdi().After(zaman.Add(time.Duration(sure) * time.Second)) {
		return nil, 403, "AccessDenied", "Request has expired"
	}
	p := s3.Imza{
		Yontem: r.Method, Host: r.Host, Yol: r.URL.Path, Sorgu: sorgu,
		Kimlik: s3.Kimlik{Erisim: parcalar[0], Gizli: s.Kimlik.Gizli, Oturum: belirtec},
		Bolge:  parcalar[2], Servis: "s3", YukOzeti: s3.ImzasizYuk,
		Zaman: zaman, Sure: time.Duration(sure) * time.Second,
	}
	if p.Imzala() != imza {
		return nil, 403, "SignatureDoesNotMatch", "imza tutmuyor"
	}
	return sorgu, 0, "", ""
}

// ServeHTTP, S3 isteklerini yurutur.
func (s *Sunucu) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	sorgu, durum, kod, ileti := s.dogrula(r)
	if durum != 0 {
		hataYaz(w, durum, kod, ileti)
		return
	}
	kovaYolu := "/" + s.Kova
	var anahtar string
	switch {
	case r.URL.Path == kovaYolu || r.URL.Path == kovaYolu+"/":
	case strings.HasPrefix(r.URL.Path, kovaYolu+"/"):
		anahtar = strings.TrimPrefix(r.URL.Path, kovaYolu+"/")
	default:
		hataYaz(w, 404, "NoSuchBucket", "kova yok")
		return
	}
	_, yuklemeVar := sorgu["uploadId"]
	_, yuklemelerVar := sorgu["uploads"]
	switch {
	case anahtar == "" && r.Method == http.MethodGet && yuklemelerVar:
		s.yarimListele(w, sorgu)
	case anahtar == "" && r.Method == http.MethodGet:
		s.listele(w, sorgu)
	case anahtar == "":
		hataYaz(w, 405, "MethodNotAllowed", "kova üzerinde desteklenmiyor")
	case r.Method == http.MethodPost && yuklemelerVar:
		s.parcaliBaslat(w, anahtar)
	case r.Method == http.MethodPut && yuklemeVar:
		s.parcaKoy(w, r, sorgu)
	case r.Method == http.MethodPost && yuklemeVar:
		s.parcaliTamamla(w, r, anahtar, sorgu["uploadId"])
	case r.Method == http.MethodDelete && yuklemeVar:
		s.parcaliIptal(w, sorgu["uploadId"])
	case r.Method == http.MethodPut:
		s.koy(w, r, anahtar)
	case r.Method == http.MethodGet:
		s.al(w, anahtar)
	case r.Method == http.MethodDelete:
		s.mu.Lock()
		delete(s.nesneler, anahtar)
		s.sayac["sil"]++
		s.mu.Unlock()
		w.WriteHeader(http.StatusNoContent)
	default:
		hataYaz(w, 405, "MethodNotAllowed", r.Method)
	}
}

func (s *Sunucu) koy(w http.ResponseWriter, r *http.Request, anahtar string) {
	veri, err := io.ReadAll(r.Body)
	if err != nil {
		hataYaz(w, 400, "IncompleteBody", err.Error())
		return
	}
	if r.ContentLength >= 0 && int64(len(veri)) != r.ContentLength {
		hataYaz(w, 400, "IncompleteBody", "eksik gövde")
		return
	}
	s.mu.Lock()
	n := &Nesne{Veri: veri, Degisim: s.Simdi().UTC(), ETag: etiket(veri)}
	s.nesneler[anahtar] = n
	s.sayac["put"]++
	s.mu.Unlock()
	w.Header().Set("ETag", n.ETag)
	w.WriteHeader(http.StatusOK)
}

func (s *Sunucu) al(w http.ResponseWriter, anahtar string) {
	s.mu.Lock()
	n, ok := s.nesneler[anahtar]
	var veri []byte
	if ok {
		veri = append([]byte(nil), n.Veri...)
		s.sayac["get"]++
	}
	s.mu.Unlock()
	if !ok {
		hataYaz(w, 404, "NoSuchKey", "The specified key does not exist.")
		return
	}
	w.Header().Set("Content-Length", strconv.Itoa(len(veri)))
	w.Header().Set("ETag", n.ETag)
	w.WriteHeader(http.StatusOK)
	_, _ = w.Write(veri)
}

func (s *Sunucu) parcaliBaslat(w http.ResponseWriter, anahtar string) {
	s.mu.Lock()
	id := rastgele()
	s.yuklemeler[id] = &yukleme{anahtar: anahtar, baslangic: s.Simdi().UTC(), parcalar: map[int][]byte{}}
	s.sayac["baslat"]++
	s.mu.Unlock()
	w.Header().Set("Content-Type", "application/xml")
	fmt.Fprintf(w, `<?xml version="1.0" encoding="UTF-8"?><InitiateMultipartUploadResult><Bucket>%s</Bucket><Key>%s</Key><UploadId>%s</UploadId></InitiateMultipartUploadResult>`, s.Kova, xmlKac(anahtar), id)
}

func (s *Sunucu) parcaKoy(w http.ResponseWriter, r *http.Request, sorgu map[string]string) {
	no, err := strconv.Atoi(sorgu["partNumber"])
	if err != nil || no < 1 || no > 10000 {
		hataYaz(w, 400, "InvalidArgument", "partNumber")
		return
	}
	veri, err := io.ReadAll(r.Body)
	if err != nil || (r.ContentLength >= 0 && int64(len(veri)) != r.ContentLength) {
		hataYaz(w, 400, "IncompleteBody", "eksik gövde")
		return
	}
	s.mu.Lock()
	defer s.mu.Unlock()
	if s.parcaReddi > 0 {
		if s.parcaAtla > 0 {
			s.parcaAtla--
		} else {
			s.parcaReddi--
			hataYaz(w, 403, "AccessDenied", "Request has expired")
			return
		}
	}
	y, ok := s.yuklemeler[sorgu["uploadId"]]
	if !ok {
		hataYaz(w, 404, "NoSuchUpload", "yükleme yok")
		return
	}
	y.parcalar[no] = veri
	s.sayac["parca"]++
	w.Header().Set("ETag", etiket(veri))
	w.WriteHeader(http.StatusOK)
}

func (s *Sunucu) parcaliTamamla(w http.ResponseWriter, r *http.Request, anahtar, id string) {
	var g struct {
		Part []struct {
			PartNumber int    `xml:"PartNumber"`
			ETag       string `xml:"ETag"`
		} `xml:"Part"`
	}
	ham, _ := io.ReadAll(io.LimitReader(r.Body, 4<<20))
	if err := xml.Unmarshal(ham, &g); err != nil || len(g.Part) == 0 {
		hataYaz(w, 400, "MalformedXML", "gövde çözülemedi")
		return
	}
	s.mu.Lock()
	defer s.mu.Unlock()
	y, ok := s.yuklemeler[id]
	if !ok || y.anahtar != anahtar {
		hataYaz(w, 404, "NoSuchUpload", "yükleme yok")
		return
	}
	var birlesik []byte
	onceki := 0
	for _, p := range g.Part {
		veri, ok := y.parcalar[p.PartNumber]
		if p.PartNumber <= onceki || !ok || etiket(veri) != p.ETag {
			// Gercek S3 gibi: 200 ve govdede hata.
			w.Header().Set("Content-Type", "application/xml")
			fmt.Fprint(w, `<?xml version="1.0" encoding="UTF-8"?><Error><Code>InvalidPart</Code><Message>parça eksik ya da ETag tutmuyor</Message></Error>`)
			return
		}
		onceki = p.PartNumber
		birlesik = append(birlesik, veri...)
	}
	delete(s.yuklemeler, id)
	s.nesneler[anahtar] = &Nesne{Veri: birlesik, Degisim: s.Simdi().UTC(), ETag: fmt.Sprintf(`"%s-%d"`, strings.Trim(etiket(birlesik), `"`), len(g.Part))}
	s.sayac["tamamla"]++
	w.Header().Set("Content-Type", "application/xml")
	fmt.Fprintf(w, `<?xml version="1.0" encoding="UTF-8"?><CompleteMultipartUploadResult><Bucket>%s</Bucket><Key>%s</Key></CompleteMultipartUploadResult>`, s.Kova, xmlKac(anahtar))
}

func (s *Sunucu) parcaliIptal(w http.ResponseWriter, id string) {
	s.mu.Lock()
	defer s.mu.Unlock()
	if _, ok := s.yuklemeler[id]; !ok {
		hataYaz(w, 404, "NoSuchUpload", "yükleme yok")
		return
	}
	delete(s.yuklemeler, id)
	s.sayac["iptal"]++
	w.WriteHeader(http.StatusNoContent)
}

func (s *Sunucu) sayfa() int {
	if s.SayfaBoyutu > 0 {
		return s.SayfaBoyutu
	}
	return 1000
}

func (s *Sunucu) listele(w http.ResponseWriter, sorgu map[string]string) {
	if sorgu["list-type"] != "2" {
		hataYaz(w, 400, "InvalidArgument", "yalnız list-type=2")
		return
	}
	onek := sorgu["prefix"]
	s.mu.Lock()
	var anahtarlar []string
	for k := range s.nesneler {
		if strings.HasPrefix(k, onek) {
			anahtarlar = append(anahtarlar, k)
		}
	}
	sort.Strings(anahtarlar)
	bas := 0
	if t := sorgu["continuation-token"]; t != "" {
		bas = sort.SearchStrings(anahtarlar, t)
	}
	son := min(bas+s.sayfa(), len(anahtarlar))
	var b strings.Builder
	b.WriteString(`<?xml version="1.0" encoding="UTF-8"?><ListBucketResult>`)
	fmt.Fprintf(&b, "<Name>%s</Name><Prefix>%s</Prefix><KeyCount>%d</KeyCount>", s.Kova, xmlKac(onek), son-bas)
	for _, k := range anahtarlar[bas:son] {
		n := s.nesneler[k]
		fmt.Fprintf(&b, "<Contents><Key>%s</Key><LastModified>%s</LastModified><ETag>%s</ETag><Size>%d</Size></Contents>",
			xmlKac(k), n.Degisim.UTC().Format("2006-01-02T15:04:05.000Z"), xmlKac(n.ETag), len(n.Veri))
	}
	if son < len(anahtarlar) {
		fmt.Fprintf(&b, "<IsTruncated>true</IsTruncated><NextContinuationToken>%s</NextContinuationToken>", xmlKac(anahtarlar[son]))
	} else {
		b.WriteString("<IsTruncated>false</IsTruncated>")
	}
	b.WriteString("</ListBucketResult>")
	s.sayac["liste"]++
	s.mu.Unlock()
	w.Header().Set("Content-Type", "application/xml")
	_, _ = io.WriteString(w, b.String())
}

func (s *Sunucu) yarimListele(w http.ResponseWriter, sorgu map[string]string) {
	onek := sorgu["prefix"]
	s.mu.Lock()
	type kayit struct{ anahtar, id string }
	var l []kayit
	for id, y := range s.yuklemeler {
		if strings.HasPrefix(y.anahtar, onek) {
			l = append(l, kayit{y.anahtar, id})
		}
	}
	sort.Slice(l, func(i, j int) bool {
		if l[i].anahtar != l[j].anahtar {
			return l[i].anahtar < l[j].anahtar
		}
		return l[i].id < l[j].id
	})
	bas := 0
	if k := sorgu["key-marker"]; k != "" {
		for bas < len(l) && (l[bas].anahtar < k || (l[bas].anahtar == k && l[bas].id <= sorgu["upload-id-marker"])) {
			bas++
		}
	}
	son := min(bas+s.sayfa(), len(l))
	var b strings.Builder
	b.WriteString(`<?xml version="1.0" encoding="UTF-8"?><ListMultipartUploadsResult>`)
	fmt.Fprintf(&b, "<Bucket>%s</Bucket>", s.Kova)
	for _, k := range l[bas:son] {
		fmt.Fprintf(&b, "<Upload><Key>%s</Key><UploadId>%s</UploadId><Initiated>%s</Initiated></Upload>",
			xmlKac(k.anahtar), k.id, s.yuklemeler[k.id].baslangic.UTC().Format("2006-01-02T15:04:05.000Z"))
	}
	if son < len(l) {
		fmt.Fprintf(&b, "<IsTruncated>true</IsTruncated><NextKeyMarker>%s</NextKeyMarker><NextUploadIdMarker>%s</NextUploadIdMarker>", xmlKac(l[son-1].anahtar), l[son-1].id)
	} else {
		b.WriteString("<IsTruncated>false</IsTruncated>")
	}
	b.WriteString("</ListMultipartUploadsResult>")
	s.sayac["yarimliste"]++
	s.mu.Unlock()
	w.Header().Set("Content-Type", "application/xml")
	_, _ = io.WriteString(w, b.String())
}
