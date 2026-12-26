package komut

import (
	"context"
	"encoding/json"
	"fmt"
	"io"
	"net"
	"net/http"
	"net/url"
	"strings"
	"text/tabwriter"

	"github.com/ubden/maestro/protokol"
)

// HizliBaslatmaUyarisi, Hizli Baslatma acikken gosterilen uyaridir.
const HizliBaslatmaUyarisi = "Hızlı Başlatma açık: kapatılmış PC uzaktan uyandırılamaz"

func durumMetni(a protokol.AjanOzeti) string {
	switch {
	case a.Durum == protokol.DurumIptal:
		return "iptal"
	case a.Cevrimici:
		return "çevrimiçi"
	}
	return "çevrimdışı"
}

// ayrintiYaz, ajanin ayrintili Turkce dokumunu yazar: durum, yetenekler,
// aglar ve uyanma tanilamasi.
func ayrintiYaz(w io.Writer, a protokol.AjanOzeti) {
	fmt.Fprintf(w, "%s (%s)\n", a.Ad, a.ID)
	durum := durumMetni(a)
	if a.Varsayilan {
		durum += ", varsayılan"
	}
	parcalar := []string{durum}
	if a.Surum != "" {
		parcalar = append(parcalar, "sürüm "+a.Surum)
	}
	if a.Bilgi.OS != "" {
		parcalar = append(parcalar, a.Bilgi.OS+"/"+a.Bilgi.Arch)
	}
	if a.Bilgi.Host != "" {
		parcalar = append(parcalar, a.Bilgi.Host)
	}
	if a.Bilgi.Kullanici != "" {
		parcalar = append(parcalar, "kullanıcı "+a.Bilgi.Kullanici)
	}
	fmt.Fprintf(w, "  Durum: %s\n", strings.Join(parcalar, " · "))
	if !a.SonGorulme.IsZero() {
		fmt.Fprintf(w, "  Son görülme: %s\n", a.SonGorulme.Local().Format("2006-01-02 15:04:05"))
	}
	if len(a.Bilgi.Yetenekler) > 0 {
		fmt.Fprintf(w, "  Yetenekler: %s\n", strings.Join(a.Bilgi.Yetenekler, ", "))
	}
	if a.Bilgi.Kilitli != nil {
		kilit := "açık"
		if *a.Bilgi.Kilitli {
			kilit = "kilitli"
		}
		fmt.Fprintf(w, "  Oturum: %s\n", kilit)
	}
	if s := izinSatiri(a); s != "" {
		fmt.Fprintf(w, "  İzinler: %s\n", s)
	}
	for _, o := range a.Bilgi.Oturumlar {
		tepsi := "tepsi yok"
		if o.Yardimci {
			tepsi = "tepsi bağlı"
		}
		kilit := "açık"
		if o.Kilitli {
			kilit = "kilitli"
		}
		fmt.Fprintf(w, "  Windows oturumu %d: %s, %s, %s\n", o.Kimlik, o.Kullanici, kilit, tepsi)
	}
	korumaYaz(w, a.Bilgi)
	androidYaz(w, a)
	if len(a.Bilgi.Ag) == 0 {
		fmt.Fprintln(w, "  Ağlar: bildirilmedi")
	} else {
		fmt.Fprintln(w, "  Ağlar:")
		tw := tabwriter.NewWriter(w, 0, 4, 2, ' ', 0)
		for _, k := range a.Bilgi.Ag {
			tur := "türü bilinmiyor"
			if k.Kablolu != nil {
				tur = "kablosuz"
				if *k.Kablolu {
					tur = "kablolu"
				}
			}
			fmt.Fprintf(tw, "    %s\t%s\t%s\t%s\t%s\n", k.Ad, k.Mac, k.IP, k.CIDR, tur)
		}
		tw.Flush()
	}
	u := a.Bilgi.Uyanma
	if u == nil && a.Bilgi.OS == protokol.OSAndroid {
		fmt.Fprintln(w, "  Uyanma: televizyon ADB yoluyla uyandırılır (maestro-ajan tv uyandir; Android MAC bildirmez)")
		return
	}
	if u == nil {
		fmt.Fprintln(w, "  Uyanma: tanılama yok (eski ajan sürümü ya da desteklenmeyen sistem)")
		return
	}
	fmt.Fprintln(w, "  Uyanma:")
	if u.HizliBaslatma != nil {
		if *u.HizliBaslatma {
			fmt.Fprintln(w, "    Hızlı Başlatma: açık")
			fmt.Fprintf(w, "    UYARI: %s\n", HizliBaslatmaUyarisi)
		} else {
			fmt.Fprintln(w, "    Hızlı Başlatma: kapalı")
		}
	}
	if u.Uyandiranlar != nil {
		if len(u.Uyandiranlar) == 0 {
			fmt.Fprintln(w, "    Uyandırabilen aygıt: yok (ağ kartı uyandırmaya yetkili değil)")
		} else {
			fmt.Fprintf(w, "    Uyandırabilen aygıtlar: %s\n", strings.Join(u.Uyandiranlar, ", "))
		}
	}
	for _, k := range u.Arayuzler {
		durum := k.Durum
		switch k.Durum {
		case "enabled":
			durum = "açık (enabled)"
		case "disabled":
			durum = "kapalı (disabled)"
		}
		fmt.Fprintf(w, "    %s uyandırma: %s\n", k.Ad, durum)
	}
	if u.Hata != "" {
		fmt.Fprintf(w, "    Not: %s\n", u.Hata)
	}
}

