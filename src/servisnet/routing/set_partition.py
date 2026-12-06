"""Kesin çözüm: rota sayımı + küme bölme MILP (rapor 6.4 kısıtları; ahmet.md, K-23 devamı).

1. Rota sayımı. Bir rota = parça kümesi + ziyaret sırası. Uygunluk evaluate.Evaluator.eval_sequence ile
   aynı kurallardır (K-03 çizelgesi): varış = min(pencere sonu) − emniyet payı ≥ max(pencere başı); alışlar
   varıştan geriye hesaplanır; her grup için alış ≥ T − 90 ve varış − alış ≤ 1,5·dᵢ; yük ≤ etkin kapasite;
   şirketler karşılıklı uyumlu. İki özellik sayımı eksiksiz ve kesin yapar:
   (a) Uygun bir sıranın İLK ziyareti çıkarılırsa kalan sıra da uygundur (varış ancak gecikir, kalanların
       varışa göre alış süreleri değişmez). Bu yüzden bütün uygun sıralar, uygun bir sıranın başına parça
       eklenerek (sondan başa) üretilir; tek başına uygun olmayan parça hiçbir rotanın sonunda olamaz.
   (b) Aynı küme ve aynı ilk parça için etiket (süre, E, km): süre = ilk alıştan varışa, E = max(eᵢ + ofsetᵢ)
       (varışın en az ne olması gerektiği), km. Başa ekleme yalnız bu üçlüye bağlıdır ve hepsinde monotondur;
       bu yüzden her üçte de kötü olmayan bir etiket öbürünü kayıpsız eler.
   Küme başına en küçük km tutulur (rota maliyeti yalnız km ve araç tipine bağlı).
   Model, milp.py ile aynı biçimde tek başına uygun olmayan parçaları baştan karşılanamayan sayar
   (TEK_BASINA_UYGUN_ROTA_YOK); kalan her parça tam bir rotada olmalıdır.

2. Küme bölme. Sütun = (küme, araç sınıfı = tip + sahip); maliyet = sabit + (km TL + λ·CO₂)·km.
   Satırlar: her parça tam bir kez; her sınıfta kullanılan araç ≤ filodaki sayı.

3. Çözüm (kesin): LP gevşetmesi sütun üretimiyle çözülür (fiyatlama = bütün sayılmış sütunların indirgenmiş
   maliyetini numpy ile taramak); LP değeri bütün rotalar üzerinden geçerli alt sınırdır (LB). Üst sınır (UB):
   verilen başlangıç planı ya da LP sütunlarıyla tam sayılı çözüm. Sabit araç maliyeti büyük olduğundan kök
   LP kesirli araç sayısıyla zayıf kalır; bu yüzden çözümler toplam araç sayısı k'ye göre ayrıştırılır
   (her tam sayılı çözümün tek bir k'si vardır): her k için Σx = k kısıtlı LP yine bütün sütunlar üzerinden
   çözülür (LB(k)); LB(k) k'de dışbükey olduğundan kök LP'nin araç sayısından iki yana LB(k) ≥ UB olana dek
   gidilir. Her açık k'de indirgenmiş maliyeti UB − LB(k)'den büyük sütunlar atılır (böyle bir sütunu kullanan
   her çözüm ≥ LB(k) + indirgenmiş maliyet > UB) ve kalanlarla Σx = k kısıtlı SCIP çözülür. Bütün açık k'ler
   kapanırsa sonuç TÜM rotalar için optimumdur. Süre sınırında kapanmazsa durum FEASIBLE + alt sınır (açık
   k'lerin en küçük sınırı); sayım sınırı aşılırsa NO_SOLUTION (dürüst etiket). LP sayısal sorun bildirirse
   (GLOP durum 4 gözlendi) aynı sütunlarla CLP, sonra HiGHS ile baştan kurulur.

Çözümden yalnız ziyaret sırası alınır; zaman ve maliyet build_plan ile yeniden hesaplanır ve MILP amacıyla
karşılaştırılır (uyuşmazlık notes'a yazılır).
"""
from __future__ import annotations

