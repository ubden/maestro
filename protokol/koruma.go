package protokol

import "time"

// Bu dosya gorev 3.6'nin (guvenlik duvari kurali ve Defender dislamasi)
// eklerini tutar. Eklemelidir: eski merkez bilinmeyen alani okumaz (bilgi
// turlu yapiya cozuldugu icin alan, merkez bu paketle yeniden derlenene dek
// saklanmaz); eski ajan alani yazmaz.

// Koruma durumlari (KorumaBilgisi.GuvenlikDuvari ve .Defender).
const (
	// KorumaVar: kural / dislama zaten vardi ve dogruydu; degisiklik yapilmadi.
	KorumaVar = "var"
	// KorumaEklendi: yoktu, eklendi ve geri okunarak dogrulandi.
	KorumaEklendi = "eklendi"
	// KorumaDuzeltildi (yalniz guvenlik duvari): ayni adla yanlis (baska
	// program yolu, yon, profil...) ya da yinelenen kural vardi; silinip
	// dogrusu eklendi.
	KorumaDuzeltildi = "duzeltildi"
	// KorumaYok: Windows Guvenlik Duvari hizmeti ya da Microsoft Defender
	// bu cihazda yok / calismiyor; bir sey yapilmadi.
	KorumaYok = "yok"
	// KorumaHata: denetim ya da ekleme basarisiz (ayrinti aciklar).
	KorumaHata = "hata"
	// KorumaKapali: sahibi bu korumayi kapatti (kur --guvenlik-duvari-kurali=false
	// ya da --defender-dislama=false); ajan bakmadi, dokunmadi.
	KorumaKapali = "kapali"
	// KorumaYonetiliyor (yalniz Defender): dislamalar grup ilkesi / Intune ile
	// yonetiliyor (DisableLocalAdminMerge, kurcalama korumali dislamalar) ya da
	// yerel ekleme reddedildi / etkin listede gorunmedi; dislama YOK sayilmali.
	KorumaYonetiliyor = "yonetiliyor"
	// KorumaMerkezi (yalniz Defender): cihaz Microsoft Defender for Endpoint'e
	// bagli (onboarded) ve dislama henuz yok; ajan EKLEMEDI. Imzasiz bir SYSTEM
	// surecinin PowerShell ile Defender dislamasi eklemesi saldirgan davranisina
	// (TTP) benzer ve EDR uyarisi doğurabilir / engellenebilir; dislama merkezi
	// olarak (Intune) eklenmeli. Bilgilendirmedir, uyari degildir. Sahibi
	// --defender-dislama-zorla (koruma.json defender_zorla) verirse ajan yine
	// ekler. Dislama zaten varsa (Intune eklemis olabilir) durum "var" olur.
	KorumaMerkezi = "merkezi"
	// KorumaBaskaAV (yalniz Defender): baska bir virusten koruma urunu etkin,
	// Defender pasif ya da kapali; dislama eklenmedi.
	KorumaBaskaAV = "baska_av"
	// KorumaBilinmiyor (yalniz Defender): ekleme komutu calisti ama dislama
	// listesi okunamiyor (ornegin gizlenmis); sonuc tahmin edilmez.
	KorumaBilinmiyor = "bilinmiyor"
)

// KorumaBilgisi, bilgi.koruma alanidir: Windows servisinin acilista (ve
// her kendini guncellemeden sonraki ilk acilista) yaptigi denetimin sonucu.
type KorumaBilgisi struct {
	// GuvenlikDuvari: var | eklendi | duzeltildi | yok | hata | kapali.
	GuvenlikDuvari string `json:"guvenlik_duvari"`
	// Defender: var | eklendi | yok | yonetiliyor | merkezi | baska_av | bilinmiyor | hata | kapali.
	Defender string `json:"defender"`
	// Ayrinti, kisa Turkce aciklamadir (en cok ~300 harf).
	Ayrinti string `json:"ayrinti,omitempty"`
	// Zaman, denetimin bittigi andir.
	Zaman time.Time `json:"zaman,omitzero"`
}

// Uyari, durumun dikkat istedigini soyler: guvenlik duvari ya da Defender
// denetimi hata verdiyse, ya da Defender etkin ama dislama eklenemedi /
// ilkeyle yonetiliyor. Konsol karti ve komut satiri ayni kurali kullanir.
func (k *KorumaBilgisi) Uyari() bool {
	if k == nil {
		return false
	}
	return k.GuvenlikDuvari == KorumaHata || k.Defender == KorumaHata || k.Defender == KorumaYonetiliyor
}
