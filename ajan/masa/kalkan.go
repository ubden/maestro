package masa

import (
	"sync/atomic"
	"time"

	"github.com/ubden/maestro/ajan/fare"
)

// Kalkan (0.7.11): masa penceresi acikken yapay girdi (isletim sisteminin LLMHF_INJECTED / LLKHF_INJECTED saydigi basma,
// tekerlek ve tus) masa penceresine ulasmaz. Boylece ne Maestro'nun fare/klavye gorevi (ajan/kumanda) ne de baska bir
// program onay kartinin Onayla dugmesine yapay tiklama, Enter ya da bosluk ile basabilir. Gercek fare ve klavye (enjekte
// degil) ile kamerayla el kontrolu (fare.ImzaEl) gecer. Kanca masa penceresi ve el penceresi (ayni sinif) acikken
// kurulur, ayri bir is parcaciginda kendi ileti dongusunu doner (kalkan_windows.go).
//
// Gorev girdisi icin ilk emniyet kumandanin kendi denetimidir (kumanda.KorunanPencere); bu katman, kart o denetimden
// hemen sonra belirse bile tiki durdurur.
//
// Kanca ayrica masa penceresindeki son gercek basmanin anini saklar (SonGercekBasma). Kancanin gormedigi yollar (UI
// Automation ile dugmeye basma, sistemin sessizce kaldirdigi kanca) yalniz bu kanitla yakalanir: masavekil, elle verilen
// onayi kanit yoksa kipine gore yalniz gunluge yazar ya da reddeder (masavekil.Dokunus*).

// sonGercekBasma, SonGercekBasma'nin degeridir (nil: hic gorulmedi).
var sonGercekBasma atomic.Pointer[time.Time]

// SonGercekBasma, masa penceresinde gorulen son gercek basmanin ya da birakmanin anidir (fare dugmesi, tus; el kontrolu
// dahil). Hic gorulmediyse, kanca kurulamadiysa ve Windows disinda sifirdir.
func SonGercekBasma() time.Time {
	if t := sonGercekBasma.Load(); t != nil {
		return *t
	}
	return time.Time{}
}

func gercekBasmaGoruldu() {
	t := time.Now()
	sonGercekBasma.Store(&t)
}

// Windows dusuk duzey kanca sabitleri (karar islevleri her sistemde sinanir).
const (
	wmFareSolBas    = 0x0201
	wmFareSolBirak  = 0x0202
	wmFareSolCift   = 0x0203
	wmFareSagBas    = 0x0204
	wmFareSagBirak  = 0x0205
	wmFareSagCift   = 0x0206
	wmFareOrtaBas   = 0x0207
	wmFareOrtaBirak = 0x0208
	wmFareOrtaCift  = 0x0209
	wmFareTeker     = 0x020A
	wmFareXBas      = 0x020B
	wmFareXBirak    = 0x020C
	wmFareXCift     = 0x020D
	wmFareYTeker    = 0x020E
	llmhfEnjekte    = 0x01 // MSLLHOOKSTRUCT.flags LLMHF_INJECTED
	llkhfEnjekte    = 0x10 // KBDLLHOOKSTRUCT.flags LLKHF_INJECTED
)

// yapay: olay enjekte ve kamerayla el kontrolunun imzasini tasimiyor.
func yapay(bayrak, enjekte uint32, ekBilgi uintptr) bool {
	return bayrak&enjekte != 0 && ekBilgi != fare.ImzaEl
}

// kalkanFareKarari: dugme BASMA ya da tekerlek olayi, yapay ve noktadaki pencere masa ise engellenir.
// Hareket ve dugme BIRAKMA engellenmez: tik basma ile birakmanin ayni ogede olmasini ister, basma masaya gitmezse tik
// olmaz; birakmayi yutmak ise sistemde basili kalmis bir dugme birakabilirdi (masanin disinda basilip masada birakilan
// surukleme). masadaMi yalniz gerekirse cagrilir (pahali).
func kalkanFareKarari(ileti uint32, bayrak uint32, ekBilgi uintptr, masadaMi func() bool) bool {
	switch ileti {
	case wmFareSolBas, wmFareSolCift, wmFareSagBas, wmFareSagCift, wmFareOrtaBas, wmFareOrtaCift, wmFareTeker,
		wmFareXBas, wmFareXCift, wmFareYTeker:
	default:
		return false
	}
	if !yapay(bayrak, llmhfEnjekte, ekBilgi) {
		return false
	}
	return masadaMi != nil && masadaMi()
}

// kalkanKlavyeKarari: yapay tus BASMA olayi ve on plan penceresi masa ise engellenir (Enter ya da bosluk
// ile onay olmasin; dugme bosluga basmada etkinlesir, basma gelmezse birakma bir sey yapmaz). Birakma gecer (takili tus
// kalmasin).
func kalkanKlavyeKarari(ileti uint32, bayrak uint32, ekBilgi uintptr, onPlanMasaMi func() bool) bool {
	if ileti != wmTusBas && ileti != wmSistemTusBas {
		return false
	}
	if !yapay(bayrak, llkhfEnjekte, ekBilgi) {
		return false
	}
	return onPlanMasaMi != nil && onPlanMasaMi()
}

// gercekFareBasmasi: yapay olmayan dugme basma ya da birakma olayi ve noktadaki pencere masa (tekerlek ve hareket dugmeye
// basmaz, sayilmaz).
func gercekFareBasmasi(ileti uint32, bayrak uint32, ekBilgi uintptr, masadaMi func() bool) bool {
	switch ileti {
	case wmFareSolBas, wmFareSolBirak, wmFareSolCift, wmFareSagBas, wmFareSagBirak, wmFareSagCift,
		wmFareOrtaBas, wmFareOrtaBirak, wmFareOrtaCift, wmFareXBas, wmFareXBirak, wmFareXCift:
	default:
		return false
	}
	return !yapay(bayrak, llmhfEnjekte, ekBilgi) && masadaMi != nil && masadaMi()
}

// gercekTusBasmasi: yapay olmayan tus basma ya da birakma olayi ve on plan penceresi masa.
func gercekTusBasmasi(ileti uint32, bayrak uint32, ekBilgi uintptr, onPlanMasaMi func() bool) bool {
	switch ileti {
	case wmTusBas, wmTusBirak, wmSistemTusBas, wmSistemTusBirak:
	default:
		return false
	}
	return !yapay(bayrak, llkhfEnjekte, ekBilgi) && onPlanMasaMi != nil && onPlanMasaMi()
}

const (
	wmTusBas         = 0x0100 // WM_KEYDOWN
	wmTusBirak       = 0x0101 // WM_KEYUP
	wmSistemTusBas   = 0x0104 // WM_SYSKEYDOWN
	wmSistemTusBirak = 0x0105 // WM_SYSKEYUP
)
