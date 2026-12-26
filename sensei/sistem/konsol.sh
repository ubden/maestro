#!/bin/sh
# SENSEI: metin konsolunu (fbcon) /dev/fb0'dan ayırır ya da geri bağlar.
#
# Neden: fbcon bağlıyken tty1 giriş ekranı, imleç ve çekirdek iletileri arayüzün üstüne
# yazılır. Ayırınca VT katmanı "dummy" konsola geçer; getty@tty1 çalışmayı sürdürür ama
# ekrana bir şey çizilmez. SSH ve seri konsol (ttyAMA10) etkilenmez.
#
# sensei-ekran.service bunu ExecStartPre (ayir) ve ExecStopPost (bagla) ile root olarak çağırır.
# Elle geri alma:  sudo /usr/local/lib/sensei/konsol.sh bagla
#   ya da        echo 1 | sudo tee /sys/class/vtconsole/vtcon1/bind

islem="$1"
case "$islem" in
  ayir) deger=0 ;;
  bagla) deger=1 ;;
  *) echo "kullanım: $0 ayir|bagla" >&2; exit 2 ;;
esac

bulundu=0
for v in /sys/class/vtconsole/vtcon*; do
  [ -r "$v/name" ] || continue
  if grep -q "frame buffer" "$v/name"; then
    bulundu=1
    if [ "$(cat "$v/bind")" != "$deger" ]; then
      echo "$deger" > "$v/bind" || echo "uyarı: $v/bind yazılamadı" >&2
    fi
  fi
done
[ "$bulundu" = 1 ] || echo "uyarı: fbcon vtconsole bulunamadı" >&2
exit 0
