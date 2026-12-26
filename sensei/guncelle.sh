#!/bin/bash
# Kurulu bir SENSEI'yi yeni kaynağa geçirir: yedek alır, kurar, doğrular; doğrulama düşerse kendiliğinden geri döner.
#
# Kullanım (cihazda; <yeni> açılmış yeni kaynak, <kök> kurulu dizin, ör. ~/sensei):
#   sudo bash <yeni>/guncelle.sh [--merkezsiz] <kök>
#   sudo env SENSEI_MAESTRO_URL=https://maestro.example.com/pwa/ajan/saglik bash <yeni>/guncelle.sh <kök>
#   sudo bash <kök>/guncelle.sh --geri-al [zaman]     # zaman verilmezse en yeni yedek (/var/backups/sensei/<zaman>)
#
#   --merkezsiz   Maestro adresi tanımlı olmasa da ya da merkeze bağlanılamasa da güncelle
#   SENSEI_*      kur.sh'nin ortam değişkenleri; olduğu gibi ona geçer (kur.sh'nin başına bakın)
#
# Sıra: kaynağı denetle → /var/backups/sensei/<zaman> yedeği (son 3 tutulur) → servisleri durdur → kodu değiştir →
# kur.sh → en çok 60 sn doğrula (servisler çalışıyor, sürüm yeni, dokunmatik kalibrasyonu aynı, merkeze bağlı).
# Servisler durduktan sonraki her hata, Ctrl+C dahil, yedeğe döndürür (çıkış 1). SSH koparsa iş sürer; günlük yedektedir.
# ayar.json, replikler-ek.json, PIN, modeller ve Wi-Fi profili değişmez ve geri alınmaz.
set -euo pipefail

YEDEKLER=/var/backups/sensei
KOD=(sensei sistem araclar testler ev dogrulama)          # tümüyle değişen klasörler (dogrulama: eski sürümden kalan)
BIRIMLER=(sensei-ekran.service sensei-ses.service)
SISTEM=(etc/systemd/system/sensei-ekran.service etc/systemd/system/sensei-ses.service
        etc/systemd/system/sensei-ariza@.service etc/polkit-1/rules.d/50-sensei.rules
        usr/local/lib/sensei usr/local/bin/sensei-soyle usr/local/bin/sensei-zaman usr/local/bin/sensei-duyur
        usr/local/bin/sensei-kip usr/local/bin/sensei-ayar)
DOGRULAMA_SN="${SENSEI_DOGRULAMA_SN:-60}"

de() { echo "[güncelle] $*"; }
dur() { echo "[güncelle] DURDU: $*" >&2; exit 2; }

# servis kullanıcısıyla, kurulu koddan bir modül çalıştırır
modul() { runuser -u "$KULLANICI" -- env PYTHONPATH="$KOK" PYTHONDONTWRITEBYTECODE=1 python3 -P -m "$@"; }

surum_oku() { sed -n 's/^SURUM = "\([^"]*\)".*/\1/p' "$1/sensei/__init__.py" | head -n 1; }

# stdin: denetim "durum" çıktısı; "sürüm<TAB>kalibre<TAB>merkeze bağlı" yazar (okunamazsa boş)
durum_ozu() {
  python3 -c '
import json, sys
try:
    d = json.load(sys.stdin)
    print(d["surum"], d.get("dokunmatik_kalibre"), (d.get("veri") or {}).get("maestro_bagli"), sep="\t")
except Exception:
    pass'
}

durum() { { modul sensei.denetim durum 2>/dev/null || true; } | durum_ozu; }

adres_oku() {
  python3 -c '
import json, sys
try:
    with open(sys.argv[1], encoding="utf-8") as f:
        print(json.load(f).get("maestro_saglik_url") or "")
except FileNotFoundError:
    pass' "$KOK/ayar.json"
}

