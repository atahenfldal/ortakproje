"""K-07 tahmini koltuk yuvarlama kurallarının karşılaştırması (K-20 kanıtı).

Çalıştırma (repo kökünden):  .venv\\Scripts\\python scripts/rounding_compare.py
Çıktı: results/rounding_compare.md. Son 22 iş günü; her gün p̂ yalnız o günden önceki geçmişten (M0).
Açık koltuk = Σ max(0, gerçekleşen − planlanan); boş planlı koltuk = Σ max(0, planlanan − gerçekleşen),
ikisi de durak × şirket hücresinde. Planlayıcı yalnız "grup başına yukarı" kuralını kullanır (sözleşme).
"""
from __future__ import annotations

import math
from datetime import date
from pathlib import Path

import pandas as pd

from servisnet.dataset import load_dataset
from servisnet.demand.build_input import build_planning_input
from servisnet.forecast.baseline import p_hat_m0
from servisnet.forecast.evaluate import cutoff_for, reservations_from_day
from servisnet.pipeline import REPO, dataset_dir

RULES = {
    "grup_yukari": "grup başına ⌈Σp̂⌉ (K-07, planlayıcıda kullanılan)",
    "durak_sirket_yukari": "durak × şirket başına ⌈Σp̂⌉ (pencereler birleşik — planlanamaz, yalnız karşılaştırma)",
    "grup_yuvarla": "grup başına en yakın tam sayı",
}


def main(n_days: int = 22) -> pd.DataFrame:
    ds = load_dataset(dataset_dir("sentetik"))
    h = ds.history
    dates = sorted(h.date.unique())[-n_days:]
    acc = {k: {"acik": 0.0, "bos": 0.0, "plan": 0.0} for k in RULES}
    real_tot = 0
    for D in dates:
        d = date.fromisoformat(D)
        cut = cutoff_for(ds, d)
        day = h[h.date == D]
        res = reservations_from_day(day, d, cut)
        ph = p_hat_m0(h[h.date < D], d, ds.employees)
        inp = build_planning_input(instance_id="x", service_date=d, cutoff=cut, employees=ds.employees, origins=ds.origins,
                                   reservations=res, p_hat=ph, stops=ds.stops, matrix=ds.matrix, config=ds.config)
        g = pd.DataFrame([{"stop": x.stop_id, "c": x.company_id, "res": len(x.reserved), "exp": x.forecast_expected}
                          for x in inp.demand_groups])
        real = day[day.boarded.astype(int) == 1].groupby(["origin_stop_id", "company_id"]).size()
        real.index.names = ["stop", "c"]
        real_tot += int(real.sum())
        up = lambda e: math.ceil(e - 1e-9) if e > 1e-9 else 0  # noqa: E731
        sc = g.groupby(["stop", "c"])[["res", "exp"]].sum()
        variants = {
            "grup_yukari": g.assign(s=g.res + g.exp.apply(up)).groupby(["stop", "c"]).s.sum(),
            "durak_sirket_yukari": sc.res + sc.exp.apply(up),
            "grup_yuvarla": g.assign(s=g.res + g.exp.round()).groupby(["stop", "c"]).s.sum(),
        }
        for k, v in variants.items():
            j = pd.concat([v.rename("p"), real.rename("r")], axis=1).fillna(0)
            acc[k]["acik"] += (j.r - j.p).clip(lower=0).sum()
            acc[k]["bos"] += (j.p - j.r).clip(lower=0).sum()
            acc[k]["plan"] += j.p.sum()
    n = len(dates)
    rows = [{"kural": RULES[k], "planlanan_koltuk_gun": v["plan"] / n, "acik_koltuk_gun": v["acik"] / n, "bos_koltuk_gun": v["bos"] / n}
            for k, v in acc.items()]
    df = pd.DataFrame(rows)
    out = [f"# Tahmini koltuk yuvarlama kuralları (K-07, K-20)\n",
           f"Komut: `python scripts/rounding_compare.py` · veri: sentetik (seed 496) · son {n} iş günü ({dates[0]} – {dates[-1]}) · "
           f"gerçekleşen biniş ortalama {real_tot / n:.1f}/gün · p̂ = M0 (yalnız D'den önceki günler).\n",
           "| Kural | Planlanan koltuk/gün | Açık koltuk/gün | Boş planlı koltuk/gün |", "|---|---|---|---|"]
    out += [f"| {r.kural} | {r.planlanan_koltuk_gun:.1f} | {r.acik_koltuk_gun:.1f} | {r.bos_koltuk_gun:.1f} |" for r in df.itertuples()]
    out.append("\nAçık koltuk, araçtaki boş fiziksel koltukla karşılanabilir ya da yolcu açıkta kalır; boş planlı koltuk araç sayısını "
               "ve km'yi artırır. Hangi servis düzeyinin hedefleneceği EM kararıdır (K-20). Değerler SENTETİK veridendir.")
    (REPO / "results").mkdir(exist_ok=True)
    (REPO / "results" / "rounding_compare.md").write_text("\n".join(out) + "\n", encoding="utf-8")
    print("\n".join(out))
    return df


if __name__ == "__main__":
    main()
