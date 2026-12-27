package sinama

import (
	"embed"
	"encoding/json"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/ubden/maestro/ajan/istemci"
	"github.com/ubden/maestro/protokol"
)

// Sahte Claude Code: sinama ikilisi "claude" ya da "claude.exe" adiyla bir
// gecici klasore kopyalanir; o adla calistirilinca TestMain sahteClaude'u
// yurutur. Istemin ilk sozcugu senaryoyu secer; kayitli satirlar bu
// makinede gercek claude'dan alinmis kayitlardir (testdata/claude, bkz.
// ajan/istemci/claude_test.go).

//go:embed testdata/claude/*.jsonl
var claudeKayitlari embed.FS

// sahteClaudeKayitDegiskeni, sahte claude'un aldigi argumanlari, istemi ve
// ortami yazacagi dosyadir.
const sahteClaudeKayitDegiskeni = "MAESTRO_SAHTE_CLAUDE_KAYIT"

type sahteClaudeKaydi struct {
	Arg        []string `json:"arg"`
	Istem      string   `json:"istem"`
	Dizin      string   `json:"dizin"`
	UstOturum  string   `json:"ust_oturum"` // CLAUDECODE|CLAUDE_CODE_SESSION_ID (bos olmali)
	KullaniciA string   `json:"kullanici_ayari"`
	Pid        int      `json:"pid"`
}

func sahteClaudeMi() bool {
	return strings.HasPrefix(strings.ToLower(filepath.Base(os.Args[0])), "claude")
}

func sahteClaude() int {
	istem, _ := io.ReadAll(os.Stdin)
	dizin, _ := os.Getwd()
	if yol := os.Getenv(sahteClaudeKayitDegiskeni); yol != "" {
		ham, _ := json.Marshal(sahteClaudeKaydi{
			Arg: os.Args[1:], Istem: string(istem), Dizin: dizin,
			UstOturum:  os.Getenv("CLAUDECODE") + "|" + os.Getenv("CLAUDE_CODE_SESSION_ID"),
			KullaniciA: os.Getenv("CLAUDE_CONFIG_DIR"),
			Pid:        os.Getpid(),
		})
		_ = os.WriteFile(yol, ham, 0o600)
	}
	yaz := func(ad string) {
		ham, _ := claudeKayitlari.ReadFile("testdata/claude/" + ad)
		os.Stdout.Write(ham)
	}
	senaryo, _, _ := strings.Cut(strings.TrimSpace(string(istem)), " ")
	switch senaryo {
	case "senaryo:arac":
		yaz("arac-kismi.jsonl")
	case "senaryo:bozuk":
		fmt.Println("bu satır JSON değil")
		fmt.Println(`{"type":"assistant","message":{"id":"m1"`)
		fmt.Fprintln(os.Stderr, "uyarı: sahte stderr satırı")
		yaz("metin.jsonl")
	case "senaryo:cikis3":
		fmt.Println(`{"type":"system","subtype":"init","session_id":"hatali-oturum"}`)
		fmt.Println(`{"type":"result","subtype":"error_during_execution","is_error":true,"num_turns":1,"duration_ms":12,"result":"","session_id":"hatali-oturum"}`)
		return 3
	case "senaryo:uyu":
		fmt.Println(`{"type":"system","subtype":"init","session_id":"uyuyan-oturum"}`)
		time.Sleep(3 * time.Minute)
	default:
		yaz("metin.jsonl")
	}
	return 0
}

var (
	sahteClaudeBir    sync.Once
	sahteClaudeDizini string
	sahteClaudeHata   error
)

// sahteClaudeKopyala, sinama ikilisini verilen yola kopyalar.
func sahteClaudeKopyala(hedef string) error {
	kaynak, err := os.Executable()
	if err != nil {
		return err
	}
	g, err := os.Open(kaynak)
	if err != nil {
		return err
	}
	defer g.Close()
	if err := os.MkdirAll(filepath.Dir(hedef), 0o700); err != nil {
		return err
	}
	c, err := os.OpenFile(hedef, os.O_CREATE|os.O_WRONLY|os.O_TRUNC, 0o700)
	if err != nil {
		return err
	}
	if _, err := io.Copy(c, g); err != nil {
		c.Close()
		return err
	}
	return c.Close()
}

