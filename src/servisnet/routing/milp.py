"""Rapor 6.4 MILP modeli — küçük örnekler (15–25 durak) için kesin çözüm, OR-Tools pywraplp.

Düğümler
    Evaluator.split_chunks() parçaları (kapasiteyi aşan durak talebi aynı konumda ayrı düğüm,
    rapor kısıt 1) + sanal başlangıç S (açık rota: araç ilk alışta başlar, S'den çıkan kenarlar
    0 km) + varış düğümü M. Depoya dönüş yok; garaj boş gidişi modellenmiyor (K-14).

Değişkenler
    x_ijk ∈ {0,1}  k aracı i'den j'ye (i ∈ {S} ∪ parçalar, j ∈ parçalar ∪ {M})
    y_k   ∈ {0,1}  k aracı kullanılıyor
    z_ik  = Σ_h x_hik (ziyaret; ayrı değişken değil, doğrusal ifade)
    s_i   ≥ 0      i parçasının alış zamanı. Her parçayı tam bir araç ziyaret ettiği için
                   raporun s_ik'si araçtan bağımsız s_i'ye indirgenir (eşdeğer, daha sıkı).
    A_k            k aracının M'ye varış zamanı (raporda s_0k)

Amaç (günlük TL)
    min Σ_k f_k y_k + Σ_ijk (var_cost_k + λ·co2_k) · km_ij · x_ijk

Kısıtlar (rapor 6.4 numaraları)
    1  Σ_k z_ik = 1                               her parça tam bir araçla
    2  Σ_i q_i z_ik ≤ Q_k y_k,  Q = ⌊0,90·koltuk⌋  kapasite;  z_ik ≤ y_k
    3  Σ_i x_Sik = y_k;  akış korunumu (giren = çıkan = z_ik)
       araç sahibi uyumu: uyumsuz parça için x_·ik hiç kurulmaz (z_ik ≡ 0)
       şirket uyumu: karşılıklı izin yoksa z_ik + z_jk ≤ 1
    4  s_j ≥ s_i + t_ij (+bekleme, durak değişirse) − M(1 − Σ_k x_ijk)
       A_k ≥ s_i + t_iM − M(1 − x_iMk)
       a_i − M(1 − z_ik) ≤ A_k ≤ b_i − emniyet payı + M(1 − z_ik)
       s_i ≥ T_i − 90 (değişken alt sınırı; her parça ziyaret edildiği için koşulsuz)
    5  A_k − s_i ≤ 1,5·d_i + M(1 − z_ik),  d_i = Evaluator.direct_min (K-02)
    6  alt turlar zaman değişkenleriyle önlenir; süresi 0 olan kenarlar (aynı durağın parçaları)
       yalnız artan indis yönünde kurulur (sıra fark etmez), farklı düğümler arası 0 süreli
       kenar varsa bunlara MTZ sıra kısıtı eklenir.
    Simetri: aynı tip + sahip araçlar için y_k ≥ y_{k+1} ve sözlük sırası (sınıftaki k'inci aracın
       en küçük indisli parçası, (k−1)'incininkinden büyük): z_ik ≤ Σ_{h<i} z_h,k−1.
    Geçerli kesmeler (optimumu değiştirmez, LP gevşemesini sıkılaştırır): 2'li alt tur
       Σ_k (x_ijk + x_jik) ≤ 1; hiçbir rotada birlikte olamayacak parça kliği için Σ_{i∈klik} z_ik ≤ y_k;
       bileşen başına Σ y_k ≥ max(⌈koltuk/Q_max⌉, en büyük klik).

Bekleme serbest bırakılır (s_j ≥ ...); evaluate.py başındaki gerekçeyle bu, K-03'ün beklemesiz
çizelgesiyle aynı uygun sıra kümesini verir. Çözümden yalnız ziyaret sırası alınır, zamanlar ve
maliyet build_plan (K-03) ile yeniden hesaplanır ve MILP amacıyla karşılaştırılır.

Büyük M'ler parça bazında sıkı seçilir: s_i ∈ [max(T_i−90, a_i−1,5d_i), b_i − sp_i]
(sp_i: parçanın düğümünden M'ye parça düğümleri üzerinden en kısa süre), A_k ∈ [min a, max b].

Model boyutunu küçültme (kayıpsız): iki parça arasındaki kenar, ikisinin tek başına aynı rotada
ardışık olması zaman/pencere/uyum açısından imkânsızsa kurulmaz; aynı (tip, sahip) sınıfından
en fazla "o sınıfın taşıyabileceği parça sayısı" kadar araç alınır.
max_vehicles (kayıplı olabilir): her izin bileşeninde HER araç sınıfından (tip + sahip) en fazla
max_vehicles araç (sınıf içinde araçlar eşdeğer olduğundan "en ucuz" = sınıfın ilk N aracı).
Kısıt fiilen araç düşürdüyse OPTIMAL yalnız şu kanıtla verilir: kısıtlı modelde bulunamayan
her çözüm kesilen bir sınıftan ≥ N+1 araç kullanır ve bileşende en az (N+1)·min_rota_maliyeti
tutar; bu değer bileşenin bulunan amacından küçük değilse optimum tam filo için de geçerlidir.
"""
from __future__ import annotations

