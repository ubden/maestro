#!/bin/bash
# SENSEI ekran arayüzünü (ve ses istemcisinin birimini) Pi'ye kurar. Tekrar çalıştırılabilir. Kurulu bir SENSEI'yi yeni
# sürüme geçirmek için guncelle.sh kullanın (yedek alır, doğrular, olmazsa geri döner; bu betiği o çağırır).
#
# Kullanım (cihazda, kaynak servis kullanıcısının dizinindeyken, ör. ~/sensei):
#   sudo bash ~/sensei/kur.sh
#   sudo env SENSEI_MAESTRO_URL=https://maestro.example.com/pwa/ajan/saglik SENSEI_HITAP="Ayşe Hanım" bash ~/sensei/kur.sh
#
# Ortam değişkenleri (hepsi isteğe bağlı; verilmeyen ayara dokunulmaz):
#   SENSEI_MAESTRO_URL       Maestro sağlık adresi → ayar.json maestro_saglik_url
#   SENSEI_HITAP             repliklerdeki hitap → ayar.json hitap (en çok 20 harf)
#   SENSEI_DNS="a b"         etkin Wi-Fi profiline yazılacak IPv4 DNS listesi (SENSEI_DNS_DOKUNMA=1: hiç dokunma)
#   SENSEI_IPV6_DOKUNMA=1    yolu olmayan IPv6 kapatılmasın
#   SENSEI_SES_KAPALI=1      ses istemcisi etkinleştirilmesin ve yeniden başlatılmasın
#   SENSEI_KULLANICI=ad      servis kullanıcısı (varsayılan: kaynağın sahibi)
#
# Yaptıkları: apt paketleri (yoksa), video/input/audio grupları, konsol yardımcısı
# (/usr/local/lib/sensei/konsol.sh) ve arıza kaydı (/usr/local/lib/sensei/ariza.sh), systemd birimleri:
# sensei-ekran.service (Type=notify + bekçi; etkinleştir + yeniden başlat), sensei-ses.service
# (etkinleştir + yeniden başlat), sensei-ariza@.service (OnFailure), /usr/local/bin/sensei-soyle, sensei-zaman,
# sensei-duyur, sensei-kip, sensei-ayar (Maestro'nun komutları; sensei/soyle.py, zaman, duyuru.py, kip.py, ayar_komut.py),
# ayarlar sayfası için polkit kuralı (/etc/polkit-1/rules.d/50-sensei.rules: Wi-Fi, saat dilimi, yeniden başlatma)
# ve PIN dizini (/etc/sensei, root:<kullanıcı> 0770). PIN özeti (/etc/sensei/ayarlar-pin) SİLİNMEZ, yazılmaz; varsa
# yalnız izinleri düzeltilir (PIN değiştirmek: python3 -m sensei.pin_ayarla).
# Wi-Fi: güç tasarrufu kapatılır (NM geneli); etkin profilde yolu olmayan IPv6 kapatılır (yalnız ipv6.method);
# SENSEI_DNS verildiyse etkin profile yazılır (ipv4.dns).
# Dokunmadıkları: /boot/firmware/config.txt, cmdline.txt, getty, SSH, Wi-Fi profillerinin geri kalanı, cloudflared, Maestro ajanı.
set -euo pipefail

KOK="$(cd "$(dirname "$0")" && pwd)"
KULLANICI="${SENSEI_KULLANICI:-$(stat -c %U "$KOK")}"

if [ "$(id -u)" -ne 0 ]; then
  echo "root olarak çalıştır: sudo bash $0" >&2
  exit 1
fi

echo "[1/9] Paketler"
# ekran: pil, evdev, numpy, yazı tipleri; ses istemcisi: aiohttp (masa WebSocket'i), mpg123 (mp3 çözme), alsa-utils
eksik=()
for p in python3-pil python3-evdev python3-numpy fonts-jetbrains-mono fonts-dejavu-core \
         python3-aiohttp mpg123 alsa-utils; do
  dpkg -s "$p" >/dev/null 2>&1 || eksik+=("$p")