// korumaMetni, bilgi.koruma durumlarinin Turkce karsiligidir.
var korumaMetni = map[string]string{
	protokol.KorumaVar:         "var",
	protokol.KorumaEklendi:     "eklendi",
	protokol.KorumaDuzeltildi:  "düzeltildi",
	protokol.KorumaYok:         "yok (hizmet ya da ürün bu cihazda çalışmıyor)",
	protokol.KorumaHata:        "HATA",
	protokol.KorumaKapali:      "kapalı (sahibi kapattı)",
	protokol.KorumaYonetiliyor: "ilkeyle yönetiliyor (dışlama yok sayılmalı)",
	protokol.KorumaMerkezi:     "Defender for Endpoint bağlı; dışlama merkezi (Intune) olarak eklenmeli, ajan eklemedi",
	protokol.KorumaBaskaAV:     "başka virüsten koruma etkin; eklenmedi",
	protokol.KorumaBilinmiyor:  "bilinmiyor (liste okunamıyor)",
}

func korumaDurumu(d string) string {
	if m, var_ := korumaMetni[d]; var_ {
		return m
	}
	if d == "" {
		return "-"
	}
	return d
}

// korumaYaz, gorev 3.6 koruma durumunu (guvenlik duvari kurali, Defender
// dislamasi) yazar; yalniz Windows ajanlari icin.
func korumaYaz(w io.Writer, b protokol.Bilgi) {
	k := b.Koruma
	if k == nil {
		if b.OS == "windows" {
			fmt.Fprintln(w, "  Koruma: bildirilmedi (eski ajan, konsol kipi ya da denetim sürüyor)")
		}
		return
	}
	zaman := ""
	if !k.Zaman.IsZero() {
		zaman = " (" + k.Zaman.Local().Format("2006-01-02 15:04:05") + ")"
	}
	fmt.Fprintf(w, "  Koruma%s:\n", zaman)
	fmt.Fprintf(w, "    Güvenlik duvarı kuralı: %s\n", korumaDurumu(k.GuvenlikDuvari))
	fmt.Fprintf(w, "    Defender dışlaması: %s\n", korumaDurumu(k.Defender))
	if k.Ayrinti != "" {
		fmt.Fprintf(w, "    Ayrıntı: %s\n", k.Ayrinti)
	}
	if k.GuvenlikDuvari == protokol.KorumaHata {
		fmt.Fprintln(w, "    UYARI: güvenlik duvarı kuralı denetlenemedi ya da eklenemedi")
	}
	if k.Defender == protokol.KorumaHata || k.Defender == protokol.KorumaYonetiliyor {
		fmt.Fprintln(w, "    UYARI: kurulum klasörünün Defender dışlaması eklenemedi ya da doğrulanamadı; güncellenen ikili karantinaya alınabilir")
	}
}

// bilgi, tek ajanin ayrintisini gosterir.
func bilgi(arg []string, cikis, hataCikis io.Writer) error {
	fs := bayrakKumesi("bilgi", hataCikis)
	o := ortakBayraklar(fs)
	hamJSON := fs.Bool("json", false, "çıktıyı JSON olarak ver")
	if err := ayristir(fs, bayraklariOneAl(fs, arg)); err != nil {
		return err
	}
	if fs.NArg() > 1 {
		return hataYap(CikisKullanim, "kullanım: bilgi <ajan>")
	}
	ist, err := o.istemci()
	if err != nil {
		return err
	}
	ad := fs.Arg(0)
	if ad == "" {
		ad = " " // bos ifade varsayilan ajani verir; yol bos kalmasin
	}
	yanit, err := ist.istek(context.Background(), http.MethodGet, "/yerel/ajan/"+url.PathEscape(ad), nil)
	if err != nil {
		return err
	}
	var a protokol.AjanOzeti
	if err := jsonOku(yanit, &a); err != nil {
		return err
	}
	if *hamJSON {
		k := json.NewEncoder(cikis)
		k.SetIndent("", "  ")
		return k.Encode(a)
	}
	ayrintiYaz(cikis, a)
	return nil
}