import math
import time
from dataclasses import dataclass
from typing import Optional

import numpy as np
from ortools.linear_solver import pywraplp

from servisnet.contract import PlanningInput, PlanOutput, Unserved
from servisnet.routing.evaluate import EPS, Evaluator, RouteSpec, VisitSpec, build_plan

LP_BACKENDS = ("GLOP", "CLP", "HIGHS_LP")   # sayısal sorunda sıradakiyle baştan kurulur
BIG = 1e7              # yapay değişken maliyeti (LP her zaman uygun olsun)
OBJ_RTOL = 1e-4        # MILP amacı ile build_plan amacı karşılaştırma toleransı
CG_BATCH = 400         # sütun üretiminde tur başına eklenen en fazla sütun
MAX_LABELS = 12_000_000   # ~3 GB bellek (S1/25/2: 27 M etikette hâlâ eksik, ~6 GB)


@dataclass
class RouteSet:
    """Sayılmış rotalar: maskeler (parça bitleri), km, yük, şirket maskesi."""
    masks: np.ndarray      # uint64
    km: np.ndarray         # float64
    load: np.ndarray       # int32
    comps: np.ndarray      # uint64 (şirket bitleri)
    labels: int
    seconds: float
    complete: bool


class _Data:
    def __init__(self, ev: Evaluator, chunks: list[VisitSpec]):
        p = ev.p
        self.ev = ev
        self.chunks = chunks
        self.n = len(chunks)
        self.node = [ev.gnode[g] for g, _ in chunks]
        self.seats = [s for _, s in chunks]
        grp = [ev.groups[g] for g, _ in chunks]
        self.a = [g.window_start_min for g in grp]
        self.b = [g.window_end_min - p.arrival_buffer_min for g in grp]
        self.e = [g.shift_start_min - p.earliest_pickup_offset_min for g in grp]
        self.r = [p.max_ride_ratio * ev.direct_min(g) for g, _ in chunks]
        self.tM = [ev.T[k][ev.dest] for k in self.node]
        self.dM = [ev.D[k][ev.dest] for k in self.node]
        cids = [c.company_id for c in ev.inp.companies]
        self.cbit = {c: 1 << k for k, c in enumerate(cids)}
        self.comp = [self.cbit[g.company_id] for g in grp]
        # şirket maskesi -> uyumlu mu (karşılıklı izin)
        self.compat_bit = {}
        for c1 in cids:
            m = 0
            for c2 in cids:
                if ev.compat(c1, c2):
                    m |= self.cbit[c2]
            self.compat_bit[self.cbit[c1]] = m
        self.qmax = max((ev.cap[v.type_id] for v in ev.inp.fleet), default=0)
        self.dwell = p.dwell_min_per_stop

    def leg(self, i: int, j: int) -> tuple[float, float]:
        if self.node[i] == self.node[j]:
            return 0.0, 0.0
        ev = self.ev
        return ev.T[self.node[i]][self.node[j]] + self.dwell, ev.D[self.node[i]][self.node[j]]

    def comps_ok(self, cmask: int, cx: int) -> bool:
        if cmask & cx:
            return True
        allowed = self.compat_bit[cx]
        m = cmask
        while m:
            low = m & -m
            if not (allowed & low) or not (self.compat_bit[low] & cx):
                return False
            m ^= low
        return True

    def alone_ok(self, c: int) -> bool:
        A = self.b[c]
        return (A >= self.a[c] - EPS and A - self.tM[c] >= self.e[c] - EPS and self.tM[c] <= self.r[c] + EPS
                and self.seats[c] <= self.qmax)


def _dominated(lab, L) -> bool:
    return any(o[0] <= lab[0] + EPS and o[1] <= lab[1] + EPS and o[2] <= lab[2] + EPS for o in L)


