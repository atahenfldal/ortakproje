"""Demo durumu: demo saati, rezervasyon değişikliği, çalışan görünümü.

Demo saati SİMÜLASYON'dur: kesimden (D−1 20:00) bir saat önce sabitlenir; böylece demo hangi
gün açılırsa açılsın aynı kurala göre çalışır. Çalışan ekranı ve şirket paneli aynı plan.json'u okur.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

import pandas as pd

from servisnet.contract import PlanningInput, PlanOutput, fmt_min
from servisnet.dataset import Dataset
from servisnet.demand.build_input import CEVAP_YOK, EVET, HAYIR, resolve_status

LABELS = {
    "KESIN": "KESİN REZERVASYON (çalışan bildirimi)",
    "TAHMIN": "TAHMİN (geçmiş veriden hesaplandı)",
    "SIM": "SİMÜLASYON (gerçek veri değil)",
    "HESAP": "HESAPLANAN (plan çıktısından)",
    "SENTETIK": "SENTETİK VERİ",
}


def demo_clock(ds: Dataset) -> datetime:
    return ds.cutoff - timedelta(hours=1)


def set_reservation(run_dir: Path, current: pd.DataFrame, ds: Dataset, employee_id: str, status: str,
                    stop_id: str = "", at: Optional[datetime] = None) -> pd.DataFrame:
    if status not in (EVET, HAYIR, CEVAP_YOK):
        raise ValueError(status)
    if at is None:
        # Demo saati sabit (kesim − 1 sa). Çalışanın kesimden önce daha geç bir kaydı varsa (ör. toy3'te E1-003,
        # 19:30) demo değişikliği ondan 1 sn sonraya yazılır; yoksa "son kayıt" kuralı (K-07) değişikliği yok sayardı.
        at = demo_clock(ds)
        mine = current[(current["employee_id"].astype(str) == employee_id)
                       & (pd.to_datetime(current["service_date"]).dt.date == ds.service_date)] if len(current) else current
        if len(mine):
            ts = pd.to_datetime(mine["updated_at"], utc=True)
            cut = pd.Timestamp(ds.cutoff).tz_convert("UTC")
            before = ts[ts <= cut]
            if len(before) and before.max() >= pd.Timestamp(at).tz_convert("UTC"):
                at = min(before.max() + pd.Timedelta(seconds=1), cut).tz_convert(pd.Timestamp(at).tz).to_pydatetime()
    row = pd.DataFrame([{"employee_id": employee_id, "service_date": ds.service_date.isoformat(), "status": status,
                         "stop_id": stop_id if status == EVET else "", "updated_at": at.isoformat()}])
    out = pd.concat([current.astype(str), row.astype(str)], ignore_index=True)
    run_dir.mkdir(parents=True, exist_ok=True)
    out.to_csv(run_dir / "reservations.csv", index=False)
    return out


@dataclass
class EmployeeView:
    employee_id: str
    company: str
    status: str
    chosen_stop: str
    origins: list[tuple[str, str, float, bool]]   # stop_id, label, walk_min, is_default
    window: tuple[float, float]
    assignment: Optional[dict]
    transit_min: Optional[float]
    direct_min: Optional[float]
    note: str


def employee_view(ds: Dataset, inp: PlanningInput, plan: PlanOutput, reservations: pd.DataFrame, eid: str) -> EmployeeView:
    st = resolve_status(reservations, ds.service_date, ds.cutoff).set_index("employee_id")
    status = st.loc[eid, "status"] if eid in st.index else CEVAP_YOK
    chosen = st.loc[eid, "stop_id"] if eid in st.index else ""
    labels = {s.stop_id: s.label for s in ds.stops}
    emp = ds.employees.set_index("employee_id").loc[eid]
    org = ds.origins[ds.origins.employee_id == eid]
    origins = [(r.stop_id, labels.get(r.stop_id, r.stop_id), float(r.walk_min), bool(r.is_default)) for r in org.itertuples()]
    from servisnet.contract import window_for

    win = window_for(emp.flex_class, float(emp.shift_start_min))
    a = next((x for x in plan.assignments if x.employee_id == eid), None)
    stop = a.stop_id if a else (chosen or next(o[0] for o in origins if o[3]))
    walk = next((o[2] for o in origins if o[0] == stop), 0.0)
    idx = ds.matrix.index()
    dest = idx[ds.config.destination.node_id]
    direct = ds.matrix.time_min[idx[stop]][dest] if stop in idx else None
    km = ds.matrix.dist_km[idx[stop]][dest] if stop in idx else None
    transit = None
    if km is not None:
        transit = transit_estimate(walk, km, _crosses(ds, stop))
    comp = next(c.name for c in ds.config.companies if c.company_id == emp.company_id)
    if status == HAYIR:
        note = "Yarın binmeyeceğinizi bildirdiniz; size koltuk ayrılmadı."
    elif a and a.basis == "REZERVASYON":
        note = "Kesin rezervasyonunuz plana girdi."
    elif a:
        note = "Yanıt vermediniz; durağınız için geçmiş veriden tahmini koltuk ayrıldı (garanti değil)."
    else:
        note = "Bu plan sizin için koltuk içermiyor."
    asg = None
    if a:
        asg = {"vehicle_id": a.vehicle_id, "stop_id": a.stop_id, "stop_label": labels.get(a.stop_id, a.stop_id),
               "pickup": fmt_min(a.pickup_min), "eta": fmt_min(a.eta_min), "basis": a.basis,
               "ride_min": a.eta_min - a.pickup_min}
    return EmployeeView(eid, comp, status, chosen, origins, win, asg, transit, direct, note)


def _crosses(ds: Dataset, stop_id: str) -> bool:
    try:
        from servisnet.geo.matrix import side_of  # type: ignore
    except ImportError:
        return False
    s = next((x for x in ds.stops if x.stop_id == stop_id), None)
    if s is None or s.lat is None:
        return False
    d = ds.config.destination
    return side_of(s.lat, s.lon) != side_of(d.lat, d.lon)


def transit_estimate(walk_min: float, road_km: float, cross_bosphorus: bool) -> float:
    """TAHMİN: toplu taşıma kapıdan kapıya süre (K-06). Gerçek toplu taşıma verisi değildir."""
    try:
        from servisnet.geo.matrix import transit_estimate_min  # type: ignore

        return float(transit_estimate_min(walk_min, road_km, cross_bosphorus))
    except ImportError:
        return walk_min + 10 + road_km / 20 * 60 + (10 if cross_bosphorus else 0)
