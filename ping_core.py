"""Kern des Ping-Overlays: Ping, Statistik, Einstellungen. Ohne GUI."""
import ctypes
import json
import math
import os
import queue
import re
import socket
import threading
import time
from collections import deque
from ctypes import wintypes
from dataclasses import asdict, dataclass

TIMEOUT_MS = 3000        # im Zug kommen auch sehr späte Antworten vor
WINDOW = 30              # so viele Messungen zählen für Verlust und Balken
DEFAULT_TARGET = "1.1.1.1"
INTERVALS = (1, 2, 5)
OPACITIES = (100, 85, 70, 55)
SIZES = (75, 100, 125, 150, 200)      # Schnellwahl der Größe im Menü, in Prozent
SHOW = ("overlay", "strip", "both")   # was angezeigt wird
STRIP_SIDES = ("right", "left", "top")
STRIP_WIDTHS = (3, 6, 10, 16)         # echte Bildschirmpixel
STRIP_OPACITIES = (100, 70, 40, 20)
SIZE_MIN, SIZE_MAX = 60, 400          # Grenzen beim stufenlosen Ziehen

# Status einer Messung
OK, NO_REPLY, NO_NET, NO_NAME = "ok", "timeout", "nonet", "noname"
STATUS_TEXT = {NO_REPLY: "keine Antwort", NO_NET: "kein Netz", NO_NAME: "Name unbekannt"}


# ---------------------------------------------------------------- Ping (ICMP)
class _IpOptions(ctypes.Structure):
    _fields_ = [("Ttl", ctypes.c_ubyte), ("Tos", ctypes.c_ubyte), ("Flags", ctypes.c_ubyte),
                ("OptionsSize", ctypes.c_ubyte), ("OptionsData", ctypes.c_void_p)]


class _EchoReply(ctypes.Structure):
    _fields_ = [("Address", wintypes.ULONG), ("Status", wintypes.ULONG),
                ("RoundTripTime", wintypes.ULONG), ("DataSize", wintypes.USHORT),
                ("Reserved", wintypes.USHORT), ("Data", ctypes.c_void_p), ("Options", _IpOptions)]


_ip = ctypes.WinDLL("iphlpapi", use_last_error=True)
_ip.IcmpCreateFile.argtypes = []
_ip.IcmpCreateFile.restype = wintypes.HANDLE
_ip.IcmpCloseHandle.argtypes = [wintypes.HANDLE]
_ip.IcmpCloseHandle.restype = wintypes.BOOL
_ip.IcmpSendEcho.argtypes = [wintypes.HANDLE, wintypes.ULONG, ctypes.c_void_p, wintypes.WORD,
                             ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD]
_ip.IcmpSendEcho.restype = wintypes.DWORD

_INVALID_HANDLE = ctypes.c_void_p(-1).value
# Netz/Host/Port nicht erreichbar, keine passende Schnittstelle, keine Route
_NO_NET_CODES = {11002, 11003, 11018, 1231, 1232, 1214, 10051, 10065}


def icmp_ping(ip, timeout_ms=TIMEOUT_MS):
    """Ein Ping an eine IPv4-Adresse. Liefert (status, ms oder None)."""
    addr = int.from_bytes(socket.inet_aton(ip), "little")
    handle = _ip.IcmpCreateFile()
    if handle is None or handle == _INVALID_HANDLE:
        return NO_NET, None
    try:
        data = b"ping-overlay-32-bytes-payload..."
        size = ctypes.sizeof(_EchoReply) + len(data) + 64
        buf = ctypes.create_string_buffer(size)
        count = _ip.IcmpSendEcho(handle, addr, data, len(data), None, buf, size, timeout_ms)
        if count:
            reply = _EchoReply.from_buffer(buf)
            code = reply.Status
            if code == 0:
                return OK, int(reply.RoundTripTime)
        else:
            code = ctypes.get_last_error()
        return (NO_NET if code in _NO_NET_CODES else NO_REPLY), None
    finally:
        _ip.IcmpCloseHandle(handle)


# ---------------------------------------------------------------- Ziel prüfen
_IPV4 = re.compile(r"(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})")
_LABEL = re.compile(r"(?!-)[A-Za-z0-9-]{1,63}(?<!-)")


def is_ipv4(text):
    m = _IPV4.fullmatch(text)
    return bool(m) and all(int(p) <= 255 for p in m.groups())


def clean_target(text):
    """Eingabe prüfen: IPv4 oder Hostname zurückgeben, sonst None."""
    text = str(text).strip().rstrip(".")
    if is_ipv4(text):
        return text
    if not text or len(text) > 253 or re.fullmatch(r"[\d.]+", text):
        return None
    return text.lower() if all(_LABEL.fullmatch(p) for p in text.split(".")) else None


