"""Tek giriş noktası: solve(PlanningInput, method) -> PlanOutput.

Yöntemler:
- exact_small : tam sayım (<= 8 ziyaret), kanıtlı optimum
- cw          : Clarke-Wright (açık rota) + yerel arama  [routing/cw.py]
- tabu        : cw + tabu arama (rapor 6.5)              [routing/tabu.py]
- setpart     : rota sayımı + küme bölme, kesin (küçük örnekler) [routing/set_partition.py]
- milp        : rapor 6.4 MILP, OR-Tools/SCIP           [routing/milp.py]
- auto        : ziyaret sayısı küçükse exact_small, değilse cw

Varsayılan senaryoda (izin listeleri boş) problem şirketlere ayrışır; ayrıştırma
çözücülerin içinde yapılır.
"""
from __future__ import annotations

from servisnet.contract import PlanningInput, PlanOutput
from servisnet.routing.evaluate import Evaluator


def solve(inp: PlanningInput, method: str = "auto", time_limit_s: float = 60.0, **kw) -> PlanOutput:
    if method == "auto":
        method = "exact_small" if len(Evaluator(inp).split_chunks()) <= 7 else "cw"
    if method == "exact_small":
        from servisnet.routing.exact_small import solve_exact_small

        return solve_exact_small(inp, time_limit_s=time_limit_s)
    if method == "cw":
        from servisnet.routing.cw import solve_cw

        return solve_cw(inp, time_limit_s=time_limit_s, **kw)
    if method == "tabu":
        from servisnet.routing.cw import solve_cw

        return solve_cw(inp, time_limit_s=time_limit_s, tabu=True, **kw)
    if method == "setpart":
        from servisnet.routing.set_partition import solve_set_partition

        return solve_set_partition(inp, time_limit_s=time_limit_s, **kw)
    if method == "milp":
        from servisnet.routing.milp import solve_milp

        return solve_milp(inp, time_limit_s=time_limit_s, **kw)
    raise ValueError(f"bilinmeyen yöntem: {method}")
