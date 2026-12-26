package s3_test

import (
	"bytes"
	"context"
	"errors"
	"io"
	"net"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"

	"github.com/ubden/maestro/aktarim"
	"github.com/ubden/maestro/protokol"
	"github.com/ubden/maestro/sunucu/s3"
	"github.com/ubden/maestro/sunucu/s3/sahte"
)

var sinamaKimligi = s3.Kimlik{Erisim: "SINAMAERISIM", Gizli: "sinama-gizli-anahtar"}

type saat struct{ t time.Time }

func (s *saat) simdi() time.Time { return s.t }

func kur(t *testing.T) (*s3.Istemci, *sahte.Sunucu, *saat) {
	t.Helper()
	st := &saat{t: time.Date(2026, 11, 29, 12, 0, 0, 0, time.UTC)}
	f := sahte.Yeni("ornek-kova", "bolge-1", sinamaKimligi)
	f.Simdi = st.simdi
	sunucu := httptest.NewServer(f)
	t.Cleanup(sunucu.Close)
	ist, err := s3.Yeni(s3.Ayar{Adres: sunucu.URL, Bolge: "bolge-1", Kova: "ornek-kova", Onek: "aktarim", Kimlik: sinamaKimligi, Simdi: st.simdi})
	if err != nil {
		t.Fatal(err)
	}
	return ist, f, st
}

func TestYeniDogrular(t *testing.T) {
	if _, err := s3.Yeni(s3.Ayar{Adres: "https://x.y", Bolge: "bolge-1", Kova: "k"}); err != s3.ErrKimlikYok {
		t.Fatalf("kimliksiz istemci ErrKimlikYok vermeli: %v", err)
	}
	// Uzak konaga duz http ile gidilmez: hazir imzali adres ve dosya agda acik
	// giderdi. Ozel ag istisna degildir. Hata, adresteki parolayi yazmaz.
	for _, adres := range []string{"", "x.y", "ftp://x.y", "https://x.y/yol", "http://s3.ornek.com", "http://192.0.2.10:9000",
		"http://10.0.0.5:9000", "https://kul:parola@s3.ornek.com", "https://s3.ornek.com?a=1", "https://s3.ornek.com#a"} {
		_, err := s3.Yeni(s3.Ayar{Adres: adres, Bolge: "bolge-1", Kova: "k", Kimlik: sinamaKimligi})
		if err == nil {
			t.Errorf("%q reddedilmeliydi", adres)
		} else if strings.Contains(err.Error(), "parola@") {
			t.Errorf("hata adresteki parolayi yazmamali: %v", err)
		}
	}
	for _, adres := range []string{"http://127.0.0.1:9000", "http://localhost:9000", "http://[::1]:9000", "https://s3.ornek.com:8443"} {
		if _, err := s3.Yeni(s3.Ayar{Adres: adres, Bolge: "bolge-1", Kova: "k", Kimlik: sinamaKimligi}); err != nil {
			t.Errorf("%q kabul edilmeliydi: %v", adres, err)
		}
	}
	ist, err := s3.Yeni(s3.Ayar{Adres: "https://s3.ornek.com/", Bolge: "bolge-1", Kova: "ornek-kova", Onek: "aktarim", Kimlik: sinamaKimligi})
	if err != nil {
		t.Fatal(err)
	}
	if ist.Onek() != "aktarim/" || ist.Uc() != "https://s3.ornek.com" {
		t.Fatalf("ayar yanlis: %q %q", ist.Onek(), ist.Uc())
	}
	adres := ist.Adres("GET", "aktarim/2026-11-29/0123456789abcdef/rapor ışık.pdf", nil, 30*time.Minute)
	if !strings.HasPrefix(adres, "https://s3.ornek.com/ornek-kova/aktarim/2026-11-29/0123456789abcdef/rapor%20%C4%B1%C5%9F%C4%B1k.pdf?") {
		t.Fatalf("yol tarzi adres yanlis: %s", adres)
	}
	if !strings.Contains(adres, "X-Amz-Expires=1800") || !strings.Contains(adres, "%2Fbolge-1%2Fs3%2Faws4_request") {
		t.Fatalf("sure ya da kapsam yanlis: %s", adres)
	}
}

