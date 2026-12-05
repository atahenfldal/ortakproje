"""Clarke–Wright (açık rota) + yerel arama: toy3, tam sayımla karşılaştırma, ölçek, uç durumlar.

Göreli fark = (sezgisel − optimum) / optimum (rapor 6.5 "Kontrol"); testte yalnız alt sınır
sağlaması assert edilir, ortalama/en kötü fark yazdırılır (-s ile görünür).
"""
import time
from pathlib import Path

import pytest
from factory import random_instance

from servisnet.contract import PlanningInput, PlanOutput, load_input, load_plan
from servisnet.routing.cw import solve_cw
from servisnet.routing.evaluate import Evaluator
from servisnet.routing.exact_small import solve_exact_small
from servisnet.routing.solve import solve

TOY = Path(__file__).resolve().parents[1] / "examples" / "toy3"
A, B, C = "G-A-S1-sabit", "G-B-S1-esnek30", "G-C-S2-sabit"


@pytest.fixture()
def toy():
    return load_input(TOY / "planning_input.json")


def check_plan(inp: PlanningInput, plan: PlanOutput) -> None:
    """Planın kendi içinde tutarlılığı: her rota eval_sequence ile uygun, araç tekil ve uyumlu,
    her grubun rotalardaki koltukları = planned_seats − unserved."""
    ev = Evaluator(inp)
    assert plan.solver_status == "FEASIBLE"
    vids = [r.vehicle_id for r in plan.routes]
    assert len(vids) == len(set(vids)), "araç birden çok rotada"
    served: dict[str, int] = {}
    for r in plan.routes:
        veh = ev.vehicles[r.vehicle_id]
        assert r.type_id == veh.type_id
        seq = [(v.group_id, v.seats) for v in r.visits]
        se = ev.eval_sequence(seq, capacity=ev.cap[veh.type_id])
        assert se.feasible, (r.vehicle_id, se.reasons)
        assert ev.vehicle_ok(r.vehicle_id, [g for g, _ in seq])
        assert all(v.stop_id == ev.groups[v.group_id].stop_id for v in r.visits)
        assert r.objective_tl == pytest.approx(ev.route_objective(r.type_id, se.distance_km), abs=1e-6)
        for g, s in seq:
            served[g] = served.get(g, 0) + s
    miss: dict[str, int] = {}
    for u in plan.unserved:
        miss[u.group_id] = miss.get(u.group_id, 0) + u.seats
    for g in inp.demand_groups:
        assert served.get(g.group_id, 0) == g.planned_seats - miss.get(g.group_id, 0), g.group_id
    assert plan.served_all == (not plan.unserved)
    assert plan.totals.objective_tl == pytest.approx(sum(r.objective_tl for r in plan.routes), abs=1e-6)


# ---------------------------------------------------------------- 1. toy3

def test_toy3_matches_expected(toy):
    plan = solve_cw(toy)
    check_plan(toy, plan)
    assert plan.method == "cw+ls" and plan.solver_status == "FEASIBLE"
    assert plan.objective_tl == pytest.approx(12580.04, abs=0.01)
    by_company = {tuple(r.company_ids): [v.stop_id for v in r.visits] for r in plan.routes}
    assert by_company == {("S1",): ["A", "B"], ("S2",): ["C"]}
    exp = load_plan(TOY / "plan_expected.json")
    assert [r.model_dump() for r in plan.routes] == [r.model_dump() for r in exp.routes]
    assert plan.served_all and plan.runtime_s is not None and plan.notes


def test_toy3_without_local_search_and_via_solve(toy):
    p0 = solve_cw(toy, local_search=False)
    assert p0.method == "cw" and p0.objective_tl == pytest.approx(12580.04, abs=0.01)
    p1 = solve(toy, "cw")
    assert p1.method == "cw+ls" and p1.objective_tl == pytest.approx(12580.04, abs=0.01)


# ---------------------------------------------------------------- 2-3. tam sayımla karşılaştırma

COMBOS = [  # (şirket, havuz, otobüs)
    (1, False, False), (1, False, True), (2, False, False),
    (2, False, True), (2, True, False), (2, True, True),
]


def test_random_vs_exact_small():
    gaps_ls, gaps_cw = [], []
    for k in range(24):
        comp, pooled, bus = COMBOS[k % len(COMBOS)]
        inp = random_instance(5 + k % 3, 1000 + k, companies=comp, pooled=pooled, with_bus=bus,
                              lam=2.0 if k % 4 == 0 else 0.0)
        ex = solve_exact_small(inp)
        ls = solve_cw(inp)
        cw = solve_cw(inp, local_search=False)
        for p in (ls, cw):
            check_plan(inp, p)
            assert p.served_all == ex.served_all, inp.instance_id
            assert p.objective_tl >= ex.objective_tl - 1e-6, inp.instance_id  # optimum alt sınırdır
        assert ls.objective_tl <= cw.objective_tl + 1e-6, inp.instance_id
        gaps_ls.append(max(0.0, (ls.objective_tl - ex.objective_tl) / ex.objective_tl))  # <0 yalnız yuvarlama
        gaps_cw.append(max(0.0, (cw.objective_tl - ex.objective_tl) / ex.objective_tl))
    n = len(gaps_ls)
    print(f"\n[cw vs tam sayım] {n} örnek (5-7 durak; şirket 1/2, havuz, otobüs; λ 0/2)")
    print(f"  cw     : ortalama göreli fark {100 * sum(gaps_cw) / n:.3f}%, en kötü {100 * max(gaps_cw):.3f}%, "
          f"optimum olmayan {sum(g > 1e-9 for g in gaps_cw)}/{n}")
    print(f"  cw+ls  : ortalama göreli fark {100 * sum(gaps_ls) / n:.3f}%, en kötü {100 * max(gaps_ls):.3f}%, "
          f"optimum olmayan {sum(g > 1e-9 for g in gaps_ls)}/{n}")


