# Sezgisel karşılaştırması: CW+LS ve tabu arama (aynı süre sınırı)

Komut: `python -m servisnet experiment heuristics` · veri: sentetik (seed 496) · kod: `c16c783` · üretildi: 2026-12-06T11:25:49+03:00


Son 5 değerlendirme günü; her plan bağımsız doğrulayıcıdan geçti. CW+LS = Clarke–Wright + yerel arama + çok başlangıç (bugünkü varsayılan); tabu = sürenin %40'ı aynı çok başlangıç, kalanı tabu arama. Fark = tabu − CW+LS (negatif: tabu daha ucuz). Gürültü = aynı yöntemin tohum 0 ve 1 arasındaki mutlak amaç farkı (yalnız ilk süre sınırında). Süre sınırlı arama makine yüküne bağlıdır; sayılar bu makinede tek koşudur.

| Senaryo | Süre (sn) | Eşleşme | Ort. CW+LS amaç TL | Ort. tabu amaç TL | Ort. fark TL | Ort. fark % | En iyi / en kötü fark % | Tabu iyi / eşit / kötü | Ort. araç CW / tabu | En çok araç CW / tabu | Ort. km CW / tabu | CW gürültüsü TL | Tabu gürültüsü TL | Karşılanamayan farklı | İhlal |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| S1 rapor kuralları (T−90) | 20 | 10 | 190,269 | 191,049 | 780 | 0.41% | -1.97% / 2.68% | 5 / 0 / 5 | 26.7 / 27.1 | 27 / 28 | 692 / 662 | 1,558 | 1,824 | 5 | 0 |
| S1 rapor kuralları (T−90) | 60 | 5 | 189,622 | 190,495 | 873 | 0.50% | -1.26% / 3.19% | 2 / 0 / 3 | 26.4 / 26.8 | 27 / 27 | 702 / 696 | — | — | 1 | 0 |
| S1 ilk alış T−150 | 20 | 10 | 167,973 | 168,126 | 153 | 0.11% | -0.95% / 1.51% | 6 / 0 / 4 | 22.8 / 23.2 | 24 / 24 | 668 / 626 | 1,401 | 550 | 0 | 0 |
| S1 ilk alış T−150 | 60 | 5 | 166,746 | 167,135 | 389 | 0.24% | -0.31% / 1.03% | 2 / 0 / 3 | 22.4 / 23.0 | 24 / 24 | 687 / 629 | — | — | 0 | 0 |
| S2 havuz T−150 (karşı-olgusal) | 20 | 10 | 147,379 | 146,929 | -450 | -0.31% | -1.09% / -0.02% | 10 / 0 / 0 | 21.2 / 21.2 | 22 / 22 | 443 / 434 | 708 | 737 | 0 | 0 |

## Karar kuralı (sonuçlardan önce konuldu)

1. Hiçbir (senaryo, süre, gün, tohum) eşleşmesinde tabu CW+LS'den kötü değil: **sağlanmadı**
2. Karşılanamayan koltuk her eşleşmede aynı ve ihlal 0: **sağlanmadı**
3. Gürültü ölçülen her satırda ortalama iyileşme, CW+LS'nin tohumlar arası ortalama farkından büyük: **sağlanmadı**

Sonuç: **varsayılan cw kalmalı (ya da EM/ekip kararı)**. Aylık filo en çok günlük araç sayısıyla hesaplandığından 'En çok araç' sütunu tasarruf satırını doğrudan etkiler.

Eşleşme başına satırlar: `results/heuristics_compare.csv`.
