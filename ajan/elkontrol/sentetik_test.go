package elkontrol

import (
	"bufio"
	"bytes"
	"encoding/json"
	"fmt"
	"os/exec"
	"path/filepath"
	"strconv"
	"strings"
	"testing"
	"time"

	"github.com/ubden/maestro/ajan/el"
	"github.com/ubden/maestro/ajan/masa"
)

// Sentetik el akisiyla uctan uca (kamera ve pencere ACILMADAN): sayfanin el
// mantigi (el-mantik.mjs + sentetik.mjs, Node'da) senaryonun el_kare
// iletilerini uretir; bunlar cekirdegin ileti isleyicisine verilir ve
// kaydeden fare surucusunun aldigi girdiler senaryonun beklenen eylemleriyle
// karsilastirilir. Gercek WebView2'de ayni akis: masa-dene el --kaynak sentetik.

// sentetikIletiler, Node'un urettigi sayfa iletileridir (node yoksa atlanir).
func sentetikIletiler(t *testing.T, senaryo string, ayar el.Ayar) []masa.Ileti {
	t.Helper()
	node, err := exec.LookPath("node")
	if err != nil {
		t.Skip("node bulunamadı; sentetik uçtan uca sınama atlandı")
	}
	if out, err := exec.Command(node, "--version").Output(); err == nil {
		s := strings.TrimPrefix(strings.TrimSpace(string(out)), "v")
		if ana, _, _ := strings.Cut(s, "."); ana != "" {
			if n, _ := strconv.Atoi(ana); n > 0 && n < 18 {
				t.Skipf("node %s: 18+ gerekir", s)
			}
		}
	}
	ekran := map[string]any{
		"monitor": el.Dikdortgen{Genislik: 1920, Yukseklik: 1080},
		"sanal":   el.Dikdortgen{Genislik: 1920, Yukseklik: 1080},
		"imlec":   el.Nokta{X: 960, Y: 540},
	}
	aj, _ := json.Marshal(ayar)
	ej, _ := json.Marshal(ekran)
	cmd := exec.Command(node, filepath.Join("testdata", "sentetik_akis.mjs"), senaryo, string(aj), string(ej))
	var hata bytes.Buffer
	cmd.Stderr = &hata
	out, err := cmd.Output()
	if err != nil {
		t.Fatalf("node: %v\n%s", err, hata.String())
	}
	var l []masa.Ileti
	sc := bufio.NewScanner(bytes.NewReader(out))
	sc.Buffer(make([]byte, 1<<20), 1<<24)
	for sc.Scan() {
		var i masa.Ileti
		if err := json.Unmarshal(sc.Bytes(), &i); err != nil {
			t.Fatalf("satır çözülemedi: %v: %s", err, sc.Text())
		}
		l = append(l, i)
	}
	if len(l) < 10 {
		t.Fatalf("çok az ileti: %d", len(l))
	}
	return l
}

// uygulananEylemler, kaydeden surucunun dugme ve tekerlek girdileridir
// (el.EylemOzeti bicimiyle).
func uygulananEylemler(s *kayitSurucu) []string {
	var l []el.Eylem
	for _, o := range s.dugmeler() {
		tur, arg, _ := strings.Cut(o, " ")
		switch tur {
		case "bas", "birak":
			l = append(l, el.Eylem{T: tur, D: arg})
		case "tekerlek":
			dy, _ := strconv.Atoi(arg)
			l = append(l, el.Eylem{T: "tekerlek", DY: dy})
		}
	}
	return el.EylemOzeti(l)
}

// sentetikKos, iletileri oturuma verir; beklenen (senaryo), sayfanin
// urettigi (senaryo_bitti), kare sayisi ve senaryonun imlec karesi doner.
func sentetikKos(t *testing.T, k *sinamaKurulumu, iletiler []masa.Ileti) (beklenen, sayfa []string, kare int, sk *el.SenaryoBilgi) {
	t.Helper()
	for _, i := range iletiler {
		switch i.T {
		case "senaryo":
			var s el.SenaryoBilgi
			_ = json.Unmarshal(i.Veri, &s)
			beklenen, sk = s.Beklenen, &s
		case "senaryo_bitti":
			var s el.SenaryoBitti
			_ = json.Unmarshal(i.Veri, &s)
			sayfa = s.Uretilen
		case "el_kare":
			kare++
		}
		k.o.ileti(i)
	}
	time.Sleep(150 * time.Millisecond) // ara deger son hedefe varsin
	if k.p.sayi("ack") != kare {
		t.Fatalf("ack %d, kare %d", k.p.sayi("ack"), kare)
	}
	if k.o.Fare().Durum().Basili != 0 {
		t.Fatal("senaryo sonunda basılı düğme kaldı")
	}
	select {
	case n := <-k.o.Cikis():
		if n != "senaryo bitti" {
			t.Fatalf("çıkış nedeni %q", n)
		}
	case <-time.After(2 * time.Second):
		t.Fatal("senaryo bitti çıkışı gelmedi")
	}
	return
}

