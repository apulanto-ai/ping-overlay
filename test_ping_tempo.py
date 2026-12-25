"""Tests für Speedtest und Webseiten-Test. Start: python -m unittest"""
import http.server
import queue
import socket
import threading
import time
import unittest
from urllib.parse import parse_qs, urlsplit

import ping_core as pc


class Handler(http.server.BaseHTTPRequestHandler):
    """Stellt die Cloudflare-Endpunkte nach; `rate` bremst auf so viele Bytes pro Sekunde."""
    rate = None
    portal = False

    def log_message(self, *args):
        pass

    def _pace(self, size, start):
        if self.rate:
            wait = start + size / self.rate - time.perf_counter()
            if wait > 0:
                time.sleep(wait)

    def do_GET(self):
        url = urlsplit(self.path)
        if url.path == "/generate_204":
            if self.portal:
                body = b"<html>Bitte anmelden</html>"
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            else:
                self.send_response(204)
                self.end_headers()
            return
        size = int(parse_qs(url.query)["bytes"][0])
        self.send_response(200)
        self.send_header("Content-Length", str(size))
        self.end_headers()
        start, sent = time.perf_counter(), 0
        try:
            while sent < size:
                part = min(16384, size - sent)
                self.wfile.write(b"x" * part)
                sent += part
                self._pace(sent, start)
        except OSError:
            pass                                # Client hat vorzeitig aufgehört

    def do_POST(self):
        size = int(self.headers["Content-Length"])
        start, got = time.perf_counter(), 0
        try:
            while got < size:
                chunk = self.rfile.read(min(16384, size - got))
                if not chunk:
                    return
                got += len(chunk)
                self._pace(got, start)
        except OSError:
            return
        self.send_response(200)
        self.send_header("Content-Length", "0")
        self.end_headers()


class ServerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.base = f"http://127.0.0.1:{cls.server.server_address[1]}"
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        Handler.rate, Handler.portal = None, False

    def test_download_obergrenze(self):
        size, seconds, _ = pc.http_download(self.base + "/__down?bytes=5000000", max_bytes=300_000)
        self.assertEqual(size, 300_000)
        self.assertLess(seconds, 1)

    def test_download_zeitgrenze(self):
        Handler.rate = 100_000                  # 0,8 Mbit/s
        size, seconds, _ = pc.http_download(self.base + "/__down?bytes=1000000", max_seconds=0.6)
        self.assertLess(size, 1_000_000)
        self.assertLess(seconds, 1.0)
        self.assertAlmostEqual(pc.mbit(size, seconds), 0.8, delta=0.25)

    def test_upload_ganz(self):
        size, seconds, sent = pc.http_upload(self.base + "/__up", max_bytes=200_000)
        self.assertEqual((size, sent), (200_000, 200_000))

    def test_upload_zeitgrenze(self):
        Handler.rate = 100_000
        size, seconds, sent = pc.http_upload(self.base + "/__up", max_bytes=1_000_000, max_seconds=0.8)
        self.assertLess(seconds, 1.0)
        # Nur Bestätigtes zählt. Wie genau, lässt sich lokal nicht prüfen: Unter Windows bestätigt die
        # Loopback-Verbindung Daten, bevor der Server sie liest. Gegen echte Server stimmt es.
        self.assertLess(size, sent)
        self.assertLess(size, 1_000_000)

    def test_bestaetigte_bytes(self):
        server = socket.create_server(("127.0.0.1", 0))
        client = socket.create_connection(server.getsockname())
        peer, _ = server.accept()
        try:
            base = pc.tcp_acked(client)
            client.sendall(b"x" * 200_000)
            got = 0
            while got < 200_000:
                got += len(peer.recv(65536))
            time.sleep(0.2)
            # Loopback zählt unter Windows eigenwillig (mehr als gesendet). Gegen echte Server stimmt
            # es aufs Byte plus HTTP-Kopf und TLS; das ist von Hand gemessen.
            self.assertGreaterEqual(pc.tcp_acked(client) - base, 200_000)
        finally:
            for s in (client, peer, server):
                s.close()
        udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            self.assertIsNone(pc.tcp_acked(udp))
        finally:
            udp.close()

    def test_webseiten(self):
        self.assertEqual(pc.web_check(self.base + "/generate_204"), pc.WEB_OK)
        Handler.portal = True
        self.assertEqual(pc.web_check(self.base + "/generate_204"), pc.WEB_PORTAL)

    def test_webseiten_ohne_verbindung(self):
        port = self.server.server_address[1]
        self.server.shutdown()
        self.server.server_close()
        try:
            self.assertEqual(pc.web_check(f"http://127.0.0.1:{port}/generate_204", timeout=1), pc.WEB_FAIL)
            self.assertEqual(pc.web_check("http://name.invalid/generate_204", timeout=1), pc.WEB_FAIL)
        finally:
            self.setUpClass()

    def test_speedtest_gesamt(self):
        down = lambda url: pc.http_download(self.base + "/__down?bytes=1000000")
        up = lambda url: pc.http_upload(self.base + "/__up")
        speed, used = pc.speed_test(down, up)
        self.assertEqual(used, pc.DOWN_BYTES + pc.UP_BYTES)
        self.assertTrue(speed.down_more and speed.up_more)       # lokal viel schneller als die Obergrenze
        self.assertGreater(speed.down, 8)

    def test_speedtest_fehler(self):
        def broken(url):
            raise OSError("weg")
        speed, used = pc.speed_test(broken, lambda url: (250_000, 1.0, 260_000))
        self.assertIsNone(speed.down)
        self.assertAlmostEqual(speed.up, 2.0)
        self.assertFalse(speed.up_more)
        self.assertEqual(used, 260_000)


