import csv
import ctypes
import json
import math
import os
import re
import struct
import threading
import time
import tkinter as tk
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from tkinter import filedialog, messagebox
from urllib.parse import urlparse

import customtkinter as ctk
import requests

try:
    import winsound
except ImportError:
    winsound = None

DATA_FILE = "sites.json"
ICON_FILE = "app_icon.ico"
DEFAULT_SITES = [
    "https://google.com",
    "https://github.com",
    "https://ya.ru",
    "https://httpbin.org/status/404",
]

SPINNER_FRAMES = ["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"]

DOMAIN_RE = re.compile(
    r"^(?:localhost|\d{1,3}(?:\.\d{1,3}){3}|(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+(?:[a-z]{2,63}|xn--[a-z0-9]{2,59}))$",
    re.IGNORECASE,
)

# Палитра в стиле современных дашбордов (Vercel / Linear)
C = {
    "bg": "#09090B",
    "surface": "#121217",
    "card": "#18181F",
    "card_hover": "#1F1F29",
    "input": "#0E0E13",
    "border": "#272730",
    "border_hover": "#3D3D4E",
    "text": "#FAFAFA",
    "muted": "#8E8EA0",
    "dim": "#525260",
    "accent": "#3B82F6",
    "accent_hover": "#2563EB",
    "green": "#10B981",
    "green_hover": "#059669",
    "red": "#F43F5E",
    "red_hover": "#E11D48",
    "amber": "#F59E0B",
    "btn_ghost": "#23232D",
    "btn_ghost_hover": "#2E2E3B",
    # Цвета плашек статусов
    "ok_bg": "#063729",
    "ok_fg": "#34D399",
    "warn_bg": "#3B2506",
    "warn_fg": "#FBBF24",
    "err_bg": "#3B0A16",
    "err_fg": "#FB7185",
    "wait_bg": "#23232D",
    "wait_fg": "#A1A1AA",
}

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")


def hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    h = hex_color.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def lerp_color(c1: str, c2: str, t: float) -> str:
    t = max(0.0, min(1.0, t))
    r1, g1, b1 = hex_to_rgb(c1)
    r2, g2, b2 = hex_to_rgb(c2)
    r = round(r1 + (r2 - r1) * t)
    g = round(g1 + (g2 - g1) * t)
    b = round(b1 + (b2 - b1) * t)
    return f"#{r:02x}{g:02x}{b:02x}"


def normalize_and_validate_url(raw: str) -> tuple[str | None, str | None]:
    """Проверяет корректность URL и приводит его к единому формату."""
    text = raw.strip()
    if not text:
        return None, "Введите адрес сайта."
    if any(ch.isspace() for ch in text):
        return None, "Адрес сайта не должен содержать пробелы."
    if any(ch in text for ch in "<>\"'{}|\\^`"):
        return None, "Адрес содержит недопустимые символы."

    if not text.startswith(("http://", "https://")):
        text = "https://" + text

    parsed = urlparse(text)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return None, "Некорректный формат URL. Пример: vk.com или https://example.com"

    host = parsed.hostname.lower()
    if any(ord(ch) > 127 and not ch.isalpha() for ch in host):
        return None, "Домен содержит недопустимые символы (например, эмодзи)."

    try:
        ascii_host = host.encode("idna").decode("ascii")
    except UnicodeError:
        return None, "Некорректное доменное имя."

    if re.fullmatch(r"\d{1,3}(?:\.\d{1,3}){3}", ascii_host):
        if not all(0 <= int(part) <= 255 for part in ascii_host.split(".")):
            return None, "Некорректный IP-адрес."
    elif not DOMAIN_RE.fullmatch(ascii_host):
        return None, "Некорректный домен. Пример: ya.ru или https://github.com"

    try:
        port = parsed.port
    except ValueError:
        return None, "Некорректный порт в адресе."

    netloc = f"{host}:{port}" if port else host
    path = parsed.path or ""
    if path == "/":
        path = ""
    normalized = f"{parsed.scheme.lower()}://{netloc}{path}"
    if parsed.query:
        normalized += f"?{parsed.query}"
    return normalized, None


def _point_to_segment_dist(px: float, py: float, x1: float, y1: float, x2: float, y2: float) -> float:
    dx, dy = x2 - x1, y2 - y1
    length_sq = dx * dx + dy * dy
    if length_sq == 0:
        return math.hypot(px - x1, py - y1)
    t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / length_sq))
    return math.hypot(px - (x1 + t * dx), py - (y1 + t * dy))