# ---------------------------------------------------------------- Statistik
@dataclass
class Sample:
    status: str
    ms: int | None
    t: float          # time.monotonic() beim Eintreffen


class History:
    """Die letzten WINDOW Messungen."""

    def __init__(self, size=WINDOW):
        self.samples = deque(maxlen=size)

    def add(self, sample, max_gap):
        """Nach einer langen Lücke (Standby) beginnt der Verlauf neu."""
        if self.samples and sample.t - self.samples[-1].t > max_gap:
            self.samples.clear()
        self.samples.append(sample)

    def clear(self):
        self.samples.clear()

    @property
    def last(self):
        return self.samples[-1] if self.samples else None

    def loss(self):
        if not self.samples:
            return 0.0
        return 100.0 * sum(s.ms is None for s in self.samples) / len(self.samples)

    def stats(self):
        """(Durchschnitt, Min, Max) in ms oder None, wenn keine Antwort dabei ist."""
        values = [s.ms for s in self.samples if s.ms is not None]
        if not values:
            return None
        return round(sum(values) / len(values)), min(values), max(values)


def level(ms):
    """Farbstufe eines Werts."""
    if ms is None or ms >= 500:
        return "bad"
    if ms >= 200:
        return "slow"
    return "mid" if ms >= 80 else "good"


def calm_level(values):
    """Beruhigte Farbstufe für den Streifen: mittlerer Wert der letzten 3 Pings.

    values: ms oder None (verloren). Ergebnis zusätzlich "idle" (noch nichts) und "dead" (Funkloch).
    """
    recent = sorted(math.inf if v is None else v for v in values[-3:])
    if not recent:
        return "idle"
    middle = recent[len(recent) // 2]
    return "dead" if middle == math.inf else level(middle)


def loss_text(percent):
    """Aufgerundet anzeigen, damit ein einzelner Verlust nie als 0 % erscheint."""
    shown = 0 if percent <= 0 else max(1, round(percent))
    return f"Verlust {shown} %"


# ---------------------------------------------------------------- Mess-Thread
class Pinger(threading.Thread):
    """Pingt im Hintergrund; Ergebnisse liegen als (generation, Sample) in `results`."""

    def __init__(self, target, interval, ping=icmp_ping):
        super().__init__(daemon=True, name="Pinger")
        self.results = queue.Queue()
        self.generation = 0
        self.pending_since = None
        self._ping = ping
        self._target = target
        self._interval = interval
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._stop_flag = False

    def configure(self, target=None, interval=None):
        with self._lock:
            if target is not None and target != self._target:
                self._target = target
                self.generation += 1
            if interval is not None:
                self._interval = interval
        self._wake.set()

    def stop(self):
        self._stop_flag = True
        self._wake.set()

    def run(self):
        ip, ip_gen = None, -1
        while not self._stop_flag:
            self._wake.clear()
            with self._lock:
                target, interval, gen = self._target, self._interval, self.generation
            start = time.monotonic()
            if gen != ip_gen or ip is None:
                ip, ip_gen = self._resolve(target), gen
            if ip is None:
                status, ms = NO_NAME, None
            else:
                self.pending_since = time.monotonic()
                try:
                    status, ms = self._ping(ip)
                except OSError:
                    status, ms = NO_NET, None
                self.pending_since = None
                if ms is None and not is_ipv4(target):
                    ip = None      # Hostname beim nächsten Mal neu auflösen
            now = time.monotonic()
            # Lief während des Pings ein Standby, ist das Ergebnis wertlos.
            if now - start < TIMEOUT_MS / 1000 + 12:
                self.results.put((gen, Sample(status, ms, now)))
            self._wake.wait(max(0.05, interval - (now - start)))

    @staticmethod
    def _resolve(target):
        if is_ipv4(target):
            return target
        try:
            return socket.gethostbyname(target)
        except (OSError, UnicodeError):
            return None


# ---------------------------------------------------------------- Einstellungen
def data_dir():
    return os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "PingOverlay")


