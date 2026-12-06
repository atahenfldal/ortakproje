"""Deneyler (her tablo tek komutla yeniden üretilir; çıktı results/).

  python -m servisnet experiment scenarios   S0 sabit / S1 şirket içi dinamik / S2 izinli havuz (karşı-olgusal)
  python -m servisnet experiment lambda      λ duyarlılığı (S1)
  python -m servisnet experiment milp        15/20/25 duraklı alt örneklerde MILP ve Clarke–Wright
  python -m servisnet experiment milp-long   60 sn'de kapanmayan alt örnekler 600 sn, SCIP ve HiGHS
  python -m servisnet experiment milp-exact  rota sayımı + küme bölme: alt örneklerin kesin optimumu, CW'nin gerçek farkı
  python -m servisnet experiment forecast    tahmin yöntemlerinin ileri tarihli değerlendirmesi

Değerlendirme günleri: sentetik geçmişin son N iş günü. Her gün D için talep yalnız D'den önceki
geçmiş + D'nin kesimden önceki bildirimlerinden kurulur (sızıntı yok); üç senaryo AYNI talebi taşır.
"""
from __future__ import annotations

import random
import subprocess
import time
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd

from servisnet.contract import PlanningInput
from servisnet.dataset import Dataset, load_dataset
from servisnet.demand.build_input import build_planning_input, sub_matrix
from servisnet.pipeline import REPO, dataset_dir
from servisnet.report.metrics import company_kpis, route_table
from servisnet.routing.evaluate import Evaluator
from servisnet.routing.solve import solve
from servisnet.scenarios.baseline_fixed import build_fixed_lines, evaluate_fixed

RESULTS = REPO / "results"
MONTHLY_NOW = {"S1": 1_440_000, "S2": 2_660_000, "TOPLAM": 4_100_000}          # rapor 5.f tablo
FLEET_NOW = {"S1": 12, "S2": 20, "TOPLAM": 32}
FLEET_REF = {"S1": 10, "S2": 14, "TOPLAM": 24}                          # fizibilite tahmini (rapor 5.f)


def _git_rev() -> str:
    try:
        rev = subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], cwd=REPO, text=True).strip()
        dirty = subprocess.check_output(["git", "status", "--porcelain", "--untracked-files=no", "--", "src"],
                                        cwd=REPO, text=True).strip()
        return rev + ("+commit edilmemiş değişiklik" if dirty else "")
    except Exception:
        return "?"


def _header(title: str, cmd: str) -> str:
    return (f"# {title}\n\nKomut: `{cmd}` · veri: sentetik (seed 496) · kod: `{_git_rev()}` · "
            f"üretildi: {datetime.now().astimezone().isoformat(timespec='seconds')}\n\n")


def eval_dates(ds: Dataset, n: int) -> list[date]:
    ds_dates = sorted({date.fromisoformat(x) for x in ds.history["date"].unique()})
    return ds_dates[-n:]


def day_input(ds: Dataset, d: date, scenario: str = "S1_sirket_ici") -> tuple[PlanningInput, pd.DataFrame]:
    from servisnet.forecast.baseline import p_hat_m0

    h = ds.history
    day = h[h["date"] == d.isoformat()]
    tz = ds.cutoff.tzinfo
    cutoff = datetime.combine(d - timedelta(days=1), datetime.min.time(), tz).replace(hour=20)
    stamp = (cutoff - timedelta(hours=1)).isoformat()
    noticed = day[day["pre_notice"].isin(["EVET", "HAYIR"])]
    res = pd.DataFrame({"employee_id": noticed["employee_id"], "service_date": d.isoformat(),
                        "status": noticed["pre_notice"], "stop_id": noticed["notice_stop_id"], "updated_at": stamp})
    p_hat = p_hat_m0(h, d, ds.employees)
    inp = build_planning_input(instance_id=f"sentetik-{d.isoformat()}", service_date=d, cutoff=cutoff,
                               employees=ds.employees, origins=ds.origins, reservations=res, p_hat=p_hat,
                               stops=ds.stops, matrix=ds.matrix, config=ds.config)
    inp = inp.model_copy(update={"scenario": scenario})
    realized = day[day["boarded"].astype(int) == 1][["employee_id", "company_id", "origin_stop_id"]]
    return inp, realized


RELAXED_OFFSET_MIN = 150.0   # VARSAYIM: yalnız ilk alış sınırı gevşetilir (rapor T−90); 1,5×d ve pencereler aynı


def relaxed(inp: PlanningInput) -> PlanningInput:
    """Uzak durakların (doğrudan süre > pencerenin izin verdiği) taşınabilmesi için ilk alış ≥ T−150."""
    return inp.model_copy(update={"params": inp.params.model_copy(update={"earliest_pickup_offset_min": RELAXED_OFFSET_MIN}),
                                  "scenario": f"{inp.scenario}_T150"})


def pooled(inp: PlanningInput) -> PlanningInput:
    d = inp.model_dump(mode="json")
    ids = [c["company_id"] for c in d["companies"]]
    for c in d["companies"]:
        c["pool_partners"] = [x for x in ids if x != c["company_id"]]
    d["scenario"] = "S2_izinli_havuz_KARSI_OLGUSAL" + ("_T150" if d["params"]["earliest_pickup_offset_min"] > 90 else "")
    d["notes"] = d.get("notes", []) + ["KARŞI-OLGUSAL: Ş2 gerçekte paylaşıma kapalıdır (rapor 5 tablo, form s.17)."]
    return PlanningInput.model_validate(d)


def _validate(inp, plan) -> int:
    from servisnet.validate.checker import validate_plan

    return len(validate_plan(inp, plan).violations)


def _shortfall(ds: Dataset, inp: PlanningInput, plan, realized: pd.DataFrame) -> dict[str, int]:
    """Şirket başına: gerçekleşen biniş − plandaki koltuk (grup bazında, pozitif kısım) — tahmin hatasının plana etkisi."""
    flex = ds.employees.set_index("employee_id")["flex_class"]
    served: dict[tuple, int] = {}
    groups = {g.group_id: g for g in inp.demand_groups}
    for r in plan.routes:
        for v in r.visits:
            g = groups[v.group_id]
            k = (g.stop_id, g.company_id, g.flex_class)
            served[k] = served.get(k, 0) + v.seats
    real = realized.assign(flex=realized["employee_id"].map(flex)).groupby(["origin_stop_id", "company_id", "flex"]).size()
    out: dict[str, int] = {}
    for k, n in real.items():
        out[k[1]] = out.get(k[1], 0) + max(0, int(n) - served.get(k, 0))
    return out


