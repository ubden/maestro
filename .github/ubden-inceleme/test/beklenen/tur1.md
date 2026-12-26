## Ubden Code Review

**Karar** ⛔ Değişiklik istendi · **Güven skoru** 2/5 — Geri alma yolu yeni imaj etiketini kullanmıyor.
**Görev** GRV-7 · **Head** `aaaaaaa` · **CI** ✅ yeşil

### Özet
PR dağıtım betiğine geri alma adımı ve API'ye girdi doğrulaması ekliyor. Geri alma yolu okunan etiketi kullanmadığı için hedefi karşılamıyor.

<details><summary>Dosyalar (2)</summary>

| Dosya | Değişiklik |
|---|---|
| `deploy/deploy.sh` | Sağlık denetimi ve geri alma adımı. |
| `src/api/kaydet.ts` | zod ile girdi doğrulama \| şema. |

</details>

### Akış
```mermaid
flowchart LR
  A[deploy.sh] --> B{sağlık}
  B -- hayır --> C[geri al]
```

### Bulgular
| # | Önem | Yer | Bulgu ve öneri |
|---|---|---|---|
| 1 | 🔴 Engelleyici | `deploy/deploy.sh:40-41` | **Geri alma eski etiketi okumuyor** — TAG okunuyor ama `docker compose up` ona geçirilmiyor; geri alma aynı bozuk imajı yeniden başlatır. @​ekip bilgisine. |
| 2 | 🟠 Düzeltilmeli | `src/api/kaydet.ts:5` | **Geçersiz girdi testi yok** — Yeni doğrulama için hata yolu sınanmıyor. |
| 3 | 🟠 Düzeltilmeli | `src/api/kaydet.ts:400` | **Diff dışındaki çağıran** — Çağıran taraf ZodError yakalamıyor. _(satır diff dışında; yalnız tabloda)_ |
| 4 | 🔵 Not | `src/api/kaydet.ts:2` | **Şema modül düzeyine alınabilir** — Her çağrıda yeniden kuruluyor. |

### Kontroller
- Geri alma yolu deploy.sh:38-46 okunarak doğrulandı.
- Compose dosyası değişmedi.

<sub>Ubden Code Review · inceleyen-1 · 09.12.2026 17:40 · tur 1</sub>

--- deploy/deploy.sh:40-41 RIGHT
**🔴 ENGELLEYİCİ · Dağıtım** — Geri alma eski etiketi okumuyor

TAG okunuyor ama `docker compose up` ona geçirilmiyor; geri alma aynı bozuk imajı yeniden başlatır. @​ekip bilgisine.

```suggestion
  TAG=$(cat .last-tag)
  IMAGE_TAG="$TAG" docker compose up -d
```

<details><summary>Düzeltme istemi</summary>

```text
Depo: ubden/ornek · PR #12 · dal: feat/geri-alma
Yer: deploy/deploy.sh:40-41
rollback() içinde okunan TAG değerini IMAGE_TAG olarak compose'a geçir. Kabul: bozuk imajla deploy.sh çalışınca önceki etiket ayağa kalkar. Başka dosyaya dokunma.
```
</details>
<!-- ubden-bulgu:B1 -->

--- src/api/kaydet.ts:5 RIGHT
**🟠 DÜZELTİLMELİ · Test** — Geçersiz girdi testi yok

Yeni doğrulama için hata yolu sınanmıyor.

<details><summary>Düzeltme istemi</summary>

```text
Depo: ubden/ornek · PR #12 · dal: feat/geri-alma
Yer: src/api/kaydet.ts:5
kaydet için geçersiz girdide ZodError beklenen bir test ekle; başka dosyaya dokunma.
```
</details>
<!-- ubden-bulgu:B2 -->

--- durum
<!-- ubden-durum -->
**Ubden Code Review** — 🛠️ Düzeltme bekleniyor · 1 🔴 · 2 🟠 · 1 🔵 açık
Head `aaaaaaa` · CI ✅ yeşil · tur 1 · 09.12.2026 17:40

<details><summary>Geçmiş</summary>

- 09.12.2026 17:40 · tur 1 · ⛔ Değişiklik istendi · 4 bulgu

</details>
<!-- ubden-durum-veri: {"v":1,"lastReviewedSha":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","round":1,"lastKarar":"degisiklik","lastGuven":2,"merge":{"durum":"yok","sha":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","neden":"bu turda onay verilmedi; güven 2/5; 4 açık bulgu"},"lastReviewUrl":null,"open":[{"kimlik":"B1","onem":"engelleyici","kategori":"Dağıtım","yer":"deploy/deploy.sh:40-41","baslik":"Geri alma eski etiketi okumuyor"},{"kimlik":"B2","onem":"duzeltilmeli","kategori":"Test","yer":"src/api/kaydet.ts:5","baslik":"Geçersiz girdi testi yok"},{"kimlik":"B-28d59c","onem":"duzeltilmeli","kategori":"Doğruluk","yer":"src/api/kaydet.ts:400","baslik":"Diff dışındaki çağıran"},{"kimlik":"B-886d56","onem":"not","kategori":"Bakım","yer":"src/api/kaydet.ts:2","baslik":"Şema modül düzeyine alınabilir"}],"closed":[],"ciReported":[],"history":["09.12.2026 17:40 · tur 1 · ⛔ Değişiklik istendi · 4 bulgu"]} -->