import math
import time
from dataclasses import dataclass, field
from typing import Optional

from ortools.linear_solver import pywraplp

from servisnet.contract import PlanningInput, PlanOutput, Unserved, Vehicle
from servisnet.routing.evaluate import EPS, Evaluator, RouteSpec, VisitSpec, build_plan

REL_GAP = 0.0          # çözücünün göreli MIP gap toleransı (pywraplp varsayılanı 1e-4'tür)
OBJ_RTOL = 1e-4        # MILP amacı ile build_plan amacı karşılaştırma toleransı
START, END = -1, -2    # sanal başlangıç ve varış (M) düğümleri


@dataclass
class _Chunk:
    gid: str
    seats: int
    node: int
    company: str
    a: float            # varış penceresi başı
    b: float            # varış penceresi sonu − emniyet payı
    e: float            # en erken alış T − 90
    r: float            # en uzun araç içi süre 1,5·d_i
    t_end: float        # durak → M süresi
    km_end: float       # durak → M mesafesi
    sp: float = 0.0     # durak → M en kısa süre (parça düğümleri üzerinden)
    lo: float = 0.0     # s_i alt sınırı
    hi: float = 0.0     # s_i üst sınırı


@dataclass
class _FleetInfo:
    vehicles: list[Vehicle]
    comp_of_company: dict[str, int]
    restricted: dict[int, list[tuple[str, str]]] = field(default_factory=dict)  # bileşen -> kesilen sınıflar
    no_vehicle: list[int] = field(default_factory=list)                         # hiç araç bulunamayan parçalar


# ---------------------------------------------------------------- yardımcılar

def _components(ev: Evaluator) -> dict[str, int]:
    """Şirketlerin karşılıklı izin grafiğindeki bağlı bileşenleri."""
    cids = [c.company_id for c in ev.inp.companies]
    parent = {c: c for c in cids}

    def find(c: str) -> str:
        while parent[c] != c:
            parent[c] = parent[parent[c]]
            c = parent[c]
        return c

    for i, a in enumerate(cids):
        for b in cids[i + 1 :]:
            if ev.compat(a, b):
                parent[find(a)] = find(b)
    roots: dict[str, int] = {}
    return {c: roots.setdefault(find(c), len(roots)) for c in cids}


def _select_fleet(ev: Evaluator, chunks: list[_Chunk], max_vehicles: Optional[int]) -> _FleetInfo:
    comp = _components(ev)
    classes: dict[tuple[str, str], list[Vehicle]] = {}
    for v in ev.inp.fleet:
        classes.setdefault((v.type_id, v.company_id), []).append(v)
    chosen: list[Vehicle] = []
    restricted: dict[int, list[tuple[str, str]]] = {}
    for (tid, owner), vs in classes.items():
        n_serv = sum(1 for c in chunks if c.seats <= ev.cap[tid] and ev.compat(owner, c.company))
        keep = min(len(vs), n_serv)                     # kayıpsız: her kullanılan araç ≥ 1 parça taşır
        if max_vehicles is not None and keep > max_vehicles:
            keep = max_vehicles
            restricted.setdefault(comp[owner], []).append((tid, owner))
        chosen.extend(vs[:keep])
    order = {v.vehicle_id: k for k, v in enumerate(ev.inp.fleet)}
    chosen.sort(key=lambda v: order[v.vehicle_id])
    no_vehicle = [
        i for i, c in enumerate(chunks)
        if not any(c.seats <= ev.cap[v.type_id] and ev.compat(v.company_id, c.company) for v in chosen)
    ]
    return _FleetInfo(chosen, comp, restricted, no_vehicle)


