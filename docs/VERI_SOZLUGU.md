# Veri sözlüğü — sentetik veri klasörü

Üretici: `src/servisnet/data/generate.py` (rapor 7.3). Komut (repo kökünden):

```
.venv\Scripts\python -m servisnet.data.generate --seed 496 --out data/synthetic
```

Aynı tohum ve aynı referans dosyalar → bayt bayt aynı dosyalar (`manifest.json` içindeki SHA-256 değerleriyle
denetlenir; `tests/test_generate.py`). Üretim bu makinede 1 saniyenin altında sürer. `data/synthetic/` üretim
klasörüdür, commit'lenmez. Komut ayrıca `results/calibration.md` ve `results/calibration.csv` dosyalarını yazar
(`--no-report` ile kapatılır).

Klasör düzeni `src/servisnet/dataset.py` ile aynıdır; `load_dataset()` ve `planning_input_from_dataset()` doğrudan okur.

## Etiketler

| Etiket | Anlamı |
|---|---|
| GOZLEM | Çalışan anketi (n = 56) ya da şirket görüşme formu (Ş1, Ş2) değeri; rapor bölümüyle birlikte verilir |
| SENTETIK | Üreticinin çektiği satır ya da üretim tasarımı (ör. 66 iş günü, tohum); gerçek kişi, gerçek gün değildir |
| VARSAYIM | Belgede olmayan parametre (ya da raporun kendisinin "varsayım" dediği değer) |
| TURETILMIS | Başka alanlardan hesaplanan değer (ör. kalibrasyon oranı, günlük maliyet) |

R = ara rapor (`docs/kaynak/ara_rapor_revize_grup6.pdf`) bölümü, K = `docs/KARARLAR.md` kararı.

## Gizlilik (R 7.4)

İsim, ev adresi, telefon, e-posta, kimlik numarası yoktur. Çalışan yalnız `E<şirket>-<no>` kimliğiyle temsil edilir.
Konum = ilçe + sentetik aday durak (ilçe merkezinin çevresinde rastgele nokta, etiketi "<ilçe> sentetik durak k");
gerçek adres ya da gerçek durak değildir. `tests/test_generate.py::test_no_name_or_address_columns` sütun adlarını denetler.

## Dosyalar

| Dosya | Satır (seed 496) | Planlamaya girer mi | İçerik |
|---|---|---|---|
| `config.json` | — | evet | instance, servis günü, kesim, parametreler, şirketler, araç tipleri, filo |
| `employees.csv` | 870 | evet | çalışan özellikleri (şirketin bildiği) |
| `origins.csv` | ≈ 1.260 | evet | çalışanın aday durakları ve yürüme süreleri |
| `stops.csv` | 120 | evet | sentetik aday duraklar |
| `matrix.json` | 121 × 121 | evet | süre/mesafe matrisi (K-06) |
| `history.csv` | 870 × 66 = 57.420 | evet (yalnız `date < D` satırları, tahmin için) | geçmiş günlük talep |
| `reservations.csv` | ≈ 580 | evet | servis günü için kesimden önceki bildirimler |
| `day_truth.csv` | 870 | **hayır** | servis gününün gerçekleşeni (yalnız demo simülasyonu) |
| `employee_truth.csv` | 870 | **hayır** | üreticinin gizli çalışan özellikleri (değerlendirme/denetim) |
| `manifest.json` | — | hayır | tohum, parametre özeti, kalibrasyon, dosya hash'leri |

### config.json

`servisnet.demand.build_input.StaticConfig.from_dict` ile okunur; alanların şeması `src/servisnet/contract.py`.

