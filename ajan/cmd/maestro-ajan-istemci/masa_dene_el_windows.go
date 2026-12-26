//go:build windows

package main

// masa-dene el: Asama 8 gelistirme denemesi. Calisma cekirdegi (yerel
// sunucu, el penceresi, fare koprusu, gercek fare dinleyicisi, kisayollar,
// ara deger, bekci, saglik denetimi) ajan/elkontrol paketindedir; kurulu
// urun (Asama 8.3: masa penceresinde "kamera ile kontrolu ac") ayni paketi
// kullanir. Bu dosyada yalniz denemeye ozgu olanlar kalir: komut satiri,
// olcumler (kancalar), sinama olaylari ve ozet tablosu. VARSAYILAN ALISTIRMA:
// hicbir girdi gonderilmez, yalniz niyet edilen eylemler yazilir. Gercek
// girdi icin acikca --gercek gerekir. Kurulu servise, borularina ve veri
// klasorlerine dokunmaz; WebView2 icin gecici veri klasoru, sayfa icin
// 127.0.0.1'de rastgele port kullanir. Kamera goruntusu ve el noktalari
// sayfadan cikmaz, diske yazilmaz.

import (
	"context"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"log"
	"math"
	"os"
	"os/signal"
	"strings"
	"sync"
	"syscall"
	"time"
	"unsafe"

	"github.com/ubden/maestro/ajan/el"
	"github.com/ubden/maestro/ajan/elkontrol"
	"github.com/ubden/maestro/ajan/fare"
	"github.com/ubden/maestro/ajan/kumanda"
	"github.com/ubden/maestro/ajan/masa"
)

const elKullanim = `Kullanım: maestro-ajan-istemci masa-dene el [seçenekler]   (geliştirme, Aşama 8)

  Kamerayla el takibi; açık avuç (0,4 sn) başlatır, yumruk duraklatır, başparmak+işaret
  çimdiği sol tık/sürükleme, başparmak+orta sağ tık, iki parmak (işaret+orta) kaydırma.
  VARSAYILAN ALIŞTIRMA: fare girdisi GÖNDERİLMEZ, niyet edilen eylemler yazılır.
  Çekirdek ajan/elkontrol paketindedir (kurulu ürünle aynı kod yolu).

  --gercek                 fare girdisini gerçekten gönder (SendInput)
  --sure 30s               bu süre sonunda çık (0: Ctrl+C, paneldeki Kapat ya da pencere kapanınca)
  --ayar DOSYA             ayar JSON'u (yoksa varsayılanlar; paneldeki "Dosyaya kaydet" buraya yazar)
  --kisayol-kapat K        el kontrolünü kapatıp açar (varsayılan Ctrl+Alt+F12; alınmışsa yedekleri)
  --kisayol-panel K        ayar panelini ve tıklanabilirliği açıp kapatır (varsayılan Ctrl+Alt+F11)
  --kisayol-kapat-harf K   F tuşsuz ikinci aç/kapa kısayolu (varsayılan Ctrl+Alt+Shift+M; "" yok)
  --kisayol-panel-harf K   F tuşsuz ikinci ayar kısayolu (varsayılan Ctrl+Alt+Shift+P; "" yok)
                           Pencerenin sağ üst köşesindeki ⚙ ayar panelini açar/kapatır, ✕ çıkar
                           (gerçek fareyle ya da el imleciyle; pencerenin geri kalanı tıklama geçirir).
  --tiklama-yok            düğme ve tekerlek girdisini engelle (yalnız imleç)
  --varlik-dizini D        MediaPipe varlık klasörü (varsayılan %LOCALAPPDATA%\Maestro\el-varliklar\<sürüm>)
  --indirme-yok            varlık eksikse indirme, hata ver
  --ayrinti                alıştırmada her imleç hareketini de yaz
  --hareketler ayar|hepsi|hicbiri
                           Aşama 13 hareketleri (halka menü, iki el, savurma, sallama): ayar dosyasındaki
                           / varsayılan (yalnız halka açık), hepsi açık ya da hepsi kapalı. Gerçek kipte
                           kısayollar bu oturumun kendi kumandasıyla yürütülür (onay yüzeyi öndeyse reddedilir);
                           alıştırmada yalnız yazılır
  --kaynak sentetik --senaryo kare|tam|basili|halka|iki_el|savurma|mik|gosteri_halka|gosteri_kart
                           kamerasız belirlenimci el akışı (sınama; iki_el/savurma için --hareketler hepsi)
  --bindirme | --pencere   görünüm: tam ekran hologram (bindirme; kurulu ürünün varsayılanı) ya da eski küçük
                           kutu (pencere); verilmezse ayar dosyasındaki / varsayılan (bindirme)
  --sentetik SENARYO       --kaynak sentetik --senaryo SENARYO --sina-fare-yoksay kısaltması (GİRDİ YOK:
                           alıştırma; gösteri: masa-dene el --bindirme --sentetik gosteri_halka --sure 8s)
  --sina olay@süre,...     sınama olayları (el_hazir'dan sonra): fare, kisayol, panel, dur, bekle,
                           oldur-icerik, oldur-tarayici, goruntu (yalnız sentetik; --goruntu-yolu),
                           gecirgen (bindirme: imleci OYNATMADAN WindowFromPoint ızgarası; bindirme dönmemeli),
                           yakalama (bindirme: Maestro'nun ekran görüntüsünde gizlenme; WDA_EXCLUDEFROMCAPTURE),
                           cark (sayfanın ⚙ işleyicisiyle paneli aç/kapa), serit (yalnız alıştırma:
                           fare boştayken gerçek imleci ⚙ şeridine götürüp getirir, tıklamaz),
                           bekle ("dur" sözü: el kontrolü BEKLEME'ye, düğmeler bırakılır)
`

