// Paket kurulum, ajanin kalici kurulumunu yapar: Windows'ta servis kaydi
// (maestro-ajan-istemci kur), Linux'ta systemd birimi (servis-kur).
package kurulum

import "strings"

// Servis erisim haklari (SDDL kisaltmalari):
//
//	CC SERVICE_QUERY_CONFIG       DC SERVICE_CHANGE_CONFIG
//	LC SERVICE_QUERY_STATUS       SW SERVICE_ENUMERATE_DEPENDENTS
//	RP SERVICE_START              WP SERVICE_STOP
//	DT SERVICE_PAUSE_CONTINUE     LO SERVICE_INTERROGATE
//	CR SERVICE_USER_DEFINED_CONTROL
//	SD DELETE  RC READ_CONTROL  WD WRITE_DAC  WO WRITE_OWNER
const (
	servisTamHak  = "CCDCLCSWRPWPDTLOCRSDRCWDWO" // SERVICE_ALL_ACCESS
	servisOkumaHk = "CCLCSWRC"                   // yalniz sorgu: ayar, durum, bagimlilar, okuma
)

// ServisSDDL, servis nesnesinin erisim listesidir: SYSTEM ve Administrators
// tam yetkili, etkilesimli kullanicilar (IU) yalniz sorgulayabilir (baslatma,
// durdurma, ayar degistirme yok). Administrators tam yetkili kalir; bu liste
// yetkisiz kullaniciyi durdurur, yoneticiyi durdurmaz.
func ServisSDDL() string {
	return servisSDDLKur([]string{"SY", "BA"}, []string{"IU"})
}

func servisSDDLKur(tam, okuma []string) string {
	var b strings.Builder
	b.WriteString("D:")
	for _, s := range tam {
		b.WriteString("(A;;" + servisTamHak + ";;;" + s + ")")
	}
	for _, s := range okuma {
		b.WriteString("(A;;" + servisOkumaHk + ";;;" + s + ")")
	}
	return b.String()
}

// VeriDiziniSDDL, ajan veri klasorunun erisim listesidir: devralma kesilir,
// yalniz SYSTEM ve Administrators; alt dosya ve klasorlere devredilir.
const VeriDiziniSDDL = "D:PAI(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)"
