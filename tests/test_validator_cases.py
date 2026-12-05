"""Bağımsız doğrulayıcı vakaları (docs/SOZLESME.md §5-§6). Her vakanın elle hesabı docstring'inde.

Negatif planlar `plan_expected.json` dict'i kopyalanıp değiştirilerek kurulur; maliyetler elle verilen km'den
toy sabitleriyle doldurulur ki yalnız hedeflenen ihlal çıksın.

Toy3 sabitleri (simetrik matris, dk / km):
  M-A 30/15, M-B 20/10, M-C 25/12, A-B 12/6, A-C 15/7, B-C 8/4
  Ş1 sabit 120000/22 = 5454,5455 TL/gün, Ş2 125000/22 = 5681,8182; 50,48 TL/km; 0,54 kg CO2/km; λ = 2 TL/kg
  Pencereler: A sabit [480, 510], B esnek30 [480, 540], C sabit [480, 510]; T = 510, en erken alış 510-90 = 420
  d (durak->M): A 30, B 20, C 25  =>  araç içi sınır 1,5d: A 45, B 30, C 37,5
  Kapasite: floor(0,90 x 27) = 24
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from factory import random_instance
from servisnet.contract import PlanningInput, PlanOutput, effective_capacity
from servisnet.validate.checker import ALL_CODES, ValidationReport, codes, validate_plan

ROOT = Path(__file__).resolve().parents[1]
TOY = ROOT / "examples" / "toy3"
A, B, C = "G-A-S1-sabit", "G-B-S1-esnek30", "G-C-S2-sabit"
FIX_S1, FIX_S2 = 120000 / 22, 125000 / 22
TL_KM, CO2_KM, LAM = 50.48, 0.54, 2.0


# ---------------------------------------------------------------- yardımcılar

def _load(name: str) -> dict:
    return json.loads((TOY / name).read_text(encoding="utf-8"))


@pytest.fixture
def inp_d() -> dict:
    return _load("planning_input.json")


@pytest.fixture
def plan_d() -> dict:
    return _load("plan_expected.json")


def check(inp_d: dict, plan_d: dict, **kw) -> ValidationReport:
    return validate_plan(PlanningInput.model_validate(inp_d), PlanOutput.model_validate(plan_d), **kw)


def show(rep: ValidationReport) -> str:
    return "\n".join(f"{v.code} {v.vehicle_id} {v.group_id}: {v.message}" for v in rep.violations)


def route(p: dict, vid: str) -> dict:
    return next(r for r in p["routes"] if r["vehicle_id"] == vid)


def group(i: dict, gid: str) -> dict:
    return next(g for g in i["demand_groups"] if g["group_id"] == gid)


def visit(seq: int, stop: str, gid: str, seats: int, pickup: float) -> dict:
    return {"seq": seq, "stop_id": stop, "group_id": gid, "seats": seats, "pickup_min": float(pickup)}


def set_costs(r: dict, km: float, fixed: float, duration: float) -> None:
    """Elle verilen km ve süreden rota maliyet alanları (toy sabitleri)."""
    co2 = km * CO2_KM
    r.update(distance_km=km, duration_min=duration, fixed_cost_tl=fixed, var_cost_tl=km * TL_KM, co2_kg=co2,
             emission_cost_tl=LAM * co2, objective_tl=fixed + km * TL_KM + LAM * co2)


def set_times(p: dict, gid: str, vid: str, pickup: float, eta: float) -> None:
    """Grubun bütün atamalarını verilen araç/saatlere taşır."""
    for a in p["assignments"]:
        if a["group_id"] == gid:
            a.update(vehicle_id=vid, pickup_min=float(pickup), eta_min=float(eta))


def drop_assignments(p: dict, gid: str) -> None:
    p["assignments"] = [a for a in p["assignments"] if a["group_id"] != gid]


def fix_totals(p: dict) -> None:
    """totals'ı beyan edilen rota alanlarının toplamına eşitler (toy'da her tip 27 koltuk)."""
    rs, t = p["routes"], p["totals"]
    t["vehicles"] = len(rs)
    t["seats_capacity"] = 27 * len(rs)
    t["planned_seats"] = sum(v["seats"] for r in rs for v in r["visits"])
    for k in ("distance_km", "co2_kg", "emission_cost_tl", "objective_tl"):
        t[k] = sum(r[k] for r in rs)
    t["cost_tl"] = sum(r["fixed_cost_tl"] + r["var_cost_tl"] for r in rs)
    p["objective_tl"] = t["objective_tl"]


def n1_plan(p: dict) -> dict:
    """N1: tek araç S1-V01 A->C->B->M (9 koltuk).

    A->C 15 dk 7 km, C->B 8 dk 4 km, B->M 20 dk 10 km: 43 dk, 21 km.
    Varış 510 => alış B 510-20 = 490, C 490-8 = 482, A 482-15 = 467; süre 510-467 = 43.
    Maliyet 5454,5455 + 21 x 50,48 (1060,08) = 6514,6255; CO2 21 x 0,54 = 11,34; emisyon 22,68; amaç 6537,3055.
    """
    r = route(p, "S1-V01")
    r["company_ids"] = ["S1", "S2"]
    r["visits"] = [visit(1, "A", A, 3, 467), visit(2, "C", C, 4, 482), visit(3, "B", B, 2, 490)]
    r["arrival_min"] = 510.0
    set_costs(r, 21.0, FIX_S1, 43.0)
    p["routes"] = [r]
    set_times(p, A, "S1-V01", 467, 510)
    set_times(p, C, "S1-V01", 482, 510)
    set_times(p, B, "S1-V01", 490, 510)
    fix_totals(p)
    return p


# ---------------------------------------------------------------- 1. beklenen plan

def test_expected_plan_ok(inp_d, plan_d):
    """Beklenen toy planı: 0 ihlal.

    S1-V01 A->B->M: 6+10 = 16 km; S2-V01 C->M: 12 km; toplam 28 km, CO2 28 x 0,54 = 15,12 kg.
    Maliyet (5454,5455 + 807,68) + (5681,8182 + 605,76) = 12549,8036; emisyon 2 x 15,12 = 30,24;
    amaç 12580,0436. Araç içi: A 510-478 = 32 <= 45, B 20 <= 30, C 25 <= 37,5.
    """
    rep = check(inp_d, plan_d)
    assert rep.ok and rep.violations == [], show(rep)
    rc = rep.recomputed
    assert rc["vehicles"] == 2 and rc["seats_capacity"] == 54
    assert rc["served_seats"] == 9 and rc["unserved_seats"] == 0
    assert rc["distance_km"] == pytest.approx(28.0)
    assert rc["co2_kg"] == pytest.approx(15.12)
    assert rc["cost_tl"] == pytest.approx(12549.80, abs=0.01)
    assert rc["emission_cost_tl"] == pytest.approx(30.24)
    assert rc["objective_tl"] == pytest.approx(12580.04, abs=0.01)
    r1, r2 = rc["per_route"]["S1-V01"], rc["per_route"]["S2-V01"]
    assert (r1["distance_km"], r1["duration_min"], r1["seats"], r1["capacity"]) == (16.0, 32.0, 5, 24)
    assert r1["objective_tl"] == pytest.approx(6279.5055, abs=1e-3)
    assert r1["ride_min"] == {A: 32.0, B: 20.0}
    assert (r2["distance_km"], r2["duration_min"]) == (12.0, 25.0)
    assert r2["objective_tl"] == pytest.approx(6300.5382, abs=1e-3)
    assert codes(rep) == set()


def test_codes_helper_and_catalogue(inp_d, plan_d):
    """codes() kümesi döndürür; bütün kodlar sözleşmedeki 16 koddur."""
    assert len(ALL_CODES) == 16 and len(set(ALL_CODES)) == 16
    rep = check(inp_d, n1_plan(plan_d))
    assert isinstance(codes(rep), set) and codes(rep) <= set(ALL_CODES)


# ---------------------------------------------------------------- 2. N1

def test_n1_only_company_violations(inp_d, plan_d):
    """N1 (n1_plan elle hesabı): yalnız şirket ihlalleri.

    Araç içi A 43 <= 45, C 28 <= 37,5, B 20 <= 30 => RIDE_TIME yok; varış 510 her pencerede => WINDOW yok;
    en erken alış 467 >= 420 => EARLY_PICKUP yok; 9 <= 24 => CAPACITY yok.
    Ş1 ve Ş2 karşılıklı izinli değil => INCOMPATIBLE_COMPANIES; Ş1 aracı Ş2 yolcusu => VEHICLE_COMPANY.
    """
    rep = check(inp_d, n1_plan(plan_d))
    assert codes(rep) == {"INCOMPATIBLE_COMPANIES", "VEHICLE_COMPANY"}, show(rep)
    rc = rep.recomputed
    assert rc["distance_km"] == pytest.approx(21.0)
    assert rc["co2_kg"] == pytest.approx(11.34)
    assert rc["cost_tl"] == pytest.approx(6514.6255, abs=1e-3)
    assert rc["objective_tl"] == pytest.approx(6537.3055, abs=1e-3)
    assert rc["per_route"]["S1-V01"]["ride_min"] == {A: 43.0, C: 28.0, B: 20.0}


# ---------------------------------------------------------------- 3. N2

def test_n2_ride_time(inp_d, plan_d):
    """N2: S1-V01 B->A->M (B 2, A 3).

    B->A 12 dk 6 km, A->M 30 dk 15 km: 21 km. Varış 510 => alış A 480, B 468; süre 42.
    Araç içi B 510-468 = 42 > 1,5 x 20 = 30 => RIDE_TIME (B); A 30 <= 45.
    Maliyet 5454,5455 + 1060,08; CO2 11,34; emisyon 22,68. Toplam 21 + 12 = 33 km.
    """
    p = plan_d
    r = route(p, "S1-V01")
    r["visits"] = [visit(1, "B", B, 2, 468), visit(2, "A", A, 3, 480)]
    set_costs(r, 21.0, FIX_S1, 42.0)
    set_times(p, A, "S1-V01", 480, 510)
    set_times(p, B, "S1-V01", 468, 510)
    fix_totals(p)
    rep = check(inp_d, p)
    assert codes(rep) == {"RIDE_TIME"}, show(rep)
    assert [v.group_id for v in rep.violations] == [B]
    assert rep.recomputed["per_route"]["S1-V01"]["ride_min"][B] == 42.0
    assert rep.recomputed["distance_km"] == pytest.approx(33.0)


# ---------------------------------------------------------------- 4. N3

def _n3(p: dict) -> dict:
    """S2-V01 rotası ve C atamaları silinir; totals S1-V01'e göre: 1 araç, 27 koltuk kapasite, 5 koltuk,
    16 km, CO2 8,64, maliyet 6262,2255, emisyon 17,28, amaç 6279,5055."""
    p["routes"] = [route(p, "S1-V01")]
    drop_assignments(p, C)
    fix_totals(p)
    p["totals"].update(reserved_seats=4, forecast_seats=1, forecast_expected=0.9)
    return p


def test_n3_missing_demand_and_flag(inp_d, plan_d):
    """N3: C grubu (4 koltuk) planda yok ama served_all=true, unserved=[].

    C: rotalarda 0 + unserved 0 < 4 => MISSING_DEMAND; served_all=true iken karşılanmayan koltuk var => UNSERVED_FLAG.
    """
    p = _n3(plan_d)
    rep = check(inp_d, p)
    assert codes(rep) == {"MISSING_DEMAND", "UNSERVED_FLAG"}, show(rep)
    assert {v.group_id for v in rep.violations if v.code == "MISSING_DEMAND"} == {C}


def test_n3_declared_unserved_ok(inp_d, plan_d):
    """N3 düzeltilmiş: unserved=[C, 4 koltuk], served_all=false => 0 + 4 = 4 = planlanan, ihlal yok."""
    p = _n3(plan_d)
    p["served_all"] = False
    p["unserved"] = [{"group_id": C, "seats": 4, "reason": "test: Ş2 aracı yok"}]
    rep = check(inp_d, p)
    assert rep.ok, show(rep)
    rc = rep.recomputed
    assert (rc["vehicles"], rc["served_seats"], rc["unserved_seats"]) == (1, 5, 4)
    assert rc["objective_tl"] == pytest.approx(6279.5055, abs=1e-3)
    assert rc["per_group"][C] == {"planned": 4, "served": 0, "unserved": 4}


def test_n3_flag_false_but_unserved_empty(inp_d, plan_d):
    """served_all=false ama unserved boş: served_all != (unserved boş) => UNSERVED_FLAG (+ C eksik)."""
    p = _n3(plan_d)
    p["served_all"] = False
    rep = check(inp_d, p)
    assert codes(rep) == {"MISSING_DEMAND", "UNSERVED_FLAG"}, show(rep)


def test_over_served(inp_d, plan_d):
    """Beklenen plan + unserved=[C, 1]: C rotalarda 4 + unserved 1 = 5 > 4 => yalnız OVER_SERVED.

    served_all=false ve unserved dolu => bayrak tutarlı.
    """
    p = plan_d
    p["served_all"] = False
    p["unserved"] = [{"group_id": C, "seats": 1, "reason": "test"}]
    rep = check(inp_d, p)
    assert codes(rep) == {"OVER_SERVED"}, show(rep)


# ---------------------------------------------------------------- 5. N4

def test_n4_window_per_group(inp_d, plan_d):
    """N4: S1-V01 bütün zamanlar +5 dk: alış A 483, B 495, varış 515 (süre yine 32, km aynı).

    A sabit [480, 510]: 515 > 510 => WINDOW (A). B esnek30 [480, 540]: 515 içinde => B için WINDOW yok.
    Araç içi A 32 <= 45, B 20 <= 30; alış >= 420.
    """
    p = plan_d
    r = route(p, "S1-V01")
    r["visits"][0]["pickup_min"], r["visits"][1]["pickup_min"], r["arrival_min"] = 483.0, 495.0, 515.0
    set_times(p, A, "S1-V01", 483, 515)
    set_times(p, B, "S1-V01", 495, 515)
    rep = check(inp_d, p)
    assert codes(rep) == {"WINDOW"}, show(rep)
    assert [(v.vehicle_id, v.group_id) for v in rep.violations] == [("S1-V01", A)]


# ---------------------------------------------------------------- 6. kapasite

def _capacity_case(inp_d: dict, plan_d: dict, n_a: int) -> tuple[dict, dict]:
    """A grubunda n_a kesin rezervasyon (cevapsız yok => planlanan = n_a + ceil(0) = n_a), B'de 2."""
    g = group(inp_d, A)
    g["reserved"] = [{"employee_id": f"E1-{100 + k:03d}", "walk_min": 5.0} for k in range(n_a)]
    g["no_response"], g["forecast_expected"], g["planned_seats"] = [], 0.0, n_a
    p = plan_d
    route(p, "S1-V01")["visits"][0]["seats"] = n_a
    drop_assignments(p, A)
    p["assignments"] += [
        {"employee_id": e["employee_id"], "group_id": A, "vehicle_id": "S1-V01", "stop_id": "A",
         "pickup_min": 478.0, "eta_min": 510.0, "basis": "REZERVASYON"} for e in g["reserved"]
    ]
    fix_totals(p)
    p["totals"].update(reserved_seats=n_a + 2 + 3, forecast_seats=1, forecast_expected=0.3)
    return inp_d, p


