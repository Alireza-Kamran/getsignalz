"""Paper book state is a PROJECTION of its ledger. There is no other state.

Replaying the hash-chained events reproduces cash, positions, the funding
cursor and which rebalances are done. A separate state file could drift
from the ledger and the statement would then describe a book that never
existed; with a projection the ledger is the only truth there is.

Accounting (linear USDC perps, no margin modelled):
    buy  sz at px :  cash -= sz * px ; cash -= fee
    sell sz at px :  cash += sz * px ; cash -= fee
    funding       :  cash -= position * px * rate    (longs pay a positive rate)
    NAV           =  cash + sum(position * mark)
"""
from decimal import Decimal

from getsignal.paper.fills import D, USD_Q


class BookState:
    def __init__(self):
        self.genesis = None
        self.cash = Decimal(0)
        self.pos = {}
        self.funding_to_ms = None
        self.signals = {}          # decision_bar -> SignalEmitted data
        self.filled = {}           # decision_bar -> {coin}
        self.nav_dates = set()
        self.n = 0
        self.head = None

    def positions(self):
        return {c: s for c, s in self.pos.items() if s != 0}

    def nav(self, prices):
        missing = [c for c in self.positions() if c not in prices]
        if missing:
            raise KeyError(f"no price for open positions: {missing}")
        return self.cash + sum(s * D(prices[c]) for c, s in self.positions().items())

    def incomplete(self, bar):
        """Coins a recorded rebalance planned but has not filled (crash resume)."""
        sig = self.signals.get(bar)
        if not sig:
            return []
        done = self.filled.get(bar, set())
        return [c for c in sig["orders"] if c not in done]


def project(events):
    st = BookState()
    for ev in events:
        t, d = ev["type"], ev["data"]
        if t == "Genesis":
            st.genesis = d
            st.cash = D(d["nav0"])
            st.funding_to_ms = d["start_ms"]
        elif t == "Fill":
            sz = D(d["sz"]) if d["side"] == "B" else -D(d["sz"])
            st.pos[d["coin"]] = st.pos.get(d["coin"], Decimal(0)) + sz
            st.cash -= sz * D(d["charged_px"])
            st.cash -= D(d["fee"])
            st.filled.setdefault(d["decision_bar"], set()).add(d["coin"])
        elif t == "FundingPaid":
            st.cash += D(d["total"])
            st.funding_to_ms = d["to_ms"]
        elif t == "SignalEmitted":
            st.signals[d["decision_bar"]] = d
        elif t == "NavMark":
            st.nav_dates.add(d["date"])
        st.n += 1
        st.head = ev["hash"]
    return st


def funding_amounts(positions, records, prices_at):
    """Cash change from hourly funding.

    positions  {coin: Decimal size}, constant over the window (positions only
               change inside a run, after its funding cut-off)
    records    {coin: [{"time": ms, "fundingRate": str}, ...]}
    prices_at  {coin: {hour_ms: price}}  price at the funding hour
    Returns ({coin: {"sz","amount","hours"}}, total Decimal).
    """
    by_coin, total = {}, Decimal(0)
    for coin, sz in positions.items():
        amt, hours = Decimal(0), 0
        for r in records.get(coin, []):
            hour = r["time"] - r["time"] % 3_600_000
            px = prices_at.get(coin, {}).get(hour)
            if px is None:
                raise KeyError(f"{coin}: no price for funding hour {hour}")
            amt -= sz * D(px) * D(r["fundingRate"])
            hours += 1
        if hours:
            amt = amt.quantize(USD_Q)
            by_coin[coin] = {"sz": str(sz), "amount": str(amt), "hours": hours}
            total += amt
    return by_coin, total.quantize(USD_Q)