def generate_app_icon(path: str):
    """Создает стильную 32x32 .ico иконку с волной пульса без сторонних библиотек."""
    size = 32
    center = (size - 1) / 2.0
    half_box = 14.5
    radius = 6.5

    pulse_pts = [
        (4.5, 17.0),
        (9.5, 17.0),
        (12.5, 9.5),
        (16.2, 23.0),
        (19.8, 12.0),
        (22.2, 17.0),
        (27.5, 17.0),
    ]

    xor_bytes = bytearray()
    for y in range(size - 1, -1, -1):
        for x in range(size):
            qx = abs(x - center) - (half_box - radius)
            qy = abs(y - center) - (half_box - radius)
            sdf = math.hypot(max(qx, 0.0), max(qy, 0.0)) + min(max(qx, qy), 0.0) - radius

            alpha = max(0.0, min(1.0, 0.6 - sdf))
            if alpha <= 0.0:
                xor_bytes.extend((0, 0, 0, 0))
                continue

            grad = y / (size - 1)
            r = 22 * (1 - grad) + 11 * grad
            g = 26 * (1 - grad) + 14 * grad
            b = 38 * (1 - grad) + 22 * grad

            if -1.5 < sdf < 0.2:
                edge = 1.0 - abs(sdf + 0.65) / 0.85
                edge = max(0.0, min(1.0, edge)) * 0.55
                r = r * (1 - edge) + 16 * edge
                g = g * (1 - edge) + 185 * edge
                b = b * (1 - edge) + 129 * edge

            min_d = 999.0
            for i in range(len(pulse_pts) - 1):
                x1, y1 = pulse_pts[i]
                x2, y2 = pulse_pts[i + 1]
                d = _point_to_segment_dist(x, y, x1, y1, x2, y2)
                if d < min_d:
                    min_d = d

            if min_d < 4.5:
                glow = ((4.5 - min_d) / 4.5) ** 2 * 0.45
                r = r * (1 - glow) + 16 * glow
                g = g * (1 - glow) + 185 * glow
                b = b * (1 - glow) + 129 * glow

            if min_d < 1.85:
                line = max(0.0, min(1.0, (1.85 - min_d) / 0.85))
                r = r * (1 - line) + 52 * line
                g = g * (1 - line) + 211 * line
                b = b * (1 - line) + 153 * line

            xor_bytes.extend((
                max(0, min(255, int(b))),
                max(0, min(255, int(g))),
                max(0, min(255, int(r))),
                max(0, min(255, int(alpha * 255))),
            ))

    and_mask = b"\x00" * (size * 4)
    img_data_size = len(xor_bytes) + len(and_mask)

    bmp_header = struct.pack(
        "<IiiHHIIiiII", 40, size, size * 2, 1, 32, 0, img_data_size, 0, 0, 0, 0
    )
    ico_header = struct.pack("<HHH", 0, 1, 1)
    ico_entry = struct.pack(
        "<BBBBHHII", size, size, 0, 0, 1, 32, len(bmp_header) + img_data_size, 22
    )

    with open(path, "wb") as f:
        f.write(ico_header + ico_entry + bmp_header + xor_bytes + and_mask)


