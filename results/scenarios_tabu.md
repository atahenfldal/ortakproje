# Senaryo karşılaştırması (yalnız sabah) — yöntem tabu

Komut: `python -m servisnet experiment scenarios --method tabu` · veri: sentetik (seed 496) · kod: `c16c783` · üretildi: 2026-12-06T11:35:24+03:00


Değerlendirme: son 10 iş günü (2026-11-24 – 2026-12-07). Her gün dört senaryo **aynı** talebi taşır (kesin rezervasyon + yanıtsızlar için ⌈Σp̂⌉ tahmini koltuk, K-07). Dinamik planlar `tabu` (Clarke–Wright + yerel arama + çok başlangıç + tabu arama; kanıt yok → FEASIBLE) ile çözüldü; her plan bağımsız doğrulayıcıdan geçti.

| Şirket | Senaryo | Ort. araç/gün | En çok araç | Ort. planlı yolcu | Ort. doluluk | Ort. km/gün | Ort. maliyet TL/gün | Ort. CO₂ kg/gün | En büyük süre oranı | Karşılanamayan koltuk (toplam) | Doğrulayıcı ihlali | Açıkta kalan (gerçekleşen > plan) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Ş1 | S0 sabit hat (bugünkü sistemin kurgusu) | 12.0 | 12 | 236.4 | 73% | 360 | 83,639 | 195 | 5.74 | 0 | — | — |
| Ş1 | S1 şirket içi dinamik — rapor kuralları (T−90) | 12.0 | 12 | 220.0 | 68% | 294 | 80,301 | 159 | 1.49 | 164 | 0 | 157 |
| Ş1 | S1 şirket içi dinamik — ilk alış T−150 (VARSAYIM) | 11.1 | 12 | 236.4 | 79% | 320 | 76,721 | 173 | 1.50 | 0 | 0 | 37 |
| Ş1 | S2 izinli havuz, KARŞI-OLGUSAL — ilk alış T−150 | 21.2 | 22 | 236.4 | 87% | 178 | 61,744 | 139 | 1.50 | 0 | 0 | 37 |
| Ş2 | S0 sabit hat (bugünkü sistemin kurgusu) | 20.0 | 20 | 324.2 | 53% | 443 | 143,297 | 309 | 6.98 | 0 | — | — |
| Ş2 | S1 şirket içi dinamik — rapor kuralları (T−90) | 14.8 | 16 | 304.0 | 66% | 360 | 108,250 | 248 | 1.49 | 202 | 0 | 247 |
| Ş2 | S1 şirket içi dinamik — ilk alış T−150 (VARSAYIM) | 12.0 | 13 | 324.2 | 82% | 323 | 91,735 | 272 | 1.50 | 0 | 0 | 82 |
| Ş2 | S2 izinli havuz, KARŞI-OLGUSAL — ilk alış T−150 | 21.2 | 22 | 324.2 | 87% | 243 | 84,544 | 190 | 1.50 | 0 | 0 | 82 |
| **İki şirket** | S0 sabit hat (bugünkü sistemin kurgusu) | 32.0 | 32 | 560.6 | 60% | 804 | 226,936 | 504 | 6.98 | 0 | — | — |
| **İki şirket** | S1 şirket içi dinamik — rapor kuralları (T−90) | 26.8 | 28 | 524.0 | 67% | 654 | 188,551 | 407 | 1.49 | 366 | 0 | 404 |
| **İki şirket** | S1 şirket içi dinamik — ilk alış T−150 (VARSAYIM) | 23.1 | 24 | 560.6 | 81% | 643 | 168,456 | 445 | 1.50 | 0 | 0 | 119 |
| **İki şirket** | S2 izinli havuz, KARŞI-OLGUSAL — ilk alış T−150 | 21.2 | 22 | 560.6 | 87% | 422 | 146,288 | 329 | 1.50 | 0 | 0 | 119 |

Havuz satırlarında şirket sütunları o şirketin yolcusunu taşıyan araç sayısıdır (paylaşılan araç iki şirkette de sayılır); maliyet ve CO₂ yolcu payına göre bölünür. Toplam araç 'İki şirket' satırındadır.


S0 notu: sabit hatlarda 1,5 kat kuralı yoktur; 1,5'i aşan durak payı ortalama 9%, ilk alışı T−90'dan önce olan hat sayısı ortalama 5.5; %90 konfor sınırını aşan hat ortalama 0.2, fiziksel koltuğu aşan yolcu toplamı 0.

## Aylık sabah filosu ve rapordaki referans

Filo ihtiyacı = değerlendirme günlerindeki en yüksek günlük araç sayısı (tip bazında) × aylık ücret (K-04). **Tasarruf yalnız her gün bütün talebi karşılayan senaryo için** hesaplanır; yolcu düşürerek elde edilen azalma tasarruf sayılmaz.

| Şirket | Senaryo | Bugünkü filo (rapor) | Fizibilite tahmini (rapor 5.f) | Gereken araç | Aylık filo TL | Bugünkü aylık TL (rapor) | Fark | Not |
|---|---|---|---|---|---|---|---|---|
| Ş1 | S1 şirket içi dinamik — rapor kuralları (T−90) | 12 | 10 | 12 | 1,440,000 | 1,440,000 | hesaplanmadı | 164 koltuk karşılanamadı |
| Ş1 | S1 şirket içi dinamik — ilk alış T−150 (VARSAYIM) | 12 | 10 | 12 | 1,440,000 | 1,440,000 | +0.0% | her gün tüm talep karşılandı |
| Ş1 | S2 izinli havuz, KARŞI-OLGUSAL — ilk alış T−150 | 12 | 10 | 22 | 2,850,000 | 1,440,000 | — | paylaşılan araç her iki şirkette sayılır; aylık ücret bölüşümü sözleşme konusu (EM) |
| Ş2 | S1 şirket içi dinamik — rapor kuralları (T−90) | 20 | 14 | 16 | 2,410,000 | 2,660,000 | hesaplanmadı | 202 koltuk karşılanamadı |
| Ş2 | S1 şirket içi dinamik — ilk alış T−150 (VARSAYIM) | 20 | 14 | 13 | 1,785,000 | 2,660,000 | -32.9% | her gün tüm talep karşılandı |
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
- Günlük satırlar: `results/scenarios_daily_tabu.csv`.
