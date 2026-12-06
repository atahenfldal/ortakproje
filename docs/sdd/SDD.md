# ServisNet — Yazılım Tasarım Tanımı (SDD)

IEEE Std 1016-2009 görünüm yapısına göre. Bu belge **gerçekleştirilmiş** tasarımı anlatır: her bileşen için
kaynak dosya ve onu doğrulayan test adı verilir. Gereksinim–test izlenebilirliği `docs/sdd/izlenebilirlik.md`
dosyasındadır ve `python scripts/trace.py` ile pytest koşusundan yeniden üretilir.

| Alan | Değer |
|---|---|
| Proje | IND 496 Grup 6 — ServisNet, bilgisayar mühendisliği kısmı (ara rapor maddeleri 6–9) |
| Sürüm | sözleşme v0.1 (`contract.SCHEMA_VERSION`), paket 0.1.0 |
| Kapsam dışı | mağazaya çıkan yerel mobil uygulama (demoda telefon görünümlü web istemcisi var, K-25), kimlik doğrulama, gerçek push/SMS, gerçek GPS, ödeme, akşam dönüşleri (K-10), garaj boş gidişi (K-14) |
| Kaynak belgeler | `docs/kaynak/ara_rapor_revize_grup6.pdf` (R), `docs/kaynak/ara_sunum_revize_grup6.pptx` (S) |
| Karar günlüğü | `docs/KARARLAR.md` (K-xx); veri sözleşmesi `docs/SOZLESME.md` |

## 1. Giriş

### 1.1 Amaç
Maslak pilotunda iki şirketin (Ş1: 350 kayıtlı, Ş2: 520 kayıtlı çalışan; R 5 tablo) sabah servislerini,
çalışanların bir gün önceki bildirimine ve geçmiş verisinden yapılan tahmine göre her gün yeniden planlayan
sistemin tasarımı. Sistem internet bağlantısı ve API anahtarı olmadan, tek bilgisayarda kurulup çalışır.

### 1.2 Kapsam
Girdi: çalışan–durak eşlemesi, rezervasyon olayları, geçmiş biniş kaydı, durak–Maslak süre/mesafe matrisi,
filo ve maliyet parametreleri. Çıktı: araç rotaları, çalışan başına durak/alış saati/tahmini varış, şirket
göstergeleri, servis firmasına manifest, senaryo ve duyarlılık tabloları.

### 1.3 Sistem bağlamı
```
 çalışan ekranı (Streamlit)        şirket paneli (Streamlit)        servis firması
      │ bildirim (EVET/HAYIR)            ▲ doluluk, araç, TL, CO₂          ▲ manifest.csv
      ▼                                 │                                  │
 reservations.csv ──► talep kurucu ──► PlanningInput ──► çözücü ──► PlanOutput ──► doğrulayıcı
                         ▲ p̂ (tahmin)                                   │            │
 history.csv ──► tahmin ─┘                                              ▼            ▼
                                                                runs/<veri>/<gün>/plan.json, validation.json
 simülasyon (günün gerçekleşmesi) ──► history'ye ekleme ──► ertesi günün p̂'si (geri besleme)
```
Dış sistem bağlantısı yoktur. OSRM, İBB açık verisi ve harita karoları kullanılmaz (K-06, K-15, K-16);
yerine etiketli yerel sentetik veri vardır. Çalışan tarafında iki istemci vardır: telefon görünümlü **mobil istemci**
(`python -m servisnet mobile`, yerel API üzerinden; 5.6) ve Streamlit çalışan ekranı. İkisi de aynı koşu klasörünü
okur ve kesim öncesi değişikliği aynı yoldan (onarım + bildirim, K-24) işler.

## 2. Kaynaklar
- IEEE Std 1016-2009, *Software Design Descriptions*.
- Ara rapor (R) bölüm 3, 4, 5.f, 5.h–i, 6, 7; ara sunum (S) slayt 20–30.
- OR-Tools 9.x (`pywraplp`, SCIP arka ucu) belgeleri.

## 3. Sözlük
| Terim | Anlam |
|---|---|
| T | şirketin mesai başlangıcı (dk, 08:30 = 510) |
| Pencere | varış aralığı: sabit [T−30, T], esnek30 [T−30, T+30], tam_esnek [T−60, T+60] (R 6.4) |
| Grup | aynı durak + şirket + pencere sınıfındaki talep; `G-<durak>-<şirket>-<esneklik>` |
| Parça (chunk) | kapasiteyi aşan grubun araç kapasitesine göre bölünmüş ziyareti |
| p̂ | yanıt vermeyen çalışanın binme olasılığı tahmini (K-08) |
| Kesim | planın bilgi kesimi, D−1 20:00 (K-07) |
| Etkin kapasite | ⌊0,90 × koltuk⌋ (27→24, 45→40) |
| dᵢ | durak i'den Maslak'a matris süresi (K-02) |

## 4. Paydaşlar ve tasarım kaygıları
| Paydaş | Kaygı | Karşılayan görünüm |
|---|---|---|
| Çalışan | durağım, alış saatim, varışım; binmeyeceğimi bildirmek | 5.6 arayüz, 5.7 etkileşim |
| Şirket İK / yönetim | doluluk, araç sayısı, maliyet, CO₂ — aynı plandan | 5.6, 5.4 bilgi |
| Servis firması | araç başına durak sırası ve kişi sayısı (kişisel veri olmadan) | 5.6 manifest |
| Jüri / değerlendirici | sonuçların yeniden üretilebilmesi, iddiaların kanıtı, çözüm durumunun dürüst gösterimi | 5.9 algoritma, 6 gerekçe, 7 izlenebilirlik |
| Geliştiriciler (A, B) | ortak sözleşme, bağımsız test, dosya sahipliği | 5.2 bileşim, 5.3 bağımlılık |
| KVKK | ad ve adres yok; manifestte kimlik yok | 5.4 bilgi |

## 5. Tasarım görünümleri

### 5.1 Bağlam görünümü
Bkz. 1.3. Tek kullanıcı rolü demoda "planlayıcı" ile çalışan/şirket ekranları aynı makinede çalışır.
Zaman demoda SİMÜLASYON saatidir (kesimden 1 saat önce, `demo.demo_clock`).

