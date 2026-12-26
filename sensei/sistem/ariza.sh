#!/bin/sh
# SENSEI arıza kaydı (sensei-ariza@.service; servis kullanıcısıyla çalışır, birim günlüğünü systemd-journal grubuyla
# okur). OnFailure= ile birim "failed" olunca çalışır: günlüğe ve /run/sensei/ariza dosyasına bir satır JSON ekler.
# Ağ çağrısı yapmaz; Maestro dosyayı okur.
# RestartMode=direct ile tek çökme/bekçi öldürmesi buraya GELMEZ (systemd doğrudan yeniden başlatır); gelen kayıt
# ya başlatma sınırının aşılmasıdır (10 dk'da 3 başlatma, birim durdu) ya da yeniden başlatılmayan bir başarısızlıktır.
# İleti buna göre yazılır ("olay": "sinir" | "basarisiz"). Sınır tespiti: systemd 257'de otomatik yeniden başlatma
# sınıra takılınca Result son çökmenin sonucu kalır (ör. exit-code, watchdog; start-limit-hit OLMAZ), yalnız birimin
# günlüğüne "Start request repeated too quickly" düşer (benzetimle görüldü). Bu ileti ya da Result=start-limit-hit.
# Elle deneme: sudo systemctl start sensei-ariza@sensei-ekran.service
# Sınama: SENSEI_ARIZA_DOSYA=/tmp/x ile başka dosyaya yazar (günlük etiketi sensei-ariza-sinama olur).
birim="${1:-bilinmiyor}"
case "$birim" in
  *[!A-Za-z0-9@._:-]*) birim="gecersiz" ;;
esac
dosya="${SENSEI_ARIZA_DOSYA:-/run/sensei/ariza}"
etiket="sensei-ariza"
[ "$dosya" = "/run/sensei/ariza" ] || etiket="sensei-ariza-sinama"
deger() { systemctl show "$birim" -p "$1" --value 2>/dev/null | head -n 1 | tr -cd 'A-Za-z0-9_.:-'; }
sonuc="$(deger Result)"
yeniden="$(deger NRestarts)"
kod="$(deger ExecMainStatus)"
an="$(date -Iseconds)"
sinir=0
[ "$sonuc" = "start-limit-hit" ] && sinir=1
if [ "$sinir" = 0 ] && journalctl -u "$birim" --since "-5min" -o cat --no-pager 2>/dev/null \
    | tail -n 40 | grep -q "Start request repeated too quickly"; then
  sinir=1
fi
if [ "$sinir" = 1 ]; then
  olay="sinir"
  ileti="yeniden başlatma sınırını aştı (10 dk'da 3 başlatma), birim durdu"
else
  olay="basarisiz"
  ileti="başarısız oldu (yeniden başlatma sınırı aşılmadı)"
fi
satir="{\"zaman\":\"$an\",\"birim\":\"$birim\",\"olay\":\"$olay\",\"sonuc\":\"$sonuc\",\"yeniden_baslatma\":\"$yeniden\",\"cikis\":\"$kod\"}"
echo "SENSEI ARIZA: $birim $ileti (sonuç=$sonuc, NRestarts=$yeniden, çıkış=$kod)"
logger -t "$etiket" -p user.err "$birim $ileti (sonuç=$sonuc, NRestarts=$yeniden, çıkış=$kod)" 2>/dev/null || true
mkdir -p "$(dirname "$dosya")"
echo "$satir" >> "$dosya"
chmod 0644 "$dosya"
# dosya şişmesin: son 50 satır
if [ "$(wc -l < "$dosya")" -gt 50 ]; then
  tail -n 50 "$dosya" > "$dosya.yeni" && mv -f "$dosya.yeni" "$dosya"
fi
exit 0
