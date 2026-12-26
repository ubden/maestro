//go:build windows

package istemci

import (
	"unsafe"

	"golang.org/x/sys/windows"
)

// arayuzAyrintilari, GetAdaptersAddresses ile her kartin aciklamasini ve
// turunu (IfType) okur: Ethernet kablolu, 802.11 kablosuz, digerleri
// (tunel, PPP, yazilim) sanal sayilir.
func arayuzAyrintilari() func(indeks int, ad string) (kartAyrintisi, bool) {
	harita := map[uint32]kartAyrintisi{}
	boyut := uint32(16 << 10)
	for deneme := 0; deneme < 4; deneme++ {
		tampon := make([]byte, boyut)
		ilk := (*windows.IpAdapterAddresses)(unsafe.Pointer(&tampon[0]))
		err := windows.GetAdaptersAddresses(windows.AF_UNSPEC, windows.GAA_FLAG_SKIP_ANYCAST|windows.GAA_FLAG_SKIP_MULTICAST|windows.GAA_FLAG_SKIP_DNS_SERVER, 0, ilk, &boyut)
		if err == windows.ERROR_BUFFER_OVERFLOW {
			continue
		}
		if err != nil {
			break
		}
		for a := ilk; a != nil; a = a.Next {
			d := kartAyrintisi{aciklama: windows.UTF16PtrToString(a.Description)}
			switch a.IfType {
			case windows.IF_TYPE_ETHERNET_CSMACD:
				d.kablolu = evet()
			case windows.IF_TYPE_IEEE80211:
				d.kablolu = hayir()
			default:
				d.sanal = true
			}
			if a.IfIndex != 0 {
				harita[a.IfIndex] = d
			}
			if a.Ipv6IfIndex != 0 {
				if _, var_ := harita[a.Ipv6IfIndex]; !var_ {
					harita[a.Ipv6IfIndex] = d
				}
			}
		}
		break
	}
	return func(indeks int, _ string) (kartAyrintisi, bool) {
		d, ok := harita[uint32(indeks)]
		return d, ok
	}
}
