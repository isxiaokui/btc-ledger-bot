#!/usr/bin/env python3
"""BTC Ledger entry bot: dip-buying with trend filter and tight exits.

Strategy (see STRATEGY.md for the reasoning):
  * Hold one position at a time, all-in (100% of holdings).
  * Buy the asset whose price fell most over the last 4 candles (1 hour),
    but only if the fall is at least 1.5% AND its 24-candle (6 hour) return
    is positive (a dip inside an uptrend, not a falling knife).
  * Sell when the close is +2% above the entry fill price (take profit),
    or -0.8% below it (stop loss), or 0.3% below the highest close since
    entry (trailing stop), or after 8 candles (2 hours) at most.
  * Brake: if equity falls 2% below its peak since the book was last flat,
    sell the position.

Protocol: one JSON line in per 15-minute candle, one JSON line out.
Prices are integer strings in pBTC per whole unit. Deterministic, no
network, no clock, no randomness; Python 3.13 stdlib only.
"""

import json
import sys

UNIVERSE = ["ETH", "SOL", "RAY"]
STEP_MS = 15 * 60_000
PBTC = 10 ** 12
FEE_NUM = 9970  # after_fee(x) = x * 9970 // 10000  (0.3% fee)

# Strategy parameters (chosen on the practice window, validated on halves).
DIP_R4 = -0.015     # buy only on a >= 1.5% drop over the last 4 candles
TREND_R24 = 0.0     # ... and only when the 24-candle return is positive
TAKE = 0.020        # take profit: +2% over the entry fill price
STOP = 0.008        # stop loss: -0.8% under the entry fill price
TRAIL = 0.003       # trailing stop: 0.3% below the peak close since entry
MAX_HOLD = 8        # give up after 8 candles (2 hours)
BUY_PCT = 100       # all-in, one position at a time
BRAKE = 0.02        # sell if equity falls 2% below its peak since flat


def after_fee(x):
    return (x * FEE_NUM) // 10_000


