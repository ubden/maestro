package istemci

import (
	"bytes"
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
	"unicode/utf8"

	"github.com/ubden/maestro/protokol"
)

// testdata/claude altindaki kayitlar, claude 2.1.332 ile
// gercekten alinmis "claude -p --output-format stream-json --verbose"
// ciktilaridir (yollar, kimlikler ve maliyet uydurma, buyuk listeler cikarilmis, olay turleri ve
// dayanilan alanlar oldugu gibi):
//   - metin.jsonl: "Yalnızca 'tamam' yaz." (system/init, system/commands_changed,
//     assistant [text], rate_limit_event, result)
//   - arac-kismi.jsonl: Glob aracini kullanan istem, --include-partial-messages
//     ile (stream_event message_start/content_block_*/message_delta/message_stop,
//     assistant [thinking], assistant [tool_use], user [tool_result], result)

func kayitOku(t *testing.T, ad string) []byte {
	t.Helper()
	ham, err := os.ReadFile(filepath.Join("testdata", "claude", ad))
	if err != nil {
		t.Fatal(err)
	}
	return ham
}

// cevir, veriyi verilen parca boyutuyla ceviriciye yazar.
func cevir(veri []byte, parca int) (string, string, *claudeCevirici) {
	var top toplayici
	c := yeniClaudeCevirici(top.yaz)
	for i := 0; i < len(veri); i += parca {
		c.Write(veri[i:min(i+parca, len(veri))])
	}
	c.bitir()
	out, err := top.cikti()
	return out, err, c
}

func TestClaudeCeviriciMetinKaydi(t *testing.T) {
	ham := kayitOku(t, "metin.jsonl")
	for _, parca := range []int{1, 7, 4096, len(ham)} {
		out, errc, c := cevir(ham, parca)
		if out != "tamam\n" || errc != "" {
			t.Fatalf("parca %d: out=%q err=%q", parca, out, errc)
		}
		s := c.sonuc(time.Second)
		if s.Oturum != "00000000-0000-4000-8000-0000000000a1" || s.Tur != 1 || s.SureMs != 5025 || s.Sonuc != "tamam" || s.Hatali {
			t.Fatalf("sonuc yanlis: %#v", s)
		}
		if s.MaliyetUSD == nil || *s.MaliyetUSD != 0.0123 {
			t.Fatalf("maliyet yanlis: %v", s.MaliyetUSD)
		}
	}
}

func TestClaudeCeviriciAracVeParcaliKayit(t *testing.T) {
	out, errc, c := cevir(kayitOku(t, "arac-kismi.jsonl"), 333)
	// Metin parca parca (text_delta) geldi; tam assistant iletisindeki ayni
	// metin ikinci kez yazilmamali.
	if out != "tamam\n" {
		t.Fatalf("out=%q", out)
	}
	if errc != `[arac] Glob: *.err · C:\Users\kullanici\calisma`+"\n" {
		t.Fatalf("arac satiri yanlis: %q", errc)
	}
	s := c.sonuc(time.Second)
	if s.Oturum != "00000000-0000-4000-8000-0000000000a2" || s.Tur != 2 || s.SureMs != 6984 || s.Sonuc != "tamam" {
		t.Fatalf("sonuc yanlis: %#v", s)
	}
	ham, _ := json.Marshal(s)
	for _, alan := range []string{`"oturum":`, `"sure_ms":6984`, `"tur":2`, `"maliyet_usd":`, `"sonuc":"tamam"`} {
		if !strings.Contains(string(ham), alan) {
			t.Errorf("sonuc JSON'unda %s yok: %s", alan, ham)
		}
	}
}

func TestClaudeCeviriciBozukGirdi(t *testing.T) {
	girdi := strings.Join([]string{
		`bu satır JSON değil`,
		`{"type":"assistant","message":{"id":"m1","content":[{"type":"text","text":"birinci"}]}`, // kapanmamis
		`{"type":"gelecekten_bir_olay","x":1}`,
		`{"type":"assistant","message":{"id":"m2","content":"duz metin icerik"}}`,
		`{"type":"assistant","message":{"id":"m3","content":[{"type":"text","text":"merhaba"},{"type":"tool_use","id":"t1","name":"Bash","input":{"command":"git   status\n--short"}}]}}`,
		`{"type":"assistant","message":{"id":"m3","content":[{"type":"text","text":"merhaba"},{"type":"tool_use","id":"t1","name":"Bash","input":{"command":"git status"}}]}}`, // ayni ileti yeniden
		`{"type":"assistant","parent_tool_use_id":"t9","message":{"id":"m4","content":[{"type":"text","text":"alt ajan metni"}]}}`,
		`{"type":"system","subtype":"init","session_id":"oturum-x"}`,
		`[1,2,3]`,
		"\r",
		`{"type":"result","subtype":"error_during_execution","is_error":true,"num_turns":3,"result":"yarim kaldi"}`,
	}, "\n") + "\nson satir yeni satir olmadan"
	out, errc, c := cevir([]byte(girdi), 5)
	beklenenOut := "bu satır JSON değil\n" +
		`{"type":"assistant","message":{"id":"m1","content":[{"type":"text","text":"birinci"}]}` + "\n" +
		"merhaba\n[1,2,3]\nson satir yeni satir olmadan\n"
	if out != beklenenOut {
		t.Fatalf("out farkli:\n%q\n--- beklenen ---\n%q", out, beklenenOut)
	}
	if errc != "[arac] Bash: git status --short\n" {
		t.Fatalf("arac satiri bir kez ve tek satir olmali: %q", errc)
	}
	s := c.sonuc(1500 * time.Millisecond)
	if s.Oturum != "oturum-x" || !s.Hatali || s.Tur != 3 || s.SureMs != 1500 || s.Sonuc != "yarim kaldi" || s.MaliyetUSD != nil {
		t.Fatalf("sonuc yanlis: %#v", s)
	}
}

