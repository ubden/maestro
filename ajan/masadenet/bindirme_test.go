package masadenet

import (
	"testing"

	"github.com/ubden/maestro/protokol"
)

// TestElMikrofonu (bindirme): kamera acikken el isaretinin
// mikrofon istegi sayfaya masa_mik olarak gider; pencere ya da kamera kapaliyken
// yok sayilir. Sayfanin masa_isaret'i (mik, mik_el) kamera oturumuna
// (rozet) iletilir; kamera acilinca bilinen durum hemen verilir. El etkinligi
// yalniz pencere ve kamera acikken sayfaya gider. Alkis dinleyicisi hic
// durmaz (mikrofon el ile kapaliyken de).
func TestElMikrofonu(t *testing.T) {
	c := acikPencere(t, true)
	// Kamera kapali: el istegi yok sayilir (gunluk), etkinlik hic.
	if g := eylemYazi(c.isle(oElMik{acik: false, neden: "el"})); g != "gunluk" {
		t.Fatalf("kamera kapalıyken: %q", g)
	}
	if g := eylemYazi(c.isle(oElEtkinlik{})); g != "" {
		t.Fatalf("kamera kapalıyken etkinlik: %q", g)
	}
	// Sayfa mikrofonu bildirir (kamera kapali: el oturumuna bir sey gitmez).
	if g := eylemYazi(c.isle(oSayfaMik{mik: true})); g != "" {
		t.Fatalf("kamera kapalıyken mik: %q", g)
	}
	yap(&c, oSayfaKamera{ac: true})
	l := c.isle(oKameraSonucu{})
	if g := eylemYazi(l); g != "sayfa(masa_kamera_durum),kameraMik(true,false)" {
		t.Fatalf("kamera açılınca bilinen mikrofon el oturumuna: %q", g)
	}
	// Basparmak asagi: sayfaya masa_mik {acik:false}.
	l = c.isle(oElMik{acik: false, neden: "el"})
	if g := eylemYazi(l); g != "sayfa(masa_mik),gunluk" {
		t.Fatalf("el ile kapat: %q", g)
	}
	if v := l[0].(eSayfaGonder).veri.(map[string]any); v["acik"] != false || v["neden"] != "el" {
		t.Fatalf("masa_mik verisi: %v", v)
	}
	// Sayfa uyguladi: mik kapali, el ile. Ayni bildirim yinelenince gonderilmez.
	if g := eylemYazi(c.isle(oSayfaMik{mik: false, el: true})); g != "kameraMik(false,true)" {
		t.Fatalf("sayfa bildirimi: %q", g)
	}
	if g := eylemYazi(c.isle(oSayfaMik{mik: false, el: true})); g != "" {
		t.Fatalf("aynı durum yinelendi: %q", g)
	}
	// Alkis dinleyicisi mikrofon el ile kapaliyken de calisir; gorunum mikrofonu acik sayar (dinleyici).
	if g := c.gorunum(); !g.Dinliyor || !g.Mikrofon {
		t.Fatalf("alkış dinleyicisi durmamalı: %+v", g)
	}
	// El etkinligi sayfaya.
	if g := eylemYazi(c.isle(oElEtkinlik{})); g != "sayfa(masa_etkinlik)" {
		t.Fatalf("etkinlik: %q", g)
	}
	// Basparmak yukari.
	if g := eylemYazi(c.isle(oElMik{acik: true, neden: "el"})); g != "sayfa(masa_mik),gunluk" {
		t.Fatalf("el ile aç: %q", g)
	}
	// Kamera kapaninca el istegi yine yok sayilir.
	yap(&c, oSayfaKamera{ac: false})
	if g := eylemYazi(c.isle(oElMik{acik: false})); g != "gunluk" {
		t.Fatalf("kamera kapandıktan sonra: %q", g)
	}
}

// TestDenetleyiciElMikrofonu: denetleyici uzerinden el isareti → sayfaya
// masa_mik; sayfanin masa_isaret'i (mik_el) → kamera oturumuna MasaMikrofonu;
// el etkinligi → masa_etkinlik.
func TestDenetleyiciElMikrofonu(t *testing.T) {
	d, dn := baslatSahte(t, func(d *sahteDunya, a *Ayar) { a.Kamera = d.kameraKurucu })
	dn.ServisDurumu(ServisBilgisi{Bagli: true, MerkezBagli: true, Ajan: "aj_000000000001"})
	kipBekle(t, dn, protokol.MasaDurumDinliyor)
	dn.Alkis()
	kosulBekle(t, "pencere", func() bool { return d.oku(func(d *sahteDunya) bool { return d.goster == 1 }) })
	p := d.sonPencere()
	p.sayfa("masa_isaret", map[string]any{"mik": true, "kamera": false, "el": false})
	p.sayfa("masa_kamera", map[string]any{"ac": true})
	kosulBekle(t, "kamera açık", func() bool { return d.sayfayaVar(`"durum":"acik"`) })
	d.mu.Lock()
	k := d.sonKamera
	d.mu.Unlock()
	kosulBekle(t, "açılışta bilinen mikrofon", func() bool {
		return d.oku(func(*sahteDunya) bool { return len(k.mik) == 1 && k.mik[0] == "true/false" })
	})
	if err := dn.ElMikrofon(false, "el"); err != nil {
		t.Fatal(err)
	}
	kosulBekle(t, "sayfaya masa_mik", func() bool { return d.sayfayaVar(`masa_mik {"acik":false,"neden":"el"}`) })
	p.sayfa("masa_isaret", map[string]any{"mik": false, "kamera": true, "el": true, "mik_el": true})
	kosulBekle(t, "el oturumuna kapalı (el)", func() bool {
		return d.oku(func(*sahteDunya) bool { return len(k.mik) == 2 && k.mik[1] == "false/true" })
	})
	dn.ElEtkinlik()
	kosulBekle(t, "etkinlik", func() bool { return d.sayfayaVar(`masa_etkinlik {"kaynak":"el"}`) })
	// Alkis dinleyicisi mikrofon el ile kapaliyken de calisir.
	if g := dn.Durum(); !g.Dinliyor {
		t.Fatalf("dinleyici durmamalı: %+v", g)
	}
}
