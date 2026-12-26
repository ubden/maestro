// Paket gelistirmeanahtari, GELISTIRME (sinama) imza anahtarinin OZEL
// yarisini tutar. Bu anahtar GIZLI DEGILDIR ve bilerek depodadir: yerel
// sinamalarda ve smoke testte "0.0.0-..." surumlu bildirimleri imzalamak
// icindir.
//
// Neden zararsiz: gelistirme acik anahtarina yalniz surumu "gelistirme" ya
// da "0.0.0-" ile baslayan ikililer guvenir (surum.GuvenilenAnahtarlar);
// "-tags surum" ile derlenen yayin ikilisinde gelistirme acik anahtari hic
// yoktur. Yayin ajani bu anahtarla imzalanmis hicbir bildirimi kabul etmez.
//
// Ajan ve merkez ikilisi bu paketi ICE AKTARMAZ; yalniz araclar/imza ve
// sinamalar kullanir.
//
// Uretim: go run ./araclar/imza anahtar-uret.
package gelistirmeanahtari

// OzelAnahtar, gelistirme ozel anahtaridir (32 bayt tohum, base64).
// Acik yarisi surum/gelistirme_anahtari.go'dadir; kimlik bcb3e18fd91d40df.
const OzelAnahtar = "pA5RvNcSRTDyqSzC6Ye4Sfj7kXYe8f4xQGi2eXaehvE="
