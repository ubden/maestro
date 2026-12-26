// Paket kurulum, merkezin /pwa/ajan/kur.sh ve /pwa/ajan/kur.ps1 uclarindan
// sundugu ajan kurulum betiklerini ikiliye gomer. Betikler bu klasordedir;
// merkez sunarken yalniz @MAESTRO_MERKEZ@ yer tutucusuna kendi adresini
// (MAESTRO_KONSOL_ADRES) yazar.
package kurulum

import _ "embed"

// KurSh, Linux kurulum betigidir (curl ... | sudo sh -s -- --kod KOD).
//
//go:embed kur.sh
var KurSh []byte

// KurPs1, Windows kurulum betigidir
// (& ([scriptblock]::Create((irm .../kur.ps1))) -Kod KOD).
//
//go:embed kur.ps1
var KurPs1 []byte
