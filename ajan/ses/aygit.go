package ses

import "strings"

// Mikrofon secimi: alkis dinleyicisi ya Windows'un varsayilan
// kayit aygitini (bugunku davranis) ya da konsolda secilen aygiti dinler.
// Secilen aygit takili degilse varsayilana duser (Durum.Yedek) ve takilinca
// seciliye doner.

// AygitSecimi, dinlenecek kayit aygitidir; ikisi de bossa Windows'un
// varsayilan kayit aygiti.
type AygitSecimi struct {
	// Kimlik, Windows uc nokta kimligidir (IMMDevice::GetId).
	Kimlik string
	// Ad, aygit adidir (PKEY_Device_FriendlyName); kimlik tutmazsa (USB
	// aygiti baska bir porta takilinca kimlik degisebilir) ada gore bulunur.
	Ad string
}

// Bos, varsayilan aygit isteniyor mu.
func (s AygitSecimi) Bos() bool {
	return strings.TrimSpace(s.Kimlik) == "" && strings.TrimSpace(s.Ad) == ""
}

// adi, secimin gunlukteki adidir (ad yoksa kimlik).
func (s AygitSecimi) adi() string {
	if strings.TrimSpace(s.Ad) != "" {
		return s.Ad
	}
	return s.Kimlik
}

// AygitBilgisi, etkin bir kayit aygitidir.
type AygitBilgisi struct {
	Ad, Kimlik string
	// Varsayilan: Windows'un varsayilan kayit aygiti (eConsole).
	Varsayilan bool
}

// AygitBul, secime uyan aygitin sirasidir: once kimlik (buyuk/kucuk harf
// duyarsiz), sonra tam ad, sonra buyuk/kucuk harf duyarsiz ad. Bos secimde
// ya da uyan yoksa -1.
func AygitBul(l []AygitBilgisi, s AygitSecimi) int {
	if s.Bos() {
		return -1
	}
	if k := strings.TrimSpace(s.Kimlik); k != "" {
		for i, a := range l {
			if strings.EqualFold(a.Kimlik, k) {
				return i
			}
		}
	}
	if ad := strings.TrimSpace(s.Ad); ad != "" {
		for i, a := range l {
			if strings.TrimSpace(a.Ad) == ad {
				return i
			}
		}
		for i, a := range l {
			if strings.EqualFold(strings.TrimSpace(a.Ad), ad) {
				return i
			}
		}
	}
	return -1
}
