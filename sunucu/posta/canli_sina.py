#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Canlı sınama: gerçek kimlik bilgileriyle modülün uçtan uca çalıştığını doğrular.

HİÇBİR ŞEY GÖNDERMEZ (`posta.gonder` ve `posta.onayla` hiç çağrılmaz) ve gerçek iletilerin
konu ya da gövdesini basmaz; yalnız sayı, uzunluk ve alan adı yazar. Adımlar: kutuları say,
verilen kutuda en yeni 3 iletiyi listele, birini oku, bir sınama taslağı oluştur, önizle,
gövdesini değiştirip özetin değiştiğini ve durumun sıfırlandığını doğrula, taslağı sil.

Çalıştırma (gizli değerler `posta` kümesinden, ekrana basılmadan gelir):

    python3 -I /usr/local/lib/maestro/ayar.py calistir posta -- /usr/bin/python3 canli_sina.py kutu@ornek.com [--buyuk-ek]
"""
import hashlib
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import posta  # noqa: E402
from onizleme_html import onizleme_html  # noqa: E402

SINAMA_KUTUSU = next((x.strip().lower() for x in sys.argv[1:] if "@" in x), "")
KONU = "Maestro posta sınaması (taslak, gönderilmeyecek)"


def alan(adres):
    return adres.rsplit("@", 1)[-1].lower() if "@" in (adres or "") else "(yok)"


def beklenti(kosul, aciklama):
    print(f"   {'TAMAM' if kosul else 'HATA '}  {aciklama}")
    if not kosul:
        raise SystemExit(f"Canlı sınama başarısız: {aciklama}")


def main():
    for akis in (sys.stdout, sys.stderr):
        try:
            akis.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    if not SINAMA_KUTUSU:
        raise SystemExit("Kullanım: canli_sina.py <kutu@ornek.com> [--buyuk-ek]")
    # Gönderim yolunu bu betikte tümüyle kapat: yanlışlıkla bile çağrılamasın.
    def _yasak(*_a, **_k):
        raise SystemExit("canli_sina.py gönderim/onay işlevlerini çağıramaz.")
    posta.gonder = posta.onayla = _yasak

    gecici = tempfile.mkdtemp(prefix="maestro-posta-canli-")
    os.environ["MAESTRO_POSTA_VERI"] = os.path.join(gecici, "veri")   # gerçek kayıtlara karışmasın
    tid = None
    try:
        print("1) Kutular")
        k = posta.kutular()
        alanlar = sorted({alan(u["mail"]) for u in k})
        print(f"   {len(k)} kutu, {sum(1 for u in k if u['etkin'])} etkin; alan adları: {', '.join(alanlar)}")
        beklenti(any(u["mail"].lower() == SINAMA_KUTUSU for u in k), f"{SINAMA_KUTUSU} listede")

        print(f"2) {SINAMA_KUTUSU}: en yeni 3 ileti (yalnız tarih, gönderen alan adı, konu uzunluğu)")
        s = posta.ara(SINAMA_KUTUSU, en_cok=3)
        for m in s:
            print(f"   {m['tarih']}  gönderen alanı: {alan(m['kimden_adres'])}  konu uzunluğu: {len(m['konu'])}"
                  f"  ek: {'var' if m['ek_var'] else 'yok'}")
        beklenti(len(s) > 0, "en az bir ileti bulundu")
        beklenti([m["tarih"] for m in s] == sorted((m["tarih"] for m in s), reverse=True), "sıra yeniden eskiye")

        print("3) Bir iletiyi oku (yalnız gövde uzunluğu ve ek sayısı)")
        hedef = next((m for m in s if not m.get("taslak")), s[0])
        o = posta.oku(SINAMA_KUTUSU, hedef["id"])
        print(f"   gövde uzunluğu: {len(o['govde'])} karakter; ek sayısı: {len(o['ekler'])}; "
              f"alıcı sayısı: {len(o['kime']) + len(o['bilgi'])}")
        beklenti(o["id"] == hedef["id"], "okunan ileti aranan ileti")

        print("4) Taslak oluştur (gönderilmeyecek)")
        ek = os.path.join(gecici, "maestro-sinama.txt")
        with open(ek, "w", encoding="utf-8") as d:
            d.write("Maestro posta sınaması eki.\n")
        kayit = posta.taslak_olustur(
            SINAMA_KUTUSU, kime=SINAMA_KUTUSU, konu=KONU, ekler=[ek],
            govde="Bu bir **sınama** taslağıdır; gönderilmeyecek.\n\n- madde bir\n- <script>alert(1)</script>")
        tid = kayit["tid"]
        print(f"   tid: {tid}  durum: {kayit['durum']}  özet: {kayit['ozet'][:16]}…")
        beklenti(kayit["durum"] == "bekliyor" and kayit["onay"] is None, "durum bekliyor, onay yok")

        print("5) Önizleme (Graph'tan yeniden çekilir) ve özet")
        p1 = posta.onizleme(tid)
        print(f"   gönderen alanı: {alan(p1['gonderen']['adres'])}; alıcı: {len(p1['kime'])}; "
              f"ekler: {[(e['ad'], e['boyut']) for e in p1['ekler']]}; uyarı sayısı: {len(p1['uyarilar'])}")
        for u in p1["uyarilar"]:
            print(f"   uyarı: {u}")
        beklenti(p1["ozet"] == kayit["ozet"], "önizleme özeti = kayıt özeti")
        beklenti(posta.onizleme(tid, gecmis_denetimi=False)["ozet"] == p1["ozet"], "özet yinelenen çekimde kararlı")
        beklenti(p1["konu"] == KONU and p1["kime"] and SINAMA_KUTUSU in p1["kime"][0].lower(), "konu ve alıcı Graph'ta doğru")
        beklenti(p1["govde_metin"] == "Bu bir sınama taslağıdır; gönderilmeyecek.\n\n- madde bir\n- <script>alert(1)</script>",
                 "gövde metni Graph'tan aynen döndü (script etiketi yalnız metin)")
        beklenti("<script" not in p1["govde_html"].lower(), "Graph'taki HTML'de script etiketi yok")
        beklenti(len(p1["ekler"]) == 1 and p1["ekler"][0]["ad"] == "maestro-sinama.txt"
                 and p1["ekler"][0]["boyut"] == os.path.getsize(ek), "ek adı ve boyutu doğru")
        h = onizleme_html(p1)
        beklenti("<script" not in h.lower() and KONU.split(" (")[0] in h, f"HTML önizleme üretildi ({len(h)} karakter)")

        print("6) Revize: gövde değişince özet değişmeli, durum sıfırlanmalı")
        kayit2 = posta.taslak_revize(tid, govde="Revize edilmiş sınama gövdesi.")
        p2 = posta.onizleme(tid, gecmis_denetimi=False)
        print(f"   yeni özet: {kayit2['ozet'][:16]}…  durum: {kayit2['durum']}")
        beklenti(kayit2["ozet"] != kayit["ozet"] and p2["ozet"] == kayit2["ozet"], "özet değişti")
        beklenti(kayit2["durum"] == "bekliyor" and kayit2["onay"] is None, "durum bekliyor, onay yok")
        beklenti(p2["govde_metin"] == "Revize edilmiş sınama gövdesi.", "yeni gövde Graph'ta")
        beklenti(len(p2["ekler"]) == 1 and p2["ekler"][0]["sha256"] == p1["ekler"][0]["sha256"], "ek değişmedi")

        print("7) Taslağı sil")
        silinen = posta.taslak_sil(tid)
        beklenti(silinen["durum"] == "silindi", "kayıt silindi olarak işaretli")
        kalan = posta.ara(SINAMA_KUTUSU, klasor="taslaklar", en_cok=50)
        beklenti(all(m["id"] != kayit["ileti_id"] for m in kalan), "taslak Taslaklar klasöründe değil")
        tid = None

        if "--buyuk-ek" in sys.argv:
            print("8) (isteğe bağlı) 4 MiB ek: yükleme oturumu yolu")
            buyuk = os.path.join(gecici, "maestro-buyuk.bin")
            veri = os.urandom(4 * 1024 * 1024)
            with open(buyuk, "wb") as d:
                d.write(veri)
            kayit3 = posta.taslak_olustur(SINAMA_KUTUSU, kime=SINAMA_KUTUSU, konu=KONU, govde="Büyük ek sınaması.", ekler=[buyuk])
            tid = kayit3["tid"]
            p3 = posta.onizleme(tid, gecmis_denetimi=False)
            beklenti(len(p3["ekler"]) == 1 and p3["ekler"][0]["boyut"] == len(veri)
                     and p3["ekler"][0]["sha256"] == hashlib.sha256(veri).hexdigest(), "büyük ek Graph'ta bayt bayt aynı")
            beklenti(posta.taslak_sil(tid)["durum"] == "silindi", "büyük ekli taslak silindi")
            tid = None
        print("Canlı sınama TAMAM. Hiçbir ileti gönderilmedi.")
    finally:
        if tid:
            try:
                posta.taslak_sil(tid)
                print("   (hata sonrası sınama taslağı silindi)")
            except Exception as h:  # noqa: BLE001
                print(f"   UYARI: sınama taslağı silinemedi, Taslaklar'dan elle silin: {type(h).__name__}")
        shutil.rmtree(gecici, ignore_errors=True)


if __name__ == "__main__":
    try:
        main()
    except posta.PostaHatasi as hata:
        print(f"Hata [{hata.kod}]: {hata.mesaj}", file=sys.stderr)
        sys.exit(1)
