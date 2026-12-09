# Pre-registered hypotheses

Written 2026-11-12, BEFORE any of these was run on the multi-year data.
A hypothesis is added here first and tested second. Results are appended
under each one, including the failures. Nothing is deleted.

## Ground rules

- Periods are fixed in `lab/validate.py`: train 2021-2024, validate 2025,
  holdout 2026. Research runs use train. A candidate is frozen, then judged
  once on validate. The holdout is opened once, for the final portfolio.
- Every run: real OHLC, entry at next bar open, `fill="pess"`, fees +
  slippage + funding on. Headline numbers are never quoted from `opt`.
- Each family has ONE primary specification, fixed below, plus a small
  neighbourhood used only to check that the primary is not a lonely peak.
  The primary is what gets judged. Picking the best neighbour afterwards is
  a new trial and is counted as one.
- Trial count is kept at the bottom of this file. `validate.deflated_t`
  discounts every reported t by it.
- Universe is today's 25 liquid majors: long-only results are flattered by
  survivorship. Read them accordingly.
- No coin is dropped because of its own backtest result.

## H0 — baseline: S2 exactly as deployed

RSI(14) <= 25 / >= 75 on Heikin Ashi 1h, ADX < 25, |stretch| >= 1.5 ATR from
EMA100, stop 1.5 ATR, ratchet arms at 2.5R step 0.25R, backstop TP 5R, book
cap 2.

Expectation: no edge. The entry was already measured as a coin flip, the
seven-month backtest reached t=1.86, live delivered t=0.20 over 50 trades.
Purpose: calibrate the lab against something whose live result is known.

## A — time-series trend following

Rationale: the best documented effect in crypto. Returns are positively
autocorrelated at multi-week horizons, moves are fat-tailed, and a breakout
rule with a wide trailing stop is long that tail by construction.

Primary: 1d bars. Long when the close exceeds the highest high of the
previous 40 days; short when it breaks the lowest low. Initial stop 3 x
ATR(20). Exit on a 3 x ATR chandelier trail. Book cap 8, at most 6 per side.
Rank simultaneous signals by breakout strength in ATRs.

Neighbourhood: lookback 20 / 40 / 80 days; trail 2.5 / 3 / 4 ATR; 4h bars
with lookback 120 / 240 / 480 (same horizons in bars).

Variants, each one extra trial: long-only; longs only while BTC is above its
200-day average, shorts only below.

## B — cross-sectional momentum (market neutral)

Rationale: relative strength persists across coins for a few weeks, and a
long-short book is insulated from the market direction that dominates every
other family here. If it works it is the natural diversifier.

Primary: weekly rebalance. Rank coins by 28-day return, skipping the most
recent day. Long the top fifth, short the bottom fifth, equal weight, gross
exposure 1.0, dollar neutral. Minimum 10 listed coins.

Neighbourhood: lookback 14 / 28 / 56 days; top/bottom third.

## C — the owner's indicator (ind.txt)

Rationale: it is the tool the owner actually reads a chart with. It has never
been measured on real prices over more than a few months.

- C1, SSL-200 as a trend engine. Primary: 4h Heikin Ashi. Long when the
  SSL(200) state flips to +1, short on -1, exit on the opposite flip, initial
  stop 3 ATR. Neighbourhood: 1h, 1d; length 100.
- C2, the indicator's own combined alert. 1h Heikin Ashi. Long when a bullish
  order block forms with RSI(14) <= 30; short on a bearish block with
  RSI >= 70. Stop 1.5 ATR. Primary exit: 2R target. Neighbourhood: ratchet
  2.5R/0.25R; 4h.
- C3, order block in the direction of the SSL trend. Same trigger as C2
  without the RSI condition, taken only with the 4h SSL(200) state.
- Liquidity-pool and FVG rules are deferred until C1-C3 are read; they need a
  written entry rule first, and one will not be invented after seeing data.

## D — mean reversion with the trend, not against it

Rationale: live S2 longs lost (n=34, mean -0.17R) while its shorts won (n=16,
+0.51R) during a falling market. A dip in an uptrend is bought by trend
followers; a dip in a downtrend is the trend. The existing ADX gate measures
trend STRENGTH and is blind to DIRECTION.

Primary: S2's trigger on 1h (RSI <= 25 / >= 75, |stretch| >= 1.5 ATR, no ADX
gate), but longs only when the 1d close is above its 100-day EMA and shorts
only below. Stop 1.5 ATR. Exit: 2R target. Book cap 4.

