package tv

import (
	"archive/zip"
	"bytes"
	"encoding/binary"
	"fmt"
	"image"
	"image/color"
	"image/png"
	"net/url"
	"sort"
	"strconv"
	"strings"
	"sync"

	"github.com/ubden/maestro/ajan/adb/sahteadb"
)

// SahteCihaz, sinamalar icin sahte bir Fire TV'dir: sahteadb sunucusu ve bu
// paketin gonderdigi (komutlar.go) komutlara yanit veren durum makinesi.
// Tanimadigi her komutu Bilinmeyen'e yazar ve 127 doner (sinamalar genel
// kabuk gecidi olmadigini bununla da denetler). Uretimde kullanilmaz.
type SahteCihaz struct {
	Sunucu *sahteadb.Sunucu

	mu          sync.Mutex
	Seri        string
	Model       string
	Uretici     string
	Urun        string
	Android     string
	FireOS      string
	Ad          string
	Macler      map[string]string // arayuz -> MAC
	Guc         string            // Awake | Asleep | Dozing
	OnPlan      string
	Etkinlik    string   // on plandaki etkinlik (bossa OnPlan + ".Ana")
	Paketler    []string // sonradan kurulanlar
	Sistem      []string // sistem paketleri
	Ses         int
	SesEnCok    int
	SesYok      bool                // cmd media_session desteklenmiyor
	AyarlarYok  bool                // ayarlar niyeti acilamaz
	SesGetBos   bool                // --get hicbir sey yazmaz (Fire OS 8.1); ses dumpsys audio'dan okunur
	PNG         []byte              // bossa screencap 0 bayt doner (korumali icerik)
	YeniPaket   string              // kur: kurulunca eklenecek paket
	KurYaniti   string              // bossa "Success" (pm install ve install-commit)
	Abiler      string              // ro.product.cpu.abilist ("armeabi-v7a,armeabi")
	Sdk         int                 // ro.build.version.sdk
	Yerel       string              // persist.sys.locale ("tr-TR")
	Yogunluk    int                 // wm density (0: hicbir sey yazmaz)
	ParcaYaniti string              // doluysa install-write bu satirla basarisiz olur
	Oturumlar   [][]string          // basarili install-commit'lerin parca adlari (yazilma sirasiyla)
	Iptaller    []int64             // install-abandon edilen oturumlar
	Tarayici    string              // her http/https adresini acan paket (Silk)
	Isleyiciler map[string][]string // makine adi -> adresi acabilen uygulamalar (paketsiz VIEW'de iki ya da daha cok kurulu aday: "Bununla ac")
	Oynatma     string              // KomutOynatma'nin ciktisi (bos: medya oturumu yok)
	Klavye      bool                // ekran klavyesi acik (mInputShown)
	Basilanlar  []int
	Acilanlar   []string
	Durdurulan  []string
	Baglantilar []string
	Yoneltilen  []string // Baglantilar'la ayni sirada -p ile verilen paket ("": paketsiz)
	Yazilanlar  []string // yalniz sinama (gercek ajan metni hicbir yere yazmaz)
	Kurulanlar  []string
	Silinenler  []string
	Kaldirilan  []string
	Bilinmeyen  []string

	oturumlar map[int64][]sahteParca // acik kurulum oturumlari
	sonOturum int64
}

