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
import ping_menu as pm

APP_NAME = "Ping-Overlay"
TRAY_CLASS = "PingOverlayTray"
MUTEX_NAME = "Local\\PingOverlay-Einzelinstanz"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE = "PingOverlay"

WIDTH, HEIGHT = 230, 44            # bei 100 % Skalierung
SPEED_LINE = 18                    # so viel höher mit Speedtest
EDGE = 6                           # so breit ist der Rand zum Ziehen der Größe
PULSE_SECONDS = 1.6                # Dauer einmal Pulsieren im Funkloch
CURSORS = {"": "", "n": "size_ns", "s": "size_ns", "e": "size_we", "w": "size_we",
           "nw": "size_nw_se", "se": "size_nw_se", "ne": "size_ne_sw", "sw": "size_ne_sw"}
OVERDUE = 1.5                      # ab so vielen Sekunden Warten gilt ein Ping als überfällig
BG, FG, DIM, FRAME = "#15181d", "#e8eaed", "#8b929c", "#2c323a"
IDLE_RGB, BAD_RGB = (0x6b, 0x72, 0x80), pc.GRADIENT[-1][1]
COLORS = {"good": "#3ddc84", "mid": "#f5d547", "slow": "#ff9f43", "bad": "#ff4d4f", "idle": "#6b7280"}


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
    """Schmaler Farbstreifen am Bildschirmrand, immer durchklickbar.

    Als Rahmen besteht er aus drei Fenstern (links, oben, rechts), sonst wird nur das erste benutzt.
    """

    def __init__(self, root, cfg):
        self.cfg = cfg
        self.dead = False
        self.color = COLORS["idle"]
        self.shown = False
        self._pulsing = False
        self.wins = []
        for _ in range(3):
            win = tk.Toplevel(root, bg=COLORS["idle"])
            win.withdraw()
            win.title(APP_NAME + " Streifen")
            win.overrideredirect(True)
            win.attributes("-topmost", True)
            self.wins.append(win)
        self.used = []                  # gerade sichtbare Teile

    @property
    def hwnds(self):
        return [GetAncestor(win.winfo_id(), 2) for win in self.wins]

    def show(self, shown):
        self.shown = shown
        if shown:
            self.refresh()
        else:
            for win in self.wins:
                win.withdraw()
            self.used = []

    def refresh(self):
        """Lage, Stil und Vordergrund nachziehen (Taskleiste, Auflösung oder Einstellung geändert)."""
        rects = pc.strip_rects(self.cfg.strip_side, self.cfg.strip_width, work_area())
        used = self.wins[:len(rects)]
        for win in self.wins[len(rects):]:
            if win in self.used:
                win.withdraw()
        for win, (x, y, w, h) in zip(used, rects):
            if win not in self.used:
                win.deiconify()
                win.update_idletasks()
            if (x, y, w, h) != (win.winfo_x(), win.winfo_y(), win.winfo_width(), win.winfo_height()):
                win.geometry(f"{w}x{h}+{x}+{y}")
                win.update_idletasks()
            hwnd = GetAncestor(win.winfo_id(), 2)
            style_window(hwnd, True, self.cfg.strip_opacity)
            if not self._pulsing:
                set_alpha(hwnd, self.cfg.strip_opacity)
            SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_KEEP)
        self.used = used

    def _alpha(self, percent):
        for win in self.used:
            set_alpha(GetAncestor(win.winfo_id(), 2), percent)

    def set_state(self, color, dead):
        if color != self.color:
            self.color = color
            for win in self.wins:
                win.configure(bg=color)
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
            self._alpha(self.cfg.strip_opacity)
            return
        self._alpha(self.cfg.strip_opacity * (0.3 + 0.7 * wave))
        self.wins[0].after(50, self._pulse, start)


