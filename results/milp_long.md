# MILP uzun süre sınırı (600 sn): 60 sn'de kapanmayan alt örnekler

Komut: `python -m servisnet experiment milp-long` · veri: sentetik (seed 496) · kod: `e582f04` · üretildi: 2026-12-06T19:29:21+03:00


Alt örnekler `results/milp_vs_heuristic.md` ile **aynı** (2026-12-07 günü, aynı tohumlu durak seçimi); orada 60 sn'de OPTIMAL kapanmayan satırlar. Her alt örnek her çözücüyle 600 sn (model kurma dahil, duvar saati); çözücü başına 7 süreç paralel. SCIP'e CW+LS planı ipucu olarak verildi; HiGHS'e verilmedi (OR-Tools 9.15 / HiGHS 1.12'de ipucu süreci çökertti). Göreli gap toleransı 0.

| Şirket | Durak | Yolcu | Tohum | Çözücü | Durum | MILP amaç | Alt sınır | Gap | Süre sn | İhlal | 60 sn alt sınır (SCIP) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| S1 | 20 | 37 | 2 | SCIP | FEASIBLE | 25,704.28 | 21,056.09 | 18.08% | 599.7 | 0 | 20,029.34 |
| S1 | 25 | 53 | 1 | SCIP | FEASIBLE | 26,653.51 | 20,993.15 | 21.24% | 600.2 | 0 | 20,891.96 |
| S1 | 25 | 49 | 2 | SCIP | FEASIBLE | 32,805.54 | 26,750.08 | 18.46% | 600.2 | 0 | 26,453.55 |
| S2 | 20 | 60 | 1 | SCIP | OPTIMAL | 40,120.64 | 40,120.64 | 0.00% | 519.0 | 0 | 34,700.76 |
| S2 | 20 | 66 | 2 | SCIP | FEASIBLE | 32,899.34 | 26,672.36 | 18.93% | 599.7 | 0 | 26,644.78 |
| S2 | 25 | 77 | 1 | SCIP | FEASIBLE | 39,835.58 | 33,416.23 | 16.11% | 600.5 | 0 | 33,405.09 |
| S2 | 25 | 77 | 2 | SCIP | FEASIBLE | 40,321.10 | 34,471.05 | 14.51% | 600.1 | 0 | 34,334.76 |
| S1 | 20 | 37 | 2 | HIGHS | NO_SOLUTION | — | — | — | 600.3 | — | 20,029.34 |
| S1 | 25 | 53 | 1 | HIGHS | NO_SOLUTION | — | — | — | 600.5 | — | 20,891.96 |
| S1 | 25 | 49 | 2 | HIGHS | NO_SOLUTION | — | — | — | 600.6 | — | 26,453.55 |
| S2 | 20 | 60 | 1 | HIGHS | OPTIMAL | 40,120.64 | 40,120.64 | 0.00% | 488.5 | 0 | 34,700.76 |
| S2 | 20 | 66 | 2 | HIGHS | NO_SOLUTION | — | — | — | 601.3 | — | 26,644.78 |
| S2 | 25 | 77 | 1 | HIGHS | NO_SOLUTION | — | — | — | 601.3 | — | 33,405.09 |
| S2 | 25 | 77 | 2 | HIGHS | NO_SOLUTION | — | — | — | 601.2 | — | 34,334.76 |

## CW+LS kalitesi: örnek başına en iyi bilinen sınırlar

Alt sınır = bütün koşulardaki (60 sn ve uzun, bütün çözücüler) en büyük kanıtlı alt sınır; bir koşu OPTIMAL kapandıysa o değer. En iyi çözüm = MILP koşuları ve CW+LS içinde en düşük amaç (aynı karşılanan koltukla). CW farkı = (CW − alt sınır) / alt sınır: optimum kanıtlıysa gerçek fark, değilse **üst tahmin**.

| Şirket | Durak | Tohum | Optimum kanıtlı mı | En iyi alt sınır | En iyi çözüm | CW+LS amaç | CW farkı | Not |
|---|---|---|---|---|---|---|---|---|
| S1 | 20 | 2 | hayır | 21,056.09 | 25,704.28 | 25,704.28 | 22.08% |  |
| S1 | 25 | 1 | hayır | 20,993.15 | 26,653.51 | 26,653.51 | 26.96% |  |
| S1 | 25 | 2 | hayır | 26,750.08 | 32,805.54 | 32,805.54 | 22.64% |  |
| S2 | 20 | 1 | evet | 40,120.64 | 40,120.64 | 40,120.64 | 0.00% | CW optimum |
| S2 | 20 | 2 | hayır | 26,672.36 | 32,899.34 | 32,899.34 | 23.35% |  |
| S2 | 25 | 1 | hayır | 33,416.23 | 39,835.58 | 39,835.58 | 19.21% |  |
| S2 | 25 | 2 | hayır | 34,471.05 | 40,283.95 | 40,321.10 | 16.97% | tabu (60 sn) CW'den daha iyi çözüm buldu → CW optimum değil |

Uzun koşuda optimumu kanıtlanan alt örnek: 1 / 7. Kanıtlanmayanlarda fark sütunu, gerçek farkın üst sınırıdır; MILP alt sınırının zayıflığından da gelebilir.
