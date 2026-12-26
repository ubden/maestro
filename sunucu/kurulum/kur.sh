#!/bin/sh
# Maestro ajani kurulum betigi (Linux: x86_64 ve arm64, systemd).
#
# Yeni kurulum:
#   curl -fsSL https://maestro.ornek.com/pwa/ajan/kur.sh | sudo sh -s -- --kod XXXX-XXXX --ad "Ev Pi"
#
# Var olan kurulumu gunceller (kimlik korunur, kod gerekmez):
#   curl -fsSL https://maestro.ornek.com/pwa/ajan/kur.sh | sudo sh
#
# Secenekler: --kod KOD, --ad AD, --kullanici K (gorevlerin calisacagi
# kullanici; varsayilan sudo'yu cagiran), --merkez URL, --masa-yerel U
# (yalniz U'nun sureclerine yerel masa bileti soketi acar; verilmezse
# var olan ayar degismez). Ortam karsiliklari: MAESTRO_KOD, MAESTRO_AD,
# MAESTRO_KULLANICI, MAESTRO_MERKEZ, MAESTRO_MASA_YEREL. Ikili
# /usr/local/bin/maestro-ajan-istemci'ye kurulur, systemd birimi
# maestro-ajan.service yazilir (servis-kur). Betigi sunan merkez kendi adresini
# asagidaki SUNAN_MERKEZ satirina yazar; betik baska yoldan alindiysa --merkez
# gerekir.
#
# GUVEN NOTU (durustce): Bu betik Ed25519 imzasini DOGRULAMAZ (ek arac
# olmadan sh'ta Ed25519 yoktur). Ilk kurulumda guven yalniz merkeze olan TLS
# baglantisina ve bildirimdeki SHA-256 ozetine dayanir: indirilen ikilinin
# boyutu ve ozeti bildirim.json'dakiyle karsilastirilir. Bildirim kurulum
# komutuna verilir; kurulan ajan bundan sonraki her guncellemede imzayi
# kendisi dogrular ve imzasi tutmayan hicbir ikiliyi kurmaz.
set -eu

SUNAN_MERKEZ='@MAESTRO_MERKEZ@'
case "$SUNAN_MERKEZ" in @*) SUNAN_MERKEZ="" ;; esac # doldurulmamis yer tutucu
MERKEZ="${MAESTRO_MERKEZ:-$SUNAN_MERKEZ}"
KOD="${MAESTRO_KOD:-}"
AD="${MAESTRO_AD:-}"
KULLANICI="${MAESTRO_KULLANICI:-}"
MASA_YEREL="${MAESTRO_MASA_YEREL:-}"

hata() {
	echo "maestro kurulum: $*" >&2
	exit 1
}

while [ $# -gt 0 ]; do
	case "$1" in
	--kod)
		[ $# -ge 2 ] || hata "--kod bir değer ister"
		KOD="$2"
		shift 2
		;;
	--ad)
		[ $# -ge 2 ] || hata "--ad bir değer ister"
		AD="$2"
		shift 2
		;;
	--kullanici)
		[ $# -ge 2 ] || hata "--kullanici bir değer ister"
		KULLANICI="$2"
		shift 2
		;;
	--merkez)
		[ $# -ge 2 ] || hata "--merkez bir değer ister"
		MERKEZ="$2"
		shift 2
		;;
	--masa-yerel)
		[ $# -ge 2 ] || hata "--masa-yerel bir kullanıcı adı ister"
		MASA_YEREL="$2"
		shift 2
		;;
	-h | --help)
		echo "Kullanım: curl -fsSL ${MERKEZ:-https://MERKEZ/pwa/ajan}/kur.sh | sudo sh -s -- [--kod KOD] [--ad AD] [--kullanici K] [--merkez URL] [--masa-yerel U]"
		exit 0
		;;
	*)
		hata "bilinmeyen seçenek: $1"
		;;
	esac
done

MERKEZ="${MERKEZ%/}"
[ -n "$MERKEZ" ] || hata "merkez adresi gerekli: --merkez https://maestro.ornek.com/pwa/ajan"
case "$MERKEZ" in
https://*) ;;
*)
	# Duz http yalniz bu cihazin kendisine: konaktan sonra en cok ":port".
	# Port yalniz rakamdir; "http://127.0.0.1:x@baska" baska bir konaga gider.
	KONAK="${MERKEZ#http://}"
	KONAK="${KONAK%%/*}"
	case "$MERKEZ" in
	http://127.0.0.1:* | http://localhost:*) PORT="${KONAK#*:}" ;;
	http://127.0.0.1 | http://127.0.0.1/* | http://localhost | http://localhost/*) PORT=80 ;;
	*) PORT="" ;;
	esac
	case "$PORT" in
	"" | *[!0-9]*) hata "merkez adresi https:// ile başlamalı: $MERKEZ" ;;
	esac
	;;