def enumerate_routes(dat: _Data, items: list[int], max_labels: int = MAX_LABELS,
                     deadline: float = math.inf) -> RouteSet:
    """items içindeki parçalardan oluşan bütün uygun rotalar (küme başına en kısa km)."""
    t0 = time.perf_counter()
    a, b, e, r, seats, comp = dat.a, dat.b, dat.e, dat.r, dat.seats, dat.comp
    best: dict[int, float] = {}
    info: dict[int, tuple[float, float, int, int]] = {}   # mask -> (A, amax, yük, şirket maskesi)
    level: dict[tuple[int, int], list[tuple[float, float, float]]] = {}
    for c in items:
        if not dat.alone_ok(c):
            continue
        m = 1 << c
        level[(m, c)] = [(dat.tM[c], e[c] + dat.tM[c], dat.dM[c])]
        best[m] = dat.dM[c]
        info[m] = (b[c], a[c], seats[c], comp[c])
    labels = len(level)
    complete = True
    legs = {(x, f): dat.leg(x, f) for x in items for f in items if x != f}
    while level:
        nxt: dict[tuple[int, int], list[tuple[float, float, float]]] = {}
        for (mask, f), labs in level.items():
            A, amax, load, cm = info[mask]
            for x in items:
                if mask >> x & 1 or load + seats[x] > dat.qmax or not dat.comps_ok(cm, comp[x]):
                    continue
                A2 = A if A < b[x] else b[x]
                am2 = amax if amax > a[x] else a[x]
                if A2 < am2 - EPS:
                    continue
                t, d = legs[(x, f)]
                m2 = mask | (1 << x)
                key = (m2, x)
                for dur, E, km in labs:
                    off = t + dur
                    if off > r[x] + EPS or A2 < E - EPS or A2 - off < e[x] - EPS:
                        continue
                    E2 = e[x] + off
                    lab = (off, E if E > E2 else E2, km + d)
                    L = nxt.get(key)
                    if L is None:
                        nxt[key] = [lab]
                    else:
                        if _dominated(lab, L):
                            continue
                        L[:] = [o for o in L if not (lab[0] <= o[0] + EPS and lab[1] <= o[1] + EPS and lab[2] <= o[2] + EPS)]
                        L.append(lab)
                    if m2 not in info:
                        info[m2] = (A2, am2, load + seats[x], cm | comp[x])
                    if lab[2] < best.get(m2, math.inf):
                        best[m2] = lab[2]
            if time.perf_counter() > deadline:
                complete = False
                break
        if not complete:
            break
        labels += sum(len(v) for v in nxt.values())
        if labels > max_labels:
            complete = False
            break
        level = nxt
    masks = np.fromiter(best.keys(), dtype=np.uint64, count=len(best))
    km = np.fromiter(best.values(), dtype=np.float64, count=len(best))
    load = np.fromiter((info[m][2] for m in best), dtype=np.int32, count=len(best))
    comps = np.fromiter((info[m][3] for m in best), dtype=np.uint64, count=len(best))
    return RouteSet(masks, km, load, comps, labels, time.perf_counter() - t0, complete)


def best_sequence(dat: _Data, mask: int) -> tuple[list[int], float]:
    """Kümenin en kısa km'li uygun sırası (küçük küme: etiketlerde yol da tutulur)."""
    items = [c for c in range(dat.n) if mask >> c & 1]
    level = {}
    for c in items:
        if dat.alone_ok(c):
            level[(1 << c, c)] = [(dat.tM[c], dat.e[c] + dat.tM[c], dat.dM[c], (c,))]
    best = (None, math.inf)
    while level:
        nxt = {}
        for (m, f), labs in level.items():
            if m == mask:
                for lab in labs:
                    if lab[2] < best[1]:
                        best = (list(lab[3]), lab[2])
                continue
            g = [dat.b[c] for c in items if m >> c & 1]
            A = min(g)
            amax = max(dat.a[c] for c in items if m >> c & 1)
            for x in items:
                if m >> x & 1:
                    continue
                A2, am2 = min(A, dat.b[x]), max(amax, dat.a[x])
                if A2 < am2 - EPS:
                    continue
                t, d = dat.leg(x, f)
                for dur, E, km, path in labs:
                    off = t + dur
                    if off > dat.r[x] + EPS or A2 < E - EPS or A2 - off < dat.e[x] - EPS:
                        continue
                    nxt.setdefault((m | (1 << x), x), []).append((off, max(E, dat.e[x] + off), km + d, (x,) + path))
        level = nxt
    return best


