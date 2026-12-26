//go:build !windows

package guncelleme

// geciciHata, Windows disinda her zaman false'tur: 5/32/33 errno degerleri
// baska isletim sistemlerinde paylasim/kilit ihlali anlamina gelmez, bu yuzden
// yeniden deneme yalniz Windows'ta yapilir (islem bir kez calistirilir).
func geciciHata(error) bool { return false }
