# MILP ve Clarke–Wright karşılaştırması (aynı amaç, aynı kısıtlar)

Komut: `python -m servisnet experiment milp` · veri: sentetik (seed 496) · kod: `18cfe05` · üretildi: 2026-12-06T09:51:54+03:00


Alt örnekler 2026-12-07 günü talebinden rastgele durak alt kümeleri (tek şirket). MILP: rapor 6.4 modeli, OR-Tools SCIP, süre sınırı 60 sn, sezgisel çözüm ipucu (SetHint) olarak verildi; 'İpucu' sütunu ipucunun modele eşlenip eşlenmediğini gösterir. Durum OPTIMAL değilse MILP sonucu 'bulunan çözüm'dür; fark bu durumda **alt sınıra göre** üst tahmindir.

| Şirket | Durak | Yolcu | İpucu | MILP durumu | MILP amaç | Alt sınır | MILP gap | MILP sn | CW+LS amaç | CW sn | CW farkı | Fark referansı | Karşılanamayan koltuk (MILP/CW) | İhlal (MILP/CW) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| S1 | 15 | 27 | evet | OPTIMAL | 32,918.51 | 32,918.51 | 0.00% | 7.7 | 32,918.51 | 0.39 | 0.00% | optimum | 2/2 | 0/0 |
| S1 | 15 | 31 | evet | OPTIMAL | 27,429.24 | 27,429.24 | 0.00% | 9.7 | 27,429.24 | 0.42 | 0.00% | optimum | 2/2 | 0/0 |
| S1 | 20 | 39 | evet | OPTIMAL | 26,888.49 | 26,888.49 | 0.00% | 2.4 | 26,888.49 | 0.42 | 0.00% | optimum | 2/2 | 0/0 |
| S1 | 20 | 37 | evet | FEASIBLE | 25,704.28 | 20,034.04 | 22.06% | 59.4 | 25,704.28 | 0.59 | 28.30% | alt sınır | 0/0 | 0/0 |
| S1 | 25 | 53 | evet | FEASIBLE | 26,653.51 | 20,899.75 | 21.59% | 60.2 | 26,653.51 | 0.8 | 27.53% | alt sınır | 7/7 | 0/0 |
| S1 | 25 | 49 | evet | FEASIBLE | 32,805.54 | 26,468.08 | 19.32% | 59.7 | 32,805.54 | 1.25 | 23.94% | alt sınır | 0/0 | 0/0 |
| S2 | 15 | 39 | evet | OPTIMAL | 33,676.07 | 33,676.07 | 0.00% | 7.5 | 33,676.07 | 0.42 | 0.00% | optimum | 1/1 | 0/0 |
| S2 | 15 | 39 | evet | OPTIMAL | 27,284.91 | 27,284.91 | 0.00% | 12.0 | 27,284.91 | 0.48 | 0.00% | optimum | 0/0 | 0/0 |
| S2 | 20 | 60 | evet | FEASIBLE | 40,120.64 | 34,700.76 | 13.51% | 59.7 | 40,120.64 | 0.68 | 15.62% | alt sınır | 0/0 | 0/0 |
| S2 | 20 | 66 | evet | FEASIBLE | 32,899.34 | 26,658.90 | 18.97% | 59.9 | 32,899.34 | 1.01 | 23.41% | alt sınır | 0/0 | 0/0 |
| S2 | 25 | 77 | evet | FEASIBLE | 39,835.58 | 33,409.40 | 16.13% | 60.8 | 39,835.58 | 1.11 | 19.23% | alt sınır | 3/3 | 0/0 |
| S2 | 25 | 77 | evet | FEASIBLE | 40,321.10 | 34,365.44 | 14.77% | 60.6 | 40,321.10 | 1.27 | 17.33% | alt sınır | 2/2 | 0/0 |
