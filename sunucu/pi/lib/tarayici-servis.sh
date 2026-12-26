#!/bin/sh
# maestro-tarayici.service: başsız Chromium'u çalıştırır; komut gelmezse kapatır (olağan kipte 10 dk, 3B kipinde 3 dk).
# Her `maestro-tarayici` komutu damga dosyasının zamanını yeniler.
# 3B kipi (2026-12-13; `maestro-tarayici ac --3b`): kip dosyasının satırları "3b", sunulacak klasör (boş olabilir), yerel kapı.
# Yalnız bu kipte yazılımla WebGL (SwiftShader) açılır ve tarayıcı ağdan yalıtılır: her istek ölü bir vekile gider, yalnız
# 127.0.0.1 / localhost / [::1] üzerindeki o TEK kapı vekilsiz açılır (dış site, CDN, öbür yerel servisler açılmaz). Klasör
# verilmişse onu yalnız 127.0.0.1:<kapı>'da sunan tarayici-sunucu.py da bu servisin içinde çalışır, tarayıcıyla kapanır.
U=$(id -u)
DAMGA="/run/user/$U/maestro-tarayici.damga"
KIP_DOSYA="/run/user/$U/maestro-tarayici.kip"
touch "$DAMGA"
BOSTA=600
P=""
S=""
KIP=""
[ -f "$KIP_DOSYA" ] && KIP=$(sed -n 1p "$KIP_DOSYA")
if [ "$KIP" = "3b" ]; then
  KOK=$(sed -n 2p "$KIP_DOSYA")
  KAPI=$(sed -n 3p "$KIP_DOSYA")
  case "$KAPI" in ''|*[!0-9]*) echo "kip dosyasında kapı geçersiz" >&2; exit 1 ;; esac
  BOSTA=180
  set -- --use-angle=swiftshader --enable-unsafe-swiftshader \
    --proxy-server=http://127.0.0.1:9 --proxy-bypass-list="<-loopback>;127.0.0.1:$KAPI;localhost:$KAPI;[::1]:$KAPI" \
    --force-webrtc-ip-handling-policy=disable_non_proxied_udp
  if [ -n "$KOK" ]; then
    /usr/bin/python3 /usr/local/lib/maestro/tarayici-sunucu.py --kok "$KOK" --port "$KAPI" &
    S=$!
  fi
else
  set --
fi
# Süreç yaşıyor mu (zombi yaşamıyor sayılır: çocuk ölünce wait'e kadar kill -0 başarılı döner).
yasiyor() { [ -n "$1" ] && [ -r "/proc/$1/stat" ] && [ "$(sed 's/.*) //;s/ .*//' "/proc/$1/stat" 2>/dev/null)" != Z ]; }
# TERM; ~5 sn içinde kapanmayana KILL (TERM'i yok sayan tarayıcıda wait sonsuza dek beklemesin; ebeveyni bu betik olduğu
# için bekçi onu servisin sayar ve durdurmaz).
bitir() {
  for x in $P $S; do kill "$x" 2>/dev/null; done
  i=0
  while [ "$i" -lt 20 ] && { yasiyor "$P" || yasiyor "$S"; }; do
    sleep 0.25
    i=$((i + 1))
  done
  for x in $P $S; do yasiyor "$x" && kill -KILL "$x" 2>/dev/null; done
  [ -n "$P" ] && wait "$P" 2>/dev/null
  exit 0
}
# systemctl stop: ana Chromium kendi kapsamına (app-org.chromium.Chromium-*.scope) geçtiği için servisin TERM'i ona gitmez;
# betik TERM'i ona iletir (yoksa kapatılan servisin tarayıcısı açık kalırdı).
trap bitir TERM INT HUP
/usr/bin/chromium --headless=new --remote-debugging-address=127.0.0.1 --remote-debugging-port=9223 \
  --user-data-dir="$HOME/.cache/maestro-tarayici" --no-first-run --no-default-browser-check \
  --disable-sync --disable-background-networking --disable-component-update --disable-extensions \
  --mute-audio --window-size=1280,900 --lang=tr-TR --renderer-process-limit=3 "$@" about:blank &
P=$!
while kill -0 "$P" 2>/dev/null; do
  sleep 15 &
  wait $!
  YAS=$(( $(date +%s) - $(stat -c %Y "$DAMGA" 2>/dev/null || echo 0) ))
  [ "$YAS" -gt "$BOSTA" ] && break
done
bitir
