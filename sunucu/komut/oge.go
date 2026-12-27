package komut

import (
	"encoding/json"
	"flag"
	"fmt"
	"io"
	"os"
	"strconv"
	"strings"
	"time"
	"unicode"

	"github.com/ubden/maestro/protokol"
)

// Oge komutlari (ajan 0.9.0): ogeler, adim, adim-onayli. adim-onayli ayri bir
// komuttur: gonderen, para harcayan ya da silen ogeye yalniz onunla basilir ve
// izin listesinde yer almaz, yani sahibine her seferinde sorulur.

const (
	CikisOgeYok     = 111 // oge yok, degisti ya da beklenen gorunmedi
	CikisCokOge     = 112 // ada birden cok oge uydu
	CikisOgeIslem   = 113 // oge bu isi desteklemiyor, etkin degil ya da parola alani
	CikisOnayGerek  = 114 // gonderen / para harcayan / silen oge: adim-onayli ister
	CikisUygYanitsz = 115 // uygulama yanit vermedi (is yapilmis olabilir)
)

const ogeKullanim = `Ögeler ve adımlar (Windows ajanı 0.9.0+): koordinat yerine düğmenin, alanın kendisi
  ogeler <ajan> [seçici] [--ara M] [--hepsi] [--en-cok N] [--json]
      Pencerenin düğmeleri, alanları, listeleri: numara, rol, ad, değer, durum, konum. Yalnız okur.
      Numara aynı öge için değişmez. Parola alanının değeri okunmaz.
  adim <ajan> [seçici] '<adım>' '<adım>' ... [--ogeler [--ara M]] [--ekran DOSYA] [--json]
      Adımları tek görevde sırayla yapar (en çok 25), ilk hatada durur. Ögeyle yapılan iş imleci
      oynatmaz, pencereyi öne getirmez; her adımdan sonra ekranın durulmasını kendisi bekler.
        odakla notepad | odakla "Başlıkta geçen" | odakla 0x1a2b    hedef pencere (açılmasını bekler)
        bas #4012 | bas "Kaydet" | bas düğme "Kaydet"               ad: açılan pencerede de aranır
        yaz #4013 "metin" | yaz "Alan adı" "metin"                  alanın içeriği bu olur
        yaz "metin" | yaz #4013 -                                   odağa yazar | metin standart girdiden
        odak | gor | ac | kapat | isaretle | isareti-kaldir #N      alan odağı, kaydır-göster, aç/kapat, onay kutusu
        tus ctrl+s | tus tab 3 | tikla X Y [cift|sag|orta] | kaydir -5 [X Y]
        bekle durul [3s] | bekle 500ms | bekle var "Ad" [10s] | bekle yok "Ad" [10s]
      Örnek: maestro-ajan adim "Ana PC" --surec notepad 'yaz "Merhaba"' 'tus ctrl+s' 'yaz "Dosya adı" "not.txt"' 'bas "Kaydet"'
  adim-onayli ...  aynı, ama "Gönder", "Sil", "Satın al", "Onayla" gibi düğmelere de basar (adı adımda yazılmalı).
  Seçici: --surec S | --baslik B | --tutamac H; yoksa ön plandaki pencere.
`

// parca, adim satirinin bir sozudur.
type parca struct {
	s      string
	tirnak bool
}

// parcala, adim satirini sozlere ayirir; cift tirnak icinde \" \\ \n \t.
func parcala(s string) ([]parca, error) {
	var l []parca
	r := []rune(s)
	for i := 0; i < len(r); {
		if unicode.IsSpace(r[i]) {
			i++
			continue
		}
		var b strings.Builder
		if r[i] == '"' || r[i] == '“' || r[i] == '”' {
			i++
			kapandi := false
			for i < len(r) {
				if r[i] == '\\' && i+1 < len(r) {
					switch r[i+1] {
					case 'n':
						b.WriteByte('\n')
					case 't':
						b.WriteByte('\t')
					case '"', '\\':
						b.WriteRune(r[i+1])
					default: // C:\Klasor gibi: ters bolu oldugu gibi
						b.WriteRune('\\')
						b.WriteRune(r[i+1])
					}
					i += 2
					continue
				}
				if r[i] == '"' || r[i] == '”' {
					i++
					kapandi = true
					break
				}
				b.WriteRune(r[i])
				i++
			}
			if !kapandi {
				return nil, fmt.Errorf("kapanmayan tırnak")
			}
			l = append(l, parca{b.String(), true})
			continue
		}
		for i < len(r) && !unicode.IsSpace(r[i]) {
			b.WriteRune(r[i])
			i++
		}
		l = append(l, parca{b.String(), false})
	}
	return l, nil
}

