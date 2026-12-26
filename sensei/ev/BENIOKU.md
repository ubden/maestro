# SENSEI'nin yanında Home Assistant

İsteğe bağlıdır. SENSEI'nin ekranından, sesinden ve Maestro ajanından ayrı bir Docker kapsayıcısıdır; `kur.sh` ve
`guncelle.sh` ona dokunmaz. Adresler örnektir.

| Konu | Değer |
|---|---|
| Yerel adres | `http://192.0.2.10:8123` |
| Dış adres (isterseniz) | `https://ev.example.com`; tünel ve önünde kimlik denetimi |
| Cihazdaki yer | `/opt/homeassistant/compose.yml` ve `.env`, ayar ve veri `/opt/homeassistant/config/` |
| Docker | Debian paketleri: `docker.io`, `docker-cli`, `docker-compose` |
| Ağ | Ana makine ağı (cihaz bulma mDNS / SSDP ister) |

## Kurulum

Sıra önemlidir: hesap açılmadan ve giriş koruması kurulmadan dış adres verilmez. Hesabı açılmamış bir kurulumda ilk gelen kişi
yönetici olur.

```sh
sudo mkdir -p /opt/homeassistant/config/themes
sudo cp ev/compose.yml /opt/homeassistant/
sudo cp ev/configuration.yaml /opt/homeassistant/config/                          # adresleri ve saat dilimini düzeltin
sudo touch /opt/homeassistant/config/{automations,scripts,scenes}.yaml             # yoksa ayar doğrulanmaz
printf 'HA_SURUM=%s\nTZ=%s\n' 2026.12.3 Europe/Istanbul | sudo tee /opt/homeassistant/.env
cd /opt/homeassistant && sudo docker compose up -d
```

1. **Hesap:** yerel adresten açın, yönetici hesabını hemen oluşturun, iki adımlı doğrulamayı açın.
2. **IP engeli ve güvenilen vekil:** Ayarlar → Sistem → Ağ → HTTP sunucusu ekranında dört değeri verin (aşağıda).
3. **Kimlik denetimi:** tünelin önüne yalnız sizin geçebildiğiniz bir kural koyun (ör. Cloudflare Access).
4. **Tünel:** en son tünel kuralını ve DNS kaydını ekleyin.

Kaldırırken sıra terstir: önce tünel kuralı ya da DNS kaydı, sonra kimlik denetimi. Aksi hâlde giriş ekranı internete açılır.

## Ağ ayarı

| Değer | Olması gereken |
|---|---|
| `use_x_forwarded_for` | açık |
| `trusted_proxies` | `127.0.0.1`, `::1` (tünel aynı cihazda) |
| `ip_ban_enabled` | açık |
| `login_attempts_threshold` | 10 |

Güvenilen vekil verilmezse dış adres 400 döner. Home Assistant 2026.12 bu ayarı YAML'dan değil `config/.storage/http` deposundan
okur. Değişiklik arayüzden yapılır ve **5 dakika içinde onaylanmazsa kendiliğinden geri alınır**. Vekil denetimi:

```sh
curl -s -o /dev/null -w "%{http_code}\n" -H "X-Forwarded-For: 203.0.113.5" http://127.0.0.1:8123/    # 200 ya da 302 beklenir
```

## Kurallar

- Parola ve erişim belirteci bu klasöre yazılmaz; parola yöneticinizde durur.
- `/opt/homeassistant/config/.storage` ve veritabanı depoya alınmaz (kimlik bilgisi içerir).
- Hafıza kartını korumak için kayıt 7 gün tutulur, 30 saniyede bir yazılır (`recorder`).

## Komutlar

```sh
sudo docker ps
sudo docker logs --tail 100 homeassistant
sudo docker exec homeassistant python -m homeassistant --script check_config -c /config   # ayarı doğrula
cd /opt/homeassistant && sudo docker compose restart homeassistant                # configuration.yaml değişince
cd /opt/homeassistant && sudo docker compose up -d                                # compose.yml ya da .env değişince
cd /opt/homeassistant && sudo docker compose pull && sudo docker compose up -d    # güncelleme: önce yedek, sonra HA_SURUM
cd /opt/homeassistant && sudo docker compose down                                 # kaldırma; veri klasörde kalır
```

## Bilinenler

- Raspberry Pi OS çekirdeğinde bellek denetimi (memory cgroup) kapalıysa `docker stats` belleği 0 gösterir, `mem_limit` uygulanmaz.
- Açılışta sıcaklık bir dakika kadar yükselir. SENSEI'nin SİSTEM sayfasında düşük gerilim görünüyorsa 27 W adaptör gerekir.
