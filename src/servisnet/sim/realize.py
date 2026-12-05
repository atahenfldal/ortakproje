"""SİMÜLASYON: servis gününün gerçekleşmesi ve tahmine geri besleme (rapor 6.7 adım 6).

Kim bindi?
- son durum EVET  -> seçtiği duraktan biner (rezervasyon sonrası gelmeme oranı 0 — VARSAYIM)
- son durum HAYIR -> binmez
- CEVAP_YOK       -> sentetik veride day_truth.csv'deki gerçekleşen; toy'da p̂ ile tohumlu çekiliş
Biniş, planda o durak+şirket+pencere grubuna koltuk veren araca yazılır; araç yoksa ya da
araç dolmuşsa yolcu "açıkta kaldı" sayılır. Sonuç günü geçmişe eklenir; ertesi günün p̂'si bundan hesaplanır.
"""
from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Optional

import pandas as pd

from servisnet.contract import PlanningInput, PlanOutput, effective_capacity
from servisnet.dataset import Dataset
from servisnet.demand.build_input import CEVAP_YOK, EVET, HAYIR, resolve_status


@dataclass
class DayOutcome:
    riders: pd.DataFrame        # employee_id, company_id, stop_id, group_id, vehicle_id, durum
    vehicles: pd.DataFrame      # vehicle_id, planlanan, binen, koltuk, etkin_kapasite
    history_rows: pd.DataFrame  # history.csv biçiminde gerçekleşen gün


def next_business_day(d: date) -> date:
    n = d + timedelta(days=1)
    while n.weekday() >= 5:
        n += timedelta(days=1)
    return n


def simulate_day(ds: Dataset, inp: PlanningInput, plan: PlanOutput, reservations: pd.DataFrame,
                 p_hat: dict[str, float], seed: int = 7) -> DayOutcome:
    rng = random.Random(seed)
    st = resolve_status(reservations, ds.service_date, ds.cutoff).set_index("employee_id")
    default = {r.employee_id: r.stop_id for r in ds.origins.itertuples() if r.is_default}
    truth = None
    tp = ds.root / "day_truth.csv"
    if tp.exists():
        truth = pd.read_csv(tp, dtype={"employee_id": str, "origin_stop_id": str}, keep_default_na=False).set_index("employee_id")
    gkey = {(g.stop_id, g.company_id, g.flex_class): g.group_id for g in inp.demand_groups}
    # grup -> araç kuyruğu (koltuk sayısı kadar)
    seats_by_group: dict[str, list[str]] = {}
    for r in plan.routes:
        for v in r.visits:
            seats_by_group.setdefault(v.group_id, []).append(r.vehicle_id)
    vt = {t.type_id: t for t in inp.vehicle_types}
    veh_type = {r.vehicle_id: r.type_id for r in plan.routes}
    on_board: dict[str, int] = {r.vehicle_id: 0 for r in plan.routes}
    phys = {r.vehicle_id: vt[r.type_id].seats for r in plan.routes}

    rows, hist = [], []
    for e in ds.employees.sort_values("employee_id").itertuples():
        eid = e.employee_id
        s = st.loc[eid, "status"] if eid in st.index else CEVAP_YOK
        notice_stop = st.loc[eid, "stop_id"] if (eid in st.index and s == EVET) else ""
        if s == EVET:
            board, stop, came = True, notice_stop or default[eid], 1
        elif s == HAYIR:
            board, stop = False, default[eid]
            came = int(truth.loc[eid, "came_office"]) if truth is not None and eid in truth.index else 0
        elif truth is not None and eid in truth.index:
            board = bool(int(truth.loc[eid, "boarded"]))
            stop = truth.loc[eid, "origin_stop_id"] or default[eid]
            came = int(truth.loc[eid, "came_office"])
        else:
            board, stop = rng.random() < p_hat.get(eid, 0.0), default[eid]
            came = int(board)
        status = "binmedi"
        vid = ""
        gid = gkey.get((stop, e.company_id, e.flex_class), "")
        if board:
            cands = [v for v in dict.fromkeys(seats_by_group.get(gid, []))]
            for v in cands:
                if on_board[v] < phys[v]:
                    on_board[v] += 1
                    vid, status = v, "bindi"
                    break
            else:
                status = "açıkta kaldı (araç yok)" if not cands else "açıkta kaldı (araç dolu)"
        rows.append({"employee_id": eid, "company_id": e.company_id, "stop_id": stop, "group_id": gid,
                     "vehicle_id": vid, "durum": status, "rezervasyon": s})
        hist.append({"date": ds.service_date.isoformat(), "weekday": ds.service_date.weekday(), "employee_id": eid,
                     "company_id": e.company_id, "came_office": came, "boarded": int(status == "bindi"),
                     "origin_stop_id": stop, "pre_notice": s, "notice_stop_id": notice_stop})
    planned = {r.vehicle_id: sum(v.seats for v in r.visits) for r in plan.routes}
    veh = pd.DataFrame([
        {"vehicle_id": v, "planlanan": planned[v], "binen": on_board[v], "koltuk": phys[v],
         "etkin_kapasite": effective_capacity(phys[v], inp.params.capacity_factor)}
        for v in planned
    ])
    return DayOutcome(pd.DataFrame(rows), veh, pd.DataFrame(hist))


def feedback_p_hat(ds: Dataset, outcome: DayOutcome) -> Optional[tuple[date, dict[str, float], dict[str, float]]]:
    """Gerçekleşen günü geçmişe ekle; ertesi iş günü için (önce, sonra) p̂ döndür. Geçmiş yoksa None."""
    if ds.history is None:
        return None
    from servisnet.forecast.baseline import append_realized, p_hat_m0

    nxt = next_business_day(ds.service_date)
    before = p_hat_m0(ds.history, nxt, ds.employees)
    hist2 = append_realized(ds.history, outcome.history_rows)  # aynı gün iki kez eklenirse çift sayım yok
    after = p_hat_m0(hist2, nxt, ds.employees)
    return nxt, before, after