# ---------------------------------------------------------------- çözücü

def _member_sum(masks: np.ndarray, vals: np.ndarray) -> np.ndarray:
    out = np.zeros(len(masks), dtype=np.float64)
    for i, v in enumerate(vals):
        if v != 0.0:
            out += ((masks >> np.uint64(i)) & np.uint64(1)).astype(np.float64) * v
    return out


def solve_set_partition(
    inp: PlanningInput,
    time_limit_s: float = 600.0,
    warm_start: Optional[PlanOutput] = None,
    max_labels: int = MAX_LABELS,
    backend: str = "SCIP",
) -> PlanOutput:
    t0 = time.perf_counter()
    deadline = t0 + time_limit_s
    ev = Evaluator(inp)
    p = inp.params
    method = f"setpart_{backend.lower()}"
    notes: list[str] = []
    all_chunks = ev.split_chunks()
    unserved: list[Unserved] = []
    chunks: list[VisitSpec] = []
    for g, s in all_chunks:
        if ev.eval_sequence([(g, s)]).feasible:
            chunks.append((g, s))
        else:
            unserved.append(Unserved(group_id=g, seats=s, reason="TEK_BASINA_UYGUN_ROTA_YOK"))
    stats = {"rota": 0, "etiket": 0, "sayim_sn": 0.0, "lp_alt_sinir": None, "kalan_sutun": None, "lp_tur": 0}

    def finish(specs, status, note=None, bound=None):
        plan = build_plan(inp, specs, method=method, solver_status=status, optimality_note=note, best_bound_tl=bound,
                          time_limit_s=time_limit_s, runtime_s=time.perf_counter() - t0, extra_unserved=unserved,
                          notes=notes)
        plan_stats[id(plan)] = stats
        return plan

    if not chunks:
        notes.append("küme bölme: modelde ziyaret yok")
        return finish([], "OPTIMAL", "model boş", 0.0)
    if len(chunks) > 63:
        notes.append(f"küme bölme: {len(chunks)} parça > 63 (bit maskesi sınırı); kesin model kurulmadı")
        return finish([], "NO_SOLUTION")

    dat = _Data(ev, chunks)
    rs = enumerate_routes(dat, list(range(dat.n)), max_labels=max_labels, deadline=deadline)
    stats.update(rota=len(rs.masks), etiket=rs.labels, sayim_sn=round(rs.seconds, 1))
    notes.append(f"rota sayımı: {dat.n} parça, {len(rs.masks)} uygun küme, {rs.labels} etiket, {rs.seconds:.1f} sn"
                 + ("" if rs.complete else " — SINIRDA DURDU (eksik)"))
    if not rs.complete:
        notes.append("küme bölme: rota sayımı etiket/süre sınırını aştı; eksik sütunlarla optimum iddia edilemez")
        return finish([], "NO_SOLUTION")

    # --- araç sınıfları (tip, sahip) ve sütunlar
    classes: dict[tuple[str, str], int] = {}
    for v in inp.fleet:
        classes[(v.type_id, v.company_id)] = classes.get((v.type_id, v.company_id), 0) + 1
    cls = list(classes)
    col_route, col_cls, col_cost = [], [], []
    for k, (tid, owner) in enumerate(cls):
        okc = 0
        for c2, bit in dat.cbit.items():
            if ev.compat(owner, c2):
                okc |= bit
        sel = (rs.load <= ev.cap[tid]) & ((rs.comps & ~np.uint64(okc)) == 0)
        idx = np.nonzero(sel)[0]
        col_route.append(idx)
        col_cls.append(np.full(len(idx), k, dtype=np.int32))
        col_cost.append(ev.types[tid].fixed_cost_tl_per_day + ev.var_rate(tid) * rs.km[idx])
    col_route = np.concatenate(col_route)
    col_cls = np.concatenate(col_cls)
    col_cost = np.concatenate(col_cost)
    col_masks = rs.masks[col_route]
    ncol = len(col_cost)
    covered = int(np.bitwise_or.reduce(col_masks)) if ncol else 0
    if covered != (1 << dat.n) - 1:
        notes.append("küme bölme: bazı parçalar için uygun araçlı rota yok; model uygunsuz")
        return finish([], "INFEASIBLE")

    # --- kök LP: sütun üretimi (fiyatlama = bütün sütunları tam tarama)
    in_lp: set[int] = set()
    for c in range(dat.n):  # her parça için en ucuz tekli sütun
        js = np.nonzero(col_masks == np.uint64(1 << c))[0]
        if len(js):
            in_lp.add(int(js[np.argmin(col_cost[js])]))
    ws_cols = _warm_columns(ev, dat, warm_start, col_masks, col_cls, cls, col_cost)
    in_lp |= ws_cols
    lp = _LP(dat.n, cls, classes, col_masks, col_cls, col_cost, notes)
    lp.add(sorted(in_lp))
    st, lb, _ = _colgen(lp, col_masks, col_cls, col_cost, deadline, stats)
    if st == "time":
        notes.append("küme bölme: LP sütun üretimi süre sınırında durdu")
    if st != "ok":
        return finish([], "NO_SOLUTION")
    if lp.art_used():
        notes.append("küme bölme: LP gevşetmesi yapay değişkensiz uygun değil; model uygunsuz")
        return finish([], "INFEASIBLE")
    sx = lp.nveh()
    stats["lp_alt_sinir"] = lb
    notes.append(f"LP gevşetmesi (bütün {ncol} sütun üzerinden): {lb:.2f} TL, {stats['lp_tur']} tur, "
                 f"{len(lp.cols)} sütun, LP araç sayısı {sx:.3f}")

    # --- üst sınır: verilen plan + LP sütunlarıyla tam sayılı çözüm
    ub, sol = math.inf, None
    if ws_cols:
        ub, sol = float(sum(col_cost[j] for j in ws_cols)), sorted(ws_cols)
    r1 = _mip(sorted(lp.cols), col_masks, col_cls, col_cost, cls, classes, dat.n, deadline, backend, ub)
    if r1 is not None and r1[0] < ub - EPS:
        ub, sol = r1[0], r1[1]
    if sol is None:
        notes.append("küme bölme: üst sınır bulunamadı (LP sütunlarıyla tam sayılı çözüm yok)")
        return finish([], "NO_SOLUTION", None, lb)

    # --- toplam araç sayısı k'ye göre ayrıştırma. Her tam sayılı çözümün tam bir k'si vardır; LB(k) = Σx = k
    # kısıtlı LP (bütün sütunlar üzerinde sütun üretimiyle). LB(k), k'de dışbükeydir (sağ taraf parametrik LP):
    # kök LP'nin araç sayısından iki yana LB(k) ≥ UB olana dek ilerlenir. Her k'de indirgenmiş maliyeti
    # UB − LB(k)'den büyük sütun atılır ve kalanlarla Σx = k kısıtlı SCIP çözülür.
    kmax = min(sum(classes.values()), dat.n)
    k0 = min(max(1, math.floor(sx + 1e-6)), kmax)
    lbk: dict[int, tuple[float, np.ndarray]] = {}
    pruned: dict[int, float] = {}   # LB(k) ≥ UB: bu k'de UB'den iyi çözüm yok
    lb_ok = True
    for ks in (range(k0, 0, -1), range(k0 + 1, kmax + 1)):
        for k in ks:
            lp.set_k(k)
            st, val, rc = _colgen(lp, col_masks, col_cls, col_cost, deadline, stats)
            if st != "ok":
                lb_ok = False
                notes.append(f"küme bölme: k={k} LP'si {'süre sınırında durdu' if st == 'time' else 'çözülemedi'}")
                break
            if val >= ub - EPS:
                pruned[k] = val
                break
            lbk[k] = (val, rc)
        if not lb_ok:
            break
    lp.set_k(None)
    allk = {**{k: v for k, (v, _) in lbk.items()}, **pruned}
    notes.append(f"araç sayısına göre LP alt sınırları (UB {ub:.2f}): "
                 + ", ".join(f"k={k}: " + ("uygun değil" if v >= BIG / 2 else f"{v:.2f}") + (" (elendi)" if k in pruned else "")
                             for k, v in sorted(allk.items())))
    open_bounds: list[float] = []
    kept = 0
    for k in sorted(lbk, key=lambda k: lbk[k][0]):
        lbv, rc = lbk[k]
        if lbv >= ub - EPS:
            continue
        keep = set(int(j) for j in np.nonzero(rc <= ub - lbv + 1e-6)[0])
        if len(sol) == k:
            keep |= set(sol)
        kept += len(keep)
        notes.append(f"k={k}: indirgenmiş maliyet eleme UB {ub:.2f}, LB(k) {lbv:.2f}, kalan {len(keep)} / {ncol} sütun")
        r2 = _mip(sorted(keep), col_masks, col_cls, col_cost, cls, classes, dat.n, deadline, backend, ub,
                  exact=True, k=k, hint=sol if len(sol) == k else None)
        if r2 is None:
            open_bounds.append(lbv)
            continue
        val, chosen, status, mip_bound = r2
        if chosen is not None and val < ub - EPS:
            ub, sol = val, chosen
        if status == "INFEASIBLE":   # kalan sütunlarla çözüm yok: bu k'de UB'den iyi çözüm yok
            continue
        if status != "OPTIMAL":
            b = lbv if mip_bound is None or not math.isfinite(mip_bound) else max(lbv, mip_bound)
            open_bounds.append(b)
    stats["kalan_sutun"] = kept
    proven = lb_ok and not open_bounds
    bound = ub if proven else (lb if not lb_ok else min([ub] + open_bounds))

    # --- plan
    specs: list[RouteSpec] = []
    used: dict[int, int] = {}
    vehicles_by_cls: dict[int, list[str]] = {k: [v.vehicle_id for v in inp.fleet if (v.type_id, v.company_id) == c]
                                            for k, c in enumerate(cls)}
    for j in sorted(sol, key=lambda j: (int(col_cls[j]), int(col_masks[j]))):
        k = int(col_cls[j])
        seq, km = best_sequence(dat, int(col_masks[j]))
        if seq is None or abs(km - rs.km[col_route[j]]) > 1e-6:
            notes.append(f"UYARI: küme {int(col_masks[j])} için sıra yeniden kurulamadı")
            continue
        vid = vehicles_by_cls[k][used.get(k, 0)]
        used[k] = used.get(k, 0) + 1
        specs.append(RouteSpec(vid, [chunks[c] for c in seq]))
    eval_obj = sum(ev.route_objective(ev.vehicles[s.vehicle_id].type_id, ev.eval_sequence(s.visits).distance_km) for s in specs)
    for s in specs:
        se = ev.eval_sequence(s.visits, ev.cap[ev.vehicles[s.vehicle_id].type_id])
        if not se.feasible:
            notes.append(f"UYARI: {s.vehicle_id} rotası değerlendiricide uygunsuz: {se.reasons}")
    if abs(eval_obj - ub) > OBJ_RTOL * max(1.0, abs(ub)):
        notes.append(f"UYARI: küme bölme amacı {ub:.4f} ile build_plan amacı {eval_obj:.4f} eşleşmiyor")
    if proven:
        return finish(specs, "OPTIMAL", "küme bölme: bütün uygun rotalar sayıldı, araç sayısına göre LP + indirgenmiş maliyet "
                      f"eleme + {backend} ile optimum kanıtlandı (gap toleransı 0)", ub)
    notes.append("küme bölme: süre sınırında durdu; en iyi bulunan çözüm (optimum kanıtlanmadı)")
    return finish(specs, "FEASIBLE", None, bound)


