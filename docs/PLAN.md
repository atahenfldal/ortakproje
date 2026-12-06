# ServisNet BM planı (kısa)

**Teslim:** Maslak pilotu için internetsiz çalışan, tek komutla kurulan bir Python sistemi: sabit seed'li sentetik
geçmiş (870 çalışan × 66 iş günü) → rezervasyon + geçmişten durak talebi → açık, kapasite/zaman penceresi kısıtlı
sabah rotalaması (tam sayım / MILP / Clarke–Wright) → çözücüden bağımsız doğrulayıcı → aynı `plan.json`'u okuyan
çalışan ekranı ve şirket paneli → sabit sistem / şirket içi dinamik / izinli havuz karşılaştırması → IEEE SDD.

Kararlar: `docs/KARARLAR.md`. Sözleşme: `docs/SOZLESME.md`. Sorumluluklar: `docs/SORUMLULUKLAR.md`.

## Taahhüt → kanıt
| Taahhüt | Kaynak | Kanıt (komut / test) |
|---|---|---|
| M6 model + kısıtlar | R 6.3–6.4, S 26–27 | `tests/test_validator_cases.py`, `tests/test_routing_*.py` |
| M6 MILP + sezgisel + gap | R 6.5, 5.d, S 28 | `results/milp_vs_heuristic.md` |
| M6 λ duyarlılığı | R 6.4 | `results/lambda_sensitivity.md` |
| M7 sentetik veri, seed, kalibrasyon, sözlük | R 7.1–7.4, 6.6, S 29 | `tests/test_generate.py`, `results/calibration.md`, `docs/VERI_SOZLUGU.md` |
| M8 tahmin (ileri tarihli, şirket/durak) | R 6.6 | `results/forecast_eval.md`, sızıntı testi |
| M8 rota kodu | R 3, S 30 | yukarıdakiler + 66 günün doğrulanmış planları |
| Çalışan demosu | R 1.3, 5.c, 6.7 | `tests/test_app.py`, `docs/DEMO.md` |
| Şirket paneli | R 5.h–i KE2, 6.7 | `tests/test_app.py`, `tests/test_integration_toy.py` |
| Taşıyıcı manifesti, geri besleme | R 6.7 adım 4, 6 | `tests/test_pipeline.py` |
| Senaryo karşılaştırması (Ş1 12→10, Ş2 20→14 referans) | R 2, 5.f, S 20–21 | `results/scenarios.md` |
| M9 IEEE SDD | R 3, 4 | `docs/sdd/SDD.md` + `docs/sdd/izlenebilirlik.md` |

