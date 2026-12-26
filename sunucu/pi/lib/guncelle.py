# -*- coding: utf-8 -*-
"""maestro-guncelle: Maestro'nun kendi kodunu ve araçlarını GitHub'dan çekip Pi'ye kurar (2026-12-12; 3. tur 2026-12-13).

Kaynak: açık depo (maestro) ve tanımlıysa EN ÇOK BİR özel ek depo; ikisi de ~/depolar/<ad> altında. Hangi depolar, hangi adresten ve
imza denetimiyle mi: yalnız root'un /etc/maestro/guncelle-guven.json dosyasından (güven dosyası) okunur; ortam değişkeninden,
seçenekten ya da depodan ASLA:
  {"surum": 1, "depolar": {"maestro": {"url": "https://github.com/<sahip>/<depo>", "imza": "zorunlu", "kimlikli": false}, "<ek>": {...}}}
Dosya yoksa: yalnız açık depo, varsayılan adres, imza zorunlu. Dosya düz, root sahipli olmalı ve başkası yazamamalı; bilinmeyen alan,
bozuk biçim, geçersiz ad ya da adres hatadır (çıkış 2; sessiz varsayılan yok).
İmza "zorunlu" ise bir commit yalnız şu durumda kurulur: klonun adresi güven dosyasındakiyle aynı; commit origin/main'in ilk ebeveyn
zincirinde; onu, adı kurala uyan (vX.Y.Z ya da pi-YYYYAAGG-N) ve /etc/maestro/guncelle-imzacilar dosyasındaki bir anahtarla SSH imzalı,
açıklamalı bir etiket gösteriyor (etiket nesnesinin içindeki ad da aynı); yerel kopyanın ucu ya da onun ileri sarması; kurulacak her
dosyanın baytları o commit'teki blob ile aynı. Yeni ama imzasız commit'ler kurulmaz, "imza bekleyen" diye sayılır. Depodaki
surum/etiket-imzacilar yalnız kurulum için örnektir, güven kaynağı DEĞİLDİR. İmza "kapali" ise main'in ucu kurulur (uygula, son
fark'tan beri değişen ucu --commit olmadan kurmaz).
Ağa çıkan git çağrıları: imza kapalıyken "clone --quiet --depth 1 --sparse <adres> <yol>" ve "-C <yol> pull --ff-only --quiet"; imza
zorunluyken "clone --quiet --no-checkout --single-branch --branch main <adres> <yol>" ve "-C <yol> fetch --quiet --tags origin".
"kimlikli": true ise maestro-git ile, değilse düz git ile (kimlik yardımcısı, yönlendirme ve kanca kapalı). Gerisi yerel git ile,
ağsız ve belirteçsiz.
Her deponun kendi haritası vardır ve bir harita yalnız kendi deposunu anlatır: açık depoda sunucu/pi/kurulum-haritasi.json, ek depoda
maestro/kurulum-haritasi.json. Aynı hedefe iki depo dosya verirse hiçbir şey kurulmaz; ek deponun girdisinde "ustte": true varsa özel
katmanın dosyası kurulur ("özel katman üstte"). Hiçbir haritada kalmayan hedefler "yönetimden çıkan" diye yazılır, dokunulmaz.
Hangi depo dosyasının Pi'de nereye, hangi sahip ve kiple gittiği haritadadır; harita her çalıştırmada kurulacak commit'ten okunur ve
bu dosyadaki sabit güven sınırına (IZINLI kökler ve root dizinlerinde izinli adlar, YASAK, IZINLI_KIPLER, IZINLI_BIRIMLER) uymazsa
reddedilir: reddedilen haritayla hiçbir şey kurulmaz.

Dosya durumları ("taban": bu dosya için son kurulan ya da depoyla aynı görülen ya da sahibinin "koru" dediği içeriğin özeti):
  aynı · kip/sahip (içerik aynı) · eksik (Pi'de yok) · farklı (Pi tabanla aynı, depo yeni: güvenle kurulur) · bağ (hedef
  sembolik bağ; gösterdiği içerik depodaki ya da tabandaki) · Pi'de değişmiş (taban var, Pi ne tabandaki ne depodaki) ·
  BİLİNMEYEN FARK (taban yok, Pi'deki depodakinden farklı: Pi'de elle değişmiş olabilir; kırık ya da okunamayan bağ da) ·
  korunuyor (sahibi "koru" dedi: Pi'deki hâl taban, depo geride) · kurulamaz (hedef klasör ya da özel dosya) · fazladan
  (haritada var, depoda yok).
Bilinmeyen fark ve korunan dosya hiçbir bayrakla kendiliğinden kurulmaz (--zorla da kurmaz); karar dosya dosya verilir:
"fark HEDEF" içerik farkını gösterir, ardından "kur HEDEF" ya da "koru HEDEF". Kurmadan hemen önce Pi'deki dosyaya yeniden
bakılır: sınıflandırmadan sonra değiştiyse (ör. panel beklenirken Maestro düzenledi) o dosya kurulmaz, "Pi'de değişmiş (kurulum
sırasında)" denir, çıkış sıfır olmaz. Geri koymadan önce yedeğin özeti kayıttakiyle karşılaştırılır; tutmazsa o dosya geri
konmaz. Yedekler ve kayit.json fsync ile yazılır. Git hata metinlerinde ve beklenmeyen hatanın izinde adresteki kimlik
(://kullanıcı:parola@) maskelenir.
Birlikte kurulur (haritada "grup"; bugün yalnız "kimlik": github-ekip.mjs, maestro-kimlikli, maestro-git, maestro-gh): bir
çalıştırmada grubun kurulacak üyesi varsa, grubun içeriği depodan farklı bütün üyeleri de o çalıştırmada kurulabilir olmalı;
değilse grubun HİÇBİR üyesi kurulmaz (uygula atlar, nedeni ve kararı yazar; "kur HEDEF..." adı verilmeyen farklı üye varsa
reddeder). Kurulum sırası harita sırası, geri koyma tersinden; bir üyenin yedeği yok ya da bozuksa grubun hiçbir üyesi geri
konmaz, geri koyarken bir üye konamazsa harita sırasında ondan öncekiler de konmaz (yeni kabuk + eski kitaplık kalmaz).

  maestro-guncelle fark [--json] [--bildir]
      Depoları çeker, haritadaki her dosyayı Pi'dekiyle karşılaştırır; Pi'de HİÇBİR dosyayı değiştirmez (yalnız kendi durum
      dosyası). Depo başına ESKİ..YENİ commit listesi, imzalı etiket ve imza bekleyen commit sayısı, özel katmanın üstte olduğu ve
      yönetimden çıkan dosyalar, bekleyen yeniden başlatmalar ve HATA durumu da yazılır. --bildir: fark varsa sahibine tek bildirim;
      bildirim farkın içeriğine bağlıdır (dosya + özet kümesi): küme değişirse yeni bildirim, değişmezse hiç (Slack çağrısı yok).
      Depo çekilemezse bir kez bildirir.
  maestro-guncelle fark HEDEF...
      Depoyu ÇEKMEZ (son fark/uygula'daki yerel kopya). Her hedef için Pi ile depo arasındaki birleşik farkı gösterir (ekranda ilk
      EKRAN_FARK_SATIR satır; tamamı ~/.local/state/maestro/guncelle-fark/<hedef>.diff, kip 0600). Gizli değer taşıyabilecek
      dosyada içerik ne ekrana ne dosyaya yazılır, yalnız özet. Gösterilen Pi ve depo özetleri "incelendi" diye kaydedilir.
  maestro-guncelle uygula [--yalniz KALIP]... [--hepsi] [--zorla] [--commit SHA]... [--panel-bekle DK]
      Depoları çeker (imzası kapalı deponun ucu son fark'tan beri değiştiyse durur: önce fark, ya da bilerek --commit SHA); yeni
      sürümün "ayar.py dogrula" komutunu depodan koşar, eksik zorunlu ayar varsa (çıkış 5) hiçbir şey kurmaz; eksik / farklı / bağ
      durumundakileri kurar (--zorla: Pi'de değişmişleri de). Bilinmeyen fark ve korunan dosyalar listelenir, KURULMAZ. Her
      dosya önce ~/.yedek/guncelle/<zaman>/<hedef yol> altına yedeklenir (bağ, bağ olarak), sonra kurulur (root hedefleri sudo -n
      install; sahip ve kip haritadan). emin:false girdiler --hepsi olmadan kurulmaz.
      Yeniden başlatılacak birimler dosyalar kurulmadan ÖNCE durum dosyasına "bekleyen" olarak yazılır; birimler EN SONDA,
      birer kez ve yalnız çalışıyorlarsa yeniden başlatılır; maestro-panel yalnız BOŞ olduğu BİLİNİRKEN (aşağıda).
  maestro-guncelle kur HEDEF... [--hepsi] [--panel-bekle DK]
      Depoyu ÇEKMEZ; adı açıkça verilen dosyaları (tam yol, ~/ yolu ya da depo yolu; kalıp yok) depodakiyle değiştirir: bilinmeyen
      fark, Pi'de değişmiş ve korunanlar dahil. Bu üçü için önce "fark HEDEF" ile aynı Pi ve depo içeriği incelenmiş olmalı.
      Yedek, yeniden başlatma, sağlık ve geri alma uygula'daki gibi. Bir ad bile kurulamıyorsa hiçbir şey yapılmaz.
  maestro-guncelle koru HEDEF...
      Depoyu ÇEKMEZ, Pi'de hiçbir dosyayı değiştirmez. Pi'deki hâli taban sayar ("korunuyor"): uygula kurmaz, fark ve günlük
      denetim raporlamaya devam eder. Önce "fark HEDEF" ile aynı içerik incelenmiş olmalı. Geri dönüş: "kur HEDEF".
  maestro-guncelle uygula --kip [--yalniz KALIP]... [--hepsi]
      Yalnız kip/sahip durumundakiler: chmod/chown, yeniden başlatma yok.
  maestro-guncelle yeniden-baslat [--panel-bekle DK]
      Depoyu ÇEKMEZ. Bekleyen yeniden başlatmaları (diskteki dosya çalışan süreçten yeni) tamamlar; panelle birlikte bekleyen
      static/ dosyalarını (farklı, eksik, bağ) panel yeniden başlarken kurar. Bekleyen yoksa bir şey yapmaz.
  maestro-guncelle geri-al [ZAMAN] [--panel-bekle DK]
      Son (ya da verilen) uygulamayı yedekten geri koyar. Geri almanın kendisi de yedeklenir: o da geri alınabilir. ZAMAN verilmezse
      ilk kurulumu geri almaz (program kalkardı): nedenini söyleyip durur.
  maestro-guncelle depo-gecis DEPO [--geri]
      Yerel kopyayı yeni başlangıçlı (geçmişi ortak olmayan) depoya geçirir: yeni kopya ~/depolar/<ad>.yeni'de hazırlanır ve denetlenir,
      eskisi ~/.yedek/depo-gecis/<zaman>/<ad> altına taşınır, yenisi yerine konur. KURULU HİÇBİR DOSYA ve durum kaydı (taban, korunan,
      kurulu commit) değişmez, birim başlatılmaz. Başarısızlıkta asıl kopya yerindedir. --geri: eski kopyayı geri koyar.
  maestro-guncelle durum
      Yalnız okur (ağ yok, kilit yok, hiçbir dosya yazılmaz): güven dosyası, durum dosyasının sağlığı, HATA işareti, bekleyen yeniden
      başlatmalar, korunan dosyalar, kurulu commit, imza bilgisi, son çalıştırmalar.

Panel kuralı: maestro-panel yalnız /saglik yanıt verip boş dediğinde (claude.mesgul yok, kuyruk 0, bekleyen_kart 0, arkaplan 0)
yeniden başlatılır. Meşgulse ya da YANIT YOKSA (durum bilinmiyor) en çok --panel-bekle dk (varsayılan 30) beklenir, sonra
yeniden başlatma ertelenir ("bekleyen"; fark, durum ve günlük denetim her seferinde söyler; sonraki uygula ya da yeniden-baslat
tamamlar). Panel çalışmıyorsa yeniden başlatılmaz. Yeniden başlatmadan sonra sağlıksızsa bekleyen bütün çalıştırmaların
dosyaları en yeniden eskiye geri konur; sağlıksız birimler boşluk beklenmeden (bozuk kodla çalışıyorlar) yeniden başlatılır,
öbürleri panel kuralıyla; geri alınan birimin başlatma sınırı (start-limit-hit) önce "systemctl --user reset-failed" ile
sıfırlanır. Geri almadan sonra da sağlıksızsa HATA durumu: çıkış 2, durum dosyasında "hata" işareti (fark ve durum her seferinde
söyler, fark çıkışı 2 olur); işaret birimler yeniden sağlıklı görülünce kalkar. Panel boş görüldükten sonra (static/ kurulur)
yeniden başlatmadan HEMEN önce /saglik bir daha sorulur; meşgulse static/ geri çekilir (panel her istekte diskten okur: eski süreç
yenisini sunmasın) ve beklemeye dönülür: bu boş-karar ile yeniden başlatma arasındaki pencereyi daraltır, tam kapatmaz. static/
yalnız panel hemen ardından yeniden başlatılacaksa (ya da panel çalışmıyorsa) kurulu kalır; süre dolarsa static/ kurulmamış, panel
bekleyen kalır. Geri çekilen static/ kayıttan çıkar (geri-al ona dokunmaz); geri çekilemezse panel dosyaları sağlıksız sayılır.

Durum ~/.local/state/maestro/guncelle.json: çalıştırma kayıtları, bekleyen yeniden başlatmalar, taban, korunan ve incelenen
dosyalar, kurulu commit, HATA işareti, bildirim. Yazma atomik (geçici dosya + fsync + yeniden adlandırma); her çalıştırmanın ilk
yazımından önce okunan sağlam hâl guncelle.json.onceki olarak saklanır. Durum dosyası okunamazsa (bozuk JSON, beklenmeyen yapı ya
da kendisi yok ama .onceki var) araç DURUR: hiçbir şey kurmaz, hiçbir dosyaya dokunmaz, ne yapılacağını yazar (çıkış 2).
Yedekler: dosya başına son 5 yedek kalır; eskileri silinmez, ~/.yedek/guncelle/eski/<zaman>/... altına taşınır.
Kilit ~/.local/state/maestro/guncelle.kilit: ikinci çalıştırma "sürüyor" deyip çıkar (durum kilit almaz).
Kendi dosyası (maestro-guncelle, guncelle.py, kararlilik.py) değişirse o çalıştırma eski kodla biter ve bunu söyler.

Çıkış kodları: 0 tamam / fark yok; 1 fark var (fark, durum) ya da bilinmeyen fark / Pi'de değişmiş / kurulamaz dosya atlandı
(uygula); 2 hata (beklenmeyen istisna dahil; durum dosyası okunamadı; geri koyma eksik kaldı; geri almadan sonra hâlâ sağlıksız;
açık HATA işareti varken fark ve durum); 3 yeniden başlatma bekliyor (panel meşgul ya da yanıtsız; dosyalar kuruldu); 4 yeniden
başlatmadan sonra sağlıksızdı, geri alındı ve geri alınmış hâl sağlıklı; 75 başka bir çalıştırma sürüyor; 128+sinyal kesildi.
Ortam (sınama ve ilk kurulum için): MAESTRO_GUNCELLE_SUDO ("sudo -n"), MAESTRO_GUNCELLE_SYSTEMCTL, MAESTRO_GUNCELLE_PANEL_SAGLIK,
MAESTRO_GUNCELLE_PANEL_BEKLE_DK. Neyin nereden kurulacağına ve git'in kendisine ilişkin hiçbir şey ortamdan okunmaz; gerçek çalıştırmada
GIT_* değişkenleri temizlenir, genel ve sistem git ayarı kapatılır, PATH sabittir (ortami_sabitle).
"""
import argparse
import base64
import copy
import difflib
import fnmatch
import hashlib
import json
import os
import posixpath
import re
import shlex
import shutil
import signal
import stat
import sys
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kararlilik as kr  # noqa: E402

try:
    import fcntl
except ImportError:                                      # Windows (yalnız yerel sınama)
    fcntl = None
try:
    import msvcrt
except ImportError:
    msvcrt = None

ACIK_DEPO = "maestro"                                    # açık depo: kod, sürüm etiketi, panelin commit bilgisi bundan
ACIK_URL = "https://github.com/ubden/maestro"            # güven dosyası yoksa
HARITA = "sunucu/pi/kurulum-haritasi.json"               # açık deponun haritası
OZEL_HARITA = "maestro/kurulum-haritasi.json"            # tanımlıysa özel ek deponun haritası
# Güven kararı YALNIZ bu iki root dosyasından (ortam değişkeni, seçenek ya da depodaki kopya değil)
GUVEN_DOSYASI, IMZACILAR = "/etc/maestro/guncelle-guven.json", "/etc/maestro/guncelle-imzacilar"
GUVEN_EN_COK = 64 * 1024
IMZA_KIPLERI = ("zorunlu", "kapali")
# Üçü de fullmatch ile kullanılır
URL_RE = re.compile(r"https://github\.com/[A-Za-z0-9-]{1,39}/(?!\.{1,2}$)[A-Za-z0-9._-]{1,100}")
DEPO_ADI_RE = re.compile(r"[a-z0-9][a-z0-9-]{0,39}")
ETIKET_RE = re.compile(r"v\d+\.\d+\.\d+|pi-\d{8}-\d{1,3}")
# İmzacılar satırı: "<ad> namespaces=\"git\" ssh-ed25519 AAAA… [açıklama]"; joker, virgüllü ad ve başka seçenek yok
IMZACI_RE = re.compile(r'([A-Za-z0-9][A-Za-z0-9@._-]*) namespaces="git" (ssh-ed25519|sk-ssh-ed25519@openssh\.com) ([A-Za-z0-9+/]+={0,2})(?: .*)?')
KLON = ("clone", "--quiet", "--depth", "1", "--sparse")  # imza kapalı: maestro-git'in kabul ettiği klon biçimi (kısmi klon/--filter yok)
CEK = ("pull", "--ff-only", "--quiet")
ANA_DAL = "main"                                         # kurulum yalnız bu daldan (ana_dala_don)
UZAK_UC = "refs/remotes/origin/" + ANA_DAL
KLON_IMZALI = ("clone", "--quiet", "--no-checkout", "--single-branch", "--branch", ANA_DAL)
CEK_IMZALI = ("fetch", "--quiet", "--tags", "origin")
ZINCIR_EN_COK = 2000                                     # imzalı etiket ana dalın son bu kadar commit'inde aranır
# Her yerel git çağrısının başında: yerel kopyadaki kanca, dosya izleyici ve "replace" kayıtları karara karışmasın
YEREL_ONEK = ("--no-replace-objects", "-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false")
# Kimliksiz ağ çağrısı (açık depo): kimlik yardımcısı yok, başka adrese yönlendirme yok
AG_ONEK = ("-c", "credential.helper=", "-c", "http.followRedirects=false")
# Yalnız SSH imzası sayılır: PGP ve X.509 imzasını "doğrulayan" bir program hiç çalışmasın
IMZA_ONEK = ("-c", "gpg.ssh.program=ssh-keygen", "-c", "gpg.program=/bin/false", "-c", "gpg.openpgp.program=/bin/false",
             "-c", "gpg.x509.program=/bin/false")
# Yerel kopyanın ayarında bulunabilecek anahtarlar (github-ekip.mjs IZINLI_AYAR ile aynı küme + extensions.objectformat): adresi
# çeviren (url.*, include*), komut çalıştıran (core.sshcommand, core.hookspath, core.fsmonitor, filter.*, credential.*, gpg.*) ve
# içeriği başka yerden alan (promisor, vekil) anahtarlar listede yoktur
IZINLI_GIT_AYARI = re.compile(
    r"(?i)core\.(?:repositoryformatversion|filemode|bare|logallrefupdates|ignorecase|symlinks|precomposeunicode|autocrlf|eol|sparsecheckout|"
    r"sparsecheckoutcone)|index\.sparse|remote\..+\.(?:url|fetch|pushurl|tagopt)|branch\..+\.(?:remote|merge|rebase)|user\.(?:name|email)|"
    r"pull\.(?:rebase|ff)|push\.(?:default|autosetupremote)|fetch\.prune|init\.defaultbranch|extensions\.(?:worktreeconfig|objectformat)")
IZINLI_FETCH = ("+refs/heads/%s:%s" % (ANA_DAL, UZAK_UC), "+refs/heads/*:refs/remotes/origin/*")
SURUM_ETIKETI = "v[0-9]*"                                # sürüm etiketi kalıbı (vX.Y.Z)
SURUM_DOSYASI = "kurulu-surum.json"                      # durum dizininde: {"surum", "commit", "tarih"}; panel /saglik okur
AYAR_KAYNAK, AYAR_EKSIK = "sunucu/pi/lib/ayar.py", 5     # kurmadan önce depodaki yeni sürümün "dogrula" komutu; 5: zorunlu ayar eksik
GECIS_DIZINI = "/.yedek/depo-gecis"                      # ~ altında: depo-gecis'in kenara aldığı yerel kopyalar
YENI_EK = ".yeni"                                        # hazırlanan yerel kopya: ~/depolar/<ad>.yeni
SABIT_YOL = "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
SAHIPLER = ("ubden", "root")
YEDEK_SAKLA = 5
KAYIT_SAKLA = 50
COMMIT_EN_COK = 20
BOS_YER_KAT, BOS_YER_EN_AZ = 3, 50 * 1024 * 1024        # kurulumdan önce: toplam boy × 3, en az 50 MB boş yer
PANEL = "maestro-panel"
PANEL_SAGLIK = "http://127.0.0.1:8081/saglik"
PANEL_BEKLE_DK = 30
PANEL_YOKLA_SN = 30
SAGLIK_SN = 90                  # yeniden başlatmadan sonra birimin etkinleşmesi / panelin /saglik ok vermesi için en uzun süre
SAKIN_SN = 5                    # etkin göründükten sonra ikinci yoklamaya dek (hemen çöken birimi yakalamak için)
LISTE_EN_COK = 40               # insan çıktısında liste başına en çok satır (--json'da hepsi; karar isteyenler hep tam)
EKRAN_FARK_SATIR = 80           # "fark HEDEF": ekranda en çok bu kadar fark satırı (tamamı dosyada)
FARK_DIZINI = "guncelle-fark"   # durum dizininde tam farkların klasörü
GECICI_EK = ".guncelle-yeni"    # kurulum sırasındaki geçici dosya adı eki (yalnız bunlar temizlenir)
CALISTIRMA_RE = re.compile(r"^\d{8}-\d{6}(-\d+)?$")
BIRIM_RE = re.compile(r"^(sistem:)?[A-Za-z0-9@._-]+$")
GRUP_RE = re.compile(r"[a-z]{1,16}")                   # haritada "grup": kısa, küçük harfli ad (fullmatch)
KIP_RE = re.compile(r"^0?[0-7]{3}$")
YEDEK_ADI_RE = re.compile(r"\.yedek|\.(eski|onceki|bak|orig)$")   # *.yedek*, *.eski, *.onceki, *.bak, *.orig: hiç kurulmaz
GIZLI_AD_RE = re.compile(r"(?i)(\.env$|\.pem$|\.key$|secret|token|credential|password|parola|sifre|şifre)")
CALISTIRILABILIR_UZANTI = (".sh", ".py", ".mjs")
CALISIYOR = ("active", "activating", "reloading")
KURULACAK = ("eksik", "farkli", "bag", "pi_degismis")          # uygula: pi_degismis yalnız --zorla ile
KUR_ACIK = KURULACAK + ("bilinmeyen", "korunan")               # kur HEDEF: adı açıkça verilince
INCELEME_GEREK = ("bilinmeyen", "pi_degismis", "korunan")      # kur ve koru öncesi "fark HEDEF" ile incelenmiş olmalı
DURUMLAR = ("farkli", "bilinmeyen", "pi_degismis", "korunan", "bag", "eksik", "kip", "engel")

# Güven sınırı: depoya (ana dala) yazabilen, bir sonraki uygula ile Pi'de buralara (root dahil) dosya yazar. Harita bunların
# dışına çıkamaz. (önek, dizinin sahibi, izinli ad kalıbı (önekten sonraki göreli yol; None: her ad), yalnız emin:false mi).
# "/" ile biten klasör öneki, bitmeyen tam dosya yoludur. Root sahipli dizinlerde adlar kapalıdır: /usr/local/bin ve sbin PATH'te
# sistem komutlarını gölgeleyemez, /etc/systemd/system'e yalnız bu birimler (drop-in yok). /usr/local/lib/maestro/'da .mjs yalnız
# tam adıyla github-ekip.mjs (maestro-kimlikli onu root olarak node ile çalıştırır); başka .mjs adı reddedilir.
IZINLI = (
    ("/usr/local/bin/", "root", r"maestro-[a-z0-9][a-z0-9-]*", False),
    ("/usr/local/sbin/", "root", r"maestro-kimlikli", False),
    ("/usr/local/lib/maestro/", "root",
     r"[a-z0-9_][a-z0-9_-]*\.(?:py|sh|json)|github-ekip\.mjs|ortak/maestro-[a-z0-9][a-z0-9-]*|posta/(?:[a-z0-9_]+\.py|BENIOKU\.md)",
     False),
    ("/etc/systemd/system/", "root", r"maestro-yedek\.(?:service|timer)", True),
    ("~/.config/systemd/user/", "ubden",
     r"maestro[a-z0-9-]*\.(?:service|timer)|maestro[a-z0-9-]*\.service\.d/[a-z0-9][a-z0-9_.-]*\.conf", False),
    ("~/maestro-panel/", "ubden", None, False), ("~/maestro-slack/", "ubden", None, False), ("~/maestro-uyan/", "ubden", None, False),
    ("~/maestro/.claude/", "ubden", None, False), ("~/maestro/CLAUDE.md", "ubden", None, False), ("~/maestro/bin/", "ubden", None, False),
    ("~/.claude/bin/", "ubden", None, False), ("~/.claude/credentials/services.json", "ubden", None, False),
    ("~/.claude/credentials/infisical.json", "ubden", None, False),
    # haritanın 2026-12-12'deki gerçek hedeflerinden (kurulum betikleri ve birimler bu yolları kullanıyor):
    ("~/.local/bin/maestro-claude-anahtar", "ubden", None, False), ("~/.local/bin/maestro-oturum-denetim", "ubden", None, False),
    ("~/.local/lib/maestro/microsoft365-mcp/", "ubden", None, False), ("~/araclar/muzik/", "ubden", None, False),
)
YASAK = ("~/maestro/hafiza/", "~/.ssh/", "/etc/maestro/", "/etc/sudoers", "~/.local/state/", "~/.yedek/", "~/depolar/",
         "/etc/systemd/system/cloudflared.service", "/etc/cloudflared/")
IZINLI_KIPLER = ("0600", "0640", "0644", "0700", "0750", "0755")      # dünyaya yazılabilir, setuid/setgid/yapışkan kip yok
# Yeniden başlatılabilir birimler (kapalı liste, yalnız kullanıcı birimleri): haritanın yeniden_baslat alanı bunların dışına
# çıkamaz; ayrıca dosyası değişen kullanıcı zamanlayıcıları (maestro*.timer) yeniden kurulur. Sistem birimi yeniden başlatılmaz.
IZINLI_BIRIMLER = ("maestro-panel", "maestro-slack", "maestro-uyan", "maestro-merkez", "maestro-terminal")
ZAMANLAYICI_RE = re.compile(r"^maestro[a-z0-9-]*\.timer$")
# ssh, sudo, ağ ve tünel birimleri hiçbir biçimde (hedef birim dosyası, drop-in, yeniden başlatma): cloudflared uzaktan erişimin
# kendisidir, güncelleyici asla dokunmaz.
YASAK_BIRIM_RE = re.compile(r"(?i)(ssh|sudo|cloudflared|network|wpa_supplicant|dhcpcd|resolved|tailscale|wireguard|wg-quick|"
                            r"openvpn|zerotier|ngrok|frpc|frps|tunnel|tunel|tünel|vpn)")

