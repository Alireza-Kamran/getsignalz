"""Channel texts for the paper books, and the one function that posts them.

Every figure comes from report.summarize(), i.e. from a ledger whose hash
chain verified. A book whose chain does not verify is shown as broken and
gets no numbers. House rules from brand.py: Persian and English never share
a line, figures sit in <pre> blocks, no ZWNJ.

Used by the bot (tracker / review), which holds the channel token. The
paper engine itself never talks to Telegram.
"""
import hashlib
import json
import os
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import brand
from getsignal.ledger import Ledger, verify
from getsignal.paper import report
from getsignal.paper.book import project
from getsignal.paper.fills import D

BOOKS = ("G", "H")
PAPER_FA = "آزمایشی است، روی قیمت واقعی بازار"
PAPER_EN = "Paper, on live market prices"


def ledger_dir():
    return os.environ.get("GETSIGNAL_PAPER", "/srv/getsignal-data/paper")


def summaries(dir_=None):
    d = dir_ or ledger_dir()
    out = []
    for b in BOOKS:
        p = os.path.join(d, f"{b}.jsonl")
        if os.path.exists(p):
            out.append(report.summarize(p))
    return out


def _pct(x):
    return "—" if x is None else f"{x * 100:+.2f}%"


def _dd(x):
    return "—" if x is None else f"{x * 100:.2f}%"


def _grid(rows, books):
    """<pre> table: one column per book, headed by its product name."""
    names = [brand.strategy_name(b) for b in books]
    w0 = max(len(r[0]) for r in rows)
    cw = max(10, *(len(n) + 1 for n in names), *(len(v) + 1 for r in rows for v in r[1:]))
    head = " " * w0 + "".join(n.rjust(cw) for n in names)
    body = "\n".join(r[0].ljust(w0) + "".join(v.rjust(cw) for v in r[1:]) for r in rows)
    return f"<pre>{head}\n{body}</pre>"


def next_rebalance(now):
    """Next Thursday 00:10 UTC strictly after `now` (the engine's run time)."""
    d = now.replace(hour=0, minute=10, second=0, microsecond=0)
    while d.weekday() != 3 or d <= now:
        d += timedelta(days=1)
    return d


def _books_block(sums):
    good = [s for s in sums if s["ok"]]
    bad = [s for s in sums if not s["ok"]]
    out = []
    if good:
        rows = [
            ("NAV", *[f"{s['last_mark'][1]:,.0f}" if s["last_mark"] else f"{s['nav0']:,.0f}" for s in good]),
            ("Return", *[_pct(s["ret"]) if s["ret"] is not None else "+0.00%" for s in good]),
            ("Max DD", *[_dd(s["maxdd"]) for s in good]),
            ("Open", *[f"{s['longs']}L {s['shorts']}S" for s in good]),
        ]
        out.append(_grid(rows, [s["book"] for s in good]))
    for s in bad:
        out.append(f"⛔️ <b>{brand.strategy_name(s['book'])}</b>  ledger check failed")
    return "\n".join(out)


def dashboard_section(sums, now):
    """The paper part of the pinned dashboard."""
    lines = ["📝 <b>دفترهای آزمایشی</b>", "📝 <b>Paper books</b>"]
    if not sums:
        return "\n".join(lines + ["<pre>starting</pre>"])
    lines.append(_books_block(sums))
    lines += [PAPER_FA, "و هیچ پول واقعی درگیر نیست", PAPER_EN, "No real money involved"]
    good = [s for s in sums if s["ok"]]
    start = min(s["start_ms"] for s in good) if good else None
    meta = []
    if start:
        meta.append(("Since", datetime.fromtimestamp(start / 1000, timezone.utc).strftime("%d %b %Y")))
    meta.append(("Rebalance", "weekly, Thu 00:10 UTC"))
    meta.append(("Next", next_rebalance(now).strftime("%a %d %b")))
    if good:
        meta.append(("Ledger", "  ".join(f"{s['book']} {s['head'][:8]}" for s in good)))
    lines.append(brand.numeric_block(meta))
    return "\n".join(lines)


def daily_section(sums):
    """The paper part of the nightly report: official 00:00 UTC marks only."""
    lines = ["📝 <b>دفترهای آزمایشی</b>", "📝 <b>Paper books</b>"]
    good = [s for s in sums if s["ok"] and s["last_mark"]]
    if not good:
        lines += ["اولین ارزش گذاری ساعت ۰۰:۰۰ است", "First valuation at 00:00 UTC"]
        return "\n".join(lines + [_books_block(sums)] if sums else lines)
    rows = [
        ("Day", *[_pct(s["day"]) for s in good]),
        ("Total", *[_pct(s["ret"]) for s in good]),
        ("NAV", *[f"{s['last_mark'][1]:,.2f}" for s in good]),
        ("Max DD", *[_dd(s["maxdd"]) for s in good]),
    ]
    lines.append(_grid(rows, [s["book"] for s in good]))
    marked = datetime.strptime(max(s["last_mark"][0] for s in good), "%Y-%m-%d")
    lines.append(f"<i>Marked {marked:%d %b %Y} · 00:00 UTC</i>")
    return "\n".join(lines)


