//go:build windows

package sinama

// Asama 7.5, Windows: (1) onplan servisi + oturum borusu + oturum parcasi
// (ayri surec, sinama ikilisi) icinde masa denetleyicisi: parcanin masa
// durumu boruyla servise, servisten merkeze bilgi.masa olarak gider; servisin
// masa ayari (masa.json) parcayi kapatir. Parcada alkis bir dosyayla
// tetiklenir, pencerenin yerine sahte sayfa vardir (mikrofon ve ekran yok).
// (2) MAESTRO_MASA_SINAMA=1 ile GERCEK WebView2 penceresi + gercek panel:
// acilis suresi, karsilamanin ekrana gelmesi, mikrofon izninin yalniz vekil
// kokenine verilmesi, kapaninca WebView2 sureclerinin kalmamasi.

import (
	"context"
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/coder/websocket"
	"golang.org/x/sys/windows"

	"github.com/ubden/maestro/ajan/masa"
	"github.com/ubden/maestro/ajan/masadenet"
	"github.com/ubden/maestro/ajan/oturum"
	"github.com/ubden/maestro/ajan/oturumipc"
	"github.com/ubden/maestro/ajan/servis"
	"github.com/ubden/maestro/protokol"
	"github.com/ubden/maestro/sunucu/merkez"
)

// masaYardimciKancasi, sinama parcasinin masa denetleyicisidir (servis_windows_test.go
// MAESTRO_SINAMA_MASA_DENETIM=<klasor> ile verir): <klasor>/alkis dosyasi
// belirince cift alkis, <klasor>/kapat belirince sayfanin "kapat"i.
var masaYardimciKancasi func(b oturum.MasaBaglami) *oturum.MasaKancalari

func init() {
	masaYardimciKancasi = func(b oturum.MasaBaglami) *oturum.MasaKancalari {
		dizin := os.Getenv("MAESTRO_SINAMA_MASA_DENETIM")
		alkis := &sahteAlkis{}
		sayfalar := make(chan *sahteSayfa, 8)
		onb := masadenet.YeniBiletOnbellegi(b.Biletci.BiletAl)
		dn := masadenet.Baslat(masadenet.Ayar{
			Dinleyici: alkis.kurucu(), Vekil: masadenet.GercekVekil(onb, b.Gunluk), Pencere: sahteSayfaKurucu(nil, sayfalar),
			AyarOku: masadenet.AyarOkuyucu(onb, nil), BiletUnut: func() { onb.Unut("") },
			Kayitci: masadenet.DosyaKayitci{Yol: filepath.Join(dizin, "ayar.json")},
			Durum:   func(d masadenet.Durum) { b.Durum(d.Bilgi()) },
			Gunluk:  b.Gunluk,
			Sureler: masadenet.Sureler{AyarAraligi: 300 * time.Millisecond, VekilBekleme: 500 * time.Millisecond},
		})
		dur := make(chan struct{})
		go func() {
			var son *sahteSayfa
			for {
				select {
				case <-dur:
					return
				case s := <-sayfalar:
					son = s
				case <-time.After(100 * time.Millisecond):
				}
				if os.Remove(filepath.Join(dizin, "alkis")) == nil {
					alkis.mu.Lock()
					f := alkis.alkis
					alkis.mu.Unlock()
					if f != nil {
						f()
					}
				}
				if os.Remove(filepath.Join(dizin, "kapat")) == nil && son != nil {
					son.kapatSoz()
				}
			}
		}()
		return &oturum.MasaKancalari{
			Bitince: func() { close(dur); dn.Durdur() },
			ServisDurumu: func(bagli bool, d *oturumipc.Durum) {
				if !bagli || d == nil {
					dn.ServisDurumu(masadenet.ServisBilgisi{})
					return
				}
				dn.ServisDurumu(masadenet.ServisBilgisi{Bagli: true, MasaKapali: d.MasaKapali, MerkezBagli: d.Bagli, Ajan: d.AjanID})
			},
		}
	}
}

