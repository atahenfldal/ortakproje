"""Komut satırı.

  python -m servisnet demo-toy                      toy3 uçtan uca (rezervasyon -> plan -> doğrulama)
  python -m servisnet generate [--seed 496]         sentetik veri (data/synthetic)
  python -m servisnet plan --data sentetik [--method cw] [--lam 0]
  python -m servisnet experiment {forecast,scenarios,lambda,milp,milp-long,milp-exact,heuristics,stability,all}
  python -m servisnet validate <input.json> <plan.json>
  python -m servisnet app                           Streamlit demo (şirket paneli + çalışan ekranı)
  python -m servisnet mobile [--data toy3]          çalışan mobil uygulaması: http://localhost:8600
"""
from __future__ import annotations

import argparse
import subprocess
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")


def _summary(r) -> None:
    from servisnet.contract import fmt_min

    p = r.plan
    print(f"veri: {r.inp.instance_id} [{r.inp.data_label}]  p̂: {r.p_hat_source}")
    print(f"yöntem: {p.method}  durum: {p.solver_status}  koşu: {r.run_dir}")
    for x in p.routes:
        stops = " -> ".join(f"{v.stop_id}({v.seats}) {fmt_min(v.pickup_min)}" for v in x.visits)
        print(f"  {x.vehicle_id}: {stops} -> M {fmt_min(x.arrival_min)} | {x.distance_km:.1f} km")
    t = p.totals
    print(f"araç {t.vehicles} | koltuk {t.planned_seats} (kesin {t.reserved_seats} + tahmini {t.forecast_seats}) | "
          f"{t.distance_km:.1f} km | maliyet {t.cost_tl:,.2f} TL/gün | CO2 {t.co2_kg:.2f} kg | amaç {t.objective_tl:,.2f} TL")
    if p.unserved:
        print("karşılanamayan:", [(u.group_id, u.seats, u.reason) for u in p.unserved])
    if r.validation is None:
        print("doğrulayıcı: YOK")
    else:
        print("doğrulayıcı:", "0 ihlal" if r.validation["ok"] else r.validation["violations"])


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="servisnet")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("demo-toy")
    g = sub.add_parser("generate")
    g.add_argument("--seed", type=int, default=496)
    g.add_argument("--out", default="data/synthetic")
    pl = sub.add_parser("plan")
    pl.add_argument("--data", default="sentetik")
    pl.add_argument("--method", default="auto")
    pl.add_argument("--lam", type=float, default=None)
    pl.add_argument("--time-limit", type=float, default=60.0)
    ex = sub.add_parser("experiment")
    ex.add_argument("name", choices=["forecast", "scenarios", "lambda", "milp", "milp-long", "milp-exact", "heuristics", "stability", "all"])
    ex.add_argument("--days", type=int, default=10)
    ex.add_argument("--method", default="cw", help="yalnız scenarios: cw (varsayılan) ya da tabu; tabu çıktısı scenarios_tabu.md")
    ex.add_argument("--time-limit", type=float, default=None, help="milp-long: çözücü başına süre sınırı sn (varsayılan 600); milp-exact: örnek başına (varsayılan 900); stability: CW süre sınırı (varsayılan 20)")
    ex.add_argument("--workers", type=int, default=None, help="milp-long (varsayılan 7) ve milp-exact (varsayılan 2, bellek): paralel süreç")
    v = sub.add_parser("validate")
    v.add_argument("input")
    v.add_argument("plan")
    sub.add_parser("app")
    mo = sub.add_parser("mobile", help="çalışan mobil uygulaması (telefon görünümlü web istemcisi + yerel API)")
    mo.add_argument("--data", default="toy3", choices=["toy3", "sentetik"])
    mo.add_argument("--host", default="localhost", help="telefondan açmak için 0.0.0.0 (aynı ağdaki herkes erişir)")
    mo.add_argument("--port", type=int, default=8600)
    mo.add_argument("--time-limit", type=float, default=60.0, help="ilk plan (ve --fresh) için çözücü süresi (sn)")
    mo.add_argument("--fresh", action="store_true", help="demo provası: rezervasyonları veri klasöründen sıfırla, bildirimleri sil")
    mo.add_argument("--runs", default=None, help="koşu klasörü kökü (varsayılan runs/; Streamlit ile aynı)")
    a = ap.parse_args(argv)

    if a.cmd == "demo-toy":
        from servisnet.pipeline import run_day

        r = run_day("toy3")
        _summary(r)
        return 0 if (r.validation and r.validation["ok"]) else 1
    if a.cmd == "generate":
        from servisnet.data.generate import generate

        generate(a.out, seed=a.seed)
        print("yazıldı:", a.out)
        return 0
    if a.cmd == "plan":
        from servisnet.pipeline import run_day

        r = run_day(a.data, method=a.method, lambda_tl_per_kg=a.lam, time_limit_s=a.time_limit)
        _summary(r)
        return 0 if (r.validation and r.validation["ok"]) else 1
    if a.cmd == "experiment":
        from servisnet.scenarios import run as R

        R.main(a.name, days=a.days, method=a.method, time_limit_s=a.time_limit, workers=a.workers)
        return 0
    if a.cmd == "validate":
        from servisnet.contract import load_input, load_plan
        from servisnet.validate.checker import validate_plan

        rep = validate_plan(load_input(a.input), load_plan(a.plan))
        print("0 ihlal" if rep.ok else "\n".join(f"{x.code} {x.vehicle_id or ''} {x.group_id or ''} {x.message}" for x in rep.violations))
        return 0 if rep.ok else 1
    if a.cmd == "mobile":
        from servisnet.mobile.server import serve

        from pathlib import Path

        return serve(a.data, host=a.host, port=a.port, time_limit_s=a.time_limit, fresh=a.fresh,
                     runs_root=Path(a.runs) if a.runs else None)
    if a.cmd == "app":
        from servisnet.pipeline import REPO

        # internetsiz demo: kullanım istatistiği kapalı; yalnız localhost (dış IP tespiti de yapılmaz). Ayrıca .streamlit/config.toml
        return subprocess.call([sys.executable, "-m", "streamlit", "run", str(REPO / "app" / "Home.py"),
                                "--browser.gatherUsageStats", "false", "--server.address", "localhost"], cwd=REPO)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
