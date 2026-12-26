package koruma

import (
	"bufio"
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"regexp"
	"strconv"
	"strings"
)

// Defender islemleri.
const (
	IslemOku   = ""
	IslemEkle  = "ekle"
	IslemCikar = "cikar"
)

// PSHata, PowerShell hata kaydinin dilden bagimsiz alanlaridir (ileti
// metni Windows'un diline gore degistigi icin hic kullanilmaz).
type PSHata struct {
	Tur      string `json:"tur"`      // istisna turu (Microsoft.Management.Infrastructure.CimException...)
	Kimlik   string `json:"kimlik"`   // FullyQualifiedErrorId ("HRESULT 0x800106ba,Get-MpComputerStatus")
	Kategori string `json:"kategori"` // ErrorCategory adi (PermissionDenied, ObjectNotFound...)
	HResult  int64  `json:"hresult"`  // Exception.HResult (CIM hatalarinda genel 0x80131500)
	CIM      string `json:"cim"`      // CimException.StatusCode (varsa)
}

var hresultDeseni = regexp.MustCompile(`(?i)HRESULT 0x([0-9a-f]{1,8})`)

// Kod, hatanin asil HRESULT'udur: once FullyQualifiedErrorId'deki
// "HRESULT 0x...", yoksa Exception.HResult.
func (h *PSHata) Kod() uint32 {
	if h == nil {
		return 0
	}
	if m := hresultDeseni.FindStringSubmatch(h.Kimlik); m != nil {
		if v, err := strconv.ParseUint(m[1], 16, 32); err == nil {
			return uint32(v)
		}
	}
	return uint32(h.HResult)
}

func (h *PSHata) String() string {
	if h == nil {
		return ""
	}
	return fmt.Sprintf("0x%08X %s", h.Kod(), h.Kategori)
}

// Bilinen HRESULT'lar.
const (
	hrErisimYok       = 0x80070005 // E_ACCESSDENIED
	hrHizmetDevreDisi = 0x80070422 // ERROR_SERVICE_DISABLED
	hrDefenderDurmus  = 0x800106BA // Defender hizmeti calismiyor (Defender kapali / baska AV)
	hrGecersizSinif   = 0x80041010 // WBEM_E_INVALID_CLASS (Defender WMI saglayicisi yok)
	hrGecersizAlan    = 0x8004100E // WBEM_E_INVALID_NAMESPACE
)

// erisimHatasi, hatanin yetki/kurcalama reddi oldugunu soyler.
func (h *PSHata) erisimHatasi() bool {
	return h != nil && (h.Kod() == hrErisimYok || h.Kategori == "PermissionDenied" || h.CIM == "AccessDenied" || h.CIM == "2")
}

// yokHatasi, Defender'in bu cihazda olmadigini ya da calismadigini soyler.
func (h *PSHata) yokHatasi() bool {
	if h == nil {
		return false
	}
	switch h.Kod() {
	case hrDefenderDurmus, hrGecersizSinif, hrGecersizAlan, hrHizmetDevreDisi:
		return true
	}
	return false
}

// DefenderDurumu, Get-MpComputerStatus'tan okunanlardir.
type DefenderDurumu struct {
	AMServis  bool   `json:"am_servis"`
	Antivirus bool   `json:"antivirus"`
	RTP       bool   `json:"rtp"`
	Kurcalama bool   `json:"kurcalama"`
	Mod       string `json:"mod"` // AMRunningMode: Normal, Passive Mode, EDR Block Mode, SxS Passive Mode...
}

// AVUrunu, Windows Guvenlik Merkezi'ne (root/SecurityCenter2) kayitli
// virusten koruma urunudur.
type AVUrunu struct {
	Ad    string `json:"ad"`
	Durum int64  `json:"durum"` // productState
}

// Etkin, productState'in "acik" bitini (0x1000) okur.
func (u AVUrunu) Etkin() bool { return u.Durum&0x1000 != 0 }

// Defender'in kendi kaydi mi.
func (u AVUrunu) defenderMi() bool {
	a := strings.ToLower(u.Ad)
	return strings.Contains(a, "windows defender") || strings.Contains(a, "microsoft defender")
}

