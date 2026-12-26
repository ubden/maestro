package tv

import (
	"strings"
	"testing"

	"github.com/ubden/maestro/protokol"
)

func TestTusTablosu(t *testing.T) {
	for ad, bek := range map[string]string{"yukari": "yukari", "YUKARI": "yukari", "Yukarı": "yukari", "up": "yukari", "OK": "tamam",
		"ana-ekran": "ana_ekran", "Ana Ekran": "ana_ekran", "home": "ana_ekran", "play_pause": "oynat_duraklat", "ses+": ""} {
		g, kod, ok := TusCoz(ad)
		if bek == "" {
			if ok {
				t.Fatalf("%q kabul edildi", ad)
			}
			continue
		}
		if !ok || g != bek || kod != Tuslar[bek] {
			t.Fatalf("%q: %q %d %v", ad, g, kod, ok)
		}
	}
	for _, kotu := range []string{"19", "KEYCODE_HOME", "yukari;reboot", "", "power && reboot"} {
		if _, _, ok := TusCoz(kotu); ok {
			t.Fatalf("%q kabul edildi", kotu)
		}
	}
	if KomutTus([]int{19, 23}) != "input keyevent 19 23" {
		t.Fatal(KomutTus([]int{19, 23}))
	}
}

func TestPaketDogrulama(t *testing.T) {
	for _, iyi := range []string{"com.netflix.ninja", "tv.twitch.android.viewer", "org.xbmc.kodi", "a.b", "com.x_y.Z9"} {
		if l, err := PaketCoz(iyi); err != nil || len(l) != 1 || l[0] != iyi {
			t.Fatalf("%q: %v %v", iyi, l, err)
		}
	}
	if l, _ := PaketCoz(" Netflix "); strings.Join(l, ",") != "com.netflix.ninja" {
		t.Fatal(l)
	}
	// Prime Video: once gercek Fire TV'deki paket, sonra eski Fire OS'lardaki
	for _, ad := range []string{"prime", "Prime Video", "prime-video"} {
		if l, err := PaketCoz(ad); err != nil || strings.Join(l, ",") != "com.amazon.firebat,com.amazon.avod" {
			t.Fatalf("%q: %v %v", ad, l, err)
		}
	}
	// adaylar kopyadir: degistirmek tabloyu bozmaz
	l, _ := PaketCoz("prime")
	l[0] = "x.y"
	if UygulamaTakmaAdlari["prime"][0] != "com.amazon.firebat" {
		t.Fatal("tablo değişti")
	}
	for ad, adaylar := range UygulamaTakmaAdlari {
		if len(adaylar) == 0 || ad != adDuzle(ad) {
			t.Fatalf("takma ad satırı geçersiz: %q -> %v", ad, adaylar)
		}
		for _, p := range adaylar {
			if !PaketGecerli(p) {
				t.Fatalf("takma ad %q: paket geçersiz %q", ad, p)
			}
		}
	}
	for _, kotu := range []string{"", "com", "com.", ".com.x", "com..x", "com.x;id", "com.x y", "com.x'", "$(id)", "com.1x", "-p com.x",
		"com.x\nreboot", strings.Repeat("a.", 80) + "b"} {
		if _, err := PaketCoz(kotu); err == nil || err.Kod != protokol.HataGecersizArg {
			t.Fatalf("%q kabul edildi", kotu)
		}
	}
	for p, korunan := range map[string]bool{"android": true, "com.android.settings": true, "com.amazon.tv.launcher": true, "com.google.android.gms": true,
		"com.netflix.ninja": false, "org.xbmc.kodi": false, "androidx.x": false} {
		if KorunanPaket(p) != korunan {
			t.Fatalf("%s korunan=%v olmalı", p, korunan)
		}
	}
	if KomutKaldir("org.xbmc.kodi") != "pm uninstall 'org.xbmc.kodi'" || KomutAc("a.b", "LAUNCHER") != "monkey -p 'a.b' -c android.intent.category.LAUNCHER 1" {
		t.Fatal("komut biçimi")
	}
}

