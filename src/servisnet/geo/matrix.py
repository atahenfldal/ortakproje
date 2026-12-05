"""Yerel SENTETİK süre/mesafe matrisi (K-06) ve kaba coğrafi yardımcılar.

OSRM / yol ağı verisi yok (internetsiz demo şartı). Bu yüzden:
- yol km  = kuş uçuşu (haversine) km x 1,35 kıvrım katsayısı            VARSAYIM (K-06)
- süre dk = yol km / 22 km/sa x 60; iki uç farklı yakadaysa +15 dk       VARSAYIM (K-06)
- i == j -> 0

Yaka (Avrupa / Anadolu) ayrımı için Boğaz'ın ve Marmara kıyısının ELLE girilmiş, KABA birer
kırık çizgisi kullanılır (YAKLAŞIK; harita verisi değildir). Sentetik durakların doğru yakada ve
karada kalması için `generate.py` bu çizgileri kullanır.

Toplu taşıma süresi (`transit_estimate_min`) gerçek toplu taşıma verisi DEĞİLDİR; çalışan
ekranındaki karşılaştırma için kaba bir TAHMİNDİR. Anket ortalamaları (rapor 5.c): servisle 56 dk,
toplu taşımayla 76 dk kapıdan kapıya — yalnız karşılaştırma notu, burada kullanılmaz.
"""
from __future__ import annotations

import math
from typing import Mapping, Optional

from servisnet.contract import Matrix

SOURCE = "SENTETIK_HAVERSINE_v1 (K-06)"
CIRCUITY = 1.35               # kuş uçuşu -> yol km (VARSAYIM, K-06)
SPEED_KMH = 22.0              # sabah ortalama servis hızı (VARSAYIM, K-06)
BOSPHORUS_PENALTY_MIN = 15.0  # yaka değiştiren yolculuğa ek süre (VARSAYIM, K-06)
EARTH_RADIUS_KM = 6371.0088

AVRUPA, ANADOLU = "Avrupa", "Anadolu"

# Toplu taşıma TAHMİNİ (gerçek veri değil)
TRANSIT_LABEL = "TAHMIN (gerçek toplu taşıma verisi değil)"
TRANSIT_WAIT_MIN = 10.0        # bekleme + aktarma (VARSAYIM)
TRANSIT_SPEED_KMH = 20.0       # (VARSAYIM)
TRANSIT_BOSPHORUS_MIN = 10.0   # Boğaz geçişi ek süre (VARSAYIM)
SURVEY_DOOR_TO_DOOR_MIN = {"servis": 56, "toplu_tasima": 76}  # rapor 5.c, yalnız karşılaştırma notu

# Boğaz orta hattı (enlem, boylam) — elle girilmiş, YAKLAŞIK. Enlem bu hattın boylamından
# küçük boylam = Avrupa, büyük = Anadolu. 41,015'in güneyinde ayrım boylam 29,00 (Marmara).
_BOSPHORUS: list[tuple[float, float]] = [
    (40.700, 29.000), (41.015, 29.000), (41.030, 29.008), (41.040, 29.020), (41.047, 29.034),
    (41.060, 29.044), (41.075, 29.051), (41.090, 29.061), (41.105, 29.065), (41.115, 29.077),
    (41.130, 29.084), (41.150, 29.076), (41.170, 29.074), (41.200, 29.115), (41.400, 29.140),
]
# Marmara kıyısı (boylam, enlem) — elle girilmiş, YAKLAŞIK. Kıyı enleminin güneyi deniz sayılır.
_MARMARA_COAST: list[tuple[float, float]] = [
    (28.400, 40.980), (28.800, 40.965), (28.870, 40.975), (28.930, 40.995), (28.980, 41.006),
    (29.000, 41.012), (29.015, 41.000), (29.025, 40.982), (29.040, 40.968), (29.065, 40.962),
    (29.095, 40.951), (29.130, 40.930), (29.185, 40.885), (29.235, 40.873), (29.300, 40.820),
    (29.500, 40.780),
]


