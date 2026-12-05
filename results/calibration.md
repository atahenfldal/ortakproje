# Kalibrasyon raporu — SENTETİK geçmiş

Üretim: `python -m servisnet.data.generate --seed 496 --out data/synthetic` (n_days=66, ölçek=1). Etiket: **SENTETİK** — gözlem değildir.
Dönem: 2026-09-04 – 2026-12-07 (66 iş günü; çıkarılan tatil: 2026-10-29). Günlük ayrıntı: `calibration.csv`.

## 1. Günlük binen ve ofise gelen (şirket başına)

| Şirket | Ölçü | Hedef (form soru 5) | Ortalama | Std | Min | Maks | Maks/ort. | p95/ort. |
|---|---|---|---|---|---|---|---|---|
| Ş1 | ofise gelen | — | 210,2 | 16,3 | 179 | 246 | 1,170 | 1,120 |
| Ş1 | servise binen | 184 | 185,2 | 15,2 | 157 | 220 | 1,188 | 1,134 |
| Ş2 | ofise gelen | — | 309,7 | 21,7 | 267 | 357 | 1,153 | 1,086 |
| Ş2 | servise binen | 260 | 258,5 | 19,9 | 221 | 294 | 1,137 | 1,106 |

Kalibrasyon (analitik, R 7.3 adım 5): r = hedef / E[günlük ofise gelen]; beklenti bu takvimin hafta günleri ve üretilen çalışma düzenleri üzerinden hesaplandı.

| Şirket | E[ofise gelen/gün] | r = P(biner \| geldi) | Gözlenen binen/gelen |
|---|---|---|---|
| Ş1 | 209,4 | 0,879 | 0,881 |
| Ş2 | 310,0 | 0,839 | 0,835 |

## 2. Hafta günü ortalamaları

| Şirket | Gün | Gün sayısı | Gün çarpanı (K-15, VARSAYIM) | Ofise gelen ort. | Binen ort. |
|---|---|---|---|---|---|
| Ş1 | Pazartesi | 14 | 0,92 | 197,4 | 174,7 |
| Ş1 | Salı | 13 | 1,06 | 220,8 | 194,2 |
| Ş1 | Çarşamba | 13 | 1,06 | 224,5 | 199,4 |
| Ş1 | Perşembe | 12 | 1,04 | 217,2 | 188,4 |
| Ş1 | Cuma | 14 | 0,92 | 193,9 | 171,5 |
| Ş2 | Pazartesi | 14 | 0,92 | 287,0 | 238,2 |
| Ş2 | Salı | 13 | 1,06 | 328,0 | 273,8 |
| Ş2 | Çarşamba | 13 | 1,06 | 329,4 | 277,3 |
| Ş2 | Perşembe | 12 | 1,04 | 320,9 | 268,2 |
| Ş2 | Cuma | 14 | 0,92 | 287,3 | 239,0 |

## 3. R 6.6'daki 1,2 en yoğun gün varsayımıyla karşılaştırma

- Ş1: gözlenen en yoğun gün / ortalama = **1,188** (binen), 1,170 (ofise gelen); p95/ortalama = 1,134 (binen).
- Ş2: gözlenen en yoğun gün / ortalama = **1,137** (binen), 1,153 (ofise gelen); p95/ortalama = 1,106 (binen).

Gözlenen oran (binen, 66 gün) iki şirkette de 1,2'nin **altında**. R 6.6 fizibilitede 1,2'yi VARSAYIM olarak kullanır (hibritlerin Salı–Perşembe yığılması [3]). Bu sentetik veride günler arası fark yalnız `day_multipliers.csv` desenindedir (en yüksek çarpan 1,06; VARSAYIM, İBB M2 verisi [34] yok) ve çalışanlar birbirinden bağımsızdır; gözlenen oran bu iki varsayımın sonucudur, 1,2 varsayımını doğrulamaz ya da çürütmez. Gün etkisi gerçek veriyle değiştirilirse tablo yeniden üretilmelidir.

