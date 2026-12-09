"""Hyperliquid MAINNET public info API (no keys). Retries, then raises.

A failed call raises: it never returns an empty list that could be read as
"no funding happened" or "no position worth marking".
"""
import time

import requests

URL = "https://api.hyperliquid.xyz/info"
HOUR = 3_600_000


def post(body, tries=4):
    last = None
    for i in range(tries):
        try:
            r = requests.post(URL, json=body, timeout=(5, 20))
            r.raise_for_status()
            return r.json()
        except (requests.RequestException, ValueError) as e:
            last = e
            time.sleep(min(2 ** i, 10))
    raise RuntimeError(f"HL info {body.get('type')} failed after {tries} tries: {last}")


def l2book(coin):
    b = post({"type": "l2Book", "coin": coin})
    if not b or not b.get("levels") or len(b["levels"]) != 2:
        raise RuntimeError(f"{coin}: malformed l2Book")
    return b


def mids(tries=4):
    return post({"type": "allMids"}, tries=tries)


def sz_decimals():
    return {u["name"]: int(u["szDecimals"]) for u in post({"type": "meta"})["universe"]}


def funding_history(coin, start_ms, end_ms):
    """All funding records with start_ms < time <= end_ms, paginated."""
    out, cursor = [], start_ms + 1
    while cursor <= end_ms:
        page = post({"type": "fundingHistory", "coin": coin,
                     "startTime": cursor, "endTime": end_ms})
        if not page:
            break
        out.extend(r for r in page if start_ms < r["time"] <= end_ms)
        nxt = max(r["time"] for r in page) + 1
        if nxt <= cursor:
            break
        cursor = nxt
    return out


def hourly_opens(coin, start_ms, end_ms):
    """{hour_ms: open price str} for 1h candles opening in [start_ms, end_ms]."""
    out, cursor = {}, start_ms - start_ms % HOUR
    while cursor <= end_ms:
        page = post({"type": "candleSnapshot", "req": {
            "coin": coin, "interval": "1h", "startTime": cursor, "endTime": end_ms}})
        if not page:
            break
        for c in page:
            out[int(c["t"])] = c["o"]
        nxt = max(int(c["t"]) for c in page) + HOUR
        if nxt <= cursor:
            break
        cursor = nxt
    return out
