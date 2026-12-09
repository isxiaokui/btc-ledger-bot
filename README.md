# DipBot — BTC Ledger

[![make.fun · u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![rank](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/isxiaokui/btc-ledger-bot/rank.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![reward](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/isxiaokui/btc-ledger-bot/reward.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)

A dip-buying trading bot for the [make.fun "BTC Ledger: Trade 3 Assets, Keep the Most BTC" bounty](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4). It trades ETH, SOL and RAY against BTC on 15-minute candles, starting from 1 BTC.

## How it works

DipBot holds one all-in position at a time and only buys a clear, measured pattern:

1. **Buy** — an asset fell at least 1.5% over the last 4 candles (1 hour) while its 24-candle (6 hour) return is still positive: a deep dip inside an uptrend. If several qualify, it buys the one that fell the most.
2. **Sell** — at +2% take-profit, −0.8% stop-loss, 0.3% trailing stop, or after 8 candles. A 2% equity-drawdown brake (re-based whenever the book is flat) guards the downside.

See [STRATEGY.md](STRATEGY.md) for the full reasoning, the practice-window results, and the validation sweep that tuned these numbers.

## Practice-window result

| | Score | Final BTC | Worst drawdown | Trades |
|---|---|---|---|---|
| Full window (Dec 1–4) | **1.0434** | 1.0467 | 0.31% | 6 |

## Run it

Python 3.13, standard library only. The bot reads one JSON candle per line on stdin and writes one decision per line on stdout:

```sh
python3.13 main.py
```

Protocol per line in: `{"asset": "ETH"|"SOL"|"RAY", "t": <ms>, "open": "<pBTC>", "high": "<pBTC>", "low": "<pBTC>", "close": "<pBTC>"}`. Decision out: `{"action": "buy"|"sell"|"hold", "pct": 100}` (buy/sell always 100% of holdings). Deterministic, no network, no clock, no randomness.