def _shortest_to_dest(ev: Evaluator, nodes: set[int]) -> dict[int, float]:
    """Parça düğümlerinden M'ye, yalnız parça düğümlerinden geçen en kısa süre (bekleme dahil)."""
    T, dest, dwell = ev.T, ev.dest, ev.p.dwell_min_per_stop
    sp = {u: T[u][dest] for u in nodes}
    for _ in range(len(nodes)):
        changed = False
        for u in nodes:
            for v in nodes:
                if v != u and T[u][v] + dwell + sp[v] < sp[u] - 1e-12:
                    sp[u] = T[u][v] + dwell + sp[v]
                    changed = True
        if not changed:
            break
    return sp


def _arc_possible(ev: Evaluator, ci: _Chunk, cj: _Chunk, leg_t: float) -> bool:
    """i hemen ardından j aynı rotada olabilir mi? (gerekli koşul; üçgen eşitsizliği varsayılmaz)"""
    if not ev.compat(ci.company, cj.company):
        return False
    arr = min(ci.b, cj.b)
    if max(ci.a, cj.a) > arr + EPS:
        return False
    pj = arr - cj.sp                      # en geç alışlar
    pi = pj - leg_t
    if pj < cj.e - EPS or pi < ci.e - EPS:
        return False
    if leg_t + cj.sp > ci.r + EPS or cj.sp > cj.r + EPS:
        return False
    return True


def _all_pairs_time(ev: Evaluator, nodes: set[int]) -> dict[tuple[int, int], float]:
    """Parça düğümleri arası en kısa süre (durak değişiminde bekleme dahil, Floyd–Warshall)."""
    T, dwell = ev.T, ev.p.dwell_min_per_stop
    d = {(u, v): (0.0 if u == v else T[u][v] + dwell) for u in nodes for v in nodes}
    for w in nodes:
        for u in nodes:
            duw = d[u, w]
            for v in nodes:
                if duw + d[w, v] < d[u, v]:
                    d[u, v] = duw + d[w, v]
    return d


def _conflict_cliques(ev: Evaluator, chunks: list[_Chunk], K: list[Vehicle]) -> list[list[int]]:
    """Hiçbir rotada birlikte bulunamayacak parça çiftleri -> açgözlü kenar-klik örtüsü.

    i, j çakışır: şirketler uyumsuz, ya da ikisini birlikte taşıyabilecek araç yok, ya da ne
    i...j ne j...i sırası (araya başka duraklar girse bile, en kısa yol süreleriyle) pencere/erken
    alış/araç içi süre kısıtlarını sağlayabilir. Her klik için Σ_{i∈klik} z_ik ≤ y_k geçerlidir.
    """
    n = len(chunks)
    spt = _all_pairs_time(ev, {c.node for c in chunks})
    caps = [(ev.cap[v.type_id], v.company_id) for v in K]
    adj: list[set[int]] = [set() for _ in range(n)]
    for i in range(n):
        ci = chunks[i]
        for j in range(i + 1, n):
            cj = chunks[j]
            q = max((Q for Q, o in caps if ev.compat(o, ci.company) and ev.compat(o, cj.company)), default=0)
            if q == 0:            # hiçbir araç ikisine birden hizmet veremez: model zaten ayırıyor
                continue
            if (
                not ev.compat(ci.company, cj.company)
                or ci.seats + cj.seats > q
                or not (_arc_possible(ev, ci, cj, spt[ci.node, cj.node]) or _arc_possible(ev, cj, ci, spt[cj.node, ci.node]))
            ):
                adj[i].add(j)
                adj[j].add(i)
    uncovered = {(i, j) for i in range(n) for j in adj[i] if i < j}
    cliques: list[list[int]] = []
    while uncovered:
        i, j = max(uncovered, key=lambda e: (len(adj[e[0]]) + len(adj[e[1]]), -e[0], -e[1]))
        cl = [i, j]
        for c in sorted(adj[i] & adj[j], key=lambda c: (-len(adj[c]), c)):
            if all(c in adj[m] for m in cl):
                cl.append(c)
        cl.sort()
        cliques.append(cl)
        for a in range(len(cl)):
            for b in range(a + 1, len(cl)):
                uncovered.discard((cl[a], cl[b]))
    return cliques


# ---------------------------------------------------------------- çözücü

