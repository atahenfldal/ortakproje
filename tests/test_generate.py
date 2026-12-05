"""Sentetik veri üreticisi (R 7.3) ve yerel süre matrisi (K-06)."""
from __future__ import annotations

import json
import math
from datetime import date, datetime
from pathlib import Path

import pandas as pd
import pytest

from servisnet.contract import PlanningInput
from servisnet.data.generate import OUTPUT_FILES, business_days_before, generate
from servisnet.dataset import load_dataset, planning_input_from_dataset
from servisnet.forecast.baseline import p_hat_m0
from servisnet.geo.matrix import (
    BOSPHORUS_PENALTY_MIN,
    CIRCUITY,
    SOURCE,
    SPEED_KMH,
    build_matrix,
    haversine_km,
    side_of,
    transit_estimate_min,
)

SERVICE = date(2026, 12, 8)


@pytest.fixture(scope="module")
def full(tmp_path_factory) -> Path:
    d = tmp_path_factory.mktemp("sentetik")
    generate(d, seed=496)
    return d


def _csv(p: Path) -> pd.DataFrame:
    return pd.read_csv(p, dtype=str, keep_default_na=False)


def _hist(full: Path) -> pd.DataFrame:
    return pd.read_csv(full / "history.csv", dtype={"employee_id": str, "company_id": str, "origin_stop_id": str,
                                                    "notice_stop_id": str}, keep_default_na=False)


# ------------------------------------------------------------------ belirlenimcilik

def test_same_seed_same_bytes(tmp_path):
    a, b, c = tmp_path / "a", tmp_path / "b", tmp_path / "c"
    ma = generate(a, seed=11, n_days=8, scale=0.1)
    mb = generate(b, seed=11, n_days=8, scale=0.1)
    generate(c, seed=12, n_days=8, scale=0.1)
    assert ma["files_sha256"] == mb["files_sha256"]
    for f in OUTPUT_FILES + ["manifest.json"]:
        assert (a / f).read_bytes() == (b / f).read_bytes(), f
    assert (a / "history.csv").read_bytes() != (c / "history.csv").read_bytes()
    assert b"\r\n" not in (a / "history.csv").read_bytes()


# ------------------------------------------------------------------ boyutlar ve takvim

def test_employee_counts(full):
    e = _csv(full / "employees.csv")
    n = e.groupby("company_id").size().to_dict()
    assert n == {"S1": 350, "S2": 520}
    assert e["employee_id"].is_unique
    assert set(e.loc[e.company_id == "S1", "employee_id"]) == {f"E1-{i:03d}" for i in range(1, 351)}
    assert set(e.loc[e.company_id == "S2", "employee_id"]) == {f"E2-{i:03d}" for i in range(1, 521)}
    assert set(e["flex_class"]) <= {"sabit", "esnek30", "tam_esnek"}
    assert set(e["shift_start_min"]) == {"510"}


def test_history_shape_and_calendar(full):
    h = _hist(full)
    assert len(h) == 870 * 66
    dates = sorted(h["date"].unique())
    assert len(dates) == 66
    ds = [date.fromisoformat(x) for x in dates]
    assert all(d.weekday() < 5 for d in ds)
    assert ds[-1] == date(2026, 12, 7) and max(ds) < SERVICE
    assert date(2026, 10, 29) not in ds
    assert ds == business_days_before(SERVICE, 66, {date(2026, 10, 29)})
    assert (h.groupby("date").size() == 870).all()
    assert (h["weekday"] == [date.fromisoformat(x).weekday() for x in h["date"]]).all()


def test_calibration_targets(full):
    h = _hist(full)
    daily = h.groupby(["date", "company_id"])["boarded"].sum().unstack()
    assert abs(daily["S1"].mean() - 184) <= 6
    assert abs(daily["S2"].mean() - 260) <= 8
    assert daily["S1"].std() > 0 and daily["S2"].std() > 0
    man = json.loads((full / "manifest.json").read_text(encoding="utf-8"))
    assert 0.85 < man["calibration"]["S1"]["r_board"] < 0.91  # R 6.6: Ş1'de ~%88


