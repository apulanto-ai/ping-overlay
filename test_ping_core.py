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
        self.assertEqual(len(h.recent), pc.WINDOW)
        self.assertEqual(h.loss(), 0)

    def test_standby_leert_verlauf(self):
        h = self.fill([10, 20, 30])
        h.add(sample(40, 500.0), max_gap=20)
        self.assertEqual([s.ms for s in h.samples], [40])


class AnzeigeTest(unittest.TestCase):
    def test_stufen(self):
        for ms, want in [(0, "good"), (199, "good"), (200, "mid"), (374, "mid"), (375, "slow"),
                         (649, "slow"), (650, "bad"), (None, "bad")]:
            self.assertEqual(pc.level(ms), want, ms)

    def test_verlusttext(self):
        self.assertEqual(pc.loss_text(0), "Verlust 0 %")
        self.assertEqual(pc.loss_text(0.4), "Verlust 1 %")
        self.assertEqual(pc.loss_text(100 / 30), "Verlust 3 %")
        self.assertEqual(pc.loss_text(100), "Verlust 100 %")


class BeruhigungTest(unittest.TestCase):
    def calm(self, values, seconds=15, waiting=False, step=1.0):
        h = pc.History()
        for i, v in enumerate(values):
            h.add(sample(v, i * step), max_gap=99)
        return h.calm(seconds, waiting)

    def test_leer(self):
        self.assertEqual(self.calm([]), ("idle", None, None))

    def test_ausreisser_zaehlen_nicht(self):
        self.assertEqual(self.calm([50] * 10 + [2500]), ("ok", 50, 50))
        self.assertEqual(self.calm([50] * 10 + [None]), ("ok", 50, 50))
        self.assertEqual(self.calm([50] * 10, waiting=True), ("ok", 50, 50))

    def test_zeitraum(self):
        values = [50] * 30 + [300] * 9
        self.assertEqual(self.calm(values, 15)[1], 300)      # 9 von 16 sind langsam
        self.assertEqual(self.calm(values, 30)[1], 50)
        self.assertEqual(self.calm([50, 60, 300], 5, step=9.0)[1], 60)     # mindestens 3 Messungen

    def test_funkloch(self):
        self.assertEqual(self.calm([None])[0], "dead")
        self.assertEqual(self.calm([50] * 9 + [None, None])[0], "dead")
        self.assertEqual(self.calm([50] * 9 + [None], waiting=True)[0], "dead")
        self.assertEqual(self.calm([50] * 9 + [None, None, 60])[0], "dead")
        # danach zählen nur die neuen Werte
        self.assertEqual(self.calm([50] * 9 + [None, None, 200, 210]), ("ok", 210, 210))

    def test_viel_verlust_ist_rot_aber_kein_funkloch(self):
        state, ms, color = self.calm([50, None] * 8 + [50, None])
        self.assertEqual((state, ms), ("ok", 50))
        self.assertEqual(pc.level(color), "bad")

    def test_farbverlauf(self):
        self.assertEqual(pc.gradient(0), pc.GRADIENT[0][1])
        self.assertEqual(pc.gradient(130), pc.GRADIENT[0][1])      # Wunsch: 130 ms ist noch grün
        self.assertEqual(pc.gradient(280), pc.GRADIENT[1][1])
        self.assertEqual(pc.gradient(5000), pc.GRADIENT[-1][1])
        for ms in range(1, 900):                              # nirgends ein Sprung
            step = max(abs(a - b) for a, b in zip(pc.gradient(ms), pc.gradient(ms + 1)))
            self.assertLessEqual(step, 5, ms)

    def test_zahl_wackelt_nicht(self):
        self.assertEqual(pc.steady(None, 135), 135)
        self.assertEqual(pc.steady(135, 131), 135)
        self.assertEqual(pc.steady(135, 128), 128)
        self.assertEqual(pc.steady(20, 22), 20)
        self.assertEqual(pc.steady(20, 23), 23)

    def test_ueberblenden(self):
        c = (0, 0, 0)
        for _ in range(21):
            c = pc.fade(c, (200, 100, 0), 0.1)
        self.assertGreater(c[0], 185)
        for _ in range(40):
            c = pc.fade(c, (200, 100, 0), 0.1)
        self.assertEqual(c, (200, 100, 0))


