package kumanda

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"strings"
	"time"
	"unicode/utf8"

	"github.com/ubden/maestro/ajan/ekran"
	"github.com/ubden/maestro/ajan/fare"
	"github.com/ubden/maestro/ajan/oge"
	"github.com/ubden/maestro/protokol"
)

// Oge gorevleri (0.9.0): ogeler (salt okur) ve adimlar (dizi).
//
// adimlar, fare ve klavye gorevleriyle ayni girdi kilidinden ve ayni
// denetimlerden gecer: kilitli oturum, Maestro'nun onay yuzeyi, yukseltilmis
// pencere, sahibinin etkinligi. Ogeye dogrudan yaptirilan is (UI Automation)
// imleci ve odagi degistirmedigi icin sahibi BASKA bir pencerede calisirken
// durmaz; hedef on plandaysa ya da is fare / klavye istiyorsa durur. Dizi ilk
// hatada durur ve nereye kadar geldigini soyler.

const (
	durulAralik    = 60 * time.Millisecond
	durulSakin     = 180 * time.Millisecond
	durulEsik      = 0.002 // yanip sonen imlec bunun altinda kalir
	adimSonrasi    = 1200 * time.Millisecond
	varAralik      = 250 * time.Millisecond
	kapsamEnCok    = 5 // hedefle birlikte okunan en cok pencere
	surenAralik    = 150 * time.Millisecond
	sayfaDisiCentk = EnCokTekerlek
)

// ekPencere, uygulamanin kendi basina duran penceresi degil, eki oldugunu
// soyler (menu, acilir liste, iletisim kutusu). Ayni surecin baska bir ana
// penceresi (tarayicinin ikinci penceresi) ek degildir: hedef sayilmaz.
// Gorev cubugunda gorunen iletisim kutusu da vardir (WinForms): sahipli olmasi
// ya da sinifi belli eder.
func ekPencere(p protokol.PencereBilgisi) bool {
	return !p.Uygulama || p.Sahipli || p.Sinif == "#32770"
}

// kapsam, hedefle birlikte bakilacak pencerelerdir: hedefin kendisi ve ayni
// surecin onun ustunde ya da on planda duran ek pencereleri.
func kapsam(hedef protokol.PencereBilgisi, l []protokol.PencereBilgisi) []protokol.PencereBilgisi {
	s := []protokol.PencereBilgisi{hedef}
	ustunde := true
	for _, p := range l {
		if p.Tutamac == hedef.Tutamac {
			ustunde = false
			continue
		}
		if p.PID == 0 || p.PID != hedef.PID || p.Bolge.Bos() || p.Kucultulmus || ekran.KabukPenceresi(p.Sinif) || len(s) >= kapsamEnCok {
			continue
		}
		if ekPencere(p) && (p.OnPlan || ustunde) {
			s = append(s, p)
		}
	}
	return s
}

// ogeleriOku, hedefin ve kapsamindaki pencerelerin ogelerini okur.
func (k *Kumanda) ogeleriOku(ctx context.Context, hedef protokol.PencereBilgisi, mon []protokol.Monitor) ([]oge.Ham, bool, *hata) {
	l, err := k.a.Arka.Pencereler(true, mon)
	if err != nil {
		return nil, false, hataCevir(err, protokol.HataIcHata)
	}
	var hepsi []oge.Ham
	kesildi := false
	for i, p := range kapsam(hedef, l) {
		o, err := k.a.Arka.Ogeler(ctx, p.Tutamac)
		if err != nil {
			if i == 0 {
				return nil, false, hataCevir(err, protokol.HataIcHata)
			}
			continue // menu bu arada kapanmis olabilir
		}
		if k.korunanDenetle(&p, "") != nil {
			for j := range o.Ogeler {
				o.Ogeler[j].Korunan = true
			}
		}
		hepsi = append(hepsi, o.Ogeler...)
		kesildi = kesildi || o.Kesildi
	}
	return oge.Tekille(hepsi), kesildi, nil
}

// okunamaz, pencere yukseltilmis bir sureclinse ve hic oge vermediyse hata
// doner: beklemek sonucu degistirmez, "oge yok" demek de yaniltir.
func okunamaz(hedef protokol.PencereBilgisi, l []oge.Ham) *hata {
	if !hedef.Yukseltilmis {
		return nil
	}
	if _, n := oge.Sec(l, "", false, 1); n > 0 {
		return nil
	}
	return hataYap(protokol.HataYukseltilmis, "pencere yükseltilmiş (yönetici) bir sürecin (%s): Windows ögelerini göstermez ve girdiyi engeller; sahibi elle yapar ya da programı normal yetkiyle açar", hedef.Surec)
}

