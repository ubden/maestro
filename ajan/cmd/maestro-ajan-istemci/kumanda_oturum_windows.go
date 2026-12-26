//go:build windows

package main

// Asama 9: kurulu ajanin oturum parcasindaki ekran ve girdi gorevleri
// (ajan/kumanda, gercek Windows arkasi) ve tepsinin "Maestro bu bilgisayari
// kullaniyor" bolumu. Servis (LocalSystem, oturum 0) ekrana ve girdiye
// erisemez; hepsi kullanicinin oturumunda calisir.

import (
	"context"
	"encoding/json"
	"errors"
	"sync/atomic"
	"time"

	"github.com/ubden/maestro/ajan/elkontrol"
	"github.com/ubden/maestro/ajan/istemci"
	"github.com/ubden/maestro/ajan/kumanda"
	"github.com/ubden/maestro/ajan/oturum"
	"github.com/ubden/maestro/ajan/tarayici"
	"github.com/ubden/maestro/ajan/tepsi"
	"github.com/ubden/maestro/protokol"
)

// oturumKumandasi, oturum parcasinin kumandasidir (kumandaKancasi kurar). El
// kontrolunun (Asama 13) adlandirilmis kisayollari bunun uzerinden yurutulur:
// Maestro'nun girdi gorevleriyle ayni kilit ve ayni onay yuzeyi denetimi.
var oturumKumandasi atomic.Pointer[kumanda.Kumanda]

// elKisayolYurutucu, el kontrolunun kisayol yurutucusudur (kurulu urun).
func elKisayolYurutucu(ctx context.Context, k elkontrol.ElKisayolu) error {
	km := oturumKumandasi.Load()
	if km == nil {
		return errors.New("kumanda hazır değil")
	}
	return km.ElKisayol(ctx, elIstegi(k))
}

// elIstegi, el kontrolunun istegini kumandanin istegine cevirir.
func elIstegi(k elkontrol.ElKisayolu) kumanda.ElIstegi {
	i := kumanda.ElIstegi{Ad: k.Ad, Yon: k.Yon, Adim: k.Adim, DX: k.DX, DY: k.DY, Tekerlek: k.Tekerlek}
	if k.Imlec != nil {
		i.Imlec = &protokol.Nokta{X: k.Imlec.X, Y: k.Imlec.Y}
	}
	return i
}

// sonKullanimGonder, tamponlu kanala son degeri koyar (eskisini atar).
func sonKullanimGonder(k chan tepsi.KullanimGosterim, g tepsi.KullanimGosterim) {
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

// tepsiKullanimi, kumandanin durumunun tepsideki karsiligidir.
func tepsiKullanimi(d kumanda.Durum) tepsi.KullanimGosterim {
	return tepsi.KullanimGosterim{Kullaniyor: d.Kullaniyor, Tur: d.Tur, Ozet: d.Ozet, SonGirdi: d.SonGirdi, SonEkran: d.SonEkran, EkranAlani: d.EkranAlani}
}

// kumandaKancasi, oturum.Secenekler.Kumanda'dir.
func kumandaKancasi(b oturum.KumandaBaglami) *oturum.KumandaKancalari {
	kanal := make(chan tepsi.KullanimGosterim, 1)
	var sonDurum atomic.Pointer[kumanda.Durum] // 0.7.23: son girdiden Maestro'nun kendi girdisi ayiklanir
	km := kumanda.Yeni(kumanda.Ayar{
		Arka: kumanda.Gercek(), Gunluk: b.Gunluk,
		Durum: func(d kumanda.Durum) {
			sonDurum.Store(&d)
			sonKullanimGonder(kanal, tepsiKullanimi(d))
		},
		MasaAc: oturumMasasiniAc,
	})
	oturumKumandasi.Store(km)
	gorevler := km.IstemciGorevleri()
	if !b.Tepsisiz {
		// Asama 13.8: alicida gorunur bildirim (firlatma); tepsi simgesi gerekir.
		gorevler[protokol.TurBildirim] = bildirimYurut
		// Otonom Asama 3 (gostererek ogretme): sahibinin Chrome'unda kayit ve
		// tekrar (playwright-cli + Playwright Extension). Kayit gorunur olmali:
		// tepsi balonu gerekir, bu yuzden yalniz tepsili parcada.
		ta := tarayici.GercekAyar()
		ta.Gunluk = b.Gunluk
		ta.Bildir = func(baslik, metin string) { _ = tepsi.Bildir(baslik, metin) }
		ty := tarayici.Yeni(ta)
		gorevler[protokol.TurTarayici] = func(ctx context.Context, ham json.RawMessage, cikti istemci.CiktiYaz) (int, string, any) {
			return ty.Yurut(ctx, ham, cikti)
		}
	}
	maestroGirdi := func() (bool, time.Time) {
		if d := sonDurum.Load(); d != nil {
			return d.Kullaniyor, d.SonGirdi
		}
		return false, time.Time{}
	}
	return &oturum.KumandaKancalari{Gorevler: gorevler, Tepsi: &tepsi.KullanimAyari{Gosterimler: kanal}, MaestroGirdi: maestroGirdi, Merkez: km.MerkezAyarla, Bitince: func() {
		oturumKumandasi.CompareAndSwap(km, nil)
		km.Kapat()
	}}
}