func TestBaglantiDogrulama(t *testing.T) {
	for giris, bek := range map[string]string{
		"https://www.youtube.com/watch?v=x&t=1": "https://www.youtube.com/watch?v=x&t=1",
		"HTTPS://Ornek.com/a'b":                 "https://Ornek.com/a%27b",
		"http://192.168.1.5:8080/x":             "http://192.168.1.5:8080/x",
		"https://x.com/a%20b":                   "https://x.com/a%20b",
		"https://x.com/<script>|":               "https://x.com/%3Cscript%3E%7C", // yoldaki özel karakter kodlanır
	} {
		g, err := BaglantiDogrula(giris)
		if err != nil || g != bek {
			t.Fatalf("%q: %q %v", giris, g, err)
		}
		if strings.Contains(g, "'") {
			t.Fatal("tek tırnak kaldı")
		}
	}
	for _, kotu := range []string{"", "javascript:alert(1)", "file:///x", "intent://x", "market://details?id=x", "https:///yol", "//x.com",
		"https://a b", "https://x.com/`id`", "https://x.com/a\nb", "https://u:p@x.com", "https://x.com/\"", "https://x.com/\\",
		"https://x.com/" + strings.Repeat("a", 2100), "https://x.com/?q=<script>", "https://x.com/?a|b"} {
		if _, err := BaglantiDogrula(kotu); err == nil {
			t.Fatalf("%q kabul edildi", kotu)
		}
	}
	if KomutBaglanti("https://x.com/", "") != "am start -a android.intent.action.VIEW -d 'https://x.com/'" {
		t.Fatal(KomutBaglanti("https://x.com/", ""))
	}
	if k := KomutBaglanti("https://watch.amazon.com/detail?asin=B0X&x=1", "com.amazon.firebat"); k != "am start -a android.intent.action.VIEW -d 'https://watch.amazon.com/detail?asin=B0X&x=1' -p 'com.amazon.firebat'" {
		t.Fatal(k)
	}
}

func TestBaglantiUygulamalari(t *testing.T) {
	for makine, p := range BaglantiUygulamalari {
		if !PaketGecerli(p) || makine != strings.ToLower(makine) || strings.ContainsAny(makine, ":/ ") {
			t.Fatalf("tablo satırı geçersiz: %q -> %q", makine, p)
		}
	}
	for adres, bek := range map[string]string{
		"https://watch.amazon.com/detail?asin=B0X": "com.amazon.firebat",
		"https://app.primevideo.com/detail?gti=x":  "com.amazon.firebat",
		"https://WWW.DisneyPlus.com/video/abc":     "com.disney.disneyplus",
		"https://disneyplus.com:443/x":             "com.disney.disneyplus",
		"https://www.youtube.com/watch?v=x":        "com.amazon.firetv.youtube",
		"https://youtu.be/x":                       "com.amazon.firetv.youtube",
		"https://www.netflix.com/title/1":          "com.netflix.ninja",
		"https://www.amazon.de/gp/video/detail/x":  "",
		"https://www.primevideo.com/detail/x":      "",
		"https://ornek.com/":                       "",
	} {
		u, err := BaglantiDogrula(adres)
		if err != nil {
			t.Fatalf("%s: %v", adres, err)
		}
		if g := BaglantiUygulamasi(u); g != bek {
			t.Fatalf("%s: %q (beklenen %q)", adres, g, bek)
		}
	}
	for c, bek := range map[string]bool{
		"Starting: Intent { act=android.intent.action.VIEW dat=https://x.com/Error }\n": false,
		"Starting: Intent { act=android.intent.action.VIEW dat=https://x.com/ pkg=a.b }\nError: Activity not started, unable to resolve Intent { act=android.intent.action.VIEW dat=https://x.com/ flg=0x10000000 pkg=a.b }\n": true,
		"Error type 3\nError: Activity class {a.b/a.b.X} does not exist.\n":               true,
		"Warning: Activity not started, its current task has been brought to the front\n": false,
		"unable to resolve Intent": true,
	} {
		if baglantiAcilamadi(c) != bek {
			t.Fatalf("%q: %v olmalı", c, bek)
		}
	}
}

