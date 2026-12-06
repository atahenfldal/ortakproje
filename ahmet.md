# Sonraki iş: MILP kesin modeli (rota sayımı + küme bölme)

Önce: `git pull` (milp-long deneyi `e582f04` ve belgeler `47dca6a` push edildikten sonra).

## Neden
`results/milp_long.md`: 12 alt örneğin yalnız 6'sında optimum kanıtlı. Kalan 6'da SCIP 600 sn'de bile kapanmadı;
alt sınır neredeyse hiç oynamadı (büyük olasılıkla zayıf LP gevşemesi). Bu yüzden CW farkı yalnız üst tahmin (%17–27).
Jüri bu sayıyı "sezgisel %27 kötü olabilir" diye okur. Hedef: 12 örneğin hepsinde **gerçek** fark.

## Ne yapılacak
1. **Ölç:** her alt örnekte kaç uygun rota var? Alt örnekler `scenarios/run.py` → `_milp_sub` ile aynı durak seçimi.
   T−90 ve 1,5·dᵢ kuralları rotaları kısa tutuyor olabilir; sayı patlarsa yöntemi değiştirmeden önce haber ver.
2. **Rota sayımı:** uygunluk ve maliyet mevcut değerlendiriciden (`routing/evaluate.py`), yani doğrulayıcıyla aynı kurallar.
   Aynı parça kümesi için yalnız en ucuz sıra tutulur.
3. **Küme bölme MILP:** OR-Tools SCIP; her parça tam bir rotada, araç sayısı/filo sınırı, karşılanamayan koltuk cezası
   mevcut modeldeki gibi. Durum etiketi dürüst: kapanırsa `OPTIMAL`, değilse `FEASIBLE` + gap.
4. **Doğrula:** çıkan planı `validate/checker.py`'den geçir (0 ihlal), amaç `build_plan` ile yeniden hesaplanmalı.

## Dosyalar
- Yeni: `src/servisnet/routing/set_partition.py`
- Test: `tests/test_routing_setpart.py` — toy3'te tam sayımla (`exact_small`) aynı amaç; 60 sn'de kapanan 6 örnekte MILP ile aynı optimum
- Deney: `python -m servisnet experiment milp-exact` → `results/milp_exact.md` (başlıkta komut, tohum, kod sürümü)
- Tablo: örnek başına uygun rota sayısı, sayım süresi, çözüm süresi, durum, optimum, CW amacı, **gerçek CW farkı**

## Dokunma
- `app/` (mobil çalışan uygulaması orada yapılıyor)
- `src/servisnet/pipeline.py`, `docs/sdd/`, `docs/KARARLAR.md`, `contract.py` — değişiklik gerekiyorsa koordinatöre gerekçeyle bildir

## Kurallar
- "Optimum" yalnız kanıtlanan örnekte yazılır; süre sınırında bulunan çözüm optimum değildir.
- Kanıtı olmayan sayı yazma; sonuç kötü çıkarsa da olduğu gibi raporla.
- Testler: `.venv\Scripts\python -m pytest -q` (konsol için `$env:PYTHONIOENCODING="utf-8"`).
- İş bitince: değişen dosyalar / çalıştırılan komut / gözlenen çıktı / kalan sorunlar.

---

## Durum (2026-12-06, Ahmet M. + Claude Code) — yapıldı

**Sonuç** (`results/milp_exact.md`, kod `1211f50`): 12 alt örneğin **11'inde optimum kanıtlandı** (önce 6). CW+LS 11'in
10'unda optimumu buldu; S2/25/2'de optimumdan %0,09 kötü (40.321,10 / 40.283,95; tabunun bulduğu çözüm optimummuş).
Önceki %17–27'lik "üst tahmin"ler gerçek fark değildi: o 5 örnekte gerçek fark %0,00 ve %0,09.
Kalan 1 (S1/25/2): rota sayımı patladı → NO_SOLUTION, gerçek fark hâlâ bilinmiyor (önceki üst tahmin %22,64).

