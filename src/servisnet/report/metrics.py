"""Şirket paneli göstergeleri (Kalite Evi 2: T1 doluluk, T2 kişi başı maliyet, T3 panel, T4 emisyon).

Bütün sayılar aynı plan.json'dan hesaplanır; doluluk = yolcu / koltuk (rapor 5.a tanımı).
"""
from __future__ import annotations

import pandas as pd

from servisnet.contract import PlanningInput, PlanOutput, fmt_min


def route_table(inp: PlanningInput, plan: PlanOutput) -> pd.DataFrame:
    seats = {t.type_id: t.seats for t in inp.vehicle_types}
    groups = {g.group_id: g for g in inp.demand_groups}
    T = inp.matrix.time_min
    idx = inp.matrix.index()
    dest = idx[inp.destination.node_id]
    rows = []
    for r in plan.routes:
        pax = sum(v.seats for v in r.visits)
        ratios = [(r.arrival_min - v.pickup_min) / T[idx[v.stop_id]][dest] for v in r.visits if T[idx[v.stop_id]][dest] > 0]
        rows.append({
            "arac": r.vehicle_id, "sirket": ",".join(r.company_ids), "tip": r.type_id, "koltuk": seats[r.type_id],
            "yolcu": pax,
            "kesin": sum(min(v.seats, len(groups[v.group_id].reserved)) for v in r.visits),
            "doluluk": pax / seats[r.type_id],
            "durak_sayisi": len({v.stop_id for v in r.visits}),
            "ilk_alis": fmt_min(r.visits[0].pickup_min), "varis": fmt_min(r.arrival_min),
            "km": r.distance_km, "maliyet_tl": r.fixed_cost_tl + r.var_cost_tl, "co2_kg": r.co2_kg,
            "en_buyuk_sure_orani": max(ratios) if ratios else 0.0,
        })
    return pd.DataFrame(rows)


def company_kpis(inp: PlanningInput, plan: PlanOutput) -> pd.DataFrame:
    seats = {t.type_id: t.seats for t in inp.vehicle_types}
    groups = {g.group_id: g for g in inp.demand_groups}
    out = []
    for c in inp.companies:
        rs = [r for r in plan.routes if c.company_id in r.company_ids]
        pax = sum(v.seats for r in rs for v in r.visits if groups[v.group_id].company_id == c.company_id)
        res = sum(len(g.reserved) for g in inp.demand_groups if g.company_id == c.company_id)
        planned = sum(g.planned_seats for g in inp.demand_groups if g.company_id == c.company_id)
        uns = sum(u.seats for u in plan.unserved if groups[u.group_id].company_id == c.company_id)
        # paylaşılan araçlarda maliyet yolcu payına göre bölünür (yalnız havuz senaryosunda)
        cost = co2 = km = 0.0
        cap = 0
        for r in rs:
            tot = sum(v.seats for v in r.visits)
            mine = sum(v.seats for v in r.visits if groups[v.group_id].company_id == c.company_id)
            share = mine / tot if tot else 0.0
            cost += share * (r.fixed_cost_tl + r.var_cost_tl)
            co2 += share * r.co2_kg
            km += share * r.distance_km
            cap += seats[r.type_id] * share
        out.append({
            "sirket": c.name, "arac": len(rs), "koltuk": cap, "planlanan_yolcu": pax,
            "kesin_rezervasyon": res, "tahmini_koltuk": planned - res, "karsilanamayan": uns,
            "doluluk": pax / cap if cap else 0.0, "km": km, "maliyet_tl_gun": cost, "co2_kg_gun": co2,
            "kisi_basi_tl": cost / pax if pax else 0.0,
        })
    return pd.DataFrame(out)
