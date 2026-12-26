//go:build windows

package main

// masa-dene zincir: Asama 7.5 gelistirme komutu. Masa denetleyicisinin
// tamamini (alkis dinleyicisi → yerel vekil → masa penceresi → karsilama →
// konusma → kapanis) kurulu servisin DISINDA, deneme kimligiyle ve yerel bir
// merkeze karsi calistirir. Servisin yerini konsol kipindeki ajan istemcisi
// alir (bilet kaynagi); oturum borusu, kurulu servisin borulari ve veri
// klasorleri kullanilmaz. Yerel yigin: go run ./araclar/masa-yigin.

import (
	"bufio"
	"context"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"io"
	"log"
	"math"
	"os"
	"os/signal"
	"path/filepath"
	"runtime"
	"strings"
	"sync"
	"syscall"
	"time"
	"unsafe"

	"golang.org/x/sys/windows"

	"github.com/ubden/maestro/ajan/istemci"
	"github.com/ubden/maestro/ajan/kurulum"
	"github.com/ubden/maestro/ajan/masa"
	"github.com/ubden/maestro/ajan/masadenet"
	"github.com/ubden/maestro/ajan/masavekil"
	"github.com/ubden/maestro/ajan/oturumipc"
	"github.com/ubden/maestro/ajan/ses"
	"github.com/ubden/maestro/ajan/tepsi"
	"github.com/ubden/maestro/protokol"
	"github.com/ubden/maestro/surum"
)

const masaDeneZincirKullanim = `Kullanım: maestro-ajan-istemci masa-dene zincir --merkez URL --kimlik DİZİN [seçenekler]   (geliştirme, Aşama 7.5)

Masa denetleyicisinin tamamını (çift alkış → yerel vekil → masa penceresi → karşılama → konuşma →
kapanış) kurulu servisin DIŞINDA, deneme kimliğiyle çalıştırır. Kimlik önce o merkeze kaydedilmiş
olmalı; yerel yığın (merkez + gerçek panel, sahte TTS/Claude): go run ./araclar/masa-yigin

  --merkez URL         merkez (http://127.0.0.1:PORT/pwa/ajan; boş: kimlikteki)
  --kimlik DİZİN       deneme kimliğinin klasörü (kurulu servisin klasörü reddedilir)
  --veri DİZİN         WebView2 profili ve masa kaydı (boş: geçici, çıkışta silinir)
  --alkis=false        gerçek mikrofonla alkış dinleme (varsayılan açık); kapalıysa yalnız "a" ile açılır
  --tepsi              tepsi simgesi ve menüsü (kurulu ajanın simgesinin yanında ikinci bir simge)
  --dongu N            N kez otomatik aç/kapat (karşılama beklenir), her döngüde kaynak ölçümü
  --olcum              boşta dinleme / pencere açık / kapandıktan sonra CPU ve bellek ölçümü
  --birlikte           pencere açıkken ayrı bir tani dinleyicisi de mikrofonu yakalasın (paylaşım denemesi)
  --ses-kanca          sayfada WebAudio çalmalarını say (ses yolu doğrulaması; yalnız geliştirme)
  --mik-dene           sayfa açılınca aynı kökenden mikrofonu açıp saniyede bir seviyesini bildirsin
                       (yerel yığında VAD dosyaları yok; konsol sayfası mikrofonu kendisi açamaz)
  --sure SÜRE          bu süre sonunda çık
  --gelistirici        pencerede F12
  --saydamlik          karşılama gelince pencerenin saydamlığını ölç (sarı zemin üstünde piksel oranı,
                       masa kipi ve sayfa arka planı); --dongu ile ilk döngüde

Masa günlüğü (kurulu ajandaki %LOCALAPPDATA%\Maestro\masa\gunluk.txt gibi): <veri>\gunluk.txt

Klavye (Enter ile): a = pencereyi aç, k = kapat, d = dinlemeyi duraklat/sürdür, s = durum, o = ölçüm, q = çık
`

// zincirOturumu, gelistirme komutunun durumudur.
type zincirOturumu struct {
	t0 time.Time
	dn *masadenet.Denetleyici

	mu       sync.Mutex
	p        *masa.Pencere
	ileti    *iletiKutusu
	izinler  []masa.IzinIstegi
	engeller []masa.Engel
	sesler   int
	sesSure  float64

	saydamlik bool
}

