"""Tabu arama (rapor 6.5, routing/tabu.py): uygunluk, tam sayıma göre alt sınır, CW'den kötü olmama,
bağımsız doğrulayıcı, yerel optimumdan çıkış (sentetik alt örnek)."""
import random

import pytest
from factory import random_instance
from test_routing_cw import COMBOS, check_plan

from servisnet.routing.cw import solve_cw
from servisnet.routing.evaluate import Evaluator
from servisnet.routing.exact_small import solve_exact_small
from servisnet.routing.local_search import RoutingModel
from servisnet.routing.solve import solve
from servisnet.routing.tabu import TabuSearch
from servisnet.validate import checker


def test_tabu_vs_exact_and_cw():
    for k in range(18):
        comp, pooled, bus = COMBOS[k % len(COMBOS)]
        inp = random_instance(5 + k % 3, 2000 + k, companies=comp, pooled=pooled, with_bus=bus,
                              max_per_stop=8 if bus else 5, lam=2.0 if k % 3 == 0 else 0.0)
        ex = solve_exact_small(inp)
        tb = solve(inp, "tabu", time_limit_s=10)
        cw = solve_cw(inp, time_limit_s=10)
        check_plan(inp, tb)
        assert tb.method == "cw+ls+tabu"
        assert any(n.startswith("tabu arama:") for n in tb.notes)
        assert tb.served_all == ex.served_all, inp.instance_id
        assert tb.objective_tl >= ex.objective_tl - 1e-6, inp.instance_id   # optimum alt sınırdır
        assert tb.objective_tl <= cw.objective_tl + 1e-6, inp.instance_id   # CW'nin en iyisinden başlar, kötüyü tutmaz
        rep = checker.validate_plan(inp, tb)
        assert rep.ok, checker.format_report(rep)


def test_tabu_search_keeps_every_chunk_and_never_raises_fleet_excess():
    inp = random_instance(40, 11, companies=2, max_per_stop=6, vehicles_per_company=6)
    ev = Evaluator(inp)
    m = RoutingModel(ev, ev.split_chunks())
    cand = [c for c in range(len(m.chunks)) if ev.eval_sequence([m.chunks[c]]).feasible]
    start = [[c] for c in cand]  # her parça tek başına: çok rota, büyük filo açığı
    ts = TabuSearch(m, start, deadline=float("inf"), seed=1, max_iter=300)
    ex0 = ts.total_excess
    out = ts.run()
    assert sorted(c for s in out for c in s) == sorted(cand)
    assert all(m.feasible(s) for s in out)
    assert ts.total_excess <= ex0
    assert len(out) < len(start)


def test_tabu_deterministic_without_time_pressure():
    inp = random_instance(25, 5, companies=2, max_per_stop=5)
    a = solve(inp, "tabu", time_limit_s=60, seed=4)
    b = solve(inp, "tabu", time_limit_s=60, seed=4)
    assert a.runtime_s < 50, "süre sınırına dayanırsa determinizm beklenmez"
    assert [r.model_dump() for r in a.routes] == [r.model_dump() for r in b.routes]


def test_tabu_requires_local_search():
    with pytest.raises(ValueError):
        solve_cw(random_instance(6, 1), local_search=False, tabu=True)


@pytest.mark.slow
def test_tabu_escapes_cw_local_optimum_on_synthetic_subinstance():
    """MILP kıyas örneklerinden S2 / 25 durak / tohum 2: CW + yerel arama + çok başlangıç 40.321,10 TL'de
    takılıyor (SCIP 60 sn'de iyileştiremedi, alt sınır 34.365); tabu daha iyi uygun plan buluyor."""
    from servisnet.dataset import load_dataset
    from servisnet.pipeline import dataset_dir
    from servisnet.scenarios.run import day_input, eval_dates, restrict

    ds = load_dataset(dataset_dir("sentetik"))
    inp, _ = day_input(ds, eval_dates(ds, 1)[0])
    stops = sorted({g.stop_id for g in inp.demand_groups if g.company_id == "S2" and g.planned_seats > 0})
    sub = restrict(inp, random.Random(1000 * 25 + 2).sample(stops, 25), "S2")
    cw = solve(sub, "cw", time_limit_s=20)
    tb = solve(sub, "tabu", time_limit_s=20)
    check_plan(sub, tb)
    assert checker.validate_plan(sub, tb).ok
    assert sum(u.seats for u in tb.unserved) == sum(u.seats for u in cw.unserved)
    print(f"\n[tabu] CW+LS {cw.objective_tl:.2f} TL -> tabu {tb.objective_tl:.2f} TL")
    assert tb.objective_tl < cw.objective_tl - 1.0
