package el

import (
	"fmt"
	"slices"
)

// Asama 13: el hareketlerinin urettigi adlandirilmis kisayollar. El kontrolu
// yalniz fare ve bu KAPALI listedeki kisayollari uretir: serbest klavye
// yazimi, keyfi tus ya da program yoktur. Sayfadaki liste (web/el-mantik.mjs
// KISAYOLLAR) bununla ayni olmalidir (TestKisayolAdlariSayfaylaAyni).
//
// Yurutme (Go, elkontrol): ic kisayol (kamera_kapat) el kontrolunu kapatir;
// otekiler oturum parcasindaki kumandaya (ajan/kumanda ElKisayol) gider:
// once API (Core Audio, ShowWindow, SetForegroundWindow, ToggleDesktop),
// yoksa sabit akor; yakinlastir/uzaklastir Ctrl basiliyken el kontrolunun
// kendi tekerlegidir. Maestro'nun onay yuzeyi (masa penceresi, konsol
// sekmesi) on plandayken ya da imlecin altindayken hicbiri yurutulmez.
const (
	KisayolSesAc              = "ses_ac"
	KisayolSesKis             = "ses_kis"
	KisayolSesSessiz          = "ses_sessiz"
	KisayolMedyaOynatDuraklat = "medya_oynat_duraklat"
	KisayolMedyaSonraki       = "medya_sonraki"
	KisayolMedyaOnceki        = "medya_onceki"
	KisayolUygulamaDegistir   = "uygulama_degistir"
	KisayolMasaustuGoster     = "masaustu_goster"
	KisayolPencereTamEkran    = "pencere_tam_ekran"
	KisayolPencereGeri        = "pencere_geri"
	KisayolPencereKucult      = "pencere_kucult"
	KisayolPencereTasi        = "pencere_tasi"
	KisayolYakinlastir        = "yakinlastir"
	KisayolUzaklastir         = "uzaklastir"
	KisayolKameraKapat        = "kamera_kapat" // ic: el kontrolunu kapatir (klavye yok)
	// Bindirme: ic kisayollar; masa penceresinin mikrofonunu
	// birakir ya da geri acar (Ayar.Mikrofon; klavye ya da fare girdisi yok).
	KisayolMikrofonKapat    = "mikrofon_kapat"
	KisayolMikrofonAc       = "mikrofon_ac"
	KisayolMikrofonDegistir = "mikrofon_degistir"
)

// KisayolAdlari, el hareketlerinin uretebilecegi butun kisayol adlaridir.
var KisayolAdlari = []string{
	KisayolSesAc, KisayolSesKis, KisayolSesSessiz, KisayolMedyaOynatDuraklat, KisayolMedyaSonraki, KisayolMedyaOnceki,
	KisayolUygulamaDegistir, KisayolMasaustuGoster, KisayolPencereTamEkran, KisayolPencereGeri, KisayolPencereKucult,
	KisayolPencereTasi, KisayolYakinlastir, KisayolUzaklastir, KisayolKameraKapat, KisayolMikrofonKapat, KisayolMikrofonAc,
	KisayolMikrofonDegistir,
}

var kisayolEtiketleri = map[string]string{
	KisayolSesAc: "Ses +", KisayolSesKis: "Ses −", KisayolSesSessiz: "Sessiz (aç/kapa)", KisayolMedyaOynatDuraklat: "Oynat / duraklat",
	KisayolMedyaSonraki: "Sonraki parça", KisayolMedyaOnceki: "Önceki parça", KisayolUygulamaDegistir: "Uygulama değiştir",
	KisayolMasaustuGoster: "Masaüstünü göster", KisayolPencereTamEkran: "Pencereyi büyüt", KisayolPencereGeri: "Pencereyi geri al",
	KisayolPencereKucult: "Pencereyi küçült", KisayolPencereTasi: "Pencereyi taşı", KisayolYakinlastir: "Yakınlaştır",
	KisayolUzaklastir: "Uzaklaştır", KisayolKameraKapat: "Kamerayı kapat", KisayolMikrofonKapat: "Mikrofonu kapat",
	KisayolMikrofonAc: "Mikrofonu aç", KisayolMikrofonDegistir: "Mikrofon aç/kapa",
}

// KisayolEtiketi, kisayolun okunur adidir (bilinmeyen ad oldugu gibi).
func KisayolEtiketi(ad string) string {
	if e, ok := kisayolEtiketleri[ad]; ok {
		return e
	}
	return ad
}

// IcKisayol, Go'nun kendi yaptigi (kumandaya gitmeyen) kisayoldur.
func IcKisayol(ad string) bool { return ad == KisayolKameraKapat || MikrofonKisayolu(ad) }

// MikrofonKisayolu, masa penceresinin mikrofonunu birakan/acan ic kisayoldur.
func MikrofonKisayolu(ad string) bool {
	return ad == KisayolMikrofonKapat || ad == KisayolMikrofonAc || ad == KisayolMikrofonDegistir
}

// surekliKisayol, ust uste gelen ozetin teke indigi kisayoldur (iki el hareketi
// surerken her karede gelebilir).
func surekliKisayol(ad string) bool {
	return ad == KisayolYakinlastir || ad == KisayolUzaklastir || ad == KisayolPencereTasi
}

// Sinirlar: tek eylemde en cok centik ve pencere adimi (bozuk ya da kotu
// niyetli sayfa iletisi buyuk sicrama uretmesin).
const (
	EnCokYakinlastirmaAdimi = 5
	EnCokTasimaPx           = 400
)

// KisayolDenetle, sayfanin kisayol eylemini denetler: ad listede, yon ve
// sayilar araliginda olmali.
func KisayolDenetle(e Eylem) error {
	if e.T != "kisayol" {
		return fmt.Errorf("kısayol eylemi değil: %q", e.T)
	}
	if !slices.Contains(KisayolAdlari, e.Ad) {
		return fmt.Errorf("bilinmeyen kısayol %q", e.Ad)
	}
	switch e.Ad {
	case KisayolUygulamaDegistir:
		if e.Yon != "" && e.Yon != "sonraki" && e.Yon != "onceki" {
			return fmt.Errorf("uygulama_degistir yönü sonraki ya da onceki olmalı (%q)", e.Yon)
		}
	case KisayolYakinlastir, KisayolUzaklastir:
		if e.Adim < 0 || e.Adim > EnCokYakinlastirmaAdimi {
			return fmt.Errorf("%s adımı 0..%d olmalı (%d)", e.Ad, EnCokYakinlastirmaAdimi, e.Adim)
		}
	case KisayolPencereTasi:
		if e.DX < -EnCokTasimaPx || e.DX > EnCokTasimaPx || e.DY < -EnCokTasimaPx || e.DY > EnCokTasimaPx {
			return fmt.Errorf("pencere_tasi adımı en çok ±%d px (%d,%d)", EnCokTasimaPx, e.DX, e.DY)
		}
		if e.DX == 0 && e.DY == 0 {
			return fmt.Errorf("pencere_tasi boş adım")
		}
	}
	if e.Ad != KisayolUygulamaDegistir && e.Yon != "" {
		return fmt.Errorf("%s yön almaz", e.Ad)
	}
	return nil
}
