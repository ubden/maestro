package kumanda

import (
	"context"
	"encoding/json"
	"fmt"
	"strings"
	"time"
	"unicode/utf8"

	"github.com/ubden/maestro/ajan/ekran"
	"github.com/ubden/maestro/ajan/klavye"
	"github.com/ubden/maestro/protokol"
)

// Kisayollarin yollari (belge ve sinama icin): her ad once API ile denenir;
// yalniz API yoksa ya da basarisizsa (yukseltilmis pencere disinda) klavye
// akoru uretilir.
//
//	masaustu_goster          API: Shell.Application ToggleDesktop (IDispatch) → yedek Win+D
//	gorev_gorunumu           akor Win+Tab (Windows'ta API yok)
//	uygulama_degistir        API: Z sirasindan hedef + SetForegroundWindow → yedek Alt+Tab / Alt+Shift+Tab
//	pencere_sonraki_monitor  API: SetWindowPos (calisma alani orani) → yedek Win+Shift+Sag
//	pencere_onceki_monitor   API: SetWindowPos → yedek Win+Shift+Sol
//	pencere_tam_ekran        API: ShowWindow(SW_MAXIMIZE) → yedek Win+Yukari
//	pencere_kucult           API: ShowWindow(SW_MINIMIZE) → yedek Win+Asagi
//	pencere_kapat            API: WM_CLOSE (yedek YOK: Alt+F4 bilerek uretilmez)
//	medya_*                  medya tusu (VK_MEDIA_*; masaustu uygulamalari icin tek genel yol)
//	ses_ac/ses_kis/ses_sessiz/ses_ayarla/ses_durum  API: Core Audio IAudioEndpointVolume → yedek ses tuslari (yalniz ac/kis/sessiz)
//	parlaklik                API: WMI WmiMonitorBrightness(Methods) (yalniz dahili ekran)
//	pano_oku/pano_yaz        API: pano (CF_UNICODETEXT), en cok 64 KiB
//	ekran_kapat              API: WM_SYSCOMMAND SC_MONITORPOWER
//	uygulama_ac              API: ShellExecuteEx "open" (kullanicinin oturumunda)
//	masa_ac                  Maestro masa penceresi (0.7.22; Ayar.MasaAc, tepsi "Pencereyi aç" ile ayni yol)
var akorYedekleri = map[string][]string{
	protokol.KisayolMasaustuGoster: {"win", "d"},
	protokol.KisayolGorevGorunumu:  {"win", "tab"},
	protokol.KisayolSonrakiMonitor: {"win", "shift", "right"},
	protokol.KisayolOncekiMonitor:  {"win", "shift", "left"},
	protokol.KisayolTamEkran:       {"win", "up"},
	protokol.KisayolPencereKucult:  {"win", "down"},
}

var medyaTuslari = map[string]string{
	protokol.KisayolMedyaOynatDuraklat: "medya_oynat_duraklat",
	protokol.KisayolMedyaSonraki:       "medya_sonraki",
	protokol.KisayolMedyaOnceki:        "medya_onceki",
}

// kilitliyken serbest olanlar: masaustune dokunmayan Core Audio islemleri.
func kilitliyeAcik(ad string) bool {
	switch ad {
	case protokol.KisayolSesAc, protokol.KisayolSesKis, protokol.KisayolSesSessiz, protokol.KisayolSesAyarla, protokol.KisayolSesDurum:
		return true
	}
	return false
}

// salt okunur kisayollar girdi kilidini almaz.
func saltOkunur(a protokol.KisayolArg) bool {
	switch a.Ad {
	case protokol.KisayolSesDurum, protokol.KisayolPanoOku, protokol.KisayolMasaAc: // masa_ac girdi uretmez
		return true
	case protokol.KisayolParlaklik:
		return a.Deger == nil
	}
	return false
}

func (k *Kumanda) kisayolYurut(ctx context.Context, ham json.RawMessage, cikti func(akis, veri string)) (int, string, any) {
	var a protokol.KisayolArg
	if h := argCoz(ham, &a); h != nil {
		return bitir(cikti, nil, h)
	}
	if !gecerli(a.Ad, protokol.KisayolAdlari) {
		return bitir(cikti, nil, hataYap(protokol.HataGecersizArg, "bilinmeyen kısayol: %q (%s)", a.Ad, strings.Join(protokol.KisayolAdlari, ", ")))
	}
	if a.Ad == protokol.KisayolAdresAc { // 0.7.11: yalniz http/https; program, dosya, arguman yok
		if err := protokol.AdresDenetle(a.Hedef); err != nil {
			return bitir(cikti, nil, hataYap(protokol.HataGecersizArg, "adres_ac: %v", err))
		}
		if a.HedefArg != "" {
			return bitir(cikti, nil, hataYap(protokol.HataGecersizArg, "adres_ac argüman almaz (hedef_arg boş olmalı)"))
		}
	}
	if !kilitliyeAcik(a.Ad) {
		if h := k.oturumDenetle(); h != nil {
			return bitir(cikti, nil, h)
		}
	}
	ozet, _ := protokol.KullanimOzeti(protokol.TurKisayol, ham)
	if !saltOkunur(a) {
		birak, h := k.girdiKilidi(ctx, protokol.TurKisayol, ozet)
		if h != nil {
			return bitir(cikti, nil, h)
		}
		defer birak()
	}
	s, h := k.kisayol(ctx, a)
	k.gunluk("kısayol: %s → %s (%s)", ozet, hataMetni(h), s.Yontem)
	return bitir(cikti, s, h)
}