TAMAM, FARK_VAR, HATA, BEKLIYOR, SAGLIKSIZ, SURUYOR = 0, 1, 2, 3, 4, 75


KIMLIK_URL_RE = re.compile(r"://[^/\s]+@")       # kimlik bölümünün SON @'ine dek (parolada @ olsa da); sunucu ve yol kalır


def kimlik_gizle(metin):
    """Hata metnindeki adreste kimlik (://kullanıcı:parola@ ya da ://belirteç@) varsa ://***@ olur. Slack bildirimine, durum
    dosyasına ve ekrana giden git hata metinleri buradan geçer."""
    return KIMLIK_URL_RE.sub("://***@", str(metin))


class GuncelleHatasi(Exception):
    pass


class DurumBozuk(GuncelleHatasi):
    """Durum dosyası okunamadı: araç durur, hiçbir dosyaya (durum dosyası dahil) dokunmaz."""


class CekimHatasi(GuncelleHatasi):
    """Depo klonlanamadı ya da çekilemedi (ağ, kimlik, onay). anahtar: aynı hatanın yinelenip yinelenmediğine bakmak için."""

    def __init__(self, metin, anahtar):
        super().__init__(kimlik_gizle(metin))
        self.anahtar = anahtar


class GuvenHatasi(CekimHatasi):
    """Güven dosyası ya da imzacılar dosyası yok, bozuk ya da güvenilmez: hiçbir depo çekilmez, hiçbir dosya kurulmaz. geri-al ve
    depo-gecis --geri bu dosyaları istemez (yanlış sırada kurulan güncelleyici önceki sürümüne dönebilsin)."""

    def __init__(self, metin):
        super().__init__("%s. Hiçbir şey çekilmedi, kurulmadı.\n"
                         "  Ne yapılır: %s (hangi depolar, adresleri, imza kipi) ve imza zorunluysa %s root:root 0644 olarak yerine konur; "
                         "biçimleri BENIOKU 'Güven dosyası' bölümünde. Güncelleyici bu dosyalardan önce kurulduysa önceki sürüme dönüş: "
                         "maestro-guncelle geri-al" % (metin, GUVEN_DOSYASI, IMZACILAR), "guven")


class Suruyor(Exception):
    pass


class Kesildi(BaseException):
    """SIGTERM/SIGHUP: KeyboardInterrupt gibi yakalanır, kurulum yarıdaysa geri konur ya da "bekleyen" kaydı kalır."""

    def __init__(self, sinyal):
        super().__init__("sinyal %d" % sinyal)
        self.sinyal = sinyal


# ------------------------------------------------------------------------------------------------ dış dünya
def _bos_yer(yol):
    yol = os.path.abspath(yol)
    while not os.path.isdir(yol) and os.path.dirname(yol) != yol:
        yol = os.path.dirname(yol)
    return shutil.disk_usage(yol).free


class Ortam:
    """Dış dünya (sınamada sahtesi verilir): dosya sistemi kökü, ev, komut çalıştırıcı (git, sudo, systemctl), HTTP, saat.
    Yollar "mantıksal" yazılır (/usr/local/bin/x, /home/ubden/...); diskteki yer kok + mantıksal yoldur (Pi'de kok boş)."""

    def __init__(self, ev=None, kok="", calistir=kr.komut, http=kr.http_json, simdi=time.time, uyu=time.sleep, cikis=None,
                 git=None, git_yerel=None, sudo=None, systemctl=None, durum_dizini=None, slack=None, telefon=None,
                 kendi=None, ic_birimler=None, bos_yer=None, kimlik=None, kip_denetle=None):
        self.ev = (ev or os.path.expanduser("~")).rstrip("/")
        self.kok = kok or ""
        self.calistir, self.http, self.simdi, self.uyu = calistir, http, simdi, uyu
        self.cikis = cikis or sys.stdout
        self.git = list(git or ["maestro-git"])              # kimlikli ağ çağrısı (yalnız sınamada başka; ortamdan okunmaz)
        self.git_yerel = list(git_yerel or ["git"])
        self.sudo = sudo if sudo is not None else shlex.split(os.environ.get("MAESTRO_GUNCELLE_SUDO", "sudo -n"))
        self.systemctl = systemctl or shlex.split(os.environ.get("MAESTRO_GUNCELLE_SYSTEMCTL") or "systemctl")
        self._depolar = None
        self.imza_bilgisi = {}                               # depo -> {"kip", "etiket", "commit", "bekleyen"} (son hazirla)
        self.panel_saglik = os.environ.get("MAESTRO_GUNCELLE_PANEL_SAGLIK") or PANEL_SAGLIK
        self.durum_dizini = durum_dizini or (self.fs(self.ev + "/.local/state/maestro") if self.kok else kr.DURUM_DIZIN)
        self.slack = slack or kr.slack_surec
        self.telefon = telefon or kr.telefon
        self.kendi = kendi                                   # kendi dosyalarımızın disk yolları (None: bu süreçten bulunur)
        self.ic_birimler = ic_birimler if ic_birimler is not None else kendi_birimleri()   # bu sürecin içinde çalıştığı birimler
        self.bos_yer = bos_yer or _bos_yer
        if kimlik is None and hasattr(os, "getuid"):
            kimlik = {"root": (0, 0), "ubden": (os.getuid(), os.getgid())}
        self.kimlik = kimlik                                 # sahip -> (uid, gid) beklenen
        self.kip_denetle = (kimlik is not None and os.name == "posix") if kip_denetle is None else kip_denetle

    @property
    def depolar(self):
        """{ad: {"url", "imza", "kimlikli"}}, açık depo önce. İlk istendiğinde güven dosyasından okunur: geri-al ve durum onsuz da
        çalışır."""
        if self._depolar is None:
            self._depolar = guven_oku(self)
        return self._depolar

    def fs(self, yol):
        return self.kok + yol if self.kok else yol

    def yaz(self, *s):
        print(*s, file=self.cikis)
        try:
            self.cikis.flush()
        except (AttributeError, ValueError):
            pass

    def goster(self, yol):
        return "~" + yol[len(self.ev):] if yol == self.ev or yol.startswith(self.ev + "/") else yol

    def yedek_kok(self):
        return self.fs(self.ev + "/.yedek/guncelle")

    def depo_yolu(self, ad):
        return self.fs(self.ev + "/depolar/" + ad)

    def komut(self, argv, zaman_asimi=120, hata=None):
        kod, cikti, err = self.calistir(list(argv), zaman_asimi)
        if kod != 0 and hata:
            raise GuncelleHatasi(kimlik_gizle("%s: %s" % (hata, ((err or "") + (cikti or "")).strip()[-300:] or "çıkış %s" % kod)))
        return kod, cikti or "", err or ""


class Kilit:
    """Süreçler arası kilit (flock; Windows'ta msvcrt). Alınamazsa Suruyor."""

    def __init__(self, yol):
        self.yol, self.f = yol, None

    def __enter__(self):
        os.makedirs(os.path.dirname(self.yol) or ".", exist_ok=True)
        f = open(self.yol, "a+")
        try:
            if fcntl:
                fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            elif msvcrt:
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            f.close()
            raise Suruyor(self.yol)
        self.f = f
        return self

    def __exit__(self, *a):
        try:
            if fcntl:
                fcntl.flock(self.f.fileno(), fcntl.LOCK_UN)
            elif msvcrt:
                self.f.seek(0)
                msvcrt.locking(self.f.fileno(), msvcrt.LK_UNLCK, 1)
        except OSError:
            pass
        self.f.close()
        return False


def _sinyal(no, _cerceve):
    raise Kesildi(no)


def sinyalleri_kur():
    eski = {}
    for ad in ("SIGTERM", "SIGHUP"):
        no = getattr(signal, ad, None)
        if no is None:
            continue
        try:
            eski[no] = signal.signal(no, _sinyal)
        except (ValueError, OSError):                    # ana iş parçacığı değil
            pass
    return eski


def sinyalleri_geri(eski):
    for no, h in eski.items():
        try:
            signal.signal(no, h)
        except (ValueError, OSError, TypeError):
            pass


# ------------------------------------------------------------------------------------------------ güven dosyası
def _uyari(metin):
    """Ekran çıktısına (ör. --json) karışmasın diye stderr'e."""
    print("maestro-guncelle: %s" % metin, file=sys.stderr)


def _root_dosyasi(o, yol):
    """Root'un güven dosyasını okur (bayt; yoksa None). Bağ izlenmez; düz dosya değilse ya da (Pi'de) dosyanın veya klasörünün sahibi
    root değilse, grup ya da başkası yazabiliyorsa GuvenHatasi. Denetim açılmış dosya üzerinde yapılır (yol sonradan değişemez)."""
    p = o.fs(yol)
    try:
        fd = os.open(p, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0))
    except FileNotFoundError:
        return None
    except OSError as e:
        raise GuvenHatasi("%s okunamadı ya da sembolik bağ (%s)" % (yol, type(e).__name__))
    with os.fdopen(fd, "rb") as f:
        st = os.fstat(f.fileno())
        if not stat.S_ISREG(st.st_mode):
            raise GuvenHatasi("%s düz dosya değil" % yol)
        if o.kip_denetle:
            for b, ad in ((st, yol), (os.stat(os.path.dirname(p)), posixpath.dirname(yol) + "/")):
                if b.st_uid != o.kimlik["root"][0]:
                    raise GuvenHatasi("%s sahibi root değil" % ad)
                if b.st_mode & 0o022:
                    raise GuvenHatasi("%s root'tan başkasına yazılabilir (kip %04o)" % (ad, stat.S_IMODE(b.st_mode)))
        veri = f.read(GUVEN_EN_COK + 1)
    if len(veri) > GUVEN_EN_COK:
        raise GuvenHatasi("%s çok büyük" % yol)
    return veri


def _tekil(ciftler):
    s = dict(ciftler)
    if len(s) != len(ciftler):
        raise ValueError("yinelenen alan")
    return s


def guven_coz(veri):
    """Güven dosyasının içeriği → {ad: {"url", "imza", "kimlikli"}} (açık depo önce). SIKI: bilinmeyen ya da eksik alan, bozuk
    biçim, ikinci ek depo hatadır; hiçbiri sessizce varsayılana dönmez."""
    try:
        j = json.loads(veri.decode("utf-8"), object_pairs_hook=_tekil)
    except ValueError as e:                              # UnicodeDecodeError da ValueError'dır
        raise GuvenHatasi("%s çözülemedi (%s)" % (GUVEN_DOSYASI, str(e)[:120]))

    def olmaz(neden):
        raise GuvenHatasi("%s geçersiz: %s" % (GUVEN_DOSYASI, neden))
    if not isinstance(j, dict) or set(j) != {"surum", "depolar"}:
        olmaz('alanları tam olarak "surum" ve "depolar" olmalı')
    if type(j["surum"]) is not int or j["surum"] != 1:
        olmaz("surum 1 olmalı")
    if not isinstance(j["depolar"], dict) or ACIK_DEPO not in j["depolar"]:
        olmaz("depolar bir nesne olmalı ve %s içermeli" % ACIK_DEPO)
    if len(j["depolar"]) > 2:
        olmaz("açık depodan başka en çok bir ek depo olabilir")
    sonuc = {}
    for ad in sorted(j["depolar"], key=lambda a: (a != ACIK_DEPO, a)):
        x = j["depolar"][ad]
        if not DEPO_ADI_RE.fullmatch(ad):
            olmaz("depo adı geçersiz (%s)" % ad[:60])
        if not isinstance(x, dict) or set(x) != {"url", "imza", "kimlikli"}:
            olmaz('%s: alanları tam olarak "url", "imza", "kimlikli" olmalı' % ad)
        if not isinstance(x["url"], str) or not URL_RE.fullmatch(x["url"]):
            olmaz("%s: url https://github.com/<sahip>/<depo> biçiminde olmalı" % ad)
        if x["imza"] not in IMZA_KIPLERI:
            olmaz("%s: imza %s olmalı" % (ad, " ya da ".join(IMZA_KIPLERI)))
        if not isinstance(x["kimlikli"], bool):
            olmaz("%s: kimlikli true/false olmalı" % ad)
        sonuc[ad] = dict(x)
    return sonuc


def imzacilar_oku(o):
    """İmzacılar dosyasındaki adlar. Dosya yoksa, boşsa (yalnız açıklama satırı da boştur) ya da bir satırı bozuksa GuvenHatasi:
    imza denetlenemeden hiçbir şey çekilmez."""
    veri = _root_dosyasi(o, IMZACILAR)
    if veri is None:
        raise GuvenHatasi("imza zorunlu ama imzacılar dosyası yok (%s)" % IMZACILAR)
    adlar = []
    for no, s in enumerate(veri.decode("utf-8", "replace").splitlines(), 1):
        s = s.strip()
        if not s or s.startswith("#"):
            continue
        m = IMZACI_RE.fullmatch(s)
        try:
            tur = m.group(2).encode() if m else b""
            gecerli = bool(m) and base64.b64decode(m.group(3), validate=True).startswith(len(tur).to_bytes(4, "big") + tur)
        except ValueError:
            gecerli = False
        if not gecerli:
            raise GuvenHatasi('%s satır %d geçersiz (beklenen: <ad> namespaces="git" ssh-ed25519 <açık anahtar>)' % (IMZACILAR, no))
        adlar.append(m.group(1))
    if not adlar:
        raise GuvenHatasi("imza zorunlu ama imzacılar dosyası boş (%s: hiçbir açık anahtar yok)" % IMZACILAR)
    return adlar


def guven_oku(o):
    """Hangi depolar, hangi adresten, imza denetimiyle mi: yalnız root'un güven dosyasından. Dosya yoksa yalnız açık depo, varsayılan
    adres, imza zorunlu. İmzası zorunlu depo varsa imzacılar dosyası da geçerli olmalı."""
    veri = _root_dosyasi(o, GUVEN_DOSYASI)
    if veri is None:
        depolar = {ACIK_DEPO: {"url": ACIK_URL, "imza": "zorunlu", "kimlikli": False}}
    else:
        depolar = guven_coz(veri)
    if any(x["imza"] == "zorunlu" for x in depolar.values()):
        try:
            imzacilar_oku(o)
        except GuvenHatasi as e:
            if veri is None:
                raise GuvenHatasi("güven dosyası yok (%s): bu durumda yalnız açık depo imza zorunlu olarak kullanılır; %s"
                                  % (GUVEN_DOSYASI, str(e).split(". Hiçbir şey", 1)[0]))
            raise
    return depolar


def imza_zorunlu_mu(o=None):
    """Panelin onay kuralı için: tanımlı BÜTÜN depolarda imza zorunlu mu? Yalnız root dosyalarına bakar; dosya bozuksa, güvenilmezse ya
    da okunamıyorsa False (kart sorulur)."""
    try:
        return all(x["imza"] == "zorunlu" for x in guven_oku(o or Ortam()).values())
    except Exception:                                    # noqa: BLE001 (kuşkuda kart)
        return False


# ------------------------------------------------------------------------------------------------ harita
def harita_yolu(depo):
    return HARITA if depo == ACIK_DEPO else OZEL_HARITA


def _glob_mu(s):
    return "*" in s or "?" in s


def kalip_re(kalip):
    """Depo içi kalıp → düzenli ifade. * ve ? '/' geçmez; ** her derinlik ('**/' sıfır ya da daha çok klasör)."""
    i, r = 0, ""
    while i < len(kalip):
        if kalip.startswith("**/", i):
            r, i = r + "(?:.*/)?", i + 3
        elif kalip.startswith("**", i):
            r, i = r + ".*", i + 2
        elif kalip[i] == "*":
            r, i = r + "[^/]*", i + 1
        elif kalip[i] == "?":
            r, i = r + "[^/]", i + 1
        else:
            r, i = r + re.escape(kalip[i]), i + 1
    return re.compile(r + r"\Z")


def birim_listesi(g):
    y = g.get("yeniden_baslat") or []
    return [y] if isinstance(y, str) else list(y)


def kip_bicimi(kip):
    return kip.rjust(4, "0") if isinstance(kip, str) else kip


def birim_sorunu(ad):
    """yeniden_baslat birimi kapalı listede mi? Sorun metni ya da None."""
    if not isinstance(ad, str) or not BIRIM_RE.match(ad):
        return "birim adı geçersiz"
    if YASAK_BIRIM_RE.search(ad):
        return "ssh, sudo, ağ ve tünel birimleri yasak"
    if ad.startswith("sistem:"):
        return "sistem birimi yeniden başlatılmaz (yalnız izinli kullanıcı birimleri)"
    if (ad[:-len(".service")] if ad.endswith(".service") else ad) not in IZINLI_BIRIMLER:
        return "yeniden başlatılabilir birimler dışında (izinli: %s)" % ", ".join(IZINLI_BIRIMLER)
    return None


def birim_izinli(b):
    """(kapsam, ad) yeniden başlatılabilir mi: izinli kullanıcı birimi ya da dosyası haritadan gelen maestro*.timer."""
    if b[0] != "kullanici" or YASAK_BIRIM_RE.search(b[1]):
        return False
    return birim_sorunu(b[1]) is None or bool(ZAMANLAYICI_RE.match(b[1]))


def izin_sorunu(hedef, emin, sahip=None, dosya=None):
    """Güven sınırı. hedef "~/..." ya da "/..." yazımı (girdi hedefi ya da açılmış tek dosya). dosya: ad kuralı da denetlenir
    (varsayılan: hedef "/" ile bitmiyorsa). sahip verilirse dizinin sahibiyle aynı olmalı. Sorun metni ya da None."""
    h = posixpath.normpath(hedef) + ("/" if hedef.endswith("/") else "")
    if dosya is None:
        dosya = not hedef.endswith("/")
    parcalar = [p for p in h.split("/") if p]
    if parcalar and parcalar[-1].endswith(".env"):
        return "*.env hedefi yasak"
    if ".git" in parcalar:
        return ".git yasak"
    for p in YASAK:
        if h.startswith(p) or h.rstrip("/") == p.rstrip("/"):
            return "yasak hedef (%s)" % p
    if h.startswith("/etc/systemd/") or h.startswith("~/.config/systemd/"):
        if any(YASAK_BIRIM_RE.search(p) for p in parcalar[2:]):
            return "ssh, sudo, ağ ve tünel birimleri yasak"
        if h.startswith("/etc/systemd/") and any(p.endswith((".d", ".wants", ".requires")) for p in parcalar[3:]):
            return "sistem birimi drop-in'i ve bağımlılık klasörü yasak"
    for onek, kok_sahip, kalip, yalniz_emin_degil in IZINLI:
        if (h.startswith(onek) if onek.endswith("/") else h == onek):
            if yalniz_emin_degil and emin:
                return "%s yalnız emin:false girdilere açık" % onek
            if sahip is not None and sahip != kok_sahip:
                return "%s altında sahip %s olmalı" % (onek, kok_sahip)
            if dosya and kalip and not re.fullmatch(kalip, h[len(onek):]):
                return "%s altında izinli ad değil (izinli: %s)" % (onek, kalip)
            return None
    return "izinli hedef köklerinin dışında"


def harita_denetle(girdiler, depo=ACIK_DEPO):
    """Biçim ve güven sınırı denetimi: hata metinleri listesi (boş: geçerli). Bir harita yalnız kendi deposunu anlatır: girdide
    "depo" yazıyorsa o olmalı. "ustte" (aynı hedefte özel katman üstte) yalnız özel haritada yazılabilir."""
    if not isinstance(girdiler, list) or not girdiler:
        return ["girdiler boş ya da liste değil"]
    h = []
    for i, g in enumerate(girdiler):
        ad = "girdi %d (%s)" % (i + 1, g.get("kaynak") if isinstance(g, dict) else "?")
        if not isinstance(g, dict):
            h.append("%s: nesne değil" % ad)
            continue
        if g.get("depo", depo) != depo:
            h.append("%s: depo %s olmalı (bir harita yalnız kendi deposunu anlatır)" % (ad, depo))
        if "ustte" in g and depo == ACIK_DEPO:
            h.append("%s: ustte yalnız özel deponun haritasında yazılabilir" % ad)
        elif not isinstance(g.get("ustte", False), bool):
            h.append("%s: ustte true/false olmalı" % ad)
        k = g.get("kaynak")
        if not isinstance(k, str) or not k or k.startswith("/") or ".." in k.split("/"):
            h.append("%s: kaynak depo içi göreli yol olmalı" % ad)
        t = g.get("hedef")
        if not isinstance(t, str) or not (t.startswith("/") or t.startswith("~/")) or ".." in t.split("/"):
            h.append("%s: hedef mutlak (/...) ya da ~/ ile başlamalı" % ad)
        elif isinstance(g.get("emin"), bool):
            sorun = izin_sorunu(t, g["emin"], g.get("sahip") if g.get("sahip") in SAHIPLER else None)
            if sorun:
                h.append("%s: hedef %s: %s" % (ad, t, sorun))
        if g.get("sahip") not in SAHIPLER:
            h.append("%s: sahip ubden ya da root olmalı" % ad)
        if not isinstance(g.get("kip"), str) or not KIP_RE.match(g.get("kip")):
            h.append("%s: kip sekizli yazılmalı (örn. \"0644\")" % ad)
        elif kip_bicimi(g["kip"]) not in IZINLI_KIPLER:
            h.append("%s: kip %s izinli değil (izinli: %s; dünyaya yazılabilir ya da setuid/setgid kip yok)"
                     % (ad, g["kip"], ", ".join(IZINLI_KIPLER)))
        y = g.get("yeniden_baslat", "")
        if not isinstance(y, (str, list)) or any(not isinstance(b, str) or not BIRIM_RE.match(b) for b in birim_listesi(g)):
            h.append("%s: yeniden_baslat birim adı, ad listesi ya da boş olmalı" % ad)
        else:
            for b in birim_listesi(g):
                sorun = birim_sorunu(b)
                if sorun:
                    h.append("%s: yeniden_baslat %s: %s" % (ad, b, sorun))
        if not isinstance(g.get("emin"), bool):
            h.append("%s: emin true/false olmalı" % ad)
        if not isinstance(g.get("calistirilabilir", False), bool):
            h.append("%s: calistirilabilir true/false olmalı" % ad)
        if not isinstance(g.get("gizli", False), bool):
            h.append("%s: gizli true/false olmalı" % ad)
        if "grup" in g and not (isinstance(g["grup"], str) and GRUP_RE.fullmatch(g["grup"])):
            h.append("%s: grup kısa küçük harfli ad olmalı (a-z, en çok 16 harf)" % ad)
        if not isinstance(g.get("haric", []), list) or any(not isinstance(x, str) for x in g.get("haric", [])):
            h.append("%s: haric kalıp listesi olmalı" % ad)
    return h


def harita_coz(metin, nerede, depo=ACIK_DEPO):
    """Harita metni → denetlenmiş girdiler; her birinin "depo"su doldurulmuş."""
    try:
        j = json.loads(metin)
    except ValueError as e:
        raise GuncelleHatasi("kurulum haritası okunamadı (%s): %s" % (nerede, e))
    girdiler = j.get("girdiler") if isinstance(j, dict) else j
    hatalar = harita_denetle(girdiler, depo)
    if hatalar:
        raise GuncelleHatasi("kurulum haritası geçersiz (%s):\n  %s" % (nerede, "\n  ".join(hatalar)))
    return [dict(g, depo=depo) for g in girdiler]


def harita_oku(yol, depo=ACIK_DEPO):
    try:
        with open(yol, encoding="utf-8") as f:
            metin = f.read()
    except (OSError, ValueError) as e:
        raise GuncelleHatasi("kurulum haritası okunamadı (%s): %s" % (yol, e))
    return harita_coz(metin, yol, depo)


def yol_ac(hedef, ev):
    """"~/x" → <ev>/x; "/x" olduğu gibi."""
    if hedef.startswith("~/"):
        hedef = ev.rstrip("/") + hedef[1:]
    if not hedef.startswith("/"):
        raise GuncelleHatasi("hedef mutlak olmalı: %s" % hedef)
    return posixpath.normpath(hedef)


def ev_bicimi(mutlak, ev):
    return "~" + mutlak[len(ev):] if mutlak.startswith(ev + "/") else mutlak


def yedek_adi_mi(ad):
    return bool(YEDEK_ADI_RE.search(ad)) or ad.endswith(GECICI_EK)


def girdi_ac(g, dosyalar):
    """Girdinin eşleştiği depo dosyaları: [(göreli yol, hedef yazımı)]. Kaynak üç biçimde olabilir: kalıp (*, ?, **: dosya kalıbın
    sabit klasör önekine göre hedef klasörün altına gider), klasör ("x/": altındaki her dosya hedef klasörün altına, alt
    klasörleriyle) ya da tek dosya (hedef "/" ile bitiyorsa o klasöre aynı adla). haric kalıplarına uyanlar ve yedek adlılar
    alınmaz. calistirilabilir: yalnız klasörün kendisindeki (alt klasörsüz) uzantısız ya da .sh/.py/.mjs dosyalar."""
    k, h = g["kaynak"], g["hedef"]
    haric = [kalip_re(x) for x in g.get("haric") or []]
    sonuc = []
    if _glob_mu(k):
        r = kalip_re(k)
        sabit = k[:min(i for i in (k.find("*"), k.find("?")) if i >= 0)]
        onek = sabit[:sabit.rfind("/") + 1]
        sonuc = [(d, h.rstrip("/") + "/" + d[len(onek):], d[len(onek):]) for d in dosyalar if r.match(d)]
    elif k.endswith("/") or any(d.startswith(k + "/") for d in dosyalar):
        onek = k.rstrip("/") + "/"
        sonuc = [(d, h.rstrip("/") + "/" + d[len(onek):], d[len(onek):]) for d in dosyalar if d.startswith(onek)]
    elif k in dosyalar:
        sonuc = [(k, h + posixpath.basename(k) if h.endswith("/") else h, posixpath.basename(k))]
    if g.get("calistirilabilir"):
        sonuc = [x for x in sonuc if "/" not in x[2] and ("." not in x[2] or x[2].endswith(CALISTIRILABILIR_UZANTI))]
    return [(d, t) for d, t, _ in sonuc if not any(x.match(d) for x in haric) and not yedek_adi_mi(posixpath.basename(d))]


