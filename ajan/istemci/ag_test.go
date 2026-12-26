package istemci

import (
	"net"
	"strings"
	"testing"
)

func ipnet(t *testing.T, cidr string) *net.IPNet {
	t.Helper()
	ip, ag, err := net.ParseCIDR(cidr)
	if err != nil {
		t.Fatal(err)
	}
	ag.IP = ip
	return ag
}

func TestArayuzSuzgeci(t *testing.T) {
	ham := []hamArayuz{
		{Ad: "Wi-Fi", Aciklama: "Intel(R) Wi-Fi 6 AX201 160MHz", Mac: "aa:aa:aa:aa:aa:01", Acik: true, Kablolu: hayir(), Adresler: []*net.IPNet{ipnet(t, "192.168.1.20/24"), ipnet(t, "fe80::1/64")}},
		{Ad: "Ethernet", Aciklama: "Realtek PCIe GbE Family Controller", Mac: "aa:aa:aa:aa:aa:02", Acik: true, Kablolu: evet(), Adresler: []*net.IPNet{ipnet(t, "10.0.0.5/16")}},
		{Ad: "Ethernet 3", Aciklama: "Fortinet Virtual Ethernet Adapter (NDIS 6.30)", Mac: "aa:aa:aa:aa:aa:03", Acik: true, Kablolu: evet(), Adresler: []*net.IPNet{ipnet(t, "10.212.134.200/24")}},
		{Ad: "vEthernet (Default Switch)", Aciklama: "Hyper-V Virtual Ethernet Adapter", Mac: "aa:aa:aa:aa:aa:04", Acik: true, Adresler: []*net.IPNet{ipnet(t, "172.20.0.1/20")}},
		{Ad: "vEthernet (WSL (Hyper-V firewall))", Mac: "aa:aa:aa:aa:aa:05", Acik: true, Adresler: []*net.IPNet{ipnet(t, "172.30.0.1/20")}},
		{Ad: "Tailscale", Aciklama: "Tailscale Tunnel", Mac: "aa:aa:aa:aa:aa:06", Acik: true, Sanal: true, Adresler: []*net.IPNet{ipnet(t, "100.64.0.3/32")}},
		{Ad: "Yerel Ağ Bağlantısı", Aciklama: "TAP-Windows Adapter V9 for OpenVPN Connect", Mac: "aa:aa:aa:aa:aa:07", Acik: true, Adresler: []*net.IPNet{ipnet(t, "10.8.0.2/24")}},
		{Ad: "docker0", Mac: "aa:aa:aa:aa:aa:08", Acik: true, Adresler: []*net.IPNet{ipnet(t, "172.17.0.1/16")}},
		{Ad: "br-1a2b", Mac: "aa:aa:aa:aa:aa:09", Acik: true, Adresler: []*net.IPNet{ipnet(t, "172.18.0.1/16")}},
		{Ad: "veth12", Mac: "aa:aa:aa:aa:aa:0a", Acik: true, Adresler: []*net.IPNet{ipnet(t, "169.254.3.3/16")}},
		{Ad: "wg0", Mac: "aa:aa:aa:aa:aa:0b", Acik: true, Adresler: []*net.IPNet{ipnet(t, "10.66.0.2/24")}},
		{Ad: "Bluetooth Ağ Bağlantısı", Aciklama: "Bluetooth Device (Personal Area Network)", Mac: "aa:aa:aa:aa:aa:0c", Acik: true, Adresler: []*net.IPNet{ipnet(t, "192.168.44.2/24")}},
		{Ad: "Local Area Connection", Aciklama: "Intel(R) Ethernet Connection I219-V", Mac: "aa:aa:aa:aa:aa:0d", Acik: true, Kablolu: evet(), Adresler: []*net.IPNet{ipnet(t, "192.168.7.9/24")}},
		{Ad: "Kapali", Mac: "aa:aa:aa:aa:aa:0e", Acik: false, Adresler: []*net.IPNet{ipnet(t, "192.168.9.9/24")}},
		{Ad: "lo", Mac: "", Acik: true, Donus: true, Adresler: []*net.IPNet{ipnet(t, "127.0.0.1/8")}},
		{Ad: "MACsiz", Acik: true, Adresler: []*net.IPNet{ipnet(t, "192.168.8.8/24")}},
	}
	sonuc := arayuzleriSuz(ham)
	var gorulen []string
	for _, a := range sonuc {
		gorulen = append(gorulen, a.Ad+"="+a.CIDR)
	}
	if strings.Join(gorulen, ",") != "Wi-Fi=192.168.1.0/24,Ethernet=10.0.0.0/16,Local Area Connection=192.168.7.0/24" {
		t.Fatalf("suzgec yanlis: %v", gorulen)
	}
	if sonuc[0].Kablolu == nil || *sonuc[0].Kablolu || sonuc[1].Kablolu == nil || !*sonuc[1].Kablolu {
		t.Fatalf("kablolu bilgisi tasinmali: %#v %#v", sonuc[0], sonuc[1])
	}
	if sonuc[0].IP != "192.168.1.20" || sonuc[0].Mac != "aa:aa:aa:aa:aa:01" {
		t.Fatalf("ip/mac yanlis: %#v", sonuc[0])
	}

	// Yalniz sanal kart varsa onlar bildirilir.
	yalnizSanal := []hamArayuz{
		{Ad: "vEthernet (External)", Aciklama: "Hyper-V Virtual Ethernet Adapter", Mac: "aa:aa:aa:aa:aa:10", Acik: true, Adresler: []*net.IPNet{ipnet(t, "192.168.1.30/24")}},
		{Ad: "lo", Acik: true, Donus: true, Adresler: []*net.IPNet{ipnet(t, "127.0.0.1/8")}},
	}
	if s := arayuzleriSuz(yalnizSanal); len(s) != 1 || s[0].CIDR != "192.168.1.0/24" {
		t.Fatalf("yalniz sanal kart varken o bildirilmeli: %#v", s)
	}
	if s := arayuzleriSuz(nil); s == nil || len(s) != 0 {
		t.Fatalf("bos girdi bos (nil olmayan) liste vermeli: %#v", s)
	}
}

