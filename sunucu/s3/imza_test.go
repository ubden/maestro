package s3

import (
	"net/url"
	"strings"
	"testing"
	"time"
)

// Asagidaki degerler AWS'nin yayimladigi imza sinama takimindan alindi:
// https://github.com/awslabs/aws-c-auth/tree/main/tests/aws-signing-test-suite/v4
// (her klasorde context.json, request.txt, query-canonical-request.txt,
// query-string-to-sign.txt ve query-signature.txt). Takimin ortak baglami:
// erisim AKIDEXAMPLE, gizli wJalrXUtnFEMI/K7MDENG+bPxRfiCYEXAMPLEKEY, bolge
// us-east-1, servis "service", zaman 2015-08-30T12:36:00Z, sure 3600 sn,
// govde imzalanmaz (bos govde ozeti). Degerler elle uretilmedi, oldugu gibi kopyalandi.
var awsTakimi = []struct {
	ad     string
	yontem string
	yol    string // request.txt'deki (kodu cozulmus) yol
	sorgu  map[string]string
	oturum string
	kanon  string // query-canonical-request.txt'nin 2. ve 3. satiri
	imza   string // query-signature.txt
}{
	{"get-vanilla", "GET", "/", nil, "",
		"/\nX-Amz-Algorithm=AWS4-HMAC-SHA256&X-Amz-Credential=AKIDEXAMPLE%2F20150830%2Fus-east-1%2Fservice%2Faws4_request&X-Amz-Date=20150830T123600Z&X-Amz-Expires=3600&X-Amz-SignedHeaders=host",
		"e93c787ed7f371d5c6b165c1b38ede9550f4dce4144713e844b25b7192d3865d"},
	{"get-unreserved", "GET", "/-._~0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz", nil, "",
		"/-._~0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz\nX-Amz-Algorithm=AWS4-HMAC-SHA256&X-Amz-Credential=AKIDEXAMPLE%2F20150830%2Fus-east-1%2Fservice%2Faws4_request&X-Amz-Date=20150830T123600Z&X-Amz-Expires=3600&X-Amz-SignedHeaders=host",
		"95968482db1b9e0fadef6efc1bd24689f77c77d9ef56919c96a28cc92e0d6005"},
	{"get-utf8", "GET", "/ሴ", nil, "",
		"/%E1%88%B4\nX-Amz-Algorithm=AWS4-HMAC-SHA256&X-Amz-Credential=AKIDEXAMPLE%2F20150830%2Fus-east-1%2Fservice%2Faws4_request&X-Amz-Date=20150830T123600Z&X-Amz-Expires=3600&X-Amz-SignedHeaders=host",
		"10eae3f14a260bd3911cc6d008d3c576d143b05b62f09782a7a4b37f52178e44"},
	{"get-space-unnormalized", "GET", "/example space/", nil, "",
		"/example%20space/\nX-Amz-Algorithm=AWS4-HMAC-SHA256&X-Amz-Credential=AKIDEXAMPLE%2F20150830%2Fus-east-1%2Fservice%2Faws4_request&X-Amz-Date=20150830T123600Z&X-Amz-Expires=3600&X-Amz-SignedHeaders=host",
		"7a1f416954786484c9824d93c1f26ef64acb9b1b6c9154d08c9f07d0e394abf6"},
	{"get-slashes-unnormalized", "GET", "//example//", nil, "",
		"//example//\nX-Amz-Algorithm=AWS4-HMAC-SHA256&X-Amz-Credential=AKIDEXAMPLE%2F20150830%2Fus-east-1%2Fservice%2Faws4_request&X-Amz-Date=20150830T123600Z&X-Amz-Expires=3600&X-Amz-SignedHeaders=host",
		"822a5a9ba28072c5ab2bb4a6307d0c88276d40e49fec6b724c03fb4d4ba60fc2"},
	{"get-vanilla-query-order-key-case", "GET", "/", map[string]string{"Param2": "value2", "Param1": "value1"}, "",
		"/\nParam1=value1&Param2=value2&X-Amz-Algorithm=AWS4-HMAC-SHA256&X-Amz-Credential=AKIDEXAMPLE%2F20150830%2Fus-east-1%2Fservice%2Faws4_request&X-Amz-Date=20150830T123600Z&X-Amz-Expires=3600&X-Amz-SignedHeaders=host",
		"86012e2c9ad4d77369f5d81c11f75158aae4f895a085212cc6d3f923d300bed5"},
	{"get-vanilla-query-order-encoded", "GET", "/", map[string]string{"Param-3": "Value3", "Param": "Value2", "ሴ": "Value1"}, "",
		"/\n%E1%88%B4=Value1&Param=Value2&Param-3=Value3&X-Amz-Algorithm=AWS4-HMAC-SHA256&X-Amz-Credential=AKIDEXAMPLE%2F20150830%2Fus-east-1%2Fservice%2Faws4_request&X-Amz-Date=20150830T123600Z&X-Amz-Expires=3600&X-Amz-SignedHeaders=host",
		"c5f1848ceec943ac2ca68ee720460c23aaae30a2300586597ada94c4a65e4787"},
	{"get-vanilla-utf8-query", "GET", "/", map[string]string{"ሴ": "bar"}, "",
		"/\n%E1%88%B4=bar&X-Amz-Algorithm=AWS4-HMAC-SHA256&X-Amz-Credential=AKIDEXAMPLE%2F20150830%2Fus-east-1%2Fservice%2Faws4_request&X-Amz-Date=20150830T123600Z&X-Amz-Expires=3600&X-Amz-SignedHeaders=host",
		"0bdd809b1519ac4f0c1dc3540e2cc46bd0c7f778eda408b2ebf3b913d21ff600"},
	{"get-vanilla-empty-query-key", "GET", "/", map[string]string{"Param1": "value1"}, "",
		"/\nParam1=value1&X-Amz-Algorithm=AWS4-HMAC-SHA256&X-Amz-Credential=AKIDEXAMPLE%2F20150830%2Fus-east-1%2Fservice%2Faws4_request&X-Amz-Date=20150830T123600Z&X-Amz-Expires=3600&X-Amz-SignedHeaders=host",
		"49096700cbbaa5753443850f40df10f904fc2fdb544dc9512203cc77c471a9de"},
	{"get-vanilla-query-unreserved", "GET", "/", map[string]string{"-._~0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz": "-._~0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"}, "",
		"/\n-._~0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz=-._~0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz&X-Amz-Algorithm=AWS4-HMAC-SHA256&X-Amz-Credential=AKIDEXAMPLE%2F20150830%2Fus-east-1%2Fservice%2Faws4_request&X-Amz-Date=20150830T123600Z&X-Amz-Expires=3600&X-Amz-SignedHeaders=host",
		"8e76a88a7433637b12778d5592799b29ad21ecd6cf6325051c21d86f0acda2bf"},
	{"get-vanilla-with-session-token", "GET", "/", nil, "6e86291e8372ff2a2260956d9b8aae1d763fbf315fa00fa31553b73ebf194267",
		"/\nX-Amz-Algorithm=AWS4-HMAC-SHA256&X-Amz-Credential=AKIDEXAMPLE%2F20150830%2Fus-east-1%2Fservice%2Faws4_request&X-Amz-Date=20150830T123600Z&X-Amz-Expires=3600&X-Amz-Security-Token=6e86291e8372ff2a2260956d9b8aae1d763fbf315fa00fa31553b73ebf194267&X-Amz-SignedHeaders=host",
		"7ff2b50b376cb4d151970630573d6291dc128cc5c2a12ffb237f73cc53f67b6c"},
	{"post-vanilla", "POST", "/", nil, "",
		"/\nX-Amz-Algorithm=AWS4-HMAC-SHA256&X-Amz-Credential=AKIDEXAMPLE%2F20150830%2Fus-east-1%2Fservice%2Faws4_request&X-Amz-Date=20150830T123600Z&X-Amz-Expires=3600&X-Amz-SignedHeaders=host",
		"2ce6e6d2e0cf2f9d1b55fafec88cd20574c31dc2e7631979f71ba2310083e95b"},
}

