// Maestro cihaz ajanları: konsoldaki "Cihaz ajanları" penceresi (başlık düğmesi "Ajanlar"). Sahibinin CİHAZLARINDAKİ ajanların
// (Ana PC, Raspberry, sunucular, televizyon, SENSEI) listesi ve durumu; varsayılan seçme, yeniden adlandırma, uyandırma, kimlik
// iptali ve "Ajan ekle" (tek kullanımlık eşleştirme kodu + kurulum komutları). ENGINE ekibi (Paperclip ajanları) burada DEĞİL,
// "Ofis" sayfasındadır (ofis.js); pencere oraya açık bir bağlantı verir.
// Düzen (2026-12-10, Ayarlar sayfasının dili: ayarlar.css ay-*): tam pencere; SOLDA arama, durum/tür süzgeci ve türe göre
// gruplu ajan listesi (Bilgisayarlar / Sunucular / Diğer; LISTE-SAF) ile "Genel bakış", "Televizyonlar", "Rutinler" bölümleri;
// SAĞDA seçilenin ayrıntısı (başlık, Durum, Eylemler + Kısayollar, Ayarlar ve izinler, Yetenekler, Cihaz, Televizyonlar, Son
// işler ve olaylar, Tehlikeli bölge). Telefonda liste → ayrıntı (geri düğmesiyle). Adresler: #ajanlar, #ajanlar/<ad> (adın
// sade hâli, örn. #ajanlar/ana-pc; eski #ajanlar/<kimlik> de geçerli), #ajanlar/televizyonlar, #ajanlar/rutinler. Klavye:
// listede ↑ ↓ Home End, Enter; "/" ya da Ctrl+K arama; Esc önce aramayı temizler, telefonda ayrıntıdan listeye döner.
// Yetenek ve kapılar 2026-12-01 düzenindekiyle AYNIDIR (bu dosyada yalnız yerleşim değişti; uçlar ve kapıları panel.py'de).
// Veri panelin /api/ag/* uçlarından ve konsol.js'in 'maestro-ag' olayından gelir: ag_liste (son bilinen liste + merkeze
// erişim) | ag_olay (bağlandı, koptu, görev başladı/bitti, kaydoldu, iptal edildi). "Son olaylar" bu sayfa açıldığından beri
// gelen ag_olay'lardır (merkez geçmiş tutmaz; en çok 10).
// Durumu değiştiren istekler posta onayıyla aynı kapıdan geçer: X-Maestro-Posta: 1 başlığı + Cloudflare Access belirteci;
// sunucu sahibin e-postasını doğrular. Ajanlarda komut, Claude görevi ya da dosya aktarımı burada BİLEREK yoktur: onlar
// Maestro'ya söylenerek (onay kartıyla) yapılır; durdurma kodu da öyle (Tehlikeli bölgedeki düğme yalnız konsola yazar).
// Eşleştirme kodu yalnız "Ajan ekle" bölümünde durur; pencere kapanınca, süresi dolunca ya da yeni ajan kaydolunca silinir;
// hiçbir yere kaydedilmez.
// Sürümler (salt okunur): başlıkta yayındaki imzalı sürüm (merkezin /yerel/surum'u), merkezin ve panelin sürümü; satırda ve
// ayrıntıda ajanın sürümü ve güncelleme durumu (merkezin bilgi.guncelleme alanından, `maestro-ajan liste`'nin GÜNCELLEME
// sütunuyla aynı kural: SURUM-SAF bölümü, sunucu/posta/ag_surum.test.mjs). Masa penceresi bu uçları almaz.
// Kısayollar (Aşama 9.2): "kisayol" yeteneği bildiren çevrimiçi Windows ajanında sabit bir düğme takımı (KISAYOL-SAF
// tablosu; /api/ag/kisayol yalnız o adları kabul eder). Tuş, metin ya da koordinat burada yoktur; ekran görüntüsü yalnız bu
// sayfanın belleğinde açılır.
// Televizyonlar (Aşama 10): kayıtlı televizyonların sabit kumandası (/api/ag/tv), "Televizyon ekle" (ajanın ağında tara →
// listele → adla ekle: /api/ag/tv/bul, /api/ag/tv/ekle; televizyonda izin penceresi açar) ve kaydı silme (/api/ag/tv/sil).
// Görünüm değerleri index.html :root'tadır (renk, yazı, aralık, köşe); bu dosyada yeni renk tanımlanmaz.
const el = (ad, sinif, metin) => { const e = document.createElement(ad); if (sinif) e.className = sinif; if (metin != null) e.textContent = metin; return e; };
const dugmeYap = (metin, sinif) => { const b = el('button', 'ag-btn' + (sinif ? ' ' + sinif : ''), metin); b.type = 'button'; return b; };
const YAZ = { 'Content-Type': 'application/json', 'X-Maestro-Posta': '1' };
const KAYIT_KOMUTU = 'kur';                      // istemcinin kurulum + kayıt alt komutu
const KOD_RE = /^[0-9A-Z]{4,16}$/, ADRES_RE = /^https:\/\/[A-Za-z0-9.\-]+(:\d{1,5})?(\/[A-Za-z0-9._~%\/\-]*)?$/;
const KORUMA = { var: 'var', eklendi: 'eklendi', duzeltildi: 'düzeltildi', yok: 'yok', hata: 'HATA', kapali: 'kapalı (sahibi kapattı)',
  yonetiliyor: 'ilkeyle yönetiliyor (dışlama yok)', merkezi: 'merkezi yönetiliyor (Intune); ajan eklemedi', baska_av: 'başka virüsten koruma etkin', bilinmiyor: 'bilinmiyor' };
const UYANMA_HATA = { ortak_ag_yok: 'Aynı ağda çevrimiçi ajan yok; paket gönderilmedi.', uyanmadi: 'Bekleme süresinde çevrimiçi olmadı.',
  gonderilemedi: 'Sihirli paket gönderilemedi.', cevrimdisi: 'Paketi gönderecek ajan çevrimdışı.', zaman_asimi: 'Zaman aşımı.', iptal: 'İptal edildi.',
  baglanti_koptu: 'Paketi gönderen ajanın bağlantısı koptu.', merkez_koptu: 'Merkezle bağlantı kesildi; sonuç bilinmiyor.' };
const HIZLI_BASLATMA = 'Hızlı Başlatma açık: kapatılmış PC uzaktan uyandırılamaz';
const SISTEM = { windows: 'Windows', linux: 'Linux', darwin: 'macOS' };

const stil = document.createElement('style');
stil.textContent = `
/* başlık düğmesi */
.ag-dugme svg{display:none;flex:none}
.ag-rozet{display:inline-grid;place-items:center;min-width:20px;height:20px;padding:0 6px;border-radius:10px;font:600 var(--fs-1)/1 var(--yazi-ust);
  font-variant-numeric:tabular-nums;color:var(--metin-2);background:var(--yuzey-3)}
.ag-rozet[data-durum=var]{color:var(--iyi);background:var(--iyi-zayif)}
.ag-rozet[data-durum=yok]{color:var(--hata);background:var(--hata-zayif)}
.ag-pencere [hidden],.ag-dugme [hidden]{display:none!important}

/* pencere */
/* iskelet Ayarlar sayfasınınkidir (dialog.ay-pencere, .ay-sayfa, .ay-ust, .ay-govde, .ay-gezinti, .ay-icerik: ayarlar.css) */
.ag-pencere .ay-ust h2{display:flex;align-items:baseline;gap:var(--a-3);min-width:0}
.ag-pencere h2 .ag-say{font:500 var(--fs-3) var(--yazi-govde);color:var(--metin-3);text-transform:none;letter-spacing:0;white-space:nowrap}
.ag-pencere h2 .ag-baslik-yazi{font:inherit;color:inherit;letter-spacing:inherit;white-space:nowrap}
.ag-pencere h2:focus,.ag-baslik:focus,.ag-pane:focus,.ag-pane-ust h3:focus{outline:none}
.ag-ofis{display:inline-flex;align-items:center;gap:6px;flex:none;min-height:var(--dokunma);padding:0 var(--a-3);border:1px solid var(--cizgi-2);border-radius:var(--r-2);color:var(--metin-2);
  font:500 var(--fs-3)/1 var(--yazi-ust);text-decoration:none;white-space:nowrap;transition:background var(--sure) var(--egri),color var(--sure) var(--egri),border-color var(--sure) var(--egri)}
.ag-ofis:hover{color:var(--metin);background:var(--yuzey-3);border-color:var(--cizgi-3)}
.ag-ofis svg{flex:none;color:var(--vurgu)}
.ag-pencere .ay-ara-kutu{margin-left:auto}
.ag-pencere .ay-govde{grid-template-columns:324px minmax(0,1fr)}
.ag-pencere .ag-uyari{flex:none;margin:var(--a-3) var(--a-5) 0;padding:var(--a-2) var(--a-3);border:1px solid var(--hata-orta);border-radius:var(--r-2);background:var(--hata-zayif);color:var(--hata);
  font-size:var(--fs-3);overflow-wrap:anywhere}
/* sol: süzgeç, gruplu liste, bölümler */
.ag-gezinti{gap:1px}
.ag-suzgec{display:flex;flex-wrap:wrap;gap:4px;padding:0 0 var(--a-2)}
.ag-suzgec+.ag-suzgec{padding-bottom:var(--a-3);margin-bottom:var(--a-2);border-bottom:1px solid var(--cizgi)}
.ag-suz{display:inline-flex;align-items:center;gap:6px;min-height:var(--dokunma);padding:0 9px;border:1px solid var(--cizgi-2);border-radius:999px;background:none;color:var(--metin-2);
  font:500 var(--fs-2)/1 var(--yazi-ust);cursor:pointer;white-space:nowrap;transition:background var(--sure) var(--egri),color var(--sure) var(--egri),border-color var(--sure) var(--egri)}
.ag-suz:hover{color:var(--metin);border-color:var(--cizgi-3)}
.ag-suz b{font-weight:600;font-variant-numeric:tabular-nums;color:var(--metin-3)}
.ag-suz[aria-pressed=true]{background:var(--vurgu-zayif);border-color:var(--vurgu-orta);color:var(--metin)}
.ag-suz[aria-pressed=true] b{color:var(--vurgu)}
.ag-suz[data-ad=cevrimici] b{color:var(--iyi)}
.ag-grup-ad{display:flex;align-items:baseline;gap:var(--a-2);margin:var(--a-3) 0 2px;padding:0 var(--a-3);font:600 var(--fs-1)/1.6 var(--yazi-ust);letter-spacing:var(--harf-etiket);
  text-transform:uppercase;color:var(--metin-3)}
.ag-grup-ad b{font-weight:600;font-variant-numeric:tabular-nums;color:var(--metin-3);opacity:.8}
.ag-gezinti .ay-sekme{flex:none}
.ag-gezinti .ay-sekme small{display:block}
.ag-gezinti .ay-sekme svg{grid-row:1/3}
.ag-gez-bos{padding:var(--a-4) var(--a-3);font-size:var(--fs-3);line-height:1.5;color:var(--metin-3)}
.ag-gez-bos .ag-btn{margin-top:var(--a-2)}
.ag-ofis-alt{margin-top:auto;padding:var(--a-4) var(--a-3) var(--a-1);font-size:var(--fs-2);line-height:1.5;color:var(--metin-3)}
.ag-ofis-alt a{color:var(--vurgu);text-decoration:none;font-weight:500;white-space:nowrap}
.ag-ofis-alt a:hover{text-decoration:underline}
/* sağ: bölümler (pane) */
.ag-pane{max-width:880px;padding-bottom:var(--a-6)}
.ag-pane-ust{position:sticky;top:0;z-index:2;margin:0 calc(-1 * var(--a-2)) var(--a-4);padding:var(--a-4) var(--a-2) var(--a-3);background:var(--yuzey-1);border-bottom:1px solid var(--cizgi)}
.ag-pane-ust h3{margin:0;font:600 var(--fs-6)/1.25 var(--yazi-baslik);letter-spacing:-.01em;color:var(--metin)}
.ag-pane-ust p{margin:2px 0 0;font-size:var(--fs-3);line-height:1.45;color:var(--metin-3)}
.ag-pane[data-pane=ajan]{padding-top:var(--a-4)}
.ag-ozet{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:var(--a-2);margin:0 0 var(--a-4)}
.ag-ozet div{border:1px solid var(--cizgi-2);border-radius:var(--r-3);background:var(--yuzey-0);padding:var(--a-3) var(--a-4);min-width:0}
.ag-ozet dt{font:500 var(--fs-2)/1.3 var(--yazi-ust);color:var(--metin-3)}
.ag-ozet dd{margin:var(--a-2) 0 0;font:600 var(--fs-6)/1.2 var(--yazi-baslik);color:var(--metin);font-variant-numeric:tabular-nums;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.ag-ozet dd small{display:block;margin-top:3px;font:400 var(--fs-2)/1.35 var(--yazi-govde);color:var(--metin-3);white-space:normal}
.ag-ozet div[data-sinif=uyari] dd{color:var(--uyari)}.ag-ozet div[data-sinif=kotu] dd{color:var(--hata)}.ag-ozet div[data-sinif=iyi] dd{color:var(--iyi)}
.ag-yol-not{margin:0 0 var(--a-3);padding:var(--a-2) var(--a-3);border:1px solid var(--uyari-orta);border-radius:var(--r-2);background:var(--uyari-zayif);font-size:var(--fs-3)}
.ag-ofis-kart{display:flex;align-items:center;gap:var(--a-4);margin-top:var(--a-4);padding:var(--a-3) var(--a-4);border:1px dashed var(--cizgi-2);border-radius:var(--r-2);font-size:var(--fs-3);color:var(--metin-2)}
.ag-ofis-kart span{flex:1;min-width:0}
.ag-ofis-kart b{display:block;color:var(--metin);font:600 var(--fs-4) var(--yazi-ust)}
/* ayrıntı: Durum tablosu, çevrimdışı / iptal notu, Eylemler */
.ag-durumlar{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:var(--a-3) var(--a-5);margin:0}
.ag-durumlar div{min-width:0}
.ag-durumlar dt{font:500 var(--fs-2)/1.3 var(--yazi-ust);color:var(--metin-3)}
.ag-durumlar dd{margin:2px 0 0;font-size:var(--fs-4);color:var(--metin);overflow-wrap:anywhere;font-variant-numeric:tabular-nums}
.ag-durumlar dd small{display:block;font-size:var(--fs-2);color:var(--metin-3)}
.ag-durumlar div[data-sinif=iyi] dd{color:var(--iyi)}.ag-durumlar div[data-sinif=uyari] dd{color:var(--uyari)}.ag-durumlar div[data-sinif=kotu] dd{color:var(--hata)}.ag-durumlar div[data-sinif=soluk] dd{color:var(--metin-2)}
.ag-hal-not{margin:0;padding:var(--a-3) var(--a-4);border:1px solid var(--cizgi-2);border-left:3px solid var(--metin-3);border-radius:var(--r-2);background:var(--yuzey-2);font-size:var(--fs-3);line-height:1.5;color:var(--metin-2)}
.ag-hal-not b{color:var(--metin)}
.ag-hal-not[data-hal=iptal]{border-left-color:var(--hata)}
.ag-eylem .ag-bas-eylem{justify-content:flex-start}
.ag-eylem .ag-cikti{margin-top:var(--a-3)}
.ag-eylem-alt{margin-top:var(--a-4);padding-top:var(--a-3);border-top:1px solid var(--cizgi)}
.ag-bolum>h3+.ag-eylem-alt,.ag-bolum>h3+.ag-eylem-alt[hidden]+.ag-eylem-alt{margin-top:0;padding-top:0;border-top:0}
.ag-eylem-alt h4{margin:0 0 var(--a-2);font:500 var(--fs-2) var(--yazi-ust);color:var(--metin-3)}
.ag-eylem-not{margin:var(--a-3) 0 0;font-size:var(--fs-2);line-height:1.5;color:var(--metin-3)}
.ag-eylem-not b{color:var(--metin-2);font-weight:500}
.ag-pencere .ag-uyari small{display:block;color:var(--metin-2);margin-top:2px;font-size:var(--fs-2)}

/* düğme, girdi, not (pencerenin ortak parçaları) */
.ag-btn{display:inline-flex;align-items:center;justify-content:center;gap:var(--a-2);min-height:var(--dokunma);padding:0 var(--a-3);border-radius:var(--r-2);border:1px solid var(--cizgi-2);
  background:transparent;color:var(--metin);font:500 var(--fs-3)/1 var(--yazi-ust);cursor:pointer;white-space:nowrap;
  transition:background var(--sure) var(--egri),border-color var(--sure) var(--egri),color var(--sure) var(--egri)}
.ag-btn:hover{background:var(--yuzey-3);border-color:var(--cizgi-3)}
.ag-btn:disabled{opacity:.45;cursor:default;background:transparent}
.ag-btn.ana{background:var(--vurgu);border-color:var(--vurgu);color:var(--vurgu-ustu);font-weight:600}
.ag-btn.ana:hover{background:color-mix(in srgb,var(--vurgu) 86%,#fff)}
.ag-btn.tehlikeli{border-color:var(--hata-orta);color:var(--hata)}
.ag-btn.tehlikeli:hover{background:var(--hata-zayif);border-color:var(--hata)}
.ag-btn.tehlikeli.ana{background:var(--hata);border-color:var(--hata);color:var(--hata-ustu)}
.ag-girdi{flex:1 1 180px;min-width:0;min-height:var(--dokunma);background:var(--yuzey-2);border:1px solid var(--cizgi-2);border-radius:var(--r-2);color:var(--metin);
  font:var(--fs-4) var(--yazi-govde);padding:0 var(--a-3);outline:none;transition:border-color var(--sure) var(--egri)}
.ag-girdi:focus{border-color:var(--vurgu)}
.ag-not{flex-basis:100%;font-size:var(--fs-2);color:var(--hata);overflow-wrap:anywhere}
.ag-not:empty{display:none}
.ag-not.iyi{color:var(--iyi)}
.ag-not.ipucu{color:var(--metin-3)}
.ag-duzen{display:flex;gap:var(--a-2);align-items:center;flex-wrap:wrap;min-width:0}
.ag-hassas{display:inline-flex;align-items:center;gap:var(--a-2);font:500 var(--fs-2) var(--yazi-ust);color:var(--metin-2)}
.ag-hassas select,.ag-sec{min-height:var(--dokunma);background:var(--yuzey-2);color:var(--metin);border:1px solid var(--cizgi-2);border-radius:var(--r-2);font:var(--fs-3) var(--yazi-govde);padding:0 var(--a-2)}
.ag-etiket{display:inline-flex;align-items:center;height:20px;padding:0 7px;border:1px solid var(--vurgu-orta);border-radius:var(--r-1);
  font:600 10px/1 var(--yazi-ust);letter-spacing:var(--harf-etiket);text-transform:uppercase;color:var(--vurgu);white-space:nowrap}
.ag-etiket.ag-yalniz{border-color:var(--uyari-orta);color:var(--uyari)}
.ag-etiket[hidden]{display:none}
.ag-nokta{width:8px;height:8px;border-radius:50%;flex:none;background:var(--metin-3)}
[data-durum=cevrimici] .ag-nokta{background:var(--iyi)}
[data-durum=iptal] .ag-nokta{background:var(--hata)}

/* liste görünümü */
.ag-surumler{display:flex;flex-wrap:wrap;gap:var(--a-1) var(--a-4);margin:0 0 var(--a-3);font-size:var(--fs-2);color:var(--metin-3)}
.ag-surumler:empty{display:none}
.ag-surumler b{font-weight:500;color:var(--metin-2);font-variant-numeric:tabular-nums}
.ag-surumler .uyari,.ag-surumler .uyari b{color:var(--uyari)}
.ag-arac{display:flex;gap:var(--a-2);align-items:center;margin:0 0 var(--a-3);flex-wrap:wrap}
.ag-sonolay{flex:1 1 200px;min-width:0;font-size:var(--fs-2);color:var(--metin-3);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;text-align:right}
.ag-liste{display:flex;flex-direction:column;gap:6px}
.ag-bos{color:var(--metin-3);font-size:var(--fs-3);padding:var(--a-6) 0;text-align:center}
.ag-satir{position:relative;width:100%;display:grid;align-items:center;column-gap:var(--a-3);row-gap:3px;text-align:left;
  grid-template-columns:8px minmax(0,1fr) auto;grid-template-areas:"nokta ad zaman" ". alt izin";
  min-height:52px;padding:7px var(--a-3);border:0;border-radius:var(--r-2);background:none;color:var(--metin);
  font:var(--fs-3) var(--yazi-govde);cursor:pointer;transition:background var(--sure) var(--egri)}
.ag-satir:hover{background:var(--yuzey-2)}
.ag-satir[aria-current=true]{background:var(--vurgu-zayif)}
.ag-satir[aria-current=true]::before{content:"";position:absolute;left:0;top:10px;bottom:10px;width:3px;border-radius:2px;background:var(--vurgu)}
.ag-satir .ag-nokta{grid-area:nokta}
.ag-s-ad{grid-area:ad;display:flex;align-items:center;gap:var(--a-2);min-width:0}
.ag-s-ad>span:first-child{font:600 var(--fs-3)/1.3 var(--yazi-ust);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;min-width:0}
.ag-s-ad .ag-etiket{height:17px;padding:0 5px;font-size:9px}
.ag-s-alt{grid-area:alt;display:flex;align-items:center;gap:var(--a-2);min-width:0;font-size:var(--fs-2);color:var(--metin-3);white-space:nowrap;overflow:hidden}
.ag-s-sistem{overflow:hidden;text-overflow:ellipsis}
.ag-s-surum{display:inline-flex;align-items:center;gap:5px;font-variant-numeric:tabular-nums;white-space:nowrap}
.ag-s-surum::before{content:"";width:6px;height:6px;border-radius:50%;background:var(--metin-3);flex:none}
.ag-s-surum[data-renk=yesil]::before{background:var(--iyi)}
.ag-s-surum[data-renk=sari]::before{background:var(--uyari)}
.ag-s-surum[data-renk=kirmizi]{color:var(--hata)}.ag-s-surum[data-renk=kirmizi]::before{background:var(--hata)}
.ag-s-izin{grid-area:izin;display:flex;gap:3px;justify-self:end}
.ag-s-izin b{display:grid;place-items:center;width:17px;height:17px;border-radius:var(--r-1);border:1px dashed var(--cizgi-3);font:600 9.5px/1 var(--yazi-ust);color:var(--metin-3)}
.ag-s-izin b[data-acik="1"]{border:1px solid var(--vurgu-orta);background:var(--vurgu-zayif);color:var(--vurgu)}
.ag-s-izin b.yok{display:none}
.ag-s-zaman{grid-area:zaman;font-size:var(--fs-2);color:var(--metin-3);white-space:nowrap;text-align:right}
.ag-satir[data-durum=cevrimici] .ag-s-zaman{color:var(--iyi)}
.ag-satir[data-durum=cevrimdisi] .ag-s-ad>span:first-child{color:var(--metin-2)}
.ag-satir[data-durum=iptal]{opacity:.7}
.ag-kart{border:1px solid var(--cizgi);border-radius:var(--r-2);background:var(--yuzey-2);padding:var(--a-3) var(--a-4);min-width:0}
.ag-kart[data-durum=cevrimdisi]>.ag-bas,.ag-kart[data-durum=cevrimdisi]>.ag-meta{opacity:.75}
.ag-bas{display:flex;align-items:center;gap:var(--a-2);min-width:0;flex-wrap:wrap}
.ag-ad{font:600 var(--fs-4) var(--yazi-ust);color:var(--metin);min-width:0;overflow-wrap:anywhere}
.ag-durum{margin-left:auto;font-size:var(--fs-2);color:var(--metin-3);white-space:nowrap}
[data-durum=cevrimici] .ag-durum{color:var(--iyi)}
.ag-meta{margin-top:var(--a-1);font-size:var(--fs-3);color:var(--metin-2);overflow-wrap:anywhere}
.ag-surum{display:inline-flex;align-items:center;height:22px;padding:0 var(--a-2);border:1px solid var(--cizgi-2);border-radius:var(--r-1);font:500 var(--fs-2)/1 var(--yazi-govde);
  color:var(--metin-2);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:100%;font-variant-numeric:tabular-nums}
.ag-surum[data-renk=yesil]{color:var(--iyi);border-color:color-mix(in srgb,var(--iyi) 45%,transparent);background:var(--iyi-zayif)}
.ag-surum[data-renk=sari]{color:var(--uyari);border-color:var(--uyari-orta);background:var(--uyari-zayif)}
.ag-surum[data-renk=kirmizi]{color:var(--hata);border-color:var(--hata-orta);background:var(--hata-zayif)}
.ag-iptaller{flex:none;margin-top:var(--a-3);border-top:1px solid var(--cizgi);padding-top:var(--a-1)}
.ag-iptaller summary{cursor:pointer;font:600 var(--fs-1) var(--yazi-ust);letter-spacing:var(--harf-etiket);text-transform:uppercase;color:var(--metin-3);padding:var(--a-2) var(--a-3);
  min-height:var(--dokunma);display:flex;align-items:center;gap:var(--a-3);list-style:none}
.ag-iptaller summary::-webkit-details-marker{display:none}
.ag-iptaller summary::before{content:"";width:6px;height:6px;border-right:1.5px solid currentColor;border-bottom:1.5px solid currentColor;transform:rotate(-45deg);transition:transform var(--sure) var(--egri)}
.ag-iptaller[open] summary::before{transform:rotate(45deg)}
.ag-iptaller .ag-liste{margin-top:var(--a-1)}
.ag-ipucu{margin:var(--a-4) 0 0;padding-top:var(--a-3);border-top:1px solid var(--cizgi);font-size:var(--fs-3);color:var(--metin-3)}
.ag-ipucu b{color:var(--metin-2);font-weight:500}
.ag-tvler{margin-top:0}
.ag-tvler h3,.ag-ekle h3{margin:0;font:600 var(--fs-1)/1.4 var(--yazi-ust);letter-spacing:var(--harf-etiket);text-transform:uppercase;color:var(--metin-2)}
.ag-tv-ust{display:flex;align-items:center;gap:var(--a-2);flex-wrap:wrap;margin:0 0 var(--a-2)}
.ag-tv-ust h3{flex:1 1 auto}
.ag-tv-bos{padding:var(--a-2) 0;text-align:left}
.ag-kisayol{display:flex;flex-wrap:wrap;align-items:center;gap:6px}
.ag-kisayol[hidden]{display:none}
.ag-kisayol .ag-not{flex-basis:100%;margin-top:2px}
.ag-tv-kart .ag-tv-tuslar{margin-top:var(--a-2)}
.ag-tv-kart .ag-tv-tuslar .ag-btn{min-width:40px}
.ag-tv-kart>.ag-not{margin-top:6px}
.ag-tv-ekle .ag-tv-tara{margin-top:var(--a-2)}
.ag-tv-tara .ag-hassas{flex:1 1 220px;min-width:0}
.ag-tv-tara .ag-hassas select{flex:1 1 auto;min-width:0;max-width:100%}
.ag-tv-ekle .ag-uyarilar,.ag-tv-ekle .ag-liste{margin-top:var(--a-2)}
.ag-tv-bulunan .ag-duzen{margin-top:var(--a-2)}
.ag-tv-bulunan>.ag-not{margin-top:6px}
.ag-tv-bekle{margin-top:var(--a-2);border:1px solid var(--uyari-orta);border-radius:var(--r-2);background:var(--uyari-zayif);padding:var(--a-2) var(--a-3);font-size:var(--fs-3);
  line-height:1.5;color:var(--metin);overflow-wrap:anywhere}
.ag-tv-bekle b{color:var(--uyari)}
.ag-tv-bekle .ag-sure{display:block;margin-top:var(--a-1);color:var(--uyari)}
.ag-uyarilar{list-style:none;margin:0;padding:0;display:grid;gap:6px}
.ag-uyarilar:empty{display:none}
.ag-uyarilar li{font-size:var(--fs-3);color:var(--uyari);padding-left:16px;position:relative;line-height:1.45}
.ag-uyarilar li::before{content:"";position:absolute;left:2px;top:7px;width:6px;height:6px;border-radius:50%;background:currentColor}
.ag-uyarilar li.bilgi{color:var(--metin-2)}
.ag-uyarilar li.hata{color:var(--hata)}

/* ajan ekle */
.ag-ekle{border:1px solid var(--cizgi-2);border-radius:var(--r-3);background:var(--yuzey-2);padding:var(--a-4);margin-bottom:var(--a-3)}
.ag-ekle h3{margin-bottom:var(--a-3)}
.ag-ekle label{display:block;font-size:var(--fs-3);color:var(--metin-2);margin-bottom:6px}
.ag-ekle p{margin:var(--a-2) 0 0;font-size:var(--fs-3);color:var(--metin-3);line-height:1.5}
.ag-ekle p code{font:var(--fs-2) var(--yazi-mono);color:var(--metin)}
.ag-kod{display:flex;align-items:center;gap:var(--a-2) var(--a-4);flex-wrap:wrap;margin:0 0 var(--a-2)}
.ag-kod b{font:600 clamp(26px,7vw,36px)/1.1 var(--yazi-mono);letter-spacing:.14em;color:var(--metin);white-space:nowrap}
.ag-kod b span+span{margin-left:.5em}
.ag-sure{font-size:var(--fs-3);color:var(--metin-2);font-variant-numeric:tabular-nums}
.ag-sure.az{color:var(--uyari)}
.ag-komut{margin-top:var(--a-3);min-width:0}
.ag-komut>div{display:flex;justify-content:space-between;align-items:center;gap:var(--a-2);font-size:var(--fs-2);color:var(--metin-2);margin-bottom:6px}
.ag-komut pre{margin:0;padding:var(--a-2) var(--a-3);background:var(--zemin);border:1px solid var(--cizgi);border-radius:var(--r-1);font:var(--fs-2)/1.55 var(--yazi-mono);
  color:var(--metin);white-space:pre-wrap;overflow-wrap:anywhere;max-width:100%}
.ag-ekle .ag-son{display:flex;gap:var(--a-2);flex-wrap:wrap;margin-top:var(--a-3)}

/* ayrıntı görünümü */
.ag-ayrinti{display:flex;flex-direction:column;gap:var(--a-3)}
.ag-ayrinti>.ag-kart{display:contents}
.ag-bolum{border:1px solid var(--cizgi);border-radius:var(--r-3);background:var(--yuzey-2);padding:var(--a-4)}
.ag-bolum[hidden]{display:none}
.ag-bolum>h3{display:flex;align-items:baseline;gap:var(--a-3);margin:0 0 var(--a-3);font:600 var(--fs-1)/1.4 var(--yazi-ust);letter-spacing:var(--harf-etiket);text-transform:uppercase;color:var(--metin-2)}
.ag-bolum>h3 small{margin-left:auto;font:400 var(--fs-2) var(--yazi-govde);letter-spacing:0;text-transform:none;color:var(--metin-3);text-align:right}
.ag-bolum.ag-bas-kart{display:flex;flex-wrap:wrap;align-items:flex-start;gap:var(--a-3) var(--a-4)}
.ag-kimlik{flex:1 1 320px;min-width:0}
.ag-baslik{display:flex;align-items:center;flex-wrap:wrap;gap:var(--a-2) var(--a-3);margin:0;font:600 var(--fs-6)/1.25 var(--yazi-baslik);color:var(--metin)}
.ag-baslik .ag-ad{font:inherit}
.ag-baslik .ag-nokta{width:10px;height:10px}
.ag-kimlik .ag-meta{margin-top:6px}
.ag-ozellik{display:flex;flex-wrap:wrap;align-items:center;gap:6px var(--a-2);margin-top:var(--a-3)}
.ag-ozellik .ag-durum{margin-left:0;font-size:var(--fs-3)}
.ag-cip{display:inline-flex;align-items:center;height:22px;padding:0 var(--a-2);border:1px solid var(--cizgi-2);border-radius:var(--r-1);font-size:var(--fs-2);color:var(--metin-2);white-space:nowrap}
.ag-cip:empty{display:none}
.ag-bas-eylem{display:flex;flex-wrap:wrap;gap:var(--a-2);justify-content:flex-end}
.ag-bas-kart>.ag-duzen{flex-basis:100%}
.ag-guncelleme-hata{color:var(--hata)}
.ag-cikti{flex-basis:100%;border:1px solid var(--cizgi);border-radius:var(--r-2);background:var(--zemin);padding:var(--a-2) var(--a-3)}
.ag-cikti pre{margin:0;font:var(--fs-1)/1.5 var(--yazi-mono);color:var(--metin-2);white-space:pre-wrap;overflow-wrap:anywhere;max-height:150px;overflow-y:auto}
.ag-cikti pre:empty{display:none}
.ag-sonuc{font:600 var(--fs-3) var(--yazi-ust);color:var(--vurgu);margin-top:var(--a-1)}
.ag-cikti[data-durum=tamam] .ag-sonuc{color:var(--iyi)}
.ag-cikti[data-durum=hata] .ag-sonuc{color:var(--hata)}
/* izinler: satır başına ad + tek satır açıklama + cihazdaki durum, sağda anahtar */
.ag-izin-satir{display:flex;align-items:center;gap:var(--a-4);padding:var(--a-3) 0;border-top:1px solid var(--cizgi)}
.ag-bolum>h3+.ag-izin-satir,.ag-izin-satir:first-of-type{border-top:0;padding-top:0}
.ag-izin-yazi{flex:1;min-width:0;display:flex;flex-direction:column;gap:2px}
.ag-izin-yazi b{font:600 var(--fs-4) var(--yazi-ust);color:var(--metin)}
.ag-izin-yazi span{font-size:var(--fs-3);color:var(--metin-2)}
.ag-izin-yazi .ag-izin-durum{font-size:var(--fs-2);color:var(--metin-3)}
.ag-izin-yazi .ag-izin-durum:empty{display:none}
.ag-izin-satir.etkisiz .ag-izin-yazi b{color:var(--metin-2)}
/* alkış mikrofonu (2026-12-01): uzun aygıt adları seçimde kısalır; "ses vermiyor" uyarısı uyarı renginde */
.ag-mik-sec{max-width:min(48%,280px);text-overflow:ellipsis}
.ag-izin-yazi .ag-mik-uyari{font-size:var(--fs-3);font-weight:600;color:var(--uyari)}
.ag-anahtar{position:relative;flex:none;width:44px;height:24px;margin:8px 0;border-radius:12px;border:1px solid var(--cizgi-3);background:var(--yuzey-1);cursor:pointer;padding:0;
  transition:background var(--sure) var(--egri),border-color var(--sure) var(--egri)}
.ag-anahtar::after{content:"";position:absolute;top:3px;left:3px;width:16px;height:16px;border-radius:50%;background:var(--metin-2);transition:transform var(--sure) var(--egri),background var(--sure) var(--egri)}
.ag-anahtar[aria-checked=true]{background:var(--vurgu);border-color:var(--vurgu)}
.ag-anahtar[aria-checked=true]::after{transform:translateX(20px);background:var(--vurgu-ustu)}
.ag-anahtar:disabled{opacity:.45;cursor:default}
.ag-izin-not{margin:var(--a-2) 0 0;font-size:var(--fs-2);color:var(--metin-3)}
.ag-izin-not:empty{display:none}
/* yetenekler */
.ag-yetenekler{display:grid;grid-template-columns:max-content 1fr;gap:var(--a-2) var(--a-4);margin:0;align-items:baseline}
.ag-yetenekler dt{font:500 var(--fs-3) var(--yazi-ust);color:var(--metin-2)}
.ag-yetenekler dd{margin:0;display:flex;flex-wrap:wrap;gap:6px}
.ag-yetenekler dd span{display:inline-flex;align-items:center;height:24px;padding:0 var(--a-2);border:1px solid var(--cizgi-2);border-radius:var(--r-1);font-size:var(--fs-2);color:var(--metin)}
.ag-yetenekler:empty::before{content:"Ajan yetenek bildirmedi.";grid-column:1/-1;font-size:var(--fs-3);color:var(--metin-3)}
/* cihaz: ağ arayüzleri (IP/MAC tek tıkla kopyalanır) */
.ag-aglar{width:100%;border-collapse:collapse;font-size:var(--fs-3)}
.ag-aglar th{text-align:left;font:500 var(--fs-2) var(--yazi-ust);color:var(--metin-3);padding:0 var(--a-3) var(--a-2) 0;white-space:nowrap}
.ag-aglar td{padding:var(--a-1) var(--a-3) var(--a-1) 0;border-top:1px solid var(--cizgi);vertical-align:middle;color:var(--metin-2)}
.ag-aglar td:first-child{color:var(--metin);font-weight:500}
.ag-kopya{display:inline-flex;align-items:center;gap:6px;min-height:32px;padding:0 var(--a-2);margin-left:calc(-1 * var(--a-2));border:1px solid transparent;border-radius:var(--r-1);
  background:none;color:var(--metin);font:var(--fs-3) var(--yazi-mono);cursor:copy;white-space:nowrap;transition:background var(--sure) var(--egri),border-color var(--sure) var(--egri)}
.ag-kopya:hover{background:var(--yuzey-3);border-color:var(--cizgi-2)}
.ag-kopya::after{content:"";width:12px;height:12px;flex:none;opacity:0;background:currentColor;
  -webkit-mask:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 16 16' fill='none' stroke='black' stroke-width='1.6'%3E%3Crect x='5.5' y='5.5' width='8' height='8' rx='1.5'/%3E%3Cpath d='M10.5 5.5V3.5a1 1 0 0 0-1-1h-6a1 1 0 0 0-1 1v6a1 1 0 0 0 1 1h2'/%3E%3C/svg%3E") center/contain no-repeat;
  mask:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 16 16' fill='none' stroke='black' stroke-width='1.6'%3E%3Crect x='5.5' y='5.5' width='8' height='8' rx='1.5'/%3E%3Cpath d='M10.5 5.5V3.5a1 1 0 0 0-1-1h-6a1 1 0 0 0-1 1v6a1 1 0 0 0 1 1h2'/%3E%3C/svg%3E") center/contain no-repeat}
.ag-kopya:hover::after,.ag-kopya:focus-visible::after{opacity:.7}
.ag-kopya[data-durum=tamam]{color:var(--iyi)}
.ag-kopya[data-durum=tamam]::after{opacity:0}
.ag-aglar caption{caption-side:top;text-align:left;margin:0}
.ag-alt-baslik{margin:var(--a-4) 0 var(--a-2);font:500 var(--fs-2) var(--yazi-ust);color:var(--metin-3)}
.ag-tablo-kap{overflow-x:auto}
/* televizyonlar (ayrıntıda özet) */
.ag-tv-ozet{list-style:none;margin:0;padding:0}
.ag-tv-ozet li{display:flex;align-items:center;gap:var(--a-3);padding:var(--a-2) 0;border-top:1px solid var(--cizgi);font-size:var(--fs-3)}
.ag-tv-ozet li:first-child{border-top:0;padding-top:0}
.ag-tv-ozet li b{font:600 var(--fs-4) var(--yazi-ust);color:var(--metin)}
.ag-tv-ozet li span{color:var(--metin-2);min-width:0;flex:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
/* son olaylar: zaman çizgisi */
.ag-zaman{list-style:none;margin:0;padding:0}
.ag-zaman li{position:relative;display:grid;grid-template-columns:64px 1fr;gap:var(--a-3);padding:0 0 var(--a-3);font-size:var(--fs-3);color:var(--metin)}
.ag-zaman li::before{content:"";position:absolute;left:71px;top:7px;width:7px;height:7px;border-radius:50%;background:var(--metin-3)}
.ag-zaman li::after{content:"";position:absolute;left:74px;top:16px;bottom:-2px;width:1px;background:var(--cizgi)}
.ag-zaman li:last-child{padding-bottom:0}.ag-zaman li:last-child::after{display:none}
.ag-zaman li[data-tur=iyi]::before{background:var(--iyi)}.ag-zaman li[data-tur=hata]::before{background:var(--hata)}.ag-zaman li[data-tur=uyari]::before{background:var(--uyari)}
.ag-zaman time{color:var(--metin-3);font-variant-numeric:tabular-nums;text-align:right;white-space:nowrap}
.ag-zaman span{padding-left:var(--a-5)}
.ag-zaman:empty::before{content:"Bu sayfa açıldığından beri olay yok.";font-size:var(--fs-3);color:var(--metin-3)}
/* tehlikeli bölge: ayrı ve sakin; geri alınamayan işler burada */
.ag-tehlike-satir{display:flex;align-items:center;gap:var(--a-4);padding:var(--a-3) 0;border-top:1px solid var(--cizgi)}
.ag-tehlike-satir:first-of-type{border-top:0;padding-top:0}
.ag-tehlike-satir>div{flex:1;min-width:0;display:flex;flex-direction:column;gap:2px}
.ag-tehlike-satir b{font:600 var(--fs-4) var(--yazi-ust);color:var(--metin)}
.ag-tehlike-satir span{font-size:var(--fs-3);color:var(--metin-2)}
.ag-onay{margin-top:var(--a-3);border:1px solid var(--hata-orta);border-radius:var(--r-2);background:var(--hata-zayif);padding:var(--a-3)}
.ag-onay p{margin:0 0 var(--a-2);font-size:var(--fs-3);line-height:1.5}
.ag-onay p b{color:var(--metin);font-family:var(--yazi-mono)}
.ag-elle{margin:0 0 var(--a-2);display:flex;flex-direction:column;gap:var(--a-1)}
.ag-elle .ag-elle-ust{display:flex;align-items:center;justify-content:space-between;gap:var(--a-2);font-size:var(--fs-2);color:var(--metin-2)}
.ag-elle pre{margin:0;border:1px solid var(--cizgi);border-radius:var(--r-2);background:var(--zemin);padding:var(--a-2) var(--a-3);
  font:var(--fs-1)/1.5 var(--yazi-mono);color:var(--metin);white-space:pre-wrap;overflow-wrap:anywhere;max-height:200px;overflow-y:auto;user-select:all}
.ag-canli{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0)}

@media (pointer:coarse){.ag-btn,.ag-girdi,.ag-hassas select,.ag-sec,.ag-kopya{min-height:var(--dokunma)}}
@media (max-width:760px){
  /* telefon: başlıktaki düğme yazı yerine simge gösterir, sayı yanında */
  .ag-dugme .ag-yazi{display:none}.ag-dugme svg{display:block;width:16px;height:16px}
  .ag-ofis{display:none}
  .ag-sayfa[data-gorunum=bolum] #agBaslik{display:none}
  .ag-satir{min-height:60px;padding:var(--a-2) var(--a-6) var(--a-2) var(--a-2);border-radius:0;border-bottom:1px solid var(--cizgi)}
  .ag-satir::after{content:"";position:absolute;right:10px;top:50%;width:8px;height:8px;margin-top:-5px;border-right:2px solid var(--metin-3);border-top:2px solid var(--metin-3);transform:rotate(45deg)}
  .ag-satir[aria-current=true]{background:none}.ag-satir[aria-current=true]::before{display:none}
  .ag-s-ad>span:first-child{font-size:var(--fs-4)}
  .ag-suz{padding:0 12px}
  .ag-grup-ad{margin-top:var(--a-4)}
  .ag-pane-ust h3{font-size:var(--fs-5)}
  .ag-pencere .ag-uyari{margin:var(--a-2) var(--a-3) 0}
  .ag-ofis-kart{flex-wrap:wrap}
  .ag-durumlar{grid-template-columns:1fr 1fr}
  .ag-btn{min-height:var(--dokunma);flex:1 1 auto}
  .ag-arac .ag-btn{flex:0 0 auto}
  .ag-sonolay{flex-basis:100%;text-align:left}
  .ag-girdi{min-height:var(--dokunma);font-size:16px;flex-basis:100%}
  .ag-duzen .ag-btn{flex:1 1 40%}
  .ag-bolum>h3{flex-wrap:wrap}.ag-bolum>h3 small{margin-left:0;text-align:left;flex-basis:100%}
  .ag-bolum{padding:var(--a-3) var(--a-4)}
  .ag-baslik{font-size:18px}
  .ag-bas-eylem{justify-content:flex-start;flex-basis:100%}
  .ag-yetenekler{grid-template-columns:1fr;gap:var(--a-1)}
  .ag-yetenekler dd{margin-bottom:var(--a-2)}
  .ag-tehlike-satir{flex-wrap:wrap}.ag-tehlike-satir .ag-btn{flex:0 0 auto}
  .ag-tv-tara .ag-hassas{flex-basis:100%}
  .ag-tv-tara .ag-hassas select{min-height:var(--dokunma);font-size:16px}
  .ag-tv-ust .ag-btn{flex:0 0 auto}
  .ag-kisayol .ag-btn{flex:1 1 30%}
}
@media (min-width:761px) and (max-width:1020px){.ag-pencere .ay-govde{grid-template-columns:264px minmax(0,1fr)}.ag-ofis span{display:none}}
`;
document.head.append(stil);

