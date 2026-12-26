package merkez

import (
	"bufio"
	"bytes"
	"encoding/json"
	"errors"
	"io"
	"log"
	"net/http"
	"os"
	"strconv"
	"strings"
	"sync"
	"time"
	"unicode"

	"github.com/ubden/maestro/protokol"
)

// Asama 9: ekran ve girdi gorevlerinin kullanim kaydi. Her istek (kim, ne
// zaman, hangi ajan, ne ozeti) ve sonucu veri klasorundeki kullanim.jsonl'e
// satir satir yazilir ve merkez gunlugune ozetlenir. Ekran goruntusunun
// pikselleri, yazilan metin ve pano icerigi hicbir zaman yazilmaz: ozet
// protokol.KullanimOzeti'nden gelir (yalniz uzunluk ve "metin gizli").

// KullanimDosyasi, kullanim kaydinin dosya adidir (veri klasorunde).
const KullanimDosyasi = "kullanim.jsonl"

const (
	kullanimEnBuyuk     = 4 << 20 // bunu asinca .1'e tasinir
	ozelSonucOmru       = time.Minute
	kaynakEnCok         = 80
	kullanimVarsayilanN = 50
	kullanimEnCokN      = 500
)

type kullanimGunlugu struct {
	mu     sync.Mutex
	yol    string
	gunluk *log.Logger
}

func (k *kullanimGunlugu) yaz(kayit protokol.KullanimKaydi) {
	ham, err := json.Marshal(kayit)
	if err != nil {
		return
	}
	k.mu.Lock()
	defer k.mu.Unlock()
	if b, err := os.Stat(k.yol); err == nil && b.Size() > kullanimEnBuyuk {
		_ = os.Rename(k.yol, k.yol+".1")
	}
	f, err := os.OpenFile(k.yol, os.O_CREATE|os.O_APPEND|os.O_WRONLY, 0o600)
	if err != nil {
		k.gunluk.Printf("kullanım kaydı yazılamadı: %v", err)
		return
	}
	defer f.Close()
	_, _ = f.Write(append(ham, '\n'))
}

// kaynakTemizle, istegin bildirdigi kaynagi tek satira indirir ve kisaltir.
func kaynakTemizle(s string) string {
	s = strings.Map(func(r rune) rune {
		if unicode.IsSpace(r) {
			return ' '
		}
		if unicode.IsControl(r) || unicode.Is(unicode.Cf, r) {
			return -1
		}
		return r
	}, s)
	s = strings.Join(strings.Fields(s), " ")
	if r := []rune(s); len(r) > kaynakEnCok {
		s = string(r[:kaynakEnCok])
	}
	if s == "" {
		return "bilinmiyor"
	}
	return s
}

// kullanimBasladi, Asama 9 gorevinin istegini kayda gecirir.
func (m *Merkez) kullanimBasladi(g *gorev) {
	ne := "ekran/girdi"
	if g.tur == protokol.TurTv {
		ne = "tv"
	}
	m.gunluk.Printf("%s isteği: %s %s → %s (%s), isteyen %s, görev %s", ne, g.tur, g.ozet, g.ajanID, g.ajanAd, g.kaynak, g.id)
	m.kullanim.yaz(protokol.KullanimKaydi{Zaman: g.baslangic, Olay: "basladi", Gorev: g.id, Ajan: g.ajanID, AjanAd: g.ajanAd, Tur: g.tur, Ozet: g.ozet, Kaynak: g.kaynak, Gizli: g.gizli})
}

// kullanimBitti, Asama 9 gorevinin sonucunu kayda gecirir.
func (m *Merkez) kullanimBitti(g *gorev, kod int, hata string) {
	k := kod
	m.kullanim.yaz(protokol.KullanimKaydi{Zaman: m.simdi().UTC(), Olay: "bitti", Gorev: g.id, Ajan: g.ajanID, AjanAd: g.ajanAd, Tur: g.tur, Ozet: g.ozet, Kaynak: g.kaynak, Kod: &k, Hata: hata, Gizli: g.gizli})
}

// sonucuAyir, saklanacak (gizli alanlari cikarilmis) sonucu ve yalniz ilk
// tuketiciye verilecek tam sonucu ayirir. g.mu tutulur.
func (g *gorev) sonucuAyirKilitli(sonuc json.RawMessage) {
	g.sonuc = sonuc
	if !protokol.KayitliTur(g.tur) {
		return
	}
	if gizli, degisti := protokol.GizliAlanlariKaldir(g.tur, sonuc); degisti {
		g.sonuc, g.ozelSonuc = gizli, sonuc
		g.ozelSayac = time.AfterFunc(ozelSonucOmru, func() {
			g.mu.Lock()
			g.ozelSonuc = nil
			g.mu.Unlock()
		})
	}
}

// teslimSonucuKilitli, bitmis gorevin sonucunu bir kez tam (piksel ya da
// pano dahil) verir; sonrakiler saklanan (gizlisi cikarilmis) sonucu alir.
// g.mu tutulur.
func (g *gorev) teslimSonucuKilitli() json.RawMessage {
	if g.ozelSonuc != nil {
		s := g.ozelSonuc
		g.ozelSonuc = nil
		if g.ozelSayac != nil {
			g.ozelSayac.Stop()
		}
		return s
	}
	return g.sonuc
}

// kullanimIsle, GET /yerel/kullanim?ajan=<ad|kimlik>&n=<sayi>: kullanim
// kaydinin son satirlari (en yeni sonda).
func (m *Merkez) kullanimIsle(w http.ResponseWriter, r *http.Request) {
	n := kullanimVarsayilanN
	if s := r.URL.Query().Get("n"); s != "" {
		v, err := strconv.Atoi(s)
		if err != nil || v < 1 {
			hataYaz(w, http.StatusBadRequest, protokol.HataGecersizIstek)
			return
		}
		n = min(v, kullanimEnCokN)
	}
	ajanID := ""
	if s := strings.TrimSpace(r.URL.Query().Get("ajan")); s != "" {
		a, ch := m.ajanCoz(s)
		if ch != nil {
			jsonYaz(w, ch.durum, ch.govde)
			return
		}
		ajanID = a.ID
	}
	l, err := m.kullanimOku(ajanID, n)
	if err != nil {
		m.icHata(w, "kullanım kaydı okunamadı", err)
		return
	}
	jsonYaz(w, http.StatusOK, l)
}

func (m *Merkez) kullanimOku(ajanID string, n int) ([]protokol.KullanimKaydi, error) {
	m.kullanim.mu.Lock()
	defer m.kullanim.mu.Unlock()
	l := []protokol.KullanimKaydi{}
	for _, yol := range []string{m.kullanim.yol + ".1", m.kullanim.yol} {
		ham, err := os.ReadFile(yol)
		if errors.Is(err, os.ErrNotExist) {
			continue
		}
		if err != nil {
			return nil, err
		}
		s := bufio.NewScanner(bytes.NewReader(ham))
		s.Buffer(make([]byte, 0, 64<<10), 1<<20)
		for s.Scan() {
			var k protokol.KullanimKaydi
			if json.Unmarshal(s.Bytes(), &k) != nil || (ajanID != "" && k.Ajan != ajanID) {
				continue
			}
			l = append(l, k)
		}
		if err := s.Err(); err != nil && !errors.Is(err, io.EOF) {
			return nil, err
		}
	}
	if len(l) > n {
		l = l[len(l)-n:]
	}
	return l, nil
}