var adimAdlari = map[string]string{
	"odakla": protokol.AdimOdakla, "bas": protokol.AdimBas, "yaz": protokol.AdimYaz, "odak": protokol.AdimOdak, "gor": protokol.AdimGor,
	"gör": protokol.AdimGor, "ac": protokol.AdimAc, "aç": protokol.AdimAc, "kapat": protokol.AdimKapat, "isaretle": protokol.AdimIsaretle,
	"işaretle": protokol.AdimIsaretle, "isareti-kaldir": protokol.AdimKaldir, "işareti-kaldır": protokol.AdimKaldir, "tus": protokol.AdimTus,
	"tuş": protokol.AdimTus, "tikla": protokol.AdimTikla, "tıkla": protokol.AdimTikla, "kaydir": protokol.AdimKaydir, "kaydır": protokol.AdimKaydir,
	"bekle": protokol.AdimBekle,
}

// adimCoz, bir adim satirini cozer. stdin, "yaz ... -" icindir.
func adimCoz(satir string, stdin func() (string, error)) (protokol.Adim, error) {
	var a protokol.Adim
	p, err := parcala(satir)
	if err != nil {
		return a, err
	}
	if len(p) == 0 {
		return a, fmt.Errorf("boş adım")
	}
	is, var_ := adimAdlari[p[0].s]
	if !var_ || p[0].tirnak {
		return a, fmt.Errorf("bilinmeyen adım %q (odakla, bas, yaz, odak, gor, ac, kapat, isaretle, isareti-kaldir, tus, tikla, kaydir, bekle)", p[0].s)
	}
	a.Is = is
	p = p[1:]
	sayi := func(x parca) (int, error) {
		n, err := strconv.Atoi(x.s)
		if err != nil || x.tirnak {
			return 0, fmt.Errorf("tamsayı bekleniyordu: %q", x.s)
		}
		return n, nil
	}
	sure := func(x parca) (int, error) {
		// "3" = 3 sn. Buyuk sayi belirsizdir (saniye mi, milisaniye mi): birim ister.
		if n, err := strconv.Atoi(x.s); err == nil && !x.tirnak && n >= 1 && n <= 60 {
			return n * 1000, nil
		}
		d, err := time.ParseDuration(x.s)
		if err != nil || x.tirnak || d < 0 {
			return 0, fmt.Errorf("süre 500ms ya da 3s biçiminde olmalı: %q", x.s)
		}
		return int(d.Milliseconds()), nil
	}
	// oge: #N ["ad"] | [rol] "ad" | tirnaksiz ad
	oge := func(p []parca) error {
		if len(p) > 0 && !p[0].tirnak && strings.HasPrefix(p[0].s, "#") {
			n, err := strconv.Atoi(p[0].s[1:])
			if err != nil || n <= 0 || len(p) > 2 || len(p) == 2 && !p[1].tirnak {
				return fmt.Errorf("öge #4012 ya da #4012 \"Ad\" biçiminde olmalı")
			}
			a.Oge = n
			if len(p) == 2 {
				a.Ad = p[1].s
			}
			return nil
		}
		var ad, rol []string
		for i, x := range p {
			switch {
			case x.tirnak && i == len(p)-1:
				ad, rol = []string{x.s}, ad
			case x.tirnak:
				return fmt.Errorf("adın ardında fazladan söz var: %q", p[i+1].s)
			default:
				ad = append(ad, x.s)
			}
		}
		a.Ad, a.Rol = strings.Join(ad, " "), strings.Join(rol, " ")
		if a.Ad == "" {
			return fmt.Errorf("öge numarası (#4012) ya da adı (\"Kaydet\") gerekir")
		}
		return nil
	}
	nokta := func(p []parca) error {
		x, e1 := sayi(p[0])
		y, e2 := sayi(p[1])
		if e1 != nil || e2 != nil {
			return fmt.Errorf("X Y tamsayı olmalı")
		}
		a.X, a.Y = &x, &y
		return nil
	}
	switch is {
	case protokol.AdimOdakla:
		if len(p) != 1 {
			return a, fmt.Errorf("odakla notepad, odakla \"Başlık\" ya da odakla 0x1a2b")
		}
		switch {
		case p[0].tirnak:
			a.Pencere = &protokol.PencereSecici{Baslik: p[0].s}
		case strings.HasPrefix(p[0].s, "0x"):
			a.Pencere = &protokol.PencereSecici{Tutamac: p[0].s}
		default:
			a.Pencere = &protokol.PencereSecici{Surec: p[0].s}
		}
	case protokol.AdimYaz:
		if len(p) == 0 {
			return a, fmt.Errorf("yaz #4013 \"metin\", yaz \"Alan adı\" \"metin\" ya da yaz \"metin\"")
		}
		son := p[len(p)-1]
		switch {
		case son.tirnak:
			a.Metin = son.s
		case son.s == "-":
			if a.Metin, err = stdin(); err != nil {
				return a, err
			}
		default:
			return a, fmt.Errorf("yazılacak metin çift tırnak içinde olmalı (ya da standart girdi için -)")
		}
		if len(p) > 1 {
			if err := oge(p[:len(p)-1]); err != nil {
				return a, err
			}
		}
	case protokol.AdimTus:
		if len(p) == 0 {
			return a, fmt.Errorf("tus ctrl+s ya da tus tab 3")
		}
		if n, err := strconv.Atoi(p[len(p)-1].s); err == nil && len(p) > 1 {
			a.Tekrar = n
			p = p[:len(p)-1]
		}
		for _, x := range p {
			a.Tuslar = append(a.Tuslar, x.s)
		}
	case protokol.AdimTikla:
		if len(p) != 2 && len(p) != 3 {
			return a, fmt.Errorf("tikla X Y [cift|sag|orta]")
		}
		if err := nokta(p); err != nil {
			return a, err
		}
		if len(p) == 3 {
			a.Tik = p[2].s
		}
	case protokol.AdimKaydir:
		if len(p) != 1 && len(p) != 3 {
			return a, fmt.Errorf("kaydir -5 [X Y] (artı yukarı, eksi aşağı)")
		}
		if a.Dikey, err = sayi(p[0]); err != nil {
			return a, err
		}
		if len(p) == 3 {
			return a, nokta(p[1:])
		}
	case protokol.AdimBekle:
		if len(p) == 0 {
			return a, fmt.Errorf("bekle durul, bekle 500ms, bekle var \"Ad\" ya da bekle yok \"Ad\"")
		}
		switch p[0].s {
		case protokol.BekleDurul, protokol.BekleVar, protokol.BekleYok:
			a.Kosul = p[0].s
			p = p[1:]
			if n := len(p); n > 0 && !p[n-1].tirnak && (a.Kosul == protokol.BekleDurul || n > 1) {
				if a.Ms, err = sure(p[n-1]); err != nil {
					return a, err
				}
				p = p[:n-1]
			}
			if a.Kosul == protokol.BekleDurul {
				if len(p) > 0 {
					return a, fmt.Errorf("bekle durul [3s]")
				}
				return a, nil
			}
			return a, oge(p)
		}
		a.Kosul = protokol.BekleSure
		if len(p) != 1 {
			return a, fmt.Errorf("bekle 500ms")
		}
		a.Ms, err = sure(p[0])
		return a, err
	default:
		return a, oge(p)
	}
	return a, nil
}