// ogeListesi, okunan ogeleri numaralar, suzer ve iletilecek bicime cevirir.
func (k *Kumanda) ogeListesi(l []oge.Ham, hedef, ara string, ekranDisi bool, enCok int) ([]protokol.Oge, int) {
	no := k.depo.Numarala(l)
	if enCok <= 0 {
		enCok = protokol.VarsayilanOgeSayi
	}
	sira, toplam := oge.Sec(l, ara, ekranDisi, min(enCok, protokol.EnCokOgeSayi))
	s := make([]protokol.Oge, 0, len(sira))
	for _, i := range sira {
		s = append(s, oge.Protokole(no[i], l[i], hedef))
	}
	return s, toplam
}

func (k *Kumanda) ogeSonucu(ctx context.Context, hedef protokol.PencereBilgisi, mon []protokol.Monitor, ara string, ekranDisi bool, enCok int) (protokol.OgelerSonuc, *hata) {
	bas := k.a.Simdi()
	s := protokol.OgelerSonuc{Pencere: &hedef}
	l, kesildi, h := k.ogeleriOku(ctx, hedef, mon)
	if h != nil {
		return s, h
	}
	s.Ogeler, s.Toplam = k.ogeListesi(l, hedef.Tutamac, ara, ekranDisi, enCok)
	s.Kesildi = kesildi || len(s.Ogeler) < s.Toplam
	if s.Toplam == 0 && ara == "" {
		s.Not = "bu pencere öge bildirmiyor (oyun, uzak masaüstü ya da kendi çizen uygulama olabilir): ekran görüntüsüyle ilerleyin"
	}
	if h := okunamaz(hedef, l); h != nil {
		s.Not = h.ileti
	}
	s.SureMs = k.a.Simdi().Sub(bas).Milliseconds()
	return s, nil
}

// pencereSec, seciciye uyan pencereyi bulur.
func (k *Kumanda) pencereSec(sec protokol.PencereSecici, mon []protokol.Monitor) (protokol.PencereBilgisi, []protokol.PencereBilgisi, *hata) {
	l, err := k.a.Arka.Pencereler(true, mon)
	if err != nil {
		return protokol.PencereBilgisi{}, nil, hataCevir(err, protokol.HataIcHata)
	}
	p, adaylar, err := ekran.PencereSec(l, sec)
	if err != nil {
		return p, adaylar, hataCevir(err, protokol.HataPencereYok)
	}
	return p, nil, nil
}

func (k *Kumanda) ogelerYurut(ctx context.Context, ham json.RawMessage, cikti func(akis, veri string)) (int, string, any) {
	var a protokol.OgelerArg
	if h := argCoz(ham, &a); h != nil {
		return bitir(cikti, nil, h)
	}
	if h := k.oturumDenetle(); h != nil {
		return bitir(cikti, nil, h)
	}
	mon, _, err := k.a.Arka.Monitorler()
	if err != nil {
		return bitir(cikti, nil, hataCevir(err, protokol.HataIcHata))
	}
	p, adaylar, h := k.pencereSec(a.PencereSecici, mon)
	if h != nil {
		return bitir(cikti, protokol.OgelerSonuc{Adaylar: adaylar}, h)
	}
	s, h := k.ogeSonucu(ctx, p, mon, a.Ara, a.EkranDisi, a.EnCok)
	ozet, _ := protokol.KullanimOzeti(protokol.TurOgeler, ham)
	k.durumDegistir(func(d *Durum) { d.SonEkran, d.EkranAlani = k.a.Simdi(), "ögeler" })
	k.gunluk("%s → %s, %d öge (%d ms)", ozet, hataMetni(h), len(s.Ogeler), s.SureMs)
	return bitir(cikti, s, h)
}

// dizi, suren adimlar gorevinin durumudur.
type dizi struct {
	hedef   protokol.PencereBilgisi
	mon     []protokol.Monitor
	iz      *izleyici
	onayli  bool
	secili  bool // hedefi seciciyle ya da odakla ile verildi
	adaylar []protokol.PencereBilgisi
	son     time.Time // dizinin en gec bitecegi an
}

