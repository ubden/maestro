#!/bin/sh
# Maestro ilk kurulumu: ayar dosyası, program dosyaları, Python ortamı, merkez ikilisi, servisler.
#   git clone https://github.com/ubden/maestro maestro-kaynak && sh maestro-kaynak/sunucu/pi/kur.sh
# Root olarak çalıştırmayın; root isteyen adımlarda sudo kullanır. Yeniden çalıştırmak güvenlidir: var olan ayara dokunmaz.
# Hangi dosyanın nereye gittiği burada DEĞİL, kurulum-haritasi.json'dadır. Kopyalamayı güncelleyici yapar: ~/depolar/maestro'ya
# kendi klonunu çeker ve yalnız imzalı etiketteki sürümü kurar; bu klondaki yerel değişiklikler kurulmaz.
#   --merkez-ikili YOL   GitHub sürümünden indirmek yerine bu ikiliyi kurar (kaynaktan derleyenler için)
#   --birimsiz           systemd adımını atlar (kapsayıcı ve sınama için)
set -eu
hata() { echo "kur.sh: $*" >&2; exit 1; }
DEPO=$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)
IKILI= BIRIM=1
while [ $# -gt 0 ]; do
	case "$1" in
	--merkez-ikili) [ $# -ge 2 ] || hata "--merkez-ikili bir yol ister"; IKILI=$2; shift 2 ;;
	--birimsiz) BIRIM=0; shift ;;
	*) hata "bilinmeyen seçenek: $1" ;;
	esac
done
[ "$(id -u)" != 0 ] || hata "root olarak çalıştırmayın; servisler sizin kullanıcınızla çalışır"
[ "$(uname -s)" = Linux ] || hata "yalnız Linux"
[ "$DEPO" != "$(readlink -f "$HOME/maestro" 2>/dev/null)" ] || hata "bu klon ~/maestro klasöründe; orası asistanın çalışma alanıdır. Klonu taşıyın: mv ~/maestro ~/maestro-kaynak"
case "$(uname -m)" in x86_64) M=amd64 ;; aarch64) M=arm64 ;; *) hata "desteklenmeyen mimari: $(uname -m)" ;; esac
for a in curl git python3 sha256sum ssh-keygen sudo; do command -v "$a" >/dev/null || hata "eksik araç: $a"; done
python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' || hata "Python 3.11 ya da üstü gerekir"
SC=systemctl; [ "$BIRIM" = 1 ] || SC=true
$SC --user show-environment >/dev/null 2>&1 || hata "kullanıcı oturumu yok; su ile değil, doğrudan bu kullanıcıyla (ör. SSH) girin"
PANEL=$HOME/maestro-panel KLON=$HOME/depolar/maestro
G=$(mktemp -d); trap 'rm -rf "$G"' EXIT INT TERM

# indir ADRES SHA256 HEDEF: özet tutmazsa hedefe hiçbir şey yazmaz
indir() {
	if [ -f "$3" ] && echo "$2  $3" | sha256sum -c - >/dev/null 2>&1; then return; fi
	curl -fsSL "$1" -o "$G/dosya" || hata "indirilemedi: $1"
	echo "$2  $G/dosya" | sha256sum -c - >/dev/null 2>&1 || hata "SHA-256 tutmuyor: $1"
	install -D -m 0644 "$G/dosya" "$3"
}

echo "1/5 ayar ve güven dosyaları: /etc/maestro"
sudo install -d -m 0755 /etc/maestro
if [ -e /etc/maestro/ops.env ]; then echo "    ops.env var, dokunulmadı"
else
	printf 'MAESTRO_KULLANICI=%s\nMAESTRO_KUMELER=\n' "$(id -un)" >"$G/ops.env"
	sudo install -o root -g "$(id -gn)" -m 0640 "$G/ops.env" /etc/maestro/ops.env
