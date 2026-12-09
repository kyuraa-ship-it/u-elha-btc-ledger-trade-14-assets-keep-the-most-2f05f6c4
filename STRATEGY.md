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
- Ignition candidate (out of regime, faster path): close within 0.5%
  of the 24-bar high, 6-bar return above +1.2%, 12-bar return above
  +0.8%, 24-bar return above 0, 48-bar return above -0.5%, 96-bar
  return above -2.5%, close above EMA48, and EMA12 within 0.3% of
  EMA48 or above it. The standard path's EMA-cross, 12-bar and 96-bar
  gates lag ignition moves by one to two steps; the 6-bar burst is
  the same signature on the fast timescale. Ignition probes pyramid
  only on a 0.3% gain or regime confirmation (never on the 6-bar
  trigger alone).

## Position rules

- One position at a time. Regime entries (breakout or dip) buy 100%.
  Probes buy 50% and pyramid to ~100% once the probe gains 0.2%, its
  6-bar return exceeds 0.5%, or the regime confirms; the pyramid
  percentage is capped by the available BTC balance
  (`floor(btc * 100 / equity)`) so the order always fills instead of
  being rejected for overspending grown equity.
- Dip positions upgrade to momentum positions on a fresh breakout.
- Exits: trailing stop 2.6% from the peak close since entry, tightening
  to 0.8% after an 8% gain; close below EMA48; 12-bar return below
  -1.0%; stalled-trade exit (gain under 1% with negative 12-bar return
  after 24 bars); 200-bar maximum hold. Once a position's peak gain
  reaches 4%, the 12-bar-collapse and stall exits are disabled and only
  the trailing stop, the EMA48 break and the maximum hold remain —
  short-term momentum dips no longer shake out a proven winner. Dip
  positions also exit at a 3.0% take-profit or an EMA12 touch after a
  2.5% gain. Probes exit faster: 2.0% trailing stop or a 6-bar return
  below -0.5%. A full position with a 1–4% peak gain also exits on
  momentum decay: 12-bar momentum at or below 60% of its peak since
  entry (peak above 1.5%), a retrace of at least 0.6% from the peak
  close, price within 0.5% above EMA12, still profitable, and breadth
  below 3 of 3 — momentum has broken a step before the EMA12 cross
  confirms it.
- Rotation: a challenger whose `ret12 + ret24` beats the held asset by
  1.0% replaces it (sell now, re-enter next step) — but only while that
  next-step re-entry is still permitted. Rotation is a switch, not an
  exit; past the entry cutoff it would strand the bot in cash for the
  rest of the window, so the held position then runs on its exit rules
  instead.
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

- Final bot (v5): score 1.123383, final BTC 1.150986, worst drawdown
  2.40%, 7 filled trades. Two runs produce identical decisions; the bot
  also matches an independent step-level replica of the same strategy
  decision-for-decision. (v4 scored 1.119455 and v3 1.115433; see the
  round-3 and round-4 sections below for the revisions and their
  measurements.)
- Trades: RAY ignition probe 114→130, RAY ignition probe 227→251
  (exit on the tightened trailing stop), SOL dip-buy 254→end of
  window (held through a 12-bar momentum dip by the winner-run rule).
  The first 96 steps are chop (all assets within ±1.6% versus BTC)
  and the bot correctly stays flat; the last 96 steps rally +9.4% to
  +11.7% versus BTC and the bot captures the RAY leg, then the SOL
  dip leg to the end.
- Mirrored stress window (returns geometrically inverted, alts down
  6.6–9.0% versus BTC): score 0.981231, drawdown 1.10%, 3 trades (one
  probe round trip; the breadth and 96-bar gates keep the bot flat
  through the decline).
- Warmup segments (history from step 0, segment-scored): steps 0–96:
  1.0000 (flat); 96–192: 1.0021; 192–288: 1.1143. Cold-start 96-step
  slices score 1.0000 with zero trades because the 96-bar trend gate
  needs 97 bars of history — an artifact of slicing, disclosed here;
  the graded run starts at step 0 with full history accumulation.
