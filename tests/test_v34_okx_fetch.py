"""Mock-only read-only OKX history fetcher tests."""
import json
import unittest
from urllib.parse import parse_qs, urlsplit

from v34_research.okx_fetch import fetch_frozen_history, ENDPOINT


def row(t):
    return [str(t), "2", "3", "1", "2", "1", "1", "1", "1"]


class Response:
    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def read(self):
        return json.dumps(self.payload).encode()


class FetchTests(unittest.TestCase):
    def test_two_pages_and_cursor(self):
        calls = []

        def opener(url, timeout):
            calls.append(url)
            self.assertEqual(timeout, 12)
            if len(calls) == 1:
                return Response({"code": "0", "data": [row(1800000), row(900000)]})
            return Response({"code": "0", "data": [row(0)]})

        fixture = fetch_frozen_history(
            "BTC-USDT-SWAP", "15m", 900000, pages=2, opener=opener)
        self.assertEqual(len(fixture["candles"]), 3)
        self.assertEqual(parse_qs(urlsplit(calls[1]).query)["after"], ["900000"])
        self.assertTrue(all(url.startswith(ENDPOINT + "?") for url in calls))

    def test_no_network_for_invalid_pages(self):
        def forbidden(*args, **kwargs):
            raise AssertionError("network must not be used")

        with self.assertRaises(ValueError):
            fetch_frozen_history("BTC-USDT-SWAP", "15m", 900000,
                                 pages=21, opener=forbidden)

    def test_empty_response_rejected(self):
        with self.assertRaises(ValueError):
            fetch_frozen_history("BTC-USDT-SWAP", "15m", 900000,
                                 opener=lambda *_args, **_kw:
                                 Response({"code": "0", "data": []}))

    def test_cursor_stall_rejected(self):
        with self.assertRaises(ValueError):
            fetch_frozen_history("BTC-USDT-SWAP", "15m", 900000, pages=2,
                                 opener=lambda *_args, **_kw:
                                 Response({"code": "0", "data": [row(900000)]}))

    def test_api_error_rejected(self):
        with self.assertRaises(ValueError):
            fetch_frozen_history("BTC-USDT-SWAP", "15m", 900000,
                                 opener=lambda *_args, **_kw:
                                 Response({"code": "500", "data": []}))

    def test_unconfirmed_candle_rejected(self):
        unconfirmed = row(900000)
        unconfirmed[8] = "0"
        with self.assertRaises(ValueError):
            fetch_frozen_history("BTC-USDT-SWAP", "15m", 900000,
                                 pages=1, opener=lambda *_args, **_kw:
                                 Response({"code": "0", "data": [unconfirmed]}))

    def test_overlapping_identical_page_rows_accepted(self):
        calls = []
        def opener(url, timeout):
            calls.append(url)
            if len(calls) == 1:
                return Response({"code": "0", "data": [row(1800000), row(900000)]})
            return Response({"code": "0", "data": [row(900000), row(0)]})
        data = fetch_frozen_history("BTC-USDT-SWAP", "15m", 900000,
                                    pages=2, opener=opener)
        self.assertEqual(len(data["candles"]), 3)

    def test_malformed_cursor_rejected(self):
        malformed = row(900000)
        malformed[0] = "not-a-timestamp"
        with self.assertRaises(ValueError):
            fetch_frozen_history("BTC-USDT-SWAP", "15m", 900000,
                                 pages=1, opener=lambda *_args, **_kw:
                                 Response({"code": "0", "data": [malformed]}))

    def test_invalid_timeframe_rejected(self):
        with self.assertRaises(ValueError):
            fetch_frozen_history("BTC-USDT-SWAP", "1W", 604800000,
                                 opener=lambda *_args, **_kw: None)


if __name__ == "__main__":
    unittest.main()
