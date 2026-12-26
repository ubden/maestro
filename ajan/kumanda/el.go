package kumanda

import (
	"context"
	"slices"
	"time"

	"github.com/ubden/maestro/ajan/klavye"
	"github.com/ubden/maestro/protokol"
)

// Kamera ile el kontrolunun (Asama 13) adlandirilmis kisayollari. El
// hareketleri (halka menu, iki el, savurma, sallama) yalniz bu KAPALI
// listedeki isleri yaptirir; serbest klavye yazimi, keyfi tus, program ya da
// adres yoktur. Sayfadaki ve el paketindeki listeyle ayni olmalidir (ic
// kisayol kamera_kapat haric; elkontrol sinamasi denetler).
//
// Onay yuzeyi kurali (0.7.11'in uzantisi): Maestro'nun onay yuzeyi (masa
// penceresi, konsol sekmesi) on plandayken ya da imlecin altindayken el
// kisayolu hic yurutulmez (korunan_pencere): sahibinin eliyle Onayla'ya
// basmasi (fare, "MAEL") serbesttir, ama yeni kisayol hareketleri onay
// yuzeyine klavye kisayolu ya da Ctrl+tekerlek uretmez.
//
// Kilit: Maestro'nun fare/klavye gorevi suruyorsa el kisayolu en cok
// elKilitBekleme bekler, sonra girdi_mesgul ile reddedilir (sahibinin eli
// bekletilmez). Tepsideki "Maestro bu bilgisayari kullaniyor" durumu
// degismez: girdi sahibinindir.
var ElKisayollari = []string{
	protokol.KisayolSesAc, protokol.KisayolSesKis, protokol.KisayolSesSessiz, protokol.KisayolMedyaOynatDuraklat,
	protokol.KisayolMedyaSonraki, protokol.KisayolMedyaOnceki, protokol.KisayolUygulamaDegistir, protokol.KisayolMasaustuGoster,
	protokol.KisayolTamEkran, protokol.KisayolPencereKucult, ElPencereGeri, ElPencereTasi, ElYakinlastir, ElUzaklastir,
}

// El kontrolune ozgu adlar (protokolun kisayol listesinde yok).
const (
	ElPencereGeri  = "pencere_geri"
	ElPencereTasi  = "pencere_tasi"
	ElYakinlastir  = "yakinlastir"
	ElUzaklastir   = "uzaklastir"
	elKilitBekleme = 300 * time.Millisecond
	// ElEnCokAdim ve ElEnCokTasima, tek istegin siniridir (el.KisayolDenetle ile ayni).
	ElEnCokAdim    = 5
	ElEnCokTasima  = 400
	tekerlekCentik = 120
)

// ElIstegi, el kontrolunun tek kisayol istegidir.
type ElIstegi struct {
	Ad string
	// Yon: uygulama_degistir icin "sonraki" (bos) ya da "onceki".
	Yon string
	// Adim: yakinlastir/uzaklastir centik sayisi (1..ElEnCokAdim).
	Adim int
	// DX, DY: pencere_tasi icin ekran pikseli.
	DX, DY int
	// Imlec (bos olabilir): o anki imlec; noktadaki pencere de denetlenir
	// (tekerlek oraya gider).
	Imlec *protokol.Nokta
	// Tekerlek (bos olabilir), Ctrl basiliyken verilecek tekerlek girdisidir.
	// El kontrolu KENDI fare koprusunu verir (imza "MAEL": el kontrolunun gercek
	// fare algilayicisi kendi girdisini kullanici faresi sayip duraklamasin).
	// Bossa kumandanin fare surucusu kullanilir.
	Tekerlek func(dy int) error
}

// ElHataKodu, ElKisayol'un dondurdugu hatanin protokol kodudur ("" bilinmiyor).
func ElHataKodu(err error) string {
	if h, ok := err.(*hata); ok {
		return h.kod
	}
	return ""
}

// ElKisayol, el hareketinin kisayolunu yurutur (yalniz oturum parcasinda).
func (k *Kumanda) ElKisayol(ctx context.Context, i ElIstegi) error {
	if h := k.elKisayol(ctx, i); h != nil {
		if i.Ad != ElPencereTasi || h.kod != protokol.HataGirdiMesgul {
			k.gunluk("el kısayolu: %s → %s (%s)", i.Ad, h.kod, h.ileti)
		}
		return h
	}
	if i.Ad != ElPencereTasi { // tasima her karede gelir: gunluge yazilmaz
		k.gunluk("el kısayolu: %s → tamam", i.Ad)
	}
	return nil
}