// SahteBaslat, sahte Fire TV'yi 127.0.0.1'de baslatir.
func SahteBaslat(seri string, ayar sahteadb.Ayar) (*SahteCihaz, error) {
	d := &SahteCihaz{
		Seri: seri, Model: "AFTKA002", Uretici: "Xiaomi", Urun: "kara", Android: "11", FireOS: "Fire OS 8.1.8.0 (PS8180/4567)",
		Ad: "Salon Fire TV", Macler: map[string]string{"wlan0": "aa:bb:cc:00:11:22", "eth0": "aa:bb:cc:00:11:23"},
		Guc: "Awake", OnPlan: "com.amazon.tv.launcher", Paketler: []string{"com.netflix.ninja", "com.amazon.firetv.youtube", "org.xbmc.kodi"},
		Sistem: []string{"android", "com.amazon.tv.launcher", "com.amazon.tv.settings.v2", "com.amazon.cloud9"}, Ses: 7, SesEnCok: 15, YeniPaket: "com.ornek.yeni",
		Tarayici: "com.amazon.cloud9", Abiler: "armeabi-v7a,armeabi", Sdk: 30, Yerel: "tr-TR", Yogunluk: 320,
		oturumlar: map[int64][]sahteParca{}, sonOturum: 531217092,
		Isleyiciler: map[string][]string{
			"www.youtube.com": {"com.amazon.firetv.youtube"}, "youtube.com": {"com.amazon.firetv.youtube"}, "youtu.be": {"com.amazon.firetv.youtube"},
			"www.netflix.com": {"com.netflix.ninja"}, "watch.amazon.com": {"com.amazon.firebat"}, "app.primevideo.com": {"com.amazon.firebat"},
			"www.disneyplus.com": {"com.disney.disneyplus"}, "disneyplus.com": {"com.disney.disneyplus"},
		},
	}
	d.PNG = SahtePNG(320, 180)
	ayar.Isleyici = d.isle
	s, err := sahteadb.Baslat(ayar)
	if err != nil {
		return nil, err
	}
	d.Sunucu = s
	return d, nil
}

// SahtePNG, desenli bir PNG uretir.
func SahtePNG(g, y int) []byte {
	img := image.NewNRGBA(image.Rect(0, 0, g, y))
	for j := 0; j < y; j++ {
		for i := 0; i < g; i++ {
			img.Set(i, j, color.NRGBA{R: byte(i), G: byte(j), B: byte(i ^ j), A: 255})
		}
	}
	var b bytes.Buffer
	_ = png.Encode(&b, img)
	return b.Bytes()
}

// sahteParca, sahte kurulum oturumuna yazilmis parcadir.
type sahteParca struct {
	ad  string
	apk bool // icerik zip imzasiyla basliyor
}

// --- sinama paketleri (APK ve parcali paket) ---

// onekli, degeri uint32 (kucuk uclu) uzunluk onekiyle yazar.
func onekli(b []byte) []byte {
	return append(binary.LittleEndian.AppendUint32(nil, uint32(len(b))), b...)
}

// imzaCifti, APK Signing Block'un bir kimlik-deger ciftidir.
type imzaCifti struct {
	kimlik uint32
	deger  []byte
}

// imzaBloguKur, ciftlerden APK Signing Block'u kurar (boyut, ciftler, boyut, sihir).
func imzaBloguKur(ciftler ...imzaCifti) []byte {
	var govde []byte
	for _, c := range ciftler {
		govde = binary.LittleEndian.AppendUint64(govde, uint64(4+len(c.deger)))
		govde = binary.LittleEndian.AppendUint32(govde, c.kimlik)
		govde = append(govde, c.deger...)
	}
	n := uint64(len(govde) + 24)
	b := binary.LittleEndian.AppendUint64(nil, n)
	b = append(b, govde...)
	b = binary.LittleEndian.AppendUint64(b, n)
	return append(b, imzaBlokSihri...)
}

// sahteImzaci, v2 ya da v3 imzacisidir: imzali veri (ozetler, sertifikalar,
// [v3: en az/en cok SDK], ek ozellikler), [v3: SDK araligi], imzalar, acik
// anahtar. Ozet, imza ve anahtar anlamsizdir (kriptografik olarak gecersiz).
func sahteImzaci(v3 bool, sertifika []byte) []byte {
	le := binary.LittleEndian
	ozet := onekli(append(le.AppendUint32(nil, 0x0103), onekli([]byte("sahte-ozet"))...))
	veri := append(onekli(ozet), onekli(onekli(sertifika))...)
	if v3 {
		veri = le.AppendUint32(le.AppendUint32(veri, 24), 0x7fffffff)
	}
	veri = append(veri, onekli(nil)...)
	imzaci := onekli(veri)
	if v3 {
		imzaci = le.AppendUint32(le.AppendUint32(imzaci, 24), 0x7fffffff)
	}
	imzaci = append(imzaci, onekli(onekli(append(le.AppendUint32(nil, 0x0103), onekli([]byte("sahte-imza"))...)))...)
	return append(imzaci, onekli([]byte("sahte-acik-anahtar"))...)
}

