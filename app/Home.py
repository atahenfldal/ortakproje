"""ServisNet demo — giriş sayfası.  Çalıştır: .venv\\Scripts\\python -m streamlit run app/Home.py"""
import streamlit as st

import _state as S
from servisnet.contract import fmt_min
from servisnet.demo import demo_clock

st.set_page_config(page_title="ServisNet demo", page_icon="🚌", layout="wide")
S.dataset_picker()
ds = S.dataset()
inp, plan, validation, meta = S.ensure_plan()

st.title("ServisNet — günlük servis planı demosu")
st.caption("IND 496 Grup 6 · BM kısmı · internet bağlantısı gerektirmez")

c1, c2, c3, c4 = st.columns(4)
c1.metric("Servis günü (sabah)", meta["service_date"])
c2.metric("Rezervasyon kesimi", ds.cutoff.strftime("%d.%m %H:%M"))
c3.metric("Demo saati (SİMÜLASYON)", demo_clock(ds).strftime("%d.%m %H:%M"))
c4.metric("Veri etiketi", inp.data_label)

st.subheader("Akış")
st.markdown(
    "1. **Çalışan** yarın için *bineceğim / binmeyeceğim* der ya da yanıt vermez → `Çalışan` sayfası\n"
    "2. **Durak talebi** güncellenir: kesin rezervasyon + yanıt vermeyenler için geçmişten tahmin (çift sayım yok)\n"
    "3. **Planlayıcı** çalışır: açık rota, kapasite ⌊0,90×koltuk⌋, ilk alış ≥ T−90, araç içi süre ≤ 1,5×doğrudan süre, varış pencereleri\n"
    "4. **Doğrulayıcı** planı çözücüden bağımsız denetler\n"
    "5. Çalışan durağını, kalkışını, ETA'yı görür; **şirket paneli** aynı planın doluluk, araç, maliyet, CO₂ sonuçlarını gösterir"
)

st.subheader("Geçerli plan")
v_ok = validation["ok"] if validation else None
c1, c2, c3, c4, c5 = st.columns(5)
c1.metric("Araç", plan.totals.vehicles)
c2.metric("Planlanan koltuk", plan.totals.planned_seats, help="kesin + tahmini")
c3.metric("Çözücü / durum", f"{plan.method} / {plan.solver_status}")
c4.metric("Doğrulayıcı", "0 ihlal" if v_ok else ("İHLAL VAR" if v_ok is False else "yok"))
c5.metric("Karşılanamayan koltuk", sum(u.seats for u in plan.unserved))
st.caption(f"p̂ kaynağı: {meta['p_hat_source']} · plan oluşturma: {meta['created_at']} · çözüm süresi {meta['solve_seconds']} sn")
if validation and not validation["ok"]:
    st.error(validation["violations"])

if st.button("Planı yeniden çalıştır"):
    S.replan()
    st.rerun()

st.subheader("Etiketler")
S.label("KESİN", "çalışanın kesimden önce verdiği bildirim")
S.label("TAHMİN", "yanıt vermeyenler için geçmiş veriden hesaplanan koltuk ya da toplu taşıma süresi tahmini")
S.label("HESAPLANAN", "plan çıktısından hesaplanan değer (ETA, maliyet, CO₂)")
S.label("SİMÜLASYON", "araç konumu, demo saati ve günün gerçekleşmesi")
S.label("SENTETİK", "çalışan, durak, süre verisi sentetiktir; gerçek kişi veya adres yoktur")
