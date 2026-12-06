"""Küme bölme (routing/set_partition.py): sayımın eksiksizliği (kaba kuvvete karşı), toy3 ve rastgele küçük
örneklerde tam sayımla aynı optimum, bağımsız doğrulayıcı, durum dürüstlüğü, sentetik alt örneklerde MILP optimumu."""
import itertools
from pathlib import Path

import pytest
from factory import random_instance
from test_routing_cw import COMBOS

from servisnet.contract import PlanningInput, load_input
from servisnet.routing.evaluate import Evaluator
from servisnet.routing.exact_small import solve_exact_small
from servisnet.routing.set_partition import _Data, enumerate_routes, solve_set_partition
from servisnet.routing.solve import solve
from servisnet.validate import checker

TOY = Path(__file__).resolve().parents[1] / "examples" / "toy3"


def _brute(ev: Evaluator, chunks, qmax: int, kmax: int) -> dict[int, float]:
    """Bütün alt kümelerin bütün sıraları, eval_sequence ile (küme -> en kısa km)."""
    out: dict[int, float] = {}
    n = len(chunks)
    for k in range(1, kmax + 1):
        for comb in itertools.combinations(range(n), k):
            for perm in itertools.permutations(comb):
                se = ev.eval_sequence([chunks[i] for i in perm], capacity=qmax)
                if se.feasible:
                    m = sum(1 << i for i in comb)
                    out[m] = min(out.get(m, float("inf")), se.distance_km)
    return out


@pytest.mark.parametrize("seed", range(6))
def test_enumeration_matches_brute_force(seed):
    comp, pooled, bus = COMBOS[seed % len(COMBOS)]
    inp = random_instance(6, 300 + seed, companies=comp, pooled=pooled, with_bus=bus, max_per_stop=5,
                          radius_km=(3.0, 9.0))
    ev = Evaluator(inp)
    chunks = [c for c in ev.split_chunks()]
    dat = _Data(ev, chunks)
    rs = enumerate_routes(dat, list(range(dat.n)))
    got = {int(m): float(k) for m, k in zip(rs.masks, rs.km)}
    exp = _brute(ev, chunks, dat.qmax, len(chunks))
    assert rs.complete
    assert set(got) == set(exp), (sorted(set(exp) - set(got))[:5], sorted(set(got) - set(exp))[:5])
    for m in exp:
        assert got[m] == pytest.approx(exp[m], abs=1e-9)
    assert any(bin(m).count("1") >= 3 for m in exp), "örnek çok kısıtlı: çok duraklı rota yok"


def test_toy3_equals_exact():
    inp = load_input(TOY / "planning_input.json")
    ex = solve_exact_small(inp)
    sp = solve_set_partition(inp, time_limit_s=30)
    assert sp.solver_status == "OPTIMAL"
    assert sp.objective_tl == pytest.approx(ex.objective_tl, abs=1e-6)
    assert checker.validate_plan(inp, sp).ok


def test_random_equals_exact_and_validates():
    for k in range(12):
        comp, pooled, bus = COMBOS[k % len(COMBOS)]
        inp = random_instance(5 + k % 3, 4000 + k, companies=comp, pooled=pooled, with_bus=bus,
                              max_per_stop=8 if bus else 5, lam=2.0 if k % 3 == 0 else 0.0)
        ex = solve_exact_small(inp)
        sp = solve(inp, "setpart", time_limit_s=30)
        assert sp.method == "setpart_scip"
        assert sp.served_all == ex.served_all, inp.instance_id
        if ex.solver_status == "OPTIMAL":
            assert sp.solver_status == "OPTIMAL", (inp.instance_id, sp.notes)
            assert sp.objective_tl == pytest.approx(ex.objective_tl, abs=1e-6), inp.instance_id
        rep = checker.validate_plan(inp, sp)
        assert rep.ok, checker.format_report(rep)
        assert not any(n.startswith("UYARI") for n in sp.notes), sp.notes


def test_warm_start_is_upper_bound_and_never_beaten_upward():
    inp = random_instance(14, 7, companies=1, max_per_stop=4)
    cw = solve(inp, "cw", time_limit_s=5)
    sp = solve_set_partition(inp, time_limit_s=60, warm_start=cw)
    assert sp.solver_status == "OPTIMAL", sp.notes
    assert sp.objective_tl <= cw.objective_tl + 1e-6
    assert sp.best_bound_tl == pytest.approx(sp.objective_tl, abs=1e-6)
    assert checker.validate_plan(inp, sp).ok


def test_enumeration_limit_is_honest():
    inp = random_instance(14, 7, companies=1, max_per_stop=4)
    sp = solve_set_partition(inp, time_limit_s=30, max_labels=10)
    assert sp.solver_status == "NO_SOLUTION"
    assert not sp.routes
    assert any("SINIRDA DURDU" in n for n in sp.notes)


@pytest.mark.slow
@pytest.mark.parametrize("company,n,seed,optimum", [
    # results/milp_vs_heuristic.md (60 sn OPTIMAL) ve results/milp_long.md (S2/20/1, 600 sn OPTIMAL)
    ("S1", 15, 1, 32918.51), ("S1", 15, 2, 27429.24), ("S1", 20, 1, 26888.49),
    ("S2", 15, 1, 33676.07), ("S2", 15, 2, 27284.91), ("S2", 20, 1, 40120.64),
])
def test_matches_milp_optimum_on_synthetic_subinstances(company, n, seed, optimum):
    from servisnet.dataset import load_dataset
    from servisnet.pipeline import dataset_dir
    from servisnet.scenarios.run import _milp_sub, day_input, eval_dates

    ds = load_dataset(dataset_dir("sentetik"))
    inp, _ = day_input(ds, eval_dates(ds, 1)[0])
    sub = _milp_sub(inp, company, n, seed)
    sp = solve_set_partition(sub, time_limit_s=300)
    assert sp.solver_status == "OPTIMAL", sp.notes
    assert sp.objective_tl == pytest.approx(optimum, abs=0.01)
    assert checker.validate_plan(sub, sp).ok
