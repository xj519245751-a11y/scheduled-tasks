#!/usr/bin/env python3
"""Read-only Binance USDⓈ-M public API smoke test. No credentials or orders."""
import requests
import ccxt

BASE = "https://fapi.binance.com"
s = requests.Session()
s.headers["User-Agent"] = "binance-public-smoke-test/1.0"

def get(path, params=None):
    r = s.get(BASE + path, params=params, timeout=20)
    r.raise_for_status()
    return r.json()

def main():
    info = get("/fapi/v1/exchangeInfo")
    contracts = [x for x in info["symbols"] if x.get("symbol") == "BTCUSDT"
                 and x.get("status") == "TRADING"
                 and x.get("contractType") == "PERPETUAL"]
    assert contracts, "BTCUSDT USDT perpetual not found"
    ticker = get("/fapi/v1/ticker/24hr", {"symbol": "BTCUSDT"})
    turnover = float(ticker["quoteVolume"])
    assert turnover > 0, "BTCUSDT quoteVolume is empty"
    candles = get("/fapi/v1/klines", {"symbol": "BTCUSDT", "interval": "4h", "limit": 60})
    assert len(candles) >= 60, f"Expected 60 candles, got {len(candles)}"
    assert all(len(row) >= 8 for row in candles), "Kline row missing quote asset volume"
    print(f"REST OK: BTCUSDT 24h quoteVolume={turnover:.2f} USDT; 4h candles={len(candles)}")

    ex = ccxt.binanceusdm({"enableRateLimit": True, "timeout": 20000})
    markets = ex.load_markets()
    market = markets.get("BTC/USDT:USDT")
    assert market and market.get("swap"), "CCXT BTC/USDT:USDT swap market missing"
    t = ex.fetch_ticker("BTC/USDT:USDT")
    assert t.get("quoteVolume") is not None and float(t["quoteVolume"]) > 0, "CCXT quoteVolume missing"
    o = ex.fetch_ohlcv("BTC/USDT:USDT", timeframe="4h", limit=60)
    assert len(o) >= 60, f"CCXT expected 60 candles, got {len(o)}"
    print(f"CCXT OK: quoteVolume={float(t['quoteVolume']):.2f}; 4h candles={len(o)}")
    print("PASS: public market-data smoke test only; no trading or push.")

if __name__ == "__main__":
    main()
