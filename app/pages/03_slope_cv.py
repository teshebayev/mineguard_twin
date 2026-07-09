import streamlit as st
import cv2
import os
import sys
import time
import requests
import plotly.graph_objects as go
from PIL import Image, ImageDraw

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from cv_slope.detect_slope import (
    SlopeCVMonitor, SECTION_ROUTES, route_for_section,
    reference_path, save_reference,
)

st.set_page_config(page_title="Slope/Road CV Monitor", layout="wide")

BACKEND_URL = os.getenv("BACKEND_URL", "http://localhost:8000")

st.title("🪨 Slope & Road CV Monitor")
st.markdown("""
Модуль компьютерного зрения для обнаружения геологических рисков: трещины, осыпи,
повреждения дороги, влажные зоны и изменения относительно эталонного кадра.
Риск-скор считается по взвешенной формуле из 7 компонентов (ТЗ §7.5) — детерминированно и объяснимо.
""")

# Create sample images if they don't exist
DEMO_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "demo_images")
os.makedirs(DEMO_DIR, exist_ok=True)


def generate_demo_image():
    img_normal_path = os.path.join(DEMO_DIR, "slope_normal.jpg")
    if not os.path.exists(img_normal_path):
        img = Image.new("RGB", (640, 480), color=(140, 120, 100))
        draw = ImageDraw.Draw(img)
        draw.polygon([(0, 480), (200, 150), (450, 100), (640, 480)], fill=(110, 95, 80))
        draw.line([(0, 300), (640, 280)], fill=(75, 65, 55), width=8)  # road
        img.save(img_normal_path)

    img_crack_path = os.path.join(DEMO_DIR, "slope_crack.jpg")
    if not os.path.exists(img_crack_path):
        img = Image.new("RGB", (640, 480), color=(140, 120, 100))
        draw = ImageDraw.Draw(img)
        draw.polygon([(0, 480), (200, 150), (450, 100), (640, 480)], fill=(110, 95, 80))
        draw.line([(0, 300), (640, 280)], fill=(75, 65, 55), width=8)  # road
        draw.line([(250, 180), (260, 250), (245, 320)], fill=(30, 25, 20), width=6)
        draw.line([(260, 250), (280, 290)], fill=(30, 25, 20), width=4)
        draw.ellipse([480, 310, 520, 340], fill=(60, 50, 40))
        draw.ellipse([510, 330, 545, 360], fill=(55, 45, 35))
        img.save(img_crack_path)


generate_demo_image()

COMPONENT_LABELS = {
    "crack_score": "Трещины (25%)",
    "rockfall_score": "Осыпи / камни (20%)",
    "road_damage_score": "Повреждение дороги (15%)",
    "dangerous_edge_score": "Близость к дороге (15%)",
    "wet_zone_score": "Влажные зоны (10%)",
    "change_detection_score": "Изменение vs эталон (10%)",
    "traffic_exposure_score": "Трафик техники (5%)",
}
COMPONENT_WEIGHTS = {
    "crack_score": 0.25, "rockfall_score": 0.20, "road_damage_score": 0.15,
    "dangerous_edge_score": 0.15, "wet_zone_score": 0.10,
    "change_detection_score": 0.10, "traffic_exposure_score": 0.05,
}

# --- Sidebar: section binding and reference frame -------------------------
with st.sidebar:
    st.header("📍 Секция борта")
    section_id = st.selectbox("Участок наблюдения:", list(SECTION_ROUTES.keys()), index=1)
    route_id = route_for_section(section_id)
    st.write(f"Привязан к маршруту: **{route_id}**")

    ref_exists = os.path.exists(reference_path(section_id))
    st.divider()
    st.header("🖼️ Эталонный кадр")
    if ref_exists:
        st.success("Эталон секции сохранен")
        st.image(reference_path(section_id), use_container_width=True)
    else:
        st.info("Эталона нет — change detection отключен")
    use_reference = st.checkbox("Сравнивать с эталоном", value=ref_exists, disabled=not ref_exists)


def fetch_traffic_exposure(route: str) -> float:
    """Digital twin -> CV scoring: share of the fleet currently on this route."""
    try:
        r = requests.get(f"{BACKEND_URL}/api/equipment", timeout=1)
        if r.status_code == 200:
            trucks = r.json()
            if trucks:
                return sum(1 for t in trucks if t.get("current_route") == route) / len(trucks)
    except Exception:
        pass
    return 0.0


