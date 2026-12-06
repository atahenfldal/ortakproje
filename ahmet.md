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
