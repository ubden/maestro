"""Ses etiketleri (ElevenLabs audio tags): SENSEI'nin sesi duyguyu [laughs], [whisper] gibi
etiketlerle verir. Etiket SESE gider (panelin TTS'i), EKRANA yazılmaz. Panel SENSEI'ye zaten etiketsiz metin yollar (delta,
ses parçasının `soz` alanı); bu modül emniyettir: ekrana giden her metin (yüz komutu, son olaylar, sensei-soyle altyazısı)
buradan geçer.

İzin listesi Maestro panelindeki `sese_hazirla.SES_ETIKETLERI`'nin kopyasıdır (SENSEI Maestro deposunu içe aktarmaz);
testler/test_ses_etiketi.py iki depo yan yanaysa listelerin eşitliğini denetler. Kaynak:
elevenlabs.io/blog/elevenlabs-audio-tags-list. Burada kod bloğu ayrımı yoktur (SENSEI ekranında kod gösterilmez); yalnız
izin listesindeki tam etiket silinir, listede olmayan köşeli parantez ([foo], dizi[0]) olduğu gibi kalır.
"""

import re

SES_ETIKETLERI = frozenset((
    # duygu (Eleven v4 duygu tablosu) ve sayfanın doğal dil örnekleri
    "excited", "playful", "amazed", "powerful", "proud", "optimistic", "startled", "mad", "aggressive", "bitter",
    "critical", "repelled", "anxious", "stressed", "scared", "threatened", "vulnerable", "confused", "busy", "tired",
    "bored", "distant", "despair", "let down", "peaceful", "content", "curious", "thoughtful", "trusting",
    "jittery", "intrigued", "smug", "puzzled", "disgusted", "frazzled", "hopeful", "nervous", "triumphant",
    "mischievous", "fearful", "tense", "cautious", "hurried", "impatient",
    # söyleyiş, ses düzeyi, tempo, aksan
    "whispers", "whispering", "whisper", "shouts", "softly", "quietly", "low", "threatening", "hushed",
    "barely audible", "booming", "disbelief", "slowly", "rushed", "drawn out", "snappy", "speedy", "speeding up",
    "british accent", "french accent", "australian accent", "irish accent", "pirate voice",
    # tepki, duraksama, ses efekti
    "pause", "long pause", "short pause", "slightly pause", "laughs", "sighs", "gasps", "clears throat", "crying",
    "starts crying", "gulp", "thunder rumbling", "footsteps", "door creaking", "clapping", "owl hooting",
    "twig snapping", "many footsteps", "zipper opening", "dog barking",
))

_ETIKET_RE = re.compile(r"(?<![\w\]\[!\\])\[([^\[\]\n`]{1,80})\](?![(\[:])")
_ISARET = ""


def ses_etiketi_mi(ic):
    p = [" ".join(x.split()).lower() for x in str(ic).split(",")]
    return 1 <= len(p) <= 3 and all(x in SES_ETIKETLERI for x in p)


def etiketsiz(metin):
    """Ekrana gidecek metinden izin listesindeki ses etiketlerini çıkarır; boşluğu toparlar. Etiket yoksa metin aynen döner."""
    if not isinstance(metin, str) or "[" not in metin:
        return metin
    s = _ETIKET_RE.sub(lambda e: _ISARET if ses_etiketi_mi(e.group(1)) else e.group(0), metin)
    if _ISARET not in s:
        return metin
    s = re.sub(r"^([ \t]*)(?:%s[ \t]*)+" % _ISARET, r"\1", s, flags=re.M)
    s = re.sub(r"[ \t]*(?:%s[ \t]*)+(?=[.,!?…;:)\]}”’»]|$)" % _ISARET, "", s, flags=re.M)
    return re.sub(r"[ \t]*(?:%s[ \t]*)+" % _ISARET, lambda m: " " if re.search(r"[ \t]", m.group(0)) else "", s)