// DefenderRaporu, betigin tek calistirmada okuduklaridir. Islem verildiyse
// dislama listesi islemden SONRA okunmustur (geri okuma).
type DefenderRaporu struct {
	Surum      string          `json:"surum"`
	Komut      bool            `json:"komut"` // Defender PowerShell modulu var mi
	Durum      *DefenderDurumu `json:"durum"`
	DurumHata  *PSHata         `json:"durum_hata"`
	Islem      string          `json:"islem"`
	IslemHata  *PSHata         `json:"islem_hata"`
	Dislamalar []string        `json:"dislamalar"`
	DislaHata  *PSHata         `json:"dislama_hata"`
	AV         []AVUrunu       `json:"av"`
	AVHata     *PSHata         `json:"av_hata"`
}

// dislamaOkunamaz, liste okunamadi mi: hata ya da Defender'in yonetici
// olmayana (ya da HideExclusionsFromLocalAdmins ile herkese) verdigi
// "N/A: Must be an administrator to view exclusions" yer tutucusu. Bu
// metin Windows'un dilinden bagimsizdir (Turkce sistemde de Ingilizce).
func (r *DefenderRaporu) dislamaOkunamaz() bool {
	if r.DislaHata != nil {
		return true
	}
	for _, d := range r.Dislamalar {
		if strings.HasPrefix(strings.TrimSpace(d), "N/A") {
			return true
		}
	}
	return false
}

// digerAV, Defender disinda etkin AV urunlerinin adlaridir.
func (r *DefenderRaporu) digerAV() []string {
	var l []string
	for _, u := range r.AV {
		if u.Etkin() && !u.defenderMi() {
			l = append(l, u.Ad)
		}
	}
	return l
}

// RaporOneki, betik ciktisinda raporu tasiyan satirin onekidir.
const RaporOneki = "MAESTRO-KORUMA "

// RaporCoz, betigin standart ciktisindan raporu cikarir (oneki olan son
// satir; PowerShell'in baska ciktisi yok sayilir).
func RaporCoz(cikti []byte) (*DefenderRaporu, error) {
	var son []byte
	s := bufio.NewScanner(bytes.NewReader(cikti))
	s.Buffer(make([]byte, 64*1024), 4<<20)
	for s.Scan() {
		if v, ok := bytes.CutPrefix(bytes.TrimSpace(s.Bytes()), []byte(RaporOneki)); ok {
			son = append([]byte(nil), v...)
		}
	}
	if son == nil {
		return nil, errors.New("PowerShell çıktısında rapor satırı yok")
	}
	var r DefenderRaporu
	if err := json.Unmarshal(son, &r); err != nil {
		return nil, fmt.Errorf("PowerShell raporu çözülemedi: %w", err)
	}
	return &r, nil
}

// Betik, Windows PowerShell 5.1'de calisan sabit betiktir. Degisken veri
// (islem, yol) yalniz ortam degiskeninden gelir; betik metnine hicbir deger
// eklenmez. Cikti ASCII'dir (Turkce sistemde OEM kod sayfasi sorun olmasin):
// 126'dan buyuk karakterler \uXXXX olur. Yalniz cmdlet ve temel tur
// donusumleri kullanilir (kisitli dil kipinde de calissin).
//
// Yaptiklari: Get-MpComputerStatus; islem "ekle" ise
// Add-MpPreference -ExclusionPath <yol>, "cikar" ise
// Remove-MpPreference -ExclusionPath <yol>; Get-MpPreference ExclusionPath;
// root/SecurityCenter2 AntiVirusProduct. Baska hicbir Defender ayarina
// (islem, uzanti dislamasi, gercek zamanli koruma...) dokunmaz.
const Betik = `$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$WarningPreference = 'SilentlyContinue'
function Hata($e) {
  $h = 0; try { $h = [int64]$e.Exception.HResult } catch {}
  $c = ''; try { if ($e.Exception.PSObject.Properties['StatusCode']) { $c = [string]$e.Exception.StatusCode } } catch {}
  @{ tur = [string]$e.Exception.GetType().FullName; kimlik = [string]$e.FullyQualifiedErrorId; kategori = [string]$e.CategoryInfo.Category; hresult = $h; cim = $c }
}
$r = @{ surum = [string]$PSVersionTable.PSVersion; komut = $false }
$islem = [string]$env:MAESTRO_KORUMA_ISLEM
$yol = [string]$env:MAESTRO_KORUMA_YOL
if (Get-Command -Name Get-MpComputerStatus -ErrorAction SilentlyContinue) {
  $r.komut = $true
  try {
    $s = Get-MpComputerStatus
    $r.durum = @{ am_servis = [bool]$s.AMServiceEnabled; antivirus = [bool]$s.AntivirusEnabled; rtp = [bool]$s.RealTimeProtectionEnabled; kurcalama = [bool]$s.IsTamperProtected; mod = [string]$s.AMRunningMode }
  } catch { $r.durum_hata = Hata $_ }
  if (($islem -eq 'ekle' -or $islem -eq 'cikar') -and $yol -ne '') {
    $r.islem = $islem
    try {
      if ($islem -eq 'ekle') { Add-MpPreference -ExclusionPath $yol } else { Remove-MpPreference -ExclusionPath $yol }
    } catch { $r.islem_hata = Hata $_ }
  }
  try {
    $p = Get-MpPreference
    $r.dislamalar = @($p.ExclusionPath | Where-Object { $_ -ne $null } | ForEach-Object { [string]$_ })
  } catch { $r.dislama_hata = Hata $_ }
}
try {
  $r.av = @(Get-CimInstance -Namespace 'root/SecurityCenter2' -ClassName AntiVirusProduct | ForEach-Object { @{ ad = [string]$_.displayName; durum = [int64]$_.productState } })
} catch { $r.av_hata = Hata $_ }
$j = ConvertTo-Json -InputObject $r -Compress -Depth 4
$p = foreach ($c in $j.ToCharArray()) { if ([int]$c -gt 126) { '\u{0:x4}' -f [int]$c } else { [string]$c } }
'MAESTRO-KORUMA ' + (-join $p)
`

