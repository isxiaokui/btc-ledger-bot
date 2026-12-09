# BTC Ledger — DipBot strategy

## What the bot does, in plain words

The bot holds **one position at a time, all-in (100% of holdings)**, and only
trades when a clear, measured pattern appears:

1. **Buy — a deep dip inside an uptrend.**
   An asset's price fell at least **1.5% over the last 4 candles (1 hour)**,
   while its return over the last **24 candles (6 hours) is still positive**.
   If several assets qualify, it buys the one that fell the most, on that
   asset's own line. This is a mean-reversion bet: a sharp 1-hour drop inside
   a 6-hour uptrend tends to bounce back part of the way within a few hours.
   The 6-hour filter matters — dips in a falling market (a falling knife)
   bounce far less reliably, so they are skipped.

2. **Sell — take a small profit, or cut a small loss, fast.**
   * **+2%** above the entry fill price: take the profit.
   * **−0.8%** below the entry fill price: stop loss.
   * **0.3%** below the highest close since entry: trailing stop (locks in
     most of a bounce if it turns).
   * **8 candles (2 hours)** maximum: if the bounce has not happened by
     then, give up and free the capital.

3. **Brake — a 2% equity drawdown guard.** If equity falls 2% below its
   peak *since the book was last flat*, sell. The peak is re-based whenever
   the book is flat, so a give-back already banked from a closed position
   cannot stop a fresh position (a give-back that is already locked in is
   not something a new trade can undo).

The bot keeps its own mirror of the ledger (integer pBTC / 10⁻¹² units,
exactly the engine's arithmetic) so it always knows its real BTC balance
and positions, including orders still waiting to fill at the next open.
A sell can leave a few units of dust from integer flooring; dust worth
under 0.001 BTC is ignored when deciding whether a position is held.

## Why this should generalise to the final window

The rules are simple, few, and built on structure measured across the whole
practice window — not on any single price move:

* **15-minute returns mean-revert** (lag-1 autocorrelation −0.13 for ETH,
  −0.16 for SOL): after a sharp 1-hour drop, the next few candles tend to
  retrace. Deep dips (≥1.5% in 4 candles) bounced on average +0.8–1.6%
  within 8 candles in the practice window.
* **Shallower dips do not pay.** Loosening the entry to −1.0% or −0.6%
  drops the practice score below 1.0 — the bounce is too small to cover the
  0.3% fee per trade and the losses when the dip keeps falling. So the
  threshold stays at −1.5%, even though it means only a handful of trades.
* **The trend filter pays.** Requiring a positive 24-candle return lifts the
  practice score from 1.020 to 1.043 and cuts drawdown from 1.41% to 0.31%.
* **The exits are what keep the drawdown tiny.** The take-profit, stop,
  trailing stop and 8-candle cap together held the worst drawdown to
  **0.31%** on practice, versus 2.45% for buy-and-hold. The score is
  final BTC × (1 − worst drawdown), so a small drawdown is worth as much
  as extra return.
* **Stability across halves.** The same rules score 1.0115 on the first
  half of practice (2 trades) and 1.0284 on the second half (4 trades) —
  positive in both, with ~0.3% drawdown in each. The bot is not a
  one-half fluke.

## What it does NOT do

* It does not memorise practice prices, dates, or a trade schedule. The
  rules are the same for any window.
* It does not chase the trend (momentum entries scored worse and with a
  much larger drawdown), and it does not hold a permanent core position
  (buy-and-hold scored a little higher on this one window only because the
  window drifted up 7–10%; it has no exit and loses that edge if the final
  window drifts down).

## Practice-window results (exact ledger replay)

| | Score | Final BTC | Worst drawdown | Trades |
|---|---|---|---|---|
| Full window (288 steps) | **1.0434** | 1.0467 | 0.31% | 6 (3 round trips) |
| First half (steps 0–143) | 1.0115 | 1.0146 | 0.30% | 2 |
| Second half (steps 144–287) | 1.0284 | 1.0316 | 0.31% | 4 |

All three round trips hit the +2% take-profit (RAY, then SOL twice).
No stop-loss and no brake was triggered on practice.

## Revision (Dec 9): validation sweep

The entry was first written in one pass, so the platform's check asked
for a real revision. I ran the entry through the exact ledger replica
and tested every change I could think of before touching the code:

* **Take-profit:** 2% is the optimum — 1.5% scores 1.0358, 2.5% scores
  1.0008, 3% scores 1.0044. The bounce after a dip is short; a higher
  target is rarely reached and a lower one leaves money behind.
* **Dip threshold:** −1.5% is the optimum — −2.0% scores 0.9983 (too
  few trades), −1.2% scores 0.9765 (too many losers).
* **Trend horizon:** 24 candles is the optimum — 12 or 48 both score
  1.0284, each missing the first-half trade.
* **Stop / trailing / hold levels:** −0.8%, 0.3% and 8 candles never
  bind on practice, so they are pure risk controls for the unseen
  window, not fitted values.
* **Waiting for confirmation hurts:** requiring a 1-candle uptick
  before buying scores 0.9760 with only 1 round trip — the bounce is
  fast, and waiting a candle misses it. Buy the dip at once.
* **Exits on the candle range hurt:** triggering take-profit on the
  high and stops on the low scores 0.9785 (intra-candle noise
  whipsaws the stops); take-profit on the high alone scores 1.0221
  (the fill lags a candle behind the spike). Close-based exits only.
* **Strongest-trend selection is identical** (1.0434): only one asset
  qualifies at a time on practice, so the deepest-dip rule stands.

No change improves the practice score, so none was made to chase it.
The one code change is a real off-by-one: `MAX_HOLD` used to count
from the buy *decision*, but the position only exists from the fill
at the next candle's open, so the cap really held 7 candles. It now
counts from the fill (`hold_since = step + 1`), matching the
documented 8-candle cap. Practice score unchanged: 1.0434 full,
1.0115 first half, 1.0284 second half, 6 trades.

## Honest limitation

The practice leaderboard's top score is 1.4295, shared exactly by several
entries. That number is essentially the **perfect-foresight bound** for
this window: an exact dynamic program over the ledger rules (knowing every
future price) reaches at most 1.4373 final BTC, and a clairvoyant oracle
that peeks at future peaks only scores ~1.22–1.23 after drawdown. So
1.4295 is ~99.5% of what is physically achievable on Dec 1–4, and it
almost certainly comes from entries that memorised that window's moves —
moves that will not repeat on Dec 11–14. No rule-based strategy that
generalises can beat it on practice. This bot is built to be robust on the
**unseen** final window instead: a small, measured edge, tiny drawdown,
and positive results in both halves of practice.
