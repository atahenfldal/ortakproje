"""SENTETİK veri üreticisi (rapor 7.3; KARARLAR K-06, K-07, K-15).

Çıktı klasörü `servisnet.dataset` düzenindedir (config.json, employees.csv, origins.csv, stops.csv,
matrix.json, history.csv, reservations.csv) ve ek olarak:
  day_truth.csv       servis gününün gerçekleşenleri (yalnız demo simülasyonu; planlamaya GİRMEZ)
  employee_truth.csv  üreticinin gizli çalışan özellikleri (p_office, bildirim tipi; planlamaya GİRMEZ)
  manifest.json       tohum, parametre özeti, kalibrasyon, dosya hash'leri

Olaylar ayrıdır (R 7.3): ofise geldi ~ Bernoulli(min(1, p x gün çarpanı)); servise bindi | geldi ~
Bernoulli(r_şirket); r_şirket analitik olarak günlük ortalama binen ≈ hedef (Ş1 184, Ş2 260) olacak
şekilde seçilir. Bildirim (kesimden önce): bindiyse EVET (0,71) / CEVAP_YOK; binmediyse bildirim tipine
göre HAYIR / CEVAP_YOK. Bütün parametreler `reference/generator_params.json` içinde etiketlidir.

Aynı tohum -> bayt bayt aynı dosyalar (rastgelelik yalnız numpy PCG64; dosyalar '\\n' satır sonuyla yazılır).

CLI: python -m servisnet.data.generate --seed 496 --out data/synthetic
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
import time
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd

from servisnet.demand.build_input import CEVAP_YOK, EVET, HAYIR
from servisnet.geo import matrix as geo

REF_DIR = Path(__file__).resolve().parent / "reference"
GENERATOR = "servisnet.data.generate"
GENERATOR_VERSION = "1"
COMPANIES = ("S1", "S2")
COMPANY_NAMES = {"S1": "Ş1", "S2": "Ş2"}
ID_PREFIX = {"S1": "E1", "S2": "E2"}
FLEX = ("sabit", "esnek30", "tam_esnek")
NOTICE_TYPES = ("her_zaman", "bazen", "hic")
WEEKDAY_TR = ("Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar")
TZ = "+03:00"

HISTORY_COLUMNS = ["date", "weekday", "employee_id", "company_id", "came_office", "boarded",
                   "origin_stop_id", "pre_notice", "notice_stop_id"]
OUTPUT_FILES = ["config.json", "employees.csv", "origins.csv", "stops.csv", "matrix.json", "history.csv",
                "reservations.csv", "day_truth.csv", "employee_truth.csv"]


# ------------------------------------------------------------------ referans

def load_reference(ref_dir: Path = REF_DIR) -> dict:
    districts = pd.read_csv(ref_dir / "districts.csv", encoding="utf-8")
    dm = pd.read_csv(ref_dir / "day_multipliers.csv", encoding="utf-8")
    params = json.loads((ref_dir / "generator_params.json").read_text(encoding="utf-8"))
    return {
        "districts": districts,
        "day_mult": {int(r.weekday): float(r.multiplier) for r in dm.itertuples()},
        "params": params,
    }


def _v(params: dict, key: str):
    return params[key]["value"]


def _norm(x) -> np.ndarray:
    a = np.asarray(x, dtype=float)
    return a / a.sum()


def business_days_before(service_date: date, n: int, holidays: set[date]) -> list[date]:
    """service_date'ten önceki son n iş günü (Pzt-Cu, tatiller hariç), artan sırada."""
    out: list[date] = []
    d = service_date - timedelta(days=1)
    while len(out) < n:
        if d.weekday() < 5 and d not in holidays:
            out.append(d)
        d -= timedelta(days=1)
    return sorted(out)


def allocate(shares: np.ndarray, total: int, min_per: int) -> list[int]:
    """Paya orantılı tamsayı dağıtım (en büyük kalan), her ilçeye en az min_per."""
    raw = shares * total
    base = np.maximum(np.floor(raw).astype(int), min_per)
    rem = total - int(base.sum())
    if rem > 0:
        frac = raw - np.floor(raw)
        order = sorted(range(len(shares)), key=lambda i: (-frac[i], i))
        for i in order[:rem]:
            base[i] += 1
    return [int(x) for x in base]


# ------------------------------------------------------------------ duraklar

def _sample_point(rng: np.random.Generator, lat0: float, lon0: float, radius_km: float, side: str) -> tuple[float, float]:
    for _ in range(10_000):
        r = radius_km * math.sqrt(rng.random())
        th = 2 * math.pi * rng.random()
        lat = lat0 + (r * math.sin(th)) / 110.574
        lon = lon0 + (r * math.cos(th)) / (111.320 * math.cos(math.radians(lat0)))
        if geo.side_of(lat, lon) == side and geo.on_land_approx(lat, lon):
            return round(lat, 6), round(lon, 6)
    raise RuntimeError(f"{lat0},{lon0} çevresinde uygun nokta bulunamadı")


