# MILP, Clarke–Wright ve tabu arama karşılaştırması (aynı amaç, aynı kısıtlar)

Komut: `python -m servisnet experiment milp` · veri: sentetik (seed 496) · kod: `5e1eddb` · üretildi: 2026-12-06T10:31:17+03:00


Alt örnekler 2026-12-07 günü talebinden rastgele durak alt kümeleri (tek şirket). MILP: rapor 6.4 modeli, OR-Tools SCIP, süre sınırı 60 sn, sezgisel çözüm ipucu (SetHint) olarak verildi; 'İpucu' sütunu ipucunun modele eşlenip eşlenmediğini gösterir. CW+LS: Clarke–Wright + yerel arama + çok başlangıç; Tabu: aynı başlangıçtan tabu arama (aynı süre sınırı). Durum OPTIMAL değilse MILP sonucu 'bulunan çözüm'dür; fark bu durumda **alt sınıra göre** üst tahmindir.

| Şirket | Durak | Yolcu | İpucu | MILP durumu | MILP amaç | Alt sınır | MILP gap | MILP sn | CW+LS amaç | CW sn | CW farkı | Tabu amaç | Tabu sn | Tabu farkı | Fark referansı | Karşılanamayan koltuk (MILP/CW/Tabu) | İhlal (MILP/CW/Tabu) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| S1 | 15 | 27 | evet | OPTIMAL | 32,918.51 | 32,918.51 | 0.00% | 8.9 | 32,918.51 | 0.45 | 0.00% | 32,918.51 | 1.71 | 0.00% | optimum | 2/2/2 | 0/0/0 |
| S1 | 15 | 31 | evet | OPTIMAL | 27,429.24 | 27,429.24 | 0.00% | 12.2 | 27,429.24 | 0.52 | 0.00% | 27,429.24 | 1.9 | 0.00% | optimum | 2/2/2 | 0/0/0 |
| S1 | 20 | 39 | evet | OPTIMAL | 26,888.49 | 26,888.49 | 0.00% | 2.9 | 26,888.49 | 0.47 | 0.00% | 26,888.49 | 3.28 | 0.00% | optimum | 2/2/2 | 0/0/0 |
| S1 | 20 | 37 | evet | FEASIBLE | 25,704.28 | 20,029.34 | 22.08% | 60.1 | 25,704.28 | 0.65 | 28.33% | 25,704.28 | 2.31 | 28.33% | alt sınır | 0/0/0 | 0/0/0 |
| S1 | 25 | 53 | evet | FEASIBLE | 26,653.51 | 20,891.96 | 21.62% | 59.8 | 26,653.51 | 0.84 | 27.58% | 26,653.51 | 2.52 | 27.58% | alt sınır | 7/7/7 | 0/0/0 |
| S1 | 25 | 49 | evet | FEASIBLE | 32,805.54 | 26,453.55 | 19.36% | 60.1 | 32,805.54 | 1.32 | 24.01% | 32,805.54 | 4.5 | 24.01% | alt sınır | 0/0/0 | 0/0/0 |
| S2 | 15 | 39 | evet | OPTIMAL | 33,676.07 | 33,676.07 | 0.00% | 8.2 | 33,676.07 | 0.49 | 0.00% | 33,676.07 | 1.44 | 0.00% | optimum | 1/1/1 | 0/0/0 |
| S2 | 15 | 39 | evet | OPTIMAL | 27,284.91 | 27,284.91 | 0.00% | 13.2 | 27,284.91 | 0.52 | 0.00% | 27,284.91 | 7.03 | 0.00% | optimum | 0/0/0 | 0/0/0 |
| S2 | 20 | 60 | evet | FEASIBLE | 40,120.64 | 34,700.76 | 13.51% | 59.7 | 40,120.64 | 0.7 | 15.62% | 40,120.64 | 3.43 | 15.62% | alt sınır | 0/0/0 | 0/0/0 |
| S2 | 20 | 66 | evet | FEASIBLE | 32,899.34 | 26,644.78 | 19.01% | 60.4 | 32,899.34 | 1.04 | 23.47% | 32,899.34 | 5.78 | 23.47% | alt sınır | 0/0/0 | 0/0/0 |
| S2 | 25 | 77 | evet | FEASIBLE | 39,835.58 | 33,405.09 | 16.14% | 60.0 | 39,835.58 | 1.12 | 19.25% | 39,835.58 | 5.26 | 19.25% | alt sınır | 3/3/3 | 0/0/0 |
| S2 | 25 | 77 | evet | FEASIBLE | 40,321.10 | 34,334.76 | 14.85% | 60.3 | 40,321.10 | 1.32 | 17.44% | 40,283.95 | 5.91 | 17.33% | alt sınır | 2/2/2 | 0/0/0 |

Özet: 12 örneğin 5 tanesinde MILP optimumu kanıtladı; bunların 5 tanesinde CW+LS, 5 tanesinde tabu optimumu buldu. Tabu 1 örnekte CW+LS'den daha iyi plan buldu (S2/25 durak/tohum 2: 40,321.10 → 40,283.95 TL); 1 örnekte süre sınırında duran MILP'in bulduğu çözümden daha iyi plan buldu (o örneklerde MILP'in bulduğu çözümün optimum olmadığı böylece gösterilmiş olur). Optimum kanıtlanmayan örneklerde farkın ne kadarının sezgiselden, ne kadarının zayıf alt sınırdan geldiği bilinmez.
