package istemci

import "strings"

// powercfgSatirlari, "powercfg /devicequery wake_armed" ciktisini aygit
// adlarina boler. Yalniz "NONE" (ya da Turkce surumde "YOK") yazan cikti bos
// listedir.
func powercfgSatirlari(metin string) []string {
	aygitlar := []string{}
	for _, s := range strings.Split(metin, "\n") {
		s = strings.TrimSpace(s)
		if s == "" {
			continue
		}
		switch strings.ToUpper(s) {
		case "NONE", "YOK":
			continue
		}
		aygitlar = append(aygitlar, s)
	}
	return aygitlar
}
