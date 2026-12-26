package oge

import (
	"errors"
	"strings"
	"testing"

	"github.com/ubden/maestro/protokol"
)

func kutu() protokol.Dikdortgen {
	return protokol.Dikdortgen{Sol: 10, Ust: 10, Genislik: 80, Yukseklik: 24}
}

func TestPlanla(t *testing.T) {
	dugme := Ham{Tur: TurDugme, Ad: "Kaydet", Etkin: true, Bolge: kutu(), Basilir: true}
	alan := Ham{Tur: TurAlan, Ad: "Ad", Etkin: true, Bolge: kutu(), Degerli: true, Odaklanir: true}
	onay := Ham{Tur: TurOnayKutusu, Ad: "Hatırla", Etkin: true, Bolge: kutu(), Isaretli: true, IsaretDurumu: IsaretVar}
	degis := func(h Ham, f func(*Ham)) Ham { f(&h); return h }
	for _, s := range []struct {
		ad  string
		h   Ham
		is  string
		yol string
		err error
	}{
		{"düğmeye basılır", dugme, IsBas, YontemBas, nil},
		{"kapalı düğme", degis(dugme, func(h *Ham) { h.Etkin = false }), IsBas, "", ErrKapali},
		{"kalıpsız düğme fareye düşer", degis(dugme, func(h *Ham) { h.Basilir = false }), IsBas, YontemFare, nil},
		{"kalıpsız ve görünmeyen", degis(dugme, func(h *Ham) { h.Basilir, h.EkranDisi = false, true }), IsBas, "", ErrIslemYok},
		{"liste ögesi seçilir", Ham{Tur: TurListeOgesi, Ad: "x", Etkin: true, Secilir: true}, IsBas, YontemSec, nil},
		{"kapalı ağaç dalı açılır", Ham{Tur: TurAgacOgesi, Ad: "x", Etkin: true, Acilir: true}, IsBas, YontemAc, nil},
		{"açık ağaç dalı kapanır", Ham{Tur: TurAgacOgesi, Ad: "x", Etkin: true, Acilir: true, AcilirDurumu: AcilirAcik}, IsBas, YontemKapat, nil},
		{"alana değer yazılır", alan, IsYaz, YontemDeger, nil},
		{"salt okunur alan", degis(alan, func(h *Ham) { h.SaltOkunur = true }), IsYaz, "", ErrIslemYok},
		{"değersiz alan klavyeye düşer", degis(alan, func(h *Ham) { h.Degerli = false }), IsYaz, YontemKlavye, nil},
		{"belge klavyeyle", Ham{Tur: TurBelge, Ad: "b", Etkin: true, Odaklanir: true, Degerli: true, SaltOkunur: true}, IsYaz, YontemKlavye, nil},
		{"parola alanına yazılmaz", degis(alan, func(h *Ham) { h.Parola = true }), IsYaz, "", ErrParola},
		{"düğmeye yazılmaz", dugme, IsYaz, "", ErrIslemYok},
		{"işaretli kutu yeniden işaretlenmez", onay, IsIsaretle, YontemGerekmez, nil},
		{"işaret kaldırılır", onay, IsKaldir, YontemIsaret, nil},
		{"seçenek işaretlenir", Ham{Tur: TurSecenek, Ad: "x", Etkin: true, Secilir: true}, IsIsaretle, YontemSec, nil},
		{"yaprak açılmaz", Ham{Tur: TurAgacOgesi, Ad: "x", Etkin: true, Acilir: true, AcilirDurumu: AcilirYaprak}, IsAc, "", ErrIslemYok},
		{"zaten açık", Ham{Tur: TurAcilirKutu, Ad: "x", Etkin: true, Acilir: true, AcilirDurumu: AcilirAcik}, IsAc, YontemGerekmez, nil},
		{"odaktaki öge", degis(alan, func(h *Ham) { h.Odakta = true }), IsOdak, YontemGerekmez, nil},
	} {
		yol, err := Planla(s.h, Is{Is: s.is, Tur: s.h.Tur, Ad: s.h.Ad})
		if yol != s.yol || !errors.Is(err, s.err) {
			t.Errorf("%s: %q %v; beklenen %q %v", s.ad, yol, err, s.yol, s.err)
		}
	}
	if _, err := Planla(dugme, Is{Is: IsBas, Tur: TurDugme, Ad: "Sil"}); !errors.Is(err, ErrDegisti) {
		t.Errorf("adı değişen ögeye basıldı: %v", err)
	}
	if _, err := Planla(alan, Is{Is: IsYaz, Tur: TurAlan, Ad: "Ad", Parola: true}); !errors.Is(err, ErrParola) {
		t.Errorf("parola altındaki alana yazıldı: %v", err)
	}
	if _, err := Planla(dugme, Is{Is: "uçur", Tur: TurDugme, Ad: "Kaydet"}); err == nil {
		t.Error("bilinmeyen iş kabul edildi")
	}
}

