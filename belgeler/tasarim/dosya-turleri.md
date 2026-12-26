# Kütüphane: dosya türleri, görüntüleyiciler ve dönüşümler

Bu belge konsolun Kütüphane görüntüleyicileri ile dönüştürme işçisinin (worker) başvuru kaynağıdır: hangi biçim nasıl gösterilir, hangi
araç seçildi, hangisi neden elendi. Kütüphane, dosyaları ve dönüştürme işçisi Ortak servisindedir; bu depoda konsol tarafı durur.

Bugün konsolda olanlar: `pdf` (tarayıcının kendi görüntüleyicisi), `gorsel`, `video`, `ses`, `metin`, `tablo`, `agac`, `html`,
`posta`, `model3d` (glb, gltf, obj, stl) ve `kart`. `harita` ile `kitap` yalnız `kart` olarak açılır. Belgenin geri kalanı seçim
gerekçesidir; yazan her şey yapılmış değildir. "Faz" sütunu öncelik sırasıdır (bölüm 5).

## 0. Nasıl okunur, neye güvenilir

| İşaret | Anlamı |
|---|---|
| **[Ö]** | Aralık 2026'da ölçüldü ya da doğrulandı: sürüm, lisans ve tarih npm registry, PyPI, GitHub (API + `git ls-remote`) ve Docker Hub API'den; gzip boyutu jsDelivr'dan `Accept-Encoding: gzip` ile indirilen bayt sayısı |
| **[B]** | Bilgiye dayalı tahmin; ölçülmedi. Süre, RAM, imaj boyutu ve "sadakat" yorumlarının tamamı bu sınıftadır; imaj derlenip örnek dosyalarla ölçülmeden kesin sayılmamalı |
| **[?]** | Doğrulanamadı; karar vermeden önce bakılmalı (liste bölüm 7'de) |

Temel karar (her şey bundan türüyor): **tarayıcıya az sayıda "görünüm" öğret, geri kalan her biçimi sunucuda o görünümlerden birinin ikizine çevir.** Konsol 13 görünüm bilir; yüzlerce biçim bunlara iner.

| Görünüm | Ne gösterir | İstemci kütüphanesi |
|---|---|---|
| `pdf` | PDF ve PDF ikizi olan her şey (ofis, e-posta yazdır, LaTeX…) | pdf.js |
| `gorsel` | Tarayıcının çizdiği raster/SVG (`<img>`), yakınlaştırma | yok (kendi kodumuz) |
| `video` | `<video>` + VTT altyazı | yok (HLS gerekirse hls.js) |
| `ses` | `<audio>` (+ isteğe bağlı dalga biçimi) | yok |
| `metin` | Düz metin, kod, log, md (işlenmiş/kaynak) | highlight.js, marked, DOMPurify |
| `tablo` | Sayfalı JSON satırları (xlsx, csv, parquet, sqlite) | yok (var olan tablo görüntüleyici) |
| `agac` | Arşiv içeriği, JSON ağacı | yok |
| `html` | Korumalı iframe (html, mhtml ikizi, ipynb, e-posta gövdesi) | DOMPurify |
| `posta` | Başlıklar + korumalı gövde + ekler | yok (sunucu ayrıştırır) |
| `model3d` | glb/gltf/obj/stl/ply/3mf/fbx | three.js |
| `harita` | GeoJSON (kml/gpx/shp ondan türetilir) | Leaflet |
| `kitap` | epub/mobi/azw3/fb2/cbz | foliate-js |
| `kart` | Yalnız üstveri + özet + indir (sertifika, exe, font künyesi, bilinmeyen) | yok |

---

## 1. Biçim kataloğu

Sütunlar: **Yerel** = Chromium/Edge eklentisiz gösterir mi. **Birincil** = önerilen tek yol. **Yedek** = birincil olmazsa.

### 1.1 Belgeler

| Biçim | Yerel | Birincil yol | Yedek | Not |
|---|---|---|---|---|
| pdf | Masaüstünde evet (gömülü görüntüleyici); mobilde iframe içinde güvenilmez [B] | `pdf` görünümü, pdf.js 6.5.438 (her cihazda aynı davranış) | yerel `<embed>` | pdf.js'te `enableScripting:false`, `isEvalSupported:false` |
| docx, doc, odt, rtf | Hayır | LibreOffice başsız → PDF ikizi → `pdf` | docx için istemcide docx-preview 0.4.1 (anında, düşük sadakat) | Sadakat: LO ≫ docx-preview; yazı tipi eksikse kayma (bkz. 3.2) |
| pptx, ppt, odp | Hayır | LibreOffice → PDF ikizi | pptxviewjs 1.2.0 (istemci, MIT, 175 KB gz [Ö]) | İstemci pptx işleyicileri SmartArt, grafik, geçişte zayıf [B] |
| xlsx, xls, xlsb, ods | Hayır | Sunucuda python-calamine → sayfa başına JSON → `tablo` | LibreOffice → PDF ("yazdırılmış" görünüm) | Formül sonuçları dosyadaki önbellekten okunur; grafik/biçim yok. Görsel sadakat gerekirse PDF sekmesi |
| csv, tsv | Hayır (metin olarak) | Sunucuda sayfalı okuma → `tablo` (kodlama ve ayraç algılama: `;`, Windows-1254) | istemcide PapaParse 5.7.1 | Büyük dosyada yalnız ilk N satır + sayfalama |
| pages, numbers, key | Hayır | Paket içindeki `QuickLook/Preview.pdf` ya da `preview.jpg` çıkar [?] | LibreOffice (libetonyek) → PDF, düşük sadakat [B]; olmazsa indir | Yeni iWork sürümlerinde yalnız küçük jpg bulunabilir |
| epub | Hayır | `kitap` görünümü, foliate-js | - | Kitap içi betikler korumalı iframe'de kapalı |
| mobi, azw3 (DRM'siz), fb2, cbz | Hayır | foliate-js (aynı kütüphane) | indir | DRM'li kitap: yalnız indir |
| md | Hayır | `metin`: marked + DOMPurify, "kaynak/işlenmiş" düğmesi | - | mermaid/KaTeX blokları tembel yüklenir |
| txt, log | Evet | `metin` (sanallaştırılmış, Range ile parça parça) | - | >2 MB: baş/son + arama sunucuda |
| html | Evet | `html`: korumalı iframe, ayrı köken, ağ kapalı CSP | kaynak olarak `metin` | Ajan panoları betik ister: `sandbox="allow-scripts"` (same-origin YOK) |
| mhtml | Yalnız `file://`'dan [B] | Sunucuda MIME ayrıştır (stdlib `email`) → tek dosya HTML (kaynaklar `data:`) → `html` | worker Chrome → PDF | |
| eml | Hayır | Sunucuda stdlib `email` → JSON (başlık, metin, temizlenmiş HTML, ekler) → `posta` | istemcide postal-mime 4.2.1 | Uzak görseller engelli; ekler alt öğe olarak listelenir |
| msg | Hayır | Worker'da Node ile @kenjiuno/msgreader 1.29.0 → aynı JSON → `posta` | python-oxmsg 0.0.2 (MIT, olgun değil); indir | `extract-msg` GPL-3: kullanma |
| ics | Hayır | Sunucuda icalendar 7.3.3 → olay listesi JSON → `tablo`/`kart` | istemcide ical.js 2.2.1 | Tekrarlayan olaylar açılmaz, kural metni gösterilir |
| vcf | Hayır | Sunucuda vobject 0.9.12 → `kart` | istemcide vcf 2.1.2 | Fotoğraf `data:` olarak |

### 1.2 Görseller

| Biçim | Yerel | Birincil yol | Yedek | Not |
|---|---|---|---|---|
| png, jpg, webp, gif, avif, bmp, ico | Evet | `gorsel` (`<img>`), küçük resim sunucuda | - | Çok büyük görselde (>40 MP) ekran ikizi (2560 px webp) |
| svg | Evet | `gorsel`: **yalnız `<img src>` ile** (betik çalışmaz, dış kaynak yüklenmez) | kaynak olarak `metin` | Ham dosya `CSP: sandbox; default-src 'none'` + `nosniff` ile sunulur |
| heic, heif | Hayır | Sunucuda pillow-heif 1.9.0 → jpg/webp ikizi | libvips + libheif | İstemcide libheif-js 722 KB gz [Ö] + LGPL-3: önerilmez |
| tiff | Hayır | Sunucuda Pillow → png/webp ikizi (çok sayfalıysa PDF) | utif2 (2023, bakımsız) | |
| psd | Hayır | Sunucuda psd-tools 1.27.0 → png ikizi (gömülü bileşik görüntü) | istemcide ag-psd 34.2.5 (~105 KB gz [Ö]) | Katman gezme yok; yalnız birleşik görüntü |
| RAW (cr2, cr3, nef, arw, dng, raf, orf, rw2) | Hayır | Sunucuda rawpy 0.28.0: gömülü JPEG önizlemeyi çıkar; yoksa yarım çözünürlük demosaic | indir | Gömülü önizleme <1 sn; demosaic 2–6 sn [B] |
| jxl | [?] (Chrome'a geri dönüşü doğrulanmadı) | Sunucuda ikiz (Pillow eklentisi ya da libvips) | indir | Faz 3 |
| ai | Hayır | Modern .ai PDF uyumludur: PDF gibi işle (pypdfium2) | indir | PDF uyumluluğu kapalı kaydedilmişse açılmaz |
| eps, ps | Hayır | **Karar ister:** Ghostscript (AGPL) → PDF | yalnız indir | Ghostscript'siz temiz yol yok |

### 1.3 Tasarım dosyaları (gerçekçi olan)

| Biçim | Gerçek | Birincil | Yedek |
|---|---|---|---|
| Figma dışa aktarımları (png/svg/pdf) | Sıradan dosya | ilgili görünüm | - |
| .fig | Özel ikili biçim; sadık açık kaynak işleyici yok | Zip ise içindeki `thumbnail.png` → `kart` + önizleme [?] | indir |
| .sketch | Zip + JSON; `previews/preview.png` içerir [?] | önizleme png → `gorsel` + "indir" | indir |
| .xd | Zip; `preview.png`/`thumbnail.png` içerir [?]; ürün bakım modunda | önizleme → `gorsel` | indir |
| .indd, .cdr, .afdesign | Özel | `kart` | indir |

### 1.4 Ses

| Biçim | Yerel | Birincil | Not |
|---|---|---|---|
| mp3, wav, ogg/opus, m4a/aac, flac | Evet (Pi'deki Chromium'da AAC [?]) | `ses` (`<audio>`, Range) | - |
| wma, aiff, amr, ape, ac3, dts | Hayır | ffmpeg → m4a (AAC 160k) ikizi | 10 MB ses ≈ 3–8 sn [B] |
| midi | Hayır | Faz 3: fluidsynth + soundfont → ogg ikizi | Faz 1–2: `kart` (parça/süre üstverisi, mido 1.3.3) + indir. html-midi-player çevrimdışı çalışmaz (ses bankasını dış adresten çeker [B]) |

### 1.5 Video

| Biçim | Yerel | Birincil | Not |
|---|---|---|---|
| mp4 (H.264 + AAC) | Evet | `video`, Range ile doğrudan | `moov` sonda ise `-c copy -movflags +faststart` ile yeniden paketle (saniyeler) |
| webm (VP8/VP9/AV1 + Opus/Vorbis) | Evet | doğrudan | AV1 Pi'de yazılımla ağır [B] |
| mp4/mov H.265 (HEVC) | Yalnız işletim sistemi/donanım çözücüsü varsa (Chrome 107+); Linux/Pi'de genelde yok | ffmpeg → H.264 720p ikizi | Yerel oynatmaya güvenme |
| mov (H.264) | Çoğunlukla evet [B] | önce doğrudan dene (`canPlayType` + hata olayı) → olmazsa yeniden paketle | ProRes: kod dönüştür |
| mkv | Kısmen, garanti yok [B] | codec uygunsa `-c copy` ile mp4'e paketle; değilse kod dönüştür | Gömülü altyazı → vtt çıkar |
| avi, wmv, flv, mpg, 3gp, ts | Hayır | ffmpeg → H.264/AAC mp4 ikizi | |
| m3u8 (HLS) | [?] (yeni masaüstü Chrome'da yerel olabilir) | Yüklenen m3u8 dış parçalara işaret eder; ağ kapalı → `metin` olarak göster | hls.js 1.7.5 yalnız kendi ürettiğimiz HLS için (Faz 3) |
| gif (video gibi) | Evet (`<img>`) | >5 MB gif → mp4 ikizi (10–20 kat küçük) | |
| srt, vtt | vtt evet (`<track>`) | srt → vtt (ffmpeg ya da 20 satır kod) | Tek başına açılınca `metin` |
| ass/ssa | Hayır | vtt'ye çevir (stil kaybolur) | JASSUB 2.5.38 (865 KB gz wasm [Ö], LGPL karışık): Faz 3, gerekmezse hiç |

### 1.6 3B

| Biçim | Birincil | Yedek | Not |
|---|---|---|---|
| glb, gltf | `model3d`: three.js 0.187.0 + GLTFLoader (+DRACO) | `<model-viewer>` 4.4.0 | |
| obj+mtl, stl, ply, 3mf | three.js yükleyicileri (3–9 KB gz her biri [Ö]) | sunucuda trimesh/assimp → glb | obj'nin mtl ve dokuları aynı öğenin ekleri olmalı |
| fbx, dae | three.js FBXLoader / ColladaLoader | assimp → glb | Animasyon/malzeme kaybı olabilir [B] |
| usdz | three.js USDLoader (kısmi) [?] | indir | |
| step, iges | Faz 3: istemcide occt-import-js 0.0.23 (3,1 MB gz wasm [Ö], LGPL-2.1, son sürüm 2024-12) | sunucuda cadquery-ocp 8.0.1 (64 MB tekerlek [Ö]) → glb | Kullanım azsa: indir |
| blend | Faz 3: Blender 5.3 başsız → glb (ayrı "ağır" imaj) | indir | Blender GPL; ayrı süreç |
| ifc | Faz 3: web-ifc 0.0.81 (MPL-2.0, ~1,2 MB gz [Ö]) | indir | |

### 1.7 CAD / CBS

| Biçim | Birincil | Yedek | Not |
|---|---|---|---|
| dxf | Faz 3: dxf-viewer 1.0.51 (MPL-2.0, ~119 KB gz + three [Ö]) | sunucuda ezdxf 1.4.5 (MIT) → svg/pdf | |
| dwg | **Karar ister** (bölüm 6) | indir | LibreDWG GPL-3; ODA özel mülk |
| geojson | `harita`: Leaflet 1.9.4, karosuz (koyu zemin + enlem/boylam ızgarası) | `agac`/`metin` | İsteğe bağlı: Natural Earth 110m ülke sınırları gömülü (kamu malı, ~150 KB [B]) |
| kml, kmz, gpx | @tmcw/togeojson 7.1.4 → `harita` | - | kmz = zip |
| shapefile (zip: shp+dbf+prj) | shpjs 6.2.0 → `harita` | - | Tek başına .shp: `kart` |
| gpkg, tab, e00, GeoTIFF | Faz 3: GDAL (`ogr2ogr` → geojson) | indir | |

### 1.8 Arşivler

| Biçim | Birincil | Not |
|---|---|---|
| zip | Sunucuda stdlib `zipfile` ile **listeleme** (açmadan) → `agac`; tek öğe isteğe bağlı çıkarılır | Bomba ve yol kaçağı denetimleri (bölüm 4.5) |
| tar, gz, bz2, xz, zst | stdlib `tarfile` (+ `zstandard`/Python 3.14 `compression.zstd`) | |
| 7z | py7zr 1.1.4 (LGPL-2.1, saf Python) ya da libarchive | |
| rar | libarchive (kendi BSD okuyucusu; RAR4/RAR5 kısmi [B]) → olmazsa **indir** | `unrar` özgür değil (bölüm 6) |
| iso, cab, deb, rpm, apk, jar | libarchive-c 5.3 ile listeleme | apk/jar = zip |

### 1.9 Veri / kod

| Biçim | Birincil | Not |
|---|---|---|
| json, jsonl | `agac` (katlanır) + `metin` | >5 MB: yalnız metin, parça parça |
| yaml, xml, toml, ini, sql, kaynak kod | `metin` + highlight.js 11.12 | XML sunucuda ayrıştırılacaksa defusedxml |
| parquet | İstemcide hyparquet 1.35.0 (MIT, ~22 KB gz [Ö], saf ESM, Range ile yalnız gereken satır grupları) → `tablo` | Alternatif: sunucuda duckdb (24 MB) gereksiz |
| sqlite | Sunucuda stdlib `sqlite3` (salt okunur, `immutable=1`, `trusted_schema=OFF`) → tablo listesi + sayfalı satırlar → `tablo` | sql.js (359 KB gz) gerekmez |
| ipynb | İstemcide JSON → notebookjs 0.8.3 (2,4 KB gz) + marked + highlight.js + DOMPurify, korumalı iframe | nbconvert sunucuda gereksiz ağır |
| avro, orc, feather, xls-benzeri ikili veri | `kart` + indir | Faz 3 |

### 1.10 Yazı tipleri, diyagramlar, bilim, güvenlik

| Biçim | Birincil | Not |
|---|---|---|
| ttf, otf, woff, woff2 | Tarayıcının `FontFace` API'si ile örnek metin (TR + EN pangram, boyut merdiveni): **0 bayt kütüphane**; künye sunucuda fontTools 4.69.1 | Chromium yazı tipini kendi temizleyicisinden (OTS) geçirir |
| mermaid (.mmd, md içi) | İstemcide mermaid 12.4.1, tembel (1,66 MB gz [Ö]) | Pi/telefon için alternatif: worker Chrome'da SVG ikizi |
| drawio | worker Chrome + viewer-static.min.js (Apache-2.0, 1,21 MB gz [Ö]) → SVG/PNG ikizi → `gorsel` | İstemciye 1,2 MB taşımaya değmez |
| excalidraw | worker Chrome/Node'da `exportToSvg` → SVG ikizi | İstemci paketi React ister, ~0,9 MB gz [Ö] |
| plantuml | `metin` (kaynak) | İşleme JRE + Graphviz ister (~250 MB [B]); Faz 3/hiç |
| bpmn | Faz 3: bpmn-js 18.33.1 gezgin görüntüleyici (55 KB gz [Ö]) | Lisans: MIT + **bpmn.io filigranı kaldırılamaz** |
| dot (Graphviz) | Faz 3: @viz-js/viz 3.32.0 (470 KB gz [Ö]) | |
| tex | `metin` (kaynak, vurgulu) | PDF'e derleme Faz 3 (bkz. 3.9) |
| bib | `metin` | |
| pem, crt, cer, der, p7b | `kart`: sunucuda `cryptography` 51.0.1 → konu, veren, SAN, geçerlilik, parmak izi, anahtar türü/boyu | **Özel anahtar içeriği asla gösterilmez**; yalnız "özel anahtar içeriyor, şifreli/şifresiz" uyarısı |
| p12/pfx, key, jks | `kart`: yalnız tür + boyut + özet | Açmaya çalışma |
| exe, dll, msi, dmg, apk, deb, appimage, sh, bat, ps1 | `kart`: SHA-256, boyut, sihirli bayt türü, PE sürüm bilgisi (pefile 2024.8.26), imza var/yok | **Asla çalıştırılmaz**, betikler yalnız `metin` olarak okunur |

---

## 2. Görüntüleyici kısa listesi (vendor edilecek tam paketler)

Tüm boyutlar gzip, jsDelivr'dan ölçüldü [Ö]; "~" olanlar jsDelivr'ın `+esm` paketinden (bağımlılıklar hariç olabilir).

### 2.1 Faz 1 (çekirdek)

| Amaç | Paket@sürüm | Lisans | Dosya(lar) | gzip | Son sürüm | Not |
|---|---|---|---|---|---|---|
| PDF | pdfjs-dist@6.5.438 | Apache-2.0 | `build/pdf.min.mjs` + `build/pdf.worker.min.mjs` | 136 + 378 = **514 KB** | 2026-11-01 | Eski Chromium için `legacy/` (156 + 395). `cmaps/`, `standard_fonts/`, `wasm/` klasörleri de vendor edilir, gerektiğinde çekilir. Pi'de büyük PDF: sayfa başına tembel çizim, ölçek ≤1,5 |
| Markdown | marked@18.4.1 | MIT | `lib/marked.umd.min.js` (ESM de var) | 17,8 KB | 2026-12-08 | |
| HTML/SVG temizleme | dompurify@3.5.1 | MPL-2.0 OR Apache-2.0 | `dist/purify.min.js` | 12,4 KB | 2026-12-02 | |
| Kod vurgulama | @highlightjs/cdn-assets@11.11.1 (highlight.js 11.12.0'ın hazır derlemesi) | BSD-3-Clause | `es/highlight.min.js` (yaygın ~40 dil) | 42,9 KB | 2026-08 | Ek diller `es/languages/*.min.js` tek tek |
| CSV (istemci yedeği) | papaparse@5.7.1 | MIT | `papaparse.min.js` | 6,8 KB | 2026-11-11 | Birincil yol sunucu |

**Faz 1 toplam: ~594 KB gz, tamamı tembel** (pdf.js zaten varsa yeni yük ~80 KB).

### 2.2 Faz 2

| Amaç | Paket@sürüm | Lisans | gzip | Not |
|---|---|---|---|---|
| 3B çekirdek | three@0.187.0: `build/three.module.min.js` + `build/three.core.min.js` | MIT | 89 + 106 = 195 KB | 2026-10-30. Çıplak `three` içe aktarımı için import map gerekir |
| 3B yükleyiciler | `examples/jsm/loaders/`: GLTF 26,2 · FBX 27,3 · OBJ 6,3 · MTL 3,5 · STL 3,5 · PLY 5,5 · 3MF 9,2 · DRACO 5,9 (+ `draco_decoder.wasm` 88) · `controls/OrbitControls.js` 8,5 KB | MIT | ~185 KB (hepsi) | Yalnız açılan biçimin yükleyicisi çekilir. 3MF için fflate@0.8.4 (13,4 KB) |
| E-kitap | foliate-js (npm sürümü yok; `johnfactotum/foliate-js` deposundan **commit sabitlenerek** vendor edilir) | MIT | epub için ~55 KB (view, paginator, epub, epubcfi, overlayer, progress, text-walker, vendor/zip); mobi +12,5; fb2 +4 | Son itme 2026-05-01. Yerel ES modülü, derleme istemez. epub.js 0.3.93 (son sürüm 2022-02) bakımsız: kullanma |
| Harita | leaflet@1.9.4 (`dist/leaflet.js` 42,5 + css 3,5) | BSD-2-Clause | 46 KB | Son kararlı 2023-05 (2.0 alfa aşamasında [B]). MapLibre GL 6.21.0 (BSD-3) 303 + 151 = 454 KB gz: karosuz kullanımda gereksiz |
| KML/GPX | @tmcw/togeojson@7.1.4 | BSD-2-Clause | 5,4 KB | 2026-11-16 |
| Shapefile | shpjs@6.2.0 (`dist/shp.esm.min.js`) | MIT | 33,2 KB | 2025-09-30 |
| Mermaid | mermaid@12.4.1 (`dist/mermaid.min.js`, tek dosya) | MIT | **1 660 KB** | 2026-12-01. Yalnız mermaid bloğu görülünce yüklenir |
| Matematik | katex@0.19.1 (`katex.min.js` 76 + css 3,5 + woff2 yazı tipleri gerektikçe) | MIT | ~80 KB + yazı tipleri [B ~300 KB] | 2026-10-23 |
| Parquet | hyparquet@1.35.0 (`src/` doğrudan ESM) | MIT | ~22 KB | 2026-12-09, bağımlılıksız |
| Notebook | notebookjs@0.8.3 | MIT | 2,4 KB | 2024-08. Çıktı HTML'i DOMPurify'dan geçer |
| docx anında önizleme (isteğe bağlı) | docx-preview@0.4.1 + jszip@3.10.2 | Apache-2.0 / MIT OR GPL-3 (MIT seçilir) | 20,6 + 28,5 KB | PDF ikizi hazırlanırken gösterilecek hızlı taslak |
| Dalga biçimi (isteğe bağlı) | wavesurfer.js@8.1.2 | BSD-3-Clause | 15,5 KB | 2026-12-09 |

**Faz 2 toplam: ~2,36 MB gz** (1,66'sı mermaid); hiçbiri ilk yüklemeye girmez.

### 2.3 Faz 3 / yalnız istenirse

| Amaç | Paket@sürüm | Lisans | gzip | Hüküm |
|---|---|---|---|---|
| DXF | dxf-viewer@1.0.51 | MPL-2.0 | ~119 KB (+three) | Etkin (2026-11); kaynak ESM, import map ile |
| STEP/IGES | occt-import-js@0.0.23 | LGPL-2.1 | 3 089 KB wasm + 27 KB | Bakımı yavaş (2024-12). Worker'da ayrı dosya olarak çalışır |
| Çok biçimli 3B motoru | online-3d-viewer@0.18.0 | MIT | 282 KB (`o3dv.min.js`) | 18 biçim tek API; son sürüm 2025-12, depo 2026-06'dan beri sessiz. Kendi three.js görüntüleyicimiz daha hafif ve denetimli; O3DV yalnız referans |
| IFC | web-ifc@0.0.81 | MPL-2.0 | 620 KB wasm + 541 KB js | |
| HLS | hls.js@1.7.5 (`hls.light.min.js`) | Apache-2.0 | 120 KB (tam: 190) | Yalnız kendi ürettiğimiz HLS için |
| ASS altyazı | jassub@2.5.38 | LGPL-2.1+ ve diğerleri | 865 KB wasm | Değmez |
| BPMN | bpmn-js@18.33.1 | bpmn.io (MIT + filigran şartı) | 55 KB | |
| Graphviz | @viz-js/viz@3.32.0 | MIT | 470 KB | |
| SQLite istemcide | sql.js@1.17.0 / @sqlite.org/sqlite-wasm@3.55.0 | MIT / Apache-2.0 | 359 / 416 KB+ | Sunucu stdlib `sqlite3` yeterli: **alma** |
| DuckDB | @duckdb/duckdb-wasm@1.33.1-dev57 | MIT | **8 063 KB** wasm | **Değmez** |
| PSD istemcide | ag-psd@34.2.5 | MIT | ~105 KB | Sunucu ikizi yeterli |
| HEIC istemcide | libheif-js@1.23.7 | LGPL-3.0 | 722 KB | Sunucu ikizi yeterli: **alma** |
| DWG istemcide | @mlightcad/libredwg-web@0.9.10 | **GPL-3.0** | 2 028 KB wasm | Karar ister (bölüm 6) |
| Sertifika istemcide | @peculiar/x509@3.1.0 | MIT | ~18 KB | Sunucu yeterli |

### 2.4 Konu konu karşılaştırmalar

**PDF: yerel mi pdf.js mi?** pdf.js. Yerel görüntüleyici masaüstünde iyi ama telefon ve kiosk davranışı tutarsız, koyu temaya uymaz, sayfa/arama/yer imi konsolla bütünleşmez. Yerel `<embed>` yalnız pdf.js hata verirse yedek.

**Ofis: LibreOffice → PDF mi, istemci işleyicileri mi?**

| Yol | Sadakat [B] | Maliyet | Hüküm |
|---|---|---|---|
| LibreOffice 26.8 başsız → PDF | docx %90–95, pptx %80–90, xlsx yazdırma görünümü | Sunucuda +400 MB, dosya başına 3–20 sn | **Birincil** |
| docx-preview 0.4.1 | Orta: sayfalama yaklaşık, alan/SmartArt yok | 49 KB, anında | Bekleme sırasında taslak |
| mammoth 1.13.1 (BSD-2, 100 KB) | Düşük (anlamsal HTML, görünüm atılır) | | Metin çıkarmada işe yarar, görüntülemede değil |
| pptxviewjs 1.2.0 / pptx-preview 1.0.7 | Düşük–orta | 175 / 28+ KB | Yedek bile zayıf |
| ONLYOFFICE Docs CE 10.0.0 | Çok yüksek (düzenleyici) | **AGPL-3 + ek şartlar**, imaj 900 MB sıkıştırılmış [Ö], ~4 GB RAM, 20 eşzamanlı bağlantı sınırı | **Önerilmez** |
| Collabora Online (CODE) | Yüksek (LibreOffice çekirdeği) | MPL-2.0, imaj 476 MB sıkıştırılmış [Ö], ≥1 GB RAM, WOPI uçları yazmak gerekir | Şimdilik hayır. Konsolda **düzenleme** istenirse tek aday |

**Tablolar: etkileşimli ızgara**

| Kütüphane | Sürüm / tarih | Lisans | gzip | Durum |
|---|---|---|---|---|
| **Sunucu: python-calamine** → var olan tablo görüntüleyici | 0.10.0 / 2026-11-27 | MIT | 0 (istemci), 1 MB tekerlek | **Önerilen.** xls/xlsx/xlsb/ods okur, hızlı |
| SheetJS CE (`xlsx`) | 0.20.3, **yalnız cdn.sheetjs.com / git.sheetjs.com** | Apache-2.0 | tam 333 KB, mini 86 KB [Ö] | npm'deki `xlsx@0.18.5` (2022) eski ve bilinen açıkları var (CVE-2023-30533, CVE-2024-22363 [B]); alınacaksa tarball sağlayıcının kendi adresinden indirilip vendor edilir. Yalnız ayrıştırıcı, ızgara değil |
| ExcelJS | 4.4.0 / 2023-10 | MIT | 256 KB | Üç yıldır sürüm yok |
| Univer | 1.6.3 / 2026-12-05 | Apache-2.0 (çekirdek; bazı ileri özellikler ticari [B]) | çok MB, çok paket, derleme ister | Tam düzenleyici; salt görüntüleme için aşırı |
| fortune-sheet | 1.0.4 / 2025-11 | MIT | ~459 KB + React | Yavaşlamış |
| Luckysheet | 2.1.13 / 2021-01 | MIT | - | Terk edildi (yerini Univer aldı) |
| x-data-spreadsheet | 1.1.9 / 2021-05 | MIT | 42 KB + 4 KB css | Bakımsız ama küçük; kendi ızgaramız varken gereksiz |

**SVG güvenliği.** Görüntüleme: `<img src>` (tarayıcı bu bağlamda betik çalıştırmaz, dış kaynak çekmez). Satır içi gösterim gerekirse: `DOMPurify.sanitize(svg, {USE_PROFILES:{svg:true, svgFilters:true}, FORBID_TAGS:['foreignObject','script','style','a'], FORBID_ATTR:['href','xlink:href']})`. Ham dosya uç noktası her zaman `Content-Security-Policy: sandbox; default-src 'none'; style-src 'unsafe-inline'` + `X-Content-Type-Options: nosniff`. Sunucu tarafı temizleme (nh3) ikinci kat, tek başına yeterli sayılmaz.

**E-posta HTML'i.** Sunucuda nh3 0.3.8 (MIT) ile temizle (betik, form, iframe, `on*`, `javascript:` atılır; `cid:` görselleri `data:`'ya çevrilir; uzak `http(s)` görseller kaldırılıp "N uzak görsel engellendi" notu düşülür), sonra `sandbox=""` iframe + `srcdoc`.

**Arşiv: istemci mi sunucu mu?** Sunucu. Dosya S3'te; istemciye indirip açmak (zip.js 74 KB, libarchive.js 485 KB wasm) hem yavaş hem bomba denetimini tarayıcıya bırakır. Sunucu yalnız dizin okur.

**Kod: highlight.js / Shiki / CodeMirror.** highlight.js (43 KB, tek dosya, derlemesiz). Shiki 4.6.1 daha doğru renklendirir ama onig.wasm 148 KB + dil başına gramer; CodeMirror 6 (yalnız `@codemirror/view` ~65 KB, toplam 200+ KB) paketleyici ister. Salt okunur kullanımda fark edilmez.

---

## 3. Dönüşüm matrisi (sunucu, kuyruklu)

### 3.1 Kenarlar

| Kaynak | Hedefler | Araç | Tetik |
|---|---|---|---|
| docx, doc, odt, rtf | pdf · docx↔odt · txt | LibreOffice | ikiz: tembel+ısıtmalı; diğerleri istekle |
| docx | md | pandoc (Faz 2) ya da markitdown | istekle |
| pptx, ppt, odp | pdf · slayt başına png (pdf → pypdfium2) | LibreOffice | ikiz |
| xlsx, xls, ods | csv (sayfa seç) · json · pdf · xlsx | calamine (csv/json), LibreOffice (pdf, xls→xlsx) | tablo JSON: yüklemede; diğerleri istekle |
| csv, tsv | xlsx | openpyxl 3.1.5 (MIT) | istekle |
| md | html · pdf · docx | marked/Chrome (html, pdf); pandoc (docx, Faz 2) | istekle |
| html, mhtml | pdf · png (tam sayfa) | worker Chrome (ağ kapalı) | istekle |
| eml, msg | pdf · html | ayrıştır → Chrome yazdır | istekle |
| ipynb | html · pdf | kendi işleyicimiz → Chrome | istekle |
| pdf | birleştir · böl · döndür · sayfa çıkar · şifre kaldır (parola verilirse) · doğrusal (web'e uygun) | pikepdf 10.18.4 (qpdf 12.4.3) | istekle |
| pdf | sayfa → png/jpg · küçük resim · metin | pypdfium2 5.15.2 | küçük resim + metin: yüklemede |
| pdf | sıkıştır | pikepdf ile görsel yeniden örnekleme (kendi kodumuz, sınırlı) **ya da** Ghostscript `-dPDFSETTINGS=/ebook` (AGPL: karar ister) | istekle |
| taranmış pdf, görsel | aranabilir pdf (OCR tur+eng) · txt | pypdfium2 → tesseract 5.5.5 (`pdf` çıktısı) → pikepdf birleştir | yalnız istekle |
| görsel (jpg/png/webp/avif/heic/tiff/bmp) | jpg · png · webp · avif · pdf · yeniden boyutla | Pillow 13.0 + pillow-heif 1.9.0 | heic/tiff ikizi yüklemede |
| psd, RAW | png/jpg | psd-tools, rawpy | yüklemede (ucuz) |
| svg | png · pdf | worker Chrome (ya da resvg 0.51.0) | istekle |
| video (her şey) | mp4 (H.264/AAC) · webm (VP9/Opus) · gif · ses (mp3/m4a) · küçük resim · kare şeridi | ffmpeg | mp4 ikizi: ilk görüntülemede; diğerleri istekle |
| ses (her şey) | mp3 · m4a · ogg/opus · wav | ffmpeg | ikiz: ilk dinlemede |
| srt, ass | vtt | ffmpeg | videoyla birlikte |
| obj, stl, ply, 3mf, fbx, dae | glb | trimesh 5.2.3 (MIT; obj/stl/ply/3mf/glb) ; fbx/dae için assimp 6.0.6 (BSD-3) | istekle |
| blend, step | glb | Blender / cadquery-ocp (Faz 3, ayrı imaj) | istekle |
| kml, gpx, shp | geojson | istemci kütüphaneleri; sunucuda pyshp 3.1.14 / gpxpy 1.6.2 | görüntülemede |
| zip, tar, 7z | tek dosya çıkar · zip'e yeniden paketle | stdlib, py7zr | istekle |
| drawio, excalidraw, mermaid | svg · png · pdf | worker Chrome | drawio/excalidraw ikizi: ilk görüntülemede |
| epub | pdf | **yok** (Calibre gerekir) | sunma |

### 3.2 LibreOffice başsız

| Konu | Bilgi |
|---|---|
| Sürüm / lisans | 26.8.3 etiketi [Ö]; MPL-2.0 (GitHub aynası COPYING nedeniyle "GPL-3.0" gösterir; proje MPL-2.0/LGPLv3+) [B]. Dağıtım paketi sürümü taban imaja bağlıdır |
| Ayak izi | `libreoffice-writer-nogui`, `-calc-nogui`, `-impress-nogui`, `-draw-nogui` (X/GTK'siz): ~400–450 MB açık [B]. Karşılaştırma: Gotenberg'in yalnız-LibreOffice imajı 369 MB sıkıştırılmış [Ö] |
| Komut | `soffice --headless --invisible --nologo --norestore --nodefault --nolockcheck --nofirststartwizard -env:UserInstallation=file:///is/<id>/profil --convert-to pdf --outdir /is/<id>/cikti /is/<id>/girdi.docx` |
| Profil tuzağı | Aynı profil diziniyle ikinci `soffice` çağrısı çalışan örneğe devreder ve sessizce hiçbir şey üretmeden dönebilir. **Her iş kendi `UserInstallation` dizinini kullanır** (ilk oluşturma +1–2 sn). Hazır profil şablonu kopyalamak bu süreyi kısaltır |
| Eşzamanlılık | 2 CPU / 3 GB'ta en çok 2 paralel; LO işleri tek kuyruk şeridinde tutulur. Uzun yaşayan `unoserver` 3.7 (MIT) soğuk açılışı (2–5 sn) kaldırır ama güvenilmeyen girdide bellek sızdırır: kullanılacaksa N=50 işte bir yeniden başlat. Başlangıç için çağrı başına süreç yeterli |
| Makro | Profil şablonunda `registrymodifications.xcu`: `MacroSecurityLevel=3`, `DisableMacrosExecution=true`, bağlantı güncelleme kapalı (`LinkUpdateMode=0`). Ağ zaten yok |
| Yazı tipleri (Türkçe dahil) | Sorun Türkçe harf değil **ölçü uyumu**: Calibri/Cambria/Arial/Times yoksa satırlar kayar. Kur: `fonts-liberation2` (Arial/Times/Courier karşılığı), `fonts-crosextra-carlito` (Calibri), `fonts-crosextra-caladea` (Cambria), `fonts-dejavu-core`, `fonts-noto-core`, `fonts-noto-color-emoji`. ~60 MB [B]. CJK (`fonts-noto-cjk`, +90 MB) gerekmedikçe alma. **Aptos** (Office'in 2024 sonrası varsayılanı) için ölçü uyumlu özgür karşılık yok: kayma beklenir [B]. MS Core Fonts EULA'lı: karar ister |
| CSV çıktısı | LO yerine calamine kullan (belirleyici). LO gerekirse: `--convert-to 'csv:Text - txt - csv (StarCalc):59,34,76,1,,0,false,true,false,false,false,-1'` (59=`;`, 76=UTF-8, son `-1` tüm sayfalar ayrı dosya) |
| Süre / bellek [B] | Soğuk açılış 2–5 sn; 10 MB docx 5–20 sn; 10 MB xlsx 20–120 sn ve 1–2 GB RAM olabilir. Zaman aşımı 120 sn, bellek 2 GB |
| Başarısızlık biçimi | Çıkış kodu 0 ama çıktı dosyası yok: her zaman çıktının varlığını ve `%PDF-` başlığını denetle |

### 3.3 ffmpeg

| Konu | Bilgi |
|---|---|
| Sürüm | n9.1 etiketi [Ö] (dağıtımlarda 7.x–9.0 olabilir; önemli değil) |
| Lisans | Çekirdek LGPL-2.1+; `--enable-gpl` (libx264, libx265) ile **GPL**. H.264 için gerçekçi tek kodlayıcı libx264 → GPL derleme. Ayrı süreç olarak çağırmak kendi kodumuza bulaşmaz; imaj üçüncü kişiye **dağıtılırsa** GPL kaynak sunma yükümü doğar. `--enable-nonfree` (fdk-aac) içeren derleme **alınmaz** (dağıtılamaz); yerleşik `aac` kodlayıcı yeterli |
| Hangi derleme | Render worker'da zaten var: aynısı kullanılır. Yeni imajda: dağıtım paketi (çok bağımlılık çeker) yerine BtbN statik `linux64-gpl` derlemesi (betikler MIT; ~130–150 MB açık [B]) |
| Patent notu | H.264/AAC/HEVC patent havuzları: iç kullanımda fiilî risk düşük [B]; ürün olarak müşteriye sunulursa hukukî değerlendirme gerekir |
| Güvenlik | `-nostdin -protocol_whitelist file,crypto,data`; girdi olarak `.m3u8`, `.sdp`, `concat`, `.ffconcat` **reddedilir** (yerel dosya okuma/SSRF yolu); iş dizininde yalnız o işin dosyası; `-t` ve `-fs` ile çıktı sınırı |

Ön ayarlar (2 CPU'ya göre):

| Ad | Komut gövdesi |
|---|---|
| `mp4` (ikiz) | `-map 0:v:0 -map 0:a:0? -c:v libx264 -preset veryfast -crf 23 -pix_fmt yuv420p -vf "scale='min(1280,iw)':-2" -c:a aac -b:a 128k -movflags +faststart -max_muxing_queue_size 1024` |
| `mp4-paketle` | `-c copy -movflags +faststart` (codec zaten H.264/AAC ise; saniyeler) |
| `webm` | `-c:v libvpx-vp9 -crf 32 -b:v 0 -row-mt 1 -cpu-used 4 -c:a libopus -b:a 96k` |
| `ses-mp3` / `ses-m4a` / `ses-opus` | `-vn -c:a libmp3lame -q:a 2` / `-vn -c:a aac -b:a 160k` / `-vn -c:a libopus -b:a 96k` |
| `gif` | `-vf "fps=12,scale=480:-1:flags=lanczos,split[a][b];[a]palettegen[p];[b][p]paletteuse" -t 15` |
| `kucuk` | `-ss 3 -i … -frames:v 1 -vf "thumbnail,scale=480:-2" -q:v 4` |
| `serit` | `-vf "fps=1/10,scale=160:-2,tile=10x10"` (önizleme çubuğu) |
| `hls` (Faz 3) | `-c:v libx264 -preset veryfast -crf 23 -c:a aac -hls_time 6 -hls_playlist_type vod -hls_segment_type fmp4` |
| `vtt` | `-i girdi.srt cikti.vtt`; gömülü: `-map 0:s:0 cikti.vtt` |

Süre [B]: `mp4-paketle` 1–3 sn; `mp4` 720p'de 2 CPU ile kabaca 1–2 kat gerçek zaman (1 dk 1080p klip ≈ 30–60 sn); `webm` bunun 3–5 katı. HLS'e gerek yok: `faststart` mp4 + S3 Range aynı işi görür.

### 3.4 Görseller

| Araç | Sürüm | Lisans | Hüküm |
|---|---|---|---|
| Pillow | 13.0.0 | MIT-CMU | **Birincil**: küçük resim, biçim çevirme, TIFF/WebP/AVIF. `Image.MAX_IMAGE_PIXELS` + başlıktan boyut denetimi |
| pillow-heif | 1.9.0 | BSD-3 (tekerlek libheif + libde265 [LGPL] içerir, 5,5 MB) | HEIC/HEIF okuma |
| rawpy | 0.28.0 | MIT (LibRaw 0.22: LGPL-2.1/CDDL) | RAW |
| psd-tools | 1.27.0 | MIT | PSD bileşik görüntü |
| libvips | 8.19.0 (pyvips 3.2.0 MIT) | LGPL-2.1 | Hacim artarsa (Pillow'dan 3–5 kat hızlı, az bellek [B]). Hazır `pyvips-binary` derlemelerinde HEVC çözücü bulunmayabilir [?]. `VIPS_BLOCK_UNTRUSTED=1` |
| ImageMagick | 7.1.2-37 | ImageMagick (Apache benzeri) | **Alma.** Açık geçmişi ağır; alınırsa `policy.xml` ile MVG, MSL, EPHEMERAL, URL, HTTPS, PS, EPS, PDF, XPS kapatılır |
| resvg | 0.51.0 | Apache-2.0 OR MIT | SVG rasterleştirme için küçük tek ikili; Chrome varken gerekmez |
| Inkscape | - | GPL | **Alma** (ağır, yavaş açılır) |

### 3.5 PDF işlemleri

| Araç | Sürüm | Lisans | İş | Hüküm |
|---|---|---|---|---|
| pikepdf (qpdf) | 10.18.4 (12.4.3) | MPL-2.0 (Apache-2.0) | Birleştir, böl, döndür, şifre, doğrusal, yapısal sıkıştırma | **Al** |
| pypdfium2 (PDFium) | 5.15.2 | BSD-3 / Apache-2.0 | Rasterleştir, küçük resim, metin çıkar | **Al** (3,8 MB) |
| pypdf | 7.3.1 | BSD-3 | Saf Python; pikepdf'in yedeği | isteğe bağlı |
| Tesseract | 5.5.5 + `tessdata_fast` tur, eng, osd | Apache-2.0 | OCR; 300 dpi sayfa başına 1–3 sn/çekirdek [B] | **Al** (~25 MB [B]) |
| OCRmyPDF | 17.15.1 | MPL-2.0 | OCR boru hattı | **Ghostscript'i zorunlu kılar** (README [Ö]) → AGPL bağımlılığı. Yerine kendi ince boru hattımız |
| Ghostscript | - | **AGPL-3** / ticari | PS/EPS, güçlü PDF sıkıştırma, PDF/A | **Karar ister.** Değiştirilmemiş ikiliyi ayrı süreç olarak, yalnız içeride çalıştırmak yaygın yoruma göre yükümlülük doğurmaz; Artifex daha sert yorumlar. Müşteriye açılan hizmette risk büyür |
| MuPDF / PyMuPDF | 2.2 | **AGPL-3** / ticari | Hızlı işleme | **Alma** (PDFium aynı işi serbest lisansla yapar) |
| Poppler (`pdftoppm`, `pdftotext`) | - | GPL-2/3 | İşleme, metin | Ayrı süreç olarak sorun değil ama gereksiz |
| Stirling-PDF | 3.5.0 | karışık (çekirdek MIT, bazı bölümler özel [?]) | Hazır PDF araç kutusu, imaj 346 MB–1,1 GB [Ö] | **Alma** |

### 3.6 Metin çıkarma (arama ve hafıza için)

| Araç | Sürüm | Lisans | Ayak izi | Hüküm |
|---|---|---|---|---|
| Kendi ince katmanımız: pypdfium2 (pdf), calamine (tablolar), python-docx 1.2.0 / python-pptx 1.0.2 (MIT), stdlib (`email`, `html.parser`, `zipfile`) | - | serbest | <15 MB | **Birincil** |
| markitdown | 0.1.10 (2026-12-03) | MIT | ek paketlere göre değişir (pandas çekebilir [?]) | İyi ikinci seçenek; hangi "extras" neyi çektiği kurulumda ölçülmeli |
| Apache Tika | 4.3.0 | Apache-2.0 | imaj 187 MB sıkıştırılmış (tam: 602 MB) [Ö], JVM 300 MB–1 GB RAM [B] | **Alma** |

### 3.7 Gotenberg ve kendi worker'ımız

| Ölçüt | Gotenberg 9.13.0 | Kendi tek imajımız |
|---|---|---|
| Lisans | MIT | - |
| İmaj (sıkıştırılmış) [Ö] | tam 622 MB · yalnız-Chromium 451 MB · yalnız-LibreOffice 369 MB | mevcut render imajına ~+300–350 MB [B] |
| Kapsam | Chromium (html/url/md → pdf), LibreOffice (ofis → pdf), PDF birleştir/böl/üstveri/PDF-A | Bunlar + görsel, ses/video, OCR, arşiv, metin |
| Model | Eşzamanlı HTTP multipart; durumsuz; root olmayan kullanıcı; LO yaşam döngüsünü (yeniden başlatma, zaman aşımı, sıra) kendi yönetir | Kuyruk; iş başına süreç |
| Bize uyumu | İkinci bir Chromium kopyası; ffmpeg/görsel/OCR yine ayrı worker ister; yani **ek** servis olur, **yerine** geçmez | Tek korumalı alan politikası, tek kuyruk, tek imaj |
| Hüküm | **B planı:** LO yaşam döngüsü sorun çıkarırsa `gotenberg/gotenberg:9-libreoffice` (369 MB) iç ağda yan servis | **Önerilen** |

`unoconv` terk edildi; yerine `unoserver` 3.7 (MIT, 2026-06) geçti.

### 3.8 Almadıklarımız

| Araç | Neden |
|---|---|
| Calibre 9.20.0 (GPL-3, imaj 919 MB [Ö]) | E-kitap dönüşümü nadir; foliate-js okumayı çözer |
| Blender 5.3.1 (GPL, ~400 MB+ [B]) | Yalnız .blend için; Faz 3'te ayrı imaj |
| GDAL 3.13.3 (MIT; `ubuntu-small` ~135 MB sıkıştırılmış [B, eski etiket]) | Yaygın CBS biçimleri istemcide çözülüyor; Faz 3 |
| Kroki 0.37.1 (MIT, 1 084 MB [Ö]), PlantUML sunucusu (420 MB [Ö]) | Diyagram ikizleri worker Chrome ile üretilir |
| TeX Live / pandoc-latex (187 MB sıkıştırılmış [Ö]) | bkz. 3.9 |
| unrar | Özgür olmayan lisans |
| Tika, ImageMagick, MuPDF, Inkscape, Stirling-PDF, ONLYOFFICE, Collabora | Yukarıda |

### 3.9 Pandoc, LaTeX, Typst

| Araç | Sürüm | Lisans | Not |
|---|---|---|---|
| pandoc | 3.14 (2026-11-12) | **GPL-2.0+** | Ayrı ikili olarak çağırmak (alt süreç, dosya girdi/çıktı) kendi kodumuzu GPL yapmaz; imajı dağıtırsak pandoc'un kaynağını sunma yükümü doğar. `pandoc/core` imajı 61 MB sıkıştırılmış [Ö], ikili ~150–200 MB açık [B]. **Faz 2**: md↔docx, docx→md, html→docx, md→epub. `--sandbox` bayrağı zorunlu (dosya sistemi/ağ erişimini keser) |
| Tectonic | 0.17.0 (2026-07) | MIT | Paketleri **çalışırken ağdan indirir**: ağı kapalı worker'da önceden doldurulmuş paket önbelleği (yüzlerce MB) gerekir. Faz 3 |
| Typst | 0.15.1 (2026-07) | Apache-2.0 | Tek ikili (~40 MB [B]), çevrimdışı. Ajanların ürettiği belgeler için LaTeX yerine iyi; `.tex` dosyalarını derlemez |
| md/html → pdf | - | - | **Worker Chrome ile yazdır**: sıfır ek ağırlık. Birincil yol budur |

### 3.10 Önerilen tek dönüşüm imajı

Mevcut render worker imajı (başsız Chrome + ffmpeg + Node) **taban** alınır; ayrı bir imaj değil, aynı imajın genişletilmiş hâli (ya da ortak katmanlı kardeşi).

| Katman | İçerik | Eklenen boyut (açık) [B] |
|---|---|---|
| Var olan | Chrome, ffmpeg (libx264, libvpx, opus, lame ile), Node | 0 |
| LibreOffice | writer, calc, impress, draw `-nogui` | ~400–450 MB |
| Yazı tipleri | liberation2, carlito, caladea, dejavu-core, noto-core, noto-color-emoji | ~60 MB |
| Python + kütüphaneler | pypdfium2, pikepdf, pypdf, Pillow, pillow-heif, rawpy, psd-tools (+numpy), python-calamine, openpyxl, python-docx, python-pptx, nh3, defusedxml, charset-normalizer, puremagic, py7zr, libarchive-c, cryptography, pefile, fonttools, icalendar, vobject, trimesh, mido | ~180 MB |
| OCR | tesseract 5 + tessdata_fast (tur, eng, osd) | ~25 MB |
| Node paketleri | @kenjiuno/msgreader; drawio viewer; excalidraw dışa aktarımı | ~40 MB |
| **Faz 1–2 toplam eklenen** | | **~0,7–0,8 GB açık, ~300–350 MB sıkıştırılmış** |
| Faz 2 eki | pandoc 3.14 ikilisi; assimp | +~200 MB |
| İmajın tamamı | taban dahil | **~1,6–2,0 GB açık, ~650–800 MB sıkıştırılmış** |

Ortak servisin kendi imajına (≈300 MB) **hiçbir ayrıştırıcı eklenmez**; yalnız iş kuyruğa yazılır. Tek istisna: uzantı/sihirli bayt tanıma ve SHA-256 (stdlib).

---

## 4. Mimari öneri

### 4.1 Ne zaman?

| An | İşler | Bütçe |
|---|---|---|
| **Yüklemede, eşzamanlı** (Ortak içinde) | SHA-256, boyut, tür tanıma (sihirli bayt + uzantı; uyuşmazsa bayrak) | <100 ms |
| **Yüklemede, kuyruğa (yüksek öncelik, ucuz)** | Küçük resim (görsel, pdf 1. sayfa); metin çıkarma (pdf, docx, pptx, xlsx, eml, md, kod; 1 MB metin sınırı); heic/tiff/psd/RAW görsel ikizi; tablo ilk sayfası; arşiv dizini; sertifika/exe üstverisi; ses/video `ffprobe` üstverisi + video küçük resmi | iş başına ≤10 sn CPU |
| **Yüklemede, kuyruğa (düşük öncelik, ısıtma)** | Ofis → PDF ikizi (≤25 MB); `moov` taşıma (`mp4-paketle`) | ≤120 sn |
| **İlk görüntülemede (tembel)** | Video/ses kod dönüştürme ikizi (≤500 MB); drawio/excalidraw SVG ikizi; mhtml → html; >25 MB ofis; 3B küçük resmi | görünümde ilerleme göstergesi + "özgün dosyayı indir" |
| **Yalnız açık istekle** | OCR, webm, gif, HLS, PDF sıkıştır/birleştir/böl, biçim çevirme (xlsx→csv, md→docx…), 3B → glb, arşivden çıkarma | `donustur` |

### 4.2 İkiz ve dışa aktarım önbelleği

| Konu | Öneri |
|---|---|
| Anahtar | `sha256(kaynak baytları)` + `recete` + `recete_surumu` (araç sürümü değişince artar). Aynı içerik farklı sürüm/öğede yeniden üretilmez |
| S3 yolu | `kutuphane/turev/<sha256[0:2]>/<sha256>/<recete>@<v>.<uzanti>` |
| Postgres | `artefakt_turev(id, kaynak_sha256, recete, recete_surumu, tur ['ikiz','kucuk','metin','tablo','agac','ustveri'], durum ['bekliyor','isleniyor','hazir','hata'], s3_anahtar, boyut, sure_ms, hata_kodu, olusturma)`; benzersiz `(kaynak_sha256, recete, recete_surumu)` |
| İkiz ≠ sürüm | İkizler öğenin sürüm geçmişine girmez, kotaya ayrı sayılır, silinip yeniden üretilebilir (90 gün erişilmeyen ikiz temizlenir) |
| Açık dönüşüm | `donustur` çıktısı **yeni bir öğe** (ya da aynı öğenin "dışa aktarım"ı) olur; `kaynak_id`, `kaynak_surum`, `recete` ile köken kaydı taşır |
| Hata önbelleği | Başarısız ikiz de kaydedilir (`hata_kodu`), aynı reçete sürümüyle yeniden denenmez; kullanıcı "yeniden dene" diyebilir |

### 4.3 Tür başına sınırlar

| İş | Girdi sınırı | Zaman aşımı | Bellek | Çıktı sınırı |
|---|---|---|---|---|
| Küçük resim (görsel) | 100 MB, 100 MP | 15 sn | 1 GB | 512 px webp |
| Görsel ikizi | 200 MB, 150 MP | 30 sn | 1,5 GB | 2560 px |
| PDF küçük resim / metin | 500 MB, 2 000 sayfa (metin ilk 300) | 30 sn | 1 GB | 1 MB metin |
| Ofis → PDF | 100 MB | 120 sn (xlsx 180) | 2 GB | 300 MB |
| Tablo JSON | 200 MB; sayfa başına 500 satır, 200 sütun, hücre 2 000 karakter | 30 sn | 1 GB | - |
| OCR | 200 sayfa | sayfa başına 20 sn, toplam 15 dk | 1,5 GB | - |
| Video ikizi | 2 GB ve 2 saat | süre × 3, en çok 30 dk | 2 GB | 1280 px, 2 GB |
| Ses ikizi | 500 MB | 5 dk | 512 MB | - |
| Arşiv dizini | 5 GB; 10 000 girdi; açılmış toplam 20 GB üstü ya da oran >200 → "şüpheli" bayrağı | 20 sn | 512 MB | - |
| Chrome yazdırma | 20 MB HTML | 45 sn | 1,5 GB | 200 sayfa |
| 3B → glb | 200 MB | 120 sn | 2 GB | - |

2 CPU / 3 GB worker'da eşzamanlılık: 1 ağır (LO, ffmpeg, Chrome, OCR) + 1 hafif iş. Ağır işler tek şeritte.

### 4.4 Korumalı alan

| Katman | Ayar |
|---|---|
| Konteyner | ağ yok (`network: none` ya da yalnız kuyruk için iç ağ); `read_only: true`; `/tmp` ve `/is` tmpfs (2–4 GB); `cap_drop: ALL`; `no-new-privileges`; root olmayan UID; Docker varsayılan seccomp + AppArmor (`docker-default`); `pids_limit: 256`; `mem_limit: 3g`, takas yok; `cpus: 2` |
| Kimlik bilgisi | Worker'da **S3 anahtarı yok**. Ortak, kaynak dosyayı iş dizinine koyar (ya da iç ağda kısa ömürlü tek kullanımlık adres verir), çıktıyı alır, doğrular, S3'e kendisi yazar. Mevcut render worker kalıbı neyse aynısı |
| İş başına | Yeni dizin `/is/<id>/{girdi,cikti,profil}`; alt süreç yeni süreç grubunda; `timeout -k 5`; `RLIMIT_AS`, `RLIMIT_FSIZE`, `RLIMIT_NPROC`; iş bitince dizin silinir; süreç grubu öldürülür |
| Daha sıkı (Faz 2) | gVisor (`runsc`) çalışma zamanı ya da iş başına `bubblewrap`/`nsjail`. Docker varsayılan seccomp altında iç içe kullanıcı ad alanı kısıtlı olabilir [?] |
| Çıktı doğrulama | Sihirli bayt beklenen türle eşleşmeli; boyut sınırı; ikizler sabit `Content-Type` + `nosniff` + `Content-Disposition` ile sunulur |
| Tarayıcı tarafı | Kullanıcı içeriği (html, svg ham, e-posta gövdesi, epub bölümü) her zaman korumalı iframe'de ve mümkünse **ayrı kökende** (ör. ayrı alt alan adı); CSP `default-src 'none'; img-src data: blob:; style-src 'unsafe-inline'; connect-src 'none'`. Konsol kökeninde asla `innerHTML` ile ham içerik basılmaz |

### 4.5 Bilinen tehlikeli ayrıştırıcılar

| Tehdit | Önlem |
|---|---|
| ImageMagick (ImageTragick, kodlayıcı zinciri) | Kullanılmıyor |
| LibreOffice makroları, dış bağlantılar, `WEBSERVICE()` | Makro kapalı profil; ağ yok; iş başına profil; zaman aşımı |
| ffmpeg: HLS/concat ile yerel dosya okuma, SSRF | Protokol beyaz listesi; oynatma listesi girdileri ret; iş dizini yalıtımı |
| Zip bombası, zip slip, sembolik bağ | Açmadan dizin oku; toplam açılmış boyut, oran, girdi sayısı, iç içe derinlik (≤2) sınırı; çıkarırken yol normalleştir, `..` ve mutlak yol ret, bağlar ret |
| XXE / milyar kahkaha | `defusedxml`; lxml'de `resolve_entities=False, no_network=True, huge_tree=False` |
| SVG betikleri, `foreignObject` | `<img>` bağlamı; ham uç nokta CSP `sandbox` |
| E-posta HTML'i (izleme pikseli, kimlik avı) | nh3 + korumalı iframe; uzak içerik yok; bağlantılar `rel="noopener noreferrer"`, tıklamada tam adres gösterilir |
| PDF içi JavaScript | pdf.js `enableScripting:false`; pdf.js ≥4.2.67 (CVE-2024-4367 düzeltmesi) |
| Görsel açma bombası | Önce başlıktan boyut; piksel sınırı; `MAX_IMAGE_PIXELS` |
| Bozuk SQLite | Salt okunur + `immutable=1`; `PRAGMA trusted_schema=OFF`; `sqlite3_limit` ile satır/uzunluk sınırı; worker'da |
| 3B/CAD/RAW ayrıştırıcıları (assimp, LibRaw, OCCT) | Fuzz bulguları sık: yalnız worker'da, sıkı zaman aşımıyla |
| Uzantı sahteciliği (`fatura.pdf.exe`, html içeren `.jpg`) | Sihirli bayt ≠ uzantı ise `kart` görünümü + uyarı; hiçbir dosya tarayıcıya algılanan türle değil **sunucunun belirlediği** türle sunulur |

### 4.6 Araç arayüzü (ajanlar ve kullanıcı)

| Araç | Girdi | Tek satır yanıt (örnek) |
|---|---|---|
| `donusum_secenekleri` | `{id}` | `rapor.docx → pdf, odt, md, txt` |
| `donustur` | `{id, hedef, surum?, secenek?}` | `Sıraya alındı: is_7f3a (docx → pdf).` |
| (iş bitince, aynı kanala) | - | `Hazır: rapor.pdf (412 KB, 3 sayfa) → art_91c2` |
| hata | - | `Olmadı: dosya parola korumalı.` · `Olmadı: 120 sn sınırı aşıldı (xlsx çok büyük).` · `Bu tür için pdf dönüşümü yok; seçenekler: csv, json.` |
| `donusum_durumu` | `{is}` | `is_7f3a: işleniyor (%40, 18 sn).` |

`secenek` küçük ve kapalı bir küme: `{sayfalar:"1-3,7"}`, `{kalite:"ekran"|"baski"}`, `{genislik:1280}`, `{dil:"tur+eng"}`, `{sayfa_adi:"Ocak"}`, `{birlestir:[id,…]}`. Serbest komut satırı bayrağı **geçirilmez**. Aynı `{sha256, hedef, secenek}` daha önce üretildiyse kuyruğa girmeden anında döner. Hedef adları kullanıcının diliyle eşlenir: "bunu PDF yap" → `pdf`, "mp4'e çevir" → `mp4`, "sesini ayır" → `ses-mp3`.

### 4.7 Konsolun görünüm başına gereksinimi

Uç nokta adları öneridir; var olan adlandırmaya uydurulur. `…` = `/kutuphane/{id}/surum/{n}`.

| Görünüm | Uç nokta | Kütüphane | Vendor gzip | Faz |
|---|---|---|---|---|
| `pdf` | `…/ham` ya da `…/ikiz/pdf` (Range) | pdfjs-dist 6.5.438 | 514 KB | 1 |
| `gorsel` | `…/ham` ya da `…/ikiz/gorsel`; `…/kucuk` | - | 0 | 1 |
| `video` | `…/ham` ya da `…/ikiz/mp4` (Range); `…/ikiz/vtt`; `…/kucuk` | - | 0 | 1 |
| `ses` | `…/ham` ya da `…/ikiz/m4a` (Range) | yok (wavesurfer 15,5 KB isteğe bağlı) | 0 | 1 |
| `metin` | `…/ham` (Range); `…/metin` | highlight.js 43 · marked 17,8 · DOMPurify 12,4 | 73 KB | 1 |
| `tablo` | `…/tablo?sayfa=&ofset=&adet=` | - | 0 (PapaParse 6,8 yedek) | 1 |
| `agac` | `…/agac`; `…/agac/cikar?yol=` | - | 0 | 1 |
| `html` | `…/ikiz/html` (ayrı köken, CSP) | DOMPurify (paylaşılan) | 0 | 1 |
| `posta` | `…/posta` (JSON) + `…/ikiz/html` | - | 0 | 1 |
| `kart` | `…/ustveri` | - | 0 | 1 |
| `model3d` | `…/ham` ya da `…/ikiz/glb` | three 0.187.0 + yükleyiciler | 195 + ≤185 KB | 2 |
| `harita` | `…/ham` | Leaflet 46 · togeojson 5,4 · shpjs 33 | 84 KB | 2 |
| `kitap` | `…/ham` | foliate-js | ~55–75 KB | 2 |
| `metin` ekleri | - | mermaid 1 660 · KaTeX ~80 · notebookjs 2,4 · hyparquet 22 | 1 765 KB | 2 |
| Dönüşüm | `POST …/donustur`, `GET /kutuphane/is/{is}` | - | 0 | 1 |

**Eklenen ön yüz ağırlığı (her şey tembel):** Faz 1 ≈ **0,6 MB gz** (0,51'i pdf.js; zaten varsa ≈ 80 KB) · Faz 2 ≈ **+2,4 MB gz** (1,66'sı mermaid) · Faz 3'ün tamamı alınırsa ≈ +7 MB (çoğu occt ve drawio; önerilmiyor). İlk sayfa yüküne eklenen: **0 bayt** (yalnız tür → görünüm eşleme tablosu, ~2 KB).

Yükleme kuralı: her görünüm kendi modülünü `import()` ile ilk kullanımda çeker; vendor dosyaları sürümlü yolda (`/vendor/pdfjs/6.5.438/…`) ve `Cache-Control: immutable`. wasm için `Content-Type: application/wasm`. Pi kiosk: pdf.js ölçek ≤1,5; 3B'de üçgen sınırı (2 milyon üstü → küçük resim + "yine de aç"); mermaid yerine sunucu SVG ikizi tercih edilebilir.

---

## 5. Fazlar

| Faz | İstemci | Sunucu / worker | Kapsam |
|---|---|---|---|
| **1** (gerçek kullanımın ~%90'ı) | `pdf`, `gorsel`, `video`, `ses`, `metin` (md + kod), `tablo`, `agac`, `html`, `posta`, `kart`; ~0,6 MB | LibreOffice + yazı tipleri; pypdfium2, pikepdf; Pillow + pillow-heif; calamine; ffmpeg (var); stdlib arşiv/e-posta/sqlite; nh3; cryptography; tür tanıma; küçük resim; metin çıkarma; `donustur` (pdf, csv, mp4, ses, görsel biçimleri, pdf birleştir/böl) | pdf, docx/doc/odt/rtf, pptx/ppt/odp, xlsx/xls/ods/csv/tsv, md, txt, html, eml, png/jpg/webp/gif/avif/bmp/ico/svg/heic/tiff, mp3/wav/ogg/m4a/flac/wma/aiff, mp4/webm/mov/mkv/avi/wmv/flv, srt/vtt, zip/tar/gz/7z, json/yaml/xml/sql/log/kod, sqlite, pem/crt, exe üstverisi |
| **2** | `model3d`, `harita`, `kitap`, mermaid, KaTeX, ipynb, parquet; ~+2,4 MB | OCR (tesseract tur+eng); psd-tools, rawpy; msg (Node); mhtml; drawio/excalidraw ikizleri; pandoc; trimesh/assimp; ics/vcf; fontTools; rar (libarchive); iWork/Figma/Sketch gömülü önizleme çıkarma; webm, gif | psd, RAW, glb/gltf/obj/stl/ply/3mf/fbx/dae, geojson/kml/gpx/shp, epub/mobi/azw3, ipynb, parquet, msg, mhtml, ics, vcf, ttf/otf/woff2, mermaid/drawio/excalidraw, rar, iso |
| **3** (yalnız talep olursa) | dxf-viewer, occt-import-js, web-ifc, hls.js, bpmn-js, viz | Blender (ayrı imaj), cadquery-ocp, GDAL, fluidsynth, Typst/Tectonic, HLS | dxf, step/iges, ifc, blend, usdz, midi, tex → pdf, gpkg, jxl, bpmn, dot |
| **Değmez** | DuckDB-wasm, sql.js, libheif-js, JASSUB, Univer/fortune-sheet, ONLYOFFICE, MapLibre (karosuz) | Tika, Calibre, Kroki, PlantUML sunucusu, ImageMagick, MuPDF, Inkscape, Stirling-PDF | - |

---

## 6. "Yalnız indir" ya da karar isteyenler

| Biçim / araç | Durum | Seçenekler |
|---|---|---|
| **DWG** | Serbest lisanslı okuyucu yok | (a) LibreDWG 0.15 `dwg2dxf` (**GPL-3**) worker'da ayrı süreç → DXF ikizi → dxf-viewer. İç kullanımda yükümlülük doğmaz; yeni DWG sürümlerinde (2018+) eksikler olabilir [B]. (b) ODA File Converter: ücretsiz indirilir ama özel mülk, Qt arayüzlü (başsız kullanım için sanal ekran gerekir), **sunucuda otomatik kullanıma izin verip vermediği doğrulanamadı** [?]. (c) Yalnız indir. **Öneri: (c) ile başla; talep olursa (a)** |
| **RAR** | `unrar`: kaynak açık ama özgür değil ("RAR uyumlu arşivleyici geliştirmek için kullanılamaz" şartı [Ö]); 7-Zip'in RAR kodu aynı kısıtı taşır | libarchive'ın kendi BSD okuyucusu ile dizin dene; açamazsa yalnız indir. `unrar` kullanmak (yalnız açma, iç kullanım) lisansa aykırı değil ama "serbest lisans" kuralının dışında: kararı siz verin |
| **EPS / PS; güçlü PDF sıkıştırma; PDF/A** | Ghostscript (**AGPL-3**) dışında olgun yol yok | Ayrı süreç + yalnız iç kullanım ile al, ya da bu üç özelliği sunma. **Öneri: alma**; .ai PDF olarak açılır, sıkıştırma pikepdf ile sınırlı yapılır |
| **OCRmyPDF** | Ghostscript ister | Kendi ince OCR boru hattı (öneri) ya da Ghostscript kararıyla birlikte OCRmyPDF |
| **.fig, .sketch, .xd, .indd, .cdr, .afdesign** | Özel biçimler | Gömülü önizleme varsa göster, yoksa `kart` + indir |
| **DRM'li e-kitap (kindle azw/kfx, Adobe DRM epub)** | DRM kırmak yok | Yalnız indir |
| **.pages / .numbers / .key** | Tam sadakat yalnız Apple yazılımıyla | Gömülü önizleme → LibreOffice denemesi → indir |
| **H.265 / AC-3 / DTS oynatma** | Tarayıcıda garanti yok; patent havuzları | H.264/AAC ikizi (iç kullanım). Müşteriye açılırsa hukukî bakış |
| **MS Core Fonts, Aptos** | EULA / Microsoft lisanslı | Özgür ölçü-uyumlu karşılıklar (Aptos için yok); Office lisansınız varsa kendi yazı tiplerinizi imaja koymaya siz karar verirsiniz |
| **GPL araçlar genel** (pandoc, x264'lü ffmpeg, LibreDWG, Blender) | Ayrı süreç olarak çağrılır | İç kullanımda yükümlülük yok. **İmaj ya da konsol üçüncü kişiye (müşteriye) dağıtılırsa** ilgili aracın kaynağını sunma yükümü doğar; kendi kodumuz etkilenmez. İstemciye gönderilen GPL wasm (libredwg-web) ise müşteriye sunulduğu anda dağıtımdır |
| **AGPL araçlar** (Ghostscript, MuPDF, ONLYOFFICE) | Ağ üzerinden kullanım da tetikleyebilir | Varsayılan: **alma** |
| **bpmn-js** | Filigran kaldırılamaz | Kabul edilirse sorun yok |
| **Çalıştırılabilirler, betikler** | - | Her zaman `kart`; asla çalıştırma, asla önizleme için açma |

---

## 7. Doğrulanamayanlar

| Konu | Neden önemli | Nasıl doğrulanır |
|---|---|---|
| Tüm süre, RAM ve imaj boyutu sayıları | Sınırlar ve kuyruk tasarımı buna dayanıyor | İmajı derle, 20 örnek dosyayla ölç |
| ODA File Converter lisans metni | DWG kararı | İndirme sırasında gösterilen EULA okunmalı; sayfada metin yok |
| Pi kiosk Chromium'unda AAC/H.264, HEVC, AV1 ve pdf.js "modern" derlemesi | Oynatma ve pdf.js seçimi (`build/` mi `legacy/` mi) | Kiosk'ta `canPlayType` + pdf.js deneme sayfası |
| Chromium'da yerel HLS ve JPEG XL | hls.js / jxl ikizi gerekir mi | chromestatus.com, kiosk'ta deneme |
| Mobil Chrome'da iframe içi yerel PDF | pdf.js zorunluluğu | Telefonda deneme (pdf.js önerisi her durumda geçerli) |
| .fig/.sketch/.xd/iWork paketlerinde gömülü önizleme dosya adları | Faz 2 "önizleme çıkar" yolu | Gerçek dosyalarla `unzip -l` |
| libarchive'ın RAR5 kapsamı (katı, şifreli, çok parçalı) | RAR dizini | Örnek arşivlerle |
| `pyvips-binary` içinde HEVC çözücü | libvips'e geçilirse HEIC | Kurup dene; şimdilik pillow-heif |
| markitdown ek paketlerinin bağımlılık ağırlığı | Metin çıkarma seçimi | `pip install --dry-run` |
| three.js 0.187 USDLoader kapsamı | usdz | Örnek dosyalarla |
| Univer'in hangi özelliklerinin ticari olduğu | Yalnız ileride düzenleyici istenirse | univer.ai lisans sayfası |
| Stirling-PDF ve Collabora depo lisans ayrıntıları (GitHub "NOASSERTION") | Önerilmiyorlar; yalnız bilgi | Depo LICENSE dosyaları |
| LibreOffice'in dağıtım paketindeki sürümü ve `-nogui` paketlerinin gerçek boyutu | İmaj boyutu | Taban imajda `apt-get install --no-install-recommends -s` |
| Docker varsayılan seccomp altında bubblewrap/nsjail | Faz 2 sıkılaştırma | Worker'da deneme |
| SheetJS 0.18.5 CVE numaraları | Yalnız "npm sürümünü kullanma" uyarısının gerekçesi | SheetJS güvenlik duyuruları |

---

## 8. Kaynaklar (Aralık 2026)

| Proje | Adres | Lisans | Bakılan sürüm / tarih |
|---|---|---|---|
| pdf.js | github.com/mozilla/pdf.js | Apache-2.0 | 6.5.438 / 2026-11-01 |
| marked | github.com/markedjs/marked | MIT | 18.4.1 / 2026-12-08 |
| DOMPurify | github.com/cure53/DOMPurify | MPL-2.0 OR Apache-2.0 | 3.5.1 / 2026-12-02 |
| highlight.js | github.com/highlightjs/highlight.js | BSD-3-Clause | 11.12.0 / 2026-08-12 |
| PapaParse | github.com/mholt/PapaParse | MIT | 5.7.1 / 2026-11-11 |
| three.js | github.com/mrdoob/three.js | MIT | 0.187.0 / 2026-10-30 |
| model-viewer | github.com/google/model-viewer | Apache-2.0 | 4.4.0 / 2026-10-09 |
| Online3DViewer | github.com/kovacsv/Online3DViewer | MIT | 0.18.0 / 2025-12-18 |
| occt-import-js | github.com/kovacsv/occt-import-js | LGPL-2.1 | 0.0.23 / 2024-12-03 |
| dxf-viewer | github.com/vagran/dxf-viewer | MPL-2.0 | 1.0.51 / 2026-11-11 |
| libredwg-web | github.com/mlightcad/libredwg-web | GPL-3.0 | 0.9.10 / 2026-12-05 |
| LibreDWG | github.com/LibreDWG/libredwg | GPL-3.0 | 0.15.x |
| ODA File Converter | opendesign.com/guestfiles/oda_file_converter | özel mülk | sayfa 2026-12-09 |
| web-ifc | github.com/ThatOpen/engine_web-ifc | MPL-2.0 | 0.0.81 / 2026-11-23 |
| Leaflet | github.com/Leaflet/Leaflet | BSD-2-Clause | 1.9.4 / 2023-05-18 |
| MapLibre GL JS | github.com/maplibre/maplibre-gl-js | BSD-3-Clause | 6.21.0 / 2026-12-04 |
| togeojson | github.com/placemark/togeojson | BSD-2-Clause | 7.1.4 / 2026-11-16 |
| shpjs | github.com/calvinmetcalf/shapefile-js | MIT | 6.2.0 / 2025-09-30 |
| foliate-js | github.com/johnfactotum/foliate-js | MIT | sürümsüz; son itme 2026-05-01 |
| epub.js | github.com/futurepress/epub.js | BSD-2-Clause | 0.3.93 / 2022-02-16 |
| mermaid | github.com/mermaid-js/mermaid | MIT | 12.4.1 / 2026-12-01 |
| KaTeX | github.com/KaTeX/KaTeX | MIT | 0.19.1 / 2026-10-23 |
| draw.io | github.com/jgraph/drawio | Apache-2.0 | 32.8.3 |
| Excalidraw | github.com/excalidraw/excalidraw | MIT | 0.18.1 / 2026-04-21 |
| bpmn-js | github.com/bpmn-io/bpmn-js | bpmn.io (MIT + filigran) | 18.33.1 / 2026-11-20 |
| viz-js | github.com/mdaines/viz-js | MIT | 3.32.0 / 2026-12-09 |
| hyparquet | github.com/hyparam/hyparquet | MIT | 1.35.0 / 2026-12-09 |
| sql.js | github.com/sql-js/sql.js | MIT | 1.17.0 / 2026-11-19 |
| duckdb-wasm | github.com/duckdb/duckdb-wasm | MIT | 1.33.1-dev57 / 2026-06-22 |
| notebookjs | github.com/jsvine/notebookjs | MIT | 0.8.3 / 2024-08-18 |
| docx-preview | github.com/VolodymyrBaydalka/docxjs | Apache-2.0 | 0.4.1 / 2026-09-21 |
| mammoth | github.com/mwilliamson/mammoth.js | BSD-2-Clause | 1.13.1 / 2026-12-05 |
| pptxviewjs | npmjs.com/package/pptxviewjs | MIT | 1.2.0 / 2026-12-02 |
| SheetJS CE | git.sheetjs.com/sheetjs/sheetjs · cdn.sheetjs.com | Apache-2.0 | 0.20.3 (npm'de 0.18.5 / 2022-03) |
| ExcelJS | github.com/exceljs/exceljs | MIT | 4.4.0 / 2023-10-19 |
| Univer | github.com/dream-num/univer | Apache-2.0 | 1.6.3 / 2026-12-05 |
| fortune-sheet | github.com/ruilisi/fortune-sheet | MIT | 1.0.4 / 2025-11-06 |
| Luckysheet | github.com/dream-num/Luckysheet | MIT | 2.1.13 / 2021-01 |
| postal-mime | github.com/postalsys/postal-mime | MIT-0 | 4.2.1 / 2026-11-10 |
| msgreader | github.com/HiraokaHyperTools/msgreader | Apache-2.0 | 1.29.0 / 2026-10-14 |
| ag-psd | github.com/Agamnentzar/ag-psd | MIT | 34.2.5 / 2026-12-09 |
| hls.js | github.com/video-dev/hls.js | Apache-2.0 | 1.7.5 / 2026-12-08 |
| JASSUB | github.com/ThaUnknown/jassub | LGPL-2.1+ ve diğerleri | 2.5.38 / 2026-11-16 |
| wavesurfer.js | github.com/katspaugh/wavesurfer.js | BSD-3-Clause | 8.1.2 / 2026-12-09 |
| LibreOffice | libreoffice.org · github.com/LibreOffice/core | MPL-2.0 | 26.8.3 |
| unoserver | github.com/unoconv/unoserver | MIT | 3.7 / 2026-06-10 |
| Gotenberg | github.com/gotenberg/gotenberg | MIT | 9.13.0 / 2026-12-08 |
| Collabora Online | github.com/CollaboraOnline/online | MPL-2.0 | `collabora/code:latest` 2026-11-20 |
| ONLYOFFICE Docs | github.com/ONLYOFFICE/DocumentServer | AGPL-3.0 (+ek şartlar) | 10.0.0 / 2026-10-12 |
| pandoc | github.com/jgm/pandoc | GPL-2.0+ | 3.14 / 2026-11-12 |
| Typst | github.com/typst/typst | Apache-2.0 | 0.15.1 / 2026-07-17 |
| Tectonic | github.com/tectonic-typesetting/tectonic | MIT | 0.17.0 / 2026-07-27 |
| FFmpeg | ffmpeg.org · github.com/FFmpeg/FFmpeg | LGPL-2.1+ / GPL | n9.1 |
| FFmpeg-Builds | github.com/BtbN/FFmpeg-Builds | MIT (betikler) | sürekli |
| Pillow | github.com/python-pillow/Pillow | MIT-CMU | 13.0.0 / 2026-10-16 |
| pillow-heif | github.com/bigcat88/pillow_heif | BSD-3-Clause | 1.9.0 / 2026-11-24 |
| libheif | github.com/strukturag/libheif | LGPL-3.0 | 1.23.7 |
| libvips / pyvips | github.com/libvips/libvips | LGPL-2.1 / MIT | 8.19.0 / 3.2.0 |
| ImageMagick | github.com/ImageMagick/ImageMagick | ImageMagick License | 7.1.2-37 |
| LibRaw / rawpy | github.com/LibRaw/LibRaw · github.com/letmaik/rawpy | LGPL-2.1 veya CDDL / MIT | 0.22.3 / 0.28.0 |
| psd-tools | github.com/psd-tools/psd-tools | MIT | 1.27.0 / 2026-11-18 |
| resvg | github.com/linebender/resvg | Apache-2.0 OR MIT | 0.51.0 / 2026-12-07 |
| qpdf / pikepdf | github.com/qpdf/qpdf · github.com/pikepdf/pikepdf | Apache-2.0 / MPL-2.0 | 12.4.3 / 10.18.4 |
| pypdfium2 | github.com/pypdfium2-team/pypdfium2 | BSD-3 / Apache-2.0 | 5.15.2 / 2026-11-09 |
| pypdf | github.com/py-pdf/pypdf | BSD-3-Clause | 7.3.1 / 2026-12-08 |
| PyMuPDF / MuPDF | github.com/pymupdf/PyMuPDF | AGPL-3.0 / ticari | 2.2 / 2026-11-25 |
| Ghostscript | ghostscript.com | AGPL-3.0 / ticari | sürüm bakılmadı |
| Tesseract | github.com/tesseract-ocr/tesseract | Apache-2.0 | 5.5.5 |
| OCRmyPDF | github.com/ocrmypdf/OCRmyPDF | MPL-2.0 | 17.15.1 / 2026-12-06 |
| python-calamine | github.com/dimastbk/python-calamine | MIT | 0.10.0 / 2026-11-27 |
| openpyxl / python-docx / python-pptx | PyPI | MIT | 3.1.5 / 1.2.0 / 1.0.2 |
| markitdown | github.com/microsoft/markitdown | MIT | 0.1.10 / 2026-12-03 |
| Apache Tika | github.com/apache/tika | Apache-2.0 | 4.3.0 |
| nh3 | github.com/messense/nh3 | MIT | 0.3.8 / 2026-11-17 |
| defusedxml | github.com/tiran/defusedxml | PSF | 0.7.1 / 2021-03 |
| py7zr | github.com/miurahr/py7zr | LGPL-2.1+ | 1.1.4 / 2026-10-12 |
| libarchive / libarchive-c | github.com/libarchive/libarchive | BSD-2 / CC0 | 3.8.11 / 5.3 |
| 7-Zip | github.com/ip7z/7zip | LGPL + unRAR kısıtı + BSD | 26.06 |
| trimesh | github.com/mikedh/trimesh | MIT | 5.2.3 / 2026-12-09 |
| assimp | github.com/assimp/assimp | BSD-3-Clause | 6.0.6 |
| Blender | blender.org | GPL | 5.3.1 |
| cadquery-ocp | github.com/CadQuery/OCP | Apache-2.0 (OCCT LGPL-2.1) | 8.0.1.1.0 / 2026-10-05 |
| ezdxf | github.com/mozman/ezdxf | MIT | 1.4.5 / 2026-10-16 |
| GDAL | github.com/OSGeo/gdal | MIT | 3.13.3 |
| Calibre | github.com/kovidgoyal/calibre | GPL-3.0 | 9.20.0 / 2026-12-04 |
| Kroki | github.com/yuzutech/kroki | MIT | 0.37.1 / 2026-11-23 |
| PlantUML | github.com/plantuml/plantuml | GPL (MIT/Apache/LGPL derlemeleri de var) | 1.2026.10 |
| cryptography | github.com/pyca/cryptography | Apache-2.0 OR BSD-3 | 51.0.1 / 2026-12-04 |
| pefile | github.com/erocarrera/pefile | MIT | 2024.8.26 |
| fontTools | github.com/fonttools/fonttools | MIT | 4.69.1 / 2026-11-25 |
| icalendar / vobject | PyPI | BSD-2 / Apache-2.0 | 7.3.3 / 0.9.12 |
| extract-msg (kullanma) | github.com/TeamMsgExtractor/msg-extractor | GPL-3.0 | 0.58.3 |

## Ek: Filee'den alınabilecek fikirler

Kaynak: https://github.com/KnifeLemon/Filee (MIT; .NET 10 + Avalonia masaüstü uygulaması, komut satırı da var; README'ye göre 263 biçim, çevrimdışı). Yalnız README okundu; kod ve `docs/ENGINES.md`, `docs/ADDING-A-CONVERTER.md` incelenmedi.

Motorları: Magick.NET, PDFsharp, PDFium, SkiaSharp, 7-Zip, rhwp; isteğe bağlı ve gerektiğinde indirilen: LibreOffice, Pandoc, Ghostscript, calibre, FFmpeg (sürümleri `engines.json` içinde sabitlenmiş).

Dönüştürme işçisinde örnek alınacaklar:
1. **Rota planlayıcı:** kaynak → hedef doğrudan yoksa ara biçimlerle yol bulur (ör. HWP → HWPX → DOCX). Ortak'ta: dönüşüm matrisi bir çizge, `donustur` en kısa/en sadık yolu seçer ve yanıtında yolu yazar.
2. **Tür başına profil ve hazır ayar:** "e-posta için küçült", "baskı", "web" gibi adlı ayarlar; ajan parametre uydurmaz, ad söyler.
3. **Sabitlenmiş, isteğe bağlı motorlar:** her motorun sürümü ve özeti tek dosyada; ağır/lisansı sorunlu motor (Ghostscript, calibre) varsayılan kapalı, açılınca ayrı katman.
4. **İş kuyruğu ve toplu iş:** birleştir (sıra seçilerek), böl (sayfa, her N sayfa), gri ton, PDF/A, görsel dizisi → video, videodan ses.
5. **Biçim kapsamı fikirleri:** MSG → EML, PST → EML klasörü, DOCX/HTML tabloları → XLSX/CSV, PDF → PPTX (sayfa görseli), Live Photo → video.

Doğrudan kullanmak: işçi imajına .NET çalışma zamanı ve Filee CLI eklenebilir, ama masaüstü uygulaması olarak tasarlanmış; başsız konteynerde davranışı, kaynak sınırları ve güvenilmeyen girdiyle güvenliği doğrulanmadı. Öneri: önce fikirlerini al, kendi ince işçimizi kur; eksik kalan nadir biçimler için Filee CLI'yi ikinci aşamada ayrı bir iş türü olarak dene.