// imzacilarDegeri, her sertifika icin bir imzacisi olan v2/v3 blogu degeridir.
func imzacilarDegeri(v3 bool, sertifikalar ...[]byte) []byte {
	var l []byte
	for _, s := range sertifikalar {
		l = append(l, onekli(sahteImzaci(v3, s))...)
	}
	return onekli(l)
}

// imzaBloguEkle, blogu zip'in merkez dizininin hemen onune ekler ve EOCD'deki
// merkez dizin ofsetini duzeltir (apksigner'in yerlesimi).
func imzaBloguEkle(z, blok []byte) []byte {
	son, err := zipSonuBul(bytes.NewReader(z), int64(len(z)))
	if err != nil {
		panic(err)
	}
	c := make([]byte, 0, len(z)+len(blok))
	c = append(append(append(c, z[:son.cdOfset]...), blok...), z[son.cdOfset:]...)
	binary.LittleEndian.PutUint32(c[son.konum+int64(len(blok))+16:], uint32(son.cdOfset+int64(len(blok))))
	return c
}

// sahteZip, girdilerden (ad sirasiyla, sikistirilmis) zip uretir.
func sahteZip(girdiler map[string][]byte) []byte {
	var adlar []string
	for k := range girdiler {
		adlar = append(adlar, k)
	}
	sort.Strings(adlar)
	var b bytes.Buffer
	w := zip.NewWriter(&b)
	for _, ad := range adlar {
		f, err := w.Create(ad)
		if err != nil {
			panic(err)
		}
		_, _ = f.Write(girdiler[ad])
	}
	if err := w.Close(); err != nil {
		panic(err)
	}
	return b.Bytes()
}

// SahteApk, sinamalar icin imzali-benzeri bir APK uretir: kokte
// AndroidManifest.xml olan bir zip ve merkez dizinin hemen onunde v2 + v3
// imza blogu (imzacinin sertifikasi verilen DER baytlari; ozeti
// sha256(sertifika)). Imza kriptografik olarak gecersizdir. sertifika nil ise
// blok eklenmez (yalniz v1 imzali APK gibi).
func SahteApk(icerik string, sertifika []byte) []byte {
	return sahteApkManifestli([]byte("sahte-manifest "+icerik), icerik, sertifika)
}

// SahteApkPaketli, SahteApk gibidir ama AndroidManifest.xml'i paket adini
// tasiyan ikili XML'dir (aapt2 bicimi: UTF-8 dizgi havuzu).
func SahteApkPaketli(paket, icerik string, sertifika []byte) []byte {
	return sahteApkManifestli(SahteManifest(paket, true, true), icerik, sertifika)
}

func sahteApkManifestli(manifest []byte, icerik string, sertifika []byte) []byte {
	z := sahteZip(map[string][]byte{"AndroidManifest.xml": manifest, "classes.dex": bytes.Repeat([]byte("dex-"+icerik), 64)})
	if sertifika == nil {
		return z
	}
	return imzaBloguEkle(z, imzaBloguKur(imzaCifti{imzaKimlikV2, imzacilarDegeri(false, sertifika)}, imzaCifti{imzaKimlikV3, imzacilarDegeri(true, sertifika)}))
}

// axmlParca, AXML parcasi kurar: tur, baslik boyu (8 + ek), toplam boy, ek
// baslik alanlari, govde.
func axmlParca(tur uint16, ek, govde []byte) []byte {
	le := binary.LittleEndian
	hb := 8 + len(ek)
	b := le.AppendUint32(le.AppendUint16(le.AppendUint16(nil, tur), uint16(hb)), uint32(hb+len(govde)))
	return append(append(b, ek...), govde...)
}

