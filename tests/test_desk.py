"""Runs bin/desk against a fake M5Stack, so the real desk never moves."""
import json
import os
import socket
import subprocess
import sys
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

DESK = Path(__file__).resolve().parent.parent / "bin" / "desk"
HEIGHT = "/sensor/Desk%20height"
MEMORY_2 = "/button/Memory%202/press"
MEMORY_3 = "/button/Memory%203/press"
SAVE_2 = "/button/Save%20memory%202/press"
SAVE_3 = "/button/Save%20memory%203/press"
SHORT_TIMEOUT_S = 0.3


class FakeDesk:
    """Answers like ESPHome's web_server and records what it was asked."""

    def __init__(self, height=74, hang=(), step=0):
        self.height = height
        self.step = step  # how far the desk moves between two readings
        self.hang = list(hang)  # paths to leave unanswered, once per entry
        self.requests = []
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def answer(self):
                fake.requests.append((self.command, self.path))
                if self.path in fake.hang:
                    fake.hang.remove(self.path)
                    time.sleep(SHORT_TIMEOUT_S * 2)
                    return
                if self.command == "POST" and self.headers.get("Content-Length") is None:
                    self.send_error(411)
                    return
                body = b""
                if self.path == HEIGHT:
                    state = "NA" if fake.height is None else f"{fake.height:.1f} cm"
                    body = json.dumps({"id": "sensor/Desk height", "value": fake.height,
                                       "state": state}).encode()
                    if fake.step:
                        fake.height += fake.step
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            do_GET = do_POST = answer

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()

    def presses(self):
        return [path for method, path in self.requests if method == "POST"]


def run_desk(url, *args):
    env = {**os.environ, "DESK_URL": url, "DESK_TIMEOUT": str(SHORT_TIMEOUT_S),
           "DESK_SETTLE": "0.1"}
    return subprocess.run([sys.executable, str(DESK), *args], env=env, capture_output=True,
                          text=True, timeout=20)


class DeskTest(unittest.TestCase):
    def fake(self, **kwargs):
        fake = FakeDesk(**kwargs)
        self.addCleanup(fake.close)
        return fake

    def test_status_prints_the_height(self):
        fake = self.fake(height=74)
        out = run_desk(fake.url, "status")
        self.assertEqual((out.returncode, out.stdout), (0, "74.0 cm\n"))
        self.assertEqual(fake.presses(), [])

    def test_status_reads_again_after_a_missed_reply(self):
        out = run_desk(self.fake(hang=[HEIGHT]).url, "status")
        self.assertEqual((out.returncode, out.stdout), (0, "74.0 cm\n"))

    def test_status_fails_when_the_height_is_unknown(self):
        out = run_desk(self.fake(height=None).url, "status")
        self.assertEqual((out.returncode, out.stdout), (1, ""))
        self.assertIn("GND", out.stderr)

    def test_moves_press_the_matching_button_once(self):
        for command, path in (("stand", MEMORY_2), ("sit", MEMORY_3)):
            with self.subTest(command):
                fake = self.fake()
                self.assertEqual(run_desk(fake.url, command).returncode, 0)
                self.assertEqual(fake.presses(), [path])

    def test_a_move_is_not_sent_when_the_height_is_unknown(self):
        fake = self.fake(height=None)
        self.assertEqual(run_desk(fake.url, "stand").returncode, 1)
        self.assertEqual(fake.presses(), [])

    def test_a_move_without_a_reply_is_not_sent_again(self):
        fake = self.fake(hang=[MEMORY_2])
        out = run_desk(fake.url, "stand")
        self.assertEqual(out.returncode, 1)
        self.assertEqual(fake.presses(), [MEMORY_2])
        self.assertIn("may be moving", out.stderr)

    def test_stop_is_sent_again_without_a_reply(self):
        fake = self.fake(hang=["/button/Stop/press"])
        self.assertEqual(run_desk(fake.url, "stop").returncode, 0)
        self.assertEqual(fake.presses(), ["/button/Stop/press"] * 2)

    def test_stop_does_not_wait_for_the_height(self):
        fake = self.fake(height=None)
        self.assertEqual(run_desk(fake.url, "stop").returncode, 0)
        self.assertEqual(fake.requests, [("POST", "/button/Stop/press")])

    def test_an_unreachable_desk_is_an_error_with_a_hint(self):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            url = f"http://127.0.0.1:{s.getsockname()[1]}"
        for command in ("status", "stand", "stop"):
            with self.subTest(command):
                out = run_desk(url, command)
                self.assertEqual(out.returncode, 1)
                self.assertIn(url, out.stderr)
                self.assertIn("red button", out.stderr)
                self.assertNotIn("Traceback", out.stderr)

    def test_save_stores_the_current_height_once(self):
        for position, path in (("stand", SAVE_2), ("sit", SAVE_3)):
            with self.subTest(position):
                fake = self.fake(height=101.5)
                out = run_desk(fake.url, "save", position)
                self.assertEqual((out.returncode, out.stdout), (0, f"{position}: 101.5 cm\n"))
                self.assertEqual(fake.presses(), [path])

    def test_save_is_refused_while_the_desk_moves_or_is_unreadable(self):
        for kwargs in ({"height": 80, "step": 1}, {"height": None}):
            with self.subTest(kwargs):
                fake = self.fake(**kwargs)
                self.assertEqual(run_desk(fake.url, "save", "stand").returncode, 1)
                self.assertEqual(fake.presses(), [])

    def test_a_save_without_a_reply_is_not_sent_again(self):
        fake = self.fake(hang=[SAVE_2])
        out = run_desk(fake.url, "save", "stand")
        self.assertEqual((out.returncode, out.stdout), (1, ""))
        self.assertEqual(fake.presses(), [SAVE_2])

    def test_save_needs_a_position_and_other_commands_take_none(self):
        fake = self.fake()
        for args in (("save",), ("save", "bed"), ("stand", "sit")):
            with self.subTest(args):
                self.assertEqual(run_desk(fake.url, *args).returncode, 2)
        self.assertEqual(fake.requests, [])

    def test_an_unknown_command_is_a_usage_error(self):
        fake = self.fake()
        self.assertEqual(run_desk(fake.url, "dance").returncode, 2)
        self.assertEqual(fake.requests, [])


if __name__ == "__main__":
    unittest.main()
