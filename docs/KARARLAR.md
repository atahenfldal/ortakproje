# Karar günlüğü

Durum: **KARAR** = uygulanıyor; **VARSAYIM** = belgede yok, parametre olarak açık; **EM-GİRDİ** = EM ekibinden değer bekleniyor.
R = ara rapor (docs/kaynak/ara_rapor.txt), S = ara sunum slaytı.

| Kod | Konu | Karar | Dayanak | Durum |
|---|---|---|---|---|
| K-01 | Sözleşme | `contract.py` v0.1 + `examples/toy3` | — | KARAR |
| K-02 | Doğrudan süre dᵢ | Binilen duraktan `M`'ye, rotayla aynı sabah matrisinden. Araç içi süre = varış − alış; yürüme hariç | R 6.4 ("duraktan Maslak'a", s₀ₖ−sᵢₖ ≤ 1,5dᵢ). S 4 "evinden", R 1.5 "bulunduğu noktadan" der; SDD'de not edildi | KARAR |
| K-03 | Çizelge | Beklemesiz sürüş, varış = araçtaki grupların en erken pencere sonu − emniyet payı. Durakta bekleme 0 dk, emniyet payı 0 dk | Belgede yok | VARSAYIM |
| K-04 | Maliyet | Amaç günlük TL: f_k = aylık ücret/22 (R 6.4) + km × 50,48 TL/km (İBB tarifesi, R 5.d) + λ×CO₂. Aylık filo = dönemdeki en yüksek günlük araç sayısı × aylık ücret, **ayrı tabloda** | R 6.4, 5.d, 5.f | f_k KARAR; km bedeli **EM-GİRDİ** (çift sayım riski) |
| K-05 | λ | Temel koşu λ = 0; duyarlılık ızgarası {0, 1, 2, 5, 10, 50} TL/kg; toy'da 2 TL/kg örnek | R 6.4 (değer yok) | VARSAYIM / EM-GİRDİ |
| K-06 | Süre/mesafe | Yerel sentetik matris: kuş uçuşu × 1,35 kıvrım; sabah hızı 22 km/sa; Boğaz geçişinde +15 dk. "SENTETIK" etiketli. OSRM verisi yok | R 6.8 OSRM vaat eder; internetsiz demo şartı | VARSAYIM |
| K-07 | Rezervasyon | Kesim D−1 20:00. Son durum tek kova: EVET=1, HAYIR=0, CEVAP_YOK=p̂. Koltuk = kesin + ⌈Σp̂⌉ (grup başına). Kesimden sonraki değişiklik o planı etkilemez | R 6.6 (saat yok) | Kural KARAR, saat VARSAYIM |
| K-08 | Tahmin | M0: p̂ₑ = çalışanın D'den önceki *cevap vermediği* günlerdeki biniş oranı, şirket oranına α=5 ile çekilir. Girdi yalnız `date < D` | R 6.6, kullanıcı şartı "basit geçmiş ortalaması" | KARAR |
| K-09 | Paylaşım | Varsayılan: izin listeleri boş → Ş1 ve Ş2 aynı araçta olamaz (Ş2 yalnız grup şirketleri). Havuz senaryosu S2 = "karşı-olgusal karşılıklı izin" etiketli ayrı koşu | R 2, 5 tablo (form s.17) | KARAR |
| K-10 | Kapsam | Yalnız sabah. Ş2'nin 17:45/19:00 dönüşleri modellenmedi → aylık tasarruf iddiası "sabah filosu" ile sınırlı | R 5.f | KARAR |
| K-11 | Doğrulayıcı bağımsızlığı | `validate/` `routing/`'i import etmez (test denetler); kısıtları belgeden ayrı okur | Kullanıcı şartı | KARAR |
| K-12 | Çözücüler | Tam sayım (≤8 ziyaret, kanıtlı optimum); Clarke–Wright açık rota + 2-opt/relocate/swap (sezgisel); MILP = R 6.4 modeli, OR-Tools SCIP. Gurobi kullanılmıyor (jüri makinesinde lisans). ALNS ve OR-Tools Routing uygulanmıyor. Tabu arama uygulandı (`--method tabu`, `routing/tabu.py`, R 6.5); varsayılan yöntem `cw` | R 6.5, 6.8; `results/milp_vs_heuristic.md` | KARAR |
| K-13 | Sabit sistem tabanı (S0) | Gerçek hat verisi yok → kayıtlı çalışanların varsayılan duraklarından açısal süpürme ile Ş1 12, Ş2 20 hat; her gün tüm duraklar | R 5 tablo (12 / 20 hat) | VARSAYIM / EM-GİRDİ |
| K-14 | Garaj boş gidişi | R 6.4 kısıt 3 "ayrıca eklenir" diyor ama garaj konumu yok → hesaplanmıyor, raporda kapsam dışı yazılır | R 6.4 | EM-GİRDİ |
| K-15 | Gün etkisi | İBB M2 istasyon verisi [34] repoda yok → `data/reference/day_multipliers.csv` VARSAYIM deseni (Pzt 0,92, Sa 1,06, Ça 1,06, Pe 1,04, Cu 0,92; ort. 1). Gerçek veri gelirse aynı dosya değiştirilir | R 7.3 adım 3, R 5 tablo (Ş1 "Pzt-Cuma yarı boş"), [3] | VARSAYIM |
| K-16 | Arayüz | Tek Python paketi + Streamlit (iki sayfa, aynı `plan.json`); harita karosu yok (internet gerektirir) | Kullanıcı şartı: internetsiz demo | KARAR |