// akorBas, kisayolun klavye yolunu uygular: on plan penceresi Maestro'nun onay
// yuzeyiyse korunan_pencere, yukseltilmisse (UIPI) yukseltilmis_pencere doner.
func (k *Kumanda) akorBas(ctx context.Context, adlar []string, mon []protokol.Monitor) *hata {
	on, h := k.onPlanDenetle(mon)
	if h != nil {
		return h
	}
	if on != nil && on.Yukseltilmis {
		return hataYap(protokol.HataYukseltilmis, "ön plandaki pencere yükseltilmiş (yönetici) bir sürecin (%s); Windows klavye girdisini engeller", on.Surec)
	}
	akor, err := klavye.AkorCoz(adlar)
	if err != nil {
		return hataCevir(err, protokol.HataIcHata)
	}
	kl, err := klavye.Yeni(klavye.Ayar{Surucu: k.a.Arka.KlavyeSurucu(), Bekle: k.a.Uyu})
	if err != nil {
		return hataCevir(err, protokol.HataIcHata)
	}
	defer kl.Kapat()
	if err := kl.Akor(ctx, akor, 1, nil); err != nil {
		return hataCevir(err, protokol.HataIcHata)
	}
	return nil
}

func (k *Kumanda) kisayol(ctx context.Context, a protokol.KisayolArg) (protokol.KisayolSonuc, *hata) {
	s := protokol.KisayolSonuc{Ad: a.Ad, Yontem: protokol.YontemAPI}
	arka := k.a.Arka
	mon, _, _ := arka.Monitorler()
	onPlanYaz := func() {
		_ = k.a.Uyu(ctx, 150*time.Millisecond)
		if on, err := arka.OnPlan(mon); err == nil {
			s.OnPlan = on
		}
	}
	akorla := func(neden error) *hata {
		yedek, var_ := akorYedekleri[a.Ad]
		if !var_ {
			return hataCevir(neden, protokol.HataIcHata)
		}
		if h := k.akorBas(ctx, yedek, mon); h != nil {
			return h
		}
		s.Yontem = protokol.YontemKisayol
		if neden != nil {
			s.Not = "API olmadı (" + neden.Error() + "); " + strings.Join(yedek, "+") + " basıldı"
		}
		onPlanYaz()
		return nil
	}
	onPlanPencere := func() (protokol.PencereBilgisi, *hata) {
		on, err := arka.OnPlan(mon)
		if err != nil || on == nil {
			return protokol.PencereBilgisi{}, hataYap(protokol.HataPencereYok, "ön planda pencere yok")
		}
		return *on, nil
	}
	switch a.Ad {
	case protokol.KisayolMasaustuGoster:
		if err := arka.MasaustuGoster(); err != nil {
			return s, akorla(err)
		}
		onPlanYaz()
	case protokol.KisayolGorevGorunumu:
		return s, akorla(nil)
	case protokol.KisayolUygulamaDegistir:
		yon := a.Yon
		if yon == "" {
			yon = "sonraki"
		}
		if yon != "sonraki" && yon != "onceki" {
			return s, hataYap(protokol.HataGecersizArg, "yön sonraki ya da onceki olmalı (%q)", a.Yon)
		}
		l, err := arka.Pencereler(false, mon)
		var neden error = err
		if err == nil {
			hedef, var_ := ekran.UygulamaDegistirHedef(l, yon)
			if !var_ {
				s.Not = "geçilecek başka uygulama penceresi yok"
				onPlanYaz()
				return s, nil
			}
			if _, err := arka.Odakla(hedef.Tutamac, !k.a.AltYok); err == nil {
				s.Pencere = &hedef
				onPlanYaz()
				return s, nil
			} else if ekran.HataKodu(err) == protokol.HataYukseltilmis {
				return s, hataCevir(err, protokol.HataYukseltilmis)
			} else {
				neden = err
			}
		}
		akor := []string{"alt", "tab"}
		if yon == "onceki" {
			akor = []string{"alt", "shift", "tab"}
		}
		if h := k.akorBas(ctx, akor, mon); h != nil {
			return s, h
		}
		s.Yontem = protokol.YontemKisayol
		s.Not = fmt.Sprintf("API olmadı (%v); %s basıldı", neden, strings.Join(akor, "+"))
		onPlanYaz()
	case protokol.KisayolSonrakiMonitor, protokol.KisayolOncekiMonitor, protokol.KisayolTamEkran, protokol.KisayolPencereKucult, protokol.KisayolPencereKapat:
		p, h := onPlanPencere()
		if h != nil {
			if a.Ad == protokol.KisayolPencereKapat {
				return s, h
			}
			return s, akorla(h)
		}
		islem := map[string]string{
			protokol.KisayolSonrakiMonitor: protokol.PencereSonrakiMonitor, protokol.KisayolOncekiMonitor: protokol.PencereOncekiMonitor,
			protokol.KisayolTamEkran: protokol.PencereBuyut, protokol.KisayolPencereKucult: protokol.PencereKucult, protokol.KisayolPencereKapat: protokol.PencereKapat,
		}[a.Ad]
		ps, hh := k.pencereIslem(p, protokol.PencereArg{Islem: islem}, mon)
		s.Pencere, s.OnPlan, s.Not = ps.Pencere, ps.OnPlan, ps.Not
		if hh != nil {
			if hh.kod == protokol.HataYukseltilmis || hh.kod == protokol.HataKabukPenceresi || a.Ad == protokol.KisayolPencereKapat {
				return s, hh
			}
			return s, akorla(hh)
		}
	case protokol.KisayolMedyaOynatDuraklat, protokol.KisayolMedyaSonraki, protokol.KisayolMedyaOnceki:
		if h := k.akorBas(ctx, []string{medyaTuslari[a.Ad]}, mon); h != nil {
			return s, h
		}
		s.Yontem = protokol.YontemTus
	case protokol.KisayolSesAc, protokol.KisayolSesKis, protokol.KisayolSesSessiz, protokol.KisayolSesAyarla, protokol.KisayolSesDurum:
		return k.ses(ctx, a, s, mon)
	case protokol.KisayolParlaklik:
		if a.Deger != nil && (*a.Deger < 0 || *a.Deger > 100) {
			return s, hataYap(protokol.HataGecersizArg, "parlaklık 0-100 olmalı (%d)", *a.Deger)
		}
		v, err := arka.Parlaklik(a.Deger)
		if err != nil {
			return s, hataCevir(err, protokol.HataDesteklenmiyor)
		}
		s.Parlaklik = &v
	case protokol.KisayolPanoOku:
		m, err := arka.PanoOku()
		if err != nil {
			return s, hataCevir(err, protokol.HataIcHata)
		}
		if len(m) > protokol.EnCokPano {
			kes := m[:protokol.EnCokPano]
			for !utf8.ValidString(kes) {
				kes = kes[:len(kes)-1]
			}
			m = kes
			s.Not = fmt.Sprintf("pano %d KiB'tan uzundu; kesildi", protokol.EnCokPano>>10)
		}
		s.Pano, s.Uzunluk = &m, utf8.RuneCountInString(m)
	case protokol.KisayolPanoYaz:
		if len(a.Metin) > protokol.EnCokPano || !utf8.ValidString(a.Metin) {
			return s, hataYap(protokol.HataSinirAsildi, "pano metni geçerli UTF-8 ve en çok %d KiB olmalı", protokol.EnCokPano>>10)
		}
		if err := arka.PanoYaz(a.Metin); err != nil {
			return s, hataCevir(err, protokol.HataIcHata)
		}
		s.Uzunluk = utf8.RuneCountInString(a.Metin)
	case protokol.KisayolEkranKapat:
		if err := arka.EkranKapat(); err != nil {
			return s, hataCevir(err, protokol.HataIcHata)
		}
		s.Not = "ekran kapatıldı; fare ya da klavye dokunuşuyla açılır"
	case protokol.KisayolUygulamaAc:
		hedef := strings.TrimSpace(a.Hedef)
		if hedef == "" {
			return s, hataYap(protokol.HataGecersizArg, "açılacak program ya da adres (hedef) verilmedi")
		}
		pid, err := arka.UygulamaAc(hedef, a.HedefArg)
		if err != nil {
			return s, hataCevir(err, protokol.HataBaslatilamadi)
		}
		s.PID = pid
		_ = k.a.Uyu(ctx, 650*time.Millisecond)
		onPlanYaz()
	case protokol.KisayolMasaAc:
		if k.a.MasaAc == nil {
			return s, hataYap(protokol.HataDesteklenmiyor, "bu oturumda Maestro masa penceresi yok")
		}
		if err := k.a.MasaAc(); err != nil {
			return s, hataCevir(err, protokol.HataIcHata)
		}
		s.Not = "masa penceresi açılıyor"
	case protokol.KisayolAdresAc:
		// kisayolYurut adresi denetledi; burada yeniden (dogrudan cagiran olursa). Adres tek parca, argumansiz verilir:
		// ShellExecute http/https'i varsayilan tarayiciya yollar, kabuk yorumlamasi yoktur.
		if err := protokol.AdresDenetle(a.Hedef); err != nil {
			return s, hataYap(protokol.HataGecersizArg, "adres_ac: %v", err)
		}
		pid, err := arka.UygulamaAc(a.Hedef, "")
		if err != nil {
			return s, hataCevir(err, protokol.HataBaslatilamadi)
		}
		s.PID = pid
		_ = k.a.Uyu(ctx, 650*time.Millisecond)
		onPlanYaz()
	}
	return s, nil
}

