package istemci

import (
	"errors"
	"fmt"
	"os"
	"os/user"
	"strconv"
	"strings"
)

// SurecKullanicisi, Linux servisinde gorev sureclerinin (kabuk, claude)
// calistigi kullanicidir. Servis root olarak calisir; surecler bu
// kullanicinin kimligi, gruplari, ev klasoru ve ortamiyla baslatilir.
type SurecKullanicisi struct {
	Ad      string
	Uid     uint32
	Gid     uint32
	Gruplar []uint32 // ek gruplar (birincil grup dahil)
	Ev      string
}

// SurecKullanicisiCoz, kullanici adini /etc/passwd ve /etc/group'tan (os/user)
// cozer.
func SurecKullanicisiCoz(ad string) (*SurecKullanicisi, error) {
	return kullaniciCoz(ad, user.Lookup, func(u *user.User) ([]string, error) { return u.GroupIds() })
}

// kullaniciCoz, arama islevleri verilerek (sinamada sahte) kullaniciyi cozer.
func kullaniciCoz(ad string, ara func(string) (*user.User, error), gruplar func(*user.User) ([]string, error)) (*SurecKullanicisi, error) {
	ad = strings.TrimSpace(ad)
	if ad == "" {
		return nil, errors.New("kullanıcı adı boş")
	}
	u, err := ara(ad)
	if err != nil {
		return nil, fmt.Errorf("kullanıcı bulunamadı: %s: %w", ad, err)
	}
	uid, err := strconv.ParseUint(u.Uid, 10, 32)
	if err != nil {
		return nil, fmt.Errorf("kullanıcı kimliği sayı değil: %q", u.Uid)
	}
	gid, err := strconv.ParseUint(u.Gid, 10, 32)
	if err != nil {
		return nil, fmt.Errorf("grup kimliği sayı değil: %q", u.Gid)
	}
	k := &SurecKullanicisi{Ad: u.Username, Uid: uint32(uid), Gid: uint32(gid), Ev: u.HomeDir}
	if k.Ad == "" {
		k.Ad = ad
	}
	gorulen := map[uint32]bool{k.Gid: true}
	k.Gruplar = []uint32{k.Gid}
	if gruplar != nil {
		liste, err := gruplar(u)
		if err != nil {
			return nil, fmt.Errorf("kullanıcının grupları okunamadı: %w", err)
		}
		for _, g := range liste {
			n, err := strconv.ParseUint(g, 10, 32)
			if err != nil || gorulen[uint32(n)] {
				continue
			}
			gorulen[uint32(n)] = true
			k.Gruplar = append(k.Gruplar, uint32(n))
		}
	}
	return k, nil
}

// ortam, taban ortamda kullaniciya ait degiskenleri bu kullaniciya cevirir:
// HOME, USER, LOGNAME, XDG_RUNTIME_DIR (/run/user/<uid>). Diger degiskenler
// (PATH, LANG...) oldugu gibi kalir.
func (k *SurecKullanicisi) ortam(taban []string) []string {
	ezilen := map[string]string{
		"HOME":            k.Ev,
		"USER":            k.Ad,
		"LOGNAME":         k.Ad,
		"XDG_RUNTIME_DIR": "/run/user/" + strconv.FormatUint(uint64(k.Uid), 10),
	}
	cikti := make([]string, 0, len(taban)+len(ezilen))
	for _, d := range taban {
		ad, _, _ := strings.Cut(d, "=")
		if _, var_ := ezilen[ad]; var_ {
			continue
		}
		cikti = append(cikti, d)
	}
	for _, ad := range []string{"HOME", "USER", "LOGNAME", "XDG_RUNTIME_DIR"} {
		if v := ezilen[ad]; v != "" {
			cikti = append(cikti, ad+"="+v)
		}
	}
	return cikti
}

// evDizini, gorevlerin varsayilan klasorudur: SurecKullanicisi verildiyse
// onun evi, degilse ajanin kendi ev klasoru.
func (i *Istemci) evDizini() string {
	if k := i.ayar.SurecKullanicisi; k != nil && k.Ev != "" {
		return k.Ev
	}
	ev, _ := os.UserHomeDir()
	return ev
}
