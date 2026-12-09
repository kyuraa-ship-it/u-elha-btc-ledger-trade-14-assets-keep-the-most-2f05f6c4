#!/usr/bin/env python3
"""BTC Ledger bot (btc-ledger/v6): breadth-regime momentum rotation vs BTC.

Reads one JSON candle line per asset on stdin (ETH, SOL, RAY per 15m step,
prices in pBTC per unit), answers exactly one JSON decision per line.

Strategy summary (see STRATEGY.md). Score is F*(1-D), so the bot trades
concentrated momentum only when the market confirms it, and caps drawdown:
  - Regime: breadth >= 2 of 3 assets with 48-bar return > 1.2% vs BTC,
    24-bar return > 0.5% and EMA12 > EMA48. In regime, buy 100% of the
    strongest fresh-breakout asset (close within 0.5% of the 24-bar high,
    12-bar return > 0.5%, 24-bar return > 1.0%, 96-bar return > 0); if no
    breakout qualifies, dip-buy 100% of the least-extended asset pulling
    back to its EMA12 inside a strong uptrend (24-bar return > 2%).
    Dip positions upgrade to momentum positions on a fresh breakout.
  - Out of regime, probe 50% on a single-asset acceleration breakout
    (24-bar high, 12-bar return > 1.5%) and pyramid to ~100% once the
    probe gains 0.2%, its 6-bar return exceeds 0.5%, or the regime
    confirms. Pyramid size is capped by the available BTC balance so
    the order always fills. A probe on an asset exited fewer than 32
    steps ago must additionally show a 24-bar return above 1.5%: the
    first bounce after a momentum-collapse exit is usually a dead-cat
    bounce inside a decaying leg, and re-entering it at probe size
    bleeds the drawdown budget the score grants. A second, faster
    ignition path also probes: a 6-bar acceleration burst above 1.2%
    at the 24-bar high with price above EMA48, the fast EMA within
    0.3% of the slow one and the 48/96-bar trends not deeply negative
    is the same ignition signature measured on the fast timescale,
    while the standard path's EMA-cross, 12-bar and 96-bar gates lag
    ignition moves by one to two steps and systematically pay worse
    entries. Ignition probes pyramid more strictly — only on a 0.3%
    gain or regime confirmation, never on the 6-bar trigger alone —
    because a burst that has not yet made money is exactly the shape
    of a false ignition. A third, pre-ignition path probes one step
    earlier still, on a 3-bar acceleration burst above 1.5% (a
    per-bar intensity two and a half times the ignition path's)
    with the 6-bar return above 1.0%: by the time the 6-bar burst
    prints, the leg has often already moved a further half percent,
    while a 3-bar burst of that intensity at the 24-bar high is the
    same ignition signature measured before the lagging 12-bar,
    EMA-cross and 96-bar windows catch up, so those gates sit one
    notch looser (12-bar return above 0.5%, EMA12 within 0.6% of
    EMA48, 96-bar return above -3.0%, close within 1.0% of the
    24-bar high). Earlier means less confirmed, so pre-ignition
    probes are sized by confirmation: they enter at 40% instead of
    50% and pyramid only on a 0.5% gain or regime confirmation.
    A false burst that never proves half a percent of gain is
    carried at 40% to the probe exits instead of being doubled
    into a full-size stop-out.
  - Exits: trailing stop 2.6% from the peak close since entry, tightening
    to 0.8% after an 8% gain; close below EMA48; 12-bar momentum collapse;
    stalled-trade exit. A full position that has proven at least a 1%
    peak gain but not yet a 4% winner gain also exits when it is still
    profitable, has retraced at least 1% from its peak close, and closes
    below EMA12: a leg whose fast trend breaks after a real retrace banks
    its remaining gain instead of giving it back into the drawdown term
    of the score. Losing positions keep the slower exits, so the fast
    trend break cannot whipsaw a position out at a loss. The same
    proven-but-not-winning band also exits one step earlier on
    momentum decay: when the leg's 12-bar momentum has fallen to 60%
    or less of its peak since entry (from a peak above 1.5%), price
    has retraced at least 0.6% from its peak close and sits within
    0.5% above EMA12, the leg's momentum has broken even though the
    EMA12 cross itself still lags a step behind; full three-asset
    breadth exempts the leg, since a market-wide trend pause is not
    a leg failure. Once a position's
    peak gain reaches 4%, the momentum-collapse and stall exits are
    disabled and only the trailing stop, EMA48 break and maximum hold
    remain (winners run). Rotation to
    a challenger whose fresh momentum beats the held asset by 1.0% fires
    only while the next-step re-entry is still permitted (rotation sells
    now to buy next step; near the entry cutoff it would strand the bot
    in cash). No new entries in the last 24 steps.
  - Equity drawdown breaker at 3.5%: flatten and stop.
  - Eligibility fallback: if no trade has filled by step 230, buy 20% of
    the strongest asset once (a no-trade entry wins no prize).

The bot mirrors the harness ledger with integer math so its view of the
BTC balance, quantities and pending fills matches the grader's.
"""
import json
import sys

