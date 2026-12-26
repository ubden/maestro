package kumanda

import (
	"context"
	"strings"
	"testing"
	"time"

	"github.com/ubden/maestro/protokol"
)

func elKumandasi(t *testing.T) (*Kumanda, *Sahte) {
	t.Helper()
	s := YeniSahte()
	return Yeni(Ayar{Arka: s, AltYok: true, Uyu: func(context.Context, time.Duration) error { return nil }}), s
}

func klavyeKayitlari(l []string) []string {
	var o []string
	for _, k := range l {
		if strings.HasPrefix(k, "klavye ") {
			o = append(o, k)
		}
	}
	return o
}

func TestElKisayolSesMedyaPencere(t *testing.T) {
	k, s := elKumandasi(t)
	ctx := context.Background()
	if err := k.ElKisayol(ctx, ElIstegi{Ad: "ses_ac"}); err != nil {
		t.Fatal(err)
	}
	if s.SesDurum.Seviye != 50 || len(klavyeKayitlari(s.Kayitlar())) != 0 {
		t.Fatalf("ses API ile açılmalı (klavyesiz): %d %v", s.SesDurum.Seviye, s.Kayitlar())
	}
	for _, d := range []struct {
		i     ElIstegi
		kayit string
	}{
		{ElIstegi{Ad: "pencere_tam_ekran"}, "pencere goster 0x1001 buyut"},
		{ElIstegi{Ad: "pencere_geri"}, "pencere goster 0x1001 geri"},
		{ElIstegi{Ad: "pencere_tasi", DX: 10, DY: -5}, "pencere konum 0x1001 210,145 1200x800"},
		{ElIstegi{Ad: "masaustu_goster"}, "kabuk masaustu"},
		{ElIstegi{Ad: "uygulama_degistir", Yon: "onceki"}, "pencere odakla"},
	} {
		s.Temizle()
		if err := k.ElKisayol(ctx, d.i); err != nil {
			t.Fatalf("%s: %v", d.i.Ad, err)
		}
		if !strings.Contains(strings.Join(s.Kayitlar(), "\n"), d.kayit) {
			t.Errorf("%s: %q yok: %v", d.i.Ad, d.kayit, s.Kayitlar())
		}
	}
	// Medya tusu: adlandirilmis klavye tusu (yalniz medya). Taze kumanda: onceki
	// uygulama yukseltilmis komut istemini one aldi (oraya tus gitmez).
	k, s = elKumandasi(t)
	if err := k.ElKisayol(ctx, ElIstegi{Ad: "medya_oynat_duraklat"}); err != nil {
		t.Fatal(err)
	}
	kl := klavyeKayitlari(s.Kayitlar())
	if len(kl) != 2 || !strings.Contains(kl[0], "vkB3") {
		t.Fatalf("medya tuşu: %v", kl)
	}
}

func TestElKisayolYakinlastirCtrlTekerlek(t *testing.T) {
	k, s := elKumandasi(t)
	var sira []string
	s.OlayKancasi = func(x string) { sira = append(sira, x) }
	tek := func(dy int) error {
		sira = append(sira, "el tekerlek "+map[bool]string{true: "+", false: "-"}[dy > 0])
		return nil
	}
	if err := k.ElKisayol(context.Background(), ElIstegi{Ad: "yakinlastir", Adim: 2, Imlec: &protokol.Nokta{X: 500, Y: 400}, Tekerlek: tek}); err != nil {
		t.Fatal(err)
	}
	if len(sira) != 3 || !strings.Contains(sira[0], "vkA2") || !strings.HasSuffix(sira[0], "↓") || sira[1] != "el tekerlek +" ||
		!strings.Contains(sira[2], "vkA2") || !strings.HasSuffix(sira[2], "↑") {
		t.Fatalf("Ctrl bas → tekerlek → Ctrl bırak sırası: %v", sira)
	}
	if b := s.Basili(); len(b) != 0 {
		t.Fatalf("Ctrl basılı kaldı: %v", b)
	}
	// Kullanici Ctrl'yi zaten tutuyor: basilmaz, birakilmaz.
	sira = nil
	s.TusBas(0xA2, true)
	if err := k.ElKisayol(context.Background(), ElIstegi{Ad: "uzaklastir", Adim: 1, Tekerlek: tek}); err != nil {
		t.Fatal(err)
	}
	if len(sira) != 1 || sira[0] != "el tekerlek -" {
		t.Fatalf("kullanıcının Ctrl'sine dokunulmamalı: %v", sira)
	}
	// Tekerlek verilmezse kumandanin fare surucusu.
	s.TusBas(0xA2, false)
	s.Temizle()
	if err := k.ElKisayol(context.Background(), ElIstegi{Ad: "yakinlastir", Adim: 1}); err != nil {
		t.Fatal(err)
	}
	if !strings.Contains(strings.Join(s.Kayitlar(), "\n"), "fare tekerlek 120,0") {
		t.Fatalf("%v", s.Kayitlar())
	}
}