**1. Ölçüm (yöntemi değiştirmeden önce haber ver maddesi):** uygun küme sayısı 648 ile 2,6 M arasında. S1/25/2'de 27 M
etikette 19,5 M küme vardı ve sayım hâlâ bitmemişti (~6 GB bellek, 490 sn). Yöntem değiştirilmedi; bu örnek dürüstçe
NO_SOLUTION olarak raporlandı (etiket sınırı 12 M ≈ 3 GB). Çözülmesi için sütun üretimi + dal-fiyat (branch-and-price)
gerekir: rotaları baştan saymak yerine LP'nin istediği rotayı fiyatlama alt problemiyle üretmek. Bu bir **yöntem
değişikliği**, karar sizin.

**Yöntem notu:** LP gevşetmesi + indirgenmiş maliyet eleme tek başına yetmedi. Kök LP kesirli araç sayısı kullanıyor
(sabit maliyet büyük): S2/25/1'de LP 35.776, optimum 39.836. Çözümler toplam araç sayısı k'ye göre ayrıştırıldı (her k
için Σx = k kısıtlı LP, bütün sütunlar üzerinden; kesin). S2/25/1'de LB(k=6) = 39.832,78'e çıktı ve SCIP'e 1,23 M sütundan
482'si kaldı. Ayrıntı: `src/servisnet/routing/set_partition.py` modül açıklaması.

**Değişen dosyalar:** `src/servisnet/routing/set_partition.py` (yeni), `tests/test_routing_setpart.py` (yeni, 16 test),
`src/servisnet/routing/solve.py` (`"setpart"`), `src/servisnet/scenarios/run.py` (`milp_exact`),
`src/servisnet/__main__.py` (`milp-exact`), `README.md` (deney satırı), `results/milp_exact.{md,csv}` (yeni).
`app/`, `pipeline.py`, `docs/sdd/`, `docs/KARARLAR.md`, `contract.py` dokunulmadı.

**Komutlar / çıktı:** `.venv\Scripts\python -m pytest -q` → 199 passed (Atahan'ın de8faab'ı ile; sonraki 2 commit
yalnız mobil arayüz ve belgeler). `python -m servisnet experiment milp-exact` → ~10 dk (2 süreç), iki koşuda aynı
sonuç (optimumlar ve durumlar birebir).

**Koordinatöre — güncellenmesi önerilen belgeler** (dokunma listesinde ya da başkasının alanında olduğu için
düzenlenmedi; gerekçe: hepsi eski "6/12 kanıtlı, %17–27 üst tahmin" bilgisini taşıyor, yeni kanıt `results/milp_exact.md`):
- `docs/KARARLAR.md` K-23: "Daha sıkı model (küme bölme) kapsam dışı" cümlesi artık geçersiz. Öneri yeni karar
  (K-26): "Rota sayımı + küme bölme + araç sayısına göre ayrıştırma ile 12'nin 11'inde optimum kanıtlı. CW+LS gerçek
  farkı %0,00–0,09. S1/25/2 sayım sınırında NO_SOLUTION. Kanıt: `results/milp_exact.md`."
- `docs/sdd/SDD.md` §5.9.8 (satır ~275–279), 6.5 izlenebilirlik satırı (~384) ve ~420: 6/12 → 11/12, üst tahmin → gerçek fark.
  Bölüm 5.9'a yeni çözücü olarak `setpart` eklenmeli.
- `docs/savunma/savunma.tex`: s.185 kartı (6/12), tablo 409–431 ("Söyleyemeyiz: %17–27"), soru 617–622 ve K-23 satırı 765.
  Yeni cevap: "11/12'de kanıtlı optimum; CW+LS 10'unda optimum, birinde %0,09 kötü".
- `docs/PLAN.md` satır 48 ve 58: durum.
