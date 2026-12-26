package merkez

import (
	"bufio"
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"net/http"
	"sort"
	"strings"
	"time"
	"unicode/utf8"

	"github.com/ubden/maestro/aktarim"
	"github.com/ubden/maestro/protokol"
)

// Cihazlar arasi firlatma (Asama 13.8; protokol/firlat.go). Kaynak ajanin el
// kontrolu (oturum parcasi) servis uzerinden firlat_hedefler_iste ve
// firlat_iste yollar; isi MERKEZ yapar, kendi yetkisiyle:
//
//   - kaynak ajanin "el" izni kapaliysa reddeder (firlat_izin_yok);
//   - hedef ajana yalniz merkezin gorevleri gider (kisayol adres_ac,
//     dosya_indir, bildirim); dosyayi ve metni merkezin S3 aktarimi tasir
//     (dosyayi kaynak yukler, metni merkez .txt olarak koyar; hedef indirir,
//     nesne silinir); ajanlar birbirine baglanmaz;
//   - yalniz Windows ajanlari hedef olur (0.7.18): ekraninda bildirim
//     gosteremeyen Linux ajani listede gorunmez, gonderim reddedilir;
//   - metin alicinin panosuna YAZILMAZ (0.7.18; oradaki icerik ezilirdi):
//     Indirilenler'e "Maestro metni - <kaynak> - <zaman>.txt";
//   - televizyona /yerel/tv'nin baglanti islemi gider (ajan secimi, yetkili
//     ajan, otomatik yetkilendirme ve kapali televizyon kurallari aynen);
//   - alicida hicbir sey calistirilmaz: dosya Indirilenler'e kaydedilir
//     (acilmaz), baglanti yalniz http/https; Windows alicisi gorunur
//     bildirim gostermeyi bilmiyorsa (eski surum, oturum yok) ona gonderilmez.
//
// Metin gizlidir: gunluge, sonuca, aktarim dizinine ve gorev argumanina
// yazilmaz (S3'te yalniz aktarim suresince durur; ozeti hicbir yere
// yazilmaz: kisa bir parolanin ozeti kirilabilirdi).

const (
	firlatDakikada      = 20 // kaynak ajan basina dakikada en cok gecerli gonderim (elle hareket bundan sik olmaz)
	firlatHedefDakikada = 60 // kaynak ajan basina dakikada en cok hedef listesi
	firlatBildirimSn    = 20
	firlatKisayolSn     = 30
)

// firlatHedefleriVer, ajanin hedef listesi istegini yanitlar.
func (m *Merkez) firlatHedefleriVer(b *baglanti, v *protokol.FirlatHedeflerIste) {
	k := m.depo.bul(b.ajanID)
	if m.baglantiBul(b.ajanID) != b || k == nil || k.Durum != protokol.DurumEtkin {
		return // baglanti degismis ya da kimlik iptal edilmis: yanit yok
	}
	y := &protokol.FirlatHedefler{Istek: kisaltIstek(v.Istek), Hedefler: []protokol.FirlatHedefi{}}
	switch {
	case !k.izinleri().El:
		y.Hata, y.Neden = protokol.HataFirlatIzinYok, "bu cihazdan el kontrolü merkezden kapalı (konsoldaki ajan kartından açılır)"
	case !m.firlatHedefSinir.izinVer(k.ID):
		y.Hata, y.Neden = protokol.HataCokFazlaIstek, "çok sık istendi"
	default:
		y.Hedefler = m.firlatHedefleri(k.ID)
	}
	_ = b.yaz(y)
}

// firlatKabul, hedef ajanin aldigi icerik turleridir. Yalniz Windows ajani
// hedef olur (0.7.18: Linux ajani hicbir sey almaz, listede gorunmez) ve
// yalniz alicida gorunur bildirim gosterebiliyorsa (bildirim yetenegi:
// oturum parcasi bagli, guncel surum). Baglanti kisayol yetenegi (adres_ac);
// metin (.txt olarak) ve dosya dosya yetenegi ve merkezde S3 ister.
func firlatKabul(a *AjanKaydi, s3 bool) []string {
	y := a.Bilgi.Yetenekler
	if a.Bilgi.OS != "windows" || !yetenekVar(y, protokol.YetenekBildirim) {
		return nil
	}
	var l []string
	if yetenekVar(y, protokol.YetenekKisayol) {
		l = append(l, protokol.FirlatBaglanti)
	}
	if s3 && yetenekVar(y, protokol.YetenekDosya) {
		l = append(l, protokol.FirlatMetin, protokol.FirlatDosya)
	}
	return l
}

