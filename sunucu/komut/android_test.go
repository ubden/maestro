package komut

import (
	"bytes"
	"encoding/json"
	"strings"
	"testing"

	"github.com/ubden/maestro/protokol"
)

// tvAjani, televizyon uygulamasinin merkezdeki satiri (sayfa: tv.js durumBildir, tani: assets/tani/tani.js bicimi).
func tvAjani(t *testing.T) protokol.AjanOzeti {
	t.Helper()
	ham := `{"id":"aj_000000000001","ad":"Salon TV ekranı","cevrimici":true,"surum":"tv-0.1.0","bilgi":{"os":"android","arch":"arm",
	 "host":"Deniz's Fire TV","yetenekler":["tv_ekran","ses_cikis","izin"],"ag":[{"ad":"wlan0","mac":"","ip":"192.0.2.102","cidr":"192.0.2.102/24","kablolu":false}],
	 "android":{"uygulama":"0.1.0","paket":"com.ubden.maestro.tv","model":"AFTBR92D74","uretici":"Amazon","android":"11","sdk":30,"yapi":"PS8186",
	  "abi":["armeabi-v7a","armeabi"],"ekran":{"genislik":1920,"yukseklik":1080,"yogunluk":320,"olcek":2,"yenileme":60},
	  "webview":{"paket":"com.amazon.webview.chromium","surum":"130.0.6723.102","ua":"Mozilla/5.0"},"keystore":"donanim",
	  "ekran_acik":true,"on_planda":false,"arka_plan_ses":true,
	  "sayfa":{"kip":"3B","webgl":{"var":true,"surum":"WebGL 2.0 (OpenGL ES 3.0 Chromium)","cizici":"Mali-G52"},"kare":41.5,"kalite":null,"ses":"running",
	   "ws":true,"ekran":[960,540,2],"ua":"Mozilla/5.0","zaman":"2026-12-01T20:00:00.000Z"},
	  "tani":{"zaman":"2026-12-01T20:05:00.000Z","chrome":"130.0.6723.102","ekran":{"css":[960,540],"oran":2,"cekirdek":4,"bellek":null},
	   "webgl":{"var":true,"surum":2,"cizici":"Mali-G52","satici":"ARM","dokuEnBuyuk":8192,"yazilim":false,"yavasUyari":false},
	   "ses":{"ilkDurum":"suspended","durum":"running","ornekleme":48000,"gecikme":42,"mp3":"probably","cozme_ms":3,"ilerledi":true},
	   "ws_yerel":{"ok":true,"ms":4,"ilk":"maestro-yanki"},"ws_panel":{"ok":false,"hata":"kapandı 1006","bilet_hata":"masa_izin_yok"},
	   "http":{"durum":200,"ms":85},"tuval":{"fps":58.2,"en_uzun_ms":31},"three":{"fps":41.5,"en_uzun_ms":64,"webgl2":true},
	   "merkez":{"durum":"bagli","kayitli":true,"izin_masa":false,"bilet_hata":""}}}}}`
	var a protokol.AjanOzeti
	if err := json.Unmarshal([]byte(ham), &a); err != nil {
		t.Fatal(err)
	}
	return a
}

