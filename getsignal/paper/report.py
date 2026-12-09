"""Daily owner report: the first draft of the statement, from the ledger only.

Every number here is recomputed from the hash-chained events. If the chain
does not verify, the report says so INSTEAD of printing numbers: a figure
from a broken ledger is worse than no figure.

    python -m getsignal.paper.report            # print
"""
import html
import os
from decimal import Decimal

from getsignal.ledger import Ledger, verify
from getsignal.paper.book import project
from getsignal.paper.fills import D

NAMES_FA = {"G": "جریان خرید تهاجمی", "H": "خلاف جهت جمعیت"}


def summarize(path):
    ok, n, head, problem = verify(path)
    out = {"book": os.path.basename(path).split(".")[0], "ok": ok, "events": n,
           "head": head, "problem": problem}
    if not ok:
        return out
    evs = list(Ledger(path).events())
    st = project(evs)
    nav0 = D(st.genesis["nav0"])
    marks = [(e["data"]["date"], D(e["data"]["nav"])) for e in evs if e["type"] == "NavMark"]
    peak, maxdd = nav0, Decimal(0)
    for _, v in marks:
        peak = max(peak, v)
        maxdd = min(maxdd, v / peak - 1)
    fills = [e["data"] for e in evs if e["type"] == "Fill"]
    sigs = [e["data"] for e in evs if e["type"] == "SignalEmitted"]
    pos = st.positions()
    out.update({
        "nav0": nav0,
        "start_ms": st.genesis["start_ms"],
        "last_mark": marks[-1] if marks else None,
        "ret": (marks[-1][1] / nav0 - 1) if marks else None,
        "day": (marks[-1][1] / marks[-2][1] - 1) if len(marks) >= 2 else None,
        "maxdd": maxdd,
        "fees": -sum((D(f["fee"]) for f in fills), Decimal(0)),
        "funding": sum((D(e["data"]["total"]) for e in evs if e["type"] == "FundingPaid"), Decimal(0)),
        "turnover": sum((D(f["notional"]) for f in fills), Decimal(0)),
        "floored": sum(1 for f in fills if f["floor_applied"]),
        "n_fills": len(fills),
        "cash": st.cash,
        "positions": pos,
        "longs": sum(1 for s in pos.values() if s > 0),
        "shorts": sum(1 for s in pos.values() if s < 0),
        "last_plan": sigs[-1] if sigs else None,
        "pending": st.incomplete(sigs[-1]["decision_bar"]) if sigs else [],
        "notes": [e["data"] for e in evs if e["type"] == "Note"][-3:],
    })
    return out


def _pct(x):
    return "—" if x is None else f"{x * 100:+.2f}%"


def _usd(x):
    return f"{x:+,.2f}"


def text(summaries, today):
    lines = [f"📒 <b>دفتر کاغذی</b>  ·  {today}", ""]
    for s in summaries:
        b = s["book"]
        lines.append(f"<b>{b}</b>  ·  {NAMES_FA.get(b, b)}")
        if not s["ok"]:
            lines += ["⛔️ زنجیره دفتر سالم نیست", f"<pre>{html.escape(str(s['problem']))}</pre>", ""]
            continue
        mark = s["last_mark"]
        plan = s["last_plan"]
        rows = [
            ("NAV", f"{mark[1]:,.2f}  ({mark[0]})" if mark else "no mark yet"),
            ("Return", _pct(s["ret"])),
            ("Max DD", _pct(s["maxdd"])),
            ("Positions", f"{s['longs']}L / {s['shorts']}S"),
            ("Fees", _usd(s["fees"])),
            ("Funding", _usd(s["funding"])),
            ("Turnover", f"{s['turnover']:,.0f}"),
            ("Fills", f"{s['n_fills']}  (floor {s['floored']})"),
            ("Last plan", f"{plan['decision_bar']}  {len(plan['orders'])} orders" if plan else "none yet"),
            ("Chain", f"ok  ·  {s['events']} events"),
            ("Head", f"{s['head'][:10]}…{s['head'][-6:]}"),
        ]
        if s["pending"]:
            rows.append(("UNFILLED", ", ".join(s["pending"])))
        lines.append("<pre>" + "\n".join(f"{k:<10} {v}" for k, v in rows) + "</pre>")
        for nt in s["notes"]:
            lines.append(f"<pre>note: {html.escape(nt.get('kind', ''))} {html.escape(', '.join(nt.get('dates', [])))}</pre>")
        lines.append("")
    lines += ["کاغذی است، روی قیمت و دفتر سفارش واقعی مین نت.",
              "هیچ پول واقعی درگیر نیست."]
    return "\n".join(lines)


def main():
    import time
    from getsignal.paper.run import DATA_DIR, BOOKS
    paths = [os.path.join(DATA_DIR, f"{b}.jsonl") for b in BOOKS]
    sums = [summarize(p) for p in paths if os.path.exists(p)]
    return text(sums, time.strftime("%Y-%m-%d", time.gmtime())) if sums else "📒 no paper ledgers yet"


if __name__ == "__main__":
    print(main())