func (z *zincirOturumu) yaz(bicim string, arg ...any) {
	fmt.Printf("[%7.2f sn] %s\n", time.Since(z.t0).Seconds(), fmt.Sprintf(bicim, arg...))
}

// mikDenemesi, sayfanin kokeninden mikrofonu acar ve saniyede bir RMS
// seviyesini (dBFS) bildirir (yalniz gelistirme: izin ve paylasim denemesi).
const mikDenemesi = `(() => { if (window.top !== window) return;
  addEventListener('load', async () => {
    const yolla = (v) => { try { window.chrome.webview.postMessage({ t: 'masa_mik_seviye', veri: v }); } catch (e) {} };
    try {
      const s = await navigator.mediaDevices.getUserMedia({ audio: true });
      const ac = new AudioContext(), an = ac.createAnalyser(); an.fftSize = 2048;
      ac.createMediaStreamSource(s).connect(an);
      const b = new Float32Array(an.fftSize);
      yolla({ ok: true, iz: s.getAudioTracks().map(t => t.label).join(',') });
      setInterval(() => { an.getFloatTimeDomainData(b); let t = 0; for (const x of b) t += x * x; yolla({ db: Math.round(10 * Math.log10(t / b.length + 1e-12)) }); }, 1000);
    } catch (e) { yolla({ ok: false, hata: e.name }); }
  });
})();`

// sesKancasi, sayfadaki WebAudio calmalarini pencere sahibine bildirir
// (yalniz gelistirme; kurulu ajan eklemez).
const sesKancasi = `(() => { if (window.top !== window || !window.AudioBufferSourceNode) return;
  const ilk = AudioBufferSourceNode.prototype.start;
  AudioBufferSourceNode.prototype.start = function (...a) {
    try { window.chrome.webview.postMessage({ t: 'masa_ses', veri: { sure: this.buffer ? this.buffer.duration : 0, durum: this.context.state } }); } catch (e) {}
    return ilk.apply(this, a);
  };
})();`