// basitMasaPaneli, panelin masa uclarinin sahtesidir: / (sayfa), /masa/ayar
// ({"dinleme": true, "hassasiyet": 5}) ve /ws (bos WebSocket).
func basitMasaPaneli(t *testing.T) *httptest.Server {
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		switch r.URL.Path {
		case "/":
			w.Header().Set("Content-Type", "text/html; charset=utf-8")
			fmt.Fprint(w, `<!doctype html><title>Maestro</title>`)
		case "/masa/ayar":
			w.Header().Set("Content-Type", "application/json")
			fmt.Fprint(w, `{"dinleme": true, "hassasiyet": 5}`)
		case "/ws":
			c, err := websocket.Accept(w, r, nil)
			if err != nil {
				return
			}
			defer c.CloseNow()
			for {
				if _, _, err := c.Read(context.Background()); err != nil {
					return
				}
			}
		default:
			http.NotFound(w, r)
		}
	}))
	t.Cleanup(srv.Close)
	return srv
}

// TestMasaDenetleyiciServisUzerinden: parcanin masa durumu merkezde
// bilgi.masa olarak gorunur (dinliyor → pencere → dinliyor); servisin masa
// ayari masa.json ile kapaninca parca dinlemeyi birakir ve bilgi.masa.acik
// false olur.
func TestMasaDenetleyiciServisUzerinden(t *testing.T) {
	panel := basitMasaPaneli(t)
	anahtar := filepath.Join(t.TempDir(), ".yerel-anahtar")
	if err := os.WriteFile(anahtar, []byte(sinamaPanelAnahtari+"\n"), 0o600); err != nil {
		t.Fatal(err)
	}
	o := yeniOrtam(t, func(a *merkez.Ayar) {
		a.MasaPanel = panel.URL
		a.MasaPanelAnahtarDosyasi = anahtar
	})
	a := o.ajanKaydet("Masa Servis", "")
	dizin := t.TempDir()
	cs := servisBaslat(t, a, func(s *servis.Ayar) {
		s.MasaAyarAraligi = 200 * time.Millisecond
		onceki := s.YardimciKomutu
		s.YardimciKomutu = func(onek string) *exec.Cmd {
			c := onceki(onek)
			c.Env = append(c.Env, "MAESTRO_SINAMA_MASA_DENETIM="+dizin)
			return c
		}
	})
	id := a.kimlik.AjanID
	o.cevrimiciBekle(id, true)
	cs.parcaBekle(t, 0)
	masaBekle := func(ileti string, kosul func(m *protokol.MasaBilgisi) bool) {
		t.Helper()
		bekle(t, 20*time.Second, ileti, func() bool {
			m := o.ajanBul(id).Bilgi.Masa
			return m != nil && kosul(m)
		})
	}
	masaBekle("bilgi.masa dinliyor olmali", func(m *protokol.MasaBilgisi) bool {
		return m.Acik && m.Dinleme && m.Mikrofon && !m.Pencere && m.Durum == protokol.MasaDurumDinliyor
	})
	if err := os.WriteFile(filepath.Join(dizin, "alkis"), nil, 0o600); err != nil {
		t.Fatal(err)
	}
	// Asama 8.3 karari: pencere acikken alkis dinleyicisi surer (ikinci cift alkis kapatir).
	masaBekle("alkista pencere acilmali", func(m *protokol.MasaBilgisi) bool {
		return m.Pencere && m.Dinleme && m.Mikrofon && m.Durum == protokol.MasaDurumPencere
	})
	_ = os.WriteFile(filepath.Join(dizin, "kapat"), nil, 0o600)
	masaBekle("kapat'ta dinlemeye donmeli", func(m *protokol.MasaBilgisi) bool { return !m.Pencere && m.Dinleme })
	// Servisin kalici masa ayari: kapat.
	if err := servis.MasaAyarYaz(a.dizin, false); err != nil {
		t.Fatal(err)
	}
	masaBekle("masa.json kapaliyken bilgi.masa kapali olmali", func(m *protokol.MasaBilgisi) bool {
		return !m.Acik && !m.Dinleme && !m.Mikrofon && m.Durum == protokol.MasaDurumKapali
	})
	if !cs.s.Durum().MasaKapali {
		t.Fatal("servis durumu masa_kapali bildirmeli")
	}
	// Kapaliyken alkis yok sayilir (dinleyici zaten durdu).
	_ = os.WriteFile(filepath.Join(dizin, "alkis"), nil, 0o600)
	time.Sleep(500 * time.Millisecond)
	if m := o.ajanBul(id).Bilgi.Masa; m == nil || m.Pencere {
		t.Fatalf("masa kapaliyken pencere acilmamali: %+v", m)
	}
	if err := servis.MasaAyarYaz(a.dizin, true); err != nil {
		t.Fatal(err)
	}
	masaBekle("masa.json yeniden acik", func(m *protokol.MasaBilgisi) bool { return m.Acik && m.Dinleme })
	if !strings.Contains(cs.gunluk.String(), "masa (sesli masaüstü): kapalı (masa.json)") {
		t.Fatalf("servis gunlugu ayar degisimini yazmali:\n%s", cs.gunluk.String())
	}
}

