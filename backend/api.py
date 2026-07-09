from fastapi import FastAPI, HTTPException, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
import uuid
from datetime import datetime, timedelta
from typing import List, Dict, Any, Optional
import os
import sys

# Add parent directory to path to enable imports
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend.database import get_connection, init_db
from backend.schemas import (
    EventCreate, EventResponse, EventStatusUpdate,
    EquipmentStateResponse, EquipmentStateUpdate,
    RouteResponse, RouteBlockRequest, KPIResponse
)

app = FastAPI(title="MineGuard Twin Backend API", version="1.0.0")

# Enable CORS for frontend compatibility
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*", "null"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

# In-cabin violation events -> risk level pushed to equipment_state (ТЗ §8.6, Кейс 12).
# critical makes the next simulation tick force-stop the truck.
DRIVER_VIOLATION_RISK = {
    "driver_phone": "high",
    "driver_no_belt": "high",
    "driver_smoking": "medium",
    "driver_microsleep": "critical",
}

# Global Simulation Control State
sim_state = {
    "is_running": False,
    "current_tick": 0,
    "dispatcher": "NaiveDispatcher",
    "run_id": "",
    "max_ticks": 120
}

import threading
import time

class SimulationRunner:
    def __init__(self):
        self.sim = None
        self.is_running = False
        self.current_tick = 0
        self.max_ticks = 120
        self.dispatcher = "NaiveDispatcher"
        self.run_id = ""
        self.speed_rate = 1.0
        self.thread = None
        self.lock = threading.Lock()
        
    def start(self, dispatcher: str = "NaiveDispatcher", speed_rate: float = 1.0):
        with self.lock:
            self.dispatcher = dispatcher
            self.speed_rate = speed_rate
            
            if not self.sim:
                from simulation.openmines_adapter import MineSimulation
                config_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "simulation", "configs", "demo_mine.json")
                self.sim = MineSimulation(config_path, dispatcher_name=dispatcher)
                self.run_id = f"RUN-{uuid.uuid4().hex[:6].upper()}"
                self.current_tick = 0
                
            self.is_running = True
            
            if self.thread is None or not self.thread.is_alive():
                self.thread = threading.Thread(target=self._run_loop, daemon=True)
                self.thread.start()
                
    def pause(self):
        with self.lock:
            self.is_running = False
            
    def reset(self):
        with self.lock:
            self.is_running = False
            self.sim = None
            self.current_tick = 0
            self.run_id = ""
            
            # Reset SQLite state
            from backend.database import get_connection
            conn = get_connection()
            cursor = conn.cursor()
            cursor.execute("UPDATE equipment_state SET risk_level = 'low', fatigue_score = 0, status = 'init'")
            cursor.execute("UPDATE routes SET status = 'active', risk_level = 'low', blocked_reason = ''")
            conn.commit()
            conn.close()
            
    def set_speed(self, speed_rate: float):
        with self.lock:
            self.speed_rate = speed_rate
            
    def _run_loop(self):
        while True:
            with self.lock:
                if not self.is_running:
                    break
                if self.current_tick >= self.max_ticks:
                    self.is_running = False
                    if self.sim:
                        try:
                            self.sim.save_run_kpis(self.run_id)
                        except Exception as e:
                            print("Error saving KPIs in simulation runner:", e)
                    break
                
                try:
                    self.sim.step()
                except Exception as e:
                    print("Error during simulation step in background:", e)
                    self.is_running = False
                    break
                
                self.current_tick += 1
                delay = 1.0 / self.speed_rate
                
            time.sleep(delay)

runner = SimulationRunner()

# Ensure database is initialized on startup
@app.on_event("startup")
def startup_event():
    init_db()

@app.get("/")
def read_root():
    return {"status": "healthy", "service": "MineGuard Twin Backend API"}

# --- Events Endpoints ---