func masaDeneZincir(arg []string) int {
	fs := flag.NewFlagSet("masa-dene zincir", flag.ContinueOnError)
	fs.Usage = func() { fmt.Fprint(os.Stderr, masaDeneZincirKullanim) }
	merkezAdr := fs.String("merkez", "", "merkez adresi")
	kimlikDiz := fs.String("kimlik", "", "deneme kimliğinin klasörü")
	veriVer := fs.String("veri", "", "WebView2 profili ve masa kaydı")
	alkisAcik := fs.Bool("alkis", true, "gerçek mikrofonla alkış dinleme")
	tepsiAc := fs.Bool("tepsi", false, "tepsi simgesi")
	dongu := fs.Int("dongu", 0, "otomatik aç/kapat sayısı")
	olcum := fs.Bool("olcum", false, "kaynak ölçümü")
	birlikte := fs.Bool("birlikte", false, "tani dinleyicisi pencere açıkken de yakalasın")
	sesKanca := fs.Bool("ses-kanca", false, "WebAudio çalmalarını say")
	mikDene := fs.Bool("mik-dene", false, "sayfa mikrofon seviyesi bildirsin")
	sure := fs.Duration("sure", 0, "bu süre sonunda çık")
	gelistirici := fs.Bool("gelistirici", false, "F12")
	saydamlik := fs.Bool("saydamlik", false, "saydamlık ölçümü")
	if k, tamam := ayristir(fs, arg); !tamam {
		return k
	}
	if *kimlikDiz == "" {
		fmt.Fprint(os.Stderr, masaDeneZincirKullanim)
		return cikisKullanim
	}
	dizin, err := filepath.Abs(*kimlikDiz)
	if err != nil {
		hataYaz("%v", err)
		return cikisKullanim
	}
	if oturumipc.YolEsit(dizin, kurulum.VarsayilanVeriDizini()) {
		hataYaz("kurulu servisin kimlik klasörü kullanılamaz (%s)", dizin)
		return cikisKullanim
	}
	k, err := istemci.KimlikOku(dizin)
	if err != nil {
		hataYaz("deneme kimliği okunamadı: %v", err)
		return cikisHata
	}
	hedef := k.Merkez
	if *merkezAdr != "" {
		hedef = *merkezAdr
	}
	veri, sil, err := geciciVeri(*veriVer)
	if err != nil {
		hataYaz("%v", err)
		return cikisHata
	}
	defer sil()
	zincirVeri = filepath.Join(veri, "webview2")
	if oturumipc.YolEsit(veri, masadenet.VarsayilanKlasor()) {
		hataYaz("kurulu ajanın masa klasörü kullanılamaz (%s)", veri)
		return cikisKullanim
	}

	z := &zincirOturumu{t0: time.Now(), ileti: &iletiKutusu{}, saydamlik: *saydamlik}
	// Kurulu ajandaki gibi masa gunlugu (veri\gunluk.txt) + ekran.
	var gunlukYazici io.Writer = os.Stdout
	if tg, err := masadenet.TaniGunlugu(veri); err == nil {
		defer tg.Kapat()
		gunlukYazici = io.MultiWriter(os.Stdout, tg)
		fmt.Printf("masa günlüğü: %s\n", tg.Yol())
	}
	gunluk := log.New(gunlukYazici, "", log.Ltime|log.Lmicroseconds)
	ist := istemci.Yeni(istemci.Ayar{
		VeriDizini: dizin, Surum: surum.Surum, Gunluk: log.New(os.Stdout, "ajan: ", log.Ltime),
		Yonlendir: func(string, json.RawMessage) (istemci.Yurutucu, bool) {
			return func(_ context.Context, _ json.RawMessage, cikti istemci.CiktiYaz) (int, string, any) {
				cikti(protokol.AkisErr, "masa-dene zincir ajanı görev çalıştırmaz\n")
				return -1, protokol.HataDesteklenmiyor, nil
			}, true
		},
	})
	ctx, iptal := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer iptal()
	istCtx, istIptal := context.WithCancel(context.Background())
	istBitti := make(chan error, 1)
	go func() { istBitti <- ist.Calistir(istCtx) }()
	defer func() {
		_ = ist.Veda(protokol.VedaDurduruldu, 0)
		istIptal()
		<-istBitti
	}()
	oturumNo := oturumipc.GecerliOturum()
	biletci := func(ctx context.Context, yenile string) (masavekil.Bilet, error) {
		y, err := ist.MasaBiletIste(ctx, oturumNo, yenile)
		if err != nil {
			return masavekil.Bilet{}, &masavekil.BiletHatasi{Kod: protokol.HataCevrimdisi, Aciklama: err.Error()}
		}
		if y.Hata != "" {
			return masavekil.Bilet{}, &masavekil.BiletHatasi{Kod: y.Hata}
		}
		return masavekil.Bilet{Deger: y.Bilet, Sure: time.Duration(y.SureSn) * time.Second, Merkez: hedef}, nil
	}
	onb := masadenet.YeniBiletOnbellegi(biletci)

	var ekBetik []string
	if *sesKanca {
		ekBetik = append(ekBetik, sesKancasi)
	}
	if *mikDene {
		ekBetik = append(ekBetik, mikDenemesi)
	}
	var tani *ses.Dinleyici
	tepsiK := make(chan tepsi.MasaGosterim, 1)
	a := masadenet.Ayar{
		Vekil: masadenet.GercekVekilDonusumlu(onb, gunluk, func(neden string) {
			if z.dn != nil {
				z.dn.SayfaDegisti(neden)
			}
		}),
		GirisDenetle: masadenet.GirisDenetleyici(onb, nil),
		Pencere: masadenet.GercekPencere(masadenet.PencereSecenekleri{
			VeriKlasoru: filepath.Join(veri, "webview2"), Gunluk: gunluk, Gelistirici: *gelistirici, EkBetikler: ekBetik,
			Izin: func(i masa.IzinIstegi) {
				z.mu.Lock()
				z.izinler = append(z.izinler, i)
				z.mu.Unlock()
				z.yaz("izin: %s %s → %v%s", i.Tur, i.Koken, i.Verildi, map[bool]string{true: " (iframe)"}[i.Cerceve])
			},
			Engel: func(e masa.Engel) {
				z.mu.Lock()
				z.engeller = append(z.engeller, e)
				z.mu.Unlock()
				z.yaz("engellendi: %s %s", e.Tur, e.Adres)
			},
			Ileti: func(i masa.Ileti) {
				z.ileti.koy(i)
				switch i.T {
				case "masa_ses":
					var v struct{ Sure float64 }
					_ = json.Unmarshal(i.Veri, &v)
					z.mu.Lock()
					z.sesler++
					z.sesSure += v.Sure
					z.mu.Unlock()
					z.yaz("sayfa WebAudio ile %.2f sn ses çaldı %s", v.Sure, string(i.Veri))
				case "masa_bolge", "masa_tani":
				case "masa_mik_seviye":
					ek := ""
					if tani != nil {
						d := tani.Durum()
						ek = fmt.Sprintf(" | tanı dinleyicisi (WASAPI, aynı anda): çalışıyor %v, seviye %.0f dBFS, paket %d", d.Calisiyor, d.SeviyeDbFS, d.Paket)
					}
					z.yaz("sayfa mikrofonu: %s%s", string(i.Veri), ek)
				default:
					z.yaz("sayfa → pencere sahibi: %s %s", i.T, string(i.Veri))
				}
			},
			Kuruldu: func(p *masa.Pencere) {
				z.mu.Lock()
				z.p = p
				z.mu.Unlock()
			},
		}),
		AyarOku:   masadenet.AyarOkuyucu(onb, nil),
		BiletUnut: func() { onb.Unut("") },
		Kayitci:   masadenet.DosyaKayitci{Yol: filepath.Join(veri, "ayar.json")},
		Bildir: func(m string) {
			z.yaz("BİLDİRİM: %s", m)
			if *tepsiAc {
				_ = tepsi.Bildir("Maestro masa (deneme)", m)
			}
		},
		Durum: func(d masadenet.Durum) {
			z.yaz("durum: %s — %s (dinliyor %v, pencere %v, mikrofon %v, hassasiyet %d)", d.Kip, d.Aciklama, d.Dinliyor, d.Pencere, d.Mikrofon, d.Hassasiyet)
			sonMasaGonder(tepsiK, tepsiGosterimi(d))
			if *birlikte && tani != nil {
				if d.Pencere {
					tani.Surdur()
				} else {
					tani.Duraklat()
				}
			}
		},
		Gunluk: gunluk,
	}
	if *alkisAcik {
		a.Dinleyici = masadenet.GercekDinleyici(gunluk)
	} else {
		a.Dinleyici = func(masadenet.DinleyiciIstegi, func()) (masadenet.Dinleyici, error) { return yokDinleyici{}, nil }
	}
	if *birlikte {
		// Tani dinleyicisi: yalniz pencere acikken calisir; sayfanin mikrofonuyla
		// ayni anda WASAPI paylasimli yakalamanin calistigini olcer.
		tani, _ = ses.Baslat(ses.DinleyiciAyari{Duraklatilmis: true, Algilandi: func(al ses.Algilama) { z.yaz("tani dinleyicisi: %v", al) }})
		defer tani.Durdur()
	}
	z.dn = masadenet.Baslat(a)
	defer z.dn.Durdur()
	izDur, err := masadenet.OturumIzle(z.dn.Kilit)
	if err != nil {
		z.yaz("oturum izleyicisi kurulamadı: %v", err)
	} else {
		defer izDur()
	}
	// Servisin yerine: ajanin baglantisi denetleyiciye bildirilir.
	go func() {
		son := -1
		for {
			b := 0
			if ist.Bagli() {
				b = 1
			}
			if b != son {
				son = b
				z.dn.ServisDurumu(masadenet.ServisBilgisi{Bagli: true, MerkezBagli: b == 1, Ajan: k.AjanID})
			}
			select {
			case <-ctx.Done():
				return
			case <-time.After(300 * time.Millisecond):
			}
		}
	}()
	if *tepsiAc {
		ta := tepsi.Ayar{Surum: surum.Surum + " (masa-dene)", Masa: &tepsi.MasaAyari{Gosterimler: tepsiK, Islem: func(i tepsi.MasaIslemi) {
			go func() {
				switch i {
				case tepsi.MasaDuraklat:
					z.dn.Duraklat(true)
				case tepsi.MasaSurdur:
					z.dn.Duraklat(false)
				case tepsi.MasaAc:
					z.dn.AcNedenli(masadenet.AcilisGelistirme)
				case tepsi.MasaKapat:
					z.dn.Kapat()
				}
			}()
		}}}
		gk := make(chan tepsi.Gosterim, 1)
		bitir := make(chan struct{})
		go func() {
			runtime.LockOSThread() // systray kendi is parcacigini ister
			tepsi.Calistir(ta, gk, bitir)
		}()
		defer close(bitir)
		go func() {
			for {
				gk <- tepsi.Gosterim{Servis: true, Durum: &oturumipc.Durum{Surum: surum.Surum, Bagli: ist.Bagli(), AjanID: k.AjanID, Ad: k.Ad, Merkez: hedef}}
				select {
				case <-ctx.Done():
					return
				case <-time.After(2 * time.Second):
				}
			}
		}()
	}
	z.yaz("merkez %s, ajan %s, WebView2/kayıt %s; alkış %v. Komutlar: a k d s o q", hedef, k.AjanID, veri, *alkisAcik)

	var zaman <-chan time.Time
	if *sure > 0 {
		zaman = time.After(*sure)
	}
	if *dongu > 0 || *olcum {
		bitti := make(chan int, 1)
		go func() { bitti <- z.otomatik(*dongu, *olcum) }()
		select {
		case kod := <-bitti:
			return kod
		case <-ctx.Done():
			return cikisTamam
		}
	}
	satirlar := make(chan string)
	go func() {
		s := bufio.NewScanner(os.Stdin)
		for s.Scan() {
			satirlar <- strings.TrimSpace(s.Text())
		}
	}()
	for {
		select {
		case <-ctx.Done():
			return cikisTamam
		case <-zaman:
			return cikisTamam
		case s := <-satirlar:
			switch s {
			case "a":
				z.dn.AcNedenli(masadenet.AcilisGelistirme)
			case "k":
				z.dn.Kapat()
			case "d":
				z.dn.Duraklat(!z.dn.Durum().Duraklatildi)
			case "s":
				z.yaz("%+v; bilet alımı %d", z.dn.Durum(), onb.Alinan())
			case "o":
				o1 := agacOlc(uint32(os.Getpid()))
				time.Sleep(10 * time.Second)
				o2 := agacOlc(uint32(os.Getpid()))
				z.yaz("10 sn: CPU %.2f%% (bir çekirdek; TSC %.2f%%), özel bellek %.1f MiB, %d süreç", cpuYuzdesi(o1, o2), donguYuzdesi(o1, o2), mib(o2.ozel), len(o2.adlar))
			case "q":
				return cikisTamam
			}
		}
	}
}

