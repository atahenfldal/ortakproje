# Tahmin değerlendirmesi — ileri tarihli (rolling-origin)

Veri: `data/synthetic` (SENTETIK; geçmiş 2026-09-04 – 2026-12-07). Komut: `python -m servisnet.forecast.evaluate --data data/synthetic --out results`.
Değerlendirme günleri: son 22 iş günü (2026-11-06 – 2026-12-07); her D için p̂ yalnız D'den önceki satırlardan (ilk D'de 44 gün, son D'de 65 gün geçmiş). α = 5.
Rezervasyon: D'nin kesim öncesi bildirimleri (EVET → seçtiği durak, HAYIR → 0, kayıt yok → CEVAP_YOK). Planlanan koltuk `build_planning_input` ile (K-07: grup = durak × şirket × esneklik, koltuk = kesin + ⌈Σp̂⌉).
Gerçekleşen: D'de servise binenlerin o günkü başlangıç durağı. Günlük ayrıntı: `forecast_eval.csv`.

Yöntemler:
- **M0**: M0 (K-08): çalışanın CEVAP_YOK günlerindeki biniş oranı, şirket oranına α ile çekilmiş
- **HAFTA_GUNU**: M0'ın hafta günü sürümü (aynı hafta günü; az gözlemde çalışanın M0 değerine çekilir)
- **SIFIR**: yalnız rezervasyon (CEVAP_YOK -> 0 koltuk)

## Şirket düzeyi (günlük toplam koltuk)

| Yöntem | Şirket | Gerçekleşen ort. | Planlanan ort. | Kesin ort. | MAE | Ort. sapma (plan − gerç.) | Yuvarlamasız beklenen ort. | MAE (yuvarlamasız) | Ort. sapma (yuvarlamasız) |
|---|---|---|---|---|---|---|---|---|---|
| M0 | Ş1 | 184,1 | 237,8 | 130,6 | 53,6 | 53,6 | 181,5 | 5,2 | -2,6 |
| M0 | Ş2 | 258,3 | 323,7 | 184,1 | 65,4 | 65,4 | 250,5 | 8,9 | -7,9 |
| M0 | Toplam | 442,5 | 561,5 | 314,7 | 119,0 | 119,0 | 431,9 | 11,3 | -10,5 |
| HAFTA_GUNU | Ş1 | 184,1 | 237,6 | 130,6 | 53,5 | 53,5 | 181,4 | 4,5 | -2,8 |
| HAFTA_GUNU | Ş2 | 258,3 | 324,1 | 184,1 | 65,8 | 65,8 | 250,6 | 8,4 | -7,8 |
| HAFTA_GUNU | Toplam | 442,5 | 561,7 | 314,7 | 119,3 | 119,3 | 431,9 | 10,7 | -10,5 |
| SIFIR | Ş1 | 184,1 | 130,6 | 130,6 | 53,5 | -53,5 | 130,6 | 53,5 | -53,5 |
| SIFIR | Ş2 | 258,3 | 184,1 | 184,1 | 74,2 | -74,2 | 184,1 | 74,2 | -74,2 |
| SIFIR | Toplam | 442,5 | 314,7 | 314,7 | 127,7 | -127,7 | 314,7 | 127,7 | -127,7 |

## Durak × şirket düzeyi

Hücre = (durak, şirket, gün) — planlanan ya da gerçekleşen > 0. Açık koltuk = Σ max(0, gerçekleşen − planlanan); boş planlı koltuk = Σ max(0, planlanan − gerçekleşen).

| Yöntem | Şirket | MAE / hücre | Açık koltuk (toplam, 22 gün) | Açık koltuk / gün | Boş planlı koltuk (toplam) | Boş planlı koltuk / gün |
|---|---|---|---|---|---|---|
| M0 | Ş1 | 0,55 | 61 | 2,8 | 1241 | 56,4 |
| M0 | Ş2 | 0,67 | 108 | 4,9 | 1547 | 70,3 |
| M0 | Toplam | 0,61 | 169 | 7,7 | 2788 | 126,7 |
| HAFTA_GUNU | Ş1 | 0,55 | 60 | 2,7 | 1236 | 56,2 |
| HAFTA_GUNU | Ş2 | 0,67 | 108 | 4,9 | 1556 | 70,7 |
| HAFTA_GUNU | Toplam | 0,61 | 168 | 7,6 | 2792 | 126,9 |
| SIFIR | Ş1 | 0,56 | 1178 | 53,5 | 0 | 0,0 |
| SIFIR | Ş2 | 0,70 | 1632 | 74,2 | 0 | 0,0 |
| SIFIR | Toplam | 0,63 | 2810 | 127,7 | 0 | 0,0 |

## Kısa yorum

- Yalnız rezervasyon (SIFIR) günde ortalama 127,7 koltuk eksik planlar (açık koltuk 127,7/gün); M0 ile açık koltuk 7,7/gün, boş planlı koltuk 126,7/gün.
- M0'da yuvarlamasız beklenen (kesin + Σp̂) ile gerçekleşen farkı ortalama -10,5 koltuk/gün; grup başına ⌈Σp̂⌉ yuvarlaması planı ortalama 129,6 koltuk/gün artırır (K-07: tahmini koltuk alan grup sayısı günde ortalama 225,4; her grup en fazla 1 koltuk yukarı yuvarlanır).
- Durak × şirket MAE: M0 0,610, HAFTA_GUNU 0,611 → bu veride daha düşük olan M0. Sentetik veride hafta günü etkisi yalnız ofise gelme olasılığındadır (K-15 VARSAYIM deseni).
- Sentetik veride EVET verenlerin hepsi biner ve bildirdiği durağa gelir (VARSAYIM); bu yüzden hatanın tamamı CEVAP_YOK kovasından ve bu kişilerin varsayılan durak dışındaki bir noktadan binmesinden gelir. Rezervasyon sonrası gelmeme ya da kesimden sonra durak değişikliği bu değerlendirmede ölçülmemiştir.
- Bu sayılar SENTETİK veridendir; gerçek kullanım verisi yerine geçmez.
