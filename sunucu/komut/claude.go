package komut

import (
	"encoding/json"
	"fmt"
	"io"
	"os"
	"strings"

	"github.com/ubden/maestro/protokol"
)

// cokluDeger, tekrarlanabilen bayraktir (--ek-arg X --ek-arg Y).
type cokluDeger []string

func (c *cokluDeger) String() string     { return strings.Join(*c, " ") }
func (c *cokluDeger) Set(v string) error { *c = append(*c, v); return nil }

// standartGirdi, "-" istemi icin okunur (sinamada degistirilir).
var standartGirdi io.Reader = os.Stdin

// claudeCalistir, ajanda Claude Code'u basiz calistirir: metin stdout'a,
// arac satirlari stderr'e akar; sonda oturum kimligi stderr'e yazilir.
// Cikis kodu gorevinkidir.
func claudeCalistir(arg []string, cikis, hataCikis io.Writer) (int, error) {
	fs := bayrakKumesi("claude", hataCikis)
	o := ortakBayraklar(fs)
	ajan := fs.String("ajan", "", "ajan adı ya da kimliği (boşsa varsayılan)")
	dizin := fs.String("dizin", "", "çalışma klasörü (boşsa kullanıcının ev klasörü)")
	model := fs.String("model", "", "model (--model)")
	devam := fs.String("devam", "", "sürdürülecek oturum kimliği (--resume)")
	izin := fs.String("izin-modu", "", "izin modu (--permission-mode)")
	var ekArg cokluDeger
	fs.Var(&ekArg, "ek-arg", "claude'a olduğu gibi eklenecek argüman (tekrarlanabilir)")
	zaman := fs.Int("zaman-asimi", 0, "saniye (0: varsayılan 1800)")
	oturum := fs.String("oturum", "", "servis kipinde hangi kullanıcının oturumunda (boşsa etkin konsol oturumu)")
	if err := ayristir(fs, arg); err != nil {
		return 0, err
	}
	istem := strings.Join(fs.Args(), " ")
	if strings.TrimSpace(istem) == "-" {
		ham, err := io.ReadAll(io.LimitReader(standartGirdi, 1<<20))
		if err != nil {
			return 0, hataYap(CikisKullanim, "istem standart girdiden okunamadı: %v", err)
		}
		istem = string(ham)
	}
	if strings.TrimSpace(istem) == "" {
		return 0, hataYap(CikisKullanim, "istem verilmedi (örnek: claude -- \"Yalnızca 'tamam' yaz.\")")
	}
	if *zaman < 0 {
		return 0, hataYap(CikisKullanim, "zaman aşımı eksi olamaz")
	}
	ist, err := o.istemci()
	if err != nil {
		return 0, err
	}
	ham, _ := json.Marshal(protokol.ClaudeArg{Istem: istem, Dizin: *dizin, Model: *model, EkArg: ekArg, Devam: *devam, IzinModu: *izin, Oturum: *oturum})
	satirSonu := true
	yaz := func(c *protokol.Cikti) {
		if c.Akis == protokol.AkisErr {
			io.WriteString(hataCikis, c.Veri)
			return
		}
		io.WriteString(cikis, c.Veri)
		satirSonu = strings.HasSuffix(c.Veri, "\n")
	}
	b, err := ist.akisliGorev(protokol.GorevIstegi{Ajan: *ajan, Tur: protokol.TurClaude, Arg: ham, ZamanAsimiSn: *zaman}, yaz)
	if err != nil {
		return 0, err
	}
	if !satirSonu {
		io.WriteString(cikis, "\n")
	}
	var s protokol.ClaudeSonuc
	if len(b.Sonuc) > 0 && json.Unmarshal(b.Sonuc, &s) == nil && s.Oturum != "" {
		ozet := fmt.Sprintf("oturum: %s (%d tur, %.1f sn", s.Oturum, s.Tur, float64(s.SureMs)/1000)
		if s.MaliyetUSD != nil {
			ozet += fmt.Sprintf(", %.4f USD", *s.MaliyetUSD)
		}
		fmt.Fprintln(hataCikis, ozet+")")
	}
	return bittiKodu(b)
}
