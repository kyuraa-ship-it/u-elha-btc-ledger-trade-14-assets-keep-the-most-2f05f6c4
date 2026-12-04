#!/usr/bin/env python3
"""BTC Ledger bot (btc-ledger/v1): breakout rotation vs BTC.

Reads one JSON candle line per asset on stdin (ETH, SOL, RAY per 15m step,
prices in pBTC per unit), answers exactly one JSON decision per line.

Strategy summary (see STRATEGY.md):
  - Enter the strongest asset only on a confirmed breakout: close at the
    48-bar high, 48-bar return > 1.8% vs BTC, EMA12 above EMA48. Buy 40%.
  - Exit on a 2.2% trailing stop from the peak close since entry, a close
    below EMA48, or after 120 bars. 24-bar cooldown after any exit.
  - Equity drawdown breaker at 3.5%: flatten and stop (score = F*(1-D)).
  - Eligibility fallback: if no trade has filled by step 230, buy 20% of
    the strongest asset once and hold (a no-trade entry wins no prize).

The bot mirrors the harness ledger with integer math so its view of the
BTC balance, quantities and pending fills matches the grader's.
"""
import json
import sys

E12 = 10 ** 12
ASSETS = ("ETH", "SOL", "RAY")
LOOK = 48
MOM_MIN = 0.018
TARGET_PCT = 40
STOP = 0.022
MAX_HOLD = 120
COOLDOWN = 24
DD_BREAK = 0.035
FALLBACK_STEP = 230
FALLBACK_PCT = 20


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
        self.cool_until = -1
        self.fallback_done = False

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
        return 0.0
    return xs[-1] / xs[-1 - n] - 1.0


class Strategy:
    """Breakout rotation with drawdown breaker; wraps Bot state."""

    def __init__(self, bot):
        self.bot = bot

    def indicators(self, asset):
        xs = self.bot.closes[asset]
        if len(xs) < LOOK + 2:
            return None
        ef = ema_last(xs, 12)
        es = ema_last(xs, 48)
        return {
            "ef": ef, "es": es, "close": xs[-1],
            "hi": max(xs[-LOOK:]),
            "mom": ret_n(xs, LOOK),
            "score": ret_n(xs, LOOK) + (ef - es) / es,
        }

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
        if dd >= DD_BREAK:
            bot.halted = True
        if bot.halted:
            if held and bot.decide_sell_all(asset):
                bot.peak_since.pop(asset, None)
                bot.held_since.pop(asset, None)
                return {"action": "sell", "pct": 100}
            return hold

        ind = self.indicators(asset)

        # Exit rules for the held asset (decided on its own line).
        if held and ind is not None:
            xs = bot.closes[asset]
            peak = max(bot.peak_since.get(asset, xs[-1]), xs[-1])
            bot.peak_since[asset] = peak
            trail = xs[-1] / peak - 1.0
            age = bot.step - bot.held_since.get(asset, bot.step)
            if trail <= -STOP or xs[-1] < ind["es"] or age >= MAX_HOLD:
                if bot.decide_sell_all(asset):
                    bot.peak_since.pop(asset, None)
                    bot.held_since.pop(asset, None)
                    bot.cool_until = bot.step + COOLDOWN
                    return {"action": "sell", "pct": 100}
            return hold

        # Entries only when flat, no buy pending, cooldown over.
        if any_held or pending_buy or bot.step < bot.cool_until:
            return self._fallback(asset, hold)

        best = None
        best_score = None
        for a in ASSETS:
            ia = self.indicators(a)
            if ia is None:
                continue
            if (ia["close"] >= ia["hi"] * 0.999 and ia["mom"] > MOM_MIN
                    and ia["ef"] > ia["es"]):
                if best_score is None or ia["score"] > best_score:
                    best, best_score = a, ia["score"]
        if best == asset and bot.decide_buy(asset, TARGET_PCT):
            bot.peak_since[asset] = bot.closes[asset][-1]
            bot.held_since[asset] = bot.step
            return {"action": "buy", "pct": TARGET_PCT}
        return self._fallback(asset, hold)

    def _fallback(self, asset, hold):
        """Guarantee at least one filled trade (prize eligibility)."""
        bot = self.bot
        if (bot.fallback_done or bot.trades_filled > 0
                or bot.step < FALLBACK_STEP
                or any(p[1] == "buy" for p in bot.pending)
                or any(bot.weight(a) > 0.005 for a in ASSETS)):
            return hold
        best = None
        best_mom = None
        for a in ASSETS:
            xs = bot.closes[a]
            if len(xs) < LOOK + 2:
                continue
            m = ret_n(xs, LOOK)
            if best_mom is None or m > best_mom:
                best, best_mom = a, m
        if best == asset and bot.decide_buy(asset, FALLBACK_PCT):
            bot.fallback_done = True
            bot.peak_since[asset] = bot.closes[asset][-1]
            bot.held_since[asset] = bot.step
            return {"action": "buy", "pct": FALLBACK_PCT}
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
        if asset not in ASSETS:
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