def make_stops(rng: np.random.Generator, districts: pd.DataFrame, total: int, min_per: int,
               radius_km: float) -> pd.DataFrame:
    counts = allocate(_norm(districts["share"]), total, min_per)
    rows, k = [], 0
    for d, n in zip(districts.itertuples(), counts):
        for j in range(n):
            k += 1
            lat, lon = _sample_point(rng, float(d.lat), float(d.lon), radius_km, d.side)
            rows.append({"stop_id": f"D{k:03d}", "label": f"{d.district} sentetik durak {j + 1}",
                         "lat": lat, "lon": lon, "district": d.district, "side": d.side})
    return pd.DataFrame(rows)


# ------------------------------------------------------------------ çalışanlar

@dataclass
class Population:
    employee_id: np.ndarray      # str
    company_id: np.ndarray       # str
    p_office: np.ndarray         # float
    p_hayir: np.ndarray          # float, binmediği gün HAYIR bildirme olasılığı
    n_orig: np.ndarray           # int 1..3
    default_idx: np.ndarray      # int, durak indeksi
    alt_idx: np.ndarray          # int (N x 2), -1 = yok

    @property
    def n(self) -> int:
        return len(self.employee_id)


def make_employees(rng: np.random.Generator, params: dict, districts: pd.DataFrame, stops: pd.DataFrame,
                   scale: float = 1.0) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, Population]:
    dshare = _norm(districts["share"])
    dnames = list(districts["district"])
    stop_ids = stops["stop_id"].to_numpy()
    by_d = {i: np.flatnonzero(stops["district"].to_numpy() == name) for i, name in enumerate(dnames)}
    flex_p = _norm([_v(params, "flex_dist")[f] for f in FLEX])
    nt_p = _norm([_v(params, "notice_type_pct")[t] for t in NOTICE_TYPES])
    p_hayir_t = _v(params, "p_hayir_given_not_boarded")
    oc = _v(params, "origins_count_dist")
    orig_vals, orig_p = [1, 2, 3], _norm([oc["1"], oc["2"], oc["3"]])
    wmin, wmax = _v(params, "walk_min_range")
    shift_start, shift_end = _v(params, "shift_start_min"), _v(params, "shift_end_min")
    n_full = _v(params, "n_employees")

    emp_rows, org_rows, truth_rows = [], [], []
    P = {k: [] for k in ("eid", "cid", "p", "ph", "no", "def", "alt")}
    for c in COMPANIES:
        n = max(1, int(round(n_full[c] * scale)))
        pat = _v(params, f"work_pattern_{c}")
        pnames = list(pat)
        wp = rng.choice(len(pnames), size=n, p=_norm([pat[k]["share"] for k in pnames]))
        fl = rng.choice(len(FLEX), size=n, p=flex_p)
        nt = rng.choice(len(NOTICE_TYPES), size=n, p=nt_p)
        home = rng.choice(len(dnames), size=n, p=dshare)
        no = rng.choice(orig_vals, size=n, p=orig_p)
        for i in range(n):
            eid = f"{ID_PREFIX[c]}-{i + 1:03d}"
            cand = by_d[int(home[i])]
            d_idx = int(cand[rng.integers(len(cand))])
            used, alts = {int(home[i])}, []
            for _ in range(int(no[i]) - 1):
                w = dshare.copy()
                w[list(used)] = 0.0
                dd = int(rng.choice(len(dnames), p=w / w.sum()))
                used.add(dd)
                cd = by_d[dd]
                alts.append(int(cd[rng.integers(len(cd))]))
            walks = np.round(rng.uniform(wmin, wmax, size=int(no[i])), 1)
            org_rows.append({"employee_id": eid, "stop_id": stop_ids[d_idx], "walk_min": float(walks[0]), "is_default": True})
            for a, wk in zip(alts, walks[1:]):
                org_rows.append({"employee_id": eid, "stop_id": stop_ids[a], "walk_min": float(wk), "is_default": False})
            pn = pnames[int(wp[i])]
            emp_rows.append({"employee_id": eid, "company_id": c, "home_district": dnames[int(home[i])],
                             "work_pattern": pn, "flex_class": FLEX[int(fl[i])],
                             "shift_start_min": shift_start, "shift_end_min": shift_end})
            ntype = NOTICE_TYPES[int(nt[i])]
            truth_rows.append({"employee_id": eid, "company_id": c, "p_office": float(pat[pn]["p_office"]),
                               "notice_type": ntype, "n_origins": int(no[i])})
            P["eid"].append(eid)
            P["cid"].append(c)
            P["p"].append(float(pat[pn]["p_office"]))
            P["ph"].append(float(p_hayir_t[ntype]))
            P["no"].append(int(no[i]))
            P["def"].append(d_idx)
            P["alt"].append((alts + [-1, -1])[:2])
    pop = Population(np.array(P["eid"]), np.array(P["cid"]), np.array(P["p"]), np.array(P["ph"]),
                     np.array(P["no"]), np.array(P["def"]), np.array(P["alt"], dtype=int).reshape(-1, 2))
    return pd.DataFrame(emp_rows), pd.DataFrame(org_rows), pd.DataFrame(truth_rows), pop