E12 = 10 ** 12
ASSETS = ("ETH", "SOL", "RAY")
BREADTH_R48 = 0.012
BREADTH_R24 = 0.005
BREADTH_N = 2
PROBE_PROX24 = 0.998
PROBE_R24 = 0.004
PROBE_R12 = 0.015
PROBE_SIZE = 50
TARGET_PCT = 100
PYRAMID_GAIN = 0.002
PYRAMID_R6 = 0.005
STOP = 0.026
STOP_TIGHT = 0.008
TIGHT_GAIN = 0.08
WINNER_RUN_GAIN = 0.04
PROBE_STOP = 0.020
SWITCH_MARGIN = 0.010
CD_REGIME_LOSS = 10
CD_OFF = 16
LOSS_EXTRA = 8
REENTER_PROX24 = 0.995
REENTER_R12 = 0.005
FRESH_R24_MIN = 0.010
DD_HALT = 0.035
MAX_HOLD = 200
FALLBACK_STEP = 230
FALLBACK_PCT = 20
END_STEP = 264
DIP_R24 = 0.020
DIP_STOP = 0.012
DIP_TP = 0.030
DIP_TOUCH_GAIN = 0.025
DIP_SAME_ASSET_CD = 12
BYPASS_HI48 = 0.99
R96_PROBE_MIN = -0.010
R12_EXIT = -0.010
PROBE_FAST_EXIT = -0.005
EMA12_EXIT_MIN_PEAK = 0.010
EMA12_EXIT_TRAIL = 0.010
REENTRY_GUARD_STEPS = 32
REENTRY_R24 = 0.015
IGN_PROX24 = 0.995
IGN_R6 = 0.012
IGN_R12 = 0.008
IGN_R24 = 0.0
IGN_EF_TOL = 0.997
IGN_R96_MIN = -0.025
IGN_R48_MIN = -0.005
IGN_PYRAMID_GAIN = 0.003
PRE_PROX24 = 0.990
PRE_R3 = 0.015
PRE_R6 = 0.010
PRE_R12 = 0.005
PRE_R24 = -0.005
PRE_EF_TOL = 0.994
PRE_R48_MIN = -0.005
PRE_R96_MIN = -0.030
PRE_SIZE = 40
PRE_PYRAMID_GAIN = 0.005
DECAY_TRAIL = 0.006
DECAY_RATIO = 0.6
DECAY_R12_FLOOR = 0.015
DECAY_EMA_PROX = 0.005


def value(qty, price):
    return qty * price // E12


