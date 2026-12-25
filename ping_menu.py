"""Menü und Einstellungsfenster des Ping-Overlays.

Beides ist selbst gezeichnet: Windows-Menüs lassen sich kaum einfärben. Alle Änderungen gehen
über die Methoden von `Overlay` und wirken sofort.
"""
import ctypes
import math
import struct
import tkinter as tk
import zlib
from ctypes import wintypes
from tkinter import font as tkfont

import ping_core as pc

# Neutrale Flächen, ein Blau für alles Ausgewählte. Grün, Gelb, Orange und Rot bleiben dem Ping vorbehalten.
SIDE, PAGE, CARD = "#101318", "#15191f", "#1c2128"         # Seitenleiste, Hintergrund, Karte
LINE, CONTROL, HOVER = "#2a313b", "#13171c", "#2a323d"     # Ränder, Auswahlfelder, unter der Maus
BUTTON, BUTTON_HOVER = "#2b333e", "#36404d"
TEXT, SOFT, OFF = "#eef1f5", "#a0a9b6", "#5d6673"          # Text, Erklärungen, nicht verfügbar
ACCENT, ACCENT_TEXT, FOCUS = "#2f6ae0", "#ffffff", "#7fa8f5"
WARN, BAD = "#ff9f43", "#ff6b6d"

MENU_WIDTH, SIDE_WIDTH, CARD_WIDTH, INSET = 276, 184, 500, 18      # bei 100 % Skalierung

SHOW_NAMES = (("overlay", "Fenster"), ("strip", "Streifen"), ("both", "Beides"))
SIDE_NAMES = (("left", "Links"), ("top", "Oben"), ("right", "Rechts"), ("frame", "Rahmen"))
PRESETS = (("1.1.1.1", "Cloudflare"), ("8.8.8.8", "Google"))
CUSTOM = "custom"

user32, dwmapi = ctypes.WinDLL("user32"), ctypes.WinDLL("dwmapi")


def _api(func, restype, *argtypes):
    func.restype, func.argtypes = restype, argtypes
    return func


GetAncestor = _api(user32.GetAncestor, wintypes.HWND, wintypes.HWND, wintypes.UINT)
GetForegroundWindow = _api(user32.GetForegroundWindow, wintypes.HWND)
SetForegroundWindow = _api(user32.SetForegroundWindow, wintypes.BOOL, wintypes.HWND)
IsWindow = _api(user32.IsWindow, wintypes.BOOL, wintypes.HWND)
GetAsyncKeyState = _api(user32.GetAsyncKeyState, ctypes.c_short, ctypes.c_int)
DwmSetWindowAttribute = _api(dwmapi.DwmSetWindowAttribute, ctypes.c_long, wintypes.HWND,
                             wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD)
DWM_DARK, DWM_CORNER, DWM_BORDER, DWM_CAPTION = 20, 33, 34, 35


def top_hwnd(win):
    return GetAncestor(win.winfo_id(), 2)


def dwm(win, attribute, value):
    """value: Zahl oder Farbe "#rrggbb"."""
    if isinstance(value, str):
        r, g, b = _rgb(value)
        value = r | g << 8 | b << 16
    DwmSetWindowAttribute(top_hwnd(win), attribute, ctypes.byref(ctypes.c_int(value)), 4)


# ---------------------------------------------------------------- Zeichnen
def _rgb(color):
    return tuple(int(color[i:i + 2], 16) for i in (1, 3, 5)) if isinstance(color, str) else tuple(color)


def rounded_png(w, h, radius, fill, border=None):
    """Rechteck mit geglätteten runden Ecken als PNG; tkinter selbst zeichnet nur kantig.

    fill: eine Farbe oder eine Liste mit einer Farbe je Bildspalte (Farbverlauf).
    """
    r = min(radius, w // 2, h // 2)
    columns = [_rgb(c) for c in fill] if isinstance(fill, list) else [_rgb(fill)] * w
    edge = _rgb(border) if border else None

    def line(y):
        out = bytearray(b"\0")                  # PNG-Filter: keiner
        for x in range(w):
            near = min(x, w - 1 - x)
            alpha, inside = 1.0, float(min(near, y) >= 1)
            if near < r and y < r:
                rest = r + 0.5 - math.hypot(r - near - 0.5, r - y - 0.5)
                alpha, inside = max(0.0, min(1.0, rest)), max(0.0, min(1.0, rest - 1))
            color = columns[x]
            if edge:
                color = [round(e + (c - e) * inside) for c, e in zip(color, edge)]
            out += bytes((*color, round(alpha * 255)))
        return bytes(out)

    top = [line(y) for y in range(max(r, 1))]
    rows = top + [line(h // 2)] * (h - 2 * len(top)) + top[::-1]

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"".join(rows), 1)) + chunk(b"IEND", b""))


