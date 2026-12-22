#!/usr/bin/env python3
"""Compare a candidate image with a reference and show where they differ most."""
import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image


def load(path):
    image = Image.open(path).convert("RGBA")
    flat = Image.new("RGBA", image.size, "white")
    return Image.alpha_composite(flat, image).convert("RGB")


def compare(reference, candidate, grid):
    ref = np.asarray(reference, dtype=np.int16)
    cand = np.asarray(candidate, dtype=np.int16)
    delta = np.abs(ref - cand).max(axis=2)
    height, width = delta.shape
    rows, cols = min(grid, height), min(grid, width)
    ys = np.linspace(0, height, rows + 1, dtype=int)
    xs = np.linspace(0, width, cols + 1, dtype=int)
    cells = []
    for r in range(rows):
        for c in range(cols):
            mean = float(delta[ys[r]:ys[r + 1], xs[c]:xs[c + 1]].mean()) / 255 * 100
            if mean > 0:
                cells.append({"box": [int(xs[c]), int(ys[r]), int(xs[c + 1]), int(ys[r + 1])],
                              "difference_percent": round(mean, 2)})
    cells.sort(key=lambda cell: -cell["difference_percent"])
    return delta, {
        "mean_difference_percent": round(float(delta.mean()) / 255 * 100, 3),
        "changed_pixels_percent": round(float((delta > 16).mean()) * 100, 3),
        "worst_regions": cells[:5],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--out", type=Path, help="三联图保存位置")
    parser.add_argument("--grid", type=int, default=8)
    args = parser.parse_args()
    if args.grid < 1:
        parser.error("--grid 至少为 1")
    reference, candidate = load(args.reference), load(args.candidate)
    result = {"reference_size": list(reference.size), "candidate_size": list(candidate.size)}
    if reference.size != candidate.size:
        result["warning"] = "尺寸不同，已缩放当前图再比较；请用相同尺寸重新截图"
        candidate = candidate.resize(reference.size, Image.Resampling.LANCZOS)
    delta, stats = compare(reference, candidate, args.grid)
    result.update(stats)
    if args.out:
        level = np.clip(delta * 3, 0, 255).astype(np.uint8)
        heat = np.stack([level, level // 3, np.zeros_like(level)], axis=2)
        width, height = reference.size
        sheet = Image.new("RGB", (width * 3 + 20, height), "white")
        for index, image in enumerate((reference, candidate, Image.fromarray(heat))):
            sheet.paste(image, (index * (width + 10), 0))
        args.out.parent.mkdir(parents=True, exist_ok=True)
        sheet.save(args.out)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
