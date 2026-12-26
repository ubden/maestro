//go:build windows

package main

import (
	"flag"
	"fmt"
	"log"
	"math"
	"os"
	"runtime"
	"runtime/pprof"
	"sort"
	"strings"
	"time"

	"github.com/ubden/maestro/ajan/ses"
)

// seviyeCubugu, -80..0 dBFS'yi 40 karakterlik cubuga cevirir.
func seviyeCubugu(db float64) string {
	n := int(math.Round((db + 80) / 2))
	n = min(max(n, 0), 40)
	return "[" + strings.Repeat("#", n) + strings.Repeat(".", 40-n) + "]"
}

func ortanca(v []float64) float64 {
	if len(v) == 0 {
		return math.NaN()
	}
	s := append([]float64(nil), v...)
	sort.Float64s(s)
	return s[len(s)/2]
}

func masaDeneAlkis(arg []string) int {
	fs := flag.NewFlagSet("masa-dene alkis", flag.ContinueOnError)
	sure := fs.Duration("sure", 30*time.Second, "dinleme süresi")
	aciklama := fs.Bool("aciklama", false, "reddedilen her adayı nedeniyle yaz")
	hassasiyet := fs.Int("hassasiyet", 5, "1 (seçici) - 10 (kolay)")
	olcum := fs.Bool("olcum", false, "CPU/bellek ölçümü (seviye satırı 10 sn'de bir)")
	hamKapali := fs.Bool("ham-kapali", false, "ham (RAW) yakalama isteme")
	profil := fs.String("profil", "", "CPU profilini bu dosyaya yaz (yalnız kod örnekleri; ses yok)")
	aygitSec := fs.String("aygit", "", "dinlenecek kayıt aygıtı: kimlik ya da ad (boş: Windows varsayılanı; takılı değilse varsayılan)")
	aygitlar := fs.Bool("aygitlar", false, "etkin kayıt aygıtlarını (ad, kimlik, varsayılan) listele ve çık")
	if k, tamam := ayristir(fs, arg); !tamam {
		return k
	}
	if *aygitlar {
		l, err := ses.Aygitlar()
		if err != nil {
			hataYaz("%v", err)
			return cikisHata
		}
		for _, a := range l {
			v := " "
			if a.Varsayilan {
				v = "*"
			}
			fmt.Printf("%s %s\n    %s\n", v, a.Ad, a.Kimlik)
		}
		fmt.Printf("%d etkin kayıt aygıtı (* Windows varsayılanı)\n", len(l))
		return cikisTamam
	}
	if *profil != "" {
		f, err := os.Create(*profil)
		if err != nil {
			hataYaz("%v", err)
			return cikisHata
		}
		defer f.Close()
		if err := pprof.StartCPUProfile(f); err != nil {
			hataYaz("%v", err)
			return cikisHata
		}
		defer pprof.StopCPUProfile()
	}
	gunluk := log.New(os.Stdout, "", log.Ltime)
	baslangic := time.Now()
	gecen := func() string { return fmt.Sprintf("%6.2f sn", time.Since(baslangic).Seconds()) }
	ayar := ses.DinleyiciAyari{
		Algilayici: ses.VarsayilanAyarlar(*hassasiyet),
		Algilandi:  func(a ses.Algilama) { fmt.Printf("%s ALGILAMA %v\n", gecen(), a) },
		HamKapali:  *hamKapali,
		Gunluk:     gunluk,
	}
	if s := strings.TrimSpace(*aygitSec); s != "" {
		// Kimlik "{0.0.1.00000000}.{...}" bicimindedir; degilse ad sayilir.
		if strings.HasPrefix(s, "{") {
			ayar.Aygit = ses.AygitSecimi{Kimlik: s}
		} else {
			ayar.Aygit = ses.AygitSecimi{Ad: s}
		}
	}
	if *aciklama {
		ayar.Aciklama = func(g ses.Gerekce) { fmt.Printf("%s   %v\n", gecen(), g) }
	}
	pid := uint32(os.Getpid())
	runtime.GC()
	once := agacOlc(pid)
	olcumBasladi := false
	d, err := ses.Baslat(ayar)
	if err != nil {
		hataYaz("%v", err)
		return cikisHata
	}
	a := ayar.Algilayici
	fmt.Printf("Hassasiyet %d: SNR ≥ %.1f dB, tepe ≥ %.1f dBFS, sönüm ≤ %.0f ms, kuyruk farkı ≥ %.1f dB, merkez %.0f-%.0f Hz, aralık %.0f-%.0f ms, sonra bekleme %.0f-%.0f ms\n",
		a.Hassasiyet, a.SNRMinDb, a.MutlakMinDbFS, a.SonumMaxMs, a.KuyrukFarkiMinDb, a.MerkezMinHz, a.MerkezMaxHz, a.AralikMinMs, a.AralikMaxMs, a.SonraSessizlikMs, a.RitimPencereMaxMs)
	var tabanlar, seviyeler, snTaban, snTepe []float64
	aygitYazildi := false
	t := time.NewTicker(time.Second)
	defer t.Stop()
	bitis := time.After(*sure)
	saniye := 0
dongu:
	for {
		select {
		case <-bitis:
			break dongu
		case <-t.C:
			saniye++
			s := d.Durum()
			if s.Calisiyor && !aygitYazildi {
				fmt.Printf("Aygıt: %q, biçim %s, ham (RAW) %v, yedek %v\n", s.Aygit, s.Bicim, s.Ham, s.Yedek)
				aygitYazildi = true
			}
			if s.Calisiyor && s.Ses.Olculdu {
				snTaban = append(snTaban, s.Ses.TabanDbFS)
				snTepe = append(snTepe, s.Ses.TepeDbFS)
			}
			// Kararli durum olcumu: aygit acildiktan 3 sn sonra baslar (acilis isi sayilmaz).
			if *olcum && s.Calisiyor && !olcumBasladi && time.Since(s.Baslangic) > 3*time.Second {
				once, olcumBasladi = agacOlc(pid), true
				fmt.Println("CPU ölçümü başladı (kararlı durum)")
			}
			if s.Calisiyor && saniye > 1 {
				tabanlar = append(tabanlar, s.TabanDbFS)
				seviyeler = append(seviyeler, s.SeviyeDbFS)
			}
			if !*olcum || saniye%10 == 0 {
				durum := "çalışıyor"
				if !s.Calisiyor {
					durum = "kapalı: " + s.SonHata
				} else if s.Ses.Vermiyor {
					durum = "MİKROFON SES VERMİYOR"
				}
				fmt.Printf("%s %s %6.1f dBFS taban %6.1f  sn: taban %6.1f tepe %6.1f ölü %2d sn  paket %d kare %d  %s\n", gecen(), seviyeCubugu(s.SeviyeDbFS),
					s.SeviyeDbFS, s.TabanDbFS, s.Ses.TabanDbFS, s.Ses.TepeDbFS, s.Ses.OluSaniye, s.Paket, s.Kare, durum)
			}
		}
	}
	sonra := agacOlc(pid)
	var ms runtime.MemStats
	runtime.ReadMemStats(&ms)
	s := d.Durum()
	d.Durdur()
	fmt.Printf("\nÖzet (%v): aygıt %q, %s, ham %v; paket %d, kare %d (%.0f kare/sn), sessiz paket %d, yeniden açma %d, algılama %d, son hata %q\n",
		*sure, s.Aygit, s.Bicim, s.Ham, s.Paket, s.Kare, float64(s.Kare)/time.Since(s.Baslangic).Seconds(), s.Sessiz, s.YenidenAcma, s.Algilama, s.SonHata)
	if len(tabanlar) > 0 {
		sort.Float64s(seviyeler)
		fmt.Printf("Gürültü tabanı (saniyelik örnekler): ortanca %.1f dBFS, en düşük %.1f, en yüksek %.1f; 100 ms seviye ortanca %.1f, en yüksek %.1f dBFS\n",
			ortanca(tabanlar), minF(tabanlar), maxF(tabanlar), ortanca(seviyeler), seviyeler[len(seviyeler)-1])
	}
	if len(snTaban) > 0 {
		fmt.Printf("Sessizlik ölçütü (saniyelik taban ≤ %.0f ve tepe ≤ %.0f dBFS, %d sn): taban ortanca %.1f, en yüksek %.1f; tepe ortanca %.1f, en yüksek %.1f dBFS; ses vermiyor %v (ölü %d sn)\n",
			ses.SessizTabanDbFS, ses.SessizTepeDbFS, ses.SessizSure, ortanca(snTaban), maxF(snTaban), ortanca(snTepe), maxF(snTepe), s.Ses.Vermiyor, s.Ses.OluSaniye)
	}
	fmt.Printf("Kaynak: CPU %%%.3f bir çekirdeğin (TSC döngüsü, %.0f MHz anma; GetProcessTimes saat kesmesi örneklemesiyle %%%.3f), %d mantıksal çekirdek; özel bellek %.1f MiB, çalışma kümesi %.1f MiB, Go yığını %.1f MiB\n",
		donguYuzdesi(once, sonra), tscMHz, cpuYuzdesi(once, sonra), runtime.NumCPU(), mib(sonra.ozel), mib(sonra.calisma), float64(ms.HeapAlloc)/(1<<20))
	return cikisTamam
}