# ------------------------------------------------------------------ günlük süreç

def calibrate_board_rate(pop: Population, days: list[date], day_mult: dict[int, float],
                         targets: dict[str, float]) -> dict[str, dict]:
    """r_c = hedef / E[günlük ofise gelen], beklenti bu takvimin hafta günleri üzerinden (analitik)."""
    out = {}
    for c in COMPANIES:
        m = pop.company_id == c
        exp_office = float(np.mean([np.minimum(1.0, pop.p_office[m] * day_mult[d.weekday()]).sum() for d in days]))
        r = targets[c] / exp_office
        if not 0.0 < r <= 1.0:
            raise ValueError(f"{c}: kalibrasyon oranı {r:.3f} (0,1] dışında")
        out[c] = {"target_boarded_per_day": targets[c], "expected_office_per_day": exp_office, "r_board": r}
    return out


def simulate_day(rng: np.random.Generator, d: date, pop: Population, r_board: np.ndarray, day_mult: dict[int, float],
                 p_default: float, p_evet: float, stop_ids: np.ndarray) -> pd.DataFrame:
    """Bir iş günü: her çalışan için sabit sayıda çekiliş (5 x N) -> history.csv satırları."""
    N = pop.n
    q = np.minimum(1.0, pop.p_office * day_mult[d.weekday()])
    came = rng.random(N) < q
    board = came & (rng.random(N) < r_board)
    u_def, u_alt, w = rng.random(N), rng.random(N), rng.random(N)
    use_default = (pop.n_orig == 1) | (u_def < p_default)
    k_alt = np.maximum(pop.n_orig - 1, 1)
    j = np.minimum((u_alt * k_alt).astype(int), k_alt - 1)
    alt = pop.alt_idx[np.arange(N), j]
    origin = np.where(use_default, pop.default_idx, alt)
    evet = board & (w < p_evet)
    hayir = ~board & (w < pop.p_hayir)
    origin_id = stop_ids[origin]
    return pd.DataFrame({
        "date": d.isoformat(),
        "weekday": d.weekday(),
        "employee_id": pop.employee_id,
        "company_id": pop.company_id,
        "came_office": came.astype(int),
        "boarded": board.astype(int),
        "origin_stop_id": np.where(came, origin_id, ""),
        "pre_notice": np.select([evet, hayir], [EVET, HAYIR], CEVAP_YOK),
        "notice_stop_id": np.where(evet, origin_id, ""),
    })[HISTORY_COLUMNS]


def reservations_for_day(rng: np.random.Generator, day: pd.DataFrame, service_date: date, params: dict) -> pd.DataFrame:
    """Kesimden önce verilmiş EVET/HAYIR bildirimleri (CEVAP_YOK = kayıt yok)."""
    rt = _v(params, "reservation_time")
    h0, m0 = map(int, rt["earliest"].split(":"))
    h1, m1 = map(int, rt["latest"].split(":"))
    lo, hi = h0 * 60 + m0, h1 * 60 + m1
    rd = service_date + timedelta(days=int(rt["day_offset"]))
    minutes = rng.integers(lo, hi + 1, size=len(day))
    r = day.assign(_m=minutes)
    r = r[r["pre_notice"].isin([EVET, HAYIR])].sort_values("employee_id", kind="stable")
    return pd.DataFrame({
        "employee_id": r["employee_id"].to_numpy(),
        "service_date": service_date.isoformat(),
        "status": r["pre_notice"].to_numpy(),
        "stop_id": r["notice_stop_id"].to_numpy(),
        "updated_at": [f"{rd.isoformat()}T{m // 60:02d}:{m % 60:02d}:00{TZ}" for m in r["_m"]],
    })


def cutoff_iso(service_date: date, params: dict) -> str:
    c = _v(params, "cutoff")
    d = service_date + timedelta(days=int(c["day_offset"]))
    return f"{d.isoformat()}T{c['time']}:00{c['utc_offset']}"


# ------------------------------------------------------------------ config

