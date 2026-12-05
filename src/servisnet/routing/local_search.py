"""Yerel arama (rapor 6.5, K-12): rota içi 2-opt, rotalar arası relocate ve swap, rota boşaltma.

Ziyaret birimi `Evaluator.split_chunks()` parçasıdır; parçalar burada tamsayı indisle tutulur
(aynı grubun eş boyutlu iki parçası aynı (group_id, seats) çiftini taşıyabilir).

Bütün uygunluk kararları `Evaluator.eval_sequence`'tan gelir. Bu modül yalnız hızlı ön eleme
(mesafe/maliyet farkı) yapar; aday hamle ancak eval_sequence onaylarsa uygulanır.

Arama içi rota maliyeti (vekil): rotanın şirket kümesine hizmet verebilen araç tipleri içinde
yükü taşıyabilen en ucuz tip için `Evaluator.route_objective` ile aynı formül
(sabit + var_rate x km). Gerçek araç ataması sonda `evaluate.assign_vehicles` ile yapılır.

Kabul kuralı: (filo açığı, vekil amaç) sözlük sırasında KESİN azalma. Filo açığı = filo
havuzunda (uyumluluk grafiğinin bileşeni: karşılıklı izinli şirketlerin araçları) hiçbir araca
sığmayan rotaların koltuk toplamı; büyük yükten küçüğe en iyi sığdırma ile hesaplanır. Varsayılan
senaryoda (izin listeleri boş) her şirket ayrı havuzdur ve araçlar yalnız kapasiteyle ayrıştığı
için bu hesap kesindir; kısmi (geçişsiz) izin yapılarında yaklaşıktır, son söz assign_vehicles'ındır.
"""
from __future__ import annotations

import bisect
import random
import time
from collections import Counter
from typing import Iterable, Sequence

from servisnet.routing.evaluate import EPS, Evaluator, VisitSpec

INF = float("inf")
NO = -1  # rota başı (önceki yok) / rota sonu (M) yer tutucusu
EJECT_TRIES = 60  # çıkarma zincirinde parça başına denenen en fazla (B, x, konum) adayı