def test_capacity_24_passes(inp_d, plan_d):
    """22 (A) + 2 (B) = 24 <= floor(0,90 x 27) = 24 => CAPACITY yok, plan geçerli."""
    assert effective_capacity(27, 0.90) == 24
    i, p = _capacity_case(inp_d, plan_d, 22)
    rep = check(i, p)
    assert rep.ok, show(rep)
    assert rep.recomputed["per_route"]["S1-V01"]["seats"] == 24


def test_capacity_25_fails(inp_d, plan_d):
    """23 (A) + 2 (B) = 25 > 24 => yalnız CAPACITY (S1-V01)."""
    i, p = _capacity_case(inp_d, plan_d, 23)
    rep = check(i, p)
    assert codes(rep) == {"CAPACITY"}, show(rep)
    assert rep.violations[0].vehicle_id == "S1-V01"


def test_partially_served_group(inp_d, plan_d):
    """A'da 26 kesin; S1-V01 A'dan 22 + B 2 = 24 koltuk (sınırda), A'nın 4 koltuğu unserved, served_all=false.

    A: 22 + 4 = 26 = planlanan => MISSING/OVER yok. Kısmen karşılanan grupta en az min(26, 22) = 22 kesin
    yolcunun geçerli ataması aranır: 22 atama => geçerli; 21 atama => ASSIGNMENT.
    """
    i, p = _capacity_case(inp_d, plan_d, 26)
    route(p, "S1-V01")["visits"][0]["seats"] = 22
    extra = [a["employee_id"] for a in p["assignments"] if a["group_id"] == A][22:]
    p["assignments"] = [a for a in p["assignments"] if a["employee_id"] not in extra]
    p["served_all"] = False
    p["unserved"] = [{"group_id": A, "seats": 4, "reason": "test: kapasite"}]
    fix_totals(p)
    rep = check(i, p)
    assert rep.ok, show(rep)
    assert rep.recomputed["per_group"][A] == {"planned": 26, "served": 22, "unserved": 4}
    p["assignments"] = [a for a in p["assignments"] if a["employee_id"] != "E1-100"]
    rep = check(i, p)
    assert codes(rep) == {"ASSIGNMENT"}, show(rep)


