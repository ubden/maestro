package main

import (
	"context"
	"encoding/json"
	"flag"
	"fmt"
	"log"
	"os"
	"os/signal"
	"strings"
	"time"

	"github.com/ubden/maestro/ajan/istemci"
	"github.com/ubden/maestro/ajan/tv"
	"github.com/ubden/maestro/protokol"
)

// tv-dene (Asama 10): merkez olmadan, bu bilgisayarin kendi yerel aginda
// ZARARSIZ televizyon denemeleri. Yalniz kesif ve imzayla el sikisma: acik
// anahtar gonderilmez (televizyonda pencere acilmaz), tus/uygulama/APK
// komutu yoktur. Anahtar --veri klasorune yazilir (kurulu ajanin klasoru
// verilmemeli; deneme icin gecici bir klasor).
const kullanimTvDene = `  tv-dene bul --veri DİZİN [--sure 3s] [--json]   Bu bilgisayarın ağında Fire TV/ADB arar (mDNS, SSDP; yoksa 5555)
  tv-dene yokla <adres[:port]> --veri DİZİN       Tek adreste yalnız imzayla el sıkışır (pencere açmaz)
`

func tvDene(arg []string) int {
	if len(arg) == 0 {
		fmt.Fprint(os.Stderr, kullanimTvDene)
		return cikisKullanim
	}
	alt := arg[0]
	fs := flag.NewFlagSet("tv-dene "+alt, flag.ContinueOnError)
	veri := fs.String("veri", "", "anahtarın yazılacağı DENEME klasörü (zorunlu; kurulu ajanın klasörü değil)")
	sure := fs.Duration("sure", 3*time.Second, "keşif süresi")
	js := fs.Bool("json", false, "sonucu JSON olarak ver")
	var konumsal []string
	kalan := arg[1:]
	for len(kalan) > 0 {
		if err := fs.Parse(kalan); err != nil {
			return cikisKullanim
		}
		if fs.NArg() == 0 {
			break
		}
		konumsal = append(konumsal, fs.Arg(0))
		kalan = fs.Args()[1:]
	}
	if strings.TrimSpace(*veri) == "" {
		hataYaz("--veri zorunlu (deneme için geçici bir klasör verin)")
		return cikisKullanim
	}
	gunluk := log.New(os.Stderr, "tv-dene: ", log.LstdFlags)
	host, _ := os.Hostname()
	t := tv.Yeni(tv.Ayar{VeriDizini: *veri, Gunluk: gunluk, Arayuzler: istemci.AgArayuzleri, KorunmusYaz: istemci.KorunmusYaz, AnahtarAdi: "maestro-dene@" + host})
	ctx, iptal := signal.NotifyContext(context.Background(), os.Interrupt)
	defer iptal()
	yaz := func(v any) {
		e := json.NewEncoder(os.Stdout)
		e.SetIndent("", "  ")
		_ = e.Encode(v)
	}
	switch alt {
	case "bul":
		if len(konumsal) != 0 {
			fmt.Fprint(os.Stderr, kullanimTvDene)
			return cikisKullanim
		}
		s, err := t.Bul(ctx, min(*sure, 10*time.Second), func(m string) { fmt.Fprintln(os.Stderr, "[tv] "+m) })
		if err != nil {
			hataYaz("%v", err)
			return cikisHata
		}
		if *js {
			yaz(s)
			return cikisTamam
		}
		fmt.Printf("Taranan ağlar: %s\n", strings.Join(s.Aglar, ", "))
		if s.Not != "" {
			fmt.Println("Not: " + s.Not)
		}
		if len(s.Bulunanlar) == 0 {
			fmt.Println("Cihaz bulunamadı (mDNS/SSDP yanıtı yok, 5555 açık adres yok).")
		}
		for _, b := range s.Bulunanlar {
			fmt.Printf("  %-15s adb=%-10s kaynak=%-12s ad=%q model=%q üretici=%q mac=%s seri=%s\n", b.Adres, b.Adb, strings.Join(b.Kaynaklar, ","), b.Ad, b.Model, b.Uretici, b.Mac, b.Seri)
		}
		return cikisTamam
	case "yokla":
		if len(konumsal) != 1 {
			fmt.Fprint(os.Stderr, kullanimTvDene)
			return cikisKullanim
		}
		b, err := t.Siniflandir(ctx, konumsal[0])
		if err != nil {
			hataYaz("%v", err)
			return cikisHata
		}
		if *js {
			yaz(b)
			return cikisTamam
		}
		durum := map[string]string{protokol.TvAdbYetkili: "eşleşmiş (anahtar tanınıyor)", protokol.TvAdbEslesmemis: "ADB açık, eşleşmemiş: ilk bağlantıda televizyonda onay gerekecek",
			protokol.TvAdbKapali: "ADB yanıt vermiyor (5555 kapalı)", protokol.TvAdbTLS: "TLS (kablosuz hata ayıklama) istiyor", protokol.TvAdbBilinmiyor: "port açık, ADB el sıkışması anlaşılamadı"}[b.Adb]
		fmt.Printf("%s:%d → %s\n", b.Adres, b.Port, durum)
		if b.Seri != "" {
			fmt.Printf("  seri %s, model %s %s\n", b.Seri, b.Uretici, b.Model)
		}
		return cikisTamam
	}
	fmt.Fprint(os.Stderr, kullanimTvDene)
	return cikisKullanim
}