// firlatMetinAdi, alicida metnin kaydedildigi dosyanin adidir (kaynak ve
// merkezin yerel zamani; metnin kendisi ada girmez).
func firlatMetinAdi(kaynak string, t time.Time) string {
	k := strings.TrimSpace(kisaltRune(kaynak, 40))
	if k == "" {
		k = "cihaz"
	}
	return aktarim.AdTemizle(fmt.Sprintf("Maestro metni - %s - %s.txt", k, t.Local().Format("2006-01-02 15.04.05")))
}

// firlatMetinYukle, metni UTF-8 (BOM'lu: Not Defteri dogru acsin) .txt
// nesnesi olarak S3'e koyar. Nesne aktarim dizinine yazilmaz ve ozeti
// alinmaz/yollanmaz (metin gizli); temizlik dongusu S3 listesinden siler.
func (m *Merkez) firlatMetinYukle(ctx context.Context, ad, metin string) (*protokol.AktarimNesnesi, *islemHatasi) {
	veri := append([]byte{0xEF, 0xBB, 0xBF}, metin...)
	anahtar, err := m.anahtarUret(ad)
	if err != nil {
		return nil, islemHatasiYap(protokol.HataIcHata)
	}
	if _, err := aktarim.TekYukle(ctx, m.ayar.AktarimHTTP, m.ayar.S3.Adres(http.MethodPut, anahtar, nil, m.ayar.URLOmru), nil, bytes.NewReader(veri), int64(len(veri)), nil); err != nil {
		if ctx.Err() != nil {
			return nil, islemHatasiYap(protokol.HataIptal)
		}
		return nil, islemHatasiYap(protokol.HataAktarim)
	}
	return &protokol.AktarimNesnesi{Anahtar: anahtar, Ad: ad, Boyut: int64(len(veri))}, nil
}

// firlatHedefleri, kaynak haric cevrimici ajanlar (aldiklari icerik varsa)
// ve ulasilabilir (son aginda cevrimici tv ajani olan) televizyonlardir;
// ajanlar once, ada gore.
func (m *Merkez) firlatHedefleri(kaynak string) []protokol.FirlatHedefi {
	var ajanlar, tvler []protokol.FirlatHedefi
	for _, a := range m.cevrimiciAjanlar(kaynak) {
		if l := firlatKabul(a, m.ayar.S3 != nil); len(l) > 0 {
			ajanlar = append(ajanlar, protokol.FirlatHedefi{ID: a.ID, Ad: a.Ad, Tur: protokol.FirlatHedefAjan, Kabul: l})
		}
	}
	tvAjanlari := m.tvAjanlari()
	for _, c := range m.tvler.tumu() {
		if cc, ag, ok := cidrDuzle(c.SonAg); ok && len(ortakAgSecenekleri([]*hedefAgi{{cidr: cc, ag: ag}}, tvAjanlari)) > 0 {
			tvler = append(tvler, protokol.FirlatHedefi{ID: c.ID, Ad: c.Ad, Tur: protokol.FirlatHedefTv, Kabul: []string{protokol.FirlatBaglanti}})
		}
	}
	sirala := func(l []protokol.FirlatHedefi) {
		sort.SliceStable(l, func(i, j int) bool { return AdDuzle(l[i].Ad) < AdDuzle(l[j].Ad) })
	}
	sirala(ajanlar)
	sirala(tvler)
	l := append(ajanlar, tvler...)
	if len(l) > protokol.FirlatEnCokHedef {
		l = l[:protokol.FirlatEnCokHedef]
	}
	if l == nil {
		l = []protokol.FirlatHedefi{}
	}
	return l
}

func kisaltIstek(s string) string {
	if len(s) > protokol.FirlatEnCokIstekA {
		return s[:protokol.FirlatEnCokIstekA]
	}
	return s
}