yedekle() {
  install -d -o root -g root -m 0700 "$YEDEKLER"
  YEDEK="$YEDEKLER/$(date +%Y%m%d-%H%M%S)"
  mkdir -m 0700 "$YEDEK"
  tar -C "$KOK" --exclude=__pycache__ -czf "$YEDEK/kok.tar.gz" .
  local var=() y
  for y in "${SISTEM[@]}"; do [ ! -e "/$y" ] || var+=("$y"); done
  tar -C / -czf "$YEDEK/sistem.tar.gz" --files-from=<(printf '%s\n' ${var[@]+"${var[@]}"})
  tar -tzf "$YEDEK/kok.tar.gz" >/dev/null
  tar -tzf "$YEDEK/sistem.tar.gz" >/dev/null
  printf '%s\n' "$KOK" > "$YEDEK/kok"
  printf '%s\n' "$SES_ONCE" > "$YEDEK/ses"
  # yalnız adı yedek biçiminde olanlardan en yeni 3'ü kalır
  find "$YEDEKLER" -mindepth 1 -maxdepth 1 -type d -regex '.*/[0-9]+-[0-9]+' | sort -r | tail -n +4 \
    | while IFS= read -r y; do rm -rf -- "$y"; done
}

kod_degistir() {      # $1: açık kaynak dizini (kökteki klasörler silinip bununkiler konur; kök dosyaları üzerine yazılır)
  local d
  for d in "${KOD[@]}"; do
    rm -rf -- "${KOK:?}/$d" || return 1
    [ ! -d "$1/$d" ] || mv "$1/$d" "$KOK/$d" || return 1
  done
  find "$1" -mindepth 1 -maxdepth 1 -type f ! -name ayar.json ! -name replikler-ek.json -exec mv -f -t "$KOK" {} +
}

geri_al() {           # $1: yedek dizini. KOK atanmış olmalı. "||" içinde de çağrılır (set -e işlemez): her adım kendi denetler.
  de "geri alınıyor: $1"
  systemctl stop "${BIRIMLER[@]}" || true
  rm -rf -- "$KOK/.guncelle"
  # yedek açılmadan bugünkü kod silinmez
  { mkdir "$KOK/.guncelle" && tar -C "$KOK/.guncelle" -xzf "$1/kok.tar.gz" && [ -f "$KOK/.guncelle/sensei/__init__.py" ]; } \
    || { de "yedek açılamadı: $1/kok.tar.gz" >&2; return 1; }
  kod_degistir "$KOK/.guncelle" || { de "kod yerine konamadı: $KOK" >&2; return 1; }
  rm -rf -- "$KOK/.guncelle"
  tar -C / -xzf "$1/sistem.tar.gz" || { de "birimler geri konamadı: $1/sistem.tar.gz" >&2; return 1; }
  systemctl daemon-reload || return 1
  systemctl reset-failed "${BIRIMLER[@]}" 2>/dev/null || true
  systemctl restart sensei-ekran.service || return 1
  [ "$(cat "$1/ses")" != active ] || systemctl restart sensei-ses.service || return 1
  de "geri alındı: sürüm $(surum_oku "$KOK") (ayar.json olduğu gibi kaldı)"
}

# Servisler durduktan sonra çıkılırsa (hata, Ctrl+C) yedeğe döner
DEGISIYOR=0
YEDEK=""
cikista() {
  local kod=$?
  trap - EXIT
  if [ "$DEGISIYOR" = 0 ]; then
    rm -rf -- "$KOK/.guncelle"
    [ -z "$YEDEK" ] || [ -f "$YEDEK/ses" ] || rm -rf -- "$YEDEK"      # yarım yedek kalmasın
    exit "$kod"
  fi
  trap '' INT TERM
  de "BAŞARISIZ (çıkış $kod)" >&2
  geri_al "$YEDEK" || true
  if systemctl is-active --quiet sensei-ekran.service; then
    de "eski sürüm çalışıyor. Günlük: $YEDEK/gunluk.txt" >&2
  else
    de "ESKİ SÜRÜM DE BAŞLAMADI. Bakın: journalctl -u sensei-ekran -n 50. Yedek: $YEDEK" >&2
  fi
  exit 1
}

