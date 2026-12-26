package merkez

import (
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/ubden/maestro/protokol"
)

func evetPtr() *bool  { b := true; return &b }
func hayirPtr() *bool { b := false; return &b }

func TestTvDeposuVeCozum(t *testing.T) {
	m, err := Yeni(Ayar{VeriDizini: t.TempDir()})
	if err != nil {
		t.Fatal(err)
	}
	defer m.Kapat()
	if _, ch := m.tvCoz(""); ch == nil || ch.govde.Hata != protokol.HataTvYok {
		t.Fatal("boş kayıtta tv_yok beklenir")
	}
	ajan := &AjanKaydi{ID: "aj_000000000001", Ad: "Ana PC"}
	c := &protokol.TvCihazBilgisi{Seri: "G070A", Adres: "192.168.1.50", Port: 5555, Ag: "192.168.1.50/24", Macler: []string{"aa:bb:cc:00:00:01"},
		Model: "AFTKA002", Uretici: "Xiaomi", FireOS: "Fire OS 8.1.8", Ad: "Xiaomi TV"}
	k, err := m.tvKaydet(c, ajan, "Salon TV", true, false)
	if err != nil || !strings.HasPrefix(k.ID, "tv_") || k.Ad != "Salon TV" || k.SonAg != "192.168.1.0/24" || k.Tur != protokol.TvTurFireTV || k.SonAjanAd != "Ana PC" {
		t.Fatalf("%+v %v", k, err)
	}
	// ikinci cihaz: ad yoksa televizyonun kendi adı; çakışırsa sayı eklenir
	c2 := *c
	c2.Seri, c2.Ad, c2.FireOS, c2.Model = "G070B", "Salon TV", "", "Chromecast"
	k2, err := m.tvKaydet(&c2, ajan, "", true, false)
	if err != nil || k2.Ad != "Salon TV 2" || k2.Tur != protokol.TvTurAndroidTV {
		t.Fatalf("%+v %v", k2, err)
	}
	// güncelleme: yeni adres ve MAC, ad korunur; yeni kayıt açılmaz
	c3 := *c
	c3.Adres, c3.Macler = "192.168.1.77", []string{"aa:bb:cc:00:00:02"}
	k3, err := m.tvKaydet(&c3, ajan, "", false, false)
	if err != nil || k3.ID != k.ID || k3.Ad != "Salon TV" || k3.SonAdres != "192.168.1.77" || len(k3.Macler) != 2 {
		t.Fatalf("%+v %v", k3, err)
	}
	if _, err := m.tvKaydet(&protokol.TvCihazBilgisi{Seri: "BILINMEYEN"}, ajan, "", false, false); err == nil {
		t.Fatal("ekle olmadan bilinmeyen cihaz kaydedildi")
	}
	for ifade, bek := range map[string]string{k.ID: k.ID, "G070B": k2.ID, "salon tv": k.ID, "SALON TV 2": k2.ID, "tv 2": k2.ID} {
		if x, ch := m.tvCoz(ifade); ch != nil || x.ID != bek {
			t.Fatalf("%q: %+v %+v", ifade, x, ch)
		}
	}
	if _, ch := m.tvCoz("salon"); ch == nil || ch.govde.Hata != protokol.HataBelirsiz || len(ch.govde.Adaylar) != 2 {
		t.Fatalf("belirsiz: %+v", ch)
	}
	if _, ch := m.tvCoz(""); ch == nil || ch.govde.Hata != protokol.HataBelirsiz {
		t.Fatal("iki cihazda boş ifade belirsiz olmalı")
	}
	// diske yazıldı, yeniden açılınca okunur
	ham, err := os.ReadFile(filepath.Join(m.ayar.VeriDizini, TvCihazlarDosyasi))
	if err != nil || !json.Valid(ham) {
		t.Fatal(err)
	}
	d, err := tvDeposuAc(filepath.Join(m.ayar.VeriDizini, TvCihazlarDosyasi))
	if err != nil || len(d.tumu()) != 2 {
		t.Fatalf("yeniden açma: %v", err)
	}
	if err := m.tvler.sil(k2.ID); err != nil {
		t.Fatal(err)
	}
	if x, ch := m.tvCoz(""); ch != nil || x.ID != k.ID {
		t.Fatal("tek cihazda boş ifade o cihaz olmalı")
	}
}