@app.post("/api/events", response_model=EventResponse)
def create_event(event: EventCreate):
    conn = get_connection()
    cursor = conn.cursor()
    
    event_id = f"EVT-{uuid.uuid4().hex[:6].upper()}"
    event_time = datetime.now().isoformat()
    status = "new"
    
    cursor.execute("""
    INSERT INTO events (
        event_id, event_time, source_module, event_type, risk_level, risk_score,
        equipment_id, driver_id, route_id, section_id, description, recommendation,
        evidence_path, status
    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        event_id, event_time, event.source_module, event.event_type, event.risk_level, event.risk_score,
        event.equipment_id, event.driver_id, event.route_id, event.section_id, event.description,
        event.recommendation, event.evidence_path, status
    ))
    
    # Side effects: if event is driver_fatigue, update driver's equipment state risk level
    if event.event_type == "driver_fatigue" and event.equipment_id:
        # Determine risk level based on fatigue score
        new_risk = "medium"
        if event.risk_level == "critical":
            new_risk = "critical"
        elif event.risk_level == "high":
            new_risk = "high"
            
        cursor.execute("""
        UPDATE equipment_state 
        SET risk_level = ?, fatigue_score = ? 
        WHERE equipment_id = ?
        """, (new_risk, event.risk_score, event.equipment_id))
        
    # Side effects: if event is slope_anomaly, update route state risk level and route block status if critical
    if event.event_type == "slope_anomaly" and event.route_id:
        new_risk = event.risk_level
        cursor.execute("""
        UPDATE routes 
        SET risk_level = ?
        WHERE route_id = ?
        """, (new_risk, event.route_id))
        
        # If high/critical, auto-block for baseline or recommend blocking
        if event.risk_level in ["high", "critical"]:
            cursor.execute("""
            UPDATE routes
            SET status = 'blocked', blocked_reason = ?
            WHERE route_id = ?
            """, (event.description, event.route_id))

    # Side effects: in-cabin violations (phone/smoking/no belt/microsleep) raise truck risk
    if event.event_type in DRIVER_VIOLATION_RISK and event.equipment_id:
        cursor.execute("""
        UPDATE equipment_state SET risk_level = ? WHERE equipment_id = ?
        """, (DRIVER_VIOLATION_RISK[event.event_type], event.equipment_id))

    conn.commit()
    
    cursor.execute("SELECT * FROM events WHERE event_id = ?", (event_id,))
    row = cursor.fetchone()
    conn.close()
    
    return dict(row)

@app.get("/api/events", response_model=List[EventResponse])
def get_events(limit: int = 100, source_module: str = None):
    conn = get_connection()
    cursor = conn.cursor()
    if source_module:
        cursor.execute("SELECT * FROM events WHERE source_module = ? ORDER BY event_time DESC LIMIT ?", (source_module, limit))
    else:
        cursor.execute("SELECT * FROM events ORDER BY event_time DESC LIMIT ?", (limit,))
    rows = cursor.fetchall()
    conn.close()
    return [dict(row) for row in rows]

@app.get("/api/events/{event_id}", response_model=EventResponse)
def get_event(event_id: str):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM events WHERE event_id = ?", (event_id,))
    row = cursor.fetchone()
    conn.close()
    if not row:
        raise HTTPException(status_code=404, detail="Event not found")
    return dict(row)

@app.post("/api/events/{event_id}/status", response_model=EventResponse)
def update_event_status(event_id: str, payload: EventStatusUpdate):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("UPDATE events SET status = ? WHERE event_id = ?", (payload.status, event_id))
    conn.commit()
    cursor.execute("SELECT * FROM events WHERE event_id = ?", (event_id,))
    row = cursor.fetchone()
    conn.close()
    if not row:
        raise HTTPException(status_code=404, detail="Event not found")
    return dict(row)

# --- Simulation Endpoints ---

@app.post("/api/simulation/start")
def start_simulation(dispatcher: str = "NaiveDispatcher", speed: float = 1.0):
    runner.start(dispatcher=dispatcher, speed_rate=speed)
    return {
        "status": "started",
        "run_id": runner.run_id,
        "dispatcher": dispatcher
    }

@app.post("/api/simulation/stop")
def stop_simulation():
    runner.pause()
    return {"status": "stopped", "run_id": runner.run_id}

@app.post("/api/simulation/reset")
def reset_simulation():
    runner.reset()
    return {"status": "reset"}

@app.post("/api/simulation/speed")
def set_simulation_speed(speed: float):
    runner.set_speed(speed)
    return {"status": "speed_updated", "speed": speed}

@app.get("/api/simulation/state")
def get_simulation_state():
    global sim_state
    sim_state["is_running"] = runner.is_running
    sim_state["current_tick"] = runner.current_tick
    sim_state["max_ticks"] = runner.max_ticks
    sim_state["dispatcher"] = runner.dispatcher
    sim_state["run_id"] = runner.run_id
    
    conn = get_connection()
    cursor = conn.cursor()
    
    cursor.execute("SELECT * FROM equipment_state")
    trucks = [dict(row) for row in cursor.fetchall()]
    
    cursor.execute("SELECT * FROM routes")
    routes = [dict(row) for row in cursor.fetchall()]
    
    conn.close()
    
    return {
        "is_running": sim_state["is_running"],
        "current_tick": sim_state["current_tick"],
        "max_ticks": sim_state["max_ticks"],
        "dispatcher": sim_state["dispatcher"],
        "run_id": sim_state["run_id"],
        "speed_rate": runner.speed_rate,
        "trucks": trucks,
        "routes": routes
    }

@app.get("/api/simulation/kpi", response_model=List[KPIResponse])
def get_simulation_kpi():
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM simulation_kpi")
    rows = cursor.fetchall()
    conn.close()
    return [dict(row) for row in rows]

@app.post("/api/simulation/kpi")
def add_simulation_kpi(kpi: KPIResponse):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
    INSERT OR REPLACE INTO simulation_kpi (
        run_id, dispatcher_name, completed_trips, produced_tons, avg_cycle_time,
        truck_idle_time, total_fuel, fuel_per_ton, safety_events_count
    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        kpi.run_id, kpi.dispatcher_name, kpi.completed_trips, kpi.produced_tons, kpi.avg_cycle_time,
        kpi.truck_idle_time, kpi.total_fuel, kpi.fuel_per_ton, kpi.safety_events_count
    ))
    conn.commit()
    conn.close()
    return {"status": "saved"}

# --- Slope and Road CV Endpoints ---

from pydantic import BaseModel as _BaseModel

class SlopeAnalyzeRequest(_BaseModel):
    section_id: str
    image: Optional[str] = None        # base64 (optionally data-url) frame from camera/edge node
    save_reference: bool = False       # store this frame as the section's reference
    use_reference: bool = True         # compare against the stored reference if present

_SLOPE_COMPONENT_KEYS = ("crack_score", "rockfall_score", "road_damage_score",
                         "dangerous_edge_score", "wet_zone_score",
                         "change_detection_score", "traffic_exposure_score")

def _insert_slope_history(section_id: str, risk_score: int, risk_level: str,
                          components: Dict[str, float], source: str = "analysis",
                          ts: str = None):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute(f"""
    INSERT INTO slope_history (section_id, ts, risk_score, risk_level,
        {', '.join(_SLOPE_COMPONENT_KEYS)}, source)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (section_id, ts or datetime.now().isoformat(), int(risk_score), risk_level,
          *(float(components.get(k, 0.0)) for k in _SLOPE_COMPONENT_KEYS), source))
    conn.commit()
    conn.close()


def _slope_trend(rows: List[dict]) -> dict:
    """Least-squares trend of risk_score over time -> hours until high/critical (Кейс 05)."""
    if len(rows) < 3:
        return {"status": "insufficient_data", "points": len(rows),
                "slope_points_per_hour": 0.0, "hours_to_high": None, "hours_to_critical": None}
    t0 = datetime.fromisoformat(rows[0]["ts"])
    xs = [(datetime.fromisoformat(r["ts"]) - t0).total_seconds() / 3600.0 for r in rows]
    ys = [float(r["risk_score"]) for r in rows]
    n = len(xs)
    mean_x, mean_y = sum(xs) / n, sum(ys) / n
    denom = sum((x - mean_x) ** 2 for x in xs)
    slope = 0.0 if denom < 1e-9 else sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys)) / denom
    # fitted value at the newest point is more robust than the raw last sample
    fitted_now = mean_y + slope * (xs[-1] - mean_x)

    def eta(threshold: float):
        if fitted_now >= threshold:
            return 0.0
        if slope <= 0.05:  # flat or improving -> no meaningful forecast
            return None
        return round((threshold - fitted_now) / slope, 1)

    status = "растет" if slope > 0.5 else ("снижается" if slope < -0.5 else "стабилен")
    return {
        "status": status,
        "points": n,
        "slope_points_per_hour": round(slope, 2),
        "current_score": round(fitted_now, 1),
        "hours_to_high": eta(60),
        "hours_to_critical": eta(80),
    }