type elOturumu struct {
	ek       *elkontrol.Oturum
	kip      string // "alistirma" | "gercek"
	kaynak   string
	senaryo  string
	ayarYolu string
	ayrinti  bool
	t0       time.Time

	mu                sync.Mutex
	fareBitis         time.Time
	fareBolumu        int
	yuklendi          *el.Yuklendi
	hazir             *el.Hazir
	ist               *el.Istatistik
	senaryoBilgi      *el.SenaryoBilgi
	senaryoBitti      *el.SenaryoBitti
	hatalar           []el.Hata
	kareSayisi        int64
	elKare            int64
	sonKare           time.Time
	durumKare         map[string]int64
	hariciKare        map[string]int64
	gelenEylem        []el.Eylem
	uygulananEylem    []el.Eylem
	bilinmeyenEylem   int64
	goIsleme          []float64
	ilkHariciFare     time.Time
	ilkHariciKapali   time.Time
	hedefliKapaliKare int64
	duraklamaHareket  int64
	bekciOlaylari     []time.Time
	emniyetBirak      []zamanliNeden
	kapanisBirakma    int
	tekerlekToplam    int
	tekerlekSayi      int
	hareketSayi       int
	// --gercek: imlec dogrulamasi
	sonVerilen    *fare.Nokta
	sonVerilenZ   time.Time
	imlecHatalari []float64
	verilenler    []zamanliNokta
	senaryoZaman  time.Time
	sinaSonuc     []string
	pozKare       map[string]int64
	kipKare       map[string]int64
	kavramaKare   int64
	kenarKare     int64
	baslangicGo   *fare.Nokta
	// etkinBas: son ETKIN'e giriste (ya da duraklamadan donuste) okunan gercek
	// imlec; goreli yol buna gore karsilastirilir.
	etkinBas     *el.Nokta
	oncekiEtkin  bool
	hedefKutu    kutu
	panelNeden   map[string]int
	bolgeYazildi bool
	// kisayollar (Asama 13): her kisayol sonucu ("kisayol:ses_ac → yapıldı").
	kisayollar []string
}

// Ust dugme seridinin izlenmesi (masa paketinin degerleri): imlec ~33 Hz
// okunur; cikista bolge dugmePay piksel genisletilir (sinirda titresmesin).
const (
	dugmeAralik = masa.BolgeAraligi
	dugmePay    = masa.BolgePayi
)

func (o *elOturumu) gecen() string { return fmt.Sprintf("[%6.2f sn]", time.Since(o.t0).Seconds()) }

func (o *elOturumu) yaz(bicim string, arg ...any) {
	fmt.Printf("%s %s\n", o.gecen(), fmt.Sprintf(bicim, arg...))
}

