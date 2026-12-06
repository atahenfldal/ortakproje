"""Tabu arama (rapor 6.5: "Clarke-Wright başlangıç, 2-opt ve Tabu Arama veya ALNS ile iyileştirilir"; K-12).

Başlangıç: Clarke–Wright + yerel arama + çok başlangıcın en iyi rota kümesi (routing/cw.py).
Her yinelemede komşuluktaki en iyi *tabu olmayan* hamle uygulanır, amaç kötüleşse bile; böylece
yerel aramanın takıldığı yerel optimumdan çıkılır. Komşuluk (local_search ile aynı vekil maliyet):
  - relocate: bir parçayı başka bir rotanın herhangi bir konumuna taşı
    (kaynak rota boşalırsa rota, dolayısıyla bir aracın sabit maliyeti düşer),
  - swap: farklı rotalardaki iki parçayı yer değiştir.
Tabu özelliği (parça, rota): parça c, A rotasından çıktığında `tenure` yineleme boyunca A'ya geri
dönemez. Aspirasyon: tabu hamle, bilinen en iyi (filo açığı, amaç) değerini geçiyorsa kabul edilir.
Filo açığı (local_search.RoutingModel.excess) hiçbir hamlede artamaz. Her hamleden sonra değişen
rotalarda rota içi sıra (tek parça taşıma + 2-opt) yalnız kesin mesafe azalmasıyla düzeltilir; rota içi
hamleler tabu komşuluğunda yoktur (sıfır maliyetli aynı durak yer değişimleriyle döngüye girmemek için).

Bütün uygunluk kararları yine `Evaluator.eval_sequence`'tan gelir (RoutingModel.feasible); bu modül
yalnız aday sıralaması yapar. En iyi çözüm sonda yerel aramayla (2-opt vb.) cilalanır.
İzinli hamle kalmazsa tabu listesi temizlenir. `max_no_improve` yineleme boyunca en iyi değişmezse en iyi
çözüme dönülüp tabu listesi temizlenerek yeniden başlanır (en çok `max_resets` kez; tabu süresi rastgele
olduğundan yol farklıdır). Durma: süre sınırı, `max_iter`, yeniden başlangıçların tükenmesi ya da tabu
listesi boşken uygulanabilir hamle olmaması.
Sonuç sezgiseldir; optimallik kanıtı yoktur.
"""
from __future__ import annotations

import heapq
from typing import Iterable, Sequence

from servisnet.routing.evaluate import EPS
from servisnet.routing.local_search import NO, LocalSearch, Route, RoutingModel

MAX_CANDS = 400  # yineleme başına uygunluğu denetlenen en fazla aday (en düşük maliyet farkından)


