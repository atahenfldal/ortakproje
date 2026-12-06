# Sorumluluklar

## Resmi dağılım (ara rapor bölüm 3, sunum s.7 — aynen)
| Ekip üyesi | Ekip | Sorumluluk | Madde |
|---|---|---|---|
| Ahmet Efe Demirci | EM | Problem tanımı ve kapsam, çalışan anketi ve analizi, Kano, pazar ve rekabet analizi | 1, 5c, 5d |
| Beyza Selvi | EM | Proje planı ve Gantt, Pareto ve balık kılçığı, SWOT/PEST, müşteri analizi, fizibilite, risk, Kalite Evleri | 2–4, 5a, 5b, 5e–5i |
| Atahan Güldal | BM | Veri setinin belirlenmesi, sentetik veri üretimi, talep tahmin modeli | 7 |
| Göktuğ Çuhadar | BM | Model taslağı ve çözüm yaklaşımı, rota modelinin kodlanması (MILP ve sezgisel) | 6, 8 |
| Ahmet Metin | BM | Arayüz demosu (çalışan uygulaması ve şirket paneli), IEEE SDD | 8, 9 |

## Fiilî geliştirme
İki geliştirici (A, B) ve bu repodaki koordinatör Claude Code oturumu. Bu oturumda bağımsız paketler alt agentlara
dosya sahipliğiyle verildi; entegrasyon ve testleri koordinatör yürüttü. Final raporundaki sorumluluk tablosu,
kimin neyi fiilen yaptığına göre ekip tarafından güncellenmelidir.

| Rol | Paketler | Gözden geçiren |
|---|---|---|
| A (veri tarafı) | sentetik veri, tahmin, rezervasyon akışı + çalışan ekranı, **bağımsız doğrulayıcı**, entegrasyon/demo | B |
| B (rota tarafı) | tam sayım, Clarke–Wright, MILP, süre matrisi, senaryolar + λ, **şirket paneli** + manifest, **SDD** | A |

## Dosya sahipliği (aynı dosyayı iki kişi/agent aynı anda yazmaz)
| Alan | Sahip |
|---|---|
| `src/servisnet/contract.py`, `examples/toy3/`, `docs/KARARLAR.md`, `docs/SOZLESME.md` | ortak — değişiklik iki onayla |
| `src/servisnet/{demand,data,forecast,validate,sim}/`, `pipeline.py`, `app/Home.py`, `app/pages/1_*` | A |
| `src/servisnet/{routing,geo,scenarios,report}/`, `app/pages/2_*`, `experiments/`, `docs/sdd/` | B |
| `src/servisnet/mobile/`, `src/servisnet/notify.py`, `app/mobile/`, `src/servisnet/routing/repair.py` | koordinatör (2026-12-06; teslimden sonra A: mobil/bildirim, B: onarım) |
