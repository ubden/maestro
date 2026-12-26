"""Zamanlayıcı deposu: SQLite (~/.local/share/sensei/zaman.db; SENSEI_ZAMAN_DB ile değişir).

Tablolar:
  zamanlar  id, tur (zamanlayici|alarm|hatirlatma), etiket, sonraki_utc (epoch sn, UTC), tekrar, kacirma (atla|yakala),
            durum (bekliyor|bitti|kacti|iptal), olusturan, olusturma_utc, yerel (alarm/hatırlatma: yerel duvar saati;
            tek seferlikte "YYYY-MM-DDTSS:DD", tekrarlıda "SS:DD"), sure_sn (zamanlayıcı), son_ates_id, guncelleme_utc
  atesler   ates_id (birincil anahtar: "<id>@<planlanan_utc tam sn>"), zaman_id, planlanan_utc, ates_utc,
            sonuc (caliyor|sustu|zaman_asimi|kacti|iptal), gecikme_sn, bitis_utc

Tek ateşleme kimliği: aynı kaydın aynı planlanan anı bir kez ateşlenir (INSERT birincil anahtarda çakışırsa ateşleme
yinelenmez; ateşleme ile kaydın sonraki ana ilerlemesi aynı işlemde). Yazımlar journal_mode=WAL, synchronous=FULL
(elektrik kesilse de son işlem kaybolmasın). Yalnız ekran servisinin ana iş parçacığı yazar.
"""

import os
import sqlite3
import time
from dataclasses import dataclass

SURUM = 1
TURLER = ("zamanlayici", "alarm", "hatirlatma")
KACIRMA = ("atla", "yakala")
TEMIZLIK_SN = 30 * 86400        # biten kayıtlar ve ateşlemeler bu kadar sonra silinir


def varsayilan_yol():
    yol = os.environ.get("SENSEI_ZAMAN_DB")
    if yol:
        return yol
    kok = os.environ.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share")
    return os.path.join(kok, "sensei", "zaman.db")


@dataclass
class Kayit:
    id: int
    tur: str
    etiket: str
    sonraki_utc: float
    tekrar: str
    kacirma: str
    durum: str
    olusturan: str
    olusturma_utc: float
    yerel: str
    sure_sn: float
    son_ates_id: str
    guncelleme_utc: float

    def sozluk(self):
        return dict(self.__dict__)


_SEMA = """
CREATE TABLE IF NOT EXISTS zamanlar (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  tur TEXT NOT NULL CHECK (tur IN ('zamanlayici', 'alarm', 'hatirlatma')),
  etiket TEXT NOT NULL DEFAULT '',
  sonraki_utc REAL NOT NULL,
  tekrar TEXT NOT NULL DEFAULT 'yok',
  kacirma TEXT NOT NULL DEFAULT 'atla' CHECK (kacirma IN ('atla', 'yakala')),
  durum TEXT NOT NULL DEFAULT 'bekliyor',
  olusturan TEXT NOT NULL DEFAULT '',
  olusturma_utc REAL NOT NULL,
  yerel TEXT NOT NULL DEFAULT '',
  sure_sn REAL,
  son_ates_id TEXT NOT NULL DEFAULT '',
  guncelleme_utc REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS zamanlar_bekleyen ON zamanlar (durum, sonraki_utc);
CREATE TABLE IF NOT EXISTS atesler (
  ates_id TEXT PRIMARY KEY,
  zaman_id INTEGER NOT NULL,
  planlanan_utc REAL NOT NULL,
  ates_utc REAL NOT NULL,
  sonuc TEXT NOT NULL,
  gecikme_sn REAL NOT NULL DEFAULT 0,
  bitis_utc REAL
);
"""

_ALANLAR = ("id", "tur", "etiket", "sonraki_utc", "tekrar", "kacirma", "durum", "olusturan", "olusturma_utc", "yerel",
            "sure_sn", "son_ates_id", "guncelleme_utc")


def ates_kimligi(zaman_id, planlanan_utc):
    return f"{int(zaman_id)}@{int(round(planlanan_utc))}"


