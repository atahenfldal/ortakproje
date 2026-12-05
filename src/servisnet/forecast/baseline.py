"""Basit talep tahmini (K-08): p̂ₑ = P(çalışan biner | kesimde cevap vermedi).

Yalnız CEVAP_YOK kovasına uygulanır (K-07); EVET ve HAYIR kesin bilgidir.
Girdi YALNIZ `date < service_date` satırlarıdır (sızıntı yok; tests/test_forecast.py denetler).

Yöntemler (ortak imza `f(history, service_date, employees, alpha=5.0) -> {employee_id: p̂}`):
- `p_hat_m0`      M0: çalışanın geçmişte cevap vermediği günlerdeki biniş oranı, şirketin aynı orana
                  α ile çekilmiş:  p̂ₑ = (kₑ + α·p_c) / (nₑ + α).
- `p_hat_weekday` aynı hesap yalnız servis gününün hafta günüyle; az gözlemde çalışanın M0 değerine
                  çekilir: p̂ₑ = (k_w + α·p̂ₑ^M0) / (n_w + α).
- `p_hat_zero`    yalnız rezervasyon: cevap vermeyene 0 koltuk (karşılaştırma tabanı).

`history` biçimi: docs/VERI_SOZLUGU.md (history.csv).
"""
from __future__ import annotations

from datetime import date
from typing import Callable

import pandas as pd

from servisnet.demand.build_input import CEVAP_YOK

COLD_START_PRIOR = 0.5  # VARSAYIM: hiç CEVAP_YOK geçmişi yokken şirket oranı yerine kullanılır
HISTORY_COLUMNS = ["date", "weekday", "employee_id", "company_id", "came_office", "boarded",
                   "origin_stop_id", "pre_notice", "notice_stop_id"]

PHatFn = Callable[..., dict[str, float]]


def _as_date(d) -> date:
    return d if isinstance(d, date) else date.fromisoformat(str(d)[:10])


def _past_no_response(history: pd.DataFrame, service_date, employees: pd.DataFrame) -> pd.DataFrame:
    """D'den önceki, CEVAP_YOK kovasındaki satırlar; şirket çalışan tablosundan eşlenir."""
    sd = pd.Timestamp(_as_date(service_date))
    if history is None or len(history) == 0:
        return pd.DataFrame(columns=["employee_id", "company_id", "boarded", "_date"])
    dates = pd.to_datetime(history["date"].astype(str).str.slice(0, 10))
    h = history.loc[(dates < sd).to_numpy() & (history["pre_notice"].astype(str) == CEVAP_YOK).to_numpy(),
                    ["employee_id", "boarded"]].copy()
    h["_date"] = dates[h.index]
    comp = dict(zip(employees["employee_id"].astype(str), employees["company_id"].astype(str)))
    h["employee_id"] = h["employee_id"].astype(str)
    h["company_id"] = h["employee_id"].map(comp)
    h["boarded"] = pd.to_numeric(h["boarded"]).astype(float)
    return h.dropna(subset=["company_id"])


def _shrunk(k: pd.Series, n: pd.Series, prior: pd.Series, alpha: float) -> pd.Series:
    den = n + alpha
    out = (k + alpha * prior) / den.where(den > 0, 1.0)
    out = out.where(den > 0, prior)
    return out.clip(0.0, 1.0)


def _company_rates(h: pd.DataFrame, employees: pd.DataFrame) -> dict[str, float]:
    glob = float(h["boarded"].mean()) if len(h) else COLD_START_PRIOR
    by = h.groupby("company_id")["boarded"].mean().to_dict() if len(h) else {}
    return {c: float(by.get(c, glob)) for c in employees["company_id"].astype(str).unique()}


def _m0_series(h: pd.DataFrame, employees: pd.DataFrame, alpha: float) -> pd.Series:
    ids = employees["employee_id"].astype(str)
    pc = _company_rates(h, employees)
    prior = pd.Series([pc[c] for c in employees["company_id"].astype(str)], index=ids.to_numpy())
    g = h.groupby("employee_id")["boarded"].agg(["sum", "count"])
    k = g["sum"].reindex(prior.index, fill_value=0.0).astype(float)
    n = g["count"].reindex(prior.index, fill_value=0).astype(float)
    return _shrunk(k, n, prior, alpha)


def _to_dict(s: pd.Series) -> dict[str, float]:
    return {str(e): float(v) for e, v in s.items()}