func TestTvAjanSirasi(t *testing.T) {
	ag := func(ad, cidr string, kablolu *bool) protokol.AgArayuzu {
		return protokol.AgArayuzu{Ad: ad, Mac: "02:00:00:00:00:01", IP: strings.Split(cidr, "/")[0], CIDR: cidr, Kablolu: kablolu}
	}
	pi := &AjanKaydi{ID: "aj_1", Ad: "Pi", Bilgi: protokol.Bilgi{Ag: []protokol.AgArayuzu{ag("eth0", "192.168.1.30/24", evetPtr())}}}
	pc := &AjanKaydi{ID: "aj_2", Ad: "Ana PC", Bilgi: protokol.Bilgi{Ag: []protokol.AgArayuzu{ag("Wi-Fi", "192.168.1.20/24", hayirPtr())}}}
	ofis := &AjanKaydi{ID: "aj_3", Ad: "Ofis", Bilgi: protokol.Bilgi{Ag: []protokol.AgArayuzu{ag("eth0", "10.0.5.4/24", evetPtr())}}}
	c := &protokol.TvCihazi{SonAg: "192.168.1.0/24"}
	ayni, diger := tvAjanSirala(c, []*AjanKaydi{pc, ofis, pi})
	if len(ayni) != 2 || ayni[0] != pi || ayni[1] != pc || len(diger) != 1 || diger[0] != ofis {
		t.Fatalf("aynı ağ önce, kablolu kart önce: %v %v", adlar(ayni), adlar(diger))
	}
	ayni, diger = tvAjanSirala(&protokol.TvCihazi{SonAg: "172.16.0.0/16"}, []*AjanKaydi{pc, ofis})
	if len(ayni) != 0 || len(diger) != 2 {
		t.Fatalf("cihazın ağında ajan yok: hepsi diğer: %v %v", adlar(ayni), adlar(diger))
	}
	// uyandırma da aynı kuralı kullanır (yeniden düzenleme davranışı değiştirmedi)
	plan, ph := uyandirmaPlaniKur("TV", []protokol.AgArayuzu{ag("tv", "192.168.1.50/24", nil)}, []*AjanKaydi{pc, ofis, pi}, "")
	if ph != nil || plan.uzerinden != pi {
		t.Fatalf("uyandırma: %+v %+v", plan, ph)
	}
}

