package merkez

import (
	"bytes"
	"context"
	"encoding/json"
	"io"
	"log"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/ubden/maestro/protokol"
)

// izinVer, ajanin izinlerini yerel API ile tumden ayarlar (sinama yardimcisi).
func izinVer(t *testing.T, m *Merkez, id string, iz protokol.AjanIzinleri) protokol.IzinYaniti {
	t.Helper()
	w := istekYap(m, "POST", "/yerel/ajan/"+id+"/izin", protokol.IzinIstegi{Masa: &iz.Masa, Dinleme: &iz.Dinleme, El: &iz.El, Kaynak: "sinama"}, m.yerelBaslik(), "")
	if w.Code != 200 {
		t.Fatalf("izin verilemedi: %d %s", w.Code, w.Body)
	}
	var y protokol.IzinYaniti
	if err := json.Unmarshal(w.Body.Bytes(), &y); err != nil {
		t.Fatal(err)
	}
	return y
}

func ptr(b bool) *bool { return &b }

// izinBekle, ajana gelen sonraki izinler cercevesini bekler.
func (s *masaAjani) izinBekle(t *testing.T) protokol.AjanIzinleri {
	t.Helper()
	select {
	case iz := <-s.izinler:
		return iz.AjanIzinleri
	case <-time.After(5 * time.Second):
		t.Fatal("izinler cercevesi gelmedi")
	}
	return protokol.AjanIzinleri{}
}

// TestIzinGecisiEskiDosya: izinler alani olmayan (eski) ajanlar.json'da
// mevcut ajanlar hepsi acik okunur ve dosya bir kez yeniden yazilir; yeni
// kayit hepsi kapali baslar.
func TestIzinGecisiEskiDosya(t *testing.T) {
	dizin := t.TempDir()
	eski := `{"varsayilan":"aj_000000000001","ajanlar":[
 {"id":"aj_000000000001","ad":"Ana PC","belirtec_ozet":"x","durum":"etkin","olusturma":"2026-11-01T00:00:00Z","bilgi":{"os":"windows","arch":"amd64","host":"A","kullanici":"u","yetenekler":[],"ag":[]},"surum":"0.7.13"},
 {"id":"aj_000000000002","ad":"SENSEI","belirtec_ozet":"y","durum":"etkin","olusturma":"2026-11-01T00:00:00Z","bilgi":{"os":"linux","arch":"arm64","host":"S","kullanici":"u","yetenekler":[],"ag":[]}}]}`
	if err := os.WriteFile(filepath.Join(dizin, "ajanlar.json"), []byte(eski), 0o600); err != nil {
		t.Fatal(err)
	}
	m, err := Yeni(Ayar{VeriDizini: dizin, Surum: "sinama", Gunluk: log.New(io.Discard, "", 0)})
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(m.Kapat)
	for _, id := range []string{"aj_000000000001", "aj_000000000002"} {
		if k := m.depo.bul(id); k == nil || k.Izinler == nil || *k.Izinler != protokol.TumuAcik() {
			t.Fatalf("%s: gecis hepsi acik olmali: %#v", id, k)
		}
	}
	ham, _ := os.ReadFile(filepath.Join(dizin, "ajanlar.json"))
	if strings.Count(string(ham), `"izinler"`) != 2 || !strings.Contains(string(ham), `"belirtec_ozet": "x"`) {
		t.Fatalf("gecis diske yazilmali (oteki alanlar korunarak): %s", ham)
	}
	// Yerel listede ve tek ajan ucunda izinler gorunur.
	var liste []protokol.AjanOzeti
	json.Unmarshal(istekYap(m, "GET", "/yerel/ajanlar", nil, m.yerelBaslik(), "").Body.Bytes(), &liste)
	if len(liste) != 2 || liste[0].Izinler == nil || *liste[0].Izinler != protokol.TumuAcik() {
		t.Fatalf("liste izinleri: %#v", liste)
	}
	// Yeni eklenen ajan: hepsi kapali.
	y := kaydet(t, m, "Yeni PC", "")
	if k := m.depo.bul(y.AjanID); k == nil || k.Izinler == nil || *k.Izinler != protokol.TumuKapali() {
		t.Fatalf("yeni ajan hepsi kapali baslamali: %#v", k)
	}
	// Ikinci acilista dosyada alan var: yeniden yazim yok, degerler ayni.
	m.Kapat()
	m2, err := Yeni(Ayar{VeriDizini: dizin, Surum: "sinama", Gunluk: log.New(io.Discard, "", 0)})
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(m2.Kapat)
	if k := m2.depo.bul(y.AjanID); *k.Izinler != protokol.TumuKapali() {
		t.Fatalf("yeni ajanin izinleri kalici olmali: %#v", k.Izinler)
	}
}