// uyandir, hedefi ayni agdaki acik bir ajandan Wake-on-LAN ile uyandirir.
func uyandir(arg []string, cikis, hataCikis io.Writer) (int, error) {
	fs := bayrakKumesi("uyandir", hataCikis)
	o := ortakBayraklar(fs)
	ag := fs.String("ag", "", "ham MAC için hedefin ağı (CIDR, örnek 192.168.1.0/24)")
	uzerinden := fs.String("uzerinden", "", "paketi gönderecek ajan")
	bekle := fs.Int("bekle", 90, "hedefin çevrimiçi olması için en çok bekleme (sn; 0 beklemez)")
	fs.IntVar(bekle, "bekleme", 90, "--bekle ile aynı")
	hamJSON := fs.Bool("json", false, "sonucu JSON olarak ver")
	if err := ayristir(fs, bayraklariOneAl(fs, arg)); err != nil {
		return 0, err
	}
	if fs.NArg() != 1 {
		return 0, hataYap(CikisKullanim, "kullanım: uyandir <ajan | MAC> [--ag CIDR] [--uzerinden AJAN] [--bekle SN]")
	}
	hedef := fs.Arg(0)
	if mac, err := net.ParseMAC(hedef); err == nil && len(mac) == 6 && *ag == "" && *uzerinden == "" {
		return 0, hataYap(CikisKullanim, "ham MAC için --ag <cidr> ya da --uzerinden <ajan> gerekir (ya da ajan adını verin)")
	}
	if *ag != "" {
		if _, _, err := net.ParseCIDR(*ag); err != nil {
			return 0, hataYap(CikisKullanim, "ağ CIDR biçiminde olmalı (örnek 192.168.1.0/24): %s", *ag)
		}
	}
	if *bekle < 0 {
		return 0, hataYap(CikisKullanim, "bekleme eksi olamaz")
	}
	ist, err := o.istemci()
	if err != nil {
		return 0, err
	}
	b, err := ist.akisliIslem("/yerel/uyandir", protokol.UyandirIstegi{Hedef: hedef, Ag: *ag, Uzerinden: *uzerinden, BekleSn: bekle}, ciktiYazici(cikis, hataCikis))
	if err != nil {
		return 0, err
	}
	var s protokol.UyandirSonucu
	_ = json.Unmarshal(b.Sonuc, &s)
	if *hamJSON && b.Sonuc != nil {
		k := json.NewEncoder(cikis)
		k.SetIndent("", "  ")
		_ = k.Encode(s)
	}
	if b.Hata != "" || b.Kod != 0 {
		return bittiKodu(b)
	}
	if *hamJSON {
		return 0, nil
	}
	ad := s.HedefAd
	if ad == "" {
		ad = s.Hedef
	}
	switch {
	case s.ZatenCevrimici:
		fmt.Fprintf(cikis, "%s zaten çevrimiçi.\n", ad)
	case s.Uyandi:
		fmt.Fprintf(cikis, "Uyandı: %s çevrimiçi (%d sn).\n", ad, s.SureSn)
	default:
		fmt.Fprintf(cikis, "Sihirli paket gönderildi: %s (%s üzerinden); bekleme yapılmadı.\n", ad, s.UzerindenAd)
	}
	return 0, nil
}

// yokla, ajanin bulundugu agdaki bir adresi yoklar.
func yokla(arg []string, cikis, hataCikis io.Writer) (int, error) {
	fs := bayrakKumesi("yokla", hataCikis)
	o := ortakBayraklar(fs)
	uzerinden := fs.String("uzerinden", "", "yoklamayı yapacak ajan (boşsa varsayılan)")
	port := fs.Int("port", 0, "TCP portu (boşsa 80/443/22/445 denenir)")
	hamJSON := fs.Bool("json", false, "sonucu JSON olarak ver")
	if err := ayristir(fs, bayraklariOneAl(fs, arg)); err != nil {
		return 0, err
	}
	if fs.NArg() != 1 || *port < 0 || *port > 65535 {
		return 0, hataYap(CikisKullanim, "kullanım: yokla [--uzerinden AJAN] <adres> [--port N]")
	}
	ist, err := o.istemci()
	if err != nil {
		return 0, err
	}
	ham, _ := json.Marshal(protokol.YoklaArg{Adres: fs.Arg(0), Port: *port})
	b, err := ist.akisliGorev(protokol.GorevIstegi{Ajan: *uzerinden, Tur: protokol.TurYokla, Arg: ham}, ciktiYazici(cikis, hataCikis))
	if err != nil {
		return 0, err
	}
	if b.Hata != "" || b.Kod != 0 {
		return bittiKodu(b)
	}
	var s protokol.YoklaSonuc
	if err := json.Unmarshal(b.Sonuc, &s); err != nil {
		return 0, hataYap(CikisGenel, "yokla sonucu okunamadı")
	}
	if *hamJSON {
		k := json.NewEncoder(cikis)
		k.SetIndent("", "  ")
		_ = k.Encode(s)
	} else if s.Ayakta {
		fmt.Fprintf(cikis, "%s ayakta (%d ms)\n", fs.Arg(0), s.Ms)
	} else {
		fmt.Fprintf(cikis, "%s yanıt vermedi (%d ms)\n", fs.Arg(0), s.Ms)
	}
	if !s.Ayakta {
		return CikisAyaktaDegil, nil
	}
	return 0, nil
}