class SiteMonitorApp(ctk.CTk):
    def __init__(self):
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("sitemonitor.app.v4")
        except Exception:
            pass

        super().__init__()
        self.title("SiteMonitor v2.0 — Мониторинг доступности сайтов")
        self.geometry("1080x740")
        self.minsize(960, 620)
        self.configure(fg_color=C["bg"])

        self.icon_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), ICON_FILE)
        try:
            if not os.path.exists(self.icon_path):
                generate_app_icon(self.icon_path)
        except OSError:
            pass

        self.attributes("-alpha", 0.0)

        self.sites = self.load_sites()
        self.results = {}
        self.row_widgets = {}
        self.pending_urls = set()
        self.event_logs = []
        self.log_window = None
        self.log_textbox = None

        self.is_checking = False
        self.auto_job = None
        self.last_beep_ts = 0.0

        # Состояние анимаций
        self.pulse_phase = 0.0
        self.spinner_idx = 0
        self.spinner_job = None
        self.progress_current = 0.0
        self.progress_target = 0.0
        self.progress_total = 0
        self.progress_done = 0
        self.progress_job = None
        self.stat_displayed = {"total": 0, "ok": 0, "err": 0, "ping": 0}
        self.stat_jobs = {}

        self.font_title = ctk.CTkFont(family="Segoe UI", size=22, weight="bold")
        self.font_stat = ctk.CTkFont(family="Segoe UI", size=24, weight="bold")
        self.font_btn = ctk.CTkFont(family="Segoe UI", size=13, weight="bold")
        self.font_body = ctk.CTkFont(family="Segoe UI", size=13)
        self.font_body_bold = ctk.CTkFont(family="Segoe UI", size=13, weight="bold")
        self.font_small = ctk.CTkFont(family="Segoe UI", size=12)
        self.font_tiny = ctk.CTkFont(family="Segoe UI", size=11, weight="bold")
        self.font_mono = ctk.CTkFont(family="Consolas", size=12)

        self.build_ui()
        self.render_all_rows()
        self.update_stats(animate=False)
        self.add_log("INFO", f"Приложение запущено. Загружено сайтов: {len(self.sites)}")

        self.after(260, self._apply_window_icon)
        self._fade_in(0.0)
        self._animate_radar()

    def _apply_window_icon(self):
        if not self.winfo_exists():
            return
        try:
            if os.path.exists(self.icon_path):
                self.iconbitmap(self.icon_path)
        except Exception:
            pass

    def _fade_in(self, alpha: float):
        if not self.winfo_exists():
            return
        alpha = min(1.0, alpha + 0.08)
        self.attributes("-alpha", alpha)
        if alpha < 1.0:
            self.after(14, lambda: self._fade_in(alpha))

    def _animate_radar(self):
        if not self.winfo_exists():
            return

        if self.is_checking or self.pending_urls:
            base_color = C["accent"]
        elif any(self.results.get(u, {}).get("tag") == "err" for u in self.sites):
            base_color = C["red"]
        else:
            base_color = C["green"]

        self.pulse_phase = (self.pulse_phase + 0.032) % 1.0
        r_ring = 5.5 + 12.5 * self.pulse_phase
        ring_color = lerp_color(base_color, C["surface"], self.pulse_phase)

        cx, cy = 19, 19
        self.radar_canvas.coords(
            self.radar_ring, cx - r_ring, cy - r_ring, cx + r_ring, cy + r_ring
        )
        self.radar_canvas.itemconfig(self.radar_ring, outline=ring_color)
        self.radar_canvas.itemconfig(self.radar_dot, fill=base_color)

        self.after(32, self._animate_radar)

    def add_log(self, level: str, message: str):
        ts = datetime.now().strftime("%H:%M:%S")
        line = f"[{ts}] [{level}] {message}"
        self.event_logs.append(line)
        if len(self.event_logs) > 300:
            self.event_logs = self.event_logs[-300:]
        self._refresh_log_window()

    def _refresh_log_window(self):
        if self.log_window is None or not self.log_window.winfo_exists():
            return
        if self.log_textbox is None:
            return
        self.log_textbox.configure(state="normal")
        self.log_textbox.delete("1.0", "end")
        self.log_textbox.insert("end", "\n".join(self.event_logs))
        self.log_textbox.see("end")
        self.log_textbox.configure(state="disabled")

    def open_log_window(self):
        if self.log_window is not None and self.log_window.winfo_exists():
            self.log_window.focus()
            return

        win = ctk.CTkToplevel(self)
        win.title("Журнал событий — SiteMonitor")
        win.geometry("760x460")
        win.minsize(600, 340)
        win.configure(fg_color=C["bg"])
        self.log_window = win

        top = ctk.CTkFrame(win, fg_color="transparent")
        top.pack(fill="x", padx=18, pady=(16, 10))

        ctk.CTkLabel(
            top, text="Журнал проверок и событий", font=self.font_body_bold, text_color=C["text"]
        ).pack(side="left")

        ctk.CTkButton(
            top,
            text="Очистить",
            command=self._clear_logs,
            fg_color=C["btn_ghost"],
            hover_color=C["red"],
            text_color=C["text"],
            font=self.font_small,
            corner_radius=8,
            height=30,
            width=95,
        ).pack(side="right")

        ctk.CTkButton(
            top,
            text="Сохранить .log",
            command=self._save_logs,
            fg_color=C["btn_ghost"],
            hover_color=C["btn_ghost_hover"],
            text_color=C["text"],
            font=self.font_small,
            corner_radius=8,
            height=30,
            width=120,
        ).pack(side="right", padx=(0, 8))

        self.log_textbox = ctk.CTkTextbox(
            win,
            fg_color=C["surface"],
            text_color=C["text"],
            border_color=C["border"],
            border_width=1,
            corner_radius=12,
            font=self.font_mono,
        )
        self.log_textbox.pack(fill="both", expand=True, padx=18, pady=(0, 18))
        self._refresh_log_window()

    def _clear_logs(self):
        self.event_logs.clear()
        self.add_log("INFO", "Журнал очищен пользователем.")

    def _save_logs(self):
        if not self.event_logs:
            messagebox.showinfo("Пусто", "Журнал событий пока пуст.")
            return
        file_path = filedialog.asksaveasfilename(
            defaultextension=".log",
            filetypes=[("Лог-файл", "*.log"), ("Текстовый файл", "*.txt")],
            initialfile=f"sitemonitor_{datetime.now().strftime('%Y%m%d_%H%M')}.log",
            title="Сохранить журнал событий",
        )
        if not file_path:
            return
        try:
            with open(file_path, "w", encoding="utf-8") as f:
                f.write("\n".join(self.event_logs) + "\n")
            messagebox.showinfo("Готово", f"Журнал сохранен:\n{file_path}")
        except OSError as e:
            messagebox.showerror("Ошибка сохранения", str(e))

    def play_error_sound(self):
        if not self.sound_var.get():
            return
        now = time.monotonic()
        # Антиспам: не чаще одного сигнала раз в 2 секунды
        if now - self.last_beep_ts < 2.0:
            return
        self.last_beep_ts = now

        def _beep():
            try:
                if winsound is not None:
                    winsound.Beep(820, 140)
                else:
                    self.bell()
            except Exception:
                pass

        threading.Thread(target=_beep, daemon=True).start()

    def make_stat_card(self, parent, title: str, color: str):
        card = ctk.CTkFrame(
            parent,
            fg_color=C["surface"],
            border_color=C["border"],
            border_width=1,
            corner_radius=14,
        )
        ctk.CTkLabel(
            card, text=title, font=self.font_small, text_color=C["muted"], anchor="w"
        ).pack(fill="x", padx=18, pady=(12, 2))

        val = ctk.CTkLabel(
            card, text="0", font=self.font_stat, text_color=color, anchor="w"
        )
        val.pack(fill="x", padx=18, pady=(0, 12))
        return card, val

    def build_ui(self):
        container = ctk.CTkFrame(self, fg_color="transparent")
        container.pack(fill="both", expand=True, padx=24, pady=(16, 12))

        # --- Шапка ---
        header = ctk.CTkFrame(container, fg_color="transparent")
        header.pack(fill="x", pady=(0, 10))

        left_head = ctk.CTkFrame(header, fg_color="transparent")
        left_head.pack(side="left")

        logo_box = ctk.CTkFrame(
            left_head,
            fg_color=C["surface"],
            border_color=C["border"],
            border_width=1,
            corner_radius=11,
            width=42,
            height=42,
        )
        logo_box.pack(side="left", padx=(0, 12))
        logo_box.pack_propagate(False)

        self.radar_canvas = tk.Canvas(
            logo_box,
            width=38,
            height=38,
            bg=C["surface"],
            highlightthickness=0,
            bd=0,
        )
        self.radar_canvas.place(relx=0.5, rely=0.5, anchor="center")
        self.radar_ring = self.radar_canvas.create_oval(
            13, 13, 25, 25, outline=C["green"], width=2
        )
        self.radar_dot = self.radar_canvas.create_oval(
            14, 14, 24, 24, fill=C["green"], outline=""
        )

        ctk.CTkLabel(
            left_head, text="SiteMonitor", font=self.font_title, text_color=C["text"]
        ).pack(side="left")

        ctk.CTkLabel(
            left_head,
            text="  v2.0  •  мониторинг доступности сайтов",
            font=self.font_body,
            text_color=C["muted"],
        ).pack(side="left", pady=(4, 0))

        self.check_btn = ctk.CTkButton(
            header,
            text="▶  Проверить все",
            command=self.start_check_all,
            fg_color=C["green"],
            hover_color=C["green_hover"],
            text_color="#FFFFFF",
            font=self.font_btn,
            corner_radius=12,
            height=40,
            width=174,
        )
        self.check_btn.pack(side="right")

        ctk.CTkButton(
            header,
            text="≡  Журнал",
            command=self.open_log_window,
            fg_color=C["btn_ghost"],
            hover_color=C["btn_ghost_hover"],
            border_color=C["border"],
            border_width=1,
            text_color=C["text"],
            font=self.font_btn,
            corner_radius=12,
            height=40,
            width=118,
        ).pack(side="right", padx=(0, 10))

        # --- Прогресс-бар ---
        self.progress_bar = ctk.CTkProgressBar(
            container,
            height=4,
            corner_radius=2,
            fg_color=C["surface"],
            progress_color=C["green"],
        )
        self.progress_bar.pack(fill="x", pady=(0, 12))
        self.progress_bar.set(0)

        # --- 4 карточки статистики ---
        stats = ctk.CTkFrame(container, fg_color="transparent")
        stats.pack(fill="x", pady=(0, 12))
        for i in range(4):
            stats.grid_columnconfigure(i, weight=1, uniform="stats")

        c1, self.stat_total = self.make_stat_card(stats, "Всего сайтов", C["text"])
        c2, self.stat_ok = self.make_stat_card(stats, "Доступны", C["ok_fg"])
        c3, self.stat_err = self.make_stat_card(stats, "Ошибки / недоступны", C["err_fg"])
        c4, self.stat_ping = self.make_stat_card(stats, "Средний ответ", C["accent"])

        c1.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        c2.grid(row=0, column=1, sticky="nsew", padx=(0, 12))
        c3.grid(row=0, column=2, sticky="nsew", padx=(0, 12))
        c4.grid(row=0, column=3, sticky="nsew")

        # --- Панель добавления и настроек ---
        panel = ctk.CTkFrame(
            container,
            fg_color=C["surface"],
            border_color=C["border"],
            border_width=1,
            corner_radius=16,
        )
        panel.pack(fill="x", pady=(0, 12))

        top_row = ctk.CTkFrame(panel, fg_color="transparent")
        top_row.pack(fill="x", padx=16, pady=(14, 10))

        self.url_entry = ctk.CTkEntry(
            top_row,
            placeholder_text="Введите адрес сайта, например: vk.com или https://example.com",
            height=40,
            corner_radius=10,
            fg_color=C["input"],
            border_color=C["border"],
            border_width=1,
            text_color=C["text"],
            placeholder_text_color=C["dim"],
            font=self.font_body,
        )
        self.url_entry.pack(side="left", fill="x", expand=True, padx=(0, 10))
        self.url_entry.bind("<Return>", lambda _: self.add_site())

        ctk.CTkButton(
            top_row,
            text="+ Добавить",
            command=self.add_site,
            fg_color=C["accent"],
            hover_color=C["accent_hover"],
            text_color="#FFFFFF",
            font=self.font_btn,
            corner_radius=10,
            height=40,
            width=130,
        ).pack(side="left")

        bot_row = ctk.CTkFrame(panel, fg_color="transparent")
        bot_row.pack(fill="x", padx=16, pady=(0, 14))

        ctk.CTkLabel(
            bot_row, text="Таймаут:", font=self.font_small, text_color=C["muted"]
        ).pack(side="left")

        self.timeout_box = ctk.CTkComboBox(
            bot_row,
            values=["1", "3", "5", "10", "15", "30"],
            width=68,
            height=32,
            corner_radius=8,
            fg_color=C["input"],
            border_color=C["border"],
            button_color=C["btn_ghost"],
            button_hover_color=C["btn_ghost_hover"],
            dropdown_fg_color=C["card"],
            dropdown_hover_color=C["btn_ghost_hover"],
            text_color=C["text"],
            font=self.font_small,
        )
        self.timeout_box.set("5")
        self.timeout_box.pack(side="left", padx=(6, 4))

        ctk.CTkLabel(
            bot_row, text="сек", font=self.font_small, text_color=C["muted"]
        ).pack(side="left", padx=(0, 18))

        self.auto_var = ctk.BooleanVar(value=False)
        ctk.CTkSwitch(
            bot_row,
            text="Автопроверка:",
            variable=self.auto_var,
            command=self.toggle_auto_check,
            font=self.font_small,
            text_color=C["text"],
            progress_color=C["green"],
            fg_color=C["border"],
            button_color="#FFFFFF",
            button_hover_color="#E4E4E7",
        ).pack(side="left")

        self.interval_box = ctk.CTkComboBox(
            bot_row,
            values=["10", "30", "60", "120", "300"],
            width=72,
            height=32,
            corner_radius=8,
            fg_color=C["input"],
            border_color=C["border"],
            button_color=C["btn_ghost"],
            button_hover_color=C["btn_ghost_hover"],
            dropdown_fg_color=C["card"],
            dropdown_hover_color=C["btn_ghost_hover"],
            text_color=C["text"],
            font=self.font_small,
        )
        self.interval_box.set("30")
        self.interval_box.pack(side="left", padx=(6, 4))

        ctk.CTkLabel(
            bot_row, text="сек", font=self.font_small, text_color=C["muted"]
        ).pack(side="left", padx=(0, 18))

        self.sound_var = ctk.BooleanVar(value=True)
        ctk.CTkSwitch(
            bot_row,
            text="Звук при ошибке",
            variable=self.sound_var,
            font=self.font_small,
            text_color=C["text"],
            progress_color=C["accent"],
            fg_color=C["border"],
            button_color="#FFFFFF",
            button_hover_color="#E4E4E7",
        ).pack(side="left")

        ctk.CTkButton(
            bot_row,
            text="↓  Экспорт в CSV",
            command=self.export_csv,
            fg_color=C["btn_ghost"],
            hover_color=C["btn_ghost_hover"],
            border_color=C["border"],
            border_width=1,
            text_color=C["text"],
            font=self.font_small,
            corner_radius=10,
            height=34,
            width=142,
        ).pack(side="right")

        # --- Список сайтов + Поиск и фильтры ---
        list_box = ctk.CTkFrame(
            container,
            fg_color=C["surface"],
            border_color=C["border"],
            border_width=1,
            corner_radius=16,
        )
        list_box.pack(fill="both", expand=True)

        filter_bar = ctk.CTkFrame(list_box, fg_color="transparent")
        filter_bar.pack(fill="x", padx=16, pady=(12, 6))

        self.search_entry = ctk.CTkEntry(
            filter_bar,
            placeholder_text="Поиск по списку сайтов...",
            height=34,
            width=280,
            corner_radius=9,
            fg_color=C["input"],
            border_color=C["border"],
            border_width=1,
            text_color=C["text"],
            placeholder_text_color=C["dim"],
            font=self.font_small,
        )
        self.search_entry.pack(side="left")
        self.search_entry.bind("<KeyRelease>", lambda _: self.apply_filters())

        self.filter_seg = ctk.CTkSegmentedButton(
            filter_bar,
            values=["Все", "Доступны", "Ошибки"],
            command=lambda _: self.apply_filters(),
            fg_color=C["input"],
            selected_color=C["accent"],
            selected_hover_color=C["accent_hover"],
            unselected_color=C["input"],
            unselected_hover_color=C["btn_ghost"],
            text_color=C["text"],
            font=self.font_small,
            height=34,
            corner_radius=9,
        )
        self.filter_seg.set("Все")
        self.filter_seg.pack(side="right")

        col_head = ctk.CTkFrame(list_box, fg_color="transparent")
        col_head.pack(fill="x", padx=(18, 30), pady=(4, 4))
        self._configure_row_grid(col_head)

        headers = [
            (1, "САЙТ (URL)", "w"),
            (2, "СОСТОЯНИЕ", "w"),
            (3, "КОД", "center"),
            (4, "ОТВЕТ", "center"),
            (5, "ПРОВЕРКА", "center"),
            (6, "ДЕЙСТВИЯ", "e"),
        ]
        for col_idx, text, anchor in headers:
            ctk.CTkLabel(
                col_head,
                text=text,
                font=self.font_tiny,
                text_color=C["dim"],
                anchor=anchor,
            ).grid(row=0, column=col_idx, sticky="ew", padx=6)

        self.scroll_list = ctk.CTkScrollableFrame(
            list_box,
            fg_color="transparent",
            corner_radius=12,
            scrollbar_button_color=C["border"],
            scrollbar_button_hover_color=C["btn_ghost_hover"],
        )
        self.scroll_list.pack(fill="both", expand=True, padx=10, pady=(0, 8))

        self.empty_label = ctk.CTkLabel(
            self.scroll_list,
            text="По выбранному фильтру сайтов нет.",
            font=self.font_body,
            text_color=C["dim"],
        )

        # --- Нижняя строка состояния ---
        footer = ctk.CTkFrame(self, fg_color=C["surface"], corner_radius=0, height=34)
        footer.pack(fill="x", side="bottom")

        self.status_label = ctk.CTkLabel(
            footer,
            text="Готово к работе. Нажми «Проверить все».",
            font=self.font_small,
            text_color=C["muted"],
        )
        self.status_label.pack(side="left", padx=24, pady=6)

    @staticmethod
    def _configure_row_grid(frame):
        frame.grid_columnconfigure(0, minsize=14)
        frame.grid_columnconfigure(1, weight=1, minsize=190)
        frame.grid_columnconfigure(2, minsize=220)
        frame.grid_columnconfigure(3, minsize=62)
        frame.grid_columnconfigure(4, minsize=86)
        frame.grid_columnconfigure(5, minsize=142)
        frame.grid_columnconfigure(6, minsize=122)

    def create_site_row(self, url: str):
        card = ctk.CTkFrame(
            self.scroll_list,
            fg_color=C["card"],
            border_color=C["border"],
            border_width=1,
            corner_radius=12,
        )
        self._configure_row_grid(card)

        strip = ctk.CTkFrame(card, fg_color=C["dim"], width=4, height=26, corner_radius=2)
        strip.grid(row=0, column=0, padx=(10, 4), pady=10)

        short_url = url if len(url) <= 38 else url[:35] + "..."
        url_lbl = ctk.CTkLabel(
            card, text=short_url, font=self.font_body_bold, text_color=C["text"], anchor="w"
        )
        url_lbl.grid(row=0, column=1, sticky="ew", padx=6, pady=10)

        badge_wrap = ctk.CTkFrame(card, fg_color="transparent")
        badge_wrap.grid(row=0, column=2, sticky="w", padx=6, pady=8)

        badge = ctk.CTkFrame(badge_wrap, fg_color=C["wait_bg"], corner_radius=20)
        badge.pack(side="left")

        badge_lbl = ctk.CTkLabel(
            badge,
            text="◌  Ожидает проверки",
            font=self.font_small,
            text_color=C["wait_fg"],
        )
        badge_lbl.pack(padx=12, pady=4)

        code_lbl = ctk.CTkLabel(
            card, text="—", font=self.font_body_bold, text_color=C["muted"], anchor="center"
        )
        code_lbl.grid(row=0, column=3, sticky="ew", padx=6)

        ping_lbl = ctk.CTkLabel(
            card, text="—", font=self.font_body, text_color=C["muted"], anchor="center"
        )
        ping_lbl.grid(row=0, column=4, sticky="ew", padx=6)

        time_lbl = ctk.CTkLabel(
            card, text="—", font=self.font_small, text_color=C["dim"], anchor="center"
        )
        time_lbl.grid(row=0, column=5, sticky="ew", padx=6)

        actions = ctk.CTkFrame(card, fg_color="transparent")
        actions.grid(row=0, column=6, sticky="e", padx=(6, 12))

        ctk.CTkButton(
            actions,
            text="↻",
            command=lambda u=url: self.recheck_single_site(u),
            fg_color=C["btn_ghost"],
            hover_color=C["green"],
            text_color=C["text"],
            font=self.font_body_bold,
            width=32,
            height=30,
            corner_radius=8,
        ).pack(side="left", padx=(0, 5))

        ctk.CTkButton(
            actions,
            text="↗",
            command=lambda u=url: webbrowser.open(u),
            fg_color=C["btn_ghost"],
            hover_color=C["accent"],
            text_color=C["text"],
            font=self.font_body_bold,
            width=32,
            height=30,
            corner_radius=8,
        ).pack(side="left", padx=(0, 5))

        ctk.CTkButton(
            actions,
            text="✕",
            command=lambda u=url: self.delete_site(u),
            fg_color=C["btn_ghost"],
            hover_color=C["red"],
            text_color=C["muted"],
            font=self.font_small,
            width=32,
            height=30,
            corner_radius=8,
        ).pack(side="left")

        self.row_widgets[url] = {
            "card": card,
            "strip": strip,
            "badge": badge,
            "badge_lbl": badge_lbl,
            "code": code_lbl,
            "ping": ping_lbl,
            "time": time_lbl,
            "hovered": False,
            "flashing": False,
            "flash_job": None,
        }

        hover_targets = (card, url_lbl, badge_wrap, badge, badge_lbl, code_lbl, ping_lbl, time_lbl)
        for widget in hover_targets:
            widget.bind("<Enter>", lambda _, u=url: self._on_row_enter(u))
            widget.bind("<Leave>", lambda _, u=url: self._on_row_leave(u))

    def apply_filters(self):
        query = self.search_entry.get().strip().lower()
        mode = self.filter_seg.get()

        self.empty_label.pack_forget()
        visible_count = 0

        for url in self.sites:
            w = self.row_widgets.get(url)
            if not w:
                continue
            w["card"].pack_forget()

            matches_query = (not query) or (query in url.lower())
            tag = self.results.get(url, {}).get("tag")

            if mode == "Доступны":
                matches_mode = tag == "ok"
            elif mode == "Ошибки":
                matches_mode = tag == "err"
            else:
                matches_mode = True

            if matches_query and matches_mode:
                w["card"].pack(fill="x", pady=(0, 7), padx=2)
                visible_count += 1

        if visible_count == 0:
            self.empty_label.pack(pady=36)

    def _on_row_enter(self, url: str):
        w = self.row_widgets.get(url)
        if not w or w["hovered"]:
            return
        w["hovered"] = True
        w["card"].configure(fg_color=C["card_hover"])
        if not w["flashing"]:
            w["card"].configure(border_color=C["border_hover"])

    def _on_row_leave(self, url: str):
        w = self.row_widgets.get(url)
        if not w or not w["hovered"]:
            return
        card = w["card"]
        px, py = self.winfo_pointerxy()
        x1, y1 = card.winfo_rootx(), card.winfo_rooty()
        x2, y2 = x1 + card.winfo_width(), y1 + card.winfo_height()
        if x1 <= px <= x2 and y1 <= py <= y2:
            return
        w["hovered"] = False
        card.configure(fg_color=C["card"])
        if not w["flashing"]:
            card.configure(border_color=C["border"])

    def _flash_row_border(self, url: str, flash_color: str, step: int = 0, total_steps: int = 14):
        if not self.winfo_exists() or url not in self.row_widgets:
            return
        w = self.row_widgets[url]
        if step == 0:
            if w["flash_job"] is not None:
                self.after_cancel(w["flash_job"])
            w["flashing"] = True

        target_border = C["border_hover"] if w["hovered"] else C["border"]
        t = step / total_steps
        w["card"].configure(border_color=lerp_color(flash_color, target_border, t))

        if step < total_steps:
            w["flash_job"] = self.after(
                28, lambda: self._flash_row_border(url, flash_color, step + 1, total_steps)
            )
        else:
            w["flashing"] = False
            w["flash_job"] = None

    def _ensure_spinner_running(self):
        if self.spinner_job is None:
            self._tick_spinner()

    def _tick_spinner(self):
        if not self.winfo_exists():
            return
        if not self.pending_urls and not self.is_checking:
            self.spinner_job = None
            return

        frame = SPINNER_FRAMES[self.spinner_idx % len(SPINNER_FRAMES)]
        self.spinner_idx += 1

        if self.is_checking:
            self.check_btn.configure(text=f"{frame}  Проверяем...")

        for url in list(self.pending_urls):
            w = self.row_widgets.get(url)
            if w:
                w["badge_lbl"].configure(text=f"{frame}  Проверка...")

        self.spinner_job = self.after(85, self._tick_spinner)

    def _set_progress_target(self, target: float):
        self.progress_target = max(0.0, min(1.0, target))
        if self.progress_job is None:
            self._tick_progress()

    def _tick_progress(self):
        if not self.winfo_exists():
            return
        diff = self.progress_target - self.progress_current
        if abs(diff) < 0.006:
            self.progress_current = self.progress_target
            self.progress_bar.set(self.progress_current)
            self.progress_job = None
            return

        self.progress_current += diff * 0.24
        self.progress_bar.set(self.progress_current)
        self.progress_job = self.after(18, self._tick_progress)

    def _animate_stat_number(self, key: str, label, target: int, suffix: str = ""):
        if key in self.stat_jobs:
            self.after_cancel(self.stat_jobs.pop(key))

        start = self.stat_displayed.get(key, 0)
        if start == target:
            label.configure(text=f"{target}{suffix}")
            return

        steps = 10

        def step_fn(i: int):
            if not self.winfo_exists():
                return
            t = i / steps
            eased = 1 - (1 - t) ** 2
            val = round(start + (target - start) * eased)
            self.stat_displayed[key] = val
            label.configure(text=f"{val}{suffix}")
            if i < steps:
                self.stat_jobs[key] = self.after(20, lambda: step_fn(i + 1))
            else:
                self.stat_jobs.pop(key, None)

        step_fn(1)

    def render_all_rows(self):
        for w in self.row_widgets.values():
            w["card"].destroy()
        self.row_widgets.clear()
        for url in self.sites:
            self.create_site_row(url)
        self.apply_filters()

    def load_sites(self) -> list:
        if os.path.exists(DATA_FILE):
            try:
                with open(DATA_FILE, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    if isinstance(data, list):
                        return data
            except (json.JSONDecodeError, OSError):
                pass
        return DEFAULT_SITES.copy()

    def save_sites(self):
        with open(DATA_FILE, "w", encoding="utf-8") as f:
            json.dump(self.sites, f, ensure_ascii=False, indent=2)

    def update_stats(self, animate: bool = True):
        total = len(self.sites)
        ok_count = sum(1 for u in self.sites if self.results.get(u, {}).get("tag") == "ok")
        err_count = sum(1 for u in self.sites if self.results.get(u, {}).get("tag") == "err")
        pings = [
            self.results[u]["ping_ms"]
            for u in self.sites
            if u in self.results and self.results[u].get("ping_ms") is not None
        ]
        avg_ping_val = round(sum(pings) / len(pings)) if pings else None

        if animate:
            self._animate_stat_number("total", self.stat_total, total)
            self._animate_stat_number("ok", self.stat_ok, ok_count)
            self._animate_stat_number("err", self.stat_err, err_count)
            if avg_ping_val is not None:
                self._animate_stat_number("ping", self.stat_ping, avg_ping_val, " мс")
            else:
                if "ping" in self.stat_jobs:
                    self.after_cancel(self.stat_jobs.pop("ping"))
                self.stat_displayed["ping"] = 0
                self.stat_ping.configure(text="—")
        else:
            self.stat_displayed.update(
                {"total": total, "ok": ok_count, "err": err_count, "ping": avg_ping_val or 0}
            )
            self.stat_total.configure(text=str(total))
            self.stat_ok.configure(text=str(ok_count))
            self.stat_err.configure(text=str(err_count))
            self.stat_ping.configure(text=f"{avg_ping_val} мс" if avg_ping_val is not None else "—")

    def set_row_pending(self, url: str):
        w = self.row_widgets.get(url)
        if not w:
            return
        self.pending_urls.add(url)
        w["strip"].configure(fg_color=C["accent"])
        w["badge"].configure(fg_color=C["wait_bg"])
        w["badge_lbl"].configure(text=f"{SPINNER_FRAMES[0]}  Проверка...", text_color=C["wait_fg"])
        w["code"].configure(text="—", text_color=C["muted"])
        w["ping"].configure(text="—", text_color=C["muted"])
        self._ensure_spinner_running()

    def add_site(self):
        raw_url = self.url_entry.get()
        url, err = normalize_and_validate_url(raw_url)
        if err:
            messagebox.showwarning("Некорректный адрес", err)
            self.add_log("WARN", f"Отклонён некорректный ввод: '{raw_url.strip()}' ({err})")
            return

        if url in self.sites:
            messagebox.showinfo("Уже есть", "Этот сайт уже добавлен в список.")
            return

        self.sites.append(url)
        self.save_sites()
        self.create_site_row(url)
        self.set_row_pending(url)
        self.url_entry.delete(0, "end")
        self.apply_filters()
        self.update_stats()
        self.add_log("INFO", f"Добавлен сайт: {url}")

        timeout = self.get_timeout()
        threading.Thread(
            target=self._check_one_and_update, args=(url, timeout), daemon=True
        ).start()

    def recheck_single_site(self, url: str):
        if url in self.pending_urls:
            return
        self.set_row_pending(url)
        self.status_label.configure(text=f"Проверяем {url}...")
        self.add_log("INFO", f"Запущена одиночная проверка: {url}")
        timeout = self.get_timeout()
        threading.Thread(
            target=self._check_one_and_update, args=(url, timeout), daemon=True
        ).start()

    def delete_site(self, url: str):
        if url in self.sites:
            self.sites.remove(url)
        self.pending_urls.discard(url)
        self.results.pop(url, None)
        w = self.row_widgets.pop(url, None)
        if w:
            if w["flash_job"] is not None:
                self.after_cancel(w["flash_job"])
            w["card"].destroy()
        self.save_sites()
        self.apply_filters()
        self.update_stats()
        self.status_label.configure(text=f"Удален: {url}")
        self.add_log("INFO", f"Удален сайт: {url}")

    def get_timeout(self) -> float:
        try:
            val = float(self.timeout_box.get().strip())
            return max(1.0, min(val, 60.0))
        except ValueError:
            return 5.0

    def check_site_request(self, url: str, timeout: float) -> dict:
        headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) SiteMonitor/2.0"}
        now = datetime.now().strftime("%H:%M:%S  %d.%m.%Y")
        start = time.perf_counter()

        try:
            response = requests.get(url, timeout=timeout, headers=headers, allow_redirects=True)
            elapsed_ms = round((time.perf_counter() - start) * 1000)
            code = response.status_code

            if 200 <= code < 300:
                status, icon, tag = "Доступен", "●", "ok"
            elif 300 <= code < 400:
                status, icon, tag = "Редирект", "▲", "warn"
            elif 400 <= code < 500:
                status, icon, tag = f"Ошибка клиента ({code})", "✕", "err"
            else:
                status, icon, tag = f"Ошибка сервера ({code})", "✕", "err"

            return {
                "url": url,
                "status": status,
                "display_status": f"{icon}  {status}",
                "code": str(code),
                "ping": f"{elapsed_ms} мс",
                "ping_ms": elapsed_ms,
                "checked_at": now,
                "tag": tag,
            }

        except requests.exceptions.Timeout:
            return self._error_result(url, f"Таймаут (>{timeout:g} с)", now)
        except requests.exceptions.SSLError:
            return self._error_result(url, "Ошибка SSL-сертификата", now)
        except requests.exceptions.ConnectionError:
            return self._error_result(url, "Нет связи / сайт не найден", now)
        except requests.exceptions.RequestException as e:
            return self._error_result(url, f"Ошибка: {type(e).__name__}", now)

    @staticmethod
    def _error_result(url: str, status: str, now: str) -> dict:
        return {
            "url": url,
            "status": status,
            "display_status": f"✕  {status}",
            "code": "—",
            "ping": "—",
            "ping_ms": None,
            "checked_at": now,
            "tag": "err",
        }

    def _check_one_and_update(self, url: str, timeout: float):
        res = self.check_site_request(url, timeout)
        self.after(0, self.apply_result, res, False)

    def apply_result(self, res: dict, from_batch: bool = True):
        if not self.winfo_exists():
            return
        url = res["url"]
        self.pending_urls.discard(url)

        if url not in self.row_widgets:
            return

        prev_tag = self.results.get(url, {}).get("tag")
        self.results[url] = res
        w = self.row_widgets[url]
        tag = res["tag"]

        styles = {
            "ok": (C["ok_fg"], C["ok_bg"], C["ok_fg"]),
            "warn": (C["warn_fg"], C["warn_bg"], C["warn_fg"]),
            "err": (C["err_fg"], C["err_bg"], C["err_fg"]),
        }
        strip_col, bg_col, fg_col = styles.get(tag, (C["dim"], C["wait_bg"], C["wait_fg"]))

        w["strip"].configure(fg_color=strip_col)
        w["badge"].configure(fg_color=bg_col)
        w["badge_lbl"].configure(text=res["display_status"], text_color=fg_col)
        w["code"].configure(text=res["code"], text_color=fg_col if res["code"] != "—" else C["dim"])
        w["ping"].configure(text=res["ping"], text_color=C["text"] if res["ping"] != "—" else C["dim"])
        w["time"].configure(text=res["checked_at"], text_color=C["muted"])

        self._flash_row_border(url, strip_col)
        self.apply_filters()
        self.update_stats()

        # Логирование и звуковое уведомление при сбое
        if tag == "err":
            self.add_log("ERROR", f"{url} -> {res['status']}")
            self.play_error_sound()
        elif prev_tag == "err" and tag == "ok":
            self.add_log("OK", f"{url} восстановил работу ({res['ping']})")
        else:
            self.add_log("OK", f"{url} -> {res['status']} ({res['code']}, {res['ping']})")

        if not from_batch:
            self.status_label.configure(text=f"Проверен {url}  •  {res['status']}")

        if from_batch and self.progress_total > 0:
            self.progress_done += 1
            self._set_progress_target(self.progress_done / self.progress_total)

    def start_check_all(self):
        if self.is_checking or not self.sites:
            return

        self.is_checking = True
        self.progress_total = len(self.sites)
        self.progress_done = 0
        self.progress_current = 0.0
        self.progress_bar.configure(progress_color=C["accent"])
        self.progress_bar.set(0.05)
        self._set_progress_target(0.08)

        self.check_btn.configure(
            state="disabled", text=f"{SPINNER_FRAMES[0]}  Проверяем...", fg_color=C["border"]
        )
        self.status_label.configure(text="Проверяем сайты...")
        self.add_log("INFO", f"Запущена пакетная проверка ({len(self.sites)} шт.)")

        for url in self.sites:
            self.set_row_pending(url)

        timeout = self.get_timeout()
        sites_snapshot = list(self.sites)
        threading.Thread(
            target=self._run_batch_check, args=(sites_snapshot, timeout), daemon=True
        ).start()

    def _run_batch_check(self, urls: list, timeout: float):
        with ThreadPoolExecutor(max_workers=10) as pool:
            futures = [pool.submit(self.check_site_request, url, timeout) for url in urls]
            for future in futures:
                res = future.result()
                self.after(0, self.apply_result, res, True)

        self.after(0, self._finish_batch_check)

    def _finish_batch_check(self):
        if not self.winfo_exists():
            return
        self.is_checking = False
        self.check_btn.configure(state="normal", text="▶  Проверить все", fg_color=C["green"])

        ok_count = sum(1 for u in self.sites if self.results.get(u, {}).get("tag") == "ok")
        has_errors = any(self.results.get(u, {}).get("tag") == "err" for u in self.sites)
        self.progress_bar.configure(progress_color=C["red"] if has_errors else C["green"])
        self._set_progress_target(1.0)

        now = datetime.now().strftime("%H:%M:%S")
        self.status_label.configure(
            text=f"Готово ({now})  •  Доступно: {ok_count} из {len(self.sites)}"
        )
        self.add_log("INFO", f"Пакетная проверка завершена. Доступно: {ok_count} из {len(self.sites)}")

    def toggle_auto_check(self):
        if self.auto_var.get():
            self.status_label.configure(text="Автопроверка включена.")
            self.add_log("INFO", f"Включена автопроверка (интервал: {self.interval_box.get()} сек)")
            self.schedule_auto_check(run_now=True)
        else:
            if self.auto_job is not None:
                self.after_cancel(self.auto_job)
                self.auto_job = None
            self.status_label.configure(text="Автопроверка выключена.")
            self.add_log("INFO", "Автопроверка выключена.")

    def schedule_auto_check(self, run_now: bool = False):
        if not self.auto_var.get():
            return
        if run_now:
            self.start_check_all()

        try:
            interval_sec = max(5, int(self.interval_box.get().strip()))
        except ValueError:
            interval_sec = 30

        self.auto_job = self.after(
            interval_sec * 1000, lambda: self.schedule_auto_check(run_now=True)
        )

    def export_csv(self):
        if not self.results:
            messagebox.showinfo("Пусто", "Сначала нажми «Проверить все», чтобы было что сохранять.")
            return

        file_path = filedialog.asksaveasfilename(
            defaultextension=".csv",
            filetypes=[("CSV таблица", "*.csv")],
            initialfile=f"report_{datetime.now().strftime('%Y%m%d_%H%M')}.csv",
            title="Сохранить отчет",
        )
        if not file_path:
            return

        try:
            with open(file_path, "w", newline="", encoding="utf-8-sig") as f:
                writer = csv.writer(f, delimiter=";")
                writer.writerow(["URL", "Состояние", "HTTP-код", "Время ответа", "Время проверки"])
                for url in self.sites:
                    r = self.results.get(url)
                    if r:
                        writer.writerow(
                            [r["url"], r["status"], r["code"], r["ping"], r["checked_at"]]
                        )
            self.add_log("INFO", f"Экспортирован CSV-отчет: {file_path}")
            messagebox.showinfo("Готово", f"Отчет сохранен:\n{file_path}")
        except OSError as e:
            messagebox.showerror("Ошибка сохранения", str(e))


if __name__ == "__main__":
    app = SiteMonitorApp()
    app.mainloop()