# ---------------------------------------------------------------- 7. erken alış

def test_early_pickup(inp_d, plan_d):
    """Matriste C<->M süresi 95 dk. S2-V01 C 08:30'da varsın: alış 510-95 = 415 < 510-90 = 420 => EARLY_PICKUP.

    Araç içi 95 <= 1,5 x 95 = 142,5 => RIDE_TIME yok. Süre 95; km değişmedi (12).
    S1-V01 (A->B->M) C'yi kullanmaz, etkilenmez.
    """
    nodes = inp_d["matrix"]["nodes"]
    m, c = nodes.index("M"), nodes.index("C")
    inp_d["matrix"]["time_min"][c][m] = inp_d["matrix"]["time_min"][m][c] = 95.0
    p = plan_d
    r = route(p, "S2-V01")
    r["visits"][0]["pickup_min"], r["duration_min"] = 415.0, 95.0
    set_times(p, C, "S2-V01", 415, 510)
    rep = check(inp_d, p)
    assert codes(rep) == {"EARLY_PICKUP"}, show(rep)
    assert rep.violations[0].group_id == C


# ---------------------------------------------------------------- 8. çizelge tutarlılığı

def test_time_inconsistent_between_stops(inp_d, plan_d):
    """S1-V01 B alışı 485: A 478 + t(A,B) 12 = 490 > 485 => TIME_INCONSISTENT.

    B araç içi 510-485 = 25 <= 30 (RIDE_TIME yok); süre 510-478 = 32 değişmedi.
    """
    p = plan_d
    route(p, "S1-V01")["visits"][1]["pickup_min"] = 485.0
    set_times(p, B, "S1-V01", 485, 510)
    rep = check(inp_d, p)
    assert codes(rep) == {"TIME_INCONSISTENT"}, show(rep)


