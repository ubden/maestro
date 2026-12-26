# Konsolda zamanlı posta onayı

## Hedef

Bir postayı onayladığınız anda onun ne zaman gideceğini, iş saat diliminde tarih ve saat seçerek belirleyebilirsiniz. Saat seçmezseniz onay hemen uygulanır.

## Nasıl çalışır

- Onaylar penceresi bekleyen kartları, zamanlanmış kartları ve teslim sürecindeki kartları ayrı gösterir. Saat seçimi yalnız zamanlamanın açık olduğunu bildiren bekleyen posta kartında görünür.
- Tarayıcı seçilen yerel dakikayı, kart sürümünü ve `zamanla` kararını panelin sahip doğrulamasından geçirir. Ortak bunu saatli onaya çevirir. İptal aynı kapıdan `zaman_iptal` olarak geçer.
- `zamanla` ayrı bir karar adıdır. Saat alanı düz `onayla` kararına eklenseydi, alanı tanımayan bir Ortak sürümü postayı hemen gönderirdi; ayrı adı tanımayan sürüm ise reddeder.

## Sınırlar ve sınama

- Geçmişte kalan saati ve yaz saati geçişindeki çift ya da eksik dakikayı Ortak denetler. Tarayıcının saat dilimi isteğe etki etmez.
- Teslim ile iptal yarışının sonucunu Ortak belirler. Panel her karardan sonra listeyi yeniden okur.
- Arayüz sınaması zamanlamanın açık ve kapalı görünümünü, seçilen dakikayı, planın gösterimini ve iptali kapsar. Panel vekilinin sınamaları, saatli karar reddedilince yeniden gönderim yapılmadığını denetler.
