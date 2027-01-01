#!/usr/bin/env python3
"""Compare a candidate image with a reference and show where they differ most."""
import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image

THRESHOLD = 12  # colour steps out of 255; smaller changes are usually antialiasing


def load(path):
    image = Image.open(path).convert("RGBA")
    flat = Image.new("RGBA", image.size, "white")
    return Image.alpha_composite(flat, image).convert("RGB")


def crop(image, dy, dx):
    """The part of the image that overlaps itself after moving by (dy, dx)."""
    height, width = image.shape[:2]
    return image[max(0, dy):height + min(0, dy), max(0, dx):width + min(0, dx)]


def find_shift(ref, cand):
    """Return (dy, dx) when moving the whole candidate explains most of the difference."""
    a, b = ref.mean(axis=2), cand.mean(axis=2)
    spectrum = np.fft.rfft2(b - b.mean()) * np.conj(np.fft.rfft2(a - a.mean()))
    peak = np.fft.irfft2(spectrum / (np.abs(spectrum) + 1e-9), s=a.shape)
    dy, dx = (int(v) for v in np.unravel_index(peak.argmax(), a.shape))
    height, width = a.shape
    dy, dx = dy - height if dy > height // 2 else dy, dx - width if dx > width // 2 else dx
    if (dy, dx) == (0, 0) or abs(dy) > height * 0.1 or abs(dx) > width * 0.1:
        return 0, 0
    before = np.abs(ref - cand).mean()
    after = np.abs(crop(ref, -dy, -dx) - crop(cand, dy, dx)).mean()
    return (dy, dx) if after < before * 0.5 else (0, 0)


def find_spots(delta, block):
    """Group changed pixels into boxes, so one missing letter is not lost in the average."""
    changed = delta > THRESHOLD
    height, width = changed.shape
    rows, cols = -(-height // block), -(-width // block)
    padded = np.zeros((rows * block, cols * block), dtype=bool)
    padded[:height, :width] = changed
    hot = padded.reshape(rows, block, cols, block).any(axis=(1, 3))
    spots = []
    for start in zip(*np.nonzero(hot)):
        if not hot[start]:
            continue
        hot[start] = False
        stack, cells = [start], []
        while stack:
            r, c = stack.pop()
            cells.append((r, c))
            for near in ((r + i, c + j) for i in (-1, 0, 1) for j in (-1, 0, 1)):
                if 0 <= near[0] < rows and 0 <= near[1] < cols and hot[near]:
                    hot[near] = False
                    stack.append(near)
        mask = np.zeros((rows, cols), dtype=bool)
        mask[tuple(zip(*cells))] = True
        inside = changed & mask.repeat(block, 0).repeat(block, 1)[:height, :width]
        ys, xs = np.nonzero(inside)
        spots.append({"box": [int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1],
                      "changed_pixels": int(len(ys)),
                      "strength_percent": round(float(delta[inside].mean()) / 255 * 100, 1)})
    spots.sort(key=lambda spot: -spot["changed_pixels"] * spot["strength_percent"])
    return spots


def compare(reference, candidate, block):
    ref = np.asarray(reference, dtype=np.int16)
    cand = np.asarray(candidate, dtype=np.int16)
    delta = np.abs(ref - cand).max(axis=2)
    dy, dx = find_shift(ref, cand)
    result = {"mean_difference_percent": round(float(delta.mean()) / 255 * 100, 3),
              "changed_pixels_percent": round(float((delta > THRESHOLD).mean()) * 100, 3),
              "differing_pixels": int((delta > 0).sum()),
              "largest_difference": int(delta.max())}
    aligned = delta
    if (dy, dx) != (0, 0):
        aligned = np.abs(crop(ref, -dy, -dx) - crop(cand, dy, dx)).max(axis=2)
        result["shift_pixels"] = {"right": dx, "down": dy}
        result["mean_difference_after_alignment_percent"] = round(float(aligned.mean()) / 255 * 100, 3)
    spots = find_spots(aligned, block)
    for spot in spots:  # report boxes in reference coordinates
        spot["box"] = [v + o for v, o in zip(spot["box"], [max(0, -dx), max(0, -dy)] * 2)]
    result.update(spot_count=len(spots), spots=spots[:10])
    return delta, result


def zoom_sheet(reference, candidate, spots, shift):
    """Enlarged pairs, reference left and candidate right: small faults vanish in a full view."""
    pairs = []
    for spot in spots[:5]:
        x0, y0, x1, y1 = spot["box"]
        side = max(x1 - x0, y1 - y0, 40) + 24
        left, top = (x0 + x1 - side) // 2, (y0 + y1 - side) // 2
        pair = Image.new("RGB", (810, 400), "white")
        for index, (image, move) in enumerate(((reference, (0, 0)), (candidate, shift))):
            area = Image.new("RGB", (side, side), "#888888")  # grey marks what lies outside the image
            area.paste(image, (-left - move[0], -top - move[1]))
            method = Image.Resampling.NEAREST if side < 400 else Image.Resampling.LANCZOS
            pair.paste(area.resize((400, 400), method), (index * 410, 0))
        pairs.append(pair)
    sheet = Image.new("RGB", (810, len(pairs) * 410 - 10), "white")
    for index, pair in enumerate(pairs):
        sheet.paste(pair, (0, index * 410))
    return sheet


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--out", type=Path, help="三联图保存位置")
    parser.add_argument("--block", type=int, default=12, help="相距多近的差异算同一处，单位像素")
    parser.add_argument("--fail-above", type=float,
                        help="平均差异超过这个比例时以状态码 1 退出，取值 0 到 1，例如 0.02 表示 2%%")
    args = parser.parse_args()
    if args.block < 1:
        parser.error("--block 至少为 1")
    reference, candidate = load(args.reference), load(args.candidate)
    result = {"reference_size": list(reference.size), "candidate_size": list(candidate.size)}
    if reference.size != candidate.size:
        result["warning"] = "尺寸不同，已缩放当前图再比较；请用相同尺寸重新截图"
        candidate = candidate.resize(reference.size, Image.Resampling.LANCZOS)
    delta, stats = compare(reference, candidate, args.block)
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
        zoom = args.out.with_name(args.out.stem + "-zoom.png")
        zoom.unlink(missing_ok=True)  # never leave an older round's crops behind
        if result["spots"]:
            moved = result.get("shift_pixels", {"right": 0, "down": 0})
            zoom_sheet(reference, candidate, result["spots"], (moved["right"], moved["down"])).save(zoom)
            result["zoom"] = str(zoom)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if args.fail_above is not None and result["mean_difference_percent"] > args.fail_above:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