- Noise robustness: with every close jittered by a deterministic
  ±0.15% hash noise (three seeds), the bot scores 1.1179 / 1.0685 /
  1.1182 against 1.1174 / 1.0306 / 1.1085 for v4 on the same jittered
  windows — v5 wins on all three seeds. At ±0.5% jitter (larger than
  typical 15-minute moves) v5 scores 0.9214 against v4's 0.9352:
  both versions degrade materially at that noise level and v5's
  faster ignition entries degrade slightly more, disclosed here.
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

## Round-2 changes and rejected variants (same replica)

Round 2 attacked the measured failure modes of the previous version
without fitting leg timings to the practice window (the dev top-10
cutoff near 1.24 is set by dynamic-programming leg schedules optimized
on this window; those timings do not transfer to the sealed final
window and were not imitated):

- Rotation coherence fix: the previous bot rotation-sold its SOL leg
  at step 273 intending to buy the challenger next step, but the
  late-entry cutoff forbade the buy, stranding it in cash. Rotation
  now fires only while re-entry is permitted. Together with the
  winner-run rule (peak gain ≥4% disables the 12-bar-collapse and
  stall exits), the SOL leg is held to the end of the window instead
  of being shaken out by a two-bar momentum dip.
- Tighter post-gain trail (1.0% → 0.8% after an 8% gain): exits the
  RAY momentum leg one step earlier, nearer its peak.
- Probe size 40% → 50% and a 6-bar pyramid trigger (r6 > 0.5%):
  ignition entries reach full size one step sooner; the mirrored
  stress score improves slightly (0.9804 → 0.9812).
- Rejected after measurement: partial take-profits (selling half at
  +3–6% gain: 1.070–1.092 — banking half of a trending leg loses more
  final BTC than the drawdown it saves); probe-origin take-profit at
  +2% (1.083 — probes are ignition entries for the big legs, not
  scalps); trim-on-pullback (1.098–1.108 — same trade-off, worse);
  trailing stop on intrabar highs (1.012 — whipsaws out of every
  leg); wider trails and volatility-scaled trails (no effect — exits
  bind elsewhere); concurrent second momentum asset at 60/40 (no
  trigger on this window, and dilutes the concentrated leg the score
  rewards); earlier eligibility via a 48-bar fallback for the 96-bar
  gate (1.082, segment-min 0.9651 — chop entries bleed); stall-exit
  retuning (all neighbors ≤ final); switch-margin 1.5% alone (1.110)
  — kept the 1.0% margin with the rotation guard instead, since the
  guard fixes the incoherence structurally rather than by threshold.
- Plateau of the final configuration: 19 of 20 one-step parameter
  neighbors score within ±0.003 of 1.1154 with mirror ≥0.9808 and
  segment-min ≥0.9861. The exception is the dip trend gate at 2.2%
  (1.0744): this window's dip candidate sits at a 24-bar return of
  2.06%, just above the 2.0% gate, so raising the gate removes that
  leg. The 2.0% gate is kept and the cliff disclosed; the 1.8%
  neighbor is identical (1.1154).

## Round-3 revision (v4): profit-protection exit + re-entry guard

The weakest warmup segment of v3 was steps 96–192 (0.9861). Diagnosis:
the RAY probe leg (entered step 116, pyramided to 100% at 117) peaked
at a +2.45% gain around step 129, then decayed for twelve steps until
the 12-bar momentum-collapse exit fired at step 141. Equity gave back
1.76% from its segment peak (1.0217 → 1.0037) while the leg netted
only +0.3% — a mediocre leg paying full-size drawdown into the
`(1 − D)` term. Two generic fixes, neither fitted to leg timings:

