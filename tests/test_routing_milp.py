"""Rapor 6.4 MILP (OR-Tools/SCIP): toy3, tam sayımla çapraz kontrol, 15/20/25 durak ölçeği."""
from __future__ import annotations

import time
from pathlib import Path

import pytest

from factory import random_instance
from servisnet.contract import PlanningInput, PlanOutput, load_input
from servisnet.routing.evaluate import Evaluator
from servisnet.routing.exact_small import solve_exact_small
from servisnet.routing.milp import solve_milp

TOY = Path(__file__).resolve().parents[1] / "examples" / "toy3"
A, B, C = "G-A-S1-sabit", "G-B-S1-esnek30", "G-C-S2-sabit"

try:  # bağımsız doğrulayıcı (başka paket) hazırsa 0 ihlal de denetlenir
    from servisnet.validate.checker import format_report, validate_plan
except ImportError:  # pragma: no cover
    validate_plan = None


@pytest.fixture()
def inp() -> PlanningInput:
    return load_input(TOY / "planning_input.json")


def _check_routes(inp: PlanningInput, plan: PlanOutput) -> None:
    """Her rota Evaluator'a göre uygun (kapasite, araç sahibi dahil) ve araçlar tekil."""
    ev = Evaluator(inp)
    assert len({r.vehicle_id for r in plan.routes}) == len(plan.routes)
    for r in plan.routes:
        seq = [(v.group_id, v.seats) for v in r.visits]
        se = ev.eval_sequence(seq, ev.cap[r.type_id])
        assert se.feasible, (r.vehicle_id, se.reasons)
        assert ev.vehicle_ok(r.vehicle_id, [g for g, _ in seq])
    assert not any(n.startswith("UYARI") for n in plan.notes), plan.notes


def _check_validator(inp: PlanningInput, plan: PlanOutput) -> None:
    if validate_plan is None:
        return
    rep = validate_plan(inp, plan)
    assert rep.ok, format_report(rep)


# ---------------------------------------------------------------- toy3

def test_toy3_optimal(inp):
    plan = solve_milp(inp)
    assert plan.solver_status == "OPTIMAL" and plan.method == "milp_scip"
    assert plan.objective_tl == pytest.approx(12580.04, abs=0.01)
    assert plan.best_bound_tl == pytest.approx(plan.objective_tl, rel=1e-9)
    assert plan.gap == pytest.approx(0.0, abs=1e-9)
    assert "gap toleransı 0" in plan.optimality_note
    routes = {r.company_ids[0]: [v.stop_id for v in r.visits] for r in plan.routes}
    assert routes == {"S1": ["A", "B"], "S2": ["C"]}
    assert {r.vehicle_id for r in plan.routes} == {"S1-V01", "S2-V01"}   # simetri kırma: sınıfın ilk aracı
    assert plan.served_all
    _check_routes(inp, plan)
    _check_validator(inp, plan)


def test_toy3_mutual_pool_one_vehicle(inp):
    d = inp.model_dump(mode="json")
    d["scenario"] = "S2_izinli_havuz_karsi_olgusal"
    d["companies"][0]["pool_partners"] = ["S2"]
    d["companies"][1]["pool_partners"] = ["S1"]
    pooled = PlanningInput.model_validate(d)
    plan = solve_milp(pooled)
    assert plan.solver_status == "OPTIMAL"
    assert plan.totals.vehicles == 1
    assert [v.stop_id for v in plan.routes[0].visits] == ["A", "C", "B"]
    assert plan.objective_tl == pytest.approx(5454.5455 + 21 * 50.48 + 2 * 21 * 0.54, abs=1e-3)
    _check_routes(pooled, plan)
    _check_validator(pooled, plan)


