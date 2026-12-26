package komut

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"text/tabwriter"
	"time"

	"github.com/ubden/maestro/protokol"
)

// kilitle, servis kipindeki ajanin kullanici oturumunu kilitler.
func kilitle(arg []string, cikis, hataCikis io.Writer) (int, error) {
	fs := bayrakKumesi("kilitle", hataCikis)
	o := ortakBayraklar(fs)
	ajan := fs.String("ajan", "", "ajan adı ya da kimliği (boşsa varsayılan)")
	oturum := fs.String("oturum", "", "kullanıcı adı ya da oturum kimliği (boşsa etkin konsol oturumu)")
	if err := ayristir(fs, arg); err != nil {
		return 0, err
	}
	ist, err := o.istemci()
	if err != nil {
		return 0, err
	}
	ham, _ := json.Marshal(protokol.OturumSecimi{Oturum: *oturum})
	b, err := ist.akisliGorev(protokol.GorevIstegi{Ajan: *ajan, Tur: protokol.TurKilitle, Arg: ham}, ciktiYazici(cikis, hataCikis))
	if err != nil {
		return 0, err
	}
	if b.Hata == protokol.HataDesteklenmiyor {
		return 0, hataYap(CikisDesteklenmiyor, "ajan kilitlemeyi desteklemiyor (konsol kipi ya da Windows değil; servis kipinde tepsi parçası gerekir)")
	}
	return bittiKodu(b)
}

// oturumlar, servis kipindeki ajanin oturumlarini listeler.
func oturumlar(arg []string, cikis, hataCikis io.Writer) (int, error) {
	fs := bayrakKumesi("oturumlar", hataCikis)
	o := ortakBayraklar(fs)
	ajan := fs.String("ajan", "", "ajan adı ya da kimliği (boşsa varsayılan)")
	hamJSON := fs.Bool("json", false, "sonucu JSON olarak ver")
	if err := ayristir(fs, arg); err != nil {
		return 0, err
	}
	ist, err := o.istemci()
	if err != nil {
		return 0, err
	}
	b, err := ist.akisliGorev(protokol.GorevIstegi{Ajan: *ajan, Tur: protokol.TurOturumBilgi}, ciktiYazici(cikis, hataCikis))
	if err != nil {
		return 0, err
	}
	if b.Hata == protokol.HataDesteklenmiyor {
		return 0, hataYap(CikisDesteklenmiyor, "ajan servis kipinde değil (oturum bilgisi yok)")
	}
	if b.Hata != "" || b.Kod != 0 {
		return bittiKodu(b)
	}
	var s protokol.OturumBilgiSonuc
	if err := json.Unmarshal(b.Sonuc, &s); err != nil {
		return 0, hataYap(CikisGenel, "ajanın yanıtı anlaşılamadı: %v", err)
	}
	if *hamJSON {
		k := json.NewEncoder(cikis)
		k.SetIndent("", "  ")
		return 0, k.Encode(s)
	}
	if len(s.Oturumlar) == 0 {
		fmt.Fprintln(cikis, "Oturum yok (kimse oturum açmamış).")
		return 0, nil
	}
	tw := tabwriter.NewWriter(cikis, 0, 4, 2, ' ', 0)
	fmt.Fprintln(tw, "OTURUM\tKULLANICI\tDURUM\tKİLİT\tTEPSİ")
	for _, ot := range s.Oturumlar {
		durum := "bağlantısız"
		if ot.Etkin {
			durum = "etkin"
		}
		if ot.Konsol {
			durum += ", konsol"
		}
		kilit := "açık"
		if ot.Kilitli {
			kilit = "kilitli"
		}
		tepsi := "yok"
		if ot.Yardimci {
			tepsi = "bağlı"
		}
		fmt.Fprintf(tw, "%d\t%s\t%s\t%s\t%s\n", ot.Kimlik, ot.Kullanici, durum, kilit, tepsi)
	}
	return 0, tw.Flush()
}

// durdurmaKodu, ajani cihazda durdurmak ya da kaldirmak icin kisa omurlu kod
// uretir ve bir kez yazar.
func durdurmaKodu(arg []string, cikis, hataCikis io.Writer) error {
	fs := bayrakKumesi("durdurma-kodu", hataCikis)
	o := ortakBayraklar(fs)
	islem := fs.String("islem", protokol.IslemDurdur, "durdur ya da kaldir")
	sure := fs.Duration("sure", time.Duration(protokol.VarsayilanDurdurmaSuresiSn)*time.Second, "geçerlilik süresi (örnek 10m, en çok 24h)")
	hamJSON := fs.Bool("json", false, "sonucu JSON olarak ver")
	if err := ayristir(fs, bayraklariOneAl(fs, arg)); err != nil {
		return err
	}
	if fs.NArg() != 1 {
		return hataYap(CikisKullanim, "kullanım: durdurma-kodu <ajan> [--islem durdur|kaldir] [--sure 10m]")
	}
	switch *islem {
	case protokol.IslemDurdur, protokol.IslemKaldir:
	default:
		return hataYap(CikisKullanim, "--islem durdur ya da kaldir olmalı")
	}
	if *sure < 30*time.Second || *sure > time.Duration(protokol.EnCokDurdurmaSuresiSn)*time.Second {
		return hataYap(CikisKullanim, "--sure 30 sn ile 24 saat arasında olmalı")
	}
	ist, err := o.istemci()
	if err != nil {
		return err
	}
	ctx, iptal := context.WithTimeout(context.Background(), time.Minute)
	defer iptal()
	yanit, err := ist.istek(ctx, http.MethodPost, "/yerel/durdurma-kodu", protokol.DurdurmaKoduIstegi{Ajan: fs.Arg(0), Islem: *islem, SureSn: int(sure.Seconds())})
	if err != nil {
		var h *hata
		if errors.As(err, &h) && h.kod == CikisDesteklenmiyor {
			return hataYap(CikisDesteklenmiyor, "ajan durdurma kodunu desteklemiyor (konsol kipinde; yalnız Windows servisi kod ister)")
		}
		return err
	}
	var y protokol.DurdurmaKoduYaniti
	if err := jsonOku(yanit, &y); err != nil {
		return err
	}
	if *hamJSON {
		k := json.NewEncoder(cikis)
		k.SetIndent("", "  ")
		return k.Encode(y)
	}
	komut, ad := "durdur", "Durdurma"
	if y.Islem == protokol.IslemKaldir {
		komut, ad = "kaldir", "Kaldırma"
	}
	fmt.Fprintf(cikis, "%s kodu: %s\n", ad, y.Kod)
	fmt.Fprintf(cikis, "Ajan: %s (%s)\nGeçerlilik: %s (tek kullanımlık; burada bir kez gösterilir)\n", y.Ad, y.Ajan, y.Gecerlilik.Local().Format("2006-01-02 15:04:05"))
	fmt.Fprintf(cikis, "Cihazda, yönetici olarak açılmış komut isteminde:\n  maestro-ajan-istemci %s --kod %s\n", komut, y.Kod)
	return nil
}
