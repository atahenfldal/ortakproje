# Kesin MILP: rota sayımı + küme bölme ile alt örneklerin optimumu ve CW+LS'nin gerçek farkı

Komut: `python -m servisnet experiment milp-exact` · veri: sentetik (seed 496) · kod: `1211f50` · üretildi: 2026-12-06T22:23:23+03:00


Alt örnekler `results/milp_vs_heuristic.md` ve `results/milp_long.md` ile **aynı** (2026-12-07 günü, aynı tohumlu durak seçimi: `_milp_sub`). Yöntem (`routing/set_partition.py`): (1) değerlendiricinin kurallarıyla (K-03 varış/biniş, erken biniş sınırı, yolculuk oranı, etkin kapasite, şirket uyumu) bütün uygun parça kümeleri sondan başa eklemeyle sayılır; aynı küme için yalnız en kısa sıra tutulur (baskınlık eleme kayıpsız: aynı küme + aynı ilk durakta süre, en erken biniş sınırı ve km'si daha kötü olan kısmi rota atılır). (2) Küme bölme: her parça tam bir rotada, araç sınıfı (tip, sahip) başına adet sınırı; sütun maliyeti = sabit + değişken (km). (3) LP gevşetmesi bütün sütunlar üzerinden sütun üretimiyle (fiyatlama tam tarama) çözülür. (4) CW+LS planı ve LP sütunlarıyla tam sayılı çözüm → üst sınır UB. (5) Sabit araç maliyeti büyük olduğundan kök LP kesirli araç sayısıyla zayıftır; çözümler toplam araç sayısı k'ye göre ayrıştırılır: her k için Σx = k kısıtlı LP yine bütün sütunlar üzerinden çözülür (LB(k), k'de dışbükey; LB(k) ≥ UB olan k elenir). Her açık k'de indirgenmiş maliyeti UB − LB(k)'den büyük sütun hiçbir iyileştiren çözümde olamaz, atılır; kalanlarla Σx = k kısıtlı SCIP, göreli gap toleransı 0. Bütün açık k'ler kapanınca sonuç bütün rotalar üzerinden optimumdur. Süre sınırı örnek başına 900 sn (sayım dahil, duvar saati), 2 süreç paralel. **Optimum** sütunu yalnız durum OPTIMAL ise doludur; plan bağımsız doğrulayıcıdan geçirildi ve amaç `build_plan` ile yeniden hesaplandı.

| Şirket | Durak | Yolcu | Tohum | Parça | Uygun rota (küme) | Sayım sn | Çözüm sn (toplam) | Durum | Optimum | Alt sınır (kanıtlanmadıysa) | CW+LS amaç | Gerçek CW farkı | Önceki üst tahmin | Kalan sütun | İhlal | Karşılanamayan (KB/CW) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| S1 | 15 | 27 | 1 | 24 | 648 | 0.0 | 0.1 | OPTIMAL | 32,918.51 | — | 32,918.51 | 0.00% | 0.00% | 0 | 0 | 2/2 |
| S1 | 15 | 31 | 2 | 25 | 5,375 | 0.1 | 0.5 | OPTIMAL | 27,429.24 | — | 27,429.24 | 0.00% | 0.00% | 0 | 0 | 2/2 |
| S1 | 20 | 39 | 1 | 25 | 5,236 | 0.1 | 0.4 | OPTIMAL | 26,888.49 | — | 26,888.49 | 0.00% | 0.00% | 0 | 0 | 2/2 |
| S1 | 20 | 37 | 2 | 29 | 40,292 | 0.7 | 1.9 | OPTIMAL | 25,704.28 | — | 25,704.28 | 0.00% | 22.08% | 4,893 | 0 | 0/0 |
| S1 | 25 | 53 | 1 | 38 | 2,037,236 | 51.6 | 126.0 | OPTIMAL | 26,653.51 | — | 26,653.51 | 0.00% | 26.96% | 0 | 0 | 7/7 |
| S1 | 25 | 49 | 2 | 39 | ≥ 11,397,828 (sayım eksik) | 220.5 | 222.7 | NO_SOLUTION | — | — | 32,805.54 | — | 22.64% | — | — | —/0 |
| S2 | 15 | 39 | 1 | 27 | 4,098 | 0.1 | 0.4 | OPTIMAL | 33,676.07 | — | 33,676.07 | 0.00% | 0.00% | 0 | 0 | 1/1 |
| S2 | 15 | 39 | 2 | 25 | 3,522 | 0.0 | 0.4 | OPTIMAL | 27,284.91 | — | 27,284.91 | 0.00% | 0.00% | 0 | 0 | 0/0 |
| S2 | 20 | 60 | 1 | 35 | 24,663 | 0.5 | 1.2 | OPTIMAL | 40,120.64 | — | 40,120.64 | 0.00% | 0.00% | 0 | 0 | 0/0 |
| S2 | 20 | 66 | 2 | 42 | 2,602,236 | 82.7 | 283.7 | OPTIMAL | 32,899.34 | — | 32,899.34 | 0.00% | 23.35% | 156,323 | 0 | 0/0 |
| S2 | 25 | 77 | 1 | 45 | 617,631 | 17.2 | 45.4 | OPTIMAL | 39,835.58 | — | 39,835.58 | 0.00% | 19.21% | 482 | 0 | 3/3 |
| S2 | 25 | 77 | 2 | 44 | 754,884 | 19.5 | 66.3 | OPTIMAL | 40,283.95 | — | 40,321.10 | 0.09% | 16.97% | 4,060 | 0 | 2/2 |

Optimumu kanıtlanan alt örnek: **11 / 12**. Kanıtlı örneklerde CW+LS'nin gerçek farkı: en az 0.00%, ortalama 0.01%, en çok 0.09% (10 / 11 örnekte CW+LS planı optimum).

'Kalan sütun' = indirgenmiş maliyet elemesinden sonra SCIP'e verilen sütun sayısı (açık k'lerin toplamı); 0 = bütün k'ler LP sınırıyla elendi, UB'nin optimum olduğu SCIP gerekmeden kanıtlandı. 'Önceki üst tahmin' = (CW − önceki deneylerin en iyi MILP alt sınırı) / alt sınır (`milp` 60 sn ve `milp-long` 600 sn koşuları; CW amacı o deneylerdeki koşudan). Gerçek fark CW+LS'nin bu deneydeki 60 sn koşusuna göredir; zaman sınırlı sezgisel koşudan koşuya ~%1 oynayabilir (K-22).

## Kanıtlanamayan örnekler (notlar)

- S1/25/2: NO_SOLUTION — rota sayımı: 39 parça, 11397828 uygun küme, 15410293 etiket, 220.5 sn — SINIRDA DURDU (eksik) | küme bölme: rota sayımı etiket/süre sınırını aştı; eksik sütunlarla optimum iddia edilemez
