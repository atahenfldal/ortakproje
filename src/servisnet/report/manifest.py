"""Servis firmasına iletilecek plan (rapor 6.7 adım 4).

Araç başına durak sırası, alış saati, binecek kişi sayısı. Çalışan kimliği YOK (KVKK, rapor 7.4).
"""
from __future__ import annotations

import pandas as pd

from servisnet.contract import PlanningInput, PlanOutput, fmt_min


def manifest_frame(inp: PlanningInput, plan: PlanOutput) -> pd.DataFrame:
    labels = {s.stop_id: s.label for s in inp.stops}
    rows = []
    for r in plan.routes:
        load = 0
        # aynı duraktaki ardışık grup ziyaretlerini tek satırda topla
        merged: list[list] = []
        for v in r.visits:
            if merged and merged[-1][0] == v.stop_id and abs(merged[-1][1] - v.pickup_min) < 1e-6:
                merged[-1][2] += v.seats
            else:
                merged.append([v.stop_id, v.pickup_min, v.seats])
        for k, (sid, pick, seats) in enumerate(merged, start=1):
            load += seats
            rows.append({
                "arac": r.vehicle_id, "arac_tipi": r.type_id, "sira": k, "durak": sid, "durak_adi": labels.get(sid, sid),
                "alis_saati": fmt_min(pick), "binecek_kisi": seats, "kumulatif_yuk": load,
                "maslak_varis": fmt_min(r.arrival_min), "rota_km": round(r.distance_km, 2),
            })
    return pd.DataFrame(rows, columns=["arac", "arac_tipi", "sira", "durak", "durak_adi", "alis_saati",
                                       "binecek_kisi", "kumulatif_yuk", "maslak_varis", "rota_km"])