// yokDinleyici, --alkis=false icin mikrofonsuz dinleyicidir.
type yokDinleyici struct{}

func (yokDinleyici) Durdur() {}
func (yokDinleyici) Durum() ses.Durum {
	return ses.Durum{Calisiyor: true, Aygit: "(yok: --alkis=false)"}
}

// pencereBekle, pencerenin acilip karsilamanin gelmesini bekler: sayfadaki
// "söylenen" satiri karsilama metnini gosterene dek (en cok sure).
func (z *zincirOturumu) pencereBekle(sure time.Duration) (string, error) {
	son := time.Now().Add(sure)
	for time.Now().Before(son) {
		if d := z.dn.Durum(); d.Kip == protokol.MasaDurumPencere {
			z.mu.Lock()
			p := z.p
			z.mu.Unlock()
			if p != nil {
				s, err := p.Calistir(`(document.getElementById('masaSoylenen') || {}).textContent || ''`)
				if err == nil && strings.Contains(s, "Merhaba") {
					var m string
					_ = json.Unmarshal([]byte(s), &m)
					return m, nil
				}
			}
		}
		time.Sleep(100 * time.Millisecond)
	}
	return "", errors.New("karşılama gelmedi")
}

// saydamlikOlc (--saydamlik), acik masa penceresinin saydamligini olcer:
// pencerenin altina (ustune acilip sonra masa penceresi yeniden en uste
// alinarak) sari bir zemin konur; zemin rengini gosteren piksellerin orani
// saydam kalan alani verir (opak pencerede ~%0). Sayfanin masa kipi ve
// govde arka plani da okunur.
func (z *zincirOturumu) saydamlikOlc() {
	z.mu.Lock()
	p := z.p
	z.mu.Unlock()
	if p == nil {
		z.yaz("SAYDAMLIK: pencere yok")
		return
	}
	dom, _ := p.Calistir(`JSON.stringify({masa: document.documentElement.dataset.masa || '', html: getComputedStyle(document.documentElement).backgroundColor, govde: getComputedStyle(document.body).backgroundColor, masaGorunur: !!document.getElementById('masa') && !document.getElementById('masa').hidden, durum: ((document.getElementById('masaDurum') || {}).textContent || '').trim()})`)
	var ds string
	_ = json.Unmarshal([]byte(dom), &ds)
	d, err := p.Dikdortgen()
	if err != nil {
		z.yaz("SAYDAMLIK: dikdörtgen: %v", err)
		return
	}
	bilgi := pencereSorgula(p.Tutamac())
	renk := [3]float64{250, 200, 40}
	kapat, err := zeminAc(d, 250, 200, 40)
	if err != nil {
		z.yaz("SAYDAMLIK: zemin açılamadı: %v", err)
		return
	}
	time.Sleep(400 * time.Millisecond)
	taban, e1 := ekranYakala(d)
	_ = p.Goster() // masa penceresi yeniden en uste
	time.Sleep(400 * time.Millisecond)
	olc, e2 := ekranYakala(d)
	kapat()
	if e1 != nil || e2 != nil {
		z.yaz("SAYDAMLIK: yakalanamadı: %v %v", e1, e2)
		return
	}
	tb := bolgeOrtalama(taban, pikselBolge{0, 0, taban.g, taban.y})
	n, zeminli := 0, 0
	for y := 0; y < olc.y; y++ {
		for x := 0; x < olc.g; x++ {
			r, g, b := olc.rgb(x, y)
			if math.Abs(r-renk[0]) <= 8 && math.Abs(g-renk[1]) <= 8 && math.Abs(b-renk[2]) <= 8 {
				zeminli++
			}
			n++
		}
	}
	oran := float64(zeminli) / float64(max(n, 1))
	const wsExLayered, wsExTransparent = 0x80000, 0x20
	z.yaz("SAYDAMLIK: pencere %v, ex stil 0x%X (LAYERED %v, TRANSPARENT %v); zemin %.0f,%.0f,%.0f; zemin rengini gösteren piksel %%%.1f (%d/%d); sayfa %s",
		d, bilgi.ExStil, bilgi.ExStil&wsExLayered != 0, bilgi.ExStil&wsExTransparent != 0, tb[0], tb[1], tb[2], 100*oran, zeminli, n, ds)
	switch {
	case oran >= 0.5:
		z.yaz("SAYDAMLIK: SAYDAM (pencerenin %%%.0f'ında alttaki zemin görünüyor)", 100*oran)
	case oran < 0.05:
		z.yaz("SAYDAMLIK: OPAK (alttaki zemin görünmüyor)")
	default:
		z.yaz("SAYDAMLIK: kısmen saydam (%%%.0f)", 100*oran)
	}
}

