package merkez

import (
	"fmt"
	"net"
	"net/http"
	"sort"
	"strings"
	"time"

	"github.com/ubden/maestro/protokol"
)

const (
	varsayilanUyandirBekleme = 90
	enCokUyandirBekleme      = 3600
	uyandirmaYoklamaAraligi  = 500 * time.Millisecond
	uyandirmaBildirimAraligi = 15 * time.Second
)

// cidrDuzle, IPv4 CIDR'i kanonik bicime getirir ("192.168.1.20/24" -> "192.168.1.0/24").
func cidrDuzle(cidr string) (string, *net.IPNet, bool) {
	ip, ag, err := net.ParseCIDR(strings.TrimSpace(cidr))
	if err != nil || ip.To4() == nil {
		return "", nil, false
	}
	ag.IP = ag.IP.To4()
	if len(ag.Mask) == net.IPv6len {
		ag.Mask = ag.Mask[12:]
	}
	return ag.String(), ag, true
}

// yonluYayin, agin yonlu yayin adresidir (192.168.1.0/24 -> 192.168.1.255).
// /31 ve /32'de yayin adresi yoktur; bos doner (ajan butun kartlarindan yayinlar).
func yonluYayin(ag *net.IPNet) string {
	birler, bitler := ag.Mask.Size()
	if bitler != 32 || birler >= 31 {
		return ""
	}
	ip := ag.IP.To4()
	y := make(net.IP, net.IPv4len)
	for i := range y {
		y[i] = ip[i] | ^ag.Mask[i]
	}
	return y.String()
}

// uyandirmaPlani, uyandirmanin nasil yapilacagidir.
type uyandirmaPlani struct {
	uzerinden *AjanKaydi
	cidr      string
	yayin     string
	macler    []string // kablolular once
	kablolu   map[string]bool
}

// planHatasi, uyandirma plani kurulamadiginda kod ve Turkce aciklamadir.
type planHatasi struct {
	kod   string
	ileti string
}

type hedefAgi struct {
	cidr    string
	ag      *net.IPNet
	adlar   []string
	macler  []string
	kablolu bool
}

func kabloluMu(a protokol.AgArayuzu) bool { return a.Kablolu != nil && *a.Kablolu }

// hedefAglari, hedefin kartlarini aga gore gruplar. zorunlu verilmisse yalniz o ag.
func hedefAglari(kartlar []protokol.AgArayuzu, zorunlu string) ([]*hedefAgi, map[string]bool) {
	var gruplar []*hedefAgi
	dizin := map[string]*hedefAgi{}
	kablolu := map[string]bool{}
	for _, k := range kartlar {
		c, ag, ok := cidrDuzle(k.CIDR)
		mac, err := net.ParseMAC(strings.TrimSpace(k.Mac))
		if !ok || err != nil || len(mac) != 6 || (zorunlu != "" && c != zorunlu) {
			continue
		}
		g := dizin[c]
		if g == nil {
			g = &hedefAgi{cidr: c, ag: ag}
			dizin[c] = g
			gruplar = append(gruplar, g)
		}
		m := mac.String()
		if kabloluMu(k) {
			g.kablolu = true
			kablolu[m] = true
		}
		if !icinde(g.macler, m) {
			g.macler = append(g.macler, m)
		}
		if k.Ad != "" && !icinde(g.adlar, k.Ad) {
			g.adlar = append(g.adlar, k.Ad)
		}
	}
	for _, g := range gruplar {
		sort.SliceStable(g.macler, func(i, j int) bool { return kablolu[g.macler[i]] && !kablolu[g.macler[j]] })
	}
	return gruplar, kablolu
}

func icinde(l []string, s string) bool {
	for _, v := range l {
		if v == s {
			return true
		}
	}
	return false
}

// agOzeti, kartlarin aglarini "192.168.1.0/24 (Ethernet, kablolu)" biciminde yazar.
func agOzeti(kartlar []protokol.AgArayuzu) string {
	var parcalar []string
	gorulen := map[string]bool{}
	for _, k := range kartlar {
		c, _, ok := cidrDuzle(k.CIDR)
		if !ok || gorulen[c] {
			continue
		}
		gorulen[c] = true
		ek := k.Ad
		if kabloluMu(k) {
			ek += ", kablolu"
		} else if k.Kablolu != nil {
			ek += ", kablosuz"
		}
		parcalar = append(parcalar, fmt.Sprintf("%s (%s)", c, ek))
	}
	if len(parcalar) == 0 {
		return "bilinen ağ yok"
	}
	return strings.Join(parcalar, ", ")
}

