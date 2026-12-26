package sinama

import (
	"bytes"
	"context"
	"encoding/base64"
	"encoding/json"
	"image"
	"image/jpeg"
	"image/png"
	"math/rand/v2"
	"net"
	"net/http"
	"os"
	"path/filepath"
	"strings"
	"sync/atomic"
	"testing"
	"time"

	"github.com/ubden/maestro/ajan/adb/sahteadb"
	"github.com/ubden/maestro/ajan/istemci"
	"github.com/ubden/maestro/ajan/tv"
	"github.com/ubden/maestro/protokol"
	"github.com/ubden/maestro/sunucu/merkez"
)

// Asama 10 uctan uca: gercek merkez (sahte S3) + gercek ajan istemcisi + sahte
// Fire TV (ajan/adb/sahteadb + ajan/tv.SahteCihaz). Ajanin ag karti sahtedir
// (127.0.0.0/8; merkez ajan secimini bununla yapar), kesif yalniz sahte
// televizyonun portunu yoklar. Gercek agda hicbir sey taranmaz.

const tvSeri = "G070SINAMA00001"

func tvAjanAyari(kart protokol.AgArayuzu, port int, tarama []net.IP) func(*istemci.Ayar) {
	return func(a *istemci.Ayar) {
		a.BilgiDuzenle = func(b *protokol.Bilgi) { b.Ag = []protokol.AgArayuzu{kart} }
		a.TvAyar = func(t *tv.Ayar) {
			t.Arayuzler = func() []protokol.AgArayuzu { return []protokol.AgArayuzu{kart} }
			t.Port = port
			t.TaramaAdaylari = func(*net.IPNet, net.IP) []net.IP { return tarama }
			t.ArpTablosu = func() map[string]string { return nil }
			t.MdnsKapali, t.SsdpKapali = true, true
			t.BaglanmaSuresi = 2 * time.Second
			t.Wol = func(string) error { return nil }
			t.UyanmaBekleme = time.Second
			t.OnPlanBekleme = time.Second
		}
	}
}

func sahteTV(t *testing.T, ayar sahteadb.Ayar) *tv.SahteCihaz {
	t.Helper()
	d, err := tv.SahteBaslat(tvSeri, ayar)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(d.Sunucu.Kapat)
	return d
}

func gurultuluPNG(g, y int) []byte {
	img := image.NewNRGBA(image.Rect(0, 0, g, y))
	r := rand.New(rand.NewPCG(1, 2))
	for i := range img.Pix {
		img.Pix[i] = byte(r.Uint32())
	}
	for i := 3; i < len(img.Pix); i += 4 {
		img.Pix[i] = 255
	}
	var b bytes.Buffer
	_ = png.Encode(&b, img)
	return b.Bytes()
}

func (o *ortam) tvJSON(hedef any, arg ...string) (int, string) {
	o.t.Helper()
	kod, out, errc := o.komut(append([]string{"tv"}, append(arg, "--json")...)...)
	if hedef != nil && strings.TrimSpace(out) != "" {
		if err := json.Unmarshal([]byte(out), hedef); err != nil {
			o.t.Fatalf("tv %v: JSON değil: %v\n%s\n%s", arg, err, out, errc)
		}
	}
	return kod, errc
}