// SahteManifest, ikili (AXML) AndroidManifest.xml uretir: <manifest
// xmlns:android=... android:versionCode="1" package="paket"/>. utf8: dizgi
// havuzu UTF-8 (aapt2) ya da UTF-16 (eski aapt); hamDeger: package'in ham
// deger dizgisi de yazilir (yoksa yalniz TYPE_STRING tipli deger).
func SahteManifest(paket string, utf8 bool, hamDeger bool) []byte {
	le := binary.LittleEndian
	dizgiler := []string{"versionCode", "package", "manifest", paket, "android", "http://schemas.android.com/apk/res/android"}
	var ofsetler, veri []byte
	for _, s := range dizgiler {
		ofsetler = le.AppendUint32(ofsetler, uint32(len(veri)))
		if utf8 {
			// uzunluklar 1 bayt (sinama dizgileri 128'den kisa)
			veri = append(append(veri, byte(len(s)), byte(len(s))), s...)
			veri = append(veri, 0)
		} else {
			veri = le.AppendUint16(veri, uint16(len(s)))
			for _, r := range s {
				veri = le.AppendUint16(veri, uint16(r))
			}
			veri = le.AppendUint16(veri, 0)
		}
	}
	for len(veri)%4 != 0 {
		veri = append(veri, 0)
	}
	bayrak := uint32(0)
	if utf8 {
		bayrak = 1 << 8
	}
	ek := le.AppendUint32(le.AppendUint32(le.AppendUint32(le.AppendUint32(le.AppendUint32(nil, uint32(len(dizgiler))), 0), bayrak), uint32(28+len(ofsetler))), 0)
	havuz := axmlParca(0x0001, ek, append(ofsetler, veri...))
	kimlikler := axmlParca(0x0180, nil, le.AppendUint32(nil, 0x0101021b)) // android:versionCode
	dugum := func(tur uint16, govde []byte) []byte {
		return axmlParca(tur, le.AppendUint32(le.AppendUint32(nil, 1), 0xffffffff), govde) // satir no, yorum yok
	}
	adAlani := le.AppendUint32(le.AppendUint32(nil, 4), 5)
	oznitelik := func(ns, ad, ham uint32, tip byte, deger uint32) []byte {
		b := le.AppendUint32(le.AppendUint32(le.AppendUint32(nil, ns), ad), ham)
		b = append(le.AppendUint16(b, 8), 0, tip)
		return le.AppendUint32(b, deger)
	}
	ham := uint32(0xffffffff)
	if hamDeger {
		ham = 3
	}
	ogeBasi := le.AppendUint32(le.AppendUint32(nil, 0xffffffff), 2)                 // ad alani yok, "manifest"
	ogeBasi = le.AppendUint16(le.AppendUint16(le.AppendUint16(ogeBasi, 20), 20), 2) // oznitelik basi, boyu, sayisi
	ogeBasi = le.AppendUint16(le.AppendUint16(le.AppendUint16(ogeBasi, 0), 0), 0)   // id, class, style
	ogeBasi = append(ogeBasi, oznitelik(5, 0, 0xffffffff, 0x10, 1)...)              // android:versionCode="1"
	ogeBasi = append(ogeBasi, oznitelik(0xffffffff, 1, ham, 0x03, 3)...)            // package="paket"
	ogeSonu := le.AppendUint32(le.AppendUint32(nil, 0xffffffff), 2)
	govde := append(append([]byte(nil), havuz...), kimlikler...)
	govde = append(govde, dugum(0x0100, adAlani)...)
	govde = append(govde, dugum(0x0102, ogeBasi)...)
	govde = append(govde, dugum(0x0103, ogeSonu)...)
	govde = append(govde, dugum(0x0101, adAlani)...)
	return axmlParca(0x0003, nil, govde)
}

// SahtePaket, sinamalar icin parcali paket (.apkm/.xapk benzeri zip) uretir.
func SahtePaket(girdiler map[string][]byte) []byte { return sahteZip(girdiler) }

// Kilitli, sahte cihazin durumunu kilit altinda okumak/degistirmek icindir.
func (d *SahteCihaz) Kilitli(f func(d *SahteCihaz)) {
	d.mu.Lock()
	defer d.mu.Unlock()
	f(d)
}

// tekTirnakCoz, '...' (icinde '\” olabilir) bicimini cozer.
func tekTirnakCoz(s string) (string, bool) {
	s = strings.TrimSpace(s)
	if len(s) < 2 || s[0] != '\'' || s[len(s)-1] != '\'' {
		return "", false
	}
	return strings.ReplaceAll(s[1:len(s)-1], `'\''`, "'"), true
}

func (d *SahteCihaz) kurulu(p string) bool {
	for _, x := range append(append([]string(nil), d.Paketler...), d.Sistem...) {
		if x == p {
			return true
		}
	}
	return false
}

