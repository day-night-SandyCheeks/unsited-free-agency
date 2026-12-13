"""Dec 13 finder fix: Overture primary, Overpass fallback that can
actually reach a working mirror, merge limit, rejection stats.
No network: Overture release lookup is mocked, DuckDB is not needed.
"""

import io
import os
import sys
import unittest
from unittest import mock

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

import finder  # noqa: E402


class MergeLimitTests(unittest.TestCase):
    def test_limit_adds_best_first_and_next_run_continues(self):
        candidates = [
            finder._blank_row(name=f"Biz {i}", phone=f"+1951555000{i}",
                              email=f"hi{i}@example.com", city="Riverside")
            for i in range(5)]
        existing = []
        added = finder.merge_new(existing, candidates, limit=2)
        self.assertEqual([r["name"] for r in added], ["Biz 0", "Biz 1"])
        # Next run with the same ordered list adds the NEXT ones.
        added2 = finder.merge_new(existing, candidates, limit=2)
        self.assertEqual([r["name"] for r in added2], ["Biz 2", "Biz 3"])
        self.assertEqual(len(existing), 4)


class OverpassStatsTests(unittest.TestCase):
    def test_stats_name_every_rejection_reason(self):
        data = {"elements": [
            {"tags": {"name": "Kept Email", "shop": "bakery",
                      "phone": "+19515550001", "email": "a@example.com"}},
            {"tags": {"name": "Kept Phone", "shop": "bakery",
                      "contact:mobile": "+19515550002"}},
            {"tags": {"name": "Has Site", "shop": "bakery",
                      "phone": "+19515550003",
                      "website": "https://example.com"}},
            {"tags": {"name": "No Contact", "shop": "bakery"}},
            {"tags": {"shop": "bakery", "phone": "+19515550004"}},
        ]}
        stats = {}
        rows = finder.parse_overpass(data, stats)
        self.assertEqual(len(rows), 2)
        self.assertEqual(stats, {"scanned": 5, "has_website": 1,
                                 "no_contact": 1, "no_name": 1,
                                 "kept": 2, "kept_email": 1})
        phone_only = [r for r in rows if not r["email"]][0]
        self.assertIn("phone-only", phone_only["notes"])

    def test_working_mirror_is_reachable(self):
        # Dec 12 bug: endpoints[:2] never included private.coffee.
        self.assertIn("https://overpass.private.coffee/api/interpreter",
                      finder.OVERPASS_ENDPOINTS[:finder.MAX_ATTEMPTS_PER_TILE])
        self.assertNotIn("kumi", " ".join(finder.OVERPASS_ENDPOINTS))


class OvertureTests(unittest.TestCase):
    def test_latest_release_picks_newest(self):
        xml = (b"<ListBucketResult>"
               b"<CommonPrefixes><Prefix>release/2026-10-21.0/</Prefix>"
               b"</CommonPrefixes>"
               b"<CommonPrefixes><Prefix>release/2026-11-18.0/</Prefix>"
               b"</CommonPrefixes></ListBucketResult>")

        class Resp(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

        release = finder._overture_latest_release(
            urlopen=lambda url, timeout=None: Resp(xml))
        self.assertEqual(release, "2026-11-18.0")

    def test_missing_duckdb_fails_soft(self):
        with mock.patch.dict(sys.modules, {"duckdb": None}):
            rows, err = finder.fetch_overture(finder.REGIONS["riverside"])
        self.assertEqual(rows, [])
        self.assertIn("duckdb", err)


if __name__ == "__main__":
    unittest.main()