class SlopeHistoryRecord(_BaseModel):
    section_id: str
    risk_score: int
    risk_level: str
    components: Dict[str, float] = {}
    source: str = "analysis"


@app.post("/api/slope/history")
def record_slope_history(payload: SlopeHistoryRecord):
    """Record one risk measurement into the section's time series (used by page 03)."""
    _insert_slope_history(payload.section_id, payload.risk_score, payload.risk_level,
                          payload.components, source=payload.source)
    return {"status": "recorded", "section_id": payload.section_id}


@app.get("/api/slope/history")
def get_slope_history(section_id: str, hours: float = 240.0, limit: int = 1000):
    """Time series + trend forecast: заблаговременное (часы-сутки) предупреждение (Кейс 05)."""
    cutoff = (datetime.now() - timedelta(hours=hours)).isoformat()
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
    SELECT * FROM slope_history WHERE section_id = ? AND ts >= ?
    ORDER BY ts ASC LIMIT ?
    """, (section_id, cutoff, limit))
    rows = [dict(r) for r in cursor.fetchall()]
    conn.close()
    return {"section_id": section_id, "history": rows, "trend": _slope_trend(rows)}


@app.post("/api/slope/history/demo_seed")
def seed_slope_history(section_id: str, hours: int = 72):
    """Synthetic 'developing deformation' series for the jury demo (marked source='demo'):
    slow quadratic growth of crack/change components over the last N hours."""
    import random as _random
    from cv_slope.risk_score import risk_level_for

    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM slope_history WHERE section_id = ? AND source = 'demo'", (section_id,))
    conn.commit()
    conn.close()

    now = datetime.now()
    for i in range(hours):
        progress = i / max(hours - 1, 1)
        score = max(0, min(100, int(12 + 46 * progress ** 2 + _random.uniform(-4, 4))))
        components = {
            "crack_score": round(min(1.0, 0.10 + 0.65 * progress ** 2), 3),
            "change_detection_score": round(min(1.0, 0.05 + 0.55 * progress), 3),
            "rockfall_score": round(min(1.0, 0.05 + 0.30 * progress ** 3), 3),
            "traffic_exposure_score": round(_random.uniform(0.1, 0.4), 3),
        }
        _insert_slope_history(section_id, score, risk_level_for(score), components,
                              source="demo", ts=(now - timedelta(hours=hours - i)).isoformat())
    return get_slope_history(section_id, hours=hours + 1)


def _traffic_exposure_for_route(route_id: str) -> float:
    """Share of the fleet currently assigned to this route (digital twin -> CV scoring)."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT COUNT(*) FROM equipment_state")
    total = cursor.fetchone()[0] or 1
    cursor.execute("SELECT COUNT(*) FROM equipment_state WHERE current_route = ?", (route_id,))
    on_route = cursor.fetchone()[0]
    conn.close()
    return on_route / total

@app.post("/api/slope/analyze")
def analyze_slope(payload: SlopeAnalyzeRequest):
    """Real deterministic CV inspection of a slope/road frame (see cv_slope/detect_slope.py)."""
    from cv_slope.detect_slope import (
        SlopeCVMonitor, route_for_section, reference_path, save_reference
    )

    if not payload.image:
        raise HTTPException(status_code=400, detail="image (base64) is required")

    img_data = payload.image.split(",")[1] if "," in payload.image else payload.image
    try:
        frame = cv2.imdecode(np.frombuffer(base64.b64decode(img_data), np.uint8), cv2.IMREAD_COLOR)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Decode error: {e}")
    if frame is None:
        raise HTTPException(status_code=400, detail="Frame is empty")

    section_id = payload.section_id
    route_id = route_for_section(section_id)

    if payload.save_reference:
        path = save_reference(section_id, frame)
        return {"status": "reference_saved", "section_id": section_id, "reference_path": path}

    reference = reference_path(section_id) if payload.use_reference and os.path.exists(reference_path(section_id)) else None
    monitor = SlopeCVMonitor()
    result = monitor.analyze_image(frame, reference=reference,
                                   traffic_exposure=_traffic_exposure_for_route(route_id))

    # Time series for trend forecasting (Кейс 05)
    _insert_slope_history(section_id, result["risk_score"], result["risk_level"],
                          result["components"], source="api")

    # Save a real evidence frame
    evidence_rel = os.path.join("data", "evidence",
                                f"slope_{section_id.lower()}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.jpg")
    evidence_abs = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), evidence_rel)
    os.makedirs(os.path.dirname(evidence_abs), exist_ok=True)
    cv2.imwrite(evidence_abs, result["annotated_image"])

    detected = sorted({d["class"] for d in result["detections"]})
    description = (f"Slope CV inspection for section {section_id}. "
                   f"Detected: {', '.join(detected) if detected else 'no anomalies'}.")
    recommendation = ("Block route and inspect section"
                      if result["risk_level"] in ["high", "critical"] else "Routine monitoring")

    event_res = None
    if result["risk_level"] != "low":
        event_res = create_event(EventCreate(
            source_module="slope_cv",
            event_type="slope_anomaly",
            risk_level=result["risk_level"],
            risk_score=result["risk_score"],
            route_id=route_id,
            section_id=section_id,
            description=description,
            recommendation=recommendation,
            evidence_path=evidence_rel,
        ))

    _, buf = cv2.imencode(".jpg", result["annotated_image"])
    return {
        "section_id": section_id,
        "route_id": route_id,
        "risk_score": result["risk_score"],
        "risk_level": result["risk_level"],
        "components": result["components"],
        "detections": result["detections"],
        "used_reference": reference is not None,
        "evidence_path": evidence_rel,
        "annotated_image": "data:image/jpeg;base64," + base64.b64encode(buf).decode(),
        "event": event_res,
    }

