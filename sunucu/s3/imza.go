// Paket s3, S3 uyumlu nesne deposu icin AWS Signature Version 4
// sorgu imzali (hazir imzali) adresleri ve merkezin kendi yaptigi birkac S3
// islemini (silme, listeleme, cok parcali yukleme) yalniz standart
// kutuphaneyle uygular. Merkez dosya iceriklerini tasimaz; adresleri ajanlara
// verir, ajanlar dogrudan S3'le konusur.
package s3

import (
	"crypto/hmac"
	"crypto/sha256"
	"encoding/hex"
	"sort"
	"strconv"
	"strings"
	"time"
)

// Imza sabitleri.
const (
	Algoritma = "AWS4-HMAC-SHA256"
	// ImzasizYuk, S3 hazir imzali adreslerinde govdenin ozeti yerine kullanilir.
	ImzasizYuk = "UNSIGNED-PAYLOAD"
	// BosYukOzeti, bos govdenin SHA-256 ozetidir (S3 disi servislerin sorgu imzasinda).
	BosYukOzeti = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"

	tarihBicimi  = "20060102T150405Z"
	gunBicimi    = "20060102"
	enUzunSureSn = 7 * 24 * 60 * 60 // AWS'nin kabul ettigi en uzun omur
)

// Kimlik, erisim anahtaridir. Oturum gecici kimlikte (STS) doludur.
type Kimlik struct {
	Erisim string
	Gizli  string
	Oturum string
}

// Imza, sorgu imzasinin girdileridir.
type Imza struct {
	Yontem string
	Host   string // Host basligi (varsayilan disi port dahil)
	// Yol, kodlanmamis mutlak yoldur ("/kova/anahtar"). Her bayt AWS
	// kurallariyla bir kez kodlanir, "/" korunur (S3 cift kodlamaz).
	Yol      string
	Sorgu    map[string]string // imzaya giren ek sorgu degistirgenleri (X-Amz-* disi)
	Kimlik   Kimlik
	Bolge    string
	Servis   string // "s3"
	YukOzeti string // S3 icin ImzasizYuk
	Zaman    time.Time
	Sure     time.Duration
}

// UriKodla, AWS'nin UriEncode kuralidir: A-Z a-z 0-9 - . _ ~ disindaki her
// bayt %XX (buyuk harf) olur; bosluk %20'dir. egikKoru true ise "/" kodlanmaz.
func UriKodla(s string, egikKoru bool) string {
	const onaltilik = "0123456789ABCDEF"
	var b strings.Builder
	b.Grow(len(s) * 3 / 2)
	for i := 0; i < len(s); i++ {
		c := s[i]
		switch {
		case c >= 'A' && c <= 'Z', c >= 'a' && c <= 'z', c >= '0' && c <= '9', c == '-', c == '.', c == '_', c == '~':
			b.WriteByte(c)
		case c == '/' && egikKoru:
			b.WriteByte(c)
		default:
			b.WriteByte('%')
			b.WriteByte(onaltilik[c>>4])
			b.WriteByte(onaltilik[c&15])
		}
	}
	return b.String()
}

// kapsam, kimlik kapsamidir: <gun>/<bolge>/<servis>/aws4_request.
func (p *Imza) kapsam() string {
	return p.Zaman.UTC().Format(gunBicimi) + "/" + p.Bolge + "/" + p.Servis + "/aws4_request"
}

// sorguDegerleri, imzaya giren butun sorgu degistirgenleridir (X-Amz-Signature haric).
func (p *Imza) sorguDegerleri() map[string]string {
	sure := int(p.Sure / time.Second)
	if sure < 1 {
		sure = 1
	}
	if sure > enUzunSureSn {
		sure = enUzunSureSn
	}
	d := make(map[string]string, len(p.Sorgu)+6)
	for k, v := range p.Sorgu {
		d[k] = v
	}
	d["X-Amz-Algorithm"] = Algoritma
	d["X-Amz-Credential"] = p.Kimlik.Erisim + "/" + p.kapsam()
	d["X-Amz-Date"] = p.Zaman.UTC().Format(tarihBicimi)
	d["X-Amz-Expires"] = strconv.Itoa(sure)
	d["X-Amz-SignedHeaders"] = "host"
	if p.Kimlik.Oturum != "" {
		d["X-Amz-Security-Token"] = p.Kimlik.Oturum
	}
	return d
}

