"""Rezervasyon -> talep grubu kuralı (K-07)."""
from pathlib import Path

import pandas as pd

from servisnet.contract import load_input
from servisnet.dataset import load_dataset, planning_input_from_dataset
from servisnet.demand.build_input import resolve_status

TOY = Path(__file__).resolve().parents[1] / "examples" / "toy3"


def test_builder_reproduces_committed_input():
    ds = load_dataset(TOY)
    built = planning_input_from_dataset(ds)
    assert built.model_dump(mode="json") == load_input(TOY / "planning_input.json").model_dump(mode="json")


def test_cutoff_and_latest_status():
    ds = load_dataset(TOY)
    st = resolve_status(ds.reservations, ds.service_date, ds.cutoff).set_index("employee_id")["status"]
    assert st["E1-003"] == "HAYIR"          # 18:00 EVET -> 19:30 HAYIR: son kayıt geçerli
    assert "E2-004" not in st.index          # 21:15 kaydı kesimden (20:00) sonra -> cevap yok


def test_preference_change_updates_stop_demand():
    ds = load_dataset(TOY)
    res = ds.reservations.copy()
    extra = pd.DataFrame([
        {"employee_id": e, "service_date": "2026-12-08", "status": "HAYIR", "stop_id": "", "updated_at": "2026-12-07T19:50:00+03:00"}
        for e in ("E1-006", "E1-007")
    ])
    inp = planning_input_from_dataset(ds, reservations=pd.concat([res, extra], ignore_index=True))
    g = {x.group_id: x for x in inp.demand_groups}
    assert g["G-B-S1-esnek30"].planned_seats == 0
    assert g["G-B-S1-esnek30"].declined_ids == ["E1-006", "E1-007"]
    assert g["G-A-S1-sabit"].planned_seats == 3


def test_no_response_only_gets_forecast():
    ds = load_dataset(TOY)
    inp = planning_input_from_dataset(ds, p_hat={"E1-004": 0.5, "E1-005": 0.4, "E2-004": 0.3, "E1-001": 0.99})
    g = {x.group_id: x for x in inp.demand_groups}
    # E1-001 kesin rezervasyonlu: p_hat verilse bile tahmine girmez (çift sayım yok)
    assert g["G-A-S1-sabit"].forecast_expected == 0.9