// TestElKisayolOnayYuzeyi: masa penceresi ya da konsol sekmesi on plandayken
// ya da imlecin altindayken HICBIR el kisayolu yurutulmez; klavye girdisi yok.
func TestElKisayolOnayYuzeyi(t *testing.T) {
	adlar := []ElIstegi{{Ad: "ses_ac"}, {Ad: "medya_oynat_duraklat"}, {Ad: "yakinlastir", Adim: 1}, {Ad: "pencere_tam_ekran"},
		{Ad: "pencere_tasi", DX: 5}, {Ad: "uygulama_degistir"}, {Ad: "masaustu_goster"}}
	for _, durum := range []struct {
		ad      string
		hazirla func(s *Sahte) *protokol.Nokta
	}{
		{"masa on planda", func(s *Sahte) *protokol.Nokta {
			s.PencereListe[0].Sinif = MasaSinifi
			return nil
		}},
		{"konsol sekmesi on planda", func(s *Sahte) *protokol.Nokta {
			s.PencereListe[0].Baslik, s.PencereListe[0].Surec = "Maestro - Google Chrome", `C:\Program Files\Google\Chrome\chrome.exe`
			return nil
		}},
		{"imlec masa kartinin ustunde", func(s *Sahte) *protokol.Nokta {
			s.PencereListe = append([]protokol.PencereBilgisi{{Tutamac: "0x7007", Sinif: MasaSinifi, Surec: "maestro-ajan-istemci.exe",
				Bolge: protokol.Dikdortgen{Sol: 900, Ust: 900, Genislik: 400, Yukseklik: 200}}}, s.PencereListe...)
			return &protokol.Nokta{X: 1000, Y: 1000}
		}},
	} {
		for _, i := range adlar {
			k, s := elKumandasi(t)
			i.Imlec = durum.hazirla(s)
			oncekiSes := s.SesDurum.Seviye
			err := k.ElKisayol(context.Background(), i)
			if ElHataKodu(err) != protokol.HataKorunanPencere {
				t.Errorf("%s / %s: korunan_pencere beklenirdi: %v", durum.ad, i.Ad, err)
			}
			if kl := klavyeKayitlari(s.Kayitlar()); len(kl) > 0 || s.SesDurum.Seviye != oncekiSes || len(s.Kayitlar()) > 0 {
				t.Errorf("%s / %s: girdi verildi: %v", durum.ad, i.Ad, s.Kayitlar())
			}
		}
	}
}

func TestElKisayolRetler(t *testing.T) {
	k, s := elKumandasi(t)
	ctx := context.Background()
	for _, d := range []struct {
		i   ElIstegi
		kod string
	}{
		{ElIstegi{Ad: "pencere_kapat"}, protokol.HataGecersizArg},
		{ElIstegi{Ad: "klavye"}, protokol.HataGecersizArg},
		{ElIstegi{Ad: "uygulama_ac"}, protokol.HataGecersizArg},
		{ElIstegi{Ad: "adres_ac"}, protokol.HataGecersizArg},
		{ElIstegi{Ad: "ses_ac", Yon: "sonraki"}, protokol.HataGecersizArg},
		{ElIstegi{Ad: "yakinlastir", Adim: 50}, protokol.HataSinirAsildi},
		{ElIstegi{Ad: "pencere_tasi", DX: 5000}, protokol.HataSinirAsildi},
	} {
		s.Temizle()
		if err := k.ElKisayol(ctx, d.i); ElHataKodu(err) != d.kod || len(s.Kayitlar()) != 0 {
			t.Errorf("%+v: %v (%v)", d.i, err, s.Kayitlar())
		}
	}
	// Tam ekran pencere tasinmaz.
	s.PencereListe[0].Buyutulmus = true
	if err := k.ElKisayol(ctx, ElIstegi{Ad: "pencere_tasi", DX: 5}); err == nil {
		t.Error("tam ekran pencere taşındı")
	}
	s.PencereListe[0].Buyutulmus = false
	// Yukseltilmis on plan penceresi: Ctrl uretilmez.
	s.PencereListe[0].Yukseltilmis = true
	s.Temizle()
	if err := k.ElKisayol(ctx, ElIstegi{Ad: "yakinlastir", Adim: 1}); ElHataKodu(err) != protokol.HataYukseltilmis || len(klavyeKayitlari(s.Kayitlar())) != 0 {
		t.Errorf("yükseltilmiş: %v %v", err, s.Kayitlar())
	}
	s.PencereListe[0].Yukseltilmis = false
	// Kilitli oturum.
	s.Kilitli = true
	if err := k.ElKisayol(ctx, ElIstegi{Ad: "ses_ac"}); ElHataKodu(err) != protokol.HataOturumKilitli {
		t.Errorf("kilitli: %v", err)
	}
	s.Kilitli = false
	// Maestro'nun girdi gorevi suruyor: el beklemez (en cok ~300 ms).
	k.sem <- struct{}{}
	t0 := time.Now()
	err := k.ElKisayol(ctx, ElIstegi{Ad: "ses_ac"})
	<-k.sem
	if ElHataKodu(err) != protokol.HataGirdiMesgul || time.Since(t0) > 2*time.Second {
		t.Errorf("girdi kilidi: %v (%v)", err, time.Since(t0))
	}
	if s.SesDurum.Seviye != 40 {
		t.Error("reddedilen istekler sesi değiştirdi")
	}
}