def build_config(params: dict, service_date: date, scale: float) -> dict:
    dest = _v(params, "destination")
    T = _v(params, "shift_start_min")
    wd = _v(params, "working_days_per_month")
    vts = [{"type_id": t["type_id"], "seats": t["seats"], "fixed_cost_tl_per_day": t["monthly_tl"] / wd,
            "var_cost_tl_per_km": t["var_cost_tl_per_km"], "co2_kg_per_km": t["co2_kg_per_km"], "source": t["source"]}
           for t in _v(params, "vehicle_types")]
    fleet = []
    for c, types in _v(params, "fleet").items():
        for tid, n in types.items():
            tag = "B" if tid.startswith("bus") else "V"
            for k in range(n):
                fleet.append({"vehicle_id": f"{c}-{tag}{k + 1:02d}", "type_id": tid, "company_id": c})
    notes = [
        "SENTETIK: çalışanlar, duraklar, geçmiş ve rezervasyonlar servisnet.data.generate ile üretildi; gerçek kişi ya da adres yoktur (R 7.4).",
        f"Süre/mesafe: {geo.SOURCE}: kuş uçuşu x {geo.CIRCUITY}, {geo.SPEED_KMH:g} km/sa, yaka değişiminde +{geo.BOSPHORUS_PENALTY_MIN:g} dk; OSRM verisi değil.",
        "Filo: şirket formundaki mevcut araç sayısı (R 5 tablo) üst sınır olarak verildi.",
        "Km bedeli 50,48 TL/km GEÇİCİ (K-04, EM-GİRDİ); lambda = 0 (K-05).",
        "Ş2 çalışma düzeni dağılımı ve mesai esnekliği anketten uygulandı (VARSAYIM); bkz. docs/VERI_SOZLUGU.md.",
    ]
    if scale != 1.0:
        notes.append(f"KÜÇÜLTÜLMÜŞ ÜRETİM: çalışan sayısı ölçeği = {scale:g} (test amaçlı).")
    return {
        "instance_id": f"sentetik-{service_date.isoformat()}",
        "service_date": service_date.isoformat(),
        "knowledge_cutoff": cutoff_iso(service_date, params),
        "scenario": "S1_sirket_ici",
        "data_label": "SENTETIK",
        "params": {
            "capacity_factor": 0.90, "max_ride_ratio": 1.5, "earliest_pickup_offset_min": 90, "max_walk_min": 10,
            "dwell_min_per_stop": 0, "arrival_buffer_min": 0,
            "lambda_tl_per_kg_co2": _v(params, "lambda_tl_per_kg_co2"), "forecast_rounding": "ceil_per_group",
        },
        "destination": {"node_id": dest["node_id"], "label": dest["label"], "lat": dest["lat"], "lon": dest["lon"]},
        "companies": [{"company_id": c, "name": COMPANY_NAMES[c], "shift_start_min": T, "pool_partners": []} for c in COMPANIES],
        "vehicle_types": vts,
        "fleet": fleet,
        "notes": notes,
    }


# ------------------------------------------------------------------ yazma

def _write_csv(df: pd.DataFrame, path: Path) -> None:
    df.to_csv(path, index=False, lineterminator="\n", encoding="utf-8")


def _write_text(path: Path, text: str) -> None:
    path.write_bytes(text.encode("utf-8"))


