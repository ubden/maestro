package tv

import (
	"fmt"
	"net/url"
	"regexp"
	"sort"
	"strconv"
	"strings"
	"unicode/utf8"

	"github.com/ubden/maestro/protokol"
)

// Bu dosya televizyona gonderilebilen BUTUN kabuk komutlarini tutar. Genel
// bir "adb shell" gecidi yoktur: her komut ya sabittir ya da yalniz
// dogrulanmis argumanla (paket adi deseni, sabit tus tablosu, http/https
// adresi, ASCII metin) asagidaki kuruculardan biriyle uretilir. Degisken her
// parca ayrica tek tirnakla (tirnakla) sarilir; dogrulanmis degerlerde tek
// tirnak bulunmaz, sarmalama ikinci emniyettir.

// Sabit komutlar.
const (
	// KomutKimlik, kimlik denetimi ve cihaz bilgisi: getprop'lar ve ag
	// kartlarinin MAC'leri ("anahtar=deger" satirlari). Yalniz yerel
	// ikililer (getprop, cat) calisir; hizlidir.
	KomutKimlik = `for p in ro.serialno ro.boot.serialno ro.product.model ro.product.manufacturer ro.product.name ro.build.version.release ro.build.version.name ro.build.version.fireos; do echo "$p=$(getprop $p)"; done; ` +
		`for i in /sys/class/net/*; do n=${i##*/}; case $n in lo|dummy*|p2p*|tun*|rmnet*|sit*|ip6*|bond*|ifb*|gre*|erspan*|ip_vti*) ;; *) echo "mac.$n=$(cat $i/address 2>/dev/null)";; esac; done`
	// KomutCihazAdi, cihazin kendi adidir (Ayarlar > Cihaz adi).
	KomutCihazAdi = `settings get global device_name`
	// KomutOdak, on plandaki pencerenin satiri (mCurrentFocus ya da mFocusedApp).
	KomutOdak = `dumpsys window | grep -m 1 -E 'mCurrentFocus=|mFocusedApp='`
	// KomutDurum, guc durumu ve on plandaki pencere.
	KomutDurum = `echo "guc=$(dumpsys power | grep -m 1 -o 'mWakefulness=[A-Za-z]*')"; echo "odak=$(` + KomutOdak + `)"`
	// KomutOynatma, medya oturumlarinin paketleri ve oynatma durumlari
	// ("package=..." ve "state=PlaybackState {state=3, position=...}"
	// satirlari) ile cihazin acilistan beri suresi (/proc/uptime; oynayan
	// oturumun konumunu o ana tasimak icin). toybox grep'te -m ile -A
	// birlikte bos doner; burada ikisi de yok.
	KomutOynatma = `dumpsys media_session | grep -E 'package=|state=PlaybackState'; cat /proc/uptime`
	// KomutKlavye, ekran klavyesinin acik olup olmadigi (mInputShown=true|false).
	KomutKlavye = `dumpsys input_method | grep -m 1 -o 'mInputShown=[a-z]*'`
	// KomutSesOku, medya akisinin (STREAM_MUSIC) sesi: "volume is X in range [0..Y]".
	KomutSesOku = `cmd media_session volume --stream 3 --get`
	// KomutSesOkuYedek: bazi cihazlarda (Fire OS 8) --get hicbir
	// sey yazmaz; ses dumpsys audio'nun STREAM_MUSIC bolumunden okunur
	// ("Max: 100", "streamVolume:8"). grep -m ile -A birlikte bos doner.
	KomutSesOkuYedek = `dumpsys audio | grep -A 5 -e '- STREAM_MUSIC:'`
	// KomutEkran, tek kare PNG (exec: ile, ham ikili).
	KomutEkran = `screencap -p`
	// KomutCihazOzellikleri, kurulum icin cihazin islemci turleri (ABI),
	// Android SDK'si ve dili ("anahtar=deger" satirlari) ile ekran yogunlugu
	// ("Physical density: 320"; varsa "Override density: N"). Gercek cihazda
	// (Fire OS 8.1.8.6) abilist "armeabi-v7a,armeabi", sdk 30,
	// wm density "Physical density: 320".
	KomutCihazOzellikleri = `for p in ro.product.cpu.abilist ro.product.cpu.abi ro.build.version.sdk persist.sys.locale ro.product.locale persist.sys.language; do echo "$p=$(getprop $p)"; done; wm density`
	// KomutOturumAc, parcali kurulum oturumu acar (-r: varsa gunceller);
	// yanit "Success: created install session [N]" (numara Go'da ayiklanir:
	// cihazdaki toybox grep -o bos dondu).
	KomutOturumAc = `pm install-create -r`
)

// tirnakla, degeri sh icin tek tirnakla sarar ('...'; icindeki ' -> '\”).
func tirnakla(s string) string { return "'" + strings.ReplaceAll(s, "'", `'\''`) + "'" }

// KomutTus, tus kodlarini tek "input keyevent" cagrisiyla basar.
func KomutTus(kodlar []int) string {
	p := make([]string, len(kodlar))
	for i, k := range kodlar {
		p[i] = strconv.Itoa(k)
	}
	return "input keyevent " + strings.Join(p, " ")
}