func masaDeneEl(arg []string) int {
	fs := flag.NewFlagSet("masa-dene el", flag.ContinueOnError)
	fs.Usage = func() { fmt.Fprint(os.Stderr, elKullanim) }
	gercek := fs.Bool("gercek", false, "fare girdisini gerçekten gönder")
	alistirma := fs.Bool("alistirma", true, "alıştırma kipi (varsayılan)")
	sure := fs.Duration("sure", 0, "çıkış süresi")
	ayarYolu := fs.String("ayar", "", "ayar JSON dosyası")
	kKapat := fs.String("kisayol-kapat", "Ctrl+Alt+F12", "el kontrolünü kapatıp açan kısayol")
	kPanel := fs.String("kisayol-panel", "Ctrl+Alt+F11", "ayar panelini açıp kapatan kısayol")
	kKapatHarf := fs.String("kisayol-kapat-harf", "Ctrl+Alt+Shift+M", "F tuşsuz ikinci aç/kapa kısayolu (boş: yok)")
	kPanelHarf := fs.String("kisayol-panel-harf", "Ctrl+Alt+Shift+P", "F tuşsuz ikinci ayar kısayolu (boş: yok)")
	tiklamaYok := fs.Bool("tiklama-yok", false, "düğme ve tekerlek girdisini engelle")
	varlikDizini := fs.String("varlik-dizini", "", "MediaPipe varlık klasörü")
	indirmeYok := fs.Bool("indirme-yok", false, "varlık eksikse indirme")
	ayrinti := fs.Bool("ayrinti", false, "her hareketi yaz")
	kaynak := fs.String("kaynak", "kamera", "kamera | sentetik")
	senaryo := fs.String("senaryo", "kare", "sentetik senaryo")
	sina := fs.String("sina", "", "sınama olayları")
	goruntuYolu := fs.String("goruntu-yolu", "", "sentetik kipte pencere görüntüsünün yazılacağı PNG")
	veriVer := fs.String("veri", "", "WebView2 veri klasörü (boş: geçici)")
	fareYoksay := fs.Bool("sina-fare-yoksay", false, "sınama: alıştırma + sentetik kaynakta gerçek fare duraklatmasın")
	gelistirici := fs.Bool("gelistirici", false, "WebView2 geliştirici araçları")
	hareketler := fs.String("hareketler", "ayar", "Aşama 13 hareketleri: ayar | hepsi | hicbiri")
	bindirme := fs.Bool("bindirme", false, "tam ekran hologram görünümü")
	pencereKipi := fs.Bool("pencere", false, "eski küçük kutu görünümü")
	sentetikSenaryo := fs.String("sentetik", "", "kamerasız gösteri/sınama senaryosu (girdi yok)")
	if k, tamam := ayristir(fs, arg); !tamam {
		return k
	}
	if *bindirme && *pencereKipi {
		hataYaz("--bindirme ile --pencere birlikte verilemez")
		return cikisKullanim
	}
	if *sentetikSenaryo != "" {
		// Gosteri: kamerasiz, alistirma (girdi yok), masadaki gercek fare senaryoyu duraklatmaz.
		*kaynak, *senaryo, *fareYoksay = elkontrol.KaynakSentetik, *sentetikSenaryo, true
		if *gercek {
			hataYaz("--sentetik yalnız alıştırma kipinde (girdi gönderilmez)")
			return cikisKullanim
		}
	}
	if *hareketler != "ayar" && *hareketler != "hepsi" && *hareketler != "hicbiri" {
		hataYaz("--hareketler ayar, hepsi ya da hicbiri olmalı")
		return cikisKullanim
	}
	alistirmaVerildi := false
	verildi := map[string]bool{}
	fs.Visit(func(f *flag.Flag) {
		verildi[f.Name] = true
		if f.Name == "alistirma" {
			alistirmaVerildi = true
		}
	})
	if *gercek && alistirmaVerildi && *alistirma {
		hataYaz("--gercek ile --alistirma birlikte verilemez")
		return cikisKullanim
	}
	if !*gercek && alistirmaVerildi && !*alistirma {
		hataYaz("gerçek girdi için açıkça --gercek verin (--alistirma=false yetmez)")
		return cikisKullanim
	}
	if *kaynak != elkontrol.KaynakKamera && *kaynak != elkontrol.KaynakSentetik {
		hataYaz("--kaynak kamera ya da sentetik olmalı")
		return cikisKullanim
	}
	if *gercek && *kaynak == elkontrol.KaynakSentetik {
		// Sentetik akisla gercek girdi yalniz "kare" senaryosunda ve tiksiz.
		if *senaryo != "kare" {
			hataYaz("--gercek ile sentetik kaynakta yalnız --senaryo kare (tıksız) çalışır")
			return cikisKullanim
		}
		*tiklamaYok = true
		if *sure == 0 || *sure > 30*time.Second {
			*sure = 30 * time.Second
		}
	}
	sinaOlaylari, err := sinaCoz(*sina)
	if err != nil {
		hataYaz("%v", err)
		return cikisKullanim
	}
	for _, s := range sinaOlaylari {
		if (s.ad == "goruntu" || s.ad == "yakalama") && (*kaynak != elkontrol.KaynakSentetik || *goruntuYolu == "") {
			hataYaz("goruntu olayı yalnız --kaynak sentetik ve --goruntu-yolu ile (kamera görüntüsü diske yazılmaz)")
			return cikisKullanim
		}
		if s.ad == "serit" && *gercek {
			hataYaz("serit olayı yalnız alıştırma kipinde (gerçek kipte imleci el kontrolü sürer)")
			return cikisKullanim
		}
	}
	// Kisayollar: her is icin F tuslu ve harfli iki kayit; her kaydin
	// varsayilaninin yedekleri var (elle verilenin yok). Harfli kayit once:
	// dizustunde F tuslari Fn ister. Varsayilanlar ve yedekler kurulu urunle
	// aynidir (elkontrol.VarsayilanKisayolIstekleri).
	istekler := elkontrol.VarsayilanKisayolIstekleri()
	for i, v := range []struct {
		metin, ad string
	}{{*kKapatHarf, "kisayol-kapat-harf"}, {*kPanelHarf, "kisayol-panel-harf"}, {*kKapat, "kisayol-kapat"}, {*kPanel, "kisayol-panel"}} {
		istekler[i].Metin, istekler[i].Verildi = v.metin, verildi[v.ad]
	}
	girdiler, err := elkontrol.KisayolGirdileri(istekler)
	if err != nil {
		hataYaz("%v", err)
		return cikisKullanim
	}
	kapatMetni := "kısayol yok"
	for _, g := range girdiler {
		if g.Is == elkontrol.IsKontrol {
			kapatMetni = g.Istenen.Metin
			break
		}
	}
	if *fareYoksay && (*gercek || *kaynak != elkontrol.KaynakSentetik) {
		hataYaz("--sina-fare-yoksay yalnız alıştırma kipinde ve --kaynak sentetik ile")
		return cikisKullanim
	}
	o := &elOturumu{kip: elkontrol.KipAlistirma, kaynak: *kaynak, senaryo: *senaryo, ayarYolu: *ayarYolu, ayrinti: *ayrinti, t0: time.Now(),
		durumKare: map[string]int64{}, hariciKare: map[string]int64{}, pozKare: map[string]int64{}, kipKare: map[string]int64{}, panelNeden: map[string]int{}}
	if *gercek {
		o.kip = elkontrol.KipGercek
	}
	var oz ozet
	if o.kip == elkontrol.KipGercek {
		fmt.Println("El kontrolü denemesi — kip: GERÇEK GİRDİ (SendInput). Durdurmak: " + kapatMetni + " (kayıtlı kısayollar aşağıda), ✕, Ctrl+C ya da gerçek fareyi kıpırdatın.")
	} else {
		fmt.Println("El kontrolü denemesi — kip: ALIŞTIRMA (fare girdisi gönderilmez; gerçek için --gercek)")
	}

	// Ayar
	ayar := el.Varsayilan()
	if *ayarYolu != "" {
		if a, err := el.Oku(*ayarYolu); err == nil {
			ayar = a
			fmt.Printf("Ayar: %s\n", *ayarYolu)
		} else if errors.Is(err, os.ErrNotExist) {
			fmt.Printf("Ayar: %s yok; varsayılanlar (Kaydet bu dosyaya yazar)\n", *ayarYolu)
		} else {
			hataYaz("%v", err)
			return cikisKullanim
		}
	} else {
		fmt.Println("Ayar: varsayılanlar (kalıcı ayar için --ayar DOSYA)")
	}
	// Asama 13 hareketleri: ayar | hepsi | hicbiri.
	if *hareketler != "ayar" {
		deger := map[string]string{"hepsi": "acik", "hicbiri": "kapali"}[*hareketler]
		for _, h := range []string{"hareket_halka", "hareket_yakinlastir", "hareket_pencere", "hareket_tasi", "hareket_firlat", "hareket_sallama"} {
			ayar[h] = deger
		}
	}
	var acikHareketler []string
	for _, h := range []string{"hareket_halka", "hareket_yakinlastir", "hareket_pencere", "hareket_tasi", "hareket_firlat", "hareket_sallama"} {
		if ayar.Metin(h) == "acik" {
			acikHareketler = append(acikHareketler, strings.TrimPrefix(h, "hareket_"))
		}
	}
	if *bindirme {
		ayar["el_gorunum"] = elkontrol.GorunumBindirme
	} else if *pencereKipi {
		ayar["el_gorunum"] = elkontrol.GorunumPencere
	}
	fmt.Printf("Aşama 13 hareketleri açık: %v (sağ tık %s, sürükleme %s); görünüm %s; mikrofon işareti %s\n", acikHareketler, ayar.Metin("sag_tik"),
		ayar.Metin("surukleme"), elkontrol.Gorunum(ayar), ayar.Metin("mik_isareti"))
	// Masa penceresi yok: mikrofon isaretinin sonucu yalniz gosterilir (deneme
	// geri bildirimi; kurulu urunde masa denetleyicisi).
	var mikrofon elkontrol.MikrofonYurutucu = func(acik bool, neden string) error {
		go func() {
			time.Sleep(120 * time.Millisecond)
			if o.ek != nil {
				o.ek.MasaMikrofonu(acik, !acik)
				o.yaz("DENEME mikrofon: masa penceresi yok; durum yalnız gösterildi (%s)", map[bool]string{true: "açık", false: "KAPALI (el)"}[acik])
			}
		}()
		return nil
	}
	// Gercek kipte kisayollar bu oturumun kendi kumandasiyla (kurulu urunde
	// oturum parcasinin kumandasi); alistirmada yurutucu yok, yalniz yazilir.
	var kisayolYurutucu elkontrol.KisayolYurutucu
	if o.kip == elkontrol.KipGercek {
		km := kumanda.Yeni(kumanda.Ayar{Arka: kumanda.Gercek(), AltYok: true, Gunluk: log.New(os.Stdout, "", log.Lmicroseconds)})
		defer km.Kapat()
		kisayolYurutucu = func(ctx context.Context, k elkontrol.ElKisayolu) error { return km.ElKisayol(ctx, elIstegi(k)) }
	}

	// Varliklar
	var depo *el.Depo
	if o.kaynak == elkontrol.KaynakKamera {
		fmt.Printf("MediaPipe tasks-vision %s (Apache-2.0), model hand_landmarker float16/1 (Apache-2.0)\n", el.MediaPipeSurumu)
		hs, err := el.Hazirla(context.Background(), el.HazirlaAyari{Dizin: *varlikDizini, IndirmeYok: *indirmeYok,
			Gunluk: func(b string, a ...any) { fmt.Printf("  %s\n", fmt.Sprintf(b, a...)) }})
		if err != nil {
			hataYaz("varlıklar hazırlanamadı: %v", err)
			oz.ekle(1, "Varlıklar (indirme, SHA-256)", "çalışmıyor", "%v", err)
			oz.yaz()
			return cikisHata
		}
		depo = hs.Depo
		ne := "önbellekten"
		if len(hs.Indirilen) > 0 {
			ne = "indirildi: " + strings.Join(hs.Indirilen, ", ")
		}
		fmt.Printf("Varlıklar: %s — %d dosya SHA-256 doğrulandı (%v; %s)\n", depo.Dizin, len(depo.Bildirim.Dosyalar), hs.Sure.Round(time.Millisecond), ne)
		oz.ekle(1, "Varlıklar (indirme, SHA-256)", "çalışıyor", "%d dosya doğrulandı, %s; klasör %s", len(depo.Bildirim.Dosyalar), ne, depo.Dizin)
	}

	// Oturum (sunucu, fare koprusu, dinleyici, pencere): elkontrol.
	veri, sil, err := geciciVeri(*veriVer)
	if err != nil {
		hataYaz("%v", err)
		return cikisHata
	}
	var baslangicImlec fare.Nokta
	var bosBekle time.Duration
	if o.kip == elkontrol.KipGercek && o.kaynak == elkontrol.KaynakSentetik {
		bosBekle = 30 * time.Second
	}
	ek, err := elkontrol.Baslat(context.Background(), elkontrol.Ayar{Kip: o.kip, Kaynak: o.kaynak, Senaryo: o.senaryo, ElAyar: ayar, AyarYolu: *ayarYolu,
		Depo: depo, VeriKlasoru: veri, Kisayollar: girdiler, TiklamaYok: *tiklamaYok, FareYoksay: *fareYoksay, FareBosBekle: bosBekle,
		Gelistirici: *gelistirici, Gunluk: o.yaz, PencereGunlugu: log.New(os.Stdout, "", log.Lmicroseconds), Kisayol: kisayolYurutucu, Mikrofon: mikrofon,
		Kancalar: elkontrol.Kancalar{
			Kisayol: func(k elkontrol.ElKisayolu, alistirma bool, err error) {
				s := k.String()
				switch {
				case err != nil:
					s += " → REDDEDİLDİ: " + err.Error()
				case alistirma:
					s += " → alıştırma (gönderilmedi)"
				default:
					s += " → yapıldı"
				}
				o.mu.Lock()
				o.kisayollar = append(o.kisayollar, s)
				o.mu.Unlock()
			},
			Kuruldu: func(ek *elkontrol.Oturum) {
				o.ek = ek
				p := ek.MasaPenceresi()
				dpi := fare.DPIDurumu()
				sanal, _ := fare.SanalEkran()
				pb := pencereSorgula(p.Tutamac())
				fmt.Printf("DPI farkındalığı: süreç %s, iş parçacığı %s; pencere DPI %d\n", dpi.Surec, dpi.IsParcacigi, pb.DPI)
				fmt.Printf("Sanal ekran %v; pencerenin monitörü %v (imleç buna eşlenir); pencere %v; sayfa %s; veri %s\n", sanal, pb.Monitor, pb.Dikdortgen, ek.Adres(), veri)
				baslangicImlec, _ = ek.GercekSurucu().Konum()
				if o.kip == elkontrol.KipGercek && o.kaynak == elkontrol.KaynakSentetik {
					// Sinama yolu monitor ortasindan baslar (goreli kipte beklenen yol
					// buna gore). Ileti isleyicisi kaydedildikten SONRA.
					mon := ek.Ekran().Monitor
					orta := fare.Nokta{X: mon.Sol + (mon.Genislik-1)/2, Y: mon.Ust + (mon.Yukseklik-1)/2}
					_ = ek.GercekSurucu().Tasi(orta, sanal)
					o.mu.Lock()
					o.baslangicGo = &orta
					o.mu.Unlock()
					fmt.Printf("Sınama: imleç monitör ortasına alındı %v (çıkışta %v'ye geri konacak)\n", orta, baslangicImlec)
				}
			},
			Ileti:           o.ileti,
			Kare:            o.kareOncesi,
			KareBitti:       o.kareSonrasi,
			Fare:            o.fareOlayi,
			KullaniciFaresi: o.kullaniciFaresi,
			Vardi:           o.vardi,
			Panel: func(neden string, _ bool) {
				o.mu.Lock()
				o.panelNeden[neden]++
				o.mu.Unlock()
			},
		}})
	if err != nil {
		hataYaz("%v", err)
		sil()
		return cikisHata
	}
	o.ek = ek
	f := ek.Fare()
	defer func() {
		if r := recover(); r != nil {
			f.HepsiniBirak("panik")
			panic(r)
		}
	}()
	tarayiciPID := ek.TarayiciPID()
	kisayolDurum := ek.KisayolDurumu()
	notlar := ek.KisayolNotlari()
	fmt.Println("Kısayollar (bu makinede gerçekten kayıtlı olanlar):")
	for i, ad := range []string{"kapat", "panel"} {
		l := strings.Join(kisayolDurum[ad], ", ")
		if l == "" {
			l = "YOK"
		}
		fmt.Printf("  %-20s %s\n", elkontrol.IsAdi(i)+":", l)
	}
	fmt.Println("  ⚙ ayarlar, ✕ kapat:   pencerenin sağ üst köşesinde (gerçek fareyle ya da el imleciyle tıklanır)")
	for _, n := range notlar {
		if !strings.HasSuffix(n, "kayıtlı") {
			fmt.Printf("  not: %s\n", n)
		}
	}
	if len(kisayolDurum["kapat"]) == 0 {
		fmt.Println("UYARI: el kontrolünü kapatan kısayol YOK; durdurmak için gerçek fareyi kıpırdatın, ✕'e basın ya da Ctrl+C. --kisayol-kapat / --kisayol-kapat-harf ile başka tuş verin.")
	}
	fmt.Println("Fiziksel fare algılayıcısı: WH_MOUSE_LL kuruldu (imzası \"MAES\" olmayan her fare olayı kullanıcınındır)")
	kapandi := false
	bitir := func(neden string) {
		if kapandi {
			return
		}
		kapandi = true
		_ = ek.KapatNeden(neden)
		if tarayiciPID != 0 && !surecBitmesiniBekle(tarayiciPID, 10*time.Second) {
			fmt.Println("uyarı: tarayıcı süreci 10 sn içinde çıkmadı")
		}
		sil()
	}
	defer bitir("çıkış")

	// Bekleme
	sinyal, sinyalIptal := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer sinyalIptal()
	var sureC <-chan time.Time
	if *sure > 0 {
		sureC = time.After(*sure)
	}
	var olcumOnce agacOlcumu
	olcumBasladi := false
	var olcumBaslaC <-chan time.Time
	sinaZaman := make(chan sinaOlayi, len(sinaOlaylari))
	hazirC := ek.Hazir()
	go func() {
		select {
		case <-ek.Hazir():
		case <-time.After(60 * time.Second):
			return
		}
		for _, s := range sinaOlaylari {
			go func(s sinaOlayi) {
				time.Sleep(s.sure)
				sinaZaman <- s
			}(s)
		}
	}()
	durumT := time.NewTicker(time.Second)
	defer durumT.Stop()
	neden := ""
bekle:
	for {
		select {
		case <-sinyal.Done():
			neden = "Ctrl+C / sonlandırma sinyali"
			break bekle
		case <-sureC:
			neden = fmt.Sprintf("--sure %v doldu", *sure)
			break bekle
		case n := <-ek.Cikis():
			neden = n
			break bekle
		case <-hazirC:
			// Kaynak olcumu kararli durumda baslar: acilis isi (golgelendirici
			// derleme, ilk kareler) sayilmasin diye hazirdan 2 sn sonra.
			hazirC = nil
			olcumBaslaC = time.After(2 * time.Second)
		case <-olcumBaslaC:
			olcumBaslaC = nil
			olcumOnce = agacOlc(uint32(os.Getpid()))
			olcumBasladi = true
		case s := <-sinaZaman:
			o.sinaUygula(s, tarayiciPID, *goruntuYolu)
		case <-durumT.C:
			o.durumOzetiYaz()
		}
	}
	o.yaz("çıkılıyor: %s", neden)
	var olcumSonra agacOlcumu
	if olcumBasladi {
		olcumSonra = agacOlc(uint32(os.Getpid()))
	}
	// Gercek kipte son verilen noktanin dogrulamasi ve imlecin geri konmasi.
	if o.kip == elkontrol.KipGercek {
		time.Sleep(50 * time.Millisecond)
		o.imlecDenetle(true)
	}
	bitir(neden)
	fs1 := f.Durum() // kapanistaki birakmadan SONRA
	if o.kip == elkontrol.KipGercek {
		sanal, _ := fare.SanalEkran()
		_ = ek.GercekSurucu().Tasi(baslangicImlec, sanal) // imzali: kendi kancamiz bunu bizim sayar
		time.Sleep(60 * time.Millisecond)
		if k, err := ek.GercekSurucu().Konum(); err == nil {
			fmt.Printf("İmleç başlangıç yerine kondu: %v → şimdi %v\n", baslangicImlec, k)
		}
	}
	o.ozetYaz(&oz, fs1, olcumOnce, olcumSonra, olcumBasladi, tarayiciPID, veri, *veriVer != "", neden)
	for _, m := range oz.m {
		if m.sonuc == "çalışmıyor" {
			return cikisHata
		}
	}
	return cikisTamam
}

