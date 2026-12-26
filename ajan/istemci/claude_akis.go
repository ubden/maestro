package istemci

import (
	"bytes"
	"encoding/json"
	"sort"
	"strconv"
	"strings"
	"time"
	"unicode/utf8"

	"github.com/ubden/maestro/protokol"
)

const (
	// claudeSatirSiniri, tek stream-json satirinin en buyuk boyutudur; asan
	// satir (ornegin cok buyuk arac ciktisi) atlanir.
	claudeSatirSiniri = 16 << 20
	// aracSatirSiniri, "[arac] ..." satirinin onekiyle birlikte en cok harf sayisi.
	aracSatirSiniri = 160
	aracOneki       = "[arac] "
)

// claudeOlayi, "claude -p --output-format stream-json --verbose" satirlarinin
// dayanilan alanlaridir. Bilinmeyen alanlar ve turler yok sayilir.
type claudeOlayi struct {
	Type            string  `json:"type"`
	Subtype         string  `json:"subtype"`
	SessionID       string  `json:"session_id"`
	ParentToolUseID *string `json:"parent_tool_use_id"`
	Message         *struct {
		ID      string          `json:"id"`
		Content json.RawMessage `json:"content"`
	} `json:"message"`
	// stream_event (--include-partial-messages verildiyse).
	APIMessageID string `json:"api_message_id"`
	Event        *struct {
		Type    string `json:"type"`
		Index   int    `json:"index"`
		Message *struct {
			ID string `json:"id"`
		} `json:"message"`
		ContentBlock *struct {
			Type string `json:"type"`
		} `json:"content_block"`
		Delta *struct {
			Type string `json:"type"`
			Text string `json:"text"`
		} `json:"delta"`
	} `json:"event"`
	// result.
	Result       *string  `json:"result"`
	NumTurns     *int     `json:"num_turns"`
	DurationMs   *int64   `json:"duration_ms"`
	TotalCostUSD *float64 `json:"total_cost_usd"`
	IsError      bool     `json:"is_error"`
}

// icerikBlogu, assistant iletisindeki tek icerik blogudur.
type icerikBlogu struct {
	Type  string          `json:"type"`
	Text  string          `json:"text"`
	ID    string          `json:"id"`
	Name  string          `json:"name"`
	Input json.RawMessage `json:"input"`
}

// claudeCevirici, claude'un stream-json ciktisini (io.Writer olarak) satir
// satir okuyup cikti cercevelerine cevirir: asistan metni "out", arac
// kullanimi "err" akisinda "[arac] Ad: ozet" satiri. JSON olmayan satir
// oldugu gibi "out"a gider.
type claudeCevirici struct {
	cikti  ciktiYaz
	tampon []byte
	atla   bool

	oturum       string
	son          *claudeOlayi // result olayi
	metinYazildi bool
	satirAcik    bool

	gecerliMesaj  string
	deltaMesaj    map[string]bool // metni parca parca (text_delta) gelen iletiler
	yazilanBlok   map[string]bool // ileti kimligi + metin (ayni blok iki kez gelirse)
	araclar       map[string]bool // yazilan tool_use kimlikleri
	metinBloklari map[int]bool    // parca modunda acik metin bloklari
}

func yeniClaudeCevirici(cikti ciktiYaz) *claudeCevirici {
	return &claudeCevirici{
		cikti:         cikti,
		deltaMesaj:    map[string]bool{},
		yazilanBlok:   map[string]bool{},
		araclar:       map[string]bool{},
		metinBloklari: map[int]bool{},
	}
}

// Write, gelen baytlari satirlara boler.
func (c *claudeCevirici) Write(p []byte) (int, error) {
	n := len(p)
	for len(p) > 0 {
		i := bytes.IndexByte(p, '\n')
		if i < 0 {
			if !c.atla {
				c.tampon = append(c.tampon, p...)
				if len(c.tampon) > claudeSatirSiniri {
					c.tampon = c.tampon[:0]
					c.atla = true
				}
			}
			break
		}
		if c.atla {
			c.atla = false
		} else {
			c.tampon = append(c.tampon, p[:i]...)
			c.satir(c.tampon)
			c.tampon = c.tampon[:0]
		}
		p = p[i+1:]
	}
	return n, nil
}

// bitir, sonda satir sonu olmadan kalan parcayi isler.
func (c *claudeCevirici) bitir() {
	if len(c.tampon) > 0 && !c.atla {
		c.satir(c.tampon)
	}
	c.tampon = nil
	c.satirKapat()
}

func (c *claudeCevirici) metinYaz(s string) {
	if s == "" {
		return
	}
	c.cikti(protokol.AkisOut, s)
	c.metinYazildi = true
	c.satirAcik = !strings.HasSuffix(s, "\n")
}

func (c *claudeCevirici) satirKapat() {
	if c.satirAcik {
		c.cikti(protokol.AkisOut, "\n")
		c.satirAcik = false
	}
}