- **Profit-protection EMA12 exit.** A full (non-dip) position whose
  peak gain is between 1% and 4% (proven, but not yet a winner-run
  leg), that is still profitable, has retraced at least 1% from its
  peak close, and closes below EMA12 exits immediately. The retrace
  and still-profitable conditions matter: an unconfirmed EMA12 break
  (no retrace requirement) scored worse on 200 synthetic
  regime-switching windows (mean −0.0025 vs v3, win rate 19.5%),
  while the retrace-confirmed version is synthetic-neutral to
  positive (mean +0.0002, win 11.5% vs lose 4.5%) and identical on
  the practice window. Losing positions keep the slower exits
  (trailing stop, EMA48, 12-bar collapse), so the fast trend break
  cannot whipsaw a position out at a loss; winner-run legs (peak
  gain ≥4%) are exempt.
- **Re-entry guard.** A probe on an asset exited fewer than 32 steps
  ago must show a 24-bar return above 1.5% (instead of 0.4%). With
  the faster exit alone, the bot re-entered RAY's dead-cat bounce at
  step 149 (12-bar return 1.52%, 24-bar return only 0.67%), lost
  ~2.5% at full size and tripped the drawdown breaker, forfeiting
  the entire third segment (score 0.9468). The guard blocks exactly
  that shape — a bounce without a re-established trend — while
  leaving genuine continuations (24-bar return above 1.5%) free.

Measured (same replica, driver-verified, two identical runs):
practice **1.119455** (F 1.146961, DD 2.40%, 7 trades; RAY leg now
exits at step 131), mirror **0.981231** (unchanged), warmup segments
[1.0000, **0.9932**, 1.1146] — segment-min improves from 0.9861 to
0.9932 and the third segment is untouched, so the change tuned on
the weak segment validates out-of-segment. Jitter ±0.15% (seeds
r2/r3/r4): 1.1174 / 1.0306 / 1.1085 vs v3's 1.1134 / 1.0376 /
1.1068; jitter ±0.5%: 0.9352 vs 0.9263. Plateau: 19 of 20 one-step
neighbors (new and inherited parameters) within ±0.003 of 1.1195
with mirror ≥0.9808 and segment-min ≥0.9897; the sole exception
remains the disclosed dip-gate cliff at 2.2% (1.0896). Rejected
after measurement this round: tighter mid-gain trailing stops
(1.2% trail at ≥2% peak gain: 0.9434 — early exit cascades into a
breaker-tripping re-entry), shorter winning-exit cooldowns
(≤8 steps: 0.9400, same cascade), staged pyramids (75% first stage:
1.1086), faster 12-bar exits alone (−0.7%: 1.1160, kept out — the
EMA12 profit-protection exit subsumes it with better synthetic
behavior), and dip-exit retuning (no effect — dip positions upgrade
to momentum before dip exits bind).

## Round-4 revision (v5): ignition entries + momentum-decay exit

Diagnosis of v4's remaining generic weaknesses. (1) Entry lag: both
probe legs entered one to two steps after their ignition signature
completed. The first RAY leg satisfied every momentum gate at steps
114–115 (24-bar high, 12-bar return +1.7%) but was blocked by the
EMA12/EMA48 cross and its 48-bar-high bypass (EMA12 still 0.2% below
EMA48, close 1.3% below the 48-bar high); it entered at 116. The
second leg's burst printed at step 227 (6-bar return +2.4%) but the
12-bar (+0.9% < 1.5%), 24-bar (+0.3% < 0.4%) and 96-bar (-1.1% < -1%)
gates — all lagging windows that still contain the preceding decline
— delayed entry to 228. (2) Exit lag: the first leg's 12-bar momentum
peaked at +3.2% (step 125) and had decayed to +1.5% by step 130 with
a 0.6% retrace, but the EMA12 profit-protection exit needs the close
below EMA12, which printed one step later (131); the extra step plus
the next-open fill cost about 1% of equity. (3) The mirrored stress
window's single probe leg (peak gain 0.3%, full size for 27 steps)
showed that doubling a probe on a 6-bar trigger before it has made
money is the expensive shape when an ignition fails.

