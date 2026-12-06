"""Gerçek ölçek sezgiseli (rapor 6.5, K-12): Clarke–Wright tasarruf algoritması (açık rota)
ve ardından yerel arama (routing/local_search.py).

Açık rota: rota ilk alıştan başlar, varış düğümü M'de biter; depoya dönüş yoktur.
Başlangıçta her ziyaret parçası (Evaluator.split_chunks) kendi rotasıdır: parça -> M.
R1'in son ziyareti i, R2'nin ilk ziyareti j ise R1+R2 (... i -> j ... -> M) birleşiminin tasarrufu

    s(i, j) = f + var_rate x (km(i -> M) - km(i -> j))

(f, var_rate: i ve j'nin şirket(ler)ine hizmet verebilen en ucuz -sabit maliyeti en düşük- tip;
homojen tip varsayımı yalnız sıralama içindir). Liste büyükten küçüğe gezilir; birleşim
eval_sequence(kapasite = o şirket(ler)e hizmet verebilen en büyük etkin kapasite) ile uygunsa
uygulanır. Her iki yön (i sonu-j başı, j sonu-i başı) ayrı adaydır. Heterojen filoda bir
birleşim küçük araca sığmayan ("büyük") bir rota doğuruyorsa, havuzdaki büyük rotalar büyük
araçlara hâlâ sığmalıdır (araç sayısı sınırı); aksi halde birleşim yapılmaz.

Tek başına uygun olmayan parça "TEK_BASINA_UYGUN_ROTA_YOK", araç bulunamayan rotanın parçaları
"FILO_YETERSIZ" gerekçesiyle unserved'e yazılır; uygun parça sessizce düşürülmez.
Sonuç sezgiseldir: solver_status her zaman "FEASIBLE" (optimallik kanıtı yok).
"""
from __future__ import annotations

import random
import time

from servisnet.contract import PlanningInput, PlanOutput, Unserved
from servisnet.routing.evaluate import EPS, Evaluator, RouteSpec, assign_vehicles, build_plan
from servisnet.routing.local_search import NO, LocalSearch, RoutingModel
from servisnet.routing.tabu import TabuSearch


# ---------------------------------------------------------------- Clarke–Wright

def clarke_wright(m: RoutingModel, cand: list[int], mu: float = 1.0, noise: float = 0.0,
                  rng: random.Random | None = None) -> list[list[int]]:
    """Açık rota CW. `cand`: tek başına uygun parçaların indisleri. Dönüş: parça indisi dizileri.

    mu: tasarruf biçim parametresi, s = f + var_rate x (km(i->M) - mu x km(i->j)); mu = 1 temel CW.
    noise > 0: çok başlangıçlı aramada tasarruflar (1 + noise x U(-1, 1)) ile karıştırılır (yalnız sıralama).
    """
    ev = m.ev
    T, ratio = ev.T, ev.p.max_ride_ratio
    dwell = ev.p.dwell_min_per_stop
    dest = ev.dest

    savings: list[tuple[float, int, int]] = []
    for i in cand:
        ni, ci, si = m.node[i], m.comp[i], m.seats[i]
        lim_i = ratio * T[ni][dest] + EPS
        for j in cand:
            if i == j:
                continue
            nj, cj = m.node[j], m.comp[j]
            S = frozenset((ci, cj))
            if not m.ok(S) or si + m.seats[j] > m.qmax(S):
                continue
            # ucuz ön eleme: i'nin araç içi süresi (gerekli koşul; tam denetim aşağıda)
            if ni != nj and T[ni][nj] + dwell + T[nj][dest] > lim_i:
                continue
            f, r = m.saving_rate(S)
            s = f + r * (m.dM[i] - mu * m.edge(i, j))
            if s <= EPS:
                continue
            if not ev.eval_sequence([m.chunks[i], m.chunks[j]], capacity=m.qmax(S)).feasible:
                continue
            if noise > 0 and rng is not None:
                s *= 1.0 + noise * (2.0 * rng.random() - 1.0)
            savings.append((-s, i, j))
    savings.sort()

    seqs: dict[int, list[int]] = {c: [c] for c in cand}  # rota kimliği = ilk parçanın indisi
    route_of = {c: c for c in cand}
    load = {c: m.seats[c] for c in cand}
    comps = {c: frozenset([m.comp[c]]) for c in cand}
    big: dict[str, list[int]] = {}  # havuz -> küçük araca sığmayan rotaların yükleri

    def big_ok(pool: str, drop: tuple[int, int], new_load: int) -> bool:
        caps = m.pool_caps.get(pool, [])
        if not caps or new_load <= caps[0]:
            return True
        loads = list(big.get(pool, []))
        for L in drop:
            if L > caps[0]:
                loads.remove(L)
        loads.append(new_load)
        loads.sort(reverse=True)
        desc = caps[::-1]
        return len(loads) <= len(desc) and all(L <= desc[k] for k, L in enumerate(loads))

    for _, i, j in savings:
        ri, rj = route_of[i], route_of[j]
        if ri == rj:
            continue
        A, B = seqs[ri], seqs[rj]
        if A[-1] != i or B[0] != j:
            continue
        S = comps[ri] | comps[rj]
        if not m.ok(S):
            continue
        L = load[ri] + load[rj]
        Q = m.qmax(S)
        if L > Q:
            continue
        pool = m.pool_of[m.comp[i]]
        if not big_ok(pool, (load[ri], load[rj]), L):
            continue
        merged = A + B
        if not ev.eval_sequence(m.specs(merged), capacity=Q).feasible:
            continue
        thr = m.pool_caps[pool][0]
        bl = big.setdefault(pool, [])
        for x in (load[ri], load[rj]):
            if x > thr:
                bl.remove(x)
        if L > thr:
            bl.append(L)
        seqs[ri] = merged
        load[ri], comps[ri] = L, S
        for c in B:
            route_of[c] = ri
        del seqs[rj], load[rj], comps[rj]
    return list(seqs.values())