// ---------- sürüm rozeti ----------
// SURUM-SAF-BAS (saf işlevler; tarayıcıya ve sayfa durumuna bağımlı değil, node'da sınanır: sunucu/posta/ag_surum.test.mjs)
const GUNCELLEME_BASARISIZ = ['reddedildi', 'geri_alindi', 'hata'];
const GUNCELLEME_DURUM = { guncel: 'güncel', uygulaniyor: 'güncelleniyor', ertelendi: 'ertelendi', var: 'yeni sürüm var', kapali: 'güncelleme kapalı',
  reddedildi: 'reddedildi', hata: 'hata', onay_bekliyor: 'onay bekliyor', geri_alindi: 'geri alındı' };
// Sürümü ajan akışından bağımsız uç (televizyon uygulaması, tv-x.y.z; protokol.AyriSurumluMu): bildirimle karşılaştırılmaz,
// güncelleme sayımlarına girmez (2026-12-02; güncellemesi maestro-ajan tv kur)
const GUNCELLEME_AYRI = 'ayrı (tv kur)';
function ayriSurumlu(a) {
  const b = (a && a.bilgi) || {};
  return b.os === 'android' || !!b.android || /^tv-/.test(String((a && a.surum) || ''));
}
// maestro-ajan liste'nin GÜNCELLEME sütunu: sunucu/komut/guncelle.go guncellemeSutunu ile birebir (ajan, yayındaki bildirim)
function guncellemeSutunu(a, b) {
  if (ayriSurumlu(a)) return GUNCELLEME_AYRI;
  const g = (a && a.bilgi && a.bilgi.guncelleme) || null;
  if (g && g.kapali) return 'kapalı';
  if (!b || !b.var) return g && g.durum ? g.durum : '-';
  if ((a && a.surum) === b.surum) return g && g.durum === 'onay_bekliyor' ? 'onay bekliyor' : 'güncel';
  let s = '→ ' + b.surum;
  if (!g) s += ' (elle kur)';
  else if (g.kip === 'konsol') s += ' (konsol kipi)';
  else if (['ertelendi', 'reddedildi', 'geri_alindi', 'hata'].includes(g.durum)) s += ' (' + g.durum + ')';
  return s;
}
// Kart rozeti: { renk: yesil | sari | gri | kirmizi, metin, neden } — yalnız merkezin bildirdiği alanlardan (sütun + durum)
function surumRozeti(a, b) {
  const g = (a && a.bilgi && a.bilgi.guncelleme) || null, sutun = guncellemeSutunu(a, b), surum = (a && a.surum) || '?';
  const cevrimdisi = !(a && a.cevrimici);
  if (a && a.durum === 'iptal') return { renk: 'gri', metin: 'iptal · son sürüm ' + surum, neden: '' };
  const basarisiz = g && GUNCELLEME_BASARISIZ.includes(g.durum) && sutun !== 'güncel' && sutun !== 'kapalı';
  if (basarisiz) {
    const hedef = sutun.startsWith('→') ? sutun.split(' (')[0] + ' ' : '';
    return { renk: 'kirmizi', metin: 'güncelleme başarısız ' + hedef + '(' + (GUNCELLEME_DURUM[g.durum] || g.durum) + ')' + (cevrimdisi ? ' · çevrimdışı' : ''),
      neden: String(g.son_hata || '') };
  }
  if (cevrimdisi) return { renk: 'gri', metin: 'çevrimdışı (son sürüm ' + surum + ')', neden: '' };
  if (sutun === GUNCELLEME_AYRI) return { renk: 'gri', metin: 'uygulama ' + surum + ' · ayrı güncellenir (tv kur)', neden: '' };
  if (sutun === 'kapalı') return { renk: 'gri', metin: 'güncelleme kapalı', neden: '' };
  if (sutun === 'güncel' || sutun === 'guncel') return { renk: 'yesil', metin: 'güncel', neden: '' };
  if (sutun === 'onay bekliyor' || sutun === 'onay_bekliyor') return { renk: 'sari', metin: 'onay bekliyor', neden: '' };
  if (sutun.startsWith('→')) {
    const elle = sutun.endsWith('(elle kur)') || sutun.endsWith('(konsol kipi)');
    return { renk: 'sari', metin: (elle ? 'güncelleme var ' : 'güncelleniyor ') + sutun, neden: '' };
  }
  if (sutun === '-') return { renk: 'gri', metin: 'güncelleme durumu yok', neden: '' };
  return { renk: sutun === 'uygulaniyor' || sutun === 'ertelendi' || sutun === 'var' ? 'sari' : 'gri', metin: GUNCELLEME_DURUM[sutun] || sutun, neden: '' };
}
// Kenar çubuğu "Altyapı" özeti (sunucu/posta/altyapi_ozet.test.mjs): rozet kuralı yukarıdakinin AYNISI (yeniden yazılmaz).
// Ajan satırı: "çevrimiçi/toplam"; durum sınıfı iyi (hepsi çevrimiçi) | soluk (bazısı çevrimdışı ya da ajan yok) | uyari (bir
// ajanda güncelleme başarısız/geri alındı); ipucu: yayındaki sürümde olmayan ajanlar ("1 ajan güncelleniyor" ...).
function ajanOzeti(ajanlar, yayinda) {
  const l = (Array.isArray(ajanlar) ? ajanlar : []).filter((a) => a && a.durum !== 'iptal');
  const n = l.filter((a) => a.cevrimici).length;
  const say = { basarisiz: 0, guncelleniyor: 0, onay: 0, elle: 0, eski: 0 };
  for (const a of l) {
    const r = surumRozeti(a, yayinda);
    if (r.renk === 'kirmizi') say.basarisiz++;
    else if (r.metin.startsWith('güncelleniyor')) say.guncelleniyor++;
    else if (r.metin.startsWith('onay bekliyor')) say.onay++;
    else if (r.metin.startsWith('güncelleme var')) say.elle++;
    else if (!a.cevrimici && guncellemeSutunu(a, yayinda).startsWith('→')) say.eski++;
  }
  const parcalar = [[say.basarisiz, 'güncelleme başarısız'], [say.guncelleniyor, 'güncelleniyor'], [say.onay, 'güncelleme onay bekliyor'],
    [say.elle, 'güncelleme var (elle)'], [say.eski, 'eski sürümde (çevrimdışı)']].filter(([k]) => k > 0).map(([k, m]) => k + ' ajan ' + m);
  const sinif = say.basarisiz > 0 ? 'uyari' : l.length > 0 && n === l.length ? 'iyi' : 'soluk';
  return { metin: n + '/' + l.length, sinif, ipucu: parcalar.join(', '), basarisiz: say.basarisiz > 0 };
}
// /api/ag/ozet yanıtından kenar çubuğu satırları: [{ ad, deger, sinif: iyi | soluk | uyari | kotu, ipucu, tikla }]
function altyapiSatirlari(o) {
  const s = [];
  if (!o || typeof o !== 'object' || !o.merkez) return s;
  const acik = o.merkez.erisim === true, y = acik ? o.yayinda : null, m = o.masa || {}, posta = m.posta === true;
  if (acik) {
    if (y && y.var) s.push({ ad: 'Yayındaki sürüm', deger: String(y.surum || '?'), sinif: y.suresi_doldu ? 'uyari' : 'iyi',
      ipucu: y.suresi_doldu ? 'Yayındaki sürüm bildiriminin süresi dolmuş: ajanlar reddeder, yeni sürüm yayımlayın' : 'Yayındaki imzalı ajan sürümü' + (y.sira ? ' (sıra ' + y.sira + ')' : ''), tikla: false });
    else s.push({ ad: 'Yayındaki sürüm', deger: 'yok', sinif: 'soluk', ipucu: 'Merkezde geçerli sürüm bildirimi yok', tikla: false });
    s.push({ ad: 'Merkez', deger: String(o.merkez.surum || '?'), sinif: 'iyi', ipucu: 'Merkezin sürümü', tikla: false });
  } else s.push({ ad: 'Merkez', deger: 'ulaşılamıyor', sinif: 'kotu', ipucu: o.merkez.neden || 'Merkez yanıt vermiyor', tikla: false });
  if (o.panel) s.push({ ad: 'Panel', deger: String(o.panel), sinif: 'iyi', ipucu: 'panel.py + masa.py yapı işareti', tikla: false });
  if (acik && o.ajan && typeof o.ajan === 'object') {
    const a = ajanOzeti(o.ajan.liste, y);
    s.push({ ad: 'Ajanlar', deger: a.metin, sinif: a.sinif, ipucu: 'Ajanlar penceresini aç', tikla: true });
    if (a.ipucu) s.push({ ad: 'Güncelleme', deger: a.ipucu, sinif: a.basarisiz ? 'uyari' : 'soluk', ipucu: 'Ajanlar penceresini aç', tikla: true });
  } else s.push({ ad: 'Ajanlar', deger: 'bilinmiyor', sinif: 'soluk', ipucu: 'Merkeze ulaşılamadığı için ajan durumu bilinmiyor', tikla: true });
  const adlar = [...new Set((Array.isArray(m.ajanlar) ? m.ajanlar : []).map(String))];
  const bag = Number.isInteger(m.baglanti) ? m.baglanti : 0;
  s.push({ ad: 'Masa', deger: bag > 0 ? bag + ' açık' + (adlar.length ? ' (' + adlar.join(', ') + ')' : '') : 'bağlantı yok', sinif: bag > 0 ? 'iyi' : 'soluk',
    ipucu: 'Açık masa (sesli masaüstü) bağlantıları', tikla: false });
  s.push({ ad: 'Masa postası', deger: posta ? 'açık' : 'kapalı', sinif: posta ? 'iyi' : 'soluk', ipucu: 'Masadan posta onayı (MAESTRO_MASA_POSTA)', tikla: false });
  const slack = m.slack_dinleyici === true;
  s.push({ ad: 'Slack', deger: slack ? 'bağlı' : 'bağlı değil', sinif: slack ? 'iyi' : posta ? 'uyari' : 'soluk',
    ipucu: slack ? 'Slack dinleyicisi bağlı (masadan posta onayı duyurusu)' : posta ? 'Slack dinleyicisi bağlı değil: masadan posta onayı reddedilir' : 'Slack dinleyicisi bağlı değil', tikla: false });
  return s;
}
// SURUM-SAF-SON
export { ajanOzeti, altyapiSatirlari };