// KomutPaketYolu, paketin kurulu olup olmadigini soyler ("package:/..." ya da bos).
func KomutPaketYolu(paket string) string { return "pm path " + tirnakla(paket) }

// KomutAc, paketi baslaticisindan acar (kategori LAUNCHER ya da LEANBACK_LAUNCHER).
func KomutAc(paket, kategori string) string {
	return "monkey -p " + tirnakla(paket) + " -c android.intent.category." + kategori + " 1"
}

// KomutAyarlar, Android'in ayarlar niyetidir. Fire OS 8.1.8.6'nin ayar paketi
// baslatici etkinligi bildirmiyor (gercek cihazda goruldu); bu yolun kendisi
// cihazda DENENMEDI, acilamazsa eski hata doner.
const KomutAyarlar = "am start -a android.settings.SETTINGS"

// KomutKapat, uygulamayi durdurur.
func KomutKapat(paket string) string { return "am force-stop " + tirnakla(paket) }

// KomutUygulamalar, kurulu paketleri listeler (hepsi false: yalniz sonradan kurulanlar).
func KomutUygulamalar(hepsi bool) string {
	if hepsi {
		return "pm list packages"
	}
	return "pm list packages -3"
}

// KomutBaglanti, adresi VIEW niyetiyle acar. paket verilirse niyet yalniz o
// uygulamaya gider (-p; "Bununla ac" penceresi cikmaz). adres BaglantiDogrula,
// paket PaketCoz'un adaylarindan ya da BaglantiUygulamalari'ndan gelir.
func KomutBaglanti(adres, paket string) string {
	k := "am start -a android.intent.action.VIEW -d " + tirnakla(adres)
	if paket != "" {
		k += " -p " + tirnakla(paket)
	}
	return k
}

// KomutMetin, tek parca metni yazar (bosluk %s olarak kodlanmis).
func KomutMetin(parca string) string { return "input text " + tirnakla(parca) }

// KomutSesAyarla, medya akisinin sesini ayarlar (cihazin birimiyle).
func KomutSesAyarla(seviye int) string {
	return "cmd media_session volume --stream 3 --set " + strconv.Itoa(seviye)
}

// KomutKur, gonderilen APK'yi kurar (-r: varsa gunceller).
func KomutKur(uzakYol string) string { return "pm install -r " + tirnakla(uzakYol) }

// KomutSil, gecici APK'yi siler.
func KomutSil(uzakYol string) string { return "rm -f " + tirnakla(uzakYol) }

// KomutKaldir, paketi kaldirir.
func KomutKaldir(paket string) string { return "pm uninstall " + tirnakla(paket) }

// UzakApkYolu, gecici APK'nin (ya da parcanin) cihazdaki yoludur.
func UzakApkYolu(rastgele string) string { return "/data/local/tmp/maestro-" + rastgele + ".apk" }

var uzakApkDeseni = regexp.MustCompile(`^/data/local/tmp/maestro-[0-9a-f]{16}\.apk$`)

// KomutOturumYaz, cihaza gonderilmis parcayi kurulum oturumuna ekler
// (yanit "Success: streamed N bytes"). oturum oturumNoCoz'dan, ad
// ParcaAdiGecerli'den, uzakYol UzakApkYolu'ndan gelir.
func KomutOturumYaz(oturum int64, ad, uzakYol string) string {
	return "pm install-write " + strconv.FormatInt(oturum, 10) + " " + tirnakla(ad) + " " + tirnakla(uzakYol)
}

// KomutOturumBitir, oturumdaki parcalari tek seferde kurar ("Success" ya da "Failure [...]").
func KomutOturumBitir(oturum int64) string {
	return "pm install-commit " + strconv.FormatInt(oturum, 10)
}

// KomutOturumIptal, yarim kalan oturumu birakir.
func KomutOturumIptal(oturum int64) string {
	return "pm install-abandon " + strconv.FormatInt(oturum, 10)
}

