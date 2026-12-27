package komut

import (
	"io"
	"reflect"
	"strings"
	"testing"

	"github.com/ubden/maestro/protokol"
)

func ns(n int) *int { return &n }

func TestAdimCoz(t *testing.T) {
	stdin := func() (string, error) { return "girdiden", nil }
	for satir, bek := range map[string]protokol.Adim{
		`odakla notepad`:            {Is: protokol.AdimOdakla, Pencere: &protokol.PencereSecici{Surec: "notepad"}},
		`odakla "Not Defteri"`:      {Is: protokol.AdimOdakla, Pencere: &protokol.PencereSecici{Baslik: "Not Defteri"}},
		`odakla 0x1a2b`:             {Is: protokol.AdimOdakla, Pencere: &protokol.PencereSecici{Tutamac: "0x1a2b"}},
		`bas #4012`:                 {Is: protokol.AdimBas, Oge: 4012},
		`bas #4012 "Gönder"`:        {Is: protokol.AdimBas, Oge: 4012, Ad: "Gönder"},
		`bas "Farklı Kaydet..."`:    {Is: protokol.AdimBas, Ad: "Farklı Kaydet..."},
		`bas onay kutusu "Kaydet"`:  {Is: protokol.AdimBas, Ad: "Kaydet", Rol: "onay kutusu"},
		`bas Farklı Kaydet`:         {Is: protokol.AdimBas, Ad: "Farklı Kaydet"},
		`yaz "a \"b\" C:\Yeni\\n"`:  {Is: protokol.AdimYaz, Metin: `a "b" C:\Yeni\n`},
		`yaz "Dosya adı" "not.txt"`: {Is: protokol.AdimYaz, Ad: "Dosya adı", Metin: "not.txt"},
		`yaz #7 -`:                  {Is: protokol.AdimYaz, Oge: 7, Metin: "girdiden"},
		`yaz #7 ""`:                 {Is: protokol.AdimYaz, Oge: 7},
		`tus ctrl+s`:                {Is: protokol.AdimTus, Tuslar: []string{"ctrl+s"}},
		`tus tab 3`:                 {Is: protokol.AdimTus, Tuslar: []string{"tab"}, Tekrar: 3},
		`tus 3`:                     {Is: protokol.AdimTus, Tuslar: []string{"3"}},
		`tıkla -1500 20 sag`:        {Is: protokol.AdimTikla, X: ns(-1500), Y: ns(20), Tik: "sag"},
		`kaydir -5`:                 {Is: protokol.AdimKaydir, Dikey: -5},
		`bekle durul`:               {Is: protokol.AdimBekle, Kosul: protokol.BekleDurul},
		`bekle durul 4s`:            {Is: protokol.AdimBekle, Kosul: protokol.BekleDurul, Ms: 4000},
		`bekle durul 4`:             {Is: protokol.AdimBekle, Kosul: protokol.BekleDurul, Ms: 4000},
		`bekle 3`:                   {Is: protokol.AdimBekle, Kosul: protokol.BekleSure, Ms: 3000},
		`bekle 500ms`:               {Is: protokol.AdimBekle, Kosul: protokol.BekleSure, Ms: 500},
		`bekle var "Tamam" 10s`:     {Is: protokol.AdimBekle, Kosul: protokol.BekleVar, Ad: "Tamam", Ms: 10000},
		`bekle yok Yükleniyor`:      {Is: protokol.AdimBekle, Kosul: protokol.BekleYok, Ad: "Yükleniyor"},
	} {
		a, err := adimCoz(satir, stdin)
		if err != nil || !reflect.DeepEqual(a, bek) {
			t.Errorf("%s: %+v (%v), beklenen %+v", satir, a, err, bek)
		}
	}
	for _, satir := range []string{``, `uc`, `"bas" x`, `bas`, `bas #x`, `bas #4 Kaydet`, `bas "a" "b"`, `yaz metin`, `yaz`, `yaz "a`, `tikla 5`, `tikla a b`, `kaydir`, `bekle`, `bekle 500`, `bekle -3`,
		`bekle var`, `bekle durul x`, `odakla`, `odakla a b`, `tus`} {
		if a, err := adimCoz(satir, stdin); err == nil {
			t.Errorf("%q kabul edilmemeli: %+v", satir, a)
		}
	}
}

func TestAdimlarCoz(t *testing.T) {
	fs, _ := girdiBayraklari("adim", io.Discard)
	ajan, a, ekran, err := adimlarCoz(fs, []string{"Ana PC", "--surec", "notepad", `yaz #1 -`, `tikla -5 3`, "--ogeler", "--ekran", "x.png"}, false, strings.NewReader("gizli\r\n"))
	if err != nil || ajan != "Ana PC" || a.Surec != "notepad" || len(a.Adimlar) != 2 || a.Adimlar[0].Metin != "gizli" || !a.Ogeler || ekran != "x.png" || a.Onayli {
		t.Fatalf("%q %+v %q %v", ajan, a, ekran, err)
	}
	for _, l := range [][]string{{"Ana PC"}, {"Ana PC", `yaz #1 -`, `yaz #2 -`}, append([]string{"Ana PC"}, make([]string, protokol.EnCokAdim+1)...)} {
		fs, _ := girdiBayraklari("adim", io.Discard)
		if _, _, _, err := adimlarCoz(fs, l, false, strings.NewReader("x")); kodu(err) != CikisKullanim {
			t.Errorf("%v: %v", l, err)
		}
	}
	fs, _ = girdiBayraklari("adim-onayli", io.Discard)
	if _, a, _, err := adimlarCoz(fs, []string{"Ana PC", `bas "Gönder"`}, true, nil); err != nil || !a.Onayli {
		t.Fatal("onaylı işareti")
	}
}