// ---------- kısayollar (Aşama 9.2) ----------
// KISAYOL-SAF-BAS (saf: tablo ve metin; node'da sınanır: sunucu/posta/ag_kisayol.test.mjs)
// Düğme → panelin /api/ag/kisayol ucundaki ad (panel.py AG_KISAYOL ile aynı adlar; sunucu yalnız bunları kabul eder).
// yetenek: ajanın bilgi.yetenekler'inde olması gereken ad (Windows oturum parçası "kisayol" ve "ekran" bildirir).
// Yeni düğme buraya ve AG_KISAYOL'a bir satır eklenerek gelir.
const KISAYOLLAR = [
  { ad: 'kilitle', etiket: 'Kilitle', yetenek: 'oturum', ipucu: 'Oturumu kilitler (Windows+L gibi)' },
  { ad: 'ekran_goruntusu', etiket: 'Ekran görüntüsü', yetenek: 'ekran', ipucu: 'Tek kare alır ve burada gösterir; hiçbir yere kaydedilmez' },
  { ad: 'masaustu_goster', etiket: 'Masaüstü', yetenek: 'kisayol', ipucu: 'Masaüstünü gösterir (bir daha: pencereler geri gelir)' },
  { ad: 'medya_oynat_duraklat', etiket: 'Oynat/duraklat', yetenek: 'kisayol', ipucu: 'Medya oynat/duraklat tuşu' },
  { ad: 'ses_kis', etiket: 'Ses −', yetenek: 'kisayol', ipucu: 'Sesi kısar' },
  { ad: 'ses_ac', etiket: 'Ses +', yetenek: 'kisayol', ipucu: 'Sesi açar (sessizdeyse sessizi kaldırır)' },
  { ad: 'ses_sessiz', etiket: 'Sessiz', yetenek: 'kisayol', ipucu: 'Sessize alır ya da sessizi kaldırır' },
  { ad: 'uygulama_degistir', etiket: 'Uygulama değiştir', yetenek: 'kisayol', ipucu: 'Sıradaki pencereyi öne getirir' },
  { ad: 'ekran_kapat', etiket: 'Ekranı kapat', yetenek: 'kisayol', ipucu: 'Monitörü kapatır; fare ya da tuş açar' },
];
const KISAYOL_HATA = { hiz_siniri: 'Çok sık; biraz bekleyin.', yetenek_yok: 'Ajan bu kısayolu desteklemiyor.', oturum_kilitli: 'Oturum kilitli.',
  cevrimdisi: 'Ajan çevrimdışı.', kullanici_etkin: 'Bilgisayarı biri kullanıyor; durduruldu.', yukseltilmis_pencere: 'Ön plandaki pencere yönetici; Windows engelledi.' };
// Kısayol satırı yalnız çevrimiçi, iptal edilmemiş ve "kisayol" yeteneği bildiren ajanda çıkar; düğmeler yeteneğe göre süzülür.
function kisayolDugmeleri(a, tablo) {
  const b = (a && a.bilgi) || {}, y = Array.isArray(b.yetenekler) ? b.yetenekler : [];
  if (!a || a.durum === 'iptal' || a.cevrimici !== true || !y.includes('kisayol')) return [];
  return (tablo || KISAYOLLAR).filter((k) => y.includes(k.yetenek));
}
function kbYaz(n) { return n >= 1048576 ? (n / 1048576).toFixed(1) + ' MB' : Math.max(1, Math.round(n / 1024)) + ' KB'; }
// Sonuç satırı: panelin yanıtından (tamam, sonuc, neden, kod) kısa Türkçe metin ve durum ('tamam' | 'hata').
function kisayolSonucMetni(ad, j) {
  const k = KISAYOLLAR.find((x) => x.ad === ad), etiket = k ? k.etiket : ad;
  if (!j || !j.tamam) return { durum: 'hata', metin: etiket + ': ' + (KISAYOL_HATA[j && j.kod] || (j && j.neden) || 'yapılamadı') };
  const s = j.sonuc || {};
  if (ad === 'ekran_goruntusu') {
    const g = s.genislik && s.yukseklik ? s.genislik + '×' + s.yukseklik : '';
    return { durum: 'tamam', metin: 'Ekran görüntüsü: ' + [g, s.boyut ? kbYaz(s.boyut) : '', s.monitor_sayisi > 1 ? s.monitor_sayisi + ' monitör' : ''].filter(Boolean).join(' · ') };
  }
  if (ad === 'kilitle') return { durum: 'tamam', metin: 'Oturum kilitlendi.' };
  if (s.ses && typeof s.ses.seviye === 'number') return { durum: 'tamam', metin: 'Ses: ' + (s.ses.sessiz ? 'sessiz (' + s.ses.seviye + ')' : s.ses.seviye) };
  return { durum: 'tamam', metin: etiket + ': tamam' + (s.yontem === 'tus' ? ' (tuş)' : '') + (s.not ? ' · ' + s.not : '') };
}
// KISAYOL-SAF-SON
export { KISAYOLLAR, kisayolDugmeleri, kisayolSonucMetni };

// ---------- ajan izinleri (2026-12-01) ----------
// IZIN-SAF-BAS (saf: tablo ve metin; node'da sınanır: sunucu/posta/ag_izin.test.mjs)
// Sahibinin kararı: her ajanın Maestro'ya söz/komut gönderip gönderemeyeceği merkezde saklanır (a.izinler) ve merkez + panel
// tarafından zorlanır. Kartta üç anahtar: Konuşma (masa; her ajanda), Dinleme ve El (yalnız masa penceresi olan ajanda).
// Değer merkezin satırından; alan yoksa (eski merkez) açık sayılır. Maestro'nun ajanı yönetmesi bunlardan etkilenmez.
const IZINLER = [
  { ad: 'masa', etiket: 'Konuşma', ipucu: 'Bu cihazdan Maestro\'ya söz ve komut (masa penceresi, ses terminali); kapalıyken cihaz yalnız yönetilir', hepsi: true },
  { ad: 'dinleme', etiket: 'Dinleme', ipucu: 'Çift alkışla uyanma (bu cihazın mikrofonu sürekli dinler); kapalıyken pencere tepsiden açılabilir' },
  { ad: 'el', etiket: 'El', ipucu: 'Kamerayla el kontrolü bu cihazda kullanılabilir' },
  // 2026-12-11: göstererek öğretme. Varsayılan KAPALI (eski merkezde de); Konuşma'dan bağımsız; yalnız
  // Windows ajanında ya da 'tarayici' yeteneği bildiren ajanda. Kapı merkezdedir (kayıt 403 ogretme_kapali).
  { ad: 'ogretme', etiket: 'Öğretme', ipucu: 'Göstererek öğretme: Maestro bu cihazda tarayıcıda gösterdiğiniz işi kaydedebilir', varsayilan: false, bagimsiz: true, tarayici: true },
];
// Masa penceresi (Aşama 7) yalnız Windows ajanında var; ajan "masa" yeteneği bildirirse onda da gösterilir.
const masaUygun = (a) => { const b = (a && a.bilgi) || {}; return b.os === 'windows' || (b.yetenekler || []).includes('masa'); };
const tarayiciUygun = (a) => { const b = (a && a.bilgi) || {}; return b.os === 'windows' || (b.yetenekler || []).includes('tarayici'); };
function izinDegerleri(a) {
  const iz = a && a.izinler && typeof a.izinler === 'object' ? a.izinler : null;
  const o = {};
  for (const k of IZINLER) o[k.ad] = iz ? iz[k.ad] === true : k.varsayilan !== false;
  return o;
}
// Kartta gösterilecek anahtarlar: {ad, etiket, ipucu, acik}; Dinleme ve El yalnız masa penceresi olan ajanda.
function izinAnahtarlari(a) {
  const d = izinDegerleri(a), uygun = masaUygun(a);
  return IZINLER.filter((k) => k.hepsi || (k.tarayici ? tarayiciUygun(a) : uygun)).map((k) => ({ ad: k.ad, etiket: k.etiket, ipucu: k.ipucu, acik: d[k.ad] }));
}
const yalnizYonetilir = (a) => izinDegerleri(a).masa === false;
// Masa durumunun kısa yazısı (ajanın bildirdiği bilgi.masa; yalnız çevrimiçi ajanda): anahtar merkezin iznidir, bu yazı
// cihazdaki gerçek durumdur ("dinliyor / yerelde duraklatıldı / merkezden kapalı").
const MASA_DURUM_YAZI = { dinliyor: 'dinliyor', duraklatildi: 'yerelde duraklatıldı', izin_kapali: 'merkezden kapalı', konsol_kapali: 'merkezden kapalı',
  pencere: 'pencere açık', kapali: 'bu bilgisayarda kapalı', merkez_kapali: 'masa tüneli kapalı', kilitli: 'oturum kilitli', bekliyor: 'bekliyor',
  hata: 'hata (mikrofon ya da WebView2)', parca_yok: 'tepsi parçası yok', mikrofon_sessiz: 'mikrofon ses vermiyor' };
function masaDurumYazisi(a) {
  const m = a && a.cevrimici === true && a.bilgi && typeof a.bilgi.masa === 'object' ? a.bilgi.masa : null;
  if (!m) return '';
  const d = String(m.durum || '');
  let s = MASA_DURUM_YAZI[d] || (d ? d.replace(/_/g, ' ') : '');
  if (m.yerel_duraklat === true && d !== 'duraklatildi') s = s ? s + ' · yerelde de duraklatılmış' : 'yerelde duraklatıldı';
  if (m.mikrofon_sessiz === true && d !== 'mikrofon_sessiz') s = s ? s + ' · mikrofon ses vermiyor' : 'mikrofon ses vermiyor';
  if (m.kamera === true) s += ' · kamera açık';
  return s;
}
// Alkış mikrofonu (2026-12-01): seçenekler ajanın bildirdiği kayıt aygıtlarından (bilgi.masa.mikrofonlar: ad, kimlik,
// varsayılan mı; çevrimdışı ajanın son bildirdiği liste de kullanılır). Seçim panelde (masa-ayar.json "mikrofon":
// {kimlik, ad}); yoksa Windows varsayılanı. Seçili aygıt listede yoksa (takılı değil) "takılı değil" diye ayrı seçenek olur.
// Seçenek değeri: '' (Windows varsayılanı), aygıt kimliği ya da listede olmayan seçim için 'ad:<ad>'.
function masaBilgisi(a) { return a && a.bilgi && typeof a.bilgi.masa === 'object' && a.bilgi.masa ? a.bilgi.masa : null; }
function mikrofonListesi(a) {
  const m = masaBilgisi(a), l = m && Array.isArray(m.mikrofonlar) ? m.mikrofonlar : [];
  return l.filter((x) => x && typeof x.kimlik === 'string' && x.kimlik && typeof x.ad === 'string').slice(0, 16)
    .map((x) => ({ kimlik: x.kimlik, ad: x.ad || x.kimlik, varsayilan: x.varsayilan === true }));
}
function mikrofonSecenekleri(a, secim) {
  const l = mikrofonListesi(a), vars = l.find((x) => x.varsayilan);
  const s = [{ deger: '', etiket: 'Windows varsayılanı' + (vars ? ' (şu an: ' + vars.ad + ')' : ''), secim: null }];
  for (const x of l) s.push({ deger: x.kimlik, etiket: x.ad + (x.varsayilan ? ' · varsayılan' : ''), secim: { kimlik: x.kimlik, ad: x.ad } });
  const sc = secim && typeof secim === 'object' && (secim.kimlik || secim.ad) ? { kimlik: String(secim.kimlik || ''), ad: String(secim.ad || '') } : null;
  if (!sc) return { secenekler: s, secili: '' };
  const bul = l.find((x) => sc.kimlik && x.kimlik.toLowerCase() === sc.kimlik.toLowerCase()) || l.find((x) => sc.ad && x.ad === sc.ad);
  if (bul) return { secenekler: s, secili: bul.kimlik };
  const deger = sc.kimlik || 'ad:' + sc.ad;
  s.push({ deger, etiket: (sc.ad || sc.kimlik) + ' (takılı değil)', secim: sc, yok: true });
  return { secenekler: s, secili: deger };
}
// Cihazdaki mikrofon durumu (yalnız çevrimiçi ajanda): dinlenen aygıt, seçili aygıt takılı değilse yedek, "ses vermiyor" uyarısı
// (tepsideki uyarıyla aynı metin).
function mikrofonDurumu(a) {
  const m = a && a.cevrimici === true ? masaBilgisi(a) : null;
  if (!m) return { yazi: '', uyari: '' };
  const ad = typeof m.mikrofon_adi === 'string' ? m.mikrofon_adi : '';
  let yazi = ad ? 'Cihazda dinlenen: ' + ad : '';
  if (m.mikrofon_yedek === true) yazi = (yazi ? yazi + ' · ' : 'Cihazda: ') + 'seçili mikrofon takılı değil, Windows varsayılanı dinleniyor';
  const uyari = m.mikrofon_sessiz === true ? 'Mikrofon ses vermiyor: ' + (ad || 'mikrofon') + '. Kapak kapalı ya da mikrofon tuşu kapalı olabilir.' : '';
  return { yazi, uyari };
}
// IZIN-SAF-SON
export { IZINLER, masaUygun, izinDegerleri, izinAnahtarlari, yalnizYonetilir, masaDurumYazisi, mikrofonSecenekleri, mikrofonDurumu };

// ---------- televizyon kumandası (Aşama 10.4) ----------
// TV-SAF-BAS (saf: tablo ve metin; node'da sınanır: sunucu/posta/ag_tv.test.mjs)
// Düğme → panelin /api/ag/tv ucundaki ad (panel.py AG_TV ile aynı adlar ve sıra; sunucu yalnız bunları kabul eder).
// Burada yalnız sabit kumanda tuşları var: APK kurma, uygulama açma, bağlantı ve yazma BİLEREK yok (Maestro'dan, onay kartıyla).
const TV_TUSLARI = [
  { ad: 'yukari', etiket: '▲', ipucu: 'Yukarı', satir: 1 },
  { ad: 'asagi', etiket: '▼', ipucu: 'Aşağı', satir: 1 },
  { ad: 'sol', etiket: '◀', ipucu: 'Sol', satir: 1 },
  { ad: 'sag', etiket: '▶', ipucu: 'Sağ', satir: 1 },
  { ad: 'tamam', etiket: 'Tamam', ipucu: 'Seç (orta tuş)', satir: 1 },
  { ad: 'geri', etiket: 'Geri', ipucu: 'Geri', satir: 1 },
  { ad: 'ana_ekran', etiket: 'Ana ekran', ipucu: 'Ana ekran', satir: 2 },
  { ad: 'oynat_duraklat', etiket: '⏯', ipucu: 'Oynat/duraklat', satir: 2 },
  { ad: 'ses_kis', etiket: 'Ses −', ipucu: 'Sesi kısar', satir: 2 },
  { ad: 'ses_ac', etiket: 'Ses +', ipucu: 'Sesi açar', satir: 2 },
  { ad: 'uyut', etiket: 'Uyut', ipucu: 'Televizyonu uyutur', satir: 2 },
  { ad: 'uyandir', etiket: 'Uyandır', ipucu: 'Uyandırır (ulaşılamazsa Wake-on-LAN)', satir: 2 },
];
const TV_HATA = { hiz_siniri: 'Çok sık; biraz bekleyin.', cihaz_bulunamadi: 'Televizyon ağda bulunamadı.', adb_kapali: 'Televizyonda ADB yanıt vermiyor.',
  eslesme_yok: 'Televizyon bu ajanı tanımıyor (“Televizyon ekle” ile yeniden eşleştirin).', ortak_ag_yok: 'Televizyonun ağında çevrimiçi ajan yok.', uyanmadi: 'Televizyon uyanmadı.' };
// Cihaz satırının durum metni: ulaşılabilirlik merkezden (son ağında çevrimiçi tv ajanı var mı).
function tvDurumu(c) {
  if (!c || typeof c !== 'object') return { metin: '', sinif: 'uzak' };
  const yer = [c.son_adres, c.son_ajan_ad && c.son_ajan_ad + ' üzerinden'].filter(Boolean).join(' · ');
  return c.ulasilabilir === true ? { metin: yer || 'ulaşılabilir', sinif: 'yakin' }
    : { metin: 'Son ağında çevrimiçi ajan yok' + (yer ? ' (son: ' + yer + ')' : ''), sinif: 'uzak' };
}
function tvSonucMetni(ad, j) {
  const t = TV_TUSLARI.find((x) => x.ad === ad), etiket = t ? t.ipucu : ad;
  if (!j || !j.tamam) return { durum: 'hata', metin: etiket + ': ' + (TV_HATA[j && j.kod] || (j && j.neden) || 'yapılamadı') };
  const s = j.sonuc || {};
  return { durum: 'tamam', metin: etiket + ': gönderildi' + (s.wol ? ' · önce Wake-on-LAN' : '') + (s.adres_degisti ? ' · televizyon yeni adreste bulundu' : '') };
}
// Televizyon ekle (tara → listele → adla ekle): /api/ag/tv/bul ve /api/ag/tv/ekle yanıtlarından satırlar ve metinler. Panel
// yalnız özel IPv4 adresi ve şu ad kuralını kabul eder (panel.py ag_tv_adres, ag_tv_ad): boşluklar teke, 1-64 karakter;
// harf, rakam, boşluk ve TV_AD_ISARET. Kural burada önceden uygulanır; karar panelindir.
const TV_EKLE_ONAY_SN = 45;                      // panel.py AG_TV_EKLE_ONAY: televizyondaki izin sorusu için bekleme
const TV_AD_ISARET = " .,'’()&+#/_-:!";
const TV_ADB = { yetkili: { metin: 'eşleşmiş', renk: 'yesil' }, eslesmemis: { metin: 'ADB açık · eşleşmemiş', renk: 'sari' },
  kapali: { metin: 'ADB kapalı', renk: 'kirmizi' }, tls: { metin: 'TLS istiyor', renk: 'kirmizi' }, bilinmiyor: { metin: 'ADB açık (anlaşılamadı)', renk: 'gri' } };
const TV_EKLE_HATA = { hiz_siniri: 'Çok sık; birkaç saniye bekleyin.', suruyor: 'Bir tarama ya da ekleme zaten sürüyor; bitmesini bekleyin.',
  onay_reddedildi: 'Televizyon izin vermedi (pencerede İptal seçildi). Yeniden deneyip “Bu bilgisayardan her zaman izin ver” + TAMAM deyin.',
  tls_gerekli: 'Televizyon kablosuz hata ayıklama (TLS) istiyor; desteklenmiyor. Geliştirici seçeneklerinde “ADB hata ayıklama”yı açın.',
  adb_kapali: 'Bu adreste ADB yanıt vermiyor: televizyon kapalı, başka ağda ya da “ADB hata ayıklama” kapalı.',
  ortak_ag_yok: 'Bu adresin ağında çevrimiçi, televizyon yetenekli ajan yok.', yetenek_yok: 'Televizyon yeteneği olan çevrimiçi ajan yok.',
  zaman_asimi: 'Zaman aşımı: televizyon ya da ajan zamanında yanıt vermedi. Sonuç bilinmiyor; listeyi yenileyip bakın.',
  iptal: 'İşlem kesildi; sonuç bilinmiyor. Listeyi yenileyip bakın.', merkez_koptu: 'Merkezle bağlantı koptu; sonuç bilinmiyor. Listeyi yenileyip bakın.',
  merkez_eski: 'Merkez televizyonu bilmiyor (eski sürüm).' };
const tvAdDuz = (s) => String(s == null ? '' : s).split(/\s+/).filter(Boolean).join(' ');
const tvAdKarakteri = (h) => /^[\p{L}\p{N}]$/u.test(h) || TV_AD_ISARET.includes(h);
function tvAdGecerli(s) { const l = [...tvAdDuz(s)]; return l.length >= 1 && l.length <= 64 && l.every(tvAdKarakteri); }
// Önerilen kayıt adı: kayıtlıysa kayıt adı, değilse televizyonun kendi adı, modeli; kurala uymayan karakterler atılır.
function tvAdOnerisi(b) {
  for (const aday of [b && b.kayitli, b && b.ad, b && b.model]) {
    const ad = tvAdDuz([...tvAdDuz(aday)].filter(tvAdKarakteri).join(''));
    if (ad) return tvAdDuz([...ad].slice(0, 64).join(''));
  }
  return 'Televizyon';
}
// Tarayabilecek ajanlar (seçim kutusu): etkin, çevrimiçi, "tv" yeteneği bildiren.
function tvAjanSecenekleri(ajanlar) {
  return (Array.isArray(ajanlar) ? ajanlar : []).filter((a) => a && a.durum !== 'iptal' && a.cevrimici === true && /^aj_[0-9a-f]{12}$/.test(a.id || '')
    && Array.isArray((a.bilgi || {}).yetenekler) && a.bilgi.yetenekler.includes('tv')).map((a) => ({ id: a.id, ad: a.ad || a.id }));
}
// Tarama yanıtından satırlar (aynı ağ + adres bir kez; ilk bulan ajan). eylem: 'ekle' | 'yeniden' (kayıtlı ama eşleşmemiş) | null.
function tvBulunanSatirlari(j) {
  const l = [], gorulen = new Set();
  for (const g of (j && Array.isArray(j.gruplar) ? j.gruplar : [])) {
    for (const b of (g && Array.isArray(g.bulunanlar) ? g.bulunanlar : [])) {
      if (!b || typeof b.adres !== 'string' || !/^\d{1,3}(\.\d{1,3}){3}$/.test(b.adres)) continue;
      const port = Number.isInteger(b.port) && b.port > 0 && b.port !== 5555 ? b.port : 0;
      const adres = b.adres + (port ? ':' + port : ''), anahtar = (b.ag || '') + '|' + adres;
      if (gorulen.has(anahtar)) continue;
      gorulen.add(anahtar);
      const adb = TV_ADB[b.adb] ? b.adb : 'bilinmiyor', kayitli = tvAdDuz(b.kayitli);
      let eylem = null, ipucu = '';
      if (adb === 'kapali') ipucu = 'Televizyonda Ayarlar → Geliştirici seçenekleri → “ADB hata ayıklama” açık olmalı; sonra yeniden tarayın.';
      else if (adb === 'tls') ipucu = 'Kablosuz hata ayıklama (TLS) desteklenmiyor; Geliştirici seçeneklerinde klasik “ADB hata ayıklama”yı açın.';
      else if (kayitli && adb === 'yetkili') ipucu = 'Kayıtlı ve eşleşmiş; yapılacak bir şey yok.';
      else eylem = kayitli ? 'yeniden' : 'ekle';
      l.push({ anahtar, adres, ad: tvAdDuz(b.ad), model: tvAdDuz(b.model), adb, kayitli, ajan: (g && g.ajan) || '', ajanAd: (g && g.ajan_ad) || '', eylem, ipucu, oneri: tvAdOnerisi(b) });
    }
  }
  return l;
}
// Tarama özeti: ajan başına bir satır ("Ana PC: 192.168.1.0/24 · 2 cihaz") ve ajan hataları.
function tvTaramaOzeti(j) {
  const l = [];
  for (const g of (j && Array.isArray(j.gruplar) ? j.gruplar : [])) {
    const n = Array.isArray(g.bulunanlar) ? g.bulunanlar.length : 0, aglar = Array.isArray(g.aglar) && g.aglar.length ? g.aglar.join(', ') : 'ağ bilinmiyor';
    l.push({ sinif: 'bilgi', metin: (g.ajan_ad || 'ajan') + ': ' + aglar + ' · ' + (n ? n + ' cihaz' : 'cihaz bulunamadı') });
  }
  for (const h of (j && Array.isArray(j.hatalar) ? j.hatalar : [])) l.push({ sinif: 'hata', metin: (h.ajan_ad || 'ajan') + ': ' + (TV_EKLE_HATA[h.kod] || h.neden || h.kod || 'keşif yapılamadı') });
  return l;
}
function tvEkleHataMetni(j) { return TV_EKLE_HATA[j && j.kod] || (j && j.neden) || 'yapılamadı'; }
// Bekleme göstergesi: izin penceresi en çok TV_EKLE_ONAY_SN sn açık kalır; sonra merkezin yanıtı beklenir.
function tvBeklemeMetni(gecenSn) {
  const kalan = TV_EKLE_ONAY_SN - Math.floor(Math.max(0, gecenSn));
  return kalan > 0 ? 'Televizyonda izin bekleniyor · en çok ' + kalan + ' sn' : 'Yanıt bekleniyor…';
}
// Ekleme sonucu: { durum: 'tamam' | 'onay' (izin sorusu yanıtlanmadı) | 'hata', metin }.
function tvEkleSonucMetni(j) {
  if (j && j.tamam) {
    const c = j.cihaz || {};
    let m = (j.yenilendi === true ? 'Zaten kayıtlıydı; eşleşme ve kayıt yenilendi: ' : 'Eklendi: ') + (c.ad || '?');
    if (j.uzerinden_ad) m += ' (' + j.uzerinden_ad + ' üzerinden)';
    if (j.ad_degisti) m += '. İstenen ad başka bir televizyonda kullanılıyordu; bu adla kaydedildi';
    return { durum: 'tamam', metin: m + '.' };
  }
  if (j && j.kod === 'onay_bekleniyor') {
    return { durum: 'onay', metin: 'Televizyondaki izin sorusu ' + TV_EKLE_ONAY_SN + ' sn içinde yanıtlanmadı. Televizyon açık olsun; yeniden ekleyin ve pencerede “Bu bilgisayardan her zaman izin ver”i işaretleyip TAMAM\'a basın.'
      + (j.parmak_izi ? ' Penceredeki parmak izi: ' + j.parmak_izi : '') };
  }
  return { durum: 'hata', metin: 'Eklenemedi: ' + tvEkleHataMetni(j) + (j && j.kod === 'onay_reddedildi' && j.parmak_izi ? ' Parmak izi: ' + j.parmak_izi : '') };
}
// TV-SAF-SON
export { TV_TUSLARI, tvDurumu, tvSonucMetni, tvAdGecerli, tvAdOnerisi, tvAjanSecenekleri, tvBulunanSatirlari, tvTaramaOzeti, tvEkleSonucMetni, tvBeklemeMetni };

// ---------- durum ----------
const D = { ajanlar: [], erisim: null, neden: '', zaman: 0, yuklendi: false, sonOlay: null, masa: {}, surum: {} };   // masa: ajan -> {dinleme (etkin), hassasiyet}
const MASA_VARSAYILAN = { dinleme: true, hassasiyet: 5 };
const masaAyar = (id) => ({ ...MASA_VARSAYILAN, ...((D.masa || {})[id] || {}) });
const kartlar = new Map();       // ajan kimliği -> ayrıntı kaydı (DOM ve yerel durum: düzenleme, iptal onayı, uyandırma çıktısı)