class TabuSearch(LocalSearch):
    def __init__(self, m: RoutingModel, seqs: Iterable[Sequence[int]], deadline: float, seed: int = 0,
                 max_iter: int = 5000, max_no_improve: int | None = None, max_resets: int = 5, tenure: tuple[int, int] | None = None):
        super().__init__(m, seqs, deadline, seed)
        n = len(self.where)
        self.max_iter = max_iter
        self.max_no_improve = max_no_improve if max_no_improve is not None else max(100, 4 * n)
        self.tenure = tenure if tenure is not None else (max(5, n // 10), max(10, n // 4))
        self._rid: dict[Route, int] = {}
        self.tabu: dict[tuple[int, int], int] = {}
        self.iters = 0
        self.improvements = 0
        self.aspirations = 0
        self.stop_reason = ""
        self.max_resets = max_resets
        self.resets = 0
        self.clears = 0

    # ------------------------------------------------------------ yardımcılar
    def rid(self, r: Route) -> int:
        k = self._rid.get(r)
        if k is None:
            k = self._rid[r] = len(self._rid)
        return k

    def _key(self) -> tuple[int, float]:
        return self.total_excess, self.total_cost

    def _is_tabu(self, c: int, r: Route) -> bool:
        return self.tabu.get((c, self.rid(r)), -1) > self.iters

    def _make_tabu(self, c: int, r: Route) -> None:
        self.tabu[(c, self.rid(r))] = self.iters + self.rng.randint(*self.tenure)

    def _new_excess(self, changes: dict[Route, list[int]]) -> int:
        m = self.m
        pool = next(iter(changes)).pool
        new_loads = {r: sum(m.seats[c] for c in seq) for r, seq in changes.items()}
        if all(new_loads[r] == r.load for r in changes):
            return self.exc[pool]
        return m.excess(pool, [new_loads.get(r, r.load) for r in self.routes
                               if r.pool == pool and new_loads.get(r, r.load) > 0])

    def _apply(self, changes: dict[Route, list[int]], new_ex: int) -> None:
        m = self.m
        pool = next(iter(changes)).pool
        for r, seq in changes.items():
            if seq:
                r.set(m, seq)
                for c in seq:
                    self.where[c] = r
            else:
                self.routes.remove(r)
        self.exc[pool] = new_ex

    def _restart(self, best: list[list[int]]) -> None:
        m = self.m
        self.routes = [Route(m, s) for s in best if s]
        self.where = {c: r for r in self.routes for c in r.seq}
        pools = sorted({r.pool for r in self.routes})
        self.exc = {p: m.excess(p, [r.load for r in self.routes if r.pool == p]) for p in pools}
        self.tabu.clear()
        self.resets += 1

    def _intra(self, routes: list[Route]) -> None:
        """Değişen rotalarda rota içi iyileştirme (tek parça taşıma + 2-opt), yalnız kesin azalma."""
        m = self.m
        for r in routes:
            improved = True
            while improved and not self._late():
                improved = False
                seq, n = r.seq, len(r.seq)
                best = (r.dist - EPS, None)
                for i in range(n):
                    rest = seq[:i] + seq[i + 1 :]
                    for q in range(n):
                        if q != i:
                            new = rest[:q] + [seq[i]] + rest[q:]
                            d = m.dist_of(new)
                            if d < best[0]:
                                best = (d, new)
                for i in range(n - 1):
                    for j in range(i + 1, n):
                        new = seq[:i] + seq[i : j + 1][::-1] + seq[j + 1 :]
                        d = m.dist_of(new)
                        if d < best[0]:
                            best = (d, new)
                if best[1] is not None and m.feasible(best[1]):
                    r.set(m, best[1])
                    self.moves["tabu-rota-ici"] += 1
                    improved = True

    # ------------------------------------------------------------ komşuluk
    def _candidates(self) -> list[tuple]:
        """(maliyet farkı, sıra, tür, veri) — en düşük MAX_CANDS tanesi."""
        m, e = self.m, self.m.edge
        cands: list[tuple] = []
        k = 0
        for A in self.routes:
            seqA = A.seq
            for p, c in enumerate(seqA):
                sc, cc = m.seats[c], m.comp[c]
                prev = seqA[p - 1] if p > 0 else NO
                nxt = seqA[p + 1] if p + 1 < len(seqA) else NO
                rest = seqA[:p] + seqA[p + 1 :]
                costA = (m.cost(A.S_without(cc), A.load - sc, A.dist - e(prev, c) - e(c, nxt) + e(prev, nxt))
                         if rest else 0.0)
                gain = A.cost - costA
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
                        d = m.cost(SB, LB, B.dist + e(pv, c) + e(c, nx) - e(pv, nx)) - B.cost - gain
                        cands.append((d, k, "rel", (c, A, B, q)))
                        k += 1
        routes = self.routes
        for ia, A in enumerate(routes):
            sa = A.seq
            for p, u in enumerate(sa):
                pa = sa[p - 1] if p > 0 else NO
                na = sa[p + 1] if p + 1 < len(sa) else NO
                su, cu, nu = m.seats[u], m.comp[u], m.node[u]
                base_a = e(pa, u) + e(u, na)
                for B in routes[ia + 1 :]:
                    if B.pool != A.pool:
                        continue
                    sb = B.seq
                    for q, v in enumerate(sb):
                        sv, cv = m.seats[v], m.comp[v]
                        if cv == cu and sv == su and m.node[v] == nu:
                            continue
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
                        d = m.cost(SA, LA, dA) + m.cost(SB, LB, dB) - A.cost - B.cost
                        cands.append((d, k, "swap", (u, A, p, v, B, q)))
                        k += 1
        return heapq.nsmallest(MAX_CANDS, cands, key=lambda t: (t[0], t[1]))

    def _step(self, best: tuple[int, float]) -> bool:
        """En iyi tabu olmayan (ya da aspirasyonlu) uygun hamleyi uygula. Hamle yoksa False."""
        m = self.m
        cur_ex, cur_cost = self._key()
        for d, _, kind, data in self._candidates():
            if self._late():
                return False
            if kind == "rel":
                c, A, B, q = data
                tabu = self._is_tabu(c, B)
                ch = {A: [x for x in A.seq if x != c], B: B.seq[:q] + [c] + B.seq[q:]}
            else:
                u, A, p, v, B, q = data
                tabu = self._is_tabu(u, B) or self._is_tabu(v, A)
                ch = {A: A.seq[:p] + [v] + A.seq[p + 1 :], B: B.seq[:q] + [u] + B.seq[q + 1 :]}
            if tabu and not (cur_cost + d < best[1] - EPS and cur_ex <= best[0]):
                continue
            if any(seq and not m.feasible(seq) for seq in ch.values()):
                continue
            new_ex = self._new_excess(ch)
            if new_ex > self.exc[A.pool]:
                continue
            self.aspirations += tabu
            self._apply(ch, new_ex)
            self._intra([r for r, seq in ch.items() if seq])
            if kind == "rel":
                self._make_tabu(c, A)
                self.moves["tabu-relocate"] += 1
            else:
                self._make_tabu(u, A)
                self._make_tabu(v, B)
                self.moves["tabu-swap"] += 1
            return True
        return False

    # ------------------------------------------------------------ ana döngü
    def run(self) -> list[list[int]]:
        best_key = self._key()
        best = [list(r.seq) for r in self.routes]
        since = 0
        while True:
            if self._late():
                self.stop_reason = "süre sınırı"
                break
            if self.iters >= self.max_iter:
                self.stop_reason = f"{self.max_iter} yineleme"
                break
            if since >= self.max_no_improve:
                if self.resets >= self.max_resets:
                    self.stop_reason = f"{self.max_resets} yeniden başlangıçtan sonra {self.max_no_improve} yinelemedir iyileşme yok"
                    break
                self._restart(best)  # durgunluk: en iyiye dön, tabu listesini temizle
                since = 0
                continue
            if not self._step(best_key):
                if self._late():
                    self.stop_reason = "süre sınırı"
                    break
                if self.tabu:  # izinli hamle kalmadı: tabu listesini temizleyip devam
                    self.tabu.clear()
                    self.clears += 1
                    continue
                self.stop_reason = "uygulanabilir hamle yok"
                break
            self.iters += 1
            since += 1
            k = self._key()
            if (k[0], k[1]) < (best_key[0], best_key[1] - EPS):
                best_key, best = k, [list(r.seq) for r in self.routes]
                since = 0
                self.improvements += 1
        # en iyi çözümü yerel aramayla cila (rota içi 2-opt, 2-opt* vb.)
        polish = LocalSearch(self.m, best, self.deadline, self.rng.randint(0, 10**6))
        out = polish.run()
        for kk, vv in polish.moves.items():
            self.moves["cila-" + kk] += vv
        return out
