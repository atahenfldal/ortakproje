"""Günlük akış (rapor 6.7): talep toplama -> tahmin -> rota -> doğrulama -> iletim/bildirim -> rapor.

Bir koşu klasörü (runs/<veri>/<servis günü>/) çalışan ekranının ve şirket panelinin okuduğu
TEK plan çıktısını tutar:
  reservations.csv   demo sırasında güncellenen rezervasyonlar (kaynak: veri klasörü)
  planning_input.json, plan.json, validation.json, manifest.csv, meta.json
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Optional

import pandas as pd

from servisnet.contract import PlanningInput, PlanOutput, load_input, load_plan, save_json
from servisnet.dataset import Dataset, load_dataset, planning_input_from_dataset
from servisnet.routing.solve import solve

REPO = Path(__file__).resolve().parents[2]
DATASETS = {"toy3": REPO / "examples" / "toy3", "sentetik": REPO / "data" / "synthetic"}


@dataclass
class RunResult:
    run_dir: Path
    inp: PlanningInput
    plan: PlanOutput
    validation: Optional[dict]
    p_hat_source: str


def dataset_dir(name_or_path: str | Path) -> Path:
    p = DATASETS.get(str(name_or_path), Path(name_or_path))
    if str(name_or_path) == "sentetik" and not (p / "config.json").exists():
        from servisnet.data.generate import generate  # yerel üretim, internet gerekmez

        generate(p, seed=496)
    return p


def run_dir_for(ds: Dataset, root: Path | None = None) -> Path:
    root = root or (REPO / "runs")
    return root / ds.root.name / ds.service_date.isoformat()


def current_reservations(ds: Dataset, run_dir: Path) -> pd.DataFrame:
    p = run_dir / "reservations.csv"
    if p.exists():
        return pd.read_csv(p, dtype=str, keep_default_na=False)
    return ds.reservations.copy()


def compute_p_hat(ds: Dataset) -> tuple[dict[str, float], str]:
    """Cevap vermeyenler için p̂ (K-08). Veri klasöründe hazır p_hat varsa onu kullanır."""
    if ds.p_hat is not None:
        return ds.p_hat, "p_hat.csv (veri klasörü)"
    if ds.history is None:
        raise ValueError("ne p_hat.csv ne history.csv var")
    from servisnet.forecast.baseline import p_hat_m0

    return p_hat_m0(ds.history, ds.service_date, ds.employees), "M0 geçmiş ortalaması (yalnız D'den önceki günler)"


def run_day(
    data: str | Path,
    *,
    method: str = "auto",
    time_limit_s: float = 60.0,
    runs_root: Path | None = None,
    reservations: Optional[pd.DataFrame] = None,
    lambda_tl_per_kg: Optional[float] = None,
    notify_triggers: Optional[list[str]] = None,
) -> RunResult:
    """method="repair": önceki plan.json korunarak yalnız değişen gruplar güncellenir (K-24; kesim öncesi
    rezervasyon değişikliği). Önceki plan yoksa "auto". Tam çözüm (auto/cw/...) kesimdeki koşudur.
    notify_triggers verilirse (boş liste de olur) önceki plan.json ile fark bildirimleri yazılır
    (servisnet.notify); listedeki çalışanlar değişikliği kendisi yapanlardır. None: bildirim yazılmaz."""
    ds = load_dataset(dataset_dir(data))
    rd = run_dir_for(ds, runs_root)
    rd.mkdir(parents=True, exist_ok=True)
    has_prev = (rd / "plan.json").exists()
    old_plan = load_plan(rd / "plan.json") if (has_prev and (notify_triggers is not None or method == "repair")) else None
    res = reservations if reservations is not None else current_reservations(ds, rd)
    p_hat, src = compute_p_hat(ds)
    inp = planning_input_from_dataset(ds, reservations=res, p_hat=p_hat)
    if lambda_tl_per_kg is not None:
        inp = inp.model_copy(update={"params": inp.params.model_copy(update={"lambda_tl_per_kg_co2": lambda_tl_per_kg})})
    t0 = time.perf_counter()
    if method == "repair" and old_plan is not None:  # kesim öncesi değişiklik: önceki planı onar (K-24)
        from servisnet.routing.repair import repair_plan

        plan = repair_plan(inp, old_plan)
    else:
        plan = solve(inp, "auto" if method == "repair" else method, time_limit_s=time_limit_s)
    solve_s = time.perf_counter() - t0
    validation = None
    try:
        from servisnet.validate.checker import validate_plan
    except ImportError:  # doğrulayıcı henüz yoksa
        validate_plan = None
    if validate_plan is not None:
        validation = validate_plan(inp, plan).model_dump(mode="json")
    from servisnet.report.manifest import manifest_frame

    res.to_csv(rd / "reservations.csv", index=False)
    save_json(inp, rd / "planning_input.json")
    save_json(plan, rd / "plan.json")
    (rd / "validation.json").write_text(json.dumps(validation, ensure_ascii=False, indent=2), encoding="utf-8")
    manifest_frame(inp, plan).to_csv(rd / "manifest.csv", index=False, encoding="utf-8")
    meta = {
        "dataset": str(ds.root),
        "data_label": inp.data_label,
        "service_date": ds.service_date.isoformat(),
        "knowledge_cutoff": ds.cutoff.isoformat(),
        "p_hat_source": src,
        "method": plan.method,
        "solver_status": plan.solver_status,
        "solve_seconds": round(solve_s, 3),
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    (rd / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    if notify_triggers is not None:
        from servisnet import notify

        labels = {s.stop_id: s.label for s in ds.stops}
        notify.append(rd, notify.plan_changes(old_plan, plan, labels, notify_triggers, meta["created_at"]))
    return RunResult(rd, inp, plan, validation, src)


def load_run(run_dir: Path) -> tuple[PlanningInput, PlanOutput, Optional[dict], dict]:
    inp = load_input(run_dir / "planning_input.json")
    plan = load_plan(run_dir / "plan.json")
    v = json.loads((run_dir / "validation.json").read_text(encoding="utf-8"))
    meta = json.loads((run_dir / "meta.json").read_text(encoding="utf-8"))
    return inp, plan, v, meta