class Ui:
    """Maße, Schriften und gezeichnete Formen für ein Programmfenster."""

    def __init__(self, root, scale):
        self.root, self.scale = root, scale
        self._shapes = {}
        families = tkfont.families(root)
        self.icons = next((f for f in ("Segoe Fluent Icons", "Segoe MDL2 Assets") if f in families), None)

    def px(self, value):
        return round(value * self.scale)

    def font(self, size=13, strong=False):
        return "Segoe UI Semibold" if strong else "Segoe UI", -self.px(size)

    def measure(self, text, font):
        return tkfont.Font(self.root, font=font).measure(text)

    def shape(self, w, h, radius, fill, border=None):
        """Wie rounded_png, aber als tkinter-Bild und gemerkt. Maße in echten Pixeln."""
        key = w, h, radius, tuple(fill) if isinstance(fill, list) else fill, border
        if key not in self._shapes:
            self._shapes[key] = tk.PhotoImage(master=self.root, format="png",
                                              data=rounded_png(w, h, radius, fill, border))
        return self._shapes[key]


# ---------------------------------------------------------------- Bedienelemente
class Control(tk.Canvas):
    """Grundlage: merkt sich Maus und Fokus und zeichnet nur bei Änderungen neu.

    Unterklassen liefern `state`, `paint` und `activate`; `part` ist das Teilstück unter der Maus.
    """

    def __init__(self, parent, ui, w, h):
        super().__init__(parent, width=w, height=h, bg=parent["bg"], highlightthickness=0, bd=0, takefocus=1)
        self.ui, self.w, self.h = ui, w, h
        self.hover = self.pressed = None
        self.focused = False
        self._painted = None
        self.bind("<Motion>", lambda e: self._point(self.part(e.x, e.y)))
        self.bind("<Leave>", lambda e: self._point(None))
        self.bind("<Button-1>", self._press)
        self.bind("<ButtonRelease-1>", self._release)
        self.bind("<FocusIn>", lambda e: self._focus(True))
        self.bind("<FocusOut>", lambda e: self._focus(False))
        for key in ("<space>", "<Return>"):
            self.bind(key, lambda e: self.key())

    def part(self, x, y):
        return 0 if 0 <= x < self.w and 0 <= y < self.h else None

    def state(self):
        return None

    def enabled(self, _part=0):
        return True

    def key(self):
        if self.enabled():
            self.activate(0)

    def _point(self, part):
        self.hover = part
        self.refresh()

    def _focus(self, on):
        self.focused = on
        self.refresh()

    def _press(self, event):
        self.pressed = self.part(event.x, event.y)

    def _release(self, event):
        part, pressed, self.pressed = self.part(event.x, event.y), self.pressed, None
        if part is not None and part == pressed and self.enabled(part):
            self.activate(part)

    def refresh(self):
        now = self.state(), self.hover, self.focused
        if now != self._painted:
            self._painted = now
            self.delete("all")
            self.paint()

    def image(self, x, y, *shape):
        self.create_image(x, y, anchor="nw", image=self.ui.shape(*shape))


