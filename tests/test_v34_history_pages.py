"""Synthetic frozen OKX page stitching tests."""
import unittest
from v34_research.history_pages import merge_okx_history_pages


def row(t, close="2"):
    return [str(t), "2", "3", "1", close, "1", "1", "1", "1"]


class HistoryPagesTests(unittest.TestCase):
    def merge(self, pages):
        return merge_okx_history_pages(pages, "BTC-USDT-SWAP", "15m", 900000)

    def test_overlap_deduplicated(self):
        pages = [{"code": "0", "data": [row(1800000), row(900000)]},
                 {"code": "0", "data": [row(900000), row(0)]}]
        result = self.merge(pages)
        self.assertEqual([x["open_ms"] for x in result["candles"]],
                         [0, 900000, 1800000])

    def test_conflicting_overlap_rejected(self):
        with self.assertRaises(ValueError):
            self.merge([{"code": "0", "data": [row(0)]},
                        {"code": "0", "data": [row(0, "2.5")]}])

    def test_gap_between_pages_rejected(self):
        with self.assertRaises(ValueError):
            self.merge([{"code": "0", "data": [row(0)]},
                        {"code": "0", "data": [row(1800000)]}])

    def test_unconfirmed_page_rejected(self):
        bad = row(0)
        bad[8] = "0"
        with self.assertRaises(ValueError):
            self.merge([{"code": "0", "data": [bad]}])

    def test_empty_pages_rejected(self):
        with self.assertRaises(ValueError):
            self.merge([])

    def test_unsuccessful_page_rejected(self):
        with self.assertRaises(ValueError):
            self.merge([{"code": "500", "data": [row(0)]}])

    def test_invalid_timeframe_rejected(self):
        with self.assertRaises(ValueError):
            merge_okx_history_pages(
                [{"code": "0", "data": [row(0)]}],
                "BTC-USDT-SWAP", "1W", 604800000,
            )


if __name__ == "__main__":
    unittest.main()