func TestTvUctanUca(t *testing.T) {
	o, s3 := yeniAktarimOrtami(t)
	d := sahteTV(t, sahteadb.Ayar{Onay: sahteadb.OnayKabul})
	yerel := net.IPv4(127, 0, 0, 1).To4()
	kart := protokol.AgArayuzu{Ad: "sinama", Mac: "02:00:00:00:00:10", IP: "127.0.0.1", CIDR: "127.0.0.0/8"}
	ajan := o.ajanBaslat("", "TV Ajani", tvAjanAyari(kart, d.Sunucu.Port(), []net.IP{yerel}))
	uzak := o.ajanBaslat("", "Uzak Ajan", tvAjanAyari(protokol.AgArayuzu{Ad: "eth0", Mac: "02:00:00:00:00:20", IP: "10.9.9.5", CIDR: "10.9.9.0/24"}, d.Sunucu.Port(), nil))
	adres := d.Sunucu.Adres()

	t.Run("yetenek ve /yerel/gorev reddi", func(t *testing.T) {
		if !yetenekBildiriyor(o.ajanBul(ajan.kimlik.AjanID).Bilgi, protokol.YetenekTv) {
			t.Fatalf("tv yeteneği yok: %v", o.ajanBul(ajan.kimlik.AjanID).Bilgi.Yetenekler)
		}
		y := o.yerel(http.MethodPost, "/yerel/gorev", protokol.GorevIstegi{Ajan: ajan.kimlik.AjanID, Tur: protokol.TurTv, Arg: json.RawMessage(`{"islem":"tus","tuslar":["guc"],"hedef":{"seri":"` + tvSeri + `","adres":"127.0.0.1"}}`)})
		y.Body.Close()
		if y.StatusCode != http.StatusBadRequest {
			t.Fatalf("/yerel/gorev tv kabul etti: %d", y.StatusCode)
		}
	})

	t.Run("bul: eşleşmemiş, pencere açılmaz", func(t *testing.T) {
		var s protokol.TvSonuc
		kod, errc := o.tvJSON(&s, "bul", "--uzerinden", "TV Ajani", "--sure", "1s")
		if kod != 0 || s.UzerindenAd != "TV Ajani" || len(s.Bulunanlar) != 1 || s.Bulunanlar[0].Adb != protokol.TvAdbEslesmemis {
			t.Fatalf("kod %d %+v\n%s", kod, s, errc)
		}
		if d.Sunucu.AnahtarIstekleri() != 0 {
			t.Fatal("keşif eşleşme penceresi açtı")
		}
		// uzerinden yoksa iki ajan da arar; sonuç birleşir
		var s2 protokol.TvSonuc
		if kod, errc := o.tvJSON(&s2, "bul", "--sure", "1s"); kod != 0 || len(s2.Bulunanlar)+len(s2.Diger) < 1 {
			t.Fatalf("kod %d %+v %s", kod, s2, errc)
		}
	})

	t.Run("ekle: onay bekleniyor", func(t *testing.T) {
		d.Sunucu.AyarDegistir(func(a *sahteadb.Ayar) { a.Onay = sahteadb.OnayBekle })
		kod, out, errc := o.komut("tv", "ekle", adres, "--ad", "Salon TV", "--bekle", "1")
		if kod != 98 || !strings.Contains(out, "Bu bilgisayardan her zaman izin ver") || !strings.Contains(errc, "televizyonda izin bekleniyor") {
			t.Fatalf("kod %d\n%s\n%s", kod, out, errc)
		}
		if !strings.Contains(out, "parmak izi şu olmalı: ") {
			t.Fatalf("parmak izi yazılmadı:\n%s", out)
		}
		if _, err := os.Stat(filepath.Join(o.veri, "cihazlar.json")); err == nil {
			var l []protokol.TvCihazi
			o.tvJSON(&l, "liste")
			if len(l) != 0 {
				t.Fatal("onaysız cihaz kaydedildi")
			}
		}
		d.Sunucu.AyarDegistir(func(a *sahteadb.Ayar) { a.Onay = sahteadb.OnayKabul })
	})

	var kayit *protokol.TvCihazi
	t.Run("ekle: onay kabul, kayıt", func(t *testing.T) {
		var s protokol.TvSonuc
		kod, errc := o.tvJSON(&s, "ekle", adres, "--ad", "Salon TV")
		if kod != 0 || s.Kayit == nil || s.Kayit.Seri != tvSeri || s.Kayit.Ad != "Salon TV" || s.Kayit.Tur != protokol.TvTurFireTV || s.UzerindenAd != "TV Ajani" {
			t.Fatalf("kod %d %+v\n%s", kod, s, errc)
		}
		kayit = s.Kayit
		if !strings.HasPrefix(kayit.ID, "tv_") || kayit.SonAg != "127.0.0.0/8" || kayit.SonAdres != "127.0.0.1" || kayit.Port != d.Sunucu.Port() || len(kayit.Macler) != 2 {
			t.Fatalf("kayıt: %+v", kayit)
		}
		var l []protokol.TvCihazi
		if kod, _ := o.tvJSON(&l, "liste"); kod != 0 || len(l) != 1 || !l[0].Ulasilabilir {
			t.Fatalf("liste: %+v", l)
		}
		// aynı cihaz yeniden eklenirse kayıt yinelenmez
		var s2 protokol.TvSonuc
		if kod, _ := o.tvJSON(&s2, "ekle", adres); kod != 0 || s2.Kayit.ID != kayit.ID || s2.Kayit.Ad != "Salon TV" {
			t.Fatalf("yeniden ekleme: %+v", s2.Kayit)
		}
	})
	if kayit == nil {
		t.FailNow()
	}

	t.Run("kimlikli işlemler", func(t *testing.T) {
		kod, out, errc := o.komut("tv", "durum", "salon")
		if kod != 0 || !strings.Contains(out, "Salon TV: uyanık") || !strings.Contains(out, "TV Ajani üzerinden") {
			t.Fatalf("durum %d\n%s\n%s", kod, out, errc)
		}
		if kod, out, errc = o.komut("tv", "tus", "salon", "yukari", "yukari+tamam", "--tekrar", "2"); kod != 0 || !strings.Contains(out, "yukari, yukari, tamam") {
			t.Fatalf("tuş %d\n%s\n%s", kod, out, errc)
		}
		if kod, _, errc = o.komut("tv", "tus", "salon", "reboot"); kod != 64 {
			t.Fatalf("bilinmeyen tuş %d %s", kod, errc)
		}
		if kod, out, _ = o.komut("tv", "ac", "salon", "netflix"); kod != 0 || !strings.Contains(out, "com.netflix.ninja") {
			t.Fatalf("aç %d %s", kod, out)
		}
		if kod, _, _ = o.komut("tv", "ac", "salon", "com.olmayan.x"); kod != 102 {
			t.Fatalf("paket yok %d", kod)
		}
		if kod, _, _ = o.komut("tv", "baglanti", "salon", "javascript:alert(1)"); kod != 64 {
			t.Fatalf("geçersiz bağlantı %d", kod)
		}
		// bağlantı: makine adına göre uygulamaya yöneltilir; "yok" ile seçilmez ve televizyon "Bununla aç" sorar (105)
		if kod, out, errc = o.komut("tv", "baglanti", "salon", "https://www.youtube.com/watch?v=abc"); kod != 0 || !strings.Contains(out, "adres açıldı: com.amazon.firetv.youtube") {
			t.Fatalf("bağlantı %d\n%s\n%s", kod, out, errc)
		}
		if kod, _, errc = o.komut("tv", "baglanti", "salon", "https://www.youtube.com/watch?v=abc", "--uygulama", "yok"); kod != 105 || !strings.Contains(errc, "Bununla aç") {
			t.Fatalf("seçici %d %s", kod, errc)
		}
		if kod, out, errc = o.komut("tv", "durum", "salon"); kod != 0 || !strings.Contains(out, "“Bununla aç” penceresi") {
			t.Fatalf("durum seçici %d\n%s\n%s", kod, out, errc)
		}
		if kod, out, errc = o.komut("tv", "baglanti", "salon", "https://www.youtube.com/watch?v=abc", "--uygulama", "youtube"); kod != 0 || !strings.Contains(out, "com.amazon.firetv.youtube") {
			t.Fatalf("bağlantı --uygulama %d\n%s\n%s", kod, out, errc)
		}
		if kod, _, _ = o.komut("tv", "baglanti", "salon", "https://ornek.com/", "--uygulama", "com.olmayan.x"); kod != 102 {
			t.Fatalf("bağlantı: uygulama yok %d", kod)
		}
		// oynatma durumu (dumpsys media_session satırları)
		d.Kilitli(func(d *tv.SahteCihaz) {
			d.Oynatma = "      package=com.amazon.firebat\n      state=PlaybackState {state=3, position=1036849, buffered position=0, speed=1.0, updated=632620194, actions=1049455, custom actions=[], active item id=-1, error=null}\n      package=com.amazon.vizzini\n"
		})
		if kod, out, errc = o.komut("tv", "durum", "salon"); kod != 0 || !strings.Contains(out, "oynuyor 17:16 (com.amazon.firebat)") {
			t.Fatalf("durum oynatma %d\n%s\n%s", kod, out, errc)
		}
		// eski (durdurulmuş) oturum, ön planda başka uygulama varken yazılmaz (0.7.6'da "durdu 0:00 (com.netflix.ninja)")
		d.Kilitli(func(d *tv.SahteCihaz) {
			d.OnPlan, d.Etkinlik = "com.amazon.tv.launcher", ""
			d.Oynatma = "      package=com.netflix.ninja\n      state=PlaybackState {state=1, position=0, buffered position=0, speed=0.0, updated=1203311, actions=0, custom actions=[], active item id=-1, error=null}\n      package=com.amazon.vizzini\n"
		})
		if kod, out, errc = o.komut("tv", "durum", "salon"); kod != 0 || strings.Contains(out, "durdu") || strings.Contains(out, "netflix") || !strings.Contains(out, "ön planda com.amazon.tv.launcher") {
			t.Fatalf("durum eski oturum %d\n%s\n%s", kod, out, errc)
		}
		d.Kilitli(func(d *tv.SahteCihaz) { d.Oynatma = "" })
		gizli := "Gizli Parola 123"
		if kod, out, errc = o.komut("tv", "yaz", "salon", "--", gizli); kod != 0 || !strings.Contains(out, "16 karakter gönderildi") || !strings.Contains(out, "tv ekran") ||
			!strings.Contains(out, "klavyesi kapalıydı") || strings.Contains(out+errc, gizli) {
			t.Fatalf("yaz %d\n%s\n%s", kod, out, errc)
		}
		if kod, _, errc = o.komut("tv", "yaz", "salon", "--", "Şifre"); kod != 101 {
			t.Fatalf("Türkçe %d %s", kod, errc)
		}
		if kod, out, _ = o.komut("tv", "ses", "salon", "ac", "2"); kod != 0 || !strings.Contains(out, "ses 9/15") {
			t.Fatalf("ses %d %s", kod, out)
		}
		if kod, _, _ = o.komut("tv", "uyut", "salon"); kod != 0 {
			t.Fatal("uyut", kod)
		}
		if kod, _, _ = o.komut("tv", "uyandir", "salon"); kod != 0 {
			t.Fatal("uyandır", kod)
		}
		if kod, _, _ = o.komut("tv", "kaldir", "salon", "com.amazon.tv.launcher"); kod != 104 {
			t.Fatal("korunan paket", kod)
		}
		if kod, _, _ = o.komut("tv", "durum", "yok-boyle-tv"); kod != 97 {
			t.Fatal("kayıtsız cihaz", kod)
		}
		d.Kilitli(func(d *tv.SahteCihaz) {
			if len(d.Bilinmeyen) != 0 || len(d.Yazilanlar) != 1 || d.Yazilanlar[0] != gizli {
				t.Fatalf("bilinmeyen %q yazılan %d", d.Bilinmeyen, len(d.Yazilanlar))
			}
		})
		// gizlilik: metin kullanım kaydında, görev dosyalarında ve merkez günlüğünde yok
		kayitlar := o.kullanimKaydi()
		if !strings.Contains(kayitlar, `"tur":"tv"`) || !strings.Contains(kayitlar, "yaz: 16 karakter (metin gizli)") || !strings.Contains(kayitlar, `"metin_gizli":true`) {
			t.Fatalf("kullanım kaydı:\n%s", kayitlar)
		}
		for ad, metin := range map[string]string{"kullanım": kayitlar, "görev dosyaları": o.gorevDosyalari(), "merkez günlüğü": o.merkezGunluk.String(), "ajan günlüğü": ajan.gunluk.String()} {
			if strings.Contains(metin, gizli) {
				t.Fatalf("yazılan metin %s içinde", ad)
			}
		}
	})

	t.Run("ekran: satır içi ve S3", func(t *testing.T) {
		dizin := t.TempDir()
		var s protokol.TvSonuc
		kod, errc := o.tvJSON(&s, "ekran", "salon", "-o", dizin+string(filepath.Separator))
		if kod != 0 || s.Ekran == nil || s.Ekran.Yol == "" || !strings.HasPrefix(s.Ekran.Yol, dizin) {
			t.Fatalf("kod %d %+v\n%s", kod, s.Ekran, errc)
		}
		ham, _ := os.ReadFile(s.Ekran.Yol)
		if _, err := jpeg.Decode(bytes.NewReader(ham)); err != nil || ozet(ham) != s.Ekran.Sha256 {
			t.Fatalf("JPEG: %v", err)
		}
		d.Kilitli(func(d *tv.SahteCihaz) { d.PNG = gurultuluPNG(1600, 900) }) // sıkışmaz: satır içi sınırı aşar, S3'e gider
		var s2 protokol.TvSonuc
		kod, errc = o.tvJSON(&s2, "ekran", "salon", "--png", "-o", filepath.Join(dizin, "buyuk.png"))
		if kod != 0 || s2.Ekran == nil || s2.Ekran.SatirIci || s2.Ekran.Genislik != 1600 {
			t.Fatalf("büyük: kod %d %+v\n%s", kod, s2.Ekran, errc)
		}
		ham, _ = os.ReadFile(filepath.Join(dizin, "buyuk.png"))
		if _, err := png.Decode(bytes.NewReader(ham)); err != nil || ozet(ham) != s2.Ekran.Sha256 {
			t.Fatalf("PNG: %v", err)
		}
		for _, k := range s3.Anahtarlar() {
			if strings.Contains(k, "tv-salon-tv") {
				t.Fatalf("görüntü S3'te bırakıldı: %s", k)
			}
		}
		kucuk, _ := os.ReadFile(s.Ekran.Yol)
		if b64 := base64.StdEncoding.EncodeToString(kucuk); strings.Contains(o.gorevDosyalari(), b64[:64]) || !strings.Contains(o.gorevDosyalari(), `"veri_kaldirildi":true`) {
			t.Fatal("pikseller görev dosyasına yazıldı")
		}
		// korumalı içerik (ör. Netflix): screencap 0 bayt -> 106, ön plandaki paket iletide
		d.Kilitli(func(d *tv.SahteCihaz) { d.PNG, d.OnPlan = nil, "com.netflix.ninja" })
		kod, out, errc := o.komut("tv", "ekran", "salon", "-o", dizin+string(filepath.Separator))
		if kod != 106 || !strings.Contains(errc, "(com.netflix.ninja) ekran görüntüsüne izin vermiyor (korumalı içerik)") || strings.Contains(out, "Ekran görüntüsü (") {
			t.Fatalf("korumalı: kod %d\n%s\n%s", kod, out, errc)
		}
		d.Kilitli(func(d *tv.SahteCihaz) { d.PNG = tv.SahtePNG(320, 180) })
	})

	t.Run("kur: APK merkezden, S3'te kalmaz", func(t *testing.T) {
		apk := append([]byte("PK\x03\x04"), bytes.Repeat([]byte("apk"), 1200)...)
		yol := filepath.Join(t.TempDir(), "Yeni Uygulama.apk")
		if err := os.WriteFile(yol, apk, 0o600); err != nil {
			t.Fatal(err)
		}
		kod, out, errc := o.komut("tv", "kur", "salon", yol)
		if kod != 0 || !strings.Contains(out, "kuruldu: com.ornek.yeni") {
			t.Fatalf("kod %d\n%s\n%s", kod, out, errc)
		}
		gonderilen := false
		for _, v := range d.Sunucu.Dosyalar() {
			gonderilen = gonderilen || bytes.Equal(v, apk)
		}
		if !gonderilen {
			t.Fatal("APK televizyona gitmedi")
		}
		for _, k := range s3.Anahtarlar() {
			if strings.HasSuffix(k, ".apk") {
				t.Fatalf("APK S3'te bırakıldı: %s", k)
			}
		}
		if kod, _, _ := o.komut("tv", "kur", "salon", filepath.Join(t.TempDir(), "yok.apk")); kod != 82 {
			t.Fatalf("olmayan APK: %d", kod)
		}
		if kod, _, _ := o.komut("tv", "kur", "salon", yol+".txt"); kod != 64 {
			t.Fatalf(".apk olmayan: %d", kod)
		}
	})

	t.Run("kur: parçalı paket (.apkm), imza, işlemci, eski ajan", func(t *testing.T) {
		sert := bytes.Repeat([]byte("sinama-sertifika "), 30)
		imza := ozet(sert) // sahte APK'larin imza sertifikasi ozeti: sha256(DER)
		girdi := map[string][]byte{"base.apk": tv.SahteApk("base", sert), "info.json": []byte(`{"pname":"com.ornek.yeni"}`), "icon.png": []byte("png"),
			"META-INF/MANIFEST.MF": []byte("Manifest-Version: 1.0"), "split_ozellik.apk": tv.SahteApk("ozellik", sert)}
		for _, q := range []string{"arm64_v8a", "armeabi_v7a", "mdpi", "xhdpi", "xxhdpi", "tr", "en", "de"} {
			girdi["split_config."+q+".apk"] = tv.SahteApk(q, sert)
		}
		dizin := t.TempDir()
		yol := filepath.Join(dizin, "GeForce NOW.apkm")
		if err := os.WriteFile(yol, tv.SahtePaket(girdi), 0o600); err != nil {
			t.Fatal(err)
		}
		n := len(d.Sunucu.Dosyalar())
		oturum := 0
		d.Kilitli(func(d *tv.SahteCihaz) { oturum, d.YeniPaket = len(d.Oturumlar), "com.nvidia.geforcenow" })
		bek := "base.apk, split_config.armeabi_v7a.apk, split_config.xhdpi.apk, split_config.tr.apk, split_config.en.apk"
		// --imza iki noktalı büyük harf biçiminde de kabul edilir
		var iki []string
		for i := 0; i < 64; i += 2 {
			iki = append(iki, strings.ToUpper(imza[i:i+2]))
		}
		kod, out, errc := o.komut("tv", "kur", "salon", yol, "--imza", strings.Join(iki, ":"))
		if kod != 0 || !strings.Contains(out, "kuruldu: com.nvidia.geforcenow · Success") || !strings.Contains(out, "parçalar (5): "+bek) ||
			!strings.Contains(out, "alınmayan (tanınmayan) parçalar: split_ozellik.apk") || !strings.Contains(out, "imza sertifikası (SHA-256): "+imza) {
			t.Fatalf("kod %d\n%s\n%s", kod, out, errc)
		}
		d.Kilitli(func(d *tv.SahteCihaz) {
			if len(d.Oturumlar) != oturum+1 || strings.Join(d.Oturumlar[oturum], ", ") != bek {
				t.Fatalf("oturum: %v", d.Oturumlar)
			}
		})
		if len(d.Sunucu.Dosyalar()) != n+5 {
			t.Fatalf("televizyona giden parça: %d", len(d.Sunucu.Dosyalar())-n)
		}
		s3Temiz := func() {
			t.Helper()
			for _, k := range s3.Anahtarlar() {
				if strings.HasSuffix(k, ".apkm") {
					t.Fatalf("paket S3'te bırakıldı: %s", k)
				}
			}
		}
		s3Temiz()
		// kullanım kaydı: imza özeti kısaltılmış görünür
		if k := o.kullanimKaydi(); !strings.Contains(k, "GeForce NOW.apkm") || !strings.Contains(k, "imza "+imza[:16]) {
			t.Fatalf("kullanım kaydı:\n%s", k)
		}
		// --json: bütün diller
		var s protokol.TvSonuc
		if kod, errc := o.tvJSON(&s, "kur", "salon", yol, "--diller", "hepsi"); kod != 0 || len(s.Parcalar) != 6 || s.Imza != imza || len(s.Atlanan) != 1 {
			t.Fatalf("json: kod %d %+v\n%s", kod, s, errc)
		}
		// kurulu uygulamanın üzerine (güncelleme): paket adı ana APK'nin manifestinden, merkezden geçip yazılır
		guncel := map[string][]byte{}
		for k, v := range girdi {
			guncel[k] = v
		}
		guncel["base.apk"] = tv.SahteApkPaketli("com.nvidia.geforcenow", "base", sert)
		yolGuncel := filepath.Join(dizin, "GeForce NOW guncel.apkm")
		if err := os.WriteFile(yolGuncel, tv.SahtePaket(guncel), 0o600); err != nil {
			t.Fatal(err)
		}
		if kod, out, errc = o.komut("tv", "kur", "salon", yolGuncel); kod != 0 || !strings.Contains(out, "güncellendi: com.nvidia.geforcenow · Success") {
			t.Fatalf("güncelleme: kod %d\n%s\n%s", kod, out, errc)
		}
		n = len(d.Sunucu.Dosyalar())
		// yanlış imza: 107, televizyona hiçbir şey gitmez
		kod, out, errc = o.komut("tv", "kur", "salon", yol, "--imza", strings.Repeat("ab", 32))
		if kod != 107 || !strings.Contains(errc, "beklenenle tutmuyor (paket "+imza) || strings.Contains(out, "kuruldu") {
			t.Fatalf("yanlış imza: kod %d\n%s\n%s", kod, out, errc)
		}
		// yalnız 64 bit parça: 108
		delete(girdi, "split_config.armeabi_v7a.apk")
		yol64 := filepath.Join(dizin, "yalniz64.xapk")
		if err := os.WriteFile(yol64, tv.SahtePaket(girdi), 0o600); err != nil {
			t.Fatal(err)
		}
		if kod, _, errc = o.komut("tv", "kur", "salon", yol64); kod != 108 || !strings.Contains(errc, "paket bu cihazın işlemcisi için parça içermiyor (cihaz armeabi-v7a, armeabi; pakette arm64_v8a)") {
			t.Fatalf("işlemci: kod %d\n%s", kod, errc)
		}
		if len(d.Sunucu.Dosyalar()) != n {
			t.Fatal("reddedilen paket televizyona gönderildi")
		}
		s3Temiz()
		// kullanım hataları: merkeze gitmeden
		for _, arg := range [][]string{{"tv", "kur", "salon", yol, "--imza", "1234"}, {"tv", "kur", "salon", yol, "--diller", "türkçe"},
			{"tv", "kur", "salon", yol, "--diller", "hepsi,tr"}, {"tv", "ac", "salon", "netflix", "--imza", imza}, {"tv", "kur", "salon", filepath.Join(dizin, "paket.zip")}} {
			if kod, _, errc := o.komut(arg...); kod != 64 {
				t.Fatalf("%v: %d %s", arg, kod, errc)
			}
		}
		// eski ajan (tv_parcali bildirmez): parçalı paket ona gitmez
		eski := o.ajanBaslat("", "Eski Ajan", tvAjanAyari(kart, d.Sunucu.Port(), []net.IP{yerel}), func(a *istemci.Ayar) {
			onceki := a.BilgiDuzenle
			a.BilgiDuzenle = func(b *protokol.Bilgi) {
				onceki(b)
				var l []string
				for _, y := range b.Yetenekler {
					if y != protokol.YetenekTvParcali {
						l = append(l, y)
					}
				}
				b.Yetenekler = l
			}
		})
		defer func() {
			eski.kapatVeBekle()
			o.cevrimiciBekle(eski.kimlik.AjanID, false)
		}()
		if kod, _, errc = o.komut("tv", "ekle", adres, "--uzerinden", "Eski Ajan"); kod != 0 { // kendi ADB anahtarıyla eşleşir
			t.Fatalf("eski ajan eşleşme: kod %d\n%s", kod, errc)
		}
		if kod, _, errc = o.komut("tv", "kur", "salon", yol, "--uzerinden", "Eski Ajan"); kod != 78 || !strings.Contains(errc, "eski ajan sürümü") {
			t.Fatalf("eski ajan: kod %d\n%s", kod, errc)
		}
		// tek APK --imza'sız eski ajana gidebilir; --imza ile gidemez. (Sınamadaki "eski" ajan yeni
		// kodla çalışır, yalnız yeteneği bildirmez: bu yüzden tek APK'da imza yine okunur.)
		tekYol := filepath.Join(dizin, "tek.apk")
		if err := os.WriteFile(tekYol, tv.SahteApk("tek", sert), 0o600); err != nil {
			t.Fatal(err)
		}
		if kod, _, errc = o.komut("tv", "kur", "salon", tekYol, "--uzerinden", "Eski Ajan", "--imza", imza); kod != 78 {
			t.Fatalf("eski ajan --imza: kod %d\n%s", kod, errc)
		}
		if kod, out, errc = o.komut("tv", "kur", "salon", tekYol, "--uzerinden", "Eski Ajan"); kod != 0 || !strings.Contains(out, "imza sertifikası (SHA-256): "+imza) {
			t.Fatalf("eski ajan tek APK: kod %d\n%s\n%s", kod, out, errc)
		}
		// ajan seçilmezse merkez aynı ağdaki yeni ajanı seçer (Eski Ajan ad sırasında önde olsa da)
		if kod, out, errc = o.komut("tv", "kur", "salon", yol, "--json"); kod != 0 || !strings.Contains(out, `"uzerinden_ad": "TV Ajani"`) {
			t.Fatalf("seçim: kod %d\n%s\n%s", kod, out, errc)
		}
		s3Temiz()
		d.Kilitli(func(d *tv.SahteCihaz) {
			if len(d.Bilinmeyen) != 0 {
				t.Fatalf("bilinmeyen komut: %q", d.Bilinmeyen)
			}
		})
	})

	t.Run("seri tutmuyor: işlem yapılmaz", func(t *testing.T) {
		d.Kilitli(func(d *tv.SahteCihaz) { d.Seri = "BASKA-TV" })
		d.Sunucu.KomutlariSil()
		kod, _, errc := o.komut("tv", "tus", "salon", "guc")
		if kod != 100 || !strings.Contains(errc, "başka cihaz") {
			t.Fatalf("kod %d %s", kod, errc)
		}
		for _, k := range d.Sunucu.Komutlar() {
			if k != "shell: "+tv.KomutKimlik {
				t.Fatalf("kimliği tutmayan cihaza komut gitti: %q", k)
			}
		}
		d.Kilitli(func(d *tv.SahteCihaz) { d.Seri = tvSeri })
	})

	t.Run("ajan seçimi: aynı ağdaki ajan; başka ağdakiler yalnız --tara ile arar", func(t *testing.T) {
		ajan.durdur(t)
		o.cevrimiciBekle(ajan.kimlik.AjanID, false)
		// 2026-12-01 (gercek cihaz): televizyonun aginda olmayan ajan kendiliginden
		// denenmez (kendi agini tarayip "bulunamadi" donuyordu): 84 + --tara ipucu.
		kod, _, errc := o.komut("tv", "durum", "salon")
		if kod != 84 || !strings.Contains(errc, "son ağında") || !strings.Contains(errc, "Uzak Ajan") || !strings.Contains(errc, "--tara") {
			t.Fatalf("kod %d %s", kod, errc)
		}
		kod, _, errc = o.komut("tv", "durum", "salon", "--tara")
		if kod != 100 || !strings.Contains(errc, "kendi ağlarında arayacak: Uzak Ajan") {
			t.Fatalf("--tara: kod %d %s", kod, errc)
		}
		uzak.durdur(t)
		o.cevrimiciBekle(uzak.kimlik.AjanID, false)
		if kod, _, errc := o.komut("tv", "durum", "salon"); kod != 84 {
			t.Fatalf("kod %d %s", kod, errc)
		}
		var l []protokol.TvCihazi
		o.tvJSON(&l, "liste")
		if len(l) != 1 || l[0].Ulasilabilir {
			t.Fatalf("çevrimdışıyken ulaşılabilir görünüyor: %+v", l)
		}
	})

	t.Run("sil", func(t *testing.T) {
		kod, out, _ := o.komut("tv", "sil", "salon")
		if kod != 0 || !strings.Contains(out, "Kayıttan silindi: Salon TV") {
			t.Fatalf("%d %s", kod, out)
		}
		var l []protokol.TvCihazi
		if o.tvJSON(&l, "liste"); len(l) != 0 {
			t.Fatal("silinmedi")
		}
	})
}