// Merkezin AdDuzle'si: küçük harf, Türkçe harfler ASCII'ye, boşluklar teke (iptal onayında yazılan ad için)
function adDuzle(s) {
  const tablo = { I: 'i', 'İ': 'i', 'ı': 'i', 'Ş': 's', 'ş': 's', 'Ğ': 'g', 'ğ': 'g', 'Ü': 'u', 'ü': 'u', 'Ö': 'o', 'ö': 'o', 'Ç': 'c', 'ç': 'c' };
  return String(s || '').replace(/[IİıŞşĞğÜüÖöÇç]/g, (h) => tablo[h]).replace(/̇/g, '').toLowerCase().split(/\s+/).filter(Boolean).join(' ');
}
function once(iso) {
  const t = Date.parse(iso || '');
  if (!t) return '';
  const sn = Math.max(0, (Date.now() - t) / 1000);
  if (sn < 45) return 'az önce';
  if (sn < 3600) return Math.max(1, Math.round(sn / 60)) + ' dk önce';
  if (sn < 86400) return Math.round(sn / 3600) + ' sa önce';
  if (sn < 7 * 86400) return Math.round(sn / 86400) + ' gün önce';
  return new Date(t).toLocaleDateString('tr-TR', { day: 'numeric', month: 'short', year: 'numeric' });
}
const tamZaman = (iso) => { const t = Date.parse(iso || ''); return t ? new Date(t).toLocaleString('tr-TR') : ''; };
function agAdresi(cidr) {          // "192.168.1.20/24" -> "3232235776/24" (karşılaştırma için kanonik ağ)
  const m = /^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})\/(\d{1,2})$/.exec(String(cidr || '').trim());
  if (!m || +m[5] > 32 || m.slice(1, 5).some((x) => +x > 255)) return null;
  const ip = ((+m[1] << 24) >>> 0) + (+m[2] << 16) + (+m[3] << 8) + +m[4], n = +m[5];
  const maske = n === 0 ? 0 : (0xffffffff << (32 - n)) >>> 0;
  return ((ip & maske) >>> 0) + '/' + n;
}
const etkinMi = (a) => a.durum !== 'iptal';
function ortakAgVar(a) {           // çevrimdışı ajanla aynı ağda çevrimiçi başka ajan var mı (merkezin seçimiyle aynı ölçüt)
  const hedef = new Set(((a.bilgi || {}).ag || []).filter((k) => k.mac).map((k) => agAdresi(k.cidr)).filter(Boolean));
  return D.ajanlar.some((b) => b.id !== a.id && etkinMi(b) && b.cevrimici && ((b.bilgi || {}).ag || []).some((k) => hedef.has(agAdresi(k.cidr))));
}
function kilitDurumu(a) {          // yalnız merkez bildirirse: bilgi.kilitli (Aşama 3, servis kipi); bilinmiyorsa alan yoktur
  const b = a.bilgi || {};
  if (typeof b.kilitli === 'boolean') return b.kilitli;
  if (typeof a.kilitli === 'boolean') return a.kilitli;
  return null;
}
function uyarilar(a) {
  const u = (a.bilgi || {}).uyanma || null, ag = (a.bilgi || {}).ag || [], l = [];
  if (u && u.hizli_baslatma === true) l.push([HIZLI_BASLATMA + '.', '']);
  if (u && Array.isArray(u.uyandiranlar) && u.uyandiranlar.length === 0) l.push(['Hiçbir aygıt bu cihazı uyandırmaya yetkili değil (ağ kartında uyandırma kapalı).', '']);
  for (const k of (u && u.arayuzler) || []) if (k.durum === 'disabled') l.push([`${k.ad}: uyandırma kapalı (disabled).`, '']);
  if (u && u.hata) l.push(['Uyanma tanılaması eksik: ' + u.hata, 'bilgi']);
  if (ag.length && !ag.some((k) => k.kablolu === true) && ag.some((k) => k.kablolu === false)) l.push(['Kablolu ağ yok: Wake-on-LAN kablosuz bağlantıda güvenilir değil.', 'bilgi']);
  const kr = (a.bilgi || {}).koruma;  // görev 3.6: güvenlik duvarı kuralı ve Defender dışlaması (yalnız Windows servisi)
  if (kr && typeof kr === 'object') {
    const kuyari = kr.guvenlik_duvari === 'hata' || kr.defender === 'hata' || kr.defender === 'yonetiliyor';
    l.push([`Koruma: güvenlik duvarı ${KORUMA[kr.guvenlik_duvari] || kr.guvenlik_duvari || '-'}, Defender ${KORUMA[kr.defender] || kr.defender || '-'}` + (kuyari && kr.ayrinti ? ' — ' + kr.ayrinti : '') + '.', kuyari ? '' : 'bilgi']);
  }
  if (etkinMi(a) && !a.cevrimici) {
    if (!ag.some((k) => k.mac && agAdresi(k.cidr))) l.push(['Bilinen ağ ve MAC adresi yok; uyandırılamaz.', '']);
    else if (!ortakAgVar(a)) l.push(['Aynı ağda çevrimiçi ajan görünmüyor; şu an uyandırılamayabilir.', 'bilgi']);
  }
  return l;
}

// ---------- panel istekleri ----------
async function istek(yol, govde) {
  let r = null, j = {};
  try {
    r = await fetch(yol, { method: govde ? 'POST' : 'GET', credentials: 'same-origin', cache: 'no-store', headers: govde ? YAZ : {}, body: govde ? JSON.stringify(govde) : undefined });
    j = await r.json().catch(() => ({}));
  } catch { return { tamam: false, neden: 'panele ulaşılamadı; bağlantıyı denetleyin' }; }
  if (j.erisim === false) { D.erisim = false; D.neden = j.neden || 'merkez yanıt vermiyor'; }
  if (Array.isArray(j.ajanlar)) { D.ajanlar = j.ajanlar; D.yuklendi = true; if (r.ok) { D.erisim = true; D.neden = ''; } if (j.zaman) D.zaman = j.zaman; }
  if (j.masa && typeof j.masa === 'object') D.masa = j.masa;
  if (j.surum && typeof j.surum === 'object') D.surum = j.surum;
  if (j.erisim === false || Array.isArray(j.ajanlar) || j.masa) ciz();
  return r.ok ? j : { ...j, tamam: false, neden: j.neden || ('HTTP ' + r.status) };
}
const yenile = () => istek('/api/ag/ajanlar');

// ---------- ajan ayrıntısı: okunur adlar ve özetler (2026-12-01, marka düzeni) ----------
// AYRINTI-SAF-BAS (saf: tablo ve metin; node'da sınanır: sunucu/posta/ag_ayrinti.test.mjs; IZIN-SAF'taki IZINLER, masaUygun,
// izinDegerleri, izinAnahtarlari ve MASA_DURUM_YAZI'ya dayanır)
const OLAY = { baglandi: 'bağlandı', koptu: 'bağlantısı koptu', gorev_basladi: 'görev başladı', gorev_bitti: 'görev bitti', kaydoldu: 'kaydoldu',
  iptal_edildi: 'kimliği iptal edildi', veda: 'bilerek ayrıldı', bilgi_degisti: 'bilgisini yeniledi', ajan_beklenmedik_koptu: 'beklenmedik şekilde koptu',
  izin_degisti: 'izinleri değişti', kaldirildi: 'cihazdan kaldırıldı' };
const KOPUS = { nabiz_yok: 'nabız gelmedi', kapandi: 'veda etmeden kapandı', koptu: 'bağlantı hatası' };
// Yetenekler: okunur ad, grupların sırası sabit. Listede olmayan ad "Diğer" grubunda olduğu gibi görünür (uydurulmaz).
const YETENEK_GRUPLARI = [
  { ad: 'komut', etiket: 'Komut', yetenekler: { kabuk: 'Kabuk komutu', claude: 'Claude Code', oturum: 'Oturum', tarayici: 'Tarayıcı' } },
  { ad: 'ekran', etiket: 'Ekran ve girdi', yetenekler: { ekran: 'Ekran görüntüsü', pencere: 'Pencereler', girdi: 'Fare ve klavye', kisayol: 'Kısayollar' } },
  { ad: 'dosya', etiket: 'Dosya', yetenekler: { dosya: 'Dosya aktarımı' } },
  { ad: 'ag', etiket: 'Ağ', yetenekler: { wol: 'Uyandırma (Wake-on-LAN)', yokla: 'Ağ yoklaması' } },
  { ad: 'tv', etiket: 'Televizyon', yetenekler: { tv: 'Televizyon kumandası', tv_parcali: 'Parçalı kurulum' } },
  { ad: 'ses', etiket: 'Ses', yetenekler: { masa: 'Masa penceresi', masa_yerel: 'Ses terminali' } },
  { ad: 'diger', etiket: 'Diğer', yetenekler: { izin: 'İzin çerçevesi', kendini_kaldir: 'Uzaktan kaldırma' } },
];
function yetenekGruplari(a) {
  const y = [...new Set(((a && a.bilgi && a.bilgi.yetenekler) || []).filter((x) => typeof x === 'string' && x))];
  const bilinen = new Set(YETENEK_GRUPLARI.flatMap((g) => Object.keys(g.yetenekler)));
  return YETENEK_GRUPLARI.map((g) => {
    const ogeler = Object.keys(g.yetenekler).filter((k) => y.includes(k)).map((k) => ({ ad: k, etiket: g.yetenekler[k] }));
    if (g.ad === 'diger') for (const k of y) if (!bilinen.has(k)) ogeler.push({ ad: k, etiket: k });
    return { ad: g.ad, etiket: g.etiket, ogeler };
  }).filter((g) => g.ogeler.length);
}
// İzin kartının başlıkları ve tek satır açıklamaları (değer ve adlar IZIN-SAF'tan).
const IZIN_BASLIK = { masa: 'Maestro\'ya konuşma', dinleme: 'Alkışla dinleme', el: 'El kontrolü', ogretme: 'Göstererek öğretme' };
const IZIN_ACIKLAMA = { masa: 'Bu cihazdan Maestro\'ya söz ve komut (masa penceresi, ses terminali). Kapalıyken cihaz yalnız yönetilir.',
  dinleme: 'Çift alkışla uyanma: mikrofon bekleme hâlinde dinler. Kapalıyken pencere tepsiden açılır.',
  el: 'Kamerayla el kontrolü bu cihazda kullanılabilir.',
  ogretme: 'Maestro bu cihazda tarayıcıda (Chrome, Playwright Extension) gösterdiğiniz işi kaydedebilir. Kayıt görünür ve süre sınırlıdır; tekrar ve yayın ayrıca onay ister.' };
// Liste satırındaki izin özeti: üç harf (K, D, E) her zaman aynı sırada; bu cihazda olmayan izin uygun:false (boş yer kalır).
function izinOzeti(a) {
  const d = izinDegerleri(a), uygun = new Set(izinAnahtarlari(a).map((z) => z.ad));
  return IZINLER.map((z) => ({ ad: z.ad, harf: z.etiket.slice(0, 1), etiket: IZIN_BASLIK[z.ad] || z.etiket, acik: d[z.ad], uygun: uygun.has(z.ad) }));
}
// Ajanın bildirdiği yerel durum (bilgi.masa; yalnız çevrimiçi): izin merkezin üst sınırıdır, bu yazı cihazdaki gerçek durumdur.
function izinYerelDurum(a) {
  const m = a && a.cevrimici === true && a.bilgi && typeof a.bilgi.masa === 'object' && a.bilgi.masa ? a.bilgi.masa : null;
  if (!m) return { masa: '', dinleme: '', el: '', ogretme: '' };
  const d = String(m.durum || '');
  const masa = MASA_DURUM_YAZI[d] || (d ? d.replace(/_/g, ' ') : '');
  const dinleme = m.yerel_duraklat === true || d === 'duraklatildi' ? 'yerelde duraklatıldı (tepsiden)' : m.dinleme === true ? 'mikrofon dinliyor' : 'dinlemiyor';
  const el = m.kamera === true ? 'kamera açık' : 'kamera kapalı';
  return { masa: masa ? 'Cihazda: ' + masa : '', dinleme: 'Cihazda: ' + dinleme, el: 'Cihazda: ' + el, ogretme: '' };
}
// Zaman çizgisi satırı (ajan adı olmadan) ve rengi: iyi | hata | uyari | '' (nötr).
function olayMetni(o) {
  if (!o || typeof o !== 'object') return { metin: '', tur: '' };
  let ek = '';
  if (o.olay === 'gorev_basladi' && o.tur) ek = ' (' + o.tur + ')';
  if (o.olay === 'gorev_bitti') ek = (o.tur ? ' (' + o.tur + ')' : '') + (o.hata ? ': ' + o.hata : typeof o.kod === 'number' && o.kod !== 0 ? ': çıkış ' + o.kod : '');
  if ((o.olay === 'veda' || o.olay === 'ajan_beklenmedik_koptu') && o.neden) ek = ' (' + (KOPUS[o.neden] || o.neden) + ')';
  if (o.olay === 'kaldirildi' && o.neden === 'ayrilmadi') ek = ' (ajan süresinde ayrılmadı; kimlik yine iptal edildi)';
  if (o.olay === 'izin_degisti' && o.neden) {           // merkezin özeti: "masa:kapali,el:acik"
    const ad = { masa: 'konuşma', dinleme: 'dinleme', el: 'el kontrolü' }, deger = { acik: 'açık', kapali: 'kapalı' };
    ek = ' (' + String(o.neden).split(',').map((p) => { const [k, v] = p.split(':'); return (ad[k] || k) + (v ? ' ' + (deger[v] || v) : ''); }).join(', ') + ')';
  }
  const metin = (OLAY[o.olay] || String(o.olay || 'olay')) + ek;
  const hata = o.olay === 'gorev_bitti' && (o.hata || (typeof o.kod === 'number' && o.kod !== 0));
  const tur = hata || o.olay === 'iptal_edildi' || o.olay === 'kaldirildi' || o.olay === 'ajan_beklenmedik_koptu' ? 'hata' : o.olay === 'koptu' || o.olay === 'veda' ? 'uyari'
    : o.olay === 'baglandi' || o.olay === 'kaydoldu' || o.olay === 'gorev_bitti' ? 'iyi' : '';
  return { metin: metin.charAt(0).toLocaleUpperCase('tr-TR') + metin.slice(1), tur };
}
// "Kaldır ve iptal et" (2026-12-11, Aşama 1b). Uzaktan kaldırma yalnız çevrimiçi ve kendini_kaldir yeteneğini bildiren ajanda
// (Windows servisi; systemd altında root çalışan Linux servisi): merkez kaldırma kodunu kimseye göstermeden ajana iletir, ajan
// servisini, dosyalarını ve otomatik başlangıcını siler, merkez kimliği iptal eder. Değilse cihazda elle kaldırma adımları ve
// "yalnız kimliği iptal et" seçeneği gösterilir. Adımlar her sürümde çalışır (kod istemez: servis devre dışı bırakılıp süreç
// sonlandırılır; Stop denetimini bilerek kabul etmeyen Windows servisi için yol budur).
const ELLE_KALDIRMA = {
  windows: { kabuk: 'Yönetici PowerShell', satirlar: [
    'sc.exe config MaestroAjan start= disabled',
    'Stop-Process -Name maestro-ajan-istemci -Force',
    'sc.exe delete MaestroAjan',
    'Remove-NetFirewallRule -DisplayName "Maestro Ajan (giden)","Maestro Ajan (gelen)"',
    'Remove-MpPreference -ExclusionPath "C:\\Program Files\\Maestro"',
    'Remove-Item -Recurse -Force "C:\\Program Files\\Maestro","C:\\ProgramData\\Maestro"'] },
  linux: { kabuk: 'Terminal (sudo)', satirlar: [
    'sudo systemctl disable --now maestro-ajan',
    'sudo rm -rf /etc/systemd/system/maestro-ajan.service /etc/systemd/system/maestro-ajan.service.d /var/lib/maestro-ajan',
    'sudo rm -f /usr/local/bin/maestro-ajan-istemci /usr/local/bin/maestro-ajan-istemci.eski',
    'sudo systemctl daemon-reload'] },
};
function kaldirmaDurumu(a) {
  const b = (a && a.bilgi) || {}, y = Array.isArray(b.yetenekler) ? b.yetenekler : [];
  const elle = ELLE_KALDIRMA[b.os] || null;
  if (!a || a.durum === 'iptal') return { uzaktan: false, neden: 'iptal', metin: 'Kimlik zaten iptal edilmiş.', elle };
  if (a.cevrimici !== true) return { uzaktan: false, neden: 'cevrimdisi', elle,
    metin: 'Ajan çevrimdışı: cihazdaki servis, dosyalar ve otomatik başlangıç uzaktan silinemez. Cihaz açılınca yeniden deneyin ya da cihazda elle kaldırın.' };
  if (!y.includes('kendini_kaldir')) return { uzaktan: false, neden: 'yetenek_yok', elle,
    metin: 'Bu ajanın sürümü (' + (a.surum || '?') + ') uzaktan kaldırmayı desteklemiyor ya da servis olarak çalışmıyor; yeni sürüme geçince düğme çalışır. Şimdilik cihazda elle kaldırın.' };
  return { uzaktan: true, neden: '', metin: '', elle };
}
// AYRINTI-SAF-SON
export { YETENEK_GRUPLARI, yetenekGruplari, izinOzeti, izinYerelDurum, olayMetni, ELLE_KALDIRMA, kaldirmaDurumu };

// ---------- liste: tür, gruplama, süzme, adres, Durum satırları (2026-12-10, "Cihaz ajanları" penceresi) ----------
// LISTE-SAF-BAS (saf; node'da sınanır: sunucu/posta/ag_liste.test.mjs; SURUM-SAF'taki ayriSurumlu ve surumRozeti'ne dayanır)
// Merkez ajanın türünü bildirmez; tür şu sırayla kestirilir (yanlışsa ajanı yeniden adlandırmak yeter):
//   1) ayrı sürümlü uç (televizyon uygulaması), televizyon ekranı ya da ses terminali (SENSEI) → Diğer
//   2) adında sunucu sözcüğü geçen (server, sunucu, srv, dokploy, portainer, plesk, vps …) → Sunucular
//   3) Windows / macOS → Bilgisayarlar; Linux: ARM (Raspberry) → Bilgisayarlar, öbürü → Sunucular; bilinmeyen → Diğer
const TURLER = [{ ad: 'bilgisayar', etiket: 'Bilgisayarlar', tekil: 'Bilgisayar' }, { ad: 'sunucu', etiket: 'Sunucular', tekil: 'Sunucu' }, { ad: 'diger', etiket: 'Diğer', tekil: 'Diğer cihaz' }];
const DURUM_SUZGEC = [{ ad: 'hepsi', etiket: 'Tümü' }, { ad: 'cevrimici', etiket: 'Çevrimiçi' }, { ad: 'cevrimdisi', etiket: 'Çevrimdışı' }];
const LISTE_SISTEM = { windows: 'Windows', linux: 'Linux', darwin: 'macOS', android: 'Android' };
const SUNUCU_SOZ = /(^| )(server|sunucu|srv[0-9]*|dokploy|portainer|plesk|vps|proxmox|esxi|docker|nas)( |$)/;
const AYRILMIS_YOL = ['genel', 'televizyonlar', 'rutinler'];
const AJAN_KIMLIK = /^aj_[0-9a-f]{12}$/;
// Arama ve adres için düzleştirme: küçük harf, Türkçe harfler sade karşılığına, harf/rakam dışı her şey tek boşluğa.
function listeDuz(s) {
  const tablo = { I: 'i', 'İ': 'i', 'ı': 'i', 'Ş': 's', 'ş': 's', 'Ğ': 'g', 'ğ': 'g', 'Ü': 'u', 'ü': 'u', 'Ö': 'o', 'ö': 'o', 'Ç': 'c', 'ç': 'c', 'â': 'a', 'î': 'i', 'û': 'u' };
  return String(s == null ? '' : s).replace(/[IİıŞşĞğÜüÖöÇçâîû]/g, (h) => tablo[h]).toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim();
}
function ajanTuru(a) {
  const b = (a && a.bilgi) || {}, y = Array.isArray(b.yetenekler) ? b.yetenekler : [];
  if (ayriSurumlu(a) || y.includes('tv_ekran') || y.includes('masa_yerel')) return 'diger';
  if (SUNUCU_SOZ.test(listeDuz(a && a.ad))) return 'sunucu';
  if (b.os === 'windows' || b.os === 'darwin') return 'bilgisayar';
  if (b.os === 'linux') return /^(arm|aarch)/.test(String(b.arch || '')) ? 'bilgisayar' : 'sunucu';
  return 'diger';
}
const ajanDurumu = (a) => (!a || a.durum === 'iptal' ? 'iptal' : a.cevrimici === true ? 'cevrimici' : 'cevrimdisi');
// Sol liste: { gruplar: [{ad, etiket, ajanlar}], iptal, sayim: {hepsi, cevrimici, cevrimdisi, tur: {…}}, gorunen, suzuluyor }.
// suzgec: { ara, durum: hepsi | cevrimici | cevrimdisi, tur: hepsi | bilgisayar | sunucu | diger }. Aramada bütün sözcükler ad,
// cihaz adı, kullanıcı, sistem, sürüm, tür ya da durumdan birinde (önek olarak) geçmeli. Sayımlar süzgeçten ÖNCEKİ etkin ajanlardır.
// Sıra: varsayılan ajan, sonra çevrimiçi olanlar, sonra ad (Türkçe sırayla). İptal edilenler yalnız aramayla süzülür.
function ajanGruplari(ajanlar, suzgec) {
  const s = suzgec || {}, sozcukler = listeDuz(s.ara).split(' ').filter(Boolean);
  const durum = DURUM_SUZGEC.some((d) => d.ad === s.durum) ? s.durum : 'hepsi', tur = TURLER.some((t) => t.ad === s.tur) ? s.tur : 'hepsi';
  const hepsi = (Array.isArray(ajanlar) ? ajanlar : []).filter((a) => a && typeof a.id === 'string' && a.id);
  const etkin = hepsi.filter((a) => a.durum !== 'iptal');
  const uyar = (a) => {
    if (!sozcukler.length) return true;
    const b = a.bilgi || {}, t = TURLER.find((x) => x.ad === ajanTuru(a)), d = ajanDurumu(a);
    const m = ' ' + listeDuz([a.ad, a.id, b.host, b.kullanici, LISTE_SISTEM[b.os] || b.os, a.surum, t && t.tekil, t && t.etiket,
      d === 'cevrimici' ? 'çevrimiçi açık' : d === 'cevrimdisi' ? 'çevrimdışı kapalı' : 'iptal', a.varsayilan ? 'varsayılan' : ''].join(' '));
    return sozcukler.every((x) => m.includes(' ' + x));
  };
  const sira = (x, y) => (y.varsayilan === true) - (x.varsayilan === true) || (y.cevrimici === true) - (x.cevrimici === true)
    || String(x.ad || x.id).localeCompare(String(y.ad || y.id), 'tr');
  const gorunen = etkin.filter((a) => uyar(a) && (durum === 'hepsi' || ajanDurumu(a) === durum) && (tur === 'hepsi' || ajanTuru(a) === tur)).sort(sira);
  const sayim = { hepsi: etkin.length, cevrimici: etkin.filter((a) => a.cevrimici === true).length, cevrimdisi: 0, tur: {} };
  sayim.cevrimdisi = sayim.hepsi - sayim.cevrimici;
  for (const t of TURLER) sayim.tur[t.ad] = etkin.filter((a) => ajanTuru(a) === t.ad).length;
  return { gruplar: TURLER.map((t) => ({ ad: t.ad, etiket: t.etiket, ajanlar: gorunen.filter((a) => ajanTuru(a) === t.ad) })).filter((g) => g.ajanlar.length),
    iptal: hepsi.filter((a) => a.durum === 'iptal' && uyar(a)).sort(sira), sayim, gorunen: gorunen.length,
    suzuluyor: sozcukler.length > 0 || durum !== 'hepsi' || tur !== 'hepsi' };
}
// Adres: "#ajanlar" (genel bakış) | "#ajanlar/<ad>" | "#ajanlar/televizyonlar" | "#ajanlar/rutinler". <ad> ajanın adının sade
// hâlidir ("Ana PC" → ana-pc); ad boşsa, ayrılmış bir sözcükse ya da başka bir ajanla çakışıyorsa kimlik (aj_…) yazılır.
const ajanKisaAd = (a) => listeDuz(a && a.ad).replace(/ /g, '-').slice(0, 64);
function ajanYolu(a, ajanlar) {
  const k = ajanKisaAd(a);
  const tek = k && !AYRILMIS_YOL.includes(k) && (Array.isArray(ajanlar) ? ajanlar : []).filter((x) => x && ajanKisaAd(x) === k).length === 1;
  return tek ? k : String((a && a.id) || '');
}
// → null (adres bu pencerenin değil) | {bolum} | {ajan: kimlik} | {bolum: 'genel', aranan: '<ad>'} (o adda tek ajan yok)
function yolCoz(hash, ajanlar) {
  const m = /^#ajanlar(?:\/([a-z0-9][a-z0-9_-]{0,63}))?\/?$/.exec(String(hash || ''));
  if (!m) return null;
  const p = m[1];
  if (!p || p === 'genel') return { bolum: 'genel' };
  if (AYRILMIS_YOL.includes(p)) return { bolum: p };
  if (AJAN_KIMLIK.test(p)) return { ajan: p };
  const l = (Array.isArray(ajanlar) ? ajanlar : []).filter((x) => x && ajanKisaAd(x) === p);
  const etkin = l.filter((x) => x.durum !== 'iptal'), tek = etkin.length === 1 ? etkin[0] : l.length === 1 ? l[0] : null;
  return tek ? { ajan: tek.id } : { bolum: 'genel', aranan: p };
}
function yolYaz(secim, ajanlar) {
  const s = secim || {};
  if (s.ajan) { const a = (Array.isArray(ajanlar) ? ajanlar : []).find((x) => x && x.id === s.ajan); return '#ajanlar/' + (a ? ajanYolu(a, ajanlar) : s.ajan); }
  return s.bolum && s.bolum !== 'genel' && AYRILMIS_YOL.includes(s.bolum) ? '#ajanlar/' + s.bolum : '#ajanlar';
}
function gecenSure(iso, simdi) {
  const t = Date.parse(iso || '');
  if (!t) return '';
  const sn = Math.max(0, ((typeof simdi === 'number' ? simdi : Date.now()) - t) / 1000);
  if (sn < 45) return 'az önce';
  if (sn < 3600) return Math.max(1, Math.round(sn / 60)) + ' dk önce';
  if (sn < 86400) return Math.round(sn / 3600) + ' sa önce';
  if (sn < 7 * 86400) return Math.round(sn / 86400) + ' gün önce';
  return new Date(t).toLocaleDateString('tr-TR', { day: 'numeric', month: 'short', year: 'numeric' });
}
// Ayrıntıdaki "Durum" bölümü: [{ad, deger, ek, sinif: iyi | uyari | kotu | soluk | ''}]. Yalnız merkezin bildirdiği alanlar;
// bildirilmeyen (örn. gecikme: merkez ölçmez) satır uydurulmaz, hiç çıkmaz.
function durumSatirlari(a, yayinda, simdi) {
  if (!a) return [];
  const b = a.bilgi || {}, d = ajanDurumu(a), rz = surumRozeti(a, yayinda), tur = TURLER.find((t) => t.ad === ajanTuru(a)), l = [];
  const gorulme = a.son_gorulme ? gecenSure(a.son_gorulme, simdi) : '';
  l.push({ ad: 'Bağlantı', deger: d === 'cevrimici' ? 'Çevrimiçi' : d === 'iptal' ? 'İptal edildi' : 'Çevrimdışı', ek: '', sinif: d === 'cevrimici' ? 'iyi' : d === 'iptal' ? 'kotu' : 'soluk' });
  l.push({ ad: 'Son görülme', deger: d === 'cevrimici' ? 'şu an bağlı' : gorulme || 'hiç bağlanmadı', ek: d !== 'cevrimici' && a.son_gorulme ? String(a.son_gorulme).replace('T', ' ').replace(/(\.\d+)?Z$/, ' UTC') : '', sinif: d === 'cevrimici' ? '' : 'soluk' });
  l.push({ ad: 'Sürüm', deger: String(a.surum || '?'), ek: yayinda && yayinda.var && !ayriSurumlu(a) ? 'yayında ' + (yayinda.surum || '?') : '', sinif: '' });
  l.push({ ad: 'Güncelleme', deger: rz.metin, ek: rz.neden || '', sinif: rz.renk === 'yesil' ? 'iyi' : rz.renk === 'sari' ? 'uyari' : rz.renk === 'kirmizi' ? 'kotu' : 'soluk' });
  const sistem = LISTE_SISTEM[b.os] || b.os || '';
  if (sistem) l.push({ ad: 'Sistem', deger: sistem + (b.arch ? ' · ' + b.arch : ''), ek: '', sinif: '' });
  if (b.host) l.push({ ad: 'Cihaz adı', deger: String(b.host), ek: '', sinif: '' });
  if (b.kullanici) l.push({ ad: 'Kullanıcı', deger: String(b.kullanici), ek: '', sinif: '' });
  if (d === 'cevrimici' && typeof b.kilitli === 'boolean') l.push({ ad: 'Oturum', deger: b.kilitli ? 'kilitli' : 'açık', ek: '', sinif: '' });
  // 0.7.23: sahibin son kullanıcı girdisi (yalnız zaman; merkez nabızdan doldurur). Bildirim kanalı bununla seçilir (PC başında → konsol/masa).
  if (d === 'cevrimici' && b.son_girdi) l.push({ ad: 'Son girdi', deger: gecenSure(b.son_girdi, simdi) || '–', ek: String(b.son_girdi).replace('T', ' ').replace(/(\.\d+)?Z$/, ' UTC'), sinif: '' });
  l.push({ ad: 'Tür', deger: tur ? tur.tekil : '–', ek: a.varsayilan && d !== 'iptal' ? 'varsayılan ajan' : '', sinif: '' });
  return l;
}
// LISTE-SAF-SON
export { TURLER, DURUM_SUZGEC, listeDuz, ajanTuru, ajanDurumu, ajanGruplari, ajanYolu, yolCoz, yolYaz, gecenSure, durumSatirlari };

