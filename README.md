# ServisNet (IND 496 Grup 6 — BM kısmı)

Kurumsal servis için talep tahmini ve dinamik sabah rota planlaması (Maslak pilotu). İnternet bağlantısı ve API
anahtarı gerektirmez.

**Teslim belgeleri:** final raporu `docs/rapor/final_rapor.pdf`, sistem şemaları `docs/sistem/sistem_semalari.pdf`,
jüri savunma dosyası `docs/savunma/savunma.pdf`, tasarım belgesi (IEEE SDD) `docs/sdd/SDD.md`.
Teknik belgeler: kararlar `docs/KARARLAR.md`, veri sözleşmesi `docs/SOZLESME.md`, veri sözlüğü `docs/VERI_SOZLUGU.md`,
izlenebilirlik `docs/sdd/izlenebilirlik.md`, demo senaryosu `docs/DEMO.md`, ara rapor ve sunum `docs/kaynak/`.

Bütün komutlar Windows PowerShell'de, repo kökünden. Türkçe karakterli konsol çıktısı için önce:
```
$env:PYTHONIOENCODING="utf-8"
```

## 1. Temiz kurulum
Python 3.11 veya üstü gerekir.
```
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
```
Kurulum yalnız PyPI paketlerini indirir (numpy, pandas, pydantic, ortools, streamlit, pytest). Kurulumdan sonra hiçbir
komut internete çıkmaz.

## 2. Test
```
.venv\Scripts\python -m pytest -q
```
Gereksinim–test tablosunu pytest koşusundan yeniden üretmek için:
```
.venv\Scripts\python scripts/trace.py
```

## 3. Küçük uçtan uca örnek (toy3, elle doğrulanabilir)
```
.venv\Scripts\python -m servisnet demo-toy
```
Beklenen: 2 araç, 28 km, 12.549,80 TL/gün, doğrulayıcı 0 ihlal, durum OPTIMAL (tam sayım). Elle hesap: `docs/SOZLESME.md` §6.

## 4. Sentetik veri ve tam ölçek plan
```
.venv\Scripts\python -m servisnet generate --seed 496
.venv\Scripts\python -m servisnet plan --data sentetik --method cw
```
`--method`: `cw` (Clarke–Wright + yerel arama + çok başlangıç; varsayılan `auto` büyük örnekte bunu seçer), `tabu`
(aynısı + tabu arama, rapor 6.5; süre sınırını büyük ölçüde kullanır, `--time-limit` sn, varsayılan 60), `milp` (yalnız
küçük örnekler), `exact_small` (tam sayım, ≤ 8 ziyaret parçası; `auto` ≤ 7'de seçer).
`generate` aynı tohumla bayt bayt aynı dosyaları `data/synthetic/` altına yazar (`plan` veri yoksa kendisi üretir).
Plan `runs/synthetic/<gün>/` altına yazılır: `plan.json`, `validation.json`, `manifest.csv`.
Bir planı ayrıca doğrulamak için: `.venv\Scripts\python -m servisnet validate <planning_input.json> <plan.json>`.

## 5. Deneyler (her sonuç tablosu tek komut)
| Tablo | Komut | Süre (yaklaşık) |
|---|---|---|
| `results/calibration.md` | `.venv\Scripts\python -m servisnet.data.generate --seed 496 --out data/synthetic` | < 1 sn |
| `results/forecast_eval.md` | `.venv\Scripts\python -m servisnet experiment forecast` | ~5 sn |
| `results/rounding_compare.md` | `.venv\Scripts\python scripts/rounding_compare.py` | ~5 sn |
| `results/scenarios.md` | `.venv\Scripts\python -m servisnet experiment scenarios --days 10` | ~35 dk (3 tohum, K-22) |
| `results/lambda_sensitivity.md` | `.venv\Scripts\python -m servisnet experiment lambda` | ~6 dk |
| `results/milp_vs_heuristic.md` | `.venv\Scripts\python -m servisnet experiment milp` | ~15 dk |
| `results/milp_long.md` | `.venv\Scripts\python -m servisnet experiment milp-long` (önce `milp`; 8 çekirdekte 7 paralel süreç) | ~25 dk |
| `results/milp_exact.md` | `.venv\Scripts\python -m servisnet experiment milp-exact` (rota sayımı + küme bölme; 2 paralel süreç, en çok ~3 GB bellek/süreç) | ~10 dk |
| `results/heuristics_compare.md` | `.venv\Scripts\python -m servisnet experiment heuristics` | ~35 dk |
| `results/scenarios_tabu.md` | `.venv\Scripts\python -m servisnet experiment scenarios --days 10 --method tabu` | ~35 dk (3 tohum) |
| `results/plan_stability.md` | `.venv\Scripts\python -m servisnet experiment stability` | ~4 dk |

Her tablonun başında komut, tohum ve kod sürümü (git kısa karması) yazar. Sentetik veri, süreler ve maliyet parametreleri
VARSAYIM içerir (`docs/KARARLAR.md`); tablolar gerçek tasarruf iddiası değildir.

## 6. Demo
```
.venv\Scripts\python -m servisnet app
```
Tarayıcıda `http://localhost:8501` açılır (yerel sunucu; internet gerekmez). Sol menüden veri (`toy3` / `sentetik`) seçilir.

**Çalışan mobil uygulaması** (telefon görünümlü; ikinci bir terminalde):
```
.venv\Scripts\python -m servisnet mobile --data toy3 --fresh
```
`http://localhost:8600` tek telefon, `http://localhost:8600/ikili` iki telefon yan yana (biri rezervasyonunu değiştirince
diğerinin planı ve bildirimi görünür). `--fresh` rezervasyonları veri klasöründen sıfırlar ve eski bildirimleri siler.
Gerçek telefonda açmak için `--host 0.0.0.0` ve bilgisayarın yerel ağ adresi (aynı Wi-Fi; kimlik doğrulama olmadığı
için yalnız güvendiğiniz ağda). Streamlit ile aynı koşu klasörünü kullanır; ikisinden aynı anda değişiklik yapmayın.

Adım adım jüri senaryosu: `docs/DEMO.md`.

## Klasörler
```
src/servisnet/   contract (sözleşme), dataset, demand, forecast, data, geo, routing, validate, pipeline, report, sim, scenarios
app/             Streamlit: Home, 1_Calisan, 2_Sirket_Paneli; app/mobile/: telefon görünümlü çalışan istemcisi
examples/toy3/   elle doğrulanabilir 3 duraklı örnek
tests/           pytest
results/         deney tabloları (komutla yeniden üretilir)
scripts/         izlenebilirlik ve yuvarlama karşılaştırması
docs/            final raporu (rapor/), sistem şemaları (sistem/), savunma, SDD, kararlar, sözleşme, veri sözlüğü, demo,
                 ara rapor ve sunum (kaynak/)
```
PDF'ler LaTeX kaynağından üretilir (XeLaTeX, iki kez): `xelatex -output-directory=docs/rapor docs/rapor/final_rapor.tex`
(aynı biçimde `docs/sistem/sistem_semalari.tex` ve `docs/savunma/savunma.tex`).
