"""
Driver in-cabin VIOLATION detector — the YOLO half of the Driver CV module.

This complements fatigue_detector.py / the MediaPipe EAR-PERCLOS path (which stays
the primary drowsiness signal). Here we run the DMS-fine-tuned YOLO detector to
cover the parts of ТЗ §8.6 that landmarks cannot: phone use, smoking, seatbelt,
and open/closed-eye corroboration.

Weights: cv_driver/models/driver_dms.pt  (produced by training/train.py).
Classes (from the DMS dataset): Open Eye, Closed Eye, Cigarette, Phone, Seatbelt.

Design notes
------------
* Temporal debouncing: a violation only fires after it is seen in >= MIN_HITS of
  the last WINDOW frames, and then not again until a cooldown elapses. This matches
  the ТЗ ("объект удерживается несколько кадров подряд") and avoids event spam.
* "no_seatbelt" is inferred from the ABSENCE of a Seatbelt box while a driver is
  clearly in frame (any eye/phone/cigarette detection), sustained over the window.
* Events use the same schema as backend/schemas.py::EventCreate and are POSTed to
  /api/events so they land in the shared SQLite event bus and the Event Center.
  To also raise the truck's risk_level in the digital twin, apply the small
  create_event extension described in cv_driver/training/README_TRAINING.md.
"""
import os
import time
import base64
from collections import deque, defaultdict
from datetime import datetime

import cv2

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_WEIGHTS = os.path.join(ROOT, "cv_driver", "models", "driver_dms.pt")
EVIDENCE_DIR = os.path.join(ROOT, "data", "evidence")

# Map raw DMS class names -> normalized keys (robust to case / spacing).
CLASS_ALIASES = {
    "open eye": "open_eye", "openeye": "open_eye",
    "closed eye": "closed_eye", "closedeye": "closed_eye",
    "cigarette": "cigarette", "smoke": "cigarette",
    "phone": "phone", "cell phone": "phone", "mobile": "phone",
    "seatbelt": "seatbelt", "seat belt": "seatbelt", "belt": "seatbelt",
}

# Violation -> (event_type, risk_level, risk_score, recommendation)
VIOLATION_RULES = {
    "phone":       ("driver_phone",   "high",   80, "Отвлечение на телефон — предупредить водителя, снизить скорость"),
    "cigarette":   ("driver_smoking", "medium", 55, "Курение в кабине — зафиксировать нарушение"),
    "no_seatbelt": ("driver_no_belt", "high",   75, "Ремень не пристегнут при движении — остановить до пристегивания"),
}


class DriverViolationDetector:
    def __init__(self, backend_url: str = "http://localhost:8000",
                 weights: str = DEFAULT_WEIGHTS, conf: float = 0.35,
                 window: int = 15, min_hits: int = 8, cooldown_s: float = 20.0):
        self.backend_url = backend_url
        self.conf = conf
        self.window = window
        self.min_hits = min_hits
        self.cooldown_s = cooldown_s
        self.model = None
        self.names = {}

        # per-equipment temporal state
        self._hist = defaultdict(lambda: deque(maxlen=window))   # eq_id -> deque[set(keys)]
        self._last_fired = defaultdict(dict)                     # eq_id -> {violation: ts}

        if os.path.exists(weights):
            try:
                from ultralytics import YOLO
                self.model = YOLO(weights)
                self.names = self.model.names
                print(f"[violation] loaded {weights} with classes {self.names}")
            except Exception as e:
                print(f"[violation] failed to load YOLO ({e}); detector disabled")
        else:
            print(f"[violation] weights not found at {weights}; run training first")

    # -- core detection ------------------------------------------------------
    def detect(self, frame):
        """Return (detections, annotated_frame). detections: list of dicts."""
        if self.model is None:
            return [], frame
        res = self.model.predict(frame, conf=self.conf, verbose=False)[0]
        dets = []
        for b in res.boxes:
            raw = self.names.get(int(b.cls[0]), str(int(b.cls[0])))
            key = CLASS_ALIASES.get(str(raw).lower().strip(), str(raw).lower().strip())
            xyxy = [int(v) for v in b.xyxy[0].tolist()]
            dets.append({"key": key, "raw": raw, "conf": float(b.conf[0]), "bbox": xyxy})
        annotated = res.plot()  # BGR frame with boxes
        return dets, annotated

    # -- temporal reasoning --------------------------------------------------
    def update(self, equipment_id: str, detections):
        """Feed one frame's detections; return list of violations that just fired."""
        present = {d["key"] for d in detections}
        driver_in_frame = bool(present & {"open_eye", "closed_eye", "phone", "cigarette"})

        frame_keys = set(present)
        if driver_in_frame and "seatbelt" not in present:
            frame_keys.add("no_seatbelt")
        self._hist[equipment_id].append(frame_keys)

        fired = []
        now = time.time()
        for violation in VIOLATION_RULES:
            hits = sum(1 for s in self._hist[equipment_id] if violation in s)
            if hits >= self.min_hits:
                last = self._last_fired[equipment_id].get(violation, 0)
                if now - last >= self.cooldown_s:
                    self._last_fired[equipment_id][violation] = now
                    fired.append(violation)
        return fired

    # -- event emission ------------------------------------------------------
    def emit(self, equipment_id: str, violation: str, annotated_frame=None):
        event_type, risk_level, risk_score, recommendation = VIOLATION_RULES[violation]
        evidence_path = None
        if annotated_frame is not None:
            os.makedirs(EVIDENCE_DIR, exist_ok=True)
            fname = f"driver_{equipment_id.lower()}_{violation}_{datetime.now():%Y%m%d_%H%M%S}.jpg"
            evidence_path = os.path.join("data", "evidence", fname)
            cv2.imwrite(os.path.join(ROOT, evidence_path), annotated_frame)

        payload = {
            "source_module": "driver_cv",
            "event_type": event_type,
            "risk_level": risk_level,
            "risk_score": risk_score,
            "equipment_id": equipment_id,
            "driver_id": f"DRIVER-{equipment_id[-2:]}",
            "description": f"Driver violation on {equipment_id}: {violation.replace('_', ' ')}",
            "recommendation": recommendation,
            "evidence_path": evidence_path,
        }
        try:
            import requests
            requests.post(f"{self.backend_url}/api/events", json=payload, timeout=2)
        except Exception as e:
            print(f"[violation] POST /api/events failed: {e}")
        return payload

    def process_frame(self, frame, equipment_id: str = "TRUCK-04"):
        """One-call helper: detect -> debounce -> emit. Returns (dets, annotated, fired)."""
        dets, annotated = self.detect(frame)
        fired = self.update(equipment_id, dets)
        for v in fired:
            self.emit(equipment_id, v, annotated)
        return dets, annotated, fired


def _demo():
    """Standalone smoke test against a webcam or a video file."""
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", default="0", help="webcam index or video path")
    ap.add_argument("--equipment", default="TRUCK-04")
    ap.add_argument("--backend", default=os.getenv("BACKEND_URL", "http://localhost:8000"))
    args = ap.parse_args()

    det = DriverViolationDetector(backend_url=args.backend)
    src = int(args.source) if args.source.isdigit() else args.source
    cap = cv2.VideoCapture(src)
    while cap.isOpened():
        ok, frame = cap.read()
        if not ok:
            break
        _, annotated, fired = det.process_frame(frame, args.equipment)
        if fired:
            print("FIRED:", fired)
        cv2.imshow("DMS violations", annotated)
        if cv2.waitKey(1) & 0xFF == ord("q"):
            break
    cap.release()
    cv2.destroyAllWindows()


if __name__ == "__main__":
    _demo()