func adimDenetle(a protokol.Adim) *hata {
	gecersiz := func(bicim string, arg ...any) *hata { return hataYap(protokol.HataGecersizArg, bicim, arg...) }
	if !gecerli(a.Is, protokol.AdimIsleri) {
		return gecersiz("bilinmeyen adım: %q (%s)", a.Is, strings.Join(protokol.AdimIsleri, ", "))
	}
	if utf8.RuneCountInString(a.Metin) > protokol.EnCokAdimMetni {
		return hataYap(protokol.HataSinirAsildi, "bir adımda en çok %d karakter yazılır", protokol.EnCokAdimMetni)
	}
	if a.Ms < 0 || a.Ms > protokol.EnCokBekleMs {
		return hataYap(protokol.HataSinirAsildi, "bekleme 0-%d ms olmalı", protokol.EnCokBekleMs)
	}
	switch a.Is {
	case protokol.AdimOdakla:
		if a.Pencere == nil || a.Pencere.Bos() {
			return gecersiz("odakla için pencere (süreç, başlık ya da tutamaç) gerekir")
		}
	case protokol.AdimBas, protokol.AdimOdak, protokol.AdimGor, protokol.AdimAc, protokol.AdimKapat, protokol.AdimIsaretle, protokol.AdimKaldir:
		if a.Oge <= 0 && oge.Katla(a.Ad) == "" {
			return gecersiz("%s için öge numarası ya da adı gerekir", a.Is)
		}
	case protokol.AdimYaz:
		if a.Oge <= 0 && a.Ad == "" && a.Metin == "" {
			return gecersiz("yazılacak metin boş")
		}
		if a.Metin != "" { // alana yazma da klavyeye dusebilir: yazilamayan karakter bastan bulunur
			_, h := klavyeDenetle(protokol.KlavyeArg{Islem: protokol.KlavyeYaz, Metin: a.Metin})
			return h
		}
	case protokol.AdimTus:
		_, h := klavyeDenetle(protokol.KlavyeArg{Islem: protokol.KlavyeTus, Tuslar: a.Tuslar, Tekrar: a.Tekrar})
		return h
	case protokol.AdimTikla:
		if a.X == nil || a.Y == nil {
			return gecersiz("tıkla için x ve y gerekir")
		}
		if a.Tik != "" && !gecerli(a.Tik, []string{protokol.FareTikla, protokol.FareCift, protokol.FareSag, protokol.FareOrta}) {
			return gecersiz("bilinmeyen tık: %q (cift, sag, orta)", a.Tik)
		}
	case protokol.AdimKaydir:
		if a.Dikey == 0 || abs(a.Dikey) > sayfaDisiCentk {
			return gecersiz("kaydır için 1-%d çentik gerekir (artı yukarı, eksi aşağı)", sayfaDisiCentk)
		}
	case protokol.AdimBekle:
		switch a.Kosul {
		case protokol.BekleSure:
			if a.Ms == 0 {
				return gecersiz("bekleme süresi gerekir")
			}
		case protokol.BekleDurul:
		case protokol.BekleVar, protokol.BekleYok:
			if oge.Katla(a.Ad) == "" {
				return gecersiz("beklenecek ögenin adı gerekir")
			}
		default:
			return gecersiz("bilinmeyen bekleme: %q (sure, durul, var, yok)", a.Kosul)
		}
	}
	return nil
}

func (k *Kumanda) adimlarYurut(ctx context.Context, ham json.RawMessage, cikti func(akis, veri string)) (int, string, any) {
	var a protokol.AdimlarArg
	if h := argCoz(ham, &a); h != nil {
		return bitir(cikti, nil, h)
	}
	if n := len(a.Adimlar); n == 0 || n > protokol.EnCokAdim {
		return bitir(cikti, nil, hataYap(protokol.HataSinirAsildi, "1-%d adım verilmeli (%d verildi)", protokol.EnCokAdim, n))
	}
	// Bozuk bir adim, dizinin yarisi yapildiktan sonra degil en basta soylenir.
	for i, x := range a.Adimlar {
		if h := adimDenetle(x); h != nil {
			h.ileti = fmt.Sprintf("%d. adım: %s (hiçbir adım yapılmadı)", i+1, h.ileti)
			return bitir(cikti, nil, h)
		}
	}
	if h := k.oturumDenetle(); h != nil {
		return bitir(cikti, nil, h)
	}
	ozet, _ := protokol.KullanimOzeti(protokol.TurAdimlar, ham)
	birak, h := k.girdiKilidi(ctx, protokol.TurAdimlar, ozet)
	if h != nil {
		return bitir(cikti, nil, h)
	}
	defer birak()
	bas := k.a.Simdi()
	ctx, kes := context.WithTimeout(ctx, protokol.EnCokAdimlarMs*time.Millisecond)
	defer kes()
	s := protokol.AdimlarSonuc{Istenen: len(a.Adimlar), Adimlar: []protokol.AdimSonucu{}}
	mon, _, err := k.a.Arka.Monitorler()
	if err != nil {
		return bitir(cikti, nil, hataCevir(err, protokol.HataIcHata))
	}
	d := &dizi{mon: mon, onayli: a.Onayli, secili: !a.PencereSecici.Bos(), son: bas.Add(protokol.EnCokAdimlarMs * time.Millisecond)}
	if d.iz, h = k.izle(protokol.KullaniciIptal, true); h != nil {
		return bitir(cikti, nil, h)
	}
	defer d.iz.durdur()
	// Ilk adim odakla ise hedefi o secer: on planda pencere olmayabilir.
	if a.Adimlar[0].Is != protokol.AdimOdakla || !a.PencereSecici.Bos() {
		var adaylar []protokol.PencereBilgisi
		if d.hedef, adaylar, h = k.pencereSec(a.PencereSecici, mon); h != nil {
			s.Adaylar = adaylar
			return bitir(cikti, s, h)
		}
	}
	var hh *hata
	for i, x := range a.Adimlar {
		t0 := k.a.Simdi()
		r := protokol.AdimSonucu{No: i + 1, Is: x.Is}
		if hh = hataCevir(ctx.Err(), protokol.HataIptal); hh == nil {
			hh = k.adim(ctx, d, x, &r)
		}
		r.SureMs = k.a.Simdi().Sub(t0).Milliseconds()
		if hh != nil {
			r.Hata, r.Ileti = hh.kod, hh.ileti
		}
		s.Adimlar = append(s.Adimlar, r)
		if hh != nil {
			hh = &hata{kod: hh.kod, ileti: fmt.Sprintf("%d. adımda durdu (%s): %s", i+1, x.Is, hh.ileti)}
			break
		}
	}
	s.Adaylar, s.Kullanici = d.adaylar, d.iz.sonuc()
	if d.hedef.Tutamac != "" {
		if p, err := k.a.Arka.PencereOku(d.hedef.Tutamac, mon); err == nil {
			s.Pencere = &p
		}
	}
	if on, err := k.a.Arka.OnPlan(mon); err == nil {
		s.OnPlan = on
	}
	if a.Ogeler && s.Pencere != nil && ctx.Err() == nil {
		if o, h := k.ogeSonucu(ctx, *s.Pencere, mon, a.Ara, false, a.EnCok); h == nil {
			s.Ogeler = &o
		}
	}
	s.SureMs = k.a.Simdi().Sub(bas).Milliseconds()
	k.gunluk("%s → %s, %d/%d adım (%d ms)", ozet, hataMetni(hh), len(s.Adimlar), s.Istenen, s.SureMs)
	return bitir(cikti, s, hh)
}

