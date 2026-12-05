"""Streamlit ekranları başsız (AppTest) çalışır ve aynı planı gösterir (toy3)."""
import os
import shutil
from pathlib import Path

import pytest

pytest.importorskip("servisnet.validate.checker")
from streamlit.testing.v1 import AppTest  # noqa: E402

from servisnet.pipeline import REPO  # noqa: E402

APP = REPO / "app"


@pytest.fixture(autouse=True)
def _clean_toy_run():
    rd = REPO / "runs" / "toy3"
    backup = None
    if rd.exists():
        backup = rd.with_name("toy3.bak_test")
        shutil.rmtree(backup, ignore_errors=True)
        rd.rename(backup)
    yield
    shutil.rmtree(rd, ignore_errors=True)
    if backup is not None:
        backup.rename(rd)


def _app(page: str) -> AppTest:
    at = AppTest.from_file(str(APP / page), default_timeout=60)
    at.session_state["dataset"] = "toy3"
    return at


def test_home_shows_plan():
    at = _app("Home.py").run()
    assert not at.exception
    vals = {m.label: m.value for m in at.metric}
    assert vals["Araç"] == "2" and vals["Doğrulayıcı"] == "0 ihlal"


def test_employee_page_and_change():
    at = _app("pages/1_Calisan.py")
    at.session_state["employee"] = "E1-006"
    at.run()
    assert not at.exception
    vals = {m.label: m.value for m in at.metric}
    assert vals["Alış saati"] == "08:10" and vals["Maslak'a varış (ETA)"] == "08:30"
    at.radio[0].set_value("HAYIR")
    at.button[0].click().run()
    assert not at.exception
    assert any("binmeyeceğinizi" in i.value for i in at.info)


def test_company_panel_same_numbers():
    at = _app("pages/2_Sirket_Paneli.py").run()
    assert not at.exception
    labels = [m.label for m in at.metric]
    assert labels.count("Araç") == 2
    assert any("0 ihlal" in s.value for s in at.success)
