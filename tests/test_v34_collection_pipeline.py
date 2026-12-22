"""Mock-only integration tests for frozen public-history collection."""
import json
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path
from v34_research.collection_pipeline import collect_and_freeze
from v34_research.provenance import verify_fixture_manifest


def row(t, confirmed="1"):
    return [str(t), "2", "3", "1", "2", "1", "1", "1", confirmed]


class Response:
    def __init__(self, data):
        self.data = data

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def read(self):
        return json.dumps({"code": "0", "data": self.data}).encode()


class CollectionPipelineTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "frozen.json"
        self.calls = 0

    def opener(self, url, timeout):
        self.calls += 1
        if self.calls == 1:
            return Response([row(i * 900000) for i in range(199, 99, -1)])
        return Response([row(i * 900000) for i in range(99, -1, -1)])

    def collect(self, asof_ms=200 * 900000, min_bars=200):
        return collect_and_freeze(
            "BTC-USDT-SWAP", "15m", 900000, self.path,
            "2026-12-22T00:00:00Z", asof_ms, pages=2,
            min_bars=min_bars, opener=self.opener)

    def test_freezes_200_confirmed_bars(self):
        result = self.collect()
        self.assertEqual(result["quality"]["count"], 200)
        self.assertTrue(verify_fixture_manifest(
            self.path, result["manifest"]))
        self.assertEqual(self.calls, 2)

    def test_no_overwrite(self):
        self.collect()
        with self.assertRaises(FileExistsError):
            self.collect()
        self.assertEqual(self.calls, 2)
        self.assertEqual(json.loads(self.path.read_text())["source"],
                         "okx-public-rest")

    def test_asof_rejects_unclosed(self):
        with self.assertRaises(ValueError):
            self.collect(asof_ms=200 * 900000 - 1)
        self.assertFalse(self.path.exists())

    def test_insufficient_history_no_file(self):
        with self.assertRaises(ValueError):
            self.collect(min_bars=201)
        self.assertFalse(self.path.exists())

    def test_existing_file_never_calls_opener(self):
        self.path.write_text("protected")
        def forbidden(*args, **kwargs):
            raise AssertionError("existing file must block network")
        with self.assertRaises(FileExistsError):
            collect_and_freeze("BTC-USDT-SWAP", "15m", 900000,
                               self.path, "2026-12-22T00:00:00Z",
                               200 * 900000, pages=2, opener=forbidden)
        self.assertEqual(self.path.read_text(), "protected")

    def test_asof_after_retrieval_rejected_before_network(self):
        def forbidden(*args, **kwargs):
            raise AssertionError("invalid time must not trigger network")
        with self.assertRaises(ValueError):
            collect_and_freeze("BTC-USDT-SWAP", "15m", 900000,
                               self.path, "2026-12-22T00:00:00Z",
                               1893456000000, pages=2, opener=forbidden)
        self.assertFalse(self.path.exists())

    def test_naive_retrieval_timestamp_rejected(self):
        with self.assertRaises(ValueError):
            collect_and_freeze("BTC-USDT-SWAP", "15m", 900000,
                               self.path, "2026-12-22T00:00:00",
                               200 * 900000, pages=2, opener=self.opener)
        self.assertEqual(self.calls, 0)

    def test_non_utc_retrieval_timestamp_rejected(self):
        with self.assertRaises(ValueError):
            collect_and_freeze("BTC-USDT-SWAP", "15m", 900000,
                               self.path, "2026-12-22T08:00:00+08:00",
                               200 * 900000, pages=2, opener=self.opener)
        self.assertEqual(self.calls, 0)

    def test_publication_failure_leaves_no_fixture_or_temp(self):
        with patch("v34_research.collection_pipeline.os.link",
                   side_effect=OSError("simulated publication failure")):
            with self.assertRaises(OSError):
                self.collect()
        self.assertFalse(self.path.exists())
        self.assertEqual(list(Path(self.tmp.name).iterdir()), [])

    def test_atomic_publication_temp_cleaned_on_success(self):
        self.collect()
        self.assertEqual(list(Path(self.tmp.name).iterdir()), [self.path])

    def test_publication_race_does_not_overwrite_existing(self):
        def concurrent_writer(src, dst):
            Path(dst).write_text("other writer")
            raise FileExistsError("simulated race")
        with patch("v34_research.collection_pipeline.os.link",
                   side_effect=concurrent_writer):
            with self.assertRaises(FileExistsError):
                self.collect()
        self.assertEqual(self.path.read_text(), "other writer")
        self.assertEqual(list(Path(self.tmp.name).iterdir()), [self.path])

    def test_invalid_page_count_no_file(self):
        with self.assertRaises(ValueError):
            collect_and_freeze("BTC-USDT-SWAP", "15m", 900000,
                               self.path, "2026-12-22T00:00:00Z",
                               200 * 900000, pages=21,
                               opener=self.opener)
        self.assertFalse(self.path.exists())


if __name__ == "__main__":
    unittest.main()
