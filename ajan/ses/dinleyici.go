package ses

import (
	"log"
	"time"
)

// DinleyiciAyari, Baslat'in ayarlaridir.
type DinleyiciAyari struct {
	// Algilayici, esiklerdir (sifir degeri: VarsayilanAyarlar(5)).
	Algilayici Ayarlar
	// Algilandi, her cift alkista cagrilir (yakalama goroutine'inde;
	// bekletmemeli).
	Algilandi func(Algilama)
	// Aciklama (bos olabilir), her red nedeniyle cagrilir (ayar icin).
	Aciklama func(Gerekce)
	// HamKapali, Windows ses isleme (gurultu bastirma, AGC) atlanmasin:
	// varsayilanda aygit destekliyorsa ham (RAW) yakalama istenir, cunku
	// gurultu bastirma alkis gibi kisa vuruslari yutabilir.
	HamKapali bool
	// Gunluk (bos olabilir), aygit degisimi, yeniden acma, hata.
	Gunluk *log.Logger
	// Baslangicta duraklatilmis.
	Duraklatilmis bool
	// Aygit, dinlenecek kayit aygitidir (bos: Windows'un
	// varsayilani). Secilen aygit takili degilse varsayilan dinlenir
	// (Durum.Yedek) ve aygit takilinca seciliye donulur.
	Aygit AygitSecimi
}

// Durum, dinleyicinin anlik durumudur (UI ve tani icin).
type Durum struct {
	// Calisiyor: aygit acik, ses geliyor.
	Calisiyor bool
	// Duraklatildi: Duraklat cagrildi; aygit birakildi (mikrofon kullanimda gorunmez).
	Duraklatildi bool
	// Aygit, kayit aygitinin adi; AygitKimligi Windows uc nokta kimligi.
	Aygit        string
	AygitKimligi string
	// Bicim, karisim bicimi (ornek: "48000 Hz, 2 kanal, float32").
	Bicim string
	// Ham, ham (RAW) yakalama etkin mi.
	Ham bool
	// SeviyeDbFS (son 100 ms) ve TabanDbFS (gurultu tabani).
	SeviyeDbFS, TabanDbFS float64
	// Paket ve Kare, acilistan beri alinan paket ve kare (ornek) sayilari.
	Paket, Kare uint64
	// Sessiz, AUDCLNT_BUFFERFLAGS_SILENT isaretli paket sayisi.
	Sessiz uint64
	// YenidenAcma, aygitin kac kez yeniden acildigi; SonHata son hata.
	YenidenAcma int
	SonHata     string
	// Baslangic, son acilis zamani.
	Baslangic time.Time
	// Algilama, toplam cift alkis sayisi.
	Algilama int
	// Yedek: bir aygit secildi (DinleyiciAyari.Aygit) ama takili
	// degil; Windows'un varsayilan kayit aygiti dinleniyor.
	Yedek bool
	// Ses, sessiz mikrofon denetimidir (sessizlik.go): aygit
	// aciksa son saniyenin tabani ve tepesi, "ses vermiyor" uyarisi. Aygit
	// her acilista sifirlanir.
	Ses SesDurumu
}
