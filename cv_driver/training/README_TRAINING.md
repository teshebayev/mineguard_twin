# Driver Monitoring (DMS) detector — fine-tuning guide

Fine-tunes a small YOLO detector on the Kaggle **DMS – Driver Monitoring System**
dataset and wires it into the MineGuard Twin event bus. This is the YOLO half of
ТЗ §8 (Driver Fatigue CV Monitor); the MediaPipe EAR/PERCLOS path in
`backend/api.py::stream_driver_frame` stays the primary drowsiness signal.

- **Dataset:** https://www.kaggle.com/datasets/habbas11/dms-driver-monitoring-system
- **Format:** YOLOv8 detection, ~243 MB, Apache-2.0
- **Classes:** `Open Eye`, `Closed Eye`, `Cigarette`, `Phone`, `Seatbelt`
- **Covers (ТЗ §8.6):** phone use, smoking, seatbelt/no-seatbelt, eye-state — the
  events that landmarks alone cannot detect.

## 0. Environment

RTX 5060 Ti is a **Blackwell** GPU (compute `sm_120`). Install a **CUDA 12.8**
build of PyTorch or training crashes with *"no kernel image is available"*:

```bash
pip install torch torchvision --index-url https://download.pytorch.org/whl/cu128
pip install -r cv_driver/requirements-cv.txt
python -c "import torch; print(torch.cuda.get_device_name(0), torch.cuda.is_available())"
```

## 1. Get the data

Option A — Kaggle API (put `kaggle.json` in `~/.kaggle/`, `chmod 600`):

```bash
python cv_driver/training/prepare_data.py
```

Option B — no Kaggle account: download `archive.zip` from the dataset page in a
browser, then:

```bash
python cv_driver/training/prepare_data.py --zip ~/Downloads/archive.zip
```

`prepare_data.py` extracts, prefers any `data.yaml` bundled in the archive (its
class order is authoritative), prints the per-class instance counts, makes an
85/15 train/val split, and writes `data/datasets/dms/data.yaml`.
**Check the printed class counts** before training — if a class has very few
instances (seatbelt/cigarette often do), expect weaker recall there.

## 2. Train

```bash
python cv_driver/training/train.py                 # yolo11n, 80 epochs, GPU 0
# or:  --model yolov8n.pt  --epochs 120  --imgsz 640
```

Best checkpoint is copied to `cv_driver/models/driver_dms.pt`. Runs/plots land in
`cv_driver/training/runs/dms/` (inspect `results.png`, `confusion_matrix.png`).

## 3. Export for edge (optional)

```bash
python cv_driver/training/export.py                # -> driver_dms.onnx
```

ONNX → RKNN for the Orange Pi 5 NPU (ТЗ §7.2 / §12 edge roadmap).

## 4. Use it

Standalone smoke test (webcam or video), posts events to the running backend:

```bash
python cv_driver/violation_detector.py --source 0 --equipment TRUCK-04
```

`DriverViolationDetector.process_frame(frame, equipment_id)` does
detect → temporal debounce → POST `/api/events` and saves an annotated evidence
frame to `data/evidence/`.

### Wire into the live cabin stream

In `backend/api.py::stream_driver_frame`, after the MediaPipe block, run the
detector on the same decoded `frame` so one camera feed drives both signals:

```python
# module level, lazy singleton
_violation_det = None
def get_violation_detector():
    global _violation_det
    if _violation_det is None:
        from cv_driver.violation_detector import DriverViolationDetector
        _violation_det = DriverViolationDetector()
    return _violation_det

# inside stream_driver_frame(), after landmark processing:
dets, _, fired = get_violation_detector().process_frame(frame, equipment_id)
```

### Make violations affect the digital twin (recommended)

Today `create_event` only raises truck risk for `event_type == "driver_fatigue"`.
Extend it so the new violation types also bump `equipment_state.risk_level`
(mirrors the existing distraction path) — this is what produces the demo
"wow-effect" of a truck going high/critical:

```python
# in create_event(), alongside the existing driver_fatigue branch:
if event.event_type in ("driver_phone", "driver_no_belt", "driver_smoking") and event.equipment_id:
    new_risk = "high" if event.risk_level in ("high", "critical") else "medium"
    cursor.execute("UPDATE equipment_state SET risk_level = ? WHERE equipment_id = ?",
                   (new_risk, event.equipment_id))
```
