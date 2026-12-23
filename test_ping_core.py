"""Tests für ping_core. Start: python -m unittest"""
import glob
import json
import os
import tempfile
import time
import unittest
from unittest import mock

import ping_core as pc


def sample(ms, t=0.0):
    return pc.Sample(pc.OK if ms is not None else pc.NO_REPLY, ms, t)


class HistoryTest(unittest.TestCase):
    def fill(self, values):
        h = pc.History()
        for i, v in enumerate(values):
            h.add(sample(v, float(i)), max_gap=20)
        return h

    def test_leer(self):
        h = pc.History()
        self.assertEqual(h.loss(), 0)
        self.assertIsNone(h.stats())
        self.assertIsNone(h.last)

    def test_verlust_und_werte(self):
        h = self.fill([100, None, 200, 300])
        self.assertEqual(h.loss(), 25)
        self.assertEqual(h.stats(), (200, 100, 300))

    def test_nur_verlust(self):
        h = self.fill([None, None])
        self.assertEqual(h.loss(), 100)
        self.assertIsNone(h.stats())

    def test_fenster_ist_begrenzt(self):
        h = self.fill([None] * 5 + [50] * pc.WINDOW)
        self.assertEqual(len(h.samples), pc.WINDOW)
        self.assertEqual(h.loss(), 0)

    def test_standby_leert_verlauf(self):
        h = self.fill([10, 20, 30])
        h.add(sample(40, 500.0), max_gap=20)
        self.assertEqual([s.ms for s in h.samples], [40])


class AnzeigeTest(unittest.TestCase):
    def test_stufen(self):
        for ms, want in [(0, "good"), (79, "good"), (80, "mid"), (199, "mid"), (200, "slow"),
                         (499, "slow"), (500, "bad"), (None, "bad")]:
            self.assertEqual(pc.level(ms), want, ms)

    def test_verlusttext(self):
        self.assertEqual(pc.loss_text(0), "Verlust 0 %")
        self.assertEqual(pc.loss_text(0.4), "Verlust 1 %")
        self.assertEqual(pc.loss_text(100 / 30), "Verlust 3 %")
        self.assertEqual(pc.loss_text(100), "Verlust 100 %")


class ZielTest(unittest.TestCase):
    def test_gueltig(self):
        self.assertEqual(pc.clean_target(" 192.0.2.10 "), "192.0.2.10")
        self.assertEqual(pc.clean_target("Heise.DE"), "heise.de")
        self.assertEqual(pc.clean_target("server"), "server")

    def test_ungueltig(self):
        for bad in ["", "  ", "999.1.1.1", "1.2.3", "http://x.de", "a b", "-x.de", "a..b", "x" * 300]:
            self.assertIsNone(pc.clean_target(bad), bad)


class PositionTest(unittest.TestCase):
    ONE = [(0, 0, 1536, 864)]
    TWO = [(0, 0, 1536, 864), (-1920, 0, 0, 1080)]

    def test_innen_bleibt(self):
        self.assertEqual(pc.fit_position(100, 50, 230, 44, self.ONE), (100, 50))

    def test_ueber_den_rand(self):
        self.assertEqual(pc.fit_position(1500, 850, 230, 44, self.ONE), (1306, 820))
        self.assertEqual(pc.fit_position(-50, -20, 230, 44, self.ONE), (0, 0))

    def test_zweiter_monitor(self):
        self.assertEqual(pc.fit_position(-1000, 1000, 230, 44, self.TWO), (-1000, 1000))

    def test_monitor_abgezogen(self):
        self.assertEqual(pc.fit_position(-1000, 1000, 230, 44, self.ONE), (0, 820))


class GroessenTest(unittest.TestCase):
    MON = [(0, 0, 1920, 1080)]

    def test_naechste_ecke_bleibt_stehen(self):
        for start, want in [((10, 20), (10, 20)), ((1700, 20), (1500, 20)),
                            ((10, 1000), (10, 960)), ((1700, 1000), (1500, 960))]:
            got = pc.resize_position(*start, (200, 40), (400, 80), self.MON)
            self.assertEqual(got, want)
            self.assertEqual(pc.resize_position(*got, (400, 80), (200, 40), self.MON), start)

    def test_bleibt_sichtbar(self):
        self.assertEqual(pc.resize_position(800, 500, (200, 40), (1900, 80), self.MON), (20, 500))


class ZiehenTest(unittest.TestCase):
    def test_raender(self):
        for pos, want in [((100, 20), ""), ((100, 0), "n"), ((100, 39), "s"), ((0, 20), "w"),
                          ((199, 20), "e"), ((1, 1), "nw"), ((198, 1), "ne"), ((1, 38), "sw"),
                          ((198, 38), "se"), ((190, 39), "se"), ((-1, 20), ""), ((200, 20), "")]:
            self.assertEqual(pc.edge_at(*pos, 200, 40, 5), want, pos)

    def test_groesse(self):
        def size(edge, dx, dy):
            return pc.drag_size(edge, 200, 40, dx, dy, 200, 40)
        self.assertEqual(size("e", 100, 999), 150)      # Höhe zählt an der Seite nicht
        self.assertEqual(size("w", -100, 0), 150)
        self.assertEqual(size("w", 50, 0), 75)
        self.assertEqual(size("s", 999, 10), 125)
        self.assertEqual(size("n", 0, -10), 125)
        self.assertEqual(size("se", 20, 40), 200)
        self.assertEqual(size("e", 1, 0), 100.5)        # stufenlos

    def test_grenzen(self):
        self.assertEqual(pc.drag_size("e", 200, 40, -900, 0, 200, 40), pc.SIZE_MIN)
        self.assertEqual(pc.drag_size("se", 200, 40, 9000, 9000, 200, 40), pc.SIZE_MAX)


