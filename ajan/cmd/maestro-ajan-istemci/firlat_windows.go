//go:build windows

package main

// Asama 13.8: cihazlar arasi firlatma, kurulu urunun oturum parcasi. El
// kontrolu hedefleri ve gonderimi bu yurutucuden ister; istek oturum borusu
// uzerinden servise, oradan servisin kimligiyle merkeze gider ve isi merkez
// yapar (el izni, hedef, aktarim). Burada yalniz gonderilecek ICERIK toplanir
// (salt okunur): on planda Dosya Gezgini varsa secili tek dosya, yoksa pano
// metni (tek satir http/https adres ise baglanti). Bildirim gorevi (alicida
// gorunur balon) de burada: tepsi simgesinden sessiz balon.

import (
	"context"
	"encoding/base64"
	"encoding/json"
	"errors"
	"fmt"
	"log"
	"os"
	"os/exec"
	"strconv"
	"strings"
	"syscall"
	"time"

	"golang.org/x/sys/windows"

	"github.com/ubden/maestro/ajan/istemci"
	"github.com/ubden/maestro/ajan/oturum"
	"github.com/ubden/maestro/ajan/tepsi"
	"github.com/ubden/maestro/protokol"
)

// urunFirlatici, el kontrolunun firlatma yurutucusudur (elkontrol.FirlatYurutucu).
type urunFirlatici struct {
	f      *oturum.Firlatici
	gunluk *log.Logger
}

func (u urunFirlatici) Hedefler(ctx context.Context) ([]protokol.FirlatHedefi, error) {
	h, err := u.f.Hedefler(ctx)
	if err != nil {
		return nil, err
	}
	if h.Hata != "" {
		if h.Neden != "" {
			return nil, errors.New(h.Neden)
		}
		return nil, errors.New(h.Hata)
	}
	return h.Hedefler, nil
}

func (u urunFirlatici) Gonder(ctx context.Context, hedef, hareket string) (*protokol.FirlatSonuc, error) {
	ic, err := firlatIcerigi(ctx)
	if err != nil {
		return &protokol.FirlatSonuc{Hata: protokol.HataIcerikYok, Neden: err.Error()}, nil
	}
	if err := protokol.FirlatIcerikDenetle(ic); err != nil {
		return &protokol.FirlatSonuc{Hata: protokol.HataIcerikGecersiz, Neden: err.Error()}, nil
	}
	if u.gunluk != nil {
		u.gunluk.Printf("masa: el: fırlatma isteği: %s → %s (%s)", protokol.FirlatOzeti(ic), hedef, hareket)
	}
	return u.f.Gonder(ctx, protokol.FirlatIste{Hedef: hedef, Icerik: ic, Hareket: hareket})
}

// firlatIcerigi, gonderilecek icerigi toplar (salt okunur).
func firlatIcerigi(ctx context.Context) (protokol.FirlatIcerik, error) {
	km := oturumKumandasi.Load()
	if km == nil {
		return protokol.FirlatIcerik{}, errors.New("kumanda hazır değil")
	}
	if p, err := km.OnPlanPenceresi(); err == nil && p != nil && gezginSinifi(p.Sinif) {
		yollar, err := gezginSecimi(ctx, p.Tutamac)
		if err != nil {
			return protokol.FirlatIcerik{}, fmt.Errorf("Dosya Gezgini'nin seçimi okunamadı: %v", err)
		}
		if len(yollar) > 0 {
			return dosyaIcerigi(yollar)
		}
	}
	m, err := km.PanoMetni()
	if err != nil {
		return protokol.FirlatIcerik{}, fmt.Errorf("pano okunamadı: %v", err)
	}
	return panoIcerigi(m)
}

// dosyaIcerigi, Gezgin'de secili ogelerden icerigi kurar: tam bir duzenli dosya.
func dosyaIcerigi(yollar []string) (protokol.FirlatIcerik, error) {
	if len(yollar) != 1 {
		return protokol.FirlatIcerik{}, fmt.Errorf("Dosya Gezgini'nde %d öğe seçili; tek dosya seçin", len(yollar))
	}
	b, err := os.Stat(yollar[0])
	switch {
	case err != nil:
		return protokol.FirlatIcerik{}, errors.New("seçili dosya okunamadı")
	case b.IsDir():
		return protokol.FirlatIcerik{}, errors.New("klasör gönderilmez; tek dosya seçin")
	case !b.Mode().IsRegular():
		return protokol.FirlatIcerik{}, errors.New("seçili öğe düzenli bir dosya değil")
	case b.Size() > protokol.FirlatEnCokDosya:
		return protokol.FirlatIcerik{}, errors.New("dosya çok büyük (en çok 2 GiB)")
	}
	return protokol.FirlatIcerik{Tur: protokol.FirlatDosya, Yol: yollar[0]}, nil
}