// ---------- başlık düğmesi ----------
// Düğmenin yazısı "Ajanlar" kalır (dar başlıkta yer); ipucu ve erişilebilir ad "Cihaz ajanları"dır: Engine ekibi Ofis sayfasındadır.
const dugme = el('button', 'kisayol ag-dugme'); dugme.type = 'button'; dugme.id = 'agAc';
dugme.innerHTML = '<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="2.5" y="4.5" width="13" height="9" rx="1.5"/><path d="M6.5 17.5h5M9 13.5v4"/><rect x="17.5" y="7.5" width="4" height="10" rx="1"/></svg>';
const dugmeYazi = el('span', 'ag-yazi', 'Ajanlar'), rozet = el('span', 'ag-rozet', '–');
dugme.append(dugmeYazi, rozet);
{
  const ust = document.querySelector('header'), terminal = ust && ust.querySelector('a.kisayol[href="/terminal/"]');
  const sonra = terminal ? terminal.nextSibling : (ust && (ust.querySelector('.otoAnahtar') || document.getElementById('ayarAc')));
  if (terminal) ust.insertBefore(dugme, sonra); else if (sonra) ust.insertBefore(dugme, sonra); else if (ust) ust.append(dugme);
}
const OFIS_NOT = 'Engine ekibi (Paperclip ajanları) burada değil, Ofis sayfasında';
function rozetGuncelle() {
  const n = D.ajanlar.filter((a) => etkinMi(a) && a.cevrimici).length, toplam = D.ajanlar.filter(etkinMi).length;
  const yok = D.erisim === false;
  rozet.textContent = yok ? '!' : D.yuklendi ? String(n) : '–';
  rozet.dataset.durum = yok ? 'yok' : n > 0 ? 'var' : 'sifir';
  const metin = yok ? 'Cihaz ajanları: merkez yanıt vermiyor' : D.yuklendi ? `Cihaz ajanları: ${n} / ${toplam} çevrimiçi` : 'Cihaz ajanları';
  dugme.title = metin + ' · ' + OFIS_NOT; dugme.setAttribute('aria-label', metin);
  say.textContent = D.yuklendi && !yok ? `${n} / ${toplam} çevrimiçi` : '';
}

// ---------- pencere (iskelet: Ayarlar sayfasının sınıfları; ayarlar.css) ----------
const SVG_GERI24 = '<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M15 5l-7 7 7 7"/></svg>';
const SVG_ARA = '<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><circle cx="11" cy="11" r="6.5"/><path d="M16 16l4.5 4.5"/></svg>';
const SVG_OFIS = '<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="8" cy="9" r="2.6"/><circle cx="16.5" cy="10" r="2.1"/><path d="M3 19c.5-3 2.4-4.6 5-4.6s4.5 1.6 5 4.6M14.5 14.6c2.6-.5 5 .9 6 4.4"/></svg>';
const GEZ_SIMGE = {
  genel: '<rect x="3.5" y="4" width="7" height="7" rx="1.5"/><rect x="13.5" y="4" width="7" height="4.5" rx="1.5"/><rect x="13.5" y="11.5" width="7" height="8.5" rx="1.5"/><rect x="3.5" y="14" width="7" height="6" rx="1.5"/>',
  televizyonlar: '<rect x="3" y="5" width="18" height="12" rx="2"/><path d="M8 21h8M12 17v4"/>',
  rutinler: '<path d="M5 6h11M5 12h14M5 18h8"/><circle cx="19" cy="6" r="1.4"/><circle cx="16" cy="18" r="1.4"/>',
};
const telefon = () => window.matchMedia('(max-width:760px)').matches;
const pencere = el('dialog', 'ayarlar ay-pencere ag-pencere'); pencere.setAttribute('aria-labelledby', 'agBaslik');
const sayfa = el('div', 'ay-sayfa ag-sayfa'); sayfa.dataset.gorunum = 'bolum';
const ust = el('div', 'ay-ust');
const geriD = el('button', 'ay-geri'); geriD.type = 'button'; geriD.innerHTML = SVG_GERI24; geriD.append(el('span', null, 'Cihaz ajanları'));
geriD.setAttribute('aria-label', 'Ajan listesine dön');
const baslik = el('h2'); baslik.id = 'agBaslik'; baslik.tabIndex = -1; baslik.autofocus = true;   // açılışta odak başlıkta (kapat düğmesinde değil)
const baslikYazi = el('span', 'ag-baslik-yazi', 'Cihaz ajanları'), say = el('span', 'ag-say');
baslik.append(baslikYazi, say);
const ofisD = el('a', 'ag-ofis'); ofisD.href = '#ofis'; ofisD.innerHTML = SVG_OFIS; ofisD.append(el('span', null, 'Engine ekibi için Ofis\'i aç'));
ofisD.title = OFIS_NOT + ' (Ofis\'i açar)'; ofisD.setAttribute('aria-label', 'Engine ekibi için Ofis\'i aç');
const araKutu = el('label', 'ay-ara-kutu'); araKutu.innerHTML = SVG_ARA;
const ara = el('input'); ara.type = 'search'; ara.id = 'agAra'; ara.placeholder = 'Ajanlarda ara'; ara.setAttribute('aria-label', 'Ajanlarda ara (ad, sistem, tür, durum)');
ara.autocomplete = 'off'; ara.spellcheck = false; ara.setAttribute('enterkeyhint', 'search'); ara.setAttribute('aria-controls', 'agListe');
araKutu.append(ara);
const kapatD = el('button', 'kapat'); kapatD.type = 'button'; kapatD.setAttribute('aria-label', 'Kapat'); kapatD.innerHTML = '&#10005;';
ust.append(geriD, baslik, ofisD, araKutu, kapatD);
const uyariKutu = el('div', 'ag-uyari'); uyariKutu.hidden = true; uyariKutu.setAttribute('role', 'status');
const canliNot = el('div', 'ag-canli'); canliNot.setAttribute('aria-live', 'polite');