def plan_kur(harita, depo_dosyalari, ev):
    """Harita + depo dosya listeleri → (öğeler, fazladan). Bir depo dosyası EŞLEŞEN İLK girdiye aittir (özel girdiler genel
    olanlardan önce yazılır). Hiç dosyaya uymayan girdi "fazladan"dır. İki kaynak aynı hedefe giderse ya da bir dosya güven
    sınırının dışına düşerse hata; tek istisna özel deponun "ustte": true girdisi: açık deponun aynı hedefteki dosyası plandan çıkar,
    özel katmanınki girer (öğede "ustte": açık kaynak). Öğelerin sırası kurulum sırasıdır (açık harita, sonra özel harita; girdi
    sırası; girdi içinde depo yolu sırası); geri koyma tersinden. "girdi": girdinin KENDİ haritasındaki numarası."""
    ogeler, fazladan, hedefler, alinan, sayac = [], [], {}, {}, {}
    for g in harita:
        no = sayac[g["depo"]] = sayac.get(g["depo"], 0) + 1
        alinan.setdefault(g["depo"], set())
        dosyalar = depo_dosyalari.get(g["depo"])
        eslesen = girdi_ac(g, dosyalar) if dosyalar is not None else []
        if not eslesen:
            fazladan.append({"depo": g["depo"], "kaynak": g["kaynak"], "hedef": yol_ac(g["hedef"], ev), "emin": g["emin"], "girdi": no})
            continue
        for rel, hedef in eslesen:
            if rel in alinan[g["depo"]]:
                continue
            alinan[g["depo"]].add(rel)
            mutlak = yol_ac(hedef, ev)
            sorun = izin_sorunu(ev_bicimi(mutlak, ev), g["emin"], g["sahip"], dosya=True)
            if sorun:
                raise GuncelleHatasi("kurulum haritası: %s:%s → %s: %s" % (g["depo"], rel, mutlak, sorun))
            alttaki = hedefler.get(mutlak)
            if alttaki is not None:
                ikisi = "%s (%s:%s ve %s:%s)" % (mutlak, alttaki["depo"], alttaki["kaynak"], g["depo"], rel)
                if not g.get("ustte") or g["depo"] == ACIK_DEPO or alttaki["depo"] != ACIK_DEPO:
                    raise GuncelleHatasi("kurulum haritası: iki kaynak aynı hedefe gidiyor: %s" % ikisi)
                if alttaki["grup"]:
                    raise GuncelleHatasi("kurulum haritası: birlikte kurulan grubun (%s) dosyasının üstüne özel katman konamaz: %s"
                                         % (alttaki["grup"], ikisi))
                ogeler = [x for x in ogeler if x is not alttaki]
            if g.get("grup") and mutlak.startswith(ev.rstrip("/") + "/maestro-panel/static/"):
                raise GuncelleHatasi("kurulum haritası: %s:%s → %s: grup üyesi panel static/ altında olamaz (static/ panelle ertelenir; "
                                     "grubun üyeleri birlikte kurulur)" % (g["depo"], rel, mutlak))
            x = {"depo": g["depo"], "kaynak": rel, "hedef": mutlak, "sahip": g["sahip"], "kip": kip_bicimi(g["kip"]),
                 "yeniden": birim_listesi(g), "emin": g["emin"], "girdi": no, "gizli": bool(g.get("gizli")), "grup": g.get("grup")}
            if alttaki is not None:
                x["ustte"] = "%s:%s" % (alttaki["depo"], alttaki["kaynak"])
            hedefler[mutlak] = x
            ogeler.append(x)
    return ogeler, fazladan


def seyrek_klasorler(harita, depo):
    """Girdilerin sabit klasör önekleri (seyrek çekimde istenecek klasörler; commit listesinde yol süzgeci)."""
    s = set()
    for g in harita:
        if g["depo"] != depo:
            continue
        k = g["kaynak"]
        if _glob_mu(k):
            k = k[:min(i for i in (k.find("*"), k.find("?")) if i >= 0)]
            k = k[:k.rfind("/") + 1]
        elif not k.endswith("/"):
            k = posixpath.dirname(k)
        k = k.strip("/")
        if k:
            s.add(k)
    return sorted(s)


# ------------------------------------------------------------------------------------------------ depolar
def yerel_git(o, yol):
    return o.git_yerel + list(YEREL_ONEK) + ["-C", yol]


def _ag_git(o, ad):
    """Ağa çıkan git: kimlikli depoda maestro-git, değilse kimliksiz düz git (kimlik yardımcısı, yönlendirme ve kanca kapalı)."""
    return list(o.git) if o.depolar[ad]["kimlikli"] else o.git_yerel + list(YEREL_ONEK) + list(AG_ONEK)


def depo_dosyalari(o, yol):
    """Depoda İZLENEN ve diskte olan düz dosyalar (git ls-files; izlenmeyen artık kurulmaz, seyrek çekimin dışı alınmaz)."""
    _, cikti, _ = o.komut(yerel_git(o, yol) + ["ls-files", "-z"], 120, "depo dosyaları listelenemedi (%s)" % yol)
    sonuc = []
    for p in cikti.split("\0"):
        d = os.path.join(yol, *p.split("/")) if p else ""
        if p and os.path.isfile(d) and not os.path.islink(d):
            sonuc.append(p)
    return sorted(sonuc)


def commit_agaci(o, yol, commit):
    """Commit'in düz dosyaları: {depo yolu: blob özeti} (git ls-tree; dizin (index) ve çalışma kopyası işe karışmaz)."""
    _, cikti, _ = o.komut(yerel_git(o, yol) + ["ls-tree", "-r", "-z", "--full-tree", commit], 120, "commit dosyaları listelenemedi (%s)" % yol)
    agac = {}
    for s in cikti.split("\0"):
        if s:
            bas, rel = s.split("\t", 1)
            kip, _, ozet = bas.split(" ")
            if kip in ("100644", "100755"):
                agac[rel] = ozet
    return agac


def kaynak_dogrula(o, ad, agac, ogeler):
    """İmza zorunlu depo: kurulabilecek her dosyanın diskteki baytları imzalı commit'teki blob ile aynı mı? git status'un görmediği
    değişikliği de (assume-unchanged, skip-worktree, süzgeç) yakalar. Denetlenen baytların özeti öğeye yazılır; kurulan dosyanın özeti
    bununla karşılaştırılır (kur_bir), yani denetimden sonra değişen kaynak da kurulu kalmaz."""
    sorun = []
    for x in ogeler:
        if x["depo"] != ad:
            continue
        try:
            with open(x["kaynak_fs"], "rb") as f:
                veri = f.read()
        except OSError as e:
            sorun.append("%s (okunamadı: %s)" % (x["kaynak"], type(e).__name__))
            continue
        if hashlib.sha1(b"blob %d\0" % len(veri) + veri).hexdigest() != agac.get(x["kaynak"]):
            sorun.append(x["kaynak"])
            continue
        x["yeni_ozet"] = hashlib.sha256(veri).hexdigest()
    if sorun:
        raise CekimHatasi("~/depolar/%s: %d dosya imzalı commit'teki içerikle aynı değil, hiçbir şey kurulmadı: %s. Çalışma kopyasında "
                          "elle değişiklik var; yeniden hazırlamak için: maestro-guncelle depo-gecis %s"
                          % (ad, len(sorun), ", ".join(sorun[:5]) + (" ..." if len(sorun) > 5 else ""), ad), ad + ":kaynak")


def _bas(o, yol):
    _, cikti, _ = o.komut(yerel_git(o, yol) + ["rev-parse", "HEAD"], 30, "commit okunamadı (%s)" % yol)
    return cikti.strip()


def adres_denetle(o, ad, yol):
    """Yerel kopya güven dosyasındaki adresten mi ve ayarında beklenmeyen bir şey var mı (ağa çıkmadan ve kurmadan önce). Adres
    değişmişse, ayarda izin listesi dışında anahtar varsa ya da commit atalarını / dosya içeriğini değiştiren info/ dosyası varsa
    CekimHatasi. İmza zorunluysa kopya sığ olmamalı ve main yalnız uzaktaki main'den gelmeli."""
    d, yer = o.depolar[ad], "~/depolar/" + ad

    def olmaz(neden, ne=""):
        raise CekimHatasi("%s deposu kullanılmadı: %s %s; ağa çıkılmadı, hiçbir şey kurulmadı.%s" % (ad, yer, neden, " " + ne if ne else ""),
                          ad + ":adres")
    g = yerel_git(o, yol)
    _, c, _ = o.komut(g + ["config", "--local", "--get-all", "remote.origin.url"], 30)
    if c.splitlines() != [d["url"]]:
        olmaz("adresi güven dosyasındakinden (%s) farklı (%s)" % (d["url"], ", ".join(c.split()) or "yok"),
              "Adres bilerek değiştiyse: maestro-guncelle depo-gecis %s" % ad)
    ek = ("--worktree",) if os.path.lexists(os.path.join(yol, ".git", "config.worktree")) else ()   # seyrek çekim ayarı ayrı dosyada
    for kapsam in ("--local",) + ek:
        kod, c, _ = o.komut(g + ["config", kapsam, "--name-only", "--list", "-z"], 30)
        if kod != 0:
            olmaz("ayarı okunamadı (git config %s)" % kapsam)
        for anahtar in c.split("\0"):
            if anahtar and not IZINLI_GIT_AYARI.fullmatch(anahtar):
                olmaz("ayarında izin verilmeyen anahtar var: %s" % anahtar[:80],
                      "Kaldırmak: git -C %s config %s --unset-all <anahtar>" % (yer, kapsam))
    for f in ("grafts", "attributes"):
        try:
            dolu = os.lstat(os.path.join(yol, ".git", "info", f)).st_size > 0
        except OSError:
            dolu = False
        if dolu:
            olmaz(".git/info/%s içeriyor" % f)
    if d["imza"] == "zorunlu":
        _, c, _ = o.komut(g + ["config", "--local", "--get-all", "remote.origin.fetch"], 30)
        if len(c.splitlines()) != 1 or c.strip() not in IZINLI_FETCH:
            olmaz("origin'den beklenmeyen dalları alıyor (remote.origin.fetch)", "Yeniden hazırlamak: maestro-guncelle depo-gecis %s" % ad)
        _, c, _ = o.komut(g + ["rev-parse", "--is-shallow-repository"], 30)
        if c.strip() != "false":
            raise CekimHatasi("%s deposu kullanılmadı: %s sığ (geçmişi eksik) kopya; imza denetimi tam geçmiş ister. Tam kopyaya geçmek için: "
                              "maestro-guncelle depo-gecis %s" % (ad, yer, ad), ad + ":kok")


def imza_gecerli(o, yol, oid):
    """Etiket NESNESİ (ad değil: ad sonradan başka nesneyi gösterebilir) imzacılar dosyasındaki bir anahtarla SSH imzalı mı."""
    kod, _, _ = o.komut(o.git_yerel + list(YEREL_ONEK) + ["-c", "gpg.ssh.allowedSignersFile=" + o.fs(IMZACILAR)] + list(IMZA_ONEK)
                        + ["-C", yol, "verify-tag", oid], 60)
    return kod == 0


def imzali_uc(o, ad, yol, yalniz=None):
    """origin/main'in ilk ebeveyn zincirinde, geçerli imzalı etiketi olan en yeni commit: (etiket, commit) ya da None. yalniz: yalnız bu
    commit'e bakılır. Adı kurala uyup imzası doğrulanmayan etiket yok sayılır ve söylenir (imzasız, yabancı anahtarlı, açıklamasız ya
    da adı değiştirilmiş; etiketin etiketi de: type/object nesnenin kendi başlığıdır, git sürümüne göre soyulmaz)."""
    g = yerel_git(o, yol)
    _, c, _ = o.komut(g + ["for-each-ref", "--format=%(refname:strip=2)%09%(objecttype)%09%(objectname)%09%(tag)%09%(type)%09%(object)",
                               "refs/tags"], 60, "%s etiketleri okunamadı" % ad)
    etiketler = {}
    for s in c.splitlines():
        p = s.split("\t")
        if len(p) == 6 and ETIKET_RE.fullmatch(p[0]):
            etiketler.setdefault(p[5] or p[2], []).append(p)
    _, c, _ = o.komut(g + ["rev-list", "--first-parent", "--max-count=%d" % ZINCIR_EN_COK, UZAK_UC, "--"], 60, "%s geçmişi okunamadı" % ad)
    for commit in c.split():
        if yalniz is not None and commit != yalniz:
            continue
        for etiket, tur, oid, ic_ad, ic_tur, _ in sorted(etiketler.get(commit, ()), reverse=True):      # aynı commit'te önce v…
            if tur == "tag" and ic_ad == etiket and ic_tur == "commit" and imza_gecerli(o, yol, oid):
                return etiket, commit
            _uyari("UYARI: imzası doğrulanmayan etiket yok sayıldı: %s (%s)" % (etiket, ad))
    return None


def harita_commitden(o, ad, yol, commit):
    """Deponun haritası, kurulacak commit'ten (çalışma kopyasındaki dosyadan değil)."""
    rel = harita_yolu(ad)
    kod, metin, _ = o.komut(yerel_git(o, yol) + ["cat-file", "blob", "%s:%s" % (commit, rel)], 60)
    if kod != 0:
        raise GuncelleHatasi("%s deposunda kurulum haritası yok (%s @ %s); hiçbir şey kurulmadı" % (ad, rel, commit[:7]))
    return harita_coz(metin, "%s:%s @ %s" % (ad, rel, commit[:7]), ad)


def imza_bilgisi_yaz(o, ad, yol, commit, etiket, girdiler):
    """İmzası zorunlu depo: kurulan etiket ve üstünde bekleyen, haritayı ya da kaynaklarını değiştiren imzasız commit sayısı."""
    _, c, _ = o.komut(yerel_git(o, yol) + ["rev-list", "--count", "%s..%s" % (commit, UZAK_UC), "--"]
                      + seyrek_klasorler(girdiler, ad) + [harita_yolu(ad)], 60)
    o.imza_bilgisi[ad] = {"kip": "zorunlu", "etiket": etiket, "commit": commit[:7], "bekleyen": int(c) if c.strip().isdigit() else None}


def ana_dala_don(o, ad, yol):
    """Çekmeden önce yerel kopya temiz ve ana dalda mı (ağsız)? Başka dalda ya da ayrık HEAD'de kalmışsa ve izlenen dosyalar temizse ana
    dala geçer: pull HEAD'in dalını izler, uzakta silinmiş bir dalda kalan kopya her gün düşüyordu (2026-12-19..21). Yerel değişiklik
    (ana daldayken de: değişmiş dosya kurulmasın) ya da hiçbir dalda olmayan commit varsa, ya da ana dalın bir dosyası izlenmeyen (yok
    sayılan dahil) yerel dosyanın üstüne yazılacaksa hiçbir şeye dokunmaz, ne yapılacağını söyleyen CekimHatasi. Dallar silinmez."""
    g = yerel_git(o, yol)
    _, c, _ = o.komut(g + ["symbolic-ref", "--short", "-q", "HEAD"], 30)
    dal = c.strip()
    yer, nerede = "~/depolar/" + ad, ("%s dalında" % dal) if dal else "ayrık HEAD'de (dalsız)"
    _, kirli, _ = o.komut(g + ["status", "--porcelain", "--untracked-files=no"], 60, "%s durumu okunamadı" % yer)
    if kirli.strip():
        raise CekimHatasi("%s deposu çekilmedi: %s %s ve kaydedilmemiş değişiklik var (%d dosya); hiçbirine dokunulmadı. Değişikliği "
                          "commit'leyin ya da geri alın, sonra: git -C %s checkout %s"
                          % (ad, yer, nerede, len(kirli.splitlines()), yer, ANA_DAL), ad + ":dal_kirli")
    if dal == ANA_DAL:
        return
    if not dal:
        _, c, _ = o.komut(g + ["for-each-ref", "--count=1", "--contains", "HEAD", "--format=%(refname)", "refs/heads", "refs/remotes"], 60,
                          "%s dalları okunamadı" % yer)
        if not c.strip():
            raise CekimHatasi("%s deposu çekilmedi: %s ayrık HEAD'de ve bu commit hiçbir dalda yok; dokunulmadı. Saklamak için: "
                              "git -C %s branch <ad>, sonra: git -C %s checkout %s" % (ad, yer, yer, yer, ANA_DAL), ad + ":dal_ayrik")
    # --no-overwrite-ignore: git varsayılanda yok sayılan dosyayı sormadan ezer (PR #28 QA)
    kod, cikti, err = o.komut(g + ["checkout", "--quiet", "--no-overwrite-ignore", ANA_DAL], 120)
    ezilecek = [x.strip() for x in err.splitlines() if x.startswith("\t")] if kod != 0 else []
    if ezilecek:
        raise CekimHatasi("%s deposu çekilmedi: %s %s ve izlenmeyen %d yerel dosyanın üstüne yazılacaktı (%s); hiçbirine dokunulmadı. "
                          "Dosyaları başka yere taşıyın, sonra: git -C %s checkout %s"
                          % (ad, yer, nerede, len(ezilecek), ", ".join(ezilecek[:5]) + (" ..." if len(ezilecek) > 5 else ""), yer, ANA_DAL),
                          ad + ":dal_ezer")
    if kod != 0:
        raise CekimHatasi("%s deposu çekilmedi: %s %s, %s dalına geçilemedi: %s"
                          % (ad, yer, nerede, ANA_DAL, (err + cikti).strip()[-300:] or "çıkış %s" % kod), ad + ":dal")
    print("maestro-guncelle: %s %s kalmıştı, çalışma ağacı temiz: %s dalına dönüldü (dal silinmedi)" % (yer, nerede, ANA_DAL),
          file=sys.stderr)


def ag_calistir(o, ad, args, zaman_asimi, ne, anahtar):
    kod, cikti, err = o.komut(_ag_git(o, ad) + args, zaman_asimi)
    if kod != 0:
        raise CekimHatasi("%s deposu %s: %s" % (ad, ne, (err + cikti).strip()[-300:] or "çıkış %s" % kod), ad + anahtar)


def _seyrek_ayarla(o, ad, yol, girdiler):
    """Ek depo: yalnız haritanın istediği klasörler. Açık depo: tam çalışma kopyası (klon --sparse ile geldiyse açılır). Ağsız."""
    if ad != ACIK_DEPO:
        klasorler = sorted(set(seyrek_klasorler(girdiler, ad)) | {posixpath.dirname(harita_yolu(ad))})
        o.komut(yerel_git(o, yol) + ["sparse-checkout", "set"] + klasorler, 600, "%s seyrek çekim ayarlanamadı" % ad)
        return
    _, c, _ = o.komut(yerel_git(o, yol) + ["config", "--get", "core.sparseCheckout"], 30)
    if c.strip() == "true":
        o.komut(yerel_git(o, yol) + ["sparse-checkout", "disable"], 600, "%s tam çalışma kopyasına açılamadı" % ad)


def _gecis_klasoru(o):
    """~/.yedek/depo-gecis/<zaman>[-n]: kenara alınan yerel kopyaların yeni klasörü (mantıksal yol)."""
    kok = o.ev + GECIS_DIZINI
    taban = time.strftime("%Y%m%d-%H%M%S", time.localtime(o.simdi()))
    n, ad = 1, taban
    while True:
        try:
            os.makedirs(o.fs(kok + "/" + ad))
            return kok + "/" + ad
        except FileExistsError:
            n += 1
            ad = "%s-%d" % (taban, n)


def yeni_kopya(o, ad):
    """Deponun tam (sığ olmayan) yeni yerel kopyasını ~/depolar/<ad>.yeni'de hazırlar: klon, etiketler, imzalı uç (imza kapalıysa main'in
    ucu), harita, çalışma dosyaları. Asıl kopyaya dokunmaz; yarım kalırsa artık .yeni bir sonrakinde ~/.yedek/depo-gecis altına taşınır.
    Döner: (disk yolu, commit, girdiler)."""
    hedef = o.depo_yolu(ad) + YENI_EK
    if os.path.lexists(hedef):
        yer = _gecis_klasoru(o) + "/" + ad + ".yarim"
        os.rename(hedef, o.fs(yer))
        _uyari("önceki yarım kopya kenara alındı: %s" % o.goster(yer))
    os.makedirs(os.path.dirname(hedef), exist_ok=True)
    ag_calistir(o, ad, list(KLON_IMZALI) + [o.depolar[ad]["url"], hedef], 1800, "klonlanamadı", ":klon")
    ag_calistir(o, ad, ["-C", hedef] + list(CEK_IMZALI), 900, "etiketleri çekilemedi", ":cekim")
    if o.depolar[ad]["imza"] == "zorunlu":
        etiket, commit = _uc_ya_da_hata(o, ad, hedef)
        girdiler = harita_commitden(o, ad, hedef, commit)
        imza_bilgisi_yaz(o, ad, hedef, commit, etiket, girdiler)
    else:
        _, c, _ = o.komut(yerel_git(o, hedef) + ["rev-parse", UZAK_UC], 30, "commit okunamadı (%s)" % hedef)
        commit = c.strip()
        girdiler = harita_commitden(o, ad, hedef, commit)
        o.imza_bilgisi[ad] = {"kip": "kapali"}
    if ad != ACIK_DEPO:
        _seyrek_ayarla(o, ad, hedef, girdiler)
    o.komut(yerel_git(o, hedef) + ["reset", "--hard", "--quiet", commit], 600, "%s çalışma kopyası çıkarılamadı" % ad)
    return hedef, commit, girdiler


def _uc_ya_da_hata(o, ad, yol):
    uc = imzali_uc(o, ad, yol)
    if uc is None:
        raise CekimHatasi("%s deposunda %s üzerinde geçerli imzalı etiket yok; hiçbir şey kurulmadı (etiket: maestro-etiket; imzacılar: %s)"
                          % (ad, ANA_DAL, IMZACILAR), ad + ":imza")
    return uc


def _imzaliya_ilerle(o, ad, yol, once):
    """İmza zorunlu, kopya var: etiketlerle çeker, imzalı uca YALNIZ ileri sarar. Döner: (commit, girdiler). Harita uca geçmeden önce
    okunur ve denetlenir: bozuk haritalı sürüme hiç geçilmez."""
    ag_calistir(o, ad, ["-C", yol] + list(CEK_IMZALI), 900, "çekilemedi (ağ, kimlik ya da uzakta yeri değişmiş etiket)", ":cekim")
    etiket, commit = _uc_ya_da_hata(o, ad, yol)
    girdiler = harita_commitden(o, ad, yol, commit)
    g = yerel_git(o, yol)
    if commit != once:
        if o.komut(g + ["merge-base", "--is-ancestor", once, commit], 60)[0] != 0:
            kod, c, _ = o.komut(g + ["merge-base", once, commit], 60)
            if kod == 0 and c.strip() == commit:
                raise CekimHatasi("%s deposu geriye sarılmadı: yerel kopya (%s) en yeni imzalı etiketin (%s, %s) ilerisinde; hiçbir şey "
                                  "kurulmadı. Yeni commit'ler imzalanınca (maestro-etiket) sürer" % (ad, once[:7], etiket, commit[:7]), ad + ":geri")
            if kod == 0 and c.strip():
                raise CekimHatasi("%s deposu ilerletilmedi: yerel kopya (%s) imzalı uçtan (%s, %s) ayrılmış; hiçbir şey kurulmadı. Yeniden "
                                  "hazırlamak için: maestro-guncelle depo-gecis %s" % (ad, once[:7], etiket, commit[:7], ad), ad + ":ayri")
            raise CekimHatasi("%s deposunun geçmişi yerel kopyayla ortak değil (yeni başlangıçlı depo): hiçbir şey kurulmadı. Geçmek için: "
                              "maestro-guncelle depo-gecis %s" % (ad, ad), ad + ":kok")
        kod, cikti, err = o.komut(g + ["merge", "--ff-only", "--no-overwrite-ignore", "--quiet", commit], 300)
        if kod != 0:
            raise CekimHatasi("%s deposu imzalı uca (%s, %s) ilerletilemedi; dokunulmadı: %s"
                              % (ad, etiket, commit[:7], (err + cikti).strip()[-300:] or "çıkış %s" % kod), ad + ":ileri")
    imza_bilgisi_yaz(o, ad, yol, commit, etiket, girdiler)
    return commit, girdiler


def depo_cek(o, ad, cek=True):
    """Depoyu ~/depolar/<ad> altına ilk kez klonlar ya da ilerletir (yalnız ileri sarma) ve kurulacak commit'in haritasını okur.
    cek=False: ağa çıkmaz, yerel kopyayı olduğu gibi kullanır (yoksa hata; imza zorunluysa ucu imzalı bir etiketin commit'i olmalı).
    Döner: (yol, şimdiki commit, çekimden önceki commit ya da None, ilk_cekim, harita girdileri)."""
    yol = o.depo_yolu(ad)
    zorunlu = o.depolar[ad]["imza"] == "zorunlu"
    ilk = not os.path.isdir(os.path.join(yol, ".git"))
    if not zorunlu:
        o.imza_bilgisi[ad] = {"kip": "kapali"}
    if not cek:
        if ilk:
            raise GuncelleHatasi("%s yerel kopyası yok (%s); önce: maestro-guncelle fark" % (ad, o.goster(o.ev + "/depolar/" + ad)))
        adres_denetle(o, ad, yol)
        commit = _bas(o, yol)
        girdiler = harita_commitden(o, ad, yol, commit)
        if zorunlu:
            uc = imzali_uc(o, ad, yol, yalniz=commit)
            if uc is None:
                raise CekimHatasi("~/depolar/%s'deki commit (%s) imzalı bir etiketin commit'i değil; hiçbir şey kurulmadı. Önce: maestro-guncelle "
                                  "fark" % (ad, commit[:7]), ad + ":imza")
            imza_bilgisi_yaz(o, ad, yol, commit, uc[0], girdiler)
        else:
            _, c, _ = o.komut(yerel_git(o, yol) + ["status", "--porcelain", "--untracked-files=no"], 60)
            if c.strip():
                _uyari("UYARI: ~/depolar/%s'de kaydedilmemiş değişiklik var (%d dosya); depodaki diye bu hâli kullanılıyor"
                       % (ad, len(c.splitlines())))
        return yol, commit, None, False, girdiler
    if ilk:
        if os.path.isdir(yol) and os.listdir(yol):
            raise GuncelleHatasi("%s var ama git deposu değil; elle bakın" % o.goster(o.ev + "/depolar/" + ad))
        if zorunlu:
            yeni, commit, girdiler = yeni_kopya(o, ad)
            os.rename(yeni, yol)
            return yol, commit, None, True, girdiler
        os.makedirs(os.path.dirname(yol), exist_ok=True)
        ag_calistir(o, ad, list(KLON) + [o.depolar[ad]["url"], yol], 1800, "klonlanamadı", ":klon")
        once = None
    else:
        adres_denetle(o, ad, yol)
        ana_dala_don(o, ad, yol)
        once = _bas(o, yol)
        if zorunlu:
            commit, girdiler = _imzaliya_ilerle(o, ad, yol, once)
            _seyrek_ayarla(o, ad, yol, girdiler)
            return yol, commit, once, False, girdiler
        ag_calistir(o, ad, ["-C", yol] + list(CEK), 900, "çekilemedi (ağ, kimlik, onay ya da ~/depolar/%s'de yerel değişiklik)" % ad, ":cekim")
    commit = _bas(o, yol)
    girdiler = harita_commitden(o, ad, yol, commit)
    _seyrek_ayarla(o, ad, yol, girdiler)
    return yol, commit, once, ilk, girdiler


def kisa(commit):
    return {k: (v or "")[:7] for k, v in commit.items()}


def commit_var_mi(o, yol, commit):
    """Commit yerel (sığ) geçmişte var mı (ağsız)."""
    kod, _, _ = o.komut(yerel_git(o, yol) + ["cat-file", "-e", commit + "^{commit}"], 30)
    return kod == 0


def commit_gunlugu(o, h, durum):
    """Depo başına ESKİ..YENİ: ESKİ son kurulan commit (yoksa çekimden önceki). Yol süzgeci haritanın klasörleri. ESKİ yerel geçmişte
    yoksa (sığ klon, yeniden klonlanmış ya da yeni başlangıçlı depo) liste yerine "geçmiş yok" yazılır."""
    sonuc = {}
    kurulu = durum.get("kurulu_commit") or {}
    for ad, yeni in h["commit"].items():
        eski = kurulu.get(ad) or h["once"].get(ad)
        g = {"eski": (eski or "")[:7], "yeni": yeni[:7], "satirlar": [], "ozet": "", "not": ""}
        sonuc[ad] = g
        if not eski:
            g["not"] = "ilk çekim; son kurulan commit bilinmiyor"
            continue
        if eski == yeni:
            g["not"] = "yeni commit yok" if kurulu.get(ad) else "son kurulan commit bilinmiyor (henüz uygula yapılmadı)"
            continue
        if not commit_var_mi(o, h["yollar"][ad], eski):
            g["not"] = ("geçmiş yok: son kurulan commit %s %s bulunmuyor (commit listesi gösterilemez; dosya farkı aşağıda)"
                        % (eski[:7], "yerel kopyada" if (h["imza"].get(ad) or {}).get("kip") == "zorunlu" else "sığ klonda"))
            continue
        yollar = seyrek_klasorler(h["harita"], ad) + [harita_yolu(ad)]
        kod, cikti, _ = o.komut(yerel_git(o, h["yollar"][ad]) + ["log", "--oneline", "--no-decorate", "-n", str(COMMIT_EN_COK + 1),
                                               "%s..%s" % (eski, yeni), "--"] + yollar, 60)
        if kod != 0:
            g["not"] = "geçmiş yok: %s..%s günlüğü okunamadı" % (eski[:7], yeni[:7])
            continue
        g["satirlar"] = [s for s in cikti.splitlines() if s.strip()]
        _, cikti, _ = o.komut(yerel_git(o, h["yollar"][ad]) + ["diff", "--shortstat", eski, yeni, "--"] + yollar, 60)
        g["ozet"] = cikti.strip()
    return sonuc


