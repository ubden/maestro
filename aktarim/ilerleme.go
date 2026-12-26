package aktarim

import (
	"fmt"
	"sync"
	"time"
)

// Ilerleme, aktarimin ilerlemesini en cok saniyede bir satirla bildirir:
// "[yukleme] %42 12.3/29.0 MB". Bitir son durumu her zaman yazar.
type Ilerleme struct {
	etiket string
	gonder func(satir string)
	simdi  func() time.Time
	aralik time.Duration

	mu     sync.Mutex
	toplam int64
	tamam  int64
	son    time.Time
	bitti  bool
}

// YeniIlerleme, ilerleme bildiricisi kurar. toplam bilinmiyorsa 0 ya da eksi
// verilir. gonder nil ise hicbir sey yazilmaz.
func YeniIlerleme(etiket string, toplam int64, gonder func(string)) *Ilerleme {
	return YeniIlerlemeSaatli(etiket, toplam, gonder, time.Now)
}

// YeniIlerlemeSaatli, sinamada saat kaynagi verilebilen surumudur.
func YeniIlerlemeSaatli(etiket string, toplam int64, gonder func(string), simdi func() time.Time) *Ilerleme {
	return &Ilerleme{etiket: etiket, gonder: gonder, simdi: simdi, aralik: time.Second, toplam: toplam, son: simdi()}
}

// Toplam, toplam boyutu sonradan bildirir (ornegin Content-Length gelince).
func (i *Ilerleme) Toplam(toplam int64) {
	if i == nil {
		return
	}
	i.mu.Lock()
	if i.toplam <= 0 {
		i.toplam = toplam
	}
	i.mu.Unlock()
}

// Ayarla, o ana dek aktarilan bayt sayisini bildirir; son satirdan beri bir
// saniye gectiyse yeni satir yazar.
func (i *Ilerleme) Ayarla(tamam int64) {
	if i == nil {
		return
	}
	i.mu.Lock()
	defer i.mu.Unlock()
	i.tamam = tamam
	if i.bitti || i.gonder == nil {
		return
	}
	if simdi := i.simdi(); simdi.Sub(i.son) >= i.aralik {
		i.son = simdi
		i.gonder(Bicimle(i.etiket, i.tamam, i.toplam))
	}
}

// Bitir, son durumu (bir kez) yazar.
func (i *Ilerleme) Bitir() {
	if i == nil {
		return
	}
	i.mu.Lock()
	defer i.mu.Unlock()
	if i.bitti || i.gonder == nil {
		i.bitti = true
		return
	}
	i.bitti = true
	i.gonder(Bicimle(i.etiket, i.tamam, i.toplam))
}

// Bicimle, ilerleme satirini kurar. Birim toplamin buyuklugune gore secilir
// (B, KB, MB, GB; 1024 tabanli).
func Bicimle(etiket string, tamam, toplam int64) string {
	if toplam <= 0 {
		return fmt.Sprintf("[%s] %s\n", etiket, BoyutYaz(tamam))
	}
	yuzde := int(tamam * 100 / toplam)
	if yuzde > 100 {
		yuzde = 100
	}
	birim, bolen := birimSec(toplam)
	if birim == "B" {
		return fmt.Sprintf("[%s] %%%d %d/%d B\n", etiket, yuzde, tamam, toplam)
	}
	return fmt.Sprintf("[%s] %%%d %.1f/%.1f %s\n", etiket, yuzde, float64(tamam)/bolen, float64(toplam)/bolen, birim)
}

// BoyutYaz, bayt sayisini okunur bicimde yazar ("12.3 MB").
func BoyutYaz(n int64) string {
	birim, bolen := birimSec(n)
	if birim == "B" {
		return fmt.Sprintf("%d B", n)
	}
	return fmt.Sprintf("%.1f %s", float64(n)/bolen, birim)
}

func birimSec(n int64) (string, float64) {
	switch {
	case n >= 1<<30:
		return "GB", 1 << 30
	case n >= 1<<20:
		return "MB", 1 << 20
	case n >= 1<<10:
		return "KB", 1 << 10
	}
	return "B", 1
}
