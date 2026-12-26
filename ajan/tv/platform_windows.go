//go:build windows

package tv

import (
	"encoding/binary"
	"errors"
	"net"
	"syscall"
	"unsafe"

	"golang.org/x/sys/windows"
)

// cokYayinArayuzu, cok yayinin ajanin o agdaki kartindan cikmasini saglar
// (IP_MULTICAST_IF; hata olursa isletim sisteminin secimi gecer).
func cokYayinArayuzu(c *net.UDPConn, ip net.IP) {
	ham, err := c.SyscallConn()
	if err != nil {
		return
	}
	var a [4]byte
	copy(a[:], ip.To4())
	_ = ham.Control(func(fd uintptr) {
		_ = windows.SetsockoptInet4Addr(windows.Handle(fd), windows.IPPROTO_IP, windows.IP_MULTICAST_IF, a)
	})
}

var (
	iphlpapi        = windows.NewLazySystemDLL("iphlpapi.dll")
	getIpNetTableFn = iphlpapi.NewProc("GetIpNetTable")
)

// arpTablosu, Windows'un IPv4 komsu tablosudur (GetIpNetTable; salt okunur).
// MIB_IPNETROW: dwIndex, dwPhysAddrLen, bPhysAddr[8], dwAddr, dwType (24 bayt).
func arpTablosu() map[string]string {
	m := map[string]string{}
	if getIpNetTableFn.Find() != nil {
		return m
	}
	var boy uint32
	r, _, _ := getIpNetTableFn.Call(0, uintptr(unsafe.Pointer(&boy)), 0)
	if r != uintptr(windows.ERROR_INSUFFICIENT_BUFFER) || boy == 0 || boy > 4<<20 {
		return m
	}
	tampon := make([]byte, boy)
	r, _, _ = getIpNetTableFn.Call(uintptr(unsafe.Pointer(&tampon[0])), uintptr(unsafe.Pointer(&boy)), 0)
	if r != 0 || len(tampon) < 4 {
		return m
	}
	n := binary.LittleEndian.Uint32(tampon)
	for i := uint32(0); i < n; i++ {
		o := 4 + int(i)*24
		if o+24 > len(tampon) {
			break
		}
		uz := binary.LittleEndian.Uint32(tampon[o+4:])
		tur := binary.LittleEndian.Uint32(tampon[o+20:])
		if uz != 6 || tur == 2 { // 2: gecersiz
			continue
		}
		ip := net.IPv4(tampon[o+16], tampon[o+17], tampon[o+18], tampon[o+19])
		m[ip.String()] = net.HardwareAddr(tampon[o+8 : o+14]).String()
	}
	return m
}

// baglantiReddi, TCP baglantisinin karsi uctan reddedildigini (RST: adreste
// bir makine var, port kapali) soyler. Windows'ta connectex WSAECONNREFUSED
// (10061) doner; syscall.ECONNREFUSED Go'nun uydurma degeridir.
func baglantiReddi(err error) bool {
	return errors.Is(err, windows.WSAECONNREFUSED) || errors.Is(err, syscall.ECONNREFUSED)
}