// cimdikEsikleri, el-mantik.test.mjs SABIT'indeki cimdik esikleridir (tam
// senaryosunun beklenen eylemleri bunlarla tutar; 8.3a'da varsayilanlar
// gevsetildi: kapanma 0,38, acilma 0,52 — bu esiklerle senaryonun hizli cift
// tiki tek tik olur, sayfa da Go da ayni sonucu verir).
func cimdikEsikleri(a el.Ayar) el.Ayar {
	a["kapanma"], a["acilma"], a["yaklasma"], a["kopma_px"] = 0.28, 0.40, 0.55, 25.0
	return a
}

// kipAyarla, imlec kipini iki gorunumde de ayni yapar (varsayilan gorunum
// bindirme: gecerli kip bindirme_imlec_kipi; mutlakta imlec iskeletin
// hologram eslemesiyle). Gorunum verilirse o da ayarlanir.
func kipAyarla(a el.Ayar, kip string, gorunum ...string) el.Ayar {
	a["imlec_kipi"], a["bindirme_imlec_kipi"] = kip, kip
	if len(gorunum) > 0 {
		a["el_gorunum"] = gorunum[0]
	}
	return a
}

func TestSentetikAkisUctanUca(t *testing.T) {
	// goreli ve mutlak: varsayilan gorunum (bindirme; mutlakta imlec iskeletle
	// ayni hologram eslemesiyle); pencere-mutlak: eski kenar paylari ve kazanc.
	for _, d := range []struct{ ad, kip, gorunum string }{
		{"goreli", "goreli", GorunumBindirme}, {"mutlak", "mutlak", GorunumBindirme}, {"pencere-mutlak", "mutlak", GorunumPencere},
	} {
		kip := d.ad
		ayarla := func(a el.Ayar) el.Ayar { return kipAyarla(a, d.kip, d.gorunum) }
		t.Run(kip+"/tam", func(t *testing.T) {
			ayar := ayarla(cimdikEsikleri(el.Varsayilan()))
			k := sinamaOturumu(t, Ayar{Kaynak: KaynakSentetik, Senaryo: "tam", ElAyar: ayar})
			beklenen, sayfa, kare, _ := sentetikKos(t, k, sentetikIletiler(t, "tam", ayar))
			got := uygulananEylemler(k.s)
			if strings.Join(got, ",") != strings.Join(beklenen, ",") || strings.Join(sayfa, ",") != strings.Join(beklenen, ",") {
				t.Fatalf("eylemler: beklenen %v, sayfa %v, Go'nun verdiği %v", beklenen, sayfa, got)
			}
			// Kareler beklemesiz verilir: ara deger (acik) ancak birkac adim atar;
			// yolun kendisi "kare" alt sinamasinda (ara degersiz) olculur.
			if k.s.hareketSayisi() == 0 {
				t.Fatal("imleç hiç hareket etmedi")
			}
			t.Logf("%d kare, Go'nun verdiği eylemler %v, imleç hareketi %d, ara değer adımı %d", kare, got, k.s.hareketSayisi(), k.o.AraAdim())
		})
		t.Run(kip+"/tam-varsayilan", func(t *testing.T) {
			// Gonderilen varsayilanlarla: Go sayfanin urettigini birebir uygular.
			ayar := ayarla(el.Varsayilan())
			k := sinamaOturumu(t, Ayar{Kaynak: KaynakSentetik, Senaryo: "tam", ElAyar: ayar})
			beklenen, sayfa, _, _ := sentetikKos(t, k, sentetikIletiler(t, "tam", ayar))
			if got := uygulananEylemler(k.s); strings.Join(got, ",") != strings.Join(sayfa, ",") {
				t.Fatalf("Go sayfanın ürettiğini uygulamadı: sayfa %v, Go %v", sayfa, got)
			}
			if strings.Join(sayfa, ",") != strings.Join(beklenen, ",") {
				t.Logf("not: varsayılan eşiklerle sayfa %v üretti (senaryonun beklenen %v)", sayfa, beklenen)
			}
		})
		t.Run(kip+"/kare", func(t *testing.T) {
			// Ara degersiz: her hedef dogrudan bir hareket; Go'nun verdigi yolun
			// siniri senaryonun karesiyle ayni (deneme: en cok 8 px sapma).
			ayar := ayarla(el.Varsayilan())
			ayar["yumusatma"] = "kapali"
			k := sinamaOturumu(t, Ayar{Kaynak: KaynakSentetik, Senaryo: "kare", ElAyar: ayar})
			beklenen, sayfa, _, sk := sentetikKos(t, k, sentetikIletiler(t, "kare", ayar))
			if got := uygulananEylemler(k.s); len(got) != 0 || len(sayfa) != 0 || len(beklenen) != 0 {
				t.Fatalf("kare senaryosunda eylem: %v / %v", got, sayfa)
			}
			sol, ust, sag, alt := 1e9, 1e9, -1e9, -1e9
			k.s.mu.Lock()
			for _, o := range k.s.olaylar {
				var x, y float64
				if n, _ := fmt.Sscanf(o, "tasi %f,%f", &x, &y); n == 2 {
					sol, ust, sag, alt = min(sol, x), min(ust, y), max(sag, x), max(alt, y)
				}
			}
			k.s.mu.Unlock()
			if sk == nil || sk.Kare == nil {
				t.Fatal("senaryonun karesi yok")
			}
			sapma := max(abs(sol-sk.Kare.Sol), abs(ust-sk.Kare.Ust), abs(sag-sk.Kare.Sag), abs(alt-sk.Kare.Alt))
			if k.s.hareketSayisi() < 50 || sapma > 8 {
				t.Fatalf("yol (%.0f,%.0f)-(%.0f,%.0f), beklenen (%.0f,%.0f)-(%.0f,%.0f), sapma %.1f px, hareket %d",
					sol, ust, sag, alt, sk.Kare.Sol, sk.Kare.Ust, sk.Kare.Sag, sk.Kare.Alt, sapma, k.s.hareketSayisi())
			}
			t.Logf("yol (%.0f,%.0f)-(%.0f,%.0f), beklenen (%.0f,%.0f)-(%.0f,%.0f), sapma %.1f px, %d hareket", sol, ust, sag, alt,
				sk.Kare.Sol, sk.Kare.Ust, sk.Kare.Sag, sk.Kare.Alt, sapma, k.s.hareketSayisi())
		})
	}
}

