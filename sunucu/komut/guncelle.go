package komut

import (
	"context"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"os"
	"os/signal"
	"strings"
	"time"

	"github.com/ubden/maestro/protokol"
)

// guncelleGorevSuresi, --simdi ile gonderilen guncelle gorevinin en uzun
// suresidir: ajan indirir, dogrular ve gorevlerin bitmesini bekler.
const guncelleGorevSuresi = 15 * time.Minute

// guncelle, ajan(lar)a guncelleme denetimi yaptirir: varsayilan olarak
// ipucu (ajan 0-60 sn icinde kendisi denetler), --simdi ile guncelle gorevi
// (hemen; cikti gelir).
func guncelle(arg []string, cikis, hataCikis io.Writer) (int, error) {
	fs := bayrakKumesi("guncelle", hataCikis)
	o := ortakBayraklar(fs)
	hepsi := fs.Bool("hepsi", false, "bütün çevrimiçi ajanlar")
	simdi := fs.Bool("simdi", false, "ipucu yerine hemen denetlet (guncelle görevi; ajanın çıktısı yazılır)")
	hamJSON := fs.Bool("json", false, "sonucu JSON olarak ver")
	if err := ayristir(fs, bayraklariOneAl(fs, arg)); err != nil {
		return 0, err
	}
	if fs.NArg() > 1 || (*hepsi && fs.NArg() == 1) {
		return 0, hataYap(CikisKullanim, "kullanım: guncelle [<ajan> | --hepsi] [--simdi]")
	}
	ist, err := o.istemci()
	if err != nil {
		return 0, err
	}
	ctx, iptal := signal.NotifyContext(context.Background(), os.Interrupt)
	defer iptal()
	yanit, err := ist.istek(ctx, http.MethodPost, "/yerel/guncelle", protokol.GuncelleIstegi{Ajan: fs.Arg(0), Hepsi: *hepsi, Simdi: *simdi})
	if err != nil {
		return 0, err
	}
	var y protokol.GuncelleYaniti
	if err := jsonOku(yanit, &y); err != nil {
		return 0, err
	}
	if !*hamJSON {
		bildirimYaz(cikis, y.Bildirim)
	}
	if !*simdi {
		if *hamJSON {
			return 0, jsonVer(cikis, y)
		}
		for _, s := range y.Ajanlar {
			fmt.Fprintf(cikis, "  %s (%s, sürüm %s): %s\n", s.Ad, s.ID, surumMetni(s.Surum), satirDurumu(s.Durum))
		}
		return 0, nil
	}
	// Simdi: her gorevin bitmesini izle.
	kod := CikisTamam
	tek := len(y.Ajanlar) == 1
	type sonuc struct {
		satir protokol.GuncelleSatiri
		bitti protokol.GorevDurumu
	}
	var sonuclar []sonuc
	for _, s := range y.Ajanlar {
		if s.Gorev == "" {
			if !*hamJSON {
				fmt.Fprintf(cikis, "  %s (%s): %s\n", s.Ad, s.ID, satirDurumu(s.Durum))
			}
			if tek {
				kod = CikisCevrimdisi
				if s.Durum == protokol.GuncelleAyri {
					kod = CikisDesteklenmiyor
				}
			}
			continue
		}
		var yaz func(akis, veri string)
		if tek && !*hamJSON {
			yaz = func(akis, veri string) {
				if akis == protokol.AkisErr {
					io.WriteString(hataCikis, veri)
				} else {
					io.WriteString(cikis, veri)
				}
			}
		}
		d, err := ist.gorevIzle(ctx, s.Gorev, guncelleGorevSuresi+time.Minute, yaz)
		if err != nil {
			return 0, err
		}
		sonuclar = append(sonuclar, sonuc{s, d})
		var gs protokol.GuncelleSonuc
		_ = json.Unmarshal(d.Sonuc, &gs)
		if !*hamJSON {
			fmt.Fprintf(cikis, "  %s (%s): %s\n", s.Ad, s.ID, guncelleSonucMetni(d, gs))
		}
		if k := guncelleCikisKodu(d, gs); k != CikisTamam && (tek || kod == CikisTamam) {
			kod = k
		}
	}
	if *hamJSON {
		var l []map[string]any
		for _, s := range sonuclar {
			l = append(l, map[string]any{"ajan": s.satir, "gorev": s.bitti})
		}
		return kod, jsonVer(cikis, map[string]any{"bildirim": y.Bildirim, "sonuclar": l})
	}
	return kod, nil
}