func claudeAdi() string {
	if runtime.GOOS == "windows" {
		return "claude.exe"
	}
	return "claude"
}

// sahteClaudeYolu, sahte claude ikilisinin yoludur (surec basina bir kez kopyalanir).
func sahteClaudeYolu(t *testing.T) string {
	t.Helper()
	sahteClaudeBir.Do(func() {
		sahteClaudeDizini, sahteClaudeHata = os.MkdirTemp("", "maestro-sahte-claude-")
		if sahteClaudeHata == nil {
			sahteClaudeHata = sahteClaudeKopyala(filepath.Join(sahteClaudeDizini, claudeAdi()))
		}
	})
	if sahteClaudeHata != nil {
		t.Fatalf("sahte claude hazırlanamadı: %v", sahteClaudeHata)
	}
	return filepath.Join(sahteClaudeDizini, claudeAdi())
}

func sahteClaudeTemizle() {
	if sahteClaudeDizini != "" {
		_ = os.RemoveAll(sahteClaudeDizini)
	}
}

func claudeKaydiOku(t *testing.T, yol string) sahteClaudeKaydi {
	t.Helper()
	ham, err := os.ReadFile(yol)
	if err != nil {
		t.Fatalf("sahte claude kayıt yazmadı: %v", err)
	}
	var k sahteClaudeKaydi
	if err := json.Unmarshal(ham, &k); err != nil {
		t.Fatal(err)
	}
	return k
}

