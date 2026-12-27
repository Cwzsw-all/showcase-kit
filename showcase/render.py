"""命令行入口：静帧 / 预览 / 成片 / QA 拼图。

用法：
  python -m showcase.render --deck decks/debao-intro.json --mode stills
  python -m showcase.render --deck decks/debao-intro.json --mode preview
  python -m showcase.render --deck decks/debao-intro.json --mode full
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
_SCENE = None

DEFAULT_STILL_TIMES = [0.8, 1.8, 2.3, 2.8, 3.9, 4.7, 5.2, 5.7, 7.2, 8.6, 9.1, 9.8, 10.9, 11.9, 12.3, 14.0]


def _init_worker(deck_path: str, width: int, height: int):
    global _SCENE
    from .config import load_deck
    from .scenes import build_scene
    _SCENE = build_scene(load_deck(deck_path), width, height)


def _render_task(task):
    idx, t, path = task
    img = _SCENE.frame(t, idx)
    Image.fromarray(img).save(path, compress_level=1)
    return idx


def _encode(frames_dir: Path, fps: int, out_mp4: Path, crf: int = 18, preset: str = "medium"):
    import imageio_ffmpeg
    exe = imageio_ffmpeg.get_ffmpeg_exe()
    cmd = [
        exe, "-y", "-hide_banner", "-loglevel", "error",
        "-framerate", str(fps),
        "-i", str(frames_dir / "f%04d.png"),
        "-c:v", "libx264", "-preset", preset, "-crf", str(crf),
        "-pix_fmt", "yuv420p", "-movflags", "+faststart",
        str(out_mp4),
    ]
    subprocess.run(cmd, check=True)
    return out_mp4


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def cmd_stills(args, deck):
    from .config import load_deck
    from .scenes import build_scene
    from .qa import contact_sheet
    W, H = args.width or deck["resolution"][0], args.height or deck["resolution"][1]
    scene = build_scene(deck, W, H)
    times = [float(x) for x in args.times.split(",")] if args.times else DEFAULT_STILL_TIMES
    out_dir = ROOT / "out" / "stills"
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    t0 = time.perf_counter()
    for t in times:
        img = scene.frame(t, int(round(t * deck["fps"])))
        p = out_dir / f"{deck['id']}-t{t:05.2f}.png"
        Image.fromarray(img).save(p, compress_level=1)
        paths.append(p)
        print(f"still t={t:.2f}s -> {p.name} ({time.perf_counter() - t0:.1f}s)")
    sheet = ROOT / "out" / "contact-sheet.png"
    contact_sheet(paths, sheet, cols=4, thumb_w=480)
    print(f"contact sheet -> {sheet}")
    return paths


def cmd_video(args, deck, mode: str):
    from .config import load_deck
    from .qa import contact_sheet
    from multiprocessing import Pool

    if mode == "preview":
        W, H = deck.get("preview_resolution", [960, 540])
        fps = max(12, deck["fps"] // 2)
        crf = 23
        preset = "medium"
        suffix = "preview"
    else:
        W, H = deck["resolution"]
        fps = deck["fps"]
        crf = 17
        preset = "medium"
        suffix = "1080p"
    if args.width:
        W = args.width
    if args.height:
        H = args.height
    if args.fps:
        fps = args.fps
    if mode == "full" and W >= 3840:
        suffix = "4k"
        crf = 19
        preset = "fast"

    duration = float(deck["duration"])
    n_frames = int(round(duration * fps))
    frames_dir = ROOT / "out" / f"frames-{deck['id']}-{suffix}"
    if frames_dir.exists():
        shutil.rmtree(frames_dir)
    frames_dir.mkdir(parents=True, exist_ok=True)
    workers = args.workers or max(1, min(8, (getattr(__import__("os"), "cpu_count", lambda: 4)() or 4)))
    tasks = [(i, i / fps, str(frames_dir / f"f{i:04d}.png")) for i in range(n_frames)]
    print(f"[{mode}] {W}x{H} @ {fps}fps, frames={n_frames}, workers={workers}")
    t0 = time.perf_counter()
    done = 0
    with Pool(processes=workers, initializer=_init_worker, initargs=(deck["_path"], W, H)) as pool:
        for _ in pool.imap_unordered(_render_task, tasks, chunksize=max(1, n_frames // (workers * 8) or 1)):
            done += 1
            if done % 30 == 0 or done == n_frames:
                el = time.perf_counter() - t0
                print(f"  frames {done}/{n_frames}  elapsed={el:.1f}s  ({done / max(el, 1e-6):.1f} fps)")
    out_mp4 = ROOT / "out" / f"{deck['id']}-{suffix}.mp4"
    _encode(frames_dir, fps, out_mp4, crf=crf, preset=preset)
    print(f"encoded -> {out_mp4}  ({out_mp4.stat().st_size / 1e6:.2f} MB)")

    # QA 拼图（仅成片模式写出，避免预览覆盖关键帧目录）
    if mode == "full":
        picks = [min(n_frames - 1, int(round(t * fps))) for t in DEFAULT_STILL_TIMES]
        picks = [p for p in dict.fromkeys(picks) if 0 <= p < n_frames]
        still_paths = []
        still_dir = ROOT / "out" / f"keyframes-{deck['id']}"
        if still_dir.exists():
            shutil.rmtree(still_dir, ignore_errors=True)
        still_dir.mkdir(parents=True, exist_ok=True)
        for p in picks:
            src = frames_dir / f"f{p:04d}.png"
            if src.exists():
                dst = still_dir / f"t{p / fps:05.2f}s.png"
                shutil.copyfile(src, dst)
                still_paths.append(dst)
        if still_paths:
            contact_sheet(still_paths, ROOT / "out" / f"{deck['id']}-contact-sheet.png", cols=4, thumb_w=480)

    # poster：成片模式取当前分辨率成片帧；预览模式单独渲染 1080p 封面
    poster_t = float(deck.get("poster_time", 4.85))
    full_w, full_h = deck["resolution"]
    if mode == "full":
        poster_name = f"{deck['id']}-poster-4k.png" if H > 1080 else f"{deck['id']}-poster.png"
        poster_path = ROOT / "out" / poster_name
        idx = min(n_frames - 1, int(round(poster_t * fps)))
        src = frames_dir / f"f{idx:04d}.png"
        if src.exists():
            shutil.copyfile(src, poster_path)
    else:
        poster_path = ROOT / "out" / f"{deck['id']}-poster.png"
        _init_worker(deck["_path"], full_w, full_h)
        full_fps = int(deck["fps"])
        idx = int(round(poster_t * full_fps))
        img = _SCENE.frame(idx / full_fps, idx)
        Image.fromarray(img).save(poster_path, compress_level=1)

    manifest = {
        "deck": deck["id"],
        "title": deck["title"],
        "mode": mode,
        "width": W,
        "height": H,
        "fps": fps,
        "frames": n_frames,
        "duration": duration,
        "seed": deck.get("seed"),
        "video": str(out_mp4.relative_to(ROOT)).replace("\\", "/"),
        "poster": str(poster_path.relative_to(ROOT)).replace("\\", "/"),
        "poster_sha256": _sha256(poster_path) if poster_path.exists() else None,
        "render_seconds": round(time.perf_counter() - t0, 1),
    }
    (ROOT / "out" / f"{deck['id']}-{suffix}.manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    if not args.keep_frames:
        shutil.rmtree(frames_dir, ignore_errors=True)
    print(f"poster -> {poster_path}")
    return out_mp4


def main(argv=None):
    ap = argparse.ArgumentParser(description="showcase-kit 演示片头渲染器")
    ap.add_argument("--deck", default="decks/debao-intro.json")
    ap.add_argument("--mode", choices=["stills", "preview", "full"], default="stills")
    ap.add_argument("--times", default=None, help="静帧时间点，逗号分隔（仅 stills 模式）")
    ap.add_argument("--width", type=int, default=None)
    ap.add_argument("--height", type=int, default=None)
    ap.add_argument("--fps", type=int, default=None)
    ap.add_argument("--workers", type=int, default=None)
    ap.add_argument("--keep-frames", action="store_true")
    args = ap.parse_args(argv)

    from .config import load_deck
    deck = load_deck(args.deck)
    if args.mode == "stills":
        cmd_stills(args, deck)
    else:
        cmd_video(args, deck, args.mode)


if __name__ == "__main__":
    main()
