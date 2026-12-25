"""
ar_wheel_config: настройка руля Ardor Gaming Silverstone V2 с ПК по Bluetooth. Версия 1.0 (первая версия).

Команды взяты из приложения Racing Wheel, других байтов программа не шлёт.
Установка:  pip install bleak pygame vgamepad      (vgamepad нужен только для вкладки «Геймпад Xbox»)
Запуск:     python ar_wheel_config.py

Перед запуском: руль подключён к ПК по USB, приложение на телефоне закрыто
(руль принимает только одно Bluetooth-подключение), Bluetooth на ПК включён.
Проект не связан с Ardor Gaming и разработчиком приложения. Используйте на свой риск.
"""
import asyncio
import json
import math
import os
import platform
import queue
import re
import shutil
import struct
import threading
import time
import traceback
import webbrowser
import tkinter as tk
from pathlib import Path
from urllib.parse import urlencode
from tkinter import filedialog, messagebox, simpledialog, ttk

os.environ.setdefault("SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS", "1")
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
try:
    import pygame
    HAVE_PYGAME = True
except Exception:
    HAVE_PYGAME = False
try:
    import vgamepad as vg
    HAVE_VG, VG_ERROR = True, ""
except Exception as _e:
    vg, HAVE_VG, VG_ERROR = None, False, str(_e)

from bleak import BleakClient, BleakScanner

VERSION = "1.0.0"
# Адрес репозитория для кнопок «Сообщить об ошибке» и «Предложить идею».
# Замените Sk1LeT1k на своё имя на GitHub (скрипт tools/set_repo.py делает это сам).
REPO = "Sk1LeT1k/ar_wheel_config"

# ====================== протокол ======================
CH_WRITE = "0000ffe1-0000-1000-8000-00805f9b34fb"
CH_NOTIFY = "0000ffe2-0000-1000-8000-00805f9b34fb"
MODE_DINPUT, MODE_XINPUT = 1, 2
X_MAX, Y_MAX = 4095, 65535
PEDALS = {3: "Газ", 4: "Тормоз", 5: "Сцепление"}
DEFAULT_CURVE = [(819, 13107), (1638, 26214), (2457, 39321), (3276, 52428)]

# Порядок «целей» назначения кнопок в профилях руля 0, 1 и 2
KEY_SEQ = {0: [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 17, 16],
           1: [14, 15, 47, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33],
           2: [34, 35]}
TARGET_NAMES = {
    0: "View", 1: "L3", 2: "R3", 3: "Menu", 4: "Крестовина вверх", 5: "Крестовина вправо",
    6: "Крестовина вниз", 7: "Крестовина влево", 8: "Y", 9: "B", 10: "A", 11: "X",
    12: "L1 (левый рычаг)", 13: "R1 (правый рычаг)", 14: "L2", 15: "R2",
    16: "MODE / Home (центр)", 17: "Share (верхняя)", 20: "Педаль газа", 21: "Педаль тормоза",
    22: "Педаль сцепления", 23: "LO-HI вверх", 24: "LO-HI вниз", 25: "Ручник",
    26: "Переключатель передач", 27: "Передача 1", 28: "Передача 2", 29: "Передача 3",
    30: "Передача 4", 31: "Передача 5", 32: "Передача 6", 33: "Передача R",
    34: "Руль влево (кнопка)", 35: "Руль вправо (кнопка)"}
REPL = {4: "Крестовина вверх", 6: "Крестовина вниз", 7: "Крестовина влево", 5: "Крестовина вправо",
        0: "View", 3: "Menu", 16: "Home", 17: "Share", 12: "L1 / LB", 13: "R1 / RB", 14: "L2",
        15: "R2", 1: "L3", 2: "R3", 10: "A", 9: "B", 11: "X", 8: "Y", 20: "Газ", 21: "Тормоз",
        22: "Сцепление", 25: "Ручник", 26: "Переключатель передач", 34: "Руль влево",
        35: "Руль вправо", 48: "Мышь: левая", 49: "Мышь: правая", 50: "Мышь: средняя"}
for _i in range(6):
    REPL[27 + _i] = f"Передача {_i + 1}"
REPL[33] = "Передача R"
for _i, _ch in enumerate("ABCDEFGHIJKLMNOPQRSTUVWXYZ"):
    REPL[64 + _i] = f"Клавиша {_ch}"
for _i in range(9):
    REPL[90 + _i] = f"Клавиша {_i + 1}"
REPL[99] = "Клавиша 0"
for _i in range(12):
    REPL[100 + _i] = f"Клавиша F{_i + 1}"
REPL.update({112: "Клавиша Esc", 116: "Клавиша Tab", 118: "Клавиша Ctrl", 119: "Клавиша Shift",
             120: "Клавиша Alt", 126: "Клавиша Enter", 127: "Клавиша Backspace",
             136: "Клавиша Пробел", 137: "Клавиша «вверх»", 138: "Клавиша «вниз»", 139: "Клавиша «влево»",
             140: "Клавиша «вправо»"})
REPL_BY_NAME = {v: k for k, v in REPL.items()}


def pkt_read_state():
    return bytes([80, 1])


def pkt_read_profile(mode, num):
    return bytes([81, mode, num])


def pkt_switch_mode(mode):
    return bytes([83, 1, mode])


def pkt_mapping(mode, target, replace):
    return bytes([83, 2, mode, target, replace])


def pkt_angle(angle):
    return bytes([83, 4, 1, 1, angle & 255, (angle >> 8) & 255])


def pkt_force(spring, damper, friction, inertia):
    return bytes([83, 9, 1, spring, damper, friction, inertia])


def pkt_ffb(mode, strength, reverse):
    return bytes([83, 3, mode, strength, 1 if reverse else 0])


def pkt_reset(mode):
    return bytes([83, 8, mode])


def pkt_curve(mode, num, points):
    """points: 4 пары (x 0..4095, y 0..65535). Пакет 20 байт."""
    buf = bytearray(20)
    buf[0], buf[1], buf[2] = 82, mode, num
    pos = 3
    for x, y in points:
        struct.pack_into("<HH", buf, pos, x, y)
        pos += 4
    return bytes(buf)


def hexs(data):
    return " ".join(f"{b:02x}" for b in data)


# ====================== настройки и профили ======================
CFG_DIR = Path.home() / ".ar_wheel_config"
PROF_DIR = CFG_DIR / "profiles"
CFG_FILE = CFG_DIR / "config.json"
_OLD_DIR = Path.home() / ".silverstone_wheel_config"
if not CFG_DIR.exists() and _OLD_DIR.exists():
    try:
        shutil.copytree(_OLD_DIR, CFG_DIR)
    except Exception:
        pass


