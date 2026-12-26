package istemci

import (
	"net"
	"strings"

	"github.com/ubden/maestro/protokol"
)

// hamArayuz, suzgecten onceki ag kartidir.
type hamArayuz struct {
	Ad       string
	Aciklama string // Windows'ta bagdastiricinin aciklamasi ("Intel(R) Ethernet ...")
	Mac      string
	Acik     bool
	Donus    bool // geri dongu
	Adresler []*net.IPNet
	Kablolu  *bool
	// Sanal, platformun kesin bilgisidir: Windows'ta IfType Ethernet ya da
	// 802.11 degil, Linux'ta /sys/class/net/<ad>/device yok.
	Sanal bool
}

// sanalAdOnekleri, adin basinda gecince kartin sanal sayildigi parcalardir
// (kucuk harfle karsilastirilir).
var sanalAdOnekleri = []string{"br-", "veth", "docker", "wg", "tun", "tap", "virbr", "vmnet", "vboxnet", "zt", "utun"}

// sanalAdParcalari, adin ya da aciklamanin icinde gecince kartin sanal
// sayildigi parcalardir.
var sanalAdParcalari = []string{
	"vethernet", "virtualbox", "vmware", "hyper-v", "wsl", "docker", "tailscale",
	"bluetooth", "loopback", "virtual", "vpn", "tap-windows", "tunnel", "pseudo",
	"miniport", "wintun", "wireguard", "zerotier", "openvpn",
}

// sanalGorunuyor, ad ya da aciklama sanal bir karti andiriyor mu.
func sanalGorunuyor(ad, aciklama string) bool {
	k := strings.ToLower(ad)
	for _, o := range sanalAdOnekleri {
		if strings.HasPrefix(k, o) {
			return true
		}
	}
	metin := k + " " + strings.ToLower(aciklama)
	for _, p := range sanalAdParcalari {
		if strings.Contains(metin, p) {
			return true
		}
	}
	return false
}

// arayuzleriSuz, acik, geri dongu olmayan, MAC ve IPv4 adresi olan kartlari
// bildirir. Sanal gorunen kartlar (Hyper-V, WSL, Docker, VPN, Tailscale...)
// gercek kart varsa atilir; yalniz sanal kart varsa onlar bildirilir.
func arayuzleriSuz(liste []hamArayuz) []protokol.AgArayuzu {
	gercek, sanal := []protokol.AgArayuzu{}, []protokol.AgArayuzu{}
	for _, a := range liste {
		if !a.Acik || a.Donus || a.Mac == "" {
			continue
		}
		sanalMi := a.Sanal || sanalGorunuyor(a.Ad, a.Aciklama)
		for _, ipnet := range a.Adresler {
			ip4 := ipnet.IP.To4()
			if ip4 == nil || ip4.IsLinkLocalUnicast() || ip4.IsLoopback() {
				continue
			}
			maske := ipnet.Mask
			if len(maske) == net.IPv6len {
				maske = maske[12:]
			}
			ag := &net.IPNet{IP: ip4.Mask(maske), Mask: maske}
			kart := protokol.AgArayuzu{Ad: a.Ad, Mac: a.Mac, IP: ip4.String(), CIDR: ag.String(), Kablolu: a.Kablolu}
			if sanalMi {
				sanal = append(sanal, kart)
			} else {
				gercek = append(gercek, kart)
			}
		}
	}
	if len(gercek) > 0 {
		return gercek
	}
	return sanal
}

// agArayuzleri, cihazin ag kartlarini suzerek listeler.
func agArayuzleri() []protokol.AgArayuzu {
	arayuzler, err := net.Interfaces()
	if err != nil {
		return []protokol.AgArayuzu{}
	}
	ayrinti := arayuzAyrintilari()
	var liste []hamArayuz
	for _, a := range arayuzler {
		h := hamArayuz{
			Ad:    a.Name,
			Acik:  a.Flags&net.FlagUp != 0,
			Donus: a.Flags&net.FlagLoopback != 0,
		}
		if len(a.HardwareAddr) > 0 {
			h.Mac = a.HardwareAddr.String()
		}
		if d, ok := ayrinti(a.Index, a.Name); ok {
			h.Aciklama, h.Kablolu, h.Sanal = d.aciklama, d.kablolu, d.sanal
		}
		adresler, err := a.Addrs()
		if err != nil {
			continue
		}
		for _, adr := range adresler {
			if ipnet, ok := adr.(*net.IPNet); ok {
				h.Adresler = append(h.Adresler, ipnet)
			}
		}
		liste = append(liste, h)
	}
	return arayuzleriSuz(liste)
}

// kartAyrintisi, platformdan gelen ek kart bilgisidir.
type kartAyrintisi struct {
	aciklama string
	kablolu  *bool
	sanal    bool
}

func evet() *bool  { b := true; return &b }
func hayir() *bool { b := false; return &b }