// firlatIsle, ajanin gonderim istegini yurutur ve sonucu yollar.
func (m *Merkez) firlatIsle(b *baglanti, v *protokol.FirlatIste) {
	kaynak := m.depo.bul(b.ajanID)
	if m.baglantiBul(b.ajanID) != b || kaynak == nil || kaynak.Durum != protokol.DurumEtkin {
		return
	}
	y := &protokol.FirlatSonuc{Istek: kisaltIstek(v.Istek)}
	hareket := v.Hareket
	if hareket != protokol.FirlatHareketSavurma {
		hareket = protokol.FirlatHareketHalka
	}
	// kilitli: bu istek kaynagin "gonderim suruyor" kilidini (firlatSuren)
	// tutuyor. Kilit sonuc YAZILMADAN birakilir: sonucu alan kaynak hemen
	// yeni gonderim yollayabilir ve o istek ayri goroutine'de islenir (ws.go);
	// kilit yazimdan sonra birakilsaydi (eski defer) is bitmisken "mesgul"
	// alabilirdi. Is surerken gelen ikinci gonderim yine "mesgul" alir.
	kilitli := false
	bitir := func(hata, neden string) {
		y.Hata, y.Neden = hata, neden
		hedef := y.HedefAd
		if hedef == "" {
			hedef = kisaltRune(metinTemizle(v.Hedef, 0), 20)
		}
		durum := "gönderildi"
		if hata != "" {
			durum = hata
		}
		m.gunluk.Printf("fırlatma (%s): %s → %s: %s: %s", hareket, kaynak.Ad, hedef, metinTemizle(protokol.FirlatOzeti(v.Icerik), nedenEnCok), durum)
		if kilitli {
			m.firlatSuren.Delete(kaynak.ID)
			kilitli = false
		}
		_ = b.yaz(y)
	}
	if !kaynak.izinleri().El {
		bitir(protokol.HataFirlatIzinYok, "bu cihazdan el kontrolü merkezden kapalı (konsoldaki ajan kartından açılır)")
		return
	}
	if err := protokol.FirlatIcerikDenetle(v.Icerik); err != nil {
		bitir(protokol.HataIcerikGecersiz, err.Error())
		return
	}
	if v.Icerik.Tur == protokol.FirlatDosya && !mutlakYolMu(kaynak.Bilgi.OS, v.Icerik.Yol) {
		bitir(protokol.HataIcerikGecersiz, "dosya yolu mutlak olmalı")
		return
	}
	if !protokol.FirlatHedefGecerli(v.Hedef) || v.Hedef == kaynak.ID {
		bitir(protokol.HataHedefYok, "hedef geçersiz")
		return
	}
	if !m.firlatSinir.izinVer(kaynak.ID) {
		bitir(protokol.HataCokFazlaIstek, fmt.Sprintf("dakikada en çok %d gönderim", firlatDakikada))
		return
	}
	if _, suruyor := m.firlatSuren.LoadOrStore(kaynak.ID, true); suruyor {
		bitir(protokol.HataMesgul, "bu cihazdan bir gönderim sürüyor")
		return
	}
	kilitli = true
	defer func() {
		if kilitli { // bitir'e varmadan donulduyse; bitir biraktiysa baska istegin kilidine dokunulmaz
			m.firlatSuren.Delete(kaynak.ID)
		}
	}()
	ctx, iptal := context.WithTimeout(context.Background(), 15*time.Minute)
	defer iptal()
	go func() {
		select {
		case <-m.kapandi:
			iptal()
		case <-ctx.Done():
		}
	}()
	var hata, neden string
	if strings.HasPrefix(v.Hedef, "tv_") {
		hata, neden = m.firlatTv(ctx, kaynak, v, y)
	} else {
		hata, neden = m.firlatAjan(ctx, kaynak, v, y)
	}
	bitir(hata, neden)
}

// firlatTv, baglantiyi televizyonda acar (/yerel/tv baglanti; ajan secimi
// ve yetkili ajan kurallari aynen).
func (m *Merkez) firlatTv(ctx context.Context, kaynak *AjanKaydi, v *protokol.FirlatIste, y *protokol.FirlatSonuc) (string, string) {
	c, ch := m.tvCoz(v.Hedef)
	if ch != nil {
		return protokol.HataHedefYok, "televizyon kayıtlı değil"
	}
	y.HedefAd = c.Ad
	if v.Icerik.Tur != protokol.FirlatBaglanti {
		return protokol.HataIcerikDesteklenmiyor, "televizyona yalnız bağlantı gönderilir"
	}
	bt, satirlar := m.icAkis(ctx, m.tvIsle, "/yerel/tv", protokol.TvIstegi{Islem: protokol.TvBaglanti, Cihaz: c.ID,
		Arg: protokol.TvArg{Baglanti: v.Icerik.Baglanti}, Kaynak: "firlat:" + kaynak.Ad})
	if bt.Kod != 0 || bt.Hata != "" {
		return hataKoduVeya(bt.Hata, protokol.HataIcHata), sonSatir(satirlar)
	}
	var s protokol.TvSonuc
	_ = json.Unmarshal(bt.Sonuc, &s)
	y.Ozet = "bağlantı açıldı"
	if s.Paket != "" {
		y.Ozet += " (" + s.Paket + ")"
	}
	return "", ""
}