// parcaAdDeseni: parcali paketteki parca adi. Ilk karakter harf ya da rakam
// olmali: "-" ile baslayan ad pm'e secenek gibi gorunurdu.
var parcaAdDeseni = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9._-]*\.apk$`)

// ParcaAdiGecerli, parcali paketteki parca adinin (oturuma bu adla yazilir)
// sabit desende oldugunu soyler.
func ParcaAdiGecerli(ad string) bool { return len(ad) <= 200 && parcaAdDeseni.MatchString(ad) }

var oturumDeseni = regexp.MustCompile(`(?m)^\s*Success: created install session \[([0-9]{1,10})\]`)

// oturumNoCoz, install-create yanitindan oturum numarasini alir (yalniz
// rakam; 1..2^31-1).
func oturumNoCoz(cikti []byte) (int64, bool) {
	m := oturumDeseni.FindSubmatch(cikti)
	if m == nil {
		return 0, false
	}
	n, err := strconv.ParseInt(string(m[1]), 10, 64)
	if err != nil || n < 1 || n > 1<<31-1 {
		return 0, false
	}
	return n, true
}

// --- kumanda tuslari ---

// Tuslar, kumanda tuslarinin sabit tablosudur (ad -> Android KEYCODE).
var Tuslar = map[string]int{
	"yukari": 19, "asagi": 20, "sol": 21, "sag": 22, "tamam": 23, "geri": 4, "ana_ekran": 3, "menu": 82,
	"oynat_duraklat": 85, "oynat": 126, "duraklat": 127, "durdur": 86, "ileri_sar": 90, "geri_sar": 89,
	"sonraki": 87, "onceki": 88, "ses_ac": 24, "ses_kis": 25, "sessiz": 164, "uyut": 223, "uyandir": 224,
	"guc": 26, "ara": 84, "ayarlar": 176, "enter": 66, "sil": 67, "bosluk": 62, "tab": 61,
	"kanal_yukari": 166, "kanal_asagi": 167, "giris": 178, "bilgi": 165,
}

// tusTakmaAdlari, Ingilizce ve Turkce harfli yazimlar.
var tusTakmaAdlari = map[string]string{
	"up": "yukari", "down": "asagi", "left": "sol", "right": "sag", "ok": "tamam", "select": "tamam", "center": "tamam",
	"back": "geri", "home": "ana_ekran", "ana": "ana_ekran", "ev": "ana_ekran", "play_pause": "oynat_duraklat", "play": "oynat",
	"pause": "duraklat", "stop": "durdur", "fast_forward": "ileri_sar", "ff": "ileri_sar", "rewind": "geri_sar",
	"next": "sonraki", "previous": "onceki", "prev": "onceki", "volume_up": "ses_ac", "vol_up": "ses_ac",
	"volume_down": "ses_kis", "vol_down": "ses_kis", "mute": "sessiz", "sleep": "uyut", "wakeup": "uyandir", "wake": "uyandir",
	"power": "guc", "search": "ara", "settings": "ayarlar", "del": "sil", "space": "bosluk", "input": "giris", "info": "bilgi",
}

// TusAdlari, tablodaki adlarin sirali listesidir.
func TusAdlari() []string {
	l := make([]string, 0, len(Tuslar))
	for k := range Tuslar {
		l = append(l, k)
	}
	sort.Strings(l)
	return l
}

// adDuzle: kucuk harf, Turkce harfler ASCII'ye, - ve bosluk _ olur.
func adDuzle(s string) string {
	s = strings.NewReplacer("İ", "i", "I", "i", "ı", "i", "Ş", "s", "ş", "s", "Ğ", "g", "ğ", "g", "Ü", "u", "ü", "u", "Ö", "o", "ö", "o", "Ç", "c", "ç", "c", "̇", "").Replace(strings.TrimSpace(s))
	s = strings.ToLower(s)
	return strings.NewReplacer("-", "_", " ", "_").Replace(s)
}

// TusCoz, tus adini tablodaki adina ve koduna cevirir.
func TusCoz(ad string) (string, int, bool) {
	d := adDuzle(ad)
	if t, var_ := tusTakmaAdlari[d]; var_ {
		d = t
	}
	k, var_ := Tuslar[d]
	return d, k, var_
}

// --- uygulamalar ---

// UygulamaTakmaAdlari, sik uygulamalarin Fire TV paket adlaridir (Home
// Assistant androidtv sabitleri). Her takma adin aday paketleri sirayla
// denenir: televizyonda kurulu olan ilk aday secilir (ac, kapat, kaldir,
// baglanti --uygulama). Tahmindir: hicbiri kurulu degilse "paket_yok";
// kesin ad icin "uygulamalar".
var UygulamaTakmaAdlari = map[string][]string{
	"netflix": {"com.netflix.ninja"}, "youtube": {"com.amazon.firetv.youtube"},
	// Prime Video: gercek Fire TV'de (Fire OS
	// 8.1.8.6) paket com.amazon.firebat; com.amazon.avod (eski
	// Fire OS'larin paketi) orada kurulu degil. firebat'in LAUNCHER ya da
	// LEANBACK_LAUNCHER etkinligi olup olmadigi gercek cihazda DENENMEDI:
	// "ac prime" monkey ile acamayabilir (baslatici bulunamadi); Prime
	// adresleri baglanti ile firebat'ta acildi.
	"prime": {"com.amazon.firebat", "com.amazon.avod"}, "prime_video": {"com.amazon.firebat", "com.amazon.avod"},
	"disney": {"com.disney.disneyplus"}, "disney_plus": {"com.disney.disneyplus"},
	"spotify": {"com.spotify.tv.android"}, "twitch": {"tv.twitch.android.viewer"}, "kodi": {"org.xbmc.kodi"},
	"plex": {"com.plexapp.android"}, "ayarlar": {"com.amazon.tv.settings.v2", "com.android.tv.settings"},
}

var (
	paketDeseni = regexp.MustCompile(`^[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z][A-Za-z0-9_]*)+$`)
	// listePaketDeseni, cihazin listesinde gorulen adlardir ("android" gibi noktasiz olanlar dahil).
	listePaketDeseni = regexp.MustCompile(`^[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z][A-Za-z0-9_]*)*$`)
)

// PaketGecerli, adin Android paket adi deseninde oldugunu soyler.
func PaketGecerli(p string) bool {
	return len(p) <= protokol.TvEnCokPaketAdi && paketDeseni.MatchString(p)
}

// PaketCoz, takma adi aday paketlerine (sirayla denenir; ilk kurulu olan
// secilir) ya da paket adini tek adaya cevirir ve dogrular.
func PaketCoz(s string) ([]string, *Hata) {
	s = strings.TrimSpace(s)
	if l, var_ := UygulamaTakmaAdlari[adDuzle(s)]; var_ {
		return append([]string(nil), l...), nil
	}
	if !PaketGecerli(s) {
		return nil, hataYap(protokol.HataGecersizArg, "paket adı geçersiz: %q (örnek: com.netflix.ninja ya da takma ad: %s)", kisa(s, 60), strings.Join(takmaAdListesi(), ", "))
	}
	return []string{s}, nil
}

func takmaAdListesi() []string {
	l := make([]string, 0, len(UygulamaTakmaAdlari))
	for k := range UygulamaTakmaAdlari {
		l = append(l, k)
	}
	sort.Strings(l)
	return l
}

// KorunanPaket, sistem paketlerini (kaldirilirsa cihaz bozulabilir) soyler.
func KorunanPaket(p string) bool {
	if p == "android" {
		return true
	}
	for _, o := range []string{"android.", "com.android.", "com.amazon.", "amazon.", "com.google.android.", "com.mediatek.", "com.xiaomi."} {
		if strings.HasPrefix(p, o) {
			return true
		}
	}
	return false
}

// --- baglanti ---

// guvenliURLKarakteri: RFC 3986'nin ayrilmis ve ayrilmamis karakterleri ile %.
func guvenliURLKarakteri(r rune) bool {
	switch {
	case r >= 'A' && r <= 'Z', r >= 'a' && r <= 'z', r >= '0' && r <= '9':
		return true
	}
	return strings.ContainsRune("-._~:/?#[]@!$&()*+,;=%", r)
}

// BaglantiDogrula, adresi dogrular ve kabuga guvenli bicime getirir: yalniz
// http/https, kullanici bilgisi yok, denetim karakteri ve bosluk yok, tek
// tirnak %27 olur.
func BaglantiDogrula(s string) (string, *Hata) {
	s = strings.TrimSpace(s)
	if s == "" || len(s) > protokol.TvEnCokURL {
		return "", hataYap(protokol.HataGecersizArg, "adres boş ya da çok uzun (en çok %d bayt)", protokol.TvEnCokURL)
	}
	for _, r := range s {
		if r < 0x21 || r == 0x7f || r == '\\' || r == '"' || r == '`' {
			return "", hataYap(protokol.HataGecersizArg, "adreste boşluk, denetim karakteri, tırnak ya da ters bölü olamaz")
		}
	}
	u, err := url.Parse(s)
	if err != nil {
		return "", hataYap(protokol.HataGecersizArg, "adres çözülemedi: %v", err)
	}
	sema := strings.ToLower(u.Scheme)
	if sema != "http" && sema != "https" {
		return "", hataYap(protokol.HataGecersizArg, "yalnız http ve https adresleri açılır (%q verildi)", kisa(u.Scheme, 20))
	}
	if u.Host == "" || u.User != nil || u.Opaque != "" {
		return "", hataYap(protokol.HataGecersizArg, "adreste makine adı olmalı, kullanıcı bilgisi olmamalı")
	}
	u.Scheme = sema
	cikti := strings.ReplaceAll(u.String(), "'", "%27")
	for _, r := range cikti {
		if !guvenliURLKarakteri(r) {
			return "", hataYap(protokol.HataGecersizArg, "adreste izin verilmeyen karakter: %q", r)
		}
	}
	return cikti, nil
}

