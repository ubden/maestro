package sinama

// Asama 7.4 masa baglantisi, ucuca GERCEK panelle: gercek merkez + gercek
// ajan istemcisi (bilet kaynagi) + tepsi vekili (ajan/masavekil) + GERCEK
// panel (sunucu/pi/panel/panel.py, testdata/masa_panel.py ile; yalniz Claude
// sureci, seslendirme, bildirim ve merkez olay akisi taklit). Python ya da
// aiohttp yoksa atlanir. Sinanan: masa sinifi, karsilama, kartin sesle
// okunmasi, sesle ve elle onay, posta gonderiminin (izin karti ve maestro-mail
// taslagi) onlemlerle masadan sesle ve elle onaylanmasi (sahibin 2026-11-30
// karari: alici/kutu/konu iceren sesli ozet, daha uzun bekleme, Slack
// duyurusu, ayni tamamlama islevi, tek kez), "her zaman sor" kartlarinin
// masadan onaylanamamasi, panelin ve merkezin izin listeleri, gunluk.

import (
	"bufio"
	"bytes"
	"context"
	"encoding/json"
	"io"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"strconv"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/coder/websocket"

	"github.com/ubden/maestro/ajan/masavekil"
	"github.com/ubden/maestro/protokol"
	"github.com/ubden/maestro/sunucu/merkez"
)

// gercekPanel, testdata/masa_panel.py surecidir.
type gercekPanel struct {
	cmd     *exec.Cmd
	stdin   io.WriteCloser
	satir   *bufio.Scanner
	mu      sync.Mutex
	stderr  *guvenliTampon
	port    int
	anahtar string // dosya yolu
}

// sinamaPythonu, aiohttp'si kurulu bir Python bulur (MAESTRO_SINAMA_PYTHON,
// python3, python); yoksa bos.
func sinamaPythonu() string {
	adaylar := []string{os.Getenv("MAESTRO_SINAMA_PYTHON"), "python3", "python"}
	for _, a := range adaylar {
		if a == "" {
			continue
		}
		yol, err := exec.LookPath(a)
		if err != nil {
			continue
		}
		ctx, iptal := context.WithTimeout(context.Background(), 20*time.Second)
		out, err := exec.CommandContext(ctx, yol, "-c", "import sys, aiohttp; print(sys.version_info >= (3, 10))").Output()
		iptal()
		if err == nil && strings.TrimSpace(string(out)) == "True" {
			return yol
		}
	}
	return ""
}

func gercekPanelBaslat(t *testing.T) *gercekPanel {
	t.Helper()
	py := sinamaPythonu()
	if py == "" {
		t.Skip("aiohttp'li Python bulunamadı (MAESTRO_SINAMA_PYTHON ile verilebilir); gerçek panelle masa sınaması atlandı")
	}
	panelDizini, err := filepath.Abs(filepath.Join("..", "sunucu", "pi", "panel"))
	if err != nil {
		t.Fatal(err)
	}
	p := &gercekPanel{stderr: &guvenliTampon{}}
	p.cmd = exec.Command(py, "-u", "-B", filepath.Join("testdata", "masa_panel.py"), "--panel", panelDizini, "--dizin", t.TempDir())
	p.cmd.Env = append(os.Environ(), "PYTHONIOENCODING=utf-8", "PYTHONDONTWRITEBYTECODE=1")
	p.cmd.Stderr = p.stderr
	if p.stdin, err = p.cmd.StdinPipe(); err != nil {
		t.Fatal(err)
	}
	out, err := p.cmd.StdoutPipe()
	if err != nil {
		t.Fatal(err)
	}
	if err := p.cmd.Start(); err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() {
		_, _ = io.WriteString(p.stdin, "{\"islem\":\"son\"}\n")
		_ = p.stdin.Close()
		bitti := make(chan struct{})
		go func() { _ = p.cmd.Wait(); close(bitti) }()
		select {
		case <-bitti:
		case <-time.After(10 * time.Second):
			_ = p.cmd.Process.Kill()
			<-bitti
		}
		if t.Failed() {
			t.Logf("panel stderr:\n%s", p.stderr.String())
		}
	})
	p.satir = bufio.NewScanner(out)
	p.satir.Buffer(make([]byte, 1<<20), 1<<24)
	hazir := make(chan map[string]any, 1)
	go func() {
		var h map[string]any
		if p.satir.Scan() {
			_ = json.Unmarshal(p.satir.Bytes(), &h)
		}
		hazir <- h
	}()
	select {
	case h := <-hazir:
		if h == nil || h["hazir"] != true {
			t.Fatalf("panel başlamadı: %v\n%s", h, p.stderr.String())
		}
		p.port = int(h["port"].(float64))
		p.anahtar = h["anahtar_dosyasi"].(string)
	case <-time.After(60 * time.Second):
		t.Fatalf("panel 60 sn'de hazır olmadı:\n%s", p.stderr.String())
	}
	return p
}