// Sahibin kararlari (2026-12-01): "televizyona ulasan ajan baksin, ayni
// aginda kim varsa o baksin" ve "tüm yetkili ajanlar onaysız tv'ye
// ulaşabilir". ADB anahtari ajan basinadir: merkez once televizyonda yetkisi
// bilinen ajanlari dener; yetkili ajan ulasamazsa televizyona ulasan
// (anahtari taninmayan) ajanla izin penceresi actirir: kabul edilirse islem
// yapilir, yanitlanmazsa onay_bekleniyor (98) doner ve pencere kabul
// edilince ajan yetkili olur. Televizyonun aginda olmayan ajan denenmez.
// Kapali televizyonda ag taranmaz: ~5 sn'de 110.
func TestTvYetkiliAjanSecimi(t *testing.T) {
	o := yeniOrtam(t, func(a *merkez.Ayar) { a.TvOtoOnayBekle = 700 * time.Millisecond })
	d := sahteTV(t, sahteadb.Ayar{Onay: sahteadb.OnayKabul})
	yerel := net.IPv4(127, 0, 0, 1).To4()
	adres := d.Sunucu.Adres()
	var kapali atomic.Bool
	var taranan atomic.Int32
	ayar := func(mac string) func(*istemci.Ayar) {
		temel := tvAjanAyari(protokol.AgArayuzu{Ad: "sinama", Mac: mac, IP: "127.0.0.1", CIDR: "127.0.0.0/8"}, d.Sunucu.Port(), []net.IP{yerel})
		return func(a *istemci.Ayar) {
			temel(a)
			onceki := a.TvAyar
			a.TvAyar = func(ta *tv.Ayar) {
				onceki(ta)
				ta.TaramaAdaylari = func(*net.IPNet, net.IP) []net.IP { taranan.Add(1); return []net.IP{yerel} }
				ta.Cevirici = func(ctx context.Context, ag, adr string) (net.Conn, error) {
					if kapali.Load() { // televizyon tam kapali: agdan dustu, SYN yanitsiz
						<-ctx.Done()
						return nil, &net.OpError{Op: "dial", Net: ag, Err: ctx.Err()}
					}
					var dd net.Dialer
					return dd.DialContext(ctx, ag, adr)
				}
			}
		}
	}
	// "Ana PC" ad sirasinda once gelir ama televizyonda yetkisiz; SENSEI eslesir.
	// "Uzak Pi" televizyonun aginda degil.
	ana := o.ajanBaslat("", "Ana PC", ayar("02:00:00:00:00:31"))
	sensei := o.ajanBaslat("", "SENSEI", ayar("02:00:00:00:00:32"))
	var uzakTarandi atomic.Int32
	uzak := tvAjanAyari(protokol.AgArayuzu{Ad: "eth0", Mac: "02:00:00:00:00:33", IP: "10.9.9.7", CIDR: "10.9.9.0/24"}, d.Sunucu.Port(), nil)
	o.ajanBaslat("", "Uzak Pi", func(a *istemci.Ayar) {
		uzak(a)
		onceki := a.TvAyar
		a.TvAyar = func(ta *tv.Ayar) {
			onceki(ta)
			ta.TaramaAdaylari = func(*net.IPNet, net.IP) []net.IP { uzakTarandi.Add(1); return nil }
		}
	})
	if kod, out, errc := o.komut("tv", "ekle", adres, "--ad", "Salon TV", "--uzerinden", "SENSEI"); kod != 0 || !strings.Contains(out, "Yetkili ajanlar: SENSEI") {
		t.Fatalf("ekle %d\n%s\n%s", kod, out, errc)
	}
	senseiAnahtari := d.Sunucu.AcikAnahtarlar()[0]
	pencere := d.Sunucu.AnahtarIstekleri()
	yetkililer := func() []string {
		var l []protokol.TvCihazi
		o.tvJSON(&l, "liste")
		var adlar []string
		for _, y := range l[0].YetkiliAjanlar {
			adlar = append(adlar, y.Ad)
		}
		return adlar
	}

	t.Run("iki ajan, biri yetkisiz: yetkili seçilir, pencere açılmaz", func(t *testing.T) {
		kod, out, errc := o.komut("tv", "durum", "salon")
		if kod != 0 || !strings.Contains(out, "SENSEI üzerinden") || strings.Contains(errc, "deneniyor") || d.Sunucu.AnahtarIstekleri() != pencere {
			t.Fatalf("kod %d\n%s\n%s", kod, out, errc)
		}
	})

	sensei.durdur(t)
	o.cevrimiciBekle(sensei.kimlik.AjanID, false)

	t.Run("yetkili çevrimdışı: yetkisiz ajan pencere açar, kabul edilince işlem yapılır ve ajan yetkili olur", func(t *testing.T) {
		taranan.Store(0)
		kod, out, errc := o.komut("tv", "durum", "salon")
		if kod != 0 || !strings.Contains(out, "Ana PC üzerinden") || !strings.Contains(errc, "yetkisi bilinen ajan çevrimiçi değil (yetkili: SENSEI (çevrimdışı))") ||
			!strings.Contains(errc, "Ana PC televizyona yetkilendiriliyor") || !strings.Contains(errc, "işlem yineleniyor") {
			t.Fatalf("kod %d\n%s\n%s", kod, out, errc)
		}
		if d.Sunucu.AnahtarIstekleri() != pencere+1 || taranan.Load() != 0 || uzakTarandi.Load() != 0 || strings.Contains(errc, "Uzak Pi") {
			t.Fatalf("pencere %d, taranan %d, uzak %d\n%s", d.Sunucu.AnahtarIstekleri()-pencere, taranan.Load(), uzakTarandi.Load(), errc)
		}
		if y := strings.Join(yetkililer(), ", "); y != "Ana PC, SENSEI" {
			t.Fatalf("yetkililer: %s", y)
		}
		// Artik yetkili: ikinci istek pencere acmaz.
		if kod, out, errc = o.komut("tv", "durum", "salon"); kod != 0 || !strings.Contains(out, "Ana PC üzerinden") || d.Sunucu.AnahtarIstekleri() != pencere+1 {
			t.Fatalf("kod %d\n%s\n%s", kod, out, errc)
		}
	})

	t.Run("pencere yanıtlanmıyor: 98 + 'her zaman izin ver'; ikinci pencere açılmaz; sonradan kabul edilince yetkili", func(t *testing.T) {
		// Televizyon Ana PC'yi unuttu (yalniz SENSEI'nin anahtari kaldi), pencere yanitlanmiyor.
		d.Sunucu.YetkileriKaldir()
		d.Sunucu.Yetkilendir(senseiAnahtari)
		d.Sunucu.AyarDegistir(func(a *sahteadb.Ayar) { a.Onay = sahteadb.OnayBekle })
		defer d.Sunucu.AyarDegistir(func(a *sahteadb.Ayar) { a.Onay = sahteadb.OnayKabul })
		n := d.Sunucu.AnahtarIstekleri()
		bas := time.Now()
		kod, out, errc := o.komut("tv", "durum", "salon", "--zaman-asimi", "15")
		if kod != 98 || !strings.Contains(errc, "televizyonda çıkan pencerede 'her zaman izin ver' deyin") || !strings.Contains(errc, "Ana PC yetkili ajanlara eklenir") {
			t.Fatalf("kod %d\n%s\n%s", kod, out, errc)
		}
		if sure := time.Since(bas); sure > 10*time.Second {
			t.Fatalf("süre %v", sure)
		}
		bekle(t, 3*time.Second, "izin penceresi açıldı", func() bool { return d.Sunucu.AnahtarIstekleri() == n+1 })
		if y := strings.Join(yetkililer(), ", "); y != "SENSEI" {
			t.Fatalf("tanınmayan ajanın yetkisi düşmedi: %s", y)
		}
		// Pencere acikken yeni istek ikinci pencere acmaz.
		kod, _, errc = o.komut("tv", "durum", "salon")
		if kod != 98 || !strings.Contains(errc, "izin penceresi zaten açık (Ana PC için)") || d.Sunucu.AnahtarIstekleri() != n+1 {
			t.Fatalf("kod %d, pencere %d\n%s", kod, d.Sunucu.AnahtarIstekleri()-n, errc)
		}
		// Sahibi istek dondukten sonra pencerede "her zaman izin ver" dedi:
		// bekleyen eslesme tamamlanir, merkez ajani kendiliginden yetkili yapar.
		l := d.Sunucu.AcikAnahtarlar()
		d.Sunucu.Yetkilendir(l[len(l)-1])
		bekle(t, 5*time.Second, "Ana PC yetkili", func() bool { return strings.Join(yetkililer(), ", ") == "Ana PC, SENSEI" })
		if kod, out, errc = o.komut("tv", "durum", "salon"); kod != 0 || !strings.Contains(out, "Ana PC üzerinden") || d.Sunucu.AnahtarIstekleri() != n+1 {
			t.Fatalf("kod %d\n%s\n%s", kod, out, errc)
		}
		if !strings.Contains(o.merkezGunluk.String(), "tv ajanı yetkilendirildi (televizyonda onaylandı)") {
			t.Fatal("merkez günlüğünde yetkilendirme yok")
		}
	})

	t.Run("elle yetkilendirme yolu kalır: tv ekle <cihaz> --uzerinden", func(t *testing.T) {
		kod, out, errc := o.komut("tv", "ekle", "Salon TV", "--uzerinden", "Ana PC")
		if kod != 0 || !strings.Contains(out, "Yetkilendirildi: Ana PC artık Salon TV") || !strings.Contains(out, "Yetkili ajanlar: Ana PC, SENSEI") ||
			!strings.Contains(errc, "Ana PC yetkilendiriliyor") {
			t.Fatalf("kod %d\n%s\n%s", kod, out, errc)
		}
		var l []protokol.TvCihazi
		o.tvJSON(&l, "liste")
		if len(l) != 1 || len(l[0].YetkiliAjanlar) != 2 || l[0].YetkiliAjanlar[0].Ad != "Ana PC" || !l[0].YetkiliAjanlar[0].Cevrimici || l[0].YetkiliAjanlar[1].Cevrimici {
			t.Fatalf("liste: %+v", l)
		}
		if kod, out, _ := o.komut("tv", "liste"); kod != 0 || !strings.Contains(out, "Ana PC, SENSEI (çevrimdışı)") {
			t.Fatalf("liste metni: %s", out)
		}
	})

	t.Run("yetkili bağlanamıyor: sıradaki yetkiliye geçilir, yetki düşer, pencere açılmaz", func(t *testing.T) {
		sensei.baslat()
		o.cevrimiciBekle(sensei.kimlik.AjanID, true)
		// Televizyon Ana PC'nin yetkisini unuttu (yalniz SENSEI'ninki kaldi).
		d.Sunucu.YetkileriKaldir()
		d.Sunucu.Yetkilendir(senseiAnahtari)
		n := d.Sunucu.AnahtarIstekleri()
		kod, out, errc := o.komut("tv", "durum", "salon")
		if kod != 0 || !strings.Contains(out, "SENSEI üzerinden") || !strings.Contains(errc, "Ana PC: televizyon bu ajanın anahtarını tanımıyor; SENSEI deneniyor") {
			t.Fatalf("kod %d\n%s\n%s", kod, out, errc)
		}
		if y := strings.Join(yetkililer(), ", "); y != "SENSEI" || d.Sunucu.AnahtarIstekleri() != n {
			t.Fatalf("yetki düşmedi ya da pencere açıldı: %s, %d", y, d.Sunucu.AnahtarIstekleri()-n)
		}
	})

	t.Run("kapalı televizyon: taranmaz, 5 sn içinde 110, öbür ajan denenmez", func(t *testing.T) {
		kapali.Store(true)
		defer kapali.Store(false)
		taranan.Store(0)
		bas := time.Now()
		kod, out, errc := o.komut("tv", "durum", "salon")
		if sure := time.Since(bas); kod != 110 || sure > 5*time.Second || !strings.Contains(errc, "kapalı ya da ağda değil") || strings.Contains(errc, "deneniyor") || taranan.Load() != 0 {
			t.Fatalf("kod %d, %v, taranan %d\n%s\n%s", kod, sure, taranan.Load(), out, errc)
		}
		// --tara: açıkça istenince ağ taranır (cihaz bulunamaz: 100)
		if kod, _, errc = o.komut("tv", "durum", "salon", "--tara"); kod != 100 || taranan.Load() == 0 {
			t.Fatalf("--tara: kod %d, taranan %d\n%s", kod, taranan.Load(), errc)
		}
	})

	// Bir kez --uzerinden "Ana PC" denince
	// sonraki varsayilan istekler Ana PC'ye gidiyor, tv liste'de son ajan Ana
	// PC oluyordu.
	t.Run("açık --uzerinden seçimi varsayılanı ve son ajanı değiştirmez", func(t *testing.T) {
		// Televizyon yalniz SENSEI'yi taniyor (onceki alt sinama); acikca
		// secilen Ana PC izin penceresiyle yetkilendirilir ama sona eklenir.
		kod, out, errc := o.komut("tv", "durum", "salon", "--uzerinden", "Ana PC")
		if kod != 0 || !strings.Contains(out, "Ana PC üzerinden") {
			t.Fatalf("kod %d\n%s\n%s", kod, out, errc)
		}
		if kod, out, errc = o.komut("tv", "durum", "salon", "--uzerinden", "Ana PC"); kod != 0 || !strings.Contains(out, "Ana PC üzerinden") {
			t.Fatalf("kod %d\n%s\n%s", kod, out, errc)
		}
		if y := strings.Join(yetkililer(), ", "); y != "SENSEI, Ana PC" {
			t.Fatalf("yetkililer: %s", y)
		}
		var l []protokol.TvCihazi
		if o.tvJSON(&l, "liste"); len(l) != 1 || l[0].SonAjanAd != "SENSEI" {
			t.Fatalf("son ajan: %+v", l)
		}
		if kod, out, errc = o.komut("tv", "durum", "salon"); kod != 0 || !strings.Contains(out, "SENSEI üzerinden") {
			t.Fatalf("varsayılan: kod %d\n%s\n%s", kod, out, errc)
		}
		// Varsayilani elle secmenin yolu: tv ekle <cihaz> --uzerinden (zaten
		// yetkili: pencere acilmaz) ajani one alir.
		n := d.Sunucu.AnahtarIstekleri()
		if kod, out, errc = o.komut("tv", "ekle", "Salon TV", "--uzerinden", "Ana PC"); kod != 0 || d.Sunucu.AnahtarIstekleri() != n {
			t.Fatalf("ekle: kod %d, pencere %d\n%s\n%s", kod, d.Sunucu.AnahtarIstekleri()-n, out, errc)
		}
		if y := strings.Join(yetkililer(), ", "); y != "Ana PC, SENSEI" {
			t.Fatalf("ekle sonrası yetkililer: %s", y)
		}
		if kod, out, errc = o.komut("tv", "durum", "salon"); kod != 0 || !strings.Contains(out, "Ana PC üzerinden") {
			t.Fatalf("ekle sonrası varsayılan: kod %d\n%s\n%s", kod, out, errc)
		}
	})

	// Televizyonun aginda olmayan ajan
	// --uzerinden ile secilince kendi agini taradi, 6,7 sn sonra "ağda
	// bulunamadı" (100) dondu.
	t.Run("televizyonun ağında olmayan seçili ajan: taranmadan hızlı ret, --tara ile arar", func(t *testing.T) {
		uzakTarandi.Store(0)
		bas := time.Now()
		kod, out, errc := o.komut("tv", "durum", "salon", "--uzerinden", "Uzak Pi")
		if sure := time.Since(bas); kod != 84 || sure > 3*time.Second || uzakTarandi.Load() != 0 ||
			!strings.Contains(errc, "Uzak Pi televizyonun ağında") || !strings.Contains(errc, "ağ taranmadı") ||
			!strings.Contains(errc, "televizyonun ağındaki ajanlar: Ana PC, SENSEI") || !strings.Contains(errc, "ajan televizyonun ağında değil") {
			t.Fatalf("kod %d, %v, taranan %d\n%s\n%s", kod, sure, uzakTarandi.Load(), out, errc)
		}
		if kod, _, errc = o.komut("tv", "durum", "salon", "--uzerinden", "Uzak Pi", "--tara"); kod != 100 || uzakTarandi.Load() == 0 {
			t.Fatalf("--tara: kod %d, taranan %d\n%s", kod, uzakTarandi.Load(), errc)
		}
	})
	_ = ana
}