// Televizyona ulasan her ajan islemi yapabilir; anahtari
// televizyonda onayli bilinen ajanlar once, en son basarili en once.
func TestTvYetkiliOnce(t *testing.T) {
	ag := func(cidr string, kablolu *bool) []protokol.AgArayuzu {
		return []protokol.AgArayuzu{{Ad: "k", Mac: "02:00:00:00:00:01", IP: strings.Split(cidr, "/")[0], CIDR: cidr, Kablolu: kablolu}}
	}
	ana := &AjanKaydi{ID: "aj_ana", Ad: "Ana PC", Bilgi: protokol.Bilgi{Ag: ag("192.0.2.20/24", hayirPtr())}}
	ayse := &AjanKaydi{ID: "aj_ays", Ad: "Ayşe'nin PC", Bilgi: protokol.Bilgi{Ag: ag("192.0.2.21/24", hayirPtr())}}
	sensei := &AjanKaydi{ID: "aj_sen", Ad: "SENSEI", Bilgi: protokol.Bilgi{Ag: ag("192.0.2.30/24", evetPtr())}}
	pi := &AjanKaydi{ID: "aj_pi", Ad: "Maestro Linux Ajanı", Bilgi: protokol.Bilgi{Ag: ag("198.51.100.5/24", evetPtr())}}
	tum := []*AjanKaydi{ana, ayse, sensei, pi}
	c := &protokol.TvCihazi{SonAg: "192.0.2.0/24"}
	// yetkili bilinmiyor: eski sira (kablolu once, sonra ad)
	ayni, diger := tvAjanSirala(c, tum)
	if strings.Join(adlar(ayni), ",") != "SENSEI,Ana PC,Ayşe'nin PC" || len(diger) != 1 {
		t.Fatalf("%v %v", adlar(ayni), adlar(diger))
	}
	// yalniz Ana PC yetkili: SENSEI kablolu olsa da Ana PC once
	c.YetkiliAjanlar = []protokol.TvYetkiliAjan{{Ajan: "aj_ana"}}
	if ayni, _ = tvAjanSirala(c, tum); strings.Join(adlar(ayni), ",") != "Ana PC,SENSEI,Ayşe'nin PC" {
		t.Fatalf("%v", adlar(ayni))
	}
	// iki yetkili: listedeki sira (en son basarili once)
	tvYetkiliEkle(c, ayse, time.Now(), true)
	if ayni, _ = tvAjanSirala(c, tum); strings.Join(adlar(ayni), ",") != "Ayşe'nin PC,Ana PC,SENSEI" {
		t.Fatalf("%v", adlar(ayni))
	}
	tvYetkiliEkle(c, ana, time.Now(), true) // yeniden basari: one gecer, yinelenmez
	if len(c.YetkiliAjanlar) != 2 || c.YetkiliAjanlar[0].Ajan != "aj_ana" || !tvYetkiliMi(c, "aj_ays") || tvYetkiliMi(c, "aj_sen") {
		t.Fatalf("%+v", c.YetkiliAjanlar)
	}
	// karar tablosu
	for hata, bek := range map[string]tvKarar{
		protokol.HataEslesmeYok: tvSonraki, protokol.HataCevrimdisi: tvSonraki, protokol.HataBaglantiKoptu: tvSonraki, protokol.HataMesgul: tvSonraki,
		protokol.HataCihazBulunamadi: tvAyniAgiAtla, protokol.HataCihazUlasilamiyor: tvDur, protokol.HataAdbKapali: tvDur, protokol.HataPaketYok: tvDur,
		protokol.HataZamanAsimi: tvDur, protokol.HataUyanmadi: tvDur, "": tvDur,
	} {
		if k := tvSonrakiKarari(hata); k != bek {
			t.Fatalf("%q: %d (beklenen %d)", hata, k, bek)
		}
	}
}