plan_stats: dict[int, dict] = {}   # id(plan) -> sayım/LP istatistikleri (deney tablosu için)



class _LP:
    """Küme bölme LP gevşetmesi: kapsama (= 1), araç sınıfı (≤ adet), toplam araç (= k ya da serbest).
    Kapsama ve toplam araç satırlarında BIG maliyetli yapay değişkenler LP'yi her zaman uygun tutar.
    Sütunlar artımlı eklenir; çözücü sayısal sorun bildirirse sıradaki LP çözücüsüyle baştan kurulur."""

    def __init__(self, n, cls, classes, col_masks, col_cls, col_cost, notes):
        self.n, self.cls, self.classes = n, cls, classes
        self.cm, self.cc, self.cost = col_masks, col_cls, col_cost
        self.notes = notes
        self.names = list(LP_BACKENDS)
        self.cols: list[int] = []
        self.k: Optional[int] = None
        self._build()

    def _build(self):
        s = pywraplp.Solver.CreateSolver(self.names[0])
        self.s = s
        self.cover = [s.Constraint(1.0, 1.0) for _ in range(self.n)]
        self.cap = [s.Constraint(-s.infinity(), float(self.classes[c])) for c in self.cls]
        self.cnt = s.Constraint(-s.infinity(), s.infinity())
        self.set_k(self.k)
        obj = s.Objective()
        self.art = []
        for row, sign in [(c, 1.0) for c in self.cover] + [(self.cnt, 1.0), (self.cnt, -1.0)]:
            v = s.NumVar(0.0, s.infinity(), "")
            obj.SetCoefficient(v, BIG)
            row.SetCoefficient(v, sign)
            self.art.append(v)
        obj.SetMinimization()
        self.xs = []
        cols, self.cols = self.cols, []
        self.add(cols)

    def set_k(self, k: Optional[int]) -> None:
        self.k = k
        inf = self.s.infinity()
        self.cnt.SetBounds(-inf, inf) if k is None else self.cnt.SetBounds(float(k), float(k))

    def add(self, cols) -> None:
        s = self.s
        obj = s.Objective()
        for j in cols:
            v = s.NumVar(0.0, s.infinity(), "")
            obj.SetCoefficient(v, float(self.cost[j]))
            m = int(self.cm[j])
            while m:
                low = m & -m
                self.cover[low.bit_length() - 1].SetCoefficient(v, 1.0)
                m ^= low
            self.cap[int(self.cc[j])].SetCoefficient(v, 1.0)
            self.cnt.SetCoefficient(v, 1.0)
            self.xs.append(v)
            self.cols.append(int(j))

    def solve(self) -> bool:
        while True:
            st = self.s.Solve()
            if st == pywraplp.Solver.OPTIMAL:
                return True
            bad = self.names.pop(0)
            if not self.names:
                self.notes.append(f"küme bölme: LP çözülemedi ({bad}, durum {st})")
                return False
            self.notes.append(f"küme bölme: {bad} LP durumu {st}; {self.names[0]} ile yeniden kuruldu")
            self._build()

    def value(self) -> float:
        return self.s.Objective().Value()

    def duals(self):
        return (np.array([c.dual_value() for c in self.cover]), np.array([c.dual_value() for c in self.cap]),
                self.cnt.dual_value())

    def art_used(self) -> bool:
        return max(v.solution_value() for v in self.art) > 1e-6

    def nveh(self) -> float:
        return float(sum(v.solution_value() for v in self.xs))