// sol: süzgeç, "Genel bakış", türe göre gruplu ajanlar, iptal edilenler, Televizyonlar, Rutinler, Ofis bağlantısı
const gezinti = el('nav', 'ay-gezinti ag-gezinti'); gezinti.setAttribute('aria-label', 'Cihaz ajanları ve bölümler');
const suzDurum = el('div', 'ag-suzgec'), suzTur = el('div', 'ag-suzgec');
suzDurum.setAttribute('role', 'group'); suzDurum.setAttribute('aria-label', 'Duruma göre süz');
suzTur.setAttribute('role', 'group'); suzTur.setAttribute('aria-label', 'Türe göre süz');
function gezOge(ad, baslikMetni, ozet) {
  const d = el('button', 'ay-sekme ag-gez'); d.type = 'button'; d.dataset.bolum = ad;
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  for (const [k, v] of Object.entries({ viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', 'stroke-width': '1.7', 'stroke-linecap': 'round', 'stroke-linejoin': 'round', 'aria-hidden': 'true' })) svg.setAttribute(k, v);
  svg.innerHTML = GEZ_SIMGE[ad] || '';              // sabit simge yolları (veri değil)
  d.sayi = el('span', 'ay-say'); d.sayi.setAttribute('aria-hidden', 'true'); d.ozet = el('small', null, ozet);
  d.append(svg, el('span', null, baslikMetni), d.sayi, d.ozet);
  d.addEventListener('click', () => sec({ bolum: ad }, { odak: telefon() }));
  return d;
}
const genelD = gezOge('genel', 'Genel bakış', 'Sürümler, ajan ekle, son olay');
const liste = el('div', 'ag-gez-liste'); liste.id = 'agListe'; liste.setAttribute('role', 'list'); liste.setAttribute('aria-label', 'Cihaz ajanları');
const bos = el('div', 'ag-gez-bos'); bos.setAttribute('role', 'status');
const iptalBolum = el('details', 'ag-iptaller'), iptalOzet = el('summary'), iptalListe = el('div', 'ag-gez-liste');
iptalBolum.hidden = true; iptalListe.setAttribute('role', 'list'); iptalBolum.append(iptalOzet, iptalListe);
const digerAd = el('h4', 'ag-grup-ad', 'Bölümler');
const tvD = gezOge('televizyonlar', 'Televizyonlar', 'Kumanda, televizyon ekle'), rutinD = gezOge('rutinler', 'Rutinler', 'Kayıtlı senaryoları çalıştır');
tvD.hidden = true; rutinD.hidden = true;
const ofisAlt = el('p', 'ag-ofis-alt'), ofisAltD = el('a', null, 'Engine ekibi için Ofis\'i aç'); ofisAltD.href = '#ofis';
ofisAlt.append('Bu liste sahibinin cihazlarındaki ajanlardır. ', ofisAltD, '.');
gezinti.append(suzDurum, suzTur, genelD, liste, bos, iptalBolum, digerAd, tvD, rutinD, ofisAlt);

// sağ: bölümler (yalnız biri görünür)
const icerik = el('div', 'ay-icerik ag-icerik');
function paneYap(ad, baslikMetni, aciklama) {
  const p = el('section', 'ag-pane'); p.dataset.pane = ad; p.hidden = true; p.tabIndex = -1;
  if (baslikMetni) { const u = el('div', 'ag-pane-ust'); p.h = el('h3', null, baslikMetni); p.h.id = 'agPane-' + ad; u.append(p.h, el('p', null, aciklama || '')); p.append(u); p.setAttribute('aria-labelledby', p.h.id); }
  return p;
}
const paneGenel = paneYap('genel', 'Genel bakış', 'Cihaz ajanlarının özeti, sürümler ve yeni cihaz ekleme.');
const paneAjan = paneYap('ajan');
const paneTv = paneYap('televizyonlar', 'Televizyonlar', 'Kayıtlı televizyonların kumandası ve ajanın ağından televizyon ekleme.');
const paneRutin = paneYap('rutinler', 'Rutinler', 'Birden çok cihaz işini tek sözle yapan kayıtlı senaryolar; adımlar LLM\'siz yürür.');
const PANELER = { genel: paneGenel, ajan: paneAjan, televizyonlar: paneTv, rutinler: paneRutin };
const ozet = el('dl', 'ag-ozet'); ozet.setAttribute('aria-label', 'Özet');
const yolNot = el('p', 'ag-yol-not'); yolNot.hidden = true; yolNot.setAttribute('role', 'status');
const surumler = el('div', 'ag-surumler'); surumler.setAttribute('aria-label', 'Sürümler');
const arac = el('div', 'ag-arac'), ekleD = dugmeYap('Ajan ekle', 'ana'), yenileD = dugmeYap('Yenile'), sonOlay = el('div', 'ag-sonolay');
sonOlay.setAttribute('aria-live', 'polite');
arac.append(ekleD, yenileD, sonOlay);
const ekleBolum = el('section', 'ag-ekle'); ekleBolum.hidden = true; ekleBolum.setAttribute('aria-label', 'Ajan ekle');
const ipucu = el('p', 'ag-ipucu'), ornekSoz = el('b');
const ornekYaz = () => { const ad = (window.maestroGenel || {}).ana_pc || 'Ana PC'; ornekSoz.textContent = ad === 'Ana PC' ? '“Ana PC\'de şunu çalıştır”' : '“' + ad + ' bilgisayarında şunu çalıştır”'; };
ornekYaz(); window.addEventListener('maestro-genel', ornekYaz);
ipucu.append('Görev vermek için Maestro\'ya söyleyin, örneğin ', ornekSoz, '. Komut, Claude görevi ve dosya aktarımı bu pencerede yoktur.');
const ofisKart = el('div', 'ag-ofis-kart'), ofisKartYazi = el('span'), ofisKartD = el('a', 'ag-ofis'); ofisKartD.href = '#ofis'; ofisKartD.style.display = 'inline-flex';
ofisKartYazi.append(el('b', null, 'Engine ekibini mi arıyorsunuz?'), 'Engine (Paperclip) ajanları ve görevleri Ofis sayfasındadır; bu pencere yalnız cihazlardaki ajanları yönetir.');
ofisKartD.innerHTML = SVG_OFIS; ofisKartD.append(el('span', null, 'Ofis\'i aç'));
ofisKart.append(ofisKartYazi, ofisKartD);
paneGenel.append(yolNot, ozet, surumler, arac, ekleBolum, ipucu, ofisKart);
// Televizyonlar (Aşama 10.4): kayıtlı cihazlar ve sabit kumanda tuşları (TV_TUSLARI). Liste merkezden (/api/ag/tv). Bölüm,
// merkez televizyonu biliyorsa kayıtlı cihaz yokken de görünür ("Televizyon ekle": tara → listele → adla ekle).
const tvBolum = el('section', 'ag-tvler'); tvBolum.hidden = true; tvBolum.setAttribute('aria-label', 'Televizyonlar');
const tvUst = el('div', 'ag-tv-ust'), tvBaslik = el('h3', null, 'Kayıtlı televizyonlar'), tvEkleD = dugmeYap('Televizyon ekle');
tvEkleD.title = 'Ajanın ağında Fire TV / Android TV arar ve seçtiğinizi adıyla ekler (televizyonda izin istenir)';
tvUst.append(tvBaslik, tvEkleD);
const tvEkleBolum = el('section', 'ag-ekle ag-tv-ekle'); tvEkleBolum.hidden = true; tvEkleBolum.setAttribute('aria-label', 'Televizyon ekle');
const tvListe = el('div', 'ag-liste'); tvListe.setAttribute('role', 'list');
const tvBos = el('div', 'ag-bos ag-tv-bos', 'Kayıtlı televizyon yok. “Televizyon ekle” ile ajanın ağındaki televizyonu bulun.');
tvBolum.append(tvUst, tvEkleBolum, tvListe, tvBos);
const tvYok = el('div', 'ag-bos', 'Televizyon listesi alınamadı ya da merkez televizyonu bilmiyor (eski sürüm).');
paneTv.append(tvBolum, tvYok);
// Rutinler (2026-12-01): ~/maestro/rutinler'deki geçerli rutinler ve "Çalıştır" (POST /api/rutin/calistir, ajan yazma
// uçlarıyla aynı kapı). Adımlar LLM'siz yürür; rutinin son "Maestro'ya sor" adımı konsola yazılı tur olarak düşer.
const rutinBolum = el('section', 'ag-tvler ag-rutinler'); rutinBolum.hidden = true; rutinBolum.setAttribute('aria-label', 'Rutinler');
const rutinListe = el('div', 'ag-liste'); rutinListe.setAttribute('role', 'list');
rutinBolum.append(rutinListe);
const rutinYok = el('div', 'ag-bos', 'Kayıtlı rutin yok. Yeni rutin için Maestro\'ya “şöyle bir rutin yap” deyin.');
paneRutin.append(rutinBolum, rutinYok);
const ayrintiKap = el('div', 'ag-ayrinti');
paneAjan.append(ayrintiKap);
icerik.append(paneGenel, paneAjan, paneTv, paneRutin);
const govdeIki = el('div', 'ay-govde'); govdeIki.append(gezinti, icerik);
sayfa.append(ust, uyariKutu, govdeIki, canliNot);
pencere.append(sayfa);
document.body.append(pencere);

// ---------- seçim: sol liste ↔ sağ bölüm (telefonda liste → ayrıntı) ----------
// G.bolum: genel | ajan | televizyonlar | rutinler; G.secili: ajan kimliği (bolum === 'ajan'); G.istenen / G.aranan: liste
// gelmeden istenen kimlik / ad (liste gelince açılır); süzgeç: G.ara, G.durum, G.tur.
const G = { bolum: 'genel', secili: null, istenen: null, aranan: null, sonSatir: null, ara: '', durum: 'hepsi', tur: 'hepsi' };
function secimIsaretle() {
  for (const [id, s] of satirlar) { if (G.secili === id) s.kok.setAttribute('aria-current', 'true'); else s.kok.removeAttribute('aria-current'); }
  for (const d of [genelD, tvD, rutinD]) d.setAttribute('aria-selected', String(G.bolum === d.dataset.bolum));
  for (const [ad, p] of Object.entries(PANELER)) p.hidden = ad !== G.bolum;
}
function rotaGuncelle() {
  if (!pencere.open) return;
  const y = telefon() && sayfa.dataset.gorunum === 'liste' ? '#ajanlar' : yolYaz(G.secili ? { ajan: G.secili } : { bolum: G.bolum }, D.ajanlar);
  if (location.hash !== y) history.replaceState(null, '', location.pathname + location.search + y);
}
function sec(hedef, secenek) {                  // hedef: {ajan: kimlik} | {bolum}; secenek: {odak, liste (telefonda listede kal)}
  const o = secenek || {}, id = hedef && typeof hedef.ajan === 'string' ? hedef.ajan : null;
  const a = id ? D.ajanlar.find((x) => x.id === id) : null;
  G.istenen = id && !a && !D.yuklendi ? id : null;  // liste henüz gelmediyse gelince açılır
  G.secili = a ? id : null;
  G.bolum = G.secili ? 'ajan' : hedef && (hedef.bolum === 'televizyonlar' || hedef.bolum === 'rutinler') ? hedef.bolum : 'genel';
  if (id && !a && D.yuklendi) yolNotYaz('Bu kimlikte ajan yok: ' + id);
  sayfa.dataset.gorunum = o.liste ? 'liste' : 'bolum';
  if (G.secili) {
    G.sonSatir = id;
    const k = kartAl(id); k.a = a;
    if (ayrintiKap.firstChild !== k.kok) ayrintiKap.replaceChildren(k.kok);
    kartGuncelle(k);
  } else ayrintiKap.replaceChildren();
  secimIsaretle(); icerik.scrollTop = 0; rotaGuncelle();
  if (o.odak && pencere.open) {
    const hedefEl = telefon() ? geriD : G.secili ? kartlar.get(G.secili).baslik : PANELER[G.bolum];   // ekran okuyucu yeni bölümün adını okur
    try { hedefEl.focus({ preventScroll: true }); } catch { /* odak alınamadı */ }
  }
}
function listeyeDon() {                         // telefon: ayrıntıdan listeye
  sayfa.dataset.gorunum = 'liste'; rotaGuncelle();
  const s = G.sonSatir && satirlar.get(G.sonSatir), hedefEl = s && s.kok.isConnected ? s.kok : G.bolum === 'televizyonlar' ? tvD : G.bolum === 'rutinler' ? rutinD : genelD;
  try { hedefEl.focus({ preventScroll: true }); } catch { /* odak alınamadı */ }
}
geriD.addEventListener('click', listeyeDon);
function yolNotYaz(metin) { yolNot.textContent = metin || ''; yolNot.hidden = !metin; }

function ac(hedef) {                            // hedef: yok | ajan kimliği (eski çağrılar) | yolCoz sonucu
  const ilk = !pencere.open;
  if (ilk) { pencere.showModal(); yolNotYaz(''); }
  const r = typeof hedef === 'string' ? { ajan: hedef } : hedef && typeof hedef === 'object' && (hedef.ajan || hedef.bolum) ? hedef : null;
  G.aranan = r && r.aranan ? r.aranan : null;
  if (r && (r.ajan || r.bolum !== 'genel')) sec(r, { odak: true });
  else if (ilk || r) sec({ bolum: 'genel' }, { liste: telefon() && !G.aranan });
  ciz(); sonOlayYaz(); yenile(); tvYenile(); rutinYenile();
}
async function rutinYenile() {
  let j = {};
  try { j = await (await fetch('/api/rutinler', { credentials: 'same-origin', cache: 'no-store' })).json(); } catch { j = {}; }
  const l = j && j.tamam && Array.isArray(j.rutinler) ? j.rutinler : [];
  rutinBolum.hidden = !l.length; rutinYok.hidden = l.length > 0; rutinD.hidden = !l.length; rutinD.sayi.textContent = l.length ? String(l.length) : '';
  bolumBasligi(); ozetYaz();
  rutinListe.replaceChildren(...l.map((r) => {
    const k = el('article', 'ag-kart'); k.setAttribute('role', 'listitem');
    const bas = el('div', 'ag-bas'), d = dugmeYap('Çalıştır'), not = el('div', 'ag-not');
    not.setAttribute('aria-live', 'polite'); d.style.marginLeft = 'auto';
    bas.append(el('span', 'ag-ad', String(r.baslik || r.ad)), d);
    const meta = el('div', 'ag-meta', '“' + (r.tetik || []).join('”, “') + '” · ' + r.adim + ' adım' + (r.maestro_turu ? ' · sonda Maestro' : ''));
    if (r.aciklama) meta.title = r.aciklama;
    d.addEventListener('click', async () => {
      d.disabled = true; not.className = 'ag-not iyi'; not.textContent = 'Çalışıyor…';
      let s;
      try {
        const y = await fetch('/api/rutin/calistir', { method: 'POST', credentials: 'same-origin', cache: 'no-store', headers: YAZ, body: JSON.stringify({ ad: r.ad }) });
        s = await y.json().catch(() => ({ tamam: false, neden: 'HTTP ' + y.status }));
      } catch { s = { tamam: false, neden: 'panele ulaşılamadı' }; }
      d.disabled = false;
      not.className = 'ag-not' + (s.tamam && s.durum === 'tamam' ? ' iyi' : '');
      not.textContent = s.tamam ? String(s.ozet || '') : 'Çalışmadı: ' + String(s.neden || 'bilinmiyor');
    });
    k.append(bas, meta, not);
    return k;
  }));
}
dugme.addEventListener('click', () => ac());
kapatD.addEventListener('click', () => pencere.close());
pencere.addEventListener('click', (e) => { if (e.target === pencere) pencere.close(); });   // dışına tıklayınca kapat
pencere.addEventListener('close', ekleKapat);                                             // eşleştirme kodu pencereyle gider
pencere.addEventListener('close', () => { if (!TE.bekleyen && !TE.taraniyor) tvEkleKapat(); });   // süren ekleme yarıda bırakılmaz
pencere.addEventListener('close', () => {                                                 // yeniden açılınca genel bakış, süzgeçsiz
  G.ara = ''; ara.value = ''; G.durum = 'hepsi'; G.tur = 'hepsi'; G.aranan = null;
  sec({ bolum: 'genel' }); ciz();
  if (yolCoz(location.hash, D.ajanlar)) history.replaceState(null, '', location.pathname + location.search);
});
// Esc: önce aramayı temizler; telefonda ayrıntıdan listeye döner; sonra pencereyi kapatır (tarayıcının kendi davranışı).
// Hem tuşta hem 'cancel' olayında (Android geri hareketi tuş olayı yollamaz; tarayıcı 'cancel'ı kullanıcı dokunuşu yoksa engelletmez).
function geriAdim() {
  if (ara.value) { ara.value = ''; G.ara = ''; ciz(); return true; }
  if (telefon() && sayfa.dataset.gorunum === 'bolum') { listeyeDon(); return true; }
  return false;
}
pencere.addEventListener('cancel', (e) => { if (geriAdim()) e.preventDefault(); });
ara.addEventListener('input', () => { G.ara = ara.value; if (telefon()) sayfa.dataset.gorunum = 'liste'; ciz(); gezinti.scrollTop = 0; });
ara.addEventListener('keydown', (e) => {          // aramadan ↓ ile listeye; Enter ilk sonucu açar
  const l = gezOgeleri();
  if (e.key === 'ArrowDown' && l.length) { e.preventDefault(); l[0].focus(); }
  else if (e.key === 'Enter') { const ilk = liste.querySelector('.ag-satir'); if (ilk) { e.preventDefault(); ilk.click(); } }
});
// Sol listede klavye: ↑ ↓ Home End odağı taşır (masaüstünde seçimi de değiştirir); "/" ya da Ctrl+K aramaya gider.
function gezOgeleri() { return [...gezinti.querySelectorAll('button.ag-gez')].filter((d) => d.offsetParent !== null); }
gezinti.addEventListener('keydown', (e) => {
  const l = gezOgeleri(), i = l.indexOf(document.activeElement), n = l.length;
  if (i < 0 || !n || e.ctrlKey || e.metaKey || e.altKey) return;
  const y = e.key === 'ArrowDown' ? (i + 1) % n : e.key === 'ArrowUp' ? (i - 1 + n) % n : e.key === 'Home' ? 0 : e.key === 'End' ? n - 1 : -1;
  if (y < 0) return;
  e.preventDefault(); l[y].focus();
  if (!telefon()) { const d = l[y]; if (d.dataset.ajan) sec({ ajan: d.dataset.ajan }); else if (d.dataset.bolum) sec({ bolum: d.dataset.bolum }); }
});
pencere.addEventListener('keydown', (e) => {
  if (e.key === 'Escape' && !e.defaultPrevented && geriAdim()) { e.preventDefault(); return; }
  const t = e.target, yazilir = t && (t.tagName === 'INPUT' || t.tagName === 'TEXTAREA' || t.tagName === 'SELECT' || t.isContentEditable);
  if ((e.key === '/' && !yazilir && !e.ctrlKey && !e.metaKey && !e.altKey) || ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k')) {
    e.preventDefault(); if (telefon()) sayfa.dataset.gorunum = 'liste'; ara.focus(); ara.select();
  }
});
// Ofis bağlantıları: önce bu pencere kapanır, sonra adres #ofis olur (pencereler üst üste binmez; Ofis'i ofis.js açar)
for (const b of [ofisD, ofisAltD, ofisKartD]) b.addEventListener('click', () => { if (pencere.open) pencere.close(); });
window.addEventListener('hashchange', () => { const r = yolCoz(location.hash, D.ajanlar); if (r) ac(r); });
window.matchMedia('(max-width:760px)').addEventListener('change', () => { if (pencere.open && !telefon()) { sayfa.dataset.gorunum = 'bolum'; rotaGuncelle(); } });
yenileD.addEventListener('click', async () => { yenileD.disabled = true; await Promise.all([yenile(), tvYenile(), rutinYenile()]); yenileD.disabled = false; });
// süzgeç çipleri (sayılar süzgeçten önceki etkin ajanlar: ajanGruplari().sayim)
function cipYap(kap, grup, ad, etiket) {
  const d = el('button', 'ag-suz'); d.type = 'button'; d.dataset.ad = ad;
  d.sayi = el('b'); d.append(etiket + ' ', d.sayi);
  d.addEventListener('click', () => { G[grup] = G[grup] === ad && ad !== 'hepsi' ? 'hepsi' : ad; ciz(); });
  kap.append(d);
  return d;
}
const durumCipleri = DURUM_SUZGEC.map((x) => cipYap(suzDurum, 'durum', x.ad, x.etiket));
const turCipleri = TURLER.map((x) => cipYap(suzTur, 'tur', x.ad, x.etiket));
const grupBasliklari = new Map(TURLER.map((t) => { const h = el('h4', 'ag-grup-ad', t.etiket + ' '); h.sayi = el('b'); h.append(h.sayi); h.setAttribute('role', 'presentation'); return [t.ad, h]; }));
function bolumBasligi() { digerAd.hidden = tvD.hidden && rutinD.hidden; }
function ozetYaz() {                             // Genel bakış: özet kutuları (ajanOzeti: kenar çubuğuyla aynı kural)
  const etkin = D.ajanlar.filter(etkinMi), o = ajanOzeti(D.ajanlar, (D.surum || {}).yayinda), yok = D.erisim === false;
  const kutu = (ad, deger, alt, sinif) => { const k = el('div'); if (sinif) k.dataset.sinif = sinif; const dd = el('dd', null, deger); if (alt) dd.append(el('small', null, alt)); k.append(el('dt', null, ad), dd); return k; };
  const kutular = [];
  if (!D.yuklendi || (yok && !etkin.length)) kutular.push(kutu('Çevrimiçi', yok ? 'bilinmiyor' : '…', yok ? 'merkez yanıt vermiyor' : 'liste yükleniyor', yok ? 'kotu' : ''));
  else {
    kutular.push(kutu('Çevrimiçi', o.metin, etkin.length ? (yok ? 'son bilinen durum' : etkin.length - etkin.filter((a) => a.cevrimici).length ? (etkin.length - etkin.filter((a) => a.cevrimici).length) + ' cihaz çevrimdışı' : 'hepsi bağlı') : 'kayıtlı ajan yok', yok ? 'kotu' : o.sinif === 'iyi' ? 'iyi' : ''));
    kutular.push(kutu('Güncelleme', o.ipucu ? (o.basarisiz ? 'sorun var' : 'sürüyor') : 'güncel', o.ipucu || 'bütün ajanlar yayındaki sürümde ya da ayrı güncelleniyor', o.basarisiz ? 'uyari' : ''));
  }
  if (TV.yuklendi && !TV.eski) kutular.push(kutu('Televizyonlar', String(TV.cihazlar.length), TV.cihazlar.filter((c) => c.ulasilabilir === true).length + ' ulaşılabilir'));
  if (!rutinD.hidden) kutular.push(kutu('Rutinler', rutinD.sayi.textContent || '0', 'tek sözle çalışır'));
  ozet.replaceChildren(...kutular);
}

// ---------- televizyonlar (Aşama 10.4) ----------
const TV = { cihazlar: [], kartlar: new Map(), yuklendi: false, eski: false };
async function tvYenile() {
  let j = {};
  try {
    const r = await fetch('/api/ag/tv', { credentials: 'same-origin', cache: 'no-store' });
    j = await r.json().catch(() => ({}));
  } catch { j = {}; }
  if (j && j.tamam && Array.isArray(j.cihazlar)) {
    TV.cihazlar = j.cihazlar.filter((c) => c && /^tv_[0-9a-f]{12}$/.test(c.id || ''));
    TV.yuklendi = true; TV.eski = j.merkez_eski === true;         // eski merkez (/yerel/tv yok): bölüm gizli
  }
  tvCiz();
}
function tvKartAl(c) {
  let k = TV.kartlar.get(c.id);
  if (k) return k;
  k = { id: c.id, mesgul: null, onay: false };
  k.kok = el('article', 'ag-kart ag-tv-kart'); k.kok.setAttribute('role', 'listitem');
  const bas = el('div', 'ag-bas');
  k.nokta = el('i', 'ag-nokta'); k.ad = el('span', 'ag-ad'); k.durum = el('span', 'ag-durum'); k.model = el('div', 'ag-meta');
  bas.append(k.nokta, k.ad, k.durum);
  k.not = el('div', 'ag-not'); k.not.setAttribute('aria-live', 'polite');
  k.kok.append(bas, k.model);
  for (const satir of [1, 2]) {
    const s = el('div', 'ag-kisayol ag-tv-tuslar'); s.setAttribute('aria-label', 'Kumanda');
    for (const t of TV_TUSLARI.filter((x) => x.satir === satir)) {
      const d = dugmeYap(t.etiket); d.dataset.tus = t.ad; d.title = t.ipucu; d.setAttribute('aria-label', t.ipucu);
      d.addEventListener('click', () => tvBas(k, t.ad));
      s.append(d);
    }
    k.kok.append(s);
  }
  // Kaydı silme: yalnız merkezdeki kayıt (televizyona dokunulmaz); satır içi "emin misiniz" adımıyla.
  k.eylem = el('div', 'ag-duzen'); k.eylem.style.marginTop = 'var(--a-2)';
  k.bSil = dugmeYap('Kaydı sil', 'tehlikeli'); k.bSil.title = 'Kaydı merkezden siler; televizyona dokunmaz';
  k.eylem.append(k.bSil);
  k.onayKutu = el('div', 'ag-onay'); k.onayKutu.hidden = true;
  const onayP = el('p'), silD = dugmeYap('Sil', 'tehlikeli ana'), vazD = dugmeYap('Vazgeç'), onaySatir = el('div', 'ag-duzen');
  onaySatir.append(silD, vazD); k.onayKutu.append(onayP, onaySatir);
  k.bSil.addEventListener('click', () => {
    onayP.textContent = '';
    onayP.append('Kayıt silinsin mi: ', el('b', null, (k.c && k.c.ad) || k.id), '? Televizyona dokunulmaz; televizyondaki ADB yetkisi kalır, yeniden eklemek “Televizyon ekle” ile pencere açmadan olur.');
    k.onay = true; tvCiz(); silD.focus();
  });
  vazD.addEventListener('click', () => { k.onay = false; tvCiz(); k.bSil.focus(); });
  silD.addEventListener('click', () => tvSil(k));
  k.kok.append(k.eylem, k.onayKutu, k.not);
  TV.kartlar.set(c.id, k);
  return k;
}
function tvCiz() {
  const yok = D.erisim === false;
  tvBolum.hidden = !TV.yuklendi || TV.eski; tvYok.hidden = !tvBolum.hidden;
  tvD.hidden = tvBolum.hidden; tvD.sayi.textContent = TV.cihazlar.length ? String(TV.cihazlar.length) : ''; bolumBasligi(); ozetYaz();
  tvBos.hidden = TV.cihazlar.length > 0;
  tvEkleD.disabled = yok || !tvEkleBolum.hidden;
  tvEkleD.title = yok ? 'Merkez yanıt vermiyor' : 'Ajanın ağında Fire TV / Android TV arar ve seçtiğinizi adıyla ekler (televizyonda izin istenir)';
  const istenen = TV.cihazlar.map((c) => { const k = tvKartAl(c); k.c = c; return k.kok; });
  const mevcut = [...tvListe.children];
  if (istenen.length !== mevcut.length || istenen.some((e, i) => e !== mevcut[i])) for (const e of istenen) tvListe.append(e);
  const var_ = new Set(TV.cihazlar.map((c) => c.id));
  for (const [id, k] of TV.kartlar) if (!var_.has(id)) { k.kok.remove(); TV.kartlar.delete(id); }
  for (const k of TV.kartlar.values()) {
    const c = k.c || {}, d = tvDurumu(c);
    k.kok.dataset.durum = d.sinif === 'yakin' ? 'cevrimici' : 'cevrimdisi';
    k.ad.textContent = c.ad || c.id; k.ad.title = c.id;
    k.durum.textContent = d.metin; k.durum.title = c.son_gorulme ? 'Son görülme: ' + tamZaman(c.son_gorulme) : '';
    k.model.textContent = [c.model, c.surum].filter(Boolean).join(' · ');
    k.eylem.hidden = k.onay; k.onayKutu.hidden = !k.onay;
    for (const b of k.kok.querySelectorAll('button')) { b.disabled = !!k.mesgul || yok; }
  }
  tvEkleGuncelle();
  if (G.secili) { const k = kartlar.get(G.secili); if (k && k.a) tvOzetCiz(k); }
}
async function tvPost(yol, govde) {                // tek JSON yanıtlı televizyon yönetim uçları (tarama, ekleme, silme)
  try {
    const r = await fetch(yol, { method: 'POST', credentials: 'same-origin', cache: 'no-store', headers: YAZ, body: JSON.stringify(govde) });
    const j = await r.json().catch(() => ({ tamam: false, neden: 'HTTP ' + r.status }));
    if (j.erisim === false) { D.erisim = false; D.neden = j.neden || ''; }
    return r.ok ? j : { ...j, tamam: false, neden: j.neden || 'HTTP ' + r.status };
  } catch { return { tamam: false, neden: 'panele ulaşılamadı; bağlantıyı denetleyin' }; }
}
async function tvSil(k) {
  if (k.mesgul) return;
  k.mesgul = 'sil'; k.not.className = 'ag-not iyi'; k.not.textContent = 'Siliniyor…';
  tvCiz();
  const j = await tvPost('/api/ag/tv/sil', { cihaz: k.id });
  k.mesgul = null; k.onay = false;
  k.not.className = 'ag-not' + (j.tamam ? ' iyi' : ''); k.not.textContent = j.tamam ? 'Kayıt silindi.' : 'Silinemedi: ' + (j.neden || 'bilinmeyen hata');
  if (j.tamam) { TV.cihazlar = TV.cihazlar.filter((c) => c.id !== k.id); tvYenile(); }
  tvCiz();
}

// ---------- televizyon ekle: tara → listele → adla ekle (tvBulunanSatirlari, tvEkleSonucMetni; TV-SAF) ----------
// Tarama televizyonda pencere açmaz. Ekleme açar ("USB hata ayıklamaya izin verilsin mi?") ve panel en çok TV_EKLE_ONAY_SN sn
// bekler; bu sürede satırda uyarı ve geri sayım durur. Aynı anda tek tarama ya da ekleme (panel de zorlar: "suruyor").
const TE = { taraniyor: false, bekleyen: null, baslangic: 0, sayac: 0, satirlar: [] };
const tvEkleDurum = el('div', 'ag-not'); tvEkleDurum.setAttribute('aria-live', 'polite');
const tvEkleOzet = el('ul', 'ag-uyarilar'), tvEkleListe = el('div', 'ag-liste'); tvEkleListe.setAttribute('role', 'list');
const tvAjanSec = el('select'); tvAjanSec.setAttribute('aria-label', 'Tarayan ajan');
const tvTaraD = dugmeYap('Tara', 'ana'), tvEkleKapatD = dugmeYap('Kapat');
{
  const h = el('h3', null, 'Televizyon ekle');
  const p = el('p', null, 'Televizyonda Ayarlar → Geliştirici seçenekleri → “ADB hata ayıklama” açık olmalı. Tarama televizyonda pencere açmaz; “Ekle” açar ve televizyonun başında onay gerekir.');
  const etiket = el('label', 'ag-hassas', 'Tarayan'); etiket.append(tvAjanSec);
  const satir = el('div', 'ag-duzen ag-tv-tara'); satir.append(etiket, tvTaraD, tvEkleKapatD, tvEkleDurum);
  tvEkleBolum.append(h, p, satir, tvEkleOzet, tvEkleListe);
}
tvEkleD.addEventListener('click', () => { tvEkleBolum.hidden = false; tvAjanSecCiz(); tvCiz(); tvTaraD.focus(); });
tvEkleKapatD.addEventListener('click', () => { tvEkleKapat(); tvEkleD.focus(); });
tvTaraD.addEventListener('click', tvTara);
function tvEkleKapat() {
  if (TE.bekleyen || TE.taraniyor) return;           // süren iş bitmeden kapanmaz (sonucu kaybolmasın)
  TE.satirlar = []; tvEkleListe.textContent = ''; tvEkleOzet.textContent = ''; tvEkleDurum.textContent = '';
  tvEkleBolum.hidden = true; tvCiz();
}
function tvAjanSecCiz() {                             // seçim kutusu: "bütün tv ajanları" + çevrimiçi tv ajanları
  const l = tvAjanSecenekleri(D.ajanlar), imza = l.map((a) => a.id + '=' + a.ad).join('|');
  if (tvAjanSec.dataset.imza === imza) return;
  const secili = tvAjanSec.value;
  tvAjanSec.textContent = '';
  const hepsi = el('option', null, l.length ? 'Bütün televizyon ajanları' : 'Ajan (çevrimiçi tv ajanı görünmüyor)'); hepsi.value = '';
  tvAjanSec.append(hepsi);
  for (const a of l) { const o = el('option', null, a.ad); o.value = a.id; tvAjanSec.append(o); }
  tvAjanSec.value = l.some((a) => a.id === secili) ? secili : '';
  tvAjanSec.dataset.imza = imza;
}
function tvEkleGuncelle() {                           // düğmelerin durumu (merkez erişimi, süren iş)
  if (tvEkleBolum.hidden) return;
  const yok = D.erisim === false, mesgul = TE.taraniyor || !!TE.bekleyen;
  if (!mesgul) tvAjanSecCiz();
  tvTaraD.disabled = yok || mesgul; tvAjanSec.disabled = yok || mesgul; tvEkleKapatD.disabled = mesgul;
  tvTaraD.textContent = TE.taraniyor ? 'Taranıyor…' : TE.satirlar.length ? 'Yeniden tara' : 'Tara';
  for (const r of TE.satirlar) tvSatirGuncelle(r, yok, mesgul);
}
async function tvTara() {
  if (TE.taraniyor || TE.bekleyen) return;
  TE.taraniyor = true; TE.satirlar = []; tvEkleListe.textContent = ''; tvEkleOzet.textContent = '';
  tvEkleDurum.className = 'ag-not iyi'; tvEkleDurum.textContent = 'Taranıyor… (birkaç saniye; televizyonda pencere açılmaz)';
  tvEkleGuncelle();
  const govde = {}; if (tvAjanSec.value) govde.uzerinden = tvAjanSec.value;
  const j = await tvPost('/api/ag/tv/bul', govde);
  TE.taraniyor = false;
  for (const o of tvTaramaOzeti(j)) tvEkleOzet.append(el('li', o.sinif === 'bilgi' ? 'bilgi' : null, o.metin));
  if (!j.tamam) { tvEkleDurum.className = 'ag-not'; tvEkleDurum.textContent = 'Taranamadı: ' + tvEkleHataMetni(j); tvEkleGuncelle(); return; }
  TE.satirlar = tvBulunanSatirlari(j).map(tvSatirYap);
  for (const r of TE.satirlar) tvEkleListe.append(r.kok);
  tvEkleDurum.className = 'ag-not iyi';
  tvEkleDurum.textContent = TE.satirlar.length ? TE.satirlar.length + ' televizyon bulundu.' + (j.not ? ' ' + j.not : '')
    : 'Televizyon bulunamadı: kapalı, başka ağda ya da “ADB hata ayıklama” kapalı olabilir.';
  if (!TE.satirlar.length) tvEkleDurum.className = 'ag-not';
  tvEkleGuncelle();
  const ilk = TE.satirlar.find((r) => r.s.eylem);
  if (ilk) ilk.girdi.focus();
}
function tvSatirYap(s) {
  const r = { s, sonuc: null };
  r.kok = el('article', 'ag-kart ag-tv-bulunan'); r.kok.setAttribute('role', 'listitem');
  const bas = el('div', 'ag-bas');
  r.ad = el('span', 'ag-ad'); r.adb = el('span', 'ag-surum'); r.kayitli = el('span', 'ag-etiket');
  bas.append(r.ad, r.adb, r.kayitli);
  r.meta = el('div', 'ag-meta');
  r.duzen = el('div', 'ag-duzen');
  r.girdi = el('input', 'ag-girdi'); r.girdi.maxLength = 64; r.girdi.autocomplete = 'off'; r.girdi.value = s.oneri;
  r.girdi.setAttribute('aria-label', 'Kayıt adı (' + s.adres + ')'); r.girdi.placeholder = 'örn. Salon TV';
  r.ekleD = dugmeYap(s.eylem === 'yeniden' ? 'Yeniden eşleştir' : 'Ekle', 'ana');
  r.duzen.append(r.girdi, r.ekleD);
  r.bekle = el('div', 'ag-tv-bekle'); r.bekle.hidden = true; r.bekle.setAttribute('role', 'status');
  r.bekle.append(el('b', null, 'Televizyona bakın: '), 'çıkan “USB hata ayıklamaya izin verilsin mi?” penceresinde “Bu bilgisayardan her zaman izin ver”i işaretleyip TAMAM\'a basın.');
  r.sure = el('span', 'ag-sure'); r.bekle.append(r.sure);
  r.not = el('div', 'ag-not'); r.not.setAttribute('aria-live', 'polite');
  r.kok.append(bas, r.meta, r.duzen, r.bekle, r.not);
  r.ekleD.addEventListener('click', () => tvEkle(r));
  r.girdi.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); tvEkle(r); } });
  r.girdi.addEventListener('input', () => { if (r.not.dataset.ad) { r.not.textContent = ''; delete r.not.dataset.ad; } });
  return r;
}
function tvSatirGuncelle(r, yok, mesgul) {
  const s = r.s, adb = TV_ADB[s.adb] || TV_ADB.bilinmiyor;
  r.kok.dataset.durum = s.eylem || s.kayitli ? 'cevrimici' : 'cevrimdisi';
  r.ad.textContent = s.ad || s.model || 'Adsız televizyon';
  r.adb.textContent = adb.metin; r.adb.dataset.renk = adb.renk;
  r.kayitli.hidden = !s.kayitli; r.kayitli.textContent = 'kayıtlı: ' + s.kayitli;
  r.meta.textContent = [s.ad && s.model, s.adres, s.ajanAd && s.ajanAd + ' üzerinden'].filter(Boolean).join(' · ');
  r.duzen.hidden = !s.eylem;
  r.girdi.disabled = r.ekleD.disabled = yok || mesgul;
  r.ekleD.title = yok ? 'Merkez yanıt vermiyor' : s.eylem === 'yeniden' ? 'Kayıtlı ama eşleşmemiş: yeniden eşleştirir (televizyonda izin istenir)' : 'Eşleştirir ve kaydeder (televizyonda izin istenir)';
  const bekliyor = TE.bekleyen === r;
  r.bekle.hidden = !bekliyor;
  if (bekliyor) r.sure.textContent = tvBeklemeMetni((Date.now() - TE.baslangic) / 1000);
  if (!bekliyor && !r.sonuc && s.ipucu) { r.not.className = 'ag-not ipucu'; r.not.textContent = s.ipucu; }
}
async function tvEkle(r) {
  if (TE.bekleyen || TE.taraniyor || !r.s.eylem) return;
  const ad = r.girdi.value.split(/\s+/).filter(Boolean).join(' ');
  if (!tvAdGecerli(ad)) {
    r.not.className = 'ag-not'; r.not.dataset.ad = '1';
    r.not.textContent = 'Ad 1-64 karakter olmalı; harf, rakam, boşluk ve . , \' ( ) & + # / _ - : ! kullanılabilir.';
    r.girdi.focus(); return;
  }
  TE.bekleyen = r; TE.baslangic = Date.now(); r.sonuc = null;
  r.not.className = 'ag-not'; r.not.textContent = '';
  clearInterval(TE.sayac); TE.sayac = setInterval(() => { if (TE.bekleyen === r) r.sure.textContent = tvBeklemeMetni((Date.now() - TE.baslangic) / 1000); }, 1000);
  tvEkleDurum.className = 'ag-not iyi'; tvEkleDurum.textContent = (r.s.ad || r.s.adres) + ' ekleniyor…';
  tvEkleGuncelle();
  const govde = { adres: r.s.adres, ad }; if (r.s.ajan) govde.uzerinden = r.s.ajan;
  const j = await tvPost('/api/ag/tv/ekle', govde);
  clearInterval(TE.sayac); TE.bekleyen = null;
  const m = tvEkleSonucMetni(j);
  r.sonuc = m.durum;
  r.not.className = 'ag-not' + (m.durum === 'tamam' ? ' iyi' : ''); r.not.textContent = m.metin;
  tvEkleDurum.className = 'ag-not' + (m.durum === 'tamam' ? ' iyi' : ''); tvEkleDurum.textContent = m.durum === 'tamam' ? 'Eklendi.' : m.durum === 'onay' ? 'Televizyonda izin verilmedi.' : 'Eklenemedi.';
  if (m.durum === 'tamam') {
    r.s = { ...r.s, kayitli: (j.cihaz && j.cihaz.ad) || ad, adb: 'yetkili', eylem: null, ipucu: '' };
    await tvYenile();
  }
  tvCiz();
}
async function tvBas(k, ad) {
  if (k.mesgul) return;
  k.mesgul = ad; k.not.className = 'ag-not iyi'; k.not.textContent = ((TV_TUSLARI.find((x) => x.ad === ad) || {}).ipucu || ad) + '…';
  tvCiz();
  let j;
  try {
    const r = await fetch('/api/ag/tv', { method: 'POST', credentials: 'same-origin', cache: 'no-store', headers: YAZ, body: JSON.stringify({ cihaz: k.id, tus: ad }) });
    j = await r.json().catch(() => ({ tamam: false, neden: 'HTTP ' + r.status }));
  } catch { j = { tamam: false, neden: 'panele ulaşılamadı' }; }
  const m = tvSonucMetni(ad, j);
  k.mesgul = null; k.not.className = 'ag-not' + (m.durum === 'tamam' ? ' iyi' : ''); k.not.textContent = m.metin;
  tvCiz();
}
ekleD.addEventListener('click', ekleAc);

// ---------- liste satırları: ajan başına tek satır (ad, durum, sürüm, izin özeti, son görülme) ----------
const satirlar = new Map();      // ajan kimliği -> satır kaydı
function satirAl(id) {
  let s = satirlar.get(id);
  if (s) return s;
  s = { id };
  s.kap = el('div', 'ag-satir-kap'); s.kap.setAttribute('role', 'listitem');
  s.kok = el('button', 'ag-satir ag-gez'); s.kok.type = 'button'; s.kok.dataset.ajan = id;
  s.nokta = el('i', 'ag-nokta');
  const adK = el('span', 'ag-s-ad'); s.ad = el('span'); s.vars = el('span', 'ag-etiket', 'varsayılan'); s.yalniz = el('span', 'ag-etiket ag-yalniz', 'yalnız yönetilir');
  adK.append(s.ad, s.vars, s.yalniz);
  s.sistem = el('span', 'ag-s-sistem'); s.surum = el('span', 'ag-s-surum'); s.izin = el('span', 'ag-s-izin'); s.zaman = el('span', 'ag-s-zaman');
  s.izin.setAttribute('aria-hidden', 'true');
  s.harfler = IZINLER.map((z) => { const b = el('b', null, z.etiket.slice(0, 1)); s.izin.append(b); return b; });
  const alt = el('span', 'ag-s-alt'); alt.append(s.sistem, s.surum);
  s.kok.append(s.nokta, adK, s.zaman, alt, s.izin);
  s.kap.append(s.kok);
  s.kok.addEventListener('click', () => sec({ ajan: id }, { odak: telefon() }));
  satirlar.set(id, s);
  return s;
}
function satirGuncelle(s, a) {
  const durum = !etkinMi(a) ? 'iptal' : a.cevrimici ? 'cevrimici' : 'cevrimdisi', b = a.bilgi || {};
  s.kok.dataset.durum = durum;
  s.ad.textContent = a.ad || a.id; s.ad.title = a.id;
  s.vars.hidden = !a.varsayilan || durum === 'iptal';
  s.yalniz.hidden = true;                      // dar listede ad kısalmasın: "yalnız yönetilir" K harfinden (kapalı) ve ayrıntı başlığından okunur
  s.sistem.textContent = SISTEM[b.os] || (b.os === 'android' ? 'Android' : b.os) || '–';
  const rz = surumRozeti(a, (D.surum || {}).yayinda);
  s.surum.dataset.renk = rz.renk; s.surum.textContent = a.surum || '?'; s.surum.title = rz.metin;
  const oz = izinOzeti(a);
  oz.forEach((z, i) => {
    const h = s.harfler[i];
    h.dataset.acik = z.acik ? '1' : '0'; h.classList.toggle('yok', !z.uygun);
    h.title = z.uygun ? z.etiket + (z.acik ? ': açık' : ': kapalı') : '';
  });
  const zaman = durum === 'iptal' ? 'iptal edildi' : durum === 'cevrimici' ? 'çevrimiçi' : a.son_gorulme ? once(a.son_gorulme) : 'hiç bağlanmadı';
  s.zaman.textContent = zaman; s.zaman.title = a.son_gorulme ? 'Son görülme: ' + tamZaman(a.son_gorulme) : '';
  const izinYazi = oz.filter((z) => z.uygun).map((z) => z.etiket + (z.acik ? ' açık' : ' kapalı')).join(', ');
  s.kok.setAttribute('aria-label', `${a.ad || a.id}: ${zaman}, sürüm ${a.surum || '?'} (${rz.metin})${izinYazi ? ', ' + izinYazi : ''}. Ayrıntıyı aç`);
  if (G.secili === a.id) s.kok.setAttribute('aria-current', 'true'); else s.kok.removeAttribute('aria-current');
}

