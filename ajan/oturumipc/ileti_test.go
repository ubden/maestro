package oturumipc

import (
	"bytes"
	"encoding/json"
	"errors"
	"io"
	"reflect"
	"strings"
	"testing"
	"time"

	"github.com/ubden/maestro/protokol"
)

func TestIletiGidisDonus(t *testing.T) {
	var tampon bytes.Buffer
	y := YeniYazici(&tampon)
	iletiler := []Ileti{
		{T: TMerhaba, Surum: "0.3.0", PID: 42, Oturum: 1, Kullanici: "deniz", Claude: true},
		{T: THosgeldin, Surum: "0.3.0"},
		{T: TGorev, Gorev: "y1", Tur: protokol.TurKabuk, Arg: json.RawMessage(`{"komut":"echo ü"}`), ZamanAsimiSn: 630},
		{T: TCikti, Gorev: "y1", Akis: protokol.AkisOut, Veri: "satır\n\"tırnak\""},
		{T: TBitti, Gorev: "y1", Kod: 3},
		{T: TBitti, Gorev: "y2", Kod: -1, Hata: protokol.HataIptal, Sonuc: json.RawMessage(`{"oturum":"o"}`)},
		{T: TIptal, Gorev: "y1"},
		{T: TDurum, Durum: &Durum{Surum: "s", PID: 7, Bagli: true, AjanID: "aj_1", Ad: "Ana PC", Baslangic: time.Date(2026, 1, 1, 0, 0, 0, 0, time.UTC),
			Kod:       &KodDurumu{Islem: protokol.IslemDurdur, Bitis: time.Date(2026, 1, 1, 0, 10, 0, 0, time.UTC)},
			Oturumlar: []OturumDurumu{{OturumOzeti: protokol.OturumOzeti{Kimlik: 1, Kullanici: "deniz", Yardimci: true}, YardimciPID: 9}}}},
		{T: TKapan, Neden: "surum_farkli"},
		{T: TGunluk, Veri: "bir satır"},
		// Asama 7.5: masa durumu ve servisin masa ayari.
		{T: TMasaDurum, Masa: &protokol.MasaBilgisi{Acik: true, Dinleme: true, Mikrofon: true, Durum: protokol.MasaDurumDinliyor}},
		{T: TDurum, Durum: &Durum{Surum: "s", MasaKapali: true, Oturumlar: []OturumDurumu{}}},
	}
	for _, m := range iletiler {
		if err := y.Yaz(m); err != nil {
			t.Fatal(err)
		}
	}
	// Her ileti tek satirdir.
	if n := strings.Count(tampon.String(), "\n"); n != len(iletiler) {
		t.Fatalf("satir sayisi %d, beklenen %d", n, len(iletiler))
	}
	o := YeniOkuyucu(&tampon)
	for i, beklenen := range iletiler {
		var m Ileti
		if err := o.Oku(&m); err != nil {
			t.Fatalf("%d. ileti okunamadi: %v", i, err)
		}
		if !reflect.DeepEqual(m, beklenen) {
			t.Fatalf("%d. ileti farkli:\n gelen    %#v\n beklenen %#v", i, m, beklenen)
		}
	}
	var son Ileti
	if err := o.Oku(&son); !errors.Is(err, io.EOF) {
		t.Fatalf("akis sonunda EOF beklenirdi: %v", err)
	}
	// Kod 0 yazilmaz, okununca 0'dir.
	ham, _ := json.Marshal(Ileti{T: TBitti, Gorev: "y"})
	if string(ham) != `{"t":"bitti","gorev":"y"}` {
		t.Fatalf("bitti bicimi: %s", ham)
	}
}

func TestOkuyucuBozukVeBosSatirlariAtlar(t *testing.T) {
	o := YeniOkuyucu(strings.NewReader("\n bozuk \n{\"t\":\"iptal\",\"gorev\":\"y5\"}\n"))
	var m Ileti
	if err := o.Oku(&m); err != nil || m.T != TIptal || m.Gorev != "y5" {
		t.Fatalf("bozuk satir atlanmali: %#v %v", m, err)
	}
}

func TestSatirSiniri(t *testing.T) {
	buyuk := strings.Repeat("a", EnBuyukSatir+10)
	if err := YeniYazici(io.Discard).Yaz(Ileti{T: TCikti, Veri: buyuk}); err == nil {
		t.Fatal("sinirdan buyuk satir yazilmamali")
	}
	o := YeniOkuyucu(strings.NewReader(`{"t":"cikti","veri":"` + buyuk + `"}` + "\n"))
	var m Ileti
	if err := o.Oku(&m); !errors.Is(err, ErrSatirBuyuk) {
		t.Fatalf("buyuk satir ErrSatirBuyuk vermeli: %v", err)
	}
	// Sinira yakin ama altinda olan satir gecer.
	orta := strings.Repeat("b", 2<<20)
	var tampon bytes.Buffer
	if err := YeniYazici(&tampon).Yaz(Ileti{T: TCikti, Veri: orta}); err != nil {
		t.Fatal(err)
	}
	if err := YeniOkuyucu(&tampon).Oku(&m); err != nil || len(m.Veri) != len(orta) {
		t.Fatalf("2 MiB satir okunmali: %v %d", err, len(m.Veri))
	}
}

func TestIstekYanitBicimi(t *testing.T) {
	ham, _ := json.Marshal(Istek{Komut: KomutDurdur, Kod: "ABCD-EFGH"})
	if string(ham) != `{"komut":"durdur","kod":"ABCD-EFGH"}` {
		t.Fatalf("istek: %s", ham)
	}
	ham, _ = json.Marshal(Yanit{Hata: HataKodGecersiz, Ileti: "x"})
	if string(ham) != `{"tamam":false,"hata":"kod_gecersiz","ileti":"x"}` {
		t.Fatalf("yanit: %s", ham)
	}
}

// TestMasaDurumBicimi (Asama 7.5): masa_durum satiri; masa_kapali yalniz
// kapaliyken yazilir (eski parca alani tanimaz, yok sayar).
func TestMasaDurumBicimi(t *testing.T) {
	ham, _ := json.Marshal(Ileti{T: TMasaDurum, Masa: &protokol.MasaBilgisi{Acik: true, Pencere: true}})
	if string(ham) != `{"t":"masa_durum","masa":{"acik":true,"dinleme":false,"pencere":true,"mikrofon":false}}` {
		t.Fatalf("masa_durum: %s", ham)
	}
	ham, _ = json.Marshal(Durum{Surum: "s"})
	if strings.Contains(string(ham), "masa_kapali") {
		t.Fatalf("acik masa yazilmamali: %s", ham)
	}
}
