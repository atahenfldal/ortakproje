"""İzlenebilirlik kaynağı (docs/sdd/gereksinimler.csv) tutarlı mı? pytest koşturmadan, hızlı kontrol."""
from __future__ import annotations

import importlib.util
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def _trace():
    spec = importlib.util.spec_from_file_location("servisnet_trace", REPO / "scripts" / "trace.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_requirements_parse_with_semicolons_in_text():
    rows = _trace().read_requirements()
    ids = [r["req_id"] for r in rows]
    assert ids == [f"G-{k:02d}" for k in range(1, len(rows) + 1)]
    g01 = rows[0]
    assert ";" in g01["gereksinim"]           # metindeki ';' doğrulama sütununa kaymaz
    assert g01["dogrulama"].startswith("tests/")


def test_every_trace_item_points_to_something_real():
    missing = []
    for r in _trace().read_requirements():
        for it in (x.strip() for x in r["dogrulama"].split("|") if x.strip()):
            if "::" in it:
                path, name = it.split("::", 1)
                src = REPO / path
                if not src.exists() or not re.search(rf"^def {re.escape(name)}\(", src.read_text(encoding="utf-8"), re.M):
                    missing.append((r["req_id"], it))
            elif not it.startswith("results/") and not (REPO / it).exists():  # results/ deneylerle üretilir
                missing.append((r["req_id"], it))
    assert not missing, missing
