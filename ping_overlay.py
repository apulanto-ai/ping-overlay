"""Ping-Overlay: kleines Fenster, das immer im Vordergrund den Ping zeigt."""
import ctypes
import math
import os
import queue
import struct
import sys
import threading
import time
import tkinter as tk
import traceback
import winreg
from ctypes import wintypes

import ping_core as pc

APP_NAME = "Ping-Overlay"
TRAY_CLASS = "PingOverlayTray"
MUTEX_NAME = "Local\\PingOverlay-Einzelinstanz"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE = "PingOverlay"

WIDTH, HEIGHT = 230, 44            # bei 100 % Skalierung
EDGE = 6                           # so breit ist der Rand zum Ziehen der Größe
PULSE_SECONDS = 1.6                # Dauer einmal Pulsieren im Funkloch
SHOW_NAMES = {"overlay": "Overlay", "strip": "Streifen", "both": "Overlay und Streifen"}
SIDE_NAMES = {"right": "rechter Rand", "left": "linker Rand", "top": "oberer Rand"}
CURSORS = {"": "", "n": "size_ns", "s": "size_ns", "e": "size_we", "w": "size_we",
           "nw": "size_nw_se", "se": "size_nw_se", "ne": "size_ne_sw", "sw": "size_ne_sw"}
OVERDUE = 1.5                      # ab so vielen Sekunden Warten gilt ein Ping als überfällig
BG, FG, DIM, FRAME = "#15181d", "#e8eaed", "#8b929c", "#2c323a"
IDLE_RGB, BAD_RGB = (0x6b, 0x72, 0x80), pc.GRADIENT[-1][1]
COLORS = {"good": "#3ddc84", "mid": "#f5d547", "slow": "#ff9f43", "bad": "#ff4d4f", "idle": "#6b7280"}

PRESETS = (("Internet – Cloudflare (1.1.1.1)", "1.1.1.1"),
           ("Internet – Google (8.8.8.8)", "8.8.8.8"))


# ---------------------------------------------------------------- Windows-API
LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
MONITORENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC,
                                     ctypes.POINTER(wintypes.RECT), wintypes.LPARAM)


class WNDCLASS(ctypes.Structure):
    _fields_ = [("style", wintypes.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int), ("hInstance", wintypes.HINSTANCE),
                ("hIcon", wintypes.HICON), ("hCursor", wintypes.HANDLE),
                ("hbrBackground", wintypes.HBRUSH), ("lpszMenuName", wintypes.LPCWSTR),
                ("lpszClassName", wintypes.LPCWSTR)]


class NOTIFYICONDATA(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("hWnd", wintypes.HWND), ("uID", wintypes.UINT),
                ("uFlags", wintypes.UINT), ("uCallbackMessage", wintypes.UINT),
                ("hIcon", wintypes.HICON), ("szTip", wintypes.WCHAR * 128),
                ("dwState", wintypes.DWORD), ("dwStateMask", wintypes.DWORD),
                ("szInfo", wintypes.WCHAR * 256), ("uVersion", wintypes.UINT),
                ("szInfoTitle", wintypes.WCHAR * 64), ("dwInfoFlags", wintypes.DWORD),
                ("guidItem", ctypes.c_ubyte * 16), ("hBalloonIcon", wintypes.HICON)]


user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32", use_last_error=True)
dwmapi = ctypes.WinDLL("dwmapi")


def _api(func, restype, *argtypes):
    func.restype, func.argtypes = restype, argtypes
    return func


H, B, D, U, I = wintypes.HWND, wintypes.BOOL, wintypes.DWORD, wintypes.UINT, ctypes.c_int
W, L, S, P = wintypes.WPARAM, wintypes.LPARAM, wintypes.LPCWSTR, ctypes.c_void_p

GetAncestor = _api(user32.GetAncestor, H, H, U)
GetWindowLongPtr = _api(user32.GetWindowLongPtrW, ctypes.c_ssize_t, H, I)
SetWindowLongPtr = _api(user32.SetWindowLongPtrW, ctypes.c_ssize_t, H, I, ctypes.c_ssize_t)
SetLayeredWindowAttributes = _api(user32.SetLayeredWindowAttributes, B, H, D, ctypes.c_ubyte, D)
SetWindowPos = _api(user32.SetWindowPos, B, H, H, I, I, I, I, U)
GetForegroundWindow = _api(user32.GetForegroundWindow, H)
SetForegroundWindow = _api(user32.SetForegroundWindow, B, H)
IsWindow = _api(user32.IsWindow, B, H)
FindWindow = _api(user32.FindWindowW, H, S, S)
PostMessage = _api(user32.PostMessageW, B, H, U, W, L)
EnumDisplayMonitors = _api(user32.EnumDisplayMonitors, B, wintypes.HDC, P, MONITORENUMPROC, L)
SystemParametersInfo = _api(user32.SystemParametersInfoW, B, U, U, P, U)
GetCursorPos = _api(user32.GetCursorPos, B, ctypes.POINTER(wintypes.POINT))
RegisterWindowMessage = _api(user32.RegisterWindowMessageW, U, S)
RegisterClass = _api(user32.RegisterClassW, wintypes.ATOM, ctypes.POINTER(WNDCLASS))
CreateWindowEx = _api(user32.CreateWindowExW, H, D, S, S, D, I, I, I, I, H, wintypes.HMENU,
                      wintypes.HINSTANCE, P)