def test_time_inconsistent_arrival(inp_d, plan_d):
    """S1-V01 varış 505: son alış B 490 + t(B,M) 20 = 510 > 505 => TIME_INCONSISTENT.

    A penceresi [480, 510] içinde; araç içi A 27, B 15; süre 505-478 = 27.
    """
    p = plan_d
    r = route(p, "S1-V01")
    r["arrival_min"], r["duration_min"] = 505.0, 27.0
    set_times(p, A, "S1-V01", 478, 505)
    set_times(p, B, "S1-V01", 490, 505)
    rep = check(inp_d, p)
    assert codes(rep) == {"TIME_INCONSISTENT"}, show(rep)


def test_waiting_allowed(inp_d, plan_d):
    """Bekleme serbest (K-03): A alış 470, B 490 => 470 + 12 = 482 <= 490 (8 dk bekleme).

    A araç içi 510-470 = 40 <= 45; alış 470 >= 420; süre 40.
    """
    p = plan_d
    r = route(p, "S1-V01")
    r["visits"][0]["pickup_min"], r["duration_min"] = 470.0, 40.0
    set_times(p, A, "S1-V01", 470, 510)
    rep = check(inp_d, p)
    assert rep.ok, show(rep)


def test_dwell_per_stop(inp_d, plan_d):
    """dwell_min_per_stop = 2: beklenen planda A 478 + 12 + 2 = 492 > B 490 => TIME_INCONSISTENT.

    A alışı 476'ya çekilirse 476 + 14 = 490 <= 490; A araç içi 34 <= 45; süre 34 => geçerli.
    """
    inp_d["params"]["dwell_min_per_stop"] = 2.0
    rep = check(inp_d, plan_d)
    assert codes(rep) == {"TIME_INCONSISTENT"}, show(rep)
    r = route(plan_d, "S1-V01")
    r["visits"][0]["pickup_min"], r["duration_min"] = 476.0, 34.0
    set_times(plan_d, A, "S1-V01", 476, 510)
    rep = check(inp_d, plan_d)
    assert rep.ok, show(rep)


