"""K-11: doğrulayıcı (`servisnet.validate`) rota çözücü paketini import etmez.

(a) Kaynak taraması: validate/ altındaki her .py dosyasında routing import'u yok (regex + AST).
(b) Ayrı süreçte `import servisnet.validate.checker` ve toy planı doğrulama sonrası `servisnet.routing`
    (ya da alt modülü) sys.modules'da değil.
"""
from __future__ import annotations

import ast
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VALIDATE = ROOT / "src" / "servisnet" / "validate"

ROUTING_IMPORT = re.compile(
    r"^[ \t]*from[ \t]+[\w.]*\brouting\b"                      # from servisnet.routing... / from ..routing ...
    r"|^[ \t]*import[ \t]+[^\n#]*\brouting\b"                   # import servisnet.routing
    r"|^[ \t]*from[ \t]+[\w.]+[ \t]+import[ \t]+[^\n#]*\brouting\b"  # from servisnet import routing
    r"|(?:import_module|__import__)[ \t]*\([^)]*routing",        # dinamik import
    re.MULTILINE,
)


def _sources() -> list[Path]:
    files = sorted(VALIDATE.rglob("*.py"))
    assert files, "validate/ altında kaynak yok"
    return files


def test_regex_catches_known_forms():
    """Regex'in kendisi: bilinen import biçimlerini yakalar, düz metni yakalamaz."""
    for s in ("from servisnet.routing.solve import solve", "import servisnet.routing",
              "from servisnet import routing", "from ..routing import evaluate", "  from . import contract, routing",
              "importlib.import_module('servisnet.routing.solve')", "__import__('servisnet.routing')"):
        assert ROUTING_IMPORT.search(s), s
    for s in ("from servisnet.contract import compatible", "x = 'rota çözücü'", "# routing kullanılmaz"):
        assert not ROUTING_IMPORT.search(s), s


def test_no_routing_import_in_sources_regex():
    for f in _sources():
        m = ROUTING_IMPORT.search(f.read_text(encoding="utf-8"))
        assert m is None, f"{f.relative_to(ROOT)}: {m.group(0)!r}"


def test_no_routing_import_in_sources_ast():
    """Çok satırlı `from x import (a,\n routing)` gibi biçimler için AST taraması."""
    for f in _sources():
        tree = ast.parse(f.read_text(encoding="utf-8"), filename=str(f))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                names = [mod] + [f"{mod}.{a.name}" for a in node.names]
            else:
                continue
            for n in names:
                assert "routing" not in n.split("."), f"{f.relative_to(ROOT)}:{node.lineno}: {n}"


def test_checker_does_not_load_routing_module():
    code = (
        "import sys\n"
        "from servisnet.contract import load_input, load_plan\n"
        "import servisnet.validate.checker as c\n"
        "rep = c.validate_plan(load_input(sys.argv[1]), load_plan(sys.argv[2]))\n"
        "assert rep.ok\n"
        "bad = sorted(m for m in sys.modules if m == 'servisnet.routing' or m.startswith('servisnet.routing.'))\n"
        "print(repr(bad))\n"
    )
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    env["PYTHONPATH"] = str(ROOT / "src") + os.pathsep + env.get("PYTHONPATH", "")
    toy = ROOT / "examples" / "toy3"
    out = subprocess.run(
        [sys.executable, "-c", code, str(toy / "planning_input.json"), str(toy / "plan_expected.json")],
        capture_output=True, text=True, encoding="utf-8", cwd=ROOT, env=env, timeout=120,
    )
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip() == "[]", out.stdout
