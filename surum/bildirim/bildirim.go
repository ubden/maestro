// Paket bildirim, surum bildirimini (bildirim.json) ve ayri imza dosyasini
// (bildirim.json.imza) tanimlar: uretme, imzalama, dogrulama ve ajanin
// guncelleme kurallari (sure, sira, taban, surum).
//
// # Imzalanan nedir
//
// Imza, yayimlanan bildirim.json dosyasinin TAM BAYTLARI uzerindedir; dosya
// dogrulamadan once yeniden yazilmaz (kanonik bicime cevrilmez). Imzalanan
// ileti ImzaBaglami + dosya baytlaridir; baglam oneki ayni anahtarla
// imzalanmis baska bir iletinin bildirim yerine kullanilmasini onler.
// Uretici dosyayi tek bicimde yazar (Kodla: json.MarshalIndent, iki bosluk,
// harita anahtarlari sirali, sonda tek satir sonu); dogrulayici bu bicime
// guvenmez, yalniz imzaya.
//
// # Imza dosyasi
//
//	{"yontem":"ed25519","anahtar":"<16 harf anahtar kimligi>","imza":"<base64 64 bayt>"}
package bildirim

import (
	"crypto/ed25519"
	"crypto/rand"
	"crypto/sha256"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"regexp"
	"sort"
	"strings"
	"time"

	"github.com/ubden/maestro/surum"
)

// Dosya adlari ve sinirlar.
const (
	// DosyaAdi, bildirimin yayimlandigi dosyanin adidir.
	DosyaAdi = "bildirim.json"
	// ImzaDosyaAdi, ayri imzanin dosya adidir.
	ImzaDosyaAdi = DosyaAdi + ".imza"
	// ImzaBaglami, imzalanan iletinin onekidir.
	ImzaBaglami = "maestro-surum-bildirimi/1\n"
	// ImzaYontemi, imza dosyasindaki yontem adidir.
	ImzaYontemi = "ed25519"
	// VarsayilanGecerlilik, uretilen bildirimin gecerlilik suresidir.
	VarsayilanGecerlilik = 90 * 24 * time.Hour

	// EnBuyukBildirim ve EnBuyukImza, okunan dosyalarin ust sinirlaridir.
	EnBuyukBildirim = 64 << 10
	EnBuyukImza     = 4 << 10
	// EnBuyukIkili, bildirimde kabul edilen en buyuk ikili boyutudur.
	EnBuyukIkili = 512 << 20
	// IkiliOneki, ajan ikililerinin yayin adlarinin onekidir.
	IkiliOneki = "maestro-ajan-istemci-"
)

// Dosya, bildirimdeki tek ikilidir.
type Dosya struct {
	Ad     string `json:"ad"`
	Boyut  int64  `json:"boyut"`
	Sha256 string `json:"sha256"`
}

// Bildirim, bir surumun imzali tanimidir.
type Bildirim struct {
	// Surum, anlamsal surumdur (ornek "0.4.0").
	Surum string `json:"surum"`
	// Sira, her yayinda kesin artan tamsayidir (derlemenin Unix zamani).
	// Ajan, kabul ettigi son siradan kucuk ya da esit sirayi (eski bildirimi)
	// reddeder.
	Sira int64 `json:"sira"`
	// Gecerlilik, bu andan sonra bildirim reddedilir (eski ama imzali
	// bildirimin sonsuza dek sunulmasini sinirlar).
	Gecerlilik time.Time `json:"gecerlilik"`
	// EnDusukSira, istege bagli taban: bu bildirimi dogrulamis ajan, sirasi
	// bundan kucuk hicbir bildirimi (suresi dolmamis olsa da) bir daha kabul
	// etmez. Kendi sirasindan buyuk olamaz.
	EnDusukSira int64 `json:"en_dusuk_sira,omitempty"`
	// Dosyalar, platforma ("windows/amd64", "linux/arm64"...) gore ajan ikilileridir.
	Dosyalar map[string]Dosya `json:"dosyalar"`
	// Ekler, ajanin indirmedigi ama ayni imzayla ozeti verilen dosyalardir
	// (ornegin merkez ikilisi); anahtar dosya adidir. Merkez bunlari
	// /indir ucundan VERMEZ.
	Ekler map[string]Dosya `json:"ekler,omitempty"`
	// Notlar, serbest metin (derlemenin commit kimligi dahil).
	Notlar string `json:"notlar,omitempty"`
}

