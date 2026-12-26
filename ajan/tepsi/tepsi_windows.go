//go:build windows

package tepsi

import (
	"time"

	"fyne.io/systray"
)

// Calistir, tepsi simgesini ana is parcaciginda calistirir; bitir kapaninca
// simgeyi kaldirip doner. Cikis menusu yoktur: parca yalniz servis
// durdugunda (gecerli kodla) ya da oturum kapaninca biter.
//
// simgeye (sol ya da sag) tiklaninca fyne.io/systray'in yerel
// menusu degil, markali menumuz acilir (arayuz_windows.go); systray yalniz
// simge, ipucu ve bildirim icin kullanilir.
func Calistir(a Ayar, gosterimler <-chan Gosterim, bitir <-chan struct{}) {
	ui := yeniArayuz()
	systray.SetOnTapped(ui.tepsiTiklandi)
	systray.SetOnSecondaryTapped(ui.tepsiTiklandi)
	systray.Run(func() { hazir(a, ui, gosterimler, bitir) }, ui.kapat)
}

func hazir(a Ayar, ui *arayuz, gosterimler <-chan Gosterim, bitir <-chan struct{}) {
	systray.SetIcon(IkonBagliDegil)
	systray.SetTitle(baslik)
	systray.SetTooltip(baslik + ": başlıyor")
	var masaGelen <-chan MasaGosterim
	if a.Masa != nil {
		masaGelen = a.Masa.Gosterimler
	}
	var kullanimGelen <-chan KullanimGosterim
	if a.Kullanim != nil {
		kullanimGelen = a.Kullanim.Gosterimler
	}
	var (
		d        = durumOzeti{Ayar: a}
		kodSaati *time.Timer
		kodBitti = make(chan struct{}, 1)
		// Simge ve ipucu yalniz degisince yazilir (masa durumu
		// olculen gurultu tabaniyla birkac saniyede bir gelir).
		sonSimge [2]int
		sonIpucu string
		ilkYayin = true
	)
	yayinla := func() {
		d.Simdi = time.Now()
		b, i := 0, masaIsareti(d.Masa)
		if d.bagli() {
			b = 1
		}
		if s := [2]int{b, int(i)}; ilkYayin || s != sonSimge {
			systray.SetIcon(Ikon(b == 1, i))
			sonSimge = s
		}
		if ip := ipucuMetni(d); ilkYayin || ip != sonIpucu {
			systray.SetTooltip(ip)
			sonIpucu = ip
		}
		ilkYayin = false
		ui.guncelle(menuKur(d), ayrintiKur(d), durdurKur(d))
	}
	go func() {
		yayinla()
		for {
			select {
			case <-bitir:
				systray.Quit()
				return
			case g := <-gosterimler:
				d.Son = g
				if d.bagli() {
					d.SonBagli = time.Now()
				}
				if kodSaati != nil {
					kodSaati.Stop()
					kodSaati = nil
				}
				if g.Servis && g.Durum != nil && g.Durum.Kod != nil {
					if kalan := time.Until(g.Durum.Kod.Bitis); kalan > 0 {
						kodSaati = time.AfterFunc(kalan, func() {
							select {
							case kodBitti <- struct{}{}:
							default:
							}
						})
					}
				}
				yayinla()
			case g := <-masaGelen:
				d.Masa = &g
				yayinla()
			case g := <-kullanimGelen:
				d.Kullanim = &g
				yayinla()
			case <-kodBitti:
				// "Durdur…" gizlenir: kodGecerli simdiye gore yeniden hesaplanir
				// (servisin durum nesnesi degistirilmez).
				yayinla()
			case e := <-ui.eylemler:
				// Masa islemi: tiklama aninda guncel durum ve merkez izniyle
				// yeniden denetlenir (masaIslemi).
				if i, ok := masaIslemi(d, e); ok {
					a.Masa.Islem(i)
				}
			}
		}
	}()
}