dogrula() {           # $1: yeni sürüm, $2: önceki kalibrasyon ("" ise bakılmaz), $3: merkez beklenir mi (1/0)
  local son=$((SECONDS + DOGRULAMA_SN)) neden="" iyi=0 surum kalibre bagli
  while :; do
    IFS=$'\t' read -r surum kalibre bagli <<<"$(durum)" || true
    if ! systemctl is-active --quiet sensei-ekran.service; then neden="sensei-ekran çalışmıyor"
    elif [ "$SES_BEKLENIR" = 1 ] && ! systemctl is-active --quiet sensei-ses.service; then neden="sensei-ses çalışmıyor"
    elif [ "$surum" != "$1" ]; then neden="çalışan sürüm ${surum:-okunamadı}, beklenen $1"
    elif [ -n "$2" ] && [ "$kalibre" != "$2" ]; then neden="dokunmatik kalibrasyonu değişti ($2 → $kalibre)"
    elif [ "$3" = 1 ] && [ "$bagli" != True ]; then neden="Maestro merkezine bağlanılamadı (adresi denetleyin ya da --merkezsiz)"
    else neden=""
    fi
    # art arda üç iyi bakış: hemen ardından çöken servis "çalışıyor" sayılmasın
    if [ -z "$neden" ]; then iyi=$((iyi + 1)); [ "$iyi" -lt 3 ] || return 0; else iyi=0; fi
    [ "$SECONDS" -lt "$son" ] || [ -z "$neden" ] || { de "doğrulama: $neden" >&2; return 1; }
    sleep 2
  done
}

kok_bul() {           # KOK'u denetler, KULLANICI'yı bulur
  KOK="$(cd "$1" 2>/dev/null && pwd -P)" || dur "dizin yok: $1"
  [ -f "$KOK/sensei/__init__.py" ] || [ "${2:-}" = eksik-olabilir ] || dur "$KOK altında kurulu SENSEI yok. İlk kurulum: kur.sh"
  KULLANICI="${SENSEI_KULLANICI:-$(stat -c %U "$KOK")}"
  export SENSEI_KULLANICI="$KULLANICI"
}

main() {
  local merkezsiz=0 geri=0 hedef=""
  while [ $# -gt 0 ]; do
    case "$1" in
      --merkezsiz) merkezsiz=1 ;;
      --geri-al) geri=1 ;;
      -h|--help) sed -n '2,/^set -/p' "$0" | sed '$d; s/^# \{0,1\}//'; exit 0 ;;
      -*) dur "bilinmeyen seçenek: $1 (yardım: bash $0 --help)" ;;
      *) [ -z "$hedef" ] || dur "fazla değer: $1"; hedef="$1" ;;
    esac
    shift
  done
  [ "$(id -u)" -eq 0 ] || dur "root olarak çalıştırın: sudo bash $0 …"
  exec 9> /run/lock/sensei-guncelle.lock
  flock -n 9 || dur "başka bir güncelleme sürüyor"

  if [ "$geri" = 1 ]; then
    [ -n "$hedef" ] || hedef="$({ ls -1 "$YEDEKLER" 2>/dev/null || true; } | grep -E '^[0-9]+-[0-9]+$' | sort | tail -n 1 || true)"
    [ -n "$hedef" ] || dur "yedek yok: $YEDEKLER"
    YEDEK="$YEDEKLER/${hedef##*/}"
    { [ -f "$YEDEK/kok" ] && [ -f "$YEDEK/ses" ]; } || dur "yedek yok ya da eksik: $YEDEK (var olanlar: $(ls -1 "$YEDEKLER" 2>/dev/null | tr '\n' ' '))"
    kok_bul "$(cat "$YEDEK/kok")" eksik-olabilir
    trap '' HUP
    geri_al "$YEDEK" || exit 1
    sleep 3
    systemctl is-active --quiet sensei-ekran.service || { de "sensei-ekran çalışmıyor: journalctl -u sensei-ekran -n 50" >&2; exit 1; }
    exit 0
  fi

  [ -n "$hedef" ] || dur "kurulu dizin gerekli: sudo bash $0 <kök>  (ör. ~/sensei)"
  local yeni eski_surum yeni_surum eski kalibre adres merkez
  yeni="$(cd "$(dirname "$0")" && pwd -P)"
  kok_bul "$hedef"

  # 1) kaynak
  [ "$yeni" != "$KOK" ] || dur "kaynak ile kurulu dizin aynı ($KOK); yeni sürümü ayrı bir dizine açıp oradaki guncelle.sh'yi çalıştırın"
  [ -f "$yeni/sensei/__init__.py" ] && [ -f "$yeni/kur.sh" ] && [ -d "$yeni/sistem" ] || dur "kaynak eksik: $yeni"
  yeni_surum="$(surum_oku "$yeni")"
  [ -n "$yeni_surum" ] || dur "kaynağın sürümü okunamadı: $yeni/sensei/__init__.py"
  bash -n "$yeni/kur.sh" || dur "kaynak bozuk: kur.sh"
  local gecici derleme=0
  gecici="$(mktemp -d)"
  PYTHONPYCACHEPREFIX="$gecici" python3 -m compileall -q "$yeni/sensei" || derleme=1
  rm -rf -- "$gecici"
  [ "$derleme" = 0 ] || dur "kaynak bozuk: Python dosyaları derlenmiyor"

  # 2) merkez adresi: yeni sürümde koddaki varsayılan boştur; adressiz geçiş bağlantıyı sessizce keserdi
  if [ -n "${SENSEI_MAESTRO_URL:-}" ] || [ -n "${SENSEI_HITAP:-}" ]; then
    PYTHONPATH="$yeni" PYTHONDONTWRITEBYTECODE=1 python3 -P -c '