def _interp(xs_ys: list[tuple[float, float]], x: float) -> float:
    if x <= xs_ys[0][0]:
        return xs_ys[0][1]
    for (x0, y0), (x1, y1) in zip(xs_ys, xs_ys[1:]):
        if x <= x1:
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return xs_ys[-1][1]


def side_of(lat: float, lon: float) -> str:
    """Kaba yaka ayrımı: Boğaz orta hattının batısı Avrupa, doğusu Anadolu (YAKLAŞIK)."""
    return AVRUPA if lon < _interp(_BOSPHORUS, lat) else ANADOLU


def on_land_approx(lat: float, lon: float, margin_deg: float = 0.003) -> bool:
    """Marmara kıyısının kuzeyinde mi (kaba; Haliç ve küçük koylar dikkate alınmaz)."""
    return lat > _interp(_MARMARA_COAST, lon) + margin_deg


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(min(1.0, math.sqrt(a)))


def road_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    return haversine_km(lat1, lon1, lat2, lon2) * CIRCUITY


def drive_min(km: float, cross_bosphorus: bool) -> float:
    return km / SPEED_KMH * 60.0 + (BOSPHORUS_PENALTY_MIN if cross_bosphorus else 0.0)


def build_matrix(points: Mapping[str, tuple[float, float, Optional[str]]], dest_id: str,
                 *, km_decimals: int = 3, min_decimals: int = 2) -> Matrix:
    """points: düğüm -> (enlem, boylam, yaka). Yaka None ise `side_of` ile bulunur.

    Düğüm sırası: önce varış (`dest_id`), sonra `points` sırası. Değerler yuvarlanır
    (km 3, dk 2 ondalık) ki aynı girdi bayt bayt aynı dosyayı versin.
    """
    if dest_id not in points:
        raise ValueError(f"varış düğümü {dest_id} noktalarda yok")
    nodes = [dest_id] + [n for n in points if n != dest_id]
    info = []
    for n in nodes:
        lat, lon, side = points[n]
        info.append((float(lat), float(lon), side if side else side_of(lat, lon)))
    T, D = [], []
    for i, (la1, lo1, s1) in enumerate(info):
        trow, drow = [], []
        for j, (la2, lo2, s2) in enumerate(info):
            if i == j:
                trow.append(0.0)
                drow.append(0.0)
                continue
            km = road_km(la1, lo1, la2, lo2)
            drow.append(round(km, km_decimals))
            trow.append(round(drive_min(km, s1 != s2), min_decimals))
        T.append(trow)
        D.append(drow)
    return Matrix(nodes=nodes, time_min=T, dist_km=D, source=SOURCE)


def transit_estimate_min(walk_min: float, road_km: float, cross_bosphorus: bool) -> float:
    """Toplu taşıma kapıdan kapıya süre TAHMİNİ (gerçek toplu taşıma verisi değil).

    = yürüme + 10 dk bekleme/aktarma + yol km / 20 km/sa x 60 (+10 dk Boğaz geçişi).
    """
    return (float(walk_min) + TRANSIT_WAIT_MIN + float(road_km) / TRANSIT_SPEED_KMH * 60.0
            + (TRANSIT_BOSPHORUS_MIN if cross_bosphorus else 0.0))


def matrix_to_json(m: Matrix) -> str:
    """Satır başına bir matris satırı; `Matrix.model_validate_json` ile okunur."""
    import json

    def rows(mat: list[list[float]]) -> str:
        return ",\n".join("    " + json.dumps(r) for r in mat)

    return (
        "{\n"
        f'  "nodes": {json.dumps(m.nodes)},\n'
        f'  "source": {json.dumps(m.source, ensure_ascii=False)},\n'
        f'  "time_min": [\n{rows(m.time_min)}\n  ],\n'
        f'  "dist_km": [\n{rows(m.dist_km)}\n  ]\n'
        "}\n"
    )
