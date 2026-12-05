"""ServisNet ortak veri sözleşmesi (v0.1).

Tek doğruluk kaynağı budur: veri/talep tarafı `PlanningInput` üretir, rota tarafı
`PlanOutput` döndürür, doğrulayıcı ve arayüz ikisini de buradan okur.

Birimler (docs/SOZLESME.md):
- zaman: servis gününün 00:00'ından itibaren dakika (Europe/Istanbul), float
- mesafe: km, para: TL (TRY), emisyon: kg CO2
"""
from __future__ import annotations

import json
import math
from datetime import date, datetime
from pathlib import Path
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator

SCHEMA_VERSION = "0.1"

DataLabel = Literal["TOY", "SENTETIK", "GOZLEM"]
FlexClass = Literal["sabit", "esnek30", "tam_esnek"]
SolverStatus = Literal["OPTIMAL", "FEASIBLE", "INFEASIBLE", "NO_SOLUTION", "ERROR"]
Basis = Literal["REZERVASYON", "TAHMINI_KOLTUK"]

# Varış penceresi = [T + bas, T + bit]  (rapor 6.4, anket soru 4)
FLEX_WINDOWS: dict[str, tuple[int, int]] = {
    "sabit": (-30, 0),
    "esnek30": (-30, 30),
    "tam_esnek": (-60, 60),
}


