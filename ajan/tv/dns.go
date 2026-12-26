package tv

import (
	"encoding/binary"
	"errors"
	"net"
	"strings"
)

// En kucuk mDNS (RFC 6762) istemcisi: tek PTR sorusu (QU: yanit tek
// noktaya), yanittaki PTR/SRV/TXT/A kayitlarinin cozumu (ad sikistirmasi
// dahil). Kayitlarin icerigi veridir: yalniz ad ve model metni olarak
// kullanilir; adresi her zaman yanitin geldigi IP'dir.

const (
	dnsA   = 1
	dnsPTR = 12
	dnsTXT = 16
	dnsSRV = 33
	dnsIN  = 1
	dnsQU  = 0x8000
)

var errDNS = errors.New("dns iletisi bozuk")

// dnsSorusu, tek bir PTR sorusu kurar.
func dnsSorusu(ad string) []byte {
	b := make([]byte, 12, 64)
	binary.BigEndian.PutUint16(b[4:], 1) // QDCOUNT
	for _, p := range strings.Split(strings.TrimSuffix(ad, "."), ".") {
		b = append(b, byte(len(p)))
		b = append(b, p...)
	}
	b = append(b, 0)
	b = binary.BigEndian.AppendUint16(b, dnsPTR)
	b = binary.BigEndian.AppendUint16(b, dnsIN|dnsQU)
	return b
}

type dnsKaydi struct {
	ad    string
	tur   uint16
	ptr   string
	hedef string
	port  int
	txt   []string
	ip    net.IP
}

// dnsAdOku, i konumundaki (sikistirilmis olabilir) adi okur.
func dnsAdOku(m []byte, i int) (string, int, error) {
	var parcalar []string
	son := -1
	for atlama := 0; ; {
		if i >= len(m) {
			return "", 0, errDNS
		}
		n := int(m[i])
		switch {
		case n == 0:
			if son < 0 {
				son = i + 1
			}
			return strings.Join(parcalar, "."), son, nil
		case n&0xc0 == 0xc0:
			if i+1 >= len(m) {
				return "", 0, errDNS
			}
			if son < 0 {
				son = i + 2
			}
			atlama++
			if atlama > 16 {
				return "", 0, errDNS
			}
			i = int(binary.BigEndian.Uint16(m[i:]) & 0x3fff)
		case n&0xc0 != 0:
			return "", 0, errDNS
		default:
			if i+1+n > len(m) || len(parcalar) > 64 {
				return "", 0, errDNS
			}
			parcalar = append(parcalar, string(m[i+1:i+1+n]))
			i += 1 + n
		}
	}
}

// dnsCoz, yanit iletisinin butun kaynak kayitlarini cozer.
func dnsCoz(m []byte) ([]dnsKaydi, error) {
	if len(m) < 12 {
		return nil, errDNS
	}
	qd := int(binary.BigEndian.Uint16(m[4:]))
	toplam := int(binary.BigEndian.Uint16(m[6:])) + int(binary.BigEndian.Uint16(m[8:])) + int(binary.BigEndian.Uint16(m[10:]))
	if toplam > 256 || qd > 16 {
		return nil, errDNS
	}
	i := 12
	for q := 0; q < qd; q++ {
		_, j, err := dnsAdOku(m, i)
		if err != nil || j+4 > len(m) {
			return nil, errDNS
		}
		i = j + 4
	}
	var l []dnsKaydi
	for r := 0; r < toplam; r++ {
		ad, j, err := dnsAdOku(m, i)
		if err != nil || j+10 > len(m) {
			return l, errDNS
		}
		k := dnsKaydi{ad: ad, tur: binary.BigEndian.Uint16(m[j:])}
		n := int(binary.BigEndian.Uint16(m[j+8:]))
		v := j + 10
		if v+n > len(m) {
			return l, errDNS
		}
		veri := m[v : v+n]
		switch k.tur {
		case dnsPTR:
			k.ptr, _, _ = dnsAdOku(m, v)
		case dnsSRV:
			if n >= 7 {
				k.port = int(binary.BigEndian.Uint16(veri[4:]))
				k.hedef, _, _ = dnsAdOku(m, v+6)
			}
		case dnsTXT:
			for p := 0; p < len(veri); {
				uz := int(veri[p])
				if p+1+uz > len(veri) {
					break
				}
				k.txt = append(k.txt, string(veri[p+1:p+1+uz]))
				p += 1 + uz
			}
		case dnsA:
			if n == 4 {
				k.ip = net.IPv4(veri[0], veri[1], veri[2], veri[3]).To4()
			}
		}
		l = append(l, k)
		i = v + n
	}
	return l, nil
}