// firlatAjan, icerigi hedef ajana iletir ve alicida bildirim gosterir.
func (m *Merkez) firlatAjan(ctx context.Context, kaynak *AjanKaydi, v *protokol.FirlatIste, y *protokol.FirlatSonuc) (string, string) {
	h := m.depo.bul(v.Hedef)
	if h == nil || h.Durum != protokol.DurumEtkin {
		return protokol.HataHedefYok, "hedef ajan yok"
	}
	y.HedefAd = h.Ad
	if m.baglantiBul(h.ID) == nil {
		return protokol.HataHedefYok, h.Ad + " çevrimdışı"
	}
	if h.Bilgi.OS != "windows" {
		return protokol.HataIcerikDesteklenmiyor, h.Ad + " Windows değil: fırlatma yalnız Windows cihazlar arasında (Linux'a gönderilmez)"
	}
	if !yetenekVar(h.Bilgi.Yetenekler, protokol.YetenekBildirim) {
		return protokol.HataIcerikDesteklenmiyor, h.Ad + " alıcıda bildirim gösteremiyor (eski sürüm ya da oturum yok); gönderilmedi"
	}
	if v.Icerik.Tur != protokol.FirlatBaglanti && m.ayar.S3 == nil {
		return protokol.HataS3Yok, "merkezde S3 yok (metin ve dosya S3 üzerinden gider)"
	}
	if !icinde(firlatKabul(h, true), v.Icerik.Tur) {
		return protokol.HataIcerikDesteklenmiyor, fmt.Sprintf("%s bu içeriği almıyor (%s)", h.Ad, protokol.FirlatOzeti(v.Icerik))
	}
	istekKaynak := "firlat:" + kaynak.Ad
	var bildirim string
	switch v.Icerik.Tur {
	case protokol.FirlatBaglanti:
		ham, _ := json.Marshal(protokol.KisayolArg{Ad: protokol.KisayolAdresAc, Hedef: v.Icerik.Baglanti})
		bildirim = "Bağlantı açıldı: " + strings.TrimPrefix(protokol.FirlatOzeti(v.Icerik), "bağlantı ")
		y.Ozet = "bağlantı açıldı"
		bt, err := m.gorevYurutIstek(ctx, h, &protokol.GorevIstegi{Tur: protokol.TurKisayol, Arg: ham, ZamanAsimiSn: firlatKisayolSn, Kaynak: istekKaynak}, nil)
		if err != nil {
			return gorevHatasi(err).kod, h.Ad + " görevi alamadı"
		}
		if bt.Kod != 0 || bt.Hata != "" {
			return hataKoduVeya(bt.Hata, protokol.HataIcHata), h.Ad + " içeriği alamadı"
		}
	case protokol.FirlatMetin, protokol.FirlatDosya:
		metin := v.Icerik.Tur == protokol.FirlatMetin
		a := akisBaslat(&icYanit{h: http.Header{}})
		zaman := aktarimSuresi(0)
		var n *protokol.AktarimNesnesi
		var ih *islemHatasi
		if metin {
			// Metin alicinin panosunun ustune yazilmaz, Indirilenler'e .txt
			// olarak gider (acilmaz).
			if n, ih = m.firlatMetinYukle(ctx, firlatMetinAdi(kaynak.Ad, m.simdi()), v.Icerik.Metin); ih != nil {
				return ih.kod, "metin yüklenemedi"
			}
		} else {
			if !yetenekVar(kaynak.Bilgi.Yetenekler, protokol.YetenekDosya) {
				return protokol.HataYetenekYok, "bu cihaz dosya gönderemiyor"
			}
			if n, ih = m.dosyaAl(ctx, kaynak, v.Icerik.Yol, zaman, a); ih != nil {
				return ih.kod, "dosya yüklenemedi"
			}
		}
		temizle := func() {
			sctx, si := context.WithTimeout(context.WithoutCancel(ctx), 30*time.Second)
			defer si()
			if err := m.ayar.S3.Sil(sctx, n.Anahtar); err == nil {
				m.aktarimlar.sil(n.Anahtar)
			}
		}
		if n.Boyut > protokol.FirlatEnCokDosya {
			temizle()
			return protokol.HataIcerikGecersiz, "dosya çok büyük"
		}
		ind, ih := m.ajanaIndir(ctx, h, n, "", false, false, zaman, a)
		temizle()
		if ih != nil {
			return ih.kod, h.Ad + " dosyayı kaydedemedi"
		}
		ad := ind.Ad
		if ad == "" {
			ad = n.Ad
		}
		if metin {
			bildirim = fmt.Sprintf("Metin dosya olarak geldi (%d karakter): %s (İndirilenler; açılmadı)", utf8.RuneCountInString(v.Icerik.Metin), kisaltRune(ad, 120))
			y.Ozet = "metin dosya olarak İndirilenler'e kondu: " + kisaltRune(ad, 120)
		} else {
			bildirim = "Dosya geldi: " + kisaltRune(ad, 120) + " (İndirilenler; açılmadı)"
			y.Ozet = "dosya İndirilenler'e kondu: " + kisaltRune(ad, 120)
		}
	}
	// Gorunur bildirim (yalniz bildirim gosterebilen Windows alicisi hedef olur).
	if yetenekVar(h.Bilgi.Yetenekler, protokol.YetenekBildirim) {
		ham, _ := json.Marshal(protokol.BildirimArg{Baslik: kisaltRune("Maestro · "+kaynak.Ad+" gönderdi", protokol.BildirimEnCokBaslik),
			Metin: kisaltRune(bildirim, protokol.BildirimEnCokMetin)})
		if bt, err := m.gorevYurutIstek(ctx, h, &protokol.GorevIstegi{Tur: protokol.TurBildirim, Arg: ham, ZamanAsimiSn: firlatBildirimSn, Kaynak: istekKaynak}, nil); err == nil && bt.Kod == 0 && bt.Hata == "" {
			y.Bildirildi = true
		}
	}
	return "", ""
}