// TestIzinUcu: dogrulama, kismi degisim, ad cozumu, gunluk ve olay.
func TestIzinUcu(t *testing.T) {
	var g guvenliYazici
	m := sinamaMerkezi(t, func(a *Ayar) { a.Gunluk = log.New(&g, "", 0) })
	a := kaydet(t, m, "Ana PC", "")
	baslik := m.yerelBaslik()
	for _, d := range []struct {
		ad    string
		govde any
		kod   int
	}{
		{"bos istek", protokol.IzinIstegi{}, 400},
		{"bozuk govde", "x", 400},
		{"bilinmeyen ajan", protokol.IzinIstegi{Masa: ptr(true)}, 404},
	} {
		yol := "/yerel/ajan/" + a.AjanID + "/izin"
		if d.ad == "bilinmeyen ajan" {
			yol = "/yerel/ajan/aj_ffffffffffff/izin"
		}
		if w := istekYap(m, "POST", yol, d.govde, baslik, ""); w.Code != d.kod {
			t.Errorf("%s: %d beklenirdi, %d %s", d.ad, d.kod, w.Code, w.Body)
		}
	}
	if w := istekYap(m, "POST", "/yerel/ajan/"+a.AjanID+"/izin", protokol.IzinIstegi{Masa: ptr(true)}, nil, ""); w.Code != 401 {
		t.Fatalf("anahtarsiz istek 401 almali: %d", w.Code)
	}
	// Kismi degisim, adla cozum.
	w := istekYap(m, "POST", "/yerel/ajan/ana%20pc/izin", protokol.IzinIstegi{Masa: ptr(true), Kaynak: "konsol:sahip@ornek.com\nsahte"}, baslik, "")
	var y protokol.IzinYaniti
	json.Unmarshal(w.Body.Bytes(), &y)
	if w.Code != 200 || !y.Ok || !y.Degisti || y.Iletildi || y.Izinler != (protokol.AjanIzinleri{Masa: true}) || y.ID != a.AjanID {
		t.Fatalf("kismi degisim: %d %+v", w.Code, y)
	}
	if !strings.Contains(g.String(), "ajan izinleri değişti: "+a.AjanID+" (Ana PC): masa:kapali → masa:acik (kaynak konsol:sahip@ornek.com sahte)") {
		t.Fatalf("gunluk: %s", g.String())
	}
	// Ayni deger: degismedi.
	if y := izinVer(t, m, a.AjanID, protokol.AjanIzinleri{Masa: true}); y.Degisti {
		t.Fatal("ayni izin degisti sayilmamali")
	}
	// Iptal edilen ajanin izni degistirilemez.
	istekYap(m, "DELETE", "/yerel/ajan/"+a.AjanID, nil, baslik, "")
	if w := istekYap(m, "POST", "/yerel/ajan/"+a.AjanID+"/izin", protokol.IzinIstegi{El: ptr(true)}, baslik, ""); w.Code != 404 {
		t.Fatalf("iptal edilen ajan 404 almali: %d", w.Code)
	}
}

// TestIzinIletisiVeBiletReddi: baglaninca ve degisince izinler ajana gider;
// masa izni kapaliyken bilet verilmez (izni taniyan ajana masa_izin_yok,
// eski ajana masa_yok); kapatinca acik masa baglantisi ve biletler duser.
func TestIzinIletisiVeBiletReddi(t *testing.T) {
	o := yeniMasaOrtami(t)
	ky := kaydet(t, o.m, "Ev PC", "")
	a := o.ajanBagla(t, ky, true) // izinler kapali (yeni ajan)
	if iz := a.izinBekle(t); iz != protokol.TumuKapali() {
		t.Fatalf("baglaninca kapali izinler gelmeli: %+v", iz)
	}
	// Eski ajan (izin yetenegi yok): masa_yok.
	if b := a.biletIste(t, 2, ""); b.Hata != protokol.HataMasaYok || b.Bilet != "" {
		t.Fatalf("eski ajana masa_yok beklenirdi: %#v", b)
	}
	// Izinleri taniyan ajan (bilgi mesajiyla yetenek bildirir): masa_izin_yok.
	yaz(t, a.c, &protokol.BilgiMesaji{Bilgi: protokol.Bilgi{OS: "windows", Host: "PC", Yetenekler: []string{protokol.YetenekIzin}}})
	bekle(t, func() bool {
		k := o.m.depo.bul(a.id)
		return k != nil && yetenekVar(k.Bilgi.Yetenekler, protokol.YetenekIzin)
	}, "bilgi islenmeli")
	if b := a.biletIste(t, 2, ""); b.Hata != protokol.HataMasaIzinYok || b.Bilet != "" {
		t.Fatalf("masa_izin_yok beklenirdi: %#v", b)
	}

	// Konsol acar: ajana hemen iletilir, bilet verilir, masa baglantisi acilir.
	if y := izinVer(t, o.m, a.id, protokol.TumuAcik()); !y.Iletildi {
		t.Fatalf("bagli ajana iletilmeli: %+v", y)
	}
	if iz := a.izinBekle(t); iz != protokol.TumuAcik() {
		t.Fatalf("acilan izinler: %+v", iz)
	}
	b := a.biletIste(t, 2, "")
	if b.Hata != "" {
		t.Fatalf("izin acikken bilet: %#v", b)
	}
	c, _, err := o.masaWS(t, b.Bilet)
	if err != nil {
		t.Fatal(err)
	}
	wsGidisDonus(t, c, "merhaba")

	// Yalniz dinleme ya da el kapanirsa masa baglantisi surer.
	izinVer(t, o.m, a.id, protokol.AjanIzinleri{Masa: true})
	if iz := a.izinBekle(t); iz != (protokol.AjanIzinleri{Masa: true}) {
		t.Fatalf("dinleme/el kapali: %+v", iz)
	}
	wsGidisDonus(t, c, "hala-acik")

	// Masa kapaninca: acik baglanti 4011 izin_kapali ile kesilir, bilet gecersizdir.
	izinVer(t, o.m, a.id, protokol.TumuKapali())
	if ke := wsKapanisBekle(t, c); ke.Code != protokol.KapanisMasaBilet || ke.Reason != protokol.KapanisNedenIzin {
		t.Fatalf("masa kapaninca 4011 izin_kapali beklenirdi: %v", ke)
	}
	if y := o.istek(t, "GET", "/pwa/ajan/masa/konsol.js", b.Bilet, nil, ""); y.StatusCode != 401 {
		t.Fatalf("iptal edilen bilet 401 almali: %d", y.StatusCode)
	}
	// Biletler izin kapatilirken (istegin icinde, iptalEt) iptal edilir. Masa
	// baglantisinin kaydi ise isleyici kapanisi bitirince duser (masaWSAktar'in
	// defer'i: wsSil); istemci kapanis cercevesini ondan once gorebilir.
	if bl, _ := o.m.masa.depo.sayim(a.id); bl != 0 {
		t.Fatalf("bilet kalmamali: %d", bl)
	}
	bekle(t, func() bool { _, ws := o.m.masa.depo.sayim(a.id); return ws == 0 }, "masa baglantisinin kaydi dusmeli")
	if b := a.biletIste(t, 2, ""); b.Hata != protokol.HataMasaIzinYok {
		t.Fatalf("kapali izinle yeni bilet: %#v", b)
	}
}

