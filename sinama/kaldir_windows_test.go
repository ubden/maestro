//go:build windows

package sinama

import (
	"encoding/json"
	"io"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/ubden/maestro/ajan/kaldirma"
	"github.com/ubden/maestro/ajan/servis"
	"github.com/ubden/maestro/protokol"
	"github.com/ubden/maestro/sunucu/merkez"
)

// "Kaldir ve iptal et" (2026-12-11) uctan uca: gercek merkez + onplan
// servisi (ayni surecte). Merkez kodu uretir ve kimseye gostermeden ajana
// iletir; servis kodu dogrular, "kaldirildi" vedasiyla durur, dosyalarini
// silecek yardimciyi (burada plan yakalanir; gercek yardimci
// ajan/kaldirma sinamasinda) baslatir; merkez kimligi iptal eder.
func TestKendiniKaldirOnplanUctanUca(t *testing.T) {
	o := yeniOrtam(t, func(a *merkez.Ayar) { a.KopmaSuresi = 1500 * time.Millisecond })
	olaylar := o.olaylariTopla(t)
	a := o.ajanKaydet("Kaldirilacak PC", "")
	var (
		mu    sync.Mutex
		plan  *kaldirma.Plan
		pidim int
	)
	cs := servisBaslat(t, a, func(ay *servis.Ayar) {
		ay.Temizlik = func(pid int, p kaldirma.Plan) error {
			mu.Lock()
			defer mu.Unlock()
			plan, pidim = &p, pid
			return nil
		}
	})
	id := a.kimlik.AjanID
	o.cevrimiciBekle(id, true)
	pid, _ := cs.parcaBekle(t, 0)
	bekle(t, 10*time.Second, "kendini_kaldir yetenegi merkeze gitmedi", func() bool {
		return yetenekVar(o.ajanBul(id).Bilgi, protokol.YetenekKendiniKaldir)
	})

	yanit := o.yerel("POST", "/yerel/kendini-kaldir", protokol.KendiniKaldirIstegi{Ajan: "kaldirilacak pc"})
	govde, _ := io.ReadAll(yanit.Body)
	yanit.Body.Close()
	var y protokol.KendiniKaldirYaniti
	if yanit.StatusCode != 200 || json.Unmarshal(govde, &y) != nil || !y.Ok || !y.Iptal || !y.Ayrildi || y.ID != id {
		t.Fatalf("kaldir: %d %s", yanit.StatusCode, govde)
	}
	select {
	case err := <-cs.bitti:
		if err != nil {
			t.Fatalf("servis hatayla durdu: %v", err)
		}
	case <-time.After(20 * time.Second):
		t.Fatal("servis durmadi")
	}
	if d := o.ajanBul(id); d.Durum != protokol.DurumIptal || d.Cevrimici {
		t.Fatalf("kimlik iptal edilmeli: %#v", d)
	}
	bekle(t, 5*time.Second, "veda ve kaldirildi olaylari gelmedi", func() bool {
		v, k := olaylar.bul(protokol.OlayVeda, id), olaylar.bul(protokol.OlayKaldirildi, id)
		return v != nil && v.Neden == protokol.VedaKaldirildi && k != nil && k.Neden == protokol.KaldirmaAyrildi && olaylar.bul(protokol.OlayIptalEdildi, id) != nil
	})
	bekle(t, 10*time.Second, "oturum parcasi kapanmadi", func() bool { return !surecYasiyor(int(pid)) })
	// Onplan: yalniz veri klasoru silinir (gelistirme ikilisine ve kullanici
	// klasorlerine dokunulmaz); yardimci servis surecinin cikmasini bekler.
	mu.Lock()
	p, pp := plan, pidim
	mu.Unlock()
	if p == nil || len(p.Dosyalar) != 0 || len(p.BossaSil) != 0 || len(p.Dizinler) != 1 || p.Dizinler[0] != a.dizin || pp <= 0 {
		t.Fatalf("temizlik plani: %#v pid %d", p, pp)
	}
	if !strings.Contains(cs.gunluk.String(), "kaldırma kodu doğrulandı") || !strings.Contains(cs.gunluk.String(), "önplan kipi: servis kaydı silinmedi") {
		t.Fatalf("servis gunlugu:\n%s", cs.gunluk.String())
	}
	// Kod (merkezin bellegindeki 8 harf) hicbir gunlukte ve gorev kaydinda
	// yok: kod bilinmedigi icin "kod" alaninin hicbir yerde gecmedigi ve ajana
	// giden kendini_kaldir argumaninin gorev dosyasina yazilmadigi sinanir.
	for ad, metin := range map[string]string{"merkez günlüğü": o.merkezGunluk.String(), "servis günlüğü": cs.gunluk.String(), "görev dosyaları": o.gorevDosyalari()} {
		if strings.Contains(metin, `"kod":"`) || strings.Contains(metin, "veriyi_koru") {
			t.Fatalf("%s kaldirma argumanini iceriyor", ad)
		}
	}
	if !strings.Contains(o.gorevDosyalari(), protokol.TurKendiniKaldir) {
		t.Fatal("kendini_kaldir gorevi kaydedilmeli (argumansiz)")
	}
	// Iptal edilen ajan icin beklenmedik kopus olayi yok.
	time.Sleep(2500 * time.Millisecond)
	if b := olaylar.bul(protokol.OlayBeklenmedikKoptu, id); b != nil {
		t.Fatalf("kaldirilan ajan icin beklenmedik kopus olmamali: %#v", b)
	}
}