def test_same_stop_split_visit(inp_d, plan_d):
    """A grubu aynı araçta iki ziyarete bölünmüş (2 + 1 koltuk), dwell = 2.

    A->A aynı durak: süre 0, mesafe 0, bekleme yok => ikinci A alışı 476 >= 476.
    A->B: 476 + 12 + 2 = 490 <= 490. Mesafe 0 + 6 + 10 = 16 km (maliyet değişmez); süre 34.
    Kesin atama sayısı (S1-V01, A) = 2 <= 3 koltuk.
    """
    inp_d["params"]["dwell_min_per_stop"] = 2.0
    p = plan_d
    r = route(p, "S1-V01")
    r["visits"] = [visit(1, "A", A, 2, 476), visit(2, "A", A, 1, 476), visit(3, "B", B, 2, 490)]
    r["duration_min"] = 34.0
    set_times(p, A, "S1-V01", 476, 510)
    rep = check(inp_d, p)
    assert rep.ok, show(rep)
    assert rep.recomputed["per_route"]["S1-V01"]["distance_km"] == 16.0


# ---------------------------------------------------------------- 9. maliyet / toplamlar

def test_cost_mismatch_distance(inp_d, plan_d):
    """S1-V01 distance_km 15 yazılmış; matristen 6 + 10 = 16 => COST_MISMATCH.

    totals hesaplanan doğru değerlerle (28 km) karşılaştırıldığından TOTALS_MISMATCH çıkmaz (çıksa da kabul).
    """
    route(plan_d, "S1-V01")["distance_km"] = 15.0
    rep = check(inp_d, plan_d)
    assert "COST_MISMATCH" in codes(rep), show(rep)
    assert codes(rep) <= {"COST_MISMATCH", "TOTALS_MISMATCH"}
    assert [v.vehicle_id for v in rep.violations if v.code == "COST_MISMATCH"] == ["S1-V01"]


def test_cost_mismatch_objective_and_tolerance(inp_d, plan_d):
    """Rota amaç +1 TL => COST_MISMATCH; distance_km +0,005 (tol 0,01 içinde) => ihlal yok."""
    p = json.loads(json.dumps(plan_d))
    route(p, "S2-V01")["objective_tl"] += 1.0
    assert codes(check(inp_d, p)) == {"COST_MISMATCH"}
    route(plan_d, "S2-V01")["distance_km"] += 0.005
    assert check(inp_d, plan_d).ok


def test_totals_mismatch(inp_d, plan_d):
    """totals.objective_tl +1 => TOTALS_MISMATCH (hem hesapla hem üst objective_tl ile tutarsız).
    Yalnız üst objective_tl +1 => TOTALS_MISMATCH. totals.vehicles 3 (gerçek 2) => TOTALS_MISMATCH."""
    for mutate in (
        lambda p: p["totals"].__setitem__("objective_tl", p["totals"]["objective_tl"] + 1.0),
        lambda p: p.__setitem__("objective_tl", p["objective_tl"] + 1.0),
        lambda p: p["totals"].__setitem__("vehicles", 3),
        lambda p: p["totals"].__setitem__("planned_seats", 10),
    ):
        p = json.loads(json.dumps(plan_d))
        mutate(p)
        rep = check(inp_d, p)
        assert codes(rep) == {"TOTALS_MISMATCH"}, show(rep)


# ---------------------------------------------------------------- 10. araç tekrarı

def _split_s1(p: dict, second: str) -> dict:
    """Ş1 grupları iki ayrı rotada: S1-V01 A->M (3 koltuk, alış 480, 15 km, 30 dk) ve `second` B->M
    (2 koltuk, alış 490, 10 km, 20 dk); S2-V01 C->M aynen.

    Toplam 3 araç, 81 koltuk kapasite, 15 + 10 + 12 = 37 km, CO2 19,98, maliyet 2 x 5454,5455 + 5681,8182
    + 37 x 50,48 (1867,76) = 18458,6691, emisyon 39,96, amaç 18498,6291.
    """
    r1 = route(p, "S1-V01")
    r1["visits"] = [visit(1, "A", A, 3, 480)]
    set_costs(r1, 15.0, FIX_S1, 30.0)
    r2 = json.loads(json.dumps(r1))
    r2["vehicle_id"] = second
    r2["visits"] = [visit(1, "B", B, 2, 490)]
    set_costs(r2, 10.0, FIX_S1, 20.0)
    p["routes"] = [r1, r2, route(p, "S2-V01")]
    set_times(p, A, "S1-V01", 480, 510)
    set_times(p, B, second, 490, 510)
    fix_totals(p)
    return p


def test_vehicle_reused(inp_d, plan_d):
    """Aynı araç (S1-V01) iki rotada => yalnız VEHICLE_REUSED."""
    rep = check(inp_d, _split_s1(plan_d, "S1-V01"))
    assert codes(rep) == {"VEHICLE_REUSED"}, show(rep)
    assert set(rep.recomputed["per_route"]) == {"S1-V01", "S1-V01#2", "S2-V01"}


