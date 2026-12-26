// maestro-merkez, ajan merkezini calistirir. Ayni ikili "maestro-ajan" adiyla
// ya da bir alt komutla cagrildiginda merkezin yerel API'siyle konusan komut
// satiri araci olur.
//
//	maestro-merkez sunucu [--dinle 127.0.0.1:8085] [--veri DIZIN]
//	                      [--s3-adres URL] [--s3-bolge B] [--s3-kova K] [--s3-onek O]
//	maestro-merkez liste | bilgi | kod | calistir | claude | dosya | uyandir | yokla | ...
//
// S3 kimligi AWS_ACCESS_KEY_ID ve AWS_SECRET_ACCESS_KEY ortam degiskenlerinden
// okunur. Kimlik, adres ya da kova yoksa dosya islemleri "s3_yok" doner,
// gerisi calisir.
package main

import (
	"context"
	"errors"
	"flag"
	"fmt"
	"log"
	"net"
	"net/http"
	"os"
	"os/signal"
	"path/filepath"
	"strings"
	"syscall"
	"time"

	"github.com/ubden/maestro/sunucu/komut"
	"github.com/ubden/maestro/sunucu/merkez"
	"github.com/ubden/maestro/sunucu/s3"
	"github.com/ubden/maestro/surum"
)

func main() {
	arg := os.Args[1:]
	if len(arg) > 0 && arg[0] == "sunucu" {
		os.Exit(sunucu(arg[1:]))
	}
	os.Exit(komut.Calistir(arg, os.Stdout, os.Stderr))
}

// ortamVeya, ortam degiskeni doluysa onu, degilse varsayilani dondurur.
func ortamVeya(ad, varsayilan string) string {
	if v := strings.TrimSpace(os.Getenv(ad)); v != "" {
		return v
	}
	return varsayilan
}

// ortamTanimliysa, ortam degiskeni tanimliysa BOS olsa da onu dondurur: bos
// degerin kendi anlami oldugu ayarlar icin.
func ortamTanimliysa(ad, varsayilan string) string {
	if v, var_ := os.LookupEnv(ad); var_ {
		return strings.TrimSpace(v)
	}
	return varsayilan
}

// s3Depo, dosya aktarimi icin S3 istemcisini kurar. Kimlik yalniz ortamdan
// okunur ve hicbir yere yazilmaz. Kimlik ya da ayar yoksa nil doner (dosya
// islemleri "s3_yok"); verilen ayar gecersizse hata doner.
func s3Depo(a s3.Ayar, gunluk *log.Logger) (*s3.Istemci, error) {
	var err error
	if a.Kimlik, err = s3.OrtamdanKimlik(); err != nil {
		gunluk.Printf("S3 kimlik bilgisi yok (AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY); dosya aktarımı kapalı (s3_yok)")
		return nil, nil
	}
	depo, err := s3.Yeni(a)
	if errors.Is(err, s3.ErrAyarYok) {
		gunluk.Printf("S3 ayarı yok (MAESTRO_S3_ENDPOINT, MAESTRO_S3_BUCKET); dosya aktarımı ve sürüm bildirimi kapalı (s3_yok)")
		return nil, nil
	}
	if err != nil {
		return nil, err
	}
	gunluk.Printf("S3: %s/%s (önek %s, bölge %s)", depo.Uc(), depo.Kova(), depo.Onek(), a.Bolge)
	return depo, nil
}