esac
[ "$(id -u)" = 0 ] || hata "root gerekir: curl -fsSL $MERKEZ/kur.sh | sudo sh -s -- --kod KOD"
[ "$(uname -s)" = Linux ] || hata "bu betik yalnız Linux içindir"
case "$(uname -m)" in
x86_64 | amd64) MIMARI=amd64 ;;
aarch64 | arm64) MIMARI=arm64 ;;
*) hata "bu işlemci mimarisi için ajan yok: $(uname -m) (x86_64 ya da arm64)" ;;
esac
for arac in curl sha256sum awk sed systemctl mktemp; do
	command -v "$arac" >/dev/null 2>&1 || hata "gerekli araç yok: $arac"
done

GECICI="$(mktemp -d)"
trap 'rm -rf "$GECICI"' EXIT INT TERM

echo "Bildirim alınıyor: $MERKEZ/surum/bildirim.json"
curl -fsSL "$MERKEZ/surum/bildirim.json" -o "$GECICI/bildirim.json" || hata "sürüm bildirimi alınamadı"
curl -fsSL "$MERKEZ/surum/bildirim.json.imza" -o "$GECICI/bildirim.json.imza" || hata "bildirimin imzası alınamadı"

# Bildirim tek bicimde yazilir (iki bosluk girintili JSON); bu platformun
# nesnesi '"linux/<mimari>": {' satirindan ilk '}' satirina dek okunur.
PLATFORM="linux/$MIMARI"
SATIRLAR="$(awk -v p="\"$PLATFORM\": {" 'index($0, p) { b = 1; next } b && /}/ { exit } b { print }' "$GECICI/bildirim.json")"
DOSYA="$(printf '%s\n' "$SATIRLAR" | sed -n 's/^ *"ad": *"\([^"]*\)".*/\1/p')"
BOYUT="$(printf '%s\n' "$SATIRLAR" | sed -n 's/^ *"boyut": *\([0-9][0-9]*\).*/\1/p')"
OZET="$(printf '%s\n' "$SATIRLAR" | sed -n 's/^ *"sha256": *"\([0-9a-f]*\)".*/\1/p')"
SURUM="$(sed -n 's/^  "surum": *"\([^"]*\)".*/\1/p' "$GECICI/bildirim.json")"
[ -n "$DOSYA" ] && [ -n "$BOYUT" ] && [ -n "$OZET" ] || hata "bildirimde $PLATFORM için ikili yok"
case "$DOSYA" in
.* | *..* | *[!A-Za-z0-9._-]*) hata "bildirimdeki dosya adı geçersiz: $DOSYA" ;;
esac
[ "${#OZET}" -eq 64 ] || hata "bildirimdeki SHA-256 özeti geçersiz"

echo "Sürüm $SURUM indiriliyor: $DOSYA ($BOYUT bayt)"
IKILI="$GECICI/maestro-ajan-istemci"
curl -fsSL "$MERKEZ/indir/$DOSYA" -o "$IKILI" || hata "ikili indirilemedi"
GERCEK="$(wc -c <"$IKILI" | tr -d ' ')"
[ "$GERCEK" = "$BOYUT" ] || hata "indirilen dosyanın boyutu tutmuyor ($GERCEK / $BOYUT); kurulum yapılmadı"
echo "$OZET  $IKILI" | sha256sum -c - >/dev/null 2>&1 || hata "SHA-256 özeti tutmuyor; kurulum yapılmadı"
echo "SHA-256 özeti bildirimle tutuyor: $OZET"
chmod 0755 "$IKILI"

set -- servis-kur --merkez "$MERKEZ" --bildirim "$GECICI/bildirim.json"
if [ -n "$KOD" ]; then set -- "$@" --kod "$KOD"; fi
if [ -n "$AD" ]; then set -- "$@" --ad "$AD"; fi
if [ -n "$KULLANICI" ]; then set -- "$@" --kullanici "$KULLANICI"; fi
if [ -n "$MASA_YEREL" ]; then set -- "$@" --masa-yerel "$MASA_YEREL"; fi
"$IKILI" "$@" || hata "kurulum komutu başarısız (ayrıntı yukarıda)"
echo "Kurulum tamam."
