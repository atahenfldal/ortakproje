"""Taşıyıcı manifesti, simüle konum, günün gerçekleşmesi ve geri besleme (rapor 6.7 adım 4–6). toy3 üzerinde."""
from pathlib import Path

import pandas as pd
import pytest

from servisnet.dataset import load_dataset
from servisnet.demo import employee_view, set_reservation
from servisnet.pipeline import REPO, current_reservations, load_run, run_day
from servisnet.report.manifest import manifest_frame
from servisnet.report.metrics import company_kpis, route_table
from servisnet.sim.position import vehicle_position
from servisnet.sim.realize import simulate_day

TOY = REPO / "examples" / "toy3"


@pytest.fixture()
def run(tmp_path):
    return run_day("toy3", runs_root=tmp_path)


def test_run_dir_has_single_plan_read_by_all(run):
    rd: Path = run.run_dir
    for f in ("reservations.csv", "planning_input.json", "plan.json", "validation.json", "manifest.csv", "meta.json"):
        assert (rd / f).exists(), f
    inp, plan, val, meta = load_run(rd)
    assert plan.plan_id == run.plan.plan_id
    assert meta["solver_status"] == plan.solver_status


def test_manifest_matches_plan_and_has_no_employee_ids(run):
    m = manifest_frame(run.inp, run.plan)
    assert m.groupby("arac")["binecek_kisi"].sum().to_dict() == {r.vehicle_id: sum(v.seats for v in r.visits) for r in run.plan.routes}
    text = m.to_csv(index=False)
    assert "E1-" not in text and "E2-" not in text
    s1 = m[m.arac == "S1-V01"]
    assert list(s1.durak) == ["A", "B"] and list(s1.alis_saati) == ["07:58", "08:10"] and set(s1.maslak_varis) == {"08:30"}


def test_panel_numbers_come_from_same_plan(run):
    k = company_kpis(run.inp, run.plan).set_index("sirket")
    rt = route_table(run.inp, run.plan)
    assert k["arac"].sum() == run.plan.totals.vehicles
    assert abs(k["maliyet_tl_gun"].sum() - run.plan.totals.cost_tl) < 0.01
    assert abs(k["co2_kg_gun"].sum() - run.plan.totals.co2_kg) < 0.01
    assert abs(rt["km"].sum() - run.plan.totals.distance_km) < 1e-6
    assert rt["en_buyuk_sure_orani"].max() <= run.inp.params.max_ride_ratio + 1e-9


def test_simulated_position_states(run):
    r = next(x for x in run.plan.routes if x.vehicle_id == "S1-V01")
    assert vehicle_position(run.inp, r, 470)["durum"] == "kalkmadı"
    mid = vehicle_position(run.inp, r, 485)
    assert mid["durum"] == "yolda" and mid["sonraki"] == "B" and mid["etiket"] == "SİMÜLASYON"
    assert vehicle_position(run.inp, r, 520)["durum"] == "varıldı"


def test_employee_view_shows_stop_departure_eta(run):
    ds = load_dataset(TOY)
    v = employee_view(ds, run.inp, run.plan, ds.reservations, "E1-001")
    assert v.assignment is not None
    assert v.assignment["stop_id"] == "A" and v.assignment["vehicle_id"] == "S1-V01"
    declined = employee_view(ds, run.inp, run.plan, ds.reservations, "E1-003")
    assert declined.assignment is None and declined.status == "HAYIR"


def test_reservation_change_updates_plan(tmp_path):
    ds = load_dataset(TOY)
    r0 = run_day("toy3", runs_root=tmp_path)
    cur = current_reservations(ds, r0.run_dir)
    for eid in ("E1-006", "E1-007"):
        cur = set_reservation(r0.run_dir, cur, ds, eid, "HAYIR")
    r1 = run_day("toy3", runs_root=tmp_path)
    s1 = next(x for x in r1.plan.routes if x.vehicle_id == "S1-V01")
    assert [v.stop_id for v in s1.visits] == ["A"] and s1.distance_km == pytest.approx(15.0)
    assert r1.validation is None or r1.validation["ok"]


def test_simulated_day_boards_reserved_and_counts_unserved(run):
    ds = load_dataset(TOY)
    out = simulate_day(ds, run.inp, run.plan, ds.reservations, ds.p_hat, seed=7)
    rid = out.riders.set_index("employee_id")
    # EVET diyen herkes planlı araca biner (toy'da kapasite yeterli)
    for eid in ("E1-001", "E1-002", "E1-006", "E1-007", "E2-001", "E2-002", "E2-003"):
        assert rid.loc[eid, "durum"] == "bindi", eid
    assert rid.loc["E1-003", "durum"] == "binmedi"
    assert (out.vehicles["binen"] <= out.vehicles["koltuk"]).all()
    assert set(out.history_rows.columns) >= {"date", "weekday", "employee_id", "company_id", "came_office", "boarded",
                                            "origin_stop_id", "pre_notice", "notice_stop_id"}