class DynamischeSkalaTest(unittest.TestCase):
    ZUG = [78, 44, 53, 50, 153, 143, 172, 132, 148, 133, 148, 137, 137, 137, 144, 135, 140, 134, 43, 133,
           131, 57, 79, 57, 133, 128, 132, 117, 132, 138, 115, 162, 49, 54, 67, 120, 126, 157, 131, 156,
           75, 73, 50, 49, 47, 56, 154, 373, 420, 365, 156, 156, 122, None]     # echte Minute

    def setUp(self):
        self.scale, self.t = pc.AdaptiveScale(), 0.0

    def feed(self, values, step=1.0):
        seen = []
        for v in values:
            self.t += step
            self.scale.add(sample(v, self.t), max_gap=20)
            self.scale.step(step)
            seen.append(self.scale.green)
        return seen

    def test_erste_minute_fest(self):
        self.assertEqual(set(self.feed([18] * 60)), {pc.GREEN_MAX})

    def test_gute_leitung_wird_strenger_aber_begrenzt(self):
        self.feed([60] * 200)
        self.assertEqual(self.scale.green, 90)
        self.feed([5] * 600)
        self.assertEqual(self.scale.green, pc.GREEN_MIN)

    def test_130_bleiben_unterwegs_gruen(self):
        self.feed(self.ZUG * 10)
        self.assertEqual(self.scale.green, pc.GREEN_MAX)
        self.assertEqual(pc.gradient(130, self.scale.green), pc.GRADIENT[0][1])

    def test_nie_lockerer_als_fest(self):
        self.assertEqual(max(self.feed([900] * 400)), pc.GREEN_MAX)

    def test_verschlechterung_ist_erst_sichtbar_dann_normal(self):
        self.feed([18] * 400)
        seen = self.feed([120] * 180)
        self.assertEqual(seen[50], pc.GREEN_MIN)
        self.assertEqual(seen[-1], pc.GREEN_MAX)

    def test_grenzen_wandern_weich(self):
        seen = self.feed([18] * 400) + self.feed([120] * 200)
        self.assertLessEqual(max(abs(a - b) for a, b in zip(seen, seen[1:])), 10)

    def test_funkloch_und_standby(self):
        self.feed([18] * 400)
        self.feed([None] * 30)
        self.assertEqual(self.scale.green, pc.GREEN_MIN)      # Verlust verschiebt nichts
        self.t += 500
        self.feed([18])
        self.assertEqual(self.scale.green, pc.GREEN_MAX)      # nach Standby neu lernen

    def test_alle_grenzen_wandern_mit(self):
        for ms, _ in pc.GRADIENT:
            self.assertEqual(pc.gradient(ms * 60 / 150, 60), pc.gradient(ms))
        self.assertEqual([pc.level(ms, 60) for ms in (79, 81, 151, 261, None)],
                         ["good", "mid", "slow", "bad", "bad"])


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
    def test_lage(self):
        area = (0, 0, 1920, 1020)
        self.assertEqual(pc.strip_rects("right", 6, area), [(1914, 0, 6, 1020)])
        self.assertEqual(pc.strip_rects("left", 6, area), [(0, 0, 6, 1020)])
        self.assertEqual(pc.strip_rects("top", 6, area), [(0, 0, 1920, 6)])

    def test_rahmen(self):
        area = (100, 50, 1920, 1020)
        self.assertEqual(pc.strip_rects("frame", 2, area),
                         [(100, 50, 1820, 2), (100, 52, 2, 968), (1918, 52, 2, 968)])
        # Die drei Teile überlappen sich nicht und füllen genau den Rand
        rects = pc.strip_rects("frame", 6, area)
        cells = [(x + i, y + j) for x, y, w, h in rects for i in range(w) for j in range(0, h, 97)]
        self.assertEqual(len(cells), len(set(cells)))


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
        s = pc.Settings(target="192.0.2.10", custom="heise.de", interval=5, opacity=70, size=137.4, smooth=30, adaptive=False,
                        show="both",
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
        self.write(json.dumps({"target": "a b", "interval": 0, "opacity": 3, "size": 9999, "smooth": 7, "show": "alles", "strip_side": 1,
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