// ImzaDosyasi, bildirim.json.imza dosyasinin icerigidir.
type ImzaDosyasi struct {
	Yontem  string `json:"yontem"`
	Anahtar string `json:"anahtar"`
	Imza    string `json:"imza"`
}

// Hatalar.
var (
	ErrBicim             = errors.New("bildirim biçimi geçersiz")
	ErrImzaBicim         = errors.New("imza dosyası geçersiz")
	ErrAnahtarTaninmiyor = errors.New("bildirim güvenilen bir anahtarla imzalanmamış")
	ErrImzaGecersiz      = errors.New("bildirimin imzası tutmuyor")
	ErrSuresiDolmus      = errors.New("bildirimin geçerlilik süresi dolmuş")
	ErrSiraEski          = errors.New("bildirimin sırası kabul edilen son sıradan büyük değil (eski ya da tekrar edilen bildirim)")
	ErrTabanAlti         = errors.New("bildirimin sırası en düşük kabul edilen sıranın altında")
	ErrSurumEski         = errors.New("bildirimdeki sürüm çalışan sürümden eski")
	ErrPlatformYok       = errors.New("bildirimde bu platform için ikili yok")
)

var (
	adDeseni       = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$`)
	ozetDeseni     = regexp.MustCompile(`^[0-9a-f]{64}$`)
	platformDeseni = regexp.MustCompile(`^(windows|linux|darwin)/(amd64|arm64|386|arm)$`)
)

// GecerliAd, dosya adinin bildirimde ve S3 anahtarinda guvenle kullanilabilecegini
// soyler: harf, rakam, nokta, alt cizgi ve tire; bolu, ".." ve bosluk yok.
func GecerliAd(ad string) bool {
	return adDeseni.MatchString(ad) && !strings.Contains(ad, "..")
}

// Platform, isletim sistemi ve mimariden platform anahtarini kurar.
func Platform(goos, goarch string) string { return goos + "/" + goarch }

// IkiliAdi, ajan ikilisinin yayin adidir:
// maestro-ajan-istemci-<surum>-<os>-<arch>[.exe].
func IkiliAdi(s, goos, goarch string) string {
	ad := IkiliOneki + s + "-" + goos + "-" + goarch
	if goos == "windows" {
		ad += ".exe"
	}
	return ad
}

// Gecerli, bildirimin yapisini denetler (imzadan bagimsiz).
func (b *Bildirim) Gecerli() error {
	if !surum.Gecerli(b.Surum) || !GecerliAd(b.Surum) {
		return fmt.Errorf("%w: sürüm %q", ErrBicim, b.Surum)
	}
	if b.Sira <= 0 {
		return fmt.Errorf("%w: sıra %d", ErrBicim, b.Sira)
	}
	if b.EnDusukSira < 0 || b.EnDusukSira > b.Sira {
		return fmt.Errorf("%w: en_dusuk_sira %d (sıra %d)", ErrBicim, b.EnDusukSira, b.Sira)
	}
	if b.Gecerlilik.IsZero() {
		return fmt.Errorf("%w: geçerlilik yok", ErrBicim)
	}
	if len(b.Dosyalar) == 0 {
		return fmt.Errorf("%w: dosya yok", ErrBicim)
	}
	adlar := map[string]bool{}
	denetle := func(anahtar string, d Dosya) error {
		if !GecerliAd(d.Ad) || adlar[d.Ad] {
			return fmt.Errorf("%w: dosya adı %q", ErrBicim, d.Ad)
		}
		adlar[d.Ad] = true
		if d.Boyut <= 0 || d.Boyut > EnBuyukIkili {
			return fmt.Errorf("%w: %s boyutu %d", ErrBicim, anahtar, d.Boyut)
		}
		if !ozetDeseni.MatchString(d.Sha256) {
			return fmt.Errorf("%w: %s SHA-256 özeti", ErrBicim, anahtar)
		}
		return nil
	}
	for p, d := range b.Dosyalar {
		if !platformDeseni.MatchString(p) {
			return fmt.Errorf("%w: platform %q", ErrBicim, p)
		}
		if err := denetle(p, d); err != nil {
			return err
		}
	}
	for ad, d := range b.Ekler {
		if ad != d.Ad {
			return fmt.Errorf("%w: ek adı %q", ErrBicim, ad)
		}
		if err := denetle(ad, d); err != nil {
			return err
		}
	}
	return nil
}

// Platformlar, bildirimdeki platformlarin sirali listesidir.
func (b *Bildirim) Platformlar() []string {
	l := make([]string, 0, len(b.Dosyalar))
	for p := range b.Dosyalar {
		l = append(l, p)
	}
	sort.Strings(l)
	return l
}

// DosyaBul, adi verilen ikiliyi (yalniz Dosyalar'da; Ekler degil) bulur.
func (b *Bildirim) DosyaBul(ad string) (Dosya, bool) {
	for _, d := range b.Dosyalar {
		if d.Ad == ad {
			return d, true
		}
	}
	return Dosya{}, false
}

// Kodla, bildirimi yayimlanacak tek bicimde yazar.
func Kodla(b *Bildirim) ([]byte, error) {
	if err := b.Gecerli(); err != nil {
		return nil, err
	}
	k := *b
	k.Gecerlilik = k.Gecerlilik.UTC()
	ham, err := json.MarshalIndent(&k, "", "  ")
	if err != nil {
		return nil, err
	}
	return append(ham, '\n'), nil
}

// Coz, bildirim baytlarini cozer ve yapisini denetler. Imzayi DENETLEMEZ;
// dogrulama icin Dogrula kullanilir.
func Coz(ham []byte) (*Bildirim, error) {
	if len(ham) > EnBuyukBildirim {
		return nil, fmt.Errorf("%w: %d bayttan büyük", ErrBicim, EnBuyukBildirim)
	}
	var b Bildirim
	if err := json.Unmarshal(ham, &b); err != nil {
		return nil, fmt.Errorf("%w: %v", ErrBicim, err)
	}
	if err := b.Gecerli(); err != nil {
		return nil, err
	}
	return &b, nil
}

// ileti, imzalanan iletidir: baglam + dosya baytlari.
func ileti(ham []byte) []byte {
	m := make([]byte, 0, len(ImzaBaglami)+len(ham))
	m = append(m, ImzaBaglami...)
	return append(m, ham...)
}

// Imzala, bildirim baytlarini ozel anahtarla imzalar ve imza dosyasinin
// icerigini dondurur.
func Imzala(ozel ed25519.PrivateKey, ham []byte) ([]byte, error) {
	if len(ozel) != ed25519.PrivateKeySize {
		return nil, errors.New("özel anahtar geçersiz")
	}
	if _, err := Coz(ham); err != nil {
		return nil, err
	}
	acik := ozel.Public().(ed25519.PublicKey)
	d := ImzaDosyasi{
		Yontem:  ImzaYontemi,
		Anahtar: surum.AnahtarKimligi(acik),
		Imza:    base64.StdEncoding.EncodeToString(ed25519.Sign(ozel, ileti(ham))),
	}
	cikti, err := json.Marshal(d)
	if err != nil {
		return nil, err
	}
	return append(cikti, '\n'), nil
}

// ImzaCoz, imza dosyasini cozer.
func ImzaCoz(ham []byte) (ImzaDosyasi, []byte, error) {
	var d ImzaDosyasi
	if len(ham) > EnBuyukImza {
		return d, nil, ErrImzaBicim
	}
	if err := json.Unmarshal(ham, &d); err != nil {
		return d, nil, fmt.Errorf("%w: %v", ErrImzaBicim, err)
	}
	if d.Yontem != ImzaYontemi {
		return d, nil, fmt.Errorf("%w: yöntem %q", ErrImzaBicim, d.Yontem)
	}
	imza, err := base64.StdEncoding.DecodeString(d.Imza)
	if err != nil || len(imza) != ed25519.SignatureSize {
		return d, nil, fmt.Errorf("%w: imza 64 bayt base64 değil", ErrImzaBicim)
	}
	return d, imza, nil
}

// Dogrula, bildirim baytlarinin imzasini guvenilen anahtarlarla dogrular,
// sonra bildirimi cozer. Sure, sira ve surum kurallari burada DENETLENMEZ
// (Denetle). Imzalayan anahtari da dondurur.
func Dogrula(ham, imzaHam []byte, anahtarlar []surum.Anahtar) (*Bildirim, surum.Anahtar, error) {
	if len(ham) > EnBuyukBildirim {
		return nil, surum.Anahtar{}, fmt.Errorf("%w: %d bayttan büyük", ErrBicim, EnBuyukBildirim)
	}
	d, imza, err := ImzaCoz(imzaHam)
	if err != nil {
		return nil, surum.Anahtar{}, err
	}
	var anahtar *surum.Anahtar
	for i := range anahtarlar {
		if anahtarlar[i].Kimlik == d.Anahtar && len(anahtarlar[i].Acik) == ed25519.PublicKeySize {
			anahtar = &anahtarlar[i]
			break
		}
	}
	if anahtar == nil {
		return nil, surum.Anahtar{}, fmt.Errorf("%w (anahtar kimliği %s)", ErrAnahtarTaninmiyor, d.Anahtar)
	}
	if !ed25519.Verify(anahtar.Acik, ileti(ham), imza) {
		return nil, *anahtar, ErrImzaGecersiz
	}
	b, err := Coz(ham)
	if err != nil {
		return nil, *anahtar, err
	}
	return b, *anahtar, nil
}

// Durum, ajanin diskte sakladigi kabul durumudur.
type Durum struct {
	KabulSira int64 // kabul edilen (kurulan ya da guncel bulunan) son sira
	TabanSira int64 // gorulen en buyuk en_dusuk_sira
}

// Karar, Denetle'nin sonucudur.
type Karar int

const (
	// KararGuncel: calisan surum bildirimdeki surumdur; yapilacak bir sey yok.
	KararGuncel Karar = iota + 1
	// KararGuncelle: bildirimdeki surume gecilmeli.
	KararGuncelle
)

// Denetle, imzasi dogrulanmis bildirimi ajanin kurallarina gore degerlendirir:
// gecerlilik suresi, taban sira, kabul edilen son sira, surum. calisan,
// ajanin kendi surumudur. Sira: sure -> taban -> eski sira -> ayni surum ->
// ayni sira -> surum karsilastirmasi.
func Denetle(b *Bildirim, simdi time.Time, d Durum, calisan string) (Karar, error) {
	if !simdi.Before(b.Gecerlilik) {
		return 0, fmt.Errorf("%w (%s)", ErrSuresiDolmus, b.Gecerlilik.UTC().Format(time.RFC3339))
	}
	if b.Sira < d.TabanSira {
		return 0, fmt.Errorf("%w (sıra %d, taban %d)", ErrTabanAlti, b.Sira, d.TabanSira)
	}
	if b.Sira < d.KabulSira {
		return 0, fmt.Errorf("%w (sıra %d, kabul edilen %d)", ErrSiraEski, b.Sira, d.KabulSira)
	}
	if b.Surum == calisan {
		return KararGuncel, nil
	}
	if b.Sira == d.KabulSira {
		return 0, fmt.Errorf("%w (sıra %d zaten kabul edildi)", ErrSiraEski, b.Sira)
	}
	if c, ok := surum.Karsilastir(b.Surum, calisan); ok && c < 0 {
		return 0, fmt.Errorf("%w (%s < %s)", ErrSurumEski, b.Surum, calisan)
	}
	// Biri anlamsal surum degilse (ornek "gelistirme") sira karar verir.
	return KararGuncelle, nil
}

// Uret, klasordeki ajan ikililerinden (IkiliAdi bicimli adlar) bildirim
// kurar. ekler, ayni klasorde ozeti verilecek diger dosya adlaridir.
func Uret(dizin, s string, sira int64, gecerlilik time.Time, notlar string, ekler []string) (*Bildirim, error) {
	if !surum.Gecerli(s) {
		return nil, fmt.Errorf("sürüm anlamsal sürüm değil: %q", s)
	}
	girdiler, err := os.ReadDir(dizin)
	if err != nil {
		return nil, err
	}
	b := &Bildirim{Surum: s, Sira: sira, Gecerlilik: gecerlilik.UTC().Truncate(time.Second), Dosyalar: map[string]Dosya{}, Notlar: notlar}
	desen := regexp.MustCompile(`^` + regexp.QuoteMeta(IkiliOneki+s+"-") + `([a-z]+)-([a-z0-9]+)(\.exe)?$`)
	for _, g := range girdiler {
		if g.IsDir() {
			continue
		}
		m := desen.FindStringSubmatch(g.Name())
		if m == nil || IkiliAdi(s, m[1], m[2]) != g.Name() {
			continue
		}
		d, err := DosyaOzeti(filepath.Join(dizin, g.Name()))
		if err != nil {
			return nil, err
		}
		b.Dosyalar[Platform(m[1], m[2])] = d
	}
	for _, ad := range ekler {
		d, err := DosyaOzeti(filepath.Join(dizin, ad))
		if err != nil {
			return nil, err
		}
		if b.Ekler == nil {
			b.Ekler = map[string]Dosya{}
		}
		b.Ekler[d.Ad] = d
	}
	if err := b.Gecerli(); err != nil {
		return nil, err
	}
	return b, nil
}

// DosyaOzeti, dosyanin adini, boyutunu ve SHA-256 ozetini cikarir.
func DosyaOzeti(yol string) (Dosya, error) {
	f, err := os.Open(yol)
	if err != nil {
		return Dosya{}, err
	}
	defer f.Close()
	h := sha256.New()
	n, err := io.Copy(h, f)
	if err != nil {
		return Dosya{}, err
	}
	return Dosya{Ad: filepath.Base(yol), Boyut: n, Sha256: hex.EncodeToString(h.Sum(nil))}, nil
}

// AnahtarUret, yeni bir Ed25519 anahtar cifti uretir.
func AnahtarUret() (ed25519.PublicKey, ed25519.PrivateKey, error) {
	return ed25519.GenerateKey(rand.Reader)
}

// OzelAnahtarYaz, ozel anahtari tek satirlik base64 olarak yazar (32 baytlik
// tohum; acik yari tohumdan turetilir).
func OzelAnahtarYaz(ozel ed25519.PrivateKey) string {
	return base64.StdEncoding.EncodeToString(ozel.Seed())
}

// OzelAnahtarCoz, tek satirlik base64 ozel anahtari (32 bayt tohum ya da 64
// bayt tam anahtar) cozer.
func OzelAnahtarCoz(ham string) (ed25519.PrivateKey, error) {
	b, err := base64.StdEncoding.DecodeString(strings.TrimSpace(ham))
	if err != nil {
		return nil, errors.New("özel anahtar base64 değil")
	}
	switch len(b) {
	case ed25519.SeedSize:
		return ed25519.NewKeyFromSeed(b), nil
	case ed25519.PrivateKeySize:
		ozel := ed25519.PrivateKey(b)
		if !ed25519.NewKeyFromSeed(ozel.Seed()).Equal(ozel) {
			return nil, errors.New("özel anahtar tutarsız")
		}
		return ozel, nil
	}
	return nil, fmt.Errorf("özel anahtar 32 ya da 64 bayt olmalı (%d)", len(b))
}