func kisaltRune(s string, n int) string {
	if utf8.RuneCountInString(s) <= n {
		return s
	}
	r := []rune(s)
	return string(r[:n-1]) + "…"
}

// sonSatir, akisin son anlamli err satiridir (iletide neden olarak; "[tv] "
// oneki atilir).
func sonSatir(l []string) string {
	for i := len(l) - 1; i >= 0; i-- {
		if s := strings.TrimSpace(strings.TrimPrefix(strings.TrimSpace(l[i]), "[tv]")); s != "" {
			return kisaltRune(s, 300)
		}
	}
	return ""
}

// icYanit, akisli yerel ucun surec ici cagrisinda yanit yazicisidir.
type icYanit struct {
	h   http.Header
	kod int
	buf bytes.Buffer
}

func (w *icYanit) Header() http.Header { return w.h }
func (w *icYanit) WriteHeader(k int) {
	if w.kod == 0 {
		w.kod = k
	}
}
func (w *icYanit) Write(p []byte) (int, error) {
	if w.kod == 0 {
		w.kod = http.StatusOK
	}
	return w.buf.Write(p)
}
func (w *icYanit) Flush() {}

// icAkis, akisli bir yerel ucu (isleyicisini) surec icinde cagirir: son
// "bitti" cercevesini ve err akisinin satirlarini dondurur. Akis baslamadan
// donen hata (HTTP 4xx/5xx JSON) bitti'ye cevrilir.
func (m *Merkez) icAkis(ctx context.Context, isle http.HandlerFunc, yol string, govde any) (*protokol.Bitti, []string) {
	ham, err := json.Marshal(govde)
	if err != nil {
		return &protokol.Bitti{Kod: -1, Hata: protokol.HataIcHata}, nil
	}
	r, err := http.NewRequestWithContext(ctx, http.MethodPost, yol, bytes.NewReader(ham))
	if err != nil {
		return &protokol.Bitti{Kod: -1, Hata: protokol.HataIcHata}, nil
	}
	w := &icYanit{h: http.Header{}}
	isle(w, r)
	if w.kod != http.StatusOK {
		var hy protokol.HataYaniti
		_ = json.Unmarshal(w.buf.Bytes(), &hy)
		return &protokol.Bitti{Kod: -1, Hata: hataKoduVeya(hy.Hata, protokol.HataIcHata)}, nil
	}
	var satirlar []string
	var son *protokol.Bitti
	s := bufio.NewScanner(&w.buf)
	s.Buffer(make([]byte, 0, 64<<10), 8<<20)
	for s.Scan() {
		mesaj, err := protokol.Coz(s.Bytes())
		if err != nil {
			continue
		}
		switch v := mesaj.(type) {
		case *protokol.Cikti:
			if v.Akis == protokol.AkisErr {
				for _, x := range strings.Split(v.Veri, "\n") {
					if strings.TrimSpace(x) != "" {
						satirlar = append(satirlar, x)
					}
				}
			}
		case *protokol.Bitti:
			son = v
		}
	}
	if son == nil {
		son = &protokol.Bitti{Kod: -1, Hata: protokol.HataIcHata}
	}
	return son, satirlar
}
