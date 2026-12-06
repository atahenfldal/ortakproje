# λ duyarlılığı (S1 şirket içi, iki şirket toplamı)

Komut: `python -m servisnet experiment lambda` · veri: sentetik (seed 496) · kod: `18cfe05` · üretildi: 2026-12-06T09:57:37+03:00


Son 3 değerlendirme günü ortalaması. Maliyet sütunu emisyon bedeli **hariç** gerçek TL; CO₂ ayrı. λ değerleri VARSAYIM ızgarasıdır (rapor değer vermez, K-05).

| λ (TL/kg CO₂) | Ort. araç | Ort. km | Ort. maliyet TL/gün | Ort. CO₂ kg/gün | İhlal | Karşılanamayan koltuk (3 gün toplamı) |
|---|---|---|---|---|---|---|
| 0 | 26.7 | 683.5 | 189,956 | 434.1 | 0 | 108 |
| 1 | 26.7 | 681.9 | 189,878 | 434.8 | 0 | 108 |
| 2 | 26.7 | 703.5 | 190,360 | 437.8 | 0 | 105 |
| 5 | 26.7 | 689.8 | 189,671 | 426.2 | 0 | 108 |
| 10 | 26.7 | 690.4 | 189,701 | 429.6 | 0 | 108 |
| 50 | 26.7 | 694.4 | 189,903 | 435.9 | 0 | 108 |

**Uyarı:** karşılanamayan koltuk λ satırları arasında aynı değil (λ=0: 108, λ=1: 108, λ=2: 105, λ=5: 108, λ=10: 108, λ=50: 108). Clarke–Wright tek başına uygun olmayan parçaları mevcut rotalara eklemeye çalışır; bunun başarısı rota yapısına, dolayısıyla λ'ya bağlıdır. Bu satırlar aynı talebi taşımadığından maliyet/CO₂ farkı yalnız λ'ya bağlanamaz.

Not: araç tipinin km başına CO₂'si sabit olduğundan λ, amaçta km ağırlığını artırır; yalnız araç sayısı–km ödünleşimi ya da midibüs–otobüs seçimi değiştiğinde çözüm değişir. Sezgisel çözümde küçük farklar arama gürültüsü de olabilir.
