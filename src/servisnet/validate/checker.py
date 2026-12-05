"""Çözücüden bağımsız plan doğrulayıcı (K-11).

Kısıtlar docs/SOZLESME.md §4-§6 ve ara rapor 6.4'ten okunur. Bu modül yalnız ortak sözleşmeyi
(`servisnet.contract`) kullanır; hiçbir çözücü paketini import etmez. Zaman, mesafe, maliyet ve emisyon
plandaki ziyaret sırası + girdideki matristen yeniden hesaplanır; plandaki beyan değerlerine güvenilmez.

Kullanım (repo kökünden):
    python -m servisnet.validate.checker <planning_input.json> <plan.json> [--tol 0.01] [--json]
İhlal varsa çıkış kodu 1.

Yorum notları (sözleşmede açık yazmayan ayrıntılar):
- Ziyaret sırası `seq` alanına göredir; liste sırası 1..n değilse UNKNOWN_REF.
- Aynı durakta art arda iki ziyaret: süre 0, mesafe 0, durak beklemesi yok.
- `totals` alanları beyan edilen rota değerleriyle değil, matristen yeniden hesaplanan doğru değerlerle
  karşılaştırılır; böylece tek bir rotadaki hata yalnız COST_MISMATCH verir.
- Kısmen karşılanan grupta (rotalardaki koltuk < kesin yolcu) en az `rotalardaki koltuk` kadar kesin
  yolcunun geçerli ataması aranır; tam karşılanan grupta her kesin yolcunun.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from typing import Optional

from pydantic import BaseModel, Field

from servisnet.contract import (
    Assignment,
    DemandGroup,
    PlanningInput,
    PlanOutput,
    Route,
    Visit,
    compatible,
    effective_capacity,
    load_input,
    load_plan,
)

ALL_CODES: tuple[str, ...] = (
    "CAPACITY",
    "INCOMPATIBLE_COMPANIES",
    "VEHICLE_COMPANY",
    "WINDOW",
    "EARLY_PICKUP",
    "RIDE_TIME",
    "WALK",
    "TIME_INCONSISTENT",
    "MISSING_DEMAND",
    "OVER_SERVED",
    "UNSERVED_FLAG",
    "VEHICLE_REUSED",
    "UNKNOWN_REF",
    "COST_MISMATCH",
    "TOTALS_MISMATCH",
    "ASSIGNMENT",
)

_ROUTE_MONEY = ("distance_km", "fixed_cost_tl", "var_cost_tl", "co2_kg", "emission_cost_tl", "objective_tl")
_TOTAL_MONEY = ("distance_km", "co2_kg", "cost_tl", "emission_cost_tl", "objective_tl")


class Violation(BaseModel):
    code: str
    vehicle_id: Optional[str] = None
    group_id: Optional[str] = None
    message: str


class ValidationReport(BaseModel):
    ok: bool
    violations: list[Violation] = Field(default_factory=list)
    recomputed: dict = Field(default_factory=dict)


def codes(report: ValidationReport) -> set[str]:
    """Rapordaki ihlal kodları kümesi."""
    return {v.code for v in report.violations}


def _f(x: float) -> str:
    s = f"{x:.4f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


class _Checker:
    def __init__(self, inp: PlanningInput, plan: PlanOutput, tol: float) -> None:
        self.inp, self.plan, self.tol = inp, plan, tol
        self.prm = inp.params
        self.dest = inp.destination.node_id
        self.idx = inp.matrix.index()
        self.fleet = {v.vehicle_id: v for v in inp.fleet}
        self.types = {t.type_id: t for t in inp.vehicle_types}
        self.groups: dict[str, DemandGroup] = {g.group_id: g for g in inp.demand_groups}
        self.stops = {s.stop_id for s in inp.stops}
        self.violations: list[Violation] = []
        # (araç, grup) -> o araçta o grubun ziyaretleri: "gruba koltuk veren araç"
        self.serving: dict[tuple[str, str], list[tuple[Route, Visit]]] = defaultdict(list)
        self.served: dict[str, int] = defaultdict(int)  # grup -> rotalardaki koltuk
        self.unserved: dict[str, int] = defaultdict(int)  # grup -> unserved koltuk

    # ------------------------------------------------------------ yardımcılar
    def add(self, code: str, message: str, vehicle_id: Optional[str] = None, group_id: Optional[str] = None) -> None:
        self.violations.append(Violation(code=code, vehicle_id=vehicle_id, group_id=group_id, message=message))

    def time(self, a: str, b: str) -> float:
        return 0.0 if a == b else float(self.inp.matrix.time_min[self.idx[a]][self.idx[b]])

    def dist(self, a: str, b: str) -> float:
        return 0.0 if a == b else float(self.inp.matrix.dist_km[self.idx[a]][self.idx[b]])

    # ------------------------------------------------------------ akış
    def run(self) -> ValidationReport:
        plan = self.plan
        if plan.instance_id != self.inp.instance_id:
            self.add("UNKNOWN_REF", f"plan instance_id {plan.instance_id} != girdi {self.inp.instance_id}")
        for vid, n in Counter(r.vehicle_id for r in plan.routes).items():
            if n > 1:
                self.add("VEHICLE_REUSED", f"{vid} {n} rotada kullanılmış (sabah tek sefer)", vid)

        per_route: dict[str, dict] = {}
        rows: list[dict] = []
        for r in plan.routes:
            row = self.route(r)
            key, k = r.vehicle_id, 2
            while key in per_route:
                key, k = f"{r.vehicle_id}#{k}", k + 1
            per_route[key] = row
            rows.append(row)

        self.demand()
        self.walk()
        rec = self.totals(rows)
        self.assignments()
        rec["per_route"] = per_route
        rec["per_group"] = {
            g.group_id: {"planned": g.planned_seats, "served": self.served[g.group_id],
                         "unserved": self.unserved[g.group_id]}
            for g in self.inp.demand_groups
        }
        return ValidationReport(ok=not self.violations, violations=self.violations, recomputed=rec)

    # ------------------------------------------------------------ rota
    def route(self, r: Route) -> dict:
        tol, prm, vid = self.tol, self.prm, r.vehicle_id

        veh = self.fleet.get(vid)
        if veh is None:
            self.add("UNKNOWN_REF", f"bilinmeyen araç {vid}", vid)
        if r.type_id not in self.types:
            self.add("UNKNOWN_REF", f"bilinmeyen araç tipi {r.type_id}", vid)
        elif veh is not None and veh.type_id != r.type_id:
            self.add("UNKNOWN_REF", f"rota tipi {r.type_id}, filoda {veh.type_id}", vid)
        vt = self.types.get(veh.type_id) if veh is not None else self.types.get(r.type_id)

        seqs = [v.seq for v in r.visits]
        if seqs != list(range(1, len(seqs) + 1)):
            self.add("UNKNOWN_REF", f"ziyaret sırası 1..{len(seqs)} değil: {seqs}", vid)
        visits = sorted(r.visits, key=lambda v: v.seq)
        if not visits:
            self.add("UNKNOWN_REF", "ziyaretsiz rota", vid)

        routable = True  # bütün duraklar matriste mi
        known: list[tuple[Visit, DemandGroup]] = []
        carried: set[str] = set()
        for v in visits:
            if v.stop_id == self.dest:
                self.add("UNKNOWN_REF", f"varış düğümü {self.dest} ziyaret olarak yazılmış (seq {v.seq})", vid, v.group_id)
            elif v.stop_id not in self.stops or v.stop_id not in self.idx:
                self.add("UNKNOWN_REF", f"bilinmeyen durak {v.stop_id} (seq {v.seq})", vid, v.group_id)
            if v.stop_id not in self.idx:
                routable = False
            if v.seats <= 0:
                self.add("UNKNOWN_REF", f"geçersiz koltuk sayısı {v.seats} (seq {v.seq})", vid, v.group_id)
            g = self.groups.get(v.group_id)
            if g is None:
                self.add("UNKNOWN_REF", f"bilinmeyen grup {v.group_id} (seq {v.seq})", vid, v.group_id)
                continue
            carried.add(g.company_id)
            if v.stop_id != g.stop_id:
                self.add("UNKNOWN_REF", f"ziyaret durağı {v.stop_id}, grubun durağı {g.stop_id}", vid, g.group_id)
                continue
            known.append((v, g))
            self.serving[(vid, g.group_id)].append((r, v))
            self.served[g.group_id] += max(v.seats, 0)

        # kapasite: floor(capacity_factor x koltuk)
        seats = sum(v.seats for v in visits)
        cap = effective_capacity(vt.seats, prm.capacity_factor) if vt is not None else None
        if cap is not None and seats > cap:
            self.add("CAPACITY", f"{seats} koltuk > floor({_f(prm.capacity_factor)} x {vt.seats}) = {cap}", vid)

        # şirketler
        if set(r.company_ids) != carried:
            self.add("UNKNOWN_REF", f"company_ids {sorted(set(r.company_ids))} != taşınan şirketler {sorted(carried)}", vid)
        comps = sorted(carried)
        for i, a in enumerate(comps):
            for b in comps[i + 1:]:
                if not compatible(self.inp.companies, a, b):
                    self.add("INCOMPATIBLE_COMPANIES", f"{a} ve {b} karşılıklı pool_partners değil, aynı araçta", vid)
        if veh is not None:
            for c in comps:
                if not compatible(self.inp.companies, veh.company_id, c):
                    self.add("VEHICLE_COMPANY", f"{veh.company_id} aracı {c} yolcusu taşıyor", vid)

        # grup bazlı süre kısıtları (araçtaki her grup ayrı)
        ride: dict[str, float] = {}
        window_done: set[str] = set()
        for v, g in known:
            gid = g.group_id
            if gid not in window_done:
                window_done.add(gid)
                if r.arrival_min < g.window_start_min - tol or r.arrival_min > g.window_end_min + tol:
                    self.add("WINDOW", f"varış {_f(r.arrival_min)} pencere [{_f(g.window_start_min)}, "
                                       f"{_f(g.window_end_min)}] dışında", vid, gid)
            earliest = g.shift_start_min - prm.earliest_pickup_offset_min
            if v.pickup_min < earliest - tol:
                self.add("EARLY_PICKUP", f"alış {_f(v.pickup_min)} < T - {_f(prm.earliest_pickup_offset_min)} = "
                                         f"{_f(earliest)}", vid, gid)
            d = self.time(g.stop_id, self.dest)
            rt = r.arrival_min - v.pickup_min
            ride[gid] = max(rt, ride.get(gid, rt))
            limit = prm.max_ride_ratio * d
            if rt > limit + tol:
                self.add("RIDE_TIME", f"araç içi {_f(rt)} dk > {_f(prm.max_ride_ratio)} x {_f(d)} = {_f(limit)}", vid, gid)

        # çizelge tutarlılığı (bekleme serbest)
        if routable and visits:
            for a, b in zip(visits, visits[1:]):
                same = a.stop_id == b.stop_id
                need = a.pickup_min + self.time(a.stop_id, b.stop_id) + (0.0 if same else prm.dwell_min_per_stop)
                if b.pickup_min < need - tol:
                    self.add("TIME_INCONSISTENT", f"{b.stop_id} alışı {_f(b.pickup_min)} < {a.stop_id} alışı "
                                                  f"{_f(a.pickup_min)} + yol/bekleme = {_f(need)}", vid, b.group_id)
            last = visits[-1]
            need = last.pickup_min + self.time(last.stop_id, self.dest)
            if r.arrival_min < need - tol:
                self.add("TIME_INCONSISTENT", f"varış {_f(r.arrival_min)} < son alış {_f(last.pickup_min)} + "
                                              f"t({last.stop_id},{self.dest}) = {_f(need)}", vid)

        # maliyet (depoya dönüş yok: ilk alıştan M'ye)
        row: dict = {
            "vehicle_id": vid,
            "type_id": vt.type_id if vt is not None else None,
            "nominal_seats": vt.seats if vt is not None else None,
            "capacity": cap,
            "seats": seats,
            "arrival_min": r.arrival_min,
            "duration_min": (r.arrival_min - visits[0].pickup_min) if visits else 0.0,
            "ride_min": ride,
        }
        mismatches: list[str] = []
        if visits and abs(r.duration_min - row["duration_min"]) > tol:
            mismatches.append(f"duration_min beyan {_f(r.duration_min)} != hesap {_f(row['duration_min'])}")
        if routable and vt is not None:
            km = sum(self.dist(a.stop_id, b.stop_id) for a, b in zip(visits, visits[1:]))
            if visits:
                km += self.dist(visits[-1].stop_id, self.dest)
            fixed = vt.fixed_cost_tl_per_day
            var = km * vt.var_cost_tl_per_km
            co2 = km * vt.co2_kg_per_km
            emis = prm.lambda_tl_per_kg_co2 * co2
            calc = {"distance_km": km, "fixed_cost_tl": fixed, "var_cost_tl": var, "co2_kg": co2,
                    "emission_cost_tl": emis, "objective_tl": fixed + var + emis}
            for name in _ROUTE_MONEY:
                dec = getattr(r, name)
                if abs(dec - calc[name]) > tol:
                    mismatches.append(f"{name} beyan {_f(dec)} != hesap {_f(calc[name])}")
            row.update(calc)
            row["cost_tl"] = fixed + var
        else:
            row.update(dict.fromkeys((*_ROUTE_MONEY, "cost_tl")))
        for m in mismatches:
            self.add("COST_MISMATCH", m, vid)
        return row

    # ------------------------------------------------------------ talep
    def demand(self) -> None:
        for u in self.plan.unserved:
            if u.group_id not in self.groups:
                self.add("UNKNOWN_REF", f"unserved içinde bilinmeyen grup {u.group_id}", None, u.group_id)
                continue
            if u.seats <= 0:
                self.add("UNKNOWN_REF", f"unserved koltuk sayısı geçersiz: {u.seats}", None, u.group_id)
            self.unserved[u.group_id] += max(u.seats, 0)

        fully = True
        for g in self.inp.demand_groups:
            s, u = self.served[g.group_id], self.unserved[g.group_id]
            if s < g.planned_seats:
                fully = False
            if s + u < g.planned_seats:
                self.add("MISSING_DEMAND", f"planlanan {g.planned_seats} koltuk, rotalarda {s} + unserved {u}: "
                                           f"{g.planned_seats - s - u} koltuk kayıp", None, g.group_id)
            elif s + u > g.planned_seats:
                self.add("OVER_SERVED", f"planlanan {g.planned_seats} koltuk, rotalarda {s} + unserved {u}", None, g.group_id)

        empty = not self.plan.unserved
        if self.plan.served_all != empty:
            self.add("UNSERVED_FLAG", f"served_all={self.plan.served_all} ama unserved "
                                      f"{'boş' if empty else 'dolu'}")
        elif self.plan.served_all and not fully:
            self.add("UNSERVED_FLAG", "served_all=true ama rotalarda karşılanmayan koltuk var")

    def walk(self) -> None:
        mx = self.prm.max_walk_min
        for g in self.inp.demand_groups:
            if self.served[g.group_id] <= 0:
                continue
            for p in [*g.reserved, *g.no_response]:
                if p.walk_min > mx + self.tol:
                    self.add("WALK", f"{p.employee_id} yürüme {_f(p.walk_min)} dk > {_f(mx)}", None, g.group_id)

    # ------------------------------------------------------------ toplamlar
    def totals(self, rows: list[dict]) -> dict:
        plan, t, tol = self.plan, self.plan.totals, self.tol
        nominal = [row["nominal_seats"] for row in rows]
        money_ok = all(row["distance_km"] is not None for row in rows)
        rec: dict = {
            "vehicles": len(plan.routes),
            "seats_capacity": sum(nominal) if all(x is not None for x in nominal) else None,
            "served_seats": sum(row["seats"] for row in rows),
            "unserved_seats": sum(u.seats for u in plan.unserved),
        }
        for k in _TOTAL_MONEY:
            rec[k] = sum(row[k] for row in rows) if money_ok else None

        checks = [
            ("vehicles", t.vehicles, rec["vehicles"], 0.0),
            ("seats_capacity", t.seats_capacity, rec["seats_capacity"], 0.0),
            ("planned_seats", t.planned_seats, rec["served_seats"], 0.0),
            *[(k, getattr(t, k), rec[k], tol) for k in _TOTAL_MONEY],
        ]
        for name, dec, val, tl in checks:
            if val is not None and abs(dec - val) > tl:
                self.add("TOTALS_MISMATCH", f"totals.{name} beyan {_f(dec)} != hesap {_f(val)}")
        if plan.objective_tl is not None and abs(plan.objective_tl - t.objective_tl) > tol:
            self.add("TOTALS_MISMATCH", f"objective_tl {_f(plan.objective_tl)} != totals.objective_tl "
                                        f"{_f(t.objective_tl)}")
        return rec

    # ------------------------------------------------------------ atamalar
    def _assignment_problem(self, a: Assignment, member: dict[str, tuple[str, str]]) -> Optional[str]:
        m = member.get(a.employee_id)
        if m is None:
            return "çalışan girdide yok"
        if m[1] == "declined":
            return "HAYIR diyen (declined) çalışana atama yapılmış"
        g = self.groups.get(a.group_id)
        if g is None:
            return f"bilinmeyen grup {a.group_id}"
        if m[0] != a.group_id:
            return f"çalışan {m[0]} grubunda, atama {a.group_id} grubuna"
        want = "REZERVASYON" if m[1] == "reserved" else "TAHMINI_KOLTUK"
        if a.basis != want:
            return f"basis {a.basis}, beklenen {want}"
        if a.stop_id != g.stop_id:
            return f"atama durağı {a.stop_id}, grubun durağı {g.stop_id}"
        opts = self.serving.get((a.vehicle_id, a.group_id))
        if not opts:
            return f"{a.vehicle_id} bu gruba koltuk vermiyor"
        tol = self.tol
        if not any(abs(a.pickup_min - v.pickup_min) <= tol and abs(a.eta_min - r.arrival_min) <= tol for r, v in opts):
            exp = "; ".join(f"alış {_f(v.pickup_min)}, varış {_f(r.arrival_min)}" for r, v in opts)
            return f"atamada alış {_f(a.pickup_min)}, varış {_f(a.eta_min)}; araçta {exp}"
        return None

    def assignments(self) -> None:
        member: dict[str, tuple[str, str]] = {}
        for g in self.inp.demand_groups:
            for p in g.reserved:
                member[p.employee_id] = (g.group_id, "reserved")
            for q in g.no_response:
                member[q.employee_id] = (g.group_id, "no_response")
            for e in g.declined_ids:
                member[e] = (g.group_id, "declined")

        by_emp: dict[str, list[Assignment]] = defaultdict(list)
        for a in self.plan.assignments:
            by_emp[a.employee_id].append(a)

        valid_once: set[str] = set()
        rez: Counter[tuple[str, str]] = Counter()
        for emp, lst in by_emp.items():
            if len(lst) > 1:
                self.add("ASSIGNMENT", f"{emp}: {len(lst)} atama (tam bir olmalı)", None, lst[0].group_id)
            for a in lst:
                why = self._assignment_problem(a, member)
                if why:
                    self.add("ASSIGNMENT", f"{emp}: {why}", a.vehicle_id, a.group_id)
                elif len(lst) == 1:
                    valid_once.add(emp)
                    if a.basis == "REZERVASYON":
                        rez[(a.vehicle_id, a.group_id)] += 1

        for (vid, gid), n in sorted(rez.items()):
            seats = sum(v.seats for _, v in self.serving.get((vid, gid), []))
            if n > seats:
                self.add("ASSIGNMENT", f"{vid} gruba {seats} koltuk veriyor, {n} kesin yolcu atanmış", vid, gid)

        for g in self.inp.demand_groups:
            s = self.served[g.group_id]
            if s <= 0 or not g.reserved:
                continue
            need = min(len(g.reserved), s)
            good = [p.employee_id for p in g.reserved if p.employee_id in valid_once]
            if len(good) < need:
                # geçersiz/çift atamalar yukarıda tek tek yazıldı; burada yalnız hiç ataması olmayanlar
                missing = [p.employee_id for p in g.reserved if p.employee_id not in by_emp]
                if missing:
                    self.add("ASSIGNMENT", f"kesin yolcuların ataması yok: {', '.join(missing)} "
                                           f"(geçerli atamalı {len(good)}, gereken {need})", None, g.group_id)


def validate_plan(inp: PlanningInput, plan: PlanOutput, tol: float = 0.01) -> ValidationReport:
    """Planı girdiye karşı denetler; ihlaller + yeniden hesaplanan değerler."""
    return _Checker(inp, plan, tol).run()


def format_report(rep: ValidationReport) -> str:
    rc = rep.recomputed
    lines = [f"DOĞRULAMA: {'GEÇTİ' if rep.ok else 'KALDI'} ({len(rep.violations)} ihlal)"]
    for v in rep.violations:
        where = " ".join(x for x in (f"araç={v.vehicle_id}" if v.vehicle_id else "",
                                     f"grup={v.group_id}" if v.group_id else "") if x)
        lines.append(f"  [{v.code}] {where + ': ' if where else ''}{v.message}")

    def num(x: Optional[float], nd: int = 2) -> str:
        return "?" if x is None else f"{x:.{nd}f}"

    lines.append(
        f"Yeniden hesap: {rc.get('vehicles')} araç, {rc.get('served_seats')} koltuk karşılandı, "
        f"{rc.get('unserved_seats')} karşılanmadı, kapasite {rc.get('seats_capacity')}, "
        f"{num(rc.get('distance_km'))} km, {num(rc.get('co2_kg'))} kg CO2, maliyet {num(rc.get('cost_tl'))} TL, "
        f"emisyon {num(rc.get('emission_cost_tl'))} TL, amaç {num(rc.get('objective_tl'))} TL"
    )
    for key, row in rc.get("per_route", {}).items():
        lines.append(
            f"  {key}: {row['seats']}/{row['capacity']} koltuk, {num(row['distance_km'])} km, "
            f"{num(row['duration_min'], 1)} dk, amaç {num(row['objective_tl'])} TL"
        )
    return "\n".join(lines)


def main(argv: Optional[list[str]] = None) -> int:
    try:
        sys.stdout.reconfigure(errors="replace")  # type: ignore[attr-defined]
    except Exception:
        pass
    ap = argparse.ArgumentParser(prog="python -m servisnet.validate.checker",
                                 description="ServisNet bağımsız plan doğrulayıcı (K-11)")
    ap.add_argument("input", help="planning_input.json")
    ap.add_argument("plan", help="plan.json")
    ap.add_argument("--tol", type=float, default=0.01, help="sayısal tolerans (varsayılan 0.01)")
    ap.add_argument("--json", action="store_true", help="raporu JSON olarak yaz")
    args = ap.parse_args(argv)
    rep = validate_plan(load_input(args.input), load_plan(args.plan), tol=args.tol)
    if args.json:
        print(json.dumps(rep.model_dump(mode="json"), ensure_ascii=False, indent=2))
    else:
        print(format_report(rep))
    return 0 if rep.ok else 1


if __name__ == "__main__":
    sys.exit(main())