class RoutingModel:
    """Parça düzeyinde ön hesaplar: düğüm, koltuk, şirket, tip seçenekleri, filo havuzları."""

    def __init__(self, ev: Evaluator, chunks: Sequence[VisitSpec]):
        self.ev = ev
        self.chunks: list[VisitSpec] = list(chunks)
        self.node = [ev.gnode[g] for g, _ in self.chunks]
        self.seats = [s for _, s in self.chunks]
        self.comp = [ev.groups[g].company_id for g, _ in self.chunks]
        self.D = ev.D
        self.dM = [ev.D[k][ev.dest] for k in self.node]

        cids = [c.company_id for c in ev.inp.companies]
        parent = {c: c for c in cids}

        def find(x: str) -> str:
            while parent[x] != x:
                x = parent[x]
            return x

        for k, a in enumerate(cids):
            for b in cids[k + 1 :]:
                if ev.compat(a, b):
                    ra, rb = find(a), find(b)
                    if ra != rb:
                        parent[rb] = ra
        self.pool_of = {c: find(c) for c in cids}
        self.pool_caps: dict[str, list[int]] = {}  # artan sıralı etkin kapasiteler
        for v in ev.inp.fleet:
            self.pool_caps.setdefault(self.pool_of[v.company_id], []).append(ev.cap[v.type_id])
        for caps in self.pool_caps.values():
            caps.sort()
        self._opts: dict[frozenset, list[tuple[int, float, float]]] = {}
        self._ok: dict[frozenset, bool] = {}
        self._qmax: dict[frozenset, int] = {}

    # ------------------------------------------------------------ şirket kümesi -> araç tipleri
    def opts(self, S: frozenset) -> list[tuple[int, float, float]]:
        """S'deki her şirkete hizmet verebilen araçların tipleri: (etkin kapasite, sabit, var_rate)."""
        o = self._opts.get(S)
        if o is None:
            ev = self.ev
            seen: dict[str, tuple[int, float, float]] = {}
            for v in ev.inp.fleet:
                if v.type_id not in seen and all(ev.compat(v.company_id, c) for c in S):
                    t = ev.types[v.type_id]
                    seen[v.type_id] = (ev.cap[v.type_id], t.fixed_cost_tl_per_day, ev.var_rate(v.type_id))
            o = sorted(seen.values(), key=lambda x: (x[1], x[2], -x[0]))
            self._opts[S] = o
        return o

    def ok(self, S: frozenset) -> bool:
        """Şirketler karşılıklı uyumlu ve en az bir araç hepsine hizmet verebiliyor."""
        r = self._ok.get(S)
        if r is None:
            cs = sorted(S)
            r = all(self.ev.compat(a, b) for k, a in enumerate(cs) for b in cs[k + 1 :]) and bool(self.opts(S))
            self._ok[S] = r
        return r

    def qmax(self, S: frozenset) -> int:
        """Birleştirmede yük sınırı: S'ye hizmet verebilen araçların en büyük etkin kapasitesi."""
        q = self._qmax.get(S)
        if q is None:
            o = self.opts(S)
            q = max(c for c, _, _ in o) if o else 0
            self._qmax[S] = q
        return q

    def cost(self, S: frozenset, load: int, dist: float) -> float:
        best = INF
        for cap, f, r in self.opts(S):
            if cap >= load:
                c = f + r * dist
                if c < best:
                    best = c
        return best

    def saving_rate(self, S: frozenset) -> tuple[float, float]:
        """CW sıralaması için (sabit, var_rate): S'nin en ucuz (sabit maliyetli) tipi."""
        _, f, r = self.opts(S)[0]
        return f, r

    # ------------------------------------------------------------ mesafe ve uygunluk
    def edge(self, a: int, b: int) -> float:
        if a < 0:
            return 0.0
        if b < 0:
            return self.dM[a]
        na, nb = self.node[a], self.node[b]
        return 0.0 if na == nb else self.D[na][nb]

    def dist_of(self, seq: Sequence[int]) -> float:
        """eval_sequence ile aynı mesafe: ardışık bacaklar (aynı durak 0) + son -> M."""
        D, nd = self.D, self.node
        d = self.dM[seq[-1]]
        for a, b in zip(seq, seq[1:]):
            na, nb = nd[a], nd[b]
            if na != nb:
                d += D[na][nb]
        return d

    def specs(self, seq: Iterable[int]) -> list[VisitSpec]:
        return [self.chunks[c] for c in seq]

    def comps_of(self, seq: Iterable[int]) -> frozenset:
        return frozenset(self.comp[c] for c in seq)

    def feasible(self, seq: Sequence[int], S: frozenset | None = None) -> bool:
        if S is None:
            S = self.comps_of(seq)
        if not self.ok(S):
            return False
        return self.ev.eval_sequence(self.specs(seq), capacity=self.qmax(S)).feasible

    def excess(self, pool: str, loads: Iterable[int]) -> int:
        """Havuzda araca sığmayan rotaların koltuk toplamı (büyükten küçüğe en iyi sığdırma)."""
        caps = list(self.pool_caps.get(pool, ()))
        ex = 0
        for L in sorted(loads, reverse=True):
            k = bisect.bisect_left(caps, L)
            if k < len(caps):
                del caps[k]
            else:
                ex += L
        return ex


class Route:
    __slots__ = ("seq", "load", "comps", "S", "dist", "cost", "pool")

    def __init__(self, m: RoutingModel, seq: Sequence[int]):
        self.set(m, seq)

    def set(self, m: RoutingModel, seq: Sequence[int]) -> None:
        self.seq = list(seq)
        self.load = sum(m.seats[c] for c in self.seq)
        self.comps = Counter(m.comp[c] for c in self.seq)
        self.S = frozenset(self.comps)
        self.dist = m.dist_of(self.seq)
        self.cost = m.cost(self.S, self.load, self.dist)
        self.pool = m.pool_of[m.comp[self.seq[0]]]

    def S_without(self, company: str) -> frozenset:
        return self.S if self.comps[company] > 1 else self.S - {company}


