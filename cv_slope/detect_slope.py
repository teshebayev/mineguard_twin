"""
Slope/Road CV Monitor — deterministic classic-CV analyzer (ТЗ §7, Вариант A/C).

Replaces the old random-score mock. Every component of the ТЗ §7.5 formula is
now computed from the actual image:

  crack_score            dark, thin, elongated contours (ridge-like)
  rockfall_score         dark roundish blobs (loose rocks / debris)
  road_damage_score      high-texture cells in the road band (Laplacian variance)
  dangerous_edge_score   proximity of found anomalies to the detected road line
  wet_zone_score         dark low-gradient regions (waterlogging / размыв)
  change_detection_score local-SSIM difference vs a stored reference frame
  traffic_exposure_score supplied by the digital twin (trucks on the mapped route)

A fine-tuned YOLO detector (level 2) can later override crack/rockfall/road_damage
components while the rest of the pipeline stays unchanged.
"""
import os
from datetime import datetime
from typing import Optional, Union

import cv2
import numpy as np
import requests

from cv_slope.risk_score import compute_risk

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REFERENCE_DIR = os.path.join(ROOT, "data", "reference_frames")
EVIDENCE_DIR = os.path.join(ROOT, "data", "evidence")
YOLO_WEIGHTS = os.path.join(ROOT, "cv_slope", "models", "slope_yolo.pt")

_yolo_cache = {"model": None, "tried": False}


def _get_slope_yolo():
    """Load the fine-tuned slope detector once (module-level cache survives
    Streamlit reruns). Returns None until slope_yolo.pt is trained."""
    if not _yolo_cache["tried"]:
        _yolo_cache["tried"] = True
        if os.path.exists(YOLO_WEIGHTS):
            try:
                from ultralytics import YOLO
                _yolo_cache["model"] = YOLO(YOLO_WEIGHTS)
                print(f"[slope] YOLO detector loaded: {YOLO_WEIGHTS}")
            except Exception as e:
                print(f"[slope] YOLO load failed ({e}); falling back to classic CV")
    return _yolo_cache["model"]

# Section -> route binding for the digital twin (single source of truth).
SECTION_ROUTES = {
    "SLOPE-NORTH-01": "ROUTE-01",
    "SLOPE-NORTH-02": "ROUTE-02",
    "SLOPE-SOUTH-01": "ROUTE-03",
    "SLOPE-WEST-01": "ROUTE-04",
}


def route_for_section(section_id: str) -> str:
    sid = section_id.upper()
    if sid in SECTION_ROUTES:
        return SECTION_ROUTES[sid]
    return "ROUTE-02" if ("NORTH" in sid or "02" in sid) else "ROUTE-01"


def reference_path(section_id: str) -> str:
    return os.path.join(REFERENCE_DIR, f"{section_id.lower()}.jpg")


def save_reference(section_id: str, image_bgr: np.ndarray) -> str:
    os.makedirs(REFERENCE_DIR, exist_ok=True)
    path = reference_path(section_id)
    cv2.imwrite(path, image_bgr)
    return path


def _local_ssim_map(a_gray: np.ndarray, b_gray: np.ndarray) -> np.ndarray:
    """Windowed SSIM map via Gaussian filtering (no scikit-image dependency)."""
    a = a_gray.astype(np.float64)
    b = b_gray.astype(np.float64)
    C1, C2 = (0.01 * 255) ** 2, (0.03 * 255) ** 2
    blur = lambda x: cv2.GaussianBlur(x, (11, 11), 1.5)
    mu_a, mu_b = blur(a), blur(b)
    var_a = blur(a * a) - mu_a ** 2
    var_b = blur(b * b) - mu_b ** 2
    cov = blur(a * b) - mu_a * mu_b
    num = (2 * mu_a * mu_b + C1) * (2 * cov + C2)
    den = (mu_a ** 2 + mu_b ** 2 + C1) * (var_a + var_b + C2)
    return num / den