// TestAndroidBilgisiOkunakli: bilgi'de televizyon uygulamasinin
// tani blogu (WebView, WebGL, kare hizi, ekran, on_planda, ekran_acik) satir
// satir Turkce yazilir; ham JSON basilmaz.
func TestAndroidBilgisiOkunakli(t *testing.T) {
	var w bytes.Buffer
	ayrintiYaz(&w, tvAjani(t))
	s := w.String()
	for _, b := range []string{
		"Televizyon uygulaması: 0.1.0 (com.ubden.maestro.tv) · sürümü ayrı güncellenir (maestro-ajan tv kur)",
		"Cihaz: Amazon AFTBR92D74 · Android 11 (SDK 30) · yapı PS8186 · ABI armeabi-v7a, armeabi",
		"Ekran: 1920×1080, 320 dpi, ölçek 2, 60 Hz",
		"WebView: com.amazon.webview.chromium 130.0.6723.102",
		"Keystore: donanım",
		"Durum: ekran açık · Maestro sayfası arka planda · arka plan sesi bağlı",
		"çekirdek 3B · WebGL 2.0 (OpenGL ES 3.0 Chromium) (Mali-G52) · 41,5 kare/sn · ses bağlamı running · panele bağlı · 960×540 @2",
		"Tarayıcı: Chromium 130.0.6723.102 · sayfa 960×540 @2, 4 çekirdek",
		"Grafik: WebGL 2 (Mali-G52)",
		"Web Audio: suspended → running · 48000 Hz · gecikme 42 ms · MP3 probably · deneme sesi çaldı",
		"Kare hızı: 2B 58,2 kare/sn (en uzun kare 31 ms) · three.js 41,5 kare/sn (en uzun kare 64 ms)",
		"WebSocket: yerel 4 ms · panel YOK (kapandı 1006), bilet: masa_izin_yok",
		"HTTP tüneli: 200 (85 ms)",
		"Merkez: bagli · masa izni KAPALI",
		"Uyanma: televizyon ADB yoluyla uyandırılır",
	} {
		if !strings.Contains(s, b) {
			t.Errorf("çıktıda yok: %q\n%s", b, s)
		}
	}
	for _, yok := range []string{`{"`, "Uyanma: tanılama yok"} {
		if strings.Contains(s, yok) {
			t.Errorf("çıktıda olmamalı: %q\n%s", yok, s)
		}
	}
	// Eski sayfa (webgl bool) ve bozuk tanı çökmez.
	a := tvAjani(t)
	a.Bilgi.Android.Sayfa = json.RawMessage(`{"webgl":false,"kare":12}`)
	a.Bilgi.Android.Tani = json.RawMessage(`[1,2]`)
	w.Reset()
	ayrintiYaz(&w, a)
	if !strings.Contains(w.String(), "Sayfa: WebGL YOK (çekirdek 2B) · 12 kare/sn") || !strings.Contains(w.String(), "Tanı: okunamadı") {
		t.Fatalf("eski/bozuk biçim:\n%s", w.String())
	}
}

// TestTelevizyonGuncellemeSutunuNotr: tv-x.y.z ajan bildirimiyle
// karsilastirilmaz; liste "ayrı (tv kur)" der, "→ 0.7.18 (elle kur)" demez.
func TestTelevizyonGuncellemeSutunuNotr(t *testing.T) {
	b := &protokol.SurumOzeti{Var: true, Surum: "0.7.18"}
	if s := guncellemeSutunu(tvAjani(t), b); s != GuncellemeAyriSutun {
		t.Fatalf("televizyon: %q", s)
	}
	pc := protokol.AjanOzeti{Surum: "0.7.17", Bilgi: protokol.Bilgi{OS: "windows"}}
	if s := guncellemeSutunu(pc, b); s != "→ 0.7.18 (elle kur)" {
		t.Fatalf("eski PC: %q", s)
	}
	if satirDurumu(protokol.GuncelleAyri) == protokol.GuncelleAyri {
		t.Fatal("ayri durumu Türkçe yazılmalı")
	}
}

