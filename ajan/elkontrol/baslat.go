package elkontrol

import (
	"context"
	"errors"
	"fmt"
	"net"
	"net/http"
	"time"

	"github.com/ubden/maestro/ajan/el"
	"github.com/ubden/maestro/ajan/fare"
	"github.com/ubden/maestro/ajan/masa"
)

// Baslat, el kontrolu oturumunu kurar: el sayfasinin yerel sunucusu
// (127.0.0.1, rastgele port; yalniz o Host), fare koprusu (KipGercek'te
// SendInput, KipAlistirma'da girdi yok), gercek fare ve kisayol dinleyicisi,
// el penceresi (tiklama gecirgen, odak calmaz, her zaman ustte; kamera izni
// yalniz el sayfasinin kokenine, mikrofon hic; gezinti yalniz o kokene).
// HazirBekle'de sayfa hazir olana (kamera ve model calisiyor) dek bekler;
// olmazsa oturumu kapatip hata doner. Windows disinda pencere kurulamaz
// (masa.ErrDesteklenmiyor).
func Baslat(ctx context.Context, a Ayar) (o *Oturum, err error) {
	o = yeniOturum(a)
	a = o.a
	if a.Kip != KipAlistirma && a.Kip != KipGercek {
		return nil, fmt.Errorf("el kontrolü: bilinmeyen kip %q", a.Kip)
	}
	if a.Kaynak != KaynakKamera && a.Kaynak != KaynakSentetik {
		return nil, fmt.Errorf("el kontrolü: bilinmeyen kaynak %q", a.Kaynak)
	}
	if a.Kaynak == KaynakKamera && a.Depo == nil {
		return nil, ErrKameraKaynagiDeposuz
	}
	if a.VeriKlasoru == "" {
		return nil, errors.New("el kontrolü: VeriKlasoru zorunlu (el penceresinin WebView2 profili)")
	}
	if err := o.ayar.Denetle(); err != nil {
		return nil, err
	}
	defer func() {
		if err != nil {
			_ = o.KapatNeden("kurulamadı: " + err.Error())
			o = nil
		}
	}()

	// Yerel sunucu (yalniz bu Host; DNS yeniden baglama ve baska adlar 403).
	l, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		return o, err
	}
	makine := l.Addr().String()
	o.koken = "http://" + makine
	o.sunucu = &http.Server{Handler: el.Isleyici(el.SunucuAyari{Makine: makine, Depo: a.Depo}), ReadHeaderTimeout: 5 * time.Second}
	go func() { _ = o.sunucu.Serve(l) }()

	// Fare koprusu: alistirmada gercek imleci okuyan ama girdi vermeyen surucu. Girdi ImzaEl ile isaretlenir (0.7.11):
	// masa penceresi gorevin (Maestro) girdisini yok sayar, sahibinin eliyle verdigini gecirir.
	o.gercek = fare.GercekEl()
	o.okur = o.gercek
	surucu := fare.Alistirma(o.gercek)
	if a.Kip == KipGercek {
		surucu = o.gercek
	}
	if o.f, err = fare.Yeni(fare.Ayar{Surucu: surucu, HizSiniri: int(o.ayar.Sayi("hiz_siniri_px")), TiklamaYok: a.TiklamaYok, Olay: o.fareOlayi}); err != nil {
		return o, fmt.Errorf("fare köprüsü: %w", err)
	}

	// Dinleyici: kullanici faresi ve kisayollar (alinmissa yedekleri).
	da := fare.DinleyiciAyari{Fare: o.kullaniciFaresi, Kisayol: o.kisayolGeldi, Imza: fare.ImzaEl}
	for _, g := range a.Kisayollar {
		da.Kisayollar = append(da.Kisayollar, g.Istenen)
		da.Yedekler = append(da.Yedekler, g.Yedek)
		o.kisayolIs = append(o.kisayolIs, g.Is)
	}
	fd, err := fare.Dinle(da)
	if err != nil {
		return o, fmt.Errorf("fiziksel fare algılayıcısı kurulamadı: %w", err)
	}
	o.fd, o.d = fd, fd
	o.kisayolSonuclari(a.Kisayollar)

	if a.FareBosBekle > 0 {
		// Masadaki kullanici fareyi kullaniyorsa sinama hemen duraklar; once
		// fare 1,5 sn bos kalana dek beklenir. Pencere kurulmadan ONCE.
		bekle := time.Now()
		for time.Since(bekle) < a.FareBosBekle {
			if s := fd.SonHarici(); s.IsZero() || time.Since(s) > 1500*time.Millisecond {
				break
			}
			if time.Since(bekle) < 50*time.Millisecond {
				o.yaz("sınama: gerçek fare kullanılıyor; 1,5 sn boş kalması bekleniyor (fareye dokunmayın)…")
			}
			time.Sleep(100 * time.Millisecond)
		}
	}

	// El penceresi. Bindirme (varsayilan): imlecin (ya da birincil) monitorunu
	// kaplar; pencere: eski kutu (a.Konum). Iki gorunumde de tiklama gecirgen
	// ve Maestro'nun kendi ekran goruntusunden gizli (kamera onizlemesi ve el
	// iskeleti kamera verisinin turevidir; Maestro'ya goruntuyle gitmesin).
	o.gorunum = Gorunum(o.ayar)
	monl, imlecN := monitorlerVeImlec()
	if mon, ok := MonitorSec(monl, imlecN, o.ayar.Metin("bindirme_monitor")); ok {
		o.bindirmeKonum = BindirmeKonumu(mon)
	} else {
		o.bindirmeKonum = masa.TamCalismaAlani()
	}
	ilkKonum := a.Konum
	if o.gorunum == GorunumBindirme {
		ilkKonum = o.bindirmeKonum
	}
	if a.Mikrofon == nil {
		o.mik = el.MikDurum{Not: "masa penceresi yok"}
	}
	o.adres = o.koken + "/?kaynak=" + a.Kaynak
	p, err := masa.Yeni(masa.Ayar{Adres: o.adres, Konum: ilkKonum, VeriKlasoru: a.VeriKlasoru,
		MedyaKokenleri: []string{o.koken}, MikrofonYok: true, GezintiKokenleri: []string{o.koken},
		TiklamaGecirgen: true, Dil: "tr-TR", GelistiriciAraclari: a.Gelistirici, Baslik: "Maestro El", Gunluk: a.PencereGunlugu,
		MaestroYakalamasindaGizli: true})
	if err != nil {
		return o, fmt.Errorf("el penceresi kurulamadı: %w", err)
	}
	o.mu.Lock()
	o.mp, o.p = p, p // dinleyicinin geri cagrilari pen() ile okur
	o.mu.Unlock()
	// Tarayici sureci ve alt surecleri masa paketinin "kapaninca oldur" is
	// nesnesindedir: bu surec sert sonlandirilsa da WebView2 surecleri kalmaz.
	o.tPID, _ = p.TarayiciPID()
	sanal, _ := fare.SanalEkran()
	mon, dpi, ok := pencereEkrani(p.Tutamac())
	if !ok {
		mon = el.Dikdortgen{Sol: sanal.Sol, Ust: sanal.Ust, Genislik: sanal.Genislik, Yukseklik: sanal.Yukseklik}
	}
	o.ekran = el.Ekran{Monitor: mon, Sanal: el.Dikdortgen{Sol: sanal.Sol, Ust: sanal.Ust, Genislik: sanal.Genislik, Yukseklik: sanal.Yukseklik}, DPI: dpi}
	tanimlar, _ := el.Tanimlar()
	o.mu.Lock()
	o.baslat = el.Baslat{Kip: a.Kip, Kaynak: a.Kaynak, Senaryo: a.Senaryo, Ayar: o.ayar, Tanimlar: tanimlar, Kisayollar: o.kisayolSn,
		AyarDosya: a.AyarYolu, Ekran: o.ekran, Ipucu: a.Ipucu}
	o.mu.Unlock()
	o.pano = panoyaYaz
	// Kuruldu, ileti isleyicisinden ONCE (kancalar oturumu gorsun); kisa
	// olmali: isleyici kaydedilmeden gelen sayfa iletisi atilir (sayfanin ilk
	// iletisi yuklenince, en erken ~100 ms sonra gelir).
	if h := a.Kancalar.Kuruldu; h != nil {
		h(o)
	}
	o.araBaslat()
	p.IletiIsleyici(o.ileti)
	p.IzinKaydi(o.izin)
	go o.izle()
	go o.oyunIzle()
	if !a.HazirBekle {
		if a.KendiKapan {
			go o.kendiKapan()
		}
		return o, nil
	}
	select {
	case <-o.hazirC:
		if a.KendiKapan {
			go o.kendiKapan()
		}
		return o, nil
	case n := <-o.cikis:
		return o, errors.New(n)
	case <-ctx.Done():
		return o, fmt.Errorf("el kontrolü açılırken iptal edildi: %w", ctx.Err())
	}
}

// kisayolSonuclari, dinleyicinin kayit sonuclarini (gercekten kayitli
// kisayollar ve notlar) saklar.
func (o *Oturum) kisayolSonuclari(girdiler []KisayolGirdisi) {
	durum := map[string][]string{"kapat": {}, "panel": {}}
	var notlar []string
	for i, g := range girdiler {
		ad := []string{"kapat", "panel"}[g.Is]
		kayitli, var_ := o.fd.KayitliKisayol(i)
		err := o.fd.KisayolHatasi(i)
		var n string
		switch {
		case !var_:
			n = fmt.Sprintf("%s (%s): KAYDEDİLEMEDİ (%v)", g.Istenen, IsAdi(g.Is), err)
		case err != nil:
			n = fmt.Sprintf("%s (%s): %v", g.Istenen, IsAdi(g.Is), err)
		default:
			n = fmt.Sprintf("%s (%s) kayıtlı", g.Istenen, IsAdi(g.Is))
		}
		if var_ {
			durum[ad] = append(durum[ad], kayitli.Metin)
		}
		notlar = append(notlar, n)
	}
	o.mu.Lock()
	o.kisayolSn, o.kisayolNotu = durum, notlar
	o.mu.Unlock()
}