// Adres ve kova gomulu degildir: verilmezse istemci kurulmaz ve cagiran bunu
// "S3 kapali" sayabilir. Bolge istege baglidir.
func TestYeniAyarsiz(t *testing.T) {
	for _, a := range []s3.Ayar{{}, {Adres: "https://s3.ornek.com"}, {Kova: "ornek-kova"}, {Adres: " ", Kova: " "}} {
		a.Kimlik = sinamaKimligi
		if _, err := s3.Yeni(a); !errors.Is(err, s3.ErrAyarYok) {
			t.Errorf("%q %q: ErrAyarYok beklenirdi: %v", a.Adres, a.Kova, err)
		}
	}
	ist, err := s3.Yeni(s3.Ayar{Adres: "https://s3.ornek.com", Kova: "ornek-kova", Kimlik: sinamaKimligi})
	if err != nil {
		t.Fatal(err)
	}
	if adres := ist.Adres("GET", "a", nil, time.Minute); !strings.Contains(adres, "%2F"+s3.VarsayilanBolge+"%2Fs3%2F") {
		t.Fatalf("bolge verilmeyince varsayilan bolge imzaya girmeli: %s", adres)
	}
}

func TestRefCoz(t *testing.T) {
	ist, _, _ := kur(t)
	if got := ist.Ref("aktarim/a/b.txt"); got != "s3://ornek-kova/aktarim/a/b.txt" {
		t.Fatalf("ref: %s", got)
	}
	for ref, beklenen := range map[string]string{
		"s3://ornek-kova/aktarim/a/b.txt": "aktarim/a/b.txt",
		" aktarim/a/b.txt ":               "aktarim/a/b.txt",
	} {
		if got, err := ist.RefCoz(ref); err != nil || got != beklenen {
			t.Errorf("%q: %q %v", ref, got, err)
		}
	}
	for _, kotu := range []string{"", "s3://baska/aktarim/a", "s3://ornek-kova/gizli/a", "baska/a", "aktarim/../x", "s3://ornek-kova"} {
		if _, err := ist.RefCoz(kotu); err == nil {
			t.Errorf("%q reddedilmeliydi", kotu)
		}
	}
}

