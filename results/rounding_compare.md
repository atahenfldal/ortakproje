# Tahmini koltuk yuvarlama kuralları (K-07, K-20)

Komut: `python scripts/rounding_compare.py` · veri: sentetik (seed 496) · son 22 iş günü (2026-11-06 – 2026-12-07) · gerçekleşen biniş ortalama 442.5/gün · p̂ = M0 (yalnız D'den önceki günler).

| Kural | Planlanan koltuk/gün | Açık koltuk/gün | Boş planlı koltuk/gün |
|---|---|---|---|
| grup başına ⌈Σp̂⌉ (K-07, planlayıcıda kullanılan) | 561.5 | 7.7 | 126.7 |
| durak × şirket başına ⌈Σp̂⌉ (pencereler birleşik — planlanamaz, yalnız karşılaştırma) | 525.8 | 11.3 | 94.6 |
| grup başına en yakın tam sayı | 413.6 | 45.5 | 16.6 |

Açık koltuk, araçtaki boş fiziksel koltukla karşılanabilir ya da yolcu açıkta kalır; boş planlı koltuk araç sayısını ve km'yi artırır. Hangi servis düzeyinin hedefleneceği EM kararıdır (K-20). Değerler SENTETİK veridendir.
