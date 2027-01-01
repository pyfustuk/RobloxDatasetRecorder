# -*- coding: utf-8 -*-
"""
updater.py — безопасное автообновление RobloxDatasetRecorder с GitHub.
  * Проверяет version.json на github.com/pyfustuk/RobloxDatasetRecorder.
  * Скачивает архив ветки main, проверяет синтаксис ВСЕХ .py через py_compile,
    сохраняет бэкап в _backup_before_update/ и обновляет ТОЛЬКО файлы программы
    (config.json, sessions/, exports/, incoming/, merged_for_yolo/ НЕ трогаются!).
  * При любой ошибке автоматически откатывает резервную копию.
"""
import io
import json
from pathlib import Path
import py_compile
import shutil
import subprocess
import tempfile
import urllib.request
import zipfile

REPO = "pyfustuk/RobloxDatasetRecorder"
BRANCH = "main"
VERSION_URL = f"https://raw.githubusercontent.com/{REPO}/{BRANCH}/version.json"
ZIP_URL = f"https://github.com/{REPO}/archive/refs/heads/{BRANCH}.zip"

# Только безопасный белый список файлов программы
UPDATE_ALLOW_EXTS = {".py", ".vbs", ".bat", ".ps1", ".md", ".json"}
PROTECTED_NAMES = {"config.json"}
PROTECTED_DIRS = {"sessions", "exports", "incoming", "merged_for_yolo", "_backup_before_update", ".git", "__pycache__"}


def _parse_ver(v):
    parts = []
    for tok in str(v or "0").strip().lstrip("v").split("."):
        try:
            parts.append(int(tok))
        except Exception:
            parts.append(0)
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts[:3])


def get_local_version(base_dir):
    vp = Path(base_dir) / "version.json"
    if not vp.exists():
        return "0.0.0"
    try:
        return str(json.loads(vp.read_text(encoding="utf-8")).get("version", "0.0.0"))
    except Exception:
        return "0.0.0"


def check_for_update(base_dir, timeout_s=8):
    """
    Возвращает dict:
      {"ok": bool, "has_update": bool, "local": str, "remote": str, "notes": str, "error": str}
    """
    local_v = get_local_version(base_dir)
    try:
        req = urllib.request.Request(VERSION_URL, headers={"User-Agent": "RobloxDatasetRecorder-Updater", "Cache-Control": "no-cache"})
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        remote_v = str(data.get("version", "0.0.0"))
        notes = str(data.get("notes", ""))
        return {
            "ok": True,
            "has_update": _parse_ver(remote_v) > _parse_ver(local_v),
            "local": local_v,
            "remote": remote_v,
            "notes": notes,
            "error": "",
        }
    except Exception as exc:
        return {"ok": False, "has_update": False, "local": local_v, "remote": local_v, "notes": "", "error": str(exc)}


def apply_update(base_dir, on_status=None):
    """
    Скачивает main.zip с GitHub, проверяет синтаксис, делает бэкап и обновляет файлы.
    Возвращает (ok, message, new_version).
    """
    base = Path(base_dir).resolve()
    backup_dir = base / "_backup_before_update"
    tmp_dir = Path(tempfile.mkdtemp(prefix="rbr_upd_"))
    try:
        if on_status:
            on_status("Скачиваю обновление с GitHub...")
        req = urllib.request.Request(ZIP_URL, headers={"User-Agent": "RobloxDatasetRecorder-Updater"})
        with urllib.request.urlopen(req, timeout=45) as resp:
            raw = resp.read()
        if len(raw) < 2000:
            return False, "Архив обновления слишком маленький или повреждён.", ""

        if on_status:
            on_status("Проверяю файлы обновления...")
        with zipfile.ZipFile(io.BytesIO(raw), "r") as zf:
            names = zf.namelist()
            if not names:
                return False, "Пустой архив обновления.", ""
            top_prefix = names[0].split("/")[0] + "/"
            staged_files = []
            for member in zf.infolist():
                if member.is_dir() or not member.filename.startswith(top_prefix):
                    continue
                rel_str = member.filename[len(top_prefix):]
                rel = Path(rel_str)
                if not rel.parts or any(p in PROTECTED_DIRS for p in rel.parts):
                    continue
                if rel.name in PROTECTED_NAMES or rel.suffix.lower() not in UPDATE_ALLOW_EXTS:
                    continue
                dst_tmp = (tmp_dir / rel).resolve()
                if not str(dst_tmp).startswith(str(tmp_dir.resolve())):
                    continue
                dst_tmp.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(member) as src, dst_tmp.open("wb") as out:
                    shutil.copyfileobj(src, out)
                staged_files.append((rel, dst_tmp))

        if not staged_files:
            return False, "В архиве не найдено файлов для обновления.", ""

        # Проверка синтаксиса ВСЕХ Python-файлов ДО замены!
        for rel, tmp_fp in staged_files:
            if tmp_fp.suffix.lower() == ".py":
                py_compile.compile(str(tmp_fp), doraise=True)

        # Резервная копия текущих файлов
        if backup_dir.exists():
            shutil.rmtree(backup_dir, ignore_errors=True)
        backup_dir.mkdir(parents=True, exist_ok=True)
        copied = []
        try:
            for rel, tmp_fp in staged_files:
                target = base / rel
                if target.exists():
                    bkp = backup_dir / rel
                    bkp.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(str(target), str(bkp))
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(str(tmp_fp), str(target))
                copied.append(rel)
        except Exception as exc:
            # Откат резервной копии
            for rel in copied:
                bkp = backup_dir / rel
                if bkp.exists():
                    shutil.copy2(str(bkp), str(base / rel))
            return False, f"Ошибка записи, выполнен откат: {exc}", ""

        new_ver = get_local_version(base)
        return True, f"Обновлено до v{new_ver}! Перезапускаю...", new_ver
    except Exception as exc:
        return False, f"Не удалось обновить: {exc}", ""
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def restart_app(base_dir):
    """Мягко перезапускает приложение через start_recorder.vbs без консоли."""
    vbs = Path(base_dir) / "start_recorder.vbs"
    if vbs.exists():
        subprocess.Popen(["wscript.exe", str(vbs)], close_fds=True)
