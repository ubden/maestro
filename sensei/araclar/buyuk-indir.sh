#!/bin/sh
# Yerel uyandırma sözcüğünün iki modelini herkese açık kaynaklarından indirir ve SHA-256 ile doğrular (BENIOKU "Kurulum").
#
# Kullanım (servis kullanıcısıyla):
#   sh araclar/buyuk-indir.sh ~/.local/share/sensei/modeller
# Var olan ve özeti tutan dosya yeniden indirilmez. Özet tutmazsa dosya .bozuk adıyla bırakılır, çıkış kodu 1.
set -eu

case "${1:-}" in
  ""|-*) sed -n '2,6s/^# \{0,1\}//p' "$0"; [ "${1:-}" = "-h" ] || [ "${1:-}" = "--help" ] || exit 2; exit 0 ;;
esac
HEDEF="$1"
mkdir -p "$HEDEF"

# ad | sha256 | adres (sabit sürüm)
LISTE='ggml-tiny.bin|be07e048e1e599ad46341c8d2a135645097a538221678b7acdd1b1919c6e1b21|https://huggingface.co/ggerganov/whisper.cpp/resolve/5359861c739e955e79d9a303bcbc70fb988958b1/ggml-tiny.bin
silero_vad.onnx|2623a2953f6ff3d2c1e61740c6cdb7168133479b267dfef114a4a3cc5bdd788f|https://raw.githubusercontent.com/snakers4/silero-vad/v5.1.2/src/silero_vad/data/silero_vad.onnx'

ozet() { sha256sum "$1" | cut -d' ' -f1; }
echo "$LISTE" | while IFS='|' read -r ad sha adres; do
  yol="$HEDEF/$ad"
  if [ -f "$yol" ] && [ "$(ozet "$yol")" = "$sha" ]; then echo "tamam   $ad (zaten var)"; continue; fi
  curl -fsSL -o "$yol.indiriliyor" "$adres"
  if [ "$(ozet "$yol.indiriliyor")" = "$sha" ]; then mv "$yol.indiriliyor" "$yol"; chmod 0644 "$yol"; echo "indi    $ad"
  else mv "$yol.indiriliyor" "$yol.bozuk"; echo "BOZUK   $ad (özet tutmadı)" >&2; exit 1
  fi
done
