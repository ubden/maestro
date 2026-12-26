package servis

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"log"
	"path/filepath"
	"time"

	"github.com/ubden/maestro/ajan/istemci"
	"github.com/ubden/maestro/protokol"
)

// "Kaldir ve iptal et": merkez ayni akista once kaldirma
// kodunun ozetini (durdurma_kodu), sonra kodun kendisini (kendini_kaldir)
// gonderir. Ajan kodu, elle kaldirmadaki (maestro-ajan-istemci kaldir --kod)
// ayni depo ve ayni dogrulamayla denetler: yanlis kod hicbir sey silmez.
// Kod gunluge ve gorev ciktisina yazilmaz.

// KendiniKaldirma, kendini_kaldir gorevinin platforma ozgu adimlaridir.
type KendiniKaldirma struct {
	// Uygun, yan etkisiz on denetimdir (nil: her zaman uygun); hata donerse
	// kod denenmez, gorev "desteklenmiyor" ile biter.
	Uygun func() error
	// Hazirla, kod dogrulandiktan sonra ve yanit gitmeden once calisir
	// (Linux: zamanlanmis kaldirma birimi); hata donerse gorev hatayla biter.
	Hazirla func(veriyiKoru bool) error
	// Ayril, yanit gittikten sonra (Gecikme kadar sonra) cagrilir: merkeze
	// "kaldirildi" vedasi ve servisin kendini kaldirmasi.
	Ayril func(veriyiKoru bool)
	// Gecikme, bitti cercevesinin vedadan once gitmesi icin beklemedir
	// (0: 1 sn).
	Gecikme time.Duration
}

// durdurmaKoduKaydet, durdurma_kodu gorevinin ortak govdesidir: ozeti saklar.
func durdurmaKoduKaydet(d *durdurmaDeposu, gunluk *log.Logger, arg json.RawMessage, cikti istemci.CiktiYaz) (int, string, any) {
	var a protokol.DurdurmaKoduArg
	if err := json.Unmarshal(arg, &a); err != nil {
		cikti(protokol.AkisErr, "durdurma_kodu: argüman bozuk\n")
		return -1, protokol.HataGecersizArg, nil
	}
	bitis, err := d.ekle(a)
	if err != nil && bitis.IsZero() {
		cikti(protokol.AkisErr, "durdurma_kodu: "+err.Error()+"\n")
		return -1, protokol.HataGecersizArg, nil
	}
	if err != nil {
		gunluk.Printf("%v", err)
	}
	gunluk.Printf("durdurma kodu alındı (%s, geçerlilik %s)", a.Islem, bitis.Local().Format("15:04:05"))
	cikti(protokol.AkisOut, fmt.Sprintf("%s kodu kaydedildi; geçerlilik %s\n", a.Islem, bitis.Local().Format("2006-01-02 15:04:05")))
	return 0, "", protokol.DurdurmaKoduSonuc{Islem: a.Islem, Gecerlilik: bitis.UTC()}
}

// kendiniKaldirYurut, kendini_kaldir gorevinin ortak govdesidir.
func kendiniKaldirYurut(d *durdurmaDeposu, gunluk *log.Logger, k KendiniKaldirma, degisti func()) istemci.Yurutucu {
	return func(_ context.Context, arg json.RawMessage, cikti istemci.CiktiYaz) (int, string, any) {
		var a protokol.KendiniKaldirArg
		if err := json.Unmarshal(arg, &a); err != nil || a.Kod == "" {
			cikti(protokol.AkisErr, "kendini_kaldir: argüman bozuk\n")
			return -1, protokol.HataGecersizArg, nil
		}
		if k.Uygun != nil {
			if err := k.Uygun(); err != nil {
				gunluk.Printf("kendini kaldırma isteği reddedildi: %v", err)
				cikti(protokol.AkisErr, "kendini_kaldir: "+err.Error()+"\n")
				return -1, protokol.HataDesteklenmiyor, nil
			}
		}
		err := d.dogrula(a.Kod, protokol.IslemKaldir)
		a.Kod = ""
		if degisti != nil {
			degisti()
		}
		if err != nil {
			neden := "kod tutmadı"
			switch {
			case errors.Is(err, errKodYok):
				neden = "geçerli kaldırma kodu yok"
			case errors.Is(err, errCokDeneme):
				neden = "çok fazla yanlış deneme"
			}
			gunluk.Printf("kendini kaldırma reddedildi: %s", neden)
			cikti(protokol.AkisErr, "kendini_kaldir: "+neden+"; hiçbir şey silinmedi\n")
			return -1, protokol.HataKodReddedildi, nil
		}
		gunluk.Printf("kaldırma kodu doğrulandı; ajan kendini kaldırıyor (veriyi koru: %v)", a.VeriyiKoru)
		if k.Hazirla != nil {
			if err := k.Hazirla(a.VeriyiKoru); err != nil {
				gunluk.Printf("kendini kaldırma hazırlanamadı: %v", err)
				cikti(protokol.AkisErr, "kendini_kaldir: hazırlanamadı: "+err.Error()+"\n")
				return -1, protokol.HataBaslatilamadi, nil
			}
		}
		gecikme := k.Gecikme
		if gecikme <= 0 {
			gecikme = time.Second
		}
		if k.Ayril != nil {
			koru := a.VeriyiKoru
			time.AfterFunc(gecikme, func() { k.Ayril(koru) })
		}
		cikti(protokol.AkisOut, "kaldırma kodu doğrulandı; servis, dosyalar ve otomatik başlangıç siliniyor\n")
		return 0, "", protokol.KendiniKaldirSonuc{Kabul: true}
	}
}

// KaldirmaKapisi, servis.Servis'i kullanmayan servis kipinin (Linux)
// durdurma_kodu ve kendini_kaldir gorevleridir. Kodlar veri klasorundeki
// durdurma-kodu.json'da (ozet olarak) durur.
type KaldirmaKapisi struct {
	kodlar *durdurmaDeposu
	gunluk *log.Logger
	k      KendiniKaldirma
}

// YeniKaldirmaKapisi, kapıyı kurar ve kayitli kodlari okur.
func YeniKaldirmaKapisi(veriDizini string, gunluk *log.Logger, k KendiniKaldirma) *KaldirmaKapisi {
	kp := &KaldirmaKapisi{kodlar: yeniDurdurmaDeposu(filepath.Join(veriDizini, DurdurmaDosyasi), nil), gunluk: gunluk, k: k}
	if err := kp.kodlar.yukle(); err != nil {
		gunluk.Printf("durdurma kodu dosyası okunamadı: %v", err)
	}
	return kp
}

// Yonlendir, istemci.Ayar.Yonlendir'e verilir.
func (kp *KaldirmaKapisi) Yonlendir(tur string, _ json.RawMessage) (istemci.Yurutucu, bool) {
	switch tur {
	case protokol.TurDurdurmaKodu:
		return func(_ context.Context, arg json.RawMessage, cikti istemci.CiktiYaz) (int, string, any) {
			return durdurmaKoduKaydet(kp.kodlar, kp.gunluk, arg, cikti)
		}, true
	case protokol.TurKendiniKaldir:
		return kendiniKaldirYurut(kp.kodlar, kp.gunluk, kp.k, nil), true
	}
	return nil, false
}