func jsonVer(w io.Writer, v any) error {
	k := json.NewEncoder(w)
	k.SetIndent("", "  ")
	return k.Encode(v)
}

func surumMetni(s string) string {
	if s == "" {
		return "?"
	}
	return s
}

func bildirimYaz(cikis io.Writer, b protokol.SurumOzeti) {
	switch {
	case b.Var && b.SuresiDoldu:
		fmt.Fprintf(cikis, "Güncel bildirim: %s (sıra %d) — SÜRESİ DOLMUŞ (%s); ajanlar reddeder, yeni sürüm yayımlayın\n", b.Surum, b.Sira, b.Gecerlilik.Local().Format("2006-01-02"))
	case b.Var:
		fmt.Fprintf(cikis, "Güncel bildirim: %s (sıra %d, anahtar %s, geçerlilik %s)\n", b.Surum, b.Sira, b.Anahtar, b.Gecerlilik.Local().Format("2006-01-02"))
	default:
		fmt.Fprintf(cikis, "Merkezde geçerli bildirim yok")
		if b.Hata != "" {
			fmt.Fprintf(cikis, " (%s)", b.Hata)
		}
		fmt.Fprintln(cikis)
	}
}

func satirDurumu(d string) string {
	switch d {
	case protokol.GuncelleIpucuGonderildi:
		return "ipucu gönderildi (ajan bir dakika içinde denetler)"
	case protokol.GuncelleGorevGonderildi:
		return "denetim görevi gönderildi"
	case protokol.GuncelleZatenGuncel:
		return "zaten güncel"
	case protokol.GuncelleCevrimdisi:
		return "çevrimdışı"
	case protokol.GuncelleGonderilemedi:
		return "gönderilemedi (bağlantı koptu)"
	case protokol.GuncelleAyri:
		return "ayrı sürüm (televizyon uygulaması; güncelleme: maestro-ajan tv kur)"
	}
	return d
}

// guncelleSonucMetni, bitmis guncelle gorevini tek satirla anlatir.
func guncelleSonucMetni(d protokol.GorevDurumu, gs protokol.GuncelleSonuc) string {
	if d.Hata == protokol.HataDesteklenmiyor {
		return "ajan kendini güncellemeyi desteklemiyor (Aşama 3 ya da öncesi): bir kez elle kurun (kur / servis-kur)"
	}
	if d.Hata != "" && gs.Durum == "" {
		return "görev hatayla bitti: " + d.Hata
	}
	metin := map[string]string{
		protokol.GuncellemeGuncel:       "güncel",
		protokol.GuncellemeUygulaniyor:  "güncelleniyor",
		protokol.GuncellemeErtelendi:    "ertelendi (görevler sürüyor)",
		protokol.GuncellemeMevcut:       "yeni sürüm var, kurulmadı",
		protokol.GuncellemeKapali:       "güncelleme kapalı",
		protokol.GuncellemeReddedildi:   "REDDEDİLDİ",
		protokol.GuncellemeHata:         "hata",
		protokol.GuncellemeOnayBekliyor: "yeni sürüm sağlık onayı bekliyor",
		protokol.GuncellemeGeriAlindi:   "geri alındı",
	}[gs.Durum]
	if metin == "" {
		metin = gs.Durum
	}
	s := metin + " (çalışan " + surumMetni(gs.Surum)
	if gs.HedefSurum != "" && gs.HedefSurum != gs.Surum {
		s += ", bildirim " + gs.HedefSurum
	}
	s += ")"
	if gs.Ileti != "" {
		s += ": " + gs.Ileti
	}
	return s
}

func guncelleCikisKodu(d protokol.GorevDurumu, gs protokol.GuncelleSonuc) int {
	switch {
	case d.Hata == protokol.HataDesteklenmiyor:
		return CikisDesteklenmiyor
	case d.Hata == protokol.HataBaglantiKoptu && gs.Durum == "":
		return CikisCevrimdisi
	}
	switch gs.Durum {
	case protokol.GuncellemeGuncel, protokol.GuncellemeUygulaniyor, protokol.GuncellemeMevcut, protokol.GuncellemeKapali, protokol.GuncellemeOnayBekliyor:
		return CikisTamam
	case protokol.GuncellemeErtelendi:
		return CikisMesgul
	}
	return CikisGorevHatasi
}

