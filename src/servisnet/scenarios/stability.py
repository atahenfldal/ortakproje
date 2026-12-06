"""Deney: kesim öncesi tek rezervasyon değişikliğinde plan kararlılığı — tam yeniden çözüm ve onarım (K-24).

  python -m servisnet experiment stability [--time-limit 20]

Sentetik servis gününün (demo günü) planı CW+LS ile bir kez çözülür (temel plan). Sonra tek bir çalışanın
rezervasyonu değiştirilir (rastgele seçilmiş kesin yolcular iptal eder, yanıtsız/hayır diyenler "bineceğim" der)
ve yeni talep iki yolla planlanır:
  tam  : CW+LS baştan (pipeline'ın kesimdeki yöntemi), aynı süre sınırı
  onarım: routing/repair.py, temel plan korunarak
Her plan bağımsız doğrulayıcıdan geçer. "Bildirim alan diğer çalışan" = değişikliği yapan dışında, ekranda
gördüğü bilgisi (durak, alış, araç, varış, kesin/tahmini, koltuk var/yok) değişen çalışan (servisnet.notify).
"""
from __future__ import annotations

import random
import statistics
import time
from datetime import timedelta

import pandas as pd

from servisnet import notify
from servisnet.dataset import load_dataset, planning_input_from_dataset
from servisnet.demand.build_input import CEVAP_YOK, EVET, HAYIR, resolve_status
from servisnet.pipeline import REPO, compute_p_hat, dataset_dir
from servisnet.routing.repair import repair_plan
from servisnet.routing.solve import solve
from servisnet.validate.checker import validate_plan

RESULTS = REPO / "results"


def _with_change(ds, res: pd.DataFrame, eid: str, status: str, stop: str) -> pd.DataFrame:
    at = (ds.cutoff - timedelta(seconds=1)).isoformat()  # kesimden hemen önce: son kayıt olur (K-07)
    row = pd.DataFrame([{"employee_id": eid, "service_date": ds.service_date.isoformat(), "status": status,
                         "stop_id": stop if status == EVET else "", "updated_at": at}])
    return pd.concat([res.astype(str), row.astype(str)], ignore_index=True)


def _sig(p) -> dict:
    return {r.vehicle_id: [(v.group_id, v.seats, round(v.pickup_min)) for v in r.visits] for r in p.routes}


def _row(kind, eid, name, inp, plan, base, labels, runtime):
    rep = validate_plan(inp, plan)
    others = [c for c in notify.plan_changes(base, plan, labels, [eid]) if not c["own_change"]]
    b0, b1 = _sig(base), _sig(plan)
    return {"değişiklik": kind, "çalışan": eid, "yöntem": name, "ihlal": len(rep.violations),
            "diğer_bildirim": len(others), "değişen_araç": sum(b0.get(v) != b1.get(v) for v in set(b0) | set(b1)),
            "araç": plan.totals.vehicles, "amaç_tl": round(plan.totals.objective_tl, 2),
            "karşılanamayan": sum(u.seats for u in plan.unserved), "süre_sn": round(runtime, 2)}


def run(n_cancel: int = 5, n_add: int = 5, time_limit_s: float = 20.0, seed: int = 496, write: bool = True) -> pd.DataFrame:
    ds = load_dataset(dataset_dir("sentetik"))
    p_hat, _ = compute_p_hat(ds)
    res0 = ds.reservations.copy()
    inp0 = planning_input_from_dataset(ds, reservations=res0, p_hat=p_hat)
    base = solve(inp0, "cw", time_limit_s=time_limit_s)
    labels = {s.stop_id: s.label for s in ds.stops}
    st = resolve_status(res0, ds.service_date, ds.cutoff).set_index("employee_id")["status"]
    rng = random.Random(seed)
    riders = sorted({a.employee_id for a in base.assignments if a.basis == "REZERVASYON"})
    idle = sorted(e for e in ds.employees.employee_id if st.get(e, CEVAP_YOK) in (HAYIR, CEVAP_YOK))
    default_stop = {r.employee_id: r.stop_id for r in ds.origins.itertuples() if bool(r.is_default)}
    changes = [("iptal", e, HAYIR) for e in rng.sample(riders, n_cancel)] + \
              [("ekleme", e, EVET) for e in rng.sample(idle, n_add)]
    rows = []
    for kind, eid, status in changes:
        res = _with_change(ds, res0, eid, status, default_stop.get(eid, ""))
        inp = planning_input_from_dataset(ds, reservations=res, p_hat=p_hat)
        t = time.perf_counter()
        full = solve(inp, "cw", time_limit_s=time_limit_s)
        rows.append(_row(kind, eid, "tam (CW+LS)", inp, full, base, labels, time.perf_counter() - t))
        t = time.perf_counter()
        rep = repair_plan(inp, base)
        rows.append(_row(kind, eid, "onarım", inp, rep, base, labels, time.perf_counter() - t))
    df = pd.DataFrame(rows)
    if write:
        RESULTS.mkdir(exist_ok=True)
        df.to_csv(RESULTS / "plan_stability.csv", index=False, encoding="utf-8", lineterminator="\n")
        (RESULTS / "plan_stability.md").write_text(_md(df, base, len(base.assignments), time_limit_s, seed),
                                                   encoding="utf-8", newline="\n")
    return df