def test_vehicle_split_ok(inp_d, plan_d):
    """Aynı bölme ikinci rotada S1-V02 ile => ihlal yok; elle toplamlar (_split_s1 docstring'i)."""
    rep = check(inp_d, _split_s1(plan_d, "S1-V02"))
    assert rep.ok, show(rep)
    rc = rep.recomputed
    assert (rc["vehicles"], rc["seats_capacity"]) == (3, 81)
    assert rc["distance_km"] == pytest.approx(37.0)
    assert rc["co2_kg"] == pytest.approx(19.98)
    assert rc["cost_tl"] == pytest.approx(18458.6691, abs=1e-3)
    assert rc["objective_tl"] == pytest.approx(18498.6291, abs=1e-3)


# ---------------------------------------------------------------- 11. atamalar

def _assign(p: dict, emp: str) -> dict:
    return next(a for a in p["assignments"] if a["employee_id"] == emp)


def test_assignment_missing_reserved(inp_d, plan_d):
    """E1-001 (A, kesin) ataması silinmiş; A grubu karşılanmış => ASSIGNMENT."""
    plan_d["assignments"] = [a for a in plan_d["assignments"] if a["employee_id"] != "E1-001"]
    rep = check(inp_d, plan_d)
    assert codes(rep) == {"ASSIGNMENT"}, show(rep)
    assert "E1-001" in rep.violations[0].message


def test_assignment_to_declined(inp_d, plan_d):
    """E1-003 HAYIR demiş (declined); ona S1-V01 ataması eklenmiş => ASSIGNMENT."""
    plan_d["assignments"].append({"employee_id": "E1-003", "group_id": A, "vehicle_id": "S1-V01", "stop_id": "A",
                                  "pickup_min": 478.0, "eta_min": 510.0, "basis": "REZERVASYON"})
    rep = check(inp_d, plan_d)
    assert codes(rep) == {"ASSIGNMENT"}, show(rep)
    assert any("E1-003" in v.message for v in rep.violations)


@pytest.mark.parametrize("mutate", [
    pytest.param(lambda p: _assign(p, "E1-006").update(pickup_min=478.0), id="yanlis_alis"),
    pytest.param(lambda p: _assign(p, "E1-006").update(eta_min=520.0), id="yanlis_varis"),
    pytest.param(lambda p: _assign(p, "E1-002").update(vehicle_id="S1-V02"), id="yanlis_arac"),
    pytest.param(lambda p: _assign(p, "E1-002").update(basis="TAHMINI_KOLTUK"), id="yanlis_basis"),
    pytest.param(lambda p: p["assignments"].append(dict(_assign(p, "E1-001"))), id="cift_atama"),
    pytest.param(lambda p: _assign(p, "E2-001").update(vehicle_id="S1-V01", pickup_min=478.0), id="koltuk_vermeyen_arac"),
])
def test_assignment_wrong(inp_d, plan_d, mutate):
    """Kesin yolcu yanlış araca / saate / dayanağa bağlı ya da iki kez atanmış => ASSIGNMENT.

    Doğrusu: A ve B için S1-V01 (alış A 478, B 490, varış 510), C için S2-V01 (alış 485, varış 510).
    """
    mutate(plan_d)
    rep = check(inp_d, plan_d)
    assert codes(rep) == {"ASSIGNMENT"}, show(rep)


def test_assignment_seats_of_vehicle(inp_d, plan_d):
    """A grubu iki araca bölünmüş: S1-V01 A 1 koltuk + B 2 (alış 478 / 490), S1-V02 A 2 koltuk (alış 480).

    S1-V02 A->M 15 km, 30 dk. S1-V01 rota aynı (16 km). Kesin yolcular E1-001, E1-002 ikisi de S1-V01'e
    bağlı => S1-V01 gruba 1 koltuk veriyor, 2 kesin yolcu => ASSIGNMENT. E1-002 S1-V02'ye (480) taşınınca geçerli.
    """
    p = plan_d
    r1 = route(p, "S1-V01")
    r1["visits"][0]["seats"] = 1
    r2 = json.loads(json.dumps(r1))
    r2["vehicle_id"] = "S1-V02"
    r2["visits"] = [visit(1, "A", A, 2, 480)]
    set_costs(r2, 15.0, FIX_S1, 30.0)
    p["routes"].append(r2)
    fix_totals(p)
    rep = check(inp_d, p)
    assert codes(rep) == {"ASSIGNMENT"}, show(rep)
    _assign(p, "E1-002").update(vehicle_id="S1-V02", pickup_min=480.0)
    rep = check(inp_d, p)
    assert rep.ok, show(rep)


# ---------------------------------------------------------------- 12. yürüme

def test_walk_reserved(inp_d, plan_d):
    """E1-006 (B, kesin) yürüme 12 dk > 10 => WALK (B karşılanmış)."""
    group(inp_d, B)["reserved"][0]["walk_min"] = 12.0
    rep = check(inp_d, plan_d)
    assert codes(rep) == {"WALK"}, show(rep)
    assert rep.violations[0].group_id == B and "E1-006" in rep.violations[0].message


def test_walk_no_response(inp_d, plan_d):
    """E1-004 (A, cevapsız) yürüme 12 dk > 10 => WALK."""
    group(inp_d, A)["no_response"][0]["walk_min"] = 12.0
    rep = check(inp_d, plan_d)
    assert codes(rep) == {"WALK"}, show(rep)


def test_walk_unserved_group_ignored(inp_d, plan_d):
    """C karşılanmıyor (N3 düzeltilmiş plan); C'deki E2-002 yürüme 12 => WALK aranmaz, ihlal yok."""
    group(inp_d, C)["reserved"][1]["walk_min"] = 12.0
    p = _n3(plan_d)
    p["served_all"] = False
    p["unserved"] = [{"group_id": C, "seats": 4, "reason": "test"}]
    rep = check(inp_d, p)
    assert rep.ok, show(rep)