// odakSatiri, dumpsys window'un on plan satiridir.
func (d *SahteCihaz) odakSatiri() string {
	e := d.Etkinlik
	if e == "" {
		e = d.OnPlan + ".Ana"
	}
	return fmt.Sprintf("  mCurrentFocus=Window{4b1 u0 %s/%s}", d.OnPlan, e)
}

// baglantiAc, VIEW niyetini isler: paket verildiyse yalniz o (adresi
// acabiliyorsa), verilmediyse kurulu adaylar; birden coksa "Bununla ac".
func (d *SahteCihaz) baglantiAc(u, p string) sahteadb.Yanit {
	d.Baglantilar = append(d.Baglantilar, u)
	d.Yoneltilen = append(d.Yoneltilen, p)
	makine := ""
	if x, err := url.Parse(u); err == nil {
		makine = strings.ToLower(x.Hostname())
	}
	var adaylar []string
	for _, a := range d.Isleyiciler[makine] {
		if d.kurulu(a) {
			adaylar = append(adaylar, a)
		}
	}
	if d.Tarayici != "" && d.kurulu(d.Tarayici) {
		adaylar = append(adaylar, d.Tarayici)
	}
	niyet := "Intent { act=android.intent.action.VIEW dat=" + u
	if p != "" {
		niyet += " pkg=" + p
	}
	niyet += " }"
	if p != "" {
		acar := false
		for _, a := range adaylar {
			acar = acar || a == p
		}
		if !acar {
			adaylar = nil
		} else {
			adaylar = []string{p}
		}
	}
	switch len(adaylar) {
	case 0:
		// Gercek am'in cikis kodu surume gore 0 ya da 255'tir; ajan once metne bakar.
		return sahteadb.Yanit{Cikis: "Starting: " + niyet + "\nError: Activity not started, unable to resolve " + niyet + "\n", Kod: 255}
	case 1:
		d.OnPlan, d.Etkinlik = adaylar[0], ""
	default:
		d.OnPlan, d.Etkinlik = "android", "com.android.internal.app.ResolverActivity"
	}
	return sahteadb.Yanit{Cikis: "Starting: " + niyet + "\n"}
}