def test_toy3_stop_C_alone_infeasible(inp):
    d = inp.model_dump(mode="json")
    nodes = d["matrix"]["nodes"]
    d["matrix"]["time_min"][nodes.index("C")][nodes.index("M")] = 95   # 95 > 90: alış >= 07:00 imkânsız
    bad = PlanningInput.model_validate(d)
    plan = solve_milp(bad)
    assert plan.solver_status == "OPTIMAL"
    assert [(u.group_id, u.seats, u.reason) for u in plan.unserved] == [(C, 4, "TEK_BASINA_UYGUN_ROTA_YOK")]
    assert not plan.served_all
    assert [(r.vehicle_id, [v.group_id for v in r.visits]) for r in plan.routes] == [("S1-V01", [A, B])]
    _check_routes(bad, plan)
    _check_validator(bad, plan)


def test_max_vehicles_lossless_proof(inp):
    # S1 sınıfında 2 araç var, max_vehicles=1 birini düşürür; 2 araçlı her çözüm ≥ 2·min rota > bulunan amaç
    plan = solve_milp(inp, max_vehicles=1)
    assert plan.solver_status == "OPTIMAL"
    assert plan.objective_tl == pytest.approx(12580.04, abs=0.01)
    assert "kayıpsız kanıtlandı" in plan.optimality_note


def test_other_backend_cbc(inp):
    plan = solve_milp(inp, backend="CBC")
    assert plan.method == "milp_cbc" and plan.solver_status == "OPTIMAL"
    assert plan.objective_tl == pytest.approx(12580.04, abs=0.01)


# ---------------------------------------------------------------- tam sayımla çapraz kontrol

CASES = [
    # (durak, seed, factory argümanları)
    (5, 0, dict(companies=1, with_bus=True)),
    (6, 1, dict(companies=1)),
    (7, 2, dict(companies=1)),
    (5, 3, dict(companies=2)),
    (6, 4, dict(companies=2, pooled=True)),
    (7, 5, dict(companies=2, with_bus=True)),
    (7, 8, dict(companies=1)),
    (6, 10, dict(companies=2, with_bus=True)),
    (7, 11, dict(companies=2)),
    (6, 16, dict(companies=2, pooled=True)),
    (7, 17, dict(companies=2)),
    (7, 20, dict(companies=1, with_bus=True)),
    (6, 25, dict(companies=1, with_bus=True)),
    (7, 26, dict(companies=1)),
    (6, 28, dict(companies=2, pooled=True)),
    (7, 35, dict(companies=2, with_bus=True)),
    (7, 38, dict(companies=1)),
    (7, 40, dict(companies=2, pooled=True, with_bus=True)),
    # kapasiteyi aşan duraklar -> aynı konumda birden çok parça
    (3, 100, dict(companies=1, with_bus=True, max_per_stop=40)),
    (3, 102, dict(companies=1, pooled=True, with_bus=True, max_per_stop=40)),
    (3, 108, dict(companies=1, pooled=True, with_bus=True, max_per_stop=40)),
    (3, 113, dict(companies=2, max_per_stop=40)),
    # yavaş trafik -> bazı parçalar tek başına uygunsuz (unserved)
    (6, 201, dict(companies=2, pooled=True, km_per_min=0.25, radius_km=(4.0, 30.0))),
    (6, 205, dict(companies=2, pooled=True, km_per_min=0.25, radius_km=(4.0, 30.0))),
    (6, 208, dict(companies=1, km_per_min=0.25, radius_km=(4.0, 30.0))),
]


@pytest.mark.parametrize("n,seed,kw", CASES, ids=[f"n{n}-s{s}" for n, s, _ in CASES])
def test_milp_equals_exact(n, seed, kw):
    inp = random_instance(n, seed, **kw)
    ex = solve_exact_small(inp)
    m = solve_milp(inp)
    assert ex.solver_status == "OPTIMAL"
    assert m.solver_status == "OPTIMAL", m.notes
    assert m.objective_tl == pytest.approx(ex.objective_tl, rel=1e-4)
    assert sorted((u.group_id, u.seats) for u in m.unserved) == sorted((u.group_id, u.seats) for u in ex.unserved)
    assert m.totals.vehicles == ex.totals.vehicles
    _check_routes(inp, m)
    _check_validator(inp, m)