func seciciBayraklari(fs *flag.FlagSet, s *protokol.PencereSecici) {
	fs.StringVar(&s.Tutamac, "tutamac", "", "pencere tutamacı (pencereler listesinden)")
	fs.StringVar(&s.Baslik, "baslik", "", "başlıkta geçen")
	fs.StringVar(&s.Surec, "surec", "", "süreç adı")
}

// ogelerYaz, ogeleri okunur bicimde yazar.
func ogelerYaz(w io.Writer, s protokol.OgelerSonuc) {
	if p := s.Pencere; p != nil {
		fmt.Fprintf(w, "%q (%s, %s) %d öge", p.Baslik, p.Surec, p.Tutamac, s.Toplam)
		if len(s.Ogeler) < s.Toplam {
			fmt.Fprintf(w, ", %d gösterilen (--ara ile daraltın)", len(s.Ogeler))
		} else if s.Kesildi {
			fmt.Fprint(w, ", pencere çok büyük: kalanı okunmadı")
		}
		fmt.Fprintf(w, " · %d ms\n", s.SureMs)
	}
	pencere := ""
	for _, o := range s.Ogeler {
		if o.Pencere != pencere {
			pencere = o.Pencere
			if pencere == "" {
				fmt.Fprintln(w, "asıl pencere:")
			} else {
				fmt.Fprintf(w, "açılan pencere %s:\n", pencere)
			}
		}
		fmt.Fprintln(w, ogeSatiri(o))
	}
	if s.Not != "" {
		fmt.Fprintln(w, "Not:", s.Not)
	}
}