class SlopeCVMonitor:
    def __init__(self, backend_url: str = "http://localhost:8000"):
        self.backend_url = backend_url

    # ------------------------------------------------------------------ #
    def analyze_image(self, image: Union[str, np.ndarray],
                      reference: Union[str, np.ndarray, None] = None,
                      traffic_exposure: float = 0.0) -> dict:
        """
        Full deterministic analysis of a slope/road frame.

        image / reference: path or BGR ndarray. traffic_exposure: 0..1 from the twin.
        Returns risk_score, risk_level, components, detections, annotated_image.
        """
        img = cv2.imread(image) if isinstance(image, str) else image
        if img is None:
            img = np.zeros((480, 640, 3), dtype=np.uint8)
            cv2.putText(img, "No Image Loaded", (100, 240),
                        cv2.FONT_HERSHEY_SIMPLEX, 1.0, (255, 255, 255), 2)

        h, w = img.shape[:2]
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        median = max(float(np.median(gray)), 1.0)
        annotated = img.copy()
        detections = []

        road_y = self._detect_road_line(gray, annotated)

        # Hybrid detection: classic CV always runs (deterministic, covers synthetic
        # demo frames), the fine-tuned YOLO (trained on real RDD/rockfall photos) is
        # unioned in when weights exist — each source covers the other's blind spots.
        cracks = self._detect_cracks(gray, median, w, h)
        rocks = self._detect_rocks(gray, median, w, h, cracks)
        damages = []
        yolo = _get_slope_yolo()
        if yolo is not None:
            y_cracks, y_rocks, damages = self._yolo_detect(yolo, img)
            cracks = (cracks + y_cracks)[:8]
            rocks = (rocks + y_rocks)[:8]

        colors = {"crack": (0, 0, 255), "rockfall": (0, 165, 255), "road_damage": (255, 0, 255)}
        detections = cracks + rocks + damages
        for d in detections:
            x1, y1, x2, y2 = d["bbox"]
            color = colors.get(d["class"], (255, 255, 255))
            cv2.rectangle(annotated, (x1, y1), (x2, y2), color, 2)
            cv2.putText(annotated, f"{d['class']} {d['confidence']:.2f}", (x1, max(14, y1 - 6)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 2)

        components = {
            "crack_score": self._crack_component(cracks, w),
            "rockfall_score": self._rockfall_component(rocks),
            "road_damage_score": self._road_damage_component(gray, road_y, w, h, detections),
            "dangerous_edge_score": self._edge_component(detections, road_y, h),
            "wet_zone_score": self._wet_zone_component(gray, median),
            "change_detection_score": self._change_component(gray, reference),
            "traffic_exposure_score": max(0.0, min(1.0, traffic_exposure)),
        }

        # a confirmed pothole/road-damage detection dominates the texture heuristic
        if damages:
            components["road_damage_score"] = max(
                components["road_damage_score"], max(d["confidence"] for d in damages))

        risk_score, risk_level, components = compute_risk(components)

        cv2.rectangle(annotated, (0, 0), (w, 28), (20, 20, 20), -1)
        cv2.putText(annotated, f"risk {risk_score}/100 [{risk_level.upper()}]",
                    (8, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)

        return {
            "risk_score": risk_score,
            "risk_level": risk_level,
            "components": components,
            "detections": detections,
            "annotated_image": annotated,
        }

    # ------------------------------------------------------------------ #
    def _yolo_detect(self, model, img):
        """Fine-tuned detector path: returns (cracks, rocks, damages) in the
        same dict format the classic pipeline produces."""
        res = model.predict(img, conf=0.3, verbose=False)[0]
        buckets = {"crack": [], "rockfall": [], "road_damage": []}
        for b in res.boxes:
            cls_name = model.names.get(int(b.cls[0]), "")
            if cls_name not in buckets:
                continue
            x1, y1, x2, y2 = [int(v) for v in b.xyxy[0].tolist()]
            buckets[cls_name].append({"class": cls_name, "bbox": [x1, y1, x2, y2],
                                      "confidence": round(float(b.conf[0]), 2)})
        return buckets["crack"][:8], buckets["rockfall"][:8], buckets["road_damage"][:8]

    def _detect_road_line(self, gray, annotated) -> Optional[int]:
        """Return y of the strongest long near-horizontal line (haul road), if any."""
        edges = cv2.Canny(gray, 50, 150)
        lines = cv2.HoughLinesP(edges, 1, np.pi / 180, threshold=80,
                                minLineLength=gray.shape[1] // 2, maxLineGap=30)
        best, best_len = None, 0
        if lines is not None:
            for x1, y1, x2, y2 in np.asarray(lines).reshape(-1, 4):
                if abs(y2 - y1) < 0.15 * abs(x2 - x1 + 1):  # near-horizontal
                    length = abs(x2 - x1)
                    if length > best_len:
                        best_len, best = length, (x1, y1, x2, y2)
        if best is not None:
            x1, y1, x2, y2 = best
            cv2.line(annotated, (x1, y1), (x2, y2), (255, 200, 0), 2)
            return int((y1 + y2) / 2)
        return None

    def _detect_cracks(self, gray, median, w, h):
        """Dark, thin, elongated, non-page-wide contours."""
        dark = (gray < 0.55 * median).astype(np.uint8) * 255
        dark = cv2.morphologyEx(dark, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
        contours, _ = cv2.findContours(dark, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        cracks = []
        for c in contours:
            area = cv2.contourArea(c)
            if area < 60:
                continue
            (cx, cy), (rw, rh), _ = cv2.minAreaRect(c)
            long_side, short_side = max(rw, rh), max(min(rw, rh), 1.0)
            elong = long_side / short_side
            # bent cracks inflate minAreaRect's short side, so thinness is judged
            # by effective thickness = area / length, not by the rect
            thickness = area / max(long_side, 1.0)
            x, y, bw, bh = cv2.boundingRect(c)
            # exclude the road itself / horizon: page-wide, flat and straight
            if bw > 0.85 * w and bh < 0.06 * h:
                continue
            if elong >= 2.5 and long_side >= 0.05 * max(w, h) and thickness <= max(8.0, 0.025 * max(w, h)):
                conf = min(0.95, 0.55 + 0.05 * elong)
                cracks.append({"class": "crack", "bbox": [x, y, x + bw, y + bh],
                               "confidence": round(float(conf), 2)})
        return cracks[:6]

    def _detect_rocks(self, gray, median, w, h, cracks):
        """Dark roundish compact blobs = loose rocks / rockfall debris."""
        dark = (gray < 0.78 * median).astype(np.uint8) * 255
        dark = cv2.morphologyEx(dark, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
        contours, _ = cv2.findContours(dark, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        crack_boxes = [c["bbox"] for c in cracks]
        rocks = []
        for c in contours:
            area = cv2.contourArea(c)
            if area < 200 or area > 0.03 * w * h:
                continue
            x, y, bw, bh = cv2.boundingRect(c)
            aspect = max(bw, bh) / max(min(bw, bh), 1)
            hull = cv2.convexHull(c)
            solidity = area / max(cv2.contourArea(hull), 1.0)
            perim = cv2.arcLength(c, True)
            circularity = 4 * np.pi * area / max(perim ** 2, 1.0)
            if aspect <= 2.5 and solidity >= 0.85 and circularity >= 0.4:
                # skip if it is actually part of a detected crack
                cxm, cym = x + bw / 2, y + bh / 2
                if any(b[0] <= cxm <= b[2] and b[1] <= cym <= b[3] for b in crack_boxes):
                    continue
                conf = min(0.95, 0.5 + 0.4 * circularity)
                rocks.append({"class": "rockfall", "bbox": [x, y, x + bw, y + bh],
                              "confidence": round(float(conf), 2)})
        return rocks[:6]

    # -- components (each 0..1) ---------------------------------------- #
    def _crack_component(self, cracks, w) -> float:
        # any confirmed crack near an active haul road is already serious;
        # length only adds severity on top
        if not cracks:
            return 0.0
        total_len = sum(max(c["bbox"][2] - c["bbox"][0], c["bbox"][3] - c["bbox"][1]) for c in cracks)
        return min(1.0, 0.75 + 0.25 * min(1.0, total_len / (0.4 * w)))

    def _rockfall_component(self, rocks) -> float:
        if not rocks:
            return 0.0
        return min(1.0, 0.65 + 0.15 * len(rocks))

    def _road_damage_component(self, gray, road_y, w, h, detections=None) -> float:
        """High-texture cells in the road band; an anomaly crossing the band counts too."""
        y0 = max(0, road_y - h // 12) if road_y is not None else int(h * 0.66)
        y1 = min(h, road_y + h // 12) if road_y is not None else h
        band = gray[y0:y1, :]
        if band.size == 0:
            return 0.0
        lap = cv2.Laplacian(band, cv2.CV_64F)
        cells, rough = 0, 0
        step = max(16, w // 20)
        for x in range(0, band.shape[1] - step, step):
            cell = lap[:, x:x + step]
            cells += 1
            if cell.var() > 900:
                rough += 1
        score = min(1.0, (rough / cells) * 2.0) if cells else 0.0
        if detections:
            for d in detections:
                if d["bbox"][1] <= y1 and d["bbox"][3] >= y0:  # bbox intersects road band
                    score = max(score, 0.6)
                    break
        return score

    def _edge_component(self, detections, road_y, h) -> float:
        """How close the found anomalies are to the haul road (1.0 = at the road)."""
        if not detections or road_y is None:
            return 0.0
        best = 0.0
        for d in detections:
            cy = (d["bbox"][1] + d["bbox"][3]) / 2
            dist = abs(cy - road_y)
            if dist <= 0.1 * h:
                return 1.0
            best = max(best, 1.0 - min(1.0, (dist - 0.1 * h) / (0.3 * h)))
        return best

    def _wet_zone_component(self, gray, median) -> float:
        """Dark AND low-gradient regions => standing water / размыв."""
        gx = cv2.Sobel(gray, cv2.CV_64F, 1, 0, ksize=3)
        gy = cv2.Sobel(gray, cv2.CV_64F, 0, 1, ksize=3)
        mag = np.sqrt(gx ** 2 + gy ** 2)
        wet = ((gray < 0.6 * median) & (mag < 10)).mean()
        return min(1.0, float(wet) * 8.0)

    def _change_component(self, gray, reference) -> float:
        """Fraction of the frame that structurally changed vs the reference."""
        if reference is None:
            return 0.0
        ref = cv2.imread(reference) if isinstance(reference, str) else reference
        if ref is None:
            return 0.0
        ref_gray = cv2.cvtColor(ref, cv2.COLOR_BGR2GRAY) if ref.ndim == 3 else ref
        if ref_gray.shape != gray.shape:
            ref_gray = cv2.resize(ref_gray, (gray.shape[1], gray.shape[0]))
        ssim_map = _local_ssim_map(gray, ref_gray)
        changed_frac = float((ssim_map < 0.6).mean())
        return min(1.0, changed_frac * 25.0)

    # ------------------------------------------------------------------ #
    def trigger_slope_event(self, section_id: str, risk_score: int, risk_level: str,
                            detected_objects: list, description: str,
                            annotated_image: Optional[np.ndarray] = None) -> dict:
        """Send the slope anomaly event (with a real evidence frame) to the backend."""
        evidence_path = f"data/evidence/slope_{section_id.lower()}.jpg"
        if annotated_image is not None:
            os.makedirs(EVIDENCE_DIR, exist_ok=True)
            fname = f"slope_{section_id.lower()}_{datetime.now():%Y%m%d_%H%M%S}.jpg"
            evidence_path = os.path.join("data", "evidence", fname)
            cv2.imwrite(os.path.join(ROOT, evidence_path), annotated_image)

        try:
            payload = {
                "source_module": "slope_cv",
                "event_type": "slope_anomaly",
                "risk_level": risk_level,
                "risk_score": risk_score,
                "route_id": route_for_section(section_id),
                "section_id": section_id,
                "description": description,
                "recommendation": "Block route and inspect section"
                                  if risk_level in ["high", "critical"] else "Monitor section",
                "evidence_path": evidence_path,
            }
            res = requests.post(f"{self.backend_url}/api/events", json=payload, timeout=2)
            if res.status_code == 200:
                print(f"Slope event sent: {payload}")
                return res.json()
            print(f"Failed to send event: {res.status_code}")
        except Exception as e:
            print(f"Error triggering slope event: {e}")
        return {}
