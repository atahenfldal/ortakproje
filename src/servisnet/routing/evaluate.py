"""Rota değerlendirme ve plan derleme (çözücülerin ortak çekirdeği).

K-03 çizelge kuralı: araç beklemeden sürer ve araçtaki grupların pencerelerine göre
en geç uygun anda Maslak'a varır: varış = min(b_g) - emniyet payı. Bütün pencereler
varış anında ve alışlar yalnız alttan (>= T-90) sınırlı olduğu için beklemek hiçbir
kısıtı gevşetmez; dolayısıyla çizelge ziyaret sırasından tek anlamlı çıkar.

Bu modül doğrulayıcı tarafından KULLANILMAZ (bağımsızlık, docs/KARARLAR.md K-11).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Iterable, Optional, Sequence

from servisnet.contract import (
    Assignment,
    PlanningInput,
    PlanOutput,
    Route,
    Totals,
    Unserved,
    Visit,
    compatible,
    effective_capacity,
)

EPS = 1e-6
VisitSpec = tuple[str, int]  # (group_id, seats)


@dataclass
class SeqEval:
    feasible: bool
    reasons: list[str]
    arrival_min: float = math.nan
    pickups: list[float] = field(default_factory=list)
    distance_km: float = 0.0
    duration_min: float = 0.0
    load: int = 0


@dataclass
class RouteSpec:
    vehicle_id: str
    visits: list[VisitSpec]


class Evaluator:
    """Bir PlanningInput için hızlı rota değerlendirmesi."""

    def __init__(self, inp: PlanningInput):
        self.inp = inp
        self.p = inp.params
        self.idx = inp.matrix.index()
        self.T = inp.matrix.time_min
        self.D = inp.matrix.dist_km
        self.dest = self.idx[inp.destination.node_id]
        self.groups = {g.group_id: g for g in inp.demand_groups}
        self.gnode = {g.group_id: self.idx[g.stop_id] for g in inp.demand_groups}
        self.types = {t.type_id: t for t in inp.vehicle_types}
        self.vehicles = {v.vehicle_id: v for v in inp.fleet}
        self.cap = {t.type_id: effective_capacity(t.seats, self.p.capacity_factor) for t in inp.vehicle_types}
        self._compat: dict[tuple[str, str], bool] = {}

    # ------------------------------------------------------------ temel ölçüler
    def compat(self, a: str, b: str) -> bool:
        key = (a, b)
        if key not in self._compat:
            self._compat[key] = compatible(self.inp.companies, a, b)
        return self._compat[key]

    def direct_min(self, gid: str) -> float:
        """K-02: d_i = binilen duraktan Maslak'a matris süresi."""
        return self.T[self.gnode[gid]][self.dest]

    def leg(self, a: str, b: str) -> tuple[float, float]:
        """İki ziyaret arası (süre dk, mesafe km); aynı durakta 0."""
        i, j = self.gnode[a], self.gnode[b]
        if i == j:
            return 0.0, 0.0
        return self.T[i][j] + self.p.dwell_min_per_stop, self.D[i][j]

    def companies_ok(self, gids: Iterable[str]) -> bool:
        cs = sorted({self.groups[g].company_id for g in gids})
        return all(self.compat(a, b) for k, a in enumerate(cs) for b in cs[k + 1 :])

    # ------------------------------------------------------------ sıra değerlendirme
    def eval_sequence(self, visits: Sequence[VisitSpec], capacity: Optional[int] = None) -> SeqEval:
        """Araçtan bağımsız kısıtlar (+ verilirse kapasite)."""
        if not visits:
            return SeqEval(True, [], arrival_min=math.nan)
        reasons: list[str] = []
        gids = [g for g, _ in visits]
        load = sum(s for _, s in visits)
        if capacity is not None and load > capacity:
            reasons.append("CAPACITY")
        if not self.companies_ok(gids):
            reasons.append("INCOMPATIBLE_COMPANIES")
        gs = [self.groups[g] for g in gids]
        arrival = min(g.window_end_min for g in gs) - self.p.arrival_buffer_min
        if arrival < max(g.window_start_min for g in gs) - EPS:
            reasons.append("WINDOW")
        # geriye doğru alış saatleri
        n = len(visits)
        pick = [0.0] * n
        dist = self.D[self.gnode[gids[-1]]][self.dest]
        pick[-1] = arrival - self.T[self.gnode[gids[-1]]][self.dest]
        for k in range(n - 2, -1, -1):
            t, d = self.leg(gids[k], gids[k + 1])
            pick[k] = pick[k + 1] - t
            dist += d
        for k, g in enumerate(gs):
            if pick[k] < g.shift_start_min - self.p.earliest_pickup_offset_min - EPS:
                reasons.append(f"EARLY_PICKUP:{g.group_id}")
            if arrival - pick[k] > self.p.max_ride_ratio * self.direct_min(g.group_id) + EPS:
                reasons.append(f"RIDE_TIME:{g.group_id}")
        return SeqEval(not reasons, reasons, arrival, pick, dist, arrival - pick[0], load)

    def var_rate(self, type_id: str) -> float:
        t = self.types[type_id]
        return t.var_cost_tl_per_km + self.p.lambda_tl_per_kg_co2 * t.co2_kg_per_km

    def route_objective(self, type_id: str, distance_km: float) -> float:
        return self.types[type_id].fixed_cost_tl_per_day + self.var_rate(type_id) * distance_km

    def vehicle_ok(self, vehicle_id: str, gids: Iterable[str]) -> bool:
        owner = self.vehicles[vehicle_id].company_id
        return all(self.compat(owner, self.groups[g].company_id) for g in gids)

    # ------------------------------------------------------------ kapasite bölme
    def split_chunks(self) -> list[VisitSpec]:
        """Rapor 6.4 kısıt 1: kapasiteyi aşan grup aynı konumda birden çok düğüme bölünür.

        Parça boyu = grubun şirketine hizmet verebilecek en küçük etkin kapasite.
        """
        out: list[VisitSpec] = []
        for g in self.inp.demand_groups:
            if g.planned_seats <= 0:
                continue
            caps = [self.cap[v.type_id] for v in self.inp.fleet if self.compat(v.company_id, g.company_id)]
            q = min(caps) if caps else g.planned_seats
            left = g.planned_seats
            while left > 0:
                s = min(q, left)
                out.append((g.group_id, s))
                left -= s
        return out


