package kurulum

import (
	"strings"
	"testing"

	"github.com/ubden/maestro/ajan/masayerel"
)

func TestBirimDosyasi(t *testing.T) {
	birim, err := BirimDosyasi(BirimAyari{Ikili: LinuxIkili, Kullanici: "deniz"})
	if err != nil {
		t.Fatal(err)
	}
	for _, satir := range []string{
		"ExecStart=/usr/local/bin/maestro-ajan-istemci servis --veri /var/lib/maestro-ajan --kullanici deniz\n",
		"Restart=always\n",
		"RestartSec=5\n",
		"SuccessExitStatus=75\n", // guncelleme cikisi basari
		"After=network-online.target\n",
		"Wants=network-online.target\n",
		"StateDirectory=maestro-ajan\n",
		"WantedBy=multi-user.target\n",
		// Ajan sert olurse (SIGKILL, cokme) systemd cgroup'taki butun gorev
		// sureclerini (torunlar dahil) oldurur; process/mixed/none torunlari
		// yasatirdi.
		"KillMode=control-group\n",
	} {
		if !strings.Contains(birim, satir) {
			t.Errorf("birimde %q yok:\n%s", satir, birim)
		}
	}
	// Gorevleri bozan yalitim secenekleri bilerek yok (yalniz aciklamada geciyor).
	for _, yasak := range []string{"ProtectSystem=", "ProtectHome=", "PrivateTmp=", "NoNewPrivileges=", "PrivateDevices=", "ReadOnlyPaths=", "User=",
		"KillMode=process", "KillMode=mixed", "KillMode=none"} {
		if strings.Contains(birim, yasak) {
			t.Errorf("birimde %q olmamali", yasak)
		}
	}
	if !strings.Contains(birim, "Bilerek yalıtım seçeneği YOK") {
		t.Error("yalitimin neden olmadigini aciklayan yorum yok")
	}
	// Kullanicisiz: --kullanici yazilmaz (gorevler root).
	birim, _ = BirimDosyasi(BirimAyari{Ikili: LinuxIkili})
	if !strings.Contains(birim, "ExecStart=/usr/local/bin/maestro-ajan-istemci servis --veri /var/lib/maestro-ajan\n") {
		t.Fatalf("kullanici verilmeyince --kullanici olmamali:\n%s", birim)
	}
	// Bosluklu yol tirnaklanir; ozel karakterler kacirilir.
	birim, _ = BirimDosyasi(BirimAyari{Ikili: "/opt/maestro ajan/ikili", VeriDizini: "/var/lib/a%b$c"})
	if !strings.Contains(birim, `ExecStart="/opt/maestro ajan/ikili" servis --veri "/var/lib/a%%b$$c"`) {
		t.Fatalf("tirnaklama yanlis:\n%s", birim)
	}
}

func TestBirimDosyasiGecersiz(t *testing.T) {
	for _, a := range []BirimAyari{
		{Ikili: "goreli/yol"},
		{Ikili: LinuxIkili, Kullanici: "deniz; rm -rf /"},
		{Ikili: LinuxIkili, Kullanici: "-root"},
		{Ikili: LinuxIkili, Kullanici: "a b"},
	} {
		if _, err := BirimDosyasi(a); err == nil {
			t.Errorf("%#v reddedilmeli", a)
		}
	}
}

func TestVarsayilanKullanici(t *testing.T) {
	ortam := func(m map[string]string) func(string) string { return func(k string) string { return m[k] } }
	if k := VarsayilanKullanici(ortam(map[string]string{"SUDO_USER": "deniz"})); k != "deniz" {
		t.Fatalf("sudo kullanicisi: %q", k)
	}
	if k := VarsayilanKullanici(ortam(map[string]string{"SUDO_USER": "root"})); k != "" {
		t.Fatalf("sudo root ise bos: %q", k)
	}
	if k := VarsayilanKullanici(ortam(nil)); k != "" {
		t.Fatalf("sudo yoksa bos (root): %q", k)
	}
}

func TestServisSDDLMetni(t *testing.T) {
	beklenen := "D:(A;;CCDCLCSWRPWPDTLOCRSDRCWDWO;;;SY)(A;;CCDCLCSWRPWPDTLOCRSDRCWDWO;;;BA)(A;;CCLCSWRC;;;IU)"
	if s := ServisSDDL(); s != beklenen {
		t.Fatalf("servis SDDL:\n %s\n %s", s, beklenen)
	}
	// Etkilesimli kullanicinin haklarinda baslatma/durdurma/ayar yok.
	iu := ServisSDDL()[strings.LastIndex(ServisSDDL(), "(A;;"):]
	for _, hak := range []string{"RP", "WP", "DC", "DT", "SD", "WD", "WO", "CR"} {
		if strings.Contains(iu, hak) {
			t.Errorf("IU %s hakki almamali: %s", hak, iu)
		}
	}
}

func TestMasaYerelEki(t *testing.T) {
	ek, err := MasaYerelEki("ubden")
	if err != nil {
		t.Fatal(err)
	}
	for _, satir := range []string{
		"[Service]\n",
		"Environment=MAESTRO_MASA_YEREL=ubden\n",
		"RuntimeDirectory=maestro-ajan\n",
		"RuntimeDirectoryMode=0711\n",
	} {
		if !strings.Contains(ek, satir) {
			t.Errorf("ekte %q yok:\n%s", satir, ek)
		}
	}
	// Bayrak ExecStart'a yazilmaz (geri almada eski ikili bilinmeyen bayrakla
	// acilamazdi); ana birimin hicbir satiri degismez.
	for _, satir := range strings.Split(ek, "\n") {
		if strings.HasPrefix(satir, "#") {
			continue
		}
		for _, yasak := range []string{"ExecStart", "--masa-yerel", "User=", "Group="} {
			if strings.Contains(satir, yasak) {
				t.Errorf("ekin ayar satirinda %q olmamali: %q", yasak, satir)
			}
		}
	}
	// Soket dizini ekteki RuntimeDirectory ile ayni.
	if CalismaDizini() != "maestro-ajan" || !strings.HasPrefix(masayerel.VarsayilanYol, "/run/"+CalismaDizini()+"/") {
		t.Fatalf("soket yolu ve RuntimeDirectory uyusmuyor: %s %s", masayerel.VarsayilanYol, CalismaDizini())
	}
	for _, kotu := range []string{"", "ubden\nExecStartPre=/bin/sh", "a b", "-root", "x;y"} {
		if _, err := MasaYerelEki(kotu); err == nil {
			t.Errorf("%q reddedilmeli", kotu)
		}
	}
	// Ana birim ek verilse de verilmese de ayni (mevcut kurulumlar degismez).
	birim, _ := BirimDosyasi(BirimAyari{Ikili: LinuxIkili, Kullanici: "ubden"})
	if strings.Contains(birim, "RuntimeDirectory") || strings.Contains(birim, "MAESTRO_MASA_YEREL") {
		t.Fatalf("ana birimde yerel masa olmamali:\n%s", birim)
	}
}

func TestBirimGuncellemeKapali(t *testing.T) {
	birim, err := BirimDosyasi(BirimAyari{Ikili: LinuxIkili, Kullanici: "deniz", GuncellemeKapali: true})
	if err != nil || !strings.Contains(birim, "servis --veri /var/lib/maestro-ajan --kullanici deniz --guncelleme-kapali\n") {
		t.Fatalf("--guncelleme-kapali ExecStart'a eklenmeli: %v\n%s", err, birim)
	}
}
