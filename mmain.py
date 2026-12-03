"""
Binance USDⓈ-M USDT 永续合约 MACD 扫描（4H）
保留原 V2 策略逻辑，仅将 OKX 行情数据源切换为 Binance Futures 公共行情接口。
推送内容：
  1. 刚转色：之前连续同色很久，最近 1~3 根刚翻色
  2. 红柱 / 绿柱连续 >= 16 根，并按趋势延续 / 反弹 / 回调分组
  3. 过滤 24 小时成交额低于 100 万 USDT 的合约
仅读取公开行情，不会下单，不需要 Binance API Key。
"""
import os
import re
import sys
import time

import numpy as np
import pandas as pd
import requests
import urllib3

# ================= 配置（保持原 V2 参数）=================
BASE_URL = "https://fapi.binance.com"
BAR = "4h"
LIMIT = 300
MIN_CONSECUTIVE = 16
MIN_VOL_24H = 1_000_000
FLIP_MAX_AGE = 3
FLIP_MIN_PREV = 16
SHOW_PER_GROUP = 12
SLEEP = 0.2
# ========================================================

VERIFY_SSL = os.environ.get("NO_VERIFY_SSL") != "1"
if not VERIFY_SSL:
    urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

session = requests.Session()
session.headers.update({"User-Agent": "V2-MACD-Scanner/1.0"})


def api_get(path, params=None, retries=4):
    """Binance Futures 公共 GET 请求，处理限频和临时网络错误。"""
    last_err = None
    for attempt in range(retries):
        try:
            response = session.get(
                BASE_URL + path, params=params or {}, timeout=20, verify=VERIFY_SSL
            )
            if response.status_code in (418, 429):
                wait = min(3 + attempt * 3, 15)
                print(f"Binance 限频 HTTP {response.status_code}，等待 {wait} 秒")
                time.sleep(wait)
                continue
            response.raise_for_status()
            data = response.json()
            if isinstance(data, dict) and "code" in data and data["code"] < 0:
                last_err = f"Binance API {data.get('code')}: {data.get('msg')}"
                if data.get("code") in (-1003, -1008):
                    time.sleep(3 + attempt * 2)
                    continue
                break
            return data
        except Exception as exc:
            last_err = f"{type(exc).__name__}: {exc}"
            time.sleep(1 + attempt)
    raise RuntimeError(last_err or "Binance API 请求失败")


def get_instruments():
    """只取正在交易的 USDT 保证金 USDⓈ-M 永续合约。"""
    data = api_get("/fapi/v1/exchangeInfo")
    symbols = []
    for item in data.get("symbols", []):
        if (
            item.get("status") == "TRADING"
            and item.get("contractType") == "PERPETUAL"
            and item.get("quoteAsset") == "USDT"
            and item.get("marginAsset") == "USDT"
        ):
            symbols.append(item["symbol"])
    return symbols


def get_24h_quote_volumes():
    """一次性读取全市场 24 小时统计，quoteVolume 的单位为 USDT。"""
    data = api_get("/fapi/v1/ticker/24hr")
    return {
        item["symbol"]: float(item.get("quoteVolume") or 0)
        for item in data
        if item.get("symbol")
    }


def get_candles(symbol):
    """获取 4H K 线，只保留已经收盘的 K 线。"""
    try:
        raw = api_get("/fapi/v1/klines", {
            "symbol": symbol, "interval": BAR, "limit": LIMIT
        })
    except RuntimeError as exc:
        print(f"  [跳过] {symbol}: {exc}")
        return None

    now_ms = int(time.time() * 1000)
    raw = [row for row in raw if len(row) >= 12 and int(row[6]) <= now_ms]
    if len(raw) < 60:
        return None
    raw.sort(key=lambda row: int(row[0]))
    return pd.DataFrame({
        "close": [float(row[4]) for row in raw],
        "qvol": [float(row[7] or 0) for row in raw],
    })


def calculate_macd_hist(close, fast=12, slow=26, signal=9):
    ema_fast = close.ewm(span=fast, adjust=False).mean()
    ema_slow = close.ewm(span=slow, adjust=False).mean()
    macd_line = ema_fast - ema_slow
    signal_line = macd_line.ewm(span=signal, adjust=False).mean()
    return macd_line - signal_line


def streak_at(vals, end):
    sign = np.sign(vals[end])
    if sign == 0:
        return 0, 0
    count, index = 0, end
    while index >= 0 and np.sign(vals[index]) == sign:
        count += 1
        index -= 1
    return count, int(sign)