def scenarios(n_days: int = 10, method: str = "cw", time_limit_s: float = 20.0, seeds=(0, 1, 2)) -> pd.DataFrame:
    """Çıktı: results/scenarios{sfx}.md ve scenarios_daily{sfx}.csv; sfx = "" (cw, panelin okuduğu) ya da "_<yöntem>"."""
    ds = load_dataset(dataset_dir("sentetik"))
    lines = build_fixed_lines(ds)
    rows = []
    seed_rows = []
    for d in eval_dates(ds, n_days):
        inp, realized = day_input(ds, d)
        f = evaluate_fixed(ds, inp, lines)
        for cid, m in f.items():
            rows.append({"gun": d.isoformat(), "senaryo": "S0_sabit_hat", "sirket": cid, **m, "ihlal": None,
                         "acikta_kalan": None, "cozum_sn": 0.0, "durum": "SABIT"})
        tot = {k: sum(m[k] for m in f.values()) for k in ("arac", "koltuk", "yolcu", "km", "maliyet_tl", "co2_kg", "amac_tl",
                                                           "koltuk_asimi", "yuzde90_asan_hat", "karsilanamayan", "t90_oncesi_hat")}
        rows.append({"gun": d.isoformat(), "senaryo": "S0_sabit_hat", "sirket": "TOPLAM", **tot,
                     "doluluk": tot["yolcu"] / tot["koltuk"], "max_sure_orani": max(m["max_sure_orani"] for m in f.values()),
                     "sure_orani_1_5_asan_durak_payi": None, "ihlal": None, "acikta_kalan": None, "cozum_sn": 0.0, "durum": "SABIT"})
        for scen, sinp in (("S1_sirket_ici", inp), ("S1_sirket_ici_T150", relaxed(inp)),
                           ("S2_izinli_havuz_KARSI_OLGUSAL_T150", pooled(relaxed(inp)))):
            t0 = time.perf_counter()
            # Süre sınırlı sezgisel tohuma duyarlıdır (results/heuristics_compare.md: günde ~%0,8); aylık filo tek bir
            # şanssız koşuya bağlı kalmasın diye her tohum ayrı çözülür, (karşılanamayan, amaç) en iyisi seçilir.
            cands = []
            for sd in seeds:
                pl = solve(sinp, method, time_limit_s=time_limit_s, seed=sd)
                uns = sum(u.seats for u in pl.unserved)
                cands.append((uns, pl.objective_tl, sd, pl))
                seed_rows.append({"gun": d.isoformat(), "senaryo": scen, "tohum": sd, "karsilanamayan": uns,
                                  "amac_tl": pl.objective_tl, "arac": pl.totals.vehicles,
                                  **{f"arac_{c.company_id}": sum(1 for r in pl.routes if c.company_id in r.company_ids)
                                     for c in sinp.companies}})
            cands.sort(key=lambda x: (x[0], x[1], x[2]))
            plan = cands[0][3]
            dt = time.perf_counter() - t0
            nviol = _validate(sinp, plan)
            short = _shortfall(ds, sinp, plan, realized)
            k = company_kpis(sinp, plan).set_index("sirket")
            rt = route_table(sinp, plan)
            for c in sinp.companies:
                kk = k.loc[c.name]
                mine = rt[rt["sirket"].str.contains(c.company_id)]
                rows.append({"gun": d.isoformat(), "senaryo": scen, "sirket": c.company_id, "arac": int(kk["arac"]),
                             "koltuk": float(kk["koltuk"]), "yolcu": int(kk["planlanan_yolcu"]), "doluluk": float(kk["doluluk"]),
                             "km": float(kk["km"]), "maliyet_tl": float(kk["maliyet_tl_gun"]), "co2_kg": float(kk["co2_kg_gun"]),
                             "amac_tl": float(kk["maliyet_tl_gun"]) + sinp.params.lambda_tl_per_kg_co2 * float(kk["co2_kg_gun"]),
                             "koltuk_asimi": 0, "yuzde90_asan_hat": 0,
                             "max_sure_orani": float(mine["en_buyuk_sure_orani"].max()) if len(mine) else 0.0,
                             "sure_orani_1_5_asan_durak_payi": 0.0, "karsilanamayan": int(kk["karsilanamayan"]),
                             "ihlal": nviol, "acikta_kalan": short.get(c.company_id, 0), "cozum_sn": round(dt, 2), "durum": plan.solver_status, "tohum": cands[0][2],
                             "arac_tipleri": ",".join(sorted(r.type_id for r in plan.routes if c.company_id in r.company_ids))})
            t = plan.totals
            seats_tot = sum(next(x.seats for x in sinp.vehicle_types if x.type_id == r.type_id) for r in plan.routes)
            pax = sum(v.seats for r in plan.routes for v in r.visits)
            rows.append({"gun": d.isoformat(), "senaryo": scen, "sirket": "TOPLAM", "arac": t.vehicles, "koltuk": seats_tot,
                         "yolcu": pax, "doluluk": pax / seats_tot if seats_tot else 0.0, "km": t.distance_km,
                         "maliyet_tl": t.cost_tl, "co2_kg": t.co2_kg, "amac_tl": t.objective_tl, "koltuk_asimi": 0,
                         "yuzde90_asan_hat": 0, "max_sure_orani": float(rt["en_buyuk_sure_orani"].max()) if len(rt) else 0.0,
                         "sure_orani_1_5_asan_durak_payi": 0.0, "karsilanamayan": sum(u.seats for u in plan.unserved),
                         "ihlal": nviol, "acikta_kalan": sum(short.values()), "cozum_sn": round(dt, 2), "durum": plan.solver_status, "tohum": cands[0][2],
                         "arac_tipleri": ",".join(sorted(r.type_id for r in plan.routes))})
        print(d, "tamam", flush=True)
    df = pd.DataFrame(rows)
    RESULTS.mkdir(exist_ok=True)
    sfx = "" if method == "cw" else f"_{method}"
    df.to_csv(RESULTS / f"scenarios_daily{sfx}.csv", index=False)
    sdf = pd.DataFrame(seed_rows)
    sdf.to_csv(RESULTS / f"scenarios_seeds{sfx}.csv", index=False)
    _write_scenarios_md(ds, df, n_days, method, sfx, sdf, seeds, time_limit_s)
    return df


def _monthly_fleet(ds: Dataset, df: pd.DataFrame, scen: str, cid: str) -> tuple[int, float]:
    """Aylık filo = değerlendirme günlerindeki en yüksek günlük araç sayısı (tip bazında) × aylık ücret (K-04)."""
    fee = {t.type_id: t.fixed_cost_tl_per_day * 22 for t in ds.config.vehicle_types}
    sub = df[(df.senaryo == scen) & (df.sirket == cid)]
    if scen == "S0_sabit_hat":
        n = int(sub["arac"].max())
        return n, float(MONTHLY_NOW[cid])
    peak: dict[str, int] = {}
    for s in sub["arac_tipleri"].fillna(""):
        c: dict[str, int] = {}
        for t in [x for x in s.split(",") if x]:
            c[t] = c.get(t, 0) + 1
        for t, n in c.items():
            peak[t] = max(peak.get(t, 0), n)
    return int(sub["arac"].max()), sum(n * fee[t] for t, n in peak.items())


SCEN_LABEL = {
    "S0_sabit_hat": "S0 sabit hat (bugünkü sistemin kurgusu)",
    "S1_sirket_ici": "S1 şirket içi dinamik — rapor kuralları (T−90)",
    "S1_sirket_ici_T150": "S1 şirket içi dinamik — ilk alış T−150 (VARSAYIM)",
    "S2_izinli_havuz_KARSI_OLGUSAL_T150": "S2 izinli havuz, KARŞI-OLGUSAL — ilk alış T−150",
}


def _seed_section(sdf: pd.DataFrame, seeds) -> list[str]:
    """Tohum duyarlılığı: seçim kuralının aylık filoya (en çok günlük araç) etkisi."""
    out = ["\n## Tohum duyarlılığı\n",
           f"Aynı gün ve senaryo {len(seeds)} tohumla çözüldü. 'Tek tohum (0)' sütunu, seçim yapılmasaydı (yalnız tohum 0) "
           "en çok günlük araç sayısının ne olacağını gösterir; aylık filo bu sayıyla hesaplandığı için tasarruf satırı doğrudan "
           "etkilenir. Yayılım = aynı gün tohumlar arasındaki en büyük − en küçük amaç (yalnız karşılanamayan koltuğu eşit olanlar).\n",
           "| Senaryo | Şirket | En çok araç: tek tohum (0) | En çok araç: seçilen | Araç sayısı tohuma göre değişen gün | "
           "Ort. amaç yayılımı TL/gün | En büyük yayılım TL/gün |",
           "|---|---|---|---|---|---|---|"]
    names = {"S1": "Ş1", "S2": "Ş2"}
    comps = sorted(c[5:] for c in sdf.columns if c.startswith("arac_"))
    for scen in [s for s in SCEN_LABEL if s in set(sdf.senaryo)]:
        g = sdf[sdf.senaryo == scen]
        best = g.sort_values(["karsilanamayan", "amac_tl", "tohum"]).groupby("gun").head(1)
        spread = []
        for _, x in g.groupby("gun"):
            x = x[x.karsilanamayan == x.karsilanamayan.min()]
            spread.append(x.amac_tl.max() - x.amac_tl.min())
        for cid in comps:
            col = f"arac_{cid}"
            s0 = g[g.tohum == seeds[0]][col].max()
            changed = int((g.groupby("gun")[col].nunique() > 1).sum())
            out.append(f"| {SCEN_LABEL[scen]} | {names.get(cid, cid)} | {int(s0)} | {int(best[col].max())} | {changed} | "
                       f"{sum(spread) / len(spread):,.0f} | {max(spread):,.0f} |")
    return out