class SkalaTest(unittest.TestCase):
    def test_stufen(self):
        marks = [ms for ms, _ in pc.GRADIENT]
        for value, mark in zip(pc.DOWN_LEVELS, marks):
            self.assertAlmostEqual(pc.speed_ms(value, pc.DOWN_LEVELS), mark)
        self.assertEqual(pc.speed_ms(80, pc.DOWN_LEVELS), 150)
        self.assertEqual(pc.speed_ms(0, pc.DOWN_LEVELS), 800)
        self.assertAlmostEqual(pc.speed_ms(2.5, pc.UP_LEVELS), 150)
        self.assertAlmostEqual(pc.speed_ms(1, pc.UP_LEVELS), 280)

    def test_stetig_und_monoton(self):
        values = [pc.speed_ms(v / 100, pc.DOWN_LEVELS) for v in range(1, 800)]
        self.assertEqual(values, sorted(values, reverse=True))
        self.assertLess(max(abs(a - b) for a, b in zip(values, values[1:])), 40)

    def test_stufe_und_farbe(self):
        self.assertEqual(pc.level(pc.speed_ms(6, pc.DOWN_LEVELS)), "good")
        self.assertEqual(pc.level(pc.speed_ms(1.5, pc.DOWN_LEVELS)), "mid")
        self.assertEqual(pc.level(pc.speed_ms(0.5, pc.DOWN_LEVELS)), "slow")
        self.assertEqual(pc.level(pc.speed_ms(0.1, pc.DOWN_LEVELS)), "bad")

    def test_text(self):
        self.assertEqual(pc.speed_text(3.14), "3,1")
        self.assertEqual(pc.speed_text(0.15), "0,15")
        self.assertEqual(pc.speed_text(12.6), "13")
        self.assertEqual(pc.speed_text(23.4, more=True), "≥ 23")
        self.assertEqual(pc.speed_text(None), "–")


def speed(down, up=10.0, t=0.0):
    return pc.Speed(down, up, False, False, t)


class NetStateTest(unittest.TestCase):
    def test_erst_zwei_schlechte_messungen_faerben(self):
        net = pc.NetState()
        net.add_speed(speed(0.3, t=0))
        self.assertEqual(net.speed_ms(1, 1), 150)
        net.add_speed(speed(0.4, t=60))
        self.assertGreater(net.speed_ms(61, 1), 450)
        net.add_speed(speed(30, t=120))         # eine gute Messung reicht zum Erholen
        self.assertEqual(net.speed_ms(121, 1), 150)

    def test_das_bessere_der_letzten_zwei_zaehlt(self):
        net = pc.NetState()
        net.add_speed(speed(1.0, t=0))
        net.add_speed(speed(3.0, t=60))
        self.assertAlmostEqual(net.speed_ms(61, 1), pc.speed_ms(3.0, pc.DOWN_LEVELS))

    def test_upload_halbe_grenzen(self):
        net = pc.NetState()
        net.add_speed(speed(50, up=2.6, t=0))
        net.add_speed(speed(50, up=2.6, t=60))
        self.assertEqual(net.speed_ms(61, 1), 150)
        net.add_speed(speed(50, up=0.2, t=120))
        net.add_speed(speed(50, up=0.2, t=180))
        self.assertGreater(net.speed_ms(181, 1), 500)

    def test_alte_messungen_zaehlen_nicht(self):
        net = pc.NetState()
        net.add_speed(speed(0.1, t=0))
        net.add_speed(speed(0.1, t=60))
        self.assertGreater(net.speed_ms(100, 1), 700)
        self.assertEqual(net.speed_ms(60 + net.fresh_for(1) + 1, 1), 150)
        self.assertIsNone(net.latest(60 + net.fresh_for(1) + 1, 1))
        self.assertEqual(net.speed_ms(1000, 10), net.speed_ms(100, 1))     # seltener gemessen: länger gültig

    def test_fehlgeschlagene_richtung_zaehlt_nicht(self):
        net = pc.NetState()
        net.add_speed(pc.Speed(None, None, False, False, 0))
        self.assertEqual(len(net.speeds), 0)
        net.add_speed(speed(None, up=0.05, t=0))
        net.add_speed(speed(None, up=0.05, t=60))
        self.assertEqual(net.speed_ms(61, 1), 800)

    def test_webseiten(self):
        net = pc.NetState()
        self.assertIsNone(net.web_problem())
        net.add_web(pc.WEB_FAIL)
        self.assertIsNone(net.web_problem())     # ein Fehlschlag allein ist noch kein Problem
        net.add_web(pc.WEB_FAIL)
        self.assertEqual(net.web_problem(), "noweb")
        net.add_web(pc.WEB_OK)
        self.assertIsNone(net.web_problem())
        net.add_web(pc.WEB_PORTAL)
        self.assertEqual(net.web_problem(), "portal")