# ---------------------------------------------------------------- araç atama + onarım

def _finalize(m: RoutingModel, seqs: list[list[int]]):
    """assign_vehicles ile araç ata; araç bulunamayan rotaların parçalarını önce mevcut rotalara
    (atanmış aracın kapasitesiyle), sonra boş araçlarla yeni rotalara yerleştirmeyi dene.

    Dönüş: ((karşılanamayan koltuk, amaç), [(araç, parça dizisi)], karşılanamayan parçalar, onarım sayısı)
    """
    ev = m.ev
    src = [list(s) for s in seqs if s]
    lists = [m.specs(s) for s in src]
    done, failed = assign_vehicles(ev, lists)
    by_content: dict[tuple, list[int]] = {}
    for k, lst in enumerate(lists):
        by_content.setdefault(tuple(lst), []).append(k)
    assigned = [[rs.vehicle_id, src[by_content[tuple(rs.visits)].pop(0)]] for rs in done]
    left = [c for f in failed for c in src[by_content[tuple(f)].pop(0)]]
    repaired = 0
    if left:
        n0 = len(left)
        left = _repair(m, assigned, left)
        repaired = n0 - len(left)
    assigned.sort(key=lambda x: x[0])
    obj = sum(ev.route_objective(ev.vehicles[vid].type_id, m.dist_of(seq)) for vid, seq in assigned)
    return (sum(m.seats[c] for c in left), obj), assigned, left, repaired


def _repair(m: RoutingModel, assigned: list[list], left: list[int]) -> list[int]:
    ev, e = m.ev, m.edge

    def cheapest_insert(c: int, routes: list[list]) -> bool:
        sc = m.seats[c]
        cands = []
        for a, (vid, seq) in enumerate(routes):
            veh = ev.vehicles[vid]
            cap = ev.cap[veh.type_id]
            if sum(m.seats[x] for x in seq) + sc > cap or not ev.compat(veh.company_id, m.comp[c]):
                continue
            for q in range(len(seq) + 1):
                pv = seq[q - 1] if q > 0 else NO
                nx = seq[q] if q < len(seq) else NO
                cands.append((e(pv, c) + e(c, nx) - e(pv, nx), a, q, cap))
        cands.sort(key=lambda x: (x[0], x[1], x[2]))
        for _, a, q, cap in cands:
            new = routes[a][1][:q] + [c] + routes[a][1][q:]
            if ev.eval_sequence(m.specs(new), capacity=cap).feasible:
                routes[a][1] = new
                return True
        return False

    # 1) mevcut rotalara ekle
    rest = [c for c in sorted(left, key=lambda c: (-m.seats[c], c)) if not cheapest_insert(c, assigned)]
    # 2) boş araçlarla yeni rotalar (büyük araçtan başlayarak ardışık en ucuz ekleme)
    used = {vid for vid, _ in assigned}
    free = sorted((v for v in ev.inp.fleet if v.vehicle_id not in used),
                  key=lambda v: (-ev.cap[v.type_id], ev.types[v.type_id].fixed_cost_tl_per_day, v.vehicle_id))
    for v in free:
        if not rest:
            break
        cap = ev.cap[v.type_id]
        pool = [c for c in rest if ev.compat(v.company_id, m.comp[c])]
        seed = next((c for c in pool if m.seats[c] <= cap and ev.eval_sequence([m.chunks[c]], capacity=cap).feasible), None)
        if seed is None:
            continue
        route = [[v.vehicle_id, [seed]]]
        for c in pool:
            if c != seed:
                cheapest_insert(c, route)
        taken = set(route[0][1])
        assigned.append(route[0])
        rest = [c for c in rest if c not in taken]
    return rest


