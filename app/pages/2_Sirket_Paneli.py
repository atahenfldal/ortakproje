"""Şirket paneli: aynı plan.json'dan doluluk, araç sayısı, maliyet, CO₂; taşıyıcı planı; senaryolar; günün simülasyonu."""
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

import _state as S
from servisnet.pipeline import REPO, current_reservations, compute_p_hat
from servisnet.report.manifest import manifest_frame
from servisnet.report.metrics import company_kpis, route_table
from servisnet.sim.realize import feedback_p_hat, simulate_day

st.set_page_config(page_title="ServisNet — Şirket paneli", page_icon="📊", layout="wide")
S.dataset_picker()
ds = S.dataset()
inp, plan, validation, meta = S.ensure_plan()

st.title("Şirket paneli")
st.caption(f"Servis günü {meta['service_date']} sabah · plan {plan.plan_id} · {plan.method} / {plan.solver_status} · "
           f"λ = {inp.params.lambda_tl_per_kg_co2} TL/kg CO₂")
S.label("HESAPLANAN", "tüm göstergeler çalışan ekranının okuduğu plan.json'dan hesaplanır")
if inp.data_label != "GOZLEM":
    S.label("SENTETİK" if inp.data_label == "SENTETIK" else "SİMÜLASYON", f"veri etiketi: {inp.data_label}")

k = company_kpis(inp, plan)
for row in k.itertuples():
    st.subheader(f"{row.sirket}")
    c = st.columns(7)
    c[0].metric("Araç", row.arac)
    c[1].metric("Planlanan yolcu", row.planlanan_yolcu)
    c[2].metric("Kesin / tahmini", f"{row.kesin_rezervasyon} / {row.tahmini_koltuk}")
    c[3].metric("Doluluk (yolcu/koltuk)", f"{row.doluluk:.0%}")
    c[4].metric("Maliyet (TL/gün)", f"{row.maliyet_tl_gun:,.0f}")
    c[5].metric("CO₂ (kg/gün)", f"{row.co2_kg_gun:,.1f}")
    c[6].metric("Karşılanamayan", row.karsilanamayan)
st.caption("Maliyet günlüktür: araç sabit bedeli (aylık ücret / 22) + km × km bedeli (K-04). "
           "Aylık filo maliyeti ayrı tabloda (senaryolar) raporlanır; ikisi toplanmaz.")
REASONS = {
    "TEK_BASINA_UYGUN_ROTA_YOK": "durak tek başına bile kurallara uyan rota bulamıyor (ör. doğrudan süre > pencerenin izin verdiği; T−90 kuralı)",
    "FILO_YETERSIZ": "şirketin araç sayısı ya da kapasitesi yetmiyor",
    "ATANMADI": "çözücü bu talebe araç atamadı",
}
if plan.unserved:
    groups = {g.group_id: g for g in inp.demand_groups}
    st.warning(f"Karşılanamayan talep: {sum(u.seats for u in plan.unserved)} koltuk. Plan bunları gizlemez; "
               "bu koltuklar maliyet karşılaştırmasında tasarruf sayılmaz.")
    st.dataframe(pd.DataFrame([{"grup": u.group_id, "şirket": groups[u.group_id].company_id, "durak": groups[u.group_id].stop_id,
                                "koltuk": u.seats, "gerekçe": u.reason, "açıklama": REASONS.get(u.reason, "")}
                               for u in plan.unserved]), width="stretch", hide_index=True)
if validation:
    if validation["ok"]:
        st.success("Bağımsız doğrulayıcı: 0 ihlal")
    else:
        st.error(f"Doğrulayıcı ihlalleri: {validation['violations']}")

st.subheader("Rotalar")
rt = route_table(inp, plan)
st.dataframe(rt.style.format({"doluluk": "{:.0%}", "km": "{:.1f}", "maliyet_tl": "{:,.0f}", "co2_kg": "{:.1f}",
                              "en_buyuk_sure_orani": "{:.2f}"}), width="stretch", hide_index=True)
coords = {s.stop_id: (s.lat, s.lon) for s in inp.stops}
coords[inp.destination.node_id] = (inp.destination.lat, inp.destination.lon)
lines = []
for r in plan.routes:
    seq = []
    for v in r.visits:
        if not seq or seq[-1] != v.stop_id:
            seq.append(v.stop_id)
    seq.append(inp.destination.node_id)
    for i, n in enumerate(seq):
        if coords.get(n, (None,))[0] is not None:
            lines.append({"arac": r.vehicle_id, "nokta": n, "sira": i, "lat": coords[n][0], "lon": coords[n][1]})
if lines:
    df = pd.DataFrame(lines)
    ch = alt.Chart(df).mark_line(point=True).encode(
        x=alt.X("lon:Q", scale=alt.Scale(zero=False), title="boylam"),
        y=alt.Y("lat:Q", scale=alt.Scale(zero=False), title="enlem"),
        color=alt.Color("arac:N", legend=None), order="sira:Q", tooltip=["arac", "nokta"])
    st.altair_chart(ch.properties(height=420), width="stretch")
    st.caption("Koordinatlar sentetik; harita karosu kullanılmaz (internetsiz demo). Çizgiler duraklar arası düz bağlantıdır.")

st.subheader("Servis firmasına iletilecek plan")
mf = manifest_frame(inp, plan)
st.dataframe(mf, width="stretch", hide_index=True)
st.download_button("Manifest (CSV)", mf.to_csv(index=False).encode("utf-8"), file_name=f"manifest_{meta['service_date']}.csv")
st.caption("Çalışan kimliği içermez; durak, saat ve kişi sayısı.")

st.subheader("Günü simüle et ve tahmine geri besle")
S.label("SİMÜLASYON", "kimin bindiği simüle edilir; sentetik veride gerçekleşen gün dosyasından okunur")
if st.button("Günü simüle et"):
    res = current_reservations(ds, S.run_dir())
    p_hat, _ = compute_p_hat(ds)
    out = simulate_day(ds, inp, plan, res, p_hat)
    st.session_state["outcome"] = out
if "outcome" in st.session_state:
    out = st.session_state["outcome"]
    st.dataframe(out.vehicles, width="stretch", hide_index=True)
    cnt = out.riders["durum"].value_counts().rename_axis("durum").reset_index(name="kişi")
    st.dataframe(cnt, hide_index=True)
    fb = feedback_p_hat(ds, out)
    if fb:
        nxt, before, after = fb
        ch = pd.DataFrame([{"employee_id": e, "önce": before[e], "sonra": after[e]} for e in before
                           if abs(before[e] - after[e]) > 1e-9]).sort_values("employee_id")
        st.write(f"Ertesi iş günü ({nxt}) için p̂ değişen çalışan sayısı: **{len(ch)}**")
        st.dataframe(ch.head(20), hide_index=True)
        S.label("TAHMİN", "p̂ = yanıt vermeyen çalışanın binme olasılığı; yalnız o güne kadar gerçekleşen günlerden")
    else:
        st.info("Bu veri setinde geçmiş yok (toy); geri besleme sentetik veride gösterilir.")

sc = REPO / "results" / "scenarios.md"
if sc.exists():
    st.subheader("Senaryo karşılaştırması (deney çıktısı)")
    st.markdown(sc.read_text(encoding="utf-8"))