// webview2Sayisi, komut satirinda verilen klasoru tasiyan msedgewebview2.exe
// sureclerinin sayisidir (bu calismanin profili).
func webview2Sayisi(klasor string) int {
	snap, err := windows.CreateToolhelp32Snapshot(windows.TH32CS_SNAPPROCESS, 0)
	if err != nil {
		return -1
	}
	defer windows.CloseHandle(snap)
	var e windows.ProcessEntry32
	e.Size = uint32(unsafe.Sizeof(e))
	n := 0
	for err := windows.Process32First(snap, &e); err == nil; err = windows.Process32Next(snap, &e) {
		if !strings.EqualFold(windows.UTF16ToString(e.ExeFile[:]), "msedgewebview2.exe") {
			continue
		}
		if strings.Contains(strings.ToLower(komutSatiri(e.ProcessID)), strings.ToLower(klasor)) {
			n++
		}
	}
	return n
}

var pGetProcessHandleCount = mdKernel32.NewProc("GetProcessHandleCount")

func tutamacSayisi() uint32 {
	var n uint32
	pGetProcessHandleCount.Call(uintptr(windows.CurrentProcess()), uintptr(unsafe.Pointer(&n)))
	return n
}

// otomatik, --dongu ve --olcum: aç/kapat dongusu ve kaynak olcumu.
func (z *zincirOturumu) otomatik(dongu int, olcum bool) int {
	// Ilk ayar okunsun, dinleme baslasin.
	son := time.Now().Add(30 * time.Second)
	for time.Now().Before(son) {
		if d := z.dn.Durum(); d.Kip == protokol.MasaDurumDinliyor {
			break
		}
		time.Sleep(200 * time.Millisecond)
	}
	z.yaz("başlangıç durumu: %+v", z.dn.Durum())
	pid := uint32(os.Getpid())
	olc := func(ad string, sure time.Duration) {
		o1 := agacOlc(pid)
		time.Sleep(sure)
		o2 := agacOlc(pid)
		z.yaz("ÖLÇÜM %s (%v): CPU %.2f%% bir çekirdeğin (TSC %.2f%%), özel bellek %.1f MiB (yardımcı + WebView2, %d süreç), çalışma kümesi %.1f MiB",
			ad, sure, cpuYuzdesi(o1, o2), donguYuzdesi(o1, o2), mib(o2.ozel), len(o2.adlar), mib(o2.calisma))
	}
	if olcum {
		time.Sleep(5 * time.Second)
		olc("boşta dinleme (yalnız alkış dinleyicisi)", 60*time.Second)
	}
	kayit := func(i int) {
		z.yaz("DÖNGÜ %2d: açılış %4d ms, tutamaç %d, yardımcının özel belleği %.1f MiB, bu profilin WebView2 süreci %d",
			i, z.dn.Durum().SonAcilis.Milliseconds(), tutamacSayisi(), mib(agacOlc(pid).yalnizOzel(pid)), webview2Sayisi(z.veriKlasoru()))
	}
	n := max(dongu, 1)
	if dongu == 0 && !olcum {
		n = 0
	}
	for i := 1; i <= n; i++ {
		z.dn.AcNedenli(masadenet.AcilisGelistirme)
		metin, err := z.pencereBekle(20 * time.Second)
		if err != nil {
			z.yaz("DÖNGÜ %d: %v (durum %+v)", i, err, z.dn.Durum())
			return cikisHata
		}
		if i == 1 {
			z.yaz("karşılama metni ekranda: %q", metin)
			if z.saydamlik {
				z.saydamlikOlc()
			}
			if olcum {
				olc("pencere açık (konuşmasız)", 30*time.Second)
			} else {
				time.Sleep(2 * time.Second)
			}
		}
		// Sayfanin kendi kapanis yolu: masa_kapat iletisi (sayfa "kapat" sozunde
		// ve sessizlikte boyle yollar).
		z.mu.Lock()
		p := z.p
		z.mu.Unlock()
		if _, err := p.Calistir(`window.chrome.webview.postMessage({t:'masa_kapat', tur:'masa_kapat', veri:{neden:'dongu'}}), 1`); err != nil {
			z.yaz("kapatma iletisi: %v", err)
		}
		son := time.Now().Add(15 * time.Second)
		for time.Now().Before(son) && z.dn.Durum().Pencere {
			time.Sleep(50 * time.Millisecond)
		}
		kayit(i)
	}
	if olcum {
		z.yaz("vekil bekleme süresi (60 sn) bekleniyor…")
		time.Sleep(65 * time.Second)
		olc("kapandıktan sonra (vekil kapandı, dinleme sürüyor)", 60*time.Second)
	}
	z.mu.Lock()
	z.yaz("izin kararları: %d, engellenen: %d, WebAudio çalma: %d (toplam %.2f sn)", len(z.izinler), len(z.engeller), z.sesler, z.sesSure)
	for _, i := range z.izinler {
		z.yaz("  izin %s %s verildi=%v", i.Tur, i.Koken, i.Verildi)
	}
	z.mu.Unlock()
	z.yaz("son durum: %+v; bu profilin WebView2 süreci %d", z.dn.Durum(), webview2Sayisi(z.veriKlasoru()))
	return cikisTamam
}

