//go:build !windows

package masa

// KalkanDurumu: masa penceresi yalniz Windows'ta vardir; kalkan da yalniz orada kurulur.
func KalkanDurumu() (kurulu bool, engellenen uint64, hata string) { return false, 0, "" }
