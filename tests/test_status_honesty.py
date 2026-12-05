"""Çözüm durumu dürüstlüğü: süre sınırında kalan çözüm OPTIMAL denmez; sezgisel hiçbir zaman OPTIMAL değildir;
karşılanamayan talep plandan düşmez (R 6.5, kullanıcı şartı)."""
import pytest

from factory import random_instance
from servisnet.routing.solve import solve
from servisnet.validate.checker import validate_plan


def test_time_limited_milp_reports_bound_and_gap():
    inp = random_instance(25, 3, companies=1, max_per_stop=6)
    plan = solve(inp, "milp", time_limit_s=0.5)
    assert plan.solver_status in {"OPTIMAL", "FEASIBLE", "NO_SOLUTION"}
    if plan.solver_status == "OPTIMAL":
        assert plan.best_bound_tl == pytest.approx(plan.objective_tl, rel=1e-6)
    elif plan.solver_status == "FEASIBLE":
        assert plan.best_bound_tl is not None and plan.gap is not None and plan.gap >= 0
        assert plan.best_bound_tl <= plan.objective_tl + 1e-6
        assert "optimum" not in (plan.optimality_note or "").lower() or "değil" in (plan.optimality_note or "").lower()
    if plan.solver_status != "NO_SOLUTION":
        assert validate_plan(inp, plan).ok


@pytest.mark.parametrize("seed", [1, 2])
def test_heuristic_is_never_optimal(seed):
    inp = random_instance(12, seed, companies=2)
    plan = solve(inp, "cw", time_limit_s=2)
    assert plan.solver_status == "FEASIBLE" and plan.best_bound_tl is None
    assert validate_plan(inp, plan).ok


def test_unserved_is_listed_not_dropped():
    inp = random_instance(15, 4, companies=1, vehicles_per_company=1)
    plan = solve(inp, "cw", time_limit_s=2)
    planned = sum(g.planned_seats for g in inp.demand_groups)
    carried = sum(v.seats for r in plan.routes for v in r.visits)
    assert carried + sum(u.seats for u in plan.unserved) == planned
    assert plan.unserved and plan.served_all is False
    assert validate_plan(inp, plan).ok