## Entegrasyonda eklenen kararlar (koordinatör)

| Kod | Konu | Karar | Dayanak | Durum |
|---|---|---|---|---|
| K-17 | Sezgisel ayrıntısı | CW + yerel arama operatörleri: 2-opt, relocate, swap, rota boşaltma, 2-opt\* (rotalar arası kuyruk değişimi), çıkarma zinciri. Ardından süre sınırına kadar çok başlangıç (tasarruf sırası ±%15 karıştırılmış, μ ∈ {0,6 … 1,4}); en iyi (karşılanamayan koltuk, amaç) tutulur | `results/milp_vs_heuristic.md`; MILP kıyasında tek başlangıçla 25 duraklı örnekte %16,5 fark vardı, çok başlangıçla kapandı | KARAR |
| K-18 | Uzak durak – T−90 çatışması | K-06 ile bazı Anadolu yakası duraklarının (Kartal, Sancaktepe, Maltepe; sentetik) doğrudan süresi pencerenin izin verdiğini aşar → tek başına bile uygun rota yok, `TEK_BASINA_UYGUN_ROTA_YOK` ile görünür. K-06 değiştirilmedi: ortalama doğrudan süre 40,8 dk + yürüme 5,5 dk, anketteki 56 dk kapıdan kapıya ortalamasıyla uyumlu (R 5.c) | `python -m servisnet plan --data sentetik`, `docs/VERI_SOZLUGU.md` | KARAR; kuralın uzak ilçelerde nasıl uygulanacağı **EM-GİRDİ** |
| K-19 | Senaryo varyantı T−150 | Karşılaştırma tüm talebi taşıyabilsin diye ek varyant: yalnız ilk alış sınırı T−150 (1,5 kat ve pencereler aynı). Rapor kurallı satır ayrıca gösterilir; tasarruf yalnız her gün tüm talebi karşılayan satırda | Kullanıcı şartı: yolcu düşürerek tasarruf sayma | VARSAYIM |
| K-20 | Yuvarlamanın etkisi (K-07) | Grup başına ⌈Σp̂⌉ son 22 günde günde 126,7 boş planlı koltuk, 7,7 açık koltuk verir; en yakın tam sayıya yuvarlama 16,6 boş, 45,5 açık. Temkinli kural tutuldu (rapor R4: "yedek kapasite") | `results/rounding_compare.md` (`python scripts/rounding_compare.py`), `results/forecast_eval.md` | KARAR; servis düzeyi hedefi **EM-GİRDİ** |
| K-21 | Varsayılan sezgisel | Tabu arama (R 6.5) uygulandı, varsayılan yapılmadı: aynı sürede 5 gün × 3 senaryo × 20/60 sn kıyasında önceden konan kural (hiçbir eşleşmede kötü değil, aynı talep, iyileşme > tohum gürültüsü) sağlanmadı. Tabu km'yi kısaltır ama araç sayısını CW+LS kadar düşüremez (40 eşleşmenin 13'ünde +1 araç); havuz senaryosunda 10/10 daha ucuz. Varsayılan `cw`, tabu `--method tabu` | `results/heuristics_compare.md`, `results/scenarios_tabu.md`, `results/milp_vs_heuristic.md` | KARAR |
| K-22 | Senaryo tablosunda tohum | Süre sınırlı sezgisel tohuma duyarlı (aynı gün ~%1); aylık filo = 10 günün en yüksek araç sayısı olduğundan tek koşu ±1 araç oynatabilir. Her gün ve senaryo 3 tohumla (0, 1, 2) ayrı ayrı 20 sn çözülür; en az karşılanamayan, sonra en düşük amaçlı plan seçilir (= 60 sn'lik çok başlangıç). Tek tohumla sonuç tabloda ayrıca gösterilir | `results/scenarios.md` "Tohum duyarlılığı", `results/heuristics_compare.md` | KARAR |
| K-23 | MILP kanıt kapsamı | 60 sn'de kapanmayan 7 alt örnek 600 sn SCIP (CW ipucuyla) ve HiGHS (ipucusuz; OR-Tools 9.15 + HiGHS 1.12'de `SetHint` süreci çökertti) ile yeniden çözüldü: 1'i kapandı (CW optimum), 6'sı kapanmadı (SCIP alt sınırı %0,03–5,1 yükseldi, HiGHS çözüm bulamadı). Toplam 12'nin 6'sında optimum kanıtlı; kalan 6'da CW farkı yalnız üst tahmin olarak raporlanır. Daha sıkı model (ör. küme bölme / sütun üretimi) kapsam dışı | `results/milp_long.md` (`python -m servisnet experiment milp-long`) | KARAR |