func (z *zincirOturumu) veriKlasoru() string {
	z.mu.Lock()
	defer z.mu.Unlock()
	return zincirVeri
}

// zincirVeri, olcumde WebView2 sureclerini taniyan profil klasorudur.
var zincirVeri string

// yalnizOzel, olcumdeki tek surecin ozel bellegidir.
func (o agacOlcumu) yalnizOzel(pid uint32) uint64 {
	h, err := windows.OpenProcess(windows.PROCESS_QUERY_LIMITED_INFORMATION, false, pid)
	if err != nil {
		return 0
	}
	defer windows.CloseHandle(h)
	var pmc struct {
		Boyut                      uint32
		SayfaHatasi                uint32
		TepeCalisma, Calisma       uintptr
		TepeSayfali, Sayfali       uintptr
		TepeSayfasiz, Sayfasiz     uintptr
		SayfaDosyasi, TepeSayfaDos uintptr
		Ozel                       uintptr
	}
	pmc.Boyut = uint32(unsafe.Sizeof(pmc))
	if r, _, _ := pK32GetProcessMemInfo.Call(uintptr(h), uintptr(unsafe.Pointer(&pmc)), uintptr(pmc.Boyut)); r == 0 {
		return 0
	}
	return uint64(pmc.Ozel)
}