@dataclass
class Settings:
    target: str = DEFAULT_TARGET
    custom: str = ""             # zuletzt eingegebene eigene Adresse
    interval: int = 1
    opacity: int = 85
    size: float = 100            # Prozent, stufenlos
    click_through: bool = False
    show: str = "overlay"
    strip_side: str = "right"
    strip_width: int = 6
    strip_opacity: int = 70
    x: int | None = None         # None = Standardposition oben rechts
    y: int | None = None

    @staticmethod
    def path():
        return os.path.join(data_dir(), "settings.json")

    @classmethod
    def load(cls):
        path = cls.path()
        try:
            with open(path, encoding="utf-8") as f:
                raw = json.load(f)
            if not isinstance(raw, dict):
                raise ValueError("kein JSON-Objekt")
        except FileNotFoundError:
            return cls()
        except ValueError:
            try:
                os.replace(path, f"{path}.bak-{time.strftime('%Y%m%d-%H%M%S')}")
            except OSError:
                pass
            return cls()
        except OSError:
            return cls()
        return cls._from_dict(raw)

    @classmethod
    def _from_dict(cls, raw):
        s = cls()
        s.target = clean_target(raw.get("target", "")) or DEFAULT_TARGET
        s.custom = clean_target(raw.get("custom", "")) or ""
        if raw.get("interval") in INTERVALS:
            s.interval = int(raw["interval"])
        if raw.get("opacity") in OPACITIES:
            s.opacity = int(raw["opacity"])
        size = raw.get("size")
        if type(size) in (int, float) and SIZE_MIN <= size <= SIZE_MAX:
            s.size = size
        for name, allowed in (("show", SHOW), ("strip_side", STRIP_SIDES),
                              ("strip_width", STRIP_WIDTHS), ("strip_opacity", STRIP_OPACITIES)):
            if raw.get(name) in allowed:
                setattr(s, name, raw[name])
        s.click_through = raw.get("click_through") is True
        x, y = raw.get("x"), raw.get("y")
        if type(x) is int and type(y) is int:
            s.x, s.y = x, y
        return s

    def save(self):
        path = self.path()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(asdict(self), f, indent=2, ensure_ascii=False)
        os.replace(tmp, path)


# ---------------------------------------------------------------- Größe und Position
def edge_at(x, y, w, h, margin):
    """Rand unter dem Mauszeiger: "" (innen) oder "n", "s", "e", "w", "ne", "nw", "se", "sw"."""
    if not (0 <= x < w and 0 <= y < h):
        return ""
    near = {"n": y, "s": h - 1 - y, "w": x, "e": w - 1 - x}
    if min(near.values()) >= margin:
        return ""
    corner = min(margin * 2.5, h / 3)       # an den Ecken großzügiger, sonst trifft man sie kaum
    vertical = min("ns", key=near.get)
    horizontal = min("we", key=near.get)
    return ((vertical if near[vertical] < corner else "")
            + (horizontal if near[horizontal] < corner else ""))


def drag_size(edge, w, h, dx, dy, base_w, base_h):
    """Neue Größe in Prozent, wenn der Rand um dx/dy gezogen wird.

    w, h: Maße beim Anfassen; base_w, base_h: Maße bei 100 %. Das Seitenverhältnis bleibt.
    """
    factors = []
    if "e" in edge or "w" in edge:
        factors.append((w + (dx if "e" in edge else -dx)) / base_w)
    if "n" in edge or "s" in edge:
        factors.append((h + (dy if "s" in edge else -dy)) / base_h)
    return round(max(SIZE_MIN, min(SIZE_MAX, max(factors) * 100)), 1)


def strip_rect(side, width, area):
    """(x, y, Breite, Höhe) des Streifens am Rand der Arbeitsfläche (links, oben, rechts, unten)."""
    left, top, right, bottom = area
    if side == "top":
        return left, top, right - left, width
    return (left if side == "left" else right - width), top, width, bottom - top


def nearest_monitor(x, y, w, h, monitors):
    """Monitor (links, oben, rechts, unten), der der Fenstermitte am nächsten ist."""
    cx, cy = x + w / 2, y + h / 2

    def distance(m):
        dx = max(m[0] - cx, 0, cx - m[2])
        dy = max(m[1] - cy, 0, cy - m[3])
        return dx * dx + dy * dy

    return min(monitors, key=distance)


def fit_position(x, y, w, h, monitors):
    """Fenster vollständig in den nächstgelegenen Monitor schieben."""
    if not monitors:
        return x, y
    left, top, right, bottom = nearest_monitor(x, y, w, h, monitors)
    return max(left, min(x, right - w)), max(top, min(y, bottom - h))


def resize_position(x, y, old, new, monitors):
    """Neue Position beim Ändern der Größe: die Ecke, die dem Bildschirmrand näher ist, bleibt stehen."""
    if not monitors:
        return x, y
    (w, h), (w2, h2) = old, new
    left, top, right, bottom = nearest_monitor(x, y, w, h, monitors)
    if x + w / 2 > (left + right) / 2:
        x += w - w2
    if y + h / 2 > (top + bottom) / 2:
        y += h - h2
    return fit_position(x, y, w2, h2, monitors)
