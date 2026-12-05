"""Rezervasyon + tahmin -> durak talebi -> PlanningInput (K-07).

Kova kuralı: her (çalışan, servis günü) kesim anındaki SON durumuyla tek kovaya girer.
- EVET (bineceğim)     -> seçtiği durakta 1 kesin koltuk
- HAYIR (binmeyeceğim)  -> 0 koltuk (declined_ids'te iz için tutulur)
- CEVAP_YOK             -> varsayılan durağında p_hat (yalnız bu kovaya tahmin uygulanır)
Kesimden sonra gelen değişiklikler bu planı etkilemez. Böylece kesin rezervasyon ile
tahmin aynı kişi için asla birlikte sayılmaz.

Grup anahtarı: (durak, şirket, esneklik sınıfı) -> aynı varış penceresi.
Planlanan koltuk = kesin + ceil(sum p_hat)  (grup başına, contract.forecast_seats).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Mapping

import pandas as pd

from servisnet.contract import (
    Company,
    DemandGroup,
    Destination,
    Matrix,
    NoResponsePassenger,
    Params,
    PlanningInput,
    ReservedPassenger,
    Stop,
    Vehicle,
    VehicleType,
    forecast_seats,
    window_for,
)

EVET, HAYIR, CEVAP_YOK = "EVET", "HAYIR", "CEVAP_YOK"


@dataclass
class StaticConfig:
    scenario: str
    data_label: str
    params: Params
    destination: Destination
    companies: list[Company]
    vehicle_types: list[VehicleType]
    fleet: list[Vehicle]
    notes: list[str]

    @classmethod
    def from_dict(cls, d: dict) -> "StaticConfig":
        return cls(
            scenario=d["scenario"],
            data_label=d["data_label"],
            params=Params(**d.get("params", {})),
            destination=Destination(**d["destination"]),
            companies=[Company(**c) for c in d["companies"]],
            vehicle_types=[VehicleType(**t) for t in d["vehicle_types"]],
            fleet=[Vehicle(**v) for v in d["fleet"]],
            notes=list(d.get("notes", [])),
        )


def resolve_status(reservations: pd.DataFrame, service_date: date, cutoff: datetime) -> pd.DataFrame:
    """Kesimden önceki son kaydı al. Dönüş: employee_id, status, stop_id."""
    if reservations is None or reservations.empty:
        return pd.DataFrame(columns=["employee_id", "status", "stop_id"])
    r = reservations.copy()
    r = r[pd.to_datetime(r["service_date"]).dt.date == service_date]
    ts = pd.to_datetime(r["updated_at"], utc=True)
    r = r[ts <= pd.Timestamp(cutoff).tz_convert("UTC")]
    r = r.assign(_ts=pd.to_datetime(r["updated_at"], utc=True)).sort_values(["employee_id", "_ts"], kind="stable")
    last = r.groupby("employee_id", as_index=False).tail(1)
    bad = set(last["status"]) - {EVET, HAYIR, CEVAP_YOK}
    if bad:
        raise ValueError(f"bilinmeyen rezervasyon durumu: {bad}")
    return last[["employee_id", "status", "stop_id"]].reset_index(drop=True)


def build_planning_input(
    *,
    instance_id: str,
    service_date: date,
    cutoff: datetime,
    employees: pd.DataFrame,
    origins: pd.DataFrame,
    reservations: pd.DataFrame,
    p_hat: Mapping[str, float],
    stops: list[Stop],
    matrix: Matrix,
    config: StaticConfig,
) -> PlanningInput:
    """employees: employee_id, company_id, flex_class, shift_start_min
    origins: employee_id, stop_id, walk_min, is_default (bool)
    reservations: employee_id, service_date, status, stop_id, updated_at
    p_hat: employee_id -> P(biner | cevap yok), yalnız D'den önceki veriden (sızıntı yok)
    """
    status = resolve_status(reservations, service_date, cutoff).set_index("employee_id")
    walk = {(r.employee_id, r.stop_id): float(r.walk_min) for r in origins.itertuples()}
    default_stop = {r.employee_id: r.stop_id for r in origins.itertuples() if bool(r.is_default)}

    groups: dict[tuple[str, str, str], dict] = {}

    def bucket(stop_id: str, emp) -> dict:
        key = (stop_id, emp.company_id, emp.flex_class)
        if key not in groups:
            groups[key] = {"T": float(emp.shift_start_min), "reserved": [], "no_response": [], "declined": []}
        elif abs(groups[key]["T"] - float(emp.shift_start_min)) > 1e-9:
            raise ValueError(f"aynı grupta farklı mesai başlangıcı: {key}")
        return groups[key]

    for emp in employees.sort_values("employee_id").itertuples():
        eid = emp.employee_id
        home = default_stop[eid]
        st = status.loc[eid] if eid in status.index else None
        s = st["status"] if st is not None else CEVAP_YOK
        if s == EVET:
            stop = st["stop_id"] if isinstance(st["stop_id"], str) and st["stop_id"] else home
            if (eid, stop) not in walk:
                raise ValueError(f"{eid}: seçilen durak {stop} çalışanın aday durakları arasında değil")
            bucket(stop, emp)["reserved"].append(ReservedPassenger(employee_id=eid, walk_min=walk[(eid, stop)]))
        elif s == HAYIR:
            bucket(home, emp)["declined"].append(eid)
        else:
            p = float(p_hat.get(eid, 0.0))
            bucket(home, emp)["no_response"].append(
                NoResponsePassenger(employee_id=eid, p_hat=p, walk_min=walk[(eid, home)])
            )

    dg: list[DemandGroup] = []
    for (stop_id, cid, flex), b in sorted(groups.items()):
        a, z = window_for(flex, b["T"])
        exp = sum(p.p_hat for p in b["no_response"])
        dg.append(
            DemandGroup(
                group_id=f"G-{stop_id}-{cid}-{flex}",
                stop_id=stop_id,
                company_id=cid,
                shift_start_min=b["T"],
                window_start_min=a,
                window_end_min=z,
                flex_class=flex,
                reserved=b["reserved"],
                no_response=b["no_response"],
                declined_ids=sorted(b["declined"]),
                forecast_expected=exp,
                planned_seats=len(b["reserved"]) + forecast_seats(exp),
            )
        )
    used_stops = {g.stop_id for g in dg}
    keep = [config.destination.node_id] + [s.stop_id for s in stops if s.stop_id in used_stops]
    return PlanningInput(
        instance_id=instance_id,
        scenario=config.scenario,
        data_label=config.data_label,
        service_date=service_date,
        knowledge_cutoff=cutoff,
        params=config.params,
        destination=config.destination,
        companies=config.companies,
        vehicle_types=config.vehicle_types,
        fleet=config.fleet,
        stops=[s for s in stops if s.stop_id in used_stops],
        demand_groups=dg,
        matrix=sub_matrix(matrix, keep),
        notes=config.notes,
    )


def sub_matrix(m: Matrix, nodes: list[str]) -> Matrix:
    idx = m.index()
    ii = [idx[n] for n in nodes]
    return Matrix(
        nodes=list(nodes),
        time_min=[[m.time_min[i][j] for j in ii] for i in ii],
        dist_km=[[m.dist_km[i][j] for j in ii] for i in ii],
        source=m.source,
    )