// ------------------------------------------------------------ kancalar (olcum)

// ileti, cekirdegin isledigi her sayfa iletisinin olcum kopyasidir.
func (o *elOturumu) ileti(i masa.Ileti) {
	switch i.T {
	case "el_yuklendi":
		var y el.Yuklendi
		_ = json.Unmarshal(i.Veri, &y)
		o.mu.Lock()
		o.yuklendi = &y
		o.mu.Unlock()
	case "el_hazir":
		var h el.Hazir
		_ = json.Unmarshal(i.Veri, &h)
		o.mu.Lock()
		o.hazir = &h
		o.mu.Unlock()
	case "el_hata":
		var h el.Hata
		_ = json.Unmarshal(i.Veri, &h)
		o.mu.Lock()
		o.hatalar = append(o.hatalar, h)
		o.mu.Unlock()
	case "el_istatistik":
		var s el.Istatistik
		if json.Unmarshal(i.Veri, &s) == nil {
			o.mu.Lock()
			o.ist = &s
			o.mu.Unlock()
		}
	case "senaryo":
		var s el.SenaryoBilgi
		_ = json.Unmarshal(i.Veri, &s)
		o.mu.Lock()
		o.senaryoBilgi = &s
		o.senaryoZaman = time.Now()
		o.mu.Unlock()
	case "senaryo_bitti":
		var s el.SenaryoBitti
		_ = json.Unmarshal(i.Veri, &s)
		o.mu.Lock()
		o.senaryoBitti = &s
		o.mu.Unlock()
	case "dugme_bolgesi":
		b, var_ := o.ek.DugmeBolgesi()
		o.mu.Lock()
		ilk := var_ && !o.bolgeYazildi
		o.bolgeYazildi = o.bolgeYazildi || var_
		o.mu.Unlock()
		if p := o.ek.MasaPenceresi(); ilk && p != nil {
			ist, _ := istemciEkran(p.Tutamac())
			o.yaz("⚙ ✕ şeridi: CSS (%.1f,%.1f %.1fx%.1f) × DPR %.2f → ekran %v (pencere istemci alanı %v)", b.X, b.Y, b.Genislik, b.Yukseklik, b.DPR,
				masa.BolgeEkran(ist, masa.Bolge{X: b.X, Y: b.Y, Genislik: b.Genislik, Yukseklik: b.Yukseklik}, b.DPR), ist)
		}
	}
}

