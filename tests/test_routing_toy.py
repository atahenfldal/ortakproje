"""Rota çekirdeği + tam sayım çözücü toy3 üzerinde."""
from pathlib import Path

import pandas as pd
import pytest

from servisnet.contract import PlanningInput, load_input, load_plan
from servisnet.dataset import load_dataset, planning_input_from_dataset
from servisnet.routing.evaluate import Evaluator
from servisnet.routing.solve import solve

TOY = Path(__file__).resolve().parents[1] / "examples" / "toy3"
A, B, C = "G-A-S1-sabit", "G-B-S1-esnek30", "G-C-S2-sabit"


@pytest.fixture()
def inp():
    return load_input(TOY / "planning_input.json")


def test_exact_matches_expected(inp):
    got = solve(inp, "exact_small").model_dump(mode="json")
    exp = load_plan(TOY / "plan_expected.json").model_dump(mode="json")
    for k in ("runtime_s",):
        got.pop(k), exp.pop(k)
    assert got == exp


def test_sequence_rules(inp):
    ev = Evaluator(inp)
    assert ev.eval_sequence([(A, 3), (B, 2)]).feasible
    rev = ev.eval_sequence([(B, 2), (A, 3)])           # B araç içi 12+30 = 42 > 30
    assert not rev.feasible and f"RIDE_TIME:{B}" in rev.reasons
    mixed = ev.eval_sequence([(A, 3), (C, 4), (B, 2)])  # süreler uygun, yalnız şirket ihlali
    assert mixed.reasons == ["INCOMPATIBLE_COMPANIES"]
    assert ev.eval_sequence([(A, 24)], capacity=24).feasible
    assert "CAPACITY" in ev.eval_sequence([(A, 25)], capacity=24).reasons


def test_demo_change_drops_stop_B():
    ds = load_dataset(TOY)
    extra = pd.DataFrame([
        {"employee_id": e, "service_date": "2026-12-08", "status": "HAYIR", "stop_id": "", "updated_at": "2026-12-07T19:50:00+03:00"}
        for e in ("E1-006", "E1-007")
    ])
    plan = solve(planning_input_from_dataset(ds, reservations=pd.concat([ds.reservations, extra], ignore_index=True)), "exact_small")
    r = {x.vehicle_id: x for x in plan.routes}["S1-V01"]
    assert [(v.stop_id, v.pickup_min) for v in r.visits] == [("A", 480)]   # 07:58 -> 08:00
    assert r.distance_km == 15


def _with_reserved_at_A(inp: PlanningInput, n: int) -> PlanningInput:
    d = inp.model_dump(mode="json")
    g = next(x for x in d["demand_groups"] if x["group_id"] == A)
    g["reserved"] = [{"employee_id": f"X-{k:03d}", "walk_min": 5} for k in range(n)]
    g["no_response"], g["forecast_expected"], g["planned_seats"] = [], 0.0, n
    return PlanningInput.model_validate(d)


def test_full_capacity_one_vehicle(inp):
    # A'da 22 + B'de 2 = 24 = floor(0.9*27): tek araç yeter
    plan = solve(_with_reserved_at_A(inp, 22), "exact_small")
    s1 = [r for r in plan.routes if r.company_ids == ["S1"]]
    assert len(s1) == 1 and sum(v.seats for v in s1[0].visits) == 24


def test_capacity_plus_one_splits(inp):
    # A'da 23 + B'de 2 = 25 > 24: ikinci araç gerekir, kimse düşürülmez
    plan = solve(_with_reserved_at_A(inp, 23), "exact_small")
    assert plan.served_all
    assert len([r for r in plan.routes if r.company_ids == ["S1"]]) == 2


def test_single_stop_over_capacity_is_split(inp):
    plan = solve(_with_reserved_at_A(inp, 30), "exact_small")
    seats_A = [v.seats for r in plan.routes for v in r.visits if v.group_id == A]
    assert sorted(seats_A) == [6, 24] and plan.served_all


def test_mutual_pool_merges_vehicles(inp):
    d = inp.model_dump(mode="json")
    d["scenario"] = "S2_izinli_havuz_karsi_olgusal"
    d["companies"][0]["pool_partners"] = ["S2"]
    d["companies"][1]["pool_partners"] = ["S1"]
    plan = solve(PlanningInput.model_validate(d), "exact_small")
    assert plan.totals.vehicles == 1
    assert [v.stop_id for v in plan.routes[0].visits] == ["A", "C", "B"]
    assert plan.totals.objective_tl == pytest.approx(5454.5455 + 21 * 50.48 + 2 * 21 * 0.54, abs=1e-3)


def test_one_sided_permission_is_not_pooling(inp):
    d = inp.model_dump(mode="json")
    d["companies"][0]["pool_partners"] = ["S2"]   # Ş1 açık, Ş2 kapalı (gerçek durum)
    plan = solve(PlanningInput.model_validate(d), "exact_small")
    assert plan.totals.vehicles == 2


def test_infeasible_stop_reported_not_dropped(inp):
    d = inp.model_dump(mode="json")
    nodes = d["matrix"]["nodes"]
    iC, iM = nodes.index("C"), nodes.index("M")
    d["matrix"]["time_min"][iC][iM] = 95   # doğrudan 95 dk > 90: sabit pencerede alış >= 07:00 imkânsız
    plan = solve(PlanningInput.model_validate(d), "exact_small")
    assert not plan.served_all
    assert [(u.group_id, u.seats) for u in plan.unserved] == [(C, 4)]
    assert plan.totals.vehicles == 1
