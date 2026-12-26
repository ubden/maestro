//go:build windows

package sinama

import (
	"encoding/json"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/ubden/maestro/ajan/kumanda"
	"github.com/ubden/maestro/ajan/oturum"
	"github.com/ubden/maestro/ajan/servis"
	"github.com/ubden/maestro/protokol"
)

// kumandaYardimciKancasi, servis sinamasinin oturum parcasinda (bu sinama
// ikilisi "oturum-yardimcisi" kipinde) kumandayi sahte arkayla kurar;
// MAESTRO_SINAMA_KUMANDA dosyasina her verilecek girdiyi yazar.
var kumandaYardimciKancasi func(oturum.KumandaBaglami) *oturum.KumandaKancalari

func init() {
	kumandaYardimciKancasi = func(b oturum.KumandaBaglami) *oturum.KumandaKancalari {
		s := kumanda.YeniSahte()
		s.KayitDosyasi = os.Getenv("MAESTRO_SINAMA_KUMANDA")
		km := kumanda.Yeni(kumanda.Ayar{Arka: s, Gunluk: b.Gunluk})
		return &oturum.KumandaKancalari{Gorevler: km.IstemciGorevleri(), Bitince: km.Kapat}
	}
}

// TestGirdiServisBorusuUzerinden: servis (onplan) Asama 9 gorevlerini oturum
// parcasina aktarir, parcanin yeteneklerini merkeze bildirir; yazilan metin
// servis ve merkez gunlugune girmez.
func TestGirdiServisBorusuUzerinden(t *testing.T) {
	o := yeniOrtam(t)
	a := o.ajanKaydet("Servis Girdi PC", "")
	kayit := filepath.Join(t.TempDir(), "kumanda.txt")
	cs := servisBaslat(t, a, func(ay *servis.Ayar) {
		eski := ay.YardimciKomutu
		ay.YardimciKomutu = func(onek string) *exec.Cmd {
			c := eski(onek)
			c.Env = append(c.Env, "MAESTRO_SINAMA_KUMANDA="+kayit)
			return c
		}
	})
	id := a.kimlik.AjanID
	o.cevrimiciBekle(id, true)
	cs.parcaBekle(t, 0)
	bekle(t, 15*time.Second, "parçanın Aşama 9 yetenekleri merkeze bildirilmedi", func() bool {
		b := o.ajanBul(id).Bilgi
		return yetenekBildiriyor(b, protokol.YetenekEkran) && yetenekBildiriyor(b, protokol.YetenekGirdi) &&
			yetenekBildiriyor(b, protokol.YetenekPencere) && yetenekBildiriyor(b, protokol.YetenekKisayol)
	})

	gizli := "Servisten Geçen Şifre İğÜ 🔐"
	kod, out, errc := o.komut("klavye", id, "yaz", "--", gizli)
	if kod != 0 {
		t.Fatalf("klavye yaz: %d %q %q\nservis:\n%s", kod, out, errc, cs.gunluk.String())
	}
	var kayitlar []string
	bekle(t, 5*time.Second, "parça girdiyi kaydetmedi", func() bool {
		ham, _ := os.ReadFile(kayit)
		kayitlar = strings.Split(strings.TrimSpace(string(ham)), "\n")
		return kumanda.Yazilan(kayitlar) == gizli
	})
	for ad, m := range map[string]string{"servis günlüğü": cs.gunluk.String(), "merkez günlüğü": o.merkezGunluk.String(), "merkez görev kayıtları": o.gorevDosyalari()} {
		if strings.Contains(m, "Şifre") || strings.Contains(m, "Servisten Geçen") {
			t.Fatalf("%s yazılan metni içeriyor", ad)
		}
	}

	// Ekran goruntusu (S3 yok: satir ici) ve kisayol ayni yoldan.
	dizin := t.TempDir()
	kod, out, errc = o.komut("ekran", id, "--olcek", "0.03", "-o", dizin+string(filepath.Separator), "--json")
	var e protokol.EkranSonuc
	if kod != 0 || json.Unmarshal([]byte(out), &e) != nil || !e.SatirIci || e.Yol == "" {
		t.Fatalf("ekran: %d %q %q", kod, out, errc)
	}
	if ham, err := os.ReadFile(e.Yol); err != nil || ozet(ham) != e.Sha256 {
		t.Fatalf("ekran dosyası: %v", err)
	}
	kod, out, _ = o.komut("kisayol", id, "medya_oynat_duraklat")
	if kod != 0 || !strings.Contains(out, "(tus)") {
		t.Fatalf("kısayol: %d %q", kod, out)
	}
	bekle(t, 5*time.Second, "medya tuşu kaydı yok", func() bool {
		ham, _ := os.ReadFile(kayit)
		return strings.Contains(string(ham), "klavye vkB3/22e↓")
	})
}
