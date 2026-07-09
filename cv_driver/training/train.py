"""
Fine-tune a YOLO detector on the prepared DMS dataset.

Usage (after prepare_data.py):
    python cv_driver/training/train.py                 # yolo11n, 80 epochs, GPU 0
    python cv_driver/training/train.py --model yolov8n.pt --epochs 120

The best checkpoint is copied to cv_driver/models/driver_dms.pt, which
violation_detector.py loads by default.
"""
import argparse
import os
import shutil

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DEFAULT_DATA = os.path.join(ROOT, "data", "datasets", "dms", "data.yaml")
MODELS_DIR = os.path.join(ROOT, "cv_driver", "models")
FINAL_WEIGHTS = os.path.join(MODELS_DIR, "driver_dms.pt")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=DEFAULT_DATA)
    ap.add_argument("--model", default="yolo11n.pt", help="base checkpoint (yolo11n.pt / yolov8n.pt)")
    ap.add_argument("--epochs", type=int, default=80)
    ap.add_argument("--imgsz", type=int, default=640)
    ap.add_argument("--batch", default=-1, help="-1 = auto-batch to fit VRAM")
    ap.add_argument("--device", default="0", help="'0' for GPU, 'cpu' to force CPU")
    ap.add_argument("--patience", type=int, default=20, help="early-stop patience")
    args = ap.parse_args()

    if not os.path.exists(args.data):
        raise SystemExit(f"{args.data} not found. Run prepare_data.py first.")

    from ultralytics import YOLO

    model = YOLO(args.model)
    results = model.train(
        data=args.data,
        epochs=args.epochs,
        imgsz=args.imgsz,
        batch=args.batch,
        device=args.device,
        patience=args.patience,
        project=os.path.join(ROOT, "cv_driver", "training", "runs"),
        name="dms",
        exist_ok=True,
        # light, cab-appropriate augmentation
        hsv_h=0.015, hsv_s=0.5, hsv_v=0.4,
        fliplr=0.5, mosaic=1.0, close_mosaic=10,
    )

    best = os.path.join(results.save_dir, "weights", "best.pt")
    os.makedirs(MODELS_DIR, exist_ok=True)
    if os.path.exists(best):
        shutil.copy(best, FINAL_WEIGHTS)
        print(f"\n[train] best weights -> {FINAL_WEIGHTS}")
    else:
        print(f"\n[train] WARNING: best.pt not found under {results.save_dir}")


if __name__ == "__main__":
    main()
