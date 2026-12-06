"""Kesim öncesi kararlı yeniden planlama: önceki planı onarma (K-24).

Çalışan kesimden (D−1 20:00) önce rezervasyonunu değiştirdiğinde planı baştan çözmek (CW + yerel arama + çok
başlangıç) rotaları yeniden karıştırır ve değişiklikle ilgisi olmayan çalışanların alış saatini ve aracını da
değiştirir (ölçüm: `results/plan_stability.md`). Bu modül önceki planın araç–ziyaret dizilerini korur ve yalnız
talebi değişen grupları günceller:

1. Talebi azalan ya da kalmayan grubun koltukları, grubun ziyaretlerinden (sondan başa) düşülür; koltuğu kalmayan
   ziyaret rotadan çıkar. K-03 çizelgesinde ziyaret çıkarmak uygunluğu bozmaz; matris üçgen eşitsizliğine
   uymuyorsa bozabileceği için rota yeniden değerlendirilir, uygunsuzsa ziyaretleri yeniden yerleştirilir.
2. Talebi artan grup önce aynı aracın aynı ziyaretine eklenir (kapasite elverirse; saatler değişmez).
3. Kalan koltuklar split_chunks ile aynı parça boyunda, mevcut rotalarda en ucuz uygun konuma eklenir; olmazsa
   boş araçlardan en ucuz uygun olanla yeni rota açılır. Yerleşemeyen koltuk karşılanamayan olarak kalır
   (önceki plandaki gerekçesiyle).

Değişmeyen rotalar aynen kalır; araç numaraları korunur. Onarım planı tam çözümden pahalı olabilir: tam çözüm
kesimde bir kez çalıştırılır (`run_day(method="auto")`). Durum her zaman FEASIBLE'dır (optimallik iddiası yok).
"""
from __future__ import annotations

import time
from typing import Optional

from servisnet.contract import PlanningInput, PlanOutput, Unserved
from servisnet.routing.evaluate import EPS, Evaluator, RouteSpec, VisitSpec, build_plan

METHOD = "repair"
REASON_NO_ROOM = "ONARIMDA_YERLESEMEDI"