# ------------------------------------------------------------------------------------------------ dosyalar
def dosya_ozeti(yol):
    h = hashlib.sha256()
    with open(yol, "rb") as f:
        for p in iter(lambda: f.read(1 << 20), b""):
            h.update(p)
    return h.hexdigest()


def bag_coz(o, p, bag):
    """Bağın gösterdiği disk yolu (yalnız okumak için). Sınamada (kok) mantıksal mutlak hedef köke çevrilir."""
    if bag.startswith("/"):
        return o.kok + bag if o.kok and not bag.startswith(o.kok.replace(os.sep, "/")) else bag
    if os.path.isabs(bag):                               # Windows sınaması: sürücülü ya da \\?\ biçimi
        return bag
    return posixpath.join(posixpath.dirname(p.replace(os.sep, "/")), bag)


def bag_ozeti(o, p, bag):
    """Bağın gösterdiği düz dosyanın özeti; kırık, okunamaz ya da düz dosya değilse None. Bağa yazılmaz, yalnız okunur."""
    try:
        q = bag_coz(o, p, bag)
        return dosya_ozeti(q) if os.path.isfile(q) else None
    except OSError:
        return None


def hedef_bilgi(o, p):
    """Hedefin lstat ile sınıflanması: tur yok | dosya | bag | klasor | ozel. Bağ izlenmez (kırık bağda da çökmez); bağın
    gösterdiği dosyanın özeti ayrıca "bag_ozet"te (karşılaştırma için; kurulumda bağın KENDİSİ değişir)."""
    try:
        st = os.lstat(p)
    except FileNotFoundError:
        return {"tur": "yok"}
    b = {"kip": stat.S_IMODE(st.st_mode), "uid": st.st_uid, "gid": st.st_gid}
    if stat.S_ISLNK(st.st_mode):
        b.update(tur="bag", bag=os.readlink(p))
        b["bag_ozet"] = bag_ozeti(o, p, b["bag"])
    elif stat.S_ISDIR(st.st_mode):
        b["tur"] = "klasor"
    elif not stat.S_ISREG(st.st_mode):
        b["tur"] = "ozel"
    else:
        b["tur"] = "dosya"
        try:
            b["ozet"] = dosya_ozeti(p)
        except PermissionError:
            _, cikti, _ = o.komut(o.sudo + ["sha256sum", p], 60, "okunamadı")
            b["ozet"] = cikti.split()[0] if cikti.split() else None
    return b


def kip_sapmasi(o, x, b):
    if not o.kip_denetle:
        return False
    return b["kip"] != int(x["kip"], 8) or (b["uid"], b["gid"]) != tuple(o.kimlik[x["sahip"]])


def fark_hesapla(o, ogeler, durum):
    """Her öğeye durum: ayni | kip | eksik | engel | farkli | bag | pi_degismis | bilinmeyen | korunan.
    Taban (durum["taban"]): son kurulan, depoyla aynı görülen ya da "koru" denen içeriğin özeti. Taban YOKSA ve Pi depodan
    farklıysa "bilinmeyen": Pi'de elle değişmiş olabilir, hiçbir bayrakla kendiliğinden kurulmaz. Kırık ya da gösterdiği dosya
    okunamayan bağ da (taban olsa da) "bilinmeyen". Aynı görülenin özeti tabana yazılır (korunan kaydı düşer: depo Pi'ye yetişti)."""
    taban, korunan = durum.setdefault("taban", {}), durum.setdefault("korunan", {})
    for x in ogeler:
        x["yeni_ozet"] = x.get("yeni_ozet") or dosya_ozeti(x["kaynak_fs"])      # imza zorunluysa kaynak_dogrula'nın özeti
        h = x["hedef"]
        b = x["simdi"] = hedef_bilgi(o, o.fs(h))
        pi = b.get("ozet") if b["tur"] == "dosya" else b.get("bag_ozet") if b["tur"] == "bag" else None
        x["simdi_ozet"] = pi
        k = korunan.get(h) if isinstance(korunan.get(h), dict) else None
        if b["tur"] == "yok":
            x["durum"] = "eksik"
        elif b["tur"] not in ("dosya", "bag"):
            x["durum"] = "engel"
        elif b["tur"] == "dosya" and pi == x["yeni_ozet"]:
            x["durum"] = "kip" if kip_sapmasi(o, x, b) else "ayni"
            taban[h] = x["yeni_ozet"]
            korunan.pop(h, None)
        elif pi is not None and k and k.get("ozet") == pi:
            x["durum"] = "korunan"
        elif b["tur"] == "bag" and pi is None:
            x["durum"] = "bilinmeyen"                    # kırık ya da okunamayan bağ: içerik bilinmiyor, sorulmadan kurulmaz
        elif b["tur"] == "bag" and (pi == x["yeni_ozet"] or taban.get(h) == pi):
            x["durum"] = "bag"                           # gösterdiği içerik depodaki/tabandaki
        elif taban.get(h):
            x["durum"] = "farkli" if pi == taban[h] else "pi_degismis"
        else:
            x["durum"] = "bilinmeyen"


def plan_hazirla(o, kopyalar, durum):
    """Hazır yerel kopyalardan ({ad: (yol, commit, girdiler)}, açık depo önce) plan ve fark. İmzası zorunlu deponun dosya listesi ve
    içerikleri commit'ten doğrulanır. Pi'de hiçbir şeyi değiştirmez (yalnız verilen durumdaki tabanı)."""
    harita, dosyalar, agaclar = [], {}, {}
    for ad, (yol, commit, girdiler) in kopyalar.items():
        harita += girdiler
        if o.depolar[ad]["imza"] == "zorunlu":
            agaclar[ad] = commit_agaci(o, yol, commit)
            dosyalar[ad] = sorted(agaclar[ad])
        else:
            dosyalar[ad] = depo_dosyalari(o, yol)
    ogeler, fazladan = plan_kur(harita, dosyalar, o.ev)
    for x in ogeler:
        x["kaynak_fs"] = os.path.join(kopyalar[x["depo"]][0], *x["kaynak"].split("/"))
    for ad, agac in agaclar.items():
        kaynak_dogrula(o, ad, agac, ogeler)
    fark_hesapla(o, ogeler, durum)
    planli = {x["hedef"] for x in ogeler}
    return {"harita": harita, "ogeler": ogeler, "fazladan": fazladan, "ustte": [x for x in ogeler if x.get("ustte")],
            "oksuz": sorted(h for h in durum.get("taban") or {} if h not in planli and os.path.lexists(o.fs(h)))}


def hazirla(o, durum, cek=True):
    """Depoları çeker (cek=False: yerel kopya), haritaları okur, planı ve farkı çıkarır. Pi'de hiçbir şeyi değiştirmez (yalnız
    durumdaki tabanı ve imza bilgisini)."""
    kopyalar, commit, once, ilk = {}, {}, {}, []
    for ad in o.depolar:                                 # açık depo önce
        yol, commit[ad], once[ad], i, girdiler = depo_cek(o, ad, cek)
        kopyalar[ad] = (yol, commit[ad], girdiler)
        if i:
            ilk.append(ad)
    h = plan_hazirla(o, kopyalar, durum)
    imza = {ad: o.imza_bilgisi[ad] for ad in kopyalar}
    durum["imza"] = imza
    gecici = [o.fs(x["hedef"]) + GECICI_EK for x in h["ogeler"] if os.path.lexists(o.fs(x["hedef"]) + GECICI_EK)]
    return dict(h, commit=commit, once=once, ilk_cekim=ilk, yollar={ad: k[0] for ad, k in kopyalar.items()}, gecici=gecici, imza=imza)


def gecici_temizle(o, yollar):
    """Yarım kalmış kurulumların *.guncelle-yeni geçici dosyaları (yalnız haritadaki hedeflerin bu adla olanları)."""
    n = 0
    for p in yollar:
        if not p.endswith(GECICI_EK) or not os.path.lexists(p):
            continue
        try:
            os.remove(p)
        except PermissionError:
            o.komut(o.sudo + ["rm", "-f", p], 60, "geçici dosya silinemedi")
        n += 1
    if n:
        o.yaz("  %d artık geçici dosya (*%s) temizlendi" % (n, GECICI_EK))
    return n


def kaynak_goster(x):
    return x["kaynak"] if x["depo"] == ACIK_DEPO else "%s:%s" % (x["depo"], x["kaynak"])


def _bos_yol(yol):
    i, aday = 1, yol
    while os.path.lexists(aday):
        i += 1
        aday = "%s.%d" % (yol, i)
    return aday


def _fsync_yolu(yol):
    """Dosyayı (bağsa yalnız dizin girdisini) ve üst dizinini diske yazdırır: elektrik kesintisinde yarım yedek ya da kayıt
    kalmasın. Hata verirse yutulur (kurulum durmaz)."""
    for p, ek in ((yol, getattr(os, "O_NOFOLLOW", 0)), (os.path.dirname(yol) or ".", 0)):
        try:
            fd = os.open(p, os.O_RDONLY | ek)
        except OSError:
            continue
        try:
            os.fsync(fd)
        except OSError:
            pass
        finally:
            os.close(fd)


def _yedek_ozeti(o, yol):
    """Yedek dosyanın özeti (root 0600 yedek: sudo sha256sum); düz dosya değilse ya da okunamazsa None."""
    if os.path.islink(yol) or not os.path.isfile(yol):
        return None
    try:
        return dosya_ozeti(yol)
    except PermissionError:
        kod, cikti, _ = o.komut(o.sudo + ["sha256sum", yol], 60)
        return cikti.split()[0] if kod == 0 and cikti.split() else None
    except OSError:
        return None


def yedekle(o, kaynak_fs, bilgi, yedek_fs):
    """Şimdiki hâli yedeğe alır: düz dosya kopya (gerekirse sudo cp -p), bağ bağ olarak (hedef yolu korunur); sonra fsync.
    Aynı yolda içeriği aynı yedek zaten varsa (aynı çalıştırmada; ör. gidip gelen panelde static/ her yeniden kurulumda)
    yinelenmez: geri koyma o yolu kullanır (yedek_bul) ve özeti aynıdır."""
    os.makedirs(os.path.dirname(yedek_fs), exist_ok=True)
    if bilgi["tur"] == "bag" and os.path.islink(yedek_fs) and os.readlink(yedek_fs) == bilgi["bag"]:
        return
    if bilgi["tur"] == "dosya" and bilgi.get("ozet") and not os.path.islink(yedek_fs) and os.path.isfile(yedek_fs) \
            and _yedek_ozeti(o, yedek_fs) == bilgi["ozet"]:
        return
    yedek_fs = _bos_yol(yedek_fs)
    if bilgi["tur"] == "bag":
        os.symlink(bilgi["bag"], yedek_fs)
    else:
        try:
            shutil.copy2(kaynak_fs, yedek_fs)
        except PermissionError:
            o.komut(o.sudo + ["cp", "-p", kaynak_fs, yedek_fs], 120, "yedeklenemedi: %s" % kaynak_fs)
    _fsync_yolu(yedek_fs)


def dosya_yaz(o, kaynak_fs, hedef_fs, sahip, kip, uid=None, gid=None):
    """Atomik kurulum: geçici dosya + yeniden adlandırma (hedef bağsa bağın KENDİSİ değişir). root: sudo -n install + mv."""
    gecici = hedef_fs + GECICI_EK
    if sahip == "root":
        o.komut(o.sudo + ["install", "-D", "-o", str("root" if uid is None else uid), "-g", str("root" if gid is None else gid),
                          "-m", kip, kaynak_fs, gecici], 120, "kurulamadı: %s" % hedef_fs)
        o.komut(o.sudo + ["mv", "-f", "-T", gecici, hedef_fs], 60, "kurulamadı: %s" % hedef_fs)
    else:
        os.makedirs(os.path.dirname(hedef_fs), exist_ok=True)
        shutil.copyfile(kaynak_fs, gecici)
        os.chmod(gecici, int(kip, 8))
        os.replace(gecici, hedef_fs)


def bag_kur(o, bag_hedefi, hedef_fs, sahip):
    """Sembolik bağı (yeniden) kurar: geçici ad + yeniden adlandırma."""
    gecici = hedef_fs + GECICI_EK
    if sahip == "root":
        o.komut(o.sudo + ["ln", "-sfn", bag_hedefi, gecici], 60, "bağ kurulamadı: %s" % hedef_fs)
        o.komut(o.sudo + ["mv", "-f", "-T", gecici, hedef_fs], 60, "bağ kurulamadı: %s" % hedef_fs)
    else:
        os.makedirs(os.path.dirname(hedef_fs), exist_ok=True)
        if os.path.lexists(gecici):
            os.remove(gecici)
        os.symlink(bag_hedefi, gecici)
        os.replace(gecici, hedef_fs)


def kip_ayarla(o, hedef_fs, kip, uid, gid, simdi):
    """Yalnız kip ve sahip (içerik değişmez). Sahip başkaysa ya da chmod izin vermezse sudo -n."""
    if (simdi.get("uid"), simdi.get("gid")) != (uid, gid):
        o.komut(o.sudo + ["chown", "%s:%s" % (uid, gid), hedef_fs], 60, "sahip değiştirilemedi: %s" % hedef_fs)
    if simdi.get("kip") != int(kip, 8):
        try:
            os.chmod(hedef_fs, int(kip, 8))
        except PermissionError:
            o.komut(o.sudo + ["chmod", kip, hedef_fs], 60, "kip değiştirilemedi: %s" % hedef_fs)


def tasi(o, kaynak_fs, hedef_fs, sahip):
    os.makedirs(os.path.dirname(hedef_fs), exist_ok=True)
    hedef_fs = _bos_yol(hedef_fs)
    if sahip == "root":
        o.komut(o.sudo + ["mv", "-f", "-T", kaynak_fs, hedef_fs], 60, "taşınamadı: %s" % kaynak_fs)
    else:
        shutil.move(kaynak_fs, hedef_fs)


def _hal(b):
    r = {"onceden_vardi": True, "eski_tur": b["tur"], "eski_kip": "%04o" % b["kip"], "uid": b["uid"], "gid": b["gid"]}
    if b["tur"] == "bag":
        r["bag"] = b["bag"]
    return r


def eski_hal(o, x, yedek_dizin, taban):
    """Hedefin şimdiki hâlini yedekler; kayıt döner (kurulumdan ÖNCE kayda eklenir: yarıda kalırsa da geri konabilsin)."""
    hedef_fs = o.fs(x["hedef"])
    b = hedef_bilgi(o, hedef_fs)
    r = {"hedef": x["hedef"], "depo": x["depo"], "kaynak": x["kaynak"], "sahip": x["sahip"], "kip": x["kip"],
         "birimler": x["yeniden"], "yeni_ozet": x.get("yeni_ozet"), "eski_ozet": b.get("ozet"), "eski_taban": taban.get(x["hedef"])}
    if x.get("grup"):
        r["grup"] = x["grup"]                            # geri koyma grubu bütün olarak geri koyar (ya da hiç)
    if b["tur"] == "yok":
        r["onceden_vardi"] = False
    elif b["tur"] in ("dosya", "bag"):
        r.update(_hal(b))
        yedekle(o, hedef_fs, b, yedek_dizin + x["hedef"])
    else:
        raise GuncelleHatasi("hedef dosya değil (%s): %s" % (b["tur"], x["hedef"]))
    return r


def _ayni_hal(once, simdi):
    """Sınıflandırmadaki hâl ile şimdiki hâl içerikçe aynı mı (kip/sahip sayılmaz)."""
    once = once or {}
    if once.get("tur") != simdi.get("tur"):
        return False
    if simdi["tur"] == "dosya":
        return once.get("ozet") == simdi.get("ozet")
    if simdi["tur"] == "bag":
        return once.get("bag") == simdi.get("bag") and once.get("bag_ozet") == simdi.get("bag_ozet")
    return True


def kur_bir(o, x, z, yedek_dizin, k, kayitlar, durum):
    """Tek dosyayı kurar. Kurmadan hemen önce Pi'deki hâle yeniden bakılır: sınıflandırmadan sonra değiştiyse (ör. panelin boşalması
    beklenirken Maestro static/ dosyasını düzenledi) dosya KURULMAZ. Döner: kuruldu mu."""
    if not _ayni_hal(x.get("simdi"), hedef_bilgi(o, o.fs(x["hedef"]))):
        o.yaz("  KURULMADI: Pi'de değişmiş (kurulum sırasında): %s (sınıflandırmadan sonra Pi'de değişti; bakmak: maestro-guncelle "
              "fark %s)" % (o.goster(x["hedef"]), o.goster(x["hedef"])))
        return False
    taban = durum.setdefault("taban", {})
    kayitlar.append(eski_hal(o, x, yedek_dizin, taban))
    if isinstance((durum.get("korunan") or {}).get(x["hedef"]), dict):
        kayitlar[-1]["eski_korunan"] = dict(durum["korunan"][x["hedef"]])   # geri almada "korunuyor" da geri gelsin
    kayit_yaz(o, z, k)
    dosya_yaz(o, x["kaynak_fs"], o.fs(x["hedef"]), x["sahip"], x["kip"])
    b = hedef_bilgi(o, o.fs(x["hedef"]))
    if b["tur"] != "dosya" or b.get("ozet") != x["yeni_ozet"]:
        raise GuncelleHatasi("kurulan dosya doğrulanamadı: %s" % x["hedef"])
    taban[x["hedef"]] = x["yeni_ozet"]
    (durum.get("korunan") or {}).pop(x["hedef"], None)
    (durum.get("incelenen") or {}).pop(x["hedef"], None)
    etiket = {"eksik": "eklendi:    ", "bag": "bağ → dosya:", "pi_degismis": "zorla:      ", "bilinmeyen": "kur (Pi'deki elle?):",
              "korunan": "kur (korunuyordu):"}.get(x["durum"], "güncellendi:")
    if x["durum"] in ("bilinmeyen", "pi_degismis", "korunan") and x["simdi"].get("tur") == "bag":
        etiket = "bağ → dosya (%s):" % {"bilinmeyen": "bilinmeyen", "pi_degismis": "Pi'de değişmiş", "korunan": "korunuyordu"}[x["durum"]]
    o.yaz("  %s %s" % (etiket, o.goster(x["hedef"])))
    return True


def yedek_bul(o, calistirma, hedef):
    for d in (o.yedek_kok() + "/" + calistirma, o.yedek_kok() + "/eski/" + calistirma):
        if os.path.lexists(d + hedef):
            return d + hedef
    return None


def _taban_geri(durum, r):
    """Taban (ve kurulumla düşen "korunan" kaydı) kurulumdan önceki hâline döner."""
    taban = durum.setdefault("taban", {})
    if r.get("eski_taban") is None:
        taban.pop(r["hedef"], None)
    else:
        taban[r["hedef"]] = r["eski_taban"]
    if isinstance(r.get("eski_korunan"), dict):
        durum.setdefault("korunan", {})[r["hedef"]] = r["eski_korunan"]


def _zaten_eski(simdi, r):
    """Hedef kayıttaki eski hâlinde mi (içerik, kip, sahip): geri koymaya gerek yok (ör. kurulumu yarıda kalan dosya)."""
    return (r.get("eski_tur") == "dosya" and simdi["tur"] == "dosya" and simdi.get("ozet") == r.get("eski_ozet")
            and "%04o" % simdi["kip"] == r.get("eski_kip") and (simdi["uid"], simdi["gid"]) == (r.get("uid"), r.get("gid")))


def _geri_kaynak(o, r, calistirma):
    """Düz dosya kaydının doğrulanmış yedeği. Yedek yoksa ya da özeti kayıttaki eski özetle tutmuyorsa (yarım, bozuk):
    GuncelleHatasi (o dosya geri konmaz)."""
    kaynak = yedek_bul(o, calistirma, r["hedef"])
    if kaynak is None:
        raise GuncelleHatasi("yedeği yok")
    yo = _yedek_ozeti(o, kaynak)
    if not r.get("eski_ozet") or yo != r.get("eski_ozet"):
        raise GuncelleHatasi("yedek doğrulanamadı (özeti %s, kayıttaki %s: yedek bozuk ya da yarım); GERİ KONMADI, şimdiki hâli "
                             "yerinde (yedek: %s)" % ((yo or "okunamadı")[:12], (r.get("eski_ozet") or "yok")[:12], kaynak))
    return kaynak


def _geri_hedefi(o, r):
    """Kayıttaki hedef bugünkü güven sınırının içinde mi: kayit.json ~ altındadır, elle değiştirilmiş bir kayıtla root'un başka bir
    dosyasının üstüne yazılamasın."""
    sorun = izin_sorunu(ev_bicimi(r["hedef"], o.ev), False, r.get("sahip"), dosya=True) if isinstance(r.get("hedef"), str) else "hedef yok"
    if sorun is None and posixpath.normpath(r["hedef"]) != r["hedef"]:
        sorun = "yol düz değil"
    if sorun:
        raise GuncelleHatasi("kayıttaki hedef güven sınırının dışında (%s); GERİ KONMADI" % sorun)


def _grup_geri_engeli(o, dosyalar, calistirma):
    """Birlikte kurulur (haritada "grup"): bir grubun bu kayıttaki üyelerinden biri geri konamayacaksa (yedeği yok ya da bozuk,
    hedef klasör) grubun HİÇBİR üyesi geri konmaz; yarım geri koyma uyumsuz bir çift bırakmasın (ör. yeni maestro-kimlikli + eski
    github-ekip.mjs). Geri koyarken bir üye konamazsa grubun kalan (harita sırasında öndeki) üyeleri de konmaz (geri_koy).
    Yalnız okur. Döner: {grup: neden}."""
    engel = {}
    for r in dosyalar:
        gr = r.get("grup")
        if not gr or gr in engel or r.get("yalniz_kip"):
            continue
        try:
            _geri_hedefi(o, r)
            simdi = hedef_bilgi(o, o.fs(r["hedef"]))
            if simdi["tur"] in ("klasor", "ozel"):
                raise GuncelleHatasi("hedef dosya değil (%s)" % simdi["tur"])
            if r.get("onceden_vardi") and r.get("eski_tur") != "bag" and not _zaten_eski(simdi, r):
                _geri_kaynak(o, r, calistirma)
        except (GuncelleHatasi, OSError) as e:
            engel[gr] = "%s: %s" % (o.goster(r["hedef"]), e)
    return engel


def geri_koy(o, dosyalar, calistirma, yedek_dizin, durum, hata_yolu=False):
    """Kayıttaki dosyaları calistirma'nın yedeklerinden geri koyar (bağsa bağı yeniden kurar, eski kip ve sahiple). Şimdiki hâl önce
    yedek_dizin'e alınır; önceden olmayan dosya oraya TAŞINIR, silinmez. hata_yolu (kurulum yarıda kaldı, disk dolmuş olabilir):
    şimdiki içeriği depodakiyle aynı olanın yedeği atlanır. Taban özet kurulumdan önceki hâline döner. Bir grubun bir üyesi geri
    konamayacaksa o grubun hiçbir üyesi geri konmaz (_grup_geri_engeli).
    Döner: (yeni kayıtlar: geri almanın kendisi de geri alınabilsin, sorunlar)."""
    taban = durum.setdefault("taban", {})
    yeni, sorun = [], []
    grup_engel = _grup_geri_engeli(o, dosyalar, calistirma)
    for r in reversed(dosyalar):
        hedef_fs = o.fs(r["hedef"])
        if r.get("grup") in grup_engel:
            sorun.append("%s: grup %s (birlikte kurulur) GERİ KONMADI, şimdiki hâli yerinde: grubun bir üyesi geri konamıyor (%s)"
                         % (o.goster(r["hedef"]), r["grup"], grup_engel[r["grup"]]))
            continue
        n = {k: r.get(k) for k in ("hedef", "depo", "kaynak", "sahip", "kip", "birimler")}
        n.update(yeni_ozet=r.get("eski_ozet"), eski_ozet=r.get("yeni_ozet"), eski_taban=taban.get(r["hedef"]))
        if r.get("grup"):
            n["grup"] = r["grup"]
        try:
            _geri_hedefi(o, r)
            simdi = hedef_bilgi(o, hedef_fs)
            if r.get("yalniz_kip"):
                if simdi["tur"] != "dosya":
                    raise GuncelleHatasi("dosya yok")
                n.update(_hal(simdi), yalniz_kip=True)
                kip_ayarla(o, hedef_fs, r["eski_kip"], r["uid"], r["gid"], simdi)
                yeni.append(n)
                continue
            if simdi["tur"] in ("klasor", "ozel"):
                raise GuncelleHatasi("hedef dosya değil (%s)" % simdi["tur"])
            if _zaten_eski(simdi, r):
                _taban_geri(durum, r)                    # zaten eski hâlinde (ör. kurulumu yarıda kalan dosya): dokunulmaz
                continue
            if simdi["tur"] == "yok":
                n["onceden_vardi"] = False
            else:
                n.update(_hal(simdi))
            if r.get("onceden_vardi"):
                kaynak = None
                if r.get("eski_tur") != "bag":
                    kaynak = _geri_kaynak(o, r, calistirma)  # yedek kayıttaki eski özetle tutmuyorsa (yarım, bozuk) geri konmaz
                atla = hata_yolu and simdi["tur"] == "dosya" and simdi.get("ozet") == r.get("yeni_ozet")
                if simdi["tur"] != "yok" and not atla:
                    yedekle(o, hedef_fs, simdi, yedek_dizin + r["hedef"])
                if r.get("eski_tur") == "bag":
                    bag_kur(o, r["bag"], hedef_fs, r["sahip"])
                else:
                    kok = r["sahip"] == "root"
                    dosya_yaz(o, kaynak, hedef_fs, r["sahip"], r.get("eski_kip") or r["kip"],
                              r.get("uid") if kok else None, r.get("gid") if kok else None)
            elif simdi["tur"] != "yok":
                tasi(o, hedef_fs, yedek_dizin + r["hedef"], r["sahip"])
            else:
                _taban_geri(durum, r)
                continue
            _taban_geri(durum, r)
        except (GuncelleHatasi, OSError) as e:
            sorun.append("%s: %s" % (o.goster(r["hedef"]), e))
            if r.get("grup"):                            # grubun harita sırasında öndeki üyeleri (ör. kitaplık) yeni kalır
                grup_engel.setdefault(r["grup"], "%s: %s" % (o.goster(r["hedef"]), e))
            continue
        yeni.append(n)
    for s in sorun:
        o.yaz("  UYARI: geri konamadı: %s" % s)
    return yeni, sorun


def _sira(c):
    """Çalıştırma adının sırası: zaman, sonra aynı saniyedeki ek (-2, -3, ... -10 sayı olarak)."""
    return (c[:15], int(c[16:]) if len(c) > 15 else 1)


def calistirmalar(o):
    try:
        return sorted((d for d in os.listdir(o.yedek_kok()) if CALISTIRMA_RE.match(d)), key=_sira)
    except OSError:
        return []


