# Plan kararlılığı: kesim öncesi tek değişiklik — tam yeniden çözüm ve onarım

Komut: `python -m servisnet experiment stability --time-limit 20` · veri: sentetik (seed 496) · kod: `47dca6a+commit edilmemiş değişiklik` · üretildi: 2026-12-06T20:06:17+03:00


Temel plan: sentetik demo günü, CW+LS 20 sn: 26 araç, amaç 185,589.38 TL, 568 atama (kesin + tahmini koltuk), karşılanamayan koltuk 33. Değişiklikler tohum 496 ile rastgele seçildi: kesin yolcu iptali ve yanıtsız/hayır diyen çalışanın varsayılan durağından "bineceğim" demesi. Tam çözüm aynı süre sınırıyla baştan CW+LS'dir (süre sınırlı olduğu için tohum ve makineye duyarlı, K-22).

"Bildirim alan diğer çalışan": değişikliği yapan dışında, eski ya da yeni planda kesin rezervasyonu olup ekranda gördüğü bilgisi (durak, alış, araç, varış, koltuk) değişen çalışan sayısı (`servisnet.notify`). "Değişen araç": ziyaret dizisi, koltuğu ya da alış dakikası değişen araç sayısı.

| Değişiklik | Çalışan | Yöntem | İhlal | Bildirim alan diğer çalışan | Değişen araç | Araç | Amaç TL | Karşılanamayan koltuk | Süre sn |
|---|---|---|---|---|---|---|---|---|---|
| iptal | E2-339 | tam (CW+LS) | 0 | 131 | 9 | 26 | 185,756.16 | 34 | 19.01 |
| iptal | E2-339 | onarım | 0 | 0 | 1 | 26 | 185,589.38 | 33 | 0.05 |
| iptal | E2-225 | tam (CW+LS) | 0 | 256 | 24 | 27 | 190,014.75 | 33 | 19.01 |
| iptal | E2-225 | onarım | 0 | 0 | 1 | 26 | 185,589.38 | 33 | 0.05 |
| iptal | E1-195 | tam (CW+LS) | 0 | 271 | 23 | 26 | 186,798.73 | 33 | 19.02 |
| iptal | E1-195 | onarım | 0 | 0 | 1 | 26 | 185,589.38 | 33 | 0.06 |
| iptal | E2-135 | tam (CW+LS) | 0 | 273 | 25 | 25 | 180,507.06 | 33 | 19.04 |
| iptal | E2-135 | onarım | 0 | 0 | 1 | 26 | 185,589.38 | 33 | 0.06 |
| iptal | E2-015 | tam (CW+LS) | 0 | 278 | 24 | 26 | 185,879.33 | 34 | 19.03 |
| iptal | E2-015 | onarım | 0 | 0 | 1 | 26 | 185,589.38 | 33 | 0.06 |
| ekleme | E2-460 | tam (CW+LS) | 0 | 140 | 9 | 26 | 185,259.74 | 33 | 19.01 |
| ekleme | E2-460 | onarım | 0 | 0 | 1 | 26 | 185,589.38 | 33 | 0.05 |
| ekleme | E1-279 | tam (CW+LS) | 0 | 99 | 6 | 26 | 185,259.74 | 33 | 19.03 |
| ekleme | E1-279 | onarım | 0 | 0 | 0 | 26 | 185,589.38 | 33 | 0.06 |
| ekleme | E2-005 | tam (CW+LS) | 0 | 287 | 26 | 25 | 177,269.62 | 36 | 19.09 |
| ekleme | E2-005 | onarım | 0 | 0 | 0 | 26 | 185,589.38 | 33 | 0.09 |
| ekleme | E1-229 | tam (CW+LS) | 0 | 279 | 25 | 25 | 177,300.32 | 36 | 19.02 |
| ekleme | E1-229 | onarım | 0 | 0 | 1 | 26 | 185,589.38 | 33 | 0.06 |
| ekleme | E2-462 | tam (CW+LS) | 0 | 287 | 26 | 25 | 177,269.62 | 36 | 19.02 |
| ekleme | E2-462 | onarım | 0 | 0 | 0 | 26 | 185,589.38 | 33 | 0.05 |

## Özet

| Yöntem | Bildirim alan diğer çalışan (en az / ortanca / en çok) | Değişen araç (en az / ortanca / en çok) | Toplam ihlal | Tam çözüme göre amaç farkı (ortanca / en çok) |
|---|---|---|---|---|
| tam (CW+LS) | 99 / 272 / 287 | 6 / 24 / 26 | 0 | — |
| onarım | 0 / 0 / 0 | 0 / 1 / 1 | 0 | +0.18% / +2.82% |

Amaç farkı = (onarım − tam) / tam; artı değer onarımın pahalı olduğunu gösterir. Karşılanamayan koltuk 5 satırda farklı; amaç farkı yalnız eşit olan 5 satırdan hesaplandı (yolcu düşürerek ucuzlayan plan karşılaştırılmaz).

Yorum sınırı: tek gün, tek temel plan, 10 değişiklik; tam çözüm süre sınırlı sezgiseldir, onarımın kalite kaybı başka günlerde ve art arda çok değişiklikte farklı olabilir. Onarım yalnız kesim öncesi değişiklik içindir; kesimde tam çözüm bir kez çalışır (K-24).