class _Repairer:
    def __init__(self, inp: PlanningInput, prev: PlanOutput):
        self.inp, self.prev = inp, prev
        self.ev = Evaluator(inp)
        self.target = {g.group_id: g.planned_seats for g in inp.demand_groups}
        ev = self.ev
        # [araç, [(grup, koltuk), ...]] — önceki planın sırasıyla; artık olmayan araçlar atlanır
        self.routes: list[list] = [[r.vehicle_id, [(v.group_id, v.seats) for v in r.visits]]
                                   for r in prev.routes if r.vehicle_id in ev.vehicles]
        self.before = {vid: list(seq) for vid, seq in self.routes}
        self.removed = 0
        self.added = 0

    # ------------------------------------------------------------ yardımcılar
    def cap(self, vid: str) -> int:
        return self.ev.cap[self.ev.vehicles[vid].type_id]

    def served(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for _, seq in self.routes:
            for g, s in seq:
                out[g] = out.get(g, 0) + s
        return out

    def leg(self, a: Optional[str], b: Optional[str]) -> float:
        """Açık rota: başlangıçtan ilk durağa maliyet yok; son duraktan sonra Maslak (b=None)."""
        if a is None:
            return 0.0
        ev = self.ev
        return ev.D[ev.gnode[a]][ev.dest if b is None else ev.gnode[b]]

    def fits(self, vid: str, seq: list[VisitSpec]) -> bool:
        ev = self.ev
        gids = [g for g, _ in seq]
        if sum(s for _, s in seq) > self.cap(vid) or not ev.vehicle_ok(vid, gids) or not ev.companies_ok(gids):
            return False
        return ev.eval_sequence(seq, self.cap(vid)).feasible

    def insert(self, item: VisitSpec, routes: list[list]) -> bool:
        g, s = item
        cands = []
        for a, (vid, seq) in enumerate(routes):
            if sum(x for _, x in seq) + s > self.cap(vid):
                continue
            for q in range(len(seq) + 1):
                pv = seq[q - 1][0] if q > 0 else None
                nx = seq[q][0] if q < len(seq) else None
                cands.append((self.leg(pv, g) + self.leg(g, nx) - self.leg(pv, nx), a, q))
        cands.sort()
        for _, a, q in cands:
            new = routes[a][1][:q] + [item] + routes[a][1][q:]
            if self.fits(routes[a][0], new):
                routes[a][1] = new
                return True
        return False

    def chunk_size(self, gid: str) -> int:
        g = self.ev.groups[gid]
        caps = [self.ev.cap[v.type_id] for v in self.inp.fleet if self.ev.compat(v.company_id, g.company_id)]
        return min(caps) if caps else max(1, g.planned_seats)

    # ------------------------------------------------------------ adımlar
    def drop_excess(self) -> None:
        for g, have in sorted(self.served().items()):
            excess = have - self.target.get(g, 0)
            for r in reversed(self.routes):
                seq = r[1]
                for k in range(len(seq) - 1, -1, -1):
                    if excess <= 0:
                        break
                    gg, s = seq[k]
                    if gg != g:
                        continue
                    take = min(s, excess)
                    excess -= take
                    self.removed += take
                    if s > take:
                        seq[k] = (gg, s - take)
                    else:
                        del seq[k]
                if excess <= 0:
                    break
        self.routes = [r for r in self.routes if r[1]]

    def recheck(self) -> list[VisitSpec]:
        pending: list[VisitSpec] = []
        for r in self.routes:
            if r[1] != self.before.get(r[0]) and not self.fits(r[0], r[1]):
                pending.extend(r[1])
                r[1] = []
        self.routes = [r for r in self.routes if r[1]]
        return pending

    def add_missing(self, pending: list[VisitSpec]) -> list[VisitSpec]:
        served = self.served()
        for g in sorted(self.target):
            need = self.target[g] - served.get(g, 0) - sum(s for gg, s in pending if gg == g)
            if need <= 0:
                continue
            for vid, seq in self.routes:  # aynı ziyarete ek koltuk: sıra ve saatler değişmez
                load = sum(s for _, s in seq)
                for k, (gg, s) in enumerate(seq):
                    if gg == g and need > 0 and load < self.cap(vid):
                        add = min(need, self.cap(vid) - load)
                        seq[k] = (gg, s + add)
                        load += add
                        need -= add
            q = self.chunk_size(g)
            while need > 0:
                s = min(q, need)
                pending.append((g, s))
                need -= s
        rest = [it for it in sorted(pending, key=lambda x: (-x[1], x[0])) if not self.insert(it, self.routes)]
        return self.open_routes(rest)

    def open_routes(self, rest: list[VisitSpec]) -> list[VisitSpec]:
        ev = self.ev
        used = {vid for vid, _ in self.routes}
        while rest:
            item = rest[0]
            best = None
            for v in self.inp.fleet:
                if v.vehicle_id in used or not self.fits(v.vehicle_id, [item]):
                    continue
                c = ev.route_objective(v.type_id, ev.eval_sequence([item]).distance_km)
                if best is None or c < best[0] - EPS:
                    best = (c, v.vehicle_id)
            if best is None:
                break
            route = [[best[1], [item]]]
            rest = [it for it in rest[1:] if not self.insert(it, route)]
            self.routes.append(route[0])
            used.add(best[1])
        return rest

    def run(self) -> tuple[list[RouteSpec], list[Unserved], list[str]]:
        self.drop_excess()
        pending = self.recheck()
        left = self.add_missing(pending)
        prev_reason = {u.group_id: u.reason for u in self.prev.unserved}
        agg: dict[str, int] = {}
        for g, s in left:
            agg[g] = agg.get(g, 0) + s
        extra = [Unserved(group_id=g, seats=s, reason=prev_reason.get(g, REASON_NO_ROOM)) for g, s in sorted(agg.items())]
        before_served: dict[str, int] = {}
        for seq in self.before.values():
            for g, s in seq:
                before_served[g] = before_served.get(g, 0) + s
        now = self.served()
        self.added = sum(max(0, now.get(g, 0) - before_served.get(g, 0)) for g in set(now) | set(before_served))
        self.unserved_seats = sum(agg.values())
        after = {vid: seq for vid, seq in self.routes}
        changed = sorted(v for v in set(self.before) | set(after) if self.before.get(v) != after.get(v))
        specs = [RouteSpec(vid, list(seq)) for vid, seq in self.routes]
        return specs, extra, changed


def repair_plan(inp: PlanningInput, prev: PlanOutput) -> PlanOutput:
    """Önceki planı yeni talebe göre onar (yalnız değişen gruplar ve onların araçları)."""
    t0 = time.perf_counter()
    rp = _Repairer(inp, prev)
    specs, extra, changed = rp.run()
    notes = [
        f"kesim öncesi onarım (K-24): önceki plan {prev.plan_id} ({prev.method}) korundu; "
        f"{rp.removed} koltuk çıkarıldı, {rp.added} koltuk eklendi; karşılanamayan koltuk {rp.unserved_seats} "
        f"(önceki planda {sum(u.seats for u in prev.unserved)}); değişen araç {len(changed)}"
        + (f" ({', '.join(changed)})" if changed else "") + ".",
        "değişmeyen rotalar ve araç numaraları aynı kaldı; tam çözüm kesimde bir kez çalıştırılır.",
    ]
    return build_plan(inp, specs, method=METHOD, solver_status="FEASIBLE",
                      plan_id=f"{inp.instance_id}-{METHOD}",
                      optimality_note="önceki plan onarıldı (yalnız değişen gruplar); optimallik kanıtı yok",
                      runtime_s=time.perf_counter() - t0, extra_unserved=extra, notes=notes)
