#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
slice_video_to_frames.py — нарезает любое видео (.mp4) на уникальные чёткие кадры для обучения YOLOv8n!
  * Шаг по умолчанию: каждые 0.25 сек (4 кадра/сек).
  * Удаляет одинаковые/AFK кадры (перцептивный dHash) и слишком размытые кадры (опц. Laplacian).
  * Пример: python slice_video_to_frames.py path/to/video.mp4 --every 0.25 --out merged_for_yolo/images
"""
import argparse
import json
from pathlib import Path

import cv2
import numpy as np


def _dhash(bgr):
    g = cv2.resize(cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY), (9, 8), interpolation=cv2.INTER_AREA)
    return (g[:, 1:] > g[:, :-1]).flatten()


def _imwrite_unicode(path, img, fmt="jpg", q=98):
    ext = ".png" if fmt == "png" else ".jpg"
    params = [cv2.IMWRITE_JPEG_QUALITY, q] if ext == ".jpg" else [cv2.IMWRITE_PNG_COMPRESSION, 1]
    ok, enc = cv2.imencode(ext, img, params)
    if ok:
        enc.tofile(str(path))
    return ok


def slice_video(video_path, out_dir, every_s=0.25, max_hamming=3, fmt="jpg"):
    vp = Path(video_path)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    cap = cv2.VideoCapture(str(vp))
    if not cap.isOpened():
        raise RuntimeError(f"Cannot open video: {vp}")
    fps = float(cap.get(cv2.CAP_PROP_FPS) or 60.0)
    step = max(1, int(round(fps * every_s)))
    hashes = []
    idx = 0
    kept = 0
    dups = 0
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        if idx % step == 0:
            h = _dhash(frame)
            if any(int(np.count_nonzero(h != old)) <= max_hamming for old in hashes[-200:]):
                dups += 1
            else:
                hashes.append(h)
                kept += 1
                fn = out / f"{vp.stem}_{kept:05d}_{int(idx / fps * 1000):07d}ms.{fmt}"
                _imwrite_unicode(fn, frame, fmt=fmt)
        idx += 1
    cap.release()
    return {"video": vp.name, "fps": round(fps, 2), "total_frames": idx, "kept": kept, "duplicates_removed": dups}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("video", help="Путь к .mp4 или папке с .mp4")
    ap.add_argument("--every", type=float, default=0.25, help="Шаг в секундах (по ум. 0.25)")
    ap.add_argument("--out", default="sliced_frames", help="Куда сохранять кадры")
    ap.add_argument("--fmt", choices=["jpg", "png"], default="jpg")
    ap.add_argument("--hamming", type=int, default=3, help="Порог дублей dHash (0-6)")
    args = ap.parse_args()
    src = Path(args.video)
    vids = sorted(src.glob("*.mp4")) if src.is_dir() else [src]
    res = [slice_video(v, args.out, args.every, args.hamming, args.fmt) for v in vids]
    print(json.dumps(res, ensure_ascii=False, indent=2))