def trend_tag(sign, chg):
    if abs(chg) < 0.01:
        return "➖横盘"
    if sign > 0:
        return "📈上涨延续" if chg > 0 else "↩️下跌中反弹"
    return "📉下跌延续" if chg > 0 else "↩️上涨中回调"


def analyze(df, exact_vol_24h):
    close = df["close"].values
    q = df["qvol"].values
    hist = calculate_macd_hist(df["close"]).values
    n = len(hist)
    count, sign = streak_at(hist, n - 1)
    if sign == 0:
        return None

    # 24h 成交额采用 Binance 24hr ticker 的滚动24小时 quoteVolume；
    # 2天、3天成交额仍按已收盘4H K线 quote asset volume 累加。
    vol_24h = exact_vol_24h
    vol_2d = q[-12:].sum()
    vol_3d = q[-18:].sum()
    prev = q[-60:-18].sum()
    ratio = (vol_3d / 3) / (prev / 7) if prev > 0 else float("nan")
    info = {
        "count": count, "sign": sign, "vol_24h": vol_24h,
        "vol_2d": vol_2d, "vol_3d": vol_3d, "ratio": ratio,
        "low_vol": vol_24h < MIN_VOL_24H
    }

    if count >= MIN_CONSECUTIVE:
        chg = close[-1] / close[max(n - count - 1, 0)] - 1
        strength = np.abs(hist[-3:])
        if strength[2] > strength[1] > strength[0]:
            mom = "柱子放大"
        elif strength[2] < strength[1] < strength[0]:
            mom = "柱子缩短"
        else:
            mom = "柱子持平"
        info.update(kind="streak", change=chg, mom=mom, tag=trend_tag(sign, chg))
        return info

    if count <= FLIP_MAX_AGE and n > count:
        previous_count, _ = streak_at(hist, n - count - 1)
        if previous_count >= FLIP_MIN_PREV:
            chg = close[-1] / close[n - count - 1] - 1
            info.update(kind="flip", prev_count=previous_count, change=chg)
            return info
    return None


def fmt_usd(value):
    if value >= 1e8:
        return f"{value / 1e8:.2f}亿"
    if value >= 1e4:
        return f"{value / 1e4:.0f}万"
    return f"{value:.0f}"


def short(symbol):
    return symbol[:-4] if symbol.endswith("USDT") else symbol


def vol_text(result):
    ratio_text = "" if np.isnan(result["ratio"]) else f"（日均为前7天的{result['ratio']:.1f}倍）"
    return (
        f"成交额：近24小时 {fmt_usd(result['vol_24h'])}U，"
        f"近2天 {fmt_usd(result['vol_2d'])}U，近3天 {fmt_usd(result['vol_3d'])}U{ratio_text}"
    )


def streak_line(result):
    color = "红" if result["sign"] > 0 else "绿"
    return (
        f"- **{short(result['symbol'])}** {color}{result['count']}根｜"
        f"期间{result['change']:+.1%}｜{result['mom']}  \n"
        f"  {vol_text(result)}"
    )


def flip_line(result):
    now = "红" if result["sign"] > 0 else "绿"
    before = "绿" if result["sign"] > 0 else "红"
    direction = "转多" if result["sign"] > 0 else "转空"
    return (
        f"- **{short(result['symbol'])}** {before}{result['prev_count']}根后转{now}"
        f"（{direction}，已{result['count']}根）｜转色后{result['change']:+.1%}  \n"
        f"  {vol_text(result)}"
    )


GROUP_ORDER = [
    (1, "📈上涨延续"), (1, "↩️下跌中反弹"),
    (-1, "📉下跌延续"), (-1, "↩️上涨中回调"),
    (1, "➖横盘"), (-1, "➖横盘"),
]


