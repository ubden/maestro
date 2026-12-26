package elkontrol

import (
	"errors"
	"time"

	"github.com/ubden/maestro/ajan/el"
	"github.com/ubden/maestro/ajan/masa"
)

// Gorunum, oturumun su anki gorunumudur (bindirme | pencere).
func (o *Oturum) Gorunum() string {
	o.mu.Lock()
	defer o.mu.Unlock()
	if o.gorunum == "" {
		return GorunumPencere
	}
	return o.gorunum
}

// BindirmeKonumu, bindirmenin kapladigi monitorun konumudur.
func (o *Oturum) BindirmeKonumu() masa.Konum {
	o.mu.Lock()
	defer o.mu.Unlock()
	return o.bindirmeKonum
}

func (o *Oturum) oyunda() bool {
	o.mu.Lock()
	defer o.mu.Unlock()
	return o.oyunGizli
}

// gorunumUygula, gorunum canli degisince (ayar panelinden) pencereyi yeni
// gorunume gore yerlestirir: bindirme monitoru kaplar ve tiklama gecirgendir
// (bolgeleri sayfa bildirir); pencere kipi eski kutu (panel aciksa buyuk ve
// tiklanabilir). Ekran bilgisi sayfaya yeniden yollanir (mutlak esleme ve
// imlec cevirisi pencerenin monitorune gore).
func (o *Oturum) gorunumUygula(yeni string) {
	p := o.pen()
	if p == nil {
		return
	}
	o.gecirgenMu.Lock()
	o.mu.Lock()
	o.gorunum = yeni
	panel, b, bv, k, bk := o.panel, o.dugmeBolge, o.dugmeBolgeVar, o.konum, o.bindirmeKonum
	o.mu.Unlock()
	_ = p.TiklanabilirBolgeler(0, nil)
	switch {
	case yeni == GorunumBindirme:
		_ = p.TiklamaGecirgen(true)
		_ = p.Konumla(bk)
	case panel:
		_ = p.Konumla(panelKonumu(k))
		_ = p.TiklamaGecirgen(false)
	default:
		_ = p.TiklamaGecirgen(true)
		_ = p.Konumla(k)
		if bv {
			_ = p.TiklanabilirBolgeler(b.DPR, dugmeBolgesi(b))
		}
	}
	o.gecirgenMu.Unlock()
	if o.mp != nil {
		if mon, dpi, ok := pencereEkrani(o.mp.Tutamac()); ok {
			o.mu.Lock()
			o.ekran.Monitor, o.ekran.DPI = mon, dpi
			o.baslat.Ekran = o.ekran
			e := o.ekran
			o.mu.Unlock()
			_ = p.Gonder("ekran", e)
		}
	}
	o.yaz("görünüm: %s", map[string]string{GorunumBindirme: "BİNDİRME (tam ekran hologram; tıklama geçirgen, yalnız rozet/panel tıklanır)", GorunumPencere: "pencere (küçük önizleme kutusu)"}[yeni])
}

// MasaMikrofonu (masadenet; kurulu urun), masa penceresinin mikrofon
// durumudur: acik ve el ile kapatildi mi. Rozette ve halkanin Mikrofon
// diliminde gosterilir; mikrofon_degistir bunu tersine cevirir.
func (o *Oturum) MasaMikrofonu(acik, elIle bool) {
	o.mikrofonDurumu(el.MikDurum{Bilinen: true, Acik: acik, El: elIle && !acik})
}

func (o *Oturum) mikrofonDurumu(d el.MikDurum) {
	o.mu.Lock()
	o.mik = d
	o.mu.Unlock()
	if p := o.pen(); p != nil {
		_ = p.Gonder("mik_durum", d)
	}
}

// MikrofonDurumu, bilinen son mikrofon durumudur.
func (o *Oturum) MikrofonDurumu() el.MikDurum {
	o.mu.Lock()
	defer o.mu.Unlock()
	return o.mik
}