## 4. Bildirim kovaları (kesim D−1 20:00 itibarıyla)

| Şirket | EVET payı | HAYIR payı | CEVAP_YOK payı | CEVAP_YOK günlerinde biniş oranı |
|---|---|---|---|---|
| Ş1 | 0,373 | 0,293 | 0,334 | 0,467 |
| Ş2 | 0,355 | 0,316 | 0,329 | 0,433 |

## 5. Servis günü 2026-12-08 (planlama girdisi ve demo gerçekleşeni)

| Şirket | EVET | HAYIR | CEVAP_YOK | Gerçekleşen ofise gelen | Gerçekleşen binen |
|---|---|---|---|---|---|
| Ş1 | 128 | 109 | 113 | 215 | 189 |
| Ş2 | 186 | 158 | 176 | 328 | 273 |

## 6. Durak → Maslak doğrudan süre kontrolü (K-06 matrisi)

Doğrudan süre d = durak→M matris süresi. R 6.4: alış ≥ T−90 ve varış ≤ pencere sonu ⇒ grup ancak d ≤ 90 dk (sabit), 120 dk (esnek30), 150 dk (tam_esnek) ise tek başına bile karşılanabilir.

| d aralığı (dk) | Durak sayısı | Varsayılan durağı bu aralıkta olan çalışan |
|---|---|---|
| 0–30 | 56 | 438 |
| 30–60 | 33 | 207 |
| 60–90 | 20 | 147 |
| 90–120 | 10 | 70 |
| > 120 | 1 | 8 |

**Uyarı:** varsayılan durağı kendi esneklik sınıfı için bu sınırı aşan çalışan sayısı: **48** (Ş1 20, Ş2 28; ilçeler: Kartal, Maltepe, Sancaktepe). Bu çalışanların grupları K-06 matrisiyle EARLY_PICKUP + WINDOW kısıtlarını birlikte sağlayamaz; rota tarafında `unserved` olarak görünmeleri beklenir. Karar koordinatörde (K-06 hızı / T−90 kuralı / durak yeri).

## 7. Çalışan özellikleri: hedef pay ve üretilen pay

| Özellik | Değer | Hedef pay | Üretilen pay | Etiket |
|---|---|---|---|---|
| Ş2 çalışma düzeni | tam_ofis | 0,210 | 0,198 | VARSAYIM |
| Ş2 çalışma düzeni | hibrit_3_4 | 0,410 | 0,413 | VARSAYIM |
| Ş2 çalışma düzeni | hibrit_1_2 | 0,380 | 0,388 | VARSAYIM |
| Mesai esnekliği | sabit | 0,540 | 0,534 | GOZLEM |
| Mesai esnekliği | esnek30 | 0,390 | 0,374 | GOZLEM |
| Mesai esnekliği | tam_esnek | 0,070 | 0,092 | GOZLEM |
| Bildirim tipi | her_zaman | 0,554 | 0,567 | GOZLEM |
| Bildirim tipi | bazen | 0,119 | 0,106 | GOZLEM |
| Bildirim tipi | hic | 0,327 | 0,328 | GOZLEM |
| Başlangıç noktası sayısı | 1 | 0,620 | 0,641 | GOZLEM |
| Başlangıç noktası sayısı | 2 | 0,270 | 0,266 | GOZLEM |
| Başlangıç noktası sayısı | 3 | 0,110 | 0,093 | GOZLEM |
| Yaka (ikamet ilçesi) | Anadolu | 0,367 | 0,349 | GOZLEM + VARSAYIM |
| Yaka (ikamet ilçesi) | Avrupa | 0,633 | 0,651 | GOZLEM + VARSAYIM |

Ş1'de herkes `hibrit_3gun` (p = 0,60; GOZLEM). İlçe payları: `src/servisnet/data/reference/districts.csv`.