def _json(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, indent=2) + "\n"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def generate(out_dir: str | Path, seed: int = 496, n_days: int = 66, service_date: str | date = "2026-12-08",
             scale: float = 1.0, ref_dir: Path = REF_DIR) -> dict:
    """Sentetik veri klasörünü üretir; manifest sözlüğünü döndürür.

    scale: çalışan sayısı ölçeği (testler için; 1.0 = Ş1 350, Ş2 520). Duraklar ölçeklenmez.
    """
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    sd = service_date if isinstance(service_date, date) else date.fromisoformat(str(service_date))
    ref = load_reference(ref_dir)
    params, districts, day_mult = ref["params"], ref["districts"], ref["day_mult"]

    r_stops, r_emp, r_hist, r_day = (np.random.default_rng(s) for s in np.random.SeedSequence(seed).spawn(4))

    stops = make_stops(r_stops, districts, int(_v(params, "n_stops_total")), int(_v(params, "min_stops_per_district")),
                       float(_v(params, "stop_radius_km")))
    employees, origins, truth, pop = make_employees(r_emp, params, districts, stops, scale)

    holidays = {date.fromisoformat(x) for x in _v(params, "holidays")}
    days = business_days_before(sd, int(n_days), holidays)
    n_full = _v(params, "n_employees")
    targets = {c: _v(params, "board_target_per_day")[c] * int((pop.company_id == c).sum()) / n_full[c] for c in COMPANIES}
    calib = calibrate_board_rate(pop, days, day_mult, targets)
    r_board = np.array([calib[c]["r_board"] for c in pop.company_id])

    stop_ids = stops["stop_id"].to_numpy()
    p_default, p_evet = float(_v(params, "p_default_stop")), float(_v(params, "p_evet_given_boarded"))
    history = pd.concat([simulate_day(r_hist, d, pop, r_board, day_mult, p_default, p_evet, stop_ids) for d in days],
                        ignore_index=True)
    day = simulate_day(r_day, sd, pop, r_board, day_mult, p_default, p_evet, stop_ids)
    reservations = reservations_for_day(r_day, day, sd, params)
    day_truth = day[["employee_id", "came_office", "boarded", "origin_stop_id"]]

    dest = _v(params, "destination")
    points = {dest["node_id"]: (dest["lat"], dest["lon"], dest["side"])}
    points.update({r.stop_id: (r.lat, r.lon, r.side) for r in stops.itertuples()})
    mat = geo.build_matrix(points, dest["node_id"])

    config = build_config(params, sd, scale)
    _write_text(out / "config.json", _json(config))
    _write_csv(employees, out / "employees.csv")
    _write_csv(origins, out / "origins.csv")
    _write_csv(stops, out / "stops.csv")
    _write_text(out / "matrix.json", geo.matrix_to_json(mat))
    _write_csv(history, out / "history.csv")
    _write_csv(reservations, out / "reservations.csv")
    _write_csv(day_truth, out / "day_truth.csv")
    _write_csv(truth, out / "employee_truth.csv")

    manifest = {
        "generator": GENERATOR,
        "generator_version": GENERATOR_VERSION,
        "data_label": "SENTETIK",
        "seed": int(seed),
        "n_days": int(n_days),
        "scale": float(scale),
        "service_date": sd.isoformat(),
        "knowledge_cutoff": config["knowledge_cutoff"],
        "history_first_date": days[0].isoformat(),
        "history_last_date": days[-1].isoformat(),
        "excluded_holidays": sorted(h.isoformat() for h in holidays if days[0] <= h <= days[-1]),
        "n_employees": {c: int((pop.company_id == c).sum()) for c in COMPANIES},
        "n_stops": int(len(stops)),
        "calibration": {c: {k: round(v, 6) for k, v in calib[c].items()} for c in COMPANIES},
        "matrix": {"source": geo.SOURCE, "circuity": geo.CIRCUITY, "speed_kmh": geo.SPEED_KMH,
                   "bosphorus_penalty_min": geo.BOSPHORUS_PENALTY_MIN, "nodes": len(mat.nodes)},
        "params": {k: {"value": v["value"], "label": v["label"]} for k, v in params.items() if not k.startswith("_")},
        "reference_sha256": {p.name: sha256(p) for p in sorted(ref_dir.glob("*")) if p.suffix in (".csv", ".json")},
        "files_sha256": {f: sha256(out / f) for f in OUTPUT_FILES},
        "versions": {"numpy": np.__version__, "pandas": pd.__version__},
        "not": "day_truth.csv ve employee_truth.csv yalnız simülasyon/değerlendirme içindir; planlamaya girmez.",
    }
    _write_text(out / "manifest.json", _json(manifest))
    return manifest


# ------------------------------------------------------------------ kalibrasyon raporu

def calibration_tables(data_dir: str | Path) -> dict[str, pd.DataFrame]:
    root = Path(data_dir)
    h = pd.read_csv(root / "history.csv", dtype={"employee_id": str, "company_id": str}, keep_default_na=False)
    daily = (h.assign(evet=(h.pre_notice == EVET).astype(int), hayir=(h.pre_notice == HAYIR).astype(int),
                      cevap_yok=(h.pre_notice == CEVAP_YOK).astype(int),
                      cevap_yok_boarded=((h.pre_notice == CEVAP_YOK) & (h.boarded == 1)).astype(int))
             .groupby(["date", "weekday", "company_id"], as_index=False)
             [["came_office", "boarded", "evet", "hayir", "cevap_yok", "cevap_yok_boarded"]].sum())
    rows = []
    for c, g in daily.groupby("company_id"):
        for col in ("came_office", "boarded"):
            s = g[col]
            rows.append({"company_id": c, "measure": col, "mean": s.mean(), "std": s.std(ddof=1), "min": s.min(),
                         "max": s.max(), "p95": s.quantile(0.95), "max_over_mean": s.max() / s.mean(),
                         "p95_over_mean": s.quantile(0.95) / s.mean()})
    summary = pd.DataFrame(rows)
    wk = daily.groupby(["company_id", "weekday"], as_index=False)[["came_office", "boarded"]].mean()
    wk["n_days"] = daily.groupby(["company_id", "weekday"]).size().to_numpy()
    return {"daily": daily, "summary": summary, "weekday": wk, "history": h}