def test_events_are_consistent(full):
    h = _hist(full)
    assert ((h.boarded == 1) <= (h.came_office == 1)).all()                       # binen ofise gelmiştir
    ev, hy, cy = (h.pre_notice == "EVET"), (h.pre_notice == "HAYIR"), (h.pre_notice == "CEVAP_YOK")
    assert (ev | hy | cy).all()
    assert (h.loc[ev, "boarded"] == 1).all() and (h.loc[hy, "boarded"] == 0).all()
    assert (h.loc[ev, "notice_stop_id"] == h.loc[ev, "origin_stop_id"]).all()
    assert (h.loc[~ev, "notice_stop_id"] == "").all()
    assert ((h.origin_stop_id != "") == (h.came_office == 1)).all()
    org = _csv(full / "origins.csv")
    pairs = set(zip(org.employee_id, org.stop_id))
    came = h[h.came_office == 1]
    assert all(p in pairs for p in zip(came.employee_id, came.origin_stop_id))


# ------------------------------------------------------------------ duraklar, başlangıç noktaları

def test_origins_walk_and_default(full):
    org = pd.read_csv(full / "origins.csv", dtype={"employee_id": str, "stop_id": str})
    assert org["walk_min"].between(1.0, 10.0).all()
    d = org.groupby("employee_id")["is_default"].sum()
    assert len(d) == 870 and (d == 1).all()
    k = org.groupby("employee_id").size()
    assert k.between(1, 3).all()
    assert not org.duplicated(["employee_id", "stop_id"]).any()
    # varsayılan durak çalışanın ikamet ilçesinde
    st = _csv(full / "stops.csv").set_index("stop_id")
    e = _csv(full / "employees.csv").set_index("employee_id")
    dflt = org[org.is_default]
    assert (st.loc[dflt.stop_id, "district"].to_numpy() == e.loc[dflt.employee_id, "home_district"].to_numpy()).all()


def test_stops(full):
    st = pd.read_csv(full / "stops.csv", dtype={"stop_id": str})
    assert len(st) == 120 and st["stop_id"].is_unique
    assert st["stop_id"].str.fullmatch(r"D\d{3}").all()
    per = st.groupby("district").size()
    assert len(per) == 18 and per.min() >= 2
    assert st["label"].str.contains("sentetik durak").all()
    assert all(side_of(r.lat, r.lon) == r.side for r in st.itertuples())


def test_reservations_and_day_truth(full):
    cfg = json.loads((full / "config.json").read_text(encoding="utf-8"))
    cut = datetime.fromisoformat(cfg["knowledge_cutoff"])
    r = _csv(full / "reservations.csv")
    assert set(r["status"]) <= {"EVET", "HAYIR"} and r["employee_id"].is_unique
    assert all(datetime.fromisoformat(t) < cut for t in r["updated_at"])
    assert (r["service_date"] == "2026-12-08").all()
    t = _csv(full / "day_truth.csv").set_index("employee_id")
    assert len(t) == 870
    ev = r[r.status == "EVET"]
    assert (t.loc[ev.employee_id, "boarded"] == "1").all()
    assert (t.loc[ev.employee_id, "origin_stop_id"].to_numpy() == ev.stop_id.to_numpy()).all()
    hy = r[r.status == "HAYIR"]
    assert (t.loc[hy.employee_id, "boarded"] == "0").all()


def test_no_name_or_address_columns(full):
    forbidden = {"name", "isim", "ad", "soyad", "adsoyad", "adres", "address", "telefon", "phone", "email", "eposta",
                 "tc", "tckn", "kimlik", "mahalle", "sokak", "cadde"}
    for p in full.glob("*.csv"):
        cols = pd.read_csv(p, nrows=0).columns
        for c in cols:
            assert not (set(c.lower().replace("-", "_").split("_")) & forbidden), (p.name, c)
    e = _csv(full / "employees.csv")
    assert e["employee_id"].str.fullmatch(r"E[12]-\d{3}").all()