# ---------------------------------------------------------------- araç atama

def assign_vehicles(ev: Evaluator, seqs: list[list[VisitSpec]]) -> tuple[list[RouteSpec], list[list[VisitSpec]]]:
    """Rotalara araç ata (yükü büyük olandan başlayarak en ucuz uygun araç).

    Dönüş: (atanan rotalar, araç bulunamayan rotalar).
    """
    free = list(ev.inp.fleet)
    done: list[RouteSpec] = []
    failed: list[list[VisitSpec]] = []
    order = sorted(range(len(seqs)), key=lambda k: -sum(s for _, s in seqs[k]))
    for k in order:
        seq = seqs[k]
        if not seq:
            continue
        gids = [g for g, _ in seq]
        load = sum(s for _, s in seq)
        dist = ev.eval_sequence(seq).distance_km
        best = None
        for v in free:
            if ev.cap[v.type_id] < load or not ev.vehicle_ok(v.vehicle_id, gids):
                continue
            c = ev.route_objective(v.type_id, dist)
            if best is None or c < best[0] - EPS:
                best = (c, v)
        if best is None:
            failed.append(seq)
            continue
        free.remove(best[1])
        done.append(RouteSpec(best[1].vehicle_id, list(seq)))
    return done, failed


# ---------------------------------------------------------------- plan derleme