// hedefOnde, dizinin hedefinin (ya da ondan acilan bir ek pencerenin) on
// planda olup olmadigidir.
func (k *Kumanda) hedefOnde(d *dizi) bool {
	on, err := k.a.Arka.OnPlan(d.mon)
	return err == nil && on != nil && (on.Tutamac == d.hedef.Tutamac || on.PID != 0 && on.PID == d.hedef.PID && ekPencere(*on))
}

// sahibiDenetle, sahibinin etkinliginde diziyi durdurur. girdi: adim fare ya
// da klavye kullanacak ya da pencereyi one getirecek.
func (k *Kumanda) sahibiDenetle(d *dizi, girdi bool) *hata {
	if d.iz.denetle() == nil || !girdi && !k.hedefOnde(d) {
		return nil
	}
	return kullaniciHatasi(nil)
}

// oneGetir, girdi gerektiren adimdan once hedefi one getirir.
func (k *Kumanda) oneGetir(d *dizi, r *protokol.AdimSonucu) *hata {
	if h := k.sahibiDenetle(d, true); h != nil {
		return h
	}
	if k.hedefOnde(d) {
		return nil
	}
	if d.hedef.Tutamac == "" {
		return hataYap(protokol.HataPencereYok, "hedef pencere yok")
	}
	if _, err := k.a.Arka.Odakla(d.hedef.Tutamac, !k.a.AltYok); err != nil {
		return hataCevir(err, protokol.HataIcHata)
	}
	if !k.hedefOnde(d) {
		return hataYap(protokol.HataOdakDegisti, "hedef pencere öne getirilemedi; girdi verilmedi")
	}
	r.Not = strings.TrimSpace(r.Not + " hedef pencere öne getirildi")
	return nil
}

func (k *Kumanda) adim(ctx context.Context, d *dizi, a protokol.Adim, r *protokol.AdimSonucu) *hata {
	if h := k.oturumDenetle(); h != nil { // dizi surerken oturum kilitlenmis olabilir
		return h
	}
	switch a.Is {
	case protokol.AdimBekle:
		return k.adimBekle(ctx, d, a, r)
	case protokol.AdimOdakla:
		return k.adimOdakla(ctx, d, a, r)
	}
	var h *hata
	switch a.Is {
	case protokol.AdimTus:
		h = k.adimTus(ctx, d, a, r)
	case protokol.AdimTikla:
		islem := a.Tik
		if islem == "" {
			islem = protokol.FareTikla
		}
		h = k.adimFare(ctx, d, protokol.FareArg{Islem: islem, X: a.X, Y: a.Y}, "", r)
	case protokol.AdimKaydir:
		x, y := d.hedef.Bolge.Sol+d.hedef.Bolge.Genislik/2, d.hedef.Bolge.Ust+d.hedef.Bolge.Yukseklik/2
		if a.X != nil && a.Y != nil {
			x, y = *a.X, *a.Y
		}
		h = k.adimFare(ctx, d, protokol.FareArg{Islem: protokol.FareTekerlek, X: &x, Y: &y, Dikey: a.Dikey}, "", r)
	case protokol.AdimYaz:
		if a.Oge <= 0 && a.Ad == "" {
			h = k.adimKlavye(ctx, d, a.Metin, r)
		} else {
			h = k.adimOge(ctx, d, a, r)
		}
	default:
		h = k.adimOge(ctx, d, a, r)
	}
	if h == nil {
		k.durul(ctx, d, adimSonrasi)
	}
	return h
}