// KanonikSorgu, degistirgenleri kodlanmis anahtara (sonra degere) gore
// siralayip "a=b&c=d" bicimine getirir.
func KanonikSorgu(d map[string]string) string {
	type cift struct{ k, v string }
	ciftler := make([]cift, 0, len(d))
	for k, v := range d {
		ciftler = append(ciftler, cift{UriKodla(k, false), UriKodla(v, false)})
	}
	sort.Slice(ciftler, func(i, j int) bool {
		if ciftler[i].k != ciftler[j].k {
			return ciftler[i].k < ciftler[j].k
		}
		return ciftler[i].v < ciftler[j].v
	})
	var b strings.Builder
	for i, c := range ciftler {
		if i > 0 {
			b.WriteByte('&')
		}
		b.WriteString(c.k)
		b.WriteByte('=')
		b.WriteString(c.v)
	}
	return b.String()
}

// kanonikYol, yolu kodlar; bos yol "/" olur.
func (p *Imza) kanonikYol() string {
	if p.Yol == "" {
		return "/"
	}
	return UriKodla(p.Yol, true)
}

// KanonikIstek, imzalanan kanonik istegi dondurur.
func (p *Imza) KanonikIstek() string {
	return p.Yontem + "\n" +
		p.kanonikYol() + "\n" +
		KanonikSorgu(p.sorguDegerleri()) + "\n" +
		"host:" + strings.ToLower(strings.TrimSpace(p.Host)) + "\n" +
		"\n" +
		"host\n" +
		p.YukOzeti
}

// ImzalanacakMetin, kanonik istegin ozetinden kurulan imzalanacak metindir.
func (p *Imza) ImzalanacakMetin() string {
	ozet := sha256.Sum256([]byte(p.KanonikIstek()))
	return Algoritma + "\n" +
		p.Zaman.UTC().Format(tarihBicimi) + "\n" +
		p.kapsam() + "\n" +
		hex.EncodeToString(ozet[:])
}

func hmacSHA256(anahtar []byte, veri string) []byte {
	h := hmac.New(sha256.New, anahtar)
	h.Write([]byte(veri))
	return h.Sum(nil)
}

// ImzaAnahtari, gizli anahtardan gun, bolge ve servise ozgu imza anahtarini turetir.
func ImzaAnahtari(gizli string, zaman time.Time, bolge, servis string) []byte {
	k := hmacSHA256([]byte("AWS4"+gizli), zaman.UTC().Format(gunBicimi))
	k = hmacSHA256(k, bolge)
	k = hmacSHA256(k, servis)
	return hmacSHA256(k, "aws4_request")
}

// Imzala, imzayi (64 hex) hesaplar.
func (p *Imza) Imzala() string {
	anahtar := ImzaAnahtari(p.Kimlik.Gizli, p.Zaman, p.Bolge, p.Servis)
	return hex.EncodeToString(hmacSHA256(anahtar, p.ImzalanacakMetin()))
}

// Adres, hazir imzali adresi kurar: <sema>://<host><kodlu yol>?<kanonik sorgu>&X-Amz-Signature=<imza>.
// Adresteki yol ve sorgu imzalananla bayti baytina aynidir; istemci yeniden
// kodlamadan gondermelidir (net/http bunu yapar).
func (p *Imza) Adres(sema string) string {
	return sema + "://" + p.Host + p.kanonikYol() + "?" + KanonikSorgu(p.sorguDegerleri()) + "&X-Amz-Signature=" + p.Imzala()
}