func minF(v []float64) float64 {
	m := math.Inf(1)
	for _, x := range v {
		m = math.Min(m, x)
	}
	return m
}

func maxF(v []float64) float64 {
	m := math.Inf(-1)
	for _, x := range v {
		m = math.Max(m, x)
	}
	return m
}

// birlikteAlkisBaslat, masa penceresinin sayfasi mikrofonu acmisken WASAPI
// dinleyicisini de calistirir; donen islev o arada gelen paketleri bildirir
// ve dinleyiciyi kapatir.
func birlikteAlkisBaslat() func() string {
	d, err := ses.Baslat(ses.DinleyiciAyari{Algilayici: ses.VarsayilanAyarlar(5)})
	if err != nil {
		return func() string { return "dinleyici başlatılamadı: " + err.Error() }
	}
	time.Sleep(500 * time.Millisecond)
	once := d.Durum()
	return func() string {
		s := d.Durum()
		d.Durdur()
		return fmt.Sprintf("aygıt %q (%s, ham %v); sayfa medyası sırasında %d paket / %d kare alındı (önce %d paket), seviye %.1f dBFS, çalışıyor=%v, yeniden açma %d, hata %q",
			s.Aygit, s.Bicim, s.Ham, s.Paket-once.Paket, s.Kare-once.Kare, once.Paket, s.SeviyeDbFS, s.Calisiyor, s.YenidenAcma, s.SonHata)
	}
}