DestroyWindow = _api(user32.DestroyWindow, B, H)
DefWindowProc = _api(user32.DefWindowProcW, LRESULT, H, U, W, L)
PostQuitMessage = _api(user32.PostQuitMessage, None, I)
GetMessage = _api(user32.GetMessageW, I, ctypes.POINTER(wintypes.MSG), H, U, U)
DispatchMessage = _api(user32.DispatchMessageW, LRESULT, ctypes.POINTER(wintypes.MSG))
SetTimer = _api(user32.SetTimer, ctypes.c_size_t, H, ctypes.c_size_t, U, P)
KillTimer = _api(user32.KillTimer, B, H, ctypes.c_size_t)
CreateIconFromResourceEx = _api(user32.CreateIconFromResourceEx, wintypes.HICON, ctypes.c_char_p,
                                D, B, D, I, I, U)
DestroyIcon = _api(user32.DestroyIcon, B, wintypes.HICON)
GetSystemMetrics = _api(user32.GetSystemMetrics, I, I)
GetModuleHandle = _api(kernel32.GetModuleHandleW, wintypes.HMODULE, S)
CreateMutex = _api(kernel32.CreateMutexW, wintypes.HANDLE, P, B, S)
ShellNotifyIcon = _api(shell32.Shell_NotifyIconW, B, D, ctypes.POINTER(NOTIFYICONDATA))
DwmSetWindowAttribute = _api(dwmapi.DwmSetWindowAttribute, ctypes.c_long, H, D, P, D)

GWL_EXSTYLE = -20
WS_EX_TOPMOST, WS_EX_TRANSPARENT = 0x8, 0x20
WS_EX_TOOLWINDOW, WS_EX_LAYERED, WS_EX_NOACTIVATE = 0x80, 0x80000, 0x08000000
HWND_TOPMOST = -1
SWP_KEEP = 0x1 | 0x2 | 0x10 | 0x200          # NOSIZE, NOMOVE, NOACTIVATE, NOOWNERZORDER
WM_DESTROY, WM_CLOSE, WM_TIMER = 0x2, 0x10, 0x113
WM_LBUTTONUP, WM_RBUTTONUP = 0x202, 0x205
WM_TRAY, WM_REFRESH, WM_SHOW_OVERLAY = 0x8001, 0x8002, 0x8003
NIM_ADD, NIM_MODIFY, NIM_DELETE = 0, 1, 2
NIF_MESSAGE, NIF_ICON, NIF_TIP = 1, 2, 4
ERROR_ALREADY_EXISTS = 183


def monitor_rects():
    rects = []

    def callback(_monitor, _dc, rect, _data):
        r = rect.contents
        rects.append((r.left, r.top, r.right, r.bottom))
        return True

    EnumDisplayMonitors(None, None, MONITORENUMPROC(callback), 0)
    return rects


def work_area():
    """Hauptbildschirm ohne Taskleiste."""
    r = wintypes.RECT()
    SystemParametersInfo(0x30, 0, ctypes.byref(r), 0)        # SPI_GETWORKAREA
    return r.left, r.top, r.right, r.bottom


def set_alpha(hwnd, percent):
    SetLayeredWindowAttributes(hwnd, 0, round(percent * 2.55), 2)      # LWA_ALPHA


def style_window(hwnd, click_through, percent):
    """Werkzeugfenster ohne Fokus, wahlweise durchklickbar. Liefert True, wenn etwas zu ändern war.

    tkinter überschreibt den Stil gelegentlich, darum wird das regelmäßig aufgerufen.
    """
    old = GetWindowLongPtr(hwnd, GWL_EXSTYLE)
    new = (old | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE | WS_EX_LAYERED) & ~WS_EX_TRANSPARENT
    if click_through:
        new |= WS_EX_TRANSPARENT
    if new == old:
        return False
    SetWindowLongPtr(hwnd, GWL_EXSTYLE, new)
    # Bei 100 % setzt tkinter keinen Alphawert, dann bliebe das Fenster unsichtbar.
    set_alpha(hwnd, percent)
    return True


def hex_color(rgb):
    return "#%02x%02x%02x" % tuple(round(v) for v in rgb)


def cursor_pos():
    p = wintypes.POINT()
    GetCursorPos(ctypes.byref(p))
    return p.x, p.y