# ---------------------------------------------------------------- 13. havuz izni

def test_pooled_partners_allow_n1(inp_d, plan_d):
    """Ş1 <-> Ş2 karşılıklı pool_partners: N1 planı (maliyet tutarlı) => ihlal yok."""
    inp_d["companies"][0]["pool_partners"] = ["S2"]
    inp_d["companies"][1]["pool_partners"] = ["S1"]
    rep = check(inp_d, n1_plan(plan_d))
    assert rep.ok, show(rep)


def test_one_sided_partner_not_enough(inp_d, plan_d):
    """Yalnız Ş1 Ş2'yi listelemiş (karşılıklı değil) => N1 yine {INCOMPATIBLE_COMPANIES, VEHICLE_COMPANY}."""
    inp_d["companies"][0]["pool_partners"] = ["S2"]
    rep = check(inp_d, n1_plan(plan_d))
    assert codes(rep) == {"INCOMPATIBLE_COMPANIES", "VEHICLE_COMPANY"}, show(rep)


# ---------------------------------------------------------------- UNKNOWN_REF

@pytest.mark.parametrize("mutate", [
    pytest.param(lambda p: route(p, "S2-V01").update(vehicle_id="S9-V99"), id="bilinmeyen_arac"),
    pytest.param(lambda p: route(p, "S2-V01").update(type_id="midi27_S1"), id="tip_filoyla_uyusmuyor"),
    pytest.param(lambda p: route(p, "S2-V01").update(type_id="yok"), id="bilinmeyen_tip"),
    pytest.param(lambda p: route(p, "S1-V01")["visits"][1].update(group_id="G-X"), id="bilinmeyen_grup"),
    pytest.param(lambda p: route(p, "S1-V01")["visits"][1].update(stop_id="C"), id="durak_grubun_degil"),
    pytest.param(lambda p: route(p, "S1-V01")["visits"].append(visit(3, "M", B, 1, 510)), id="M_ziyaret"),
    pytest.param(lambda p: route(p, "S1-V01")["visits"][1].update(seq=3), id="seq_bosluklu"),
    pytest.param(lambda p: route(p, "S1-V01").update(company_ids=["S1", "S2"]), id="company_ids_yanlis"),
    pytest.param(lambda p: p.update(instance_id="baska"), id="instance_id"),
    pytest.param(lambda p: p.update(served_all=False, unserved=[{"group_id": "G-X", "seats": 1, "reason": "t"}]),
                 id="unserved_bilinmeyen_grup"),
])
def test_unknown_ref(inp_d, plan_d, mutate):
    """Bilinmeyen araç/tip/grup/durak, M ziyaret, sırasız seq, tutarsız company_ids => UNKNOWN_REF
    (yan etki olarak başka kodlar da çıkabilir)."""
    mutate(plan_d)
    rep = check(inp_d, plan_d)
    assert "UNKNOWN_REF" in codes(rep), show(rep)


# ---------------------------------------------------------------- 14. rastgele örnekler

def simple_plan(inp: PlanningInput) -> dict:
    """Çözücü kullanmayan basit plan: her gruba kendi şirketinden ayrı bir araç.

    Tek duraklı rota: varış = pencere sonu b_g, alış = b_g - t(durak, M); araç içi süre t <= 1,5 t.
    Kapasitesi yeten boş araç yoksa ya da alış T - 90'dan önceyse grup `unserved`.
    Mesafe = dist(durak, M); maliyet = sabit + km x TL/km + λ x km x CO2/km.
    """
    dest, ix, prm = inp.destination.node_id, inp.matrix.index(), inp.params
    types = {t.type_id: t for t in inp.vehicle_types}
    free = list(inp.fleet)
    routes, assigns, unserved = [], [], []
    for g in inp.demand_groups:
        tm = inp.matrix.time_min[ix[g.stop_id]][ix[dest]]
        km = inp.matrix.dist_km[ix[g.stop_id]][ix[dest]]
        arrival = g.window_end_min
        pickup = arrival - tm
        veh = next((v for v in free if v.company_id == g.company_id
                    and effective_capacity(types[v.type_id].seats, prm.capacity_factor) >= g.planned_seats), None)
        if veh is None or pickup < g.shift_start_min - prm.earliest_pickup_offset_min:
            unserved.append({"group_id": g.group_id, "seats": g.planned_seats, "reason": "test: araç yok"})
            continue
        free.remove(veh)
        vt = types[veh.type_id]
        var, co2 = km * vt.var_cost_tl_per_km, km * vt.co2_kg_per_km
        emis = prm.lambda_tl_per_kg_co2 * co2
        routes.append({
            "vehicle_id": veh.vehicle_id, "type_id": vt.type_id, "company_ids": [g.company_id],
            "visits": [visit(1, g.stop_id, g.group_id, g.planned_seats, pickup)],
            "arrival_min": arrival, "distance_km": km, "duration_min": tm,
            "fixed_cost_tl": vt.fixed_cost_tl_per_day, "var_cost_tl": var, "co2_kg": co2,
            "emission_cost_tl": emis, "objective_tl": vt.fixed_cost_tl_per_day + var + emis,
            "_seats": vt.seats,
        })
        people = [(p.employee_id, "REZERVASYON") for p in g.reserved]
        people += [(q.employee_id, "TAHMINI_KOLTUK") for q in g.no_response]
        assigns += [{"employee_id": e, "group_id": g.group_id, "vehicle_id": veh.vehicle_id, "stop_id": g.stop_id,
                     "pickup_min": pickup, "eta_min": arrival, "basis": b} for e, b in people]
    nominal = sum(r.pop("_seats") for r in routes)
    served = sum(r["visits"][0]["seats"] for r in routes)
    totals = {
        "vehicles": len(routes), "seats_capacity": nominal, "planned_seats": served,
        "reserved_seats": served, "forecast_seats": 0, "forecast_expected": 0.0,
        "distance_km": sum(r["distance_km"] for r in routes), "co2_kg": sum(r["co2_kg"] for r in routes),
        "cost_tl": sum(r["fixed_cost_tl"] + r["var_cost_tl"] for r in routes),
        "emission_cost_tl": sum(r["emission_cost_tl"] for r in routes),
        "objective_tl": sum(r["objective_tl"] for r in routes),
    }
    return {
        "instance_id": inp.instance_id, "plan_id": f"{inp.instance_id}-tek_durak", "method": "test_tek_durak",
        "solver_status": "FEASIBLE", "objective_tl": totals["objective_tl"], "served_all": not unserved,
        "unserved": unserved, "routes": routes, "assignments": assigns, "totals": totals,
    }


