"""Streamlit sayfalarının ortak durumu (veri seçimi, koşu klasörü, plan yükleme)."""
from __future__ import annotations

import streamlit as st

from servisnet.dataset import load_dataset
from servisnet.pipeline import current_reservations, dataset_dir, load_run, run_day, run_dir_for

DATASET_NAMES = {"toy3": "toy3 — elle kontrol edilebilir 3 duraklı örnek (TOY)",
                 "sentetik": "sentetik — Ş1 350 + Ş2 520 çalışan (SENTETİK)"}


def selected() -> str:
    return st.session_state.setdefault("dataset", "toy3")


def dataset_picker() -> str:
    keys = list(DATASET_NAMES)
    cur = selected()
    choice = st.sidebar.selectbox("Veri", keys, index=keys.index(cur), format_func=DATASET_NAMES.get)
    st.session_state["dataset"] = choice
    return choice


@st.cache_resource(show_spinner=False)
def _ds(name: str):
    return load_dataset(dataset_dir(name))


def dataset():
    return _ds(selected())


def run_dir():
    return run_dir_for(dataset())


def ensure_plan():
    rd = run_dir()
    if not (rd / "plan.json").exists():
        with st.spinner("Plan hesaplanıyor…"):
            run_day(selected())
    return load_run(rd)


def replan(trigger: str | None = None):
    """trigger (çalışan numarası) verilirse kesim öncesi değişikliktir: önceki plan onarılır ve planı değişen
    çalışanlara bildirim yazılır (K-24, mobil uygulamayla aynı yol). Verilmezse tam yeniden çözüm."""
    ds = dataset()
    rd = run_dir()
    with st.spinner("Planlayıcı çalışıyor…"):
        if trigger:
            return run_day(selected(), method="repair", reservations=current_reservations(ds, rd), notify_triggers=[trigger])
        return run_day(selected(), reservations=current_reservations(ds, rd))


def label(kind: str, text: str):
    colors = {"KESİN": "#1f6f43", "TAHMİN": "#8a5a00", "SİMÜLASYON": "#6b3fa0", "HESAPLANAN": "#1d4e89", "SENTETİK": "#555"}
    c = colors.get(kind, "#555")
    st.markdown(f"<span style='background:{c};color:white;padding:2px 8px;border-radius:6px;font-size:0.8em'>{kind}</span> {text}",
                unsafe_allow_html=True)