def p_hat_m0(history: pd.DataFrame, service_date, employees: pd.DataFrame, alpha: float = 5.0) -> dict[str, float]:
    """M0 (K-08): (kₑ + α·p_c) / (nₑ + α), yalnız date < service_date ve pre_notice == CEVAP_YOK satırları."""
    h = _past_no_response(history, service_date, employees)
    return _to_dict(_m0_series(h, employees, alpha))


def p_hat_weekday(history: pd.DataFrame, service_date, employees: pd.DataFrame, alpha: float = 5.0) -> dict[str, float]:
    """Hafta günü M0: servis gününün hafta günündeki CEVAP_YOK günleri; önsel = çalışanın M0 değeri."""
    h = _past_no_response(history, service_date, employees)
    m0 = _m0_series(h, employees, alpha)
    wd = _as_date(service_date).weekday()
    hw = h[h["_date"].dt.day_of_week == wd]
    g = hw.groupby("employee_id")["boarded"].agg(["sum", "count"])
    k = g["sum"].reindex(m0.index, fill_value=0.0).astype(float)
    n = g["count"].reindex(m0.index, fill_value=0).astype(float)
    return _to_dict(_shrunk(k, n, m0, alpha))


def p_hat_zero(history: pd.DataFrame, service_date, employees: pd.DataFrame, alpha: float = 5.0) -> dict[str, float]:
    """Yalnız rezervasyon: cevap vermeyene tahmini koltuk verilmez (p̂ = 0)."""
    return {str(e): 0.0 for e in employees["employee_id"]}


METHODS: dict[str, PHatFn] = {"M0": p_hat_m0, "HAFTA_GUNU": p_hat_weekday, "SIFIR": p_hat_zero}


def append_realized(history: pd.DataFrame, day_rows: pd.DataFrame) -> pd.DataFrame:
    """Gerçekleşen günü geçmişe ekler (rapor 6.7 adım 6 geri besleme); yeni DataFrame döndürür.

    day_rows en az: date, employee_id, came_office, boarded, pre_notice. Eksik `weekday` tarihten,
    `company_id` mevcut geçmişten, durak sütunları boş olarak doldurulur. Aynı (date, employee_id)
    geçmişte varsa yenisiyle DEĞİŞTİRİLİR (aynı günü iki kez eklemek çift sayım yapmaz).
    """
    need = {"date", "employee_id", "came_office", "boarded", "pre_notice"}
    miss = need - set(day_rows.columns)
    if miss:
        raise ValueError(f"day_rows eksik sütunlar: {sorted(miss)}")
    rows = day_rows.copy()
    rows["date"] = rows["date"].astype(str).str.slice(0, 10)
    rows["employee_id"] = rows["employee_id"].astype(str)
    if "weekday" not in rows:
        rows["weekday"] = pd.to_datetime(rows["date"]).dt.day_of_week
    if "company_id" not in rows:
        comp = dict(zip(history["employee_id"].astype(str), history["company_id"].astype(str))) if len(history) else {}
        rows["company_id"] = rows["employee_id"].map(comp).fillna("")
    for c in ("origin_stop_id", "notice_stop_id"):
        if c not in rows:
            rows[c] = ""
    rows = rows[HISTORY_COLUMNS]
    base = history[HISTORY_COLUMNS].copy() if len(history) else pd.DataFrame(columns=HISTORY_COLUMNS)
    base["date"] = base["date"].astype(str).str.slice(0, 10)
    key_new = set(zip(rows["date"], rows["employee_id"]))
    keep = [k not in key_new for k in zip(base["date"], base["employee_id"].astype(str))]
    out = pd.concat([base[keep], rows], ignore_index=True)
    for c in ("weekday", "came_office", "boarded"):
        out[c] = pd.to_numeric(out[c]).astype(int)
    for c in ("origin_stop_id", "notice_stop_id"):
        out[c] = out[c].fillna("").astype(str)
    return out.sort_values(["date", "employee_id"], kind="stable").reset_index(drop=True)


def p_hat_for(method: str) -> PHatFn:
    try:
        return METHODS[method]
    except KeyError:
        raise ValueError(f"bilinmeyen yöntem {method}; seçenekler: {sorted(METHODS)}") from None


__all__ = ["p_hat_m0", "p_hat_weekday", "p_hat_zero", "append_realized", "METHODS", "p_hat_for",
           "COLD_START_PRIOR", "HISTORY_COLUMNS"]