// mikrofonKisayolu: el isaretinin mikrofon istegi (ic kisayol). Fare ya da
// klavye girdisi olmadigi icin gercek fare duraklatmasi, tiklama yasagi ve
// alistirma kipi engel degildir; yurutucu yoksa (masa penceresi yok)
// reddedilir. mikrofon_degistir bilinen durumu tersine cevirir (bilinmiyorsa
// masa penceresi mikrofonu acik baslatir: kapatir).
func (o *Oturum) mikrofonKisayolu(ks ElKisayolu) {
	o.mu.Lock()
	m, y := o.mik, o.a.Mikrofon
	o.mu.Unlock()
	acik := ks.Ad == el.KisayolMikrofonAc
	if ks.Ad == el.KisayolMikrofonDegistir {
		acik = m.Bilinen && !m.Acik
	}
	var err error
	if y == nil {
		err = errors.New("masa penceresi yok (mikrofon bu çalışmada yönetilmiyor)")
	} else {
		err = y(acik, "el")
	}
	ad := ks.Ad
	if ks.Ad == el.KisayolMikrofonDegistir {
		ad = map[bool]string{true: el.KisayolMikrofonAc, false: el.KisayolMikrofonKapat}[acik]
	}
	s := el.KisayolSonucu{Ad: ad, Tamam: err == nil, Etiket: el.KisayolEtiketi(ad)}
	if err != nil {
		s.Neden = err.Error()
		o.yaz("el işareti: %s yapılmadı: %v", s.Etiket, err)
	} else {
		o.yaz("el işareti: %s (masa penceresine iletildi)", s.Etiket)
	}
	if p := o.pen(); p != nil {
		_ = p.Gonder("kisayol_sonuc", s)
	}
	if h := o.a.Kancalar.Kisayol; h != nil {
		h(ElKisayolu{Ad: ad}, false, err)
	}
}

// etkinlikBildir: el etkinken (ETKIN ve el gorunur, ya da eylem) en cok
// etkinlikAraligi'nda bir Ayar.Etkinlik (masa penceresinin sessizlik sayaci).
func (o *Oturum) etkinlikBildir(k el.Kare) {
	if o.a.Etkinlik == nil || !(k.El && (k.Durum == "ETKIN" || len(k.Eylemler) > 0)) {
		return
	}
	o.mu.Lock()
	simdi := time.Now()
	if simdi.Sub(o.sonEtkinlik) < etkinlikAraligi {
		o.mu.Unlock()
		return
	}
	o.sonEtkinlik = simdi
	o.mu.Unlock()
	go o.a.Etkinlik()
}

// oyunIzle (bindirme): tam ekran ozel kipte Direct3D uygulamasi one gelince
// bindirme cizmeyi birakir ve 1x1'e kuculur (oyunun bagimsiz cevirmesi
// bozulmasin); cikinca geri gelir. 2 sn'de bir SHQueryUserNotificationState.
func (o *Oturum) oyunIzle() {
	t := time.NewTicker(2 * time.Second)
	defer t.Stop()
	for {
		select {
		case <-o.kapanis:
			return
		case <-t.C:
		}
		if o.Gorunum() != GorunumBindirme {
			continue
		}
		oyun := OyunOnde(bildirimDurumu())
		o.mu.Lock()
		degisti := oyun != o.oyunGizli
		o.oyunGizli = oyun
		bk, mon := o.bindirmeKonum, o.ekran.Monitor
		o.mu.Unlock()
		if !degisti {
			continue
		}
		p := o.pen()
		if p == nil {
			continue
		}
		o.gecirgenMu.Lock()
		if oyun {
			_ = p.TiklanabilirBolgeler(0, nil)
			_ = p.Konumla(masa.Mutlak(mon.Sol, mon.Ust, 1, 1))
		} else {
			_ = p.Konumla(bk)
		}
		o.gecirgenMu.Unlock()
		_ = p.Gonder("bindirme_gizle", map[string]any{"gizli": oyun, "neden": "tam ekran Direct3D uygulaması"})
		o.yaz("bindirme %s (tam ekran Direct3D uygulaması %s)", map[bool]string{true: "gizlendi", false: "geri geldi"}[oyun], map[bool]string{true: "önde", false: "kapandı"}[oyun])
	}
}
