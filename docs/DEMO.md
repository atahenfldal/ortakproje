# Jüri demosu (internetsiz)

Süre: 8–10 dk. Bütün komutlar repo kökünden (README §1 kurulumu yapılmış olmalı).

## Hazırlık (demodan önce, bir kez)
```
$env:PYTHONIOENCODING="utf-8"
.venv\Scripts\python -m pytest -q
.venv\Scripts\python -m servisnet demo-toy
.venv\Scripts\python -m servisnet plan --data sentetik --method cw
```
`demo-toy` 0 ihlal ve çıkış kodu 0 vermeli. Önceki demonun değişikliklerini sıfırlamak için `runs\toy3` klasörünü silin
(planlar ilk açılışta yeniden hesaplanır; kaynak veri `examples\toy3` değişmez).

Demo saati **SİMÜLASYON**'dur: rezervasyon kesiminden (servis gününden önceki akşam 20:00) bir saat önceye sabitlenir;
demo hangi gün yapılırsa yapılsın aynı kurallar geçerlidir.

## Akış
```
.venv\Scripts\python -m servisnet app
```

**1. Giriş sayfası (toy3).** Sol menüde veri `toy3`. Gösterilecekler:
- Planın özeti: 2 araç, 9 koltuk; çözücü `exact_small / OPTIMAL` (tam sayım, kanıtlı); doğrulayıcı 0 ihlal.
- Etiket açıklaması: KESİN, TAHMİN, HESAPLANAN, SİMÜLASYON, SENTETİK.
- Söz: "Planlanan koltuk = kesin rezervasyon + yanıt vermeyenler için geçmişten tahmin; bir kişi iki kez sayılmaz."

**2. Çalışan uygulaması → E1-006.**
- Planınız: durak B, alış 08:10, Maslak'a varış (ETA) 08:30, dayanak KESİN.
- "Servis mi, toplu taşıma mı?": toplu taşıma süresi TAHMİN etiketli.
- "Aracınız nerede?": kaydırıcı ile SİMÜLASYON konumu (gerçek GPS değil).

**3. Rezervasyon değişikliği.** E1-006 için "Binmeyeceğim" seçip **Kaydet ve planı yeniden çalıştır**. Aynısını E1-007 için
yapın. Beklenen: B durağının talebi 0 olur; S1-V01 artık yalnız A durağından 08:00'de alır, 15 km
(`tests/test_pipeline.py::test_reservation_change_updates_plan` aynı sonucu denetler).

**4. Şirket paneli.** Aynı `plan.json`'dan: şirket başına araç, planlanan yolcu (kesin / tahmini), doluluk, TL/gün, CO₂/gün;
bağımsız doğrulayıcı sonucu; rota tablosu ve çizimi; **Manifest (CSV)** (çalışan kimliği içermez).
**Günü simüle et**: kim bindi (SİMÜLASYON), araç başına binen/koltuk, ertesi iş günü için p̂ geri beslemesi.

**5. Tam ölçek (sentetik).** Sol menüde veri `sentetik` (870 çalışan, SENTETİK). Gösterilecekler:
- Çözücü `cw+ls / FEASIBLE` — sezgisel, "optimum" denmez.
- Karşılanamayan koltuklar tabloda gerekçesiyle: `TEK_BASINA_UYGUN_ROTA_YOK` uzak duraklarda rapor kuralı T−90 ile
  doğrudan servisin mümkün olmadığını gösterir (K-18) — gizlenmez, tasarruf sayılmaz.
- Panelin altında senaryo tablosu (`results/scenarios.md`): S0 sabit hat / S1 şirket içi / S2 izinli havuz (karşı-olgusal),
  rapordaki 12→10 ve 20→14 referanslarıyla; yalnız sabah sınırı.

**6. Kanıt.** Gerekirse terminalde:
```
.venv\Scripts\python -m servisnet validate runs\toy3\2026-12-08\planning_input.json runs\toy3\2026-12-08\plan.json
```
ve `docs/sdd/izlenebilirlik.md` (gereksinim → test → sonuç).

## Sık sorular için hazır cevaplar
- *Optimum mu?* toy3'te evet (tam sayım). 15–25 durakta MILP durumu ve gap'i `results/milp_vs_heuristic.md`. Tam ölçekte sezgisel; kanıt yok.
- *Veriler gerçek mi?* Hayır. Çalışan sayıları, binen ortalamaları ve ilçe payları rapordan; konumlar, süreler, günlük olaylar sentetik (`docs/VERI_SOZLUGU.md`).
- *Akşam?* Modellenmedi (K-10); aylık filo karşılaştırması sabah filosuyla sınırlı.