### 5.2 Bileşim görünümü
| Bileşen | Dosya(lar) | Sorumluluk | Doğrulayan testler |
|---|---|---|---|
| Sözleşme | `src/servisnet/contract.py` | tüm veri modelleri, birimler, kurallar (kapasite, pencere, uyumluluk) | `test_contract_toy.py` |
| Veri yükleme | `dataset.py` | veri klasörünü (CSV/JSON) okur | `test_demand_toy.py` |
| Talep kurucu | `demand/build_input.py` | rezervasyon son durumu + p̂ → `PlanningInput` | `test_demand_toy.py` |
| Coğrafya | `geo/matrix.py` | sentetik süre/mesafe matrisi, toplu taşıma süre tahmini | `test_generate.py` |
| Sentetik veri | `data/generate.py`, `data/reference/*` | 870 çalışan × 66 iş günü, sabit seed | `test_generate.py` |
| Tahmin | `forecast/` | M0 ve karşılaştırma yöntemleri, ileri tarihli değerlendirme | `test_forecast.py` |
| Değerlendirici | `routing/evaluate.py` | ziyaret dizisinden çizelge, km, maliyet, plan nesnesi | `test_routing_toy.py` |
| Tam sayım | `routing/exact_small.py` | ≤ 8 parçada kanıtlı optimum | `test_routing_toy.py` |
| Clarke–Wright + yerel arama | `routing/cw.py`, `routing/local_search.py` | tam ölçek sezgisel | `test_routing_cw.py` |
| MILP | `routing/milp.py` | R 6.4 modeli, OR-Tools SCIP, alt sınır ve gap | `test_routing_milp.py` |
| Küme bölme | `routing/set_partition.py` | rota sayımı + küme bölme; alt örneklerde kesin optimum (K-26) | `test_routing_setpart.py` |
| Çözücü seçici | `routing/solve.py` | `auto`/`exact_small`/`cw`/`tabu`/`setpart`/`milp` | `test_routing_*.py` |
| Doğrulayıcı | `validate/checker.py` | çözücüden bağımsız kısıt denetimi | `test_validator_cases.py` |
| Günlük akış | `pipeline.py` | koşu klasörü, tek `plan.json` | `test_pipeline.py`, `test_integration_toy.py` |
| Rapor | `report/manifest.py`, `report/metrics.py` | manifest, şirket göstergeleri | `test_pipeline.py` |
| Simülasyon | `sim/position.py`, `sim/realize.py` | araç konumu, günün gerçekleşmesi, geri besleme | `test_pipeline.py` |
| Demo durumu | `demo.py` | demo saati, rezervasyon değişikliği, çalışan görünümü | `test_pipeline.py`, `test_app.py`, `test_mobile.py` |
| Kesim öncesi onarım | `routing/repair.py` | rezervasyon değişikliğinde önceki planı koruyarak yalnız değişen grupları güncelleme (K-24) | `test_repair.py` |
| Bildirim | `notify.py` | eski/yeni plan farkından çalışan başına değişiklik bildirimi (`notifications.jsonl`) | `test_repair.py`, `test_mobile.py` |
| Mobil API | `mobile/server.py` | yerel HTTP sunucusu (standart kütüphane): JSON API + statik istemci, arka planda yeniden planlama kuyruğu | `test_mobile.py` |
| Mobil istemci | `app/mobile/` (`index.html`, `app.js`, `style.css`, `ikili.html`) | telefon görünümlü çalışan uygulaması; dış kaynak yüklemez | `test_mobile.py` |
| Arayüz | `app/Home.py`, `app/pages/1_Calisan.py`, `app/pages/2_Sirket_Paneli.py` | Streamlit ekranları | `test_app.py` |
| Senaryolar | `scenarios/baseline_fixed.py`, `scenarios/run.py`, `scenarios/stability.py` | S0/S1/S2, λ, MILP–sezgisel, plan kararlılığı deneyleri | `results/*.md` |
| Komut satırı | `__main__.py` | `python -m servisnet …` | README komutları |

### 5.3 Bağımlılık görünümü
```
contract ◄── dataset ◄── demand ◄── pipeline ◄── app
   ▲            ▲                      │  ▲
   │            └── geo ◄── data       │  └── demo, report, sim
   ├── routing (evaluate ◄ exact_small, cw/local_search, milp ◄ solve)
   ├── validate   (routing'i İMPORT ETMEZ — K-11, `test_independence`)
   └── forecast ◄── pipeline, sim, scenarios
```
Kural: `validate/` yalnız `contract` ve standart kütüphaneyi kullanır; kısıtları sözleşme belgesinden
bağımsız olarak yeniden hesaplar. Böylece çözücüdeki bir hata doğrulayıcıya taşınmaz. `mobile/` yalnız `pipeline`,
`demo`, `notify`, `sim` ve (demo çifti seçiminde) `routing.repair` kullanır; istemci (`app/mobile/`) yalnız
`/api/...` uçlarını çağırır, Python koduna bağımlı değildir.

### 5.4 Bilgi görünümü
Sözleşme ayrıntısı `docs/SOZLESME.md`'de, veri alanlarının GÖZLEM/SENTETİK/VARSAYIM etiketleri
`docs/VERI_SOZLUGU.md`'dedir. Kalıcı dosyalar:

| Dosya | İçerik | Üreten | Okuyan |
|---|---|---|---|
| `<veri>/config.json` | şirketler, araç tipleri, filo, parametreler, servis günü, kesim | üretici / elle | `dataset` |
| `<veri>/employees.csv` | `employee_id, company_id, flex_class, shift_start_min` (ad/adres yok) | üretici | talep, simülasyon |
| `<veri>/origins.csv` | çalışan başına aday duraklar, yürüme dk, varsayılan | üretici | talep |
| `<veri>/stops.csv`, `matrix.json`/`travel.csv` | durak koordinatı (sentetik), süre/mesafe | `geo` | çözücüler, doğrulayıcı |
| `<veri>/history.csv` | gün × çalışan: ofise geldi, bindi, ön bildirim, bildirim durağı | üretici, geri besleme | tahmin |
| `<veri>/reservations.csv` | servis günü için bildirim olayları (zaman damgalı) | üretici, çalışan ekranı | talep |
| `runs/<veri>/<gün>/planning_input.json` | o koşunun girdisi | `pipeline` | doğrulayıcı, ekranlar |
| `runs/<veri>/<gün>/plan.json` | **tek** plan; ekranların hepsi bunu okur | `pipeline` | çalışan ekranı, panel, manifest |
| `runs/<veri>/<gün>/validation.json` | doğrulayıcı raporu | `pipeline` | panel |
| `runs/<veri>/<gün>/manifest.csv` | araç × durak sırası, alış, kişi sayısı (kimlik yok) | `report.manifest` | servis firması |
| `runs/<veri>/<gün>/notifications.jsonl` | değişiklik bildirimleri: çalışan no, tür, metin, eski/yeni alış–araç–durak | `notify` (onarımlı koşu) | mobil istemci |

Talep kuralı (K-07): her çalışanın kesimden önceki **son** durumu tek kovaya düşer — EVET → seçtiği durakta 1
kesin koltuk; HAYIR → 0; yanıt yok → varsayılan durağında p̂. Bir çalışan iki kovada olamaz (sözleşme
doğrulaması). Grup koltuğu = kesin + ⌈Σp̂⌉. Böylece kesin rezervasyon ile tahmin aynı kişiyi iki kez saymaz.