func TestDegerOkunur(t *testing.T) {
	for _, s := range []struct {
		h Ham
		b bool
	}{
		{Ham{Tur: TurAlan, Degerli: true}, true},
		{Ham{Tur: TurAlan, Degerli: true, Parola: true}, false},
		{Ham{Tur: TurAcilirKutu, Degerli: true}, true},
		{Ham{Tur: TurAlan}, false},
		{Ham{Tur: TurBaglanti, Degerli: true}, false},
	} {
		if DegerOkunur(s.h) != s.b {
			t.Errorf("%+v: beklenen %v", s.h, s.b)
		}
	}
}

func TestListelenirVeIslemler(t *testing.T) {
	for _, s := range []struct {
		ad  string
		h   Ham
		dis bool
		b   bool
	}{
		{"düğme", Ham{Tur: TurDugme, Bolge: kutu(), Basilir: true}, false, true},
		{"ekran dışı", Ham{Tur: TurDugme, Ad: "a", Bolge: kutu(), Basilir: true, EkranDisi: true}, false, false},
		{"ekran dışı istendi", Ham{Tur: TurDugme, Ad: "a", Bolge: kutu(), Basilir: true, EkranDisi: true}, true, true},
		{"adsız bölme", Ham{Tur: TurBolme, Bolge: kutu()}, false, false},
		{"adlı bölme", Ham{Tur: TurBolme, Ad: "İçerik", Bolge: kutu()}, false, false},
		{"basılan grup", Ham{Tur: TurGrup, Ad: "Kart", Bolge: kutu(), Basilir: true}, false, true},
		{"metin", Ham{Tur: TurMetin, Ad: "Toplam 5", Bolge: kutu()}, false, true},
		{"boş metin", Ham{Tur: TurMetin, Ad: " ", Bolge: kutu()}, false, false},
		{"kaydırma çubuğu", Ham{Tur: TurKaydirma, Ad: "Dikey", Bolge: kutu(), Basilir: true}, false, false},
	} {
		if Listelenir(s.h, s.dis) != s.b {
			t.Errorf("%s: beklenen %v", s.ad, s.b)
		}
	}
	if l := Islemler(Ham{Tur: TurAlan, Etkin: true, Degerli: true, Parola: true, Odaklanir: true}); len(l) != 0 {
		t.Errorf("parola alanında iş önerildi: %v", l)
	}
	if l := Islemler(Ham{Tur: TurAcilirKutu, Etkin: true, Degerli: true, Acilir: true, Odaklanir: true}); strings.Join(l, ",") != "bas,yaz" {
		t.Errorf("açılır kutu: %v", l)
	}
}

func TestBul(t *testing.T) {
	l := []Ham{
		{Anahtar: "1", Tur: TurMetin, Ad: "Kaydet", Bolge: kutu(), Etkin: true},
		{Anahtar: "2", Tur: TurDugme, Ad: "&Kaydet", Bolge: kutu(), Etkin: true, Basilir: true},
		{Anahtar: "3", Tur: TurMenuOgesi, Ad: "FARKLI KAYDET…", Bolge: kutu(), Etkin: true, Basilir: true},
		{Anahtar: "4", Tur: TurDugme, Ad: "İptal", Bolge: kutu(), Etkin: true, Basilir: true},
		{Anahtar: "5", Tur: TurDugme, Ad: "Gönder (Ctrl+Enter)", Bolge: kutu(), Etkin: true, Basilir: true},
		{Anahtar: "6", Tur: TurAlan, Otomasyon: "txtAra", Bolge: kutu(), Etkin: true, Degerli: true},
		{Anahtar: "7", Tur: TurDugme, Ad: "Tamam", Bolge: kutu(), Basilir: true},
	}
	for _, s := range []struct{ ad, rol, b string }{
		{"kaydet", "", "2"}, {"Farklı Kaydet", "", "3"}, {"iptal", "düğme", "4"}, {"IPTAL", "", "4"}, {"gönder", "", "5"},
		{"txtara", "", "6"}, {"Kaydet", "metin", "1"}, {"Tamam", "", "7"}, {"yok", "", ""}, {"", "", ""}, {"iptal", "alan", ""},
	} {
		var b []string
		for _, h := range Bul(l, s.ad, s.rol) {
			b = append(b, h.Anahtar)
		}
		if strings.Join(b, ",") != s.b {
			t.Errorf("%q %q: %v, beklenen %s", s.ad, s.rol, b, s.b)
		}
	}
}