def _write_scenarios_md(ds: Dataset, df: pd.DataFrame, n_days: int, method: str, sfx: str = "",
                        sdf: pd.DataFrame | None = None, seeds=(0,), time_limit_s: float = 20.0) -> None:
    names = {"S1": "Ş1", "S2": "Ş2", "TOPLAM": "**İki şirket**"}
    scens = list(SCEN_LABEL)
    out = [_header("Senaryo karşılaştırması (yalnız sabah)" + (f" — yöntem {method}" if sfx else ""),
                   "python -m servisnet experiment scenarios" + (f" --method {method}" if sfx else ""))]
    out.append(f"Değerlendirme: son {n_days} iş günü ({df.gun.min()} – {df.gun.max()}). Her gün dört senaryo **aynı** talebi taşır "
               "(kesin rezervasyon + yanıtsızlar için ⌈Σp̂⌉ tahmini koltuk, K-07). Dinamik planlar `" + method +
               "` (Clarke–Wright + yerel arama + çok başlangıç" + (" + tabu arama" if method == "tabu" else "") + "; kanıt yok → FEASIBLE) ile çözüldü; her gün ve senaryo "
               f"{len(seeds)} tohumla ({', '.join(map(str, seeds))}) ayrı ayrı {time_limit_s:g} sn çözülüp en az karşılanamayan koltuk, "
               "sonra en düşük amaçlı plan seçildi (bkz. 'Tohum duyarlılığı'); seçilen her plan bağımsız doğrulayıcıdan geçti.\n")
    out.append("| Şirket | Senaryo | Ort. araç/gün | En çok araç | Ort. planlı yolcu | Ort. doluluk | Ort. km/gün | "
               "Ort. maliyet TL/gün | Ort. CO₂ kg/gün | En büyük süre oranı | Karşılanamayan koltuk (toplam) | Doğrulayıcı ihlali | Açıkta kalan (gerçekleşen > plan) |")
    out.append("|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    for cid in ("S1", "S2", "TOPLAM"):
        for s in scens:
            x = df[(df.sirket == cid) & (df.senaryo == s)]
            if x.empty:
                continue
            viol = "—" if s == "S0_sabit_hat" else int(x["ihlal"].sum())
            short = "—" if s == "S0_sabit_hat" else int(x["acikta_kalan"].sum())
            out.append(f"| {names[cid]} | {SCEN_LABEL[s]} | {x.arac.mean():.1f} | {int(x.arac.max())} | {x.yolcu.mean():.1f} | {x.doluluk.mean():.0%} | "
                       f"{x.km.mean():.0f} | {x.maliyet_tl.mean():,.0f} | {x.co2_kg.mean():.0f} | {x.max_sure_orani.max():.2f} | "
                       f"{int(x.karsilanamayan.sum())} | {viol} | {short} |")
    out.append("\nHavuz satırlarında şirket sütunları o şirketin yolcusunu taşıyan araç sayısıdır (paylaşılan araç iki şirkette de sayılır); "
               "maliyet ve CO₂ yolcu payına göre bölünür. Toplam araç 'İki şirket' satırındadır.\n")
    s0 = df[(df.senaryo == "S0_sabit_hat") & (df.sirket != "TOPLAM")]
    out.append("\nS0 notu: sabit hatlarda 1,5 kat kuralı yoktur; 1,5'i aşan durak payı ortalama "
               f"{s0.sure_orani_1_5_asan_durak_payi.mean():.0%}, ilk alışı T−90'dan önce olan hat sayısı ortalama "
               f"{s0.t90_oncesi_hat.mean():.1f}; %90 konfor sınırını aşan hat ortalama {s0.yuzde90_asan_hat.mean():.1f}, "
               f"fiziksel koltuğu aşan yolcu toplamı {int(s0.koltuk_asimi.sum())}.\n")

    out.append("## Aylık sabah filosu ve rapordaki referans\n")
    out.append("Filo ihtiyacı = değerlendirme günlerindeki en yüksek günlük araç sayısı (tip bazında) × aylık ücret (K-04). "
               "**Tasarruf yalnız her gün bütün talebi karşılayan senaryo için** hesaplanır; yolcu düşürerek elde edilen azalma tasarruf sayılmaz.\n")
    out.append("| Şirket | Senaryo | Bugünkü filo (rapor) | Fizibilite tahmini (rapor 5.f) | Gereken araç | Aylık filo TL | Bugünkü aylık TL (rapor) | Fark | Not |")
    out.append("|---|---|---|---|---|---|---|---|---|")
    for cid in ("S1", "S2", "TOPLAM"):
        for s in scens[1:]:
            x = df[(df.sirket == cid) & (df.senaryo == s)]
            if x.empty:
                continue
            n, m = _monthly_fleet(ds, df, s, cid)
            all_served = int(x.karsilanamayan.sum()) == 0 and int(x.ihlal.sum()) == 0
            if cid == "TOPLAM" and not s.startswith("S2"):
                continue
            if all_served and s.startswith("S1"):
                diff = f"{(m - MONTHLY_NOW[cid]) / MONTHLY_NOW[cid]:+.1%}"
                note = "her gün tüm talep karşılandı"
            elif s.startswith("S2"):
                diff = "—"
                note = ("toplam havuz filosu; bugünkü iki filo 32 araç" if cid == "TOPLAM" else
                        "paylaşılan araç her iki şirkette sayılır; aylık ücret bölüşümü sözleşme konusu (EM)")
            else:
                diff = "hesaplanmadı"
                note = f"{int(x.karsilanamayan.sum())} koltuk karşılanamadı"
            out.append(f"| {names[cid]} | {SCEN_LABEL[s]} | {FLEET_NOW[cid]} | {FLEET_REF[cid]} | {n} | {m:,.0f} | {MONTHLY_NOW[cid]:,.0f} | {diff} | {note} |")
    out.append("")
    out.append("## Okuma notları ve sınırlar\n")
    out.append("- **Yalnız sabah** modellendi (K-10). Ş2'nin 17:45 ve 19:00 dönüşleri modellenmediği için aylık filo ve fark "
               "sabah filosu ile sınırlıdır; akşam iki dalga ayrı araç isterse gerçek filo ihtiyacı daha yüksek olabilir.")
    out.append("- **Rapor kuralları (T−90) ile uzak duraklar:** K-06 süre varsayımıyla bazı Anadolu yakası duraklarının Maslak'a doğrudan süresi "
               "pencerenin izin verdiğini aşar (ör. sabit pencerede > 90 dk); bu gruplar tek başına bile uygun rota bulamaz "
               "(`TEK_BASINA_UYGUN_ROTA_YOK`). Bu bir çözücü hatası değil, kural ile coğrafyanın çatışmasıdır. T−150 satırları "
               "yalnız ilk alış sınırını gevşetir (VARSAYIM); 1,5 kat ve pencere kuralları aynıdır. EM kararı gerekir.")
    out.append("- S0 sabit hatlar gerçek hat verisi olmadan yeniden kurgulandı (K-13); her hat her gün bütün duraklarına gider.")
    out.append("- Km bedeli (50,48 TL/km) ve aylık ücret/22 birlikte kullanıldı; EM onayı bekleniyor (K-04). λ = 0 (K-05).")
    out.append("- Tahmini koltuk grup başına yukarı yuvarlanır (K-07); `results/forecast_eval.md` bunun günde ~127 boş planlı koltuk "
               "eklediğini gösterir. Araç sayıları bu temkinli kuralla hesaplanmıştır.")
    out.append("- Coğrafya, süreler ve talep sentetiktir (K-06, K-15). Fizibilite tahminiyle fark; coğrafya, varış pencereleri, "
               "1,5 kat kuralı ve tahmin yuvarlamasından doğabilir. Tablo bu farkı göstermek içindir, gerçek tasarruf iddiası değildir.")
    out.append("- 'Açıkta kalan': o gün gerçekten binen kişi sayısının aynı durak+şirket+pencere grubuna planda ayrılan koltuğu aştığı kısım "
               "(tahmin hatasının etkisi; araçtaki boş koltukla karşılanabilir). Doğrulayıcı ihlali 0 değilse plan geçersizdir.")
    out.append(f"- Günlük satırlar: `results/scenarios_daily{sfx}.csv`; tohum başına sonuçlar: `results/scenarios_seeds{sfx}.csv`.")
    if sdf is not None and len(seeds) > 1:
        out += _seed_section(sdf, seeds)
    (RESULTS / f"scenarios{sfx}.md").write_text("\n".join(out) + "\n", encoding="utf-8")


def lambda_sensitivity(n_days: int = 3, grid=(0, 1, 2, 5, 10, 50), method: str = "cw", time_limit_s: float = 20.0) -> pd.DataFrame:
    ds = load_dataset(dataset_dir("sentetik"))
    rows = []
    for d in eval_dates(ds, n_days):
        inp, _ = day_input(ds, d)
        for lam in grid:
            li = inp.model_copy(update={"params": inp.params.model_copy(update={"lambda_tl_per_kg_co2": float(lam)})})
            plan = solve(li, method, time_limit_s=time_limit_s)
            t = plan.totals
            rows.append({"gun": d.isoformat(), "lambda_tl_kg": lam, "arac": t.vehicles, "km": t.distance_km,
                         "maliyet_tl": t.cost_tl, "co2_kg": t.co2_kg, "emisyon_bedeli_tl": t.emission_cost_tl,
                         "amac_tl": t.objective_tl, "ihlal": _validate(li, plan), "karsilanamayan": sum(u.seats for u in plan.unserved)})
    df = pd.DataFrame(rows)
    RESULTS.mkdir(exist_ok=True)
    df.to_csv(RESULTS / "lambda_sensitivity.csv", index=False)
    g = df.groupby("lambda_tl_kg").agg(arac=("arac", "mean"), km=("km", "mean"), maliyet=("maliyet_tl", "mean"),
                                       co2=("co2_kg", "mean"), ihlal=("ihlal", "sum"), uns=("karsilanamayan", "sum")).reset_index()
    out = [_header("λ duyarlılığı (S1 şirket içi, iki şirket toplamı)", "python -m servisnet experiment lambda")]
    out.append(f"Son {n_days} değerlendirme günü ortalaması. Maliyet sütunu emisyon bedeli **hariç** gerçek TL; CO₂ ayrı. "
               "λ değerleri VARSAYIM ızgarasıdır (rapor değer vermez, K-05).\n")
    out.append(f"| λ (TL/kg CO₂) | Ort. araç | Ort. km | Ort. maliyet TL/gün | Ort. CO₂ kg/gün | İhlal | Karşılanamayan koltuk ({n_days} gün toplamı) |")
    out.append("|---|---|---|---|---|---|---|")
    for r in g.itertuples():
        out.append(f"| {r.lambda_tl_kg:g} | {r.arac:.1f} | {r.km:.1f} | {r.maliyet:,.0f} | {r.co2:.1f} | {int(r.ihlal)} | {int(r.uns)} |")
    if g["uns"].nunique() > 1:
        out.append("\n**Uyarı:** karşılanamayan koltuk λ satırları arasında aynı değil ("
                   + ", ".join(f"λ={a:g}: {int(b)}" for a, b in zip(g.lambda_tl_kg, g.uns)) + "). Clarke–Wright tek başına "
                   "uygun olmayan parçaları mevcut rotalara eklemeye çalışır; bunun başarısı rota yapısına, dolayısıyla λ'ya "
                   "bağlıdır. Bu satırlar aynı talebi taşımadığından maliyet/CO₂ farkı yalnız λ'ya bağlanamaz.")
    out.append("\nNot: araç tipinin km başına CO₂'si sabit olduğundan λ, amaçta km ağırlığını artırır; yalnız araç sayısı–km "
               "ödünleşimi ya da midibüs–otobüs seçimi değiştiğinde çözüm değişir. Sezgisel çözümde küçük farklar arama gürültüsü de olabilir.")
    (RESULTS / "lambda_sensitivity.md").write_text("\n".join(out) + "\n", encoding="utf-8")
    return df


def restrict(inp: PlanningInput, stop_ids: list[str], company: str) -> PlanningInput:
    keep = set(stop_ids)
    d = inp.model_dump(mode="json")
    d["demand_groups"] = [g for g in d["demand_groups"] if g["stop_id"] in keep and g["company_id"] == company and g["planned_seats"] > 0]
    used = {g["stop_id"] for g in d["demand_groups"]}
    d["stops"] = [s for s in d["stops"] if s["stop_id"] in used]
    d["companies"] = [c for c in d["companies"] if c["company_id"] == company]
    d["fleet"] = [v for v in d["fleet"] if v["company_id"] == company]
    types = {v["type_id"] for v in d["fleet"]}
    d["vehicle_types"] = [t for t in d["vehicle_types"] if t["type_id"] in types]
    m = PlanningInput.model_validate({**inp.model_dump(mode="json"), "demand_groups": []}).matrix
    d["matrix"] = sub_matrix(m, [inp.destination.node_id] + sorted(used)).model_dump(mode="json")
    d["instance_id"] = f"{inp.instance_id}-{company}-{len(used)}durak"
    return PlanningInput.model_validate(d)


def _milp_summary(df: pd.DataFrame) -> str:
    def same(a, b):
        return abs(a - b) <= 1e-6 * max(1.0, abs(b))

    opt = df[df.milp_durum == "OPTIMAL"]
    better = df[df.tabu_amac < df.cw_amac - 1e-6]
    beats = df[(df.milp_durum != "OPTIMAL") & df.milp_amac.notna() & (df.tabu_amac < df.milp_amac - 1e-6)]
    s = (f"\nÖzet: {len(df)} örneğin {len(opt)} tanesinde MILP optimumu kanıtladı; bunların "
         f"{sum(same(r.cw_amac, r.milp_amac) for r in opt.itertuples())} tanesinde CW+LS, "
         f"{sum(same(r.tabu_amac, r.milp_amac) for r in opt.itertuples())} tanesinde tabu optimumu buldu. "
         f"Tabu {len(better)} örnekte CW+LS'den daha iyi plan buldu")
    if len(better):
        s += " (" + "; ".join(f"{r.sirket}/{r.durak} durak/tohum {r.tohum}: {r.cw_amac:,.2f} → {r.tabu_amac:,.2f} TL"
                              for r in better.itertuples()) + ")"
    s += (f"; {len(beats)} örnekte süre sınırında duran MILP'in bulduğu çözümden daha iyi plan buldu (o örneklerde "
          "MILP'in bulduğu çözümün optimum olmadığı böylece gösterilmiş olur). Optimum kanıtlanmayan örneklerde "
          "farkın ne kadarının sezgiselden, ne kadarının zayıf alt sınırdan geldiği bilinmez.")
    return s


def _milp_sub(inp: PlanningInput, company: str, n: int, seed: int) -> PlanningInput:
    """MILP deneylerinin alt örneği: şirketin talepli duraklarından tohumlu rastgele n durak (milp ve milp-long aynı örneği kurar)."""
    stops = sorted({g.stop_id for g in inp.demand_groups if g.company_id == company and g.planned_seats > 0})
    rng = random.Random(1000 * n + seed)
    return restrict(inp, rng.sample(stops, min(n, len(stops))), company)


def _milp_long_job(job: tuple[str, int, int, str, float]) -> dict:
    """Ayrı süreçte bir alt örnek × bir çözücü. SCIP'e CW planı ipucu olarak verilir; HiGHS'e verilmez
    (OR-Tools 9.15 + HiGHS 1.12'de SetHint süreci çökertti — 2026-12-06 denemesi)."""
    company, n, seed, backend, tl = job
    ds = load_dataset(dataset_dir("sentetik"))
    d = eval_dates(ds, 1)[0]
    inp, _ = day_input(ds, d)
    sub = _milp_sub(inp, company, n, seed)
    hv = solve(sub, "cw", time_limit_s=60.0)
    kw = {"warm_start": hv} if backend == "SCIP" else {}
    mp = solve(sub, "milp", time_limit_s=tl, backend=backend, **kw)
    bound = mp.best_bound_tl if (mp.best_bound_tl is not None and mp.best_bound_tl > 0) else None
    return {"gun": d.isoformat(), "sirket": company, "durak": len(sub.stops), "yolcu": sum(g.planned_seats for g in sub.demand_groups),
            "tohum": seed, "cozucu": backend, "sure_siniri_sn": tl, "ipucu": any("warm_start ipucu verildi" in x for x in mp.notes),
            "milp_durum": mp.solver_status, "milp_amac": mp.objective_tl, "milp_alt_sinir": bound, "milp_gap": mp.gap,
            "milp_sn": round(mp.runtime_s or 0, 1), "milp_ihlal": _validate(sub, mp) if mp.routes else None,
            "milp_karsilanamayan": sum(u.seats for u in mp.unserved), "cw_amac": hv.objective_tl,
            "cw_karsilanamayan": sum(u.seats for u in hv.unserved)}


def milp_long(time_limit_s: float = 600.0, backends=("SCIP", "HIGHS"), workers: int = 7, cases=None,
              write: bool = True) -> pd.DataFrame:
    """60 sn'de kapanmayan MILP alt örneklerini uzun süre sınırıyla yeniden çözer (rapor 6.5 kanıtı).

    cases: [(şirket, durak, tohum)]; verilmezse results/milp_vs_heuristic.csv'de OPTIMAL olmayan satırlar.
    Her çözücü için işler ayrı bir grupta, `workers` süreçte paralel koşar (süre sınırı duvar saatidir;
    çekirdek sayısını aşmamak için workers ≤ fiziksel çekirdek).
    """
    from concurrent.futures import ProcessPoolExecutor

    if cases is None:
        prev = pd.read_csv(RESULTS / "milp_vs_heuristic.csv")
        cases = [(r.sirket, int(r.durak), int(r.tohum)) for r in prev.itertuples() if r.milp_durum != "OPTIMAL"]
    rows: list[dict] = []
    for backend in backends:
        jobs = [(c, n, s, backend, float(time_limit_s)) for c, n, s in cases]
        with ProcessPoolExecutor(max_workers=workers) as ex:
            for job, res in zip(jobs, ex.map(_milp_long_job, jobs)):
                rows.append(res)
                print(job[:4], res["milp_durum"], res["milp_gap"], flush=True)
    df = pd.DataFrame(rows)
    if write:
        RESULTS.mkdir(exist_ok=True)
        df.to_csv(RESULTS / "milp_long.csv", index=False)
        (RESULTS / "milp_long.md").write_text(_milp_long_md(df, time_limit_s, workers), encoding="utf-8")
    return df


def _milp_long_md(df: pd.DataFrame, time_limit_s: float, workers: int) -> str:
    def f(x, p=2):
        return "—" if x is None or (isinstance(x, float) and pd.isna(x)) else f"{x:,.{p}f}"

    def pct(x):
        return "—" if x is None or (isinstance(x, float) and pd.isna(x)) else f"{x:.2%}"

    prev = pd.read_csv(RESULTS / "milp_vs_heuristic.csv") if (RESULTS / "milp_vs_heuristic.csv").exists() else None
    out = [_header(f"MILP uzun süre sınırı ({time_limit_s:.0f} sn): 60 sn'de kapanmayan alt örnekler",
                   "python -m servisnet experiment milp-long")]
    out.append(f"Alt örnekler `results/milp_vs_heuristic.md` ile **aynı** ({df.gun.iloc[0]} günü, aynı tohumlu durak seçimi); orada 60 sn'de "
               f"OPTIMAL kapanmayan satırlar. Her alt örnek her çözücüyle {time_limit_s:.0f} sn (model kurma dahil, duvar saati); "
               f"çözücü başına {workers} süreç paralel. SCIP'e CW+LS planı ipucu olarak verildi; HiGHS'e verilmedi "
               "(OR-Tools 9.15 / HiGHS 1.12'de ipucu süreci çökertti). Göreli gap toleransı 0.\n")
    out.append("| Şirket | Durak | Yolcu | Tohum | Çözücü | Durum | MILP amaç | Alt sınır | Gap | Süre sn | İhlal | 60 sn alt sınır (SCIP) |")
    out.append("|---|---|---|---|---|---|---|---|---|---|---|---|")
    for r in df.itertuples():
        b60 = None
        if prev is not None:
            m = prev[(prev.sirket == r.sirket) & (prev.durak == r.durak) & (prev.tohum == r.tohum)]
            b60 = float(m.milp_alt_sinir.iloc[0]) if len(m) and not pd.isna(m.milp_alt_sinir.iloc[0]) else None
        ihl = "—" if r.milp_ihlal is None or (isinstance(r.milp_ihlal, float) and pd.isna(r.milp_ihlal)) else int(r.milp_ihlal)
        out.append(f"| {r.sirket} | {r.durak} | {r.yolcu} | {r.tohum} | {r.cozucu} | {r.milp_durum} | {f(r.milp_amac)} | "
                   f"{f(r.milp_alt_sinir)} | {pct(r.milp_gap)} | {r.milp_sn} | {ihl} | {f(b60)} |")
    # örnek başına en iyi bilinen alt/üst sınır ve CW farkı
    out.append("\n## CW+LS kalitesi: örnek başına en iyi bilinen sınırlar\n")
    out.append("Alt sınır = bütün koşulardaki (60 sn ve uzun, bütün çözücüler) en büyük kanıtlı alt sınır; bir koşu OPTIMAL "
               "kapandıysa o değer. En iyi çözüm = MILP koşuları ve CW+LS içinde en düşük amaç (aynı karşılanan koltukla). "
               "CW farkı = (CW − alt sınır) / alt sınır: optimum kanıtlıysa gerçek fark, değilse **üst tahmin**.\n")
    out.append("| Şirket | Durak | Tohum | Optimum kanıtlı mı | En iyi alt sınır | En iyi çözüm | CW+LS amaç | CW farkı | Not |")
    out.append("|---|---|---|---|---|---|---|---|---|")
    n_opt = 0
    for (c, n, s), g in df.groupby(["sirket", "durak", "tohum"], sort=False):
        bounds = [x for x in g.milp_alt_sinir if x is not None and not pd.isna(x)]
        if prev is not None:
            m = prev[(prev.sirket == c) & (prev.durak == n) & (prev.tohum == s)]
            bounds += [float(x) for x in m.milp_alt_sinir if not pd.isna(x)]
        opt = g[g.milp_durum == "OPTIMAL"]
        cw = float(g.cw_amac.iloc[0])
        cw_uns = int(g.cw_karsilanamayan.iloc[0])
        sols = [(float(r.milp_amac), "MILP") for r in g.itertuples()
                if r.milp_amac is not None and not pd.isna(r.milp_amac) and int(r.milp_karsilanamayan) == cw_uns]
        sols.append((cw, "CW"))
        if prev is not None and "tabu_amac" in prev:
            for r in m.itertuples():
                if not pd.isna(r.tabu_amac) and int(r.tabu_karsilanamayan) == cw_uns:
                    sols.append((float(r.tabu_amac), "tabu (60 sn)"))
        best, best_src = min(sols)
        if len(opt):
            lb, proven = float(opt.milp_amac.min()), True
            n_opt += 1
        else:
            lb, proven = (max(bounds) if bounds else None), False
        gap = (cw - lb) / lb if lb else None
        note = ""
        if best < cw - 1e-6:
            note = f"{best_src} CW'den daha iyi çözüm buldu → CW optimum değil"
        elif proven and abs(cw - lb) <= 1e-6 * max(1.0, lb):
            note = "CW optimum"
        out.append(f"| {c} | {n} | {s} | {'evet' if proven else 'hayır'} | {f(lb)} | {f(best)} | {f(cw)} | {pct(gap)} | {note} |")
    out.append(f"\nUzun koşuda optimumu kanıtlanan alt örnek: {n_opt} / {df.groupby(['sirket', 'durak', 'tohum']).ngroups}. "
               "Kanıtlanmayanlarda fark sütunu, gerçek farkın üst sınırıdır; MILP alt sınırının zayıflığından da gelebilir.")
    return "\n".join(out) + "\n"


def _milp_exact_job(job: tuple[str, int, int, float]) -> dict:
    """Ayrı süreçte bir alt örnek: CW+LS (60 sn) ve küme bölme (CW planı başlangıç üst sınırı olarak)."""
    from servisnet.routing.set_partition import stats_of

    company, n, seed, tl = job
    ds = load_dataset(dataset_dir("sentetik"))
    d = eval_dates(ds, 1)[0]
    inp, _ = day_input(ds, d)
    sub = _milp_sub(inp, company, n, seed)
    hv = solve(sub, "cw", time_limit_s=60.0)
    sp = solve(sub, "setpart", time_limit_s=tl, warm_start=hv)
    st = stats_of(sp)
    bound = sp.best_bound_tl if sp.solver_status != "NO_SOLUTION" else st.get("lp_alt_sinir")
    return {"gun": d.isoformat(), "sirket": company, "durak": len(sub.stops), "yolcu": sum(g.planned_seats for g in sub.demand_groups),
            "tohum": seed, "sure_siniri_sn": tl, "parca": len(Evaluator(sub).split_chunks()), "uygun_rota": st.get("rota"),
            "etiket": st.get("etiket"), "sayim_sn": st.get("sayim_sn"), "lp_tur": st.get("lp_tur"),
            "kalan_sutun": st.get("kalan_sutun"), "cozum_sn": round(sp.runtime_s or 0, 1), "durum": sp.solver_status,
            "amac": sp.objective_tl, "alt_sinir": bound, "ihlal": _validate(sub, sp) if sp.routes else None,
            "karsilanamayan": sum(u.seats for u in sp.unserved), "cw_amac": hv.objective_tl,
            "cw_karsilanamayan": sum(u.seats for u in hv.unserved), "cw_ihlal": _validate(sub, hv),
            "notlar": " | ".join(sp.notes)}


def milp_exact(time_limit_s: float = 900.0, workers: int = 2, sizes=(15, 20, 25), seeds=(1, 2),
               write: bool = True) -> pd.DataFrame:
    """Rota sayımı + küme bölme ile alt örneklerin kesin optimumu ve CW+LS'nin gerçek farkı.

    Alt örnekler milp/milp-long ile aynı (`_milp_sub`). Büyük örneklerde sayım birkaç GB bellek
    kullanabildiği için varsayılan 2 paralel süreç.
    """
    from concurrent.futures import ProcessPoolExecutor

    jobs = [(c, n, s, float(time_limit_s)) for c in ("S1", "S2") for n in sizes for s in seeds]
    rows: list[dict] = []
    with ProcessPoolExecutor(max_workers=workers) as ex:
        for job, res in zip(jobs, ex.map(_milp_exact_job, jobs)):
            rows.append(res)
            print(job[:3], res["durum"], res["amac"], res["cozum_sn"], flush=True)
    df = pd.DataFrame(rows)
    if write:
        RESULTS.mkdir(exist_ok=True)
        df.to_csv(RESULTS / "milp_exact.csv", index=False)
        (RESULTS / "milp_exact.md").write_text(_milp_exact_md(df, time_limit_s, workers), encoding="utf-8")
    return df


def _prev_upper_gap(c: str, n: int, s: int) -> float | None:
    """Önceki deneylerin (milp, milp-long) en iyi alt sınırıyla CW farkının üst tahmini."""
    bounds, cw = [], None
    for name in ("milp_vs_heuristic.csv", "milp_long.csv"):
        fp = RESULTS / name
        if not fp.exists():
            continue
        m = pd.read_csv(fp)
        m = m[(m.sirket == c) & (m.durak == n) & (m.tohum == s)]
        for r in m.itertuples():
            if r.milp_durum == "OPTIMAL" and not pd.isna(r.milp_amac):
                bounds.append(float(r.milp_amac))
            elif not pd.isna(r.milp_alt_sinir) and r.milp_alt_sinir > 0:
                bounds.append(float(r.milp_alt_sinir))
            if cw is None and not pd.isna(r.cw_amac):
                cw = float(r.cw_amac)
    if not bounds or cw is None:
        return None
    lb = max(bounds)
    return (cw - lb) / lb


def _milp_exact_md(df: pd.DataFrame, time_limit_s: float, workers: int) -> str:
    def f(x, p=2):
        return "—" if x is None or (isinstance(x, float) and pd.isna(x)) else f"{x:,.{p}f}"

    def pct(x):
        return "—" if x is None or (isinstance(x, float) and pd.isna(x)) else f"{x:.2%}"

    def i(x):
        return "—" if x is None or (isinstance(x, float) and pd.isna(x)) else f"{int(x):,}"

    out = [_header("Kesin MILP: rota sayımı + küme bölme ile alt örneklerin optimumu ve CW+LS'nin gerçek farkı",
                   "python -m servisnet experiment milp-exact")]
    out.append(
        f"Alt örnekler `results/milp_vs_heuristic.md` ve `results/milp_long.md` ile **aynı** ({df.gun.iloc[0]} günü, aynı tohumlu "
        "durak seçimi: `_milp_sub`). Yöntem (`routing/set_partition.py`): (1) değerlendiricinin kurallarıyla (K-03 varış/biniş, "
        "erken biniş sınırı, yolculuk oranı, etkin kapasite, şirket uyumu) bütün uygun parça kümeleri sondan başa eklemeyle sayılır; "
        "aynı küme için yalnız en kısa sıra tutulur (baskınlık eleme kayıpsız: aynı küme + aynı ilk durakta süre, en erken biniş "
        "sınırı ve km'si daha kötü olan kısmi rota atılır). (2) Küme bölme: her parça tam bir rotada, araç sınıfı (tip, sahip) "
        "başına adet sınırı; sütun maliyeti = sabit + değişken (km). (3) LP gevşetmesi bütün sütunlar üzerinden sütun üretimiyle "
        "(fiyatlama tam tarama) çözülür. (4) CW+LS planı ve LP sütunlarıyla tam sayılı çözüm → üst sınır UB. (5) Sabit araç maliyeti "
        "büyük olduğundan kök LP kesirli araç sayısıyla zayıftır; çözümler toplam araç sayısı k'ye göre ayrıştırılır: her k için "
        "Σx = k kısıtlı LP yine bütün sütunlar üzerinden çözülür (LB(k), k'de dışbükey; LB(k) ≥ UB olan k elenir). Her açık k'de "
        "indirgenmiş maliyeti UB − LB(k)'den büyük sütun hiçbir iyileştiren çözümde olamaz, atılır; kalanlarla Σx = k kısıtlı SCIP, "
        f"göreli gap toleransı 0. Bütün açık k'ler kapanınca sonuç bütün rotalar üzerinden optimumdur. Süre sınırı örnek başına {time_limit_s:.0f} sn (sayım dahil, duvar saati), {workers} süreç paralel. "
        "**Optimum** sütunu yalnız durum OPTIMAL ise doludur; plan bağımsız doğrulayıcıdan geçirildi ve amaç `build_plan` ile "
        "yeniden hesaplandı.\n")
    out.append("| Şirket | Durak | Yolcu | Tohum | Parça | Uygun rota (küme) | Sayım sn | Çözüm sn (toplam) | Durum | Optimum | "
               "Alt sınır (kanıtlanmadıysa) | CW+LS amaç | Gerçek CW farkı | Önceki üst tahmin | Kalan sütun | İhlal | Karşılanamayan (KB/CW) |")
    out.append("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    n_opt, gaps = 0, []
    for r in df.itertuples():
        proven = r.durum == "OPTIMAL"
        same = int(r.karsilanamayan) == int(r.cw_karsilanamayan)
        gap = (r.cw_amac - r.amac) / r.amac if (proven and same and r.amac) else None
        if proven:
            n_opt += 1
            if gap is not None:
                gaps.append(gap)
        prev = _prev_upper_gap(r.sirket, int(r.durak), int(r.tohum))
        lb = None if proven else r.alt_sinir
        ihl = "—" if r.ihlal is None or (isinstance(r.ihlal, float) and pd.isna(r.ihlal)) else int(r.ihlal)
        eksik = "SINIRDA DURDU" in str(r.notlar)
        routes = f"≥ {i(r.uygun_rota)} (sayım eksik)" if eksik else i(r.uygun_rota)
        kb_uns = "—" if r.durum == "NO_SOLUTION" else r.karsilanamayan
        out.append(f"| {r.sirket} | {r.durak} | {r.yolcu} | {r.tohum} | {r.parca} | {routes} | {f(r.sayim_sn, 1)} | "
                   f"{f(r.cozum_sn, 1)} | {r.durum} | {f(r.amac) if proven else '—'} | {f(lb)} | {f(r.cw_amac)} | {pct(gap)} | "
                   f"{pct(prev)} | {i(r.kalan_sutun)} | {ihl} | {kb_uns}/{r.cw_karsilanamayan} |")
    total = len(df)
    summ = f"\nOptimumu kanıtlanan alt örnek: **{n_opt} / {total}**."
    if gaps:
        summ += (f" Kanıtlı örneklerde CW+LS'nin gerçek farkı: en az {min(gaps):.2%}, ortalama {sum(gaps) / len(gaps):.2%}, "
                 f"en çok {max(gaps):.2%} ({sum(1 for g in gaps if g <= 1e-9)} / {len(gaps)} örnekte CW+LS planı optimum).")
    out.append(summ)
    out.append("\n'Kalan sütun' = indirgenmiş maliyet elemesinden sonra SCIP'e verilen sütun sayısı (açık k'lerin toplamı); 0 = bütün k'ler LP sınırıyla elendi, UB'nin optimum olduğu SCIP gerekmeden kanıtlandı. "
               "'Önceki üst tahmin' = (CW − önceki deneylerin en iyi MILP alt sınırı) / alt sınır (`milp` 60 sn ve `milp-long` "
               "600 sn koşuları; CW amacı o deneylerdeki koşudan). Gerçek fark CW+LS'nin bu deneydeki 60 sn koşusuna göredir; "
               "zaman sınırlı sezgisel koşudan koşuya ~%1 oynayabilir (K-22).\n")
    bad = df[df.durum != "OPTIMAL"]
    if len(bad):
        out.append("## Kanıtlanamayan örnekler (notlar)\n")
        for r in bad.itertuples():
            out.append(f"- {r.sirket}/{r.durak}/{r.tohum}: {r.durum} — {r.notlar}")
    return "\n".join(out) + "\n"


def milp_vs_heuristic(sizes=(15, 20, 25), seeds=(1, 2), time_limit_s: float = 60.0) -> pd.DataFrame:
    ds = load_dataset(dataset_dir("sentetik"))
    d = eval_dates(ds, 1)[0]
    inp, _ = day_input(ds, d)
    rows = []
    for company in ("S1", "S2"):
        for n in sizes:
            for seed in seeds:
                sub = _milp_sub(inp, company, n, seed)
                hv = solve(sub, "cw", time_limit_s=time_limit_s)
                mp = solve(sub, "milp", time_limit_s=time_limit_s, warm_start=hv)
                tb = solve(sub, "tabu", time_limit_s=time_limit_s)
                ref = mp.objective_tl if mp.solver_status == "OPTIMAL" else mp.best_bound_tl
                gapc = (hv.objective_tl - ref) / ref if (ref and hv.objective_tl is not None) else None
                gapt = (tb.objective_tl - ref) / ref if (ref and tb.objective_tl is not None) else None
                rows.append({"gun": d.isoformat(), "sirket": company, "durak": len(sub.stops),
                             "ziyaret": sum(1 for _ in sub.demand_groups), "yolcu": sum(g.planned_seats for g in sub.demand_groups),
                             "tohum": seed, "milp_durum": mp.solver_status, "milp_amac": mp.objective_tl,
                             "milp_alt_sinir": mp.best_bound_tl, "milp_gap": mp.gap, "milp_sn": round(mp.runtime_s or 0, 1),
                             "cw_amac": hv.objective_tl, "cw_sn": round(hv.runtime_s or 0, 2), "cw_arac": hv.totals.vehicles,
                             "milp_arac": mp.totals.vehicles,
                             "ipucu": any("warm_start ipucu verildi" in x for x in mp.notes),
                             "milp_karsilanamayan": sum(u.seats for u in mp.unserved),
                             "cw_karsilanamayan": sum(u.seats for u in hv.unserved),
                             "cw_fark": gapc, "fark_referansi": "optimum" if mp.solver_status == "OPTIMAL" else "alt sınır",
                             "milp_ihlal": _validate(sub, mp), "cw_ihlal": _validate(sub, hv),
                             "tabu_amac": tb.objective_tl, "tabu_sn": round(tb.runtime_s or 0, 2), "tabu_fark": gapt,
                             "tabu_karsilanamayan": sum(u.seats for u in tb.unserved), "tabu_ihlal": _validate(sub, tb)})
                print(company, n, seed, mp.solver_status, flush=True)
    df = pd.DataFrame(rows)
    RESULTS.mkdir(exist_ok=True)
    df.to_csv(RESULTS / "milp_vs_heuristic.csv", index=False)
    out = [_header("MILP, Clarke–Wright ve tabu arama karşılaştırması (aynı amaç, aynı kısıtlar)", "python -m servisnet experiment milp")]
    out.append(f"Alt örnekler {d.isoformat()} günü talebinden rastgele durak alt kümeleri (tek şirket). MILP: rapor 6.4 modeli, "
               f"OR-Tools SCIP, süre sınırı {time_limit_s:.0f} sn, sezgisel çözüm ipucu (SetHint) olarak verildi; 'İpucu' sütunu "
               "ipucunun modele eşlenip eşlenmediğini gösterir. CW+LS: Clarke–Wright + yerel arama + çok başlangıç; "
               "Tabu: aynı başlangıçtan tabu arama (aynı süre sınırı). "
               "Durum OPTIMAL değilse MILP sonucu 'bulunan çözüm'dür; fark bu durumda **alt sınıra göre** üst tahmindir.\n")
    out.append("| Şirket | Durak | Yolcu | İpucu | MILP durumu | MILP amaç | Alt sınır | MILP gap | MILP sn | CW+LS amaç | CW sn | CW farkı | Tabu amaç | Tabu sn | Tabu farkı | Fark referansı | Karşılanamayan koltuk (MILP/CW/Tabu) | İhlal (MILP/CW/Tabu) |")
    out.append("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    for r in df.itertuples():
        def f(x, p=0):
            return "—" if x is None or (isinstance(x, float) and pd.isna(x)) else f"{x:,.{p}f}"
        gp = "—" if r.milp_gap is None or pd.isna(r.milp_gap) else f"{r.milp_gap:.2%}"
        cf = "—" if r.cw_fark is None or pd.isna(r.cw_fark) else f"{r.cw_fark:.2%}"
        tf = "—" if r.tabu_fark is None or pd.isna(r.tabu_fark) else f"{r.tabu_fark:.2%}"
        out.append(f"| {r.sirket} | {r.durak} | {r.yolcu} | {'evet' if r.ipucu else 'HAYIR'} | {r.milp_durum} | {f(r.milp_amac, 2)} | {f(r.milp_alt_sinir, 2)} | {gp} | "
                   f"{r.milp_sn} | {f(r.cw_amac, 2)} | {r.cw_sn} | {cf} | {f(r.tabu_amac, 2)} | {r.tabu_sn} | {tf} | {r.fark_referansi} | "
                   f"{r.milp_karsilanamayan}/{r.cw_karsilanamayan}/{r.tabu_karsilanamayan} | {r.milp_ihlal}/{r.cw_ihlal}/{r.tabu_ihlal} |")
    out.append(_milp_summary(df))
    (RESULTS / "milp_vs_heuristic.md").write_text("\n".join(out) + "\n", encoding="utf-8")
    return df


def heuristics_compare(n_days: int = 5, limits=(20.0, 60.0), noise_seeds=(0, 1)) -> pd.DataFrame:
    """CW+LS (varsayılan) ile tabu aramayı aynı süre sınırında, aynı günlerde ve senaryolarda karşılaştırır.

    Gürültü: 20 sn'de iki tohum. Karar kuralı (sonuçtan önce konuldu): tabu, her süre sınırında ve her senaryoda
    hiçbir (gün, tohum) eşleşmesinde CW+LS'den kötü değilse, karşılanamayan koltuk aynıysa ve ortalama amaç farkı
    CW+LS'nin tohumlar arası ortalama farkından büyükse varsayılan yöntem tabu yapılabilir.
    """
    ds = load_dataset(dataset_dir("sentetik"))
    rows = []
    for d in eval_dates(ds, n_days):
        inp, _ = day_input(ds, d)
        scen = [("S1 rapor kuralları (T−90)", inp, limits), ("S1 ilk alış T−150", relaxed(inp), limits),
                ("S2 havuz T−150 (karşı-olgusal)", pooled(relaxed(inp)), limits[:1])]
        for name, sinp, lims in scen:
            for lim in lims:
                seeds = noise_seeds if lim == limits[0] else noise_seeds[:1]
                for seed in seeds:
                    for method in ("cw", "tabu"):
                        plan = solve(sinp, method, time_limit_s=lim, seed=seed)
                        t = plan.totals
                        rows.append({"gun": d.isoformat(), "senaryo": name, "sure_siniri": lim, "tohum": seed,
                                     "yontem": plan.method, "arac": t.vehicles, "km": t.distance_km, "amac_tl": t.objective_tl,
                                     "karsilanamayan": sum(u.seats for u in plan.unserved), "ihlal": _validate(sinp, plan),
                                     "sn": round(plan.runtime_s or 0, 1)})
                        print(d, name, lim, seed, method, round(t.objective_tl, 2), flush=True)
    df = pd.DataFrame(rows)
    RESULTS.mkdir(exist_ok=True)
    df.to_csv(RESULTS / "heuristics_compare.csv", index=False)
    (RESULTS / "heuristics_compare.md").write_text(_heuristics_md(df, n_days), encoding="utf-8")
    return df


def _heuristics_md(df: pd.DataFrame, n_days: int) -> str:
    key = ["gun", "senaryo", "sure_siniri", "tohum"]
    cw = df[df.yontem == "cw+ls"].set_index(key)
    tb = df[df.yontem == "cw+ls+tabu"].set_index(key)
    p = cw.join(tb, lsuffix="_cw", rsuffix="_tabu")
    p["fark"] = p.amac_tl_tabu - p.amac_tl_cw
    p["fark_yuzde"] = p.fark / p.amac_tl_cw
    out = [_header("Sezgisel karşılaştırması: CW+LS ve tabu arama (aynı süre sınırı)", "python -m servisnet experiment heuristics")]
    out.append(f"Son {n_days} değerlendirme günü; her plan bağımsız doğrulayıcıdan geçti. CW+LS = Clarke–Wright + yerel arama + "
               "çok başlangıç (bugünkü varsayılan); tabu = sürenin %40'ı aynı çok başlangıç, kalanı tabu arama. "
               "Fark = tabu − CW+LS (negatif: tabu daha ucuz). Gürültü = aynı yöntemin tohum 0 ve 1 arasındaki mutlak amaç farkı "
               "(yalnız ilk süre sınırında). Süre sınırlı arama makine yüküne bağlıdır; sayılar bu makinede tek koşudur.\n")
    out.append("| Senaryo | Süre (sn) | Eşleşme | Ort. CW+LS amaç TL | Ort. tabu amaç TL | Ort. fark TL | Ort. fark % | En iyi / en kötü fark % "
               "| Tabu iyi / eşit / kötü | Ort. araç CW / tabu | En çok araç CW / tabu | Ort. km CW / tabu | CW gürültüsü TL | Tabu gürültüsü TL "
               "| Karşılanamayan farklı | İhlal |")
    out.append("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    verdicts = []
    for (scen, lim), g in p.groupby(level=["senaryo", "sure_siniri"], sort=False):
        better = int((g.fark < -1e-6).sum()); worse = int((g.fark > 1e-6).sum()); eq = len(g) - better - worse
        noise = {}
        for meth, col in (("cw+ls", "cw"), ("cw+ls+tabu", "tabu")):
            x = df[(df.yontem == meth) & (df.senaryo == scen) & (df.sure_siniri == lim)].pivot(index="gun", columns="tohum", values="amac_tl")
            noise[col] = (x.iloc[:, 0] - x.iloc[:, 1]).abs().mean() if x.shape[1] >= 2 else float("nan")
        uns_diff = int((g.karsilanamayan_cw != g.karsilanamayan_tabu).sum())
        viol = int(g.ihlal_cw.sum() + g.ihlal_tabu.sum())
        nz = "—" if pd.isna(noise["cw"]) else f"{noise['cw']:,.0f}"
        nt = "—" if pd.isna(noise["tabu"]) else f"{noise['tabu']:,.0f}"
        out.append(f"| {scen} | {lim:g} | {len(g)} | {g.amac_tl_cw.mean():,.0f} | {g.amac_tl_tabu.mean():,.0f} | {g.fark.mean():,.0f} | "
                   f"{g.fark_yuzde.mean():.2%} | {g.fark_yuzde.min():.2%} / {g.fark_yuzde.max():.2%} | {better} / {eq} / {worse} | "
                   f"{g.arac_cw.mean():.1f} / {g.arac_tabu.mean():.1f} | {g.arac_cw.max()} / {g.arac_tabu.max()} | "
                   f"{g.km_cw.mean():.0f} / {g.km_tabu.mean():.0f} | {nz} | {nt} | {uns_diff} | {viol} |")
        verdicts.append((scen, lim, worse, uns_diff, viol, g.fark.mean(), noise["cw"]))
    ok_worse = all(v[2] == 0 for v in verdicts)
    ok_uns = all(v[3] == 0 and v[4] == 0 for v in verdicts)
    ref = [v for v in verdicts if not pd.isna(v[6])]
    ok_noise = all(-v[5] > v[6] for v in ref)
    out.append("\n## Karar kuralı (sonuçlardan önce konuldu)\n")
    out.append(f"1. Hiçbir (senaryo, süre, gün, tohum) eşleşmesinde tabu CW+LS'den kötü değil: **{'sağlandı' if ok_worse else 'sağlanmadı'}**")
    out.append(f"2. Karşılanamayan koltuk her eşleşmede aynı ve ihlal 0: **{'sağlandı' if ok_uns else 'sağlanmadı'}**")
    out.append(f"3. Gürültü ölçülen her satırda ortalama iyileşme, CW+LS'nin tohumlar arası ortalama farkından büyük: "
               f"**{'sağlandı' if ok_noise else 'sağlanmadı'}**")
    out.append(f"\nSonuç: **{'varsayılan tabu yapılabilir' if (ok_worse and ok_uns and ok_noise) else 'varsayılan cw kalmalı (ya da EM/ekip kararı)'}**. "
               "Aylık filo en çok günlük araç sayısıyla hesaplandığından 'En çok araç' sütunu tasarruf satırını doğrudan etkiler.")
    out.append("\nEşleşme başına satırlar: `results/heuristics_compare.csv`.")
    return "\n".join(out) + "\n"


def main(name: str, days: int = 10, method: str = "cw", time_limit_s: float | None = None, workers: int | None = None) -> None:
    if name in ("forecast", "all"):
        from servisnet.forecast import evaluate as fe

        fe.main(["--data", str(dataset_dir("sentetik")), "--out", str(RESULTS)])
    if name in ("scenarios", "all"):
        scenarios(days, method=method)
    if name in ("lambda", "all"):
        lambda_sensitivity()
    if name in ("milp", "all"):
        milp_vs_heuristic()
    if name == "milp-long":  # "all"a dahil değil: ~20 dk, milp çıktısına bağlı
        milp_long(time_limit_s=time_limit_s or 600.0, workers=workers or 7)
    if name == "milp-exact":  # "all"a dahil değil: uzun, bellek yoğun
        milp_exact(time_limit_s=time_limit_s or 900.0, workers=workers or 2)
    if name in ("heuristics", "all"):
        heuristics_compare()
    if name in ("stability", "all"):
        from servisnet.scenarios import stability

        stability.run(time_limit_s=time_limit_s or 20.0)