def solve_milp(
    inp: PlanningInput,
    time_limit_s: float = 60.0,
    backend: str = "SCIP",
    max_vehicles: Optional[int] = None,
    warm_start: Optional[PlanOutput] = None,
) -> PlanOutput:
    """Rapor 6.4 MILP'ini kur ve çöz; sonucu build_plan ile PlanOutput'a çevir.

    time_limit_s : model kurma dahil toplam süre sınırı (çözücüye kalan süre verilir)
    backend      : pywraplp çözücüsü ("SCIP" varsayılan; "CBC", "HIGHS" de çalışır)
    max_vehicles : her izin bileşeninde her araç sınıfından (tip + sahip) en fazla bu kadar araç
                   (model boyutu). Kısıt fiilen araç düşürdüyse OPTIMAL yalnız modül başındaki
                   (N+1)·min rota kanıtıyla verilir; aksi halde FEASIBLE ve tam filo için geçerli alt sınır.
    warm_start   : başka bir yöntemin planı; SetHint ile başlangıç çözümü olarak verilir (opsiyonel).
    """
    t0 = time.perf_counter()
    ev = Evaluator(inp)
    method = f"milp_{backend.lower()}"
    p = inp.params
    notes: list[str] = []

    # --- tek başına uygun olmayan parçalar modelden önce çıkarılır
    unserved: list[Unserved] = []
    raw: list[VisitSpec] = []
    for g, s in ev.split_chunks():
        if ev.eval_sequence([(g, s)]).feasible:
            raw.append((g, s))
        else:
            unserved.append(Unserved(group_id=g, seats=s, reason="TEK_BASINA_UYGUN_ROTA_YOK"))

    chunks: list[_Chunk] = []
    for g, s in raw:
        grp = ev.groups[g]
        node = ev.gnode[g]
        chunks.append(_Chunk(
            gid=g, seats=s, node=node, company=grp.company_id,
            a=grp.window_start_min, b=grp.window_end_min - p.arrival_buffer_min,
            e=grp.shift_start_min - p.earliest_pickup_offset_min,
            r=p.max_ride_ratio * ev.direct_min(g),
            t_end=ev.T[node][ev.dest], km_end=ev.D[node][ev.dest],
        ))
    n = len(chunks)

    def finish(specs: list[RouteSpec], status: str, note: Optional[str] = None, bound: Optional[float] = None):
        return build_plan(
            inp, specs, method=method, solver_status=status, optimality_note=note, best_bound_tl=bound,
            time_limit_s=time_limit_s, runtime_s=time.perf_counter() - t0, extra_unserved=unserved, notes=notes,
        )

    if n == 0:
        notes.append("MILP: modelde ziyaret yok (bütün parçalar tek başına uygunsuz ya da talep yok)")
        return finish([], "OPTIMAL", "MILP: model boş; çözülecek ziyaret yok", 0.0)

    sp = _shortest_to_dest(ev, {c.node for c in chunks})
    for c in chunks:
        c.sp = sp[c.node]
        c.lo = max(c.e, c.a - c.r)
        c.hi = c.b - c.sp

    fleet = _select_fleet(ev, chunks, max_vehicles)
    if fleet.no_vehicle:
        notes.append("MILP: uygun araç bulunamayan parçalar: "
                     + ", ".join(f"{chunks[i].gid}({chunks[i].seats})" for i in fleet.no_vehicle))
        return finish([], "INFEASIBLE")
    K = fleet.vehicles

    solver = pywraplp.Solver.CreateSolver(backend)
    if solver is None:
        raise ValueError(f"OR-Tools çözücüsü bulunamadı: {backend}")

    # --- kenar ön hesapları
    leg = {}
    for i, ci in enumerate(chunks):
        for j, cj in enumerate(chunks):
            if i == j:
                continue
            if ci.node == cj.node and i > j:      # aynı durak: sıra fark etmez, tek yön yeter
                continue
            t, km = ev.leg(ci.gid, cj.gid)
            if _arc_possible(ev, ci, cj, t):
                leg[i, j] = (t, km)
    zero_mtz = any(t <= EPS and chunks[i].node != chunks[j].node for (i, j), (t, _) in leg.items())

    # --- değişkenler
    y: dict[int, pywraplp.Variable] = {}
    x: dict[tuple[int, int, int], pywraplp.Variable] = {}
    serv: dict[int, list[int]] = {}
    var_rate: dict[int, float] = {}
    obj = solver.Objective()
    for k, v in enumerate(K):
        Q = ev.cap[v.type_id]
        S_k = [i for i, c in enumerate(chunks) if c.seats <= Q and ev.compat(v.company_id, c.company)]
        if not S_k:
            continue
        serv[k] = S_k
        var_rate[k] = ev.var_rate(v.type_id)
        y[k] = solver.BoolVar(f"y[{v.vehicle_id}]")
        obj.SetCoefficient(y[k], ev.types[v.type_id].fixed_cost_tl_per_day)
        Sset = set(S_k)
        for i in S_k:
            x[START, i, k] = solver.BoolVar(f"x[S,{i},{k}]")
            x[i, END, k] = solver.BoolVar(f"x[{i},M,{k}]")
            obj.SetCoefficient(x[i, END, k], var_rate[k] * chunks[i].km_end)
        for (i, j), (_, km) in leg.items():
            if i in Sset and j in Sset and chunks[i].seats + chunks[j].seats <= Q:
                x[i, j, k] = solver.BoolVar(f"x[{i},{j},{k}]")
                if km:
                    obj.SetCoefficient(x[i, j, k], var_rate[k] * km)
    obj.SetMinimization()

    s = [solver.NumVar(c.lo, c.hi, f"s[{i}]") for i, c in enumerate(chunks)]
    A: dict[int, pywraplp.Variable] = {}
    for k, S_k in serv.items():
        A[k] = solver.NumVar(min(chunks[i].a for i in S_k), max(chunks[i].b for i in S_k), f"A[{k}]")

    inn: dict[tuple[int, int], list] = {}
    out: dict[tuple[int, int], list] = {}
    arc_k: dict[tuple[int, int], list] = {}
    for (i, j, k), var in x.items():
        out.setdefault((i, k), []).append(var)
        inn.setdefault((j, k), []).append(var)
        if i >= 0 and j >= 0:
            arc_k.setdefault((i, j), []).append(var)

    def z(i: int, k: int):
        return solver.Sum(inn.get((i, k), []))

    # --- kısıtlar
    for i in range(n):                                             # 1: tam bir araç
        solver.Add(solver.Sum([z(i, k) for k in serv if (i, k) in inn]) == 1)
    for k, S_k in serv.items():
        Q = ev.cap[K[k].type_id]
        solver.Add(solver.Sum(out[START, k]) == y[k])                 # 3: rota başlangıcı
        for i in S_k:
            solver.Add(solver.Sum(inn[i, k]) == solver.Sum(out[i, k]))  # 3: akış korunumu
            solver.Add(z(i, k) <= y[k])
        solver.Add(solver.Sum([chunks[i].seats * z(i, k) for i in S_k]) <= Q * y[k])   # 2: kapasite
        comps = sorted({chunks[i].company for i in S_k})              # şirket uyumu (izin geçişli değilse)
        for a_ in range(len(comps)):
            for b_ in range(a_ + 1, len(comps)):
                if ev.compat(comps[a_], comps[b_]):
                    continue
                for i in S_k:
                    if chunks[i].company != comps[a_]:
                        continue
                    for j in S_k:
                        if chunks[j].company == comps[b_]:
                            solver.Add(z(i, k) + z(j, k) <= 1)
        Ak = A[k]
        Alo, Ahi = Ak.lb(), Ak.ub()
        for i in S_k:
            c = chunks[i]
            zi = z(i, k)
            m = c.hi + c.t_end - Alo                                    # 4: varış ≥ son alış + t_iM
            if m > EPS:
                solver.Add(Ak >= s[i] + c.t_end - m * (1 - x[i, END, k]))
            if c.a - Alo > EPS:                                         # 4: pencere başı
                solver.Add(Ak >= c.a - (c.a - Alo) * (1 - zi))
            if Ahi - c.b > EPS:                                         # 4: pencere sonu
                solver.Add(Ak <= c.b + (Ahi - c.b) * (1 - zi))
            m = Ahi - c.lo - c.r                                        # 5: araç içi süre
            if m > EPS:
                solver.Add(Ak - s[i] <= c.r + m * (1 - zi))
    cliques = _conflict_cliques(ev, chunks, K)                          # birlikte olamayan parçalar
    for k, S_k in serv.items():
        Sset = set(S_k)
        for cl in cliques:
            mem = [i for i in cl if i in Sset]
            if len(mem) >= 2:
                solver.Add(solver.Sum([z(i, k) for i in mem]) <= y[k])
    classes: dict[tuple[str, str], list[int]] = {}
    for k in serv:
        classes.setdefault((K[k].type_id, K[k].company_id), []).append(k)
    for ks in classes.values():                                         # simetri kırma (aynı tip+sahip)
        for m in range(1, len(ks)):
            prev, cur = ks[m - 1], ks[m]
            solver.Add(y[prev] >= y[cur])
            # sözlük sırası: cur aracının en küçük indisli parçası prev'inkinden büyük olmalı
            S_c = serv[cur]
            for pos, i in enumerate(S_c):
                solver.Add(z(i, cur) <= solver.Sum([z(h, prev) for h in S_c[:pos]]))
    for (i, j), vars_ in arc_k.items():                                 # 4/6: zaman yayılımı
        t = leg[i, j][0]
        m = chunks[i].hi + t - chunks[j].lo
        if m > EPS:
            solver.Add(s[j] >= s[i] + t - m * (1 - solver.Sum(vars_)))
        if i < j and (j, i) in arc_k:                                   # 2'li alt tur kesmesi (geçerli)
            solver.Add(solver.Sum(vars_) + solver.Sum(arc_k[j, i]) <= 1)
    if zero_mtz:                                                        # 6: 0 süreli kenarlarda MTZ
        u = [solver.NumVar(1, n, f"u[{i}]") for i in range(n)]
        for (i, j), vars_ in arc_k.items():
            if leg[i, j][0] <= EPS:
                solver.Add(u[j] >= u[i] + 1 - n * (1 - solver.Sum(vars_)))
    # bileşen başına araç sayısı alt sınırı (geçerli kesme)
    by_comp: dict[int, list[int]] = {}
    for k in serv:
        by_comp.setdefault(fleet.comp_of_company[K[k].company_id], []).append(k)
    comp_seats: dict[int, int] = {}
    for c in chunks:
        cc = fleet.comp_of_company[c.company]
        comp_seats[cc] = comp_seats.get(cc, 0) + c.seats
    for cc, ks in by_comp.items():
        qmax = max(ev.cap[K[k].type_id] for k in ks)
        need = math.ceil(comp_seats.get(cc, 0) / qmax - 1e-9)
        need = max([need] + [len(cl) for cl in cliques if fleet.comp_of_company[chunks[cl[0]].company] == cc
                             and all(fleet.comp_of_company[chunks[i].company] == cc for i in cl)])
        if need > 1:
            solver.Add(solver.Sum([y[k] for k in ks]) >= need)

    notes.append(
        f"MILP modeli: {n} parça, {len(serv)} araç, {solver.NumVariables()} değişken "
        f"({len(x) + len(y)} ikili), {solver.NumConstraints()} kısıt, {len(cliques)} çakışma kliği "
        f"(en büyük {max((len(c) for c in cliques), default=0)})"
    )
    if fleet.restricted:
        notes.append(f"MILP: max_vehicles={max_vehicles} araç kümesini kısıtladı (bileşen başına sınıf: "
                     + "; ".join(f"{t}/{o}" for cl in fleet.restricted.values() for t, o in cl) + ")")

    # --- sıcak başlangıç (opsiyonel)
    if warm_start is not None:
        hint = _warm_hint(ev, chunks, K, serv, warm_start, set(x))
        if hint is None:
            notes.append("MILP: warm_start parça/araç eşlemesi kurulamadı, ipucu verilmedi")
        else:
            hx, hy, hs, hA = hint
            hv, vals = [], []
            for key, var in x.items():
                hv.append(var); vals.append(1.0 if key in hx else 0.0)
            for k, var in y.items():
                hv.append(var); vals.append(1.0 if k in hy else 0.0)
            for i, val in hs.items():
                hv.append(s[i]); vals.append(min(max(val, chunks[i].lo), chunks[i].hi))
            for k, val in hA.items():
                hv.append(A[k]); vals.append(min(max(val, A[k].lb()), A[k].ub()))
            solver.SetHint(hv, vals)
            notes.append(f"MILP: warm_start ipucu verildi ({warm_start.method})")

    # --- çöz
    params = pywraplp.MPSolverParameters()
    params.SetDoubleParam(pywraplp.MPSolverParameters.RELATIVE_MIP_GAP, REL_GAP)
    remaining = max(1.0, time_limit_s - (time.perf_counter() - t0))
    solver.SetTimeLimit(int(remaining * 1000))
    st = solver.Solve(params)

    bound = solver.Objective().BestBound() if st != pywraplp.Solver.INFEASIBLE else None
    if bound is not None and not math.isfinite(bound):
        bound = None
    if st == pywraplp.Solver.INFEASIBLE:
        if fleet.restricted:  # kısıtlı alt filonun uygunsuzluğu tam filo için kanıt değildir
            notes.append("MILP: max_vehicles ile kısıtlı alt filoda uygun çözüm yok; tam filo denenmedi")
            return finish([], "NO_SOLUTION")
        notes.append("MILP: model uygunsuz (araç sayısı/kapasite/uyum yetersiz)")
        return finish([], "INFEASIBLE")
    if st not in (pywraplp.Solver.OPTIMAL, pywraplp.Solver.FEASIBLE):
        notes.append(f"MILP: çözüm bulunamadı (çözücü durumu {st})")
        return finish([], "NO_SOLUTION", None, _global_bound(ev, chunks, fleet, K, serv, max_vehicles, bound, None))

    # --- çözüm çıkarma
    specs: list[RouteSpec] = []
    for k in serv:
        nxt = {i: j for (i, j, kk), var in x.items() if kk == k and var.solution_value() > 0.5}
        if START not in nxt:
            continue
        seq: list[VisitSpec] = []
        cur = nxt[START]
        while cur != END and len(seq) <= n:
            seq.append((chunks[cur].gid, chunks[cur].seats))
            cur = nxt.get(cur, END)
        specs.append(RouteSpec(K[k].vehicle_id, seq))

    n_out = sum(len(sp_.visits) for sp_ in specs)
    if n_out != n:
        notes.append(f"UYARI: çözümden {n_out} ziyaret çıkarıldı, modelde {n} parça var")

    milp_obj = solver.Objective().Value()
    eval_obj = 0.0
    comp_obj: dict[int, float] = {}
    for sp_ in specs:
        v = ev.vehicles[sp_.vehicle_id]
        se = ev.eval_sequence(sp_.visits, ev.cap[v.type_id])
        if not se.feasible:
            notes.append(f"UYARI: {sp_.vehicle_id} rotası değerlendiricide uygunsuz: {se.reasons}")
        ro = ev.route_objective(v.type_id, se.distance_km)
        eval_obj += ro
        cc = fleet.comp_of_company[v.company_id]
        comp_obj[cc] = comp_obj.get(cc, 0.0) + ro
    if abs(milp_obj - eval_obj) > OBJ_RTOL * max(1.0, abs(eval_obj)):
        notes.append(f"UYARI: MILP amacı {milp_obj:.4f} ile build_plan amacı {eval_obj:.4f} eşleşmiyor")

    if st == pywraplp.Solver.OPTIMAL:
        proven, why = _restricted_ok(ev, chunks, fleet, K, max_vehicles, comp_obj)
        if proven:
            note = f"MILP: çözücü optimumu kanıtladı (gap toleransı {REL_GAP:g})"
            if fleet.restricted:
                note += "; " + why
            return finish(specs, "OPTIMAL", note, bound)
        notes.append("MILP: kısıtlı alt filoda optimum; tam filo için kanıt yok (" + why + ")")
        lb = _global_bound(ev, chunks, fleet, K, serv, max_vehicles, bound, comp_obj)
        return finish(specs, "FEASIBLE", "MILP: kısıtlı alt filoda optimum, tam filo için kanıtsız", lb)
    notes.append("MILP: süre sınırında durdu; en iyi bulunan çözüm (optimum kanıtlanmadı)")
    lb = _global_bound(ev, chunks, fleet, K, serv, max_vehicles, bound, None)
    return finish(specs, "FEASIBLE", None, lb)