func TestRiskli(t *testing.T) {
	for ad, b := range map[string]bool{
		"Gönder": true, "GÖNDER (Ctrl+Enter)": true, "Send": true, "&Sil": true, "Satın al": true, "Öde": true, "Yayınla": true, "Delete": true,
		"Kaydet": false, "Gönderilmiş Öğeler": false, "Silinmiş Öğeler": false, "Ödemeler": false, "Paylaşılanlar": false, "Sonraki": false, "": false,
		"Öde 1.250 TL": true, "Sil 3 öge": true, "Pay $49": true, "Send message": true, "Gönder \u202a(Ctrl-Enter)\u202c": true, "Sil\tDel": true,
		"Onayla ve öde": true, "Şimdi satın al": true, "Kaldır": true, "Format": true, "Filtreyi kaldır": false, "Format Painter": false, "Reset zoom": false,
		"Submit": true, "Submit order": true, "Onayla": true, "ONAYLA": true, "İşlemi onayla": true, "Onaylıyorum": true, "Confirm": true, "Confirm payment": true, "Approve": true,
		"Kabul et": true, "Tümünü kabul et": true, "Accept": true, "Accept all": true, "İmzala": true, "E-imzala": true, "Sign": true, "Sign document": true,
		"Abone ol": true, "Subscribe": true, "Remove": true, "Purchase": true,
		"Onaylananlar": false, "Onay geçmişi": false, "Submitted": false, "Confirmation": false, "Kabul": false, "Sign in": false, "Sign out": false, "Remove filter": false,
		"Abonelikler": false, "Subscriptions": false, "Purchase history": false, "İmzalar": false, "Tamam": false, "OK": false,
		"Payment": false, "Posta": false, "Silme geçmişi": false,
	} {
		if v, _ := Riskli(Ham{Ad: ad}); v != b {
			t.Errorf("%q: %v", ad, v)
		}
	}
	for kimlik, b := range map[string]bool{"send": true, "btnSendMail": true, "send_button": true, "SendButton": true, "btnKaydet": false, "btnSubmit": true, "confirmButton": true, "resend": false, "": false} {
		if v, _ := Riskli(Ham{Otomasyon: kimlik}); v != b {
			t.Errorf("kimlik %q: %v", kimlik, v)
		}
	}
	if v, _ := Riskli(Ham{Ad: "Kapat", Otomasyon: "send"}); v {
		t.Error("adı olan ögede kimliğe bakılmaz")
	}
	uzun := "Send us your feedback about the new release"
	if v, _ := Riskli(Ham{Tur: TurListeOgesi, Ad: uzun}); v {
		t.Error("uzun liste satırı içeriktir")
	}
	if v, _ := Riskli(Ham{Tur: TurDugme, Ad: uzun}); !v {
		t.Error("düğmenin uzun adı da denetlenir")
	}
	for is, b := range map[string]bool{IsBas: true, IsAc: true, IsKapat: true, IsIsaretle: true, IsKaldir: true, IsYaz: false, IsOdak: false, IsGor: false} {
		if RiskliIs(is) != b {
			t.Errorf("%s", is)
		}
	}
}

func TestAdUyarVeAdTam(t *testing.T) {
	for _, d := range []struct {
		h         Ham
		ad        string
		uyar, tam bool
	}{
		{Ham{Ad: "Öde 1.250 TL"}, "öde", true, false}, {Ham{Ad: "Öde 1.250 TL"}, "Öde 1.250 TL", true, true},
		{Ham{Ad: "Gönder (Ctrl+Enter)"}, "Gönder", true, true}, {Ham{Ad: "Gönder"}, "Gön", false, false}, {Ham{Ad: "Gönder"}, "", false, false},
		{Ham{Otomasyon: "send"}, "send", true, true}, {Ham{Ad: "Kapat", Otomasyon: "send"}, "send", false, false},
	} {
		if u, m := AdUyar(d.h, d.ad), AdTam(d.h, d.ad); u != d.uyar || m != d.tam {
			t.Errorf("%+v %q: %v %v", d.h, d.ad, u, m)
		}
	}
}

func TestKirpVeKatla(t *testing.T) {
	if Kirp("çğıöşü", 4) != "çğı…" || Kirp("abc", 4) != "abc" {
		t.Error("Kirp")
	}
	if Katla("  Işık\u00a0 AÇ… ") != "işik aç" {
		t.Errorf("Katla: %q", Katla("  Işık\u00a0 AÇ… "))
	}
	if k := Katla("Gönder \u202a(Ctrl-Enter)\u202c"); k != "gönder (ctrl-enter)" {
		t.Errorf("yön işareti: %q", k)
	}
}

// WinForms dugmesine Invoke yapilmaz: actigi kutu kapanana dek program okunamaz.
func TestPlanlaWinForms(t *testing.T) {
	gorunen := protokol.Dikdortgen{Sol: 1, Ust: 1, Genislik: 9, Yukseklik: 9}
	for _, d := range []struct {
		h      Ham
		yontem string
	}{
		{Ham{Basilir: true, Bolge: gorunen}, YontemBas},
		{Ham{Basilir: true, Bolge: gorunen, WinForms: true, Tiklanir: true}, YontemIleti},
		{Ham{Basilir: true, Bolge: gorunen, WinForms: true}, YontemFare},
		{Ham{Basilir: true, WinForms: true}, YontemBas}, // kapali menunun ogesi: yeri yok
		{Ham{Isaretli: true, Bolge: gorunen, WinForms: true, Tiklanir: true}, YontemIsaret},
	} {
		d.h.Tur, d.h.Etkin = TurDugme, true
		if y, err := Planla(d.h, Is{Is: IsBas, Tur: TurDugme}); y != d.yontem || err != nil {
			t.Errorf("%+v: %q %v", d.h, y, err)
		}
	}
}