Neighbourhood: exit at 1.5R / 3R / ratchet 2.5R; trend filter EMA 50 / 200;
RSI 20 / 30.

Control, counted as a trial: the same trigger taken only AGAINST the trend.
If the control does as well as the primary, the filter is not the reason.

## E — funding as a crowding signal

Rationale: persistently high funding means longs are paying to stay in a
crowded trade; extremes tend to precede flushes. Lowest priority, weakest
prior.

Primary: used as a FILTER on family A -- skip longs when the coin's 3-day
average funding is above its 90th percentile of the past year, skip shorts
below the 10th. Judged by whether it improves A, not standalone.

## F — funding carry, delta neutral  (ROUND 2, registered 2026-11-12)

Registered AFTER round 1 was read, and for a stated reason: every round-1
family bets on price direction, and the frozen round-1 book failed its
validation year. This one does not bet on direction at all.

Rationale: perpetual longs pay shorts a funding rate whenever the perp trades
above spot, which in crypto is most of the time because leveraged demand is
structurally long. Holding the coin spot and shorting the same notional of the
perp earns that rate with no exposure to price. The return is a payment for
providing leverage, not a forecast, which is why it should be far steadier
than anything directional -- and why it is small.

Primary: weekly rebalance. Eligible coins are those whose trailing 7-day
funding, annualised, exceeds 10% (enough to pay for getting in and out). Hold
the 5 highest, equal weight, long spot / short perp; hold cash when fewer
qualify. Costs per unit of notional traded: perp taker 0.045% + 0.03% slip,
spot 0.07% + 0.03% slip, both legs, both ways. Capital = 1.5x the perp
notional (spot fully paid, 50% margin behind the short).

Neighbourhood: threshold 5% / 20%; top 3 / 8; trailing window 3 / 14 days.

Known gaps, stated before running: basis moves between the legs are not
marked (they net to zero over a round trip but add month-to-month noise);
funding is Binance's 8-hour print, Hyperliquid's hourly rate differs in
detail; a short squeeze can force margin top-ups. And it needs a spot leg,
which the current bot does not trade.

# ROUND 3 — positioning and order flow  (registered 2026-11-12)

Owner's choice of direction after rounds 1-2 produced nothing: stop re-cutting
price, bring in information the price rules never had. Registered before the
positioning data had finished downloading and before any of it was read.

Periods as before. The positioning dumps start 2021-12, so families H/I/J
train on 2022-2024 (three years, not four -- weaker evidence, said up front).
2025 has been used once, on the round-1 book; these signals have not seen it,
but it is no longer a virgin year and a pass there is worth less than it
would have been. The 2026 holdout is still unopened.

All positioning inputs describe day D and are only complete at D+1 00:00, so
every rule below acts on values lagged one full day.

## G — cross-sectional taker flow

Data: taker buy volume in the cached 1h klines (2020 ->), so 2021-2024 train.

Rationale: a taker crosses the spread because they want in NOW. A coin whose
volume has been persistently taker-bought relative to other coins has urgent
demand behind it, and urgent flow tends to come in waves rather than at once.
Prior, stated before running: CONTINUATION.

Primary: weekly rebalance. Imbalance = sum(2*taker_buy - volume) / sum(volume)
over the last 7 days. Long the top fifth, short the bottom fifth, equal
weight, gross 1.0, dollar neutral, minimum 10 coins.

Neighbourhood: window 3 / 14 days; top/bottom third; daily rebalance.

If the primary is clearly NEGATIVE that is a rejection, not a discovery.
Trading the reverse would be a new hypothesis with the opposite prior and has
to be registered as one.

## H — fade the crowd (cross-sectional)

Rationale: the global long/short ACCOUNT ratio counts accounts, not money, so
it is dominated by small traders. When far more of them than usual are long a
coin, the marginal buyer is already in and the stops sit below. The oldest
contrarian idea in futures, never tested here.

Primary: weekly rebalance. For each coin, z-score the long/short account
ratio against its own trailing 90 days. Short the fifth with the highest z
(most crowded long versus their own norm), long the fifth with the lowest.
Equal weight, gross 1.0, dollar neutral.

Neighbourhood: z window 30 / 180 days; the raw ratio instead of the z-score;
top/bottom third.

## I — follow the large accounts (cross-sectional)

Rationale: the top-trader POSITION ratio is weighted by size, so it reflects
the accounts with the most capital and, presumably, the most information.

Primary: same construction as H but on the top-trader position ratio and in
the SAME direction: long the fifth with the highest 90-day z, short the
lowest.

