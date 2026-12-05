"""Veri klasörü düzeni (veri tarafının çıktısı, rota tarafının girdisi).

<klasör>/
  config.json        StaticConfig + instance_id, service_date, knowledge_cutoff
  employees.csv      employee_id, company_id, flex_class, shift_start_min
  origins.csv        employee_id, stop_id, walk_min, is_default
  stops.csv          stop_id, label, lat, lon, district
  travel.csv | matrix.json   (from,to,time_min,dist_km) ya da Matrix JSON
  reservations.csv   employee_id, service_date, status, stop_id, updated_at
  p_hat.csv          (isteğe bağlı) employee_id, p_hat  -> yoksa history.csv'den tahmin
  history.csv        (sentetik) geçmiş günler; bkz. docs/VERI_SOZLUGU.md
  day_truth.csv      (sentetik) servis gününün gerçekleşenleri — yalnız simülasyon, planlamaya GİRMEZ
  employee_truth.csv (sentetik) üreticinin gizli çalışan özellikleri — planlamaya GİRMEZ
  manifest.json      (sentetik) tohum, parametre özeti, dosya hash'leri
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Optional

import pandas as pd

from servisnet.contract import Matrix, PlanningInput, Stop
from servisnet.demand.build_input import StaticConfig, build_planning_input


@dataclass
class Dataset:
    root: Path
    raw_config: dict
    config: StaticConfig
    employees: pd.DataFrame
    origins: pd.DataFrame
    stops: list[Stop]
    matrix: Matrix
    reservations: pd.DataFrame
    p_hat: Optional[dict[str, float]]
    history: Optional[pd.DataFrame]

    @property
    def service_date(self) -> date:
        return date.fromisoformat(self.raw_config["service_date"])

    @property
    def cutoff(self) -> datetime:
        return datetime.fromisoformat(self.raw_config["knowledge_cutoff"])

    @property
    def instance_id(self) -> str:
        return self.raw_config["instance_id"]


def _csv(p: Path, **kw) -> pd.DataFrame:
    return pd.read_csv(p, dtype={"employee_id": str, "stop_id": str, "company_id": str}, keep_default_na=False, **kw)


def matrix_from_travel(travel: pd.DataFrame, nodes: list[str], source: str) -> Matrix:
    idx = {n: i for i, n in enumerate(nodes)}
    n = len(nodes)
    T = [[0.0] * n for _ in range(n)]
    D = [[0.0] * n for _ in range(n)]
    have = set()
    tr = travel.rename(columns={"from": "src", "to": "dst"})
    for r in tr.itertuples():
        i, j = idx[str(r.src)], idx[str(r.dst)]
        T[i][j], D[i][j] = float(r.time_min), float(r.dist_km)
        have.add((i, j))
    missing = [(nodes[i], nodes[j]) for i in range(n) for j in range(n) if i != j and (i, j) not in have]
    if missing:
        raise ValueError(f"travel.csv eksik çiftler: {missing[:5]}")
    return Matrix(nodes=nodes, time_min=T, dist_km=D, source=source)


def load_dataset(root: str | Path) -> Dataset:
    root = Path(root)
    raw = json.loads((root / "config.json").read_text(encoding="utf-8"))
    cfg = StaticConfig.from_dict(raw)
    stops_df = _csv(root / "stops.csv")
    stops = [
        Stop(stop_id=r.stop_id, label=r.label, lat=float(r.lat) if r.lat != "" else None,
             lon=float(r.lon) if r.lon != "" else None, district=r.district or None)
        for r in stops_df.itertuples()
    ]
    if (root / "matrix.json").exists():
        matrix = Matrix.model_validate_json((root / "matrix.json").read_text(encoding="utf-8"))
    else:
        nodes = [cfg.destination.node_id] + [s.stop_id for s in stops]
        matrix = matrix_from_travel(pd.read_csv(root / "travel.csv"), nodes, "TOY_EL_YAPIMI" if cfg.data_label == "TOY" else "travel.csv")
    origins = _csv(root / "origins.csv")
    origins["is_default"] = origins["is_default"].astype(str).str.lower().isin(["true", "1"])
    res_p = root / "reservations.csv"
    reservations = _csv(res_p) if res_p.exists() else pd.DataFrame(columns=["employee_id", "service_date", "status", "stop_id", "updated_at"])
    p_hat = None
    if (root / "p_hat.csv").exists():
        ph = _csv(root / "p_hat.csv")
        p_hat = {r.employee_id: float(r.p_hat) for r in ph.itertuples()}
    history = None
    if (root / "history.csv").exists():
        history = pd.read_csv(root / "history.csv", dtype={"employee_id": str, "stop_id": str, "company_id": str},
                              keep_default_na=False)
    return Dataset(root, raw, cfg, _csv(root / "employees.csv"), origins, stops, matrix, reservations, p_hat, history)


def planning_input_from_dataset(ds: Dataset, reservations: Optional[pd.DataFrame] = None,
                                p_hat: Optional[dict[str, float]] = None, instance_id: Optional[str] = None,
                                service_date: Optional[date] = None, cutoff: Optional[datetime] = None) -> PlanningInput:
    ph = p_hat if p_hat is not None else ds.p_hat
    if ph is None:
        raise ValueError("p_hat yok: önce tahmin modülünü çalıştırın (servisnet.forecast)")
    return build_planning_input(
        instance_id=instance_id or ds.instance_id,
        service_date=service_date or ds.service_date,
        cutoff=cutoff or ds.cutoff,
        employees=ds.employees,
        origins=ds.origins,
        reservations=ds.reservations if reservations is None else reservations,
        p_hat=ph,
        stops=ds.stops,
        matrix=ds.matrix,
        config=ds.config,
    )
