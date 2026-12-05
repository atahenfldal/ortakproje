"""Küçük örnekler için tam sayım çözücü (referans optimum).

Bütün ziyaretlerin (kapasiteye göre bölünmüş grup parçalarının) rotalara bölünmesini ve
her rota için bütün sıralamaları sayar; aynı amaç ve kısıtları kullanır. En fazla
MAX_VISITS ziyaretle sınırlıdır. Kanıt türü: tam sayım -> "OPTIMAL".

Araç seçimi: her blok için en iyi (en kısa) uygun sıra araç tipinden bağımsızdır
(uygunluk tipten yalnız kapasite ile etkilenir); tip/araç ataması küçük bir arama ile yapılır.
"""
from __future__ import annotations

import itertools
import time
from typing import Iterator

from servisnet.contract import PlanningInput, PlanOutput, Unserved
from servisnet.routing.evaluate import EPS, Evaluator, RouteSpec, VisitSpec, build_plan

MAX_VISITS = 8


def _partitions(items: list[int]) -> Iterator[list[list[int]]]:
    if not items:
        yield []
        return
    first, rest = items[0], items[1:]
    for part in _partitions(rest):
        for k in range(len(part)):
            yield part[:k] + [[first] + part[k]] + part[k + 1 :]
        yield [[first]] + part


def solve_exact_small(inp: PlanningInput, time_limit_s: float = 60.0) -> PlanOutput:
    t0 = time.perf_counter()
    ev = Evaluator(inp)
    chunks = ev.split_chunks()
    if len(chunks) > MAX_VISITS:
        raise ValueError(f"exact_small en fazla {MAX_VISITS} ziyaret çözer ({len(chunks)} verildi)")

    block_cache: dict[tuple[int, ...], tuple[float, list[VisitSpec]] | None] = {}

    def best_order(block: tuple[int, ...]):
        if block in block_cache:
            return block_cache[block]
        best = None
        for perm in itertools.permutations(block):
            seq = [chunks[i] for i in perm]
            se = ev.eval_sequence(seq)
            if se.feasible and (best is None or se.distance_km < best[0] - EPS):
                best = (se.distance_km, seq)
        block_cache[block] = best
        return best

    fleet = list(inp.fleet)
    best_total = None
    best_specs: list[RouteSpec] = []
    best_unserved: list[int] = []
    n = len(chunks)
    for part in _partitions(list(range(n))):
        if time.perf_counter() - t0 > time_limit_s:
            raise TimeoutError("exact_small süre sınırını aştı")
        blocks = []
        bad = []
        for b in part:
            r = best_order(tuple(sorted(b)))
            if r is None:
                bad.extend(b)
            else:
                blocks.append(r)
        # Karşılanamayan parçalar ancak tek başına da uygunsuzsa kabul edilir (yolcu düşürmek
        # maliyet kazancı olarak sayılmaz): bu bölümleme yalnız tekil blokları uygunsuzsa geçerli.
        if any(best_order((i,)) is not None for i in bad):
            continue
        # araç ataması: küçük arama
        res = _assign(ev, fleet, blocks)
        if res is None:
            continue
        total, specs = res
        key = (len(bad), total)
        if best_total is None or key < best_total:
            best_total, best_specs, best_unserved = key, specs, bad
    extra = [Unserved(group_id=chunks[i][0], seats=chunks[i][1], reason="TEK_BASINA_UYGUN_ROTA_YOK") for i in best_unserved]
    status = "OPTIMAL" if best_total is not None else "INFEASIBLE"
    return build_plan(
        inp,
        best_specs,
        method="exact_small",
        solver_status=status,
        optimality_note="tam sayım: bütün bölümlemeler ve sıralamalar denendi" if status == "OPTIMAL" else None,
        best_bound_tl=best_total[1] if best_total else None,
        runtime_s=time.perf_counter() - t0,
        time_limit_s=time_limit_s,
        extra_unserved=extra,
    )


def _assign(ev: Evaluator, fleet, blocks):
    """Blokları farklı araçlara en ucuz biçimde ata (tam arama, küçük örnek)."""
    best = None
    order = sorted(range(len(blocks)), key=lambda k: -sum(s for _, s in blocks[k][1]))

    def rec(pos: int, used: set[str], cost: float, chosen: list[RouteSpec]):
        nonlocal best
        if best is not None and cost >= best[0] - EPS:
            return
        if pos == len(order):
            best = (cost, list(chosen))
            return
        dist, seq = blocks[order[pos]]
        load = sum(s for _, s in seq)
        gids = [g for g, _ in seq]
        tried_types: set[tuple[str, str]] = set()
        for v in fleet:
            if v.vehicle_id in used or ev.cap[v.type_id] < load or not ev.vehicle_ok(v.vehicle_id, gids):
                continue
            key = (v.type_id, v.company_id)
            if key in tried_types:  # aynı tip+sahip araçlar eşdeğer
                continue
            tried_types.add(key)
            used.add(v.vehicle_id)
            chosen.append(RouteSpec(v.vehicle_id, list(seq)))
            rec(pos + 1, used, cost + ev.route_objective(v.type_id, dist), chosen)
            chosen.pop()
            used.discard(v.vehicle_id)

    rec(0, set(), 0.0, [])
    return best