| Alan | Değer | Etiket | Kaynak |
|---|---|---|---|
| `instance_id` | `sentetik-2026-12-08` | SENTETIK | |
| `service_date` | 2026-12-08 (Salı) | SENTETIK | toy3 ile aynı demo günü |
| `knowledge_cutoff` | 2026-12-07T20:00:00+03:00 | VARSAYIM | K-07 (kesim D−1 20:00; saat belgede yok) |
| `scenario` | `S1_sirket_ici` | — | K-09 |
| `data_label` | `SENTETIK` | — | |
| `params` | kapasite 0,90; yolculuk oranı 1,5; T−90; yürüme ≤ 10; bekleme 0; emniyet payı 0; λ = 0 | GOZLEM / VARSAYIM | R 6.4; K-03, K-05 |
| `destination` | `M`, Maslak, 41,1086 / 29,0207 | VARSAYIM | koordinat elle girildi, YAKLAŞIK |
| `companies` | S1 (Ş1), S2 (Ş2); `shift_start_min` = 510 (08:30); `pool_partners` = [] | GOZLEM | R 5 tablo; K-09 |
| `vehicle_types` | `midi27_S1` 27 koltuk 120.000/22 TL/gün; `midi27_S2` 27 koltuk 125.000/22; `bus45_S2` 45 koltuk 165.000/22; hepsi 50,48 TL/km; CO₂ midi 0,54, otobüs 1,25 kg/km | GOZLEM (ücret), GEÇİCİ (km bedeli, K-04, EM-GİRDİ), VARSAYIM (CO₂, R 5.f) | R 5 tablo, 5.d, 5.f, 6.4 |
| `fleet` | Ş1: `S1-V01..V12` midi; Ş2: `S2-V01..V16` midi + `S2-B01..B04` otobüs | GOZLEM | R 5 tablo (form soru 3): mevcut filo, üst sınır |
| `notes` | sentetik etiketi, matris kaynağı, geçici değerler | — | |

### employees.csv

