# Senaryo karşılaştırması (yalnız sabah)

Komut: `python -m servisnet experiment scenarios` · veri: sentetik (seed 496) · kod: `5a0588f` · üretildi: 2026-12-06T16:55:56+03:00


Değerlendirme: son 10 iş günü (2026-11-24 – 2026-12-07). Her gün dört senaryo **aynı** talebi taşır (kesin rezervasyon + yanıtsızlar için ⌈Σp̂⌉ tahmini koltuk, K-07). Dinamik planlar `cw` (Clarke–Wright + yerel arama + çok başlangıç; kanıt yok → FEASIBLE) ile çözüldü; her gün ve senaryo 3 tohumla (0, 1, 2) ayrı ayrı 20 sn çözülüp en az karşılanamayan koltuk, sonra en düşük amaçlı plan seçildi (bkz. 'Tohum duyarlılığı'); seçilen her plan bağımsız doğrulayıcıdan geçti.

| Şirket | Senaryo | Ort. araç/gün | En çok araç | Ort. planlı yolcu | Ort. doluluk | Ort. km/gün | Ort. maliyet TL/gün | Ort. CO₂ kg/gün | En büyük süre oranı | Karşılanamayan koltuk (toplam) | Doğrulayıcı ihlali | Açıkta kalan (gerçekleşen > plan) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Ş1 | S0 sabit hat (bugünkü sistemin kurgusu) | 12.0 | 12 | 236.4 | 73% | 360 | 83,639 | 195 | 5.74 | 0 | — | — |
| Ş1 | S1 şirket içi dinamik — rapor kuralları (T−90) | 12.0 | 12 | 221.3 | 68% | 312 | 81,227 | 169 | 1.50 | 151 | 0 | 149 |
| Ş1 | S1 şirket içi dinamik — ilk alış T−150 (VARSAYIM) | 10.7 | 11 | 236.4 | 82% | 331 | 75,076 | 179 | 1.50 | 0 | 0 | 37 |
| Ş1 | S2 izinli havuz, KARŞI-OLGUSAL — ilk alış T−150 | 21.2 | 22 | 236.4 | 87% | 179 | 61,726 | 139 | 1.50 | 0 | 0 | 37 |
| Ş2 | S0 sabit hat (bugünkü sistemin kurgusu) | 20.0 | 20 | 324.2 | 53% | 443 | 143,297 | 309 | 6.98 | 0 | — | — |
| Ş2 | S1 şirket içi dinamik — rapor kuralları (T−90) | 14.3 | 15 | 304.0 | 67% | 370 | 106,472 | 266 | 1.49 | 202 | 0 | 247 |
| Ş2 | S1 şirket içi dinamik — ilk alış T−150 (VARSAYIM) | 11.5 | 12 | 324.2 | 85% | 351 | 90,324 | 287 | 1.50 | 0 | 0 | 82 |
| Ş2 | S2 izinli havuz, KARŞI-OLGUSAL — ilk alış T−150 | 21.2 | 22 | 324.2 | 87% | 244 | 84,617 | 190 | 1.50 | 0 | 0 | 82 |
| **İki şirket** | S0 sabit hat (bugünkü sistemin kurgusu) | 32.0 | 32 | 560.6 | 60% | 804 | 226,936 | 504 | 6.98 | 0 | — | — |
| **İki şirket** | S1 şirket içi dinamik — rapor kuralları (T−90) | 26.3 | 27 | 525.3 | 68% | 682 | 187,699 | 434 | 1.50 | 353 | 0 | 396 |
| **İki şirket** | S1 şirket içi dinamik — ilk alış T−150 (VARSAYIM) | 22.2 | 23 | 560.6 | 83% | 682 | 165,400 | 466 | 1.50 | 0 | 0 | 119 |
| **İki şirket** | S2 izinli havuz, KARŞI-OLGUSAL — ilk alış T−150 | 21.2 | 22 | 560.6 | 87% | 423 | 146,343 | 329 | 1.50 | 0 | 0 | 119 |

Havuz satırlarında şirket sütunları o şirketin yolcusunu taşıyan araç sayısıdır (paylaşılan araç iki şirkette de sayılır); maliyet ve CO₂ yolcu payına göre bölünür. Toplam araç 'İki şirket' satırındadır.


S0 notu: sabit hatlarda 1,5 kat kuralı yoktur; 1,5'i aşan durak payı ortalama 9%, ilk alışı T−90'dan önce olan hat sayısı ortalama 5.5; %90 konfor sınırını aşan hat ortalama 0.2, fiziksel koltuğu aşan yolcu toplamı 0.

## Aylık sabah filosu ve rapordaki referans

Filo ihtiyacı = değerlendirme günlerindeki en yüksek günlük araç sayısı (tip bazında) × aylık ücret (K-04). **Tasarruf yalnız her gün bütün talebi karşılayan senaryo için** hesaplanır; yolcu düşürerek elde edilen azalma tasarruf sayılmaz.

