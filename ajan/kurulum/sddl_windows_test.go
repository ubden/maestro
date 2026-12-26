//go:build windows

package kurulum

import (
	"testing"
	"unsafe"

	"golang.org/x/sys/windows"
)

// aceler, DACL'deki izin girdilerini (SID -> erisim maskesi) cikarir.
func aceler(t *testing.T, sddl string) map[string]uint32 {
	t.Helper()
	sd, err := windows.SecurityDescriptorFromString(sddl)
	if err != nil {
		t.Fatalf("SDDL cozulemedi: %v", err)
	}
	dacl, _, err := sd.DACL()
	if err != nil || dacl == nil {
		t.Fatalf("DACL yok: %v", err)
	}
	m := map[string]uint32{}
	for i := uint32(0); i < uint32(dacl.AceCount); i++ {
		var ace *windows.ACCESS_ALLOWED_ACE
		if err := windows.GetAce(dacl, i, &ace); err != nil {
			t.Fatal(err)
		}
		if ace.Header.AceType != windows.ACCESS_ALLOWED_ACE_TYPE {
			t.Fatalf("beklenmeyen ACE turu %d", ace.Header.AceType)
		}
		sid := (*windows.SID)(unsafe.Pointer(&ace.SidStart))
		m[sid.String()] = uint32(ace.Mask)
	}
	return m
}

func TestServisSDDLCozulur(t *testing.T) {
	m := aceler(t, ServisSDDL())
	tam := uint32(windows.SERVICE_ALL_ACCESS)
	if m["S-1-5-18"] != tam || m["S-1-5-32-544"] != tam {
		t.Fatalf("SYSTEM ve Administrators tam yetkili olmali: %#v", m)
	}
	iu := m["S-1-5-4"]
	if iu == 0 || len(m) != 3 {
		t.Fatalf("yalniz SY, BA, IU olmali: %#v", m)
	}
	for _, hak := range []uint32{windows.SERVICE_START, windows.SERVICE_STOP, windows.SERVICE_CHANGE_CONFIG, windows.SERVICE_PAUSE_CONTINUE, windows.SERVICE_USER_DEFINED_CONTROL, windows.DELETE, windows.WRITE_DAC, windows.WRITE_OWNER} {
		if iu&hak != 0 {
			t.Errorf("IU %#x hakki almamali (maske %#x)", hak, iu)
		}
	}
	if iu&windows.SERVICE_QUERY_STATUS == 0 || iu&windows.SERVICE_QUERY_CONFIG == 0 {
		t.Errorf("IU sorgulayabilmeli (maske %#x)", iu)
	}
}

func TestVeriDiziniSDDLCozulur(t *testing.T) {
	m := aceler(t, VeriDiziniSDDL)
	if len(m) != 2 || m["S-1-5-18"] == 0 || m["S-1-5-32-544"] == 0 {
		t.Fatalf("yalniz SYSTEM ve Administrators: %#v", m)
	}
	sd, _ := windows.SecurityDescriptorFromString(VeriDiziniSDDL)
	ctl, _, _ := sd.Control()
	if ctl&windows.SE_DACL_PROTECTED == 0 {
		t.Fatal("devralma kesilmeli")
	}
}

func TestKomutSatiriCoz(t *testing.T) {
	ikili, veri := komutSatiriCoz(`"C:\Program Files\Maestro\maestro-ajan-istemci.exe" servis --veri "C:\ProgramData\Maestro\ajan"`)
	if ikili != `C:\Program Files\Maestro\maestro-ajan-istemci.exe` || veri != `C:\ProgramData\Maestro\ajan` {
		t.Fatalf("cozum: %q %q", ikili, veri)
	}
}
