#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
slice_video_to_frames.py — нарезает любое видео (.mp4) на уникальные чёткие кадры для YOLO!
  * Автоматически учитывает реальный FPS из соседнего manifest.json (video_frames / duration_s),
    чтобы интервал --every совпадал с реальными секундами игры.
  * Удаляет одинаковые/AFK кадры (перцептивный dHash) и размытые кадры (Laplacian variance).
  * Поддерживает лимит --max-frames (равномерно выбирает бюджет из всего видео!).
  * Пример: python slice_video_to_frames.py path/to/video.mp4 --every 0.5 --max-frames 300 --out out_imgs
"""
import argparse
import json
from pathlib import Path

import cv2
import numpy as np


def _dhash(bgr):
    g = cv2.resize(cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY), (9, 8), interpolation=cv2.INTER_AREA)
    return (g[:, 1:] > g[:, :-1]).flatten()


def _blur_score(bgr):
    g = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    return float(cv2.Laplacian(g, cv2.CV_64F).var())


def _imwrite_unicode(path, img, fmt="jpg", q=92):
    ext = ".png" if fmt == "png" else ".jpg"
    params = [cv2.IMWRITE_JPEG_QUALITY, int(max(70, min(100, q)))] if ext == ".jpg" else [cv2.IMWRITE_PNG_COMPRESSION, 1]
    ok, enc = cv2.imencode(ext, img, params)
    if ok:
        enc.tofile(str(path))
    return ok


def detect_effective_fps(video_path, cap_fps):
    """Читает реальный FPS из manifest.json рядом с видео, если он есть."""
    mp = Path(video_path).parent / "manifest.json"
    if mp.exists():
        try:
            m = json.loads(mp.read_text(encoding="utf-8"))
            dur = float(m.get("duration_s", 0.0) or 0.0)
            vf = int(m.get("video_frames", 0) or 0)
            if dur > 1.0 and vf > 5:
                return max(1.0, vf / dur), True
        except Exception:
            pass
    return float(cap_fps or 30.0), False


def slice_video(video_path, out_dir, every_s=0.5, max_hamming=3, fmt="jpg", jpg_quality=92, max_frames=0, min_blur=0.0):
    vp = Path(video_path)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    cap = cv2.VideoCapture(str(vp))
    if not cap.isOpened():
        raise RuntimeError(f"Cannot open video: {vp}")
    cap_fps = float(cap.get(cv2.CAP_PROP_FPS) or 60.0)
    total_est = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    eff_fps, from_manifest = detect_effective_fps(vp, cap_fps)

    step = max(1, int(round(eff_fps * every_s)))
    if max_frames > 0 and total_est > 0:
        # Растягиваем шаг так, чтобы равномерно покрыть всё видео с запасом на отсев дублей
        target_step = max(1, int(total_est // max(1, int(max_frames * 1.25))))
        step = max(step, target_step)

    hashes = []
    idx = 0
    kept = 0
    dups = 0
    blurry = 0
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        if idx % step == 0:
            if max_frames > 0 and kept >= max_frames:
                break
            if min_blur > 0.0 and _blur_score(frame) < min_blur:
                blurry += 1
            else:
                h = _dhash(frame)
                if any(int(np.count_nonzero(h != old)) <= max_hamming for old in hashes[-250:]):
                    dups += 1
                else:
                    hashes.append(h)
                    kept += 1
                    ts_ms = int(idx / eff_fps * 1000)
                    fn = out / f"{vp.stem}_{kept:05d}_{ts_ms:07d}ms.{fmt}"
                    _imwrite_unicode(fn, frame, fmt=fmt, q=jpg_quality)
        idx += 1
    cap.release()
    return {
        "video": vp.name,
        "container_fps": round(cap_fps, 2),
        "effective_fps": round(eff_fps, 2),
        "fps_from_manifest": from_manifest,
        "step_frames": step,
        "total_frames_scanned": idx,
        "kept": kept,
        "duplicates_removed": dups,
        "blurry_removed": blurry,
    }


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("video", help="Путь к .mp4 или папке с .mp4")
    ap.add_argument("--every", type=float, default=0.5, help="Шаг в реальных секундах (по ум. 0.5)")
    ap.add_argument("--max-frames", type=int, default=0, help="Лимит кадров на видео (0 = без лимита)")
    ap.add_argument("--min-blur", type=float, default=0.0, help="Мин. резкость Laplacian (0 = выкл)")
    ap.add_argument("--out", default="sliced_frames", help="Куда сохранять кадры")
    ap.add_argument("--fmt", choices=["jpg", "png"], default="jpg")
    ap.add_argument("--jpg-quality", type=int, default=92)
    ap.add_argument("--hamming", type=int, default=3, help="Порог дублей dHash (0-6)")
    args = ap.parse_args()
    src = Path(args.video)
    vids = sorted(src.glob("*.mp4")) if src.is_dir() else [src]
    res = [
        slice_video(
            v,
            args.out,
            every_s=args.every,
            max_hamming=args.hamming,
            fmt=args.fmt,
            jpg_quality=args.jpg_quality,
            max_frames=args.max_frames,
            min_blur=args.min_blur,
        )
        for v in vids
    ]
    print(json.dumps(res, ensure_ascii=False, indent=2))