// Bir kez "--uzerinden Ana PC" denince sonraki varsayilan istekler Ana PC'ye
// gitmemeli, tv liste'de son ajan Ana PC olmamali. Acik secim yetkili sirasini ve son ajani degistirmez; merkezin
// kendi sectigi ajanin basarisi eskisi gibi one gecer.
func TestTvAcikSecimVarsayilaniDegistirmez(t *testing.T) {
	m, err := Yeni(Ayar{VeriDizini: t.TempDir()})
	if err != nil {
		t.Fatal(err)
	}
	defer m.Kapat()
	ag := []protokol.AgArayuzu{{Ad: "k", Mac: "02:00:00:00:00:01", IP: "192.0.2.20", CIDR: "192.0.2.20/24", Kablolu: hayirPtr()}}
	sensei := &AjanKaydi{ID: "aj_sen", Ad: "SENSEI", Bilgi: protokol.Bilgi{Ag: ag}}
	ana := &AjanKaydi{ID: "aj_ana", Ad: "Ana PC", Bilgi: protokol.Bilgi{Ag: ag}}
	bilgi := &protokol.TvCihazBilgisi{Seri: "G070A", Adres: "192.0.2.102", Port: 5555, Ag: "192.0.2.0/24", FireOS: "Fire OS 8.1.8"}
	yetkiliAdlari := func(k *protokol.TvCihazi) string {
		var l []string
		for _, y := range k.YetkiliAjanlar {
			l = append(l, y.Ad)
		}
		return strings.Join(l, ",")
	}
	k, err := m.tvKaydet(bilgi, sensei, "Salon TV", true, false)
	if err != nil || yetkiliAdlari(k) != "SENSEI" || k.SonAjanAd != "SENSEI" {
		t.Fatalf("%+v %v", k, err)
	}
	once := k.SonGorulme
	time.Sleep(2 * time.Millisecond)
	// acik secim (yetkisi bilinmeyen ajan): sona eklenir, son ajan degismez
	k, err = m.tvKaydet(bilgi, ana, "", false, true)
	if err != nil || yetkiliAdlari(k) != "SENSEI,Ana PC" || k.SonAjanAd != "SENSEI" || k.SonAjan != "aj_sen" || !k.SonGorulme.After(once) {
		t.Fatalf("açık seçim: %+v %v", k, err)
	}
	if ayni, _ := tvAjanSirala(k, []*AjanKaydi{ana, sensei}); strings.Join(adlar(ayni), ",") != "SENSEI,Ana PC" {
		t.Fatalf("varsayılan sıra: %v", adlar(ayni))
	}
	// acik secim yinelenince de yeri degismez; son basarisi guncellenir
	k, err = m.tvKaydet(bilgi, ana, "", false, true)
	if err != nil || yetkiliAdlari(k) != "SENSEI,Ana PC" || k.YetkiliAjanlar[1].SonBasari.Before(k.YetkiliAjanlar[0].SonBasari) {
		t.Fatalf("açık seçim yinelendi: %+v %v", k, err)
	}
	// varsayilan yolda basari (merkezin sectigi): one gecer, son ajan olur
	k, err = m.tvKaydet(bilgi, ana, "", false, false)
	if err != nil || yetkiliAdlari(k) != "Ana PC,SENSEI" || k.SonAjanAd != "Ana PC" {
		t.Fatalf("varsayılan yol: %+v %v", k, err)
	}
	// liste doluyken acik secilen yeni ajan sonuncunun yerine yazilir
	c := &protokol.TvCihazi{}
	for i := 0; i < tvEnCokYetkili; i++ {
		tvYetkiliEkle(c, &AjanKaydi{ID: fmt.Sprintf("aj_%02d", i)}, time.Now(), false)
	}
	tvYetkiliEkle(c, &AjanKaydi{ID: "aj_yeni"}, time.Now(), false)
	if len(c.YetkiliAjanlar) != tvEnCokYetkili || c.YetkiliAjanlar[0].Ajan != "aj_00" || c.YetkiliAjanlar[tvEnCokYetkili-1].Ajan != "aj_yeni" {
		t.Fatalf("dolu liste: %+v", c.YetkiliAjanlar)
	}
}