| Şirket | Senaryo | Bugünkü filo (rapor) | Fizibilite tahmini (rapor 5.f) | Gereken araç | Aylık filo TL | Bugünkü aylık TL (rapor) | Fark | Not |
|---|---|---|---|---|---|---|---|---|
| Ş1 | S1 şirket içi dinamik — rapor kuralları (T−90) | 12 | 10 | 12 | 1,440,000 | 1,440,000 | hesaplanmadı | 151 koltuk karşılanamadı |
| Ş1 | S1 şirket içi dinamik — ilk alış T−150 (VARSAYIM) | 12 | 10 | 11 | 1,320,000 | 1,440,000 | -8.3% | her gün tüm talep karşılandı |
| Ş1 | S2 izinli havuz, KARŞI-OLGUSAL — ilk alış T−150 | 12 | 10 | 22 | 2,850,000 | 1,440,000 | — | paylaşılan araç her iki şirkette sayılır; aylık ücret bölüşümü sözleşme konusu (EM) |
| Ş2 | S1 şirket içi dinamik — rapor kuralları (T−90) | 20 | 14 | 15 | 2,160,000 | 2,660,000 | hesaplanmadı | 202 koltuk karşılanamadı |
| Ş2 | S1 şirket içi dinamik — ilk alış T−150 (VARSAYIM) | 20 | 14 | 12 | 1,660,000 | 2,660,000 | -37.6% | her gün tüm talep karşılandı |
| Ş2 | S2 izinli havuz, KARŞI-OLGUSAL — ilk alış T−150 | 20 | 14 | 22 | 2,850,000 | 2,660,000 | — | paylaşılan araç her iki şirkette sayılır; aylık ücret bölüşümü sözleşme konusu (EM) |
| **İki şirket** | S2 izinli havuz, KARŞI-OLGUSAL — ilk alış T−150 | 32 | 24 | 22 | 2,850,000 | 4,100,000 | — | toplam havuz filosu; bugünkü iki filo 32 araç |

## Okuma notları ve sınırlar

- **Yalnız sabah** modellendi (K-10). Ş2'nin 17:45 ve 19:00 dönüşleri modellenmediği için aylık filo ve fark sabah filosu ile sınırlıdır; akşam iki dalga ayrı araç isterse gerçek filo ihtiyacı daha yüksek olabilir.
- **Rapor kuralları (T−90) ile uzak duraklar:** K-06 süre varsayımıyla bazı Anadolu yakası duraklarının Maslak'a doğrudan süresi pencerenin izin verdiğini aşar (ör. sabit pencerede > 90 dk); bu gruplar tek başına bile uygun rota bulamaz (`TEK_BASINA_UYGUN_ROTA_YOK`). Bu bir çözücü hatası değil, kural ile coğrafyanın çatışmasıdır. T−150 satırları yalnız ilk alış sınırını gevşetir (VARSAYIM); 1,5 kat ve pencere kuralları aynıdır. EM kararı gerekir.
- S0 sabit hatlar gerçek hat verisi olmadan yeniden kurgulandı (K-13); her hat her gün bütün duraklarına gider.
- Km bedeli (50,48 TL/km) ve aylık ücret/22 birlikte kullanıldı; EM onayı bekleniyor (K-04). λ = 0 (K-05).
- Tahmini koltuk grup başına yukarı yuvarlanır (K-07); `results/forecast_eval.md` bunun günde ~127 boş planlı koltuk eklediğini gösterir. Araç sayıları bu temkinli kuralla hesaplanmıştır.
- Coğrafya, süreler ve talep sentetiktir (K-06, K-15). Fizibilite tahminiyle fark; coğrafya, varış pencereleri, 1,5 kat kuralı ve tahmin yuvarlamasından doğabilir. Tablo bu farkı göstermek içindir, gerçek tasarruf iddiası değildir.
- 'Açıkta kalan': o gün gerçekten binen kişi sayısının aynı durak+şirket+pencere grubuna planda ayrılan koltuğu aştığı kısım (tahmin hatasının etkisi; araçtaki boş koltukla karşılanabilir). Doğrulayıcı ihlali 0 değilse plan geçersizdir.
- Günlük satırlar: `results/scenarios_daily.csv`; tohum başına sonuçlar: `results/scenarios_seeds.csv`.

## Tohum duyarlılığı

Aynı gün ve senaryo 3 tohumla çözüldü. 'Tek tohum (0)' sütunu, seçim yapılmasaydı (yalnız tohum 0) en çok günlük araç sayısının ne olacağını gösterir; aylık filo bu sayıyla hesaplandığı için tasarruf satırı doğrudan etkilenir. Yayılım = aynı gün tohumlar arasındaki en büyük − en küçük amaç (yalnız karşılanamayan koltuğu eşit olanlar).

| Senaryo | Şirket | En çok araç: tek tohum (0) | En çok araç: seçilen | Araç sayısı tohuma göre değişen gün | Ort. amaç yayılımı TL/gün | En büyük yayılım TL/gün |
|---|---|---|---|---|---|---|
| S1 şirket içi dinamik — rapor kuralları (T−90) | Ş1 | 12 | 12 | 0 | 1,873 | 4,643 |
| S1 şirket içi dinamik — rapor kuralları (T−90) | Ş2 | 15 | 15 | 4 | 1,873 | 4,643 |
| S1 şirket içi dinamik — ilk alış T−150 (VARSAYIM) | Ş1 | 12 | 11 | 6 | 3,143 | 5,684 |
| S1 şirket içi dinamik — ilk alış T−150 (VARSAYIM) | Ş2 | 12 | 12 | 3 | 3,143 | 5,684 |
| S2 izinli havuz, KARŞI-OLGUSAL — ilk alış T−150 | Ş1 | 22 | 22 | 0 | 439 | 2,011 |
| S2 izinli havuz, KARŞI-OLGUSAL — ilk alış T−150 | Ş2 | 22 | 22 | 0 | 439 | 2,011 |
