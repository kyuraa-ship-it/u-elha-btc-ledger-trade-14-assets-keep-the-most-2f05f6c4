# Strategy — BTC Ledger breadth-regime momentum rotation

Score is `F * (1 - D)`: final BTC times one minus the worst drawdown.
With drawdown capped by a breaker, the score rewards final BTC almost
one-for-one, so the bot trades concentrated (100%) momentum — but only
when the whole market confirms the move, because isolated breakouts in
sideways chop whipsaw a full-size position into the breaker before any
real rally arrives.

## Signals (per asset, on BTC-quoted 15-minute closes)

- EMA12 and EMA48; 24/48-bar highs; 6/12/24/48/96-bar returns.
- Breadth regime: at least 2 of 3 assets with 48-bar return above +1.2%
  versus BTC, 24-bar return above +0.5%, and EMA12 above EMA48.
- Fresh breakout: close within 0.5% of the 24-bar high, 12-bar return
  above +0.5%, 24-bar return above +1.0%, 48-bar return above +1.2%,
  96-bar return above 0, EMA12 above EMA48, close above EMA48.
  Candidates are ranked by `ret12 + ret24`.
- Dip candidate: close at or below EMA12 inside a strong uptrend
  (24-bar return above +2.0%, 48-bar above +1.2%, 96-bar above 0).
  Among dip candidates the bot picks the least extended (lowest 24-bar
  return), and never dip-buys an asset it exited within 12 steps.
- Probe candidate (out of regime): close at the 24-bar high, 12-bar
  return above +1.5%, 24-bar return above +0.4%, 96-bar return above
  -1.0%, close above EMA48, and EMA12 above EMA48 (or close within 1%
  of the 48-bar high, for ignition moves the slow EMA has not caught).

## Position rules

- One position at a time. Regime entries (breakout or dip) buy 100%.
  Probes buy 40% and pyramid to ~100% once the probe gains 0.2% or the
  regime confirms; the pyramid percentage is capped by the available
  BTC balance (`floor(btc * 100 / equity)`) so the order always fills
  instead of being rejected for overspending grown equity.
- Dip positions upgrade to momentum positions on a fresh breakout.
- Exits: trailing stop 2.6% from the peak close since entry, tightening
  to 1.0% after an 8% gain; close below EMA48; 12-bar return below
  -1.0%; stalled-trade exit (gain under 1% with negative 12-bar return
  after 24 bars); 200-bar maximum hold. Dip positions also exit at a
  3.0% take-profit or an EMA12 touch after a 2.5% gain. Probes exit
  faster: 2.0% trailing stop or a 6-bar return below -0.5%.
- Rotation: a challenger whose `ret12 + ret24` beats the held asset by
  1.0% replaces it (sell now, re-enter next step).
- Cooldowns: 1 step after a winning regime exit, 10 after a losing one,
  16–24 after out-of-regime exits. No new entries in the last 24 steps
  (a late entry cannot amortize its fees and stop).
- Equity drawdown breaker at 3.5%: sell everything and stop trading,
  protecting the `(1 - D)` multiplier.
- Eligibility fallback: an entry with no filled trade wins no prize, so
  if nothing has filled by step 230 the bot buys 20% of the strongest
  asset once (then manages it like a probe).

Entry decisions are made on the candidate asset's own line. Because
lines arrive ETH, SOL, RAY within a step, an entry defers when a later
asset — judged on closes one step stale — may outrank it once its fresh
close lands (a dip close mechanically lowers that asset's 24-bar
return, which is exactly the dip ranking key).

## Ledger mirroring

The bot reproduces the harness ledger with integer math (value =
floor(q*p/1e12); buy quantity and sell proceeds with the 0.3% fee
floored exactly as the rules state), applies each fill at the asset's
next open when that asset's line arrives, and sizes orders from its own
equity estimate. Orders are decided only from closes already received;
fills happen at the next open, so there is no lookahead.

## Measured results (practice window 2026-12-01 to 2026-12-04, 288 steps)

Measured by driving `main.py` line by line through a harness-faithful
replica (fills at next opens before each step's first line, equity
marked per line, score `floor(F * worst equity/peak ratio)`):

- Final bot: score 1.100391, final BTC 1.124308, worst drawdown 2.13%,
  8 filled trades. Two runs produce identical decisions; the bot also
  matches an independent step-level replica of the same strategy to the
  sixth decimal.
- Trades: RAY probe 116→140 (+0.3%), RAY momentum 228→252 (+8.3%
  blended probe-plus-pyramid entry), SOL dip-buy 254→273 (+2.8%, exit
  by rotation). The first 96 steps are chop (all assets within ±1.6%
  versus BTC) and the bot correctly stays flat; the last 96 steps rally
  +9.4% to +11.7% versus BTC and the bot captures the RAY leg, then
  rotates into SOL.
- Mirrored stress window (returns geometrically inverted, alts down
  6.6–9.0% versus BTC): score 0.980424, drawdown 1.13%, 3 trades (one
  probe round trip; the breadth and 96-bar gates keep the bot flat
  through the decline).
- Warmup segments (history from step 0, segment-scored): steps 0–96:
  1.0000 (flat); 96–192: 0.9865 (final-BTC ratio 1.0034, segment
  drawdown 1.69%); 192–288: 1.0966. Cold-start 96-step slices score
  1.0000 with zero trades because the 96-bar trend gate needs 97 bars
  of history — an artifact of slicing, disclosed here; the graded run
  starts at step 0 with full history accumulation.
- Controls on the same replica: passive SOL 20% scores 1.0013; the
  previous 40%-size breakout version scored 0.9826 (below passive —
  its sizing wasted the drawdown budget the score grants).

## Variants tried and rejected (same replica)

- Loose momentum rotation at 100% (48-bar return above +0.4%): 0.9324
  — chop whipsaws trip the breaker before the rally.
- Strict breakout at 100% without breadth: 0.9295 — same failure.
- Breadth regime without dip entries or rotation refinements: 0.9921.
- Dip-buying without the same-asset cooldown: re-buys the just-stopped
  asset into its decline (0.9610).
- Pyramid sized as `100 - weight` without the BTC cap: the pyramid
  order is silently rejected whenever equity has grown since the probe
  fill, leaving the position at 40% (practice 1.0425 instead of
  1.1004). The BTC-capped sizing in the final bot fixes this.
- Parameter neighbors of the final configuration (pyramid trigger
  0.5–1.0%, dip trend gate 2.5%, late-entry cutoff at step 240 or 272,
  stall exit removed) score 1.088–1.100 with mirror 0.97–0.98, so the
  chosen point sits on a plateau rather than a spike. Parameters were
  selected against the full window plus mirror and segment constraints,
  not by practice score alone.