func (d *SahteCihaz) isle(servis, komut string) sahteadb.Yanit {
	d.mu.Lock()
	defer d.mu.Unlock()
	bilinmeyen := func() sahteadb.Yanit {
		d.Bilinmeyen = append(d.Bilinmeyen, servis+": "+komut)
		return sahteadb.Yanit{Hata: "/system/bin/sh: bilinmeyen komut\n", Kod: 127}
	}
	if servis == "exec" {
		if komut == KomutEkran {
			return sahteadb.Yanit{Ham: append([]byte(nil), d.PNG...)}
		}
		return bilinmeyen()
	}
	if servis != "shell" {
		return bilinmeyen()
	}
	switch komut {
	case KomutKimlik:
		var b strings.Builder
		for _, kv := range [][2]string{{"ro.serialno", d.Seri}, {"ro.boot.serialno", d.Seri}, {"ro.product.model", d.Model}, {"ro.product.manufacturer", d.Uretici},
			{"ro.product.name", d.Urun}, {"ro.build.version.release", d.Android}, {"ro.build.version.name", d.FireOS}, {"ro.build.version.fireos", ""}} {
			fmt.Fprintf(&b, "%s=%s\n", kv[0], kv[1])
		}
		var adlar []string
		for k := range d.Macler {
			adlar = append(adlar, k)
		}
		sort.Strings(adlar)
		for _, k := range adlar {
			fmt.Fprintf(&b, "mac.%s=%s\n", k, d.Macler[k])
		}
		return sahteadb.Yanit{Cikis: b.String()}
	case KomutCihazAdi:
		return sahteadb.Yanit{Cikis: d.Ad + "\n"}
	case KomutDurum:
		return sahteadb.Yanit{Cikis: fmt.Sprintf("guc=mWakefulness=%s\nodak=%s\n", d.Guc, d.odakSatiri())}
	case KomutOdak:
		return sahteadb.Yanit{Cikis: d.odakSatiri() + "\n"}
	case KomutOynatma:
		return sahteadb.Yanit{Cikis: d.Oynatma}
	case KomutKlavye:
		return sahteadb.Yanit{Cikis: fmt.Sprintf("mInputShown=%v\n", d.Klavye)}
	case KomutSesOku:
		if d.SesYok {
			return sahteadb.Yanit{Hata: "cmd: Can't find service: media_session\n", Kod: 20}
		}
		if d.SesGetBos {
			return sahteadb.Yanit{}
		}
		return sahteadb.Yanit{Cikis: fmt.Sprintf("[V] will control stream=3\nvolume is %d in range [0..%d]\n", d.Ses, d.SesEnCok)}
	case KomutSesOkuYedek:
		if d.SesYok {
			return sahteadb.Yanit{Kod: 1}
		}
		return sahteadb.Yanit{Cikis: fmt.Sprintf("- STREAM_MUSIC:\n   Muted: false\n   Muted Internally: false\n   Min: 0\n   Max: %d\n   streamVolume:%d\n", d.SesEnCok, d.Ses)}
	case KomutCihazOzellikleri:
		var b strings.Builder
		abi, _, _ := strings.Cut(d.Abiler, ",")
		for _, kv := range [][2]string{{"ro.product.cpu.abilist", d.Abiler}, {"ro.product.cpu.abi", abi}, {"ro.build.version.sdk", strconv.Itoa(d.Sdk)},
			{"persist.sys.locale", d.Yerel}, {"ro.product.locale", "en-US"}, {"persist.sys.language", ""}} {
			fmt.Fprintf(&b, "%s=%s\n", kv[0], kv[1])
		}
		if d.Yogunluk > 0 {
			fmt.Fprintf(&b, "Physical density: %d\n", d.Yogunluk)
		}
		return sahteadb.Yanit{Cikis: b.String()}
	case KomutOturumAc:
		d.sonOturum++
		d.oturumlar[d.sonOturum] = nil
		return sahteadb.Yanit{Cikis: fmt.Sprintf("Success: created install session [%d]\n", d.sonOturum)}
	case KomutUygulamalar(false), KomutUygulamalar(true):
		l := append([]string(nil), d.Paketler...)
		if komut == KomutUygulamalar(true) {
			l = append(l, d.Sistem...)
		}
		var b strings.Builder
		for _, p := range l {
			b.WriteString("package:" + p + "\n")
		}
		return sahteadb.Yanit{Cikis: b.String()}
	}
	if strings.Contains(komut, " && ") || strings.HasPrefix(komut, "input text ") {
		return d.yaz(komut, bilinmeyen)
	}
	if v, ok := strings.CutPrefix(komut, "input keyevent "); ok {
		var kodlar []int
		for _, f := range strings.Fields(v) {
			n, err := strconv.Atoi(f)
			if err != nil {
				return bilinmeyen()
			}
			kodlar = append(kodlar, n)
		}
		for _, k := range kodlar {
			switch k {
			case 24:
				d.Ses = min(d.SesEnCok, d.Ses+1)
			case 25:
				d.Ses = max(0, d.Ses-1)
			case 223:
				d.Guc = "Asleep"
			case 224:
				d.Guc = "Awake"
			}
		}
		d.Basilanlar = append(d.Basilanlar, kodlar...)
		return sahteadb.Yanit{}
	}
	if v, ok := strings.CutPrefix(komut, "pm path "); ok {
		p, ok := tekTirnakCoz(v)
		if !ok {
			return bilinmeyen()
		}
		if d.kurulu(p) {
			return sahteadb.Yanit{Cikis: "package:/data/app/" + p + "-1/base.apk\n"}
		}
		return sahteadb.Yanit{Kod: 1}
	}
	if v, ok := strings.CutPrefix(komut, "monkey -p "); ok {
		pq, kalan, _ := strings.Cut(v, " -c android.intent.category.")
		p, ok := tekTirnakCoz(pq)
		if !ok || (kalan != "LAUNCHER 1" && kalan != "LEANBACK_LAUNCHER 1") {
			return bilinmeyen()
		}
		if !d.kurulu(p) || p == "com.amazon.tv.settings.v2" { // ayar paketinin baslaticisi yok (gercek Fire OS 8 gibi)
			return sahteadb.Yanit{Cikis: "** No activities found to run, monkey aborted.\n", Kod: 251}
		}
		d.Acilanlar = append(d.Acilanlar, p)
		d.OnPlan, d.Etkinlik = p, ""
		return sahteadb.Yanit{Cikis: "  bash arg: -p\nEvents injected: 1\n## Network stats: elapsed time=12ms\n"}
	}
	if komut == KomutAyarlar {
		if d.AyarlarYok {
			return sahteadb.Yanit{Cikis: "Starting: Intent { act=android.settings.SETTINGS }\nError: Activity not started, unable to resolve Intent { act=android.settings.SETTINGS flg=0x10000000 }\n"}
		}
		d.OnPlan, d.Etkinlik = "com.amazon.tv.settings.v2", ""
		return sahteadb.Yanit{Cikis: "Starting: Intent { act=android.settings.SETTINGS }\n"}
	}
	if v, ok := strings.CutPrefix(komut, "am force-stop "); ok {
		p, ok := tekTirnakCoz(v)
		if !ok {
			return bilinmeyen()
		}
		d.Durdurulan = append(d.Durdurulan, p)
		return sahteadb.Yanit{}
	}
	if v, ok := strings.CutPrefix(komut, "am start -a android.intent.action.VIEW -d "); ok {
		uq, pq, paketli := strings.Cut(v, " -p ")
		u, ok := tekTirnakCoz(uq)
		if !ok {
			return bilinmeyen()
		}
		p := ""
		if paketli {
			if p, ok = tekTirnakCoz(pq); !ok || !PaketGecerli(p) {
				return bilinmeyen()
			}
		}
		return d.baglantiAc(u, p)
	}
	if v, ok := strings.CutPrefix(komut, "cmd media_session volume --stream 3 --set "); ok {
		n, err := strconv.Atoi(v)
		if err != nil || d.SesYok {
			return bilinmeyen()
		}
		d.Ses = min(max(n, 0), d.SesEnCok)
		return sahteadb.Yanit{}
	}
	if v, ok := strings.CutPrefix(komut, "pm install -r "); ok {
		y, ok := tekTirnakCoz(v)
		if !ok || !uzakApkDeseni.MatchString(y) {
			return bilinmeyen()
		}
		d.Kurulanlar = append(d.Kurulanlar, y)
		icerik, var_ := d.Sunucu.Dosyalar()[y]
		if !var_ || !bytes.HasPrefix(icerik, []byte("PK\x03\x04")) {
			return sahteadb.Yanit{Cikis: "Failure [INSTALL_PARSE_FAILED_NOT_APK: Failed to parse]\n", Kod: 1}
		}
		if d.KurYaniti != "" && !strings.HasPrefix(d.KurYaniti, "Success") {
			return sahteadb.Yanit{Cikis: d.KurYaniti + "\n", Kod: 1}
		}
		if d.YeniPaket != "" && !d.kurulu(d.YeniPaket) {
			d.Paketler = append(d.Paketler, d.YeniPaket)
		}
		return sahteadb.Yanit{Cikis: "Performing Streamed Install\nSuccess\n"}
	}
	if v, ok := strings.CutPrefix(komut, "pm install-"); ok {
		return d.oturum(v, bilinmeyen)
	}
	if v, ok := strings.CutPrefix(komut, "rm -f "); ok {
		y, ok := tekTirnakCoz(v)
		if !ok || !uzakApkDeseni.MatchString(y) {
			return bilinmeyen()
		}
		d.Silinenler = append(d.Silinenler, y)
		return sahteadb.Yanit{}
	}
	if v, ok := strings.CutPrefix(komut, "pm uninstall "); ok {
		p, ok := tekTirnakCoz(v)
		if !ok {
			return bilinmeyen()
		}
		for i, x := range d.Paketler {
			if x == p {
				d.Paketler = append(d.Paketler[:i], d.Paketler[i+1:]...)
				d.Kaldirilan = append(d.Kaldirilan, p)
				return sahteadb.Yanit{Cikis: "Success\n"}
			}
		}
		return sahteadb.Yanit{Cikis: "Failure [DELETE_FAILED_INTERNAL_ERROR]\n", Kod: 1}
	}
	return bilinmeyen()
}

