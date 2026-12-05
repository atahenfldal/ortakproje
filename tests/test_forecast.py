"""Tahmin (K-08) ve ileri tarihli değerlendirme: sızıntı yok, kova kuralı (K-07) korunur."""
from __future__ import annotations

from datetime import date

import pandas as pd
import pytest

from servisnet.data.generate import generate
from servisnet.dataset import load_dataset
from servisnet.demand.build_input import build_planning_input
from servisnet.forecast.baseline import append_realized, p_hat_m0, p_hat_weekday, p_hat_zero
from servisnet.forecast.evaluate import cutoff_for, evaluate, reservations_from_day, write_report

FNS = (p_hat_m0, p_hat_weekday, p_hat_zero)


@pytest.fixture(scope="module")
def small(tmp_path_factory):
    d = tmp_path_factory.mktemp("sentetik_kucuk")
    generate(d, seed=7, n_days=12, scale=0.15)
    return load_dataset(d)


def _dates(ds) -> list[str]:
    return sorted(ds.history["date"].unique())


def test_no_leakage_from_day_d_and_later(small):
    h = small.history
    D = _dates(small)[8]
    base = {f.__name__: f(h, date.fromisoformat(D), small.employees) for f in FNS}
    h2 = h.copy()
    fut = h2["date"] >= D
    h2.loc[fut, "boarded"] = 1 - h2.loc[fut, "boarded"]
    h2.loc[fut, "pre_notice"] = "CEVAP_YOK"
    for f in FNS:
        assert f(h2, date.fromisoformat(D), small.employees) == base[f.__name__], f.__name__


def test_day_before_can_change_forecast(small):
    h = small.history
    ds_ = _dates(small)
    D, prev = ds_[8], ds_[7]
    rows = h[(h["date"] == prev) & (h["pre_notice"] == "CEVAP_YOK")]
    assert len(rows) > 0
    idx = rows.index[0]
    eid = h.loc[idx, "employee_id"]
    h2 = h.copy()
    h2.loc[idx, "boarded"] = 1 - h2.loc[idx, "boarded"]
    a = p_hat_m0(h, date.fromisoformat(D), small.employees)
    b = p_hat_m0(h2, date.fromisoformat(D), small.employees)
    assert a[eid] != b[eid]


def test_p_hat_range_and_keys(small):
    D = date.fromisoformat(_dates(small)[-1])
    ids = set(small.employees["employee_id"])
    for f in FNS:
        p = f(small.history, D, small.employees)
        assert set(p) == ids
        assert all(0.0 <= v <= 1.0 for v in p.values())
    assert set(p_hat_zero(small.history, D, small.employees).values()) == {0.0}


def _toy_history() -> tuple[pd.DataFrame, pd.DataFrame]:
    emp = pd.DataFrame({"employee_id": ["E1-001", "E1-002", "E2-001"], "company_id": ["S1", "S1", "S2"]})
    rows = [
        ("2026-12-01", "E1-001", 1, "CEVAP_YOK"),
        ("2026-12-02", "E1-001", 1, "CEVAP_YOK"),
        ("2026-12-02", "E1-002", 0, "CEVAP_YOK"),
        ("2026-12-03", "E1-002", 1, "EVET"),       # cevap verilmiş gün: sayılmaz
        ("2026-12-08", "E1-002", 1, "CEVAP_YOK"),  # servis günü: sayılmaz
        ("2026-12-09", "E2-001", 1, "CEVAP_YOK"),  # gelecek: sayılmaz
    ]
    h = pd.DataFrame([{"date": d, "weekday": date.fromisoformat(d).weekday(), "employee_id": e,
                       "company_id": "S" + e[1], "came_office": b, "boarded": b,
                       "origin_stop_id": "", "pre_notice": s, "notice_stop_id": ""} for d, e, b, s in rows])
    return h, emp