def load_cfg():
    try:
        return json.loads(CFG_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_cfg(cfg):
    try:
        CFG_DIR.mkdir(parents=True, exist_ok=True)
        CFG_FILE.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


def list_profiles():
    try:
        return sorted(p.stem for p in PROF_DIR.glob("*.json"))
    except Exception:
        return []


# ====================== цвета и тексты ======================
BG, PANEL, PANEL2 = "#0e0e10", "#18181b", "#232327"
RED, RED_D = "#e11d2a", "#8f1019"
TXT, MUTED, OK = "#f4f4f5", "#8b8b93", "#34d27b"

# Кнопки руля в режиме D-Input (нумерация с нуля, по таблице из инструкции)
BTN = {0: "A", 1: "B", 2: "X", 3: "Y", 4: "L1\nлев. рычаг", 5: "R1\nправ. рычаг", 6: "L2", 7: "R2",
       8: "View", 9: "Menu", 10: "L3", 11: "R3", 12: "MODE\nцентр", 13: "Share\nверхняя", 14: "PROG",
       15: "Ручник", 16: "Перед. 1", 17: "Перед. 2", 18: "Перед. 3", 19: "Перед. 4",
       20: "Перед. 5", 21: "Перед. 6", 22: "R", 23: "LO-HI"}
GEARS = {16: "1", 17: "2", 18: "3", 19: "4", 20: "5", 21: "6", 22: "R"}

HELP_TEXT = """КАЛИБРОВКА (по инструкции производителя)

Педали
1. Нажмите одновременно L1, L2 и L3. Индикатор начнёт медленно мигать.
2. По очереди нажмите до упора: сцепление (левая), тормоз (средняя), газ (правая).
3. Когда индикатор снова медленно мигает, нажмите вместе View и Menu. Индикатор загорится: калибровка завершена.
Если педаль не нажата до упора, она потом не будет работать. Если газ работает как кнопка, педали нужно откалибровать.

Руль
1. Отключите USB и блок питания.
2. Зажмите A и B и подключите руль к ПК. Индикатор начнёт мигать белым.
3. Поставьте руль в нужное положение (по центру) и зафиксируйте.
4. Нажмите View + Menu. Индикатор загорится красным.
Отклонение руля до 3° в центре считается нормой.

ПЕРЕКЛЮЧАТЕЛИ НА РУЛЕ
• Переключатель на задней стороне корпуса: 270° или 900°. Он ограничивает угол поворота: если он стоит на 270°, программа не сможет поставить 900°.
• MODE (центральная кнопка): зажмите на 3 секунды, чтобы переключить D-Input и X-Input.
• PROG: назначение кнопок прямо на руле (см. инструкцию). То же можно сделать на вкладке «Кнопки».

ПОЛЕЗНО ЗНАТЬ
• В играх, где руль определяется как геймпад (например, Forza Horizon, SnowRunner), руль может быть тугим. Тогда отключите блок питания руля: он будет крутиться легко, но без обратной связи.
• В симуляторах (Euro Truck Simulator 2, Dirt Rally) блок питания должен быть подключён, а силу обратной связи 0–100 задают в настройках игры.
• В режиме X-Input игра сразу видит руль как геймпад Xbox со стандартными кнопками. Сцепления и коробки передач в этом режиме нет.
"""


# ====================== Bluetooth в отдельном потоке ======================
class Link:
    def __init__(self, events):
        self.events = events
        self.loop = asyncio.new_event_loop()
        threading.Thread(target=self.loop.run_forever, daemon=True).start()
        self.client = None
        self.q = None
        self.ack = None

    def run(self, coro):
        return asyncio.run_coroutine_threadsafe(coro, self.loop)

    def emit(self, kind, payload=None):
        self.events.put((kind, payload))

    def _on_notify(self, _handle, data):
        if self.ack is not None:
            self.ack.set()
        self.emit("notify", bytes(data))

    async def scan(self):
        try:
            devs = await BleakScanner.discover(timeout=8.0)
            self.emit("scan", [(d.name, d.address) for d in devs if d.name])
        except Exception as e:
            self.emit("status", f"Ошибка поиска: {e}")

    async def auto_connect(self, address):
        try:
            self.emit("status", "Автоподключение к сохранённому рулю...")
            dev = await BleakScanner.find_device_by_address(address, timeout=8.0)
            if dev is None:
                self.emit("status", "Сохранённый руль не найден. Нажмите «Найти руль».")
                return
        except Exception as e:
            self.emit("status", f"Ошибка автоподключения: {e}")
            return
        await self.connect(address)

    async def connect(self, address):
        try:
            self.client = BleakClient(
                address, disconnected_callback=lambda c: self.emit("disconnected"))
            await self.client.connect()
            self.ack = asyncio.Event()
            await self.client.start_notify(CH_NOTIFY, self._on_notify)
            self.q = asyncio.Queue()
            asyncio.create_task(self._writer())
            self.emit("connected", address)
        except Exception as e:
            self.emit("status", f"Не удалось подключиться: {e}")

    async def disconnect(self):
        if self.client:
            try:
                await self.client.disconnect()
            except Exception:
                pass

    async def _writer(self):
        while True:
            data = await self.q.get()
            self.ack.clear()
            self.emit("tx", data)
            try:
                await self.client.write_gatt_char(CH_WRITE, data, response=True)
            except Exception as e:
                self.emit("status", f"Ошибка записи: {e}")
                continue
            try:
                await asyncio.wait_for(self.ack.wait(), 0.8)
            except asyncio.TimeoutError:
                self.emit("log", "Руль не ответил на команду за 0,8 с")
            await asyncio.sleep(0.05)

    def send(self, data):
        if self.q is not None:
            self.loop.call_soon_threadsafe(self.q.put_nowait, bytes(data))


# ====================== виртуальный геймпад Xbox 360 ======================
class Bridge:
    TAP = 0.08

    def __init__(self):
        self.pad = None
        self.error = ""
        self.pressed = set()
        self.taps = {}
        self.prev_gear = 0
        self.last_gear = 0

    def start(self):
        if not HAVE_VG:
            self.error = "Не установлен vgamepad (pip install vgamepad) или драйвер ViGEmBus. " + VG_ERROR
            return False
        try:
            self.pad = vg.VX360Gamepad()
        except Exception as e:
            self.error = f"Не удалось создать геймпад: {e}"
            return False
        b = vg.XUSB_BUTTON
        self.map = {0: b.XUSB_GAMEPAD_A, 1: b.XUSB_GAMEPAD_B, 2: b.XUSB_GAMEPAD_X,
                    3: b.XUSB_GAMEPAD_Y, 4: b.XUSB_GAMEPAD_LEFT_SHOULDER,
                    5: b.XUSB_GAMEPAD_RIGHT_SHOULDER, 8: b.XUSB_GAMEPAD_BACK,
                    9: b.XUSB_GAMEPAD_START, 10: b.XUSB_GAMEPAD_LEFT_THUMB,
                    11: b.XUSB_GAMEPAD_RIGHT_THUMB, 12: b.XUSB_GAMEPAD_GUIDE,
                    15: b.XUSB_GAMEPAD_B}
        self.up, self.down = b.XUSB_GAMEPAD_A, b.XUSB_GAMEPAD_X
        self.dp = (b.XUSB_GAMEPAD_DPAD_UP, b.XUSB_GAMEPAD_DPAD_DOWN,
                   b.XUSB_GAMEPAD_DPAD_LEFT, b.XUSB_GAMEPAD_DPAD_RIGHT)
        self.pressed, self.taps = set(), {}
        return True

    def stop(self):
        if self.pad is not None:
            try:
                self.pad.reset()
                self.pad.update()
            except Exception:
                pass
        self.pad = None

    def update(self, js, steer, gas, brake, hat, gain, dz, sequential, buttons_only=False):
        pad, now = self.pad, time.monotonic()
        want = set()
        nb = js.get_numbuttons()
        for i, xb in self.map.items():
            if i < nb and js.get_button(i):
                want.add(xb)
        for on, xb in zip(hat, self.dp):
            if on:
                want.add(xb)
        if sequential:
            g = 0
            for i in range(16, 23):
                if i < nb and js.get_button(i):
                    g = -1 if i == 22 else i - 15
            if g != self.prev_gear and g != 0:
                if g > 0 and self.last_gear > 0 and g != self.last_gear:
                    self.taps[self.up if g > self.last_gear else self.down] = now + self.TAP
                self.last_gear = g
            self.prev_gear = g
        for xb, until in list(self.taps.items()):
            if now < until:
                want.add(xb)
            else:
                del self.taps[xb]
        for xb in want - self.pressed:
            pad.press_button(button=xb)
        for xb in self.pressed - want:
            pad.release_button(button=xb)
        self.pressed = want
        x = 0.0 if abs(steer) < dz else max(-1.0, min(1.0, steer * gain))
        lt, rt = brake, gas
        if buttons_only:
            x, lt, rt = 0.0, 0.0, 0.0
        if 6 < nb and js.get_button(6):
            lt = 1.0
        if 7 < nb and js.get_button(7):
            rt = 1.0
        pad.left_joystick_float(x_value_float=x, y_value_float=0.0)
        pad.left_trigger_float(value_float=lt)
        pad.right_trigger_float(value_float=rt)
        pad.update()


# ====================== редактор кривой мышью ======================
class CurveEditor(tk.Canvas):
    W, H, P = 270, 220, 24

    def __init__(self, parent, on_change=None):
        super().__init__(parent, width=self.W, height=self.H, bg=PANEL2, highlightthickness=0)
        self.pts = [[x * 100 / X_MAX, y * 100 / Y_MAX] for x, y in DEFAULT_CURVE]
        self.drag = None
        self.on_change = on_change
        self.bind("<ButtonPress-1>", self.press)
        self.bind("<B1-Motion>", self.motion)
        self.bind("<ButtonRelease-1>", self.release)
        self.redraw()

    def px(self, x, y):
        return (self.P + (self.W - 2 * self.P) * x / 100,
                self.H - self.P - (self.H - 2 * self.P) * y / 100)

    def unpx(self, px, py):
        return ((px - self.P) * 100 / (self.W - 2 * self.P),
                (self.H - self.P - py) * 100 / (self.H - 2 * self.P))

    def press(self, e):
        best, dist = None, 18
        for i, (x, y) in enumerate(self.pts):
            cx, cy = self.px(x, y)
            d = math.hypot(cx - e.x, cy - e.y)
            if d < dist:
                best, dist = i, d
        self.drag = best

    def motion(self, e):
        if self.drag is None:
            return
        x, y = self.unpx(e.x, e.y)
        lo = self.pts[self.drag - 1][0] + 1 if self.drag > 0 else 1
        hi = self.pts[self.drag + 1][0] - 1 if self.drag < 3 else 99
        ylo = self.pts[self.drag - 1][1] if self.drag > 0 else 0
        yhi = self.pts[self.drag + 1][1] if self.drag < 3 else 100
        self.pts[self.drag] = [round(max(lo, min(hi, x))), round(max(ylo, min(yhi, y)))]
        self.redraw()

    def release(self, _e):
        if self.drag is not None and self.on_change:
            self.on_change()
        self.drag = None

    def set_points(self, pts):
        self.pts = [[float(x), float(y)] for x, y in pts]
        self.redraw()

    def get_points(self):
        return [(x, y) for x, y in self.pts]

    def redraw(self):
        self.delete("all")
        p, w, h = self.P, self.W, self.H
        for k in (0, 25, 50, 75, 100):
            x1, y1 = self.px(k, 0)
            x2, y2 = self.px(k, 100)
            self.create_line(x1, y1, x2, y2, fill="#33333a")
            x1, y1 = self.px(0, k)
            x2, y2 = self.px(100, k)
            self.create_line(x1, y1, x2, y2, fill="#33333a")
        self.create_text(w / 2, h - 7, text="нажатие педали, %", fill=MUTED, font=("Segoe UI", 8))
        self.create_text(12, h / 2, text="отклик", fill=MUTED, font=("Segoe UI", 8), angle=90)
        line = [self.px(0, 0)] + [self.px(x, y) for x, y in self.pts] + [self.px(100, 100)]
        self.create_line(*[c for pt in line for c in pt], fill=RED, width=2)
        for i, (x, y) in enumerate(self.pts):
            cx, cy = self.px(x, y)
            self.create_oval(cx - 6, cy - 6, cx + 6, cy + 6, fill=TXT, outline=RED, width=2)
            self.create_text(cx, cy - 15, text=f"{round(x)}/{round(y)}", fill=TXT,
                             font=("Segoe UI", 8))


# ====================== окно ======================
class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f"ar_wheel_config v{VERSION}")
        self.geometry("1000x880")
        self.minsize(940, 780)
        self.configure(bg=BG)
        self.cfg = load_cfg()
        self.events = queue.Queue()
        self.link = Link(self.events)
        self.bridge = Bridge()
        self.mode = MODE_DINPUT
        self.caps = {"angle": True, "ffb": True, "force": True}
        self.found, self.connected = [], False
        self.verify_pending, self.want = False, {}
        self.keymap = {}
        self.curve_check = None
        self.js, self.js_next_scan, self.tick_n, self.last_err = None, 0.0, 0, ""
        self.prange = {}
        self.scales, self.cap_labels, self.info = {}, {}, {}
        self.ax_vars = {"steer": tk.IntVar(value=0), "gas": tk.IntVar(value=2),
                        "brake": tk.IntVar(value=5), "clutch": tk.IntVar(value=6)}
        self.style_setup()
        self.build()
        if HAVE_PYGAME:
            pygame.init()
            pygame.joystick.init()
        self.after(100, self.poll)
        self.after(20, self.joy_tick)
        if self.cfg.get("minimized"):
            self.after(200, self.iconify)
        if self.cfg.get("bridge_auto"):
            self.after(800, self.auto_bridge)
        if self.cfg.get("auto") and self.cfg.get("address"):
            self.after(600, lambda: self.link.run(self.link.auto_connect(self.cfg["address"])))
        self.protocol("WM_DELETE_WINDOW", self.on_close)

    # ---------- оформление ----------
    def style_setup(self):
        st = ttk.Style(self)
        st.theme_use("clam")
        st.configure(".", background=BG, foreground=TXT, fieldbackground=PANEL2)
        st.configure("TFrame", background=BG)
        st.configure("TLabel", background=BG, foreground=TXT)
        st.configure("TNotebook", background=BG, borderwidth=0)
        st.configure("TNotebook.Tab", background=PANEL2, foreground=MUTED,
                     padding=(14, 8), borderwidth=0, font=("Segoe UI", 10, "bold"))
        st.map("TNotebook.Tab", background=[("selected", RED)], foreground=[("selected", TXT)])
        st.configure("TCombobox", fieldbackground=PANEL2, background=PANEL2, foreground=TXT,
                     arrowcolor=TXT, bordercolor=PANEL2, lightcolor=PANEL2, darkcolor=PANEL2)
        st.map("TCombobox", fieldbackground=[("readonly", PANEL2)], foreground=[("readonly", TXT)])
        st.configure("TSpinbox", fieldbackground=PANEL2, background=PANEL2, foreground=TXT,
                     arrowcolor=TXT, bordercolor=PANEL2)
        st.configure("TCheckbutton", background=PANEL, foreground=TXT)
        st.map("TCheckbutton", background=[("active", PANEL)])
        st.configure("Treeview", background=PANEL2, foreground=TXT, fieldbackground=PANEL2,
                     rowheight=24, borderwidth=0)
        st.map("Treeview", background=[("selected", RED)], foreground=[("selected", TXT)])
        st.configure("Treeview.Heading", background=PANEL, foreground=TXT, relief="flat",
                     font=("Segoe UI", 10, "bold"))
        st.configure("Red.Horizontal.TScale", background=RED, troughcolor="#2b2b30", bordercolor=PANEL,
                     lightcolor=RED, darkcolor=RED, sliderlength=22)
        st.map("Red.Horizontal.TScale", background=[("active", RED_D), ("disabled", "#44444a")],
               lightcolor=[("disabled", "#44444a")], darkcolor=[("disabled", "#44444a")])
        st.configure("Vertical.TScrollbar", background=PANEL2, troughcolor=PANEL, arrowcolor=TXT)
        self.option_add("*TCombobox*Listbox.background", PANEL2)
        self.option_add("*TCombobox*Listbox.foreground", TXT)
        self.option_add("*TCombobox*Listbox.selectBackground", RED)

    def btn(self, parent, text, cmd, primary=False, width=None):
        b = tk.Button(parent, text=text, command=cmd, bd=0, relief="flat", cursor="hand2",
                      bg=RED if primary else PANEL2, fg=TXT,
                      activebackground=RED_D if primary else "#33333a", activeforeground=TXT,
                      font=("Segoe UI", 11 if primary else 10, "bold"),
                      padx=18 if primary else 12, pady=9 if primary else 6)
        if width:
            b.config(width=width)
        return b

    def card(self, parent, title=None):
        f = tk.Frame(parent, bg=PANEL, padx=14, pady=10)
        if title:
            tk.Label(f, text=title, bg=PANEL, fg=RED, font=("Segoe UI", 11, "bold")).pack(anchor="w")
        return f

    def check(self, parent, text, var, cmd=None):
        return tk.Checkbutton(parent, text=text, variable=var, command=cmd, bg=PANEL, fg=TXT,
                              selectcolor=PANEL2, activebackground=PANEL, activeforeground=TXT,
                              font=("Segoe UI", 10), bd=0, highlightthickness=0)

    # ---------- каркас ----------
    def build(self):
        head = tk.Frame(self, bg=BG)
        head.pack(fill="x", padx=14, pady=(12, 4))
        tk.Label(head, text="ar_wheel", bg=BG, fg=TXT, font=("Segoe UI", 18, "bold")).pack(side="left")
        tk.Label(head, text="_config", bg=BG, fg=RED, font=("Segoe UI", 18, "bold")).pack(side="left")
        tk.Label(head, text=f"   v{VERSION} · первая версия · Silverstone V2", bg=BG, fg=MUTED,
                 font=("Segoe UI", 10)).pack(side="left", pady=(8, 0))

        bar = tk.Frame(self, bg=BG)
        bar.pack(fill="x", padx=14, pady=4)
        self.btn(bar, "Найти руль", self.do_scan).pack(side="left")
        self.combo = ttk.Combobox(bar, state="readonly", width=34)
        self.combo.pack(side="left", padx=8)
        self.btn(bar, "Подключить", self.do_connect, primary=True).pack(side="left")
        self.auto_var = tk.BooleanVar(value=bool(self.cfg.get("auto")))
        tk.Checkbutton(bar, text="Автоподключение", variable=self.auto_var, command=self.save_auto,
                       bg=BG, fg=TXT, selectcolor=PANEL2, activebackground=BG, activeforeground=TXT,
                       font=("Segoe UI", 10), bd=0, highlightthickness=0).pack(side="left", padx=10)
        self.dot = tk.Canvas(bar, width=16, height=16, bg=BG, highlightthickness=0)
        self.dot_id = self.dot.create_oval(2, 2, 14, 14, fill=MUTED, outline="")
        self.dot.pack(side="right")
        self.status = tk.Label(bar, text="Нажмите «Найти руль»", bg=BG, fg=MUTED, font=("Segoe UI", 10))
        self.status.pack(side="right", padx=6)

        self.nb = ttk.Notebook(self)
        self.nb.pack(fill="both", expand=True, padx=14, pady=8)
        tabs = [("Настройки", "tab_set"), ("Кривые педалей", "tab_ped"), ("Кнопки", "tab_map"),
                ("Тест управления", "tab_test"), ("Геймпад Xbox", "tab_bridge"),
                ("Справка", "tab_help"), ("Журнал", "tab_log")]
        for title, attr in tabs:
            f = ttk.Frame(self.nb)
            setattr(self, attr, f)
            self.nb.add(f, text=title)
        self.build_settings()
        self.build_pedals()
        self.build_mapping()
        self.build_test()
        self.build_bridge()
        self.build_help()
        self.build_log()

    # ---------- вкладка «Настройки» ----------
    def make_scale(self, parent, var, lo, hi, step, length, fmt="{:.0f}"):
        box = tk.Frame(parent, bg=PANEL)
        val = tk.Label(box, text=fmt.format(var.get()), bg=PANEL, fg=TXT, width=5,
                       font=("Segoe UI", 10, "bold"))

        def on_move(v):
            x = max(lo, min(hi, round(float(v) / step) * step))
            x = int(x) if isinstance(var, tk.IntVar) else round(x, 2)
            if var.get() != x:
                var.set(x)

        sc = ttk.Scale(box, from_=lo, to=hi, orient="horizontal", variable=var, length=length,
                       style="Red.Horizontal.TScale", command=on_move)
        sc.pack(side="left")
        val.pack(side="left", padx=8)
        var.trace_add("write", lambda *a: val.config(text=fmt.format(var.get())))
        return box, sc

    def slider(self, parent, key, title, lo, hi, default, cap):
        row = tk.Frame(parent, bg=PANEL)
        row.pack(fill="x", pady=4)
        tk.Label(row, text=title, bg=PANEL, fg=TXT, width=20, anchor="w", font=("Segoe UI", 10)).pack(side="left")
        var = tk.IntVar(value=default)
        box, sc = self.make_scale(row, var, lo, hi, 10, 340)
        box.pack(side="left")
        note = tk.Label(row, text="", bg=PANEL, fg=MUTED, font=("Segoe UI", 9))
        note.pack(side="left", padx=8)
        self.scales[key] = (sc, cap)
        self.cap_labels[key] = note
        return var

    def build_settings(self):
        wrap = tk.Frame(self.tab_set, bg=BG)
        wrap.pack(fill="both", expand=True, pady=6)

        top = tk.Frame(wrap, bg=BG)
        top.pack(fill="x")
        c1 = self.card(top, "Режим руля")
        c1.pack(side="left", fill="both", expand=True, padx=(0, 4))
        row = tk.Frame(c1, bg=PANEL)
        row.pack(fill="x", pady=6)
        self.btn_d = self.btn(row, "D-Input", lambda: self.switch_mode(MODE_DINPUT), width=10)
        self.btn_x = self.btn(row, "X-Input", lambda: self.switch_mode(MODE_XINPUT), width=10)
        self.btn_d.pack(side="left")
        self.btn_x.pack(side="left", padx=8)
        self.mode_label = tk.Label(c1, text="Режим не определён", bg=PANEL, fg=MUTED, font=("Segoe UI", 10))
        self.mode_label.pack(anchor="w")

        c3 = self.card(top, "Устройство")
        c3.pack(side="left", fill="both", expand=True, padx=(4, 0))
        for key, title in (("link", "Связь"), ("ver", "Версия прошивки"), ("pedal", "Педали (код)"),
                           ("lever", "Коробка (код)"), ("angle", "Режим угла (код)")):
            r = tk.Frame(c3, bg=PANEL)
            r.pack(fill="x")
            tk.Label(r, text=title, bg=PANEL, fg=MUTED, width=18, anchor="w", font=("Segoe UI", 9)).pack(side="left")
            lb = tk.Label(r, text="-", bg=PANEL, fg=TXT, anchor="w", font=("Segoe UI", 9, "bold"))
            lb.pack(side="left")
            self.info[key] = lb

        c2 = self.card(wrap, "Параметры")
        c2.pack(fill="x", pady=4)
        self.angle = self.slider(c2, "angle", "Эффективный угол, °", 270, 900, 900, "angle")
        self.ffb = self.slider(c2, "ffb", "Сила обратной связи", 0, 100, 100, "ffb")
        self.reverse = tk.BooleanVar()
        ttk.Checkbutton(c2, text="Обратное направление отдачи", variable=self.reverse).pack(anchor="w", pady=2)
        self.spring = self.slider(c2, "spring", "Пружина", 0, 100, 70, "force")
        self.damper = self.slider(c2, "damper", "Демпфер", 0, 100, 70, "force")
        self.friction = self.slider(c2, "friction", "Трение", 0, 100, 70, "force")
        self.inertia = self.slider(c2, "inertia", "Инерция", 0, 100, 70, "force")

        c4 = self.card(wrap, "Профили")
        c4.pack(fill="x", pady=4)
        row = tk.Frame(c4, bg=PANEL)
        row.pack(fill="x", pady=4)
        self.prof_combo = ttk.Combobox(row, state="readonly", width=26, values=list_profiles())
        self.prof_combo.pack(side="left")
        self.btn(row, "Применить профиль", self.profile_apply, primary=True).pack(side="left", padx=8)
        self.btn(row, "Сохранить как...", self.profile_save).pack(side="left")
        self.btn(row, "Удалить", self.profile_delete).pack(side="left", padx=8)
        self.btn(row, "Из файла...", self.profile_import).pack(side="left")
        self.btn(row, "В файл...", self.profile_export).pack(side="left", padx=8)

        row = tk.Frame(wrap, bg=BG)
        row.pack(fill="x", pady=8)
        self.btn(row, "ПРИМЕНИТЬ", self.apply_all, primary=True).pack(side="left")
        self.btn(row, "Прочитать из руля", self.read_all).pack(side="left", padx=8)
        self.btn(row, "Сброс в руле", self.do_reset).pack(side="right")
        self.result = tk.Label(wrap, text="Измените значения и нажмите «Применить»", bg=BG, fg=MUTED,
                               justify="left", anchor="w", font=("Segoe UI", 10), wraplength=940)
        self.result.pack(fill="x", pady=4)

    # ---------- вкладка «Кривые педалей» ----------
    def build_pedals(self):
        wrap = tk.Frame(self.tab_ped, bg=BG)
        wrap.pack(fill="both", expand=True, pady=6)
        row = tk.Frame(wrap, bg=BG)
        row.pack(fill="x")
        self.curves = {}
        for num, name in PEDALS.items():
            card = self.card(row, name)
            card.pack(side="left", padx=4, fill="y")
            ed = CurveEditor(card, on_change=lambda n=num: self.curve_msg.config(
                text=f"«{PEDALS[n]}»: кривая изменена, нажмите «Применить»", fg=MUTED))
            ed.pack(pady=6)
            self.curves[num] = ed
            r = tk.Frame(card, bg=PANEL)
            r.pack(fill="x")
            self.btn(r, "Применить", lambda n=num: self.apply_curve(n), primary=True).pack(side="left")
            self.btn(r, "Сбросить", lambda n=num: self.reset_curve(n)).pack(side="left", padx=6)
        self.curve_msg = tk.Label(wrap, text="Перетаскивайте точки мышью. Нажатие педали растёт слева направо.",
                                  bg=BG, fg=MUTED, font=("Segoe UI", 10))
        self.curve_msg.pack(anchor="w", pady=8)
        self.btn(wrap, "Применить все три кривые", self.apply_all_curves).pack(anchor="w")

    # ---------- вкладка «Кнопки» ----------
    def build_mapping(self):
        wrap = tk.Frame(self.tab_map, bg=BG)
        wrap.pack(fill="both", expand=True, pady=6)
        left = self.card(wrap, "Назначение кнопок в руле")
        left.pack(side="left", fill="both", expand=True, padx=(0, 6))
        cols = ("btn", "now")
        self.tree = ttk.Treeview(left, columns=cols, show="headings", height=22, selectmode="browse")
        self.tree.heading("btn", text="Кнопка руля")
        self.tree.heading("now", text="Сейчас делает")
        self.tree.column("btn", width=240)
        self.tree.column("now", width=220)
        sb = ttk.Scrollbar(left, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True, pady=6)
        sb.pack(side="left", fill="y", pady=6)
        for prof in (0, 1, 2):
            for code in KEY_SEQ[prof]:
                if code in TARGET_NAMES:
                    self.tree.insert("", "end", iid=str(code),
                                     values=(TARGET_NAMES[code], "не прочитано"))
        right = self.card(wrap, "Назначить")
        right.pack(side="left", fill="y")
        tk.Label(right, text="Выберите кнопку слева,\nзатем что она должна делать:", bg=PANEL, fg=MUTED,
                 justify="left", font=("Segoe UI", 10)).pack(anchor="w", pady=6)
        self.map_combo = ttk.Combobox(right, state="readonly", width=26,
                                      values=[REPL[k] for k in sorted(REPL)])
        self.map_combo.pack(pady=4)
        self.btn(right, "Назначить", self.map_assign, primary=True).pack(fill="x", pady=(10, 4))
        self.btn(right, "Вернуть по умолчанию", self.map_default).pack(fill="x", pady=4)
        self.btn(right, "Сбросить все кнопки", self.map_reset_all).pack(fill="x", pady=4)
        self.btn(right, "Прочитать из руля", self.read_all).pack(fill="x", pady=4)
        self.map_msg = tk.Label(right, text="", bg=PANEL, fg=MUTED, wraplength=230, justify="left",
                                font=("Segoe UI", 9))
        self.map_msg.pack(anchor="w", pady=8)

    # ---------- вкладка «Тест управления» ----------
    def build_test(self):
        wrap = tk.Frame(self.tab_test, bg=BG)
        wrap.pack(fill="both", expand=True, pady=6)
        top = tk.Frame(wrap, bg=BG)
        top.pack(fill="x")
        left = self.card(top, "Руль")
        left.pack(side="left", padx=(0, 6))
        self.wheel = tk.Canvas(left, width=260, height=260, bg=PANEL, highlightthickness=0)
        self.wheel.pack()
        self.gear_label = tk.Label(left, text="Передача: нейтраль", bg=PANEL, fg=TXT, font=("Segoe UI", 12, "bold"))
        self.gear_label.pack(pady=(4, 0))
        self.hat_label = tk.Label(left, text="Крестовина: не нажата", bg=PANEL, fg=MUTED, font=("Segoe UI", 10))
        self.hat_label.pack()
        mid = self.card(top, "Педали")
        mid.pack(side="left", fill="y", padx=6)
        self.pedals = tk.Canvas(mid, width=250, height=290, bg=PANEL, highlightthickness=0)
        self.pedals.pack()
        right = self.card(top, "Устройство")
        right.pack(side="left", fill="both", expand=True, padx=(6, 0))
        self.js_label = tk.Label(right, text="", bg=PANEL, fg=MUTED, wraplength=250, justify="left",
                                 font=("Segoe UI", 10))
        self.js_label.pack(anchor="w", pady=4)
        tk.Label(right, text="Номера осей (если не совпадают):", bg=PANEL, fg=MUTED,
                 font=("Segoe UI", 9)).pack(anchor="w", pady=(8, 2))
        for key, name in (("steer", "руль"), ("gas", "газ"), ("brake", "тормоз"), ("clutch", "сцепление")):
            r = tk.Frame(right, bg=PANEL)
            r.pack(anchor="w", pady=1)
            tk.Label(r, text=name, bg=PANEL, fg=TXT, width=10, anchor="w").pack(side="left")
            ttk.Spinbox(r, from_=0, to=15, width=4, textvariable=self.ax_vars[key]).pack(side="left")
        self.btn(right, "Сбросить диапазоны", lambda: self.prange.clear()).pack(anchor="w", pady=(10, 2))
        self.btn(right, "Обновить устройство", self.rescan_js).pack(anchor="w", pady=2)
        bt = self.card(wrap, "Кнопки")
        bt.pack(fill="x", pady=8)
        grid = tk.Frame(bt, bg=PANEL)
        grid.pack(fill="x")
        self.btn_cells = {}
        for i in range(24):
            cell = tk.Label(grid, text=f"{i}\n{BTN[i]}", bg=PANEL2, fg=TXT, width=10, height=3, font=("Segoe UI", 8))
            cell.grid(row=i // 8, column=i % 8, padx=3, pady=3, sticky="nsew")
            self.btn_cells[i] = cell
        for c in range(8):
            grid.columnconfigure(c, weight=1)
        if not HAVE_PYGAME:
            self.js_label.config(text="Для этой вкладки нужен pygame:\npip install pygame", fg=RED)

    # ---------- вкладка «Геймпад Xbox» ----------
    def build_bridge(self):
        wrap = tk.Frame(self.tab_bridge, bg=BG)
        wrap.pack(fill="both", expand=True, pady=6)
        c = self.card(wrap, "Виртуальный геймпад Xbox 360")
        c.pack(fill="x")
        tk.Label(c, text="Нужен, если игра не видит руль в режиме D-Input. Программа читает руль и "
                         "создаёт геймпад Xbox, который видит игра. Окно должно оставаться открытым.",
                 bg=PANEL, fg=MUTED, wraplength=900, justify="left", font=("Segoe UI", 10)).pack(anchor="w", pady=4)
        self.bridge_var = tk.BooleanVar(value=False)
        self.check(c, "Включить виртуальный геймпад", self.bridge_var, self.toggle_bridge).pack(anchor="w", pady=4)
        self.only_btn = tk.BooleanVar(value=bool(self.cfg.get("only_buttons", True)))
        self.check(c, "Передавать только кнопки (руль и педали остаются за самим рулём)", self.only_btn,
                   self.save_bridge_cfg).pack(anchor="w", pady=(4, 0))
        self.seq_var = tk.BooleanVar(value=bool(self.cfg.get("seq", True)))
        self.check(c, "Коробку передач считать последовательной (выше = A, ниже = X)", self.seq_var,
                   self.save_bridge_cfg).pack(anchor="w")
        self.bridge_auto = tk.BooleanVar(value=bool(self.cfg.get("bridge_auto")))
        self.check(c, "Включать виртуальный геймпад при запуске программы", self.bridge_auto,
                   self.save_bridge_cfg).pack(anchor="w")
        self.start_min = tk.BooleanVar(value=bool(self.cfg.get("minimized")))
        self.check(c, "Запускать программу свёрнутой", self.start_min, self.save_bridge_cfg).pack(anchor="w")
        row = tk.Frame(c, bg=PANEL)
        row.pack(fill="x", pady=6)
        tk.Label(row, text="Чувствительность руля", bg=PANEL, fg=TXT, width=22, anchor="w").pack(side="left")
        self.gain = tk.DoubleVar(value=float(self.cfg.get("gain", 1.0)))
        box, _ = self.make_scale(row, self.gain, 1.0, 4.0, 0.1, 340, "{:.1f}")
        box.pack(side="left")
        row = tk.Frame(c, bg=PANEL)
        row.pack(fill="x", pady=2)
        tk.Label(row, text="Мёртвая зона руля, %", bg=PANEL, fg=TXT, width=22, anchor="w").pack(side="left")
        self.deadz = tk.IntVar(value=int(self.cfg.get("deadz", 2)))
        box, _ = self.make_scale(row, self.deadz, 0, 10, 1, 340)
        box.pack(side="left")
        self.bridge_msg = tk.Label(wrap, text="Выключен", bg=BG, fg=MUTED, wraplength=900, justify="left",
                                   font=("Segoe UI", 10))
        self.bridge_msg.pack(anchor="w", pady=8)
        tips = ("• Нужен драйвер ViGEmBus и пакет vgamepad. Руль должен быть в режиме D-Input.\n"
                "• Чувствительность 2.0 означает, что полный поворот стика достигается на половине хода руля.\n"
                "• Ручник назначен на B, MODE (центр) на Home, View на Back, Menu на Start.\n"
                "• Если руль уже в режиме X-Input, эта вкладка не нужна.")
        tk.Label(wrap, text=tips, bg=BG, fg=MUTED, justify="left", font=("Segoe UI", 10)).pack(anchor="w")

    def build_help(self):
        c = self.card(self.tab_help, f"О программе: ar_wheel_config v{VERSION} (первая версия)")
        c.pack(fill="x", pady=(6, 4))
        tk.Label(c, text="Нашли ошибку или есть идея? Кнопки ниже откроют готовую заявку на GitHub "
                         "с описанием вашей системы и последними строками журнала (без личных данных).",
                 bg=PANEL, fg=MUTED, wraplength=900, justify="left",
                 font=("Segoe UI", 10)).pack(anchor="w", pady=4)
        row = tk.Frame(c, bg=PANEL)
        row.pack(fill="x", pady=4)
        self.btn(row, "Сообщить об ошибке", lambda: self.open_issue("bug"), primary=True).pack(side="left")
        self.btn(row, "Предложить идею", lambda: self.open_issue("idea")).pack(side="left", padx=8)
        self.btn(row, "Скопировать диагностику", self.copy_diag).pack(side="left")
        self.btn(row, "Страница проекта", lambda: self.open_url(f"https://github.com/{REPO}")).pack(
            side="left", padx=8)
        t = tk.Text(self.tab_help, bg=PANEL, fg=TXT, bd=0, highlightthickness=0, wrap="word",
                    font=("Segoe UI", 10), padx=14, pady=10)
        t.pack(fill="both", expand=True, pady=6)
        t.insert("end", HELP_TEXT)
        t.config(state="disabled")

    def diagnostics(self):
        lines = [f"ar_wheel_config: {VERSION}", f"OS: {platform.platform()}",
                 f"Python: {platform.python_version()}",
                 f"pygame: {'yes' if HAVE_PYGAME else 'no'}, vgamepad: {'yes' if HAVE_VG else 'no'}",
                 f"Wheel mode code: {self.mode}, connected: {self.connected}",
                 "Device codes: version={}, pedals={}, lever={}, angle={}".format(
                     *(self.info[k].cget("text") for k in ("ver", "pedal", "lever", "angle")))]
        log = self.logbox.get("1.0", "end").strip().splitlines()[-25:]
        text = "\n".join(lines) + "\n\nLog:\n" + "\n".join(log)
        return re.sub(r"(?:[0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}", "XX:XX:XX:XX:XX:XX", text)

    def copy_diag(self):
        self.clipboard_clear()
        self.clipboard_append(self.diagnostics())
        messagebox.showinfo("Диагностика", "Скопировано. Вставьте текст в сообщение на GitHub.")

    def open_url(self, url):
        if "Sk1LeT1k" in url:
            messagebox.showinfo("Адрес проекта", "В этой сборке не указан адрес репозитория GitHub.")
            return
        webbrowser.open(url)

    def open_issue(self, kind):
        if kind == "bug":
            title, labels = "[Bug] ", "bug"
            body = ("**Что произошло / What happened**\n\n\n**Что ожидалось / Expected**\n\n\n"
                    "**Шаги / Steps**\n1. \n\n**Диагностика / Diagnostics**\n```\n"
                    + self.diagnostics()[:2500] + "\n```")
        else:
            title, labels = "[Idea] ", "enhancement"
            body = (f"**Идея / Idea**\n\n\n**Зачем / Why**\n\n\n```\nar_wheel_config {VERSION}\n```")
        query = urlencode({"title": title, "body": body, "labels": labels})
        self.open_url(f"https://github.com/{REPO}/issues/new?{query}")

    def build_log(self):
        self.logbox = tk.Text(self.tab_log, bg=PANEL, fg=TXT, bd=0, highlightthickness=0,
                              font=("Consolas", 10), state="disabled", wrap="none")
        self.logbox.pack(fill="both", expand=True, pady=6)
        self.logbox.tag_config("tx", foreground="#ff6b75")
        self.logbox.tag_config("rx", foreground=OK)
        self.logbox.tag_config("info", foreground=MUTED)

    # ---------- журнал и статус ----------
    def log(self, text, tag="info"):
        self.logbox.config(state="normal")
        self.logbox.insert("end", time.strftime("%H:%M:%S ") + text + "\n", tag)
        self.logbox.see("end")
        self.logbox.config(state="disabled")

    def set_status(self, text):
        self.status.config(text=text)
        self.log(text)

    def set_connected(self, on):
        self.connected = on
        self.dot.itemconfig(self.dot_id, fill=OK if on else MUTED)
        self.info["link"].config(text="подключено" if on else "нет", fg=OK if on else MUTED)

    def set_result(self, text, color):
        self.result.config(text=text, fg=color)

    def save_auto(self):
        self.cfg["auto"] = self.auto_var.get()
        save_cfg(self.cfg)

    # ---------- подключение ----------
    def need_link(self):
        if not self.connected:
            messagebox.showinfo("Нет связи", "Сначала подключитесь к рулю.")
            return False
        return True

    def do_scan(self):
        self.set_status("Поиск Bluetooth-устройств, 8 секунд...")
        self.link.run(self.link.scan())

    def do_connect(self):
        i = self.combo.current()
        if i < 0:
            return
        self.set_status("Подключение...")
        self.link.run(self.link.connect(self.found[i][1]))

    def read_all(self):
        if self.need_link():
            self.link.send(pkt_read_state())

    # ---------- параметры руля ----------
    def collect(self):
        return {"angle": self.angle.get(), "ffb": self.ffb.get(),
                "reverse": 1 if self.reverse.get() else 0, "spring": self.spring.get(),
                "damper": self.damper.get(), "friction": self.friction.get(),
                "inertia": self.inertia.get()}

    def apply_all(self):
        if not self.need_link():
            return
        self.want = self.collect()
        sent, w = [], self.want
        if self.caps["angle"]:
            self.link.send(pkt_angle(w["angle"]))
            sent.append("угол")
        if self.caps["ffb"]:
            self.link.send(pkt_ffb(self.mode, w["ffb"], w["reverse"]))
            sent.append("обратная связь")
        if self.caps["force"]:
            self.link.send(pkt_force(w["spring"], w["damper"], w["friction"], w["inertia"]))
            sent.append("пружина, демпфер, трение, инерция")
        if not sent:
            self.set_result("В этом режиме руль не принимает эти настройки.", RED)
            return
        self.verify_pending = True
        self.set_result("Отправлено: " + ", ".join(sent) + ". Проверяю, что принял руль...", MUTED)
        self.link.send(pkt_read_profile(self.mode, 2))

    def switch_mode(self, mode):
        if not self.need_link():
            return
        if messagebox.askokcancel("Смена режима", "После смены режима руль переподключится к ПК. Продолжить?"):
            self.link.send(pkt_switch_mode(mode))
            self.after(3000, lambda: self.connected and self.link.send(pkt_read_state()))

    def do_reset(self):
        if self.need_link() and messagebox.askokcancel("Сброс", "Вернуть заводские настройки руля?"):
            self.link.send(pkt_reset(self.mode))
            self.after(1500, lambda: self.connected and self.link.send(pkt_read_state()))

    def refresh_caps(self):
        notes = {"angle": "угол не меняется (проверьте переключатель 270/900 на корпусе)",
                 "ffb": "недоступно в этом режиме", "force": "только в D-Input"}
        for key, (scale, cap) in self.scales.items():
            ok = self.caps[cap]
            scale.state(["!disabled"] if ok else ["disabled"])
            self.cap_labels[key].config(text="" if ok else notes[cap])
        names = {MODE_DINPUT: "D-Input", MODE_XINPUT: "X-Input"}
        self.mode_label.config(text=f"Сейчас: {names.get(self.mode, self.mode)}", fg=TXT)
        self.btn_d.config(bg=RED if self.mode == MODE_DINPUT else PANEL2)
        self.btn_x.config(bg=RED if self.mode == MODE_XINPUT else PANEL2)

    # ---------- кривые ----------
    def curve_points_raw(self, num):
        return [(round(x * X_MAX / 100), round(y * Y_MAX / 100)) for x, y in self.curves[num].get_points()]

    def apply_curve(self, num, verify=True):
        if not self.need_link():
            return
        pts = self.curve_points_raw(num)
        if any(pts[i][0] >= pts[i + 1][0] for i in range(3)):
            self.curve_msg.config(text="Нажатие должно расти от точки к точке.", fg=RED)
            return
        self.link.send(pkt_curve(self.mode, num, pts))
        if verify:
            self.curve_check = (num, pts)
            self.link.send(pkt_read_profile(self.mode, num))
            self.curve_msg.config(text=f"Кривая «{PEDALS[num]}» отправлена, проверяю...", fg=MUTED)

    def apply_all_curves(self):
        if not self.need_link():
            return
        for n in PEDALS:
            self.apply_curve(n, verify=False)
        for n in PEDALS:
            self.link.send(pkt_read_profile(self.mode, n))
        self.curve_msg.config(text="Все кривые отправлены и перечитаны из руля", fg=OK)

    def reset_curve(self, num):
        self.curves[num].set_points([(x * 100 / X_MAX, y * 100 / Y_MAX) for x, y in DEFAULT_CURVE])
        self.curve_msg.config(text=f"«{PEDALS[num]}»: стандартная кривая, нажмите «Применить»", fg=MUTED)

    # ---------- кнопки ----------
    def refresh_tree(self):
        for code in TARGET_NAMES:
            if str(code) not in self.tree.get_children():
                continue
            if code in self.keymap:
                rep = self.keymap[code]
                text = "по умолчанию" if rep == code else REPL.get(rep, f"код {rep}")
                self.tree.set(str(code), "now", text)

    def map_selected(self):
        sel = self.tree.selection()
        return int(sel[0]) if sel else None

    def map_profile_of(self, target):
        for prof, seq in KEY_SEQ.items():
            if target in seq:
                return prof
        return 0

    def map_send(self, target, replace):
        self.link.send(pkt_mapping(self.mode, target, replace))
        self.link.send(pkt_read_profile(self.mode, self.map_profile_of(target)))

    def map_assign(self):
        if not self.need_link():
            return
        target, name = self.map_selected(), self.map_combo.get()
        if target is None or name not in REPL_BY_NAME:
            self.map_msg.config(text="Выберите кнопку слева и действие справа.", fg=RED)
            return
        self.map_send(target, REPL_BY_NAME[name])
        self.map_msg.config(text=f"«{TARGET_NAMES[target]}»: назначено «{name}», перечитываю...", fg=MUTED)

    def map_default(self):
        if not self.need_link():
            return
        target = self.map_selected()
        if target is None:
            return
        self.map_send(target, target)
        self.map_msg.config(text=f"«{TARGET_NAMES[target]}»: возвращено по умолчанию", fg=MUTED)

    def map_reset_all(self):
        if not self.need_link():
            return
        changed = [t for t, r in self.keymap.items() if r != t]
        if not changed:
            self.map_msg.config(text="Все кнопки уже по умолчанию.", fg=OK)
            return
        if messagebox.askokcancel("Кнопки", f"Вернуть по умолчанию {len(changed)} кнопок?"):
            for t in changed:
                self.link.send(pkt_mapping(self.mode, t, t))
            for prof in (0, 1, 2):
                self.link.send(pkt_read_profile(self.mode, prof))

    # ---------- профили ----------
    def profile_data(self):
        return {"format": 1, "mode": self.mode, "params": self.collect(),
                "curves": {str(n): [list(p) for p in self.curves[n].get_points()] for n in PEDALS},
                "mapping": {str(t): r for t, r in self.keymap.items() if r != t}}

    def profile_save(self):
        name = simpledialog.askstring("Профиль", "Название профиля:", parent=self)
        if not name:
            return
        name = re.sub(r'[\\/:*?"<>|]', "_", name.strip())
        try:
            PROF_DIR.mkdir(parents=True, exist_ok=True)
            (PROF_DIR / f"{name}.json").write_text(
                json.dumps(self.profile_data(), ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception as e:
            messagebox.showerror("Профиль", f"Не удалось сохранить: {e}")
            return
        self.prof_combo["values"] = list_profiles()
        self.prof_combo.set(name)
        self.set_result(f"Профиль «{name}» сохранён", OK)

    def profile_load_file(self, path):
        try:
            return json.loads(Path(path).read_text(encoding="utf-8"))
        except Exception as e:
            messagebox.showerror("Профиль", f"Не удалось прочитать файл: {e}")
            return None

    def profile_apply(self):
        name = self.prof_combo.get()
        if not name:
            return
        data = self.profile_load_file(PROF_DIR / f"{name}.json")
        if data:
            self.profile_use(data)

    def profile_import(self):
        path = filedialog.askopenfilename(filetypes=[("Профиль", "*.json")])
        if path:
            data = self.profile_load_file(path)
            if data:
                self.profile_use(data)

    def profile_export(self):
        path = filedialog.asksaveasfilename(defaultextension=".json", filetypes=[("Профиль", "*.json")])
        if path:
            Path(path).write_text(json.dumps(self.profile_data(), ensure_ascii=False, indent=2),
                                  encoding="utf-8")
            self.set_result("Профиль сохранён в файл", OK)

    def profile_delete(self):
        name = self.prof_combo.get()
        if name and messagebox.askokcancel("Профиль", f"Удалить профиль «{name}»?"):
            try:
                (PROF_DIR / f"{name}.json").unlink()
            except Exception:
                pass
            self.prof_combo["values"] = list_profiles()
            self.prof_combo.set("")

    def profile_use(self, data):
        p = data.get("params", {})
        self.angle.set(p.get("angle", self.angle.get()))
        self.ffb.set(p.get("ffb", self.ffb.get()))
        self.reverse.set(bool(p.get("reverse", 0)))
        self.spring.set(p.get("spring", self.spring.get()))
        self.damper.set(p.get("damper", self.damper.get()))
        self.friction.set(p.get("friction", self.friction.get()))
        self.inertia.set(p.get("inertia", self.inertia.get()))
        for n, pts in data.get("curves", {}).items():
            if int(n) in self.curves and len(pts) == 4:
                self.curves[int(n)].set_points(pts)
        if not self.connected:
            self.set_result("Профиль загружен в окно. Подключитесь к рулю и нажмите «Применить».", MUTED)
            return
        self.apply_all()
        for n in PEDALS:
            self.apply_curve(n, verify=False)
        wanted = {int(t): r for t, r in data.get("mapping", {}).items()}
        for t in set(self.keymap) | set(wanted):
            cur = self.keymap.get(t, t)
            new = wanted.get(t, t)
            if cur != new:
                self.link.send(pkt_mapping(self.mode, t, new))
        for prof in (0, 1, 2, 3, 4, 5):
            self.link.send(pkt_read_profile(self.mode, prof))

    # ---------- события от руля ----------
    def on_notify(self, d):
        self.log("RX " + hexs(d), "rx")
        if len(d) < 3:
            return
        code = (d[0] & 255) | 128
        if code == 208:
            self.parse_state(d)
        elif code == 209:
            self.parse_profile(d)

    def parse_state(self, d):
        self.mode = d[2]
        version = (d[3] | (d[4] << 8)) & 255 if len(d) > 4 else 0
        pedal = d[5] if len(d) > 5 else 0
        lever = d[6] if len(d) > 6 else 0
        angle_mode = d[7] if len(d) > 7 else 1
        self.caps["ffb"] = self.mode in (1, 2, 5, 8)
        self.caps["force"] = self.mode in (1, 5)
        self.caps["angle"] = self.caps["ffb"] and angle_mode == 1
        self.info["ver"].config(text=str(version))
        self.info["pedal"].config(text=str(pedal))
        self.info["lever"].config(text=str(lever))
        self.info["angle"].config(text=str(angle_mode))
        self.refresh_caps()
        for n in range(6):
            self.link.send(pkt_read_profile(self.mode, n))

    def parse_profile(self, d):
        num = d[2]
        if num in (0, 1) and len(d) >= 3 + len(KEY_SEQ[num]):
            for i, t in enumerate(KEY_SEQ[num]):
                self.keymap[t] = d[3 + i]
            self.refresh_tree()
            self.map_msg.config(text="Назначение кнопок прочитано из руля", fg=MUTED)
        elif num == 2 and len(d) >= 13:
            self.keymap[34], self.keymap[35] = d[3], d[4]
            self.refresh_tree()
            got = {"angle": struct.unpack_from("<H", d, 5)[0], "ffb": d[7], "spring": d[8],
                   "damper": d[9], "friction": d[10], "inertia": d[11],
                   "reverse": 1 if d[12] == 1 else 0}
            self.angle.set(got["angle"])
            self.ffb.set(got["ffb"])
            self.spring.set(got["spring"])
            self.damper.set(got["damper"])
            self.friction.set(got["friction"])
            self.inertia.set(got["inertia"])
            self.reverse.set(got["reverse"] == 1)
            if self.verify_pending:
                self.verify_pending = False
                self.show_verify(got)
            else:
                self.set_result("Настройки прочитаны из руля", MUTED)
        elif num in PEDALS and len(d) >= 19:
            raw = [struct.unpack_from("<HH", d, 3 + i * 4) for i in range(4)]
            self.curves[num].set_points([(x * 100 / X_MAX, y * 100 / Y_MAX) for x, y in raw])
            chk = self.curve_check
            if chk and chk[0] == num:
                ok = all(abs(g[0] - w[0]) <= 1 and abs(g[1] - w[1]) <= 1 for g, w in zip(raw, chk[1]))
                self.curve_msg.config(text=f"Кривая «{PEDALS[num]}»: " + ("руль принял ✓" if ok
                                      else "руль вернул другие значения ✗"), fg=OK if ok else RED)
                self.curve_check = None

    def show_verify(self, got):
        spec = {"angle": ("Угол", "angle"), "ffb": ("Обратная связь", "ffb"),
                "reverse": ("Обратное направление", "ffb"), "spring": ("Пружина", "force"),
                "damper": ("Демпфер", "force"), "friction": ("Трение", "force"),
                "inertia": ("Инерция", "force")}
        bad, good = [], []
        for key, (name, cap) in spec.items():
            if not self.caps[cap]:
                continue
            if got[key] == self.want[key]:
                good.append(name)
            else:
                bad.append(f"{name}: отправлено {self.want[key]}, в руле {got[key]}")
        if bad:
            self.set_result("Руль принял не всё ✗\n" + "\n".join(bad), RED)
        else:
            self.set_result("Применено ✓ Руль подтвердил: " + ", ".join(good), OK)

    def poll(self):
        try:
            while True:
                kind, payload = self.events.get_nowait()
                if kind == "scan":
                    pick = [d for d in payload if d[0].upper().startswith("FFB WHEEL")]
                    self.found = pick or payload
                    self.combo["values"] = [f"{n}  {a}" for n, a in self.found]
                    if self.found:
                        self.combo.current(0)
                    self.set_status(f"Найдено рулей: {len(pick)}" if pick
                                    else "Руль не найден, показаны все Bluetooth-устройства")
                elif kind == "connected":
                    self.set_connected(True)
                    self.cfg["address"] = payload
                    save_cfg(self.cfg)
                    self.set_status("Подключено, читаю настройки...")
                    self.link.send(pkt_read_state())
                elif kind == "disconnected":
                    self.set_connected(False)
                    self.link.q = None
                    self.set_status("Отключено")
                elif kind == "status":
                    self.set_status(payload)
                elif kind == "log":
                    self.log(payload)
                elif kind == "tx":
                    self.log("TX " + hexs(payload), "tx")
                elif kind == "notify":
                    self.on_notify(payload)
        except queue.Empty:
            pass
        except Exception:
            self.log("Ошибка обработки события:\n" + traceback.format_exc())
        self.after(100, self.poll)

    # ---------- геймпад Xbox ----------
    def save_bridge_cfg(self):
        try:
            self.cfg.update({"bridge_auto": self.bridge_auto.get(), "minimized": self.start_min.get(),
                             "seq": self.seq_var.get(), "only_buttons": self.only_btn.get(), "gain": round(self.gain.get(), 2),
                             "deadz": self.deadz.get()})
        except tk.TclError:
            return
        save_cfg(self.cfg)

    def auto_bridge(self):
        self.bridge_var.set(True)
        self.toggle_bridge()

    def toggle_bridge(self):
        if self.bridge_var.get():
            if self.bridge.start():
                self.bridge_msg.config(text="Включён: игры видят геймпад Xbox 360", fg=OK)
                self.log("Виртуальный геймпад создан")
            else:
                self.bridge_var.set(False)
                self.bridge_msg.config(text=self.bridge.error, fg=RED)
        else:
            self.bridge.stop()
            self.bridge_msg.config(text="Выключен", fg=MUTED)

    # ---------- чтение руля через pygame ----------
    def rescan_js(self):
        self.js = None
        self.js_next_scan = 0.0

    def find_js(self):
        best, score = None, -1
        for i in range(pygame.joystick.get_count()):
            j = pygame.joystick.Joystick(i)
            name = j.get_name().lower()
            if any(w in name for w in ("ardor", "silverstone", "ffb", "wheel", "pxn")):
                s = 3
            elif any(w in name for w in ("xbox", "x360", "vigem", "virtual")):
                s = 1
            else:
                s = 2
            if s > score:
                best, score = j, s
        if best is not None:
            best.init()
            self.js = best
            self.js_label.config(text=f"{best.get_name()}\nОсей: {best.get_numaxes()}, "
                                      f"кнопок: {best.get_numbuttons()}", fg=TXT)
        else:
            self.js = None
            self.js_label.config(text="Руль не виден как контроллер.\nПодключите его по USB и "
                                      "покрутите руль.", fg=MUTED)
            pygame.joystick.quit()
            pygame.joystick.init()

    def joy_tick(self):
        try:
            if HAVE_PYGAME:
                for e in pygame.event.get():
                    if e.type == pygame.JOYDEVICEREMOVED and self.js is not None:
                        try:
                            if e.instance_id == self.js.get_instance_id():
                                self.js = None
                        except Exception:
                            self.js = None
                    elif e.type == pygame.JOYDEVICEADDED:
                        self.js_next_scan = 0.0
                if self.js is None and time.time() >= self.js_next_scan:
                    self.js_next_scan = time.time() + 2.0
                    self.find_js()
                self.tick_n += 1
                if self.js is not None:
                    if self.bridge.pad is not None:
                        self.run_bridge(self.js)
                    if self.tick_n % 3 == 0:
                        self.draw_input(self.js)
                elif self.tick_n % 6 == 0:
                    self.draw_wheel(0)
        except Exception as e:
            msg = repr(e)
            if msg != self.last_err:
                self.last_err = msg
                self.log("Ошибка чтения руля:\n" + traceback.format_exc())
            self.js_label.config(text=f"Ошибка чтения руля: {e}\nПодробности во вкладке «Журнал».", fg=RED)
            self.js = None
            self.js_next_scan = time.time() + 1.0
        self.after(10, self.joy_tick)

    def axis(self, js, key):
        try:
            i = self.ax_vars[key].get()
        except tk.TclError:
            return -1.0
        return js.get_axis(i) if 0 <= i < js.get_numaxes() else -1.0

    def pedal01(self, js, key):
        return max(0.0, min(1.0, (self.axis(js, key) + 1) / 2))

    def hat_info(self, js):
        up = down = left = right = False
        text = "не нажата"
        if js.get_numhats() > 0:
            hx, hy = js.get_hat(0)
            up, down, left, right = hy > 0, hy < 0, hx < 0, hx > 0
            names = {(0, 1): "вверх", (0, -1): "вниз", (-1, 0): "влево", (1, 0): "вправо",
                     (1, 1): "вверх-вправо", (-1, 1): "вверх-влево",
                     (1, -1): "вниз-вправо", (-1, -1): "вниз-влево"}
            text = names.get((hx, hy), text)
        elif js.get_numaxes() > 9:
            v = js.get_axis(9)
            if abs(v) <= 1.01:
                idx = max(0, min(7, round((v + 1) * 3.5)))
                text = ["вверх", "вверх-вправо", "вправо", "вниз-вправо",
                        "вниз", "вниз-влево", "влево", "вверх-влево"][idx]
                up, right = idx in (0, 1, 7) or False, idx in (1, 2, 3)
                down, left = idx in (3, 4, 5), idx in (5, 6, 7)
        return (up, down, left, right), text

    def run_bridge(self, js):
        hat, _ = self.hat_info(js)
        try:
            gain, dz = self.gain.get(), self.deadz.get() / 100.0
        except tk.TclError:
            gain, dz = 1.0, 0.02
        self.bridge.update(js, self.axis(js, "steer"), self.pedal01(js, "gas"),
                           self.pedal01(js, "brake"), hat, gain, dz, self.seq_var.get(),
                           self.only_btn.get())

    def draw_wheel(self, deg):
        cv = self.wheel
        cv.delete("all")
        cx = cy = 130
        r = 96
        a = math.radians(deg)

        def rot(x, y):
            return cx + x * math.cos(a) - y * math.sin(a), cy + x * math.sin(a) + y * math.cos(a)

        cv.create_oval(cx - r, cy - r, cx + r, cy + r, outline="#d4d4d8", width=14)
        for p1, p2 in (((-r, 0), (r, 0)), ((0, 0), (0, r))):
            x1, y1 = rot(*p1)
            x2, y2 = rot(*p2)
            cv.create_line(x1, y1, x2, y2, fill="#d4d4d8", width=12, capstyle="round")
        x1, y1 = rot(0, -r - 8)
        x2, y2 = rot(0, -r + 8)
        cv.create_line(x1, y1, x2, y2, fill=RED, width=14)
        cv.create_oval(cx - 18, cy - 18, cx + 18, cy + 18, fill="#d4d4d8", outline="")
        cv.create_text(cx, cy, text=f"{deg:+.0f}°", fill=BG, font=("Segoe UI", 10, "bold"))

    def draw_input(self, js):
        try:
            rng = max(self.angle.get(), 90)
        except tk.TclError:
            rng = 900
        steer = max(-1.0, min(1.0, self.axis(js, "steer")))
        self.draw_wheel(steer * rng / 2)

        pc = self.pedals
        pc.delete("all")
        for i, (key, name, col) in enumerate((("clutch", "Сцепл.", "#f4f4f5"),
                                              ("brake", "Тормоз", "#ff7a45"),
                                              ("gas", "Газ", RED))):
            raw = self.axis(js, key)
            rg = self.prange.setdefault(key, [raw, raw])
            rg[0], rg[1] = min(rg[0], raw), max(rg[1], raw)
            v = max(0.0, min(1.0, (raw + 1) / 2))
            x = 22 + i * 76
            pc.create_rectangle(x, 20, x + 46, 220, fill=PANEL2, outline="")
            pc.create_rectangle(x, 220 - 200 * v, x + 46, 220, fill=col, outline="")
            pc.create_text(x + 23, 10, text=f"{v * 100:.0f}%", fill=TXT, font=("Segoe UI", 9, "bold"))
            pc.create_text(x + 23, 234, text=name, fill=TXT, font=("Segoe UI", 9))
            pc.create_text(x + 23, 252, text=f"{raw:+.2f}", fill=MUTED, font=("Segoe UI", 8))
            pc.create_text(x + 23, 268, text=f"{rg[0]:+.2f}…{rg[1]:+.2f}", fill=MUTED, font=("Segoe UI", 7))

        gear = "нейтраль"
        nb = js.get_numbuttons()
        for i in range(24):
            on = i < nb and js.get_button(i)
            self.btn_cells[i].config(bg=RED if on else PANEL2)
            if on and i in GEARS:
                gear = GEARS[i]
        self.gear_label.config(text=f"Передача: {gear}")
        _, text = self.hat_info(js)
        self.hat_label.config(text=f"Крестовина: {text}")

    def on_close(self):
        self.bridge.stop()
        self.save_auto()
        self.save_bridge_cfg()
        try:
            self.link.run(self.link.disconnect()).result(timeout=3)
        except Exception:
            pass
        self.destroy()


if __name__ == "__main__":
    App().mainloop()
