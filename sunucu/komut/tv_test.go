package komut

import (
	"bytes"
	"errors"
	"strings"
	"testing"

	"github.com/ubden/maestro/protokol"
)

func TestTvCikisKodlari(t *testing.T) {
	for kodAdi, bek := range map[string]int{
		protokol.HataTvYok: CikisTvYok, protokol.HataOnayBekleniyor: CikisTvOnayBekleniyor, protokol.HataOnayReddedildi: CikisTvEslesmeYok,
		protokol.HataEslesmeYok: CikisTvEslesmeYok, protokol.HataCihazBulunamadi: CikisTvBulunamadi, protokol.HataAdbKapali: CikisTvBulunamadi,
		protokol.HataAsciiDisi: CikisTvAsciiDisi, protokol.HataPaketYok: CikisTvPaketYok, protokol.HataTvKomut: CikisTvKomutHatasi,
		protokol.HataKurulumBasarisiz: CikisTvKomutHatasi, protokol.HataKorunanPaket: CikisTvKorunanPaket, protokol.HataOrtakAgYok: CikisOrtakAgYok,
		protokol.HataAgDisi: CikisOrtakAgYok, protokol.HataTLSGerekli: CikisDesteklenmiyor, protokol.HataGecersizArg: CikisKullanim,
		protokol.HataZamanAsimi: CikisZamanAsimi, protokol.HataCevrimdisi: CikisCevrimdisi,
		protokol.HataSeciciAcik: CikisTvSecici, protokol.HataKorumaliEkran: CikisTvKorumali,
		protokol.HataImzaUyusmuyor: CikisTvImza, protokol.HataIslemciUyumsuz: CikisTvIslemci, protokol.HataApkGecersiz: CikisKullanim,
		protokol.HataCihazUlasilamiyor: CikisTvUlasilamiyor,
	} {
		_, err := tvKodu(&protokol.Bitti{Kod: -1, Hata: kodAdi})
		var h *hata
		if !errors.As(err, &h) || h.kod != bek {
			t.Fatalf("%s: %v (beklenen %d)", kodAdi, err, bek)
		}
	}
	if k, err := tvKodu(&protokol.Bitti{}); k != 0 || err != nil {
		t.Fatal("başarı")
	}
	// kodlar çakışmaz: Aşama 9'unkilerin üstünde
	gorulen := map[int]bool{}
	for _, k := range []int{CikisTvYok, CikisTvOnayBekleniyor, CikisTvEslesmeYok, CikisTvBulunamadi, CikisTvAsciiDisi, CikisTvPaketYok, CikisTvKomutHatasi, CikisTvKorunanPaket,
		CikisTvSecici, CikisTvKorumali, CikisTvImza, CikisTvIslemci, CikisKorunanPencere, CikisTvUlasilamiyor} {
		if k <= CikisDegistirici || k > 125 || gorulen[k] {
			t.Fatalf("çıkış kodu %d aralık dışı ya da yinelenmiş", k)
		}
		gorulen[k] = true
	}
}

