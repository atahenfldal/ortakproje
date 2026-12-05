"""İleri tarihli (rolling-origin) tahmin değerlendirmesi (K-07, K-08).

Geçmişin son N iş günündeki her D için:
1. p̂ yalnız `date < D` satırlarından (fonksiyona yalnız geçmiş satırlar verilir; fonksiyonlar ayrıca kendileri süzer).
2. D'nin kesim öncesi bildirimlerinden (pre_notice, notice_stop_id) rezervasyon tablosu kurulur
   (EVET/HAYIR = kayıt, CEVAP_YOK = kayıt yok; kayıt saati kesimden önce).
3. `servisnet.demand.build_input.build_planning_input` (planlamayla AYNI kova kuralı) -> grup planlanan koltukları.
4. Gerçekleşen = D'de boarded = 1 olanların origin_stop_id'si.

Ölçüler (yöntem x şirket):
- şirket düzeyi: günlük planlanan vs gerçekleşen -> MAE, ortalama sapma (planlanan − gerçekleşen);
  ayrıca yuvarlamasız beklenen (kesin + Σp̂) için aynı ölçüler.
- durak x şirket düzeyi: hücre = (durak, şirket, gün), planlanan ya da gerçekleşen > 0;
  MAE = Σ|planlanan − gerçekleşen| / hücre sayısı; açık koltuk = Σ max(0, gerçekleşen − planlanan);
  boş planlı koltuk = Σ max(0, planlanan − gerçekleşen).

CLI: python -m servisnet.forecast.evaluate --data data/synthetic --out results
"""
from __future__ import annotations

import argparse
import sys
import time
from datetime import date, datetime, time as dtime, timedelta
from pathlib import Path
from typing import Iterable, Optional

import pandas as pd

from servisnet.dataset import Dataset, load_dataset
from servisnet.demand.build_input import EVET, HAYIR, build_planning_input
from servisnet.forecast.baseline import METHODS

DEFAULT_METHODS = ("M0", "HAFTA_GUNU", "SIFIR")
METHOD_DESC = {
    "M0": "M0 (K-08): çalışanın CEVAP_YOK günlerindeki biniş oranı, şirket oranına α ile çekilmiş",
    "HAFTA_GUNU": "M0'ın hafta günü sürümü (aynı hafta günü; az gözlemde çalışanın M0 değerine çekilir)",
    "SIFIR": "yalnız rezervasyon (CEVAP_YOK -> 0 koltuk)",
}
WEEKDAY_TR = ("Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar")


def cutoff_for(ds: Dataset, d: date) -> datetime:
    """Veri klasöründeki kesim kuralını (service_date'e göre fark) D gününe taşır (K-07: D−1 20:00)."""
    tz = ds.cutoff.tzinfo
    lead = datetime.combine(ds.service_date, dtime(0, 0), tzinfo=tz) - ds.cutoff
    return datetime.combine(d, dtime(0, 0), tzinfo=tz) - lead


def reservations_from_day(day_rows: pd.DataFrame, d: date, cutoff: datetime) -> pd.DataFrame:
    """Geçmişteki bir günün kesim öncesi bildirimlerinden rezervasyon tablosu (kesimden 8 saat önce kayıtlı)."""
    r = day_rows[day_rows["pre_notice"].isin([EVET, HAYIR])]
    ts = (cutoff - timedelta(hours=8)).isoformat()
    return pd.DataFrame({
        "employee_id": r["employee_id"].astype(str).to_numpy(),
        "service_date": d.isoformat(),
        "status": r["pre_notice"].astype(str).to_numpy(),
        "stop_id": r["notice_stop_id"].astype(str).to_numpy(),
        "updated_at": ts,
    })