// Ilke, Defender dislamalarini yerel yoneticinin elinden alan ilke
// isaretleridir (kayit defterinden; okunamayan deger yok sayilir).
type Ilke struct {
	// YerelBirlesmeKapali: DisableLocalAdminMerge=1 (grup ilkesi ya da
	// Intune): yerel dislamalar etkin listeye katilmaz.
	YerelBirlesmeKapali bool
	// DislamaKurcalamaKorumali: TPExclusions=1: dislamalar kurcalama
	// korumasi altinda, yalniz yonetim aracindan degisir.
	DislamaKurcalamaKorumali bool
}

// Defender, Microsoft Defender'a erisimdir (Windows'ta PowerShell betigi;
// sinamada sahte).
type Defender interface {
	// Calistir, betigi islemle (IslemOku, IslemEkle, IslemCikar) calistirir.
	Calistir(ctx context.Context, islem, yol string) (*DefenderRaporu, error)
	// Ilke, ilke isaretlerini okur.
	Ilke() Ilke
}

// dislamaKapsar, listenin dizini (kendisi, "dizin\*" ya da ust klasoru
// olarak) dislayip dislamadigini soyler.
func dislamaKapsar(liste []string, dizin string) (bool, string) {
	d := yolDuzle(dizin)
	for _, ham := range liste {
		e := yolDuzle(strings.TrimSuffix(strings.TrimSpace(ham), `\*`))
		if e == "" {
			continue
		}
		if e == d || strings.HasPrefix(d, strings.TrimSuffix(e, `\`)+`\`) {
			return true, ham
		}
	}
	return false, ""
}

// DefenderSonucu, Defender denetiminin sonucudur.
type DefenderSonucu struct {
	Durum   string
	Ayrinti string
}

// DefenderSagla, dizinin (kurulum klasoru) Defender yol dislamalarinda
// olmasini saglar. Yalniz bu tek yol dislamasi eklenir; islem, uzanti ya
// da veri klasoru dislamasi eklenmez, gercek zamanli koruma ya da kurcalama
// korumasina dokunulmaz. Eklemeden sonra liste geri okunarak dogrulanir.
//
// edr (nil olabilir) Microsoft Defender for Endpoint sinyallerini okur. Cihaz
// EDR'ye bagliysa (onboarded) ve dislama yoksa ajan dislamayi KENDI EKLEMEZ:
// imzasiz bir SYSTEM surecinin PowerShell ile dislama eklemesi saldirgan
// davranisina benzer ve EDR uyarisi doğurabilir / engellenebilir.
// Durum "merkezi" olur; dislama merkezi (Intune) olarak
// eklenmeli. zorla true ise (sahibi --defender-dislama-zorla verdiyse) EDR'li
// makinede bile EDR'siz makinedeki gibi davranir (ekler); gunluk ve ayrinti
// bunun EDR'ye ragmen zorlandigini belirtir.
func DefenderSagla(ctx context.Context, d Defender, edr EDROkuyucu, zorla bool, dizin string, yaz func(string)) DefenderSonucu {
	if dizin == "" {
		return DefenderSonucu{durumHata, "kurulum klasörü bilinmiyor"}
	}
	r, err := d.Calistir(ctx, IslemOku, dizin)
	if err != nil {
		return DefenderSonucu{durumHata, "Defender durumu okunamadı: " + kisalt(err.Error(), 120)}
	}
	if s, bitti := defenderEtkinMi(r); bitti {
		return s
	}
	if !r.dislamaOkunamaz() {
		if var_, kalem := dislamaKapsar(r.Dislamalar, dizin); var_ {
			// Dislama zaten var (Intune eklemis olabilir): EDR'li olsa da "var".
			ayrinti := "dışlama var: " + dizin
			if !YolEsit(kalem, dizin) {
				ayrinti = "üst klasör dışlanmış: " + kalem
			}
			return DefenderSonucu{durumVar, ayrinti}
		}
	}
	// EDR (Defender for Endpoint) bagliysa ve dislama yoksa: ajan dislamayi
	// kendi EKLEMEZ (zorla verilmediyse). Dislama merkezi (Intune) eklenmeli.
	bagli := EDRBagli(edr)
	if bagli && !zorla {
		yaz("Defender for Endpoint bağlı; dışlama merkezi (Intune) olarak eklenmeli, ajan dokunmadı: " + dizin)
		return DefenderSonucu{durumMerkezi, "Defender for Endpoint bağlı; dışlama merkezi (Intune) olarak eklenmeli, ajan dokunmadı"}
	}
	ilke := d.Ilke()
	if ilke.DislamaKurcalamaKorumali || ilke.YerelBirlesmeKapali {
		// Yerel ekleme ya reddedilir ya da yok sayilir (ve kurcalama girisimi
		// olarak kaydedilir); denenmez.
		neden := "DisableLocalAdminMerge"
		if ilke.DislamaKurcalamaKorumali {
			neden = "kurcalama korumalı dışlamalar (TPExclusions)"
		}
		return DefenderSonucu{durumYonetiliyor, "dışlamalar ilkeyle yönetiliyor (" + neden + "); yerel dışlama eklenmedi, Intune/GPO ile ekleyin: " + dizin}
	}
	// Buraya gelindi: EDR yok, ya da zorla ile EDR'ye ragmen ekleniyor.
	zorlaEk := ""
	if bagli { // zorla true (yukaridaki merkezi dalindan gecti)
		yaz("Defender for Endpoint bağlı ama --defender-dislama-zorla verildi; dışlama yine de ekleniyor (EDR uyarısı doğurabilir): " + dizin)
		zorlaEk = " (EDR'ye rağmen zorlandı)"
	}
	r2, err := d.Calistir(ctx, IslemEkle, dizin)
	if err != nil {
		return DefenderSonucu{durumHata, "dışlama eklenemedi: " + kisalt(err.Error(), 120)}
	}
	if r2.IslemHata != nil {
		if r2.IslemHata.erisimHatasi() {
			return DefenderSonucu{durumYonetiliyor, "yerel dışlama reddedildi (" + r2.IslemHata.String() + "); dışlamalar ilke ya da kurcalama korumasıyla yönetiliyor olabilir"}
		}
		return DefenderSonucu{durumHata, "Add-MpPreference başarısız: " + r2.IslemHata.String()}
	}
	yaz("Defender dışlaması eklendi: " + dizin + zorlaEk)
	if r2.dislamaOkunamaz() {
		yaz("Defender dışlama listesi okunamıyor; eklemenin etkisi doğrulanamadı")
		return DefenderSonucu{durumBilinmiyor, "ekleme komutu başarılı ama dışlama listesi okunamıyor; doğrulanamadı: " + dizin + zorlaEk}
	}
	if var_, _ := dislamaKapsar(r2.Dislamalar, dizin); var_ {
		return DefenderSonucu{durumEklendi, "dışlama eklendi: " + dizin + zorlaEk}
	}
	yaz("Defender dışlaması eklendi ama etkin listede görünmüyor: " + dizin)
	return DefenderSonucu{durumYonetiliyor, "eklendi ama etkin listede görünmüyor (yerel dışlamalar ilkeyle birleştirilmiyor olabilir): " + dizin}
}

// defenderEtkinMi, raporun Defender'in etkin oldugunu gosterip
// gostermedigini soyler; gostermiyorsa sonucu ve true dondurur.
func defenderEtkinMi(r *DefenderRaporu) (DefenderSonucu, bool) {
	diger := r.digerAV()
	baska := func(ek string) (DefenderSonucu, bool) {
		return DefenderSonucu{durumBaskaAV, "etkin virüsten koruma: " + strings.Join(diger, ", ") + "; " + ek + "; dışlama eklenmedi"}, true
	}
	if !r.Komut {
		if len(diger) > 0 {
			return baska("Defender modülü yok")
		}
		return DefenderSonucu{durumYok, "Microsoft Defender PowerShell modülü yok"}, true
	}
	if r.Durum == nil {
		h := r.DurumHata
		switch {
		case h.yokHatasi() && len(diger) > 0:
			return baska("Defender çalışmıyor (" + h.String() + ")")
		case h.yokHatasi():
			return DefenderSonucu{durumYok, "Microsoft Defender çalışmıyor (" + h.String() + ")"}, true
		}
		return DefenderSonucu{durumHata, "Defender durumu okunamadı (" + h.String() + ")"}, true
	}
	st := r.Durum
	if st.AMServis && st.Antivirus && strings.EqualFold(strings.TrimSpace(st.Mod), "Normal") {
		return DefenderSonucu{}, false
	}
	mod := st.Mod
	if mod == "" {
		mod = "bilinmiyor"
	}
	if len(diger) > 0 {
		return baska("Defender kipi " + mod)
	}
	return DefenderSonucu{durumYok, "Microsoft Defender etkin değil (kip " + mod + ")"}, true
}

// DefenderKaldir, kaldirmada dizinin yol dislamasini kaldirir; yalniz
// dizine tam esit olan (ust klasor ya da joker olmayan) kalemleri. Liste
// okunamiyorsa Remove-MpPreference yalniz verilen yolu (tam eslesme)
// kaldirabildigi icin yine calistirilir. Ilkeyle gelen dislamalar yerelden
// kaldirilamaz; onlara dokunulmaz.
func DefenderKaldir(ctx context.Context, d Defender, dizin string, yaz func(string)) (string, error) {
	r, err := d.Calistir(ctx, IslemOku, dizin)
	if err != nil {
		return "", err
	}
	if !r.Komut || r.Durum == nil {
		return "Defender yok ya da çalışmıyor; dışlamaya dokunulmadı", nil
	}
	var kalemler []string
	if r.dislamaOkunamaz() {
		kalemler = []string{dizin}
	} else {
		for _, k := range r.Dislamalar {
			if YolEsit(k, dizin) {
				kalemler = append(kalemler, k)
			}
		}
		if len(kalemler) == 0 {
			return "Defender dışlaması yoktu", nil
		}
	}
	var notlar []string
	for _, k := range kalemler {
		r2, err := d.Calistir(ctx, IslemCikar, k)
		if err != nil {
			return strings.Join(notlar, "; "), err
		}
		if r2.IslemHata != nil {
			notlar = append(notlar, "Remove-MpPreference başarısız: "+r2.IslemHata.String())
			continue
		}
		if r2.dislamaOkunamaz() {
			yaz("Defender dışlaması kaldırma komutu çalıştı (liste okunamıyor): " + k)
			notlar = append(notlar, "kaldırıldı (doğrulanamadı)")
			continue
		}
		if tamEslesen(r2.Dislamalar, dizin) {
			notlar = append(notlar, "dışlama hâlâ listede (ilkeyle gelmiş olabilir): "+k)
			continue
		}
		yaz("Defender dışlaması kaldırıldı: " + k)
		notlar = append(notlar, "kaldırıldı: "+k)
	}
	return strings.Join(notlar, "; "), nil
}

func tamEslesen(liste []string, dizin string) bool {
	for _, k := range liste {
		if YolEsit(k, dizin) {
			return true
		}
	}
	return false
}