func takimImzasi(yontem, yol string, sorgu map[string]string, oturum string) *Imza {
	return &Imza{
		Yontem: yontem, Host: "example.amazonaws.com", Yol: yol, Sorgu: sorgu,
		Kimlik: Kimlik{Erisim: "AKIDEXAMPLE", Gizli: "wJalrXUtnFEMI/K7MDENG+bPxRfiCYEXAMPLEKEY", Oturum: oturum},
		Bolge:  "us-east-1", Servis: "service", YukOzeti: BosYukOzeti,
		Zaman: time.Date(2015, 8, 30, 12, 36, 0, 0, time.UTC), Sure: time.Hour,
	}
}

func TestAWSImzaTakimi(t *testing.T) {
	for _, d := range awsTakimi {
		t.Run(d.ad, func(t *testing.T) {
			p := takimImzasi(d.yontem, d.yol, d.sorgu, d.oturum)
			beklenenKanon := d.yontem + "\n" + d.kanon + "\nhost:example.amazonaws.com\n\nhost\n" + BosYukOzeti
			if got := p.KanonikIstek(); got != beklenenKanon {
				t.Fatalf("kanonik istek farkli:\n%s\n--- beklenen ---\n%s", got, beklenenKanon)
			}
			if got := p.Imzala(); got != d.imza {
				t.Fatalf("imza %s, beklenen %s", got, d.imza)
			}
		})
	}
}