func (k *Kumanda) adimOdakla(ctx context.Context, d *dizi, a protokol.Adim, r *protokol.AdimSonucu) *hata {
	if h := k.sahibiDenetle(d, true); h != nil {
		return h
	}
	// Yeni acilan uygulamanin penceresi birazdan gelebilir.
	son := k.a.Simdi().Add(protokol.VarsayilanVarMs * time.Millisecond)
	for {
		p, adaylar, h := k.pencereSec(*a.Pencere, d.mon)
		if h == nil {
			d.hedef, d.secili = p, true
			break
		}
		if h.kod != protokol.HataPencereYok || !k.a.Simdi().Before(son) {
			d.adaylar = adaylar
			return h
		}
		if err := k.a.Uyu(ctx, varAralik); err != nil {
			return hataCevir(err, protokol.HataIptal)
		}
	}
	r.Ne = fmt.Sprintf("%s %q", d.hedef.Surec, oge.Kirp(d.hedef.Baslik, 60))
	if _, err := k.a.Arka.Odakla(d.hedef.Tutamac, !k.a.AltYok); err != nil {
		return hataCevir(err, protokol.HataIcHata)
	}
	if p, err := k.a.Arka.PencereOku(d.hedef.Tutamac, d.mon); err == nil {
		d.hedef = p // kucultulmusken bolgesi baskaydi
	}
	if !k.hedefOnde(d) {
		return hataYap(protokol.HataOdakDegisti, "pencere öne getirilemedi")
	}
	return nil
}

func (k *Kumanda) adimTus(ctx context.Context, d *dizi, a protokol.Adim, r *protokol.AdimSonucu) *hata {
	ka := protokol.KlavyeArg{Islem: protokol.KlavyeTus, Tuslar: a.Tuslar, Tekrar: a.Tekrar}
	akor, h := klavyeDenetle(ka)
	if h != nil {
		return h
	}
	r.Ne, r.Yontem = strings.Join(akor.Adlar(), "+"), oge.YontemKlavye
	if h := k.oneGetir(d, r); h != nil {
		return h
	}
	_, h = k.klavyeCalistir(ctx, ka, akor, "adım: tuş "+r.Ne)
	return h
}

func (k *Kumanda) adimKlavye(ctx context.Context, d *dizi, metin string, r *protokol.AdimSonucu) *hata {
	ka := protokol.KlavyeArg{Islem: protokol.KlavyeYaz, Metin: metin}
	if _, h := klavyeDenetle(ka); h != nil {
		return h
	}
	r.Yontem = oge.YontemKlavye
	if h := k.oneGetir(d, r); h != nil {
		return h
	}
	s, h := k.klavyeCalistir(ctx, ka, nil, fmt.Sprintf("adım: yaz %d karakter (metin gizli)", utf8.RuneCountInString(metin)))
	r.Not = strings.TrimSpace(fmt.Sprintf("%s %d karakter imlecin olduğu yere yazıldı", r.Not, s.Karakter))
	return h
}

// adimFare, gercek fare isini yapar. beklenen (bos degilse) noktada gorunmesi
// gereken penceredir: ustunu baska pencere ortuyorsa tik verilmez.
func (k *Kumanda) adimFare(ctx context.Context, d *dizi, fa protokol.FareArg, beklenen string, r *protokol.AdimSonucu) *hata {
	r.Yontem = oge.YontemFare
	if r.Ne == "" {
		r.Ne = fmt.Sprintf("(%d,%d)", *fa.X, *fa.Y)
	}
	if h := k.oneGetir(d, r); h != nil {
		return h
	}
	if beklenen != "" {
		if p, err := k.a.Arka.NoktadakiPencere(*fa.X, *fa.Y, d.mon); err != nil || p == nil || p.Tutamac != beklenen {
			return hataYap(protokol.HataOdakDegisti, "ögenin üstünde başka bir pencere var; tık verilmedi")
		}
	}
	dugme, sayi := fare.Sol, 1
	switch fa.Islem {
	case protokol.FareSag:
		dugme = fare.Sag
	case protokol.FareOrta:
		dugme = fare.Orta
	case protokol.FareCift:
		sayi = 2
	}
	s, h := k.fareCalistir(ctx, fa, dugme, sayi, "adım: "+fa.Islem)
	if h == nil && s.Pencere != nil && s.Pencere.PID != d.hedef.PID {
		r.Not = strings.TrimSpace(fmt.Sprintf("%s nokta başka bir pencerede: %s", r.Not, s.Pencere.Surec))
	}
	return h
}

