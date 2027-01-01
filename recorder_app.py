#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
RobloxDatasetRecorder v3.5.0 — сучасна студійна програма для зйомки чистого відео Roblox
(60 FPS • 1080p • H.264 yuv444p CRF 17 • автоматичний Google Диск • автооновлення з GitHub).
"""
import json
import os
from pathlib import Path
import threading
import webbrowser

import cv2
import customtkinter as ctk
from PIL import Image

from recorder_core import (
    DEFAULT_SHARED_INCOMING_ID,
    DEFAULT_SHARED_INCOMING_URL,
    RecorderEngine,
    detect_gdrive_folder,
    download_and_launch_gdrive,
    probe_drive_status,
)
from updater import apply_update, check_for_update, get_local_version, restart_app

BASE_DIR = Path(__file__).resolve().parent
CFG_PATH = BASE_DIR / "config.json"

# Сучасна м'яка темна палітра (Studio Obsidian)
BG = "#080C16"
CARD = "#111827"
CARD_ALT = "#1A2438"
CARD_INSET = "#0C1220"
LINE = "#273552"
LINE_SOFT = "#1E2A42"
TXT = "#F1F5F9"
MUT = "#94A3B8"
ACC = "#3B82F6"
ACC_HOV = "#2563EB"
EMERALD = "#10B981"
EMERALD_DARK = "#059669"
AMBER = "#F59E0B"
AMBER_DARK = "#D97706"
CORAL = "#EF4444"
CORAL_DARK = "#DC2626"
SKY = "#38BDF8"
VIOLET = "#8B5CF6"

TAGS = [
    ("Ant Challenge", "ant_challenge"),
    ("Звичайна гра (різні поля)", "everyday_play"),
    ("Вулик / меню (негатив)", "hive_negatives"),
    ("Нагороди / Амулет", "rewards_ui"),
]
TAG_LABEL_TO_ID = dict(TAGS)
TAG_ID_TO_LABEL = {v: k for k, v in TAGS}

FIXED_PRESET = {
    "video_fps": 60,
    "video_preset": "x264_444_crf17",
    "shot_every_s": 0.5,
    "work_width": 0,
    "frame_format": "jpg",
    "jpg_quality": 92,
    "dup_diff_threshold": 3.5,
    "segment_minutes": 10,
    "record_video": True,
    "record_frames": False,
    "auto_zip": True,
    "track_inputs": True,
    "delete_local_after_upload": True,
}

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("dark-blue")


def load_cfg():
    cfg = {
        "nick": "friend",
        "tag": "ant_challenge",
        "notes": "",
        "upload_mode": "local",
        "gdrive_dir": "",
        "gdrive_folder_id": DEFAULT_SHARED_INCOMING_ID,
    }
    if CFG_PATH.exists():
        try:
            data = json.loads(CFG_PATH.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                cfg.update(data)
        except Exception:
            pass
    cfg.update(FIXED_PRESET)
    found = detect_gdrive_folder()
    if found:
        cfg["gdrive_dir"] = found
        cfg["upload_mode"] = "drive_folder"
    return cfg


def save_cfg(cfg):
    CFG_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")


class DriveWizard(ctk.CTkToplevel):
    """Майстер підключення Google Диска: сам завантажує офіційний інсталятор і перевіряє підпис."""

    def __init__(self, app, state, title, detail):
        super().__init__(app)
        self.app = app
        self.title("Підключення Google Диска")
        self.geometry("560x370")
        self.resizable(False, False)
        self.configure(fg_color=BG)
        self.transient(app)
        self.grab_set()
        self._busy = False
        self._closed = False
        self._state = state
        self.protocol("WM_DELETE_WINDOW", self._close)

        card = ctk.CTkFrame(self, fg_color=CARD, corner_radius=16, border_width=1, border_color=LINE)
        card.pack(fill="both", expand=True, padx=16, pady=16)

        hdr_col = EMERALD if state == "ok" else (AMBER if state in ("needs_install", "needs_login", "needs_shortcut") else CORAL)
        self.lbl_title = ctk.CTkLabel(card, text=title, font=ctk.CTkFont("Segoe UI", 18, "bold"), text_color=hdr_col)
        self.lbl_title.pack(anchor="w", padx=20, pady=(18, 8))

        self.lbl_body = ctk.CTkLabel(
            card, text=detail, justify="left", anchor="nw", wraplength=500,
            font=ctk.CTkFont("Segoe UI", 12), text_color=TXT,
        )
        self.lbl_body.pack(fill="both", expand=True, padx=20, pady=(2, 8))

        self.lbl_prog = ctk.CTkLabel(card, text="", font=ctk.CTkFont("Segoe UI", 11, "bold"), text_color=SKY)
        self.lbl_prog.pack(anchor="w", padx=20, pady=(0, 8))

        self.btn_box = ctk.CTkFrame(card, fg_color="transparent")
        self.btn_box.pack(fill="x", padx=20, pady=(0, 16))
        self._render_buttons(state)

        if state != "ok":
            self.after(3000, self._poll)

    def _close(self):
        self._closed = True
        self.destroy()

    def _render_buttons(self, state):
        for w in self.btn_box.winfo_children():
            w.destroy()
        row = ctk.CTkFrame(self.btn_box, fg_color="transparent")
        row.pack(fill="x")

        if state in ("needs_install", "needs_login"):
            txt = "Встановити Google Диск" if state == "needs_install" else "Запустити Google Диск"
            ctk.CTkButton(row, text=txt, height=40, corner_radius=10,
                          fg_color=EMERALD_DARK, hover_color=EMERALD, font=ctk.CTkFont("Segoe UI", 13, "bold"),
                          command=self._do_install).pack(side="left", expand=True, fill="x", padx=(0, 6))
        elif state == "needs_shortcut":
            ctk.CTkButton(row, text="Відкрити папку incoming", height=40, corner_radius=10,
                          fg_color=AMBER_DARK, hover_color=AMBER, text_color="#080C16",
                          font=ctk.CTkFont("Segoe UI", 13, "bold"),
                          command=lambda: webbrowser.open(DEFAULT_SHARED_INCOMING_URL)).pack(side="left", expand=True, fill="x", padx=(0, 6))
        elif state == "error":
            ctk.CTkButton(row, text="Спробувати ще раз", height=40, corner_radius=10,
                          fg_color=ACC, hover_color=ACC_HOV, font=ctk.CTkFont("Segoe UI", 13, "bold"),
                          command=self._do_install).pack(side="left", expand=True, fill="x", padx=(0, 6))
        else:
            ctk.CTkButton(row, text="Готово", height=40, corner_radius=10,
                          fg_color=EMERALD_DARK, hover_color=EMERALD, font=ctk.CTkFont("Segoe UI", 13, "bold"),
                          command=self._close).pack(side="left", expand=True, fill="x", padx=(0, 6))

        if state != "ok":
            ctk.CTkButton(row, text="Закрити", width=104, height=40, corner_radius=10,
                          fg_color=CARD_ALT, hover_color="#25344E", font=ctk.CTkFont("Segoe UI", 12),
                          command=self._close).pack(side="left")

    def _update(self, state, title, detail, prog=""):
        if self._closed:
            return
        self._state = state
        col = EMERALD if state == "ok" else (AMBER if state in ("needs_install", "needs_login", "needs_shortcut") else CORAL)
        self.lbl_title.configure(text=title, text_color=col)
        self.lbl_body.configure(text=detail)
        self.lbl_prog.configure(text=prog)
        self._render_buttons(state)
        self.app._apply_drive_state(state, title, detail)

    def _do_install(self):
        if self._busy:
            return
        self._busy = True
        self.lbl_prog.configure(text="Перевіряю та завантажую офіційний Google Диск...")

        def on_prog(txt):
            self.after(0, lambda t=txt: (not self._closed) and self.lbl_prog.configure(text=t))

        def worker():
            st, ttl, dtl = download_and_launch_gdrive(on_progress=on_prog)
            self._busy = False
            self.after(0, lambda: self._update(st, ttl, dtl, ""))

        threading.Thread(target=worker, daemon=True).start()

    def _poll(self):
        if self._closed:
            return
        if not self._busy:
            def worker():
                st, ttl, dtl = probe_drive_status(self.app.cfg)
                if st != self._state:
                    self.app.engine.cfg.update(self.app.cfg)
                    save_cfg(self.app.cfg)
                    self.after(0, lambda: self._update(st, ttl, dtl, "Підключено автоматично!" if st == "ok" else ""))

            threading.Thread(target=worker, daemon=True).start()
        if self._state != "ok":
            self.after(3000, self._poll)


class RecorderApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        self._local_ver = get_local_version(BASE_DIR)
        self.title(f"Roblox Video Studio v{self._local_ver}  •  Чистий запис Roblox + Google Диск")
        self.geometry("960x640")
        self.minsize(840, 560)
        self.configure(fg_color=BG)

        self.cfg = load_cfg()
        save_cfg(self.cfg)
        self._event_queue = []
        self._preview_img = None
        self._last_prev_seq = -1
        self._update_info = None
        self._updating = False
        self._drive_state = ("needs_install", "Перевіряю Google Диск...", "")
        self.engine = RecorderEngine(BASE_DIR, self.cfg, on_event=self._on_ev)

        self._build_ui()
        self.protocol("WM_DELETE_WINDOW", self._quit)
        self.engine.start_thread()
        threading.Thread(target=self._auto_check_drive, daemon=True).start()
        threading.Thread(target=self._auto_check_update, daemon=True).start()
        self.after(55, self._ui_tick)

    def _on_ev(self, kind, msg):
        self._event_queue.append((kind, msg))

    def _auto_check_drive(self):
        st, ttl, dtl = probe_drive_status(self.cfg)
        self.engine.cfg.update(self.cfg)
        save_cfg(self.cfg)
        try:
            if self.winfo_exists():
                self.after(0, lambda: self._apply_drive_state(st, ttl, dtl))
        except Exception:
            pass

    def _apply_drive_state(self, state, title, detail):
        self._drive_state = (state, title, detail)
        if state == "ok":
            self.btn_gdrive.configure(text="●  Диск: OK", fg_color=EMERALD_DARK, hover_color=EMERALD)
            self._on_ev("stop", f"Google Диск підключено — архіви летять самі ({self.cfg.get('tag')}/<нік>).")
        elif state == "error":
            self.btn_gdrive.configure(text="●  Помилка Диска", fg_color=CORAL_DARK, hover_color=CORAL)
            self._on_ev("error", f"Помилка Google Диска — натисни кнопку справа, щоб виправити.")
        elif state == "needs_shortcut":
            self.btn_gdrive.configure(text="Додати ярлик", fg_color=AMBER_DARK, hover_color=AMBER, text_color="#080C16")
            self._on_ev("info", "Google Диск знайдено — натисни «Додати ярлик» (1 клік).")
        elif state == "needs_login":
            self.btn_gdrive.configure(text="Увійти в Google", fg_color=AMBER_DARK, hover_color=AMBER, text_color="#080C16")
            self._on_ev("info", "Google Диск встановлено — натисни «Увійти в Google».")
        else:
            self.btn_gdrive.configure(text="Підключити Диск", fg_color=CARD_ALT, hover_color="#293958", text_color=TXT)
            self._on_ev("info", "Натисни «Підключити Диск» — програма сама завантажить офіційний Google Диск.")

    def _auto_check_update(self, manual=False):
        info = check_for_update(BASE_DIR)
        self._update_info = info
        try:
            if self.winfo_exists():
                self.after(0, lambda: self._apply_update_ui(info, manual=manual))
        except Exception:
            pass

    def _apply_update_ui(self, info, manual=False):
        if info.get("has_update"):
            rv = info.get("remote", "")
            self.btn_update.configure(text=f"Оновити v{rv}", fg_color=EMERALD_DARK, hover_color=EMERALD, width=124)
            self._on_ev("stop", f"Доступне оновлення v{rv}! Натисни «Оновити v{rv}».")
        elif manual:
            if info.get("ok"):
                self._on_ev("stop", f"У тебе вже найновіша версія (v{info.get('local')}).")
            else:
                self._on_ev("info", f"Не вдалося перевірити GitHub: {info.get('error', '')[:85]}")

    def _cmd_update(self):
        if self._updating:
            return
        if self.engine.recording:
            self._on_ev("error", "Спочатку зупини запис (F7), потім оновлюй!")
            return
        if not self._update_info or not self._update_info.get("has_update"):
            self._on_ev("info", "Перевіряю оновлення на GitHub...")
            threading.Thread(target=lambda: self._auto_check_update(manual=True), daemon=True).start()
            return
        self._updating = True
        self.btn_update.configure(state="disabled", text="Оновлюю...")

        def worker():
            ok, msg, _nv = apply_update(BASE_DIR, on_status=lambda s: self._on_ev("info", s))
            if ok:
                self._on_ev("stop", msg)
                self.after(700, self._finish_update_restart)
            else:
                self._updating = False
                self.after(0, lambda: (
                    self.btn_update.configure(state="normal", text="Оновити"),
                    self._on_ev("error", msg),
                ))

        threading.Thread(target=worker, daemon=True).start()

    def _finish_update_restart(self):
        try:
            self.engine.stop_all()
        except Exception:
            pass
        restart_app(BASE_DIR)
        self.destroy()

    def _open_drive_wizard(self):
        st, ttl, dtl = self._drive_state
        DriveWizard(self, st, ttl, dtl)

    def _build_ui(self):
        # Верхня шапка-панель
        hdr = ctk.CTkFrame(self, fg_color=CARD, corner_radius=14, border_width=1, border_color=LINE, height=68)
        hdr.pack(fill="x", padx=14, pady=(14, 10))
        hdr.pack_propagate(False)

        left = ctk.CTkFrame(hdr, fg_color="transparent")
        left.pack(side="left", padx=16)

        badge = ctk.CTkLabel(left, text=" ● ", font=ctk.CTkFont("Segoe UI", 13, "bold"),
                             fg_color="#1D4ED8", text_color="#FFFFFF", corner_radius=8, width=28, height=28)
        badge.pack(side="left", padx=(0, 10))

        titles = ctk.CTkFrame(left, fg_color="transparent")
        titles.pack(side="left")
        t_row = ctk.CTkFrame(titles, fg_color="transparent")
        t_row.pack(anchor="w")
        ctk.CTkLabel(t_row, text="Roblox Video Studio", font=ctk.CTkFont("Segoe UI", 18, "bold"), text_color=TXT).pack(side="left")
        ctk.CTkLabel(t_row, text=f"  v{self._local_ver}", font=ctk.CTkFont("Consolas", 11, "bold"), text_color=SKY).pack(side="left", pady=(3, 0))
        ctk.CTkLabel(titles, text="Чистий запис вікна гри • H.264 4:4:4 • авто-Google Диск",
                     font=ctk.CTkFont("Segoe UI", 10), text_color=MUT).pack(anchor="w")

        self.lbl_pill = ctk.CTkLabel(hdr, text="  ● ГОТОВИЙ  ", font=ctk.CTkFont("Segoe UI", 11, "bold"),
                                     fg_color="#1A2640", text_color=AMBER, corner_radius=10, height=26)
        self.lbl_pill.pack(side="left", padx=14)

        btns = ctk.CTkFrame(hdr, fg_color="transparent")
        btns.pack(side="right", padx=14)
        self.btn_rec = ctk.CTkButton(btns, text="●  СТАРТ (F6)", width=132, height=38, corner_radius=10,
                                     fg_color=CORAL_DARK, hover_color=CORAL, font=ctk.CTkFont("Segoe UI", 12, "bold"),
                                     command=self._cmd_start)
        self.btn_rec.pack(side="left", padx=3)
        self.btn_stop = ctk.CTkButton(btns, text="■  СТОП (F7)", width=122, height=38, corner_radius=10,
                                      fg_color="#2A364E", hover_color="#3B4B6B", font=ctk.CTkFont("Segoe UI", 12, "bold"),
                                      command=self._cmd_stop)
        self.btn_stop.pack(side="left", padx=3)
        ctk.CTkButton(btns, text="F9 PNG", width=74, height=38, corner_radius=10,
                      fg_color=CARD_ALT, hover_color="#263553", font=ctk.CTkFont("Segoe UI", 12, "bold"),
                      command=self.engine.manual_screenshot).pack(side="left", padx=3)
        self.btn_update = ctk.CTkButton(btns, text="Оновити", width=94, height=38, corner_radius=10,
                                        fg_color=CARD_ALT, hover_color="#263553",
                                        font=ctk.CTkFont("Segoe UI", 11, "bold"), command=self._cmd_update)
        self.btn_update.pack(side="left", padx=(3, 0))

        # Картки показників
        kpi = ctk.CTkFrame(self, fg_color="transparent")
        kpi.pack(fill="x", padx=14, pady=(0, 10))
        for i in range(4):
            kpi.grid_columnconfigure(i, weight=1)
        self.kpi_win = self._make_kpi(kpi, 0, "ВІКНО ROBLOX", "Пошук...", "тільки гра", SKY)
        self.kpi_time = self._make_kpi(kpi, 1, "ЧАС ЗАПИСУ", "00:00", "60 FPS • 4:4:4 без мила", AMBER)
        self.kpi_frames = self._make_kpi(kpi, 2, "КАДРИ У ВІДЕО", "0", "ручні знімки F9: 0", EMERALD)
        self.kpi_cloud = self._make_kpi(kpi, 3, "ОБСЯГ / ДИСК", "0.0 MB", "на Диск: 0", VIOLET)

        # Нижній статус-рядок
        self.lbl_log = ctk.CTkLabel(
            self,
            text="Перевіряю Google Диск... Режим: тільки якісне відео (архіви в 2.4× менші).",
            font=ctk.CTkFont("Segoe UI", 10), text_color=MUT,
        )
        self.lbl_log.pack(side="bottom", anchor="w", padx=18, pady=(0, 10))

        # Нижня панель налаштувань
        bar = ctk.CTkFrame(self, fg_color=CARD, corner_radius=12, border_width=1, border_color=LINE, height=56)
        bar.pack(side="bottom", fill="x", padx=14, pady=(0, 6))
        bar.pack_propagate(False)

        ctk.CTkLabel(bar, text="Нік:", font=ctk.CTkFont("Segoe UI", 12, "bold"), text_color=MUT).pack(side="left", padx=(14, 6))
        self.ent_nick = ctk.CTkEntry(bar, width=140, height=34, corner_radius=8, fg_color=CARD_ALT, border_color=LINE)
        self.ent_nick.insert(0, str(self.cfg.get("nick", "friend")))
        self.ent_nick.pack(side="left", padx=(0, 14))

        ctk.CTkLabel(bar, text="Режим:", font=ctk.CTkFont("Segoe UI", 12, "bold"), text_color=MUT).pack(side="left", padx=(0, 6))
        self.cmb_tag = ctk.CTkOptionMenu(bar, values=[k for k, _ in TAGS], width=228, height=34, corner_radius=8,
                                         fg_color=CARD_ALT, button_color="#2A3E63", button_hover_color="#385284",
                                         dropdown_fg_color=CARD, command=self._on_tag)
        self.cmb_tag.set(TAG_ID_TO_LABEL.get(self.cfg.get("tag", "ant_challenge"), TAGS[0][0]))
        self.cmb_tag.pack(side="left")

        ctk.CTkButton(bar, text="Архіви", width=98, height=34, corner_radius=9,
                      fg_color=CARD_ALT, hover_color="#263553", font=ctk.CTkFont("Segoe UI", 12, "bold"),
                      command=self._open_out).pack(side="right", padx=(6, 14))
        self.btn_gdrive = ctk.CTkButton(bar, text="Перевіряю Диск...", width=164, height=34, corner_radius=9,
                                        fg_color=CARD_ALT, hover_color="#263553",
                                        font=ctk.CTkFont("Segoe UI", 12, "bold"), command=self._open_drive_wizard)
        self.btn_gdrive.pack(side="right", padx=4)

        # Вікно прев'ю
        prev_card = ctk.CTkFrame(self, fg_color=CARD, corner_radius=14, border_width=1, border_color=LINE)
        prev_card.pack(fill="both", expand=True, padx=14, pady=(0, 10))
        prev_card.pack_propagate(False)
        self.preview_lbl = ctk.CTkLabel(prev_card, text="Запусти Roblox — тут з’явиться чистий кадр гри",
                                        fg_color=CARD_INSET, corner_radius=10, text_color=MUT,
                                        font=ctk.CTkFont("Segoe UI", 14))
        self.preview_lbl.pack(fill="both", expand=True, padx=10, pady=10)

    def _make_kpi(self, parent, col, title, val, sub, color):
        f = ctk.CTkFrame(parent, fg_color=CARD, corner_radius=12, border_width=1, border_color=LINE, height=84)
        f.grid(row=0, column=col, sticky="ew", padx=4 if 0 < col < 3 else (0, 4) if col == 0 else (4, 0))
        f.pack_propagate(False)
        bar = ctk.CTkFrame(f, fg_color=color, height=3, corner_radius=2)
        bar.pack(fill="x", padx=12, pady=(8, 0))
        ctk.CTkLabel(f, text=title, font=ctk.CTkFont("Segoe UI", 9, "bold"), text_color=MUT).pack(anchor="w", padx=12, pady=(5, 0))
        lv = ctk.CTkLabel(f, text=val, font=ctk.CTkFont("Segoe UI", 18, "bold"), text_color=color)
        lv.pack(anchor="w", padx=12)
        ls = ctk.CTkLabel(f, text=sub, font=ctk.CTkFont("Segoe UI", 10), text_color=MUT)
        ls.pack(anchor="w", padx=12)
        return lv, ls

    def _on_tag(self, label):
        self.cfg["tag"] = TAG_LABEL_TO_ID.get(label, "ant_challenge")
        self.engine.cfg["tag"] = self.cfg["tag"]
        save_cfg(self.cfg)

    def _open_out(self):
        gd = str(self.cfg.get("gdrive_dir", "")).strip()
        target = Path(gd) if (self.cfg.get("upload_mode") == "drive_folder" and gd and Path(gd).exists()) else (BASE_DIR / "exports")
        target.mkdir(parents=True, exist_ok=True)
        os.startfile(str(target))

    def _cmd_start(self):
        self.cfg["nick"] = self.ent_nick.get().strip() or "helper"
        self.engine.cfg["nick"] = self.cfg["nick"]
        save_cfg(self.cfg)
        self.engine.start_recording()

    def _cmd_stop(self):
        self.engine.stop_recording(async_upload=True)

    def _ui_tick(self):
        while self._event_queue:
            kind, msg = self._event_queue.pop(0)
            if kind == "drive_error" and "|" in msg:
                title, detail = msg.split("|", 1)
                self._apply_drive_state("error", title, detail)
                DriveWizard(self, "error", title, detail)
            else:
                col = CORAL if kind in ("error", "start") else (EMERALD if kind == "stop" else AMBER)
                self.lbl_log.configure(text=msg, text_color=col)

        snap = self.engine.get_snapshot()
        if snap["recording"]:
            self.lbl_pill.configure(text="  ● ЗАПИС  ", text_color="#FFFFFF", fg_color=CORAL_DARK)
            self.btn_rec.configure(state="disabled")
            self.btn_stop.configure(state="normal", fg_color=AMBER_DARK, hover_color=AMBER)
        else:
            self.lbl_pill.configure(text="  ● ГОТОВИЙ  ", text_color=AMBER, fg_color="#1A2640")
            self.btn_rec.configure(state="normal")
            self.btn_stop.configure(state="disabled", fg_color="#2A364E")

        wst = snap.get("roblox_state", "missing")
        if wst == "ok":
            w, h = snap["win_size"]
            src = snap.get("cap_src", "pw").upper()
            self.kpi_win[0].configure(text=f"{w}×{h}", text_color=EMERALD)
            self.kpi_win[1].configure(text=f"{snap['fps']:.0f} FPS • {src} • {snap['cap_ms']:.0f} мс")
        elif wst == "minimized":
            self.kpi_win[0].configure(text="Згорнуто", text_color=AMBER)
            self.kpi_win[1].configure(text="Розгорни Roblox")
        else:
            self.kpi_win[0].configure(text="Немає вікна", text_color=CORAL)
            self.kpi_win[1].configure(text="Запусти Roblox")

        dur = int(snap["duration_s"])
        self.kpi_time[0].configure(text=f"{dur // 60:02d}:{dur % 60:02d}")
        self.kpi_time[1].configure(text="H.264 4:4:4 • лише відео")
        self.kpi_frames[0].configure(text=str(snap["video_frames"]))
        self.kpi_frames[1].configure(text=f"ручні знімки F9: {snap['saved_frames']}")
        self.kpi_cloud[0].configure(text=f"{snap['size_mb']:.1f} MB")
        dst_lbl = "на Диск" if self.cfg.get("upload_mode") == "drive_folder" else "ZIP"
        self.kpi_cloud[1].configure(text=f"{dst_lbl}: {snap.get('uploaded_count', 0)}")

        bgr = snap.get("preview_bgr")
        seq = snap.get("preview_seq", 0)
        if self.state() != "iconic" and bgr is not None and seq != self._last_prev_seq:
            self._last_prev_seq = seq
            pw = max(320, self.preview_lbl.winfo_width() - 8)
            ph = max(200, self.preview_lbl.winfo_height() - 8)
            sh, sw = bgr.shape[:2]
            sc = min(pw / max(1, sw), ph / max(1, sh), 1.0)
            nw, nh = max(2, int(sw * sc)), max(2, int(sh * sc))
            small = cv2.resize(bgr, (nw, nh), interpolation=cv2.INTER_AREA)
            im = Image.fromarray(cv2.cvtColor(small, cv2.COLOR_BGR2RGB))
            self._preview_img = ctk.CTkImage(light_image=im, dark_image=im, size=(nw, nh))
            self.preview_lbl.configure(image=self._preview_img, text="")

        self.after(50, self._ui_tick)

    def _quit(self):
        self.cfg["nick"] = self.ent_nick.get().strip() or "helper"
        save_cfg(self.cfg)
        try:
            self.engine.stop_all()
        except Exception:
            pass
        self.destroy()


if __name__ == "__main__":
    app = RecorderApp()
    app.mainloop()