func TestTvSonucMetinleri(t *testing.T) {
	var b bytes.Buffer
	tvSonucYaz(&b, protokol.TvDurum, &protokol.TvSonuc{Kayit: &protokol.TvCihazi{Ad: "Salon TV"}, Durum: &protokol.TvDurumu{Guc: protokol.TvGucUyanik, OnPlan: "com.amazon.firebat",
		Oynatma: &protokol.TvOynatma{Paket: "com.amazon.firebat", Durum: protokol.TvOynatmaOynuyor, DurumKodu: 3, KonumMs: 1036849}}})
	if !strings.Contains(b.String(), "oynuyor 17:16 (com.amazon.firebat)") {
		t.Fatal(b.String())
	}
	// eski ajanin sectigi anlamsiz oturum yazilmaz (0.7.6: ana ekranda "durdu 0:00 (com.netflix.ninja)")
	for _, d := range []struct {
		durum, on string
		kod       int
		bek       string
	}{{protokol.TvOynatmaDurdu, "com.amazon.tv.launcher", 1, ""}, {protokol.TvOynatmaDurdu, "com.netflix.ninja", 1, ""},
		{protokol.TvOynatmaDuraklatildi, "com.amazon.tv.launcher", 2, ""}, {protokol.TvOynatmaDuraklatildi, "com.netflix.ninja", 2, " · duraklatıldı 1:01 (com.netflix.ninja)"},
		{protokol.TvOynatmaArabellek, "com.amazon.tv.launcher", 6, " · arabelleğe alıyor 1:01 (com.netflix.ninja)"}} {
		b.Reset()
		tvSonucYaz(&b, protokol.TvDurum, &protokol.TvSonuc{Kayit: &protokol.TvCihazi{Ad: "Salon TV"}, Durum: &protokol.TvDurumu{Guc: protokol.TvGucUyanik, OnPlan: d.on,
			Oynatma: &protokol.TvOynatma{Paket: "com.netflix.ninja", Durum: d.durum, DurumKodu: d.kod, KonumMs: 61000}}})
		if bek := "Salon TV: uyanık · ön planda " + d.on + " · ses bilinmiyor" + d.bek + "\n"; b.String() != bek {
			t.Fatalf("%s/%s: %q (beklenen %q)", d.durum, d.on, b.String(), bek)
		}
	}
	durum := &protokol.TvDurumu{OnPlan: "com.amazon.tv.launcher", Oynatma: &protokol.TvOynatma{Paket: "com.netflix.ninja", Durum: protokol.TvOynatmaDurdu, DurumKodu: 1}}
	if tvOynatmaSuz(durum); durum.Oynatma != nil {
		t.Fatal("JSON çıktısı için de süzülmeli")
	}
	tvOynatmaSuz(nil)
	b.Reset()
	tvSonucYaz(&b, protokol.TvDurum, &protokol.TvSonuc{Durum: &protokol.TvDurumu{Guc: protokol.TvGucUyanik, OnPlan: "android", Secici: true}})
	if !strings.Contains(b.String(), "“Bununla aç” penceresi") || strings.Contains(b.String(), "oynuyor") {
		t.Fatal(b.String())
	}
	if tvKonumMetni(3723000) != "1:02:03" || tvKonumMetni(-1) != "" || tvKonumMetni(0) != "0:00" {
		t.Fatal(tvKonumMetni(3723000))
	}
	if m := tvOynatmaMetni(&protokol.TvOynatma{Paket: "a.b", Durum: protokol.TvOynatmaDuraklatildi, DurumKodu: 2, KonumMs: -1}); m != "duraklatıldı (a.b)" {
		t.Fatal(m)
	}
	b.Reset()
	kapali := false
	tvSonucYaz(&b, protokol.TvYaz, &protokol.TvSonuc{Karakter: 5, KlavyeAcik: &kapali})
	if !strings.Contains(b.String(), "5 karakter gönderildi") || !strings.Contains(b.String(), "tv ekran") || !strings.Contains(b.String(), "klavyesi kapalıydı") || strings.Contains(b.String(), "yazıldı") {
		t.Fatal(b.String())
	}
	b.Reset()
	tvSonucYaz(&b, protokol.TvBaglanti, &protokol.TvSonuc{Paket: "com.amazon.firebat", OnPlan: "com.amazon.firebat"})
	if !strings.Contains(b.String(), "adres açıldı: com.amazon.firebat") {
		t.Fatal(b.String())
	}
	b.Reset()
	imza := strings.Repeat("ab", 32)
	tvSonucYaz(&b, protokol.TvKur, &protokol.TvSonuc{Kayit: &protokol.TvCihazi{Ad: "Salon TV"}, Paket: "com.nvidia.geforcenow", Cikti: "Success", Imza: imza,
		Parcalar: []string{"base.apk", "split_config.armeabi_v7a.apk"}, Atlanan: []string{"split_ozellik.apk"}})
	if !strings.Contains(b.String(), "Salon TV: kuruldu: com.nvidia.geforcenow · Success") || !strings.Contains(b.String(), "parçalar (2): base.apk, split_config.armeabi_v7a.apk") ||
		!strings.Contains(b.String(), "alınmayan (tanınmayan) parçalar: split_ozellik.apk") || !strings.Contains(b.String(), "imza sertifikası (SHA-256): "+imza) {
		t.Fatal(b.String())
	}
	b.Reset()
	tvSonucYaz(&b, protokol.TvKur, &protokol.TvSonuc{Cikti: "Success", ImzaOkunamadi: "APK imza bloğu (v2/v3) yok"})
	if !strings.Contains(b.String(), "imza sertifikası: okunamadı (APK imza bloğu (v2/v3) yok)") || strings.Contains(b.String(), "parçalar") ||
		!strings.Contains(b.String(), ": kuruldu: (paket adı: güncelleme ya da bilinmiyor) · Success") {
		t.Fatal(b.String())
	}
	// var olan uygulamanin uzerine kurulum (0.7.7 ajani paket adini manifestten bulur)
	b.Reset()
	tvSonucYaz(&b, protokol.TvKur, &protokol.TvSonuc{Kayit: &protokol.TvCihazi{Ad: "Salon TV"}, Paket: "com.nvidia.geforcenow", Guncellendi: true, Cikti: "Success"})
	if !strings.HasPrefix(b.String(), "Salon TV: güncellendi: com.nvidia.geforcenow · Success\n") {
		t.Fatal(b.String())
	}
}