// ogeBul, adimin ogesini cozer: numarayla depodan, adla agactan (yeni acilan
// pencere icin VarsayilanVarMs kadar bekler).
func (k *Kumanda) ogeBul(ctx context.Context, d *dizi, a protokol.Adim, r *protokol.AdimSonucu) (int, oge.Kayit, *hata) {
	if a.Oge > 0 {
		kayit, var_ := k.depo.Al(a.Oge)
		if !var_ {
			return 0, kayit, hataYap(protokol.HataOgeYok, "#%d diye bir öge okunmadı; ögeleri yeniden okuyun", a.Oge)
		}
		if a.Ad != "" && !oge.AdUyar(oge.Ham{Ad: kayit.Ad, Otomasyon: kayit.Otomasyon}, a.Ad) {
			return 0, kayit, hataYap(protokol.HataOgeYok, "#%d numaralı ögenin adı %q değil; ögeleri yeniden okuyun", a.Oge, a.Ad)
		}
		return a.Oge, kayit, nil
	}
	son := k.a.Simdi().Add(protokol.VarsayilanVarMs * time.Millisecond)
	for {
		l, _, h := k.ogeleriOku(ctx, d.hedef, d.mon)
		if h != nil {
			return 0, oge.Kayit{}, h
		}
		if h := okunamaz(d.hedef, l); h != nil {
			return 0, oge.Kayit{}, h
		}
		no := k.depo.Numarala(l)
		uyan := oge.Bul(l, a.Ad, a.Rol)
		if len(uyan) == 1 {
			for i := range l {
				if l[i].Anahtar == uyan[0].Anahtar && l[i].Tutamac == uyan[0].Tutamac {
					kayit, _ := k.depo.Al(no[i])
					return no[i], kayit, nil
				}
			}
		}
		if len(uyan) > 1 {
			for i := range l {
				for _, u := range uyan {
					if l[i].Anahtar == u.Anahtar && l[i].Tutamac == u.Tutamac && len(r.Adaylar) < 12 {
						r.Adaylar = append(r.Adaylar, oge.Protokole(no[i], l[i], d.hedef.Tutamac))
					}
				}
			}
			return 0, oge.Kayit{}, hataYap(protokol.HataCokOge, "%q adına %d öge uydu; numarasıyla seçin", a.Ad, len(uyan))
		}
		if !k.a.Simdi().Before(son) {
			return 0, oge.Kayit{}, hataYap(protokol.HataOgeYok, "%q adında öge yok (%d ms beklendi)", strings.TrimSpace(a.Rol+" "+a.Ad), protokol.VarsayilanVarMs)
		}
		if err := k.a.Uyu(ctx, varAralik); err != nil {
			return 0, oge.Kayit{}, hataCevir(err, protokol.HataIptal)
		}
	}
}

var ogeIsleri = map[string]string{
	protokol.AdimBas: oge.IsBas, protokol.AdimYaz: oge.IsYaz, protokol.AdimOdak: oge.IsOdak, protokol.AdimGor: oge.IsGor,
	protokol.AdimAc: oge.IsAc, protokol.AdimKapat: oge.IsKapat, protokol.AdimIsaretle: oge.IsIsaretle, protokol.AdimKaldir: oge.IsKaldir,
}

