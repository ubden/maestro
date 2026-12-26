package istemci

import (
	"testing"

	"github.com/ubden/maestro/protokol"
)

func tvBildiriyor(b protokol.Bilgi) bool {
	tv, parcali := false, false
	for _, y := range b.Yetenekler {
		tv = tv || y == protokol.YetenekTv
		parcali = parcali || y == protokol.YetenekTvParcali
	}
	return tv || parcali
}

func TestTvParcaliYetenegi(t *testing.T) {
	t.Setenv("MAESTRO_TV_KAPALI", "")
	i := Yeni(Ayar{VeriDizini: t.TempDir()})
	var l []string
	for _, y := range i.bilgi().Yetenekler {
		if y == protokol.YetenekTv || y == protokol.YetenekTvParcali {
			l = append(l, y)
		}
	}
	if len(l) != 2 {
		t.Fatalf("tv ve tv_parcali birlikte bildirilmeli: %v", l)
	}
}

func TestTvYetenegi(t *testing.T) {
	d := t.TempDir()
	t.Setenv("MAESTRO_TV_KAPALI", "")
	if i := Yeni(Ayar{VeriDizini: d}); !tvBildiriyor(i.bilgi()) || !i.Destekler(protokol.TurTv) {
		t.Fatal("veri klasörü olan ajan tv bildirmeli ve yürütmeli")
	}
	for ad, a := range map[string]Ayar{
		"kapalı":         {VeriDizini: d, TvKapali: true},
		"oturum parçası": {VeriDizini: d, OturumIsleri: true},
		"veri yok":       {},
	} {
		if i := Yeni(a); tvBildiriyor(i.bilgi()) || i.Destekler(protokol.TurTv) {
			t.Fatalf("%s: tv bildirilmemeli", ad)
		}
	}
	t.Setenv("MAESTRO_TV_KAPALI", "1")
	if i := Yeni(Ayar{VeriDizini: d}); tvBildiriyor(i.bilgi()) || i.Destekler(protokol.TurTv) {
		t.Fatal("MAESTRO_TV_KAPALI=1 kapatmalı")
	}
}
