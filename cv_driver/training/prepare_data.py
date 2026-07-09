"""
Prepare the Kaggle DMS (Driver Monitoring System) dataset for YOLO training.

Dataset: https://www.kaggle.com/datasets/habbas11/dms-driver-monitoring-system
Format:  YOLOv8 detection (images + .txt labels), ~243 MB.
Classes: Open Eye, Closed Eye, Cigarette, Phone, Seatbelt.

Two ways to supply the data (no Kaggle account needed for the second):
  1. Kaggle API:  put kaggle.json in ~/.kaggle/ then:
        python cv_driver/training/prepare_data.py
  2. Manual:      download archive.zip from the dataset page in your browser, then:
        python cv_driver/training/prepare_data.py --zip /path/to/archive.zip

Output: data/datasets/dms/data.yaml  (absolute paths, ready for train.py)

The script PREFERS a data.yaml bundled inside the archive (its class order is
authoritative). It only falls back to the assumed order below if none is found.
"""
import argparse
import os
import sys
import zipfile
import shutil
import random
from collections import Counter

try:
    import yaml
except ImportError:
    sys.exit("Missing pyyaml. Run: pip install -r cv_driver/requirements-cv.txt")

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DATASETS_DIR = os.path.join(ROOT, "data", "datasets")
RAW_DIR = os.path.join(DATASETS_DIR, "_dms_raw")
OUT_DIR = os.path.join(DATASETS_DIR, "dms")
IMG_EXT = (".jpg", ".jpeg", ".png", ".bmp")

# Fallback ONLY — used if the archive ships no data.yaml. Order must match the
# class ids in the .txt label files, so a bundled yaml always wins.
FALLBACK_NAMES = ["Open Eye", "Closed Eye", "Cigarette", "Phone", "Seatbelt"]

KAGGLE_SLUG = "habbas11/dms-driver-monitoring-system"


def download_via_kaggle(dest_zip: str) -> bool:
    """Try to download the dataset zip via the Kaggle API. Returns True on success."""
    creds = os.path.expanduser("~/.kaggle/kaggle.json")
    if not (os.path.exists(creds) or (os.getenv("KAGGLE_USERNAME") and os.getenv("KAGGLE_KEY"))):
        return False
    try:
        from kaggle.api.kaggle_api_extended import KaggleApi
        api = KaggleApi()
        api.authenticate()
        print(f"[kaggle] downloading {KAGGLE_SLUG} ...")
        api.dataset_download_files(KAGGLE_SLUG, path=os.path.dirname(dest_zip), unzip=False)
        # Kaggle names it <slug>.zip
        got = os.path.join(os.path.dirname(dest_zip), "dms-driver-monitoring-system.zip")
        if os.path.exists(got):
            shutil.move(got, dest_zip)
            return True
    except Exception as e:
        print(f"[kaggle] download failed: {e}")
    return False


def find_bundled_yaml(root: str):
    """Return (names_list) from the first YOLO data.yaml found in the tree, or None."""
    for dirpath, _, files in os.walk(root):
        for f in files:
            if f.endswith((".yaml", ".yml")):
                try:
                    with open(os.path.join(dirpath, f)) as fh:
                        data = yaml.safe_load(fh)
                    if isinstance(data, dict) and "names" in data:
                        names = data["names"]
                        if isinstance(names, dict):  # {0: 'a', 1: 'b'}
                            names = [names[k] for k in sorted(names)]
                        print(f"[prepare] found bundled data.yaml at {os.path.join(dirpath, f)}")
                        return list(names)
                except Exception:
                    continue
    return None


def label_for(image_path: str):
    """Return the sibling YOLO label path for an image, or None if absent."""
    stem = os.path.splitext(os.path.basename(image_path))[0]
    # Common layout: .../images/x.jpg  ->  .../labels/x.txt
    d = os.path.dirname(image_path)
    candidates = [
        os.path.join(d.replace(os.sep + "images", os.sep + "labels"), stem + ".txt"),
        os.path.join(d, stem + ".txt"),
    ]
    for c in candidates:
        if os.path.exists(c):
            return c
    return None