func (k *Kumanda) adimOge(ctx context.Context, d *dizi, a protokol.Adim, r *protokol.AdimSonucu) *hata {
	no, kayit, h := k.ogeBul(ctx, d, a, r)
	if h != nil {
		return h
	}
	r.Ne = strings.TrimSpace(fmt.Sprintf("#%d %s %s", no, oge.Rol(kayit.Tur), kayit.Ad))
	if kayit.Korunan {
		return hataYap(protokol.HataKorunanPencere, "#%d Maestro'nun onay yüzeyinde okundu: oraya girdi verilmez", no)
	}
	// Riskli ogeye (gonder, sil, ode) yalniz sahibine ayrica sorulmus dizide
	// ve adi adimda yaziliysa is yaptirilir: onay kartinda ne oldugu gorunsun.
	if oge.RiskliIs(ogeIsleri[a.Is]) {
		if riskli, neden := oge.Riskli(oge.Ham{Tur: kayit.Tur, Ad: kayit.Ad, Otomasyon: kayit.Otomasyon}); riskli {
			if !d.onayli {
				return hataYap(protokol.HataOnayGerek, "#%d %s: sahibine sormadan basılmaz", no, neden)
			}
			if !oge.AdTam(oge.Ham{Ad: kayit.Ad, Otomasyon: kayit.Otomasyon}, a.Ad) {
				return hataYap(protokol.HataOnayGerek, "#%d %s: onaylı dizide düğmenin tam adı da yazılmalı (bas #%d \"…\")", no, neden, no)
			}
		}
	}
	ne := "ögenin penceresi"
	p, err := pencereBilgisi(func() (*protokol.PencereBilgisi, error) {
		x, err := k.a.Arka.PencereOku(kayit.Tutamac, d.mon)
		return &x, err
	})
	if err != nil {
		return hataYap(protokol.HataOgeYok, "%s artık yok; ögeleri yeniden okuyun", ne)
	}
	if h := k.korunanDenetle(p, ne); h != nil { // Maestro kendi onay dugmesine basamaz
		return h
	}
	if p.Yukseltilmis {
		return hataYap(protokol.HataYukseltilmis, "%s yükseltilmiş (yönetici) bir sürecin (%s); Windows bu girdiyi engeller", ne, p.Surec)
	}
	once, err := k.a.Arka.Pencereler(true, d.mon)
	if err != nil {
		return hataCevir(err, protokol.HataIcHata)
	}
	// Numara baska bir pencerenin ogesiyse girdi yanlis yere gitmesin: hedef
	// verilmisse hata, verilmemisse hedef artik o penceredir.
	if !pencereVar(kapsam(d.hedef, once), kayit.Tutamac) {
		if d.secili {
			return hataYap(protokol.HataOgeYok, "#%d seçilen pencerede değil (%s); o pencereyi seçin", no, p.Surec)
		}
		d.hedef = *p
	}
	if h := k.sahibiDenetle(d, false); h != nil {
		return h
	}
	// Oge aranirken oturum kilitlenmis ya da gorev durdurulmus olabilir.
	if h := k.oturumDenetle(); h != nil {
		return h
	}
	if err := ctx.Err(); err != nil {
		return hataCevir(err, protokol.HataIptal)
	}
	// Odaklamak pencereyi one alabilir; sahibinin o an yazdigi tuslar oraya
	// gitmesin diye girdi sayilir.
	if a.Is == protokol.AdimOdak {
		if h := k.oneGetir(d, r); h != nil {
			return h
		}
	}
	is := oge.Is{Anahtar: kayit.Anahtar, Is: ogeIsleri[a.Is], Metin: a.Metin, Tur: kayit.Tur, Ad: kayit.Ad, Parola: kayit.Parola}
	s, err := k.a.Arka.OgeYap(ctx, kayit.Tutamac, is)
	r.Yontem = s.Yontem
	if err != nil {
		return hataCevir(err, protokol.HataIcHata)
	}
	if s.Suren != nil {
		return k.surenBekle(ctx, d, p, once, s.Suren, r)
	}
	switch s.Yontem {
	case oge.YontemFare: // oge kendisi basilamiyor: ortasina gercek tik
		x, y := s.Oge.Bolge.Sol+s.Oge.Bolge.Genislik/2, s.Oge.Bolge.Ust+s.Oge.Bolge.Yukseklik/2
		if h := k.altindakiDenetle(ctx, d, kayit, x, y); h != nil {
			return h
		}
		return k.adimFare(ctx, d, protokol.FareArg{Islem: protokol.FareTikla, X: &x, Y: &y}, kayit.Tutamac, r)
	case oge.YontemKlavye: // alan deger kabul etmiyor: odakla ve yaz
		if h := k.oneGetir(d, r); h != nil {
			return h
		}
		is.Is, is.Metin = oge.IsOdak, ""
		if _, err := k.a.Arka.OgeYap(ctx, kayit.Tutamac, is); err != nil {
			return hataCevir(err, protokol.HataIcHata)
		}
		if on, err := k.a.Arka.OnPlan(d.mon); err != nil || on == nil || on.Tutamac != kayit.Tutamac {
			return hataYap(protokol.HataOdakDegisti, "alanın penceresi önde değil; yazılmadı")
		}
		return k.adimKlavye(ctx, d, a.Metin, r)
	case oge.YontemDeger:
		n := utf8.RuneCountInString(a.Metin)
		switch {
		case s.Dogrulandi:
			r.Not = fmt.Sprintf("%d karakter, alandan okunup doğrulandı", n)
		case s.Dogrulanmaz:
			r.Not = fmt.Sprintf("%d karakter; alan geri okunamadı", n)
		default:
			r.Not = fmt.Sprintf("%d karakter yazıldı ama alan başka bir değer gösteriyor (biçimleme ya da sınır olabilir): ögeleri okuyup bakın", n)
		}
	case oge.YontemGerekmez:
		r.Not = "zaten bu durumda"
	}
	return nil
}

// altindakiDenetle, ogenin ortasina verilecek gercek tikin altinda riskli bir
// dugme olup olmadigina bakar: kapsayici ogenin adi riskli gorunmeyebilir.
// Ogenin kendisi riskliyse adi zaten sorulmustur.
func (k *Kumanda) altindakiDenetle(ctx context.Context, d *dizi, kayit oge.Kayit, x, y int) *hata {
	if riskli, _ := oge.Riskli(oge.Ham{Tur: kayit.Tur, Ad: kayit.Ad, Otomasyon: kayit.Otomasyon}); riskli {
		return nil
	}
	l, _, h := k.ogeleriOku(ctx, d.hedef, d.mon)
	if h != nil {
		return h
	}
	for _, o := range l {
		if riskli, neden := oge.Riskli(o); riskli && o.Anahtar != kayit.Anahtar && o.Bolge.Icinde(x, y) {
			return hataYap(protokol.HataOnayGerek, "tıklanacak yerdeki başka bir öge %s: ona kendi adıyla basın", neden)
		}
	}
	return nil
}

func pencereVar(l []protokol.PencereBilgisi, tutamac string) bool {
	for _, p := range l {
		if p.Tutamac == tutamac {
			return true
		}
	}
	return false
}