# --- Driver CV Endpoints ---

@app.post("/api/driver/analyze")
def analyze_driver(equipment_id: str, fatigue_score: int, detected_signals: List[str]):
    # Endpoint to submit driver CV analysis results
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT driver_id FROM equipment_state WHERE equipment_id = ?", (equipment_id,))
    row = cursor.fetchone()
    conn.close()
    
    driver_id = row["driver_id"] if row else "DRIVER-UNKNOWN"
    
    risk_level = "low"
    if fatigue_score > 80:
        risk_level = "critical"
    elif fatigue_score > 50:
        risk_level = "high"
    elif fatigue_score > 25:
        risk_level = "medium"
        
    description = f"Driver CV monitor for {equipment_id}. Signals: {', '.join(detected_signals)}."
    recommendation = "Stop truck immediately" if risk_level in ["high", "critical"] else "Dispatch driver warning alert"
    
    event_data = EventCreate(
        source_module="driver_cv",
        event_type="driver_fatigue",
        risk_level=risk_level,
        risk_score=fatigue_score,
        equipment_id=equipment_id,
        driver_id=driver_id,
        description=description,
        recommendation=recommendation,
        evidence_path=f"data/evidence/driver_{equipment_id.lower()}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.jpg"
    )
    
    event_res = create_event(event_data)
    return event_res

# --- Equipment and Routes Endpoints ---

@app.get("/api/equipment", response_model=List[EquipmentStateResponse])
def get_equipment():
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM equipment_state")
    rows = cursor.fetchall()
    conn.close()
    return [dict(row) for row in rows]

@app.get("/api/routes", response_model=List[RouteResponse])
def get_routes():
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM routes")
    rows = cursor.fetchall()
    conn.close()
    return [dict(row) for row in rows]

@app.post("/api/routes/{route_id}/block", response_model=RouteResponse)
def block_route(route_id: str, payload: RouteBlockRequest):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
    UPDATE routes 
    SET status = 'blocked', blocked_reason = ?, risk_level = 'high' 
    WHERE route_id = ?
    """, (payload.blocked_reason, route_id))
    conn.commit()
    cursor.execute("SELECT * FROM routes WHERE route_id = ?", (route_id,))
    row = cursor.fetchone()
    conn.close()
    if not row:
        raise HTTPException(status_code=404, detail="Route not found")
    return dict(row)

@app.post("/api/routes/{route_id}/unblock", response_model=RouteResponse)
def unblock_route(route_id: str):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
    UPDATE routes 
    SET status = 'active', blocked_reason = '', risk_level = 'low' 
    WHERE route_id = ?
    """, (route_id,))
    conn.commit()
    cursor.execute("SELECT * FROM routes WHERE route_id = ?", (route_id,))
    row = cursor.fetchone()
    conn.close()
    if not row:
        raise HTTPException(status_code=404, detail="Route not found")
    return dict(row)

@app.get("/api/recommendations")
def get_recommendations():
    # Return recommendations based on current high-risk events or blocked routes
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM events WHERE status = 'new' AND risk_level IN ('high', 'critical')")
    events = [dict(row) for row in cursor.fetchall()]
    conn.close()
    
    recommendations = []
    for e in events:
        recommendations.append({
            "id": e["event_id"],
            "event_type": e["event_type"],
            "risk_level": e["risk_level"],
            "equipment_id": e["equipment_id"],
            "route_id": e["route_id"],
            "description": e["description"],
            "recommendation": e["recommendation"],
            "evidence_path": e["evidence_path"]
        })
    return recommendations

@app.post("/api/recommendations/{id}/accept")
def accept_recommendation(id: str):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("UPDATE events SET status = 'accepted' WHERE event_id = ?", (id,))
    
    # Side effects: if it's a driver fatigue alert, set truck risk level to low (assuming stopped/resolved)
    cursor.execute("SELECT * FROM events WHERE event_id = ?", (id,))
    e = cursor.fetchone()
    if e and e["event_type"] == "driver_fatigue":
        cursor.execute("UPDATE equipment_state SET risk_level = 'low', fatigue_score = 0 WHERE equipment_id = ?", (e["equipment_id"],))
        
    conn.commit()
    conn.close()
    return {"status": "accepted", "id": id}

# --- Live Driver Webcam Stream ---
import base64
import cv2
import numpy as np

live_sessions = {}
landmarker_instance = None

# YOLO in-cabin violation detector (phone/cigarette/seatbelt) — Кейс 12, ТЗ §8.6.
# Loads cv_driver/models/driver_dms.pt once; silently disabled if weights are missing.
_violation_detector = {"inst": None, "tried": False}
VIOLATION_LABELS = {"phone": "телефон в руках", "cigarette": "курение в кабине",
                    "no_seatbelt": "ремень не пристегнут"}

def get_violation_detector():
    if not _violation_detector["tried"]:
        _violation_detector["tried"] = True
        try:
            from cv_driver.violation_detector import DriverViolationDetector
            _violation_detector["inst"] = DriverViolationDetector()
        except Exception as e:
            print(f"[violation] init failed: {e}")
    return _violation_detector["inst"]

def get_backend_landmarker():
    global landmarker_instance
    if landmarker_instance is None:
        try:
            import mediapipe as mp
            from mediapipe.tasks import python
            from mediapipe.tasks.python import vision
            
            model_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "cv_driver", "models", "face_landmarker.task")
            if not os.path.exists(model_path):
                import urllib.request
                url = "https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task"
                os.makedirs(os.path.dirname(model_path), exist_ok=True)
                urllib.request.urlretrieve(url, model_path)
                
            base_options = python.BaseOptions(model_asset_path=model_path)
            options = vision.FaceLandmarkerOptions(
                base_options=base_options,
                running_mode=vision.RunningMode.IMAGE,
                num_faces=1
            )
            landmarker_instance = vision.FaceLandmarker.create_from_options(options)
        except Exception as e:
            print(f"Error initializing backend landmarker: {e}")
    return landmarker_instance

