# Ortak veri sözleşmesi v0.1

Tek doğruluk kaynağı: `src/servisnet/contract.py` (pydantic). Bu belge onun açıklamasıdır.
Değişiklik yalnız koordinatör onayıyla ve `tests/test_contract_toy.py` güncellenerek yapılır.

## 1. Birimler ve kimlikler
| Büyüklük | Birim | Not |
|---|---|---|
| Zaman | dakika, servis gününün 00:00'ından (Europe/Istanbul), float | 08:30 = 510 |
| Mesafe | km | |
| Para | TL (TRY), **günlük** | aylık filo maliyeti ayrı raporlanır (K-04) |
| Emisyon | kg CO₂ | emisyon maliyeti = λ (TL/kg) × kg |
| Çalışan | `E<şirket>-<no>` (ör. `E1-001`) | isim, adres yok |
| Durak | serbest kimlik; varış düğümü `M` (Maslak) | |
| Grup | `G-<durak>-<şirket>-<esneklik>` | aynı durak+şirket+varış penceresi |

## 2. Akış
```
çalışan (aday duraklar, yürüme ≤ 10 dk) ─rezervasyon/tahmin→ talep grubu (durak×şirket×pencere)
   ─kapasiteyi aşarsa böl→ ziyaret parçaları ─çözücü→ araç rotaları ─doğrulayıcı→ plan.json → çalışan ekranı + şirket paneli
```

## 3. `PlanningInput` (veri/talep → rota)
`instance_id, scenario, data_label (TOY|SENTETIK|GOZLEM), service_date, period="sabah", knowledge_cutoff`,
`params` (capacity_factor 0.90, max_ride_ratio 1.5, earliest_pickup_offset_min 90, max_walk_min 10,
dwell_min_per_stop 0, arrival_buffer_min 0, lambda_tl_per_kg_co2), `destination`, `companies[]`
(`company_id, name, shift_start_min, pool_partners[]`), `vehicle_types[]` (`seats, fixed_cost_tl_per_day,
var_cost_tl_per_km, co2_kg_per_km, source`), `fleet[]` (`vehicle_id, type_id, company_id`), `stops[]`,
`demand_groups[]`, `matrix` (`nodes, time_min, dist_km, source`).

`DemandGroup`: `stop_id, company_id, shift_start_min (T), window_start_min, window_end_min, flex_class,
reserved[{employee_id, walk_min}], no_response[{employee_id, p_hat, walk_min}], declined_ids[],
forecast_expected = Σp_hat, planned_seats = |reserved| + ceil(Σp_hat)`.

Varış pencereleri (rapor 6.4): sabit [T−30, T], esnek30 [T−30, T+30], tam_esnek [T−60, T+60].

## 4. `PlanOutput` (rota → arayüz/doğrulayıcı)
`method, solver_status (OPTIMAL|FEASIBLE|INFEASIBLE|NO_SOLUTION|ERROR), optimality_note, objective_tl,
best_bound_tl, gap, time_limit_s, runtime_s, served_all, unserved[{group_id, seats, reason}], routes[], assignments[], totals`.

