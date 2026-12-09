"""Paper fills: walk the REAL Hyperliquid order book, never kinder than the lab.

A market order is filled level by level against the visible book at the
moment of execution (l2Book snapshot, 20 levels a side). The price charged
is the worse of:
  * the walked VWAP, and
  * mid moved by SLIP_FLOOR -- the lab's cost model (engine.SLIP_IN).
The research was judged with fee + SLIP_IN on every unit of turnover, so a
paper result must never pay less than that, even when the book is thin
enough to look cheaper. Both prices are recorded so the floor is visible.

If the order is larger than the visible depth, the rest is charged at the
worst visible level plus DEPTH_PENALTY, and flagged. All arithmetic is
Decimal: these numbers go into the hash-chained ledger as strings.
"""
from decimal import Decimal, ROUND_DOWN

FEE = Decimal("0.00045")          # Hyperliquid base taker fee == lab engine.FEE
SLIP_FLOOR = Decimal("0.0003")    # == lab engine.SLIP_IN
DEPTH_PENALTY = Decimal("0.005")  # beyond the visible book: worst level +0.5%
PX_Q = Decimal("0.00000001")
USD_Q = Decimal("0.000001")


def D(x):
    return x if isinstance(x, Decimal) else Decimal(str(x))


def round_size(sz, sz_decimals):
    """Toward zero, to the venue's size step: never trade more than asked."""
    q = Decimal(1).scaleb(-sz_decimals)
    return D(sz).quantize(q, rounding=ROUND_DOWN)


def walk(book, side, size):
    """Walk `book` (HL l2Book dict) for a market order.

    side 'B' buys from the asks, 'A' sells into the bids. size > 0 in coins.
    Returns dict: vwap, mid, levels_used [[px, sz]], depth_exhausted.
    """
    size = D(size)
    if size <= 0:
        raise ValueError("size must be positive")
    bids, asks = book["levels"]
    if not bids or not asks:
        raise ValueError("empty side in book")
    mid = (D(bids[0]["px"]) + D(asks[0]["px"])) / 2
    levels = asks if side == "B" else bids
    left, cost, used = size, Decimal(0), []
    for lv in levels:
        take = min(left, D(lv["sz"]))
        if take <= 0:
            continue
        cost += take * D(lv["px"])
        used.append([lv["px"], str(take)])
        left -= take
        if left == 0:
            break
    exhausted = left > 0
    if exhausted:
        worst = D(levels[-1]["px"])
        pen = worst * (1 + DEPTH_PENALTY) if side == "B" else worst * (1 - DEPTH_PENALTY)
        cost += left * pen
        used.append([str(pen.quantize(PX_Q)), str(left)])
    return {"vwap": cost / size, "mid": mid, "levels_used": used,
            "depth_exhausted": exhausted}


def fill(book, side, size, fee=FEE, floor=SLIP_FLOOR):
    """Price a paper market order. Returns the Fill event payload pieces."""
    w = walk(book, side, size)
    floored = w["mid"] * (1 + floor) if side == "B" else w["mid"] * (1 - floor)
    if side == "B":
        charged = max(w["vwap"], floored)
    else:
        charged = min(w["vwap"], floored)
    size = D(size)
    notional = size * charged
    return {
        "side": side,
        "sz": str(size),
        "mid": str(w["mid"].quantize(PX_Q)),
        "walk_px": str(w["vwap"].quantize(PX_Q)),
        "charged_px": str(charged.quantize(PX_Q)),
        "floor_applied": charged != w["vwap"],
        "notional": str(notional.quantize(USD_Q)),
        "fee": str((notional * fee).quantize(USD_Q)),
        "levels_used": w["levels_used"],
        "depth_exhausted": w["depth_exhausted"],
        "book_time": int(book.get("time", 0)),
    }