// uyandirmaPlaniKur, hedefin bir agini paylasan cevrimici ajani secer. Sira:
// hedefin kablolu agi once, sonra adayin o agdaki kartinin kablolu olmasi,
// sonra adin alfabetik sirasi. adaylar, hedefin kendisi haric cevrimici
// ajanlardir (--uzerinden verildiyse yalniz o). zorunlu, --ag ile verilen CIDR'dir.
func uyandirmaPlaniKur(hedefAd string, kartlar []protokol.AgArayuzu, adaylar []*AjanKaydi, zorunlu string) (*uyandirmaPlani, *planHatasi) {
	gruplar, kablolu := hedefAglari(kartlar, zorunlu)
	if len(gruplar) == 0 {
		if zorunlu != "" {
			return nil, &planHatasi{protokol.HataOrtakAgYok, fmt.Sprintf("%s için %s ağında bilinen MAC yok (bilinen ağlar: %s)", hedefAd, zorunlu, agOzeti(kartlar))}
		}
		return nil, &planHatasi{protokol.HataOrtakAgYok, fmt.Sprintf("%s hiç IPv4 ağı ve MAC adresi bildirmemiş; uyandırılamaz", hedefAd)}
	}
	secenekler := ortakAgSecenekleri(gruplar, adaylar)
	if len(secenekler) == 0 {
		var ajanlar []string
		for _, a := range adaylar {
			ajanlar = append(ajanlar, fmt.Sprintf("%s: %s", a.Ad, agOzeti(a.Bilgi.Ag)))
		}
		cevrimici := "Çevrimiçi başka ajan yok."
		if len(ajanlar) > 0 {
			sort.Strings(ajanlar)
			cevrimici = "Çevrimiçi ajanlar: " + strings.Join(ajanlar, "; ") + "."
		}
		return nil, &planHatasi{protokol.HataOrtakAgYok, fmt.Sprintf("%s ile aynı ağda çevrimiçi ajan yok. Hedefin ağları: %s. %s", hedefAd, agOzeti(kartlar), cevrimici)}
	}
	s := secenekler[0]
	return &uyandirmaPlani{uzerinden: s.aday, cidr: s.g.cidr, yayin: yonluYayin(s.g.ag), macler: s.g.macler, kablolu: kablolu}, nil
}

// agSecenegi, hedefin bir agini paylasan aday ajandir.
type agSecenegi struct {
	g           *hedefAgi
	aday        *AjanKaydi
	adayKablolu bool
}

// ortakAgSecenekleri, "ayni alt agda cevrimici ajan" kuralidir: hedefin
// aglarindan birini (kanonik CIDR) bildiren adaylari siralar: hedefin
// kablolu agi once, sonra adayin o agdaki kartinin kablolu olmasi, sonra adin
// alfabetik sirasi. Uyandirma (Wake-on-LAN) ve Asama 10 cihaz islemleri
// (televizyon) ayni kurali kullanir.
func ortakAgSecenekleri(gruplar []*hedefAgi, adaylar []*AjanKaydi) []agSecenegi {
	var secenekler []agSecenegi
	for _, g := range gruplar {
		for _, a := range adaylar {
			for _, k := range a.Bilgi.Ag {
				if c, _, ok := cidrDuzle(k.CIDR); ok && c == g.cidr {
					secenekler = append(secenekler, agSecenegi{g, a, kabloluMu(k)})
					break
				}
			}
		}
	}
	sort.SliceStable(secenekler, func(i, j int) bool {
		a, b := secenekler[i], secenekler[j]
		if a.g.kablolu != b.g.kablolu {
			return a.g.kablolu
		}
		if a.adayKablolu != b.adayKablolu {
			return a.adayKablolu
		}
		return AdDuzle(a.aday.Ad) < AdDuzle(b.aday.Ad)
	})
	return secenekler
}

// macSahibi, MAC adresini bildirmis etkin ajani bulur.
func (m *Merkez) macSahibi(mac string) *AjanKaydi {
	tum, _ := m.depo.tumu()
	for _, a := range tum {
		if a.Durum != protokol.DurumEtkin {
			continue
		}
		for _, k := range a.Bilgi.Ag {
			if hw, err := net.ParseMAC(k.Mac); err == nil && hw.String() == mac {
				return a
			}
		}
	}
	return nil
}