class FakeCounters:
    def __init__(self):
        self.value = 0

    def __call__(self):
        # Ein WLAN-Adapter in drei Schichten (eine Gruppe) und ein zweiter Adapter
        return {1: ("aa", self.value % 2 ** 32), 2: ("aa", (self.value + 7) % 2 ** 32),
                3: ("aa", self.value % 2 ** 32), 4: ("bb", 0)}


class TrafficTest(unittest.TestCase):
    def test_belegt_erst_ab_grenze(self):
        counters = FakeCounters()
        traffic = pc.Traffic(counters)
        traffic.restart(0)
        for t in range(1, 7):
            counters.value += 100_000           # 0,8 Mbit/s, nicht dreifach gezählt
            traffic.sample(t)
        self.assertFalse(traffic.busy(6))
        for t in range(7, 13):
            counters.value += 200_000           # 1,6 Mbit/s
            traffic.sample(t)
        self.assertTrue(traffic.busy(12))

    def test_ueberlauf_und_neustart(self):
        counters = FakeCounters()
        counters.value = 2 ** 32 - 50_000
        traffic = pc.Traffic(counters)
        traffic.restart(0)
        for t in range(1, 7):
            counters.value += 300_000
            traffic.sample(t)
        self.assertTrue(traffic.busy(6))
        traffic.restart(6)
        self.assertFalse(traffic.busy(7))       # nach dem eigenen Test erst neu sammeln


class TesterTest(unittest.TestCase):
    def run_tester(self, seconds, **kw):
        tester = pc.NetTester(counters=lambda: {}, **kw)
        tester._next_speed = time.monotonic()
        tester.start()
        time.sleep(seconds)
        tester.stop()
        tester.join(3)
        items = []
        while True:
            try:
                items.append(tester.results.get_nowait())
            except queue.Empty:
                return tester, items

    def test_messen_und_verbrauch(self):
        result = pc.Speed(12.0, 3.0, False, False, 0)
        tester, items = self.run_tester(2.5, speed=True, every=1, test=lambda: (result, 1000),
                                        check=lambda: pc.WEB_OK)
        speeds = [i for i in items if i[0] == "speed"]
        self.assertGreaterEqual(len(speeds), 2)
        self.assertEqual(tester.used, 1000 * len(speeds))
        self.assertEqual([i for i in items if i[0] == "web"][0], ("web", pc.WEB_OK))

    def test_funkloch_pausiert_nur_speedtest(self):
        calls = []
        tester = pc.NetTester(speed=True, every=1, counters=lambda: {},
                              test=lambda: (calls.append(1), (speed(1.0), 10))[1], check=lambda: pc.WEB_PORTAL)
        tester.dead = True
        tester._next_speed = time.monotonic()
        tester.start()
        time.sleep(1.5)
        tester.stop()
        tester.join(3)
        self.assertEqual(calls, [])
        self.assertEqual(tester.results.get_nowait(), ("web", pc.WEB_PORTAL))

    def test_zaehler_nur_mit_speedtest(self):
        calls = []
        tester = pc.NetTester(speed=False, web=False, counters=lambda: calls.append(1) or {})
        tester.start()
        time.sleep(1.5)
        self.assertEqual(calls, [])
        tester.configure(speed=True)
        time.sleep(2.5)
        tester.stop()
        tester.join(3)
        self.assertGreaterEqual(len(calls), 2)

    def test_aus_heisst_aus(self):
        calls = []
        tester, items = self.run_tester(1.5, speed=False, web=False, every=1,
                                        test=lambda: (calls.append(1), (speed(1.0), 10))[1],
                                        check=lambda: calls.append(2))
        self.assertEqual((calls, items), ([], []))


class SettingsTempoTest(unittest.TestCase):
    def test_standard_und_pruefung(self):
        s = pc.Settings()
        self.assertEqual((s.speed, s.speed_minutes, s.web), (False, 1, True))
        s = pc.Settings._from_dict({"speed": True, "speed_minutes": 3, "web": False})
        self.assertEqual((s.speed, s.speed_minutes, s.web), (True, 3, False))
        s = pc.Settings._from_dict({"speed": "ja", "speed_minutes": 7, "web": 0})
        self.assertEqual((s.speed, s.speed_minutes, s.web), (False, 1, True))


if __name__ == "__main__":
    unittest.main()