func (k *Kumanda) elKisayol(ctx context.Context, i ElIstegi) *hata {
	if !slices.Contains(ElKisayollari, i.Ad) {
		return hataYap(protokol.HataGecersizArg, "el kontrolü kısayolu değil: %q", i.Ad)
	}
	if i.Adim < 0 || i.Adim > ElEnCokAdim || i.DX < -ElEnCokTasima || i.DX > ElEnCokTasima || i.DY < -ElEnCokTasima || i.DY > ElEnCokTasima {
		return hataYap(protokol.HataSinirAsildi, "el kısayolu sınır dışı (adım %d, taşıma %d,%d)", i.Adim, i.DX, i.DY)
	}
	if i.Yon != "" && (i.Ad != protokol.KisayolUygulamaDegistir || (i.Yon != "sonraki" && i.Yon != "onceki")) {
		return hataYap(protokol.HataGecersizArg, "yön yalnız uygulama_degistir için sonraki ya da onceki")
	}
	if h := k.oturumDenetle(); h != nil {
		return h
	}
	arka := k.a.Arka
	mon, _, _ := arka.Monitorler()
	on, _ := arka.OnPlan(mon)
	if h := k.korunanDenetle(on, "ön plandaki pencere"); h != nil {
		return h
	}
	if i.Imlec != nil {
		if p, err := arka.NoktadakiPencere(i.Imlec.X, i.Imlec.Y, mon); err == nil && p != nil {
			if h := k.korunanDenetle(p, "imlecin altındaki pencere"); h != nil {
				return h
			}
		}
	}
	t := time.NewTimer(elKilitBekleme)
	defer t.Stop()
	select {
	case k.sem <- struct{}{}:
	case <-t.C:
		return hataYap(protokol.HataGirdiMesgul, "Maestro'nun fare/klavye görevi sürüyor; el kısayolu yapılmadı")
	case <-ctx.Done():
		return hataYap(protokol.HataIptal, "el kısayolu kesildi")
	}
	defer func() { <-k.sem }()

	switch i.Ad {
	case ElYakinlastir, ElUzaklastir:
		return k.elYakinlastir(i, on)
	case ElPencereGeri, ElPencereTasi:
		if on == nil {
			return hataYap(protokol.HataPencereYok, "ön planda pencere yok")
		}
		a := protokol.PencereArg{Islem: protokol.PencereGeri}
		if i.Ad == ElPencereTasi {
			if on.Buyutulmus {
				return hataYap(protokol.HataGecersizArg, "tam ekran pencere taşınmaz (önce iki avuçla geri alın)")
			}
			x, y := on.Bolge.Sol+i.DX, on.Bolge.Ust+i.DY
			a = protokol.PencereArg{Islem: protokol.PencereTasi, X: &x, Y: &y}
		}
		_, h := k.pencereIslem(*on, a, mon)
		return h
	}
	_, h := k.kisayol(ctx, protokol.KisayolArg{Ad: i.Ad, Yon: i.Yon})
	return h
}

// elYakinlastir, Ctrl basiliyken tekerlek verir (Ctrl+tekerlek: tarayici,
// belge, harita yakinlastirmasi). Kullanici Ctrl'yi zaten basili tutuyorsa
// basilmaz ve birakilmaz; basildiysa her durumda birakilir.
func (k *Kumanda) elYakinlastir(i ElIstegi, on *protokol.PencereBilgisi) *hata {
	if on != nil && on.Yukseltilmis {
		return hataYap(protokol.HataYukseltilmis, "ön plandaki pencere yükseltilmiş (%s); Windows klavye girdisini engeller", on.Surec)
	}
	adim := min(max(i.Adim, 1), ElEnCokAdim)
	dy := tekerlekCentik * adim
	if i.Ad == ElUzaklastir {
		dy = -dy
	}
	ctrl, err := klavye.AkorCoz([]string{"ctrl"})
	if err != nil {
		return hataCevir(err, protokol.HataIcHata)
	}
	ks := k.a.Arka.KlavyeSurucu()
	ol := klavye.AkorOlaylari(ctrl) // [bas, birak]
	if basili, _ := ks.Basili(ctrl[0].VK); !basili {
		if err := ks.Gonder(ol[:1]); err != nil {
			return hataCevir(err, protokol.HataIcHata)
		}
		defer func() { _ = ks.Gonder(ol[1:]) }()
	}
	tek := i.Tekerlek
	if tek == nil {
		f := k.a.Arka.FareSurucu()
		tek = func(dy int) error { return f.Tekerlek(dy, 0) }
	}
	if err := tek(dy); err != nil {
		return hataCevir(err, protokol.HataIcHata)
	}
	return nil
}