def build_plan(
    inp: PlanningInput,
    specs: list[RouteSpec],
    *,
    method: str,
    solver_status: str,
    plan_id: Optional[str] = None,
    optimality_note: Optional[str] = None,
    best_bound_tl: Optional[float] = None,
    time_limit_s: Optional[float] = None,
    runtime_s: Optional[float] = None,
    extra_unserved: Optional[list[Unserved]] = None,
    notes: Optional[list[str]] = None,
) -> PlanOutput:
    ev = Evaluator(inp)
    routes: list[Route] = []
    served: dict[str, int] = {}
    group_visits: dict[str, list[tuple[str, int, float, float]]] = {}
    for spec in specs:
        if not spec.visits:
            continue
        veh = ev.vehicles[spec.vehicle_id]
        vt = ev.types[veh.type_id]
        se = ev.eval_sequence(spec.visits, ev.cap[veh.type_id])
        visits = [
            Visit(seq=k + 1, stop_id=ev.groups[g].stop_id, group_id=g, seats=s, pickup_min=se.pickups[k])
            for k, (g, s) in enumerate(spec.visits)
        ]
        fixed = vt.fixed_cost_tl_per_day
        var = vt.var_cost_tl_per_km * se.distance_km
        co2 = vt.co2_kg_per_km * se.distance_km
        emis = inp.params.lambda_tl_per_kg_co2 * co2
        routes.append(
            Route(
                vehicle_id=veh.vehicle_id,
                type_id=vt.type_id,
                company_ids=sorted({ev.groups[g].company_id for g, _ in spec.visits}),
                visits=visits,
                arrival_min=se.arrival_min,
                distance_km=se.distance_km,
                duration_min=se.duration_min,
                fixed_cost_tl=fixed,
                var_cost_tl=var,
                co2_kg=co2,
                emission_cost_tl=emis,
                objective_tl=fixed + var + emis,
            )
        )
        for k, (g, s) in enumerate(spec.visits):
            served[g] = served.get(g, 0) + s
            group_visits.setdefault(g, []).append((veh.vehicle_id, s, se.pickups[k], se.arrival_min))

    unserved: list[Unserved] = list(extra_unserved or [])
    already = {u.group_id for u in unserved}
    for g in inp.demand_groups:
        miss = g.planned_seats - served.get(g.group_id, 0)
        if miss > 0 and g.group_id not in already:
            unserved.append(Unserved(group_id=g.group_id, seats=miss, reason="ATANMADI"))

    assignments = _assignments(inp, group_visits)
    totals = Totals(
        vehicles=len(routes),
        seats_capacity=sum(ev.types[r.type_id].seats for r in routes),
        planned_seats=sum(served.values()),
        reserved_seats=sum(min(len(g.reserved), served.get(g.group_id, 0)) for g in inp.demand_groups),
        forecast_seats=sum(max(0, served.get(g.group_id, 0) - len(g.reserved)) for g in inp.demand_groups),
        forecast_expected=sum(g.forecast_expected for g in inp.demand_groups if served.get(g.group_id, 0) > 0),
        distance_km=sum(r.distance_km for r in routes),
        co2_kg=sum(r.co2_kg for r in routes),
        cost_tl=sum(r.fixed_cost_tl + r.var_cost_tl for r in routes),
        emission_cost_tl=sum(r.emission_cost_tl for r in routes),
        objective_tl=sum(r.objective_tl for r in routes),
    )
    obj = totals.objective_tl if routes or not inp.demand_groups else None
    gap = None
    if best_bound_tl is not None and obj:
        gap = max(0.0, (obj - best_bound_tl) / obj)
    return PlanOutput(
        instance_id=inp.instance_id,
        plan_id=plan_id or f"{inp.instance_id}-{method}",
        method=method,
        solver_status=solver_status,
        optimality_note=optimality_note,
        objective_tl=obj,
        best_bound_tl=best_bound_tl,
        gap=gap,
        time_limit_s=time_limit_s,
        runtime_s=runtime_s,
        served_all=not unserved,
        unserved=unserved,
        routes=routes,
        assignments=assignments,
        totals=totals,
        notes=list(notes or []),
    )


def _assignments(inp: PlanningInput, group_visits: dict[str, list[tuple[str, int, float, float]]]) -> list[Assignment]:
    """Kesin rezervasyonlar ziyaret sırasına göre koltuklara yerleşir; cevap vermeyenler
    grubun kalan (tahmini) koltuklarını taşıyan araca 'TAHMINI_KOLTUK' olarak bağlanır."""
    out: list[Assignment] = []
    for g in inp.demand_groups:
        vis = group_visits.get(g.group_id, [])
        if not vis:
            continue
        slots: list[tuple[str, float, float]] = []
        for vid, seats, pick, arr in vis:
            slots.extend([(vid, pick, arr)] * seats)
        for k, p in enumerate(g.reserved):
            if k >= len(slots):
                break
            vid, pick, arr = slots[k]
            out.append(Assignment(employee_id=p.employee_id, group_id=g.group_id, vehicle_id=vid,
                                  stop_id=g.stop_id, pickup_min=pick, eta_min=arr, basis="REZERVASYON"))
        if g.no_response and len(slots) > len(g.reserved):
            vid, pick, arr = slots[-1]
            for p in g.no_response:
                out.append(Assignment(employee_id=p.employee_id, group_id=g.group_id, vehicle_id=vid,
                                      stop_id=g.stop_id, pickup_min=pick, eta_min=arr, basis="TAHMINI_KOLTUK"))
    return out