// kareOncesi, her kare uygulanmadan once: gercek kip dogrulamasi ve sayaclar.
func (o *elOturumu) kareOncesi(k el.Kare, imlec *el.Nokta) {
	t0 := time.Now()
	yumusak := o.ek.ElAyari().Metin("yumusatma") == "acik"
	if o.kip == elkontrol.KipGercek && !yumusak {
		o.imlecDenetle(false)
	}
	kontrol := o.ek.Kontrol()
	o.mu.Lock()
	defer o.mu.Unlock()
	o.kareSayisi++
	o.sonKare = t0
	o.durumKare[k.Durum]++
	if k.Eller > 0 {
		o.elKare++
		o.pozKare[k.Poz]++
	}
	if k.Hedef != nil {
		o.hedefKutu = o.hedefKutu.ekle(k.Hedef.X, k.Hedef.Y)
	}
	if k.Harici != "" {
		o.hariciKare[k.Harici]++
		if k.Harici == "fare" && o.ilkHariciFare.IsZero() {
			o.ilkHariciFare = t0
		}
		if k.Harici == "kapali" && o.ilkHariciKapali.IsZero() {
			o.ilkHariciKapali = t0
		}
	}
	if !kontrol && k.Hedef != nil {
		o.hedefliKapaliKare++
	}
	simdiEtkin := k.Durum == "ETKIN" && k.Harici == "" && k.Hedef != nil
	if simdiEtkin && !o.oncekiEtkin && imlec != nil {
		b := *imlec
		o.etkinBas = &b
	}
	o.oncekiEtkin = simdiEtkin
	if k.Kip != "" {
		o.kipKare[k.Kip]++
	}
	if k.Kavrama {
		o.kavramaKare++
	}
	if k.Kenar {
		o.kenarKare++
	}
	o.gelenEylem = append(o.gelenEylem, k.Eylemler...)
	for _, e := range k.Eylemler {
		if e.T != "bas" && e.T != "birak" && e.T != "tekerlek" {
			o.bilinmeyenEylem++
		}
	}
}