func TestMetinKomutlari(t *testing.T) {
	k, n, err := MetinKomutlari("a b%sc\nd'e")
	if err != nil || n != 10 {
		t.Fatal(err, n)
	}
	bek := []string{"input text 'a%sb%'", "input text 'sc'", "input keyevent 66", `input text 'd'\''e'`}
	if strings.Join(k, "|") != strings.Join(bek, "|") {
		t.Fatalf("%q", k)
	}
	if _, _, err := MetinKomutlari("Çağrı"); err == nil || err.Kod != protokol.HataAsciiDisi || !strings.Contains(err.Ileti, "Ç ğ ı") {
		t.Fatalf("%v", err)
	}
	if _, _, err := MetinKomutlari("a\rb"); err == nil || err.Kod != protokol.HataAsciiDisi || !strings.Contains(err.Ileti, "U+000D") {
		t.Fatalf("%v", err)
	}
	if k, _, _ := MetinKomutlari(strings.Repeat("x", 450)); len(k) != 3 {
		t.Fatalf("parçalama: %d", len(k))
	}
	if tirnakla("a'b") != `'a'\''b'` {
		t.Fatal(tirnakla("a'b"))
	}
}

func TestCiktiCozumleme(t *testing.T) {
	if gucCoz("mWakefulness=Awake") != protokol.TvGucUyanik || gucCoz("mWakefulness=Asleep") != protokol.TvGucUykuda || gucCoz("x") != protokol.TvGucBilinmiyor {
		t.Fatal("güç")
	}
	if onPlanCoz("  mCurrentFocus=Window{2a5f u0 com.netflix.ninja/com.netflix.ninja.MainActivity}") != "com.netflix.ninja" {
		t.Fatal("ön plan")
	}
	if onPlanCoz("  mFocusedApp=ActivityRecord{1 u0 com.amazon.tv.launcher/.ui.HomeActivity t3}") != "com.amazon.tv.launcher" {
		t.Fatal("ön plan 2")
	}
	s, ok := sesCoz([]byte("[V] will control stream=3\nvolume is 7 in range [0..15]\n"))
	if !ok || s.Seviye != 7 || s.EnCok != 15 || s.Yuzde != 46 {
		t.Fatalf("%+v", s)
	}
	if _, ok := sesCoz([]byte("Error")); ok {
		t.Fatal("ses")
	}
	// Gercek Fire OS 8.1.8.6 ciktisi.
	d, ok := sesDokumCoz([]byte("- STREAM_MUSIC:\n   Muted: false\n   Muted Internally: false\n   Min: 0\n   Max: 100\n   streamVolume:8\n   Current: 2 (speaker): 8, 400 (hdmi): 100\n- STREAM_ALARM:\n   Min: 1\n   Max: 7\n"))
	if !ok || d.Seviye != 8 || d.EnCok != 100 || d.Yuzde != 8 {
		t.Fatalf("%+v", d)
	}
	if _, ok := sesDokumCoz([]byte("- STREAM_ALARM:\n   Max: 7\n   streamVolume:3\n")); ok {
		t.Fatal("ses dökümü")
	}
	if onPlanCoz("  mCurrentFocus=Window{1d40971 u0 com.amazon.tv.launcher/com.amazon.tv.launcher.ui.HomeActivity_vNext}") != "com.amazon.tv.launcher" {
		t.Fatal("ön plan 3")
	}
	if l := paketleriCoz([]byte("package:a.b\npackage:c.d\nbozuk\npackage:x;y\n")); strings.Join(l, ",") != "a.b,c.d" {
		t.Fatal(l)
	}
	if pmSatiri([]byte("Performing Streamed Install\nSuccess\n")) != "Success" {
		t.Fatal("pm")
	}
	// "Bununla aç" penceresi: paket "android" (noktasız), seçici işaretli.
	for _, v := range []string{"  mCurrentFocus=Window{9c1e2f u0 android/com.android.internal.app.ResolverActivity}",
		"  mFocusedApp=ActivityRecord{3f2 u0 android/com.android.internal.app.ResolverActivity t812}"} {
		if onPlanCoz(v) != "android" || !seciciMi(v) {
			t.Fatalf("seçici: %q -> %q %v", v, onPlanCoz(v), seciciMi(v))
		}
	}
	if seciciMi("  mCurrentFocus=Window{2a5f u0 com.netflix.ninja/com.netflix.ninja.MainActivity}") || onPlanCoz("  mCurrentFocus=null") != "" {
		t.Fatal("seçici değil")
	}
	if v := klavyeCoz([]byte("mInputShown=true\n")); v == nil || !*v {
		t.Fatal("klavye açık")
	}
	if v := klavyeCoz([]byte("mInputShown=false\n")); v == nil || *v {
		t.Fatal("klavye kapalı")
	}
	if klavyeCoz(nil) != nil || klavyeCoz([]byte("Can't find service: input_method")) != nil {
		t.Fatal("klavye bilinmiyor")
	}
}