Three generic fixes, none fitted to leg timings:

- **Ignition entry path.** A probe also qualifies on a 6-bar burst
  above +1.2% at the 24-bar high (within 0.5%), 12-bar return above
  +0.8%, 24-bar return above 0, 48-bar return above -0.5%, 96-bar
  return above -2.5%, close above EMA48 and EMA12 within 0.3% of
  EMA48. The re-entry guard (24-bar return above 1.5% within 32 steps
  of an exit) applies unchanged, so dead-cat bounces stay blocked.
  Both practice legs now enter on their burst step (114 and 227).
- **Ignition pyramid discipline.** Ignition-origin probes pyramid
  only on a 0.3% gain or regime confirmation, never on the 6-bar
  trigger alone. On synthetic regime-switching windows this cut the
  false-ignition tail (full-size stop-outs followed by cooldowns
  that miss the real leg) at a small practice cost (pyramids at 118
  and 229 instead of 115 and 228).
- **Momentum-decay exit.** In the same 1–4% peak-gain band as the
  EMA12 profit-protection exit: if 12-bar momentum has fallen to 60%
  or less of its peak since entry (peak above 1.5%), the retrace is
  at least 0.6%, the close sits within 0.5% above EMA12, the position
  is still profitable and breadth is below 3 of 3, exit now. The
  first leg exits at 130 instead of 131; the breadth exemption keeps
  market-wide pauses (the third segment's legs run at breadth 3)
  from shaking out proven positions.

Measured (same replica, driver-verified, two identical runs, replica
decisions identical to the subprocess driver on practice and mirror):
practice **1.123383** (F 1.150986, DD 2.40%, 7 trades) vs v4
1.119455; mirror **0.981231** (unchanged); warmup segments [1.0000,
**1.0021**, 1.1143] — the weakest segment improves from 0.9932 to
1.0021 and the third segment is essentially unchanged (1.1146 →
1.1143, the pyramid discipline's cost), so the changes validate
out-of-segment in both directions. Jitter ±0.15% (seeds r2/r3/r4):
1.1179 / 1.0685 / 1.1182 vs v4's 1.1174 / 1.0306 / 1.1085 (v5 wins
3/3, including v4's weakest seed); jitter ±0.5%: 0.9214 vs 0.9352
(disclosed above). Synthetic regime-switching (200 windows, two
generator families: iid-regime and momentum-persistent): mean score
difference vs v4 +0.0001 (win 85 / lose 73) and -0.0033 (win 83 /
lose 55) — median-positive in both, with a small negative mean on
the momentum family driven by a few cascade windows. Plateau: 25 of
29 one-step neighbors (new and inherited parameters) within ±0.003
of 1.1234 with mirror ≥0.9808 and segment-min ≥0.9897; exceptions
are the disclosed dip-gate cliff at 2.2% (1.0934, inherited), the
decay trail at 0.8% and decay EMA-proximity at 0.3% (both fall back
to the v4 exit timing, 1.1178), and the ignition 12-bar gate at 0.6%
(mirror 0.9639 — the gate is kept at 0.8% for that reason).

Rejected after measurement this round: ignition 6-bar gate at 1.0%
(mirror 0.9570, false ignitions), ignition proximity 0.990 with
12-bar gate 0.6% (mirror 0.9615), ignition pyramid gain gates at
0.4% and 0.5% (practice 1.1172 and 1.1160 — pyramid delay costs
more than the discipline saves), staged 75% ignition pyramids
(1.1200, synthetic win/lose 72/91), a failed-ignition exit for
unproven full positions (mirror 0.9584 — the earlier exit frees a
cooldown into a losing regime entry), and momentum-decay variants
without the EMA-proximity condition or with a 0.8% trail (the former
exits legs pausing above trend on synthetic windows; the latter
never fires before the EMA12 exit it is meant to precede).