// BaglantiUygulamalari, baglanti adresinin makine adina (kucuk harf, port
// yok) gore niyetin yoneltildigi paketlerdir. Ajan bunu yalniz paket
// televizyonda kuruluysa kullanir; paket adresi acamazsa ("unable to
// resolve") niyet paketsiz yeniden gonderilir. Yeni eslesme buraya eklenir
// (paket adi PaketGecerli olmali; komutlar_test denetler).
var BaglantiUygulamalari = map[string]string{
	// Adres -> paket eslemesi gercek cihazda dogrulandi (Fire OS
	// 8.1.8.6); -p ile acilis Maestro komutuyla henuz denenmedi.
	"watch.amazon.com":   "com.amazon.firebat", // Prime Video
	"app.primevideo.com": "com.amazon.firebat",
	"disneyplus.com":     "com.disney.disneyplus",
	"www.disneyplus.com": "com.disney.disneyplus",
	// Gercek cihazda -p ile denendi (tani araciyla):
	// watch.amazon.com/detail?asin=K (film sayfasi, tamam ile oynar),
	// www.disneyplus.com/browse/entity-K (sayfa, tamam ile oynar; uygulama
	// aciksa once durdurulmali), www.netflix.com/title/N (sayfa, tamam ile
	// oynar), www.youtube.com/watch?v=K (kendiliginden oynar).
	// www.youtube.com/results?search_query= CALISMIYOR (ilgisiz video oynatir).
	// Diger makine adlari (netflix.com, youtube.com, m.youtube.com, youtu.be)
	// DOGRULANMADI.
	"netflix.com":     "com.netflix.ninja",
	"www.netflix.com": "com.netflix.ninja",
	"youtube.com":     "com.amazon.firetv.youtube",
	"www.youtube.com": "com.amazon.firetv.youtube",
	"m.youtube.com":   "com.amazon.firetv.youtube",
	"youtu.be":        "com.amazon.firetv.youtube",
}