func ogeSatiri(o protokol.Oge) string {
	var b strings.Builder
	fmt.Fprintf(&b, "#%d %s", o.No, o.Rol)
	if o.Ad != "" {
		fmt.Fprintf(&b, " %q", o.Ad)
	} else if o.Kimlik != "" {
		fmt.Fprintf(&b, " kimlik=%s", o.Kimlik)
	}
	if o.Deger != "" {
		fmt.Fprintf(&b, " =%q", o.Deger)
	}
	if len(o.Islemler) > 0 {
		fmt.Fprintf(&b, " [%s]", strings.Join(o.Islemler, ","))
	}
	if len(o.Durum) > 0 {
		fmt.Fprintf(&b, " {%s}", strings.Join(o.Durum, ", "))
	}
	if !o.Bolge.Bos() {
		fmt.Fprintf(&b, " %d,%d", o.Bolge.Sol+o.Bolge.Genislik/2, o.Bolge.Ust+o.Bolge.Yukseklik/2)
	}
	return b.String()
}

func pencereAdaylari(w io.Writer, l []protokol.PencereBilgisi) {
	for _, p := range l {
		fmt.Fprintf(w, "  aday: %s %s %q\n", p.Tutamac, p.Surec, p.Baslik)
	}
}

func ogelerKomut(arg []string, cikis, hataCikis io.Writer) (int, error) {
	fs, g := girdiBayraklari("ogeler", hataCikis)
	var a protokol.OgelerArg
	seciciBayraklari(fs, &a.PencereSecici)
	fs.StringVar(&a.Ara, "ara", "", "adında, değerinde ya da rolünde geçen")
	fs.BoolVar(&a.EkranDisi, "hepsi", false, "kaydırınca görünecek ögeler de")
	fs.IntVar(&a.EnCok, "en-cok", 0, "en çok kaç öge (0: 150, en çok 600)")
	if err := girdiAyristir(fs, arg); err != nil {
		return 0, err
	}
	if fs.NArg() != 1 {
		return 0, hataYap(CikisKullanim, "kullanım: ogeler <ajan> [--surec S|--baslik B|--tutamac H] [--ara M]")
	}
	a.Oturum = *g.oturum
	b, err := g.gorevCalistir(fs.Arg(0), protokol.TurOgeler, a, hataCikis)
	if err != nil {
		return 0, err
	}
	var s protokol.OgelerSonuc
	_ = json.Unmarshal(b.Sonuc, &s)
	if b.Hata != "" || b.Kod != 0 {
		pencereAdaylari(hataCikis, s.Adaylar)
		return girdiSonu(b)
	}
	if *g.json {
		jsonCikti(cikis, s)
		return 0, nil
	}
	ogelerYaz(cikis, s)
	return 0, nil
}

// adimlarCoz, adim komutunun argumanlarini cozer.
func adimlarCoz(fs *flag.FlagSet, arg []string, onayli bool, stdin io.Reader) (ajan string, a protokol.AdimlarArg, ekran string, err error) {
	a.Onayli = onayli
	seciciBayraklari(fs, &a.PencereSecici)
	fs.BoolVar(&a.Ogeler, "ogeler", false, "sonunda pencerenin ögelerini de yaz")
	fs.StringVar(&a.Ara, "ara", "", "--ogeler: adında, değerinde ya da rolünde geçen")
	fs.IntVar(&a.EnCok, "en-cok", 0, "--ogeler: en çok kaç öge")
	fs.StringVar(&ekran, "ekran", "", "sonunda pencerenin görüntüsünü bu dosyaya ya da klasöre al")
	if err = girdiAyristir(fs, arg); err != nil {
		return
	}
	if fs.NArg() < 2 {
		err = hataYap(CikisKullanim, "kullanım: %s <ajan> [--surec S] '<adım>' '<adım>' ... (adımlar: maestro-ajan yardim)", fs.Name())
		return
	}
	if fs.NArg()-1 > protokol.EnCokAdim {
		err = hataYap(CikisKullanim, "tek seferde en çok %d adım", protokol.EnCokAdim)
		return
	}
	okundu := false
	girdi := func() (string, error) {
		if okundu {
			return "", fmt.Errorf("standart girdi (-) yalnız bir adımda kullanılabilir")
		}
		okundu = true
		ham, err := io.ReadAll(io.LimitReader(stdin, enCokStdin+1))
		if err != nil || len(ham) > enCokStdin {
			return "", fmt.Errorf("standart girdi okunamadı ya da 64 KiB'tan uzun")
		}
		return strings.TrimSuffix(strings.TrimSuffix(string(ham), "\n"), "\r"), nil
	}
	for i, satir := range fs.Args()[1:] {
		x, e := adimCoz(satir, girdi)
		if e != nil {
			err = hataYap(CikisKullanim, "%d. adım: %v (hiçbir adım yapılmadı)", i+1, e)
			return
		}
		a.Adimlar = append(a.Adimlar, x)
	}
	return fs.Arg(0), a, ekran, nil
}

