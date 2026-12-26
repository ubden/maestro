//go:build !surum

package guncelleme

// sinamaCokmesi, YALNIZ sinama icin derlemede (-ldflags -X) "evet" yapilir:
// servis baslangic denetiminden hemen sonra bilerek coker (uctan uca
// sinamanin "yeni surum cokuyor -> geri alma" senaryosu). Calisma aninda
// degistirilemez; "-tags surum" ile derlenen yayin ikilisinde bu degisken yoktur.
var sinamaCokmesi string

// SinamaCokmesi, sinama derlemesinde bilerek coker; diger her derlemede bir sey yapmaz.
func SinamaCokmesi() {
	if sinamaCokmesi == "evet" {
		panic("sinama: guncelleme sonrasi bilerek cokme (sinamaCokmesi=evet)")
	}
}
