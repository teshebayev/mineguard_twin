"""
Export the trained DMS detector for edge deployment (Orange Pi / laptop inference).

ONNX is the portable target (ТЗ §12 mentions ONNX / RKNN). From ONNX you can
convert to RKNN for Rockchip NPUs on Orange Pi 5.

Usage:
    python cv_driver/training/export.py                 # -> driver_dms.onnx
    python cv_driver/training/export.py --format openvino
"""
import argparse
import os

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DEFAULT_WEIGHTS = os.path.join(ROOT, "cv_driver", "models", "driver_dms.pt")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--weights", default=DEFAULT_WEIGHTS)
    ap.add_argument("--format", default="onnx", help="onnx | openvino | tflite | engine")
    ap.add_argument("--imgsz", type=int, default=640)
    ap.add_argument("--opset", type=int, default=12)
    args = ap.parse_args()

    if not os.path.exists(args.weights):
        raise SystemExit(f"{args.weights} not found. Train first (train.py).")

    from ultralytics import YOLO
    model = YOLO(args.weights)
    path = model.export(format=args.format, imgsz=args.imgsz, opset=args.opset)
    print(f"[export] wrote {path}")


if __name__ == "__main__":
    main()