def basket_post(book, week, sig, sig_hash, opened, week_ret, closed):
    """One weekly basket: posted when the rebalance is filled, edited daily,
    finalised when the next rebalance replaces it."""
    name = brand.strategy_name(book)
    longs = sorted(c for c, w in sig["weights"].items() if D(w) > 0)
    shorts = sorted(c for c, w in sig["weights"].items() if D(w) < 0)
    each = {abs(D(w)) for w in sig["weights"].values()}
    size = (D(sig["nav"]) * max(each)) if each else Decimal(0)
    grid = ["LONG      SHORT"] + [
        f"{(longs[i] if i < len(longs) else ''):<10}{(shorts[i] if i < len(shorts) else '')}"
        for i in range(max(len(longs), len(shorts)))]
    if closed:
        mark = "✅" if week_ret >= 0 else "❌"
        status = [f"{mark} <b>هفته بسته شد</b>", f"{mark} <b>Week closed</b>"]
        wk = f"{_pct(week_ret)}   final"
    else:
        status = ["🟢 <b>هفته جاری</b>", "🟢 <b>Week in progress</b>"]
        wk = f"{_pct(week_ret)}   live" if week_ret is not None else "—   from the first mark"
    return "\n".join([
        brand.mark_line(f"{name} W{week}"),
        "",
        "📝 <b>سبد هفتگی آزمایشی</b>",
        "📝 <b>Weekly paper basket</b>",
        "",
        *status,
        brand.rule(),
        f"<b>{name}</b>  ·  W{week}  ·  {opened}",
        "<pre>" + "\n".join(grid) + "</pre>",
        brand.numeric_block([
            ("Size", f"${size:,.0f} per coin"),
            ("Week", wk),
        ]),
        "فقط آزمایشی است و توصیه مالی نیست",
        "Paper only. Not financial advice.",
        f"<code>decision {sig_hash[:16]}</code>",
    ])


def baskets(path):
    """-> [(key, text, is_latest)] for every fully filled decision in a ledger."""
    ok = verify(path)[0]
    if not ok:
        return []
    evs = list(Ledger(path).events())
    st = project(evs)
    book = st.genesis["book"]
    sigs = [e for e in evs if e["type"] == "SignalEmitted"]
    marks = [e for e in evs if e["type"] == "NavMark"]
    out = []
    for i, e in enumerate(sigs):
        sig = e["data"]
        bar = sig["decision_bar"]
        if st.incomplete(bar):
            continue                                  # still executing
        nav_open = D(sig["nav"])
        if i + 1 < len(sigs):
            week_ret, closed = D(sigs[i + 1]["data"]["nav"]) / nav_open - 1, True
        else:
            later = [m for m in marks if m["seq"] > e["seq"]]
            week_ret = (D(later[-1]["data"]["nav"]) / nav_open - 1) if later else None
            closed = False
        opened = datetime.fromtimestamp(e["ts"] / 1000, timezone.utc).strftime("%d %b %Y")
        text = basket_post(book, i + 1, sig, e["hash"], opened, week_ret, closed)
        out.append((f"{book}:{bar}", text, i + 1 == len(sigs)))
    return out


def _digest(text):
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def publish(send, edit, store_path, dir_=None):
    """Post each new weekly basket once, keep posted ones current.

    send(text) -> message id or None; edit(id, text) -> True / False.
    A decision is posted for the first time only while it is the latest one,
    so a restart after downtime never floods the channel with old weeks.
    Returns the list of actions taken (for logs and tests).
    """
    try:
        store = json.load(open(store_path))
    except (OSError, ValueError):
        store = {}
    actions = []
    d = dir_ or ledger_dir()
    for b in BOOKS:
        p = os.path.join(d, f"{b}.jsonl")
        if not os.path.exists(p):
            continue
        for key, text, latest in baskets(p):
            rec = store.get(key)
            if rec is None:
                if not latest:
                    continue
                mid = send(text)
                if not mid:
                    actions.append(("send-failed", key))
                    continue
                store[key] = {"msg_id": mid, "digest": _digest(text)}
                actions.append(("sent", key))
            elif rec["digest"] != _digest(text):
                if edit(rec["msg_id"], text):
                    rec["digest"] = _digest(text)
                    actions.append(("edited", key))
                else:
                    actions.append(("edit-failed", key))
            else:
                continue
            tmp = store_path + ".tmp"
            with open(tmp, "w") as f:
                json.dump(store, f, indent=1, sort_keys=True)
            os.replace(tmp, store_path)
    return actions