// oturum, parcali kurulum oturumunun komutlarini isler ("pm install-" sonrasi):
// write <no> '<ad>' '<yol>', commit <no>, abandon <no>. Gercek pm gibi
// yazmada dosyayi okur (cihazda yoksa hata), commit'te parcalarin APK (zip)
// oldugunu denetler.
func (d *SahteCihaz) oturum(v string, bilinmeyen func() sahteadb.Yanit) sahteadb.Yanit {
	alt, kalan, _ := strings.Cut(v, " ")
	noS, kalan, _ := strings.Cut(kalan, " ")
	no, err := strconv.ParseInt(noS, 10, 64)
	if err != nil || strconv.FormatInt(no, 10) != noS {
		return bilinmeyen()
	}
	parcalar, acik := d.oturumlar[no]
	yok := sahteadb.Yanit{Hata: fmt.Sprintf("Exception occurred while executing '%s':\njava.lang.SecurityException: Caller has no access to session %d\n", alt, no), Kod: 255}
	switch alt {
	case "write":
		f := strings.Fields(kalan)
		if len(f) != 2 {
			return bilinmeyen()
		}
		ad, ok1 := tekTirnakCoz(f[0])
		yol, ok2 := tekTirnakCoz(f[1])
		if !ok1 || !ok2 || !ParcaAdiGecerli(ad) || !uzakApkDeseni.MatchString(yol) {
			return bilinmeyen()
		}
		if !acik {
			return yok
		}
		icerik, var_ := d.Sunucu.Dosyalar()[yol]
		if !var_ {
			return sahteadb.Yanit{Hata: "Error: Unable to open file: " + yol + "\n", Kod: 1}
		}
		if d.ParcaYaniti != "" {
			return sahteadb.Yanit{Cikis: d.ParcaYaniti + "\n", Kod: 1}
		}
		d.oturumlar[no] = append(parcalar, sahteParca{ad: ad, apk: bytes.HasPrefix(icerik, []byte("PK\x03\x04"))})
		return sahteadb.Yanit{Cikis: fmt.Sprintf("Success: streamed %d bytes\n", len(icerik))}
	case "commit", "abandon":
		if kalan != "" {
			return bilinmeyen()
		}
		if !acik {
			return yok
		}
		delete(d.oturumlar, no)
		if alt == "abandon" {
			d.Iptaller = append(d.Iptaller, no)
			return sahteadb.Yanit{Cikis: "Success\n"}
		}
		if len(parcalar) == 0 {
			return sahteadb.Yanit{Cikis: "Failure [INSTALL_FAILED_INVALID_APK: No packages staged]\n", Kod: 1}
		}
		var adlar []string
		for _, p := range parcalar {
			if !p.apk {
				return sahteadb.Yanit{Cikis: "Failure [INSTALL_PARSE_FAILED_NOT_APK: Failed to parse " + p.ad + "]\n", Kod: 1}
			}
			adlar = append(adlar, p.ad)
		}
		if d.KurYaniti != "" && !strings.HasPrefix(d.KurYaniti, "Success") {
			return sahteadb.Yanit{Cikis: d.KurYaniti + "\n", Kod: 1}
		}
		d.Oturumlar = append(d.Oturumlar, adlar)
		if d.YeniPaket != "" && !d.kurulu(d.YeniPaket) {
			d.Paketler = append(d.Paketler, d.YeniPaket)
		}
		return sahteadb.Yanit{Cikis: "Success\n"}
	}
	return bilinmeyen()
}

// yaz, "input text '...' && input keyevent 66 && ..." dizisini metne geri cevirir.
func (d *SahteCihaz) yaz(komut string, bilinmeyen func() sahteadb.Yanit) sahteadb.Yanit {
	var b strings.Builder
	for _, p := range strings.Split(komut, " && ") {
		switch {
		case strings.HasPrefix(p, "input text "):
			v, ok := tekTirnakCoz(strings.TrimPrefix(p, "input text "))
			if !ok {
				return bilinmeyen()
			}
			b.WriteString(strings.ReplaceAll(v, "%s", " "))
		case p == "input keyevent 66":
			b.WriteString("\n")
		case p == "input keyevent 61":
			b.WriteString("\t")
		default:
			return bilinmeyen()
		}
	}
	d.Yazilanlar = append(d.Yazilanlar, b.String())
	return sahteadb.Yanit{}
}