def _fmt(x: float, nd: int = 1) -> str:
    return f"{x:,.{nd}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def write_calibration_report(data_dir: str | Path, report_dir: str | Path) -> Path:
    root, rep = Path(data_dir), Path(report_dir)
    rep.mkdir(parents=True, exist_ok=True)
    t = calibration_tables(root)
    man = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    daily, summary, wk = t["daily"], t["summary"], t["weekday"]
    _write_csv(daily, rep / "calibration.csv")

    L = ["# Kalibrasyon raporu — SENTETİK geçmiş", "",
         f"Üretim: `python -m servisnet.data.generate --seed {man['seed']} --out {root.as_posix()}` "
         f"(n_days={man['n_days']}, ölçek={man['scale']:g}). Etiket: **SENTETİK** — gözlem değildir.",
         f"Dönem: {man['history_first_date']} – {man['history_last_date']} ({man['n_days']} iş günü; çıkarılan tatil: "
         f"{', '.join(man['excluded_holidays']) or 'yok'}). Günlük ayrıntı: `calibration.csv`.", "",
         "## 1. Günlük binen ve ofise gelen (şirket başına)", "",
         "| Şirket | Ölçü | Hedef (form soru 5) | Ortalama | Std | Min | Maks | Maks/ort. | p95/ort. |",
         "|---|---|---|---|---|---|---|---|---|"]
    for r in summary.itertuples():
        tgt = man["calibration"][r.company_id]["target_boarded_per_day"] if r.measure == "boarded" else None
        name = "servise binen" if r.measure == "boarded" else "ofise gelen"
        L.append(f"| {COMPANY_NAMES[r.company_id]} | {name} | {_fmt(tgt, 0) if tgt is not None else '—'} | {_fmt(r.mean)} | "
                 f"{_fmt(r.std)} | {int(r.min)} | {int(r.max)} | {_fmt(r.max_over_mean, 3)} | {_fmt(r.p95_over_mean, 3)} |")
    L += ["", "Kalibrasyon (analitik, R 7.3 adım 5): r = hedef / E[günlük ofise gelen]; beklenti bu takvimin hafta "
          "günleri ve üretilen çalışma düzenleri üzerinden hesaplandı.", "",
          "| Şirket | E[ofise gelen/gün] | r = P(biner \\| geldi) | Gözlenen binen/gelen |", "|---|---|---|---|"]
    for c in COMPANIES:
        cal = man["calibration"][c]
        g = daily[daily.company_id == c]
        L.append(f"| {COMPANY_NAMES[c]} | {_fmt(cal['expected_office_per_day'])} | {_fmt(cal['r_board'], 3)} | "
                 f"{_fmt(g.boarded.sum() / g.came_office.sum(), 3)} |")
    L += ["", "## 2. Hafta günü ortalamaları", "",
          "| Şirket | Gün | Gün sayısı | Gün çarpanı (K-15, VARSAYIM) | Ofise gelen ort. | Binen ort. |", "|---|---|---|---|---|---|"]
    mult = load_reference()["day_mult"]
    for r in wk.itertuples():
        L.append(f"| {COMPANY_NAMES[r.company_id]} | {WEEKDAY_TR[r.weekday]} | {r.n_days} | {_fmt(mult[r.weekday], 2)} | "
                 f"{_fmt(r.came_office)} | {_fmt(r.boarded)} |")
    L += ["", "## 3. R 6.6'daki 1,2 en yoğun gün varsayımıyla karşılaştırma", ""]
    peaks = []
    for c in COMPANIES:
        b = summary[(summary.company_id == c) & (summary.measure == "boarded")].iloc[0]
        o = summary[(summary.company_id == c) & (summary.measure == "came_office")].iloc[0]
        peaks.append(float(b.max_over_mean))
        L.append(f"- {COMPANY_NAMES[c]}: gözlenen en yoğun gün / ortalama = **{_fmt(b.max_over_mean, 3)}** (binen), "
                 f"{_fmt(o.max_over_mean, 3)} (ofise gelen); p95/ortalama = {_fmt(b.p95_over_mean, 3)} (binen).")
    rel = ("iki şirkette de 1,2'nin **altında**" if max(peaks) < 1.2 else
           "iki şirkette de 1,2'nin **üstünde**" if min(peaks) > 1.2 else "bir şirkette 1,2'nin altında, diğerinde üstünde")
    L += ["", f"Gözlenen oran (binen, {man['n_days']} gün) {rel}. "
          "R 6.6 fizibilitede 1,2'yi VARSAYIM olarak kullanır (hibritlerin Salı–Perşembe yığılması [3]). Bu sentetik "
          "veride günler arası fark yalnız `day_multipliers.csv` desenindedir (en yüksek çarpan 1,06; VARSAYIM, İBB M2 "
          "verisi [34] yok) ve çalışanlar birbirinden bağımsızdır; gözlenen oran bu iki varsayımın sonucudur, 1,2 "
          "varsayımını doğrulamaz ya da çürütmez. Gün etkisi gerçek veriyle değiştirilirse tablo yeniden üretilmelidir.", "",
          "## 4. Bildirim kovaları (kesim D−1 20:00 itibarıyla)", "",
          "| Şirket | EVET payı | HAYIR payı | CEVAP_YOK payı | CEVAP_YOK günlerinde biniş oranı |", "|---|---|---|---|---|"]
    for c in COMPANIES:
        g = daily[daily.company_id == c]
        tot = g[["evet", "hayir", "cevap_yok"]].to_numpy().sum()
        L.append(f"| {COMPANY_NAMES[c]} | {_fmt(g.evet.sum() / tot, 3)} | {_fmt(g.hayir.sum() / tot, 3)} | "
                 f"{_fmt(g.cevap_yok.sum() / tot, 3)} | {_fmt(g.cevap_yok_boarded.sum() / g.cevap_yok.sum(), 3)} |")
    # servis günü
    res = pd.read_csv(root / "reservations.csv", dtype=str, keep_default_na=False)
    dt = pd.read_csv(root / "day_truth.csv", dtype={"employee_id": str}, keep_default_na=False)
    emp = pd.read_csv(root / "employees.csv", dtype={"employee_id": str, "company_id": str}, keep_default_na=False)
    dt = dt.merge(emp[["employee_id", "company_id"]], on="employee_id")
    res = res.merge(emp[["employee_id", "company_id"]], on="employee_id")
    L += ["", f"## 5. Servis günü {man['service_date']} (planlama girdisi ve demo gerçekleşeni)", "",
          "| Şirket | EVET | HAYIR | CEVAP_YOK | Gerçekleşen ofise gelen | Gerçekleşen binen |", "|---|---|---|---|---|---|"]
    for c in COMPANIES:
        rc = res[res.company_id == c]
        n_c = int((emp.company_id == c).sum())
        ev, hy = int((rc.status == EVET).sum()), int((rc.status == HAYIR).sum())
        g = dt[dt.company_id == c]
        L.append(f"| {COMPANY_NAMES[c]} | {ev} | {hy} | {n_c - ev - hy} | {int(g.came_office.sum())} | {int(g.boarded.sum())} |")
    # matris uyarısı
    L += ["", "## 6. Durak → Maslak doğrudan süre kontrolü (K-06 matrisi)", ""]
    L += _direct_time_section(root)
    L += ["", "## 7. Çalışan özellikleri: hedef pay ve üretilen pay", ""]
    L += _traits_section(root)
    _write_text(rep / "calibration.md", "\n".join(L) + "\n")
    return rep / "calibration.md"


