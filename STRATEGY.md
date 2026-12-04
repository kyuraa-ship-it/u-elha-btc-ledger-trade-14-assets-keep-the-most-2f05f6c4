# Strategy — BTC Ledger breakout rotation

Score is `F * (1 - D)`: final BTC times one minus the worst drawdown.
That makes drawdown control worth as much as return, so the bot trades
rarely, only on confirmed relative-strength breakouts versus BTC, and
caps its own drawdown with a hard breaker.

## Signals (per asset, on BTC-quoted 15-minute closes)

- EMA12 and EMA48; 48-bar high; 48-bar return.
- Entry candidate: close at the 48-bar high (within 0.1%), 48-bar return
  above +1.8% versus BTC, and EMA12 above EMA48. Among candidates the
  bot picks the highest `ret48 + (EMA12 - EMA48) / EMA48`.

## Position rules

- One position at a time, 40% of total holdings per entry.
- Exit on a 2.2% trailing stop from the peak close since entry, a close
  below EMA48, or after 120 bars held. 24-bar cooldown after any exit.
- Equity drawdown breaker at 3.5%: sell everything and stop trading,
  protecting the `(1 - D)` multiplier.
- Eligibility fallback: an entry with no filled trade wins no prize, so
  if nothing has filled by step 230 the bot buys 20% of the strongest
  asset once and holds it to the end.

## Ledger mirroring

The bot reproduces the harness ledger with integer math (value =
floor(q*p/1e12); buy quantity and sell proceeds with the 0.3% fee
floored exactly as the rules state), applies each fill at the asset's
next open when that asset's line arrives, and sizes orders from its own
equity estimate. Orders are decided only from closes already received;
fills happen at the next open, so there is no lookahead.

## Measured results (practice window 2026-12-01 to 2026-12-04, 288 steps)

Measured with an independent replica of the harness ledger, then
confirmed end-to-end by driving `main.py` line by line:

- Final bot: score 0.982552, final BTC 1.001687, worst drawdown 1.91%,
  7 filled trades. Two runs byte-identical decisions.
- Mirrored stress window (returns geometrically inverted, alts down
  6.6–9.0% versus BTC): score 0.987644, drawdown 0.62%, 2 trades.
- Variants tried and rejected: slow EMA trend rotation (score 0.9727,
  drawdown 3.62%), fast trend and scale-in variants (fee churn, scores
  0.9536–0.9566), dip-buying variants (0.9873–0.9978 on practice but
  0.9358–0.9510 mirrored, and the tightest version traded zero times in
  the mirrored window, which would forfeit prize eligibility).
- The breakout configuration (momentum 1.8%, size 40%, stop 2.2%) was
  chosen from a coarse grid by worst-case robustness across the full
  window, three 96-step chunks, and the mirrored window — not by the
  highest practice score.
