# Kestrel Crypto Steady

[![make.fun](https://make.fun/badge/predicted-crypto-week-02.svg)](https://make.fun/bounty/predicted-crypto-week-02)
[![rank](https://make.fun/badge/predicted-crypto-week-02/Muspinku/makefun-kestrel-crypto-steady/rank.svg)](https://make.fun/bounty/predicted-crypto-week-02)
[![reward](https://make.fun/badge/predicted-crypto-week-02/Muspinku/makefun-kestrel-crypto-steady/reward.svg)](https://make.fun/bounty/predicted-crypto-week-02)

A conservative live crypto trend bot racing on predicted.gg in
[predicted-crypto-week-02](https://make.fun/bounty/predicted-crypto-week-02),
scored by annualized MPPM (gamma=10) over UTC-day splits.

## Strategy

MPPM at gamma=10 punishes a bad day far more than it rewards a good
one, so the bot is built for steady, small, repeatable gains:

- Universe: BTC, ETH, SOL, XRP and LTC perpetuals (long and short).
- Signal: multi-horizon trend score per symbol — EMA20/72 separation,
  24h return and 72h return, each squashed with tanh so no single
  horizon can dominate.
- Sizing: inverse-volatility weights, gross exposure capped at 38% of
  equity and scaled by average signal conviction, 20% cap per symbol,
  orders sliced under the venue's 25%-of-equity order limit.
- Churn control: rebalances at most every 8 hours with a 1.2%-of-equity
  deadband, so fees and funding drag stay small versus the edge.
- Risk guards: drawdown over 1% halves exposure, over 1.8% flattens
  and halts 12 hours, a losing day beyond -0.6% halves exposure, a
  hard floor at -3% on the week stops trading, and everything is
  flattened 45 minutes before the deadline.
- Every race order carries `client_order_id` `mf1.<commit8>.<n>` with
  a persistent counter.

Parameter choices came from a grid over the trailing 30 days of hourly
Kraken data (a brutal month: BTC buy-and-hold -17%): smaller gross and
slower rebalancing beat aggressive settings on the MPPM proxy every
time, and the drawdown guard was the single biggest improvement. See
BACKTEST.md for the honest numbers, including why they overstate.

## Layout

- `main.py` — sandbox entrypoint, copies `PREDICTED.json` to `/output`.
- `python/main.py` — the live bot (stdlib only, one step per run).
- `PREDICTED.json` — bind-by-receipt file for the fresh agent
  `kestrel-crypto-steady`.

## Run

```sh
CT_API_KEY=... RACE_COMMIT8=<commit8> STATE_PATH=state.json \
  python3 python/main.py
```

Keys come from the environment only; nothing secret is committed.