func (p *gercekPanel) adres() string { return "http://127.0.0.1:" + strconv.Itoa(p.port) }

// komut, koşturucuya tek komut yollar ve tek satır yanıtı okur.
func (p *gercekPanel) komut(t *testing.T, k map[string]any) map[string]any {
	t.Helper()
	p.mu.Lock()
	defer p.mu.Unlock()
	ham, _ := json.Marshal(k)
	if _, err := p.stdin.Write(append(ham, '\n')); err != nil {
		t.Fatalf("panel komutu yazılamadı: %v", err)
	}
	if !p.satir.Scan() {
		t.Fatalf("panel yanıt vermedi (%v):\n%s", k, p.stderr.String())
	}
	var y map[string]any
	if err := json.Unmarshal(p.satir.Bytes(), &y); err != nil {
		t.Fatalf("panel yanıtı çözülemedi: %q", p.satir.Text())
	}
	return y
}

func (p *gercekPanel) gunlukVar(t *testing.T, parcalar ...string) bool {
	t.Helper()
	satirlar, _ := p.komut(t, map[string]any{"islem": "gunluk"})["satirlar"].([]any)
	for _, s := range satirlar {
		metin, _ := s.(string)
		tamam := true
		for _, parca := range parcalar {
			if !strings.Contains(metin, parca) {
				tamam = false
				break
			}
		}
		if tamam {
			return true
		}
	}
	return false
}

// masaWS, sayfanin masa WebSocket'idir: metin iletilerini sirayla okur.
type masaWS struct {
	t *testing.T
	c *websocket.Conn
}

func (w *masaWS) yolla(ileti map[string]any) {
	w.t.Helper()
	ham, _ := json.Marshal(ileti)
	ctx, iptal := context.WithTimeout(context.Background(), 5*time.Second)
	defer iptal()
	if err := w.c.Write(ctx, websocket.MessageText, ham); err != nil {
		w.t.Fatalf("masa iletisi yazılamadı: %v", err)
	}
}

// bekle, `tur` olayini (alanlari esit olan) bekler; aradaki ikili iletileri
// sonIkili'ye yazar.
func (w *masaWS) bekle(tur string, esit map[string]any, sonIkili *[]byte) map[string]any {
	w.t.Helper()
	ctx, iptal := context.WithTimeout(context.Background(), 10*time.Second)
	defer iptal()
	for {
		mt, veri, err := w.c.Read(ctx)
		if err != nil {
			w.t.Fatalf("%s beklenirken: %v", tur, err)
		}
		if mt == websocket.MessageBinary {
			if sonIkili != nil {
				*sonIkili = veri
			}
			continue
		}
		var o map[string]any
		if json.Unmarshal(veri, &o) != nil || o["t"] != tur {
			continue
		}
		uydu := true
		for k, v := range esit {
			if o[k] != v {
				uydu = false
			}
		}
		if uydu {
			return o
		}
	}
}

func masaPost(t *testing.T, adres string) int {
	t.Helper()
	y, err := http.Post(adres, "application/json", strings.NewReader("{}"))
	if err != nil {
		t.Fatalf("POST %s: %v", adres, err)
	}
	y.Body.Close()
	return y.StatusCode
}

