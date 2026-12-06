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
(planlar ilk açılışta yeniden hesaplanır; kaynak veri `examples\toy3` değişmez). Mobil sunucuyu `--fresh` ile başlatmak
aynı işi mobil taraf için yapar: rezervasyonlar veri klasöründen yeniden okunur, eski bildirimler silinir.

Demo saati **SİMÜLASYON**'dur: rezervasyon kesiminden (servis gününden önceki akşam 20:00) bir saat önceye sabitlenir;
demo hangi gün yapılırsa yapılsın aynı kurallar geçerlidir.

## Akış
İki terminal açın (ikisi de repo kökünde):
```
.venv\Scripts\python -m servisnet app
```
```
.venv\Scripts\python -m servisnet mobile --data toy3 --fresh
```
Tarayıcıda iki sekme: `http://localhost:8501` (Streamlit: giriş + şirket paneli) ve `http://localhost:8600/ikili`
(iki telefon). Demo boyunca çalışan değişikliklerini **telefonlardan** yapın; Streamlit'te yalnız panel ve giriş sayfasını
gösterin (iki istemciden aynı anda yazmak önerilmez).

**1. Giriş sayfası (toy3).** Sol menüde veri `toy3`. Gösterilecekler:
- Planın özeti: 2 araç, 9 koltuk; çözücü `exact_small / OPTIMAL` (tam sayım, kanıtlı); doğrulayıcı 0 ihlal.
- Etiket açıklaması: KESİN, TAHMİN, HESAPLANAN, SİMÜLASYON, SENTETİK.
- Söz: "Planlanan koltuk = kesin rezervasyon + yanıt vermeyenler için geçmişten tahmin; bir kişi iki kez sayılmaz."

**2. Mobil uygulama (iki telefon: sol E1-006, sağ E1-001; ikisi aynı araçta).**
- **Yarın** sekmesi: bilet kartı — E1-006 Durak B, alış 08:10 → Maslak 08:30, 20 dk yolculuk (en fazla 30),
  "Kesin rezervasyon" rozeti, araç doluluğu 5/24; E1-001 Durak A, alış 07:58. Altta servis–toplu taşıma karşılaştırması
  (toplu taşıma kaba tahmin; ⓘ formülü açar).
- **Aracım** sekmesi: güzergâh şeması; ▶ ile simüle konum (sağda alışa kalan dakika); gerçek GPS değil.
- Durum çubuğundaki **DEMO** düğmesi: demo saati, veri türü, konum/bildirim simülasyonu ve etiketlerin anlamı tek
  panelde. Jüri "bu gerçek mi?" diye sorarsa buradan gösterin.

Aynı bilgiler Streamlit'teki **Çalışan uygulaması** sayfasında da var (yedek):
- Planınız: durak B, alış 08:10, Maslak'a varış (ETA) 08:30, dayanak KESİN.
- "Servis mi, toplu taşıma mı?": toplu taşıma süresi TAHMİN etiketli.
- "Aracınız nerede?": kaydırıcı ile SİMÜLASYON konumu (gerçek GPS değil).

**3. Rezervasyon değişikliği ve bildirim (telefonlardan).** Sol telefonda (E1-006) "Binmeyeceğim" → **Kaydet**. Sol
telefona "Değişikliğiniz plana işlendi" bildirimi düşer; sağ telefon (E1-001) bildirim **almaz**, çünkü B'de hâlâ E1-007
var ve E1-001'in saati değişmedi (yalnız araçtaki koltuk 5 → 4). Üstteki kutuya sol telefon için `E1-007` yazıp **Aç**,
aynı iptali yapın: B durağı rotadan çıkar, sağ telefona birkaç saniye içinde "Planınız değişti: alış 07:58 → 08:00"
bildirimi gelir. Söz: "Kesimden önceki değişiklik planı onarır; yalnız etkilenen aracın kesin yolcuları bildirim alır,
diğer araçlar değişmez (K-24). Tam çözüm kesimde bir kez çalışır." Kanıt: `results/plan_stability.md`
(`tests/test_mobile.py::test_reservation_repairs_plan_and_notifies_only_affected`).

Streamlit yedeği: E1-006 için "Binmeyeceğim" seçip **Kaydet ve planı güncelle**. Aynısını E1-007 için
yapın. Beklenen: B durağının talebi 0 olur; S1-V01 artık yalnız A durağından 08:00'de alır, 15 km
(`tests/test_pipeline.py::test_reservation_change_updates_plan` aynı sonucu denetler).

**4. Şirket paneli.** Streamlit sekmesini yenileyin; telefonlardaki değişiklik aynı `plan.json`'dan görünür (yöntem
`repair`, doğrulayıcı 0 ihlal): şirket başına araç, planlanan yolcu (kesin / tahmini), doluluk, TL/gün, CO₂/gün;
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
- *Bu gerçek bir mobil uygulama mı?* Telefon görünümlü bir web istemcisi ve yerel API; raporda söz verilen "arayüz demosu"
  (R 3). Mağazaya çıkacak uygulama, kimlik doğrulama ve gerçek push üretim mimarisinde (SDD 5.11, K-25).
- *Bir kişi iptal edince herkesin saati değişir mi?* Hayır: kesim öncesi değişiklik planı onarır, yalnız o aracın saatleri
  değişebilir (K-24, `results/plan_stability.md`).
- *Optimum mu?* toy3'te evet (tam sayım). 15–25 durakta MILP durumu ve gap'i `results/milp_vs_heuristic.md`. Tam ölçekte sezgisel; kanıt yok.
- *Veriler gerçek mi?* Hayır. Çalışan sayıları, binen ortalamaları ve ilçe payları rapordan; konumlar, süreler, günlük olaylar sentetik (`docs/VERI_SOZLUGU.md`).
- *Akşam?* Modellenmedi (K-10); aylık filo karşılaştırması sabah filosuyla sınırlı.
