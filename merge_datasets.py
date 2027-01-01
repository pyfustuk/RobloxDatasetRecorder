#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
merge_datasets.py — объединяет все пакеты (.zip и папки), присланные помощниками в incoming/,
плюс локальные сессии из sessions/, в одну чистую папку merged_for_yolo/ для обучения YOLOv8n!
  * Распаковывает ZIP-архивы безопасно (защита от path traversal).
  * Удаляет битые и почти одинаковые кадры (перцептивный хэш dHash).
  * Сохраняет единый индекс index.jsonl (источник, ник, тег, путь) и сводку stats.json.
"""
import json
from pathlib import Path
import shutil
import zipfile

import cv2
import numpy as np

BASE_DIR = Path(__file__).resolve().parent


def _imread_unicode(path):
    buf = np.fromfile(str(path), dtype=np.uint8)
    return cv2.imdecode(buf, cv2.IMREAD_COLOR) if buf.size else None


def _dhash(bgr):
    g = cv2.resize(cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY), (9, 8), interpolation=cv2.INTER_AREA)
    return (g[:, 1:] > g[:, :-1]).flatten()


def _safe_extract_zip(zip_path, dst_root):
    dst_root = dst_root.resolve()
    with zipfile.ZipFile(zip_path, "r") as zf:
        for member in zf.infolist():
            target = (dst_root / member.filename).resolve()
            if not str(target).startswith(str(dst_root)):
                continue
            if member.is_dir():
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(member) as src, target.open("wb") as dst:
                    shutil.copyfileobj(src, dst)


def merge_all(base_dir=BASE_DIR, include_local_sessions=True, max_hamming_dup=3):
    base_dir = Path(base_dir)
    incoming_dir = base_dir / "incoming"
    sessions_dir = base_dir / "sessions"
    work_unzip = base_dir / "_unpacked_tmp"
    out_dir = base_dir / "merged_for_yolo"
    out_imgs = out_dir / "images"
    out_imgs.mkdir(parents=True, exist_ok=True)
    incoming_dir.mkdir(exist_ok=True)

    # 1) Распаковываем все .zip из incoming/
    sources = []
    if work_unzip.exists():
        shutil.rmtree(work_unzip, ignore_errors=True)
    for zp in sorted(incoming_dir.glob("*.zip")):
        sub = work_unzip / zp.stem
        sub.mkdir(parents=True, exist_ok=True)
        try:
            _safe_extract_zip(zp, sub)
            sources.append(sub)
        except Exception as exc:
            print(f"[SKIP BAD ZIP] {zp.name}: {exc}")

    # Добавляем распакованные папки из incoming/ и локальные sessions/
    for p in sorted(incoming_dir.iterdir()):
        if p.is_dir():
            sources.append(p)
    if include_local_sessions and sessions_dir.exists():
        for p in sorted(sessions_dir.iterdir()):
            if p.is_dir() and not p.name.startswith("_"):
                sources.append(p)

    # Находим все папки frames/ с manifest.json
    session_dirs = []
    seen = set()
    for root in sources:
        for mf in root.rglob("manifest.json"):
            sd = mf.parent.resolve()
            if sd not in seen and (sd / "frames").exists():
                seen.add(sd)
                session_dirs.append(sd)

    hashes = []
    kept = 0
    dups = 0
    bad = 0
    by_tag = {}
    by_nick = {}
    index_lines = []

    for sd in sorted(session_dirs):
        try:
            manifest = json.loads((sd / "manifest.json").read_text(encoding="utf-8"))
        except Exception:
            manifest = {}
        tag = str(manifest.get("tag", "unknown"))
        nick = str(manifest.get("nick", "unknown"))
        fdir = sd / "frames"
        imgs = sorted([p for p in fdir.iterdir() if p.suffix.lower() in (".jpg", ".jpeg", ".png")])
        for fp in imgs:
            img = _imread_unicode(fp)
            if img is None or img.size == 0:
                bad += 1
                continue
            h = _dhash(img)
            # Дедупликация похожих кадров между всеми помощниками
            if any(int(np.count_nonzero(h != old_h)) <= max_hamming_dup for old_h in hashes[-600:]):
                dups += 1
                continue
            hashes.append(h)
            kept += 1
            out_name = f"{kept:06d}_{tag}_{nick}{fp.suffix.lower()}"
            shutil.copy2(fp, out_imgs / out_name)
            by_tag[tag] = by_tag.get(tag, 0) + 1
            by_nick[nick] = by_nick.get(nick, 0) + 1
            index_lines.append(json.dumps({
                "file": f"images/{out_name}",
                "source_session": sd.name,
                "source_file": fp.name,
                "tag": tag,
                "nick": nick,
                "is_manual": fp.name.startswith("manual_"),
                "w": int(img.shape[1]),
                "h": int(img.shape[0]),
            }, ensure_ascii=False))

    (out_dir / "index.jsonl").write_text("\n".join(index_lines), encoding="utf-8")
    stats = {
        "sessions_found": len(session_dirs),
        "images_kept": kept,
        "duplicates_removed": dups,
        "corrupt_skipped": bad,
        "by_tag": by_tag,
        "by_nick": by_nick,
    }
    (out_dir / "stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")
    if work_unzip.exists():
        shutil.rmtree(work_unzip, ignore_errors=True)
    return stats


if __name__ == "__main__":
    st = merge_all()
    print(json.dumps(st, ensure_ascii=False, indent=2))