// BaglantiOnceKapat, adres gonderilmeden once durdurulmasi gereken
// uygulamalardir (aciksa yeni adresi islemezler).
var BaglantiOnceKapat = map[string]bool{"com.disney.disneyplus": true}

// BaglantiUygulamasi, dogrulanmis adresin makine adina gore tablodaki paketi
// dondurur (yoksa "").
func BaglantiUygulamasi(adres string) string {
	u, err := url.Parse(adres)
	if err != nil {
		return ""
	}
	return BaglantiUygulamalari[strings.TrimSuffix(strings.ToLower(u.Hostname()), ".")]
}

// --- metin ---

// MetinKomutlari, metni "input text" ve tus cagrilarina boler. Yalniz
// yazdirilabilir ASCII (0x20-0x7E), \n (Enter) ve \t (Tab) kabul edilir:
// Android'in "input text"i ASCII disini yazamaz (Turkce harfler icin
// ADBKeyboard gerekir; sonraki adim). Bosluk %s olarak kodlanir; metindeki
// "%s" ikisi ayri cagrilara bolunerek korunur.
func MetinKomutlari(metin string) ([]string, int, *Hata) {
	if metin == "" {
		return nil, 0, hataYap(protokol.HataGecersizArg, "yazılacak metin boş")
	}
	if !utf8.ValidString(metin) {
		return nil, 0, hataYap(protokol.HataGecersizArg, "metin geçerli UTF-8 değil")
	}
	n := utf8.RuneCountInString(metin)
	if n > protokol.TvEnCokMetin {
		return nil, 0, hataYap(protokol.HataSinirAsildi, "metin %d karakter (en çok %d)", n, protokol.TvEnCokMetin)
	}
	var kotu []string
	gorulen := map[rune]bool{}
	for _, r := range metin {
		if r == '\n' || r == '\t' || (r >= 0x20 && r <= 0x7e) {
			continue
		}
		if !gorulen[r] && len(kotu) < 10 {
			gorulen[r] = true
			if r < 0x20 || r == 0x7f {
				kotu = append(kotu, fmt.Sprintf("U+%04X", r))
			} else {
				kotu = append(kotu, string(r))
			}
		}
	}
	if len(kotu) > 0 {
		return nil, 0, hataYap(protokol.HataAsciiDisi, "televizyon yalnız ASCII yazabilir; metinde yazılamayan karakter var: %s (Türkçe harfleri ASCII karşılığıyla yazın: ç→c, ğ→g, ı→i, ö→o, ş→s, ü→u; Türkçe yazım için ADBKeyboard sonraki adımda)", strings.Join(kotu, " "))
	}
	var komutlar []string
	var b strings.Builder
	bosalt := func() {
		if b.Len() > 0 {
			komutlar = append(komutlar, KomutMetin(b.String()))
			b.Reset()
		}
	}
	r := []rune(metin)
	for i, c := range r {
		switch c {
		case '\n':
			bosalt()
			komutlar = append(komutlar, KomutTus([]int{66}))
			continue
		case '\t':
			bosalt()
			komutlar = append(komutlar, KomutTus([]int{61}))
			continue
		case ' ':
			b.WriteString("%s")
		default:
			b.WriteRune(c)
		}
		// "%s" metnin kendisindeyse "%" bu cagrida, "s" sonrakinde: input
		// text "%s"yi bosluga cevirmesin.
		if c == '%' && i+1 < len(r) && r[i+1] == 's' {
			bosalt()
		}
		if b.Len() >= 200 {
			bosalt()
		}
	}
	bosalt()
	return komutlar, n, nil
}

// --- cikti cozumleme ---

// anahtarDeger, "a=b" satirlarini haritaya cevirir.
func anahtarDeger(cikti []byte) map[string]string {
	m := map[string]string{}
	for _, s := range strings.Split(string(cikti), "\n") {
		s = strings.TrimRight(s, "\r")
		if k, v, ok := strings.Cut(s, "="); ok && k != "" {
			m[strings.TrimSpace(k)] = strings.TrimSpace(v)
		}
	}
	return m
}

var (
	// pencereDeseni, "u0 paket/Etkinlik" parcasinin paketidir; noktasiz paket
	// ("android/com.android.internal.app.ResolverActivity") dahil.
	pencereDeseni = regexp.MustCompile(`(?:^|[\s{])([A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z0-9_]+)*)/`)
	sesDeseni     = regexp.MustCompile(`volume is (\d+) in range \[(\d+)\.\.(\d+)\]`)
)

// gucCoz, mWakefulness degerini guc durumuna cevirir.
func gucCoz(v string) string {
	v = strings.TrimPrefix(v, "mWakefulness=")
	switch strings.ToLower(v) {
	case "awake":
		return protokol.TvGucUyanik
	case "asleep":
		return protokol.TvGucUykuda
	case "dozing", "dreaming":
		return protokol.TvGucUyukluyor
	}
	return protokol.TvGucBilinmiyor
}

// onPlanCoz, "mCurrentFocus=Window{... u0 com.x/com.x.Main}" satirindan paketi alir.
func onPlanCoz(v string) string {
	if m := pencereDeseni.FindStringSubmatch(v); m != nil {
		return m[1]
	}
	return ""
}

