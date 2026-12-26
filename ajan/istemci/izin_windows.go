//go:build windows

package istemci

import (
	"errors"
	"fmt"
	"os"
	"path/filepath"

	"golang.org/x/sys/windows"
)

// dosyaKoru, dosyanin erisim listesini devralmayi keserek yalniz SYSTEM ve
// Administrators'a acar. Surec yukseltilmis degilse (ajan siradan kullanici
// olarak calisiyorsa) o kullanici da eklenir; yoksa ajan kendi kimlik
// dosyasini okuyamazdi.
func dosyaKoru(yol string) error {
	sddl := "D:PAI(A;;FA;;;SY)(A;;FA;;;BA)"
	belirtec := windows.GetCurrentProcessToken()
	if !belirtec.IsElevated() {
		kullanici, err := belirtec.GetTokenUser()
		if err != nil {
			return fmt.Errorf("kullanıcı kimliği alınamadı: %w", err)
		}
		sddl += "(A;;FA;;;" + kullanici.User.Sid.String() + ")"
	}
	sd, err := windows.SecurityDescriptorFromString(sddl)
	if err != nil {
		return fmt.Errorf("erişim listesi kurulamadı: %w", err)
	}
	dacl, _, err := sd.DACL()
	if err != nil {
		return fmt.Errorf("erişim listesi kurulamadı: %w", err)
	}
	err = windows.SetNamedSecurityInfo(yol, windows.SE_FILE_OBJECT,
		windows.DACL_SECURITY_INFORMATION|windows.PROTECTED_DACL_SECURITY_INFORMATION,
		nil, nil, dacl, nil)
	if err != nil {
		return fmt.Errorf("dosya izinleri ayarlanamadı: %w", err)
	}
	return nil
}

// SahibiGuvenilir, yolun sahibinin SYSTEM ya da Administrators olup
// olmadigini soyler. Nesnenin sahibi erisim listesini her zaman
// degistirebildigi icin yalniz DACL'ye bakmak yetmez.
func SahibiGuvenilir(yol string) (bool, error) {
	sd, err := windows.GetNamedSecurityInfo(yol, windows.SE_FILE_OBJECT, windows.OWNER_SECURITY_INFORMATION)
	if err != nil {
		return false, err
	}
	sahip, _, err := sd.Owner()
	if err != nil {
		return false, err
	}
	return sahip.IsWellKnown(windows.WinLocalSystemSid) || sahip.IsWellKnown(windows.WinBuiltinAdministratorsSid), nil
}

// BaglantiNoktasi, yolun kendisinin yeniden ayristirma noktasi (baglanti
// noktasi, simgesel baglanti) olup olmadigini soyler; hedefine bakmaz.
func BaglantiNoktasi(yol string) (bool, error) {
	p, err := windows.UTF16PtrFromString(yol)
	if err != nil {
		return false, err
	}
	o, err := windows.GetFileAttributes(p)
	if err != nil {
		return false, err
	}
	return o&windows.FILE_ATTRIBUTE_REPARSE_POINT != 0, nil
}

// YabanciKlasor, veri klasorunun (kendisinin ya da dogrudan icindeki bir
// girdinin) SYSTEM/Administrators disinda biri tarafindan olusturuldugunu
// gosteren nedeni dondurur; sorun yoksa ya da klasor yoksa bos. sahip bossa
// SahibiGuvenilir'dir (sinamada verilir).
func YabanciKlasor(dizin string, sahip func(string) (bool, error)) string {
	if sahip == nil {
		sahip = SahibiGuvenilir
	}
	b, err := BaglantiNoktasi(dizin)
	switch {
	case errors.Is(err, os.ErrNotExist):
		return ""
	case err != nil:
		return "okunamadı: " + err.Error()
	case b:
		return "klasör bir bağlantı noktası"
	}
	icerik, err := os.ReadDir(dizin)
	if err != nil {
		return "okunamadı: " + err.Error()
	}
	yollar := []string{dizin}
	for _, g := range icerik {
		yollar = append(yollar, filepath.Join(dizin, g.Name()))
	}
	for _, y := range yollar {
		if tamam, err := sahip(y); err != nil {
			return fmt.Sprintf("sahibi okunamadı (%s): %v", y, err)
		} else if !tamam {
			return "sahibi SYSTEM ya da Administrators değil: " + y
		}
	}
	return ""
}