import sys
from sensei import ayar
try:
    for ad, deger in zip(("maestro_saglik_url", "hitap"), sys.argv[1:]):
        ayar.deger_coz(ad, deger)
except ValueError as e:
    sys.exit(str(e))' "${SENSEI_MAESTRO_URL:-}" "${SENSEI_HITAP:-}" || dur "SENSEI_MAESTRO_URL ya da SENSEI_HITAP geçersiz"
  fi
  adres="$(adres_oku)" || dur "$KOK/ayar.json okunamadı (bozuk JSON?)"
  adres="${SENSEI_MAESTRO_URL:-$adres}"
  [ -n "$adres" ] || [ "$merkezsiz" = 1 ] \
    || dur "Maestro adresi tanımlı değil. SENSEI_MAESTRO_URL verin ya da Maestro'suz kullanım için --merkezsiz ekleyin"
  merkez=1; [ "$merkezsiz" = 0 ] || merkez=0

  # 3) bugünkü durum ve yedek
  eski_surum="$(surum_oku "$KOK")"
  eski="$(durum)"
  kalibre="$(cut -f2 <<<"$eski")"
  [ -n "$eski" ] || de "uyarı: çalışan SENSEI'den durum alınamadı; kalibrasyon karşılaştırılmayacak"
  SES_ONCE="$(systemctl is-active sensei-ses.service || true)"
  SES_BEKLENIR=1
  [ "${SENSEI_SES_KAPALI:-0}" != 1 ] || [ "$SES_ONCE" = active ] || SES_BEKLENIR=0
  de "$KOK: ${eski_surum:-?} → $yeni_surum (kullanıcı $KULLANICI)"
  trap cikista EXIT
  yedekle
  trap '' HUP                      # SSH koparsa (Wi-Fi bir an gidebilir) yarıda kalmasın
  exec > >(tee --output-error=warn -a "$YEDEK/gunluk.txt") 2>&1
  de "yedek: $YEDEK"

  # 4) yeni kod önce kökün içindeki geçici dizine: yer yetmezse çalışan sürüme dokunulmadan durur
  rm -rf -- "$KOK/.guncelle"
  mkdir "$KOK/.guncelle"
  tar -C "$yeni" --exclude=__pycache__ --exclude=./ayar.json --exclude=./replikler-ek.json --exclude=./.git \
      --exclude=./imaj -cf - . | tar -C "$KOK/.guncelle" --no-same-owner -xf -
  chown -R -h "$KULLANICI:" "$KOK/.guncelle"

  # 5) değiştir ve kur
  trap 'exit 130' INT TERM
  DEGISIYOR=1
  systemctl stop sensei-ses.service sensei-ekran.service
  kod_degistir "$KOK/.guncelle"
  rm -rf -- "$KOK/.guncelle"
  bash "$KOK/kur.sh"
  if [ "${SENSEI_SES_KAPALI:-0}" = 1 ] && [ "$SES_ONCE" = active ]; then systemctl start sensei-ses.service; fi

  # 6) doğrula
  de "doğrulanıyor (en çok $DOGRULAMA_SN sn)"
  dogrula "$yeni_surum" "$kalibre" "$merkez"
  DEGISIYOR=0
  de "tamam: SENSEI $yeni_surum çalışıyor. Geri almak: sudo bash $KOK/guncelle.sh --geri-al ${YEDEK##*/}"
}

main "$@"
