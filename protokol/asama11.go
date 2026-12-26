package protokol

import (
	"encoding/json"
	"strings"
)

// Bu dosya Asama 11 (Fire TV uygulamasi, 2026-12-01) eklerini tutar. Hepsi
// eklemelidir: eski merkez bilgi.android alanini tanimaz ve sessizce atar
// (ajan yine baglanir, masa bileti alir); eski ajan alani hic yazmaz.
//
// Televizyona kurulan Android uygulamasi (paket TvPaketAdi) merkeze ayni
// protokolle ajan olarak baglanir: eslestirme koduyla kayit, WebSocket,
// merhaba/bilgi, masa_bilet_iste, veda. Gorev CALISTIRMAZ (kabuk, dosya,
// claude yok): yalniz "ekran + hoparlor" ucudur; her gorev "desteklenmiyor"
// ile biter. Ayrinti: PROTOKOL.md "Android ucu: televizyon uygulamasi",
// tv/BENIOKU.md.

const (
	// OSAndroid, bilgi.os degeridir (Android ucunda).
	OSAndroid = "android"
	// TvPaketAdi, televizyon uygulamasinin Android paket adidir.
	TvPaketAdi = "com.ubden.maestro.tv"
	// TvSurumOneki, televizyon uygulamasinin merhaba.surum onekidir ("tv-0.1.1").
	TvSurumOneki = "tv-"

	// YetenekTvEkran, ajanin televizyonda Maestro'nun TV kipi sayfasini
	// (panel /masa/tv) gosterdigini soyler. Panel bu yetenegi bildiren
	// ajanin masa baglantisini "yalniz gosterir" sayar: onay ve soz kabul
	// etmez, telefon bildirimlerini bastirmaz, "sahibi basinda" saymaz.
	YetenekTvEkran = "tv_ekran"
	// YetenekSesCikis, ajanin Maestro'nun sesini kendi hoparloründen
	// calabildigini soyler (panelde MAESTRO_TV_SES acikken ses oraya da gider).
	YetenekSesCikis = "ses_cikis"

	// AndroidSayfaSiniri ve AndroidTaniSiniri, uygulamanin bilgi.android
	// icinde yolladigi sayfa durumu ve tani sonucu icin ust sinirdir
	// (kodlanmis JSON bayt). Uygulama asani kirpar; merkez denetlemez.
	AndroidSayfaSiniri = 4 << 10
	AndroidTaniSiniri  = 16 << 10
	// AndroidYoklamaSiniri (2026-12-02 gece), bilgi.android.yoklama icin ust
	// sinirdir (kodlanmis JSON bayt); uygulama asani kirpar.
	AndroidYoklamaSiniri = 8 << 10
)

// AyriSurumluMu (2026-12-02), ajanin surumunun merkezin ajan surum akisindan
// (imzali bildirim, kendini guncelleme; Asama 4) bagimsiz oldugunu soyler:
// televizyon uygulamasi ("tv-" onekli surum, os android) `maestro-ajan tv kur`
// ile guncellenir. Merkez bu ajana guncelleme_var ipucu ve guncelle gorevi
// yollamaz; liste ve konsol "guncelleme var" demez.
func AyriSurumluMu(b Bilgi, surum string) bool {
	return b.OS == OSAndroid || b.Android != nil || strings.HasPrefix(surum, TvSurumOneki)
}

