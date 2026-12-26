//go:build windows

package main

// Asama 7.5: kurulu ajanin oturum parcasindaki (tepsi) masa denetleyicisi.
// Servis (LocalSystem) mikrofon, pencere ve vekil kullanmaz; hepsi burada,
// kullanicinin oturumunda calisir.

import (
	"context"
	"errors"
	"io"
	"log"
	"path/filepath"
	"sync/atomic"

	"github.com/ubden/maestro/ajan/ekran"
	"github.com/ubden/maestro/ajan/elkontrol"
	"github.com/ubden/maestro/ajan/masa"
	"github.com/ubden/maestro/ajan/masadenet"
	"github.com/ubden/maestro/ajan/oturum"
	"github.com/ubden/maestro/ajan/oturumipc"
	"github.com/ubden/maestro/ajan/tepsi"
	"github.com/ubden/maestro/surum"
)

// tepsiGosterimi, denetleyicinin durumunun tepsideki karsiligidir.
func tepsiGosterimi(d masadenet.Durum) tepsi.MasaGosterim {
	return tepsi.MasaGosterim{Kip: d.Kip, Aciklama: d.Aciklama, Mikrofon: d.Mikrofon, Pencere: d.Pencere, Kamera: d.Kamera,
		KameraVar: d.KameraVar, Duraklatildi: d.Duraklatildi, Acilabilir: d.Acilabilir,
		IzinVar: d.IzinVar, MasaIzni: d.IzinMasa, DinlemeIzni: d.IzinDinleme, ElIzni: d.IzinEl,
		MikAygit: d.MikAygit, MikSecim: d.MikSecim, MikYedek: d.MikYedek, MikSessiz: d.MikSessiz, MikTaban: d.MikTaban, MikTabanVar: d.MikTabanVar}
}

// sonMasaGonder, tamponlu kanala son degeri koyar (eskisini atar).
func sonMasaGonder(k chan tepsi.MasaGosterim, g tepsi.MasaGosterim) {
	for {
		select {
		case k <- g:
			return
		default:
		}
		select {
		case <-k:
		default:
		}
	}
}

// servisBilgisi, servisin boru durumunu denetleyicinin bilgisine cevirir.
// kilitServisten: oturum izleyicisi (WTS) kurulamadiysa bu oturumun kilidi
// servisin durumundan alinir.
func servisBilgisi(bagli bool, d *oturumipc.Durum, oturumKimligi uint32, kilitServisten bool) masadenet.ServisBilgisi {
	if !bagli || d == nil {
		return masadenet.ServisBilgisi{}
	}
	s := masadenet.ServisBilgisi{Bagli: true, MasaKapali: d.MasaKapali, MerkezBagli: d.Bagli, Ajan: d.AjanID, Izinler: d.Izinler}
	if kilitServisten {
		for _, o := range d.Oturumlar {
			if o.Kimlik == oturumKimligi {
				k := o.Kilitli || !o.Etkin
				s.Kilitli = &k
			}
		}
	}
	return s
}