func TestClaudeGorevi(t *testing.T) {
	kayit := filepath.Join(t.TempDir(), "kayit.json")
	t.Setenv(sahteClaudeKayitDegiskeni, kayit)
	// Ust Claude Code oturumunun degiskenleri cocuga gecmemeli; kullanici ayarlari gecmeli.
	t.Setenv("CLAUDECODE", "1")
	t.Setenv("CLAUDE_CODE_SESSION_ID", "ust-oturum")
	t.Setenv("CLAUDE_CONFIG_DIR", "kullanici-ayari")
	o := yeniOrtam(t)
	a := o.ajanBaslat("", "Claude Ajanı")
	calisma := t.TempDir()

	t.Run("komut satiri: arac satiri, metin, oturum ve argumanlar", func(t *testing.T) {
		kod, out, errc := o.komut("claude", "--dizin", calisma, "--model", "sahte-model", "--devam", "onceki-oturum",
			"--izin-modu", "plan", "--ek-arg", "--max-turns", "--ek-arg", "3", "--", "senaryo:arac", "Glob ile bul")
		if kod != 0 || out != "tamam\n" {
			t.Fatalf("kod=%d out=%q err=%q", kod, out, errc)
		}
		if !strings.Contains(errc, `[arac] Glob: *.err · C:\Users\kullanici\calisma`+"\n") || !strings.Contains(errc, "oturum: 00000000-0000-4000-8000-000000000001 (2 tur, 7.0 sn, 0.0549 USD)") {
			t.Fatalf("stderr: %q", errc)
		}
		k := claudeKaydiOku(t, kayit)
		beklenen := "-p --output-format stream-json --verbose --model sahte-model --resume onceki-oturum --permission-mode plan --max-turns 3"
		if strings.Join(k.Arg, " ") != beklenen {
			t.Fatalf("argumanlar:\n%s\n--- beklenen ---\n%s", strings.Join(k.Arg, " "), beklenen)
		}
		if k.Istem != "senaryo:arac Glob ile bul" {
			t.Fatalf("istem standart girdiden gelmeli: %q", k.Istem)
		}
		gercek, _ := filepath.EvalSymlinks(calisma)
		if d, _ := filepath.EvalSymlinks(k.Dizin); !strings.EqualFold(d, gercek) {
			t.Fatalf("calisma klasoru: %q", k.Dizin)
		}
		if k.UstOturum != "|" || k.KullaniciA != "kullanici-ayari" {
			t.Fatalf("ortam suzulmedi: ust=%q kullanici=%q", k.UstOturum, k.KullaniciA)
		}
	})

	t.Run("gorev sonucu ve varsayilan klasor", func(t *testing.T) {
		arg, _ := json.Marshal(protokol.ClaudeArg{Istem: "Yalnızca 'tamam' yaz."})
		s := o.gorevAkit(protokol.GorevIstegi{Ajan: a.kimlik.AjanID, Tur: protokol.TurClaude, Arg: arg})
		var cs protokol.ClaudeSonuc
		if err := json.Unmarshal(s.bitti.Sonuc, &cs); err != nil || s.bitti.Kod != 0 || s.out != "tamam\n" {
			t.Fatalf("bitti=%#v out=%q", s.bitti, s.out)
		}
		if cs.Oturum != "00000000-0000-4000-8000-000000000039" || cs.Tur != 1 || cs.SureMs != 5025 || cs.Sonuc != "tamam" || cs.MaliyetUSD == nil {
			t.Fatalf("sonuc: %#v", cs)
		}
		ev, _ := os.UserHomeDir()
		if k := claudeKaydiOku(t, kayit); !strings.EqualFold(filepath.Clean(k.Dizin), filepath.Clean(ev)) || strings.Join(k.Arg, " ") != "-p --output-format stream-json --verbose" {
			t.Fatalf("varsayilan: dizin=%q arg=%v", k.Dizin, k.Arg)
		}
		// Merkez varsayilan zaman asimini 1800 sn koyar.
		if d := o.gorevDurumu(s.gorev); d.ZamanAsimiSn != protokol.VarsayilanClaudeZamanAsimiSn {
			t.Fatalf("varsayilan zaman asimi %d olmali: %d", protokol.VarsayilanClaudeZamanAsimiSn, d.ZamanAsimiSn)
		}
	})

	t.Run("bozuk satirlar ve stderr", func(t *testing.T) {
		kod, out, errc := o.komut("claude", "--", "senaryo:bozuk")
		if kod != 0 || out != "bu satır JSON değil\n"+`{"type":"assistant","message":{"id":"m1"`+"\ntamam\n" {
			t.Fatalf("kod=%d out=%q", kod, out)
		}
		if !strings.Contains(errc, "uyarı: sahte stderr satırı") {
			t.Fatalf("claude'un stderr'i aktarilmali: %q", errc)
		}
	})

	t.Run("cikis kodu gorevin kodudur", func(t *testing.T) {
		kod, _, errc := o.komut("claude", "--", "senaryo:cikis3")
		if kod != 3 || !strings.Contains(errc, "oturum: hatali-oturum") {
			t.Fatalf("kod=%d err=%q", kod, errc)
		}
	})

	t.Run("zaman asimi sureci oldurur, oturum kimligi doner", func(t *testing.T) {
		arg, _ := json.Marshal(protokol.ClaudeArg{Istem: "senaryo:uyu"})
		basla := time.Now()
		s := o.gorevAkit(protokol.GorevIstegi{Tur: protokol.TurClaude, Arg: arg, ZamanAsimiSn: 2})
		if s.bitti.Hata != protokol.HataZamanAsimi || s.bitti.Kod != -1 || time.Since(basla) > 15*time.Second {
			t.Fatalf("zaman_asimi beklenirdi: %#v (%v)", s.bitti, time.Since(basla))
		}
		var cs protokol.ClaudeSonuc
		if err := json.Unmarshal(s.bitti.Sonuc, &cs); err != nil || cs.Oturum != "uyuyan-oturum" {
			t.Fatalf("kesilen gorev oturum kimligini dondurmeli: %s", s.bitti.Sonuc)
		}
		k := claudeKaydiOku(t, kayit)
		bekle(t, 10*time.Second, "sahte claude olmedi", func() bool { return !surecYasiyor(k.Pid) })
	})

	t.Run("bos istem ve claude yok", func(t *testing.T) {
		if kod, _, errc := o.komut("claude", "--", "  "); kod != 64 || !strings.Contains(errc, "istem verilmedi") {
			t.Fatalf("bos istem: %d %q", kod, errc)
		}
		b := o.ajanBaslat("", "Claudesuz", func(ay *istemci.Ayar) { ay.Claude = filepath.Join(t.TempDir(), "yok") })
		if y := strings.Join(o.ajanBul(b.kimlik.AjanID).Bilgi.Yetenekler, ","); y != "kabuk,kabuk_gizli,dosya,wol,yokla,tv,tv_parcali,izin" { // tv, tv_parcali: Asama 10; izin: 2026-12-01
			t.Fatalf("claude yoksa yetenek bildirilmemeli: %s", y)
		}
		kod, _, errc := o.komut("claude", "--ajan", "claudesuz", "--", "selam")
		if kod != 78 || !strings.Contains(errc, "claude bu ajanda bulunamadı") {
			t.Fatalf("claude yok: %d %q", kod, errc)
		}
	})
}