# ---------------------------------------------------------------- max_vehicles kanıtı

def _route_cost_floor(ev: Evaluator, chunks: list[_Chunk], comp_of: dict[str, int], cc: int, tid: str) -> float:
    """Bileşen cc'de tid tipinden bir rotanın en az maliyeti: sabit + değişken × (en kısa son kenar)."""
    km = min((c.km_end for c in chunks if comp_of[c.company] == cc), default=0.0)
    return ev.types[tid].fixed_cost_tl_per_day + ev.var_rate(tid) * km


def _restricted_ok(ev, chunks, fleet: _FleetInfo, K, max_vehicles, comp_obj) -> tuple[bool, str]:
    if not fleet.restricted:
        return True, ""
    parts = []
    ok = True
    for cc, classes in fleet.restricted.items():
        floor = min((max_vehicles + 1) * _route_cost_floor(ev, chunks, fleet.comp_of_company, cc, t) for t, _ in classes)
        got = comp_obj.get(cc, 0.0)
        parts.append(f"bileşen {cc}: amaç {got:.2f} ≤ (N+1)·min rota {floor:.2f}" if got <= floor + EPS
                     else f"bileşen {cc}: amaç {got:.2f} > (N+1)·min rota {floor:.2f}")
        ok &= got <= floor + EPS
    return ok, ("max_vehicles kısıtı kayıpsız kanıtlandı: " if ok else "") + "; ".join(parts)