func (c *claudeCevirici) satir(ham []byte) {
	ham = bytes.TrimRight(ham, "\r")
	if len(bytes.TrimSpace(ham)) == 0 {
		return
	}
	var o claudeOlayi
	if ham[0] != '{' || json.Unmarshal(ham, &o) != nil {
		c.satirKapat()
		c.cikti(protokol.AkisOut, metneCevir(ham)+"\n")
		return
	}
	if o.SessionID != "" {
		c.oturum = o.SessionID
	}
	ustDuzey := o.ParentToolUseID == nil || *o.ParentToolUseID == ""
	switch o.Type {
	case "assistant":
		if o.Message == nil {
			return
		}
		var bloklar []icerikBlogu
		if json.Unmarshal(o.Message.Content, &bloklar) != nil {
			return
		}
		for _, b := range bloklar {
			switch b.Type {
			case "text":
				if !ustDuzey || c.deltaMesaj[o.Message.ID] {
					continue
				}
				anahtar := o.Message.ID + "\x00" + b.Text
				if c.yazilanBlok[anahtar] {
					continue
				}
				c.yazilanBlok[anahtar] = true
				c.metinYaz(b.Text)
				c.satirKapat()
			case "tool_use":
				if b.ID != "" {
					if c.araclar[b.ID] {
						continue
					}
					c.araclar[b.ID] = true
				}
				c.cikti(protokol.AkisErr, aracOneki+aracOzeti(b.Name, b.Input)+"\n")
			}
		}
	case "stream_event":
		if o.Event == nil || !ustDuzey {
			return
		}
		switch o.Event.Type {
		case "message_start":
			if o.Event.Message != nil {
				c.gecerliMesaj = o.Event.Message.ID
			}
		case "content_block_start":
			if o.Event.ContentBlock != nil && o.Event.ContentBlock.Type == "text" {
				c.metinBloklari[o.Event.Index] = true
			}
		case "content_block_delta":
			if o.Event.Delta != nil && o.Event.Delta.Type == "text_delta" {
				id := o.APIMessageID
				if id == "" {
					id = c.gecerliMesaj
				}
				c.deltaMesaj[id] = true
				c.metinYaz(o.Event.Delta.Text)
			}
		case "content_block_stop":
			if c.metinBloklari[o.Event.Index] {
				delete(c.metinBloklari, o.Event.Index)
				c.satirKapat()
			}
		}
	case "result":
		kopya := o
		c.son = &kopya
		if o.Result != nil && !c.metinYazildi {
			c.metinYaz(*o.Result)
			c.satirKapat()
		}
	}
}

// sonuc, bitti.sonuc alanini kurar. Sure, result olayi yoksa olculen suredir.
func (c *claudeCevirici) sonuc(gecen time.Duration) protokol.ClaudeSonuc {
	s := protokol.ClaudeSonuc{Oturum: c.oturum, SureMs: gecen.Milliseconds()}
	if r := c.son; r != nil {
		if r.DurationMs != nil && *r.DurationMs > 0 {
			s.SureMs = *r.DurationMs
		}
		if r.NumTurns != nil {
			s.Tur = *r.NumTurns
		}
		s.MaliyetUSD = r.TotalCostUSD
		if r.Result != nil {
			s.Sonuc = baytKisalt(*r.Result, protokol.ClaudeSonucSiniri)
		}
		s.Hatali = r.IsError
	}
	return s
}

// baytKisalt, metni harf sinirinda bolmeden en cok n bayta indirir.
func baytKisalt(s string, n int) string {
	if len(s) <= n {
		return s
	}
	s = s[:n]
	for len(s) > 0 && !utf8.ValidString(s) {
		s = s[:len(s)-1]
	}
	return s
}

// harfKisalt, metni en cok n harfe indirir; kesilirse sona "…" koyar.
func harfKisalt(s string, n int) string {
	if utf8.RuneCountInString(s) <= n {
		return s
	}
	r := []rune(s)
	return string(r[:n-1]) + "…"
}

// aracOzeti, arac kullanimini tek satira indirir: "Bash: git status",
// "Read: C:\...\a.go", "Grep: desen · klasor".
func aracOzeti(ad string, girdi json.RawMessage) string {
	if ad == "" {
		ad = "araç"
	}
	var m map[string]json.RawMessage
	_ = json.Unmarshal(girdi, &m)
	dize := func(k string) string {
		var s string
		if ham, ok := m[k]; ok && json.Unmarshal(ham, &s) == nil {
			return s
		}
		return ""
	}
	ozet := ""
	switch ad {
	case "Grep", "Glob":
		ozet = dize("pattern")
		if y := dize("path"); y != "" && ozet != "" {
			ozet += " · " + y
		}
	case "TodoWrite":
		var l []json.RawMessage
		if json.Unmarshal(m["todos"], &l) == nil {
			ozet = strconv.Itoa(len(l)) + " madde"
		}
	}
	if ozet == "" {
		for _, k := range []string{"command", "file_path", "notebook_path", "pattern", "url", "query", "description", "prompt", "skill", "path"} {
			if v := dize(k); v != "" {
				ozet = v
				break
			}
		}
	}
	if ozet == "" {
		anahtarlar := make([]string, 0, len(m))
		for k := range m {
			anahtarlar = append(anahtarlar, k)
		}
		sort.Strings(anahtarlar)
		for _, k := range anahtarlar {
			if v := dize(k); v != "" {
				ozet = v
				break
			}
		}
	}
	satir := ad
	if ozet = strings.Join(strings.Fields(ozet), " "); ozet != "" {
		satir += ": " + ozet
	}
	return harfKisalt(satir, aracSatirSiniri-utf8.RuneCountInString(aracOneki))
}