def _traits_section(root: Path) -> list[str]:
    ref = load_reference()
    params, dist = ref["params"], ref["districts"]
    emp = pd.read_csv(root / "employees.csv", dtype={"employee_id": str}, keep_default_na=False)
    tr = pd.read_csv(root / "employee_truth.csv", dtype={"employee_id": str}, keep_default_na=False)
    L = ["| Özellik | Değer | Hedef pay | Üretilen pay | Etiket |", "|---|---|---|---|---|"]

    def add(name: str, target: dict, observed: pd.Series, label: str) -> None:
        tot = sum(target.values())
        for k, v in target.items():
            L.append(f"| {name} | {k} | {_fmt(v / tot, 3)} | {_fmt(float(observed.get(k, 0.0)), 3)} | {label} |")

    s2 = emp[emp.company_id == "S2"]["work_pattern"].value_counts(normalize=True)
    add("Ş2 çalışma düzeni", {k: v["share"] for k, v in _v(params, "work_pattern_S2").items()}, s2, "VARSAYIM")
    add("Mesai esnekliği", _v(params, "flex_dist"), emp["flex_class"].value_counts(normalize=True), "GOZLEM")
    add("Bildirim tipi", _v(params, "notice_type_pct"), tr["notice_type"].value_counts(normalize=True), "GOZLEM")
    add("Başlangıç noktası sayısı", _v(params, "origins_count_dist"),
        tr["n_origins"].astype(str).value_counts(normalize=True), "GOZLEM")
    side_t = dist.groupby("side")["share"].sum().to_dict()
    side_o = emp["home_district"].map(dict(zip(dist.district, dist.side))).value_counts(normalize=True)
    add("Yaka (ikamet ilçesi)", side_t, side_o, "GOZLEM + VARSAYIM")
    L += ["", "Ş1'de herkes `hibrit_3gun` (p = 0,60; GOZLEM). İlçe payları: `src/servisnet/data/reference/districts.csv`."]
    return L