class Mirror:
    """The bot's own copy of the ledger, kept in lockstep with the engine.

    A buy decided now reserves its spend at once (btc -= spend); the fill
    at the next step's open only fixes the quantity bought. A sell decided
    now reserves its quantity at once (qty -= q); the fill only fixes the
    proceeds. A pending order that misses its fill window (its asset's next
    line arrives more than one step later) is reversed. All money is integer
    pBTC / integer 10^-12 units; floats only for signals.
    """

    def __init__(self):
        self.btc = PBTC
        self.qty = {a: 0 for a in UNIVERSE}
        self.latest = {a: 0 for a in UNIVERSE}
        self.pending = {}  # asset -> (side, amount, t_decided)
        self.last_t = None
        self.hist = {a: [] for a in UNIVERSE}
        self.entry = {a: None for a in UNIVERSE}  # (fill price, t)
        self.peak = {a: 0 for a in UNIVERSE}

    def on_line(self, cd):
        asset, t, o, c = cd["asset"], cd["t"], cd["o"], cd["c"]
        p = self.pending.get(asset)
        if p is not None:
            side, amount, t0 = p
            if t == t0 + STEP_MS:
                if side == "buy":
                    q = (after_fee(amount) * PBTC) // o
                    if q > 0:
                        self.qty[asset] += q
                        self.entry[asset] = (o, t)
                        self.peak[asset] = o
                    else:  # zero-qty fill: give the spend back
                        self.btc += amount
                else:
                    self.btc += after_fee((amount * o) // PBTC)
                    if self.qty[asset] == 0:
                        self.entry[asset] = None
                        self.peak[asset] = 0
                del self.pending[asset]
            elif t > t0 + STEP_MS:
                # fill window missed (no candle next step): reverse reservation
                if side == "buy":
                    self.btc += amount
                else:
                    self.qty[asset] += amount
                    if self.qty[asset] > 0 and self.entry[asset] is None:
                        self.entry[asset] = (self.latest[asset], t)
                del self.pending[asset]
        self.latest[asset] = c
        self.hist[asset].append(c)
        if self.qty[asset] > 0:
            self.peak[asset] = max(self.peak[asset], c)
        self.last_t = t

    def equity(self):
        e = self.btc
        for a in UNIVERSE:
            if self.qty[a] > 0:
                e += (self.qty[a] * self.latest[a]) // PBTC
        return e

    def position_value(self, asset):
        return (self.qty[asset] * self.latest[asset]) // PBTC

    def held_assets(self):
        """Assets with a meaningful position. A sell can leave a few units
        of dust (integer flooring); dust is worth ~0 and must not count as
        holding, or the bot would keep 'selling' it and never re-enter."""
        e = self.equity()
        floor = max(10 ** 9, e // 1000)  # 0.001 BTC, or 0.1% of holdings
        return [a for a in UNIVERSE if self.position_value(a) > floor]

    def can_buy(self, pct):
        return (self.equity() * pct) // 100 <= self.btc

    def decide_buy(self, asset, pct):
        spend = (self.equity() * pct) // 100
        if spend > self.btc or spend <= 0:
            return None
        self.btc -= spend
        self.pending[asset] = ("buy", spend, self.last_t)
        return '{"action":"buy","pct":%d}' % pct

    def decide_sell(self, asset, pct):
        if self.qty[asset] <= 0:
            return None
        want = (self.equity() * pct) // 100
        q = (want * PBTC) // self.latest[asset] if self.latest[asset] else 0
        q = min(q, self.qty[asset])
        if q <= 0:
            return None
        self.qty[asset] -= q
        self.pending[asset] = ("sell", q, self.last_t)
        return '{"action":"sell","pct":%d}' % pct

    @staticmethod
    def hold():
        return '{"action":"hold"}'


class DipBot:
    """Buy deep dips inside uptrends; exit fast on a small profit or loss."""

    def __init__(self):
        self.m = Mirror()
        self.equity_peak = PBTC
        self.hold_since = None  # candle step at which the position was entered

    def _ret(self, asset, h):
        hist = self.m.hist[asset]
        if len(hist) < h + 1:
            return None
        return hist[-1] / hist[-1 - h] - 1.0

    def _dip(self, asset):
        r4 = self._ret(asset, 4)
        if r4 is None or r4 > DIP_R4:
            return False
        r24 = self._ret(asset, 24)
        if r24 is None or r24 <= TREND_R24:
            return False
        return True

    def decide(self, step, cd):
        m = self.m
        m.on_line(cd)
        asset, c = cd["asset"], cd["c"]
        e = m.equity()
        held = m.held_assets()
        # The brake's peak is re-based whenever the book is flat: a give-back
        # already banked from a closed position must not stop a fresh one.
        if held:
            self.equity_peak = max(self.equity_peak, e)
        else:
            self.equity_peak = e
        if e < self.equity_peak * (1 - BRAKE) and asset in held:
            return m.decide_sell(asset, 100) or Mirror.hold()
        if len(m.hist[asset]) < 25:
            return Mirror.hold()
        if held:
            h = held[0]
            if asset != h:
                return Mirror.hold()
            entry = m.entry[h]
            if entry:
                ep = entry[0]
                if c >= ep * (1 + TAKE):
                    return m.decide_sell(h, 100) or Mirror.hold()
                if c <= ep * (1 - STOP):
                    return m.decide_sell(h, 100) or Mirror.hold()
            if c <= m.peak[h] * (1 - TRAIL):
                return m.decide_sell(h, 100) or Mirror.hold()
            if self.hold_since is not None and step - self.hold_since >= MAX_HOLD:
                return m.decide_sell(h, 100) or Mirror.hold()
            return Mirror.hold()
        # In cash: buy the deepest qualifying dip, on its own line.
        if not self._dip(asset):
            return Mirror.hold()
        best, best_r = None, None
        for a in UNIVERSE:
            if not self._dip(a):
                continue
            r = self._ret(a, 4)
            if best_r is None or r < best_r:
                best_r, best = r, a
        if best != asset:
            return Mirror.hold()
        if not m.can_buy(BUY_PCT):
            return Mirror.hold()
        d = m.decide_buy(asset, BUY_PCT)
        if d:
            # The buy fills at the next candle's open, so the position only
            # exists from step+1; the MAX_HOLD cap counts from the fill.
            self.hold_since = step + 1
            return d
        return Mirror.hold()


def main():
    bot = DipBot()
    out = sys.stdout
    step = 0
    cur_t = None
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            x = json.loads(line)
            cd = {
                "asset": x["asset"],
                "t": int(x["t"]),
                "o": int(x["open"]),
                "h": int(x["high"]),
                "l": int(x["low"]),
                "c": int(x["close"]),
            }
        except Exception:
            out.write(Mirror.hold() + "\n")
            out.flush()
            continue
        if cur_t is None:
            cur_t = cd["t"]
        elif cd["t"] != cur_t:
            # a new 15-minute candle step (all assets in a step share one t)
            cur_t = cd["t"]
            step += 1
        out.write(bot.decide(step, cd) + "\n")
        out.flush()


if __name__ == "__main__":
    main()