def test_independent_validator_zero_violations(inp):
    checker = pytest.importorskip("servisnet.validate.checker")
    for case in (inp, random_instance(7, 40, companies=2, pooled=True, with_bus=True),
                 random_instance(3, 108, companies=1, pooled=True, with_bus=True, max_per_stop=40)):
        rep = checker.validate_plan(case, solve_milp(case))
        assert rep.ok, checker.format_report(rep)


def test_warm_start_hint_accepted():
    cw = pytest.importorskip("servisnet.routing.cw")
    inp = random_instance(10, 3, companies=1, max_per_stop=6)
    ws = cw.solve_cw(inp, time_limit_s=5)
    m = solve_milp(inp, warm_start=ws)
    assert any("warm_start ipucu verildi" in x for x in m.notes), m.notes
    assert m.solver_status == "OPTIMAL"
    assert m.objective_tl <= ws.objective_tl + 1e-6
    _check_routes(inp, m)


def test_warm_start_same_stop_either_order():
    """Aynı durağın ardışık parçaları ipucunda hangi sırada gelirse gelsin ipucu kabul edilmeli.

    Model aynı düğüm parçaları arasında yalnız artan indis yönünde kenar kurar; eskiden ters sıradaki
    CW planı eşlenemiyor, ipucu sessizce düşüyor ve 20–25 duraklı örneklerde SCIP hiç çözüm
    bulamıyordu (NO_SOLUTION).
    """
    cw = pytest.importorskip("servisnet.routing.cw")
    d = random_instance(6, 3, companies=1, max_per_stop=4).model_dump(mode="json")
    g0 = d["demand_groups"][0]
    twin = {**g0, "group_id": g0["group_id"] + "-ikiz", "flex_class": "tam_esnek",
            "window_start_min": 450, "window_end_min": 570,
            "reserved": [{**r, "employee_id": r["employee_id"] + "b"} for r in g0["reserved"]]}
    d["demand_groups"].append(twin)
    inp = PlanningInput.model_validate(d)
    ws = cw.solve_cw(inp, time_limit_s=5)
    ids = {g0["group_id"], twin["group_id"]}
    route = next(r for r in ws.routes if ids <= {v.group_id for v in r.visits})
    pos = [k for k, v in enumerate(route.visits) if v.group_id in ids]
    assert pos[1] == pos[0] + 1, "aynı durağın parçaları ardışık olmalı (aralarında süre 0)"
    for order in (route.visits, route.visits[: pos[0]] + [route.visits[pos[1]], route.visits[pos[0]]] + route.visits[pos[1] + 1 :]):
        r2 = route.model_copy(update={"visits": list(order)})
        plan = ws.model_copy(update={"routes": [r2 if r is route else r for r in ws.routes]})
        m = solve_milp(inp, warm_start=plan)
        assert any("warm_start ipucu verildi" in x for x in m.notes), m.notes
        assert m.solver_status == "OPTIMAL"
        assert m.objective_tl <= ws.objective_tl + 1e-6


# ---------------------------------------------------------------- ölçek: 15 / 20 / 25 durak

@pytest.mark.slow
@pytest.mark.parametrize("n", [15, 20, 25])
def test_scale(n):
    inp = random_instance(n, 1, companies=1, max_per_stop=6)
    t0 = time.perf_counter()
    m = solve_milp(inp, time_limit_s=60, max_vehicles=8)
    wall = time.perf_counter() - t0
    seats = sum(g.planned_seats for g in inp.demand_groups)
    print(
        f"\n[MILP ölçek] durak={n} koltuk={seats} durum={m.solver_status} amaç={m.objective_tl:.2f} "
        f"alt_sınır={m.best_bound_tl if m.best_bound_tl is None else round(m.best_bound_tl, 2)} "
        f"gap={m.gap if m.gap is None else f'{m.gap:.4%}'} araç={m.totals.vehicles} "
        f"süre={m.runtime_s:.1f}s (duvar {wall:.1f}s)\n  {m.notes}"
    )
    assert m.solver_status in {"OPTIMAL", "FEASIBLE"}
    assert m.served_all
    _check_routes(inp, m)
    _check_validator(inp, m)
    if m.solver_status == "OPTIMAL":
        assert m.gap == pytest.approx(0.0, abs=1e-6)
