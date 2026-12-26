"""Kalıcı zamanlayıcı, alarm ve hatırlatma (SQLite).

  ayristir.py   Türkçe süre/saat/tekrar ayrıştırma ("10 dakika", "1 saat 30 dk", "yarım saat", "07:30", "hafta içi")
  depo.py       SQLite deposu (~/.local/share/sensei/zaman.db): zamanlar + atesler (tek ateşleme kimliği, idempotent)
  yonetici.py   ZamanYoneticisi: açılışta saat eşitlenmesini bekler, kaçanları politikaya göre işler, ateşler; saat
                ileri/geri alınmasına ve saat dilimi değişimine dayanıklı (UTC saklar; alarm yerel duvar saatidir)
  __main__.py   sensei-zaman komutu (denetim soketi üzerinden ekran servisine)

Ekran servisi (sensei/uygulama.py) yöneticiyi ana döngüde adımlar; çalan zamanlayıcı yüz sayfasında uyarı perdesi
(sensei/uyari.py) olur, dokununca susar, 2 dk sonra kendiliğinden susup "kaçtı" sayılır.
"""
