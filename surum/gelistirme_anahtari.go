//go:build !surum

package surum

// gelistirmeAcikAnahtari, GELISTIRME imza anahtarinin acik yarisidir
// (kimlik bcb3e18fd91d40df; ozel yarisi surum/gelistirmeanahtari'nda, gizli
// degil). Yalniz Gelistirme() surumlu ikililer buna guvenir; "-tags surum"
// ile derlenen yayin ikilisinde bu sabit bostur (gelistirme_anahtari_surum.go).
const gelistirmeAcikAnahtari = "xT+yPWoasiV98hG55xoFuzZvoeUDH6msK2GZCXyh2ws="
