"""Çalışan ekranı: yarın için rezervasyon, durak, kalkış, ETA, toplu taşıma karşılaştırması, araç konumu."""
import altair as alt
import pandas as pd
import streamlit as st

import _state as S
from servisnet.contract import fmt_min
from servisnet.demand.build_input import CEVAP_YOK, EVET, HAYIR
from servisnet.demo import demo_clock, employee_view, set_reservation
from servisnet.pipeline import current_reservations
from servisnet.sim.position import route_timeline, vehicle_position

st.set_page_config(page_title="ServisNet — Çalışan", page_icon="🧍", layout="wide")
S.dataset_picker()
ds = S.dataset()
inp, plan, validation, meta = S.ensure_plan()
rd = S.run_dir()
res = current_reservations(ds, rd)

st.title("Çalışan uygulaması")
st.caption("Telefon görünümü: `python -m servisnet mobile` → http://localhost:8600 · iki telefon yan yana: /ikili. "
           "Kesim öncesi değişiklik önceki planı onarır; yalnız etkilenen aracın yolcuları bildirim alır (K-24).")
st.caption(f"Servis günü {meta['service_date']} sabah · kesim {ds.cutoff.strftime('%d.%m %H:%M')} · "
           f"demo saati {demo_clock(ds).strftime('%d.%m %H:%M')} (SİMÜLASYON)")

eids = sorted(ds.employees.employee_id)
default = st.session_state.get("employee", eids[0])
eid = st.selectbox("Çalışan numarası (isim kullanılmaz)", eids, index=eids.index(default) if default in eids else 0)
st.session_state["employee"] = eid
v = employee_view(ds, inp, plan, res, eid)

left, right = st.columns([1, 1])
with left:
    st.subheader("Yarın servis")
    names = {EVET: "Bineceğim", HAYIR: "Binmeyeceğim", CEVAP_YOK: "Yanıt vermedim"}
    st.write(f"Şirket: **{v.company}** · varış pencereniz: **{fmt_min(v.window[0])}–{fmt_min(v.window[1])}**")
    st.write(f"Şu anki bildiriminiz: **{names[v.status]}**")
    with st.form("rez"):
        choice = st.radio("Tercihiniz", [EVET, HAYIR, CEVAP_YOK], format_func=names.get,
                          index=[EVET, HAYIR, CEVAP_YOK].index(v.status), horizontal=True)
        stops = [o[0] for o in v.origins]
        cur = v.chosen_stop if v.chosen_stop in stops else next(o[0] for o in v.origins if o[3])
        stop = st.selectbox("Bineceğiniz durak", stops, index=stops.index(cur),
                            format_func=lambda s: next(f"{o[1]} ({o[2]:.0f} dk yürüme)" for o in v.origins if o[0] == s))
        ok = st.form_submit_button("Kaydet ve planı güncelle")
    if ok:
        set_reservation(rd, res, ds, eid, choice, stop)
        S.replan(trigger=eid)
        st.rerun()

with right:
    st.subheader("Planınız")
    if v.assignment:
        a = v.assignment
        S.label("KESİN" if a["basis"] == "REZERVASYON" else "TAHMİN", v.note)
        c1, c2, c3 = st.columns(3)
        c1.metric("Durak", a["stop_label"])
        c2.metric("Alış saati", a["pickup"])
        c3.metric("Maslak'a varış (ETA)", a["eta"])
        st.write(f"Araç **{a['vehicle_id']}** · araç içi süre {a['ride_min']:.0f} dk "
                 f"(sınır 1,5 × {v.direct_min:.0f} = {1.5 * v.direct_min:.0f} dk)")
        S.label("HESAPLANAN", "ETA ve alış saati plan çıktısından; trafik sapması modellenmedi")
    else:
        st.info(v.note)

    st.subheader("Servis mi, toplu taşıma mı?")
    if v.transit_min is not None:
        walk = next((o[2] for o in v.origins if o[0] == (v.assignment or {}).get("stop_id", v.chosen_stop)), v.origins[0][2])
        servis = walk + (v.assignment["ride_min"] if v.assignment else v.direct_min)
        st.table(pd.DataFrame({"Seçenek": ["Servis (yürüme + araç içi)", "Toplu taşıma"],
                               "Süre (dk)": [round(servis), round(v.transit_min)],
                               "Kaynak": ["HESAPLANAN (plan)", "TAHMİN (kaba formül, gerçek toplu taşıma verisi değil)"]}))

if v.assignment:
    st.subheader("Aracınız nerede?")
    S.label("SİMÜLASYON", "konum plan çizelgesinden ara değerlenir; gerçek GPS değildir")
    route = next(r for r in plan.routes if r.vehicle_id == v.assignment["vehicle_id"])
    tl = route_timeline(inp, route)
    t = st.slider("Simülasyon saati", int(tl[0][0]) - 10, int(tl[-1][0]) + 5, int(tl[0][0]), format="%d dk",
                  help="dakika (servis günü 00:00'dan)")
    pos = vehicle_position(inp, route, t)
    st.write(f"Saat {fmt_min(t)} → araç **{pos['durum']}**" + (f", sonraki nokta {pos['sonraki']}" if pos["sonraki"] else ""))
    coords = {s.stop_id: (s.lat, s.lon) for s in inp.stops}
    coords[inp.destination.node_id] = (inp.destination.lat, inp.destination.lon)
    pts = pd.DataFrame([{"nokta": n, "lat": coords[n][0], "lon": coords[n][1], "saat": fmt_min(tt), "sira": k}
                        for k, (tt, n) in enumerate(tl) if coords.get(n, (None,))[0] is not None])
    if not pts.empty and pos["lat"] is not None:
        line = alt.Chart(pts).mark_line(point=True).encode(
            x=alt.X("lon:Q", scale=alt.Scale(zero=False), title="boylam"),
            y=alt.Y("lat:Q", scale=alt.Scale(zero=False), title="enlem"), order="sira:Q", tooltip=["nokta", "saat"])
        bus = alt.Chart(pd.DataFrame([{"lat": pos["lat"], "lon": pos["lon"]}])).mark_point(
            size=300, shape="triangle", color="#6b3fa0", filled=True).encode(x="lon:Q", y="lat:Q")
        st.altair_chart(line + bus, width="stretch")
