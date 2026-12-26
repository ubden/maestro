package sinama

import (
	"context"
	"encoding/json"
	"net"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/ubden/maestro/ajan/adb/sahteadb"
	"github.com/ubden/maestro/ajan/istemci"
	"github.com/ubden/maestro/ajan/kumanda"
	"github.com/ubden/maestro/protokol"
)

// Asama 13.8 uctan uca: cihazlar arasi firlatma. Gercek merkez (sahte S3) +
// gercek ajan istemcileri. Kaynak ajanin el kontrolu yerine istemcinin
// Firlat/FirlatHedefleri islevleri cagrilir (servis de bunlari cagirir).
// Alici "Büşra PC" Windows gibi bildirilir: kumanda sahte arkalidir (girdi
// yok, kaydedilir), bildirim gorevi kaydedilir. "SENSEI" Linux gibi
// bildirilir (0.7.18: hicbir sey almaz, listede yok). Metin alicinin
// panosuna degil Indirilenler'e .txt olarak gider. Televizyon sahte Fire TV'dir.

type bildirimKaydi struct {
	mu   sync.Mutex
	l    []protokol.BildirimArg
	kapi func() // nil degilse siradaki bildirim once bunu cagirir (bir kez): gonderimi alicida bekletmek icin
}

func (b *bildirimKaydi) yurut(_ context.Context, ham json.RawMessage, _ istemci.CiktiYaz) (int, string, any) {
	var a protokol.BildirimArg
	if json.Unmarshal(ham, &a) != nil || protokol.BildirimDenetle(a) != nil {
		return -1, protokol.HataGecersizArg, nil
	}
	b.mu.Lock()
	kapi := b.kapi
	b.kapi = nil
	b.mu.Unlock()
	if kapi != nil {
		kapi()
	}
	b.mu.Lock()
	b.l = append(b.l, a)
	b.mu.Unlock()
	return 0, "", nil
}

func (b *bildirimKaydi) son() (protokol.BildirimArg, int) {
	b.mu.Lock()
	defer b.mu.Unlock()
	if len(b.l) == 0 {
		return protokol.BildirimArg{}, 0
	}
	return b.l[len(b.l)-1], len(b.l)
}