def yedek_sinirla(o, hedefler):
    """Dosya başına son YEDEK_SAKLA yedek kalır; eskiler silinmez, ~/.yedek/guncelle/eski/<zaman>/... altına taşınır."""
    kok = o.yedek_kok()
    hepsi = calistirmalar(o)
    n = 0
    for h in sorted(set(hedefler)):
        olanlar = [c for c in hepsi if os.path.lexists(kok + "/" + c + h)]
        for c in olanlar[:-YEDEK_SAKLA]:
            hedef = kok + "/eski/" + c + h
            os.makedirs(os.path.dirname(hedef), exist_ok=True)
            shutil.move(kok + "/" + c + h, hedef)
            n += 1
    return n


def calistirma_ac(o):
    z = time.strftime("%Y%m%d-%H%M%S", time.localtime(o.simdi()))
    kok, ad, i = o.yedek_kok(), z, 1
    while os.path.exists(kok + "/" + ad) or os.path.exists(kok + "/eski/" + ad):
        i += 1
        ad = "%s-%d" % (z, i)
    os.makedirs(kok + "/" + ad)
    return ad, kok + "/" + ad


def kayit_oku(o, calistirma):
    return kr.json_oku(o.yedek_kok() + "/" + calistirma + "/kayit.json", {})


def kayit_yaz(o, calistirma, kayit):
    yol = o.yedek_kok() + "/" + calistirma + "/kayit.json"
    kr.json_yaz(yol, kayit)
    _fsync_yolu(yol)