def evaluate(ds: Dataset, n_eval_days: int = 22, methods: Iterable[str] = DEFAULT_METHODS,
             alpha: float = 5.0) -> dict[str, pd.DataFrame]:
    if ds.history is None:
        raise ValueError("history.csv yok")
    hist = ds.history.copy()
    hist["date"] = hist["date"].astype(str).str.slice(0, 10)
    dates = sorted(hist["date"].unique())
    if len(dates) <= n_eval_days:
        raise ValueError(f"geçmiş {len(dates)} gün; {n_eval_days} değerlendirme günü için eğitim günü kalmıyor")
    eval_dates = dates[-n_eval_days:]
    methods = list(methods)
    cell_rows, day_rows = [], []
    for ds_str in eval_dates:
        d = date.fromisoformat(ds_str)
        cut = cutoff_for(ds, d)
        past = hist[hist["date"] < ds_str]
        day = hist[hist["date"] == ds_str]
        res = reservations_from_day(day, d, cut)
        real = (day[day["boarded"].astype(int) == 1]
                .groupby(["origin_stop_id", "company_id"]).size().rename("realized").reset_index()
                .rename(columns={"origin_stop_id": "stop_id"}))
        for m in methods:
            ph = METHODS[m](past, d, ds.employees, alpha)
            inp = build_planning_input(instance_id=f"eval-{ds_str}-{m}", service_date=d, cutoff=cut,
                                       employees=ds.employees, origins=ds.origins, reservations=res, p_hat=ph,
                                       stops=ds.stops, matrix=ds.matrix, config=ds.config)
            g = pd.DataFrame([{"stop_id": x.stop_id, "company_id": x.company_id, "planned": x.planned_seats,
                               "reserved": len(x.reserved), "expected": len(x.reserved) + x.forecast_expected}
                              for x in inp.demand_groups])
            fgroups = (g["planned"] > g["reserved"]).groupby(g["company_id"]).sum().to_dict()
            g = g.groupby(["stop_id", "company_id"], as_index=False)[["planned", "reserved", "expected"]].sum()
            c = g.merge(real, on=["stop_id", "company_id"], how="outer").fillna(0)
            c = c[(c["planned"] > 0) | (c["realized"] > 0)].copy()
            c["method"], c["date"] = m, ds_str
            c["err"] = c["planned"] - c["realized"]
            c["open_seats"] = (-c["err"]).clip(lower=0)
            c["empty_seats"] = c["err"].clip(lower=0)
            cell_rows.append(c)
            for comp, cc in c.groupby("company_id"):
                day_rows.append({
                    "method": m, "date": ds_str, "weekday": d.weekday(), "company_id": comp,
                    "reserved": int(cc["reserved"].sum()), "forecast_seats": int(cc["planned"].sum() - cc["reserved"].sum()),
                    "planned": int(cc["planned"].sum()), "expected": float(cc["expected"].sum()),
                    "realized": int(cc["realized"].sum()), "err": int(cc["err"].sum()),
                    "stop_cells": int(len(cc)), "stop_abs_err": float(cc["err"].abs().sum()),
                    "open_seats": int(cc["open_seats"].sum()), "empty_seats": int(cc["empty_seats"].sum()),
                    "forecast_groups": int(fgroups.get(comp, 0)),
                })
    daily = pd.DataFrame(day_rows)
    cells = pd.concat(cell_rows, ignore_index=True)
    return {"daily": daily, "cells": cells, "summary": summarize(daily, methods), "eval_dates": pd.Series(eval_dates)}


def summarize(daily: pd.DataFrame, methods: list[str]) -> pd.DataFrame:
    rows = []
    tot = daily.groupby(["method", "date"], as_index=False)[
        ["reserved", "planned", "expected", "realized", "err", "stop_cells", "stop_abs_err", "open_seats", "empty_seats",
         "forecast_groups"]].sum()
    tot["company_id"] = "TOPLAM"
    both = pd.concat([daily, tot], ignore_index=True)
    for m in methods:
        for comp in sorted(both["company_id"].unique(), key=lambda x: (x == "TOPLAM", x)):
            g = both[(both["method"] == m) & (both["company_id"] == comp)]
            e_exp = g["expected"] - g["realized"]
            rows.append({
                "method": m, "company_id": comp, "days": int(len(g)),
                "realized_mean": g["realized"].mean(), "planned_mean": g["planned"].mean(),
                "reserved_mean": g["reserved"].mean(), "expected_mean": g["expected"].mean(),
                "company_mae": g["err"].abs().mean(), "company_bias": g["err"].mean(),
                "company_mae_unrounded": e_exp.abs().mean(), "company_bias_unrounded": e_exp.mean(),
                "stop_mae": g["stop_abs_err"].sum() / max(int(g["stop_cells"].sum()), 1),
                "open_seats_total": int(g["open_seats"].sum()), "empty_seats_total": int(g["empty_seats"].sum()),
                "open_seats_per_day": g["open_seats"].mean(), "empty_seats_per_day": g["empty_seats"].mean(),
                "forecast_groups_per_day": g["forecast_groups"].mean(),
            })
    return pd.DataFrame(rows)