func TestAWSImzalanacakMetin(t *testing.T) {
	// get-vanilla/query-string-to-sign.txt
	p := takimImzasi("GET", "/", nil, "")
	beklenen := "AWS4-HMAC-SHA256\n20150830T123600Z\n20150830/us-east-1/service/aws4_request\nbb7705b4aa3cb8e8f5e1e0b3d4c0b64030797a313c8ceee43e33117cc43eadc5"
	if got := p.ImzalanacakMetin(); got != beklenen {
		t.Fatalf("imzalanacak metin farkli:\n%s\n--- beklenen ---\n%s", got, beklenen)
	}
}

func TestAdresImzaylaAyni(t *testing.T) {
	// get-vanilla/query-signed-request.txt'deki degistirgenler (sirasi farkli
	// olabilir) uretilen adreste de bulunmali.
	p := takimImzasi("GET", "/", nil, "")
	u, err := url.Parse(p.Adres("https"))
	if err != nil {
		t.Fatal(err)
	}
	beklenen := map[string]string{
		"X-Amz-Algorithm":     "AWS4-HMAC-SHA256",
		"X-Amz-Credential":    "AKIDEXAMPLE/20150830/us-east-1/service/aws4_request",
		"X-Amz-Date":          "20150830T123600Z",
		"X-Amz-SignedHeaders": "host",
		"X-Amz-Expires":       "3600",
		"X-Amz-Signature":     "e93c787ed7f371d5c6b165c1b38ede9550f4dce4144713e844b25b7192d3865d",
	}
	q := u.Query()
	for k, v := range beklenen {
		if q.Get(k) != v {
			t.Errorf("%s = %q, beklenen %q", k, q.Get(k), v)
		}
	}
	if u.Host != "example.amazonaws.com" || u.Path != "/" {
		t.Fatalf("adres yanlis: %s", u)
	}
}

func TestUriKodla(t *testing.T) {
	denemeler := []struct {
		girdi   string
		koru    bool
		beklene string
	}{
		{"a b", false, "a%20b"},
		{"a+b", false, "a%2Bb"},
		{"a/b", false, "a%2Fb"},
		{"a/b", true, "a/b"},
		{"ışık ğüşöç İ.pdf", true, "%C4%B1%C5%9F%C4%B1k%20%C4%9F%C3%BC%C5%9F%C3%B6%C3%A7%20%C4%B0.pdf"},
		{"(1)!*'", true, "%281%29%21%2A%27"},
		{"-._~", false, "-._~"},
		{"", false, ""},
	}
	for _, d := range denemeler {
		if got := UriKodla(d.girdi, d.koru); got != d.beklene {
			t.Errorf("UriKodla(%q,%v) = %q, beklenen %q", d.girdi, d.koru, got, d.beklene)
		}
	}
}

func TestS3SureSiniri(t *testing.T) {
	p := takimImzasi("GET", "/", nil, "")
	p.Sure = 30 * 24 * time.Hour
	if !strings.Contains(p.Adres("https"), "X-Amz-Expires=604800") {
		t.Fatal("sure 7 gunle sinirlanmali")
	}
	p.Sure = 0
	if !strings.Contains(p.Adres("https"), "X-Amz-Expires=1&") {
		t.Fatal("sure en az 1 sn olmali")
	}
	// S3 imzasi govde ozeti yerine UNSIGNED-PAYLOAD kullanir.
	p.YukOzeti = ImzasizYuk
	if !strings.HasSuffix(p.KanonikIstek(), "\nUNSIGNED-PAYLOAD") {
		t.Fatal("kanonik istek UNSIGNED-PAYLOAD ile bitmeli")
	}
}
