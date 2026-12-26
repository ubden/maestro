package istemci

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"net"
	"strconv"
	"strings"
	"time"

	"github.com/ubden/maestro/protokol"
)

// wolPort, sihirli paketin gonderildigi UDP portudur (sinamada degistirilir).
var wolPort = 9

const (
	wolTekrar  = 3
	wolAraligi = 100 * time.Millisecond
)

// sihirliPaket, Wake-on-LAN paketini kurar: 6 x 0xFF, ardindan 16 kez MAC.
func sihirliPaket(mac net.HardwareAddr) []byte {
	paket := bytes.Repeat([]byte{0xFF}, 6)
	for i := 0; i < 16; i++ {
		paket = append(paket, mac...)
	}
	return paket
}

// wolHedefi, paketin hangi yerel adresten hangi adrese gidecegini tutar.
type wolHedefi struct {
	yerel string // bos: isletim sistemi secer
	hedef string
}

// yayinHedefleri, yayin adresi verilmediginde kullanilan hedefleri cikarir:
// her ag kartindan hem sinirli yayin (255.255.255.255) hem o agin yonlu
// yayin adresi.
func yayinHedefleri() []wolHedefi {
	hedefler := []wolHedefi{{hedef: "255.255.255.255"}}
	arayuzler, err := net.Interfaces()
	if err != nil {
		return hedefler
	}
	for _, a := range arayuzler {
		if a.Flags&net.FlagUp == 0 || a.Flags&net.FlagLoopback != 0 || a.Flags&net.FlagBroadcast == 0 {
			continue
		}
		adresler, err := a.Addrs()
		if err != nil {
			continue
		}
		for _, adr := range adresler {
			ipnet, ok := adr.(*net.IPNet)
			if !ok {
				continue
			}
			ip4 := ipnet.IP.To4()
			maske := ipnet.Mask
			if len(maske) == net.IPv6len {
				maske = maske[12:]
			}
			if ip4 == nil || len(maske) != net.IPv4len || ip4.IsLinkLocalUnicast() {
				continue
			}
			if birler, _ := maske.Size(); birler >= 31 {
				continue // /31 ve /32'de yayin adresi yok
			}
			yayin := make(net.IP, net.IPv4len)
			for i := range yayin {
				yayin[i] = ip4[i] | ^maske[i]
			}
			hedefler = append(hedefler,
				wolHedefi{yerel: ip4.String(), hedef: "255.255.255.255"},
				wolHedefi{yerel: ip4.String(), hedef: yayin.String()},
			)
		}
	}
	return hedefler
}

// wolYurut, sihirli paketi UDP 9'a 3 kez gonderir.
func wolYurut(ctx context.Context, arg json.RawMessage, cikti ciktiYaz) (int, string, any) {
	var a protokol.WolArg
	if err := argCoz(arg, &a); err != nil {
		cikti(protokol.AkisErr, "wol görevi: argüman bozuk\n")
		return -1, protokol.HataGecersizArg, nil
	}
	mac, err := net.ParseMAC(strings.TrimSpace(a.Mac))
	if err != nil || len(mac) != 6 {
		cikti(protokol.AkisErr, fmt.Sprintf("wol görevi: MAC adresi geçersiz: %q\n", a.Mac))
		return -1, protokol.HataGecersizArg, nil
	}
	var hedefler []wolHedefi
	if yayin := strings.TrimSpace(a.Yayin); yayin != "" {
		ip := net.ParseIP(yayin)
		if ip == nil || ip.To4() == nil {
			cikti(protokol.AkisErr, fmt.Sprintf("wol görevi: yayın adresi geçersiz: %q\n", a.Yayin))
			return -1, protokol.HataGecersizArg, nil
		}
		hedefler = []wolHedefi{{hedef: ip.To4().String()}}
	} else {
		hedefler = yayinHedefleri()
	}

	paket := sihirliPaket(mac)
	sonuc := protokol.WolSonuc{Hedefler: []string{}}
	gorulen := map[string]bool{}
	for tur := 0; tur < wolTekrar; tur++ {
		if tur > 0 {
			select {
			case <-ctx.Done():
				return -1, "", nil
			case <-time.After(wolAraligi):
			}
		}
		for _, h := range hedefler {
			if err := wolGonder(h, paket); err != nil {
				if tur == 0 {
					cikti(protokol.AkisErr, fmt.Sprintf("%s → %s gönderilemedi: %v\n", yerelAd(h.yerel), h.hedef, err))
				}
				continue
			}
			sonuc.PaketSayisi++
			if !gorulen[h.hedef] {
				gorulen[h.hedef] = true
				sonuc.Hedefler = append(sonuc.Hedefler, h.hedef)
			}
		}
	}
	if sonuc.PaketSayisi == 0 {
		return -1, protokol.HataGonderilemedi, nil
	}
	cikti(protokol.AkisOut, fmt.Sprintf("sihirli paket gönderildi: %s → %s (%d paket)\n", mac, strings.Join(sonuc.Hedefler, ", "), sonuc.PaketSayisi))
	return 0, "", sonuc
}

func yerelAd(yerel string) string {
	if yerel == "" {
		return "varsayılan arayüz"
	}
	return yerel
}

// wolGonder, tek paketi yollar. Go, UDP soketlerinde yayini (SO_BROADCAST)
// kendisi acar.
func wolGonder(h wolHedefi, paket []byte) error {
	baglanti, err := net.ListenPacket("udp4", net.JoinHostPort(h.yerel, "0"))
	if err != nil {
		return err
	}
	defer baglanti.Close()
	hedef, err := net.ResolveUDPAddr("udp4", net.JoinHostPort(h.hedef, strconv.Itoa(wolPort)))
	if err != nil {
		return err
	}
	_ = baglanti.SetWriteDeadline(time.Now().Add(2 * time.Second))
	_, err = baglanti.WriteTo(paket, hedef)
	return err
}