// Eski cihazlar.json (yetki_surumu yok): son ajan yetkili sayilir, dosya bir
// kez yeniden yazilir; sonra bosaltilan liste geri gelmez.
func TestTvYetkiGecisi(t *testing.T) {
	yol := filepath.Join(t.TempDir(), TvCihazlarDosyasi)
	eski := `{"cihazlar":[{"id":"tv_000000000001","ad":"Salon TV","tur":"firetv","seri":"G070A","son_adres":"192.0.2.102","son_ag":"192.0.2.0/24","son_ajan":"aj_ana","son_ajan_ad":"Ana PC","eklenme":"2026-11-30T10:00:00Z"}]}`
	if err := os.WriteFile(yol, []byte(eski), 0o600); err != nil {
		t.Fatal(err)
	}
	d, err := tvDeposuAc(yol)
	if err != nil {
		t.Fatal(err)
	}
	if l := d.tumu(); len(l) != 1 || len(l[0].YetkiliAjanlar) != 1 || l[0].YetkiliAjanlar[0].Ajan != "aj_ana" || l[0].YetkiliAjanlar[0].Ad != "Ana PC" {
		t.Fatalf("geçiş: %+v", l)
	}
	ham, _ := os.ReadFile(yol)
	if !strings.Contains(string(ham), `"yetki_surumu": 1`) || !strings.Contains(string(ham), `"yetkili_ajanlar"`) {
		t.Fatalf("dosya yeniden yazılmadı:\n%s", ham)
	}
	// liste bosaltilinca (televizyon yetkileri kaldirdi) yeniden acilista son ajan geri gelmez
	if _, err := d.guncelle("G070A", nil, func(k *protokol.TvCihazi, _ func(string, string) bool) { k.YetkiliAjanlar = nil }); err != nil {
		t.Fatal(err)
	}
	d2, err := tvDeposuAc(yol)
	if err != nil {
		t.Fatal(err)
	}
	if l := d2.tumu(); len(l[0].YetkiliAjanlar) != 0 {
		t.Fatalf("boşaltılan yetki geri geldi: %+v", l[0].YetkiliAjanlar)
	}
}

func adlar(l []*AjanKaydi) []string {
	var s []string
	for _, a := range l {
		s = append(s, a.Ad)
	}
	return s
}

func TestTvKullanimOzeti(t *testing.T) {
	ozet := func(a protokol.TvArg) (string, bool) {
		ham, _ := json.Marshal(a)
		return protokol.KullanimOzeti(protokol.TurTv, ham)
	}
	h := &protokol.TvHedef{Seri: "G070A", Ad: "Salon TV"}
	if s, g := ozet(protokol.TvArg{Islem: protokol.TvYaz, Hedef: h, Metin: "parola123"}); s != "Salon TV: yaz: 9 karakter (metin gizli)" || !g {
		t.Fatal(s)
	}
	if s, _ := ozet(protokol.TvArg{Islem: protokol.TvBaglanti, Hedef: h, Baglanti: "https://x.com/yol?belirtec=GIZLI#p"}); strings.Contains(s, "GIZLI") || !strings.Contains(s, "sorgu gizli") {
		t.Fatal(s)
	}
	if s, _ := ozet(protokol.TvArg{Islem: protokol.TvBaglanti, Hedef: h, Baglanti: "https://watch.amazon.com/detail?asin=GIZLI", Uygulama: "prime"}); s != "Salon TV: baglanti https://watch.amazon.com/detail (sorgu gizli) (uygulama: prime)" {
		t.Fatal(s)
	}
	if s, _ := ozet(protokol.TvArg{Islem: protokol.TvTus, Hedef: h, Tuslar: []string{"yukari", "tamam"}, Tekrar: 2}); s != "Salon TV: tuş: yukari+tamam ×2" {
		t.Fatal(s)
	}
	imza := "1473f8f59ab9385e5d607ea51c8f122e2c44251bf5a2f5232c456405fcf9481d"
	if s, _ := ozet(protokol.TvArg{Islem: protokol.TvKur, Hedef: h, ApkAd: "GeForce NOW.apkm", ApkBoyut: 10, ApkSha256: strings.Repeat("c", 64), Imza: imza, Diller: []string{"tr", "en"}}); !strings.HasPrefix(s, "Salon TV: kur GeForce NOW.apkm (10 bayt, sha256 cccccccccccc") ||
		!strings.HasSuffix(s, " imza 1473f8f59ab9385e… diller tr,en") {
		t.Fatal(s)
	}
	if !protokol.KayitliTur(protokol.TurTv) || protokol.Asama9Turu(protokol.TurTv) || protokol.GerekenYetenek(protokol.TurTv) != protokol.YetenekTv {
		t.Fatal("tür sınıfları")
	}
}