done
if [ ${#eksik[@]} -gt 0 ]; then
  apt-get update -qq
  DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends "${eksik[@]}"
else
  echo "  hepsi kurulu"
fi

echo "[2/9] Gruplar ($KULLANICI: video, input, audio)"
usermod -aG video,input,audio "$KULLANICI"

echo "[3/9] Konsol yardımcısı"
install -D -o root -g root -m 0755 "$KOK/sistem/konsol.sh" /usr/local/lib/sensei/konsol.sh

echo "[4/9] systemd birimleri (bekçi: Type=notify + WatchdogSec; arıza birimi sensei-ariza@)"
install -o root -g root -m 0755 "$KOK/sistem/ariza.sh" /usr/local/lib/sensei/ariza.sh
sed -e "s#@KOK@#$KOK#g" -e "s#@KULLANICI@#$KULLANICI#g" "$KOK/sistem/sensei-ekran.service" \
  > /etc/systemd/system/sensei-ekran.service
sed -e "s#@KOK@#$KOK#g" -e "s#@KULLANICI@#$KULLANICI#g" "$KOK/sistem/sensei-ses.service" \
  > /etc/systemd/system/sensei-ses.service
# arıza birimi de servis kullanıcısıyla çalışır: root, kullanıcının dizinindeki dosyaya yazmasın (sembolik bağ tuzağı)
sed -e "s#@KULLANICI@#$KULLANICI#g" "$KOK/sistem/sensei-ariza@.service" > /etc/systemd/system/sensei-ariza@.service
# root'un yazdığı eski kayıt dosyası varsa kullanıcıya geçer (-h: bağ izlenmez)
[ -e /run/sensei/ariza ] && chown -h "$KULLANICI:" /run/sensei/ariza || true
systemctl daemon-reload
systemctl enable sensei-ekran.service >/dev/null

# ses istemcisi etkin uç olarak çalışır; mikrofon yoksa takılmasını bekler (SENSEI_SES_KAPALI=1: dokunulmaz)
if [ "${SENSEI_SES_KAPALI:-0}" = "1" ]; then
  echo "[5/9] Ses istemcisi: SENSEI_SES_KAPALI=1, dokunulmadı ($(systemctl is-enabled sensei-ses.service 2>/dev/null || true))"
else
  echo "[5/9] Ses istemcisi: etkinleştiriliyor (ekran servisinden sonra yeniden başlatılır)"
  systemctl enable sensei-ses.service >/dev/null
fi
# yerel uyandırma sözcüğü: model ve sanal ortam kur.sh ile İNDİRİLMEZ (BENIOKU "Kurulum"); yalnız durum yazılır
EV="$(getent passwd "$KULLANICI" | cut -d: -f6)"
YS="$EV/.local/share/sensei"
if [ -x "$YS/venv/bin/python" ] && [ -f "$YS/modeller/ggml-tiny.bin" ]; then
  echo "  yerel sözcük: whisper modeli ve pywhispercpp sanal ortamı var$([ -f "$YS/modeller/silero_vad.onnx" ] && echo ', Silero VAD var' || echo ', Silero YOK (enerji VAD)')"
else
  echo "  yerel sözcük: model ya da sanal ortam YOK ($YS); sözcük kapalı kalır, dokunma/alkış çalışır"
fi

echo "[6/9] Komutlar (/usr/local/bin): sensei-soyle, sensei-zaman, sensei-duyur, sensei-kip, sensei-ayar"
for komut in sensei-soyle sensei-zaman sensei-duyur sensei-kip sensei-ayar; do
  sed -e "s#@KOK@#$KOK#g" "$KOK/sistem/$komut" > "/usr/local/bin/$komut.yeni"
  chown root:root "/usr/local/bin/$komut.yeni"
  chmod 0755 "/usr/local/bin/$komut.yeni"
  mv -f "/usr/local/bin/$komut.yeni" "/usr/local/bin/$komut"
done

echo "[7/9] Ayarlar sayfası yetkileri (polkit: /etc/polkit-1/rules.d/50-sensei.rules)"
# nmcli (Wi-Fi tarama/bağlanma/profil, NetworkManager checkpoint), timedatectl set-timezone, systemctl reboot/poweroff
sed -e "s#@KULLANICI@#$KULLANICI#g" "$KOK/sistem/50-sensei.rules" > /etc/polkit-1/rules.d/50-sensei.rules.yeni
chown root:root /etc/polkit-1/rules.d/50-sensei.rules.yeni
chmod 0644 /etc/polkit-1/rules.d/50-sensei.rules.yeni
mv -f /etc/polkit-1/rules.d/50-sensei.rules.yeni /etc/polkit-1/rules.d/50-sensei.rules

# Wi-Fi güç tasarrufu kapalı. Açıkken (Pi 5 brcmfmac varsayılanı) bağlantı 1-3 saatte bir yarı açık kalıyor, merkezden
# gelen görevler ~1 dk gecikiyor ya da zaman aşımına düşüyordu. Profile değil, NM geneline yazılır; bağlantıyı
# koparmamak için anında `iw` ile de kapatılır.
echo "  Wi-Fi güç tasarrufu: kapalı (/etc/NetworkManager/conf.d/sensei-wifi-guc.conf)"
install -d -m 0755 /etc/NetworkManager/conf.d
printf '%s\n' "# SENSEI kur.sh yazar: Wi-Fi güç tasarrufu kapalı (yarı açık bağlantı, görev gecikmesi)" "[connection]" \
  "wifi.powersave = 2" > /etc/NetworkManager/conf.d/sensei-wifi-guc.conf
if command -v iw >/dev/null 2>&1; then
  iw dev wlan0 set power_save off || true
else
  echo "  (iw kurulu değil: ayar bir sonraki Wi-Fi bağlanışında geçerli olur)"
fi

# Yolu olmayan IPv6 kapatılır. Bazı ev yönlendiricileri DHCPv6 ile global /128 adres ve IPv6 DNS sunucusu verir ama IPv6
# varsayılan yolu vermez: resolv.conf'taki IPv6 DNS'e her sorgu "network is unreachable" alır, IPv4 DNS bir an yanıt
# vermeyince yedek kalmaz.
# gai.conf burada işe yaramaz: Go'nun çözücüsü gai.conf okumaz, sorun adres sırası değil DNS sunucusu.
# Yalnız etkin wlan0 profilinde ve yalnız global IPv6 adresi olup varsayılan yolu yokken: ipv6.method=disabled
# (profilde kalıcı), `nmcli device reapply` ile bağlantı koparmadan uygulanır. SENSEI_IPV6_DOKUNMA=1: dokunulmaz.
# Geri alma: nmcli con mod "<profil>" ipv6.method auto && nmcli device reapply wlan0
PROFIL="$(nmcli -g GENERAL.CONNECTION device show wlan0 2>/dev/null || true)"
if [ "${SENSEI_IPV6_DOKUNMA:-0}" = "1" ] || [ -z "$PROFIL" ]; then
  echo "  IPv6: dokunulmadı (${PROFIL:-wlan0 profili yok})"
elif [ "$(nmcli -g ipv6.method connection show "$PROFIL")" = "disabled" ]; then
  echo "  IPv6: '$PROFIL' profilinde zaten kapalı"
elif ip -6 addr show dev wlan0 scope global | grep -q inet6 && [ -z "$(ip -6 route show default dev wlan0)" ]; then
  nmcli connection modify "$PROFIL" ipv6.method disabled
  nmcli device reapply wlan0 || echo "  UYARI: reapply olmadı; ayar bir sonraki bağlanışta geçerli olur"
  echo "  IPv6: '$PROFIL' profilinde kapatıldı (global adres vardı, varsayılan yol yoktu)"
else
  echo "  IPv6: çalışıyor ya da adres yok; dokunulmadı"
fi

# Yedek IPv4 DNS (yalnız SENSEI_DNS verildiyse, ör. "192.0.2.1 1.1.1.1"): ağın tek DNS'i bir an yanıtsız kalınca
# çözümleme tümden düşmesin. glibc sırayla dener; elle girilen DNS DHCP'ninkinden önce gelir, NM yinelenenleri atar;
# ipv4.ignore-auto-dns'e dokunulmaz. Yalnız etkin wlan0 profili, `nmcli device reapply` ile koparmadan.
# Geri alma: nmcli con mod "<profil>" ipv4.dns "" && nmcli device reapply wlan0
DNS_ISTENEN="${SENSEI_DNS:-}"
if [ "${SENSEI_DNS_DOKUNMA:-0}" = "1" ] || [ -z "$DNS_ISTENEN" ] || [ -z "$PROFIL" ]; then
  echo "  DNS: dokunulmadı"
elif [ "$(nmcli -g ipv4.dns connection show "$PROFIL")" = "${DNS_ISTENEN// /,}" ]; then
  echo "  DNS: '$PROFIL' profilinde zaten $DNS_ISTENEN"
else
  nmcli connection modify "$PROFIL" ipv4.dns "$DNS_ISTENEN"
  nmcli device reapply wlan0 || echo "  UYARI: reapply olmadı; ayar bir sonraki bağlanışta geçerli olur"
  echo "  DNS: '$PROFIL' profiline $DNS_ISTENEN yazıldı"
fi

echo "[8/9] PIN dizini (/etc/sensei; özet dosyasına dokunulmaz)"
install -d -o root -g "$KULLANICI" -m 0770 /etc/sensei
# dizine servis kullanıcısı da yazar: root sembolik bağın gösterdiği dosyaya dokunmasın
if [ ! -L /etc/sensei/ayarlar-pin ] && [ -f /etc/sensei/ayarlar-pin ]; then
  chown -h "$KULLANICI:$KULLANICI" /etc/sensei/ayarlar-pin
  runuser -u "$KULLANICI" -- chmod 0600 /etc/sensei/ayarlar-pin
  echo "  PIN özeti var (değiştirmek: python3 -m sensei.pin_ayarla)"
else
  echo "  PIN özeti YOK: ayarlar açılmaz. Belirlemek: cd $KOK && python3 -m sensei.pin_ayarla"
fi

# ayar.json (servis kullanıcısıyla yazılır; verilmeyen değişken var olan değere dokunmaz)
ayar_koy() {
  [ -z "$2" ] || runuser -u "$KULLANICI" -- env PYTHONPATH="$KOK" python3 -P -m sensei.ayar koy "$1" "$2" | sed 's/^/  ayar.json · /'
}
ayar_koy maestro_saglik_url "${SENSEI_MAESTRO_URL:-}"
ayar_koy hitap "${SENSEI_HITAP:-}"

echo "[9/9] Ekran servisini yeniden başlat"
find "$KOK" -name __pycache__ -type d -prune -exec rm -rf {} +
# kurulum yeniden başlatması bekçinin 10 dk'da 3 başlatma sınırını doldurmasın
systemctl reset-failed sensei-ekran.service 2>/dev/null || true
systemctl restart sensei-ekran.service
sleep 3
systemctl --no-pager --lines=8 status sensei-ekran.service || true
if [ "${SENSEI_SES_KAPALI:-0}" != "1" ]; then
  systemctl reset-failed sensei-ses.service 2>/dev/null || true
  systemctl restart sensei-ses.service
  sleep 2
  systemctl --no-pager --lines=8 status sensei-ses.service || true
fi