def collect_pairs(root: str):
    """Walk the tree and return list of (image_path, label_path) with existing labels."""
    pairs = []
    for dirpath, _, files in os.walk(root):
        for f in files:
            if f.lower().endswith(IMG_EXT):
                ip = os.path.join(dirpath, f)
                lp = label_for(ip)
                if lp:
                    pairs.append((ip, lp))
    return pairs


def class_distribution(pairs, num_classes: int):
    counts = Counter()
    for _, lp in pairs:
        try:
            with open(lp) as fh:
                for line in fh:
                    parts = line.split()
                    if parts:
                        counts[int(float(parts[0]))] += 1
        except Exception:
            continue
    return counts


def build_split(pairs, names, val_frac=0.15, seed=42):
    """Copy pairs into OUT_DIR/images/{train,val} + labels/{train,val} and write data.yaml."""
    random.seed(seed)
    random.shuffle(pairs)
    n_val = max(1, int(len(pairs) * val_frac))
    splits = {"val": pairs[:n_val], "train": pairs[n_val:]}

    if os.path.exists(OUT_DIR):
        shutil.rmtree(OUT_DIR)
    for split, items in splits.items():
        img_dir = os.path.join(OUT_DIR, "images", split)
        lbl_dir = os.path.join(OUT_DIR, "labels", split)
        os.makedirs(img_dir, exist_ok=True)
        os.makedirs(lbl_dir, exist_ok=True)
        for i, (ip, lp) in enumerate(items):
            ext = os.path.splitext(ip)[1].lower()
            base = f"{split}_{i:06d}"
            shutil.copy(ip, os.path.join(img_dir, base + ext))
            shutil.copy(lp, os.path.join(lbl_dir, base + ".txt"))

    data_yaml = os.path.join(OUT_DIR, "data.yaml")
    with open(data_yaml, "w") as fh:
        yaml.safe_dump({
            "path": OUT_DIR,
            "train": "images/train",
            "val": "images/val",
            "nc": len(names),
            "names": names,
        }, fh, sort_keys=False, allow_unicode=True)
    return data_yaml, {k: len(v) for k, v in splits.items()}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--zip", help="Path to a manually downloaded archive.zip")
    ap.add_argument("--val-frac", type=float, default=0.15)
    args = ap.parse_args()

    os.makedirs(DATASETS_DIR, exist_ok=True)
    zip_path = args.zip or os.path.join(DATASETS_DIR, "dms.zip")

    if not (args.zip and os.path.exists(args.zip)):
        if not os.path.exists(zip_path):
            if not download_via_kaggle(zip_path):
                sys.exit(
                    "\nNo dataset found. Either:\n"
                    "  • put kaggle.json in ~/.kaggle/ and re-run, or\n"
                    "  • download archive.zip from the dataset page and run:\n"
                    "      python cv_driver/training/prepare_data.py --zip /path/to/archive.zip\n"
                )

    print(f"[prepare] extracting {zip_path} ...")
    if os.path.exists(RAW_DIR):
        shutil.rmtree(RAW_DIR)
    os.makedirs(RAW_DIR, exist_ok=True)
    with zipfile.ZipFile(zip_path) as zf:
        zf.extractall(RAW_DIR)

    names = find_bundled_yaml(RAW_DIR) or FALLBACK_NAMES
    if names is FALLBACK_NAMES:
        print(f"[prepare] WARNING: no bundled data.yaml; assuming class order {FALLBACK_NAMES}. "
              "Verify against the dataset page before trusting results.")

    pairs = collect_pairs(RAW_DIR)
    if not pairs:
        sys.exit("[prepare] No image/label pairs found in the archive — inspect data/datasets/_dms_raw manually.")

    dist = class_distribution(pairs, len(names))
    print(f"[prepare] {len(pairs)} labeled images. Class instance counts:")
    for i, nm in enumerate(names):
        print(f"    {i} {nm:<12} {dist.get(i, 0)}")

    data_yaml, split_sizes = build_split(pairs, names, val_frac=args.val_frac)
    print(f"[prepare] split: {split_sizes}")
    print(f"[prepare] DONE -> {data_yaml}")


if __name__ == "__main__":
    main()