// seciciMi, odak satirinin Android'in "Bununla ac" penceresi oldugunu soyler
// (Fire OS 8 / Android 11: android/com.android.internal.app.ResolverActivity;
// Android 14 ve sonrasi: com.android.intentresolver).
func seciciMi(v string) bool {
	return strings.Contains(v, "/com.android.internal.app.ResolverActivity") || strings.Contains(v, "com.android.intentresolver/")
}

// baglantiAcilamadi, am start ciktisinin niyetin acilamadigini soyledigini
// bildirir ("Error: Activity not started, unable to resolve Intent ...",
// "Error type 3"). "Error" satir basinda aranir: "Starting: Intent {...}"
// satirindaki adres yanlis eslesmesin.
func baglantiAcilamadi(c string) bool {
	for _, s := range strings.Split(c, "\n") {
		if strings.HasPrefix(strings.TrimSpace(s), "Error") {
			return true
		}
	}
	return strings.Contains(strings.ToLower(c), "unable to resolve")
}

// klavyeCoz, "mInputShown=true|false" ciktisini cozer (okunamazsa nil).
func klavyeCoz(cikti []byte) *bool {
	c := string(cikti)
	var v bool
	switch {
	case strings.Contains(c, "mInputShown=true"):
		v = true
	case strings.Contains(c, "mInputShown=false"):
	default:
		return nil
	}
	return &v
}

var (
	oynatmaDeseni    = regexp.MustCompile(`^state=PlaybackState \{state=(-?\d+)`)
	konumDeseni      = regexp.MustCompile(`, position=(-?\d+)`)
	hizDeseni        = regexp.MustCompile(`, speed=(-?\d+(?:\.\d+)?)`)
	guncellemeDeseni = regexp.MustCompile(`, updated=(-?\d+)`)
	acilisDeseni     = regexp.MustCompile(`^(\d+)(?:\.(\d+))?\s+\d+(?:\.\d+)?$`)
)

// oynatmaDurumu, PlaybackState.state degerinin adidir.
func oynatmaDurumu(n int) string {
	switch n {
	case 1:
		return protokol.TvOynatmaDurdu
	case 2:
		return protokol.TvOynatmaDuraklatildi
	case 3:
		return protokol.TvOynatmaOynuyor
	case 4:
		return protokol.TvOynatmaIleriSariyor
	case 5:
		return protokol.TvOynatmaGeriSariyor
	case 6:
		return protokol.TvOynatmaArabellek
	case 7:
		return protokol.TvOynatmaHata
	case 8:
		return protokol.TvOynatmaBaglaniyor
	case 9, 10, 11:
		return protokol.TvOynatmaAtliyor
	}
	return protokol.TvOynatmaBilinmiyor
}

// oynatmaCoz, KomutOynatma ciktisindan etkin medya oturumunu secer: durumu
// oynuyor (3) olan ilk oturum, yoksa gosterilmeye deger ilk oturum
// (protokol.TvOynatmaAnlamli: arabellege aliyor her zaman, duraklatilmis ve
// digerleri yalniz paketi onPlan ise, durdu ve yok hicbir zaman); hicbiri
// yoksa nil (eski oturum gosterilmez). "state=" satiri kendinden onceki
// "package=" satirinin oturumudur. Oynayan oturumun konumu, guncellenme
// anindan (updated, elapsedRealtime) cihazin simdiki acilis suresine
// (/proc/uptime) hizla tasinir; acilis suresi okunamazsa ya da tutarsizsa ham
// konum kalir.
func oynatmaCoz(cikti []byte, onPlan string) *protokol.TvOynatma {
	type oturum struct {
		paket      string
		durum      int
		konum      int64
		hiz        float64
		guncelleme int64
		var_       bool
	}
	var l []*oturum
	var son *oturum
	acilisMs := int64(-1)
	for _, s := range strings.Split(string(cikti), "\n") {
		s = strings.TrimSpace(s)
		if p, ok := strings.CutPrefix(s, "package="); ok {
			son = nil
			if len(p) <= protokol.TvEnCokPaketAdi && listePaketDeseni.MatchString(p) {
				son = &oturum{paket: p}
				l = append(l, son)
			}
			continue
		}
		if m := oynatmaDeseni.FindStringSubmatch(s); m != nil {
			if son == nil || son.var_ {
				continue
			}
			son.var_ = true
			son.durum, _ = strconv.Atoi(m[1])
			son.konum = -1
			if k := konumDeseni.FindStringSubmatch(s); k != nil {
				son.konum, _ = strconv.ParseInt(k[1], 10, 64)
			}
			if h := hizDeseni.FindStringSubmatch(s); h != nil {
				son.hiz, _ = strconv.ParseFloat(h[1], 64)
			}
			if g := guncellemeDeseni.FindStringSubmatch(s); g != nil {
				son.guncelleme, _ = strconv.ParseInt(g[1], 10, 64)
			}
			continue
		}
		if m := acilisDeseni.FindStringSubmatch(s); m != nil {
			sn, err := strconv.ParseInt(m[1], 10, 64)
			if err == nil {
				kesir := (m[2] + "000")[:3]
				ms, _ := strconv.ParseInt(kesir, 10, 64)
				acilisMs = sn*1000 + ms
			}
		}
	}
	var sec *oturum
	for _, o := range l {
		if o.var_ && o.durum == 3 {
			sec = o
			break
		}
	}
	if sec == nil {
		for _, o := range l {
			if o.var_ && protokol.TvOynatmaAnlamli(o.durum, o.paket, onPlan) {
				sec = o
				break
			}
		}
	}
	if sec == nil {
		return nil
	}
	konum := sec.konum
	if konum < -1 {
		konum = -1
	}
	if sec.durum == 3 && konum >= 0 && sec.hiz > 0 && sec.guncelleme > 0 && acilisMs >= sec.guncelleme {
		konum += int64(float64(acilisMs-sec.guncelleme) * sec.hiz)
	}
	return &protokol.TvOynatma{Paket: sec.paket, Durum: oynatmaDurumu(sec.durum), DurumKodu: sec.durum, KonumMs: konum}
}