func TestTvKullanimHatalari(t *testing.T) {
	for _, arg := range [][]string{{"tv", "bilinmez"}, {"tv", "ekle"}, {"tv", "tus", "salon"}, {"tv", "ac", "salon"}, {"tv", "ses", "salon"},
		{"tv", "ses", "salon", "ayarla", "x"}, {"tv", "yaz", "salon"}, {"tv", "bul", "fazla"}, {"tv", "ekle", "1.2.3.4", "--bekle", "500"},
		{"tv", "ac", "salon", "netflix", "--uygulama", "prime"}, {"tv", "baglanti", "salon", "--uygulama", "prime"},
		{"tv", "kur", "salon", "a.apkm", "--imza", "1234"}, {"tv", "kur", "salon", "a.apkm", "--diller", "türkçe"}, {"tv", "kur", "salon", "a.apkm", "--diller", ","},
		{"tv", "ac", "salon", "netflix", "--imza", strings.Repeat("a", 64)}, {"tv", "uygulamalar", "salon", "--diller", "tr"},
		// kayitli cihaza ajan yetkilendirme --uzerinden ister; --ad yalniz adresle eklemede
		{"tv", "ekle", "Salon TV"}, {"tv", "ekle", "Salon TV", "--uzerinden", "SENSEI", "--ad", "Yeni"}} {
		var out, errc bytes.Buffer
		if kod := Calistir(arg, &out, &errc); kod != CikisKullanim {
			t.Fatalf("%v: %d %s", arg, kod, errc.String())
		}
	}
	var out, errc bytes.Buffer
	if kod := Calistir([]string{"tv", "tus", "--liste"}, &out, &errc); kod != 0 || !strings.Contains(out.String(), "ana_ekran") {
		t.Fatalf("%d %s", kod, out.String())
	}
	out.Reset()
	if kod := Calistir([]string{"tv", "yardim"}, &out, &errc); kod != 0 || !strings.Contains(out.String(), "HER ZAMAN onay kartı") ||
		!strings.Contains(out.String(), "tv ekle <cihaz> --uzerinden A") || !strings.Contains(out.String(), "110 televizyon kapalı") {
		t.Fatal(out.String())
	}
	for ifade, bek := range map[string]bool{"192.0.2.102": true, "192.0.2.102:5555": true, "Salon TV": false, "tv_0123456789ab": false, "salon": false, "::1": false} {
		if tvAdresGibi(ifade) != bek {
			t.Fatalf("%q", ifade)
		}
	}
}