# ------------------------------------------------------------------ dataset.py ile uyum

def test_load_dataset_and_planning_input(full):
    ds = load_dataset(full)
    assert ds.service_date == SERVICE and ds.config.data_label == "SENTETIK"
    ph = p_hat_m0(ds.history, ds.service_date, ds.employees)
    inp = planning_input_from_dataset(ds, p_hat=ph)
    assert isinstance(inp, PlanningInput)
    PlanningInput.model_validate_json(inp.model_dump_json())  # gidiş-dönüş geçerli
    assert inp.data_label == "SENTETIK" and inp.params.lambda_tl_per_kg_co2 == 0
    n_evet = int((ds.reservations.status == "EVET").sum())
    assert sum(len(g.reserved) for g in inp.demand_groups) == n_evet
    n_in = sum(len(g.reserved) + len(g.no_response) + len(g.declined_ids) for g in inp.demand_groups)
    assert n_in == 870
    fleet = pd.Series([v.type_id for v in inp.fleet]).value_counts().to_dict()
    assert fleet == {"midi27_S1": 12, "midi27_S2": 16, "bus45_S2": 4}
    assert ds.matrix.nodes[0] == "M" and len(ds.matrix.nodes) == 121
    assert ds.matrix.source == SOURCE


# ------------------------------------------------------------------ matris (K-06)

def test_build_matrix_rules():
    pts = {"A": (41.06, 29.00, "Avrupa"), "M": (41.1086, 29.0207, "Avrupa"), "B": (41.02, 29.04, "Anadolu")}
    m = build_matrix(pts, "M")
    assert m.nodes == ["M", "A", "B"] and m.source == SOURCE == "SENTETIK_HAVERSINE_v1 (K-06)"
    i = m.index()
    for n in m.nodes:
        assert m.time_min[i[n]][i[n]] == 0 and m.dist_km[i[n]][i[n]] == 0
    km_am = haversine_km(41.06, 29.00, 41.1086, 29.0207) * CIRCUITY
    assert m.dist_km[i["A"]][i["M"]] == pytest.approx(km_am, abs=1e-3)
    assert m.time_min[i["A"]][i["M"]] == pytest.approx(km_am / SPEED_KMH * 60, abs=0.01)
    km_bm = haversine_km(41.02, 29.04, 41.1086, 29.0207) * CIRCUITY
    assert m.time_min[i["B"]][i["M"]] == pytest.approx(km_bm / 22 * 60 + BOSPHORUS_PENALTY_MIN, abs=0.01)
    assert BOSPHORUS_PENALTY_MIN == 15 and SPEED_KMH == 22 and CIRCUITY == 1.35
    for a in m.nodes:
        for b in m.nodes:
            assert m.time_min[i[a]][i[b]] == m.time_min[i[b]][i[a]]


def test_dataset_matrix_bosphorus(full):
    ds = load_dataset(full)
    st = pd.read_csv(full / "stops.csv", dtype={"stop_id": str}).set_index("stop_id")
    i = ds.matrix.index()
    for sid in ("D001", st.index[st.side == "Anadolu"][0]):
        km = ds.matrix.dist_km[i[sid]][i["M"]]
        extra = BOSPHORUS_PENALTY_MIN if st.loc[sid, "side"] == "Anadolu" else 0
        assert ds.matrix.time_min[i[sid]][i["M"]] == pytest.approx(km / SPEED_KMH * 60 + extra, abs=0.02)


def test_transit_estimate():
    assert transit_estimate_min(5, 20, False) == pytest.approx(5 + 10 + 60)
    assert transit_estimate_min(5, 20, True) == pytest.approx(5 + 10 + 60 + 10)
    assert side_of(41.1086, 29.0207) == "Avrupa" and side_of(41.02, 29.06) == "Anadolu"
    assert math.isclose(haversine_km(41.0, 29.0, 41.0, 29.0), 0.0)