// kareSonrasi, Go'daki isleme suresidir.
func (o *elOturumu) kareSonrasi(_ el.Kare, us float64) {
	o.mu.Lock()
	if len(o.goIsleme) < 100000 {
		o.goIsleme = append(o.goIsleme, us)
	}
	o.mu.Unlock()
}

// vardi (gercek kip): ara deger hedefe vardiktan sonraki adimda gercek imlec
// hedefle karsilastirilir.
func (o *elOturumu) vardi(d fare.Nokta) {
	if o.kip != elkontrol.KipGercek {
		return
	}
	if k, err := o.ek.Okuyucu().Konum(); err == nil && !o.ek.Fare().Durum().Duraklatildi {
		o.mu.Lock()
		o.imlecHatalari = append(o.imlecHatalari, math.Hypot(float64(k.X-d.X), float64(k.Y-d.Y)))
		o.mu.Unlock()
	}
}

// imlecDenetle (gercek kip): bir onceki karede verilen hedefle gercek imleci
// karsilastirir (SendInput esyakit degildir; bir kare sonra okunur).
func (o *elOturumu) imlecDenetle(son bool) {
	o.mu.Lock()
	v, z := o.sonVerilen, o.sonVerilenZ
	o.mu.Unlock()
	if v == nil || (!son && time.Since(z) < 15*time.Millisecond) || o.ek.Fare().Durum().Duraklatildi {
		return
	}
	k, err := o.ek.Okuyucu().Konum()
	if err != nil {
		return
	}
	h := math.Hypot(float64(k.X-v.X), float64(k.Y-v.Y))
	o.mu.Lock()
	o.imlecHatalari = append(o.imlecHatalari, h)
	o.sonVerilen = nil
	o.mu.Unlock()
}