def _md(df: pd.DataFrame, base, n_asg: int, tl: float, seed: int) -> str:
    from servisnet.scenarios.run import _header

    out = [_header("Plan kararlılığı: kesim öncesi tek değişiklik — tam yeniden çözüm ve onarım",
                   f"python -m servisnet experiment stability --time-limit {tl:g}")]
    out.append(f"Temel plan: sentetik demo günü, CW+LS {tl:g} sn: {base.totals.vehicles} araç, amaç "
               f"{base.totals.objective_tl:,.2f} TL, {n_asg} atama (kesin + tahmini koltuk), karşılanamayan koltuk "
               f"{sum(u.seats for u in base.unserved)}. Değişiklikler tohum {seed} ile rastgele seçildi: kesin yolcu iptali "
               "ve yanıtsız/hayır diyen çalışanın varsayılan durağından \"bineceğim\" demesi. Tam çözüm aynı süre sınırıyla "
               "baştan CW+LS'dir (süre sınırlı olduğu için tohum ve makineye duyarlı, K-22).\n")
    out.append("\"Bildirim alan diğer çalışan\": değişikliği yapan dışında, eski ya da yeni planda kesin rezervasyonu olup "
               "ekranda gördüğü bilgisi (durak, alış, araç, varış, koltuk) değişen çalışan sayısı (`servisnet.notify`). "
               "\"Değişen araç\": ziyaret dizisi, koltuğu ya da alış dakikası değişen araç sayısı.\n")
    cols = ["değişiklik", "çalışan", "yöntem", "ihlal", "diğer_bildirim", "değişen_araç", "araç", "amaç_tl",
            "karşılanamayan", "süre_sn"]
    head = ["Değişiklik", "Çalışan", "Yöntem", "İhlal", "Bildirim alan diğer çalışan", "Değişen araç", "Araç",
            "Amaç TL", "Karşılanamayan koltuk", "Süre sn"]
    out.append("| " + " | ".join(head) + " |")
    out.append("|" + "---|" * len(head))
    for r in df[cols].itertuples(index=False):
        v = list(r)
        v[7] = f"{v[7]:,.2f}"
        out.append("| " + " | ".join(str(x) for x in v) + " |")
    out.append("\n## Özet\n")
    out.append("| Yöntem | Bildirim alan diğer çalışan (en az / ortanca / en çok) | Değişen araç (en az / ortanca / en çok) | "
               "Toplam ihlal | Tam çözüme göre amaç farkı (ortanca / en çok) |")
    out.append("|---|---|---|---|---|")
    full = df[df["yöntem"] != "onarım"].reset_index(drop=True)
    rep = df[df["yöntem"] == "onarım"].reset_index(drop=True)
    same = rep["karşılanamayan"].values == full["karşılanamayan"].values
    diff = [(r - f) / f for r, f, ok in zip(rep["amaç_tl"], full["amaç_tl"], same) if f and ok]
    for name, d, extra in (("tam (CW+LS)", full, "—"),
                           ("onarım", rep, f"{statistics.median(diff):+.2%} / {max(diff):+.2%}" if diff else "—")):
        b, c = d["diğer_bildirim"], d["değişen_araç"]
        out.append(f"| {name} | {b.min()} / {statistics.median(b):g} / {b.max()} | "
                   f"{c.min()} / {statistics.median(c):g} / {c.max()} | {d['ihlal'].sum()} | {extra} |")
    out.append("")
    out.append("Amaç farkı = (onarım − tam) / tam; artı değer onarımın pahalı olduğunu gösterir. "
               + ("İki yöntemde karşılanamayan koltuk her satırda aynı." if same.all()
                  else f"Karşılanamayan koltuk {int((~same).sum())} satırda farklı; amaç farkı yalnız eşit olan "
                       f"{int(same.sum())} satırdan hesaplandı (yolcu düşürerek ucuzlayan plan karşılaştırılmaz)."))
    out.append("")
    out.append("Yorum sınırı: tek gün, tek temel plan, 10 değişiklik; tam çözüm süre sınırlı sezgiseldir, onarımın "
               "kalite kaybı başka günlerde ve art arda çok değişiklikte farklı olabilir. Onarım yalnız kesim öncesi "
               "değişiklik içindir; kesimde tam çözüm bir kez çalışır (K-24).")
    return "\n".join(out) + "\n"