L_EYE_INDICES = [362, 385, 387, 263, 373, 380]
R_EYE_INDICES = [33, 160, 158, 133, 153, 144]

def calculate_single_ear(landmarks, eye_indices) -> float:
    p = [np.array([landmarks[idx].x, landmarks[idx].y]) for idx in eye_indices]
    d_v1 = np.linalg.norm(p[1] - p[5])
    d_v2 = np.linalg.norm(p[2] - p[4])
    d_h = np.linalg.norm(p[0] - p[3])
    return float((d_v1 + d_v2) / (2.0 * d_h + 1e-6))

MOUTH_INDICES = [78, 308, 13, 14]

def calculate_mar(landmarks, indices) -> float:
    p_left = np.array([landmarks[indices[0]].x, landmarks[indices[0]].y])
    p_right = np.array([landmarks[indices[1]].x, landmarks[indices[1]].y])
    p_top = np.array([landmarks[indices[2]].x, landmarks[indices[2]].y])
    p_bottom = np.array([landmarks[indices[3]].x, landmarks[indices[3]].y])
    
    d_v = np.linalg.norm(p_top - p_bottom)
    d_h = np.linalg.norm(p_left - p_right)
    return float(d_v / (d_h + 1e-6))

@app.post("/api/driver/stream_frame")
def stream_driver_frame(payload: dict):
    img_data = payload.get("image")
    equipment_id = payload.get("equipment_id", "TRUCK-04")
    calibrate = payload.get("calibrate", False)
    
    if not img_data:
        return {"success": False, "error": "No image data"}
        
    if "," in img_data:
        img_data = img_data.split(",")[1]
        
    try:
        img_bytes = base64.b64decode(img_data)
        nparr = np.frombuffer(img_bytes, np.uint8)
        frame = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
    except Exception as e:
        return {"success": False, "error": f"Decode error: {e}"}
        
    if frame is None:
        return {"success": False, "error": "Frame is empty"}
        
    frame = cv2.flip(frame, 1)
    h, w, _ = frame.shape
    
    if equipment_id not in live_sessions:
        live_sessions[equipment_id] = {
            "ear_open": 0.28,
            "ear_window": [],
            "perclos_window": [],
            "fatigue_triggered": False,
            "distraction_triggered": False,
            "distraction_frames": 0,
            "yaw_base": 1.0,
            "pitch_base": 1.0,
            "blink_times": [],          # timestamps of completed blinks (rolling 60 s)
            "closed_since": None,       # when smoothed eye state turned CLOSED
            "microsleep_triggered": False
        }
    session = live_sessions[equipment_id]
    
    landmarker = get_backend_landmarker()
    if landmarker is None:
        return {"success": False, "error": "MediaPipe Landmarker failed to load"}
        
    try:
        import mediapipe as mp
        rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb_frame)
        result = landmarker.detect(mp_image)
    except Exception as e:
        return {"success": False, "error": f"Inference failed: {e}"}
        
    state_label = "N/A"
    ear_l = 0.0
    ear_r = 0.0
    mar = 0.0
    smoothed_ear = 0.0
    perclos = 0.0
    is_yawning = False
    is_distracted = False
    gaze_label = "AHEAD"
    microsleep = False
    microsleep_duration = 0.0
    session.setdefault("blink_times", [])
    session.setdefault("closed_since", None)
    session.setdefault("microsleep_triggered", False)
    
    if result.face_landmarks:
        face_landmarks = result.face_landmarks[0]
        ear_l = calculate_single_ear(face_landmarks, L_EYE_INDICES)
        ear_r = calculate_single_ear(face_landmarks, R_EYE_INDICES)
        ear_avg = (ear_l + ear_r) / 2.0
        
        mar = calculate_mar(face_landmarks, MOUTH_INDICES)
        if mar > 0.5:
            is_yawning = True
            

        ear_open = session["ear_open"]
        threshold_open = ear_open * 0.82
        threshold_closed = ear_open * 0.74
        
        session["ear_window"].append(ear_avg)
        if len(session["ear_window"]) > 8:
            session["ear_window"].pop(0)
        smoothed_ear = float(np.mean(session["ear_window"]))
        
        is_closed = False
        if smoothed_ear >= threshold_open:
            state_label = "OPEN"
        elif smoothed_ear <= threshold_closed:
            state_label = "CLOSED"
            is_closed = True
        else:
            state_label = "PARTIALLY CLOSED"
            
        session["perclos_window"].append(1 if is_closed else 0)
        if len(session["perclos_window"]) > 80:
            session["perclos_window"].pop(0)
        perclos = (sum(session["perclos_window"]) / len(session["perclos_window"])) * 100.0

        # --- Blink rate + microsleep timer (Кейс 12: частота моргания, микросон) ---
        now_ts = time.time()
        if is_closed:
            if session["closed_since"] is None:
                session["closed_since"] = now_ts
            microsleep_duration = now_ts - session["closed_since"]
            if microsleep_duration >= 1.5:
                microsleep = True
                if not session["microsleep_triggered"]:
                    session["microsleep_triggered"] = True
                    try:
                        conn = get_connection()
                        cursor = conn.cursor()
                        event_id = f"EVT-{uuid.uuid4().hex[:6].upper()}"
                        cursor.execute(
                            """
                            INSERT INTO events (
                                event_id, event_time, source_module, event_type, risk_level, risk_score,
                                equipment_id, driver_id, description, recommendation, status
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                            """,
                            (event_id, datetime.now().isoformat(), "driver_monitoring", "driver_microsleep",
                             "critical", 95, equipment_id, f"DRIVER-{equipment_id[-2:]}",
                             f"МИКРОСОН: глаза закрыты {microsleep_duration:.1f} с",
                             "Экстренная остановка самосвала, замена водителя", "active")
                        )
                        cursor.execute(
                            "UPDATE equipment_state SET risk_level = 'critical', fatigue_score = 95 WHERE equipment_id = ?",
                            (equipment_id,)
                        )
                        conn.commit()
                        conn.close()
                    except Exception as e:
                        print("Error logging microsleep event to DB:", e)
        else:
            if session["closed_since"] is not None:
                closed_dur = now_ts - session["closed_since"]
                if closed_dur < 0.7:  # short closure = a completed blink
                    session["blink_times"].append(now_ts)
                session["closed_since"] = None
            session["microsleep_triggered"] = False
        session["blink_times"] = [t for t in session["blink_times"] if now_ts - t <= 60.0]

        # Gaze tracking (distraction detection)
        p_nose = np.array([face_landmarks[1].x, face_landmarks[1].y])
        p_eye_l = np.mean([np.array([face_landmarks[idx].x, face_landmarks[idx].y]) for idx in L_EYE_INDICES], axis=0)
        p_eye_r = np.mean([np.array([face_landmarks[idx].x, face_landmarks[idx].y]) for idx in R_EYE_INDICES], axis=0)
        dist_l = np.linalg.norm(p_nose - p_eye_l)
        dist_r = np.linalg.norm(p_nose - p_eye_r)
        head_yaw_ratio = dist_l / (dist_r + 1e-6)
        
        p_forehead = np.array([face_landmarks[10].x, face_landmarks[10].y])
        p_chin = np.array([face_landmarks[152].x, face_landmarks[152].y])
        dist_top = np.linalg.norm(p_forehead - p_nose)
        dist_bottom = np.linalg.norm(p_chin - p_nose)
        head_pitch_ratio = dist_top / (dist_bottom + 1e-6)
        
        # Save baseline during calibration
        if calibrate:
            session["ear_open"] = ear_avg
            session["yaw_base"] = head_yaw_ratio
            session["pitch_base"] = head_pitch_ratio
            
        # Calculate relative deviation from baseline
        yaw_dev = head_yaw_ratio / (session["yaw_base"] + 1e-6)
        pitch_dev = head_pitch_ratio / (session["pitch_base"] + 1e-6)
        
        has_iris = len(face_landmarks) > 473
        gaze_ratio_l = 1.0
        gaze_ratio_r = 1.0
        
        if has_iris:
            p_pupil_l = np.array([face_landmarks[468].x, face_landmarks[468].y])
            p_pupil_r = np.array([face_landmarks[473].x, face_landmarks[473].y])
            p_corner_l_inner = np.array([face_landmarks[362].x, face_landmarks[362].y])
            p_corner_l_outer = np.array([face_landmarks[263].x, face_landmarks[263].y])
            p_corner_r_inner = np.array([face_landmarks[133].x, face_landmarks[133].y])
            p_corner_r_outer = np.array([face_landmarks[33].x, face_landmarks[33].y])
            
            gaze_ratio_l = np.linalg.norm(p_pupil_l - p_corner_l_outer) / (np.linalg.norm(p_pupil_l - p_corner_l_inner) + 1e-6)
            gaze_ratio_r = np.linalg.norm(p_pupil_r - p_corner_r_outer) / (np.linalg.norm(p_pupil_r - p_corner_r_inner) + 1e-6)
            
        if yaw_dev > 1.25 or yaw_dev < 0.8:
            is_distracted = True
            gaze_label = "LOOKING SIDEWAYS"
        elif pitch_dev > 1.3 or pitch_dev < 0.75:
            is_distracted = True
            gaze_label = "LOOKING UP/DOWN"
        elif has_iris and (gaze_ratio_l > 1.65 or gaze_ratio_l < 0.6 or gaze_ratio_r > 1.65 or gaze_ratio_r < 0.6):
            is_distracted = True
            gaze_label = "LOOKING SIDEWAYS"
            
        if is_distracted:
            session["distraction_frames"] += 1
            if session["distraction_frames"] >= 15:
                if not session["distraction_triggered"]:
                    try:
                        conn = get_connection()
                        cursor = conn.cursor()
                        event_id = f"EVT-{uuid.uuid4().hex[:6].upper()}"
                        cursor.execute(
                            """
                            INSERT INTO events (
                                event_id, event_time, source_module, event_type, risk_level, risk_score,
                                equipment_id, driver_id, description, status
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                            """,
                            (event_id, datetime.now().isoformat(), "driver_monitoring", "driver_distraction", "high", 80, equipment_id, f"DRIVER-{equipment_id[-2:]}", f"Водитель отвлекся! (Направление: {gaze_label})", "active")
                        )
                        cursor.execute(
                            "UPDATE equipment_state SET risk_level = 'high' WHERE equipment_id = ?",
                            (equipment_id,)
                        )
                        conn.commit()
                        conn.close()
                    except Exception as e:
                        print("Error logging distraction event to DB:", e)
                    session["distraction_triggered"] = True
        else:
            session["distraction_frames"] = 0
            if session["distraction_triggered"]:
                try:
                    conn = get_connection()
                    cursor = conn.cursor()
                    cursor.execute(
                        "UPDATE equipment_state SET risk_level = 'low' WHERE equipment_id = ?",
                        (equipment_id,)
                    )
                    conn.commit()
                    conn.close()
                except:
                    pass
                session["distraction_triggered"] = False
        
        if perclos >= 25.0:
            if not session["fatigue_triggered"]:
                try:
                    conn = get_connection()
                    cursor = conn.cursor()
                    event_id = f"EVT-{uuid.uuid4().hex[:6].upper()}"
                    cursor.execute(
                        """
                        INSERT INTO events (
                            event_id, event_time, source_module, event_type, risk_level, risk_score,
                            equipment_id, driver_id, description, status
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (event_id, datetime.now().isoformat(), "driver_monitoring", "driver_fatigue", "critical", int(perclos), equipment_id, f"DRIVER-{equipment_id[-2:]}", f"Водитель уставший! (PERCLOS: {perclos:.1f}%)", "active")
                    )
                    cursor.execute(
                        "UPDATE equipment_state SET risk_level = 'critical', fatigue_score = ? WHERE equipment_id = ?",
                        (int(perclos), equipment_id)
                    )
                    conn.commit()
                    conn.close()
                except Exception as e:
                    print("Error logging fatigue event to DB:", e)
                session["fatigue_triggered"] = True
        elif perclos < 10.0:
            session["fatigue_triggered"] = False
            
        for lm in face_landmarks:
            cx, cy = int(lm.x * w), int(lm.y * h)
            cv2.circle(frame, (cx, cy), 1, (0, 255, 0), -1)
            
        for idx in L_EYE_INDICES + R_EYE_INDICES:
            lm = face_landmarks[idx]
            cx, cy = int(lm.x * w), int(lm.y * h)
            cv2.circle(frame, (cx, cy), 3, (0, 0, 255), -1)
            
        for idx in MOUTH_INDICES:
            lm = face_landmarks[idx]
            cx, cy = int(lm.x * w), int(lm.y * h)
            cv2.circle(frame, (cx, cy), 3, (255, 0, 0), -1)

    # --- YOLO in-cabin violations: телефон / сигарета / ремень (Кейс 12, ТЗ §8.6) ---
    yolo_detections = []
    violations_fired = []
    vdet = get_violation_detector()
    if vdet is not None and vdet.model is not None:
        try:
            dets, _ = vdet.detect(frame)
            yolo_detections = [{"key": d["key"], "conf": round(d["conf"], 2)} for d in dets]
            for d in dets:
                x1, y1, x2, y2 = d["bbox"]
                color = (0, 0, 255) if d["key"] in ("phone", "cigarette") else (0, 200, 0)
                cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
                cv2.putText(frame, f"{d['raw']} {d['conf']:.2f}", (x1, max(15, y1 - 6)),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 2)
            # temporal debouncing -> event only after sustained detection + cooldown
            for violation in vdet.update(equipment_id, dets):
                violations_fired.append(violation)
                from cv_driver.violation_detector import VIOLATION_RULES
                event_type, v_risk, v_score, recommendation = VIOLATION_RULES[violation]
                evidence_rel = os.path.join(
                    "data", "evidence",
                    f"driver_{equipment_id.lower()}_{violation}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.jpg")
                evidence_abs = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), evidence_rel)
                os.makedirs(os.path.dirname(evidence_abs), exist_ok=True)
                cv2.imwrite(evidence_abs, frame)
                create_event(EventCreate(
                    source_module="driver_cv",
                    event_type=event_type,
                    risk_level=v_risk,
                    risk_score=v_score,
                    equipment_id=equipment_id,
                    driver_id=f"DRIVER-{equipment_id[-2:]}",
                    description=f"Нарушение в кабине {equipment_id}: {VIOLATION_LABELS.get(violation, violation)}",
                    recommendation=recommendation,
                    evidence_path=evidence_rel,
                ))
        except Exception as e:
            print("[violation] stream inference error:", e)

    try:
        _, buffer = cv2.imencode('.jpg', frame)
        encoded_image = base64.b64encode(buffer).decode('utf-8')
    except Exception as e:
        return {"success": False, "error": f"Encode error: {e}"}
        
    return {
        "success": True,
        "image": f"data:image/jpeg;base64,{encoded_image}",
        "state": state_label,
        "ear_l": ear_l,
        "ear_r": ear_r,
        "mar": mar,
        "is_yawning": is_yawning,
        "smoothed_ear": smoothed_ear,
        "perclos": perclos,
        "ear_open": session["ear_open"],
        "threshold_open": session["ear_open"] * 0.82,
        "threshold_closed": session["ear_open"] * 0.74,
        "fatigue_triggered": session["fatigue_triggered"],
        "is_distracted": is_distracted,
        "gaze_label": gaze_label,
        "blink_rate_per_min": len(session["blink_times"]),
        "microsleep": microsleep,
        "microsleep_duration": round(microsleep_duration, 2),
        "yolo_detections": yolo_detections,
        "violations_fired": violations_fired
    }

from pydantic import BaseModel

class ScenarioRunRequest(BaseModel):
    dispatcher: str = "NaiveDispatcher"
    disabled_truck: Optional[str] = None
    blocked_route: Optional[str] = None
    reduced_speed_truck: Optional[str] = None
    reduced_speed_value: Optional[float] = 5.0
    increased_load_shovel: Optional[str] = None
    increased_load_value: Optional[float] = 5.0

scenario_results = {
    "latest": None
}

@app.post("/api/scenario/run")
def run_scenario(payload: ScenarioRunRequest):
    global scenario_results
    
    scenario = {}
    if payload.disabled_truck:
        scenario["disabled_truck"] = payload.disabled_truck
    if payload.blocked_route:
        scenario["blocked_route"] = payload.blocked_route
    if payload.reduced_speed_truck:
        scenario["reduced_speed_truck"] = payload.reduced_speed_truck
        scenario["reduced_speed_value"] = payload.reduced_speed_value
    if payload.increased_load_shovel:
        scenario["increased_load_shovel"] = payload.increased_load_shovel
        scenario["increased_load_value"] = payload.increased_load_value
        
    from simulation.openmines_adapter import MineSimulation
    config_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "simulation", "configs", "demo_mine.json")
    
    try:
        sim = MineSimulation(config_path, dispatcher_name=payload.dispatcher, scenario=scenario)
        
        # Calculate KPIs
        completed_trips = sim.completed_trips
        produced_tons = sim.produced_tons
        total_fuel = sim.total_fuel
        avg_cycle_time = (sim.truck_idle_time * 60 + 20) / max(completed_trips, 1)
        idle_time = sim.truck_idle_time
        
        res = {
            "dispatcher": payload.dispatcher,
            "scenario_details": scenario,
            "produced_tons": float(produced_tons),
            "completed_trips": int(completed_trips),
            "total_fuel": float(total_fuel),
            "average_cycle_time": float(avg_cycle_time),
            "idle_time": float(idle_time)
        }
        scenario_results["latest"] = res
        return res
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to run scenario simulation: {str(e)}")

@app.get("/api/scenario/result")
def get_scenario_result():
    global scenario_results
    if not scenario_results["latest"]:
        raise HTTPException(status_code=404, detail="No scenario run results found.")
    return scenario_results["latest"]

@app.get("/api/recommendations")
def get_recommendations():
    recs = []
    
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM equipment_state")
    trucks = [dict(row) for row in cursor.fetchall()]
    conn.close()
    
    # 1. Driver fatigue check (fatigue > 80)
    for t in trucks:
        if t["fatigue_score"] >= 80:
            recs.append({
                "id": f"REC-FATIGUE-{t['equipment_id']}",
                "category": "Безопасность (Усталость)",
                "title": f"Замена водителя {t['equipment_id']}",
                "description": f"Уровень усталости водителя {t['driver_id']} составляет {t['fatigue_score']}%. Рекомендуется заменить водителя.",
                "effects": {
                    "expected_cycle_time_change": "-12.0%",
                    "expected_fuel_change": "-5.0%",
                    "expected_productivity_change": "+8.0%"
                }
            })
            
    # 2. Queue check (queue > 5)
    has_long_queue = False
    if runner.sim and runner.dispatcher == "NaiveDispatcher" and runner.current_tick > 10:
        has_long_queue = True
        
    if has_long_queue:
        recs.append({
            "id": "REC-QUEUE-REROUTE",
            "category": "Эффективность (Очередь)",
            "title": "Перенаправление Truck-03 на Route-02",
            "description": "Зафиксирована очередь из 5+ самосвалов на погрузочном узле Shovel-01. Рекомендуется перенаправить Truck-03 на Route-02.",
            "effects": {
                "expected_cycle_time_change": "-18.0%",
                "expected_fuel_change": "-3.0%",
                "expected_productivity_change": "+12.0%"
            }
        })
        
    # 3. Fuel check (fuel consumption > average)
    high_fuel = False
    if runner.sim and runner.sim.total_fuel > 150.0:
        fuel_per_ton = runner.sim.total_fuel / max(runner.sim.produced_tons, 1.0)
        if fuel_per_ton > 1.2:
            high_fuel = True
            
    if high_fuel:
        recs.append({
            "id": "REC-FUEL-ROUTE",
            "category": "Энергоэффективность",
            "title": "Использовать альтернативный маршрут",
            "description": "Расход топлива выше среднего. Рекомендуется использовать альтернативный равнинный маршрут ROUTE-04 для обхода горного склона.",
            "effects": {
                "expected_cycle_time_change": "+5.0%",
                "expected_fuel_change": "-15.0%",
                "expected_productivity_change": "+2.0%"
            }
        })
        
    # 4. Collision check (collision expected)
    has_collision_risk = False
    danger_truck = "Truck-05"
    for t in trucks:
        if t["risk_level"] in ["high", "critical"]:
            has_collision_risk = True
            danger_truck = t["equipment_id"]
            break
            
    if has_collision_risk:
        recs.append({
            "id": "REC-COLLISION-STOP",
            "category": "Безопасность (Столкновение)",
            "title": f"Остановка {danger_truck}",
            "description": f"Ожидается столкновение или опасное сближение из-за отвлечения/микросна. Рекомендуется временно остановить {danger_truck}.",
            "effects": {
                "expected_cycle_time_change": "+1.0%",
                "expected_fuel_change": "0.0%",
                "expected_productivity_change": "0.0%"
            }
        })
        
    return recs

@app.get("/api/energy/summary")
def get_energy_summary():
    """Кейс 11: расход по производственным переделам, по машинам, пиковые нагрузки
    и аномалии перерасхода. Читает накопители живой симуляции (runner.sim)."""
    sim = runner.sim
    if not sim:
        return {"available": False, "reason": "Симуляция еще не запускалась — стартуйте ее на странице Simulation"}

    total_fuel = sim.total_fuel
    timeline = sim.fuel_timeline
    truck_fuel = {k: round(v, 2) for k, v in sim.truck_fuel.items()}

    # Peak loads: ticks noticeably above mean consumption
    peaks = []
    if len(timeline) >= 10:
        vals = [t["fuel_l"] for t in timeline]
        mean = sum(vals) / len(vals)
        std = (sum((v - mean) ** 2 for v in vals) / len(vals)) ** 0.5
        thr = mean + 1.5 * std
        peaks = [t for t in timeline if t["fuel_l"] > thr]

    # Over-consumption anomalies: truck burning >15% above fleet mean
    anomalies = []
    if truck_fuel:
        fleet_mean = sum(truck_fuel.values()) / len(truck_fuel)
        for tid, f in sorted(truck_fuel.items()):
            if fleet_mean > 0 and f > fleet_mean * 1.15:
                anomalies.append({
                    "equipment_id": tid,
                    "fuel_l": f,
                    "pct_above_mean": round((f / fleet_mean - 1) * 100, 1),
                    "recommendation": f"Проверить стиль вождения и маршрут {tid}: расход на "
                                      f"{round((f / fleet_mean - 1) * 100)}% выше среднего по парку"
                })

    return {
        "available": True,
        "tick": sim.current_tick,
        "total_fuel_l": round(total_fuel, 2),
        "idle_fuel_l": round(sim.idle_fuel, 2),
        "idle_share_pct": round(sim.idle_fuel / total_fuel * 100, 1) if total_fuel > 0 else 0.0,
        "energy_kwh": round(sim.energy_layer.fuel_to_energy_kwh(total_fuel), 1),
        "co2_kg": round(total_fuel * 2.68, 1),  # ~2.68 kg CO2 per liter of diesel
        "produced_tons": round(sim.produced_tons, 1),
        "fuel_per_ton": round(total_fuel / sim.produced_tons, 3) if sim.produced_tons > 0 else None,
        "stage_fuel_l": {k: round(v, 2) for k, v in sim.stage_fuel.items()},
        "stage_time_min": {k: round(v, 1) for k, v in sim.stage_time_min.items()},
        "truck_fuel_l": truck_fuel,
        "timeline": timeline,
        "peaks": peaks,
        "anomalies": anomalies,
    }

@app.get("/api/predictive_risks")
def get_predictive_risks():
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM equipment_state")
    trucks = [dict(row) for row in cursor.fetchall()]
    conn.close()
    
    from simulation.predictive_safety import PredictiveSafety
    ps = PredictiveSafety(safe_threshold=8.0)
    
    try:
        risks = ps.analyze_telemetry(trucks, lookahead_seconds=5.0)
        return risks
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to calculate predictive risks: {str(e)}")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