func (o *elOturumu) fareOlayi(e fare.Olay) {
	o.mu.Lock()
	defer o.mu.Unlock()
	etiket := "ALIŞTIRMA"
	if o.kip == elkontrol.KipGercek {
		etiket = "GERÇEK"
	}
	if o.fareBitis.After(e.Zaman) && e.Tur == fare.OlayHareket {
		o.duraklamaHareket++
	}
	switch e.Tur {
	case fare.OlayHareket:
		o.hareketSayi++
		n := e.Nokta
		o.sonVerilen, o.sonVerilenZ = &n, e.Zaman
		if o.kip == elkontrol.KipGercek && len(o.verilenler) < 100000 {
			o.verilenler = append(o.verilenler, zamanliNokta{e.Zaman, n})
		}
		if o.ayrinti {
			ek := ""
			if e.Sinirlandi {
				ek += " (hız sınırı)"
			}
			if e.Kirpildi {
				ek += " (kırpıldı)"
			}
			fmt.Printf("%s %s imleç → %v%s\n", o.gecen(), etiket, e.Nokta, ek)
		}
	case fare.OlayTekerlek:
		o.uygulananEylem = append(o.uygulananEylem, el.Eylem{T: "tekerlek", DY: e.DY, DX: e.DX})
		if o.tekerlekSayi > 0 && (o.tekerlekToplam < 0) != (e.DY < 0) {
			o.tekerlekYazKilitli(etiket)
		}
		o.tekerlekToplam += e.DY
		o.tekerlekSayi++
	case fare.OlayBas, fare.OlayBirak:
		o.tekerlekYazKilitli(etiket)
		ad := map[fare.OlayTuru]string{fare.OlayBas: "BAS", fare.OlayBirak: "BIRAK"}[e.Tur]
		o.uygulananEylem = append(o.uygulananEylem, el.Eylem{T: map[fare.OlayTuru]string{fare.OlayBas: "bas", fare.OlayBirak: "birak"}[e.Tur], D: e.Dugme.String()})
		ek := ""
		if e.Neden != "" {
			ek = " — " + e.Neden
			if strings.HasPrefix(e.Neden, "bekçi") {
				o.bekciOlaylari = append(o.bekciOlaylari, e.Zaman)
			}
			o.emniyetBirak = append(o.emniyetBirak, zamanliNeden{e.Zaman, e.Neden})
			if e.Neden == "kapanış" {
				o.kapanisBirakma++
			}
		}
		fmt.Printf("%s %s eylem: %s %s %v%s\n", o.gecen(), etiket, e.Dugme, ad, e.Nokta, ek)
	case fare.OlayEngellendi:
		if o.ayrinti || !errors.Is(e.Hata, fare.ErrDuraklatildi) {
			fmt.Printf("%s engellendi: %s\n", o.gecen(), e.Neden)
		}
	case fare.OlayHata:
		fmt.Printf("%s FARE HATASI: %v\n", o.gecen(), e.Hata)
	}
}