// ---------- ayrıntı ----------
const OLAYLAR = new Map();       // ajan kimliği -> son ag_olay'lar (yeniden eskiye, en çok 10; yalnız bu sayfa açıkken gelenler)
function bolum(baslikMetni, sinif) {
  const b = el('section', 'ag-bolum' + (sinif ? ' ' + sinif : '')); b.h = el('h3', null, baslikMetni); b.append(b.h);
  return b;
}
function kartAl(id) {
  let k = kartlar.get(id);
  if (k) return k;
  k = { id, a: null, duzen: false, onay: false, mesgul: false, uyan: null };
  k.kok = el('article', 'ag-kart'); k.kok.setAttribute('aria-labelledby', 'agAd-' + id);

  // başlık: ad, durum, sistem, sürüm ve güncelleme, son görülme; yeniden adlandır, varsayılan yap, uyandır
  const bas = el('section', 'ag-bolum ag-bas-kart'), kimlik = el('div', 'ag-kimlik');
  const h = el('h3', 'ag-baslik'); h.id = 'agAd-' + id; h.tabIndex = -1; k.baslik = h;
  k.nokta = el('i', 'ag-nokta'); k.ad = el('span', 'ag-ad'); k.vars = el('span', 'ag-etiket', 'varsayılan');
  k.yalniz = el('span', 'ag-etiket ag-yalniz', 'yalnız yönetilir');
  k.yalniz.title = 'Bu cihazdan Maestro\'ya konuşma kapalı; Maestro cihazı yönetmeye devam eder';
  h.append(k.nokta, k.ad, k.vars, k.yalniz);
  k.duzenKutu = el('div', 'ag-duzen'); k.duzenKutu.hidden = true;
  k.adGirdi = el('input', 'ag-girdi'); k.adGirdi.maxLength = 64; k.adGirdi.setAttribute('aria-label', 'Ajanın yeni adı'); k.adGirdi.autocomplete = 'off';
  const kaydet = dugmeYap('Kaydet', 'ana'), vazgec = dugmeYap('Vazgeç'); k.duzenNot = el('div', 'ag-not');
  k.duzenKutu.append(k.adGirdi, kaydet, vazgec, k.duzenNot);
  k.meta = el('div', 'ag-meta');
  k.ozellik = el('div', 'ag-ozellik');
  k.surum = el('span', 'ag-surum'); k.durum = el('span', 'ag-durum'); k.kilit = el('span', 'ag-cip'); k.masaDurum = el('span', 'ag-cip');
  k.masaDurum.setAttribute('aria-live', 'polite');
  k.ozellik.append(k.surum, k.durum, k.kilit, k.masaDurum);
  k.ghata = el('div', 'ag-meta ag-guncelleme-hata');
  kimlik.append(h, k.duzenKutu, k.meta, k.ozellik, k.ghata);
  k.basEylem = el('div', 'ag-bas-eylem');
  k.bVars = dugmeYap('Varsayılan yap'); k.bUyan = dugmeYap('Uyandır'); k.bAd = dugmeYap('Yeniden adlandır');
  k.bVars.title = 'Görevde ajan adı geçmezse bu ajana gider'; k.bUyan.title = 'Aynı ağdaki çevrimiçi bir ajandan Wake-on-LAN gönderir';
  k.basEylem.append(k.bVars, k.bUyan, k.bAd);
  k.cikti = el('div', 'ag-cikti'); k.cikti.hidden = true; k.cikti.setAttribute('aria-live', 'polite');
  k.ciktiPre = el('pre'); k.sonuc = el('div', 'ag-sonuc'); k.cikti.append(k.ciktiPre, k.sonuc);
  bas.append(kimlik);
  // çevrimdışı / iptal notu: ayrıntının neden kısıtlı olduğunu açıkça söyler
  k.halNot = el('p', 'ag-hal-not'); k.halNot.hidden = true; k.halNot.setAttribute('role', 'status');

  // Durum (2026-12-10): bağlantı, son görülme, sürüm ve güncelleme, sistem, cihaz adı, kullanıcı, oturum, tür (LISTE-SAF durumSatirlari)
  k.durumB = bolum('Durum'); k.durumlar = el('dl', 'ag-durumlar'); k.durumB.append(k.durumlar);

  // Eylemler (2026-12-10): başlıktaki düğmeler (varsayılan yap, uyandır, yeniden adlandır), uyandırma çıktısı ve Kısayollar
  // tek bölümde. Yetenek ve kapılar değişmedi; komut, Claude görevi ve dosya aktarımı burada BİLEREK yok (Maestro'dan, onay kartıyla).
  k.eylemB = bolum('Eylemler', 'ag-eylem');
  k.genelEylem = el('div', 'ag-eylem-alt'); k.genelEylem.append(k.basEylem, k.cikti);
  k.eylemNot = el('p', 'ag-eylem-not');
  k.eylemNot.append('Komut, Claude görevi ve dosya aktarımı burada yoktur: Maestro\'ya söyleyin, örneğin ', el('b', null, '“bu cihazda şunu çalıştır”'), ' (onay kartıyla yapılır).');

  // Kısayollar (Aşama 9.2): düğmeler ajanın yeteneklerine göre kartGuncelle'de kurulur (KISAYOLLAR tablosu).
  k.kisayolB = el('div', 'ag-eylem-alt'); k.kisayolB.append(el('h4', null, 'Kısayollar'));
  k.kisayol = el('div', 'ag-kisayol'); k.kisayol.setAttribute('aria-label', 'Kısayollar');
  k.kisayolNot = el('div', 'ag-not'); k.kisayolNot.setAttribute('aria-live', 'polite'); k.kisayolImza = '';
  k.kisayolB.append(k.kisayol);
  k.eylemB.append(k.genelEylem, k.kisayolB, k.eylemNot);

  // İzinler (2026-12-01): anahtarlar merkezdeki izni değiştirir (/api/ag/izin; yalnız sahibi). Altlarındaki küçük yazı
  // cihazdaki gerçek durumdur (bilgi.masa). Maestro'nun ajanı yönetmesi bunlardan etkilenmez.
  k.izinB = bolum('Ayarlar ve izinler');
  k.izinB.h.append(el('small', null, 'Maestro cihazı her durumda yönetir'));
  k.izin = {}; k.izinSatir = {}; k.izinDurum = {};
  for (const z of IZINLER) {
    const satir = el('div', 'ag-izin-satir'), yazi = el('div', 'ag-izin-yazi');
    const ad = el('b', null, IZIN_BASLIK[z.ad] || z.etiket); ad.id = 'agIzin-' + id + '-' + z.ad;
    const durum = el('span', 'ag-izin-durum');
    yazi.append(ad, el('span', null, IZIN_ACIKLAMA[z.ad] || z.ipucu), durum);
    const d = el('button', 'ag-anahtar'); d.type = 'button'; d.setAttribute('role', 'switch'); d.setAttribute('aria-labelledby', ad.id);
    d.addEventListener('click', () => islem(k, '/api/ag/izin', { ajan: k.id, [z.ad]: !izinDegerleri(k.a)[z.ad] }));
    satir.append(yazi, d); k.izinB.append(satir);
    k.izin[z.ad] = d; k.izinSatir[z.ad] = satir; k.izinDurum[z.ad] = durum;
  }
  // Masa (Aşama 7.4): alkış hassasiyeti panelde saklanır; ajan /masa/ayar ucundan okur (7.5).
  k.hassasSatir = el('div', 'ag-izin-satir');
  const hYazi = el('div', 'ag-izin-yazi'); hYazi.append(el('b', null, 'Alkış hassasiyeti'), el('span', null, 'Yüksek değer daha hafif alkışı da duyar.'));
  k.hassasSec = el('select', 'ag-sec'); k.hassasSec.setAttribute('aria-label', 'Alkış hassasiyeti (1-10)');
  for (let i = 1; i <= 10; i++) { const o = el('option', null, String(i)); o.value = String(i); k.hassasSec.append(o); }
  k.hassasSatir.append(hYazi, k.hassasSec); k.izinB.append(k.hassasSatir);
  // Alkış mikrofonu (2026-12-01): seçim panelde saklanır (masa-ayar.json), ajan /masa/ayar'dan okur; seçili aygıt takılı
  // değilse Windows varsayılanını dinler, takılınca ona döner. Seçim yalnız buradan; tepsi yalnız gösterir.
  k.mikSatir = el('div', 'ag-izin-satir');
  const mYazi = el('div', 'ag-izin-yazi');
  k.mikDurum = el('span', 'ag-izin-durum'); k.mikUyari = el('span', 'ag-izin-durum ag-mik-uyari'); k.mikUyari.setAttribute('role', 'status');
  mYazi.append(el('b', null, 'Alkış mikrofonu'), el('span', null, 'Çift alkışı dinleyen kayıt aygıtı. Takılı değilse Windows varsayılanı dinlenir.'), k.mikDurum, k.mikUyari);
  k.mikSec = el('select', 'ag-sec ag-mik-sec'); k.mikSec.setAttribute('aria-label', 'Alkış mikrofonu'); k.mikImza = ''; k.mikSecenek = [];
  k.mikSatir.append(mYazi, k.mikSec); k.izinB.append(k.mikSatir);
  k.mikSec.addEventListener('change', () => {
    const o = k.mikSecenek.find((x) => x.deger === k.mikSec.value);
    if (o && !o.yok) islem(k, '/api/masa/ayar', { ajan: k.id, mikrofon: o.secim });
  });
  k.izinNot = el('p', 'ag-izin-not'); k.izinB.append(k.izinNot);
  k.hassasSec.addEventListener('change', () => islem(k, '/api/masa/ayar', { ajan: k.id, hassasiyet: +k.hassasSec.value }));

  // Yetenekler: gruplu, okunur adlar (AYRINTI-SAF)
  k.yetenekB = bolum('Yetenekler'); k.yetenek = el('dl', 'ag-yetenekler'); k.yetenekB.append(k.yetenek);

  // Cihaz: ağ arayüzleri (IP/MAC tek tıkla kopyalanır), uyandırma tanılaması, koruma
  k.cihazB = bolum('Cihaz');
  k.aglarKap = el('div', 'ag-tablo-kap'); k.aglar = el('table', 'ag-aglar'); k.aglarKap.append(k.aglar);
  k.uyariBaslik = el('div', 'ag-alt-baslik', 'Uyandırma ve koruma');
  k.uyarilar = el('ul', 'ag-uyarilar');
  k.cihazB.append(k.aglarKap, k.uyariBaslik, k.uyarilar);

  // Televizyonlar: bu ajan üzerinden yönetilenler (kumanda soldaki Televizyonlar bölümünde)
  k.tvB = bolum('Televizyonlar'); k.tvOzet = el('ul', 'ag-tv-ozet'); k.tvB.append(k.tvOzet);

  // Son olaylar: zaman çizgisi (en çok 10)
  k.olayB = bolum('Son işler ve olaylar'); k.olayB.h.append(el('small', null, 'bu sayfa açıldığından beri (görevler sonuçlarıyla)'));
  k.olaylar = el('ol', 'ag-zaman'); k.olayB.append(k.olaylar);

  // Tehlikeli bölge: ayrı ve sakin. Durdurma kodu Maestro'dan istenir (onay kartıyla); kimlik iptali yazılı onayla.
  k.tehlikeB = bolum('Tehlikeli bölge', 'ag-tehlike');
  k.durdurSatir = el('div', 'ag-tehlike-satir');
  const dYazi = el('div'); dYazi.append(el('b', null, 'Durdurma kodu'), el('span', null, 'Windows servisini durdurmak ya da kaldırmak için tek kullanımlık kod. Maestro\'dan istenir; her zaman onay kartı çıkar.'));
  k.bDurdur = dugmeYap('Maestro\'ya yaz'); k.bDurdur.title = 'İsteği konsolun yazı alanına koyar; göndermek size kalır';
  k.durdurSatir.append(dYazi, k.bDurdur);
  // Kaldır ve iptal et (2026-12-11): çevrimiçi ve destekleyen ajanda cihazdan uzaktan kaldırır, sonra kimliği iptal eder;
  // değilse onay kutusu elle kaldırma adımlarını ve "yalnız kimliği iptal et" seçeneğini gösterir (kaldirmaDurumu).
  const kSatir = el('div', 'ag-tehlike-satir'), kYazi = el('div');
  kYazi.append(el('b', null, 'Kaldır ve iptal et'), el('span', null, 'Cihazdaki servisi, dosyaları ve otomatik başlangıcı siler, ardından kimliği iptal eder. Ajan çevrimiçi olmalı; değilse cihazda elle kaldırma adımları gösterilir.'));
  k.bKaldir = dugmeYap('Kaldır ve iptal et', 'tehlikeli');
  kSatir.append(kYazi, k.bKaldir);
  const iSatir = el('div', 'ag-tehlike-satir'), iYazi = el('div');
  iYazi.append(el('b', null, 'Kimliği iptal et'), el('span', null, 'Cihaz bir daha bağlanamaz; yeniden eklemek için yeni eşleştirme kodu gerekir. Cihazdaki servis ve dosyalar kalır.'));
  k.bIptal = dugmeYap('Kimliği iptal et', 'tehlikeli');
  iSatir.append(iYazi, k.bIptal);
  k.onayKutu = el('div', 'ag-onay'); k.onayKutu.hidden = true;
  k.onayMetin = el('p'); k.onayElle = el('div', 'ag-elle'); k.onayElle.hidden = true;
  k.onayGirdi = el('input', 'ag-girdi'); k.onayGirdi.autocomplete = 'off'; k.onayGirdi.setAttribute('aria-label', 'Onay için ajanın adı');
  k.onayD = dugmeYap('Kimliği iptal et', 'tehlikeli ana'); const onayVaz = dugmeYap('Vazgeç'); k.onayNot = el('div', 'ag-not');
  const onaySatir = el('div', 'ag-duzen'); onaySatir.append(k.onayGirdi, k.onayD, onayVaz, k.onayNot);
  k.onayKutu.append(k.onayMetin, k.onayElle, onaySatir);
  k.tehlikeB.append(k.durdurSatir, kSatir, iSatir, k.onayKutu);

  k.kok.append(bas, k.halNot, k.durumB, k.eylemB, k.izinB, k.yetenekB, k.cihazB, k.tvB, k.olayB, k.tehlikeB);

  k.bVars.addEventListener('click', () => islem(k, '/api/ag/varsayilan', { ajan: k.id }));
  k.bAd.addEventListener('click', () => { k.duzen = true; k.onay = false; k.adGirdi.value = k.a.ad || ''; k.duzenNot.textContent = ''; kartGuncelle(k); k.adGirdi.focus(); k.adGirdi.select(); });
  const duzenKapat = () => { k.duzen = false; k.duzenNot.textContent = ''; kartGuncelle(k); k.bAd.focus(); };
  const adKaydet = async () => {
    const yeni = k.adGirdi.value.split(/\s+/).filter(Boolean).join(' ');
    if (!yeni) { k.duzenNot.textContent = 'Ad boş olamaz.'; return; }
    if (yeni === k.a.ad) { duzenKapat(); return; }
    const j = await islem(k, '/api/ag/ad', { ajan: k.id, ad: yeni }, k.duzenNot);
    if (j.tamam) duzenKapat();
  };
  kaydet.addEventListener('click', adKaydet);
  vazgec.addEventListener('click', duzenKapat);
  k.adGirdi.addEventListener('keydown', (e) => {
    if (e.key === 'Enter') { e.preventDefault(); adKaydet(); } else if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); duzenKapat(); }
  });
  k.bUyan.addEventListener('click', () => uyandir(k));
  k.bDurdur.addEventListener('click', () => {
    const y = document.getElementById('yazi');
    if (!y) return;
    y.value = '“' + (k.a.ad || k.id) + '” için durdurma kodu üret';
    pencere.close(); y.focus(); y.dispatchEvent(new Event('input', { bubbles: true }));
  });
  const onayAc = (tur) => {
    k.onay = true; k.onayTur = tur; k.onayZorla = ''; k.duzen = false; k.onayGirdi.value = ''; k.onayNot.textContent = ''; k.onayD.disabled = true;
    onayMetniCiz(k); kartGuncelle(k); k.onayGirdi.focus();
  };
  k.bIptal.addEventListener('click', () => onayAc('iptal'));
  k.bKaldir.addEventListener('click', () => onayAc('kaldir'));
  const onayKapat = () => { const d = k.onayTur === 'kaldir' ? k.bKaldir : k.bIptal; k.onay = false; k.onayGirdi.value = ''; kartGuncelle(k); d.focus(); };
  onayVaz.addEventListener('click', onayKapat);
  k.onayGirdi.addEventListener('input', () => { k.onayD.disabled = k.mesgul || adDuzle(k.onayGirdi.value) !== adDuzle(k.a.ad) || !adDuzle(k.a.ad); });
  k.onayGirdi.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); onayKapat(); }
    else if (e.key === 'Enter') { e.preventDefault(); if (!k.onayD.disabled) k.onayD.click(); }
  });
  k.onayD.addEventListener('click', async () => {
    if (k.onayD.disabled) return;
    const kaldir = k.onayTur === 'kaldir' && k.onayUzaktan, ad = k.a.ad || k.id;
    if (kaldir) { k.onayNot.className = 'ag-not ipucu'; k.onayNot.textContent = 'Kaldırılıyor: ajan kodu doğruluyor, servis ve dosyalar siliniyor (bir dakikayı bulabilir)…'; }
    const j = await islem(k, kaldir ? '/api/ag/kaldir' : '/api/ag/iptal', { ajan: k.id, onay: k.onayGirdi.value }, k.onayNot);
    k.onayNot.className = 'ag-not';
    if (j.tamam) {
      k.sonIslem = !kaldir ? 'Cihazdaki servis ve dosyalar kaldı (yalnız kimlik iptal edildi).'
        : j.ayrildi ? 'Cihazdan kaldırıldı: servis, dosyalar ve otomatik başlangıç silindi.'
        : 'Ajan kaldırmayı kabul etti ama süresinde ayrılmadı; kimlik yine de iptal edildi. Cihazı denetleyin.';
      canliNot.textContent = ad + ': ' + k.sonIslem;
      k.onay = false; k.onayGirdi.value = ''; kartGuncelle(k);
    } else if (kaldir && ['cevrimdisi', 'yetenek_yok', 'desteklenmiyor'].includes(j.kod)) {
      k.onayZorla = j.kod; onayMetniCiz(k); kartGuncelle(k);
      k.onayNot.textContent = 'İşlem yapılmadı: ' + (j.neden || j.kod);
    }
  });
  kartlar.set(id, k);
  return k;
}

// Onay kutusunun metni: kimlik iptali ya da "Kaldır ve iptal et" (uzaktan; değilse elle adımlar + yalnız iptal).
function onayMetniCiz(k) {
  k.onayMetin.textContent = ''; k.onayElle.textContent = ''; k.onayElle.hidden = true;
  const adB = () => el('b', null, k.a.ad || '');
  if (k.onayTur !== 'kaldir') {
    k.onayUzaktan = false; k.onayD.textContent = 'Kimliği iptal et';
    k.onayMetin.append('Kimlik kalıcı olarak iptal edilir: cihaz bir daha bağlanamaz, yeniden eklemek için yeni eşleştirme kodu gerekir. Cihazdaki servis ve dosyalar kalır. Onaylamak için ajanın adını yazın: ', adB());
    return;
  }
  let d = kaldirmaDurumu(k.a);
  if (k.onayZorla && d.uzaktan) d = { ...d, uzaktan: false, neden: k.onayZorla,
    metin: k.onayZorla === 'cevrimdisi' ? 'Ajan çevrimdışı: cihazdaki kaldırma uzaktan yapılamaz.' : 'Ajan kendini bu kipte kaldıramıyor (eski sürüm ya da servis değil).' };
  k.onayUzaktan = d.uzaktan;
  if (d.uzaktan) {
    k.onayD.textContent = 'Kaldır ve iptal et';
    k.onayMetin.append('Cihazdaki servis, dosyalar ve otomatik başlangıç silinir, ardından kimlik iptal edilir; geri alınamaz. Kaldırma kodu ajana doğrudan iletilir, hiçbir yerde gösterilmez. Onaylamak için ajanın adını yazın: ', adB());
    return;
  }
  k.onayD.textContent = 'Yalnız kimliği iptal et';
  k.onayMetin.append(d.metin);
  if (d.elle) {
    const ust = el('div', 'ag-elle-ust'), pre = el('pre', null, d.elle.satirlar.join('\n')), kopya = dugmeYap('Kopyala');
    kopya.addEventListener('click', async () => { canliNot.textContent = (await panoya(d.elle.satirlar.join('\n'))) ? 'Adımlar kopyalandı' : 'Kopyalanamadı'; });
    ust.append(el('span', null, 'Cihazda elle kaldırma (' + d.elle.kabuk + '; kod gerekmez):'), kopya);
    k.onayElle.append(ust, pre);
  } else k.onayElle.append(el('div', 'ag-elle-ust', 'Bu cihaz türü için elle adım yok: uygulamayı cihazda kaldırın.'));
  const son = el('p'); son.append('Yine de yalnız kimliği iptal etmek için (cihazdaki servis kalır) ajanın adını yazın: ', adB());
  k.onayElle.append(son); k.onayElle.hidden = false;
}

async function islem(k, yol, govde, notEl) {
  k.mesgul = true; kartGuncelle(k);
  const j = await istek(yol, govde);
  k.mesgul = false;
  if (!j.tamam && notEl) notEl.textContent = 'İşlem yapılmadı: ' + (j.neden || 'bilinmeyen hata');
  else if (!j.tamam) { k.uyan = { satirlar: [], durum: 'hata', sonuc: 'İşlem yapılmadı: ' + (j.neden || 'bilinmeyen hata') }; ciktiCiz(k); }
  kartGuncelle(k);
  return j;
}

