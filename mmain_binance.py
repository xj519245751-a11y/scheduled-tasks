#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""V2 MACD scanner adapted for Binance USDⓈ-M USDT perpetuals.
Keeps the V2 4h MACD histogram streak/flip rules and 1,000,000 USDT
24h quote-turnover hard floor. Public market data only; no order endpoints.
"""
import os, time, sys, re
import numpy as np
import pandas as pd
import requests

BASE = "https://fapi.binance.com"
BAR = "4h"
LIMIT = 300
MIN_CONSECUTIVE = 16
MIN_VOL_24H = 1_000_000
FLIP_MAX_AGE = 3
FLIP_MIN_PREV = 16
SHOW_PER_GROUP = 12
SLEEP = 0.12
session = requests.Session()
session.headers.update({"User-Agent": "V2-Binance-USDM-Scanner/1.0"})

def get(path, params=None, retries=4):
    last = None
    for attempt in range(retries):
        try:
            r = session.get(BASE + path, params=params, timeout=20)
            r.raise_for_status()
            return r.json()
        except Exception as exc:
            last = exc
            time.sleep(1 + attempt)
    raise RuntimeError(f"Binance API request failed: {last}")

def get_symbols():
    info = get("/fapi/v1/exchangeInfo")
    return [x["symbol"] for x in info.get("symbols", [])
            if x.get("status") == "TRADING"
            and x.get("contractType") == "PERPETUAL"
            and x.get("quoteAsset") == "USDT"
            and x.get("marginAsset") == "USDT"]

def get_tickers():
    rows = get("/fapi/v1/ticker/24hr")
    return {x["symbol"]: x for x in rows if "symbol" in x}

def get_candles(symbol):
    rows = get("/fapi/v1/klines", {"symbol": symbol, "interval": BAR, "limit": LIMIT})
    now_ms = int(time.time() * 1000)
    rows = [x for x in rows if int(x[6]) < now_ms]
    if len(rows) < 60:
        return None
    rows.sort(key=lambda x: int(x[0]))
    return pd.DataFrame({
        "close": [float(x[4]) for x in rows],
        "qvol": [float(x[7]) for x in rows],
    })

def calculate_macd_hist(close, fast=12, slow=26, signal=9):
    fast_ema = close.ewm(span=fast, adjust=False).mean()
    slow_ema = close.ewm(span=slow, adjust=False).mean()
    dif = fast_ema - slow_ema
    dea = dif.ewm(span=signal, adjust=False).mean()
    return dif - dea

def streak_at(vals, end):
    sign = np.sign(vals[end])
    if sign == 0:
        return 0, 0
    count, i = 0, end
    while i >= 0 and np.sign(vals[i]) == sign:
        count += 1
        i -= 1
    return count, int(sign)

def trend_tag(sign, chg):
    if abs(chg) < 0.0001:
        return "➖横盘"
    if sign > 0:
        return "📈上涨延续" if chg > 0 else "↩️下跌中反弹"
    return "📉下跌延续" if chg < 0 else "↩️上涨中回调"

def analyze(df):
    close, q = df["close"].values, df["qvol"].values
    hist = calculate_macd_hist(df["close"]).values
    n = len(hist)
    count, sign = streak_at(hist, n - 1)
    if sign == 0:
        return None
    vol_24h, vol_2d, vol_3d = q[-6:].sum(), q[-12:].sum(), q[-18:].sum()
    prev = q[-60:-18].sum()
    ratio = (vol_3d / 3) / (prev / 7) if prev > 0 else float("nan")
    info = {"count": count, "sign": sign, "vol_24h": vol_24h,
            "vol_2d": vol_2d, "vol_3d": vol_3d, "ratio": ratio,
            "low_vol": vol_24h < MIN_VOL_24H}
    if count >= MIN_CONSECUTIVE:
        chg = close[-1] / close[max(n - count - 1, 0)] - 1
        a = np.abs(hist[-3:])
        mom = "柱子放大" if a[2] > a[1] > a[0] else ("柱子缩短" if a[2] < a[1] < a[0] else "柱子持平")
        info.update(kind="streak", change=chg, mom=mom, tag=trend_tag(sign, chg))
        return info
    if count <= FLIP_MAX_AGE and n > count:
        pc, _ = streak_at(hist, n - count - 1)
        if pc >= FLIP_MIN_PREV:
            chg = close[-1] / close[n - count - 1] - 1
            info.update(kind="flip", prev_count=pc, change=chg)
            return info
    return None

def fmt_usd(x):
    return f"{x/1e8:.2f}亿" if x >= 1e8 else (f"{x/1e4:.0f}万" if x >= 1e4 else f"{x:.0f}")

def short(symbol):
    return symbol[:-4] if symbol.endswith("USDT") else symbol

def vol_text(r):
    ratio = "" if np.isnan(r["ratio"]) else f"（近3日日均为前7天的{r['ratio']:.1f}倍）"
    return f"近24小时 {fmt_usd(r['vol_24h'])}U，近2天 {fmt_usd(r['vol_2d'])}U，近3天 {fmt_usd(r['vol_3d'])}U{ratio}"

def build_report(results, total, n_low, failed):
    flips = sorted([x for x in results if x["kind"] == "flip"], key=lambda x: -x["vol_3d"])
    streaks = [x for x in results if x["kind"] == "streak"]
    n_red = sum(1 for x in streaks if x["sign"] > 0)
    n_green = len(streaks) - n_red
    parts = [f"平台：Binance USDⓈ-M USDT永续｜扫描合约 {total}｜数据失败 {failed}｜24h成交额不足过滤 {n_low}（门槛 {fmt_usd(MIN_VOL_24H)}U）",
             f"## 🔄 刚转色（{len(flips)}）"]
    parts.append("\n".join(f"- **{short(x['symbol'])}** {'转红/转多' if x['sign']>0 else '转绿/转空'}｜前序连续{x['prev_count']}根｜转色后{x['count']}根｜{x['change']:+.1%}\n  {vol_text(x)}" for x in flips[:SHOW_PER_GROUP]) or "无")
    groups = [(1,"📈上涨延续"),(1,"↩️下跌中反弹"),(-1,"📉下跌延续"),(-1,"↩️上涨中回调"),(1,"➖横盘"),(-1,"➖横盘")]
    for sign, tag in groups:
        group = sorted([x for x in streaks if x["sign"]==sign and x["tag"]==tag], key=lambda x:-x["count"])
        if group:
            parts.append(f"## {'🔴红柱' if sign>0 else '🟢绿柱'} · {tag}（{len(group)}）")
            parts.append("\n".join(f"- **{short(x['symbol'])}** {x['count']}根｜期间{x['change']:+.1%}｜{x['mom']}\n  {vol_text(x)}" for x in group[:SHOW_PER_GROUP]))
    parts.append("仅为技术形态筛选，不构成投资建议；只读取公开行情，不执行交易。")
    return "\n\n".join(parts), len(flips), n_red, n_green

def build_full_log_report(results, total, n_low, failed):
    """Return an uncapped report for Actions-log parsing; restore push limit."""
    global SHOW_PER_GROUP
    keep = SHOW_PER_GROUP
    try:
        SHOW_PER_GROUP = 10 ** 6
        return build_report(results, total, n_low, failed)[0]
    finally:
        SHOW_PER_GROUP = keep


def push(title, body):
    key = os.environ.get("SERVERCHAN_KEY_2", "").strip()
    if not key:
        raise RuntimeError("缺少 SERVERCHAN_KEY_2；为避免静默漏推，本轮判定失败。")
    m = re.match(r"sctp(\d+)t", key)
    url = f"https://{m.group(1)}.push.ft07.com/send/{key}.send" if m else f"https://sctapi.ftqq.com/{key}.send"
    response = session.post(url, json={"title": title[:30], "desp": body[:30000]}, timeout=25)
    response.raise_for_status()
    result = response.json()
    print("Server酱响应：", result)
    if str(result.get("code")) not in ("0", "200"):
        raise RuntimeError("Server酱未确认推送成功")
    return True

def main():
    print("获取 Binance USDⓈ-M USDT 永续合约...")
    symbols = get_symbols()
    tickers = get_tickers()
    candidates = []
    n_low = 0
    for symbol in symbols:
        ticker = tickers.get(symbol)
        if not ticker:
            continue
        try:
            turnover = float(ticker.get("quoteVolume") or 0)
        except (TypeError, ValueError):
            turnover = 0
        if turnover >= MIN_VOL_24H:
            candidates.append((turnover, symbol))
        else:
            n_low += 1
    candidates.sort(reverse=True)
    print(f"合约总数：{len(symbols)}；24h成交额达标：{len(candidates)}")
    results, failed = [], 0
    for i, (_, symbol) in enumerate(candidates, 1):
        try:
            df = get_candles(symbol)
            if df is None:
                failed += 1
            else:
                row = analyze(df)
                if row and not row["low_vol"]:
                    row["symbol"] = symbol
                    results.append(row)
                    print(f"[{i}/{len(candidates)}] {symbol} {row['kind']} {row['count']}根")
        except Exception as exc:
            failed += 1
            print(f"[跳过] {symbol}: {exc}")
        time.sleep(SLEEP)
    if candidates and failed > len(candidates) * 0.3:
        raise RuntimeError(f"Binance数据失败比例过高：{failed}/{len(candidates)}，本轮不推送")
    # Keep the WeChat message concise, but print every qualifying signal
    # to the Actions log so the daily V2/V4 intersection parser sees all rows.
    report, flips, red, green = build_report(results, len(symbols), n_low, failed)
    full_log_report = build_full_log_report(results, len(symbols), n_low, failed)
    print(full_log_report)
    push(f"Binance V2 MACD 转色{flips} 红{red} 绿{green}", report)

if __name__ == "__main__":
    main()
