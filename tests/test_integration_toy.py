"""I1: toy3 uçtan uca — rezervasyon -> talep -> planlayıcı -> bağımsız doğrulayıcı -> çalışan görünümü + panel.

Hikâye: E1-006 ve E1-007 (B durağı) 'binmeyeceğim' der -> B rotadan çıkar ->
S1-V01 A->M, A'dan alış 07:58 -> 08:00, 16 -> 15 km. Çalışan ekranı ve panel aynı plan.json'u okur.
"""
from pathlib import Path

import pytest

from servisnet.dataset import load_dataset
from servisnet.demo import employee_view, set_reservation
from servisnet.pipeline import current_reservations, load_run, run_day
from servisnet.report.manifest import manifest_frame
from servisnet.report.metrics import company_kpis, route_table

checker = pytest.importorskip("servisnet.validate.checker")
TOY = Path(__file__).resolve().parents[1] / "examples" / "toy3"


def test_toy_end_to_end(tmp_path):
    r = run_day("toy3", runs_root=tmp_path, method="auto")
    assert r.validation is not None and r.validation["ok"], r.validation
    assert r.plan.totals.objective_tl == pytest.approx(12580.04, abs=0.01)

    ds = load_dataset(TOY)
    inp, plan, val, meta = load_run(r.run_dir)
    v = employee_view(ds, inp, plan, current_reservations(ds, r.run_dir), "E1-001")
    assert (v.assignment["pickup"], v.assignment["eta"], v.assignment["vehicle_id"]) == ("07:58", "08:30", "S1-V01")

    k = company_kpis(inp, plan).set_index("sirket")
    assert k.loc["Ş1", "arac"] == 1 and k.loc["Ş1", "planlanan_yolcu"] == 5
    assert k.loc["Ş1", "maliyet_tl_gun"] + k.loc["Ş2", "maliyet_tl_gun"] == pytest.approx(plan.totals.cost_tl)
    # panel ile doğrulayıcı aynı sayıları görür
    rec = val["recomputed"]
    assert rec["vehicles"] == plan.totals.vehicles
    assert rec["distance_km"] == pytest.approx(route_table(inp, plan)["km"].sum())
    assert rec["cost_tl"] == pytest.approx(plan.totals.cost_tl, abs=0.01)
    assert manifest_frame(inp, plan)["binecek_kisi"].sum() == 9

    # çalışan tercih değiştirir -> yeniden plan
    res = current_reservations(ds, r.run_dir)
    res = set_reservation(r.run_dir, res, ds, "E1-006", "HAYIR")
    res = set_reservation(r.run_dir, res, ds, "E1-007", "HAYIR")
    r2 = run_day("toy3", runs_root=tmp_path)
    assert r2.validation["ok"]
    s1 = next(x for x in r2.plan.routes if x.vehicle_id == "S1-V01")
    assert [(x.stop_id, x.pickup_min) for x in s1.visits] == [("A", 480)] and s1.distance_km == 15
    v2 = employee_view(ds, r2.inp, r2.plan, current_reservations(ds, r2.run_dir), "E1-001")
    assert v2.assignment["pickup"] == "08:00"
    v3 = employee_view(ds, r2.inp, r2.plan, current_reservations(ds, r2.run_dir), "E1-006")
    assert v3.status == "HAYIR" and v3.assignment is None