// panoIcerigi, pano metninden icerigi kurar: tek satir http/https adres
// baglantidir, gerisi metin.
func panoIcerigi(m string) (protokol.FirlatIcerik, error) {
	k := strings.TrimSpace(m)
	if k == "" {
		return protokol.FirlatIcerik{}, errors.New("gönderilecek bir şey yok: pano boş ve Dosya Gezgini'nde seçili dosya yok")
	}
	if !strings.ContainsAny(k, " \t\r\n") && protokol.AdresDenetle(k) == nil {
		return protokol.FirlatIcerik{Tur: protokol.FirlatBaglanti, Baglanti: k}, nil
	}
	if len(m) > protokol.FirlatEnCokMetin {
		return protokol.FirlatIcerik{}, fmt.Errorf("pano metni çok uzun (en çok %d KiB)", protokol.FirlatEnCokMetin>>10)
	}
	return protokol.FirlatIcerik{Tur: protokol.FirlatMetin, Metin: m}, nil
}

// gezginSinifi, pencere sinifinin Dosya Gezgini oldugunu soyler.
func gezginSinifi(s string) bool { return s == "CabinetWClass" || s == "ExploreWClass" }

// gezginBetigi, verilen pencere tutamacina ait Gezgin penceresinin (her
// sekmenin) secili ogelerini yazar: sekme basina "#S" satiri, ardindan her
// yol UTF-8 base64 (kodlama tuzagi yok). Yalniz okur.
const gezginBetigi = `$ErrorActionPreference='Stop'; $h=[int64]%d; $sh=New-Object -ComObject Shell.Application; ` +
	`foreach($w in @($sh.Windows())){ try { if([int64]$w.HWND -eq $h){ $l=@($w.Document.SelectedItems()); if($l.Count -gt 0){ '#S'; ` +
	`foreach($i in $l){ [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes([string]$i.Path)) } } } } catch {} }`

// gezginSecimi, Gezgin penceresinin secili ogelerinin yollaridir. Windows 11
// sekmelerinde her sekme ayni tutamaci paylasir: yalniz bir sekmede secim
// varsa o kullanilir, birden coksa belirsizdir.
func gezginSecimi(ctx context.Context, tutamac string) ([]string, error) {
	h, err := strconv.ParseUint(strings.TrimPrefix(strings.ToLower(tutamac), "0x"), 16, 64)
	if err != nil || h == 0 {
		return nil, errors.New("pencere tutamacı geçersiz")
	}
	ctx, iptal := context.WithTimeout(ctx, 8*time.Second)
	defer iptal()
	c := exec.CommandContext(ctx, "powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", fmt.Sprintf(gezginBetigi, h))
	c.SysProcAttr = &syscall.SysProcAttr{HideWindow: true, CreationFlags: windows.CREATE_NO_WINDOW}
	out, err := c.Output()
	if err != nil {
		return nil, fmt.Errorf("PowerShell: %v", err)
	}
	return gezginCiktisi(string(out))
}

// gezginCiktisi, betigin ciktisini cozer.
func gezginCiktisi(out string) ([]string, error) {
	var sekmeler [][]string
	for _, s := range strings.Split(out, "\n") {
		s = strings.TrimSpace(s)
		switch {
		case s == "":
		case s == "#S":
			sekmeler = append(sekmeler, nil)
		case len(sekmeler) > 0:
			ham, err := base64.StdEncoding.DecodeString(s)
			if err != nil {
				return nil, errors.New("Gezgin yolu çözülemedi")
			}
			sekmeler[len(sekmeler)-1] = append(sekmeler[len(sekmeler)-1], string(ham))
		}
	}
	switch len(sekmeler) {
	case 0:
		return nil, nil
	case 1:
		return sekmeler[0], nil
	}
	return nil, errors.New("birden çok Gezgin sekmesinde seçim var; yalnız birinde seçin")
}

// bildirimYurut, alicida gorunur bildirim gorevidir (protokol.TurBildirim):
// tepsi simgesinden sessiz balon. Yalniz merkezin firlatma isi gonderir.
func bildirimYurut(_ context.Context, ham json.RawMessage, cikti istemci.CiktiYaz) (int, string, any) {
	var a protokol.BildirimArg
	if err := json.Unmarshal(ham, &a); err != nil {
		return -1, protokol.HataGecersizArg, nil
	}
	if err := protokol.BildirimDenetle(a); err != nil {
		cikti(protokol.AkisErr, err.Error()+"\n")
		return -1, protokol.HataGecersizArg, nil
	}
	baslik := a.Baslik
	if strings.TrimSpace(baslik) == "" {
		baslik = "Maestro"
	}
	if err := tepsi.Bildir(baslik, a.Metin); err != nil {
		cikti(protokol.AkisErr, "bildirim gösterilemedi: "+err.Error()+"\n")
		return -1, protokol.HataIcHata, nil
	}
	return 0, "", nil
}