func TestNesneYasamDongusu(t *testing.T) {
	ist, f, st := kur(t)
	ctx := context.Background()
	anahtar := "aktarim/2026-11-29/0011223344556677/Çağrı raporu (son) ışık.pdf"
	veri := []byte("merhaba dünya")
	// Tek PUT (aktarim paketiyle, ajanin yaptigi gibi).
	ozet, err := aktarim.TekYukle(ctx, nil, ist.Adres(http.MethodPut, anahtar, nil, 30*time.Minute), nil, bytes.NewReader(veri), int64(len(veri)), nil)
	if err != nil {
		t.Fatalf("yukleme: %v", err)
	}
	if got, ok := f.Nesne(anahtar); !ok || !bytes.Equal(got, veri) {
		t.Fatalf("nesne saklanmadi: %q", got)
	}
	var b bytes.Buffer
	ozet2, n, err := aktarim.Indir(ctx, nil, ist.Adres(http.MethodGet, anahtar, nil, 30*time.Minute), &b, nil)
	if err != nil || n != int64(len(veri)) || ozet2 != ozet || b.String() != string(veri) {
		t.Fatalf("indirme: %v %d %s %q", err, n, ozet2, b.String())
	}
	// Suresi dolan adres 403 ile reddedilir.
	eski := ist.Adres(http.MethodGet, anahtar, nil, 30*time.Minute)
	st.t = st.t.Add(31 * time.Minute)
	if _, _, err := aktarim.Indir(ctx, nil, eski, io.Discard, nil); err == nil || !strings.Contains(err.Error(), "expired") {
		t.Fatalf("suresi dolan adres reddedilmeliydi: %v", err)
	}
	// Bozulmus imza reddedilir.
	bozuk := ist.Adres(http.MethodGet, anahtar, nil, time.Minute)
	son := "0"
	if strings.HasSuffix(bozuk, "0") {
		son = "1"
	}
	bozuk = bozuk[:len(bozuk)-1] + son
	if _, _, err := aktarim.Indir(ctx, nil, bozuk, io.Discard, nil); err == nil || !strings.Contains(err.Error(), "SignatureDoesNotMatch") {
		t.Fatalf("bozuk imza reddedilmeliydi: %v", err)
	}
	// Listeleme (sayfali) ve silme.
	f.SayfaBoyutu = 2
	for _, k := range []string{"aktarim/x/1", "aktarim/x/2", "aktarim/x/3", "baska/y"} {
		f.Koy(k, []byte(k), st.t)
	}
	liste, err := ist.Listele(ctx, ist.Onek())
	if err != nil || len(liste) != 4 {
		t.Fatalf("listeleme 4 nesne vermeli: %v %v", liste, err)
	}
	if f.Sayac("liste") != 2 {
		t.Fatalf("iki sayfa okunmali: %d", f.Sayac("liste"))
	}
	if err := ist.Sil(ctx, anahtar); err != nil {
		t.Fatal(err)
	}
	if _, ok := f.Nesne(anahtar); ok {
		t.Fatal("nesne silinmedi")
	}
	if err := ist.Sil(ctx, anahtar); err != nil {
		t.Fatalf("olmayan nesneyi silmek hata vermemeli: %v", err)
	}
	if _, _, err := aktarim.Indir(ctx, nil, ist.Adres(http.MethodGet, anahtar, nil, time.Minute), io.Discard, nil); err == nil {
		t.Fatal("silinen nesne indirilememeli")
	}
}

func TestCokParcali(t *testing.T) {
	ist, f, _ := kur(t)
	ctx := context.Background()
	anahtar := "aktarim/2026-11-29/aabbccddeeff0011/büyük.bin"
	veri := bytes.Repeat([]byte("0123456789"), 105) // 1050 bayt
	id, err := ist.ParcaliBaslat(ctx, anahtar)
	if err != nil || id == "" {
		t.Fatal(err)
	}
	ozet, etiketler, err := aktarim.ParcaliYukle(ctx, nil, bytes.NewReader(veri), int64(len(veri)), 400, func(no int) (string, bool) {
		return ist.ParcaAdresi(anahtar, id, no, 30*time.Minute), true
	}, nil)
	if err != nil || len(etiketler) != 3 || ozet == "" {
		t.Fatalf("parcali yukleme: %v %v", etiketler, err)
	}
	// Ters sirada verilse de tamamlama siralar.
	ters := []protokol.ParcaEtiketi{etiketler[2], etiketler[0], etiketler[1]}
	if err := ist.ParcaliTamamla(ctx, anahtar, id, ters); err != nil {
		t.Fatal(err)
	}
	if got, _ := f.Nesne(anahtar); !bytes.Equal(got, veri) {
		t.Fatalf("birlesen nesne farkli: %d bayt", len(got))
	}
	// Yanlis ETag: S3 200 donup govdede hata verir; istemci hata saymali.
	id2, _ := ist.ParcaliBaslat(ctx, anahtar+"2")
	if err := ist.ParcaliTamamla(ctx, anahtar+"2", id2, []protokol.ParcaEtiketi{{No: 1, ETag: `"yok"`}}); err == nil || !strings.Contains(err.Error(), "InvalidPart") {
		t.Fatalf("yanlis parca hata vermeli: %v", err)
	}
	yarimlar, err := ist.YarimlariListele(ctx, ist.Onek())
	if err != nil || len(yarimlar) != 1 || yarimlar[0].YuklemeID != id2 {
		t.Fatalf("yarim yukleme listesi: %v %v", yarimlar, err)
	}
	if err := ist.ParcaliIptal(ctx, anahtar+"2", id2); err != nil || f.YarimSayisi() != 0 {
		t.Fatalf("iptal: %v (%d)", err, f.YarimSayisi())
	}
}