def _insert_into_routes(m: RoutingModel, seqs: list[list[int]], items: list[int]) -> list[int]:
    """Parçaları mevcut rotalara en ucuz uygun konuma ekle (yerinde). Dönüş: eklenemeyenler."""
    e = m.edge
    rest = []
    for c in sorted(items, key=lambda c: (-m.seats[c], c)):
        cands = []
        for a, seq in enumerate(seqs):
            S = m.comps_of(seq) | {m.comp[c]}
            if not m.ok(S) or sum(m.seats[x] for x in seq) + m.seats[c] > m.qmax(S):
                continue
            for q in range(len(seq) + 1):
                pv = seq[q - 1] if q > 0 else NO
                nx = seq[q] if q < len(seq) else NO
                cands.append((e(pv, c) + e(c, nx) - e(pv, nx), a, q))
        cands.sort()
        for _, a, q in cands:
            new = seqs[a][:q] + [c] + seqs[a][q:]
            if m.feasible(new):
                seqs[a] = new
                break
        else:
            rest.append(c)
    return rest


# ---------------------------------------------------------------- giriş noktası

def _unserved(m: RoutingModel, idx: list[int], reason: str) -> list[Unserved]:
    agg: dict[str, int] = {}
    for c in sorted(idx):
        g, s = m.chunks[c]
        agg[g] = agg.get(g, 0) + s
    return [Unserved(group_id=g, seats=s, reason=reason) for g, s in agg.items()]


