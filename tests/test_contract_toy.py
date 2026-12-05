"""Ortak sözleşme + toy3: elle hesaplanmış beklenen değerler (docs/SOZLESME.md §5).

Hesap (λ = 2 TL/kg, 50,48 TL/km, 0,54 kg/km):
 S1-V01 A->B->M: 6+10 = 16 km, 12+20 = 32 dk; varış min(08:30, 09:00) = 08:30
   alış B = 510-20 = 490 (08:10), A = 490-12 = 478 (07:58)
   araç içi: A 32 <= 1,5*30 = 45, B 20 <= 30; alış A 478 >= 510-90 = 420
   maliyet 120000/22 + 16*50,48 = 5454,5455 + 807,68 = 6262,2255; CO2 8,64; amaç +17,28 = 6279,5055
 S2-V01 C->M: 12 km, 25 dk, alış 485 (08:05); 125000/22 + 605,76 = 6287,5782; CO2 6,48; amaç 6300,5382
 Toplam: 28 km, 15,12 kg, maliyet 12549,8036, amaç 12580,0436; 9 koltuk = 7 kesin + 2 tahmini (beklenen 1,2)
"""
from pathlib import Path

import pytest

from servisnet.contract import (
    PlanningInput,
    effective_capacity,
    forecast_seats,
    load_input,
    load_plan,
)

TOY = Path(__file__).resolve().parents[1] / "examples" / "toy3"


@pytest.fixture(scope="module")
def inp():
    return load_input(TOY / "planning_input.json")


@pytest.fixture(scope="module")
def plan():
    return load_plan(TOY / "plan_expected.json")


def test_effective_capacity_rule():
    assert effective_capacity(27, 0.90) == 24
    assert effective_capacity(45, 0.90) == 40


def test_forecast_rounding_rule():
    assert forecast_seats(0.0) == 0
    assert forecast_seats(0.3) == 1
    assert forecast_seats(0.9) == 1
    assert forecast_seats(1.0) == 1
    assert forecast_seats(1.2) == 2


def test_toy_groups(inp: PlanningInput):
    g = {x.group_id: x for x in inp.demand_groups}
    assert set(g) == {"G-A-S1-sabit", "G-B-S1-esnek30", "G-C-S2-sabit"}
    a, b, c = g["G-A-S1-sabit"], g["G-B-S1-esnek30"], g["G-C-S2-sabit"]
    assert [p.employee_id for p in a.reserved] == ["E1-001", "E1-002"]
    assert a.declined_ids == ["E1-003"]
    assert abs(a.forecast_expected - 0.9) < 1e-9 and a.planned_seats == 3
    assert (b.window_start_min, b.window_end_min, b.planned_seats) == (480, 540, 2)
    assert (a.window_start_min, a.window_end_min) == (480, 510)
    assert [p.employee_id for p in c.no_response] == ["E2-004"] and c.planned_seats == 4
    # her kayıtlı çalışan tam bir kovada
    ids = []
    for x in inp.demand_groups:
        ids += [p.employee_id for p in x.reserved] + [p.employee_id for p in x.no_response] + x.declined_ids
    assert sorted(ids) == sorted(set(ids)) and len(ids) == 11


def test_duplicate_bucket_rejected(inp: PlanningInput):
    d = inp.model_dump(mode="json")
    d["demand_groups"][1]["declined_ids"] = ["E1-001"]  # E1-001 zaten A'da kesin
    with pytest.raises(ValueError):
        PlanningInput.model_validate(d)


def test_expected_plan_hand_values(plan):
    assert plan.solver_status == "OPTIMAL" and plan.served_all and not plan.unserved
    r = {x.vehicle_id: x for x in plan.routes}
    assert set(r) == {"S1-V01", "S2-V01"}
    v1, v2 = r["S1-V01"], r["S2-V01"]
    assert [(v.stop_id, v.seats, v.pickup_min) for v in v1.visits] == [("A", 3, 478), ("B", 2, 490)]
    assert [(v.stop_id, v.seats, v.pickup_min) for v in v2.visits] == [("C", 4, 485)]
    assert v1.arrival_min == 510 and v2.arrival_min == 510
    assert v1.distance_km == 16 and v2.distance_km == 12
    assert v1.fixed_cost_tl + v1.var_cost_tl == pytest.approx(6262.2255, abs=1e-3)
    assert v2.fixed_cost_tl + v2.var_cost_tl == pytest.approx(6287.5782, abs=1e-3)
    assert v1.objective_tl == pytest.approx(6279.5055, abs=1e-3)
    t = plan.totals
    assert (t.vehicles, t.planned_seats, t.reserved_seats, t.forecast_seats) == (2, 9, 7, 2)
    assert t.forecast_expected == pytest.approx(1.2)
    assert t.distance_km == 28 and t.co2_kg == pytest.approx(15.12)
    assert t.cost_tl == pytest.approx(12549.80, abs=0.01)
    assert t.objective_tl == pytest.approx(12580.04, abs=0.01)


def test_expected_assignments(plan):
    a = {x.employee_id: x for x in plan.assignments}
    assert (a["E1-001"].vehicle_id, a["E1-001"].pickup_min, a["E1-001"].eta_min, a["E1-001"].basis) == ("S1-V01", 478, 510, "REZERVASYON")
    assert (a["E1-006"].stop_id, a["E1-006"].pickup_min) == ("B", 490)
    assert a["E2-004"].basis == "TAHMINI_KOLTUK"
    assert "E1-003" not in a  # binmeyeceğim diyen çalışana koltuk yok
