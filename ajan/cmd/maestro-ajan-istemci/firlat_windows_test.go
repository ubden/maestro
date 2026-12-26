//go:build windows

package main

import (
	"encoding/base64"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/ubden/maestro/protokol"
)

// Asama 13.8: firlatma iceriginin toplanmasi (Gezgin betiginin ciktisi,
// secim, pano) PowerShell ve gercek pencere olmadan sinanir.
func TestFirlatIcerigi(t *testing.T) {
	b64 := func(s string) string { return base64.StdEncoding.EncodeToString([]byte(s)) }
	if l, err := gezginCiktisi(""); err != nil || l != nil {
		t.Fatalf("seçimsiz: %v %v", l, err)
	}
	if l, err := gezginCiktisi("#S\r\n" + b64(`C:\Users\Deniz\Masaüstü\Çizelge ğüş.xlsx`) + "\r\n"); err != nil || len(l) != 1 || !strings.HasSuffix(l[0], "Çizelge ğüş.xlsx") {
		t.Fatalf("tek seçim (Türkçe yol): %v %v", l, err)
	}
	if _, err := gezginCiktisi("#S\n" + b64("a") + "\n#S\n" + b64("b") + "\n"); err == nil || !strings.Contains(err.Error(), "birden çok Gezgin sekmesinde") {
		t.Fatalf("iki sekme: %v", err)
	}
	if _, err := gezginCiktisi("#S\n!!bozuk!!\n"); err == nil {
		t.Fatal("bozuk base64 kabul edildi")
	}
	dizin := t.TempDir()
	dosya := filepath.Join(dizin, "rapor.pdf")
	if err := os.WriteFile(dosya, []byte("x"), 0o600); err != nil {
		t.Fatal(err)
	}
	if ic, err := dosyaIcerigi([]string{dosya}); err != nil || ic.Tur != protokol.FirlatDosya || ic.Yol != dosya {
		t.Fatalf("dosya: %+v %v", ic, err)
	}
	if _, err := dosyaIcerigi([]string{dizin}); err == nil || !strings.Contains(err.Error(), "klasör") {
		t.Fatalf("klasör: %v", err)
	}
	if _, err := dosyaIcerigi([]string{dosya, dosya}); err == nil || !strings.Contains(err.Error(), "2 öğe") {
		t.Fatalf("iki öğe: %v", err)
	}
	for metin, tur := range map[string]string{"https://www.youtube.com/watch?v=abc": protokol.FirlatBaglanti, "  https://ornek.com/  \n": protokol.FirlatBaglanti,
		"bunu oku: https://ornek.com/": protokol.FirlatMetin, "javascript:alert(1)": protokol.FirlatMetin, "Merhaba Deniz": protokol.FirlatMetin} {
		if ic, err := panoIcerigi(metin); err != nil || ic.Tur != tur {
			t.Fatalf("%q: %+v %v", metin, ic, err)
		}
	}
	if _, err := panoIcerigi("  \n"); err == nil || !strings.Contains(err.Error(), "pano boş") {
		t.Fatalf("boş pano: %v", err)
	}
	if _, err := panoIcerigi(strings.Repeat("a", protokol.FirlatEnCokMetin+1)); err == nil {
		t.Fatal("çok uzun metin kabul edildi")
	}
	if !gezginSinifi("CabinetWClass") || gezginSinifi("Notepad") {
		t.Fatal("gezginSinifi")
	}
}