func TestClaudeCeviriciSonucYalnizResulttaysa(t *testing.T) {
	out, _, c := cevir([]byte(`{"type":"result","result":"yalniz sonuc","session_id":"s1"}`+"\n"), 64)
	if out != "yalniz sonuc\n" || c.sonuc(0).Oturum != "s1" {
		t.Fatalf("assistant olayi yoksa sonuc metni yazilmali: %q", out)
	}
}

func TestClaudeCeviriciCokUzunSatir(t *testing.T) {
	var b bytes.Buffer
	b.WriteString(`{"type":"user","message":{"content":"`)
	b.Write(bytes.Repeat([]byte("x"), claudeSatirSiniri+10))
	b.WriteString("\"}}\n")
	b.WriteString(`{"type":"assistant","message":{"id":"m","content":[{"type":"text","text":"sonra"}]}}` + "\n")
	out, errc, _ := cevir(b.Bytes(), 1<<20)
	if out != "sonra\n" || errc != "" {
		t.Fatalf("cok uzun satir atlanip sonraki islenmeli: out=%q err=%q", out[:min(len(out), 80)], errc)
	}
}

func TestClaudeSonucKisaltma(t *testing.T) {
	uzun := strings.Repeat("ğ", protokol.ClaudeSonucSiniri) // 2 bayt/harf
	satir, _ := json.Marshal(map[string]any{"type": "result", "result": uzun, "session_id": "s"})
	_, _, c := cevir(append(satir, '\n'), 1<<16)
	s := c.sonuc(0)
	if len(s.Sonuc) > protokol.ClaudeSonucSiniri || !utf8.ValidString(s.Sonuc) || len(s.Sonuc) < protokol.ClaudeSonucSiniri-1 {
		t.Fatalf("sonuc 64 KiB'a harf bolmeden kisaltilmali: %d bayt", len(s.Sonuc))
	}
}

func TestAracOzeti(t *testing.T) {
	denemeler := []struct {
		ad, girdi, beklenen string
	}{
		{"Bash", `{"command":"ls -la","description":"listele"}`, "Bash: ls -la"},
		{"Read", `{"file_path":"C:\\a\\b.go"}`, `Read: C:\a\b.go`},
		{"Grep", `{"pattern":"TODO","path":"/src"}`, "Grep: TODO · /src"},
		{"Glob", `{"pattern":"**/*.go"}`, "Glob: **/*.go"},
		{"WebFetch", `{"url":"https://ornek.com","prompt":"oku"}`, "WebFetch: https://ornek.com"},
		{"TodoWrite", `{"todos":[{},{},{}]}`, "TodoWrite: 3 madde"},
		{"mcp__x__y", `{"zeta":"son","alfa":"ilk"}`, "mcp__x__y: ilk"},
		{"Bilinmeyen", `{"sayi":3}`, "Bilinmeyen"},
		{"", `bozuk`, "araç"},
	}
	for _, d := range denemeler {
		if got := aracOzeti(d.ad, json.RawMessage(d.girdi)); got != d.beklenen {
			t.Errorf("aracOzeti(%q, %s) = %q, beklenen %q", d.ad, d.girdi, got, d.beklenen)
		}
	}
	uzun := aracOzeti("Bash", json.RawMessage(`{"command":"`+strings.Repeat("ş", 500)+`"}`))
	if n := utf8.RuneCountInString(aracOneki + uzun); n != aracSatirSiniri || !strings.HasSuffix(uzun, "…") {
		t.Fatalf("arac satiri onekle %d harf olmali: %d", aracSatirSiniri, n)
	}
}