func sunucu(arg []string) int {
	fs := flag.NewFlagSet("sunucu", flag.ContinueOnError)
	dinle := fs.String("dinle", "127.0.0.1:8085", "dinlenecek adres")
	veri := fs.String("veri", merkez.VarsayilanVeriDizini(), "veri klasörü")
	konsolAdres := fs.String("konsol-adres", os.Getenv("MAESTRO_KONSOL_ADRES"), "merkezin dışarıdan görünen alan adları, virgüllü (ortam MAESTRO_KONSOL_ADRES); ilki /pwa/ajan/kur.sh ve kur.ps1'e merkez adresi olarak yazılır (boş: betikler --merkez ister)")
	ipBasligi := fs.String("istemci-ip-basligi", ortamTanimliysa("MAESTRO_ISTEMCI_IP_BASLIGI", merkez.VarsayilanIstemciIPBasligi), "hız sınırı için istemci adresini taşıyan, öndeki vekilin yazdığı başlık (ortam MAESTRO_ISTEMCI_IP_BASLIGI; boş: başlığa güvenilmez, bağlantının karşı ucu sayılır; Cloudflare kullanmıyorsanız değiştirin)")
	s3Adres := fs.String("s3-adres", ortamVeya("MAESTRO_S3_ENDPOINT", ""), "S3 adresi (ortam MAESTRO_S3_ENDPOINT; boş: dosya aktarımı kapalı)")
	s3Bolge := fs.String("s3-bolge", ortamVeya("MAESTRO_S3_REGION", s3.VarsayilanBolge), "S3 bölgesi (ortam MAESTRO_S3_REGION)")
	s3Kova := fs.String("s3-kova", ortamVeya("MAESTRO_S3_BUCKET", ""), "S3 kovası (ortam MAESTRO_S3_BUCKET; boş: dosya aktarımı kapalı)")
	s3Onek := fs.String("s3-onek", ortamVeya("MAESTRO_S3_ONEK", s3.VarsayilanOnek), "aktarım anahtarı öneki (ortam MAESTRO_S3_ONEK)")
	kanca := fs.String("kopma-kancasi", os.Getenv("MAESTRO_KOPMA_KANCASI"), "ajan veda etmeden kopup dönmeyince çalışacak komut (ortam MAESTRO_KOPMA_KANCASI; ajan bilgileri MAESTRO_AJAN_* ortam değişkenlerinde)")
	kopmaSure := ortamVeya("MAESTRO_KOPMA_SURESI", merkez.VarsayilanKopmaSuresi.String())
	kopma := fs.String("kopma-suresi", kopmaSure, "veda etmeden kopan ajanın dönmesi için beklenen süre (ortam MAESTRO_KOPMA_SURESI; 0: kapalı)")
	surumOnek := fs.String("surum-onek", ortamVeya("MAESTRO_SURUM_ONEK", "surumler/"), "S3'te sürüm nesnelerinin öneki (ortam MAESTRO_SURUM_ONEK; guncel/bildirim.json bunun altında)")
	surumYoklama := fs.Duration("surum-yoklama", 5*time.Minute, "güncel sürüm bildiriminin S3'ten yoklanma aralığı (0: varsayılan; eksi: kapalı)")
	masaPanel := fs.String("masa-panel", os.Getenv("MAESTRO_MASA_PANEL"), "masa tüneli (Aşama 7.3): panelin adresi, örnek http://127.0.0.1:8081 (ortam MAESTRO_MASA_PANEL; boş: tünel kapalı, /pwa/ajan/masa/* 404)")
	masaAnahtar := fs.String("masa-panel-anahtar", os.Getenv("MAESTRO_MASA_PANEL_ANAHTAR"), "masa tüneli: panelin yerel anahtar DOSYASI (ortam MAESTRO_MASA_PANEL_ANAHTAR; boşsa ~/maestro-panel/.yerel-anahtar)")
	masaIzinli := fs.String("masa-izinli", os.Getenv("MAESTRO_MASA_IZINLI"), "masa tüneli: panele iletilen yolların listesi (ortam MAESTRO_MASA_IZINLI; boş: varsayılan liste; biçim \"GET,HEAD /yol; GET,HEAD /onek/*; WS /ws\")")
	if err := fs.Parse(arg); err != nil {
		if errors.Is(err, flag.ErrHelp) {
			return 0
		}
		return komut.CikisKullanim
	}
	gunluk := log.New(os.Stderr, "maestro-merkez: ", log.LstdFlags)

	depo, err := s3Depo(s3.Ayar{Adres: *s3Adres, Bolge: *s3Bolge, Kova: *s3Kova, Onek: *s3Onek}, gunluk)
	if err != nil {
		fmt.Fprintf(os.Stderr, "maestro-merkez: S3 ayarı geçersiz: %v\n", err)
		return komut.CikisKullanim
	}

	kopmaSuresi, err := time.ParseDuration(*kopma)
	if err != nil || kopmaSuresi < 0 {
		fmt.Fprintf(os.Stderr, "maestro-merkez: --kopma-suresi geçersiz: %q\n", *kopma)
		return komut.CikisKullanim
	}
	if kopmaSuresi == 0 {
		kopmaSuresi = -1 // kapali
	}
	if *kanca != "" {
		gunluk.Printf("kopma kancası tanımlı (bekleme %s)", kopmaSuresi)
	}
	if *masaPanel != "" && *masaAnahtar == "" {
		if ev, err := os.UserHomeDir(); err == nil {
			*masaAnahtar = filepath.Join(ev, "maestro-panel", ".yerel-anahtar")
		}
	}
	m, err := merkez.Yeni(merkez.Ayar{VeriDizini: *veri, Surum: surum.Surum, Gunluk: gunluk, S3: depo, KopmaSuresi: kopmaSuresi, KopmaKancasi: *kanca,
		SurumOnek: *surumOnek, SurumYoklama: *surumYoklama, IstemciIPBasligi: *ipBasligi, KonsolAdres: *konsolAdres,
		MasaPanel: *masaPanel, MasaPanelAnahtarDosyasi: *masaAnahtar, MasaIzinleri: *masaIzinli})
	if err != nil {
		fmt.Fprintf(os.Stderr, "maestro-merkez: başlatılamadı: %v\n", err)
		return komut.CikisGenel
	}
	dinleyici, err := net.Listen("tcp", *dinle)
	if err != nil {
		fmt.Fprintf(os.Stderr, "maestro-merkez: %s dinlenemedi: %v\n", *dinle, err)
		return komut.CikisGenel
	}
	if host, _, err := net.SplitHostPort(dinleyici.Addr().String()); err == nil {
		if ip := net.ParseIP(host); ip == nil || !ip.IsLoopback() {
			gunluk.Printf("UYARI: geri döngü dışında bir adres dinleniyor (%s); merkez tünelin arkasında 127.0.0.1 üzerinde çalışmak için tasarlandı", dinleyici.Addr())
		}
	}
	sunucu := &http.Server{
		Handler:           m.Isleyici(),
		ReadHeaderTimeout: 10 * time.Second,
		IdleTimeout:       2 * time.Minute,
		ErrorLog:          gunluk,
	}
	gunluk.Printf("dinleniyor: %s (sürüm %s, veri %s)", dinleyici.Addr(), surum.Surum, *veri)

	ctx, dur := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer dur()
	bitti := make(chan error, 1)
	go func() { bitti <- sunucu.Serve(dinleyici) }()

	select {
	case err := <-bitti:
		fmt.Fprintf(os.Stderr, "maestro-merkez: sunucu durdu: %v\n", err)
		m.Kapat()
		return komut.CikisGenel
	case <-ctx.Done():
	}
	gunluk.Printf("kapanıyor")
	m.Kapat()
	kctx, kiptal := context.WithTimeout(context.Background(), 5*time.Second)
	defer kiptal()
	_ = sunucu.Shutdown(kctx)
	_ = sunucu.Close()
	return 0
}
