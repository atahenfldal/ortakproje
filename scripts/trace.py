"""Gereksinim → test izlenebilirlik tablosunu üretir (docs/sdd/izlenebilirlik.md).

Girdi: docs/sdd/gereksinimler.csv  (req_id; kaynak; gereksinim; dogrulama)
  dogrulama: test düğümleri ("tests/x.py::test_y") ve/veya kanıt dosyaları ("results/x.md"), "|" ile ayrılır.
Çalıştırma (repo kökünden):  .venv\\Scripts\\python scripts/trace.py
pytest'i bir kez çalıştırır (junit XML), her testin sonucunu tabloya yazar. Kaynakta adı geçen ama
bulunamayan test ya da dosya "YOK" olarak işaretlenir ve betik 1 ile çıkar.
"""
from __future__ import annotations

import csv
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
REQ = REPO / "docs" / "sdd" / "gereksinimler.csv"
OUT = REPO / "docs" / "sdd" / "izlenebilirlik.md"


def run_pytest() -> dict[str, str]:
    with tempfile.TemporaryDirectory() as td:
        xml = Path(td) / "j.xml"
        subprocess.call([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", f"--junitxml={xml}"], cwd=REPO)
        res: dict[str, str] = {}
        for tc in ET.parse(xml).getroot().iter("testcase"):
            cls = tc.get("classname", "")
            name = tc.get("name", "").split("[")[0]
            parts = cls.split(".")
            # tests.test_x  ya da  tests.test_x.TestClass
            mod = "/".join(parts[:2]) + ".py" if parts and parts[0] == "tests" else cls.replace(".", "/") + ".py"
            node = f"{mod}::{'::'.join(parts[2:] + [name]) if len(parts) > 2 else name}"
            if tc.find("failure") is not None or tc.find("error") is not None:
                st = "KALDI"
            elif tc.find("skipped") is not None:
                st = "ATLANDI"
            else:
                st = "GEÇTİ"
            prev = res.get(node)
            # parametreli testlerde en kötü sonuç
            order = {"KALDI": 0, "ATLANDI": 1, "GEÇTİ": 2}
            res[node] = st if prev is None or order[st] < order[prev] else prev
        return res


def read_requirements(path: Path = REQ) -> list[dict[str, str]]:
    """Satır: req_id;kaynak;gereksinim;dogrulama. Gereksinim metni ';' içerebilir (tırnaksız):
    ilk iki ve son alan sabit, aradakiler gereksinim metnine geri birleştirilir."""
    with path.open(encoding="utf-8", newline="") as fh:
        it = csv.reader(fh, delimiter=";")
        header = next(it)
        assert header == ["req_id", "kaynak", "gereksinim", "dogrulama"], header
        rows = []
        for f in it:
            if not f:
                continue
            if len(f) < 4:
                raise ValueError(f"{path.name}: eksik alan: {f}")
            rows.append({"req_id": f[0], "kaynak": f[1], "gereksinim": ";".join(f[2:-1]), "dogrulama": f[-1]})
        return rows


def main() -> int:
    results = run_pytest()
    rows = read_requirements()
    missing = 0
    lines = ["# Gereksinim – doğrulama izlenebilirliği", "",
             f"Üretildi: {datetime.now().astimezone().isoformat(timespec='seconds')} · komut: `python scripts/trace.py` · "
             f"kaynak: `docs/sdd/gereksinimler.csv`. Test sonucu bu komutun çalıştırdığı pytest koşusundan alınır.", "",
             "| Kimlik | Kaynak | Gereksinim | Doğrulama | Sonuç |", "|---|---|---|---|---|"]
    for r in rows:
        items = [x.strip() for x in r["dogrulama"].split("|") if x.strip()]
        cells, verdicts = [], []
        for it in items:
            if "::" in it:
                st = results.get(it, "YOK")
                cells.append(f"`{it.split('/')[-1]}`")
                verdicts.append(st)
            else:
                ok = (REPO / it).exists()
                cells.append(f"`{it}`")
                verdicts.append("DOSYA VAR" if ok else "YOK")
        if not items:
            verdicts = ["YOK"]
        missing += sum(v in ("YOK", "KALDI") for v in verdicts)
        summary = "KALDI" if "KALDI" in verdicts else ("YOK" if "YOK" in verdicts else
                  ("ATLANDI" if "ATLANDI" in verdicts else "GEÇTİ"))
        lines.append(f"| {r['req_id']} | {r['kaynak']} | {r['gereksinim']} | {'<br>'.join(cells) or '—'} | {summary} |")
    n_tests = len(results)
    n_pass = sum(v == "GEÇTİ" for v in results.values())
    lines += ["", f"pytest: {n_tests} test fonksiyonu (parametreli testin örnekleri tek sayılır, en kötü sonucu alınır), {n_pass} geçti, {sum(v == 'ATLANDI' for v in results.values())} atlandı, "
              f"{sum(v == 'KALDI' for v in results.values())} kaldı."]
    unmapped = sorted(set(results) - {i for r in rows for i in r["dogrulama"].split("|") if "::" in i})
    if unmapped:
        lines += ["", "Bir gereksinime bağlanmamış testler (yardımcı/ayrıntı testleri):", ""]
        lines += [f"- `{u}`" for u in unmapped]
    OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"yazıldı: {OUT}  eksik/kalan: {missing}")
    return 1 if missing else 0


if __name__ == "__main__":
    raise SystemExit(main())