- `OPTIMAL` yalnız kanıt varsa (tam sayım ya da MILP'in kapattığı alt sınır). Sezgisel her zaman `FEASIBLE`.
- `Route`: `vehicle_id, type_id, company_ids, visits[{seq, stop_id, group_id, seats, pickup_min}], arrival_min,
  distance_km, duration_min, fixed_cost_tl, var_cost_tl, co2_kg, emission_cost_tl, objective_tl`.
  Rota ilk alıştan başlar, `M`'de biter; depoya dönüş yoktur. `M` bir ziyaret olamaz.
- `Assignment`: `employee_id, group_id, vehicle_id, stop_id, pickup_min, eta_min, basis (REZERVASYON|TAHMINI_KOLTUK)`.
  Kesin yolcu bir koltuğa bağlıdır. `TAHMINI_KOLTUK` bir koltuk garantisi değildir: grubun ⌈Σp̂⌉ tahmini koltuğu
  gruptaki bütün yanıtsız çalışanlarla ilişkilendirilir (toy3'te 1 tahmini koltuk, 2 yanıtsız çalışan). Bu yüzden
  doğrulayıcı koltuk sayımında tahmini atamaları saymaz.
- Karşılanamayan her koltuk `unserved` içinde; `served_all = (unserved boş)`. Yolcu düşürülmüş plan tasarruf karşılaştırmasına girmez.

## 5. Kısıtlar (doğrulayıcının denetlediği)
| Kod | Kural | Kaynak |
|---|---|---|
| `CAPACITY` | Araçtaki koltuk toplamı ≤ ⌊0,90 × koltuk⌋ (27→24, 45→40) | R 6.4, S 27 |
| `INCOMPATIBLE_COMPANIES` | Aynı araçta iki şirket ancak karşılıklı `pool_partners` ise | R 2, 5 (form s.17) |
| `VEHICLE_COMPANY` | Araç sahibi şirket, taşıdığı her şirketle uyumlu olmalı | K-09 |
| `WINDOW` | Her grubun varışı kendi penceresinde: `a_g ≤ arrival ≤ b_g` (araçtaki her grup ayrı) | R 6.4 kısıt 4 |
| `EARLY_PICKUP` | Her grubun alışı ≥ T − 90 dk | R 6.4, KE1 H1 |
| `RIDE_TIME` | `arrival − pickup_g ≤ 1,5 × d_g`, d_g = durak→`M` matris süresi | R 6.4 kısıt 5, K-02 |
| `WALK` | Her yolcunun `walk_min ≤ max_walk_min` | R 6.4 kısıt 7 |
| `TIME_INCONSISTENT` | `pickup_{k+1} ≥ pickup_k + t(k,k+1)` (+ durak değişirse bekleme), `arrival ≥ pickup_son + t(son,M)` | matris |
| `MISSING_DEMAND` | Grubun planlanan koltukları = rotalardaki koltuklar + `unserved` | R 6.4 kısıt 1 |
| `OVER_SERVED` | Gruba planlanandan fazla koltuk verilmiş | |
| `UNSERVED_FLAG` | `served_all` ile `unserved` tutarsız, ya da `served_all=true` iken rotalarda eksik koltuk var | |
| `VEHICLE_REUSED` | Bir araç birden çok rotada | sabah tek sefer |
| `UNKNOWN_REF` | Bilinmeyen araç/grup/durak, ziyaret durağı grubun durağı değil, `M` ziyaret | |
| `COST_MISMATCH` | Rota mesafe/maliyet/CO₂/amaç yeniden hesapla tutmuyor (±0,01) | R 6.4 amaç |
| `TOTALS_MISMATCH` | `totals` rotalardan yeniden hesapla tutmuyor | |
| `ASSIGNMENT` | Kesin rezervasyonlu yolcu yanlış araca/saate bağlı ya da hiç bağlı değil (grubu karşılandıysa) | |

Zaman çizelgesi (K-03): çözücüler beklemeden sürer ve en geç uygun anda varır; doğrulayıcı ise
herhangi bir tutarlı çizelgeyi kabul eder (beklemeye izin verir, ihlali ölçer).

## 6. toy3 örneği (`examples/toy3/`)
Servis günü 2026-12-08, kesim 2026-12-07 20:00, T = 08:30 (510), λ = 2 TL/kg (örnek).
Beklenen plan (`plan_expected.json`, elle hesap `tests/test_contract_toy.py` başında):

| Araç | Rota | Alış | Varış | km | Maliyet TL/gün | CO₂ kg | Amaç TL |
|---|---|---|---|---|---|---|---|
| S1-V01 | A→B→M | 07:58, 08:10 | 08:30 | 16 | 6.262,23 | 8,64 | 6.279,51 |
| S2-V01 | C→M | 08:05 | 08:30 | 12 | 6.287,58 | 6,48 | 6.300,54 |
| Toplam | 2 araç, 9 koltuk (7 kesin + 2 tahmini) | | | 28 | 12.549,80 | 15,12 | 12.580,04 |

Doğrulayıcının yakalaması gerekenler: N1 A→C→B→M tek araçta (S1-V01) → yalnız şirket ihlalleri
(`INCOMPATIBLE_COMPANIES`, `VEHICLE_COMPANY`), süre/pencere ihlali yok (A 43 ≤ 45, C 28 ≤ 37,5, B 20 ≤ 30);
N2 B→A→M → `RIDE_TIME` (42 > 30); N3 C grubu planda yok ama `served_all=true` → `MISSING_DEMAND`+`UNSERVED_FLAG`;
N4 S1-V01 varış 08:35 → `WINDOW`; 24 yolcu geçer, 25 → `CAPACITY`.