Neighbourhood: z window 30 / 180 days; top-trader account ratio instead.

## J — open interest confirms a breakout (time series)

Rationale: a breakout on rising open interest is new positions being opened
in its direction; one on falling open interest is the losing side closing,
and has nobody left to push it.

Primary: family A's primary (1d, 40-day breakout, 3 ATR stop, 3 ATR
chandelier), taken only when open interest IN COINS is higher than it was 7
days earlier. Judged against A itself over the same 2022-2024 window, and
against its complement (breakouts on falling OI), which is the control: if
the complement does as well, OI is not the reason.

Neighbourhood: 3 / 14 days; OI must have risen by more than 5%.

---

## P — the owner's levels as PATH FORECASTS  (ROUND 4, registered 2026-12-09)

Context: the owner used ind.txt "to see the market's likely path", not as an
entry rule (that was family C). Audit first (2026-12-09): order blocks are
drawn 5 bars back (volume pivot), liquidity pools from their first contact
(2 contacts + 10 confirmation bars later), trendlines 14 bars back
(backpaint=true by default). FVG, SSL and RSI are not drawn back. On a
historical chart the back-drawn objects sit exactly at turning points
because they were placed there afterwards. So every test below starts the
clock at the bar an element becomes KNOWABLE.

Question: from that bar, does the element say more about where price goes
than a random level at the same distance? This is a forecast test, not a
trading rule; a positive answer would need its own registered rule.

Method shared by P1-P2: 1h real Binance candles (not Heikin Ashi) for the
price path, 25 majors, train 2021-2024 only. For every event, 5 matched
controls: same coin, same calendar year, random bar, a level at the same
ATR(20) distance on the same side. Effect = event rate - control rate,
95% CI by bootstrap over coin-months. Called INFORMATIVE only if the CI
excludes zero AND the effect is at least 3 percentage points.