func TestClaudeWindowsKisayolu(t *testing.T) {
	if runtime.GOOS != "windows" {
		t.Skip("yalnız Windows (.cmd kısayolu)")
	}
	kayit := filepath.Join(t.TempDir(), "kayit.json")
	t.Setenv(sahteClaudeKayitDegiskeni, kayit)
	npm := t.TempDir()
	// npm'in urettigi kisayol (bu makinedeki claude.cmd ile ayni bicim).
	exe := filepath.Join(npm, "node_modules", "@anthropic-ai", "claude-code", "bin", "claude.exe")
	if err := sahteClaudeKopyala(exe); err != nil {
		t.Fatal(err)
	}
	icerik := "@ECHO off\r\nGOTO start\r\n:find_dp0\r\nSET dp0=%~dp0\r\nEXIT /b\r\n:start\r\nSETLOCAL\r\nCALL :find_dp0\r\n\"%dp0%\\node_modules\\@anthropic-ai\\claude-code\\bin\\claude.exe\"   %*\r\n"
	os.WriteFile(filepath.Join(npm, "claude.cmd"), []byte(icerik), 0o600)
	// Kalip disi kisayol: cmd.exe yedegiyle calisir.
	diger := filepath.Join(t.TempDir(), "claude.cmd")
	os.WriteFile(diger, []byte("@echo off\r\n\""+exe+"\" %*\r\n"), 0o600)

	o := yeniOrtam(t)
	o.ajanBaslat("", "Npm", func(a *istemci.Ayar) { a.Claude = filepath.Join(npm, "claude.cmd") })
	o.ajanBaslat("", "Yedek", func(a *istemci.Ayar) { a.Claude = diger })
	for _, ajan := range []string{"npm", "yedek"} {
		kod, out, errc := o.komut("claude", "--ajan", ajan, "--model", "sonnet", "--", "selam dünya")
		if kod != 0 || out != "tamam\n" {
			t.Fatalf("%s: kod=%d out=%q err=%q", ajan, kod, out, errc)
		}
		k := claudeKaydiOku(t, kayit)
		if strings.Join(k.Arg, " ") != "-p --output-format stream-json --verbose --model sonnet" || k.Istem != "selam dünya" {
			t.Fatalf("%s: arg=%v istem=%q", ajan, k.Arg, k.Istem)
		}
	}
	// cmd.exe yedeginde ozel karakterli arguman guvenle aktarilamaz; reddedilir.
	kod, _, errc := o.komut("claude", "--ajan", "yedek", "--ek-arg", "a&b", "--", "selam")
	if kod != 80 || !strings.Contains(errc, "güvenle aktarılamıyor") {
		t.Fatalf("ozel karakter: %d %q", kod, errc)
	}
}