// elKurucu, kurulu urunun kamera kurucusudur (Asama 8.3): elkontrol.UrunAc.
// El penceresi masa penceresinin yerinden kacar (dar ekranda ustune
// tasinir); el klasoru (WebView2 profili, ayar.json) klasor'dur, MediaPipe
// varliklari %LOCALAPPDATA%\Maestro\el-varliklar\<surum>. El gunlugu masa
// gunlugune ("masa: el: ...") gider.
//
// Bindirme: dn, masa denetleyicisidir (kurulus sirasi yuzunden
// islev): el isaretinin mikrofon istegi (ElMikrofon) ve el etkinligi
// (ElEtkinlik) ona gider; denetleyici masa penceresinin mikrofon durumunu el
// oturumuna (KameraMikrofonu) geri bildirir.
//
// Asama 13.8: fl (bos olabilir), el kontrolunun cihazlar arasi firlatma
// istemcisidir (oturum borusu → servis → merkez).
func elKurucu(klasor string, gunluk *log.Logger, dn func() *masadenet.Denetleyici, fl *oturum.Firlatici) masadenet.KameraKurucu {
	masaKonumu := masadenet.VarsayilanKonum
	pencereGunlugu := log.New(gunluk.Writer(), "el penceresi: ", 0)
	var firlat elkontrol.FirlatYurutucu
	if fl != nil {
		firlat = urunFirlatici{f: fl, gunluk: gunluk}
	}
	return func(ctx context.Context, ilerleme func(string)) (masadenet.Kamera, error) {
		o, err := elkontrol.UrunAc(ctx, elkontrol.UrunAyari{Firlat: firlat, Klasor: klasor, Konum: elkontrol.ElKonumu(&masaKonumu),
			Gunluk: func(b string, a ...any) { gunluk.Printf("masa: el: "+b, a...) }, PencereGunlugu: pencereGunlugu,
			// Asama 13: el hareketlerinin adlandirilmis kisayollari oturum parcasinin kumandasina gider.
			Kisayol: elKisayolYurutucu,
			Mikrofon: func(acik bool, neden string) error {
				if d := dn(); d != nil {
					return d.ElMikrofon(acik, neden)
				}
				return errors.New("masa denetleyicisi yok")
			},
			Etkinlik: func() {
				if d := dn(); d != nil {
					d.ElEtkinlik()
				}
			}}, ilerleme)
		if err != nil {
			return nil, err
		}
		return o, nil
	}
}

// masaKancasi, oturum.Secenekler.Masa'dir: gercek dinleyici, vekil ve
// pencereyle denetleyiciyi kurar; WebView2 profili ve yerel kayit
// %LOCALAPPDATA%\Maestro\masa altindadir.
func masaKancasi(b oturum.MasaBaglami) *oturum.MasaKancalari {
	return masaKancasiKur(b, masadenet.VarsayilanKlasor(), nil)
}

// masaKancasiKur, masaKancasi'nin ayarlanabilir bicimidir (masa-dene
// zincir de kullanir). degistir (bos olabilir) denetleyici ayarini
// degistirir.
// oturumMasasi (0.7.22), oturum parcasinin masa denetleyicisidir (masaKancasiKur kurar); kumandanin masa_ac
// kisayolu (panel: "Ana PC'ye geç" dendiginde pencere kapaliysa) bununla pencereyi acar.
var oturumMasasi atomic.Pointer[masadenet.Denetleyici]

// oturumMasasiniAc, kumanda.Ayar.MasaAc'tir: pencereyi tepsi "Pencereyi aç" ile ayni yoldan acar.
func oturumMasasiniAc() error {
	d := oturumMasasi.Load()
	if d == nil {
		return errors.New("masa denetleyicisi çalışmıyor (masa kipi kapalı ya da oturum parçası yeni başladı)")
	}
	d.AcNedenli(masadenet.AcilisUzak)
	return nil
}

