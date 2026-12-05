"""SİMÜLASYON: plan çizelgesinden araç konumu (gerçek GPS değil).

Konum, ardışık duraklar arasında planlanan saatlere göre doğrusal ara değerlemedir.
Rapor KE1 H7 (30 sn güncelleme) gerçek sistem içindir; burada yalnız gösterim.
"""
from __future__ import annotations

from servisnet.contract import PlanningInput, Route

SIM_LABEL = "SİMÜLASYON"


def _coords(inp: PlanningInput) -> dict[str, tuple[float, float]]:
    c = {s.stop_id: (s.lat, s.lon) for s in inp.stops if s.lat is not None}
    d = inp.destination
    if d.lat is not None:
        c[d.node_id] = (d.lat, d.lon)
    return c


def route_timeline(inp: PlanningInput, route: Route) -> list[tuple[float, str]]:
    pts: list[tuple[float, str]] = []
    for v in route.visits:
        if not pts or pts[-1][1] != v.stop_id:
            pts.append((v.pickup_min, v.stop_id))
    pts.append((route.arrival_min, inp.destination.node_id))
    return pts


def vehicle_position(inp: PlanningInput, route: Route, t_min: float) -> dict:
    """{lat, lon, durum, sonraki} — durum: 'kalkmadı' | 'yolda' | 'varıldı'."""
    coords = _coords(inp)
    tl = route_timeline(inp, route)
    if t_min <= tl[0][0]:
        lat, lon = coords.get(tl[0][1], (None, None))
        return {"lat": lat, "lon": lon, "durum": "kalkmadı", "sonraki": tl[0][1], "etiket": SIM_LABEL}
    if t_min >= tl[-1][0]:
        lat, lon = coords.get(tl[-1][1], (None, None))
        return {"lat": lat, "lon": lon, "durum": "varıldı", "sonraki": None, "etiket": SIM_LABEL}
    for (t0, a), (t1, b) in zip(tl, tl[1:]):
        if t0 <= t_min <= t1:
            f = 0.0 if t1 == t0 else (t_min - t0) / (t1 - t0)
            if a in coords and b in coords:
                (la, lo), (lb, lob) = coords[a], coords[b]
                return {"lat": la + f * (lb - la), "lon": lo + f * (lob - lo), "durum": "yolda", "sonraki": b, "etiket": SIM_LABEL}
            return {"lat": None, "lon": None, "durum": "yolda", "sonraki": b, "etiket": SIM_LABEL}
    raise AssertionError("ulaşılamaz")
