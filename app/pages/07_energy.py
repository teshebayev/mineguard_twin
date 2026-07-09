import os

import requests
import streamlit as st
import plotly.graph_objects as go

st.set_page_config(page_title="Энергомониторинг", layout="wide")

BACKEND_URL = os.getenv("BACKEND_URL", "http://localhost:8000")

st.title("⚡ Энергомониторинг по переделам")
st.markdown("""
Мониторинг энергопотребления горнотранспортного комплекса **по производственным переделам**
(погрузка, гружёный ход, порожний ход, разгрузка, простой), выявление **пиковых нагрузок**
и **аномалий перерасхода** по каждой машине. Данные считаются энергетическим слоем
цифрового двойника на каждом тике симуляции.
""")

STAGE_LABELS = {
    "loading": "Погрузка",
    "haul": "Гружёный ход",
    "empty": "Порожний ход",
    "unload": "Разгрузка",
    "idle": "Простой",
    "stopped": "Остановки (риск)",
}
STAGE_COLORS = {
    "loading": "#38bdf8",
    "haul": "#f59e0b",
    "empty": "#a3e635",
    "unload": "#c084fc",
    "idle": "#94a3b8",
    "stopped": "#ef4444",
}

col_r1, col_r2 = st.columns([1, 5])
with col_r1:
    if st.button("🔄 Обновить", use_container_width=True):
        st.rerun()

data = None
try:
    r = requests.get(f"{BACKEND_URL}/api/energy/summary", timeout=3)
    if r.status_code == 200:
        data = r.json()
except Exception:
    pass

if data is None:
    st.error("Бэкенд недоступен — запустите FastAPI на :8000.")
    st.stop()

if not data.get("available"):
    st.info(f"ℹ️ {data.get('reason', 'Нет данных')} — энергетический слой накапливает "
            "статистику по мере работы симуляции (страница Simulation Control).")
    st.stop()

# --- KPI row ---------------------------------------------------------------
k1, k2, k3, k4, k5 = st.columns(5)
k1.metric("Топливо всего", f"{data['total_fuel_l']:.1f} л")
k2.metric("Энергия", f"{data['energy_kwh']:.0f} кВт·ч")
k3.metric("CO₂", f"{data['co2_kg']:.0f} кг")
fpt = data.get("fuel_per_ton")
k4.metric("Удельный расход", f"{fpt:.3f} л/т" if fpt else "—",
          help="Объективный показатель энергоэффективности на единицу выпуска")
k5.metric("Доля простоя", f"{data['idle_share_pct']:.1f}%",
          delta=f"{data['idle_fuel_l']:.1f} л впустую", delta_color="inverse")

st.divider()

# --- Stage breakdown + per-truck -------------------------------------------
col_stage, col_truck = st.columns(2)

with col_stage:
    st.subheader("Расход по переделам")
    stages = [k for k in STAGE_LABELS if data["stage_fuel_l"].get(k, 0) > 0]
    fig_s = go.Figure(go.Bar(
        x=[data["stage_fuel_l"][k] for k in stages],
        y=[STAGE_LABELS[k] for k in stages],
        orientation="h",
        marker_color=[STAGE_COLORS[k] for k in stages],
        text=[f"{data['stage_fuel_l'][k]:.1f} л · {data['stage_time_min'][k]:.0f} маш-мин" for k in stages],
        textposition="auto",
    ))
    fig_s.update_layout(height=320, margin=dict(l=10, r=10, t=10, b=10),
                        xaxis_title="Топливо, л", yaxis=dict(autorange="reversed"))
    st.plotly_chart(fig_s, use_container_width=True)

with col_truck:
    st.subheader("Расход по машинам")
    anomaly_ids = {a["equipment_id"] for a in data["anomalies"]}
    trucks = sorted(data["truck_fuel_l"].keys())
    fig_t = go.Figure(go.Bar(
        x=trucks,
        y=[data["truck_fuel_l"][t] for t in trucks],
        marker_color=["#ef4444" if t in anomaly_ids else "#38bdf8" for t in trucks],
        text=[f"{data['truck_fuel_l'][t]:.1f} л" for t in trucks],
        textposition="outside",
    ))
    fleet_mean = sum(data["truck_fuel_l"].values()) / max(len(trucks), 1)
    fig_t.add_hline(y=fleet_mean, line_dash="dot", line_color="#94a3b8",
                    annotation_text="среднее по парку")
    fig_t.update_layout(height=320, margin=dict(l=10, r=10, t=30, b=10), yaxis_title="Топливо, л")
    st.plotly_chart(fig_t, use_container_width=True)

# --- Timeline with peaks -----------------------------------------------------
st.subheader("Нагрузка по времени и пиковые значения")
timeline = data["timeline"]
if timeline:
    fig_l = go.Figure()
    fig_l.add_trace(go.Scatter(
        x=[t["tick"] for t in timeline], y=[t["fuel_l"] for t in timeline],
        mode="lines", name="Расход за тик", line=dict(color="#38bdf8", width=2),
        fill="tozeroy", fillcolor="rgba(56,189,248,0.15)",
    ))
    if data["peaks"]:
        fig_l.add_trace(go.Scatter(
            x=[p["tick"] for p in data["peaks"]], y=[p["fuel_l"] for p in data["peaks"]],
            mode="markers", name="Пиковая нагрузка",
            marker=dict(color="#ef4444", size=10, symbol="triangle-up"),
        ))
    fig_l.update_layout(height=300, margin=dict(l=10, r=10, t=10, b=10),
                        xaxis_title="Тик симуляции (мин)", yaxis_title="Топливо, л/тик")
    st.plotly_chart(fig_l, use_container_width=True)
    if data["peaks"]:
        st.caption(f"🔺 Выявлено {len(data['peaks'])} пиков (> среднее + 1.5σ) — "
                   "кандидаты на сглаживание графика погрузки/диспетчеризации.")

# --- Anomalies ----------------------------------------------------------------
st.subheader("Аномалии перерасхода")
if data["anomalies"]:
    for a in data["anomalies"]:
        st.warning(f"🚛 **{a['equipment_id']}**: {a['fuel_l']:.1f} л — на "
                   f"**+{a['pct_above_mean']}%** выше среднего по парку. {a['recommendation']}")
else:
    st.success("Перерасхода не выявлено: все машины в пределах +15% от среднего по парку.")

st.caption(f"Тик симуляции: {data['tick']} · Добыто: {data['produced_tons']} т · "
           "Кейс 11: раннее выявление перерасхода и пиковых нагрузок, показатели на единицу выпуска.")
