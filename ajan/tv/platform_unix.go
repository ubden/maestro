//go:build !windows

package tv

import (
	"errors"
	"net"
	"os"
	"strings"
	"syscall"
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
		_ = syscall.SetsockoptInet4Addr(int(fd), syscall.IPPROTO_IP, syscall.IP_MULTICAST_IF, a)
	})
}

// arpTablosu, Linux'un IPv4 komsu tablosudur (/proc/net/arp; salt okunur).
func arpTablosu() map[string]string {
	m := map[string]string{}
	ham, err := os.ReadFile("/proc/net/arp")
	if err != nil {
		return m
	}
	for i, s := range strings.Split(string(ham), "\n") {
		f := strings.Fields(s)
		if i == 0 || len(f) < 4 || f[2] == "0x0" {
			continue
		}
		if ip := net.ParseIP(f[0]).To4(); ip != nil {
			m[ip.String()] = f[3]
		}
	}
	return m
}

// baglantiReddi, TCP baglantisinin karsi uctan reddedildigini (RST: adreste
// bir makine var, port kapali) soyler.
func baglantiReddi(err error) bool { return errors.Is(err, syscall.ECONNREFUSED) }
