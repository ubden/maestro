package kurulum

import (
	"errors"
	"fmt"
	"path"
	"strings"

	"github.com/ubden/maestro/ajan/masayerel"
)

// Linux kurulum yollari.
const (
	LinuxIkili     = "/usr/local/bin/maestro-ajan-istemci"
	LinuxBirim     = "/etc/systemd/system/maestro-ajan.service"
	LinuxBirimAdi  = "maestro-ajan.service"
	LinuxVeriDizin = "/var/lib/maestro-ajan" // StateDirectory=maestro-ajan

	// LinuxEkDizini, birimin ek (drop-in) dizinidir.
	LinuxEkDizini = LinuxBirim + ".d"
	// LinuxMasaYerelEki, yerel masa bileti soketini acan ektir
	// (servis-kur --masa-yerel K).
	LinuxMasaYerelEki = LinuxEkDizini + "/masa-yerel.conf"
)

// BirimAyari, systemd biriminin degiskenleridir.
type BirimAyari struct {
	Ikili      string // ExecStart ikilisi
	VeriDizini string
	// Kullanici, gorev sureclerinin calisacagi kullanicidir; bos: root.
	// Servisin kendisi her zaman root calisir (kullaniciya gecebilmek icin).
	Kullanici string
	// GuncellemeKapali, servisi --guncelleme-kapali ile calistirir.
	GuncellemeKapali bool
}

// systemdTirnak, ExecStart argumanini systemd'nin anlayacagi bicimde
// tirnaklar (bosluk, tirnak, ters egik cizgi, $ ve % kacirilir).
func systemdTirnak(s string) string {
	if s != "" && !strings.ContainsAny(s, " \t\"'\\$%;") {
		return s
	}
	r := strings.NewReplacer(`\`, `\\`, `"`, `\"`, `$`, `$$`, `%`, `%%`)
	return `"` + r.Replace(s) + `"`
}

// gecerliKullaniciAdi, kullanici adinin birime guvenle yazilabilecegini denetler.
func gecerliKullaniciAdi(ad string) bool {
	if ad == "" || len(ad) > 64 || ad[0] == '-' {
		return false
	}
	for _, r := range ad {
		switch {
		case r >= 'a' && r <= 'z', r >= 'A' && r <= 'Z', r >= '0' && r <= '9', r == '_', r == '-', r == '.':
		default:
			return false
		}
	}
	return true
}

// BirimDosyasi, systemd sistem birimini uretir.
func BirimDosyasi(a BirimAyari) (string, error) {
	if a.Ikili == "" || !strings.HasPrefix(a.Ikili, "/") {
		return "", errors.New("ikili mutlak yol olmalı")
	}
	if a.VeriDizini == "" {
		a.VeriDizini = LinuxVeriDizin
	}
	if a.Kullanici != "" && !gecerliKullaniciAdi(a.Kullanici) {
		return "", fmt.Errorf("kullanıcı adı geçersiz: %q", a.Kullanici)
	}
	komut := []string{systemdTirnak(a.Ikili), "servis", "--veri", systemdTirnak(a.VeriDizini)}
	if a.Kullanici != "" {
		komut = append(komut, "--kullanici", a.Kullanici)
	}
	if a.GuncellemeKapali {
		komut = append(komut, "--guncelleme-kapali")
	}
	var b strings.Builder
	b.WriteString(`# Maestro ajanı (maestro-ajan-istemci servis-kur ile üretildi).
# Elle değiştirmeyin; yeniden üretmek için: sudo maestro-ajan-istemci servis-kur
[Unit]
Description=Maestro Ajan
Documentation=https://github.com/ubden/maestro
Wants=network-online.target
After=network-online.target

[Service]
Type=simple
`)
	fmt.Fprintf(&b, "ExecStart=%s\n", strings.Join(komut, " "))
	b.WriteString(`# Kendini guncelleme ve geri alma 75 koduyla cikar; Restart=always yeni
# (ya da geri konan) ikiliyi baslatir. 75 basari sayilir: guncelleme
# "Failed with result 'exit-code'" ve systemctl --failed gurultusu uretmez.
Restart=always
RestartSec=5
SuccessExitStatus=75
StateDirectory=maestro-ajan
StateDirectoryMode=0700
TimeoutStopSec=15
KillMode=control-group
# Bilerek yalıtım seçeneği YOK (ProtectSystem, ProtectHome, PrivateTmp,
# NoNewPrivileges, PrivateDevices, ReadOnlyPaths...): ajan, sahibinin
# Maestro'dan gönderdiği kabuk ve Claude Code görevlerini çalıştırır; bu
# görevler kullanıcının ev klasörüne yazmalı, /tmp'yi ve cihazları paylaşmalı,
# gerekirse sudo kullanabilmelidir. Yalıtım bu görevleri sessizce bozar.
# Görev süreçleri --kullanici ile verilen kullanıcı olarak başlatılır.

[Install]
WantedBy=multi-user.target
`)
	return b.String(), nil
}

// MasaYerelEki, yerel masa bileti soketinin (ajan/masayerel) systemd
// ekini uretir: servisin soket dizini (RuntimeDirectory, /run/maestro-ajan,
// 0711, root) ve izinli kullanici. Kullanici ExecStart'a bayrak olarak
// DEGIL ortam degiskeni olarak yazilir: guncelleme geri alininca eski ikili
// (0.7.8 ve oncesi) bilinmeyen --masa-yerel bayragiyla acilamaz ve dongude
// coker; ortam degiskenini ise yok sayar. Ana birim degismez, ek ayri
// dosyadir (mevcut kurulumlar ek yazilmadikca ayni kalir).
func MasaYerelEki(kullanici string) (string, error) {
	if !gecerliKullaniciAdi(kullanici) {
		return "", fmt.Errorf("kullanıcı adı geçersiz: %q", kullanici)
	}
	return fmt.Sprintf(`# Maestro ajanı: yerel masa bileti soketi (maestro-ajan-istemci servis-kur --masa-yerel ile üretildi).
# Yalnız %[1]s kullanıcısının süreçleri %[2]s soketinden kısa ömürlü masa bileti alabilir.
# Kapatmak için: sudo maestro-ajan-istemci servis-kur --masa-yerel-kapat
[Service]
Environment=%[3]s=%[1]s
RuntimeDirectory=%[4]s
RuntimeDirectoryMode=0711
`, kullanici, masayerel.VarsayilanYol, masayerel.OrtamKullanici, CalismaDizini()), nil
}

// CalismaDizini, soket dizininin systemd RuntimeDirectory= adidir
// (masayerel.VarsayilanYol'un dizini /run altinda).
func CalismaDizini() string { return path.Base(path.Dir(masayerel.VarsayilanYol)) }

// VarsayilanKullanici, --kullanici verilmediginde gorevlerin kullanicisidir:
// komut sudo ile calistirildiysa sudo'yu cagiran kullanici, degilse root (bos).
func VarsayilanKullanici(ortam func(string) string) string {
	if u := strings.TrimSpace(ortam("SUDO_USER")); u != "" && u != "root" {
		return u
	}
	return ""
}