// TestAndroidYoklamasiOkunakli (uygulama 0.1.2): televizyona
// takilan USB kameranin yoklamasi ve elle baslatilan denemeler "Ses girişleri",
// "Kameralar", "USB", "Mikrofon denemesi" satirlariyla yazilir; ilk satirda
// surum kodu ve imza ozetinin son 8 hanesi.
func TestAndroidYoklamasiOkunakli(t *testing.T) {
	a := tvAjani(t)
	an := a.Bilgi.Android
	an.Uygulama, an.SurumKodu, an.Derleme, an.Imza = "0.1.2", 3, "yayin", strings.Repeat("0", 56)+"1a2b3c4d"
	an.Yoklama = json.RawMessage(`{"zaman":"2026-12-02T21:40:12Z","neden":"istek",
	 "ozellikler":{"mikrofon":false,"kamera":false,"kamera_harici":false,"usb_host":true},
	 "ses_girisleri":[{"tur":"USB aygıtı","tur_kodu":11,"ad":"Ornek 1080P Webcam","usb":true,"hizlar":[16000,48000],"kanallar":[1]},
	   {"tur":"sistem karışımı","ad":"","usb":false}],
	 "kameralar":[],"usb":[{"vid":"0c45","pid":"636f","uretici":"Sonix","urun":"Ornek 1080P Webcam","siniflar":["video","ses"]}],
	 "izinler":{"mikrofon":"verildi","kamera":"verilmedi"},
	 "mikrofon_denemesi":{"zaman":"2026-12-02T21:41:00Z","sonuc":"tamam","tepe_dbfs":-14.2,"ortalama_dbfs":-41.7,"hiz":48000,
	   "aygit":{"tur":"USB aygıtı","ad":"Ornek 1080P Webcam","usb":true},"izin_sonra":"geri_alindi"},
	 "kamera_denemesi":{"sonuc":"izin_yok","hata":"kamera izni penceresi çıkmadı, sistem hemen reddetti","adb":"adb shell pm grant com.ubden.maestro.tv android.permission.CAMERA"},
	 "webview":{"aygitlar":{"ses_giris":1,"video_giris":0,"ses_cikis":1,"getUserMedia":true},
	   "mikrofon":{"sonuc":"hata","hata":"NotReadableError: Could not start audio source"}}}`)
	var w bytes.Buffer
	ayrintiYaz(&w, a)
	s := w.String()
	for _, b := range []string{
		"Televizyon uygulaması: 0.1.2 (com.ubden.maestro.tv) · kod 3 · yayın imzası …1a2b3c4d · sürümü ayrı güncellenir",
		"Aygıt yoklaması (",
		", istek):",
		"Sistem özellikleri: mikrofon YOK · kamera YOK · harici kamera YOK · USB host var",
		"Ses girişleri: Ornek 1080P Webcam (USB aygıtı; 16000-48000 Hz; 1 kanal) · sistem karışımı (sistem karışımı)",
		"Kameralar: yok (Android kamera görmüyor: Camera2 listesi boş)",
		"USB: Sonix Ornek 1080P Webcam 0c45:636f [video, ses]",
		"İzinler: mikrofon izni verildi · kamera izni yok",
		"Mikrofon denemesi: ÇALIŞTI · tepe -14,2 dBFS · ortalama -41,7 dBFS · Ornek 1080P Webcam (USB) · 48000 Hz · izin kayıttan sonra GERİ ALINDI",
		"Kamera denemesi: İZİN YOK: kamera izni penceresi çıkmadı, sistem hemen reddetti · elle: adb shell pm grant com.ubden.maestro.tv android.permission.CAMERA",
		"WebView: 1 mikrofon, 0 kamera, 1 ses çıkışı · getUserMedia: hata: NotReadableError: Could not start audio source",
	} {
		if !strings.Contains(s, b) {
			t.Errorf("çıktıda yok: %q\n%s", b, s)
		}
	}
	// Eski uygulama (yoklama yok): ilk satır değişmez, yoklama bloğu yazılmaz; bozuk yoklama çökmez.
	w.Reset()
	ayrintiYaz(&w, tvAjani(t))
	if strings.Contains(w.String(), "Aygıt yoklaması") || strings.Contains(w.String(), "kod ") {
		t.Fatalf("eski uygulamada yoklama satırı olmamalı:\n%s", w.String())
	}
	a.Bilgi.Android.Yoklama = json.RawMessage(`[1]`)
	w.Reset()
	ayrintiYaz(&w, a)
	if !strings.Contains(w.String(), "Aygıt yoklaması: okunamadı") {
		t.Fatalf("bozuk yoklama:\n%s", w.String())
	}
	// Deneme yapılmadıysa söylenir; kamera denemesi çalıştıysa çözünürlük ve parlaklık
	a.Bilgi.Android.Yoklama = json.RawMessage(`{"ses_girisleri":[],"kamera_denemesi":{"sonuc":"tamam","cozunurluk":"1280x720","parlaklik_yuzde":41.5,"en_buyuk":"1920x1080","yon":"harici"}}`)
	w.Reset()
	ayrintiYaz(&w, a)
	for _, b := range []string{"Ses girişleri: yok", "Mikrofon denemesi: yapılmadı", "Kamera denemesi: ÇALIŞTI · 1280x720 · parlaklık %41,5 · en çok 1920x1080 · harici"} {
		if !strings.Contains(w.String(), b) {
			t.Errorf("çıktıda yok: %q\n%s", b, w.String())
		}
	}
}
