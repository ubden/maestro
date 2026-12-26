package protokol

import "time"

// Bu dosya Asama 4 (dagitim ve kendini guncelleme) eklerini tutar. Hepsi
// eklemelidir: eski ajan guncelleme_var cercevesini ve guncelle gorevini
// tanimaz (cerceveyi yok sayar, gorevi "desteklenmiyor" ile bitirir); eski
// merkez bilgi.guncelleme alanini saklar ama kullanmaz.

// TGuncellemeVar (merkez -> ajan), merkezin yeni bir surum bildirimi
// gordugunu ya da ajanin surumunun bildirimdekinden farkli oldugunu soyler.
// Yalniz ipucudur: ajan bildirimi her zaman kendisi indirir ve imzasini
// dogrular; cercevedeki degerlere guvenmez.
const TGuncellemeVar = "guncelleme_var"

// GuncellemeVar, guncelleme_var cercevesidir.
type GuncellemeVar struct {
	Surum string `json:"surum"`
	Sira  int64  `json:"sira"`
}

func (*GuncellemeVar) MesajTuru() string { return TGuncellemeVar }

// GuncelleArg, guncelle gorevinin argumanidir. Butun alanlar ipucudur:
// ajan bildirimi her zaman merkezin /surum/bildirim.json ucundan alir ve
// imzayla dogrular. Asama 1 belgesindeki url, sha256 ve imza alanlari kabul
// edilir ama KULLANILMAZ (merkezin verdigi adrese ya da ozete tek basina
// guvenilmez).
type GuncelleArg struct {
	// Simdi, rastgele gecikme olmadan hemen denetler (bos durursa yine
	// gorevlerin bitmesi beklenir).
	Simdi bool   `json:"simdi,omitempty"`
	Surum string `json:"surum,omitempty"`
	Sira  int64  `json:"sira,omitempty"`

	URL    string `json:"url,omitempty"`
	Sha256 string `json:"sha256,omitempty"`
	Imza   string `json:"imza,omitempty"`
}

// Guncelleme durumlari (GuncelleSonuc.Durum, GuncellemeBilgisi.Durum).
const (
	GuncellemeGuncel       = "guncel"        // calisan surum gecerli bildirimdeki surum
	GuncellemeUygulaniyor  = "uygulaniyor"   // yeni ikili dogrulandi ve yerine kondu; ajan yeniden basliyor
	GuncellemeErtelendi    = "ertelendi"     // gorevler suruyor; sonraki denetimde yeniden denenecek
	GuncellemeMevcut       = "var"           // konsol kipi ya da guncelleme kapali: yeni surum var, kurulmadi
	GuncellemeKapali       = "kapali"        // --guncelleme-kapali
	GuncellemeReddedildi   = "reddedildi"    // bildirim ya da ikili dogrulanmadi (imza, sure, sira, ozet)
	GuncellemeHata         = "hata"          // bildirim alinamadi, indirilemedi, yerine konamadi
	GuncellemeOnayBekliyor = "onay_bekliyor" // yeni surum calisiyor; saglik onayi bekleniyor
	GuncellemeGeriAlindi   = "geri_alindi"   // yeni surum saglik denetimini gecemedi; eskisi geri kondu
)

// GuncelleSonuc, guncelle gorevinin bitti.sonuc alanidir.
type GuncelleSonuc struct {
	Durum      string `json:"durum"`
	Surum      string `json:"surum"`                 // calisan surum
	HedefSurum string `json:"hedef_surum,omitempty"` // bildirimdeki surum
	Sira       int64  `json:"sira,omitempty"`        // bildirimin sirasi
	Ileti      string `json:"ileti,omitempty"`       // Turkce aciklama
}