func TestKoyGetir(t *testing.T) {
	ist, f, _ := kur(t)
	ctx := context.Background()
	veri := bytes.Repeat([]byte("maestro-"), 4096)
	if err := ist.Koy(ctx, "surumler/0.4.0/ikili", bytes.NewReader(veri), int64(len(veri)), ""); err != nil {
		t.Fatal(err)
	}
	if n, ok := f.Nesne("surumler/0.4.0/ikili"); !ok || !bytes.Equal(n, veri) {
		t.Fatal("yuklenen nesne farkli")
	}
	if err := ist.Koy(ctx, "surumler/bos", bytes.NewReader(nil), 0, "application/json"); err != nil {
		t.Fatalf("bos nesne: %v", err)
	}
	ham, err := ist.Getir(ctx, "surumler/0.4.0/ikili", int64(len(veri)))
	if err != nil || !bytes.Equal(ham, veri) {
		t.Fatalf("getir: %v", err)
	}
	if _, err := ist.Getir(ctx, "surumler/0.4.0/ikili", int64(len(veri)-1)); err == nil {
		t.Fatal("siniri asan nesne reddedilmeli")
	}
	if _, err := ist.Getir(ctx, "surumler/yok", 100); err != s3.ErrNesneYok {
		t.Fatalf("olmayan nesne ErrNesneYok vermeli: %v", err)
	}
	for _, kotu := range []string{"", "surumler/../aktarim/x"} {
		if _, err := ist.Getir(ctx, kotu, 10); err == nil {
			t.Errorf("gecersiz anahtar reddedilmeli: %q", kotu)
		}
		if err := ist.Koy(ctx, kotu, bytes.NewReader(nil), 0, ""); err == nil {
			t.Errorf("gecersiz anahtar reddedilmeli: %q", kotu)
		}
	}
	// Eksik govde (boyut tutmazsa) S3 reddeder ya da istemci hata verir.
	if err := ist.Koy(ctx, "surumler/eksik", bytes.NewReader(veri[:10]), 20, ""); err == nil {
		t.Fatal("eksik govde basarili sayilmamali")
	}
}

// Baglanti kurulamadiginda hata metni gunluge yazilir: imzali adres (kimlik ve
// imza tasir) icinde olmamali, asil neden kalmali.
func TestHataMetnindeImzaliAdresYok(t *testing.T) {
	sunucu := httptest.NewServer(http.NotFoundHandler())
	ist, err := s3.Yeni(s3.Ayar{Adres: sunucu.URL, Bolge: "bolge-1", Kova: "ornek-kova", Onek: "aktarim", Kimlik: sinamaKimligi})
	if err != nil {
		t.Fatal(err)
	}
	sunucu.Close()
	ctx := context.Background()
	_, okuma := ist.Getir(ctx, "surumler/bildirim.json", 100)
	yukleme := ist.Koy(ctx, "surumler/x", bytes.NewReader([]byte("x")), 1, "")
	silme := ist.Sil(ctx, "surumler/x")
	for ad, err := range map[string]error{"okuma": okuma, "yukleme": yukleme, "silme": silme} {
		var ag *net.OpError
		if err == nil || !errors.As(err, &ag) {
			t.Errorf("%s: asil ag hatasi korunmali: %v", ad, err)
			continue
		}
		if s := err.Error(); strings.Contains(s, "X-Amz-") || strings.Contains(s, "http") {
			t.Errorf("%s: hata metni adresi tasiyor: %s", ad, s)
		}
	}
}