class _M(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Params(_M):
    capacity_factor: float = 0.90          # rapor 6.4 / KE1 H5: %90 konfor sınırı
    max_ride_ratio: float = 1.5            # rapor 6.4 kısıt 5
    earliest_pickup_offset_min: float = 90  # rapor 6.4 kısıt 4, KE1 H1: alış >= T-90
    max_walk_min: float = 10               # rapor 6.4 kısıt 7
    dwell_min_per_stop: float = 0          # VARSAYIM (belgede yok) K-03
    arrival_buffer_min: float = 0          # VARSAYIM (belgede yok) K-03
    lambda_tl_per_kg_co2: float = 0.0      # rapor 6.4: değer verilmemiş, K-05
    forecast_rounding: Literal["ceil_per_group"] = "ceil_per_group"  # K-07


class Company(_M):
    company_id: str
    name: str
    shift_start_min: float
    pool_partners: list[str] = Field(default_factory=list)


class VehicleType(_M):
    type_id: str
    seats: int
    fixed_cost_tl_per_day: float
    var_cost_tl_per_km: float
    co2_kg_per_km: float
    source: str = ""


class Vehicle(_M):
    vehicle_id: str
    type_id: str
    company_id: str


class Stop(_M):
    stop_id: str
    label: str
    lat: Optional[float] = None
    lon: Optional[float] = None
    district: Optional[str] = None


class Destination(_M):
    node_id: str = "M"
    label: str = "Maslak"
    lat: Optional[float] = None
    lon: Optional[float] = None


class ReservedPassenger(_M):
    employee_id: str
    walk_min: float


class NoResponsePassenger(_M):
    employee_id: str
    p_hat: float = Field(ge=0.0, le=1.0)
    walk_min: float


class DemandGroup(_M):
    """Aynı durak, aynı şirket, aynı varış penceresindeki yolcular."""

    group_id: str
    stop_id: str
    company_id: str
    shift_start_min: float
    window_start_min: float
    window_end_min: float
    flex_class: FlexClass
    reserved: list[ReservedPassenger] = Field(default_factory=list)
    no_response: list[NoResponsePassenger] = Field(default_factory=list)
    declined_ids: list[str] = Field(default_factory=list)
    forecast_expected: float = 0.0
    planned_seats: int

    @model_validator(mode="after")
    def _check(self) -> "DemandGroup":
        if self.window_start_min > self.window_end_min:
            raise ValueError(f"{self.group_id}: pencere başlangıcı bitişten sonra")
        exp = sum(p.p_hat for p in self.no_response)
        if abs(exp - self.forecast_expected) > 1e-6:
            raise ValueError(f"{self.group_id}: forecast_expected != sum(p_hat)")
        if self.planned_seats != len(self.reserved) + forecast_seats(exp):
            raise ValueError(f"{self.group_id}: planned_seats = kesin + ceil(sum p_hat) olmalı")
        return self

    @property
    def reserved_seats(self) -> int:
        return len(self.reserved)

    @property
    def forecast_seat_count(self) -> int:
        return self.planned_seats - len(self.reserved)


class Matrix(_M):
    nodes: list[str]
    time_min: list[list[float]]
    dist_km: list[list[float]]
    source: str

    @model_validator(mode="after")
    def _shape(self) -> "Matrix":
        n = len(self.nodes)
        for name, m in (("time_min", self.time_min), ("dist_km", self.dist_km)):
            if len(m) != n or any(len(r) != n for r in m):
                raise ValueError(f"{name} {n}x{n} olmalı")
        return self

    def index(self) -> dict[str, int]:
        return {n: i for i, n in enumerate(self.nodes)}


class PlanningInput(_M):
    schema_version: str = SCHEMA_VERSION
    instance_id: str
    scenario: str
    data_label: DataLabel
    service_date: date
    period: Literal["sabah"] = "sabah"
    timezone: str = "Europe/Istanbul"
    knowledge_cutoff: datetime
    params: Params
    destination: Destination
    companies: list[Company]
    vehicle_types: list[VehicleType]
    fleet: list[Vehicle]
    stops: list[Stop]
    demand_groups: list[DemandGroup]
    matrix: Matrix
    notes: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _refs(self) -> "PlanningInput":
        comp = {c.company_id for c in self.companies}
        types = {t.type_id for t in self.vehicle_types}
        stops = {s.stop_id for s in self.stops}
        nodes = set(self.matrix.nodes)
        if self.destination.node_id not in nodes:
            raise ValueError("varış düğümü matriste yok")
        for v in self.fleet:
            if v.type_id not in types or v.company_id not in comp:
                raise ValueError(f"araç {v.vehicle_id}: bilinmeyen tip/şirket")
        seen: set[str] = set()
        for g in self.demand_groups:
            if g.company_id not in comp or g.stop_id not in stops or g.stop_id not in nodes:
                raise ValueError(f"grup {g.group_id}: bilinmeyen şirket/durak")
            ids = [p.employee_id for p in g.reserved] + [p.employee_id for p in g.no_response] + list(g.declined_ids)
            dup = seen.intersection(ids)
            if dup or len(set(ids)) != len(ids):
                raise ValueError(f"çalışan birden fazla kovada: {sorted(dup)}")
            seen.update(ids)
        if len({g.group_id for g in self.demand_groups}) != len(self.demand_groups):
            raise ValueError("group_id tekil olmalı")
        return self

    # yardımcılar
    def company(self, cid: str) -> Company:
        return next(c for c in self.companies if c.company_id == cid)

    def vtype(self, tid: str) -> VehicleType:
        return next(t for t in self.vehicle_types if t.type_id == tid)

    def group(self, gid: str) -> DemandGroup:
        return next(g for g in self.demand_groups if g.group_id == gid)


class Visit(_M):
    seq: int
    stop_id: str
    group_id: str
    seats: int
    pickup_min: float


class Route(_M):
    vehicle_id: str
    type_id: str
    company_ids: list[str]
    visits: list[Visit]
    arrival_min: float
    distance_km: float
    duration_min: float
    fixed_cost_tl: float
    var_cost_tl: float
    co2_kg: float
    emission_cost_tl: float
    objective_tl: float


class Assignment(_M):
    employee_id: str
    group_id: str
    vehicle_id: str
    stop_id: str
    pickup_min: float
    eta_min: float
    basis: Basis


class Unserved(_M):
    group_id: str
    seats: int
    reason: str


class Totals(_M):
    vehicles: int
    seats_capacity: int
    planned_seats: int
    reserved_seats: int
    forecast_seats: int
    forecast_expected: float
    distance_km: float
    co2_kg: float
    cost_tl: float
    emission_cost_tl: float
    objective_tl: float


class PlanOutput(_M):
    schema_version: str = SCHEMA_VERSION
    instance_id: str
    plan_id: str
    method: str
    solver_status: SolverStatus
    optimality_note: Optional[str] = None
    objective_tl: Optional[float] = None
    best_bound_tl: Optional[float] = None
    gap: Optional[float] = None
    time_limit_s: Optional[float] = None
    runtime_s: Optional[float] = None
    served_all: bool
    unserved: list[Unserved] = Field(default_factory=list)
    routes: list[Route] = Field(default_factory=list)
    assignments: list[Assignment] = Field(default_factory=list)
    totals: Totals
    notes: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------- yardımcılar

def forecast_seats(expected: float) -> int:
    """K-07: tahmini koltuk = ceil(sum p_hat) (grup başına)."""
    return int(math.ceil(expected - 1e-9)) if expected > 1e-9 else 0


def effective_capacity(seats: int, capacity_factor: float) -> int:
    """floor(0.90 x koltuk): 27 -> 24, 45 -> 40 (rapor 6.4 / sunum s.27)."""
    return int(math.floor(capacity_factor * seats + 1e-9))


def window_for(flex_class: str, shift_start_min: float) -> tuple[float, float]:
    a, b = FLEX_WINDOWS[flex_class]
    return shift_start_min + a, shift_start_min + b


def compatible(companies: list[Company], a: str, b: str) -> bool:
    """Aynı şirket ya da karşılıklı izin (her iki listede de diğeri var)."""
    if a == b:
        return True
    ca = next(c for c in companies if c.company_id == a)
    cb = next(c for c in companies if c.company_id == b)
    return b in ca.pool_partners and a in cb.pool_partners


def fmt_min(m: float) -> str:
    m = int(round(m))
    return f"{m // 60:02d}:{m % 60:02d}"


def load_input(path: str | Path) -> PlanningInput:
    return PlanningInput.model_validate_json(Path(path).read_text(encoding="utf-8"))


def load_plan(path: str | Path) -> PlanOutput:
    return PlanOutput.model_validate_json(Path(path).read_text(encoding="utf-8"))


def save_json(model: BaseModel, path: str | Path) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(model.model_dump(mode="json"), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