// AndroidBilgisi, bilgi.android alanidir (yalniz Android ucunda).
type AndroidBilgisi struct {
	// Uygulama, uygulamanin surumudur (versionName); merhaba.surum ise
	// "tv-" onekiyle ayni degeri tasir.
	Uygulama string `json:"uygulama"`
	// SurumKodu, Derleme, Imza (2026-12-02 gece, uygulama 0.1.2): versionCode;
	// derleme turu ("yayin": gercek anahtarla imzali, "deneme": hata ayiklama
	// anahtari); imza sertifikasinin SHA-256'si (64 kucuk hex, `tv kur --imza`
	// ile ayni bicim). Gizli deger degildir.
	SurumKodu int    `json:"surum_kodu,omitempty"`
	Derleme   string `json:"derleme,omitempty"`
	Imza      string `json:"imza,omitempty"`
	// Paket, uygulamanin paket adidir (TvPaketAdi).
	Paket string `json:"paket,omitempty"`
	// Model, Uretici, Cihaz: Build.MODEL, Build.MANUFACTURER, Build.DEVICE.
	Model   string `json:"model,omitempty"`
	Uretici string `json:"uretici,omitempty"`
	Cihaz   string `json:"cihaz,omitempty"`
	// Android ve SDK: Build.VERSION.RELEASE ve SDK_INT. Yapi: Build.DISPLAY
	// (Fire OS'ta yapi adi; Fire OS surumu ayrica okunamaz).
	Android string `json:"android,omitempty"`
	SDK     int    `json:"sdk,omitempty"`
	Yapi    string `json:"yapi,omitempty"`
	// ABI, Build.SUPPORTED_ABIS (ilk tercih edilen).
	ABI []string `json:"abi,omitempty"`
	// Ekran, fiziksel piksel ve yogunluk.
	Ekran *AndroidEkran `json:"ekran,omitempty"`
	// WebView, sistemin WebView paketi (Fire OS'ta Amazon WebView) ve
	// varsayilan user-agent'i.
	WebView *AndroidWebView `json:"webview,omitempty"`
	// Keystore, kimligi koruyan anahtarin nerede durdugu: "donanim",
	// "yazilim" ya da "bilinmiyor".
	Keystore string `json:"keystore,omitempty"`
	// EkranAcik, OnPlanda, ArkaPlanSes (2026-12-01, "arka planda bagli
	// dursun" karari): televizyonun ekrani acik mi (kapaliyken ajan bagli
	// kalir, uyku vedasi yollanmaz), Maestro sayfasi su an gorunuyor mu,
	// sayfa gorunmezken sesi calan yerli istemci panele bagli mi. Yalniz
	// Android ucu yazar.
	EkranAcik   *bool `json:"ekran_acik,omitempty"`
	OnPlanda    *bool `json:"on_planda,omitempty"`
	ArkaPlanSes *bool `json:"arka_plan_ses,omitempty"`
	// Sayfa, TV sayfasinin son bildirdigi durumdur (WebGL, cizici, cekirdek
	// kipi 3B/2B, kare hizi, ses baglami). Bicim uygulamanindir; en cok
	// AndroidSayfaSiniri bayt.
	Sayfa json.RawMessage `json:"sayfa,omitempty"`
	// Tani, son "Tani" ekraninin sonucudur (WebView, WebGL, Web Audio,
	// WebSocket, three.js kare hizi, merkez baglantisi...). Bicim
	// uygulamanindir; en cok AndroidTaniSiniri bayt.
	Tani json.RawMessage `json:"tani,omitempty"`
	// Yoklama (2026-12-02 gece, uygulama 0.1.2): izin gerektirmeyen aygit
	// yoklamasi (ses giris aygitlari, kameralar, takili USB aygitlari, sistem
	// ozellikleri, mikrofon/kamera izninin durumu) ve Tani ekraninda elle
	// baslatilan denemelerin son sonuclari (mikrofon_denemesi, kamera_denemesi,
	// webview). Yalniz olcum ve aygit adlari; ses ya da goruntu yok. Bicim
	// uygulamanindir; en cok AndroidYoklamaSiniri bayt.
	Yoklama json.RawMessage `json:"yoklama,omitempty"`
}

// AndroidEkran, ekran olculeridir.
type AndroidEkran struct {
	Genislik  int     `json:"genislik"`
	Yukseklik int     `json:"yukseklik"`
	Yogunluk  int     `json:"yogunluk,omitempty"` // dpi
	Olcek     float64 `json:"olcek,omitempty"`    // density (xhdpi: 2)
	Yenileme  float64 `json:"yenileme,omitempty"` // Hz
}

// AndroidWebView, sistem WebView'inin kimligidir.
type AndroidWebView struct {
	Paket string `json:"paket,omitempty"`
	Surum string `json:"surum,omitempty"`
	UA    string `json:"ua,omitempty"`
}