func adimlarYaz(w io.Writer, s protokol.AdimlarSonuc) {
	for _, r := range s.Adimlar {
		im := "✓"
		if r.Hata != "" {
			im = "✗"
		}
		fmt.Fprintf(w, "%s %d. %s", im, r.No, r.Is)
		if r.Ne != "" {
			fmt.Fprintf(w, " %s", r.Ne)
		}
		if r.Yontem != "" {
			fmt.Fprintf(w, " (%s, %d ms)", r.Yontem, r.SureMs)
		} else {
			fmt.Fprintf(w, " (%d ms)", r.SureMs)
		}
		if r.Not != "" {
			fmt.Fprintf(w, " · %s", r.Not)
		}
		if r.Hata != "" {
			fmt.Fprintf(w, " · %s", r.Ileti)
		}
		fmt.Fprintln(w)
		for _, o := range r.Adaylar {
			fmt.Fprintln(w, "    aday:", ogeSatiri(o))
		}
	}
	if n := s.Istenen - len(s.Adimlar); n > 0 {
		fmt.Fprintf(w, "  kalan %d adım yapılmadı\n", n)
	}
	pencereAdaylari(w, s.Adaylar)
	if p := s.OnPlan; p != nil {
		fmt.Fprintf(w, "Ön planda: %q (%s) · toplam %d ms\n", p.Baslik, p.Surec, s.SureMs)
	}
	kullaniciYaz(w, s.Kullanici)
}

func adimKomut(onayli bool, arg []string, cikis, hataCikis io.Writer) (int, error) {
	ad := "adim"
	if onayli {
		ad = "adim-onayli"
	}
	fs, g := girdiBayraklari(ad, hataCikis)
	ajan, a, ekran, err := adimlarCoz(fs, arg, onayli, os.Stdin)
	if err != nil {
		return 0, err
	}
	a.Oturum = *g.oturum
	b, err := g.gorevCalistir(ajan, protokol.TurAdimlar, a, io.Discard) // ileti asagida, adimlariyla birlikte
	if err != nil {
		return 0, err
	}
	var s protokol.AdimlarSonuc
	_ = json.Unmarshal(b.Sonuc, &s)
	if *g.json {
		jsonCikti(cikis, s)
	} else {
		adimlarYaz(cikis, s)
		if s.Ogeler != nil {
			ogelerYaz(cikis, *s.Ogeler)
		}
	}
	// Goruntu hata halinde de alinir: ne oldugunu gosterir.
	if ekran != "" && len(s.Adimlar) > 0 {
		e := []string{ajan, "--pencere", "--ustune-yaz", "-o", ekran}
		if *g.oturum != "" {
			e = append(e, "--oturum", *g.oturum)
		}
		if _, err := ekranKomut(append(ortakTasi(fs), e...), cikis, hataCikis); err != nil {
			fmt.Fprintln(hataCikis, "[ekran]", err)
		}
	}
	return girdiSonu(b)
}

// ortakTasi, verilmis ortak bayraklari (baglanti, kaynak) ic komuta tasir.
func ortakTasi(fs *flag.FlagSet) []string {
	var l []string
	fs.Visit(func(f *flag.Flag) {
		switch f.Name {
		case "tutamac", "baslik", "surec", "ogeler", "ara", "en-cok", "ekran", "json", "oturum", "zaman-asimi":
			return
		}
		l = append(l, "--"+f.Name+"="+f.Value.String())
	})
	return l
}