// Gercek Fire OS 8.1.8.6 ciktisi (grep ile suzulmus satirlar).
const gercekOynatma = `      package=com.amazon.firebat
      state=PlaybackState {state=3, position=1036849, buffered position=0, speed=1.0, updated=632620194, actions=1049455, custom actions=[], active item id=-1, error=null}
      package=com.amazon.vizzini
`

// Durdurulmus (state=1) eski oturum: 0.7.6'da gercek cihaz ana ekranda ve
// uykudayken "durdu 0:00 (com.netflix.ninja)" yazdi (satir bicimi
// gercekOynatma'daki gibi; bu ham cikti cihazdan alinmadi).
const eskiOynatma = `      package=com.netflix.ninja
      state=PlaybackState {state=1, position=0, buffered position=0, speed=0.0, updated=1203311, actions=0, custom actions=[], active item id=-1, error=null}
      package=com.amazon.vizzini
`

func TestOynatmaCoz(t *testing.T) {
	const anaEkran = "com.amazon.tv.launcher"
	o := oynatmaCoz([]byte(gercekOynatma), anaEkran)
	if o == nil || o.Paket != "com.amazon.firebat" || o.Durum != protokol.TvOynatmaOynuyor || o.DurumKodu != 3 || o.KonumMs != 1036849 {
		t.Fatalf("%+v", o)
	}
	// acilis suresi varsa oynayan oturumun konumu o ana tasinir (updated + 60 sn)
	if o = oynatmaCoz([]byte(gercekOynatma+"632680.194 2400000.55\n"), anaEkran); o == nil || o.KonumMs != 1036849+60000 {
		t.Fatalf("taşıma: %+v", o)
	}
	// tutarsiz acilis suresi (updated'dan once): ham konum kalir
	if o = oynatmaCoz([]byte(gercekOynatma+"1000.5 20.1\n"), anaEkran); o == nil || o.KonumMs != 1036849 {
		t.Fatalf("tutarsız: %+v", o)
	}
	// birden cok oturum: oynayan (on planda olmasa da) secilir
	cok := "package=com.a.b\nstate=PlaybackState {state=2, position=5000, buffered position=0, speed=0.0, updated=10, actions=0}\n" +
		"package=com.c.d\nstate=PlaybackState {state=0, position=0, buffered position=0, speed=0.0, updated=10, actions=0}\n" +
		"package=com.e.f\nstate=PlaybackState {state=3, position=7000, buffered position=0, speed=1.0, updated=10, actions=0}\n"
	for _, on := range []string{"", anaEkran, "com.a.b"} {
		if o = oynatmaCoz([]byte(cok), on); o == nil || o.Paket != "com.e.f" || o.KonumMs != 7000 {
			t.Fatalf("oynayan (%q): %+v", on, o)
		}
	}
	// oynayan yoksa ilk anlamli: duraklatilmis yalniz on plandaysa; arabellek her zaman
	ikinci := "package=com.c.d\nstate=PlaybackState {state=0, position=0, buffered position=0, speed=0.0, updated=10}\n" +
		"package=com.a.b\nstate=PlaybackState {state=2, position=5000, buffered position=0, speed=0.0, updated=10}\n" +
		"package=com.g.h\nstate=PlaybackState {state=6, position=-1, buffered position=0, speed=0.0, updated=10}\n"
	if o = oynatmaCoz([]byte(ikinci), "com.a.b"); o == nil || o.Paket != "com.a.b" || o.Durum != protokol.TvOynatmaDuraklatildi || o.KonumMs != 5000 {
		t.Fatalf("ilk anlamlı (duraklatılmış, ön planda): %+v", o)
	}
	if o = oynatmaCoz([]byte(ikinci), anaEkran); o == nil || o.Paket != "com.g.h" || o.Durum != protokol.TvOynatmaArabellek {
		t.Fatalf("ilk anlamlı (duraklatılmış ön planda değil): %+v", o)
	}
	if o = oynatmaCoz([]byte("package=com.g.h\nstate=PlaybackState {state=6, position=-1, buffered position=0, speed=0.0, updated=10}\n"), ""); o == nil || o.Durum != protokol.TvOynatmaArabellek || o.KonumMs != -1 {
		t.Fatalf("arabellek: %+v", o)
	}
	// eski oturum: durdu hicbir zaman (ana ekranda da, uygulama on plandayken de)
	for _, on := range []string{anaEkran, "com.netflix.ninja", ""} {
		if o = oynatmaCoz([]byte(eskiOynatma), on); o != nil {
			t.Fatalf("durdu gösterildi (%q): %+v", on, o)
		}
	}
	duraklatilmis := "package=com.netflix.ninja\nstate=PlaybackState {state=2, position=61000, buffered position=0, speed=0.0, updated=10}\n"
	if o = oynatmaCoz([]byte(duraklatilmis), anaEkran); o != nil {
		t.Fatalf("ön planda olmayan duraklatılmış gösterildi: %+v", o)
	}
	if o = oynatmaCoz([]byte(duraklatilmis), "com.netflix.ninja"); o == nil || o.Durum != protokol.TvOynatmaDuraklatildi || o.KonumMs != 61000 {
		t.Fatalf("ön plandaki duraklatılmış: %+v", o)
	}
	// diger durumlar (hata 7) duraklatilmis gibi: yalniz on plandaysa
	hatali := "package=com.e.f\nstate=PlaybackState {state=7, position=0, buffered position=0, speed=0.0, updated=10}\n"
	if oynatmaCoz([]byte(hatali), anaEkran) != nil {
		t.Fatal("ön planda olmayan hata durumu gösterildi")
	}
	if o = oynatmaCoz([]byte(hatali), "com.e.f"); o == nil || o.Durum != protokol.TvOynatmaHata {
		t.Fatalf("ön plandaki hata durumu: %+v", o)
	}
	for _, bos := range []string{"", "      package=com.amazon.vizzini\n", "package=com.c.d\nstate=PlaybackState {state=0, position=0}\n",
		"state=PlaybackState {state=3, position=10}\n", "package=x;y\nstate=PlaybackState {state=3, position=10}\n", "Can't find service: media_session\n"} {
		if o := oynatmaCoz([]byte(bos), "com.c.d"); o != nil {
			t.Fatalf("%q: %+v", bos, o)
		}
	}
	for _, d := range []struct {
		kod         int
		paket, on   string
		gosterilsin bool
	}{{3, "a.b", "", true}, {6, "a.b", "c.d", true}, {1, "a.b", "a.b", false}, {0, "a.b", "a.b", false}, {2, "a.b", "a.b", true},
		{2, "a.b", "c.d", false}, {2, "", "", false}, {4, "a.b", "a.b", true}, {4, "a.b", "c.d", false}, {99, "a.b", "a.b", true}} {
		if protokol.TvOynatmaAnlamli(d.kod, d.paket, d.on) != d.gosterilsin {
			t.Fatalf("TvOynatmaAnlamli(%d, %q, %q) %v olmalı", d.kod, d.paket, d.on, d.gosterilsin)
		}
	}
	if oynatmaDurumu(1) != protokol.TvOynatmaDurdu || oynatmaDurumu(10) != protokol.TvOynatmaAtliyor || oynatmaDurumu(99) != protokol.TvOynatmaBilinmiyor {
		t.Fatal("durum adları")
	}
}