// GuncellemeBilgisi, bilgi.guncelleme alanidir: ajanin kendini guncelleme
// durumu. Konsol kipinde de yazilir (kip "konsol"); Asama 3 ve oncesi ajan
// yazmaz.
type GuncellemeBilgisi struct {
	Kip        string    `json:"kip"` // servis | konsol
	Kapali     bool      `json:"kapali,omitempty"`
	Durum      string    `json:"durum,omitempty"`
	HedefSurum string    `json:"hedef_surum,omitempty"`
	KabulSira  int64     `json:"kabul_sira,omitempty"`
	SonKontrol time.Time `json:"son_kontrol,omitzero"`
	SonHata    string    `json:"son_hata,omitempty"`
}

// Guncelleme kipleri.
const (
	GuncellemeKipServis = "servis"
	GuncellemeKipKonsol = "konsol"
)

// HataGuncelleniyor, ajan kendini guncellerken (yeni ikiliye gecmeden hemen
// once) gelen goreve verilen hatadir; gorev hic baslatilmamistir.
const HataGuncelleniyor = "guncelleniyor"

// HataSurumYok, merkezde gecerli surum bildirimi olmadiginda doner.
const HataSurumYok = "surum_yok"

// --- Yerel API (Asama 4) ---

// SurumOzeti, GET /yerel/surum govdesidir: merkezin S3'ten aldigi guncel
// surum bildiriminin ozeti.
type SurumOzeti struct {
	// Var, imzasi merkezin guvendigi bir anahtarla dogrulanmis bildirim var mi.
	Var        bool      `json:"var"`
	Surum      string    `json:"surum,omitempty"`
	Sira       int64     `json:"sira,omitempty"`
	Gecerlilik time.Time `json:"gecerlilik,omitzero"`
	// SuresiDoldu, bildirimin gecerlilik suresi gecmis (ajanlar reddeder).
	SuresiDoldu bool      `json:"suresi_doldu,omitempty"`
	Platformlar []string  `json:"platformlar,omitempty"` // windows/amd64...
	Anahtar     string    `json:"anahtar,omitempty"`     // imzalayan anahtarin adi (birincil, yedek, gelistirme)
	Alinma      time.Time `json:"alinma,omitzero"`       // S3'ten son basarili alinis
	Hata        string    `json:"hata,omitempty"`        // son alma ya da dogrulama hatasi
}

// GuncelleIstegi, POST /yerel/guncelle govdesidir.
type GuncelleIstegi struct {
	Ajan  string `json:"ajan,omitempty"`  // ad ya da kimlik; bos ve Hepsi false ise varsayilan ajan
	Hepsi bool   `json:"hepsi,omitempty"` // butun cevrimici ajanlar
	Simdi bool   `json:"simdi,omitempty"` // ipucu yerine guncelle gorevi yolla
}

// GuncelleSatiri, POST /yerel/guncelle yanitinda tek ajandir.
type GuncelleSatiri struct {
	ID    string `json:"id"`
	Ad    string `json:"ad"`
	Surum string `json:"surum"`
	Durum string `json:"durum"`           // ipucu_gonderildi | gorev_gonderildi | guncel | cevrimdisi | gonderilemedi | ayri
	Gorev string `json:"gorev,omitempty"` // Simdi ise guncelle gorevinin kimligi
}

// GuncelleSatiri durumlari.
const (
	GuncelleIpucuGonderildi = "ipucu_gonderildi"
	GuncelleGorevGonderildi = "gorev_gonderildi"
	GuncelleZatenGuncel     = "guncel"
	GuncelleCevrimdisi      = "cevrimdisi"
	GuncelleGonderilemedi   = "gonderilemedi"
	// GuncelleAyri (2026-12-02): ajanin surumu bu akistan bagimsizdir
	// (televizyon uygulamasi; AyriSurumluMu): ipucu ve gorev gitmez.
	GuncelleAyri = "ayri"
)

// GuncelleYaniti, POST /yerel/guncelle yanitidir.
type GuncelleYaniti struct {
	Bildirim SurumOzeti       `json:"bildirim"`
	Ajanlar  []GuncelleSatiri `json:"ajanlar"`
}
