//go:build windows

package istemci

import (
	"fmt"

	"golang.org/x/sys/windows"

	"github.com/ubden/maestro/protokol"
)

// bilinenKlasorAPI, Windows Known Folder API'siyle (SHGetKnownFolderPath)
// klasorun gercek yerini bulur; OneDrive yonlendirmesini de bilir.
func bilinenKlasorAPI(kok string) (string, error) {
	var id *windows.KNOWNFOLDERID
	switch kok {
	case protokol.KokMasaustu:
		id = windows.FOLDERID_Desktop
	case protokol.KokBelgeler:
		id = windows.FOLDERID_Documents
	case protokol.KokIndirilenler:
		id = windows.FOLDERID_Downloads
	default:
		return "", fmt.Errorf("bilinmeyen klasör: %s", kok)
	}
	return windows.KnownFolderPath(id, windows.KF_FLAG_DEFAULT)
}