def _colgen(lp: _LP, col_masks, col_cls, col_cost, deadline, stats):
    """LP'yi bütün sütunlar üzerinden çöz: negatif indirgenmiş maliyetli sütun kalmayana dek ekle.
    Dönüş: (durum ok/time/fail, LP değeri, bütün sütunların indirgenmiş maliyeti)."""
    while True:
        if time.perf_counter() > deadline:
            return "time", None, None
        stats["lp_tur"] += 1
        if not lp.solve():
            return "fail", None, None
        pi, mu, sg = lp.duals()
        rc = col_cost - _member_sum(col_masks, pi) - mu[col_cls] - sg
        rcm = rc.copy()
        rcm[lp.cols] = np.inf
        neg = np.nonzero(rcm < -1e-6)[0]
        if len(neg) == 0:
            return "ok", lp.value(), rc
        lp.add([int(j) for j in neg[np.argsort(rcm[neg])[:CG_BATCH]]])


def _mip(cols, col_masks, col_cls, col_cost, cls, classes, n, deadline, backend, ub, exact=False, k=None, hint=None):
    if deadline - time.perf_counter() <= 1.0 or not cols:
        return None
    s = pywraplp.Solver.CreateSolver(backend)
    xs = [s.BoolVar("") for _ in cols]
    cover = [s.Constraint(1.0, 1.0) for _ in range(n)]
    cap = [s.Constraint(-s.infinity(), float(classes[c])) for c in cls]
    cnt = s.Constraint(float(k), float(k)) if k is not None else None
    obj = s.Objective()
    for v, j in zip(xs, cols):
        obj.SetCoefficient(v, float(col_cost[j]))
        m = int(col_masks[j])
        while m:
            low = m & -m
            cover[low.bit_length() - 1].SetCoefficient(v, 1.0)
            m ^= low
        cap[int(col_cls[j])].SetCoefficient(v, 1.0)
        if cnt is not None:
            cnt.SetCoefficient(v, 1.0)
    obj.SetMinimization()
    if hint:
        hs = set(hint)
        s.SetHint(xs, [1.0 if j in hs else 0.0 for j in cols])
    params = pywraplp.MPSolverParameters()
    params.SetDoubleParam(pywraplp.MPSolverParameters.RELATIVE_MIP_GAP, 0.0)
    remaining = deadline - time.perf_counter()   # model kurma süresi düşüldükten sonra
    if remaining <= 1.0:
        return None
    s.SetTimeLimit(int((remaining if exact else min(remaining, 60.0)) * 1000))
    st = s.Solve(params)
    if st not in (pywraplp.Solver.OPTIMAL, pywraplp.Solver.FEASIBLE):
        if exact:
            return (math.inf, None, "INFEASIBLE" if st == pywraplp.Solver.INFEASIBLE else "NO_SOLUTION", None)
        return None
    chosen = [j for v, j in zip(xs, cols) if v.solution_value() > 0.5]
    val = float(sum(col_cost[j] for j in chosen))
    if not exact:
        return val, chosen
    return val, chosen, "OPTIMAL" if st == pywraplp.Solver.OPTIMAL else "FEASIBLE", obj.BestBound()


def _warm_columns(ev, dat, plan, col_masks, col_cls, cls, col_cost) -> set[int]:
    """Başlangıç planının rotalarını sütunlara eşle (eşlenemezse boş küme)."""
    if plan is None:
        return set()
    pool: dict[VisitSpec, list[int]] = {}
    for i, ch in enumerate(dat.chunks):
        pool.setdefault(ch, []).append(i)
    out: set[int] = set()
    for r in plan.routes:
        m = 0
        for v in r.visits:
            lst = pool.get((v.group_id, v.seats))
            if not lst:
                return set()
            m |= 1 << lst.pop(0)
        veh = ev.vehicles.get(r.vehicle_id)
        if veh is None:
            return set()
        k = cls.index((veh.type_id, veh.company_id))
        js = np.nonzero((col_masks == np.uint64(m)) & (col_cls == k))[0]
        if len(js) == 0:
            return set()
        out.add(int(js[0]))
    if any(pool.values()):
        return set()
    return out


def stats_of(plan: PlanOutput) -> dict:
    return plan_stats.get(id(plan), {})
