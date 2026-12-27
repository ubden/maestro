package istemci

import (
	"context"
	"encoding/json"
	"fmt"
	"os"
	"os/exec"
	"strings"
	"time"
	"unicode/utf8"

	"github.com/ubden/maestro/protokol"
)

// akisYazici, surecin bir cikti akisini UTF-8 metin parcalari olarak yollar.
// Parca sinirinda bolunen cok baytli harf sonraki parcaya tasinir. Parca
// gecerli UTF-8 degilse once yedek cozucu denenir (Windows'ta konsolun OEM
// kod sayfasi; cmd ve eski konsol programlari oyle yazar); o da yoksa
// gecersiz baytlar U+FFFD olur.
type akisYazici struct {
	akis   string
	gonder ciktiYaz
	artik  []byte
}

// metneCevir, ham baytlari gecerli UTF-8 metne cevirir.
func metneCevir(ham []byte) string {
	if utf8.Valid(ham) {
		return string(ham)
	}
	if metin, tamam := yedekCoz(ham); tamam {
		return metin
	}
	return strings.ToValidUTF8(string(ham), "�")
}

func (y *akisYazici) Write(p []byte) (int, error) {
	veri := make([]byte, 0, len(y.artik)+len(p))
	veri = append(veri, y.artik...)
	veri = append(veri, p...)

	// Sonda yarim kalmis cok baytli harf var mi?
	kes := len(veri)
	for i := 1; i <= utf8.UTFMax-1 && i <= len(veri); i++ {
		if utf8.RuneStart(veri[len(veri)-i]) {
			if !utf8.FullRune(veri[len(veri)-i:]) {
				kes = len(veri) - i
			}
			break
		}
	}
	y.artik = append(y.artik[:0], veri[kes:]...)
	if kes > 0 {
		y.gonder(y.akis, metneCevir(veri[:kes]))
	}
	return len(p), nil
}

// bosalt, sonda kalan yarim baytlari yollar.
func (y *akisYazici) bosalt() {
	if len(y.artik) > 0 {
		y.gonder(y.akis, metneCevir(y.artik))
		y.artik = nil
	}
}

// kabukYurut, komutu ajanin kendi kullanicisi olarak calistirir (sinamalar
// ve ayarsiz ajan icin).
func kabukYurut(ctx context.Context, arg json.RawMessage, cikti ciktiYaz) (int, string, any) {
	return kabukCalistir(ctx, arg, cikti, nil, nil)
}

// kabukYurut, komutu ajanin ayariyla calistirir: Linux servisinde
// SurecKullanicisi verildiyse o kullanici olarak.
func (i *Istemci) kabukYurut(ctx context.Context, arg json.RawMessage, cikti ciktiYaz) (int, string, any) {
	return kabukCalistir(ctx, arg, cikti, i.surecHazirla, i.gorevKaydi())
}

// kabukCalistir, komutu istenen kabukta calistirir, ciktiyi akitir ve cikis
// kodunu dondurur. Baglam iptal edilince surec alt surecleriyle oldurulur.
// hazirla (bos olabilir) sureci baslatmadan once duzenler; kayit (bos
// olabilir) ajan sert olurse sonraki acilista supurme icindir (Linux).
func kabukCalistir(ctx context.Context, arg json.RawMessage, cikti ciktiYaz, hazirla func(*exec.Cmd), kayit *surecKaydi) (int, string, any) {
	var a protokol.KabukArg
	if err := argCoz(arg, &a); err != nil || strings.TrimSpace(a.Komut) == "" {
		cikti(protokol.AkisErr, "kabuk görevi: komut verilmedi ya da argüman bozuk\n")
		return -1, protokol.HataGecersizArg, nil
	}
	cmd, hataKodu, err := kabukKomutu(a.Kabuk, a.Komut)
	if err != nil {
		cikti(protokol.AkisErr, err.Error()+"\n")
		return -1, hataKodu, nil
	}
	if a.Dizin != "" {
		if bilgi, err := os.Stat(a.Dizin); err != nil || !bilgi.IsDir() {
			cikti(protokol.AkisErr, fmt.Sprintf("çalışma klasörü bulunamadı: %s\n", a.Dizin))
			return -1, protokol.HataBaslatilamadi, nil
		}
		cmd.Dir = a.Dizin
	}
	if len(a.Gizli) > 0 {
		if err := protokol.GizliDenetle(a.Gizli); err != nil {
			cikti(protokol.AkisErr, "kabuk görevi: "+err.Error()+"\n")
			return -1, protokol.HataGecersizArg, nil
		}
		cmd.Env = os.Environ()
		for ad, deger := range a.Gizli {
			cmd.Env = append(cmd.Env, ad+"="+deger)
		}
		var bosalt func()
		cikti, bosalt = gizliyiOrt(cikti, a.Gizli)
		defer bosalt()
	}
	if hazirla != nil {
		hazirla(cmd)
	}
	out := &akisYazici{akis: protokol.AkisOut, gonder: cikti}
	errw := &akisYazici{akis: protokol.AkisErr, gonder: cikti}
	cmd.Stdout = out
	cmd.Stderr = errw
	cmd.Stdin = nil
	// Surec olduruldukten sonra torun surecler boruyu acik tutarsa Wait
	// sonsuza dek beklemesin.
	cmd.WaitDelay = 3 * time.Second

	surec, err := surecBaslat(cmd, kayit)
	if err != nil {
		cikti(protokol.AkisErr, fmt.Sprintf("komut başlatılamadı: %v\n", err))
		return -1, protokol.HataBaslatilamadi, nil
	}
	bitti := make(chan struct{})
	go func() {
		select {
		case <-ctx.Done():
			surec.oldur()
		case <-bitti:
		}
	}()
	_ = cmd.Wait()
	close(bitti)
	surec.kapat()
	out.bosalt()
	errw.bosalt()

	if ctx.Err() != nil {
		return -1, "", nil // hata kodunu cagiran baglamin nedenine gore koyar
	}
	if cmd.ProcessState == nil {
		return -1, protokol.HataIcHata, nil
	}
	return cmd.ProcessState.ExitCode(), "", nil
}

// kabukBul, calistirilabilir dosyayi PATH'te arar.
func kabukBul(adlar ...string) (string, bool) {
	for _, ad := range adlar {
		if yol, err := exec.LookPath(ad); err == nil {
			return yol, true
		}
	}
	return "", false
}