// cevrimiciAjanlar, hedef haric cevrimici etkin ajanlardir.
func (m *Merkez) cevrimiciAjanlar(haric string) []*AjanKaydi {
	tum, _ := m.depo.tumu()
	var l []*AjanKaydi
	for _, a := range tum {
		if a.Durum == protokol.DurumEtkin && a.ID != haric && m.baglantiBul(a.ID) != nil {
			l = append(l, a)
		}
	}
	return l
}

// uyandirIsle, POST /yerel/uyandir: hedefin agini paylasan cevrimici ajandan
// Wake-on-LAN yollar ve (istenirse) hedefin cevrimici olmasini bekler.
func (m *Merkez) uyandirIsle(w http.ResponseWriter, r *http.Request) {
	var istek protokol.UyandirIstegi
	if err := govdeOku(w, r, yerelGovdeSiniri, &istek); err != nil || strings.TrimSpace(istek.Hedef) == "" {
		hataYaz(w, http.StatusBadRequest, protokol.HataGecersizIstek)
		return
	}
	bekle := varsayilanUyandirBekleme
	if istek.BekleSn != nil {
		bekle = min(max(*istek.BekleSn, 0), enCokUyandirBekleme)
	}
	zorunlu := ""
	if strings.TrimSpace(istek.Ag) != "" {
		c, _, ok := cidrDuzle(istek.Ag)
		if !ok {
			hataYaz(w, http.StatusBadRequest, protokol.HataGecersizIstek)
			return
		}
		zorunlu = c
	}
	hedef := strings.TrimSpace(istek.Hedef)
	var hedefAjan *AjanKaydi
	var kartlar []protokol.AgArayuzu
	hamMac := ""
	if mac, err := net.ParseMAC(hedef); err == nil && len(mac) == 6 {
		hamMac = mac.String()
		if zorunlu == "" && strings.TrimSpace(istek.Uzerinden) == "" {
			hataYaz(w, http.StatusBadRequest, protokol.HataGecersizIstek)
			return
		}
		hedefAjan = m.macSahibi(hamMac)
		kartlar = []protokol.AgArayuzu{{Ad: hamMac, Mac: hamMac, CIDR: zorunlu}}
	} else {
		a, ch := m.ajanCoz(hedef)
		if ch != nil {
			jsonYaz(w, ch.durum, ch.govde)
			return
		}
		hedefAjan = a
		kartlar = a.Bilgi.Ag
	}
	hedefID, hedefAd := hamMac, hamMac
	if hedefAjan != nil {
		hedefID, hedefAd = hedefAjan.ID, hedefAjan.Ad
	}
	var adaylar []*AjanKaydi
	if u := strings.TrimSpace(istek.Uzerinden); u != "" {
		ua, ch := m.ajanCoz(u)
		if ch != nil {
			jsonYaz(w, ch.durum, ch.govde)
			return
		}
		if hedefAjan != nil && ua.ID == hedefAjan.ID {
			hataYaz(w, http.StatusBadRequest, protokol.HataGecersizIstek)
			return
		}
		if m.baglantiBul(ua.ID) == nil {
			hataYaz(w, http.StatusConflict, protokol.HataCevrimdisi)
			return
		}
		adaylar = []*AjanKaydi{ua}
	} else {
		adaylar = m.cevrimiciAjanlar(hedefID)
	}

	a := akisBaslat(w)
	sonuc := protokol.UyandirSonucu{Hedef: hedefID}
	if hedefAjan != nil {
		sonuc.HedefAd = hedefAjan.Ad
		if m.baglantiBul(hedefAjan.ID) != nil {
			a.bilgi(fmt.Sprintf("%s zaten çevrimiçi; paket gönderilmedi", hedefAjan.Ad))
			sonuc.ZatenCevrimici, sonuc.Uyandi = true, true
			a.bitti(0, "", sonuc)
			return
		}
	}

	var plan *uyandirmaPlani
	if hamMac != "" && zorunlu == "" {
		// Ham MAC ve yalniz --uzerinden: ajanin tek agi varsa onun yayini,
		// yoksa ajan butun kartlarindan yayinlar.
		plan = &uyandirmaPlani{uzerinden: adaylar[0], macler: []string{hamMac}}
		var aglar []string
		for _, k := range adaylar[0].Bilgi.Ag {
			if c, ag, ok := cidrDuzle(k.CIDR); ok && !icinde(aglar, c) {
				aglar = append(aglar, c)
				plan.cidr, plan.yayin = c, yonluYayin(ag)
			}
		}
		if len(aglar) != 1 {
			plan.cidr, plan.yayin = "", ""
		}
	} else {
		var ph *planHatasi
		plan, ph = uyandirmaPlaniKur(hedefAd, kartlar, adaylar, zorunlu)
		if ph != nil {
			a.bilgi(ph.ileti)
			a.bitti(-1, ph.kod, sonuc)
			return
		}
	}
	sonuc.Uzerinden, sonuc.UzerindenAd = plan.uzerinden.ID, plan.uzerinden.Ad
	sonuc.Ag, sonuc.Yayin, sonuc.Macler = plan.cidr, plan.yayin, plan.macler
	var macMetni []string
	for _, mac := range plan.macler {
		if plan.kablolu[mac] {
			macMetni = append(macMetni, mac+" (kablolu)")
		} else {
			macMetni = append(macMetni, mac)
		}
	}
	yayin := plan.yayin
	if yayin == "" {
		yayin = "ajanın bütün kartları"
	}
	agMetni := plan.cidr
	if agMetni == "" {
		agMetni = "ağ belirtilmedi"
	}
	a.bilgi(fmt.Sprintf("Uyandırma: %s → %s üzerinden, ağ %s, yayın %s; MAC: %s", hedefAd, plan.uzerinden.Ad, agMetni, yayin, strings.Join(macMetni, ", ")))
	m.gunluk.Printf("uyandırma: %s, %s üzerinden (%s)", hedefID, plan.uzerinden.ID, agMetni)

	gonderilen := 0
	for _, mac := range plan.macler {
		bt, err := m.gorevYurut(r.Context(), plan.uzerinden, protokol.TurWol, protokol.WolArg{Mac: mac, Yayin: plan.yayin}, 30, a.cikti)
		if err != nil {
			h := gorevHatasi(err)
			a.bitti(-1, h.kod, sonuc)
			return
		}
		if bt.Kod == 0 && bt.Hata == "" {
			gonderilen++
		} else {
			a.bilgi(fmt.Sprintf("%s için paket gönderilemedi (%s)", mac, hataKoduVeya(bt.Hata, "kod "+fmt.Sprint(bt.Kod))))
		}
	}
	if gonderilen == 0 {
		a.bitti(-1, protokol.HataGonderilemedi, sonuc)
		return
	}
	if hedefAjan == nil || bekle == 0 {
		a.bitti(0, "", sonuc)
		return
	}

	sonuc.Beklendi = true
	baslangic := time.Now()
	son := baslangic.Add(time.Duration(bekle) * time.Second)
	sonBildirim := baslangic
	yoklama := time.NewTicker(uyandirmaYoklamaAraligi)
	defer yoklama.Stop()
	for {
		if m.baglantiBul(hedefAjan.ID) != nil {
			sonuc.Uyandi = true
			sonuc.SureSn = int(time.Since(baslangic).Seconds())
			a.bilgi(fmt.Sprintf("%s çevrimiçi oldu (%d sn)", hedefAjan.Ad, sonuc.SureSn))
			a.bitti(0, "", sonuc)
			return
		}
		if !time.Now().Before(son) {
			break
		}
		if time.Since(sonBildirim) >= uyandirmaBildirimAraligi {
			sonBildirim = time.Now()
			a.bilgi(fmt.Sprintf("[bekleme] %s henüz çevrimiçi değil (%d/%d sn)", hedefAjan.Ad, int(time.Since(baslangic).Seconds()), bekle))
		}
		select {
		case <-r.Context().Done():
			return
		case <-m.kapandi:
			return
		case <-yoklama.C:
		}
	}
	ileti := fmt.Sprintf("%s %d sn içinde çevrimiçi olmadı", hedefAjan.Ad, bekle)
	if u := hedefAjan.Bilgi.Uyanma; u != nil && u.HizliBaslatma != nil && *u.HizliBaslatma {
		ileti += "; Hızlı Başlatma açık: kapatılmış PC uzaktan uyandırılamaz"
	}
	a.bilgi(ileti)
	a.bitti(-1, protokol.HataUyanmadi, sonuc)
}