def build_report(results, total, n_low):
    flips = sorted(
        [item for item in results if item["kind"] == "flip"],
        key=lambda item: -item["vol_3d"]
    )
    streaks = [item for item in results if item["kind"] == "streak"]
    n_red = sum(1 for item in streaks if item["sign"] > 0)
    n_green = len(streaks) - n_red

    parts = [
        f"Binance USDⓈ-M USDT永续｜共扫描 {total} 个合约｜"
        f"连续同色 ≥{MIN_CONSECUTIVE} 根：红 {n_red}、绿 {n_green}｜"
        f"成交额不足已过滤 {n_low} 个（滚动24小时 <{fmt_usd(MIN_VOL_24H)}U）"
    ]
    parts.append(f"## 🔄 刚转色（{len(flips)}）")
    parts.append("\n".join(flip_line(item) for item in flips[:SHOW_PER_GROUP]) if flips else "无")

    for sign, tag in GROUP_ORDER:
        group = sorted(
            [item for item in streaks if item["sign"] == sign and item["tag"] == tag],
            key=lambda item: -item["count"]
        )
        if not group:
            continue
        title = f"## {'🔴红柱' if sign > 0 else '🟢绿柱'} · {tag}（{len(group)}）"
        body = "\n".join(streak_line(item) for item in group[:SHOW_PER_GROUP])
        if len(group) > SHOW_PER_GROUP:
            body += f"\n\n另有 {len(group) - SHOW_PER_GROUP} 个未显示，见 Actions 日志"
        parts += [title, body]

    parts.append(
        "---\n"
        "**怎么看：** 倍数＞1 表示近期放量，＜1 表示缩量；"
        "柱子放大＝动能增强，缩短＝动能减弱；"
        "「反弹/回调」表示红绿柱与价格方向不一致，不是真正的趋势行情。\n\n"
        "仅为技术形态筛选，不构成投资建议。"
    )
    return "\n\n".join(parts), len(flips), n_red, n_green


def push(title, description):
    """Server酱推送；兼容 SCT 和 sctp 两种 SendKey。"""
    key = os.environ.get("SERVERCHAN_KEY", "").strip()
    if not key:
        print("未设置 SERVERCHAN_KEY，跳过推送")
        return
    match = re.match(r"sctp(\d+)t", key)
    url = (
        f"https://{match.group(1)}.push.ft07.com/send/{key}.send"
        if match else f"https://sctapi.ftqq.com/{key}.send"
    )
    try:
        response = requests.post(
            url, json={"title": title[:30], "desp": description[:30000]}, timeout=20
        )
        print("推送结果:", response.status_code, response.text[:200])
        response.raise_for_status()
    except Exception as exc:
        print("推送失败:", exc)


def main():
    print("获取 Binance USDⓈ-M USDT 永续合约列表...")
    try:
        instruments = get_instruments()
        volumes_24h = get_24h_quote_volumes()
    except Exception as exc:
        push("Binance扫描失败", f"获取合约或24小时行情失败：{exc}")
        print("获取 Binance 行情失败:", exc)
        sys.exit(1)

    instruments = [symbol for symbol in instruments if symbol in volumes_24h]
    total = len(instruments)
    print(f"共 {total} 个可交易USDT永续合约，开始扫描（{BAR}）")

    results, low_vol, failed = [], [], 0
    for index, symbol in enumerate(instruments, 1):
        if volumes_24h[symbol] < MIN_VOL_24H:
            low_vol.append(symbol)
            continue

        df = get_candles(symbol)
        if df is None:
            failed += 1
        else:
            result = analyze(df, volumes_24h[symbol])
            if result:
                result["symbol"] = symbol
                results.append(result)
                kind = "转色" if result["kind"] == "flip" else "连续"
                print(
                    f"[{index}/{total}] {symbol} {kind} {result['count']}根 "
                    f"{'红' if result['sign'] > 0 else '绿'} "
                    f"24h成交额 {fmt_usd(result['vol_24h'])}U"
                )
        time.sleep(SLEEP)

    if failed > max(1, total * 0.3):
        push("Binance扫描异常", f"{total} 个合约里有 {failed} 个K线获取失败，结果不可靠。")
        print("失败过多，退出")
        sys.exit(1)

    global SHOW_PER_GROUP
    keep = SHOW_PER_GROUP
    SHOW_PER_GROUP = 10 ** 6
    full_report, _, _, _ = build_report(results, total, len(low_vol))
    print("\n" + full_report)
    if low_vol:
        print("\n被24小时成交额过滤的合约数量：", len(low_vol))
    SHOW_PER_GROUP = keep

    report, n_flip, n_red, n_green = build_report(results, total, len(low_vol))
    if not results:
        print(
            f"没有符合推送条件的信号（滚动24小时成交额必须 ≥ "
            f"{fmt_usd(MIN_VOL_24H)}U）。本次不发送微信推送。"
        )
        return
    push(f"Binance MACD 转色{n_flip} 红{n_red} 绿{n_green}", report)


if __name__ == "__main__":
    main()