func TestMasaGercekPanel(t *testing.T) {
	p := gercekPanelBaslat(t)
	o := yeniOrtam(t, func(a *merkez.Ayar) {
		a.MasaPanel = p.adres()
		a.MasaPanelAnahtarDosyasi = p.anahtar
		a.MasaDenetimAraligi = 50 * time.Millisecond
	})
	a := o.ajanBaslat("Masa PC", "")
	k := &biletKaynagi{ist: a.ist, oturum: 1, merkez: a.kimlik.Merkez}
	v, err := masavekil.Baslat(masavekil.Ayar{Bilet: k.al})
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { v.Kapat() })
	ajan := a.kimlik.AjanID

	t.Run("a: masa sayfasi, betik ve ayar zincirden gelir", func(t *testing.T) {
		d, govde, _ := masaGet(t, v.Adres()+"?masa=1", nil)
		if d != 200 || !strings.Contains(govde, `dataset.masa = '1'`) || !strings.Contains(govde, `id="masaKart"`) {
			t.Fatalf("masa sayfası: %d", d)
		}
		d, govde, _ = masaGet(t, v.Adres()+"konsol.js", nil)
		if d != 200 || !strings.Contains(govde, "MASA-SAF-BAS") {
			t.Fatalf("konsol.js: %d", d)
		}
		d, govde, _ = masaGet(t, v.Adres()+"masa/ayar", nil)
		if d != 200 || strings.TrimSpace(govde) != `{"dinleme": true, "hassasiyet": 5, "izinler": {"masa": true, "dinleme": true, "el": true, "ogretme": false}}` {
			t.Fatalf("masa/ayar: %d %s", d, govde)
		}
	})

	t.Run("b: masa kipinde istenmeyen uclar tunelde 404", func(t *testing.T) {
		for _, yol := range []string{"sw.js", "api/ayar", "api/push-anahtar", "api/ag/ajanlar", "gelen/x.png", "api/onay-slack/akis", "terminal/"} {
			if d, _, _ := masaGet(t, v.Adres()+yol, nil); d != 404 {
				t.Errorf("GET %s: 404 beklenirdi: %d", yol, d)
			}
		}
		for _, yol := range []string{"api/pencere-kapat", "api/posta/onay", "api/posta/kapat", "api/posta/yayinla", "api/posta/yenile", "api/masa/ayar", "api/mcp", "api/onay", "api/bildir", "api/yukle"} {
			if d := masaPost(t, v.Adres()+yol); d != 404 {
				t.Errorf("POST %s: 404 beklenirdi: %d", yol, d)
			}
		}
	})

	t.Run("c: panel sahte masa basligini reddeder, kendi izin listesini uygular", func(t *testing.T) {
		ham, err := os.ReadFile(p.anahtar)
		if err != nil {
			t.Fatal(err)
		}
		panelAnahtari := strings.TrimSpace(string(ham))
		if d, _, _ := masaGet(t, p.adres()+"/masa/ayar", map[string]string{protokol.BaslikMasa: ajan}); d != 403 {
			t.Fatalf("anahtarsız masa başlığı 403 almalı: %d", d)
		}
		if !p.gunlukVar(t, "masa başlığı reddedildi", "anahtar olmadan", "ajan="+ajan) {
			t.Fatal("sahte masa başlığı günlüğe yazılmadı")
		}
		masaB := map[string]string{protokol.BaslikMasa: ajan, protokol.BaslikYerel: panelAnahtari}
		if d, _, _ := masaGet(t, p.adres()+"/api/onay-slack/akis", masaB); d != 404 {
			t.Fatalf("anahtarlı masa isteği iç uca 404 almalı: %d", d)
		}
		if d, govde, _ := masaGet(t, p.adres()+"/masa/ayar", masaB); d != 200 || !strings.Contains(govde, "dinleme") {
			t.Fatalf("masa/ayar: %d %s", d, govde)
		}
	})

	w := &masaWS{t: t, c: sayfaWS(t, v, girisCerezi(t, v))}

	// Kartların seslendirilmesi için sayfa önce masa_merhaba göndermeli.
	durum := w.bekle("masa_durum", nil, nil)
	w.yolla(map[string]any{"t": "masa_merhaba", "nonce": "e2e-0123456789"})
	karsilama := w.bekle("masa_karsilama", map[string]any{"nonce": "e2e-0123456789"}, nil)
	w.bekle("ses", map[string]any{"masa": "karsilama"}, nil)
	sesCtx, sesIptal := context.WithTimeout(context.Background(), 10*time.Second)
	mt, ses, err := w.c.Read(sesCtx)
	sesIptal()
	if err != nil || mt != websocket.MessageBinary {
		t.Fatalf("karşılama sesi gelmedi: %v %v", mt, err)
	}

	t.Run("d: masa sinifi taninir, karsilama metni ve sesi gelir", func(t *testing.T) {
		if durum["ajan"] != ajan || durum["oturum"] != float64(1) {
			t.Fatalf("masa_durum: %v", durum)
		}
		if karsilama["metin"] != "Merhaba efendim, bu bilgisayarın kullanımını devraldım." {
			t.Fatalf("karşılama: %v", karsilama)
		}
		if !bytes.HasPrefix(ses, []byte("SAHTE-MP3:Merhaba efendim")) {
			t.Fatalf("karşılama sesi: %q", ses)
		}
	})

	onay := func(id, ozet string, ek map[string]any) {
		m := map[string]any{"t": "onay_yanit", "id": id, "karar": "izin", "kaynak": "el", "ozet": ozet}
		for k, d := range ek {
			m[k] = d
		}
		w.yolla(m)
	}
	redKodu := func(id string) any { return w.bekle("masa_onay_red", map[string]any{"id": id}, nil)["kod"] }
	yanitlar := func() string {
		b, _ := json.Marshal(p.komut(t, map[string]any{"islem": "yanitlar"})["yanitlar"])
		return string(b)
	}

	t.Run("e0: onay hakki verilmemis cihazdan onay gecmez", func(t *testing.T) {
		ozet, _ := p.komut(t, map[string]any{"islem": "kart", "id": "r0", "komut": "mkdir masa-once"})["ozet"].(string)
		kart := w.bekle("onay", map[string]any{"id": "r0"}, nil)
		if alan, _ := kart["masa"].(map[string]any); alan["el"] == true || alan["ses"] == true {
			t.Fatalf("ayar boşken kart onaylanabilir görünüyor: %v", kart)
		}
		time.Sleep(1100 * time.Millisecond)
		onay("r0", ozet, map[string]any{})
		if kod := redKodu("r0"); kod != "cihaz" {
			t.Fatalf("ayar boşken onay: %v", kod)
		}
		if y := yanitlar(); y != "[]" {
			t.Fatalf("yanıt gitmemeliydi: %s", y)
		}
		w.yolla(map[string]any{"t": "onay_yanit", "id": "r0", "karar": "ret"})
		if s := w.bekle("onay_sonuc", map[string]any{"id": "r0"}, nil); s["karar"] != "ret" {
			t.Fatalf("reddetmek serbest olmalı: %v", s)
		}
	})
	// Sahibi bu cihaza onay ve posta hakkını açıkça verir (ikisi de açık gelmez).
	p.komut(t, map[string]any{"islem": "ayarla", "ayar": map[string]any{"MAESTRO_MASA_ONAY_AJAN": ajan, "MAESTRO_MASA_POSTA": "1"}})

	t.Run("e: siradan kart sesle yalniz okunduktan sonra, yankisiz ve tam sozle", func(t *testing.T) {
		p.komut(t, map[string]any{"islem": "tts_beklet"})
		r := p.komut(t, map[string]any{"islem": "kart", "id": "r1", "komut": "mkdir masa-deneme", "aciklama": "Deneme klasörü oluşturur"})
		ozet, _ := r["ozet"].(string)
		if r["tamam"] != true || ozet == "" {
			t.Fatalf("r1 onay kartı açılamadı: %v", r)
		}
		kart := w.bekle("onay", map[string]any{"id": "r1"}, nil)
		if alan, _ := kart["masa"].(map[string]any); alan["tur"] != "siradan" || alan["el"] != true || alan["ses"] != true || kart["ozet"] != ozet {
			t.Fatalf("kart: %v", kart)
		}
		// okuma 19500'de bitecek: 800 ms kuyruktan (20300) sonraki söz geçerli
		ses := map[string]any{"kaynak": "ses", "soz": "Onaylıyorum.", "ses_bas": 21000, "ses_bit": 21600}
		onay("r1", ozet, map[string]any{})
		if kod := redKodu("r1"); kod != "cok_hizli" {
			t.Fatalf("hemen basılan Onayla: %v", kod)
		}
		onay("r1", ozet, ses)
		if kod := redKodu("r1"); kod != "seslendirilmedi" {
			t.Fatalf("okunmadan sesle onay: %v", kod)
		}
		p.komut(t, map[string]any{"islem": "tts_birak"})
		ok := w.bekle("masa_kart_okundu", map[string]any{"id": "r1"}, nil)
		if ok["metin"] != "Onayınızı bekleyen bir iş var. Bash: Deneme klasörü oluşturur." {
			t.Fatalf("okuma metni: %v", ok["metin"])
		}
		w.yolla(map[string]any{"t": "masa_tts", "olay": "basladi", "an": 15000})
		w.yolla(map[string]any{"t": "masa_tts", "olay": "bitti", "an": 19500})
		onay("r1", ozet, map[string]any{"kaynak": "ses", "soz": "onaylamıyorum", "ses_bas": 20000, "ses_bit": 20600})
		if kod := redKodu("r1"); kod != "soz" {
			t.Fatalf("onaylamıyorum: %v", kod)
		}
		onay("r1", ozet, map[string]any{"kaynak": "ses", "soz": "Onaylıyorum.", "ses_bas": 19900, "ses_bit": 20100})
		if kod := redKodu("r1"); kod != "yanki" {
			t.Fatalf("kendi sesiyle örtüşen söz: %v", kod)
		}
		if y := yanitlar(); y != `[["r0","deny"]]` {
			t.Fatalf("henüz yanıt olmamalı: %s", y)
		}
		onay("r1", ozet, ses)
		s := w.bekle("onay_sonuc", map[string]any{"id": "r1"}, nil)
		if s["karar"] != "izin" || s["kaynak"] != "masa-ses" {
			t.Fatalf("sesle onay: %v", s)
		}
		if y := yanitlar(); y != `[["r0","deny"],["r1","allow"]]` {
			t.Fatalf("claude'a giden: %s", y)
		}
		onay("r1", ozet, ses)
		if kod := redKodu("r1"); kod != "bekliyor_degil" {
			t.Fatalf("yeniden oynatma: %v", kod)
		}
	})

	t.Run("f: siradan kart elle", func(t *testing.T) {
		ozet, _ := p.komut(t, map[string]any{"islem": "kart", "id": "r2", "komut": "mkdir /tmp/masa-deneme"})["ozet"].(string)
		w.bekle("onay", map[string]any{"id": "r2"}, nil)
		time.Sleep(1100 * time.Millisecond)
		onay("r2", ozet, map[string]any{})
		if s := w.bekle("onay_sonuc", map[string]any{"id": "r2"}, nil); s["karar"] != "izin" || s["kaynak"] != "masa-el" {
			t.Fatalf("elle onay: %v", s)
		}
	})

	// Sahibin karari (2026-11-30): posta gonderimi masadan sesle ve elle
	// onaylanir; sesli ozet alici, gonderen kutu ve konuyu icerir (govde degil),
	// elle onay en az 2 sn gosterimden sonra, her onay Slack'e duyurulur ve
	// duyuru yolu yoksa onay reddedilir.
	sesUzak := map[string]any{"kaynak": "ses", "soz": "onaylıyorum", "ses_bas": 90000, "ses_bit": 90500}
	postaGirdisi := func(konu string) map[string]any {
		return map[string]any{"to": []any{"musteri@ornek.com"}, "from": "sahip@ornek.com", "subject": konu, "body": "GIZLI GOVDE"}
	}
	slackOlaylari := func() []any {
		o, _ := p.komut(t, map[string]any{"islem": "slack_olaylar"})["olaylar"].([]any)
		return o
	}

	t.Run("g: posta karti sesle ve elle onaylanir, duyurulur; her zaman sor masadan onaylanamaz", func(t *testing.T) {
		pOzet, _ := p.komut(t, map[string]any{"islem": "kart", "id": "r3", "arac": "MCP · Outlook__send_mail", "girdi": postaGirdisi("Teklif")})["ozet"].(string)
		kart := w.bekle("onay", map[string]any{"id": "r3"}, nil)
		if alan, _ := kart["masa"].(map[string]any); alan["tur"] != "posta" || alan["el"] != true || alan["ses"] != true || alan["bekle_ms"] != float64(2200) {
			t.Fatalf("posta kartı: %v", kart)
		}
		ok := w.bekle("masa_kart_okundu", map[string]any{"id": "r3"}, nil)
		if ok["metin"] != "Onayınızı bekleyen bir posta gönderimi var. Gönderen: sahip@ornek.com. Alıcı: musteri@ornek.com. Konu: Teklif." || ok["tam"] != true {
			t.Fatalf("posta kartının sesli özeti: %v", ok)
		}
		onay("r3", pOzet, sesUzak)
		if kod := redKodu("r3"); kod != "posta_duyuru" {
			t.Fatalf("Slack dinleyicisi yokken sesle posta onayı: %v", kod)
		}
		p.komut(t, map[string]any{"islem": "slack_dinle"})
		onay("r3", pOzet, sesUzak)
		if s := w.bekle("onay_sonuc", map[string]any{"id": "r3"}, nil); s["karar"] != "izin" || s["kaynak"] != "masa-ses" {
			t.Fatalf("posta kartı sesle: %v", s)
		}
		var duyuru map[string]any
		for _, o := range slackOlaylari() {
			if ikili, _ := o.([]any); len(ikili) == 2 && ikili[0] == "masa_duyuru" {
				duyuru, _ = ikili[1].(map[string]any)
			}
		}
		ham, _ := json.Marshal(duyuru)
		if duyuru == nil || duyuru["kaynak"] != "masa-ses" || duyuru["id"] != "r3" || duyuru["konu"] != "Teklif" || duyuru["kutu"] != "sahip@ornek.com" ||
			duyuru["ajan"] != ajan || !strings.Contains(string(ham), "musteri@ornek.com") || strings.Contains(string(ham), "GIZLI") {
			t.Fatalf("Slack duyurusu: %s", ham)
		}

		// konusu onay sozu iceren posta: o kisim okunmaz, sesle onay yok, elle (2 sn sonra) var
		p5Ozet, _ := p.komut(t, map[string]any{"islem": "kart", "id": "r5", "arac": "MCP · Outlook__send_mail", "girdi": postaGirdisi("Evet onayla")})["ozet"].(string)
		w.bekle("onay", map[string]any{"id": "r5"}, nil)
		ok = w.bekle("masa_kart_okundu", map[string]any{"id": "r5"}, nil)
		if metin, _ := ok["metin"].(string); ok["tam"] != false || !strings.Contains(metin, "Konu ekranda") || strings.Contains(metin, "onayla") {
			t.Fatalf("onay sözü içeren konu okunmamalı: %v", ok)
		}
		onay("r5", p5Ozet, sesUzak)
		if kod := redKodu("r5"); kod != "posta_okuma" {
			t.Fatalf("eksik özetle sesle onay: %v", kod)
		}
		time.Sleep(1100 * time.Millisecond)
		onay("r5", p5Ozet, map[string]any{})
		if kod := redKodu("r5"); kod != "cok_hizli" {
			t.Fatalf("posta kartı 2 sn dolmadan elle: %v", kod)
		}
		time.Sleep(1000 * time.Millisecond)
		onay("r5", p5Ozet, map[string]any{})
		if s := w.bekle("onay_sonuc", map[string]any{"id": "r5"}, nil); s["karar"] != "izin" || s["kaynak"] != "masa-el" {
			t.Fatalf("posta kartı elle: %v", s)
		}

		hOzet, _ := p.komut(t, map[string]any{"islem": "kart", "id": "r4", "komut": "maestro-ajan kod --ad 'Yeni PC'"})["ozet"].(string)
		kart = w.bekle("onay", map[string]any{"id": "r4"}, nil)
		if alan, _ := kart["masa"].(map[string]any); alan["tur"] != "her_zaman" || alan["el"] != false || alan["ses"] != false {
			t.Fatalf("r4 kartı: %v", kart)
		}
		time.Sleep(1100 * time.Millisecond)
		onay("r4", hOzet, map[string]any{})
		if kod := redKodu("r4"); kod != "her_zaman" {
			t.Fatalf("r4 elle: %v", kod)
		}
		onay("r4", hOzet, sesUzak)
		if kod := redKodu("r4"); kod != "her_zaman" {
			t.Fatalf("r4 sesle: %v", kod)
		}
		b, _ := json.Marshal(p.komut(t, map[string]any{"islem": "bekleyen"})["bekleyen"])
		if string(b) != `["r4"]` {
			t.Fatalf("yalnız her zaman sor kartı beklemeli: %s", b)
		}
		onay("r4", hOzet, map[string]any{"karar": "ret", "kaynak": "ses", "soz": "reddet"})
		if s := w.bekle("onay_sonuc", map[string]any{"id": "r4"}, nil); s["karar"] != "ret" || s["kaynak"] != "masa-ses" {
			t.Fatalf("her zaman sor reddi: %v", s)
		}
		if y := yanitlar(); y != `[["r0","deny"],["r1","allow"],["r2","allow"],["r3","allow"],["r5","allow"],["r4","deny"]]` {
			t.Fatalf("claude'a giden: %s", y)
		}
	})

	t.Run("h: posta taslagi masadan elle, ayni tamamlama isleviyle tek kez gonderilir", func(t *testing.T) {
		const tid = "t_0123456789"
		ozet := strings.Repeat("ab", 32)
		p.komut(t, map[string]any{"islem": "taslak", "tid": tid, "ozet": ozet, "konu": "Teklif", "kutu": "sahip@ornek.com",
			"kime": []any{"Müşteri <musteri@ornek.com>"}, "govde_kisa": "Merhaba, teklif ektedir.", "html": "<p>HTML GOVDE</p>"})
		k := w.bekle("masa_posta", map[string]any{"id": "posta:" + tid}, nil)
		alan, _ := k["masa"].(map[string]any)
		if k["ozet"] != ozet || k["govde"] != "Merhaba, teklif ektedir." || k["kutu"] != "sahip@ornek.com" || k["html"] != nil || alan["el"] != true {
			t.Fatalf("taslak kartı: %v", k)
		}
		ok := w.bekle("masa_kart_okundu", map[string]any{"id": "posta:" + tid}, nil)
		if ok["metin"] != "Onayınızı bekleyen bir posta gönderimi var. Gönderen: sahip@ornek.com. Alıcı: musteri@ornek.com. Konu: Teklif." {
			t.Fatalf("taslağın sesli özeti: %v", ok)
		}
		taslakOnay := map[string]any{"t": "onay_yanit", "id": "posta:" + tid, "karar": "izin", "kaynak": "el", "ozet": ozet}
		w.yolla(taslakOnay)
		if kod := redKodu("posta:" + tid); kod != "cok_hizli" {
			t.Fatalf("taslak hemen elle: %v", kod)
		}
		cagrilar := func() string {
			b, _ := json.Marshal(p.komut(t, map[string]any{"islem": "posta_cagrilar"})["cagrilar"])
			return string(b)
		}
		if c := cagrilar(); c != "[]" {
			t.Fatalf("iç yardımcı çağrılmamalıydı: %s", c)
		}
		time.Sleep(2100 * time.Millisecond)
		w.yolla(taslakOnay)
		w.bekle("masa_posta", map[string]any{"id": "posta:" + tid, "durum": "gonderildi"}, nil)
		bekledigi := `[["gonder","` + tid + `","` + ozet + `","masa:` + ajan + `:el"]]`
		if c := cagrilar(); c != bekledigi {
			t.Fatalf("iç yardımcıya giden: %s (beklenen %s)", c, bekledigi)
		}
		if d := p.komut(t, map[string]any{"islem": "posta_durum", "tid": tid})["durum"]; d != "gonderildi" {
			t.Fatalf("önizleme durumu: %v", d)
		}
		w.yolla(taslakOnay)
		if kod := redKodu("posta:" + tid); kod != "bekliyor_degil" {
			t.Fatalf("yeniden oynatma: %v", kod)
		}
		if c := cagrilar(); c != bekledigi {
			t.Fatalf("ikinci gönderim olmamalı: %s", c)
		}
		gecti := false
		for _, o := range slackOlaylari() {
			if ikili, _ := o.([]any); len(ikili) == 2 && ikili[0] == "masa_duyuru" {
				if d, _ := ikili[1].(map[string]any); d["id"] == "posta:"+tid && d["tur"] == "taslak" && d["kaynak"] == "masa-el" {
					gecti = true
				}
			}
		}
		if !gecti {
			t.Fatal("taslak onayı Slack'e duyurulmadı")
		}
	})

	t.Run("i: yasak masa iletileri yok sayilir, kararlar gunlukte", func(t *testing.T) {
		once := p.komut(t, map[string]any{"islem": "oto"})
		w.yolla(map[string]any{"t": "oto_onay", "acik": true})
		w.yolla(map[string]any{"t": "model", "model": "haiku"})
		w.yolla(map[string]any{"t": "sifirla"})
		w.yolla(map[string]any{"t": "masa_kapat", "neden": "sinama"})
		bekle(t, 5*time.Second, "masa_kapat günlüğe düşmedi", func() bool { return p.gunlukVar(t, "masa penceresi kapanıyor", "ajan="+ajan, "neden=sinama") })
		sonra := p.komut(t, map[string]any{"islem": "oto"})
		if sonra["oto"] != false || sonra["model"] != once["model"] {
			t.Fatalf("masadan otomatik onay ya da model değişmemeli: %v -> %v", once, sonra)
		}
		for _, tur := range []string{"oto_onay", "model", "sifirla"} {
			if !p.gunlukVar(t, "masa iletisi yok sayıldı", "ajan="+ajan, "tür="+tur) {
				t.Errorf("%s yok sayıldı diye günlüğe yazılmadı", tur)
			}
		}
		for _, parca := range [][]string{
			{"masa onayı: ajan=" + ajan, "oturum=1", "kaynak=ses", "kart=r1", "sonuç=ret", "neden=seslendirilmedi"},
			{"masa onayı: ajan=" + ajan, "kaynak=ses", "kart=r1", "sonuç=ret", "neden=yanki"},
			{"masa onayı: ajan=" + ajan, "kaynak=ses", "kart=r1", "sonuç=kabul"},
			{"masa onayı: ajan=" + ajan, "kaynak=el", "kart=r2", "sonuç=kabul"},
			{"masa onayı: ajan=" + ajan, "kart=r3", "tür=posta", "sonuç=ret", "neden=posta_duyuru"},
			{"masa onayı: ajan=" + ajan, "kaynak=ses", "kart=r3", "tür=posta", "sonuç=kabul"},
			{"masadan posta onayı duyuruldu: ajan=" + ajan, "kaynak=ses", "kart=r3"},
			{"masa onayı: ajan=" + ajan, "kart=r5", "tür=posta", "sonuç=ret", "neden=posta_okuma"},
			{"masa onayı: ajan=" + ajan, "kaynak=el", "kart=r5", "tür=posta", "sonuç=kabul"},
			{"masa onayı: ajan=" + ajan, "kaynak=el", "kart=posta:t_0123456789", "tür=posta", "sonuç=kabul"},
			{"masa onayı: ajan=" + ajan, "kart=r4", "tür=her_zaman", "sonuç=ret", "neden=her_zaman"},
			{"masa bağlantısı açıldı: ajan=" + ajan, "oturum=1"},
		} {
			if !p.gunlukVar(t, parca...) {
				t.Errorf("günlükte yok: %v", parca)
			}
		}
	})
}
