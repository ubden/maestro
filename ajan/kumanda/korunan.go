package kumanda

import (
	"net/url"
	"path/filepath"
	"strings"

	"github.com/ubden/maestro/protokol"
)

// Korunan pencereler (0.7.11): fare ve klavye gorevleri kartsizdir; Maestro kendi onay kartini tiklayarak ya da Enter'a
// basarak onaylayamasin. Maestro'nun onay yuzeyleri:
//
//   - masa penceresi (ajan/masa, sinif MasaSinifi): onay karti ve Onayla/Reddet dugmeleri; tiklama bolgesi yalniz kart
//     gorunurken acik oldugu icin (WindowFromPoint bolgeyi gozetir) noktadaki pencere masa ise orasi karttir;
//   - konsol sekmesi: tarayicida (ya da yuklu uygulama penceresinde) sayfa basligi "Maestro" (gizliyken "● Maestro: yeni
//     yanit"), adres basliga yazilmaz. Basliginda merkezin konagi gecen her pencere de korunur (MerkezAyarla).
//
// fare: on plan penceresi ya da girdinin gidecegi noktadaki pencere korunansa; klavye: on plan penceresi korunansa (ve
// yazarken on plana korunan pencere gelirse) gorev korunan_pencere ile reddedilir. Pencere okunamazsa ne oldugu
// bilinmez, gorev ic_hata ile reddedilir. Bu denetim yalniz Maestro'nun gorevlerini kapsar; baska bir programin yapay
// girdisini masa penceresinde kalkan durdurur (ajan/masa kalkan), tarayicidaki konsolda durduran bir sey yoktur
// (MASA-TASARIM.md "Kalkanın sınırı").

// MasaSinifi, masa penceresinin Win32 sinif adidir (ajan/masa pencere_windows.go sinifAdi ile ayni).
const MasaSinifi = "MaestroMasaPenceresi"

// tarayicilar, konsolun acilabildigi tarayici ve uygulama surecleri (imaj adi, kucuk harf).
var tarayicilar = map[string]bool{
	"chrome.exe": true, "msedge.exe": true, "firefox.exe": true, "brave.exe": true, "opera.exe": true, "opera_gx.exe": true,
	"vivaldi.exe": true, "chromium.exe": true, "iexplore.exe": true, "arc.exe": true, "librewolf.exe": true,
	"waterfox.exe": true, "thorium.exe": true, "browser.exe": true, "msedgewebview2.exe": true,
}

// MerkezAyarla, ajanin merkez adresini verir: basliginda bu konak gecen pencere konsol sayilir. Tek parcali ad (ornek
// "pi") baska basliklarda da gececeginden kullanilmaz; "Maestro" basligi kurali yine gecerlidir.
func (k *Kumanda) MerkezAyarla(adres string) {
	u, err := url.Parse(adres)
	if err != nil {
		return
	}
	konak := strings.ToLower(u.Hostname())
	if !strings.Contains(konak, ".") {
		konak = ""
	}
	k.mu.Lock()
	k.konak = konak
	k.mu.Unlock()
}

// KorunanPencere, pencerenin Maestro'nun onay yuzeyi olup olmadigini ve hangisi oldugunu soyler. konak, konsolun
// konagidir (kucuk harf; bos olabilir).
func KorunanPencere(p *protokol.PencereBilgisi, konak string) (bool, string) {
	if p == nil {
		return false, ""
	}
	if p.Sinif == MasaSinifi {
		return true, "masa penceresi"
	}
	baslik := strings.ToLower(strings.TrimSpace(p.Baslik))
	if konak != "" && strings.Contains(baslik, konak) {
		return true, "Maestro konsolu (" + konak + ")"
	}
	surec := strings.ToLower(filepath.Base(strings.ReplaceAll(p.Surec, "\\", "/")))
	if tarayicilar[surec] && konsolBasligi(baslik) {
		return true, "Maestro konsolu (tarayıcı sekmesi)"
	}
	return false, ""
}

// konsolBasligi: "maestro", "maestro - google chrome", "maestro ve 2 sayfa daha - microsoft edge", "● maestro: yeni yanit".
func konsolBasligi(b string) bool {
	b = strings.TrimSpace(strings.TrimPrefix(b, "●"))
	if !strings.HasPrefix(b, "maestro") {
		return false
	}
	kalan := b[len("maestro"):]
	return kalan == "" || strings.ContainsRune(" :-–—|·", []rune(kalan)[0])
}

// korunanDenetle, pencere (nil olabilir) korunansa korunan_pencere hatasi doner; ne, hatada pencerenin tarifidir.
func (k *Kumanda) korunanDenetle(p *protokol.PencereBilgisi, ne string) *hata {
	k.mu.Lock()
	konak := k.konak
	k.mu.Unlock()
	if var_, neden := KorunanPencere(p, konak); var_ {
		return hataYap(protokol.HataKorunanPencere, "%s Maestro'nun onay yüzeyi (%s): fare ve klavye görevleri oraya girdi vermez", ne, neden)
	}
	return nil
}

// pencereBilgisi, pencereyi okur; okuma hata verirse (pencere tam o sirada kapanmistir) bir kez daha bakar.
func pencereBilgisi(oku func() (*protokol.PencereBilgisi, error)) (*protokol.PencereBilgisi, error) {
	p, err := oku()
	if err != nil {
		p, err = oku()
	}
	return p, err
}

func okunamadiHatasi(ne string, err error) *hata {
	return hataYap(protokol.HataIcHata, "%s okunamadı, onay yüzeyi olup olmadığı bilinmiyor; girdi verilmedi: %v", ne, err)
}

// onPlanDenetle, on plan penceresini (yoksa nil) okur; pencere korunansa ya da okunamadiysa hata da doner.
func (k *Kumanda) onPlanDenetle(mon []protokol.Monitor) (*protokol.PencereBilgisi, *hata) {
	const ne = "ön plandaki pencere"
	on, err := pencereBilgisi(func() (*protokol.PencereBilgisi, error) { return k.a.Arka.OnPlan(mon) })
	if err != nil {
		return nil, okunamadiHatasi(ne, err)
	}
	return on, k.korunanDenetle(on, ne)
}