## İş paketleri
| Paket | Sahip (bu oturumda) | Bitiş testi |
|---|---|---|
| F0 iskelet, sözleşme, toy3, çekirdek değerlendirme, tam sayım | koordinatör | `test_contract_toy`, `test_demand_toy`, `test_routing_toy` |
| A2 bağımsız doğrulayıcı | alt agent (routing'i görmez) | `test_validator_cases`, `test_independence` |
| A4+A5 sentetik veri, veri sözlüğü, tahmin + değerlendirme | alt agent | `test_generate`, `test_forecast` |
| B4 Clarke–Wright + yerel arama | alt agent | `test_routing_cw` (tam sayımla kıyas) |
| B5 MILP (OR-Tools SCIP) | alt agent | `test_routing_milp` (toy'da OPTIMAL = tam sayım) |
| A3/B2 pipeline, simülasyon, Streamlit ekranları, manifest | koordinatör | `test_integration_toy`, `test_app`, `test_pipeline` |
| B6 senaryolar, λ, MILP–sezgisel deneyi | koordinatör | `results/*.md` tek komutla yeniden üretiliyor |
| B7 SDD + izlenebilirlik | koordinatör | her gereksinim ≥ 1 teste bağlı |
| A7 temiz kurulum provası | koordinatör | README komutları temiz ortamda |

Öncelik: önce toy uçtan uca demo (rezervasyon → talep → plan → çalışan ekranı → panel), sonra gerçek ölçek ve deneyler.

## Durum (2026-12-06)
| Paket | Durum | Kanıt / not |
|---|---|---|
| F0, A2, A4+A5, B4, B5, A3/B2 | bitti | `python -m pytest -q`: 183 test geçti (yavaş testler dahil; 2026-12-06, mobil + onarım testleriyle) |
| B6 deneyler | bitti, tablolar okundu | `results/scenarios.md`, `results/lambda_sensitivity.md`, `results/milp_vs_heuristic.md`, `results/heuristics_compare.md`, `results/scenarios_tabu.md` (tek tohum, kod c16c783) (başlıkta komut, tohum, kod sürümü) |
| B7 SDD + izlenebilirlik | bitti | `python scripts/trace.py` → `docs/sdd/izlenebilirlik.md`; 31 gereksinimin hepsi GEÇTİ / DOSYA VAR |
| A7 temiz kurulum provası | bitti | ayrı klasöre `git clone` + README §1 kurulum; `demo-toy`, `generate`, `plan`, Streamlit ve hızlı testler loopback dışı ağ engelliyken çalıştı (engellenen deneme 0) |
| Tabu arama (R 6.5) | bitti, seçenek (K-21) | `--method tabu` (`routing/tabu.py`, `tests/test_routing_tabu.py`). Aynı sürede 5 gün × 3 senaryo kıyası (`results/heuristics_compare.md`): km'yi kısaltıyor ama araç sayısını CW+LS kadar düşüremiyor (40 eşleşmenin 13'ünde +1 araç); şirket içi senaryolarda ort. %0,1–0,5 pahalı, havuzda 10/10 ucuz. Önceden konan karar kuralı sağlanmadı → varsayılan `cw` kaldı. MILP kıyasında 12 örneğin 1'inde CW'den iyi |
| MILP uzun koşu (R 6.5 kanıtı) | bitti (K-23) | `python -m servisnet experiment milp-long` → `results/milp_long.md` (kod e582f04, ~25 dk). 60 sn'de kapanmayan 7 alt örnek 600 sn SCIP (CW ipucu) + HiGHS (ipucusuz): yalnız S2/20/1 kapandı (ikisi de 40.120,64; CW optimum). Toplam 12'nin 6'sında optimum kanıtlı, CW altısında da optimum. Kalan 6'da SCIP alt sınırı %0,03–5,1 yükseldi; HiGHS çözüm bulamadı; CW farkı yalnız üst tahmin (%17–27). 10 kat süre alt sınırı az oynattı → darboğaz büyük olasılıkla zayıf LP gevşemesi |
| Mobil çalışan uygulaması (R 1.3, 3; K-25) | bitti | `python -m servisnet mobile [--data toy3] [--fresh]` → http://localhost:8600 (tek telefon), /ikili (iki telefon). Yerel API (standart kütüphane) + telefon görünümlü web istemcisi, internetsiz; Yarın / Aracım / Bildirimler / Profil. `tests/test_mobile.py` |
| Kesim öncesi onarım + değişiklik bildirimi (R 5.c; K-24) | bitti | `routing/repair.py`, `notify.py`; `results/plan_stability.md` (`experiment stability`). Çalışan ekranı ve mobil uygulama aynı yolu kullanır; tam çözüm kesimde. `tests/test_repair.py` |

Entegrasyon sonrası düzeltmeler:
- **MILP NO_SOLUTION (çözüldü):** 20–25 duraklı alt örneklerde SCIP 60 sn'de çözüm bulamıyordu. Neden modelin uygun
  çözümü dışlaması değildi: CW ipucu, aynı durağın parçaları ters sırada geldiğinde modele eşlenemiyor ve sessizce
  düşüyordu. CW çözümü ikili değişkenlere sabitlenince 12 alt örneğin 12'si uygun çıktı. İpucu eşlemesi düzeltildi
  (`test_warm_start_same_stop_either_order`); tabloda "İpucu" ve karşılanamayan koltuk (MILP/CW) sütunları var.
  Sonuç: 12 örneğin 5'inde SCIP optimumu kanıtladı ve CW aynı değeri buldu; 7'sinde 60 sn'de CW'yi iyileştiremedi
  (alt sınıra göre gap %13–22). Bu 7 satırdaki "CW farkı" gerçek fark değil, alt sınıra göre üst tahmindir.
  Tabu bunlardan birinde (S2/25/2) CW'den ve MILP'in 60 sn çözümünden daha iyi plan buldu; yani en az o örnekte
  CW optimum değil. Diğer 6'sında farkın ne kadarının zayıf alt sınırdan geldiği bilinmiyor.
- **İzlenebilirlik betiği:** gereksinim metnindeki `;` sütunları kaydırıyordu; düzeltildi (`tests/test_trace.py`).
- **CW süre sınırı:** yavaş makinede 200 duraklı testte `runtime_s` 60,00 çıkıyordu; arama artık sınırdan önce durur.
- **Streamlit** yalnız localhost'a bağlanır; böylece açılışta dış IP tespiti için ağa çıkmaz.

EM kararı bekleyen bulgular (sayılar sentetik veriden; gerçek tasarruf iddiası değildir):
- **T−90 ile uzak duraklar (K-18, K-19):** rapor kuralıyla 10 günde Ş1 151, Ş2 202 koltuk karşılanamıyor (uzak
  duraklar; `results/scenarios.md`). Tüm talebi taşıyan tek dinamik satır "ilk alış T−150" varyantı (VARSAYIM): sabah
  filosu Ş1 12 → 11 (−%8,3), Ş2 20 → 12 (−%37,6) aylık; rapordaki fizibilite tahmini Ş1 10, Ş2 14.
- **Tasarruf rakamının tohuma duyarlılığı (K-22):** tek tohumla Ş1 T−150 için 12 araç (%0) çıkıyordu; 3 tohumdan en
  iyisi seçilince 11. Aylık filo 10 günün en kötü gününe bağlı olduğundan sezgisel gürültü ±1 araç oynatabilir;
  raporda sayı bu notla verilmeli.
- **Tahmin yuvarlaması (K-20):** grup başına yukarı yuvarlama günde ~127 boş planlı koltuk ekliyor; temkinli kural tutuldu.
- **Havuz senaryosu:** karşı-olgusal olduğu için tasarruf sütunu bilinçli olarak boş; paylaşımlı aylık ücret bölüşümü EM konusu.
- **λ:** ızgara VARSAYIM; tabloda λ'nın etkisi sezgisel arama gürültüsüyle aynı büyüklükte (bkz. tablo notları).

## Komutlar
README.md'ye bakın (kurulum, test, deney, demo).