class LocalSearch:
    """İlk-iyileştirme yerel arama; komşuluk taraması sırası seed ile karıştırılır (deterministik)."""

    def __init__(self, m: RoutingModel, seqs: Iterable[Sequence[int]], deadline: float, seed: int = 0):
        self.m = m
        self.rng = random.Random(seed)
        self.deadline = deadline
        self.routes = [Route(m, s) for s in seqs if s]
        self.where: dict[int, Route] = {c: r for r in self.routes for c in r.seq}
        pools = sorted({r.pool for r in self.routes})
        self.exc = {p: m.excess(p, [r.load for r in self.routes if r.pool == p]) for p in pools}
        self.moves: Counter = Counter()
        self.passes = 0
        self.timed_out = False

    # ------------------------------------------------------------ yardımcılar
    @property
    def total_cost(self) -> float:
        return sum(r.cost for r in self.routes)

    @property
    def total_excess(self) -> int:
        return sum(self.exc.values())

    def _late(self) -> bool:
        if not self.timed_out and time.perf_counter() > self.deadline:
            self.timed_out = True
        return self.timed_out

    def _try(self, changes: dict[Route, list[int]], delta_cost: float) -> bool:
        """Değişen rotalar uygunsa ve (filo açığı, amaç) kesin azalıyorsa uygula."""
        m = self.m
        for r, seq in changes.items():
            if seq and not m.feasible(seq):
                return False
        pool = next(iter(changes)).pool
        old_ex = self.exc[pool]
        new_loads = {r: sum(m.seats[c] for c in seq) for r, seq in changes.items()}
        if all(new_loads[r] == r.load for r in changes):
            new_ex = old_ex
        else:
            new_ex = m.excess(pool, [new_loads.get(r, r.load) for r in self.routes if r.pool == pool and new_loads.get(r, r.load) > 0])
        if new_ex > old_ex or (new_ex == old_ex and delta_cost >= -EPS):
            return False
        for r, seq in changes.items():
            if seq:
                r.set(m, seq)
                for c in seq:
                    self.where[c] = r
            else:
                self.routes.remove(r)
        self.exc[pool] = new_ex
        return True

    # ------------------------------------------------------------ komşuluklar
    def pass_two_opt(self) -> bool:
        """Rota içi 2-opt: bir parçanın ters çevrilmesi (rota sonu her zaman M)."""
        m = self.m
        improved = False
        for r in list(self.routes):
            while not self._late():
                seq, n = r.seq, len(r.seq)
                if n < 2:
                    break
                cands = []
                for i in range(n - 1):
                    for j in range(i + 1, n):
                        new = seq[:i] + seq[i : j + 1][::-1] + seq[j + 1 :]
                        d = m.dist_of(new)
                        if d < r.dist - EPS:
                            cands.append((d, i, j, new))
                cands.sort(key=lambda x: (x[0], x[1], x[2]))
                done = False
                for d, _, _, new in cands:
                    dc = m.cost(r.S, r.load, d) - r.cost
                    if dc < -EPS and self._try({r: new}, dc):
                        self.moves["2-opt"] += 1
                        improved = done = True
                        break
                if not done:
                    break
        return improved

    def pass_relocate(self) -> bool:
        """Bir parçayı başka rotanın (ya da aynı rotanın) her konumuna taşımayı dene."""
        m, e = self.m, self.m.edge
        improved = False
        order = list(self.where)
        self.rng.shuffle(order)
        for c in order:
            if self._late():
                break
            A = self.where[c]
            seqA = A.seq
            p = seqA.index(c)
            sc, cc = m.seats[c], m.comp[c]
            prev = seqA[p - 1] if p > 0 else NO
            nxt = seqA[p + 1] if p + 1 < len(seqA) else NO
            rest = seqA[:p] + seqA[p + 1 :]
            if rest:
                costA = m.cost(A.S_without(cc), A.load - sc, A.dist - e(prev, c) - e(c, nxt) + e(prev, nxt))
            else:
                costA = 0.0
            gain = A.cost - costA
            cands = []
            k = 0
            for B in self.routes:
                if B is A or B.pool != A.pool:
                    continue
                SB = B.S if cc in B.comps else B.S | {cc}
                LB = B.load + sc
                if not m.ok(SB) or LB > m.qmax(SB):
                    continue
                seqB = B.seq
                for q in range(len(seqB) + 1):
                    pv = seqB[q - 1] if q > 0 else NO
                    nx = seqB[q] if q < len(seqB) else NO
                    delta = m.cost(SB, LB, B.dist + e(pv, c) + e(c, nx) - e(pv, nx)) - B.cost - gain
                    if delta < -EPS:
                        cands.append((delta, k, B, q))
                        k += 1
            if rest:  # rota içi taşıma (or-opt, tek parça)
                for q in range(len(rest) + 1):
                    if q == p:
                        continue
                    delta = m.cost(A.S, A.load, m.dist_of(rest[:q] + [c] + rest[q:])) - A.cost
                    if delta < -EPS:
                        cands.append((delta, k, A, q))
                        k += 1
            cands.sort(key=lambda x: (x[0], x[1]))
            for delta, _, B, q in cands:
                if B is A:
                    ch = {A: rest[:q] + [c] + rest[q:]}
                else:
                    ch = {A: rest, B: B.seq[:q] + [c] + B.seq[q:]}
                if self._try(ch, delta):
                    self.moves["relocate"] += 1
                    improved = True
                    break
        return improved

    def pass_swap(self) -> bool:
        """İki farklı rotadaki iki parçayı yer değiştir."""
        m, e = self.m, self.m.edge
        improved = False
        order = list(self.where)
        self.rng.shuffle(order)
        for u in order:
            if self._late():
                break
            A = self.where[u]
            sa = A.seq
            p = sa.index(u)
            pa = sa[p - 1] if p > 0 else NO
            na = sa[p + 1] if p + 1 < len(sa) else NO
            su, cu, nu = m.seats[u], m.comp[u], m.node[u]
            base_a = e(pa, u) + e(u, na)
            cands = []
            k = 0
            for B in self.routes:
                if B is A or B.pool != A.pool:
                    continue
                sb = B.seq
                for q, v in enumerate(sb):
                    sv, cv = m.seats[v], m.comp[v]
                    if cv == cu and sv == su and m.node[v] == nu:
                        continue  # maliyetçe eşdeğer
                    if cu == cv:
                        SA, SB = A.S, B.S
                    else:
                        SA = A.S_without(cu) | {cv}
                        SB = B.S_without(cv) | {cu}
                        if not (m.ok(SA) and m.ok(SB)):
                            continue
                    LA, LB = A.load - su + sv, B.load - sv + su
                    if LA > m.qmax(SA) or LB > m.qmax(SB):
                        continue
                    pb = sb[q - 1] if q > 0 else NO
                    nb = sb[q + 1] if q + 1 < len(sb) else NO
                    dA = A.dist + e(pa, v) + e(v, na) - base_a
                    dB = B.dist + e(pb, u) + e(u, nb) - e(pb, v) - e(v, nb)
                    delta = m.cost(SA, LA, dA) + m.cost(SB, LB, dB) - A.cost - B.cost
                    if delta < -EPS:
                        cands.append((delta, k, B, q))
                        k += 1
            cands.sort(key=lambda x: (x[0], x[1]))
            for delta, _, B, q in cands:
                v = B.seq[q]
                ch = {A: sa[:p] + [v] + sa[p + 1 :], B: B.seq[:q] + [u] + B.seq[q + 1 :]}
                if self._try(ch, delta):
                    self.moves["swap"] += 1
                    improved = True
                    break
        return improved

    def pass_two_opt_star(self) -> bool:
        """Rotalar arası 2-opt* (kuyruk değişimi): A[:i] + B[j:] ve B[:j] + A[i:]; iki rota da M'de
        bittiği için açık rotada doğal hamle. Baş kısım boş kalırsa bir rota kapanır."""
        m, e = self.m, self.m.edge
        improved = False
        order = list(self.routes)
        self.rng.shuffle(order)
        for A in order:
            if self._late():
                break
            if not any(A is r for r in self.routes):
                continue
            pA, lA = self._prefix(A)
            cands = []
            k = 0
            for B in self.routes:
                if B is A or B.pool != A.pool:
                    continue
                pB, lB = self._prefix(B)
                sa, sb = A.seq, B.seq
                na, nb = len(sa), len(sb)
                single = len(A.S) == 1 and A.S == B.S
                for i in range(na + 1):
                    for j in range(nb + 1):
                        if (i == 0 and j == 0) or (i == na and j == nb):
                            continue
                        # A' = sa[:i] + sb[j:],  B' = sb[:j] + sa[i:]
                        LA = lA[i] + B.load - lB[j]
                        LB = lB[j] + A.load - lA[i]
                        if single:
                            SA = SB = A.S
                        else:
                            SA = m.comps_of(sa[:i] + sb[j:])
                            SB = m.comps_of(sb[:j] + sa[i:])
                            if (SA and not m.ok(SA)) or (SB and not m.ok(SB)):
                                continue
                        if (SA and LA > m.qmax(SA)) or (SB and LB > m.qmax(SB)):
                            continue
                        dA = self._joined(pA, sa, i, pB, sb, j, e)
                        dB = self._joined(pB, sb, j, pA, sa, i, e)
                        cA = m.cost(SA, LA, dA) if LA or i or j < nb else 0.0
                        cB = m.cost(SB, LB, dB) if LB or j or i < na else 0.0
                        delta = cA + cB - A.cost - B.cost
                        if delta < -EPS:
                            cands.append((delta, k, B, i, j))
                            k += 1
            cands.sort(key=lambda x: (x[0], x[1]))
            for delta, _, B, i, j in cands:
                ch = {A: A.seq[:i] + B.seq[j:], B: B.seq[:j] + A.seq[i:]}
                if self._try(ch, delta):
                    self.moves["2-opt*"] += 1
                    improved = True
                    break
        return improved

    def _prefix(self, r: Route) -> tuple[list[float], list[int]]:
        """pre[k] = r.seq[0..k-1] boyunca mesafe (k>=1), load[k] = ilk k parçanın yükü."""
        e = self.m.edge
        pre, load = [0.0], [0]
        for k, c in enumerate(r.seq):
            pre.append(pre[-1] + (e(r.seq[k - 1], c) if k else 0.0))
            load.append(load[-1] + self.m.seats[c])
        return pre, load

    @staticmethod
    def _joined(pX, sx, i, pY, sy, j, e) -> float:
        """sx[:i] + sy[j:] dizisinin mesafesi (sy[j:] kısmının M'ye kadar mesafesi önekten)."""
        if i == 0:
            if j >= len(sy):
                return 0.0
            return (pY[len(sy)] - pY[j + 1]) + e(sy[-1], NO)
        head = pX[i]  # sx[0..i-1] içi mesafe
        if j >= len(sy):
            return head + e(sx[i - 1], NO)
        return head + e(sx[i - 1], sy[j]) + (pY[len(sy)] - pY[j + 1]) + e(sy[-1], NO)

    def pass_empty(self) -> bool:
        """Rota boşaltma: küçük yüklü rotadan başlayarak bütün parçalarını diğer rotalara dağıt."""
        improved = False
        for R in sorted(self.routes, key=lambda r: (r.load, r.cost, r.seq[0])):
            if self._late():
                break
            if any(R is r for r in self.routes) and self._empty(R):
                self.moves["empty"] += 1
                improved = True
        return improved

    def _empty(self, R: Route) -> bool:
        """R'nin parçalarını (büyük koltuktan başlayarak) diğer rotalara en ucuz uygun konuma ekle;
        doğrudan eklenemeyen parça için bir kez çıkarma zinciri dene (B'den x'i çıkar, c'yi koy,
        x'i üçüncü bir rotaya ekle). Filo açığı yoksa yalnız tam boşaltma ve amaç azalırsa kabul."""
        m = self.m
        others = [B for B in self.routes if B is not R and B.pool == R.pool]
        if not others:
            return False
        fleet_short = self.exc[R.pool] > 0  # açık varsa kısmi boşaltma da kabul edilebilir
        state: dict[Route, tuple[list[int], int, frozenset, float, float]] = {}
        added = 0.0
        left: set[int] = set()
        pos = {c: k for k, c in enumerate(R.seq)}
        for c in sorted(R.seq, key=lambda c: (-m.seats[c], pos[c])):
            if self._late():
                return False
            budget = INF if fleet_short else R.cost - EPS - added  # bundan pahalı ekleme kazanç bırakmaz
            ins = self._best_insert(c, others, state, budget)
            if ins is not None:
                B, st, dc = ins
                state[B] = st
                added += dc
                continue
            ej = self._eject_insert(c, others, state, budget)
            if ej is not None:
                for B, st in ej[0]:
                    state[B] = st
                added += ej[1]
                continue
            if not fleet_short:
                return False
            left.add(c)
        if not state:
            return False
        rest = [c for c in R.seq if c in left]
        rest_cost = m.cost(m.comps_of(rest), sum(m.seats[c] for c in rest), m.dist_of(rest)) if rest else 0.0
        changes = {B: st[0] for B, st in state.items()}
        changes[R] = rest
        return self._try(changes, added + rest_cost - R.cost)

    def _state(self, B: Route, state: dict) -> tuple[list[int], int, frozenset, float, float]:
        return state.get(B) or (B.seq, B.load, B.S, B.dist, B.cost)

    def _best_insert(self, c: int, routes: list[Route], state: dict, budget: float = INF):
        """c için en ucuz uygun ekleme (maliyet farkı < budget). Dönüş: (rota, yeni durum, fark) | None."""
        m, e = self.m, self.m.edge
        sc, cc = m.seats[c], m.comp[c]
        cands = []
        k = 0
        for B in routes:
            seq, load, S, dist, cost = self._state(B, state)
            SB = S | {cc}
            LB = load + sc
            if not m.ok(SB) or LB > m.qmax(SB):
                continue
            for q in range(len(seq) + 1):
                pv = seq[q - 1] if q > 0 else NO
                nx = seq[q] if q < len(seq) else NO
                nd = dist + e(pv, c) + e(c, nx) - e(pv, nx)
                nc = m.cost(SB, LB, nd)
                if nc - cost < budget:
                    cands.append((nc - cost, k, B, q, SB, LB, nd, nc))
                    k += 1
        cands.sort(key=lambda x: (x[0], x[1]))
        for dc, _, B, q, SB, LB, nd, nc in cands:
            seq = self._state(B, state)[0]
            new = seq[:q] + [c] + seq[q:]
            if m.feasible(new, SB):
                return B, (new, LB, SB, nd, nc), dc
        return None

    def _eject_insert(self, c: int, routes: list[Route], state: dict, budget: float):
        """c'yi B'ye x'in yerine koy (x B'den çıkar), x'i B dışındaki bir rotaya ekle."""
        m, e = self.m, self.m.edge
        sc, cc = m.seats[c], m.comp[c]
        cands = []
        k = 0
        for B in routes:
            seq, load, S, dist, cost = self._state(B, state)
            for xi, x in enumerate(seq):
                rest = seq[:xi] + seq[xi + 1 :]
                SB = m.comps_of(rest) | {cc}
                LB = load - m.seats[x] + sc
                if not m.ok(SB) or LB > m.qmax(SB):
                    continue
                pv = seq[xi - 1] if xi > 0 else NO
                nx = seq[xi + 1] if xi + 1 < len(seq) else NO
                drest = dist - e(pv, x) - e(x, nx) + e(pv, nx)
                for q in range(len(rest) + 1):
                    a = rest[q - 1] if q > 0 else NO
                    b = rest[q] if q < len(rest) else NO
                    nd = drest + e(a, c) + e(c, b) - e(a, b)
                    nc = m.cost(SB, LB, nd)
                    if nc - cost < budget:
                        cands.append((nc - cost, k, B, xi, q, SB, LB, nd, nc))
                        k += 1
        cands.sort(key=lambda t: (t[0], t[1]))
        for dc, _, B, xi, q, SB, LB, nd, nc in cands[:EJECT_TRIES]:
            seq = self._state(B, state)[0]
            x = seq[xi]
            rest = seq[:xi] + seq[xi + 1 :]
            newB = rest[:q] + [c] + rest[q:]
            if not m.feasible(newB, SB):
                continue
            ins = self._best_insert(x, [C for C in routes if C is not B], state, budget - dc)
            if ins is None:
                continue
            C, stC, dcx = ins
            return [(B, (newB, LB, SB, nd, nc)), (C, stC)], dc + dcx
        return None

    # ------------------------------------------------------------ ana döngü
    def run(self) -> list[list[int]]:
        while not self._late():
            self.passes += 1
            imp = self.pass_empty()
            imp = self.pass_two_opt() or imp
            imp = self.pass_relocate() or imp
            imp = self.pass_swap() or imp
            imp = self.pass_two_opt_star() or imp
            if not imp:
                break
        return [list(r.seq) for r in self.routes]
