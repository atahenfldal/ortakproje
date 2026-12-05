"""Testler için rastgele küçük örnek üretici (SENTETIK, düzlem koordinat).

Ortak yardımcı: rota/MILP/doğrulayıcı testleri aynı üreticiyi kullanır.
"""
from __future__ import annotations

import math
import random
from datetime import date, datetime

from servisnet.contract import (
    Company,
    DemandGroup,
    Destination,
    Matrix,
    Params,
    PlanningInput,
    ReservedPassenger,
    Stop,
    Vehicle,
    VehicleType,
    window_for,
)


def random_instance(
    n_stops: int,
    seed: int,
    *,
    companies: int = 1,
    pooled: bool = False,
    max_per_stop: int = 8,
    radius_km: tuple[float, float] = (4.0, 22.0),
    km_per_min: float = 0.4,
    vehicles_per_company: int = 10,
    with_bus: bool = False,
    lam: float = 0.0,
) -> PlanningInput:
    rng = random.Random(seed)
    cids = [f"S{k + 1}" for k in range(companies)]
    comps = [
        Company(company_id=c, name=f"Ş{k + 1}", shift_start_min=510,
                pool_partners=[x for x in cids if x != c] if pooled else [])
        for k, c in enumerate(cids)
    ]
    types = [VehicleType(type_id="midi27", seats=27, fixed_cost_tl_per_day=120000 / 22, var_cost_tl_per_km=50.48, co2_kg_per_km=0.54)]
    if with_bus:
        types.append(VehicleType(type_id="bus45", seats=45, fixed_cost_tl_per_day=165000 / 22, var_cost_tl_per_km=50.48, co2_kg_per_km=1.25))
    fleet = []
    for c in cids:
        for v in range(vehicles_per_company):
            fleet.append(Vehicle(vehicle_id=f"{c}-V{v + 1:02d}", type_id="midi27", company_id=c))
        if with_bus:
            for v in range(2):
                fleet.append(Vehicle(vehicle_id=f"{c}-B{v + 1:02d}", type_id="bus45", company_id=c))
    pts = {"M": (0.0, 0.0)}
    stops, groups = [], []
    flex = ["sabit", "esnek30", "tam_esnek"]
    eid = 0
    for k in range(n_stops):
        sid = f"P{k + 1:02d}"
        r = rng.uniform(*radius_km)
        th = rng.uniform(0.2, math.pi - 0.2)  # Maslak'ın güneyinde bir yarım düzlem
        pts[sid] = (r * math.cos(th), -r * math.sin(th))
        stops.append(Stop(stop_id=sid, label=f"rastgele {sid}"))
        c = rng.choice(cids)
        fc = rng.choices(flex, weights=[54, 39, 7])[0]
        a, b = window_for(fc, 510)
        n = rng.randint(1, max_per_stop)
        res = []
        for _ in range(n):
            eid += 1
            res.append(ReservedPassenger(employee_id=f"X-{eid:04d}", walk_min=rng.uniform(1, 10)))
        groups.append(DemandGroup(group_id=f"G-{sid}-{c}-{fc}", stop_id=sid, company_id=c, shift_start_min=510,
                                  window_start_min=a, window_end_min=b, flex_class=fc, reserved=res,
                                  forecast_expected=0.0, planned_seats=n))
    nodes = list(pts)
    D = [[0.0 if i == j else 1.3 * math.dist(pts[i], pts[j]) for j in nodes] for i in nodes]
    T = [[d / km_per_min for d in row] for row in D]
    return PlanningInput(
        instance_id=f"rnd-{n_stops}-{seed}", scenario="test", data_label="SENTETIK", service_date=date(2026, 12, 8),
        knowledge_cutoff=datetime.fromisoformat("2026-12-07T20:00:00+03:00"),
        params=Params(lambda_tl_per_kg_co2=lam), destination=Destination(), companies=comps, vehicle_types=types,
        fleet=fleet, stops=stops, demand_groups=groups,
        matrix=Matrix(nodes=nodes, time_min=T, dist_km=D, source="TEST_DUZLEM"),
    )