class Depo:
    def __init__(self, yol=None, saat=time.time):
        self.yol = yol or varsayilan_yol()
        self.saat = saat
        if self.yol != ":memory:":
            os.makedirs(os.path.dirname(self.yol) or ".", mode=0o700, exist_ok=True)
        self.db = sqlite3.connect(self.yol, timeout=5, isolation_level=None, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        if self.yol != ":memory:":
            self.db.execute("PRAGMA journal_mode=WAL")
            try:
                os.chmod(self.yol, 0o600)
            except OSError:
                pass
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.executescript(_SEMA)
        surum = self.db.execute("PRAGMA user_version").fetchone()[0]
        if surum < SURUM:
            self.db.execute(f"PRAGMA user_version={SURUM}")

    def kapat(self):
        try:
            self.db.close()
        except sqlite3.Error:
            pass

    # ------------------------------------------------------------ kayıtlar
    @staticmethod
    def _kayit(satir):
        d = {k: satir[k] for k in _ALANLAR}
        d["etiket"] = d["etiket"] or ""
        d["yerel"] = d["yerel"] or ""
        d["son_ates_id"] = d["son_ates_id"] or ""
        return Kayit(**d)

    def ekle(self, tur, sonraki_utc, etiket="", tekrar="yok", kacirma="atla", olusturan="", yerel="", sure_sn=None):
        if tur not in TURLER:
            raise ValueError(f"bilinmeyen tür: {tur}")
        if kacirma not in KACIRMA:
            raise ValueError(f"bilinmeyen kaçırma politikası: {kacirma}")
        simdi = self.saat()
        c = self.db.execute(
            "INSERT INTO zamanlar (tur, etiket, sonraki_utc, tekrar, kacirma, durum, olusturan, olusturma_utc, yerel,"
            " sure_sn, guncelleme_utc) VALUES (?, ?, ?, ?, ?, 'bekliyor', ?, ?, ?, ?, ?)",
            (tur, etiket, float(sonraki_utc), tekrar, kacirma, olusturan, simdi, yerel, sure_sn, simdi))
        return self.al(c.lastrowid)

    def al(self, kimlik):
        s = self.db.execute("SELECT * FROM zamanlar WHERE id = ?", (int(kimlik),)).fetchone()
        return self._kayit(s) if s else None

    def bekleyenler(self):
        return [self._kayit(s) for s in
                self.db.execute("SELECT * FROM zamanlar WHERE durum = 'bekliyor' ORDER BY sonraki_utc, id")]

    def son_kayitlar(self, n=20):
        return [self._kayit(s) for s in
                self.db.execute("SELECT * FROM zamanlar ORDER BY guncelleme_utc DESC, id DESC LIMIT ?", (int(n),))]

    def guncelle(self, kimlik, **alanlar):
        if not alanlar:
            return
        izinli = set(_ALANLAR) - {"id", "olusturma_utc"}
        bilinmeyen = set(alanlar) - izinli
        if bilinmeyen:
            raise ValueError(f"bilinmeyen alan: {sorted(bilinmeyen)}")
        alanlar["guncelleme_utc"] = self.saat()
        sutun = ", ".join(f"{k} = ?" for k in alanlar)
        self.db.execute(f"UPDATE zamanlar SET {sutun} WHERE id = ?", (*alanlar.values(), int(kimlik)))

    def iptal(self, kimlik=None):
        """Bekleyen kaydı (kimlik None: hepsini) iptal eder; iptal edilen kimlikler."""
        simdi = self.saat()
        if kimlik is None:
            ids = [r[0] for r in self.db.execute("SELECT id FROM zamanlar WHERE durum = 'bekliyor'")]
        else:
            ids = [r[0] for r in self.db.execute("SELECT id FROM zamanlar WHERE id = ? AND durum = 'bekliyor'",
                                                 (int(kimlik),))]
        for i in ids:
            self.db.execute("UPDATE zamanlar SET durum = 'iptal', guncelleme_utc = ? WHERE id = ?", (simdi, i))
        return ids

    # ------------------------------------------------------------ ateşleme (idempotent)
    def ates(self, kayit, planlanan_utc, sonuc, sonraki=None):
        """Kaydın `planlanan_utc` anını bir kez ateşler. sonraki: tekrarlıda sonraki an (kayıt bekliyor kalır), None:
        kayıt biter (durum: sonuc 'kacti' ise 'kacti', değilse 'bitti'). Döner: ates_id ya da None (bu an zaten
        ateşlenmiş: yinelenmez)."""
        ates_id = ates_kimligi(kayit.id, planlanan_utc)
        simdi = self.saat()
        try:
            self.db.execute("BEGIN IMMEDIATE")
            try:
                self.db.execute(
                    "INSERT INTO atesler (ates_id, zaman_id, planlanan_utc, ates_utc, sonuc, gecikme_sn, bitis_utc)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (ates_id, kayit.id, float(planlanan_utc), simdi, sonuc, round(max(0.0, simdi - planlanan_utc), 3),
                     None if sonuc == "caliyor" else simdi))
            except sqlite3.IntegrityError:
                self.db.execute("ROLLBACK")
                return None
            if sonraki is None:
                durum = "kacti" if sonuc == "kacti" else "bitti"
                self.db.execute("UPDATE zamanlar SET durum = ?, son_ates_id = ?, guncelleme_utc = ? WHERE id = ?",
                                (durum, ates_id, simdi, kayit.id))
            else:
                self.db.execute("UPDATE zamanlar SET sonraki_utc = ?, son_ates_id = ?, guncelleme_utc = ? WHERE id = ?",
                                (float(sonraki), ates_id, simdi, kayit.id))
            self.db.execute("COMMIT")
        except sqlite3.Error:
            try:
                self.db.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            raise
        return ates_id

    def ates_bitir(self, ates_id, sonuc):
        """Çalan ateşlemenin sonu: sustu | zaman_asimi | iptal. Tek seferlik kayıt zaman aşımında 'kacti' olur."""
        simdi = self.saat()
        s = self.db.execute("SELECT zaman_id, sonuc FROM atesler WHERE ates_id = ?", (ates_id,)).fetchone()
        if s is None or s["sonuc"] != "caliyor":
            return False
        self.db.execute("UPDATE atesler SET sonuc = ?, bitis_utc = ? WHERE ates_id = ?", (sonuc, simdi, ates_id))
        if sonuc == "zaman_asimi":
            self.db.execute("UPDATE zamanlar SET durum = 'kacti', guncelleme_utc = ? WHERE id = ? AND durum = 'bitti'"
                            " AND son_ates_id = ?", (simdi, s["zaman_id"], ates_id))
        return True

    def calanlar(self):
        """Sonucu hâlâ 'caliyor' olan ateşlemeler (servis çalarken yeniden başladıysa)."""
        return [dict(s) for s in self.db.execute("SELECT * FROM atesler WHERE sonuc = 'caliyor' ORDER BY ates_utc")]

    def ates_al(self, ates_id):
        s = self.db.execute("SELECT * FROM atesler WHERE ates_id = ?", (ates_id,)).fetchone()
        return dict(s) if s else None

    def ates_sayisi(self, zaman_id=None):
        if zaman_id is None:
            return self.db.execute("SELECT COUNT(*) FROM atesler").fetchone()[0]
        return self.db.execute("SELECT COUNT(*) FROM atesler WHERE zaman_id = ?", (int(zaman_id),)).fetchone()[0]

    def temizle(self, simdi=None):
        """Eski biten kayıtları ve ateşlemeleri siler."""
        sinir = (self.saat() if simdi is None else simdi) - TEMIZLIK_SN
        a = self.db.execute("DELETE FROM atesler WHERE ates_utc < ? AND sonuc != 'caliyor'", (sinir,)).rowcount
        z = self.db.execute("DELETE FROM zamanlar WHERE durum != 'bekliyor' AND guncelleme_utc < ?", (sinir,)).rowcount
        return z, a