// TestIzinCevrimdisiyken: cevrimdisi ajanin degisen izni baglaninca iletilir.
func TestIzinCevrimdisiyken(t *testing.T) {
	o := yeniMasaOrtami(t)
	ky := kaydet(t, o.m, "Uzak PC", "")
	if y := izinVer(t, o.m, ky.AjanID, protokol.AjanIzinleri{Masa: true, El: true}); y.Iletildi || !y.Degisti {
		t.Fatalf("cevrimdisi ajana iletilmemeli: %+v", y)
	}
	a := o.ajanBagla(t, ky, true)
	if iz := a.izinBekle(t); iz != (protokol.AjanIzinleri{Masa: true, El: true}) {
		t.Fatalf("baglaninca son izinler gelmeli: %+v", iz)
	}
}

// TestIzinYarisMasaIstegi: bilet ailesi iptalinden once kalmis bir istek
// bile izin kapaliyken panele iletilmez (ikinci kapi).
func TestIzinYarisMasaIstegi(t *testing.T) {
	o := yeniMasaOrtami(t)
	a, bilet := o.biletli(t, "Ev PC")
	// Iptal yolunu atlayip yalniz kaydi degistir (yaris benzetimi).
	if _, err := o.m.depo.guncelle(a.id, func(k *AjanKaydi) error {
		iz := protokol.TumuKapali()
		k.Izinler = &iz
		return nil
	}); err != nil {
		t.Fatal(err)
	}
	once := o.panel.sayi()
	y := o.istek(t, "GET", "/pwa/ajan/masa/konsol.js", bilet, nil, "")
	govde, _ := io.ReadAll(y.Body)
	if y.StatusCode != 403 || !bytes.Contains(govde, []byte(protokol.HataMasaIzinYok)) || o.panel.sayi() != once {
		t.Fatalf("izin kapaliyken istek panele gitmemeli: %d %s", y.StatusCode, govde)
	}
}

// TestIzinOlayi: degisiklik olay akisina izin_degisti olarak duser.
func TestIzinOlayi(t *testing.T) {
	m := sinamaMerkezi(t)
	a := kaydet(t, m, "Ana PC", "")
	k := m.olaylar.abone()
	defer m.olaylar.ayril(k)
	izinVer(t, m, a.AjanID, protokol.AjanIzinleri{Dinleme: true})
	ctx, iptal := context.WithTimeout(context.Background(), 3*time.Second)
	defer iptal()
	for {
		select {
		case ol := <-k:
			if ol.Olay == protokol.OlayIzinDegisti {
				if ol.Ajan != a.AjanID || ol.Neden != "dinleme:acik" {
					t.Fatalf("olay: %+v", ol)
				}
				return
			}
		case <-ctx.Done():
			t.Fatal("izin_degisti olayi gelmedi")
		}
	}
}