class Bot:
    def __init__(self):
        self.btc = E12
        self.qty = {a: 0 for a in ASSETS}
        self.latest_close = {}
        self.closes = {a: [] for a in ASSETS}
        self.pending = []          # (asset, action, pct, spend_or_amt)
        self.step = -1             # index of current step (by ETH lines seen)
        self.seen_in_step = set()
        self.trades_filled = 0
        self.peak_equity = E12
        self.halted = False
        self.peak_since = {}
        self.held_since = {}
        self.entry_px = {}
        self.full = {}
        self.is_dip = {}
        self.last_exit = {a: -999 for a in ASSETS}
        self.cool_until = -1
        self.fallback_done = False
        self.peak_r12 = {}         # peak 12-bar return since entry (held)
        self.from_ign = {}         # position entered via the ignition path
        self.from_pre = {}         # position entered via the pre-ignition path

    # ----- ledger mirror -----
    def equity(self):
        e = self.btc
        for a in ASSETS:
            if self.qty[a] and a in self.latest_close:
                e += value(self.qty[a], self.latest_close[a])
        return e

    def apply_fill(self, asset, open_px):
        """Apply pending orders for `asset` at this step's open (harness
        fills every order of a step at the next step's opens, in decision
        order, before that step's first line; the bot learns each open
        when the asset's own line arrives)."""
        rest = []
        for a, action, pct, x in self.pending:
            if a != asset:
                rest.append((a, action, pct, x))
                continue
            if action == "buy":
                qty = (x * 9970 // 10000) * E12 // open_px
                if qty <= 0:
                    continue
                self.btc -= x
                self.qty[a] += qty
                self.trades_filled += 1
            else:
                amt = min(x, self.qty[a])
                if amt <= 0:
                    continue
                self.qty[a] -= amt
                self.btc += value(amt, open_px) * 9970 // 10000
                self.trades_filled += 1
        self.pending = rest

    def decide_buy(self, asset, pct):
        e = self.equity()
        spend = e * pct // 100
        pending_spend = sum(p[3] for p in self.pending if p[1] == "buy")
        if spend > self.btc - pending_spend:
            return False
        self.pending.append((asset, "buy", pct, spend))
        return True

    def decide_sell_all(self, asset):
        if asset not in self.latest_close or self.qty[asset] <= 0:
            return False
        e = self.equity()
        amt = e * E12 // self.latest_close[asset]
        amt = min(amt, self.qty[asset])
        if amt <= 0:
            return False
        self.pending.append((asset, "sell", 100, amt))
        return True

    def weight(self, asset):
        e = self.equity()
        if e <= 0 or not self.qty[asset]:
            return 0.0
        return value(self.qty[asset], self.latest_close[asset]) / e


def ema_last(xs, n):
    k = 2.0 / (n + 1)
    e = None
    for x in xs:
        e = x if e is None else x * k + e * (1 - k)
    return e


def ret_n(xs, n):
    if len(xs) <= n:
        return None
    return xs[-1] / xs[-1 - n] - 1.0


class Strategy:
    """Breadth-regime momentum rotation with probes, dip entries, breaker."""

    def __init__(self, bot):
        self.bot = bot

    def indicators(self, asset):
        xs = self.bot.closes[asset]
        if len(xs) < 50:
            return None
        ef = ema_last(xs, 12)
        es = ema_last(xs, 48)
        r12 = ret_n(xs, 12)
        r24 = ret_n(xs, 24)
        return {
            "ef": ef, "es": es, "close": xs[-1],
            "hi24": max(xs[-24:]), "hi48": max(xs[-48:]),
            "r3": ret_n(xs, 3),
            "r6": ret_n(xs, 6), "r12": r12, "r24": r24,
            "r48": ret_n(xs, 48), "r96": ret_n(xs, 96),
            "fresh": (r12 or 0.0) + (r24 or 0.0),
        }

    def all_info(self):
        info = {}
        for a in ASSETS:
            ia = self.indicators(a)
            if ia is not None:
                info[a] = ia
        return info

    @staticmethod
    def breadth_count(info):
        return sum(1 for a in info
                   if info[a]["r48"] is not None
                   and info[a]["r48"] > BREADTH_R48
                   and info[a]["r24"] is not None
                   and info[a]["r24"] > BREADTH_R24
                   and info[a]["ef"] > info[a]["es"])

    @staticmethod
    def regime_on(info):
        return Strategy.breadth_count(info) >= BREADTH_N

    def _r24_gate(self, asset, base):
        gate = base
        if (asset is not None
                and self.bot.step - self.bot.last_exit[asset]
                < REENTRY_GUARD_STEPS):
            # Re-entry guard: shortly after an exit, a probe on the same
            # asset needs a re-established 24-bar trend, not just a bounce.
            gate = max(gate, REENTRY_R24)
        return gate

    def standard_probe_ok(self, i, asset=None):
        ema_ok = i["ef"] > i["es"] or i["close"] >= i["hi48"] * BYPASS_HI48
        return (i["close"] >= i["hi24"] * PROBE_PROX24
                and i["r24"] is not None
                and i["r24"] > self._r24_gate(asset, PROBE_R24)
                and i["r12"] is not None and i["r12"] > PROBE_R12
                and ema_ok and i["close"] > i["es"]
                and i["r96"] is not None and i["r96"] > R96_PROBE_MIN)

    def ignition_ok(self, i, asset=None):
        """Fast ignition path: a 6-bar acceleration burst at the 24-bar
        high. The standard path's EMA-cross, 12-bar and 96-bar gates
        lag ignition moves by one to two steps; a burst above 1.2% in
        6 bars with price above EMA48, the fast EMA essentially at the
        slow one and the 48/96-bar trends not deeply negative is the
        same ignition signature on the fast timescale. The re-entry
        guard applies unchanged."""
        return (i["close"] >= i["hi24"] * IGN_PROX24
                and i["r6"] is not None and i["r6"] > IGN_R6
                and i["r12"] is not None and i["r12"] > IGN_R12
                and i["r24"] is not None
                and i["r24"] > self._r24_gate(asset, IGN_R24)
                and i["close"] > i["es"]
                and i["ef"] >= i["es"] * IGN_EF_TOL
                and i["r48"] is not None and i["r48"] > IGN_R48_MIN
                and i["r96"] is not None and i["r96"] > IGN_R96_MIN)

    def pre_ignition_ok(self, i, asset=None):
        """Pre-ignition path: a 3-bar acceleration burst above 1.5% at
        the 24-bar high. The burst's per-bar intensity is two and a
        half times the ignition path's 6-bar threshold, so it is the
        same ignition signature measured before the lagging windows
        catch up: the 12-bar, EMA-cross, proximity and 96-bar gates
        sit one notch looser than the ignition path's, while the
        6-bar return must still confirm above 1.0% and the 48-bar
        trend must not be deeply negative. The re-entry guard applies
        unchanged. Pre-ignition entries are sized by confirmation
        (40%, pyramid only on a 0.5% gain or regime confirmation):
        entering a step earlier is worth less if a false burst is
        doubled at full size before it has proved anything."""
        return (i["close"] >= i["hi24"] * PRE_PROX24
                and i["r3"] is not None and i["r3"] > PRE_R3
                and i["r6"] is not None and i["r6"] > PRE_R6
                and i["r12"] is not None and i["r12"] > PRE_R12
                and i["r24"] is not None
                and i["r24"] > self._r24_gate(asset, PRE_R24)
                and i["close"] > i["es"]
                and i["ef"] >= i["es"] * PRE_EF_TOL
                and i["r48"] is not None and i["r48"] > PRE_R48_MIN
                and i["r96"] is not None and i["r96"] > PRE_R96_MIN)

    def probe_ok(self, i, asset=None):
        return (self.standard_probe_ok(i, asset)
                or self.ignition_ok(i, asset)
                or self.pre_ignition_ok(i, asset))

    @staticmethod
    def regime_ok(i):
        return (i["r48"] is not None and i["r48"] > BREADTH_R48
                and i["ef"] > i["es"] and i["close"] > i["es"]
                and i["r96"] is not None and i["r96"] > 0.0)

    @staticmethod
    def fresh_ok(i):
        return (i["close"] >= i["hi24"] * REENTER_PROX24
                and i["r12"] is not None and i["r12"] > REENTER_R12
                and i["r24"] is not None and i["r24"] > FRESH_R24_MIN
                and Strategy.regime_ok(i))

    def dip_ok(self, asset, i):
        return (self.bot.step - self.bot.last_exit[asset] >= DIP_SAME_ASSET_CD
                and i["close"] <= i["ef"]
                and i["r24"] is not None and i["r24"] > DIP_R24
                and i["r48"] is not None and i["r48"] > BREADTH_R48
                and i["ef"] > i["es"] and i["close"] > i["es"]
                and i["r12"] is not None and i["r12"] > -0.005
                and i["r96"] is not None and i["r96"] > 0.0)

    def near_dip(self, asset, i):
        """Stale-info dip proximity for an asset whose line has not yet
        arrived this step: it may become the better dip candidate once
        its fresh close lands, so earlier dip entries defer to it."""
        return (self.bot.step - self.bot.last_exit[asset] >= DIP_SAME_ASSET_CD
                and i["close"] <= i["ef"] * 1.008
                and i["r24"] is not None and i["r24"] > DIP_R24
                and i["r48"] is not None and i["r48"] > BREADTH_R48
                and i["ef"] > i["es"] and i["close"] > i["es"]
                and i["r12"] is not None and i["r12"] > -0.005
                and i["r96"] is not None and i["r96"] > 0.0)

    def _exit(self, asset, regime):
        """Register a full exit of `asset`; set cooldowns; return decision."""
        bot = self.bot
        gain_now = (bot.closes[asset][-1] / bot.entry_px[asset] - 1.0
                    if asset in bot.entry_px else 0.0)
        if not bot.decide_sell_all(asset):
            return {"action": "hold"}
        bot.last_exit[asset] = bot.step
        bot.peak_since.pop(asset, None)
        bot.held_since.pop(asset, None)
        bot.entry_px.pop(asset, None)
        bot.full.pop(asset, None)
        bot.is_dip.pop(asset, None)
        bot.peak_r12.pop(asset, None)
        bot.from_ign.pop(asset, None)
        bot.from_pre.pop(asset, None)
        loss = gain_now < 0
        if regime:
            bot.cool_until = bot.step + (1 if not loss else CD_REGIME_LOSS)
        else:
            bot.cool_until = bot.step + CD_OFF + (LOSS_EXTRA if loss else 0)
        return {"action": "sell", "pct": 100}

    def _enter(self, asset, pct, is_dip, from_ign=False, from_pre=False):
        bot = self.bot
        if not bot.decide_buy(asset, pct):
            return {"action": "hold"}
        bot.peak_since[asset] = bot.closes[asset][-1]
        bot.held_since[asset] = bot.step
        bot.entry_px[asset] = bot.closes[asset][-1]
        bot.full[asset] = not is_dip and pct >= TARGET_PCT
        bot.is_dip[asset] = is_dip
        bot.from_ign[asset] = from_ign
        bot.from_pre[asset] = from_pre
        if is_dip:
            bot.full[asset] = True
        return {"action": "buy", "pct": pct}

    def on_line(self, asset):
        """Return the decision dict for the line just processed."""
        bot = self.bot
        hold = {"action": "hold"}
        eq = bot.equity()
        if eq > bot.peak_equity:
            bot.peak_equity = eq
        dd = 1.0 - eq / bot.peak_equity if bot.peak_equity else 0.0

        held = bot.weight(asset) > 0.005
        any_held = any(bot.weight(a) > 0.005 for a in ASSETS)
        pending_buy = any(p[1] == "buy" for p in bot.pending)

        # Drawdown breaker: flatten this asset now, halt afterwards.
        if dd >= DD_HALT:
            bot.halted = True
        if bot.halted:
            if held:
                return self._exit(asset, False)
            return hold

        info = self.all_info()
        if asset not in info:
            return hold
        regime = self.regime_on(info)
        ind = info[asset]

        # Dip positions upgrade to momentum on a fresh breakout.
        was_dip = bool(bot.is_dip.get(asset))
        if held and was_dip and self.fresh_ok(ind):
            bot.is_dip[asset] = False

        # Exit rules for the held asset (decided on its own line).
        if held:
            xs = bot.closes[asset]
            if ind["r12"] is not None:
                bot.peak_r12[asset] = max(bot.peak_r12.get(asset, ind["r12"]),
                                          ind["r12"])
            peak = max(bot.peak_since.get(asset, xs[-1]), xs[-1])
            bot.peak_since[asset] = peak
            trail = xs[-1] / peak - 1.0
            ep = bot.entry_px.get(asset, xs[-1])
            gain = peak / ep - 1.0
            gain_now = xs[-1] / ep - 1.0
            age = bot.step - bot.held_since.get(asset, bot.step)
            if bot.is_dip.get(asset):
                touch = xs[-1] >= ind["ef"] * 1.003 and gain_now >= DIP_TOUCH_GAIN
                exit_now = (trail <= -DIP_STOP or gain_now >= DIP_TP or touch
                            or xs[-1] < ind["es"] or age >= MAX_HOLD)
            elif bot.full.get(asset):
                st = STOP_TIGHT if gain >= TIGHT_GAIN else STOP
                stall = gain_now < 0.010 and (ind["r12"] or 0.0) < 0 and age >= 24
                r12_exit = (ind["r12"] is not None and ind["r12"] < R12_EXIT)
                if gain >= WINNER_RUN_GAIN:
                    # Winner-run: a position up 4%+ at its peak exits only
                    # on the trailing stop, an EMA48 break or maximum hold;
                    # short-term momentum dips no longer shake it out.
                    stall = False
                    r12_exit = False
                # Profit-protection exit: a proven-but-not-winning leg
                # (peak gain 1-4%) that is still profitable, has retraced
                # at least 1% from its peak close and closes below EMA12
                # has lost its fast trend; bank the remaining gain rather
                # than giving it back into the score's drawdown term.
                ema12_exit = (EMA12_EXIT_MIN_PEAK <= gain < WINNER_RUN_GAIN
                              and gain_now > 0
                              and trail <= -EMA12_EXIT_TRAIL
                              and xs[-1] < ind["ef"])
                # Momentum-decay exit: the same proven-but-not-winning
                # band, one step earlier than the EMA12 break. When the
                # leg's 12-bar momentum has fallen to 60% or less of
                # its peak since entry (from a peak above 1.5%), price
                # has retraced at least 0.6% and sits within 0.5%
                # above EMA12, momentum has broken while the EMA cross
                # still lags. Full three-asset breadth exempts the leg:
                # a market-wide pause is not a leg failure. A position
                # that was a dip at this line's start is exempt too —
                # dip exits govern it until the upgrade has held.
                peak_r12 = bot.peak_r12.get(asset)
                decay_exit = (not was_dip
                              and EMA12_EXIT_MIN_PEAK <= gain < WINNER_RUN_GAIN
                              and gain_now > 0
                              and trail <= -DECAY_TRAIL
                              and peak_r12 is not None
                              and peak_r12 > DECAY_R12_FLOOR
                              and ind["r12"] is not None
                              and ind["r12"] <= DECAY_RATIO * peak_r12
                              and xs[-1] < ind["ef"] * (1 + DECAY_EMA_PROX)
                              and self.breadth_count(info) < 3)
                exit_now = (trail <= -st or xs[-1] < ind["es"]
                            or r12_exit or ema12_exit or decay_exit
                            or age >= MAX_HOLD or stall)
            else:
                exit_now = (trail <= -PROBE_STOP or xs[-1] < ind["es"]
                            or (ind["r12"] is not None and ind["r12"] < R12_EXIT)
                            or (ind["r6"] is not None and ind["r6"] < PROBE_FAST_EXIT)
                            or age >= MAX_HOLD)
            if exit_now:
                return self._exit(asset, regime)
            # Pyramid a probe to ~100% (size capped by available BTC).
            # Ignition-origin probes pyramid more strictly: only on a
            # 0.3% gain or regime confirmation. A 6-bar burst that has
            # not yet made money is the shape of a false ignition, so
            # the 6-bar trigger alone never doubles an ignition probe.
            # Pre-ignition probes, entered a step earlier on a 3-bar
            # burst, must prove more: a 0.5% gain or regime
            # confirmation. The stricter proof is what pays for the
            # earlier entry — false 3-bar bursts rarely reach half a
            # percent of gain, so they stay at 40% into the probe
            # exits instead of cascading at full size.
            if not bot.full.get(asset) and not bot.is_dip.get(asset):
                if bot.from_pre.get(asset):
                    pyr = gain_now >= PRE_PYRAMID_GAIN or regime
                elif bot.from_ign.get(asset):
                    pyr = gain_now >= IGN_PYRAMID_GAIN or regime
                else:
                    pyr = (gain_now >= PYRAMID_GAIN or regime
                           or (ind["r6"] is not None
                               and ind["r6"] > PYRAMID_R6))
                if pyr:
                    e = bot.equity()
                    max_pct = int(bot.btc * 100 // e) if e > 0 else 0
                    need_pct = int(round((TARGET_PCT / 100 - bot.weight(asset)) * 100))
                    pct = min(need_pct, max_pct)
                    if pct >= 20 and bot.decide_buy(asset, pct):
                        old_w = bot.weight(asset)
                        new_w = old_w + pct / 100 * 0.997
                        if new_w > 0:
                            bot.entry_px[asset] = (
                                (old_w * ep + (new_w - old_w) * xs[-1]) / new_w)
                        bot.full[asset] = True
                        return {"action": "buy", "pct": pct}
                return hold
            # Rotation to a stronger fresh challenger. Rotation sells now
            # to buy the challenger next step, so it only fires while that
            # re-entry is still permitted; past the entry cutoff a rotation
            # exit would strand the bot in cash for the rest of the window.
            if bot.full.get(asset) and not bot.is_dip.get(asset):
                cands = [a for a in info if a != asset and self.fresh_ok(info[a])]
                if cands:
                    best = max(cands, key=lambda a: info[a]["fresh"])
                    if (bot.step + 1 < END_STEP
                            and info[best]["fresh"] > ind["fresh"] + SWITCH_MARGIN):
                        dec = self._exit(asset, regime)
                        if dec["action"] == "sell":
                            bot.cool_until = bot.step + 1
                        return dec
            return hold

        # Entries only when flat, no buy pending, cooldown over, not late.
        if any_held or pending_buy or bot.step < bot.cool_until:
            return self._fallback(asset, info, hold)
        if bot.step >= END_STEP:
            return hold
        # Assets whose lines arrive later this step are judged on stale
        # closes; defer an entry when a later asset may outrank this one
        # once its fresh close lands (its own line decides instead).
        later = [b for b in ASSETS[ASSETS.index(asset) + 1:] if b in info]
        if regime:
            cands = [a for a in info if self.fresh_ok(info[a])]
            if cands:
                best = max(cands, key=lambda a: info[a]["fresh"])
                if best == asset:
                    if any(self.fresh_ok(info[b])
                           and info[b]["fresh"] > ind["fresh"] for b in later):
                        return hold
                    return self._enter(asset, TARGET_PCT, False)
                return hold
            dcands = [a for a in info if self.dip_ok(a, info[a])]
            if dcands:
                best = min(dcands, key=lambda a: info[a]["r24"])
                if best == asset:
                    # A later asset near its dip zone may outrank this one
                    # once its fresh close lands (a dip close lowers its
                    # 24-bar return); let its own line decide.
                    if any(self.near_dip(b, info[b]) for b in later):
                        return hold
                    return self._enter(asset, TARGET_PCT, True)
            return hold
        cands = [a for a in info if self.probe_ok(info[a], a)]
        if cands:
            best = max(cands, key=lambda a: info[a]["fresh"])
            if best == asset:
                if any(self.probe_ok(info[b], b)
                       and info[b]["fresh"] > ind["fresh"] for b in later):
                    return hold
                via_ign = (self.ignition_ok(ind, asset)
                           and not self.standard_probe_ok(ind, asset))
                via_pre = (not via_ign
                           and not self.standard_probe_ok(ind, asset)
                           and self.pre_ignition_ok(ind, asset))
                # Confirmation-scaled sizing: a pre-ignition entry is
                # a step earlier and a step less confirmed than an
                # ignition entry, so it starts at 40% and must prove
                # a 0.5% gain before pyramiding (see pyramid rules).
                size = PRE_SIZE if via_pre else PROBE_SIZE
                return self._enter(asset, size, False,
                                   from_ign=via_ign or via_pre,
                                   from_pre=via_pre)
        return self._fallback(asset, info, hold)

    def _fallback(self, asset, info, hold):
        """Guarantee at least one filled trade (prize eligibility)."""
        bot = self.bot
        if (bot.fallback_done or bot.trades_filled > 0
                or bot.step < FALLBACK_STEP
                or any(p[1] == "buy" for p in bot.pending)
                or any(bot.weight(a) > 0.005 for a in ASSETS)):
            return hold
        best = None
        best_r48 = None
        for a in ASSETS:
            ia = info.get(a)
            if ia is None or ia["r48"] is None:
                continue
            if best_r48 is None or ia["r48"] > best_r48:
                best, best_r48 = a, ia["r48"]
        if best == asset:
            dec = self._enter(asset, FALLBACK_PCT, False)
            if dec["action"] == "buy":
                bot.fallback_done = True
                bot.full[asset] = False
            return dec
        return hold


def main():
    bot = Bot()
    strat = Strategy(bot)
    out = sys.stdout
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
            asset = msg["asset"]
            open_px = int(msg["open"])
            close_px = int(msg["close"])
        except Exception:
            out.write('{"action":"hold"}\n')
            out.flush()
            continue
        if asset not in ASSETS or open_px <= 0 or close_px <= 0:
            # Unknown asset or a non-positive price cannot be a real
            # candle; answer hold without touching state (a zero price
            # would divide by zero in fill and return math).
            out.write('{"action":"hold"}\n')
            out.flush()
            continue
        # Step tracking: a step's lines arrive ETH, SOL, RAY. A new step
        # starts when an asset repeats within the current step set.
        if asset in bot.seen_in_step:
            bot.step += 1
            bot.seen_in_step = set()
        if bot.step < 0:
            bot.step = 0
        bot.seen_in_step.add(asset)
        # Fills for this asset land at this open, before its decision.
        bot.apply_fill(asset, open_px)
        bot.latest_close[asset] = close_px
        bot.closes[asset].append(close_px)
        decision = strat.on_line(asset)
        out.write(json.dumps(decision, separators=(",", ":")) + "\n")
        out.flush()


if __name__ == "__main__":
    main()