// sesCoz, "volume is 7 in range [0..15]" ciktisini cozer.
func sesCoz(cikti []byte) (*protokol.TvSesDurumu, bool) {
	m := sesDeseni.FindStringSubmatch(string(cikti))
	if m == nil {
		return nil, false
	}
	seviye, _ := strconv.Atoi(m[1])
	alt, _ := strconv.Atoi(m[2])
	ust, _ := strconv.Atoi(m[3])
	if ust <= alt {
		return nil, false
	}
	return &protokol.TvSesDurumu{Seviye: seviye, EnCok: ust, Yuzde: (seviye - alt) * 100 / (ust - alt)}, true
}

var (
	dokumEnCokDeseni = regexp.MustCompile(`(?m)^\s*Max:\s*(\d+)`)
	dokumSesDeseni   = regexp.MustCompile(`(?m)^\s*streamVolume:\s*(\d+)`)
)

// sesDokumCoz, dumpsys audio'nun STREAM_MUSIC bolumunu cozer (sessizde
// streamVolume 0'dir).
func sesDokumCoz(cikti []byte) (*protokol.TvSesDurumu, bool) {
	c := string(cikti)
	if i := strings.Index(c, "- STREAM_MUSIC:"); i >= 0 {
		c = c[i:]
	} else {
		return nil, false
	}
	e, v := dokumEnCokDeseni.FindStringSubmatch(c), dokumSesDeseni.FindStringSubmatch(c)
	if e == nil || v == nil {
		return nil, false
	}
	ust, _ := strconv.Atoi(e[1])
	seviye, _ := strconv.Atoi(v[1])
	if ust <= 0 || seviye < 0 || seviye > ust {
		return nil, false
	}
	return &protokol.TvSesDurumu{Seviye: seviye, EnCok: ust, Yuzde: seviye * 100 / ust}, true
}

// paketleriCoz, "package:com.x" satirlarini sirali listeye cevirir.
func paketleriCoz(cikti []byte) []string {
	var l []string
	for _, s := range strings.Split(string(cikti), "\n") {
		if p, ok := strings.CutPrefix(strings.TrimSpace(s), "package:"); ok && len(p) <= protokol.TvEnCokPaketAdi && listePaketDeseni.MatchString(p) {
			l = append(l, p)
		}
	}
	sort.Strings(l)
	return l
}

// pmSatiri, pm ciktisinin Success/Failure satiridir (ham; uzun hata satirlari
// da sigar: gercek INSTALL_FAILED_OLDER_SDK satiri ~190 karakter).
func pmSatiri(cikti []byte) string {
	for _, s := range strings.Split(string(cikti), "\n") {
		s = strings.TrimSpace(s)
		if strings.HasPrefix(s, "Success") || strings.HasPrefix(s, "Failure") || strings.HasPrefix(s, "Error") {
			return kisa(s, 400)
		}
	}
	return kisa(strings.TrimSpace(string(cikti)), 400)
}

// cihazOzellikleri, kurulumda parca secimi ve hata iletileri icin cihazin
// bildirdikleridir (KomutCihazOzellikleri; okunamayan alan bos ya da 0).
type cihazOzellikleri struct {
	abiler   []string // ro.product.cpu.abilist, cihazin yazdigi gibi (armeabi-v7a)
	sdk      int
	dil      string // persist.sys.locale'in dil parcasi (tr)
	yogunluk int    // dpi (wm density; Override varsa o)
}

var (
	abiAdDeseni    = regexp.MustCompile(`^[a-z0-9_-]{1,32}$`)
	dilKoduDeseni  = regexp.MustCompile(`^[a-z]{2,3}$`)
	yogunlukDeseni = regexp.MustCompile(`(?m)^\s*(Physical|Override) density:\s*([0-9]{2,4})\s*$`)
)