func (o *elOturumu) tekerlekYazKilitli(etiket string) {
	if o.tekerlekSayi == 0 {
		return
	}
	fmt.Printf("%s %s eylem: tekerlek toplam %+d (%d olay)\n", o.gecen(), etiket, o.tekerlekToplam, o.tekerlekSayi)
	o.tekerlekToplam, o.tekerlekSayi = 0, 0
}

// kullaniciFaresi, cekirdegin gercek fare duraklatmasinin olcum kopyasidir.
func (o *elOturumu) kullaniciFaresi(ev fare.FareOlayi, yeni bool, sure time.Duration) {
	o.mu.Lock()
	o.fareBitis = ev.Zaman.Add(sure)
	if yeni {
		o.fareBolumu++
	}
	o.mu.Unlock()
}

// istemciEkran, pencerenin istemci alaninin ekran dikdortgenidir (fiziksel
// piksel; surec DPI farkinda v2). Herhangi bir is parcacigindan cagrilabilir.
func istemciEkran(h uintptr) (masa.Dikdortgen, bool) {
	if h == 0 {
		return masa.Dikdortgen{}, false
	}
	var r w32rect
	if ok, _, _ := pGetClientRect.Call(h, uintptr(unsafe.Pointer(&r))); ok == 0 {
		return masa.Dikdortgen{}, false
	}
	var n struct{ X, Y int32 }
	if ok, _, _ := pClientToScreen.Call(h, uintptr(unsafe.Pointer(&n))); ok == 0 {
		return masa.Dikdortgen{}, false
	}
	return masa.Dikdortgen{Sol: int(n.X), Ust: int(n.Y), Sag: int(n.X + r.Sag), Alt: int(n.Y + r.Alt)}, true
}

// ------------------------------------------------------------ durum satiri

func (o *elOturumu) durumOzetiYaz() {
	o.mu.Lock()
	defer o.mu.Unlock()
	if o.ist == nil || time.Since(o.t0) < 2*time.Second || int(time.Since(o.t0).Seconds())%2 != 0 {
		return
	}
	o.tekerlekYazKilitli(map[bool]string{true: "GERÇEK", false: "ALIŞTIRMA"}[o.kip == elkontrol.KipGercek])
	s := o.ist
	g := func(ad string) el.Dagilim { return s.Gecikme[ad] }
	durum := "?"
	var en int64
	for d, n := range o.durumKare {
		if n > en {
			durum, en = d, n
		}
	}
	fmt.Printf("%s %.1f kare/sn (kamera %.1f, atlanan %d) · kamera→işlem %.1f ms · model %.1f ms (p95 %.1f) · kamera→Go %.1f ms (p95 %.1f) · gidiş-dönüş %.2f ms · el görülen kare %d · eylem %d · imleç hareketi %d · çoğunluk durum %s\n",
		o.gecen(), s.FPS, s.KameraFPS, s.Atlanan, g("yakalama").Ort, g("model").Ort, g("model").P95, g("toplam").Ort, g("toplam").P95, g("gidis_donus").Ort, o.elKare, len(o.gelenEylem), o.hareketSayi, durum)
}
