package protokol

import (
	"encoding/json"
	"reflect"
	"strings"
	"testing"
)

// TestAndroidBilgisiBicimi (Asama 11): televizyon uygulamasinin merhaba
// cercevesi cozulur, bilgi.android alanlari korunur (sayfa ve tani ham JSON
// olarak), alan yoksa yazilmaz; eski bicimdeki bilgi etkilenmez.
func TestAndroidBilgisiBicimi(t *testing.T) {
	// Uygulamanin yolladigi bicim (tv/app/.../ajan/Protokol.kt ile ayni).
	ham := `{"t":"merhaba","surum":"tv-0.1.0","protokol":1,"bilgi":{"os":"android","arch":"arm","host":"Salon TV",
		"kullanici":"","yetenekler":["tv_ekran","ses_cikis","izin"],"ag":[{"ad":"wlan0","mac":"","ip":"192.168.1.102",
		"cidr":"192.168.1.102/24","kablolu":false}],"android":{"uygulama":"0.1.0","paket":"com.ubden.maestro.tv",
		"model":"AFTBR92D74","uretici":"Amazon","android":"11","sdk":30,"abi":["armeabi-v7a","armeabi"],
		"ekran":{"genislik":1920,"yukseklik":1080,"yogunluk":320,"olcek":2},
		"webview":{"paket":"com.amazon.webview.chromium","surum":"130.0.0.0","ua":"Mozilla/5.0"},
		"keystore":"donanim","ekran_acik":false,"on_planda":true,"arka_plan_ses":false,"sayfa":{"webgl":true,"kare":41.5},"tani":{"zaman":"2026-12-01T20:00:00Z","webgl":{"var":false}},
		"surum_kodu":3,"derleme":"yayin","imza":"9f2c1a2b","yoklama":{"usb":[{"vid":"0c45","pid":"636f"}]}}}}`
	m, err := Coz([]byte(ham))
	if err != nil {
		t.Fatal(err)
	}
	mh, ok := m.(*Merhaba)
	if !ok || mh.Bilgi.OS != OSAndroid || mh.Bilgi.Android == nil {
		t.Fatalf("android merhabasi cozulemedi: %#v", m)
	}
	a := mh.Bilgi.Android
	if a.Paket != TvPaketAdi || a.SDK != 30 || a.Ekran == nil || a.Ekran.Genislik != 1920 || a.WebView == nil || a.Keystore != "donanim" {
		t.Fatalf("android alanlari: %#v", a)
	}
	if a.EkranAcik == nil || *a.EkranAcik || a.OnPlanda == nil || !*a.OnPlanda || a.ArkaPlanSes == nil || *a.ArkaPlanSes {
		t.Fatalf("ekran/on plan/arka plan sesi: %v %v %v", a.EkranAcik, a.OnPlanda, a.ArkaPlanSes)
	}
	if string(a.Sayfa) != `{"webgl":true,"kare":41.5}` || !strings.Contains(string(a.Tani), `"webgl":{"var":false}`) {
		t.Fatalf("sayfa/tani ham kalmali: %s %s", a.Sayfa, a.Tani)
	}
	// 2026-12-02 gece (uygulama 0.1.2): surum kodu, derleme, imza ve aygit yoklamasi (ham) korunur
	if a.SurumKodu != 3 || a.Derleme != "yayin" || a.Imza != "9f2c1a2b" || string(a.Yoklama) != `{"usb":[{"vid":"0c45","pid":"636f"}]}` {
		t.Fatalf("surum/yoklama alanlari: %d %q %q %s", a.SurumKodu, a.Derleme, a.Imza, a.Yoklama)
	}
	if !reflect.DeepEqual(mh.Bilgi.Yetenekler, []string{YetenekTvEkran, YetenekSesCikis, YetenekIzin}) {
		t.Fatalf("yetenekler: %v", mh.Bilgi.Yetenekler)
	}
	// Gidis-donus: merkez kaydi (ajanlar.json) ve /yerel/ajanlar alanlari kaybetmez.
	veri, err := Kodla(mh)
	if err != nil {
		t.Fatal(err)
	}
	geri, err := Coz(veri)
	if err != nil || !reflect.DeepEqual(mh, geri) {
		t.Fatalf("gidis-donus farkli: %v\n%#v\n%#v", err, mh, geri)
	}
	// Alan yoksa yazilmaz (Windows/Linux ajaninin bilgisi degismez).
	b, _ := json.Marshal(Bilgi{OS: "windows"})
	if strings.Contains(string(b), "android") {
		t.Fatalf("bos android yazilmamali: %s", b)
	}
}
