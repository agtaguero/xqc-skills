#!/usr/bin/env python3
"""Sample timestamped frames from a video link or file."""
import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


def seconds(text):
    if not re.fullmatch(r"(\d+:){0,2}\d+(\.\d+)?", text):
        raise argparse.ArgumentTypeError(f"看不懂时间 {text}，用 83.5 或 1:23.5")
    total = 0.0
    for part in text.split(":"):
        total = total * 60 + float(part)
    return total


def stamp(value):
    minutes, rest = divmod(round(value, 2), 60)
    hours, minutes = divmod(int(minutes), 60)
    return (f"{hours}:{minutes:02d}" if hours else f"{minutes}") + f":{rest:05.2f}"


def need(tool):
    if not shutil.which(tool):
        sys.exit(f"缺少 {tool}，请先安装")


def run(command):
    result = subprocess.run([str(part) for part in command], capture_output=True, text=True)
    if result.returncode:
        lines = result.stderr.strip().splitlines()
        sys.exit(f"{command[0]} 出错: " + "\n".join(lines[-3:]))
    return result


def download(url, folder):
    need("yt-dlp")
    # "--" keeps a strange link from being read as an option.
    base = ["yt-dlp", "--no-playlist", "--no-warnings", "-o", str(folder / "video.%(ext)s")]
    run([*base, "-f", "bv*[height<=1080]+ba/b[height<=1080]/b", "--merge-output-format", "mp4", "--", url])
    # Captions are a bonus: a missing track or a rate limit must not lose the video.
    subprocess.run([*base, "--skip-download", "--write-subs", "--write-auto-subs",
                    "--sub-langs", "zh-Hans,zh,en,.*-orig", "--", url], capture_output=True)
    videos = [p for p in folder.glob("video.*") if p.suffix in (".mp4", ".mkv", ".webm", ".mov")]
    if not videos:
        sys.exit("下载结束，但没有找到视频文件")
    return videos[0]


def duration_of(video):
    shown = json.loads(run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                            "format=duration:stream=width,height", "-of", "json", video]).stdout)
    if not shown.get("streams") or "duration" not in shown.get("format", {}):
        sys.exit("这个文件里没有可读的视频画面")
    return float(shown["format"]["duration"])


def scene_times(video, start, end):
    result = run(["ffmpeg", "-hide_banner", "-ss", start, "-t", end - start, "-i", video, "-an",
                  "-vf", "scale=320:-2,select='gt(scene,0.3)',showinfo", "-f", "null", "-"])
    found = re.findall(r"pts_time:([\d.]+)", result.stderr)
    # A hair after the cut, so rounding cannot land on the previous shot.
    return [start] + [round(start + float(t) + 0.05, 2) for t in found if start + float(t) + 0.05 < end]


def contact_sheet(frames, target):
    columns = min(4, len(frames))
    with Image.open(frames[0]["file"]) as first:
        cell = (480, max(1, round(first.height * 480 / first.width)))
    rows = -(-len(frames) // columns)
    sheet = Image.new("RGB", (columns * cell[0], rows * cell[1]))
    draw = ImageDraw.Draw(sheet)
    font = ImageFont.load_default(size=22)
    for index, frame in enumerate(frames):
        x, y = index % columns * cell[0], index // columns * cell[1]
        with Image.open(frame["file"]) as image:
            sheet.paste(image.convert("RGB").resize(cell), (x, y))
        box = draw.textbbox((x + 8, y + 6), frame["time"], font=font)
        draw.rectangle((box[0] - 6, box[1] - 5, box[2] + 6, box[3] + 5), fill="black")
        draw.text((x + 8, y + 6), frame["time"], fill="white", font=font)
    sheet.save(target, quality=88)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", help="视频链接或本地文件")
    parser.add_argument("--out", type=Path, default=Path("observe"))
    parser.add_argument("--start", type=seconds, default=0.0)
    parser.add_argument("--end", type=seconds)
    parser.add_argument("--count", type=int, default=12, help="最多截几帧")
    parser.add_argument("--width", type=int, default=1280, help="单帧最大宽度")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--at", type=seconds, nargs="+", help="指定时间点")
    mode.add_argument("--scenes", action="store_true", help="在镜头切换处截帧")
    args = parser.parse_args()
    if not 1 <= args.count <= 100 or args.width < 16:
        parser.error("--count 要在 1 到 100 之间，--width 至少 16")
    need("ffmpeg")
    need("ffprobe")
    is_link = re.match(r"https?://", args.source)
    if not is_link and not Path(args.source).is_file():
        sys.exit(f"不是 http(s) 链接，也找不到这个文件: {args.source}")
    args.out.mkdir(parents=True, exist_ok=True)
    video = download(args.source, args.out) if is_link else Path(args.source)
    length = duration_of(video)
    end = min(args.end or length, length)
    if args.start >= end:
        sys.exit(f"时间范围不对，视频长 {stamp(length)}")
    result = {"video": str(video.resolve()), "duration": stamp(length)}
    if args.at:
        times = args.at
        if max(times) >= length:
            sys.exit(f"时间点超出视频长度 {stamp(length)}")
    elif args.scenes:
        times = scene_times(video, args.start, end)
        result["scene_count"] = len(times)
        if len(times) > args.count:
            times = [times[i * len(times) // args.count] for i in range(args.count)]
    else:
        step = (end - args.start) / args.count
        times = [args.start + step * (i + 0.5) for i in range(args.count)]
    for old in args.out.glob("frame-*.jpg"):
        old.unlink()
    frames = []
    for index, moment in enumerate(times):
        target = args.out / f"frame-{index + 1:03d}.jpg"
        run(["ffmpeg", "-v", "error", "-y", "-ss", f"{moment:.3f}", "-i", video, "-frames:v", 1,
             "-vf", f"scale='min({args.width},iw)':-2", "-q:v", 2, target])
        if target.is_file():
            frames.append({"seconds": round(moment, 2), "time": stamp(moment), "file": str(target.resolve())})
    if not frames:
        sys.exit("一帧都没截到")
    sheet = args.out / "sheet.jpg"
    contact_sheet(frames, sheet)
    result.update(contact_sheet=str(sheet.resolve()), frames=frames)
    captions = [str(p.resolve()) for p in sorted(args.out.glob("video.*.vtt"))] if is_link else []
    result["captions"] = captions
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