# ---------------------------------------------------------------- Overlay
class Overlay:
    def __init__(self, ping=pc.icmp_ping, test=pc.speed_test, check=pc.web_check, counters=pc.net_counters):
        self.cfg = pc.Settings.load()
        self.history = pc.History()
        self.scale_colors = pc.AdaptiveScale()
        self.hidden = False             # beides über das Menü ausgeblendet
        self.overlay_shown = False
        self.menu = self.settings = None        # offenes Menü und Einstellungsfenster
        self.view = "…", COLORS["idle"]         # gezeigter Text und Farbe, auch für Menü und Einstellungen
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
        self.ui = pm.Ui(self.root, self.scale)
        self.w, self.h = self.zoom(WIDTH), self.zoom(self.height)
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
        self.net = pc.NetState()
        self.tester = pc.NetTester(self.cfg.speed, self.cfg.speed_minutes, self.cfg.web, test, check, counters)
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
        self.tester.start()
        self.poll()

    def px(self, value):
        """Maß an die Bildschirmskalierung anpassen (Ränder, Abstände)."""
        return round(value * self.scale)

    @property
    def height(self):
        """Höhe des Fensters bei 100 %, mit Speedtest eine Zeile mehr."""
        return HEIGHT + (SPEED_LINE if self.cfg.speed else 0)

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
        if self.settings:
            self.settings.refresh()
        if self.menu or self._drag:             # das Menü soll über dem Overlay bleiben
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
        if before and IsWindow(before) and GetForegroundWindow() in (self.hwnd, *self.strip.hwnds):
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
        size = pc.drag_size(edge, w, h, dx, dy, WIDTH * self.scale, self.height * self.scale)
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
        while True:
            try:
                kind, result = self.tester.results.get_nowait()
            except queue.Empty:
                break
            if kind == "web" and self.cfg.web:
                self.net.add_web(result)
            elif kind == "speed" and self.cfg.speed:
                self.net.add_speed(result)
        while True:
            try:
                event = self.tray.events.get_nowait()
            except queue.Empty:
                break
            if event[0] == "menu":
                self.show_menu(event[1], event[2])
            else:
                self.set_hidden(False)
        self.draw()
        if self.menu:
            self.menu.refresh()
        if self.settings:
            self.settings.status.refresh()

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
        """(Text, Stufe, Zielfarbe, Funkloch, Zahl rot) aus dem beruhigten Verlauf und dem Tempo."""
        state, ms, color_ms = self.history.calm(self.cfg.smooth, self.waiting())
        self.tester.dead = state == "dead"          # im Funkloch ruht der Speedtest
        self._shown_ms = None if ms is None else pc.steady(self._shown_ms, ms)
        ms = self._shown_ms
        problem = self.net.web_problem() if self.cfg.web else None
        if state == "idle" and not problem:
            return "…", "idle", IDLE_RGB, False, False
        if problem == "portal" or (problem and state != "dead"):
            return pc.WEB_TEXT[problem], "bad", BAD_RGB, True, True
        if state == "dead":
            lost = next((s for s in reversed(self.history.samples) if s.ms is None), None)
            return pc.STATUS_TEXT[lost.status if lost else pc.NO_REPLY], "bad", BAD_RGB, True, True
        # Alles auf die feste Skala umrechnen; es zählt das Schlechteste aus Ping, Download und Upload.
        value = ping = color_ms * pc.GREEN_MAX / self.green
        if self.cfg.speed:
            value = max(ping, self.net.speed_ms(time.monotonic(), self.cfg.speed_minutes))
        return ("< 1 ms" if ms == 0 else f"{ms} ms"), pc.level(value), pc.gradient(value), False, \
            pc.level(ping) == "bad"

    def speed_line(self):
        """((Text, Stufe) für Download, (Text, Stufe) für Upload) oder (Hinweis, None)."""
        latest = self.net.latest(time.monotonic(), self.cfg.speed_minutes)
        if latest is None:
            if self.tester.dead:
                return "Tempo: wartet aufs Netz", None
            if self.tester.busy:
                return "Tempo: wartet, die Leitung ist belegt", None
            return "Tempo wird gemessen …", None
        parts = []
        for arrow, value, more, levels in (("↓", latest.down, latest.down_more, pc.DOWN_LEVELS),
                                           ("↑", latest.up, latest.up_more, pc.UP_LEVELS)):
            level = "idle" if value is None else pc.level(pc.speed_ms(value, levels))
            parts.append((f"{arrow} {pc.speed_text(value, more)} Mbit/s", level))
        return tuple(parts)

    def speed_summary(self):
        """Eine Zeile für Menü, Einstellungen und Tray-Symbol."""
        line = self.speed_line()
        return line[0] if line[1] is None else f"{line[0][0]} · {line[1][0]}"

    def draw(self):
        now = time.monotonic()
        dt = min(0.5, now - self._faded)
        self._faded = now
        self.scale_colors.step(dt)
        text, level, target, dead, red = self.current()
        self._rgb = pc.fade(self._rgb, target, dt)
        color = hex_color(self._rgb)
        self.view = text, color
        self.strip.set_state(color, dead)
        recent = self.history.recent
        loss = self.history.loss()
        tip = f"Ping {self.cfg.target}: {text}\n{pc.loss_text(loss)}"
        speed = self.speed_line() if self.cfg.speed else None
        if speed:
            tip += "\n" + self.speed_summary()
        self.tray.update(level, tip)
        if not self.overlay_shown:
            return
        state = (text, level, red, self.green, [(s.t, s.ms) for s in recent], speed, self.h)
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
        c.create_text(px(29), px(22), text=text, anchor="w", fill=COLORS["bad"] if red else FG,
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
        if speed:
            c.create_line(px(9), px(45), self.w - px(9), px(45), fill=FRAME)
            font = ("Segoe UI", -px(11))
            if speed[1] is None:
                c.create_text(px(11), px(53), text=speed[0], anchor="w", fill=DIM, font=font)
            else:
                # Unauffällig, solange es reicht; sonst in der Ampelfarbe
                for (part, part_level), x, anchor in ((speed[0], px(11), "w"), (speed[1], self.w - px(11), "e")):
                    c.create_text(x, px(53), text=part, anchor=anchor, font=font,
                                  fill=DIM if part_level in ("good", "idle") else COLORS[part_level])

    # ---- Menü und Einstellungen
    monitors = staticmethod(monitor_rects)
    autostart_enabled = staticmethod(autostart_enabled)

    def show_menu(self, x, y):
        if self.menu:
            self.menu.close()
        self.menu = pm.Menu(self, self.ui, x, y)

    def open_settings(self):
        if self.settings:
            self.settings.show()
        else:
            self.settings = pm.SettingsWindow(self, self.ui)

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

    def set_speed(self, on):
        self.cfg.speed = on
        self.tester.configure(speed=on)
        if not on:
            self.net.speeds.clear()
        self.set_size(self.cfg.size)             # Fenster eine Zeile höher oder niedriger

    def set_speed_minutes(self, minutes):
        self.cfg.speed_minutes = minutes
        self.tester.configure(minutes=minutes)
        self.save()

    def set_web(self, on):
        self.cfg.web = on
        self.tester.configure(web=on)
        if not on:
            self.net.add_web(None)
            self.net.web_fails = 0
        self.save()

    def set_opacity(self, value):
        self.cfg.opacity = value
        self.root.attributes("-alpha", value / 100)
        self.apply_style()
        self.save()

    def _apply_size(self, value):
        self.cfg.size = value
        self.w, self.h = self.zoom(WIDTH), self.zoom(self.height)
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

    def quit(self):
        self.pinger.stop()
        self.tester.stop()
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