def _global_bound(ev, chunks, fleet: _FleetInfo, K, serv, max_vehicles, bound, comp_obj) -> Optional[float]:
    """Kısıtlı modelin alt sınırını tam filo için geçerli alt sınıra çevir."""
    if not fleet.restricted:
        return bound
    comps = sorted({fleet.comp_of_company[c.company] for c in chunks})
    nr = {}
    for cc in comps:
        if cc in fleet.restricted:
            nr[cc] = min((max_vehicles + 1) * _route_cost_floor(ev, chunks, fleet.comp_of_company, cc, t)
                         for t, _ in fleet.restricted[cc])
    if comp_obj is not None:  # kısıtlı model optimumu biliniyor: bileşen bazında min(R_c, NR_c)
        return sum(min(comp_obj.get(cc, 0.0), nr.get(cc, math.inf)) for cc in comps)
    if bound is None:
        return None
    # basit alt sınır: bileşen başına ⌈koltuk/Qmax⌉ × en ucuz rota
    lb0 = {}
    for cc in comps:
        seats = sum(c.seats for c in chunks if fleet.comp_of_company[c.company] == cc)
        vs = [v for v in ev.inp.fleet if fleet.comp_of_company[v.company_id] == cc]
        qmax = max(ev.cap[v.type_id] for v in vs)
        lb0[cc] = math.ceil(seats / qmax - 1e-9) * min(
            _route_cost_floor(ev, chunks, fleet.comp_of_company, cc, v.type_id) for v in vs)
    alt = min(nr[cc] + sum(lb0[o] for o in comps if o != cc) for cc in nr)
    return min(bound, alt)


