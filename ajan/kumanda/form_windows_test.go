package kumanda

import (
	"context"
	"encoding/json"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"strconv"
	"strings"
	"testing"
	"time"

	"github.com/ubden/maestro/protokol"
)

// formBetigi, sinamanin kendi WinForms penceresidir. "Kaydet" bir iletisim
// kutusu acar: UI Automation ile basilsaydi cagri kutu kapanana dek donmez, o
// sure programin hicbir penceresi okunamazdi.
const formBetigi = `Add-Type -AssemblyName System.Windows.Forms
$f=New-Object Windows.Forms.Form; $f.Text='Maestro sinama formu'; $f.Width=360; $f.Height=230; $f.StartPosition='Manual'; $f.Left=20; $f.Top=20
$t=New-Object Windows.Forms.TextBox; $t.Top=34; $t.Left=10; $t.Width=200; $t.AccessibleName='Müşteri adı'; $f.Controls.Add($t)
$p=New-Object Windows.Forms.TextBox; $p.Top=60; $p.Left=10; $p.Width=200; $p.UseSystemPasswordChar=$true; $p.AccessibleName='Parola'; $p.Text='cok-gizli-deger'; $f.Controls.Add($p)
$k=New-Object Windows.Forms.CheckBox; $k.Text='Hatırla'; $k.Top=88; $k.Left=10; $f.Controls.Add($k)
$b=New-Object Windows.Forms.Button; $b.Text='Kaydet'; $b.Top=116; $b.Left=10; $f.Controls.Add($b)
$g=New-Object Windows.Forms.Button; $g.Text='Gönder'; $g.Top=116; $g.Left=100; $g.add_Click({ $f.Text='gitti' }); $f.Controls.Add($g)
$b.add_Click({
  $d=New-Object Windows.Forms.Form; $d.Text='Sonuç'; $d.Width=300; $d.Height=150
  $l=New-Object Windows.Forms.Label; $l.Text="Kaydedildi: $($t.Text) $($k.Checked)"; $l.AutoSize=$true; $l.Top=10; $l.Left=10; $d.Controls.Add($l)
  $o=New-Object Windows.Forms.Button; $o.Text='Anladım'; $o.Top=50; $o.Left=10; $o.DialogResult='OK'; $d.Controls.Add($o)
  [void]$d.ShowDialog($f); $f.Text='Maestro sinama formu bitti' })
$z=New-Object Windows.Forms.Timer; $z.Interval=170000; $z.add_Tick({$f.Close()}); $z.Start()
$f.add_Shown({ [IO.File]::WriteAllText($args0, [string][int64]$f.Handle) })
[void]$f.ShowDialog()
`

// TestFormGercek, diziyi gercek bir WinForms penceresinde yurutur: yazar,
// isaretler, kaydeder, acilan kutuyu okur ve kapatir. Fare oynatilmaz.
// Bilgisayari kullanan biri diziyi durduracagi icin yalniz CI'da kendiliginden kosar.
func TestFormGercek(t *testing.T) {
	if os.Getenv("CI") == "" && os.Getenv("OGE_FORM") == "" {
		t.Skip("masaüstünde pencere açar: CI'da ya da OGE_FORM=1 ile")
	}
	atla := t.Skipf
	if os.Getenv("CI") != "" {
		atla = t.Fatalf // CI'da sessizce atlanmasin
	}
	kabuk, err := exec.LookPath("powershell.exe")
	if err != nil {
		atla("Windows PowerShell yok")
	}
	k := Yeni(Ayar{Arka: Gercek(), AltYok: true})
	defer k.Kapat()
	if err := k.a.Arka.Oturum(); err != nil {
		atla("etkileşimli oturum yok: %v", err)
	}
	dizin := t.TempDir()
	tutamac, betik := filepath.Join(dizin, "tutamac.txt"), filepath.Join(dizin, "form.ps1")
	metin := "\ufeff" + strings.ReplaceAll(formBetigi, "$args0", "'"+strings.ReplaceAll(tutamac, "'", "''")+"'")
	if err := os.WriteFile(betik, []byte(metin), 0o600); err != nil {
		t.Fatal(err)
	}
	ctx, iptal := context.WithTimeout(context.Background(), 160*time.Second)
	defer iptal()
	form := exec.CommandContext(ctx, kabuk, "-NoProfile", "-STA", "-ExecutionPolicy", "Bypass", "-File", betik)
	if err := form.Start(); err != nil {
		atla("form açılamadı: %v", err)
	}
	defer func() { _ = form.Process.Kill(); _ = form.Wait() }()
	h := 0
	for i := 0; i < 200 && h == 0; i++ {
		b, _ := os.ReadFile(tutamac)
		h, _ = strconv.Atoi(strings.TrimSpace(string(b)))
		time.Sleep(200 * time.Millisecond)
	}
	if h == 0 {
		atla("form 40 saniyede açılmadı")
	}
	sec := protokol.PencereSecici{Tutamac: fmt.Sprintf("0x%x", h)}
	dizi := func(a ...protokol.Adim) (string, protokol.AdimlarSonuc) {
		ham, _ := json.Marshal(protokol.AdimlarArg{PencereSecici: sec, Adimlar: a})
		bas := time.Now()
		_, hata, s := k.Gorevler()[protokol.TurAdimlar](ctx, ham, func(string, string) {})
		var sonuc protokol.AdimlarSonuc
		c, _ := json.Marshal(s)
		_ = json.Unmarshal(c, &sonuc)
		for _, x := range sonuc.Adimlar {
			t.Logf("%d %s %s yöntem=%s %d ms %s %s", x.No, x.Is, x.Ne, x.Yontem, x.SureMs, x.Hata, x.Ileti)
		}
		t.Logf("dizi %v: %q", time.Since(bas).Round(time.Millisecond), hata)
		return hata, sonuc
	}
	for ad, d := range map[string]struct {
		a    protokol.Adim
		hata string
	}{
		"Gönder": {protokol.Adim{Is: protokol.AdimBas, Ad: "Gönder"}, protokol.HataOnayGerek},
		"Parola": {protokol.Adim{Is: protokol.AdimYaz, Ad: "Parola", Metin: "x"}, protokol.HataOgeParola},
	} {
		if hata, _ := dizi(d.a); hata != d.hata {
			t.Fatalf("%s: %q", ad, hata)
		}
	}
	hata, s := dizi(protokol.Adim{Is: protokol.AdimYaz, Ad: "Müşteri adı", Metin: "Deneme Şirketi"}, protokol.Adim{Is: protokol.AdimIsaretle, Ad: "Hatırla"},
		protokol.Adim{Is: protokol.AdimBas, Ad: "Kaydet"}, protokol.Adim{Is: protokol.AdimBekle, Kosul: protokol.BekleVar, Ad: "Kaydedildi: Deneme Şirketi True"},
		protokol.Adim{Is: protokol.AdimBas, Ad: "Anladım"}, protokol.Adim{Is: protokol.AdimBekle, Kosul: protokol.BekleYok, Ad: "Anladım"})
	if hata != "" || len(s.Adimlar) != 6 {
		t.Fatalf("dizi: %q %+v", hata, s.Adimlar)
	}
	if p, err := k.a.Arka.PencereOku(sec.Tutamac, nil); err != nil || p.Baslik != "Maestro sinama formu bitti" {
		t.Fatalf("form: %+v %v", p, err)
	}
}