def _f(x: float, nd: int = 1) -> str:
    return f"{x:,.{nd}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def write_report(result: dict[str, pd.DataFrame], ds: Dataset, out_dir: str | Path, alpha: float,
                 data_arg: str) -> Path:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    daily, summ, dates = result["daily"], result["summary"], list(result["eval_dates"])
    daily.to_csv(out / "forecast_eval.csv", index=False, lineterminator="\n", encoding="utf-8")
    hist_dates = sorted(ds.history["date"].astype(str).unique())
    n_train0 = hist_dates.index(dates[0])
    name = {"S1": "Ş1", "S2": "Ş2", "TOPLAM": "Toplam"}
    L = ["# Tahmin değerlendirmesi — ileri tarihli (rolling-origin)", "",
         f"Veri: `{data_arg}` ({ds.raw_config.get('data_label', '?')}; geçmiş {hist_dates[0]} – {hist_dates[-1]}). "
         f"Komut: `python -m servisnet.forecast.evaluate --data {data_arg} --out {Path(out_dir).as_posix()}`.",
         f"Değerlendirme günleri: son {len(dates)} iş günü ({dates[0]} – {dates[-1]}); her D için p̂ yalnız D'den önceki "
         f"satırlardan (ilk D'de {n_train0} gün, son D'de {n_train0 + len(dates) - 1} gün geçmiş). α = {alpha:g}.",
         "Rezervasyon: D'nin kesim öncesi bildirimleri (EVET → seçtiği durak, HAYIR → 0, kayıt yok → CEVAP_YOK). "
         "Planlanan koltuk `build_planning_input` ile (K-07: grup = durak × şirket × esneklik, koltuk = kesin + ⌈Σp̂⌉).",
         "Gerçekleşen: D'de servise binenlerin o günkü başlangıç durağı. Günlük ayrıntı: `forecast_eval.csv`.", "",
         "Yöntemler:"]
    for m in summ["method"].unique():
        L.append(f"- **{m}**: {METHOD_DESC.get(m, m)}")
    L += ["", "## Şirket düzeyi (günlük toplam koltuk)", "",
          "| Yöntem | Şirket | Gerçekleşen ort. | Planlanan ort. | Kesin ort. | MAE | Ort. sapma (plan − gerç.) | "
          "Yuvarlamasız beklenen ort. | MAE (yuvarlamasız) | Ort. sapma (yuvarlamasız) |",
          "|---|---|---|---|---|---|---|---|---|---|"]
    for r in summ.itertuples():
        L.append(f"| {r.method} | {name.get(r.company_id, r.company_id)} | {_f(r.realized_mean)} | {_f(r.planned_mean)} | "
                 f"{_f(r.reserved_mean)} | {_f(r.company_mae)} | {_f(r.company_bias)} | {_f(r.expected_mean)} | "
                 f"{_f(r.company_mae_unrounded)} | {_f(r.company_bias_unrounded)} |")
    L += ["", "## Durak × şirket düzeyi", "",
          "Hücre = (durak, şirket, gün) — planlanan ya da gerçekleşen > 0. Açık koltuk = Σ max(0, gerçekleşen − planlanan); "
          "boş planlı koltuk = Σ max(0, planlanan − gerçekleşen).", "",
          f"| Yöntem | Şirket | MAE / hücre | Açık koltuk (toplam, {len(dates)} gün) | Açık koltuk / gün | "
          f"Boş planlı koltuk (toplam) | Boş planlı koltuk / gün |", "|---|---|---|---|---|---|---|"]
    for r in summ.itertuples():
        L.append(f"| {r.method} | {name.get(r.company_id, r.company_id)} | {_f(r.stop_mae, 2)} | {r.open_seats_total} | "
                 f"{_f(r.open_seats_per_day)} | {r.empty_seats_total} | {_f(r.empty_seats_per_day)} |")
    # kısa yorum (yalnız tablodaki sayılardan)
    tot = summ[summ["company_id"] == "TOPLAM"].set_index("method")
    L += ["", "## Kısa yorum", ""]
    if {"M0", "SIFIR"} <= set(tot.index):
        a, z = tot.loc["M0"], tot.loc["SIFIR"]
        L.append(f"- Yalnız rezervasyon (SIFIR) günde ortalama {_f(-z.company_bias)} koltuk eksik planlar "
                 f"(açık koltuk {_f(z.open_seats_per_day)}/gün); M0 ile açık koltuk {_f(a.open_seats_per_day)}/gün, "
                 f"boş planlı koltuk {_f(a.empty_seats_per_day)}/gün.")
        L.append(f"- M0'da yuvarlamasız beklenen (kesin + Σp̂) ile gerçekleşen farkı ortalama {_f(a.company_bias_unrounded)} "
                 f"koltuk/gün; grup başına ⌈Σp̂⌉ yuvarlaması planı ortalama {_f(a.planned_mean - a.expected_mean)} koltuk/gün "
                 f"artırır (K-07: tahmini koltuk alan grup sayısı günde ortalama {_f(a.forecast_groups_per_day)}; "
                 "her grup en fazla 1 koltuk yukarı yuvarlanır).")
    if {"M0", "HAFTA_GUNU"} <= set(tot.index):
        a, w = tot.loc["M0"], tot.loc["HAFTA_GUNU"]
        better = "HAFTA_GUNU" if w.stop_mae < a.stop_mae else "M0"
        L.append(f"- Durak × şirket MAE: M0 {_f(a.stop_mae, 3)}, HAFTA_GUNU {_f(w.stop_mae, 3)} → bu veride daha düşük olan "
                 f"{better}. Sentetik veride hafta günü etkisi yalnız ofise gelme olasılığındadır (K-15 VARSAYIM deseni).")
    L += ["- Sentetik veride EVET verenlerin hepsi biner ve bildirdiği durağa gelir (VARSAYIM); bu yüzden hatanın tamamı "
          "CEVAP_YOK kovasından ve bu kişilerin varsayılan durak dışındaki bir noktadan binmesinden gelir. "
          "Rezervasyon sonrası gelmeme ya da kesimden sonra durak değişikliği bu değerlendirmede ölçülmemiştir.",
          "- Bu sayılar SENTETİK veridendir; gerçek kullanım verisi yerine geçmez."]
    p = out / "forecast_eval.md"
    p.write_bytes(("\n".join(L) + "\n").encode("utf-8"))
    return p


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="ServisNet tahmin değerlendirmesi (ileri tarihli)")
    ap.add_argument("--data", default="data/synthetic")
    ap.add_argument("--out", default="results")
    ap.add_argument("--days", type=int, default=22)
    ap.add_argument("--alpha", type=float, default=5.0)
    ap.add_argument("--methods", default=",".join(DEFAULT_METHODS))
    a = ap.parse_args(argv)
    t0 = time.perf_counter()
    ds = load_dataset(a.data)
    res = evaluate(ds, n_eval_days=a.days, methods=[m.strip() for m in a.methods.split(",") if m.strip()], alpha=a.alpha)
    p = write_report(res, ds, a.out, a.alpha, a.data)
    s = res["summary"]
    cols = ["method", "company_id", "realized_mean", "planned_mean", "company_mae", "company_bias", "stop_mae",
            "open_seats_total", "empty_seats_total"]
    with pd.option_context("display.width", 200, "display.max_columns", 20):
        print(s[cols].round(2).to_string(index=False))
    print(f"rapor: {p}  (süre {time.perf_counter() - t0:.1f} s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