// gorevIzle, gorevi bitene dek GET /yerel/gorev/{id} ile izler; yaz verilmisse
// yeni ciktiyi geldikce verir.
func (i *istemci) gorevIzle(ctx context.Context, id string, sure time.Duration, yaz func(akis, veri string)) (protokol.GorevDurumu, error) {
	son := time.Now().Add(sure)
	yazilan := map[string]int{}
	for {
		yanit, err := i.istek(ctx, http.MethodGet, "/yerel/gorev/"+url.PathEscape(id), nil)
		if err != nil {
			return protokol.GorevDurumu{}, err
		}
		var d protokol.GorevDurumu
		if err := jsonOku(yanit, &d); err != nil {
			return d, err
		}
		if yaz != nil {
			metin := map[string]string{}
			for _, p := range d.Cikti {
				metin[p.Akis] += p.Veri
			}
			for _, akis := range []string{protokol.AkisOut, protokol.AkisErr} {
				if m := metin[akis]; len(m) > yazilan[akis] {
					yaz(akis, m[yazilan[akis]:])
					yazilan[akis] = len(m)
				}
			}
		}
		if d.Durum == protokol.GorevBitti {
			return d, nil
		}
		if time.Now().After(son) {
			return d, hataYap(CikisZamanAsimi, "görev %s süre içinde bitmedi", id)
		}
		select {
		case <-ctx.Done():
			return d, hataYap(CikisIptal, "izleme durduruldu (görev ajanda sürüyor: %s)", id)
		case <-time.After(400 * time.Millisecond):
		}
	}
}

// surumBilgi, merkezin guncel bildiriminin ozetini yazar.
func surumBilgi(arg []string, cikis, hataCikis io.Writer) error {
	fs := bayrakKumesi("surum-bilgi", hataCikis)
	o := ortakBayraklar(fs)
	hamJSON := fs.Bool("json", false, "sonucu JSON olarak ver")
	if err := ayristir(fs, arg); err != nil {
		return err
	}
	ist, err := o.istemci()
	if err != nil {
		return err
	}
	yanit, err := ist.istek(context.Background(), http.MethodGet, "/yerel/surum?yenile=1", nil)
	if err != nil {
		return err
	}
	var b protokol.SurumOzeti
	if err := jsonOku(yanit, &b); err != nil {
		return err
	}
	if *hamJSON {
		return jsonVer(cikis, b)
	}
	bildirimYaz(cikis, b)
	if b.Var {
		fmt.Fprintf(cikis, "Platformlar: %s\nS3'ten alındı: %s\n", strings.Join(b.Platformlar, ", "), b.Alinma.Local().Format("2006-01-02 15:04:05"))
		if b.Hata != "" {
			fmt.Fprintf(cikis, "Son yenileme hatası: %s (önceki doğrulanmış bildirim sunuluyor)\n", b.Hata)
		}
	}
	return nil
}

// GuncellemeAyriSutun, surumu ajan akisindan bagimsiz ucun (televizyon
// uygulamasi) GUNCELLEME sutunudur: notr; guncelleme sayimlarina girmez.
const GuncellemeAyriSutun = "ayrı (tv kur)"

// guncellemeSutunu, liste'deki GÜNCELLEME sutunudur.
func guncellemeSutunu(a protokol.AjanOzeti, b *protokol.SurumOzeti) string {
	if protokol.AyriSurumluMu(a.Bilgi, a.Surum) {
		return GuncellemeAyriSutun // tv-x.y.z bildirimdeki ajan surumuyla karsilastirilmaz
	}
	g := a.Bilgi.Guncelleme
	if g != nil && g.Kapali {
		return "kapalı"
	}
	if b == nil || !b.Var {
		if g != nil && g.Durum != "" {
			return g.Durum
		}
		return "-"
	}
	if a.Surum == b.Surum {
		if g != nil && g.Durum == protokol.GuncellemeOnayBekliyor {
			return "onay bekliyor"
		}
		return "güncel"
	}
	s := "→ " + b.Surum
	switch {
	case g == nil:
		s += " (elle kur)"
	case g.Kip == protokol.GuncellemeKipKonsol:
		s += " (konsol kipi)"
	case g.Durum == protokol.GuncellemeErtelendi, g.Durum == protokol.GuncellemeReddedildi, g.Durum == protokol.GuncellemeGeriAlindi, g.Durum == protokol.GuncellemeHata:
		s += " (" + g.Durum + ")"
	}
	return s
}