class StreifenTest(unittest.TestCase):
    def test_beruhigte_farbe(self):
        for values, want in [([], "idle"), ([50], "good"), ([None], "dead"),
                             ([50, 50, 900], "good"), ([50, 50, None], "good"),    # ein Ausreißer
                             ([50, 900, 900], "bad"), ([50, None, None], "dead"),
                             ([None, None, 50], "dead"), ([None, 50, 50], "good"),
                             ([50, 300, None], "slow"), ([None] * 9 + [50, 100, 120], "mid")]:
            self.assertEqual(pc.calm_level(values), want, values)

    def test_lage(self):
        area = (0, 0, 1920, 1020)
        self.assertEqual(pc.strip_rect("right", 6, area), (1914, 0, 6, 1020))
        self.assertEqual(pc.strip_rect("left", 6, area), (0, 0, 6, 1020))
        self.assertEqual(pc.strip_rect("top", 6, area), (0, 0, 1920, 6))


class SettingsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        patch = mock.patch.dict(os.environ, {"APPDATA": tmp.name})
        patch.start()
        self.addCleanup(patch.stop)

    def write(self, text):
        os.makedirs(pc.data_dir(), exist_ok=True)
        with open(pc.Settings.path(), "w", encoding="utf-8") as f:
            f.write(text)

    def test_ohne_datei(self):
        self.assertEqual(pc.Settings.load(), pc.Settings())

    def test_speichern_und_laden(self):
        s = pc.Settings(target="192.0.2.10", custom="heise.de", interval=5, opacity=70, size=137.4, show="both",
                        strip_side="left", strip_width=10, strip_opacity=40,
                        click_through=True, x=-300, y=12)
        s.save()
        self.assertEqual(pc.Settings.load(), s)

    def test_defekte_datei_wird_gesichert(self):
        for text in ["{kaputt", "[1, 2]"]:
            self.write(text)
            self.assertEqual(pc.Settings.load(), pc.Settings())
            self.assertFalse(os.path.exists(pc.Settings.path()))
        self.assertTrue(glob.glob(pc.Settings.path() + ".bak-*"))

    def test_unsinnige_werte(self):
        self.write(json.dumps({"target": "a b", "interval": 0, "opacity": 3, "size": 9999, "show": "alles", "strip_side": 1,
                               "strip_width": 500, "strip_opacity": [70], "click_through": "ja",
                               "x": "links", "y": 5, "fremd": 1}))
        self.assertEqual(pc.Settings.load(), pc.Settings())


class PingerTest(unittest.TestCase):
    def run_pinger(self, ping, target="1.1.1.1"):
        p = pc.Pinger(target, 1, ping=ping)
        self.addCleanup(p.stop)
        p.start()
        return p

    def test_ergebnis_und_zielwechsel(self):
        seen = []
        p = self.run_pinger(lambda ip: (seen.append(ip), (pc.OK, 42))[1])
        gen, s = p.results.get(timeout=2)
        self.assertEqual((gen, s.status, s.ms), (0, pc.OK, 42))
        p.configure(target="8.8.8.8")          # wirkt sofort, nicht erst nach dem Intervall
        gen, _ = p.results.get(timeout=0.8)
        self.assertEqual((gen, seen[-1]), (1, "8.8.8.8"))

    def test_fehler_beendet_thread_nicht(self):
        def ping(ip):
            raise OSError("weg")
        p = self.run_pinger(ping)
        self.assertEqual(p.results.get(timeout=2)[1].status, pc.NO_NET)
        self.assertTrue(p.is_alive())

    def test_wartender_ping_ist_sichtbar(self):
        p = self.run_pinger(lambda ip: (time.sleep(0.5), (pc.OK, 500))[1])
        time.sleep(0.2)
        self.assertIsNotNone(p.pending_since)
        p.results.get(timeout=2)
        time.sleep(0.05)
        self.assertIsNone(p.pending_since)

    def test_name_unbekannt(self):
        with mock.patch.object(pc.socket, "gethostbyname", side_effect=OSError):
            p = self.run_pinger(lambda ip: (pc.OK, 1), target="gibtsnicht.test")
            self.assertEqual(p.results.get(timeout=2)[1].status, pc.NO_NAME)


class IcmpTest(unittest.TestCase):
    def test_eigener_rechner(self):
        status, ms = pc.icmp_ping("127.0.0.1")
        self.assertEqual(status, pc.OK)
        self.assertLess(ms, 50)


if __name__ == "__main__":
    unittest.main()
