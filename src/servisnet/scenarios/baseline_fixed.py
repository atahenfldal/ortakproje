"""S0: mevcut sabit sistemin yeniden kurgusu (K-13, VARSAYIM).

Gerçek hat verisi olmadığı için: her şirketin kayıtlı çalışanlarının varsayılan durakları Maslak'a göre
açıya göre sıralanır (süpürme), kayıtlı kişi sayısı eşit olacak biçimde L hatta bölünür (Ş1 12, Ş2 20 —
rapor bölüm 5 tablosu). Hat içinde en uzak duraktan başlayıp en yakın komşuyla ilerlenir, Maslak'ta biter.
Sabit sistemde her hat her sabah bütün duraklarından geçer; araç sayısı talepten bağımsızdır.
Ş2'de kayıtlı kişisi en çok olan 4 hatta 45 koltuklu otobüs (rapor: 16 midibüs + 4 otobüs).
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from servisnet.contract import PlanningInput, effective_capacity
from servisnet.dataset import Dataset

LINES = {"S1": [("midi27_S1", 12)], "S2": [("bus45_S2", 4), ("midi27_S2", 16)]}


@dataclass
class FixedLine:
    line_id: str
    company_id: str
    type_id: str
    stops: list[str]          # sıra; ardından M
    registered: int


def build_fixed_lines(ds: Dataset, lines_spec: dict | None = None) -> list[FixedLine]:
    spec = lines_spec or LINES
    coords = {s.stop_id: (s.lat, s.lon) for s in ds.stops}
    d = ds.config.destination
    idx = ds.matrix.index()
    T = ds.matrix.time_min
    m = idx[d.node_id]
    emp = ds.employees.set_index("employee_id")
    default = ds.origins[ds.origins.is_default]
    out: list[FixedLine] = []
    for cid, types in spec.items():
        n_lines = sum(n for _, n in types)
        ids = set(emp.index[emp.company_id == cid])
        cnt = default[default.employee_id.isin(ids)].groupby("stop_id").size()
        ang = {s: math.atan2(coords[s][0] - d.lat, coords[s][1] - d.lon) for s in cnt.index}
        order = sorted(cnt.index, key=lambda s: ang[s])
        # en büyük açısal boşluktan kes (süpürme başlangıcı)
        gaps = [(ang[order[(k + 1) % len(order)]] - ang[order[k]]) % (2 * math.pi) for k in range(len(order))]
        start = (max(range(len(order)), key=lambda k: gaps[k]) + 1) % len(order)
        order = order[start:] + order[:start]
        total = int(cnt.sum())
        chunks: list[list[str]] = [[] for _ in range(n_lines)]
        acc = 0
        for s in order:
            k = min(n_lines - 1, int(acc * n_lines / total))
            chunks[k].append(s)
            acc += int(cnt[s])
        chunks = [c for c in chunks if c]
        while len(chunks) < n_lines:  # boş kalan hat olursa en kalabalığı böl
            big = max(range(len(chunks)), key=lambda k: len(chunks[k]))
            c = chunks.pop(big)
            chunks += [c[: len(c) // 2], c[len(c) // 2 :]]
        regs = [int(cnt[c].sum()) for c in chunks]
        rank = sorted(range(len(chunks)), key=lambda k: -regs[k])
        type_of: dict[int, str] = {}
        pos = 0
        for tid, n in types:
            for k in rank[pos : pos + n]:
                type_of[k] = tid
            pos += n
        for k, c in enumerate(chunks):
            seq = [max(c, key=lambda s: T[idx[s]][m])]
            rest = set(c) - set(seq)
            while rest:
                nxt = min(rest, key=lambda s: T[idx[seq[-1]]][idx[s]])
                seq.append(nxt)
                rest.remove(nxt)
            out.append(FixedLine(f"{cid}-H{k + 1:02d}", cid, type_of[k], seq, regs[k]))
    return out


def evaluate_fixed(ds: Dataset, inp: PlanningInput, lines: list[FixedLine], arrival_min: float = 510.0) -> dict:
    """Aynı talep (inp'teki planlanan koltuklar) sabit hatlarla taşınırsa göstergeler (şirket bazında)."""
    idx = ds.matrix.index()
    T, D = ds.matrix.time_min, ds.matrix.dist_km
    m = idx[ds.config.destination.node_id]
    types = {t.type_id: t for t in ds.config.vehicle_types}
    lam = inp.params.lambda_tl_per_kg_co2
    res: dict[str, dict] = {}
    for cid in {ln.company_id for ln in lines}:
        cl = [ln for ln in lines if ln.company_id == cid]
        stop_line = {s: ln.line_id for ln in cl for s in ln.stops}
        load = {ln.line_id: 0 for ln in cl}
        for g in inp.demand_groups:
            if g.company_id != cid or g.planned_seats == 0:
                continue
            lid = stop_line.get(g.stop_id)
            if lid is None:  # kayıtlı hatta olmayan başlangıç noktası -> en yakın hat durağına gider
                near = min(stop_line, key=lambda s: T[idx[g.stop_id]][idx[s]])
                lid = stop_line[near]
            load[lid] += g.planned_seats
        km = cost = co2 = 0.0
        seats = over = over90 = t90 = 0
        ratios = []
        for ln in cl:
            t = types[ln.type_id]
            seq = ln.stops
            lkm = sum(D[idx[a]][idx[b]] for a, b in zip(seq, seq[1:])) + D[idx[seq[-1]]][m]
            km += lkm
            cost += t.fixed_cost_tl_per_day + t.var_cost_tl_per_km * lkm
            co2 += t.co2_kg_per_km * lkm
            seats += t.seats
            over += max(0, load[ln.line_id] - t.seats)
            over90 += int(load[ln.line_id] > effective_capacity(t.seats, 0.9))
            # araç içi süre oranı (her durak; sabit hat tüm durakları dolaşır)
            tt = 0.0
            for k in range(len(seq) - 1, -1, -1):
                tt += T[idx[seq[k]]][m] if k == len(seq) - 1 else T[idx[seq[k]]][idx[seq[k + 1]]]
                if T[idx[seq[k]]][m] > 0:
                    ratios.append(tt / T[idx[seq[k]]][m])
            t90 += int(tt > inp.params.earliest_pickup_offset_min + 1e-9)  # varış T'de ise ilk alış T−90'dan önce
        pax = sum(load.values())
        res[cid] = {
            "arac": len(cl), "koltuk": seats, "yolcu": pax, "doluluk": pax / seats if seats else 0.0,
            "km": km, "maliyet_tl": cost, "co2_kg": co2, "amac_tl": cost + lam * co2,
            "koltuk_asimi": over, "yuzde90_asan_hat": over90,
            "max_sure_orani": max(ratios) if ratios else 0.0,
            "sure_orani_1_5_asan_durak_payi": sum(r > 1.5 + 1e-9 for r in ratios) / len(ratios) if ratios else 0.0,
            "karsilanamayan": 0, "t90_oncesi_hat": t90,
        }
    return res