fi
# Yalnız açıklama satırı taşıyan liste boş sayılır: boş liste konmaz, anahtar taşıyan listeye dokunulmaz. Liste yalnız root'a açık
# olabilir (0600), bu yüzden sudo ile okunur; okunamayan liste boş sayılmaz, kurulum durur.
anahtarli() {
	sudo test -e "$1" || return 1
	k=0; sudo grep -q '^[[:space:]]*[^#[:space:]]' "$1" || k=$?
	[ "$k" -le 1 ] || hata "okunamadı: $1"
	return "$k"
}
if ! anahtarli /etc/maestro/guncelle-imzacilar && anahtarli "$DEPO/surum/etiket-imzacilar"; then
	sudo install -o root -g root -m 0644 "$DEPO/surum/etiket-imzacilar" /etc/maestro/guncelle-imzacilar
fi

echo "2/5 program dosyaları (kurulum haritası)"
kod=0
MAESTRO_GUNCELLE_SUDO=sudo MAESTRO_GUNCELLE_SYSTEMCTL=$SC \
	python3 -I "$DEPO/sunucu/pi/lib/guncelle.py" uygula --hepsi >"$G/kurulum" 2>&1 || kod=$?
case $kod in 0 | 1 | 3) tail -n 3 "$G/kurulum" ;; esac
case $kod in 0) ;; 1 | 3) echo "    ayrıntı: maestro-guncelle durum" ;; *) cat "$G/kurulum" >&2; hata "program dosyaları kurulamadı" ;; esac

echo "3/5 Python ortamı ve üçüncü taraf dosyaları"
[ -x "$PANEL/venv/bin/python" ] || python3 -m venv "$PANEL/venv" || hata "venv kurulamadı (Debian: sudo apt install python3-venv)"
"$PANEL/venv/bin/python" -m pip install --quiet --disable-pip-version-check -r "$KLON/sunucu/pi/requirements.txt"
indir https://cdn.jsdelivr.net/npm/three@0.160.0/build/three.module.min.js \
	3e690ac7d180b0aadf0891bea39eec643e29e2d3e75c99b18689518665f69ba6 "$PANEL/static/three.module.min.js"
indir https://cdn.jsdelivr.net/npm/mermaid@11.17.2/dist/mermaid.min.js \
	581ed7d74bd9048d0e3a91363927d72ef22942d7722546b27f7cc29e35390eb8 "$PANEL/static/mermaid-11.17.2.min.js"

echo "4/5 merkez: /usr/local/bin/maestro-merkez"
if [ -z "$IKILI" ]; then
	K=https://github.com/ubden/maestro/releases/latest/download
	curl -fsSL "$K/SHA256SUMS" -o "$G/SHA256SUMS" || hata "sürüm özetleri alınamadı"
	AD=$(sed -n "s/^[0-9a-f]\{64\} [ *]\(maestro-merkez-[A-Za-z0-9.-]*-linux-$M\)\$/\1/p" "$G/SHA256SUMS" | head -n 1)
	[ -n "$AD" ] || hata "sürümde linux/$M merkezi yok; kaynaktan derleyip --merkez-ikili ile verin"
	curl -fsSL "$K/$AD" -o "$G/$AD" || hata "indirilemedi: $AD"
	(cd "$G" && grep -F "$AD" SHA256SUMS | sha256sum -c - >/dev/null) || hata "SHA-256 tutmuyor: $AD"
	IKILI=$G/$AD
fi
YENI=0
if ! cmp -s "$IKILI" /usr/local/bin/maestro-merkez; then
	sudo install -o root -g root -m 0755 "$IKILI" /usr/local/bin/.maestro-merkez.yeni
	sudo mv -f /usr/local/bin/.maestro-merkez.yeni /usr/local/bin/maestro-merkez
	sudo ln -sfn maestro-merkez /usr/local/bin/maestro-ajan
	YENI=1
fi

echo "5/5 servisler"
if [ "$BIRIM" = 1 ]; then
	systemctl --user daemon-reload
	systemctl --user enable --now maestro-merkez maestro-panel
	[ "$YENI" = 0 ] || systemctl --user restart maestro-merkez
	sudo loginctl enable-linger "$(id -un)"
fi
[ -x "$HOME/.local/bin/claude" ] || echo "Eksik: Claude Code (~/.local/bin/claude). Kurup 'claude' ile giriş yapmadan Maestro yanıt vermez."
echo "Tamam. Konsol: http://127.0.0.1:8081"