# ---------------------------------------------------------------- warm start

def _warm_hint(ev: Evaluator, chunks: list[_Chunk], K: list[Vehicle], serv: dict[int, list[int]], plan: PlanOutput,
               arcs: set[tuple[int, int, int]]):
    pool: dict[tuple[str, int], list[int]] = {}
    for i, c in enumerate(chunks):
        pool.setdefault((c.gid, c.seats), []).append(i)
    used: set[int] = set()
    hx: set[tuple[int, int, int]] = set()
    hy: set[int] = set()
    hs: dict[int, float] = {}
    hA: dict[int, float] = {}
    mapped = []
    for r in plan.routes:
        seq = []
        for vis in r.visits:
            lst = pool.get((vis.group_id, vis.seats))
            if not lst:
                return None
            i = lst.pop(0)
            seq.append(i)
            hs[i] = vis.pickup_min
        # Aynı durağın ardışık parçaları arasında model yalnız artan indis yönünde kenar kurar (sıra
        # süre/maliyeti değiştirmez); ipucu da o yöne çevrilir, yoksa kenar modelde bulunmaz.
        runs: list[list[int]] = []
        for i in seq:
            if runs and chunks[runs[-1][-1]].node == chunks[i].node:
                runs[-1].append(i)
            else:
                runs.append([i])
        seq = [i for run in runs for i in sorted(run)]
        if seq:
            mapped.append((min(seq), r, seq))
    for _, r, seq in sorted(mapped, key=lambda m: m[0]):   # sözlük sırası simetri kırmasıyla uyumlu
        src = ev.vehicles.get(r.vehicle_id)
        if src is None:
            return None
        cls = (src.type_id, src.company_id)
        k = next((k for k in serv if k not in used and (K[k].type_id, K[k].company_id) == cls
                  and all(i in serv[k] for i in seq)), None)
        if k is None:
            return None
        used.add(k)
        hy.add(k)
        hA[k] = r.arrival_min
        prev = START
        for i in seq:
            hx.add((prev, i, k))
            prev = i
        hx.add((prev, END, k))
    if any(lst for lst in pool.values()) or not hx <= arcs:
        return None  # ipucu tüm parçaları kapsamıyor ya da modelde olmayan kenar kullanıyor
    return hx, hy, hs, hA
