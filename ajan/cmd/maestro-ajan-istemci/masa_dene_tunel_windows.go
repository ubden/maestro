//go:build windows

package main

// masa-dene tunel: Asama 7.3 gelistirme komutu. Masa tunelini elle denemek
// icin: deneme ajan kimligiyle (kurulu servisin kimligi DEGIL) merkeze
// baglanir, masa bileti alir, 127.0.0.1 vekilini acar ve masa penceresini
// vekil uzerinden sayfaya yonlendirir. Kurulu servise, borularina ve veri
// klasorune dokunmaz; bilet hicbir yere yazilmaz.

import (
	"context"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"log"
	"os"
	"os/signal"
	"path/filepath"
	"strings"
	"syscall"
	"time"

	"github.com/ubden/maestro/ajan/istemci"
	"github.com/ubden/maestro/ajan/kurulum"
	"github.com/ubden/maestro/ajan/masa"
	"github.com/ubden/maestro/ajan/masavekil"
	"github.com/ubden/maestro/ajan/oturumipc"
	"github.com/ubden/maestro/protokol"
	"github.com/ubden/maestro/surum"
)

const masaDeneTunelKullanim = `Kullanım: maestro-ajan-istemci masa-dene tunel --veri DİZİN [seçenekler]   (geliştirme, Aşama 7.3)

Deneme ajan kimliğiyle merkeze bağlanır, masa bileti alır, 127.0.0.1 vekilini açar ve masa
penceresini vekil üzerinden sayfaya yönlendirir. Bu ajan görev çalıştırmaz. Kimlik önce o
merkeze kaydedilmiş olmalı (kayit --merkez URL --kod KOD --veri DİZİN); merkezde masa tüneli
açık olmalı (maestro-merkez sunucu --masa-panel URL --masa-panel-anahtar DOSYA).

  --veri DİZİN       deneme kimliğinin klasörü (zorunlu; kurulu servisin klasörü reddedilir)
  --merkez URL       vekilin gideceği merkez (boş: kimlikteki); bilet kimliğin merkezinden alınır
  --sayfa YOL        önekten sonraki yol ve sorgu (varsayılan "?masa=1")
  --pencere=false    pencere açma; yalnız vekil çalışsın (adres yazılır, curl ile denenir)
  --sure SÜRE        bu süre sonunda kapan (varsayılan: Ctrl-C ya da pencere kapanana dek)
  --gelistirici      pencerede geliştirici araçları (F12)
`