def _direct_time_section(root: Path) -> list[str]:
    from servisnet.contract import Matrix

    m = Matrix.model_validate_json((root / "matrix.json").read_text(encoding="utf-8"))
    cfg = json.loads((root / "config.json").read_text(encoding="utf-8"))
    off = float(cfg["params"]["earliest_pickup_offset_min"])
    idx = m.index()
    dest = idx[cfg["destination"]["node_id"]]
    stops = pd.read_csv(root / "stops.csv", dtype={"stop_id": str}, keep_default_na=False)
    stops["d_min"] = [m.time_min[idx[s]][dest] for s in stops["stop_id"]]
    org = pd.read_csv(root / "origins.csv", dtype={"employee_id": str, "stop_id": str}, keep_default_na=False)
    org = org[org["is_default"].astype(str).str.lower().isin(["true", "1"])]
    emp = pd.read_csv(root / "employees.csv", dtype={"employee_id": str}, keep_default_na=False)
    e = emp.merge(org[["employee_id", "stop_id"]], on="employee_id").merge(stops[["stop_id", "d_min"]], on="stop_id")
    # pencere sonu - en erken alış: sabit T-(T-90)=90, esnek30 120, tam_esnek 150
    from servisnet.contract import FLEX_WINDOWS

    limit = {f: off + FLEX_WINDOWS[f][1] for f in FLEX_WINDOWS}
    e["infeasible"] = e["d_min"] > e["flex_class"].map(limit)
    bins = [(-1.0, 30), (30, 60), (60, 90), (90, 120), (120, 1e9)]
    L = [f"Doğrudan süre d = durak→M matris süresi. R 6.4: alış ≥ T−{off:g} ve varış ≤ pencere sonu ⇒ grup ancak "
         f"d ≤ {limit['sabit']:g} dk (sabit), {limit['esnek30']:g} dk (esnek30), {limit['tam_esnek']:g} dk (tam_esnek) ise "
         "tek başına bile karşılanabilir.", "",
         "| d aralığı (dk) | Durak sayısı | Varsayılan durağı bu aralıkta olan çalışan |", "|---|---|---|"]
    for lo, hi in bins:
        ns = int(((stops.d_min > lo) & (stops.d_min <= hi)).sum())
        ne = int(((e.d_min > lo) & (e.d_min <= hi)).sum())
        lab = f"> {lo}" if hi > 1e8 else f"{max(lo, 0):g}–{hi}"
        L.append(f"| {lab} | {ns} | {ne} |")
    bad = e[e.infeasible]
    L += ["", f"**Uyarı:** varsayılan durağı kendi esneklik sınıfı için bu sınırı aşan çalışan sayısı: **{len(bad)}** "
          f"(Ş1 {int((bad.company_id == 'S1').sum())}, Ş2 {int((bad.company_id == 'S2').sum())}; ilçeler: "
          f"{', '.join(sorted(set(stops.set_index('stop_id').loc[bad.stop_id, 'district']))) or '—'}). "
          "Bu çalışanların grupları K-06 matrisiyle EARLY_PICKUP + WINDOW kısıtlarını birlikte sağlayamaz; rota "
          "tarafında `unserved` olarak görünmeleri beklenir. Karar koordinatörde (K-06 hızı / T−90 kuralı / durak yeri)."]
    return L


# ------------------------------------------------------------------ CLI

def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="ServisNet SENTETİK veri üreticisi (R 7.3)")
    ap.add_argument("--seed", type=int, default=496)
    ap.add_argument("--out", default="data/synthetic")
    ap.add_argument("--n-days", type=int, default=66)
    ap.add_argument("--service-date", default="2026-12-08")
    ap.add_argument("--scale", type=float, default=1.0, help="çalışan sayısı ölçeği (test için)")
    ap.add_argument("--report", default="results", help="calibration.md/.csv klasörü")
    ap.add_argument("--no-report", action="store_true")
    a = ap.parse_args(argv)
    t0 = time.perf_counter()
    man = generate(a.out, seed=a.seed, n_days=a.n_days, service_date=a.service_date, scale=a.scale)
    t_gen = time.perf_counter() - t0
    print(f"SENTETİK veri yazıldı: {a.out}  (seed={a.seed}, {man['n_days']} iş günü "
          f"{man['history_first_date']}..{man['history_last_date']}, çalışan {man['n_employees']}, durak {man['n_stops']})")
    for c in COMPANIES:
        cal = man["calibration"][c]
        print(f"  {c}: hedef binen/gün {cal['target_boarded_per_day']:.1f}, E[ofise gelen] {cal['expected_office_per_day']:.1f}, "
              f"r = {cal['r_board']:.4f}")
    if not a.no_report:
        p = write_calibration_report(a.out, a.report)
        print(f"  kalibrasyon raporu: {p}")
    print(f"  süre: üretim {t_gen:.2f} s, toplam {time.perf_counter() - t0:.2f} s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
