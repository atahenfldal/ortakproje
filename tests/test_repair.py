"""Kesim öncesi onarım (K-24): değişmeyen rotalar aynı kalır, plan doğrulayıcıdan geçer, bildirim yalnız etkilenene."""
from datetime import timedelta

import pandas as pd
import pytest

from servisnet import notify
from servisnet.dataset import load_dataset, planning_input_from_dataset
from servisnet.pipeline import compute_p_hat, dataset_dir
from servisnet.routing.repair import repair_plan
from servisnet.routing.solve import solve
from servisnet.validate.checker import validate_plan


def _change(ds, res, changes):
    at = (ds.cutoff - timedelta(seconds=1)).isoformat()
    rows = pd.DataFrame([{"employee_id": e, "service_date": ds.service_date.isoformat(), "status": st,
                          "stop_id": stop, "updated_at": at} for e, st, stop in changes])
    return pd.concat([res.astype(str), rows.astype(str)], ignore_index=True)


@pytest.fixture(scope="module")
def toy():
    ds = load_dataset(dataset_dir("toy3"))
    p_hat, _ = compute_p_hat(ds)
    inp = planning_input_from_dataset(ds, reservations=ds.reservations, p_hat=p_hat)
    return ds, p_hat, inp, solve(inp, "auto")


def _routes(plan):
    return {r.vehicle_id: [(v.stop_id, v.seats, v.pickup_min) for v in r.visits] for r in plan.routes}


def test_no_change_keeps_plan(toy):
    ds, p_hat, inp, base = toy
    rep = repair_plan(inp, base)
    assert validate_plan(inp, rep).ok
    assert _routes(rep) == _routes(base)
    assert notify.plan_changes(base, rep, {}, []) == []
    assert rep.solver_status == "FEASIBLE" and rep.method == "repair"


def test_cancel_removes_stop_only_on_that_vehicle(toy):
    ds, p_hat, inp, base = toy
    inp2 = planning_input_from_dataset(ds, reservations=_change(ds, ds.reservations, [("E1-006", "HAYIR", ""), ("E1-007", "HAYIR", "")]),
                                       p_hat=p_hat)
    rep = repair_plan(inp2, base)
    assert validate_plan(inp2, rep).ok
    r = _routes(rep)
    assert r["S1-V01"] == [("A", 3, 480.0)]           # B çıktı, A'nın alışı 07:58 -> 08:00
    assert r["S2-V01"] == _routes(base)["S2-V01"]      # diğer şirketin aracı aynen
    ch = {c["employee_id"]: c for c in notify.plan_changes(base, rep, {}, ["E1-006", "E1-007"])}
    assert ch["E1-006"]["kind"] == "IPTAL" and ch["E1-006"]["own_change"]
    assert "07:58 → 08:00" in ch["E1-001"]["text"] and not ch["E1-001"]["own_change"]
    assert not any(e.startswith("E2-") for e in ch)


def test_new_rider_is_inserted_feasibly(toy):
    ds, p_hat, inp, base = toy
    inp2 = planning_input_from_dataset(ds, reservations=_change(ds, ds.reservations, [("E1-003", "EVET", "A")]), p_hat=p_hat)
    rep = repair_plan(inp2, base)
    assert validate_plan(inp2, rep).ok
    target = {g.group_id: g.planned_seats for g in inp2.demand_groups}
    served = {}
    for r in rep.routes:
        for v in r.visits:
            served[v.group_id] = served.get(v.group_id, 0) + v.seats
    unserved = {u.group_id: u.seats for u in rep.unserved}
    assert all(served.get(g, 0) + unserved.get(g, 0) == s for g, s in target.items())
    assert any(a.employee_id == "E1-003" and a.basis == "REZERVASYON" for a in rep.assignments)


@pytest.mark.slow
def test_synthetic_single_cancel_touches_one_vehicle():
    ds = load_dataset(dataset_dir("sentetik"))
    p_hat, _ = compute_p_hat(ds)
    inp = planning_input_from_dataset(ds, reservations=ds.reservations, p_hat=p_hat)
    base = solve(inp, "cw", time_limit_s=5)
    rider = next(a for a in base.assignments if a.basis == "REZERVASYON")
    inp2 = planning_input_from_dataset(ds, reservations=_change(ds, ds.reservations, [(rider.employee_id, "HAYIR", "")]),
                                       p_hat=p_hat)
    rep = repair_plan(inp2, base)
    assert validate_plan(inp2, rep).ok
    others = [c for c in notify.plan_changes(base, rep, {}, [rider.employee_id]) if not c["own_change"]]
    assert all(c["old"]["vehicle_id"] == rider.vehicle_id for c in others)
    changed = [v for v, seq in _routes(rep).items() if seq != _routes(base).get(v)]
    assert changed in ([], [rider.vehicle_id])
