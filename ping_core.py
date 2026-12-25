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

VERSION = "1.0.9"
TIMEOUT_MS = 3000        # im Zug kommen auch sehr späte Antworten vor
WINDOW = 30              # so viele Messungen zählen für Verlust und Balken
DEFAULT_TARGET = "1.1.1.1"
INTERVALS = (1, 2, 5)
SMOOTH = (5, 15, 30, 60)      # über so viele Sekunden werden Zahl und Farbe beruhigt
OPACITIES = (100, 85, 70, 55)
SIZES = (75, 100, 125, 150, 200)      # Schnellwahl der Größe im Menü, in Prozent
SHOW = ("overlay", "strip", "both")   # was angezeigt wird
STRIP_SIDES = ("right", "left", "top", "frame")   # frame: links, oben und rechts
STRIP_WIDTHS = (1, 2, 3, 6, 10, 16)         # echte Bildschirmpixel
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
    """Die letzten Messungen; Verlust, Balken und Statistik nutzen davon die letzten WINDOW."""

    def __init__(self, size=max(SMOOTH)):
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

    @property
    def recent(self):
        return list(self.samples)[-WINDOW:]

    def loss(self):
        recent = self.recent
        if not recent:
            return 0.0
        return 100.0 * sum(s.ms is None for s in recent) / len(recent)

    def stats(self):
        """(Durchschnitt, Min, Max) in ms oder None, wenn keine Antwort dabei ist."""
        values = [s.ms for s in self.recent if s.ms is not None]
        if not values:
            return None
        return round(sum(values) / len(values)), min(values), max(values)

    def calm(self, seconds, waiting=False):
        """Beruhigter Zustand über die letzten `seconds`: (Zustand, ms für die Zahl, ms für die Farbe).

        Zustand: "idle" (noch nichts), "dead" (Funkloch) oder "ok". waiting: Der laufende Ping ist
        überfällig und zählt schon als verloren.
        """
        samples = list(self.samples)
        values = [s.ms for s in samples] + ([None] if waiting else [])
        if not values:
            return "idle", None, None
        # Funkloch: zwei verlorene in Folge. Erst die zweite Antwort danach beendet es.
        if all(v is None for v in values) or values[-2:] == [None, None] \
                or (values[-3:-1] == [None, None] and values[-1] is not None):
            return "dead", None, None
        # Zeitraum, mindestens 3 Messungen, aber nichts von vor dem letzten Funkloch
        first = next((i for i, s in enumerate(samples) if s.t >= samples[-1].t - seconds), 0)
        first = max(0, min(first, len(values) - 3))
        for i in range(len(values) - 1, first, -1):
            if values[i] is None and values[i - 1] is None:
                first = i + 1
                break
        part = values[first:]
        answered = sorted(v for v in part if v is not None)
        # Median: einzelne Ausreißer zählen nicht. Für die Farbe gilt ein verlorener Ping als sehr langsam.
        ranked = sorted(TIMEOUT_MS if v is None else v for v in part)
        return "ok", answered[len(answered) // 2], ranked[len(ranked) // 2]


def level(ms, green=150):
    """Farbstufe eines Werts für Tray-Symbol und rote Zahl, Grenzen etwa mittig in GRADIENT."""
    if ms is not None:
        ms *= GREEN_MAX / green
    if ms is None or ms >= 650:
        return "bad"
    if ms >= 375:
        return "slow"
    return "mid" if ms >= 200 else "good"


GRADIENT = ((150, (0x3d, 0xdc, 0x84)), (280, (0xf5, 0xd5, 0x47)),
            (500, (0xff, 0x9f, 0x43)), (800, (0xff, 0x4d, 0x4f)))      # ms, Farbe


GREEN_MAX = GRADIENT[0][0]    # feste Skala; lockerer wird es auch dynamisch nie
GREEN_MIN = 60                # strenger wird es auch bei sehr guter Leitung nicht


def gradient(ms, green=GREEN_MAX):
    """Stufenlose Ampelfarbe (r, g, b), zwischen den Stützstellen logarithmisch gemischt.

    green: bis zu wie viel ms es ganz grün bleibt; alle anderen Grenzen wandern im selben Verhältnis mit.
    """
    ms *= GREEN_MAX / green
    if ms <= GRADIENT[0][0]:
        return GRADIENT[0][1]
    for (a, low), (b, high) in zip(GRADIENT, GRADIENT[1:]):
        if ms < b:
            part = math.log(ms / a) / math.log(b / a)
            return tuple(round(x + (y - x) * part) for x, y in zip(low, high))
    return GRADIENT[-1][1]


class AdaptiveScale:
    """Lernt, was auf dieser Leitung gerade normal ist, und verschiebt danach die Farbgrenzen.

    Normal ist der Wert, unter dem 4 von 5 Pings der letzten 5 Minuten liegen. Grün reicht bis zum
    1,5-Fachen davon, begrenzt auf GREEN_MIN bis GREEN_MAX. Verlorene Pings zählen nicht mit.
    """
    LEARN = 300               # Sekunden
    WARMUP = 60               # vorher gilt die feste Skala
    TAU = 10                  # so träge wandern die Grenzen (Sekunden)

    def __init__(self):
        self.reset()

    def reset(self):
        self._values = deque()
        self._last = None
        self._goal = self._green = float(GREEN_MAX)

    @property
    def green(self):
        return round(self._green)

    def add(self, sample, max_gap):
        """Messung aufnehmen; nach einer langen Lücke (Standby) wird neu gelernt."""
        if self._last is not None and sample.t - self._last > max_gap:
            self.reset()
        self._last = sample.t
        if sample.ms is not None:
            self._values.append((sample.t, sample.ms))
        while self._values and self._values[0][0] < sample.t - self.LEARN:
            self._values.popleft()
        if len(self._values) < 10 or self._values[-1][0] - self._values[0][0] < self.WARMUP:
            self._goal = float(GREEN_MAX)
            return
        ranked = sorted(ms for _, ms in self._values)
        self._goal = max(GREEN_MIN, min(GREEN_MAX, 1.5 * ranked[int(len(ranked) * 0.8)]))

    def step(self, dt):
        """Grenzen ein Stück Richtung Ziel schieben, damit die Farbe nicht springt."""
        self._green += (self._goal - self._green) * (1 - math.exp(-dt / self.TAU))


def steady(shown, ms):
    """Angezeigte Zahl nur ändern, wenn der Unterschied nennenswert ist (5 %, mindestens 3 ms)."""
    return shown if shown is not None and abs(ms - shown) < max(3, shown * 0.05) else ms


def fade(current, target, dt, tau=0.7):
    """Farbe ein Stück Richtung Ziel bewegen; nach etwa 3 * tau Sekunden ist sie praktisch da."""
    if max(abs(a - b) for a, b in zip(current, target)) < 1:
        return tuple(target)
    part = 1 - math.exp(-dt / tau)
    return tuple(a + (b - a) * part for a, b in zip(current, target))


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
                if ms is None and not is_ipv4(target):
                    ip = None      # Hostname beim nächsten Mal neu auflösen
            now = time.monotonic()
            # Lief während des Pings ein Standby, ist das Ergebnis wertlos.
            if now - start < TIMEOUT_MS / 1000 + 12:
                self.results.put((gen, Sample(status, ms, now)))
            # Erst nach dem Abliefern: So fehlt der Ping für die Anzeige nie einen Moment lang.
            self.pending_since = None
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
    smooth: int = 15             # Sekunden
    adaptive: bool = True        # Farbskala passt sich der Leitung an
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
        for name, allowed in (("smooth", SMOOTH), ("show", SHOW), ("strip_side", STRIP_SIDES),
                              ("strip_width", STRIP_WIDTHS), ("strip_opacity", STRIP_OPACITIES)):
            if raw.get(name) in allowed:
                setattr(s, name, raw[name])
        s.adaptive = raw.get("adaptive") is not False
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


def strip_rects(side, width, area):
    """Liste von (x, y, Breite, Höhe) für den Streifen am Rand der Arbeitsfläche (links, oben, rechts, unten).

    "frame" ist ein umgedrehtes U aus drei Teilen. Die Seiten beginnen unter dem oberen Teil,
    damit sich nichts überlappt und die Ecken nicht dunkler werden.
    """
    left, top, right, bottom = area
    if side == "frame":
        return [(left, top, right - left, width),
                (left, top + width, width, bottom - top - width),
                (right - width, top + width, width, bottom - top - width)]
    if side == "top":
        return [(left, top, right - left, width)]
    return [((left if side == "left" else right - width), top, width, bottom - top)]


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