def bos_yer_denetle(o, ogeler):
    toplam = sum(os.path.getsize(x["kaynak_fs"]) for x in ogeler)
    gerek = max(toplam * BOS_YER_KAT, BOS_YER_EN_AZ)
    bos = o.bos_yer(o.yedek_kok())
    if bos < gerek:
        raise GuncelleHatasi("yetersiz boş yer: %d MB boş, en az %d MB gerekli (kurulacak %d dosya × %d); hiçbir şey kurulmadı"
                             % (bos // 2 ** 20, gerek // 2 ** 20, len(ogeler), BOS_YER_KAT))


# ------------------------------------------------------------------------------------------------ birimler
def birim_ayir(b):
    return ("sistem", b[len("sistem:"):]) if b.startswith("sistem:") else ("kullanici", b)


def birim_adi(b):
    return b[1] if b[0] == "kullanici" else "sistem:" + b[1]


def panel_mi(b):
    return b[0] == "kullanici" and b[1] in (PANEL, PANEL + ".service")


def ic_birim_mi(o, b):
    return b[0] == "kullanici" and (b[1] if "." in b[1] else b[1] + ".service") in o.ic_birimler


def birim_kumesi(o, kayitlar):
    """Kayıtlardaki (ya da kurulacak öğelerdeki) değişikliklerden: (yeniden başlatılacak birimler, daemon-reload gereken
    kapsamlar). Kullanıcı .timer dosyası (maestro*.timer) değiştiyse o zamanlayıcı da listeye girer (yeniden kurulsun diye;
    çalışmıyorsa dokunulmaz). Sistem birimi hiçbir zaman listeye girmez (yalnız daemon-reload; yeniden kurmak elle)."""
    birimler, reload = [], set()
    kokler = (("kullanici", o.ev + "/.config/systemd/user/"), ("sistem", "/etc/systemd/system/"))
    for r in kayitlar:
        if r.get("yalniz_kip"):
            continue
        for b in r.get("birimler") or []:
            b = birim_ayir(b)
            if b not in birimler:
                birimler.append(b)
        for kapsam, kok in kokler:
            if r["hedef"].startswith(kok):
                reload.add(kapsam)
                ad = r["hedef"][len(kok):]
                if kapsam == "kullanici" and "/" not in ad and ZAMANLAYICI_RE.match(ad) and (kapsam, ad) not in birimler:
                    birimler.append((kapsam, ad))
    return birimler, reload


def sistem_zamanlayici_notu(o, kayitlar):
    s = sorted({r["hedef"][len("/etc/systemd/system/"):] for r in kayitlar if not r.get("yalniz_kip")
                and r["hedef"].startswith("/etc/systemd/system/") and r["hedef"].endswith(".timer")})
    for ad in s:
        o.yaz("  sistem zamanlayıcısı değişti (%s): daemon-reload yapıldı; yeniden kurmak elle: sudo systemctl restart %s" % (ad, ad))


def kendi_birimleri(yol="/proc/self/cgroup"):
    """Bu sürecin içinde çalıştığı systemd birimleri (örn. web terminali maestro-terminal.service). O birimi yeniden başlatmak
    bu komutu da öldürür: öyle bir birim yeniden başlatılmaz, bekleyene yazılır."""
    try:
        with open(yol, encoding="utf-8") as f:
            return set(re.findall(r"/([^/\s]+\.service)", f.read()))
    except OSError:
        return set()


def systemctl(o, kapsam, *arg):
    if kapsam == "kullanici":
        return o.systemctl + ["--user"] + list(arg)
    return (o.sudo if arg and arg[0] in ("daemon-reload", "restart") else []) + o.systemctl + list(arg)


def etkinlik(o, b):
    _, cikti, _ = o.komut(systemctl(o, b[0], "is-active", b[1]), 30)
    return (cikti.strip().splitlines() or ["?"])[-1]


def panel_mesgul(o):
    """Panelin meşgul olma nedenleri (boş liste: boş olduğu BİLİNİYOR). /saglik yanıt vermezse ya da JSON değilse durum
    bilinmiyor: boş sayılmaz (yeniden başlatma bir turu kesebilir), neden olarak döner."""
    d, j, h = o.http(o.panel_saglik, 5.0)
    if not d or not isinstance(j, dict):
        return ["/saglik yanıt vermiyor (%s): boş olup olmadığı bilinmiyor" % (h or ("HTTP %s" % d if d else "?"))]
    n = []
    if (j.get("claude") or {}).get("mesgul"):
        n.append("tur sürüyor")
    for alan, metin in (("kuyruk", "%s söz sırada"), ("bekleyen_kart", "%s onay kartı bekliyor"), ("arkaplan", "%s arka plan işi")):
        if j.get(alan):
            n.append(metin % j[alan])
    return n


def panel_bosta_bekle(o, bekle_sn):
    son, soylendi = o.simdi() + bekle_sn, False
    while True:
        n = panel_mesgul(o)
        if not n:
            return True, []
        if o.simdi() >= son:
            return False, n
        if not soylendi:
            o.yaz("  maestro-panel meşgul ya da durumu bilinmiyor (%s); boş olduğu görülene dek en çok %d dk bekleniyor"
                  % (", ".join(n), round(bekle_sn / 60)))
            soylendi = True
        o.uyu(max(1.0, min(PANEL_YOKLA_SN, son - o.simdi())))


def saglik_bekle(o, b):
    """Yeniden başlatılan birim etkin mi (panelde ayrıca /saglik ok)? (tamam, neden)."""
    son, neden = o.simdi() + SAGLIK_SN, "?"
    while True:
        e = etkinlik(o, b)
        tamam, neden = e == "active", "birim %s" % e
        if tamam and panel_mi(b):
            d, j, h = o.http(o.panel_saglik, 5.0)
            tamam = d == 200 and isinstance(j, dict) and bool(j.get("ok"))
            if not d:
                neden = "/saglik yanıt vermiyor (%s)" % (h or "?")
            else:
                neden = "/saglik HTTP %s %s" % (d, ",".join(j.get("neden") or []) if isinstance(j, dict) else "")
        if tamam:
            o.uyu(SAKIN_SN)
            e = etkinlik(o, b)
            if e == "active":
                return True, ""
            neden = "birim etkinleşti ama düştü (%s)" % e
        if o.simdi() >= son:
            return False, neden
        o.uyu(2)


def daemon_reload(o, reload):
    sorun = []
    for kapsam in sorted(reload):
        kod, _, err = o.komut(systemctl(o, kapsam, "daemon-reload"), 120)
        o.yaz("  daemon-reload (%s)%s" % ("kullanıcı" if kapsam == "kullanici" else "sistem", "" if kod == 0 else ": HATA " + err.strip()[-160:]))
        if kod != 0:
            sorun.append(("daemon-reload", kapsam))
    return sorun


def birimleri_isle(o, birimler, reload, panel_bekle_sn, panel_oncesi=None, panel_geri=None):
    """daemon-reload, yeniden başlatma (yalnız çalışan birimler; panel en sonda ve yalnız boştayken), sağlık denetimi.
    panel_oncesi: panel yeniden başlatılmadan hemen önce (boşken) ya da panel çalışmıyorsa çağrılır (static/ kurulumu).
    panel_geri: panel_oncesi'nden sonra panel meşgul göründüyse çağrılır (static/ geri çekilir; panel yine boş görülünce
    panel_oncesi yeniden çağrılır). Böylece static/ yalnız panel hemen ardından yeniden başlatılacaksa (ya da panel
    çalışmıyorsa) kurulu kalır.
    sagliksiz: [(ad, neden)]; sagliksiz_birim: yeniden başlatılıp sağlıksız çıkan birimler (bozuk kodla çalışıyorlar)."""
    r = {"baslatilan": [], "calismiyor": [], "bekleyen": [], "sagliksiz": [], "sagliksiz_birim": [], "izinsiz": []}
    dusen = set()
    for _, kapsam in daemon_reload(o, reload):
        r["sagliksiz"].append(("daemon-reload (%s)" % kapsam, "başarısız"))
    for b in [x for x in birimler if not panel_mi(x)] + [x for x in birimler if panel_mi(x)]:
        if not birim_izinli(b):                          # kapalı liste: durum dosyasından gelen bekleyen de buradan geçer
            r["izinsiz"].append(b)
            o.yaz("  UYARI: %s yeniden başlatılabilir birimler listesinde değil; dokunulmadı" % birim_adi(b))
            continue
        if etkinlik(o, b) not in CALISIYOR:
            r["calismiyor"].append(b)
            o.yaz("  %s çalışmıyordu; yeniden başlatılmadı" % birim_adi(b))
            if panel_mi(b) and panel_oncesi:
                try:
                    panel_oncesi()
                except (GuncelleHatasi, OSError) as e:
                    r["sagliksiz"].append(("panel dosyaları", str(e)))
            continue
        if ic_birim_mi(o, b):
            r["bekleyen"].append(b)
            o.yaz("  %s: bu komut o birimin içinden çalışıyor (yeniden başlatmak onu da keserdi): yeniden BAŞLATILMADI" % birim_adi(b))
            continue
        if panel_mi(b):
            son, kuruldu, hata = o.simdi() + panel_bekle_sn, False, None
            while True:
                bos, n = panel_bosta_bekle(o, max(0.0, son - o.simdi()))
                if bos and panel_oncesi and not kuruldu:
                    kuruldu = True
                    try:
                        panel_oncesi()
                    except (GuncelleHatasi, OSError) as e:
                        hata = ("panel dosyaları kurulamadı", e)
                        break
                if bos:                                  # yeniden başlatmadan HEMEN önce bir daha (pencereyi daraltır, kapatmaz)
                    n = panel_mesgul(o)
                    bos = not n
                    if not bos:
                        o.yaz("  maestro-panel yeniden başlatılmadan hemen önce meşgul göründü (%s)" % ", ".join(n))
                        if kuruldu and panel_geri:       # static/ panelle birlikte bekler: eski süreç yenisini sunmasın
                            try:
                                panel_geri()
                            except (GuncelleHatasi, OSError) as e:
                                hata = ("static/ dosyaları geri çekilemedi (yeni static/ eski panel süreciyle sunulabilir)", e)
                                break
                            kuruldu = False
                if bos or o.simdi() >= son:
                    break
                o.uyu(max(1.0, min(PANEL_YOKLA_SN, son - o.simdi())))
            if hata is not None:
                r["sagliksiz"].append(("panel dosyaları", "%s: %s" % hata))
                o.yaz("  HATA: %s: %s" % hata)
                continue
            if not bos:
                r["bekleyen"].append(b)
                o.yaz("  maestro-panel boş görülmedi (%s): yeniden BAŞLATILMADI (bekleyen%s)"
                      % (", ".join(n), "; static/ dosyaları KURULU, şimdiden geçerli (panel her istekte diskten okur)"
                         if kuruldu else ""))
                continue
        kod, _, err = o.komut(systemctl(o, b[0], "restart", b[1]), 300)
        r["baslatilan"].append(b)
        if kod != 0:
            dusen.add(b)
            r["sagliksiz"].append((birim_adi(b), "yeniden başlatılamadı: %s" % err.strip()[-160:]))
            r["sagliksiz_birim"].append(b)
            o.yaz("  SAĞLIKSIZ: %s yeniden başlatılamadı" % birim_adi(b))
        else:
            o.yaz("  yeniden başlatıldı: %s" % birim_adi(b))
    for b in r["baslatilan"]:
        if b in dusen:
            continue
        tamam, neden = saglik_bekle(o, b)
        if tamam:
            o.yaz("  sağlık: %s tamam" % birim_adi(b))
        else:
            r["sagliksiz"].append((birim_adi(b), neden))
            r["sagliksiz_birim"].append(b)
            o.yaz("  SAĞLIKSIZ: %s (%s)" % (birim_adi(b), neden))
    return r


# ------------------------------------------------------------------------------------------------ durum
def durum_yolu(o):
    return os.path.join(o.durum_dizini, "guncelle.json")


def _atomik_yaz(yol, metin, kip=0o600):
    """Geçici dosya + fsync + yeniden adlandırma (yarım yazılmış dosya hiç görünmez)."""
    os.makedirs(os.path.dirname(yol) or ".", exist_ok=True)
    gecici = "%s.%d.yeni" % (yol, os.getpid())
    fd = os.open(gecici, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, kip)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(metin)
            f.flush()
            os.fsync(f.fileno())
        for deneme in range(20):
            try:
                os.replace(gecici, yol)
                break
            except PermissionError:                      # yalnız Windows (sınama): virüs tarayıcısı hedefi kısa süre tutabilir
                if os.name != "nt" or deneme == 19:
                    raise
                time.sleep(0.05)
    except BaseException:
        try:
            os.remove(gecici)
        except OSError:
            pass
        raise
    if os.name == "posix":
        try:
            d = os.open(os.path.dirname(yol) or ".", os.O_RDONLY)
            try:
                os.fsync(d)
            finally:
                os.close(d)
        except OSError:
            pass


def durum_kaydet(o, durum):
    """Atomik yazar. Bu çalıştırmanın ilk yazımından önce, başta sağlam okunan dosya guncelle.json.onceki olur (bir önceki kopya)."""
    yol = durum_yolu(o)
    if not getattr(o, "onceki_alindi", False):
        if getattr(o, "durum_saglam", False) and os.path.isfile(yol):
            with open(yol, encoding="utf-8") as f:
                _atomik_yaz(yol + ".onceki", f.read())
        o.onceki_alindi = True
    _atomik_yaz(yol, json.dumps(durum, ensure_ascii=False, indent=1))


# ------------------------------------------------------------------------------------------------ kurulu sürüm
def surum_yolu(o):
    return os.path.join(o.durum_dizini, SURUM_DOSYASI)


def surum_yaz(o, h):
    """Kurulu sürümü ve commit'i yazar: sürüm, kurulan açık depo commit'inden geriye en yakın vX.Y.Z etiketi (yerel git, ağsız; etiket
    bulunamazsa önceki sürüm kalır, o da yoksa null: yeni başlangıçlı depoda ilk vX.Y.Z'ye dek). Yalnız tam uygula'dan sonra
    (kurulu_commit ile aynı kural). Commit ve sürüm aynıysa dosyaya dokunmaz (tarih ilk
    kurulum anı kalır). Yazılamaması kurulumu düşürmez."""
    commit = h["commit"][ACIK_DEPO]
    kod, c, _ = o.komut(yerel_git(o, h["yollar"][ACIK_DEPO]) + ["describe", "--tags", "--abbrev=0", "--match", SURUM_ETIKETI, commit], 30)
    eski = kr.json_oku(surum_yolu(o), {})
    yeni = {"surum": (c.strip().lstrip("v") if kod == 0 else None) or eski.get("surum"), "commit": commit[:7]}
    if {k: eski.get(k) for k in yeni} == yeni and eski.get("tarih"):
        return
    surum_geri(o, dict(yeni, tarih=iso(o.simdi())))


def surum_geri(o, veri):
    """Sürüm dosyasını verilen hâle getirir (None: dosya yoktu, kaldırılır)."""
    try:
        if veri:
            _atomik_yaz(surum_yolu(o), json.dumps(veri, ensure_ascii=False))
        elif os.path.exists(surum_yolu(o)):
            os.remove(surum_yolu(o))
    except OSError as e:
        o.yaz("UYARI: kurulu sürüm yazılamadı (%s)" % type(e).__name__)


def surum_geri_al(o, k, durum):
    """Eksiksiz geri alınan çalıştırmadan sonra (elle geri-al ve sağlıksızda otomatik) kurulu sürüm ve kurulu_commit o çalıştırmadan
    önceki hâline döner; yalnız ikisi hâlâ o çalıştırmanın commit'ini gösteriyorsa (sonradan başkası kurulduysa dokunulmaz)."""
    commit = k.get("commit") or {}
    if "onceki_surum" in k and kr.json_oku(surum_yolu(o), {}).get("commit") == commit.get(ACIK_DEPO):
        surum_geri(o, k["onceki_surum"])
    if isinstance(k.get("onceki_commit"), dict) and kisa(durum.get("kurulu_commit") or {}) == commit:
        durum["kurulu_commit"] = dict(k["onceki_commit"])


def durum_yapisi_sorunu(j):
    """Okunan durumun yapısı beklendiği gibi mi (sessiz sıfırlama olmasın diye). Sorun metni ya da None."""
    if not isinstance(j, dict):
        return "kök nesne değil"
    for alan, tur in (("taban", dict), ("korunan", dict), ("incelenen", dict), ("kurulu_commit", dict), ("bildirim", dict),
                      ("bekleyen", list), ("calistirmalar", list), ("hata", dict), ("gecis", dict), ("imza", dict)):
        if alan in j and j[alan] is not None and not isinstance(j[alan], tur):
            return "%s alanı %s değil" % (alan, "nesne" if tur is dict else "liste")
    if any(not isinstance(k, str) or not isinstance(v, str) for k, v in (j.get("taban") or {}).items()):
        return "taban alanı bozuk"
    if any(not isinstance(e, dict) or not isinstance(e.get("birimler"), list) for e in j.get("bekleyen") or []):
        return "bekleyen alanı bozuk"
    return None


def _zaman_metni(yol):
    try:
        return time.strftime("%Y-%m-%d %H:%M", time.localtime(os.path.getmtime(yol)))
    except OSError:
        return "?"


def durum_oku(o):
    """Durum dosyasını SIKI okur. Yoksa (ve .onceki de yoksa) ilk çalıştırma: {}. Okunamazsa DurumBozuk (araç durur; dosyaya ve
    .onceki'ye dokunulmaz, ne yapılacağı iletide)."""
    yol = durum_yolu(o)
    onceki = yol + ".onceki"
    neden = None
    if not os.path.exists(yol):
        if not os.path.exists(onceki):
            o.durum_saglam = False
            return {}
        neden = "dosya yok ama bir önceki kopyası var (silinmiş ya da yarıda kalmış)"
    else:
        try:
            with open(yol, encoding="utf-8") as f:
                j = json.load(f)
            neden = durum_yapisi_sorunu(j)
        except (OSError, ValueError) as e:
            neden = "%s: %s" % (type(e).__name__, str(e)[:160])
    if neden is None:
        o.durum_saglam = True
        return j
    g = o.goster
    onceki_hal = "yok"
    if os.path.exists(onceki):
        try:
            with open(onceki, encoding="utf-8") as f:
                onceki_hal = "sağlam" if durum_yapisi_sorunu(json.load(f)) is None else "yapısı bozuk"
        except (OSError, ValueError):
            onceki_hal = "okunamıyor"
        onceki_hal += ", %s" % _zaman_metni(onceki)
    raise DurumBozuk(
        "durum dosyası okunamadı (%s: %s). HİÇBİR ŞEY YAPILMADI; durum dosyasına ve bir önceki kopyasına dokunulmadı (taban, bekleyen "
        "yeniden başlatmalar, korunan dosyalar ve HATA işareti bu dosyadadır; sessizce sıfırlanmaz).\n"
        "  Bir önceki kopya: %s (%s).\n"
        "  Ne yapılır: iki dosyaya bakın. Önceki kopya doğruysa: cp %s %s\n"
        "  İkisi de kullanılamazsa bozuk dosyayı kenara alın (mv %s %s.bozuk; .onceki de varsa onu da) ve yeniden çalıştırın: taban "
        "sıfırlanır, Pi'de depodan farklı her dosya 'bilinmeyen fark' olur (hiçbiri kendiliğinden ezilmez); bekleyen yeniden "
        "başlatmaları 'systemctl --user status maestro-panel' ile elle denetleyin."
        % (g(yol), neden, g(onceki), onceki_hal, g(onceki), g(yol), g(yol), g(yol)))


def hata_isaretle(o, durum, birimler, nedenler, calistirma, tur):
    """Açık HATA durumu: geri almadan sonra da sağlıksız birimler. Birimler yeniden sağlıklı görülünce kalkar (hata_denetle)."""
    durum["hata"] = {
        "zaman": iso(o.simdi()), "tur": tur, "calistirma": calistirma, "birimler": [birim_adi(b) for b in birimler],
        "neden": "; ".join("%s: %s" % kv for kv in nedenler)[:600],
        "ne_yapilir": "journalctl --user -u <birim> -n 100 ile nedenine bakın; düzeltince 'systemctl --user reset-failed <birim>' "
                      "(başlatma sınırına takıldıysa restart reddedilir), 'systemctl --user restart <birim>' ve "
                      "'maestro-guncelle durum'. Dosyaları başka bir sürüme döndürmek için: maestro-guncelle geri-al [ZAMAN]. İşaret, "
                      "birimler sağlıklı görülünce bir sonraki fark/uygula/yeniden-baslat çalıştırmasında kalkar.",
    }


def birim_saglikli_mi(o, b):
    """Tek yoklama (beklemeden): birim active, panelse /saglik ok. (tamam, açıklama)."""
    e = etkinlik(o, b)
    if e != "active":
        return False, "birim %s" % e
    if panel_mi(b):
        d, j, h = o.http(o.panel_saglik, 5.0)
        if not (d == 200 and isinstance(j, dict) and j.get("ok")):
            return False, "/saglik %s" % (("HTTP %s" % d) if d else ("yanıt yok (%s)" % (h or "?")))
    return True, "sağlıklı"


def hata_denetle(o, durum, kaldir=True):
    """Açık HATA işareti varsa birimleri bir kez yoklar. Hepsi sağlıklıysa (kaldir) işaret kalkar: None. Yoksa işaret döner."""
    h = durum.get("hata")
    if not isinstance(h, dict):
        return None
    sonuc = [(ad,) + birim_saglikli_mi(o, birim_ayir(ad)) for ad in h.get("birimler") or []
             if isinstance(ad, str) and BIRIM_RE.match(ad)]
    simdi = ", ".join("%s: %s" % (ad, a) for ad, _, a in sonuc)
    if sonuc and all(t for _, t, _ in sonuc):
        if kaldir:
            durum.pop("hata", None)
            o.yaz("Önceki HATA durumu (%s, %s) düzelmiş: %s sağlıklı; işaret kaldırıldı."
                  % (h.get("zaman"), h.get("tur"), ", ".join(ad for ad, _, _ in sonuc)))
            return None
    return dict(h, simdi=simdi, saglikli=bool(sonuc) and all(t for _, t, _ in sonuc))


def hata_yaz(o, h):
    o.yaz("HATA DURUMU (%s, %s): %s" % (h.get("zaman"), h.get("tur"), h.get("neden")))
    if h.get("simdi"):
        o.yaz("  şimdi: %s" % h["simdi"])
    o.yaz("  ne yapılır: %s" % h.get("ne_yapilir"))


def kayit_ekle(o, durum, kayit):
    durum.setdefault("calistirmalar", []).append(kayit)
    durum["calistirmalar"] = durum["calistirmalar"][-KAYIT_SAKLA:]
    durum["son"] = kayit
    durum_kaydet(o, durum)


def bekleyen_oku(durum):
    """Bekleyen çalıştırmalar (eskiden yeniye): [{"calistirma", "birimler", "reload", "zaman"}]."""
    return [b for b in durum.get("bekleyen") or [] if isinstance(b, dict) and isinstance(b.get("birimler"), list)]


def bekleyen_birimler(durum):
    s = []
    for e in bekleyen_oku(durum):
        for u in e["birimler"]:
            b = birim_ayir(u)
            if b not in s:
                s.append(b)
    return s


def bekleyen_guncelle(durum, kalan):
    """Yeniden başlatma turundan sonra: hâlâ bekleyen birimleri olan çalıştırmalar kalır (daemon-reload yapıldı)."""
    yeni = []
    for e in bekleyen_oku(durum):
        bb = [u for u in e["birimler"] if birim_ayir(u) in kalan]
        if bb:
            yeni.append(dict(e, birimler=bb, reload=[]))
    durum["bekleyen"] = yeni


def kendi_dosyalari(o):
    if o.kendi is not None:
        return {os.path.normcase(os.path.realpath(x)) for x in o.kendi}
    s = {os.path.realpath(__file__), os.path.realpath(kr.__file__)}
    if sys.argv and sys.argv[0]:
        s.add(os.path.realpath(sys.argv[0]))
    return {os.path.normcase(x) for x in s}


def kendi_notu(o, kayitlar):
    kendi = kendi_dosyalari(o)
    k = [r["hedef"] for r in kayitlar if os.path.normcase(os.path.realpath(o.fs(r["hedef"]))) in kendi]
    if k:
        o.yaz("Not: maestro-guncelle'nin kendi dosyası değişti (%s); bu çalıştırma ESKİ kodla bitti, yeni kod sonraki çalıştırmada "
              "geçerli." % ", ".join(o.goster(x) for x in k))


def iso(an):
    return time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(an))


def panel_bekle_sn(dk):
    if dk is None:
        try:
            dk = float(os.environ.get("MAESTRO_GUNCELLE_PANEL_BEKLE_DK") or PANEL_BEKLE_DK)
        except ValueError:
            dk = PANEL_BEKLE_DK
    return max(0.0, float(dk)) * 60


# ------------------------------------------------------------------------------------------------ komutlar
DURUM_ACIKLAMA = {
    "ayni": "aynı", "kip": "kip/sahip farklı (içerik aynı)", "eksik": "eksik (Pi'de yok)",
    "farkli": "farklı (Pi son kurulanla aynı, depo yeni: güvenle kurulur)",
    "bag": "bağ (hedef sembolik bağ; gösterdiği içerik depodaki ya da tabandaki)",
    "pi_degismis": "Pi'de değişmiş (taban var; Pi ne tabandaki ne depodaki)",
    "bilinmeyen": "BİLİNMEYEN FARK (taban kaydı yok; Pi'deki depodakinden farklı: Pi'de elle değişmiş olabilir; ya da kırık/okunamayan bağ)",
    "korunan": "Pi'de değişmiş, korunuyor (sahibi 'koru' dedi: Pi'deki hâl taban, depo geride)",
    "engel": "kurulamaz (hedef klasör ya da özel dosya)",
}


def _liste(o, baslik, ogeler, satir, hepsi=False):
    if not ogeler:
        return
    o.yaz("%s (%d):" % (baslik, len(ogeler)))
    sinir = len(ogeler) if hepsi else LISTE_EN_COK
    for x in ogeler[:sinir]:
        o.yaz("  " + satir(x))
    if len(ogeler) > sinir:
        o.yaz("  … %d daha (tamamı: maestro-guncelle fark --json)" % (len(ogeler) - sinir))


def _oge_satiri(o):
    def satir(x):
        ek = ""
        b = x.get("simdi") or {}
        if b.get("tur") == "bag":
            ek = "  [bağ → %s%s]" % (b.get("bag"), "" if b.get("bag_ozet") else "; kırık ya da okunamıyor")
        elif x.get("durum") == "kip":
            ek = "  [kip %04o uid %s gid %s; harita %s %s]" % (b["kip"], b["uid"], b["gid"], x["kip"], x["sahip"])
        elif x.get("durum") == "engel":
            ek = "  [%s]" % b.get("tur")
        if x.get("durum") == "korunan" and isinstance(x.get("korunan"), dict):
            ek += "  [%s'den beri]" % x["korunan"].get("zaman", "?")
        if x.get("grup"):
            ek += "  [grup %s: birlikte kurulur]" % x["grup"]
        return "%s  ← %s%s%s" % (o.goster(x["hedef"]), kaynak_goster(x), ek, "  [emin değil]" if not x["emin"] else "")
    return satir


def imza_satirlari(imza):
    """"maestro: v0.8.0 (imzalı); imza bekleyen 3 commit" (depo başına bir satır; imzası kapalı depolar tek satırda)."""
    s, kapali = [], []
    for ad, x in (imza or {}).items():
        if not isinstance(x, dict):
            continue
        if x.get("kip") != "zorunlu":
            kapali.append(ad)
            continue
        n = x.get("bekleyen")
        s.append("%s: %s (imzalı)%s" % (ad, x.get("etiket"), "" if n == 0 else "; imza bekleyen %s commit" % ("?" if n is None else n)))
    if kapali:
        s.append("imza denetimi kapalı (güven dosyası): %s" % ", ".join(kapali))
    return s


def _commit_metni(h):
    return " · ".join("%s %s" % kv for kv in kisa(h["commit"]).items())


def _gruplar(h):
    g = {d: [x for x in h["ogeler"] if x["durum"] == d] for d in DURUMLAR}
    g["ayni"] = sum(1 for x in h["ogeler"] if x["durum"] == "ayni")
    return g


def _bildir_cekim(o, durum, e):
    bl = kr.Bildirici(kr.kaynak_etiketi("Güncelleme"), durum.setdefault("bildirim", {}), slack=o.slack, telefon_gonder=o.telefon, simdi=o.simdi())
    if durum.get("son_cekim_hatasi") != e.anahtar:
        bl.alarm("cekim", "Maestro güncelleme: depo çekilemedi", "📦 %s · ⏱️ günlük fark denetimi yapılamadı" % kimlik_gizle(e)[:300],
                 "uyari", telefon_iste=False)
    durum["son_cekim_hatasi"] = e.anahtar


def fark_imzasi(h, bekleyen, hata):
    """Bildirimin bağlı olduğu küme: her farklı dosyanın durumu, yolu, Pi ve depo özeti; fazladan girdiler; bekleyen yeniden
    başlatmalar; HATA. Küme aynıysa yeni bildirim gitmez; değişirse gider."""
    p = sorted("%s|%s|%s|%s" % (x["durum"], x["hedef"], (x.get("simdi_ozet") or "-")[:16], (x.get("yeni_ozet") or "-")[:16])
               for x in h["ogeler"] if x["durum"] != "ayni")
    p += sorted("fazladan|%s|%s" % (f["depo"], f["kaynak"]) for f in h["fazladan"])
    p += sorted("bekleyen|%s" % u for e in bekleyen for u in e["birimler"])
    if hata:
        p.append("hata|%s|%s" % (hata.get("zaman"), ",".join(hata.get("birimler") or [])))
    return hashlib.sha256("\n".join(p).encode("utf-8")).hexdigest()[:20]


def _bildir_fark(o, durum, h, g, bekleyen, hata, fark_var):
    bl = kr.Bildirici(kr.kaynak_etiketi("Güncelleme"), durum.setdefault("bildirim", {}), slack=o.slack, telefon_gonder=o.telefon, simdi=o.simdi())
    if bl.acik("cekim"):
        bl.duzeldi("cekim", "Maestro güncelleme: depo yeniden çekilebiliyor", "📦 %s" % _commit_metni(h))
    if fark_var or hata:
        imza = fark_imzasi(h, bekleyen, hata)
        eski = durum["bildirim"].get("fark") if bl.acik("fark") else None
        if eski is not None and eski.get("imza") == imza:
            pass                                         # aynı küme: yinelenmez (Slack'e hiç gidilmez)
        else:
            if eski is not None:                         # küme değişti: eski mesaj kapanır, yeni bildirim gider
                bl.duzeldi("fark", eski.get("baslik") or "Pi depodan farklı", "yerini yeni bildirim aldı (fark kümesi değişti)",
                           not_="yenilendi")
            n = sum(len(g[d]) for d in DURUMLAR)
            baslik = "%sPi depodan farklı: %d dosya%s" % ("HATA durumu · " if hata else "", n,
                                                          " · bekleyen yeniden başlatma" if bekleyen else "")
            ayrinti = ("🗂️ %s · fazladan %d%s%s · 📦 %s · ▶️ maestro-guncelle fark (karar: fark HEDEF, sonra kur ya da koru)"
                       % (" · ".join("%s %d" % (DURUM_ACIKLAMA[d].split(" (")[0], len(g[d])) for d in DURUMLAR if g[d]) or "dosya farkı yok",
                          len(h["fazladan"]),
                          (" · bekleyen: " + ", ".join(u for e in bekleyen for u in e["birimler"])) if bekleyen else "",
                          (" · HATA: " + str(hata.get("neden"))[:200]) if hata else "", _commit_metni(h)))
            k = bl.alarm("fark", baslik, ayrinti, "uyari" if hata else "bilgi", telefon_iste=False)
            k["imza"] = imza
    elif bl.acik("fark"):
        bl.duzeldi("fark", "Pi depoyla aynı", "📦 %s" % _commit_metni(h))
    bl.temizle()


def komut_fark(o, s, durum, kayit):
    if getattr(s, "hedefler", None):
        return komut_fark_icerik(o, s, durum, kayit)
    hata = hata_denetle(o, durum)
    try:
        h = hazirla(o, durum)
    except CekimHatasi as e:
        if s.bildir:
            _bildir_cekim(o, durum, e)
        raise
    durum.pop("son_cekim_hatasi", None)
    g = _gruplar(h)
    bekleyen = bekleyen_oku(durum)
    gunluk = commit_gunlugu(o, h, durum)
    fark_var = any(g[d] for d in DURUMLAR) or bool(bekleyen)
    kayit.update(commit=kisa(h["commit"]), degisen=0, fazladan=len(h["fazladan"]), sonuc="fark_var" if fark_var else "fark_yok",
                 **{d: len(g[d]) for d in DURUMLAR})
    if hata:
        kayit["hata_durumu"] = True
    if s.json:
        alan = lambda x: {"hedef": x["hedef"], "depo": x["depo"], "kaynak": x["kaynak"], "emin": x["emin"]}  # noqa: E731
        o.yaz(json.dumps(dict({d: [alan(x) for x in g[d]] for d in DURUMLAR},
                              commit=kisa(h["commit"]), commitler=gunluk, fazladan=h["fazladan"], ayni=g["ayni"],
                              toplam=len(h["ogeler"]), ilk_cekim=h["ilk_cekim"], bekleyen=bekleyen, gecici=len(h["gecici"]),
                              hata=hata, imza=h["imza"], oksuz=h["oksuz"], ustte=[dict(alan(x), alttaki=x["ustte"]) for x in h["ustte"]]),
                         ensure_ascii=False, indent=1))
    else:
        o.yaz("maestro-guncelle fark · %s" % _commit_metni(h))
        for s_ in imza_satirlari(h["imza"]):
            o.yaz(s_)
        for ad, c in gunluk.items():
            if c["not"]:
                o.yaz("%s: %s (%s)" % (ad, c["not"], c["yeni"]))
                continue
            o.yaz("%s %s..%s (%d commit%s)%s" % (ad, c["eski"], c["yeni"], min(len(c["satirlar"]), COMMIT_EN_COK),
                                                "+" if len(c["satirlar"]) > COMMIT_EN_COK else "", "  " + c["ozet"] if c["ozet"] else ""))
            for satir in c["satirlar"][:COMMIT_EN_COK]:
                o.yaz("  " + satir)
            if len(c["satirlar"]) > COMMIT_EN_COK:
                o.yaz("  … daha eski commitler de var")
        satir = _oge_satiri(o)
        _liste(o, "farklı", g["farkli"], satir)
        _liste(o, "BİLİNMEYEN FARK (taban kaydı yok, Pi'deki depodakinden farklı: Pi'de elle değişmiş olabilir; uygula ASLA kurmaz)",
               g["bilinmeyen"], satir, hepsi=True)
        _liste(o, "Pi'de değişmiş (ne depodaki ne son kurulan; uygula yalnız --zorla ile kurar)", g["pi_degismis"], satir, hepsi=True)
        _liste(o, "Pi'de değişmiş, korunuyor (koru denmişti: Pi'deki hâl taban, depo geride; uygula kurmaz; depodakini kurmak: "
                  "maestro-guncelle kur HEDEF)",
               g["korunan"], satir, hepsi=True)
        _liste(o, "bağ (hedef sembolik bağ; uygula düz dosyayla değiştirir, bağın gösterdiği dosyaya dokunmaz)", g["bag"], satir)
        _liste(o, "eksik (depoda var, Pi'de yok)", g["eksik"], satir)
        _liste(o, "kip/sahip (içerik aynı; yalnız 'uygula --kip' düzeltir)", g["kip"], satir)
        _liste(o, "kurulamaz (hedef klasör ya da özel dosya)", g["engel"], satir)
        _liste(o, "fazladan (haritada var, depoda yok)", h["fazladan"],
               lambda x: "%s:%s → %s%s" % (x["depo"], x["kaynak"], o.goster(x["hedef"]), "  [emin değil]" if not x["emin"] else ""))
        _liste(o, "özel katman üstte", h["ustte"], lambda x: "%s  ← %s (açık depodaki kurulmaz: %s)" % (o.goster(x["hedef"]), kaynak_goster(x),
                                                                                                 x["ustte"].split(":", 1)[1]))
        _liste(o, "yönetimden çıkan (daha önce kurulmuş, artık hiçbir haritada yok; dokunulmaz)", h["oksuz"], o.goster)
        for e in bekleyen:
            o.yaz("bekleyen yeniden başlatma: %s (çalıştırma %s, %s): diskteki dosyalar çalışan süreçten yeni; tamamlamak için: "
                  "maestro-guncelle yeniden-baslat (ya da sonraki uygula)"
                  % (", ".join(e["birimler"]) or "daemon-reload", e.get("calistirma") or "geri alma", e.get("zaman") or "?"))
        if h["gecici"]:
            o.yaz("artık geçici dosya: %d (*%s; uygula temizler)" % (len(h["gecici"]), GECICI_EK))
        if hata:
            hata_yaz(o, hata)
        kurulacak = g["farkli"] + g["bag"] + g["eksik"]
        n_emin = sum(1 for x in kurulacak if not x["emin"])
        parca = ["%d aynı" % g["ayni"]] + ["%d %s" % (len(g[d]), ad) for d, ad in (
            ("farkli", "farklı"), ("bilinmeyen", "bilinmeyen fark"), ("pi_degismis", "Pi'de değişmiş"), ("korunan", "Pi'de değişmiş, korunuyor"),
            ("bag", "bağ"), ("eksik", "eksik"), ("kip", "kip/sahip"), ("engel", "kurulamaz")) if g[d]]
        o.yaz("toplam %d dosya: %s%s" % (len(h["ogeler"]), ", ".join(parca),
                                         (" (%d emin değil: uygula --hepsi olmadan kurulmaz)" % n_emin) if n_emin else ""))
        if g["bilinmeyen"] or g["pi_degismis"]:
            o.yaz("Karar dosya dosya: önce 'maestro-guncelle fark HEDEF' (içerik farkı), sonra 'maestro-guncelle kur HEDEF' "
                  "(depodakini kurar, Pi'deki yedeklenir) ya da 'maestro-guncelle koru HEDEF' (Pi'dekini korur, taban sayar).")
        o.yaz("Pi depoyla aynı." if not fark_var else "Kurmak için: maestro-guncelle uygula (önce bu listeyi okuyun)")
    if s.bildir:
        _bildir_fark(o, durum, h, g, bekleyen, hata, fark_var)
    if hata:
        return HATA
    return FARK_VAR if fark_var else TAMAM


def _adla_sec(o, ogeler, adlar):
    """Adı AÇIKÇA verilen öğeler (kalıp yok): Pi'deki tam yol, ~/ yolu, depo yolu ya da depo:yol. Bulunmayan ad: hata."""
    sec, yok = [], []
    for ad in adlar:
        if _glob_mu(ad) or "[" in ad:
            raise GuncelleHatasi("kalıp kullanılamaz (%s): dosya adını açıkça yazın" % ad)
        n = (o.ev + ad[1:]) if ad.startswith("~/") else ad
        n = posixpath.normpath(n) if n.startswith("/") else n
        bul = [x for x in ogeler if n in (x["hedef"], x["kaynak"], "%s:%s" % (x["depo"], x["kaynak"]))]
        if not bul:
            yok.append(ad)
        for x in bul:
            if x not in sec:
                sec.append(x)
    if yok:
        raise GuncelleHatasi("haritada böyle bir dosya yok: %s (hedef yolu ya da depo yolu tam yazılmalı; liste: maestro-guncelle "
                             "fark)" % ", ".join(yok))
    return sec


def incelendi(durum, x):
    i = (durum.get("incelenen") or {}).get(x["hedef"])
    return isinstance(i, dict) and i.get("pi") == x.get("simdi_ozet") and i.get("depo") == x.get("yeni_ozet")


def gizli_mi(o, x):
    """Gizli değer taşıyabilir mi: (evet/hayır, neden). Evetse içerik ne ekrana ne dosyaya yazılır."""
    n = []
    if x.get("gizli"):
        n.append("haritada gizli: true")
    if int(x["kip"], 8) & 0o004 == 0:
        n.append("haritadaki kip %s başkalarına okunur değil" % x["kip"])
    b = x.get("simdi") or {}
    if b.get("tur") == "dosya" and b.get("kip") is not None and b["kip"] & 0o004 == 0:
        n.append("Pi'deki kip %04o başkalarına okunur değil" % b["kip"])
    if "/.claude/credentials/" in x["hedef"] or GIZLI_AD_RE.search(posixpath.basename(x["hedef"])):
        n.append("adı ya da yeri gizli değer taşıyabilir")
    return bool(n), "; ".join(n)


def _icerik(yol):
    """Düz okuma (sudo yok): bayt ya da None (yok, okunamaz)."""
    try:
        with open(yol, "rb") as f:
            return f.read()
    except OSError:
        return None


def _metin(v):
    if v is None or b"\0" in v[:8192]:
        return None
    try:
        return v.decode("utf-8")
    except UnicodeDecodeError:
        return None


def _boy_metni(v, ozet):
    if v is None:
        return "okunamadı" + (" (özet %s…)" % ozet[:12] if ozet else "")
    t = _metin(v)
    return "%d bayt, %s, özet %s…" % (len(v), ("%d satır" % len(t.splitlines())) if t is not None else "ikili",
                                       hashlib.sha256(v).hexdigest()[:12])


def fark_dosyasi(o, hedef):
    return os.path.join(o.durum_dizini, FARK_DIZINI, hedef.strip("/").replace("/", "__") + ".diff")


def fark_goster(o, x, h, durum):
    """Tek dosya için içerik farkı (birleşik biçim, --- Pi +++ depo). İncelenen özetleri kaydeder. Döner: fark var mı."""
    hedef, b = x["hedef"], x["simdi"]
    o.yaz("== %s  ← %s @ %s" % (o.goster(hedef), kaynak_goster(x), (h["commit"].get(x["depo"]) or "")[:7]))
    o.yaz("   durum: %s%s" % (DURUM_ACIKLAMA[x["durum"]], "" if x["emin"] else " [emin değil: kurmak --hepsi ister]"))
    if x["durum"] in ("ayni", "kip"):
        return x["durum"] == "kip"
    depo = _icerik(x["kaynak_fs"])
    if x["durum"] == "eksik":
        o.yaz("   Pi'de yok. depo: %s" % _boy_metni(depo, x["yeni_ozet"]))
        return True
    if x["durum"] == "engel":
        o.yaz("   Pi'deki hedef %s; kurulamaz." % b.get("tur"))
        return True
    pi_yol = bag_coz(o, o.fs(hedef), b["bag"]) if b.get("tur") == "bag" else o.fs(hedef)
    pi = _icerik(pi_yol)
    if b.get("tur") == "bag":
        o.yaz("   Pi: sembolik bağ → %s%s" % (b.get("bag"), "" if pi is not None else " (kırık ya da okunamıyor)"))
    o.yaz("   Pi:   %s" % _boy_metni(pi, x.get("simdi_ozet")))
    o.yaz("   depo: %s" % _boy_metni(depo, x["yeni_ozet"]))
    gizli, neden = gizli_mi(o, x)
    pt, dt = _metin(pi), _metin(depo)
    if pt is not None and dt is not None:
        satirlar = list(difflib.unified_diff(pt.splitlines(), dt.splitlines(), "Pi: " + o.goster(hedef), "depo: " + kaynak_goster(x),
                                             lineterm=""))
        arti = sum(1 for s in satirlar if s.startswith("+") and not s.startswith("+++"))
        eksi = sum(1 for s in satirlar if s.startswith("-") and not s.startswith("---"))
        o.yaz("   fark: +%d -%d satır (+ kurulursa depodan gelecek, - Pi'den gidecek)" % (arti, eksi))
        if gizli:
            o.yaz("   İÇERİK GÖSTERİLMEDİ ve dosyaya yazılmadı (gizli değer taşıyabilir: %s)." % neden)
        else:
            yol = fark_dosyasi(o, hedef)
            os.makedirs(os.path.dirname(yol), mode=0o700, exist_ok=True)
            _atomik_yaz(yol, "\n".join(satirlar) + "\n", 0o600)
            for s in satirlar[:EKRAN_FARK_SATIR]:
                o.yaz(s)
            if len(satirlar) > EKRAN_FARK_SATIR:
                o.yaz("… %d satır daha" % (len(satirlar) - EKRAN_FARK_SATIR))
            o.yaz("   tam fark (%d satır): %s" % (len(satirlar), o.goster(yol)))
    elif pi is not None and depo is not None:
        o.yaz("   ikili dosya: içerik farkı gösterilmez (yalnız boy ve özet).")
    durum.setdefault("incelenen", {})[hedef] = {"pi": x.get("simdi_ozet"), "depo": x["yeni_ozet"], "zaman": iso(o.simdi())}
    if x["durum"] in ("bilinmeyen", "pi_degismis", "korunan", "farkli", "bag"):
        o.yaz("   karar: maestro-guncelle kur %s   (depodakini kurar; Pi'deki ~/.yedek/guncelle altına yedeklenir)" % o.goster(hedef))
        if x["durum"] != "korunan" and x.get("simdi_ozet"):
            o.yaz("          maestro-guncelle koru %s  (Pi'dekini korur, taban sayar; uygula kurmaz)" % o.goster(hedef))
    return True


def komut_fark_icerik(o, s, durum, kayit):
    h = hazirla(o, durum, cek=False)
    secili = _adla_sec(o, h["ogeler"], s.hedefler)
    o.yaz("maestro-guncelle fark (içerik; depo ÇEKİLMEDİ, yerel kopya) · %s" % _commit_metni(h))
    farkli = [x for x in secili if fark_goster(o, x, h, durum)]
    kayit.update(commit=kisa(h["commit"]), hedefler=[x["hedef"] for x in secili], sonuc="fark_var" if farkli else "fark_yok")
    return FARK_VAR if farkli else TAMAM


def komut_koru(o, s, durum, kayit):
    """Pi'deki hâli taban sayar (korunan). Pi'de hiçbir dosyaya dokunmaz, depoyu çekmez."""
    h = hazirla(o, durum, cek=False)
    secili = _adla_sec(o, h["ogeler"], s.hedefler)
    o.yaz("maestro-guncelle koru · %s" % _commit_metni(h))
    sorun, yap = [], []
    for x in secili:
        if x["durum"] in ("ayni", "kip"):
            o.yaz("  %s: depoyla aynı; korunacak fark yok" % o.goster(x["hedef"]))
        elif x["durum"] == "korunan":
            o.yaz("  %s: zaten korunuyor" % o.goster(x["hedef"]))
        elif x["durum"] in ("eksik", "engel") or not x.get("simdi_ozet"):
            sorun.append("%s: Pi'de korunacak okunur bir dosya yok (%s)" % (o.goster(x["hedef"]), DURUM_ACIKLAMA[x["durum"]]))
        elif not incelendi(durum, x):
            sorun.append("%s: önce inceleyin: maestro-guncelle fark %s (Pi ya da depo içeriği son incelemeden beri değişti ya da hiç "
                         "incelenmedi)" % (o.goster(x["hedef"]), o.goster(x["hedef"])))
        else:
            yap.append(x)
    if sorun:
        for x in sorun:
            o.yaz("  " + x)
        raise GuncelleHatasi("hiçbir dosya korunmadı (%d sorun)" % len(sorun))
    for x in yap:
        durum.setdefault("korunan", {})[x["hedef"]] = {"ozet": x["simdi_ozet"], "depo_ozet": x["yeni_ozet"], "zaman": iso(o.simdi()),
                                                       "kaynak": kaynak_goster(x), "commit": (h["commit"].get(x["depo"]) or "")[:7],
                                                       "onceki_durum": x["durum"]}
        durum.setdefault("taban", {})[x["hedef"]] = x["simdi_ozet"]
        o.yaz("  korunuyor: %s (Pi'deki hâl taban; uygula depodakini kurmaz; fark ve günlük denetim raporlar; depodakini kurmak: "
              "maestro-guncelle kur %s)" % (o.goster(x["hedef"]), o.goster(x["hedef"])))
        if x.get("grup"):
            o.yaz("    grup %s (birlikte kurulur): bu dosya korundukça grubun depodan farklı öbür üyeleri de uygula ile kurulmaz "
                  "(grup Pi'deki hâliyle kalır)" % x["grup"])
    kayit.update(commit=kisa(h["commit"]), korunan=[x["hedef"] for x in yap], sonuc="tamam")
    return TAMAM


def komut_durum(o, s):
    """Yalnız okur: ağ yok, kilit yok, hiçbir dosya yazılmaz."""
    yol = durum_yolu(o)
    try:
        durum = durum_oku(o)
    except DurumBozuk as e:
        o.yaz("HATA: %s" % e)
        return HATA
    o.yaz("maestro-guncelle durum · %s" % (o.goster(yol) if os.path.exists(yol) else "durum dosyası yok (ilk çalıştırma)"))
    if os.path.exists(yol + ".onceki"):
        o.yaz("  bir önceki kopya: %s (%s)" % (o.goster(yol + ".onceki"), _zaman_metni(yol + ".onceki")))
    kod = TAMAM
    try:
        o.yaz("  güven: %s" % " · ".join("%s imza %s" % (ad, x["imza"]) for ad, x in o.depolar.items()))
    except GuvenHatasi as e:
        o.yaz("HATA: %s" % e)
        kod = HATA
    kc = durum.get("kurulu_commit") or {}
    o.yaz("  kurulu commit: %s" % (" · ".join("%s %s" % (k, (v or "")[:7]) for k, v in kc.items()) or "yok (henüz tam uygula yapılmadı)"))
    for s_ in imza_satirlari(durum.get("imza")):
        o.yaz("  son çekim: %s" % s_)
    for ad, x in (durum.get("gecis") or {}).items():
        if isinstance(x, dict):
            o.yaz("  depo geçişi: %s %s (%s); eski kopya %s; geri: maestro-guncelle depo-gecis %s --geri"
                  % (ad, x.get("yeni_commit"), x.get("zaman"), o.goster(str(x.get("eski"))), ad))
    hata = hata_denetle(o, durum, kaldir=False)
    if hata:
        hata_yaz(o, hata)
        kod = HATA
    bekleyen = bekleyen_oku(durum)
    for e in bekleyen:
        o.yaz("  bekleyen yeniden başlatma: %s (çalıştırma %s, %s'den beri): diskteki dosyalar çalışan süreçten yeni; tamamlamak "
              "için: maestro-guncelle yeniden-baslat" % (", ".join(e["birimler"]) or "daemon-reload", e.get("calistirma") or "geri alma",
                                                        e.get("zaman") or "?"))
    korunan = {k: v for k, v in (durum.get("korunan") or {}).items() if isinstance(v, dict)}
    if korunan:
        o.yaz("  Pi'de değişmiş, korunuyor (%d; Pi'deki hâl taban, depo geride; depodakini kurmak: maestro-guncelle kur HEDEF):"
              % len(korunan))
        for k, v in sorted(korunan.items()):
            o.yaz("    %s  ← %s (%s'den beri)" % (o.goster(k), v.get("kaynak", "?"), v.get("zaman", "?")))
    son_fark = next((c for c in reversed(durum.get("calistirmalar") or []) if isinstance(c, dict) and c.get("komut") == "fark"
                     and not c.get("hedefler") and c.get("sonuc") in ("fark_var", "fark_yok")), None)
    if son_fark:
        parca = ["%s %d" % (DURUM_ACIKLAMA[d].split(" (")[0], son_fark.get(d) or 0) for d in DURUMLAR if son_fark.get(d)]
        o.yaz("  son fark (%s): %s" % (son_fark.get("zaman"), ", ".join(parca) or "Pi depoyla aynıydı"))
    son = [c for c in durum.get("calistirmalar") or [] if isinstance(c, dict)][-5:]
    if son:
        o.yaz("  son çalıştırmalar:")
        for c in son:
            o.yaz("    %s  %-15s %-12s değişen %s%s" % (c.get("zaman"), c.get("komut"), c.get("sonuc"), c.get("degisen", 0),
                                                  ("  " + str(c.get("hata"))[:120]) if c.get("hata") else ""))
    if kod == TAMAM and (bekleyen or korunan or (son_fark and son_fark.get("sonuc") == "fark_var")):
        kod = FARK_VAR
    return kod


def _uyar(x, kaliplar, o):
    if not kaliplar:
        return True
    adaylar = (x["hedef"], o.goster(x["hedef"]), x["kaynak"], "%s:%s" % (x["depo"], x["kaynak"]))
    return any(fnmatch.fnmatchcase(a, k) for k in kaliplar for a in adaylar)


def _geri_al_sagliksiz(o, geri_alinacak, r, durum, bekle_sn):
    """Sağlıksız yeniden başlatmadan sonra: bekleyen bütün çalıştırmaların dosyaları en yeniden eskiye geri konur; yalnız dosyası
    geri konan (ve bu turda başlatılmış ya da çalışan) birimler yeniden başlatılır. Sağlıksız çıkan birimler (bozuk kodla
    çalışıyorlar; /saglik'leri boşluk için güvenilmez) BEKLEMEDEN, öbürleri panel kuralıyla (yalnız boş olduğu bilinirken).
    Yeniden başlatılan her birimin sağlığı yeniden denetlenir. Döner: (dosyalar eksiksiz geri kondu mu, hâlâ sağlıksızlar)."""
    o.yaz("Yeniden başlatmadan sonra sağlıksız: bekleyen çalıştırmalarda (%s) değiştirilen bütün dosyalar yedekten geri konuyor."
          % ", ".join(geri_alinacak))
    geri_konan, sorunlu = [], 0
    for c in geri_alinacak:
        k = kayit_oku(o, c)
        yeni, sorun = geri_koy(o, k.get("dosyalar") or [], c, o.yedek_kok() + "/" + c + "/geri-alinan", durum)
        geri_konan += yeni
        sorunlu += len(sorun)
        if not sorun:
            surum_geri_al(o, k, durum)
        k.update(geri_alindi="kismi" if sorun else "otomatik", sonuc="geri_alindi")
        kayit_yaz(o, c, k)
    durum["bekleyen"] = []
    birimler, reload = birim_kumesi(o, geri_konan)
    for b in r.get("sagliksiz_birim") or []:             # dosyası değişmese de (örn. yalnız içe aktardığı modül) bozuk çalışıyor
        if b not in birimler:
            birimler.append(b)
    daemon_reload(o, reload)
    hala = []
    for b in [x for x in birimler if not panel_mi(x)] + [x for x in birimler if panel_mi(x)]:
        if not birim_izinli(b):
            continue
        bozuk = b in (r.get("sagliksiz_birim") or [])
        if not bozuk and b not in r["baslatilan"] and etkinlik(o, b) not in CALISIYOR:
            continue
        if ic_birim_mi(o, b):
            durum["bekleyen"].append({"calistirma": None, "birimler": [birim_adi(b)], "reload": [], "zaman": iso(o.simdi())})
            o.yaz("  %s: bu komutun içinde çalıştığı birim; elle yeniden başlatın" % birim_adi(b))
            continue
        if panel_mi(b) and not bozuk:
            bos, n = panel_bosta_bekle(o, bekle_sn)
            if not bos:
                durum["bekleyen"].append({"calistirma": None, "birimler": [birim_adi(b)], "reload": [], "zaman": iso(o.simdi())})
                o.yaz("  maestro-panel boş görülmedi (%s): geri alınan dosyalarla yeniden başlatma bekliyor" % ", ".join(n))
                continue
        # Çöken yeni kod sağlık beklemesi içinde başlatma sınırına (start-limit-hit) takılmış olabilir: restart reddedilmesin diye
        # önce sınır sıfırlanır (yalnız bu, kapalı listedeki ve dosyası geri konan birim için).
        o.komut(systemctl(o, b[0], "reset-failed", b[1] if "." in b[1] else b[1] + ".service"), 30)
        kod, _, err = o.komut(systemctl(o, b[0], "restart", b[1]), 300)
        tamam, neden = saglik_bekle(o, b) if kod == 0 else (False, "yeniden başlatılamadı: " + err.strip()[-160:])
        o.yaz("  geri alındıktan sonra %s%s: %s" % (birim_adi(b), " (sağlıksızdı, beklemeden)" if bozuk else "",
                                                     "tamam" if tamam else "HÂLÂ SAĞLIKSIZ (%s)" % neden))
        if not tamam:
            hala.append((b, neden))
    o.yaz("Geri alındı: %d dosya eski hâline döndü%s." % (len(geri_konan), (", %d dosya geri KONAMADI" % sorunlu) if sorunlu else ""))
    return sorunlu == 0, hala


def _kur(o, ogeler, z, dizin, k, kayitlar, durum, degisen=None):
    """Öğeleri kurar. Hata ya da kesintide (Ctrl-C, SIGTERM, SIGHUP) bu çalıştırmada kurulanların hepsi geri konur; geri koyma
    eksik kalırsa bekleyen kaydı durur. Kesinti yeniden fırlatılır. Kurulum sırasında Pi'de değiştiği için kurulmayanlar
    degisen'e eklenir. Grup (birlikte kurulur): grubun ilk üyesi kurulmadan hemen önce grubun BU ÇALIŞTIRMADA KURULACAK bütün
    üyelerine (ogeler içindekilere; depoyla aynı olup kurulmayan üyelere bakılmaz) yeniden bakılır; biri sınıflandırmadan sonra
    değiştiyse grubun hiçbir üyesi kurulmaz (hepsi degisen'e). Bir üye kurulduktan sonra öbürü kurulamazsa
    hata: bu çalıştırma bütün olarak geri konur (grup yarım kalmaz). Döner: None ya da (hata metni, eksik_mi)."""
    try:
        bozuk, kurulan = set(), set()                    # grup adları: kurulum anında üyesi değişmiş / üyesi kurulmuş
        for x in ogeler:
            gr = x.get("grup")
            if gr and gr not in kurulan and gr not in bozuk:
                d = [y for y in ogeler if y.get("grup") == gr and not _ayni_hal(y.get("simdi"), hedef_bilgi(o, o.fs(y["hedef"])))]
                if d:
                    bozuk.add(gr)
                    o.yaz("  KURULMADI: grup %s (birlikte kurulur): %s Pi'de değişmiş (kurulum sırasında); grubun hiçbir üyesi "
                          "kurulmadı (bakmak: maestro-guncelle fark %s)" % (gr, ", ".join(o.goster(y["hedef"]) for y in d),
                                                                          " ".join(o.goster(y["hedef"]) for y in d)))
            if gr and gr in bozuk:
                if degisen is not None:
                    degisen.append(x)
                continue
            if kur_bir(o, x, z, dizin, k, kayitlar, durum):
                if gr:
                    kurulan.add(gr)
                continue
            if gr and gr in kurulan:
                raise GuncelleHatasi("grup %s yarım kaldı: %s kurulum sırasında Pi'de değişti, grubun öbür üyeleri kurulmuştu"
                                     % (gr, o.goster(x["hedef"])))
            if gr:
                bozuk.add(gr)
            if degisen is not None:
                degisen.append(x)
    except BaseException as e:
        kesinti = not isinstance(e, Exception)
        metin = kimlik_gizle(str(e) or type(e).__name__)  # ekrana, kayit.json'a ve (dönüşle) durum dosyasına maskeli
        o.yaz("%s: %s; bu çalıştırmada kurulanlar geri konuyor" % ("KESİLDİ" if kesinti else "HATA", metin))
        _, sorun = geri_koy(o, kayitlar, z, dizin + "/geri-alinan", durum, hata_yolu=True)
        daemon_reload(o, birim_kumesi(o, kayitlar)[1])
        k.update(sonuc="hata", geri_alindi="kismi" if sorun else "otomatik", hata=metin[:300])
        kayit_yaz(o, z, k)
        if not sorun:
            durum["bekleyen"] = [b for b in bekleyen_oku(durum) if b.get("calistirma") != z]
        durum_kaydet(o, durum)
        if kesinti:
            raise
        return metin, bool(sorun)
    return None


def komut_kip(o, s, h, kayit):
    kipler = [x for x in h["ogeler"] if x["durum"] == "kip" and _uyar(x, s.yalniz, o) and (x["emin"] or s.hepsi)]
    o.yaz("maestro-guncelle uygula --kip · %s" % _commit_metni(h))
    if not kipler:
        o.yaz("Kip/sahip düzeltilecek dosya yok.")
        kayit.update(degisen=0, sonuc="fark_yok")
        return TAMAM
    z, _ = calistirma_ac(o)
    kayitlar = []
    k = {"zaman": iso(o.simdi()), "tur": "kip", "commit": kisa(h["commit"]), "dosyalar": kayitlar, "sonuc": "suruyor"}
    kayit["calistirma"] = z
    for x in kipler:
        b = x["simdi"]
        uid, gid = o.kimlik[x["sahip"]]
        kayitlar.append(dict({"hedef": x["hedef"], "depo": x["depo"], "kaynak": x["kaynak"], "sahip": x["sahip"], "kip": x["kip"],
                              "birimler": []}, **_hal(b), yalniz_kip=True))
        kayit_yaz(o, z, k)
        kip_ayarla(o, o.fs(x["hedef"]), x["kip"], uid, gid, b)
        o.yaz("  kip/sahip: %s  %04o %s:%s → %s %s:%s" % (o.goster(x["hedef"]), b["kip"], b["uid"], b["gid"], x["kip"], uid, gid))
    k["sonuc"] = "kuruldu"
    kayit_yaz(o, z, k)
    kayit.update(degisen=len(kayitlar), sonuc="tamam")
    o.yaz("Tamam: %d dosyanın kipi/sahibi düzeltildi (yeniden başlatma yok; geri almak için: maestro-guncelle geri-al %s)." % (len(kayitlar), z))
    return TAMAM


def grup_ayikla(ogeler, kurulacak):
    """Birlikte kurulur kuralı (haritada "grup"): kurulacak bir üyesi olan grubun içeriği depodan FARKLI (aynı ve kip/sahip
    dışındaki) bütün üyeleri de bu çalıştırmada kurulacaklar arasında olmalı; değilse grubun HİÇBİR üyesi kurulmaz. Grup dışı
    dosyalar etkilenmez. Döner: (kalan kurulacaklar, {grup: (bekletilen üyeler, kurulamayan farklı üyeler)})."""
    engel = {}
    for ad in sorted({x["grup"] for x in kurulacak if x.get("grup")}):
        eksik = [x for x in ogeler if x.get("grup") == ad and x["durum"] not in ("ayni", "kip") and not any(x is y for y in kurulacak)]
        if eksik:
            engel[ad] = ([x for x in kurulacak if x.get("grup") == ad], eksik)
    return [x for x in kurulacak if not (x.get("grup") and x["grup"] in engel)], engel


def _grup_farkli(ogeler, ad):
    return [x for x in ogeler if x.get("grup") == ad and x["durum"] not in ("ayni", "kip")]


def _grup_karari(o, ogeler, ad):
    """Kararın komutları: grubun depodan farklı üyelerinin hepsi birlikte (kur), önce incelenmesi gerekenler (fark) ve Pi'dekini
    koruma (koru: grup o zaman Pi'deki hâliyle kalır)."""
    farkli = _grup_farkli(ogeler, ad)
    g = o.goster
    s = []
    incele = [x for x in farkli if x["durum"] in INCELEME_GEREK]
    if incele:
        s.append("önce inceleyin: maestro-guncelle fark %s" % " ".join(g(x["hedef"]) for x in incele))
    s.append("hepsini birlikte kurmak: maestro-guncelle kur %s%s" % (" ".join(g(x["hedef"]) for x in farkli),
                                                                       "" if all(x["emin"] for x in farkli) else " --hepsi"))
    koru = [x for x in farkli if x["durum"] in ("bilinmeyen", "pi_degismis") and x.get("simdi_ozet")]
    if koru:
        s.append("ya da Pi'dekini korumak: maestro-guncelle koru %s (grubun öbür üyeleri de kurulmaz; grup Pi'deki hâliyle kalır)"
                 % " ".join(g(x["hedef"]) for x in koru))
    return s


def _grup_engel_yaz(o, ogeler, engel, s):
    """uygula: grubu bekletilen dosyalar, nedenleri ve kullanıcının kararı."""
    for ad, (bekletilen, eksik) in sorted(engel.items()):
        o.yaz("atlandı: grup %s KURULMADI (birlikte kurulur: bir üyesi kurulacaksa depodan farklı bütün üyeleri aynı çalıştırmada "
              "kurulabilmeli; değilse hiçbiri kurulmaz)" % ad)
        for x in bekletilen:
            o.yaz("  bekletildi: %s (%s)" % (o.goster(x["hedef"]), DURUM_ACIKLAMA[x["durum"]].split(" (")[0]))
        for x in eksik:
            d = x["durum"]
            if not _uyar(x, s.yalniz, o):
                neden = "--yalniz kalıbının dışında"
            elif d in ("bilinmeyen", "korunan", "engel"):
                neden = DURUM_ACIKLAMA[d].split(" (")[0] + ("; uygula kurmaz" if d != "engel" else "; hedef klasör ya da özel dosya")
            elif not x["emin"] and not s.hepsi:
                neden = "emin değil; --hepsi olmadan kurulmaz"
            elif d == "pi_degismis" and not s.zorla:
                neden = "Pi'de değişmiş; uygula yalnız --zorla ile kurar"
            else:
                neden = DURUM_ACIKLAMA[d].split(" (")[0]
            o.yaz("  bu çalıştırmada kurulamıyor: %s (%s)" % (o.goster(x["hedef"]), neden))
        for satir in _grup_karari(o, ogeler, ad):
            o.yaz("  karar: " + satir)


def _kur_secimi(o, s, h, durum):
    """kur HEDEF...: adı açıkça verilenler; her biri kurulabilir değilse hiçbiri kurulmaz. Grup (birlikte kurulur): adı verilen bir
    üyenin grubunda depodan farklı olup adı verilmeyen üye varsa reddedilir. Döner: kurulacak öğeler, adların değil haritanın
    sırasıyla (uygula'daki gibi; ör. github-ekip.mjs maestro-kimlikli'den önce)."""
    secili = _adla_sec(o, h["ogeler"], s.hedefler)
    secili = [x for x in h["ogeler"] if any(x is y for y in secili)]
    sorun, kurulacak = [], []
    for x in secili:
        d, g = x["durum"], o.goster(x["hedef"])
        if d == "ayni":
            o.yaz("  %s: depoyla aynı; kurulacak bir şey yok" % g)
        elif d == "kip":
            o.yaz("  %s: içerik aynı, yalnız kip/sahip farklı (düzeltmek: maestro-guncelle uygula --kip --yalniz %s)" % (g, g))
        elif d == "engel":
            sorun.append("%s: kurulamaz (hedef %s)" % (g, x["simdi"].get("tur")))
        elif not x["emin"] and not s.hepsi:
            sorun.append("%s: haritada emin:false; kurmak için --hepsi ekleyin" % g)
        elif d in INCELEME_GEREK and not incelendi(durum, x):
            sorun.append("%s: %s; önce inceleyin: maestro-guncelle fark %s (Pi ya da depo içeriği son incelemeden beri değiştiyse "
                         "yeniden)" % (g, DURUM_ACIKLAMA[d], g))
        else:
            kurulacak.append(x)
    for ad, (_, eksik) in sorted(grup_ayikla(h["ogeler"], kurulacak)[1].items()):
        adsiz = [x for x in eksik if not any(x is y for y in secili)]      # adı verilip kurulamayanlar yukarıda sorun
        if adsiz:
            sorun.append("grup %s (birlikte kurulur): depodan farklı şu üyeleri de adlandırılmalı: %s; %s"
                         % (ad, ", ".join("%s (%s)" % (o.goster(x["hedef"]), DURUM_ACIKLAMA[x["durum"]].split(" (")[0]) for x in adsiz),
                            "; ".join(_grup_karari(o, h["ogeler"], ad))))
    if sorun:
        for x in sorun:
            o.yaz("  " + x)
        raise GuncelleHatasi("hiçbir dosya kurulmadı (%d sorun; ya hepsi ya hiçbiri)" % len(sorun))
    return kurulacak


def _yeniden_secimi(o, s, h, durum, statik_kok):
    """yeniden-baslat: bekleyen panel yeniden başlatmasıyla birlikte kurulacak static/ dosyaları (ertelenmişlerdi). Depo, bekleyen
    çalıştırmadan sonra çekildiyse panel eski static/ ile başlatılmaz: hata (uygula kullanılır)."""
    if not any(panel_mi(b) for b in bekleyen_birimler(durum)):
        return []
    aday = [x for x in h["ogeler"] if x["hedef"].startswith(statik_kok) and x["durum"] in ("farkli", "eksik", "bag")
            and (x["emin"] or s.hepsi)]
    if not aday:
        return []
    z = next((e.get("calistirma") for e in reversed(bekleyen_oku(durum))
              if e.get("calistirma") and any(panel_mi(birim_ayir(u)) for u in e["birimler"])), None)
    once = ((kayit_oku(o, z).get("commit") or {}).get(ACIK_DEPO) if z else None) or ""
    simdi = kisa(h["commit"]).get(ACIK_DEPO) or ""
    if not once or once[:7] != simdi[:7]:
        raise GuncelleHatasi("maestro-panel yeniden başlatma bekliyor, ama depo o çalıştırmadan (%s) sonra değişti (%s → %s): panel "
                             "uyumsuz static/ dosyalarıyla başlatılmasın diye bu komut bir şey yapmadı. Yeni dosyaları kurup yeniden "
                             "başlatmak için: maestro-guncelle uygula" % (z or "?", once[:7] or "?", simdi[:7] or "?"))
    return aday


def _fark_goruldu_mu(o, s, h, durum):
    """İmza denetimi kapalı depoda uygula, sahibinin son "fark"ta gördüğü commit'i kurar: çekilen uç ondan farklıysa durur. --commit SHA
    bilerek geçer. Hiç fark kaydı yoksa (ilk kurulum) ve imzası zorunlu depoda (etiket atılırken görüldü) sorulmaz."""
    son = next((c for c in reversed(durum.get("calistirmalar") or []) if isinstance(c, dict) and c.get("komut") == "fark"
                and not c.get("hedefler") and c.get("sonuc") in ("fark_var", "fark_yok") and isinstance(c.get("commit"), dict)), None)
    if son is None:
        return
    yeni = []
    for ad, commit in h["commit"].items():
        if o.depolar[ad]["imza"] == "zorunlu" or son["commit"].get(ad) == commit[:7] or any(commit.startswith(c) for c in s.commit):
            continue
        yeni.append((ad, son["commit"].get(ad) or "görülmedi", commit[:7]))
    if yeni:
        raise GuncelleHatasi("depo son 'fark'tan beri değişti (%s): hiçbir şey kurulmadı. Önce: maestro-guncelle fark (listeyi okuyun), sonra "
                             "uygula. Bilerek kurmak: maestro-guncelle uygula %s"
                             % (", ".join("%s %s → %s" % x for x in yeni), " ".join("--commit " + x[2] for x in yeni)))


def _ayar_denetimi(o, h):
    """Kurmadan önce yeni sürümün "ayar.py dogrula" komutu depodan koşar (Pi'nin bugünkü ayarına bakar, hiçbir şey yazmaz): zorunlu bir ayar
    eksikse (çıkış 5) hiçbir şey kurulmaz. Dosya bu depoda yoksa denetim yoktur; başka bir hata uyarıdır, kurulumu durdurmaz. Bilerek
    geçmek: kur HEDEF."""
    x = next((x for x in h["ogeler"] if x["depo"] == ACIK_DEPO and x["kaynak"] == AYAR_KAYNAK), None)
    if x is None:
        return
    kod, cikti, err = o.komut([sys.executable or "python3", "-I", x["kaynak_fs"], "dogrula"], 60)
    metin = (cikti + err).strip()
    if kod == AYAR_EKSIK:
        raise GuncelleHatasi("yeni sürümün istediği ayar eksik; hiçbir şey kurulmadı. Önce ayarı yazın, sonra yeniden uygula:\n%s" % metin[-1500:])
    if kod != 0:
        o.yaz("UYARI: yeni sürümün ayar denetimi çalışmadı (çıkış %s): %s" % (kod, metin[-300:] or "çıktı yok"))


def komut_uygula(o, s, durum, kayit, kip="uygula"):
    """kip: uygula (depoyu çeker; yalnız güvenle kurulabilenleri kurar) | kur (adı verilenler; depoyu çekmez) | yeniden (yalnız
    bekleyen yeniden başlatmalar ve onlarla ertelenen static/ dosyaları; depoyu çekmez)."""
    acik_hata = hata_denetle(o, durum)
    if acik_hata:
        hata_yaz(o, acik_hata)
        o.yaz("UYARI: HATA durumu açık; komut yine de sürüyor.")
    h = hazirla(o, durum, cek=(kip == "uygula"))
    kayit["commit"] = kisa(h["commit"])
    if kip == "uygula" and not s.kip:
        _fark_goruldu_mu(o, s, h, durum)
    gecici_temizle(o, h["gecici"])
    if kip == "uygula" and s.kip:
        return komut_kip(o, s, h, kayit)
    satir = _oge_satiri(o)
    statik_kok = o.ev + "/maestro-panel/static/"
    bekleyen = bekleyen_oku(durum)
    atlanan, pi_atlanan, bilinmeyen, korunan, engel, grup_atlanan, grup_karar = [], [], [], [], [], [], []
    if kip == "kur":
        o.yaz("maestro-guncelle kur (depo çekilmedi, yerel kopya) · %s" % _commit_metni(h))
        kurulacak = _kur_secimi(o, s, h, durum)
    elif kip == "yeniden":
        o.yaz("maestro-guncelle yeniden-baslat (depo çekilmedi) · %s" % _commit_metni(h))
        if not bekleyen:
            o.yaz("Bekleyen yeniden başlatma yok.")
            kayit.update(degisen=0, sonuc="fark_yok")
            return TAMAM
        kurulacak = _yeniden_secimi(o, s, h, durum, statik_kok)
    else:
        o.yaz("maestro-guncelle uygula · %s" % _commit_metni(h))
        for s_ in imza_satirlari(h["imza"]):
            o.yaz(s_)
        secili = [x for x in h["ogeler"] if _uyar(x, s.yalniz, o)]
        engel = [x for x in secili if x["durum"] == "engel"]
        bilinmeyen = [x for x in secili if x["durum"] == "bilinmeyen"]
        korunan = [x for x in secili if x["durum"] == "korunan"]
        aday = [x for x in secili if x["durum"] in KURULACAK]
        atlanan = [x for x in aday if not x["emin"] and not s.hepsi]
        pi_atlanan = [x for x in aday if x["durum"] == "pi_degismis" and not s.zorla and x not in atlanan]
        kurulacak = [x for x in aday if x not in atlanan and x not in pi_atlanan]
        kurulacak, grup_engel = grup_ayikla(h["ogeler"], kurulacak)
        grup_atlanan = [x for b, _ in grup_engel.values() for x in b]
        # Grubu yalnız "koru" denmiş üyeler tutuyorsa sahibin kararıdır (grup Pi'deki hâliyle kalır): korunan gibi sayılır
        grup_karar = [x for b, e in grup_engel.values() if any(y["durum"] != "korunan" for y in e) for x in b]
        _liste(o, "atlandı (emin değil; --hepsi ile kurulur)", atlanan, satir)
        _liste(o, "atlandı: BİLİNMEYEN FARK (taban yok, Pi'deki depodakinden farklı; hiçbir bayrakla kendiliğinden kurulmaz)",
               bilinmeyen, satir, hepsi=True)
        _liste(o, "atlandı: Pi'de değişmiş (son kurulandan sonra elle değişmiş; --zorla ile kurulur, yedeklenir)", pi_atlanan, satir,
               hepsi=True)
        _liste(o, "atlandı: Pi'de değişmiş, korunuyor (koru denmişti; depodakini kurmak: maestro-guncelle kur HEDEF)", korunan, satir,
               hepsi=True)
        _liste(o, "kurulamaz (hedef klasör ya da özel dosya)", engel, satir)
        _grup_engel_yaz(o, h["ogeler"], grup_engel, s)
        if bilinmeyen or pi_atlanan:
            o.yaz("Karar dosya dosya: maestro-guncelle fark HEDEF (içerik farkı), sonra maestro-guncelle kur HEDEF (depodakini kur) ya "
                  "da maestro-guncelle koru HEDEF (Pi'dekini koru, taban say).")
        n_kip = sum(1 for x in h["ogeler"] if x["durum"] == "kip")
        if n_kip:
            o.yaz("kip/sahip farklı: %d dosya (dokunulmadı; yalnız 'maestro-guncelle uygula --kip' düzeltir)" % n_kip)
        if h["fazladan"]:
            o.yaz("fazladan (haritada var, depoda yok): %d girdi (ayrıntı: maestro-guncelle fark)" % len(h["fazladan"]))
    ek_kod = FARK_VAR if (pi_atlanan or engel or bilinmeyen or grup_karar) else TAMAM
    if not kurulacak and not bekleyen:
        o.yaz("Kurulacak dosya yok%s." % ("" if (atlanan or pi_atlanan or engel or bilinmeyen or korunan or grup_atlanan
                                                 or kip != "uygula") else "; Pi depoyla aynı"))
        if kip == "uygula" and not (s.yalniz or atlanan or pi_atlanan or engel or bilinmeyen or grup_karar):
            durum.setdefault("kurulu_commit", {}).update(h["commit"])
            surum_yaz(o, h)
        kayit.update(degisen=0, sonuc="atlandi" if ek_kod else "fark_yok")
        return ek_kod
    planli_birimler, planli_reload = birim_kumesi(o, [{"hedef": x["hedef"], "birimler": x["yeniden"]} for x in kurulacak])
    tum_birimler = list(planli_birimler)
    for b in bekleyen_birimler(durum):
        if b not in tum_birimler:
            tum_birimler.append(b)
    reload = set(planli_reload) | {r for e in bekleyen for r in e.get("reload") or []}
    statik = [x for x in kurulacak if x["hedef"].startswith(statik_kok)] if any(panel_mi(b) for b in tum_birimler) else []
    simdi = [x for x in kurulacak if x not in statik]
    z, dizin, kayitlar, k = None, None, [], None
    degisen = []                                       # kurulum sırasında Pi'de değiştiği için kurulmayanlar
    if kurulacak and kip == "uygula":
        _ayar_denetimi(o, h)
    if kurulacak:
        bos_yer_denetle(o, kurulacak)
        z, dizin = calistirma_ac(o)
        k = {"zaman": iso(o.simdi()), "tur": "uygula", "komut": kip, "commit": kisa(h["commit"]), "dosyalar": kayitlar, "sonuc": "suruyor"}
        kayit["calistirma"] = z
        durum["bekleyen"] = bekleyen + [{"calistirma": z, "birimler": [birim_adi(b) for b in planli_birimler],
                                         "reload": sorted(planli_reload), "zaman": iso(o.simdi())}]
        durum_kaydet(o, durum)                         # yeniden başlatılacaklar dosyalar kurulmadan ÖNCE diskte
        o.yaz("kuruluyor (%d; yedek %s):" % (len(simdi), o.goster(o.ev + "/.yedek/guncelle/" + z)))
        hata = _kur(o, simdi, z, dizin, k, kayitlar, durum, degisen)
        if hata:
            kayit.update(degisen=0, sonuc="hata", hata=hata[0][:300], geri_alindi="kismi" if hata[1] else "otomatik")
            return HATA
        if statik:
            o.yaz("  static/ dosyaları (%d) maestro-panel yeniden başlatılırken birlikte kurulacak" % len(statik))
        k["sonuc"] = "kuruldu"
        kayit_yaz(o, z, k)
        durum_kaydet(o, durum)
        sistem_zamanlayici_notu(o, kayitlar)
    statik_kurulan = []

    def panel_oncesi():
        for x in statik:
            if any(x is y for y in degisen):                 # Pi'de değiştiği görüldü: bekleyen static/'ten çıktı, denenmez
                continue
            if kur_bir(o, x, z, dizin, k, kayitlar, durum):
                statik_kurulan.append(x)
            else:
                degisen.append(x)
        k["sonuc"] = "kuruldu"
        kayit_yaz(o, z, k)
        durum_kaydet(o, durum)

    def panel_geri():
        """static/ kuruldu ama panel yeniden başlatılmadan hemen önce meşgul göründü: static/ geri çekilir (panel her istekte
        diskten okur; eski panel süreci yeni static/ dosyalarını sunmasın). Kurulmadan önceki hâline döner (Pi'de yokken eklenen
        dosya geri-alinan/ altına taşınır, silinmez); kayıttan da çıkar (geri-al ona dokunmaz). Panel yine boş görülünce yeniden
        kurulur. Kurulduktan sonra Pi'de değişen (özeti kurduğumuz değil) dosya geri ÇEKİLMEZ: düzenleme yerinde kalır, bekleyen
        static/'ten çıkar, degisen'e girer (taban kurulan özet: sonraki fark "Pi'de değişmiş" der). Bir dosya geri konamazsa
        GuncelleHatasi (kayıt değişmez; birimleri_isle sağlıksız sayar, çalıştırma geri alınır)."""
        for x in list(statik_kurulan):
            b = hedef_bilgi(o, o.fs(x["hedef"]))
            if b["tur"] != "dosya" or b.get("ozet") != x["yeni_ozet"]:
                statik_kurulan[:] = [y for y in statik_kurulan if y is not x]
                degisen.append(x)
                o.yaz("  geri çekilmedi: Pi'de değişmiş (kurulduktan sonra): %s (Pi'deki düzenleme yerinde; depodaki kendiliğinden "
                      "kurulmaz; bakmak: maestro-guncelle fark %s)" % (o.goster(x["hedef"]), o.goster(x["hedef"])))
        if not statik_kurulan:
            return
        hedefler = {x["hedef"] for x in statik_kurulan}
        geri = [x for x in kayitlar if x["hedef"] in hedefler]
        _, sorun = geri_koy(o, geri, z, dizin + "/geri-alinan", durum, hata_yolu=True)
        if sorun:
            raise GuncelleHatasi("%d dosya geri konamadı (yukarıda)" % len(sorun))
        kayitlar[:] = [x for x in kayitlar if x["hedef"] not in hedefler]
        o.yaz("  static/ dosyaları (%d) geri çekildi: maestro-panel ile birlikte bekliyor (eski panel süreci yeni static/ "
              "dosyalarını sunmasın)" % len(statik_kurulan))
        del statik_kurulan[:]
        kayit_yaz(o, z, k)
        durum_kaydet(o, durum)

    r = birimleri_isle(o, tum_birimler, reload, panel_bekle_sn(s.panel_bekle), panel_oncesi if statik else None,
                       panel_geri if statik else None)
    if z:
        n = yedek_sinirla(o, [x["hedef"] for x in kayitlar if x["onceden_vardi"]])
        if n:
            o.yaz("  %d eski yedek ~/.yedek/guncelle/eski/ altına taşındı (silinmedi)" % n)
    kayit["degisen"] = len(kayitlar)
    if r["sagliksiz"]:
        geri = [e["calistirma"] for e in reversed(bekleyen_oku(durum)) if e.get("calistirma")]
        tam, hala = _geri_al_sagliksiz(o, geri, r, durum, panel_bekle_sn(s.panel_bekle))
        kayit.update(sonuc="geri_alindi", geri_alinan=geri, geri_alindi="otomatik" if tam else "kismi")
        if hala:
            hata_isaretle(o, durum, [b for b, _ in hala], [(birim_adi(b), n) for b, n in hala], z or (geri[0] if geri else None),
                          "geri_alma_sonrasi_sagliksiz")
            kayit["sonuc"] = "hata_sagliksiz"
            o.yaz("HATA: dosyalar geri kondu ve yeniden başlatıldı ama hâlâ sağlıksız: %s." % ", ".join(birim_adi(b) for b, _ in hala))
            hata_yaz(o, durum["hata"])
            return HATA
        return SAGLIKSIZ if tam else HATA
    bekleyen_guncelle(durum, set(r["bekleyen"]))
    # Geri alınan çalıştırma buraya gelmez. Karar bekleyen (atlanan, Pi'de değişmiş...) dosya kaldıysa kurulum tam değildir: iki kayıt da
    # son tam kurulumda kalır. "koru" denmiş dosya sahibin kararıdır, eksik sayılmaz (yukarıdaki "kurulacak yok" yoluyla aynı kural).
    if z and kip == "uygula" and not (s.yalniz or atlanan or pi_atlanan or engel or bilinmeyen or grup_karar or degisen):
        k["onceki_surum"] = kr.json_oku(surum_yolu(o), {}) or None
        k["onceki_commit"] = dict(durum.get("kurulu_commit") or {})
        kayit_yaz(o, z, k)                               # önce eskiler diske: arada kesilirse geri-al yine eski kaydı bulur
        surum_yaz(o, h)
        durum.setdefault("kurulu_commit", {}).update(h["commit"])
        durum_kaydet(o, durum)
    kendi_notu(o, kayitlar)
    if degisen:
        o.yaz("UYARI: %d dosya KURULMADI: Pi'de değişmiş (kurulum sırasında)%s: %s. Karar: maestro-guncelle fark HEDEF, sonra kur "
              "ya da koru." % (len(degisen), " ya da grubunun bir üyesi değişmiş" if any(x.get("grup") for x in degisen) else "",
                               ", ".join(o.goster(x["hedef"]) for x in degisen)))
        ek_kod = ek_kod or FARK_VAR
    eksik_kalan = atlanan + pi_atlanan + bilinmeyen + korunan + degisen + grup_atlanan
    for b in r["baslatilan"]:
        ayni_birim = [x for x in eksik_kalan if b in [birim_ayir(u) for u in x["yeniden"]]]
        if ayni_birim:
            o.yaz("UYARI: %s yeni dosyalarla yeniden başlatıldı ama aynı birimin şu dosyaları kurulmadı (karar bekliyor): %s"
                  % (birim_adi(b), ", ".join(o.goster(x["hedef"]) for x in ayni_birim)))
    if r["bekleyen"]:
        o.yaz("Dosyalar kuruldu, yeniden başlatma BEKLİYOR: %s (diskteki dosyalar çalışan süreçten yeni). Tamamlamak için: "
              "maestro-guncelle yeniden-baslat (ya da sonraki uygula; uygun anda elle: %s); durum: maestro-guncelle durum."
              % (", ".join(birim_adi(b) for b in r["bekleyen"]),
                 "; ".join(" ".join(systemctl(o, b[0], "restart", b[1])) for b in r["bekleyen"])))
        bekleyen_statik = [x for x in statik if not any(x is y for y in degisen)]   # Pi'de değişenler yukarıda ayrıca
        if bekleyen_statik and not statik_kurulan:
            # yeniden-baslat yalnız farklı/eksik/bağ static/'i kurar (_yeniden_secimi); kur ya da --zorla ile seçilmişleri kurmaz
            kendi = [x for x in bekleyen_statik if x["durum"] in ("farkli", "eksik", "bag")]
            secilmis = [x for x in bekleyen_statik if not any(x is y for y in kendi)]
            if kendi:
                o.yaz("static/ dosyaları (%d) KURULMADI: maestro-panel ile birlikte bekliyor (eski panel süreci eski static/'i sunar)."
                      % len(kendi))
            if secilmis:
                o.yaz("static/ dosyaları (%d) KURULMADI ve yeniden-baslat bunları KURMAZ (kur ya da --zorla ile seçilmişti): %s. "
                      "Yineleyin: maestro-guncelle fark %s, sonra maestro-guncelle kur %s"
                      % (len(secilmis), ", ".join(o.goster(x["hedef"]) for x in secilmis),
                         " ".join(o.goster(x["hedef"]) for x in secilmis), " ".join(o.goster(x["hedef"]) for x in secilmis)))
        kayit["sonuc"] = "bekliyor"
        return BEKLIYOR
    o.yaz("Tamam: %d dosya kuruldu%s." % (len(kayitlar), ("; yeniden başlatılan: " + ", ".join(birim_adi(b) for b in r["baslatilan"]))
                                          if r["baslatilan"] else ""))
    kayit["sonuc"] = "atlandi" if ek_kod else "tamam"
    return ek_kod


def komut_kur(o, s, durum, kayit):
    return komut_uygula(o, s, durum, kayit, "kur")


def komut_yeniden(o, s, durum, kayit):
    return komut_uygula(o, s, durum, kayit, "yeniden")


def ilk_kurulum_mu(o, k, durum):
    """Kayıt programı ilk kez kuran çalıştırmanın mı: ondan önce kurulu commit yoktu ve paneli yokken koydu. Öncesi kayıttaki
    onceki_commit'tir; alan yoksa (yarım kalan kurulum, eski güncelleyici) şimdiki kurulu commit'e bakılır: varsa ilk kurulum denmez."""
    onceki = k["onceki_commit"] if isinstance(k.get("onceki_commit"), dict) else durum.get("kurulu_commit")
    return not onceki and any(r.get("hedef") == o.ev + "/maestro-panel/panel.py" and r.get("onceden_vardi") is False for r in k["dosyalar"])


def komut_geri_al(o, s, durum, kayit):
    acik_hata = hata_denetle(o, durum)
    if acik_hata:
        hata_yaz(o, acik_hata)
    hepsi = calistirmalar(o)
    if s.zaman:
        if s.zaman not in hepsi:
            raise GuncelleHatasi("böyle bir çalıştırma yok: %s (~/.yedek/guncelle altında)" % s.zaman)
        hedef = s.zaman
    else:
        adaylar = [c for c in hepsi if (lambda k: k.get("tur") in ("uygula", "kip") and k.get("dosyalar") and not k.get("geri_alindi"))(kayit_oku(o, c))]
        if not adaylar:
            raise GuncelleHatasi("geri alınacak uygulama yok")
        hedef = adaylar[-1]
    k = kayit_oku(o, hedef)
    if not k.get("dosyalar"):
        raise GuncelleHatasi("%s çalıştırmasında geri konacak dosya yok" % hedef)
    if not s.zaman and ilk_kurulum_mu(o, k, durum):
        raise GuncelleHatasi("geri alınacak son çalıştırma ilk kurulumun kendisi (%s): daha eski bir sürüm yok, geri almak programı kaldırır. "
                             "Hiçbir dosyaya dokunulmadı. Yeni sürüm: maestro-guncelle uygula. Programı kaldırmak istiyorsanız zamanı verin: "
                             "maestro-guncelle geri-al %s" % (hedef, hedef))
    gecici_temizle(o, [o.fs(r["hedef"]) + GECICI_EK for r in k["dosyalar"]])
    birimler, reload = birim_kumesi(o, k["dosyalar"])
    z, dizin = calistirma_ac(o)
    durum["bekleyen"] = [e for e in bekleyen_oku(durum) if e.get("calistirma") != hedef] + [
        {"calistirma": z, "birimler": [birim_adi(b) for b in birimler], "reload": sorted(reload), "zaman": iso(o.simdi())}]
    durum_kaydet(o, durum)
    o.yaz("maestro-guncelle geri-al %s (%d dosya; şimdiki hâlleri %s altına yedeklenir)" % (hedef, len(k["dosyalar"]), o.goster(o.ev + "/.yedek/guncelle/" + z)))
    yeni, sorun = geri_koy(o, k["dosyalar"], hedef, dizin, durum)
    for r in yeni:
        o.yaz("  ↺ %s" % o.goster(r["hedef"]))
    kayit_yaz(o, z, {"zaman": iso(o.simdi()), "tur": "geri-al", "geri_alinan": hedef, "dosyalar": yeni, "sonuc": "kuruldu" if not sorun else "eksik"})
    k["geri_alindi"] = z
    kayit_yaz(o, hedef, k)
    if not sorun:
        surum_geri_al(o, k, durum)
    kayit.update(calistirma=z, geri_alinan=hedef, degisen=len(yeni))
    yedek_sinirla(o, [r["hedef"] for r in yeni if r.get("onceden_vardi")])
    r = birimleri_isle(o, birimler, reload, panel_bekle_sn(s.panel_bekle))
    kendi_notu(o, yeni)
    if r["sagliksiz"]:
        durum["bekleyen"] = [e for e in bekleyen_oku(durum) if e.get("calistirma") != z]
        hata_isaretle(o, durum, r["sagliksiz_birim"] or [], r["sagliksiz"], z, "geri_al_sonrasi_sagliksiz")
        o.yaz("HATA: geri almadan sonra sağlıksız: %s. Kendiliğinden başka bir şey yapılmadı (geri almanın kendisini geri almak: "
              "maestro-guncelle geri-al %s)." % (", ".join(ad for ad, _ in r["sagliksiz"]), z))
        hata_yaz(o, durum["hata"])
        kayit["sonuc"] = "hata_sagliksiz"
        return HATA
    bekleyen_guncelle(durum, set(r["bekleyen"]))
    if sorun:                                          # her durumda yazılır; bekleyen yeniden başlatma da varsa çıkış yine 2
        o.yaz("EKSİK: %d dosya geri konamadı." % len(sorun))
    if r["bekleyen"]:
        o.yaz("%s, yeniden başlatma BEKLİYOR: %s (tamamlamak: maestro-guncelle yeniden-baslat)."
              % ("Geri konabilen dosyalar geri kondu" if sorun else "Dosyalar geri kondu", ", ".join(birim_adi(b) for b in r["bekleyen"])))
    if sorun:
        kayit["sonuc"] = "eksik"
        return HATA
    if r["bekleyen"]:
        kayit["sonuc"] = "bekliyor"
        return BEKLIYOR
    o.yaz("Tamam: %s geri alındı." % hedef)
    kayit["sonuc"] = "tamam"
    return TAMAM


def _klasor_degistir(simdiki, kenara, yeni):
    """simdiki → kenara, yeni → simdiki (iki yeniden adlandırma, aynı dosya sistemi). İkincisi olmazsa ya da araya sinyal girerse ilki
    geri alınır: asıl kopya yerinde kalır."""
    try:
        os.rename(simdiki, kenara)
        os.rename(yeni, simdiki)
    except BaseException:
        if not os.path.lexists(simdiki) and os.path.lexists(kenara):
            os.rename(kenara, simdiki)
        raise


def _gecis_geri(o, ad, durum, kayit):
    """depo-gecis --geri: kenara alınan eski yerel kopya yerine konur, yenisi aynı yedek klasörüne taşınır. Kurulu dosyalara ve
    taban / korunan / kurulu commit kayıtlarına dokunmaz; güven dosyasını istemez."""
    g = (durum.get("gecis") or {}).get(ad)
    if not isinstance(g, dict):
        raise GuncelleHatasi("%s için geri alınacak depo geçişi yok" % ad)
    eski = g.get("eski")
    kok = o.ev + GECIS_DIZINI + "/"
    if not isinstance(eski, str) or posixpath.normpath(eski) != eski or not eski.startswith(kok) or posixpath.basename(eski) != ad \
            or not os.path.isdir(os.path.join(o.fs(eski), ".git")):
        raise GuncelleHatasi("%s geçişinin eski kopyası yerinde değil (%s); dokunulmadı" % (ad, eski))
    yol, kenara = o.depo_yolu(ad), _bos_yol(o.fs(eski) + YENI_EK)
    if not os.path.isdir(yol):
        raise GuncelleHatasi("%s yok; dokunulmadı" % o.goster(o.ev + "/depolar/" + ad))
    try:
        _klasor_degistir(yol, kenara, o.fs(eski))
    except OSError as e:
        raise GuncelleHatasi("yerel kopya değiştirilemedi (%s); dokunulmadı" % e)
    durum["gecis"].pop(ad)
    kayit.update(depo=ad, sonuc="tamam")
    o.yaz("Tamam: ~/depolar/%s eski kopyasına döndü (commit %s); yeni kopya kenarda: %s. Kurulu dosyalara dokunulmadı. İmza yine zorunluysa "
          "ve adres değiştiyse güven dosyasını da eski adrese döndürün." % (ad, _bas(o, yol)[:7], o.goster(kenara[len(o.kok):])))
    return TAMAM


def komut_depo_gecis(o, s, durum, kayit):
    """Yerel kopyayı güven dosyasındaki depoya geçirir (yeni başlangıçlı depo, sığ kopya, değişmiş adres ya da elle bozulmuş kopya).
    Yeni kopya yanda hazırlanır ve plan bir durum KOPYASIYLA denenir; asıl kopya en sonda, tek adımda değişir. Kurulu dosyalar, taban,
    korunan ve kurulu commit değişmez, birim başlatılmaz."""
    ad = s.depo
    if not DEPO_ADI_RE.fullmatch(ad):
        raise GuncelleHatasi("depo adı geçersiz: %s" % ad)
    if s.geri:
        return _gecis_geri(o, ad, durum, kayit)
    if ad not in o.depolar:
        raise GuncelleHatasi("%s güven dosyasında tanımlı değil (tanımlı: %s)" % (ad, ", ".join(o.depolar)))
    if hata_denetle(o, durum):
        raise GuncelleHatasi("HATA durumu açık (maestro-guncelle durum); depo geçişi yapılmadı")
    if bekleyen_oku(durum):
        raise GuncelleHatasi("bekleyen yeniden başlatma var; önce: maestro-guncelle yeniden-baslat. Depo geçişi yapılmadı")
    yol = o.depo_yolu(ad)
    if not os.path.isdir(os.path.join(yol, ".git")):
        raise GuncelleHatasi("%s yerel kopyası yok; geçiş gerekmez, ilk çekim: maestro-guncelle fark" % ad)
    eski_commit = _bas(o, yol)
    o.yaz("maestro-guncelle depo-gecis %s · yeni kopya hazırlanıyor (~/depolar/%s)" % (ad, ad + YENI_EK))
    yeni, commit, girdiler = yeni_kopya(o, ad)
    kopyalar = {}
    for d in o.depolar:                                  # öteki deponun yerel kopyası: aynı hedef çakışması ve yönetimden çıkanlar için
        if d == ad:
            kopyalar[d] = (yeni, commit, girdiler)
            continue
        try:
            y, c, _, _, gr = depo_cek(o, d, cek=False)
            kopyalar[d] = (y, c, gr)
        except GuncelleHatasi as e:
            o.yaz("Not: %s deposu bu denetime katılmadı (%s)" % (d, str(e)[:200]))
    h = plan_hazirla(o, kopyalar, copy.deepcopy(durum))
    engel = [x for x in h["ogeler"] if x["durum"] == "engel"]
    if engel:
        _liste(o, "kurulamaz (hedef klasör ya da özel dosya)", engel, _oge_satiri(o))
        raise GuncelleHatasi("yeni kopyada kurulamayacak %d dosya var; geçiş yapılmadı, eski kopya yerinde" % len(engel))
    for satir in imza_satirlari({ad: o.imza_bilgisi[ad]}):
        o.yaz(satir)
    say = {d: sum(1 for x in h["ogeler"] if x["durum"] == d) for d in ("ayni",) + DURUMLAR}
    o.yaz("yeni kopyayla Pi: %s" % ", ".join("%d %s" % (n, DURUM_ACIKLAMA[d].split(" (")[0]) for d, n in say.items() if n))
    if len(kopyalar) == len(o.depolar):
        _liste(o, "yönetimden çıkan (artık hiçbir haritada yok; dokunulmaz)", h["oksuz"], o.goster)
    eski = _gecis_klasoru(o) + "/" + ad
    gecis = durum.setdefault("gecis", {})
    onceki = gecis.get(ad)
    gecis[ad] = {"zaman": iso(o.simdi()), "eski": eski, "eski_commit": eski_commit[:7], "yeni_commit": commit[:7]}
    durum_kaydet(o, durum)                             # kayıt taşımadan ÖNCE diskte: arada elektrik kesilse de eski kopyanın yeri bilinir
    try:
        _klasor_degistir(yol, o.fs(eski), yeni)
    except BaseException as e:
        if not os.path.isdir(o.fs(eski)):              # değişim olmadı (ya da geri alındı); sinyal değişimden sonra geldiyse kayıt kalır
            gecis.pop(ad)
            if onceki:
                gecis[ad] = onceki
        if isinstance(e, OSError):
            raise GuncelleHatasi("yerel kopya değiştirilemedi (%s); eski kopya yerinde" % e)
        raise
    kayit.update(commit={ad: commit[:7]}, depo=ad, sonuc="tamam")
    o.yaz("Tamam: ~/depolar/%s %s → %s. Kurulu hiçbir dosya değişmedi, hiçbir birim başlatılmadı. Eski kopya: %s (geri: maestro-guncelle "
          "depo-gecis %s --geri). Sonraki adım: maestro-guncelle fark" % (ad, eski_commit[:7], commit[:7], o.goster(eski), ad))
    return TAMAM


KOMUTLAR = {"fark": komut_fark, "uygula": komut_uygula, "kur": komut_kur, "koru": komut_koru, "yeniden-baslat": komut_yeniden,
            "geri-al": komut_geri_al, "depo-gecis": komut_depo_gecis}


def _arguman(argv):
    a = argparse.ArgumentParser(prog="maestro-guncelle", description="Maestro kodunu GitHub'dan çekip Pi'ye kurar (ayrıntı: guncelle.py başı).")
    alt = a.add_subparsers(dest="komut", required=True)
    f = alt.add_parser("fark", help="depo ile Pi'yi karşılaştırır (Pi'de hiçbir dosyayı değiştirmez); HEDEF verilirse içerik farkı")
    f.add_argument("hedefler", nargs="*", metavar="HEDEF", help="içerik farkı gösterilecek dosyalar (depo çekilmez)")
    f.add_argument("--json", action="store_true")
    f.add_argument("--bildir", action="store_true", help="fark kümesi değiştiyse sahibine tek bildirim")
    u = alt.add_parser("uygula", help="güvenle kurulabilen farkları kurar (yedekleyerek); bilinmeyen farka dokunmaz")
    u.add_argument("--yalniz", action="append", default=[], metavar="KALIP", help="yalnız hedefi ya da kaynağı kalıba uyanlar")
    u.add_argument("--hepsi", action="store_true", help="emin:false girdileri de kurar")
    u.add_argument("--zorla", action="store_true", help="son kurulandan sonra Pi'de değişmiş dosyaları da kurar (yedekler; bilinmeyen "
                                                       "fark ve korunanlar yine kurulmaz)")
    u.add_argument("--kip", action="store_true", help="yalnız kip/sahip farklarını düzeltir (chmod/chown)")
    u.add_argument("--commit", action="append", default=[], metavar="SHA", help="imzası kapalı depoda: son fark'ta görülmemiş bu commit'i "
                                                                               "bilerek kurar (en az 7 hane; depo başına bir kez)")
    u.add_argument("--panel-bekle", type=float, metavar="DK", help="panel boş görülmezse en çok kaç dk beklenir (varsayılan 30)")
    k = alt.add_parser("kur", help="adı verilen dosyalarda depodakini kurar (bilinmeyen/Pi'de değişmiş: önce 'fark HEDEF')")
    k.add_argument("hedefler", nargs="+", metavar="HEDEF")
    k.add_argument("--hepsi", action="store_true", help="emin:false girdiyi de kurar")
    k.add_argument("--panel-bekle", type=float, metavar="DK")
    r = alt.add_parser("koru", help="adı verilen dosyalarda Pi'dekini korur ve taban sayar (Pi'de hiçbir dosyaya dokunmaz)")
    r.add_argument("hedefler", nargs="+", metavar="HEDEF")
    y = alt.add_parser("yeniden-baslat", help="bekleyen yeniden başlatmaları tamamlar (depo çekilmez)")
    y.add_argument("--hepsi", action="store_true", help=argparse.SUPPRESS)
    y.add_argument("--panel-bekle", type=float, metavar="DK")
    g = alt.add_parser("geri-al", help="son (ya da verilen) uygulamayı yedekten geri koyar")
    g.add_argument("zaman", nargs="?", help="çalıştırma zaman damgası (~/.yedek/guncelle altındaki klasör adı)")
    g.add_argument("--panel-bekle", type=float, metavar="DK")
    d = alt.add_parser("depo-gecis", help="yerel kopyayı yeni başlangıçlı depoya geçirir (kurulu hiçbir dosyaya dokunmaz)")
    d.add_argument("depo", metavar="DEPO")
    d.add_argument("--geri", action="store_true", help="geçişte kenara alınan eski kopyayı geri koyar")
    alt.add_parser("durum", help="durum dosyasını okur: bekleyen, HATA, korunan, son çalıştırmalar (yalnız okur; ağ yok)")
    s = a.parse_args(argv)
    if s.komut == "fark" and s.hedefler and (s.json or s.bildir):
        a.error("fark HEDEF ile --json ya da --bildir kullanılmaz")
    if any(not re.fullmatch(r"[0-9a-f]{7,40}", c) for c in getattr(s, "commit", [])):
        a.error("--commit 7-40 haneli commit özeti ister")
    for ad, deger in (("yalniz", []), ("hepsi", False), ("zorla", False), ("kip", False), ("panel_bekle", None), ("hedefler", []),
                      ("commit", [])):
        if not hasattr(s, ad):
            setattr(s, ad, deger)
    return s


def iz_yaz():
    """Beklenmeyen hatanın izi (zincirli istisnalar dahil) stderr'e; adresteki kimlik (://kullanıcı:parola@, ://belirteç@) maskeli
    (zamanlayıcının günlüğüne de gider). Yalnız except bloğunun içinden çağrılır."""
    sys.stderr.write(kimlik_gizle(traceback.format_exc()))


def ortami_sabitle():
    """Gerçek çalıştırma: git'in davranışını ve hangi programın çalışacağını çağıranın ortamı belirlemesin. GIT_* (GIT_DIR, GIT_SSH,
    GIT_CONFIG_* ...) temizlenir, genel ve sistem git ayarı kapatılır, PATH sabittir."""
    for ad in [a for a in os.environ if a.upper().startswith("GIT_")]:
        del os.environ[ad]
    os.environ.update(GIT_TERMINAL_PROMPT="0", GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_NOSYSTEM="1", GIT_ATTR_NOSYSTEM="1", PATH=SABIT_YOL)


def _ana(argv, ortam):
    s = _arguman(argv)
    if ortam is None and os.name == "posix":
        ortami_sabitle()
    o = ortam or Ortam()
    if not o.kok and hasattr(os, "geteuid") and os.geteuid() == 0:
        o.yaz("root olarak değil, ubden kullanıcısıyla çalıştırın (sudo yalnız root hedefleri için kendiliğinden istenir).")
        return HATA
    o.onceki_alindi, o.durum_saglam = False, False
    if s.komut == "durum":
        return komut_durum(o, s)                       # kilit yok, yazma yok
    eski = sinyalleri_kur()
    try:
        with Kilit(os.path.join(o.durum_dizini, "guncelle.kilit")):
            try:
                durum = durum_oku(o)
            except DurumBozuk as e:
                o.yaz("HATA: %s" % e)
                return HATA
            kayit = {"zaman": iso(o.simdi()), "komut": s.komut, "commit": {}, "degisen": 0, "sonuc": None}
            try:
                kod = KOMUTLAR[s.komut](o, s, durum, kayit)
            except GuncelleHatasi as e:
                o.yaz("HATA: %s" % kimlik_gizle(e))
                kayit.update(sonuc="hata", hata=kimlik_gizle(e)[:300])
                kod = HATA
            except Exception as e:                     # beklenmeyen: 2 (1 "fark var" demektir)
                iz_yaz()
                o.yaz("HATA (beklenmeyen): %s: %s" % (type(e).__name__, kimlik_gizle(e)))
                kayit.update(sonuc="hata", hata=kimlik_gizle("%s: %s" % (type(e).__name__, e))[:300])
                kod = HATA
            except (KeyboardInterrupt, Kesildi) as e:  # Ctrl-C, SIGTERM, SIGHUP
                no = e.sinyal if isinstance(e, Kesildi) else signal.SIGINT
                o.yaz("KESİLDİ (%s): yarım kalan yeniden başlatmalar durum dosyasında; tamamlamak: maestro-guncelle yeniden-baslat."
                      % (e if isinstance(e, Kesildi) else type(e).__name__))
                kayit.update(sonuc="kesildi", hata=type(e).__name__)
                kod = 128 + no
            finally:
                kayit_ekle(o, durum, kayit)            # yazılamazsa dışarıdaki yakalayıcı: 2
            return kod
    except Suruyor as e:
        o.yaz("maestro-guncelle sürüyor (başka bir çalıştırma kilidi tutuyor: %s); bu çalıştırma bir şey yapmadan çıktı." % e)
        return SURUYOR
    finally:
        sinyalleri_geri(eski)


def ana(argv=None, ortam=None):
    """Her beklenmeyen hata sıfır olmayan çıkıştır (2): durum dosyası yazılamazsa, kilit açılamazsa, ortam kurulamazsa da.
    Zamanlayıcı birimi 1'i (fark var) ve 75'i (sürüyor) başarı sayar; 2 birimi failed yapar."""
    try:
        return _ana(argv, ortam)
    except SystemExit:
        raise
    except KeyboardInterrupt:
        return 128 + signal.SIGINT
    except Kesildi as e:
        return 128 + e.sinyal
    except BaseException as e:                         # noqa: B902
        try:
            iz_yaz()
            sys.stderr.write(kimlik_gizle("HATA (beklenmeyen, çıkış 2): %s: %s\n" % (type(e).__name__, e)))
        except BaseException:                          # noqa: B902
            pass
        return HATA


if __name__ == "__main__":
    sys.exit(ana())