def test_m0_shrinkage_formula():
    h, emp = _toy_history()
    p = p_hat_m0(h, date(2026, 12, 8), emp, alpha=5.0)
    pc = 2 / 3  # Ş1: 3 CEVAP_YOK gününde 2 biniş
    assert p["E1-001"] == pytest.approx((2 + 5 * pc) / (2 + 5))
    assert p["E1-002"] == pytest.approx((0 + 5 * pc) / (1 + 5))
    assert p["E2-001"] == pytest.approx(pc)  # Ş2'nin geçmişi yok -> genel oran
    p0 = p_hat_m0(h, date(2026, 12, 8), emp, alpha=0.0)
    assert p0["E1-001"] == 1.0 and p0["E1-002"] == 0.0


def test_weekday_falls_back_to_m0():
    h, emp = _toy_history()
    D = date(2026, 12, 8)  # Salı; geçmişte Salı gözlemi 2026-12-01 (E1-001)
    m0 = p_hat_m0(h, D, emp)
    w = p_hat_weekday(h, D, emp)
    assert w["E1-002"] == pytest.approx(m0["E1-002"])  # Salı gözlemi yok
    assert w["E1-001"] == pytest.approx((1 + 5 * m0["E1-001"]) / (1 + 5))


def test_reserved_employees_get_no_forecast(small):
    D = _dates(small)[-1]
    d = date.fromisoformat(D)
    day = small.history[small.history["date"] == D]
    cut = cutoff_for(small, d)
    assert cut.isoformat() == f"{_prev_day(d)}T20:00:00+03:00"
    res = reservations_from_day(day, d, cut)
    ph = {e: 0.99 for e in small.employees["employee_id"]}
    inp = build_planning_input(instance_id="t", service_date=d, cutoff=cut, employees=small.employees,
                               origins=small.origins, reservations=res, p_hat=ph, stops=small.stops,
                               matrix=small.matrix, config=small.config)
    evet = set(day.loc[day.pre_notice == "EVET", "employee_id"])
    cy = set(day.loc[day.pre_notice == "CEVAP_YOK", "employee_id"])
    reserved = {p.employee_id for g in inp.demand_groups for p in g.reserved}
    no_resp = {p.employee_id for g in inp.demand_groups for p in g.no_response}
    assert reserved == evet and no_resp == cy and not (reserved & no_resp)
    assert sum(g.forecast_expected for g in inp.demand_groups) == pytest.approx(0.99 * len(cy))


def _prev_day(d: date) -> str:
    from datetime import timedelta

    return (d - timedelta(days=1)).isoformat()


def test_evaluate_small(small, tmp_path):
    res = evaluate(small, n_eval_days=3)
    s = res["summary"]
    assert set(s["method"]) == {"M0", "HAFTA_GUNU", "SIFIR"}
    assert set(s["company_id"]) == {"S1", "S2", "TOPLAM"}
    daily = res["daily"]
    assert len(daily) == 3 * 3 * 2
    z = daily[daily.method == "SIFIR"]
    assert (z["planned"] == z["reserved"]).all() and (z["err"] <= 0).all()  # EVET => biner
    assert (daily[["open_seats", "empty_seats"]] >= 0).all().all()
    # gerçekleşen = o gün binenler
    h = small.history
    for r in daily[daily.method == "M0"].itertuples():
        n = int(((h.date == r.date) & (h.company_id == r.company_id) & (h.boarded == 1)).sum())
        assert r.realized == n
    p = write_report(res, small, tmp_path, alpha=5.0, data_arg="kucuk")
    assert p.exists() and (tmp_path / "forecast_eval.csv").exists()


def test_append_realized_feeds_next_day(small):
    h = small.history
    last = _dates(small)[-1]
    nxt = date(2026, 12, 8)
    without = h[h["date"] < last]
    day = h[h["date"] == last][["date", "employee_id", "came_office", "boarded", "pre_notice", "origin_stop_id",
                                "notice_stop_id"]]
    back = append_realized(without, day)
    assert len(back) == len(h)
    assert p_hat_m0(back, nxt, small.employees) == pytest.approx(p_hat_m0(h, nxt, small.employees))
    again = append_realized(back, day)  # aynı günü tekrar eklemek çift saymaz
    assert len(again) == len(h)
    assert p_hat_m0(without, nxt, small.employees) != p_hat_m0(back, nxt, small.employees)