function kartGuncelle(k) {
  const a = k.a; if (!a) return;
  const durum = !etkinMi(a) ? 'iptal' : a.cevrimici ? 'cevrimici' : 'cevrimdisi', b = a.bilgi || {}, yok = D.erisim === false, iptal = durum === 'iptal';
  k.kok.dataset.durum = durum;
  k.ad.textContent = a.ad || a.id; k.ad.title = a.id; k.ad.hidden = k.duzen;
  k.vars.hidden = !a.varsayilan || iptal || k.duzen;
  k.yalniz.hidden = iptal || k.duzen || !yalnizYonetilir(a);
  k.duzenKutu.hidden = !k.duzen;
  k.durum.textContent = iptal ? 'İptal edildi' : durum === 'cevrimici' ? 'Çevrimiçi'
    : 'Çevrimdışı · ' + (a.son_gorulme ? 'son görülme ' + once(a.son_gorulme) : 'hiç bağlanmadı');
  k.durum.title = a.son_gorulme ? 'Son görülme: ' + tamZaman(a.son_gorulme) : '';
  const sistem = SISTEM[b.os] || b.os || '';
  k.meta.textContent = [sistem && (sistem + (b.arch ? ' · ' + b.arch : '')), b.host, b.kullanici && 'kullanıcı ' + b.kullanici].filter(Boolean).join(' · ');
  const rz = surumRozeti(a, (D.surum || {}).yayinda), g = b.guncelleme || {};
  k.surum.dataset.renk = rz.renk; k.surum.textContent = (rz.metin.includes('son sürüm') ? '' : 'Sürüm ' + (a.surum || '?') + ' · ') + rz.metin;
  k.surum.title = ['Merkezin güncelleme bilgisi: ' + guncellemeSutunu(a, (D.surum || {}).yayinda), g.son_kontrol && 'son denetim ' + tamZaman(g.son_kontrol),
    g.hedef_surum && 'hedef ' + g.hedef_surum].filter(Boolean).join(' · ');
  k.ghata.hidden = !rz.neden; k.ghata.textContent = rz.neden ? 'Güncelleme: ' + rz.neden : '';
  const kilit = durum === 'cevrimici' ? kilitDurumu(a) : null;
  k.kilit.textContent = kilit === null ? '' : kilit ? 'Oturum kilitli' : 'Oturum açık';
  const md = masaDurumYazisi(a);
  k.masaDurum.textContent = md ? 'Masa: ' + md : '';
  k.basEylem.hidden = iptal || k.duzen || k.onay;
  k.bVars.hidden = !!a.varsayilan; k.bUyan.hidden = !!a.cevrimici;
  // Durum bölümü ve çevrimdışı / iptal notu
  k.durumlar.textContent = '';
  for (const r of durumSatirlari(a, (D.surum || {}).yayinda)) {
    const kutu = el('div'), dd = el('dd', null, r.deger);
    if (r.sinif) kutu.dataset.sinif = r.sinif;
    if (r.ek) dd.append(el('small', null, r.ek));
    kutu.append(el('dt', null, r.ad), dd); k.durumlar.append(kutu);
  }
  k.halNot.hidden = durum === 'cevrimici'; k.halNot.dataset.hal = durum; k.halNot.textContent = '';
  if (iptal) k.halNot.append(el('b', null, 'Kimlik iptal edildi. '), k.sonIslem ? k.sonIslem + ' ' : '', 'Bu cihaz bağlanamaz ve işlem yapılamaz; yeniden eklemek için Genel bakıştaki “Ajan ekle” ile yeni eşleştirme kodu üretin.');
  else if (durum === 'cevrimdisi') k.halNot.append(el('b', null, 'Cihaz çevrimdışı. '), 'Kısayollar ve cihazdaki canlı durum görünmez; aşağıdaki bilgiler son bildirilenlerdir. '
    + (ortakAgVar(a) ? 'Aynı ağda çevrimiçi bir ajan var: “Uyandır” ile açmayı deneyebilirsiniz.' : 'Uyandırma için aynı ağda çevrimiçi bir ajan gerekir.'));
  for (const d of [k.bVars, k.bAd, k.bUyan, k.bIptal, k.bKaldir, k.bDurdur]) {
    if (d.dataset.ipucu === undefined) d.dataset.ipucu = d.title;
    d.disabled = k.mesgul || yok; d.title = yok ? 'Merkez yanıt vermiyor' : d.dataset.ipucu;
  }
  k.bDurdur.disabled = k.mesgul;                    // yalnız konsola yazar; merkez erişimi gerekmez
  k.bUyan.disabled = k.mesgul || yok || (k.uyan && k.uyan.durum === 'suruyor');

  // izinler
  const ma = masaAyar(a.id), masaVar = masaUygun(a), anahtarlar = izinAnahtarlari(a), yerel = izinYerelDurum(a), degerler = izinDegerleri(a);
  k.izinB.hidden = iptal;
  for (const z of IZINLER) {
    const d = k.izin[z.ad], s = anahtarlar.find((x) => x.ad === z.ad);
    k.izinSatir[z.ad].hidden = !s;
    if (!s) continue;
    d.setAttribute('aria-checked', s.acik ? 'true' : 'false');
    d.disabled = k.mesgul || yok;
    d.title = yok ? 'Merkez yanıt vermiyor' : s.ipucu + (s.acik ? '; kapatmak için tıklayın' : '; açmak için tıklayın');
    const etkisiz = z.ad !== 'masa' && !z.bagimsiz && !degerler.masa;
    k.izinSatir[z.ad].classList.toggle('etkisiz', etkisiz);
    k.izinDurum[z.ad].textContent = etkisiz ? 'Konuşma kapalıyken etkisiz' + (yerel[z.ad] ? ' · ' + yerel[z.ad] : '') : yerel[z.ad];
  }
  k.hassasSatir.hidden = !masaVar;
  k.hassasSec.disabled = k.mesgul || yok;
  if (document.activeElement !== k.hassasSec) k.hassasSec.value = String(ma.hassasiyet);
  // alkış mikrofonu: seçenekler değişince (ve seçim kutusu odakta değilken) yeniden kurulur
  const ms = mikrofonSecenekleri(a, ma.mikrofon), mdu = mikrofonDurumu(a);
  k.mikSatir.hidden = !masaVar;
  if (document.activeElement !== k.mikSec) {
    const imza = JSON.stringify(ms);
    if (imza !== k.mikImza) {
      k.mikImza = imza; k.mikSecenek = ms.secenekler; k.mikSec.textContent = '';
      for (const o of ms.secenekler) { const e = el('option', null, o.etiket); e.value = o.deger; k.mikSec.append(e); }
    }
    k.mikSec.value = ms.secili;
  }
  k.mikSec.disabled = k.mesgul || yok;
  k.mikSec.title = (ms.secenekler.find((o) => o.deger === ms.secili) || {}).etiket || '';
  k.mikDurum.textContent = mdu.yazi; k.mikUyari.textContent = mdu.uyari;
  k.izinNot.textContent = masaVar ? '' : 'Alkışla dinleme ve el kontrolü yalnız masa penceresi olan Windows ajanında.';

  // kısayollar ve Eylemler bölümünün görünürlüğü (iptal edilmiş ajanda eylem yok)
  kisayolCiz(k, yok);
  ciktiCiz(k);
  k.genelEylem.hidden = k.basEylem.hidden && k.cikti.hidden;
  k.eylemB.hidden = iptal || (k.genelEylem.hidden && k.kisayolB.hidden);

  // yetenekler
  const gruplar = yetenekGruplari(a);
  k.yetenek.textContent = '';
  for (const gr of gruplar) {
    const dd = el('dd');
    for (const o of gr.ogeler) { const s = el('span', null, o.etiket); s.title = o.ad; dd.append(s); }
    k.yetenek.append(el('dt', null, gr.etiket), dd);
  }

  // cihaz: ağ arayüzleri
  const aglar = Array.isArray(b.ag) ? b.ag : [];
  k.aglar.textContent = '';
  if (aglar.length) {
    const ust = el('tr'); for (const s of ['Arayüz', 'IP', 'MAC', 'Ağ', 'Bağlantı']) ust.append(el('th', null, s));
    const thead = el('thead'); thead.append(ust); const tbody = el('tbody');
    for (const n of aglar) {
      const tr = el('tr');
      tr.append(el('td', null, n.ad || 'ağ'), kopyaHucre(n.ip), kopyaHucre(n.mac), el('td', null, n.cidr ? String(n.cidr).replace(/^.*\//, '/') : '–'),
        el('td', null, n.kablolu === true ? 'kablolu' : n.kablolu === false ? 'kablosuz' : '–'));
      tbody.append(tr);
    }
    k.aglar.append(thead, tbody);
  } else k.aglar.append(el('caption', 'ag-meta', iptal ? 'Ağ bilgisi yok.' : 'Ağ bilgisi bildirilmedi.'));
  k.uyarilar.textContent = '';
  if (!iptal) for (const [m, sinif] of uyarilar(a)) k.uyarilar.append(el('li', sinif || null, m));
  if (!iptal && !k.uyarilar.children.length) k.uyarilar.append(el('li', 'bilgi', b.uyanma ? 'Uyandırma tanılamasında sorun yok.' : 'Uyandırma tanılaması bildirilmedi.'));
  k.uyariBaslik.hidden = iptal;

  tvOzetCiz(k);
  olayCiz(k);

  // tehlikeli bölge
  k.tehlikeB.hidden = iptal;
  k.durdurSatir.hidden = b.os !== 'windows';
  k.bIptal.hidden = k.onay; k.bKaldir.hidden = k.onay;
  // Kaldırma onayı açıkken ajan çevrimdışı olursa (ya da geri gelirse) kutu kendi kipine geçer.
  if (k.onay && k.onayTur === 'kaldir' && !k.mesgul && !k.onayZorla && kaldirmaDurumu(a).uzaktan !== k.onayUzaktan) onayMetniCiz(k);
  k.onayKutu.hidden = !k.onay || iptal;
  if (k.onay) k.onayD.disabled = k.mesgul || yok || !adDuzle(a.ad) || adDuzle(k.onayGirdi.value) !== adDuzle(a.ad);
  ciktiCiz(k);
}

function kopyaHucre(deger) {                       // IP / MAC: tek tıkla panoya; düğme yazısı değişmez, sonuç canlı bölgede okunur
  const td = el('td');
  if (!deger) { td.textContent = '–'; return td; }
  const d = el('button', 'ag-kopya', String(deger)); d.type = 'button'; d.title = 'Kopyala: ' + deger; d.setAttribute('aria-label', deger + ', kopyala');
  d.addEventListener('click', async () => {
    const tamam = await panoya(String(deger));
    d.dataset.durum = tamam ? 'tamam' : 'hata'; canliNot.textContent = tamam ? 'Kopyalandı: ' + deger : 'Kopyalanamadı';
    setTimeout(() => { delete d.dataset.durum; }, 1400);
  });
  td.append(d);
  return td;
}

function tvOzetCiz(k) {                            // ayrıntıdaki Televizyonlar: bu ajan üzerinden ulaşılanlar (son_ajan_ad)
  const a = k.a || {}, l = TV.cihazlar.filter((c) => c.son_ajan_ad && c.son_ajan_ad === a.ad);
  k.tvB.hidden = !l.length || !etkinMi(a);
  k.tvOzet.textContent = '';
  for (const c of l) {
    const li = el('li'), d = tvDurumu(c), git = dugmeYap('Kumanda');
    li.dataset.durum = d.sinif === 'yakin' ? 'cevrimici' : 'cevrimdisi';
    li.append(el('i', 'ag-nokta'), el('b', null, c.ad || c.id), el('span', null, [c.model, c.ulasilabilir ? 'ulaşılabilir' : 'ulaşılamıyor'].filter(Boolean).join(' · ')), git);
    git.title = 'Televizyonlar bölümündeki kumandaya gider';
    git.addEventListener('click', () => {
      sec({ bolum: 'televizyonlar' });
      const tk = TV.kartlar.get(c.id);
      if (tk) { tk.kok.scrollIntoView({ block: 'center' }); const ilk = tk.kok.querySelector('button'); if (ilk) ilk.focus(); }
    });
    k.tvOzet.append(li);
  }
}

function olayCiz(k) {
  const l = OLAYLAR.get(k.id) || [];
  k.olaylar.textContent = '';
  for (const o of l) {
    const m = olayMetni(o), li = el('li'), t = el('time'), z = Date.parse(o.zaman || '') || o.alindi;
    li.dataset.tur = m.tur;
    t.dateTime = new Date(z).toISOString(); t.textContent = new Date(z).toLocaleTimeString('tr-TR', { hour: '2-digit', minute: '2-digit' });
    t.title = tamZaman(new Date(z).toISOString()) + ' · ' + once(new Date(z).toISOString());
    li.append(t, el('span', null, m.metin));
    k.olaylar.append(li);
  }
}

function kisayolCiz(k, yok) {
  const l = kisayolDugmeleri(k.a), imza = l.map((x) => x.ad).join(',');
  k.kisayolB.hidden = !l.length || k.duzen || k.onay;
  if (imza !== k.kisayolImza) {                  // düğme takımı değiştiyse yeniden kur (yetenek ya da çevrimiçi durumu)
    k.kisayolImza = imza; k.kisayol.textContent = ''; k.kisayolNot.textContent = '';
    for (const x of l) {
      const d = dugmeYap(x.etiket); d.dataset.kisayol = x.ad; d.title = x.ipucu || '';
      d.addEventListener('click', () => kisayolCalistir(k, x.ad));
      k.kisayol.append(d);
    }
    k.kisayol.append(k.kisayolNot);
  }
  for (const d of k.kisayol.querySelectorAll('button')) d.disabled = !!k.kisayolMesgul || yok;
}

async function kisayolCalistir(k, ad) {
  if (k.kisayolMesgul) return;
  k.kisayolMesgul = ad; k.kisayolNot.className = 'ag-not iyi'; k.kisayolNot.textContent = (KISAYOLLAR.find((x) => x.ad === ad) || {}).etiket + '…';
  kartGuncelle(k);
  let j;
  try {
    const r = await fetch('/api/ag/kisayol', { method: 'POST', credentials: 'same-origin', cache: 'no-store', headers: YAZ, body: JSON.stringify({ ajan: k.id, kisayol: ad }) });
    j = await r.json().catch(() => ({ tamam: false, neden: 'HTTP ' + r.status }));
  } catch { j = { tamam: false, neden: 'panele ulaşılamadı' }; }
  const m = kisayolSonucMetni(ad, j);
  if (m.durum === 'tamam' && ad === 'ekran_goruntusu' && typeof j.veri === 'string') m.metin += ekranGoster(k, j, m.metin);
  k.kisayolMesgul = null; k.kisayolNot.className = 'ag-not' + (m.durum === 'tamam' ? ' iyi' : ''); k.kisayolNot.textContent = m.metin;
  kartGuncelle(k);
}

// Ekran görüntüsü yalnız bu sayfanın belleğinde (blob: adresi) durur; konsolun görüntü penceresinde açılır, sunucuya geri
// gönderilmez, kaydedilmez. Aynı ajanın yeni görüntüsü eskisinin yerini alır (eski adres bırakılır).
function ekranGoster(k, j, not) {
  try {
    const ham = atob(j.veri), b = new Uint8Array(ham.length);
    for (let i = 0; i < ham.length; i++) b[i] = ham.charCodeAt(i);
    if (k.ekranAdres) URL.revokeObjectURL(k.ekranAdres);
    k.ekranAdres = URL.createObjectURL(new Blob([b], { type: j.tur === 'image/png' ? 'image/png' : 'image/jpeg' }));
    const p = { id: 'ekran-' + k.id, tur: 'gorsel', baslik: 'Ekran · ' + ((k.a && k.a.ad) || k.id) + ' · ' + new Date().toLocaleTimeString('tr-TR'), kaynak: k.ekranAdres, boyut: 'buyuk', not };
    if (window.maestroPencere && window.maestroPencere.ac(p, true)) return '';
    return ' (görüntü penceresi yok)';
  } catch { return ' (gösterilemedi)'; }
}

function ciktiCiz(k) {
  const u = k.uyan;
  k.cikti.hidden = !u || (k.a && !etkinMi(k.a));
  if (!u) return;
  k.cikti.dataset.durum = u.durum;
  k.ciktiPre.textContent = u.satirlar.join('\n');
  k.ciktiPre.scrollTop = k.ciktiPre.scrollHeight;
  k.sonuc.textContent = u.durum === 'suruyor' ? (u.sonuc || 'Uyandırılıyor…') : u.sonuc;
}

function yerlestir(kap, istenen) {              // yalnız sıra değiştiyse DOM'a dokunur; odaktaki satırın odağı korunur
  const mevcut = [...kap.children];
  if (istenen.length === mevcut.length && istenen.every((e, i) => e === mevcut[i])) return;
  const odak = document.activeElement && kap.contains(document.activeElement) ? document.activeElement : null;
  kap.replaceChildren(...istenen);
  if (odak && odak.isConnected) try { odak.focus({ preventScroll: true }); } catch { /* odak alınamadı */ }
}

function surumlerYaz() {                      // başlık satırı: yayındaki sürüm, merkez, panel (yalnız metin; değerler merkezden gelir)
  const s = D.surum || {}, y = s.yayinda || null;
  surumler.textContent = '';
  const parca = (etiket, deger, sinif) => { const e = el('span', sinif || null); e.append(etiket + ' ', el('b', null, deger)); surumler.append(e); return e; };
  if (y && y.var) {
    const e = parca('Yayındaki sürüm', y.surum || '?', y.suresi_doldu ? 'uyari' : '');
    if (y.sira) e.append(' (sıra ' + y.sira + (y.anahtar ? ', anahtar ' + y.anahtar : '') + ')');
    if (y.suresi_doldu) e.append(' · süresi dolmuş: ajanlar reddeder, yeni sürüm yayımlayın');
    e.title = [y.gecerlilik && 'geçerlilik ' + tamZaman(y.gecerlilik), y.alinma && 'S3’ten alındı ' + tamZaman(y.alinma), y.hata && 'son hata: ' + y.hata].filter(Boolean).join(' · ');
  } else if (y || s.yayinda_hata) parca('Yayındaki sürüm', 'yok', 'uyari').title = (y && y.hata) || s.yayinda_hata || 'merkezde geçerli bildirim yok';
  if (s.merkez) parca('Merkez', s.merkez);
  if (s.panel) parca('Panel', s.panel).title = 'panel.py + masa.py içeriğinin SHA-256 özeti (ilk 12 hane)';
}

function ciz() {
  rozetGuncelle();
  surumlerYaz();
  const yok = D.erisim === false;
  uyariKutu.hidden = !yok; uyariKutu.textContent = '';
  if (yok) {
    uyariKutu.append(D.neden && D.neden !== 'merkez yanıt vermiyor' ? 'Merkez yanıt vermiyor: ' + D.neden : 'Merkez yanıt vermiyor.');
    if (D.ajanlar.length) uyariKutu.append(el('small', null, 'Soldaki liste son bilinen durumdur' + (D.zaman ? ' (' + new Date(D.zaman * 1000).toLocaleTimeString('tr-TR', { hour: '2-digit', minute: '2-digit' }) + ')' : '') + '; işlemler kapalı.'));
  }
  ekleD.disabled = yok;
  if (G.aranan && D.yuklendi) {                // adla gelen adres (#ajanlar/ana-pc): liste gelince çözülür
    const r = yolCoz('#ajanlar/' + G.aranan, D.ajanlar), aranan = G.aranan; G.aranan = null;
    if (r && r.ajan) sec(r, { odak: true }); else yolNotYaz('“' + aranan + '” adında ajan bulunamadı (yeniden adlandırılmış ya da silinmiş olabilir).');
  }
  const v = ajanGruplari(D.ajanlar, { ara: G.ara, durum: G.durum, tur: G.tur }), etkinSayi = v.sayim.hepsi;
  const var_ = new Set(D.ajanlar.map((a) => a.id));
  for (const [id, s] of satirlar) if (!var_.has(id)) { s.kap.remove(); satirlar.delete(id); }
  for (const [id, k] of kartlar) if (!var_.has(id)) { k.kok.remove(); kartlar.delete(id); }
  const istenen = [];
  for (const g of v.gruplar) { const h = grupBasliklari.get(g.ad); h.sayi.textContent = String(g.ajanlar.length); istenen.push(h, ...g.ajanlar.map((a) => satirAl(a.id).kap)); }
  yerlestir(liste, istenen); yerlestir(iptalListe, v.iptal.map((a) => satirAl(a.id).kap));
  for (const a of D.ajanlar) satirGuncelle(satirAl(a.id), a);
  durumCipleri.forEach((d) => { d.sayi.textContent = String(v.sayim[d.dataset.ad]); d.setAttribute('aria-pressed', String(G.durum === d.dataset.ad)); });
  turCipleri.forEach((d) => { d.sayi.textContent = String(v.sayim.tur[d.dataset.ad]); d.setAttribute('aria-pressed', String(G.tur === d.dataset.ad)); d.hidden = !v.sayim.tur[d.dataset.ad]; });
  suzDurum.hidden = suzTur.hidden = etkinSayi === 0;
  genelD.hidden = v.suzuluyor;
  if (G.ara) sayfa.dataset.ara = '1'; else delete sayfa.dataset.ara;      // telefonda arama kutusu arama sürerken görünür kalır
  if (G.istenen && var_.has(G.istenen)) { const id = G.istenen; G.istenen = null; sec({ ajan: id }, { odak: true }); }
  if (G.secili) {
    const a = D.ajanlar.find((x) => x.id === G.secili);
    if (!a) sec({ bolum: 'genel' }, { liste: telefon() && sayfa.dataset.gorunum === 'liste' });
    else { const k = kartAl(G.secili); k.a = a; kartGuncelle(k); }
  }
  // boş ve hata durumları: liste gelmedi / merkez yok / kayıtlı ajan yok / süzgece uyan yok
  bos.textContent = ''; bos.hidden = v.gorunen > 0;
  if (!bos.hidden) {
    if (!D.yuklendi || (yok && !etkinSayi)) bos.textContent = yok ? 'Ajan listesi alınamadı: merkez yanıt vermiyor. Genel bakıştaki “Yenile” ile yeniden deneyin.' : 'Ajan listesi yükleniyor…';
    else if (!etkinSayi) bos.textContent = 'Kayıtlı ajan yok. Genel bakıştaki “Ajan ekle” ile bir cihaz bağlayın.';
    else {
      const temizle = dugmeYap('Süzgeci temizle');
      temizle.addEventListener('click', () => { G.ara = ''; ara.value = ''; G.durum = 'hepsi'; G.tur = 'hepsi'; ciz(); ara.focus(); });
      bos.append(G.ara ? '“' + G.ara.trim() + '” için ajan bulunamadı.' : 'Bu süzgece uyan ajan yok.', el('br'), temizle);
    }
  }
  iptalBolum.hidden = v.iptal.length === 0; iptalOzet.textContent = `İptal edilenler (${v.iptal.length})`;
  secimIsaretle(); ozetYaz();
  tvCiz();                                     // televizyon düğmeleri merkez erişimine, tarama seçimi ajan listesine bağlı
}

function sonOlayYaz() {
  const o = D.sonOlay;
  if (!o) { sonOlay.textContent = ''; return; }
  const m = olayMetni(o);
  sonOlay.textContent = `Son olay: ${o.ad || o.ajan || 'ajan'} ${m.metin.charAt(0).toLocaleLowerCase('tr-TR') + m.metin.slice(1)} · ${once(o.zaman) || 'az önce'}`;
  sonOlay.title = tamZaman(o.zaman);
}

// ---------- uyandırma: merkezin akışı satır satır gösterilir ----------
async function uyandir(k) {
  const u = k.uyan = { satirlar: [], durum: 'suruyor', sonuc: 'Uyandırılıyor…' };
  kartGuncelle(k);
  const bitti = (j) => {
    const s = j.sonuc || {};
    if (j.kod === 0 && !j.hata) {
      u.durum = 'tamam';
      u.sonuc = s.zaten_cevrimici ? 'Zaten çevrimiçi.' : s.uyandi ? `Uyandı: çevrimiçi (${s.sure_sn || 0} sn).` : `Sihirli paket gönderildi${s.uzerinden_ad ? ' (' + s.uzerinden_ad + ' üzerinden)' : ''}.`;
    } else { u.durum = 'hata'; u.sonuc = UYANMA_HATA[j.hata] || ('Uyandırılamadı: ' + (j.hata || 'çıkış ' + j.kod)); }
  };
  try {
    const r = await fetch('/api/ag/uyandir', { method: 'POST', credentials: 'same-origin', cache: 'no-store', headers: YAZ, body: JSON.stringify({ ajan: k.id }) });
    if (!r.ok || !r.body) {
      const j = await r.json().catch(() => ({}));
      if (j.erisim === false) { D.erisim = false; D.neden = j.neden || ''; }
      u.durum = 'hata'; u.sonuc = 'Uyandırılamadı: ' + (j.neden || 'HTTP ' + r.status);
    } else {
      const okuyucu = r.body.getReader(), coz = new TextDecoder();
      let tampon = '';
      const satir = (s) => {
        if (!s.trim()) return;
        let j; try { j = JSON.parse(s); } catch { return; }
        if (j.t === 'cikti' && typeof j.veri === 'string') { u.satirlar.push(...j.veri.split('\n').filter((x) => x.trim())); u.satirlar.splice(0, Math.max(0, u.satirlar.length - 40)); }
        else if (j.t === 'bitti') bitti(j);
        ciktiCiz(k);
      };
      for (;;) {
        const { value, done } = await okuyucu.read();
        if (done) break;
        tampon += coz.decode(value, { stream: true });
        let i; while ((i = tampon.indexOf('\n')) >= 0) { satir(tampon.slice(0, i)); tampon = tampon.slice(i + 1); }
      }
      satir(tampon);
      if (u.durum === 'suruyor') { u.durum = 'hata'; u.sonuc = UYANMA_HATA.merkez_koptu; }
    }
  } catch { if (u.durum === 'suruyor') { u.durum = 'hata'; u.sonuc = 'Bağlantı koptu; sonuç bilinmiyor.'; } }
  if (k.uyan === u) kartGuncelle(k);
}

// ---------- ajan ekle: eşleştirme kodu ve kurulum komutları ----------
const E = { kod: null, bitis: 0, zaman: 0, sure: null };
function ekleAc() {
  ekleBolum.hidden = false;
  ekleForm();
}
function ekleKapat() {                        // pencere kapanınca: kod bellekte ve sayfada kalmaz
  clearInterval(E.zaman); E.kod = null; E.bitis = 0; E.sure = null;
  ekleBolum.textContent = ''; ekleBolum.hidden = true;
}
function ekleForm(not) {
  clearInterval(E.zaman); E.kod = null; E.sure = null;
  ekleBolum.textContent = '';
  const h = el('h3', null, 'Ajan ekle'), etiket = el('label', null, 'Ad (isteğe bağlı; boşsa cihazın adı kullanılır)');
  const satir = el('div', 'ag-duzen'), girdi = el('input', 'ag-girdi'), uret = dugmeYap('Kod üret', 'ana'), vaz = dugmeYap('Vazgeç'), hata = el('div', 'ag-not');
  girdi.id = 'agYeniAd'; girdi.maxLength = 64; girdi.autocomplete = 'off'; girdi.placeholder = 'örn. Ofis PC'; etiket.htmlFor = girdi.id;
  satir.append(girdi, uret, vaz, hata);
  const p = el('p', null, 'Tek kullanımlık kod 15 dakika geçerlidir. Kod yalnız bu pencerede görünür; pencere kapanınca silinir.');
  ekleBolum.append(h, etiket, satir, p);
  if (not) { const n = el('p', null, not); n.style.color = 'var(--iyi)'; ekleBolum.insertBefore(n, etiket); }
  const gonder = async () => {
    uret.disabled = true; hata.textContent = '';
    const j = await istek('/api/ag/kod', { ad: girdi.value });
    uret.disabled = false;
    if (!j.tamam) { hata.textContent = 'Kod üretilemedi: ' + (j.neden || 'bilinmeyen hata'); return; }
    if (!KOD_RE.test(j.kod || '') || !ADRES_RE.test(j.merkez || '') || (j.indir && !ADRES_RE.test(j.indir))
      || (j.s3 === false && !ADRES_RE.test(j.surum_sayfasi || ''))) { hata.textContent = 'Panelin yanıtı beklenmeyen biçimde.'; return; }
    kodGoster(j);
  };
  uret.addEventListener('click', gonder);
  girdi.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); gonder(); } });
  vaz.addEventListener('click', ekleKapat);
  girdi.focus();
}
function komutlar(j) {
  // Kurulum betikleri merkezin kendisinden gelir (kur.ps1 / kur.sh): imzalı bildirimdeki ikiliyi indirir, özetini
  // doğrular, kurar ve bu kodla kaydeder. Ayrı bir indirme adresi (MAESTRO_AJAN_INDIR) gerekmez.
  // 2026-11-29: önceki sürüm cihazda kurulu olmayan `maestro-ajan-istemci kur ...` komutunu gösteriyordu.
  // Betikler sürümü S3'ten dağıtır. Panel `s3: false` bildirirse README'deki yol: ajan son sürüm sayfasından elle indirilir.
  if (j.s3 === false) return [
    { baslik: 'Windows · Yönetici olarak açılmış PowerShell', metin:
      `.\\maestro-ajan-istemci-<sürüm>-windows-amd64.exe kur --merkez ${j.merkez} --kod ${j.kod} --guncelleme-kapali` },
    { baslik: 'Linux · terminal (Raspberry Pi: amd64 yerine arm64)', metin:
      `chmod +x maestro-ajan-istemci-<sürüm>-linux-amd64\nsudo ./maestro-ajan-istemci-<sürüm>-linux-amd64 servis-kur --merkez ${j.merkez} --kod ${j.kod} --kullanici "$USER" --guncelleme-kapali` },
  ];
  return [
    { baslik: 'Windows · Yönetici olarak açılmış PowerShell', metin:
      `& ([scriptblock]::Create((irm ${j.merkez}/kur.ps1))) -Kod ${j.kod} -Merkez ${j.merkez}` },
    { baslik: 'Linux (Raspberry dahil) · terminal', metin:
      `curl -fsSL ${j.merkez}/kur.sh | sudo sh -s -- --kod ${j.kod} --merkez ${j.merkez}` },
  ];
}
async function panoya(metin) {
  try { await navigator.clipboard.writeText(metin); return true; } catch {
    const t = el('textarea'); t.value = metin; t.readOnly = true; t.style.cssText = 'position:fixed;left:-9999px;opacity:0';
    pencere.append(t); t.select(); let tamam = false; try { tamam = document.execCommand('copy'); } catch { /* yok */ } t.remove();
    return tamam;
  }
}
async function kopyala(metin, d) {
  const tamam = await panoya(metin);
  const eski = d.textContent; d.textContent = tamam ? 'Kopyalandı' : 'Kopyalanamadı'; setTimeout(() => { d.textContent = eski; }, 1600);
}
function kodGoster(j) {
  clearInterval(E.zaman);
  E.kod = j.kod;
  let kalan = Date.parse(j.gecerlilik || '') - Date.now();
  if (!(kalan > 0 && kalan <= 16 * 60000)) kalan = 15 * 60000;           // saat farkı varsa merkezin 15 dakikası esas
  E.bitis = Date.now() + kalan;
  ekleBolum.textContent = '';
  const h = el('h3', null, 'Ajan ekle' + (j.ad ? ' · ' + j.ad : ''));
  const kod = el('div', 'ag-kod'), b = el('b'), kopya = dugmeYap('Kodu kopyala');
  b.setAttribute('aria-label', 'Eşleştirme kodu ' + j.kod.split('').join(' '));
  b.append(el('span', null, j.kod.slice(0, 4)), el('span', null, j.kod.slice(4)));
  E.sure = el('span', 'ag-sure');
  kopya.addEventListener('click', () => E.kod && kopyala(E.kod, kopya));
  kod.append(b, E.sure, kopya);
  ekleBolum.append(h, kod);
  const elle = j.s3 === false;
  if (elle) {
    const p = el('p'), a = el('a', null, 'son sürüm sayfasından ↗'); a.href = j.surum_sayfasi; a.target = '_blank'; a.rel = 'noopener noreferrer';
    p.append('Sisteminize uyan ajanı ', a, ' indirin ve terminalde indirdiğiniz klasöre geçin. Komuttaki <sürüm> yerine dosyanın adındaki sürümü yazın.');
    ekleBolum.append(p);
  }
  for (const k of komutlar(j)) {
    const kutu = el('div', 'ag-komut'), ust = el('div'), d = dugmeYap('Kopyala'), pre = el('pre', null, k.metin);
    d.addEventListener('click', () => kopyala(k.metin, d));
    ust.append(el('span', null, k.baslik), d); kutu.append(ust, pre); ekleBolum.append(kutu);
  }
  {
    const p = el('p'); p.append(elle ? 'S3 depolaması kurulu olmadığı için ajan kendini güncellemez; yeni sürümleri aynı sayfadan elle kurarsınız. Windows\'ta PowerShell\'i "Yönetici olarak çalıştır" ile açın.'
      : 'Komut istemciyi merkezden indirir, kurar ve bu kodla kaydeder. Windows\'ta PowerShell\'i "Yönetici olarak çalıştır" ile açın.');
    ekleBolum.append(p);
  }
  const son = el('div', 'ag-son'), yeni = dugmeYap('Yeni kod'), kapat = dugmeYap('Kapat');
  yeni.addEventListener('click', () => ekleForm()); kapat.addEventListener('click', ekleKapat);
  son.append(yeni, kapat); ekleBolum.append(son);
  sureYaz();
  E.zaman = setInterval(sureYaz, 1000);
}
function sureYaz() {
  if (!E.kod || !E.sure) return;
  const kalan = E.bitis - Date.now();
  if (kalan <= 0) { ekleForm(); const n = el('p', null, 'Kodun süresi doldu; yeni kod üretin.'); n.style.color = 'var(--uyari)'; ekleBolum.insertBefore(n, ekleBolum.children[1]); return; }
  const dk = Math.floor(kalan / 60000), sn = Math.floor((kalan % 60000) / 1000);
  E.sure.textContent = `${dk}:${String(sn).padStart(2, '0')} kaldı · tek kullanımlık`;
  E.sure.classList.toggle('az', kalan < 120000);
}

// ---------- sunucu olayları (konsol.js → 'maestro-ag') ----------
window.addEventListener('maestro-ag', (e) => {
  const o = e.detail || {};
  if (o.t === 'ag_liste') {
    D.ajanlar = Array.isArray(o.ajanlar) ? o.ajanlar : []; D.erisim = o.erisim === undefined ? D.erisim : o.erisim; D.neden = o.neden || '';
    if (o.masa && typeof o.masa === 'object') D.masa = o.masa;
    if (o.surum && typeof o.surum === 'object') D.surum = o.surum;
    D.zaman = o.zaman || D.zaman; D.yuklendi = D.yuklendi || o.erisim === true || D.ajanlar.length > 0;
    ciz();
  } else if (o.t === 'ag_olay') {
    D.sonOlay = o; sonOlayYaz();
    if (typeof o.ajan === 'string' && o.ajan) {
      const l = OLAYLAR.get(o.ajan) || [];
      l.unshift({ ...o, alindi: Date.now() }); l.splice(10);
      OLAYLAR.set(o.ajan, l);
      const k = G.secili === o.ajan && kartlar.get(o.ajan);
      if (k) olayCiz(k);
    }
    if (o.olay === 'kaydoldu' && E.kod) ekleForm(`Yeni ajan kaydoldu: ${o.ad || o.ajan || ''}. Kod kullanıldı ve silindi.`);
  }
});
setInterval(() => { if (pencere.open) { ciz(); sonOlayYaz(); } }, 30000);   // "3 dk önce" yazıları tazelensin
setInterval(() => { if (pencere.open) tvYenile(); }, 60000);               // televizyonların ulaşılabilirliği
ciz();
{
  const r = yolCoz(location.hash, D.ajanlar);
  if (r) ac(r);
}

window.maestroAjanlar = { ac, sec, liste: () => D.ajanlar.map((a) => ({ id: a.id, ad: a.ad, cevrimici: a.cevrimici, varsayilan: a.varsayilan })),
  durum: () => ({ acik: pencere.open, bolum: G.bolum, secili: G.secili, gorunum: sayfa.dataset.gorunum, ara: G.ara, suzgec: { durum: G.durum, tur: G.tur } }) };