P1, FVG fill. Bullish FVG at bar t: low[t] > high[t-2] and close[t-1] >
high[t-2] (the indicator's detect(), threshold 0). Level = low[t], the gap's
near edge. Event = a later low touches it within 48 bars. Bearish mirror.
Prior: gaps get filled MORE often than random levels.
Neighbourhood: 24 / 96 bars; 4h bars.

P2, order-block reaction. Block confirmed at bar t as in strats/kamran.py
(Heikin Ashi, volume pivot 5). Bullish zone [low[t-5], hl2[t-5]]. Wait for
the first touch of the zone top within 240 bars; from that touch, event =
price rises 1 ATR above the touch level before falling 1 ATR below it.
Bearish mirror. Prior: blocks HOLD more often than random levels.
Neighbourhood: race 0.5 / 2 ATR; 4h bars.

P3, liquidity pools: registered as a question, NOT run. Needs a faithful
port of the contact-counting logic first, checked against TradingView.

---

## Results

All figures: TRAIN 2021-2024 unless marked, `fill="pess"`, costs and funding
on, 25 coins. Run 2026-11-12.

### Engine and port checks (not trials)
- `lab.check_parity`: lab.engine reproduces sweep_trail_mode exactly in all
  three legacy modes (max |dR| ~1e-14, same trades).
- `lab.check_s2_port`: lab S2 signals == strategy2.signal, 215 of 215, once a
  live rounding artefact is reproduced (below).

### P — the owner's levels as path forecasts: NO INFORMATION (2026-12-09)

Train 2021-2024, 25 majors, 5 matched random-level controls per event,
bootstrap CI over coin-months.

| test | n | event | control | effect | 95% CI |
|---|---|---|---|---|---|
| **P1 FVG fill, 1h, 48 bars** | 129,921 | 89.5% | 89.2% | +0.3pp | [+0.1, +0.5] |
| 24 / 96 bars | ~130k | 85.3 / 92.4% | 84.6 / 92.3% | +0.7 / +0.1pp | tiny |
| 4h, 48 bars | 32,318 | 89.2% | 89.2% | +0.0pp | [-0.4, +0.4] |
| **P2 order block holds, 1h, 1 ATR** | 40,264 | 51.5% | 51.6% | -0.1pp | [-0.6, +0.4] |
| 0.5 / 2 ATR | ~40k | 49.3 / 50.4% | 49.1 / 50.5% | +0.1 / -0.1pp | span 0 |
| 4h, 1 ATR | 10,251 | 52.2% | 51.3% | +1.0pp | [-0.1, +2.0] |

- "Nine gaps in ten get filled" is true and means nothing: a random level
  at the same distance is touched as often. The gap's edge is close to
  price by construction.
- Order blocks hold on first return about half the time, like any level.
- 15,771 blocks were already inside the zone at confirmation (skipped).
- With the repaint audit this explains the indicator's FEEL of foresight:
  on history its boxes are drawn at turns after the fact, and the levels
  left on the chart get touched at rates any level would.
- The only element with measured content remains SSL-200 (C1: real in
  train, failed 2025). P3 (liquidity pools) still needs a faithful port.

### G — cross-sectional taker flow: PROMISING, DID NOT PASS the train gate

Run 2026-12-09, train 2021-2024, gross 1.0 dollar neutral, costs + funding on.

| variant | ann | Sharpe | t | maxDD | mo+ | x2 cost Sharpe |
|---|---|---|---|---|---|---|
| **primary 7d, fifths, weekly** | +39.3% | +1.13 | **+2.27** | -40.5% | 67% | +1.01 |
| window 3d | +32.3% | +0.99 | +1.97 | -35.5% | 60% | +0.85 |
| window 14d | +19.1% | +0.55 | +1.09 | -49.6% | 60% | +0.47 |
| thirds | +14.4% | +0.49 | +0.97 | -46.2% | 62% | +0.37 |
| daily rebalance | +50.2% | +1.43 | +2.87 | -30.6% | 73% | +1.16 |

- Primary positive every train year (+52 / +39 / +29 / +39%). All four
  neighbours positive: a plateau, not a lonely peak. Survives double costs.
  Lag checked: weights decided at the close of t earn t -> t+1 (engine.py).
- Fails the proposed gate (set 2026-11-12, NOT moved after this result):
  t 2.27 < 3.0; at the 15% vol target maxDD ~-17.5% (< -12%) and worst
  month ~-12.2% (< -6%).
- Concentrated: DOGE, FIL, SOL give 73% of gross P&L; without them +0.43 of
  +1.58. 16 of 25 coins contribute positively. Universe is today's
  survivors (17 coins in 2021).
- Not sent to validation. The daily-rebalance neighbour is better but is a
  neighbour; promoting it now would be choosing the peak after looking.
  If pursued, it is a NEW registration (e.g. G as one sleeve of a book),
  judged on a new year, not a rescue of this one.

### H — fade the crowd: POSITIVE PLATEAU, DID NOT PASS

Run 2026-12-09, train 2022-2024 (positioning starts 2021-12), lagged 1 day.

| variant | ann | Sharpe | t | maxDD | mo+ | x2 cost Sharpe |
|---|---|---|---|---|---|---|
| **primary z90, fifths, weekly** | +23.0% | +0.96 | **+1.66** | -27.9% | 53% | +0.77 |
| z 30 | +25.1% | +1.04 | +1.81 | -42.7% | 53% | +0.82 |
| z 180 | +22.6% | +0.99 | +1.72 | -17.5% | 58% | +0.83 |
| raw ratio | +30.5% | +1.35 | +2.34 | -15.7% | 64% | +1.22 |
| thirds | +17.0% | +0.91 | +1.58 | -25.9% | 50% | +0.73 |

- Every variant positive, but the primary lost 19% in 2023 and 2024 (+84%)
  carries it. t 1.66 and 53% positive months fail the gate. Not validated.

### I — follow the large accounts: REJECTED

Primary Sharpe +0.06, t +0.11; z 30 +0.26, z 180 -0.51, top-trader ACCOUNT
ratio -0.74. Nothing here, in any variant.

### J — OI confirms a breakout: REJECTED

| set (1d A primary, 2022-2024, pess fills) | n | meanR | t |
|---|---|---|---|
| A itself (control) | 295 | +0.031 | 0.51 |
| **J primary: OI up 7d** | 260 | **+0.055** | **0.82** |
| complement: OI fell 7d | 218 | -0.024 | -0.33 |
| OI up 3d / 14d / >5% | 264 / 260 / 234 | +0.019 / +0.014 / +0.028 | 0.28 / 0.22 / 0.39 |

- The gap to the complement is small, and by year J is -0.05R / +0.32R /
  -0.13R: one good year. Every neighbour is weaker than the primary and close
  to A itself. OI is not the reason for anything.

### Round 3 summary (2026-12-09)

- Nothing passed. G (Sharpe 1.13, t 2.27) and H (0.96, t 1.66) are the first
  families whose every neighbour is positive, but both miss the pre-set gate
  and G is concentrated (DOGE, FIL, SOL = 73%).
- G vs H daily correlation 2022-2024: +0.43 (weekly +0.46). A G+H book would
  be built after reading both and gains little (~1.24 est.); not registered.
- Recommended next evidence is FORWARD, not another reading of the past:
  paper-trade G and H primaries unchanged from now on (Phase 3 incubation),
  on data no one has seen. 2025 stays unspent by round 3.

### H0 — S2 as deployed: REJECTED, negative expectancy
- n=1026, WR 25.2%, mean -0.178R, t=-3.60, negative in every year 2021-2025.
  Still negative with costs removed (-0.084R).
- LIVE BUG found on the way: `strategy2.signal` computes leverage =
  round(20/sl_pct, 1) and rejects when sl_pct*leverage > 20, i.e. whenever the
  rounding went up. That discards ~47% of valid signals at random.
- On the last 7 months (HL bars) the randomly KEPT half scores +0.336R/trade,
  t=2.29; ALL signals score -0.010R. The backtest that justified the deployed
  parameters was measuring which half the rounding happened to keep.

### D — mean reversion with the daily trend: REJECTED
- Primary: n=3978, WR 32.2% against a 2R target (breakeven 33.3% before
  costs), mean -0.115R, t=-5.18. Negative every year, both sides.
- Control (against trend) -0.127R; no filter -0.130R. The filter does nothing.
- All 7 neighbours negative. Fading 1h RSI extremes is a coin flip that pays
  0.08R in costs each time.

### C — the owner's indicator
- Port check: vectorised order blocks and SSL equal the live port bar for bar.
- C1 SSL-200 flip, 4h (primary): n=735, WR 24.5%, mean +0.618R, t=2.97.
  2022 negative. Best 5% of trades removed: -165R -- the whole result is a
  handful of very long trades. Neighbours all positive (1h t=3.06, 1d t=1.26,
  SSL-100 t=2.69).
- C2 OB + RSI alert: REJECTED. n=1198, mean -0.149R, t=-3.71; -0.083R even
  with no costs.
- C3 OB with the 4h SSL trend: REJECTED. mean -0.055R, t=-2.90 (+0.031R
  before costs: no edge, and costs decide it).

### A — Donchian trend: weak
- Primary 1d N=40 trail 3: n=392, mean +0.116R, t=2.00, 51% positive months,
  2022 negative, 2024 flat. Shorts lose (-0.047R). All 14 variants positive.

### B — cross-sectional momentum: weak
- Primary: +29%/yr at 38% vol, Sharpe 0.76, t=1.52, 48% positive months.
  All 7 variants positive (Sharpe 0.74-1.24).

### Frozen book (C1 + A + B primaries, equal vol, 15% target)
- TRAIN: +19.7%/yr, Sharpe 1.31, maxDD -11.4%, 54% positive months, 2022 -2.6%.
  Sleeve correlations 0.34-0.59 once trades are marked to market daily.
- VALIDATE 2025, judged once: **-2.6%, Sharpe -0.28, maxDD -10.5%, 50%
  positive months. FAILED.** C1 itself: n=179, mean -0.207R.
- Verdict: no round-1 candidate passes. Nothing is deployed. The holdout
  (2026) has not been opened for any candidate.

### E — funding filter on A: NOT RUN
- Its only purpose was to improve A, and A did not survive as part of the
  frozen book. Running it now would be tuning a rejected candidate.

### F — funding carry: REJECTED on train, validation not spent on it
- Primary: +8.5%/yr on capital, maxDD -1.3%, worst month -0.35% -- as steady
  as expected. But 2021 is +27.7% of it; 2022 -0.6%, 2023 +1.4%, 2024 +5.6%.
  Only 50% of months positive: outside a leverage boom there is nothing to
  collect, and weekly rotation costs more than it earns.
- Under 2x costs 2022 and 2023 are negative. All 6 neighbours tell the same
  story (+7.8 to +9.0%/yr, 35-56% positive months).
- Not a failure of the idea so much as of its size: it is real, tiny, and
  regime-dependent. Not sent to validation.

## Trial count

Round 1: 38 variants read on train (A 14, D 10, C 7, B 7). One frozen book
judged on validate, once.
Round 2: 7 variants read on train (F). None sent to validate.
Round 3: G 5, H 5, I 4, J 5 (+1 control) variants read on train (2026-12-09).
None sent to validate. Cumulative variants read on train: 64.
Round 4: P 8 forecast tests (P1 4, P2 4), not trading rules. All null.