func masaKancasiKur(b oturum.MasaBaglami, klasor string, degistir func(*masadenet.Ayar)) *oturum.MasaKancalari {
	// Masa gunlugu hem servis gunlugune hem kullanici basina kalici, boyutu
	// sinirli tani gunlugune (klasor\gunluk.txt) gider (Asama 7.5 duzeltmesi).
	var yazicilar []io.Writer
	if b.Gunluk != nil {
		yazicilar = append(yazicilar, b.Gunluk.Writer())
	}
	tani, err := masadenet.TaniGunlugu(klasor)
	if err == nil {
		yazicilar = append(yazicilar, tani)
	} else if b.Gunluk != nil {
		b.Gunluk.Printf("masa: tanı günlüğü açılamadı: %v", err)
	}
	gunluk := log.New(io.MultiWriter(yazicilar...), "", 0)
	gunluk.Printf("masa: denetleyici başlıyor (sürüm %s, oturum %d)", surum.Surum, b.Oturum)
	// Bindirme: Maestro'nun ekran goruntusu (kumanda, ajan/ekran
	// Yakala) alinirken el penceresi (hologram ve kamera onizlemesi)
	// WDA_EXCLUDEFROMCAPTURE ile gecici olarak gizlenir; baska yakalamalar etkilenmez.
	ekran.YakalamaKancasiKur(masa.MaestroYakalamasi)
	onb := masadenet.YeniBiletOnbellegi(b.Biletci.BiletAl)
	tepsiK := make(chan tepsi.MasaGosterim, 1)
	var dnp atomic.Pointer[masadenet.Denetleyici]
	a := masadenet.Ayar{
		Dinleyici: masadenet.GercekDinleyici(gunluk),
		Vekil: masadenet.GercekVekilDonusumlu(onb, gunluk, func(neden string) {
			if d := dnp.Load(); d != nil {
				d.SayfaDegisti(neden)
			}
		}),
		Pencere:      masadenet.GercekPencere(masadenet.PencereSecenekleri{VeriKlasoru: filepath.Join(klasor, "webview2"), Gunluk: gunluk}),
		AyarOku:      masadenet.AyarOkuyucu(onb, nil),
		GirisDenetle: masadenet.GirisDenetleyici(onb, nil),
		BiletUnut:    func() { onb.Unut("") },
		Kayitci:      masadenet.DosyaKayitci{Yol: filepath.Join(klasor, "ayar.json")},
		Bildir: func(m string) {
			if !b.Tepsisiz {
				_ = tepsi.Bildir("Maestro masa", m)
			}
		},
		Durum: func(d masadenet.Durum) {
			sonMasaGonder(tepsiK, tepsiGosterimi(d))
			if b.Durum != nil {
				b.Durum(d.Bilgi())
			}
		},
		Gunluk: gunluk,
		// Asama 8.3: "kamera ile kontrolü aç" sözü ayri el penceresini
		// (elkontrol) acar; kamera yalniz sozle acilir, masa penceresiyle
		// (once) kapanir. El klasoru masa klasorunun yanindadir.
		Kamera: elKurucu(filepath.Join(filepath.Dir(klasor), "el"), gunluk, dnp.Load, b.Firlatici),
		// etkin kayit aygitlari (salt okunur) bilgi.masa ile
		// merkeze gider; konsolda alkis mikrofonu buradan secilir.
		Mikrofonlar: masadenet.GercekMikrofonlar,
	}
	if degistir != nil {
		degistir(&a)
	}
	dn := masadenet.Baslat(a)
	dnp.Store(dn)
	oturumMasasi.Store(dn)
	kilitServisten := false
	izDur, err := masadenet.OturumIzle(dn.Kilit)
	if err != nil {
		kilitServisten = true
		gunluk.Printf("masa: oturum izleyicisi kurulamadı (kilit servisin durumundan alınacak): %v", err)
	}
	return &oturum.MasaKancalari{
		Bitince: func() {
			if izDur != nil {
				izDur()
			}
			oturumMasasi.CompareAndSwap(dn, nil)
			dn.Durdur()
			if tani != nil {
				gunluk.Printf("masa: denetleyici durdu")
				_ = tani.Kapat()
			}
		},
		ServisDurumu: func(bagli bool, d *oturumipc.Durum) {
			dn.ServisDurumu(servisBilgisi(bagli, d, b.Oturum, kilitServisten))
		},
		Tepsi: &tepsi.MasaAyari{Gosterimler: tepsiK, Islem: func(i tepsi.MasaIslemi) {
			// Tepsinin goroutine'i bekletilmez.
			go func() {
				switch i {
				case tepsi.MasaDuraklat:
					dn.Duraklat(true)
				case tepsi.MasaSurdur:
					dn.Duraklat(false)
				case tepsi.MasaAc:
					dn.Ac()
				case tepsi.MasaKapat:
					dn.Kapat()
				case tepsi.MasaKameraKapat:
					dn.KameraKapat()
				}
			}()
		}},
	}
}
