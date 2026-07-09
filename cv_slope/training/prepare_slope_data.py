"""
Build the merged Slope/Road training dataset from data/rdd2022 + data/rockfall.

Sources (already downloaded by hand):
  data/rdd2022   RDD2022 YOLO export: 4 classes [Longitudinal, Transverse, Alligator, Pothole]
  data/rockfall  Roboflow rockfall export: classes [normal, rockfall], train split only

Unified classes for the slope model (match cv_slope risk components):
  0 crack        <- RDD 0,1,2 (longitudinal / transverse / alligator)
  1 road_damage  <- RDD 3 (pothole)
  2 rockfall     <- rockfall 1

Design choices:
  * Images are SYMLINKED (rdd2022 is 14 GB); labels are rewritten with remapped ids.
  * RDD train is subsampled to --rdd-train images: all pothole images are kept
    (rarest road class), the rest is a seeded random fill.
  * rockfall has no val split -> we split its train 85/15 ourselves, and oversample
    the train part x4 (duplicate symlinks) so 3 hundred images are not drowned
    by 10k road images.

Output: data/datasets_slope/{images,labels}/{train,val} + slope.yaml
Run:    python cv_slope/training/prepare_slope_data.py
"""
import argparse
import os
import random
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RDD = ROOT / "data" / "rdd2022"
ROCK = ROOT / "data" / "rockfall"
OUT = ROOT / "data" / "datasets_slope"

NAMES = ["crack", "road_damage", "rockfall"]
RDD_REMAP = {0: 0, 1: 0, 2: 0, 3: 1}   # crack classes merge; pothole -> road_damage
ROCK_REMAP = {1: 2}                     # 'normal' (0) is dropped
IMG_EXT = (".jpg", ".jpeg", ".png", ".bmp")


def remap_label(src: Path, dst: Path, mapping: dict) -> bool:
    """Write dst with remapped class ids; returns False if no boxes survive."""
    lines = []
    for line in src.read_text().splitlines():
        parts = line.split()
        if len(parts) >= 5:
            cid = int(float(parts[0]))
            if cid in mapping:
                lines.append(" ".join([str(mapping[cid])] + parts[1:]))
    if not lines:
        return False
    dst.write_text("\n".join(lines) + "\n")
    return True


def find_image(images_dir: Path, stem: str):
    for ext in IMG_EXT:
        p = images_dir / (stem + ext)
        if p.exists():
            return p
    return None


def add_sample(img: Path, lbl: Path, split: str, name: str, mapping: dict) -> bool:
    """Symlink image + write remapped label under a unique name. True if kept."""
    lbl_dst = OUT / "labels" / split / (name + ".txt")
    if not remap_label(lbl, lbl_dst, mapping):
        return False
    img_dst = OUT / "images" / split / (name + img.suffix.lower())
    if not img_dst.exists():
        os.symlink(img, img_dst)
    return True


def collect(labels_dir: Path):
    return sorted(labels_dir.glob("*.txt"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rdd-train", type=int, default=10000, help="RDD train images to keep")
    ap.add_argument("--rdd-val", type=int, default=2000, help="RDD val images to keep")
    ap.add_argument("--rock-oversample", type=int, default=4, help="x duplication of rockfall train")
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()
    random.seed(args.seed)

    if OUT.exists():
        shutil.rmtree(OUT)
    for split in ("train", "val"):
        (OUT / "images" / split).mkdir(parents=True)
        (OUT / "labels" / split).mkdir(parents=True)

    # ---- RDD2022 train: keep every pothole image, random-fill the rest ----
    rdd_train_labels = collect(RDD / "train" / "labels")
    pothole = [l for l in rdd_train_labels
               if any(line.split()[0] == "3" for line in l.read_text().splitlines() if line.strip())]
    rest = [l for l in rdd_train_labels if l not in set(pothole)]
    random.shuffle(rest)
    chosen = pothole + rest[: max(0, args.rdd_train - len(pothole))]

    kept = 0
    for lbl in chosen:
        img = find_image(RDD / "train" / "images", lbl.stem)
        if img and add_sample(img, lbl, "train", f"rdd_{lbl.stem}", RDD_REMAP):
            kept += 1
    print(f"[rdd] train: kept {kept} of {len(chosen)} chosen ({len(pothole)} pothole imgs prioritized)")

    # ---- RDD2022 val subset ----
    rdd_val_labels = collect(RDD / "val" / "labels")
    random.shuffle(rdd_val_labels)
    kept = 0
    for lbl in rdd_val_labels:
        if kept >= args.rdd_val:
            break
        img = find_image(RDD / "val" / "images", lbl.stem)
        if img and add_sample(img, lbl, "val", f"rdd_{lbl.stem}", RDD_REMAP):
            kept += 1
    print(f"[rdd] val: kept {kept}")

    # ---- rockfall: 85/15 split of its only (train) folder, oversample train ----
    rock_labels = collect(ROCK / "train" / "labels")
    random.shuffle(rock_labels)
    n_val = max(1, int(len(rock_labels) * 0.15))
    rock_val, rock_train = rock_labels[:n_val], rock_labels[n_val:]

    kept = 0
    for lbl in rock_train:
        img = find_image(ROCK / "train" / "images", lbl.stem)
        if not img:
            continue
        for i in range(args.rock_oversample):
            if add_sample(img, lbl, "train", f"rock{i}_{lbl.stem}", ROCK_REMAP):
                kept += 1
    print(f"[rockfall] train: {kept} samples ({len(rock_train)} unique x{args.rock_oversample})")

    kept = 0
    for lbl in rock_val:
        img = find_image(ROCK / "train" / "images", lbl.stem)
        if img and add_sample(img, lbl, "val", f"rock_{lbl.stem}", ROCK_REMAP):
            kept += 1
    print(f"[rockfall] val: {kept}")

    # ---- yaml ----
    yaml_path = OUT / "slope.yaml"
    yaml_path.write_text(
        f"path: {OUT}\n"
        "train: images/train\n"
        "val: images/val\n"
        f"nc: {len(NAMES)}\n"
        f"names: {NAMES}\n"
    )

    # ---- summary ----
    from collections import Counter
    for split in ("train", "val"):
        counts = Counter()
        for lbl in (OUT / "labels" / split).glob("*.txt"):
            for line in lbl.read_text().splitlines():
                counts[int(line.split()[0])] += 1
        n_imgs = len(list((OUT / "images" / split).glob("*")))
        print(f"[{split}] {n_imgs} images | " +
              " ".join(f"{NAMES[i]}={counts.get(i, 0)}" for i in range(len(NAMES))))
    print(f"DONE -> {yaml_path}")


if __name__ == "__main__":
    main()
