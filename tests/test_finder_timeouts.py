"""Finder must never hang the daily run (live run #2 stalled ~50 min).

Overpass is mocked throughout — no network. Covers: slow-drip response,
hung connection, all mirrors down, retry-then-succeed, partial results
kept when the budget runs out mid-region, and main() exiting 0 with the
existing list untouched when Overpass finds nothing.
"""

import io
import json
import os
import sys
import tempfile
import time
import unittest
import urllib.error
from contextlib import redirect_stdout
from unittest import mock

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

import finder  # noqa: E402

ONE_TILE = (33.90, -117.45, 34.00, -117.35)     # 1 tile
TWO_TILES = (33.90, -117.45, 34.00, -117.15)    # 2 tiles side by side

GOOD_JSON = json.dumps({"elements": [{
    "type": "node",
    "tags": {"name": "Joe's Tacos", "amenity": "restaurant",
             "phone": "+19515551234", "addr:city": "Riverside"},
}]}).encode()


class FakeResponse:
    """Context-manager response whose read(size) serves fixed chunks."""

    def __init__(self, chunks):
        self._chunks = list(chunks)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self, size=-1):
        return self._chunks.pop(0) if self._chunks else b""


class SlowDripResponse(FakeResponse):
    """Never finishes: each read trickles a byte after a short sleep.

    This is the exact failure that hung run #2 — a socket timeout
    resets on every trickle, so only a wall-clock deadline stops it.
    """

    def read(self, size=-1):
        time.sleep(0.02)
        return b"{"


def hanging_urlopen(req, timeout=None):
    """Connection that hangs until its timeout, like a dead mirror."""
    time.sleep(timeout)
    raise TimeoutError("timed out")


class FinderTimeoutTests(unittest.TestCase):
    def test_slow_drip_stopped_by_budget(self):
        calls = []

        def urlopen(req, timeout=None):
            calls.append(timeout)
            return SlowDripResponse([])

        start = time.monotonic()
        rows, err = finder.fetch_overpass(
            ONE_TILE, pause_seconds=0, budget_seconds=0.3,
            request_timeout=30, urlopen=urlopen)
        elapsed = time.monotonic() - start
        self.assertLess(elapsed, 3)
        self.assertEqual(rows, [])
        self.assertIsNotNone(err)
        # Per-attempt timeout is capped by the remaining budget.
        self.assertTrue(all(t <= 0.3 for t in calls))

    def test_hung_connection_stopped_by_budget(self):
        start = time.monotonic()
        rows, err = finder.fetch_overpass(
            finder.REGIONS["inland-empire"], pause_seconds=0,
            budget_seconds=0.4, request_timeout=30,
            urlopen=hanging_urlopen)
        elapsed = time.monotonic() - start
        # 15 tiles of hung mirrors must not multiply into minutes.
        self.assertLess(elapsed, 3)
        self.assertEqual(rows, [])
        self.assertIn("budget", err)

    def test_attempts_per_tile_capped(self):
        calls = []

        def urlopen(req, timeout=None):
            calls.append(req.full_url)
            raise urllib.error.URLError("down")

        rows, err = finder.fetch_overpass(
            ONE_TILE, pause_seconds=0, budget_seconds=60,
            urlopen=urlopen)
        self.assertEqual(rows, [])
        self.assertEqual(len(calls), finder.MAX_ATTEMPTS_PER_TILE)
        self.assertIsNotNone(err)

    def test_retry_then_succeed(self):
        attempts = {"n": 0}

        def urlopen(req, timeout=None):
            attempts["n"] += 1
            if attempts["n"] == 1:
                raise urllib.error.URLError("mirror down")
            return FakeResponse([GOOD_JSON])

        rows, err = finder.fetch_overpass(
            ONE_TILE, pause_seconds=0, budget_seconds=60,
            urlopen=urlopen)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["name"], "Joe's Tacos")
        self.assertIsNone(err)

    def test_partial_results_kept_when_budget_runs_out(self):
        attempts = {"n": 0}

        def urlopen(req, timeout=None):
            attempts["n"] += 1
            if attempts["n"] == 1:
                return FakeResponse([GOOD_JSON])   # tile 1 succeeds
            return SlowDripResponse([])            # tile 2 drips forever

        start = time.monotonic()
        rows, err = finder.fetch_overpass(
            TWO_TILES, pause_seconds=0, budget_seconds=0.4,
            request_timeout=30, urlopen=urlopen)
        self.assertLess(time.monotonic() - start, 3)
        self.assertEqual(len(rows), 1)             # tile 1 kept
        self.assertIsNotNone(err)

    def test_defaults_are_hard_limits(self):
        self.assertLessEqual(finder.REQUEST_TIMEOUT_SECONDS, 30)
        # All mirrors may be tried (Dec 13: capping at 2 meant the
        # working mirror was never reached); circuit breaker bounds it.
        self.assertLessEqual(finder.MAX_ATTEMPTS_PER_TILE,
                             len(finder.OVERPASS_ENDPOINTS))
        self.assertLessEqual(finder.BUDGET_SECONDS, 8 * 60)
        # Server-side query timeout stays under the client timeout.
        self.assertIn("[timeout:25]",
                      finder._overpass_query(ONE_TILE))


class FinderMainFailSoftTests(unittest.TestCase):
    def _run_main(self, fetch_result):
        with tempfile.TemporaryDirectory() as tmp:
            csv_path = os.path.join(tmp, "businesses.csv")
            finder.save_businesses([], path=csv_path)
            out = io.StringIO()
            with mock.patch.object(finder, "BUSINESSES_CSV", csv_path), \
                    mock.patch.object(finder, "fetch_overpass",
                                      return_value=fetch_result), \
                    mock.patch.object(sys, "argv",
                                      ["finder.py", "--region",
                                       "inland-empire", "--source",
                                       "overpass"]), \
                    redirect_stdout(out):
                code = finder.main()
            saved = finder.load_businesses(path=csv_path)
        return code, out.getvalue(), saved

    def test_main_exits_0_when_overpass_down(self):
        code, out, saved = self._run_main(([], "all mirrors down"))
        self.assertEqual(code, 0)
        self.assertIn("continuing with the existing list", out)
        self.assertEqual(saved, [])

    def test_main_saves_partial_results(self):
        row = finder._blank_row(name="Joe's Tacos", phone="+19515551234",
                                city="Riverside", source="overpass")
        code, out, saved = self._run_main(([row], "budget reached"))
        self.assertEqual(code, 0)
        self.assertEqual(len(saved), 1)
        self.assertEqual(saved[0]["name"], "Joe's Tacos")


if __name__ == "__main__":
    unittest.main()