func masaDeneTunel(arg []string) int {
	fs := flag.NewFlagSet("masa-dene tunel", flag.ContinueOnError)
	fs.Usage = func() { fmt.Fprint(os.Stderr, masaDeneTunelKullanim) }
	veri := fs.String("veri", "", "deneme kimliğinin klasörü")
	merkezAdr := fs.String("merkez", "", "vekilin gideceği merkez adresi")
	sayfa := fs.String("sayfa", "?masa=1", "önekten sonraki yol ve sorgu")
	pencereAc := fs.Bool("pencere", true, "masa penceresini aç")
	sure := fs.Duration("sure", 0, "bu süre sonunda kapan")
	gelistirici := fs.Bool("gelistirici", false, "geliştirici araçları")
	if k, tamam := ayristir(fs, arg); !tamam {
		return k
	}
	if *veri == "" {
		fmt.Fprint(os.Stderr, masaDeneTunelKullanim)
		return cikisKullanim
	}
	dizin, err := filepath.Abs(*veri)
	if err != nil {
		hataYaz("%v", err)
		return cikisKullanim
	}
	if oturumipc.YolEsit(dizin, kurulum.VarsayilanVeriDizini()) {
		hataYaz("kurulu servisin kimlik klasörü kullanılamaz (%s); deneme kimliği kaydedin", dizin)
		return cikisKullanim
	}
	k, err := istemci.KimlikOku(dizin)
	if err != nil {
		hataYaz("deneme kimliği okunamadı: %v", err)
		return cikisHata
	}
	hedef := k.Merkez
	if *merkezAdr != "" {
		hedef = *merkezAdr
	}
	yol := strings.TrimPrefix(*sayfa, "/")

	gunluk := log.New(os.Stdout, "", log.Ltime)
	ist := istemci.Yeni(istemci.Ayar{
		VeriDizini: dizin, Surum: surum.Surum, Gunluk: gunluk,
		// Deneme ajani gorev calistirmaz (yalniz bilet ister).
		Yonlendir: func(string, json.RawMessage) (istemci.Yurutucu, bool) {
			return func(_ context.Context, _ json.RawMessage, cikti istemci.CiktiYaz) (int, string, any) {
				cikti(protokol.AkisErr, "masa-dene tunel ajanı görev çalıştırmaz\n")
				return -1, protokol.HataDesteklenmiyor, nil
			}, true
		},
	})
	ctx, iptal := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer iptal()
	istCtx, istIptal := context.WithCancel(context.Background())
	istBitti := make(chan error, 1)
	go func() { istBitti <- ist.Calistir(istCtx) }()
	defer func() {
		_ = ist.Veda(protokol.VedaDurduruldu, 0)
		istIptal()
		<-istBitti
	}()

	son := time.Now().Add(30 * time.Second)
	for !ist.Bagli() {
		if time.Now().After(son) || ctx.Err() != nil {
			hataYaz("merkeze bağlanılamadı (%s)", k.Merkez)
			return cikisHata
		}
		select {
		case err := <-istBitti:
			hataYaz("ajan durdu: %v", err)
			return cikisHata
		case <-time.After(100 * time.Millisecond):
		}
	}
	oturum := oturumipc.GecerliOturum()
	kaynak := func(ctx context.Context, yenile string) (masavekil.Bilet, error) {
		y, err := ist.MasaBiletIste(ctx, oturum, yenile)
		if err != nil {
			return masavekil.Bilet{}, err
		}
		if y.Hata != "" {
			return masavekil.Bilet{}, &masavekil.BiletHatasi{Kod: y.Hata}
		}
		return masavekil.Bilet{Deger: y.Bilet, Sure: time.Duration(y.SureSn) * time.Second, Merkez: hedef}, nil
	}
	v, err := masavekil.Baslat(masavekil.Ayar{Bilet: kaynak, Gunluk: gunluk})
	if err != nil {
		hataYaz("vekil açılamadı: %v", err)
		return cikisHata
	}
	defer v.Kapat()
	// Ilk bileti hemen al: merkez masa tunelini acmamissa simdi soylensin.
	if _, err := kaynak(ctx, ""); err != nil {
		var bh *masavekil.BiletHatasi
		if errors.As(err, &bh) && bh.Kod == protokol.HataMasaYok {
			hataYaz("merkezde masa tüneli kapalı (maestro-merkez sunucu --masa-panel ...)")
		} else {
			hataYaz("masa bileti alınamadı: %v", err)
		}
		return cikisHata
	}
	adres := v.Adres() + yol
	fmt.Printf("Merkez: %s\nVekil: %s\n(adres yerel ve bu çalıştırmaya özel gizli bir önek taşır; paylaşmayın)\n", hedef, adres)

	var zaman <-chan time.Time
	if *sure > 0 {
		zaman = time.After(*sure)
	}
	if !*pencereAc {
		select {
		case <-ctx.Done():
		case <-zaman:
		}
		fmt.Printf("Vekil durumu: %+v\n", v.Durum())
		return cikisTamam
	}
	pveri, sil, err := geciciVeri("")
	if err != nil {
		hataYaz("%v", err)
		return cikisHata
	}
	p, err := masa.Yeni(masa.Ayar{
		Adres: adres, Konum: masa.AltOrta(1000, 700, 24), VeriKlasoru: pveri,
		MedyaKokenleri: []string{v.Koken()}, IletiKokenleri: []string{v.Koken()},
		Dil: "tr-TR", GelistiriciAraclari: *gelistirici, Gunluk: gunluk, Baslik: "Maestro masa (deneme)",
	})
	if err != nil {
		sil()
		hataYaz("pencere kurulamadı: %v", err)
		return cikisHata
	}
	p.IzinKaydi(func(i masa.IzinIstegi) {
		fmt.Printf("izin: %s %s → %v\n", i.Tur, i.Koken, i.Verildi)
	})
	if err := p.Goster(); err != nil {
		hataYaz("pencere gösterilemedi: %v", err)
	}
	select {
	case <-ctx.Done():
	case <-zaman:
	case <-p.Bitti():
	}
	_ = p.Kapat()
	<-p.Bitti()
	sil()
	fmt.Printf("Vekil durumu: %+v\n", v.Durum())
	return cikisTamam
}