def test_deterministic_for_seed():
    inp = random_instance(60, 7, companies=2, max_per_stop=4)
    a, b = solve_cw(inp, seed=3), solve_cw(inp, seed=3)
    assert [r.model_dump() for r in a.routes] == [r.model_dump() for r in b.routes]
    assert a.objective_tl == b.objective_tl


# ---------------------------------------------------------------- 4. ölçek

@pytest.mark.slow
@pytest.mark.parametrize("n,kw", [(150, {}), (200, {}), (200, {"pooled": True, "with_bus": True})])
def test_scale(n, kw):
    inp = random_instance(n, 0, companies=2, max_per_stop=4, **kw)
    t = time.perf_counter()
    plan = solve_cw(inp, time_limit_s=60.0)
    wall = time.perf_counter() - t
    check_plan(inp, plan)
    seats = {c.company_id: sum(g.planned_seats for g in inp.demand_groups if g.company_id == c.company_id)
             for c in inp.companies}
    print(f"\n[ölçek] {inp.instance_id} {kw}: {wall:.2f} sn (runtime_s {plan.runtime_s:.2f}), "
          f"{len(plan.routes)} rota, amaç {plan.objective_tl:.2f} TL, served_all={plan.served_all}, "
          f"karşılanamayan {sum(u.seats for u in plan.unserved)} koltuk "
          f"({sorted({u.reason for u in plan.unserved})}); şirket koltukları {seats}, filo {len(inp.fleet)} araç")
    assert plan.runtime_s < 60.0


# ---------------------------------------------------------------- 5. tek başına uygunsuz durak

def test_direct_95_min_stop_unserved(toy):
    d = toy.model_dump(mode="json")
    nodes = d["matrix"]["nodes"]
    d["matrix"]["time_min"][nodes.index("C")][nodes.index("M")] = 95  # sabit pencere: alış >= 07:00 imkânsız
    inp = PlanningInput.model_validate(d)
    plan = solve_cw(inp)
    check_plan(inp, plan)
    assert [(u.group_id, u.seats, u.reason) for u in plan.unserved] == [(C, 4, "TEK_BASINA_UYGUN_ROTA_YOK")]
    assert plan.totals.vehicles == 1 and [v.stop_id for v in plan.routes[0].visits] == ["A", "B"]


def test_direct_95_min_stop_unserved_random():
    base = random_instance(12, 5, companies=2)
    g = next(x for x in base.demand_groups if x.flex_class == "sabit")
    d = base.model_dump(mode="json")
    k = d["matrix"]["nodes"].index(g.stop_id)
    d["matrix"]["time_min"][k] = [0.0 if j == k else max(t, 95.0) for j, t in enumerate(d["matrix"]["time_min"][k])]
    inp = PlanningInput.model_validate(d)
    plan = solve_cw(inp)
    check_plan(inp, plan)
    assert [(u.group_id, u.reason) for u in plan.unserved] == [(g.group_id, "TEK_BASINA_UYGUN_ROTA_YOK")]
    assert plan.totals.planned_seats == sum(x.planned_seats for x in inp.demand_groups) - g.planned_seats


# ---------------------------------------------------------------- 6. filo yetersiz

def test_fleet_insufficient():
    inp = random_instance(15, 3, companies=2, vehicles_per_company=1)
    plan = solve_cw(inp)
    check_plan(inp, plan)
    assert not plan.served_all
    assert plan.unserved and all(u.reason == "FILO_YETERSIZ" for u in plan.unserved)
    assert len(plan.routes) <= len(inp.fleet)


# ---------------------------------------------------------------- bağımsız doğrulayıcı

def test_independent_validator(toy):
    checker = pytest.importorskip("servisnet.validate.checker")
    cases = [(toy, solve_cw(toy))]
    for kw in ({}, {"companies": 2, "pooled": True, "with_bus": True}):
        inp = random_instance(40, 11, max_per_stop=6, **kw)
        cases.append((inp, solve_cw(inp)))
    inp = random_instance(15, 3, companies=2, vehicles_per_company=1)
    cases.append((inp, solve_cw(inp)))
    for inp, plan in cases:
        rep = checker.validate_plan(inp, plan)
        assert rep.ok, (inp.instance_id, [(v.code, v.message) for v in rep.violations])