### 5.5 Mantıksal görünüm (ana tipler)
`PlanningInput` → çözücü → `PlanOutput{routes[Route{visits[Visit]}], assignments[Assignment], unserved[Unserved], totals}`.
`Route` açıktır: ilk alıştan başlar, `M`'de biter; depoya dönüş satırı yoktur. Çözüm durumu `OPTIMAL` yalnız
kanıt (tam sayım ya da MILP'in kapattığı alt sınır) varsa; sezgisel her zaman `FEASIBLE`.

### 5.6 Arayüz görünümü
**Komut satırı** (`python -m servisnet`): `demo-toy`, `generate`, `plan --data … --method …`,
`experiment {forecast,scenarios,lambda,milp,milp-long,milp-exact,heuristics,stability,all}`, `validate <girdi> <plan>`, `app`,
`mobile [--data toy3|sentetik] [--port 8600] [--fresh] [--host localhost]`.

**Çalışan ekranı** (`app/pages/1_Calisan.py`): çalışan kimliği seçilir (ad yok); yarın için
bineceğim/binmeyeceğim/yanıt yok ve durak seçilir; "Kaydet ve planı güncelle" rezervasyonu
`reservations.csv`'ye ekler ve önceki planı onarır (K-24; giriş sayfasındaki "Planı yeniden çalıştır" tam çözümdür). Plan satırı: durak, alış saati, Maslak'a varış (ETA),
dayanak (KESİN rezervasyon / TAHMİNİ koltuk). Toplu taşıma süresi TAHMİN etiketlidir; araç konumu
SİMÜLASYON etiketli kaydırıcıyla gösterilir.

**Şirket paneli** (`app/pages/2_Sirket_Paneli.py`): şirket başına araç, koltuk, yolcu, doluluk, km, TL/gün,
CO₂, kişi başı TL, karşılanamayan koltuk; doğrulayıcı sonucu; rota tablosu ve çizimi; manifest indirme;
"Günü simüle et" (gerçekleşen biniş ve p̂ geri beslemesi); `results/scenarios.md` varsa senaryo tablosu.

**Mobil çalışan uygulaması** (`python -m servisnet mobile` → `http://localhost:8600`; iki telefon yan yana:
`/ikili`). Telefon görünümlü web istemcisi (K-25): geniş ekranda telefon çerçevesi içinde, telefonda tam ekran açılır;
PWA manifest ile ana ekrana eklenebilir. Ekranlar: giriş (çalışan numarası; şifre yok, demo), **Yarın** (bilet görünümlü
plan kartı: alış saati, durak ve yürüme → Maslak'a varış, aradaki yolculuk süresi; araç; "Kesin rezervasyon" / "Tahmini
koltuk" rozeti; araç doluluğu (planlı / kullanılabilir koltuk) ve yolculuğun 1,5·dᵢ sınırına göre çubukları; kesime kalan
süre, bineceğim/binmeyeceğim ve durak seçimi; servis–toplu taşıma karşılaştırması; plan doğrulama satırı), **Aracım**
(araç özeti, durak koordinatlarıyla SVG güzergâh şeması, SİMÜLASYON konumu ve oynatıcı, durak listesi), **Bildirimler**
(yalnız değişiklikte; okunmamış rozeti ve anlık bildirim balonu), **Profil** (mesai, esneklik, pencere, kayıtlı duraklar,
plan bilgisi, veri/gizlilik notu). Durum çubuğundaki **DEMO** düğmesi ve ⓘ simgeleri bir bilgi paneli açar: demo saati,
veri türü (TOY/SENTETİK), konum ve bildirim simülasyonu, toplu taşıma formülü ve etiketlerin anlamı burada toplanır.
Durak adları ekranda sadeleştirilir ("Toy durak B (sentetik)" → "Durak B", "Beşiktaş sentetik durak 1" → "Beşiktaş ·
Durak 1"; `mobile.server.display_label`); veri türü durak adında tekrarlanmaz, giriş ekranında, profilde ve bilgi
panelinde gösterilir. Kaynak veri ve plan dosyası değişmez.
API (JSON, yalnız aynı kaynak; CSP dış bağlantıyı yasaklar):

| Uç | İş |
|---|---|
| `GET /api/meta` | veri etiketi, servis günü, kesim, demo saati, plan özeti (yöntem, durum, doğrulayıcı), yeniden planlama durumu |
| `GET /api/me?eid=` | çalışan görünümü (`demo.employee_view`) + araç güzergâhı ve karşılaştırma |
| `POST /api/reservation` | `{employee_id, status, stop_id}`; doğrulanır, kuyruğa alınır, arka planda onarımlı yeniden planlama (202) |
| `GET /api/notifications?eid=` | çalışanın bildirimleri, en yeni önce |
| `GET /api/position?eid=&t=` | `sim.position.vehicle_position` (SİMÜLASYON) |
| `GET /api/demo-pair` | iki telefon gösterimi için aynı araçtan çift (iptal onarımla bellekte denenir) |

**Etiketler**: KESİN, TAHMİN, HESAPLANAN, SİMÜLASYON, SENTETİK/TOY — Streamlit ekranlarında renkli etiketle; telefonda yumuşak rozetle ve bilgi panelindeki açıklamayla (anlam aynı).

### 5.7 Etkileşim görünümü (demo akışı)
1. Çalışan E1-006 "binmeyeceğim" der → `demo.set_reservation` olayı demo saatinde (kesimden önce) ekler.
2. `pipeline.run_day` → `build_planning_input` B durağının talebini düşürür → çözücü → doğrulayıcı → yeni `plan.json`.
3. Çalışan ekranı yeni durak/alış/ETA'yı, panel yeni araç/km/TL/CO₂'yi **aynı** `plan.json`'dan okur.
4. Panelde "Günü simüle et": kim bindi (EVET → biner, HAYIR → binmez, yanıtsız → sentetik gerçek ya da p̂ çekilişi),
   araç başına binen/koltuk; gün geçmişe eklenir ve ertesi iş gününün p̂'si önce/sonra gösterilir.
toy3 için bu akış `tests/test_pipeline.py::test_reservation_change_updates_plan` ve `tests/test_app.py` ile sınanır.

Mobil akış (`/ikili`, iki telefon): sol telefonda E1-007 "Binmeyeceğim" → `POST /api/reservation` → arka planda
`run_day(method="repair", notify_triggers=[E1-007])` → yalnız S1-V01 değişir; sağ telefondaki E1-001 birkaç saniye içinde
"alış 07:58 → 08:00" bildirimini ve yeni planı görür; Ş2'nin aracındaki çalışanlar bildirim almaz
(`tests/test_mobile.py::test_reservation_repairs_plan_and_notifies_only_affected`).

### 5.8 Durum dinamiği
Rezervasyon durumu: (yok) → EVET/HAYIR, kesime kadar istenen kadar değişebilir; kesimden sonraki olay o
günün planına girmez (`test_demand_toy.py::test_cutoff_and_latest_status`). Plan durumu: koşu başına yeni
`plan_id`; ekranlar her zaman koşu klasöründeki son planı okur. Kesimden önceki değişiklik planı onarır (K-24); tam
çözüm kesimde bir kez çalışır. Bildirim: onarımlı koşu, önceki planla farkı `notifications.jsonl`'e yazar; mobil istemci
2 sn'de bir yoklar (teslim SİMÜLASYON).

### 5.9 Algoritma görünümü

#### 5.9.1 Talep kurucu (`demand/build_input.py`, K-07)
1. Her çalışan için kesimden (D−1 20:00) önceki **son** rezervasyon olayı alınır; kesimden sonraki olay yok sayılır.
2. EVET → seçilen duraktaki gruba kesin yolcu; HAYIR → `declined_ids`; olay yok → varsayılan durağındaki gruba p̂ ile.
3. Grup = (durak, şirket, esneklik sınıfı); pencere sınıftan (R 6.4). `planned_seats = |kesin| + ⌈Σp̂⌉`.
4. Sözleşme doğrulaması: bir çalışan en fazla bir kovada; `forecast_expected = Σp̂`.

#### 5.9.2 Tahmin (`forecast/baseline.py`, K-08)
M0: p̂ₑ = (kₑ + α·p_c) / (nₑ + α), α = 5. nₑ: çalışanın D'den önceki CEVAP_YOK günü sayısı, kₑ: bu günlerde bindiği gün
sayısı, p_c: şirketin aynı orandaki ortalaması. Yalnız `date < D` satırları kullanılır (`test_forecast.py` sızıntı testi).
Karşılaştırma yöntemleri: hafta günü (aynı hafta günü, M0'a çekilmiş) ve yalnız rezervasyon. İleri tarihli değerlendirme
(`forecast/evaluate.py`): son 22 iş gününün her biri için yalnız o günden önceki geçmişle p̂, şirket ve durak×şirket
düzeyinde MAE, açık ve boş planlı koltuk → `results/forecast_eval.md`. Yuvarlama kuralının etkisi `results/rounding_compare.md`.

#### 5.9.3 Sentetik veri (`data/generate.py`)
870 çalışan (Ş1 350, Ş2 520) × 66 iş günü, numpy PCG64 tohum 496; aynı tohum bayt bayt aynı dosyaları verir. Olaylar ayrıdır:
ofise geldi ~ Bernoulli(p × gün çarpanı), servise bindi | geldi ~ Bernoulli(r_şirket), ön bildirim bildirim tipine göre.
r_şirket günlük ortalama binen ≈ 184 / 260 olacak biçimde analitik seçilir (`results/calibration.md`). Konut ilçesi
paylaşımı anketten (GÖZLEM), ilçe merkezleri ve durak konumları sentetik (YAKLAŞIK). Her alanın etiketi `docs/VERI_SOZLUGU.md`.

#### 5.9.4 Süre/mesafe matrisi (`geo/matrix.py`, K-06)
Yol km = haversine × 1,35; süre = km / 22 km/sa (+15 dk yaka değişirse). Ortalama doğrudan süre 40,8 dk, yürüme 5,5 dk;
anketteki 56 dk kapıdan kapıya servis süresiyle uyumludur (K-18). Toplu taşıma süresi ayrıca kaba bir TAHMİNDİR.

#### 5.9.5 Çizelge ve değerlendirme (`routing/evaluate.py`, K-02, K-03)
Bir ziyaret dizisi için: varış A = min(araçtaki grupların pencere sonu) − emniyet payı; alışlar geriye doğru
sᵢ = s_{i+1} − t(i, i+1) − bekleme. Bekleme hiçbir kısıtı gevşetmediğinden (pencere üst sınırı ve 1,5 kat kuralı varışın
erken olmasını ister) bu beklemesiz çizelge, dizi uygunsa uygun bir çizelgedir. Denetimler: kapasite ⌊0,9×koltuk⌋, şirket
uyumu, her grubun penceresi, sᵢ ≥ T − 90, A − sᵢ ≤ 1,5·dᵢ. Amaç: Σ (f_k + (c_km + λ·e_k)·km). `split_chunks`: grubun
koltuğu en küçük uyumlu etkin kapasiteyi aşarsa grup parçalara bölünür (R 6.4 kısıt 1).

#### 5.9.6 Tam sayım (`routing/exact_small.py`)
≤ 8 parça: parçaların bütün bölümlemeleri × her bloğun bütün sıralamaları; her bloğun en düşük amaçlı uygun sırası, sonra
kapsamlı araç ataması. Bütün alan tarandığı için sonuç kanıtlı optimumdur (`OPTIMAL`). Tek başına uygun olmayan parça
`TEK_BASINA_UYGUN_ROTA_YOK` ile karşılanamayan listesine yazılır.

#### 5.9.7 Clarke–Wright + yerel arama (`routing/cw.py`, `routing/local_search.py`, K-12, K-17)
1. Her parça kendi açık rotası (parça → M). Tasarruf s(i, j) = f + c·(km(i→M) − km(i→j)); her iki yön aday; birleşim
   `eval_sequence` ile denetlenir; heterojen filoda büyük rotaların büyük araçlara sığması korunur.
2. Yerel arama: 2-opt, relocate, swap, rota boşaltma, 2-opt\*, çıkarma zinciri; kabul: (filo açığı, amaç) kesin azalma.
3. Çok başlangıç: en çok 20 kez (süre sınırı içinde) tasarruf sırası karıştırılmış CW (μ ∈ {0,6…1,4}, gürültü ±%15)
   + yerel arama; en iyi (karşılanamayan koltuk, amaç) tutulur. Arama, araç ataması ve plan kurulumu için sınırın %5'i
   (en çok 3 sn) erken biter; `runtime_s` ≤ süre sınırı.
4. Araç ataması `assign_vehicles`; araç bulunamayan rota parçaları onarılır, kalanı `FILO_YETERSIZ`.
Sonuç her zaman `FEASIBLE` (kanıt yok). Toy ve rastgele küçük örneklerde tam sayımla, 15–25 duraklı örneklerde MILP ile
kıyaslanır (`test_routing_cw.py`, `results/milp_vs_heuristic.md`).

#### 5.9.7a Tabu arama (`routing/tabu.py`, R 6.5; `--method tabu`, yöntem adı `cw+ls+tabu`)
Rapor 6.5 "CW başlangıç, 2-opt ve Tabu Arama veya ALNS" der. Süre sınırının %40'ı 5.9.7'deki çok başlangıca, kalanı
en iyi rota kümesinden başlayan tabu aramaya ayrılır. Her yinelemede rotalar arası relocate ve swap komşuluğundaki en
iyi *tabu olmayan* uygun hamle uygulanır (amaç kötüleşse bile). Tabu özelliği (parça, kaynak rota); süre rastgele
[max(5, n/10), max(10, n/4)] yineleme. Aspirasyon: en iyiyi geçen tabu hamle kabul. Filo açığı artamaz. Değişen
rotalarda rota içi sıra yalnız kesin mesafe azalmasıyla düzeltilir; izinli hamle kalmazsa tabu listesi temizlenir;
max(100, 4n) yineleme iyileşme yoksa en iyiden yeniden başlanır (en çok 5). En iyi çözüm yerel aramayla cilalanır ve
yalnız önceki en iyiden iyiyse tutulur; sonuç CW+LS'den kötü olamaz. Uygunluk yine yalnız `eval_sequence`.
Kıyas: `test_routing_tabu.py`, `results/milp_vs_heuristic.md` (tabu sütunları), `results/heuristics_compare.md`.
Sonuç (K-21): tabu rota km'sini kısaltır, ama eşit sürede çok başlangıca daha az süre kaldığı için araç sayısını CW+LS
kadar düşüremez (40 eşleşmenin 13'ünde +1 araç); şirket içi senaryolarda ortalama %0,1–0,5 daha pahalı, havuz
senaryosunda 10/10 daha ucuz. Önceden konan karar kuralı sağlanmadığından varsayılan yöntem `cw` kaldı.

#### 5.9.8 MILP (`routing/milp.py`, R 6.4)
Değişkenler xᵢⱼₖ (parça→parça/M), yₖ, sᵢ (alış), Aₖ (varış). Amaç günlük TL. Kısıtlar R 6.4 numaralarıyla: her parça tam
bir araç; kapasite; akış; araç sahibi ve şirket uyumu; zaman yayılımı (büyük M parça bazında sıkı); pencere; T−90;
Aₖ − sᵢ ≤ 1,5·dᵢ. Simetri kırma ve optimumu değiştirmeyen geçerli kesmeler (2'li alt tur, klik, araç sayısı alt sınırı).
OR-Tools `pywraplp` + SCIP, göreli gap toleransı 0, süre sınırı. Durum: süre içinde kapanırsa `OPTIMAL`, değilse
`FEASIBLE` + alt sınır + gap; çözüm yoksa `NO_SOLUTION`. İsteğe bağlı CW sıcak başlangıç ipucu (`SetHint`): plan
parçalara eşlenir; aynı durağın ardışık parçaları modeldeki kenar yönüne (artan indis) çevrilir. Eşleme kurulamazsa
ipucu verilmez ve bu `notes`'a yazılır (deney tablosunda "İpucu" sütunu). Çözümden yalnız ziyaret
sırası alınır; zaman ve maliyet `build_plan` ile yeniden hesaplanıp MILP amacıyla karşılaştırılır.
Kanıt kapsamı (`results/milp_vs_heuristic.md`, `results/milp_long.md`): sentetik günden 15/20/25 duraklı 12 alt örneğin
5'i 60 sn'de, 1'i 600 sn'de kapandı. 600 sn'lik SCIP koşusu kalan 6 örnekte alt sınırı yalnız %0,03–5,1 yükseltti. 10 kat süre
sınırı az oynattığı için darboğaz büyük olasılıkla LP gevşemesinin zayıflığıdır (olası nedenler: araç sabit bedeli,
büyük M'li zaman kısıtları; ayrıca sınanmadı). 600 sn'de kapanan örnekte 60 sn'deki
alt sınır optimumun %13,5 altındaydı, CW+LS ise optimumdu; bu, kapanmayan örneklerdeki %17–27'lik üst tahminin büyük
kısmının alt sınırdan gelebileceğini düşündürür ama kanıt değildir. HiGHS ikinci çözücü olarak denendi: OR-Tools 9.15 +
HiGHS 1.12'de `SetHint` süreci çökertti; ipucusuz 600 sn'de 7 örneğin yalnız 1'inde çözüm buldu (onu da kapattı).
Bu tahmin §5.9.8a'daki küme bölme modeliyle sınandı ve doğrulandı: kapanmayan 6 örneğin 5'inde gerçek CW farkı %0,00 / %0,09.

#### 5.9.8a Küme bölme (`routing/set_partition.py`, K-26; `--method setpart`, yöntem adı `setpart_scip`)
1. *Rota sayımı.* Bir rota = parça kümesi + sıra; uygunluk `evaluate.py` ile aynı (K-03 çizelgesi, T−90, 1,5·dᵢ,
   etkin kapasite, şirket uyumu). Uygun bir sıranın ilk ziyareti çıkarılırsa kalan sıra da uygundur; bu yüzden rotalar
   sondan başa eklenerek üretilir. Aynı küme ve aynı ilk parça için (süre, en erken varış sınırı, km) etiketinde baskın
   olan kayıpsız eler; küme başına en kısa km tutulur. Sayımın eksiksizliği kaba kuvvetle test edilir.
2. *Model.* Sütun = (küme, araç sınıfı = tip + sahip), maliyet = sabit + km bedeli. Her parça tam bir sütunda, sınıf başına
   adet sınırı. Tek başına uygun olmayan parça MILP'teki gibi baştan karşılanamayan sayılır.
3. *Kesin çözüm.* LP gevşetmesi sütun üretimiyle bütün sayılmış sütunlar üzerinden (numpy ile tam tarama fiyatlama) çözülür.
   Kök LP araç sayısını kesirli seçtiği için zayıftır (ör. 35.776 TL; optimum 39.836 TL). Çözümler toplam araç sayısı k'ye
   göre ayrıştırılır: her k için Σx = k kısıtlı LP (LB(k)); LB(k) k'de dışbükey olduğundan LB(k) ≥ UB olana dek iki yana
   gidilir. Her açık k'de indirgenmiş maliyeti UB − LB(k)'den büyük sütun atılır, kalanlarla SCIP (gap 0). Örnekte
   LB(6) = 39.833 TL, SCIP'e 1,23 M sütundan 482'si kaldı. GLOP sayısal hata verirse aynı sütunlarla CLP/HiGHS.
4. *Durum.* Bütün açık k'ler kapanırsa `OPTIMAL`; süre sınırında `FEASIBLE` + alt sınır; sayım sınırı (12 M etiket)
   aşılırsa `NO_SOLUTION`. Plan `build_plan` ile yeniden hesaplanır ve doğrulayıcıdan geçer.
Kanıt (`results/milp_exact.md`): 12 alt örneğin 11'inde optimum kanıtlandı (0,1–284 sn); CW+LS 10'unda optimumun kendisi,
birinde %0,09 uzak. Ş1/25 durak/tohum 2'de rota sayımı patladı (27 M etikette 19,5 M küme, eksik) → NO_SOLUTION.

#### 5.9.9 Doğrulayıcı (`validate/checker.py`, K-11)
Girdi ve plan JSON'unu okur, `routing`'i import etmez. Her rota için matristen mesafe, maliyet, CO₂, amaç; her grup için
pencere, T−90, araç içi süre (planın kendi alış/varış saatleriyle), kapasite, şirket ve araç sahibi uyumu, talep dengesi
(planlanan = rotalardaki + karşılanamayan), atama tutarlılığı, toplamlar. 16 ihlal kodu (`docs/SOZLESME.md` §5).
Bekleme içeren tutarlı çizelgeleri de kabul eder; yani çözücünün çizelge kuralına bağımlı değildir.

#### 5.9.10 Sabit sistem tabanı ve senaryolar (`scenarios/`, K-13, K-19)
S0: kayıtlı çalışanların varsayılan durakları Maslak etrafında açıya göre sıralanır, kayıtlı sayısı eşit 12 (Ş1) / 20 (Ş2)
hatta bölünür, hat içinde en uzaktan en yakın komşuyla ilerlenir; Ş2'nin en kalabalık 4 hattı otobüs. Her gün aynı talep
S0, S1 (rapor kuralları), S1 T−150 ve S2 karşılıklı izinli havuz (T−150, karşı-olgusal) ile taşınır; dinamik planlar
doğrulanır; aylık filo = en yüksek günlük araç × aylık ücret. Tasarruf yalnız her gün tüm talebi karşılayan senaryoda.
Süre sınırlı sezgisel tohuma duyarlı olduğundan (K-22) her gün ve senaryo 3 tohumla ayrı ayrı 20 sn çözülür; en az
karşılanamayan koltuk, sonra en düşük amaçlı plan seçilir. Tabloda "Tohum duyarlılığı" bölümü tek tohumla sonucu da verir.

#### 5.9.11 Kesim öncesi onarım ve değişiklik bildirimi (`routing/repair.py`, `notify.py`, K-24)
Kesimden önceki bir rezervasyon değişikliğinde planı baştan çözmek rotaları karıştırır; değişiklikle ilgisi olmayan
çalışanların alış saati ve aracı da değişir, bildirim gürültüye döner. Onarım önceki planın araç–ziyaret dizilerini
korur: (1) talebi azalan grubun koltukları ziyaretlerinden düşülür, koltuğu kalmayan ziyaret çıkar (K-03'te uygunluk
bozulmaz; matris üçgen eşitsizliğine uymazsa rota yeniden değerlendirilir); (2) talebi artan grup önce aynı ziyarete
eklenir (saat değişmez); (3) kalan koltuklar `split_chunks` parça boyunda en ucuz uygun konuma, olmazsa boş araçtan en
ucuz uygun olanla yeni rotaya yerleşir; yerleşemeyen koltuk önceki gerekçesiyle karşılanamayan kalır. Değişmeyen rotalar
ve araç numaraları aynı kalır; plan doğrulayıcıdan geçer; durum `FEASIBLE`. Bildirim, eski ve yeni planın ekranda
görünen değerlerini (durak, alış, araç, varış, kesin/tahmini, koltuk var/yok) karşılaştırır; yalnız kesin rezervasyonu
olana ve değişikliği yapana gider (yanıt vermeyenin tahmini koltuğu garanti değildir).
Ölçüm (`results/plan_stability.md`): sentetik demo gününde rastgele 10 tek değişiklikte (5 iptal, 5 "bineceğim") baştan çözüm (CW+LS 20 sn) kesin rezervasyonu olan 99–287 (ortanca 272) başka çalışanın ekranını ve 26 aracın 6–26'sını değiştirdi; onarımda başka çalışana bildirim 0, değişen araç en çok 1, hepsi 0 ihlal, süre < 0,1 sn. Bu 10 değişiklikte onarımın amacı temel planla aynı kaldı (km değişmedi, değişiklik mevcut ziyaretin koltuğuna yansıdı); durak rotadan çıktığında aynı araçtaki kesin yolcuların saati değişir ve yalnız onlar bildirim alır (toy3: E1-001 07:58 → 08:00, `test_repair.py`). Karşılanamayan koltuğu eşit 5 satırda onarımın amacı tam çözümden ortanca %0,18, en çok %2,82 yüksek; tam çözüm süre sınırlı sezgisel olduğu için bu fark kısmen tohum gürültüsüdür (K-22).

### 5.10 Kaynak görünümü
- Bağımlılıklar: Python ≥ 3.11, numpy, pandas, pydantic 2, ortools (SCIP içinde), streamlit; geliştirme için pytest.
  Lisanslı çözücü yok (Gurobi kullanılmaz, K-12). İnternet, API anahtarı ve harita karosu gerekmez.
- Süreler (bu repodaki ölçümler; makineye göre değişir): toy3 tam sayım < 1 sn; sentetik tam gün (≈ 360 grup) CW+LS
  temel geçiş ≈ 4 sn, çok başlangıçla süre sınırına kadar; MILP 15–25 durak süreleri `results/milp_vs_heuristic.md` (60 sn)
  ve `results/milp_long.md` (600 sn, 8 çekirdekli dizüstünde 7 paralel süreç); küme bölme `results/milp_exact.md`
  (toplam ≈ 10 dk, 2 süreç; en büyük sayım ≈ 3 GB bellek).
- Bellek: tam sentetik gün için matris 121 × 121; tüm deneyler dizüstü bilgisayarda çalışır.

### 5.11 Hedef üretim mimarisi (ÖNERİ — prototipte uygulanmadı)
Rapor 6.8 "makine öğrenmesi kütüphanesi, sunucu tarafı, mobil arayüz" seçimini BM ekibine (madde 8–9) bırakır. Bu repo
tek makinede çalışan bir **prototiptir**. Aşağıdaki mimari, prototipin modüllerinin gerçek pilotta nereye oturacağını
gösteren bir öneridir; teknoloji adları örnektir ve rapordaki bir karar değildir.

```
 Çalışan mobil uyg. ──┐                         ┌── Şirket paneli (web)
 Sürücü / taşıyıcı ───┤  HTTPS (REST/JSON)      │
   uygulaması (GPS)   ▼                         ▼
                ┌──────────────── API sunucusu ────────────────┐
                │ kimlik doğrulama · rezervasyon · plan okuma   │──► Bildirim servisi (push / SMS)
                └──────┬───────────────────────────┬───────────┘
                       ▼                           ▼
              İlişkisel veritabanı          Gece planlama işi (zamanlayıcı, kesimde D−1 20:00)
              (çalışan, durak, olaylar,     talep kurucu → tahmin → çözücü → DOĞRULAYICI KAPISI → yayın
               geçmiş, sürümlü planlar)              ▲
                       ▲                   Yönlendirme motoru (kendi sunucusunda OSRM + OSM;
                       └── GPS / biniş ──  saat dilimli süreler GPS geçmişiyle kalibre)
```

| Prototip modülü | Üretimdeki karşılığı | Not |
|---|---|---|
| `contract.py` (pydantic) | API ve plan şeması (sürümlü JSON) | şema zaten JSON'a çıkıyor; sürüm `SCHEMA_VERSION` |
| `reservations.csv`, `history.csv` | veritabanında olay ve geçmiş tabloları | olaylar zaman damgalı; son-durum kuralı (K-07) aynı |
| `pipeline.run_day` | gece planlama işi | kesimde bir kez + gün içi değişiklikte isteğe bağlı yeniden koşu |
| `validate/checker.py` | yayın kapısı | ihlal varsa plan yayınlanmaz; önceki plan ve operatör uyarısı |
| `routing/solve.py` (`cw`) | aynı kod, iş kuyruğunda | tam gün çözüm süresi saniyeler mertebesinde (5.10) |
| `geo/matrix.py` (sentetik) | OSRM süre/mesafe tablosu | K-06'nın yerine; aynı `Matrix` sözleşmesi |
| `forecast/` | gece yeniden hesaplanan p̂ | gerçekleşen biniş ve gerçek süre kayıtlarıyla (R 6.7 adım 6) |
| `report/manifest.py` | taşıyıcı uygulamasına / e-postaya plan | çalışan kimliği yok (R 7.4) |
| `sim/position.py` (SİMÜLASYON) | sürücü uygulamasından GPS akışı | KE1 H7: 30 sn güncelleme |
| `app/mobile/` + `mobile/server.py` | mobil uygulama + API sunucusu | ekranlar ve uçlar prototipte var (K-25); üretimde kimlik doğrulama, HTTPS, gerçek push |
| `notify.py` (yoklama) | bildirim servisi (push / SMS) | değişiklik kuralı aynı (K-24); teslim kanalı değişir |
| Streamlit sayfaları | web panel | şirket paneli içeriği aynı, yalnız istemci değişir |

Üretimde ek olarak gereken ve prototipte olmayanlar: kimlik doğrulama ve rol yetkisi (çalışan / şirket / taşıyıcı),
KVKK aydınlatma ve açık rıza akışı, şirket formundaki "verinin yurt içinde kalması" şartına uygun barındırma (R, Ş2
şirket formu soru 19 "engeller"), yedekleme ve izleme, planın yayın saatine kadar bitmesi için süre bütçesi.

## 6. Tasarım gerekçesi
Kararların tamamı, dayanağı ve durumu (KARAR / VARSAYIM / EM-GİRDİ) `docs/KARARLAR.md`'dedir. Öne çıkanlar:

| Karar | Neden | Vazgeçilen seçenek |
|---|---|---|
| Tek plan dosyası, ekranlar yalnız okur (K-16) | çalışan ekranı ile panel aynı sayıları göstermek zorunda | ekran başına ayrı hesap |
| Doğrulayıcı çözücüden bağımsız (K-11) | çözücü hatası doğrulayıcıya taşınmasın; jüriye kanıt | çözücünün kendi uygunluk denetimi |
| Beklemesiz çizelge (K-03) | dizi verildiğinde çizelge tek ve kapalı biçimde hesaplanır; MILP ile aynı uygun küme | çizelgeyi de optimize etmek |
| Tam sayım + MILP + CW (K-12) | küçükte kanıt, gerçek ölçekte hız; durum etiketi dürüst | yalnız sezgisel ya da yalnız MILP |
| OR-Tools SCIP (K-12) | jüri makinesinde lisans gerektirmez | Gurobi (rapor 6.8) |
| Grup başına yukarı yuvarlama (K-07, K-20) | yanıt vermeyen her olası yolcunun durağı ziyaret edilir | toplam düzeyde yuvarlama (durak atlanır) |
| Yerel sentetik matris (K-06) | internetsiz demo; anket ortalamasıyla uyumlu | OSRM (rapor 6.8) — bağlantı ve veri gerekir |
| Yalnız sabah (K-10) | rapor modeli sabah varışlıdır | akşam dönüşleri; aylık filo iddiası bu yüzden sınırlı |

**dᵢ tanımı notu (K-02):** R 6.4 kısıt 5 ve sunum s.27 "doğrudan süre" için duraktan Maslak'a süreyi kullanır; sunum s.4
"evinden", R 1.5 "bulunduğu noktadan" der. Uygulama durak→Maslak matris süresini kullanır; yürüme süresi araç içi süreye
katılmaz, ayrı sınırlanır (≤ 10 dk).

### 6.1 Ara rapordan sapmalar ve kapsam
Ara raporun BM'ye ilişkin her ifadesinin prototipteki karşılığı. **Tamam**: rapordaki gibi. **Kısmen**: bir bölümü
yapıldı. **Sapma**: bilinçli olarak farklı yapıldı (gerekçeli). **EM**: değer ya da karar EM ekibinden bekleniyor.

| Rapor | Raporda | Prototipte | Durum | Gerekçe / kanıt |
|---|---|---|---|---|
| 6.4 | MILP modeli (kısıt 1–7) | `routing/milp.py`, bütün kısıtlar; aynı kısıtlar değerlendirici ve doğrulayıcıda | Tamam | `test_routing_milp.py`, `test_validator_cases.py` |
| 6.4 k3 | Garaj boş gidişi "ayrıca eklenir" | modellenmedi | Kısmen | garaj konumu yok (K-14) |
| 6.4 | λ ile emisyon maliyeti | amaçta λ·CO₂; ızgara duyarlılığı | Tamam | λ değeri VARSAYIM (K-05); `results/lambda_sensitivity.md` |
| 6.5 | Küçük örnek (15–25 durak) MILP, "Gurobi veya OR-Tools" | OR-Tools + SCIP | Tamam | lisanssız (K-12) |
| 6.5 | Küçük örnekte kesin çözüm ve gap = (sezgisel − optimum)/optimum | Sentetik günden 12 alt örnek. Rapor MILP'i (SCIP) 6'sını kapattı; rota sayımı + küme bölme (K-26) 11'ini kapattı: CW+LS 10'unda optimumun kendisi, birinde %0,09 uzak. 1 örnekte rota sayımı patladı, gerçek fark bilinmiyor | Kısmen | `results/milp_exact.md`, `results/milp_vs_heuristic.md`, `results/milp_long.md` |
| 6.5 | Gerçek ölçek: CW + 2-opt + "Tabu Arama veya ALNS" | CW + yerel arama (2-opt dahil) + çok başlangıç (varsayılan); tabu seçenek | Tamam | ALNS yok ("veya"); varsayılan seçimi K-21 |
| 6.6 | q_i = rezervasyon + yanıtsızlar için tahmin | K-07 kovaları, çift sayım yok | Tamam | `test_demand_toy.py`, `test_contract_toy.py` |
| 6.6 | Tahmin "gün, hava durumu, çalışma düzeni" ile | kişi geçmişi oranı (M0) ve hafta günü sürümü | Kısmen | hava verisi yok (internetsiz); çalışma düzeni ayrı özellik değil, kişi oranı dolaylı yakalar; `results/forecast_eval.md` |
| 6.6 | "Son dakika değişiklikleri" tahminle karşılanır | kesimden sonraki değişiklik o günün planına girmez; EVET deyip gelmeme sentetik veride 0 | Kısmen | K-07; ölçülmedi (`forecast_eval.md` notu) |
| 6.6 | EM yedek kapasiteyi belirler | grup başına yukarı yuvarlama (temkinli) | EM | K-20, `results/rounding_compare.md` |
| 6.6 | Sentetik parametreler (p, ilçe, başlangıç noktası, bildirim, pencere oranları) | hepsi üreticide, GÖZLEM etiketli | Tamam | şirket formlarıyla çelişkiler `docs/VERI_SOZLUGU.md`'de |
| 6.6 | En yoğun gün / ortalama 1,2 | sentetik veride (binen) Ş1 1,188, Ş2 1,137 | Tamam | gün çarpanı VARSAYIM (K-15); `results/calibration.md` |
| 6.7 | Akış adım 1–5 (talep, tahmin, rota, taşıyıcıya iletim, çalışana bildirim) | `pipeline`, manifest, çalışan ekranı | Tamam | `test_pipeline.py`, `test_app.py` |
| 6.7 adım 6 | Kimin bindiği **ve gerçek süreler** geri beslenir; doluluk/maliyet/emisyon raporu | biniş geri beslemesi ve şirket raporu var; gerçek süre geri beslemesi yok | Kısmen | sentetik ortamda gerçek süre yok; üretimde GPS (5.11) |
| 6.8 | Gurobi | OR-Tools SCIP | Sapma | jüri makinesinde lisans (K-12) |
| 6.8 | OR-Tools ile gerçek ölçek (CVRPTW) | OR-Tools Routing kullanılmadı; kendi CW + yerel arama | Sapma | açık rota, şirket uyumu ve grup başına 1,5 kat kuralı doğrulayıcıyla aynı değerlendiriciden (K-12) |
| 6.8 | OSM + OSRM süre matrisi | yerel sentetik matris | Sapma | internetsiz demo şartı (K-06); üretimde OSRM (5.11) |
| 6.8 | ML kütüphanesi, sunucu, mobil arayüz BM'de belirlenecek | Python paketi; yerel API sunucusu + telefon görünümlü web istemcisi (çalışan); Streamlit (şirket paneli) | Kısmen | yerel uygulama değil, kimlik doğrulama yok (K-25); hedef mimari 5.11 |
| 7.2 | İBB açık veri, OSM | kullanılmadı | Sapma | internetsiz; gün etkisi VARSAYIM deseni (K-15) |
| 7.4 | Veri gizliliği | ad ve adres yok; manifestte çalışan kimliği yok | Tamam | `test_generate.py`, `test_pipeline.py` |
| 1.3, 5.c, 6.7 | Mobil uygulamada durak, kalkış, tahmini varış, araç konumu; toplu taşıma karşılaştırması | mobil istemcide ve Streamlit çalışan ekranında hepsi; toplu taşıma TAHMİN, konum SİMÜLASYON | Kısmen | gerçek GPS yok; `test_mobile.py` |
| 5.c | Günlük bildirim yerine haftalık plan ve yalnız değişiklikte bildirim | yalnız değişiklikte bildirim (planı değişen kesin yolcuya); kesim öncesi değişiklik planı onarır | Kısmen | haftalık plan yok; teslim yoklamayla (K-24); `results/plan_stability.md` |
| 5.c | Bildirime ödül, farklı duraktan binme (ikinci aşama) | farklı kayıtlı duraktan binme seçilebilir; ödül yok | Kısmen | rapor ikinci aşamaya bırakır |
| 5.f | Ş1 12→10, Ş2 20→14 araç (fizibilite tahmini) | rapor kuralıyla (T−90) uzak duraklar taşınamıyor, tasarruf hesaplanmaz; T−150 varsayımıyla sabah filosu Ş1 11, Ş2 12 | EM | K-18, K-19, K-22; `results/scenarios.md` |
| 5 tablo | Ş2 dönüşleri 17:45 / 19:00 | yalnız sabah | Kısmen | K-10; aylık filo iddiası sabah filosuyla sınırlı |
| KE1 H7 | Konum 30 sn'de güncellenir | simüle konum | Kısmen | üretimde sürücü uygulaması (5.11) |

## 7. İzlenebilirlik
Gereksinimler `docs/sdd/gereksinimler.csv` (kaynakça R/S bölüm numarasıyla), doğrulama tablosu `docs/sdd/izlenebilirlik.md`.
Tablo `python scripts/trace.py` ile pytest koşusundan üretilir; her satırın sonucu (GEÇTİ / KALDI / ATLANDI / YOK) o koşudan
gelir. Deney kanıtı olan gereksinimler `results/*.md` dosyasına bağlanır; bu dosyalar `python -m servisnet experiment …`
ile yeniden üretilir ve başlıklarında komut, tohum ve kod sürümü (git kısa karması) yazar.

## 8. Bilinen sınırlar
- Coğrafya, süreler ve talep sentetiktir; sonuçlar yöntemi gösterir, gerçek tasarruf iddiası değildir.
- Rapor kuralı T−90 ile bazı uzak duraklar doğrudan servisle karşılanamaz (K-18); EM kararı gerekir.
- Akşam dönüşleri (Ş2 17:45 / 19:00), garaj boş gidişi, gerçek trafik, gerçek GPS modellenmedi.
- Km bedeli ile aylık ücretin birlikte kullanılması çift sayım riski taşır (K-04, EM onayı bekleniyor).
- Tabu arama seçenek olarak uygulandı (`--method tabu`), varsayılan yöntem `cw` (K-21); ALNS uygulanmadı (K-12).
  Sezgisel kalite kanıtı 15–25 duraklı alt örneklerle sınırlıdır: 12'nin 11'inde optimum kanıtlı, CW+LS farkı %0–0,09;
  birinde rota sayımı patladığı için gerçek fark bilinmiyor (§5.9.8a). Tam ölçekte (≈ 360 grup) kanıt yoktur.
- Mobil istemci demodur: kimlik doğrulama yok (çalışan numarası girilir), bildirim teslimi 2 sn'lik yoklama (gerçek push
  yok), haftalık plan yok. Aynı koşu klasörüne mobil sunucu ve Streamlit'ten aynı anda değişiklik yazılmamalıdır.
  Onarım art arda çok değişiklikte tam çözümden uzaklaşabilir; bu yüzden kesimde tam çözüm çalışır (K-24).
- Sezgisel sonuç süre sınırı ve tohuma bağlıdır; aynı gün tohumlar arası fark ~%1 mertebesindedir ve aylık filoyu
  ±1 araç oynatabilir (K-22, `results/scenarios.md` "Tohum duyarlılığı").