// TestMasaZinciriGercekPencere (MAESTRO_MASA_SINAMA=1; WebView2, masaustu
// oturumu ve aiohttp'li Python ister): gercek pencere + gercek panel; alkis
// → pencere → karsilama ekranda; mikrofon izni yalniz vekil kokenine;
// sayfanin masa_kapat'iyla kapanir; WebView2 surecleri kalmaz. Uc tur.
func TestMasaZinciriGercekPencere(t *testing.T) {
	if os.Getenv("MAESTRO_MASA_SINAMA") == "" {
		t.Skip("MAESTRO_MASA_SINAMA=1 verilmedi (gerçek WebView2 penceresi açar)")
	}
	p := gercekPanelBaslat(t)
	o := yeniOrtam(t, func(a *merkez.Ayar) {
		a.MasaPanel = p.adres()
		a.MasaPanelAnahtarDosyasi = p.anahtar
	})
	a := o.ajanBaslat("Masa Pencere", "")
	k := &biletKaynagi{ist: a.ist, oturum: 1, merkez: a.kimlik.Merkez}
	onb := masadenet.YeniBiletOnbellegi(k.al)
	alkis := &sahteAlkis{}
	var mu sync.Mutex
	var pencere *masa.Pencere
	var izinler []masa.IzinIstegi
	var mikSonuc []string
	profil := t.TempDir()
	// Mikrofon denemesi: sayfanin VAD dosyalari (ucuncu taraf, depoda yok)
	// olmadigi icin konsol sayfasi mikrofonu acamaz; bu betik ayni kokenden
	// getUserMedia ister (izin penceresi olmadan verilmeli).
	mikBetigi := `if (window.top === window) addEventListener('load', () => navigator.mediaDevices.getUserMedia({audio: true})
  .then(s => { s.getTracks().forEach(t => t.stop()); window.chrome.webview.postMessage({t: 'mik_dene', veri: {ok: true}}); })
  .catch(e => window.chrome.webview.postMessage({t: 'mik_dene', veri: {ok: false, hata: e.name}})));`
	dn := masadenet.Baslat(masadenet.Ayar{
		Dinleyici: alkis.kurucu(), Vekil: masadenet.GercekVekil(onb, nil),
		Pencere: masadenet.GercekPencere(masadenet.PencereSecenekleri{VeriKlasoru: profil, EkBetikler: []string{mikBetigi},
			Izin:    func(i masa.IzinIstegi) { mu.Lock(); izinler = append(izinler, i); mu.Unlock() },
			Kuruldu: func(p *masa.Pencere) { mu.Lock(); pencere = p; mu.Unlock() },
			Ileti: func(i masa.Ileti) {
				if i.T == "mik_dene" {
					mu.Lock()
					mikSonuc = append(mikSonuc, string(i.Veri))
					mu.Unlock()
				}
			}}),
		AyarOku: masadenet.AyarOkuyucu(onb, nil), BiletUnut: func() { onb.Unut("") },
		Kayitci: masadenet.DosyaKayitci{Yol: filepath.Join(t.TempDir(), "ayar.json")},
	})
	t.Cleanup(dn.Durdur)
	dn.ServisDurumu(masadenet.ServisBilgisi{Bagli: true, MerkezBagli: true, Ajan: a.kimlik.AjanID})
	bekle(t, 15*time.Second, "dinleme", func() bool { return dn.Durum().Kip == protokol.MasaDurumDinliyor })
	for tur := 1; tur <= 3; tur++ {
		alkis.cirp(t)
		bekle(t, 20*time.Second, "pencere", func() bool { return dn.Durum().Kip == protokol.MasaDurumPencere && dn.Durum().Acilis == tur })
		mu.Lock()
		pp := pencere
		mu.Unlock()
		var metin string
		bekle(t, 20*time.Second, "karsilama ekrana gelmedi", func() bool {
			s, err := pp.Calistir(`(document.getElementById('masaSoylenen') || {}).textContent || ''`)
			_ = json.Unmarshal([]byte(s), &metin)
			return err == nil && strings.Contains(metin, "Merhaba efendim")
		})
		t.Logf("%d. tur: açılış %v (alkıştan gösterime), ekranda %q", tur, dn.Durum().SonAcilis, metin)
		// Gosterildikten sonra ayni kokenden mikrofon (izin sorusuz verilmeli).
		if _, err := pp.Calistir(`window.__mik = 'bekliyor'; navigator.mediaDevices.getUserMedia({audio: true}).then(s => { s.getTracks().forEach(t => t.stop()); window.__mik = 'ok'; }).catch(e => { window.__mik = e.name; }); 1`); err != nil {
			t.Fatal(err)
		}
		var mikDurum string
		bekle(t, 10*time.Second, "mikrofon denemesi bitmedi", func() bool {
			s, _ := pp.Calistir(`window.__mik + '|' + document.readyState + '|' + (typeof window.__masaBolge)`)
			_ = json.Unmarshal([]byte(s), &mikDurum)
			return !strings.HasPrefix(mikDurum, "bekliyor")
		})
		t.Logf("%d. tur: mikrofon denemesi %s", tur, mikDurum)
		if tur == 3 {
			// Onay karti (son turda: bekleyen kart sonraki acilista karsilamanin
			// ardindan okunur): sayfaya eklenen betik kartin ve dugmelerin bolgesini
			// bildirir; pencere bu bolgeleri izler (imlec oynatilmaz).
			if r := p.komut(t, map[string]any{"islem": "kart", "id": "g1", "komut": "mkdir masa-deneme", "aciklama": "Gerçek pencere kartı"}); r["tamam"] != true {
				t.Fatalf("kart acilamadi: %v", r)
			}
			pd, _ := pp.Dikdortgen()
			bekle(t, 10*time.Second, "kart bolgeleri bildirilmedi", func() bool {
				b := pp.BolgeIzlemi()
				return b.Bolge >= 2 && len(b.Ekran) == b.Bolge
			})
			for _, e := range pp.BolgeIzlemi().Ekran {
				if e.Sol < pd.Sol || e.Ust < pd.Ust || e.Sag > pd.Sag || e.Alt > pd.Alt || e.Genislik() < 10 || e.Yukseklik() < 10 {
					t.Errorf("bolge pencerenin icinde ve makul olmali: %v (pencere %v)", e, pd)
				}
			}
			t.Logf("kart bölgeleri: %+v (pencere %v)", pp.BolgeIzlemi(), pd)
		}
		if !strings.HasPrefix(mikDurum, "ok") {
			t.Errorf("%d. tur: sayfa mikrofonu açamadı: %s", tur, mikDurum)
		}
		surecler := pp.Surecler()
		if _, err := pp.Calistir(`window.chrome.webview.postMessage({t:'masa_kapat', tur:'masa_kapat', veri:{neden:'sinama'}}), 1`); err != nil {
			t.Fatal(err)
		}
		bekle(t, 15*time.Second, "pencere kapanmadi", func() bool { return dn.Durum().Kip == protokol.MasaDurumDinliyor })
		for _, s := range surecler {
			if h, err := windows.OpenProcess(windows.SYNCHRONIZE, false, s); err == nil {
				ol, _ := windows.WaitForSingleObject(h, 0)
				windows.CloseHandle(h)
				if ol == uint32(windows.WAIT_TIMEOUT) {
					t.Errorf("%d. tur: kapanistan sonra WebView2 sureci yasiyor (%d)", tur, s)
				}
			}
		}
	}
	mu.Lock()
	defer mu.Unlock()
	mik := 0
	for _, i := range izinler {
		if i.Tur == masa.IzinMikrofon && i.Verildi {
			mik++
			if !strings.HasPrefix(i.Adres, "http://127.0.0.1:") || i.Cerceve {
				t.Errorf("mikrofon izni yalniz vekil kokenine: %+v", i)
			}
		}
	}
	if mik == 0 {
		t.Errorf("sayfa mikrofon istemedi ya da izin verilmedi: %+v", izinler)
	}
	if len(mikSonuc) != 3 || !strings.Contains(strings.Join(mikSonuc, ""), `"ok":true`) || strings.Contains(strings.Join(mikSonuc, ""), `"ok":false`) {
		t.Errorf("sayfanin mikrofonu her turda acilmali: %v", mikSonuc)
	}
	t.Logf("izin kararları: %d (mikrofon verildi %d), mikrofon denemesi %v", len(izinler), mik, mikSonuc)
}