RANDOM_CASES = (
    [pytest.param(6, s, {}, id=f"n6-s{s}") for s in range(4)]
    + [pytest.param(12, s, {"companies": 2, "vehicles_per_company": 3, "lam": 2.0}, id=f"n12-az-arac-s{s}")
       for s in range(3)]
    + [pytest.param(10, s, {"companies": 2, "pooled": True, "with_bus": True, "lam": 5.0}, id=f"n10-havuz-s{s}")
       for s in range(3)]
)


@pytest.mark.parametrize("n,seed,kw", RANDOM_CASES)
def test_random_simple_plans_ok(n, seed, kw):
    """factory.random_instance + simple_plan => doğrulayıcı ihlal bulmamalı (yanlış pozitif yok)."""
    inp = random_instance(n, seed, **kw)
    plan = PlanOutput.model_validate(simple_plan(inp))
    rep = validate_plan(inp, plan)
    assert rep.ok, show(rep)
    rc = rep.recomputed
    assert rc["served_seats"] + rc["unserved_seats"] == sum(g.planned_seats for g in inp.demand_groups)
    assert rc["objective_tl"] == pytest.approx(plan.totals.objective_tl, abs=0.01)
    if kw.get("vehicles_per_company") == 3:  # 12 grup, en çok 6 araç => mutlaka karşılanmayan var
        assert not plan.served_all and rc["unserved_seats"] > 0


def test_random_plan_mutation_detected():
    """Rastgele planda ilk rotanın varışı pencere sonundan 1 dk sonraya kaydırılırsa (alış da +1, süre aynı)
    => WINDOW; atamalar da kaydırıldığı için başka kod yok."""
    inp = random_instance(6, 1)
    d = simple_plan(inp)
    r = d["routes"][0]
    r["arrival_min"] += 1.0
    r["visits"][0]["pickup_min"] += 1.0
    for a in d["assignments"]:
        if a["vehicle_id"] == r["vehicle_id"]:
            a["pickup_min"] += 1.0
            a["eta_min"] += 1.0
    rep = validate_plan(inp, PlanOutput.model_validate(d))
    assert codes(rep) == {"WINDOW"}, show(rep)


# ---------------------------------------------------------------- komut satırı

def _cli(*args: str) -> subprocess.CompletedProcess:
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    env["PYTHONPATH"] = str(ROOT / "src") + os.pathsep + env.get("PYTHONPATH", "")
    return subprocess.run([sys.executable, "-m", "servisnet.validate.checker", *args], capture_output=True,
                          text=True, encoding="utf-8", cwd=ROOT, env=env, timeout=120)


def test_cli_exit_codes(plan_d, tmp_path):
    """Beklenen plan => çıkış 0; N2 (RIDE_TIME) => çıkış 1 ve kod çıktıda; --json çıktısı ayrıştırılabilir."""
    ok = _cli(str(TOY / "planning_input.json"), str(TOY / "plan_expected.json"))
    assert ok.returncode == 0, ok.stdout + ok.stderr
    assert "0 ihlal" in ok.stdout

    p = plan_d
    r = route(p, "S1-V01")
    r["visits"] = [visit(1, "B", B, 2, 468), visit(2, "A", A, 3, 480)]
    set_costs(r, 21.0, FIX_S1, 42.0)
    set_times(p, A, "S1-V01", 480, 510)
    set_times(p, B, "S1-V01", 468, 510)
    fix_totals(p)
    bad = tmp_path / "plan_n2.json"
    bad.write_text(json.dumps(p, ensure_ascii=False), encoding="utf-8")
    res = _cli(str(TOY / "planning_input.json"), str(bad))
    assert res.returncode == 1, res.stdout + res.stderr
    assert "RIDE_TIME" in res.stdout
    js = _cli(str(TOY / "planning_input.json"), str(bad), "--json")
    assert js.returncode == 1
    rep = json.loads(js.stdout)
    assert rep["ok"] is False and {v["code"] for v in rep["violations"]} == {"RIDE_TIME"}