// surenBekle, donmeyen basmayi izler. Klasik uygulamada dugme bir iletisim
// kutusu acinca cagri kutu kapanana dek donmez: ayni surecin yeni penceresi
// (ya da pencerenin kapanmasi) isin yapildigini gosterir.
func (k *Kumanda) surenBekle(ctx context.Context, d *dizi, p *protokol.PencereBilgisi, once []protokol.PencereBilgisi, suren <-chan error, r *protokol.AdimSonucu) *hata {
	yeni := func() bool {
		l, err := k.a.Arka.Pencereler(true, d.mon)
		if err != nil {
			return false
		}
		if !pencereVar(l, p.Tutamac) {
			r.Not = "pencere kapandı"
			return true
		}
		for _, x := range l {
			if x.PID != 0 && x.PID == p.PID && !x.Bolge.Bos() && !pencereVar(once, x.Tutamac) {
				r.Not = "yeni pencere açıldı; kapanana dek programın ögeleri okunamayabilir"
				return true
			}
		}
		return false
	}
	for {
		select {
		case err := <-suren:
			if err == nil || yeni() {
				return nil
			}
			return hataCevir(err, protokol.HataIcHata)
		default:
		}
		if yeni() {
			return nil
		}
		if err := k.a.Uyu(ctx, surenAralik); err != nil {
			if errors.Is(ctx.Err(), context.DeadlineExceeded) { // basma basladi: yapilmis olabilir
				err = oge.ErrYanitsiz
			}
			return hataCevir(err, protokol.HataIptal)
		}
	}
}

func (k *Kumanda) adimBekle(ctx context.Context, d *dizi, a protokol.Adim, r *protokol.AdimSonucu) *hata {
	ms := a.Ms
	switch a.Kosul {
	case protokol.BekleSure:
		if err := k.a.Uyu(ctx, time.Duration(ms)*time.Millisecond); err != nil {
			return hataCevir(err, protokol.HataIptal)
		}
		return nil
	case protokol.BekleDurul:
		if ms == 0 {
			ms = protokol.VarsayilanDurulMs
		}
		if !k.durul(ctx, d, time.Duration(ms)*time.Millisecond) {
			r.Not = fmt.Sprintf("ekran %d ms içinde durulmadı", ms)
		}
		return nil
	}
	if ms == 0 {
		ms = protokol.VarsayilanVarMs
	}
	r.Ne = fmt.Sprintf("%q", oge.Kirp(a.Ad, 60))
	son := k.a.Simdi().Add(time.Duration(ms) * time.Millisecond)
	for {
		l, _, h := k.ogeleriOku(ctx, d.hedef, d.mon)
		// Pencere kapandiysa oge de yoktur; okunamamak "kayboldu" sayilmaz.
		if h != nil && (a.Kosul == protokol.BekleVar || h.kod != protokol.HataPencereYok && h.kod != protokol.HataOgeYok) {
			return h
		}
		var_ := false
		for _, x := range oge.Bul(l, a.Ad, a.Rol) {
			var_ = var_ || !x.EkranDisi && !x.Bolge.Bos()
		}
		// Yukseltilmis pencere yalniz kendi basligini verir: baslikla beklenir,
		// icindeki bir oge icin beklenmez.
		if h == nil && !var_ {
			if h := okunamaz(d.hedef, l); h != nil {
				return h
			}
		}
		if var_ == (a.Kosul == protokol.BekleVar) {
			return nil
		}
		if !k.a.Simdi().Before(son) {
			ne := "görünmedi"
			if a.Kosul == protokol.BekleYok {
				ne = "kaybolmadı"
			}
			return hataYap(protokol.HataOgeYok, "%q %d ms içinde %s", a.Ad, ms, ne)
		}
		if err := k.a.Uyu(ctx, varAralik); err != nil {
			return hataCevir(err, protokol.HataIptal)
		}
	}
}

// durul, hedefin goruntusu durulSakin boyunca degismeyene dek bekler; enCok
// asilirsa false. Sabit bekleme yerine kullanilir: hizli uygulamada hemen
// doner, yavas uygulamada erken davranmaz.
func (k *Kumanda) durul(ctx context.Context, d *dizi, enCok time.Duration) bool {
	b := d.hedef.Bolge
	if d.hedef.Tutamac != "" {
		if p, err := k.a.Arka.PencereOku(d.hedef.Tutamac, d.mon); err == nil {
			b = p.Bolge
		}
	}
	if b.Bos() {
		return true
	}
	son := k.a.Simdi().Add(enCok)
	var once *ekran.Kare
	sakin := k.a.Simdi()
	for {
		if k.a.Uyu(ctx, durulAralik) != nil {
			return false
		}
		kare, err := k.a.Arka.IzlemeKaresi(b)
		simdi := k.a.Simdi()
		if err != nil {
			return true
		}
		if once == nil || ekran.Fark(once, kare) > durulEsik {
			sakin = simdi
		}
		once = kare
		if simdi.Sub(sakin) >= durulSakin {
			return true
		}
		if !simdi.Before(son) {
			return false
		}
	}
}
