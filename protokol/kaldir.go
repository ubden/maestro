package protokol

// Bu dosya "Kaldir ve iptal et" (2026-12-11, Asama 1b) eklerini tutar.
// Hepsi eklemelidir: eski ajan kendini_kaldir gorevini tanimaz (yetenegi
// bildirmedigi icin merkez ona gondermez), eski merkez yeni ucu bilmez.
//
// Akis (POST /yerel/kendini-kaldir): merkez yeni bir kaldirma kodu uretir,
// tuzlu ozetini durdurma_kodu goreviyle ajana gonderir, sonra kodun kendisini
// kendini_kaldir goreviyle iletir. Ajan kodu ozetle dogrular (yanlis kod
// hicbir sey silmez), "kaldirildi" vedasiyla ayrilir ve servisini, dosyalarini
// ve otomatik baslangicini siler. Merkez ajanin ayrilmasini bekler ve
// kimligi iptal eder. Kod hicbir yanitta, gunlukte, olayda ya da gorev
// dosyasinda gorunmez (yalniz merkezin bellegi ile ajan arasindaki TLS
// baglantisinda bir kez gecer).

const (
	// TurKendiniKaldir, ajanin kendini kaldirmasini isteyen gorevdir. Yalniz
	// /yerel/kendini-kaldir ile gonderilir (/yerel/gorev reddeder).
	TurKendiniKaldir = "kendini_kaldir"
	// YetenekKendiniKaldir, kendini_kaldir gorevini yurutebilen ajanin
	// yetenegidir: Windows servisi ya da systemd altinda root calisan Linux
	// servisi. Konsol kipi ve eski surumler bildirmez.
	YetenekKendiniKaldir = "kendini_kaldir"
	// OlayKaldirildi, ajanin cihazdan kaldirilip kimliginin iptal edildigi
	// olaydir (neden: "ayrildi" ya da ajan sure icinde ayrilmadiysa
	// "ayrilmadi"; iptal_edildi olayi da ayrica yayinlanir).
	OlayKaldirildi = "kaldirildi"
	// HataKodReddedildi, kendini_kaldir gorevinde ajanin kodu kabul
	// etmedigini soyler (kod yok, tutmadi ya da cok deneme).
	HataKodReddedildi = "kod_reddedildi"
	// HataKaldirmaSuruyor, ayni ajan icin baska bir kaldirma surerken doner.
	HataKaldirmaSuruyor = "kaldirma_suruyor"

	// KaldirmaAyrildi ve KaldirmaAyrilmadi, kaldirildi olayinin nedenleridir.
	KaldirmaAyrildi   = "ayrildi"
	KaldirmaAyrilmadi = "ayrilmadi"
)

// KendiniKaldirArg, kendini_kaldir gorevinin argumanidir.
type KendiniKaldirArg struct {
	// Kod, ayni akista durdurma_kodu ile ozeti gonderilen kaldirma kodudur.
	Kod string `json:"kod"`
	// VeriyiKoru, kimlik ve veri klasorunu silmez (varsayilan: siler).
	VeriyiKoru bool `json:"veriyi_koru,omitempty"`
}

// KendiniKaldirSonuc, kendini_kaldir gorevinin sonucudur.
type KendiniKaldirSonuc struct {
	Kabul bool `json:"kabul"`
}

// KendiniKaldirIstegi, POST /yerel/kendini-kaldir govdesidir.
type KendiniKaldirIstegi struct {
	Ajan       string `json:"ajan"`
	VeriyiKoru bool   `json:"veriyi_koru,omitempty"`
}

// KendiniKaldirYaniti, POST /yerel/kendini-kaldir yanitidir. Kod icermez.
type KendiniKaldirYaniti struct {
	Ok bool   `json:"ok"`
	ID string `json:"id"`
	Ad string `json:"ad"`
	// Ayrildi, ajanin baglantisinin sure icinde bittigini soyler (false:
	// ajan kodu kabul etti ama ayrilmadi; kimlik yine de iptal edildi).
	Ayrildi bool `json:"ayrildi"`
	// Iptal, kimligin merkezde iptal edildigini soyler.
	Iptal bool `json:"iptal"`
}