// cihazOzellikleriCoz, KomutCihazOzellikleri ciktisini cozer.
func cihazOzellikleriCoz(cikti []byte) cihazOzellikleri {
	m := anahtarDeger(cikti)
	var c cihazOzellikleri
	liste := m["ro.product.cpu.abilist"]
	if liste == "" {
		liste = m["ro.product.cpu.abi"]
	}
	for _, a := range strings.Split(liste, ",") {
		if a = strings.ToLower(strings.TrimSpace(a)); abiAdDeseni.MatchString(a) && !icinde(c.abiler, a) && len(c.abiler) < 8 {
			c.abiler = append(c.abiler, a)
		}
	}
	if n, err := strconv.Atoi(m["ro.build.version.sdk"]); err == nil && n > 0 && n < 1000 {
		c.sdk = n
	}
	for _, k := range []string{"persist.sys.locale", "ro.product.locale", "persist.sys.language"} {
		d, _, _ := strings.Cut(strings.ReplaceAll(m[k], "_", "-"), "-")
		if d = strings.ToLower(strings.TrimSpace(d)); dilKoduDeseni.MatchString(d) {
			c.dil = d
			break
		}
	}
	for _, x := range yogunlukDeseni.FindAllStringSubmatch(string(cikti), -1) {
		n, _ := strconv.Atoi(x[2])
		if n > 0 && (x[1] == "Override" || c.yogunluk == 0) {
			c.yogunluk = n
		}
	}
	return c
}

var (
	pmHataKoduDeseni = regexp.MustCompile(`\b(INSTALL_(?:FAILED|PARSE_FAILED)_[A-Z_]+)\b`)
	pmSdkDeseni      = regexp.MustCompile(`Requires newer sdk version #([0-9]{1,4})`)
)

// pmHatasiAcikla, pm'in Failure satirindaki hata kodunu anlasilir Turkce
// iletiye cevirir (taninmayan kodda bos; ham satir sonuctaki cikti'da kalir).
func pmHatasiAcikla(satir string, c cihazOzellikleri) string {
	m := pmHataKoduDeseni.FindStringSubmatch(satir)
	if m == nil {
		return ""
	}
	kod := m[1]
	switch kod {
	case "INSTALL_FAILED_OLDER_SDK":
		a := "paket daha yeni bir Android istiyor"
		if c.sdk > 0 {
			a += fmt.Sprintf(" (cihaz SDK %d)", c.sdk)
		}
		if x := pmSdkDeseni.FindStringSubmatch(satir); x != nil {
			a += "; paketin en düşük SDK'sı " + x[1]
		}
		return a
	case "INSTALL_FAILED_NO_MATCHING_ABIS":
		a := "paketin yerel kitaplıkları bu cihazın işlemcisine uymuyor"
		if len(c.abiler) > 0 {
			a += " (cihaz " + strings.Join(c.abiler, ", ") + ")"
		}
		return a
	case "INSTALL_FAILED_UPDATE_INCOMPATIBLE":
		return "kurulu sürüm başka imzayla imzalı; önce kaldırılmalı (kullanıcıya sorun)"
	case "INSTALL_FAILED_VERSION_DOWNGRADE":
		return "televizyondaki sürüm bu paketten yeni; eski sürüm üstüne kurulmaz (önce kaldırılmalı; kullanıcıya sorun)"
	case "INSTALL_FAILED_INSUFFICIENT_STORAGE":
		return "televizyonda yeterli boş yer yok"
	case "INSTALL_FAILED_MISSING_SPLIT":
		return "paketin gerekli bir parçası eksik (alınmayan özellik ya da dil parçası olabilir)"
	case "INSTALL_FAILED_INVALID_APK":
		return "APK geçersiz ya da parçalar birbirini tutmuyor"
	case "INSTALL_FAILED_DUPLICATE_PERMISSION", "INSTALL_FAILED_CONFLICTING_PROVIDER":
		return "kurulu başka bir uygulamayla çakışıyor (aynı izin ya da içerik sağlayıcı)"
	case "INSTALL_FAILED_USER_RESTRICTED":
		return "televizyon bu kurulumu kısıtladı"
	case "INSTALL_FAILED_VERIFICATION_FAILURE", "INSTALL_FAILED_VERIFICATION_TIMEOUT":
		return "kurulum doğrulaması reddetti ya da yanıt gelmedi (televizyonda soru çıkmış olabilir)"
	case "INSTALL_FAILED_ABORTED":
		return "kurulum yarıda kesildi"
	case "INSTALL_PARSE_FAILED_NO_CERTIFICATES":
		return "imza doğrulanamadı (imzasız ya da imzası bozuk APK)"
	case "INSTALL_PARSE_FAILED_INCONSISTENT_CERTIFICATES":
		return "parçaların imzaları birbirini tutmuyor"
	case "INSTALL_PARSE_FAILED_NOT_APK":
		return "dosya APK değil"
	}
	if strings.HasPrefix(kod, "INSTALL_PARSE_FAILED_") {
		return "paket çözümlenemedi (bozuk ya da bu Android'in okuyamadığı APK)"
	}
	return ""
}

// pmIletisi, pm'in basarisiz satirini anlasilir iletiyle birlikte yazar
// ("<aciklama> [<ham satir>]"; kod taninmazsa yalniz ham satir).
func pmIletisi(satir string, c cihazOzellikleri) string {
	if a := pmHatasiAcikla(satir, c); a != "" {
		return a + " [" + satir + "]"
	}
	return satir
}

// kurulumHatasi, pm'in basarisiz satirini kurulum_basarisiz hatasina cevirir.
func kurulumHatasi(satir string, c cihazOzellikleri) *Hata {
	return hataYap(protokol.HataKurulumBasarisiz, "kurulum başarısız: %s", pmIletisi(satir, c))
}

func kisa(s string, n int) string {
	s = strings.Join(strings.Fields(s), " ")
	if r := []rune(s); len(r) > n {
		return string(r[:n]) + "…"
	}
	return s
}