// ses, Core Audio ile ses islemleridir; API olmazsa (ses_ac, ses_kis,
// ses_sessiz) ses tuslarina duser.
func (k *Kumanda) ses(ctx context.Context, a protokol.KisayolArg, s protokol.KisayolSonuc, mon []protokol.Monitor) (protokol.KisayolSonuc, *hata) {
	arka := k.a.Arka
	adim := 10
	if a.Deger != nil && a.Ad != protokol.KisayolSesAyarla {
		if *a.Deger < 1 || *a.Deger > 100 {
			return s, hataYap(protokol.HataGecersizArg, "adım 1-100 olmalı (%d)", *a.Deger)
		}
		adim = *a.Deger
	}
	simdi, err := arka.Ses()
	if err == nil {
		var seviye *int
		var sessiz *bool
		switch a.Ad {
		case protokol.KisayolSesDurum:
			s.Ses = &simdi
			return s, nil
		case protokol.KisayolSesAc:
			v, f := min(simdi.Seviye+adim, 100), false
			seviye, sessiz = &v, &f
		case protokol.KisayolSesKis:
			v := max(simdi.Seviye-adim, 0)
			seviye = &v
		case protokol.KisayolSesSessiz:
			v := !simdi.Sessiz
			if a.Sessiz != nil {
				v = *a.Sessiz
			}
			sessiz = &v
		case protokol.KisayolSesAyarla:
			if a.Deger == nil || *a.Deger < 0 || *a.Deger > 100 {
				return s, hataYap(protokol.HataGecersizArg, "ses_ayarla için 0-100 değer gerekir")
			}
			seviye = a.Deger
		}
		yeni, err := arka.SesAyarla(seviye, sessiz)
		if err == nil {
			s.Ses = &yeni
			return s, nil
		}
		if a.Ad == protokol.KisayolSesAyarla {
			return s, hataCevir(err, protokol.HataIcHata)
		}
	} else if a.Ad == protokol.KisayolSesAyarla || a.Ad == protokol.KisayolSesDurum {
		return s, hataCevir(err, protokol.HataDesteklenmiyor)
	}
	if h := k.oturumDenetle(); h != nil {
		return s, hataYap(protokol.HataOturumKilitli, "ses arayüzüne ulaşılamadı ve oturum kilitli (ses tuşları da kullanılamaz): %v", err)
	}
	tus, tekrar := "ses_sessiz", 1
	switch a.Ad {
	case protokol.KisayolSesAc:
		tus, tekrar = "ses_ac", max(1, adim/2)
	case protokol.KisayolSesKis:
		tus, tekrar = "ses_kis", max(1, adim/2)
	}
	akor, _ := klavye.AkorCoz([]string{tus})
	kl, kerr := klavye.Yeni(klavye.Ayar{Surucu: arka.KlavyeSurucu(), Bekle: k.a.Uyu})
	if kerr != nil {
		return s, hataCevir(kerr, protokol.HataIcHata)
	}
	defer kl.Kapat()
	if on, e := arka.OnPlan(mon); e == nil && on != nil && on.Yukseltilmis {
		return s, hataYap(protokol.HataYukseltilmis, "ses arayüzü yok ve ön plandaki pencere yükseltilmiş; ses tuşu da gönderilemedi")
	}
	if e := kl.Akor(ctx, akor, min(tekrar, klavye.EnCokTekrar), nil); e != nil {
		return s, hataCevir(e, protokol.HataIcHata)
	}
	s.Yontem = protokol.YontemTus
	s.Not = fmt.Sprintf("ses arayüzü yok (%v); %s tuşu %d kez basıldı (her biri ~2 puan)", err, tus, tekrar)
	return s, nil
}