func abs(x float64) float64 {
	if x < 0 {
		return -x
	}
	return x
}

// TestSentetikBasiliBekci: "basili" senaryosu cimdigi tutar; sayfa kare
// yollamayi kesince (sayfa dondu, icerik sureci oldu) bekci ~500 ms'de
// dugmeyi birakir; kapanista basili dugme kalmaz.
func TestSentetikBasiliBekci(t *testing.T) {
	iletiler := sentetikIletiler(t, "basili", el.Varsayilan())
	k := sinamaOturumu(t, Ayar{Kaynak: KaynakSentetik, Senaryo: "basili"})
	kare := 0
	for _, i := range iletiler {
		if i.T == "el_kare" {
			kare++
			if kare > 60 { // ~2 sn: cimdik basili; sonra sayfa susar
				break
			}
		}
		k.o.ileti(i)
	}
	if k.o.Fare().Durum().Basili == 0 {
		t.Fatal("basili senaryoda düğme basılmadı")
	}
	t0 := time.Now()
	bekleKosul(t, "bekçi bırakır", func() bool { return k.o.Fare().Durum().Basili == 0 })
	if g := time.Since(t0); g < 300*time.Millisecond || g > 1500*time.Millisecond {
		t.Fatalf("bekçi %v sonra bıraktı (beklenen ~500 ms)", g)
	}
	if got := strings.Join(k.s.dugmeler(), ","); got != "bas sol,birak sol" {
		t.Fatalf("girdiler: %s", got)
	}
}