def dot_icon(color, size):
    """Icon mit einem geglätteten Farbpunkt im Speicher erzeugen."""
    r, g, b = (int(color[i:i + 2], 16) for i in (1, 3, 5))
    center, radius = (size - 1) / 2, size * 0.42
    pixels = bytearray()
    for y in range(size):
        for x in range(size):
            alpha = max(0.0, min(1.0, radius + 0.5 - math.hypot(x - center, y - center)))
            pixels += bytes((b, g, r, round(alpha * 255)))
    mask = bytes(((size + 31) // 32) * 4 * size)
    header = struct.pack("<IiiHHIIiiII", 40, size, size * 2, 1, 32, 0, len(pixels), 0, 0, 0, 0)
    data = header + bytes(pixels) + mask
    return CreateIconFromResourceEx(data, len(data), True, 0x00030000, size, size, 0)


# ---------------------------------------------------------------- Fehlerprotokoll
def log_error(text):
    """Unter pythonw gibt es keine Konsole, darum landen Fehler in einer Datei."""
    try:
        path = os.path.join(pc.data_dir(), "fehler.log")
        os.makedirs(pc.data_dir(), exist_ok=True)
        if os.path.exists(path) and os.path.getsize(path) > 200_000:
            os.replace(path, path + ".alt")
        with open(path, "a", encoding="utf-8") as f:
            f.write(f"--- {time.strftime('%Y-%m-%d %H:%M:%S')}\n{text}\n")
    except OSError:
        pass


# ---------------------------------------------------------------- Autostart
def autostart_command():
    folder = os.path.dirname(os.path.abspath(__file__))
    pythonw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    return f'"{pythonw}" "{os.path.join(folder, "Ping Overlay.pyw")}"'


def autostart_enabled():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            return winreg.QueryValueEx(key, RUN_VALUE)[0] == autostart_command()
    except OSError:
        return False


def set_autostart(on):
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
        if on:
            winreg.SetValueEx(key, RUN_VALUE, 0, winreg.REG_SZ, autostart_command())
        else:
            try:
                winreg.DeleteValue(key, RUN_VALUE)
            except FileNotFoundError:
                pass


# ---------------------------------------------------------------- Tray-Symbol
class Tray(threading.Thread):
    """Eigener Thread mit eigener Nachrichtenschleife.

    Spricht mit tkinter nur über `events`: ("menu", x, y) oder ("show",).
    """

    def __init__(self):
        super().__init__(daemon=True, name="Tray")
        self.events = queue.Queue()
        self.ok = False                 # Symbol ist wirklich angelegt
        self.failed = False             # Anlegen ist fehlgeschlagen (nicht nur: noch nicht versucht)
        self.hwnd = None
        self._state = ("idle", APP_NAME)
        self._icons = {}
        self._proc = WNDPROC(self._window_proc)     # Referenz halten!

    def update(self, color, tip):
        if (color, tip) != self._state:
            self._state = (color, tip)
            if self.hwnd:
                PostMessage(self.hwnd, WM_REFRESH, 0, 0)

    def close(self):
        if self.hwnd:
            PostMessage(self.hwnd, WM_CLOSE, 0, 0)
            self.join(2)

    def run(self):
        try:
            self._run()
        except Exception:
            self.ok, self.failed = False, True
            log_error(traceback.format_exc())

    def _run(self):
        size = GetSystemMetrics(49)                 # SM_CXSMICON
        self._icons = {name: dot_icon(color, size) for name, color in COLORS.items()}
        self._taskbar_created = RegisterWindowMessage("TaskbarCreated")
        instance = GetModuleHandle(None)
        cls = WNDCLASS(lpfnWndProc=self._proc, hInstance=instance, lpszClassName=TRAY_CLASS)
        RegisterClass(ctypes.byref(cls))
        # Normales, nie gezeigtes Fenster: reine Nachrichtenfenster bekommen TaskbarCreated nicht.
        self.hwnd = CreateWindowEx(0, TRAY_CLASS, APP_NAME, 0, 0, 0, 0, 0, None, None, instance, None)
        if not self.hwnd:
            raise ctypes.WinError(ctypes.get_last_error())
        self._add()
        msg = wintypes.MSG()
        while GetMessage(ctypes.byref(msg), None, 0, 0) > 0:
            DispatchMessage(ctypes.byref(msg))
        for icon in self._icons.values():
            DestroyIcon(icon)

    def _data(self):
        color, tip = self._state
        return NOTIFYICONDATA(cbSize=ctypes.sizeof(NOTIFYICONDATA), hWnd=self.hwnd, uID=1,
                              uFlags=NIF_MESSAGE | NIF_ICON | NIF_TIP, uCallbackMessage=WM_TRAY,
                              hIcon=self._icons[color], szTip=tip[:127])

    def _add(self):
        self.ok = bool(ShellNotifyIcon(NIM_ADD, ctypes.byref(self._data())))
        self.failed = not self.ok
        if self.ok:
            KillTimer(self.hwnd, 1)
        else:
            SetTimer(self.hwnd, 1, 5000, None)      # Taskleiste noch nicht bereit: später erneut

    def _window_proc(self, hwnd, msg, wparam, lparam):
        try:
            if msg == WM_TRAY:
                if lparam in (WM_LBUTTONUP, WM_RBUTTONUP):
                    self.events.put(("menu", *cursor_pos()))
                return 0
            if msg == WM_REFRESH:
                if self.ok:
                    ShellNotifyIcon(NIM_MODIFY, ctypes.byref(self._data()))
                return 0
            if msg == WM_SHOW_OVERLAY:
                self.events.put(("show",))
                return 0
            if msg == WM_TIMER or msg == self._taskbar_created:
                self._add()
                return 0
            if msg == WM_CLOSE:
                ShellNotifyIcon(NIM_DELETE, ctypes.byref(self._data()))
                self.ok = False
                DestroyWindow(hwnd)
                return 0
            if msg == WM_DESTROY:
                PostQuitMessage(0)
                return 0
        except Exception:
            log_error(traceback.format_exc())
            return 0
        return DefWindowProc(hwnd, msg, wparam, lparam)


# ---------------------------------------------------------------- Streifen
class Strip:
    """Schmaler Farbstreifen am Bildschirmrand, immer durchklickbar."""

    def __init__(self, root, cfg):
        self.cfg = cfg
        self.dead = False
        self.color = COLORS["idle"]
        self.shown = False
        self._pulsing = False
        self.win = tk.Toplevel(root, bg=COLORS["idle"])
        self.win.withdraw()
        self.win.title(APP_NAME + " Streifen")
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)

    @property
    def hwnd(self):
        return GetAncestor(self.win.winfo_id(), 2)

    def show(self, shown):
        self.shown = shown
        if shown:
            self.refresh()
            self.win.deiconify()
            self.win.update_idletasks()
            self.refresh()
        else:
            self.win.withdraw()

    def refresh(self):
        """Lage, Stil und Vordergrund nachziehen (Taskleiste, Auflösung oder Einstellung geändert)."""
        x, y, w, h = pc.strip_rect(self.cfg.strip_side, self.cfg.strip_width, work_area())
        win = self.win
        if (x, y, w, h) != (win.winfo_x(), win.winfo_y(), win.winfo_width(), win.winfo_height()):
            win.geometry(f"{w}x{h}+{x}+{y}")
            win.update_idletasks()
        style_window(self.hwnd, True, self.cfg.strip_opacity)
        if not self._pulsing:
            set_alpha(self.hwnd, self.cfg.strip_opacity)
        SetWindowPos(self.hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_KEEP)

    def set_state(self, color, dead):
        if color != self.color:
            self.color = color
            self.win.configure(bg=color)
        self.dead = dead
        if dead and self.shown and not self._pulsing:
            self._pulsing = True
            self._pulse(time.monotonic())

    def _pulse(self, start):
        """Im Funkloch zwischen 30 und 100 % der eingestellten Deckkraft schwingen."""
        wave = 0.5 + 0.5 * math.cos((time.monotonic() - start) * 2 * math.pi / PULSE_SECONDS)
        # Am Ende noch bis zur vollen Deckkraft ausschwingen, damit nichts springt
        if not self.shown or (not self.dead and wave > 0.95):
            self._pulsing = False
            set_alpha(self.hwnd, self.cfg.strip_opacity)
            return
        set_alpha(self.hwnd, self.cfg.strip_opacity * (0.3 + 0.7 * wave))
        self.win.after(50, self._pulse, start)


# ---------------------------------------------------------------- Overlay
class Overlay:
    def __init__(self, ping=pc.icmp_ping):
        self.cfg = pc.Settings.load()
        self.history = pc.History()
        self.scale_colors = pc.AdaptiveScale()
        self.hidden = False             # beides über das Menü ausgeblendet
        self.overlay_shown = False
        self.menu_open = False
        self.dialog = None
        self._drag = None               # beim Verschieben oder Ziehen: Zustand beim Anfassen
        self._drawn = None
        self._pending = None            # Startzeit des laufenden Pings
        self._shown_ms = None
        self._rgb, self._faded = IDLE_RGB, time.monotonic()     # gerade gezeigte Farbe, letzter Schritt

        front = GetForegroundWindow()   # tkinter holt sich beim Anlegen des Fensters den Fokus
        self.root = tk.Tk()
        self.root.withdraw()
        self.root.title(APP_NAME)
        self.root.report_callback_exception = lambda *exc: log_error(
            "".join(traceback.format_exception(*exc)))
        self.scale = self.root.winfo_fpixels("1i") / 96
        self.w, self.h = self.zoom(WIDTH), self.zoom(HEIGHT)
        self.root.overrideredirect(True)
        self.root.configure(bg=BG)
        self.root.attributes("-topmost", True)
        self.canvas = tk.Canvas(self.root, width=self.w, height=self.h, bg=BG, highlightthickness=0)
        self.canvas.pack()
        self.canvas.bind("<Motion>", lambda e: self._set_cursor(self._edge(e)))
        self.canvas.bind("<Button-1>", self._drag_start)
        self.canvas.bind("<B1-Motion>", self._drag_move)
        self.canvas.bind("<ButtonRelease-1>", self._drag_end)
        self.canvas.bind("<Button-3>", lambda e: self.show_menu(e.x_root, e.y_root))

        self.strip = Strip(self.root, self.cfg)
        self.pinger = pc.Pinger(self.cfg.target, self.cfg.interval, ping)
        self.tray = Tray()
        self.place()
        self.draw()
        self.root.attributes("-alpha", self.cfg.opacity / 100)
        self.root.update_idletasks()
        self.apply_style()              # vor dem Anzeigen, sonst blitzt ein Taskleisten-Eintrag auf
        self.update_visibility(front)
        self.keep_on_top()
        self.tray.start()
        self.pinger.start()
        self.poll()

    def px(self, value):
        """Maß an die Bildschirmskalierung anpassen (Menü, Dialog, Abstände)."""
        return round(value * self.scale)

    def zoom(self, value):
        """Wie px, zusätzlich mit der eingestellten Größe (alles im Overlay selbst)."""
        return round(value * self.scale * self.cfg.size / 100)

    # ---- Fenster
    @property
    def hwnd(self):
        return GetAncestor(self.root.winfo_id(), 2)      # GA_ROOT; tkinter kann es neu anlegen

    def apply_style(self):
        hwnd = self.hwnd
        # Ohne Tray-Symbol käme man an ein durchklickbares Overlay nicht mehr heran.
        if style_window(hwnd, self.cfg.click_through and self.tray.ok, self.cfg.opacity):
            corner = ctypes.c_int(2)                     # runde Ecken (Windows 11)
            DwmSetWindowAttribute(hwnd, 33, ctypes.byref(corner), 4)

    def move(self, geometry):
        self.root.geometry(geometry)
        # Sofort ausführen: Nach Größenwechseln verschluckt tkinter sonst gelegentlich Aufträge.
        self.root.update_idletasks()

    def place(self):
        """Gespeicherte Position anwenden, aber immer im sichtbaren Bereich bleiben."""
        x, y = self.cfg.x, self.cfg.y
        if x is None or y is None:
            x = self.root.winfo_screenwidth() - self.w - self.px(16)
            y = self.px(90)      # unter Fensterknöpfen, Tabs und Adresszeile maximierter Fenster
        x, y = pc.fit_position(x, y, self.w, self.h, monitor_rects())
        now = self.root.winfo_x(), self.root.winfo_y(), self.root.winfo_width(), self.root.winfo_height()
        if (x, y, self.w, self.h) != now or not self.root.winfo_ismapped():
            self.move(f"{self.w}x{self.h}+{x}+{y}")

    def keep_on_top(self):
        self.root.after(500, self.keep_on_top)
        if self.hidden and not self.tray.ok:
            self.set_hidden(False)
        if self.menu_open or self._drag:
            return
        self.update_visibility()
        if self.strip.shown:
            self.strip.refresh()
        if not self.overlay_shown:
            return
        self.place()
        self.apply_style()
        SetWindowPos(self.hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_KEEP)

    def update_visibility(self, before=None):
        """Overlay und Streifen passend zur Einstellung ein- oder ausblenden.

        Das gerade benutzte Programm (before) behält dabei den Fokus.
        """
        # Nur der Streifen wäre ohne Tray-Symbol nicht mehr bedienbar.
        overlay = not self.hidden and (self.cfg.show != "strip" or self.tray.failed)
        strip = not self.hidden and self.cfg.show != "overlay"
        if before is None and (overlay, strip) == (self.overlay_shown, self.strip.shown):
            return
        before = before or GetForegroundWindow()
        if strip != self.strip.shown:
            self.strip.show(strip)
        if overlay != self.overlay_shown:
            self.overlay_shown = overlay
            if overlay:
                self.root.deiconify()
                self.root.update_idletasks()
                self.apply_style()
            else:
                self.root.withdraw()
        if before and IsWindow(before) and GetForegroundWindow() in (self.hwnd, self.strip.hwnd):
            SetForegroundWindow(before)

    def set_hidden(self, hidden):
        self.hidden = hidden
        self.update_visibility()

    def set_show(self, show):
        self.cfg.show = show
        self.update_visibility()
        self.save()

    def set_strip(self, name, value):
        setattr(self.cfg, name, value)
        if self.strip.shown:
            self.strip.refresh()
        self.save()

    # ---- Verschieben und am Rand ziehen
    def _edge(self, event):
        return pc.edge_at(event.x, event.y, self.w, self.h, self.px(EDGE))

    def _set_cursor(self, edge):
        if self.canvas["cursor"] != CURSORS[edge]:
            self.canvas.configure(cursor=CURSORS[edge])

    def _drag_start(self, event):
        self._drag = (self._edge(event), event.x_root, event.y_root,
                      self.root.winfo_x(), self.root.winfo_y(), self.w, self.h)

    def _drag_move(self, event):
        if not self._drag:
            return
        edge, x0, y0, x, y, w, h = self._drag
        dx, dy = event.x_root - x0, event.y_root - y0
        if not edge:
            self.move(f"+{x + dx}+{y + dy}")
            return
        size = pc.drag_size(edge, w, h, dx, dy, WIDTH * self.scale, HEIGHT * self.scale)
        if size == self.cfg.size or not (dx or dy):
            return
        self._apply_size(size)
        # Die gegenüberliegende Seite bleibt stehen
        x += w - self.w if "w" in edge else 0
        y += h - self.h if "n" in edge else 0
        self.move(f"{self.w}x{self.h}+{x}+{y}")
        self.draw()

    def _drag_end(self, _event):
        if not self._drag:
            return
        self._drag = None
        self.root.update_idletasks()
        x, y = pc.fit_position(self.root.winfo_x(), self.root.winfo_y(), self.w, self.h, monitor_rects())
        self.cfg.x, self.cfg.y = x, y
        self.place()
        self.save()

    def save(self):
        try:
            self.cfg.save()
        except OSError:
            log_error(traceback.format_exc())

    # ---- Daten abholen
    def poll(self):
        self.root.after(100, self.poll)
        self._pending = self.pinger.pending_since        # vor dem Abholen lesen, siehe waiting()
        while True:
            try:
                generation, sample = self.pinger.results.get_nowait()
            except queue.Empty:
                break
            if generation == self.pinger.generation:
                max_gap = pc.TIMEOUT_MS / 1000 + self.cfg.interval + 12
                self.history.add(sample, max_gap)
                self.scale_colors.add(sample, max_gap)
        while not self.menu_open:
            try:
                event = self.tray.events.get_nowait()
            except queue.Empty:
                break
            if event[0] == "menu":
                self.show_menu(event[1], event[2])
            else:
                self.set_hidden(False)
        self.draw()

    def waiting(self):
        """Ist der laufende Ping überfällig? Ein inzwischen abgeholtes Ergebnis zählt nicht doppelt."""
        since, last = self._pending, self.history.last
        return (since is not None and time.monotonic() - since > OVERDUE
                and (last is None or last.t < since))

    @property
    def green(self):
        """Bis zu so viel ms ist die Anzeige gerade ganz grün."""
        return self.scale_colors.green if self.cfg.adaptive else pc.GREEN_MAX

    def current(self):
        """(Text, Stufe, Zielfarbe, Funkloch) aus dem beruhigten Verlauf."""
        state, ms, color_ms = self.history.calm(self.cfg.smooth, self.waiting())
        self._shown_ms = None if ms is None else pc.steady(self._shown_ms, ms)
        ms = self._shown_ms
        if state == "idle":
            return "…", "idle", IDLE_RGB, False
        if state == "dead":
            lost = next((s for s in reversed(self.history.samples) if s.ms is None), None)
            return pc.STATUS_TEXT[lost.status if lost else pc.NO_REPLY], "bad", BAD_RGB, True
        return ("< 1 ms" if ms == 0 else f"{ms} ms"), pc.level(color_ms, self.green), \
            pc.gradient(color_ms, self.green), False

    def draw(self):
        now = time.monotonic()
        dt = min(0.5, now - self._faded)
        self._faded = now
        self.scale_colors.step(dt)
        text, level, target, dead = self.current()
        self._rgb = pc.fade(self._rgb, target, dt)
        color = hex_color(self._rgb)
        self.strip.set_state(color, dead)
        recent = self.history.recent
        loss = self.history.loss()
        self.tray.update(level, f"Ping {self.cfg.target}: {text}\n{pc.loss_text(loss)}")
        if not self.overlay_shown:
            return
        state = (text, level, self.green, [(s.t, s.ms) for s in recent])
        if state == self._drawn:
            self.canvas.itemconfigure("dot", fill=color)      # nur die Farbe blendet weiter
            return
        self._drawn = state
        c, px = self.canvas, self.zoom
        c.delete("all")
        c.create_rectangle(0, 0, self.w - 1, self.h - 1, outline=FRAME)
        # Als Zeichen statt create_oval, weil nur Text geglättet wird
        c.create_text(px(17), px(21), text="●", fill=color, font=("Segoe UI", -px(18)), tags="dot")
        big = len(text) <= 8
        c.create_text(px(29), px(22), text=text, anchor="w", fill=COLORS["bad"] if level == "bad" else FG,
                      font=("Segoe UI Semibold", -px(20 if big else 13)))

        # Balkenbreite als Kommazahl, damit der Verlauf bei jeder Größe gleich viel Platz einnimmt
        step, base, top, right = 3.2 * self.scale * self.cfg.size / 100, px(27), px(7), self.w - px(11)
        c.create_line(round(right - step * pc.WINDOW), base, right, base, fill=FRAME)
        count = len(recent)
        for i, s in enumerate(recent):              # neueste Messung rechts
            x, end = round(right - step * (count - i)), round(right - step * (count - i - 1)) - 1
            # Wurzel-Skala bis 1000 ms: kleine Unterschiede bleiben sichtbar.
            # Nur verlorene Pings haben die volle Höhe, Antworten höchstens 70 %.
            part = 1 if s.ms is None else 0.7 * min(1, math.sqrt(s.ms / 1000))
            c.create_rectangle(x, base - max(px(2), round((base - top) * part)), max(end, x + 1), base,
                               fill=hex_color(BAD_RGB if s.ms is None else pc.gradient(s.ms, self.green)),
                               outline="")
        lost = "bad" if loss >= 10 else "slow"
        c.create_text(self.w - px(11), px(35), text=pc.loss_text(loss), anchor="e",
                      fill=COLORS[lost] if loss else DIM, font=("Segoe UI", -px(11)))

    # ---- Menü
    def build_menu(self):
        style = dict(tearoff=0, bg="#39414c", fg=FG, activebackground="#566273", activeforeground=FG,
                     disabledforeground="#9aa2ad", selectcolor=FG, bd=0, font=("Segoe UI", -self.px(13)))
        menu = tk.Menu(self.root, **style)
        # Variablen am Menü festhalten, sonst räumt Python sie weg und die Häkchen fehlen
        menu.vars = []

        def var(kind, value):
            menu.vars.append(kind(self.root, value))
            return menu.vars[-1]

        stats = self.history.stats()
        head = "Noch keine Antwort" if stats is None else f"Ø {stats[0]} ms · Min {stats[1]} · Max {stats[2]}"
        # Infozeilen ohne Befehl; "disabled" würde Windows als unscharfen Relieftext zeichnen
        menu.add_command(label=head)
        menu.add_command(label=f"{pc.loss_text(self.history.loss())} (Pings: {len(self.history.recent)})")
        menu.add_separator()

        sub = tk.Menu(menu, **style)
        chosen = var(tk.StringVar, self.cfg.show)
        for value, label in SHOW_NAMES.items():
            sub.add_radiobutton(label=label, value=value, variable=chosen,
                                state="normal" if value != "strip" or self.tray.ok else "disabled",
                                command=lambda v=value: self.set_show(v))
        menu.add_cascade(label=f"Anzeige: {SHOW_NAMES[self.cfg.show]}", menu=sub)

        sub = tk.Menu(menu, **style)
        chosen = var(tk.StringVar, self.cfg.target)
        entries = list(PRESETS)
        if self.cfg.custom and self.cfg.custom not in [p[1] for p in PRESETS]:
            entries.append((self.cfg.custom, self.cfg.custom))
        for label, target in entries:
            sub.add_radiobutton(label=label, value=target, variable=chosen,
                                command=lambda t=target: self.set_target(t))
        sub.add_separator()
        sub.add_command(label="Eigene Adresse …", command=lambda: self.root.after(50, self.ask_target))
        menu.add_cascade(label=f"Ziel: {self.cfg.target}", menu=sub)

        sub = tk.Menu(menu, **style)
        chosen = var(tk.IntVar, self.cfg.interval)
        for sec in pc.INTERVALS:
            sub.add_radiobutton(label="jede Sekunde" if sec == 1 else f"alle {sec} Sekunden", value=sec,
                                variable=chosen, command=lambda s=sec: self.set_interval(s))
        menu.add_cascade(label=f"Intervall: {self.cfg.interval} s", menu=sub)

        sub = tk.Menu(menu, **style)
        chosen = var(tk.IntVar, self.cfg.smooth)
        for sec in pc.SMOOTH:
            hint = {pc.SMOOTH[0]: " (lebhaft)", pc.SMOOTH[-1]: " (sehr ruhig)"}.get(sec, "")
            sub.add_radiobutton(label=f"{sec} Sekunden{hint}", value=sec, variable=chosen,
                                command=lambda s=sec: self.set_smooth(s))
        menu.add_cascade(label=f"Beruhigung: {self.cfg.smooth} s", menu=sub)

        sub = tk.Menu(menu, **style)
        chosen = var(tk.BooleanVar, self.cfg.adaptive)
        for value, label in ((True, "dynamisch (lernt, was gerade normal ist)"),
                             (False, f"fest (Grün bis {pc.GREEN_MAX} ms)")):
            sub.add_radiobutton(label=label, value=value, variable=chosen,
                                command=lambda v=value: self.set_adaptive(v))
        menu.add_cascade(label=f"Farbskala: {'dynamisch' if self.cfg.adaptive else 'fest'}, "
                               f"Grün bis {self.green} ms", menu=sub)
        menu.add_separator()

        sub = tk.Menu(menu, **style)
        groups = (("strip_side", tk.StringVar, SIDE_NAMES.items()),
                  ("strip_width", tk.IntVar, [(v, f"{v} Pixel breit") for v in pc.STRIP_WIDTHS]),
                  ("strip_opacity", tk.IntVar, [(v, f"{v} % Deckkraft") for v in pc.STRIP_OPACITIES]))
        for name, kind, choices in groups:
            chosen = var(kind, getattr(self.cfg, name))
            for value, label in choices:
                sub.add_radiobutton(label=label, value=value, variable=chosen,
                                    command=lambda n=name, v=value: self.set_strip(n, v))
            if name != "strip_opacity":
                sub.add_separator()
        menu.add_cascade(label=f"Streifen: {SIDE_NAMES[self.cfg.strip_side]}, {self.cfg.strip_width} px, "
                               f"{self.cfg.strip_opacity} %", menu=sub)

        sub = tk.Menu(menu, **style)
        chosen = var(tk.IntVar, self.cfg.opacity)
        for value in pc.OPACITIES:
            sub.add_radiobutton(label=f"{value} %", value=value, variable=chosen,
                                command=lambda v=value: self.set_opacity(v))
        menu.add_cascade(label=f"Overlay-Deckkraft: {self.cfg.opacity} %", menu=sub)

        sub = tk.Menu(menu, **style)
        chosen = var(tk.IntVar, round(self.cfg.size))
        for value in pc.SIZES:
            sub.add_radiobutton(label=f"{value} %", value=value, variable=chosen,
                                command=lambda v=value: self.set_size(v))
        menu.add_cascade(label=f"Overlay-Größe: {round(self.cfg.size)} %", menu=sub)

        needs_tray = "normal" if self.tray.ok else "disabled"
        menu.add_checkbutton(label="Overlay durchklickbar (zurück über Tray-Symbol)", state=needs_tray,
                             variable=var(tk.BooleanVar, self.cfg.click_through),
                             command=self.toggle_click_through)
        menu.add_command(label="Overlay-Position zurücksetzen", command=self.reset_position)
        menu.add_separator()
        menu.add_command(label="Anzeige einblenden" if self.hidden else "Anzeige ausblenden",
                         state=needs_tray, command=lambda: self.set_hidden(not self.hidden))
        menu.add_checkbutton(label="Mit Windows starten", variable=var(tk.BooleanVar, autostart_enabled()),
                             command=self.toggle_autostart)
        menu.add_separator()
        menu.add_command(label="Beenden", command=self.quit)
        return menu

    def show_menu(self, x, y):
        if self.menu_open:
            return
        self.menu_open = True
        before = GetForegroundWindow()
        menu = self.build_menu()
        # Ohne Vordergrund schließt Windows das Menü nicht, wenn man daneben klickt. Ein
        # ausgeblendetes Overlay kann ihn nicht bekommen, dann übernimmt ein unsichtbares Fenster.
        helper = None
        if not self.overlay_shown:
            helper = tk.Toplevel(self.root)
            helper.overrideredirect(True)
            helper.attributes("-alpha", 0)
            helper.geometry(f"1x1+{x}+{y}")
            helper.update_idletasks()
        owner = GetAncestor(helper.winfo_id(), 2) if helper else self.hwnd
        try:
            SetForegroundWindow(owner)
            menu.tk_popup(x, y)
        finally:
            menu.grab_release()
            self.menu_open = False
            # Fokus nur zurückgeben, wenn ihn nicht schon ein angeklicktes Fenster hat
            if before and IsWindow(before) and GetForegroundWindow() in (None, owner):
                SetForegroundWindow(before)
            if helper:
                helper.destroy()
            self.root.after(2000, menu.destroy)      # erst nach dem Menübefehl aufräumen

    def set_target(self, target):
        self.cfg.target = target
        self.pinger.configure(target=target)
        self.history.clear()
        self.scale_colors.reset()
        self.save()

    def set_interval(self, seconds):
        self.cfg.interval = seconds
        self.pinger.configure(interval=seconds)
        self.save()

    def set_smooth(self, seconds):
        self.cfg.smooth = seconds
        self.save()

    def set_adaptive(self, on):
        self.cfg.adaptive = on
        self.save()

    def set_opacity(self, value):
        self.cfg.opacity = value
        self.root.attributes("-alpha", value / 100)
        self.apply_style()
        self.save()

    def _apply_size(self, value):
        self.cfg.size = value
        self.w, self.h = self.zoom(WIDTH), self.zoom(HEIGHT)
        self.canvas.configure(width=self.w, height=self.h)
        self._drawn = None

    def set_size(self, value):
        old = self.w, self.h
        self._apply_size(value)
        if self.cfg.x is not None and self.cfg.y is not None:
            self.cfg.x, self.cfg.y = pc.resize_position(self.cfg.x, self.cfg.y, old, (self.w, self.h),
                                                        monitor_rects())
        self.place()
        self.draw()
        self.save()

    def toggle_click_through(self):
        self.cfg.click_through = not self.cfg.click_through
        self.apply_style()
        self.save()

    def reset_position(self):
        self.cfg.x = self.cfg.y = None
        self.place()
        self.save()

    def toggle_autostart(self):
        try:
            set_autostart(not autostart_enabled())
        except OSError:
            log_error(traceback.format_exc())

    def ask_target(self):
        if self.dialog and self.dialog.winfo_exists():
            self.dialog.focus_force()
            return
        win = self.dialog = tk.Toplevel(self.root, bg=BG, padx=self.px(16), pady=self.px(14))
        win.title("Eigene Adresse")
        win.resizable(False, False)
        win.attributes("-topmost", True)
        font = ("Segoe UI", -self.px(13))
        tk.Label(win, text="IPv4-Adresse oder Name, der gepingt werden soll:", bg=BG, fg=FG,
                 font=font).pack(anchor="w")
        entry = tk.Entry(win, bg="#242a32", fg=FG, insertbackground=FG, relief="flat", width=34, font=font)
        entry.insert(0, self.cfg.custom)
        entry.select_range(0, "end")
        entry.pack(fill="x", pady=self.px(8), ipady=self.px(4))
        hint = tk.Label(win, text="", bg=BG, fg=COLORS["bad"], font=font)
        hint.pack(anchor="w")

        def accept(_event=None):
            target = pc.clean_target(entry.get())
            if target is None:
                hint.configure(text="Das ist keine gültige Adresse.")
                return
            self.cfg.custom = target
            win.destroy()
            self.set_target(target)

        row = tk.Frame(win, bg=BG)
        row.pack(anchor="e", pady=(self.px(6), 0))
        for text, command in (("Abbrechen", win.destroy), ("Übernehmen", accept)):
            tk.Button(row, text=text, command=command, bg="#2c343e", fg=FG, activebackground="#36404d",
                      activeforeground=FG, relief="flat", padx=self.px(12), pady=self.px(3),
                      font=font).pack(side="left", padx=(self.px(8), 0))
        win.bind("<Return>", accept)
        win.bind("<Escape>", lambda e: win.destroy())
        win.update_idletasks()
        win.geometry(f"+{(win.winfo_screenwidth() - win.winfo_reqwidth()) // 2}"
                     f"+{(win.winfo_screenheight() - win.winfo_reqheight()) // 3}")
        win.focus_force()
        entry.focus_set()

    def quit(self):
        self.pinger.stop()
        self.tray.close()
        self.root.destroy()


# ---------------------------------------------------------------- Start
def main():
    mutex = CreateMutex(None, False, MUTEX_NAME)
    if mutex and ctypes.get_last_error() == ERROR_ALREADY_EXISTS:
        other = FindWindow(TRAY_CLASS, None)         # läuft schon: nur wieder einblenden
        if other:
            PostMessage(other, WM_SHOW_OVERLAY, 0, 0)
        return 0
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except (OSError, AttributeError):
        pass
    try:
        Overlay().root.mainloop()
    except Exception:
        log_error(traceback.format_exc())
        raise
    return 0


if __name__ == "__main__":
    sys.exit(main())