| Alan | Tip | Birim | Açıklama | Etiket | Kaynak |
|---|---|---|---|---|---|
| `employee_id` | str | — | `E1-001..E1-350` (Ş1), `E2-001..E2-520` (Ş2) | SENTETIK | R 7.1, 7.4 |
| `company_id` | str | — | `S1` / `S2` | GOZLEM (sayılar) | R 7.1: 350 + 520 |
| `home_district` | str | — | ikamet ilçesi; `districts.csv` paylarıyla çekilir | SENTETIK (paylar GOZLEM/VARSAYIM) | anket soru 1, R 6.6 |
| `work_pattern` | str | — | Ş1: `hibrit_3gun`; Ş2: `tam_ofis` / `hibrit_3_4` / `hibrit_1_2` | SENTETIK (Ş1 dağılımı GOZLEM, Ş2 dağılımı VARSAYIM) | R 5 tablo, 5.c, 6.6 |
| `flex_class` | str | — | `sabit` / `esnek30` / `tam_esnek` (%54 / %39 / %7) → varış penceresi [T−30,T] / [T−30,T+30] / [T−60,T+60] | SENTETIK (dağılım GOZLEM) | anket soru 4, R 6.4 |
| `shift_start_min` | int | dk (00:00'dan) | 510 = 08:30 | GOZLEM | R 5 tablo |
| `shift_end_min` | int | dk | 1050 = 17:30 (sabah planında kullanılmaz) | GOZLEM | R 5 tablo |

### origins.csv

| Alan | Tip | Birim | Açıklama | Etiket | Kaynak |
|---|---|---|---|---|---|
| `employee_id` | str | — | | SENTETIK | |
| `stop_id` | str | — | aday durak (`stops.csv`) | SENTETIK | |
| `walk_min` | float (1 ondalık) | dk | başlangıç noktasından durağa yürüme, U(1, 10) | VARSAYIM | R 7.4 (mahalle düzeyi konum), R 6.4 kısıt 7 (≤ 10 dk) |
| `is_default` | bool | — | çalışan başına tam bir `True`: ikamet ilçesindeki rastgele bir durak | SENTETIK | R 7.3 adım 1 |

Başlangıç noktası sayısı 1 / 2 / 3 olasılığı %62 / %27 / %11 (anket soru 2, GOZLEM; "3 ve üzeri" = 3, VARSAYIM).
Ek noktalar ikamet ilçesinden **farklı** bir ilçeden (paylarla) seçilen rastgele duraktır (VARSAYIM).

### stops.csv

| Alan | Tip | Birim | Açıklama | Etiket | Kaynak |
|---|---|---|---|---|---|
| `stop_id` | str | — | `D001..D120` | SENTETIK | |
| `label` | str | — | "<ilçe> sentetik durak k" — gerçek durak/adres değil | SENTETIK | R 7.4 |
| `lat`, `lon` | float | derece (WGS84) | ilçe merkezinin 3 km çevresinde düzgün rastgele nokta; ilçenin yakasında ve Marmara kıyısının kuzeyinde kalacak şekilde reddetmeli örnekleme (kaba çizgiler: `geo/matrix.py`) | SENTETIK | |
| `district` | str | — | ilçe | SENTETIK | |
| `side` | str | — | `Avrupa` / `Anadolu` (ilçenin yakası; `geo.matrix.side_of(lat, lon)` ile tutarlı) | TURETILMIS | |

Durak sayısı 120 (R 7.2: "yaklaşık 100-150 aday durak (varsayım)"), ilçe payına orantılı (en büyük kalan
yöntemi), ilçe başına en az 2 (VARSAYIM). Seed 496'da Beşiktaş 26, Üsküdar 14, Şişli 11, Sarıyer 11 … durak.

### matrix.json (K-06)

`contract.Matrix`: `nodes` (önce `M`, sonra `stops.csv` sırası), `source`, `time_min[i][j]`, `dist_km[i][j]`.

| Büyüklük | Formül | Etiket |
|---|---|---|
| `dist_km` | haversine(i, j) × 1,35 (3 ondalık) | VARSAYIM (K-06) |
| `time_min` | dist_km / 22 km/sa × 60, iki uç farklı yakadaysa +15 dk (2 ondalık) | VARSAYIM (K-06) |
| köşegen | 0 | |
| `source` | `SENTETIK_HAVERSINE_v1 (K-06)` | |

OSRM / yol ağı verisi değildir (R 6.8 OSRM öngörür; internetsiz demo şartı). Matris simetriktir.
Toplu taşıma karşılaştırması için `geo.matrix.transit_estimate_min(walk, road_km, cross)` = yürüme + 10 +
yol km / 20 km/sa × 60 (+10 dk Boğaz) — etiket "TAHMIN (gerçek toplu taşıma verisi değil)". Anket ortalaması
(servis 56 dk, toplu taşıma 76 dk kapıdan kapıya, R 5.c) yalnız karşılaştırma notudur, hesaba girmez.

### history.csv (R 7.2 "Günlük talep")

Bir satır = (iş günü, çalışan). Sıra: tarih, çalışan.

| Alan | Tip | Birim | Açıklama | Etiket | Kaynak |
|---|---|---|---|---|---|
| `date` | str (ISO) | — | 2026-09-04 … 2026-12-07 arası 66 iş günü (Pzt–Cu), 2026-10-29 hariç | SENTETIK | R 7.1 |
| `weekday` | int | — | 0 = Pazartesi … 4 = Cuma | TURETILMIS | |
| `employee_id`, `company_id` | str | — | | SENTETIK | |
| `came_office` | int 0/1 | — | ofise geldi ~ Bernoulli(min(1, p × gün çarpanı)) | SENTETIK | R 6.6, 7.3 adım 2–4 |
| `boarded` | int 0/1 | — | servise bindi; yalnız `came_office = 1` ise Bernoulli(r_şirket) | SENTETIK | R 7.3 adım 5 |
| `origin_stop_id` | str | — | o günün başlangıç durağı: %75 varsayılan, değilse diğer başlangıç noktalarından biri (eşit); yalnız `came_office = 1` satırlarında dolu | SENTETIK (0,75 VARSAYIM) | |
| `pre_notice` | str | — | kesimden (D−1 20:00) önceki son durum: `EVET` / `HAYIR` / `CEVAP_YOK` | SENTETIK | R 7.3 adım 6, K-07 |
| `notice_stop_id` | str | — | `EVET` ise bildirilen durak (= `origin_stop_id`), değilse boş | SENTETIK | |

Bildirim kuralı:
- bindiyse: `EVET` olasılığı 0,71, değilse `CEVAP_YOK` (VARSAYIM: anket soru 20 "zorunlu rezervasyonla
  kullanırım" 4–5 puan %71 bir **tutum** ölçüsüdür, davranış verisi değildir).
- binmediyse (ofise gelmedi ya da başka yolla geldi): `HAYIR` olasılığı bildirim tipine göre her zaman 1,0 /
  bazen 0,5 (VARSAYIM) / hiç 0,0; değilse `CEVAP_YOK`. Bildirim tipi payları %56 / %12 / %33 (anket soru 8,
  servis kullanan 43 kişi; toplam 101 olduğu için /101 normalize).

### reservations.csv (servis günü 2026-12-08)

`build_input.resolve_status` biçimi. Servis günü için geçmişle **aynı süreçten** ayrı bir tohum akışıyla çekilir;
yalnız `EVET` ve `HAYIR` satır olarak yazılır (`CEVAP_YOK` = kayıt yok).

| Alan | Tip | Açıklama | Etiket |
|---|---|---|---|
| `employee_id` | str | | SENTETIK |
| `service_date` | str | 2026-12-08 | |
| `status` | str | `EVET` / `HAYIR` | SENTETIK |
| `stop_id` | str | `EVET` ise o günün başlangıç durağı, `HAYIR` ise boş | SENTETIK |
| `updated_at` | str (ISO, +03:00) | D−1 günü 08:00–19:59 arasında rastgele dakika (kesimden önce) | VARSAYIM |

Kesimden sonra gelen kayıt üretilmez (kova kuralını toy3 ve `tests/test_demand_toy.py` gösterir).

### day_truth.csv (planlamaya GİRMEZ)

Servis gününün gerçekleşeni; rezervasyonlarla aynı çekilişten gelir (EVET verenler biner ve bildirdiği durakta olur).
Alanlar: `employee_id`, `came_office`, `boarded`, `origin_stop_id` (anlamları `history.csv` ile aynı).
Kullanan: `servisnet.sim.realize` (demo simülasyonu). Planlama ya da tahmin bu dosyayı okumamalıdır.

### employee_truth.csv (planlamaya GİRMEZ)

Üreticinin gizli özellikleri — gerçek bir şirket bunları bilmez; tahmin modeli kullanmaz.

| Alan | Açıklama | Etiket |
|---|---|---|
| `p_office` | ofise gelme olasılığı (çalışma düzeninden) | GOZLEM (Ş1) / VARSAYIM (Ş2 dağılımı) |
| `notice_type` | `her_zaman` / `bazen` / `hic` | SENTETIK (paylar GOZLEM) |
| `n_origins` | başlangıç noktası sayısı | SENTETIK |

### manifest.json

`seed`, `n_days`, `scale`, tarihler, `calibration` (şirket başına hedef, E[günlük ofise gelen], r), matris
sabitleri, `params` (değer + etiket), referans dosya ve çıktı dosya SHA-256'ları, numpy/pandas sürümü.
Zaman damgası içermez (belirlenimcilik).

## Referans dosyalar (`src/servisnet/data/reference/`)

### districts.csv

| Alan | Açıklama | Etiket |
|---|---|---|
| `district`, `side` | 18 ilçe ve yakası | GOZLEM (8 ilçe), VARSAYIM (10 ilçe adı) |
| `share_raw_pct` | belgedeki ya da varsayılan yüzde | GOZLEM / VARSAYIM |
| `share` | `share_raw_pct` / 98 (normalize) | TURETILMIS |
| `lat`, `lon` | ilçe merkezi, elle girildi, YAKLAŞIK | VARSAYIM |
| `coord_source`, `share_source` | kaynak notu | |

Belgedeki paylar (anket soru 1, R 6.6): Beşiktaş %21, Üsküdar %11, Şişli %9, Sarıyer %9, Gaziosmanpaşa %7,
Ümraniye %5, Kâğıthane %5, Sancaktepe %5 (toplam %72). "Diğer 10 ilçe ve İstanbul dışı %27" belgede
adlandırılmamıştır → VARSAYIM: Avrupa'da Beyoğlu, Eyüpsultan, Bakırköy, Başakşehir (her biri %2,75, toplam %11),
Anadolu'da Kadıköy, Ataşehir, Maltepe, Kartal, Beykoz, Çekmeköy (her biri %2,5, toplam %15). Böylece yaka
payları ankettekiyle aynıdır (Avrupa %62, Anadolu %36). İstanbul dışındaki 1 kişi çıkarıldı; toplam %98 → normalize.

### day_multipliers.csv (K-15)

`weekday`, `weekday_name`, `multiplier`, `source`. Pzt 0,92, Sa 1,06, Ça 1,06, Pe 1,04, Cu 0,92 (ortalama 1).
**VARSAYIM**: İBB M2 istasyon verisi [34] repoda yok. Gerçek veri gelirse yalnız bu dosya değiştirilir.

### generator_params.json

Her parametre `{value, label, source}`. Özet:

| Parametre | Değer | Etiket | Kaynak |
|---|---|---|---|
| `n_employees` | Ş1 350, Ş2 520 | GOZLEM | R 7.1 |
| `n_days` | 66 | SENTETIK | R 7.1 |
| `holidays` | 2026-10-29 | VARSAYIM | resmî tatil; 28 Ekim yarım gün normal sayıldı |
| `n_stops_total`, `min_stops_per_district`, `stop_radius_km` | 120, 2, 3 km | VARSAYIM | R 7.2 (100–150) |
| `origins_count_dist` | %62 / %27 / %11 | GOZLEM | anket soru 2 |
| `walk_min_range` | U(1, 10) dk | VARSAYIM | R 7.4, 6.4 kısıt 7 |
| `work_pattern_S1` | herkes p = 0,60 | GOZLEM | R 5 tablo, 6.6 |
| `work_pattern_S2` | tam ofis %21 p = 1,0; hibrit 3–4 %41 p = 0,70; hibrit 1–2 %38 p = 0,30 | VARSAYIM (anket Ş2'ye uygulandı; EM-GİRDİ) | R 5.c, 6.6 |
| `flex_dist` | %54 / %39 / %7 (iki şirkete de) | GOZLEM | anket soru 4 |
| `notice_type_pct` | 56 / 12 / 33 | GOZLEM | anket soru 8 |
| `p_hayir_given_not_boarded` | 1,0 / 0,5 / 0,0 | VARSAYIM | |
| `p_evet_given_boarded` | 0,71 | VARSAYIM | anket soru 20'den (tutum) |
| `p_default_stop` | 0,75 | VARSAYIM | |
| `board_target_per_day` | Ş1 184, Ş2 260 | GOZLEM | form soru 5 ("düzenli ölçülmüyor, yaklaşık") |
| `reservation_time`, `cutoff` | D−1 08:00–19:59; D−1 20:00 | VARSAYIM | K-07 |

## Üretim adımları (R 7.3 ile eşleme)

1. Duraklar: ilçe payına orantılı 120 sentetik durak (R 7.2).
2. Çalışan tablosu (R 7.3 adım 1): ilçe, çalışma düzeni, esneklik, başlangıç noktaları, bildirim tipi.
3. Ofise gelme (adım 2–4): p × gün çarpanı (en fazla 1), her gün ve her çalışan için bağımsız Bernoulli.
4. Servis kullanımı (adım 5): r_şirket = hedef / E[günlük ofise gelen]; beklenti üretilen çalışan tablosu ve bu
   takvimin hafta günleri üzerinden **analitik** hesaplanır (seed 496: Ş1 r = 0,879, Ş2 r = 0,839; R 6.6 Ş1 için ≈ %88 der).
5. Bildirim (adım 6): yukarıdaki kural. Olaylar ayrıdır: ofise gelme, binme, bildirim ayrı sütunlardır.
6. Servis günü: aynı süreç ayrı tohum akışıyla → `reservations.csv` + `day_truth.csv`.

Kalibrasyon sonuçları: `results/calibration.md`. Tahmin değerlendirmesi: `results/forecast_eval.md`.

## Bilinen çelişkiler ve sınırlılıklar

1. **Mesai esnekliği (Ş1, Ş2).** Anket dağılımı (%54 sabit / %39 ±30 / %7 tam esnek) iki şirkete de uygulandı
   (R 7.3 adım 1). Oysa Ş1 formu "08:30–17:30 ±30 dk" (herkes ±30 esnek), Ş2 formu "sabit 08:30–17:30" der (R 5 tablo).
   Şirket formu esas alınırsa Ş1'de herkes `esnek30`, Ş2'de herkes `sabit` olmalıdır — EM ekibinin kararı gerekir.
2. **Ş2 çalışma düzeni.** Ş2 "operasyon tam ofis, merkez birimleri hibrit" der ama oranı vermez. Anket dağılımı
   uygulandı (VARSAYIM, EM-GİRDİ). Bu dağılımın beklenen ofise gelme olasılığı ≈ 0,61; Ş2 formu ofis doluluğunu %70
   verir. Günlük binen sayısı yine 260'a kalibre edildiği için çelişki r oranına yansır (0,839).
3. **"Bazen" bildirim olasılığı** 0,5 alındı (belgede yok). Soru 8 yüzdelerinin toplamı 101 (yuvarlama) → normalize.
4. **Gün etkisi verisi yok** (K-15): İBB M2 [34] verisi repoda yok; `day_multipliers.csv` VARSAYIM desenidir.
   R 6.6'nın 1,2 en yoğun gün oranı bu veriyle doğrulanamaz (`results/calibration.md` §3).
5. **EVET kesin biniştir.** Sentetik veride rezervasyon yapan herkes biner ve bildirdiği duraktan biner; kesimden
   sonra değişiklik ve gelmeme üretilmez (VARSAYIM). Tahmin hatası bu yüzden yalnız `CEVAP_YOK` kovasından gelir.
6. **0,71 tutumdan davranışa** taşındı (anket soru 20). Soru 13'te önceden bildirim özelliği sınırlı ilgi görmüştür
   (I24, R10; R 5.c).
7. **Konumlar yaklaşık.** İlçe merkezleri, Boğaz orta hattı ve Marmara kıyısı elle girilmiş kaba değerlerdir;
   duraklar gerçek durak değildir. Haliç ve küçük koylar dikkate alınmaz.
8. **Uzak duraklar ve T−90 kuralı.** K-06 matrisiyle Kartal, Maltepe ve Sancaktepe duraklarının bir kısmında
   durak→Maslak süresi 90 dakikayı aşar. R 6.4'e göre alış ≥ T−90 ve sabit sınıfta varış ≤ T olduğundan bu
   çalışanların grupları tek başına bile karşılanamaz (seed 496: 48 çalışan; `results/calibration.md` §6).
9. **Anket temsil sınırı.** Anket kolayda örneklemedir (n = 56, R 5.c); paylar Maslak çalışanlarını temsil etmeyebilir.
   Kalibrasyon hedefleri (184, 260) şirket formunda "düzenli ölçülmüyor, günde yaklaşık" diye verilmiştir.
10. **Yalnız sabah.** Dönüş seferleri modellenmez (K-10); `shift_end_min` bilgi amaçlıdır.