func TestClaudeOrtami(t *testing.T) {
	girdi := []string{
		"PATH=/usr/bin", "CLAUDECODE=1", "claude_code_entrypoint=cli", "CLAUDE_CODE_SESSION_ID=x",
		"CLAUDE_CODE_MESSAGING_TOKEN=gizli", "CLAUDE_CONFIG_DIR=/c", "CLAUDE_CODE_GIT_BASH_PATH=C:\\git\\bash.exe",
		"ANTHROPIC_API_KEY=k", "HOME=/home/x", "AI_AGENT=claude-code", "BOS",
	}
	got := strings.Join(claudeOrtami(girdi), ";")
	beklenen := "PATH=/usr/bin;CLAUDE_CONFIG_DIR=/c;CLAUDE_CODE_GIT_BASH_PATH=C:\\git\\bash.exe;ANTHROPIC_API_KEY=k;HOME=/home/x;BOS"
	if got != beklenen {
		t.Fatalf("ortam:\n%s\n--- beklenen ---\n%s", got, beklenen)
	}
}

func TestShimHedefi(t *testing.T) {
	var mevcut map[string]bool
	varMi := func(y string) bool { return mevcut[y] }
	// Bu makinedeki npm kisayolunun icerigi (claude-code 2.1.332).
	yeni := "@ECHO off\r\nGOTO start\r\n:find_dp0\r\nSET dp0=%~dp0\r\nEXIT /b\r\n:start\r\nSETLOCAL\r\nCALL :find_dp0\r\n\"%dp0%\\node_modules\\@anthropic-ai\\claude-code\\bin\\claude.exe\"   %*\r\n"
	exe := `C:\npm\node_modules\@anthropic-ai\claude-code\bin\claude.exe`
	mevcut = map[string]bool{exe: true}
	if e, j := shimHedefi(yeni, `C:\npm`, varMi); e != exe || j != "" {
		t.Fatalf("yeni kisayol: %q %q", e, j)
	}
	// Eski (node + cli.js) kisayol; node.exe yaninda olsa da secilmemeli.
	eski := "@IF EXIST \"%~dp0\\node.exe\" (\r\n  \"%~dp0\\node.exe\"  \"%~dp0\\node_modules\\@anthropic-ai\\claude-code\\cli.js\" %*\r\n) ELSE (\r\n  SET \"_prog=%dp0%\\node.exe\"\r\n  node  \"%~dp0\\node_modules\\@anthropic-ai\\claude-code\\cli.js\" %*\r\n)\r\n"
	js := `C:\npm\node_modules\@anthropic-ai\claude-code\cli.js`
	mevcut = map[string]bool{js: true, `C:\npm\node.exe`: true}
	if e, j := shimHedefi(eski, `C:\npm\`, varMi); e != "" || j != js {
		t.Fatalf("eski kisayol: %q %q", e, j)
	}
	// Hedef diskte yoksa bos doner (cmd.exe yedegine dusulur).
	mevcut = map[string]bool{}
	if e, j := shimHedefi(yeni, `C:\npm`, varMi); e != "" || j != "" {
		t.Fatalf("hedef yokken bos donmeli: %q %q", e, j)
	}
}

func TestClaudeAdaylari(t *testing.T) {
	ortam := func(ad string) string {
		if ad == "APPDATA" {
			return `C:\Users\u\AppData\Roaming`
		}
		return ""
	}
	w := claudeAdaylari("windows", ortam, `C:\Users\u`)
	if len(w) < 2 || w[0] != filepath.Join(`C:\Users\u`, ".local", "bin", "claude.exe") || w[1] != filepath.Join(`C:\Users\u\AppData\Roaming`, "npm", "claude.cmd") {
		t.Fatalf("windows adaylari: %v", w)
	}
	l := claudeAdaylari("linux", ortam, "/home/u")
	if l[0] != filepath.Join("/home/u", ".local", "bin", "claude") || l[len(l)-3] != "/usr/local/bin/claude" {
		t.Fatalf("linux adaylari: %v", l)
	}
}

func TestClaudeArgumanHatalari(t *testing.T) {
	var top toplayici
	i := &Istemci{ayar: Ayar{Claude: filepath.Join(t.TempDir(), "yok", "claude")}}
	if kod, hata, _ := i.claudeYurut(t.Context(), argYap(t, protokol.ClaudeArg{Istem: "  "}), top.yaz); kod != -1 || hata != protokol.HataGecersizArg {
		t.Fatalf("bos istem gecersiz_arg vermeli: %d %q", kod, hata)
	}
	if kod, hata, _ := i.claudeYurut(t.Context(), argYap(t, protokol.ClaudeArg{Istem: "selam"}), top.yaz); kod != -1 || hata != protokol.HataClaudeYok {
		t.Fatalf("ikili yoksa claude_yok vermeli: %d %q", kod, hata)
	}
	if b := i.bilgi(); strings.Contains(strings.Join(b.Yetenekler, ","), "claude") {
		t.Fatalf("ikili yoksa claude yetenegi bildirilmemeli: %v", b.Yetenekler)
	}
}
