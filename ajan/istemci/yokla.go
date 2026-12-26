package istemci

import (
	"context"
	"encoding/json"
	"errors"
	"net"
	"strconv"
	"strings"
	"syscall"
	"time"

	"github.com/ubden/maestro/protokol"
)

// yoklaPortlari, port verilmediginde denenen TCP portlaridir.
var yoklaPortlari = []int{80, 443, 22, 445}

const (
	yoklaPortSuresi = 3 * time.Second         // port verildiginde
	yoklaHizliSure  = 2500 * time.Millisecond // port verilmediginde, port basina (Windows reddi ~1-2 sn sonra bildirir)
)

// reddedildiMi, baglantinin karsi uctan "connection refused" ile dondugunu
// soyler; bu, cihazin ayakta oldugunu (ama portun kapali oldugunu) gosterir.
func reddedildiMi(err error) bool {
	if err == nil {
		return false
	}
	if errors.Is(err, syscall.ECONNREFUSED) || platformReddi(err) {
		return true
	}
	return strings.Contains(strings.ToLower(err.Error()), "refused")
}

// yoklaYurut, cihazin ayakta olup olmadigina bakar.
//
// Port verilirse o porta TCP baglantisi denenir; ayakta = baglanti kuruldu.
// Port verilmezse 80/443/22/445 hizlica denenir; herhangi biri baglanir ya da
// "connection refused" donerse cihaz ayakta sayilir. (ICMP/ARP ham soket
// yetkisi istedigi icin kullanilmaz.)
func yoklaYurut(ctx context.Context, arg json.RawMessage, cikti ciktiYaz) (int, string, any) {
	var a protokol.YoklaArg
	if err := argCoz(arg, &a); err != nil || strings.TrimSpace(a.Adres) == "" || a.Port < 0 || a.Port > 65535 {
		cikti(protokol.AkisErr, "yokla görevi: adres verilmedi ya da argüman bozuk\n")
		return -1, protokol.HataGecersizArg, nil
	}
	adres := strings.TrimSpace(a.Adres)
	baslangic := time.Now()

	if a.Port != 0 {
		ayakta, _ := tcpDene(ctx, adres, a.Port, yoklaPortSuresi)
		return 0, "", protokol.YoklaSonuc{Ayakta: ayakta, Ms: time.Since(baslangic).Milliseconds()}
	}

	dctx, iptal := context.WithCancel(ctx)
	defer iptal()
	type yanit struct{ ayakta bool }
	kanal := make(chan yanit, len(yoklaPortlari))
	for _, port := range yoklaPortlari {
		go func(port int) {
			baglandi, reddedildi := tcpDene(dctx, adres, port, yoklaHizliSure)
			kanal <- yanit{baglandi || reddedildi}
		}(port)
	}
	ayakta := false
	for range yoklaPortlari {
		if (<-kanal).ayakta {
			ayakta = true
			break // ilk olumlu yanit yeter
		}
	}
	return 0, "", protokol.YoklaSonuc{Ayakta: ayakta, Ms: time.Since(baslangic).Milliseconds()}
}

// tcpDene, adres:port'a baglanmayi dener.
func tcpDene(ctx context.Context, adres string, port int, sure time.Duration) (baglandi, reddedildi bool) {
	d := net.Dialer{Timeout: sure}
	c, err := d.DialContext(ctx, "tcp", net.JoinHostPort(adres, strconv.Itoa(port)))
	if err == nil {
		c.Close()
		return true, false
	}
	return false, reddedildiMi(err)
}