func TestSanalGorunuyor(t *testing.T) {
	sanal := [][2]string{{"vEthernet (WSL)", ""}, {"VirtualBox Host-Only Network", ""}, {"VMware Network Adapter VMnet8", ""}, {"docker0", ""}, {"br-abc", ""}, {"veth0", ""}, {"tailscale0", ""}, {"wg0", ""}, {"tun0", ""}, {"tap0", ""}, {"Ethernet 5", "Fortinet SSL VPN Virtual Ethernet Adapter"}, {"CatoNetworks", "Cato Networks Tunnel"}}
	gercek := [][2]string{{"Ethernet", "Realtek PCIe GbE Family Controller"}, {"Wi-Fi", "Intel(R) Wi-Fi 6 AX201"}, {"eth0", ""}, {"wlan0", ""}, {"enp3s0", ""}, {"Local Area Connection", "Intel(R) Ethernet Connection I219-V"}}
	for _, s := range sanal {
		if !sanalGorunuyor(s[0], s[1]) {
			t.Errorf("%q sanal sayilmali", s)
		}
	}
	for _, g := range gercek {
		if sanalGorunuyor(g[0], g[1]) {
			t.Errorf("%q gercek sayilmali", g)
		}
	}
}

func TestPowercfgSatirlari(t *testing.T) {
	if l := powercfgSatirlari("Intel(R) Wi-Fi 6 AX201 160MHz\r\nRealtek PCIe GbE Family Controller\r\nHID Klavye Aygıtı\r\n\r\n"); len(l) != 3 || l[2] != "HID Klavye Aygıtı" {
		t.Fatalf("aygitlar: %q", l)
	}
	for _, yok := range []string{"NONE\r\n", "\r\n", "YOK"} {
		if l := powercfgSatirlari(yok); l == nil || len(l) != 0 {
			t.Fatalf("%q bos liste vermeli: %q", yok, l)
		}
	}
}