def solve_cw(inp: PlanningInput, time_limit_s: float = 60.0, local_search: bool = True, seed: int = 0,
             restarts: int = 20, tabu: bool = False) -> PlanOutput:
    """tabu=True: çok başlangıca sürenin %40'ı, kalanında en iyi çözümden tabu arama (routing/tabu.py)."""
    if tabu and not local_search:
        raise ValueError("tabu arama yerel aramayla birlikte kullanılır (local_search=True)")
    t0 = time.perf_counter()
    # Arama süresi sınırın biraz altında biter: araç ataması ve plan kurulumu (_finalize, build_plan)
    # için pay bırakılır, böylece runtime_s <= time_limit_s kalır (yavaş makinede 200 durak testi).
    deadline = t0 + time_limit_s - min(3.0, 0.05 * time_limit_s)
    ev = Evaluator(inp)
    m = RoutingModel(ev, ev.split_chunks())
    method = "cw+ls+tabu" if tabu else ("cw+ls" if local_search else "cw")
    ms_deadline = t0 + 0.4 * (deadline - t0) if tabu else deadline  # çok başlangıcın süre sınırı

    cand: list[int] = []
    alone_bad: list[int] = []
    no_vehicle: list[int] = []
    for c, ch in enumerate(m.chunks):
        S = frozenset([m.comp[c]])
        if not ev.eval_sequence([ch]).feasible:
            alone_bad.append(c)
        elif not m.ok(S) or m.seats[c] > m.qmax(S):
            no_vehicle.append(c)
        else:
            cand.append(c)

    routes_cw = clarke_wright(m, cand)
    # Matris üçgen eşitsizliğine uymuyorsa tek başına uygunsuz parça başka duraklar üzerinden
    # uygun olabilir; önce mevcut rotalara eklemeyi dene, olmazsa gerekçesiyle unserved.
    n_bad = len(alone_bad)
    alone_bad_initial = list(alone_bad)
    alone_bad = _insert_into_routes(m, routes_cw, alone_bad)
    key_cw, assigned, left, repaired = _finalize(m, routes_cw)
    notes = [
        "Clarke–Wright tasarrufu (açık rota: ilk alıştan M'ye, depoya dönüş yok); sıralamada şirketin "
        "en ucuz araç tipi, birleşimde yük sınırı = şirket(ler)e hizmet verebilen en büyük etkin kapasite.",
        f"ziyaret parçası {len(m.chunks)} (tek başına uygunsuz {n_bad}, bunların {n_bad - len(alone_bad)} "
        f"tanesi başka rotaya eklendi); CW: {len(routes_cw)} rota, amaç {key_cw[1]:.2f} TL, "
        f"karşılanamayan koltuk {key_cw[0]}.",
    ]
    if local_search:
        ls = LocalSearch(m, routes_cw, ms_deadline, seed)
        routes_ls = ls.run()
        key_ls, a_ls, l_ls, r_ls = _finalize(m, routes_ls)
        mv = ", ".join(f"{k}={ls.moves[k]}" for k in ("empty", "2-opt", "relocate", "swap", "2-opt*"))
        notes.append(
            f"yerel arama (seed={seed}): {ls.passes} tur, kabul edilen hamle {mv}; "
            f"{len(routes_ls)} rota, amaç {key_ls[1]:.2f} TL"
            + ("; süre sınırında durdu." if ls.timed_out else "; yerel optimumda durdu.")
        )
        best_key, best_seqs = key_cw, [list(s) for s in routes_cw if s]
        if (key_ls[0], key_ls[1]) <= (key_cw[0], key_cw[1] + EPS):
            assigned, left, repaired = a_ls, l_ls, r_ls
            best_key, best_seqs = key_ls, routes_ls
        else:
            notes.append("yerel arama sonucu araç atamasından sonra CW'den kötü çıktı; CW planı tutuldu.")
        # Çok başlangıç (koordinatör eki): tasarruf sırası karıştırılmış CW + yerel arama; en iyisi tutulur.
        # Yerel arama araç sayısını azaltmakta takılabildiği için (MILP kıyası, 25 durak) eklendi.
        rng = random.Random(seed)
        tried = improved = 0
        mus = (1.0, 0.8, 1.2, 0.6, 1.4)
        while tried < restarts and time.perf_counter() < ms_deadline:
            tried += 1
            seqs = clarke_wright(m, cand, mu=mus[tried % len(mus)], noise=0.15, rng=rng)
            rest = _insert_into_routes(m, seqs, list(alone_bad_initial))
            if set(rest) != set(alone_bad):
                continue  # karşılaştırılabilirlik: unserved listesi aynı kalmalı
            ls2 = LocalSearch(m, seqs, ms_deadline, seed + tried)
            s2 = ls2.run()
            k2, a2, l2, r2 = _finalize(m, s2)
            if (k2[0], k2[1]) < (best_key[0], best_key[1] - EPS):
                best_key, assigned, left, repaired = k2, a2, l2, r2
                best_seqs = s2
                improved += 1
        if tried:
            notes.append(f"çok başlangıç: {tried} karışık başlangıç (μ ∈ {{0,6…1,4}}, gürültü ±%15), "
                         f"{improved} iyileşme; en iyi amaç {best_key[1]:.2f} TL.")
        if tabu:
            ts = TabuSearch(m, best_seqs, deadline, seed)
            k3, a3, l3, r3 = _finalize(m, ts.run())
            mv = ", ".join(f"{k}={v}" for k, v in sorted(ts.moves.items()))
            better = (k3[0], k3[1]) < (best_key[0], best_key[1] - EPS)
            notes.append(f"tabu arama: {ts.iters} yineleme (tabu süresi {ts.tenure[0]}–{ts.tenure[1]}), "
                         f"{ts.improvements} en iyi güncellemesi, {ts.aspirations} aspirasyon, {ts.resets} yeniden başlangıç, "
                         f"{ts.clears} tabu listesi temizliği; hamleler {mv}; "
                         f"durma: {ts.stop_reason}; amaç {k3[1]:.2f} TL"
                         + (f" (önceki en iyi {best_key[1]:.2f} TL'den iyi, tutuldu)." if better
                            else " (önceki en iyiden iyi değil; önceki plan tutuldu)."))
            if better:
                best_key, assigned, left, repaired = k3, a3, l3, r3
    if repaired:
        notes.append(f"araç ataması onarımı: {repaired} parça araçsız rotadan başka araca taşındı.")
    notes.append("araç ataması: evaluate.assign_vehicles; sezgisel sonuç, optimallik kanıtı yok.")

    extra = _unserved(m, alone_bad, "TEK_BASINA_UYGUN_ROTA_YOK") + _unserved(m, no_vehicle + left, "FILO_YETERSIZ")
    specs = [RouteSpec(vid, m.specs(seq)) for vid, seq in assigned]
    return build_plan(
        inp,
        specs,
        method=method,
        solver_status="FEASIBLE",
        optimality_note="sezgisel (Clarke–Wright + yerel arama); optimallik kanıtı yok",
        time_limit_s=time_limit_s,
        runtime_s=time.perf_counter() - t0,
        extra_unserved=extra,
        notes=notes,
    )