class Segments(Control):
    """Auswahl aus wenigen Möglichkeiten nebeneinander."""

    def __init__(self, parent, ui, width, options, get, choose, allowed=lambda value: True):
        super().__init__(parent, ui, width, ui.px(34))
        self.options, self.get, self.choose, self.allowed = list(options), get, choose, allowed
        self.pad = ui.px(3)
        self.bind("<Left>", lambda e: self._step(-1))
        self.bind("<Right>", lambda e: self._step(1))
        self.refresh()

    def _left(self, i):
        return self.pad + round(i * (self.w - 2 * self.pad) / len(self.options))

    def part(self, x, y):
        if super().part(x, y) is None:
            return None
        return max(0, min(len(self.options) - 1, (x - self.pad) * len(self.options) // (self.w - 2 * self.pad)))

    def state(self):
        return self.get(), tuple(self.allowed(v) for v, _ in self.options)

    def enabled(self, part=0):
        return self.allowed(self.options[part][0])

    def key(self):
        pass                                    # ausgewählt wird mit den Pfeiltasten

    def _step(self, by):
        values = [v for v, _ in self.options]
        i = values.index(self.get()) + by if self.get() in values else 0
        if 0 <= i < len(values) and self.enabled(i):
            self.activate(i)

    def activate(self, part):
        self.choose(self.options[part][0])
        self.refresh()

    def paint(self):
        px, chosen = self.ui.px, self.get()
        self.image(0, 0, self.w, self.h, px(8), CONTROL, FOCUS if self.focused else LINE)
        for i, (value, label) in enumerate(self.options):
            x, end, color = self._left(i), self._left(i + 1), SOFT
            if value == chosen:
                fill, color = ACCENT, ACCENT_TEXT
            elif not self.enabled(i):
                fill, color = None, OFF
            elif i == self.hover:
                fill, color = HOVER, TEXT
            else:
                fill = None
            if fill:
                self.image(x, self.pad, end - x, self.h - 2 * self.pad, px(6), fill)
            self.create_text((x + end) // 2, self.h // 2, text=label, fill=color,
                             font=self.ui.font(13, value == chosen))


class Switch(Control):
    """Schalter für an und aus."""

    def __init__(self, parent, ui, get, toggle, allowed=lambda: True):
        super().__init__(parent, ui, ui.px(42), ui.px(24))
        self.get, self.toggle, self.allowed = get, toggle, allowed
        self.refresh()

    def state(self):
        return self.get(), self.allowed()

    def enabled(self, _part=0):
        return self.allowed()

    def activate(self, _part):
        self.toggle()
        self.refresh()

    def paint(self):
        on, px = self.get(), self.ui.px
        track = (ACCENT if on else CONTROL) if self.enabled() else CARD
        border = FOCUS if self.focused else OFF if not on or not self.enabled() else ACCENT
        self.image(0, 0, self.w, self.h, self.h // 2, track, border)
        knob = self.h - 2 * px(5)
        self.image(self.w - px(5) - knob if on else px(5), px(5), knob, knob, knob // 2,
                   OFF if not self.enabled() else ACCENT_TEXT if on else SOFT)


class Button(Control):
    def __init__(self, parent, ui, text, command):
        self.text, self.command = text, command
        super().__init__(parent, ui, ui.measure(text, ui.font()) + ui.px(28), ui.px(32))
        self.refresh()

    def activate(self, _part):
        self.command()

    def paint(self):
        self.image(0, 0, self.w, self.h, self.ui.px(7), BUTTON if self.hover is None else BUTTON_HOVER,
                   FOCUS if self.focused else None)
        self.create_text(self.w // 2, self.h // 2, text=self.text, fill=TEXT, font=self.ui.font())


class Entry(Control):
    """Zeile mit Symbol und Text: im Menü ein Befehl, in der Seitenleiste ein Bereich."""

    def __init__(self, parent, ui, width, icon, text, command, chosen=lambda: False, allowed=lambda: True):
        super().__init__(parent, ui, width, ui.px(36))
        self.icon, self.text, self.command = icon, text, command
        self.chosen, self.allowed = chosen, allowed
        self.refresh()

    def state(self):
        return self.chosen(), self.allowed()

    def enabled(self, _part=0):
        return self.allowed()

    def activate(self, _part):
        self.command()

    def paint(self):
        px, chosen = self.ui.px, self.chosen()
        if self.enabled() and (chosen or self.focused or self.hover is not None):
            self.image(0, 0, self.w, self.h, px(7), HOVER, FOCUS if self.focused and chosen else None)
        if chosen:
            self.image(0, px(10), px(3), self.h - 2 * px(10), px(1), FOCUS)
        color = TEXT if self.enabled() else OFF
        if self.ui.icons:
            self.create_text(px(22), self.h // 2, text=self.icon, font=(self.ui.icons, -px(15)),
                             fill=FOCUS if chosen else SOFT if self.enabled() else OFF)
        self.create_text(px(42), self.h // 2, text=self.text, anchor="w", fill=color,
                         font=self.ui.font(13, chosen))


class Status(tk.Canvas):
    """Aktueller Ping: farbiger Punkt, Zahl und eine erklärende Zeile."""

    def __init__(self, parent, ui, width, content):
        super().__init__(parent, width=width, height=ui.px(52), bg=parent["bg"], highlightthickness=0, bd=0)
        px, self.ui, self.content = ui.px, ui, content
        self.create_text(px(16), px(16), text="●", font=("Segoe UI", -px(17)), tags="dot")
        self.create_text(px(30), px(17), anchor="w", fill=TEXT, tags="value")
        self.create_text(width - px(10), px(17), anchor="e", font=ui.font(12), fill=SOFT, tags="side")
        self.create_text(px(10), px(41), anchor="w", font=ui.font(12), fill=SOFT, tags="line")
        self._shown = None
        self.refresh()

    def refresh(self):
        shown = color, value, side, line = self.content()
        if shown == self._shown:
            return
        self._shown = shown
        self.itemconfigure("dot", fill=color)
        self.itemconfigure("value", text=value, font=self.ui.font(18 if len(value) <= 8 else 13, True))
        self.itemconfigure("side", text=side)
        self.itemconfigure("line", text=line)


class Note(tk.Canvas):
    """Eine Zeile Text, die sich nachzieht. content() liefert (Text, Farbe)."""

    def __init__(self, parent, ui, width, content):
        super().__init__(parent, width=width, height=ui.px(22), bg=parent["bg"], highlightthickness=0, bd=0)
        self.content = content
        self.create_text(ui.px(10), ui.px(11), anchor="w", font=ui.font(12), tags="text")
        self._shown = None
        self.refresh()

    def refresh(self):
        shown = text, color = self.content()
        if shown != self._shown:
            self._shown = shown
            self.itemconfigure("text", text=text, fill=color)


# ---------------------------------------------------------------- Menü
class Menu:
    """Kurzes Menü am Mauszeiger. Schließt sich bei Klick daneben, Fensterwechsel oder Esc."""

    def __init__(self, app, ui, x, y):
        self.app = app
        self.before = GetForegroundWindow()
        self.closed = False
        win = self.win = tk.Toplevel(app.root, bg=CARD)
        win.withdraw()
        win.title("Ping-Overlay Menü")
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        width, px = ui.px(MENU_WIDTH), ui.px
        body = tk.Frame(win, bg=CARD)
        body.pack(padx=px(8), pady=px(8))

        self.controls = [Status(body, ui, width, self._status)]
        if app.cfg.speed:
            self.controls.append(Note(body, ui, width, lambda: (app.speed_summary(), SOFT)))
        self.controls += [
            Segments(body, ui, width, SHOW_NAMES, lambda: app.cfg.show, self._show,
                     lambda v: v != "strip" or app.tray.ok),
            Entry(body, ui, width, "\ue890" if app.hidden else "\ued1a",
                  "Anzeige einblenden" if app.hidden else "Anzeige ausblenden",
                  lambda: self._run(lambda: app.set_hidden(not app.hidden)), allowed=lambda: app.tray.ok),
            Entry(body, ui, width, "\ue713", "Einstellungen …",
                  lambda: self._run(app.open_settings, give_back=False)),
            Entry(body, ui, width, "\ue7e8", "Beenden", lambda: self._run(app.quit)),
        ]
        for i, control in enumerate(self.controls):
            if i == len(self.controls) - 1:
                tk.Frame(body, bg=LINE, height=1).pack(fill="x", pady=px(6))
            control.pack(pady=(px(6), px(8)) if isinstance(control, Segments) else 0)

        win.bind("<Escape>", lambda e: self.close())
        win.bind("<Down>", lambda e: e.widget.tk_focusNext().focus_set())
        win.bind("<Up>", lambda e: e.widget.tk_focusPrev().focus_set())
        win.update_idletasks()
        w, h = win.winfo_reqwidth(), win.winfo_reqheight()
        monitors = app.monitors()
        if monitors:
            _left, _top, right, bottom = pc.nearest_monitor(x, y, 1, 1, monitors)
            x, y = x - w if x + w > right else x, y - h if y + h > bottom else y
        x, y = pc.fit_position(x, y, w, h, monitors)
        win.geometry(f"{w}x{h}+{x}+{y}")
        self.rect = x, y, x + w, y + h
        dwm(win, DWM_CORNER, 2)
        dwm(win, DWM_BORDER, LINE)
        win.deiconify()
        win.update_idletasks()
        SetForegroundWindow(top_hwnd(win))
        win.focus_force()
        self._down = self._buttons()
        self._had_focus = False
        self._watch()

    def _status(self):
        text, color = self.app.view
        stats = self.app.history.stats()
        line = "Noch keine Antwort" if stats is None else \
            f"Durchschnitt {stats[0]} ms, zwischen {stats[1]} und {stats[2]} ms"
        return color, text, pc.loss_text(self.app.history.loss()), line

    def _show(self, value):
        self.app.set_show(value)
        self.win.lift()                         # ein neu eingeblendetes Fenster läge sonst darüber

    def _run(self, command, give_back=True):
        self.close(give_back)
        command()

    @staticmethod
    def _buttons():
        """Linke, rechte, mittlere Maustaste: (gerade gedrückt, seit dem letzten Aufruf gedrückt)."""
        states = [GetAsyncKeyState(key) for key in (1, 2, 4)]
        return [(bool(s & 0x8000), bool(s & 1)) for s in states]

    def _watch(self):
        """Klicks daneben erkennen; auch auf das Overlay, das nie den Vordergrund bekommt."""
        if self.closed:
            return
        before, self._down = self._down, self._buttons()
        clicked = any((down and not was) or (since and not was)
                      for (was, _), (down, since) in zip(before, self._down))
        x, y = self.win.winfo_pointerxy()
        left, top, right, bottom = self.rect
        active = GetForegroundWindow() == top_hwnd(self.win)
        if (clicked and not (left <= x < right and top <= y < bottom)) or (self._had_focus and not active):
            self.close()
            return
        self._had_focus = self._had_focus or active
        self.app.root.after(30, self._watch)    # nicht am Menü selbst, das könnte bis dahin weg sein

    def refresh(self):
        for control in self.controls:
            control.refresh()

    def close(self, give_back=True):
        """give_back: das vorher benutzte Programm bekommt den Fokus zurück."""
        if self.closed:
            return
        self.closed = True
        self.app.menu = None
        # Nur, wenn ihn nicht schon ein angeklicktes Fenster hat
        if give_back and self.before and IsWindow(self.before) \
                and GetForegroundWindow() in (None, top_hwnd(self.win)):
            SetForegroundWindow(self.before)
            settings = self.app.settings
            # Sind die Einstellungen aktiv, holt sich schon der Klick aufs Overlay den Fokus
            if settings and self.before in (self.app.hwnd, top_hwnd(settings.win)):
                settings.win.focus_force()
        self.win.withdraw()
        self.app.root.after_idle(self.win.destroy)   # nicht mitten im Klick auf ein Element daraus


# ---------------------------------------------------------------- Einstellungsfenster
class SettingsWindow:
    def __init__(self, app, ui):
        self.app, self.ui = app, ui
        self.controls, self.texts = [], []      # alles, was sich nachziehen muss
        self.error = False
        px = ui.px
        self.room = px(CARD_WIDTH) - 2 * px(INSET)      # nutzbare Breite in einer Karte
        win = self.win = tk.Toplevel(app.root, bg=PAGE)
        win.withdraw()
        win.title("Ping-Overlay – Einstellungen")
        win.resizable(False, False)
        self.icon = ui.shape(32, 32, 16, "#3ddc84")
        win.iconphoto(False, self.icon)
        win.protocol("WM_DELETE_WINDOW", self.close)
        win.bind("<Escape>", lambda e: self.close())

        side = tk.Frame(win, bg=SIDE, padx=px(10), pady=px(14))
        side.pack(side="left", fill="y")
        tk.Frame(win, bg=LINE, width=1).pack(side="left", fill="y")
        self.body = tk.Frame(win, bg=PAGE, padx=px(24), pady=px(18))
        self.body.pack(side="left", fill="both", expand=True)
        self.body.grid_rowconfigure(0, weight=1)

        self.pages, self.page = {}, None
        for name, icon, build in (("Anzeige", "\ue7b3", self._page_view),
                                  ("Messung", "\uec4a", self._page_ping),
                                  ("Fenster", "\ue737", self._page_window),
                                  ("Streifen", "\ue90d", self._page_strip),
                                  ("Tempo", "\ue896", self._page_speed),
                                  ("Programm", "\ue713", self._page_app)):
            page = self.pages[name] = tk.Frame(self.body, bg=PAGE)
            tk.Label(page, text=name, bg=PAGE, fg=TEXT, font=ui.font(22, True), bd=0, padx=0, pady=0).pack(anchor="w")
            build(page)
            item = Entry(side, ui, px(SIDE_WIDTH), icon, name, lambda n=name: self.open_page(n),
                         chosen=lambda n=name: self.page == n)
            item.pack(pady=(0, px(2)))
            self.controls.append(item)
        self.status = Status(side, ui, px(SIDE_WIDTH), self._status)
        self.status.pack(side="bottom")
        self.controls.append(self.status)

        # Höhe nach dem längsten Bereich, damit das Fenster beim Wechseln gleich groß bleibt
        height = 0
        for name in self.pages:
            self.open_page(name)
            win.update_idletasks()
            height = max(height, win.winfo_reqheight())
        self.open_page("Anzeige")
        win.update_idletasks()
        w = win.winfo_reqwidth()
        x, y = win.winfo_pointerxy()
        monitors = app.monitors()
        if monitors:
            left, top, right, bottom = pc.nearest_monitor(x, y, 1, 1, monitors)
            x, y = (left + right - w) // 2, (top + bottom - height) * 2 // 5
        win.geometry(f"{w}x{height}+{x}+{y}")
        dwm(win, DWM_DARK, 1)
        dwm(win, DWM_CAPTION, SIDE)
        self.show()

    def show(self):
        self.win.deiconify()
        self.win.lift()
        self.win.update_idletasks()
        SetForegroundWindow(top_hwnd(self.win))
        self.win.focus_force()

    def close(self):
        self.app.settings = None
        self.win.destroy()

    def open_page(self, name):
        if self.page:
            self.pages[self.page].grid_remove()
        self.page = name
        self.pages[name].grid(row=0, column=0, sticky="nw")
        self.refresh()

    def refresh(self):
        for control in self.controls:
            control.refresh()
        for label, content in self.texts:
            text, color = content()
            if (label["text"], str(label["fg"])) != (text, color):
                label.configure(text=text, fg=color)

    def _status(self):
        text, color = self.app.view
        return color, text, "", f"Ziel: {self.app.cfg.target}"

    def _speed_note(self):
        app, cfg = self.app, self.app.cfg
        if not cfg.speed:
            return "Aus. Die Anzeige richtet sich nur nach dem Ping.", SOFT
        used = app.tester.used / 1e6
        used = f"{used:.1f}".replace(".", ",") if used < 10 else str(round(used))
        return f"{app.speed_summary()}. Seit dem Start verbraucht: {used} MB.", SOFT

    # ---- Bausteine
    def _label(self, parent, content, width, size=12):
        """content: fester Text oder Funktion, die (Text, Farbe) liefert."""
        label = tk.Label(parent, bg=parent["bg"], fg=SOFT, font=self.ui.font(size), justify="left",
                         anchor="w", wraplength=width, bd=0, padx=0, pady=0)
        if callable(content):
            self.texts.append((label, content))
            label.configure(text=content()[0])
        else:
            label.configure(text=content)
        return label

    def _intro(self, page, content):
        self._label(page, content, self.ui.px(CARD_WIDTH), 13).pack(anchor="w", pady=(self.ui.px(2), self.ui.px(14)))

    def _card(self, page, title, text, aside=None):
        """Karte mit Überschrift und Erklärung. aside(Karte) liefert ein Element für die rechte Seite."""
        px, room = self.ui.px, self.room
        card = tk.Frame(page, bg=CARD)
        card.pack(anchor="w", pady=(0, px(10)))
        back = tk.Label(card, bg=PAGE, bd=0)
        back.place(x=0, y=0)
        card.bind("<Configure>", lambda e: back.configure(
            image=self.ui.shape(e.width, e.height, px(10), CARD, LINE)))
        inner = tk.Frame(card, bg=CARD)
        inner.pack(padx=px(INSET), pady=px(14))
        tk.Frame(inner, bg=CARD, width=room, height=0).pack()       # hält alle Karten gleich breit
        head = tk.Frame(inner, bg=CARD)
        head.pack(fill="x")
        if aside:
            control = aside(head)
            control.pack(side="right", padx=(px(16), 0))
            self.controls.append(control)
            room -= control.w + px(16)
        tk.Label(head, text=title, bg=CARD, fg=TEXT, font=self.ui.font(14, True), bd=0, padx=0,
                 pady=0).pack(anchor="w")
        note = self._label(head, text, room)
        note.pack(anchor="w", pady=(px(2), 0))
        return inner

    def _choice(self, page, title, text, options, get, choose, allowed=lambda value: True):
        inner = self._card(page, title, text)

        def chosen(value):
            choose(value)
            self.refresh()

        control = Segments(inner, self.ui, self.room, options, get, chosen, allowed)
        control.pack(pady=(self.ui.px(10), 0))
        self.controls.append(control)
        return inner

    def _shown_note(self, part, text):
        """Hinweis, wenn man gerade etwas einstellt, das nicht zu sehen ist."""
        if self.app.hidden:
            return "Gerade ausgeblendet. Im Menü mit „Anzeige einblenden“ zurückholen.", WARN
        if part and self.app.cfg.show not in (part, "both"):
            return "Gerade ausgeschaltet. Einschalten kannst du das unter „Anzeige“.", WARN
        return text, SOFT

    # ---- Bereiche
    def _page_view(self, page):
        app, cfg, px = self.app, self.app.cfg, self.ui.px
        self._intro(page, lambda: self._shown_note(None, "Was du siehst und wie es sich verhält."))
        self._choice(page, "Was soll zu sehen sein?",
                     "Das Fenster zeigt Zahl und Verlauf, der Streifen nur die Farbe am Bildschirmrand.",
                     SHOW_NAMES, lambda: cfg.show, app.set_show, lambda v: v != "strip" or app.tray.ok)
        self._choice(page, "Wie ruhig soll die Anzeige sein?",
                     "Zahl und Farbe zeigen den mittleren Wert dieser Zeitspanne. Länger ist ruhiger.",
                     [(s, f"{s} Sekunden") for s in pc.SMOOTH], lambda: cfg.smooth, app.set_smooth)
        inner = self._choice(
            page, "Ab wann wechselt die Farbe?",
            lambda: ("Richtet sich danach, was auf deiner Leitung gerade normal ist." if cfg.adaptive
                     else "Die Grenzen bleiben immer gleich.", SOFT),
            ((True, "Automatisch"), (False, "Fest")), lambda: cfg.adaptive, app.set_adaptive)
        scale = ColorScale(inner, self.ui, self.room, lambda: app.green)
        scale.pack(pady=(px(14), 0))
        self.controls.append(scale)

    def _page_ping(self, page):
        app, cfg, px = self.app, self.app.cfg, self.ui.px
        self._intro(page, "Wohin und wie oft gemessen wird.")
        presets = dict(PRESETS)

        def choose(value):
            if value != CUSTOM:
                app.set_target(value)
            elif cfg.custom and cfg.custom not in presets:
                app.set_target(cfg.custom)
            else:
                self.entry.focus_set()

        self._choice(page, "Wohin soll gemessen werden?",
                     "Cloudflare (1.1.1.1) und Google (8.8.8.8) sind fast immer erreichbar.",
                     (*PRESETS, (CUSTOM, "Eigene Adresse")),
                     lambda: cfg.target if cfg.target in presets else CUSTOM, choose)

        inner = self._card(page, "Eigene Adresse", lambda: (
            ("Das ist keine gültige Adresse.", BAD) if self.error
            else ("IP-Adresse oder Name, zum Beispiel 192.0.2.10 oder example.org.", SOFT)))
        row = tk.Frame(inner, bg=CARD)
        row.pack(fill="x", pady=(px(10), 0))
        button = Button(row, self.ui, "Übernehmen", self._accept)
        button.pack(side="right")
        self.controls.append(button)
        w, h = self.room - button.w - px(8), px(32)
        field = tk.Canvas(row, width=w, height=h, bg=CARD, highlightthickness=0, bd=0)
        field.pack(side="left")
        frame = field.create_image(0, 0, anchor="nw", image=self.ui.shape(w, h, px(7), CONTROL, LINE))
        self.entry = tk.Entry(field, bg=CONTROL, fg=TEXT, insertbackground=TEXT, selectbackground=ACCENT,
                              selectforeground=ACCENT_TEXT, relief="flat", bd=0, highlightthickness=0,
                              font=self.ui.font())
        self.entry.insert(0, cfg.custom)
        field.create_window(px(11), h // 2, anchor="w", width=w - 2 * px(11), window=self.entry)
        for event, color in (("<FocusIn>", FOCUS), ("<FocusOut>", LINE)):
            self.entry.bind(event, lambda e, c=color: field.itemconfigure(
                frame, image=self.ui.shape(w, h, px(7), CONTROL, c)))
        self.entry.bind("<Return>", lambda e: self._accept())
        self.entry.bind("<Key>", lambda e: self._clear_error())

        self._choice(page, "Wie oft soll gemessen werden?",
                     "Seltener spart etwas Datenvolumen, ein Funkloch fällt dann aber später auf.",
                     [(s, "Jede Sekunde" if s == 1 else f"Alle {s} Sekunden") for s in pc.INTERVALS],
                     lambda: cfg.interval, app.set_interval)

    def _clear_error(self):
        if self.error:
            self.error = False
            self.refresh()

    def _accept(self):
        target = pc.clean_target(self.entry.get())
        self.error = target is None
        if target:
            self.app.cfg.custom = target
            self.app.set_target(target)
            self.win.focus_set()
        self.refresh()

    def _page_window(self, page):
        app, cfg = self.app, self.app.cfg
        self._intro(page, lambda: self._shown_note("overlay", "Das kleine Fenster mit Zahl, Verlauf und Verlust."))
        self._choice(page, "Größe",
                     lambda: (f"Zurzeit {round(cfg.size)} %. Du kannst das Fenster auch am Rand größer ziehen.", SOFT),
                     [(v, f"{v} %") for v in pc.SIZES], lambda: round(cfg.size), app.set_size)
        self._choice(page, "Deckkraft", "Je kleiner der Wert, desto mehr scheint der Hintergrund durch.",
                     [(v, f"{v} %") for v in sorted(pc.OPACITIES)], lambda: cfg.opacity, app.set_opacity)
        self._card(page, "Klicks durchlassen",
                   "Klicks landen im Programm darunter. Verschieben geht dann nicht mehr, "
                   "und das Menü öffnest du über den Punkt neben der Uhr.",
                   lambda head: Switch(head, self.ui, lambda: cfg.click_through and app.tray.ok,
                                       app.toggle_click_through, lambda: app.tray.ok))
        self._card(page, "Platz auf dem Bildschirm", "Schiebt das Fenster zurück nach oben rechts.",
                   lambda head: Button(head, self.ui, "Zurücksetzen", app.reset_position))

    def _page_strip(self, page):
        app, cfg = self.app, self.app.cfg
        self._intro(page, lambda: self._shown_note("strip", "Der farbige Streifen am Bildschirmrand. Klicks gehen immer durch."))
        for title, text, name, options in (
                ("An welchem Rand?", "Der Streifen erscheint auf dem Hauptbildschirm. Rahmen heißt links, oben und rechts.", "strip_side", SIDE_NAMES),
                ("Breite", "Schmal bleibt unauffällig, breit fällt eher ins Auge.", "strip_width", [(v, f"{v} px") for v in pc.STRIP_WIDTHS]),
                ("Deckkraft", "Je kleiner der Wert, desto unauffälliger ist der Streifen.", "strip_opacity",
                 [(v, f"{v} %") for v in sorted(pc.STRIP_OPACITIES)])):
            self._choice(page, title, text, options, lambda n=name: getattr(cfg, n),
                         lambda v, n=name: app.set_strip(n, v))

    def _page_speed(self, page):
        app, cfg = self.app, self.app.cfg
        self._intro(page, "Wie schnell Daten kommen und gehen, und ob Webseiten laden.")
        self._card(page, "Speedtest",
                   "Lädt und sendet regelmäßig ein kleines Stück Daten. Die Farbe richtet sich dann auch "
                   "nach dem Tempo: Grün ab 5 Mbit/s beim Laden und 2,5 beim Senden.",
                   lambda head: Switch(head, self.ui, lambda: cfg.speed, lambda: app.set_speed(not cfg.speed)))
        self._choice(page, "Wie oft?",
                     lambda: (f"Höchstens etwa {pc.SPEED_MB_PER_HOUR[cfg.speed_minutes]} MB pro Stunde. "
                              "Bei viel eigenem Verkehr und im Funkloch wird nicht gemessen.", SOFT),
                     [(m, "Jede Minute" if m == 1 else f"Alle {m} Minuten") for m in pc.SPEED_MINUTES],
                     lambda: cfg.speed_minutes, app.set_speed_minutes, lambda v: cfg.speed)
        self._card(page, "Letzte Messung", self._speed_note)
        self._card(page, "Webseiten-Test",
                   "Fragt alle 30 Sekunden mit wenigen Bytes, ob Webseiten laden. Erkennt auch WLAN-Anmeldeseiten, "
                   "zum Beispiel im Zug.",
                   lambda head: Switch(head, self.ui, lambda: cfg.web, lambda: app.set_web(not cfg.web)))

    def _page_app(self, page):
        app = self.app
        self._intro(page, "Start und Version.")
        self._card(page, "Mit Windows starten", "Die Anzeige erscheint nach der Anmeldung von selbst.",
                   lambda head: Switch(head, self.ui, app.autostart_enabled, app.toggle_autostart))
        self._card(page, f"Version {pc.VERSION}", "Ping-Overlay, freie Software unter der MIT-Lizenz.")


class ColorScale(tk.Canvas):
    """Farbverlauf mit den gerade gültigen Grenzen."""

    def __init__(self, parent, ui, width, green):
        super().__init__(parent, width=width, height=ui.px(28), bg=parent["bg"], highlightthickness=0, bd=0)
        self.green, self._shown = green, None
        # Das Verhältnis der Grenzen ist fest, darum bleibt das Bild gleich und nur die Zahlen ändern sich.
        first, last = math.log(pc.GREEN_MAX / 2), math.log(pc.GRADIENT[-1][0] * 1.35)
        columns = [pc.gradient(math.exp(first + (last - first) * x / width)) for x in range(width)]
        self.create_image(0, 0, anchor="nw", image=ui.shape(width, ui.px(8), ui.px(4), columns))
        self.marks = []
        for ms, _color in pc.GRADIENT:
            x = round(width * (math.log(ms) - first) / (last - first))
            self.marks.append((ms, self.create_text(x, ui.px(20), font=ui.font(12), fill=SOFT)))
        self.refresh()

    def refresh(self):
        green = self.green()
        if green != self._shown:
            self._shown = green
            for ms, item in self.marks:
                self.itemconfigure(item, text=f"{round(ms * green / pc.GREEN_MAX)} ms")