func TestFirlatma(t *testing.T) {
	o, s3 := yeniAktarimOrtami(t)
	klKaynak, klBusra, klSensei := klasorler(t), klasorler(t), klasorler(t)
	kaynak := o.ajanBaslat("", "Ana PC", klasorlu(klKaynak))

	// Alici Windows ajani: kumanda (kisayol) + bildirim.
	ks := kumanda.YeniSahte()
	km := kumanda.Yeni(kumanda.Ayar{Arka: ks, KilitBekleme: time.Second})
	t.Cleanup(km.Kapat)
	bk := &bildirimKaydi{}
	busra := o.ajanBaslat("", "Büşra PC", klasorlu(klBusra), func(a *istemci.Ayar) {
		a.OturumIsleri = true
		g := km.IstemciGorevleri()
		g[protokol.TurBildirim] = bk.yurut
		a.OturumGorevleri = g
		a.Kilitle = func() error { return nil }
		a.BilgiDuzenle = func(b *protokol.Bilgi) { b.OS = "windows" }
	})
	// Eski Windows ajani: kisayol var, bildirim yok -> hedef olmaz.
	km2 := kumanda.Yeni(kumanda.Ayar{Arka: kumanda.YeniSahte(), KilitBekleme: time.Second})
	t.Cleanup(km2.Kapat)
	eski := o.ajanBaslat("", "Eski PC", func(a *istemci.Ayar) {
		a.OturumIsleri = true
		a.OturumGorevleri = km2.IstemciGorevleri()
		a.BilgiDuzenle = func(b *protokol.Bilgi) { b.OS = "windows" }
	})
	sensei := o.ajanBaslat("", "SENSEI", klasorlu(klSensei), func(a *istemci.Ayar) {
		a.BilgiDuzenle = func(b *protokol.Bilgi) { b.OS = "linux" }
	})
	// Televizyon: sahte Fire TV, TV Ajani uzerinden kayitli.
	d := sahteTV(t, sahteadb.Ayar{Onay: sahteadb.OnayKabul})
	kart := protokol.AgArayuzu{Ad: "sinama", Mac: "02:00:00:00:00:41", IP: "127.0.0.1", CIDR: "127.0.0.0/8"}
	o.ajanBaslat("", "TV Ajani", tvAjanAyari(kart, d.Sunucu.Port(), []net.IP{net.IPv4(127, 0, 0, 1).To4()}))
	var ekle protokol.TvSonuc
	if kod, errc := o.tvJSON(&ekle, "ekle", d.Sunucu.Adres(), "--ad", "Salon TV"); kod != 0 || ekle.Kayit == nil {
		t.Fatalf("tv ekle %d %s", kod, errc)
	}
	tvID := ekle.Kayit.ID

	ctx := context.Background()
	firlat := func(hedef string, ic protokol.FirlatIcerik) *protokol.FirlatSonuc {
		t.Helper()
		s, err := kaynak.ist.Firlat(ctx, protokol.FirlatIste{Hedef: hedef, Icerik: ic, Hareket: protokol.FirlatHareketHalka})
		if err != nil {
			t.Fatalf("firlat: %v", err)
		}
		return s
	}

	t.Run("el izni kapalıyken liste ve gönderim reddedilir", func(t *testing.T) {
		o.izinVer(kaynak.kimlik.AjanID, protokol.AjanIzinleri{Masa: true, Dinleme: true, El: false})
		h, err := kaynak.ist.FirlatHedefleri(ctx)
		if err != nil || h.Hata != protokol.HataFirlatIzinYok || len(h.Hedefler) != 0 {
			t.Fatalf("%+v %v", h, err)
		}
		if s := firlat(busra.kimlik.AjanID, protokol.FirlatIcerik{Tur: protokol.FirlatBaglanti, Baglanti: "https://ornek.com/"}); s.Hata != protokol.HataFirlatIzinYok {
			t.Fatalf("%+v", s)
		}
		if strings.Contains(strings.Join(ks.Kayitlar(), "\n"), "ornek.com") {
			t.Fatal("izin kapalıyken alıcıda bağlantı açıldı")
		}
		o.izinVer(kaynak.kimlik.AjanID, protokol.TumuAcik())
	})

	t.Run("hedefler: kaynak, bildirimsiz Windows ajanı ve Linux yok; TV yalnız bağlantı", func(t *testing.T) {
		h, err := kaynak.ist.FirlatHedefleri(ctx)
		if err != nil || h.Hata != "" {
			t.Fatalf("%+v %v", h, err)
		}
		kabul := map[string][]string{}
		for _, x := range h.Hedefler {
			kabul[x.Ad] = x.Kabul
		}
		if _, var_ := kabul["Ana PC"]; var_ {
			t.Fatal("kaynak kendine hedef")
		}
		if _, var_ := kabul["Eski PC"]; var_ {
			t.Fatal("bildirim gösteremeyen Windows ajanı hedef")
		}
		if _, var_ := kabul["SENSEI"]; var_ {
			t.Fatal("Linux ajanı hedef listesinde")
		}
		if strings.Join(kabul["Büşra PC"], ",") != "baglanti,metin,dosya" || strings.Join(kabul["Salon TV"], ",") != "baglanti" {
			t.Fatalf("%v", kabul)
		}
		if h.Hedefler[len(h.Hedefler)-1].Tur != protokol.FirlatHedefTv {
			t.Fatal("televizyon ajanlardan sonra gelmeli")
		}
	})

	t.Run("bağlantı → Büşra PC: tarayıcıda açılır, görünür bildirim", func(t *testing.T) {
		s := firlat(busra.kimlik.AjanID, protokol.FirlatIcerik{Tur: protokol.FirlatBaglanti, Baglanti: "https://ornek.com/yol?belirtec=GIZLI"})
		if s.Hata != "" || s.HedefAd != "Büşra PC" || s.Ozet != "bağlantı açıldı" || !s.Bildirildi {
			t.Fatalf("%+v", s)
		}
		if !strings.Contains(strings.Join(ks.Kayitlar(), "\n"), "uygulama ac https://ornek.com/yol?belirtec=GIZLI") {
			t.Fatalf("açılmadı: %v", ks.Kayitlar())
		}
		b, _ := bk.son()
		if !strings.Contains(b.Baslik, "Ana PC") || !strings.Contains(b.Metin, "Bağlantı açıldı: https://ornek.com/yol (sorgu gizli)") || strings.Contains(b.Metin, "GIZLI") {
			t.Fatalf("bildirim: %+v", b)
		}
		if strings.Contains(o.merkezGunluk.String(), "GIZLI") {
			t.Fatal("bağlantının sorgusu merkez günlüğünde")
		}
	})

	t.Run("metin → Büşra PC: panoya yazılmaz, İndirilenler'e .txt; metin kayıtlara yazılmaz", func(t *testing.T) {
		gizli := "Gizli pano metni 4242\nikinci satır: çğış"
		_ = ks.PanoYaz("Büşra'nın kendi panosu")
		s := firlat(busra.kimlik.AjanID, protokol.FirlatIcerik{Tur: protokol.FirlatMetin, Metin: gizli})
		if s.Hata != "" || !strings.Contains(s.Ozet, "metin dosya olarak İndirilenler'e kondu: Maestro metni - Ana PC - ") || !s.Bildirildi {
			t.Fatalf("%+v", s)
		}
		if p, _ := ks.PanoOku(); p != "Büşra'nın kendi panosu" {
			t.Fatalf("alıcının panosu değişti: %q", p)
		}
		ad := strings.TrimPrefix(s.Ozet, "metin dosya olarak İndirilenler'e kondu: ")
		if !strings.HasSuffix(ad, ".txt") {
			t.Fatalf("ad %q", ad)
		}
		ham, err := os.ReadFile(filepath.Join(klBusra[protokol.KokIndirilenler], ad))
		if err != nil || string(ham) != string([]byte{0xEF, 0xBB, 0xBF})+gizli {
			t.Fatalf("dosya: %v %q", err, ham)
		}
		if b, _ := bk.son(); !strings.Contains(b.Metin, "Metin dosya olarak geldi (40 karakter): Maestro metni - Ana PC") || strings.Contains(b.Metin, "Gizli") {
			t.Fatalf("bildirim: %+v", b)
		}
		if len(busra.acilanlar()) != 0 {
			t.Fatal("alıcıda dosya açıldı")
		}
		for ad, metin := range map[string]string{"merkez günlüğü": o.merkezGunluk.String(), "kullanım": o.kullanimKaydi(), "görev dosyaları": o.gorevDosyalari()} {
			if strings.Contains(metin, "Gizli pano") {
				t.Fatalf("metin %s içinde", ad)
			}
		}
		bekle(t, 5*time.Second, "S3 temizlendi", func() bool { return len(s3.Anahtarlar()) == 0 })
	})

	t.Run("dosya → Büşra PC: İndirilenler'e, açılmaz, S3'te kalmaz; Linux'a gönderilmez", func(t *testing.T) {
		veri := icerik(3000, 7) // cok parcali yukleme (tek parca siniri 1000)
		yol := filepath.Join(klKaynak[protokol.KokMasaustu], "rapor 2026.pdf")
		if err := os.WriteFile(yol, veri, 0o600); err != nil {
			t.Fatal(err)
		}
		s := firlat(busra.kimlik.AjanID, protokol.FirlatIcerik{Tur: protokol.FirlatDosya, Yol: yol})
		if s.Hata != "" || !strings.Contains(s.Ozet, "rapor 2026.pdf") || !s.Bildirildi {
			t.Fatalf("%+v", s)
		}
		ham, err := os.ReadFile(filepath.Join(klBusra[protokol.KokIndirilenler], "rapor 2026.pdf"))
		if err != nil || ozet(ham) != ozet(veri) {
			t.Fatalf("alıcıda yok ya da bozuk: %v", err)
		}
		if b, _ := bk.son(); !strings.Contains(b.Metin, "Dosya geldi: rapor 2026.pdf (İndirilenler; açılmadı)") {
			t.Fatalf("bildirim: %+v", b)
		}
		if len(busra.acilanlar()) != 0 {
			t.Fatal("alıcıda dosya açıldı")
		}
		s = firlat(sensei.kimlik.AjanID, protokol.FirlatIcerik{Tur: protokol.FirlatDosya, Yol: yol})
		if s.Hata != protokol.HataIcerikDesteklenmiyor || !strings.Contains(s.Neden, "yalnız Windows") {
			t.Fatalf("SENSEI: %+v", s)
		}
		if _, err := os.Stat(filepath.Join(klSensei[protokol.KokIndirilenler], "rapor 2026.pdf")); err == nil {
			t.Fatal("Linux'a dosya gitti")
		}
		bekle(t, 5*time.Second, "S3 temizlendi", func() bool { return len(s3.Anahtarlar()) == 0 })
	})

	t.Run("bağlantı → Salon TV: tv baglanti ile açılır", func(t *testing.T) {
		d.Sunucu.KomutlariSil()
		s := firlat(tvID, protokol.FirlatIcerik{Tur: protokol.FirlatBaglanti, Baglanti: "https://ornek.com/video"})
		if s.Hata != "" || s.HedefAd != "Salon TV" || !strings.HasPrefix(s.Ozet, "bağlantı açıldı") {
			t.Fatalf("%+v", s)
		}
		if !strings.Contains(strings.Join(d.Sunucu.Komutlar(), "\n"), "https://ornek.com/video") {
			t.Fatalf("televizyona gitmedi: %v", d.Sunucu.Komutlar())
		}
		if k := o.kullanimKaydi(); !strings.Contains(k, `"kaynak":"firlat:Ana PC"`) {
			t.Fatalf("kullanım kaydında kaynak yok:\n%s", k)
		}
	})

	t.Run("hedefin almadığı içerik, geçersiz içerik ve hedef reddedilir", func(t *testing.T) {
		for _, d := range []struct {
			hedef string
			ic    protokol.FirlatIcerik
			hata  string
		}{
			{tvID, protokol.FirlatIcerik{Tur: protokol.FirlatMetin, Metin: "x"}, protokol.HataIcerikDesteklenmiyor},
			{sensei.kimlik.AjanID, protokol.FirlatIcerik{Tur: protokol.FirlatBaglanti, Baglanti: "https://ornek.com/"}, protokol.HataIcerikDesteklenmiyor},
			{sensei.kimlik.AjanID, protokol.FirlatIcerik{Tur: protokol.FirlatMetin, Metin: "x"}, protokol.HataIcerikDesteklenmiyor},
			{eski.kimlik.AjanID, protokol.FirlatIcerik{Tur: protokol.FirlatBaglanti, Baglanti: "https://ornek.com/"}, protokol.HataIcerikDesteklenmiyor},
			{busra.kimlik.AjanID, protokol.FirlatIcerik{Tur: protokol.FirlatBaglanti, Baglanti: "javascript:alert(1)"}, protokol.HataIcerikGecersiz},
			{busra.kimlik.AjanID, protokol.FirlatIcerik{Tur: protokol.FirlatBaglanti, Baglanti: "file:///C:/Windows/notepad.exe"}, protokol.HataIcerikGecersiz},
			{busra.kimlik.AjanID, protokol.FirlatIcerik{Tur: protokol.FirlatDosya, Yol: "rapor*.pdf"}, protokol.HataIcerikGecersiz},
			{busra.kimlik.AjanID, protokol.FirlatIcerik{Tur: protokol.FirlatDosya, Yol: "goreli/yol.txt"}, protokol.HataIcerikGecersiz},
			{kaynak.kimlik.AjanID, protokol.FirlatIcerik{Tur: protokol.FirlatBaglanti, Baglanti: "https://ornek.com/"}, protokol.HataHedefYok},
			{"aj_ffffffffffff", protokol.FirlatIcerik{Tur: protokol.FirlatBaglanti, Baglanti: "https://ornek.com/"}, protokol.HataHedefYok},
		} {
			if s := firlat(d.hedef, d.ic); s.Hata != d.hata {
				t.Errorf("%s %s: %+v (beklenen %s)", d.hedef, d.ic.Tur, s, d.hata)
			}
		}
		if r := eski.acilanlar(); len(r) != 0 {
			t.Fatal("eski ajanda bir şey açıldı")
		}
	})

	t.Run("gönderim sürerken ikincisi meşgul; sonucu gelince yenisi hemen geçer", func(t *testing.T) {
		// Ilk gonderim alicinin bildirim gorevinde bekletilir: merkez o sirada
		// kaynagin kilidini tutar (is surer), ikinci gonderim mesgul alir.
		basladi, birak := make(chan struct{}), make(chan struct{})
		var birakBir sync.Once
		t.Cleanup(func() { birakBir.Do(func() { close(birak) }) })
		bk.mu.Lock()
		bk.kapi = func() { close(basladi); <-birak }
		bk.mu.Unlock()
		ilk := make(chan *protokol.FirlatSonuc, 1)
		go func() {
			s, _ := kaynak.ist.Firlat(ctx, protokol.FirlatIste{Hedef: busra.kimlik.AjanID, Icerik: protokol.FirlatIcerik{Tur: protokol.FirlatBaglanti,
				Baglanti: "https://ornek.com/bir"}, Hareket: protokol.FirlatHareketHalka})
			ilk <- s
		}()
		select {
		case <-basladi:
		case s := <-ilk:
			t.Fatalf("ilk gönderim alıcıda bekletilemeden bitti: %+v", s)
		case <-time.After(10 * time.Second):
			t.Fatal("ilk gönderimin bildirimi alıcıya varmadı")
		}
		if s := firlat(busra.kimlik.AjanID, protokol.FirlatIcerik{Tur: protokol.FirlatBaglanti, Baglanti: "https://ornek.com/iki"}); s.Hata != protokol.HataMesgul {
			t.Fatalf("gönderim sürerken ikincisi meşgul almalı: %+v", s)
		}
		birakBir.Do(func() { close(birak) })
		if s := <-ilk; s == nil || s.Hata != "" || !s.Bildirildi {
			t.Fatalf("ilk gönderim: %+v", s)
		}
		// Sonuc geldiyse kilit birakilmistir (sonuc yazilmadan once): hemen yeni gonderim.
		if s := firlat(busra.kimlik.AjanID, protokol.FirlatIcerik{Tur: protokol.FirlatBaglanti, Baglanti: "https://ornek.com/uc"}); s.Hata != "" {
			t.Fatalf("sonuçtan hemen sonraki gönderim: %+v", s)
		}
		if k := strings.Join(ks.Kayitlar(), "\n"); strings.Contains(k, "ornek.com/iki") || !strings.Contains(k, "ornek.com/uc") {
			t.Fatalf("alıcıda açılanlar: %v", ks.Kayitlar())
		}
	})
}