# --- Image source ----------------------------------------------------------
option = st.selectbox(
    "Выберите изображение борта карьера для анализа:",
    ["Нормальный устойчивый борт", "Опасный участок (осыпь, трещина возле дороги)", "Загрузить свое изображение"]
)

selected_image_path = ""
if option == "Нормальный устойчивый борт":
    selected_image_path = os.path.join(DEMO_DIR, "slope_normal.jpg")
elif option == "Опасный участок (осыпь, трещина возле дороги)":
    selected_image_path = os.path.join(DEMO_DIR, "slope_crack.jpg")
else:
    uploaded_file = st.file_uploader("Загрузите кадр с камеры борта (.jpg, .png)", type=["jpg", "png"])
    if uploaded_file:
        selected_image_path = os.path.join(DEMO_DIR, "uploaded_slope.jpg")
        with open(selected_image_path, "wb") as f:
            f.write(uploaded_file.getbuffer())

if selected_image_path:
    if st.button(f"💾 Сохранить этот кадр как эталон секции {section_id}"):
        save_reference(section_id, cv2.imread(selected_image_path))
        st.success("Эталон сохранен. Следующие кадры будут сравниваться с ним.")
        st.rerun()

    traffic = fetch_traffic_exposure(route_id)
    monitor = SlopeCVMonitor(backend_url=BACKEND_URL)
    results = monitor.analyze_image(
        selected_image_path,
        reference=reference_path(section_id) if (use_reference and ref_exists) else None,
        traffic_exposure=traffic,
    )

    col_orig, col_proc = st.columns(2)
    with col_orig:
        st.subheader("Исходный кадр с камеры")
        st.image(selected_image_path, use_container_width=True)
    with col_proc:
        st.subheader("Результат обработки CV-моделью")
        st.image(cv2.cvtColor(results["annotated_image"], cv2.COLOR_BGR2RGB), use_container_width=True)

    st.divider()

    risk_score = results["risk_score"]
    risk_level = results["risk_level"]
    detected = sorted({d["class"] for d in results["detections"]})

    col_m1, col_m2, col_m3 = st.columns(3)
    with col_m1:
        st.metric(label="Risk Score (Уровень угрозы)", value=f"{risk_score} / 100")
    with col_m2:
        color_map = {"low": "green", "medium": "orange", "high": "red", "critical": "red"}
        st.markdown(f"**Категория риска:** :{color_map.get(risk_level, 'green')}[**{risk_level.upper()}**]")
    with col_m3:
        st.write(f"**Найденные аномалии:** {', '.join(detected) if detected else 'не обнаружено'}")

    # --- Explainable score breakdown (ТЗ §7.5) -----------------------------
    st.subheader("Разбивка риск-скора по компонентам")
    comps = results["components"]
    keys = list(COMPONENT_LABELS.keys())
    contributions = [comps[k] * COMPONENT_WEIGHTS[k] * 100 for k in keys]
    fig = go.Figure(go.Bar(
        x=contributions,
        y=[COMPONENT_LABELS[k] for k in keys],
        orientation="h",
        marker_color=["#ef4444" if comps[k] > 0.6 else "#f59e0b" if comps[k] > 0.3 else "#38bdf8" for k in keys],
        text=[f"{comps[k]:.2f} → {c:.1f} б." for k, c in zip(keys, contributions)],
        textposition="outside",
    ))
    fig.update_layout(
        height=320, margin=dict(l=10, r=60, t=10, b=10),
        xaxis_title="Вклад в итоговый скор (баллы из 100)",
        xaxis=dict(range=[0, 27]), yaxis=dict(autorange="reversed"),
    )
    st.plotly_chart(fig, use_container_width=True)
    if traffic > 0:
        st.caption(f"🚛 Трафик по {route_id} из цифрового двойника: {traffic*100:.0f}% парка — учтен в скоринге.")

    # --- Action block -------------------------------------------------------
    if risk_score > 30:
        st.error(f"⚠️ Slope CV зафиксировал опасные деформации борта на участке {section_id}.")
        description = (f"Обнаружены аномалии ({', '.join(detected) if detected else 'изменение рельефа'}) "
                       f"на участке {section_id} возле {route_id}.")
        if st.button("🚨 Отправить событие в цифровой двойник", type="primary", use_container_width=True):
            event_res = monitor.trigger_slope_event(
                section_id=section_id,
                risk_score=risk_score,
                risk_level=risk_level,
                detected_objects=detected,
                description=description,
                annotated_image=results["annotated_image"],
            )
            if event_res:
                st.success("Событие отправлено! Маршрут получил риск в Цифровом двойнике.")
                time.sleep(1)
                st.info("Перейдите на вкладку Dashboard для контроля перестроения маршрутов.")
            else:
                st.warning("Не удалось отправить событие — проверьте, что бэкенд запущен.")
    else:
        st.success("Участок борта карьера стабилен. Опасных деформаций не выявлено.")

    # --- Кейс 05: динамика риска и заблаговременный прогноз (часы-сутки) -------
    st.divider()
    st.subheader(f"📈 Динамика риска секции {section_id} и прогноз")

    # Record this measurement once per (section, image, score) — page reruns often
    record_key = (section_id, selected_image_path, risk_score)
    if st.session_state.get("last_slope_record") != record_key:
        try:
            requests.post(f"{BACKEND_URL}/api/slope/history", json={
                "section_id": section_id, "risk_score": risk_score, "risk_level": risk_level,
                "components": comps, "source": "page03",
            }, timeout=1)
            st.session_state["last_slope_record"] = record_key
        except Exception:
            pass

    col_hist, col_seed = st.columns([4, 1])
    with col_seed:
        if st.button("🧪 Демо-история (72 ч)", help="Синтетический ряд «развивающаяся деформация» для демонстрации прогноза жюри (помечается source=demo)"):
            try:
                requests.post(f"{BACKEND_URL}/api/slope/history/demo_seed",
                              params={"section_id": section_id, "hours": 72}, timeout=10)
                st.rerun()
            except Exception:
                st.warning("Бэкенд недоступен")

    history_data = None
    try:
        r = requests.get(f"{BACKEND_URL}/api/slope/history",
                         params={"section_id": section_id, "hours": 240}, timeout=2)
        if r.status_code == 200:
            history_data = r.json()
    except Exception:
        pass

    if history_data and history_data["history"]:
        hist = history_data["history"]
        trend = history_data["trend"]

        fig_h = go.Figure()
        fig_h.add_trace(go.Scatter(
            x=[h["ts"] for h in hist], y=[h["risk_score"] for h in hist],
            mode="lines+markers", name="Risk score", line=dict(color="#38bdf8", width=2),
            marker=dict(size=5),
        ))
        for thr, name, color in [(30, "medium", "#f59e0b"), (60, "high", "#f97316"), (80, "critical", "#ef4444")]:
            fig_h.add_hline(y=thr, line_dash="dot", line_color=color,
                            annotation_text=name, annotation_font_color=color)
        fig_h.update_layout(height=300, margin=dict(l=10, r=10, t=10, b=10),
                            yaxis=dict(range=[0, 100], title="Risk score"),
                            xaxis_title="Время")
        col_hist.plotly_chart(fig_h, use_container_width=True)

        m1, m2, m3 = st.columns(3)
        m1.metric("Тренд", trend.get("status", "—"),
                  delta=f"{trend.get('slope_points_per_hour', 0)} балл/ч", delta_color="inverse")
        h_high = trend.get("hours_to_high")
        h_crit = trend.get("hours_to_critical")
        m2.metric("До уровня HIGH (60)", f"~{h_high} ч" if h_high not in (None,) else "не прогнозируется")
        m3.metric("До уровня CRITICAL (80)", f"~{h_crit} ч" if h_crit not in (None,) else "не прогнозируется")

        if h_crit is not None and h_crit > 0:
            st.error(f"⚠️ **Заблаговременное предупреждение:** при текущей динамике деформаций "
                     f"участок {section_id} достигнет критического уровня примерно через **{h_crit} ч**. "
                     f"Рекомендуется внеплановая инструментальная съемка и подготовка объездного маршрута.")
        elif h_crit == 0:
            st.error(f"🚨 Участок {section_id} уже на критическом уровне.")
    else:
        col_hist.info("История секции пока пуста — каждый анализ кадра записывается автоматически. "
                      "Для демонстрации прогноза нажмите «Демо-история (72 ч)». "
                      "Тренд требует запущенного бэкенда.")
